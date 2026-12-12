@echo off
if defined KK_HEADMOD_PYTHON (
  "%KK_HEADMOD_PYTHON%" "%~dp0head_builder.py" %*
) else (
  python "%~dp0head_builder.py" %*
)
exit /b %errorlevel%
