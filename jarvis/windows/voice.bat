@echo off
rem Talk to JARVIS in Hindi (offline push-to-talk). Needs the voice option of install.bat.
setlocal
pushd "%~dp0..\.." || exit /b 1
".venv-jarvis\Scripts\python.exe" -m jarvis.voice
popd
endlocal
