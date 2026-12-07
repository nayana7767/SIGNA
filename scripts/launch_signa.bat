@echo off
setlocal
set "APP=%~dp0..\backend"
set "PROJECT=%SIGNA_PROJECT_DIR%"
if not defined PROJECT set "PROJECT=%USERPROFILE%\OneDrive\Desktop\ISL_Project"
if not exist "%PROJECT%\.venv\Scripts\pythonw.exe" set "PROJECT=%USERPROFILE%\Desktop\ISL_Project"
set "PYTHON=%PROJECT%\.venv\Scripts\python.exe"
set "PYTHONW=%PROJECT%\.venv\Scripts\pythonw.exe"
if not exist "%PYTHONW%" (
  echo SIGNA's Python environment was not found.
  echo Checked: %PROJECT%\.venv\Scripts\pythonw.exe
  echo Set SIGNA_PROJECT_DIR if ISL_Project is in another folder.
  pause
  exit /b 1
)
"%PYTHON%" -c "import PySide6.QtWidgets, requests" >nul 2>&1
if errorlevel 1 (
  echo SIGNA's native desktop dependency is missing.
  echo Double-click Install_SIGNA_Native.cmd, then run this launcher again.
  pause
  exit /b 1
)
"%PYTHON%" -c "import cv2, mediapipe, numpy, torch, ultralytics, transformers, scipy" >nul 2>&1
if errorlevel 1 (
  echo One or more existing SIGNA recognition dependencies are missing from the selected environment.
  echo The AI environment was not changed by the native desktop installer.
  pause
  exit /b 1
)
start "SIGNA" "%PYTHONW%" "%~dp0..\desktop\desktop_app\main.py" --application-dir "%APP%" --project-dir "%PROJECT%"
endlocal
