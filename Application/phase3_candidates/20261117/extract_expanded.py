"""Extract consistent MediaPipe caches for candidate and OOV videos."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parents[1]
MODEL_DIR = APP / "models" / "candidate_expanded"
CACHE = MODEL_DIR / "landmark_cache"
sys.path.insert(0, str(APP))
from dual_isl_v1.pilot import describe
from phase2 import extract as phase2_extract


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def source_path(row: dict) -> Path:
    if row.get("role") == "out_of_target_vocabulary_unknown_probe":
        return HERE / "data" / "oov" / row["path"]
    return APP / row["source_video_path"]


def cache_path(row: dict) -> Path:
    key = row.get("sha256") or row.get("source_video_sha256")
    return CACHE / row["signer_id"] / f"{key}.npz"


def _extract_job(job: tuple[dict, str, str, str]) -> dict:
    row, video_name, project_name, cache_name = job
    import numpy as np

    video = Path(video_name)
    target = Path(cache_name)
    expected_hash = row.get("sha256") or row.get("source_video_sha256")
    expected_bytes = int(row.get("bytes") or row.get("source_video_bytes") or -1)
    if not video.is_file():
        return {"sample_id": row["sample_id"], "status": "invalid", "reason": f"missing video: {video}"}
    if expected_bytes >= 0 and video.stat().st_size != expected_bytes:
        return {"sample_id": row["sample_id"], "status": "invalid", "reason": "source byte-size mismatch"}
    if digest(video) != expected_hash:
        return {"sample_id": row["sample_id"], "status": "invalid", "reason": "source SHA-256 mismatch"}
    try:
        if target.is_file():
            with np.load(target, allow_pickle=False) as z:
                values = {key: z[key] for key in ("times", "hands", "poses", "aspect")}
        else:
            values = phase2_extract.extract_video(video, Path(project_name))
            target.parent.mkdir(parents=True, exist_ok=True)
            part = target.with_suffix(".part.npz")
            np.savez_compressed(part, **values)
            part.replace(target)
        times, hands, poses = values["times"], values["hands"], values["poses"]
        if (times.ndim != 1 or hands.shape not in {(len(times), 128), (len(times), 2, 64)} or poses.shape != (len(times), 3)
                or len(times) < 5 or not np.isfinite(times).all() or not np.isfinite(hands).all()
                or not np.isfinite(poses).all() or not np.isfinite(values["aspect"]).all()
                or np.any(np.diff(times) <= 0)):
            return {"sample_id": row["sample_id"], "status": "invalid", "reason": "malformed/non-finite MediaPipe cache"}
        # Use the exact live PilotModel feature contract as the training-readiness check.
        feature_views = [describe(times, hands, poses, float(values["aspect"]), mirrored=m) for m in (False, True)]
        if any(f.shape != (2376,) or not np.isfinite(f).all() for f in feature_views):
            return {"sample_id": row["sample_id"], "status": "invalid", "reason": "feature-schema mismatch"}
        return {"sample_id": row["sample_id"], "status": "valid", "cache_path": target.relative_to(APP).as_posix(),
                "frames": len(times), "duration_seconds": float(times[-1] - times[0]), "tracked_hand_frames": int((hands.reshape(-1, 2, 64)[:, :, 0] > 0).any(axis=1).sum()),
                "pose_frames": int((poses[:, 2] > 0).sum())}
    except Exception as exc:
        target.unlink(missing_ok=True)
        return {"sample_id": row["sample_id"], "status": "invalid", "reason": f"{type(exc).__name__}: {exc}"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-dir", type=Path, default=Path(os.environ.get("SIGNA_PROJECT_DIR", Path.home() / "OneDrive" / "Desktop" / "ISL_Project")))
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    if not (args.project_dir / "hand_landmarker.task").is_file() or not (args.project_dir / "pose_landmarker.task").is_file():
        raise FileNotFoundError(f"MediaPipe hand/pose task files missing from {args.project_dir}")
    import cv2
    import mediapipe
    import numpy as np

    manifest_path = MODEL_DIR / "unified_dataset_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    CACHE.mkdir(parents=True, exist_ok=True)
    metadata = {
        "schema": 1, "pipeline": "phase2.extract.extract_video", "sample_fps": phase2_extract.SAMPLE_FPS,
        "max_width": phase2_extract.MAX_WIDTH, "pose_every": phase2_extract.POSE_EVERY,
        "python": sys.version.split()[0], "numpy": np.__version__, "mediapipe": mediapipe.__version__,
        "opencv": cv2.__version__, "extract_script_sha256": digest(Path(phase2_extract.__file__)),
        "hand_task_sha256": digest(args.project_dir / "hand_landmarker.task"),
        "pose_task_sha256": digest(args.project_dir / "pose_landmarker.task"),
    }
    settings_path = CACHE / "extraction.json"
    if settings_path.exists() and json.loads(settings_path.read_text(encoding="utf-8")) != metadata:
        raise ValueError("Existing candidate cache settings differ; preserve it and choose a new cache path")
    settings_path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    records = manifest["core_training_samples"] + manifest["oov_probe_samples"]
    jobs = []
    for row in records:
        video = source_path(row)
        cache = cache_path(row)
        row["cache_path"] = cache.relative_to(APP).as_posix()
        # Reuse the source pipeline's already extracted, hash-addressed landmark
        # cache for target clips. Its frame sampling and feature contract are identical;
        # preserve the actual package versions in row-level provenance.
        if not cache.exists() and row.get("role") != "out_of_target_vocabulary_unknown_probe":
            if row["source"] == "ISL500_existing_19":
                source_cache = APP / "phase2_daily_life" / "cache" / row["signer_id"] / f"{row['source_video_sha256']}.npz"
                source_extraction = APP / "phase2_daily_life" / "cache" / "extraction.json"
            else:
                cache_root = APP / "phase3_candidates" / "20261115" / "training_runs" / "isl500_47label_candidate_20261115" / "cache"
                source_cache = cache_root / row["signer_id"] / f"{row['source_video_sha256']}.npz"
                source_extraction = cache_root / "extraction.json"
            if source_cache.is_file():
                cache.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source_cache, cache)
                row["cache_source"] = source_cache.relative_to(APP).as_posix()
                row["cache_source_extraction"] = json.loads(source_extraction.read_text(encoding="utf-8"))
        jobs.append((row, str(video), str(args.project_dir), str(cache)))
    results = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(_extract_job, job) for job in jobs]
        for n, future in enumerate(as_completed(futures), 1):
            result = future.result()
            results.append(result)
            if result["status"] == "valid":
                row = next(x for x in records if x["sample_id"] == result["sample_id"])
                row.update({k: result[k] for k in ("cache_path", "frames", "duration_seconds", "tracked_hand_frames", "pose_frames")})
                row["status"] = "valid_unknown_probe" if row.get("role") == "out_of_target_vocabulary_unknown_probe" else "valid"
                row.pop("invalid_reason", None)
            else:
                row = next(x for x in records if x["sample_id"] == result["sample_id"])
                row["status"] = "invalid"
                row["invalid_reason"] = result["reason"]
            if n % 25 == 0 or n == len(jobs):
                ok = sum(x["status"] == "valid" for x in results)
                print(f"MediaPipe extraction/validation: {n}/{len(jobs)}; valid {ok}; invalid {n-ok}", flush=True)
    manifest["extraction"] = metadata
    manifest["extraction_summary"] = {
        "records": len(results), "valid": sum(r["status"] == "valid" for r in results),
        "invalid": sum(r["status"] == "invalid" for r in results),
        "invalid_records": [r for r in results if r["status"] == "invalid"],
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (MODEL_DIR / "extraction_summary.json").write_text(json.dumps(manifest["extraction_summary"], indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest["extraction_summary"], indent=2), flush=True)


if __name__ == "__main__":
    main()
