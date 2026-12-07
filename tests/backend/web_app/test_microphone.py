from io import BytesIO
import json
from pathlib import Path
import struct
import sys
import tempfile
import types
import unittest
from unittest.mock import MagicMock, patch
import wave

import requests

WEB_APP = Path(__file__).resolve().parents[3] / 'Application' / 'web_app'
sys.path.insert(0, str(WEB_APP))
from microphone import (ESP32MicrophoneClient, InvalidWavError,
                        MicrophoneConnectionError, MicrophoneHTTPError,
                        MicrophoneService, MicrophoneTimeoutError,
                        SpeechEngineUnavailable, VoskTranscriber, validate_wav)


def make_wav(rate=16000, channels=1, width=2, duration_ms=3000, silent=False):
    frames = int(rate * duration_ms / 1000)
    if width == 1:
        sample = b"\x80" if silent else b"\xa0"
    elif width == 2:
        sample = b"\0\0" if silent else struct.pack("<h", 1200)
    else:
        sample = b"\0" * width if silent else (b"\x01\0\0\0"[:width])
    pcm = sample * channels * frames
    data = BytesIO()
    with wave.open(data, "wb") as output:
        output.setnchannels(channels)
        output.setsampwidth(width)
        output.setframerate(rate)
        output.writeframes(pcm)
    return data.getvalue()


class WavValidationTests(unittest.TestCase):
    def test_accepts_verified_mono_16khz_pcm_wav_and_duration(self):
        info = validate_wav(make_wav(), expected_duration_ms=3000)
        self.assertEqual((info.sample_rate, info.channels, info.bits_per_sample), (16000, 1, 16))
        self.assertEqual(info.duration_ms, 3000)
        self.assertFalse(info.silent)

    def test_rejects_invalid_header(self):
        with self.assertRaisesRegex(InvalidWavError, "RIFF/WAVE"):
            validate_wav(b"x" * 64)

    def test_rejects_empty_and_incomplete_audio(self):
        with self.assertRaises(InvalidWavError):
            validate_wav(b"")
        with self.assertRaisesRegex(InvalidWavError, "no complete audio"):
            validate_wav(make_wav(duration_ms=0))

    def test_rejects_compressed_or_wrong_sample_rate(self):
        with self.assertRaisesRegex(InvalidWavError, "16000 Hz"):
            validate_wav(make_wav(rate=8000))

    def test_rejects_stereo(self):
        with self.assertRaisesRegex(InvalidWavError, "mono"):
            validate_wav(make_wav(channels=2))

    def test_rejects_wrong_bit_depth(self):
        with self.assertRaisesRegex(InvalidWavError, "16-bit"):
            validate_wav(make_wav(width=1))

    def test_rejects_wrong_duration(self):
        with self.assertRaisesRegex(InvalidWavError, "expected about 2000 ms"):
            validate_wav(make_wav(duration_ms=3000), expected_duration_ms=2000)

    def test_detects_digital_silence_without_fabricating_speech(self):
        info = validate_wav(make_wav(silent=True), expected_duration_ms=3000)
        self.assertTrue(info.silent)


class ESP32CaptureTests(unittest.TestCase):
    def setUp(self):
        self.client = ESP32MicrophoneClient("192.168.0.105", 82, 3000, 12)

    def response(self, status=200, payload=None, content_type="audio/wav"):
        result = MagicMock()
        result.status_code = status
        result.headers = {"Content-Type": content_type,
                          "Content-Length": str(len(payload or make_wav()))}
        result.content = payload if payload is not None else make_wav()
        return result

    def test_builds_endpoint_from_configured_ip_and_port(self):
        self.assertEqual(self.client.url,
                         "http://192.168.0.105:82/api/mic/record?duration_ms=3000")

    def test_captures_and_validates_http_wav(self):
        response = self.response()
        with patch("microphone.requests.get", return_value=response) as get:
            audio, info = self.client.capture()
        self.assertEqual(audio[:4], b"RIFF")
        self.assertEqual(info.duration_ms, 3000)
        get.assert_called_once_with(self.client.url, timeout=(2.0, 12.0))
        response.close.assert_called_once()

    def test_reports_connection_failure(self):
        with patch("microphone.requests.get", side_effect=requests.ConnectionError("offline")):
            with self.assertRaises(MicrophoneConnectionError):
                self.client.capture()

    def test_reports_timeout(self):
        with patch("microphone.requests.get", side_effect=requests.Timeout("timed out")):
            with self.assertRaises(MicrophoneTimeoutError):
                self.client.capture()

    def test_rejects_http_error(self):
        with patch("microphone.requests.get", return_value=self.response(status=503)):
            with self.assertRaisesRegex(MicrophoneHTTPError, "HTTP 503"):
                self.client.capture()

    def test_rejects_wrong_content_type_and_invalid_wav_body(self):
        with patch("microphone.requests.get", return_value=self.response(content_type="text/plain")):
            with self.assertRaisesRegex(InvalidWavError, "content type"):
                self.client.capture()
        with patch("microphone.requests.get", return_value=self.response(payload=b"bad" * 100)):
            with self.assertRaises(InvalidWavError):
                self.client.capture()

    def test_rejects_invalid_configuration(self):
        for kwargs in ({"ip": "example.com"}, {"ip": "8.8.8.8"}, {"port": 0},
                       {"duration_ms": 0}, {"timeout_seconds": 2}):
            values = {"ip": "192.168.0.105", "port": 82,
                      "duration_ms": 3000, "timeout_seconds": 12}
            values.update(kwargs)
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                ESP32MicrophoneClient(**values)


class MicrophoneAPIHandlerTests(unittest.TestCase):
    def test_age_duration_route_persists_through_the_recognizer(self):
        from run_webapp import Handler
        body = json.dumps({"age_seconds": 10}).encode()
        handler = Handler.__new__(Handler)
        handler.path = "/api/settings/age"
        handler.headers = {"Content-Length": str(len(body))}
        handler.rfile = BytesIO(body)
        handler.recognizer = MagicMock()
        handler.recognizer.save_age_duration.return_value = {"saved": True, "age_seconds": 10.0}
        handler._json = MagicMock(return_value="saved")
        self.assertEqual(handler.do_POST(), "saved")
        handler.recognizer.save_age_duration.assert_called_once_with(10)
        handler._json.assert_called_once_with(200, {"saved": True, "age_seconds": 10.0})

    def test_speech_preview_generates_audio_only_for_local_desktop_client(self):
        from run_webapp import Handler
        body=json.dumps({"message":"Hello.","voice_name":"Microsoft Zira Desktop"}).encode()
        handler=Handler.__new__(Handler)
        handler.path="/api/speaker/preview.wav"; handler.client_address=("127.0.0.1",5555)
        handler.headers={"Content-Length":str(len(body))}; handler.rfile=BytesIO(body)
        handler.send_response=MagicMock(); handler.send_header=MagicMock()
        handler.end_headers=MagicMock(); handler.wfile=BytesIO(); handler._json=MagicMock()
        with patch("run_webapp.synthesize_wav",return_value=b"RIFF-test") as synth:
            handler.do_POST()
        synth.assert_called_once_with("Hello.","Microsoft Zira Desktop")
        handler.send_response.assert_called_once_with(200)
        handler.send_header.assert_any_call("Content-Type","audio/wav")
        self.assertEqual(handler.wfile.getvalue(),b"RIFF-test")
        handler._json.assert_not_called()

    def test_speech_preview_rejects_nonlocal_clients(self):
        from run_webapp import Handler
        handler=Handler.__new__(Handler)
        handler.path="/api/speaker/preview.wav"; handler.client_address=("192.168.0.22",5555)
        handler.headers={}; handler._json=MagicMock(return_value="denied")
        with patch("run_webapp.synthesize_wav") as synth:
            self.assertEqual(handler.do_POST(),"denied")
        handler._json.assert_called_once_with(403,{"error":"Laptop speech preview is available only to the local desktop app"})
        synth.assert_not_called()

    def test_shutdown_route_is_limited_to_loopback_and_stops_server_cleanly(self):
        from run_webapp import Handler
        from unittest.mock import patch
        handler=Handler.__new__(Handler); handler.path="/api/shutdown"; handler.client_address=("127.0.0.1",5555)
        handler.server=MagicMock(); handler._json=MagicMock()
        with patch("run_webapp.threading.Thread") as thread:
            handler.do_POST()
        handler._json.assert_called_once_with(200,{"shutting_down":True})
        thread.assert_called_once()
        self.assertEqual(thread.call_args.kwargs["target"],handler.server.shutdown)

    def test_shutdown_route_rejects_nonlocal_clients(self):
        from run_webapp import Handler
        from unittest.mock import patch
        handler=Handler.__new__(Handler); handler.path="/api/shutdown"; handler.client_address=("192.168.0.22",5555)
        handler.server=MagicMock(); handler._json=MagicMock()
        with patch("run_webapp.threading.Thread") as thread:
            handler.do_POST()
        handler._json.assert_called_once_with(403,{"error":"Shutdown is available only to a local desktop client"})
        thread.assert_not_called()

    def test_saving_camera_stream_refreshes_microphone_address(self):
        from run_webapp import Handler
        body = json.dumps({"stream_url": "http://192.168.0.125/stream",
                           "camera_source": "mjpeg"}).encode()
        handler = Handler.__new__(Handler)
        handler.path = "/api/settings/camera"
        handler.headers = {"Content-Length": str(len(body))}
        handler.rfile = BytesIO(body)
        handler.recognizer = MagicMock()
        handler.recognizer.settings = {"esp32_ip": "192.168.0.125", "microphone_port": 82,
                                       "microphone_duration_ms": 3000,
                                       "microphone_timeout_seconds": 12}
        handler.recognizer.save_camera_stream.return_value = {"saved": True}
        handler.microphone = MagicMock()
        handler._json = MagicMock(return_value="saved")
        self.assertEqual(handler.do_POST(), "saved")
        handler.microphone.update_settings.assert_called_once_with(handler.recognizer.settings)

    def test_record_and_status_routes_use_microphone_service(self):
        from run_webapp import Handler
        handler = Handler.__new__(Handler)
        handler.recognizer = MagicMock(settings={"esp32_ip": "192.168.0.125"})
        handler.path = "/api/microphone/record"
        handler.headers = {"Content-Length": "2"}
        handler.rfile = BytesIO(b"{}")
        handler.microphone = MagicMock()
        handler.microphone.record.return_value = {"captured": True, "transcribed": False}
        handler._json = MagicMock(return_value="record-response")
        self.assertEqual(handler.do_POST(), "record-response")
        handler._json.assert_called_once_with(200, {"captured": True, "transcribed": False})
        handler.microphone.update_settings.assert_called_once_with(handler.recognizer.settings)

        handler.path = "/api/microphone/status"
        handler.microphone.status.return_value = {"status": "Ready"}
        handler._json.reset_mock(return_value=True)
        handler._json.return_value = "status-response"
        self.assertEqual(handler.do_GET(), "status-response")
        handler._json.assert_called_once_with(200, {"status": "Ready"})
        self.assertEqual(handler.microphone.update_settings.call_count, 2)

    def test_last_wav_route_returns_audio_and_accepts_cache_query(self):
        from run_webapp import Handler
        handler = Handler.__new__(Handler)
        handler.path = "/api/microphone/last.wav?t=123"
        handler.microphone = MagicMock()
        audio = make_wav()
        handler.microphone.last_wav.return_value = audio
        handler.send_response = MagicMock()
        handler.send_header = MagicMock()
        handler.end_headers = MagicMock()
        handler.wfile = BytesIO()
        handler.do_GET()
        handler.send_response.assert_called_once_with(200)
        self.assertEqual(handler.wfile.getvalue(), audio)
        self.assertIn(unittest.mock.call("Content-Type", "audio/wav"), handler.send_header.call_args_list)


class SpeechRecognitionTests(unittest.TestCase):
    def test_record_response_includes_capture_transcription_and_total_latency(self):
        settings = {"esp32_ip": "192.168.0.105", "microphone_port": 82,
                    "microphone_duration_ms": 3000, "microphone_timeout_seconds": 12,
                    "speech_engine": "vosk", "speech_language": "en-IN",
                    "speech_model_path": "missing-model"}
        service = MicrophoneService(settings, ".")
        payload = make_wav()
        info = validate_wav(payload, expected_duration_ms=3000)
        with patch.object(service.client, "capture", return_value=(payload, info)), \
             patch.object(service.transcriber, "transcribe", return_value="I need medicine."):
            result = service.record()
        self.assertEqual(result["transcript"], "I need medicine.")
        self.assertGreaterEqual(result["capture_ms"], 0)
        self.assertGreaterEqual(result["transcription_ms"], 0)
        self.assertGreaterEqual(result["total_ms"], result["capture_ms"])
        self.assertEqual(service.status()["last_total_ms"], result["total_ms"])

    def test_service_tracks_current_esp32_ip_without_restarting(self):
        service = MicrophoneService({"esp32_ip": "192.168.0.105", "microphone_port": 82,
                                     "microphone_duration_ms": 3000,
                                     "microphone_timeout_seconds": 12}, ".")
        service.update_settings({"esp32_ip": "192.168.0.125", "microphone_port": 82,
                                 "microphone_duration_ms": 3000,
                                 "microphone_timeout_seconds": 12})
        self.assertEqual(service.status()["esp32_ip"], "192.168.0.125")
        self.assertEqual(service.client.url,
                         "http://192.168.0.125:82/api/mic/record?duration_ms=3000")

    def test_service_reconfigures_local_transcriber_when_installed_language_changes(self):
        settings={"esp32_ip":"192.168.0.105","microphone_port":82,
                  "microphone_duration_ms":3000,"microphone_timeout_seconds":12,
                  "speech_engine":"vosk","speech_language":"en-IN",
                  "speech_model_path":"web_app/speech_models/vosk-model-small-en-in-0.4"}
        service=MicrophoneService(settings,".")
        original=service.transcriber
        settings.update(speech_language="en-US",
                        speech_model_path="web_app/speech_models/vosk-model-small-en-us-0.15")
        service.update_settings(settings)
        self.assertIsNot(service.transcriber,original)
        self.assertEqual(service.transcriber.language,"en-US")

    def test_vosk_adapter_returns_engine_transcript(self):
        fake = types.ModuleType("vosk")
        fake.SetLogLevel = lambda _level: None
        fake.Model = lambda _path: object()

        class FakeRecognizer:
            def __init__(self, _model, rate):
                self.rate = rate
            def AcceptWaveform(self, pcm):
                self.pcm = pcm
            def FinalResult(self):
                return json.dumps({"text": "please help me"})

        fake.KaldiRecognizer = FakeRecognizer
        with tempfile.TemporaryDirectory() as model_dir:
            with patch.dict(sys.modules, {"vosk": fake}):
                engine = VoskTranscriber("vosk", "en-US", model_dir, ".")
                result = engine.transcribe(validate_wav(make_wav()).pcm_bytes)
        self.assertEqual(result, "please help me")

    def test_missing_vosk_or_model_reports_unavailable(self):
        engine = VoskTranscriber("vosk", "en-US", "missing-model", ".")
        with patch.dict(sys.modules, {"vosk": None}):
            with self.assertRaises(SpeechEngineUnavailable):
                engine.transcribe(b"\x01\0")

    def test_service_keeps_wav_when_speech_engine_is_unavailable(self):
        class FakeClient:
            ip = "192.168.0.105"
            port = 82
            duration_ms = 3000
            def capture(self, progress=None):
                if progress:
                    progress("Recording...")
                audio = make_wav()
                return audio, validate_wav(audio, 3000)

        class MissingEngine:
            def status(self):
                return {"available": False, "reason": "model missing"}
            def transcribe(self, _pcm):
                raise SpeechEngineUnavailable("Vosk model missing")

        service = MicrophoneService({"esp32_ip": "192.168.0.105"}, ".")
        service.client = FakeClient()
        service.transcriber = MissingEngine()
        result = service.record()
        self.assertTrue(result["captured"])
        self.assertFalse(result["transcribed"])
        self.assertEqual(result["status"], "Speech recognition failed")
        self.assertIsNotNone(service.last_wav())
        self.assertIn("last.wav", result["audio_url"])

    def test_service_reports_silence_and_keeps_audio(self):
        class FakeClient:
            ip = "192.168.0.105"
            port = 82
            duration_ms = 3000
            def capture(self, progress=None):
                audio = make_wav(silent=True)
                return audio, validate_wav(audio, 3000)

        class EngineMustNotRun:
            def transcribe(self, _pcm):
                raise AssertionError("silent audio should not reach the speech engine")

        service = MicrophoneService({"esp32_ip": "192.168.0.105"}, ".")
        service.client = FakeClient()
        service.transcriber = EngineMustNotRun()
        result = service.record()
        self.assertEqual(result["status"], "No speech detected")
        self.assertFalse(result["transcribed"])
        self.assertIsNotNone(service.last_wav())

