"""Load exactly the supplied trained models and their independent class maps."""
from dataclasses import dataclass
from pathlib import Path
import string
import time
import warnings
import numpy as np


def alphabet(values, name):
    values = [v.decode('utf-8') if isinstance(v, bytes) else str(v) for v in values]
    if len(values) != 26 or len(set(values)) != 26 or set(values) != set(string.ascii_uppercase):
        raise ValueError(name + ' must contain exactly A-Z; order is preserved')
    return values


@dataclass(frozen=True)
class Prediction:
    letter: str
    confidence: float


def probabilities(values, classes):
    values = np.asarray(values)
    if values.shape != (1, classes) or not np.isfinite(values).all() or np.min(values) < 0 or np.max(values) > 1 or not np.isclose(values.sum(), 1., atol=.02):
        raise ValueError(f'Expected {classes} finite model probabilities; scores are not silently transformed')
    return values


def decode_output(values, labels):
    values = probabilities(values, 26)
    index = int(np.argmax(values[0]))
    return Prediction(labels[index], float(values[0, index]))


class DualModels:
    def __init__(self, project_dir, static_path=None, lstm_path=None, labels_path=None, encoder_path=None):
        import tensorflow as tf
        import joblib
        import sklearn
        from sklearn.exceptions import InconsistentVersionWarning
        base = Path(project_dir)
        self.paths = dict(static=Path(static_path or base/'models/isl_model.keras'),
                          lstm=Path(lstm_path or base/'models/isl_lstm_model.keras'),
                          labels=Path(labels_path or base/'models/labels.npy'),
                          encoder=Path(encoder_path or base/'isl_lstm_pretrained/model/label_encoder.pkl'))
        for path in self.paths.values():
            if not path.is_file():
                raise FileNotFoundError(path)
        # These are explicitly supplied trusted local labels/encoder, never remote pickles.
        labels = np.load(self.paths['labels'], allow_pickle=True)
        if labels.ndim != 1:
            raise ValueError('Static labels must be one dimensional')
        self.static_labels = alphabet(labels, 'Static labels')
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always', InconsistentVersionWarning)
            encoder = joblib.load(self.paths['encoder'])
        self.encoder_warnings = [str(w.message) for w in caught]
        for warning in self.encoder_warnings:
            warnings.warn(warning, RuntimeWarning)
        self.lstm_labels = alphabet(encoder.classes_, 'LSTM encoder classes')
        inverse = alphabet(encoder.inverse_transform(np.arange(26)), 'LSTM inverse mapping')
        if inverse != self.lstm_labels or not np.array_equal(encoder.transform(self.lstm_labels), np.arange(26)):
            raise ValueError('Recovered encoder does not round-trip all 26 classes')
        # Use original archive loaders directly. No serialization/config/weight edits.
        self.static = tf.keras.models.load_model(str(self.paths['static']), compile=False, safe_mode=True)
        self.lstm = tf.keras.models.load_model(str(self.paths['lstm']), compile=False, safe_mode=True)
        for model, expected in [(self.static, (None, 63)), (self.lstm, (None, 30, 63))]:
            if tuple(model.input_shape) != expected or tuple(model.output_shape) != (None, 26):
                raise ValueError(f'Wrong model input/output: {model.input_shape} -> {model.output_shape}')
        # Synthetic warmup is for runtime validation only; never shown or composed.
        self.predict(np.zeros((1, 63), np.float32), np.zeros((1, 30, 63), np.float32))
        self.metadata = dict(tensorflow=tf.__version__, sklearn=sklearn.__version__,
                             static_labels=self.static_labels, lstm_labels=self.lstm_labels,
                             encoder_warnings=self.encoder_warnings,
                             static_input=list(self.static.input_shape), lstm_input=list(self.lstm.input_shape))

    def predict(self, static, temporal=None):
        if static.shape != (1, 63) or static.dtype != np.float32 or not np.isfinite(static).all():
            raise ValueError('Static input must be finite float32 (1,63)')
        if temporal is not None and (temporal.shape != (1, 30, 63) or temporal.dtype != np.float32 or not np.isfinite(temporal).all()):
            raise ValueError('LSTM input must be finite float32 (1,30,63)')
        started = time.perf_counter()
        first = decode_output(self.static(static, training=False), self.static_labels)
        second = decode_output(self.lstm(temporal, training=False), self.lstm_labels) if temporal is not None else None
        return first, second, (time.perf_counter() - started) * 1000
