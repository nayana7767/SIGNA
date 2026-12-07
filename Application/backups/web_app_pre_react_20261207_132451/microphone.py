"""DFR1154 push-to-talk capture and optional offline speech recognition."""
from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
import ipaddress
import json
from pathlib import Path
import threading
import time
import wave

import requests


MAX_AUDIO_BYTES = 1_000_000
SAMPLE_RATE = 16_000
CHANNELS = 1
SAMPLE_WIDTH = 2


class MicrophoneError(RuntimeError):
    status_code = 502
    status = "Microphone request failed"


class MicrophoneConnectionError(MicrophoneError):
    status = "ESP32 connection failed"


class MicrophoneTimeoutError(MicrophoneError):
    status_code = 504
    status = "ESP32 microphone timed out"


class MicrophoneHTTPError(MicrophoneError):
    status = "ESP32 returned an HTTP error"


class InvalidWavError(MicrophoneError):
    status = "Invalid audio received"


class MicrophoneBusyError(MicrophoneError):
    status_code = 409
    status = "A microphone recording is already in progress"


class SpeechEngineUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class WavInfo:
    sample_rate: int
    channels: int
    bits_per_sample: int
    frames: int
    duration_ms: float
    pcm_bytes: bytes
    silent: bool


def validate_wav(payload: bytes, expected_duration_ms: int | None = None) -> WavInfo:
    """Validate PCM WAV structure/format and return its mono PCM samples."""
    if not isinstance(payload, (bytes, bytearray)) or len(payload) < 44:
        raise InvalidWavError("Invalid audio received: WAV response is empty or too short")
    payload = bytes(payload)
    if payload[:4] != b"RIFF" or payload[8:12] != b"WAVE":
        raise InvalidWavError("Invalid audio received: missing RIFF/WAVE header")
    if len(payload) > MAX_AUDIO_BYTES:
        raise InvalidWavError("Invalid audio received: recording exceeds the size limit")
    try:
        with wave.open(BytesIO(payload), "rb") as wav:
            channels = wav.getnchannels()
            rate = wav.getframerate()
            width = wav.getsampwidth()
            frames = wav.getnframes()
            compression = wav.getcomptype()
            pcm = wav.readframes(frames)
    except (wave.Error, EOFError) as exc:
        raise InvalidWavError(f"Invalid audio received: {exc}") from exc
    if compression != "NONE":
        raise InvalidWavError("Invalid audio received: expected uncompressed PCM")
    if channels != CHANNELS:
        raise InvalidWavError(f"Invalid audio received: expected mono, got {channels} channels")
    if rate != SAMPLE_RATE:
        raise InvalidWavError(f"Invalid audio received: expected 16000 Hz, got {rate} Hz")
    if width != SAMPLE_WIDTH:
        raise InvalidWavError(f"Invalid audio received: expected 16-bit audio, got {width * 8}-bit")
    if frames <= 0 or not pcm or len(pcm) != frames * channels * width:
        raise InvalidWavError("Invalid audio received: WAV contains no complete audio samples")
    duration_ms = frames * 1000.0 / rate
    if expected_duration_ms is not None:
        tolerance = max(250.0, expected_duration_ms * 0.1)
        if abs(duration_ms - expected_duration_ms) > tolerance:
            raise InvalidWavError(
                f"Invalid audio received: expected about {expected_duration_ms} ms, got {duration_ms:.0f} ms")
    # Treat digitally silent audio as no speech. Low-volume real recordings are retained.
    silent = not any(pcm)
    return WavInfo(rate, channels, width * 8, frames, duration_ms, pcm, silent)


class ESP32MicrophoneClient:
    def __init__(self, ip: str, port: int = 82, duration_ms: int = 3000,
                 timeout_seconds: float = 12.0):
        try:
            address = ipaddress.ip_address(str(ip).strip())
        except ValueError as exc:
            raise ValueError("ESP32 IP must be a valid IP address") from exc
        if address.version != 4 or not address.is_private:
            raise ValueError("ESP32 IP must be a private IPv4 address on the local network")
        if not (1 <= int(port) <= 65535):
            raise ValueError("Microphone port must be between 1 and 65535")
        if not (500 <= int(duration_ms) <= 10_000):
            raise ValueError("Recording duration must be between 500 and 10000 ms")
        if float(timeout_seconds) <= int(duration_ms) / 1000:
            raise ValueError("HTTP timeout must exceed the recording duration")
        self.ip = str(address)
        self.port = int(port)
        self.duration_ms = int(duration_ms)
        self.timeout_seconds = float(timeout_seconds)
        self.url = f"http://{self.ip}:{self.port}/api/mic/record?duration_ms={self.duration_ms}"

    def capture(self, progress=None) -> tuple[bytes, WavInfo]:
        progress = progress or (lambda _status: None)
        progress("Recording...")
        try:
            response = requests.get(self.url, timeout=(2.0, self.timeout_seconds))
        except requests.Timeout as exc:
            raise MicrophoneTimeoutError("ESP32 microphone recording timed out") from exc
        except requests.ConnectionError as exc:
            raise MicrophoneConnectionError(f"ESP32 connection failed: {exc}") from exc
        except requests.RequestException as exc:
            raise MicrophoneError(f"Microphone request failed: {exc}") from exc
        try:
            if not 200 <= response.status_code < 300:
                raise MicrophoneHTTPError(f"ESP32 microphone returned HTTP {response.status_code}")
            content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if content_type and content_type not in ("audio/wav", "audio/x-wav", "audio/wave",
                                                       "application/wav", "application/octet-stream"):
                raise InvalidWavError(f"Invalid audio received: unexpected content type {content_type}")
            content_length = response.headers.get("Content-Length")
            if content_length and int(content_length) > MAX_AUDIO_BYTES:
                raise InvalidWavError("Invalid audio received: recording exceeds the size limit")
            audio = response.content
        finally:
            response.close()
        info = validate_wav(audio, self.duration_ms)
        return audio, info


class VoskTranscriber:
    """Lazy optional Vosk adapter. Audio stays on the SIGNA computer."""
    def __init__(self, engine: str, language: str, model_path: str | Path,
                 application_dir: str | Path):
        self.engine = str(engine).strip().lower()
        self.language = str(language).strip()
        path = Path(model_path)
        self.model_path = path if path.is_absolute() else Path(application_dir) / path
        self._model = None
        self._lock = threading.Lock()

    def status(self) -> dict:
        if self.engine != "vosk":
            return {"available": False, "engine": self.engine, "language": self.language,
                    "reason": "Speech engine is disabled or unsupported"}
        try:
            import vosk  # noqa: F401
        except ImportError:
            return {"available": False, "engine": "vosk", "language": self.language,
                    "reason": "Vosk is not installed"}
        if not self.model_path.is_dir():
            return {"available": False, "engine": "vosk", "language": self.language,
                    "reason": f"Vosk model folder not found: {self.model_path}"}
        return {"available": True, "engine": "vosk", "language": self.language,
                "model_path": str(self.model_path)}

    def transcribe(self, pcm: bytes) -> str:
        if self.engine != "vosk":
            raise SpeechEngineUnavailable("Speech recognition is disabled or unsupported")
        try:
            import vosk
        except ImportError as exc:
            raise SpeechEngineUnavailable("Speech recognition unavailable: install the optional Vosk dependency") from exc
        if not self.model_path.is_dir():
            raise SpeechEngineUnavailable(
                f"Speech recognition unavailable: Vosk model folder not found at {self.model_path}")
        with self._lock:
            if self._model is None:
                vosk.SetLogLevel(-1)
                self._model = vosk.Model(str(self.model_path))
            recognizer = vosk.KaldiRecognizer(self._model, SAMPLE_RATE)
            recognizer.AcceptWaveform(pcm)
            result = json.loads(recognizer.FinalResult())
        return str(result.get("text", "")).strip()


class MicrophoneService:
    """Coordinates one push-to-talk recording and retains the latest WAV in RAM."""
    def __init__(self, settings: dict, application_dir: str | Path):
        self.settings = dict(settings)
        self.application_dir = Path(application_dir)
        self.client = ESP32MicrophoneClient(
            self.settings.get("esp32_ip", ""),
            self.settings.get("microphone_port", 82),
            self.settings.get("microphone_duration_ms", 3000),
            self.settings.get("microphone_timeout_seconds", 12.0))
        self.transcriber = VoskTranscriber(
            self.settings.get("speech_engine", "vosk"),
            self.settings.get("speech_language", "en-US"),
            self.settings.get("speech_model_path", "web_app/speech_models/vosk-model-small-en-us-0.15"),
            application_dir)
        self._lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._last_wav: bytes | None = None
        self._state = {"status": "Ready", "recording": False,
                       "last_capture_available": False, "last_transcript": "",
                       "last_capture_ms": None, "last_transcription_ms": None,
                       "last_total_ms": None}

    @staticmethod
    def _client_settings(settings: dict) -> tuple:
        return (settings.get("esp32_ip", ""), settings.get("microphone_port", 82),
                settings.get("microphone_duration_ms", 3000),
                settings.get("microphone_timeout_seconds", 12.0))

    def update_settings(self, settings: dict) -> None:
        """Follow the live app's configured ESP32 address without restarting SIGNA."""
        updated = dict(settings)
        next_client = ESP32MicrophoneClient(*self._client_settings(updated))
        with self._state_lock:
            old_speech=(self.settings.get("speech_engine"),self.settings.get("speech_language"),
                        self.settings.get("speech_model_path"))
        new_speech=(updated.get("speech_engine"),updated.get("speech_language"),
                    updated.get("speech_model_path"))
        speech_changed=old_speech!=new_speech
        if speech_changed and not self._lock.acquire(blocking=False):
            raise MicrophoneBusyError("Wait for the current recording to finish before changing its language model")
        try:
            with self._state_lock:
                current = self._client_settings(self.settings)
                if current != self._client_settings(updated):
                    self.client = next_client
                if speech_changed:
                    # Replace the adapter once per settings change, never inside the frame/inference loop.
                    self.transcriber=VoskTranscriber(
                        updated.get("speech_engine","vosk"),updated.get("speech_language","en-US"),
                        updated.get("speech_model_path","web_app/speech_models/vosk-model-small-en-us-0.15"),
                        self.application_dir)
                self.settings = updated
        finally:
            if speech_changed: self._lock.release()

    def _update(self, **values):
        with self._state_lock:
            self._state.update(values)

    def status(self) -> dict:
        with self._state_lock:
            state = dict(self._state)
        state.update({"esp32_ip": self.client.ip, "microphone_port": self.client.port,
                      "duration_ms": self.client.duration_ms,
                      "speech_engine": self.transcriber.status(),
                      "audio_url": "/api/microphone/last.wav" if self._last_wav else None})
        return state

    def last_wav(self) -> bytes | None:
        return self._last_wav

    def record(self) -> dict:
        if not self._lock.acquire(blocking=False):
            raise MicrophoneBusyError("A SIGNA microphone recording is already in progress")
        total_started = time.perf_counter()
        client = self.client
        self._last_wav = None
        self._update(status="Connecting to SIGNA microphone", recording=True,
                     last_capture_available=False, last_transcript="", last_error="",
                     last_capture_ms=None, last_transcription_ms=None, last_total_ms=None)
        try:
            capture_started = time.perf_counter()
            audio, info = client.capture(progress=lambda value: self._update(status=value))
            capture_ms = round((time.perf_counter() - capture_started) * 1000, 1)
            self._last_wav = audio
            self._update(last_capture_available=True, status="Processing audio...")
            audio_url = "/api/microphone/last.wav"
            transcription_started = time.perf_counter()
            if info.silent:
                transcription_ms = 0.0
                result = {"captured": True, "transcribed": False, "transcript": "",
                          "status": "No speech detected", "message": "The recording contains digital silence.",
                          "audio_url": audio_url, "duration_ms": round(info.duration_ms)}
            else:
                try:
                    transcript = self.transcriber.transcribe(info.pcm_bytes)
                except SpeechEngineUnavailable as exc:
                    result = {"captured": True, "transcribed": False, "transcript": "",
                              "status": "Speech recognition failed", "message": str(exc),
                              "audio_url": audio_url, "duration_ms": round(info.duration_ms)}
                except Exception as exc:
                    result = {"captured": True, "transcribed": False, "transcript": "",
                              "status": "Speech recognition failed",
                              "message": f"{type(exc).__name__}: {exc}",
                              "audio_url": audio_url, "duration_ms": round(info.duration_ms)}
                else:
                    if transcript:
                        result = {"captured": True, "transcribed": True, "transcript": transcript,
                                  "status": "Speech recognised", "message": "",
                                  "audio_url": audio_url, "duration_ms": round(info.duration_ms)}
                    else:
                        result = {"captured": True, "transcribed": False, "transcript": "",
                                  "status": "No speech detected", "message": "No words were recognised.",
                                  "audio_url": audio_url, "duration_ms": round(info.duration_ms)}
                finally:
                    transcription_ms = round((time.perf_counter() - transcription_started) * 1000, 1)
            total_ms = round((time.perf_counter() - total_started) * 1000, 1)
            result.update(capture_ms=capture_ms, transcription_ms=transcription_ms, total_ms=total_ms)
            self._update(status=result["status"], recording=False,
                         last_transcript=result["transcript"], last_capture_ms=capture_ms,
                         last_transcription_ms=transcription_ms, last_total_ms=total_ms)
            return result
        except MicrophoneError as exc:
            self._update(status=exc.status, recording=False, last_error=str(exc),
                         last_total_ms=round((time.perf_counter() - total_started) * 1000, 1))
            raise
        finally:
            self._lock.release()

