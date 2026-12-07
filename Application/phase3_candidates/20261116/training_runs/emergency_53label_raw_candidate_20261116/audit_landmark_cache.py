from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / "data" / "manifest.json"
CACHE = HERE / "cache"


def main() -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    counts = defaultdict(Counter)
    label_rows = defaultdict(list)
    missing = []
    for row in manifest["clips"]:
        path = CACHE / row["signer"] / f"{row['sha256']}.npz"
        if not path.is_file():
            missing.append(row["path"])
            continue
        with np.load(path) as values:
            hands = values["hands"]
            poses = values["poses"]
            if hands.ndim != 2 or hands.shape[1] != 128 or poses.shape != (len(hands), 3):
                raise ValueError(f"Unexpected SIGNA feature schema in {path}")
            hand_frames = np.any(hands.reshape(-1, 2, 64)[:, :, 0] > 0, axis=1)
            pose_frames = poses[:, 2] > 0
        key = (row["gloss"], row["split"])
        counts[key]["clips"] += 1
        counts[key]["hand_frames"] += int(hand_frames.sum())
        counts[key]["sampled_frames"] += len(hand_frames)
        counts[key]["pose_frames"] += int(pose_frames.sum())
        counts[key]["clips_with_hands"] += int(hand_frames.any())
        counts[key]["clips_without_hands"] += int(not hand_frames.any())
        label_rows[row["gloss"]].append({
            "path": row["path"], "split": row["split"], "signer": row["signer"],
            "frames": len(hand_frames), "hand_frames": int(hand_frames.sum()),
            "pose_frames": int(pose_frames.sum()),
        })
    summary = {}
    for (label, split), counter in sorted(counts.items()):
        summary.setdefault(label, {})[split] = dict(counter)
    result = {
        "manifest_clips": len(manifest["clips"]),
        "cache_rows_found": sum(counter["clips"] for counter in counts.values()),
        "missing_cache_rows": missing,
        "source_archive_sha256": manifest["source_archive_sha256"],
        "per_label_split": summary,
        "per_label_rows": {label: rows for label, rows in sorted(label_rows.items())},
        "limitations": [
            "Hand and pose frame counts are from SIGNA's existing MediaPipe extraction pipeline on cropped source clips.",
            "Zero detected poses are expected for close hand crops and are not automatically treated as extraction failure.",
        ],
    }
    output = HERE / "landmark_quality.json"
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"manifest_clips": result["manifest_clips"],
                      "cache_rows_found": result["cache_rows_found"],
                      "missing_cache_rows": len(missing),
                      "per_label_split": summary,
                      "output": str(output)}, indent=2))


if __name__ == "__main__":
    main()
