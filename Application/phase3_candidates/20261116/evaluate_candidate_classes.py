"""Derive per-class precision/recall/F1 and confusion matrices from saved predictions."""
from __future__ import annotations

import csv
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
APP = HERE.parent.parent
BASE_METRICS = APP / "phase2_daily_life/artifacts/metrics.json"
CANDIDATE_METRICS = HERE / "training_runs/emergency_53label_raw_candidate_20261116/metrics.json"
OUT = HERE / "evaluation_reports/20261116"
OUT.mkdir(parents=True, exist_ok=True)
NO_PREDICTION = "<NO_PREDICTION>"
OTHER = "<OTHER_CLASS>"


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def normalized_records(items: list[dict]) -> list[dict]:
    result = []
    for item in items:
        label = item.get("gloss", item.get("expected"))
        predicted = item.get("prediction", item.get("predicted"))
        source = item.get("path", item.get("source"))
        if not label or not source:
            raise ValueError(f"Prediction row is missing its label or source: {item}")
        result.append({"source": str(source).replace("\\", "/"),
                       "true": str(label), "predicted": predicted})
    return result


def class_metrics(labels: list[str], records: list[dict]) -> list[dict]:
    output = []
    for label in labels:
        support = sum(row["true"] == label for row in records)
        predicted_count = sum(row["predicted"] == label for row in records)
        true_positive = sum(row["true"] == label and row["predicted"] == label for row in records)
        precision = true_positive / predicted_count if predicted_count else 0.0
        recall = true_positive / support if support else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        output.append({"label": label, "support": support, "predicted_count": predicted_count,
                       "correct": true_positive, "precision": precision,
                       "recall": recall, "f1": f1})
    return output


def confusion(labels: list[str], records: list[dict], collapse_outside=False):
    columns = list(labels) + [NO_PREDICTION]
    if collapse_outside:
        columns.append(OTHER)
    matrix = {actual: {predicted: 0 for predicted in columns} for actual in labels}
    for row in records:
        actual = row["true"]
        predicted = row["predicted"]
        if actual not in matrix:
            raise ValueError(f"Unexpected true label {actual}")
        if predicted is None:
            cell = NO_PREDICTION
        elif predicted in labels:
            cell = predicted
        elif collapse_outside:
            cell = OTHER
        else:
            raise ValueError(f"Unexpected prediction {predicted}; label set may have changed")
        matrix[actual][cell] += 1
    return columns, matrix


def write_matrix(path: Path, labels: list[str], records: list[dict], collapse_outside=False):
    columns, matrix = confusion(labels, records, collapse_outside)
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(["actual\\predicted", *columns])
        for label in labels:
            writer.writerow([label, *(matrix[label][column] for column in columns)])
    return columns, matrix


def write_metrics(path: Path, rows: list[dict]):
    fields = ["label", "support", "predicted_count", "correct", "precision", "recall", "f1"]
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


base = read(BASE_METRICS)
candidate = read(CANDIDATE_METRICS)
base_labels = list(base["labels"])
candidate_labels = list(candidate["labels"])

base_records = normalized_records(base["test"]["predictions"])
candidate_full_records = normalized_records(candidate["test"]["predictions"])
candidate_shared_records = normalized_records(candidate["test_by_source"]["active_19_original_holdout"]["predictions"])

# Verify the comparison uses precisely the same 57 held-out source clips and targets.
base_by_source = {row["source"]: row for row in base_records}
candidate_by_source = {row["source"]: row for row in candidate_shared_records}
if len(base_by_source) != len(base_records) or set(base_by_source) != set(candidate_by_source):
    raise ValueError("Baseline and candidate original-19 test source clips are not identical")
if any(base_by_source[key]["true"] != candidate_by_source[key]["true"] for key in base_by_source):
    raise ValueError("Baseline and candidate original-19 test glosses do not match")

base_per_class = class_metrics(base_labels, base_records)
candidate_shared_per_class = class_metrics(base_labels, candidate_shared_records)
candidate_full_per_class = class_metrics(candidate_labels, candidate_full_records)

write_metrics(OUT / "production_19_per_class.csv", base_per_class)
write_metrics(OUT / "candidate_53_per_class.csv", candidate_full_per_class)
write_matrix(OUT / "production_19_confusion_matrix.csv", base_labels, base_records)
write_matrix(OUT / "candidate_53_confusion_matrix.csv", candidate_labels, candidate_full_records)
write_matrix(OUT / "candidate_on_same_19_test_confusion_matrix.csv", base_labels,
             candidate_shared_records, collapse_outside=True)

comparison = []
candidate_by_label = {row["label"]: row for row in candidate_shared_per_class}
for row in base_per_class:
    proposed = candidate_by_label[row["label"]]
    comparison.append({"label": row["label"], "support": row["support"],
                       "production_19_precision": row["precision"],
                       "production_19_recall": row["recall"], "production_19_f1": row["f1"],
                       "candidate_53_precision": proposed["precision"],
                       "candidate_53_recall": proposed["recall"], "candidate_53_f1": proposed["f1"]})
with (OUT / "same_19_clips_class_comparison.csv").open("w", newline="", encoding="utf-8-sig") as stream:
    writer = csv.DictWriter(stream, fieldnames=list(comparison[0]))
    writer.writeheader()
    writer.writerows(comparison)

summary = {
    "evaluation": "offline held-out clip evaluation only; not live camera accuracy",
    "same_clip_comparison": {
        "verified_identical_source_clips": len(base_records),
        "production_19": {key: base["test"].get(key) for key in ("correct", "clips", "accuracy", "macro_f1", "no_prediction")},
        "candidate_53_on_same_19_clips": candidate["test_by_source"]["active_19_original_holdout"],
        "production_confusion_columns": base_labels + [NO_PREDICTION],
        "candidate_confusion_extra_prediction_column": OTHER,
    },
    "candidate_53_full_test": {key: candidate["test"].get(key)
                                for key in ("correct", "clips", "accuracy", "macro_f1", "no_prediction")},
    "candidate_53_labels": candidate_labels,
    "unknown_gesture_rejection": "not evaluated; no negative/unknown gesture test set",
    "files": [
        "production_19_per_class.csv", "candidate_53_per_class.csv",
        "production_19_confusion_matrix.csv", "candidate_53_confusion_matrix.csv",
        "candidate_on_same_19_test_confusion_matrix.csv", "same_19_clips_class_comparison.csv",
    ],
}
(OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
print(f"Wrote class reports to {OUT}; verified {len(base_records)} identical production/candidate source clips.")
