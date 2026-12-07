# SIGNA Project Inventory

## Scope and layout

The task-provided `Application` source tree was recursively inspected. The source remains unchanged. This is a curated portable copy; exclusions are detailed in `BACKUP_MANIFEST.md`.

| Relative path | Purpose |
|---|---|
| `web_app/` | Existing browser frontend (`index.html`), Python HTTP backend (`run_webapp.py`), settings, microphone/speaker services, audio, launchers and web tests. |
| `desktop_app/` | PySide6 desktop shell, themes, icons, build scripts and tests. |
| `dual_isl_v1/` | Shared model loading, landmarks, temporal inference, age runtime, camera integration and sentence composition. |
| `phase2/` | Original manifest, verification/metrics, fetch/extract/train/replay scripts and pilot model. |
| `phase2_daily_life/` | Active 19-label model, settings, training script and metrics. Raw clips and caches excluded. |
| `models/` | Manual model-selection policy, separate 42-label candidate, label/readiness maps, preprocessing/rejection/training configuration and reports. Landmark cache excluded. |
| `phase3_candidates/` | Dated vocabulary inventories, preparation/training/evaluation code, model candidates and reports. Raw data and caches excluded. |
| `vocabulary/` | Vocabulary configuration, manager, coverage reports and tests. |
| `Camera_Firmware_SIGNA*/` | DFR1154 firmware variants and standalone speaker test; copied Wi-Fi values are placeholders. |
| `tests/`, `tests_dual_v1/`, `validation_dual_v1/` | Automated tests and validation evidence. |
| `Runtime_Assets/` | MediaPipe task models and MiVOLO age model/runtime files required by the app. |

## Entry points

- Browser app: `web_app/Launch_SIGNA_Browser.cmd` → `web_app/run_webapp.py` → `web_app/index.html`.
- Package launcher: `../Launch_SIGNA_Backup.cmd` configures `Runtime_Assets` then calls the existing browser launcher.
- Native app: `launch_signa.bat` / `Start_SIGNA_Native.cmd` and `desktop_app/main.py`.
- Phase 2 workflow: `phase2/fetch.py`, `extract.py`, `train.py`, `replay.py`.
- Expanded research pipelines: `phase2_daily_life/` and dated `phase3_candidates/`.

## Models and preprocessing

`models/model_selection.json` selects `phase2_daily_life/artifacts/expanded_pilot_model.npz` as the active production 19-label model. `phase2/pilot_model.npz` is retained as the original 19-label pilot. `models/candidate_expanded/model.npz` is a 42-label research candidate marked not approved; dated training-run model files remain research artifacts. None was changed or retrained.

The frontend calls same-origin JSON endpoints on the Python `ThreadingHTTPServer`. The backend reads `web_app/settings.json`, loads the model via `dual_isl_v1.pilot.PilotModel`, and resolves MediaPipe tasks from the configured project/runtime directory. Frames are sourced from the laptop webcam or configured ESP32 MJPEG stream. Sentence composition/vocabulary handling is separate from classifier labels.

## Hardware, audio, and configuration

- Camera: laptop webcam or DFR1154 private-network MJPEG stream; the ESP32 firmware provides camera endpoints, while inference runs on the laptop.
- Microphone: browser/laptop capture and an optional DFR1154 microphone request are implemented in the web backend.
- Audio output: Windows laptop TTS and optional DFR1154 Wi-Fi speaker flow are implemented in `web_app/speaker_output.py` and the UI. Physical playback is not verified by packaging.
- Firmware: current camera/audio variants are retained. Wi-Fi settings in backup copies are placeholders only.
- Settings: `web_app/settings.json`; copied `esp32_ip` is the example `192.168.1.100`, not the source laptop's address. `web_app/audio_output_settings.json` stores output direction preferences.

## Dependencies and checks

Fresh-install dependency list: `../requirements-portable.txt`. Existing focused files are `requirements-camera.txt`, `web_app/requirements-native.txt`, `web_app/requirements-speech.txt`, `desktop_app/requirements-native.txt`, and candidate-specific inventory requirements. Core packages include NumPy, OpenCV, MediaPipe, Requests; age models use PyTorch, Ultralytics, Transformers, timm, safetensors and Pillow; training uses scikit-learn/threadpoolctl. Speech and native UI dependencies are optional.

Tests are retained under `web_app/tests/`, `tests/`, `tests_dual_v1/`, and `vocabulary/tests/`. No tests, fresh-machine run, or hardware check was run to create this backup. Reports are historical.

## Dataset/research limitation

Raw datasets, signer clips, source archives, extracted frames and landmark caches are excluded. Thus model loading is supported by included weights, but dataset-dependent training/evaluation requires separately obtaining data under its license and access terms. No datasets are included in this backup.

## GitHub discovery

No `.git` directory or remote was found at the supplied source root or its parent project folder; GitHub CLI is not installed. No branch/history/repository could be verified. Nothing was staged or uploaded. Do not create or alter a remote without identifying the intended existing SIGNA repository.
