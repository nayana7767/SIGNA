"""Create the Phase 4 evidence manifest and enforce consent/annotation gates."""
from __future__ import annotations

import csv
import hashlib
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parents[2]
PHASE3 = APP / "models" / "candidate_expanded" / "unified_dataset_manifest.json"
TARGETS = APP / "vocabulary" / "manifests" / "target_words.csv"
RECORDINGS = HERE / "recordings.csv"
OUT = HERE / "dataset_manifest.json"
CAMERA_TYPES = {"laptop_webcam", "esp32_camera", "public_dataset"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def valid_training_record(row: dict) -> bool:
    return (row.get("quality_status") == "valid"
            and row.get("consent_status") == "verified"
            and row.get("annotation_status") == "human_reviewed"
            and row.get("temporal_status") == "isolated_word_sequence"
            and row.get("split") in {"train", "validation", "test"})


def read_recordings(target_words: set[str]) -> list[dict]:
    if not RECORDINGS.exists():
        return []
    records = []
    signer_splits: dict[str, str] = {}
    seen_ids: set[str] = set()
    with RECORDINGS.open(encoding="utf-8-sig", newline="") as f:
        for raw in csv.DictReader(f):
            row = {k: (v or "").strip() for k, v in raw.items()}
            required = ("sample_id", "label", "signer_id", "recording_session_id", "source", "file_path",
                        "camera_type", "modality", "consent_status", "consent_evidence_path",
                        "annotation_status", "temporal_status", "split")
            missing = [k for k in required if not row.get(k)]
            if missing:
                raise ValueError(f"Recording row missing required fields {missing}: {row.get('sample_id')}")
            label = row["label"].upper()
            if label not in target_words:
                raise ValueError(f"Unregistered target label {label}: {row['sample_id']}")
            if row["sample_id"] in seen_ids:
                raise ValueError(f"Duplicate sample_id: {row['sample_id']}")
            seen_ids.add(row["sample_id"])
            if row["split"] not in {"train", "validation", "test"}:
                raise ValueError(f"Invalid split for {row['sample_id']}")
            prior = signer_splits.setdefault(row["signer_id"], row["split"])
            if prior != row["split"]:
                raise ValueError(f"Signer leakage: {row['signer_id']} occurs in {prior} and {row['split']}")
            camera = row["camera_type"].lower()
            if camera not in CAMERA_TYPES:
                raise ValueError(f"Unsupported camera_type for {row['sample_id']}: {camera}")
            if row["modality"].lower() != "isolated_word_video":
                raise ValueError(f"Only isolated_word_video is supported for sequence training: {row['sample_id']}")
            path = Path(row["file_path"])
            if not path.is_absolute():
                path = APP / path
            if not path.is_file():
                raise FileNotFoundError(f"Recording video missing: {path}")
            evidence = Path(row["consent_evidence_path"])
            if not evidence.is_absolute():
                evidence = APP / evidence
            consent = "verified" if row["consent_status"].lower() == "verified" and evidence.is_file() else "unknown"
            video_sha = sha256(path)
            import cv2
            capture = cv2.VideoCapture(str(path))
            fps = capture.get(cv2.CAP_PROP_FPS)
            width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
            decoded = 0
            for _ in range(5):
                ok, frame = capture.read()
                if not ok or frame is None:
                    break
                decoded += 1
            capture.release()
            video_valid = fps > 0 and width > 0 and height > 0 and decoded >= 5
            record = {
                "sample_id": row["sample_id"], "label": label, "signer_id": row["signer_id"],
                "recording_session_id": row["recording_session_id"], "source": row["source"],
                "file_path": path.relative_to(APP).as_posix() if path.is_relative_to(APP) else str(path),
                "file_sha256": video_sha, "camera_type": camera, "modality": row["modality"],
                "consent_status": consent,
                "consent_evidence_path": evidence.relative_to(APP).as_posix() if consent == "verified" else None,
                "annotation_status": row["annotation_status"].lower(),
                "temporal_status": row["temporal_status"].lower(), "split": row["split"],
                "quality_status": "valid" if video_valid else "invalid_video",
                "video_metadata": {"fps": fps, "width": width, "height": height, "decoded_validation_frames": decoded},
                "role": "target_sample",
            }
            records.append(record)
    return records


def build() -> dict:
    phase3 = json.loads(PHASE3.read_text(encoding="utf-8"))
    with TARGETS.open(encoding="utf-8-sig", newline="") as f:
        words = [row["word"].strip().upper() for row in csv.DictReader(f)]
    target_words = set(words)
    records = []
    for row in phase3["core_training_samples"]:
        path = APP / row["source_video_path"]
        session = re.search(r"session(\d+)", path.stem, flags=re.IGNORECASE)
        record = {
            "sample_id": row["sample_id"], "label": row["label"], "signer_id": row["signer_id"],
            "recording_session_id": session.group(1) if session else "not_reported",
            "source": row["source_name"], "file_path": row["source_video_path"],
            "file_sha256": row["source_video_sha256"], "camera_type": "not_reported",
            "modality": "isolated_word_video", "consent_status": "unknown_not_provided_by_source",
            "consent_evidence_path": None, "annotation_status": "publisher_gloss_not_fluent_signer_reviewed",
            "temporal_status": "publisher_isolated_clip_not_manually_verified", "split": row["split"],
            "quality_status": "valid" if row.get("status") == "valid" else "invalid",
            "phase3_feature_cache": row.get("cache_path"), "role": "target_sample",
        }
        record["training_status"] = "eligible" if valid_training_record(record) else "excluded_consent_or_review_unverified"
        records.append(record)
    for row in phase3["pending_samples"]:
        records.append({
            "sample_id": row["sample_id"], "label": row["label"], "signer_id": row.get("signer_id"),
            "recording_session_id": "not_reported", "source": row.get("source_name", row.get("source")),
            "file_path": row.get("source_video_path"), "file_sha256": None, "camera_type": "not_reported",
            "modality": row.get("modality", "unknown"), "consent_status": row.get("consent_status", "unknown"),
            "consent_evidence_path": None, "annotation_status": row.get("annotation_status", "pending"),
            "temporal_status": row.get("temporal_status", "pending"), "split": None,
            "quality_status": "pending_source_review", "training_status": "excluded_pending_review", "role": "pending_inventory",
        })
    for row in phase3["oov_probe_samples"]:
        records.append({
            "sample_id": row["sample_id"], "label": row["label"], "signer_id": row["signer_id"],
            "recording_session_id": re.search(r"session(\d+)", Path(row["path"]).stem, re.I).group(1)
            if re.search(r"session(\d+)", Path(row["path"]).stem, re.I) else "not_reported",
            "source": row["source_name"], "file_path": (HERE.parent / "data" / "oov" / row["path"]).relative_to(APP).as_posix(),
            "file_sha256": row["sha256"], "camera_type": "not_reported", "modality": "isolated_word_video",
            "phase3_feature_cache": row.get("cache_path"),
            "consent_status": "unknown_not_provided_by_source", "consent_evidence_path": None,
            "annotation_status": "publisher_gloss_not_fluent_signer_reviewed", "temporal_status": "publisher_isolated_clip_not_manually_verified",
            "split": row["split"], "quality_status": "valid_unknown_probe" if row.get("status") == "valid_unknown_probe" else "pending_video_validation",
            "training_status": "excluded_oov_evaluation_only", "role": "oov_evaluation_only",
        })
    records.extend(read_recordings(target_words))

    seen_sha: dict[str, str] = {}
    duplicates = []
    for row in records:
        digest = row.get("file_sha256")
        if digest:
            if digest in seen_sha:
                duplicates.append({"first_sample_id": seen_sha[digest], "duplicate_sample_id": row["sample_id"], "sha256": digest})
            else:
                seen_sha[digest] = row["sample_id"]
        if row["role"] == "target_sample":
            row["training_status"] = "eligible" if valid_training_record(row) else "excluded_consent_or_review_unverified"
    if duplicates:
        for row in records:
            if row["sample_id"] in {x["duplicate_sample_id"] for x in duplicates}:
                row["training_status"] = "excluded_duplicate_sha256"
    eligible = [r for r in records if r.get("training_status") == "eligible"]
    label_coverage = {word: {"valid_videos": sum(r["label"] == word and r.get("quality_status") == "valid" for r in records),
                             "consented_training_videos": sum(r["label"] == word and r.get("training_status") == "eligible" for r in records),
                             "unique_signers": len({r["signer_id"] for r in records if r["label"] == word and r.get("training_status") == "eligible"})}
                      for word in words}
    manifest = {
        "schema": 2, "project": "SIGNA Phase 4 consent-aware experiment manifest",
        "parent_manifest_sha256": hashlib.sha256(PHASE3.read_bytes()).hexdigest(),
        "target_vocabulary": words, "target_vocabulary_count": len(words), "records": records,
        "eligible_training_records": len(eligible), "exact_duplicate_pairs": duplicates,
        "label_coverage": label_coverage,
        "policy": "Training requires a readable isolated-word video, verified consent evidence, human-reviewed label, confirmed temporal status and signer-independent split. Missing or unknown consent is never inferred from public availability or a research-use license.",
    }
    OUT.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


if __name__ == "__main__":
    value = build()
    print(json.dumps({"manifest": str(OUT), "records": len(value["records"]),
                      "eligible_training_records": value["eligible_training_records"],
                      "exact_duplicate_pairs": len(value["exact_duplicate_pairs"])}, indent=2))
