"""Consent-gated Phase 4 experiments using validation-only model/threshold selection."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import shutil
import sys
import time
import warnings
from pathlib import Path

import numpy as np
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_recall_fscore_support
from sklearn.neural_network import MLPClassifier
from threadpoolctl import threadpool_limits

HERE = Path(__file__).resolve().parent
APP = HERE.parents[2]
OUT = HERE / "runs" / dt.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
SEED = 41
CONFIGS = [
    {"name": "mlp_w8_a01", "hidden": 8, "alpha": .1},
    {"name": "mlp_w8_a1", "hidden": 8, "alpha": 1.0},
    {"name": "mlp_w16_a1", "hidden": 16, "alpha": 1.0},
    {"name": "mlp_w16_a10", "hidden": 16, "alpha": 10.0},
]
sys.path.insert(0, str(APP))
from dual_isl_v1.pilot import FEATURES, PilotModel, SCHEMA, describe
from phase2 import extract as phase2_extract


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def softmax(values: np.ndarray, temperature: float = 1.) -> np.ndarray:
    logits = np.asarray(values, np.float64) / temperature
    logits -= logits.max(axis=-1, keepdims=True)
    exp = np.exp(np.clip(logits, -80, 80))
    return exp / exp.sum(axis=-1, keepdims=True)


def class_sample_weights(labels: list[str]) -> np.ndarray:
    values, counts = np.unique(labels, return_counts=True)
    weights = {label: len(labels) / (len(values) * count) for label, count in zip(values, counts)}
    result = np.asarray([weights[label] for label in labels], np.float32)
    return result / result.mean()


def read_video_features(row: dict, project: Path, cache_dir: Path) -> np.ndarray:
    video_path = Path(row["file_path"])
    if not video_path.is_absolute():
        video_path = APP / video_path
    expected = row.get("file_sha256")
    if expected and digest(video_path) != expected:
        raise ValueError(f"Source hash mismatch: {row['sample_id']}")
    phase3_cache = row.get("phase3_feature_cache")
    cache_path = APP / phase3_cache if phase3_cache else cache_dir / f"{expected or digest(video_path)}.npz"
    if cache_path.exists():
        with np.load(cache_path, allow_pickle=False) as z:
            arrays = [z[k] for k in ("times", "hands", "poses", "aspect")]
    else:
        arrays = list(phase2_extract.extract_video(video_path, project).values())
        cache_dir.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(cache_path, times=arrays[0], hands=arrays[1], poses=arrays[2], aspect=arrays[3])
    return np.stack([describe(*arrays, mirrored=m) for m in (False, True)])


def ensure_cache(rows: list[dict], project: Path) -> list[dict]:
    cache_dir = HERE / "landmark_cache"
    result = []
    for row in rows:
        item = dict(row)
        item["features"] = read_video_features(row, project, cache_dir)
        result.append(item)
    return result


def aggregate_scores(model: PilotModel, features: np.ndarray) -> np.ndarray:
    return model.scores(features).mean(axis=0)


def calibrate_temperature(model: PilotModel, validation: list[dict]) -> float:
    labels = list(model.labels)
    logits = np.stack([aggregate_scores(model, row["features"]) for row in validation])
    y = np.asarray([labels.index(row["label"]) for row in validation])
    best = (float("inf"), 1.)
    for temperature in (.25, .5, .75, 1., 1.5, 2., 4., 8.):
        probs = softmax(logits, temperature)
        loss = float(-np.log(np.clip(probs[np.arange(len(y)), y], 1e-12, 1.)).mean())
        if loss < best[0]:
            best = (loss, temperature)
    return float(best[1])


def top_margin(model: PilotModel, features: np.ndarray) -> float:
    values = aggregate_scores(model, features)
    top = np.partition(values, -2)[-2:]
    return float(top.max() - top.min())


def evaluate(model: PilotModel, rows: list[dict], labels: list[str], temperature: float) -> dict:
    truth, pred, confidence, margins, latency = [], [], [], [], []
    for row in rows:
        start = time.perf_counter_ns()
        scores = aggregate_scores(model, row["features"])
        latency.append((time.perf_counter_ns() - start) / 1e6)
        probs = softmax(scores, temperature)
        idx = int(scores.argmax())
        truth.append(row["label"])
        pred.append(model.labels[idx])
        confidence.append(float(probs[idx]))
        sorted_values = np.partition(scores, -2)[-2:]
        margins.append(float(sorted_values.max() - sorted_values.min()))
    matrix = confusion_matrix(truth, pred, labels=labels)
    precision, recall, f1, support = precision_recall_fscore_support(truth, pred, labels=labels, zero_division=0)
    per_class = {label: {"support": int(support[i]), "correct": int(matrix[i, i]),
                         "accuracy": float(matrix[i, i] / support[i]) if support[i] else None,
                         "precision": float(precision[i]), "recall": float(recall[i]), "f1": float(f1[i])}
                 for i, label in enumerate(labels)}
    correct = sum(t == p for t, p in zip(truth, pred))
    return {"count": len(rows), "correct": int(correct), "incorrect": len(rows)-correct,
            "accuracy": float(accuracy_score(truth, pred)) if truth else None,
            "macro_precision": float(precision_recall_fscore_support(truth, pred, labels=labels, average="macro", zero_division=0)[0]),
            "macro_recall": float(precision_recall_fscore_support(truth, pred, labels=labels, average="macro", zero_division=0)[1]),
            "macro_f1": float(f1_score(truth, pred, labels=labels, average="macro", zero_division=0)),
            "weighted_f1": float(f1_score(truth, pred, labels=labels, average="weighted", zero_division=0)),
            "per_class": per_class, "confusion_labels": labels, "confusion_matrix": matrix.tolist(),
            "predictions": [{"sample_id": r["sample_id"], "signer_id": r["signer_id"], "expected": t, "predicted": p,
                             "confidence_uncalibrated_model_calibrated_temperature": c, "top2_margin": m}
                            for r, t, p, c, m in zip(rows, truth, pred, confidence, margins)],
            "confidence_distribution": {"meaning": "softmax-normalized logits after validation-selected temperature; not a probability of correctness",
                                        "mean": float(np.mean(confidence)) if confidence else None,
                                        "median": float(np.median(confidence)) if confidence else None,
                                        "p10": float(np.percentile(confidence, 10)) if confidence else None,
                                        "p90": float(np.percentile(confidence, 90)) if confidence else None,
                                        "values": confidence},
            "inference_latency_ms": {"median": float(np.median(latency)) if latency else None,
                                      "p95": float(np.percentile(latency, 95)) if latency else None},
            "margins": margins}


def save_model(path: Path, estimator: MLPClassifier, labels: list[str], mean: np.ndarray, scale: np.ndarray) -> None:
    first, final = estimator.coefs_
    bias, intercept = estimator.intercepts_
    np.savez_compressed(path, schema=np.asarray(SCHEMA), labels=np.asarray(labels), mean=mean, scale=scale,
                        first=first.astype(np.float32), bias=bias.astype(np.float32),
                        final=final.astype(np.float32), intercept=intercept.astype(np.float32))


def train_one(config: dict, train_rows: list[dict], val_rows: list[dict], labels: list[str], manifest_hash: str,
              max_epochs: int, patience: int) -> tuple[Path, dict]:
    run_dir = OUT / config["name"]
    run_dir.mkdir(parents=True, exist_ok=False)
    base = np.concatenate([r["features"] for r in train_rows], axis=0)
    mean = base.mean(axis=0)
    scale = np.maximum(base.std(axis=0), .15)
    augmented = np.stack([describe(*r["video"], mirrored=mirror, trim=trim)
                          for r in train_rows for trim in (-.06, 0., .06, .12) for mirror in (False, True)])
    y = np.repeat([r["label"] for r in train_rows], 8)
    X = (augmented - mean) / scale
    weights = class_sample_weights(list(y))
    estimator = MLPClassifier(hidden_layer_sizes=(config["hidden"],), alpha=config["alpha"],
                              solver="adam", learning_rate_init=.001, batch_size=64,
                              max_iter=1, shuffle=True, random_state=SEED)
    history = []
    best_f1, best_epoch, stale = -1., 0, 0
    best_path = run_dir / "best_model.npz"
    for epoch in range(1, max_epochs + 1):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            if epoch == 1:
                estimator.partial_fit(X, y, classes=np.asarray(labels), sample_weight=weights)
            else:
                estimator.partial_fit(X, y, sample_weight=weights)
        val_metrics = evaluate(PilotModelFromEstimator(estimator, labels, mean, scale), val_rows, labels, 1.)
        score = val_metrics["macro_f1"]
        history.append({"epoch": epoch, "training_loss": float(estimator.loss_), "validation_macro_f1": score,
                        "validation_accuracy": val_metrics["accuracy"], "validation_macro_precision": val_metrics["macro_precision"],
                        "validation_macro_recall": val_metrics["macro_recall"]})
        if score > best_f1 + 1e-12:
            best_f1, best_epoch, stale = score, epoch, 0
            save_model(best_path, estimator, labels, mean, scale)
        else:
            stale += 1
        if stale >= patience:
            break
    with (run_dir / "training_history.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(history[0]))
        writer.writeheader(); writer.writerows(history)
    cfg = {**config, "seed": SEED, "optimizer": "Adam", "learning_rate": .001,
           "max_epochs": max_epochs, "early_stopping": {"metric": "validation macro F1", "patience": patience,
                                                         "best_epoch": best_epoch},
           "regularization": "MLP alpha L2 penalty", "dropout": "not used: exported PilotModel architecture has no dropout layer",
           "sample_weighting": "inverse class frequency normalized to mean 1; equals 1 for a balanced dataset",
           "augmentation": {"mirroring": [False, True], "trim_fraction": [-.06, 0., .06, .12]},
           "normalization": "training split mean/std, std floor 0.15", "dataset_manifest_sha256": manifest_hash,
           "random_seed": SEED, "label_order": labels}
    (run_dir / "config.json").write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    (run_dir / "label_mapping.json").write_text(json.dumps({"schema": 1, "labels": labels}, indent=2) + "\n", encoding="utf-8")
    (run_dir / "preprocessing.json").write_text(json.dumps({"schema": SCHEMA, "features": FEATURES, "steps": 16,
                 "hand_slots": 2, "channels": 132, "normalization": cfg["normalization"],
                 "feature_contract": "dual_isl_v1.pilot.describe", "inference_views": ["original", "mirrored"]}, indent=2) + "\n", encoding="utf-8")
    return best_path, {"run_dir": run_dir, "best_epoch": best_epoch, "best_validation_macro_f1": best_f1,
                       "history": history}


class PilotModelFromEstimator(PilotModel):
    def __init__(self, estimator, labels, mean, scale):
        self.labels = tuple(labels)
        self.mean, self.scale = mean, scale
        self.first, self.final = estimator.coefs_
        self.bias, self.intercept = estimator.intercepts_

    def scores(self, features):
        values = (features - self.mean) / self.scale
        return np.maximum(values @ self.first + self.bias, 0.) @ self.final + self.intercept


def rejection_threshold(model: PilotModel, known_val: list[dict], oov_val: list[dict]) -> dict:
    known = [top_margin(model, r["features"]) for r in known_val]
    unknown = [top_margin(model, r["features"]) for r in oov_val]
    if not known or not unknown:
        raise ValueError("Need known and OOV validation clips to calibrate rejection threshold")
    values = sorted(set([0., *known, *unknown]))
    best = None
    for threshold in values:
        false_reject = sum(v < threshold for v in known) / len(known)
        false_accept = sum(v >= threshold for v in unknown) / len(unknown)
        objective = (false_reject + false_accept, false_reject, threshold)
        if best is None or objective < best[0]:
            best = (objective, threshold, false_reject, false_accept)
    return {"threshold": float(best[1]), "validation_known_false_rejection_rate": float(best[2]),
            "validation_oov_false_acceptance_rate": float(best[3]), "validation_known_count": len(known),
            "validation_oov_count": len(unknown)}


def evaluate_rejection(model: PilotModel, threshold: dict, known_test: list[dict], oov_test: list[dict]) -> dict:
    t = threshold["threshold"]
    known_margins = [top_margin(model, r["features"]) for r in known_test]
    oov_margins = [top_margin(model, r["features"]) for r in oov_test]
    false_reject = sum(v < t for v in known_margins)
    false_accept = sum(v >= t for v in oov_margins)
    return {**threshold,
            "test_known_count": len(known_margins), "test_known_false_rejection_count": false_reject,
            "test_known_false_rejection_rate": false_reject / len(known_margins) if known_margins else None,
            "test_oov_count": len(oov_margins), "test_oov_false_accept_count": false_accept,
            "test_oov_false_acceptance_rate": false_accept / len(oov_margins) if oov_margins else None,
            "test_oov_rejection_count": len(oov_margins)-false_accept,
            "test_oov_rejection_rate": (len(oov_margins)-false_accept)/len(oov_margins) if oov_margins else None}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=HERE / "dataset_manifest.json")
    parser.add_argument("--project-dir", type=Path, required=True)
    parser.add_argument("--max-epochs", type=int, default=100)
    parser.add_argument("--patience", type=int, default=10)
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    manifest_hash = digest(args.manifest)
    eligible = [r for r in manifest["records"] if r.get("training_status") == "eligible"]
    if not eligible:
        status = {"status": "blocked_no_consent_verified_training_samples", "eligible_samples": 0,
                  "manifest_sha256": manifest_hash,
                  "message": "No new Phase 4 model was trained: no sample currently has verifiable consent evidence, reviewer-approved label, confirmed isolated-word timing, and valid video quality."}
        (HERE / "run_status.json").write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(status, indent=2))
        return
    signer_splits: dict[str, set[str]] = {}
    for row in eligible:
        signer_splits.setdefault(row["signer_id"], set()).add(row["split"])
    if any(len(v) != 1 for v in signer_splits.values()):
        raise ValueError("Signer leakage in eligible Phase 4 records")
    hashes = [r["file_sha256"] for r in eligible]
    if len(hashes) != len(set(hashes)):
        raise ValueError("Exact duplicate video hash in eligible Phase 4 records")
    labels = sorted({r["label"] for r in eligible if r["split"] == "train"})
    splits = {split: [r for r in eligible if r["split"] == split] for split in ("train", "validation", "test")}
    for label in labels:
        if any(not any(r["label"] == label for r in splits[s]) for s in splits):
            raise ValueError(f"Label lacks train/validation/test coverage: {label}")
    OUT.mkdir(parents=True, exist_ok=True)
    with threadpool_limits(limits=2):
        train_rows, val_rows, test_rows = [ensure_cache(splits[s], args.project_dir) for s in ("train", "validation", "test")]
        experiments = []
        for config in CONFIGS:
            path, result = train_one(config, train_rows, val_rows, labels, manifest_hash, args.max_epochs, args.patience)
            model = PilotModel(path)
            val_result = evaluate(model, val_rows, labels, 1.)
            experiments.append({"config": config, "path": path, **result, "validation": val_result})
        winner = max(experiments, key=lambda x: (x["validation"]["macro_f1"], x["validation"]["accuracy"]))

        # Test set is scored only after all model/epoch choices are frozen by validation.
        oov_val_rows = [r for r in manifest["records"] if r.get("role") == "oov_evaluation_only" and r.get("split") == "validation_oov" and r.get("quality_status") == "valid_unknown_probe"]
        oov_test_rows = [r for r in manifest["records"] if r.get("role") == "oov_evaluation_only" and r.get("split") == "test_oov" and r.get("quality_status") == "valid_unknown_probe"]
        oov_val_rows = ensure_cache(oov_val_rows, args.project_dir)
        oov_test_rows = ensure_cache(oov_test_rows, args.project_dir)
        results = []
        experiment_models = {}
        for item in experiments:
            model = PilotModel(item["path"])
            experiment_models[item["config"]["name"]] = model
            temperature = calibrate_temperature(model, val_rows)
            item["validation"] = evaluate(model, val_rows, labels, temperature)
            item["test"] = evaluate(model, test_rows, labels, temperature)
            threshold = rejection_threshold(model, val_rows, oov_val_rows)
            item["unknown_rejection"] = evaluate_rejection(model, threshold, test_rows, oov_test_rows)
            item["config"]["validation_selected_temperature"] = temperature
            run_dir = item["run_dir"]
            (run_dir / "validation_results.json").write_text(json.dumps(item["validation"], indent=2) + "\n", encoding="utf-8")
            (run_dir / "test_results.json").write_text(json.dumps(item["test"], indent=2) + "\n", encoding="utf-8")
            (run_dir / "rejection_results.json").write_text(json.dumps(item["unknown_rejection"], indent=2) + "\n", encoding="utf-8")
            with (run_dir / "per_class_metrics.csv").open("w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=["label", "support", "correct", "accuracy", "precision", "recall", "f1"])
                writer.writeheader()
                for label, stats in item["test"]["per_class"].items():
                    writer.writerow({"label": label, **stats})
            with (run_dir / "confusion_matrix.csv").open("w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f); writer.writerow(["expected/predicted", *labels])
                writer.writerows([[label, *row] for label, row in zip(labels, item["test"]["confusion_matrix"])])
            results.append({"name": item["config"]["name"], "validation_macro_f1": item["validation"]["macro_f1"],
                            "test_accuracy": item["test"]["accuracy"], "test_macro_f1": item["test"]["macro_f1"],
                            "model_sha256": digest(item["path"]), "unknown_rejection": item["unknown_rejection"]})
        baselines = {"production_19": APP / "phase2_daily_life" / "artifacts" / "expanded_pilot_model.npz",
                     "phase3_candidate_42": APP / "models" / "candidate_expanded" / "model.npz"}
        baseline_comparison = {}
        for baseline_name, baseline_path in baselines.items():
            baseline = PilotModel(baseline_path)
            common_labels = sorted(set(baseline.labels) & set(labels))
            common_rows = [r for r in test_rows if r["label"] in common_labels]
            common_val = [r for r in val_rows if r["label"] in common_labels]
            baseline_temperature = calibrate_temperature(baseline, common_val) if common_val else 1.
            baseline_metrics = evaluate(baseline, common_rows, common_labels, baseline_temperature) if common_rows else None
            baseline_comparison[baseline_name] = {"path": baseline_path.relative_to(APP).as_posix(),
                "sha256": digest(baseline_path), "common_labels": common_labels,
                "common_test_samples": len(common_rows), "temperature_from_common_validation": baseline_temperature,
                "test_metrics": baseline_metrics}
        # Compare new runs on a shared set that both current production and every new run can score.
        selected_model = experiment_models[winner["config"]["name"]]
        production = PilotModel(baselines["production_19"])
        phase3_model = PilotModel(baselines["phase3_candidate_42"])
        common_labels = sorted(set(labels) & set(production.labels) & set(phase3_model.labels))
        common_test = [r for r in test_rows if r["label"] in common_labels]
        common_validation = [r for r in val_rows if r["label"] in common_labels]
        common_temp = calibrate_temperature(selected_model, common_validation) if common_validation else 1.
        baseline_temp = calibrate_temperature(production, common_validation) if common_validation else 1.
        phase3_temp = calibrate_temperature(phase3_model, common_validation) if common_validation else 1.
        common_comparison = {"labels": common_labels, "samples": len(common_test),
            "new_candidate": evaluate(selected_model, common_test, common_labels, common_temp) if common_test else None,
            "production_19": evaluate(production, common_test, common_labels, baseline_temp) if common_test else None,
            "phase3_candidate_42": evaluate(phase3_model, common_test, common_labels, phase3_temp) if common_test else None}
        selector = {"schema": 1, "production_default": "production_19", "selection_policy": "manual approval only",
                    "candidate": {"name": winner["config"]["name"], "model_path": str(winner["path"].relative_to(APP)).replace("\\", "/"),
                                  "labels_path": str((winner["run_dir"] / "label_mapping.json").relative_to(APP)).replace("\\", "/"),
                                  "status": "research_candidate_requires_review"}}
        (HERE / "model_selection.json").write_text(json.dumps(selector, indent=2) + "\n", encoding="utf-8")
        selected_path = OUT / "selected_model.npz"
        shutil.copy2(winner["path"], selected_path)
        summary = {"status": "completed", "selected_by": "validation macro F1 then validation accuracy",
                   "seed": SEED, "manifest_sha256": manifest_hash, "experiments": results,
                   "baseline_comparisons": baseline_comparison, "common_production_comparison": common_comparison,
                   "selected_experiment": winner["config"]["name"], "production_default_unchanged": "production_19"}
        (HERE / "experiment_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
