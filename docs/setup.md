# Setup and development

## Browser service

Use a Python environment containing the backend dependencies and set `SIGNA_PROJECT_DIR` to the directory containing `hand_landmarker.task`, `pose_landmarker.task`, and `MiVOLO`. Start the browser launcher under `scripts/` after migration; the original `Application/web_app/Launch_SIGNA_Browser.cmd` remains the compatibility entry point during the move.

The Python service listens on `http://127.0.0.1:8765/`. The React development server is started from `frontend/` and listens on `http://127.0.0.1:5173/`.

## Native desktop app

The PySide6 application is under `desktop/` after migration. Its launcher starts the same local service and does not embed a browser. Existing `Start_SIGNA_Desktop.cmd`, `Start_SIGNA_Native.cmd`, and `launch_signa.bat` names remain compatibility entry points.

## Verification

Run the backend and legacy Python suites with the project interpreter, then run `npm run build` and the browser behavior scripts from `frontend/`. Optional dependencies and physical devices are called out in the test report rather than silently skipped.
