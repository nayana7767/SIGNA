"""Train/evaluate a signer-split expansion while leaving the eight-class model untouched."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
from threadpoolctl import threadpool_limits

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'isl_core'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from phase2 import train as pilot_training
from dual_isl_v1.pilot import PilotModel


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def per_label(rows, labels):
    result = {}
    for label in labels:
        items = [row for row in rows if row["gloss"] == label]
        correct = sum(row.get("prediction") == label for row in items)
        result[label] = {"correct": correct, "clips": len(items),
                         "accuracy": correct / len(items) if items else None,
                         "predictions": [{"signer": row["signer"], "expected": label,
                                          "predicted": row.get("prediction"),
                                          "tracking_error": row.get("tracking_error")}
                                         for row in items]}
    return result


def run(manifest_path: Path, cache: Path, output: Path):
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    labels = sorted(manifest["labels"])
    rows = manifest["clips"]
    expected = {(signer, split, label)
                for split, signers in manifest["split_signers"].items()
                for signer in signers for label in labels}
    observed = {(row["signer"], row["split"], row["gloss"]) for row in rows}
    if len(rows) != len(expected) or observed != expected:
        raise ValueError("Expanded manifest is not a complete, balanced signer/class split")
    if len({row["sha256"] for row in rows}) != len(rows):
        raise ValueError("Expanded manifest contains duplicate source clips")

    # Reuse the exact eight-class feature extraction/trainer implementation,
    # with only its class list supplied for this separate training run.
    pilot_training.CLASSES = labels
    training = pilot_training.load_split(rows, cache, "train")
    validation = pilot_training.load_split(rows, cache, "validation")
    usable_by_label = {label: sum(row["gloss"] == label and row["features"] is not None for row in training)
                       for label in labels}
    if min(usable_by_label.values()) < 8:
        raise ValueError(f"Fewer than eight usable training clips for at least one label: {usable_by_label}")
    base = np.concatenate([row["features"] for row in training if row["features"] is not None])
    mean, scale = base.mean(axis=0), np.maximum(base.std(axis=0), .15)
    output.mkdir(parents=True, exist_ok=True)
    candidate_path = output / "candidate.npz"
    model_path = output / "expanded_pilot_model.npz"
    leaderboard = []
    skipped_candidates = []
    best = (-1., -1.)
    winner_name = None
    candidates = iter(pilot_training.train(training, mean, scale))
    while True:
        try:
            name, weights = next(candidates)
        except StopIteration:
            break
        except pilot_training.ConvergenceWarning as exc:
            skipped_candidates.append({"reason": "non-convergent MLP", "detail": str(exc)})
            print("Skipping an MLP candidate that did not converge; keeping the best converged candidate.", flush=True)
            break
        np.savez_compressed(candidate_path, schema=np.asarray(1), labels=np.asarray(labels),
                            mean=mean, scale=scale,
                            **{key: value.astype(np.float32) for key, value in weights.items()})
        candidate = PilotModel(candidate_path)
        stats = pilot_training.evaluate(candidate, validation)
        score = stats["accuracy"], stats["macro_f1"]
        leaderboard.append({"model": name, "accuracy": score[0], "macro_f1": score[1]})
        print(f"{name}: validation accuracy={score[0]:.4f}, macro-F1={score[1]:.4f}", flush=True)
        if score > best:
            best, winner_name = score, name
            model_path.write_bytes(candidate_path.read_bytes())
    candidate_path.unlink(missing_ok=True)
    if winner_name is None:
        raise RuntimeError("No candidate model was produced")

    winner = PilotModel(model_path)
    test_rows = pilot_training.load_split(rows, cache, "test")
    test = pilot_training.evaluate(winner, test_rows)
    validation_stats = pilot_training.evaluate(winner, validation)
    report = {
        "source": "ISL500/ISL-DATA signer clips (normalized subset plus pinned raw clips)",
        "manifest_sha256": digest(manifest_path), "model": winner_name,
        "model_sha256": digest(model_path), "feature_schema": 1,
        "training_script_sha256": digest(Path(__file__).resolve()),
        "sklearn": pilot_training.sklearn_version, "seed": pilot_training.SEED,
        "labels": labels, "chance_accuracy": 1 / len(labels),
        "split_signers": manifest["split_signers"],
        "clips_per_split": {split: sum(row["split"] == split for row in rows)
                            for split in manifest["split_signers"]},
        "training_usable_clips": sum(row["features"] is not None for row in training),
        "training_usable_per_label": usable_by_label,
        "validation": validation_stats, "validation_per_label": per_label(validation_stats["predictions"], labels),
        "selection": leaderboard, "skipped_candidates": skipped_candidates, "test": test,
        "test_per_label": per_label(test["predictions"], labels),
        "extraction": json.loads((cache / "extraction.json").read_text(encoding="utf-8")),
        "data_license_note": "ISL500 source is for research and academic use; see its dataset card.",
    }
    (output / "metrics.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"model": winner_name, "labels": labels, "test_correct": test["correct"],
                      "test_clips": test["clips"], "test_accuracy": test["accuracy"],
                      "test_macro_f1": test["macro_f1"],
                      "test_per_label": {label: {"correct": data["correct"], "clips": data["clips"]}
                                         for label, data in report["test_per_label"].items()}}, indent=2), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    base = Path(__file__).resolve().parent
    parser.add_argument("--manifest", type=Path, default=base / "data" / "manifest.json")
    parser.add_argument("--cache", type=Path, default=base / "cache")
    parser.add_argument("--output", type=Path, default=base / "artifacts")
    args = parser.parse_args()
    with threadpool_limits(limits=2):
        run(args.manifest.resolve(), args.cache.resolve(), args.output.resolve())


if __name__ == "__main__":
    main()
