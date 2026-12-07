# SIGNA migration map

This map is the controlled plan for `restructure/professional-layout`. Phase 2a adds documentation and scaffolding only. The paths below are updated as each move is completed and verified.

| Current path | Target path | Reason | Status |
|---|---|---|---|
| `Application/web_app/frontend/` | `frontend/` | one clear React/Vite home | planned |
| `Application/web_app/` | `backend/web_app/` | keep Python service, settings, static assets, and tests together | planned |
| `Application/dual_isl_v1/` | `ml/isl_core/dual_isl_v1/` | group recognition runtime separately from the HTTP service | planned |
| `Application/age_lock.py`, `dfr1154_*.py`, related runtime modules | `ml/isl_core/` | group camera and recognition support code | planned |
| `Application/phase2/`, `phase2_daily_life/` | `ml/training/` and `ml/models/` | separate training code from model artifacts | planned |
| `Application/models/` | `ml/models/` | central model inventory and selection policy | planned |
| `Application/phase3_candidates/` | `Application/phase3_candidates/` | retained because `Application/vocabulary/bootstrap.py` reads it directly; archive only after a separately verified path-contract change | left in place |
| `Application/desktop_app/` | `desktop/` | one clear native application home | planned |
| `Application/Camera_Firmware_SIGNA/` | `firmware/camera_mic_speaker/` | current camera/mic/speaker source | planned |
| `Application/Camera_Firmware_SIGNA_SpeakerTest/` | `firmware/speaker_test/` | isolate the standalone speaker test | planned |
| `Application/Camera_Firmware_SIGNA_Aligned/` | `archive/firmware/Camera_Firmware_SIGNA_Aligned/` | preserve superseded firmware variant | planned |
| `Runtime_Assets/` | `assets/runtime/` | centralize MediaPipe and MiVOLO/YOLO runtime files | planned |
| `Application/tests/`, `tests_dual_v1/`, `web_app/tests/` | `tests/` grouped by area | make test ownership discoverable | planned |
| reports and design notes under root/Application | `docs/` or `archive/` | separate active guidance from historical evidence | planned |
| backups, recovered files, migration evidence | `archive/` | preserve material without mixing it with active source | planned |

## Phase 2b completed

The dated web-app backup, migration screenshots/evidence, recovered scripts, validation output, and root diagnostic logs have been moved under `archive/` with `git mv`. `phase3_candidates` was deliberately not archived because it is an active input to the vocabulary bootstrap script.

## Compatibility contracts

The old launcher names remain available as thin wrappers or retained entry points. The Python service continues to serve the built React output from its expected static location, and all model/runtime paths are updated together with their callers. No model or dataset file is edited or re-saved.
