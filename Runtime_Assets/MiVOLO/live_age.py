import cv2
import torch
import numpy as np
import time
from collections import deque

from transformers import (
    AutoImageProcessor,
    AutoModelForImageClassification
)

from ultralytics import YOLO


# ============================================================
# SETTINGS
# ============================================================

STREAM_URL = "http://192.168.18.83/stream

MODEL_DIR = r"models\mivolo_v2"
YOLO_MODEL = r"models\yolov8x_person_face.pt"

DEVICE = "cpu"

# Run YOLO every N frames during age detection
YOLO_INTERVAL = 5

# Age detection duration
AGE_ESTIMATION_SECONDS = 7

# Maximum number of age samples stored for smoothing
AGE_HISTORY_SIZE = 30


# ============================================================
# LOAD MiVOLO
# ============================================================

print()
print("======================================")
print("Loading MiVOLO V2...")
print("======================================")

processor = AutoImageProcessor.from_pretrained(
    MODEL_DIR,
    trust_remote_code=True,
    local_files_only=True
)

model = AutoModelForImageClassification.from_pretrained(
    MODEL_DIR,
    trust_remote_code=True,
    local_files_only=True
)

model = model.to(DEVICE)
model.eval()

print("MiVOLO loaded successfully.")


# ============================================================
# LOAD YOLO
# ============================================================

print()
print("======================================")
print("Loading YOLO...")
print("======================================")

detector = YOLO(YOLO_MODEL)

print("YOLO loaded successfully.")


# ============================================================
# OPEN XIAO STREAM
# ============================================================

print()
print("======================================")
print("Opening XIAO camera stream...")
print("======================================")

cap = cv2.VideoCapture(STREAM_URL)

if not cap.isOpened():
    print()
    print("ERROR: Could not open XIAO camera stream.")
    print("Check that the XIAO is powered and connected.")
    raise SystemExit

print("Camera connected successfully.")
print()


# ============================================================
# AGE VARIABLES
# ============================================================

age_history = deque(maxlen=AGE_HISTORY_SIZE)

person_age = None
person_age_group = None

age_locked = False

frame_count = 0

# Start the age estimation timer
age_start_time = time.time()


# ============================================================
# MAIN LOOP
# ============================================================

while True:

    ret, frame = cap.read()

    if not ret:
        continue

    frame_count += 1

    # ========================================================
    # AGE DETECTION PHASE
    # ========================================================

    if not age_locked:

        elapsed_time = time.time() - age_start_time

        # ----------------------------------------------------
        # Run YOLO periodically
        # ----------------------------------------------------

        if frame_count % YOLO_INTERVAL == 0:

            results = detector(
                frame,
                device="cpu",
                verbose=False
            )

            found_face = False

            for result in results:

                if result.boxes is None:
                    continue

                names = result.names

                for box in result.boxes:

                    cls_id = int(box.cls[0])

                    class_name = names[cls_id]

                    # We only need the face
                    if class_name != "face":
                        continue

                    # ------------------------------------------------
                    # Get face coordinates
                    # ------------------------------------------------

                    x1, y1, x2, y2 = map(
                        int,
                        box.xyxy[0].tolist()
                    )

                    x1 = max(0, x1)
                    y1 = max(0, y1)

                    x2 = min(
                        frame.shape[1],
                        x2
                    )

                    y2 = min(
                        frame.shape[0],
                        y2
                    )

                    # ------------------------------------------------
                    # Crop face
                    # ------------------------------------------------

                    face_crop = frame[
                        y1:y2,
                        x1:x2
                    ]

                    if face_crop.size == 0:
                        continue

                    # ------------------------------------------------
                    # Prepare MiVOLO input
                    # ------------------------------------------------

                    face_input = processor(
                        images=[face_crop]
                    )["pixel_values"]

                    face_input = face_input.to(DEVICE)

                    # MiVOLO requires body_input too.
                    # For now we use the face crop as fallback.
                    body_input = face_input.clone()

                    # ------------------------------------------------
                    # MiVOLO inference
                    # ------------------------------------------------

                    with torch.no_grad():

                        output = model(
                            faces_input=face_input,
                            body_input=body_input
                        )

                    # ------------------------------------------------
                    # Get age
                    # ------------------------------------------------

                    age = output.age_output[0].item()

                    # Safety limit
                    age = max(
                        0,
                        min(122, age)
                    )

                    age_history.append(age)

                    print(
                        f"Age sample "
                        f"{len(age_history):02d}: "
                        f"{age:.1f}"
                    )

                    # ------------------------------------------------
                    # Draw face box
                    # ------------------------------------------------

                    cv2.rectangle(
                        frame,
                        (x1, y1),
                        (x2, y2),
                        (0, 255, 0),
                        2
                    )

                    found_face = True

                    break

                if found_face:
                    break

        # ========================================================
        # AGE ESTIMATION DISPLAY
        # ========================================================

        remaining_time = max(
            0,
            AGE_ESTIMATION_SECONDS - elapsed_time
        )

        cv2.rectangle(
            frame,
            (10, 10),
            (500, 145),
            (0, 0, 0),
            -1
        )

        cv2.putText(
            frame,
            "AGE DETECTION",
            (30, 45),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.9,
            (0, 255, 255),
            2
        )

        cv2.putText(
            frame,
            "Please look at the camera",
            (30, 78),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (255, 255, 255),
            2
        )

        cv2.putText(
            frame,
            f"Time: {int(elapsed_time)}/{AGE_ESTIMATION_SECONDS} sec",
            (30, 108),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            (0, 255, 0),
            2
        )

        cv2.putText(
            frame,
            f"Samples: {len(age_history)}",
            (30, 135),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (255, 255, 255),
            2
        )

        # ========================================================
        # LOCK AGE AFTER 7 SECONDS
        # ========================================================

        if elapsed_time >= AGE_ESTIMATION_SECONDS:

            if len(age_history) > 0:

                # ------------------------------------------------
                # Median gives stable age
                # ------------------------------------------------

                person_age = int(
                    round(
                        float(
                            np.median(age_history)
                        )
                    )
                )

                # ------------------------------------------------
                # Determine age group
                # ------------------------------------------------

                if person_age <= 6:

                    person_age_group = "YOUNG CHILD"

                elif person_age <= 12:

                    person_age_group = "CHILD"

                elif person_age <= 17:

                    person_age_group = "TEEN"

                else:

                    person_age_group = "ADULT"

                # ------------------------------------------------
                # LOCK AGE
                # ------------------------------------------------

                age_locked = True

                print()
                print("======================================")
                print("AGE LOCKED")
                print("======================================")
                print(f"Age       : {person_age}")
                print(f"Age Group : {person_age_group}")
                print("======================================")
                print()

            else:

                # ------------------------------------------------
                # No face detected during startup
                # Restart timer and try again
                # ------------------------------------------------

                age_start_time = time.time()

                print()
                print("No face detected.")
                print("Restarting age detection...")
                print()


    # ============================================================
    # ISL READY PHASE
    # ============================================================

    else:

        # --------------------------------------------------------
        # Age is locked.
        #
        # MiVOLO is NOT called anymore.
        # --------------------------------------------------------

        cv2.rectangle(
            frame,
            (10, 10),
            (430, 95),
            (0, 0, 0),
            -1
        )

        cv2.putText(
            frame,
            "ISL SYSTEM READY",
            (30, 45),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.85,
            (0, 255, 0),
            2
        )

        cv2.putText(
            frame,
            f"Group: {person_age_group}",
            (30, 78),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (0, 255, 255),
            2
        )

        # --------------------------------------------------------
        # FUTURE ISL CODE GOES HERE
        #
        # person_age
        # person_age_group
        #
        # are now available to your ISL system.
        # --------------------------------------------------------

    # ============================================================
    # SHOW CAMERA
    # ============================================================

    cv2.imshow(
        "XIAO ISL SYSTEM",
        frame
    )

    # ============================================================
    # KEYBOARD
    # ============================================================

    key = cv2.waitKey(1) & 0xFF

    if key == ord("q"):
        break


# ============================================================
# CLEANUP
# ============================================================

cap.release()

cv2.destroyAllWindows()

print()
print("======================================")
print("System stopped.")
print("======================================")

if person_age is not None:

    print(f"Final age       : {person_age}")
    print(f"Final age group : {person_age_group}")

print()