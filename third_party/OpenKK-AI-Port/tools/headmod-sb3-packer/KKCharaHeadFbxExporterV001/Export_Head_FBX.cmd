@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Export_Head_FBX.ps1" %*
exit /b %errorlevel%
