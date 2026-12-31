# RespiGuard AI — Explainable Chest X-Ray Screening Platform

RespiGuard AI upgrades the original React + Flask + PyTorch prototype into an end-to-end **multi-resolution chest X-ray screening and explainability pipeline** with **Grad-CAM++ heatmaps, contour bounding boxes, structured PDF reports, JWT auth, and live SQLite analytics**.

---

## Architecture & Workflow

```mermaid
flowchart LR
  U[Doctor Browser / React 19] -->|JWT Login| API[Flask API + SQLAlchemy]
  U -->|Upload X-Ray JPG/PNG| API
  API --> Q[Pending Scan Queue]
  Q --> E[Dual-Model Ensemble]
  subgraph AI["AI Detection & Explainability Engine"]
    E --> R["ResNet-50 (512x512, weight 0.65)\nVinDr-CXR cohort, layer4 16x16"]
    E --> D["DenseNet-121 (224x224, weight 0.35)\nMulti-cohort, denseblock4 7x7"]
    R --> F["Calibrated Score Fusion\n(skips ResNet NaN thresholds)"]
    D --> F
    R --> G["Pre-logit Grad-CAM++\n(aspect-correct crop projection)"]
    D --> G
    G --> B["Adaptive Threshold + Morphology\nContour Bounding Boxes + TURBO Heatmap"]
  end
  B --> P["ReportLab PDF + Side-by-Side PNG"]
  P --> DB[(SQLite: Patients, Scans, Feedback)]
  DB --> UI["Final Report / History / Live Analytics"]
```

### Why This Design (Honest Engineering Tradeoff)
- The local `flask-backend/vindr_images/` dump contains **18,000 images (15,000 train / 3,000 test) without CSV bounding-box annotations**, so supervised detector training (YOLO / RT-DETR) requires downloading VinDr-CXR `train.csv` separately.
- **Upgrade over the original repo:**
  - Replaced the stalled custom CNN (`weights.pth`, stuck at `0.05` confidence) and plain-text-only `densenet121` view with a **Multi-Resolution Ensemble** (`resnet50-res512-all` + `densenet121-res224-all`) calibrated with `op_norm` (automatically masking `NaN` thresholds on `Lung Lesion` and `Enlarged Cardiomediastinum` where only DenseNet-121 is valid).
  - Restored **heatmaps and bounding boxes** using **Grad-CAM++** on **raw pre-sigmoid logits** (avoiding sigmoid/piecewise saturation), mapped accurately back through the exact `XRayCenterCrop` square box to original image coordinates.
  - Added **model-mode switching** (`ensemble`, `resnet50`, `densenet121`) in **Pending Queue** and **Test Lab** for direct side-by-side comparison.
  - Note: Grad-CAM++ boxes are **weakly-supervised attention localizations**, not radiologist-labeled ground-truth detections. Once VinDr-CXR `train.csv` is available, a supervised detector (e.g., RT-DETR / YOLOv11) can plug directly into `predict_disease()` with zero API/UI changes.

---

## Setup & Running Locally

### 1. Backend (Flask + PyTorch)

```bash
cd flask-backend
python -m venv venv
venv\Scripts\activate      # Windows
# source venv/bin/activate # macOS/Linux

# For NVIDIA RTX 50-series (sm_120) GPU acceleration, install CUDA 12.8 wheels first:
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128

pip install -r requirements.txt
python app.py
```

Flask runs at `http://localhost:5000` (health check: `GET /api/health`).  
The backend probes CUDA safely at startup and falls back to CPU automatically if the GPU/driver is incompatible.  
Set `RESPIGUARD_SECRET_KEY` in production instead of the dev fallback key.

### 2. Frontend (React + Vite)

```bash
npm install
npm start        # or: npm run dev
```

React runs at `http://localhost:3000` (override API URL via `VITE_API_BASE`). Production bundle: `npm run build` → `dist/`.

---

## Key Features Implemented

- **JWT Auth & Protected Routes:** Hashed credentials in SQLite, Bearer token auth on scan/report/analytics/feedback endpoints, proper logout clearing.
- **Patient Scan Queue (`/reportscan` → `/Check`):** Accepts `.jpg`, `.jpeg`, `.png` (up to 20 MB), persists `gender`, `examDate`, image preview, real backend `DELETE`, and model-mode selection.
- **Dual-Model Ensemble & Grad-CAM++ (`/Check` & `/testlab`):** Compares Ensemble vs ResNet-50 (512px) vs DenseNet-121 (224px) with device/latency badges, bounding boxes, TURBO heatmap overlays, and side-by-side composites.
- **Unique Per-Scan Reports (`/final-report` & `/history`):** Unique `scan_{id}_{uid}` artifacts (no overwriting per patient ID), tabbed viewer, bounding-box coordinate table, secure Blob-URL PDF viewing & download.
- **Live Analytics, History Search & Profiles (`/dashboard`, `/analytics`, `/history`, `/myprofile`, `/feedback`):** Live SQLite metrics, search/filter + one-click Re-run on history rows, editable SQLite-backed doctor profiles for all seeded accounts, and saved doctor feedback.

---

## Testing, Benchmarking & Future Supervised Detector

```bash
# Run isolated backend API tests (uses a temp SQLite DB):
flask-backend\venv\Scripts\python.exe -m unittest discover -s flask-backend/tests -v

# Benchmark DenseNet-121 vs ResNet-50 vs Ensemble once VinDr-CXR CSV labels are added:
flask-backend\venv\Scripts\python.exe flask-backend/evaluate.py --labels-csv <image_labels_test.csv> --bbox-csv <annotations_test.csv> --images flask-backend/vindr_images/images/test --limit 200

# Convert VinDr-CXR train.csv to YOLO format & fine-tune RT-DETR / YOLOv11 on RTX 5060:
flask-backend\venv\Scripts\python.exe flask-backend/train_detector.py --csv <train.csv> --images flask-backend/vindr_images/images/train --out-dir yolo_vindr --train --arch rtdetr-l.pt
```
