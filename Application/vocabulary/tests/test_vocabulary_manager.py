import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from vocabulary.vocabulary_manager import (
    CONFIG, ROOT, VocabularyError, add_word, deactivate_word, import_words, load_vocabulary,
    save_vocabulary, search_words, update_category,
)


class VocabularyManagerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.config = self.root / "vocabulary.json"
        self.csv_path = self.root / "target.csv"

    def tearDown(self):
        self.tmp.cleanup()

    def source_csv(self, rows=("WATER", "FOOD")):
        with self.csv_path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream); writer.writerow(["Label"])
            writer.writerows([[row] for row in rows])

    def seed(self):
        self.source_csv()
        return import_words(self.csv_path, self.config)

    def test_imports_source_words_and_ids(self):
        value = self.seed()
        self.assertEqual([r["word"] for r in value["words"]], ["WATER", "FOOD"])
        self.assertEqual([r["label_id"] for r in value["words"]], ["SIGNA_001", "SIGNA_002"])

    def test_add_assigns_next_permanent_id(self):
        self.seed(); result = add_word("medicine", "Daily Needs", self.config)
        self.assertEqual(result["words"][-1]["label_id"], "SIGNA_003")
        self.assertEqual(result["words"][-1]["word"], "MEDICINE")

    def test_duplicate_word_is_rejected(self):
        self.seed()
        with self.assertRaisesRegex(VocabularyError, "already registered"):
            add_word("water", config_path=self.config)

    def test_duplicate_csv_word_is_rejected(self):
        self.source_csv(("WATER", "water"))
        with self.assertRaisesRegex(VocabularyError, "Duplicate word"):
            import_words(self.csv_path, self.config)

    def test_unique_ids_enforced(self):
        value = self.seed(); value["words"][1]["label_id"] = value["words"][0]["label_id"]
        with self.assertRaisesRegex(VocabularyError, "Duplicate label ID"):
            save_vocabulary(value, self.config)

    def test_model_indices_preserved_by_import(self):
        self.source_csv(("WATER", "GO"))
        value = {"project": "SIGNA", "vocabulary_version": "1", "expected_vocabulary_size": 2,
                 "model_mappings": {"original_19": {"GO": 4}, "candidate_53": {"GO": 15}},
                 "words": [{"label_id": "SIGNA_001", "word": "WATER", "category": "x", "existing_19_index": None, "candidate_53_index": None},
                           {"label_id": "SIGNA_002", "word": "GO", "category": "x", "existing_19_index": 4, "candidate_53_index": 15}]}
        save_vocabulary(value, self.config)
        before = load_vocabulary(self.config)["model_mappings"]
        after = import_words(self.csv_path, self.config)["model_mappings"]
        self.assertEqual(after, before)
        self.assertEqual(next(x for x in load_vocabulary(self.config)["words"] if x["word"] == "GO")["existing_19_index"], 4)

    def test_real_project_model_mappings_and_hashes_match_snapshot(self):
        app_root = ROOT.parent
        snapshot_path = ROOT / "config" / "model_mapping_snapshot.json"
        if not CONFIG.is_file() or not snapshot_path.is_file():
            self.skipTest("Project vocabulary bootstrap has not been run")
        snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
        vocabulary = load_vocabulary(CONFIG)
        for model_key, entry_key in (("original_19", "existing_19_index"), ("candidate_53", "candidate_53_index")):
            actual = {row["word"]: row[entry_key] for row in vocabulary["words"] if row.get(entry_key) is not None}
            self.assertEqual(actual, snapshot[model_key]["indices"])
            model_path = app_root / snapshot[model_key]["path"]
            digest = hashlib.sha256(model_path.read_bytes()).hexdigest()
            self.assertEqual(digest, snapshot[model_key]["sha256"])

    def test_missing_vocabulary_file_is_reported(self):
        with self.assertRaises(FileNotFoundError):
            load_vocabulary(self.config)

    def test_invalid_json_is_reported(self):
        self.config.write_text("{bad", encoding="utf-8")
        with self.assertRaisesRegex(VocabularyError, "Invalid vocabulary JSON"):
            load_vocabulary(self.config)

    def test_invalid_csv_header_is_reported(self):
        self.csv_path.write_text("label_name\nWATER\n", encoding="utf-8")
        with self.assertRaisesRegex(VocabularyError, "header must contain"):
            import_words(self.csv_path, self.config)

    def test_missing_csv_is_reported(self):
        with self.assertRaises(FileNotFoundError):
            import_words(self.csv_path, self.config)

    def test_deactivate_retains_historical_entry(self):
        self.seed(); value = deactivate_word("WATER", self.config)
        self.assertEqual(len(value["words"]), 2)
        self.assertFalse(value["words"][0]["active"])
        self.assertEqual(value["expected_vocabulary_size"], 1)

    def test_import_does_not_reactivate_deactivated_historical_word(self):
        self.seed(); deactivate_word("WATER", self.config)
        value = import_words(self.csv_path, self.config)
        water = next(row for row in value["words"] if row["word"] == "WATER")
        self.assertFalse(water["active"])
        self.assertEqual(value["expected_vocabulary_size"], 1)

    def test_category_update_and_search(self):
        self.seed(); update_category("WATER", "Daily Needs", self.config)
        self.assertEqual(search_words("daily", self.config)[0]["word"], "WATER")


if __name__ == "__main__":
    unittest.main()
