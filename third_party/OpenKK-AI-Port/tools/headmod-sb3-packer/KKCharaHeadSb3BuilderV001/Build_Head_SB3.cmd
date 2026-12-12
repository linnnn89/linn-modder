@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_head.ps1" %*
exit /b %errorlevel%
