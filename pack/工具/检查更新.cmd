@echo off
setlocal
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1
cd /d "%~dp0"
title FANGUARD CN - Check update

set "PY=%~dp0tools\python\python.exe"
if not exist "%PY%" set "PY=python"

"%PY%" -c "import sys" >nul 2>&1
if errorlevel 1 goto nopython

echo.
echo ============================================
echo   FANGUARD CN - checking official update
echo ============================================
echo.
"%PY%" "%~dp0tools\updater\update.py"
set "RC=%ERRORLEVEL%"
echo.
if "%RC%"=="0" goto done
echo [FAILED] See the message above. If the network is down, try again later.
goto end
:done
echo [DONE] If it says updated, just run the launcher again.
:end
echo.
pause
exit /b %RC%

:nopython
echo.
echo Python not found (tools\python\python.exe or system python).
echo The package may have been cleaned by antivirus. Re-extract it.
echo.
pause
exit /b 1
