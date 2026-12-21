@echo off
cd /d "%~dp0"
python -B -X utf8 -m experiments.hybrid.demo --online --open
if errorlevel 1 pause
