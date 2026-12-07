"""Integrity/regression checks for the evidence-backed Phase 3 candidate."""
from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
APP = HERE.parents[1]
OUT = APP / "models" / "candidate_expanded"
sys.path.insert(0, str(APP))
sys.path.insert(0, str(HERE))
from dual_isl_v1.pilot import FEATURES, PilotModel, describe


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ExpandedCandidateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads((OUT / "unified_dataset_manifest.json").read_text(encoding="utf-8"))

    def test_exact_100_registered_target_words(self):
        target = (APP / "vocabulary" / "manifests" / "target_words.csv").read_text(encoding="utf-8-sig").splitlines()
        self.assertEqual(len(self.manifest["target_labels"]), 100)
        self.assertEqual(len(set(self.manifest["target_labels"])), 100)
        self.assertEqual(len(target) - 1, 100)

    def test_signers_do_not_cross_splits(self):
        by_signer = {}
        for row in self.manifest["core_training_samples"]:
            if row.get("status") == "valid":
                by_signer.setdefault(row["signer_id"], set()).add(row["split"])
        self.assertTrue(by_signer)
        self.assertTrue(all(len(splits) == 1 for splits in by_signer.values()))

    def test_training_media_hashes_are_unique(self):
        valid = [r for r in self.manifest["core_training_samples"] if r.get("status") == "valid"]
        hashes = [r["source_video_sha256"] for r in valid]
        self.assertEqual(len(hashes), len(set(hashes)))

    def test_only_valid_manifest_rows_feed_candidate(self):
        trained = set(PilotModel(OUT / "model.npz").labels)
        valid_labels = {r["label"] for r in self.manifest["core_training_samples"] if r.get("status") == "valid"}
        self.assertEqual(trained, valid_labels)
        self.assertTrue(all(r.get("status") != "valid" for r in self.manifest["pending_samples"]))

    def test_candidate_is_separate_and_existing_models_unchanged(self):
        candidate = OUT / "model.npz"
        production = APP / "phase2_daily_life" / "artifacts" / "expanded_pilot_model.npz"
        old53 = APP / "phase3_candidates" / "20261116" / "training_runs" / "emergency_53label_raw_candidate_20261116" / "candidate_model.npz"
        self.assertTrue(candidate.is_file())
        self.assertEqual(digest(production), "e9218dec67a4338908ec0fa74e2a16c32cc0ac250c2ee31093fda0672411bc4f")
        self.assertEqual(digest(old53), "d102e4c5c29ba9815b707b6856baefaf8759c4b184f4a1291cc3fe47c54da433")
        selector = json.loads((APP / "models" / "model_selection.json").read_text(encoding="utf-8"))
        self.assertEqual(selector["production_default"], "production_19")
        self.assertEqual(selector["models"]["candidate_expanded_42"]["status"], "research_candidate_not_approved")

    def test_rejection_and_metrics_artifacts_exist(self):
        model = PilotModel(OUT / "model.npz")
        metrics = json.loads((OUT / "metrics.json").read_text(encoding="utf-8"))
        self.assertEqual(len(model.labels), metrics["candidate_trained_labels"])
        self.assertGreaterEqual(metrics["candidate_trained_labels"], 2)
        self.assertLessEqual(metrics["candidate_trained_labels"], 100)
        self.assertTrue((OUT / "confusion_matrix.csv").is_file())
        self.assertTrue((OUT / "per_class_metrics.csv").is_file())
        self.assertTrue((APP / "EXPANDED_MODEL_TRAINING_REPORT.md").is_file())

    def test_untracked_hands_are_rejected_by_feature_pipeline(self):
        times = np.linspace(0, 1, 16)
        hands = np.zeros((16, 128), np.float32)
        poses = np.tile(np.asarray([.5, .4, .2], np.float32), (16, 1))
        with self.assertRaisesRegex(ValueError, "Too few tracked hand frames"):
            describe(times, hands, poses, .75)


if __name__ == "__main__":
    unittest.main(verbosity=2)
