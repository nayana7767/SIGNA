@echo off
setlocal
set "SIGNA_APPLICATION_DIR=%~dp0..\Application"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0..\Application\desktop_app\build_native.ps1"
if errorlevel 1 (
  echo SIGNA executable build failed. Review the error shown above.
  pause
  exit /b 1
)
pause
endlocal
