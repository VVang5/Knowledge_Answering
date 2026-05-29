@echo off
chcp 65001 >nul
title 停止 Knowledge Answering 本地知识库

echo 正在查找 8765 端口上的本地知识库服务...
set FOUND=0
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8765" ^| findstr "LISTENING"') do (
  set FOUND=1
  echo 停止进程 PID %%a
  taskkill /PID %%a /F
)

if "%FOUND%"=="0" (
  echo 没有发现正在运行的服务。
)
pause
