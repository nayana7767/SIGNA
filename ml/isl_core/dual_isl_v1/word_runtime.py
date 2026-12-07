"""Input contract for an optional experimental isolated-sign Keras model."""
from collections import deque
from dataclasses import dataclass
import json
from pathlib import Path

import numpy as np

from .models import probabilities
from .sentences import is_gloss


WINDOW_FRAMES = 30
FRAME_FEATURES = 128
BLANK = '<blank>'


def hand_features(result):
    """Left then Right as reported by MediaPipe, each with a mask and 21 XYZ points."""
    slots = np.zeros((2, 64), np.float32)
    if result is not None:
        # Duplicate handedness is ambiguous. Avoid swapping sides or guessing.
        for side, slot in zip(('left', 'right'), slots):
            matches = [hand for hand, categories in zip(result.hand_landmarks, result.handedness)
                       if categories and categories[0].category_name.lower() == side]
            if len(matches) != 1 or len(matches[0]) != 21:
                continue
            points = np.asarray([(p.x, p.y, p.z) for p in matches[0]], np.float32)
            if np.isfinite(points).all() and np.any(points != points[0]):
                slot[0] = 1
                slot[1:] = points.ravel()
    return slots.ravel()


class WordWindow:
    """Use the application's camera and hand continuity resets."""
    def __init__(self):
        self.frames = deque(maxlen=WINDOW_FRAMES)

    def add(self, result):
        features = hand_features(result)
        if not (features[0] or features[64]):
            self.frames.clear()
            return None
        self.frames.append(features)
        if len(self.frames) == WINDOW_FRAMES:
            return np.asarray(self.frames, np.float32)[None, ...]
        return None


@dataclass(frozen=True)
class GlossPrediction:
    gloss: str
    confidence: float


class WordModel:
    def __init__(self, model_path, labels_path):
        import tensorflow as tf

        labels = json.loads(Path(labels_path).read_text(encoding='utf-8-sig'))
        if (not isinstance(labels, list) or len(labels) < 3
                or not all(label == BLANK or is_gloss(label) for label in labels)
                or len(set(labels)) != len(labels) or BLANK not in labels):
            raise ValueError('Word labels must be a JSON array of unique uppercase glosses and one <blank> class')
        self.labels = labels
        self.model = tf.keras.models.load_model(str(model_path), compile=False, safe_mode=True)
        expected = (None, WINDOW_FRAMES, FRAME_FEATURES)
        if self.model.input_shape != expected or self.model.output_shape != (None, len(labels)):
            raise ValueError(f'Word model must accept {expected} and output one probability per label')
        self.predict(np.zeros((1, WINDOW_FRAMES, FRAME_FEATURES), np.float32))

    def predict(self, window):
        if (window.shape != (1, WINDOW_FRAMES, FRAME_FEATURES) or window.dtype != np.float32
                or not np.isfinite(window).all()):
            raise ValueError('Invalid word input; expected a finite float32 (1, 30, 128) array')
        values = probabilities(self.model(window, training=False), len(self.labels))
        index = int(np.argmax(values[0]))
        return GlossPrediction(self.labels[index], float(values[0, index]))
