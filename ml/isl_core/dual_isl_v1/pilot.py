"""Shared isolated-sign features and the small portable Phase 2 classifier."""
from pathlib import Path

import numpy as np

from .sentences import is_gloss


MODEL_PATH = Path(__file__).resolve().parents[2] / 'training' / 'phase2' / 'pilot_model.npz'
SCHEMA = 1
STEPS = 16
CHANNELS = 2 * 66
FEATURES = (STEPS + 2) * CHANNELS
MAX_CAPTURE_SECONDS = 12


def pose_anchor(result, aspect):
    """Pose center and scale in image-width units. A zero scale means missing."""
    if result is None or not result.pose_landmarks:
        return np.zeros(3, np.float32)
    left, right = (result.pose_landmarks[0][index] for index in (11, 12))
    coords = np.asarray([(point.x, point.y * aspect) for point in (left, right)], np.float32)
    scale = np.linalg.norm(coords[0] - coords[1])
    if (min(left.visibility, right.visibility) < .45 or not np.isfinite(coords).all() or scale < .04):
        return np.zeros(3, np.float32)
    return np.asarray((*coords.mean(axis=0), scale), np.float32)


def describe(times, hands, poses, aspect, *, mirrored=False, trim=0.):
    """Align a bracketed sign by time and express wrists relative to the shoulders."""
    slots = hands.reshape(-1, 2, 64)
    seen = slots[:, :, 0] > 0
    tracked = np.flatnonzero(seen.any(axis=1))
    if len(tracked) < 5 or times[tracked[-1]] - times[tracked[0]] < .25:
        raise ValueError('Too few tracked hand frames. Record the whole sign again.')
    body = poses[poses[:, 2] > 0]
    if not len(body):
        raise ValueError('Shoulders not tracked. Keep your upper body in view and try again.')
    center_x, center_y, shoulder_width = np.median(body, axis=0)
    start, end = times[tracked[[0, -1]]]
    offset = trim * (end - start)
    grid = np.linspace(start + offset, end - offset, STEPS)
    nearest = np.argmin(np.abs(grid[:, None] - times[None, :]), axis=1)
    points = slots[nearest, :, 1:].reshape(STEPS, 2, 21, 3).copy()
    present = seen[nearest]
    points[..., 1] *= aspect
    wrists = points[:, :, 0].copy()
    relative = points - wrists[:, :, None]
    palm = np.maximum(np.linalg.norm(relative[:, :, 9, :2], axis=-1), .015)
    relative /= palm[:, :, None, None]
    wrist_xy = (wrists[..., :2] - (center_x, center_y)) / shoulder_width
    if mirrored:
        present = present[:, ::-1]
        relative = relative[:, ::-1]
        wrist_xy = wrist_xy[:, ::-1]
        relative[..., 0] *= -1
        wrist_xy[..., 0] *= -1
    features = np.concatenate((present[..., None], wrist_xy, relative.reshape(STEPS, 2, 63)), axis=-1)
    features = (np.clip(features, -4, 4) * present[..., None]).reshape(STEPS, CHANNELS)
    return np.concatenate((features.ravel(), features.mean(axis=0), features.std(axis=0))).astype(np.float32)


class PilotModel:
    def __init__(self, path=MODEL_PATH):
        with np.load(path, allow_pickle=False) as data:
            if data['schema'].item() != SCHEMA:
                raise ValueError('Incompatible Phase 2 model schema')
            self.labels = tuple(data['labels'].tolist())
            self.mean = data['mean']
            self.scale = data['scale']
            self.first = data['first']
            self.bias = data['bias']
            self.final = data['final']
            self.intercept = data['intercept']
        hidden = len(self.bias)
        arrays = (self.mean, self.scale, self.first, self.bias, self.final, self.intercept)
        if (len(self.labels) < 2 or not all(is_gloss(label) for label in self.labels)
                or len(set(self.labels)) != len(self.labels)
                or self.mean.shape != (FEATURES,) or self.scale.shape != (FEATURES,)
                or self.first.shape != (FEATURES, hidden) or self.bias.shape != (hidden,)
                or self.final.shape != (hidden or FEATURES, len(self.labels))
                or self.intercept.shape != (len(self.labels),)
                or not all(np.isfinite(array).all() for array in arrays) or np.any(self.scale <= 0)):
            raise ValueError('Invalid Phase 2 model dimensions, labels or weights')

    def scores(self, features):
        values = (features - self.mean) / self.scale
        if self.bias.size:
            values = np.maximum(values @ self.first + self.bias, 0.)
        return values @ self.final + self.intercept

    def predict(self, times, hands, poses, aspect):
        features = np.stack([describe(times, hands, poses, aspect, mirrored=mirror) for mirror in (False, True)])
        return self.labels[int(self.scores(features).mean(axis=0).argmax())]


class PilotCapture:
    """User-bracketed recognition. Only an explicit confirmation can add a label."""
    def __init__(self, model):
        self.model = model
        self.status = 'Record one sign, then review the suggestion.'
        self.started = None
        self.candidate = None
        self.frames = []

    def reset(self, status):
        self.started = self.candidate = None
        self.frames.clear()
        self.status = status

    def start(self, now):
        self.reset('Recording one sign. Select Stop recording when finished.')
        self.started = now

    def add(self, captured_at, hands, pose, aspect):
        if self.started is not None and captured_at >= self.started:
            self.frames.append((captured_at, hands, pose_anchor(pose, aspect), aspect))

    def stop(self):
        frames = self.frames.copy()
        self.reset('No fresh frames. Check the camera and try again.')
        if not frames:
            return
        times, hands, poses, aspects = zip(*frames)
        try:
            self.candidate = self.model.predict(np.asarray(times), np.asarray(hands), np.asarray(poses), aspects[0])
            self.status = f'Suggestion: {self.candidate}. Add it if correct, or record again.'
        except ValueError as exc:
            self.status = str(exc)

    def confirm(self, sentence):
        if self.candidate is not None:
            sentence.add_manual(self.candidate)
            self.reset('Added to draft. Record the next sign when ready.')
