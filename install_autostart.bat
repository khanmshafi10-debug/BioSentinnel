@echo off
REM Makes the DeepFake-Sentinel API start automatically (hidden) every time you log in to Windows,
REM and starts it now. Undo with uninstall_autostart.bat.
cd /d "%~dp0"
set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
> "%STARTUP%\DeepFake-Sentinel API.vbs" echo CreateObject("WScript.Shell").Run """%~dp0start_api_hidden.vbs""", 0, False
echo Installed: "%STARTUP%\DeepFake-Sentinel API.vbs"
wscript.exe "%~dp0start_api_hidden.vbs"
echo The API is starting in the background. Log: %~dp0logs\api_service.log
