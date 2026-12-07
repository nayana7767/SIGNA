from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import numpy as np

ROOT = Path(__file__).resolve().parents[3] / 'ml' / 'isl_core'
sys.path.insert(0, str(ROOT))

from dfr1154_camera import FramePacket
from dual_isl_v1 import application as app
from dual_isl_v1.models import Prediction
from dual_isl_v1.sentences import SentenceComposer
from dual_isl_v1.signa import SignaSender
from dual_isl_v1.word_runtime import BLANK, GlossPrediction, WordModel, WordWindow, hand_features
from dual_isl_v1.worker import InferenceWorker, Request, Result
from test_dual_isl import hand, result


class SentenceTests(unittest.TestCase):
    def test_full_sentence_and_unsupported_draft(self):
        draft = SentenceComposer()
        draft.add_manual('me  tomorrow college')
        self.assertIsNone(draft.preview)
        with self.assertRaises(ValueError):
            draft.finish()
        self.assertEqual(draft.glosses, ['ME', 'TOMORROW', 'COLLEGE'])
        draft.add_manual('go')
        self.assertEqual(draft.preview, 'I will go to college tomorrow.')
        self.assertEqual(draft.finish(), 'I will go to college tomorrow.')
        self.assertEqual(draft.glosses, [])
        self.assertEqual(draft.finished, 'I will go to college tomorrow.')

    def test_question_and_atomic_manual_input(self):
        draft = SentenceComposer()
        with self.assertRaises(ValueError):
            draft.add_manual('HOW YOU ?')
        self.assertEqual(draft.glosses, [])
        draft.add_manual('you how')
        self.assertEqual(draft.finish(), 'How are you?')

    def test_hold_filter_and_release(self):
        draft = SentenceComposer(.8, 3, .2, .3, .8)
        for i in range(6):
            draft.update('WATER', .75, i * .15)
        for i in range(6):
            draft.update('WATER' if i % 2 else 'HELP', .98, 1 + i * .15)
        self.assertEqual(draft.glosses, [])
        for i in range(8):
            draft.update('WATER', .98, 2 + i * .15)
        draft.update(BLANK, .99, 3.2)
        for i in range(4):
            draft.update('WATER', .98, 3.3 + i * .15)
        self.assertEqual(draft.glosses, ['WATER'])
        draft.presence(False, 4)
        draft.presence(False, 4.4)
        draft.presence(True, 4.5)
        for i in range(4):
            draft.update('WATER', .98, 4.6 + i * .15)
        self.assertEqual(draft.glosses, ['WATER', 'WATER'])


class WordRuntimeTests(unittest.TestCase):
    def test_window_uses_both_sides_preserves_motion_and_resets(self):
        one = result([('Right', hand(.15)), ('Left', hand())])
        two = result([('Left', hand(.05)), ('Right', hand(.15))])
        frame = hand_features(one)
        self.assertEqual(frame.dtype, np.float32)
        self.assertEqual(frame[[0, 64]].tolist(), [1, 1])
        self.assertAlmostEqual(float(frame[1]), .13)
        self.assertAlmostEqual(float(frame[65]), .28)
        self.assertEqual(hand_features(result([('Left', hand())]))[64:].sum(), 0)
        self.assertFalse(np.any(hand_features(result([('Right', hand()), ('Right', hand(.1))]))))
        window = WordWindow()
        for _ in range(29):
            self.assertIsNone(window.add(one))
        features = window.add(two)
        self.assertEqual(features.shape, (1, 30, 128))
        self.assertAlmostEqual(float(features[0, -1, 1]), .18)
        self.assertIsNone(window.add(result([])))
        self.assertEqual(len(window.frames), 0)

    def test_load_keras_model_with_explicit_order(self):
        import tensorflow as tf

        with tempfile.TemporaryDirectory() as temp:
            model_path = Path(temp) / 'word.keras'
            labels_path = Path(temp) / 'labels.json'
            model = tf.keras.Sequential([
                tf.keras.Input((30, 128)),
                tf.keras.layers.GlobalAveragePooling1D(),
                tf.keras.layers.Dense(3, activation='softmax', kernel_initializer='zeros',
                                      bias_initializer=tf.keras.initializers.Constant([0., 5., 0.])),
            ])
            model.save(model_path)
            labels_path.write_text(json.dumps([BLANK, 'WATER', 'HELP']), encoding='utf-8')
            word_model = WordModel(model_path, labels_path)
            prediction = word_model.predict(np.zeros((1, 30, 128), np.float32))
            self.assertEqual(prediction.gloss, 'WATER')
            self.assertGreater(prediction.confidence, .95)
            labels_path.write_text(json.dumps([BLANK, 'A', 'B']), encoding='utf-8')
            with self.assertRaises(ValueError):
                WordModel(model_path, labels_path)

    def test_broken_word_model_keeps_alphabet_inference(self):
        class Alphabet:
            metadata = {}

            def predict(self, *_):
                return Prediction('A', .98), Prediction('B', .98), 0

        class BrokenWord:
            def predict(self, _):
                raise ValueError('invalid word scores')

        worker = InferenceWorker(Alphabet, 2, BrokenWord).start()
        try:
            worker.offer(Request(0, 1, time.monotonic(), None, None, np.zeros((1, 30, 128))))
            output = None
            deadline = time.monotonic() + 2
            while output is None and time.monotonic() < deadline:
                time.sleep(.01)
                output = worker.poll()
            self.assertIsNotNone(output)
            self.assertEqual(output.temporal.letter, 'B')
            self.assertIsNone(output.word)
            self.assertIsNone(worker.error)
            self.assertIn('Word inference stopped', worker.word_status)
        finally:
            worker.stop()


class SessionSentenceTests(unittest.TestCase):
    def test_age_gate_word_pipeline_and_finish_rejects_inflight_word(self):
        args = app.parse_args(['--no-age', '--word-model', 'test.keras', '--word-labels', 'test.json',
                               '--stable-count', '2', '--stable-seconds', '.05'])
        clock = [100.]
        incoming = [result([('Left', hand())])]
        with patch.object(app.time, 'monotonic', lambda: clock[0]):
            session = app.Session(args)
            session.age = NS(locked=False, ready=True, poll=lambda: None, submit=lambda *_: None)
            session.tracker = NS(detect=lambda *_: (incoming[0], None))
            session.camera = NS(read=lambda *_, **__: FramePacket(
                np.zeros((32, 32, 3), np.uint8), session.sequence + 1, 1, clock[0], clock[0]))
            session.log_metrics = lambda: None
            session.tick()
            self.assertIsNone(session.worker.pending)
            session.age.locked = True
            for _ in range(30):
                clock[0] += .08
                session.tick()
            self.assertEqual(session.worker.pending.word_window.shape, (1, 30, 128))
            for label in ('ME', 'TOMORROW', 'COLLEGE', 'GO'):
                for _ in range(3):
                    request = session.worker.pending
                    session.worker.result = Result(request.generation, request.sequence, request.captured_at,
                                                   None, Prediction('Z', .99), 1, GlossPrediction(label, .99))
                    clock[0] += .08
                    session.tick()
            self.assertEqual(session.composer.text, 'Z')
            self.assertEqual(session.sentence.glosses, ['ME', 'TOMORROW', 'COLLEGE', 'GO'])
            self.assertEqual(session.finish_sentence(), 'I will go to college tomorrow.')
            request = session.worker.pending
            session.worker.result = Result(request.generation, request.sequence, request.captured_at,
                                           None, None, 1, GlossPrediction('WATER', .99))
            clock[0] += .08
            session.tick()
            self.assertIsNone(session.sentence.candidate)
            self.assertEqual(session.sentence.glosses, [])


class SignaTests(unittest.TestCase):
    def test_existing_message_query_and_acknowledgement(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(urlsplit(self.path))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"ok":true}')

            def log_message(self, *_):
                pass

        with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
            server_thread = threading.Thread(target=server.serve_forever, daemon=True)
            server_thread.start()
            try:
                sender = SignaSender(f'http://127.0.0.1:{server.server_port}')
                sender.send('')
                self.assertIsNone(sender.thread)
                sender.send('é' * 91)
                self.assertIsNone(sender.thread)
                sender.send('How are you?')
                sender.thread.join(4)
                self.assertEqual(sender.status, 'Sent to SIGNA')
                self.assertEqual(len(seen), 1)
                self.assertEqual(seen[0].path, '/update')
                self.assertEqual(parse_qs(seen[0].query), {'message': ['How are you?']})
            finally:
                server.shutdown()
                server_thread.join()
