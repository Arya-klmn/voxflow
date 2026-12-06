@echo off
setlocal
cd /d "%~dp0"
title VoxFlow - Local server
set "VOXFLOW_PROVIDER=local"
set "WHISPER_MODEL=small"
set "WHISPER_MODELS=small"
set "WHISPER_DEVICE=cpu"
set "WHISPER_COMPUTE=int8"
set "PRELOAD_MODELS=true"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo First-time setup is required. Starting setup now...
    call "%~dp0SETUP_VOXFLOW.bat"
    if errorlevel 1 goto failed
)
if not exist "models\whisper-small\model.bin" (
    call "%~dp0SETUP_VOXFLOW.bat"
    if errorlevel 1 goto failed
)
if not exist ".venv\voxflow-ready.txt" (
    call "%~dp0SETUP_VOXFLOW.bat"
    if errorlevel 1 goto failed
)
echo Starting VoxFlow at http://127.0.0.1:8000
 echo Keep this window open. Press Ctrl+C to stop the server.
start "VoxFlow browser" /b "%PY%" scripts\open_browser.py
"%PY%" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
if errorlevel 1 goto failed
exit /b 0
:failed
echo.
echo VoxFlow could not start. Read the error above. Run SETUP_VOXFLOW.bat to repair dependencies.
pause
exit /b 1
