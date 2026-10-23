@echo off
cd /d "%~dp0"
backend\.venv\Scripts\python.exe scripts\package-release.py
if errorlevel 1 pause
