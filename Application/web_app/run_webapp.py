"""Local SIGNA prototype server with live, in-memory Phase 2 recognition."""
from __future__ import annotations

import argparse
from collections import deque
import json
import ipaddress
import logging
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
import requests
from urllib.parse import parse_qs, urlsplit, urlunsplit
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from microphone import MicrophoneError, MicrophoneService
from speaker_output import synthesize_wav

APP = Path(__file__).resolve().parent
def load_settings():
    settings = json.loads((APP / "settings.json").read_text(encoding="utf-8"))
    scheme = str(settings.get("camera_stream_scheme", "http"))
    port = int(settings.get("camera_stream_port", 80))
    path = str(settings.get("camera_stream_path", "/stream"))
    if not path.startswith("/"):
        path = "/" + path
    host = str(settings.get("esp32_ip", "")).strip()
    if not host:
        raise ValueError("settings.json esp32_ip is required")
    authority = host if port == (443 if scheme == "https" else 80) else f"{host}:{port}"
    settings["camera_stream_url"] = urlunsplit((scheme, authority, path, "", ""))
    return settings


def probe_camera_status(stream_url: str) -> dict:
    """Make one short request to the camera status endpoint, never the MJPEG stream."""
    parsed=urlsplit(str(stream_url))
    if parsed.scheme not in ("http","https") or not parsed.hostname:
        return {"connected":False,"status":"Camera address is not configured","error":"Enter a camera stream URL first."}
    try:
        address=ipaddress.ip_address(parsed.hostname)
        if address.version!=4 or not address.is_private:
            return {"connected":False,"status":"Camera must use a private IPv4 address","error":"The configured ESP32 address is not a private IPv4 address."}
    except ValueError:
        return {"connected":False,"status":"Camera address must be a private IP","error":"Enter the ESP32's current private IPv4 address."}
    status_url=urlunsplit((parsed.scheme,parsed.netloc,"/status","",""))
    try:
        response=requests.get(status_url,timeout=(1.5,2.5),allow_redirects=False)
        response.raise_for_status()
        try: data=response.json()
        except (ValueError, requests.exceptions.JSONDecodeError): data={"response":response.text[:300]}
        ready=data.get("camera_ready") is not False
        return {"connected":bool(ready),"status":"Camera connected" if ready else "Camera responded but is not ready",
                "http_status":response.status_code,"camera":data}
    except requests.Timeout:
        return {"connected":False,"status":"Camera status request timed out","error":"The ESP32 did not answer its status request in time."}
    except requests.RequestException as exc:
        return {"connected":False,"status":"Camera unavailable","error":str(exc)}


def available_speech_models(application_dir: Path, settings: dict) -> list[dict]:
    """List only local Vosk models present on disk; no cloud language is implied."""
    root=(application_dir/"web_app"/"speech_models").resolve()
    if not root.is_dir(): return []
    entries=[]
    codes=(("en-in","en-IN"),("en-us","en-US"),("en-gb","en-GB"),
           ("hindi","hi-IN"),("-hi-","hi-IN"),("kannada","kn-IN"))
    for folder in sorted(root.iterdir()):
        if not folder.is_dir() or not (folder/"conf").is_dir() or not (folder/"am").is_dir(): continue
        name=folder.name.lower(); language=next((code for needle,code in codes if needle in name),None)
        if language:
            entries.append({"language":language,"model_path":str(folder.relative_to(application_dir).as_posix()),"name":folder.name})
    return entries


SETTINGS = load_settings()
DEFAULT_APPLICATION = APP.parent.resolve()
def default_project_dir():
    configured=os.environ.get("SIGNA_PROJECT_DIR")
    if configured: return Path(configured).expanduser()
    candidates=(Path.home()/"OneDrive"/"Desktop"/"ISL_Project",Path.home()/"Desktop"/"ISL_Project")
    return next((path for path in candidates if path.is_dir()),candidates[0])
DEFAULT_PROJECT = default_project_dir()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
AUDIO_SETTINGS_PATH = APP / "audio_output_settings.json"
AUDIO_MODES = {"laptop", "both", "text", "dfr1154"}

def load_audio_settings():
    try: data = json.loads(AUDIO_SETTINGS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError): data = {}
    result = {"direction_a": data.get("direction_a", "laptop"),
              "direction_b": data.get("direction_b", "dfr1154")}
    # Old browser settings may still contain the retired DFPlayer output name.
    # Preserve the user's intent by mapping it to the DFR1154 onboard speaker.
    result = {key: ("dfr1154" if value == "dfplayer" else value)
              for key, value in result.items()}
    for key in ("direction_a", "direction_b"):
        if result[key] not in AUDIO_MODES: result[key] = "text"
    return result

def save_audio_settings(data):
    current = load_audio_settings()
    for key in ("direction_a", "direction_b"):
        if key in data:
            mode = str(data[key])
            if mode not in AUDIO_MODES: raise ValueError(f"Invalid audio output mode for {key}.")
            current[key] = mode
    temp = AUDIO_SETTINGS_PATH.with_suffix(".tmp")
    temp.write_text(json.dumps(current, indent=2) + "\n", encoding="utf-8")
    temp.replace(AUDIO_SETTINGS_PATH)
    return current

def validate_output_voice(voice_name: str, language: str):
    language = str(language or "en-IN").strip().lower()
    expected = language.split("-")[0]
    if expected not in {"en", "hi", "kn", "ta", "te"}:
        raise ValueError(f"Speech output language {language!r} is not supported by this local SIGNA voice selector.")
    voices = __import__("speaker_output").installed_voices()
    selected = next((voice for voice in voices if voice["name"] == voice_name), None) if voice_name else None
    if selected and not selected["language"].lower().startswith(expected):
        raise ValueError(f"Selected Windows voice speaks {selected['language'] or 'an unknown language'}, not {language}. Text is preserved; select a matching installed voice.")
    if selected is None and voice_name:
        raise ValueError("The selected Windows speech voice is no longer installed.")
    if not selected:
        matching = [voice for voice in voices if voice["language"].lower().startswith(expected)]
        if not matching:
            raise ValueError(f"No installed Windows System.Speech voice supports {language}. Text remains available; install a matching voice first.")
        return matching[0]["name"]
    return selected["name"]


class LaptopWebcam:
    """Local webcam reader using the same latest-frame interface as the MJPEG source."""
    def __init__(self, index=0):
        import cv2
        self.cv2 = cv2
        self.index = int(index)
        backend = cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY
        self.capture = cv2.VideoCapture(self.index, backend)
        if not self.capture.isOpened():
            self.capture.release()
            raise RuntimeError(f"Could not open laptop camera {self.index}. Check camera privacy settings and close other camera apps.")
        try:
            self.capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass
        self.condition = threading.Condition()
        self.stop_event = threading.Event()
        self.sequence = 0
        self.latest = None
        self.last_frame_at = None
        self.failures = 0
        self.thread = None

    def start(self):
        self.thread = threading.Thread(target=self._read_loop, name="SIGNA-laptop-webcam", daemon=True)
        self.thread.start()
        return self

    def _read_loop(self):
        from dfr1154_camera import FramePacket
        while not self.stop_event.is_set():
            ok, frame = self.capture.read()
            now = time.monotonic()
            if not ok or frame is None:
                self.failures += 1
                self.stop_event.wait(.05)
                continue
            with self.condition:
                self.sequence += 1
                self.last_frame_at = now
                self.latest = FramePacket(frame, self.sequence, 0, now, now, None)
                self.condition.notify_all()

    def read(self, after=0, timeout=1.0):
        deadline = time.monotonic() + timeout
        with self.condition:
            while not self.stop_event.is_set():
                if self.latest is not None and self.latest.sequence > after:
                    if time.monotonic() - self.latest.received_at <= 1.5:
                        return self.latest
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                self.condition.wait(remaining)
        return None

    def stats(self):
        active = self.last_frame_at is not None and time.monotonic() - self.last_frame_at <= 1.5
        return {"state": "streaming" if active else "connecting",
                "received": self.sequence, "decoded": self.sequence,
                "decode_errors": self.failures, "last_error": None,
                "content_type": "Laptop webcam"}

    def stop(self):
        self.stop_event.set()
        with self.condition:
            self.condition.notify_all()
        self.capture.release()
        if self.thread is not None:
            self.thread.join(timeout=2.0)


def hand_features(result):
    import numpy as np
    slots = np.zeros((2, 64), np.float32)
    if result is not None:
        for side, slot in zip(("left", "right"), slots):
            matches = [hand for hand, categories in zip(result.hand_landmarks, result.handedness)
                       if categories and categories[0].category_name.lower() == side]
            if len(matches) != 1 or len(matches[0]) != 21:
                continue
            points = np.asarray([(p.x, p.y, p.z) for p in matches[0]], np.float32)
            if np.isfinite(points).all() and np.any(points != points[0]):
                slot[0] = 1
                slot[1:] = points.ravel()
    return slots.ravel()


def pose_anchor(result, aspect):
    import numpy as np
    if result is None or not result.pose_landmarks:
        return np.zeros(3, np.float32)
    left, right = (result.pose_landmarks[0][index] for index in (11, 12))
    coords = np.asarray([(point.x, point.y * aspect) for point in (left, right)], np.float32)
    scale = np.linalg.norm(coords[0] - coords[1])
    if min(left.visibility, right.visibility) < .45 or not np.isfinite(coords).all() or scale < .04:
        return np.zeros(3, np.float32)
    return np.asarray((*coords.mean(axis=0), scale), np.float32)


HAND_CONNECTIONS = ((0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8),
                    (5, 9), (9, 10), (10, 11), (11, 12), (9, 13), (13, 14), (14, 15),
                    (15, 16), (13, 17), (0, 17), (17, 18), (18, 19), (19, 20))
POSE_CONNECTIONS = ((11, 12), (11, 13), (13, 15), (12, 14), (14, 16),
                    (11, 23), (12, 24), (23, 24))


def draw_landmarks(frame, hand_result, pose_result, cv2_module=None):
    """Return a preview-only overlay; never modify the recognition frame."""
    if cv2_module is None:
        import cv2 as cv2_module
    annotated = frame.copy()
    height, width = annotated.shape[:2]

    def point(landmark):
        return (max(0, min(width - 1, round(landmark.x * width))),
                max(0, min(height - 1, round(landmark.y * height))))

    if hand_result is not None:
        for landmarks in getattr(hand_result, "hand_landmarks", ()):
            for first, second in HAND_CONNECTIONS:
                cv2_module.line(annotated, point(landmarks[first]), point(landmarks[second]),
                                (40, 220, 255), 2, cv2_module.LINE_AA)
            for landmark in landmarks:
                cv2_module.circle(annotated, point(landmark), 3, (30, 70, 255), -1, cv2_module.LINE_AA)
    if pose_result is not None and getattr(pose_result, "pose_landmarks", None):
        landmarks = pose_result.pose_landmarks[0]
        for first, second in POSE_CONNECTIONS:
            if min(float(landmarks[first].visibility), float(landmarks[second].visibility)) >= .35:
                cv2_module.line(annotated, point(landmarks[first]), point(landmarks[second]),
                                (80, 255, 100), 2, cv2_module.LINE_AA)
        for index in (11, 12, 13, 14, 15, 16, 23, 24):
            if float(landmarks[index].visibility) >= .35:
                cv2_module.circle(annotated, point(landmarks[index]), 4,
                                  (80, 255, 100), -1, cv2_module.LINE_AA)
    return annotated


class PredictionStabilizer:
    """Require repeated matching model outputs above the configured raw-score gap."""
    def __init__(self, windows: int, minimum_margin: float):
        self.windows = max(1, int(windows))
        self.minimum_margin = float(minimum_margin)
        self.recent = deque(maxlen=self.windows)
        self.uncertain = False

    def reset(self):
        self.recent.clear()
        self.uncertain = False

    def observe(self, label: str, margin: float) -> bool:
        margin = float(margin)
        self.uncertain = margin < self.minimum_margin
        if self.uncertain:
            self.recent.clear()
            return False
        self.recent.append((label, margin))
        return (len(self.recent) == self.windows
                and len({item[0] for item in self.recent}) == 1
                and all(item[1] >= self.minimum_margin for item in self.recent))


def capture_is_eligible(stable, label, acknowledged, now, last_capture_by_label, cooldown):
    """Require a stable, unacknowledged label outside its repeat cooldown."""
    return bool(stable and label and label != acknowledged
                and now - last_capture_by_label.get(label, -float("inf")) >= cooldown)


def current_hand_detected(hand_vector):
    """Check the current sampled frame, never old rows in the rolling window."""
    return bool(len(hand_vector) >= 65 and (hand_vector[0] or hand_vector[64]))


class LiveRecognizer:
    """Run the pilot on a rolling RAM-only window from an MJPEG camera."""
    def __init__(self, application_dir: Path, project_dir: Path, settings=None):
        self.application_dir = application_dir.resolve()
        self.project_dir = project_dir.resolve()
        self.settings = dict(SETTINGS if settings is None else settings)
        configured_model = Path(self.settings.get("model_path", "../ml/training/phase2/pilot_model.npz"))
        self.model_path = configured_model if configured_model.is_absolute() else self.application_dir / configured_model
        for path in (self.model_path,
                     self.project_dir / "hand_landmarker.task", self.project_dir / "pose_landmarker.task"):
            if not path.is_file():
                raise FileNotFoundError(f"Required model/task file missing: {path}")
        sys.path.insert(0, str(self.application_dir))
        sys.path.insert(0, str(self.application_dir.parent / "ml" / "isl_core"))
        from dual_isl_v1.pilot import PilotModel
        self.model = PilotModel(self.model_path)
        if tuple(self.model.labels) != tuple(self.settings["model_labels"]):
            raise ValueError(f"settings.json model_labels do not match {self.model_path}")
        for key in ("age_seconds", "auto_finish_seconds", "rolling_buffer_seconds", "sample_fps",
                    "inference_interval_seconds", "stability_windows", "minimum_tracked_frames",
                    "minimum_tracked_seconds", "capture_cooldown_seconds",
                    "hand_confidence", "pose_confidence", "pose_every"):
            value = float(self.settings[key])
            if not (value > 0 and value < float("inf")):
                raise ValueError(f"settings.json {key} must be positive and finite")
        if float(self.settings["minimum_score_margin"]) < 0:
            raise ValueError("settings.json minimum_score_margin must be nonnegative")
        self.lock = threading.RLock()
        self.stop_event = None
        self.thread = None
        self.camera = None
        self.latest_preview_frame = None
        self.acknowledged = None
        self.last_capture_by_label = {}
        self.age = None
        self.session_age_category = None
        self.age_config = None
        self.recalibration_requested = threading.Event()
        self.hardware = {"status": "Not configured", "acknowledged": False}
        self.state = {"running": False, "status": "Ready", "prediction": None,
                      "stable": False, "labels": list(self.model.labels), "frames": 0,
                      "window_seconds": 0, "saved_video": False, "error": None,
                      "camera_connected": False, "frames_received": 0, "frames_decoded": 0,
                      "hand_landmarks_detected": False, "hand_frames": 0,
                      "pose_landmarks_detected": False, "pose_frames": 0,
                      "hand_detections_total": 0, "latest_hand_count": 0,
                      "latest_pose_detected": False, "pose_anchor_frames": 0,
                      "landmark_errors": 0,
                      "last_landmark_error": None, "frame_shape": None,
                      "frame_dtype": None, "frame_grayscale": None,
                      "mp_input_status": "Waiting for camera", "tasks_status": "Not started",
                      "model_loaded": True, "recognition_active": False,
                      "age_status": "Not started", "age_locked": False,
                      "age_estimate": None, "age_category": None,
                      "age_sample_range": None, "age_samples": 0, "score_margin": None,
                      "uncertain": False,
                      "minimum_score_margin": float(self.settings["minimum_score_margin"]),
                      "age_seconds": float(self.settings["age_seconds"]),
                      "camera_startup_ms": None, "first_frame_ms": None,
                      "hand_task_init_ms": None, "pose_task_init_ms": None,
                      "age_model_startup_ms": None, "age_detector_warmup_ms": None,
                      "age_mivolo_warmup_ms": None, "age_calibration_elapsed_seconds": 0.0,
                      "frame_processing_ms": None, "landmark_processing_ms": None,
                      "inference_ms": None, "stabilization_ms": None,
                      "auto_finish_seconds": float(self.settings["auto_finish_seconds"])}

    def save_camera_stream(self, stream_url: str, camera_source: str = "mjpeg"):
        if camera_source not in ("webcam", "mjpeg"):
            raise ValueError("Choose Laptop webcam or Wi-Fi camera")
        stream_url = str(stream_url).strip()
        parsed = urlsplit(stream_url) if stream_url else None
        if camera_source == "mjpeg" and not parsed:
            raise ValueError("Enter a full HTTP(S) camera stream URL")
        if parsed and (parsed.scheme not in ("http","https") or not parsed.hostname):
            raise ValueError("Enter a full HTTP(S) camera stream URL")
        settings_path = self.application_dir / "web_app" / "settings.json"
        with self.lock:
            updated = dict(self.settings)
            if parsed:
                updated["camera_stream_scheme"] = parsed.scheme
                updated["camera_stream_port"] = parsed.port or (443 if parsed.scheme == "https" else 80)
                updated["camera_stream_path"] = (parsed.path or "/stream") + (f"?{parsed.query}" if parsed.query else "")
                try:
                    address = ipaddress.ip_address(parsed.hostname)
                    if address.version == 4 and address.is_private:
                        updated["esp32_ip"] = str(address)
                except ValueError:
                    pass
                updated["camera_stream_url"] = stream_url
            elif camera_source == "mjpeg":
                raise ValueError("Enter a full HTTP(S) camera stream URL")
            else:
                updated["camera_stream_url"] = stream_url
            updated["camera_source"] = camera_source
            temp_path = settings_path.with_suffix(".json.tmp")
            persisted = {key: value for key, value in updated.items() if key != "camera_stream_url"}
            temp_path.write_text(json.dumps(persisted, indent=2) + "\n", encoding="utf-8")
            temp_path.replace(settings_path)
            self.settings = updated
        return {"saved": True, "camera_stream_url": stream_url,
                "camera_source": camera_source}

    def snapshot(self):
        with self.lock:
            state = dict(self.state)
            age = self.age
            age_seconds = float(self.settings["age_seconds"])
            minimum_score_margin = float(self.settings["minimum_score_margin"])
        state["age_remaining"] = (max(0.0, age.deadline - time.monotonic())
                                  if age is not None and age.deadline is not None and not age.locked
                                  else None)
        state["age_seconds"] = age_seconds
        state["minimum_score_margin"] = minimum_score_margin
        return state

    def save_age_duration(self, seconds):
        try:
            seconds = float(seconds)
        except (TypeError, ValueError) as exc:
            raise ValueError("Age calibration duration must be a number between 5 and 30 seconds") from exc
        if not 5 <= seconds <= 30:
            raise ValueError("Age calibration duration must be between 5 and 30 seconds")
        with self.lock:
            updated = dict(self.settings)
            updated["age_seconds"] = seconds
            settings_path = self.application_dir / "web_app" / "settings.json"
            temp_path = settings_path.with_suffix(".json.tmp")
            persisted = {key: value for key, value in updated.items() if key != "camera_stream_url"}
            temp_path.write_text(json.dumps(persisted, indent=2) + "\n", encoding="utf-8")
            temp_path.replace(settings_path)
            self.settings = updated
            if self.age_config is not None:
                self.age_config.age_seconds = seconds
            self.state["age_seconds"] = seconds
        return {"saved": True, "age_seconds": seconds,
                "status": "Saved · applies to the next age calibration"}

    def start(self, stream_url: str, camera_source: str | None = None):
        from urllib.parse import urlsplit
        camera_source = camera_source or self.settings.get("camera_source", "mjpeg")
        if camera_source not in ("webcam", "mjpeg"):
            raise ValueError("Choose Laptop webcam or Wi-Fi camera")
        if camera_source == "mjpeg":
            parsed = urlsplit(stream_url)
            if parsed.scheme not in ("http", "https") or not parsed.hostname:
                raise ValueError("Enter a full HTTP(S) camera stream URL")
        else:
            stream_url = f"webcam://{int(self.settings.get('webcam_index', 0))}"
        with self.lock:
            if self.state["running"]:
                if (self.state.get("stream_url") == stream_url
                        and self.state.get("camera_source") == camera_source):
                    return self.snapshot()
                raise RuntimeError("Stop live recognition before changing the camera URL")
            self.stop_event = threading.Event()
            self.acknowledged = None
            self.last_capture_by_label.clear()
            from dual_isl_v1.age_runtime import AgeController
            from dual_isl_v1.reference_runtime import Config
            age_scratch = Path(tempfile.gettempdir()) / "signa-age-runtime"
            cfg = Config(project_dir=str(age_scratch), stream_url=stream_url,
                         age_enabled=True, age_seconds=float(self.settings["age_seconds"]), age_every=4,
                         age_min_interval=.35, age_detector_imgsz=416,
                         age_startup_timeout=180.0,
                         age_model_id=str(self.project_dir / "MiVOLO" / "models" / "mivolo_v2"),
                         detector_file=str(self.project_dir / "MiVOLO" / "models" / "yolov8x_person_face.pt"),
                         hand_mode="video", pose_every=3, tts_enabled=False,
                         mic_enabled=False, oled_backend="off")
            self.age_config = cfg
            self.session_age_category = None
            self.recalibration_requested.clear()
            os.environ.setdefault("HF_HUB_OFFLINE", "1")
            self.age = AgeController(cfg)
            self.session_started_at = time.monotonic()
            self.age_models_started_at = self.session_started_at
            self.age.start()
            self.state.update(running=True, status="Connecting to camera", prediction=None,
                              stable=False, frames=0, window_seconds=0, error=None,
                              stream_url=stream_url, camera_source=camera_source,
                              camera_connected=False,
                              frames_received=0, frames_decoded=0, hand_landmarks_detected=False,
                              hand_frames=0, pose_landmarks_detected=False, pose_frames=0,
                              hand_detections_total=0, latest_hand_count=0,
                              latest_pose_detected=False, pose_anchor_frames=0, landmark_errors=0,
                              last_landmark_error=None, frame_shape=None, frame_dtype=None,
                              frame_grayscale=None, mp_input_status="Waiting for camera",
                              tasks_status="Loading hand and pose tasks",
                              recognition_active=False, age_status="Warming age models",
                              age_locked=False, age_estimate=None, age_category=None,
                              age_sample_range=None, age_samples=0, score_margin=None,
                              uncertain=False,
                              minimum_score_margin=float(self.settings["minimum_score_margin"]),
                              age_seconds=float(self.settings["age_seconds"]),
                              camera_startup_ms=None, first_frame_ms=None,
                              hand_task_init_ms=None, pose_task_init_ms=None,
                              age_model_startup_ms=None, age_detector_warmup_ms=None,
                              age_mivolo_warmup_ms=None, age_calibration_elapsed_seconds=0.0,
                              frame_processing_ms=None, landmark_processing_ms=None,
                              inference_ms=None, stabilization_ms=None)
            self.thread = threading.Thread(target=self._run,
                                           args=(stream_url, camera_source, self.stop_event),
                                           daemon=True, name="SIGNA-live-recognition")
            self.thread.start()
        return self.snapshot()

    def serve_preview(self, handler):
        import cv2
        deadline = time.monotonic() + 8.0
        while True:
            with self.lock:
                camera, stop_event = self.camera, self.stop_event
            if camera is not None or stop_event is None or stop_event.is_set() or time.monotonic() >= deadline:
                break
            time.sleep(.1)
        if camera is None or stop_event is None:
            payload = b"Camera is not started"
            handler.send_response(503)
            handler.send_header("Content-Type", "text/plain; charset=utf-8")
            handler.send_header("Content-Length", str(len(payload)))
            handler.end_headers()
            handler.wfile.write(payload)
            return
        handler.send_response(200)
        handler.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        handler.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        handler.send_header("Connection", "close")
        handler.end_headers()
        after = 0
        try:
            while not stop_event.is_set():
                packet = camera.read(after=after, timeout=.8)
                if packet is None:
                    continue
                after = packet.sequence
                frame = packet.frame
                with self.lock:
                    preview_frame = self.latest_preview_frame
                if preview_frame is not None:
                    frame = preview_frame
                if frame.shape[1] > 640:
                    frame = cv2.resize(frame, (640, round(frame.shape[0] * 640 / frame.shape[1])),
                                       interpolation=cv2.INTER_AREA)
                ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 78])
                if not ok:
                    continue
                data = encoded.tobytes()
                handler.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                    + str(len(data)).encode("ascii") + b"\r\n\r\n" + data + b"\r\n")
        except (BrokenPipeError, ConnectionResetError, OSError):
            return

    def stop(self):
        with self.lock:
            event = self.stop_event
            thread = self.thread
        if event:
            event.set()
        if self.age is not None:
            self.age.stop()
        if thread and thread.is_alive():
            thread.join(timeout=8)
        with self.lock:
            self.state.update(running=False, status="Stopped", prediction=None, stable=False,
                              frames=0, window_seconds=0, error=None, camera_connected=False,
                              age_locked=False, age_estimate=None, age_category=None,
                              age_sample_range=None, age_samples=0,
                              hand_landmarks_detected=False, latest_hand_count=0,
                              pose_landmarks_detected=False, latest_pose_detected=False,
                              tasks_status="Stopped", mp_input_status="Waiting for camera")
            self.latest_preview_frame = None
            self.acknowledged = None
            self.stop_event = None
            self.thread = None
            self.age = None
            self.session_age_category = None
            self.recalibration_requested.clear()
        return self.snapshot()

    def skip_age(self):
        with self.lock:
            age = self.age
        if age is not None and not age.locked:
            age.lock_unknown("SKIPPED BY USER")
            with self.lock:
                self.session_age_category = "Unknown"
                self.state.update(age_category="Unknown", age_sample_range=None)
        return self.snapshot()

    def recalibrate_age(self):
        with self.lock:
            if not self.state.get("running") or self.age is None:
                raise RuntimeError("Start the camera before recalibrating age")
            self.recalibration_requested.set()
        return {"queued": True, "status": "Age recalibration will start on the next camera frame"}

    def compose(self, labels, age_style="age", audience_override=None):
        compose_started = time.perf_counter()
        from dual_isl_v1.sentences import (compose_english, is_gloss,
                                           adapt_sentence_for_age, age_group)
        from dual_isl_v1.composer_module import compose_sequence
        if not isinstance(labels, list) or not all(is_gloss(x) for x in labels):
            raise ValueError("labels must be a list of uppercase glosses")
        if age_style not in ("age", "simple", "standard", "detailed"):
            raise ValueError("Unknown audience wording style")
        if audience_override not in (None, "", "auto", "Child", "Teen", "Teenager", "Adult", "Senior", "Neutral"):
            raise ValueError("Unknown audience age category")
        raw_sentence = compose_english(labels)
        composition = None
        if raw_sentence is None:
            composition = compose_sequence(labels)
            if composition is not None:
                raw_sentence = composition.sentence
        with self.lock:
            age_controller = self.age
            age = age_controller.age if age_controller and age_controller.locked else None
            calibrated_group = getattr(self, "session_age_category", None)
        selected_group = audience_override if audience_override not in (None, "", "auto") else None
        resolved_group = selected_group or calibrated_group
        if composition is None:
            sentence = adapt_sentence_for_age(raw_sentence, age, age_style, resolved_group)
        else:
            sentence = " ".join(adapt_sentence_for_age(
                clause, age, age_style, resolved_group) for clause in composition.clauses)
        group = resolved_group or age_group(age)
        return {"labels": labels, "sentence": sentence, "raw_sentence": raw_sentence,
                "supported": sentence is not None, "age_group": group,
                "age_source": "manual" if selected_group else ("estimate" if calibrated_group not in (None, "Unknown") else "unknown"),
                "partial": bool(composition and composition.partial),
                "recognized_phrases": ([list(x) for x in composition.recognized] if composition else []),
                "unmatched_labels": (list(composition.unmatched) if composition else []),
                "clarification_required": sentence is None or bool(composition and composition.partial),
                "age_adapted": sentence is not None and sentence != raw_sentence,
                "age_style": age_style,
                "compose_ms": round((time.perf_counter() - compose_started) * 1000, 2)}

    def send_hardware(self, base_url, message):
        from dual_isl_v1.signa import SignaSender, update_url
        update_url(base_url)
        if not isinstance(message, str) or not message.strip():
            raise ValueError("Finish a supported sentence before sending")
        sender = SignaSender(base_url)
        sender.send(message.strip())
        with self.lock:
            self.hardware = {"status": sender.status, "acknowledged": False,
                             "base_url": base_url, "message": message.strip(), "sender": sender}
        return self.hardware_status()

    def hardware_status(self):
        with self.lock:
            state = dict(self.hardware)
        sender = state.pop("sender", None)
        if sender is not None:
            state["status"] = sender.status
            state["acknowledged"] = sender.status == "Sent to SIGNA"
        return state

    def _run(self, stream_url, camera_source, stop_event):
        import cv2
        import mediapipe as mp
        import numpy as np
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision
        from dfr1154_camera import CameraConfig, MJPEGCamera
        from dual_isl_v1.pilot import describe
        from dual_isl_v1.sentences import age_group

        camera = None
        hands_task = pose_task = None
        age = self.age
        session_started_at = getattr(self, "session_started_at", time.monotonic())
        first_frame_seen = False
        try:
            camera_started = time.perf_counter()
            camera = (LaptopWebcam(int(self.settings.get("webcam_index", 0))).start()
                      if camera_source == "webcam"
                      else MJPEGCamera(CameraConfig(stream_url, stale_after=1.5)).start())
            camera_startup_ms = round((time.perf_counter() - camera_started) * 1000, 2)
            with self.lock:
                self.camera = camera
                self.state["camera_startup_ms"] = camera_startup_ms
            task_started = time.perf_counter()
            hands_task = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
                base_options=mp_python.BaseOptions(model_asset_path=str(self.project_dir / "hand_landmarker.task")),
                running_mode=vision.RunningMode.VIDEO, num_hands=2,
                min_hand_detection_confidence=float(self.settings["hand_confidence"]),
                min_hand_presence_confidence=float(self.settings["hand_confidence"]),
                min_tracking_confidence=float(self.settings["hand_confidence"])))
            hand_task_init_ms = round((time.perf_counter() - task_started) * 1000, 2)
            task_started = time.perf_counter()
            pose_task = vision.PoseLandmarker.create_from_options(vision.PoseLandmarkerOptions(
                base_options=mp_python.BaseOptions(model_asset_path=str(self.project_dir / "pose_landmarker.task")),
                running_mode=vision.RunningMode.VIDEO, num_poses=1,
                min_pose_detection_confidence=float(self.settings["pose_confidence"]),
                min_pose_presence_confidence=float(self.settings["pose_confidence"]),
                min_tracking_confidence=float(self.settings["pose_confidence"])))
            pose_task_init_ms = round((time.perf_counter() - task_started) * 1000, 2)
            with self.lock:
                self.state.update(hand_task_init_ms=hand_task_init_ms,
                                  pose_task_init_ms=pose_task_init_ms)
                self.state["tasks_status"] = (
                    f"Hand VIDEO mode · 2 hands · {self.settings['hand_confidence']:.2f} confidence; "
                    f"Pose VIDEO mode · 1 pose · {self.settings['pose_confidence']:.2f} confidence")
            sample_fps = max(1, int(self.settings["sample_fps"]))
            frames = deque(maxlen=max(2, round(float(self.settings["rolling_buffer_seconds"]) * sample_fps)))
            after = 0
            timestamp_ms = 0
            frame_count = 0
            pose_count = 0
            pose_anchor_count = 0
            last_sample = 0.0
            last_predict = 0.0
            last_packet_at = time.monotonic()
            hands_off_since = None
            stabilizer = PredictionStabilizer(self.settings["stability_windows"],
                                                self.settings["minimum_score_margin"])
            with self.lock:
                self.state["status"] = "Live · warming up"
            camera_wait_started = time.monotonic()
            while not stop_event.is_set():
                packet = camera.read(after=after, timeout=.5)
                if age is not None:
                    if self.recalibration_requested.is_set():
                        age.stop()
                        age = type(age)(self.age_config)
                        self.age_models_started_at = time.monotonic()
                        age.start()
                        self.recalibration_requested.clear()
                        frames.clear()
                        stabilizer.reset()
                        with self.lock:
                            self.age = age
                            self.session_age_category = None
                            self.acknowledged = None
                            self.state.update(age_status="Restarting age models",
                                              age_locked=False, age_estimate=None,
                                              age_category=None, age_sample_range=None,
                                              age_samples=0, prediction=None, stable=False,
                                              age_model_startup_ms=None,
                                              age_detector_warmup_ms=None,
                                              age_mivolo_warmup_ms=None,
                                              age_calibration_elapsed_seconds=0.0,
                                              status="Recalibrating age · sign recognition paused")
                    age.poll()
                    if age.ready and self.state.get("age_model_startup_ms") is None:
                        timings = age.timings if isinstance(age.timings, dict) else {}
                        with self.lock:
                            self.state.update(
                                age_model_startup_ms=round((time.monotonic() - self.age_models_started_at) * 1000, 1),
                                age_detector_warmup_ms=round(float(timings.get("detector_seconds", 0)) * 1000, 1)
                                    if timings.get("detector_seconds") is not None else None,
                                age_mivolo_warmup_ms=round(float(timings.get("mivolo_seconds", 0)) * 1000, 1)
                                    if timings.get("mivolo_seconds") is not None else None)
                    if age.locked:
                        values = [float(value) for value in age.samples
                                  if value is not None and np.isfinite(value)]
                        with self.lock:
                            if self.session_age_category is None:
                                self.session_age_category = age_group(age.age)
                                self.state.update(
                                    age_category=self.session_age_category,
                                    age_sample_range=([round(min(values), 1), round(max(values), 1)]
                                                      if values else None))
                if packet is None:
                    if time.monotonic() - last_packet_at > max(
                            .75, float(self.settings["inference_interval_seconds"]) * 1.5):
                        frames.clear()
                        stabilizer.reset()
                        hands_off_since = None
                        with self.lock:
                            self.acknowledged = None
                            self.state.update(prediction=None, stable=False,
                                              uncertain=False, score_margin=None,
                                              status="Camera paused · waiting for fresh frames")
                    stats = camera.stats()
                    no_frames = stats.get("received", 0) == 0
                    webcam_issue = ("No frames from the laptop webcam yet. Check Windows camera privacy access and close other apps using the camera."
                                    if camera_source == "webcam" and no_frames
                                    and time.monotonic() - camera_wait_started > 3.0 else None)
                    with self.lock:
                        self.state.update(camera_connected=stats.get("state") == "streaming",
                                          frames_received=stats.get("received", 0),
                                          frames_decoded=stats.get("decoded", 0),
                                          error=webcam_issue or stats.get("last_error"),
                                          age_status=age.status.get() if age else "Unavailable",
                                          age_locked=bool(age and age.locked),
                                          age_estimate=age.age if age else None,
                                          age_samples=len(age.samples) if age else 0,
                                          status=webcam_issue or stats.get("last_error") or "Waiting for fresh camera frame")
                    continue
                after = packet.sequence
                now = packet.received_at
                last_packet_at = now
                if not first_frame_seen:
                    first_frame_seen = True
                    with self.lock:
                        self.state["first_frame_ms"] = round((time.monotonic() - session_started_at) * 1000, 1)
                if now - last_sample < 1 / sample_fps:
                    continue
                last_sample = now
                frame_processing_started = time.perf_counter()
                frame = packet.frame
                height, width = frame.shape[:2]
                if width > 640:
                    frame = cv2.resize(frame, (640, round(height * 640 / width)), interpolation=cv2.INTER_AREA)
                    height, width = frame.shape[:2]
                timestamp_ms = max(timestamp_ms + 1, round(now * 1000))
                hand_result = pose_result = None
                landmark_error = None
                landmark_started = time.perf_counter()
                if frame.dtype != np.uint8 or frame.ndim != 3 or frame.shape[2] != 3:
                    landmark_error = f"Invalid camera frame: {frame.shape}/{frame.dtype}; expected H×W×3 uint8"
                    input_status = landmark_error
                    grayscale_input = None
                else:
                    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                    channel_delta = max(
                        int(cv2.absdiff(frame[:, :, 0], frame[:, :, 1]).max()),
                        int(cv2.absdiff(frame[:, :, 1], frame[:, :, 2]).max()),
                        int(cv2.absdiff(frame[:, :, 0], frame[:, :, 2]).max()))
                    grayscale_input = channel_delta <= 1
                    rgb = np.ascontiguousarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                    image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                    input_status = (f"MediaPipe SRGB {rgb.shape} {rgb.dtype} C-contiguous; "
                                    f"source BGR {width}×{height} {frame.dtype}; "
                                    f"grayscale={'yes' if grayscale_input else 'no'} (max channel delta {channel_delta}), "
                                    f"mean={float(gray.mean()):.1f}, std={float(gray.std()):.1f}; "
                                    f"VIDEO timestamps={timestamp_ms}ms; raw orientation, no mirror")
                    try:
                        hand_result = hands_task.detect_for_video(image, timestamp_ms)
                    except Exception as exc:
                        landmark_error = f"HandLandmarker: {type(exc).__name__}: {exc}"
                    frame_count += 1
                    if frame_count % max(1, int(self.settings["pose_every"])) == 0:
                        try:
                            pose_result = pose_task.detect_for_video(image, timestamp_ms)
                        except Exception as exc:
                            landmark_error = f"PoseLandmarker: {type(exc).__name__}: {exc}"
                landmark_processing_ms = round((time.perf_counter() - landmark_started) * 1000, 2)
                with self.lock:
                    self.state.update(frame_shape=[height, width, int(frame.shape[2])]
                                      if frame.ndim == 3 else list(frame.shape),
                                      frame_dtype=str(frame.dtype), frame_grayscale=grayscale_input,
                                      mp_input_status=input_status)
                    if landmark_error:
                        self.state["landmark_errors"] += 1
                        self.state["last_landmark_error"] = landmark_error
                hand_vector = hand_features(hand_result)
                pose_vector = pose_anchor(pose_result, height / width)
                pose_detected = bool(pose_result is not None and pose_result.pose_landmarks)
                if pose_detected:
                    pose_count += 1
                if pose_vector[2] > 0:
                    pose_anchor_count += 1
                if age is not None:
                    age.submit(frame, now, frame_count, every=4)
                    age.poll()
                frames.append((now, hand_vector, pose_vector, height / width))
                recent = list(frames)
                hands_seen = [i for i, row in enumerate(recent) if row[1][0] or row[1][64]]
                window_seconds = (recent[-1][0] - recent[0][0]) if len(recent) > 1 else 0
                hand_detected = current_hand_detected(hand_vector)
                if not hand_detected:
                    hands_off_since = hands_off_since or now
                    if now - hands_off_since >= .45:
                        # Do not keep classifying a sign from stale hand rows in
                        # the rolling buffer after the signer has released.
                        frames.clear()
                        stabilizer.reset()
                        with self.lock:
                            self.acknowledged = None
                else:
                    hands_off_since = None
                camera_stats = camera.stats()
                annotated = draw_landmarks(frame, hand_result, pose_result, cv2)
                with self.lock:
                    self.latest_preview_frame = annotated
                    self.state.update(status=("Live · age calibration" if age is not None and not age.locked
                                              else "Live · recognizing rolling window"),
                                      frames=frame_count, window_seconds=round(window_seconds, 1),
                                      camera_connected=camera_stats.get("state") == "streaming",
                                      frames_received=camera_stats.get("received", 0),
                                      frames_decoded=camera_stats.get("decoded", 0),
                                      hand_landmarks_detected=hand_detected,
                                      hand_frames=sum(1 for row in recent if row[1][0] or row[1][64]),
                                      hand_detections_total=(self.state["hand_detections_total"]
                                          + (len(hand_result.hand_landmarks) if hand_result is not None else 0)),
                                      latest_hand_count=(len(hand_result.hand_landmarks)
                                          if hand_result is not None else 0),
                                      pose_landmarks_detected=pose_detected, pose_frames=pose_count,
                                      latest_pose_detected=pose_detected,
                                      pose_anchor_frames=pose_anchor_count,
                                      model_loaded=True,
                                      recognition_active=bool(age is None or age.locked),
                                      age_status=age.status.get() if age else "Unavailable",
                                      age_locked=bool(age and age.locked),
                                      age_estimate=age.age if age else None,
                                       age_samples=len(age.samples) if age else 0,
                                       landmark_processing_ms=landmark_processing_ms,
                                       age_calibration_elapsed_seconds=(
                                           round(min(float(self.settings["age_seconds"]),
                                                     max(0.0, float(self.settings["age_seconds"])
                                                         - (age.deadline - time.monotonic()))), 2)
                                           if age is not None and age.deadline is not None else 0.0))
                if not hand_detected:
                    with self.lock:
                        self.state.update(prediction=None, stable=False,
                                          uncertain=False, score_margin=None,
                                          status="Waiting for a detected hand")
                    continue
                if age is not None and not age.locked:
                    continue
                if (len(hands_seen) < int(self.settings["minimum_tracked_frames"])
                        or recent[hands_seen[-1]][0] - recent[hands_seen[0]][0] < float(self.settings["minimum_tracked_seconds"])
                        or now - last_predict < float(self.settings["inference_interval_seconds"])):
                    continue
                last_predict = now
                # Use only a short recent sequence; arrays remain in process memory.
                clip = recent[-min(len(recent), round(float(self.settings["rolling_buffer_seconds"]) * sample_fps)):]
                times = np.asarray([row[0] for row in clip], np.float64)
                hand_values = np.stack([row[1] for row in clip])
                pose_values = np.stack([row[2] for row in clip])
                try:
                    features = np.stack([describe(times, hand_values, pose_values, clip[0][3], mirrored=m)
                                         for m in (False, True)])
                except ValueError:
                    continue
                inference_started = time.perf_counter()
                scores = self.model.scores(features).mean(axis=0)
                inference_ms = round((time.perf_counter() - inference_started) * 1000, 2)
                order = np.argsort(scores)
                label = self.model.labels[int(order[-1])]
                score_margin = float(scores[order[-1]] - scores[order[-2]])
                stabilization_started = time.perf_counter()
                stable = stabilizer.observe(label, score_margin)
                stabilization_ms = round((time.perf_counter() - stabilization_started) * 1000, 3)
                with self.lock:
                    prediction = (label if capture_is_eligible(
                        stable, label, self.acknowledged, now, self.last_capture_by_label,
                        float(self.settings["capture_cooldown_seconds"])) else None)
                    self.state.update(prediction=prediction, stable=prediction is not None,
                                      score_margin=score_margin,
                                      uncertain=stabilizer.uncertain,
                                      inference_ms=inference_ms,
                                      stabilization_ms=stabilization_ms,
                                      frame_processing_ms=round((time.perf_counter() - frame_processing_started) * 1000, 2),
                                      status=(f"Live suggestion · {label}" if prediction else
                                              "Sign not recognized · uncertain; no word was added"
                                              if stabilizer.uncertain else
                                              "Sign held · release to rearm" if stable else
                                              "Live · stabilizing prediction"))
        except Exception as exc:
            logging.exception("Live recognition stopped")
            with self.lock:
                error = f"{type(exc).__name__}: {exc}"
                self.state.update(status="Recognition unavailable", error=error,
                                  tasks_status=f"Task/worker failure: {error}")
        finally:
            stop_event.set()
            for task in (hands_task, pose_task):
                if task is not None:
                    try:
                        task.close()
                    except Exception:
                        pass
            if camera is not None:
                try:
                    camera.stop()
                except Exception:
                    logging.exception("Camera shutdown issue")
            with self.lock:
                self.camera = None
                self.latest_preview_frame = None
            if age is not None:
                try:
                    age.stop()
                except Exception:
                    logging.exception("Age process shutdown issue")
            with self.lock:
                self.state["running"] = False


class Handler(SimpleHTTPRequestHandler):
    recognizer = None
    microphone = None
    def __init__(self, *args, directory=None, **kwargs):
        super().__init__(*args, directory=str(APP), **kwargs)

    def log_message(self, fmt, *args):
        logging.info("%s - %s", self.address_string(), fmt % args)

    def _json(self, status, data):
        payload = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.path.split("?", 1)[0] == "/api/preview.mjpeg":
            return self.recognizer.serve_preview(self)
        if urlsplit(self.path).path == "/api/speaker/test-url":
            peer = str(self.recognizer.settings.get("esp32_ip", "")).strip()
            laptop_ip = ""
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route_probe:
                    route_probe.connect((peer, 80))
                    laptop_ip = route_probe.getsockname()[0]
            except OSError:
                pass
            port = int(self.server.server_address[1])
            bind_host = str(self.server.server_address[0])
            lan_bind = bind_host in ("0.0.0.0", laptop_ip)
            test_url = (f"http://{laptop_ip}:{port}/audio/dfr1154-speaker-test.wav"
                        if laptop_ip and lan_bind else "")
            message = ("Known PCM WAV for the standalone DFR1154 I2S speaker test; audible playback must be checked at the speaker."
                       if test_url else
                       "SIGNA must be listening on the laptop's Wi-Fi interface. Start it with Start_SIGNA_WebApp.ps1 or use --host 0.0.0.0, then refresh this URL.")
            return self._json(200, {"available": bool(test_url), "laptop_ip": laptop_ip,
                                    "port": port, "test_audio_url": test_url,
                                    "message": message})
        if self.path == "/api/microphone/status":
            self.microphone.update_settings(self.recognizer.settings)
            return self._json(200, self.microphone.status())
        if self.path == "/api/microphone/languages":
            options=available_speech_models(self.recognizer.application_dir,self.recognizer.settings)
            return self._json(200,{"current_language":self.recognizer.settings.get("speech_language"),
                                   "options":options,"available":bool(options)})
        if urlsplit(self.path).path == "/api/settings/camera-test":
            query = parse_qs(urlsplit(self.path).query)
            stream_url = query.get("stream_url", [self.recognizer.settings.get("camera_stream_url", "")])[0]
            return self._json(200, probe_camera_status(stream_url))
        if self.path.split("?", 1)[0] == "/api/microphone/last.wav":
            audio = self.microphone.last_wav()
            if audio is None:
                return self._json(404, {"error": "No SIGNA microphone recording is available"})
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(audio)))
            self.end_headers()
            self.wfile.write(audio)
            return
        if self.path == "/api/state":
            state = self.recognizer.snapshot()
            state["hardware"] = self.recognizer.hardware_status()
            return self._json(200, state)
        if self.path == "/api/health":
            from dual_isl_v1.sentences import DAILY_LIFE_GLOSSES
            metrics_path = self.recognizer.model_path.parent / "metrics.json"
            model_evaluation = None
            if metrics_path.is_file():
                try:
                    report = json.loads(metrics_path.read_text(encoding="utf-8"))
                    test = report.get("test", {})
                    model_evaluation = {"test_accuracy": test.get("accuracy"),
                                        "test_macro_f1": test.get("macro_f1"),
                                        "test_clips": test.get("clips"),
                                        "test_signers": len(report.get("split_signers", {}).get("test", [])),
                                        "test_per_label": {label: {"correct": values.get("correct"),
                                                                    "clips": values.get("clips")}
                                                           for label, values in report.get("test_per_label", {}).items()},
                                        "model": report.get("model")}
                except (OSError, json.JSONDecodeError):
                    model_evaluation = None
            return self._json(200, {"model_loaded": True,
                                    "labels": list(self.recognizer.model.labels),
                                    "daily_life_sentence_words": list(DAILY_LIFE_GLOSSES),
                                    "camera_sources": ["webcam", "mjpeg"],
                                    "active_model": self.recognizer.model_path.name,
                                    "model_evaluation": model_evaluation,
                                    "age_assets": "configured from --project-dir",
                                    "settings": self.recognizer.settings,
                                    "default_stream_url": self.recognizer.settings["camera_stream_url"],
                                    "default_display_url": self.recognizer.settings["display_base_url"],
                                    "video_files_saved": False})
        if self.path == "/api/sentence-tests":
            cases = [
                (["HELLO"], "Hello!"),
                (["THANK_YOU"], "Thank you."),
                (["WHERE", "YOU", "GO"], "Where are you going?"),
                (["YOU", "WHERE", "GO"], "Where are you going?"),
                (["I", "TOMORROW", "SCHOOL", "GO"], "I will go to school tomorrow."),
                (["I", "GO", "SCHOOL"], "I go to school."),
                (["TOMORROW", "SCHOOL", "GO"], "Go to school tomorrow."),
                (["HOW_ARE_YOU"], "How are you?"),
                (["I", "GO", "HOSPITAL"], "I am going to the hospital."),
                (["YELLOW", "SHOE"], "Yellow shoe."),
                (["I", "WANT", "FOOD"], "I want food."),
                (["I", "NEED", "MEDICINE"], "I need medicine."),
                (["I", "DRINK", "WATER"], "I drink water."),
                (["I", "NEED", "HELP"], "I need help."),
                (["I", "PAIN"], "I feel pain."),
            ]
            results = [{"labels": labels, "expected": expected,
                        "actual": self.recognizer.compose(labels)["sentence"],
                        "passed": self.recognizer.compose(labels)["sentence"] == expected}
                       for labels, expected in cases]
            # Keep the intentionally ambiguous sequence unsupported.
            ambiguous = ["GO", "HELLO", "NO", "YOU", "EAT", "FOOD"]
            results.append({"labels": ambiguous, "expected": None,
                            "actual": self.recognizer.compose(ambiguous)["sentence"],
                            "passed": self.recognizer.compose(ambiguous)["sentence"] is None})
            return self._json(200, {"results": results,
                                    "passed": sum(1 for row in results if row["passed"]),
                                    "total": len(results)})
        if self.path == "/api/hardware-status":
            return self._json(200, self.recognizer.hardware_status())
        if self.path == "/api/speaker/voices":
            from speaker_output import installed_voices
            voices=installed_voices()
            return self._json(200,{"voices":voices,"available":bool(voices),
                                   "message":"" if voices else "No Windows speech voices were found."})
        return super().do_GET()

    def do_POST(self):
        if self.path not in ("/api/start", "/api/stop", "/api/ack", "/api/compose",
                             "/api/age/skip", "/api/hardware/send", "/api/settings/camera",
                             "/api/settings/speech", "/api/settings/age",
                             "/api/shutdown",
                             "/api/age/recalibrate",
                             "/api/audio/settings",
                             "/api/speaker/preview.wav",
                             "/api/microphone/record"):
            return self._json(404, {"error": "Unknown endpoint"})
        try:
            if self.path == "/api/shutdown":
                if self.client_address[0] not in ("127.0.0.1","::1"):
                    return self._json(403,{"error":"Shutdown is available only to a local desktop client"})
                self._json(200,{"shutting_down":True})
                threading.Thread(target=self.server.shutdown,name="SIGNA-local-shutdown",daemon=True).start()
                return
            if self.path == "/api/speaker/preview.wav":
                if self.client_address[0] not in ("127.0.0.1","::1"):
                    return self._json(403,{"error":"Laptop speech preview is available only to the local desktop app"})
                length=int(self.headers.get("Content-Length","0"))
                if length < 1 or length > 8192:
                    return self._json(413,{"error":"Speech preview request must be under 8 KB"})
                body=json.loads(self.rfile.read(length).decode("utf-8"))
                message=str(body.get("message","")).strip()
                if not message or len(message)>1200:
                    return self._json(400,{"error":"Enter a speech preview under 1,200 characters"})
                payload=synthesize_wav(message,str(body.get("voice_name","")).strip() or None)
                self.send_response(200)
                self.send_header("Content-Type","audio/wav")
                self.send_header("Content-Length",str(len(payload)))
                self.send_header("Cache-Control","no-store")
                self.end_headers()
                self.wfile.write(payload)
                return
            if self.path == "/api/stop":
                return self._json(200, self.recognizer.stop())
            if self.path == "/api/age/skip":
                return self._json(200, self.recognizer.skip_age())
            if self.path == "/api/age/recalibrate":
                return self._json(202, self.recognizer.recalibrate_age())
            if self.path == "/api/microphone/record":
                length = int(self.headers.get("Content-Length", "0"))
                if length < 0 or length > 8192:
                    return self._json(413, {"error": "Microphone request body is too large"})
                if length:
                    self.rfile.read(length)
                self.microphone.update_settings(self.recognizer.settings)
                return self._json(200, self.microphone.record())
            length = min(int(self.headers.get("Content-Length", "0")), 8192)
            body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            if self.path == "/api/settings/age":
                return self._json(200, self.recognizer.save_age_duration(body.get("age_seconds")))
            if self.path == "/api/settings/camera":
                result = self.recognizer.save_camera_stream(
                    body.get("stream_url", ""), body.get("camera_source", "mjpeg"))
                self.microphone.update_settings(self.recognizer.settings)
                return self._json(200, result)
            if self.path == "/api/settings/speech":
                language=str(body.get("language","")); model_path=str(body.get("model_path",""))
                options=available_speech_models(self.recognizer.application_dir,self.recognizer.settings)
                option=next((item for item in options if item["language"]==language and item["model_path"]==model_path),None)
                if option is None:
                    raise ValueError("Choose an installed local speech model. SIGNA does not download language models automatically.")
                updated=dict(self.recognizer.settings)
                updated["speech_language"]=option["language"]; updated["speech_model_path"]=option["model_path"]
                settings_path=self.recognizer.application_dir/"web_app"/"settings.json"
                temp_path=settings_path.with_suffix(".json.tmp")
                previous=dict(self.recognizer.settings)
                self.microphone.update_settings(updated)
                try:
                    with self.recognizer.lock:
                        persisted={key:value for key,value in updated.items() if key!="camera_stream_url"}
                        temp_path.write_text(json.dumps(persisted,indent=2)+"\n",encoding="utf-8")
                        temp_path.replace(settings_path); self.recognizer.settings=updated
                except Exception:
                    self.microphone.update_settings(previous)
                    raise
                return self._json(200,{"saved":True,"language":option["language"],
                                       "model_path":option["model_path"],
                                       "speech_engine":self.microphone.transcriber.status()})
            if self.path == "/api/compose":
                return self._json(200, self.recognizer.compose(
                    body.get("labels"), body.get("age_style", "age"),
                    body.get("audience_override")))
            if self.path == "/api/hardware/send":
                return self._json(200, self.recognizer.send_hardware(
                    str(body.get("base_url", "")), str(body.get("message", ""))))
            if self.path == "/api/audio/settings":
                settings = save_audio_settings(body)
                return self._json(200, {"settings": settings})
            if self.path == "/api/ack":
                label = str(body.get("label", ""))
                if label not in self.recognizer.model.labels:
                    return self._json(400, {"error": "Unknown pilot label"})
                with self.recognizer.lock:
                    self.recognizer.acknowledged = label
                    self.recognizer.last_capture_by_label[label] = time.monotonic()
                    self.recognizer.state.update(prediction=None, stable=False,
                                                 status="Sign added · release before repeating")
                return self._json(200, self.recognizer.snapshot())
            return self._json(200, self.recognizer.start(
                str(body.get("stream_url", "")), str(body.get("camera_source", "")) or None))
        except MicrophoneError as exc:
            return self._json(exc.status_code, {"error": str(exc), "status": exc.status})
        except (ValueError, RuntimeError, OSError, TypeError, KeyError) as exc:
            return self._json(400, {"error": str(exc)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--application-dir", type=Path, default=DEFAULT_APPLICATION)
    parser.add_argument("--project-dir", type=Path, default=DEFAULT_PROJECT)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    recognizer = LiveRecognizer(args.application_dir, args.project_dir)
    Handler.recognizer = recognizer
    Handler.microphone = MicrophoneService(recognizer.settings, args.application_dir)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    logging.info("SIGNA prototype ready at http://%s:%s", args.host, args.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        recognizer.stop()
        server.server_close()


if __name__ == "__main__":
    main()
