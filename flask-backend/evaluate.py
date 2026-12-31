"""Benchmark DenseNet-121 (224px) vs ResNet-50 (512px) vs Ensemble on VinDr-CXR CSV labels.

Usage examples:
  # Classification + latency benchmark (image-level labels CSV):
  python evaluate.py --labels-csv vindr_images/image_labels_test.csv --images vindr_images/images/test --limit 200

  # Include localization Pointing Game & IoU evaluation (bounding-box CSV):
  python evaluate.py --labels-csv vindr_images/image_labels_test.csv --bbox-csv vindr_images/annotations_test.csv --images vindr_images/images/test --limit 200
"""

import argparse
import csv
import json
import os
import statistics
import sys
from collections import defaultdict

import numpy as np

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
import test as engine  # noqa: E402

VINDR_TO_ENGINE = {
    "Aortic enlargement": "Aortic enlargement",
    "Atelectasis": "Atelectasis",
    "Calcification": "Calcification",
    "Cardiomegaly": "Cardiomegaly",
    "Consolidation": "Consolidation",
    "ILD": "ILD",
    "Infiltration": "Infiltration",
    "Lung Opacity": "Lung Opacity",
    "Nodule/Mass": "Nodule-Mass",
    "Other lesion": "Other lesion",
    "Pleural effusion": "Pleural effusion",
    "Pleural thickening": "Pleural thickening",
    "Pneumothorax": "Pneumothorax",
    "Pulmonary fibrosis": "Pulmonary fibrosis",
}


def compute_auroc(y_true, y_score):
    """Exact rank-based AUROC (Mann-Whitney U) without requiring scikit-learn."""
    y_true = np.asarray(y_true, dtype=np.int32)
    y_score = np.asarray(y_score, dtype=np.float64)
    n_pos = int((y_true == 1).sum())
    n_neg = int((y_true == 0).sum())
    if n_pos == 0 or n_neg == 0:
        return None
    order = np.argsort(y_score)
    ranks = np.empty_like(order, dtype=np.float64)
    ranks[order] = np.arange(1, len(y_score) + 1, dtype=np.float64)
    # Average ties
    sorted_scores = y_score[order]
    i = 0
    while i < len(sorted_scores):
        j = i
        while j + 1 < len(sorted_scores) and sorted_scores[j + 1] == sorted_scores[i]:
            j += 1
        if j > i:
            avg_rank = 0.5 * (i + j) + 1.0
            ranks[order[i : j + 1]] = avg_rank
        i = j + 1
    pos_rank_sum = ranks[y_true == 1].sum()
    return float((pos_rank_sum - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg))


def calibrate_youden_threshold(y_true, y_score):
    """Find optimal operating threshold maximizing Youden's J = TPR - FPR (no sklearn needed)."""
    y_true = np.asarray(y_true, dtype=np.int32)
    y_score = np.asarray(y_score, dtype=np.float64)
    n_pos = int((y_true == 1).sum())
    n_neg = int((y_true == 0).sum())
    if n_pos == 0 or n_neg == 0:
        return None

    unique_scores = np.unique(y_score)
    best = {"threshold": 0.5, "sensitivity": 0.0, "specificity": 0.0, "youdenJ": -1.0}
    for thr in unique_scores:
        pred = y_score >= thr
        tp = int((pred & (y_true == 1)).sum())
        tn = int((~pred & (y_true == 0)).sum())
        tpr = tp / float(n_pos)
        tnr = tn / float(n_neg)
        j = tpr + tnr - 1.0
        if j > best["youdenJ"]:
            best = {
                "threshold": round(float(thr), 4),
                "sensitivity": round(tpr, 4),
                "specificity": round(tnr, 4),
                "youdenJ": round(j, 4),
            }
    return best


def box_iou(a, b):
    ix1 = max(a[0], b[0])
    iy1 = max(a[1], b[1])
    ix2 = min(a[2], b[2])
    iy2 = min(a[3], b[3])
    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    if inter == 0:
        return 0.0
    area_a = max(0, a[2] - a[0]) * max(0, a[3] - a[1])
    area_b = max(0, b[2] - b[0]) * max(0, b[3] - b[1])
    return inter / float(area_a + area_b - inter + 1e-8)


def load_labels(labels_csv):
    labels_by_id = defaultdict(set)
    with open(labels_csv, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            img_id = row.get("image_id", "").strip()
            if not img_id:
                continue
            # Support wide binary format (VinDr image_labels_test.csv) or long format (class_name)
            if "class_name" in row:
                cls = row["class_name"].strip()
                if cls in VINDR_TO_ENGINE:
                    labels_by_id[img_id].add(VINDR_TO_ENGINE[cls])
            else:
                for col, val in row.items():
                    if col == "image_id":
                        continue
                    if col in VINDR_TO_ENGINE and str(val).strip() in {"1", "1.0", "True", "true"}:
                        labels_by_id[img_id].add(VINDR_TO_ENGINE[col])
                labels_by_id.setdefault(img_id, set())
    return labels_by_id


def load_bboxes(bbox_csv):
    boxes = defaultdict(lambda: defaultdict(list))
    if not bbox_csv or not os.path.isfile(bbox_csv):
        return boxes
    with open(bbox_csv, "r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            cls = row.get("class_name", "").strip()
            if cls not in VINDR_TO_ENGINE:
                continue
            try:
                b = (float(row["x_min"]), float(row["y_min"]), float(row["x_max"]), float(row["y_max"]))
            except (KeyError, ValueError):
                continue
            boxes[row["image_id"].strip()][VINDR_TO_ENGINE[cls]].append(b)
    return boxes


def find_image(images_dir, image_id):
    for ext in (".jpg", ".jpeg", ".png"):
        p = os.path.join(images_dir, image_id + ext)
        if os.path.isfile(p):
            return p
    return None


def evaluate_mode(mode, samples, labels_by_id, gt_boxes, threshold=0.5):
    y_true = defaultdict(list)
    y_score = defaultdict(list)
    tp = fp = fn = 0
    latencies = []
    pointing_hits = pointing_total = 0
    ious = []

    target_classes = sorted(set(engine.CLASS_MAPPING.values()) & set(VINDR_TO_ENGINE.values()))

    for img_id, img_path in samples:
        pred = engine.predict_disease(img_path, model_mode=mode, confidence_threshold=0.0, max_findings=18)
        latencies.append(pred["inferenceMs"])
        score_map = {d["disease"]: d["confidence"] for d in pred["detections"]}
        box_map = {d["disease"]: d.get("bboxes", []) for d in pred["detections"]}
        gt = labels_by_id[img_id]

        for cls in target_classes:
            yt = 1 if cls in gt else 0
            ys = float(score_map.get(cls, 0.0))
            yp = 1 if ys >= threshold else 0
            y_true[cls].append(yt)
            y_score[cls].append(ys)
            if yp == 1 and yt == 1:
                tp += 1
            elif yp == 1 and yt == 0:
                fp += 1
            elif yp == 0 and yt == 1:
                fn += 1

        if img_id in gt_boxes:
            for cls, g_list in gt_boxes[img_id].items():
                p_list = box_map.get(cls, [])
                if not p_list or score_map.get(cls, 0.0) < threshold:
                    continue
                pointing_total += 1
                best_iou = 0.0
                hit = False
                for pb in p_list:
                    cx = 0.5 * (pb["x1"] + pb["x2"])
                    cy = 0.5 * (pb["y1"] + pb["y2"])
                    p_tup = (pb["x1"], pb["y1"], pb["x2"], pb["y2"])
                    for gb in g_list:
                        if gb[0] <= cx <= gb[2] and gb[1] <= cy <= gb[3]:
                            hit = True
                        best_iou = max(best_iou, box_iou(p_tup, gb))
                if hit:
                    pointing_hits += 1
                ious.append(best_iou)

    per_class_auroc = {}
    optimal_thresholds = {}
    for cls in target_classes:
        auc = compute_auroc(y_true[cls], y_score[cls])
        if auc is not None:
            per_class_auroc[cls] = round(auc, 4)
        cal = calibrate_youden_threshold(y_true[cls], y_score[cls])
        if cal is not None:
            optimal_thresholds[cls] = cal

    macro_auroc = round(statistics.mean(per_class_auroc.values()), 4) if per_class_auroc else None
    precision = tp / float(tp + fp) if (tp + fp) else 0.0
    recall = tp / float(tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0

    return {
        "mode": mode,
        "samplesEvaluated": len(samples),
        "macroAUROC": macro_auroc,
        "perClassAUROC": per_class_auroc,
        "optimalThresholds": optimal_thresholds,
        "microPrecision": round(precision, 4),
        "microRecall": round(recall, 4),
        "microF1": round(f1, 4),
        "meanLatencyMs": round(statistics.mean(latencies), 1) if latencies else None,
        "medianLatencyMs": round(statistics.median(latencies), 1) if latencies else None,
        "pointingGameHitRate": round(pointing_hits / float(pointing_total), 4) if pointing_total else None,
        "meanBoxIoU": round(statistics.mean(ious), 4) if ious else None,
        "localizationSamples": pointing_total,
    }


def main():
    parser = argparse.ArgumentParser(description="Evaluate RespiGuard AI models on VinDr-CXR CSV labels.")
    parser.add_argument("--labels-csv", required=True, help="Path to VinDr-CXR image labels CSV.")
    parser.add_argument("--bbox-csv", default=None, help="Optional bounding-box annotations CSV.")
    parser.add_argument("--images", required=True, help="Directory containing VinDr-CXR images.")
    parser.add_argument("--modes", nargs="+", default=["densenet121", "resnet50", "ensemble"])
    parser.add_argument("--limit", type=int, default=200, help="Max images to evaluate (0 = all).")
    parser.add_argument("--threshold", type=float, default=0.5)
    parser.add_argument("--out", default="eval_outputs/benchmark.json")
    parser.add_argument(
        "--calibrate-out",
        default=None,
        help="Optional path to export calibrated per-class thresholds JSON for the ensemble.",
    )
    args = parser.parse_args()

    labels_by_id = load_labels(args.labels_csv)
    gt_boxes = load_bboxes(args.bbox_csv)

    samples = []
    for img_id in sorted(labels_by_id.keys()):
        p = find_image(args.images, img_id)
        if p:
            samples.append((img_id, p))
        if args.limit > 0 and len(samples) >= args.limit:
            break

    if not samples:
        raise SystemExit("No matching images found for the provided CSV and image directory.")

    results = {
        "device": engine.DEVICE_NAME,
        "threshold": args.threshold,
        "benchmarks": [
            evaluate_mode(m, samples, labels_by_id, gt_boxes, threshold=args.threshold)
            for m in args.modes
        ],
    }

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    if args.calibrate_out:
        preferred = next(
            (b for b in results["benchmarks"] if b["mode"] == "ensemble"),
            results["benchmarks"][0],
        )
        cal_map = {
            cls: info["threshold"]
            for cls, info in preferred.get("optimalThresholds", {}).items()
        }
        os.makedirs(os.path.dirname(os.path.abspath(args.calibrate_out)), exist_ok=True)
        with open(args.calibrate_out, "w", encoding="utf-8") as cf:
            json.dump(cal_map, cf, indent=2)
        print(f"Saved calibrated thresholds ({preferred['mode']}) to {args.calibrate_out}")

    print(f"\nSaved benchmark report to {args.out}")
    print(f"{'Mode':14s} | {'AUROC':7s} | {'F1':7s} | {'Prec':7s} | {'Rec':7s} | {'Lat(ms)':8s} | {'PointGame':9s} | {'mIoU':7s}")
    for b in results["benchmarks"]:
        print(
            f"{b['mode']:14s} | {str(b['macroAUROC']):7s} | {b['microF1']:<7.4f} | "
            f"{b['microPrecision']:<7.4f} | {b['microRecall']:<7.4f} | {str(b['meanLatencyMs']):8s} | "
            f"{str(b['pointingGameHitRate']):9s} | {str(b['meanBoxIoU']):7s}"
        )


if __name__ == "__main__":
    main()
