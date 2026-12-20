@echo off
chcp 65001 >nul
title agy-game-buddy · 实时模式（每 8 秒自动截图，Ctrl+C 退出）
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

echo 使用 Python: %PY%
echo 实时模式已启动：每 8 秒自动截图，画面几乎没变时会跳过；Ctrl+C 或关闭本窗口退出。
"%PY%" "%PLUGIN_DIR%scripts\peek_daemon.py" --mode auto --interval 8
echo.
echo 截屏守护已停止。
pause
