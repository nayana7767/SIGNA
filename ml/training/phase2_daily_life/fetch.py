"""Fetch a small, signer-split ISL500 subset for a separate SIGNA expansion model."""
from __future__ import annotations

import argparse
import concurrent.futures
import csv
import hashlib
import json
from pathlib import Path
import time
from urllib.parse import quote

import requests


ISL500_REVISION = "bf1fc5a65ce5ccccdd25eba01f55558db2ccbf32"
WORDS_40_REPO = "vidit031/isl-isolated-40words"
WORDS_40_REVISION = "255ce7fd10da5d05bc30d59668ba256e5f02531c"
WORDS_40_REPO_URL = f"https://huggingface.co/datasets/{WORDS_40_REPO}"
ISL500_REPO = "ISL500/ISL-DATA"
ISL500_REPO_URL = f"https://huggingface.co/datasets/{ISL500_REPO}"
SPLITS = {"train": range(1, 11), "validation": (11, 12), "test": (13, 14, 15)}

# Use normalized, multi-signer clips only for words that occur in the 40-word
# release. These rows are all from the ISL500 upstream dataset, not the mixed
# CISLR/INCLUDE/ISLRTC rows also present in that aggregate.
NORMALIZED_WORDS = {
    "go": "GO", "hello": "HELLO", "school": "SCHOOL",
    "thank you": "THANK_YOU", "where": "WHERE", "you": "YOU",
    "drink": "DRINK", "eat": "EAT", "father": "FATHER", "food": "FOOD",
    "help": "HELP", "mother": "MOTHER", "no": "NO", "yes": "YES",
    "water": "WATER",
}
RAW_WORDS = {"i": "I", "tomorrow": "TOMORROW",
             "medicine": "MEDICINE", "pain": "PAIN"}
SPLIT_BY_USER = {f"User{number:03d}": split
                 for split, numbers in SPLITS.items() for number in numbers}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def split_for(signer: str) -> str:
    try:
        return SPLIT_BY_USER[signer]
    except KeyError as exc:
        raise ValueError(f"Unexpected signer in dataset metadata: {signer}") from exc


def normalized_rows(session: requests.Session) -> list[dict]:
    url = f"{WORDS_40_REPO_URL}/resolve/{WORDS_40_REVISION}/metadata.csv"
    response = session.get(url, timeout=(20, 90))
    response.raise_for_status()
    text = response.content.decode("utf-8-sig")
    manifest_rows = []
    seen = set()
    for row in csv.DictReader(text.splitlines()):
        if row.get("dataset") != "ISL500" or row.get("review_status") != "accepted":
            continue
        gloss = NORMALIZED_WORDS.get(row.get("normalized_word", "").casefold())
        signer = row.get("signer", "")
        if gloss is None or signer not in SPLIT_BY_USER:
            continue
        key = signer, gloss
        if key in seen:
            raise ValueError(f"Duplicate ISL500 clip for {key}")
        seen.add(key)
        path = row["video_path"]
        manifest_rows.append({
            "path": f"normalized/{path}", "signer": signer, "split": split_for(signer),
            "gloss": gloss, "sha256": row["sha256"].lower(), "bytes": None,
            "dataset": WORDS_40_REPO_URL, "dataset_revision": WORDS_40_REVISION,
            "upstream_dataset": ISL500_REPO_URL, "upstream_revision": ISL500_REVISION,
            "license": "ISL500 research and academic use; see upstream dataset card",
            "relative_source_path": path,
        })
    expected = {(user, gloss) for user in SPLIT_BY_USER for gloss in NORMALIZED_WORDS.values()}
    if seen != expected:
        missing = sorted(expected - seen)
        extra = sorted(seen - expected)
        raise ValueError(f"Normalized ISL500 subset has incomplete signer/class coverage; missing={missing}, extra={extra}")
    return manifest_rows


def raw_rows(session: requests.Session) -> list[dict]:
    manifest_rows = []
    for signer in sorted(SPLIT_BY_USER):
        url = f"https://huggingface.co/api/datasets/{ISL500_REPO}/tree/{ISL500_REVISION}/Videos/{signer}"
        response = session.get(url, params={"limit": 1000}, timeout=(20, 90))
        response.raise_for_status()
        found = {}
        for item in response.json():
            if item.get("type") != "file" or not item.get("path", "").endswith(".mp4"):
                continue
            filename = Path(item["path"]).name
            word = filename.split("__", 1)[0].casefold()
            gloss = RAW_WORDS.get(word)
            if gloss is None:
                continue
            file_hash = (item.get("lfs") or {}).get("oid")
            if not file_hash:
                raise ValueError(f"Dataset file has no pinned SHA-256: {item['path']}")
            if gloss in found:
                raise ValueError(f"More than one {gloss} clip for {signer}")
            found[gloss] = item
        if set(found) != set(RAW_WORDS.values()):
            raise ValueError(f"Missing raw ISL500 sign clips for {signer}: {set(RAW_WORDS.values())-set(found)}")
        for gloss, item in found.items():
            filename = Path(item["path"]).name
            manifest_rows.append({
                "path": f"raw/{signer}/{filename}", "signer": signer,
                "split": split_for(signer), "gloss": gloss,
                "sha256": item["lfs"]["oid"].lower(), "bytes": int(item["size"]),
                "dataset": ISL500_REPO_URL, "dataset_revision": ISL500_REVISION,
                "license": "Research and academic use only; see ISL500/ISL-DATA dataset card",
                "relative_source_path": item["path"],
            })
    return manifest_rows


def download_one(data_root: Path, row: dict) -> tuple[str, int]:
    target = data_root / row["path"]
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file() and (row["bytes"] is None or target.stat().st_size == row["bytes"]):
        actual_size = target.stat().st_size
        if sha256(target) == row["sha256"]:
            return "cached", actual_size
    if target.is_file():
        target.unlink()
    if row["dataset"] == ISL500_REPO_URL:
        relative = quote(row["relative_source_path"], safe="/")
        url = f"{ISL500_REPO_URL}/resolve/{ISL500_REVISION}/{relative}"
    else:
        relative = quote(row["relative_source_path"], safe="/")
        url = f"{WORDS_40_REPO_URL}/resolve/{WORDS_40_REVISION}/{relative}"
    partial = target.with_suffix(target.suffix + ".part")
    for attempt in range(3):
        try:
            with requests.get(url, stream=True, timeout=(30, 180)) as response:
                response.raise_for_status()
                with partial.open("wb") as handle:
                    for block in response.iter_content(1024 * 1024):
                        if block:
                            handle.write(block)
            actual_bytes = partial.stat().st_size
            actual_hash = sha256(partial)
            expected_bytes = row["bytes"]
            if expected_bytes is not None and actual_bytes != expected_bytes:
                raise ValueError(f"Length mismatch for {row['path']}: {actual_bytes} != {expected_bytes}")
            if actual_hash != row["sha256"]:
                raise ValueError(f"SHA-256 mismatch for {row['path']}")
            partial.replace(target)
            return "downloaded", actual_bytes
        except (requests.RequestException, OSError, ValueError):
            partial.unlink(missing_ok=True)
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)
    raise RuntimeError("unreachable download retry state")


def run(output: Path, workers: int):
    session = requests.Session()
    rows = normalized_rows(session) + raw_rows(session)
    labels = sorted(set(NORMALIZED_WORDS.values()) | set(RAW_WORDS.values()))
    if len(rows) != len(labels) * len(SPLIT_BY_USER):
        raise ValueError("Dataset row count does not match the complete signer-by-label grid")
    output.mkdir(parents=True, exist_ok=True)
    manifest_path = output / "manifest.json"
    manifest = {
        "schema": 1, "labels": labels, "clips_per_label": len(SPLIT_BY_USER),
        "split_signers": {split: [f"User{i:03d}" for i in users]
                           for split, users in SPLITS.items()},
        "selection": {"ISL500 normalized subset": sorted(NORMALIZED_WORDS.values()),
                      "ISL500 pinned raw clips": sorted(RAW_WORDS.values())},
        "clips": rows,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    total_bytes = sum(row["bytes"] or 0 for row in rows)
    print(f"Prepared {len(rows)} clips across {len(labels)} labels; pinned raw video payload about {total_bytes/1e9:.2f} GB", flush=True)
    done = 0
    downloaded = 0
    failures = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {executor.submit(download_one, output, row): row for row in rows}
        for future in concurrent.futures.as_completed(futures):
            row = futures[future]
            try:
                state, size = future.result()
                if state == "downloaded":
                    downloaded += size
                done += 1
                if done % 10 == 0 or done == len(rows):
                    print(f"{done}/{len(rows)} clips verified ({downloaded/1e6:.0f} MB downloaded this run)", flush=True)
            except Exception as exc:
                failures.append((row["path"], str(exc)))
                print(f"FAILED {row['path']}: {exc}", flush=True)
    if failures:
        raise RuntimeError(f"{len(failures)} clip download(s) failed; rerun to resume after checking the errors")
    print(f"Verified all {len(rows)} clips in {output}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parent / "data")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    run(args.output.resolve(), max(1, min(8, args.workers)))


if __name__ == "__main__":
    main()
