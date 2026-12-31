import io
import os
import shutil
import sys
import tempfile
import time
import unittest
import zipfile
from unittest import mock

from werkzeug.security import generate_password_hash

# Isolate DB & skip slow CUDA warmup BEFORE importing app
TMP_DIR = tempfile.mkdtemp(prefix="respiguard_test_")
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(TMP_DIR, "test.db")
os.environ["RESPIGUARD_SECRET_KEY"] = "unit-test-secret-key-at-least-32-bytes-long"
os.environ["RESPIGUARD_SKIP_WARMUP"] = "true"
os.environ["LOGIN_RATE_LIMIT"] = "50 per minute"

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND_DIR)

# Stub model loader before importing app so API tests run in <1s
fake_test_mod = mock.MagicMock()
fake_test_mod.get_model_status.return_value = {
    "device": "cpu",
    "deviceName": "MockCPU",
    "cudaAvailable": False,
    "loadedModels": ["resnet50", "densenet121"],
    "defaultMode": "ensemble",
    "localizationMethod": "Grad-CAM++",
}


def _fake_run_model(image_path, patient_id="Unknown", report_uid=None, model_mode="ensemble", patient_meta=None, output_dir=None):
    os.makedirs(output_dir, exist_ok=True)
    ann = os.path.join(output_dir, f"{report_uid}_annotated.png")
    hm = os.path.join(output_dir, f"{report_uid}_heatmap.png")
    comp = os.path.join(output_dir, f"{report_uid}_composite.png")
    pdf = os.path.join(output_dir, f"{report_uid}_report.pdf")
    txt = os.path.join(output_dir, f"{report_uid}_report.txt")
    p_hm = os.path.join(output_dir, f"{report_uid}_hm_cardiomegaly.png")
    p_ann = os.path.join(output_dir, f"{report_uid}_ann_cardiomegaly.png")
    for p in (ann, hm, comp, p_hm, p_ann):
        with open(p, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n")
    with open(pdf, "wb") as f:
        f.write(b"%PDF-1.4\n%%EOF")
    with open(txt, "w", encoding="utf-8") as f:
        f.write("FINDINGS:\nCARDIOMEGALY\nIMPRESSION:\nTest")
    return {
        "text": "FINDINGS:\nCARDIOMEGALY\nIMPRESSION:\nTest",
        "pdfPath": pdf,
        "annotatedPath": ann,
        "heatmapPath": hm,
        "compositePath": comp,
        "txtPath": txt,
        "timestamp": "2026-12-28 12:00:00",
        "detections": [
            {
                "disease": "Cardiomegaly",
                "slug": "cardiomegaly",
                "confidence": 0.78,
                "location": "Cardiac silhouette",
                "modelScores": {"resnet50": 0.80, "densenet121": 0.74},
                "bboxes": [{"x1": 100, "y1": 120, "x2": 320, "y2": 340, "areaPct": 12.5}],
                "recommendations": ["Cardiac workup"],
                "heatmapPath": p_hm,
                "annotatedPath": p_ann,
            }
        ],
        "primaryDiagnosis": "Cardiomegaly",
        "confidenceScore": 0.78,
        "modelMode": model_mode,
        "modelLabel": "Mock Ensemble",
        "device": "MockCPU",
        "inferenceMs": 123.4,
        "boxCount": 1,
        "localizationMethod": "Grad-CAM++",
    }


def _fake_convert_dicom(dicom_path, out_png_path):
    with open(out_png_path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
    return {
        "modality": "CR",
        "viewPosition": "PA",
        "photometric": "MONOCHROME1",
        "invertedFromMonochrome1": True,
        "windowed": True,
        "width": 512,
        "height": 512,
        "studyDate": "20261229",
    }


fake_test_mod.run_model.side_effect = _fake_run_model
fake_test_mod.convert_dicom_to_png.side_effect = _fake_convert_dicom
fake_test_mod.generate_pdf_report.return_value = "refreshed.pdf"
fake_test_mod.validate_xray_image.return_value = {
    "valid": True,
    "reason": None,
    "metrics": {"width": 512, "height": 512},
    "warnings": [],
}
sys.modules["test"] = fake_test_mod

import app as backend  # noqa: E402

backend.UPLOAD_DIR = os.path.join(TMP_DIR, "uploads")
os.makedirs(backend.UPLOAD_DIR, exist_ok=True)


class RespiGuardApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with backend.app.app_context():
            backend.ensure_schema()
            if not backend.User.query.filter_by(username="test_doc").first():
                u = backend.User(
                    username="test_doc",
                    password_hash=generate_password_hash("TestPass123!", method="pbkdf2:sha256"),
                    role="doctor",
                )
                backend.db.session.add(u)
                backend.db.session.commit()
        cls.client = backend.app.test_client()
        login_res = cls.client.post(
            "/api/login", json={"username": "test_doc", "password": "TestPass123!"}
        )
        assert login_res.status_code == 200
        cls.headers = {"Authorization": f"Bearer {login_res.get_json()['token']}"}

    @classmethod
    def tearDownClass(cls):
        with backend.app.app_context():
            backend.db.session.remove()
            backend.db.engine.dispose()
        shutil.rmtree(TMP_DIR, ignore_errors=True)

    def test_health_and_auth_guards(self):
        self.assertEqual(self.client.get("/api/health").status_code, 200)
        self.assertEqual(self.client.get("/api/history").status_code, 401)
        self.assertEqual(self.client.get("/api/random-test").status_code, 401)
        self.assertEqual(self.client.get("/api/profile").status_code, 401)
        self.assertEqual(self.client.get("/api/analytics").status_code, 401)

    def test_profile_get_and_update(self):
        res = self.client.get("/api/profile", headers=self.headers)
        self.assertEqual(res.status_code, 200)
        upd = self.client.put(
            "/api/profile",
            headers=self.headers,
            json={"fullname": "Dr. Test Updated", "hospital": "Unit Test Hospital"},
        )
        self.assertEqual(upd.status_code, 200)
        data = upd.get_json()
        self.assertEqual(data["fullname"], "Dr. Test Updated")
        self.assertEqual(data["hospital"], "Unit Test Hospital")

    def test_submit_validation(self):
        bad_id = self.client.post(
            "/api/submit-scan",
            headers=self.headers,
            data={"patientId": "abc", "patientName": "X", "scanFile": (io.BytesIO(b"123"), "a.jpg")},
            content_type="multipart/form-data",
        )
        self.assertEqual(bad_id.status_code, 400)

        bad_ext = self.client.post(
            "/api/submit-scan",
            headers=self.headers,
            data={"patientId": "101", "patientName": "X", "scanFile": (io.BytesIO(b"123"), "a.exe")},
            content_type="multipart/form-data",
        )
        self.assertEqual(bad_ext.status_code, 400)

        # Quality gate rejection deletes temp upload and returns 400
        before = set(os.listdir(backend.UPLOAD_DIR))
        fake_test_mod.validate_xray_image.return_value = {
            "valid": False,
            "reason": "Color image detected.",
            "metrics": {"colorSpread": 42.0},
            "warnings": [],
        }
        try:
            rejected = self.client.post(
                "/api/submit-scan",
                headers=self.headers,
                data={"patientId": "102", "patientName": "Y", "scanFile": (io.BytesIO(b"\xff\xd8\xff"), "selfie.jpg")},
                content_type="multipart/form-data",
            )
            self.assertEqual(rejected.status_code, 400)
            self.assertIn("Color image", rejected.get_json()["error"])
            self.assertEqual(set(os.listdir(backend.UPLOAD_DIR)), before)
        finally:
            fake_test_mod.validate_xray_image.return_value = {
                "valid": True,
                "reason": None,
                "metrics": {"width": 512, "height": 512},
                "warnings": [],
            }

    def test_full_scan_lifecycle_and_filters(self):
        sub = self.client.post(
            "/api/submit-scan",
            headers=self.headers,
            data={
                "patientId": "7001",
                "patientName": "Alice Miner",
                "age": "42",
                "gender": "Female",
                "examDate": "2026-12-28",
                "scanFile": (io.BytesIO(b"\xff\xd8\xff\xe0"), "chest.jpg"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(sub.status_code, 200)
        scan_id = sub.get_json()["scanId"]
        self.assertEqual(sub.get_json()["scan"]["gender"], "Female")

        pending = self.client.get("/api/pending-scans", headers=self.headers).get_json()
        self.assertTrue(any(s["id"] == scan_id for s in pending))

        run = self.client.post(
            "/run-test",
            headers=self.headers,
            json={"scanId": scan_id, "modelMode": "ensemble"},
        )
        self.assertEqual(run.status_code, 200)
        rj = run.get_json()
        self.assertEqual(rj["primaryDiagnosis"], "Cardiomegaly")
        self.assertEqual(rj["boxCount"], 1)
        self.assertTrue(rj["annotatedImage"].startswith("data:image/png;base64,"))

        # Artifacts (use context managers to close file handles cleanly)
        with self.client.get(f"/api/scans/{scan_id}/artifact/pdf", headers=self.headers) as r_pdf:
            self.assertEqual(r_pdf.status_code, 200)
        with self.client.get(f"/api/scans/{scan_id}/artifact/heatmap", headers=self.headers) as r_hm:
            self.assertEqual(r_hm.status_code, 200)
        self.assertEqual(self.client.get(f"/api/scans/{scan_id}/artifact/bogus", headers=self.headers).status_code, 400)

        # Per-pathology Grad-CAM++ endpoints & no leaked server disk paths
        det0 = rj["detections"][0]
        self.assertNotIn("heatmapPath", det0)
        self.assertEqual(det0["heatmapUrl"], f"/api/scans/{scan_id}/pathology/cardiomegaly/heatmap")
        with self.client.get(det0["heatmapUrl"], headers=self.headers) as r_phm:
            self.assertEqual(r_phm.status_code, 200)
        with self.client.get(det0["annotatedUrl"], headers=self.headers) as r_pann:
            self.assertEqual(r_pann.status_code, 200)
        self.assertEqual(
            self.client.get(f"/api/scans/{scan_id}/pathology/cardiomegaly/bogus", headers=self.headers).status_code,
            400,
        )

        # History search & model filter
        h_match = self.client.get("/api/history?q=cardiomegaly&modelMode=ensemble", headers=self.headers).get_json()
        self.assertTrue(any(s["id"] == scan_id for s in h_match))
        h_miss = self.client.get("/api/history?q=cardiomegaly&modelMode=resnet50", headers=self.headers).get_json()
        self.assertFalse(any(s["id"] == scan_id for s in h_miss))

        # Analytics reflects real scan
        stats = self.client.get("/api/analytics", headers=self.headers).get_json()["summary"]
        self.assertGreaterEqual(stats["completedScans"], 1)
        self.assertEqual(stats["criticalCases"], 1)

        # Feedback persistence
        fb = self.client.post("/api/feedback", headers=self.headers, json={"rating": 4, "comments": "Looks good"})
        self.assertEqual(fb.status_code, 201)
        fbs = self.client.get("/api/feedback", headers=self.headers).get_json()
        self.assertEqual(len(fbs), 1)

        # Physician review sign-off workflow
        bad_rv = self.client.patch(
            f"/api/scans/{scan_id}/review",
            headers=self.headers,
            json={"status": "invalid_status"},
        )
        self.assertEqual(bad_rv.status_code, 400)

        fake_test_mod.generate_pdf_report.reset_mock()
        ok_rv = self.client.patch(
            f"/api/scans/{scan_id}/review",
            headers=self.headers,
            json={"status": "confirmed", "notes": "Correlates with PA film & ECG."},
        )
        self.assertEqual(ok_rv.status_code, 200)
        rv_data = ok_rv.get_json()
        self.assertEqual(rv_data["reviewStatus"], "confirmed")
        self.assertEqual(rv_data["reviewerNotes"], "Correlates with PA film & ECG.")
        self.assertIsNotNone(rv_data["reviewedBy"])
        self.assertIsNotNone(rv_data["reviewedAt"])
        self.assertTrue(fake_test_mod.generate_pdf_report.called)
        self.assertEqual(
            fake_test_mod.generate_pdf_report.call_args.kwargs["review_info"]["status"],
            "confirmed",
        )

        # Delete cleans DB + artifacts (including per-pathology sidecars)
        dres = self.client.delete(f"/api/scans/{scan_id}", headers=self.headers)
        self.assertEqual(dres.status_code, 200)
        self.assertEqual(self.client.get(f"/api/scans/{scan_id}", headers=self.headers).status_code, 404)
        leftover_sidecars = [
            f for f in os.listdir(backend.UPLOAD_DIR)
            if f.startswith(f"scan_{scan_id}_")
        ]
        self.assertEqual(leftover_sidecars, [])

    def test_dicom_upload_converts_to_png(self):
        res = self.client.post(
            "/api/submit-scan",
            headers=self.headers,
            data={
                "patientId": "8008",
                "patientName": "DICOM Patient",
                "age": "49",
                "gender": "Male",
                "scanFile": (io.BytesIO(b"DICM"), "study.dcm"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertTrue(body["scan"]["scanFile"].endswith(".png"))
        self.assertEqual(body["dicomMetadata"]["photometric"], "MONOCHROME1")
        self.assertTrue(body["dicomMetadata"]["invertedFromMonochrome1"])
        # Clean up test row
        self.client.delete(f"/api/scans/{body['scanId']}", headers=self.headers)

    def test_longitudinal_patient_scans(self):
        self.assertEqual(self.client.get("/api/patients/999999/scans", headers=self.headers).status_code, 404)
        ids = []
        for idx in range(2):
            sub = self.client.post(
                "/api/submit-scan",
                headers=self.headers,
                data={
                    "patientId": "9010",
                    "patientName": "Repeat Miner",
                    "age": "55",
                    "gender": "Male",
                    "examDate": f"2026-12-2{idx + 1}",
                    "scanFile": (io.BytesIO(b"\xff\xd8\xff\xe0"), f"visit{idx + 1}.jpg"),
                },
                content_type="multipart/form-data",
            )
            self.assertEqual(sub.status_code, 200)
            sid = sub.get_json()["scanId"]
            ids.append(sid)
            rt = self.client.post("/run-test", headers=self.headers, json={"scanId": sid, "modelMode": "ensemble"})
            self.assertEqual(rt.status_code, 200)

        res = self.client.get("/api/patients/9010/scans", headers=self.headers)
        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertEqual(body["totalScans"], 2)
        self.assertEqual([s["id"] for s in body["scans"]], ids)
        self.assertEqual(body["scans"][0]["patientScanCount"], 2)

        for sid in ids:
            self.assertEqual(self.client.delete(f"/api/scans/{sid}", headers=self.headers).status_code, 200)

    def test_batch_upload_multifile_and_zip(self):
        # 1. Multi-file upload: 1 valid image + 1 unsupported extension
        mf = self.client.post(
            "/api/submit-batch",
            headers=self.headers,
            data={
                "campLabel": "Shift A",
                "patientIdStart": "9500",
                "examDate": "2026-12-29",
                "scanFiles": [
                    (io.BytesIO(b"\xff\xd8\xff\xe0"), "worker1.jpg"),
                    (io.BytesIO(b"hello"), "notes.txt"),
                ],
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(mf.status_code, 200)
        mf_json = mf.get_json()
        self.assertEqual(mf_json["queuedCount"], 1)
        self.assertEqual(mf_json["rejectedCount"], 1)
        self.assertEqual(mf_json["queued"][0]["patientId"], 9500)

        # 2. ZIP upload with valid jpg + __MACOSX noise + zip-slip attempt
        zbuf = io.BytesIO()
        with zipfile.ZipFile(zbuf, "w") as zf:
            zf.writestr("camp/worker2.jpg", b"\xff\xd8\xff\xe0")
            zf.writestr("__MACOSX/._worker2.jpg", b"junk")
            zf.writestr("../../evil.exe", b"nope")
        zbuf.seek(0)
        zr = self.client.post(
            "/api/submit-batch",
            headers=self.headers,
            data={"campLabel": "Shift B", "zipFile": (zbuf, "camp.zip")},
            content_type="multipart/form-data",
        )
        self.assertEqual(zr.status_code, 200)
        zr_json = zr.get_json()
        self.assertEqual(zr_json["queuedCount"], 1)
        self.assertEqual(zr_json["rejectedCount"], 1)
        self.assertEqual(zr_json["rejected"][0]["filename"], "evil.exe")

        for item in mf_json["queued"] + zr_json["queued"]:
            self.assertEqual(self.client.delete(f"/api/scans/{item['scanId']}", headers=self.headers).status_code, 200)

    def test_rbac_admin_password_and_rate_limit(self):
        # Create an admin and a lab_tech user
        with backend.app.app_context():
            for uname, role in [("admin_u", "admin"), ("lab_u", "lab_tech")]:
                if not backend.User.query.filter_by(username=uname).first():
                    backend.db.session.add(
                        backend.User(
                            username=uname,
                            password_hash=generate_password_hash("InitPass123!", method="pbkdf2:sha256"),
                            role=role,
                            is_active=True,
                        )
                    )
            backend.db.session.commit()

        admin_tok = self.client.post("/api/login", json={"username": "admin_u", "password": "InitPass123!"}).get_json()["token"]
        lab_tok = self.client.post("/api/login", json={"username": "lab_u", "password": "InitPass123!"}).get_json()["token"]
        admin_h = {"Authorization": f"Bearer {admin_tok}"}
        lab_h = {"Authorization": f"Bearer {lab_tok}"}

        # RBAC: doctor & lab_tech blocked from admin user endpoints
        self.assertEqual(self.client.get("/api/admin/users", headers=self.headers).status_code, 403)
        self.assertEqual(self.client.get("/api/admin/users", headers=lab_h).status_code, 403)

        # RBAC: lab_tech blocked from signing off or deleting scans
        sub = self.client.post(
            "/api/submit-scan",
            headers=lab_h,
            data={"patientId": "8888", "patientName": "RBAC Check", "scanFile": (io.BytesIO(b"\xff\xd8\xff"), "r.jpg")},
            content_type="multipart/form-data",
        )
        self.assertEqual(sub.status_code, 200)
        sid = sub.get_json()["scanId"]
        self.assertEqual(self.client.delete(f"/api/scans/{sid}", headers=lab_h).status_code, 403)
        self.assertEqual(self.client.patch(f"/api/scans/{sid}/review", headers=lab_h, json={"status": "confirmed"}).status_code, 403)
        self.assertEqual(self.client.delete(f"/api/scans/{sid}", headers=admin_h).status_code, 200)

        # Admin can list, create, disable a user (blocking login + existing token)
        users_res = self.client.get("/api/admin/users", headers=admin_h)
        self.assertEqual(users_res.status_code, 200)
        me_admin = next(u for u in users_res.get_json() if u["username"] == "admin_u")
        self.assertEqual(self.client.patch(f"/api/admin/users/{me_admin['id']}", headers=admin_h, json={"isActive": False}).status_code, 400)

        created = self.client.post(
            "/api/admin/users",
            headers=admin_h,
            json={"username": "temp_doc", "password": "TempPassword9!", "role": "doctor"},
        )
        self.assertEqual(created.status_code, 201)
        temp_id = created.get_json()["id"]
        temp_tok = self.client.post("/api/login", json={"username": "temp_doc", "password": "TempPassword9!"}).get_json()["token"]
        self.assertEqual(self.client.patch(f"/api/admin/users/{temp_id}", headers=admin_h, json={"isActive": False}).status_code, 200)
        self.assertEqual(self.client.post("/api/login", json={"username": "temp_doc", "password": "TempPassword9!"}).status_code, 403)
        self.assertEqual(self.client.get("/api/profile", headers={"Authorization": f"Bearer {temp_tok}"}).status_code, 403)

        # Password change flow
        bad_pw = self.client.post("/api/change-password", headers=lab_h, json={"currentPassword": "wrong", "newPassword": "NewPassword9!"})
        self.assertEqual(bad_pw.status_code, 400)
        ok_pw = self.client.post("/api/change-password", headers=lab_h, json={"currentPassword": "InitPass123!", "newPassword": "NewPassword9!"})
        self.assertEqual(ok_pw.status_code, 200)
        self.assertEqual(self.client.post("/api/login", json={"username": "lab_u", "password": "NewPassword9!"}).status_code, 200)

        # Server-side login rate limiting returns 429 once limit exceeded
        prev_limit = os.environ["LOGIN_RATE_LIMIT"]
        os.environ["LOGIN_RATE_LIMIT"] = "2 per minute"
        backend.limiter.reset()
        try:
            codes = [
                self.client.post("/api/login", json={"username": "nobody", "password": "bad"}).status_code
                for _ in range(4)
            ]
            self.assertIn(429, codes)
        finally:
            os.environ["LOGIN_RATE_LIMIT"] = prev_limit
            backend.limiter.reset()

    def test_async_job_enqueue_and_poll(self):
        self.assertEqual(self.client.get("/api/jobs/nonexistent", headers=self.headers).status_code, 404)
        sub = self.client.post(
            "/api/submit-scan",
            headers=self.headers,
            data={"patientId": "9101", "patientName": "Async Patient", "scanFile": (io.BytesIO(b"\xff\xd8\xff"), "async.jpg")},
            content_type="multipart/form-data",
        )
        self.assertEqual(sub.status_code, 200)
        sid = sub.get_json()["scanId"]

        enq = self.client.post(
            f"/api/scans/{sid}/enqueue",
            headers=self.headers,
            json={"modelMode": "ensemble"},
        )
        self.assertEqual(enq.status_code, 202)
        job_id = enq.get_json()["jobId"]

        final_state = None
        for _ in range(50):
            poll = self.client.get(f"/api/jobs/{job_id}", headers=self.headers).get_json()
            if poll["status"] in ("completed", "failed"):
                final_state = poll
                break
            time.sleep(0.05)

        self.assertIsNotNone(final_state)
        self.assertEqual(final_state["status"], "completed")
        self.assertEqual(final_state["result"]["primaryDiagnosis"], "Cardiomegaly")
        self.assertNotIn("annotatedImage", final_state["result"])
        jobs_list = self.client.get("/api/jobs", headers=self.headers).get_json()
        self.assertTrue(any(j["jobId"] == job_id for j in jobs_list))
        self.assertEqual(self.client.delete(f"/api/scans/{sid}", headers=self.headers).status_code, 200)

    def test_path_traversal_guard(self):
        self.assertIsNone(backend._resolve_upload_path("../../etc/passwd"))
        self.assertIsNone(backend._resolve_upload_path("C:/Windows/System32/cmd.exe"))

    def test_cleanup_old_test_artifacts(self):
        cleanup_dir = tempfile.mkdtemp(dir=TMP_DIR)
        old_file = os.path.join(cleanup_dir, "TEST_aaaa1111_report.pdf")
        new_file = os.path.join(cleanup_dir, "TEST_bbbb2222_report.pdf")
        scan_file = os.path.join(cleanup_dir, "scan_1_cccc3333_report.pdf")
        for path in (old_file, new_file, scan_file):
            with open(path, "wb") as f:
                f.write(b"x")
        stale_ts = time.time() - 48 * 3600
        os.utime(old_file, (stale_ts, stale_ts))
        os.utime(scan_file, (stale_ts, stale_ts))

        removed = backend._cleanup_old_test_artifacts(cleanup_dir, max_age_hours=24, max_sets=20)
        self.assertEqual(removed, 1)
        self.assertFalse(os.path.exists(old_file))
        self.assertTrue(os.path.exists(new_file))
        self.assertTrue(os.path.exists(scan_file))


if __name__ == "__main__":
    unittest.main()
