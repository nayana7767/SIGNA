import time
from collections import deque
from pathlib import Path

import cv2
import numpy as np
import requests
import torch
from huggingface_hub import hf_hub_download

from mivolo.model.mi_volo import MiVOLO
from mivolo.model.yolo_detector import Detector


# ============================================================
# SETTINGS
# ============================================================

STREAM_URL = "http://192.168.18.83/stream"

MEASURE_SECONDS = 10.0
MAX_FACE_MISSES = 8

# Tracking thresholds
MIN_IOU = 0.15
MAX_CENTER_DISTANCE_FACTOR = 1.5

# Ignore clearly bad age outputs
MIN_VALID_AGE = 1.0
MAX_VALID_AGE = 100.0

PROJECT_DIR = Path(__file__).resolve().parent
MODEL_DIR = PROJECT_DIR / "models"
MODEL_DIR.mkdir(parents=True, exist_ok=True)

DEVICE = "cuda:0" if torch.cuda.is_available() else "cpu"


# ============================================================
# OFFICIAL MODEL DOWNLOADS
# ============================================================

def download_models():
    print("\nChecking official MiVOLO model files...")

    detector_path = hf_hub_download(
        repo_id="iitolstykh/YOLO-Face-Person-Detector",
        filename="yolov8x_person_face.pt",
        local_dir=str(MODEL_DIR),
    )

    checkpoint_path = hf_hub_download(
        repo_id="iitolstykh/demo_xnet_volo_cross",
        filename="mivolo_v2_384_0.15.pth.tar",
        local_dir=str(MODEL_DIR),
    )

    print("Detector :", detector_path)
    print("MiVOLO v2:", checkpoint_path)

    return detector_path, checkpoint_path


# ============================================================
# MJPEG CAMERA STREAM
# ============================================================

def mjpeg_frames(url):
    print("\nConnecting to XIAO camera:")
    print(url)

    response = requests.get(
        url,
        stream=True,
        timeout=15,
    )
    response.raise_for_status()

    print("Camera connected.")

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
# BOX HELPERS
# ============================================================

def box_area(box):
    x1, y1, x2, y2 = box
    return max(0.0, x2 - x1) * max(0.0, y2 - y1)


def box_center(box):
    x1, y1, x2, y2 = box
    return (
        (x1 + x2) / 2.0,
        (y1 + y2) / 2.0,
    )


def box_iou(a, b):
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b

    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)

    iw = max(0.0, ix2 - ix1)
    ih = max(0.0, iy2 - iy1)

    inter = iw * ih
    union = box_area(a) + box_area(b) - inter

    if union <= 0:
        return 0.0

    return inter / union


def center_distance(a, b):
    ax, ay = box_center(a)
    bx, by = box_center(b)

    return float(
        np.hypot(ax - bx, ay - by)
    )


# ============================================================
# GET FACE CANDIDATES FROM OFFICIAL YOLO DETECTOR
# ============================================================

def get_face_candidates(detected):
    candidates = []

    face_indices = detected.get_bboxes_inds("face")

    for face_ind in face_indices:
        bbox = (
            detected.get_bbox_by_ind(face_ind)
            .detach()
            .cpu()
            .numpy()
            .astype(float)
        )

        age = detected.ages[face_ind]

        candidates.append(
            {
                "index": face_ind,
                "box": tuple(bbox.tolist()),
                "age": age,
            }
        )

    return candidates


# ============================================================
# INITIAL FACE SELECTION
# ============================================================

def choose_initial_face(candidates, frame_shape):
    if not candidates:
        return None

    h, w = frame_shape[:2]
    frame_center = np.array(
        [w / 2.0, h / 2.0],
        dtype=np.float32,
    )

    best = None
    best_score = -1e18

    for candidate in candidates:
        box = candidate["box"]

        cx, cy = box_center(box)
        center = np.array([cx, cy], dtype=np.float32)

        distance = float(
            np.linalg.norm(center - frame_center)
        )

        # Prefer larger faces near the center.
        score = box_area(box) - 20.0 * distance

        if score > best_score:
            best_score = score
            best = candidate

    return best


# ============================================================
# KEEP SAME FACE LOCKED
# ============================================================

def choose_locked_face(candidates, previous_box):
    if not candidates or previous_box is None:
        return None

    # 1) Prefer overlap with the previous face.
    best = max(
        candidates,
        key=lambda c: box_iou(
            c["box"],
            previous_box,
        ),
    )

    best_iou = box_iou(
        best["box"],
        previous_box,
    )

    if best_iou >= MIN_IOU:
        return best

    # 2) If the head moved quickly, use center distance.
    prev_w = max(
        1.0,
        previous_box[2] - previous_box[0],
    )
    prev_h = max(
        1.0,
        previous_box[3] - previous_box[1],
    )

    allowed_distance = (
        max(prev_w, prev_h)
        * MAX_CENTER_DISTANCE_FACTOR
    )

    best = min(
        candidates,
        key=lambda c: center_distance(
            c["box"],
            previous_box,
        ),
    )

    distance = center_distance(
        best["box"],
        previous_box,
    )

    if distance <= allowed_distance:
        return best

    return None


# ============================================================
# ROBUST FINAL AGE
# ============================================================

def robust_locked_age(samples):
    values = np.asarray(
        samples,
        dtype=np.float32,
    )

    if len(values) == 0:
        return None

    median = float(np.median(values))

    if len(values) < 4:
        return median

    deviations = np.abs(values - median)
    mad = float(np.median(deviations))

    if mad > 0:
        threshold = max(
            2.5,
            3.0 * mad,
        )

        filtered = values[
            deviations <= threshold
        ]

        if len(filtered) > 0:
            values = filtered

    return float(np.median(values))


# ============================================================
# DRAW
# ============================================================

def draw_box(frame, box):
    if box is None:
        return

    x1, y1, x2, y2 = map(int, box)

    cv2.rectangle(
        frame,
        (x1, y1),
        (x2, y2),
        (0, 255, 0),
        2,
    )


# ============================================================
# MAIN
# ============================================================

def main():
    print("=" * 70)
    print("OFFICIAL MiVOLO V2 + FACE/PERSON DETECTOR")
    print("10 SECOND AGE MEASUREMENT + FINAL AGE LOCK")
    print("=" * 70)
    print("Device:", DEVICE)

    detector_path, checkpoint_path = download_models()

    print("\nLoading official YOLO face/person detector...")

    detector = Detector(
        weights=detector_path,
        device=DEVICE,
        verbose=False,
    )

    print("Detector loaded.")

    print("\nLoading MiVOLO v2...")

    age_model = MiVOLO(
        ckpt_path=checkpoint_path,
        device=DEVICE,
        half=True,
        disable_faces=False,
        use_persons=True,
        verbose=False,
    )

    print("MiVOLO v2 loaded.")

    stream = mjpeg_frames(STREAM_URL)

    locked_box = None
    misses = 0

    measurement_start = None
    age_samples = []
    recent_samples = deque(maxlen=10)

    age_locked = False
    final_age = None

    print("\nStand in front of the camera.")
    print("The same face will be tracked for 10 seconds.")
    print("Then the age will be locked and will stop changing.")
    print("Press Q or ESC to quit.\n")

    for frame in stream:
        display = frame.copy()

        # After the final age is locked, we still run only the
        # detector to keep the green box following the same face.
        detected = detector.predict(frame)

        # Run MiVOLO only during the 10-second measuring phase.
        if not age_locked:
            age_model.predict(
                frame,
                detected,
            )

        candidates = get_face_candidates(
            detected
        )

        # ----------------------------------------------------
        # ACQUIRE / TRACK SAME FACE
        # ----------------------------------------------------

        if locked_box is None:
            chosen = choose_initial_face(
                candidates,
                frame.shape,
            )

            if chosen is not None:
                locked_box = chosen["box"]
                misses = 0

                # Start timer only once a real face is acquired.
                measurement_start = time.time()
                age_samples.clear()
                recent_samples.clear()

                print(
                    "Face locked. "
                    "Starting 10-second measurement..."
                )

        else:
            chosen = choose_locked_face(
                candidates,
                locked_box,
            )

            if chosen is not None:
                locked_box = chosen["box"]
                misses = 0

            else:
                misses += 1

                # Hold the old target briefly instead of
                # instantly jumping to another person.
                if misses > MAX_FACE_MISSES:
                    locked_box = None
                    misses = 0

                    if not age_locked:
                        measurement_start = None
                        age_samples.clear()
                        recent_samples.clear()

                        print(
                            "\nFace lock lost. "
                            "Waiting for the same subject again..."
                        )

                    continue

        # ----------------------------------------------------
        # COLLECT AGE ONLY FROM THE LOCKED FACE
        # ----------------------------------------------------

        if (
            not age_locked
            and locked_box is not None
            and measurement_start is not None
        ):
            elapsed = (
                time.time()
                - measurement_start
            )

            remaining = max(
                0.0,
                MEASURE_SECONDS - elapsed,
            )

            if chosen is not None:
                age = chosen["age"]

                if age is not None:
                    age = float(age)

                    if (
                        np.isfinite(age)
                        and MIN_VALID_AGE
                        <= age
                        <= MAX_VALID_AGE
                    ):
                        age_samples.append(age)
                        recent_samples.append(age)

            if recent_samples:
                smoothed_age = float(
                    np.median(
                        np.asarray(
                            recent_samples,
                            dtype=np.float32,
                        )
                    )
                )
            else:
                smoothed_age = None

            if smoothed_age is not None:
                print(
                    f"\rSamples: {len(age_samples):02d} | "
                    f"Current stable age: {smoothed_age:5.1f} | "
                    f"Lock in: {remaining:4.1f}s",
                    end="",
                    flush=True,
                )

            # Exactly after 10 seconds, freeze the value.
            if elapsed >= MEASURE_SECONDS:
                final_age = robust_locked_age(
                    age_samples
                )

                if final_age is not None:
                    age_locked = True

                    print()
                    print("=" * 70)
                    print(
                        f"FINAL AGE LOCKED: "
                        f"{round(final_age)} years "
                        f"(raw median {final_age:.1f})"
                    )
                    print(
                        "Valid samples:",
                        len(age_samples),
                    )
                    print("=" * 70)

                else:
                    # No usable prediction was obtained.
                    # Reacquire and try another clean 10-second run.
                    locked_box = None
                    measurement_start = None
                    age_samples.clear()
                    recent_samples.clear()

                    print(
                        "\nNo valid age samples. "
                        "Reacquiring face..."
                    )

        # ----------------------------------------------------
        # DISPLAY
        # ----------------------------------------------------

        draw_box(
            display,
            locked_box,
        )

        if age_locked:
            cv2.putText(
                display,
                "AGE LOCKED",
                (20, 38),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.85,
                (0, 255, 0),
                2,
            )

            cv2.putText(
                display,
                f"Age: {round(final_age)}",
                (20, 82),
                cv2.FONT_HERSHEY_SIMPLEX,
                1.15,
                (0, 255, 0),
                3,
            )

        elif measurement_start is None:
            cv2.putText(
                display,
                "Waiting for face...",
                (20, 38),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (0, 255, 255),
                2,
            )

        else:
            elapsed = (
                time.time()
                - measurement_start
            )

            remaining = max(
                0.0,
                MEASURE_SECONDS - elapsed,
            )

            cv2.putText(
                display,
                "FACE LOCKED",
                (20, 38),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (0, 255, 0),
                2,
            )

            cv2.putText(
                display,
                f"Age locks in: {remaining:.1f}s",
                (20, 76),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.75,
                (0, 255, 255),
                2,
            )

            if recent_samples:
                smoothed_age = float(
                    np.median(
                        np.asarray(
                            recent_samples,
                            dtype=np.float32,
                        )
                    )
                )

                cv2.putText(
                    display,
                    f"Stable age: {smoothed_age:.1f}",
                    (20, 114),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.78,
                    (0, 255, 255),
                    2,
                )

        cv2.imshow(
            "MiVOLO Official - 10 Second Age Lock",
            display,
        )

        key = cv2.waitKey(1) & 0xFF

        if key in (
            ord("q"),
            ord("Q"),
            27,
        ):
            break

    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
