@echo off
setlocal
cd /d "%~dp0"
title FANGUARD 汉化版 - 检查更新

set "PY=C:\Users\Administrator\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if not exist "%PY%" set "PY=python"

"%PY%" -c "import sys" >nul 2>&1
if errorlevel 1 goto nopython

echo.
echo ============================================
echo   FANGUARD 汉化版 - 检查官方更新
echo ============================================
echo.
"%PY%" update.py --apk
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
  echo [失败] 上面是错误信息。网络不通时多试一次即可。
) else (
  echo [完成] dist\index.html、pack\index.html、FANGUARD汉化版.zip、android\FANGUARD-cn.apk 都已更新。
  echo        有新的卡牌/词条缺口时，看 _dev\new_cards_ja.json，补完再跑一次。
)
echo.
pause
exit /b %RC%

:nopython
echo.
echo 找不到 Python，无法重建汉化包。
echo 请先安装 Python 3（安装时勾选 Add python.exe to PATH），或直接找维护者要新包。
echo.
pause
exit /b 1
