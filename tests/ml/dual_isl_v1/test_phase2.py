import time
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[3] / 'ml' / 'isl_core'
sys.path.insert(0, str(ROOT))

from dfr1154_camera import FramePacket
from dual_isl_v1.application import Session, parse_args
from dual_isl_v1.pilot import FEATURES, PilotCapture, PilotModel, describe
from dual_isl_v1.sentences import SentenceComposer
from test_dual_isl import hand, result


class PilotTests(unittest.TestCase):
    def test_bundle_and_time_order(self):
        model = PilotModel()
        self.assertEqual(set(model.labels), {'GO', 'HELLO', 'I', 'SCHOOL', 'THANK_YOU', 'TOMORROW', 'WHERE', 'YOU'})
        times = np.linspace(0, 1, 20)
        hands = np.zeros((20, 128), np.float32)
        hands[:, 0] = 1
        hands[:, 1] = .25 + times * .1
        hands[:, 1 + 9 * 3] = hands[:, 1] + .05
        poses = np.tile([.5, .3, .2], (20, 1))
        forward = describe(times, hands, poses, .75)
        backward = describe(times, hands[::-1], poses, .75)
        self.assertEqual(forward.shape, (FEATURES,))
        self.assertFalse(np.allclose(forward, backward))
        self.assertIn(model.predict(times, hands, poses, .75), model.labels)

    def test_confirmation_and_untracked_clip(self):
        sentence = SentenceComposer()
        capture = PilotCapture(PilotModel())
        capture.start(10.)
        for index in range(12):
            capture.add(10 + index / 15, np.zeros(128, np.float32), None, .75)
        capture.stop()
        self.assertIn('Too few tracked', capture.status)
        capture.confirm(sentence)
        self.assertEqual(sentence.glosses, [])
        capture.candidate = 'HELLO'
        capture.confirm(sentence)
        capture.confirm(sentence)
        self.assertEqual(sentence.glosses, ['HELLO'])
        self.assertEqual(sentence.finish(), 'Hello!')

    def test_age_gate_pause_and_camera_epoch(self):
        session = Session(parse_args(['--no-age']))
        session.age = NS(locked=False, ready=True, poll=lambda: None, submit=lambda *_: None)
        session.tracker = NS(detect=lambda *_: (result([('Left', hand())]), None))
        session.last_received = time.monotonic()
        session.toggle_pilot()
        self.assertIsNone(session.pilot.started)
        session.age.locked = True
        session.toggle_pilot()
        self.assertIsNotNone(session.pilot.started)
        session.edit('pause')
        self.assertIsNone(session.pilot.started)
        session.edit('pause')
        session.toggle_pilot()
        self.assertIsNotNone(session.pilot.started)
        session.epoch = 1
        stamp = time.monotonic()
        session.camera = NS(read=lambda *_, **__: FramePacket(np.zeros((32, 32, 3), np.uint8), 1, 2, stamp, stamp))
        session.tick()
        self.assertIsNone(session.pilot.started)
        self.assertIn('Camera continuity', session.pilot.status)
        self.assertIsNone(session.pilot.candidate)
        self.assertEqual(session.sentence.glosses, [])
