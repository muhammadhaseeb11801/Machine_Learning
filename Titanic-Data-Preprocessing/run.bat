@echo off
title Titanic Dashboard
cd /d "%~dp0"

py -3 --version >nul 2>&1
if %errorlevel%==0 (
    py -3 app.py
    goto end
)
python --version >nul 2>&1
if %errorlevel%==0 (
    python app.py
    goto end
)
echo Python is not installed.
echo Install it from https://www.python.org/downloads/ and tick "Add Python to PATH".

:end
pause
