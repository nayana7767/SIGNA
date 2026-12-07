@echo off
setlocal
set "SIGNA_PROJECT_DIR=%~dp0assets\runtime"
call "%~dp0backend\web_app\Launch_SIGNA_Browser.cmd"
endlocal
