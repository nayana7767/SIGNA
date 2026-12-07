"""Safe registry operations for the SIGNA target vocabulary.

This module is deliberately independent of model inference and training.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "config" / "vocabulary.json"
TARGET_CSV = ROOT / "manifests" / "target_words.csv"
REQUIRED_CSV_FIELDS = {"word"}


class VocabularyError(ValueError):
    """Raised when vocabulary input violates registry rules."""


def atomic_write(path: Path, data: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def save_vocabulary(vocabulary: dict[str, Any], path: Path = CONFIG) -> None:
    validate_vocabulary(vocabulary)
    atomic_write(path, json.dumps(vocabulary, indent=2, ensure_ascii=False) + "\n")


def load_vocabulary(path: Path = CONFIG) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Vocabulary file not found: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise VocabularyError(f"Invalid vocabulary JSON in {path}: {exc}") from exc
    validate_vocabulary(value)
    return value


def validate_vocabulary(value: dict[str, Any]) -> None:
    if not isinstance(value, dict) or not isinstance(value.get("words"), list):
        raise VocabularyError("Vocabulary must be a JSON object containing a words list")
    ids: set[str] = set()
    words: set[str] = set()
    for entry in value["words"]:
        if not isinstance(entry, dict) or not entry.get("label_id") or not entry.get("word"):
            raise VocabularyError("Each vocabulary entry requires label_id and word")
        word = str(entry["word"]).strip().upper()
        label_id = str(entry["label_id"]).strip()
        if word in words:
            raise VocabularyError(f"Duplicate word: {word}")
        if label_id in ids:
            raise VocabularyError(f"Duplicate label ID: {label_id}")
        words.add(word)
        ids.add(label_id)
    size = value.get("expected_vocabulary_size")
    active_count = sum(1 for entry in value["words"] if entry.get("active", True))
    if size is not None and size != active_count:
        raise VocabularyError(f"Expected {size} active words, found {active_count}")


def _read_word_rows(csv_path: Path) -> list[dict[str, str]]:
    if not csv_path.exists():
        raise FileNotFoundError(f"Vocabulary CSV not found: {csv_path}")
    try:
        with csv_path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if not reader.fieldnames:
                raise VocabularyError("Vocabulary CSV is empty or has no header")
            normalized = {field.strip().lower(): field for field in reader.fieldnames if field}
            word_field = normalized.get("word") or normalized.get("label")
            if word_field is None:
                raise VocabularyError("CSV header must contain 'word' or 'label'")
            category_field = normalized.get("category")
            rows = []
            for line, row in enumerate(reader, start=2):
                word = (row.get(word_field) or "").strip().upper()
                if not word:
                    raise VocabularyError(f"Missing word at CSV line {line}")
                rows.append({"word": word, "category": (row.get(category_field) or "Uncategorized").strip() if category_field else "Uncategorized"})
    except UnicodeDecodeError as exc:
        raise VocabularyError(f"CSV must be UTF-8: {csv_path}") from exc
    if not rows:
        raise VocabularyError("Vocabulary CSV contains no words")
    seen: set[str] = set()
    for row in rows:
        if row["word"] in seen:
            raise VocabularyError(f"Duplicate word in CSV: {row['word']}")
        seen.add(row["word"])
    return rows


def import_words(csv_path: Path = TARGET_CSV, config_path: Path = CONFIG) -> dict[str, Any]:
    """Import source order while retaining IDs, indices, and historical fields."""
    rows = _read_word_rows(csv_path)
    current = load_vocabulary(config_path) if config_path.exists() else {
        "project": "SIGNA", "vocabulary_version": "1.0.0", "words": [], "model_mappings": {"original_19": {}, "candidate_53": {}}
    }
    old = {entry["word"].upper(): entry for entry in current["words"]}
    imported = []
    next_id = max((int(entry["label_id"].rsplit("_", 1)[-1]) for entry in old.values() if entry["label_id"].startswith("SIGNA_") and entry["label_id"].rsplit("_", 1)[-1].isdigit()), default=0) + 1
    for row in rows:
        word = row["word"]
        if word in old:
            entry = dict(old[word])
            entry.setdefault("registration_status", "REGISTERED")
            entry.setdefault("validation_status", "NOT_VALIDATED")
            entry.setdefault("dataset_samples", 0)
            entry.setdefault("recorded_samples", 0)
            entry.setdefault("unique_signers", 0)
            if row["category"] != "Uncategorized":
                entry["category"] = row["category"]
        else:
            entry = {
                "label_id": f"SIGNA_{next_id:03d}", "word": word,
                "category": row["category"], "existing_19_index": None,
                "candidate_53_index": None, "dataset_samples": 0,
                "recorded_samples": 0, "unique_signers": 0,
                "registration_status": "REGISTERED", "validation_status": "NOT_VALIDATED",
                "status": "REGISTERED", "active": True,
            }
            next_id += 1
        imported.append(entry)
    # Preserve removed labels as inactive historical entries; never renumber.
    retained = {entry["word"].upper() for entry in imported}
    for word, entry in old.items():
        if word not in retained:
            archived = dict(entry)
            archived["active"] = False
            imported.append(archived)
    result = dict(current)
    result.update({"project": current.get("project", "SIGNA"), "vocabulary_version": current.get("vocabulary_version", "1.0.0"), "expected_vocabulary_size": sum(1 for entry in imported if entry.get("active", True)), "words": imported})
    save_vocabulary(result, config_path)
    return result


def add_word(word: str, category: str = "Uncategorized", config_path: Path = CONFIG) -> dict[str, Any]:
    value = load_vocabulary(config_path)
    normalized = word.strip().upper()
    if not normalized:
        raise VocabularyError("Word cannot be empty")
    if any(row["word"].upper() == normalized for row in value["words"]):
        raise VocabularyError(f"Word already registered: {normalized}")
    nums = [int(row["label_id"].rsplit("_", 1)[-1]) for row in value["words"] if row["label_id"].startswith("SIGNA_") and row["label_id"].rsplit("_", 1)[-1].isdigit()]
    next_id = max(nums, default=0) + 1
    value["words"].append({"label_id": f"SIGNA_{next_id:03d}", "word": normalized, "category": category.strip() or "Uncategorized", "existing_19_index": None, "candidate_53_index": None, "dataset_samples": 0, "recorded_samples": 0, "unique_signers": 0, "status": "REGISTERED", "active": True})
    value["expected_vocabulary_size"] = sum(1 for item in value["words"] if item.get("active", True))
    save_vocabulary(value, config_path)
    return value


def deactivate_word(word: str, config_path: Path = CONFIG) -> dict[str, Any]:
    value = load_vocabulary(config_path)
    for entry in value["words"]:
        if entry["word"].upper() == word.strip().upper():
            entry["active"] = False
            entry["status"] = "DEACTIVATED"
            entry["registration_status"] = "DEACTIVATED"
            value["expected_vocabulary_size"] = sum(1 for item in value["words"] if item.get("active", True))
            save_vocabulary(value, config_path)
            return value
    raise VocabularyError(f"Word is not registered: {word}")


def update_category(word: str, category: str, config_path: Path = CONFIG) -> dict[str, Any]:
    value = load_vocabulary(config_path)
    for entry in value["words"]:
        if entry["word"].upper() == word.strip().upper():
            entry["category"] = category.strip() or "Uncategorized"
            save_vocabulary(value, config_path)
            return value
    raise VocabularyError(f"Word is not registered: {word}")


def search_words(query: str, config_path: Path = CONFIG) -> list[dict[str, Any]]:
    q = query.strip().casefold()
    return [row for row in load_vocabulary(config_path)["words"] if q in row["word"].casefold() or q in row.get("category", "").casefold()]


def list_words(config_path: Path = CONFIG, include_inactive: bool = False) -> list[dict[str, Any]]:
    words = load_vocabulary(config_path)["words"]
    return words if include_inactive else [row for row in words if row.get("active", True)]


def vocabulary_summary(vocabulary: dict[str, Any]) -> dict[str, Any]:
    active = [row for row in vocabulary["words"] if row.get("active", True)]
    return {"project": vocabulary.get("project", "SIGNA"), "expected_vocabulary_size": vocabulary.get("expected_vocabulary_size", len(active)), "registered_active_words": len(active), "deactivated_historical_words": len(vocabulary["words"]) - len(active), "words_with_original_19_mapping": sum(row.get("existing_19_index") is not None for row in active), "words_with_candidate_53_mapping": sum(row.get("candidate_53_index") is not None for row in active), "categories": dict(sorted(__import__("collections").Counter(row.get("category", "Uncategorized") for row in active).items()))}


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    imp = sub.add_parser("import", help="Import the source target-word CSV")
    imp.add_argument("--csv", type=Path, default=TARGET_CSV)
    sub.add_parser("list", help="List active vocabulary words")
    add = sub.add_parser("add", help="Register a new word")
    add.add_argument("word"); add.add_argument("--category", default="Uncategorized")
    rm = sub.add_parser("deactivate", help="Deactivate without deleting metadata")
    rm.add_argument("word")
    cat = sub.add_parser("category", help="Update a word category")
    cat.add_argument("word"); cat.add_argument("category")
    search = sub.add_parser("search", help="Search word names or categories")
    search.add_argument("query")
    try:
        args = parser.parse_args(argv)
        if args.command == "import":
            value = import_words(args.csv); output: Any = vocabulary_summary(value)
        elif args.command == "list": output = list_words()
        elif args.command == "add": output = vocabulary_summary(add_word(args.word, args.category))
        elif args.command == "deactivate": output = vocabulary_summary(deactivate_word(args.word))
        elif args.command == "category": output = vocabulary_summary(update_category(args.word, args.category))
        else: output = search_words(args.query)
        print(json.dumps(output, indent=2, ensure_ascii=False))
        return 0
    except (VocabularyError, FileNotFoundError) as exc:
        parser.exit(2, f"error: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
