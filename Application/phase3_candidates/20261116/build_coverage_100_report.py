"""Rebuild a source-aware 100-label SIGNA coverage report from manifests."""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path


HERE = Path(__file__).resolve().parent
APP = HERE.parent.parent
OUT_MD = HERE / "coverage_100_report.md"
OUT_CSV = HERE / "coverage_100_report.csv"


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


candidate = load_json(HERE / "training_runs/emergency_53label_raw_candidate_20261116/metrics.json")
active = load_json(APP / "phase2_daily_life/artifacts/metrics.json")
isl47 = load_json(APP / "phase3_candidates/20261115/training_runs/isl500_47label_candidate_20261115/metrics.json")
include_manifest = load_json(APP / "phase3_candidates/20261115/training_runs/include_24class_candidate_20261115/source_manifest.json")
include_inventory = load_json(HERE / "include_target_inventory.json")
amrita = load_json(HERE / "training_runs/amrita_52label_candidate_20261116/target_inventory.json")
emergency = load_json(HERE / "training_runs/emergency_53label_raw_candidate_20261116/target_inventory.json")

targets = list(candidate["labels"]) + list(candidate["remaining_target_labels_without_training_data"])
if len(targets) != 100 or len(set(targets)) != 100:
    raise ValueError(f"Expected 100 unique target labels, found {len(targets)} entries / {len(set(targets))} unique")

counts: dict[str, dict[str, dict[str, int]]] = defaultdict(dict)
signer_info: dict[str, list[str]] = defaultdict(list)


def add(label: str, source: str, split_counts: dict[str, int], signer_note: str) -> None:
    if label not in targets:
        raise ValueError(f"Source label is outside the target vocabulary: {label}")
    normalized = {split: int(split_counts.get(split, 0)) for split in ("train", "validation", "test")}
    counts[label][source] = normalized
    if signer_note and signer_note not in signer_info[label]:
        signer_info[label].append(signer_note)


# Existing 19-label model source. Its metrics record signer-disjoint counts per label.
active_signers = "ISL500 signers User001–010 train, User011–012 validation, User013–015 test"
for label, train_count in active["training_usable_per_label"].items():
    add(label, "Active 19 / ISL500", {
        "train": train_count,
        "validation": active["validation_per_label"][label]["clips"],
        "test": active["test_per_label"][label]["clips"],
    }, active_signers)

# The 23 additional ISL500 classes are balanced by the pinned manifest builder:
# 15 clips per label, with 10/2/3 split by the same signer roster.
include_new_labels = set(include_manifest["target_labels"])
isl_new_labels = set(isl47["new_labels_beyond_active_19"]) - include_new_labels
if len(isl_new_labels) != 23:
    raise ValueError(f"Expected 23 additional ISL500 labels, found {len(isl_new_labels)}")
for label in sorted(isl_new_labels):
    add(label, "ISL500 additional", {"train": 10, "validation": 2, "test": 3}, active_signers)

# INCLUDE/OpenHands candidate files have official train/test split rows. The
# reproducible candidate builder reserves the first two official training rows
# per label for validation and uses the remaining official training rows for fit.
include_counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
for item in include_manifest["files"]:
    include_counts[item["label"]][item["split"]] += 1
for label in include_manifest["target_labels"]:
    official_train = include_counts[label]["train"]
    official_test = include_counts[label]["test"]
    if official_train < 3 or not official_test:
        raise ValueError(f"Insufficient INCLUDE examples for {label}")
    add(label, "INCLUDE/OpenHands", {
        "train": official_train - 2,
        "validation": 2,
        "test": official_test,
    }, "Signer IDs not supplied in the source metadata")

# Amrita participant groups are filename-derived and must remain marked as inferred.
for label, split_counts in amrita["split_counts_per_label"].items():
    groups = amrita["signer_groups_per_label"].get(label, [])
    note = f"Amrita filename-derived signer groups (inferred; {len(groups)} groups)"
    add(label, "Amrita SLR", split_counts, note)

# Emergency participant IDs are embedded in raw-video filenames.
for label, split_counts in emergency["split_counts_per_label"].items():
    participants = emergency["participants_per_label"].get(label, [])
    note = f"Emergency source participants P001–P026 ({len(participants)} observed for this label)"
    if label == "LOST":
        note += "; source gloss LOSE→LOST is provisional"
    add(label, "Emergency ISL", split_counts, note)

# INCLUDE official train/test inventory only; the pose bundle was not downloaded here.
include_inventory_by_label = {}
for row in (include_inventory.get("current_candidate_labels_available_in_include", [])
            + include_inventory.get("all_target_labels_not_in_current_candidate", [])):
    include_inventory_by_label[row["label"]] = row

candidate_covered = set(candidate["labels"])
if {label for label, sources in counts.items() if sum(sum(x.values()) for x in sources.values()) > 0} != candidate_covered:
    missing = candidate_covered - set(counts)
    extra = set(counts) - candidate_covered
    raise ValueError(f"Coverage sources do not match candidate labels; missing={sorted(missing)}, extra={sorted(extra)}")


def candidate_total(label: str, split: str) -> int:
    return sum(source.get(split, 0) for source in counts.get(label, {}).values())


def source_summary(label: str) -> str:
    parts = []
    for source in ("Active 19 / ISL500", "ISL500 additional", "INCLUDE/OpenHands", "Amrita SLR", "Emergency ISL"):
        split = counts.get(label, {}).get(source)
        if split and sum(split.values()):
            parts.append(f"{source} {split['train']}/{split['validation']}/{split['test']}")
    return "; ".join(parts) or "No candidate training examples"


def include_summary(label: str) -> str:
    row = include_inventory_by_label.get(label)
    if not row:
        return "not inventoried"
    return f"{int(row.get('train', 0))}/{int(row.get('test', 0))} rows (inventory only)"


headers = ["Label", "In 53-label candidate", "Candidate train", "Candidate validation",
           "Candidate test", "Candidate sources (train/validation/test)",
           "Candidate held-out correct/test", "Candidate held-out accuracy",
           "Signer distribution / metadata", "INCLUDE inventory train/test", "Suitability"]
rows = []
for label in targets:
    evaluation = candidate.get("test_per_label", {}).get(label, {})
    test_eval = int(evaluation.get("clips", 0))
    test_correct = int(evaluation.get("correct", 0))
    row = {
        "Label": label,
        "In 53-label candidate": "yes" if label in candidate_covered else "no",
        "Candidate train": candidate_total(label, "train"),
        "Candidate validation": candidate_total(label, "validation"),
        "Candidate test": candidate_total(label, "test"),
        "Candidate sources (train/validation/test)": source_summary(label),
        "Candidate held-out correct/test": f"{test_correct}/{test_eval}" if test_eval else "not evaluated",
        "Candidate held-out accuracy": f"{100 * test_correct / test_eval:.1f}%" if test_eval else "not evaluated",
        "Signer distribution / metadata": "; ".join(signer_info[label]) or "No candidate signer examples",
        "INCLUDE inventory train/test": include_summary(label),
        "Suitability": ("Research-only candidate; offline held-out evaluation, no live guarantee"
                        if label in candidate_covered else "Not train-ready; no candidate isolated-sign examples"),
    }
    rows.append(row)

with OUT_CSV.open("w", newline="", encoding="utf-8-sig") as stream:
    writer = csv.DictWriter(stream, fieldnames=headers)
    writer.writeheader()
    writer.writerows(rows)

covered_count = len(candidate_covered)
missing_labels = candidate["remaining_target_labels_without_training_data"]
lines = [
    "# SIGNA 100-label coverage report",
    "",
    "Generated from the pinned candidate metrics and source inventories by `build_coverage_100_report.py`.",
    "",
    f"**Coverage:** {covered_count}/100 target labels have examples in the separate experimental 53-label candidate; {len(missing_labels)} have no candidate examples. The production browser app still uses the original 19-label model.",
    "",
    "## Reading the counts",
    "",
    "- Candidate source counts are `train / validation / test` examples actually staged for the separate candidate. The 53-class training script and metrics remain the authority for model evaluation.",
    "- INCLUDE/OpenHands inventory counts are official train/test rows only. Its pose bundle was not downloaded for this pass, and it supplies no signer IDs, so those counts are not added to candidate training totals.",
    "- ISL500 train/validation/test signer groups are User001–010 / User011–012 / User013–015. Amrita signer groups are inferred from filename patterns; they are not publisher-verified. Emergency participant IDs are encoded in raw-video filenames. The source label LOSE mapped to LOST is provisional and needs fluent Deaf ISL signer review.",
    "- Per-label held-out accuracy is an offline candidate metric, not a live-camera guarantee. No unknown-gesture dataset is included, so out-of-vocabulary rejection is not validated.",
    "- The ISL-CSLTR archive is still downloading; do not count its sentence-level videos as isolated word clips until annotations and boundaries are inspected. FDMSE-ISL is not downloaded; access request is a draft only.",
    "",
    "## Source suitability summary",
    "",
    "- **ISL500:** dynamic isolated clips with signer IDs and usable signer-disjoint splits; best-aligned public source for the existing sequence feature pipeline. The added 23 labels have only 15 clips per label (10/2/3 split), so their current coverage is small.",
    "- **INCLUDE/OpenHands:** pose sequences, not original camera video in this pass. Five exact target labels are in the candidate; signer IDs are absent. Other exact train/test rows remain inventory-only because the pose bundle was not downloaded into this run.",
    "- **Amrita SLR:** dynamic videos, but publisher-reported signer count and filename-derived groups are unresolved. Current sample split is exploratory rather than publisher-verified signer-independent evidence.",
    "- **Emergency ISL:** full-frame raw videos support the current landmark extractor and include participant IDs; only five related source classes were selected. The LOSE-to-LOST mapping remains provisional.",
    "- **ISL-CSLTR:** sentence-level video corpus with unresolved word boundaries and signer roster. It is not safe to count as isolated-word training data before archive inspection.",
    "- **FDMSE-ISL:** promising word-level source reported to include signer-independent splits, but camera videos require approval. No data was downloaded and no access request was sent.",
    "",
    "## All 100 labels",
    "",
    "| " + " | ".join(headers) + " |",
    "| " + " | ".join(["---"] * len(headers)) + " |",
]
for row in rows:
    values = [str(row[h]).replace("|", "\\|").replace("\n", " ") for h in headers]
    lines.append("| " + " | ".join(values) + " |")
OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"Wrote {OUT_MD} and {OUT_CSV}; {covered_count}/100 labels have candidate examples; {len(missing_labels)} do not.")
