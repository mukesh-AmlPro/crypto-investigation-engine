@echo off
rem Start AMLPro JARVIS on this PC only (127.0.0.1) and open it in the browser.
setlocal
pushd "%~dp0..\.." || exit /b 1
if not exist ".venv-jarvis\Scripts\python.exe" (
  echo Run jarvis\windows\install.bat first.
  pause & popd & exit /b 1
)
title AMLPro JARVIS
".venv-jarvis\Scripts\python.exe" -m jarvis --open
popd
endlocal
