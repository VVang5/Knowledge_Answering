#!/bin/bash
cd "$(dirname "$0")" || exit 1

echo "正在启动 Knowledge Answering 本地知识库..."
echo "文档目录: $(pwd)/Document_Save"
echo "访问地址: http://127.0.0.1:8765"
echo

if [ ! -f "app/server.py" ] || [ ! -f "app/static/index.html" ]; then
  echo "启动失败：请确认从 Knowledge_Answering 文件夹内双击 start_macos.command。"
  read -r -p "按回车退出..."
  exit 1
fi

STATE_DIR=".codex_knowledge"
PID_FILE="$STATE_DIR/server.pid"
LOG_FILE="$STATE_DIR/server.log"
mkdir -p "$STATE_DIR"

OLD_PIDS=$(lsof -ti tcp:8765 2>/dev/null)
if [ -n "$OLD_PIDS" ]; then
  echo "检测到 8765 端口已有旧服务，正在停止: $OLD_PIDS"
  kill $OLD_PIDS 2>/dev/null
  sleep 1
fi

if command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="python3"
elif command -v python >/dev/null 2>&1; then
  PYTHON_BIN="python"
else
  echo "未找到 Python。请先安装 Python 3.10 或更高版本。"
  read -r -p "按回车退出..."
  exit 1
fi

echo "正在后台启动服务..."
nohup "$PYTHON_BIN" app/server.py >"$LOG_FILE" 2>&1 &
SERVER_PID=$!
echo "$SERVER_PID" >"$PID_FILE"

sleep 1
if kill -0 "$SERVER_PID" 2>/dev/null; then
  echo "本地知识库已在后台启动: http://127.0.0.1:8765"
  echo "进程 PID: $SERVER_PID"
  echo "日志文件: $(pwd)/$LOG_FILE"
  echo "关闭这个终端窗口不会影响服务。需要停止时请双击 stop_macos.command。"
  open "http://127.0.0.1:8765" >/dev/null 2>&1 &
else
  echo "启动失败，请查看日志: $(pwd)/$LOG_FILE"
  rm -f "$PID_FILE"
  read -r -p "按回车退出..."
  exit 1
fi

sleep 2
