"""Train/evaluate the isolated 42-label Phase 3 candidate; production is untouched."""
from __future__ import annotations

import csv
import hashlib
import json
import sys
import time
import warnings
from collections import Counter
from pathlib import Path

import numpy as np
from sklearn import __version__ as sklearn_version
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import RidgeClassifier
from sklearn.metrics import (accuracy_score, confusion_matrix, f1_score,
                             precision_recall_fscore_support)
from sklearn.neural_network import MLPClassifier
from threadpoolctl import threadpool_limits

HERE = Path(__file__).resolve().parent
APP = HERE.parents[1]
OUT = APP / "models" / "candidate_expanded"
sys.path.insert(0, str(APP))
from dual_isl_v1.pilot import FEATURES, PilotModel, SCHEMA, describe

SEED = 11
LABELS = sorted(set(json.loads((OUT / "unified_dataset_manifest.json").read_text(encoding="utf-8"))["target_labels"]))
ACTIVE = APP / "phase2_daily_life" / "artifacts" / "expanded_pilot_model.npz"
OLD53 = APP / "phase3_candidates" / "20261116" / "training_runs" / "emergency_53label_raw_candidate_20261116" / "candidate_model.npz"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def wilson(successes: int, total: int) -> list[float] | None:
    if total == 0:
        return None
    z = 1.959963984540054
    p = successes / total
    den = 1 + z * z / total
    center = (p + z * z / (2 * total)) / den
    half = z * ((p * (1 - p) / total + z * z / (4 * total * total)) ** .5) / den
    return [max(0., center - half), min(1., center + half)]


def load_rows(manifest: dict, split: str) -> list[dict]:
    rows = []
    for row in manifest["core_training_samples"]:
        if row["split"] != split or row.get("status") != "valid":
            continue
        path = APP / row["cache_path"]
        with np.load(path, allow_pickle=False) as z:
            video = [z[k] for k in ("times", "hands", "poses", "aspect")]
        feats = np.stack([describe(*video, mirrored=flip) for flip in (False, True)])
        rows.append({"label": row["label"], "signer_id": row["signer_id"], "sample_id": row["sample_id"],
                     "video": video, "features": feats, "cache_path": str(path)})
    return rows


def model_weights(estimator) -> dict[str, np.ndarray]:
    if isinstance(estimator, RidgeClassifier):
        return {"first": np.zeros((FEATURES, 0)), "bias": np.zeros(0),
                "final": estimator.coef_.T, "intercept": estimator.intercept_}
    first, final = estimator.coefs_
    bias, intercept = estimator.intercepts_
    return {"first": first, "bias": bias, "final": final, "intercept": intercept}


def scores(model: PilotModel, feats: np.ndarray) -> np.ndarray:
    return model.scores(feats).mean(axis=0)


def confidence_margin(model: PilotModel, feats: np.ndarray) -> float:
    s = scores(model, feats)
    top = np.partition(s, -2)[-2:]
    return float(top.max() - top.min())


def evaluate(model: PilotModel, rows: list[dict], labels: list[str]) -> dict:
    truth, pred, margins, latency_ms = [], [], [], []
    for row in rows:
        start = time.perf_counter_ns()
        s = scores(model, row["features"])
        latency_ms.append((time.perf_counter_ns() - start) / 1e6)
        truth.append(row["label"])
        pred.append(model.labels[int(s.argmax())])
        sorted_scores = np.partition(s, -2)[-2:]
        margins.append(float(sorted_scores.max() - sorted_scores.min()))
    cm = confusion_matrix(truth, pred, labels=labels)
    precision, recall, f1, support = precision_recall_fscore_support(truth, pred, labels=labels, zero_division=0)
    correct = int(sum(a == b for a, b in zip(truth, pred)))
    per_class = {label: {"support": int(support[i]), "correct": int(cm[i, i]),
                         "accuracy": float(cm[i, i] / support[i]) if support[i] else None,
                         "precision": float(precision[i]), "recall": float(recall[i]), "f1": float(f1[i])}
                 for i, label in enumerate(labels)}
    return {"count": len(rows), "correct": correct,
            "accuracy": float(accuracy_score(truth, pred)) if truth else None,
            "accuracy_wilson_95": wilson(correct, len(rows)),
            "macro_f1": float(f1_score(truth, pred, labels=labels, average="macro", zero_division=0)) if truth else None,
            "weighted_f1": float(f1_score(truth, pred, labels=labels, average="weighted", zero_division=0)) if truth else None,
            "per_class": per_class, "confusion_matrix": cm.tolist(), "confusion_labels": labels,
            "predictions": [{"sample_id": r["sample_id"], "signer_id": r["signer_id"], "expected": t,
                             "predicted": p, "top2_margin": m}
                            for r, t, p, m in zip(rows, truth, pred, margins)],
            "inference_latency_ms": {"median": float(np.median(latency_ms)) if latency_ms else None,
                                      "p95": float(np.percentile(latency_ms, 95)) if latency_ms else None},
            "margins": margins}


def score_existing_model(path: Path, rows: list[dict], labels: list[str]) -> dict:
    model = PilotModel(path)
    filtered = [r for r in rows if r["label"] in model.labels]
    result = evaluate(model, filtered, list(model.labels))
    return {"path": path.relative_to(APP).as_posix(), "sha256": sha256(path), "labels": len(model.labels),
            "common_evaluation_samples": len(filtered), "metrics": result}


def main() -> None:
    manifest_path = OUT / "unified_dataset_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    labels = sorted(manifest["target_labels"])
    valid = [r for r in manifest["core_training_samples"] if r.get("status") == "valid"]
    classes = sorted({r["label"] for r in valid})
    if len(labels) != 100 or len(classes) < 2:
        raise ValueError(f"Expected registered 100-word vocabulary and at least two valid classes; got {len(labels)}, {len(classes)}")
    if set(r["split"] for r in valid) != {"train", "validation", "test"}:
        raise ValueError("All train/validation/test signer splits must be represented")
    signer_split: dict[str, set[str]] = {}
    for r in valid:
        signer_split.setdefault(r["signer_id"], set()).add(r["split"])
    if any(len(v) != 1 for v in signer_split.values()):
        raise ValueError("Signer leakage detected between splits")
    if len({r["source_video_sha256"] for r in valid}) != len(valid):
        raise ValueError("Duplicate video SHA-256 in training candidate")
    class_counts = {label: {split: sum(r["label"] == label and r["split"] == split for r in valid)
                            for split in ("train", "validation", "test")} for label in classes}
    if any(counts["train"] < 5 or counts["validation"] < 1 or counts["test"] < 1
           for counts in class_counts.values()):
        raise ValueError(f"At least one class lacks adequate train/validation/test support: {class_counts}")

    train_rows = load_rows(manifest, "train")
    val_rows = load_rows(manifest, "validation")
    test_rows = load_rows(manifest, "test")
    if any(row["label"] not in classes for row in train_rows + val_rows + test_rows):
        raise ValueError("Unexpected label in extracted rows")

    # Fit normalization exclusively to the unaugmented training split.
    train_base = np.concatenate([r["features"] for r in train_rows], axis=0)
    mean = train_base.mean(axis=0)
    scale = np.maximum(train_base.std(axis=0), .15)
    augmented = np.stack([
        describe(*r["video"], mirrored=mirror, trim=trim)
        for r in train_rows
        for trim in (-.06, 0., .06, .12)
        for mirror in (False, True)
    ])
    y = np.repeat([r["label"] for r in train_rows], 8)
    X = (augmented - mean) / scale

    candidates = []
    configs = [("ridge", alpha) for alpha in (10., 100., 1000.)] + [("mlp32", alpha) for alpha in (.1, 1., 10.)]
    best_key = (-1., -1.)
    best = None
    for kind, alpha in configs:
        if kind == "ridge":
            estimator = RidgeClassifier(alpha=alpha).fit(X, y)
            architecture = f"RidgeClassifier alpha={alpha:g}"
        else:
            estimator = MLPClassifier(hidden_layer_sizes=(32,), alpha=alpha, max_iter=450,
                                      random_state=SEED, solver="lbfgs")
            with warnings.catch_warnings():
                warnings.simplefilter("error", ConvergenceWarning)
                try:
                    estimator.fit(X, y)
                except ConvergenceWarning as exc:
                    architecture = f"MLP hidden=32 alpha={alpha:g}"
                    candidates.append({"architecture": architecture, "status": "skipped_nonconverged", "reason": str(exc).splitlines()[0]})
                    print(f"{architecture}: skipped because it did not converge", flush=True)
                    continue
            architecture = f"MLP hidden=32 alpha={alpha:g}"
        tmp = OUT / "selection_tmp.npz"
        np.savez_compressed(tmp, schema=np.asarray(SCHEMA), labels=np.asarray(classes), mean=mean, scale=scale,
                            **{k: np.asarray(v, np.float32) for k, v in model_weights(estimator).items()})
        candidate = PilotModel(tmp)
        stats = evaluate(candidate, val_rows, classes)
        key = (stats["accuracy"], stats["macro_f1"])
        candidates.append({"architecture": architecture, "validation_accuracy": key[0], "validation_macro_f1": key[1]})
        print(f"{architecture}: validation accuracy={key[0]:.4f}; macro-F1={key[1]:.4f}", flush=True)
        if key > best_key:
            best_key, best = key, (architecture, model_weights(estimator))
    (OUT / "selection_tmp.npz").unlink(missing_ok=True)
    assert best is not None
    model_path = OUT / "model.npz"
    np.savez_compressed(model_path, schema=np.asarray(SCHEMA), labels=np.asarray(classes), mean=mean, scale=scale,
                        **{k: np.asarray(v, np.float32) for k, v in best[1].items()})
    model = PilotModel(model_path)

    # Test scores are computed only after architecture selection and threshold calibration are fixed.
    train_eval_rows = load_rows(manifest, "train")
    train_stats = evaluate(model, train_eval_rows, classes)
    val_stats = evaluate(model, val_rows, classes)
    test_stats = evaluate(model, test_rows, classes)

    # Calibrate a single conservative margin threshold from known validation and separate OOV validation signers.
    oov_val = []
    for row in manifest["oov_probe_samples"]:
        if row.get("split") != "validation_oov" or row.get("status") != "valid_unknown_probe":
            continue
        with np.load(APP / row["cache_path"], allow_pickle=False) as z:
            video = [z[k] for k in ("times", "hands", "poses", "aspect")]
        feat = np.stack([describe(*video, mirrored=f) for f in (False, True)])
        oov_val.append({"label": row["label"], "signer_id": row["signer_id"], "sample_id": row["sample_id"], "features": feat})
    known_margins = val_stats["margins"]
    unknown_margins = [confidence_margin(model, r["features"]) for r in oov_val]
    if not known_margins or not unknown_margins:
        raise ValueError("Cannot calibrate unknown rejection without known and OOV validation samples")
    threshold_candidates = sorted(set([0., *known_margins, *unknown_margins]))
    best_threshold, best_obj = None, (-1., -1.)
    for threshold in threshold_candidates:
        known_accept = sum(m >= threshold for m in known_margins) / len(known_margins)
        oov_reject = sum(m < threshold for m in unknown_margins) / len(unknown_margins)
        objective = (.5 * known_accept + .5 * oov_reject, oov_reject)
        if objective > best_obj:
            best_obj, best_threshold = objective, threshold
    assert best_threshold is not None
    # Held-out known and OOV test signers are used once for final rejection evaluation.
    known_accept = [m >= best_threshold for m in test_stats["margins"]]
    oov_test = []
    for row in manifest["oov_probe_samples"]:
        if row.get("split") != "test_oov" or row.get("status") != "valid_unknown_probe":
            continue
        with np.load(APP / row["cache_path"], allow_pickle=False) as z:
            video = [z[k] for k in ("times", "hands", "poses", "aspect")]
        feat = np.stack([describe(*video, mirrored=f) for f in (False, True)])
        m = confidence_margin(model, feat)
        s = scores(model, feat)
        oov_test.append({"sample_id": row["sample_id"], "label": row["label"], "signer_id": row["signer_id"],
                         "top1": model.labels[int(s.argmax())], "margin": m, "rejected": m < best_threshold})
    rejection = {"method": "top-two raw score margin; reject below validation-selected threshold",
                 "threshold": float(best_threshold), "validation_known_acceptance": float(sum(m >= best_threshold for m in known_margins) / len(known_margins)),
                 "validation_oov_rejection": float(sum(m < best_threshold for m in unknown_margins) / len(unknown_margins)),
                 "validation_known_count": len(known_margins), "validation_oov_count": len(unknown_margins),
                 "test_known_count": len(known_accept), "test_known_coverage": float(sum(known_accept) / len(known_accept)),
                 "test_known_selective_accuracy": float(sum(ok and row["expected"] == row["predicted"] for ok, row in zip(known_accept, test_stats["predictions"])) / max(1, sum(known_accept))),
                 "test_oov_count": len(oov_test), "test_oov_rejection": float(sum(x["rejected"] for x in oov_test) / len(oov_test)) if oov_test else None,
                 "test_oov_predictions": oov_test,
                 "limitations": "Finite ISL500 held-out signs outside this vocabulary; does not establish rejection of arbitrary gestures, nonsigns, or other datasets."}

    # Common held-out evaluation: the 57 original 19-class signer-independent clips.
    common19 = [r for r in test_rows if r["label"] in PilotModel(ACTIVE).labels]
    common_labels = list(PilotModel(ACTIVE).labels)
    common_expanded = evaluate(model, common19, common_labels)
    base19_result = score_existing_model(ACTIVE, common19, common_labels)
    old53_result = score_existing_model(OLD53, common19, common_labels)
    candidate_common = {"path": model_path.relative_to(APP).as_posix(), "sha256": sha256(model_path),
                        "labels": len(model.labels), "common_evaluation_samples": len(common19), "metrics": common_expanded}

    # Save actual per-class and confusion tables for final model test results.
    with (OUT / "per_class_metrics.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["label", "support", "correct", "accuracy", "precision", "recall", "f1"])
        writer.writeheader()
        for label, row in test_stats["per_class"].items():
            writer.writerow({"label": label, **row})
    with (OUT / "confusion_matrix.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["expected\\predicted", *classes])
        writer.writerows([[label, *values] for label, values in zip(classes, test_stats["confusion_matrix"])])

    core_by_label = {label: {split: sum(r["label"] == label and r["split"] == split and r.get("status") == "valid"
                                        for r in manifest["core_training_samples"])
                             for split in ("train", "validation", "test")}
                     for label in labels}
    pending_by_label = {label: sum(r.get("label") == label for r in manifest["pending_samples"]) for label in labels}
    invalid_by_label = {label: sum(r.get("label") == label and r.get("status") == "invalid"
                                   for r in manifest["core_training_samples"]) for label in labels}
    eligible = [label for label in labels if sum(core_by_label[label].values()) > 0]
    readiness = [{"label": label, "valid_videos": sum(core_by_label[label].values()),
                  "unique_signers": len({r["signer_id"] for r in valid if r["label"] == label}),
                  "training_videos": core_by_label[label]["train"], "validation_videos": core_by_label[label]["validation"],
                  "test_videos": core_by_label[label]["test"], "pending_samples": pending_by_label[label],
                  "invalid_samples": invalid_by_label[label],
                  "training_readiness": "ready for research candidate" if label in eligible else "not ready: no valid isolated signer-split video"}
                 for label in labels]

    train_config = {"seed": SEED, "python": sys.version.split()[0], "numpy": np.__version__, "sklearn": sklearn_version,
                    "selected_architecture": best[0], "candidate_search": candidates,
                    "data_augmentation": {"mirroring": [False, True], "temporal_trim_fraction": [-.06, 0., .06, .12]},
                    "normalization": "mean/std on unaugmented training signer features; std floor=0.15",
                    "class_imbalance": "balanced manifest; no reweighting used",
                    "split_signers": manifest["split_signers"], "manifest_sha256": sha256(manifest_path),
                    "manifest_schema": manifest["schema"], "classes": classes}
    (OUT / "label_mapping.json").write_text(json.dumps({"schema": 1, "labels": model.labels}, indent=2) + "\n", encoding="utf-8")
    (OUT / "preprocessing.json").write_text(json.dumps({"schema": SCHEMA, "features": FEATURES, "steps": 16,
                 "hand_slots": 2, "channels": 132, "sequence_sampling": "16 equally spaced points between first/last tracked hand frames",
                 "normalization": "wrist-relative palm-normalized hand landmarks plus shoulder-relative wrists; pose shoulder anchoring",
                 "missing_hands": "zero feature values masked by hand presence; reject if too few hand frames",
                 "inference_views": ["original", "mirrored"]}, indent=2) + "\n", encoding="utf-8")
    (OUT / "training_config.json").write_text(json.dumps(train_config, indent=2) + "\n", encoding="utf-8")
    (OUT / "rejection_config.json").write_text(json.dumps(rejection, indent=2) + "\n", encoding="utf-8")
    (OUT / "label_readiness.json").write_text(json.dumps(readiness, indent=2) + "\n", encoding="utf-8")
    metrics = {"registered_labels": len(labels), "candidate_trained_labels": len(classes), "labels_with_valid_samples": len(eligible),
               "missing_target_labels": sorted(set(labels) - set(eligible)), "valid_clip_counts": {k: sum(r["split"] == k for r in valid) for k in ("train", "validation", "test")},
               "unique_signers": len({r["signer_id"] for r in valid}), "class_counts": class_counts,
               "train": train_stats, "validation": val_stats, "test": test_stats, "rejection": rejection,
               "common_19_word_test": {"candidate_expanded_42": candidate_common, "production_19": base19_result,
                                       "previous_53_candidate": old53_result},
               "candidate_model_sha256": sha256(model_path), "manifest_sha256": sha256(manifest_path),
               "extraction": manifest.get("extraction_summary"), "readiness_by_label": readiness}
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    selector = {"schema": 1, "production_default": "production_19", "selection_policy": "manual approval required; never auto-switch",
                "models": {"production_19": {"path": "phase2_daily_life/artifacts/expanded_pilot_model.npz", "status": "active", "labels": 19},
                           "candidate_expanded_42": {"path": "models/candidate_expanded/model.npz", "status": "research_candidate_not_approved",
                                                      "labels": len(classes), "sha256": sha256(model_path),
                                                      "selection_metrics": "models/candidate_expanded/metrics.json"}}}
    (APP / "models" / "model_selection.json").write_text(json.dumps(selector, indent=2) + "\n", encoding="utf-8")
    make_report(metrics, manifest, readiness, selector, best[0])
    print(json.dumps({"labels": len(classes), "train": train_stats["accuracy"], "validation": val_stats["accuracy"],
                      "test": test_stats["accuracy"], "macro_f1": test_stats["macro_f1"], "rejection": rejection,
                      "common19": {k: v["metrics"]["accuracy"] for k, v in metrics["common_19_word_test"].items()}}, indent=2), flush=True)


def make_report(metrics: dict, manifest: dict, readiness: list[dict], selector: dict, architecture: str) -> None:
    def pct(v):
        return "n/a" if v is None else f"{100*v:.1f}%"
    def report_class_table() -> str:
        header = "| Word | Valid videos | Signers | Train / validation / test | Pending | Invalid | Readiness |\n|---|---:|---:|---:|---:|---:|---|"
        rows = [header]
        for item in readiness:
            rows.append(f"| {item['label']} | {item['valid_videos']} | {item['unique_signers']} | "
                        f"{item['training_videos']} / {item['validation_videos']} / {item['test_videos']} | "
                        f"{item['pending_samples']} | {item['invalid_samples']} | {item['training_readiness']} |")
        return "\n".join(rows)
    test = metrics["test"]
    common = metrics["common_19_word_test"]
    pending_sources = Counter(row.get("source", "unknown") for row in manifest["pending_samples"])
    missing = ", ".join(metrics["missing_target_labels"]) or "None"
    lines = ["# SIGNA Phase 3 Expanded Model Training Report", "",
             "Generated from the versioned dataset manifest and saved model artifacts. Production inference remains on the existing 19-label model.", "",
             "## Summary", "", f"- Registered target labels: {metrics['registered_labels']}.",
             f"- Labels with valid training, validation and test data: {metrics['labels_with_valid_samples']}.",
             f"- Labels trained: {metrics['candidate_trained_labels']}.", f"- Missing labels: {len(metrics['missing_target_labels'])} — {missing}.",
             f"- Selected architecture: {architecture} (seed {SEED}).", f"- Manifest SHA-256: `{metrics['manifest_sha256']}`.",
             f"- Extraction records: {metrics.get('extraction', {}).get('records', 'n/a')}; valid {metrics.get('extraction', {}).get('valid', 'n/a')}; invalid {metrics.get('extraction', {}).get('invalid', 'n/a')}.",
             "- The 42-word model is a separate research candidate. It is not automatically selected by the application.", "",
             "## Evaluation", "", "All target classes use signer-disjoint splits. Training metrics are not test metrics.", "",
             f"| Split | Clips | Correct | Accuracy | Macro F1 | Weighted F1 |", "|---|---:|---:|---:|---:|---:|",
             f"| Training (unaugmented clips) | {metrics['train']['count']} | {metrics['train']['correct']} | {pct(metrics['train']['accuracy'])} | {pct(metrics['train']['macro_f1'])} | {pct(metrics['train']['weighted_f1'])} |",
             f"| Validation | {metrics['validation']['count']} | {metrics['validation']['correct']} | {pct(metrics['validation']['accuracy'])} | {pct(metrics['validation']['macro_f1'])} | {pct(metrics['validation']['weighted_f1'])} |",
             f"| Held-out test | {test['count']} | {test['correct']} | {pct(test['accuracy'])} (95% Wilson CI {pct(test['accuracy_wilson_95'][0])}–{pct(test['accuracy_wilson_95'][1])}) | {pct(test['macro_f1'])} | {pct(test['weighted_f1'])} |",
             f"- Inference latency on held-out feature arrays: median {test['inference_latency_ms']['median']:.4f} ms, p95 {test['inference_latency_ms']['p95']:.4f} ms; this excludes video decoding and MediaPipe extraction.",
             "- Confusion matrix: `models/candidate_expanded/confusion_matrix.csv`; per-class precision/recall/F1/support: `models/candidate_expanded/per_class_metrics.csv`.", "",
             "### Common 19-word held-out test set", "", f"All models are scored on the same {common['candidate_expanded_42']['common_evaluation_samples']} held-out clips from three signers for the original 19 labels; any invalid source clip is excluded identically from every model.", "",
             "| Model | Accuracy | Macro F1 |", "|---|---:|---:|"]
    for name, row in common.items():
        lines.append(f"| {name} | {pct(row['metrics']['accuracy'])} | {pct(row['metrics']['macro_f1'])} |")
    rej = metrics["rejection"]
    lines += ["", "## Unknown-sign rejection", "", f"Validation-selected top-two score-margin threshold: `{rej['threshold']:.6g}`.",
              f"- Known validation acceptance: {pct(rej['validation_known_acceptance'])} ({rej['validation_known_count']} samples).",
              f"- Out-of-vocabulary validation rejection: {pct(rej['validation_oov_rejection'])} ({rej['validation_oov_count']} samples).",
              f"- Known held-out test coverage: {pct(rej['test_known_coverage'])}; selective accuracy among accepted known test clips: {pct(rej['test_known_selective_accuracy'])}.",
              f"- Held-out OOV sign rejection: {pct(rej['test_oov_rejection'])} ({rej['test_oov_count']} samples from unseen signer groups).",
              f"- Limitation: {rej['limitations']}", "",
              "## Per-word availability and readiness", "", "The 100 target words are registered exactly as in `vocabulary/manifests/target_words.csv`. Pending entries are inventory records excluded from training until their annotation, signer, video/sequence, consent and split requirements are established.", "",
              report_class_table(), "", "## Dataset and reproducibility", "",
              f"- Core target clips: {len(manifest['core_training_samples'])} inventoried from the pinned ISL500 revision `{manifest['source_revision']}`; each source video SHA-256 is recorded in the unified manifest.",
              f"- OOV probes: {len(manifest['oov_probe_samples'])} videos across validation and held-out signer groups, separately listed and never used to fit class weights.",
              f"- Additional inventories: {manifest['source_inventory_notes']['vocabulary_registry_rows']} vocabulary registry rows; {manifest['source_inventory_notes']['pending_local_source_records']} pending local-source records; {manifest['source_inventory_notes']['include_pose_sequences_pending']} INCLUDE pose-sequence records and {manifest['source_inventory_notes']['include_metadata_rows_inventory_only']} INCLUDE metadata inventory rows remain non-training evidence.",
              "- Pending-source records: " + "; ".join(f"{source} {count}" for source, count in sorted(pending_sources.items())) + ".",
              "- Exclusion reasons include ISL-CSLTR still images without sequence timing/signer IDs; Amrita signer IDs inferred from filenames; Emergency ISL gloss/participant mapping awaiting review; ISLRTC clips without verified signer splits; and INCLUDE sequences/metadata without the required validated isolated-word signer split.",
              f"- FDMSE-ISL: {manifest['source_inventory_notes']['fdmse_isl']['samples']} samples imported; {manifest['source_inventory_notes']['fdmse_isl']['status']}. New recordings: {manifest['source_inventory_notes']['new_signer_recordings']['samples']}; {manifest['source_inventory_notes']['new_signer_recordings']['status']}.",
              "- Existing verified landmark caches were reused for 19 + 23 words. Their extraction metadata is retained per sample; sampling, MediaPipe feature contract, normalization, augmentation and model architecture match the existing Phase 2 pipeline.",
              "- Still images, unsegmented sentence videos, unverified signer IDs and unapproved sources are not treated as isolated-word training clips. FDMSE-ISL remains unavailable pending research access approval; no new 15-signer recordings were provided.",
              "- License note: the ISL500 dataset card limits use to research/academic work; the local manifests do not contain signer-consent provenance or fluent-signer semantic review.",
              "- Unrelated nonsign hand movements: not tested because no labeled nonsign recording set was supplied. The OOV evaluation covers only the 10 held-out ISL500 signs listed in the unified manifest.",
              "- Dataset manifest: `models/candidate_expanded/unified_dataset_manifest.json`; extraction details: `models/candidate_expanded/extraction_summary.json`; training/evaluation settings: `models/candidate_expanded/training_config.json`.", "",
              "## Selection and deployment", "", f"`models/model_selection.json` keeps `{selector['production_default']}` as production default. The candidate is marked `research_candidate_not_approved`; no web app settings or production inference code were changed.",
              "If reviewers approve it after reviewing the complete test report, the existing app model setting can be deliberately changed to `models/candidate_expanded/model.npz`, and `model_labels` must be updated from `models/candidate_expanded/label_mapping.json`. Do not switch automatically.", "",
              "## Limitations and next steps", "", "- 58 target labels have no valid signer-disjoint isolated video samples in the approved current dataset inventory; training them is not supported by current evidence.",
              "- The held-out test split contains only three target-data signers; accuracy confidence intervals are clip-level Wilson intervals and do not capture signer-to-signer variability.",
              "- Candidate recognition accuracy does not establish production robustness, continuous sentence segmentation, clinical reliability, or universal rejection of unknown motion.",
              "- Obtain approved, consented, signer-labeled isolated recordings for missing words; seek fluent ISL reviewer annotation; collect more independent signers; repeat signer-disjoint evaluation before deployment.", ""]
    (APP / "EXPANDED_MODEL_TRAINING_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    with threadpool_limits(limits=2):
        main()
