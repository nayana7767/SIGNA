# SIGNA Native Desktop Application

## Run the existing browser app

For the current SIGNA web-app work, use the active interface in `backend/web_app/index.html` with `backend/web_app/run_webapp.py`; the native desktop wrapper is a separate app. Double-click `backend/web_app/Launch_SIGNA_Browser.cmd` to start the browser server with the existing `.venv` in `OneDrive\Desktop\ISL_Project` and open `http://127.0.0.1:8765/`. The server console stays open so it can be stopped with Ctrl+C. If your project environment is elsewhere, set `SIGNA_PROJECT_DIR` to the folder containing `.venv`, `hand_landmarker.task`, `pose_landmarker.task`, and `MiVOLO` before launching.

The Wi-Fi stream address remains editable in the browser app. Use **Test connection** for a single status request, or update the address and select **Save & connect**. Age calibration duration can be set in the app and is applied on the next calibration.

SIGNA now has a real Windows desktop interface built with PySide6. It uses native Windows controls and starts the existing Python recognition service locally when needed. It does not open a browser window or embed a website. The original web interface remains available as a backup in web_app/index.html.

## Launch SIGNA

1. If this is the first launch and the native interface dependency is missing, double-click `scripts/Install_SIGNA_Native.cmd` once.
2. Double-click `scripts/launch_signa.bat`. `scripts/Start_SIGNA_Native.cmd` is an equivalent shortcut.
3. In Settings, verify the current ESP32 camera address and run a one-shot camera, microphone, or speaker test as needed.
4. Open Sign Recognition, choose Laptop webcam or Wi-Fi camera, and start recognition.

The launcher uses the existing project environment in OneDrive/Desktop/ISL_Project or Desktop/ISL_Project. If the project has moved, set SIGNA_PROJECT_DIR to the folder containing .venv, hand_landmarker.task, pose_landmarker.task, and the MiVOLO assets before launch. The launcher checks the required desktop and recognition libraries and shows a clear message if the environment is missing.

## Application structure

- desktop/desktop_app/main.py — native PySide6 window, pages, threaded service calls, camera preview, audio playback, preferences, and shutdown.
- desktop/desktop_app/themes/dark.qss and light.qss — persistent dark and light themes.
- desktop/desktop_app/assets/signa.ico — application/window icon.
- desktop/desktop_app/requirements-native.txt — native interface dependencies; it does not include Qt WebEngine.
- launch_signa.bat — double-click launcher that discovers the project environment and starts the native window without a console.
- Install_SIGNA_Native.cmd — one-time installation of the Qt Essentials UI dependency.
- Build_SIGNA_Native.cmd and Run_SIGNA_Packaged.cmd — onedir executable build and companion launcher.
- backend/web_app/run_webapp.py — existing local backend and HTTP API, based on Python's ThreadingHTTPServer.
- backend/web_app/settings.json — camera, model, audio, and recognition settings.
- backend/web_app/index.html and the other existing web files — preserved browser interface.

The desktop UI calls the local service at 127.0.0.1:8765 using worker threads. It reuses the configured model, MediaPipe tasks, age runtime, sentence composer, microphone capture service, and DFR1154 speaker queue. Video frames are not recorded. Closing the app stops the service process that the desktop app started; if it found a service that was already running, it leaves that external service running.

## Included functionality

- Home dashboard with service, camera, microphone, speaker, model, and speech-language states. Hardware is shown as untested until a real test action or capture occurs.
- Sign Recognition with camera selection, a live preview, stabilized sign, raw uncalibrated score margin, hand/pose status, session glosses, start/stop, clear, and finish controls.
- Speech Communication with a single three-second ESP32 recording request, WAV validation, laptop playback, and download. Recording is stored in a temporary file for playback and removed when SIGNA closes.
- Sentence Composer with the existing reviewed sentence rules and age-aware wording when session age information is available. Unsupported or incomplete phrases stay available for correction; the app does not invent a translation.
- Voice Output with independently selectable laptop or DFR1154 destinations for each communication direction. DFR1154 dynamic sentence output is staged behind the standalone I²S hardware test; laptop browser speech remains available.
- Local message history with search and clear controls. Records are stored under %LOCALAPPDATA%/SIGNA/history.json.
- Settings for the current ESP32 IP/stream URL, one-shot hardware checks, optional offline transcription language, theme, and automatic speaking after a completed supported sign phrase.

The camera address is editable in Settings. Saving a new private Wi-Fi stream host updates the shared ESP32 address used by the microphone and speaker pages; no permanent device IP is embedded in the UI. Camera streaming starts only when sign recognition is started. Camera connection testing makes a single status request. Microphone capture is one request per button press, and speaker status checks are bounded to the active playback request.

## Current model and speech limits

The active model is read from backend/web_app/settings.json and currently resolves to ml/training/phase2_daily_life/artifacts/expanded_pilot_model.npz. It contains 19 labels: DRINK, EAT, FATHER, FOOD, GO, HELLO, HELP, I, MEDICINE, MOTHER, NO, PAIN, SCHOOL, THANK_YOU, TOMORROW, WATER, WHERE, YES, and YOU. The original eight-label ml/training/phase2/pilot_model.npz and all existing model files are preserved.

The expanded model's held-out isolated-clip evaluation is 47/57 (82.5%, macro F1 0.822) across three unseen signers. This is not a live-camera accuracy guarantee. The score gap shown in the UI is not a calibrated probability. EAT and MOTHER each scored 1/3 in that small split and need additional signer trials.

The sentence composer uses explicit reviewed rules. It can turn supported sign sequences into English and adjust selected wording using the locked session age category. It is not a general-purpose ISL translator. Partial phrases and unsupported labels remain visible for human correction.

The original ESP32 microphone route uses local Vosk speech recognition. A small English (India) model is now installed in `backend/web_app/speech_models/vosk-model-small-en-in-0.4`; run the service with the project `.venv` so its `vosk` package is available. The computer/browser microphone remains a separate Web Speech Recognition path whose availability depends on the browser/provider. The separate `firmware/speaker_test` sketch streams a known laptop WAV over Wi-Fi to the DFR1154 onboard I²S amplifier. See `firmware/speaker_test/README.md`. Dynamic sentence streaming is not enabled until physical test playback is confirmed.

## Developer checks

Run the project checks using the same Python interpreter that the launcher uses:

- tests/backend/web_app — service, model, sentence, audio, and native UI regressions.
- tests/legacy/application — legacy camera, age, parser, and integration tests.
- tests/ml/dual_isl_v1 — recognition sequence, model, and sentence tests.

The latest detailed results and hardware limitations are recorded in web_app/test_report.md. Tests that need physical camera, microphone, speaker, or display hardware must be repeated on the device; an automated or mocked test is not a hardware demonstration.

## Windows executable status

A Windows onedir package has been built and smoke-tested at ISL_Project/signa-native-build/dist/SIGNA. It includes SIGNA.exe, Run_SIGNA.cmd, the native window resources, and the application icon. Run_SIGNA.cmd starts it with the existing Application folder and project environment so it can reuse the current model, MediaPipe task assets, and age-estimation files. Build_SIGNA_Native.cmd can recreate the package. This is a machine-dependent application package, not a standalone installer: the project assets and Python environment must remain available. A clean-machine installation and physical hardware validation are still required before distributing it.
