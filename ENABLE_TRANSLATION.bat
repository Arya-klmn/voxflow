@echo off
setlocal
cd /d "%~dp0"
title VoxFlow - Translation setup
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo Run SETUP_VOXFLOW.bat first.
    goto failed
)
if exist "models\nllb-200-distilled-600M-ct2\model.bin" if exist "models\nllb-200-distilled-600M-ct2\tokenizer.json" if exist "models\nllb-200-distilled-600M-ct2\config.json" goto done
 echo Installing model conversion tools...
"%PY%" -m pip install -r requirements-convert.txt
if errorlevel 1 goto failed
 echo Downloading and converting NLLB-200. Do not close this window.
"%PY%" scripts\prepare_models.py --translation
if errorlevel 1 goto failed
:done
 echo Translation model files are present. Restart VoxFlow to load them.
if /i not "%~1"=="--automatic" pause
exit /b 0
:failed
 echo Translation setup failed. Check the error above. Speech recognition can still work.
if /i not "%~1"=="--automatic" pause
exit /b 1
