"""Create the initial vocabulary registry from verified project artifacts."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
APP = HERE.parents[1]
TARGET_SOURCE = APP / "Application" / "phase3_candidates" / "20261116" / "coverage_100_report.csv"
PRODUCTION_MODEL = APP / "ml" / "training" / "phase2_daily_life" / "artifacts" / "expanded_pilot_model.npz"
CANDIDATE_MODEL = APP / "Application" / "phase3_candidates" / "20261116" / "training_runs" / "emergency_53label_raw_candidate_20261116" / "candidate_model.npz"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> None:
    if not TARGET_SOURCE.is_file():
        raise FileNotFoundError(f"Verified 100-label source report not found: {TARGET_SOURCE}")
    with TARGET_SOURCE.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames or "Label" not in reader.fieldnames:
            raise ValueError("Coverage source must contain its original 'Label' column")
        words = [row["Label"].strip().upper() for row in reader]
    if len(words) != 100 or len(set(words)) != 100:
        raise ValueError(f"Expected the verified 100 unique labels, found {len(words)} rows / {len(set(words))} unique")
    target_csv = HERE / "manifests" / "target_words.csv"
    target_csv.parent.mkdir(parents=True, exist_ok=True)
    with target_csv.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["word", "category"])
        writer.writeheader()
        writer.writerows({"word": word, "category": "Uncategorized"} for word in words)

    def mapping(model_path: Path) -> dict[str, int]:
        if not model_path.is_file():
            raise FileNotFoundError(f"Model mapping source missing: {model_path}")
        with np.load(model_path, allow_pickle=False) as archive:
            if "labels" not in archive.files:
                raise ValueError(f"Model has no labels array: {model_path}")
            labels = [str(x) for x in archive["labels"].tolist()]
        if len(set(labels)) != len(labels):
            raise ValueError(f"Duplicate model labels in {model_path}")
        return {word: index for index, word in enumerate(labels)}

    production = mapping(PRODUCTION_MODEL)
    candidate = mapping(CANDIDATE_MODEL)
    config_dir = HERE / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    snapshot = {
        "original_19": {"path": str(PRODUCTION_MODEL.relative_to(APP)), "sha256": sha256(PRODUCTION_MODEL), "class_count": len(production), "indices": production},
        "candidate_53": {"path": str(CANDIDATE_MODEL.relative_to(APP)), "sha256": sha256(CANDIDATE_MODEL), "class_count": len(candidate), "indices": candidate},
    }
    (config_dir / "model_mapping_snapshot.json").write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
    (HERE / "config" / "source_provenance.json").write_text(json.dumps({"target_list_source": str(TARGET_SOURCE.relative_to(APP)), "target_row_count": len(words), "target_words_sha256": hashlib.sha256("\n".join(words).encode()).hexdigest(), "categories": "Uncategorized until reviewed; no semantic categories were present in source report"}, indent=2) + "\n", encoding="utf-8")

    config_path = config_dir / "vocabulary.json"
    if not config_path.exists():
        entries = []
        for idx, word in enumerate(words, 1):
            entries.append({
                "label_id": f"SIGNA_{idx:03d}", "word": word, "category": "Uncategorized",
                "existing_19_index": production.get(word), "candidate_53_index": candidate.get(word),
                "dataset_samples": 0, "recorded_samples": 0, "unique_signers": 0,
                "registration_status": "REGISTERED", "validation_status": "NOT_VALIDATED",
                "status": "REGISTERED", "active": True,
            })
        config_path.write_text(json.dumps({
            "project": "SIGNA", "vocabulary_version": "1.0.0", "expected_vocabulary_size": 100,
            "source": str(TARGET_SOURCE.relative_to(APP)), "words": entries,
            "model_mappings": snapshot,
            "registration_note": "Registry metadata only; this does not add classes to or change either model.",
        }, indent=2) + "\n", encoding="utf-8")
    samples = HERE / "manifests" / "samples.csv"
    existing_sample_rows = 0
    if samples.exists() and samples.stat().st_size:
        with samples.open(encoding="utf-8-sig", newline="") as stream:
            existing_sample_rows = max(0, sum(1 for _ in csv.reader(stream)) - 1)
    if not samples.exists() or samples.stat().st_size == 0 or existing_sample_rows == 0:
        samples.parent.mkdir(parents=True, exist_ok=True)
        sample_rows: list[dict[str, str]] = []
        sources = [
            ("ISL500", APP / "ml" / "training" / "phase2_daily_life" / "data" / "manifest.json", "ml/training/phase2_daily_life/data", "clips", "ISL500"),
            ("AMRITA_SLR", APP / "Application" / "phase3_candidates" / "20261116" / "training_runs" / "amrita_52label_candidate_20261116" / "data" / "manifest.json", "Application/phase3_candidates/20261116/training_runs/amrita_52label_candidate_20261116/data", "clips", "AMRITA_SLR"),
            ("EMERGENCY_ISL", APP / "Application" / "phase3_candidates" / "20261116" / "training_runs" / "emergency_53label_raw_candidate_20261116" / "data" / "manifest.json", "Application/phase3_candidates/20261116/training_runs/emergency_53label_raw_candidate_20261116/data", "clips", "EMERGENCY_ISL"),
        ]
        for prefix, manifest_path, relative_base, collection, source_value in sources:
            if not manifest_path.is_file():
                continue
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            for index, clip in enumerate(manifest.get(collection, []), 1):
                relative_file = (Path(relative_base) / clip["path"]).as_posix()
                if not (APP / Path(relative_file)).is_file():
                    continue
                sample_rows.append({"sample_id": f"{prefix}_{index:04d}", "label": str(clip.get("gloss", "")).upper(), "signer_id": str(clip.get("signer", "")), "source": source_value, "file_path": relative_file, "modality": "word_video", "annotation_status": "PENDING", "consent_status": "UNKNOWN", "temporal_status": "PENDING"})
        dictionary_manifest = APP / "Application" / "phase3_candidates" / "20261116" / "source_data" / "candidate_dictionary_word_clips" / "download_manifest.csv"
        if dictionary_manifest.is_file():
            with dictionary_manifest.open(encoding="utf-8-sig", newline="") as stream:
                for index, clip in enumerate(csv.DictReader(stream), 1):
                    relative_file = (Path("Application/phase3_candidates/20261116/source_data/candidate_dictionary_word_clips") / clip["file"]).as_posix()
                    if (APP / Path(relative_file)).is_file():
                        sample_rows.append({"sample_id": f"ISLRTC_DICT_{index:03d}", "label": clip["label"].upper(), "signer_id": "", "source": "ISLRTC_DICTIONARY", "file_path": relative_file, "modality": "word_video", "annotation_status": "PENDING", "consent_status": "UNKNOWN", "temporal_status": "PENDING"})
        csltr_root = APP / "Application" / "phase3_candidates" / "20261116" / "source_data" / "isl_csltr_v1"
        coverage_csv = csltr_root / "word_image_coverage_100.csv"
        archive_relative = "Application/phase3_candidates/20261116/source_data/isl_csltr_v1/ISL_CSLRT_Corpus.zip"
        if coverage_csv.is_file():
            with coverage_csv.open(encoding="utf-8-sig", newline="") as stream:
                for entry in csv.DictReader(stream):
                    for index, member in enumerate(filter(None, entry.get("archive_paths", "").split(" | ")), 1):
                        sample_rows.append({"sample_id": f"CSLTR_{entry['target_label']}_{index:03d}", "label": entry["target_label"].upper(), "signer_id": "", "source": "ISL_CSLTR", "file_path": f"{archive_relative}!/{member}", "modality": "image", "annotation_status": "PENDING", "consent_status": "UNKNOWN", "temporal_status": "NOT_APPLICABLE"})
        with samples.open("w", encoding="utf-8", newline="") as stream:
            fields = ["sample_id", "label", "signer_id", "source", "file_path", "modality", "annotation_status", "consent_status", "temporal_status"]
            writer = csv.DictWriter(stream, fieldnames=fields); writer.writeheader(); writer.writerows(sample_rows)
    else:
        # Safely append newly inventoried archive images without changing any existing row.
        with samples.open(encoding="utf-8-sig", newline="") as stream:
            existing = list(csv.DictReader(stream))
        existing_ids = {row.get("sample_id", "") for row in existing}
        csltr_root = APP / "Application" / "phase3_candidates" / "20261116" / "source_data" / "isl_csltr_v1"
        coverage_csv = csltr_root / "word_image_coverage_100.csv"
        archive_relative = "Application/phase3_candidates/20261116/source_data/isl_csltr_v1/ISL_CSLRT_Corpus.zip"
        additions = []
        if coverage_csv.is_file():
            with coverage_csv.open(encoding="utf-8-sig", newline="") as stream:
                for entry in csv.DictReader(stream):
                    for index, member in enumerate(filter(None, entry.get("archive_paths", "").split(" | ")), 1):
                        sample_id = f"CSLTR_{entry['target_label']}_{index:03d}"
                        if sample_id not in existing_ids:
                            additions.append({"sample_id": sample_id, "label": entry["target_label"].upper(), "signer_id": "", "source": "ISL_CSLTR", "file_path": f"{archive_relative}!/{member}", "modality": "image", "annotation_status": "PENDING", "consent_status": "UNKNOWN", "temporal_status": "NOT_APPLICABLE"})
        if additions:
            with samples.open("a", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=["sample_id", "label", "signer_id", "source", "file_path", "modality", "annotation_status", "consent_status", "temporal_status"])
                writer.writerows(additions)
    with samples.open(encoding="utf-8-sig", newline="") as stream:
        sample_count = max(0, sum(1 for _ in csv.reader(stream)) - 1)
    print(json.dumps({"target_words": len(words), "production_classes": len(production), "candidate_classes": len(candidate), "production_sha256": snapshot["original_19"]["sha256"], "candidate_sha256": snapshot["candidate_53"]["sha256"], "target_csv": str(target_csv), "vocabulary_json": str(config_path), "sample_inventory_rows": sample_count}, indent=2))


if __name__ == "__main__":
    main()
