"""Extract hand and upper-body anchors with the application's MediaPipe tracker."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path
import sys
import time

# Run from the extracted application's directory with python -m phase2.extract.
from .fetch import digest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'isl_core'))

SAMPLE_FPS = 15
MAX_WIDTH = 640
POSE_EVERY = 3


def extract_video(path, project):
    import cv2
    import numpy as np
    from dual_isl_v1.application import DualLandmarkEngine, reference
    from dual_isl_v1.pilot import pose_anchor
    from dual_isl_v1.word_runtime import hand_features

    cv2.setNumThreads(1)
    cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    tracker = None
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not cap.isOpened() or not np.isfinite(fps) or fps <= 0:
            raise ValueError(f'Cannot read the frame rate for {path}')
        tracker = DualLandmarkEngine(reference.Config(project_dir=str(project), hand_mode='video',
                                                       hand_landmark_confidence=.5, pose_landmark_confidence=.6))
        times, hands, poses = [], [], []
        index = 0
        while cap.grab():
            timestamp = index / fps
            index += 1
            if timestamp + .5 / fps < len(times) / SAMPLE_FPS:
                continue
            ok, frame = cap.retrieve()
            if not ok:
                raise ValueError(f'Cannot decode frame {index} in {path}')
            height, width = frame.shape[:2]
            if width > MAX_WIDTH:
                frame = cv2.resize(frame, (MAX_WIDTH, round(height * MAX_WIDTH / width)),
                                   interpolation=cv2.INTER_AREA)
            hand, pose = tracker.detect(frame, timestamp, len(times) % POSE_EVERY == 0)
            if hand is None:
                raise ValueError(f'Hand tracker failed on frame {index} in {path}')
            times.append(timestamp)
            hands.append(hand_features(hand))
            poses.append(pose_anchor(pose, frame.shape[0] / frame.shape[1]))
        if not times:
            raise ValueError(f'No frames decoded from {path}')
        return dict(times=np.asarray(times), hands=np.asarray(hands), poses=np.asarray(poses),
                    aspect=np.asarray(frame.shape[0] / frame.shape[1]))
    finally:
        cap.release()
        if tracker is not None:
            tracker.close()


def extract_one(job):
    import numpy as np

    data, cache, project, row, wait_seconds = job
    source = data / row['path']
    target = cache / row['signer'] / (row['sha256'] + '.npz')
    if target.exists():
        return
    deadline = time.monotonic() + wait_seconds
    while not source.exists() and time.monotonic() < deadline:
        time.sleep(1)
    if digest(source) != row['sha256']:
        raise ValueError(f'Video checksum mismatch: {source}')
    values = extract_video(source, project)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix('.part.npz')
    np.savez_compressed(temporary, **values)
    temporary.replace(target)
    print(f'Extracted {row["path"]} ({len(values["times"])} frames)', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--project-dir', type=Path, required=True)
    parser.add_argument('--workers', type=int, default=2)
    parser.add_argument('--wait-seconds', type=int, default=0)
    args = parser.parse_args()
    import cv2
    import mediapipe
    import numpy
    metadata = dict(schema=1, sample_fps=SAMPLE_FPS, max_width=MAX_WIDTH, pose_every=POSE_EVERY,
                    python=sys.version.split()[0], numpy=numpy.__version__,
                    mediapipe=mediapipe.__version__, opencv=cv2.__version__,
                    script_sha256=digest(Path(__file__)),
                    tasks={name: digest(args.project_dir / name)
                           for name in ('hand_landmarker.task', 'pose_landmarker.task')})
    settings = args.cache / 'extraction.json'
    if settings.exists() and json.loads(settings.read_text(encoding='utf-8')) != metadata:
        raise ValueError('Cache extraction settings differ; use a new --cache directory')
    args.cache.mkdir(parents=True, exist_ok=True)
    settings.write_text(json.dumps(metadata, indent=2) + '\n', encoding='utf-8')
    rows = json.loads((args.data / 'manifest.json').read_text(encoding='utf-8'))['clips']
    jobs = [(args.data, args.cache, args.project_dir, row, args.wait_seconds) for row in rows]
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        list(executor.map(extract_one, jobs))


if __name__ == '__main__':
    main()
