
import cv2
import time
import mediapipe as mp
import numpy as np
from pathlib import Path

from dfr1154_camera import CameraConfig, MJPEGCamera

PROJECT = Path(r"C:\Users\asus\Downloads\ISL_Project")
STREAM_URL = "http://192.168.18.133/stream"

from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

hand_options = vision.HandLandmarkerOptions(
    base_options=mp_python.BaseOptions(
        model_asset_path=str(PROJECT / "hand_landmarker.task")
    ),
    running_mode=vision.RunningMode.VIDEO,
    num_hands=2,
    min_hand_detection_confidence=0.5,
    min_hand_presence_confidence=0.5,
    min_tracking_confidence=0.5,
)

pose_options = vision.PoseLandmarkerOptions(
    base_options=mp_python.BaseOptions(
        model_asset_path=str(PROJECT / "pose_landmarker.task")
    ),
    running_mode=vision.RunningMode.VIDEO,
    num_poses=1,
    min_pose_detection_confidence=0.5,
    min_pose_presence_confidence=0.5,
    min_tracking_confidence=0.5,
)

HAND_CONNECTIONS = [
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (17, 18), (18, 19), (19, 20),
    (0, 17)
]

POSE_CONNECTIONS = [
    (11, 12), (11, 13), (13, 15),
    (12, 14), (14, 16)
]

def draw_points(frame, landmarks, connections, color):
    h, w = frame.shape[:2]
    points = [
        (int(lm.x * w), int(lm.y * h))
        for lm in landmarks
    ]

    for a, b in connections:
        cv2.line(frame, points[a], points[b], color, 2)

    for point in points:
        cv2.circle(frame, point, 3, (255, 255, 255), -1)

def main():
    config = CameraConfig(STREAM_URL, 3.0, 3.0, 5.0, 1.0)

    with (
        vision.HandLandmarker.create_from_options(hand_options) as hands,
        vision.PoseLandmarker.create_from_options(pose_options) as pose,
        MJPEGCamera(config) as camera
    ):
        sequence = 0
        last_timestamp = -1
        last_time = time.monotonic()
        fps = 0.0

        while True:
            packet = camera.read(sequence, timeout=0.25)

            if packet is None:
                if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                    break
                continue

            sequence = packet.sequence
            frame = packet.frame.copy()

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            mp_image = mp.Image(
                image_format=mp.ImageFormat.SRGB,
                data=np.ascontiguousarray(rgb)
            )

            timestamp = max(
                last_timestamp + 1,
                int(packet.received_at * 1000)
            )
            last_timestamp = timestamp

            hand_result = hands.detect_for_video(mp_image, timestamp)
            pose_result = pose.detect_for_video(mp_image, timestamp)

            for i, landmarks in enumerate(hand_result.hand_landmarks):
                draw_points(
                    frame, landmarks, HAND_CONNECTIONS,
                    (0, 255, 0)
                )

                if i < len(hand_result.handedness):
                    label = hand_result.handedness[i][0].category_name
                    wrist = landmarks[0]
                    cv2.putText(
                        frame, label,
                        (int(wrist.x * frame.shape[1]),
                         int(wrist.y * frame.shape[0]) - 12),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.6, (0, 255, 0), 2
                    )

            if pose_result.pose_landmarks:
                draw_points(
                    frame,
                    pose_result.pose_landmarks[0],
                    POSE_CONNECTIONS,
                    (255, 150, 0)
                )

            now = time.monotonic()
            dt = now - last_time
            if dt > 0:
                instant_fps = 1.0 / dt
                fps = 0.8 * fps + 0.2 * instant_fps
            last_time = now

            cv2.putText(
                frame,
                f"VIDEO | FPS {fps:.1f} | Hands {len(hand_result.hand_landmarks)} | Pose {bool(pose_result.pose_landmarks)}",
                (10, 25),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5, (0, 255, 255), 2
            )

            cv2.imshow("Samanvay Tracking Debug", frame)

            if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                break

    cv2.destroyAllWindows()

if __name__ == "__main__":
    main()
