import ast
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import patch

import cv2
import numpy as np

REPO = Path(__file__).resolve().parents[3]
ROOT = REPO / 'ml' / 'isl_core'
RECOVERED = REPO / 'archive' / 'recovered'
sys.path.insert(0, str(ROOT))
from dfr1154_camera import CameraConfig, FramePacket, MJPEGCamera, MultipartJPEG, ProtocolError, stream_boundary
from age_lock import AgeLock, ClipContinuity, robust_age
import live_age_isl_complete as app


def jpeg(value=0):
    return cv2.imencode('.jpg', np.full((32, 48, 3), value, np.uint8))[1].tobytes()


def part(data, timestamp=b'12.345'):
    return (b'--frame\r\nContent-Type: image/jpeg\r\nContent-Length: ' + str(len(data)).encode()
            + b'\r\nX-Timestamp: ' + timestamp + b'\r\n\r\n' + data + b'\r\n')


class ParserTests(unittest.TestCase):
    def test_quoted_boundary(self):
        self.assertEqual(stream_boundary('multipart/x-mixed-replace; boundary="frame"'), b'frame')

    def test_html_and_missing_boundary_rejected(self):
        for value in ['text/html', 'image/jpeg', 'multipart/x-mixed-replace', 'text/plain; boundary=frame']:
            with self.subTest(value=value), self.assertRaises(ProtocolError):
                stream_boundary(value)

    def test_fragmented_and_coalesced_frames(self):
        data = part(jpeg(10)) + part(jpeg(200))
        for step in [1, 7, 100, 16384]:
            parser = MultipartJPEG(b'frame')
            frames = []
            for offset in range(0, len(data), step):
                frames += parser.feed(data[offset:offset + step])
            self.assertEqual([f[0] for f in frames], [jpeg(10), jpeg(200)])
            self.assertEqual(frames[0][1][b'x-timestamp'], b'12.345')

    def test_embedded_eoi_does_not_truncate(self):
        payload = b'\xff\xd8data\xff\xd9metadata\xff\xd9'
        self.assertEqual(MultipartJPEG(b'frame').feed(part(payload))[0][0], payload)

    def test_bad_lengths_and_types(self):
        for payload in [b'--frame\r\nContent-Type: image/jpeg\r\n\r\n',
                        b'--frame\r\nContent-Type: image/jpeg\r\nContent-Length: 99999999\r\n\r\n',
                        b'--frame\r\nContent-Type: text/html\r\nContent-Length: 5\r\n\r\nhello',
                        part(b'notjpeg')]:
            with self.subTest(payload=payload), self.assertRaises(ProtocolError):
                MultipartJPEG(b'frame').feed(payload)

    def test_missing_headers_and_partial_data_bounded(self):
        for payload in [b'x' * 8193, b'--frame\r\n' + b'x' * 8193,
                        b'--frame\r\n' + b'x' * 8193 + b'\r\n\r\n']:
            with self.assertRaises(ProtocolError):
                MultipartJPEG(b'frame').feed(payload)
        p = MultipartJPEG(b'frame', 100)
        with self.assertRaises(ProtocolError):
            p.feed(b'--frame\r\nContent-Type: image/jpeg\r\nContent-Length: 101\r\n\r\n')

    def test_config_rejects_invalid_values(self):
        for values in [dict(url='rtsp://host/stream'), dict(url='http://host', read_timeout=0),
                       dict(url='http://host', stale_after=float('nan')), dict(url='http://host:abc')]:
            with self.assertRaises(ValueError):
                CameraConfig(**values)


class LocalServer:
    def __init__(self, mode='normal'):
        self.mode = mode
        self.requests = 0
        self.closed = threading.Event()
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                parent.requests += 1
                request = parent.requests
                if parent.mode == 'html':
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/html')
                    self.end_headers()
                    self.wfile.write(b'<html>UI, not stream</html>')
                    return
                if parent.mode == 'http-error' and request == 1:
                    self.send_error(503)
                    return
                self.send_response(200)
                self.send_header('Content-Type', 'multipart/x-mixed-replace;boundary=frame')
                self.end_headers()
                try:
                    if parent.mode == 'stall':
                        parent.closed.wait(.6)
                        return
                    if parent.mode == 'dribble':
                        while not parent.closed.wait(.02):
                            self.wfile.write(b'x')
                            self.wfile.flush()
                        return
                    for number in range(100):
                        if parent.closed.is_set():
                            return
                        self.wfile.write(part(jpeg(number)))
                        self.wfile.flush()
                        if parent.mode == 'disconnect' and number == 1:
                            return
                        parent.closed.wait(.02)
                except OSError:
                    pass

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    @property
    def url(self):
        return f'http://127.0.0.1:{self.server.server_port}/stream'

    def __exit__(self, *_):
        self.closed.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(1)


class CameraTests(unittest.TestCase):
    def config(self, server, **values):
        return CameraConfig(server.url, connect_timeout=.2, read_timeout=.15,
                            frame_timeout=.12, backoff_initial=.02, backoff_max=.04, **values)

    def test_unique_fresh_frames_and_overwrite(self):
        with LocalServer() as server, MJPEGCamera(self.config(server)) as camera:
            first = camera.read(timeout=2)
            self.assertIsNotNone(first)
            time.sleep(.12)
            second = camera.read(first.sequence, timeout=1)
            self.assertGreater(second.sequence, first.sequence)
            self.assertEqual(second.frame.shape, (32, 48, 3))
            self.assertEqual(second.source_timestamp, '12.345')
            self.assertGreater(camera.stats()['overwritten'], 0)
            self.assertGreater(camera.stats()['decode_fps'], 0)
        self.assertFalse(camera._thread.is_alive())

    def test_no_duplicate_packet(self):
        with LocalServer() as server, MJPEGCamera(self.config(server)) as camera:
            packet = camera.read(timeout=1)
            self.assertIsNotNone(packet)
            self.assertIsNone(camera.read(packet.sequence, timeout=0))

    def test_stale_packet_not_returned(self):
        camera = MJPEGCamera(CameraConfig('http://localhost/stream', stale_after=.01))
        camera._latest = FramePacket(np.zeros((2, 2, 3)), 1, 1, time.monotonic() - 1, time.monotonic() - 1)
        self.assertIsNone(camera.read(timeout=0))
        self.assertEqual(camera.stats()['stale_rejected'], 1)

    def test_reconnect_after_disconnect_and_http_error(self):
        for mode in ['disconnect', 'http-error']:
            with self.subTest(mode=mode), LocalServer(mode) as server, MJPEGCamera(self.config(server)) as camera:
                deadline = time.monotonic() + 2
                seen = []
                seq = 0
                while time.monotonic() < deadline:
                    packet = camera.read(seq, timeout=.1)
                    if packet:
                        seq = packet.sequence
                        seen.append(packet.epoch)
                    if camera.stats()['connections'] >= 2 and mode == 'disconnect' or mode == 'http-error' and seen:
                        break
                self.assertTrue(seen)
                self.assertGreaterEqual(camera.stats()['failures'], 1)

    def test_wrong_protocol_and_timeout_recovery(self):
        for mode in ['html', 'stall', 'dribble']:
            with self.subTest(mode=mode), LocalServer(mode) as server, MJPEGCamera(self.config(server)) as camera:
                self.assertIsNone(camera.read(timeout=.55))
                self.assertGreaterEqual(camera.stats()['failures'], 1)
                self.assertIsNotNone(camera.stats()['last_error'])
            self.assertFalse(camera._thread.is_alive())

    def test_camera_diagnostic_cli(self):
        with LocalServer() as server:
            result = subprocess.run([sys.executable, str(ROOT / 'live_age_isl_complete.py'),
                '--diagnose', '--no-display', '--duration', '.25', '--stream-url', server.url],
                capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertGreater(json.loads(result.stdout.splitlines()[-1])['consumed'], 0)


BOX = (20, 20, 80, 80)


class AgeTests(unittest.TestCase):
    def test_valid_measurement_and_frozen_lock(self):
        lock = AgeLock(seconds=10)
        for i in range(21):
            now = i / 2
            lock.select([BOX], now, (100, 100, 3))
            lock.add(20 + i % 2, now)
            if i < 20:
                self.assertIsNone(lock.value)
        self.assertEqual(lock.value, 20)
        lock.add(90, 12)
        self.assertEqual(lock.value, 20)
        lock.reset()
        self.assertIsNone(lock.value)

    def test_median_zero_mad_outlier(self):
        self.assertEqual(robust_age([20] * 10 + [99]), 20)
        self.assertIsNone(robust_age([None, float('nan'), float('inf'), -1, 101]))

    def test_ambiguous_acquisition(self):
        lock = AgeLock()
        self.assertIsNone(lock.select([BOX, (100, 20, 160, 80)], 0, (200, 200, 3)))
        self.assertIsNone(lock.add(20, 0))
        self.assertEqual(lock.samples, [])

    def test_subject_replacement_clears_samples(self):
        lock = AgeLock()
        lock.select([BOX], 0, (400, 400, 3))
        lock.add(20, 0)
        other = (250, 250, 300, 300)
        self.assertIsNone(lock.select([other], .5, (400, 400, 3)))
        lock.add(70, .5)
        self.assertEqual(lock.samples, [20])
        lock.select([other], 2, (400, 400, 3))
        lock.add(70, 2)
        self.assertEqual(lock.samples, [70])

    def test_invalid_age_and_too_few_samples_cannot_lock(self):
        lock = AgeLock(seconds=1)
        for i, value in enumerate([None, float('nan'), 0, 101, 30]):
            lock.select([BOX], i / 2, (100, 100, 3))
            lock.add(value, i / 2)
        self.assertIsNone(lock.value)
        self.assertEqual(lock.samples, [30])

    def test_invalid_output_gap_restarts_measurement(self):
        lock = AgeLock()
        for i in range(10):
            lock.select([BOX], i, (100, 100, 3))
            lock.add(20 if i in (0, 9) else None, i)
        self.assertEqual(lock.samples, [20])
        self.assertEqual(lock.started_at, 9)

    def test_clip_breaks_on_epoch_gap_shape(self):
        for change in ['epoch', 'gap', 'shape']:
            tracker = ClipContinuity()
            self.assertTrue(tracker.accept(FramePacket(np.zeros((2, 2, 3)), 1, 1, 1., 1.)))
            packet = FramePacket(np.zeros((3 if change == 'shape' else 2, 2, 3)),
                                 2, 2 if change == 'epoch' else 1, 2. if change == 'gap' else 1.1, 2.)
            self.assertFalse(tracker.accept(packet))


class PreservationTests(unittest.TestCase):
    def original_functions(self):
        source = (RECOVERED / 'live_age_isl_complete.py').read_text(encoding='utf-8')
        return {n.name: n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef)}

    def test_isl_preprocessing_and_model_call_unchanged(self):
        original = self.original_functions()
        refined = {n.name: n for n in ast.parse((ROOT / 'live_age_isl_complete.py').read_text()).body if isinstance(n, ast.FunctionDef)}
        for name in ['interpolate_landmarks', 'normalize_landmarks', 'prepare_frames', 'predict_isl']:
            self.assertEqual(ast.dump(original[name]), ast.dump(refined[name]), name)

    def test_numerical_preprocessing_and_shapes(self):
        from types import SimpleNamespace
        app.np, app.cv2 = np, cv2
        app.config = SimpleNamespace(FRAME_SIZE=(128, 128))
        rng = np.random.default_rng(4)
        landmarks = rng.uniform(size=(30, 154)).astype(np.float32)
        landmarks[3:7, :63] = 0
        result = app.normalize_landmarks(app.interpolate_landmarks(landmarks))
        self.assertEqual(result.shape, (30, 154))
        self.assertTrue(np.isfinite(result).all())
        visual = app.prepare_frames([np.zeros((48, 64, 3), np.uint8)] * 30)
        self.assertEqual(visual.shape, (30, 3, 128, 128))
        self.assertEqual(visual.dtype, np.float32)
        scope = {'np': np}
        originals = self.original_functions()
        for name in ['interpolate_landmarks', 'normalize_landmarks']:
            module = ast.Module(body=[originals[name]], type_ignores=[])
            exec(compile(module, '<recovered>', 'exec'), scope)
        np.testing.assert_array_equal(result, scope['normalize_landmarks'](scope['interpolate_landmarks'](landmarks)))

    def test_import_and_help_need_no_ai_dependencies(self):
        result = subprocess.run([sys.executable, str(ROOT / 'live_age_isl_complete.py'), '--help'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)
        self.assertIn('--stream-url', result.stdout)
        self.assertNotIn('torch', subprocess.check_output([sys.executable, '-c',
            "import sys; sys.path.insert(0, sys.argv[1]); import live_age_isl_complete; print('torch' if 'torch' in sys.modules else 'clean')", str(ROOT)], text=True))

    def test_no_default_ip(self):
        result = subprocess.run([sys.executable, str(ROOT / 'live_age_isl.py')],
                                env=__import__('os').environ | {'SAMANVAY_STREAM_URL': ''}, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn('no old camera IP', result.stderr)


class IntegrationTests(unittest.TestCase):
    def test_age_inference_stops_and_isl_does_not_reuse_age_frame(self):
        from types import SimpleNamespace
        args = app.parse_args(['--stream-url', 'http://localhost/stream', '--no-display'])
        frames = []
        for i in range(24):
            frames.append(FramePacket(np.full((32, 48, 3), i, np.uint8), i + 1, 1,
                                      100 + (i / 2 if i <= 20 else 10 + (i - 20) * .02), 100 + i / 2))
        class Camera:
            def __init__(self, *_):
                self.queue = iter(frames)
            def __enter__(self):
                return self
            def __exit__(self, *_):
                pass
            def read(self, *_, **__):
                return next(self.queue)
            def stats(self):
                return {}
        age_calls, predicted, metrics = [], [], []
        def age(frame, state, now):
            age_calls.append(int(frame[0, 0, 0]))
            state.select([BOX], now, frame.shape)
            return 20
        def predict(frames, landmarks):
            predicted.extend(int(f[0, 0, 0]) for f in frames)
            return 0, 'Hospital', .9, np.array([.9, .1])
        landmarker = SimpleNamespace(close=lambda: None)
        with patch.multiple(app, cv2=cv2, np=np, config=SimpleNamespace(NUM_FRAMES=3),
                            hand_landmarker=landmarker, pose_landmarker=landmarker,
                            TRACKING_COUNTS={}, create=True), \
             patch.object(app, 'load_models'), patch.object(app, 'MJPEGCamera', Camera), \
             patch.object(app, 'predict_tracked_age', age), \
             patch.object(app, 'extract_landmarks', lambda *a: np.zeros(154)), \
             patch.object(app, 'predict_isl', predict), \
             patch.object(app, 'emit_metrics', lambda path, row: metrics.append(row)):
            self.assertEqual(app.run(args), 0)
        self.assertEqual(age_calls, list(range(21)))
        self.assertEqual(predicted, [21, 22, 23])
        self.assertEqual(metrics[-1]['age'], 20)
        self.assertAlmostEqual(metrics[-1]['clip_seconds'], .04)

    def test_face_body_crops_and_bgr_are_not_duplicated(self):
        from types import SimpleNamespace
        class Value:
            def __init__(self, value):
                self.value = value
            def item(self):
                return self.value
            def detach(self):
                return self
            def cpu(self):
                return self
            def tolist(self):
                return self.value
        def box(label, coords):
            return SimpleNamespace(cls=[Value(label)], conf=[Value(.99)], xyxy=[Value(coords)])
        class YOLO:
            names = {0: 'person', 1: 'face'}
            def __call__(self, *_args, **_kwargs):
                return [SimpleNamespace(boxes=[box(0, (0, 0, 100, 100)), box(1, BOX)])]
        crops, inputs = [], []
        def processor(images):
            crops.append(images[0])
            return {'pixel_values': images[0]}
        def model(**kwargs):
            inputs.append(kwargs)
            return SimpleNamespace(age=20)
        frame = np.full((100, 100, 3), [3, 7, 200], np.uint8)
        with patch.multiple(app, yolo=YOLO(), processor=processor, mivolo_model=model,
                            torch=SimpleNamespace(Tensor=Value, no_grad=nullcontext), create=True), \
             patch.object(app, 'processor_to_inputs', lambda x: x):
            value = app.predict_tracked_age(frame, AgeLock(), 0)
        self.assertEqual(value, 20)
        self.assertEqual(crops[0].shape, (60, 60, 3))
        self.assertEqual(crops[1].shape, (100, 100, 3))
        self.assertEqual(crops[0][0, 0].tolist(), [3, 7, 200])
        self.assertIs(inputs[0]['faces_input'], crops[0])
        self.assertIs(inputs[0]['body_input'], crops[1])

    def test_missing_assets_report_precedes_ai_import(self):
        args = app.parse_args(['--stream-url', 'http://localhost/stream', '--project-dir', str(ROOT / 'missing-assets')])
        with self.assertRaisesRegex(FileNotFoundError, 'best_model_new.pth'):
            app.load_models(args)


if __name__ == '__main__':
    unittest.main()
