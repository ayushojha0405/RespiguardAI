# RespiGuard AI — Explainable Chest X-Ray Screening Platform

[![CI](https://github.com/ayushojha0405/RespiguardAI/actions/workflows/ci.yml/badge.svg)](https://github.com/ayushojha0405/RespiguardAI/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![PyTorch](https://img.shields.io/badge/PyTorch-2.11%2B-EE4C2C?logo=pytorch&logoColor=white)
![CUDA](https://img.shields.io/badge/CUDA-12.8%20(sm__120)-76B900?logo=nvidia&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.0%2B-000000?logo=flask&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=0A192F)
![Vite](https://img.shields.io/badge/Vite-8-646CFF?logo=vite&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

End-to-end **multi-resolution chest X-ray screening and explainability platform** combining a calibrated **ResNet-50 (512 px) + DenseNet-121 (224 px) ensemble**, **PSPNet thorax-masked Grad-CAM++** heatmaps and contour bounding boxes, **DICOM ingestion**, **human-in-the-loop physician sign-off**, **signed ReportLab PDFs**, **RBAC + async inference queue**, and **Docker/PostgreSQL deployment**.

---

## Visual Demo

### Thorax-Masked Grad-CAM++ & Bounding Box Composite
Generated on an RTX 5060 Laptop GPU using `resnet50-res512-all` + `densenet121-res224-all` with PSPNet thoracic cavity masking (suppresses shoulder, neck, and background heat bleed):

![RespiGuard AI Grad-CAM++ composite showing Enlarged Cardiomediastinum bounding box and thorax-masked heatmap overlay](docs/demo_gradcam_composite.png)

### Anonymized Signed Clinical PDF Report
Download the full single-page PDF: [`docs/sample_report.pdf`](docs/sample_report.pdf)

<p align="center">
  <a href="docs/sample_report.pdf">
    <img src="docs/sample_report_preview.png" alt="Preview of anonymized RespiGuard AI signed PDF report" width="700" />
  </a>
</p>

> *Note:* The sample report uses placeholder patient/reviewer identifiers (`DEMO-001` / `Anonymous Sample`). Bounding boxes and heatmaps are **weakly-supervised Grad-CAM++ attention localizations**, not radiologist-labeled ground-truth detections.

---

## Architecture & Workflow

```mermaid
flowchart LR
  U["React 19 + Vite 8 UI\n(Radiology Viewer, Compare, Batch)"] -->|JWT Bearer Auth + RBAC| API["Flask API + Gunicorn WSGI\n(Rate Limiting, Async Queue)"]
  API --> G0["Input Quality Gate\n& DICOM MONOCHROME1 Parser"]
  G0 --> Q["ThreadPool Inference Queue\n(202 Accepted + Polling)"]
  subgraph AI["AI Detection & Explainability Engine"]
    Q --> R["ResNet-50 (512x512, w=0.65)\nlayer4"]
    Q --> D["DenseNet-121 (224x224, w=0.35)\ndenseblock4"]
    Q --> S["PSPNet Thorax Mask\n(convex hull + feathering)"]
    R --> F["Calibrated op_norm Fusion\n(masks ResNet NaN thresholds)"]
    D --> F
    R --> CAM["Pre-logit Grad-CAM++\n(per-pathology + combined)"]
    D --> CAM
    S --> CAM
    CAM --> B["Morphology Contour Boxes\n+ TURBO Overlay"]
  end
  B --> PDF["ReportLab Signed PDF\n+ PNG Artifacts"]
  PDF --> ST["Storage Adapter\n(Local or S3)"]
  API --> DB[("SQLite / PostgreSQL\n(SQLAlchemy + Alembic)")]
  DB --> UI
```

---

## Key Capabilities

### AI, Imaging & Explainability
- **Multi-Resolution Ensemble:** Fuses `resnet50-res512-all` (weight `0.65`) and `densenet121-res224-all` (weight `0.35`) using `torchxrayvision` `op_norm` calibration. Automatically masks out `ResNet-50` `NaN` operating thresholds (`Lung Lesion`, `Enlarged Cardiomediastinum`) so `DenseNet-121` supplies calibrated probabilities for those two labels.
- **Thorax-Masked Grad-CAM++:** Computes gradients on raw pre-sigmoid logits, projects back through the exact `XRayCenterCrop` box, and applies a soft-feathered **PSPNet** thoracic mask (lungs, hila, heart, aorta, mediastinum, trachea) with an elliptical fallback.
- **Per-Pathology Isolation:** Saves individual `{uid}_hm_{slug}.png` and `{uid}_ann_{slug}.png` artifacts served via `GET /api/scans/<id>/pathology/<slug>/<kind>` so clinicians can isolate any finding interactively.
- **X-Ray Quality Gate:** Rejects blank, overly blurry, corrupted, or clearly non-radiograph RGB images before inference.
- **DICOM (`.dcm`) Ingestion:** Handles multi-frame extraction, rescale slope/intercept, window center/width (with p1–p99 fallback), `MONOCHROME1` inversion, and de-identified metadata preview via `pydicom`.

### Clinical Workflow & Radiology UI
- **Physician Sign-Off & Signed PDFs:** Tracks `pending`, `confirmed`, `false_positive`, and `follow_up` reviews (`PATCH /api/scans/<id>/review`) with reviewer notes and timestamp rendered into an XML-escaped, color-coded PDF signature block.
- **Interactive Radiology Viewer:** Wheel zoom, drag pan, brightness/contrast windowing, grayscale invert, and reset (`XRayViewer.jsx`) inside Final Report and Test Lab.
- **Longitudinal Comparison (`/compare`):** Side-by-side comparison of repeat scans for the same patient with confidence deltas and bounding-box changes (`GET /api/patients/<patient_id>/scans`).
- **Batch Screening Upload:** Multi-file or ZIP upload (`POST /api/submit-batch`) with zip-slip/zip-bomb guards (max 50 files, 20 MB/file, 150 MB uncompressed).
- **Responsive Modern UI:** Migrated from CRA to **Vite 8** with mobile sidebar drawer, toast notifications, skeleton loaders, Recharts analytics, and Vitest smoke tests.

### Security, Performance & Production Readiness
- **JWT Auth, RBAC & Rate Limiting:** Role enforcement (`admin`, `doctor`, `lab_tech`) via `@role_required`, admin user provisioning/deactivation (`/admin/users`), `POST /api/change-password`, and `flask-limiter` rate limiting on `POST /api/login` (`LOGIN_RATE_LIMIT`, default `10 per minute`).
- **Async Background Queue:** `ThreadPoolExecutor` job manager (`POST /api/scans/<id>/enqueue` returning `202`, `GET /api/jobs/<job_id>`, `GET /api/jobs`) with live polling and *Analyze All Pending* in the queue view.
- **Deployment Stack:** `wsgi.py` entry point (single worker, threaded for shared GPU VRAM), PostgreSQL/SQLite support via `DATABASE_URL`, Alembic migration scaffold (`alembic.ini`, `migrations/`), local/S3 storage adapter (`storage.py`), multi-stage Dockerfiles, Nginx reverse proxy, and Compose configs with optional NVIDIA GPU overlay.

### ML Tooling & Pluggable Backbones (Ready for VinDr-CXR Annotations)
- **Weighted Boxes Fusion (WBF):** `flask-backend/train_detector.py` merges duplicate multi-radiologist annotations (`--wbf-iou`, default `0.45`; `--no-wbf` to disable) and prepares YOLO/RT-DETR datasets.
- **Threshold Calibration:** `flask-backend/evaluate.py` includes pure-NumPy Youden's $J$ ROC threshold calibration (`--calibrate-out`) alongside AUROC, precision/recall/F1, latency, Pointing Game, and mIoU computation.
- **Optional Supervised Detector Hook:** `flask-backend/test.py` auto-loads an Ultralytics RT-DETR/YOLOv11 checkpoint when `SUPERVISED_DETECTOR_PATH` is set (fusing supervised boxes with thorax-masked Grad-CAM++ heatmaps, falling back cleanly to Grad-CAM++ when absent).
- **Optional Vision Transformer Hook:** `flask-backend/test.py` and `TestLab.jsx` expose an optional `vit` mode powered by `timm` (`VIT_MODEL_NAME`, `VIT_CHECKPOINT_PATH`, `VIT_RESOLUTION`, `VIT_LABELS`) with token-to-spatial Grad-CAM++ reshaping for future CNN vs ViT/Swin comparison.

---

## Observed Runtime & Honest Scope

Single-image end-to-end timings recorded on **VinDr-CXR sample `00b7e6bfa4dc1fe9ddd0ce74743e38c2.jpg`** (finding: `Enlarged Cardiomediastinum 61.6%`):

| Configuration | Device | End-to-End Inference |
| --- | --- | --- |
| Ensemble (without PSPNet masking) | CPU | `1599 ms` |
| Ensemble (without PSPNet masking) | NVIDIA GeForce RTX 5060 Laptop GPU | `1545 ms` |
| Ensemble + PSPNet thorax masking *(first call)* | NVIDIA GeForce RTX 5060 Laptop GPU | `2082 ms` |

> **Honest status:** The local dataset archive contains **18,000 VinDr-CXR images without CSV labels or bounding-box annotations**. Accordingly, **no dataset-wide AUROC/F1/mIoU numbers are reported here yet**, and bounding boxes are currently weakly-supervised Grad-CAM++ localizations. Full quantitative benchmarking (`evaluate.py`), supervised RT-DETR/YOLOv11 training (`train_detector.py`), and an optional Vision Transformer comparison are ready to run once the VinDr-CXR CSV files are added.

---

## Quick Start

### Option A — Local Development

**1. Backend (Flask + PyTorch)**

```powershell
cd flask-backend
python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate     # macOS/Linux

# NVIDIA RTX 50-series (sm_120) GPU wheels (CUDA 12.8):
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128

pip install -r requirements.txt
copy .env.example .env         # Edit RESPIGUARD_SECRET_KEY (and SEED_DOCTOR_PASSWORD if seeding)
python app.py
```

- API runs at `http://localhost:5000` (health check: `GET /api/health`).
- CUDA is probed safely at startup with automatic CPU fallback.
- To create demo doctor accounts, set `SEED_DOCTOR_PASSWORD` in your environment before running `python seed_db.py`.

**2. Frontend (React + Vite)**

```powershell
npm install
npm start       # or: npm run dev
```

- App runs at `http://localhost:3000` (override API URL with `VITE_API_BASE`).
- Production bundle: `npm run build` → `dist/`.

### Option B — Docker Compose (PostgreSQL + Nginx)

```powershell
# CPU stack:
docker compose up --build

# Optional NVIDIA GPU stack (CUDA 12.8 wheels):
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --build
```

- Frontend (Nginx): `http://localhost:3000`
- Backend API: `http://localhost:5000`
- Override `POSTGRES_PASSWORD` and `RESPIGUARD_SECRET_KEY` before deploying outside local development.

---

## Application Routes

| Route | Access | Purpose |
| --- | --- | --- |
| `/` | Public | Landing page |
| `/login` | Public | Staff sign-in (rate-limited JWT login) |
| `/dashboard` | Authenticated | Overview metrics & navigation |
| `/reportscan` | Authenticated | Single, DICOM (`.dcm`), and batch/ZIP X-ray upload |
| `/Check` | Authenticated | Pending queue, model selector, async job polling |
| `/testlab` | Authenticated | Ad-hoc model comparison (`ensemble` / `resnet50` / `densenet121`) |
| `/final-report` | Authenticated | Interactive viewer, per-pathology isolation, review sign-off & PDF |
| `/compare` | Authenticated | Longitudinal side-by-side comparison for repeat patients |
| `/history` | Authenticated | Searchable scan archive with review badges & re-run |
| `/analytics` | Authenticated | Live SQLite/PostgreSQL screening analytics (Recharts) |
| `/myprofile` | Authenticated | Profile editor & password change |
| `/admin/users` | Admin | Create, enable, or disable user accounts & assign roles |
| `/feedback` | Authenticated | Clinician feedback submission |
| `/helpdocs` | Authenticated | Usage documentation |

---

## Testing, Benchmarking & Detector Training

```powershell
# Backend API unit tests (isolated temp SQLite DB):
flask-backend\venv\Scripts\python.exe -m unittest discover -s flask-backend/tests -v

# Frontend smoke tests (Vitest + React Testing Library) & build:
npm test
npm run build

# Benchmark DenseNet-121 vs ResNet-50 vs Ensemble & export Youden's J thresholds
# (requires VinDr-CXR image_labels_test.csv and annotations_test.csv):
flask-backend\venv\Scripts\python.exe flask-backend/evaluate.py `
  --labels-csv <image_labels_test.csv> `
  --bbox-csv <annotations_test.csv> `
  --images flask-backend/vindr_images/images/test `
  --limit 200 `
  --calibrate-out flask-backend/eval_outputs/thresholds.json

# Prepare WBF-deduplicated dataset & fine-tune RT-DETR / YOLOv11 on GPU
# (requires VinDr-CXR train.csv and ultralytics installed):
flask-backend\venv\Scripts\python.exe flask-backend/train_detector.py `
  --csv <train.csv> `
  --images flask-backend/vindr_images/images/train `
  --out-dir yolo_vindr `
  --wbf-iou 0.45 `
  --train --arch rtdetr-l.pt
```

---

## Roadmap Status

- **Completed (code & scaffolding on `main`):** Phase 1 (Hygiene, Auth & CI) · Phase 2 (Quality Gate, Per-Pathology Grad-CAM++, PSPNet Masking, DICOM) · Phase 3 (Sign-Off PDF, Radiology Viewer, Longitudinal Compare, Batch Upload) · Phase 4 (Vite 8 Migration, Responsive UI & Vitest) · Phase 5 (RBAC, Rate Limiting, Async Queue, Docker/PostgreSQL/WSGI) · Phase 6.1 (WBF & Youden's J Calibration) · Phase 6.3 & 6.4 inference scaffolding (optional RT-DETR/YOLOv11 & ViT/Swin hooks + Test Lab selector) · Phase 7.1 (README, Demo Composite & Anonymized Sample Report).
- **Pending VinDr-CXR CSV annotations (`image_labels_test.csv`, `annotations_test.csv`, `train.csv`):** Phase 6.2 (real CNN vs Ensemble benchmark table) · training the Phase 6.3 supervised RT-DETR/YOLOv11 checkpoint · evaluating a fine-tuned Phase 6.4 ViT/Swin checkpoint.

---

## Resume Highlights

- Built a full-stack explainable chest X-ray screening platform (**React 19, Vite 8, Flask, PyTorch, PostgreSQL, Docker**) fusing calibrated **ResNet-50 (512 px)** and **DenseNet-121 (224 px)** backbones with NaN-threshold masking and **PSPNet thorax-masked Grad-CAM++** localization.
- Engineered clinical imaging workflows including **DICOM (`MONOCHROME1`) ingestion**, input quality gating, per-pathology heatmap isolation, interactive window/level viewing, longitudinal repeat-patient comparison, batch ZIP screening with zip-bomb guards, and physician-signed **ReportLab PDF** generation.
- Hardened backend reliability and security with **JWT + RBAC**, `flask-limiter` rate limiting, an async **`ThreadPoolExecutor` inference queue**, automated GitHub Actions CI (`unittest` + Vitest + Vite build), and containerized PostgreSQL/GPU deployment.
- Implemented annotation-ready ML pipelines featuring **Weighted Boxes Fusion (WBF)** deduplication and pure-NumPy **Youden's J ROC threshold calibration** for upcoming VinDr-CXR benchmarking and RT-DETR/YOLOv11 detector training.

---

## Attribution & License

- Built on top of the MIT-licensed original RespiGuard AI prototype (see [LICENSE](LICENSE), Copyright © 2025 PratKing99).
- Pretrained chest X-ray and segmentation weights provided by [TorchXRayVision](https://github.com/mlmed/torchxrayvision).
- Chest radiograph imaging format & schema compatible with [VinDr-CXR (PhysioNet)](https://physionet.org/content/vindr-cxr/1.0.0/).
