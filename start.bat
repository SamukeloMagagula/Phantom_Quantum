@echo off
REM Quantum Breach Labs v4 - host launcher
title Quantum Breach Labs v4

where python >nul 2>nul
if errorlevel 1 (
    echo.
    echo  ERROR: Python is not installed or not on PATH.
    echo  Install Python 3.10+ from python.org and re-run this script.
    echo.
    pause
    exit /b 1
)

echo.
echo Installing dependencies (one-time setup, takes a moment)...
python -m pip install --quiet --disable-pip-version-check flask werkzeug waitress "qrcode[pil]"
if errorlevel 1 (
    echo.
    echo  Pip install failed. Check your internet connection.
    pause
    exit /b 1
)

REM Optional admin password override (login: PhantomSupport)
REM set QB_ADMIN_PASSWORD=QuantumPhysics

python "%~dp0app.py"
pause
