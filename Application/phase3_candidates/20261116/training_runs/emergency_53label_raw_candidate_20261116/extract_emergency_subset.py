from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from collections import Counter
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent.parent / "source_data" / "emergency_isl_v1"
ARCHIVE = SOURCE / "Emergency ISL Dataset.zip"
EXPECTED_ARCHIVE_SHA256 = "e184cf331b624ae28f6b891e5230e84cbf7a5a3f4445e585960089aa4f2ba4f9"
DATA = HERE / "data"
SOURCE_ROOT = "A Video Dataset of the Hand Gestures of Indian Sign Language Words used in Emergency Situations/Raw_Data"
CLASSES = {"doctor": "DOCTOR", "help": "HELP", "hot": "HOT", "pain": "PAIN", "lose": "LOST"}


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def split_for(participant: int) -> str:
    if 1 <= participant <= 16:
        return "train"
    if 17 <= participant <= 21:
        return "validation"
    if 22 <= participant <= 26:
        return "test"
    raise ValueError(f"Unexpected participant id: {participant}")


def main() -> None:
    if not ARCHIVE.is_file():
        raise FileNotFoundError(ARCHIVE)
    if ARCHIVE.stat().st_size != 3372408794:
        raise ValueError(f"Unexpected source archive size: {ARCHIVE.stat().st_size}")
    archive_hash = sha256_file(ARCHIVE)
    if archive_hash != EXPECTED_ARCHIVE_SHA256:
        raise ValueError("Emergency source archive checksum changed; refusing to extract.")
    DATA.mkdir(parents=True, exist_ok=True)
    counts: Counter[tuple[str, str]] = Counter()
    participants: dict[str, set[int]] = {gloss: set() for gloss in CLASSES.values()}
    rows = []

    with zipfile.ZipFile(ARCHIVE) as outer:
        for source_word, gloss in CLASSES.items():
            nested_path = f"{SOURCE_ROOT}/{source_word}_Raw.zip"
            nested_bytes = outer.read(nested_path)
            nested_hash = sha256_bytes(nested_bytes)
            with zipfile.ZipFile(io.BytesIO(nested_bytes)) as inner:
                for info in inner.infolist():
                    if info.is_dir():
                        continue
                    relative = PurePosixPath(info.filename.replace("\\", "/"))
                    match = re.fullmatch(rf"{re.escape(source_word)}_(\d{{3}})_(\d{{1,3}})\.avi", relative.name, flags=re.IGNORECASE)
                    if len(relative.parts) != 2 or not match:
                        raise ValueError(f"Unexpected nested dataset member: {nested_path}/{info.filename}")
                    participant = int(match.group(1))
                    sample = int(match.group(2))
                    split = split_for(participant)
                    filename = relative.name
                    destination_relative = Path("Videos") / gloss / filename
                    destination = DATA / destination_relative
                    if destination.exists():
                        if destination.stat().st_size != info.file_size:
                            raise ValueError(f"Existing extracted file size mismatch: {destination}")
                    else:
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        with inner.open(info, "r") as source, destination.open("xb") as out:
                            while block := source.read(1 << 20):
                                out.write(block)
                    if destination.stat().st_size != info.file_size:
                        raise ValueError(f"Extracted video size mismatch: {destination}")
                    digest = sha256_file(destination)
                    rows.append({
                        "path": destination_relative.as_posix(), "signer": f"Emergency-P{participant:03d}",
                        "participant_id": participant, "sample": sample, "split": split,
                        "gloss": gloss, "sha256": digest, "bytes": destination.stat().st_size,
                        "dataset": "https://data.mendeley.com/datasets/2vfdm42337/1",
                        "doi": "10.17632/2vfdm42337.1", "license": "CC BY 4.0",
                        "source_archive_path": nested_path + "/" + info.filename,
                        "source_archive_sha256": archive_hash,
                        "nested_zip_sha256": nested_hash,
                        "signer_assignment_basis": "participant number encoded in publisher filename",
                        "label_mapping_note": ("Dataset label 'lose' is provisionally mapped to target 'LOST'; fluent Deaf ISL signer review is required before deployment."
                                               if source_word == "lose" else None),
                    })
                    participants[gloss].add(participant)
                    counts[(gloss, split)] += 1

    expected_counts = {"DOCTOR": 52, "HELP": 52, "HOT": 52, "PAIN": 52, "LOST": 50}
    actual_counts = Counter(row["gloss"] for row in rows)
    if dict(actual_counts) != expected_counts:
        raise ValueError(f"Unexpected per-label counts: {dict(actual_counts)}")
    split_signers = {
        "train": [f"Emergency-P{i:03d}" for i in range(1, 17)],
        "validation": [f"Emergency-P{i:03d}" for i in range(17, 22)],
        "test": [f"Emergency-P{i:03d}" for i in range(22, 27)],
    }
    manifest = {
        "source": "A Video Dataset of the Hand Gestures of Indian Sign Language Words used in Emergency Situations (raw video sequences), version 1",
        "doi": "10.17632/2vfdm42337.1", "license": "CC BY 4.0",
        "source_archive": str(ARCHIVE), "source_archive_sha256": archive_hash,
        "source_archive_bytes": ARCHIVE.stat().st_size,
        "target_labels": sorted(CLASSES.values()),
        "signer_metadata_note": "Raw video participant IDs are encoded in the source filenames. The deterministic signer-disjoint split uses P001-P016 for train, P017-P021 for validation, and P022-P026 for test. P019 has no 'lose' samples in the source archive. Source class 'lose' is provisionally mapped to target 'LOST'; review with a fluent Deaf ISL signer before deployment.",
        "split_signers": split_signers,
        "clips": sorted(rows, key=lambda row: (row["gloss"], row["participant_id"], row["sample"])),
    }
    (DATA / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    summary = {
        "clips_total": len(rows), "clips_per_label": dict(sorted(actual_counts.items())),
        "participants_per_label": {label: sorted(ids) for label, ids in sorted(participants.items())},
        "split_counts_per_label": {label: {split: counts[(label, split)] for split in ("train", "validation", "test")} for label in sorted(CLASSES.values())},
        "split_signers": split_signers,
        "source_archive_sha256": archive_hash,
        "label_mapping_note": "LOSE->LOST is provisional and requires fluent Deaf ISL signer review before deployment.",
    }
    (HERE / "target_inventory.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
