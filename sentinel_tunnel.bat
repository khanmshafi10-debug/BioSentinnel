@echo off
REM Keeps the public tunnel for the BioSentinel app running (see tools\tunnel_service.py).
REM Started hidden at login together with the API by start_api_hidden.vbs. Log: logs\tunnel_service.log (crashes: logs\tunnel_console.log)
cd /d "%~dp0"
if not exist logs mkdir logs
:loop
".venv\Scripts\python.exe" tools\tunnel_service.py >>logs\tunnel_console.log 2>&1
ping -n 11 127.0.0.1 >nul
goto loop
