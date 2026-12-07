"""Flag near-identical normalized landmark sequences for review; never auto-delete."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
APP = HERE.parents[2]
OUT = HERE / "near_duplicate_review.json"
sys.path.insert(0, str(APP))
from dual_isl_v1.pilot import describe


def main() -> None:
    manifest = json.loads((HERE / "dataset_manifest.json").read_text(encoding="utf-8"))
    rows = [r for r in manifest["records"] if r.get("role") == "target_sample"
            and r.get("quality_status") == "valid" and r.get("phase3_feature_cache")]
    kept, vectors, unreadable = [], [], []
    for i, row in enumerate(rows, 1):
        cache = APP / row["phase3_feature_cache"]
        try:
            with np.load(cache, allow_pickle=False) as z:
                feature = describe(z["times"], z["hands"], z["poses"], float(z["aspect"]), mirrored=False)
            norm = float(np.linalg.norm(feature))
            if not np.isfinite(norm) or norm == 0:
                raise ValueError("invalid feature norm")
            vectors.append(feature / norm)
            kept.append(row)
        except Exception as exc:
            unreadable.append({"sample_id": row["sample_id"], "reason": f"{type(exc).__name__}: {exc}"})
        if i % 100 == 0:
            print(f"Near-duplicate landmark signatures: {i}/{len(rows)}", flush=True)
    if vectors:
        matrix = np.stack(vectors)
        similarities = matrix @ matrix.T
        near = []
        # Require almost identical whole-sequence normalized features. Report candidates only.
        for i in range(len(kept)):
            for j in range(i + 1, len(kept)):
                similarity = float(similarities[i, j])
                if similarity >= .9999:
                    near.append({"sample_id_a": kept[i]["sample_id"], "sample_id_b": kept[j]["sample_id"],
                                 "label_a": kept[i]["label"], "label_b": kept[j]["label"],
                                 "signer_a": kept[i]["signer_id"], "signer_b": kept[j]["signer_id"],
                                 "cosine_similarity": similarity, "review_status": "human_review_required"})
    else:
        near = []
    result = {"method": "cosine similarity on the existing 2,376-value normalized landmark feature; candidate threshold >=0.9999",
              "clips_scanned": len(rows), "fingerprints_created": len(vectors), "unreadable_caches": unreadable,
              "near_duplicate_candidates": near,
              "note": "Feature similarity is a heuristic and may flag visually/gesturally similar signs; candidates require manual video review. Nothing was deleted or excluded based on this screen."}
    OUT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"clips_scanned": len(rows), "near_duplicate_candidates": len(near),
                      "unreadable": len(unreadable), "output": str(OUT)}, indent=2))


if __name__ == "__main__":
    main()
