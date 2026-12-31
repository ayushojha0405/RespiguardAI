import importlib.util
import os
import sys
import unittest
from unittest import mock

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
HAS_ML_DEPS = all(importlib.util.find_spec(m) is not None for m in ("torch", "cv2", "torchxrayvision"))


@unittest.skipUnless(HAS_ML_DEPS, "ML dependencies (torch/cv2/torchxrayvision) not installed")
class VitBackboneHookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["RESPIGUARD_SKIP_WARMUP"] = "true"
        sys.path.insert(0, BACKEND_DIR)
        spec = importlib.util.spec_from_file_location("rg_vit_test", os.path.join(BACKEND_DIR, "test.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        cls.rg = mod

    def test_reshape_vit_tokens_handles_cls_no_cls_nhwc_and_nchw(self):
        import torch

        t_cls = torch.zeros(1, 197, 64)
        self.assertEqual(tuple(self.rg._reshape_vit_tokens_to_spatial(t_cls).shape), (1, 64, 14, 14))

        t_plain = torch.zeros(1, 196, 64)
        self.assertEqual(tuple(self.rg._reshape_vit_tokens_to_spatial(t_plain).shape), (1, 64, 14, 14))

        t_nhwc = torch.zeros(1, 7, 7, 128)
        self.assertEqual(tuple(self.rg._reshape_vit_tokens_to_spatial(t_nhwc).shape), (1, 128, 7, 7))

        t_nchw = torch.zeros(1, 128, 7, 7)
        self.assertEqual(tuple(self.rg._reshape_vit_tokens_to_spatial(t_nchw).shape), (1, 128, 7, 7))

        with self.assertRaises(ValueError):
            self.rg._reshape_vit_tokens_to_spatial(torch.zeros(1, 13, 64))

    def test_model_status_reports_vit_not_configured(self):
        status = self.rg.get_model_status()
        self.assertEqual(status["vitBackbone"], "not_configured")
        self.assertIsNone(status["vitModelName"])
        vit_entry = next(m for m in status["availableModes"] if m["id"] == "vit")
        self.assertFalse(vit_entry["available"])

    def test_resolve_active_models_vit_fallback_and_activation(self):
        with mock.patch.dict(self.rg.MODELS, {"resnet50": object(), "densenet121": object()}, clear=True):
            mode, keys, _ = self.rg._resolve_active_models("vit")
            self.assertEqual((mode, keys), ("ensemble", ["resnet50", "densenet121"]))

        with mock.patch.dict(
            self.rg.MODELS,
            {"resnet50": object(), "densenet121": object(), "vit": object()},
            clear=True,
        ):
            mode, keys, _ = self.rg._resolve_active_models("vit")
            self.assertEqual((mode, keys), ("vit", ["vit"]))
            status = self.rg.get_model_status()
            self.assertEqual(status["defaultMode"], "ensemble")
            self.assertEqual(status["vitBackbone"], "active")


if __name__ == "__main__":
    unittest.main()
