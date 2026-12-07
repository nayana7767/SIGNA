import sys
from pathlib import Path
import threading
import unittest
from unittest.mock import patch

WEB_APP = Path(__file__).resolve().parents[3] / 'Application' / 'web_app'
sys.path.insert(0, str(WEB_APP))

from speaker_output import DFR1154Speaker, installed_voices, validate_private_base


class DFR1154SpeakerTests(unittest.TestCase):
    def test_installed_voice_inventory_is_read_from_windows_speech_api(self):
        import subprocess
        result=subprocess.CompletedProcess([],0,stdout=b'{"name":"Microsoft Zira Desktop","language":"en-US"}')
        with patch("speaker_output.os.name","nt"), patch("speaker_output.shutil.which",return_value="pwsh.exe"), \
             patch("speaker_output.subprocess.run",return_value=result) as run:
            voices=installed_voices()
        self.assertEqual(voices,[{"name":"Microsoft Zira Desktop","language":"en-US"}])
        self.assertEqual(run.call_args.kwargs["timeout"],12)

    def test_accepts_private_hotspot_address_and_rejects_public_targets(self):
        self.assertEqual(validate_private_base("http://10.227.42.129"), "http://10.227.42.129:81")
        self.assertEqual(validate_private_base("http://10.0.0.20:80"), "http://10.0.0.20:81")
        with self.assertRaises(ValueError):
            validate_private_base("http://8.8.8.8")

    def test_requires_numeric_local_http_address(self):
        with self.assertRaises(ValueError):
            validate_private_base("https://10.0.0.5")
        with self.assertRaises(ValueError):
            validate_private_base("http://camera.local")

    def test_sender_transmits_generated_wav_and_requires_matching_playback_ack(self):
        sender = DFR1154Speaker()
        completed = threading.Event()

        class Response:
            def raise_for_status(self):
                pass

            def json(self):
                return {"ok": True, "message_id": "trial-1"}

        def post(url, data, headers, **kwargs):
            self.assertEqual(url, "http://10.0.0.20:81/api/speaker/wav")
            self.assertEqual(data, b"test-wav")
            self.assertEqual(headers["X-SIGNA-Message-Id"], "trial-1")
            completed.set()
            return Response()

        with patch("speaker_output.synthesize_wav", return_value=b"test-wav") as synth, \
             patch("speaker_output.requests.put", side_effect=post):
            state = sender.enqueue("http://10.0.0.20", "Hello.", "trial-1",voice_name="Microsoft Zira Desktop")
            self.assertEqual(state["status"], "Queued for DFR1154 speaker")
            self.assertTrue(completed.wait(3))
            synth.assert_called_once_with("Hello.","Microsoft Zira Desktop")
            self.assertEqual(sender.status()["status"], "Played through DFR1154 speaker")
            self.assertTrue(sender.status()["acknowledged"])
            duplicate = sender.enqueue("http://10.0.0.20", "Hello.", "trial-1")
            self.assertTrue(duplicate["duplicate"])

    def test_sender_retries_transient_connect_timeout_once_with_same_message_id(self):
        import requests
        sender = DFR1154Speaker()
        completed = threading.Event()
        class Response:
            def raise_for_status(self): pass
            def json(self): return {"ok": True, "message_id": "retry-1"}
        attempts = []
        def post(url, data, headers, **kwargs):
            attempts.append(headers["X-SIGNA-Message-Id"])
            if len(attempts) == 1: raise requests.ConnectTimeout("transient network stall")
            return Response()
        with patch("speaker_output.synthesize_wav", return_value=b"test-wav"), \
             patch("speaker_output.requests.put", side_effect=post), \
             patch("speaker_output.time.sleep"):
            sender.enqueue("http://10.0.0.20", "Repeat test.", "retry-1")
            deadline = __import__("time").monotonic() + 3
            while __import__("time").monotonic() < deadline:
                if sender.status().get("acknowledged"):
                    completed.set(); break
                completed.wait(0.02)
        self.assertTrue(completed.is_set())
        self.assertEqual(attempts, ["retry-1", "retry-1"])
        self.assertTrue(sender.status()["acknowledged"])


if __name__ == "__main__":
    unittest.main()
