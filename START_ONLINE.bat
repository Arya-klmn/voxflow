@echo off
setlocal
cd /d "%~dp0"
title VoxFlow 3 - Online speech and translation
set "PY=.venv-online\Scripts\python.exe"
if not exist "%PY%" (
  python -m venv .venv-online
  if not exist "%PY%" py -3.11 -m venv .venv-online
  if not exist "%PY%" py -3.12 -m venv .venv-online
)
if not exist "%PY%" goto fail
if not exist ".venv-online\ready.txt" (
  "%PY%" -m pip install -r requirements-online.txt
  if errorlevel 1 goto fail
  echo ready> .venv-online\ready.txt
)
"%PY%" scripts\start_online.py
if errorlevel 1 goto fail
exit /b 0
:fail
echo Online startup failed. Check the message above.
pause
exit /b 1
