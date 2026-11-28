#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="$ROOT_DIR/.venv/bin/python"
VITE="$ROOT_DIR/app/node_modules/.bin/vite"

if [ ! -x "$PYTHON" ] || [ ! -x "$VITE" ] || [ ! -f "$ROOT_DIR/backend/.env" ]; then
  echo "缺少依赖或本机配置。先在仓库根目录运行 bash scripts/setup.sh。" >&2
  exit 1
fi

cleanup() {
  trap - EXIT INT TERM
  kill "$backend_pid" "$frontend_pid" 2>/dev/null || true
  wait "$backend_pid" "$frontend_pid" 2>/dev/null || true
}

cd "$ROOT_DIR/backend"
FLASK_DEBUG=0 "$PYTHON" simple_server.py &
backend_pid=$!

cd "$ROOT_DIR/app"
"$VITE" &
frontend_pid=$!

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "用户端：http://127.0.0.1:5173（后端：http://127.0.0.1:5000）"
echo "按 Ctrl+C 同时停止两个服务。"

while kill -0 "$backend_pid" 2>/dev/null && kill -0 "$frontend_pid" 2>/dev/null; do
  sleep 1
done

echo "有服务退出；正在停止另一项服务。" >&2
exit 1
