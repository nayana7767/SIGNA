# SIGNA

SIGNA is a sign-language-to-speech prototype combining a local Python recognition service, a React/Vite browser interface, a native PySide6 desktop shell, ISL recognition experiments, and ESP32 camera/microphone/speaker firmware.

The project is being reorganised on `restructure/professional-layout`. The migration is structure-only: recognition logic, sentence rules, API routes, models, UI behavior, firmware behavior, and hardware protocols remain unchanged. Existing Windows launchers remain available as compatibility entry points while paths are migrated.

## Quick start

The browser service is the most direct way to exercise the current application:

1. Set `SIGNA_PROJECT_DIR` to the directory containing the local Python environment, `hand_landmarker.task`, `pose_landmarker.task`, and the `MiVOLO` runtime assets.
2. Run the browser launcher in `scripts/` (the original `Application/web_app/Launch_SIGNA_Browser.cmd` remains available during migration).
3. Open `http://127.0.0.1:8765/` for the Python-served application or `http://127.0.0.1:5173/` for the Vite development server.

The native desktop shell is launched through the existing native launcher. Hardware-dependent camera, microphone, speaker, and live-signing behavior requires the physical devices and is not implied by a passing software test.

## Repository map

```text
backend/     Python server and recognition runtime
frontend/    React + Vite source and browser tests
desktop/     PySide6 application and packaging scripts
ml/          ISL runtime, training, models, reports, and manifests
firmware/    ESP32 camera/microphone/speaker sketches
scripts/     Launchers and developer helpers
tests/       Tests grouped by subsystem
assets/      Runtime assets and shipped media
docs/        Architecture, setup, API, hardware, model, and validation notes
archive/     Preserved backups and superseded experiments; nothing is deleted
```

## Model and accuracy statement

The active production model has 19 configured labels and is recorded in [MODELS.md](MODELS.md). The documented held-out isolated-clip result is 47/57 (82.5%, macro F1 0.822) across three unseen signers. Live-camera accuracy has not been measured, so the isolated result is not a live-performance guarantee. The sentence composer uses explicit reviewed rules; it is not a general-purpose ISL translator.

## Documentation

- [Architecture](docs/architecture.md)
- [Setup and development](docs/setup.md)
- [API routes](docs/api.md)
- [Hardware](docs/hardware.md)
- [Model card](docs/model-card.md)
- [Datasets and licenses](docs/datasets-and-licenses.md)
- [Validation history](docs/validation/README.md)
- [Migration map](MIGRATION_MAP.md)

## Verification

Run the subsystem tests with the same interpreter used by the launcher. Some checks require optional packages or Chrome DevTools and some require physical hardware; reports distinguish those conditions from software regressions.
