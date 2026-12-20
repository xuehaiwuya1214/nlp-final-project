@echo off
cd /d "%~dp0"
python -B -X utf8 server.py --port 0 --open --playback showcase
if errorlevel 1 pause
