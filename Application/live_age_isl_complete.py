"""Samanvay DFR1154 refinement of recovered live_age_isl_complete.py.
ISL architecture, checkpoint loading and trained preprocessing are preserved.
Run --help or --diagnose without importing the AI dependencies.
"""
import json
import sys
import time
import signal
from pathlib import Path
from dfr1154_camera import CameraConfig, MJPEGCamera
from age_lock import AgeLock, ClipContinuity
from dfr1154_cli import parse_args, diagnose, emit_metrics


def load_models(args):
    global cv2, np, torch, mp, config, DEVICE, isl_model, CLASS_NAMES
    global processor, mivolo_model, yolo, hand_landmarker, pose_landmarker
    if not hasattr(signal, "SIGALRM"):
        signal.SIGALRM = 14
    project = args.project_dir
    source_dir = args.isl_source_dir or project / 'ISL_Model_Source'
    pretrained = args.isl_pretrained_dir or project / 'ISL_Pretrained'
    mivolo_models = args.mivolo_models_dir or project / 'MiVOLO' / 'models'
    required = [source_dir, pretrained / 'best_model_new.pth', pretrained / 'config.json',
                pretrained / 'metadata.json', project / 'hand_landmarker.task', project / 'pose_landmarker.task']
    if not args.skip_age and args.age is None:
        required += [mivolo_models / 'mivolo_v2', mivolo_models / 'yolov8x_person_face.pt']
    missing = [str(p) for p in required if not p.exists()]
    if missing:
        raise FileNotFoundError('Required project assets missing:\n' + '\n'.join(missing))
    import cv2
    import numpy as np
    import torch
    import mediapipe as mp
    from mediapipe.tasks import python as mp_python
    from mediapipe.tasks.python import vision
    # The recovered custom image processor imports mivolo.data.misc.
    sys.path.insert(0, str(mivolo_models.parent))
    sys.path.insert(0, str(mivolo_models))
    sys.path.insert(0, str(source_dir))
    from configs.config import Config
    from models.two_stream_transformer import TwoStreamTransformer
    DEVICE = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    metadata = json.loads((pretrained / 'metadata.json').read_text(encoding='utf-8'))
    CLASS_NAMES = metadata.get('class_names')
    if not CLASS_NAMES:
        raise ValueError('metadata.json must contain the checkpoint class_names; no invented label fallback')
    data = json.loads((pretrained / 'config.json').read_text(encoding='utf-8'))
    config = Config()
    config.NUM_CLASSES = int(data.get('num_classes', data.get('NUM_CLASSES', len(CLASS_NAMES))))
    config.NUM_FRAMES = int(data.get('num_frames', data.get('NUM_FRAMES', getattr(config, 'NUM_FRAMES', 30))))
    size = data.get('image_size', data.get('FRAME_SIZE', getattr(config, 'FRAME_SIZE', (128, 128))))
    config.FRAME_SIZE = (size, size) if isinstance(size, int) else tuple(size)
    if len(CLASS_NAMES) != config.NUM_CLASSES or config.NUM_FRAMES < 1:
        raise ValueError('Metadata/config class count or frame count mismatch')
    isl_model = TwoStreamTransformer(config).to(DEVICE)
    checkpoint = torch.load(pretrained / 'best_model_new.pth', map_location=DEVICE, weights_only=False)
    if isinstance(checkpoint, dict) and 'config' in checkpoint:
        ckpt_cfg = checkpoint['config']
        count = ckpt_cfg.get('NUM_CLASSES', ckpt_cfg.get('num_classes')) if isinstance(ckpt_cfg, dict) else getattr(ckpt_cfg, 'NUM_CLASSES', None)
        if count is not None and int(count) != config.NUM_CLASSES:
            raise ValueError('Checkpoint/config class count mismatch')
    isl_model.load_state_dict(checkpoint['model_state_dict'], strict=True)
    isl_model.eval()
    if not args.skip_age and args.age is None:
        from transformers import AutoImageProcessor
        from ultralytics import YOLO
        from mivolo_v2.configuration_mivolo import MiVOLOConfig
        from mivolo_v2.modeling_mivolo import MiVOLOForImageClassification
        path = str(mivolo_models / 'mivolo_v2')
        processor = AutoImageProcessor.from_pretrained(path, local_files_only=True, trust_remote_code=True)
        age_config = MiVOLOConfig.from_pretrained(path, local_files_only=True)
        mivolo_model = MiVOLOForImageClassification.from_pretrained(path, config=age_config, local_files_only=True).to(DEVICE)
        mivolo_model.eval()
        yolo = YOLO(str(mivolo_models / 'yolov8x_person_face.pt'))
        names = yolo.names.values() if isinstance(yolo.names, dict) else yolo.names
        if 'face' not in [str(v).lower() for v in names]:
            raise ValueError('Age detector must expose a face class; ordinary YOLO person-only weights cannot be used')
    load_tracking(args)


def load_tracking(args):
    global cv2, np, mp, hand_landmarker, pose_landmarker
    global TRACKING_MODE, TRACKING_TIMESTAMP, TRACKING_COUNTS
    import cv2
    import numpy as np
    import mediapipe as mp
    from mediapipe.tasks import python as mp_python
    from mediapipe.tasks.python import vision
    project = args.project_dir
    TRACKING_MODE = args.tracking_mode
    TRACKING_TIMESTAMP = -1
    TRACKING_COUNTS = dict(frames=0, hands=0, pose=0, errors=0)
    mode = vision.RunningMode.VIDEO if TRACKING_MODE == 'video' else vision.RunningMode.IMAGE
    hand_landmarker = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=str(project / 'hand_landmarker.task')),
        running_mode=mode, num_hands=2,
        min_hand_detection_confidence=args.tracking_confidence,
        min_hand_presence_confidence=args.tracking_confidence,
        min_tracking_confidence=args.tracking_confidence))
    try:
        pose_landmarker = vision.PoseLandmarker.create_from_options(vision.PoseLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=str(project / 'pose_landmarker.task')),
            running_mode=mode, num_poses=1, min_pose_detection_confidence=args.tracking_confidence,
            min_pose_presence_confidence=args.tracking_confidence,
            min_tracking_confidence=args.tracking_confidence))
    except Exception:
        hand_landmarker.close()
        raise

def extract_landmarks(frame, timestamp_ms=None):
    global TRACKING_TIMESTAMP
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

        if TRACKING_MODE == 'video':
            timestamp = max(TRACKING_TIMESTAMP + 1, int(timestamp_ms if timestamp_ms is not None else time.monotonic() * 1000))
            TRACKING_TIMESTAMP = timestamp
            hand_result = hand_landmarker.detect_for_video(mp_image, timestamp)
            pose_result = pose_landmarker.detect_for_video(mp_image, timestamp)
        else:
            hand_result = hand_landmarker.detect(mp_image)
            pose_result = pose_landmarker.detect(mp_image)
        TRACKING_COUNTS['frames'] += 1
        TRACKING_COUNTS['hands'] += len(hand_result.hand_landmarks)
        TRACKING_COUNTS['pose'] += bool(pose_result.pose_landmarks)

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
        TRACKING_COUNTS['errors'] += 1
        print("Landmark extraction warning:", repr(e))
        return np.zeros(154, dtype=np.float32)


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


def predict_tracked_age(frame, state, now):
    """Estimate only the selected face, paired with its containing person crop."""
    faces, persons = [], []
    h, w = frame.shape[:2]
    for result in yolo(frame, verbose=False):
        if result.boxes is None:
            continue
        for box in result.boxes:
            if float(box.conf[0].item()) < 0.5:
                continue
            label = str(yolo.names[int(box.cls[0].item())]).lower()
            if label not in ('face', 'person'):
                continue
            x1, y1, x2, y2 = map(int, box.xyxy[0].detach().cpu().tolist())
            bbox = (max(0, x1), max(0, y1), min(w, x2), min(h, y2))
            if bbox[2] - bbox[0] < 24 or bbox[3] - bbox[1] < 24:
                continue
            (faces if label == 'face' else persons).append(bbox)
    chosen = state.select(faces, now, frame.shape)
    if chosen is None:
        return None
    x1, y1, x2, y2 = chosen
    face = frame[y1:y2, x1:x2]
    containing = [p for p in persons if p[0] <= x1 and p[1] <= y1 and p[2] >= x2 and p[3] >= y2]
    person = min(containing, key=lambda p: (p[2] - p[0]) * (p[3] - p[1])) if containing else None
    body = frame[person[1]:person[3], person[0]:person[2]] if person else None
    # The recovered custom processor's prepare_classification_images performs
    # BGR->RGB itself. Supply BGR and never duplicate a face as the body input.
    face_inputs = processor_to_inputs(processor(images=[face]))
    body_inputs = processor_to_inputs(processor(images=[body]))
    with torch.no_grad():
        output = mivolo_model(faces_input=face_inputs['pixel_values'], body_input=body_inputs['pixel_values'])
    return extract_age_from_output(output)


def run(args):
    load_models(args)
    sequence = 0
    age = args.age
    age_state = AgeLock(seconds=args.age_seconds)
    frames, landmarks, frame_times = [], [], []
    continuity = ClipContinuity(args.max_clip_gap)
    now = time.monotonic()
    started = last_report = now
    age_deadline = now + args.age_timeout
    waiting_deadline = now + args.startup_timeout
    phase = 'age' if age is None and not args.skip_age else 'isl'
    clip_deadline = None
    last_epoch = None
    processed = 0
    process_ms = 0.0
    frame_age_at_start_ms = 0.0
    clip_resets = 0
    try:
        with MJPEGCamera(args.camera) as camera:
            while True:
                packet = camera.read(sequence, timeout=.25)
                now = time.monotonic()
                if packet is None:
                    if phase == 'age' and now >= age_deadline:
                        print('No stable age lock before deadline; continuing with age Unknown.')
                        phase = 'isl'
                    if now >= waiting_deadline:
                        raise TimeoutError('No fresh camera frame before deadline: ' + str(camera.stats()))
                else:
                    sequence = packet.sequence
                    waiting_deadline = now + args.startup_timeout
                    frame_age_at_start_ms = (now - packet.received_at) * 1000
                    if last_epoch is not None and packet.epoch != last_epoch:
                        if age_state.value is None:
                            age_state.reset()
                    last_epoch = packet.epoch
                    began = time.monotonic()
                    frame = packet.frame
                    if phase == 'age':
                        if now >= age_deadline:
                            print('No stable age lock before deadline; continuing with age Unknown.')
                            phase = 'isl'
                        else:
                            candidate = predict_tracked_age(frame, age_state, packet.received_at)
                            age = age_state.add(candidate, packet.received_at)
                            if age is not None:
                                print(f'Age locked: {age:.1f}; {len(age_state.samples)} samples. MiVOLO stops for ISL.')
                                phase = 'isl'
                            process_ms = (time.monotonic() - began) * 1000
                            processed += 1
                            # Do not reuse a slow age-inference frame in a sign clip.
                            if phase == 'isl':
                                continue
                    if phase == 'isl':
                        if clip_deadline is None:
                            clip_deadline = now + args.clip_timeout
                        if not continuity.accept(packet):
                            frames.clear()
                            landmarks.clear()
                            frame_times.clear()
                            clip_resets += 1
                        landmarks.append(extract_landmarks(frame, int(packet.received_at * 1000)))
                        frames.append(frame)
                        frame_times.append(packet.received_at)
                        process_ms = (time.monotonic() - began) * 1000
                        processed += 1
                    if not args.no_display:
                        display = frame.copy()
                        text = (f'Age measuring: {len(age_state.samples)} valid samples' if phase == 'age'
                                else f'ISL: {len(frames)}/{config.NUM_FRAMES}; Age: {age if age is not None else "Unknown"}')
                        cv2.putText(display, text, (12, 30), cv2.FONT_HERSHEY_SIMPLEX, .6, (0, 255, 0), 2)
                        cv2.imshow('Samanvay DFR1154', display)
                if now - last_report >= 1:
                    emit_metrics(args.metrics, dict(phase=phase, elapsed_seconds=now - started,
                        processing_fps=processed / max(.001, now - started), process_ms=process_ms,
                        frame_age_at_start_ms=frame_age_at_start_ms, clip_frames=len(frames),
                        clip_resets=clip_resets, age_samples=len(age_state.samples), tracking=dict(TRACKING_COUNTS),
                        **camera.stats()))
                    last_report = now
                if not args.no_display:
                    key = cv2.waitKey(1) & 0xff
                    if key in (ord('q'), 27):
                        return 0
                    if key == ord('r'):
                        age_state.reset()
                        age = args.age
                        frames.clear()
                        landmarks.clear()
                        frame_times.clear()
                        continuity = ClipContinuity(args.max_clip_gap)
                        clip_deadline = None
                        phase = 'age' if age is None and not args.skip_age else 'isl'
                        age_deadline = time.monotonic() + args.age_timeout
                        print('Session reset requested.')
                if len(frames) >= config.NUM_FRAMES:
                    capture_stats = camera.stats()
                    break
                if clip_deadline is not None and time.monotonic() >= clip_deadline:
                    raise TimeoutError('Could not collect a continuous ISL clip; inspect FPS and max-clip-gap')
            # Release the HTTP stream before inference and final display.
        began = time.monotonic()
        index, sign, confidence, probabilities = predict_isl(frames, landmarks)
        result = dict(phase='result', age=age, age_group=get_age_group(age), sign=str(sign).strip(),
                      class_index=index, confidence=confidence, probabilities=probabilities.tolist(),
                      clip_seconds=frame_times[-1] - frame_times[0],
                      frame_timestamps=frame_times, tracking=dict(TRACKING_COUNTS),
                      inference_ms=(time.monotonic() - began) * 1000, **capture_stats)
        emit_metrics(args.metrics, result)
        if not args.no_display:
            display = frames[-1].copy()
            cv2.putText(display, f'{str(sign).strip()} ({confidence * 100:.1f}%)', (12, 65),
                        cv2.FONT_HERSHEY_SIMPLEX, .8, (0, 255, 0), 2)
            cv2.imshow('Samanvay DFR1154', display)
            print('Press Q or Escape to close.')
            while cv2.waitKey(100) & 0xff not in (ord('q'), 27):
                pass
        return 0
    finally:
        hand_landmarker.close()
        pose_landmarker.close()
        if not args.no_display:
            cv2.destroyAllWindows()


def main(argv=None):
    args = parse_args(argv)
    try:
        if args.diagnose_tracking:
            load_tracking(args)
            try:
                return diagnose(args, lambda p: extract_landmarks(p.frame, int(p.received_at * 1000)),
                                lambda: dict(TRACKING_COUNTS))
            finally:
                hand_landmarker.close()
                pose_landmarker.close()
        return diagnose(args) if args.diagnose else run(args)
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f'Samanvay: {type(exc).__name__}: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())


