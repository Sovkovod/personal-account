@echo off
rem ASCII-only launcher: cmd reads .bat in the OEM codepage, so Russian
rem text lives inside Python instead of this file.
chcp 65001 >nul
setlocal enabledelayedexpansion
cd /d "%~dp0"

rem UTF-8 for Python, otherwise Russian text dies with cp1251
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

set "PY="
if exist "%~dp0.python\python.exe" set "PY=%~dp0.python\python.exe"
if not defined PY if exist ".vendor\python\python.exe" set "PY=.vendor\python\python.exe"
if not defined PY (
  py -3 --version >nul 2>&1 && set "PY=py -3"
)
if not defined PY (
  python --version >nul 2>&1 && set "PY=python"
)
if not defined PY goto nopython

call %PY% tools\open.py
if errorlevel 1 pause
exit /b 0

:nopython
echo.
echo   Python 3.10+ not found.
echo   Install it from https://www.python.org/downloads/
echo   During setup tick "Add Python to PATH".
echo.
pause
exit /b 1
