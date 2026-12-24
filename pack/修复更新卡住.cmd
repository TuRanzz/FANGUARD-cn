@echo off
title FANGUARD repair
cd /d "%~dp0"

rem find the extracted "gongju" (tools) folder without typing non-ASCII here
set "TOOL="
for /d %%D in ("%~dp0*") do if exist "%%D\tools\updater\build_zh.py" set "TOOL=%%D"

if not defined TOOL (
  echo.
  echo   [X] cannot find the tools folder ^(tools\updater\build_zh.py^).
  echo       extract the whole zip first, then run this file again.
  echo.
  pause
  exit /b 1
)

set "PS=powershell"
where powershell >nul 2>nul
if errorlevel 1 set "PS=pwsh"

%PS% -NoProfile -ExecutionPolicy Bypass -File "%TOOL%\repair_page.ps1"
echo.
pause
