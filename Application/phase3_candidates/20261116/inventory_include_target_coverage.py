from __future__ import annotations

import csv
import io
import json
import re
import struct
from collections import Counter
from pathlib import Path
import zlib
import zipfile

import requests

HERE = Path(__file__).resolve().parent
APP = HERE.parent.parent
URL = "https://zenodo.org/api/records/6674324/files/INCLUDE.zip/content"


def norm(value: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", value.upper())


def http_range(start: int, end: int) -> bytes:
    response = requests.get(URL, headers={"Range": f"bytes={start}-{end}"}, timeout=120)
    response.raise_for_status()
    if response.status_code != 206 or len(response.content) != end - start + 1:
        raise RuntimeError(f"Unexpected range response: status={response.status_code}, bytes={len(response.content)}")
    return response.content


def parse_directory(data: bytes) -> list[dict]:
    entries, pos = [], 0
    while pos < len(data):
        if data[pos:pos + 4] != b"PK\x01\x02":
            raise ValueError(f"Bad central directory signature at {pos}")
        crc = struct.unpack_from("<I", data, pos + 16)[0]
        compressed, uncompressed = struct.unpack_from("<II", data, pos + 20)
        name_length, extra_length, comment_length = struct.unpack_from("<3H", data, pos + 28)
        offset = struct.unpack_from("<I", data, pos + 42)[0]
        method = struct.unpack_from("<H", data, pos + 10)[0]
        name = data[pos + 46:pos + 46 + name_length].decode("utf-8")
        entries.append({"name": name, "method": method, "compressed": compressed,
                        "uncompressed": uncompressed, "crc32": crc, "offset": offset,
                        "name_length": name_length})
        pos += 46 + name_length + extra_length + comment_length
    return entries


def range_zip_directory(start: int, size: int) -> tuple[list[dict], int]:
    tail_start = start + size - 65536
    tail = http_range(tail_start, start + size - 1)
    eocd = tail.rfind(b"PK\x05\x06")
    if eocd < 0:
        raise ValueError("Nested ZIP end marker was not found")
    _, _, _, _, _, cd_size, cd_offset, _ = struct.unpack_from("<4s4H2LH", tail, eocd)
    return parse_directory(http_range(start + cd_offset, start + cd_offset + cd_size - 1)), cd_offset


def local_data_offset(entry: dict, absolute_start: int) -> int:
    header = http_range(absolute_start + entry["offset"], absolute_start + entry["offset"] + 4095)
    fields = struct.unpack_from("<4s5H3I2H", header, 0)
    name_length, extra_length = fields[-2:]
    local_name = header[30:30 + name_length].decode("utf-8")
    if local_name != entry["name"]:
        raise ValueError(f"Local/central filename mismatch: {local_name}")
    return absolute_start + entry["offset"] + 30 + name_length + extra_length


def stored_member(entry: dict, absolute_start: int) -> bytes:
    if entry["method"] != 0 or entry["compressed"] != entry["uncompressed"]:
        raise ValueError(f"Expected a stored ZIP member: {entry['name']}")
    offset = local_data_offset(entry, absolute_start)
    payload = http_range(offset, offset + entry["compressed"] - 1)
    if (zlib.crc32(payload) & 0xFFFFFFFF) != entry["crc32"]:
        raise ValueError(f"CRC mismatch: {entry['name']}")
    return payload


def main() -> None:
    vocabulary = json.loads((APP / "phase3_candidates" / "20261115" / "vocabulary.json").read_text(encoding="utf-8"))
    target = {norm(row["gloss"]): row["gloss"] for row in vocabulary["labels"]}
    prior = json.loads((HERE / "training_runs" / "amrita_52label_candidate_20261116" / "metrics.json").read_text(encoding="utf-8"))
    already = set(prior["labels"])

    response = requests.head(URL, allow_redirects=True, timeout=30)
    response.raise_for_status()
    outer_size = int(response.headers["content-length"])
    tail = http_range(outer_size - 65536, outer_size - 1)
    eocd = tail.rfind(b"PK\x05\x06")
    if eocd < 0:
        raise ValueError("Outer ZIP end marker was not found")
    _, _, _, _, _, cd_size, cd_offset, _ = struct.unpack_from("<4s4H2LH", tail, eocd)
    outer = {entry["name"]: entry for entry in parse_directory(http_range(cd_offset, cd_offset + cd_size - 1))}
    base = local_data_offset(outer["INCLUDE/Pose_Signs.zip"], 0)
    split_start = local_data_offset(outer["INCLUDE/Train_Test_Split.zip"], 0)
    split_data = stored_member(outer["INCLUDE/Train_Test_Split.zip"], 0)
    with zipfile.ZipFile(io.BytesIO(split_data)) as split_zip:
        train = list(csv.DictReader(io.StringIO(split_zip.read("Train_Test_Split/train_include.csv").decode("utf-8"))))
        test = list(csv.DictReader(io.StringIO(split_zip.read("Train_Test_Split/test_include.csv").decode("utf-8"))))
    split_by_key = {}
    for split, rows in (("train", train), ("test", test)):
        for row in rows:
            label_name = re.sub(r"^\d+\.?\s*", "", row["Word"])
            label = target.get(norm(label_name))
            if label:
                key = (label, Path(row["Video"]).stem.upper())
                if key in split_by_key:
                    raise ValueError(f"Duplicate split row: {key}")
                split_by_key[key] = split

    pose_zip = outer["INCLUDE/Pose_Signs.zip"]
    entries, pose_cd_offset = range_zip_directory(base, pose_zip["uncompressed"])
    counts = {label: Counter() for label in target.values()}
    unresolved = Counter()
    for entry in entries:
        if not entry["name"].lower().endswith(".pkl"):
            continue
        parts = entry["name"].split("/")
        if len(parts) < 4:
            continue
        label_name = re.sub(r"^\d+\.?\s*", "", parts[-2])
        label = target.get(norm(label_name))
        if not label:
            continue
        key = (label, Path(entry["name"]).stem.upper())
        split = split_by_key.get(key)
        if split:
            counts[label][split] += 1
        else:
            unresolved[label] += 1

    existing = []
    missing = []
    for label in sorted(target.values()):
        row = {"label": label, "train": counts[label]["train"], "test": counts[label]["test"],
               "unmatched_split_rows": unresolved[label], "already_in_candidate": label in already}
        (existing if label in already else missing).append(row)
    result = {
        "source": "AI4Bharat INCLUDE OpenHands pose subset",
        "record": "https://zenodo.org/records/6674324",
        "license": "CC BY 4.0",
        "archive_bytes": outer_size,
        "pose_zip_bytes": pose_zip["uncompressed"],
        "target_vocab_count": len(target),
        "existing_candidate_label_count": len(already),
        "additional_exact_target_labels_with_official_train_and_test": [
            row for row in missing if row["train"] and row["test"]
        ],
        "all_target_labels_not_in_current_candidate": missing,
        "current_candidate_labels_available_in_include": existing,
        "notes": [
            "Counts are inventory only; no pose files were downloaded in this pass.",
            "The source supplies official train/test CSV membership but does not provide signer IDs in this inventory.",
            "Class-name matching is punctuation-insensitive exact English matching; synonyms were not merged.",
        ],
    }
    output = HERE / "include_target_inventory.json"
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"target_vocab_count": result["target_vocab_count"],
                      "existing_candidate_label_count": len(already),
                      "additional_target_label_count_with_train_test": len(result["additional_exact_target_labels_with_official_train_and_test"]),
                      "additional_target_labels": result["additional_exact_target_labels_with_official_train_and_test"],
                      "output": str(output)}, indent=2))


if __name__ == "__main__":
    main()
