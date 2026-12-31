from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from functools import wraps
import base64
import json
import os
import random
import threading
import uuid
import zipfile

from flask import Flask, jsonify, request, send_file
from flask_cors import CORS
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import inspect, text
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename
import jwt

from test import convert_dicom_to_png, generate_pdf_report, get_model_status, run_model, validate_xray_image

# --- Paths & App Config ---
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "temp_images")
VINDR_TEST_DIR = os.path.join(BASE_DIR, "vindr_images", "images", "test")
DOCTOR_DATA_PATH = os.path.join(os.path.dirname(BASE_DIR), "src", "DoctorData.json")
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".dcm", ".dicom"}
DICOM_EXTENSIONS = {".dcm", ".dicom"}
os.makedirs(UPLOAD_DIR, exist_ok=True)


def _load_dotenv_file(path):
    """Minimal zero-dependency .env loader (does not override existing env vars)."""
    if not os.path.isfile(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith("#") or "=" not in s:
                    continue
                k, v = s.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k and k not in os.environ:
                    os.environ[k] = v
    except OSError:
        pass


_load_dotenv_file(os.path.join(BASE_DIR, ".env"))

app = Flask(__name__)
CORS(app)
app.config["SECRET_KEY"] = os.environ.get(
    "RESPIGUARD_SECRET_KEY", "dev-respiguard-local-secret-change-me-in-production"
)
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get(
    "DATABASE_URL", "sqlite:///" + os.path.join(BASE_DIR, "respiguard.db")
)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024  # 100 MB (20 MB per individual image)
MAX_SINGLE_FILE_BYTES = 20 * 1024 * 1024
MAX_BATCH_FILES = 50
MAX_BATCH_TOTAL_BYTES = 150 * 1024 * 1024

db = SQLAlchemy(app)
limiter = Limiter(
    key_func=get_remote_address,
    app=app,
    default_limits=[],
    storage_uri=os.environ.get("RATELIMIT_STORAGE_URI", "memory://"),
)
VALID_ROLES = {"admin", "doctor", "lab_tech"}

# --- Async Inference Job Queue ---
_JOB_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="respiguard-job")
_JOBS_LOCK = threading.Lock()
_JOBS = {}
_MAX_JOBS = 200


# --- Database Models ---
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default="doctor")
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    full_name = db.Column(db.String(120), nullable=True)
    email = db.Column(db.String(120), nullable=True)
    phone = db.Column(db.String(40), nullable=True)
    qualification = db.Column(db.String(120), nullable=True)
    specialization = db.Column(db.String(120), nullable=True)
    experience = db.Column(db.String(60), nullable=True)
    availability = db.Column(db.String(120), nullable=True)
    hospital = db.Column(db.String(150), nullable=True)
    address = db.Column(db.String(200), nullable=True)
    scans = db.relationship("ScanHistory", backref="doctor", lazy=True)


class Patient(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(100), nullable=False)
    age = db.Column(db.Integer, nullable=True)
    gender = db.Column(db.String(20), nullable=True)
    medical_history = db.Column(db.Text, nullable=True)
    scans = db.relationship("ScanHistory", backref="patient", lazy=True)


class ScanHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patient.id"), nullable=True)
    doctor_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    image_path = db.Column(db.String(300), nullable=False)
    exam_date = db.Column(db.String(20), nullable=True)
    ai_prediction = db.Column(db.Text, nullable=True)
    primary_diagnosis = db.Column(db.String(120), nullable=True)
    confidence_score = db.Column(db.Float, nullable=True)
    detections_json = db.Column(db.Text, nullable=True)
    model_mode = db.Column(db.String(50), nullable=True)
    device_used = db.Column(db.String(80), nullable=True)
    inference_ms = db.Column(db.Float, nullable=True)
    report_uid = db.Column(db.String(80), nullable=True)
    annotated_image_path = db.Column(db.String(300), nullable=True)
    heatmap_image_path = db.Column(db.String(300), nullable=True)
    composite_image_path = db.Column(db.String(300), nullable=True)
    pdf_report_path = db.Column(db.String(300), nullable=True)
    review_status = db.Column(db.String(30), nullable=True, default="pending")
    reviewed_by = db.Column(db.String(120), nullable=True)
    reviewer_notes = db.Column(db.Text, nullable=True)
    reviewed_at = db.Column(db.DateTime, nullable=True)
    timestamp = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class Feedback(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    doctor_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    rating = db.Column(db.Integer, nullable=False)
    comments = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


def ensure_schema():
    """Create missing tables and add new columns non-destructively to existing SQLite DB."""
    db.create_all()
    inspector = inspect(db.engine)

    migrations = {
        "user": [
            ("is_active", "BOOLEAN DEFAULT 1"),
            ("full_name", "VARCHAR(120)"),
            ("email", "VARCHAR(120)"),
            ("phone", "VARCHAR(40)"),
            ("qualification", "VARCHAR(120)"),
            ("specialization", "VARCHAR(120)"),
            ("experience", "VARCHAR(60)"),
            ("availability", "VARCHAR(120)"),
            ("hospital", "VARCHAR(150)"),
            ("address", "VARCHAR(200)"),
        ],
        "patient": [
            ("gender", "VARCHAR(20)"),
        ],
        "scan_history": [
            ("exam_date", "VARCHAR(20)"),
            ("primary_diagnosis", "VARCHAR(120)"),
            ("detections_json", "TEXT"),
            ("model_mode", "VARCHAR(50)"),
            ("device_used", "VARCHAR(80)"),
            ("inference_ms", "FLOAT"),
            ("report_uid", "VARCHAR(80)"),
            ("annotated_image_path", "VARCHAR(300)"),
            ("heatmap_image_path", "VARCHAR(300)"),
            ("composite_image_path", "VARCHAR(300)"),
            ("review_status", "VARCHAR(30)"),
            ("reviewed_by", "VARCHAR(120)"),
            ("reviewer_notes", "TEXT"),
            ("reviewed_at", "DATETIME"),
        ],
    }

    with db.engine.begin() as conn:
        for table_name, columns in migrations.items():
            existing = {col["name"] for col in inspector.get_columns(table_name)}
            for col_name, col_type in columns:
                if col_name not in existing:
                    conn.execute(
                        text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_type}")
                    )

    # Backfill empty doctor profile fields from src/DoctorData.json once
    seed_map = {}
    if os.path.isfile(DOCTOR_DATA_PATH):
        try:
            with open(DOCTOR_DATA_PATH, "r", encoding="utf-8") as f:
                seed_map = {d["username"]: d for d in json.load(f) if "username" in d}
        except (OSError, json.JSONDecodeError):
            seed_map = {}

    changed = False
    for user in User.query.all():
        info = seed_map.get(user.username, {})
        if not user.full_name:
            pretty = info.get("fullname") or user.username.replace("_", " ").title()
            if not pretty.lower().startswith("dr"):
                pretty = f"Dr. {pretty}"
            user.full_name = pretty
            changed = True
        if not user.email:
            user.email = info.get("email") or f"{user.username}@nalco.com"
            changed = True
        if not user.phone:
            user.phone = info.get("phone") or "Not set"
            changed = True
        if not user.qualification:
            user.qualification = info.get("qualification") or "MBBS, MD"
            changed = True
        if not user.specialization:
            user.specialization = info.get("specialization") or "Pulmonology / Radiology"
            changed = True
        if not user.experience:
            user.experience = info.get("experience") or "N/A"
            changed = True
        if not user.availability:
            user.availability = info.get("availability") or "Mon-Fri, 9am-5pm"
            changed = True
        if not user.hospital:
            user.hospital = info.get("hospital") or "NALCO Medical Center"
            changed = True
        if not user.address:
            user.address = info.get("address") or "NALCO Township, Damanjodi"
            changed = True
    if changed:
        db.session.commit()


with app.app_context():
    ensure_schema()


# --- Helpers ---
def _resolve_upload_path(stored_path):
    """Resolve stored relative or absolute paths safely inside UPLOAD_DIR."""
    if not stored_path:
        return None
    normalized = stored_path.replace("\\", "/")
    candidate = (
        normalized
        if os.path.isabs(normalized)
        else os.path.join(BASE_DIR, normalized)
    )
    abs_candidate = os.path.abspath(candidate)
    abs_upload = os.path.abspath(UPLOAD_DIR)
    try:
        if os.path.commonpath([abs_candidate, abs_upload]) == abs_upload:
            return abs_candidate
    except ValueError:
        return None
    return None


def _rel_path(abs_path):
    if not abs_path:
        return None
    return os.path.relpath(abs_path, BASE_DIR).replace("\\", "/")


def _encode_image_data_url(path):
    if not path or not os.path.exists(path):
        return None
    ext = os.path.splitext(path)[1].lower()
    mime = "image/png" if ext == ".png" else "image/jpeg"
    with open(path, "rb") as f:
        encoded = base64.b64encode(f.read()).decode("utf-8")
    return f"data:{mime};base64,{encoded}"


def _parse_detections(scan):
    if not scan.detections_json:
        return []
    try:
        return json.loads(scan.detections_json)
    except (json.JSONDecodeError, TypeError):
        return []


def _extract_primary_from_text(report_text):
    """Fallback parser for legacy scan rows created before primary_diagnosis column."""
    if not report_text:
        return "Pending", 0.0
    if "No significant findings detected" in report_text:
        return "No significant findings", 0.0
    for line in report_text.splitlines():
        s = line.strip()
        if s.endswith(":") and s.isupper() and s not in {
            "FINDINGS:",
            "IMPRESSION:",
            "RECOMMENDATIONS:",
        }:
            return s[:-1].title(), 0.0
    return "Analysis Recorded", 0.0


def _collect_pathology_sidecars(scan):
    paths = []
    for det in _parse_detections(scan):
        for k in ("heatmapPath", "annotatedPath"):
            if det.get(k):
                paths.append(det[k])
    return paths


def _public_detections(detections, scan_id=None, inline_images=False):
    """Strip server disk paths and attach authenticated URLs or inline data URLs."""
    out = []
    for det in detections:
        clean = {k: v for k, v in det.items() if k not in ("heatmapPath", "annotatedPath")}
        slug = clean.get("slug")
        if inline_images:
            if det.get("heatmapPath"):
                clean["heatmapImage"] = _encode_image_data_url(det["heatmapPath"])
            if det.get("annotatedPath"):
                clean["annotatedImage"] = _encode_image_data_url(det["annotatedPath"])
        elif scan_id and slug:
            if det.get("heatmapPath"):
                clean["heatmapUrl"] = f"/api/scans/{scan_id}/pathology/{slug}/heatmap"
            if det.get("annotatedPath"):
                clean["annotatedUrl"] = f"/api/scans/{scan_id}/pathology/{slug}/annotated"
        out.append(clean)
    return out


def _serialize_scan(scan, include_full_report=False):
    patient = db.session.get(Patient, scan.patient_id) if scan.patient_id else None
    doctor = db.session.get(User, scan.doctor_id) if scan.doctor_id else None
    detections = _parse_detections(scan)
    box_count = sum(len(d.get("bboxes", [])) for d in detections)

    primary_diagnosis = scan.primary_diagnosis
    confidence_score = scan.confidence_score
    if scan.ai_prediction and not primary_diagnosis:
        primary_diagnosis, fallback_conf = _extract_primary_from_text(scan.ai_prediction)
        if confidence_score is None:
            confidence_score = fallback_conf

    patient_scan_count = (
        ScanHistory.query.filter(
            ScanHistory.patient_id == scan.patient_id,
            ScanHistory.ai_prediction.isnot(None),
        ).count()
        if scan.patient_id
        else 0
    )

    payload = {
        "id": scan.id,
        "patientId": scan.patient_id,
        "patientScanCount": patient_scan_count,
        "patientName": patient.full_name if patient else "Unknown",
        "age": patient.age if patient else None,
        "gender": (patient.gender if patient and patient.gender else "Not recorded"),
        "examDate": scan.exam_date or (scan.timestamp.strftime("%Y-%m-%d") if scan.timestamp else ""),
        "doctorName": doctor.username if doctor else "Unknown",
        "scanFile": os.path.basename(scan.image_path) if scan.image_path else "",
        "primaryDiagnosis": primary_diagnosis,
        "confidenceScore": confidence_score,
        "detectionsCount": len(detections),
        "boxCount": box_count,
        "modelMode": scan.model_mode or "legacy",
        "device": scan.device_used,
        "inferenceMs": scan.inference_ms,
        "timestamp": scan.timestamp.strftime("%Y-%m-%d %H:%M:%S") if scan.timestamp else "",
        "reviewStatus": scan.review_status or "pending",
        "reviewedBy": scan.reviewed_by,
        "reviewerNotes": scan.reviewer_notes or "",
        "reviewedAt": scan.reviewed_at.strftime("%Y-%m-%d %H:%M:%S") if scan.reviewed_at else None,
        "hasPdf": bool(scan.pdf_report_path and os.path.exists(_resolve_upload_path(scan.pdf_report_path) or "")),
        "hasComposite": bool(
            scan.composite_image_path
            and os.path.exists(_resolve_upload_path(scan.composite_image_path) or "")
        ),
        "pdfUrl": f"/api/scans/{scan.id}/artifact/pdf" if scan.pdf_report_path else None,
        "compositeUrl": f"/api/scans/{scan.id}/artifact/composite" if scan.composite_image_path else None,
        "annotatedUrl": f"/api/scans/{scan.id}/artifact/annotated" if scan.annotated_image_path else None,
        "heatmapUrl": f"/api/scans/{scan.id}/artifact/heatmap" if scan.heatmap_image_path else None,
        "originalUrl": f"/api/scans/{scan.id}/artifact/original" if scan.image_path else None,
    }

    if include_full_report:
        payload["output"] = scan.ai_prediction or ""
        payload["detections"] = _public_detections(detections, scan_id=scan.id)

    return payload


def _utcnow():
    return datetime.now(timezone.utc)


def _cleanup_old_test_artifacts(upload_dir=None, max_age_hours=24, max_sets=20):
    """Remove stale TEST_* artifacts from Test Lab while leaving patient scan_* files intact."""
    target_dir = upload_dir or UPLOAD_DIR
    if not os.path.isdir(target_dir):
        return 0
    now_ts = _utcnow().timestamp()
    cutoff = now_ts - max_age_hours * 3600
    groups = {}
    for name in os.listdir(target_dir):
        if not name.startswith("TEST_"):
            continue
        full = os.path.join(target_dir, name)
        if not os.path.isfile(full):
            continue
        parts = name.split("_", 2)
        group_key = "_".join(parts[:2]) if len(parts) >= 2 else name
        mtime = os.path.getmtime(full)
        groups.setdefault(group_key, []).append((full, mtime))

    # Keep the newest `max_sets` groups regardless of age; delete older expired groups or overflow
    ordered = sorted(
        groups.items(),
        key=lambda item: max(m for _, m in item[1]),
        reverse=True,
    )
    removed = 0
    for idx, (_key, files) in enumerate(ordered):
        newest_mtime = max(m for _, m in files)
        if idx >= max_sets or newest_mtime < cutoff:
            for path, _ in files:
                try:
                    os.remove(path)
                    removed += 1
                except OSError:
                    pass
    return removed


def _serialize_profile(user):
    scans_handled = ScanHistory.query.filter_by(doctor_id=user.id).count()
    return {
        "id": user.id,
        "username": user.username,
        "role": user.role,
        "isActive": True if user.is_active is None else bool(user.is_active),
        "fullname": user.full_name or f"Dr. {user.username}",
        "email": user.email or "",
        "phone": user.phone or "",
        "qualification": user.qualification or "",
        "specialization": user.specialization or "",
        "experience": user.experience or "",
        "availability": user.availability or "",
        "hospital": user.hospital or "",
        "address": user.address or "",
        "scansHandled": scans_handled,
    }


def _age_bucket(age):
    if age is None:
        return "Unknown"
    if age <= 18:
        return "0-18"
    if age <= 35:
        return "19-35"
    if age <= 50:
        return "36-50"
    if age <= 65:
        return "51-65"
    return "65+"


# --- Authentication Decorator ---
def token_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = None
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header.split(" ", 1)[1].strip()

        if not token:
            return jsonify({"error": "Token is missing!"}), 401

        try:
            data = jwt.decode(token, app.config["SECRET_KEY"], algorithms=["HS256"])
            current_user = User.query.filter_by(username=data["username"]).first()
            if not current_user:
                return jsonify({"error": "User not found!"}), 401
            if current_user.is_active is False:
                return jsonify({"error": "Account has been disabled. Contact an administrator."}), 403
        except Exception:
            return jsonify({"error": "Token is invalid or expired!"}), 401

        return f(current_user, *args, **kwargs)

    return decorated


def role_required(*allowed_roles):
    """Enforce role-based access control (must be stacked below @token_required)."""
    def decorator(f):
        @wraps(f)
        def wrapper(current_user, *args, **kwargs):
            if current_user.role not in allowed_roles:
                return (
                    jsonify(
                        {
                            "error": f"Insufficient permissions. Required role: {', '.join(allowed_roles)}."
                        }
                    ),
                    403,
                )
            return f(current_user, *args, **kwargs)

        return wrapper

    return decorator


# --- API Routes ---
@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({"status": "ok", "modelStatus": get_model_status()}), 200


@app.route("/api/login", methods=["POST"])
@limiter.limit(lambda: os.environ.get("LOGIN_RATE_LIMIT", "10 per minute"))
def login():
    try:
        data = request.get_json(silent=True) or {}
        username = (data.get("username") or "").strip()
        password = data.get("password") or ""

        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password_hash, password):
            if user.is_active is False:
                return jsonify({"error": "Account has been disabled. Contact an administrator."}), 403
            token = jwt.encode(
                {
                    "username": user.username,
                    "exp": _utcnow() + timedelta(hours=24),
                },
                app.config["SECRET_KEY"],
                algorithm="HS256",
            )
            return (
                jsonify(
                    {
                        "message": "Login successful",
                        "doctorUsername": user.username,
                        "role": user.role,
                        "token": token,
                    }
                ),
                200,
            )
        return jsonify({"error": "Invalid credentials"}), 401
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/submit-scan", methods=["POST"])
@token_required
def submit_scan(current_user):
    try:
        raw_patient_id = (request.form.get("patientId") or "").strip()
        patient_name = (request.form.get("patientName") or "").strip()
        raw_age = (request.form.get("age") or "").strip()
        gender = (request.form.get("gender") or "").strip()
        exam_date = (request.form.get("examDate") or "").strip() or _utcnow().strftime("%Y-%m-%d")

        if not raw_patient_id or not patient_name:
            return jsonify({"error": "Patient ID and Name are required."}), 400

        try:
            patient_id_val = int(raw_patient_id)
        except ValueError:
            return jsonify({"error": "Patient ID must be a valid number."}), 400

        age_val = None
        if raw_age:
            try:
                age_val = int(raw_age)
                if age_val < 0 or age_val > 130:
                    return jsonify({"error": "Age must be between 0 and 130."}), 400
            except ValueError:
                return jsonify({"error": "Age must be a valid number."}), 400

        if "scanFile" not in request.files:
            return jsonify({"error": "No file uploaded."}), 400

        file = request.files["scanFile"]
        if not file.filename:
            return jsonify({"error": "No file selected."}), 400

        ext = os.path.splitext(file.filename)[1].lower()
        if ext not in ALLOWED_EXTENSIONS:
            return (
                jsonify({"error": "Unsupported file type. Upload .jpg, .jpeg, .png, or .dcm."}),
                400,
            )

        safe_name = secure_filename(file.filename)
        os.makedirs(UPLOAD_DIR, exist_ok=True)
        dicom_meta = None
        if ext in DICOM_EXTENSIONS:
            stem = os.path.splitext(safe_name)[0] or "dicom"
            raw_dcm_path = os.path.join(UPLOAD_DIR, f"tmp_{uuid.uuid4().hex[:12]}_{safe_name}")
            abs_image_path = os.path.join(UPLOAD_DIR, f"upload_{uuid.uuid4().hex[:12]}_{stem}.png")
            file.save(raw_dcm_path)
            try:
                dicom_meta = convert_dicom_to_png(raw_dcm_path, abs_image_path)
            except Exception as dcm_err:
                for p in (raw_dcm_path, abs_image_path):
                    if os.path.exists(p):
                        try:
                            os.remove(p)
                        except OSError:
                            pass
                return jsonify({"error": f"Invalid DICOM file: {dcm_err}"}), 400
            finally:
                if os.path.exists(raw_dcm_path):
                    try:
                        os.remove(raw_dcm_path)
                    except OSError:
                        pass
        else:
            unique_name = f"upload_{uuid.uuid4().hex[:12]}_{safe_name}"
            abs_image_path = os.path.join(UPLOAD_DIR, unique_name)
            file.save(abs_image_path)

        quality = validate_xray_image(abs_image_path)
        if not quality.get("valid", False):
            try:
                os.remove(abs_image_path)
            except OSError:
                pass
            return (
                jsonify(
                    {
                        "error": quality.get("reason") or "Uploaded file failed X-ray quality check.",
                        "qualityMetrics": quality.get("metrics", {}),
                    }
                ),
                400,
            )

        patient = db.session.get(Patient, patient_id_val)
        if not patient:
            patient = Patient(
                id=patient_id_val,
                full_name=patient_name,
                age=age_val,
                gender=gender or None,
            )
            db.session.add(patient)
        else:
            patient.full_name = patient_name
            if age_val is not None:
                patient.age = age_val
            if gender:
                patient.gender = gender
        db.session.commit()

        new_scan = ScanHistory(
            patient_id=patient.id,
            doctor_id=current_user.id,
            image_path=_rel_path(abs_image_path),
            exam_date=exam_date,
            ai_prediction=None,
            pdf_report_path=None,
        )
        db.session.add(new_scan)
        db.session.commit()

        return (
            jsonify(
                {
                    "message": "Scan submitted successfully",
                    "scanId": new_scan.id,
                    "scan": _serialize_scan(new_scan),
                    "qualityWarnings": quality.get("warnings", []),
                    "dicomMetadata": dicom_meta,
                }
            ),
            200,
        )
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500


def _next_available_patient_id():
    max_id = db.session.query(db.func.max(Patient.id)).scalar()
    return max((max_id or 10000) + 1, 10001)


def _ingest_single_image_bytes(raw_bytes, original_filename, patient_id_val, patient_name, exam_date, doctor_id):
    """Validate, convert DICOM if needed, quality-check, and queue one ScanHistory row."""
    base_name = os.path.basename(original_filename or "")
    ext = os.path.splitext(base_name)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        return None, f"Unsupported file type ({ext or 'none'}). Allowed: .jpg, .jpeg, .png, .dcm."
    if len(raw_bytes) > MAX_SINGLE_FILE_BYTES:
        return None, "File exceeds the 20 MB per-image limit."
    if not raw_bytes:
        return None, "File is empty."

    safe_name = secure_filename(base_name) or f"scan{ext}"
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    dicom_meta = None

    if ext in DICOM_EXTENSIONS:
        stem = os.path.splitext(safe_name)[0] or "dicom"
        raw_dcm_path = os.path.join(UPLOAD_DIR, f"tmp_{uuid.uuid4().hex[:12]}_{safe_name}")
        abs_image_path = os.path.join(UPLOAD_DIR, f"upload_{uuid.uuid4().hex[:12]}_{stem}.png")
        with open(raw_dcm_path, "wb") as f:
            f.write(raw_bytes)
        try:
            dicom_meta = convert_dicom_to_png(raw_dcm_path, abs_image_path)
        except Exception as dcm_err:
            for p in (raw_dcm_path, abs_image_path):
                if os.path.exists(p):
                    try:
                        os.remove(p)
                    except OSError:
                        pass
            return None, f"Invalid DICOM file: {dcm_err}"
        finally:
            if os.path.exists(raw_dcm_path):
                try:
                    os.remove(raw_dcm_path)
                except OSError:
                    pass
    else:
        abs_image_path = os.path.join(UPLOAD_DIR, f"upload_{uuid.uuid4().hex[:12]}_{safe_name}")
        with open(abs_image_path, "wb") as f:
            f.write(raw_bytes)

    quality = validate_xray_image(abs_image_path)
    if not quality.get("valid", False):
        try:
            os.remove(abs_image_path)
        except OSError:
            pass
        return None, quality.get("reason") or "Failed X-ray quality check."

    patient = db.session.get(Patient, patient_id_val)
    if not patient:
        patient = Patient(id=patient_id_val, full_name=patient_name)
        db.session.add(patient)
        db.session.commit()

    new_scan = ScanHistory(
        patient_id=patient.id,
        doctor_id=doctor_id,
        image_path=_rel_path(abs_image_path),
        exam_date=exam_date,
        ai_prediction=None,
        pdf_report_path=None,
    )
    db.session.add(new_scan)
    db.session.commit()

    return {
        "scanId": new_scan.id,
        "patientId": patient.id,
        "patientName": patient.full_name,
        "filename": base_name,
        "warnings": quality.get("warnings", []),
        "dicom": dicom_meta,
    }, None


@app.route("/api/submit-batch", methods=["POST"])
@token_required
def submit_batch(current_user):
    """Queue multiple chest X-rays (multi-file upload or single ZIP archive) for screening."""
    try:
        exam_date = (request.form.get("examDate") or "").strip() or _utcnow().strftime("%Y-%m-%d")
        camp_label = (request.form.get("campLabel") or "Screening").strip()[:60]
        raw_start_id = (request.form.get("patientIdStart") or "").strip()

        if raw_start_id:
            try:
                next_pid = int(raw_start_id)
            except ValueError:
                return jsonify({"error": "Starting Patient ID must be a valid number."}), 400
        else:
            next_pid = _next_available_patient_id()

        candidates = []  # list of (filename, bytes_loader_or_bytes)
        rejected = []

        zip_upload = request.files.get("zipFile")
        multi_files = request.files.getlist("scanFiles")

        if zip_upload and zip_upload.filename:
            if not zip_upload.filename.lower().endswith(".zip"):
                return jsonify({"error": "Archive must be a .zip file."}), 400
            try:
                zf = zipfile.ZipFile(zip_upload.stream)
            except zipfile.BadZipFile:
                return jsonify({"error": "Uploaded file is not a valid ZIP archive."}), 400

            with zf:
                total_uncompressed = 0
                for info in zf.infolist():
                    if info.is_dir():
                        continue
                    norm_name = info.filename.replace("\\", "/")
                    base = os.path.basename(norm_name)
                    if not base or base.startswith(".") or "__MACOSX/" in norm_name:
                        continue
                    if len(candidates) + len(rejected) >= MAX_BATCH_FILES:
                        rejected.append({"filename": base, "reason": f"Batch cap reached ({MAX_BATCH_FILES} files max)."})
                        continue
                    if info.file_size > MAX_SINGLE_FILE_BYTES:
                        rejected.append({"filename": base, "reason": "File exceeds 20 MB limit inside ZIP."})
                        continue
                    total_uncompressed += info.file_size
                    if total_uncompressed > MAX_BATCH_TOTAL_BYTES:
                        rejected.append({"filename": base, "reason": "ZIP uncompressed size cap exceeded (150 MB)."})
                        break
                    candidates.append((base, zf.read(info)))
        elif multi_files:
            for f in multi_files:
                if not f.filename:
                    continue
                if len(candidates) + len(rejected) >= MAX_BATCH_FILES:
                    rejected.append({"filename": os.path.basename(f.filename), "reason": f"Batch cap reached ({MAX_BATCH_FILES} files max)."})
                    continue
                raw = f.read()
                candidates.append((os.path.basename(f.filename), raw))
        else:
            return jsonify({"error": "Provide one or more scanFiles or a zipFile."}), 400

        if not candidates and not rejected:
            return jsonify({"error": "No valid image files found in batch upload."}), 400

        queued = []
        for fname, raw_bytes in candidates:
            pid = next_pid
            stem = os.path.splitext(secure_filename(fname))[0] or f"scan_{pid}"
            patient_name = f"{camp_label} — {stem}"[:100]
            item, err = _ingest_single_image_bytes(
                raw_bytes,
                fname,
                pid,
                patient_name,
                exam_date,
                current_user.id,
            )
            if err:
                rejected.append({"filename": fname, "reason": err})
            else:
                queued.append(item)
                next_pid += 1

        status_code = 200 if queued else 400
        return (
            jsonify(
                {
                    "message": f"Queued {len(queued)} scan(s); rejected {len(rejected)}.",
                    "totalProcessed": len(queued) + len(rejected),
                    "queuedCount": len(queued),
                    "rejectedCount": len(rejected),
                    "queued": queued,
                    "rejected": rejected,
                }
            ),
            status_code,
        )
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500


def _execute_scan_inference(scan_id, model_mode, acting_username):
    """Run AI inference + persist artifacts for one scan (shared by sync & async routes)."""
    scan = db.session.get(ScanHistory, int(scan_id))
    if not scan:
        return None, ("Scan not found", 404)

    abs_image_path = _resolve_upload_path(scan.image_path)
    if not abs_image_path or not os.path.exists(abs_image_path):
        return None, ("Source scan image not found on server.", 404)

    patient = db.session.get(Patient, scan.patient_id) if scan.patient_id else None
    patient_meta = {
        "patientId": str(scan.patient_id or "Unknown"),
        "patientName": patient.full_name if patient else "Unknown",
        "age": str(patient.age) if patient and patient.age is not None else "N/A",
        "gender": patient.gender if patient and patient.gender else "Not recorded",
        "examDate": scan.exam_date or _utcnow().strftime("%Y-%m-%d"),
        "doctorName": acting_username,
    }

    report_uid = f"scan_{scan.id}_{uuid.uuid4().hex[:8]}"
    result = run_model(
        abs_image_path,
        patient_id=str(scan.patient_id or "Unknown"),
        report_uid=report_uid,
        model_mode=model_mode,
        patient_meta=patient_meta,
        output_dir=UPLOAD_DIR,
    )

    old_paths = [
        scan.annotated_image_path,
        scan.heatmap_image_path,
        scan.composite_image_path,
        scan.pdf_report_path,
    ] + _collect_pathology_sidecars(scan)
    for old_path in old_paths:
        old_abs = _resolve_upload_path(old_path)
        if old_abs and os.path.exists(old_abs):
            try:
                os.remove(old_abs)
            except OSError:
                pass

    stored_detections = []
    for det in result["detections"]:
        d_copy = dict(det)
        if d_copy.get("heatmapPath"):
            d_copy["heatmapPath"] = _rel_path(d_copy["heatmapPath"])
        if d_copy.get("annotatedPath"):
            d_copy["annotatedPath"] = _rel_path(d_copy["annotatedPath"])
        stored_detections.append(d_copy)

    scan.ai_prediction = result["text"]
    scan.primary_diagnosis = result["primaryDiagnosis"]
    scan.confidence_score = result["confidenceScore"]
    scan.detections_json = json.dumps(stored_detections)
    scan.model_mode = result["modelMode"]
    scan.device_used = result["device"]
    scan.inference_ms = result["inferenceMs"]
    scan.report_uid = report_uid
    scan.annotated_image_path = _rel_path(result["annotatedPath"])
    scan.heatmap_image_path = _rel_path(result["heatmapPath"])
    scan.composite_image_path = _rel_path(result["compositePath"])
    scan.pdf_report_path = _rel_path(result["pdfPath"])
    scan.review_status = "pending"
    scan.reviewed_by = None
    scan.reviewer_notes = None
    scan.reviewed_at = None
    scan.timestamp = _utcnow()
    db.session.commit()

    payload = {
        "scanId": scan.id,
        "patientId": scan.patient_id,
        "output": result["text"],
        "detections": _public_detections(stored_detections, scan_id=scan.id),
        "primaryDiagnosis": result["primaryDiagnosis"],
        "confidenceScore": result["confidenceScore"],
        "modelMode": result["modelMode"],
        "modelLabel": result["modelLabel"],
        "device": result["device"],
        "inferenceMs": result["inferenceMs"],
        "boxCount": result["boxCount"],
        "localizationMethod": result["localizationMethod"],
        "pdfUrl": f"/api/scans/{scan.id}/artifact/pdf",
        "annotatedImage": _encode_image_data_url(result["annotatedPath"]),
        "heatmapImage": _encode_image_data_url(result["heatmapPath"]),
        "compositeImage": _encode_image_data_url(result["compositePath"]),
        "timestamp": result["timestamp"],
    }
    return payload, None


def _prune_jobs_locked():
    if len(_JOBS) <= _MAX_JOBS:
        return
    ordered = sorted(_JOBS.items(), key=lambda kv: kv[1].get("createdAt", ""))
    for key, _ in ordered[: len(_JOBS) - _MAX_JOBS]:
        _JOBS.pop(key, None)


def _run_inference_job(job_id, scan_id, model_mode, acting_username):
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if not job:
            return
        job["status"] = "running"
        job["startedAt"] = _utcnow().strftime("%Y-%m-%d %H:%M:%S")

    with app.app_context():
        try:
            payload, err = _execute_scan_inference(scan_id, model_mode, acting_username)
            with _JOBS_LOCK:
                if err:
                    _JOBS[job_id]["status"] = "failed"
                    _JOBS[job_id]["error"] = err[0]
                else:
                    # Keep job registry lightweight (omit redundant base64 strings from polled payload)
                    _JOBS[job_id]["status"] = "completed"
                    _JOBS[job_id]["result"] = {
                        k: v for k, v in payload.items()
                        if k not in ("annotatedImage", "heatmapImage", "compositeImage")
                    }
                _JOBS[job_id]["finishedAt"] = _utcnow().strftime("%Y-%m-%d %H:%M:%S")
        except Exception as exc:
            db.session.rollback()
            with _JOBS_LOCK:
                _JOBS[job_id]["status"] = "failed"
                _JOBS[job_id]["error"] = str(exc)
                _JOBS[job_id]["finishedAt"] = _utcnow().strftime("%Y-%m-%d %H:%M:%S")
        finally:
            db.session.remove()


@app.route("/run-test", methods=["POST"])
@token_required
def run_test(current_user):
    try:
        data = request.get_json(silent=True) or {}
        scan_id = data.get("scanId")
        model_mode = (data.get("modelMode") or "ensemble").strip().lower()
        if not scan_id:
            return jsonify({"error": "Missing scanId"}), 400

        payload, err = _execute_scan_inference(scan_id, model_mode, current_user.username)
        if err:
            return jsonify({"error": err[0]}), err[1]
        return jsonify(payload), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500


@app.route("/api/scans/<int:scan_id>/enqueue", methods=["POST"])
@token_required
def enqueue_scan(current_user, scan_id):
    scan = db.session.get(ScanHistory, scan_id)
    if not scan:
        return jsonify({"error": "Scan not found"}), 404
    abs_image_path = _resolve_upload_path(scan.image_path)
    if not abs_image_path or not os.path.exists(abs_image_path):
        return jsonify({"error": "Source scan image not found on server."}), 404

    data = request.get_json(silent=True) or {}
    model_mode = (data.get("modelMode") or "ensemble").strip().lower()
    job_id = uuid.uuid4().hex[:12]
    record = {
        "jobId": job_id,
        "scanId": scan_id,
        "modelMode": model_mode,
        "status": "queued",
        "createdAt": _utcnow().strftime("%Y-%m-%d %H:%M:%S"),
        "startedAt": None,
        "finishedAt": None,
        "result": None,
        "error": None,
    }
    with _JOBS_LOCK:
        _JOBS[job_id] = record
        _prune_jobs_locked()

    _JOB_EXECUTOR.submit(_run_inference_job, job_id, scan_id, model_mode, current_user.username)
    return jsonify(record), 202


@app.route("/api/jobs/<job_id>", methods=["GET"])
@token_required
def get_job_status(current_user, job_id):
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if not job:
            return jsonify({"error": "Job not found"}), 404
        return jsonify(dict(job)), 200


@app.route("/api/jobs", methods=["GET"])
@token_required
def list_jobs(current_user):
    with _JOBS_LOCK:
        ordered = sorted(_JOBS.values(), key=lambda j: j.get("createdAt", ""), reverse=True)[:20]
        return jsonify([dict(j) for j in ordered]), 200


@app.route("/api/scans/<int:scan_id>", methods=["GET"])
@token_required
def get_scan(current_user, scan_id):
    scan = db.session.get(ScanHistory, scan_id)
    if not scan:
        return jsonify({"error": "Scan not found"}), 404
    return jsonify(_serialize_scan(scan, include_full_report=True)), 200


@app.route("/api/patients/<int:patient_id>/scans", methods=["GET"])
@token_required
def get_patient_scans(current_user, patient_id):
    patient = db.session.get(Patient, patient_id)
    if not patient:
        return jsonify({"error": "Patient not found"}), 404
    scans = (
        ScanHistory.query.filter(
            ScanHistory.patient_id == patient_id,
            ScanHistory.ai_prediction.isnot(None),
        )
        .order_by(ScanHistory.timestamp.asc(), ScanHistory.id.asc())
        .all()
    )
    return (
        jsonify(
            {
                "patient": {
                    "id": patient.id,
                    "fullName": patient.full_name,
                    "age": patient.age,
                    "gender": patient.gender or "Not recorded",
                },
                "totalScans": len(scans),
                "scans": [_serialize_scan(s, include_full_report=True) for s in scans],
            }
        ),
        200,
    )


VALID_REVIEW_STATUSES = {"pending", "confirmed", "false_positive", "follow_up"}


@app.route("/api/scans/<int:scan_id>/review", methods=["PATCH"])
@token_required
@role_required("admin", "doctor")
def review_scan(current_user, scan_id):
    try:
        scan = db.session.get(ScanHistory, scan_id)
        if not scan:
            return jsonify({"error": "Scan not found"}), 404
        if not scan.ai_prediction:
            return jsonify({"error": "Run AI analysis before signing off on this scan."}), 400

        data = request.get_json(silent=True) or {}
        status = (data.get("status") or "").strip().lower()
        notes = str(data.get("notes") or "").strip()[:2000]
        if status not in VALID_REVIEW_STATUSES:
            return (
                jsonify(
                    {
                        "error": f"Invalid review status. Choose one of: {', '.join(sorted(VALID_REVIEW_STATUSES))}."
                    }
                ),
                400,
            )

        now = _utcnow()
        reviewer_name = current_user.full_name or f"Dr. {current_user.username}"
        scan.review_status = status
        scan.reviewer_notes = notes or None
        if status == "pending":
            scan.reviewed_by = None
            scan.reviewed_at = None
        else:
            scan.reviewed_by = reviewer_name
            scan.reviewed_at = now
        db.session.commit()

        # Regenerate PDF with Physician Sign-Off block (fast: reuses existing composite image)
        pdf_abs = _resolve_upload_path(scan.pdf_report_path)
        comp_abs = _resolve_upload_path(scan.composite_image_path)
        if pdf_abs:
            patient = db.session.get(Patient, scan.patient_id) if scan.patient_id else None
            doctor = db.session.get(User, scan.doctor_id) if scan.doctor_id else None
            patient_meta = {
                "patientId": str(scan.patient_id or "Unknown"),
                "patientName": patient.full_name if patient else "Unknown",
                "age": str(patient.age) if patient and patient.age is not None else "N/A",
                "gender": patient.gender if patient and patient.gender else "Not recorded",
                "examDate": scan.exam_date or now.strftime("%Y-%m-%d"),
                "doctorName": doctor.username if doctor else reviewer_name,
            }
            review_info = {
                "status": scan.review_status,
                "reviewerName": scan.reviewed_by,
                "notes": scan.reviewer_notes or "",
                "reviewedAt": scan.reviewed_at.strftime("%Y-%m-%d %H:%M:%S UTC") if scan.reviewed_at else "",
            }
            try:
                generate_pdf_report(
                    comp_abs,
                    _parse_detections(scan),
                    patient_id=str(scan.patient_id or "Unknown"),
                    patient_meta=patient_meta,
                    model_label=scan.model_mode or "legacy",
                    device_name=scan.device_used or "CPU",
                    inference_ms=scan.inference_ms or 0.0,
                    pdf_path=pdf_abs,
                    review_info=review_info,
                )
            except Exception as pdf_err:
                print(f"[RespiGuard] Failed to refresh PDF sign-off block: {pdf_err}")

        return jsonify(_serialize_scan(scan, include_full_report=True)), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500


@app.route("/api/scans/<int:scan_id>/artifact/<artifact_type>", methods=["GET"])
@token_required
def get_scan_artifact(current_user, scan_id, artifact_type):
    scan = db.session.get(ScanHistory, scan_id)
    if not scan:
        return jsonify({"error": "Scan not found"}), 404

    path_map = {
        "pdf": (scan.pdf_report_path, "application/pdf"),
        "annotated": (scan.annotated_image_path, "image/png"),
        "heatmap": (scan.heatmap_image_path, "image/png"),
        "composite": (scan.composite_image_path, "image/png"),
        "original": (scan.image_path, None),
    }
    if artifact_type not in path_map:
        return jsonify({"error": "Invalid artifact type"}), 400

    stored_path, mimetype = path_map[artifact_type]
    abs_path = _resolve_upload_path(stored_path)
    if not abs_path or not os.path.exists(abs_path):
        return jsonify({"error": f"{artifact_type} artifact not found"}), 404

    if mimetype is None:
        ext = os.path.splitext(abs_path)[1].lower()
        mimetype = "image/png" if ext == ".png" else "image/jpeg"

    return send_file(abs_path, mimetype=mimetype)


@app.route("/api/scans/<int:scan_id>/pathology/<slug>/<kind>", methods=["GET"])
@token_required
def get_pathology_artifact(current_user, scan_id, slug, kind):
    if kind not in ("heatmap", "annotated"):
        return jsonify({"error": "Invalid pathology artifact kind"}), 400
    scan = db.session.get(ScanHistory, scan_id)
    if not scan:
        return jsonify({"error": "Scan not found"}), 404

    safe_slug = secure_filename(slug)
    field_key = "heatmapPath" if kind == "heatmap" else "annotatedPath"
    match = next(
        (d for d in _parse_detections(scan) if d.get("slug") == safe_slug),
        None,
    )
    if not match or not match.get(field_key):
        return jsonify({"error": f"{kind} artifact not found for {safe_slug}"}), 404

    abs_path = _resolve_upload_path(match[field_key])
    if not abs_path or not os.path.exists(abs_path):
        return jsonify({"error": f"{kind} file missing on disk"}), 404
    return send_file(abs_path, mimetype="image/png")


@app.route("/api/scans/<int:scan_id>", methods=["DELETE"])
@token_required
@role_required("admin", "doctor")
def delete_scan(current_user, scan_id):
    try:
        scan = db.session.get(ScanHistory, scan_id)
        if not scan:
            return jsonify({"error": "Scan not found"}), 404

        paths_to_check = [
            scan.annotated_image_path,
            scan.heatmap_image_path,
            scan.composite_image_path,
            scan.pdf_report_path,
        ] + _collect_pathology_sidecars(scan)
        # Delete the txt sidecar if report_uid exists
        if scan.report_uid:
            paths_to_check.append(os.path.join(UPLOAD_DIR, f"{scan.report_uid}_report.txt"))

        # Only delete the source image if no other ScanHistory row references it
        other_refs = ScanHistory.query.filter(
            ScanHistory.image_path == scan.image_path, ScanHistory.id != scan.id
        ).count()
        if other_refs == 0:
            paths_to_check.append(scan.image_path)

        db.session.delete(scan)
        db.session.commit()

        for rel in paths_to_check:
            abs_p = _resolve_upload_path(rel)
            if abs_p and os.path.exists(abs_p):
                try:
                    os.remove(abs_p)
                except OSError:
                    pass

        return jsonify({"message": "Scan deleted successfully", "scanId": scan_id}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500


@app.route("/get-pdf/<report_id>", methods=["GET"])
@token_required
def get_pdf(current_user, report_id):
    safe_id = secure_filename(report_id)
    pdf_path = _resolve_upload_path(os.path.join(UPLOAD_DIR, f"{safe_id}_report.pdf"))
    if pdf_path and os.path.exists(pdf_path):
        return send_file(pdf_path, mimetype="application/pdf")
    return jsonify({"error": "PDF not found"}), 404


@app.route("/api/random-test", methods=["GET"])
@token_required
def run_random_test(current_user):
    try:
        model_mode = (request.args.get("modelMode") or "ensemble").strip().lower()
        if not os.path.isdir(VINDR_TEST_DIR):
            return jsonify({"error": "VinDr-CXR test directory not found."}), 404

        images = [
            f
            for f in os.listdir(VINDR_TEST_DIR)
            if f.lower().endswith((".png", ".jpg", ".jpeg"))
        ]
        if not images:
            return jsonify({"error": "No test images found"}), 404

        selected_image = random.choice(images)
        image_path = os.path.join(VINDR_TEST_DIR, selected_image)
        report_uid = f"TEST_{uuid.uuid4().hex[:8]}"
        _cleanup_old_test_artifacts(UPLOAD_DIR)

        result = run_model(
            image_path,
            patient_id=report_uid,
            report_uid=report_uid,
            model_mode=model_mode,
            patient_meta={
                "patientId": report_uid,
                "patientName": "VinDr-CXR Benchmark Sample",
                "age": "N/A",
                "gender": "N/A",
                "examDate": _utcnow().strftime("%Y-%m-%d"),
                "doctorName": current_user.username,
            },
            output_dir=UPLOAD_DIR,
        )

        return (
            jsonify(
                {
                    "imageName": selected_image,
                    "reportUid": report_uid,
                    "imageData": _encode_image_data_url(result["compositePath"]),
                    "annotatedImage": _encode_image_data_url(result["annotatedPath"]),
                    "heatmapImage": _encode_image_data_url(result["heatmapPath"]),
                    "compositeImage": _encode_image_data_url(result["compositePath"]),
                    "detections": _public_detections(result["detections"], inline_images=True),
                    "primaryDiagnosis": result["primaryDiagnosis"],
                    "confidenceScore": result["confidenceScore"],
                    "modelMode": result["modelMode"],
                    "modelLabel": result["modelLabel"],
                    "device": result["device"],
                    "inferenceMs": result["inferenceMs"],
                    "boxCount": result["boxCount"],
                    "localizationMethod": result["localizationMethod"],
                    "pdfUrl": f"/get-pdf/{report_uid}",
                    "output": result["text"],
                }
            ),
            200,
        )
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/history", methods=["GET"])
@token_required
def get_history(current_user):
    try:
        q = (request.args.get("q") or "").strip().lower()
        model_filter = (request.args.get("modelMode") or "").strip().lower()

        scans = (
            ScanHistory.query.filter(ScanHistory.ai_prediction.isnot(None))
            .order_by(ScanHistory.timestamp.desc())
            .all()
        )
        items = [_serialize_scan(s) for s in scans]
        if model_filter and model_filter != "all":
            items = [it for it in items if (it.get("modelMode") or "").lower() == model_filter]
        if q:
            items = [
                it
                for it in items
                if q in str(it.get("patientId", "")).lower()
                or q in (it.get("patientName") or "").lower()
                or q in (it.get("primaryDiagnosis") or "").lower()
                or q in (it.get("doctorName") or "").lower()
            ]
        return jsonify(items), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/profile", methods=["GET"])
@token_required
def get_profile(current_user):
    return jsonify(_serialize_profile(current_user)), 200


@app.route("/api/profile", methods=["PUT"])
@token_required
def update_profile(current_user):
    try:
        data = request.get_json(silent=True) or {}
        field_map = {
            "fullname": "full_name",
            "email": "email",
            "phone": "phone",
            "qualification": "qualification",
            "specialization": "specialization",
            "experience": "experience",
            "availability": "availability",
            "hospital": "hospital",
            "address": "address",
        }
        for json_key, col_name in field_map.items():
            if json_key in data:
                val = str(data[json_key] or "").strip()
                setattr(current_user, col_name, val[:200] if val else None)
        db.session.commit()
        return jsonify(_serialize_profile(current_user)), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500


@app.route("/api/change-password", methods=["POST"])
@token_required
def change_password(current_user):
    try:
        data = request.get_json(silent=True) or {}
        current_pw = data.get("currentPassword") or ""
        new_pw = data.get("newPassword") or ""
        if not current_pw or not check_password_hash(current_user.password_hash, current_pw):
            return jsonify({"error": "Current password is incorrect."}), 400
        if len(new_pw) < 8:
            return jsonify({"error": "New password must be at least 8 characters long."}), 400
        current_user.password_hash = generate_password_hash(new_pw, method="pbkdf2:sha256")
        db.session.commit()
        return jsonify({"message": "Password updated successfully."}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500


@app.route("/api/admin/users", methods=["GET"])
@token_required
@role_required("admin")
def admin_list_users(current_user):
    users = User.query.order_by(User.id.asc()).all()
    return jsonify([_serialize_profile(u) for u in users]), 200


@app.route("/api/admin/users", methods=["POST"])
@token_required
@role_required("admin")
def admin_create_user(current_user):
    try:
        data = request.get_json(silent=True) or {}
        username = (data.get("username") or "").strip()
        password = data.get("password") or ""
        role = (data.get("role") or "doctor").strip().lower()
        fullname = (data.get("fullname") or "").strip() or None
        email = (data.get("email") or "").strip() or None

        if not username or len(username) < 3:
            return jsonify({"error": "Username must be at least 3 characters."}), 400
        if len(password) < 8:
            return jsonify({"error": "Password must be at least 8 characters."}), 400
        if role not in VALID_ROLES:
            return jsonify({"error": f"Invalid role. Allowed: {', '.join(sorted(VALID_ROLES))}."}), 400
        if User.query.filter_by(username=username).first():
            return jsonify({"error": "Username already exists."}), 409

        user = User(
            username=username,
            password_hash=generate_password_hash(password, method="pbkdf2:sha256"),
            role=role,
            is_active=True,
            full_name=fullname,
            email=email,
        )
        db.session.add(user)
        db.session.commit()
        return jsonify(_serialize_profile(user)), 201
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500


@app.route("/api/admin/users/<int:user_id>", methods=["PATCH"])
@token_required
@role_required("admin")
def admin_update_user(current_user, user_id):
    try:
        user = db.session.get(User, user_id)
        if not user:
            return jsonify({"error": "User not found."}), 404
        data = request.get_json(silent=True) or {}

        if "role" in data:
            role = str(data["role"] or "").strip().lower()
            if role not in VALID_ROLES:
                return jsonify({"error": f"Invalid role. Allowed: {', '.join(sorted(VALID_ROLES))}."}), 400
            if user.id == current_user.id and role != "admin":
                return jsonify({"error": "You cannot remove your own admin role."}), 400
            user.role = role

        if "isActive" in data:
            active = bool(data["isActive"])
            if user.id == current_user.id and not active:
                return jsonify({"error": "You cannot disable your own account."}), 400
            user.is_active = active

        db.session.commit()
        return jsonify(_serialize_profile(user)), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500


@app.errorhandler(429)
def rate_limited(_err):
    return jsonify({"error": "Too many requests. Please wait a minute and try again."}), 429


@app.errorhandler(413)
def file_too_large(_err):
    return jsonify({"error": "Upload too large. Max 20 MB per image / 100 MB per batch."}), 413


@app.errorhandler(404)
def not_found(_err):
    return jsonify({"error": "Endpoint or resource not found."}), 404


@app.errorhandler(500)
def server_error(_err):
    return jsonify({"error": "Internal server error."}), 500


@app.route("/api/pending-scans", methods=["GET"])
@token_required
def pending_scans(current_user):
    try:
        scans = (
            ScanHistory.query.filter(ScanHistory.ai_prediction.is_(None))
            .order_by(ScanHistory.timestamp.desc())
            .all()
        )
        return jsonify([_serialize_scan(s) for s in scans]), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/analytics", methods=["GET"])
@token_required
def get_analytics(current_user):
    try:
        patients = Patient.query.all()
        scans = ScanHistory.query.order_by(ScanHistory.timestamp.asc()).all()

        completed = [s for s in scans if s.ai_prediction is not None]
        pending = [s for s in scans if s.ai_prediction is None]

        critical_cases = 0
        clear_scans = 0
        disease_counts = {}
        monthly_counts = {}
        model_usage = {}
        latencies = []

        for scan in completed:
            if scan.inference_ms is not None:
                latencies.append(scan.inference_ms)
            mode = scan.model_mode or "legacy"
            model_usage[mode] = model_usage.get(mode, 0) + 1

            month_key = scan.timestamp.strftime("%b %Y") if scan.timestamp else "Unknown"
            monthly_counts[month_key] = monthly_counts.get(month_key, 0) + 1

            detections = _parse_detections(scan)
            if detections:
                top_conf = max(d.get("confidence", 0.0) for d in detections)
                if top_conf >= 0.7:
                    critical_cases += 1
                for d in detections:
                    name = d.get("disease", "Unknown")
                    disease_counts[name] = disease_counts.get(name, 0) + 1
            else:
                primary = scan.primary_diagnosis
                if not primary:
                    primary, _ = _extract_primary_from_text(scan.ai_prediction)
                if primary and "no significant" in primary.lower():
                    clear_scans += 1
                elif primary:
                    disease_counts[primary] = disease_counts.get(primary, 0) + 1

        at_risk = max(0, len(completed) - clear_scans - critical_cases)

        demo_buckets = {b: {"ageGroup": b, "male": 0, "female": 0, "other": 0} for b in ["0-18", "19-35", "36-50", "51-65", "65+", "Unknown"]}
        for p in patients:
            b = _age_bucket(p.age)
            g = (p.gender or "").lower()
            if g == "male":
                demo_buckets[b]["male"] += 1
            elif g == "female":
                demo_buckets[b]["female"] += 1
            else:
                demo_buckets[b]["other"] += 1
        demographics = [v for v in demo_buckets.values() if v["male"] + v["female"] + v["other"] > 0]

        disease_distribution = [
            {"name": name, "value": count}
            for name, count in sorted(disease_counts.items(), key=lambda x: -x[1])[:8]
        ]
        monthly_volume = [
            {"month": month, "scans": count}
            for month, count in monthly_counts.items()
        ]

        return (
            jsonify(
                {
                    "summary": {
                        "totalPatients": len(patients),
                        "totalScans": len(scans),
                        "completedScans": len(completed),
                        "pendingScans": len(pending),
                        "criticalCases": critical_cases,
                        "clearScans": clear_scans,
                        "avgInferenceMs": round(sum(latencies) / len(latencies), 1)
                        if latencies
                        else None,
                    },
                    "monthlyVolume": monthly_volume,
                    "statusDistribution": [
                        {"name": "Clear", "value": clear_scans},
                        {"name": "Needs Review", "value": at_risk},
                        {"name": "High Confidence Finding", "value": critical_cases},
                    ],
                    "demographics": demographics,
                    "diseaseDistribution": disease_distribution,
                    "modelUsage": [
                        {"model": k, "count": v} for k, v in model_usage.items()
                    ],
                    "modelInfo": get_model_status(),
                }
            ),
            200,
        )
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/feedback", methods=["POST"])
@token_required
def submit_feedback(current_user):
    try:
        data = request.get_json(silent=True) or {}
        rating = int(data.get("rating", 5))
        comments = (data.get("comments") or "").strip()

        if rating < 1 or rating > 5:
            return jsonify({"error": "Rating must be between 1 and 5."}), 400
        if not comments:
            return jsonify({"error": "Please provide feedback comments."}), 400

        fb = Feedback(doctor_id=current_user.id, rating=rating, comments=comments)
        db.session.add(fb)
        db.session.commit()

        return (
            jsonify(
                {
                    "message": "Feedback saved successfully.",
                    "id": fb.id,
                    "rating": fb.rating,
                    "createdAt": fb.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                }
            ),
            201,
        )
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500


@app.route("/api/feedback", methods=["GET"])
@token_required
def list_feedback(current_user):
    entries = Feedback.query.order_by(Feedback.created_at.desc()).limit(50).all()
    result = []
    for fb in entries:
        doc = db.session.get(User, fb.doctor_id) if fb.doctor_id else None
        result.append(
            {
                "id": fb.id,
                "doctorName": doc.username if doc else "Unknown",
                "rating": fb.rating,
                "comments": fb.comments,
                "createdAt": fb.created_at.strftime("%Y-%m-%d %H:%M:%S"),
            }
        )
    return jsonify(result), 200


if __name__ == "__main__":
    app.run(
        debug=os.environ.get("FLASK_DEBUG", "false").lower() == "true",
        port=5000,
    )
