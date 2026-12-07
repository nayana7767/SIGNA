@echo off
setlocal
set "APP=%~dp0..\Application"
set "PROJECT=%SIGNA_PROJECT_DIR%"
if not defined PROJECT set "PROJECT=%USERPROFILE%\OneDrive\Desktop\ISL_Project"
if not exist "%PROJECT%\.venv\Scripts\pythonw.exe" set "PROJECT=%USERPROFILE%\Desktop\ISL_Project"
set "PYTHONW=%PROJECT%\.venv\Scripts\pythonw.exe"
if not exist "%PYTHONW%" (
  echo Could not find SIGNA Python environment:
  echo %PYTHONW%
  echo Check the PROJECT path in this launcher.
  pause
  exit /b 1
)
start "SIGNA Desktop" "%PYTHONW%" "%APP%\web_app\desktop_app.pyw" --application-dir "%APP%" --project-dir "%PROJECT%"
endlocal
