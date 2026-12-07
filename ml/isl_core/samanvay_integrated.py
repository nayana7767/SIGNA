
import os
os.environ["TF_CPP_MIN_LOG_LEVEL"] = "2"

import time
from collections import deque

import cv2
import numpy as np
import torch
import mediapipe as mp

from transformers import (
    AutoImageProcessor,
    AutoModelForImageClassification,
)
from ultralytics import YOLO
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision as mp_vision

from dfr1154_camera import CameraConfig, MJPEGCamera


# ============================================================
# SAMANVAY CONFIGURATION
# ============================================================

PROJECT = r"C:\Users\asus\Downloads\ISL_Project"

MIVOLO_PATH = (
    r"C:\Users\asus\Downloads\deeksh"
    r"\ISL_Project\MiVOLO\models\mivolo_v2"
)

YOLO_PATH = os.path.join(
    PROJECT, "models", "yolov8x_person_face.pt"
)

HAND_MODEL = os.path.join(
    PROJECT, "hand_landmarker.task"
)

POSE_MODEL = os.path.join(
    PROJECT, "pose_landmarker.task"
)

STREAM_URL = "http://192.168.18.133:81/stream"

AGE_COLLECTION_SECONDS = 10
AGE_TIMEOUT_SECONDS = 45
MIN_AGE_SAMPLES = 5
AGE_SAMPLE_INTERVAL = 0.6
MIN_FACE_CONFIDENCE = 0.5

WINDOW_NAME = "Samanvay - Integrated"
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"


# ============================================================
# AGE LOCK
# ============================================================

class AgeLock:
    def __init__(self):
        self.reset()

    def reset(self):
        self.samples = deque(maxlen=40)
        self.start_time = time.monotonic()
        self.first_sample_time = None
        self.last_sample_time = 0.0
        self.locked = False
        self.age = None

    def add(self, value):
        if self.locked or not np.isfinite(value):
            return

        now = time.monotonic()

        if self.first_sample_time is None:
            self.first_sample_time = now

        self.samples.append(float(value))
        self.last_sample_time = now

    def update(self):
        if self.locked:
            return

        now = time.monotonic()

        if (
            len(self.samples) >= MIN_AGE_SAMPLES
            and self.first_sample_time is not None
            and now - self.first_sample_time
                >= AGE_COLLECTION_SECONDS
        ):
            values = np.array(self.samples, dtype=float)

            # Median reduces the influence of occasional outliers.
            self.age = float(np.median(values))
            self.locked = True

        elif now - self.start_time >= AGE_TIMEOUT_SECONDS:
            self.age = (
                float(np.median(self.samples))
                if len(self.samples) >= MIN_AGE_SAMPLES
                else None
            )
            self.locked = True


# ============================================================
# MODEL LOADING
# ============================================================

def load_age_models():
    print("[SAMANVAY] Loading MiVOLO V2...")

    processor = AutoImageProcessor.from_pretrained(
        MIVOLO_PATH,
        local_files_only=True,
        trust_remote_code=True,
    )

    model = AutoModelForImageClassification.from_pretrained(
        MIVOLO_PATH,
        local_files_only=True,
        trust_remote_code=True,
    )

    model = model.to(DEVICE).eval()

    print("[SAMANVAY] Loading YOLO...")

    # Compatibility for the trusted legacy YOLO checkpoint.
    # Never use weights_only=False with untrusted files.
    original_load = torch.load

    def legacy_load(*args, **kwargs):
        kwargs["weights_only"] = False
        return original_load(*args, **kwargs)

    try:
        torch.load = legacy_load
        detector = YOLO(YOLO_PATH)
    finally:
        torch.load = original_load

    return processor, model, detector


def load_tracking_models():
    print("[SAMANVAY] Loading MediaPipe tracking...")

    hand_options = mp_vision.HandLandmarkerOptions(
        base_options=mp_python.BaseOptions(
            model_asset_path=HAND_MODEL
        ),
        running_mode=mp_vision.RunningMode.VIDEO,
        num_hands=2,
        min_hand_detection_confidence=0.4,
        min_hand_presence_confidence=0.4,
        min_tracking_confidence=0.4,
    )

    pose_options = mp_vision.PoseLandmarkerOptions(
        base_options=mp_python.BaseOptions(
            model_asset_path=POSE_MODEL
        ),
        running_mode=mp_vision.RunningMode.VIDEO,
        num_poses=1,
        min_pose_detection_confidence=0.4,
        min_pose_presence_confidence=0.4,
        min_tracking_confidence=0.4,
    )

    hand = mp_vision.HandLandmarker.create_from_options(
        hand_options
    )

    pose = mp_vision.PoseLandmarker.create_from_options(
        pose_options
    )

    return hand, pose


# ============================================================
# AGE ESTIMATION
# ============================================================

def estimate_age(frame, processor, model, detector):
    height, width = frame.shape[:2]

    faces = []
    persons = []

    results = detector(frame, verbose=False)

    for result in results:
        for box in result.boxes:
            confidence = float(box.conf[0])

            if confidence < MIN_FACE_CONFIDENCE:
                continue

            label = detector.names[int(box.cls[0])]

            x1, y1, x2, y2 = map(
                int, box.xyxy[0].tolist()
            )

            x1 = max(0, min(x1, width))
            x2 = max(0, min(x2, width))
            y1 = max(0, min(y1, height))
            y2 = max(0, min(y2, height))

            if x2 <= x1 or y2 <= y1:
                continue

            bbox = (x1, y1, x2, y2)

            if label == "face":
                faces.append(bbox)
            elif label == "person":
                persons.append(bbox)

    if not faces:
        return None, None

    # Choose the largest visible face.
    face_box = max(
        faces,
        key=lambda b: (b[2] - b[0]) * (b[3] - b[1])
    )

    x1, y1, x2, y2 = face_box
    face = frame[y1:y2, x1:x2]

    if face.size == 0:
        return None, None

    matching = [
        p for p in persons
        if p[0] <= x1
        and p[1] <= y1
        and p[2] >= x2
        and p[3] >= y2
    ]

    body = None

    if matching:
        body_box = min(
            matching,
            key=lambda b: (
                (b[2] - b[0]) * (b[3] - b[1])
            )
        )

        body = frame[
            body_box[1]:body_box[3],
            body_box[0]:body_box[2]
        ]

        if body.size == 0:
            body = None

    face_tensor = processor(
        images=[face]
    )["pixel_values"].to(DEVICE)

    body_tensor = processor(
        images=[body]
    )["pixel_values"].to(DEVICE)

    with torch.inference_mode():
        output = model(
            faces_input=face_tensor,
            body_input=body_tensor,
        )

    age = float(output.age_output.reshape(-1)[0])

    return age, face_box


# ============================================================
# MEDIAPIPE TRACKING
# ============================================================

def draw_landmarks(frame, landmarks, connections, color):
    h, w = frame.shape[:2]

    for connection in connections:
        a = landmarks[connection.start]
        b = landmarks[connection.end]

        cv2.line(
            frame,
            (int(a.x * w), int(a.y * h)),
            (int(b.x * w), int(b.y * h)),
            color,
            2,
        )

    for point in landmarks:
        cv2.circle(
            frame,
            (int(point.x * w), int(point.y * h)),
            3,
            color,
            -1,
        )


def track_signs(frame, hand_tracker, pose_tracker, timestamp_ms):
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

    image = mp.Image(
        image_format=mp.ImageFormat.SRGB,
        data=np.ascontiguousarray(rgb),
    )

    hands = hand_tracker.detect_for_video(
        image, timestamp_ms
    )

    pose = pose_tracker.detect_for_video(
        image, timestamp_ms
    )

    for hand_landmarks in hands.hand_landmarks:
        draw_landmarks(
            frame,
            hand_landmarks,
            mp_vision.HandLandmarksConnections.HAND_CONNECTIONS,
            (0, 255, 0),
        )

    for pose_landmarks in pose.pose_landmarks:
        draw_landmarks(
            frame,
            pose_landmarks,
            mp_vision.PoseLandmarksConnections.POSE_LANDMARKS,
            (255, 180, 0),
        )

    return len(hands.hand_landmarks), len(pose.pose_landmarks)


# ============================================================
# MAIN APPLICATION
# ============================================================

def main():
    processor, age_model, detector = load_age_models()
    hand_tracker, pose_tracker = load_tracking_models()

    age_lock = AgeLock()

    config = CameraConfig(
        STREAM_URL, 3.0, 3.0, 5.0, 1.0
    )

    sequence = 0
    last_timestamp_ms = -1
    phase = "AGE DETECTION"

    print("[SAMANVAY] Starting camera...")
    print("[SAMANVAY] Press R to reset, Q to quit.")

    try:
        with MJPEGCamera(config) as camera:
            while True:
                packet = camera.read(
                    sequence, timeout=0.25
                )

                if packet is None:
                    if cv2.waitKey(1) & 255 in (
                        ord("q"), 27
                    ):
                        break
                    continue

                sequence = packet.sequence
                frame = packet.frame.copy()

                now = time.monotonic()

                if not age_lock.locked:
                    phase = "AGE DETECTION"

                    if (
                        now - age_lock.last_sample_time
                        >= AGE_SAMPLE_INTERVAL
                    ):
                        try:
                            age, face_box = estimate_age(
                                frame,
                                processor,
                                age_model,
                                detector,
                            )

                            if age is not None:
                                age_lock.add(age)

                                print(
                                    f"Age sample: {age:.1f}"
                                )

                                x1, y1, x2, y2 = face_box
                                cv2.rectangle(
                                    frame,
                                    (x1, y1),
                                    (x2, y2),
                                    (0, 255, 0),
                                    2,
                                )

                        except Exception as exc:
                            print(
                                "[AGE ERROR]",
                                repr(exc)
                            )

                    age_lock.update()

                    if age_lock.locked:
                        phase = "ISL TRACKING"
                        print(
                            "[AGE LOCKED]",
                            age_lock.age
                        )

                if age_lock.locked:
                    phase = "ISL TRACKING"

                    timestamp_ms = max(
                        int(time.monotonic() * 1000),
                        last_timestamp_ms + 1,
                    )

                    last_timestamp_ms = timestamp_ms

                    try:
                        hands, poses = track_signs(
                            frame,
                            hand_tracker,
                            pose_tracker,
                            timestamp_ms,
                        )

                        cv2.putText(
                            frame,
                            f"Hands: {hands} | Pose: {poses}",
                            (10, 95),
                            cv2.FONT_HERSHEY_SIMPLEX,
                            0.6,
                            (255, 255, 255),
                            2,
                        )

                    except Exception as exc:
                        print(
                            "[TRACKING ERROR]",
                            repr(exc)
                        )

                age_text = (
                    f"{age_lock.age:.1f}"
                    if age_lock.age is not None
                    else "Unknown"
                )

                cv2.rectangle(
                    frame,
                    (0, 0),
                    (frame.shape[1], 76),
                    (20, 20, 20),
                    -1,
                )

                cv2.putText(
                    frame,
                    f"SAMANVAY | {phase}",
                    (10, 27),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.65,
                    (255, 255, 255),
                    2,
                )

                status = (
                    f"Age: {age_text} (LOCKED)"
                    if age_lock.locked
                    else f"Collecting age: {len(age_lock.samples)} samples"
                )

                cv2.putText(
                    frame,
                    status,
                    (10, 58),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    (0, 255, 0),
                    2,
                )

                cv2.imshow(WINDOW_NAME, frame)

                key = cv2.waitKey(1) & 255

                if key in (ord("q"), 27):
                    break

                if key == ord("r"):
                    age_lock.reset()
                    phase = "AGE DETECTION"
                    print("[SAMANVAY] Session reset.")

    finally:
        hand_tracker.close()
        pose_tracker.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()

