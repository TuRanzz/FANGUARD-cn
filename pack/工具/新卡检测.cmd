@echo off
setlocal
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1
cd /d "%~dp0"
title FANGUARD 汉化版 - 新卡检测

set "PY=%~dp0tools\python\python.exe"
if not exist "%PY%" set "PY=python"

"%PY%" -c "import sys" >nul 2>&1
if errorlevel 1 goto nopython

"%PY%" "%~dp0新卡检测.py" %*
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" echo [EXIT] rc=%RC%
pause
exit /b %RC%

:nopython
echo.
echo 未找到 Python（tools\python\python.exe 或系统 python）。
echo 可能被安全软件清理了，重新解压一次整合包再试。
echo.
pause
exit /b 1
