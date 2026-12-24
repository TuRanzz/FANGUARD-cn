@echo off
chcp 65001 >nul
title FANGUARD 简体中文版
cd /d "%~dp0"

set "PY=C:\Users\Administrator\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if not exist "%PY%" set "PY=python"

"%PY%" "%~dp0start.py"
if errorlevel 1 pause
