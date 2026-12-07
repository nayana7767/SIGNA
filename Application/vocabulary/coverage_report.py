"""Audit registered vocabulary against a conservative sequence-data manifest."""
from __future__ import annotations

import argparse
import csv
import json
import zipfile
from functools import lru_cache
from collections import defaultdict
from pathlib import Path
from typing import Any

try:
    from .vocabulary_manager import CONFIG, ROOT, atomic_write, load_vocabulary, save_vocabulary
except ImportError:  # direct-file CLI invocation
    from vocabulary_manager import CONFIG, ROOT, atomic_write, load_vocabulary, save_vocabulary

SAMPLES = ROOT / "manifests" / "samples.csv"
REPORTS = ROOT / "reports"
SAMPLE_FIELDS = ["sample_id", "label", "signer_id", "source", "file_path", "modality", "annotation_status", "consent_status", "temporal_status"]
SOURCES = {"INCLUDE", "FDMSE_ISL", "ISL_CSLTR", "SIGNA_RECORDING"}
MODALITIES = {"image", "sentence_video", "word_video"}
ANNOTATIONS = {"APPROVED", "PENDING", "REJECTED"}
CONSENTS = {"CONFIRMED", "PENDING", "UNKNOWN"}
TEMPORAL = {"VERIFIED", "PENDING", "NOT_APPLICABLE"}


def _read_samples(path: Path) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    if not path.exists():
        return [], [{"sample_id": "", "label": "", "reason": f"Sample manifest missing: {path}"}]
    samples: list[dict[str, str]] = []
    issues: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames or not set(SAMPLE_FIELDS).issubset(reader.fieldnames):
            return [], [{"sample_id": "", "label": "", "reason": "Invalid sample manifest headers; required: " + ", ".join(SAMPLE_FIELDS)}]
        for line, raw in enumerate(reader, start=2):
            row = {field: (raw.get(field) or "").strip() for field in SAMPLE_FIELDS}
            row["label"] = row["label"].upper()
            row["source"] = row["source"].upper()
            row["modality"] = row["modality"].lower()
            row["annotation_status"] = row["annotation_status"].upper()
            row["consent_status"] = row["consent_status"].upper()
            row["temporal_status"] = row["temporal_status"].upper()
            if not row["sample_id"]:
                issues.append({"sample_id": f"line:{line}", "label": row["label"], "reason": "Missing sample_id"})
            elif row["sample_id"] in seen_ids:
                issues.append({"sample_id": row["sample_id"], "label": row["label"], "reason": "Duplicate sample_id"})
            else:
                seen_ids.add(row["sample_id"])
            samples.append(row)
    return samples, issues


def _resolve_file(value: str, app_root: Path) -> Path | None:
    if not value:
        return None
    path = Path(value)
    return path if path.is_absolute() else app_root / path


@lru_cache(maxsize=16)
def _archive_members(archive_name: str) -> frozenset[str]:
    """Cache central-directory reads for large source archives."""
    try:
        with zipfile.ZipFile(archive_name) as archive:
            return frozenset(archive.namelist())
    except (OSError, zipfile.BadZipFile):
        return frozenset()


def _readable_sample(value: str, app_root: Path) -> bool:
    if "!/" in value:
        archive_name, member = value.split("!/", 1)
        archive_path = _resolve_file(archive_name, app_root)
        if not archive_path or not archive_path.is_file():
            return False
        return member in _archive_members(str(archive_path.resolve()))
    path = _resolve_file(value, app_root)
    return bool(path and path.is_file() and os_access_readable(path))


def build_coverage(vocabulary: dict[str, Any], samples: list[dict[str, str]], app_root: Path, preexisting_issues: list[dict[str, str]] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, str]]]:
    entries = [row for row in vocabulary["words"] if row.get("active", True)]
    by_word = {row["word"].upper(): row for row in entries}
    totals: dict[str, dict[str, Any]] = defaultdict(lambda: {"dataset_samples": 0, "signa_recorded_samples": 0, "valid_sequence_samples": 0, "image_samples": 0, "sentence_level_videos": 0, "pending_review_samples": 0, "invalid_or_missing_files": 0, "sources": set(), "signers": set()})
    issues = list(preexisting_issues or [])
    for row in samples:
        label = row["label"]
        if label not in by_word:
            issues.append({"sample_id": row["sample_id"], "label": label, "reason": "Unknown dataset label"})
            continue
        stats = totals[label]
        stats["dataset_samples"] += 1
        stats["sources"].add(row["source"] or "(missing)")
        if row["signer_id"]:
            stats["signers"].add(row["signer_id"])
        if row["source"] == "SIGNA_RECORDING":
            stats["signa_recorded_samples"] += 1
        invalid_reasons = []
        if row["source"] not in SOURCES:
            invalid_reasons.append("Unsupported source")
        if row["modality"] not in MODALITIES:
            invalid_reasons.append("Unsupported modality")
        if row["annotation_status"] not in ANNOTATIONS:
            invalid_reasons.append("Invalid or missing annotation status")
        if row["consent_status"] not in CONSENTS:
            invalid_reasons.append("Invalid or missing consent status")
        if row["temporal_status"] not in TEMPORAL:
            invalid_reasons.append("Invalid or missing temporal status")
        readable = _readable_sample(row["file_path"], app_root)
        if not readable:
            stats["invalid_or_missing_files"] += 1
            invalid_reasons.append("Missing or unreadable file")
        if not row["signer_id"]:
            invalid_reasons.append("Missing signer ID")
        if row["modality"] == "image":
            stats["image_samples"] += 1
            invalid_reasons.append("Still image excluded from sequence training")
        elif row["modality"] == "sentence_video":
            stats["sentence_level_videos"] += 1
            invalid_reasons.append("Sentence video excluded without verified word boundaries")
        if row["annotation_status"] != "APPROVED":
            invalid_reasons.append("Annotation not approved")
        if row["consent_status"] != "CONFIRMED":
            invalid_reasons.append("Consent not confirmed")
        if row["temporal_status"] != "VERIFIED":
            invalid_reasons.append("Temporal annotation not verified")
        if row["modality"] == "word_video" and readable and row["signer_id"] and row["annotation_status"] == "APPROVED" and row["consent_status"] == "CONFIRMED" and row["temporal_status"] == "VERIFIED" and row["source"] in SOURCES:
            stats["valid_sequence_samples"] += 1
        elif invalid_reasons:
            stats["pending_review_samples"] += 1
            issues.append({"sample_id": row["sample_id"], "label": label, "reason": "; ".join(dict.fromkeys(invalid_reasons))})
    report: list[dict[str, Any]] = []
    for entry in entries:
        word = entry["word"].upper()
        stats = totals[word]
        ready = stats["valid_sequence_samples"] > 0
        if ready:
            status = "READY_FOR_HUMAN_REVIEW"
        elif stats["pending_review_samples"] > 0 or stats["image_samples"] > 0 or stats["sentence_level_videos"] > 0:
            status = "PENDING_REVIEW"
        else:
            status = "NO_TRAINING_SAMPLES"
        report.append({
            "label_id": entry["label_id"], "word": word,
            "dataset_samples": stats["dataset_samples"], "signa_recorded_samples": stats["signa_recorded_samples"],
            "total_valid_sequence_samples": stats["valid_sequence_samples"], "unique_signers": len(stats["signers"]),
            "image_samples": stats["image_samples"], "sentence_level_videos": stats["sentence_level_videos"],
            "pending_review_samples": stats["pending_review_samples"], "invalid_or_missing_files": stats["invalid_or_missing_files"],
            "available_sources": ";".join(sorted(stats["sources"])), "coverage_status": status,
        })
    samples_with_issues = len({issue.get("sample_id", "") for issue in issues if issue.get("sample_id")})
    summary = {
        "project": vocabulary.get("project", "SIGNA"), "registered_labels": len(entries),
        "manifest_sample_rows": len(samples), "samples_with_audit_issues": samples_with_issues,
        "audit_issue_count": len(issues),
        "valid_sequence_samples": sum(row["total_valid_sequence_samples"] for row in report),
        "labels_with_training_candidates": sum(row["total_valid_sequence_samples"] > 0 for row in report),
        "labels_with_no_training_samples": sum(row["coverage_status"] == "NO_TRAINING_SAMPLES" for row in report),
        "labels_pending_review": sum(row["coverage_status"] == "PENDING_REVIEW" for row in report),
        "ready_for_training": 0,
        "note": "No label is marked ready for training. A sample is sequence-usable only with a readable word-level video, approved annotation, confirmed consent, verified timing, and known signer; final human quality approval is still required.",
    }
    return report, summary, issues


def os_access_readable(path: Path) -> bool:
    try:
        with path.open("rb") as stream:
            stream.read(1)
        return True
    except OSError:
        return False


def generate(config_path: Path = CONFIG, samples_path: Path = SAMPLES, app_root: Path | None = None, report_dir: Path = REPORTS) -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, str]]]:
    vocabulary = load_vocabulary(config_path)
    samples, read_issues = _read_samples(samples_path)
    counts: dict[str, dict[str, Any]] = defaultdict(lambda: {"dataset": 0, "recorded": 0, "signers": set()})
    for row in samples:
        record = counts[row["label"]]
        record["dataset"] += 1
        if row["source"] == "SIGNA_RECORDING":
            record["recorded"] += 1
        if row["signer_id"]:
            record["signers"].add(row["signer_id"])
    for entry in vocabulary["words"]:
        word = entry["word"].upper()
        record = counts[word]
        entry["dataset_samples"] = record["dataset"]
        entry["recorded_samples"] = record["recorded"]
        entry["unique_signers"] = len(record["signers"])
        entry["validation_status"] = "PENDING_REVIEW" if record["dataset"] else "NO_DATA"
    save_vocabulary(vocabulary, config_path)
    report, summary, issues = build_coverage(vocabulary, samples, app_root or ROOT.parent, read_issues)
    root = app_root or ROOT.parent
    source_counts: dict[str, int] = defaultdict(int)
    for row in samples:
        source_counts[row["source"] or "(missing)"] += 1
    summary["supported_source_sample_rows"] = sum(count for source, count in source_counts.items() if source in SOURCES)
    summary["unsupported_source_sample_rows"] = sum(count for source, count in source_counts.items() if source not in SOURCES)
    summary["sample_rows_by_source"] = dict(sorted(source_counts.items()))
    report_dir.mkdir(parents=True, exist_ok=True)
    fields = ["label_id", "word", "dataset_samples", "signa_recorded_samples", "total_valid_sequence_samples", "unique_signers", "image_samples", "sentence_level_videos", "pending_review_samples", "invalid_or_missing_files", "available_sources", "coverage_status"]
    from io import StringIO
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader(); writer.writerows(report)
    atomic_write(report_dir / "vocabulary_coverage.csv", output.getvalue())
    atomic_write(report_dir / "vocabulary_summary.json", json.dumps(summary, indent=2) + "\n")
    inventory: dict[str, Any] = {"sample_manifest_sources": []}
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in samples:
        grouped[row["source"] or "(missing)"].append(row)
    for source, rows in sorted(grouped.items()):
        readable = sum(_readable_sample(row["file_path"], root) for row in rows)
        inventory["sample_manifest_sources"].append({"source": source, "sample_rows": len(rows), "distinct_labels": len({row["label"] for row in rows}), "known_signers": len({row["signer_id"] for row in rows if row["signer_id"]}), "locally_readable_files": readable, "supported_source_enum": source in SOURCES, "note": "Records retain source-native names and remain pending until required review fields are approved."})
    include_path = root / "phase3_candidates" / "20261116" / "source_data" / "include_metadata" / "metadata_inventory.csv"
    include_rows = []
    if include_path.is_file():
        with include_path.open(encoding="utf-8-sig", newline="") as stream:
            include_rows = list(csv.DictReader(stream))
    include_media_present = sum(bool(_resolve_file(row.get("video_path", ""), root) and _resolve_file(row.get("video_path", ""), root).is_file()) for row in include_rows)
    csltr_coverage = root / "phase3_candidates" / "20261116" / "source_data" / "isl_csltr_v1" / "word_image_coverage_100.csv"
    csltr_count = 0
    if csltr_coverage.is_file():
        with csltr_coverage.open(encoding="utf-8-sig", newline="") as stream:
            csltr_count = sum(int(row.get("unique_word_images", 0) or 0) for row in csv.DictReader(stream))
    inventory["other_source_findings"] = [
        {"source": "INCLUDE", "metadata_rows": len(include_rows), "target_media_paths_present_at_inventory_relative_paths": include_media_present, "disposition": "Metadata inventory only; rows are not treated as samples without readable media, signer, annotation, consent, and timing evidence."},
        {"source": "ISL_CSLTR", "target_word_image_inventory_count": csltr_count, "disposition": "Still images are recorded in the sample manifest and excluded from sequence training."},
        {"source": "FDMSE_ISL", "disposition": "Not imported; the source audit says access approval and license checks are required."},
    ]
    atomic_write(report_dir / "dataset_inventory.json", json.dumps(inventory, indent=2) + "\n")
    issue_output = StringIO(newline="")
    iw = csv.DictWriter(issue_output, fieldnames=["sample_id", "label", "reason"])
    iw.writeheader(); iw.writerows(issues)
    atomic_write(report_dir / "sample_audit_issues.csv", issue_output.getvalue())
    return report, summary, issues


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=SAMPLES)
    parser.add_argument("--app-root", type=Path, default=ROOT.parent)
    parser.add_argument("--output", type=Path, default=REPORTS)
    args = parser.parse_args()
    try:
        report, summary, issues = generate(samples_path=args.manifest, app_root=args.app_root, report_dir=args.output)
    except (ValueError, FileNotFoundError) as exc:
        parser.exit(2, f"error: {exc}\n")
    print(json.dumps(summary, indent=2))
    print(f"Coverage CSV: {args.output / 'vocabulary_coverage.csv'}")
    print(f"Sample audit issues: {len(issues)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
