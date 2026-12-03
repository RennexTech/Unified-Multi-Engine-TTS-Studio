@echo off
setlocal
title Underdog Studio Pro - setup
cd /d "%~dp0"

set "VENV=%~dp0.venv"
set "PY=%VENV%\Scripts\python.exe"
set "PYW=%VENV%\Scripts\pythonw.exe"
set "MODEL=%~dp0underdog-woof"

echo.
echo  === Underdog Studio Pro ===
echo.

if not exist "%PY%" (
    echo [1/3] Creating virtual environment...
    py -3.12 -m venv "%VENV%" 2>nul
    if not exist "%PY%" python -m venv "%VENV%"
    if not exist "%PY%" (
        echo Could not create the venv. Is Python installed and on PATH?
        pause
        exit /b 1
    )
)

if not exist "%VENV%\.deps_ok" (
    echo [2/3] Installing packages: numpy, pygame, huggingface_hub...
    "%PY%" -m pip install --upgrade pip
    "%PY%" -m pip install numpy pygame huggingface_hub
    if errorlevel 1 (
        echo Package install failed.
        pause
        exit /b 1
    )
    echo ok> "%VENV%\.deps_ok"
)

if not exist "%MODEL%\.model_ok" (
    echo [3/3] Downloading Underdog Woof ^(about 41 MB^)...
    "%PY%" -c "from huggingface_hub import snapshot_download; snapshot_download('ConwayResearch/Underdog-Woof', local_dir=r'%MODEL%')"
    if errorlevel 1 (
        echo Model download failed.
        pause
        exit /b 1
    )
    echo ok> "%MODEL%\.model_ok"
)

echo.
echo Setup done. Launching...
start "" "%PYW%" "%~dp0underdog_studio_pro.py"
endlocal
exit /b 0
