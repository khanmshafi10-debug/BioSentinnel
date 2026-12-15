@echo off
REM Keeps the DeepFake-Sentinel API running for the BioSentinel app ("always active").
REM - If the API already answers on port 8000, it just checks again every 30 s.
REM - If .venv is not ready yet (setup still running), it waits and retries.
REM - If the API stops or crashes, it is restarted after 5 s.
REM Output goes to logs\api_service.log. Started hidden at login by install_autostart.bat.
cd /d "%~dp0"
if not exist logs mkdir logs
set SENTINEL_WEIGHTS=weights
set PYTHONUNBUFFERED=1

:loop
REM tools\install_backend.sh creates this flag while it replaces PyTorch (files must not be in use).
if exist logs\api_pause.flag (
  ping -n 6 127.0.0.1 >nul
  goto loop
)
curl.exe -s -m 3 -o nul http://127.0.0.1:8000/health && (
  ping -n 31 127.0.0.1 >nul
  goto loop
)
if not exist ".venv\Lib\site-packages\uvicorn\__init__.py" (
  echo [%date% %time%] .venv not ready yet - setup_windows.bat still running or not run. Retrying in 30 s.>>logs\api_service.log
  ping -n 31 127.0.0.1 >nul
  goto loop
)
echo [%date% %time%] starting API on 0.0.0.0:8000>>logs\api_service.log
".venv\Scripts\python.exe" -m uvicorn api.main:app --host 0.0.0.0 --port 8000 >>logs\api_service.log 2>&1
echo [%date% %time%] API stopped (exit code %errorlevel%), restarting in 5 s>>logs\api_service.log
ping -n 6 127.0.0.1 >nul
goto loop
