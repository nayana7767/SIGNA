"""Recompute Phase 3 candidate confidence/latency without fitting or tuning on test data."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
APP = HERE.parents[2]
sys.path.insert(0, str(APP))
from dual_isl_v1.pilot import PilotModel, describe

MANIFEST = APP / "models" / "candidate_expanded" / "unified_dataset_manifest.json"
MODEL = APP / "models" / "candidate_expanded" / "model.npz"
REJECTION = APP / "models" / "candidate_expanded" / "rejection_config.json"
OUT = HERE / "existing_candidate_test_analysis.json"


def softmax(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, np.float64)
    x -= x.max()
    p = np.exp(np.clip(x, -80, 80))
    return p / p.sum()


def summarize(values: list[float]) -> dict:
    return {"count": len(values), "mean": float(np.mean(values)), "median": float(np.median(values)),
            "p10": float(np.percentile(values, 10)), "p90": float(np.percentile(values, 90)),
            "min": float(np.min(values)), "max": float(np.max(values))}


def features(row: dict) -> np.ndarray:
    with np.load(APP / row["cache_path"], allow_pickle=False) as z:
        args = [z[k] for k in ("times", "hands", "poses", "aspect")]
    return np.stack([describe(*args, mirrored=m) for m in (False, True)])


def evaluate(rows: list[dict], model: PilotModel, threshold: float) -> dict:
    confidences, margins, latencies, predictions = [], [], [], []
    for row in rows:
        x = features(row)
        start = time.perf_counter_ns()
        scores = model.scores(x).mean(axis=0)
        latencies.append((time.perf_counter_ns() - start) / 1e6)
        p = softmax(scores)
        pred = model.labels[int(scores.argmax())]
        confidence = float(p.max())
        order = np.partition(scores, -2)[-2:]
        margin = float(order.max() - order.min())
        predictions.append({"sample_id": row["sample_id"], "expected": row["label"], "predicted": pred,
                            "margin": margin, "top1_softmax_confidence_uncalibrated": confidence,
                            "rejected": margin < threshold})
        confidences.append(confidence); margins.append(margin)
    return {"count": len(rows), "correct": sum(p["expected"] == p["predicted"] for p in predictions),
            "accuracy": sum(p["expected"] == p["predicted"] for p in predictions) / len(rows) if rows else None,
            "false_rejection_count": sum(p["rejected"] for p in predictions),
            "false_rejection_rate": sum(p["rejected"] for p in predictions) / len(rows) if rows else None,
            "confidence_distribution": summarize(confidences) if confidences else None,
            "margin_distribution": summarize(margins) if margins else None,
            "inference_latency_ms": {"median": float(np.median(latencies)) if latencies else None,
                                      "p95": float(np.percentile(latencies, 95)) if latencies else None},
            "predictions": predictions}


def main() -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    threshold = json.loads(REJECTION.read_text(encoding="utf-8"))["threshold"]
    model = PilotModel(MODEL)
    known = [r for r in manifest["core_training_samples"] if r.get("split") == "test" and r.get("status") == "valid"]
    oov = [r for r in manifest["oov_probe_samples"] if r.get("split") == "test_oov" and r.get("status") == "valid_unknown_probe"]
    known_result = evaluate(known, model, threshold)
    oov_result = evaluate(oov, model, threshold)
    report = {"candidate": "existing Phase 3 42-label model", "no_training_performed": True,
              "test_data_used_for_tuning": False, "threshold_source": "existing validation-only rejection_config.json",
              "threshold": threshold, "known_test": known_result, "oov_test": oov_result,
              "oov_false_acceptance_count": len(oov)-sum(p["rejected"] for p in oov_result["predictions"]),
              "oov_false_acceptance_rate": (len(oov)-sum(p["rejected"] for p in oov_result["predictions"]))/len(oov) if oov else None,
              "confidence_note": "Softmax over raw classifier scores is an uncalibrated ranking statistic, not calibrated probability of correctness."}
    OUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"known_test_accuracy": known_result["accuracy"],
                      "known_false_rejection_rate": known_result["false_rejection_rate"],
                      "oov_false_acceptance_rate": report["oov_false_acceptance_rate"],
                      "known_confidence": known_result["confidence_distribution"],
                      "oov_confidence": oov_result["confidence_distribution"],
                      "latency": known_result["inference_latency_ms"]}, indent=2))


if __name__ == "__main__":
    main()
