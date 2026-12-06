@echo off
setlocal
cd /d "%~dp0"
title VoxFlow - Setup
if not defined HF_HUB_DISABLE_XET set "HF_HUB_DISABLE_XET=1"
set "PYTHONUNBUFFERED=1"
set "PY=.venv\Scripts\python.exe"
if exist "%PY%" goto install
 echo Creating a Python virtual environment (no PowerShell activation needed)...
py -3.11 -m venv .venv 2>nul
if exist "%PY%" goto install
py -3.12 -m venv .venv 2>nul
if exist "%PY%" goto install
python -c "import sys; assert (3,10) <= sys.version_info[:2] <= (3,13)" 2>nul
if errorlevel 1 goto nopython
python -m venv .venv
if not exist "%PY%" goto failed
:install
 echo Installing application dependencies...
"%PY%" -m pip install --upgrade pip
if errorlevel 1 goto failed
"%PY%" -m pip install -r requirements.txt
if errorlevel 1 goto failed
 echo Downloading the multilingual Small speech model...
"%PY%" scripts\prepare_models.py --whisper small
if errorlevel 1 goto failed
"%PY%" scripts\init_db.py
if errorlevel 1 goto failed
 echo Ready> .venv\voxflow-ready.txt
 echo Installing translation model. This requires internet and several GB of free disk space.
call "%~dp0ENABLE_TRANSLATION.bat" --automatic
if errorlevel 1 echo Translation setup failed. Speech recognition is installed; retry ENABLE_TRANSLATION.bat later.
 echo Setup complete. Double-click START_VOXFLOW.bat if the app does not open automatically.
exit /b 0
:nopython
 echo Install 64-bit Python 3.11 or 3.12 from python.org, then run this file again.
goto failed
:failed
 echo Setup failed. Check the error above, internet connection and available disk space.
pause
exit /b 1
