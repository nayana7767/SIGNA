@echo off
setlocal
set "APP=%SIGNA_APPLICATION_DIR%"
if not defined APP (echo Set SIGNA_APPLICATION_DIR to the extracted Application folder.& exit /b 1)
set "PROJECT=%SIGNA_PROJECT_DIR%"
if not defined PROJECT set "PROJECT=%USERPROFILE%\OneDrive\Desktop\ISL_Project"
if not exist "%PROJECT%\.venv\Scripts\pythonw.exe" set "PROJECT=%USERPROFILE%\Desktop\ISL_Project"
start "SIGNA" "%~dp0SIGNA.exe" --application-dir "%APP%" --project-dir "%PROJECT%"
endlocal
