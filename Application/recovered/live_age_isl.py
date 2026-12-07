import sys
import os
from pathlib import Path
import time
import json
import signal

# ============================================================
# WINDOWS FIX
# ============================================================

if not hasattr(signal, "SIGALRM"):
    signal.SIGALRM = 14

# ============================================================
# IMPORTS
# ============================================================

import cv2
import numpy as np
import requests
import torch

from PIL import Image
from transformers import AutoImageProcessor

# ============================================================
# PATHS
# ============================================================

PROJECT_DIR = os.environ.get("SIGNA_PROJECT_DIR", str(Path(__file__).resolve().parents[2] / "Runtime_Assets"))

MI_VOLO_DIR = PROJECT_DIR + r"\MiVOLO\models\mivolo_v2"

YOLO_MODEL_PATH = (
    PROJECT_DIR +
    r"\MiVOLO\models\yolov8x_person_face.pt"
)

ISL_SOURCE_DIR = (
    PROJECT_DIR +
    r"\ISL_Model_Source"
)

ISL_CHECKPOINT = (
    PROJECT_DIR +
    r"\ISL_Pretrained\best_model_new.pth"
)

ISL_CONFIG = (
    PROJECT_DIR +
    r"\ISL_Pretrained\config.json"
)

ISL_METADATA = (
    PROJECT_DIR +
    r"\ISL_Pretrained\metadata.json"
)

STREAM_URL = "http://192.168.18.83/stream"

# ============================================================
# PYTHON PATH
# ============================================================

sys.path.insert(
    0,
    PROJECT_DIR + r"\MiVOLO\models"
)

sys.path.insert(
    0,
    ISL_SOURCE_DIR
)

# ============================================================
# MiVOLO
# ============================================================

from mivolo_v2.configuration_mivolo import MiVOLOConfig

from mivolo_v2.modeling_mivolo import (
    MiVOLOForImageClassification
)

# ============================================================
# ISL
# ============================================================

from ultralytics import YOLO

from configs.config import Config

from models.two_stream_transformer import (
    TwoStreamTransformer
)

# ============================================================
# MEDIAPIPE
# ============================================================

import mediapipe as mp

from mediapipe.tasks import python

from mediapipe.tasks.python import vision


# ============================================================
# DEVICE
# ============================================================

DEVICE = torch.device(
    "cuda" if torch.cuda.is_available()
    else "cpu"
)

print("=" * 60)
print("DEVICE:", DEVICE)
print("=" * 60)


# ============================================================
# ISL METADATA
# ============================================================

print("\nLoading ISL metadata...")

with open(
    ISL_METADATA,
    "r",
    encoding="utf-8"
) as f:

    isl_metadata = json.load(f)

CLASS_NAMES = isl_metadata["class_names"]

print("\nISL classes:")

for i, name in enumerate(CLASS_NAMES):

    print(
        f"{i}: {name.strip()}"
    )


# ============================================================
# ISL CONFIG
# ============================================================

print("\nLoading ISL configuration...")

with open(
    ISL_CONFIG,
    "r",
    encoding="utf-8"
) as f:

    isl_config_json = json.load(f)


config = Config()

config.NUM_CLASSES = (
    isl_config_json["num_classes"]
)

config.NUM_FRAMES = (
    isl_config_json["num_frames"]
)

config.FRAME_SIZE = tuple(
    isl_config_json["image_size"]
)

print(
    "ISL NUM_CLASSES:",
    config.NUM_CLASSES
)

print(
    "ISL NUM_FRAMES:",
    config.NUM_FRAMES
)

print(
    "ISL FRAME_SIZE:",
    config.FRAME_SIZE
)


# ============================================================
# ISL MODEL
# ============================================================

print("\nCreating ISL model...")

isl_model = TwoStreamTransformer(
    config
).to(DEVICE)

checkpoint = torch.load(
    ISL_CHECKPOINT,
    map_location=DEVICE,
    weights_only=False
)

isl_model.load_state_dict(
    checkpoint["model_state_dict"]
)

isl_model.eval()

print(
    "\nISL model loaded successfully."
)


# ============================================================
# MiVOLO PROCESSOR
# ============================================================

print("\nLoading MiVOLO processor...")

processor = AutoImageProcessor.from_pretrained(
    MI_VOLO_DIR,
    local_files_only=True,
    trust_remote_code=True
)

print(
    "MiVOLO processor loaded successfully."
)


# ============================================================
# MiVOLO CONFIG
# ============================================================

print("\nLoading MiVOLO config...")

mivolo_config = MiVOLOConfig.from_pretrained(
    MI_VOLO_DIR,
    local_files_only=True
)

print(
    "MiVOLO config loaded successfully."
)


# ============================================================
# MiVOLO MODEL
# ============================================================

print("\nLoading MiVOLO model...")

mivolo_model = (
    MiVOLOForImageClassification
    .from_pretrained(
        MI_VOLO_DIR,
        config=mivolo_config,
        local_files_only=True
    )
)

mivolo_model = mivolo_model.to(
    DEVICE
)

mivolo_model.eval()

print(
    "MiVOLO model loaded successfully."
)


# ============================================================
# YOLO
# ============================================================

print("\nLoading YOLO person/face model...")

yolo = YOLO(
    YOLO_MODEL_PATH
)

print(
    "YOLO loaded successfully."
)


# ============================================================
# MEDIAPIPE MODELS
# ============================================================

print("\nLoading MediaPipe Tasks...")

HAND_MODEL = (
    PROJECT_DIR +
    r"\hand_landmarker.task"
)

POSE_MODEL = (
    PROJECT_DIR +
    r"\pose_landmarker.task"
)

hand_options = vision.HandLandmarkerOptions(
    base_options=python.BaseOptions(
        model_asset_path=HAND_MODEL
    ),
    running_mode=vision.RunningMode.IMAGE,
    num_hands=2
)

pose_options = vision.PoseLandmarkerOptions(
    base_options=python.BaseOptions(
        model_asset_path=POSE_MODEL
    ),
    running_mode=vision.RunningMode.IMAGE
)

hand_landmarker = (
    vision.HandLandmarker
    .create_from_options(
        hand_options
    )
)

pose_landmarker = (
    vision.PoseLandmarker
    .create_from_options(
        pose_options
    )
)

print(
    "MediaPipe loaded successfully."
)


# ============================================================
# MJPEG STREAM
# ============================================================

def mjpeg_frames(url):

    print("\nConnecting to XIAO stream:")
    print(url)

    response = requests.get(
        url,
        stream=True,
        timeout=15
    )

    response.raise_for_status()

    print(
        "XIAO stream connected."
    )

    buffer = b""

    for chunk in response.iter_content(
        chunk_size=4096
    ):

        if not chunk:
            continue

        buffer += chunk

        while True:

            start = buffer.find(
                b"\xff\xd8"
            )

            if start == -1:
                break

            end = buffer.find(
                b"\xff\xd9",
                start + 2
            )

            if end == -1:
                break

            jpg = buffer[
                start:end + 2
            ]

            buffer = buffer[
                end + 2:
            ]

            frame = cv2.imdecode(
                np.frombuffer(
                    jpg,
                    dtype=np.uint8
                ),
                cv2.IMREAD_COLOR
            )

            if frame is not None:
                yield frame


# ============================================================
# MEDIAPIPE LANDMARKS
# ============================================================

def extract_landmarks(frame):

    try:

        rgb = cv2.cvtColor(
            frame,
            cv2.COLOR_BGR2RGB
        )

        h, w = rgb.shape[:2]

        size = max(
            h,
            w
        )

        square = np.zeros(
            (
                size,
                size,
                3
            ),
            dtype=np.uint8
        )

        y0 = (
            size - h
        ) // 2

        x0 = (
            size - w
        ) // 2

        square[
            y0:y0 + h,
            x0:x0 + w
        ] = rgb

        mp_image = mp.Image(
            image_format=mp.ImageFormat.SRGB,
            data=square
        )

        hand_result = (
            hand_landmarker.detect(
                mp_image
            )
        )

        pose_result = (
            pose_landmarker.detect(
                mp_image
            )
        )

        left_hand = np.zeros(
            63,
            dtype=np.float32
        )

        right_hand = np.zeros(
            63,
            dtype=np.float32
        )

        pose_lm = np.zeros(
            28,
            dtype=np.float32
        )

        nose_x = None

        if pose_result.pose_landmarks:

            pose = (
                pose_result.pose_landmarks[0]
            )

            pose_indices = [
                0,
                11,
                12,
                13,
                14,
                15,
                16
            ]

            values = []

            for i in pose_indices:

                lm = pose[i]

                values.extend([
                    lm.x,
                    lm.y,
                    lm.z,
                    lm.visibility
                ])

            pose_lm = np.array(
                values,
                dtype=np.float32
            )

            nose_x = pose[0].x

        if hand_result.hand_landmarks:

            for idx, hand in enumerate(
                hand_result.hand_landmarks
            ):

                data = np.array(
                    [
                        [
                            lm.x,
                            lm.y,
                            lm.z
                        ]
                        for lm in hand
                    ],
                    dtype=np.float32
                ).flatten()

                if len(data) != 63:
                    continue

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

        return np.concatenate([
            left_hand,
            right_hand,
            pose_lm
        ]).astype(np.float32)

    except Exception:

        return np.zeros(
            154,
            dtype=np.float32
        )


# ============================================================
# INTERPOLATION
# ============================================================

def interpolate_landmarks(
    landmarks_seq
):

    arr = np.array(
        landmarks_seq,
        dtype=np.float32
    )

    T, F = arr.shape

    out = arr.copy()

    for i in range(F):

        seq = arr[:, i]

        valid = np.where(
            seq != 0
        )[0]

        if len(valid) >= 2:

            out[:, i] = np.interp(
                np.arange(T),
                valid,
                seq[valid]
            )

        elif len(valid) == 1:

            out[:, i] = (
                seq[valid[0]]
            )

    out[:, :126] = np.clip(
        out[:, :126],
        0.0,
        1.0
    )

    return out


# ============================================================
# NORMALIZATION
# ============================================================

def normalize_landmarks(
    landmarks
):

    landmarks = landmarks.copy()

    T = landmarks.shape[0]

    hand1 = landmarks[
        :, :63
    ].reshape(
        T,
        21,
        3
    )

    hand2 = landmarks[
        :, 63:126
    ].reshape(
        T,
        21,
        3
    )

    pose = landmarks[
        :, 126:
    ].reshape(
        T,
        7,
        4
    )

    all_xyz = np.concatenate([
        hand1.reshape(
            T * 21,
            3
        ),
        hand2.reshape(
            T * 21,
            3
        ),
        pose[:, :, :3].reshape(
            T * 7,
            3
        )
    ], axis=0)

    valid = np.any(
        all_xyz != 0,
        axis=1
    )

    if np.any(valid):

        coords = all_xyz[
            valid
        ]

        all_xyz[:, :2] -= np.mean(
            coords[:, :2],
            axis=0
        )

        maxd = np.max(
            np.linalg.norm(
                coords[:, :2],
                axis=1
            )
        )

        if maxd > 0:

            all_xyz[:, :2] /= maxd

        zc = coords[:, 2]

        if len(zc) > 1:

            zs = np.std(zc)

            if zs > 0:

                all_xyz[:, 2] = (
                    all_xyz[:, 2]
                    - np.mean(zc)
                ) / zs

    hand1 = all_xyz[
        :T * 21
    ].reshape(
        T,
        21,
        3
    )

    hand2 = all_xyz[
        T * 21:T * 42
    ].reshape(
        T,
        21,
        3
    )

    pose_xyz = all_xyz[
        T * 42:
    ].reshape(
        T,
        7,
        3
    )

    normalized = np.zeros(
        (T, 154),
        dtype=np.float32
    )

    for t in range(T):

        normalized[t] = np.concatenate([
            hand1[t].flatten(),
            hand2[t].flatten(),
            pose_xyz[t].flatten(),
            pose[t, :, 3]
        ])

    return normalized


# ============================================================
# VISUAL PREPROCESSING
# ============================================================

def prepare_frames(frames):

    processed = []

    for frame in frames:

        resized = cv2.resize(
            frame,
            (128, 128)
        )

        rgb = cv2.cvtColor(
            resized,
            cv2.COLOR_BGR2RGB
        )

        rgb = (
            rgb.astype(
                np.float32
            ) / 255.0
        )

        chw = np.transpose(
            rgb,
            (2, 0, 1)
        )

        processed.append(chw)

    return np.stack(
        processed
    ).astype(np.float32)


# ============================================================
# ISL PREDICTION
# ============================================================

def predict_isl(
    frames,
    landmarks
):

    visual = prepare_frames(
        frames
    )

    landmarks = interpolate_landmarks(
        landmarks
    )

    landmarks = normalize_landmarks(
        landmarks
    )

    print(
        "\nISL input shapes:"
    )

    print(
        "Visual:",
        visual.shape
    )

    print(
        "Landmarks:",
        landmarks.shape
    )

    visual_tensor = (
        torch.from_numpy(
            visual
        )
        .unsqueeze(0)
        .to(DEVICE)
    )

    landmark_tensor = (
        torch.from_numpy(
            landmarks
        )
        .unsqueeze(0)
        .to(DEVICE)
    )

    with torch.no_grad():

        logits = isl_model(
            visual_tensor,
            landmark_tensor
        )

        probabilities = torch.softmax(
            logits,
            dim=1
        )[0]

    predicted_index = int(
        torch.argmax(
            probabilities
        ).item()
    )

    confidence = float(
        probabilities[
            predicted_index
        ].item()
    )

    predicted_sign = (
        CLASS_NAMES[
            predicted_index
        ]
    )

    return (
        predicted_index,
        predicted_sign,
        confidence,
        probabilities.cpu().numpy()
    )


# ============================================================
# MiVOLO AGE PREDICTION
# ============================================================

def predict_age(frame):

    try:

        results = yolo(
            frame,
            verbose=False
        )

        best_crop = None

        best_area = 0

        for result in results:

            if result.boxes is None:
                continue

            for box in result.boxes:

                xyxy = (
                    box.xyxy[0]
                    .cpu()
                    .numpy()
                )

                x1, y1, x2, y2 = map(
                    int,
                    xyxy
                )

                x1 = max(
                    0,
                    x1
                )

                y1 = max(
                    0,
                    y1
                )

                x2 = min(
                    frame.shape[1],
                    x2
                )

                y2 = min(
                    frame.shape[0],
                    y2
                )

                if (
                    x2 <= x1
                    or
                    y2 <= y1
                ):
                    continue

                area = (
                    x2 - x1
                ) * (
                    y2 - y1
                )

                if area > best_area:

                    best_area = area

                    best_crop = frame[
                        y1:y2,
                        x1:x2
                    ]

        if best_crop is None:

            return None

        if best_crop.size == 0:

            return None

        rgb = cv2.cvtColor(
            best_crop,
            cv2.COLOR_BGR2RGB
        )

        pil_image = Image.fromarray(
            rgb
        )

        processed = processor(
            images=[pil_image]
        )

        if isinstance(
            processed,
            dict
        ):

            inputs = {}

            for key, value in processed.items():

                if isinstance(
                    value,
                    torch.Tensor
                ):

                    tensor = value

                else:

                    tensor = torch.tensor(
                        value
                    )

                if tensor.ndim == 3:

                    tensor = tensor.unsqueeze(0)

                inputs[key] = tensor.to(
                    DEVICE
                )

        else:

            print(
                "\nUnexpected MiVOLO processor output:"
            )

            print(
                type(processed)
            )

            return None

        with torch.no_grad():

            output = mivolo_model(
                **inputs
            )

        if hasattr(
            output,
            "age_output"
        ):

            age_tensor = (
                output.age_output
            )

            age = float(
                age_tensor[0].item()
            )

            return age

        print(
            "\nMiVOLO output:"
        )

        print(
            output
        )

        return None

    except Exception as e:

        print(
            "\nAge prediction error:",
            repr(e)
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

    print("\n")

    print("=" * 60)

    print(
        "LIVE XIAO ESP32-S3 + MiVOLO + ISL"
    )

    print("=" * 60)

    stream = mjpeg_frames(
        STREAM_URL
    )

    print(
        "\nWaiting for XIAO frame..."
    )

    try:

        first_frame = next(stream)

    except StopIteration:

        print(
            "ERROR: Could not get camera frame."
        )

        return

    print(
        "Camera frame:",
        first_frame.shape
    )

    print(
        "\nStarting age estimation..."
    )

    age_samples = []

    age_start = time.time()

    while (
        time.time() - age_start < 7
    ):

        try:

            frame = next(stream)

        except StopIteration:

            break

        age = predict_age(
            frame
        )

        if age is not None:

            age_samples.append(
                age
            )

            print(
                f"\rAge sample: {age:.1f}",
                end=""
            )

    print()

    if age_samples:

        age = float(
            np.median(
                age_samples
            )
        )

        age_group = get_age_group(
            age
        )

        print(
            f"\nEstimated age: {age:.1f}"
        )

        print(
            f"Age group: {age_group}"
        )

        print(
            f"Samples used: "
            f"{len(age_samples)}"
        )

    else:

        age = None

        age_group = "Unknown"

        print(
            "\nCould not estimate age."
        )

    print("\n")

    print("=" * 60)

    print(
        "COLLECTING 30 FRAMES FOR ISL"
    )

    print("=" * 60)

    frames = []

    landmarks_seq = []

    while len(frames) < 30:

        try:

            frame = next(stream)

        except StopIteration:

            print(
                "Camera stream ended."
            )

            return

        landmarks = extract_landmarks(
            frame
        )

        frames.append(
            frame
        )

        landmarks_seq.append(
            landmarks
        )

        print(
            f"\rFrame "
            f"{len(frames):02d}/30",
            end=""
        )

    print()

    print(
        "\nPreparing ISL input..."
    )

    visual_test = prepare_frames(
        frames
    )

    landmarks_test = normalize_landmarks(
        interpolate_landmarks(
            landmarks_seq
        )
    )

    print(
        "Visual input:",
        visual_test.shape
    )

    print(
        "Landmark input:",
        landmarks_test.shape
    )

    print(
        "\nRunning ISL model..."
    )

    (
        predicted_index,
        predicted_sign,
        confidence,
        probabilities
    ) = predict_isl(
        frames,
        landmarks_seq
    )

    print("\n")

    print("=" * 60)

    print("FINAL RESULT")

    print("=" * 60)

    if age is not None:

        print(
            f"Age: {age:.1f}"
        )

    else:

        print(
            "Age: Unknown"
        )

    print(
        f"Age group: {age_group}"
    )

    print(
        f"Predicted sign: "
        f"'{predicted_sign.strip()}'"
    )

    print(
        f"Confidence: "
        f"{confidence * 100:.2f}%"
    )

    print(
        "\nAll class probabilities:"
    )

    for i, prob in enumerate(
        probabilities
    ):

        print(
            f"{i}: "
            f"{CLASS_NAMES[i].strip():20s} "
            f"{prob * 100:.2f}%"
        )

    print(
        "=" * 60
    )

    print(
        "\nPress Q to close camera window."
    )

    display_frame = frames[-1].copy()

    age_text = (
        f"Age: {age:.1f}"
        if age is not None
        else "Age: Unknown"
    )

    cv2.putText(
        display_frame,
        age_text,
        (20, 40),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.9,
        (0, 255, 0),
        2
    )

    cv2.putText(
        display_frame,
        f"Sign: {predicted_sign.strip()}",
        (20, 80),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.9,
        (0, 255, 0),
        2
    )

    cv2.putText(
        display_frame,
        f"Confidence: "
        f"{confidence * 100:.1f}%",
        (20, 120),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.8,
        (0, 255, 0),
        2
    )

    cv2.imshow(
        "XIAO ISL System",
        display_frame
    )

    while True:

        key = cv2.waitKey(100)

        if key in [
            ord("q"),
            ord("Q"),
            27
        ]:

            break

    cv2.destroyAllWindows()


if __name__ == "__main__":

    main()
