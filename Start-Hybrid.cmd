@echo off
cd /d "%~dp0"
python -B -X utf8 launcher/main.py online --open
if errorlevel 1 pause
