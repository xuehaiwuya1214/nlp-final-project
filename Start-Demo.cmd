@echo off
cd /d "%~dp0"
python -B -X utf8 launcher/main.py
if errorlevel 1 pause
