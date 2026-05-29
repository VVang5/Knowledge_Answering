#!/bin/bash
cd "$(dirname "$0")" || exit 1

echo "正在停止 8765 端口上的 Knowledge Answering 本地知识库服务..."

PID_FILE=".codex_knowledge/server.pid"
PIDS=""

if [ -f "$PID_FILE" ]; then
  SAVED_PID=$(cat "$PID_FILE")
  if [ -n "$SAVED_PID" ] && kill -0 "$SAVED_PID" 2>/dev/null; then
    PIDS="$SAVED_PID"
  fi
fi

PORT_PIDS=$(lsof -ti tcp:8765 2>/dev/null)
if [ -n "$PORT_PIDS" ]; then
  PIDS=$(printf "%s\n%s\n" "$PIDS" "$PORT_PIDS" | sort -u | sed '/^$/d')
fi

if [ -z "$PIDS" ]; then
  echo "没有发现正在运行的服务。"
else
  kill $PIDS
  echo "已停止: $PIDS"
fi

rm -f "$PID_FILE"
read -r -p "按回车退出..."
