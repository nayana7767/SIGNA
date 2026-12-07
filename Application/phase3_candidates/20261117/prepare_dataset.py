"""Build the 100-word evidence manifest and a signer-held-out OOV probe set."""
from __future__ import annotations

import csv
import hashlib
import json
import shutil
from pathlib import Path
from urllib.parse import quote

import requests

HERE = Path(__file__).resolve().parent
APP = HERE.parents[1]
MODEL_DIR = APP / "models" / "candidate_expanded"
DATA_DIR = HERE / "data"
REVISION = "bf1fc5a65ce5ccccdd25eba01f55558db2ccbf32"
HF_API = f"https://huggingface.co/api/datasets/ISL500/ISL-DATA/tree/{REVISION}"
HF_BASE = "https://huggingface.co/datasets/ISL500/ISL-DATA"
OOV_LABELS = ("ANT", "BALLET", "CAGE", "CANDY", "CAT", "COW", "DONKEY", "DUCK", "EAGLE", "ELEPHANT")
SIGNER_SPLITS = {f"User{i:03d}": "train" if i <= 10 else "validation" if i <= 12 else "test"
                 for i in range(1, 16)}
PENDING_REASONS = {
    "AMRITA_SLR": "source signer IDs are inferred from filenames and are not verified against the publisher roster",
    "EMERGENCY_ISL": "separate source requires independent gloss/quality review before joining this candidate",
    "ISLRTC_DICTIONARY": "single dictionary clips have no verified signer identities or independent splits",
    "ISL_CSLTR": "still images have no temporal sequence, signer ID, or word boundaries",
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def load_targets() -> list[str]:
    path = APP / "vocabulary" / "manifests" / "target_words.csv"
    with path.open(encoding="utf-8-sig", newline="") as f:
        values = [row["word"].strip().upper() for row in csv.DictReader(f)]
    if len(values) != 100 or len(set(values)) != 100:
        raise ValueError(f"Expected 100 unique registered labels, got {len(values)}")
    return values


def core_rows(targets: set[str]) -> list[dict]:
    base_dir = APP / "phase2_daily_life" / "data"
    base_path = base_dir / "manifest.json"
    base = json.loads(base_path.read_text(encoding="utf-8"))
    added_dir = APP / "phase3_candidates" / "20261115" / "training_runs" / "isl500_47label_candidate_20261115" / "data"
    added_path = added_dir / "manifest.json"
    added = json.loads(added_path.read_text(encoding="utf-8"))
    if added.get("revision") != REVISION:
        raise ValueError("Additional ISL500 manifest is not pinned to the expected revision")
    labels = set(base["labels"]) | set(added["target_labels"])
    if len(base["labels"]) != 19 or len(added["target_labels"]) != 23 or len(labels) != 42:
        raise ValueError("Expected the original 19 plus 23 exact-label additions")
    if not labels <= targets:
        raise ValueError(f"Core data contains labels outside the 100-word registry: {sorted(labels-targets)}")
    rows = []
    for source, source_dir, manifest_path, clips in (
        ("ISL500_existing_19", base_dir, base_path, base["clips"]),
        ("ISL500_additional_23", added_dir, added_path, added["clips"]),
    ):
        manifest_hash = sha256(manifest_path)
        for item in clips:
            label = item["gloss"].strip().upper()
            signer = item["signer"]
            if label not in targets or signer not in SIGNER_SPLITS:
                raise ValueError(f"Unregistered gloss or signer in source manifest: {item}")
            if item["split"] != SIGNER_SPLITS[signer]:
                raise ValueError(f"Signer leakage or inconsistent split: {signer} / {item['split']}")
            source_path = source_dir / item["path"]
            raw_size = item.get("size") or item.get("bytes")
            size = int(raw_size) if raw_size is not None else -1
            if size < 0 and source_path.is_file():
                size = source_path.stat().st_size
            digest = item["sha256"].lower()
            rows.append({
                "sample_id": f"{source}:{digest[:16]}", "label": label, "signer_id": signer,
                "split": item["split"], "source": source, "source_name": "ISL500/ISL-DATA",
                "source_revision": REVISION, "source_manifest": manifest_path.relative_to(APP).as_posix(),
                "source_manifest_sha256": manifest_hash, "source_video_path": source_path.relative_to(APP).as_posix(),
                "source_video_sha256": digest, "source_video_bytes": size,
                "modality": "word_video", "annotation_basis": "publisher isolated-word clip and gloss filename",
                "semantic_review": "pending fluent ISL signer review", "status": "pending_media_validation",
                "invalid_reason": None,
            })
    return rows


def pending_rows(core: list[dict], targets: set[str]) -> tuple[list[dict], dict]:
    accepted = {r["source_video_path"].replace("\\", "/").lower() for r in core}
    rows = []
    sample_csv = APP / "vocabulary" / "manifests" / "samples.csv"
    with sample_csv.open(encoding="utf-8-sig", newline="") as f:
        source_rows = list(csv.DictReader(f))
    for item in source_rows:
        label = item["label"].strip().upper()
        if label not in targets:
            continue
        rel = item["file_path"].replace("\\", "/")
        if rel.lower() in accepted:
            continue
        source = item["source"].strip().upper()
        reason = PENDING_REASONS.get(source, "source record lacks the required verified signer/annotation evidence")
        rows.append({
            "sample_id": item["sample_id"], "label": label, "signer_id": item.get("signer_id") or None,
            "split": None, "source": source, "source_name": source, "source_video_path": rel,
            "modality": item["modality"], "status": "pending_review", "pending_reason": reason,
            "annotation_status": item.get("annotation_status"), "consent_status": item.get("consent_status"),
            "temporal_status": item.get("temporal_status"),
        })
    include_manifest_path = APP / "phase3_candidates" / "20261115" / "training_runs" / "include_24class_candidate_20261115" / "source_manifest.json"
    include_manifest = json.loads(include_manifest_path.read_text(encoding="utf-8"))
    include_rows = []
    for item in include_manifest["files"]:
        label = item["label"].upper()
        if label not in targets:
            continue
        include_rows.append({
            "sample_id": f"INCLUDE:{item['sha256'][:16]}", "label": label, "signer_id": None,
            "split": item["split"], "source": "INCLUDE_OPENHANDS", "source_name": "AI4Bharat INCLUDE/OpenHands",
            "source_video_path": item["file"].replace("\\", "/"), "modality": "pose_sequence",
            "status": "pending_review", "pending_reason": "official train/test split is available, but signer IDs are not; cannot prove signer-independent split",
        })
    rows.extend(include_rows)
    # The INCLUDE inventory itself is metadata only and is reported separately from local samples.
    include_inventory = json.loads((APP / "phase3_candidates" / "20261116" / "include_target_inventory.json").read_text(encoding="utf-8"))
    stats = {
        "vocabulary_registry_rows": len(source_rows),
        "pending_local_source_records": len(rows),
        "include_pose_sequences_pending": len(include_rows),
        "include_metadata_rows_inventory_only": 5250,
        "include_target_labels_in_inventory": include_inventory.get("target_vocab_count"),
        "fdmse_isl": {"samples": 0, "status": "research access approval required; none imported"},
        "new_signer_recordings": {"samples": 0, "status": "no new 15-signer recordings supplied"},
    }
    return rows, stats


def get_oov_inventory(targets: set[str]) -> list[dict]:
    if set(OOV_LABELS) & targets:
        raise ValueError("OOV probe labels overlap the registered target vocabulary")
    manifest = []
    session = requests.Session()
    for signer in ("User011", "User012", "User013", "User014", "User015"):
        response = session.get(f"{HF_API}/Videos/{signer}", params={"limit": 1000}, timeout=(20, 90))
        response.raise_for_status()
        items = {item.get("path"): item for item in response.json() if item.get("type") == "file"}
        by_label = {}
        for path, item in items.items():
            if not path.lower().endswith(".mp4"):
                continue
            label = Path(path).stem.split("__")[0].strip().upper().replace(" ", "_")
            if label in OOV_LABELS:
                by_label[label] = item
        missing = set(OOV_LABELS) - set(by_label)
        if missing:
            raise ValueError(f"{signer} lacks OOV labels: {sorted(missing)}")
        for label in OOV_LABELS:
            item = by_label[label]
            digest = str((item.get("lfs") or {}).get("oid", "")).lower()
            if len(digest) != 64:
                raise ValueError(f"No source SHA-256 for {item['path']}")
            manifest.append({
                "sample_id": f"OOV:{digest[:16]}", "label": label, "signer_id": signer,
                "split": "validation_oov" if signer in {"User011", "User012"} else "test_oov",
                "source": "ISL500_OOV_PROBE", "source_name": "ISL500/ISL-DATA",
                "source_revision": REVISION, "path": item["path"], "bytes": int(item["size"]),
                "sha256": digest, "source_url": f"{HF_BASE}/resolve/{REVISION}/{quote(item['path'], safe='/')}",
                "role": "out_of_target_vocabulary_unknown_probe", "status": "pending_download",
            })
    if len(manifest) != 50 or len({r["sha256"] for r in manifest}) != 50:
        raise ValueError("OOV probe inventory is not 50 unique samples")
    return manifest


def download_oov(rows: list[dict]) -> dict:
    oov_root = DATA_DIR / "oov"
    oov_root.mkdir(parents=True, exist_ok=True)
    expected_total = sum(row["bytes"] for row in rows)
    free = shutil.disk_usage(HERE.drive or "C:\\").free
    if free < expected_total + 2 * (1 << 30):
        raise OSError(f"Insufficient free space for the OOV probe set: {free} bytes free")
    counts = {"downloaded": 0, "cached": 0}
    for index, row in enumerate(rows, 1):
        target = oov_root / row["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_file() and target.stat().st_size == row["bytes"] and sha256(target) == row["sha256"]:
            row["status"] = "downloaded_and_hash_verified"
            counts["cached"] += 1
            continue
        partial = target.with_suffix(target.suffix + ".part")
        last_error = None
        for attempt in range(4):
            try:
                with requests.get(row["source_url"], stream=True, timeout=(30, 180)) as response:
                    response.raise_for_status()
                    with partial.open("wb") as f:
                        for block in response.iter_content(1024 * 1024):
                            if block:
                                f.write(block)
                if partial.stat().st_size != row["bytes"] or sha256(partial) != row["sha256"]:
                    raise ValueError(f"Source size/hash mismatch for {row['path']}")
                partial.replace(target)
                row["status"] = "downloaded_and_hash_verified"
                counts["downloaded"] += 1
                break
            except (requests.RequestException, OSError, ValueError) as exc:
                last_error = exc
                partial.unlink(missing_ok=True)
                if attempt == 3:
                    raise last_error
        if index % 10 == 0 or index == len(rows):
            print(f"OOV videos verified: {index}/{len(rows)}", flush=True)
    return counts


def build() -> None:
    targets = load_targets()
    target_set = set(targets)
    core = core_rows(target_set)
    pending, pending_stats = pending_rows(core, target_set)
    oov = get_oov_inventory(target_set)
    download_stats = download_oov(oov)
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema": 1, "created_date": "2026-11-17", "project": "SIGNA Phase 3 expanded candidate",
        "target_labels": targets, "target_label_count": 100,
        "source_revision": REVISION,
        "split_signers": {"train": [f"User{i:03d}" for i in range(1, 11)], "validation": ["User011", "User012"], "test": ["User013", "User014", "User015"]},
        "eligibility_policy": "Only standalone word-labelled videos with verified source hashes, known signer IDs, signer-disjoint split, readable video and usable MediaPipe hand/pose features enter training. Other source records remain pending/invalid and are not used.",
        "license_note": "ISL500/ISL-DATA is used for research/academic work per its dataset card. Semantic ISL review and individual consent provenance are not supplied by the local manifests.",
        "core_training_samples": core, "pending_samples": pending, "oov_probe_samples": oov,
        "source_inventory_notes": pending_stats,
        "oov_download": download_stats,
    }
    path = MODEL_DIR / "unified_dataset_manifest.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"manifest": str(path), "registered_labels": 100, "core_records": len(core),
                      "pending_records": len(pending), "oov_samples": len(oov), "oov_download": download_stats,
                      "oov_bytes": sum(x["bytes"] for x in oov)}, indent=2), flush=True)


if __name__ == "__main__":
    build()
