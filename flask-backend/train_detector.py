"""Prepare VinDr-CXR annotations and fine-tune a supervised YOLOv11 or RT-DETR detector.

Requires:
  1. VinDr-CXR `train.csv` with columns: image_id, class_name, x_min, y_min, x_max, y_max
  2. `pip install ultralytics` (supports both YOLOv11 and RT-DETR on RTX 5060 CUDA 12.8!)

Usage:
  # Step 1: Convert train.csv -> YOLO dataset directory
  python train_detector.py --csv vindr_images/train.csv --images vindr_images/images/train --out-dir yolo_vindr

  # Step 2: Convert AND launch FP16 AMP training (RT-DETR transformer or YOLO11):
  python train_detector.py --csv vindr_images/train.csv --images vindr_images/images/train --out-dir yolo_vindr --train --arch rtdetr-l.pt --epochs 40
"""

import argparse
import csv
import os
import random
import shutil
from collections import defaultdict

import cv2

VINDR_CLASSES = [
    "Aortic enlargement",
    "Atelectasis",
    "Calcification",
    "Cardiomegaly",
    "Consolidation",
    "ILD",
    "Infiltration",
    "Lung Opacity",
    "Nodule/Mass",
    "Other lesion",
    "Pleural effusion",
    "Pleural thickening",
    "Pneumothorax",
    "Pulmonary fibrosis",
]
CLASS_TO_ID = {c: i for i, c in enumerate(VINDR_CLASSES)}


def prepare_yolo_dataset(csv_path, images_dir, out_dir, val_ratio=0.15, seed=42):
    boxes_by_img = defaultdict(list)
    with open(csv_path, "r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            cls = row.get("class_name", "").strip()
            if cls not in CLASS_TO_ID:
                continue
            try:
                x1, y1, x2, y2 = (
                    float(row["x_min"]),
                    float(row["y_min"]),
                    float(row["x_max"]),
                    float(row["y_max"]),
                )
            except (KeyError, ValueError):
                continue
            if x2 <= x1 or y2 <= y1:
                continue
            boxes_by_img[row["image_id"].strip()].append((CLASS_TO_ID[cls], x1, y1, x2, y2))

    rng = random.Random(seed)
    image_ids = sorted(boxes_by_img.keys())
    rng.shuffle(image_ids)
    split_idx = int(len(image_ids) * (1.0 - val_ratio))
    splits = {"train": image_ids[:split_idx], "val": image_ids[split_idx:]}

    for split in ("train", "val"):
        os.makedirs(os.path.join(out_dir, "images", split), exist_ok=True)
        os.makedirs(os.path.join(out_dir, "labels", split), exist_ok=True)

    counts = {"train": 0, "val": 0}
    for split, ids in splits.items():
        for img_id in ids:
            src = None
            ext = None
            for cand_ext in (".jpg", ".jpeg", ".png"):
                cand = os.path.join(images_dir, img_id + cand_ext)
                if os.path.isfile(cand):
                    src, ext = cand, cand_ext
                    break
            if not src:
                continue

            img = cv2.imread(src)
            if img is None:
                continue
            h, w = img.shape[:2]

            dst_img = os.path.join(out_dir, "images", split, img_id + ext)
            if not os.path.exists(dst_img):
                shutil.copy2(src, dst_img)

            lbl_path = os.path.join(out_dir, "labels", split, img_id + ".txt")
            with open(lbl_path, "w", encoding="utf-8") as lf:
                for cls_id, x1, y1, x2, y2 in boxes_by_img[img_id]:
                    xc = ((x1 + x2) * 0.5) / w
                    yc = ((y1 + y2) * 0.5) / h
                    bw = (x2 - x1) / w
                    bh = (y2 - y1) / h
                    xc = min(max(xc, 0.0), 1.0)
                    yc = min(max(yc, 0.0), 1.0)
                    bw = min(max(bw, 0.0), 1.0)
                    bh = min(max(bh, 0.0), 1.0)
                    lf.write(f"{cls_id} {xc:.6f} {yc:.6f} {bw:.6f} {bh:.6f}\n")
            counts[split] += 1

    yaml_path = os.path.join(out_dir, "vindr.yaml")
    with open(yaml_path, "w", encoding="utf-8") as yf:
        yf.write(f"path: {os.path.abspath(out_dir)}\n")
        yf.write("train: images/train\n")
        yf.write("val: images/val\n")
        yf.write(f"nc: {len(VINDR_CLASSES)}\n")
        yf.write("names:\n")
        for i, name in enumerate(VINDR_CLASSES):
            yf.write(f"  {i}: {name}\n")

    print(f"Prepared YOLO dataset at {out_dir} (train={counts['train']}, val={counts['val']})")
    print(f"Dataset config: {yaml_path}")
    return yaml_path


def launch_training(yaml_path, arch, epochs, imgsz, batch):
    try:
        from ultralytics import RTDETR, YOLO
    except ImportError as exc:
        raise SystemExit(
            "Install ultralytics first: pip install ultralytics"
        ) from exc

    cls = RTDETR if "rtdetr" in arch.lower() else YOLO
    model = cls(arch)
    model.train(
        data=yaml_path,
        epochs=epochs,
        imgsz=imgsz,
        batch=batch,
        device=0,
        amp=True,
        project="eval_outputs",
        name=f"vindr_{os.path.splitext(os.path.basename(arch))[0]}",
    )


def main():
    parser = argparse.ArgumentParser(description="Prepare VinDr-CXR & train YOLOv11 / RT-DETR detector.")
    parser.add_argument("--csv", required=True, help="Path to VinDr-CXR train.csv")
    parser.add_argument("--images", required=True, help="Directory with VinDr-CXR train images")
    parser.add_argument("--out-dir", default="yolo_vindr")
    parser.add_argument("--val-ratio", type=float, default=0.15)
    parser.add_argument("--train", action="store_true", help="Launch Ultralytics training after prep")
    parser.add_argument("--arch", default="rtdetr-l.pt", help="e.g. rtdetr-l.pt (transformer) or yolo11m.pt")
    parser.add_argument("--epochs", type=int, default=40)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=8)
    args = parser.parse_args()

    yaml_path = prepare_yolo_dataset(args.csv, args.images, args.out_dir, val_ratio=args.val_ratio)
    if args.train:
        launch_training(yaml_path, args.arch, args.epochs, args.imgsz, args.batch)


if __name__ == "__main__":
    main()
