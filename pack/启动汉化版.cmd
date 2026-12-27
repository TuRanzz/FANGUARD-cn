@echo off
chcp 65001 >nul 2>nul
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1
title FANGUARD CN
cd /d "%~dp0"

set "PS=powershell"
where powershell >nul 2>nul
if errorlevel 1 set "PS=pwsh"

rem ---- 每次启动写一份日志：工具\logs\启动_时间戳.log；最新一份同时是 工具\logs\log.txt；只保留最近 3 份 ----
set "LOGDIR=%~dp0工具\logs"
if not exist "%LOGDIR%" mkdir "%LOGDIR%" >nul 2>nul
set "TS="
for /f "delims=" %%i in ('%PS% -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss" 2^>nul') do set "TS=%%i"
if not defined TS set "TS=na_%RANDOM%"
set "FG_LOG_DIR=%LOGDIR%"
set "FG_LOG=%LOGDIR%\启动_%TS%.log"
set "FG_LOG_FROM_BOOT="
> "%FG_LOG%" echo ====================================================================
>> "%FG_LOG%" echo [CMD] FANGUARD 汉化版 启动会话开始 date=%DATE% time=%TIME%
>> "%FG_LOG%" echo [CMD] 脚本=%~f0
>> "%FG_LOG%" echo [CMD] 解压目录=%~dp0
>> "%FG_LOG%" echo [CMD] 当前目录=%CD%
>> "%FG_LOG%" echo [CMD] 用户=%USERNAME% 计算机名=%COMPUTERNAME% 架构=%PROCESSOR_ARCHITECTURE% 会话=%SESSIONNAME%
>> "%FG_LOG%" echo [CMD] PowerShell变体=%PS%

if not exist "%~dp0工具\index.html" (
  >> "%FG_LOG%" echo [CMD][ERROR] 找不到 工具\index.html —— 压缩包可能没完整解压，或被杀毒软件隔离/删除
  echo.
  echo   [X] 找不到 工具\index.html
  echo       请把压缩包整个解压出来再运行，不要只复制这一个文件。
  echo.
  pause
  exit /b 1
)
>> "%FG_LOG%" echo [CMD] 检查通过: 工具\index.html 存在

where powershell >nul 2>nul
if errorlevel 1 (
  where pwsh >nul 2>nul
  if errorlevel 1 (
    >> "%FG_LOG%" echo [CMD][ERROR] 找不到 powershell 也找不到 pwsh —— 游戏靠 PowerShell 启动，本机无法继续
    echo.
    echo   [X] 找不到 PowerShell（powershell / pwsh 都没有），无法启动游戏。
    echo.
    pause
    exit /b 1
  )
)

if exist "%~dp0工具\boot.ps1" (
  >> "%FG_LOG%" echo [CMD] 调用 工具\boot.ps1
  set "FG_LOG_FROM_BOOT=1"
  %PS% -NoProfile -ExecutionPolicy Bypass -File "%~dp0工具\boot.ps1"
) else (
  >> "%FG_LOG%" echo [CMD][WARN] 找不到 工具\boot.ps1，改为直接调用 工具\serve.ps1
  %PS% -NoProfile -ExecutionPolicy Bypass -File "%~dp0工具\serve.ps1"
)
set "RC=%ERRORLEVEL%"
>> "%FG_LOG%" echo [CMD] 启动脚本结束 退出码 RC=%RC%
copy /y "%FG_LOG%" "%LOGDIR%\log.txt" >nul 2>nul

rem 42 = 用户在重开菜单里选了 0（退出）
if "%RC%"=="42" exit /b 0

if not "%RC%"=="0" (
  >> "%FG_LOG%" echo [CMD][WARN] 启动脚本非正常退出 RC=%RC%，请看本文件上文 / 日志里的 [ERR] 行
  copy /y "%FG_LOG%" "%LOGDIR%\log.txt" >nul 2>nul
)

echo.
echo   服务已停止。
pause
