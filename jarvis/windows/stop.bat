@echo off
rem Stop AMLPro JARVIS. Uses the private token; nothing else on the PC is touched.
setlocal
pushd "%~dp0..\.." || exit /b 1
if exist ".venv-jarvis\Scripts\python.exe" (".venv-jarvis\Scripts\python.exe" -m jarvis stop) else (python -m jarvis stop)
timeout /t 3 >nul
popd
endlocal
