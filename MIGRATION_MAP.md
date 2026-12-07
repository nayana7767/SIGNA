# SIGNA migration map

This map is the controlled plan for `restructure/professional-layout`. Phase 2a adds documentation and scaffolding only. The paths below are updated as each move is completed and verified.

| Current path | Target path | Reason | Status |
|---|---|---|---|
| `Application/web_app/frontend/` | `frontend/` | one clear React/Vite home | completed; build passed |
| `Application/web_app/` | `backend/web_app/` | keep Python service, settings, static assets, and tests together | completed; backend suite rerun |
| `Application/dual_isl_v1/` | `ml/isl_core/dual_isl_v1/` | group recognition runtime separately from the HTTP service | completed; tests rerun |
| `Application/age_lock.py`, `dfr1154_*.py`, related runtime modules | `ml/isl_core/` | group camera and recognition support code | completed; tests rerun |
| `Application/phase2/`, `phase2_daily_life/` | `ml/training/` and `ml/models/` | separate training code from model artifacts | completed; hashes checked |
| `Application/models/` | `ml/models/` | central model inventory and selection policy | completed; hashes checked |
| `Application/vocabulary/` | `ml/vocabulary/` | keep vocabulary tooling beside its ML inputs | completed; path references updated |
| `Application/phase3_candidates/` | `Application/phase3_candidates/` | retained because `ml/vocabulary/bootstrap.py` reads it directly; archive only after a separately verified path-contract change | left in place |
| `Application/desktop_app/` | `desktop/desktop_app/` | one clear native application home | completed; native suite rerun |
| `Application/Camera_Firmware_SIGNA/` | `firmware/camera_mic_speaker/` | current camera/mic/speaker source | completed |
| `Application/Camera_Firmware_SIGNA_SpeakerTest/` | `firmware/speaker_test/` | isolate the standalone speaker test | completed; web-app path updated |
| `Application/Camera_Firmware_SIGNA_Aligned/` | `archive/firmware/Camera_Firmware_SIGNA_Aligned/` | preserve superseded firmware variant | completed |
| `Runtime_Assets/` | `assets/runtime/` | centralize MediaPipe and MiVOLO/YOLO runtime files | completed; hashes checked |
| `Application/tests/`, `tests_dual_v1/`, `web_app/tests/` | `tests/` grouped by area | make test ownership discoverable | completed; suites rerun |
| reports and design notes under root/Application | `archive/application-docs/` | separate active guidance from historical evidence | completed |
| backups, recovered files, migration evidence | `archive/` | preserve material without mixing it with active source | planned |

## Phase 2b completed

The dated web-app backup, migration screenshots/evidence, recovered scripts, validation output, and root diagnostic logs have been moved under `archive/` with `git mv`. `phase3_candidates` was deliberately not archived because it is an active input to the vocabulary bootstrap script.

## Compatibility contracts

The old launcher names remain available as thin wrappers or retained entry points. The Python service continues to serve the built React output from its expected static location, and all model/runtime paths are updated together with their callers. No model or dataset file is edited or re-saved.
