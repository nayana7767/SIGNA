"""Phase 4 consent, runtime-contract, and model-preservation tests."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
APP = HERE.parents[2]
sys.path.insert(0, str(APP))
sys.path.insert(0, str(HERE))
from build_manifest import CAMERA_TYPES, valid_training_record
from train_experiments import rejection_threshold
from dual_isl_v1.pilot import PilotModel, describe


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Phase4Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads((HERE / "dataset_manifest.json").read_text(encoding="utf-8"))
        cls.selector = json.loads((APP / "models" / "model_selection.json").read_text(encoding="utf-8"))
        cls.settings = json.loads((APP / "web_app" / "settings.json").read_text(encoding="utf-8"))

    def test_manifest_exposes_required_provenance_fields(self):
        required = {"sample_id", "label", "signer_id", "recording_session_id", "source", "file_path",
                    "camera_type", "modality", "consent_status", "annotation_status", "temporal_status"}
        for row in self.manifest["records"]:
            self.assertTrue(required <= set(row), row.get("sample_id"))
        self.assertEqual(len(self.manifest["target_vocabulary"]), 100)

    def test_no_unverified_consent_sample_is_training_eligible(self):
        self.assertEqual(self.manifest["eligible_training_records"], 0)
        self.assertFalse(any(r.get("training_status") == "eligible" for r in self.manifest["records"]))
        row = {"quality_status": "valid", "consent_status": "unknown", "annotation_status": "human_reviewed",
               "temporal_status": "isolated_word_sequence", "split": "train"}
        self.assertFalse(valid_training_record(row))
        row["consent_status"] = "verified"
        self.assertTrue(valid_training_record(row))

    def test_camera_sources_supported_in_manifest_contract(self):
        self.assertIn("laptop_webcam", CAMERA_TYPES)
        self.assertIn("esp32_camera", CAMERA_TYPES)
        self.assertIn("public_dataset", CAMERA_TYPES)

    def test_production_selection_and_label_mapping_remain_paired(self):
        self.assertEqual(self.selector["production_default"], "production_19")
        production = self.selector["models"]["production_19"]
        self.assertEqual(production["status"], "active")
        model_path = APP / production["path"]
        settings_path = APP / self.settings["model_path"]
        self.assertEqual(model_path, settings_path)
        model = PilotModel(model_path)
        self.assertEqual(list(model.labels), self.settings["model_labels"])

    def test_existing_42_candidate_loads_without_becoming_default(self):
        entry = self.selector["models"]["candidate_expanded_42"]
        self.assertEqual(entry["status"], "research_candidate_not_approved")
        model = PilotModel(APP / entry["path"])
        self.assertEqual(len(model.labels), 42)
        self.assertEqual(self.selector["production_default"], "production_19")

    def test_existing_webcam_and_wifi_sources_share_live_recognizer(self):
        source = (APP / "web_app" / "run_webapp.py").read_text(encoding="utf-8")
        self.assertIn('camera_source == "webcam"', source)
        self.assertIn("LaptopWebcam", source)
        self.assertIn("MJPEGCamera(CameraConfig(stream_url", source)
        self.assertIn('"camera_sources": ["webcam", "mjpeg"]', source)

    def test_actual_feature_contract_and_prediction_output(self):
        valid = next(r for r in self.manifest["records"] if r.get("role") == "target_sample"
                     and r.get("quality_status") == "valid" and r.get("phase3_feature_cache"))
        cache = APP / valid["phase3_feature_cache"]
        with np.load(cache, allow_pickle=False) as z:
            features = describe(z["times"], z["hands"], z["poses"], float(z["aspect"]))
        self.assertEqual(features.shape, (2376,))
        model = PilotModel(APP / self.selector["models"]["production_19"]["path"])
        self.assertIn(model.labels[int(model.scores(np.stack([features, features])).mean(axis=0).argmax())], model.labels)

    def test_invalid_landmarks_are_rejected(self):
        times = np.linspace(0, 1, 16)
        hands = np.zeros((16, 128), np.float32)
        poses = np.tile(np.asarray([.5, .4, .2], np.float32), (16, 1))
        with self.assertRaisesRegex(ValueError, "Too few tracked hand frames"):
            describe(times, hands, poses, .75)

    def test_validation_only_margin_calibration_reports_separate_errors(self):
        class Dummy:
            def scores(self, features):
                return np.asarray(features, dtype=float)
        known = [{"features": np.asarray([[2., 1.]])}]
        oov = [{"features": np.asarray([[.5, .4]])}]
        result = rejection_threshold(Dummy(), known, oov)
        self.assertGreater(result["threshold"], .5)
        self.assertEqual(result["validation_known_false_rejection_rate"], 0.)
        self.assertEqual(result["validation_oov_false_acceptance_rate"], 0.)

    def test_phase4_did_not_modify_production_or_phase3_candidate(self):
        production = APP / "phase2_daily_life" / "artifacts" / "expanded_pilot_model.npz"
        phase3 = APP / "models" / "candidate_expanded" / "model.npz"
        self.assertEqual(sha(production), "e9218dec67a4338908ec0fa74e2a16c32cc0ac250c2ee31093fda0672411bc4f")
        self.assertEqual(sha(phase3), "71eefd25f955563aa5fdcdf7fc802844e5cd31606f8e12e59a6a4c34758473b1")


if __name__ == "__main__":
    unittest.main(verbosity=2)
