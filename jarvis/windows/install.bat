@echo off
rem AMLPro JARVIS one-time setup for Windows. Run from anywhere; nothing is sent anywhere.
rem Creates a private Python environment in the repository (.venv-jarvis), installs JARVIS's
rem dependencies, and puts "JARVIS start" and "JARVIS stop" shortcuts on the desktop.
setlocal
set "REPO=%~dp0..\.."
pushd "%REPO%" || exit /b 1
where py >nul 2>nul && (set "PY=py -3") || (set "PY=python")
%PY% --version >nul 2>nul || (
  echo Python 3.11 or newer is needed. Install it from https://www.python.org/downloads/ and tick "Add to PATH".
  popd & exit /b 1
)
if not exist ".venv-jarvis\Scripts\python.exe" %PY% -m venv .venv-jarvis || (popd & exit /b 1)
".venv-jarvis\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv-jarvis\Scripts\python.exe" -m pip install -r jarvis\requirements.txt || (popd & exit /b 1)
set /p NEURAL="Install the natural male Hindi voice (small, needs internet when speaking)? [Y/n] "
if /i not "%NEURAL%"=="n" ".venv-jarvis\Scripts\python.exe" -m pip install "edge-tts>=6.1"
set /p VOICE="Install offline Hindi voice too (about 500 MB)? [y/N] "
if /i "%VOICE%"=="y" ".venv-jarvis\Scripts\python.exe" -m pip install -r jarvis\requirements-voice.txt
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$s=New-Object -ComObject WScript.Shell; $d=[Environment]::GetFolderPath('Desktop');" ^
  "foreach($n in 'start','stop'){ $l=$s.CreateShortcut(\"$d\JARVIS $n.lnk\"); $l.TargetPath=(Resolve-Path ('jarvis\windows\'+$n+'.bat')).Path; $l.WorkingDirectory=(Get-Location).Path; $l.Save() }"
echo.
echo JARVIS is installed. Double-click "JARVIS start" on the desktop.
popd
endlocal
