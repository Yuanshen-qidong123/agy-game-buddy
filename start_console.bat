@echo off
chcp 65001 >nul
title agy-game-buddy · 可视化控制台（关闭窗口即停止）
setlocal
set "PYTHONUTF8=1"
set "PLUGIN_DIR=%~dp0"

set "PY="
if exist "D:\tts\python\python.exe" set "PY=D:\tts\python\python.exe"
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY (
  where py >nul 2>nul && set "PY=py"
)
if not defined PY (
  echo [错误] 没找到 Python。请安装 Python 3（安装时勾选 Add python.exe to PATH）后再试。
  pause
  exit /b 1
)

"%PY%" -c "import PIL" >nul 2>nul
if errorlevel 1 (
  echo [错误] 缺少 Pillow。请先运行:  "%PY%" -m pip install pillow
  pause
  exit /b 1
)

echo 正在启动可视化控制台，稍后会自动打开浏览器：
echo   http://127.0.0.1:9890
echo 关闭这个窗口或按 Ctrl+C 会一并停止截屏守护。
"%PY%" "%PLUGIN_DIR%scripts\console_server.py" %*
echo.
echo 控制台已关闭。
pause
