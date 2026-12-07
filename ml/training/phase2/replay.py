"""Replay four labelled clips through the actual Tk and MJPEG application path."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time
import sys
from urllib.parse import parse_qs, urlsplit

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'isl_core'))

from dual_isl_v1.application import Session, Window, parse_args
from .extract import MAX_WIDTH, SAMPLE_FPS


FIXTURES = (('I', 'User015'), ('TOMORROW', 'User014'), ('SCHOOL', 'User014'), ('GO', 'User014'))
EXPECTED = 'I will go to school tomorrow.'


def encode(frame):
    ok, encoded = cv2.imencode('.jpg', frame)
    if not ok:
        raise ValueError('Could not encode a replay frame')
    return encoded.tobytes()


def read_clip(path):
    cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    frames = []
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not cap.isOpened() or not np.isfinite(fps) or fps <= 0:
            raise ValueError(f'Cannot read the frame rate for {path}')
        index = 0
        while cap.grab():
            timestamp = index / fps
            index += 1
            if timestamp + .5 / fps < len(frames) / SAMPLE_FPS:
                continue
            ok, frame = cap.retrieve()
            if not ok:
                raise ValueError(f'Could not decode a replay frame in {path}')
            height, width = frame.shape[:2]
            if width > MAX_WIDTH:
                frame = cv2.resize(frame, (MAX_WIDTH, round(height * MAX_WIDTH / width)), interpolation=cv2.INTER_AREA)
            frames.append(encode(frame))
        if not frames:
            raise ValueError(f'No video frames in {path}')
        return frames, np.zeros_like(frame)
    finally:
        cap.release()


def run(data, project, no_age):
    cv2.setNumThreads(1)
    manifest = json.loads((data / 'manifest.json').read_text(encoding='utf-8'))['clips']
    paths = {(row['gloss'], row['signer']): data / row['path'] for row in manifest}
    clips = [read_clip(paths[key]) for key in FIXTURES]
    blank = [encode(frame) for _, frame in clips]
    # Tuples and events are exchanged between the server and Tk threads.
    command = [(-1, False)]
    completed = threading.Event()
    sent = []

    class Receiver(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            url = urlsplit(self.path)
            if url.path == '/update':
                sent.append(parse_qs(url.query))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"ok":true}')
                return
            self.send_response(200)
            self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=frame')
            self.end_headers()
            active, position = -1, 0
            deadline = time.monotonic()
            try:
                while True:
                    index, play = command[0]
                    if index != active:
                        active, position = index, 0
                    if index == -2:
                        # Hold a visible hand long enough to exercise the 30-frame alphabet LSTM.
                        frame = clips[0][0][20]
                    elif index == -1:
                        clip = clips[0][0]
                        frame = clip[position % len(clip)]
                        position += 1
                    elif play and position < len(clips[index][0]):
                        frame = clips[index][0][position]
                        position += 1
                    else:
                        frame = blank[index]
                        if play:
                            completed.set()
                    self.wfile.write((f'--frame\r\nContent-Type: image/jpeg\r\nContent-Length: {len(frame)}\r\n\r\n').encode()
                                     + frame + b'\r\n')
                    deadline += 1 / SAMPLE_FPS
                    time.sleep(max(0, deadline - time.monotonic()))
            except (BrokenPipeError, ConnectionError, OSError):
                pass

    with ThreadingHTTPServer(('127.0.0.1', 0), Receiver) as receiver:
        server_thread = threading.Thread(target=receiver.serve_forever, daemon=True)
        server_thread.start()
        base = f'http://127.0.0.1:{receiver.server_port}'
        args = ['--project-dir', str(project), '--stream-url', base + '/stream', '--signa-url', base]
        session = Session(parse_args(args + (['--no-age'] if no_age else [])))
        observed, errors = [], []
        try:
            session.start()
            window = Window(session)
            window.root.withdraw()
            stage = ['warmup']
            deadline = time.monotonic() + 100
            inference = set()

            def step():
                try:
                    if time.monotonic() > deadline:
                        raise RuntimeError(f'Replay timed out during {stage[0]}: {session.snapshot()}')
                    if session.static is not None:
                        inference.add('static')
                    if session.temporal is not None:
                        inference.add('lstm')
                    index = len(observed)
                    if stage[0] == 'warmup' and session.can_record_pilot() and session.worker.metadata:
                        command[0] = index, False
                        stage[0] = 'ready'
                    elif stage[0] == 'ready':
                        window.record_button.invoke()
                        if session.pilot.started is not None:
                            completed.clear()
                            command[0] = index, True
                            stage[0] = 'recording'
                    elif stage[0] == 'recording' and completed.is_set():
                        assert session.pilot.started is not None, session.pilot.status
                        window.record_button.invoke()
                        prediction = session.pilot.candidate
                        assert prediction == FIXTURES[index][0], (FIXTURES[index], prediction, session.pilot.status)
                        observed.append(prediction)
                        stage[0] = 'confirm'
                    elif stage[0] == 'confirm':
                        window.add_prediction.invoke()
                        assert session.sentence.glosses == observed
                        if index == len(FIXTURES):
                            assert session.sentence.preview == EXPECTED
                            window.finish_sentence()
                            assert session.sentence.finished == EXPECTED
                            window.send_sentence()
                            command[0] = -2, False
                            stage[0] = 'delivery'
                        else:
                            command[0] = index, False
                            stage[0] = 'ready'
                    elif (stage[0] == 'delivery' and session.signa.status == 'Sent to SIGNA'
                          and inference == {'static', 'lstm'}):
                        assert sent == [{'message': [EXPECTED]}]
                        assert session.age.locked and (no_age or session.age.samples)
                        assert session.hand_frames and session.pose_frames and session.worker.calls
                        print(json.dumps(dict(labels=observed, finished=EXPECTED, tft_loopback=sent,
                                              age_samples=len(session.age.samples), hand_frames=session.hand_frames,
                                              pose_frames=session.pose_frames, inference_calls=session.worker.calls,
                                              alphabet_outputs=sorted(inference)), indent=2), flush=True)
                        window.close()
                        return
                    window.root.after(75, step)
                except Exception as exc:
                    errors.append(exc)
                    window.close()

            window.root.after(100, step)
            window.run()
            if errors:
                raise errors[0]
            if stage[0] != 'delivery' or session.signa.status != 'Sent to SIGNA':
                raise RuntimeError('Replay closed before delivery')
        finally:
            session.close()
            receiver.shutdown()
            server_thread.join()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--project-dir', type=Path, required=True)
    parser.add_argument('--no-age', action='store_true')
    args = parser.parse_args()
    run(args.data, args.project_dir, args.no_age)
