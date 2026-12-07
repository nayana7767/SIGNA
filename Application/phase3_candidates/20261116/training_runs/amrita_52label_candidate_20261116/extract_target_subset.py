from __future__ import annotations
import hashlib
import json
import re
import zipfile
from collections import Counter
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent.parent / "source_data" / "amrita_slr_v1"
ARCHIVE = SOURCE / "Amrita SLR Dataset.zip"
DATA = HERE / "data"
TARGETS = {
    "26.name": "NAME",
    "30.sleep": "SLEEP",
    "32.sorry": "SORRY",
    "33.stand": "STAND",
    "34.stop": "STOP",
}


def signer_group(folder: str, filename: str) -> tuple[str, str]:
    label = TARGETS[folder.casefold()].casefold()
    path = Path(filename)
    stem = path.stem.casefold()
    if re.match(r"^0403\(\d+\)$", stem):
        return "Amrita-0403", "filename prefix 0403"
    if stem.startswith("krishnaraj"):
        return "Amrita-Krishnaraj", "filename prefix Krishnaraj"
    if stem.startswith("manideep"):
        return "Amrita-Manideep", "filename prefix Manideep"
    if re.match(rf"^{label}\s*-\s*[1-3]$", stem):
        return "Amrita-anon-dash", "repeated label-1/2/3 filename pattern"
    if re.match(rf"^{label}\s*_\s*[1-3]$", stem):
        return "Amrita-anon-underscore", "repeated label_1/2/3 filename pattern"
    if path.suffix.casefold() == ".mov" and re.match(rf"^{label}\s*[1-3]$", stem):
        return "Amrita-anon-numbered-mov", "repeated label1/2/3 MOV filename pattern"
    if re.match(rf"^{label}\s+[1-3]$", stem):
        return "Amrita-anon-spaced-number", "repeated label 1/2/3 filename pattern"
    if re.match(rf"^{label}\s*[1-3](?:\(\d+\))?$", stem):
        return "Amrita-anon-numbered-mp4", "repeated label1/2/3 MP4 filename pattern"
    raise ValueError(f"Cannot safely group signer from filename: {folder}/{filename}")


def split_for(signer: str) -> str:
    if signer == "Amrita-Krishnaraj":
        return "validation"
    if signer == "Amrita-Manideep":
        return "test"
    return "train"


def sha256(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            value.update(block)
    return value.hexdigest()


def main() -> None:
    if not ARCHIVE.is_file():
        raise FileNotFoundError(ARCHIVE)
    archive_sha = sha256(ARCHIVE)
    if archive_sha != "663997e687fd0beccfe3102fa93864df1e18ac4109c74b4ee71de601eb135f53":
        raise ValueError("Source archive checksum changed; refusing to extract.")
    DATA.mkdir(parents=True, exist_ok=True)
    rows = []
    per_label = Counter()
    per_label_split = Counter()
    per_label_signers: dict[str, set[str]] = {g: set() for g in TARGETS.values()}
    with zipfile.ZipFile(ARCHIVE) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            rel = PurePosixPath(info.filename.replace("\\", "/"))
            if len(rel.parts) != 3 or rel.parts[0] != "sign project":
                continue
            folder, filename = rel.parts[1], rel.parts[2]
            if folder.casefold() not in TARGETS:
                continue
            if filename in {".", ".."} or "/" in filename or "\\" in filename:
                raise ValueError(f"Unsafe archive member name: {info.filename}")
            signer, basis = signer_group(folder, filename)
            gloss = TARGETS[folder.casefold()]
            split = split_for(signer)
            relative = Path("Videos") / gloss / filename
            destination = DATA / relative
            if destination.exists():
                if destination.stat().st_size != info.file_size:
                    raise ValueError(f"Existing extracted file has the wrong size: {destination}")
            else:
                destination.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as source, destination.open("xb") as out:
                    while True:
                        block = source.read(1 << 20)
                        if not block:
                            break
                        out.write(block)
            digest = sha256(destination)
            if destination.stat().st_size != info.file_size:
                raise ValueError(f"Extracted size mismatch: {destination}")
            rows.append({
                "path": relative.as_posix(), "signer": signer, "split": split,
                "gloss": gloss, "sha256": digest, "bytes": destination.stat().st_size,
                "dataset": "https://data.mendeley.com/datasets/dtg9s785v8/1",
                "doi": "10.17632/dtg9s785v8.1", "license": "CC BY 4.0",
                "source_archive_path": info.filename, "source_archive_sha256": archive_sha,
                "signer_assignment_basis": basis,
            })
            per_label[gloss] += 1
            per_label_split[(gloss, split)] += 1
            per_label_signers[gloss].add(signer)
    if set(r["gloss"] for r in rows) != set(TARGETS.values()):
        raise ValueError(f"Expected the five missing target glosses; found {sorted(set(r['gloss'] for r in rows))}")
    labels = sorted(TARGETS.values())
    split_groups = {
        "train": sorted({r["signer"] for r in rows if r["split"] == "train"}),
        "validation": ["Amrita-Krishnaraj"],
        "test": ["Amrita-Manideep"],
    }
    manifest = {
        "source": "Amrita SLR - Real Time ISL Dataset, version 1",
        "doi": "10.17632/dtg9s785v8.1", "license": "CC BY 4.0",
        "source_archive": str(ARCHIVE), "source_archive_sha256": archive_sha,
        "source_archive_bytes": ARCHIVE.stat().st_size,
        "target_labels": labels,
        "signer_metadata_note": "Publisher reports seven signers but the ZIP has no per-video metadata file. Signer groups here are inferred from repeated filename patterns; labels beginning with Krishnaraj and Manideep are explicit filename names. Splits are provisional and must be treated as inferred signer-disjoint, not publisher-provided splits.",
        "split_signers": split_groups,
        "clips": sorted(rows, key=lambda r: (r["gloss"], r["signer"], r["path"])),
    }
    (DATA / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    summary = {
        "target_labels": labels,
        "clips_total": len(rows),
        "clips_per_label": dict(sorted(per_label.items())),
        "signer_groups_per_label": {g: sorted(s) for g, s in sorted(per_label_signers.items())},
        "split_counts_per_label": {g: {split: per_label_split[(g, split)] for split in ("train", "validation", "test")} for g in labels},
        "split_counts_total": {split: sum(1 for r in rows if r["split"] == split) for split in ("train", "validation", "test")},
        "assignment_note": manifest["signer_metadata_note"],
    }
    (HERE / "target_inventory.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

