@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
cd /d "%~dp0"
title iPhone Location Studio

set "PYEXE=.venv\Scripts\python.exe"

if not exist "%PYEXE%" (
    echo [1/3] Creating virtual environment ...
    where py >nul 2>nul
    if not errorlevel 1 (
        py -3 -m venv .venv
    ) else (
        python -m venv .venv
    )
    if not exist "%PYEXE%" (
        echo.
        echo ERROR: Python not found. Install Python 3.10+ from python.org first.
        pause
        exit /b 1
    )
)

"%PYEXE%" -c "import pymobiledevice3" >nul 2>nul
if errorlevel 1 (
    echo [2/3] Installing dependencies, this may take a few minutes ...
    "%PYEXE%" -m pip install --upgrade pip
    "%PYEXE%" -m pip install pymobiledevice3
    if errorlevel 1 (
        echo Retry with Tsinghua mirror ...
        "%PYEXE%" -m pip install pymobiledevice3 -i https://pypi.tuna.tsinghua.edu.cn/simple
    )
    "%PYEXE%" -m pip install pywebview >nul 2>nul
)

echo [3/3] Starting iPhone Location Studio ...
"%PYEXE%" app.py
echo.
echo Exited.
pause
