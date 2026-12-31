import datetime
import math
import os
import re
import threading
import time
import warnings
from xml.sax.saxutils import escape as xml_escape

import cv2
import numpy as np
import skimage.io
import torch
import torch.nn.functional as F
import torchvision
import torchxrayvision as xrv
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image as RLImage,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

warnings.filterwarnings("ignore", category=UserWarning)

# --- Device Selection (safe CUDA probe for RTX 50-series / sm_120) ---
def _select_device():
    if torch.cuda.is_available():
        try:
            probe = torch.zeros(1, device="cuda")
            _ = (probe + 1).item()
            name = torch.cuda.get_device_name(0)
            print(f"[RespiGuard] Using GPU acceleration: {name}")
            return torch.device("cuda"), name
        except Exception as exc:
            print(f"[RespiGuard] CUDA detected but unusable ({exc}); falling back to CPU.")
    print("[RespiGuard] Using CPU inference.")
    return torch.device("cpu"), "CPU"


DEVICE, DEVICE_NAME = _select_device()
_MODEL_LOCK = threading.Lock()

CLASS_MAPPING = {
    "Atelectasis": "Atelectasis",
    "Cardiomegaly": "Cardiomegaly",
    "Consolidation": "Consolidation",
    "Infiltration": "Infiltration",
    "Pneumothorax": "Pneumothorax",
    "Fibrosis": "Pulmonary fibrosis",
    "Effusion": "Pleural effusion",
    "Pleural_Thickening": "Pleural thickening",
    "Nodule": "Nodule-Mass",
    "Mass": "Nodule-Mass",
    "Edema": "Pulmonary Edema",
    "Emphysema": "Emphysema",
    "Pneumonia": "Pneumonia",
    "Hernia": "Hernia",
    "Lung Lesion": "Lung Lesion",
    "Fracture": "Fracture",
    "Lung Opacity": "Lung Opacity",
    "Enlarged Cardiomediastinum": "Enlarged Cardiomediastinum",
}

BOX_PALETTE_BGR = [
    (68, 68, 239),    # red
    (22, 115, 249),   # orange
    (8, 179, 234),    # amber
    (129, 185, 16),   # emerald
    (201, 166, 28),   # teal
    (246, 92, 139),   # violet
]

VIT_MODEL_NAME = os.environ.get("VIT_MODEL_NAME", "").strip()
VIT_CHECKPOINT_PATH = os.environ.get("VIT_CHECKPOINT_PATH", "").strip()
VIT_RESOLUTION = int(os.environ.get("VIT_RESOLUTION", "224"))
VIT_LABELS_ENV = os.environ.get("VIT_LABELS", "").strip()
VIT_LABELS = (
    [lbl.strip() for lbl in VIT_LABELS_ENV.split(",") if lbl.strip()]
    if VIT_LABELS_ENV
    else list(xrv.datasets.default_pathologies)
)

MODEL_SPECS = {
    "resnet50": {
        "label": "ResNet-50 (512x512, VinDr-CXR cohort)",
        "resolution": 512,
        "weight": 0.65,
    },
    "densenet121": {
        "label": "DenseNet-121 (224x224, multi-cohort)",
        "resolution": 224,
        "weight": 0.35,
    },
    "vit": {
        "label": f"Vision Transformer ({VIT_MODEL_NAME or 'not configured'}, {VIT_RESOLUTION}x{VIT_RESOLUTION})",
        "resolution": VIT_RESOLUTION,
        "weight": 0.50,
    },
}

DETECTOR_CLASS_MAPPING = {
    "Nodule/Mass": "Nodule-Mass",
    "Pleural effusion": "Pleural effusion",
    "Pleural thickening": "Pleural thickening",
    "Pulmonary fibrosis": "Pulmonary fibrosis",
    "Cardiomegaly": "Cardiomegaly",
    "Consolidation": "Consolidation",
    "Infiltration": "Infiltration",
    "Pneumothorax": "Pneumothorax",
    "Atelectasis": "Atelectasis",
    "Lung Opacity": "Lung Opacity",
}

MODELS = {}
MODEL_ERRORS = {}
SEG_MODEL = None
SEG_TARGET_IDX = {}
ENABLE_SEG_MASK = os.environ.get("RESPIGUARD_ENABLE_SEG_MASK", "true").lower() != "false"
DETECTOR_MODEL = None
SUPERVISED_DETECTOR_PATH = os.environ.get("SUPERVISED_DETECTOR_PATH", "").strip()
SUPERVISED_DETECTOR_CONF = float(os.environ.get("SUPERVISED_DETECTOR_CONF", "0.25"))
SUPERVISED_DETECTOR_IOU = float(os.environ.get("SUPERVISED_DETECTOR_IOU", "0.45"))


def _load_vit_backbone():
    """Lazily load an optional timm Vision Transformer / Swin CXR backbone when configured."""
    if not VIT_MODEL_NAME:
        return
    if VIT_CHECKPOINT_PATH and not os.path.isfile(VIT_CHECKPOINT_PATH):
        msg = f"ViT checkpoint not found: {VIT_CHECKPOINT_PATH}"
        MODEL_ERRORS["vit"] = msg
        print(f"[RespiGuard] {msg}; ViT mode unavailable.")
        return
    try:
        import timm

        model = timm.create_model(
            VIT_MODEL_NAME,
            pretrained=not bool(VIT_CHECKPOINT_PATH),
            num_classes=len(VIT_LABELS),
            in_chans=3,
        )
        if VIT_CHECKPOINT_PATH:
            state = torch.load(VIT_CHECKPOINT_PATH, map_location="cpu", weights_only=True)
            if isinstance(state, dict) and "state_dict" in state:
                state = state["state_dict"]
            model.load_state_dict(state, strict=False)
        model.pathologies = list(VIT_LABELS)
        model.op_threshs = None
        model = model.to(DEVICE)
        model.eval()
        MODELS["vit"] = model
        print(f"[RespiGuard] ViT backbone ready: {VIT_MODEL_NAME} ({VIT_RESOLUTION}px)")
    except Exception as exc:
        MODEL_ERRORS["vit"] = str(exc)
        print(f"[RespiGuard] ViT backbone unavailable ({exc}); CNN modes remain active.")


def _load_supervised_detector():
    """Lazily load an optional Ultralytics RT-DETR/YOLOv11 checkpoint when configured."""
    global DETECTOR_MODEL
    if not SUPERVISED_DETECTOR_PATH:
        return
    if not os.path.isfile(SUPERVISED_DETECTOR_PATH):
        msg = f"Supervised detector checkpoint not found: {SUPERVISED_DETECTOR_PATH}"
        MODEL_ERRORS["detector"] = msg
        print(f"[RespiGuard] {msg}; falling back to Grad-CAM++ boxes.")
        return
    try:
        import ultralytics

        is_rtdetr = "rtdetr" in os.path.basename(SUPERVISED_DETECTOR_PATH).lower()
        loader = ultralytics.RTDETR if is_rtdetr else ultralytics.YOLO
        DETECTOR_MODEL = loader(SUPERVISED_DETECTOR_PATH)
        print(f"[RespiGuard] Supervised detector ready: {os.path.basename(SUPERVISED_DETECTOR_PATH)}")
    except Exception as exc:
        MODEL_ERRORS["detector"] = str(exc)
        print(f"[RespiGuard] Supervised detector unavailable ({exc}); falling back to Grad-CAM++ boxes.")


def _load_models():
    """Load ResNet-50 (512px), DenseNet-121 (224px), and optional PSPNet thorax segmenter."""
    global MODELS, MODEL_ERRORS, SEG_MODEL, SEG_TARGET_IDX
    try:
        print("[RespiGuard] Loading torchxrayvision resnet50-res512-all...")
        rn = xrv.models.ResNet(weights="resnet50-res512-all").to(DEVICE)
        rn.eval()
        MODELS["resnet50"] = rn
        print("[RespiGuard] resnet50-res512-all ready.")
    except Exception as exc:
        MODEL_ERRORS["resnet50"] = str(exc)
        print(f"[RespiGuard] Failed to load resnet50-res512-all: {exc}")

    try:
        print("[RespiGuard] Loading torchxrayvision densenet121-res224-all...")
        dn = xrv.models.DenseNet(weights="densenet121-res224-all").to(DEVICE)
        dn.eval()
        MODELS["densenet121"] = dn
        print("[RespiGuard] densenet121-res224-all ready.")
    except Exception as exc:
        MODEL_ERRORS["densenet121"] = str(exc)
        print(f"[RespiGuard] Failed to load densenet121-res224-all: {exc}")

    if ENABLE_SEG_MASK:
        try:
            print("[RespiGuard] Loading PSPNet chest segmentation model...")
            seg = xrv.baseline_models.chestx_det.PSPNet().to(DEVICE)
            seg.eval()
            SEG_MODEL = seg
            SEG_TARGET_IDX = {name: i for i, name in enumerate(seg.targets)}
            print("[RespiGuard] PSPNet thorax segmentation ready.")
        except Exception as exc:
            MODEL_ERRORS["pspnet_seg"] = str(exc)
            print(f"[RespiGuard] PSPNet unavailable ({exc}); will use elliptical thorax fallback.")

    _load_vit_backbone()
    _load_supervised_detector()


_load_models()


def _warmup_models():
    """Run one tiny dummy forward pass on CUDA so cuDNN autotuning finishes at startup."""
    if DEVICE.type != "cuda" or (not MODELS and SEG_MODEL is None):
        return
    with _MODEL_LOCK:
        for key in MODELS:
            res = MODEL_SPECS[key]["resolution"]
            try:
                dummy = torch.zeros((1, 1, res, res), dtype=torch.float32, device=DEVICE)
                with torch.no_grad(), torch.amp.autocast("cuda", dtype=torch.float16):
                    _forward_logits_and_target(key, dummy)
                torch.cuda.synchronize()
                print(f"[RespiGuard] CUDA warmup complete for {key} ({res}x{res}).")
            except Exception as exc:
                print(f"[RespiGuard] Warmup skipped for {key}: {exc}")
        if SEG_MODEL is not None:
            try:
                dummy_seg = torch.zeros((1, 1, 512, 512), dtype=torch.float32, device=DEVICE)
                with torch.no_grad(), torch.amp.autocast("cuda", dtype=torch.float16):
                    _ = SEG_MODEL(dummy_seg)
                torch.cuda.synchronize()
                print("[RespiGuard] CUDA warmup complete for PSPNet (512x512).")
            except Exception as exc:
                print(f"[RespiGuard] Warmup skipped for PSPNet: {exc}")


def get_model_status():
    loaded = list(MODELS.keys())
    if DETECTOR_MODEL is not None:
        det_status = "active"
        loc_desc = (
            f"Supervised detector ({os.path.basename(SUPERVISED_DETECTOR_PATH)}) "
            "+ thorax-masked Grad-CAM++ heatmaps"
        )
    elif SUPERVISED_DETECTOR_PATH:
        det_status = "unavailable"
        loc_desc = "Thorax-masked Grad-CAM++ heatmaps & contour bounding boxes"
    else:
        det_status = "not_configured"
        loc_desc = "Thorax-masked Grad-CAM++ heatmaps & contour bounding boxes"
    has_ensemble = "resnet50" in MODELS and "densenet121" in MODELS
    if "vit" in MODELS:
        vit_status = "active"
    elif VIT_MODEL_NAME:
        vit_status = "unavailable"
    else:
        vit_status = "not_configured"
    return {
        "device": DEVICE.type,
        "deviceName": DEVICE_NAME,
        "cudaAvailable": torch.cuda.is_available(),
        "loadedModels": loaded,
        "thoraxSegmentation": "pspnet" if SEG_MODEL is not None else "elliptical_fallback",
        "supervisedDetector": det_status,
        "supervisedDetectorCheckpoint": (
            os.path.basename(SUPERVISED_DETECTOR_PATH) if DETECTOR_MODEL is not None else None
        ),
        "vitBackbone": vit_status,
        "vitModelName": VIT_MODEL_NAME or None,
        "errors": MODEL_ERRORS,
        "defaultMode": "ensemble" if has_ensemble else (loaded[0] if loaded else "unavailable"),
        "availableModes": [
            {"id": "ensemble", "label": "Dual-Model Ensemble (ResNet-50 512px + DenseNet-121 224px)", "available": has_ensemble},
            {"id": "resnet50", "label": "ResNet-50 (512x512, high-res)", "available": "resnet50" in MODELS},
            {"id": "densenet121", "label": "DenseNet-121 (224x224, baseline)", "available": "densenet121" in MODELS},
            {"id": "vit", "label": MODEL_SPECS["vit"]["label"], "available": "vit" in MODELS},
        ],
        "localizationMethod": loc_desc,
        "pathologiesCount": 18,
    }


def _resolve_active_models(model_mode):
    mode = (model_mode or "ensemble").lower()
    if mode == "vit" and "vit" in MODELS:
        return "vit", ["vit"], MODEL_SPECS["vit"]["label"]
    if mode == "resnet50" and "resnet50" in MODELS:
        return "resnet50", ["resnet50"], MODEL_SPECS["resnet50"]["label"]
    if mode == "densenet121" and "densenet121" in MODELS:
        return "densenet121", ["densenet121"], MODEL_SPECS["densenet121"]["label"]
    if "resnet50" in MODELS and "densenet121" in MODELS:
        return "ensemble", ["resnet50", "densenet121"], "Ensemble: ResNet-50 (512px) + DenseNet-121 (224px)"
    if "resnet50" in MODELS:
        return "resnet50", ["resnet50"], MODEL_SPECS["resnet50"]["label"]
    if "densenet121" in MODELS:
        return "densenet121", ["densenet121"], MODEL_SPECS["densenet121"]["label"]
    if "vit" in MODELS:
        return "vit", ["vit"], MODEL_SPECS["vit"]["label"]
    raise RuntimeError("No chest X-ray models are loaded.")


def _first_dicom_number(val):
    if val is None:
        return None
    if hasattr(val, "__iter__") and not isinstance(val, (str, bytes)):
        vals = list(val)
        return float(vals[0]) if vals else None
    return float(val)


def convert_dicom_to_png(dicom_path, out_png_path):
    """Convert a DICOM (.dcm) chest radiograph to an 8-bit MONOCHROME2 PNG.

    Applies RescaleSlope/RescaleIntercept, WindowCenter/WindowWidth (or p1-p99 fallback),
    and inverts MONOCHROME1 so air/lungs stay dark as expected by torchxrayvision.
    Returns de-identified metadata only.
    """
    try:
        import pydicom
    except ImportError as exc:
        raise RuntimeError("DICOM support requires pydicom. Install it with: pip install pydicom") from exc

    ds = pydicom.dcmread(dicom_path)
    arr = ds.pixel_array.astype(np.float32)

    # Multi-frame guard: take the first frame
    if arr.ndim == 3 and arr.shape[2] not in (3, 4):
        arr = arr[0]
    elif arr.ndim == 3:
        arr = arr[:, :, :3].mean(axis=2)

    slope = float(getattr(ds, "RescaleSlope", 1.0) or 1.0)
    intercept = float(getattr(ds, "RescaleIntercept", 0.0) or 0.0)
    arr = arr * slope + intercept

    wc = _first_dicom_number(getattr(ds, "WindowCenter", None))
    ww = _first_dicom_number(getattr(ds, "WindowWidth", None))
    windowed = False
    if wc is not None and ww is not None and ww > 0:
        low = wc - ww / 2.0
        high = wc + ww / 2.0
        arr = np.clip(arr, low, high)
        arr = (arr - low) / (high - low) * 255.0
        windowed = True
    else:
        p1, p99 = np.percentile(arr, [1, 99])
        if p99 - p1 > 1e-6:
            arr = np.clip(arr, p1, p99)
            arr = (arr - p1) / (p99 - p1) * 255.0
        else:
            arr = np.zeros_like(arr)

    gray_u8 = np.clip(arr, 0, 255).astype(np.uint8)
    photometric = str(getattr(ds, "PhotometricInterpretation", "MONOCHROME2")).strip().upper()
    inverted = False
    if photometric == "MONOCHROME1":
        gray_u8 = 255 - gray_u8
        inverted = True

    if not cv2.imwrite(out_png_path, gray_u8):
        raise ValueError("Failed to encode converted DICOM radiograph to PNG.")

    h, w = gray_u8.shape[:2]
    return {
        "modality": str(getattr(ds, "Modality", "Unknown")).strip(),
        "viewPosition": str(getattr(ds, "ViewPosition", "")).strip() or None,
        "photometric": photometric,
        "invertedFromMonochrome1": inverted,
        "windowed": windowed,
        "width": int(w),
        "height": int(h),
        "studyDate": str(getattr(ds, "StudyDate", "")).strip() or None,
    }


def validate_xray_image(
    image_path,
    min_dim=128,
    min_aspect=0.45,
    max_aspect=2.2,
    min_gray_std=10.0,
    min_dynamic_range=35.0,
    max_color_spread=10.0,
    max_colored_fraction=0.08,
    min_sharpness=8.0,
):
    """Sanity and quality gate rejecting corrupted, blank, blurry, or color non-X-ray uploads.

    Thresholds were calibrated on 100 real VinDr-CXR test radiographs
    (min_dim=1993, aspect=0.78..1.22, gray_std>=17.6, dyn_range>=65, rgb_spread=0.00, lap_var>=19.7).
    """
    if not image_path or not os.path.isfile(image_path):
        return {"valid": False, "reason": "Image file not found.", "metrics": {}, "warnings": []}

    img = cv2.imread(image_path, cv2.IMREAD_UNCHANGED)
    if img is None or img.size == 0:
        return {
            "valid": False,
            "reason": "File could not be decoded as a valid image.",
            "metrics": {},
            "warnings": [],
        }

    h, w = img.shape[:2]
    aspect = w / float(h) if h else 0.0

    # Handle grayscale, 16-bit, BGR, and BGRA consistently
    is_color = False
    color_spread = 0.0
    colored_fraction = 0.0
    if img.ndim == 3:
        channels = img[:, :, :3]
        if channels.dtype == np.uint16:
            ch_u8 = (channels / 256.0).astype(np.float32)
        else:
            ch_u8 = channels.astype(np.float32)
        spread = ch_u8.max(axis=2) - ch_u8.min(axis=2)
        color_spread = float(spread.mean())
        colored_fraction = float((spread > 25.0).mean())
        is_color = color_spread > max_color_spread or colored_fraction > max_colored_fraction
        gray_f = ch_u8.mean(axis=2)
    else:
        gray_f = (img / 256.0).astype(np.float32) if img.dtype == np.uint16 else img.astype(np.float32)

    gray_std = float(gray_f.std())
    p2, p98 = np.percentile(gray_f, [2, 98])
    dyn_range = float(p98 - p2)

    scale = min(1.0, 512.0 / float(max(h, w)))
    gray_u8 = np.clip(gray_f, 0, 255).astype(np.uint8)
    small = cv2.resize(gray_u8, (max(1, int(round(w * scale))), max(1, int(round(h * scale)))))
    sharpness = float(cv2.Laplacian(small, cv2.CV_64F).var())

    metrics = {
        "width": int(w),
        "height": int(h),
        "aspectRatio": round(aspect, 2),
        "grayStd": round(gray_std, 1),
        "dynamicRange": round(dyn_range, 1),
        "colorSpread": round(color_spread, 2),
        "coloredFraction": round(colored_fraction, 3),
        "sharpness": round(sharpness, 1),
    }

    if min(h, w) < min_dim:
        return {
            "valid": False,
            "reason": f"Image resolution ({w}x{h}) is too small for chest X-ray screening (minimum {min_dim}x{min_dim}px).",
            "metrics": metrics,
            "warnings": [],
        }

    if aspect < min_aspect or aspect > max_aspect:
        return {
            "valid": False,
            "reason": f"Unusual image aspect ratio ({aspect:.2f}). Upload a standard PA/AP chest radiograph.",
            "metrics": metrics,
            "warnings": [],
        }

    if is_color:
        return {
            "valid": False,
            "reason": "Color image detected. Chest X-rays should be grayscale radiographs (non-X-ray photo rejected).",
            "metrics": metrics,
            "warnings": [],
        }

    if gray_std < min_gray_std or dyn_range < min_dynamic_range:
        return {
            "valid": False,
            "reason": "Image appears blank or has extremely low contrast. Please upload a clear chest X-ray.",
            "metrics": metrics,
            "warnings": [],
        }

    if sharpness < min_sharpness:
        return {
            "valid": False,
            "reason": "Image is severely blurred or low detail. Please upload a sharper chest radiograph.",
            "metrics": metrics,
            "warnings": [],
        }

    warnings_list = []
    if sharpness < 18.0:
        warnings_list.append("Mild softness detected; verify radiograph focus.")
    if dyn_range < 60.0:
        warnings_list.append("Relatively low contrast detected; ensure proper exposure.")

    return {"valid": True, "reason": None, "metrics": metrics, "warnings": warnings_list}


def _preprocess_image(image_path, resolution):
    """Load, normalize to [-1024, 1024], center-crop square, and resize cleanly."""
    raw = skimage.io.imread(image_path)
    if raw is None:
        raise ValueError(f"Could not read image: {image_path}")

    # Handle RGBA / RGB / grayscale consistently
    if raw.ndim == 3:
        if raw.shape[2] == 4:
            raw = raw[:, :, :3]
        raw_gray = raw.mean(axis=2)
    else:
        raw_gray = raw.astype(np.float32)

    orig_h, orig_w = raw_gray.shape[:2]
    max_val = 65535.0 if raw.dtype == np.uint16 else 255.0
    norm = xrv.datasets.normalize(raw_gray.astype(np.float32), max_val)

    # Track exact square center-crop box so heatmaps & boxes map accurately back to (orig_w, orig_h)
    side = min(orig_h, orig_w)
    y0 = (orig_h - side) // 2
    x0 = (orig_w - side) // 2
    crop = norm[y0 : y0 + side, x0 : x0 + side]
    crop_resized = cv2.resize(crop, (resolution, resolution), interpolation=cv2.INTER_AREA)

    tensor = torch.from_numpy(crop_resized.astype(np.float32)).unsqueeze(0).unsqueeze(0).to(DEVICE)
    return tensor, (orig_h, orig_w), (x0, y0, side)


def _preprocess_image_vit(image_path, resolution):
    """Load, center-crop square, and ImageNet-normalize a 3-channel tensor for ViT/Swin models."""
    raw = skimage.io.imread(image_path)
    if raw is None:
        raise ValueError(f"Could not read image: {image_path}")
    if raw.ndim == 3:
        if raw.shape[2] == 4:
            raw = raw[:, :, :3]
        raw_gray = raw.mean(axis=2)
    else:
        raw_gray = raw.astype(np.float32)

    orig_h, orig_w = raw_gray.shape[:2]
    max_val = 65535.0 if raw.dtype == np.uint16 else 255.0
    gray_01 = np.clip(raw_gray.astype(np.float32) / max_val, 0.0, 1.0)

    side = min(orig_h, orig_w)
    y0 = (orig_h - side) // 2
    x0 = (orig_w - side) // 2
    crop = gray_01[y0 : y0 + side, x0 : x0 + side]
    crop_resized = cv2.resize(crop, (resolution, resolution), interpolation=cv2.INTER_AREA)

    rgb = np.stack([crop_resized, crop_resized, crop_resized], axis=0)
    mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)[:, None, None]
    std = np.array([0.229, 0.224, 0.225], dtype=np.float32)[:, None, None]
    norm = (rgb - mean) / std
    tensor = torch.from_numpy(norm).unsqueeze(0).to(DEVICE)
    return tensor, (orig_h, orig_w), (x0, y0, side)


def _reshape_vit_tokens_to_spatial(t):
    """Convert ViT [B, N, C] patch tokens or Swin [B, H, W, C] features to [B, C, H, W]."""
    if t.ndim == 4:
        # Swin/ConvNeXt timm blocks sometimes emit NHWC (H == W and C > H)
        if t.shape[1] == t.shape[2] and t.shape[3] > t.shape[1]:
            return t.permute(0, 3, 1, 2).contiguous()
        return t
    if t.ndim == 3:
        b, n, c = t.shape
        root_n = int(round(math.sqrt(n)))
        if root_n * root_n == n:
            tokens = t
            side = root_n
        else:
            root_no_cls = int(round(math.sqrt(max(0, n - 1))))
            if root_no_cls * root_no_cls == n - 1:
                tokens = t[:, 1:, :]
                side = root_no_cls
            else:
                raise ValueError(f"Cannot reshape token sequence of length {n} to a square spatial grid.")
        return tokens.reshape(b, side, side, c).permute(0, 3, 1, 2).contiguous()
    raise ValueError(f"Unsupported activation rank for Grad-CAM++: {t.ndim}")


def _get_target_layer(model_key, model):
    if model_key == "resnet50":
        return model.model.layer4
    if model_key == "densenet121":
        return model.features.denseblock4
    if hasattr(model, "norm"):
        return model.norm
    if hasattr(model, "blocks") and len(model.blocks) > 0:
        return getattr(model.blocks[-1], "norm1", model.blocks[-1])
    if hasattr(model, "layers") and len(model.layers) > 0:
        return model.layers[-1]
    raise RuntimeError(f"Could not determine Grad-CAM++ target layer for model '{model_key}'.")


def _forward_logits_and_target(model_key, x):
    """Return raw pre-sigmoid logits and the target spatial module for Grad-CAM++."""
    model = MODELS[model_key]
    target_layer = _get_target_layer(model_key, model)
    if model_key == "resnet50":
        logits = model.model(x)
    elif model_key == "densenet121":
        feats = model.features2(x)
        logits = model.classifier(feats)
    else:
        logits = model(x)
    return logits, target_layer


def _compute_gradcam_pp(model_key, tensor, class_idx):
    """Compute Grad-CAM++ map on raw pre-sigmoid logits (avoids op_norm saturation)."""
    model = MODELS[model_key]
    target_layer = _get_target_layer(model_key, model)

    activations = {}
    gradients = {}

    def fwd_hook(_module, _inp, out):
        activations["val"] = out

    def bwd_hook(_module, _grad_in, grad_out):
        gradients["val"] = grad_out[0]

    h_fwd = target_layer.register_forward_hook(fwd_hook)
    h_bwd = target_layer.register_full_backward_hook(bwd_hook)

    try:
        model.zero_grad(set_to_none=True)
        x = tensor.detach().clone().requires_grad_(True)
        # Forward in FP16 autocast on CUDA for speed; keep Grad-CAM++ backward math in FP32
        if DEVICE.type == "cuda":
            with torch.amp.autocast("cuda", dtype=torch.float16):
                logits, _ = _forward_logits_and_target(model_key, x)
            logits = logits.float()
        else:
            logits, _ = _forward_logits_and_target(model_key, x)
        score = logits[0, class_idx]
        score.backward()

        acts = _reshape_vit_tokens_to_spatial(activations["val"].detach().float())
        grads = _reshape_vit_tokens_to_spatial(gradients["val"].detach().float())

        grads_2 = grads.pow(2)
        grads_3 = grads.pow(3)
        sum_acts = (acts * grads_3).sum(dim=(2, 3), keepdim=True)
        denom = 2.0 * grads_2 + sum_acts
        alpha = torch.where(
            denom.abs() > 1e-8,
            grads_2 / (denom + 1e-8),
            torch.zeros_like(grads_2),
        )
        weights = (alpha * F.relu(grads)).sum(dim=(2, 3), keepdim=True)
        cam = F.relu((weights * acts).sum(dim=1)).squeeze(0)
        cam_np = cam.cpu().numpy().astype(np.float32)

        cam_min, cam_max = float(cam_np.min()), float(cam_np.max())
        if cam_max - cam_min > 1e-8:
            cam_np = (cam_np - cam_min) / (cam_max - cam_min)
        else:
            cam_np = np.zeros_like(cam_np)
        return cam_np
    finally:
        h_fwd.remove()
        h_bwd.remove()
        model.zero_grad(set_to_none=True)


def _predict_single_model(model_key, tensor):
    """Run forward pass and return calibrated probabilities + valid mask (ignoring NaN op_threshs)."""
    model = MODELS[model_key]
    with torch.no_grad():
        if DEVICE.type == "cuda":
            with torch.amp.autocast("cuda", dtype=torch.float16):
                logits, _ = _forward_logits_and_target(model_key, tensor)
            logits = logits.float()
        else:
            logits, _ = _forward_logits_and_target(model_key, tensor)
        probs = torch.sigmoid(logits)
        if hasattr(model, "op_threshs") and model.op_threshs is not None:
            valid_mask = ~torch.isnan(model.op_threshs)
            probs = xrv.models.op_norm(probs, model.op_threshs)
        else:
            valid_mask = torch.ones(probs.shape[1], dtype=torch.bool, device=probs.device)

    probs_np = probs[0].cpu().numpy()
    valid_np = valid_mask.cpu().numpy()
    out = {}
    for idx, pathology in enumerate(model.pathologies):
        if bool(valid_np[idx]):
            out[pathology] = (float(np.clip(probs_np[idx], 0.0, 1.0)), idx)
    return out


def _compute_work_hw(orig_hw, max_side=768):
    orig_h, orig_w = orig_hw
    longest = max(orig_h, orig_w)
    if longest <= max_side:
        return (orig_h, orig_w), 1.0
    scale = max_side / float(longest)
    return (max(1, int(round(orig_h * scale))), max(1, int(round(orig_w * scale)))), scale


def _map_cam_to_work_image(cam_small, work_hw, crop_box_orig, work_scale):
    """Project square crop CAM into capped working resolution (fast blur/contours, exact crop mapping)."""
    work_h, work_w = work_hw
    x0, y0, side = crop_box_orig
    wx0 = int(round(x0 * work_scale))
    wy0 = int(round(y0 * work_scale))
    wside = max(8, int(round(side * work_scale)))
    # Clamp strictly inside working bounds
    wx2 = min(work_w, wx0 + wside)
    wy2 = min(work_h, wy0 + wside)
    cw = max(1, wx2 - wx0)
    ch = max(1, wy2 - wy0)

    cam_crop = cv2.resize(cam_small, (cw, ch), interpolation=cv2.INTER_CUBIC)
    cam_crop = np.clip(cam_crop, 0.0, 1.0)
    ksize = max(11, int(min(cw, ch) * 0.04) | 1)
    cam_crop = cv2.GaussianBlur(cam_crop, (ksize, ksize), 0)

    # Suppress narrow edge border (2.5%) to reduce L/R film-marker artifacts
    margin = max(2, int(min(cw, ch) * 0.025))
    cam_crop[:margin, :] *= 0.25
    cam_crop[-margin:, :] *= 0.25
    cam_crop[:, :margin] *= 0.25
    cam_crop[:, -margin:] *= 0.25

    work_cam = np.zeros((work_h, work_w), dtype=np.float32)
    work_cam[wy0:wy2, wx0:wx2] = cam_crop
    cmax = float(work_cam.max())
    if cmax > 1e-6:
        work_cam /= cmax
    return work_cam


def _extract_bounding_boxes(work_cam, orig_hw=None, max_boxes=2, min_area_ratio=0.008):
    """Threshold normalized Grad-CAM++ heatmap into clean boxes scaled to original image coords."""
    h, w = work_cam.shape[:2]
    orig_h, orig_w = orig_hw or (h, w)
    sx = orig_w / float(w)
    sy = orig_h / float(h)

    max_val = float(work_cam.max())
    if max_val < 0.25:
        return []

    thresh = max(0.50, 0.68 * max_val)
    binary = (work_cam >= thresh).astype(np.uint8) * 255
    k = max(5, (min(h, w) // 80) | 1)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel)
    binary = cv2.morphologyEx(binary, cv2.MORPH_OPEN, kernel)

    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    min_area = h * w * min_area_ratio

    def _to_box(x, y, bw, bh, rank=1.0):
        roi = work_cam[y : y + bh, x : x + bw]
        return {
            "x1": int(max(0, round(x * sx))),
            "y1": int(max(0, round(y * sy))),
            "x2": int(min(orig_w - 1, round((x + bw) * sx))),
            "y2": int(min(orig_h - 1, round((y + bh) * sy))),
            "areaPct": round((bw * bh) / float(h * w) * 100.0, 2),
            "peakScore": round(float(roi.max()) if roi.size else 0.0, 3),
            "_rank": rank,
        }

    candidates = []
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < min_area:
            continue
        x, y, bw, bh = cv2.boundingRect(cnt)
        roi = work_cam[y : y + bh, x : x + bw]
        peak = float(roi.max()) if roi.size else 0.0
        mean_act = float(roi.mean()) if roi.size else 0.0
        candidates.append(_to_box(x, y, bw, bh, rank=peak * (mean_act + 0.1)))

    candidates.sort(key=lambda b: b["_rank"], reverse=True)
    # Fallback: if all contours were filtered as slightly small, box the peak region
    if not candidates:
        contours_any = sorted(contours, key=cv2.contourArea, reverse=True)
        if contours_any:
            x, y, bw, bh = cv2.boundingRect(contours_any[0])
            if bw > 4 and bh > 4:
                candidates.append(_to_box(x, y, bw, bh, rank=1.0))

    top_boxes = []
    for box in candidates[:max_boxes]:
        box.pop("_rank", None)
        top_boxes.append(box)
    return top_boxes


def _slugify_disease(name):
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_") or "finding"


def _format_detector_boxes(xyxy_rows, cls_ids, confs, names, orig_hw, max_per_disease=3):
    """Normalize Ultralytics box outputs into RespiGuard's per-disease box dictionary."""
    orig_h, orig_w = orig_hw
    img_area = float(max(1, orig_h * orig_w))
    grouped = {}
    for coords, cls_id, score in zip(xyxy_rows, cls_ids, confs):
        x1 = int(max(0, min(orig_w - 1, round(float(coords[0])))))
        y1 = int(max(0, min(orig_h - 1, round(float(coords[1])))))
        x2 = int(max(0, min(orig_w - 1, round(float(coords[2])))))
        y2 = int(max(0, min(orig_h - 1, round(float(coords[3])))))
        if x2 <= x1 or y2 <= y1:
            continue
        raw_name = names.get(int(cls_id), str(cls_id)) if isinstance(names, dict) else names[int(cls_id)]
        disease = DETECTOR_CLASS_MAPPING.get(raw_name, raw_name)
        score_f = float(score)
        box = {
            "x1": x1,
            "y1": y1,
            "x2": x2,
            "y2": y2,
            "areaPct": round(((x2 - x1) * (y2 - y1)) / img_area * 100.0, 2),
            "peakScore": round(score_f, 3),
            "source": "supervised_detector",
        }
        grouped.setdefault(disease, []).append(box)
    for disease, items in grouped.items():
        items.sort(key=lambda b: b["peakScore"], reverse=True)
        grouped[disease] = items[:max_per_disease]
    return grouped


def _run_supervised_detector(image_path, orig_hw, detector=None, conf=None, iou=None):
    """Run optional supervised RT-DETR/YOLOv11 detector; returns {} when unavailable or on error."""
    model = detector if detector is not None else DETECTOR_MODEL
    if model is None:
        return {}
    try:
        results = model.predict(
            source=image_path,
            conf=SUPERVISED_DETECTOR_CONF if conf is None else conf,
            iou=SUPERVISED_DETECTOR_IOU if iou is None else iou,
            verbose=False,
        )
        if not results:
            return {}
        res = results[0]
        boxes = getattr(res, "boxes", None)
        if boxes is None or len(boxes) == 0:
            return {}
        xyxy = boxes.xyxy.cpu().numpy() if hasattr(boxes.xyxy, "cpu") else np.asarray(boxes.xyxy)
        cls_ids = boxes.cls.cpu().numpy() if hasattr(boxes.cls, "cpu") else np.asarray(boxes.cls)
        confs = boxes.conf.cpu().numpy() if hasattr(boxes.conf, "cpu") else np.asarray(boxes.conf)
        names = getattr(res, "names", None) or getattr(model, "names", {})
        return _format_detector_boxes(xyxy, cls_ids, confs, names, orig_hw)
    except Exception as exc:
        print(f"[RespiGuard] Supervised detector inference failed ({exc}); using Grad-CAM++ boxes.")
        return {}


def _merge_detection_boxes(gradcam_boxes, supervised_by_disease, disease):
    """Prefer supervised detector boxes for a pathology when present; else keep Grad-CAM++ boxes."""
    sup = (supervised_by_disease or {}).get(disease)
    if sup:
        return sup, "supervised_detector"
    return gradcam_boxes, "gradcam_pp"


def _apply_heatmap_overlay(base_disp_bgr, cam, disp_w, disp_h):
    overlay = base_disp_bgr.copy()
    if cam is not None and float(cam.max()) > 0.01:
        hm_disp = cv2.resize(cam, (disp_w, disp_h), interpolation=cv2.INTER_CUBIC)
        hm_u8 = np.clip(hm_disp * 255.0, 0, 255).astype(np.uint8)
        hm_color = cv2.applyColorMap(hm_u8, cv2.COLORMAP_TURBO)
        alpha = np.clip((hm_disp - 0.12) / 0.88, 0.0, 1.0) * 0.52
        alpha_3 = alpha[..., None]
        overlay = (
            overlay.astype(np.float32) * (1.0 - alpha_3)
            + hm_color.astype(np.float32) * alpha_3
        ).astype(np.uint8)
    else:
        _draw_label_pill(overlay, "No high-activation abnormality regions", 16, 40, (70, 130, 50), 0.55, 1)
    return overlay


def _draw_detection_boxes(canvas, det, color, scale):
    disease = det["disease"]
    conf_pct = f"{det['confidence'] * 100:.1f}%"
    drawn = 0
    for b_idx, box in enumerate(det.get("bboxes", [])):
        x1 = int(round(box["x1"] * scale))
        y1 = int(round(box["y1"] * scale))
        x2 = int(round(box["x2"] * scale))
        y2 = int(round(box["y2"] * scale))
        cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 2)
        lbl = f"{disease} {conf_pct}" if b_idx == 0 else f"{disease} #{b_idx + 1}"
        _draw_label_pill(canvas, lbl, x1, max(24, y1 - 2), color, 0.50, 1)
        drawn += 1
    return drawn


def _elliptical_thorax_mask_crop(side=512):
    yy, xx = np.ogrid[:side, :side]
    cx, cy = side * 0.50, side * 0.48
    rx, ry = side * 0.40, side * 0.43
    dist = ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2
    mask = (dist <= 1.0).astype(np.float32)
    k = max(15, int(side * 0.06) | 1)
    return cv2.GaussianBlur(mask, (k, k), 0)


def _compute_thorax_mask_work(image_path, tensors, work_hw, crop_box_orig, work_scale, prob_thresh=0.30):
    """Build soft-feathered thoracic cavity mask (PSPNet convex hull + dilation, elliptical fallback)."""
    work_h, work_w = work_hw
    x0, y0, side = crop_box_orig
    wx0 = int(round(x0 * work_scale))
    wy0 = int(round(y0 * work_scale))
    wside = max(8, int(round(side * work_scale)))
    wx2 = min(work_w, wx0 + wside)
    wy2 = min(work_h, wy0 + wside)
    cw, ch = max(1, wx2 - wx0), max(1, wy2 - wy0)

    mask_crop = None
    source = "elliptical_fallback"

    if SEG_MODEL is not None:
        try:
            if "resnet50" in tensors:
                seg_t = tensors["resnet50"]
            else:
                seg_t, _, _ = _preprocess_image(image_path, 512)
            with torch.no_grad():
                if DEVICE.type == "cuda":
                    with torch.amp.autocast("cuda", dtype=torch.float16):
                        seg_logits = SEG_MODEL(seg_t)
                    seg_probs = torch.sigmoid(seg_logits.float())[0].cpu().numpy()
                else:
                    seg_probs = torch.sigmoid(SEG_MODEL(seg_t))[0].cpu().numpy()

            core_names = [
                "Left Lung",
                "Right Lung",
                "Left Hilus Pulmonis",
                "Right Hilus Pulmonis",
                "Heart",
                "Aorta",
                "Mediastinum",
                "Weasand",
            ]
            valid_idx = [SEG_TARGET_IDX[n] for n in core_names if n in SEG_TARGET_IDX]
            if valid_idx:
                union_prob = np.maximum.reduce([seg_probs[i] for i in valid_idx])
                binary = (union_prob >= prob_thresh).astype(np.uint8)
                coverage = float(binary.mean())
                if 0.12 <= coverage <= 0.92:
                    # Convex hull covers central mediastinum/retrocardiac/hila without bleeding into arms
                    pts = cv2.findNonZero(binary)
                    if pts is not None:
                        hull = cv2.convexHull(pts)
                        hull_mask = np.zeros_like(binary)
                        cv2.fillConvexPoly(hull_mask, hull, 1)
                        dk = max(13, int(512 * 0.045) | 1)
                        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (dk, dk))
                        dilated = cv2.dilate(hull_mask, kernel, iterations=1).astype(np.float32)
                        fk = max(15, int(512 * 0.05) | 1)
                        mask_crop = np.clip(cv2.GaussianBlur(dilated, (fk, fk), 0), 0.0, 1.0)
                        source = "pspnet"
        except Exception as exc:
            print(f"[RespiGuard] PSPNet mask failed ({exc}); using elliptical fallback.")

    if mask_crop is None:
        mask_crop = _elliptical_thorax_mask_crop(512)
        source = "elliptical_fallback"

    crop_resized = cv2.resize(mask_crop, (cw, ch), interpolation=cv2.INTER_LINEAR)
    work_mask = np.zeros((work_h, work_w), dtype=np.float32)
    work_mask[wy0:wy2, wx0:wx2] = np.clip(crop_resized, 0.0, 1.0)
    return work_mask, source


def predict_disease(image_path, model_mode="ensemble", confidence_threshold=0.5, max_findings=6):
    """Run single-model or dual-resolution ensemble inference + Grad-CAM++ localization."""
    t0 = time.perf_counter()
    active_mode, active_keys, model_label = _resolve_active_models(model_mode)

    with _MODEL_LOCK:
        tensors = {}
        per_model_preds = {}
        orig_hw = None
        crop_box = None

        for key in active_keys:
            res = MODEL_SPECS[key]["resolution"]
            if key == "vit":
                t_img, orig_hw, crop_box = _preprocess_image_vit(image_path, res)
            else:
                t_img, orig_hw, crop_box = _preprocess_image(image_path, res)
            tensors[key] = t_img
            per_model_preds[key] = _predict_single_model(key, t_img)

        # Fuse calibrated probabilities over valid labels (automatically skipping ResNet NaN thresholds)
        all_pathologies = set()
        for preds in per_model_preds.values():
            all_pathologies.update(preds.keys())

        fused_by_disease = {}
        for pathology in all_pathologies:
            num = 0.0
            den = 0.0
            model_scores = {}
            model_indices = {}
            for key in active_keys:
                if pathology in per_model_preds[key]:
                    prob, idx = per_model_preds[key][pathology]
                    w = MODEL_SPECS[key]["weight"]
                    num += prob * w
                    den += w
                    model_scores[key] = round(prob, 4)
                    model_indices[key] = idx
            if den == 0:
                continue

            fused_prob = num / den
            mapped = CLASS_MAPPING.get(pathology, pathology)

            # Combine Nodule and Mass by keeping the stronger signal
            existing = fused_by_disease.get(mapped)
            if existing is None or fused_prob > existing["confidence"]:
                fused_by_disease[mapped] = {
                    "disease": mapped,
                    "rawPathology": pathology,
                    "confidence": float(fused_prob),
                    "modelScores": model_scores,
                    "modelIndices": model_indices,
                }

        selected = [v for v in fused_by_disease.values() if v["confidence"] >= confidence_threshold]
        is_borderline = False
        if not selected and fused_by_disease:
            top_item = max(fused_by_disease.values(), key=lambda v: v["confidence"])
            if top_item["confidence"] >= 0.35:
                selected = [top_item]
                is_borderline = True

        selected.sort(key=lambda v: v["confidence"], reverse=True)
        selected = selected[:max_findings]

        # Build Grad-CAM++ heatmaps & contour bounding boxes at capped working resolution (fast!)
        work_hw, work_scale = _compute_work_hw(orig_hw, max_side=768)
        combined_cam = np.zeros(work_hw, dtype=np.float32)
        per_pathology_cams = {}
        detections = []

        # Run thorax segmentation & optional supervised detector only when >=1 pathology is selected
        if selected:
            thorax_mask, mask_source = _compute_thorax_mask_work(
                image_path, tensors, work_hw, crop_box, work_scale
            )
            supervised_by_disease = _run_supervised_detector(image_path, orig_hw)
        else:
            thorax_mask, mask_source = None, "none"
            supervised_by_disease = {}

        used_supervised = False
        for det in selected:
            cam_parts = []
            cam_weights = []
            for key in active_keys:
                if key in det["modelIndices"]:
                    cam_small = _compute_gradcam_pp(key, tensors[key], det["modelIndices"][key])
                    cam_work = _map_cam_to_work_image(cam_small, work_hw, crop_box, work_scale)
                    cam_parts.append(cam_work)
                    cam_weights.append(MODEL_SPECS[key]["weight"])

            if cam_parts:
                w_sum = sum(cam_weights)
                fused_cam = sum(c * w for c, w in zip(cam_parts, cam_weights)) / w_sum
                if thorax_mask is not None:
                    masked_cam = fused_cam * thorax_mask
                    # Only apply mask if meaningful activation survives inside thorax
                    if float(masked_cam.max()) > 1e-4:
                        fused_cam = masked_cam
                cmax = float(fused_cam.max())
                if cmax > 1e-6:
                    fused_cam /= cmax
                gradcam_boxes = _extract_bounding_boxes(fused_cam, orig_hw=orig_hw, max_boxes=2)
                per_pathology_cams[det["disease"]] = fused_cam
                # Weight into global heatmap by confidence so dominant pathologies lead visually
                combined_cam = np.maximum(combined_cam, fused_cam * min(1.0, det["confidence"] + 0.15))
            else:
                gradcam_boxes = []

            boxes, box_source = _merge_detection_boxes(gradcam_boxes, supervised_by_disease, det["disease"])
            if box_source == "supervised_detector":
                used_supervised = True

            detections.append(
                {
                    "disease": det["disease"],
                    "slug": _slugify_disease(det["disease"]),
                    "confidence": round(float(det["confidence"]), 4),
                    "borderline": is_borderline,
                    "location": get_anatomical_location(det["disease"]),
                    "modelScores": det["modelScores"],
                    "bboxes": boxes,
                    "boxSource": box_source,
                    "recommendations": get_disease_recommendations(det["disease"]),
                }
            )

        # Normalize global combined heatmap
        cmax = float(combined_cam.max())
        if cmax > 1e-6:
            combined_cam /= cmax

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    mask_tag = "PSPNet thorax-masked" if mask_source == "pspnet" else "elliptical thorax-masked" if mask_source == "elliptical_fallback" else "unmasked"
    if used_supervised:
        loc_method = f"Supervised detector ({os.path.basename(SUPERVISED_DETECTOR_PATH)}) + Grad-CAM++ ({mask_tag})"
    else:
        loc_method = f"Grad-CAM++ ({mask_tag}, weakly-supervised)"
    return {
        "detections": detections,
        "combinedHeatmap": combined_cam,
        "perPathologyHeatmaps": per_pathology_cams,
        "modelMode": active_mode,
        "modelLabel": model_label,
        "device": DEVICE_NAME,
        "inferenceMs": elapsed_ms,
        "maskSource": mask_source,
        "localizationMethod": loc_method,
    }


def _resize_for_display(img, max_height=760):
    h, w = img.shape[:2]
    if h <= max_height:
        return img
    scale = max_height / float(h)
    return cv2.resize(img, (int(w * scale), max_height), interpolation=cv2.INTER_AREA)


def _draw_label_pill(canvas, text, x, y, color_bgr, font_scale=0.58, thickness=1):
    font = cv2.FONT_HERSHEY_SIMPLEX
    (tw, th), baseline = cv2.getTextSize(text, font, font_scale, thickness)
    pad = 5
    h, w = canvas.shape[:2]
    px1 = max(0, min(x, w - tw - pad * 2 - 1))
    py2 = max(th + pad * 2, y)
    py1 = max(0, py2 - th - pad * 2)
    px2 = min(w - 1, px1 + tw + pad * 2)
    cv2.rectangle(canvas, (px1, py1), (px2, py2), color_bgr, -1)
    cv2.putText(canvas, text, (px1 + pad, py2 - pad - baseline // 2), font, font_scale, (255, 255, 255), thickness, cv2.LINE_AA)


def render_visualizations(
    image_path,
    detections,
    combined_heatmap,
    annotated_path,
    heatmap_path,
    composite_path,
    model_label="",
    device_name="",
    inference_ms=0.0,
    per_pathology_cams=None,
    out_dir=None,
    report_uid=None,
):
    """Render combined and per-pathology annotated bounding-box & Grad-CAM++ heatmap views."""
    base = cv2.imread(image_path)
    if base is None:
        raise ValueError(f"Could not load image with OpenCV: {image_path}")

    h, w = base.shape[:2]
    gray = cv2.cvtColor(base, cv2.COLOR_BGR2GRAY)
    base_bgr = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)

    disp_h = min(h, 760)
    scale = disp_h / float(h)
    disp_w = int(round(w * scale))

    base_disp = cv2.resize(base_bgr, (disp_w, disp_h), interpolation=cv2.INTER_AREA)
    annotated = base_disp.copy()
    heatmap_overlay = _apply_heatmap_overlay(base_disp, combined_heatmap, disp_w, disp_h)

    box_count = 0
    per_pathology_paths = {}
    if not detections:
        _draw_label_pill(annotated, "No significant findings (>=50% threshold)", 16, 40, (70, 130, 50), 0.55, 1)
    else:
        for i, det in enumerate(detections):
            color = BOX_PALETTE_BGR[i % len(BOX_PALETTE_BGR)]
            box_count += _draw_detection_boxes(annotated, det, color, scale)

            if out_dir and report_uid:
                slug = det.get("slug") or _slugify_disease(det["disease"])
                p_cam = (per_pathology_cams or {}).get(det["disease"])
                p_hm_path = os.path.join(out_dir, f"{report_uid}_hm_{slug}.png")
                p_ann_path = os.path.join(out_dir, f"{report_uid}_ann_{slug}.png")

                p_hm = _apply_heatmap_overlay(base_disp, p_cam, disp_w, disp_h)
                cv2.imwrite(p_hm_path, p_hm)

                p_ann = base_disp.copy()
                if det.get("bboxes"):
                    _draw_detection_boxes(p_ann, det, color, scale)
                else:
                    _draw_label_pill(p_ann, f"{det['disease']}: diffuse attention", 16, 40, color, 0.52, 1)
                cv2.imwrite(p_ann_path, p_ann)
                per_pathology_paths[slug] = {"heatmapPath": p_hm_path, "annotatedPath": p_ann_path}

    cv2.imwrite(annotated_path, annotated)
    cv2.imwrite(heatmap_path, heatmap_overlay)

    # 3. Side-by-side Composite Panel with Header & Footer Bar
    gap = 12
    header_h = 46
    footer_h = 34
    comp_w = disp_w * 2 + gap * 3
    comp_h = disp_h + header_h + footer_h + gap
    composite = np.full((comp_h, comp_w, 3), (36, 47, 54), dtype=np.uint8)

    composite[header_h : header_h + disp_h, gap : gap + disp_w] = annotated
    composite[header_h : header_h + disp_h, gap * 2 + disp_w : gap * 2 + disp_w * 2] = heatmap_overlay

    font = cv2.FONT_HERSHEY_SIMPLEX
    cv2.putText(
        composite,
        f"Bounding Boxes ({box_count} region{'s' if box_count != 1 else ''})",
        (gap + 8, 30),
        font,
        0.65,
        (255, 255, 255),
        2,
        cv2.LINE_AA,
    )
    cv2.putText(
        composite,
        "Grad-CAM++ Heatmap Overlay",
        (gap * 2 + disp_w + 8, 30),
        font,
        0.65,
        (255, 255, 255),
        2,
        cv2.LINE_AA,
    )

    # Subtle colorbar inside footer right (Low on left/blue, High on right/red)
    cb_w = min(140, max(90, disp_w // 3))
    cb_h = 12
    cb_x = comp_w - gap - cb_w - 38
    cb_y = header_h + disp_h + 15
    grad = np.linspace(0, 255, cb_w, dtype=np.uint8)[None, :]
    cb = cv2.applyColorMap(np.repeat(grad, cb_h, axis=0), cv2.COLORMAP_TURBO)
    composite[cb_y : cb_y + cb_h, cb_x : cb_x + cb_w] = cb
    cv2.putText(composite, "Low", (cb_x - 30, cb_y + 10), font, 0.40, (210, 220, 226), 1, cv2.LINE_AA)
    cv2.putText(composite, "High", (cb_x + cb_w + 6, cb_y + 10), font, 0.40, (210, 220, 226), 1, cv2.LINE_AA)

    footer_text = f"{model_label} | {device_name} | {inference_ms:.0f} ms | Grad-CAM++"
    max_footer_px = max(120, cb_x - 50 - gap)
    fscale = 0.44
    (fw, _), _ = cv2.getTextSize(footer_text, font, fscale, 1)
    if fw > max_footer_px:
        fscale = 0.36
        (fw, _), _ = cv2.getTextSize(footer_text, font, fscale, 1)
        if fw > max_footer_px:
            footer_text = f"{device_name} | {inference_ms:.0f} ms | Grad-CAM++ localization"
    cv2.putText(
        composite,
        footer_text,
        (gap + 4, header_h + disp_h + 25),
        font,
        fscale,
        (210, 232, 240),
        1,
        cv2.LINE_AA,
    )

    cv2.imwrite(composite_path, composite)
    return box_count, per_pathology_paths


def get_disease_recommendations(disease):
    recommendations = {
        "Aortic enlargement": [
            "Cardiac evaluation recommended",
            "Consider echocardiogram",
            "Monitor blood pressure",
        ],
        "Atelectasis": [
            "Chest physiotherapy may be beneficial",
            "Follow-up imaging to monitor resolution",
            "Evaluate for underlying causes",
        ],
        "Cardiomegaly": [
            "Complete cardiac workup recommended",
            "Evaluate for underlying heart conditions",
            "Consider ECG and echocardiogram",
            "Monitor blood pressure and symptoms",
        ],
        "Consolidation": [
            "Evaluate for infectious vs non-infectious pneumonia",
            "Follow-up chest X-ray recommended",
            "Monitor respiratory status and consider sputum culture",
        ],
        "Pleural effusion": [
            "Evaluate for underlying cause",
            "Consider ultrasound or thoracentesis if clinically indicated",
            "Monitor respiratory status and follow-up imaging",
        ],
        "Pulmonary Edema": [
            "Assess cardiac function and volume status",
            "Consider diuretic therapy if clinically indicated",
            "Evaluate renal function",
        ],
        "Pneumothorax": [
            "Urgent clinical evaluation (chest tube if large/tension)",
            "Monitor oxygen saturation continuously",
            "Serial chest X-rays recommended",
        ],
        "Infiltration": [
            "Correlate clinically for infection or inflammation",
            "Monitor temperature and white blood cell count",
            "Follow-up imaging to track resolution",
        ],
        "Emphysema": [
            "Smoking/exposure cessation counseling",
            "Pulmonary function tests (PFTs)",
            "Consider bronchodilator therapy / pulmonary rehab",
        ],
        "Pneumonia": [
            "Correlate with fever, cough, and labs",
            "Consider empiric antibiotic therapy if clinically confirmed",
            "Follow-up chest radiograph after treatment",
        ],
        "Nodule-Mass": [
            "Compare with prior chest imaging",
            "Consider CT chest for further characterization",
            "Pulmonology referral if suspicious",
        ],
        "Lung Lesion": [
            "Consider CT chest for further evaluation",
            "Compare with prior radiographs",
        ],
        "Lung Opacity": [
            "Evaluate infectious vs non-infectious etiology",
            "Follow-up imaging to ensure resolution",
        ],
        "Fracture": [
            "Correlate with trauma history and localized tenderness",
            "Consider dedicated rib/bone views or CT if indicated",
        ],
        "Hernia": [
            "Correlate with GI/respiratory symptoms",
            "Consider lateral view or CT chest if symptomatic",
        ],
        "Pleural thickening": [
            "Document occupational exposure history (dust/asbestos)",
            "CT chest if symptomatic or progressive",
        ],
        "Pulmonary fibrosis": [
            "Refer to pulmonologist",
            "PFTs to assess restrictive pattern",
            "High-resolution CT (HRCT) chest",
        ],
        "Enlarged Cardiomediastinum": [
            "Evaluate mediastinal contours with PA/lateral view or CT",
            "Correlate with cardiac and vascular history",
        ],
    }
    dl = disease.lower()
    for key, val in recommendations.items():
        if key.lower() == dl:
            return val
    return ["Clinical correlation recommended"]


def get_anatomical_location(disease):
    locations = {
        "Aortic enlargement": "Mediastinum - Aortic region",
        "Atelectasis": "Dependent portions of lung fields",
        "Calcification": "Variable locations in lung fields",
        "Cardiomegaly": "Cardiac silhouette",
        "Consolidation": "Lung parenchyma (focal/lobar)",
        "ILD": "Bilateral lung fields",
        "Infiltration": "Variable lung parenchyma",
        "Lung Opacity": "Variable locations in lung fields",
        "Lung Lesion": "Focal area in lung fields",
        "Nodule-Mass": "Focal area in lung fields",
        "Other lesion": "Variable location",
        "Pleural effusion": "Pleural space / costophrenic angles",
        "Pleural thickening": "Pleural surfaces / apices",
        "Pneumothorax": "Pleural space / peripheral lung edge",
        "Pulmonary fibrosis": "Bilateral interstitial lung fields",
        "Pulmonary Edema": "Bilateral perihilar / lower lung zones",
        "Emphysema": "Bilateral hyperinflated lung fields",
        "Pneumonia": "Focal or multifocal lung parenchyma",
        "Enlarged Cardiomediastinum": "Mediastinum / cardiac silhouette",
        "Hernia": "Diaphragmatic / retrocardiac region",
        "Fracture": "Thoracic osseous structures (ribs/clavicle)",
    }
    return locations.get(disease, "Location not specified")


def generate_medical_report(
    image_path,
    detections,
    patient_id="Unknown",
    model_label="",
    device_name="",
    inference_ms=0.0,
    patient_meta=None,
):
    meta = patient_meta or {}
    current_date = meta.get("examDate") or datetime.datetime.now().strftime("%Y-%m-%d")
    patient_name = meta.get("patientName", "N/A")
    age = meta.get("age", "N/A")
    gender = meta.get("gender", "N/A")

    lines = [
        "=" * 80,
        "                    RESPIGUARD AI — CHEST X-RAY REPORT",
        "=" * 80,
        f"PATIENT ID:   {patient_id}    NAME: {patient_name}",
        f"AGE / GENDER: {age} / {gender}    EXAM DATE: {current_date}",
        f"IMAGE:        {os.path.basename(image_path)}",
        f"MODEL:        {model_label}",
        f"HARDWARE:     {device_name} ({inference_ms:.0f} ms)",
        "LOCALIZATION: Grad-CAM++ weakly-supervised heatmaps & bounding boxes",
        "",
        "=" * 80,
        "FINDINGS:",
        "=" * 80,
    ]

    if detections:
        for det in detections:
            disease = det["disease"]
            conf = det["confidence"]
            note = " [borderline <50%]" if det.get("borderline") else ""
            lines.append(f"\n{disease.upper()}{note}:")
            lines.append(f"- Calibrated Confidence: {conf * 100:.1f}% ({conf:.2f})")
            if det.get("modelScores"):
                scores_str = ", ".join(
                    f"{k}={v * 100:.1f}%" for k, v in det["modelScores"].items()
                )
                lines.append(f"- Model Agreement:       {scores_str}")
            lines.append(f"- Typical Region:        {det['location']}")
            boxes = det.get("bboxes", [])
            if boxes:
                b_str = "; ".join(
                    f"[{b['x1']},{b['y1']},{b['x2']},{b['y2']}] ({b['areaPct']}% area)"
                    for b in boxes
                )
                lines.append(f"- Grad-CAM++ Boxes:      {b_str}")
            else:
                lines.append("- Grad-CAM++ Boxes:      Diffuse / below contour threshold")
    else:
        lines.append("No significant findings detected above the 50% calibrated operating threshold.")

    lines.extend(["", "=" * 80, "IMPRESSION:", "=" * 80])
    if detections:
        primary = detections[0]
        p_conf = primary["confidence"]
        conf_lvl = "high" if p_conf >= 0.75 else "moderate" if p_conf >= 0.5 else "borderline"
        summary = (
            f"Primary AI finding: {primary['disease'].upper()} "
            f"({conf_lvl} calibrated score: {p_conf * 100:.1f}%), typically involving the "
            f"{primary['location'].lower()}."
        )
        if len(detections) > 1:
            others = ", ".join(
                f"{d['disease']} ({d['confidence'] * 100:.1f}%)" for d in detections[1:]
            )
            summary += f" Additional detected findings: {others}."
        summary += (
            " Highlighted bounding boxes and Grad-CAM++ heatmaps show attention regions "
            "derived from weakly-supervised classification gradients and require clinical "
            "correlation by a qualified radiologist or physician."
        )
        lines.append(summary)
    else:
        lines.append(
            "Chest radiograph shows no pathology exceeding calibrated detection thresholds. "
            "Routine clinical follow-up is recommended if symptoms persist."
        )

    lines.extend(["", "=" * 80, "RECOMMENDATIONS:", "=" * 80])
    if detections:
        for det in detections:
            lines.append(f"\nFor {det['disease'].upper()}:")
            for idx, rec in enumerate(det.get("recommendations", []), 1):
                lines.append(f"  {idx}. {rec}")
    else:
        lines.append("  1. Correlate with patient symptoms and occupational exposure history.")

    lines.extend(
        [
            "",
            "=" * 80,
            "Computer-generated preliminary report — NOT a standalone medical diagnosis.",
            "=" * 80,
        ]
    )
    return "\n".join(lines)


def generate_pdf_report(
    composite_path,
    detections,
    patient_id="Unknown",
    patient_meta=None,
    model_label="",
    device_name="",
    inference_ms=0.0,
    pdf_path=None,
    review_info=None,
):
    meta = patient_meta or {}
    doc = SimpleDocTemplate(
        pdf_path,
        pagesize=A4,
        rightMargin=36,
        leftMargin=36,
        topMargin=32,
        bottomMargin=32,
    )
    styles = getSampleStyleSheet()
    elements = []

    banner_style = ParagraphStyle(
        "Banner",
        parent=styles["Heading1"],
        textColor=colors.white,
        fontSize=17,
        spaceAfter=2,
    )
    sub_style = ParagraphStyle(
        "SubBanner",
        parent=styles["Normal"],
        textColor=colors.HexColor("#d4f1f9"),
        fontSize=9,
    )
    section_style = ParagraphStyle(
        "Section",
        parent=styles["Heading2"],
        textColor=colors.HexColor("#105c70"),
        fontSize=12,
        spaceBefore=10,
        spaceAfter=5,
    )
    small_style = ParagraphStyle(
        "Small",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#243b45"),
    )

    # Header banner
    banner_tbl = Table(
        [
            [
                Paragraph("RespiGuard AI — Thoracic Imaging Report", banner_style),
            ],
            [
                Paragraph(
                    f"Generated: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  |  "
                    f"Model: {model_label}  |  {device_name} ({inference_ms:.0f} ms)",
                    sub_style,
                )
            ],
        ],
        colWidths=[7.25 * inch],
    )
    banner_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#105c70")),
                ("LEFTPADDING", (0, 0), (-1, -1), 14),
                ("RIGHTPADDING", (0, 0), (-1, -1), 14),
                ("TOPPADDING", (0, 0), (0, 0), 10),
                ("BOTTOMPADDING", (0, 1), (0, 1), 10),
            ]
        )
    )
    elements.append(banner_tbl)
    elements.append(Spacer(1, 10))

    # Metadata grid
    meta_rows = [
        [
            Paragraph(f"<b>Patient ID:</b> {patient_id}", small_style),
            Paragraph(f"<b>Name:</b> {meta.get('patientName', 'N/A')}", small_style),
            Paragraph(f"<b>Age / Gender:</b> {meta.get('age', 'N/A')} / {meta.get('gender', 'N/A')}", small_style),
        ],
        [
            Paragraph(f"<b>Exam Date:</b> {meta.get('examDate', 'N/A')}", small_style),
            Paragraph(f"<b>Doctor:</b> {meta.get('doctorName', 'N/A')}", small_style),
            Paragraph("<b>Localization:</b> Grad-CAM++ Boxes", small_style),
        ],
    ]
    meta_tbl = Table(meta_rows, colWidths=[2.3 * inch, 2.55 * inch, 2.4 * inch])
    meta_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f0f8fa")),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#bceaf6")),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#dceef4")),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(meta_tbl)
    elements.append(Spacer(1, 10))

    # Embedded side-by-side image preserving aspect ratio
    elements.append(Paragraph("Annotated Bounding Boxes & Grad-CAM++ Heatmap", section_style))
    if composite_path and os.path.exists(composite_path):
        img_cv = cv2.imread(composite_path)
        if img_cv is not None:
            ih, iw = img_cv.shape[:2]
            max_w = 7.25 * inch
            max_h = 3.9 * inch
            aspect = iw / float(ih)
            draw_w = max_w
            draw_h = draw_w / aspect
            if draw_h > max_h:
                draw_h = max_h
                draw_w = draw_h * aspect
            elements.append(RLImage(composite_path, width=draw_w, height=draw_h))
    elements.append(Spacer(1, 8))

    # Findings table
    elements.append(Paragraph("AI Findings & Localization Summary", section_style))
    if detections:
        table_data = [["Pathology", "Confidence", "Model Scores", "Region", "Grad-CAM++ Boxes"]]
        for det in detections:
            scores_txt = "\n".join(
                f"{k}: {v * 100:.1f}%" for k, v in det.get("modelScores", {}).items()
            )
            boxes = det.get("bboxes", [])
            box_txt = (
                "\n".join(f"[{b['x1']},{b['y1']},{b['x2']},{b['y2']}]" for b in boxes)
                if boxes
                else "Diffuse"
            )
            lbl = det["disease"] + ("*" if det.get("borderline") else "")
            table_data.append(
                [
                    Paragraph(f"<b>{lbl}</b>", small_style),
                    Paragraph(f"{det['confidence'] * 100:.1f}%", small_style),
                    Paragraph(scores_txt.replace("\n", "<br/>"), small_style),
                    Paragraph(det["location"], small_style),
                    Paragraph(box_txt.replace("\n", "<br/>"), small_style),
                ]
            )
        ftbl = Table(
            table_data,
            colWidths=[1.35 * inch, 0.8 * inch, 1.45 * inch, 1.75 * inch, 1.9 * inch],
            repeatRows=1,
        )
        ftbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#105c70")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, 0), 8.5),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f4fafc")]),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("PADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        elements.append(ftbl)
    else:
        elements.append(
            Paragraph(
                "No pathologies exceeded the calibrated 50% operating threshold.",
                styles["Normal"],
            )
        )

    # Recommendations
    elements.append(Spacer(1, 8))
    elements.append(Paragraph("Clinical Recommendations", section_style))
    if detections:
        for det in detections[:4]:
            recs = " • ".join(det.get("recommendations", []))
            elements.append(Paragraph(f"<b>{det['disease']}:</b> {recs}", small_style))
            elements.append(Spacer(1, 3))
    else:
        elements.append(
            Paragraph(
                "Routine follow-up recommended. Correlate with symptoms and prior imaging.",
                small_style,
            )
        )

    # Physician Review & Sign-Off block (when signed off)
    if review_info and review_info.get("status") and review_info.get("status") != "pending":
        elements.append(Spacer(1, 10))
        elements.append(Paragraph("Physician Review & Sign-Off", section_style))
        status_meta = {
            "confirmed": ("CONFIRMED", "#dcfce7", "#166534"),
            "false_positive": ("FALSE POSITIVE / OVERRIDDEN", "#fee2e2", "#991b1b"),
            "follow_up": ("FOLLOW-UP / CT RECOMMENDED", "#fef3c7", "#92400e"),
        }
        status_label, bg_hex, fg_hex = status_meta.get(
            review_info["status"], (str(review_info["status"]).upper(), "#e2e8f0", "#334155")
        )
        reviewer = xml_escape(str(review_info.get("reviewerName") or "Physician"))
        reviewed_at = xml_escape(str(review_info.get("reviewedAt") or ""))
        notes_raw = str(review_info.get("notes") or "").strip()
        notes_html = xml_escape(notes_raw).replace("\n", "<br/>") if notes_raw else "No additional notes recorded."

        rev_tbl = Table(
            [
                [
                    Paragraph(f"<b>Status:</b> <font color='{fg_hex}'><b>{status_label}</b></font>", small_style),
                    Paragraph(f"<b>Reviewed By:</b> {reviewer}", small_style),
                    Paragraph(f"<b>Signed At:</b> {reviewed_at}", small_style),
                ],
                [
                    Paragraph(f"<b>Clinical Notes:</b> {notes_html}", small_style),
                    "",
                    "",
                ],
            ],
            colWidths=[2.6 * inch, 2.45 * inch, 2.2 * inch],
        )
        rev_tbl.setStyle(
            TableStyle(
                [
                    ("SPAN", (0, 1), (2, 1)),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(bg_hex)),
                    ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#f8fafc")),
                    ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor(fg_hex)),
                    ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                    ("PADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        elements.append(rev_tbl)

    # Disclaimer
    elements.append(Spacer(1, 10))
    disclaimer_style = ParagraphStyle(
        "Disclaimer",
        parent=styles["Normal"],
        fontSize=7.8,
        textColor=colors.HexColor("#475569"),
        leading=10,
    )
    elements.append(
        Paragraph(
            "<b>Note on Localization & AI Assistance:</b> Bounding boxes and heatmaps are "
            "generated via weakly-supervised Grad-CAM++ attention gradients (not radiologist-labeled "
            "detection boxes). Findings are preliminary decision-support outputs and require "
            "verification by a qualified physician.",
            disclaimer_style,
        )
    )

    doc.build(elements)
    return pdf_path


def run_model(
    image_path,
    patient_id="Unknown",
    report_uid=None,
    model_mode="ensemble",
    patient_meta=None,
    output_dir=None,
):
    base_dir = os.path.abspath(os.path.dirname(__file__))
    out_dir = output_dir or os.path.join(base_dir, "temp_images")
    os.makedirs(out_dir, exist_ok=True)
    uid = report_uid or str(patient_id)

    pred = predict_disease(image_path, model_mode=model_mode)
    detections = pred["detections"]
    combined_hm = pred["combinedHeatmap"]

    annotated_path = os.path.join(out_dir, f"{uid}_annotated.png")
    heatmap_path = os.path.join(out_dir, f"{uid}_heatmap.png")
    composite_path = os.path.join(out_dir, f"{uid}_composite.png")
    txt_path = os.path.join(out_dir, f"{uid}_report.txt")
    pdf_path = os.path.join(out_dir, f"{uid}_report.pdf")

    box_count, per_pathology_paths = render_visualizations(
        image_path,
        detections,
        combined_hm,
        annotated_path=annotated_path,
        heatmap_path=heatmap_path,
        composite_path=composite_path,
        model_label=pred["modelLabel"],
        device_name=pred["device"],
        inference_ms=pred["inferenceMs"],
        per_pathology_cams=pred.get("perPathologyHeatmaps"),
        out_dir=out_dir,
        report_uid=uid,
    )

    for det in detections:
        slug = det.get("slug") or _slugify_disease(det["disease"])
        det["slug"] = slug
        if slug in per_pathology_paths:
            det["heatmapPath"] = per_pathology_paths[slug]["heatmapPath"]
            det["annotatedPath"] = per_pathology_paths[slug]["annotatedPath"]

    report = generate_medical_report(
        image_path,
        detections,
        patient_id=patient_id,
        model_label=pred["modelLabel"],
        device_name=pred["device"],
        inference_ms=pred["inferenceMs"],
        patient_meta=patient_meta,
    )
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(report)

    generate_pdf_report(
        composite_path,
        detections,
        patient_id=patient_id,
        patient_meta=patient_meta,
        model_label=pred["modelLabel"],
        device_name=pred["device"],
        inference_ms=pred["inferenceMs"],
        pdf_path=pdf_path,
    )

    primary_diagnosis = detections[0]["disease"] if detections else "No significant findings"
    confidence_score = round(detections[0]["confidence"], 4) if detections else 0.0

    return {
        "text": report,
        "pdfPath": pdf_path,
        "annotatedPath": annotated_path,
        "heatmapPath": heatmap_path,
        "compositePath": composite_path,
        "txtPath": txt_path,
        "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "detections": detections,
        "primaryDiagnosis": primary_diagnosis,
        "confidenceScore": confidence_score,
        "modelMode": pred["modelMode"],
        "modelLabel": pred["modelLabel"],
        "device": pred["device"],
        "inferenceMs": pred["inferenceMs"],
        "boxCount": box_count,
        "maskSource": pred.get("maskSource", "none"),
        "localizationMethod": pred["localizationMethod"],
    }


if os.environ.get("RESPIGUARD_SKIP_WARMUP", "false").lower() != "true":
    _warmup_models()
