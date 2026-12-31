import importlib.util
import os
import sys
import types
import unittest

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
HAS_ML_DEPS = all(importlib.util.find_spec(m) is not None for m in ("torch", "cv2", "torchxrayvision"))


@unittest.skipUnless(HAS_ML_DEPS, "ML dependencies (torch/cv2/torchxrayvision) not installed")
class SupervisedDetectorHookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["RESPIGUARD_SKIP_WARMUP"] = "true"
        sys.path.insert(0, BACKEND_DIR)
        # Ensure we import the real test.py even if test_api.py stubbed sys.modules["test"]
        spec = importlib.util.spec_from_file_location("rg_real_test", os.path.join(BACKEND_DIR, "test.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        cls.rg = mod

    def test_format_detector_boxes_clamps_maps_and_sorts(self):
        names = {3: "Cardiomegaly", 8: "Nodule/Mass"}
        xyxy = [
            [-10, 50, 500, 1200],  # clamped to [0, 50, 500, 999]
            [100, 100, 300, 300],
            [120, 120, 260, 260],
            [400, 400, 400, 500],  # zero-width, ignored
        ]
        cls_ids = [3, 8, 8, 3]
        confs = [0.72, 0.41, 0.88, 0.99]

        grouped = self.rg._format_detector_boxes(xyxy, cls_ids, confs, names, orig_hw=(1000, 800))
        self.assertEqual(set(grouped.keys()), {"Cardiomegaly", "Nodule-Mass"})
        self.assertEqual(len(grouped["Cardiomegaly"]), 1)
        card = grouped["Cardiomegaly"][0]
        self.assertEqual((card["x1"], card["y1"], card["x2"], card["y2"]), (0, 50, 500, 999))
        self.assertEqual(card["source"], "supervised_detector")
        self.assertEqual(card["peakScore"], 0.72)

        nods = grouped["Nodule-Mass"]
        self.assertEqual([b["peakScore"] for b in nods], [0.88, 0.41])

    def test_run_supervised_detector_uses_mock_and_falls_back(self):
        class _FakeBoxes:
            def __init__(self):
                self.xyxy = [[50, 60, 250, 260]]
                self.cls = [3]
                self.conf = [0.81]

            def __len__(self):
                return 1

        fake_result = types.SimpleNamespace(boxes=_FakeBoxes(), names={3: "Cardiomegaly"})

        class _FakeDetector:
            def predict(self, source, conf, iou, verbose):
                return [fake_result]

        out = self.rg._run_supervised_detector("dummy.png", (500, 500), detector=_FakeDetector())
        self.assertIn("Cardiomegaly", out)
        self.assertEqual(out["Cardiomegaly"][0]["peakScore"], 0.81)

        class _BrokenDetector:
            def predict(self, **kwargs):
                raise RuntimeError("boom")

        self.assertEqual(self.rg._run_supervised_detector("dummy.png", (500, 500), detector=_BrokenDetector()), {})
        self.assertEqual(self.rg._run_supervised_detector("dummy.png", (500, 500), detector=None), {})

    def test_merge_detection_boxes_prefers_supervised_then_gradcam(self):
        grad = [{"x1": 1, "y1": 2, "x2": 3, "y2": 4, "areaPct": 1.0, "peakScore": 0.9}]
        sup = {"Cardiomegaly": [{"x1": 10, "y1": 20, "x2": 30, "y2": 40, "areaPct": 5.0, "peakScore": 0.85, "source": "supervised_detector"}]}

        boxes_c, src_c = self.rg._merge_detection_boxes(grad, sup, "Cardiomegaly")
        self.assertEqual(src_c, "supervised_detector")
        self.assertEqual(boxes_c, sup["Cardiomegaly"])

        boxes_p, src_p = self.rg._merge_detection_boxes(grad, sup, "Pneumothorax")
        self.assertEqual(src_p, "gradcam_pp")
        self.assertEqual(boxes_p, grad)

    def test_model_status_exposes_detector_not_configured(self):
        status = self.rg.get_model_status()
        self.assertIn("supervisedDetector", status)
        self.assertEqual(status["supervisedDetector"], "not_configured")
        self.assertIsNone(status["supervisedDetectorCheckpoint"])


if __name__ == "__main__":
    unittest.main()
