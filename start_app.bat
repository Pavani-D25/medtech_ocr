@echo off
rem Starts the CDSCO PDF OCR app and opens it in the browser. Close this window to stop the app.
cd /d "%~dp0app"
start "" "http://127.0.0.1:8765"
"%~dp0.venv\Scripts\python.exe" -W ignore server.py
pause
