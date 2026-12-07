"""Basic offscreen checks for the SIGNA native desktop interface."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from unittest.mock import Mock, patch
from pathlib import Path
import sys
import tempfile
import time
import unittest

REPO = Path(__file__).resolve().parents[3]
APP = REPO / 'desktop'
sys.path.insert(0, str(APP))

try:
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QPushButton
    from desktop_app.main import SignaWindow
except ImportError as exc:
    QApplication = None
    QPushButton = None
    IMPORT_ERROR = exc
else:
    IMPORT_ERROR = None


@unittest.skipIf(QApplication is None, f"PySide6 unavailable: {IMPORT_ERROR}")
class NativeAppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.settings=QSettings(str(Path(self.temp.name)/"preferences.ini"),QSettings.IniFormat)
        self.window = SignaWindow(Path("."), start_service=False, preferences=self.settings)

    def tearDown(self):
        self.window.close()
        self.app.processEvents()
        self.temp.cleanup()

    def test_all_requested_sections_have_native_pages(self):
        self.assertEqual(self.window.stack.count(), 7)
        self.assertEqual(len(self.window.nav_buttons), 7)
        self.assertEqual(self.window.PAGES[0], "Home")
        self.assertEqual(self.window.PAGES[-1], "Settings")

    def test_navigation_changes_native_page(self):
        self.window.go(4)
        self.assertEqual(self.window.stack.currentIndex(), 4)
        self.assertEqual(self.window.page_title.text(), "Voice Output")
        self.assertTrue(self.window.nav_buttons[4].isChecked())

    def test_light_and_dark_theme_switch(self):
        self.window.set_theme("Light")
        self.assertEqual(self.window.theme, "light")
        self.window.set_theme("Dark")
        self.assertEqual(self.window.theme, "dark")

    def test_theme_and_collapsed_sidebar_preferences_persist(self):
        self.window.set_theme("Light")
        self.window.toggle_sidebar()
        self.settings.sync()
        restored=SignaWindow(Path("."),start_service=False,
            preferences=QSettings(str(Path(self.temp.name)/"preferences.ini"),QSettings.IniFormat))
        self.assertEqual(restored.theme,"light")
        self.assertFalse(restored.sidebar_expanded)
        restored.close()

    def test_sidebar_collapses_to_icon_navigation(self):
        self.window.toggle_sidebar()
        self.assertEqual(self.window.sidebar.width(),76)
        self.assertEqual(self.window.nav_buttons[0].text(),self.window.nav_icons[0])

    def test_voice_output_has_laptop_play_stop_and_dfr1154_controls(self):
        self.assertEqual(self.window.voice_preview_button.text(),"Play on laptop")
        self.assertEqual(self.window.voice_stop_button.text(),"Stop laptop playback")
        self.assertTrue(any("DFR1154" in button.text() for button in self.window.findChildren(QPushButton)))

    def test_native_entry_has_no_embedded_browser_import(self):
        source=(REPO / "desktop" / "desktop_app" / "main.py").read_text(encoding="utf-8")
        self.assertNotIn("QWebEngine", source)
        self.assertNotIn("QtWebEngine", source)
        import importlib.util
        self.assertIsNone(importlib.util.find_spec("PySide6.QtWebEngineWidgets"))

    def test_automatic_complete_sentence_is_saved_and_sign_draft_is_cleared(self):
        self.window.glosses=["WHERE","YOU","GO"]
        self.window.composer_gloss.setText("WHERE YOU GO")
        for label in self.window.glosses: self.window.gloss_list.addItem(label)
        self.window.composed.setPlainText("Where are you going?")
        self.window.current_mode="Sign recognition"
        self.window.pending_auto_labels="WHERE YOU GO"
        self.window.auto_finalize_requested=True
        self.window.pending_auto_speaker=False
        self.window.state={"prediction":"GO"}
        requests=[]
        self.window._request=lambda method,path,body=None,**kwargs: requests.append((method,path,body))
        with patch.dict(os.environ,{"LOCALAPPDATA":self.temp.name}):
            self.window.compose_done({"supported":True,"partial":False,"sentence":"Where are you going?"},"")
        self.assertEqual(self.window.saved_history[0]["labels"],"WHERE YOU GO")
        self.assertEqual(self.window.saved_history[0]["sentence"],"Where are you going?")
        self.assertEqual(self.window.glosses,[])
        self.assertEqual(self.window.gloss_list.count(),0)
        self.assertEqual(self.window.composer_gloss.text(),"")
        self.assertIn(("POST","/api/ack",{"label":"GO"}),requests)

    def test_automatic_partial_sentence_stays_for_signer_review(self):
        self.window.glosses=["HELLO","EAT"]
        self.window.composer_gloss.setText("HELLO EAT")
        self.window.current_mode="Sign recognition"
        self.window.pending_auto_labels="HELLO EAT"
        self.window.auto_finalize_requested=True
        self.window.pending_auto_speaker=False
        self.window._request=Mock()
        self.window.compose_done({"supported":True,"partial":True,"sentence":"Hello!"},"")
        self.assertEqual(self.window.saved_history,[])
        self.assertEqual(self.window.glosses,["HELLO","EAT"])
        self.assertEqual(self.window.composer_gloss.text(),"HELLO EAT")
        self.assertFalse(self.window.auto_finalize_requested)

    def test_close_waits_for_background_work_without_blocking_the_ui(self):
        worker=Mock(); worker.isRunning.return_value=True
        self.window.workers.add(worker)
        started=time.monotonic()
        self.window.close()
        self.assertLess(time.monotonic()-started,.25)
        self.assertFalse(self.window._close_ready)
        worker.isRunning.return_value=False
        time.sleep(.12); self.app.processEvents()
        self.assertTrue(self.window._close_ready)


if __name__ == "__main__":
    unittest.main()
