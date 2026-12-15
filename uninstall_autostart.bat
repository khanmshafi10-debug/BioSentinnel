@echo off
REM Stops the always-on API service and removes it from Windows login.
del "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\DeepFake-Sentinel API.vbs" 2>nul
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'sentinel_service\.bat|uvicorn api\.main:app' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
echo Auto-start removed and the API service stopped.
