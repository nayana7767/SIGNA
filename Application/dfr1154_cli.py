"""Configuration and camera-only diagnostics, usable without recognition models."""
import argparse
import json
import math
import os
from pathlib import Path
import time
from dfr1154_camera import CameraConfig, MJPEGCamera


def positive(value):
    result = float(value)
    if not math.isfinite(result) or result <= 0:
        raise argparse.ArgumentTypeError('must be positive and finite')
    return result


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description='Samanvay DFR1154 MJPEG + existing TwoStreamTransformer')
    parser.add_argument('--stream-url', default=os.getenv('SAMANVAY_STREAM_URL'),
                        help='Required full MJPEG URL; official example uses http://IP:81/stream; custom sketch may use port 80')
    parser.add_argument('--project-dir', type=Path, default=Path(os.getenv('SAMANVAY_PROJECT_DIR', '.')))
    parser.add_argument('--isl-source-dir', type=Path)
    parser.add_argument('--isl-pretrained-dir', type=Path)
    parser.add_argument('--mivolo-models-dir', type=Path)
    parser.add_argument('--connect-timeout', type=positive, default=3.0)
    parser.add_argument('--read-timeout', type=positive, default=3.0)
    parser.add_argument('--frame-timeout', type=positive, default=5.0)
    parser.add_argument('--stale-after', type=positive, default=1.0)
    parser.add_argument('--startup-timeout', type=positive, default=20.0)
    parser.add_argument('--diagnose', action='store_true', help='Run only camera capture and metrics')
    parser.add_argument('--diagnose-tracking', action='store_true', help='Camera + MediaPipe only; no ISL checkpoint or MiVOLO needed')
    parser.add_argument('--duration', type=positive, default=30.0, help='Camera diagnostic duration in seconds')
    parser.add_argument('--metrics', type=Path, help='Optional JSONL metrics file, appended once per second')
    parser.add_argument('--no-display', action='store_true')
    parser.add_argument('--tracking-mode', choices=['image', 'video'], default='image',
                        help='image preserves baseline detection; video enables temporal MediaPipe tracking for hardware comparison')
    parser.add_argument('--tracking-confidence', type=positive, default=0.5)
    parser.add_argument('--max-clip-gap', type=positive, default=0.5)
    parser.add_argument('--clip-timeout', type=positive, default=60.0)
    parser.add_argument('--age-seconds', type=positive, default=10.0)
    parser.add_argument('--age-timeout', type=positive, default=45.0)
    age = parser.add_mutually_exclusive_group()
    age.add_argument('--skip-age', action='store_true')
    age.add_argument('--age', type=positive, help='Explicit manually supplied age; bypass MiVOLO')
    args = parser.parse_args(argv)
    if not args.stream_url:
        parser.error('--stream-url or SAMANVAY_STREAM_URL is required; no old camera IP is assumed')
    if args.tracking_confidence > 1 or args.age is not None and not 1 <= args.age <= 100:
        parser.error('tracking confidence must be <= 1; manual age must be 1..100')
    if args.age_timeout < args.age_seconds:
        parser.error('--age-timeout must be at least --age-seconds')
    try:
        args.camera = CameraConfig(args.stream_url, args.connect_timeout, args.read_timeout,
                                   args.frame_timeout, args.stale_after)
    except ValueError as exc:
        parser.error(str(exc))
    return args


def emit_metrics(path, row):
    encoded = json.dumps(row, allow_nan=False)
    print(encoded, flush=True)
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('a', encoding='utf-8') as handle:
            handle.write(encoded + '\n')


def diagnose(args, process=None, tracking_stats=None):
    import cv2
    sequence = 0
    count = 0
    started = report = time.monotonic()
    process_ms = 0.0
    try:
        with MJPEGCamera(args.camera) as camera:
            while time.monotonic() - started < args.duration:
                packet = camera.read(sequence, timeout=min(.25, max(.001, args.duration - (time.monotonic() - started))))
                if packet:
                    sequence = packet.sequence
                    count += 1
                    if process:
                        before = time.monotonic()
                        process(packet)
                        process_ms = (time.monotonic() - before) * 1000
                    if not args.no_display:
                        cv2.imshow('DFR1154 camera diagnostics', packet.frame)
                now = time.monotonic()
                if now - report >= 1:
                    row = dict(phase='diagnostic', elapsed_seconds=now - started,
                               consumed=count, consumer_fps=count / (now - started), **camera.stats())
                    if packet:
                        row['resolution'] = list(packet.frame.shape[:2][::-1])
                    if process:
                        row['process_ms'] = process_ms
                        row['tracking'] = tracking_stats()
                    emit_metrics(args.metrics, row)
                    report = now
                if not args.no_display and cv2.waitKey(1) & 0xff in (ord('q'), 27):
                    break
            final = dict(phase='diagnostic_final', consumed=count, elapsed_seconds=time.monotonic() - started, **camera.stats())
            if process:
                final['tracking'] = tracking_stats()
                final['process_ms'] = process_ms
            emit_metrics(args.metrics, final)
            return 0 if count else 2
    finally:
        if not args.no_display:
            cv2.destroyAllWindows()
