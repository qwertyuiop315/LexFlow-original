@echo off
setlocal
set "PYTHON=%~dp0backend\.venv\Scripts\python.exe"
if not exist "%PYTHON%" (
    echo Please run scripts\setup-local-windows.ps1 first.
    pause
    exit /b 1
)
"%PYTHON%" -B -X utf8 "%~dp0scripts\workspace_backup.py" %*
set "RESULT=%ERRORLEVEL%"
if "%~1"=="" pause
exit /b %RESULT%
