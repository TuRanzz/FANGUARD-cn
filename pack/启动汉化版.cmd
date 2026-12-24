@echo off
chcp 65001 >nul 2>nul
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1
title FANGUARD CN
cd /d "%~dp0"

if not exist "%~dp0工具\index.html" (
  echo.
  echo   [X] 找不到 工具\index.html
  echo       请把压缩包整个解压出来再运行，不要只复制这一个文件。
  echo.
  pause
  exit /b 1
)

set "PS=powershell"
where powershell >nul 2>nul
if errorlevel 1 set "PS=pwsh"

if exist "%~dp0工具\boot.ps1" (
  %PS% -NoProfile -ExecutionPolicy Bypass -File "%~dp0工具\boot.ps1"
) else (
  %PS% -NoProfile -ExecutionPolicy Bypass -File "%~dp0工具\serve.ps1"
)
set "RC=%ERRORLEVEL%"

rem 42 = 用户在重开菜单里选了 0（退出）
if "%RC%"=="42" exit /b 0

echo.
echo   服务已停止。
pause
