import json
from pathlib import Path
import sys
import unittest

APP = Path(__file__).resolve().parents[2]
WEB_APP = APP / "web_app"
sys.path.insert(0, str(WEB_APP))
sys.path.insert(0, str(APP))

from run_webapp import (LiveRecognizer, PredictionStabilizer, SETTINGS,
                        available_speech_models, probe_camera_status,
                        capture_is_eligible, current_hand_detected, draw_landmarks)
from dual_isl_v1.pilot import PilotModel
from dual_isl_v1.sentences import compose_english, age_group, adapt_sentence_for_age
from dual_isl_v1.composer_module import compose_sequence


class WebAppModelTests(unittest.TestCase):
    def test_loads_existing_phase2_model_and_labels(self):
        model_path = Path(SETTINGS["model_path"])
        if not model_path.is_absolute():
            model_path = APP / model_path
        model = PilotModel(model_path)
        self.assertEqual(list(model.labels), SETTINGS["model_labels"])

    def test_settings_are_well_formed_and_match_real_labels(self):
        loaded = json.loads((WEB_APP / "settings.json").read_text(encoding="utf-8"))
        model_path = Path(loaded["model_path"])
        if not model_path.is_absolute():
            model_path = APP / model_path
        model = PilotModel(model_path)
        self.assertEqual(tuple(loaded["model_labels"]), model.labels)
        self.assertEqual(loaded["model_path"], SETTINGS["model_path"])
        self.assertEqual(SETTINGS["camera_stream_url"],
                         f"{loaded['camera_stream_scheme']}://{loaded['esp32_ip']}/stream")
        self.assertTrue(__import__("ipaddress").ip_address(loaded["esp32_ip"]).is_private)
        self.assertEqual(loaded["microphone_port"], 82)
        self.assertEqual(loaded["microphone_duration_ms"], 3000)

    def test_camera_save_keeps_esp32_ip_in_the_single_ip_setting(self):
        import tempfile
        import threading
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "web_app").mkdir()
            recognizer = LiveRecognizer.__new__(LiveRecognizer)
            recognizer.application_dir = root
            recognizer.lock = threading.RLock()
            recognizer.settings = dict(SETTINGS)
            result = recognizer.save_camera_stream("http://192.168.0.125/stream", "mjpeg")
            saved = json.loads((root / "web_app" / "settings.json").read_text(encoding="utf-8"))
        self.assertTrue(result["saved"])
        self.assertEqual(saved["esp32_ip"], "192.168.0.125")
        self.assertNotIn("camera_stream_url", saved)
        self.assertEqual(recognizer.settings["camera_stream_url"], "http://192.168.0.125/stream")

    def test_wifi_ip_can_be_updated_while_laptop_webcam_is_selected(self):
        import tempfile
        import threading
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); (root/"web_app").mkdir()
            recognizer=LiveRecognizer.__new__(LiveRecognizer)
            recognizer.application_dir=root; recognizer.lock=threading.RLock(); recognizer.settings=dict(SETTINGS)
            result=recognizer.save_camera_stream("http://192.168.0.126/stream","webcam")
            persisted=json.loads((root/"web_app"/"settings.json").read_text(encoding="utf-8"))
        self.assertTrue(result["saved"])
        self.assertEqual(persisted["esp32_ip"],"192.168.0.126")
        self.assertEqual(persisted["camera_source"],"webcam")

    def test_camera_status_probe_is_one_shot_and_uses_firmware_status_route(self):
        from unittest.mock import Mock, patch
        response=Mock(status_code=200); response.json.return_value={"camera_ready":True,"width":640,"height":480}
        with patch("run_webapp.requests.get",return_value=response) as get:
            result=probe_camera_status("http://192.168.0.105/stream")
        self.assertTrue(result["connected"])
        self.assertEqual(get.call_count,1)
        self.assertEqual(get.call_args.args[0],"http://192.168.0.105/status")
        self.assertEqual(get.call_args.kwargs["timeout"],(1.5,2.5))

    def test_camera_status_probe_reports_no_camera_without_streaming_request(self):
        from unittest.mock import patch
        import requests
        with patch("run_webapp.requests.get",side_effect=requests.Timeout):
            result=probe_camera_status("http://10.0.0.22/stream")
        self.assertFalse(result["connected"])
        self.assertEqual(result["status"],"Camera status request timed out")
        with patch("run_webapp.requests.get") as get:
            public=probe_camera_status("http://8.8.8.8/stream")
        self.assertFalse(public["connected"])
        get.assert_not_called()

    def test_camera_status_route_uses_the_editable_url_parameter_once(self):
        from run_webapp import Handler
        from unittest.mock import patch
        handler = Handler.__new__(Handler)
        handler.path = "/api/settings/camera-test?stream_url=http%3A%2F%2F192.168.0.125%2Fstream"
        handler.recognizer = type("Recognizer", (), {"settings": {"camera_stream_url": ""}})()
        handler._json = lambda status, data: (status, data)
        expected = {"connected": True, "status": "Camera ready", "width": 640, "height": 480}
        with patch("run_webapp.probe_camera_status", return_value=expected) as probe:
            result = handler.do_GET()
        self.assertEqual(result, (200, expected))
        probe.assert_called_once_with("http://192.168.0.125/stream")

    def test_speech_language_options_only_include_valid_local_vosk_models(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)/"web_app"/"speech_models"
            valid=root/"vosk-model-small-en-in-0.4"; (valid/"am").mkdir(parents=True); (valid/"conf").mkdir()
            invalid=root/"vosk-model-small-en-us-0.15"; (invalid/"am").mkdir(parents=True)
            options=available_speech_models(Path(directory),{})
        self.assertEqual(options,[{"language":"en-IN","model_path":"web_app/speech_models/vosk-model-small-en-in-0.4","name":"vosk-model-small-en-in-0.4"}])

    def test_auto_finish_delay_is_present_in_live_state(self):
        import threading
        recognizer = LiveRecognizer.__new__(LiveRecognizer)
        recognizer.lock = threading.RLock()
        recognizer.settings = dict(SETTINGS)
        recognizer.state = {"auto_finish_seconds": SETTINGS["auto_finish_seconds"]}
        recognizer.age = None
        snapshot = recognizer.snapshot()
        self.assertEqual(snapshot["auto_finish_seconds"], 8.0)

    def test_age_duration_is_saved_and_reused_for_next_calibration(self):
        import tempfile
        import threading
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "web_app").mkdir()
            recognizer = LiveRecognizer.__new__(LiveRecognizer)
            recognizer.application_dir = root
            recognizer.lock = threading.RLock()
            recognizer.settings = dict(SETTINGS)
            recognizer.age_config = SimpleNamespace(age_seconds=15.0)
            recognizer.state = {}
            result = recognizer.save_age_duration(10)
            persisted = json.loads((root / "web_app" / "settings.json").read_text(encoding="utf-8"))
        self.assertTrue(result["saved"])
        self.assertEqual(persisted["age_seconds"], 10.0)
        self.assertEqual(recognizer.age_config.age_seconds, 10.0)
        self.assertEqual(recognizer.state["age_seconds"], 10.0)

    def test_age_duration_rejects_values_outside_supported_range(self):
        recognizer = LiveRecognizer.__new__(LiveRecognizer)
        for value in (4, 31, "bad", None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                recognizer.save_age_duration(value)

    def test_ui_only_auto_finishes_complete_sentence_after_hand_release(self):
        html = (WEB_APP / "index.html").read_text(encoding="utf-8")
        self.assertIn("if(currentSentenceComplete&&glosses.length){if(s.hand_landmarks_detected)", html)
        self.assertIn("finishDraft(true)", html)
        self.assertIn("~${Math.round(s.age_estimate)} years", html)
        self.assertIn("routeAudio('b',finishedMessage)", html)
        self.assertNotIn("queueSpeakerSentence(c.sentence)", html)
        self.assertIn('id="speechSource"', html)
        self.assertIn('id="recordDfrMic"', html)
        self.assertIn('id="dfrMicDownload"', html)
        self.assertIn('id="dfrSpeakerTestUrl"', html)
        self.assertIn('id="openDfrSpeakerTest"', html)
        self.assertNotIn('id="dfplayer', html.lower())
        self.assertNotIn('value="dfplayer"', html.lower())
        self.assertNotIn("/api/audio/connect", html.lower())
        self.assertIn("COM7 remains for firmware upload/debug only", html)
        self.assertIn("DFR1154 sentence TTS is paused until the standalone", html)
        self.assertIn('download="signa-dfr1154-recording.wav"', html)
        self.assertIn("button.textContent='Start Recording'", html)
        self.assertIn("if(button.disabled)return;", html)
        self.assertIn('id="dfrSpeechText"', html)
        self.assertIn("/api/microphone/record", html)
        self.assertIn('id="speechOutput"', html)
        self.assertIn('id="ageDuration"', html)
        self.assertIn("/api/settings/age", html)
        self.assertIn('id="diagPerformance"', html)

    def test_standalone_dfr1154_speaker_test_uses_i2s_url_streaming_and_real_board_pins(self):
        sketch = (APP / "Camera_Firmware_SIGNA_SpeakerTest" /
                  "Camera_Firmware_SIGNA_SpeakerTest.ino").read_text(encoding="utf-8")
        self.assertIn('#include <Audio.h>', sketch)
        self.assertIn('audio.setPinout(I2S_BCLK, I2S_LRCLK, I2S_DOUT)', sketch)
        self.assertIn('constexpr uint8_t I2S_BCLK = 45;', sketch)
        self.assertIn('constexpr uint8_t I2S_LRCLK = 46;', sketch)
        self.assertIn('constexpr uint8_t I2S_DOUT = 42;', sketch)
        self.assertIn('audio.connecttohost(url.c_str())', sketch)
        self.assertIn('server.on("/api/audio/stop"', sketch)
        self.assertIn('server.on("/api/audio/volume"', sketch)
        self.assertIn('server.on("/api/audio/status"', sketch)
        self.assertNotIn('esp_camera.h', sketch)

    def test_esp32_recording_has_no_repeating_status_poll(self):
        html = (WEB_APP / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("setInterval(async()=>{try{const state=await getApi('/api/microphone/status')", html)
        self.assertIn("const progressNotice=setTimeout(async()=>", html)

    def test_prediction_stabilization_requires_matching_windows_and_threshold(self):
        stable = PredictionStabilizer(3, 0.25)
        self.assertFalse(stable.observe("HELLO", 0.5))
        self.assertFalse(stable.observe("HELLO", 0.5))
        self.assertTrue(stable.observe("HELLO", 0.5))
        stable.reset()
        self.assertFalse(stable.observe("GO", 0.5))
        self.assertFalse(stable.observe("GO", 0.1))
        self.assertFalse(stable.observe("GO", 0.5))
        stable.reset()
        stable.observe("GO", 0.5)
        stable.observe("HELLO", 0.5)
        self.assertFalse(stable.observe("GO", 0.5))

    def test_low_margin_rejects_and_clears_prior_stable_candidates(self):
        stable = PredictionStabilizer(3, 0.25)
        self.assertFalse(stable.observe("HELLO", 0.5))
        self.assertFalse(stable.observe("HELLO", 0.5))
        self.assertFalse(stable.observe("HELLO", 0.24))
        self.assertTrue(stable.uncertain)
        self.assertFalse(stable.observe("HELLO", 0.5))
        self.assertFalse(stable.observe("HELLO", 0.5))
        self.assertTrue(stable.observe("HELLO", 0.5))
        self.assertFalse(stable.uncertain)

    def test_duplicate_capture_waits_for_release_and_cooldown(self):
        captures = {"HELLO": 10.0}
        self.assertFalse(capture_is_eligible(True, "HELLO", None, 10.5, captures, .75))
        self.assertTrue(capture_is_eligible(True, "HELLO", None, 10.8, captures, .75))
        self.assertFalse(capture_is_eligible(True, "HELLO", "HELLO", 11.0, captures, .75))
        self.assertFalse(capture_is_eligible(False, "HELLO", None, 11.0, captures, .75))

    def test_missing_current_hand_is_rejected_even_when_window_had_prior_landmarks(self):
        import numpy as np
        empty = np.zeros(128, dtype=np.float32)
        left = empty.copy()
        left[0] = 1
        self.assertFalse(current_hand_detected(empty))
        self.assertTrue(current_hand_detected(left))
        self.assertFalse(current_hand_detected(np.zeros(20, dtype=np.float32)))

    def test_landmark_overlay_is_preview_only_and_handles_empty_results(self):
        import numpy as np
        from types import SimpleNamespace
        frame = np.zeros((32, 48, 3), dtype=np.uint8)
        original = frame.copy()
        result = SimpleNamespace(hand_landmarks=[], pose_landmarks=[])
        overlay = draw_landmarks(frame, result, result)
        self.assertTrue(np.array_equal(frame, original))
        self.assertTrue(np.array_equal(overlay, original))

    def test_landmark_overlay_draws_detected_hand_without_mutating_source(self):
        import numpy as np
        from types import SimpleNamespace
        frame = np.zeros((64, 64, 3), dtype=np.uint8)
        original = frame.copy()
        hand = [SimpleNamespace(x=.2 + i * .01, y=.3 + i * .01) for i in range(21)]
        result = SimpleNamespace(hand_landmarks=[hand], pose_landmarks=[])
        overlay = draw_landmarks(frame, result, result)
        self.assertTrue(np.array_equal(frame, original))
        self.assertGreater(int(overlay.sum()), 0)


class SentenceRuleTests(unittest.TestCase):
    def test_documented_sentence_examples(self):
        cases = {
            ("HELLO",): "Hello!",
            ("THANK_YOU",): "Thank you.",
            ("WHERE", "YOU", "GO"): "Where are you going?",
            ("YOU", "WHERE", "GO"): "Where are you going?",
            ("I", "TOMORROW", "SCHOOL", "GO"): "I will go to school tomorrow.",
        }
        for labels, expected in cases.items():
            with self.subTest(labels=labels):
                self.assertEqual(compose_english(list(labels)), expected)

    def test_daily_vocabulary_words_compose_and_are_marked_manual(self):
        from dual_isl_v1.sentences import DAILY_LIFE_GLOSSES
        cases = {
            ("I", "NEED", "WATER"): "I need water.",
            ("I", "NEED", "DOCTOR"): "I need a doctor.",
            ("I", "NEED", "TOILET"): "I need to use the toilet.",
            ("I", "NEED", "SLEEP"): "I need to sleep.",
            ("I", "FEVER"): "I have a fever.",
            ("I", "THIRSTY"): "I am thirsty.",
            ("I", "TIRED"): "I am tired.",
            ("PLEASE", "WAIT"): "Please wait.",
            ("PLEASE", "STOP"): "Please stop.",
            ("WHERE", "BATHROOM"): "Where is the bathroom?",
            ("I", "EMERGENCY"): "I have an emergency.",
            ("I", "GO", "HOME"): "I am going home.",
        }
        self.assertTrue(set(("SLEEP", "DOCTOR", "TOILET", "BATHROOM", "FEVER",
                             "THIRSTY", "TIRED", "PLEASE", "STOP", "WAIT",
                             "HOME", "EMERGENCY")).issubset(DAILY_LIFE_GLOSSES))
        for labels, expected in cases.items():
            with self.subTest(labels=labels):
                self.assertEqual(compose_english(list(labels)), expected)
        # Added tiles are composer/audio words; they are not added to classifier classes.
        self.assertTrue(set(("SLEEP", "DOCTOR", "TOILET", "BATHROOM", "FEVER",
                             "THIRSTY", "TIRED", "PLEASE", "STOP", "WAIT",
                             "HOME", "EMERGENCY")).isdisjoint(SETTINGS["model_labels"]))

    def test_unsupported_sequence_does_not_make_sentence(self):
        self.assertIsNone(compose_english(["GO", "HELLO", "SCHOOL"]))
        self.assertIsNone(compose_english(["I", "NEED"]))

    def test_hospital_route_supported_and_unavailable_public_service_vocabulary_is_not_guessed(self):
        self.assertEqual(compose_english(["I", "GO", "HOSPITAL"]), "I am going to the hospital.")
        for labels in (("I", "GO", "RAILWAY_STATION"),
                       ("I", "NEED", "BANK"),
                       ("HELP", "EMERGENCY")):
            with self.subTest(labels=labels):
                self.assertIsNone(compose_english(list(labels)))

    def test_requested_ambiguous_sequence_stays_unsupported(self):
        self.assertIsNone(compose_english(["GO", "HELLO", "NO", "YOU", "EAT", "FOOD"]))

    def test_adjacent_duplicate_capture_is_tolerated_for_known_rule(self):
        self.assertEqual(compose_english(["HELLO", "HELLO"]), "Hello!")
        self.assertIsNone(compose_english(["NO", "NO", "YOU", "EAT", "FOOD"]))

    def test_age_boundaries_include_teenager_through_nineteen(self):
        self.assertEqual([age_group(x) for x in (0, 12, 13, 19, 20, 59, 60)],
                         ["Child", "Child", "Teenager", "Teenager", "Adult", "Adult", "Senior"])

    def test_manual_age_override_and_neutral_wording(self):
        sentence = "Hello!"
        self.assertEqual([adapt_sentence_for_age(sentence, 35, "age", group)
                          for group in ("Child", "Teenager", "Adult", "Senior")],
                         ["Hi!", "Hello!", "Hello!", "Hi!"])
        self.assertEqual(adapt_sentence_for_age(sentence, 8, "age", "Neutral"), "Hello!")

    def test_age_wording_for_help_question_preserves_explicit_intent(self):
        self.assertEqual(compose_english(["YOU", "NEED", "HELP"]), "Do you need help?")
        expected = ("Do you need help?", "Do you need any help?",
                    "Do you need assistance?", "Would you like some help?")
        actual = tuple(adapt_sentence_for_age("Do you need help?", 40, "age", group)
                       for group in ("Child", "Teenager", "Adult", "Senior"))
        self.assertEqual(actual, expected)

    def test_age_adaptation_preserves_supported_hunger_and_emergency_meaning(self):
        hungry = tuple(adapt_sentence_for_age("I am hungry.", 40, "age", group)
                       for group in ("Child", "Teenager", "Adult", "Senior"))
        self.assertEqual(hungry, ("I'm hungry.", "I'm hungry.",
                                  "I feel hungry.", "I feel hungry."))
        emergency = "I am going to the hospital."
        self.assertEqual({adapt_sentence_for_age(emergency, 40, "age", group)
                          for group in ("Child", "Teenager", "Adult", "Senior", "Neutral")},
                         {emergency})
        self.assertEqual(adapt_sentence_for_age("Do you need help?", 40, "age", "Neutral"),
                         "Do you need help?")

    def test_composer_module_extracts_clear_chunks_and_reports_leftovers(self):
        labels = ["HELLO", "HELP", "EAT", "HELLO", "WHERE", "I", "WHERE", "I",
                  "HELP", "MEDICINE", "PAIN", "I", "MOTHER", "YOU"]
        result = compose_sequence(labels)
        self.assertIsNotNone(result)
        self.assertEqual(result.sentence,
                         "Hello! Help. Hello! Where am I? Help. I feel pain.")
        self.assertEqual(result.unmatched, ("EAT", "MEDICINE", "MOTHER", "YOU"))
        self.assertTrue(result.partial)

    def test_composer_module_preserves_explicit_ambiguous_sequence(self):
        self.assertIsNone(compose_sequence(["GO", "HELLO", "NO", "YOU", "EAT", "FOOD"]))

    def test_backend_compose_reports_manual_and_estimated_audience(self):
        import threading
        from types import SimpleNamespace
        recognizer = LiveRecognizer.__new__(LiveRecognizer)
        recognizer.lock = threading.RLock()
        recognizer.age = SimpleNamespace(age=8, locked=True)
        recognizer.session_age_category = "Child"
        auto = recognizer.compose(["HELLO"])
        manual = recognizer.compose(["HELLO"], audience_override="Adult")
        neutral = recognizer.compose(["HELLO"], audience_override="Neutral")
        noisy = recognizer.compose(
            ["HELLO", "HELP", "EAT", "HELLO", "WHERE", "I", "WHERE", "I",
             "HELP", "MEDICINE", "PAIN", "I", "MOTHER", "YOU"],
            audience_override="Adult")
        self.assertEqual((auto["sentence"], auto["age_group"], auto["age_source"]),
                         ("Hi!", "Child", "estimate"))
        self.assertEqual((manual["sentence"], manual["age_group"], manual["age_source"]),
                         ("Hello!", "Adult", "manual"))
        self.assertEqual((neutral["sentence"], neutral["age_group"]), ("Hello!", "Neutral"))
        self.assertTrue(noisy["partial"])
        self.assertEqual(noisy["unmatched_labels"], ["EAT", "MEDICINE", "MOTHER", "YOU"])
        self.assertIn("I feel pain.", noisy["sentence"])

    def test_backend_reuses_locked_session_category_instead_of_reclassifying(self):
        import threading
        from types import SimpleNamespace
        recognizer = LiveRecognizer.__new__(LiveRecognizer)
        recognizer.lock = threading.RLock()
        recognizer.age = SimpleNamespace(age=8, locked=True)
        recognizer.session_age_category = "Adult"
        composed = recognizer.compose(["HELLO"])
        self.assertEqual((composed["sentence"], composed["age_group"], composed["age_source"]),
                         ("Hello!", "Adult", "estimate"))


if __name__ == "__main__":
    unittest.main()
