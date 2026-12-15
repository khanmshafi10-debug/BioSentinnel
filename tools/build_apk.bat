@echo off
REM Builds the signed release APK outside any IDE/agent process tree (Gradle needs a loopback socket).
REM Started by the "BioSentinel APK build" scheduled task. Log: logs\build_apk.log, done marker: logs\build_apk.done
cd /d "%~dp0..\flutter_app"
del /q ..\logs\build_apk.done 2>nul
echo [%date% %time%] build started> ..\logs\build_apk.log
call C:\flutter\bin\flutter.bat build apk --release >> ..\logs\build_apk.log 2>&1
echo exit code %errorlevel%>> ..\logs\build_apk.log
echo done> ..\logs\build_apk.done
