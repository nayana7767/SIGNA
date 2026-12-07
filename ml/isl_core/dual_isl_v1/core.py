"""Model-independent preprocessing, hand continuity and fingerspelling editing."""
from collections import deque
from dataclasses import dataclass
import math
import string
import numpy as np


def static_features(hand):
    if len(hand) != 21:
        raise ValueError('Expected 21 hand landmarks')
    wrist = hand[0]
    # Match static training reference: subtract first, then convert to float32.
    values = np.asarray([v for p in hand for v in
                         (p.x - wrist.x, p.y - wrist.y, p.z - wrist.z)], np.float32)
    if not np.isfinite(values).all():
        raise ValueError('Hand has nonfinite landmarks')
    maximum = np.max(np.abs(values))
    if maximum > 0:
        values /= maximum
    return values


def temporal_features(hand):
    if len(hand) != 21:
        raise ValueError('Expected 21 hand landmarks')
    # Match LSTM reference: convert first, then subtract. No max normalization.
    values = np.asarray([[p.x, p.y, p.z] for p in hand], np.float32)
    if not np.isfinite(values).all():
        raise ValueError('Hand has nonfinite landmarks')
    values -= values[0].copy()
    return values.flatten()


@dataclass
class SelectedHand:
    index: int
    landmarks: object
    side: str
    track_id: int


class HandSelector:
    """Conservative geometry + handedness continuity, independent of list order.

    This is not biometric identity. Ambiguous crossings reset recognition.
    """
    def __init__(self, preferred='auto', max_distance=.20):
        self.preferred = preferred
        self.max_distance = max_distance
        self.track_id = 0
        self.previous = None

    def reset(self, preferred=None):
        if preferred is not None:
            self.preferred = preferred
        self.track_id += 1
        self.previous = None

    def select(self, result):
        candidates = []
        if result is not None:
            for index, hand in enumerate(result.hand_landmarks or []):
                try:
                    features = temporal_features(hand)
                    if not np.any(features):
                        continue
                    category = result.handedness[index][0]
                    side, confidence = str(category.category_name).lower(), float(category.score)
                    if side not in ('left', 'right'):
                        continue
                    if self.preferred != 'auto' and side != self.preferred:
                        continue
                    palm = np.asarray([[hand[i].x, hand[i].y] for i in (0, 5, 9, 13, 17)])
                    center = palm.mean(axis=0)
                    scale = max(.01, float(np.linalg.norm(palm[0] - palm[2])))
                    candidates.append((index, hand, side, confidence, center, scale))
                except (ValueError, IndexError, AttributeError):
                    continue
        chosen = None
        if self.previous is None and candidates:
            chosen = max(candidates, key=lambda c: c[5])
            self.track_id += 1
        elif self.previous is not None:
            old_side, old_center, old_scale = self.previous
            matches = []
            for c in candidates:
                distance = float(np.linalg.norm(c[4] - old_center))
                if c[2] == old_side and distance <= self.max_distance and .4 <= c[5] / old_scale <= 2.5:
                    matches.append((distance, c))
            matches.sort(key=lambda pair: pair[0])
            if matches and (len(matches) == 1 or matches[1][0] - matches[0][0] > .04):
                chosen = matches[0][1]
        if chosen is None:
            if self.previous is not None:
                self.reset()
            return None
        self.previous = (chosen[2], chosen[4], chosen[5])
        return SelectedHand(chosen[0], chosen[1], chosen[2], self.track_id)


class TemporalWindow:
    def __init__(self, max_gap=.5):
        self.frames = deque(maxlen=30)
        self.max_gap = max_gap
        self.identity = None
        self.last_at = None
        self.generation = 0

    def reset(self):
        self.frames.clear()
        self.identity = self.last_at = None
        self.generation += 1

    def add(self, selected, epoch, timestamp, shape):
        identity = (selected.track_id, selected.side, epoch, tuple(shape))
        if self.identity != identity or (self.last_at is not None and
                not 0 < timestamp - self.last_at <= self.max_gap):
            self.reset()
        features = temporal_features(selected.landmarks)
        if not np.any(features):
            self.reset()
            raise ValueError('Degenerate hand landmarks')
        self.identity, self.last_at = identity, timestamp
        self.frames.append(features)
        static = static_features(selected.landmarks).reshape(1, 63)
        temporal = np.asarray(self.frames, np.float32)[None, ...] if len(self.frames) == 30 else None
        return static, temporal


class Composer:
    held_status = 'Held letter: release hand or press Confirm to repeat'

    def __init__(self, threshold=.8, stable_count=6, stable_seconds=.4, release_seconds=.3, max_result_age=.8):
        self.threshold = threshold
        self.required_count = stable_count
        self.required_seconds = stable_seconds
        self.release_seconds = release_seconds
        self.max_result_age = max_result_age
        self.text = ''
        self.paused = False
        self.latched = None
        self.absent_since = None
        self.candidate = None
        self.confidence = 0.0
        self.count = 0
        self.since = None
        self.updated_at = None
        self.status = 'Show a hand; LSTM needs 30 valid frames'

    def invalidate(self, status='Waiting for fresh prediction'):
        self.candidate = None
        self.confidence = 0.0
        self.count = 0
        self.since = self.updated_at = None
        self.status = status
        # Confidence jitter, a reset, pause, and editing never re-arm repetition.

    def presence(self, present, now):
        if present:
            self.absent_since = None
        else:
            if self.absent_since is None:
                self.absent_since = now
            self.invalidate('Hand released; temporal buffer cleared')
            if now - self.absent_since >= self.release_seconds:
                self.latched = None

    def accepts(self, label):
        return isinstance(label, str) and len(label) == 1 and label in string.ascii_uppercase

    def commit(self, label):
        self.text += label

    def update(self, label, confidence, now):
        if self.paused:
            self.invalidate('Paused: text can be edited')
            return False
        if not self.accepts(label) or not math.isfinite(confidence) or confidence < self.threshold:
            self.invalidate('No valid candidate above confidence threshold')
            return False
        if self.updated_at is not None and now - self.updated_at > self.max_result_age:
            self.invalidate()
        if self.candidate != label:
            self.candidate, self.since, self.count = label, now, 0
        self.updated_at, self.confidence = now, confidence
        self.count += 1
        if self.count >= self.required_count and now - self.since >= self.required_seconds:
            if self.latched == label:
                self.status = self.held_status
                return False
            self.commit(label)
            self.latched = label
            self.status = 'Committed ' + label
            return True
        self.status = f'Stabilizing {self.count}/{self.required_count}'
        return False

    def expire(self, now):
        if self.updated_at is not None and now - self.updated_at > self.max_result_age:
            self.invalidate('Prediction expired')

    def confirm(self, now):
        self.expire(now)
        if self.paused or self.candidate is None:
            return False
        self.commit(self.candidate)
        self.latched = self.candidate
        self.status = 'Manually confirmed ' + self.candidate
        return True

    def edit(self, action, value=None):
        if action == 'space':
            self.text += ' '
        elif action == 'backspace':
            self.text = self.text[:-1]
        elif action == 'clear':
            self.text = ''
        elif action == 'replace':
            self.text = str(value)
        elif action == 'pause':
            self.paused = not self.paused
        else:
            raise ValueError('Unknown editing action')
        self.invalidate('Paused: text can be edited' if self.paused else 'Text edited; waiting for stable prediction')
