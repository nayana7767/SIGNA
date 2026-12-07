import sys
import time
import json
import signal
import inspect
from pathlib import Path

# ============================================================
# WINDOWS FIX
# ============================================================

if not hasattr(signal, "SIGALRM"):
    signal.SIGALRM = 14

# ============================================================
# STANDARD IMPORTS
# ============================================================

import cv2
import numpy as np
import requests
import torch

# ============================================================
# PROJECT PATHS
# ============================================================

# Automatically uses the folder where this script is saved.
PROJECT_DIR = Path(__file__).resolve().parent

ISL_SOURCE_DIR = PROJECT_DIR / "ISL_Model_Source"
ISL_PRETRAINED_DIR = PROJECT_DIR / "ISL_Pretrained"

ISL_CHECKPOINT = ISL_PRETRAINED_DIR / "best_model_new.pth"
ISL_CONFIG = ISL_PRETRAINED_DIR / "config.json"
ISL_METADATA = ISL_PRETRAINED_DIR / "metadata.json"

MIVOLO_MODELS_DIR = PROJECT_DIR / "MiVOLO" / "models"
MIVOLO_DIR = MIVOLO_MODELS_DIR / "mivolo_v2"
YOLO_MODEL_PATH = MIVOLO_MODELS_DIR / "yolov8x_person_face.pt"

HAND_MODEL = PROJECT_DIR / "hand_landmarker.task"
POSE_MODEL = PROJECT_DIR / "pose_landmarker.task"

STREAM_URL = "http://192.168.18.83/stream"

# ============================================================
# REQUIRED PROJECT FILE CHECK
# ============================================================

REQUIRED_PATHS = [
    ISL_SOURCE_DIR,
    ISL_CHECKPOINT,
    ISL_CONFIG,
    ISL_METADATA,
    MIVOLO_DIR,
    YOLO_MODEL_PATH,
    HAND_MODEL,
    POSE_MODEL,
]

missing_paths = [p for p in REQUIRED_PATHS if not p.exists()]

if missing_paths:
    print("\n" + "=" * 70)
    print("REQUIRED PROJECT FILES ARE MISSING")
    print("=" * 70)

    for p in missing_paths:
        print("MISSING:", p)

    print("\nExpected project folder:")
    print(PROJECT_DIR)

    print(
        "\nCopy the missing trained-model folders/files into this project "
        "folder, then run the script again."
    )
    print("=" * 70)

    sys.exit(1)

# ============================================================
# PYTHON PATH FOR LOCAL PROJECT MODULES
# ============================================================

sys.path.insert(0, str(ISL_SOURCE_DIR))
sys.path.insert(0, str(MIVOLO_MODELS_DIR))

# ============================================================
# THIRD-PARTY / LOCAL IMPORTS
# ============================================================

from transformers import AutoImageProcessor
from ultralytics import YOLO

from configs.config import Config
from models.two_stream_transformer import TwoStreamTransformer

from mivolo_v2.configuration_mivolo import MiVOLOConfig
from mivolo_v2.modeling_mivolo import MiVOLOForImageClassification

import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

# ============================================================
# DEVICE
# ============================================================

DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")

print("=" * 70)
print("LIVE XIAO ESP32-S3 + MiVOLO + ISL")
print("=" * 70)
print("Project:", PROJECT_DIR)
print("Device :", DEVICE)

# ============================================================
# LOAD ISL METADATA
# ============================================================

print("\nLoading ISL metadata...")

with open(ISL_METADATA, "r", encoding="utf-8") as f:
    isl_metadata = json.load(f)

CLASS_NAMES = isl_metadata.get(
    "class_names",
    [
        "Hospital",
        "How_Are_You_",
        "Monday",
        "Night",
        "Shoe",
        "Street",
        "Thank You",
        "Yellow",
    ],
)

print("ISL classes:")
for i, name in enumerate(CLASS_NAMES):
    print(f"{i}: {str(name).strip()}")

# ============================================================
# LOAD ISL CONFIGURATION
# ============================================================

print("\nLoading ISL configuration...")

with open(ISL_CONFIG, "r", encoding="utf-8") as f:
    isl_config_json = json.load(f)

config = Config()

# Support both lower-case and upper-case JSON styles.
num_classes = isl_config_json.get(
    "num_classes",
    isl_config_json.get("NUM_CLASSES", len(CLASS_NAMES)),
)

num_frames = isl_config_json.get(
    "num_frames",
    isl_config_json.get("NUM_FRAMES", getattr(config, "NUM_FRAMES", 30)),
)

image_size = isl_config_json.get(
    "image_size",
    isl_config_json.get("FRAME_SIZE", getattr(config, "FRAME_SIZE", (128, 128))),
)

config.NUM_CLASSES = int(num_classes)
config.NUM_FRAMES = int(num_frames)

if isinstance(image_size, int):
    config.FRAME_SIZE = (image_size, image_size)
else:
    config.FRAME_SIZE = tuple(image_size)

print("NUM_CLASSES:", config.NUM_CLASSES)
print("NUM_FRAMES :", config.NUM_FRAMES)
print("FRAME_SIZE :", config.FRAME_SIZE)

# ============================================================
# LOAD ISL MODEL
# ============================================================

print("\nCreating ISL model...")

isl_model = TwoStreamTransformer(config).to(DEVICE)

checkpoint = torch.load(
    ISL_CHECKPOINT,
    map_location=DEVICE,
    weights_only=False,
)

# If checkpoint carries the class configuration, it must agree.
if isinstance(checkpoint, dict) and "config" in checkpoint:
    ckpt_cfg = checkpoint["config"]
    if hasattr(ckpt_cfg, "NUM_CLASSES"):
        ckpt_classes = int(ckpt_cfg.NUM_CLASSES)
        if ckpt_classes != config.NUM_CLASSES:
            raise RuntimeError(
                f"ISL class mismatch: config has {config.NUM_CLASSES}, "
                f"checkpoint has {ckpt_classes}"
            )

state_dict = checkpoint["model_state_dict"]
isl_model.load_state_dict(state_dict, strict=True)
isl_model.eval()

print("ISL model loaded successfully.")

# ============================================================
# LOAD MiVOLO PROCESSOR / MODEL
# ============================================================

print("\nLoading MiVOLO processor...")

processor = AutoImageProcessor.from_pretrained(
    str(MIVOLO_DIR),
    local_files_only=True,
    trust_remote_code=True,
)

print("MiVOLO processor loaded successfully.")

print("\nLoading MiVOLO config...")

mivolo_config = MiVOLOConfig.from_pretrained(
    str(MIVOLO_DIR),
    local_files_only=True,
)

print("MiVOLO config loaded successfully.")

print("\nLoading MiVOLO model...")

mivolo_model = MiVOLOForImageClassification.from_pretrained(
    str(MIVOLO_DIR),
    config=mivolo_config,
    local_files_only=True,
).to(DEVICE)

mivolo_model.eval()

print("MiVOLO model loaded successfully.")

# ============================================================
# LOAD YOLO
# ============================================================

print("\nLoading YOLO person/face detector...")

yolo = YOLO(str(YOLO_MODEL_PATH))

print("YOLO loaded successfully.")

# ============================================================
# LOAD MEDIAPIPE TASKS
# ============================================================

print("\nLoading MediaPipe Tasks...")

hand_options = vision.HandLandmarkerOptions(
    base_options=mp_python.BaseOptions(
        model_asset_path=str(HAND_MODEL)
    ),
    running_mode=vision.RunningMode.IMAGE,
    num_hands=2,
)

pose_options = vision.PoseLandmarkerOptions(
    base_options=mp_python.BaseOptions(
        model_asset_path=str(POSE_MODEL)
    ),
    running_mode=vision.RunningMode.IMAGE,
)

hand_landmarker = vision.HandLandmarker.create_from_options(hand_options)
pose_landmarker = vision.PoseLandmarker.create_from_options(pose_options)

print("MediaPipe loaded successfully.")

# ============================================================
# MJPEG STREAM
# ============================================================

def mjpeg_frames(url):
    print("\nConnecting to XIAO stream:")
    print(url)

    response = requests.get(
        url,
        stream=True,
        timeout=15,
    )
    response.raise_for_status()

    print("XIAO stream connected.")

    buffer = b""

    for chunk in response.iter_content(chunk_size=4096):
        if not chunk:
            continue

        buffer += chunk

        while True:
            start = buffer.find(b"\xff\xd8")

            if start == -1:
                break

            end = buffer.find(b"\xff\xd9", start + 2)

            if end == -1:
                break

            jpg = buffer[start:end + 2]
            buffer = buffer[end + 2:]

            frame = cv2.imdecode(
                np.frombuffer(jpg, dtype=np.uint8),
                cv2.IMREAD_COLOR,
            )

            if frame is not None:
                yield frame

# ============================================================
# MEDIAPIPE LANDMARK EXTRACTION
# 63 left + 63 right + 28 pose = 154
# ============================================================

def extract_landmarks(frame):
    try:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

        h, w = rgb.shape[:2]
        size = max(h, w)

        square = np.zeros((size, size, 3), dtype=np.uint8)

        y0 = (size - h) // 2
        x0 = (size - w) // 2

        square[y0:y0 + h, x0:x0 + w] = rgb

        mp_image = mp.Image(
            image_format=mp.ImageFormat.SRGB,
            data=square,
        )

        hand_result = hand_landmarker.detect(mp_image)
        pose_result = pose_landmarker.detect(mp_image)

        left_hand = np.zeros(63, dtype=np.float32)
        right_hand = np.zeros(63, dtype=np.float32)
        pose_lm = np.zeros(28, dtype=np.float32)

        nose_x = None

        # ---------------- POSE ----------------

        if pose_result.pose_landmarks:
            pose = pose_result.pose_landmarks[0]

            pose_indices = [
                0,
                11,
                12,
                13,
                14,
                15,
                16,
            ]

            values = []

            for i in pose_indices:
                lm = pose[i]

                values.extend(
                    [
                        lm.x,
                        lm.y,
                        lm.z,
                        lm.visibility,
                    ]
                )

            pose_lm = np.array(values, dtype=np.float32)
            nose_x = pose[0].x

        # ---------------- HANDS ----------------

        if hand_result.hand_landmarks:
            for idx, hand in enumerate(hand_result.hand_landmarks):
                data = np.array(
                    [[lm.x, lm.y, lm.z] for lm in hand],
                    dtype=np.float32,
                ).flatten()

                if len(data) != 63:
                    continue

                # Match the original training preprocessing:
                # with pose available, place hands by wrist location
                # relative to the nose.
                if nose_x is not None:
                    wrist_x = hand[0].x

                    if wrist_x < nose_x:
                        right_hand = data
                    else:
                        left_hand = data

                else:
                    try:
                        handedness = (
                            hand_result
                            .handedness[idx][0]
                            .category_name
                        )

                        if handedness == "Left":
                            left_hand = data
                        else:
                            right_hand = data

                    except Exception:
                        pass

        output = np.concatenate(
            [
                left_hand,
                right_hand,
                pose_lm,
            ]
        ).astype(np.float32)

        if output.shape[0] != 154:
            raise RuntimeError(
                f"Landmark size is {output.shape[0]}, expected 154"
            )

        return output

    except Exception as e:
        print("Landmark extraction warning:", repr(e))
        return np.zeros(154, dtype=np.float32)

# ============================================================
# LANDMARK INTERPOLATION
# ============================================================

def interpolate_landmarks(landmarks_seq):
    arr = np.array(landmarks_seq, dtype=np.float32)

    if arr.ndim != 2 or arr.shape[1] != 154:
        raise ValueError(
            f"Expected landmark array (T,154), got {arr.shape}"
        )

    T, F = arr.shape
    out = arr.copy()

    for i in range(F):
        seq = arr[:, i]
        valid = np.where(seq != 0)[0]

        if len(valid) >= 2:
            out[:, i] = np.interp(
                np.arange(T),
                valid,
                seq[valid],
            )

        elif len(valid) == 1:
            out[:, i] = seq[valid[0]]

    # Match training preprocessing.
    out[:, :126] = np.clip(
        out[:, :126],
        0.0,
        1.0,
    )

    return out

# ============================================================
# LANDMARK NORMALIZATION
# ============================================================

def normalize_landmarks(landmarks):
    landmarks = np.asarray(
        landmarks,
        dtype=np.float32,
    ).copy()

    T = landmarks.shape[0]

    hand1 = landmarks[:, :63].reshape(T, 21, 3)
    hand2 = landmarks[:, 63:126].reshape(T, 21, 3)
    pose = landmarks[:, 126:].reshape(T, 7, 4)

    all_xyz = np.concatenate(
        [
            hand1.reshape(T * 21, 3),
            hand2.reshape(T * 21, 3),
            pose[:, :, :3].reshape(T * 7, 3),
        ],
        axis=0,
    )

    valid = np.any(all_xyz != 0, axis=1)

    if np.any(valid):
        coords = all_xyz[valid].copy()

        mean_xy = np.mean(coords[:, :2], axis=0)

        all_xyz[:, :2] -= mean_xy
        coords[:, :2] -= mean_xy

        maxd = np.max(
            np.linalg.norm(
                coords[:, :2],
                axis=1,
            )
        )

        if maxd > 0:
            all_xyz[:, :2] /= maxd

        zc = coords[:, 2]

        if len(zc) > 1:
            z_mean = float(np.mean(zc))
            z_std = float(np.std(zc))

            if z_std > 0:
                all_xyz[:, 2] = (
                    all_xyz[:, 2] - z_mean
                ) / z_std

    hand1_norm = all_xyz[:T * 21].reshape(T, 21, 3)

    hand2_norm = all_xyz[
        T * 21:T * 42
    ].reshape(T, 21, 3)

    pose_xyz = all_xyz[
        T * 42:
    ].reshape(T, 7, 3)

    normalized = np.zeros(
        (T, 154),
        dtype=np.float32,
    )

    for t in range(T):
        normalized[t] = np.concatenate(
            [
                hand1_norm[t].flatten(),
                hand2_norm[t].flatten(),
                pose_xyz[t].flatten(),
                pose[t, :, 3],
            ]
        )

    return normalized

# ============================================================
# VISUAL PREPROCESSING
# ============================================================

def prepare_frames(frames):
    processed = []

    frame_size = tuple(config.FRAME_SIZE)

    # OpenCV resize expects (width, height)
    target_w = int(frame_size[0])
    target_h = int(frame_size[1])

    for frame in frames:
        resized = cv2.resize(
            frame,
            (target_w, target_h),
        )

        rgb = cv2.cvtColor(
            resized,
            cv2.COLOR_BGR2RGB,
        )

        rgb = rgb.astype(np.float32) / 255.0

        chw = np.transpose(
            rgb,
            (2, 0, 1),
        )

        processed.append(chw)

    return np.stack(processed).astype(np.float32)

# ============================================================
# ISL PREDICTION
# ============================================================

def predict_isl(frames, landmarks):
    visual = prepare_frames(frames)

    landmarks = interpolate_landmarks(landmarks)
    landmarks = normalize_landmarks(landmarks)

    print("\nISL input shapes:")
    print("Visual   :", visual.shape)
    print("Landmarks:", landmarks.shape)

    visual_tensor = (
        torch.from_numpy(visual)
        .unsqueeze(0)
        .to(DEVICE)
    )

    landmark_tensor = (
        torch.from_numpy(landmarks)
        .unsqueeze(0)
        .to(DEVICE)
    )

    with torch.no_grad():
        logits = isl_model(
            visual_tensor,
            landmark_tensor,
        )

        probabilities = torch.softmax(
            logits,
            dim=1,
        )[0]

    predicted_index = int(
        torch.argmax(probabilities).item()
    )

    confidence = float(
        probabilities[predicted_index].item()
    )

    predicted_sign = CLASS_NAMES[predicted_index]

    return (
        predicted_index,
        predicted_sign,
        confidence,
        probabilities.cpu().numpy(),
    )

# ============================================================
# MiVOLO UTILITIES
# ============================================================

def to_tensor(value):
    if isinstance(value, torch.Tensor):
        tensor = value
    else:
        tensor = torch.as_tensor(value)

    if tensor.ndim == 3:
        tensor = tensor.unsqueeze(0)

    return tensor.to(DEVICE)


def processor_to_inputs(processed):
    """
    Convert the custom MiVOLO processor output into torch tensors.
    """
    if not hasattr(processed, "items"):
        raise TypeError(
            f"Unexpected processor output type: {type(processed)}"
        )

    inputs = {}

    for key, value in processed.items():
        inputs[key] = to_tensor(value)

    return inputs


def run_mivolo(processed):
    """
    Support both known MiVOLO forward APIs:
      1) model(faces_input=..., body_input=...)
      2) model(pixel_values=...)
      3) model(**processor_output)
    """
    inputs = processor_to_inputs(processed)

    forward_params = inspect.signature(
        mivolo_model.forward
    ).parameters

    # Most local MiVOLO custom implementations expose pixel_values
    # from the image processor and expect face/body inputs.
    if (
        "faces_input" in forward_params
        and "body_input" in forward_params
    ):
        pixel_values = inputs.get("pixel_values")

        if pixel_values is None:
            if len(inputs) == 1:
                pixel_values = next(iter(inputs.values()))
            else:
                raise KeyError(
                    "MiVOLO processor did not return pixel_values."
                )

        return mivolo_model(
            faces_input=pixel_values,
            body_input=pixel_values.clone(),
        )

    if "pixel_values" in forward_params:
        pixel_values = inputs.get("pixel_values")

        if pixel_values is None:
            if len(inputs) == 1:
                pixel_values = next(iter(inputs.values()))
            else:
                raise KeyError(
                    "MiVOLO processor did not return pixel_values."
                )

        return mivolo_model(
            pixel_values=pixel_values
        )

    return mivolo_model(**inputs)


def extract_age_from_output(output):
    if hasattr(output, "age_output"):
        value = output.age_output

        if isinstance(value, torch.Tensor):
            return float(value.reshape(-1)[0].item())

    if hasattr(output, "age"):
        value = output.age

        if isinstance(value, torch.Tensor):
            return float(value.reshape(-1)[0].item())

        try:
            return float(value)
        except Exception:
            pass

    if isinstance(output, dict):
        for key in ("age_output", "age"):
            if key in output:
                value = output[key]

                if isinstance(value, torch.Tensor):
                    return float(value.reshape(-1)[0].item())

                try:
                    return float(value)
                except Exception:
                    pass

    return None

# ============================================================
# MiVOLO AGE PREDICTION
# ============================================================

def predict_age(frame):
    try:
        # ---------------- YOLO ----------------

        results = yolo(
            frame,
            verbose=False,
        )

        best_crop = None
        best_area = 0

        for result in results:
            if result.boxes is None:
                continue

            for box in result.boxes:
                xyxy = (
                    box.xyxy[0]
                    .detach()
                    .cpu()
                    .numpy()
                )

                x1, y1, x2, y2 = map(int, xyxy)

                x1 = max(0, x1)
                y1 = max(0, y1)
                x2 = min(frame.shape[1], x2)
                y2 = min(frame.shape[0], y2)

                if x2 <= x1 or y2 <= y1:
                    continue

                area = (x2 - x1) * (y2 - y1)

                if area > best_area:
                    best_area = area
                    best_crop = frame[y1:y2, x1:x2]

        if best_crop is None or best_crop.size == 0:
            return None

        # The local custom processor previously required
        # List[numpy.ndarray], not PIL and not return_tensors="pt".
        rgb = cv2.cvtColor(
            best_crop,
            cv2.COLOR_BGR2RGB,
        )

        processed = processor(
            images=[rgb]
        )

        with torch.no_grad():
            output = run_mivolo(processed)

        age = extract_age_from_output(output)

        if age is None:
            print("\nMiVOLO output did not expose an age value.")
            print("Output type:", type(output))
            print(output)

        return age

    except Exception as e:
        print(
            "\nAge prediction error:",
            repr(e),
        )
        return None

# ============================================================
# AGE GROUP
# ============================================================

def get_age_group(age):
    if age is None:
        return "Unknown"

    if age < 13:
        return "Child"

    if age < 18:
        return "Teen"

    if age < 60:
        return "Adult"

    return "Senior"

# ============================================================
# MAIN
# ============================================================

def main():
    print("\n" + "=" * 70)
    print("STARTING LIVE SYSTEM")
    print("=" * 70)

    stream = mjpeg_frames(STREAM_URL)

    print("\nWaiting for XIAO camera frame...")

    try:
        first_frame = next(stream)

    except StopIteration:
        print("ERROR: Could not get a camera frame.")
        return

    print("Camera frame:", first_frame.shape)

    # ========================================================
    # AGE PHASE
    # Startup only. Age is then locked.
    # ========================================================

    print("\n" + "=" * 70)
    print("AGE ESTIMATION PHASE")
    print("=" * 70)

    age_samples = []
    age_start = time.time()

    while time.time() - age_start < 7:
        try:
            frame = next(stream)

        except StopIteration:
            break

        age = predict_age(frame)

        if age is not None and np.isfinite(age):
            age_samples.append(float(age))

            print(
                f"\rAge sample: {age:.1f}",
                end="",
                flush=True,
            )

    print()

    if age_samples:
        age = float(np.median(age_samples))
        age_group = get_age_group(age)

        print(f"Estimated age: {age:.1f}")
        print(f"Age group    : {age_group}")
        print(f"Samples used : {len(age_samples)}")

    else:
        age = None
        age_group = "Unknown"

        print("Could not estimate age.")

    print("\nAge estimation finished.")
    print("Age is now locked; MiVOLO will not run during ISL recognition.")

    # ========================================================
    # ISL PHASE
    # ========================================================

    print("\n" + "=" * 70)
    print(
        f"COLLECTING {config.NUM_FRAMES} FRAMES FOR ISL"
    )
    print("=" * 70)

    frames = []
    landmarks_seq = []

    while len(frames) < config.NUM_FRAMES:
        try:
            frame = next(stream)

        except StopIteration:
            print("Camera stream ended.")
            return

        landmarks = extract_landmarks(frame)

        frames.append(frame)
        landmarks_seq.append(landmarks)

        print(
            f"\rFrame {len(frames):02d}/{config.NUM_FRAMES}",
            end="",
            flush=True,
        )

    print()

    # ========================================================
    # VERIFY INPUTS
    # ========================================================

    print("\nPreparing ISL input...")

    visual_test = prepare_frames(frames)

    landmarks_test = normalize_landmarks(
        interpolate_landmarks(
            landmarks_seq
        )
    )

    print("Visual input   :", visual_test.shape)
    print("Landmark input :", landmarks_test.shape)

    # ========================================================
    # PREDICT SIGN
    # ========================================================

    print("\nRunning ISL model...")

    (
        predicted_index,
        predicted_sign,
        confidence,
        probabilities,
    ) = predict_isl(
        frames,
        landmarks_seq,
    )

    # ========================================================
    # RESULT
    # ========================================================

    print("\n" + "=" * 70)
    print("FINAL RESULT")
    print("=" * 70)

    if age is not None:
        print(f"Age            : {age:.1f}")
    else:
        print("Age            : Unknown")

    print(f"Age group      : {age_group}")
    print(
        f"Predicted sign : "
        f"{str(predicted_sign).strip()}"
    )
    print(
        f"Confidence     : "
        f"{confidence * 100:.2f}%"
    )

    print("\nAll class probabilities:")

    for i, prob in enumerate(probabilities):
        name = str(CLASS_NAMES[i]).strip()

        print(
            f"{i}: "
            f"{name:20s} "
            f"{prob * 100:.2f}%"
        )

    print("=" * 70)

    # ========================================================
    # DISPLAY FINAL FRAME
    # ========================================================

    display_frame = frames[-1].copy()

    age_text = (
        f"Age: {age:.1f} ({age_group})"
        if age is not None
        else "Age: Unknown"
    )

    cv2.putText(
        display_frame,
        age_text,
        (20, 40),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.8,
        (0, 255, 0),
        2,
    )

    cv2.putText(
        display_frame,
        f"Sign: {str(predicted_sign).strip()}",
        (20, 80),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.8,
        (0, 255, 0),
        2,
    )

    cv2.putText(
        display_frame,
        f"Confidence: {confidence * 100:.1f}%",
        (20, 120),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.75,
        (0, 255, 0),
        2,
    )

    cv2.imshow(
        "XIAO ISL System",
        display_frame,
    )

    print("\nPress Q or ESC to close.")

    while True:
        key = cv2.waitKey(100) & 0xFF

        if key in (
            ord("q"),
            ord("Q"),
            27,
        ):
            break

    cv2.destroyAllWindows()

# ============================================================
# RUN
# ============================================================

if __name__ == "__main__":
    main()
