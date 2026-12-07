@echo off
cd /d "%~dp0..\ml\isl_core"
"C:\Users\asus\Downloads\ISL_Project\.venv311\Scripts\python.exe" "%~dp0..\ml\isl_core\samanvay_dual_isl_v1.py" %*
if errorlevel 1 pause
