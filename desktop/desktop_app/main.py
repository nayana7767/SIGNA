"""Native PySide6 desktop interface for SIGNA. No browser or WebEngine is used."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.parse

import requests
from PySide6.QtCore import Qt, QThread, Signal, QTimer, QSettings
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QScrollArea, QCheckBox,
    QGraphicsDropShadowEffect,
    QStackedWidget, QTextEdit, QVBoxLayout, QWidget, QFileDialog)


APP = Path(__file__).resolve().parents[2] / "backend"
def default_project_dir() -> Path:
    configured=os.environ.get("SIGNA_PROJECT_DIR")
    if configured: return Path(configured).expanduser()
    candidates=(Path.home()/"OneDrive"/"Desktop"/"ISL_Project",
               Path.home()/"Desktop"/"ISL_Project")
    return next((path for path in candidates if path.is_dir()),candidates[0])


DEFAULT_PROJECT = default_project_dir()
BASE = "http://127.0.0.1:8765"


class ApiWorker(QThread):
    done = Signal(object, str)
    def __init__(self, method, path, body=None, timeout=20):
        super().__init__(); self.method, self.path, self.body, self.timeout = method, path, body, timeout
    def run(self):
        try:
            response = requests.request(self.method, BASE + self.path, json=self.body,
                                        timeout=self.timeout)
            ctype = response.headers.get("Content-Type", "")
            if "json" not in ctype:
                raise RuntimeError(f"SIGNA returned an unexpected response ({ctype or 'unknown type'}).")
            data = response.json()
            if not response.ok: raise RuntimeError(data.get("error", f"Request failed ({response.status_code})"))
            self.done.emit(data, "")
        except Exception as exc: self.done.emit(None, str(exc))


class PreviewWorker(QThread):
    frame = Signal(QImage)
    problem = Signal(str)
    def __init__(self): super().__init__(); self.keep_running = True; self.response=None
    def stop(self):
        self.keep_running = False
        if self.response is not None:
            try: self.response.close()
            except Exception: pass
    def run(self):
        try:
            with requests.get(BASE + "/api/preview.mjpeg", stream=True, timeout=(3, 8)) as response:
                self.response=response
                response.raise_for_status(); buf = bytearray()
                for chunk in response.iter_content(4096):
                    if not self.keep_running: break
                    if not chunk: continue
                    buf.extend(chunk)
                    while True:
                        start = buf.find(b"\xff\xd8")
                        end = buf.find(b"\xff\xd9", start + 2) if start >= 0 else -1
                        if start < 0:
                            if len(buf) > 2_000_000: del buf[:-2]
                            break
                        if end < 0:
                            if start: del buf[:start]
                            break
                        raw = bytes(buf[start:end+2]); del buf[:end+2]
                        image = QImage.fromData(raw, "JPG")
                        if not image.isNull(): self.frame.emit(image.copy())
        except Exception as exc:
            if self.keep_running: self.problem.emit(str(exc))


class StateWorker(QThread):
    received = Signal(object, str)
    def run(self):
        try:
            response=requests.get(BASE+"/api/state",timeout=1.5); response.raise_for_status()
            self.received.emit(response.json(), "")
        except Exception as exc: self.received.emit(None,str(exc))


class WavWorker(QThread):
    received = Signal(bytes, str)
    def run(self):
        try:
            response=requests.get(BASE+"/api/microphone/last.wav",timeout=8); response.raise_for_status()
            payload=response.content
            import wave, io
            with wave.open(io.BytesIO(payload),"rb") as wav:
                if wav.getnchannels()!=1 or wav.getframerate()!=16000 or wav.getsampwidth()!=2 or wav.getnframes()<=0:
                    raise ValueError("Recording WAV has an unsupported format.")
            self.received.emit(payload, "")
        except Exception as exc: self.received.emit(b"",str(exc))


class SpeechPreviewWorker(QThread):
    received = Signal(bytes, str)
    def __init__(self,message,voice_name=None):
        super().__init__(); self.message=message; self.voice_name=voice_name
    def run(self):
        try:
            response=requests.post(BASE+"/api/speaker/preview.wav",
                json={"message":self.message,"voice_name":self.voice_name},timeout=30)
            response.raise_for_status()
            if "audio/wav" not in response.headers.get("Content-Type","").lower():
                try: detail=response.json().get("error","Unexpected response from local speech preview")
                except Exception: detail="Unexpected response from local speech preview"
                raise RuntimeError(detail)
            payload=response.content
            if not payload or len(payload)>8_000_000: raise ValueError("Speech preview audio is empty or too large.")
            import wave,io
            with wave.open(io.BytesIO(payload),"rb") as wav:
                if wav.getnchannels()!=1 or wav.getframerate()!=16000 or wav.getsampwidth()!=2 or wav.getnframes()<=0:
                    raise ValueError("Speech preview returned an unsupported WAV format.")
            self.received.emit(payload,"")
        except Exception as exc: self.received.emit(b"",str(exc))


class SignaWindow(QMainWindow):
    PAGES = ["Home", "Sign Recognition", "Speech Communication", "Sentence Composer",
             "Voice Output", "History", "Settings"]
    def __init__(self, project_dir: Path, start_service=True, preferences=None):
        super().__init__(); self.project_dir = project_dir; self.server = None
        self.preview = None; self.state = {}; self.health = {}; self.glosses = []
        self.preferences=preferences if preferences is not None else QSettings("SIGNA","SIGNA Desktop")
        self.theme = str(self.preferences.value("theme","dark")).lower()
        if self.theme not in ("dark","light"): self.theme="dark"
        self.setWindowTitle("SIGNA · Assistive Communication")
        self.setProperty("appVersion","0.2.0")
        self.sidebar_expanded=self.preferences.value("sidebar_expanded",True,type=bool)
        self.microphone_status="Not tested"; self.speaker_hardware_status="Not tested"; self.camera_test_status="Not tested"
        self.current_mode="Manual composition"; self.recognition_language="Not configured"
        icon_path=Path(__file__).resolve().parent/"assets"/"signa.ico"
        app_icon=QIcon(str(icon_path))
        if app_icon.isNull():
            icon=QPixmap(64,64); icon.fill(Qt.transparent); painter=QPainter(icon)
            painter.setRenderHint(QPainter.Antialiasing); painter.setBrush(QColor("#d3ac83")); painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(2,2,60,60,16,16); painter.setPen(QColor("#17202b")); painter.setFont(QFont("Segoe UI",34,QFont.Bold)); painter.drawText(icon.rect(),Qt.AlignCenter,"S"); painter.end()
            app_icon=QIcon(icon)
        self.setWindowIcon(app_icon)
        self.last_added_prediction = None
        self.health_requested = False
        self.pending_auto_speaker=False
        self.pending_auto_labels=""
        self.auto_finalize_requested=False; self.hands_were_detected=False; self.auto_finish_seconds=8.0
        self._closing_started=False; self._close_ready=False; self._shutdown_requested=False
        self._backend_terminate_sent=False; self._backend_exit_deadline=0.0
        self.auto_finish_timer=QTimer(self); self.auto_finish_timer.setSingleShot(True); self.auto_finish_timer.timeout.connect(self.auto_finish_sentence)
        self.setMinimumSize(960, 650); self.resize(1320, 830)
        if self.preferences.contains("window_geometry"): self.restoreGeometry(self.preferences.value("window_geometry"))
        self.audio_path = None; self.speech_preview_path=None
        self.workers=set()
        if start_service: self._start_backend()
        root = QWidget(); layout = QHBoxLayout(root); layout.setContentsMargins(0,0,0,0); layout.setSpacing(0)
        self.sidebar = QFrame(); self.sidebar.setObjectName("sidebar"); self.sidebar.setFixedWidth(238)
        sb = QVBoxLayout(self.sidebar); sb.setContentsMargins(20,24,16,18); sb.setSpacing(8)
        brand = QHBoxLayout(); mark = QLabel("S"); mark.setObjectName("mark"); mark.setFixedSize(40,40)
        name = QLabel("SIGNA\nCOMMUNICATION"); name.setObjectName("brand")
        brand.addWidget(mark); brand.addWidget(name); brand.addStretch(); sb.addLayout(brand); sb.addSpacing(18)
        self.sidebar_toggle=QPushButton("Collapse sidebar  ‹"); self.sidebar_toggle.setObjectName("sidebarToggle"); self.sidebar_toggle.clicked.connect(self.toggle_sidebar); sb.addWidget(self.sidebar_toggle)
        self.nav_buttons=[]
        self.nav_icons=["⌂","✋","◖","✎","♫","◷","⚙"]
        for index, title in enumerate(self.PAGES):
            b = QPushButton(f"{self.nav_icons[index]}   {title}"); b.setObjectName("nav"); b.setToolTip(title); b.setCheckable(True); b.clicked.connect(lambda _, i=index: self.go(i))
            sb.addWidget(b); self.nav_buttons.append(b)
        sb.addStretch(); self.side_status = QLabel("●  Local service starting"); self.side_status.setObjectName("muted"); sb.addWidget(self.side_status)
        layout.addWidget(self.sidebar)
        self.stack = QStackedWidget(); host = QWidget(); hv = QVBoxLayout(host); hv.setContentsMargins(30,24,30,20); hv.setSpacing(15)
        top = QHBoxLayout(); self.page_title = QLabel("Home"); self.page_title.setObjectName("pageTitle"); top.addWidget(self.page_title); top.addStretch()
        self.theme_button = QPushButton("☼  Light theme"); self.theme_button.clicked.connect(self.toggle_theme); top.addWidget(self.theme_button); hv.addLayout(top)
        self.stack = QStackedWidget(); hv.addWidget(self.stack,1); layout.addWidget(host,1); self.setCentralWidget(root)
        self._build_pages(); self.go(0); self.apply_sidebar(); self.apply_theme(); self.load_history()
        self.refresh = QTimer(self); self.refresh.timeout.connect(self.refresh_state)
        if start_service:
            self.refresh.start(3000)
            self.refresh_state()

    def _start_backend(self):
        try:
            requests.get(BASE + "/api/health", timeout=.4).raise_for_status(); return
        except requests.RequestException: pass
        py = self.project_dir / ".venv" / "Scripts" / "python.exe"
        if not py.is_file(): py = Path(sys.executable)
        entry = APP / "web_app" / "run_webapp.py"
        log_dir=Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir()))/"SIGNA"/"logs"
        log_dir.mkdir(parents=True,exist_ok=True)
        try: log_file=(log_dir/"backend.log").open("a",encoding="utf-8")
        except OSError: log_file=subprocess.DEVNULL
        kwargs = {"cwd": str(APP / "web_app"), "stdout": log_file, "stderr": subprocess.STDOUT}
        if os.name == "nt": kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        try:
            self.server = subprocess.Popen([str(py), str(entry), "--application-dir", str(APP),
                "--project-dir", str(self.project_dir), "--host", "127.0.0.1", "--port", "8765"], **kwargs)
        except Exception as exc: QMessageBox.critical(self, "SIGNA service could not start", str(exc))
        finally:
            if hasattr(log_file,"close"): log_file.close()

    def card(self, title, description=""):
        w=QFrame(); w.setObjectName("card"); v=QVBoxLayout(w); v.setContentsMargins(18,16,18,16); v.setSpacing(10)
        shadow=QGraphicsDropShadowEffect(w); shadow.setBlurRadius(22); shadow.setOffset(0,5); shadow.setColor(QColor(0,0,0,35)); w.setGraphicsEffect(shadow)
        h=QLabel(title); h.setObjectName("cardTitle"); v.addWidget(h)
        if description: d=QLabel(description); d.setObjectName("muted"); d.setWordWrap(True); v.addWidget(d)
        return w,v
    def label(self, text="—", big=False):
        x=QLabel(text); x.setObjectName("bigValue" if big else "body"); x.setWordWrap(True); return x
    def button(self, text, callback, primary=False):
        b=QPushButton(text); b.setObjectName("primary" if primary else "action"); b.clicked.connect(callback); return b
    def page(self, title):
        w=QWidget(); v=QVBoxLayout(w); v.setContentsMargins(2,2,12,12); v.setSpacing(14)
        scroll=QScrollArea(); scroll.setObjectName("pageScroll"); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame); scroll.setWidget(w)
        self.stack.addWidget(scroll); return w,v
    def _build_pages(self):
        # HOME
        w,v=self.page("Home"); intro=QLabel("Communication without barriers."); intro.setObjectName("hero")
        subtitle=QLabel("Sign recognition, speech and assistive audio in one private desktop workspace."); subtitle.setObjectName("muted")
        v.addWidget(intro); v.addWidget(subtitle); grid=QGridLayout(); grid.setSpacing(14); self.home_cards={}
        indicators=[("Backend","Local recognition service"),("Camera","Live video input"),("Microphone","ESP32 push-to-talk"),("Speaker","DFR1154 audio output"),("AI model","Active recognition model"),("Language","Local speech language")]
        for idx,(title,desc) in enumerate(indicators):
            c,cv=self.card(title,desc); val=self.label("Checking…",True); cv.addWidget(val); grid.addWidget(c,idx//3,idx%3); self.home_cards[title]=val
        v.addLayout(grid); quick=QHBoxLayout(); quick.addWidget(self.button("Open sign recognition  →",lambda:self.go(1),True)); quick.addWidget(self.button("Open speech communication  →",lambda:self.go(2))); quick.addStretch(); v.addLayout(quick)
        c,cv=self.card("Recent communication","Completed messages saved on this computer."); self.home_history=QListWidget(); cv.addWidget(self.home_history); v.addWidget(c,1)
        # SIGN RECOGNITION
        w,v=self.page("Sign Recognition"); row=QHBoxLayout(); c,cv=self.card("Live camera","Preview and model output are updated from SIGNA's existing local recognition service."); self.preview_label=QLabel("Camera preview is stopped"); self.preview_label.setAlignment(Qt.AlignCenter); self.preview_label.setMinimumSize(520,360); self.preview_label.setObjectName("preview"); cv.addWidget(self.preview_label,1); row.addWidget(c,3)
        col=QVBoxLayout(); self.pred_card,self.pred_layout=self.card("Current sign"); self.prediction=self.label("No prediction",True); self.pred_layout.addWidget(self.prediction); self.confidence=self.label("Uncalibrated score margin: —"); self.stability=self.label("Stability: waiting"); self.handpose=self.label("Hands / pose: —"); self.age_display=self.label("Age calibration: not started"); col.addWidget(self.pred_card); col.addWidget(self.confidence); col.addWidget(self.stability); col.addWidget(self.handpose); col.addWidget(self.age_display); c2,cv2=self.card("Session words"); self.gloss_list=QListWidget(); cv2.addWidget(self.gloss_list); col.addWidget(c2,1); row.addLayout(col,2); v.addLayout(row,1)
        controls=QHBoxLayout(); self.camera_source=QComboBox(); self.camera_source.addItems(["Wi-Fi camera", "Laptop webcam"]); controls.addWidget(self.camera_source); self.camera_url=QLineEdit(); self.camera_url.setPlaceholderText("http://<current-camera-ip>/stream"); controls.addWidget(self.camera_url,1); controls.addWidget(self.button("Start recognition",self.start_recognition,True)); controls.addWidget(self.button("Stop",self.stop_recognition)); controls.addWidget(self.button("Clear words",self.clear_glosses)); controls.addWidget(self.button("Finish sentence",self.finish_sentence)); v.addLayout(controls)
        # SPEECH
        w,v=self.page("Speech Communication"); c,cv=self.card("ESP32-S3 microphone","Single push-to-talk capture · one 3-second WAV request to the configured private IP."); row=QHBoxLayout(); self.mic_source=QComboBox(); self.mic_source.addItem("SIGNA ESP32-S3 microphone · port 82"); self.mic_source.setEnabled(False); row.addWidget(self.mic_source); self.mic_button=self.button("Start 3-second recording",self.record_mic,True); row.addWidget(self.mic_button); self.mic_status=self.label("Not tested in this session."); row.addWidget(self.mic_status,1); cv.addLayout(row); self.mic_play=self.button("Play recording",self.play_recording); self.mic_play.setEnabled(False); self.mic_stop=self.button("Stop playback",self.stop_playback); row2=QHBoxLayout(); row2.addWidget(self.mic_play); row2.addWidget(self.mic_stop); row2.addWidget(self.button("Download WAV",self.download_wav)); cv.addLayout(row2); self.speech_text=QTextEdit(); self.speech_text.setPlaceholderText("A transcript appears here only when a local speech model is installed and recognizes words."); self.speech_text.setMinimumHeight(130); cv.addWidget(self.speech_text); self.speech_note=self.label("Transcription engine status will be checked from the local configuration."); cv.addWidget(self.speech_note); v.addWidget(c); v.addStretch()
        # COMPOSER
        w,v=self.page("Sentence Composer"); c,cv=self.card("Recognised sign sequence","Edit the words or use the live sequence from sign recognition."); self.composer_gloss=QLineEdit(); self.composer_gloss.setPlaceholderText("HELLO or WHERE YOU GO"); cv.addWidget(self.composer_gloss); row=QHBoxLayout(); self.age_style=QComboBox(); self.age_style.addItems(["Age aware", "Everyday", "Simple", "Detailed"]); row.addWidget(self.age_style); row.addWidget(self.button("Compose sentence",self.compose,True)); cv.addLayout(row); self.composer_meta=self.label("Age wording uses session calibration when reliable; otherwise the composer uses its neutral fallback."); cv.addWidget(self.composer_meta); self.composed=QTextEdit(); self.composed.setPlaceholderText("Generated sentence will appear here."); self.composed.setMinimumHeight(160); cv.addWidget(self.composed); row=QHBoxLayout(); row.addWidget(self.button("Clear",self.clear_composer)); row.addWidget(self.button("Save sentence",self.save_sentence)); row.addWidget(self.button("Send to speaker",self.speak_composed)); cv.addLayout(row); v.addWidget(c); v.addStretch()
        # VOICE
        w,v=self.page("Voice Output"); c,cv=self.card("Speech and speaker","Preview speech through the laptop, or send it to the DFR1154 through the existing queued speaker bridge."); self.speaker_ip=QLineEdit(); self.speaker_ip.setPlaceholderText("Current DFR1154 private IP"); cv.addWidget(self.speaker_ip); self.voice_language=QComboBox(); self.voice_language.addItem("Check installed voice languages"); self.voice_language.setEnabled(False); self.voice_language.currentIndexChanged.connect(self.filter_voice_language); cv.addWidget(QLabel("Speech language")); cv.addWidget(self.voice_language); self.voice_choice=QComboBox(); self.voice_choice.addItem("Checking installed Windows voices…"); self.voice_choice.setEnabled(False); self.voice_choice.currentIndexChanged.connect(self.save_voice_preference); cv.addWidget(QLabel("Voice")); cv.addWidget(self.voice_choice); self.voice_text=QTextEdit(); self.voice_text.setPlaceholderText("Enter or copy the sentence to speak."); self.voice_text.setMinimumHeight(140); cv.addWidget(self.voice_text); voice_controls=QHBoxLayout(); self.voice_preview_button=self.button("Play on laptop",self.preview_speech); voice_controls.addWidget(self.voice_preview_button); self.voice_stop_button=self.button("Stop laptop playback",self.stop_speech_preview); voice_controls.addWidget(self.voice_stop_button); voice_controls.addWidget(self.button("Send to DFR1154",self.speak,True)); cv.addLayout(voice_controls); self.voice_preview_status=self.label("Laptop speech preview has not been played."); cv.addWidget(self.voice_preview_status); cv.addWidget(self.label("Stop controls apply to laptop playback. The DFR1154 firmware does not provide a stop command.")); self.speaker_status=self.label("Speaker has not been tested."); cv.addWidget(self.speaker_status); self.voice_status=self.label("Installed voice list not checked."); cv.addWidget(self.voice_status); v.addWidget(c); v.addStretch()
        # HISTORY
        w,v=self.page("History"); c,cv=self.card("Completed messages","Saved locally on this Windows account. No records are added until you finish and save a sentence."); self.history_search=QLineEdit(); self.history_search.setPlaceholderText("Search sentences, signs, date, mode or language"); self.history_search.textChanged.connect(self.filter_history); cv.addWidget(self.history_search); self.history=QListWidget(); cv.addWidget(self.history); cv.addWidget(self.button("Clear saved history",self.confirm_clear_history)); v.addWidget(c,1)
        # SETTINGS
        w,v=self.page("Settings"); c,cv=self.card("Camera","The Wi-Fi address is editable and saved as the single ESP32 IP used by camera and microphone."); self.settings_ip=QLineEdit(); self.settings_ip.setPlaceholderText("Current ESP32 private IP"); cv.addWidget(self.settings_ip); self.settings_camera=QLineEdit(); self.settings_camera.setPlaceholderText("http://<current-ip>/stream"); cv.addWidget(self.settings_camera); row=QHBoxLayout(); row.addWidget(self.button("Test camera connection",self.test_camera)); row.addWidget(self.button("Save camera address",self.save_camera,True)); cv.addLayout(row); self.camera_test_result=self.label("Camera not tested."); cv.addWidget(self.camera_test_result); cv.addWidget(self.label("Camera test uses one /status request; it does not open a stream.")); v.addWidget(c)
        c,cv=self.card("Microphone and speech recognition","The microphone test makes one three-second recording. It does not poll or record continuously."); cv.addWidget(self.button("Test ESP32 microphone · 3 seconds",self.test_microphone)); self.speech_language=QComboBox(); self.speech_language.setPlaceholderText("No local transcription language available"); self.speech_language.currentIndexChanged.connect(self.save_speech_language); cv.addWidget(QLabel("Offline transcription language")); cv.addWidget(self.speech_language); self.speech_language_status=self.label("Checking configured local model…"); cv.addWidget(self.speech_language_status); v.addWidget(c)
        c,cv=self.card("Speaker","Speaker test sends one short spoken test sentence through the existing queued DFR1154 path."); cv.addWidget(self.button("Test DFR1154 speaker",self.test_speaker)); cv.addWidget(self.label("Choose a voice and its language on the Voice Output screen.")); v.addWidget(c)
        c,cv=self.card("Appearance and application details","Desktop preferences are stored in the current Windows user profile."); row=QHBoxLayout(); self.settings_theme=QComboBox(); self.settings_theme.addItems(["Dark", "Light"]); self.settings_theme.currentTextChanged.connect(self.set_theme); row.addWidget(QLabel("Theme")); row.addWidget(self.settings_theme); cv.addLayout(row); self.auto_speaker=QCheckBox("Speak a supported sentence after finishing a live sign sequence"); self.auto_speaker.setChecked(self.preferences.value("auto_speaker",True,type=bool)); self.auto_speaker.toggled.connect(lambda value:self.preferences.setValue("auto_speaker",value)); cv.addWidget(self.auto_speaker); self.settings_info=self.label("Model and configuration details load after SIGNA starts."); cv.addWidget(self.settings_info); v.addWidget(c); v.addStretch()

    def go(self,index):
        if not hasattr(self,"stack"): return
        self.stack.setCurrentIndex(index); self.page_title.setText(self.PAGES[index])
        for i,b in enumerate(self.nav_buttons): b.setChecked(i==index)
    def _request(self,method,path,body=None,timeout=20,callback=None):
        worker=ApiWorker(method,path,body,timeout); self.workers.add(worker)
        if callback: worker.done.connect(callback)
        worker.done.connect(self.api_status)
        worker.finished.connect(lambda w=worker:self.workers.discard(w))
        worker.start()
    def api_status(self,data,error):
        if error: self.statusBar().showMessage(error,5000)
    def refresh_state(self):
        if hasattr(self,"state_worker") and self.state_worker.isRunning(): return
        self.state_worker=StateWorker(); self.state_worker.received.connect(self.update_state); self.state_worker.start()
    def update_state(self,state,error):
        try:
            if error: raise RuntimeError(error)
            self.state=state
            self.refresh.setInterval(650 if self.state.get("running") else 3000)
            self.side_status.setText("●  SIGNA service connected")
            if not self.health_requested:
                self.health_requested=True
                self._request("GET","/api/health",callback=self.health_done)
            self.prediction.setText(self.state.get("prediction") or "No stable sign yet")
            pred=self.state.get("prediction"); margin=self.state.get("score_margin")
            self.confidence.setText(f"Uncalibrated model score margin: {float(margin):.3f}" if pred and isinstance(margin,(int,float)) else "Uncalibrated model score margin: —")
            self.stability.setText(f"Stability: {'stable' if self.state.get('stable') else self.state.get('status','waiting')}")
            self.handpose.setText(f"Hands: {self.state.get('latest_hand_count',0)}  ·  Pose: {'detected' if self.state.get('latest_pose_detected') else 'not detected'}")
            self.age_display.setText(f"Age calibration: {self.state.get('age_status','not started')} · {self.state.get('age_category') or 'Unknown'}")
            if self.state.get("camera_connected"):
                camera_home="Connected · frames arriving"
            elif self.state.get("running"):
                camera_home="Connecting…" if not self.state.get("error") else "Unavailable · "+str(self.state["error"])
            else:
                camera_home=self.camera_test_status
            self.home_cards["Backend"].setText("Connected" if self.health else "Connected · initializing")
            self.home_cards["Camera"].setText(camera_home)
            self.home_cards["Microphone"].setText(self.microphone_status)
            self.home_cards["Speaker"].setText(self.speaker_hardware_status)
            self.home_cards["AI model"].setText(("Loading model details…" if not self.health else
                ("Loaded · "+self.health.get("active_model","") if self.health.get("model_loaded") else "Unavailable")))
            self.home_cards["Language"].setText(self.recognition_language)
            if self.state.get("labels") and not self.glosses: pass
            if self.state.get("running") and (self.preview is None or not self.preview.isRunning()):
                self.preview=PreviewWorker(); self.preview.frame.connect(self.show_frame); self.preview.problem.connect(self.preview_error); self.preview.start()
            if not self.state.get("running") and self.preview and self.preview.isRunning(): self.preview.stop(); self.preview=None
            if not self.state.get("running"):
                self.auto_finish_timer.stop(); self.hands_were_detected=False
            elif self.glosses:
                if self.state.get("hand_landmarks_detected"):
                    self.hands_were_detected=True; self.auto_finish_timer.stop()
                elif self.hands_were_detected and not self.auto_finish_timer.isActive():
                    self.hands_were_detected=False
                    self.auto_finish_timer.start(max(1,int(self.auto_finish_seconds*1000)))
            if self.state.get("stream_url"): self.camera_url.setText(self.state["stream_url"])
            if (self.state.get("stable") and self.state.get("prediction")
                    and self.state.get("prediction") != self.last_added_prediction
                    and not self.auto_finalize_requested):
                label=self.state["prediction"]; self.last_added_prediction=label; self.glosses.append(label)
                self.gloss_list.addItem(label); self.composer_gloss.setText(" ".join(self.glosses))
                self._request("POST","/api/ack",{"label":label})
            age=self.state.get("age_category") or "Unknown"; self.settings_info.setText(f"Model: {self.health.get('active_model','loading')} · Age category: {age} · Recognition: {self.state.get('status','Ready')}")
        except Exception as exc:
            if self.server and self.server.poll() is not None:
                message="Unavailable · backend stopped; see local startup log"
                self.side_status.setText("●  SIGNA service stopped"); self.home_cards["Backend"].setText(message)
                self.settings_info.setText(f"Backend stopped. Startup log: {Path(os.environ.get('LOCALAPPDATA',tempfile.gettempdir()))/'SIGNA'/'logs'/'backend.log'}")
            else:
                self.side_status.setText("●  Starting local SIGNA service")
                self.home_cards["Backend"].setText("Starting · loading model and age services")
    def show_frame(self,image): self.preview_label.setPixmap(QPixmap.fromImage(image).scaled(self.preview_label.size(),Qt.KeepAspectRatio,Qt.SmoothTransformation))
    def preview_error(self,msg): self.preview_label.setText("Preview unavailable\n"+msg)
    def health_done(self,data,error):
        if error:
            self.health_requested=False
            self.home_cards["AI model"].setText("Unavailable · health check failed")
            self.settings_info.setText("Service details unavailable: "+error); return
        self.health=data
        settings=data.get("settings",{})
        self.auto_finish_seconds=float(settings.get("auto_finish_seconds",8.0))
        self.recognition_language=settings.get("speech_language","Not configured")
        ip=settings.get("esp32_ip","")
        self.settings_ip.setText(ip); self.speaker_ip.setText(ip)
        stream=data.get("default_stream_url","")
        self.original_ip=ip; self.original_camera_url=stream
        self.settings_camera.setText(stream); self.camera_url.setText(stream)
        self.camera_source.setCurrentIndex(1 if settings.get("camera_source")=="webcam" else 0)
        evaluation=data.get("model_evaluation") or {}
        accuracy=evaluation.get("test_accuracy")
        accuracy_text=(f" · signer-held-out accuracy {accuracy:.1%}" if isinstance(accuracy,(float,int)) else "")
        self.settings_info.setText(f"SIGNA desktop 0.2.0 · {data.get('active_model','unknown')} · {len(data.get('labels',[]))} signs{accuracy_text}\nApplication: {APP}\nProject assets: {self.project_dir}\nSettings: {APP/'web_app'/'settings.json'}")
        self._request("GET","/api/microphone/status",callback=self.microphone_config_done)
        self._request("GET","/api/microphone/languages",callback=self.language_options_done)
        self._request("GET","/api/speaker/voices",callback=self.voice_options_done)
        self._request("GET","/api/speaker/status",callback=self.speaker_initial_status)
    def microphone_config_done(self,data,error):
        if error:
            self.speech_note.setText("Microphone service status unavailable: "+error); return
        engine=data.get("speech_engine",{})
        self.recognition_language=engine.get("language",self.recognition_language)
        self.home_cards["Language"].setText(("Available · "+self.recognition_language) if engine.get("available") else ("Not transcribing · "+self.recognition_language))
        self.speech_language_status.setText(("Transcription available · "+engine.get("language",self.recognition_language)) if engine.get("available") else "Transcription unavailable · "+engine.get("reason","No local speech model configured"))
        self.speech_note.setText("Local transcription: "+("available · "+engine.get("language","") if engine.get("available") else engine.get("reason","not configured")))
    def language_options_done(self,data,error):
        self.speech_language.blockSignals(True); self.speech_language.clear()
        if error or not data or not data.get("options"):
            self.speech_language.addItem("No installed local transcription model")
            self.speech_language.setEnabled(False)
            self.speech_language.blockSignals(False)
            if error: self.speech_language_status.setText("Language settings unavailable: "+error)
            else: self.speech_language_status.setText("No Vosk model folders are installed. Recording and playback remain available.")
            return
        self.language_models=data["options"]
        for option in self.language_models: self.speech_language.addItem(option["language"],option["model_path"])
        current=data.get("current_language")
        index=self.speech_language.findText(current or "")
        if index>=0: self.speech_language.setCurrentIndex(index)
        self.speech_language.setEnabled(True)
        self.speech_language.blockSignals(False)
        self.speech_language_status.setText("Only installed local models are listed.")
    def save_speech_language(self,index):
        if index<0 or not self.speech_language.isEnabled(): return
        body={"language":self.speech_language.currentText(),"model_path":self.speech_language.currentData()}
        self._request("POST","/api/settings/speech",body,callback=self.speech_language_saved)
    def speech_language_saved(self,data,error):
        self.speech_language_status.setText(error or f"Saved local transcription language: {data.get('language','')}")
        if not error: self.recognition_language=data.get("language",self.recognition_language)
    def voice_options_done(self,data,error):
        self.voice_choice.clear(); self.voice_language.blockSignals(True); self.voice_language.clear()
        if error or not data or not data.get("voices"):
            self.voice_choice.addItem("No Windows speech voices found")
            self.voice_choice.setEnabled(False)
            self.voice_language.addItem("No installed speech languages")
            self.voice_language.setEnabled(False); self.voice_language.blockSignals(False)
            self.voice_status.setText(error or (data or {}).get("message","No voice available")); return
        self.available_voices=data["voices"]
        self.available_voice_languages=sorted({voice.get("language","") for voice in self.available_voices if voice.get("language")})
        for language in self.available_voice_languages: self.voice_language.addItem(language,language)
        preferred_language=self.preferences.value("voice_language","")
        if preferred_language in self.available_voice_languages:
            self.voice_language.setCurrentIndex(self.available_voice_languages.index(preferred_language))
        self.voice_language.setEnabled(bool(self.available_voice_languages)); self.voice_language.blockSignals(False)
        preferred=self.preferences.value("voice_name","")
        self.filter_voice_language(self.voice_language.currentIndex(),preferred)
        self.voice_status.setText(f"{len(self.available_voices)} installed Windows voice(s). The selected voice is used for speaker messages.")
    def filter_voice_language(self,index,preferred_name=None):
        if index<0 or not getattr(self,"voice_choice",None) or not hasattr(self,"available_voices"): return
        language=self.voice_language.currentData()
        if not language and self.available_voice_languages: language=self.available_voice_languages[0]
        self.preferences.setValue("voice_language",language or "")
        preferred_name=preferred_name or self.preferences.value("voice_name","")
        choices=[voice for voice in self.available_voices if not language or voice.get("language")==language]
        self.voice_choice.blockSignals(True); self.voice_choice.clear()
        for voice in choices: self.voice_choice.addItem(voice["name"],voice["name"])
        index=next((i for i,row in enumerate(choices) if row["name"]==preferred_name),0)
        self.voice_choice.setCurrentIndex(index); self.voice_choice.setEnabled(bool(choices)); self.voice_choice.blockSignals(False)
        if choices: self.preferences.setValue("voice_name",self.voice_choice.currentData())
    def save_voice_preference(self,index):
        if index<0 or not self.voice_choice.isEnabled(): return
        self.preferences.setValue("voice_name",self.voice_choice.currentData())
    def speaker_initial_status(self,data,error):
        if error: self.speaker_hardware_status="Not checked · "+error
        else:
            status=data.get("status","Not tested")
            self.speaker_hardware_status=("Not tested · ready for one-shot test" if "not configured" in status.lower() else "Configured · playback not tested")
    def start_recognition(self):
        self.auto_finish_timer.stop(); self.hands_were_detected=False; self.auto_finalize_requested=False
        self.pending_auto_labels=""
        self.last_added_prediction=None; self.glosses.clear(); self.gloss_list.clear(); self.composer_gloss.clear()
        url=self.camera_url.text().strip(); source="webcam" if self.camera_source.currentIndex()==1 else "mjpeg"
        if source=="mjpeg" and not url:
            try: url=requests.get(BASE+"/api/health",timeout=2).json()["default_stream_url"]
            except Exception: pass
        self._request("POST","/api/start",{"stream_url":url,"camera_source":source},timeout=30)
    def stop_recognition(self): self._request("POST","/api/stop",{})
    def finish_sentence(self):
        self.auto_finish_timer.stop(); self.auto_finalize_requested=False
        self.current_mode="Sign recognition" if self.glosses else "Manual composition"
        self.composer_gloss.setText(" ".join(self.glosses)); self.go(3)
        if self.glosses:
            self.pending_auto_speaker=self.auto_speaker.isChecked(); self.compose()
    def auto_finish_sentence(self):
        if not self.glosses or not self.state.get("running") or self.state.get("hand_landmarks_detected"): return
        self.pending_auto_labels=" ".join(self.glosses)
        self.auto_finalize_requested=True
        self.current_mode="Sign recognition"; self.composer_gloss.setText(" ".join(self.glosses)); self.go(3)
        self.pending_auto_speaker=self.auto_speaker.isChecked(); self.compose()
    def clear_glosses(self):
        self.auto_finish_timer.stop(); self.hands_were_detected=False; self.auto_finalize_requested=False
        current=self.state.get("prediction")
        if current: self._request("POST","/api/ack",{"label":current})
        self.last_added_prediction=current; self.glosses.clear(); self.gloss_list.clear(); self.composer_gloss.clear()
        self.composed.clear(); self.pending_auto_speaker=False
    def compose(self):
        labels=self.composer_gloss.text().upper().split(); styles={"Age aware":"age","Everyday":"standard","Simple":"simple","Detailed":"detailed"}
        body={"labels":labels,"age_style":styles[self.age_style.currentText()],"audience_override":"auto"}
        self._request("POST","/api/compose",body,callback=self.compose_done)
    def clear_composer(self):
        self.pending_auto_speaker=False; self.composer_gloss.clear(); self.composed.clear(); self.voice_text.clear()
        self.composer_meta.setText("Sentence cleared."); self.current_mode="Manual composition"
    def compose_done(self,data,error):
        if error:
            self.pending_auto_speaker=False; self.auto_finalize_requested=False; self.pending_auto_labels=""
            self.composed.setPlainText("Composer error: "+error); return
        self.composer_meta.setText(f"Wording: {data.get('age_style','age')} · Audience: {data.get('age_group','Unknown')} · Source: {data.get('age_source','unknown')}" + (" · neutral fallback" if data.get("age_source")=="unknown" else ""))
        if data.get("supported"):
            self.composed.setPlainText(data.get("sentence", "")); self.voice_text.setPlainText(data.get("sentence", ""))
            automatic=self.auto_finalize_requested
            should_speak=self.pending_auto_speaker and not data.get("partial")
            self.pending_auto_speaker=False
            if should_speak: self.speak()
            if automatic:
                self.auto_finalize_requested=False
                if not data.get("partial"):
                    self.save_sentence()
                    current=self.state.get("prediction")
                    if current: self._request("POST","/api/ack",{"label":current})
                    self.last_added_prediction=current
                    self.glosses.clear(); self.gloss_list.clear(); self.composer_gloss.clear()
                    self.hands_were_detected=False; self.auto_finish_timer.stop()
                    self.statusBar().showMessage("Sentence completed and saved to this computer.",4000)
                else:
                    self.statusBar().showMessage("Partial phrase needs review before it is saved or spoken.",6000)
                self.pending_auto_labels=""
        else:
            self.pending_auto_speaker=False; self.auto_finalize_requested=False; self.pending_auto_labels=""
            self.composed.setPlainText("No supported sentence rule matched these signs. Review or edit the sequence.")
    def save_sentence(self):
        sentence=self.composed.toPlainText().strip()
        if not sentence or sentence.startswith("No supported"): return
        labels=self.pending_auto_labels or " ".join(self.composer_gloss.text().upper().split())
        item={"sentence":sentence,"labels":labels,"at":time.strftime("%Y-%m-%d %H:%M"),
              "mode":self.current_mode,"language":self.recognition_language}
        self.saved_history.insert(0,item); self.saved_history=self.saved_history[:100]; self.persist_history(); self.render_history()
        self.voice_text.setPlainText(sentence); self.statusBar().showMessage("Sentence saved to this computer.",3000)
    @property
    def history_path(self):
        return Path(os.environ.get("LOCALAPPDATA",tempfile.gettempdir()))/"SIGNA"/"history.json"
    def load_history(self):
        self.saved_history=[]
        try:
            parsed=json.loads(self.history_path.read_text(encoding="utf-8"))
            if isinstance(parsed,list): self.saved_history=[x for x in parsed if isinstance(x,dict) and isinstance(x.get("sentence"),str)][:100]
        except (OSError,json.JSONDecodeError): pass
        self.render_history()
    def render_history(self):
        self.history.clear(); self.home_history.clear()
        for item in self.saved_history:
            row=f"{item.get('at','')}   ·   {item.get('mode','Manual composition')}   ·   {item.get('language','Not configured')}\n{item.get('sentence','')}\nSigns: {item.get('labels','')}"
            record=QListWidgetItem(row); record.setData(Qt.UserRole," ".join(str(item.get(key,"")) for key in ("at","mode","language","sentence","labels")).casefold()); self.history.addItem(record)
            self.home_history.addItem(f"{item.get('sentence','')}  ·  {item.get('at','')}")
        self.filter_history()
    def filter_history(self):
        query=self.history_search.text().strip().casefold()
        for i in range(self.history.count()):
            item=self.history.item(i); item.setHidden(bool(query and query not in item.data(Qt.UserRole)))
    def confirm_clear_history(self):
        reply=QMessageBox.question(self,"Clear saved history","Delete all saved SIGNA conversations from this Windows user profile?",
                                   QMessageBox.Yes|QMessageBox.No,QMessageBox.No)
        if reply==QMessageBox.Yes: self.clear_history()
    def test_microphone(self):
        self.go(2); self.record_mic()
    def test_speaker(self):
        self.voice_text.setPlainText("SIGNA speaker test."); self.speak()
    def test_camera(self):
        self.camera_test_result.setText("Testing the configured camera status endpoint once…")
        self._request("GET","/api/settings/camera-test",timeout=5,callback=self.camera_test_done)
    def camera_test_done(self,data,error):
        if error:
            self.camera_test_status="Unavailable · "+error
            self.camera_test_result.setText(self.camera_test_status)
        else:
            self.camera_test_status=data.get("status","Camera test finished")
            if data.get("error"): self.camera_test_status+=" · "+data["error"]
            self.camera_test_result.setText(self.camera_test_status)
        self.home_cards["Camera"].setText(self.camera_test_status)
    def persist_history(self):
        try:
            self.history_path.parent.mkdir(parents=True,exist_ok=True)
            temp=self.history_path.with_suffix(".json.tmp")
            temp.write_text(json.dumps(self.saved_history,ensure_ascii=False,indent=2),encoding="utf-8")
            temp.replace(self.history_path)
        except OSError as exc: self.statusBar().showMessage("Could not save local history: "+str(exc),5000)
    def clear_history(self):
        self.saved_history=[]; self.persist_history(); self.render_history()
    def record_mic(self):
        self.mic_button.setEnabled(False); self.mic_status.setText("Recording 3 seconds from ESP32…")
        self._request("POST","/api/microphone/record",{},timeout=18,callback=self.mic_done)
    def mic_done(self,data,error):
        if error:
            self.mic_button.setEnabled(True)
            self.microphone_status="Unavailable · "+error; self.home_cards["Microphone"].setText(self.microphone_status)
            self.mic_status.setText("Recording failed: "+error); return
        self.microphone_status="Connected · recording received" if data.get("captured") else "Unavailable · recording failed"
        self.home_cards["Microphone"].setText(self.microphone_status)
        self.mic_status.setText(data.get("status","Recording complete; validating WAV…") + (": "+data["message"] if data.get("message") else ""))
        self.speech_note.setText("Transcription: "+data.get("status","unknown")+(" · "+data["message"] if data.get("message") else ""))
        self.wav_worker=WavWorker(); self.wav_worker.received.connect(self.wav_done); self.wav_worker.start()
        if data.get("transcript"): self.speech_text.setPlainText(data["transcript"])
    def wav_done(self,payload,error):
        self.mic_button.setEnabled(True)
        if error:
            self.microphone_status="Invalid audio · "+error; self.home_cards["Microphone"].setText(self.microphone_status)
            self.mic_status.setText("Audio validation failed: "+error); return
        try:
            fd,path=tempfile.mkstemp(prefix="signa-mic-",suffix=".wav"); os.close(fd); Path(path).write_bytes(payload)
            self.audio_path=Path(path); self.mic_play.setEnabled(True)
            self.mic_status.setText(f"Valid 16 kHz mono WAV ready · {len(payload):,} bytes")
        except Exception as exc: self.mic_status.setText("Audio playback setup failed: "+str(exc))
    def download_wav(self):
        if not self.audio_path or not self.audio_path.exists(): return
        dest,_=QFileDialog.getSaveFileName(self,"Save microphone recording","signa-recording.wav","WAV audio (*.wav)")
        if dest: Path(dest).write_bytes(self.audio_path.read_bytes())
    def play_recording(self):
        if not self.audio_path or not self.audio_path.is_file(): return
        try:
            import winsound
            winsound.PlaySound(str(self.audio_path),winsound.SND_FILENAME|winsound.SND_ASYNC)
            self.mic_status.setText("Playing recording through the laptop audio output.")
        except Exception as exc: self.mic_status.setText("Playback failed: "+str(exc))
    def stop_playback(self):
        try:
            import winsound
            winsound.PlaySound(None,0)
        except Exception: pass
    def speaker_base(self):
        ip=self.speaker_ip.text().strip()
        if not ip:
            ip=self.settings_ip.text().strip()
        return "http://"+ip if ip else ""
    def speak(self):
        text=self.voice_text.toPlainText().strip()
        if not text: self.speaker_status.setText("Enter a sentence first."); return
        self.speaker_status.setText("Sending sentence to DFR1154…")
        self.speaker_checks=0
        voice=self.voice_choice.currentData() if self.voice_choice.isEnabled() else None
        self._request("POST","/api/speaker/send",{"base_url":self.speaker_base(),"message":text,
                      "voice_name":voice},timeout=30,callback=self._speaker_done)
    def speak_composed(self): self.voice_text.setPlainText(self.composed.toPlainText()); self.speak()
    def preview_speech(self):
        message=self.voice_text.toPlainText().strip()
        if not message:
            self.voice_preview_status.setText("Enter a sentence first."); return
        self.voice_preview_button.setEnabled(False)
        self.voice_preview_status.setText("Generating laptop speech preview…")
        voice=self.voice_choice.currentData() if self.voice_choice.isEnabled() else None
        worker=SpeechPreviewWorker(message,voice)
        self.speech_preview_worker=worker; self.workers.add(worker)
        worker.received.connect(self.speech_preview_ready)
        worker.finished.connect(lambda w=worker:self.workers.discard(w))
        worker.start()
    def speech_preview_ready(self,payload,error):
        self.voice_preview_button.setEnabled(True)
        if error:
            self.voice_preview_status.setText("Speech preview failed: "+error); return
        try:
            if self.speech_preview_path:
                try: self.speech_preview_path.unlink(missing_ok=True)
                except OSError: pass
            fd,path=tempfile.mkstemp(prefix="signa-voice-preview-",suffix=".wav"); os.close(fd)
            self.speech_preview_path=Path(path); self.speech_preview_path.write_bytes(payload)
            self.stop_playback()
            import winsound
            winsound.PlaySound(str(self.speech_preview_path),winsound.SND_FILENAME|winsound.SND_ASYNC)
            self.voice_preview_status.setText("Playing speech preview through the laptop audio output.")
        except Exception as exc: self.voice_preview_status.setText("Laptop playback failed: "+str(exc))
    def stop_speech_preview(self):
        try:
            import winsound
            winsound.PlaySound(None,0)
            self.voice_preview_status.setText("Laptop audio playback stopped.")
        except Exception as exc: self.voice_preview_status.setText("Could not stop laptop audio: "+str(exc))
    def _speaker_done(self,data,error):
        self.speaker_status.setText(error or data.get("status","Request queued"))
        self.speaker_hardware_status="Request failed · "+error if error else data.get("status","Queued")
        self.home_cards["Speaker"].setText(self.speaker_hardware_status)
        if not error and data and not data.get("duplicate"):
            QTimer.singleShot(700,self.refresh_speaker_status)
    def refresh_speaker_status(self):
        if getattr(self,"speaker_checks",0)>=40: return
        self.speaker_checks+=1
        self._request("GET","/api/speaker/status",callback=self._speaker_status_result)
    def _speaker_status_result(self,data,error):
        if error:
            self.speaker_status.setText("Speaker status unavailable: "+error)
            self.speaker_hardware_status="Not checked · "+error; self.home_cards["Speaker"].setText(self.speaker_hardware_status); return
        status=data.get("status","Status unavailable"); self.speaker_status.setText(status)
        self.speaker_hardware_status=status; self.home_cards["Speaker"].setText(status)
        if any(word in status for word in ("Queued", "Generating", "Sending")):
            QTimer.singleShot(1000,self.refresh_speaker_status)
    def save_camera(self):
        url=self.settings_camera.text().strip() or self.camera_url.text().strip()
        source="webcam" if self.camera_source.currentIndex()==1 else "mjpeg"
        entered_ip=self.settings_ip.text().strip()
        if entered_ip and entered_ip!=getattr(self,"original_ip",""):
            host=self.settings_ip.text().strip()
            parsed=urllib.parse.urlsplit(url) if url else None
            if parsed and parsed.scheme and parsed.hostname:
                netloc=host+(f":{parsed.port}" if parsed.port else "")
                url=urllib.parse.urlunsplit((parsed.scheme,netloc,parsed.path,parsed.query,parsed.fragment))
            elif host:
                url=f"http://{host}/stream"
        self._request("POST","/api/settings/camera",{"stream_url":url,"camera_source":source},callback=self.camera_saved)
    def camera_saved(self,data,error):
        self.settings_info.setText(error or "Camera address saved.")
        if data and data.get("saved"):
            saved_url=data.get("camera_stream_url","")
            self.camera_url.setText(saved_url); self.settings_camera.setText(saved_url)
            parsed=urllib.parse.urlsplit(saved_url) if saved_url else None
            if parsed and parsed.hostname:
                self.settings_ip.setText(parsed.hostname); self.speaker_ip.setText(parsed.hostname); self.original_ip=parsed.hostname
            self.original_camera_url=saved_url; self.statusBar().showMessage("Camera and shared ESP32 address saved.",3000)
    def toggle_theme(self): self.set_theme("Light" if self.theme=="dark" else "Dark")
    def set_theme(self,theme):
        self.theme="light" if str(theme).lower()=="light" else "dark"
        self.preferences.setValue("theme",self.theme)
        self.apply_theme()
    def apply_theme(self):
        theme_file=Path(__file__).resolve().parent/"themes"/(self.theme+".qss")
        try: self.setStyleSheet(theme_file.read_text(encoding="utf-8"))
        except OSError: self.statusBar().showMessage(f"Theme file unavailable: {theme_file}",5000)
        self.theme_button.setText("☾  Dark theme" if self.theme=="light" else "☼  Light theme")
        if hasattr(self,"settings_theme"):
            self.settings_theme.blockSignals(True); self.settings_theme.setCurrentText("Light" if self.theme=="light" else "Dark"); self.settings_theme.blockSignals(False)
    def toggle_sidebar(self):
        self.sidebar_expanded=not self.sidebar_expanded
        self.preferences.setValue("sidebar_expanded",self.sidebar_expanded)
        self.apply_sidebar()
    def apply_sidebar(self):
        self.sidebar.setFixedWidth(238 if self.sidebar_expanded else 76)
        self.sidebar_toggle.setText("Collapse sidebar  ‹" if self.sidebar_expanded else "Expand  ›")
        for i,button in enumerate(self.nav_buttons):
            button.setText(f"{self.nav_icons[i]}   {self.PAGES[i]}" if self.sidebar_expanded else self.nav_icons[i])
            button.setStyleSheet("text-align:left" if self.sidebar_expanded else "text-align:center; padding:11px 3px")
    def _active_threads(self):
        candidates=list(self.workers)
        candidates.extend(getattr(self,name,None) for name in ("state_worker","wav_worker","speech_preview_worker","preview"))
        return [worker for worker in candidates if worker is not None and worker.isRunning()]
    def _begin_close(self):
        if self._active_threads():
            QTimer.singleShot(100,self._begin_close)
            return
        if self.server and self.server.poll() is None and not self._shutdown_requested:
            self._shutdown_requested=True
            worker=ApiWorker("POST","/api/shutdown",{},timeout=5)
            self.workers.add(worker)
            worker.done.connect(self._shutdown_response)
            worker.finished.connect(lambda w=worker:self.workers.discard(w))
            worker.finished.connect(self._wait_for_backend_exit)
            worker.start()
            return
        if self.server and self.server.poll() is None:
            QTimer.singleShot(100,self._wait_for_backend_exit)
            return
        self._finish_close()
    def _shutdown_response(self,data,error):
        if error: self.statusBar().showMessage("Stopping the local SIGNA service…",5000)
    def _wait_for_backend_exit(self):
        if self._backend_exit_deadline<=0:
            self._backend_exit_deadline=time.monotonic()+10
        if not self.server or self.server.poll() is not None:
            self._finish_close(); return
        if time.monotonic()>=self._backend_exit_deadline:
            try:
                if not self._backend_terminate_sent:
                    self.server.terminate(); self._backend_terminate_sent=True
                    self._backend_exit_deadline=time.monotonic()+3
                else:
                    self.server.kill(); self._backend_exit_deadline=time.monotonic()+1
            except OSError: pass
        QTimer.singleShot(100,self._wait_for_backend_exit)
    def _persist_and_release(self):
        self.stop_speech_preview()
        if self.audio_path:
            self.stop_playback()
            try: self.audio_path.unlink(missing_ok=True)
            except OSError: pass
        if self.speech_preview_path:
            try: self.speech_preview_path.unlink(missing_ok=True)
            except OSError: pass
        self.preferences.setValue("window_geometry",self.saveGeometry())
        self.preferences.setValue("theme",self.theme)
        self.preferences.setValue("sidebar_expanded",self.sidebar_expanded)
        self.preferences.sync()
    def _finish_close(self):
        self._persist_and_release()
        self._close_ready=True
        self.close()
    def closeEvent(self,event):
        if self._close_ready:
            event.accept(); return
        if not self._closing_started:
            self._closing_started=True
            if hasattr(self,"refresh"): self.refresh.stop()
            if hasattr(self,"auto_finish_timer"): self.auto_finish_timer.stop()
            if self.preview and self.preview.isRunning(): self.preview.stop()
            self.stop_playback()
        if not self._active_threads() and not (self.server and self.server.poll() is None):
            self._persist_and_release(); self._close_ready=True; event.accept(); return
        event.ignore()
        if not self.isEnabled(): return
        self.setEnabled(False)
        self.statusBar().showMessage("Closing SIGNA after current recording and service cleanup…")
        self._begin_close()


def main():
    global APP
    parser=argparse.ArgumentParser(); parser.add_argument("--application-dir",type=Path,default=APP); parser.add_argument("--project-dir",type=Path,default=DEFAULT_PROJECT); args=parser.parse_args()
    APP=args.application_dir.resolve()
    app=QApplication(sys.argv); app.setApplicationName("SIGNA"); app.setFont(QFont("Segoe UI",10))
    window=SignaWindow(args.project_dir.resolve()); window.show(); sys.exit(app.exec())

if __name__=="__main__": main()
