@echo off
REM Installs (or repairs) the Python environment for the DeepFake-Sentinel API in the background.
REM Works on slow or unstable internet: downloads resume, finished steps are skipped. Safe to run again.
REM Progress: logs\setup.log     Needs Git for Windows (bash) and Python 3.11.
cd /d "%~dp0"
set "BASH=%ProgramFiles%\Git\usr\bin\bash.exe"
if not exist "%BASH%" (echo Git Bash not found at "%BASH%". Install Git for Windows. & exit /b 1)
start "DeepFake-Sentinel setup" /min "%BASH%" -lc "cd \"$(cygpath -u '%~dp0')\" && bash tools/install_backend.sh"
echo Setup is running in the background. Watch logs\setup.log - the API starts by itself when it is ready.
