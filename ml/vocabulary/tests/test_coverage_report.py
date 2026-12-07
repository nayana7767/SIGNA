import csv
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from vocabulary.coverage_report import build_coverage, generate
from vocabulary.vocabulary_manager import import_words


class CoverageReportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        target = self.root / "target.csv"
        target.write_text("word\nWATER\nFOOD\n", encoding="utf-8")
        self.config = self.root / "vocabulary.json"
        import_words(target, self.config)
        self.video = self.root / "valid.mp4"
        self.video.write_bytes(b"video-fixture")
        self.image = self.root / "still.jpg"
        self.image.write_bytes(b"image-fixture")

    def tearDown(self):
        self.tmp.cleanup()

    def sample(self, **changes):
        row = {"sample_id": "s1", "label": "WATER", "signer_id": "signer01", "source": "INCLUDE", "file_path": str(self.video), "modality": "word_video", "annotation_status": "APPROVED", "consent_status": "CONFIRMED", "temporal_status": "VERIFIED"}
        return {**row, **changes}

    def coverage(self, rows):
        return build_coverage({"project": "SIGNA", "words": import_words(self.root / "target.csv", self.config)["words"]}, rows, self.root)

    def test_valid_word_video_is_training_candidate(self):
        report, summary, issues = self.coverage([self.sample()])
        water = report[0]
        self.assertEqual(water["total_valid_sequence_samples"], 1)
        self.assertEqual(water["unique_signers"], 1)
        self.assertEqual(water["coverage_status"], "READY_FOR_HUMAN_REVIEW")
        self.assertEqual(summary["ready_for_training"], 0)
        self.assertEqual(issues, [])

    def test_still_image_never_counts_as_sequence(self):
        report, _, _ = self.coverage([self.sample(modality="image", file_path=str(self.image))])
        self.assertEqual(report[0]["image_samples"], 1)
        self.assertEqual(report[0]["total_valid_sequence_samples"], 0)

    def test_readable_image_inside_source_archive_is_counted_but_not_sequence(self):
        archive = self.root / "images.zip"
        with zipfile.ZipFile(archive, "w") as stream:
            stream.writestr("folder/water.jpg", b"image bytes")
        sample = self.sample(file_path="images.zip!/folder/water.jpg", source="ISL_CSLTR", modality="image", signer_id="", temporal_status="NOT_APPLICABLE")
        report, _, issues = self.coverage([sample])
        self.assertEqual(report[0]["image_samples"], 1)
        self.assertEqual(report[0]["invalid_or_missing_files"], 0)
        self.assertEqual(report[0]["total_valid_sequence_samples"], 0)
        self.assertTrue(any("Still image excluded" in issue["reason"] for issue in issues))

    def test_sentence_video_never_counts_without_word_boundaries(self):
        report, _, _ = self.coverage([self.sample(modality="sentence_video")])
        self.assertEqual(report[0]["sentence_level_videos"], 1)
        self.assertEqual(report[0]["total_valid_sequence_samples"], 0)

    def test_unapproved_annotation_and_consent_are_pending(self):
        report, _, issues = self.coverage([self.sample(annotation_status="PENDING", consent_status="UNKNOWN")])
        self.assertEqual(report[0]["total_valid_sequence_samples"], 0)
        self.assertIn("Annotation not approved", issues[0]["reason"])
        self.assertIn("Consent not confirmed", issues[0]["reason"])

    def test_unverified_timing_is_not_accepted(self):
        report, _, _ = self.coverage([self.sample(temporal_status="PENDING")])
        self.assertEqual(report[0]["total_valid_sequence_samples"], 0)

    def test_missing_signer_is_not_accepted(self):
        report, _, issues = self.coverage([self.sample(signer_id="")])
        self.assertEqual(report[0]["total_valid_sequence_samples"], 0)
        self.assertIn("Missing signer ID", issues[0]["reason"])

    def test_missing_file_is_audited_without_crashing(self):
        report, summary, issues = self.coverage([self.sample(file_path="absent.mp4")])
        self.assertEqual(report[0]["invalid_or_missing_files"], 1)
        self.assertEqual(summary["valid_sequence_samples"], 0)
        self.assertIn("Missing or unreadable file", issues[0]["reason"])

    def test_unknown_label_is_audited(self):
        report, _, issues = self.coverage([self.sample(label="NOT_REGISTERED")])
        self.assertEqual(sum(x["dataset_samples"] for x in report), 0)
        self.assertIn("Unknown dataset label", issues[0]["reason"])

    def test_unsupported_source_is_not_accepted(self):
        report, _, issues = self.coverage([self.sample(source="EMERGENCY_ISL")])
        self.assertEqual(report[0]["total_valid_sequence_samples"], 0)
        self.assertIn("Unsupported source", issues[0]["reason"])

    def test_invalid_annotation_status_is_audited(self):
        report, _, issues = self.coverage([self.sample(annotation_status="MAYBE")])
        self.assertEqual(report[0]["total_valid_sequence_samples"], 0)
        self.assertIn("Invalid or missing annotation status", issues[0]["reason"])

    def test_empty_manifest_coverage(self):
        report, summary, issues = self.coverage([])
        self.assertEqual(len(report), 2)
        self.assertEqual(summary["valid_sequence_samples"], 0)
        self.assertEqual(issues, [])

    def test_csv_and_json_outputs_are_generated(self):
        samples = self.root / "samples.csv"
        with samples.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=["sample_id", "label", "signer_id", "source", "file_path", "modality", "annotation_status", "consent_status", "temporal_status"])
            writer.writeheader(); writer.writerow(self.sample())
        out = self.root / "reports"
        generate(self.config, samples, self.root, out)
        with (out / "vocabulary_coverage.csv").open(encoding="utf-8") as stream:
            self.assertEqual(len(list(csv.DictReader(stream))), 2)
        self.assertEqual(json.loads((out / "vocabulary_summary.json").read_text(encoding="utf-8"))["valid_sequence_samples"], 1)

    def test_malformed_manifest_header_becomes_audit_issue(self):
        samples = self.root / "bad.csv"; samples.write_text("wrong\nvalue\n", encoding="utf-8")
        from vocabulary.coverage_report import _read_samples
        rows, issues = _read_samples(samples)
        self.assertEqual(rows, [])
        self.assertIn("Invalid sample manifest headers", issues[0]["reason"])

    def test_duplicate_sample_id_is_audited(self):
        samples = self.root / "duplicate.csv"
        fields = ["sample_id", "label", "signer_id", "source", "file_path", "modality", "annotation_status", "consent_status", "temporal_status"]
        with samples.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields); writer.writeheader()
            writer.writerow(self.sample()); writer.writerow(self.sample(label="FOOD"))
        from vocabulary.coverage_report import _read_samples
        _, issues = _read_samples(samples)
        self.assertIn("Duplicate sample_id", issues[0]["reason"])


if __name__ == "__main__":
    unittest.main()
