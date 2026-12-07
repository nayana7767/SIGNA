import io
import json
import sys
import tempfile
import time
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

WEB_APP = Path(__file__).resolve().parents[3] / 'Application' / 'web_app'
sys.path.insert(0, str(WEB_APP))

from audio.audio_cache import AudioCache
from audio.dfplayer_controller import DFPlayerController, command_frame


def wav_bytes(seconds=0.05):
    samples = b"\0\0" * int(16000 * seconds)
    stream = io.BytesIO()
    with wave.open(stream, "wb") as wav:
        wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(16000)
        wav.writeframes(samples)
    return stream.getvalue()


class FakeSerial:
    def __init__(self, *args, **kwargs): self.writes = []; self.closed = False
    def reset_input_buffer(self): pass
    def write(self, data): self.writes.append(data); return len(data)
    def close(self): self.closed = True


class DFPlayerProtocolTests(unittest.TestCase):
    def test_packet_has_valid_checksum_and_track_folder_parameter(self):
        packet = command_frame(0x0F, 0x0107)
        self.assertEqual(packet, bytes.fromhex("7E FF 06 0F 00 01 07 FE E4 EF"))
        self.assertEqual((sum(packet[1:7]) + int.from_bytes(packet[7:9], "big")) & 0xFFFF, 0)
        with self.assertRaises(ValueError): command_frame(0x0F, 65536)

    def test_disconnected_playback_fails_clearly(self):
        with self.assertRaisesRegex(RuntimeError, "not connected"):
            DFPlayerController().enqueue([{"id": 1, "word": "test", "duration": 0.1}])

    def test_connect_sends_tf_card_selection(self):
        import types
        fake = FakeSerial()
        serial_module = types.SimpleNamespace(Serial=lambda **kwargs: fake)
        with patch.dict(sys.modules, {"serial": serial_module}), patch("audio.dfplayer_controller.time.sleep"):
            controller = DFPlayerController()
            result = controller.connect("COM9", 9600)
        self.assertTrue(result["connected"])
        self.assertEqual(result["port"], "COM9")
        self.assertEqual(fake.writes[0], command_frame(0x09, 2, True))
        controller.disconnect()
        self.assertTrue(fake.closed)

    def test_esp32_native_usb_port_is_rejected_as_not_a_dfplayer_bridge(self):
        from types import SimpleNamespace
        from serial.tools import list_ports
        with patch.object(list_ports, "comports", return_value=[SimpleNamespace(device="COM7", vid=0x303A, pid=0x1001)]):
            with self.assertRaisesRegex(ValueError, "not a DFPlayer adapter"):
                DFPlayerController().connect("COM7", 9600)

    def test_async_word_queue_uses_folder_track_and_finishes(self):
        controller = DFPlayerController()
        fake = FakeSerial()
        controller._serial = fake
        controller._status["connected"] = True
        with patch("audio.dfplayer_controller.time.sleep"):
            controller.enqueue([{"id": 7, "word": "water", "duration": 0.1}])
            worker = controller._worker
            worker.join(timeout=1)
        self.assertEqual(fake.writes, [command_frame(0x0F, 0x0107)])
        self.assertFalse(controller.status()["acknowledged"])
        self.assertTrue(controller.status()["commands_sent"])
        self.assertEqual(controller.status()["playback"], "idle")

    def test_stop_cancels_remaining_words_and_sends_stop_frame(self):
        controller = DFPlayerController()
        fake = FakeSerial()
        controller._serial = fake
        controller._status["connected"] = True
        entered_sleep = __import__("threading").Event()
        continue_sleep = __import__("threading").Event()
        def blocking_sleep(_seconds):
            entered_sleep.set()
            continue_sleep.wait(1)
        with patch("audio.dfplayer_controller.time.sleep", side_effect=blocking_sleep):
            controller.enqueue([{"id": 1, "word": "one", "duration": 1},
                                {"id": 2, "word": "two", "duration": 1}])
            worker = controller._worker
            self.assertTrue(entered_sleep.wait(1))
            controller.stop()
            continue_sleep.set()
            worker.join(timeout=1)
        self.assertEqual(fake.writes, [command_frame(0x0F, 0x0101), command_frame(0x16)])
        self.assertEqual(controller.status()["status"], "Stop command sent")

    def test_queue_after_stop_is_processed_by_existing_worker(self):
        controller = DFPlayerController()
        fake = FakeSerial()
        controller._serial = fake
        controller._status["connected"] = True
        entered_sleep = __import__("threading").Event()
        continue_sleep = __import__("threading").Event()
        def first_sleep(_seconds):
            entered_sleep.set()
            continue_sleep.wait(1)
        with patch("audio.dfplayer_controller.time.sleep", side_effect=first_sleep):
            controller.enqueue([{"id": 1, "word": "old", "duration": 1}])
            worker = controller._worker
            self.assertTrue(entered_sleep.wait(1))
            controller.stop()
            controller.enqueue([{"id": 2, "word": "new", "duration": 0.1}])
            continue_sleep.set()
            worker.join(timeout=1)
        self.assertEqual(fake.writes, [command_frame(0x0F, 0x0101), command_frame(0x16), command_frame(0x0F, 0x0102)])
        self.assertTrue(controller.status()["commands_sent"])


class AudioCacheTests(unittest.TestCase):
    def test_cache_generates_once_and_zip_has_dfplayer_folder_layout(self):
        with tempfile.TemporaryDirectory() as temp:
            cache = AudioCache(Path(temp))
            with patch("audio.audio_cache.synthesize_wav", return_value=wav_bytes()) as synth:
                first = cache.ensure("I need water", "English Voice")
                second = cache.ensure("WATER", "English Voice")
            self.assertEqual(len(first["created"]), 3)
            self.assertEqual(len(second["created"]), 0)
            self.assertEqual(synth.call_count, 3)
            self.assertEqual([x["id"] for x in first["sequence"]], [1, 2, 3])
            cache.mark_synced()
            self.assertTrue(cache.ensure("water", "English Voice")["ready"])
            import zipfile
            with zipfile.ZipFile(io.BytesIO(cache.build_zip())) as archive:
                names = set(archive.namelist())
                self.assertIn("01/001.wav", names)
                self.assertIn("01/003.wav", names)
                manifest = json.loads(archive.read("audio_manifest.json"))
                self.assertEqual(manifest["tracks"][1]["word"], "need")

    def test_new_words_clear_card_sync_until_pack_is_copied_again(self):
        with tempfile.TemporaryDirectory() as temp, patch("audio.audio_cache.synthesize_wav", return_value=wav_bytes()):
            cache = AudioCache(Path(temp))
            cache.ensure("hello", "Voice")
            cache.mark_synced()
            created = cache.ensure("goodbye", "Voice")
            self.assertEqual(len(created["created"]), 1)
            self.assertFalse(created["ready"])
            self.assertEqual(cache.status()["synced_track_count"], 0)

    def test_invalid_tts_wav_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp, patch("audio.audio_cache.synthesize_wav", return_value=b"bad"):
            with self.assertRaisesRegex(ValueError, "valid WAV"):
                AudioCache(Path(temp)).ensure("hello", "Voice")


if __name__ == "__main__": unittest.main()
