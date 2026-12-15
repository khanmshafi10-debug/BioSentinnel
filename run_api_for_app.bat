@echo off
REM Starts the DeepFake-Sentinel API for the BioSentinel Flutter app.
REM Listens on all network interfaces (0.0.0.0:8000) so the Android emulator (10.0.2.2:8000)
REM and a real phone on the same Wi-Fi (http://<this PC's IP>:8000) can reach it.
REM Needs the virtual environment from setup_windows.bat and trained weights in .\weights
cd /d "%~dp0"
call .venv\Scripts\activate.bat || (echo .venv not found - run setup_windows.bat first. & exit /b 1)
if not exist weights\visual.pt if not exist weights\pulse.pt if not exist weights\audio.pt (
  echo No trained weights found in .\weights - the API would report "degraded".
  exit /b 1
)
set SENTINEL_WEIGHTS=weights
echo.
echo  App server addresses:
echo    Android emulator : http://10.0.2.2:8000
echo    Flutter web / PC : http://localhost:8000
setlocal enabledelayedexpansion
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /c:"IPv4"') do (
  set "ip=%%a"
  set "ip=!ip: =!"
  echo    Phone on Wi-Fi   : http://!ip!:8000
)
endlocal
echo.
echo  A real phone also needs Windows Firewall to allow port 8000 (run once in an admin prompt):
echo    netsh advfirewall firewall add rule name="DeepFake-Sentinel API" dir=in action=allow protocol=TCP localport=8000 profile=private
echo.
uvicorn api.main:app --host 0.0.0.0 --port 8000
