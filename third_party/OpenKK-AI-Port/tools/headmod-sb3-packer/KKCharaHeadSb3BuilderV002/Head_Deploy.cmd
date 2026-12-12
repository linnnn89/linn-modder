@echo off
if defined KK_HEADMOD_DEPLOY_PYTHON (
  "%KK_HEADMOD_DEPLOY_PYTHON%" "%~dp0head_deploy.py" %*
) else (
  "%~dp0..\..\.venv\Scripts\python.exe" "%~dp0head_deploy.py" %*
)
exit /b %errorlevel%
