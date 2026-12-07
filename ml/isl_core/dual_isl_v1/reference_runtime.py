"""XIAO ESP32-S3 assistive communication prototype (Windows, CPU).

Keep age_landmarks_instant.py as your checkpoint. This is a separate file.
See RUN_ME.md for exact installation, model layout, keys and hardware setup.
No 30-frame sequence: the Keras model receives (1, 63) on every processed frame.
"""
from __future__ import annotations

import os
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
os.environ.setdefault("CUDA_VISIBLE_DEVICES", "-1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("TF_NUM_INTRAOP_THREADS", "2")
os.environ.setdefault("TF_NUM_INTEROP_THREADS", "1")

import argparse
from collections import Counter, deque
from dataclasses import dataclass
import json
import logging
import multiprocessing as multiprocessing
from pathlib import Path
import queue
import re
import signal
import textwrap
import threading
import time
from typing import Optional

import numpy as np

LOG = logging.getLogger("prototype")
BASE = Path(__file__).resolve().parent
WINDOW = "ISL communication - Q/Esc quit"


@dataclass
class Config:
    # ===== CAMERA / MODEL CONFIGURATION =====
    stream_url: str = "http://192.168.18.83/stream"
    project_dir: str = str(BASE)
    max_width: int = 640  # Uniform resize; no mirroring or handedness conversion.
    camera_read_timeout: float = 3.0
    camera_stale_seconds: float = 1.5
    reconnect_seconds: float = 1.0
    confidence_threshold: float = 0.65
    history_frames: int = 5
    stable_votes: int = 3
    cooldown_seconds: float = 0.35
    release_seconds: float = 0.25
    max_text_chars: int = 512
    pose_every: int = 3
    hand_landmark_confidence: float = 0.65
    pose_landmark_confidence: float = 0.60
    hand_mode: str = "video"  # "image" re-detects palms on each independent frame.
    show_pose: bool = True
    review_mode: bool = False
    age_override: Optional[float] = None  # Explicit user input for wording only.
    target_fps: float = 20.0
    age_seconds: float = 10.0
    age_every: int = 4
    age_min_interval: float = 0.5
    age_detector_imgsz: int = 416
    age_startup_timeout: float = 300.0
    age_enabled: bool = True
    # Largest face is selected initially; nearest overlapping face is tracked.
    # For a two-person setup put the intended communication partner closest
    # to the camera during calibration. A new person needs an application restart.
    age_model_id: str = "iitolstykh/mivolo_v2"
    age_revision: str = "53393526c220e34cdd7b722b36d22b6f9e5f4241"
    detector_repo: str = "iitolstykh/YOLO-Face-Person-Detector"
    detector_file: str = "yolov8x_person_face.pt"
    # ===== SPEAKER CONFIGURATION =====
    tts_enabled: bool = True
    tts_voice_id: Optional[str] = None  # Windows SAPI voice ID, not output device ID.
    tts_volume: float = 0.9
    tts_rate: int = 165
    # pyttsx3 uses Windows' default audio output. Select USB/Bluetooth speakers
    # in Windows Settings > System > Sound. ESP32/I2S needs a custom TTS backend.
    # ===== MICROPHONE CONFIGURATION =====
    mic_enabled: bool = True
    mic_device_index: Optional[int] = None  # --list-devices lists PortAudio indices.
    mic_language: str = "en-IN"
    stt_backend: str = "google"  # Google network recognition or offline "vosk".
    vosk_model_dir: str = "models/vosk-model-small-en-us-0.15"
    mic_listen_timeout: float = 4.0
    mic_phrase_limit: float = 8.0
    mic_network_timeout: float = 8.0
    # ===== OLED CONFIGURATION =====
    oled_backend: str = "console"  # "console", "serial", "http", "off".
    oled_serial_port: str = "COM5"
    oled_baud: int = 115200
    oled_http_url: str = "http://192.168.18.83/oled"
    oled_columns: int = 21  # Typical SSD1306 128x64 with 6x8 font.
    oled_rows: int = 8
    # Windows cannot directly drive an ESP32 I2C OLED. Serial/http backends
    # require receiver firmware; the protocol is documented in RUN_ME.md.


def resolve_path(cfg: Config, relative: str) -> Path:
    path = Path(relative)
    return path if path.is_absolute() else Path(cfg.project_dir) / path


def offer_latest(q, item) -> bool:
    """Bounded non-blocking overwrite. For multiprocessing, feeder visibility
    can briefly lag; dropping that offered frame is preferable to blocking."""
    try:
        q.put_nowait(item)
        return True
    except queue.Full:
        try:
            q.get_nowait()
        except queue.Empty:
            return False
        try:
            q.put_nowait(item)
            return True
        except queue.Full:
            return False


class DeviceStatus:
    def __init__(self, initial="STARTING"):
        self._value = initial
        self._lock = threading.Lock()

    def set(self, value):
        with self._lock:
            self._value = str(value)

    def get(self):
        with self._lock:
            return self._value


class JPEGParser:
    """Incremental, memory-bounded MJPEG parser; returns newest complete JPEG.
    Multipart headers need no special handling. An incomplete next image is
    retained, while older complete JPEGs in the same read are discarded."""
    def __init__(self, limit=2_000_000):
        self.buffer = bytearray()
        self.limit = limit

    def feed(self, chunk):
        self.buffer.extend(chunk)
        newest = None
        while True:
            start = self.buffer.find(b"\xff\xd8")
            if start < 0:
                self.buffer[:] = self.buffer[-1:]  # Handle split SOI marker.
                break
            if start:
                del self.buffer[:start]
            end = self.buffer.find(b"\xff\xd9", 2)
            if end < 0:
                if len(self.buffer) > self.limit:
                    self.buffer[:] = self.buffer[-1:]
                break
            if end + 2 <= self.limit:
                newest = bytes(self.buffer[:end + 2])
            del self.buffer[:end + 2]
        return newest


class LatestFrameCamera:
    def __init__(self, cfg):
        self.cfg = cfg
        self.frame = None
        self.frame_id = 0
        self.received_at = 0.0
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.status = DeviceStatus("CAMERA RECONNECTING")
        self.response = None
        self.thread = threading.Thread(target=self._reader_loop, daemon=True,
                                       name="camera")

    def start(self):
        self.thread.start()

    def _reader_loop(self):
        import cv2
        import requests
        while not self.stop_event.is_set():
            self.status.set("CAMERA RECONNECTING")
            try:
                # A finite read timeout detects stalled sockets, not just errors.
                with requests.get(self.cfg.stream_url, stream=True,
                                  timeout=(4.0, self.cfg.camera_read_timeout)) as response:
                    self.response = response
                    response.raise_for_status()
                    parser = JPEGParser()
                    last_good = time.monotonic()
                    # Small reads reduce waiting for a large 8192-byte chunk.
                    for chunk in response.iter_content(chunk_size=1024):
                        if self.stop_event.is_set():
                            break
                        jpeg = parser.feed(chunk)
                        if jpeg:
                            frame = cv2.imdecode(np.frombuffer(jpeg, np.uint8),
                                                 cv2.IMREAD_COLOR)
                            if frame is not None:
                                last_good = time.monotonic()
                                with self.lock:
                                    self.frame = frame
                                    self.received_at = last_good
                                    self.frame_id += 1
                                self.status.set("LIVE")
                        if time.monotonic() - last_good > self.cfg.camera_read_timeout:
                            raise TimeoutError("No valid JPEG frames received")
                    if not self.stop_event.is_set():
                        raise ConnectionError("MJPEG stream ended")
            except Exception as exc:
                if not self.stop_event.is_set():
                    LOG.warning("Camera: %s", exc)
            finally:
                self.response = None
                self.status.set("CAMERA RECONNECTING")
                # Never retain an actionable frame across a disconnect.
                with self.lock:
                    self.frame = None
                self.stop_event.wait(self.cfg.reconnect_seconds)

    def read(self):
        with self.lock:
            fresh = (self.frame is not None and
                     time.monotonic() - self.received_at <= self.cfg.camera_stale_seconds)
            frame = self.frame.copy() if fresh and self.status.get() == "LIVE" else None
            return frame, self.frame_id, self.received_at

    def stop(self):
        self.stop_event.set()
        # The finite read timeout bounds thread exit; do not close a blocking
        # requests response from the UI thread.
        if self.thread.ident is not None:
            self.thread.join(timeout=0.1)


def normalize_hand_for_isl(hand_landmarks):
    """EXACT checkpoint preprocessing: landmark x,y,z minus wrist x,y,z;
    flatten landmark-major to float32; divide all 63 values by max(abs(values)).
    No rotation, mirroring, per-axis scaling, world coordinates or sequences."""
    wrist_x, wrist_y, wrist_z = (hand_landmarks[0].x,
                               hand_landmarks[0].y, hand_landmarks[0].z)
    values = []
    for landmark in hand_landmarks:
        values.extend([landmark.x - wrist_x, landmark.y - wrist_y,
                       landmark.z - wrist_z])
    values = np.asarray(values, dtype=np.float32)
    max_value = np.max(np.abs(values))
    if max_value > 0:
        values = values / max_value
    return values


def neutral_keras_config(config):
    """Remove only newer, inactive options for the supplied plain ISL model.

    This is not a general model converter. Non-default/quantized options and
    custom architectures must use a runtime that supports their saved config.
    """
    if config.get("class_name") != "Sequential":
        raise ValueError("Compatibility loading supports only the plain Sequential ISL model")
    layers = config.get("config", {}).get("layers", [])
    allowed_layers = {"InputLayer", "Dense", "Dropout"}
    if not layers or any(layer.get("module") != "keras.layers" or
                         layer.get("class_name") not in allowed_layers for layer in layers):
        raise ValueError("Compatibility loading cannot change custom ISL layers")
    removed = []
    for layer in layers:
        cfg = layer["config"]
        if layer["class_name"] == "InputLayer" and "optional" in cfg:
            if cfg["optional"] is not False:
                raise ValueError("An optional model input needs its original Keras runtime")
            del cfg["optional"]
            removed.append("InputLayer.optional=False")
        if layer["class_name"] != "Dense":
            continue
        if "quantization_config" in cfg:
            if cfg["quantization_config"] is not None:
                raise ValueError("A quantized ISL model needs its original Keras runtime")
            del cfg["quantization_config"]
            removed.append("Dense.quantization_config=None")
        initializer = cfg.get("kernel_initializer", {})
        if (isinstance(initializer, dict) and
                initializer.get("module") == "keras.initializers" and
                initializer.get("class_name") == "GlorotUniform"):
            initializer_cfg = initializer.get("config", {})
            for key in ("input_axes", "output_axes"):
                if key in initializer_cfg:
                    if initializer_cfg[key] is not None:
                        raise ValueError("Custom initializer axes need their original Keras runtime")
                    del initializer_cfg[key]
                    removed.append(f"GlorotUniform.{key}=None")
    return removed


def load_pretrained_isl_model(tf, model_path):
    """Try the original archive first; keep trained weight bytes unchanged."""
    try:
        return tf.keras.models.load_model(str(model_path), compile=False, safe_mode=True)
    except (TypeError, ValueError) as original_error:
        markers = ("quantization_config", "input_axes", "output_axes", "optional")
        if model_path.suffix.lower() != ".keras" or not any(
                marker in str(original_error) for marker in markers):
            raise
        import tempfile
        import zipfile
        with zipfile.ZipFile(model_path, "r") as source:
            config = json.loads(source.read("config.json"))
            removed = neutral_keras_config(config)
            if not removed:
                raise original_error
            # The original model is never rewritten. Only neutral JSON options
            # are removed in a temporary archive; weights/assets are copied verbatim.
            with tempfile.TemporaryDirectory(prefix="isl_keras_compat_") as temp:
                compatible_path = Path(temp) / "compatible.keras"
                with zipfile.ZipFile(compatible_path, "w") as output:
                    for entry in source.infolist():
                        content = (json.dumps(config).encode("utf-8")
                                   if entry.filename == "config.json" else source.read(entry))
                        output.writestr(entry, content)
                model = tf.keras.models.load_model(str(compatible_path),
                                                   compile=False, safe_mode=True)
        LOG.warning("ISL model loaded with neutral Keras config compatibility (%d fields); "
                    "original model and trained weights preserved", len(removed))
        return model


class InstantISL:
    def __init__(self, cfg):
        import tensorflow as tf
        tf.config.set_visible_devices([], "GPU")
        tf.config.threading.set_intra_op_parallelism_threads(2)
        tf.config.threading.set_inter_op_parallelism_threads(1)
        model_path = resolve_path(cfg, "models/isl_model.keras")
        labels_path = resolve_path(cfg, "models/labels.npy")
        for path in (model_path, labels_path):
            if not path.is_file():
                raise FileNotFoundError(f"Required pretrained file missing: {path}")
        self.model = load_pretrained_isl_model(tf, model_path)
        # Existing labels.npy may be an object array; use only your own model files.
        labels = np.load(str(labels_path), allow_pickle=True)
        if labels.ndim != 1:
            raise ValueError("labels.npy must be a one-dimensional array")
        self.labels = [x.decode("utf-8") if isinstance(x, bytes) else str(x)
                       for x in labels]
        if (tuple(self.model.input_shape) != (None, 63) or
                tuple(self.model.output_shape) != (None, 26)):
            raise ValueError(f"Expected (None,63)->(None,26), got "
                             f"{self.model.input_shape}->{self.model.output_shape}")
        if len(self.labels) != 26 or set(self.labels) != set("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
            raise ValueError("Expected exactly A-Z labels; original label order is preserved")
        # Warm up tracing before the camera session; avoid model.predict overhead.
        self.model(np.zeros((1, 63), np.float32), training=False)

    def predict(self, hand):
        features = normalize_hand_for_isl(hand)
        if features.shape != (63,) or not np.isfinite(features).all():
            return "UNKNOWN", 0.0
        if not np.any(features):
            return "UNKNOWN", 0.0
        prediction = np.asarray(self.model(features.reshape(1, 63), training=False))[0]
        if (prediction.shape != (26,) or not np.isfinite(prediction).all() or
                np.min(prediction) < 0 or np.max(prediction) > 1 or
                not np.isclose(prediction.sum(), 1.0, atol=0.02)):
            # Don't silently transform logits or arbitrary scores into confidence.
            raise ValueError("ISL output must be 26 probabilities summing to 1")
        index = int(np.argmax(prediction))
        return self.labels[index], float(prediction[index])


class SignSmoother:
    def __init__(self, cfg):
        self.cfg = cfg
        self.history = deque(maxlen=cfg.history_frames)

    def reset(self):
        self.history.clear()

    def update(self, label, confidence, hand_present=True):
        if not hand_present or confidence < self.cfg.confidence_threshold or label == "UNKNOWN":
            self.reset()
            return "UNKNOWN", 0.0
        self.history.append((label, confidence))
        winner, votes = Counter(x[0] for x in self.history).most_common(1)[0]
        # Old consensus must never accept a different current sign.
        if votes < self.cfg.stable_votes or winner != label:
            return "UNKNOWN", confidence
        return winner, float(np.mean([c for s, c in self.history if s == winner]))


class TextBuilder:
    def __init__(self, cfg):
        self.cfg = cfg
        self.text = ""
        self.last_accepted = None
        self.last_accept_time = -float("inf")
        self.release_start = None

    def observe(self, stable_sign, now, hand_present, reliable=True):
        # Only a genuine NO HAND interval can re-arm the same letter.
        # UNKNOWN, detector faults and camera loss are never a release gesture.
        if reliable and not hand_present:
            if self.release_start is None:
                self.release_start = now
            if now - self.release_start >= self.cfg.release_seconds:
                self.last_accepted = None
            return False
        self.release_start = None
        if (stable_sign not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" or len(stable_sign) != 1 or
                stable_sign == self.last_accepted or
                now - self.last_accept_time < self.cfg.cooldown_seconds):
            return False
        if len(self.text) >= self.cfg.max_text_chars:
            return False
        self.text += stable_sign
        self.last_accepted = stable_sign
        self.last_accept_time = now
        return True

    def command(self, command):
        if command == "SPACE":
            if self.text and not self.text.endswith(" ") and len(self.text) < self.cfg.max_text_chars:
                self.text += " "
                return True
        elif command == "BACKSPACE":
            if self.text:
                self.text = self.text[:-1]
                # Keep the hold latch: deletion must not immediately restore a letter.
                return True
        elif command == "CLEAR":
            changed = bool(self.text)
            self.text = ""
            return changed
        return False


def age_group(age):
    if age is None:
        return "Unknown"
    if age < 13:
        return "Child"
    if age < 18:
        return "Teen"
    return "Adult" if age < 60 else "Senior"


class LanguageAdapter:
    """Conservative local vocabulary substitution, never a generative translator.
    Leave spelling, names, numbers, negation, instructions and unfamiliar text intact.
    No inferred meaning, added instructions, age diagnoses or sentence completion."""
    simple_phrases = {
        "in order to": "to", "prior to": "before", "subsequent to": "after",
        "approximately": "about", "utilize": "use", "commence": "begin",
        "immediately": "right away", "at the present time": "now",
    }
    teen_phrases = {"utilize": "use", "commence": "begin"}
    # Whole, reviewed ISL phrases only. Do not lowercase arbitrary uppercase
    # names or rewrite an isolated letter/word from the spelling model.
    isl_basic_phrases = {
        "PLEASE UTILIZE": "PLEASE USE", "I WILL UTILIZE": "I WILL USE",
        "YOU CAN UTILIZE": "YOU CAN USE", "PLEASE COMMENCE": "PLEASE BEGIN",
        "I WILL COMMENCE": "I WILL BEGIN", "WE WILL COMMENCE": "WE WILL BEGIN",
    }
    isl_simple_phrases = {
        **isl_basic_phrases, "PRIOR TO": "BEFORE", "SUBSEQUENT TO": "AFTER",
        "IN ORDER TO": "TO", "AT THE PRESENT TIME": "NOW",
    }

    def adapt(self, text, age, source="speech"):
        group = age_group(age)
        if source == "isl":
            replacements = (self.isl_simple_phrases if group in ("Child", "Senior") else
                            self.isl_basic_phrases if group == "Teen" else {})
            output = text.strip()
            for original, replacement in replacements.items():
                output = re.sub(r"\b" + re.escape(original) + r"\b", replacement, output)
            return output
        replacements = (self.simple_phrases if group in ("Child", "Senior") else
                        self.teen_phrases if group == "Teen" else {})
        output = text.strip()
        for source, target in replacements.items():
            # Lowercase only avoids modifying uppercase finger-spelled names.
            output = re.sub(r"\b" + re.escape(source) + r"\b", target, output)
        return output


def build_154_vector(hand_result, pose_result):
    """Checkpoint feature vector for logging/future models, NOT Keras ISL input."""
    left = np.zeros(63, np.float32)
    right = np.zeros(63, np.float32)
    pose_values = np.zeros(28, np.float32)
    if hand_result is not None:
        for index, hand in enumerate(hand_result.hand_landmarks):
            raw = np.asarray([v for point in hand for v in (point.x, point.y, point.z)], np.float32)
            label = hand_result.handedness[index][0].category_name
            if label == "Left":
                left = raw
            else:
                right = raw
    if pose_result is not None and pose_result.pose_landmarks:
        pose = pose_result.pose_landmarks[0]
        pose_values = np.asarray([v for i in (0, 11, 12, 13, 14, 15, 16)
                                  for v in (pose[i].x, pose[i].y, pose[i].z,
                                            getattr(pose[i], "visibility", 0.0) or 0.0)], np.float32)
    return np.concatenate((left, right, pose_values)).astype(np.float32)


def crop_box(frame, box, padding=0.0):
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = box
    bw, bh = x2 - x1, y2 - y1
    x1, x2 = max(0, int(x1 - bw * padding)), min(w, int(x2 + bw * padding))
    y1, y2 = max(0, int(y1 - bh * padding)), min(h, int(y2 + bh * padding))
    return frame[y1:y2, x1:x2] if x2 > x1 and y2 > y1 else None


def match_person_to_face(face_box, persons):
    x1, y1, x2, y2 = face_box
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    candidates = [p for p in persons
                  if p["box"][0] <= cx <= p["box"][2] and p["box"][1] <= cy <= p["box"][3]]
    return max(candidates, key=lambda p: p["confidence"]) if candidates else None


def box_iou(a, b):
    overlap = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    area_a = max(0, a[2] - a[0]) * max(0, a[3] - a[1])
    area_b = max(0, b[2] - b[0]) * max(0, b[3] - b[1])
    return overlap / max(1, area_a + area_b - overlap)


def calculate_final_age(samples):
    values = np.asarray(samples, np.float32)
    values = values[np.isfinite(values)]
    if not len(values):
        return None
    median = float(np.median(values))
    deviations = np.abs(values - median)
    mad = float(np.median(deviations))
    if mad > 0:
        filtered = values[deviations <= max(2.0, 2.5 * mad)]
        if len(filtered):
            values = filtered
    return float(np.median(values))


def warm_age_models(detector, processor, model, torch, detector_imgsz=640):
    """Prepare lazy kernels before calibration; synthetic outputs are discarded."""
    started = time.monotonic()
    detector.predict(np.zeros((480, 640, 3), np.uint8), conf=0.4,
                     imgsz=detector_imgsz, device="cpu", verbose=False)
    detector_seconds = time.monotonic() - started
    dummy = processor(images=[np.zeros((384, 384, 3), np.uint8)])["pixel_values"].to(
        dtype=model.dtype, device="cpu")
    started = time.monotonic()
    with torch.inference_mode():
        model(faces_input=dummy, body_input=dummy)
    return {"detector_seconds": detector_seconds,
            "mivolo_seconds": time.monotonic() - started}


def age_process(cfg, inbox, outbox):
    """Separate process: can be terminated at the exact age-window deadline,
    including an in-flight YOLO/MiVOLO call. No heavy models in the UI process."""
    try:
        # Scope the Windows compatibility shim to this process; no torch.load patch.
        if not hasattr(signal, "SIGALRM"):
            signal.SIGALRM = 14
        import torch
        torch.set_num_threads(1)
        torch.set_num_interop_threads(1)
        from huggingface_hub import hf_hub_download
        from transformers import AutoImageProcessor, AutoModelForImageClassification
        # A dependency failure must not launch pip into an unrelated interpreter.
        os.environ["YOLO_AUTOINSTALL"] = "False"
        from ultralytics import YOLO
        models = resolve_path(cfg, "models")
        models.mkdir(exist_ok=True, parents=True)
        detector_path = models / cfg.detector_file
        if not detector_path.is_file():
            detector_path = Path(hf_hub_download(cfg.detector_repo, cfg.detector_file,
                                                 local_dir=str(models)))
        detector = YOLO(str(detector_path))
        processor = AutoImageProcessor.from_pretrained(
            cfg.age_model_id, revision=cfg.age_revision, trust_remote_code=True)
        model = AutoModelForImageClassification.from_pretrained(
            cfg.age_model_id, revision=cfg.age_revision, trust_remote_code=True,
            torch_dtype=torch.float32).to("cpu").eval()
        offer_latest(outbox, ("progress", "WARMING MODELS - calibration not started"))
        timings = warm_age_models(detector, processor, model, torch,
                                  cfg.age_detector_imgsz)
        offer_latest(outbox, ("ready", timings))
        tracked_face = None
        while True:
            payload = inbox.get()
            if payload is None:
                break
            frame, captured_at, deadline = payload
            if time.monotonic() >= deadline:
                continue
            if time.monotonic() - captured_at > 1.0:
                offer_latest(outbox, ("progress", "STALE INPUT - waiting for fresh frame"))
                continue
            try:
                offer_latest(outbox, ("progress", "CHECKING FACE/BODY"))
                result = detector.predict(frame, conf=0.4, imgsz=cfg.age_detector_imgsz,
                                          device="cpu", verbose=False)[0]
                faces, persons = [], []
                if result.boxes is not None:
                    for box in result.boxes:
                        name = str(result.names[int(box.cls[0].item())]).lower()
                        conf = float(box.conf[0].item())
                        entry = {"box": tuple(box.xyxy[0].detach().cpu().numpy().astype(int)),
                                 "confidence": conf}
                        if name == "face" and conf >= 0.5:
                            faces.append(entry)
                        elif name == "person" and conf >= 0.4:
                            persons.append(entry)
                if time.monotonic() >= deadline:
                    continue
                if not faces:
                    offer_latest(outbox, ("progress", "NO FACE - face the camera"))
                    continue
                if tracked_face is None:
                    face = max(faces, key=lambda f: (f["box"][2]-f["box"][0]) *
                               (f["box"][3]-f["box"][1]))
                else:
                    face = max(faces, key=lambda f: box_iou(f["box"], tracked_face))
                    if box_iou(face["box"], tracked_face) < 0.15:
                        offer_latest(outbox, ("progress", "FACE MOVED - hold still"))
                        continue  # Do not silently pool another person's age.
                tracked_face = face["box"]
                person = match_person_to_face(tracked_face, persons)
                if person is None:
                    offer_latest(outbox, ("progress", "NO BODY - show head and torso"))
                    continue  # Preserve the checkpoint's paired face/body inference.
                face_crop = crop_box(frame, tracked_face, 0.08)
                body_crop = crop_box(frame, person["box"])
                if face_crop is None or body_crop is None:
                    offer_latest(outbox, ("progress", "FACE/BODY OUT OF VIEW"))
                    continue
                review = None
                if cfg.review_mode:
                    # Review crops remain local/in-memory; they are never saved.
                    review = {
                        "face": face_crop.copy(), "body": body_crop.copy(),
                        "captured_at": captured_at, "estimate": None}
                    offer_latest(outbox, ("review", review))
                # MiVOLO processor expects BGR crops, exactly as in the checkpoint.
                face_input = processor(images=[face_crop])["pixel_values"].to(
                    dtype=model.dtype, device="cpu")
                body_input = processor(images=[body_crop])["pixel_values"].to(
                    dtype=model.dtype, device="cpu")
                if time.monotonic() >= deadline:
                    continue
                offer_latest(outbox, ("progress", "ESTIMATING - keep still"))
                with torch.inference_mode():
                    output = model(faces_input=face_input, body_input=body_input)
                age = float(output.age_output[0].item())
                completed_at = time.monotonic()
                if completed_at <= deadline and np.isfinite(age) and 1 <= age <= 100:
                    offer_latest(outbox, ("sample", (age, completed_at)))
                    if review is not None:
                        offer_latest(outbox, ("review", {**review, "estimate": age}))
                elif completed_at <= deadline:
                    offer_latest(outbox, ("progress", "INVALID MODEL OUTPUT"))
            except Exception as exc:
                offer_latest(outbox, ("warning", str(exc)))
    except Exception as exc:
        offer_latest(outbox, ("failed", str(exc)))


class AgeController:
    def __init__(self, cfg):
        self.cfg = cfg
        self.ready = False
        self.locked = False
        self.age = None
        self.samples = []
        self.deadline = None
        self.last_submit = -float("inf")
        self.status = DeviceStatus("LOADING" if cfg.age_enabled else "DISABLED")
        ctx = multiprocessing.get_context("spawn")
        self.inbox = ctx.Queue(maxsize=1)
        self.outbox = ctx.Queue(maxsize=16)
        self.process = None
        self.state_lock = threading.RLock()
        self.timer = None
        self.last_issue = "no samples"
        self.review = None
        self.timings = None

    def start(self):
        if not self.cfg.age_enabled:
            self.locked = True
            return
        self.process = multiprocessing.get_context("spawn").Process(
            target=age_process, args=(self.cfg, self.inbox, self.outbox), daemon=True,
            name="age-estimator")
        self.process.start()

    def poll(self):
        with self.state_lock:
            self._poll()

    def _poll(self):
        if self.locked:
            return
        while True:
            try:
                kind, payload = self.outbox.get_nowait()
            except queue.Empty:
                break
            if kind == "ready":
                self.ready = True
                self.timings = payload
                self.status.set("READY")
                if isinstance(payload, dict):
                    LOG.info("Age warm-up complete: YOLO %.2fs, MiVOLO %.2fs; calibration not started",
                             payload["detector_seconds"], payload["mivolo_seconds"])
            elif kind == "sample" and self.deadline is not None:
                value, completed_at = payload
                if completed_at <= self.deadline:
                    self.samples.append(value)
                    self.status.set("MEASURING")
            elif kind == "review":
                self.review = payload
            elif kind == "progress":
                self.last_issue = payload
                self.status.set(payload)
            elif kind == "warning":
                LOG.warning("Age sample: %s", payload)
                self.last_issue = "inference error - see console"
                self.status.set(self.last_issue)
            elif kind == "failed":
                LOG.warning("Age disabled: %s", payload)
                self.lock_unknown("UNAVAILABLE")
                return
        if self.process is not None and not self.process.is_alive() and not self.ready:
            self.lock_unknown("UNAVAILABLE")
        elif self.deadline is not None and time.monotonic() >= self.deadline:
            self.age = calculate_final_age(self.samples)
            self.locked = True
            self.status.set("LOCKED" if self.age is not None else f"LOCKED UNKNOWN ({self.last_issue})")
            self._stop_process()
            LOG.info("Age locked: %s; valid samples: %d; heavy inference stopped",
                     f"{self.age:.1f}" if self.age is not None else "UNKNOWN", len(self.samples))

    def submit(self, frame, captured_at, frame_number, every=None):
        with self.state_lock:
            self._submit(frame, captured_at, frame_number, every)

    def _deadline_callback(self):
        with self.state_lock:
            if self.locked or self.deadline is None:
                return
            remaining = self.deadline - time.monotonic()
            if remaining > 0:
                # Windows timed waits may wake just before the monotonic
                # deadline. Re-arm instead of silently losing the only timer.
                self.timer = threading.Timer(remaining, self._deadline_callback)
                self.timer.daemon = True
                self.timer.start()
            else:
                self._poll()

    def _submit(self, frame, captured_at, frame_number, every=None):
        if self.locked or not self.ready:
            return
        now = time.monotonic()
        first_frame = self.deadline is None
        if first_frame:
            # Startup/model loading is outside calibration. Start on first live
            # frame, not program launch; camera loss does NOT pause the deadline.
            self.deadline = now + self.cfg.age_seconds
            self.last_issue = "no valid sample completed"
            self.status.set("MEASURING")
            # Deadline also fires if the main loop is inside a slow landmark call.
            self.timer = threading.Timer(self.cfg.age_seconds, self._deadline_callback)
            self.timer.daemon = True
            self.timer.start()
        every = every or self.cfg.age_every
        if ((first_frame or frame_number % every == 0) and now < self.deadline and
                now - self.last_submit >= self.cfg.age_min_interval):
            if offer_latest(self.inbox, (frame.copy(), captured_at, self.deadline)):
                self.last_submit = now

    def lock_unknown(self, reason):
        with self.state_lock:
            self.locked, self.age = True, None
            self.status.set(reason)
            self._stop_process()

    def _stop_process(self):
        if self.process is not None and self.process.pid is not None:
            if self.process.is_alive():
                self.process.terminate()  # Stops heavy in-flight inference at lock.
            self.process.join(timeout=0.05)

    def stop(self):
        with self.state_lock:
            if self.timer is not None:
                self.timer.cancel()
            self.locked = True
            self._stop_process()
            # A terminated consumer may leave a pending multiprocessing feeder.
            for q in (self.inbox, self.outbox):
                q.cancel_join_thread()
                q.close()


class TTSWorker:
    def __init__(self, cfg):
        self.cfg = cfg
        self.queue = queue.Queue(maxsize=4)
        self.status = DeviceStatus("OFF" if not cfg.tts_enabled else "STARTING")
        self.stop_event = threading.Event()
        self.speaking = threading.Event()
        self.microphone_active = threading.Event()
        self.audio_gate = threading.Lock()
        self.last_text, self.last_time = "", -float("inf")
        self.thread = threading.Thread(target=self._run, daemon=True, name="speaker")

    def start(self):
        if self.cfg.tts_enabled:
            self.thread.start()

    def submit(self, text):
        if not self.cfg.tts_enabled or not text.strip():
            return
        now = time.monotonic()
        if text == self.last_text and now - self.last_time < 2.0:
            return
        try:
            self.queue.put_nowait(text)
            self.last_text, self.last_time = text, now
        except queue.Full:
            self.status.set("BUSY (audio queue full)")

    def _run(self):
        engine = None
        pythoncom = None
        retry_at = 0.0
        try:
            if os.name == "nt":
                import pythoncom
                pythoncom.CoInitialize()
            while not self.stop_event.is_set():
                if engine is None:
                    if self.stop_event.wait(max(0.0, retry_at - time.monotonic())):
                        break
                    try:
                        import pyttsx3
                        engine = pyttsx3.init("sapi5" if os.name == "nt" else None)
                        engine.setProperty("rate", self.cfg.tts_rate)
                        engine.setProperty("volume", self.cfg.tts_volume)
                        if self.cfg.tts_voice_id:
                            engine.setProperty("voice", self.cfg.tts_voice_id)
                        self.status.set("READY")
                    except Exception as exc:
                        self.status.set("UNAVAILABLE")
                        LOG.warning("Speaker: %s", exc)
                        retry_at = time.monotonic() + 5
                        continue
                try:
                    text = self.queue.get(timeout=0.2)
                except queue.Empty:
                    continue
                # Pause new playback while the mic records; never block video.
                while not self.stop_event.is_set():
                    with self.audio_gate:
                        if not self.microphone_active.is_set():
                            self.speaking.set()
                            break
                    self.stop_event.wait(0.05)
                if self.stop_event.is_set():
                    break
                self.status.set("SPEAKING")
                try:
                    engine.say(text)
                    engine.runAndWait()
                    self.status.set("READY")
                except Exception as exc:
                    LOG.warning("Speaker playback: %s", exc)
                    self.status.set("UNAVAILABLE")
                    try:
                        engine.stop()
                    except Exception:
                        pass
                    engine = None
                    retry_at = time.monotonic() + 5
                finally:
                    self.speaking.clear()
        except Exception as exc:
            self.status.set("UNAVAILABLE")
            LOG.warning("Speaker initialization: %s", exc)
        finally:
            self.speaking.clear()
            if engine is not None:
                try:
                    engine.stop()
                except Exception:
                    pass
            if pythoncom is not None:
                pythoncom.CoUninitialize()

    def stop(self):
        self.stop_event.set()


class MicrophoneWorker:
    def __init__(self, cfg, tts):
        self.cfg, self.tts = cfg, tts
        self.requests = queue.Queue(maxsize=1)
        self.results = queue.Queue(maxsize=4)
        self.status = DeviceStatus("OFF" if not cfg.mic_enabled else "PRESS M")
        self.stop_event = threading.Event()
        self.busy = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True, name="microphone")

    def start(self):
        if self.cfg.mic_enabled:
            self.thread.start()

    def trigger(self):
        if not self.cfg.mic_enabled or self.busy.is_set():
            return
        if self.tts.speaking.is_set():
            self.status.set("WAIT FOR SPEAKER; press M again")
            return
        try:
            self.requests.put_nowait(True)
        except queue.Full:
            pass

    def _run(self):
        vosk_model = None
        while not self.stop_event.is_set():
            try:
                self.requests.get(timeout=0.2)
            except queue.Empty:
                continue
            self.busy.set()
            with self.tts.audio_gate:
                self.tts.microphone_active.set()
            try:
                # A speaker may have started between trigger() and dequeue.
                while self.tts.speaking.is_set():
                    if self.stop_event.wait(0.05):
                        return
                import speech_recognition as sr
                recognizer = sr.Recognizer()
                recognizer.operation_timeout = self.cfg.mic_network_timeout
                with sr.Microphone(device_index=self.cfg.mic_device_index,
                                   sample_rate=16000) as source:
                    self.status.set("CALIBRATING (keep quiet)")
                    recognizer.adjust_for_ambient_noise(source, duration=0.4)
                    self.status.set("LISTENING")
                    audio = recognizer.listen(source, timeout=self.cfg.mic_listen_timeout,
                                              phrase_time_limit=self.cfg.mic_phrase_limit)
                self.tts.microphone_active.clear()
                self.status.set("TRANSCRIBING")
                if self.cfg.stt_backend == "vosk":
                    from vosk import Model, KaldiRecognizer
                    path = resolve_path(self.cfg, self.cfg.vosk_model_dir)
                    if not path.is_dir():
                        raise FileNotFoundError(f"Offline Vosk model missing: {path}")
                    if vosk_model is None:
                        vosk_model = Model(str(path))
                    decoder = KaldiRecognizer(vosk_model, 16000)
                    decoder.AcceptWaveform(audio.get_raw_data(convert_rate=16000, convert_width=2))
                    text = json.loads(decoder.FinalResult()).get("text", "")
                else:
                    text = recognizer.recognize_google(audio, language=self.cfg.mic_language)
                if text.strip():
                    offer_latest(self.results, text.strip())
                    self.status.set("PRESS M")
                else:
                    self.status.set("NO SPEECH; press M again")
            except Exception as exc:
                # Timeout, unintelligible speech, network and missing mic are local faults.
                self.status.set("MIC/STT UNAVAILABLE; press M to retry")
                LOG.warning("Microphone/STT: %s", exc)
            finally:
                self.busy.clear()
                self.tts.microphone_active.clear()

    def stop(self):
        self.stop_event.set()


class OLEDBackend:
    """Hardware abstraction. Override open/write/close for another transport."""
    def open(self):
        pass

    def write(self, lines):
        raise NotImplementedError

    def close(self):
        pass


class ConsoleOLED(OLEDBackend):
    def write(self, lines):
        LOG.info("OLED fallback: %s", " | ".join(lines))


class SerialOLED(OLEDBackend):
    def __init__(self, cfg):
        self.cfg, self.connection = cfg, None

    def open(self):
        import serial
        self.connection = serial.Serial(self.cfg.oled_serial_port, self.cfg.oled_baud,
                                        timeout=0.2, write_timeout=0.4)

    def write(self, lines):
        payload = (json.dumps({"lines": lines}, ensure_ascii=True) + "\n").encode("utf-8")
        written = self.connection.write(payload)
        if written != len(payload):
            raise IOError("Incomplete serial OLED write")

    def close(self):
        if self.connection is not None:
            self.connection.close()


class HTTPOLED(OLEDBackend):
    def __init__(self, cfg):
        self.cfg = cfg

    def write(self, lines):
        import requests
        response = requests.post(self.cfg.oled_http_url, json={"lines": lines}, timeout=(1, 1))
        response.raise_for_status()
        response.close()


def wrap_oled(text, columns, rows):
    lines = []
    for line in text.splitlines():
        lines.extend(textwrap.wrap(line, width=columns, replace_whitespace=True,
                                   break_long_words=True, break_on_hyphens=False) or [""])
    if len(lines) > rows:
        lines = lines[:rows]
        lines[-1] = lines[-1][:max(0, columns - 3)] + "..."
    return lines


class OLEDWorker:
    def __init__(self, cfg):
        self.cfg = cfg
        self.queue = queue.Queue(maxsize=1)
        self.status = DeviceStatus("OFF" if cfg.oled_backend == "off" else "STARTING")
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True, name="oled")

    def start(self):
        if self.cfg.oled_backend != "off":
            self.thread.start()

    def submit(self, text):
        if self.cfg.oled_backend != "off":
            offer_latest(self.queue, wrap_oled(text, self.cfg.oled_columns, self.cfg.oled_rows))

    def _run(self):
        factory = {"console": ConsoleOLED, "serial": lambda: SerialOLED(self.cfg),
                   "http": lambda: HTTPOLED(self.cfg)}[self.cfg.oled_backend]
        backend, connected = factory(), False
        fallback = ConsoleOLED()
        last_lines, latest = None, None
        retry_at = 0.0
        try:
            while not self.stop_event.is_set():
                try:
                    latest = self.queue.get(timeout=0.1)
                except queue.Empty:
                    pass
                if latest is None:
                    continue
                if not connected and time.monotonic() >= retry_at:
                    try:
                        backend.open()
                        connected = True
                        last_lines = None
                        self.status.set(self.cfg.oled_backend.upper())
                    except Exception as exc:
                        self.status.set("FALLBACK (retrying)")
                        LOG.warning("OLED connection: %s", exc)
                        retry_at = time.monotonic() + 3
                if latest != last_lines:
                    try:
                        if connected:
                            backend.write(latest)
                        else:
                            fallback.write(latest)
                    except Exception as exc:
                        LOG.warning("OLED write: %s", exc)
                        connected = False
                        self.status.set("FALLBACK (retrying)")
                        retry_at = time.monotonic() + 3
                        try:
                            backend.close()
                        except Exception:
                            pass
                        backend = factory()
                        fallback.write(latest)
                    last_lines = latest
                self.stop_event.wait(0.15)  # Limit physical display refresh rate.
        finally:
            try:
                backend.close()
            except Exception:
                pass

    def stop(self):
        self.stop_event.set()


class LandmarkEngine:
    def __init__(self, cfg):
        import mediapipe as mp
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision
        self.mp = mp
        self.hand_mode = cfg.hand_mode
        self.hand, self.pose = None, None
        self.hand_status, self.pose_status = "READY", "READY"
        hand_path = resolve_path(cfg, "hand_landmarker.task")
        if not hand_path.is_file():
            raise FileNotFoundError(f"Required task file missing: {hand_path}")
        self.hand = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=str(hand_path)),
            running_mode=(vision.RunningMode.IMAGE if cfg.hand_mode == "image"
                          else vision.RunningMode.VIDEO), num_hands=1,
            min_hand_detection_confidence=cfg.hand_landmark_confidence,
            min_hand_presence_confidence=cfg.hand_landmark_confidence,
            min_tracking_confidence=cfg.hand_landmark_confidence))
        pose_path = resolve_path(cfg, "pose_landmarker.task")
        try:
            if not pose_path.is_file():
                raise FileNotFoundError(f"Optional pose task missing: {pose_path}")
            self.pose = vision.PoseLandmarker.create_from_options(vision.PoseLandmarkerOptions(
                base_options=mp_python.BaseOptions(model_asset_path=str(pose_path)),
                running_mode=vision.RunningMode.VIDEO, num_poses=1,
                min_pose_detection_confidence=cfg.pose_landmark_confidence,
                min_pose_presence_confidence=cfg.pose_landmark_confidence,
                min_tracking_confidence=cfg.pose_landmark_confidence))
        except Exception as exc:
            self.pose_status = "UNAVAILABLE"
            LOG.warning("Pose: %s", exc)
        self.last_timestamp = -1
        self.last_pose = None
        self.last_pose_at = 0.0
        self.error_at = 0.0

    def detect(self, frame, now, run_pose):
        import cv2
        timestamp = max(self.last_timestamp + 1, int(now * 1000))
        self.last_timestamp = timestamp
        image = self.mp.Image(image_format=self.mp.ImageFormat.SRGB,
                              data=np.ascontiguousarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
        try:
            hand_result = (self.hand.detect(image) if getattr(self, "hand_mode", "video") == "image"
                           else self.hand.detect_for_video(image, timestamp))
            self.hand_status = "READY"
        except Exception as exc:
            hand_result = None
            self.hand_status = "UNAVAILABLE"
            if now - self.error_at > 5:
                LOG.warning("Hand detector: %s", exc)
                self.error_at = now
        # A pose belongs to the image used to detect it. Do not attach an older
        # body's wrists/elbows to a different live frame between pose updates.
        self.last_pose = None
        if self.pose is not None and run_pose:
            try:
                self.last_pose = self.pose.detect_for_video(image, timestamp)
                self.last_pose_at = now
                self.pose_status = "READY"
            except Exception as exc:
                self.last_pose = None
                self.pose_status = "UNAVAILABLE"
                if now - self.error_at > 5:
                    LOG.warning("Pose detector: %s", exc)
                    self.error_at = now
        return hand_result, self.last_pose

    def close(self):
        for landmarker in (self.hand, self.pose):
            if landmarker is not None:
                try:
                    landmarker.close()
                except Exception:
                    pass


HAND_CONNECTIONS = [(0,1),(1,2),(2,3),(3,4),(0,5),(5,6),(6,7),(7,8),
                    (0,9),(9,10),(10,11),(11,12),(0,13),(13,14),(14,15),(15,16),
                    (0,17),(17,18),(18,19),(19,20),(5,9),(9,13),(13,17)]
POSE_CONNECTIONS = [(11,12),(11,13),(13,15),(12,14),(14,16)]


def draw_landmarks(frame, hand_result, pose_result, label_hand=False):
    import cv2
    h, w = frame.shape[:2]
    groups = []
    if hand_result is not None:
        groups.extend((hand, HAND_CONNECTIONS, (50, 230, 80), range(21), False)
                      for hand in hand_result.hand_landmarks if len(hand) == 21)
    if pose_result is not None and pose_result.pose_landmarks:
        groups.append((pose_result.pose_landmarks[0], POSE_CONNECTIONS,
                       (255, 210, 60), (0, 11, 12, 13, 14, 15, 16), True))
    for landmarks, connections, color, indices, is_pose in groups:
        points = []
        for point in landmarks:
            valid = (np.isfinite(point.x) and np.isfinite(point.y) and
                     0 <= point.x <= 1 and 0 <= point.y <= 1)
            if is_pose:
                for attr in ("visibility", "presence"):
                    score = getattr(point, attr, None)
                    if score is not None and (not np.isfinite(score) or score < 0.65):
                        valid = False
            points.append((min(w-1, int(point.x*w)), min(h-1, int(point.y*h)))
                          if valid else None)
        for a, b in connections:
            if max(a, b) < len(points) and points[a] is not None and points[b] is not None:
                cv2.line(frame, points[a], points[b], color, 2)
        for index in indices:
            if index < len(points) and points[index] is not None:
                cv2.circle(frame, points[index], 3, color, -1)
                if label_hand and not is_pose and index in (0, 4, 8, 12, 16, 20):
                    cv2.putText(frame, str(index), points[index], cv2.FONT_HERSHEY_SIMPLEX,
                                0.4, (255, 255, 255), 1, cv2.LINE_AA)


def render_age_review(review):
    """Show exact local source crops, independently of the moving live frame."""
    import cv2
    canvas = np.zeros((390, 640, 3), np.uint8)
    cv2.putText(canvas, "AGE INPUT REVIEW - latest sampled crops", (12, 25),
                cv2.FONT_HERSHEY_SIMPLEX, .55, (240, 240, 240), 1, cv2.LINE_AA)
    if review is None:
        cv2.putText(canvas, "Waiting for a usable face + body pair", (12, 70),
                    cv2.FONT_HERSHEY_SIMPLEX, .5, (230, 230, 230), 1, cv2.LINE_AA)
        return canvas
    for name, left in (("face", 10), ("body", 330)):
        crop = review[name]
        h, w = crop.shape[:2]
        scale = min(300 / w, 270 / h)
        thumbnail = cv2.resize(crop, (max(1, round(w*scale)), max(1, round(h*scale))))
        th, tw = thumbnail.shape[:2]
        canvas[65:65+th, left:left+tw] = thumbnail
        cv2.putText(canvas, f"{name}: source {w} x {h} pixels", (left, 53),
                    cv2.FONT_HERSHEY_SIMPLEX, .45, (230, 230, 230), 1, cv2.LINE_AA)
    estimate = review.get("estimate")
    text = "Estimate pending" if estimate is None else f"Model estimate on these crops: ~{estimate:.0f} years"
    cv2.putText(canvas, text, (12, 365), cv2.FONT_HERSHEY_SIMPLEX,
                .5, (230, 230, 230), 1, cv2.LINE_AA)
    return canvas


def wording_age(cfg, estimated_age):
    """Keep human-provided wording preferences separate from model output."""
    return cfg.age_override if cfg.age_override is not None else estimated_age


def render_ui(frame, lines):
    import cv2
    preview = cv2.resize(frame, (640, max(1, round(frame.shape[0] * 640 / frame.shape[1]))))
    canvas = np.zeros((max(720, preview.shape[0]), 1120, 3), np.uint8)
    canvas[:preview.shape[0], :640] = preview
    y = 25
    for line in lines:
        for part in textwrap.wrap(str(line), width=49, break_long_words=True) or [""]:
            if y > canvas.shape[0] - 12:
                break
            cv2.putText(canvas, part, (655, y), cv2.FONT_HERSHEY_SIMPLEX,
                        0.48, (225, 235, 240), 1, cv2.LINE_AA)
            y += 23
    return canvas


def download_tasks(cfg):
    import urllib.request
    urls = {
        "hand_landmarker.task": "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task",
        "pose_landmarker.task": "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task",
    }
    for name, url in urls.items():
        path = resolve_path(cfg, name)
        if path.is_file():
            print(f"Keeping existing file: {path}")
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".download")
        try:
            with urllib.request.urlopen(url, timeout=30) as response, temporary.open("wb") as dest:
                while True:
                    chunk = response.read(65536)
                    if not chunk:
                        break
                    dest.write(chunk)
            temporary.replace(path)
            print(f"Downloaded: {path}")
        finally:
            temporary.unlink(missing_ok=True)


def list_devices():
    try:
        import speech_recognition as sr
        for i, name in enumerate(sr.Microphone.list_microphone_names()):
            print(f"Mic {i}: {name}")
    except Exception as exc:
        print(f"Microphone listing unavailable: {exc}")
    try:
        import pyttsx3
        engine = pyttsx3.init()
        for voice in engine.getProperty("voices"):
            print(f"Voice: {voice.id} ({voice.name})")
        engine.stop()
    except Exception as exc:
        print(f"Voice listing unavailable: {exc}")


def run(cfg):
    import cv2
    cv2.setNumThreads(1)
    # Core recognition assets are checked before starting any device workers.
    isl = InstantISL(cfg)
    landmarks = LandmarkEngine(cfg)
    age = AgeController(cfg)
    tts, oled = TTSWorker(cfg), OLEDWorker(cfg)
    mic = MicrophoneWorker(cfg, tts)
    camera = LatestFrameCamera(cfg)
    smoother, builder, adapter = SignSmoother(cfg), TextBuilder(cfg), LanguageAdapter()
    stopped = False
    last_oled, last_oled_at, last_oled_key = "", 0.0, None
    reply, raw_sign, raw_conf = "", "NO HAND", 0.0
    stable_sign, stable_conf = "UNKNOWN", 0.0
    hands, poses, frame_number, last_id = 0, 0, 0, -1
    live_since = False
    fps_times = deque(maxlen=30)
    fps, latency_ms, smoothed_cost = 0.0, 0.0, 0.0
    pose_every, age_every = cfg.pose_every, cfg.age_every
    blank = np.zeros((480, 640, 3), np.uint8)
    preview = blank.copy()
    diagnostic_vector = np.zeros(154, np.float32)
    last_inference_warning = 0.0

    def publish(text, prefix, source="speech"):
        nonlocal reply, last_oled, last_oled_at, last_oled_key
        text = adapter.adapt(text, wording_age(cfg, age.age), source=source)
        if not text:
            return
        reply = text
        last_oled = f"{prefix}:\n{text}"
        last_oled_at = time.monotonic()
        last_oled_key = None
        oled.submit(last_oled)
        tts.submit(text)

    try:
        age.start()
        cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
        # Preload age before starting the camera session. All loading time is
        # excluded from the 10-second window. Q quits; S skips unavailable age.
        started_loading = time.monotonic()
        while not age.ready and not age.locked:
            age.poll()
            cv2.imshow(WINDOW, render_ui(blank, ["Loading YOLO + MiVOLO (CPU)",
                "First run downloads model weights.", "Camera calibration starts after loading.",
                "S: skip age; Q/Esc: quit", f"Age: {age.status.get()}"]))
            key = cv2.waitKey(30) & 0xFF
            if key in (27, ord("q")):
                stopped = True
                break
            if key == ord("s") or time.monotonic() - started_loading > cfg.age_startup_timeout:
                age.lock_unknown("UNAVAILABLE (startup skipped/timed out)")
        if stopped:
            return
        tts.start()
        mic.start()
        oled.start()
        camera.start()
        LOG.info("Ready: Space word; Enter sentence; M microphone; B/Backspace delete; C clear; Q quit")
        while not stopped:
            iteration_start = time.monotonic()
            age.poll()  # Runs even while camera is disconnected.
            try:
                while True:
                    publish(mic.results.get_nowait(), "Reply")
            except queue.Empty:
                pass
            frame, frame_id, received_at = camera.read()
            new_frame = frame is not None and frame_id != last_id
            if new_frame:
                if not live_since:
                    smoother.reset()
                live_since = True
                last_id = frame_id
                frame_number += 1
                if frame.shape[1] > cfg.max_width:
                    frame = cv2.resize(frame, (cfg.max_width,
                        max(1, round(frame.shape[0] * cfg.max_width / frame.shape[1]))))
                # Start the independent deadline before any expensive landmark
                # call. Inference latency must not delay or reset age locking.
                age.submit(frame, received_at, frame_number, age_every)
                inference_start = time.monotonic()
                hand_result, pose_result = landmarks.detect(frame, inference_start,
                                                           frame_number % pose_every == 0)
                hands = len(hand_result.hand_landmarks) if hand_result is not None else 0
                poses = len(pose_result.pose_landmarks) if pose_result is not None else 0
                diagnostic_vector = build_154_vector(hand_result, pose_result)
                raw_sign, raw_conf = "NO HAND", 0.0
                if hand_result is None:
                    raw_sign = "HAND UNAVAILABLE"
                elif hands:
                    try:
                        label, raw_conf = isl.predict(hand_result.hand_landmarks[0])
                        raw_sign = label if raw_conf >= cfg.confidence_threshold else "UNKNOWN"
                    except Exception as exc:
                        raw_sign, raw_conf = "UNKNOWN", 0.0
                        if inference_start - last_inference_warning > 5:
                            LOG.warning("ISL inference: %s", exc)
                            last_inference_warning = inference_start
                stable_sign, stable_conf = smoother.update(raw_sign, raw_conf, hands > 0)
                # Inference is too slow? Never append a stale sign to text.
                fresh_result = time.monotonic() - received_at <= cfg.camera_stale_seconds
                if fresh_result:
                    builder.observe(stable_sign, time.monotonic(), hands > 0,
                                    reliable=hand_result is not None)
                else:
                    smoother.reset()
                    builder.observe("UNKNOWN", time.monotonic(), False, reliable=False)
                    stable_sign, stable_conf, raw_sign, raw_conf = "UNKNOWN", 0.0, "STALE", 0.0
                age.poll()
                latency_ms = (time.monotonic() - received_at) * 1000
                cost = time.monotonic() - inference_start
                smoothed_cost = cost if not smoothed_cost else 0.9 * smoothed_cost + 0.1 * cost
                # Reduce pose first, age next; keep current-frame hand points visible.
                overloaded = smoothed_cost > 1.0 / cfg.target_fps
                pose_every = min(12, max(cfg.pose_every, 6)) if overloaded else cfg.pose_every
                severe = smoothed_cost > 2.0 / cfg.target_fps
                age_every = max(cfg.age_every, 8) if severe else cfg.age_every
                preview = frame.copy()
                draw_landmarks(preview, hand_result, pose_result if cfg.show_pose else None,
                               label_hand=cfg.review_mode)
                fps_times.append(time.monotonic())
                if len(fps_times) >= 2:
                    fps = (len(fps_times) - 1) / max(0.001, fps_times[-1] - fps_times[0])
            elif frame is None:
                live_since = False
                smoother.reset()
                builder.observe("UNKNOWN", time.monotonic(), False, reliable=False)
                raw_sign, raw_conf, stable_sign, stable_conf = "UNKNOWN", 0.0, "UNKNOWN", 0.0
                hands, poses, fps = 0, 0, 0.0
                fps_times.clear()
                preview = blank.copy()
            age_text = (f"{age.age:.1f} ({age_group(age.age)})" if age.age is not None else "UNKNOWN")
            countdown = max(0.0, age.deadline - time.monotonic()) if age.deadline else cfg.age_seconds
            age_line = (f"ESTIMATED AGE LOCKED: {age_text}" if age.locked else
                        f"AGE: measuring {countdown:.1f}s; samples {len(age.samples)}")
            camera_status = "LIVE" if frame is not None else "CAMERA RECONNECTING"
            if time.monotonic() - last_oled_at > 4:
                # Send only meaningful display changes, never a continuous backlog.
                state_key = (age_line.split("; samples")[0] if age.locked else "MEASURING",
                             raw_sign, builder.text, camera_status)
                if state_key != last_oled_key:
                    oled.submit(f"Age: {age_text}\nSign: {raw_sign}\nText:\n{builder.text[-100:]}")
                    last_oled_key = state_key
            lines = [age_line, f"Age status: {age.status.get()}",
                     f"ISL: {raw_sign}", f"Confidence: {raw_conf:.0%}",
                     f"Stable: {stable_sign} ({stable_conf:.0%})", "TEXT: " + builder.text[-100:],
                     "Reply: " + reply[-100:], f"Hand: {hands} | Pose: {poses}",
                     f"Hand/Pose: {landmarks.hand_status}/{landmarks.pose_status}",
                     f"FPS: {fps:.1f} | Host latency: {latency_ms:.0f}ms",
                     "Camera: " + camera_status, "Speaker: " + tts.status.get(),
                     "Mic: " + mic.status.get(), "OLED: " + oled.status.get(),
                     "Space: word | Enter: sentence | M: mic",
                     "B/Backspace: delete | C: clear | Q: quit",
                     "Green: hand | Blue: visible current pose"]
            if cfg.age_override is not None:
                lines.insert(2, f"Wording: {age_group(cfg.age_override)} (USER SET {cfg.age_override:g})")
            else:
                lines.insert(2, "Age is a model estimate, not verified age")
            if age.samples:
                lines.insert(3, f"Samples: {len(age.samples)} | observed {min(age.samples):.0f}-{max(age.samples):.0f} years")
            else:
                lines.insert(3, "Valid age samples: 0")
            if cfg.review_mode:
                cv2.imshow("Age input review", render_age_review(age.review))
            cv2.imshow(WINDOW, render_ui(preview, lines))
            key = cv2.waitKey(1) & 0xFF
            if key in (27, ord("q")):
                stopped = True
            elif key == ord("m"):
                mic.trigger()
            elif key == 32:
                word = builder.text.rstrip().split(" ")[-1] if builder.text.strip() else ""
                if builder.command("SPACE"):
                    publish(word, "You said", source="isl")
            elif key in (10, 13):
                publish(builder.text, "You said", source="isl")
            elif key in (8, 127, ord("b")):
                builder.command("BACKSPACE")
            elif key == ord("c"):
                builder.command("CLEAR")
                reply = ""
                last_oled_at = 0.0
            if cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                stopped = True
            # No busy-spin while waiting for new frames; cap processed FPS.
            remaining = 1.0 / cfg.target_fps - (time.monotonic() - iteration_start)
            if remaining > 0:
                time.sleep(min(0.05, remaining))
    finally:
        camera.stop()
        mic.stop()
        tts.stop()
        oled.stop()
        age.stop()
        landmarks.close()
        cv2.destroyAllWindows()


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-dir", default=str(BASE))
    parser.add_argument("--stream-url", default=Config.stream_url)
    parser.add_argument("--no-age", action="store_true")
    parser.add_argument("--no-tts", action="store_true")
    parser.add_argument("--no-mic", action="store_true")
    parser.add_argument("--mic-index", type=int)
    parser.add_argument("--language", default="en-IN")
    parser.add_argument("--stt", choices=("google", "vosk"), default="google")
    parser.add_argument("--vosk-model", default=Config.vosk_model_dir)
    parser.add_argument("--voice-id")
    parser.add_argument("--oled", choices=("console", "serial", "http", "off"), default="console")
    parser.add_argument("--oled-port", default="COM5")
    parser.add_argument("--oled-url", default=Config.oled_http_url)
    parser.add_argument("--confidence", type=float, default=0.65)
    parser.add_argument("--fps", type=float, default=20)
    parser.add_argument("--hand-mode", choices=("video", "image"), default="video")
    parser.add_argument("--hand-confidence", type=float, default=0.65)
    parser.add_argument("--hide-pose", action="store_true")
    parser.add_argument("--review", action="store_true", help="Show local face/body crops and numbered hand anchors")
    parser.add_argument("--age-override", type=float, help="User-provided age for wording; model estimate remains visible")
    parser.add_argument("--list-devices", action="store_true")
    parser.add_argument("--download-tasks", action="store_true")
    args = parser.parse_args()
    if not 0 < args.confidence <= 1 or args.fps <= 0:
        parser.error("confidence must be in (0,1] and fps > 0")
    if not 0 < args.hand_confidence <= 1:
        parser.error("hand-confidence must be in (0,1]")
    if args.age_override is not None and not 1 <= args.age_override <= 100:
        parser.error("age-override must be between 1 and 100")
    cfg = Config(project_dir=str(Path(args.project_dir).resolve()), stream_url=args.stream_url,
                 age_enabled=not args.no_age, tts_enabled=not args.no_tts,
                 mic_enabled=not args.no_mic, mic_device_index=args.mic_index,
                 mic_language=args.language, stt_backend=args.stt,
                 vosk_model_dir=args.vosk_model, tts_voice_id=args.voice_id,
                 oled_backend=args.oled, oled_serial_port=args.oled_port,
                 oled_http_url=args.oled_url, confidence_threshold=args.confidence,
                 target_fps=args.fps, hand_mode=args.hand_mode,
                 hand_landmark_confidence=args.hand_confidence, show_pose=not args.hide_pose,
                 review_mode=args.review, age_override=args.age_override)
    return args, cfg


def main():
    multiprocessing.freeze_support()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args, cfg = parse_args()
    try:
        if args.download_tasks:
            download_tasks(cfg)
        elif args.list_devices:
            list_devices()
        else:
            run(cfg)
    except KeyboardInterrupt:
        return 0
    except Exception as exc:
        LOG.error("Startup failed: %s", exc)
        LOG.error("Check RUN_ME.md, installed packages and --project-dir model paths.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
