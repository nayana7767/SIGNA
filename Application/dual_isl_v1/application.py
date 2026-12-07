"""Continuous dual-model application, with existing isolated MiVOLO age lock."""
import argparse
from collections import deque
from dataclasses import asdict
import json
import math
import os
from pathlib import Path
import time
from zipfile import BadZipFile

os.environ.setdefault('TF_CPP_MIN_LOG_LEVEL', '2')
os.environ.setdefault('CUDA_VISIBLE_DEVICES', '-1')
os.environ.setdefault('TF_NUM_INTRAOP_THREADS', '2')
os.environ.setdefault('TF_NUM_INTEROP_THREADS', '1')

import numpy as np
from dfr1154_camera import CameraConfig, MJPEGCamera
from . import reference_runtime as reference
from .core import Composer, HandSelector, TemporalWindow
from .models import DualModels
from .pilot import MAX_CAPTURE_SECONDS, PilotCapture, PilotModel
from .sentences import SentenceComposer
from .signa import SignaSender, update_url
from .word_runtime import WordModel, WordWindow, hand_features
from .worker import InferenceWorker, Request
from .age_runtime import AgeController

PROJECT = Path('C:/Users/asus/Downloads/ISL_Project')
CAMERA_URL = 'http://192.168.18.133:81/stream'


class DualLandmarkEngine(reference.LandmarkEngine):
    """Keep reference VIDEO/image and pose handling; permit two visible hands."""
    def __init__(self, cfg):
        super().__init__(cfg)
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision
        self.hand.close()
        self.hand = None
        try:
            self.hand = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
                base_options=mp_python.BaseOptions(model_asset_path=str(Path(cfg.project_dir)/'hand_landmarker.task')),
                running_mode=vision.RunningMode.IMAGE if cfg.hand_mode == 'image' else vision.RunningMode.VIDEO,
                num_hands=2, min_hand_detection_confidence=cfg.hand_landmark_confidence,
                min_hand_presence_confidence=cfg.hand_landmark_confidence,
                min_tracking_confidence=cfg.hand_landmark_confidence))
        except Exception:
            self.close()
            raise


class Session:
    def __init__(self, args):
        self.args = args
        cfg = reference.Config(project_dir=str(args.project_dir), stream_url=args.stream_url,
                               hand_mode=args.hand_mode, hand_landmark_confidence=args.hand_confidence,
                               pose_landmark_confidence=args.pose_confidence, pose_every=args.pose_every,
                               age_seconds=args.age_seconds, age_startup_timeout=args.age_startup_timeout,
                               age_enabled=not args.no_age, tts_enabled=False, mic_enabled=False,
                               oled_backend='off')
        self.composer = Composer(args.confidence, args.stable_count, args.stable_seconds,
                                 args.release_seconds, args.max_result_age)
        self.sentence = SentenceComposer(args.word_confidence, args.stable_count, args.stable_seconds,
                                         args.release_seconds, args.max_result_age)
        self.signa = SignaSender(args.signa_url) if args.signa_url else None
        self.selector = HandSelector(args.hand)
        self.window = TemporalWindow(args.max_frame_gap)
        self.word_window = WordWindow() if args.word_model else None
        self.word_invalid_at = -math.inf
        self.pilot = None
        self.pilot_error = None
        if not args.no_pilot and not args.word_model:
            try:
                self.pilot = PilotCapture(PilotModel())
            except (OSError, ValueError, KeyError, TypeError, BadZipFile) as exc:
                self.pilot_error = f'Phase 2 model unavailable ({exc}). Enter labels manually.'
        word_factory = None
        if self.word_window is not None:
            word_factory = lambda: WordModel(args.word_model, args.word_labels)
        self.worker = InferenceWorker(lambda: DualModels(args.project_dir, args.static_model,
            args.lstm_model, args.static_labels, args.encoder), args.max_result_age, word_factory)
        self.camera = MJPEGCamera(CameraConfig(args.stream_url, stale_after=args.camera_stale))
        self.age = AgeController(cfg)
        self.tracker = None
        self.cfg = cfg
        self.sequence = 0
        self.epoch = None
        self.selected = None
        self.hands = self.poses = 0
        self.frame_count = self.hand_frames = self.pose_frames = 0
        self.static = self.temporal = None
        self.prediction_at = None
        self.result_sequence = 0
        self.inference_ms = self.tracking_ms = 0.0
        self.preview = np.zeros((480, 640, 3), np.uint8)
        self.last_received = None
        self.last_shape = None
        self.times = deque(maxlen=60)
        self.start_time = self.report_at = time.monotonic()
        self.last_camera_state = None
        self.closed = False
        self.metrics_path = args.metrics
        self.track_error = None

    def start(self):
        # Only the cached working model is used unless downloading was requested.
        if not self.args.allow_model_download:
            os.environ['HF_HUB_OFFLINE'] = '1'
        try:
            self.camera.start()
            self.age.start()
            self.tracker = DualLandmarkEngine(self.cfg)
            # MediaPipe imports TensorFlow's documentation modules in this
            # environment. Finish that import on the UI thread before a model
            # worker imports TensorFlow, avoiding Python's cross-thread module lock.
            self.worker.start()
        except Exception:
            self.close()
            raise
        return self

    def reset_recognition(self, message, reset_selector=False):
        self.window.reset()
        self.worker.invalidate(self.window.generation)
        self.static = self.temporal = None
        self.prediction_at = None
        self.composer.invalidate(message)
        self.reset_word_sequence(message)
        if reset_selector:
            self.selector.reset()
            self.selected = None

    def reset_word_sequence(self, message):
        if self.word_window is not None:
            self.word_window.frames.clear()
            self.word_invalid_at = time.monotonic()
            self.sentence.absent_since = None
            self.sentence.invalidate(message)

    def set_hand(self, side):
        self.selector.reset(side)
        self.reset_recognition('Selected hand changed; collecting a new sequence')

    def edit(self, action, value=None):
        self.composer.edit(action, value)
        self.sentence.paused = self.composer.paused
        if self.pilot is not None:
            self.pilot.reset('Paused. Resume to record again.' if self.composer.paused else 'Ready to record a sign.')
        self.reset_recognition(self.composer.status)

    def finish_sentence(self):
        sentence = self.sentence.finish()
        if self.pilot is not None:
            self.pilot.reset('Sentence finished. Record a sign for the next draft.')
        # Discard pre-finish camera work so it cannot enter the next draft.
        self.reset_word_sequence('Sentence finished; collecting a fresh sequence')
        return sentence

    def skip_age(self):
        self.cancel_pilot('Age skipped. Record a new sign when ready.')
        self.age.lock_unknown('SKIPPED BY USER')
        self.reset_recognition('Age skipped; show selected hand')

    def reset_age(self):
        self.cancel_pilot('Age measurement restarted.')
        self.age.stop()
        self.age = AgeController(self.cfg)
        self.age.start()
        self.reset_recognition('Age measurement restarted', reset_selector=True)
        self.start_time = time.monotonic()

    def can_record_pilot(self):
        return (self.age.locked and not self.composer.paused and self.last_received is not None
                and time.monotonic() - self.last_received <= min(self.args.max_frame_gap, self.args.max_result_age))

    def toggle_pilot(self):
        if self.pilot is None:
            return
        if not self.can_record_pilot():
            self.pilot.reset('Wait for age lock and a live camera. Resume if paused.')
        elif self.pilot.started is None:
            self.pilot.start(time.monotonic())
        elif time.monotonic() - self.pilot.started > MAX_CAPTURE_SECONDS:
            self.pilot.reset('Recording timed out. Record one sign within 12 seconds.')
        else:
            self.pilot.stop()

    def cancel_pilot(self, message):
        if self.pilot is not None and self.pilot.started is not None:
            self.pilot.reset(message)

    def tick(self):
        import cv2
        now = time.monotonic()
        self.age.poll()
        if not self.age.ready and not self.age.locked and now - self.start_time > self.args.age_startup_timeout:
            self.age.lock_unknown('UNAVAILABLE: loading timed out')
        if self.pilot is not None and self.pilot.started is not None and now - self.pilot.started > MAX_CAPTURE_SECONDS:
            self.cancel_pilot('Recording timed out. Record one sign within 12 seconds.')
        packet = self.camera.read(self.sequence, timeout=0)
        if packet is not None:
            self.sequence = packet.sequence
            self.frame_count += 1
            if (self.epoch is not None and self.epoch != packet.epoch or
                self.last_received is not None and packet.received_at - self.last_received > self.args.max_frame_gap or
                self.last_shape is not None and self.last_shape != packet.frame.shape):
                self.cancel_pilot('Camera continuity changed. Record the sign again.')
                self.reset_recognition('Camera continuity changed; temporal buffer reset', reset_selector=True)
            self.epoch = packet.epoch
            self.last_received = packet.received_at
            self.last_shape = packet.frame.shape
            frame = packet.frame
            if self.args.mirror:
                frame = cv2.flip(frame, 1)
            # Preserve unmirrored face/body inference even when recognition preview is mirrored.
            self.age.submit(packet.frame, packet.received_at, self.frame_count)
            began = time.perf_counter()
            hands, pose = self.tracker.detect(frame, packet.received_at, self.frame_count % self.args.pose_every == 0)
            self.tracking_ms = (time.perf_counter() - began) * 1000
            self.hands = len(hands.hand_landmarks) if hands is not None else 0
            self.poses = len(pose.pose_landmarks) if pose is not None else 0
            self.hand_frames += bool(self.hands)
            self.pose_frames += bool(self.poses)
            selected = self.selector.select(hands)
            fresh = time.monotonic() - packet.received_at <= self.args.max_result_age
            if self.pilot is not None and self.pilot.started is not None:
                if fresh and hands is not None:
                    self.pilot.add(packet.received_at, hand_features(hands), pose, frame.shape[0] / frame.shape[1])
                else:
                    self.cancel_pilot('Tracking interrupted. Record the sign again.')
            if selected is None:
                if self.selected is not None or self.window.frames:
                    self.reset_recognition('No valid selected hand; temporal buffer reset')
                self.composer.presence(False, time.monotonic())
                if self.word_window is not None:
                    # An ambiguous hand, tracking error, or stale frame is not an observed release.
                    if fresh and hands is not None and self.hands == 0:
                        self.sentence.presence(False, packet.received_at)
                    else:
                        self.sentence.absent_since = None
            else:
                self.composer.presence(True, time.monotonic())
                self.sentence.presence(True, packet.received_at)
                if self.age.locked and not self.composer.paused and fresh:
                    try:
                        generation = self.window.generation
                        static, temporal = self.window.add(selected, packet.epoch, packet.received_at, frame.shape)
                        if self.window.generation != generation:
                            self.worker.invalidate(self.window.generation)
                            self.static = self.temporal = None
                            self.composer.invalidate('New hand sequence; collecting 30 valid frames')
                            self.reset_word_sequence('Collecting a new sign window')
                        word_window = self.word_window.add(hands) if self.word_window is not None else None
                        if self.word_window is not None and word_window is None:
                            self.word_invalid_at = max(self.word_invalid_at, packet.received_at)
                            if self.sentence.candidate is not None:
                                self.sentence.invalidate('Collecting a new sign window')
                        self.worker.offer(Request(self.window.generation, packet.sequence, packet.received_at,
                                                  static, temporal, word_window))
                    except ValueError as exc:
                        self.reset_recognition(str(exc))
                        selected = None
                elif not fresh:
                    self.reset_recognition('Tracking result too old; temporal buffer reset')
            self.selected = selected
            self.preview = frame.copy()
            reference.draw_landmarks(self.preview, hands, pose)
            if selected is not None:
                wrist = selected.landmarks[0]
                x = max(0, min(frame.shape[1]-1, int(wrist.x*frame.shape[1])))
                y = max(0, min(frame.shape[0]-1, int(wrist.y*frame.shape[0])))
                cv2.circle(self.preview, (x, y), 12, (255, 150, 30), 3)
            self.times.append(time.monotonic())
        elif self.last_received is None or now - self.last_received > self.args.max_frame_gap:
            self.cancel_pilot('Camera waiting or stale. Record the sign again when live.')
            # Absence of packets is not a physical hand release; do not rearm repeats.
            if self.window.frames or self.static or self.temporal:
                self.reset_recognition('Camera waiting/stale; temporal buffer reset', reset_selector=True)
            self.sentence.absent_since = None
            self.hands = self.poses = 0
        # A result is consumed once. Generations invalidate work already in flight.
        result = self.worker.poll()
        if result and self.selected is not None and self.age.locked and not self.composer.paused:
            self.static, self.temporal = result.static, result.temporal
            self.prediction_at = result.captured_at
            self.result_sequence = result.sequence
            self.inference_ms = result.inference_ms
            if result.temporal is not None:
                self.composer.update(result.temporal.letter, result.temporal.confidence, time.monotonic())
            if result.word is not None and result.captured_at > self.word_invalid_at:
                self.sentence.update(result.word.gloss, result.word.confidence, result.captured_at)
        if self.prediction_at is not None and time.monotonic() - self.prediction_at > self.args.max_result_age:
            self.static = self.temporal = None
            self.composer.invalidate('Prediction expired; waiting for fresh inference')
        self.composer.expire(time.monotonic())
        self.sentence.expire(time.monotonic())
        if self.worker.error:
            self.composer.invalidate('Model error; see model status')
        if time.monotonic() - self.report_at >= 1:
            self.log_metrics()
            self.report_at = time.monotonic()

    def snapshot(self):
        duration = self.times[-1] - self.times[0] if len(self.times) > 1 else 0
        age = self.age.age
        return dict(elapsed_seconds=time.monotonic()-self.start_time, frames=self.frame_count,
                    age_locked=self.age.locked, age=age, age_status=self.age.status.get(),
                    age_samples=len(self.age.samples), age_ready=self.age.ready, age_timings=self.age.timings,
                    static=asdict(self.static) if self.static else None,
                    lstm=asdict(self.temporal) if self.temporal else None,
                    candidate=self.composer.candidate, committed_text=self.composer.text,
                    word_model_status=self.worker.word_status, sign_candidate=self.sentence.candidate,
                    sign_confidence=self.sentence.confidence, sign_status=self.sentence.status,
                    sign_labels=list(self.sentence.glosses), english_preview=self.sentence.preview,
                    finished_sentence=self.sentence.finished,
                    pilot_candidate=self.pilot.candidate if self.pilot is not None else None,
                    pilot_status=self.pilot.status if self.pilot is not None else self.pilot_error,
                    stabilization=self.composer.status, paused=self.composer.paused,
                    selected_hand=self.selected.side if self.selected else None,
                    hands=self.hands, poses=self.poses, hand_frames=self.hand_frames, pose_frames=self.pose_frames,
                    temporal_frames=len(self.window.frames), generation=self.window.generation,
                    tracking_fps=(len(self.times)-1)/duration if duration else 0,
                    tracking_ms=self.tracking_ms, inference_ms=self.inference_ms,
                    inference_calls=self.worker.calls, inference_replaced=self.worker.dropped,
                    model_status=self.worker.status, model_error=self.worker.error,
                    hand_status=self.tracker.hand_status if self.tracker else 'STARTING',
                    pose_status=self.tracker.pose_status if self.tracker else 'STARTING',
                    result_sequence=self.result_sequence, camera=self.camera.stats())

    def log_metrics(self):
        row = self.snapshot()
        print(json.dumps(row, allow_nan=False), flush=True)
        if self.metrics_path:
            self.metrics_path.parent.mkdir(parents=True, exist_ok=True)
            with self.metrics_path.open('a', encoding='utf-8') as handle:
                handle.write(json.dumps(row, allow_nan=False)+'\n')

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.age.stop()
        self.worker.stop() if self.worker.thread.ident is not None else None
        try:
            self.camera.stop()
        finally:
            if self.tracker is not None:
                self.tracker.close()


class Window:
    def __init__(self, session):
        import tkinter as tk
        from tkinter import ttk
        self.tk = tk
        self.session = session
        self.root = tk.Tk()
        self.root.title('Samanvay | ISL Sentence Composer')
        self.root.geometry('1160x850')
        self.root.minsize(1000, 760)
        self.root.configure(bg='#111827')
        style = ttk.Style()
        style.theme_use('clam')
        style.configure('TFrame', background='#111827')
        style.configure('TLabel', background='#111827', foreground='#e5e7eb', font=('Segoe UI', 11))
        style.configure('TButton', font=('Segoe UI', 10), padding=7)
        ttk.Label(self.root, text='SAMANVAY  /  ISL SENTENCE COMPOSER', font=('Segoe UI', 19, 'bold')).pack(anchor='w', padx=20, pady=(16, 3))
        ttk.Label(self.root, text='English from supported sign-label sequences · Phase 2 recognizes isolated signs').pack(anchor='w', padx=20, pady=(0, 14))
        top = ttk.Frame(self.root)
        top.pack(fill='both', expand=True, padx=20)
        self.video = tk.Canvas(top, bg='#030712', width=640, height=400, highlightthickness=0)
        self.video_image = self.video.create_image(0,0,anchor='center')
        self.video.pack(side='left', fill='both', expand=True, padx=(0, 16))
        panel = ttk.Frame(top, width=370)
        panel.pack(side='right', fill='y')
        self.labels = {}
        for key, title in [('age','AGE LOCK'), ('static','STATIC / INDEPENDENT REFERENCE'),
                           ('lstm','LSTM / PRIMARY'), ('candidate','CURRENT CANDIDATE'),
                           ('stability','STABILIZATION'), ('status','CAMERA & MODELS')]:
            ttk.Label(panel, text=title, foreground='#93c5fd', font=('Segoe UI', 10, 'bold')).pack(anchor='w', pady=(8, 2))
            value = tk.StringVar(value='Starting…')
            self.labels[key] = value
            ttk.Label(panel, textvariable=value, wraplength=340,
                      font=('Segoe UI', 21 if key=='candidate' else 11, 'bold' if key=='candidate' else 'normal')).pack(anchor='w')
        options = ttk.Frame(self.root)
        options.pack(fill='x', padx=20, pady=10)
        ttk.Label(options, text='Selected hand:').pack(side='left')
        self.side = tk.StringVar(value=session.args.hand)
        chooser = ttk.Combobox(options, textvariable=self.side, values=['auto','left','right'], width=8, state='readonly')
        chooser.pack(side='left', padx=(8, 22))
        chooser.bind('<<ComboboxSelected>>', lambda e: session.set_hand(self.side.get()))
        ttk.Label(options, text='LSTM confidence:').pack(side='left')
        self.threshold = tk.DoubleVar(value=session.args.confidence)
        threshold = ttk.Spinbox(options, from_=.01, to=1.0, increment=.05, width=6, textvariable=self.threshold)
        threshold.pack(side='left', padx=8)
        ttk.Button(options, text='Apply', command=self.apply_threshold).pack(side='left')
        ttk.Button(options, text='Restart age', command=session.reset_age).pack(side='right', padx=5)
        ttk.Button(options, text='Skip age → Unknown', command=session.skip_age).pack(side='right', padx=5)
        tabs = ttk.Notebook(self.root)
        tabs.pack(fill='x', padx=20, pady=(0, 12))
        sentence, alphabet = ttk.Frame(tabs), ttk.Frame(tabs)
        tabs.add(sentence, text='English sentence')
        tabs.add(alphabet, text='Fingerspelling')
        self.build_sentence(sentence)
        self.build_fingerspelling(alphabet)
        self.root.bind('<Control-Return>', lambda e: self.session.composer.confirm(time.monotonic())
                       if tabs.select() == str(alphabet) else None)
        self.root.bind('<Control-p>', lambda e: self.edit('pause'))
        self.root.bind('<Escape>', lambda e: self.close())
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        self.closed = False
        self.started_at = time.monotonic()
        self.photo = None

    def build_fingerspelling(self, parent):
        from tkinter import ttk
        ttk.Label(parent, text='COMMITTED TEXT  ·  Click here to correct any letter; typing pauses automatic commits', foreground='#93c5fd').pack(anchor='w', padx=8)
        self.text = self.tk.Text(parent, height=2, font=('Segoe UI', 19), bg='#1f2937', fg='white', insertbackground='white', wrap='word', undo=True)
        self.text.pack(fill='x', padx=8, pady=(6, 8))
        self.syncing = False
        self.text.bind('<<Modified>>', self.on_text_edit)
        controls = ttk.Frame(parent)
        controls.pack(fill='x', padx=8, pady=(0, 10))
        for title, action in [('Confirm candidate ↵', lambda: self.session.composer.confirm(time.monotonic())),
                              ('Space', lambda: self.edit('space')), ('Backspace', lambda: self.edit('backspace')),
                              ('Clear', lambda: self.edit('clear')), ('Pause / Resume', lambda: self.edit('pause'))]:
            ttk.Button(controls, text=title, command=action).pack(side='left', padx=(0, 8))
        ttk.Label(parent, text='Hold to commit once. To repeat, release the hand or confirm again.  Ctrl+Return confirms · Ctrl+P pauses · Esc quits',
                  font=('Segoe UI', 10)).pack(anchor='w', padx=8, pady=(0, 10))

    def build_sentence(self, parent):
        from tkinter import ttk
        self.word_status = self.tk.StringVar()
        self.sentence_draft = self.tk.StringVar()
        self.sentence_output = self.tk.StringVar()
        self.sentence_notice = self.tk.StringVar()
        self.signa_status = self.tk.StringVar()
        ttk.Label(parent, textvariable=self.word_status, foreground='#93c5fd', wraplength=900).pack(anchor='w', padx=8, pady=(6, 0))
        if self.session.pilot is not None:
            pilot_row = ttk.Frame(parent)
            pilot_row.pack(fill='x', padx=8, pady=(5, 0))
            self.record_button = ttk.Button(pilot_row, text='Record sign', command=self.session.toggle_pilot)
            self.record_button.pack(side='left', padx=(0, 5))
            self.add_prediction = ttk.Button(pilot_row, text='Add suggestion', command=self.confirm_pilot, state='disabled')
            self.add_prediction.pack(side='left', padx=(0, 8))
            self.pilot_status = self.tk.StringVar()
            ttk.Label(pilot_row, textvariable=self.pilot_status, wraplength=660).pack(side='left')
        entry_row = ttk.Frame(parent)
        entry_row.pack(fill='x', padx=8, pady=5)
        ttk.Label(entry_row, text='Sign labels').pack(side='left', padx=(0, 8))
        self.gloss_entry = ttk.Entry(entry_row)
        self.gloss_entry.pack(side='left', fill='x', expand=True, padx=(0, 8))
        self.gloss_entry.bind('<Return>', self.add_glosses)
        for title, command in [('Add labels', self.add_glosses), ('Undo label', self.undo_gloss),
                               ('Clear draft', self.clear_glosses), ('Pause / Resume', lambda: self.edit('pause'))]:
            ttk.Button(entry_row, text=title, command=command).pack(side='left', padx=(0, 5))
        ttk.Entry(parent, textvariable=self.sentence_draft, state='readonly').pack(fill='x', padx=8)
        ttk.Label(parent, textvariable=self.sentence_output, wraplength=900,
                  font=('Segoe UI', 13, 'bold')).pack(anchor='w', padx=8)
        actions = ttk.Frame(parent)
        actions.pack(fill='x', padx=8, pady=(4, 6))
        ttk.Button(actions, text='Finish sentence', command=self.finish_sentence).pack(side='left', padx=(0, 8))
        if self.session.signa is not None:
            ttk.Button(actions, text='Send to SIGNA', command=self.send_sentence).pack(side='left', padx=(0, 8))
            ttk.Label(actions, textvariable=self.signa_status).pack(side='left')
        ttk.Label(parent, textvariable=self.sentence_notice, wraplength=900).pack(anchor='w', padx=8, pady=(0, 6))
        self.sentence_notice.set('Try ME TOMORROW COLLEGE GO, then select Add labels and Finish sentence.')

    def add_glosses(self, event=None):
        try:
            self.session.sentence.add_manual(self.gloss_entry.get())
        except ValueError as exc:
            self.sentence_notice.set(str(exc))
        else:
            self.gloss_entry.delete(0, 'end')
            self.draft_edited()
        return 'break'

    def undo_gloss(self):
        if self.session.sentence.glosses:
            self.session.sentence.glosses.pop()
            self.draft_edited()

    def clear_glosses(self):
        self.session.sentence.glosses.clear()
        self.draft_edited()

    def draft_edited(self):
        if self.session.pilot is not None:
            self.session.pilot.reset('Draft edited. Record a sign when ready.')
        self.session.reset_word_sequence('Draft edited; collecting a fresh sign window')
        self.sentence_notice.set('')

    def confirm_pilot(self):
        self.session.pilot.confirm(self.session.sentence)
        self.sentence_notice.set('')

    def finish_sentence(self):
        try:
            self.session.finish_sentence()
        except ValueError as exc:
            self.sentence_notice.set(str(exc))
        else:
            self.sentence_notice.set('Sentence finished.')

    def send_sentence(self):
        self.session.signa.send(self.session.sentence.finished)

    def sync_sentence(self, row):
        word_status = row['word_model_status']
        if self.session.pilot is not None:
            word_status = 'Isolated-sign pilot · ' + '  /  '.join(self.session.pilot.model.labels)
            ready = self.session.can_record_pilot()
            self.record_button.configure(text='Stop recording' if self.session.pilot.started is not None else 'Record sign',
                                         state='normal' if ready else 'disabled')
            self.add_prediction.configure(state='normal' if row['pilot_candidate'] else 'disabled')
            detail = row['pilot_status']
            if not ready and row['pilot_candidate'] is None:
                detail = 'Resume to record.' if row['paused'] else 'Waiting for age lock and a live camera.'
            self.pilot_status.set(detail)
        elif self.session.pilot_error is not None:
            word_status = self.session.pilot_error
        elif self.session.word_window is not None:
            detail = row['sign_status']
            if row['sign_candidate']:
                detail = f'{row["sign_candidate"]} ({row["sign_confidence"]:.0%}) · {detail}'
            word_status += f' · {"Paused" if row["paused"] else detail}'
        self.word_status.set(word_status)
        self.sentence_draft.set('Draft labels  ' + (' '.join(row['sign_labels']) or '—'))
        preview = row['english_preview']
        if row['sign_labels'] and not preview:
            preview = 'No supported English sentence for this draft'
        self.sentence_output.set('Preview  ' + (preview or '—') + '\nFinished  ' + (row['finished_sentence'] or '—'))
        if self.session.signa is not None:
            self.signa_status.set(self.session.signa.status)

    def apply_threshold(self):
        try:
            value = float(self.threshold.get())
            if 0 < value <= 1 and math.isfinite(value):
                self.session.composer.threshold = value
                self.session.reset_recognition('Confidence changed; collecting a fresh sequence')
        except (ValueError, self.tk.TclError):
            self.threshold.set(self.session.composer.threshold)

    def edit(self, action):
        self.session.edit(action)
        self.sync_text()

    def on_text_edit(self, event=None):
        if self.syncing or not self.text.edit_modified():
            return
        self.text.edit_modified(False)
        composer = self.session.composer
        composer.paused = True
        self.session.edit('replace', self.text.get('1.0', 'end-1c'))

    def sync_text(self):
        # A queued redraw can run before Tk dispatches <<Modified>>. Reconcile
        # genuine edits first so the old composer value cannot erase typed text.
        if not self.syncing and self.text.edit_modified():
            self.on_text_edit()
        value = self.session.composer.text
        if self.text.get('1.0', 'end-1c') != value:
            self.syncing = True
            self.text.delete('1.0', 'end')
            self.text.insert('1.0', value)
            self.text.edit_modified(False)
            self.syncing = False

    def refresh(self):
        if self.closed:
            return
        try:
            self.session.tick()
            row = self.session.snapshot()
            age_text = f'{row["age"]:.1f} years (estimate)' if row['age'] is not None else 'Unknown'
            self.labels['age'].set(('LOCKED · '+age_text if row['age_locked'] else 'Measuring / loading')+'\n'+row['age_status']+f'\nValid samples: {row["age_samples"]}')
            self.labels['static'].set(self.prediction(row['static']))
            self.labels['lstm'].set(self.prediction(row['lstm']) if row['lstm'] else f'Waiting · {row["temporal_frames"]}/30 frames')
            self.labels['candidate'].set(row['candidate'] or '—')
            self.labels['stability'].set(('PAUSED · ' if row['paused'] else '')+row['stabilization'])
            self.labels['status'].set(f'{row["camera"]["state"]} · {row["tracking_fps"]:.1f} tracking FPS\n'+row['model_status']+
                f'\nHands: {row["hands"]} · Pose: {row["pose_status"]}\nInference: {row["inference_ms"]:.1f} ms')
            from PIL import Image, ImageTk
            import cv2
            image = Image.fromarray(cv2.cvtColor(self.session.preview, cv2.COLOR_BGR2RGB))
            image.thumbnail((max(320,self.video.winfo_width()), max(240,self.video.winfo_height())))
            self.photo = ImageTk.PhotoImage(image)
            self.video.itemconfigure(self.video_image,image=self.photo)
            self.video.coords(self.video_image,self.video.winfo_width()/2,self.video.winfo_height()/2)
            self.sync_text()
            self.sync_sentence(row)
            if self.session.args.duration and time.monotonic() - self.started_at >= self.session.args.duration:
                self.close()
                return
        except Exception as exc:
            self.labels['status'].set(f'Application error: {type(exc).__name__}: {exc}')
            print(f'Application error: {exc}', flush=True)
            self.close()
            raise
        self.root.after(10, self.refresh)

    @staticmethod
    def prediction(value):
        return f'{value["letter"]}  ·  {value["confidence"]*100:.1f}%' if value else '—  No fresh valid hand prediction'

    def close(self):
        if not self.closed:
            self.closed = True
            self.root.destroy()

    def run(self):
        self.root.after(50, self.refresh)
        self.root.mainloop()


def positive(value):
    result = float(value)
    if not math.isfinite(result) or result <= 0:
        raise argparse.ArgumentTypeError('Must be positive and finite')
    return result


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description='Samanvay ISL sentence composer and dual alphabet recognition')
    parser.add_argument('--project-dir', type=Path, default=PROJECT)
    parser.add_argument('--stream-url', default=CAMERA_URL)
    parser.add_argument('--static-model', type=Path)
    parser.add_argument('--lstm-model', type=Path)
    parser.add_argument('--static-labels', type=Path)
    parser.add_argument('--encoder', type=Path)
    parser.add_argument('--word-model', type=Path, help='Optional compatible experimental isolated-sign Keras model')
    parser.add_argument('--word-labels', type=Path, help='JSON class list in output order for --word-model')
    parser.add_argument('--word-confidence', type=positive, default=.9)
    parser.add_argument('--no-pilot', action='store_true', help='Disable the bundled Phase 2 isolated-sign pilot')
    parser.add_argument('--signa-url', help='Optional SIGNA Live Messages base URL (separate from the camera)')
    parser.add_argument('--confidence', type=positive, default=.8)
    parser.add_argument('--stable-count', type=int, default=6)
    parser.add_argument('--stable-seconds', type=positive, default=.4)
    parser.add_argument('--release-seconds', type=positive, default=.3)
    parser.add_argument('--max-result-age', type=positive, default=.8)
    parser.add_argument('--max-frame-gap', type=positive, default=.5)
    parser.add_argument('--camera-stale', type=positive, default=1)
    parser.add_argument('--hand', choices=['auto','left','right'], default='auto')
    parser.add_argument('--hand-mode', choices=['video','image'], default='video')
    parser.add_argument('--hand-confidence', type=positive, default=.5)
    parser.add_argument('--pose-confidence', type=positive, default=.6)
    parser.add_argument('--pose-every', type=int, default=3)
    parser.add_argument('--mirror', action='store_true', help='Mirror recognition image; default preserves existing camera orientation')
    parser.add_argument('--no-age', action='store_true', help='Explicit diagnostic bypass: locked age is Unknown')
    parser.add_argument('--age-seconds', type=positive, default=10)
    parser.add_argument('--age-startup-timeout', type=positive, default=300)
    parser.add_argument('--allow-model-download', action='store_true', help='Permit working age runtime to download its pinned model if absent from cache')
    parser.add_argument('--headless', action='store_true')
    parser.add_argument('--duration', type=positive, help='Optional finite run duration after initialization')
    parser.add_argument('--metrics', type=Path)
    parser.add_argument('--validate-models', action='store_true', help='Verify configured model mappings and shapes, then run synthetic inference without camera')
    parser.add_argument('--validation-output', type=Path)
    args = parser.parse_args(argv)
    if max(args.confidence,args.hand_confidence,args.pose_confidence,args.word_confidence)>1 or args.stable_count<2 or args.pose_every<1:
        parser.error('Confidence must be <=1, stable-count >=2, pose-every >=1')
    if bool(args.word_model) != bool(args.word_labels):
        parser.error('--word-model and --word-labels must be supplied together')
    if args.signa_url:
        try:
            update_url(args.signa_url)
        except ValueError as exc:
            parser.error(str(exc))
    return args


def main(argv=None):
    args = parse_args(argv)
    if args.validate_models:
        model = DualModels(args.project_dir,args.static_model,args.lstm_model,args.static_labels,args.encoder)
        row = dict(model.metadata, validation='passed', diagnostic_inputs_only=True)
        if args.word_model:
            word_model = WordModel(args.word_model, args.word_labels)
            row['experimental_word_model'] = dict(labels=word_model.labels, input_shape=word_model.model.input_shape)
        elif not args.no_pilot:
            pilot = PilotModel()
            row['phase2_pilot'] = dict(labels=pilot.labels, feature_count=len(pilot.mean))
        print(json.dumps(row,indent=2))
        if args.validation_output:
            args.validation_output.parent.mkdir(parents=True,exist_ok=True)
            args.validation_output.write_text(json.dumps(row,indent=2),encoding='utf-8')
        return 0
    import cv2
    cv2.setNumThreads(1)
    session = Session(args)
    try:
        session.start()
        if args.headless:
            started = time.monotonic()
            while args.duration is None or time.monotonic()-started < args.duration:
                session.tick()
                time.sleep(.01)
        else:
            Window(session).run()
        session.log_metrics()
        return 2 if session.worker.error or (not args.no_age and session.age.status.get().startswith('UNAVAILABLE')) else 0
    except KeyboardInterrupt:
        return 130
    finally:
        session.close()
