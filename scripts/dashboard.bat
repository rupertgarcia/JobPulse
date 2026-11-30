@echo off
rem Double-click to open the Job Pulse dashboard. Put a shortcut to this file on your desktop.
cd /d "%~dp0.."
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m jobpulse dashboard
) else (
    python -m jobpulse dashboard
)
pause
