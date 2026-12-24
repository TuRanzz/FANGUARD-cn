@echo off
chcp 65001 >nul 2>nul
title FANGUARD ??? - ????
cd /d "%~dp0"

if not exist "%~dp0import_decks.ps1" (
  echo.
  echo   [X] import_decks.ps1 missing. Please extract the WHOLE folder.
  echo.
  pause
  exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0import_decks.ps1" -Force
echo.
pause
