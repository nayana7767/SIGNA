@echo off
setlocal
set "APP=%~dp0..\backend"
set "PROJECT=%SIGNA_PROJECT_DIR%"
if not defined PROJECT set "PROJECT=%USERPROFILE%\OneDrive\Desktop\ISL_Project"
if not exist "%PROJECT%\.venv\Scripts\python.exe" set "PROJECT=%USERPROFILE%\Desktop\ISL_Project"
set "PYTHON=%PROJECT%\.venv\Scripts\python.exe"
if not exist "%PYTHON%" (
  echo Could not find SIGNA Python environment:
  echo %PYTHON%
  pause
  exit /b 1
)
"%PYTHON%" -m pip install -r "%~dp0..\desktop\desktop_app\requirements-native.txt"
if errorlevel 1 (
  echo Native desktop dependencies could not be installed.
  pause
  exit /b 1
)
echo SIGNA native desktop dependencies are ready.
pause
endlocal
