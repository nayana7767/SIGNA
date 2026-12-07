@echo off
setlocal
set "APP_DIR=%~dp0.."
for %%I in ("%APP_DIR%") do set "APP_DIR=%%~fI"

if defined SIGNA_PROJECT_DIR set "PROJECT_DIR=%SIGNA_PROJECT_DIR%"
if not defined PROJECT_DIR set "PROJECT_DIR=%USERPROFILE%\OneDrive\Desktop\ISL_Project"
if not exist "%PROJECT_DIR%\.venv\Scripts\python.exe" set "PROJECT_DIR=%USERPROFILE%\Desktop\ISL_Project"
set "PYTHON=%PROJECT_DIR%\.venv\Scripts\python.exe"

if not exist "%PYTHON%" (
  echo SIGNA Python environment was not found at:
  echo   %PYTHON%
  echo Set SIGNA_PROJECT_DIR to the folder containing .venv, hand_landmarker.task, pose_landmarker.task, and MiVOLO.
  pause
  exit /b 1
)
if not exist "%PROJECT_DIR%\hand_landmarker.task" (
  echo MediaPipe hand_landmarker.task is missing from:
  echo   %PROJECT_DIR%
  pause
  exit /b 1
)
if not exist "%PROJECT_DIR%\pose_landmarker.task" (
  echo MediaPipe pose_landmarker.task is missing from:
  echo   %PROJECT_DIR%
  pause
  exit /b 1
)

start "SIGNA Browser Server" "%PYTHON%" -u "%APP_DIR%\web_app\run_webapp.py" --application-dir "%APP_DIR%" --project-dir "%PROJECT_DIR%" --host 127.0.0.1 --port 8765
timeout /t 5 /nobreak >nul
start "" "http://127.0.0.1:8765/"
endlocal
