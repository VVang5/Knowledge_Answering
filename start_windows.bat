@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Knowledge Answering 本地知识库

echo 正在启动 Knowledge Answering 本地知识库...
echo 文档目录: %CD%\Document_Save
echo 访问地址: http://127.0.0.1:8765
echo.

if not exist "app\server.py" (
  echo 启动失败：请确认从 Knowledge_Answering 文件夹内双击 start_windows.bat。
  pause
  exit /b 1
)

for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8765" ^| findstr "LISTENING"') do (
  echo 检测到 8765 端口已有旧服务，正在停止 PID %%a
  taskkill /PID %%a /F >nul 2>nul
)

start "" "http://127.0.0.1:8765"

where py >nul 2>nul
if %ERRORLEVEL%==0 (
  py -3 app\server.py
) else (
  where python >nul 2>nul
  if %ERRORLEVEL%==0 (
    python app\server.py
  ) else (
    echo 未找到 Python。请先安装 Python 3.10 或更高版本，并勾选 Add Python to PATH。
    pause
  )
)
