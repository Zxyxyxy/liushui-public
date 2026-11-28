#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="$ROOT_DIR/.venv/bin/python"

if [ ! -x "$PYTHON" ] || [ ! -f "$ROOT_DIR/backend/.env" ]; then
  echo "缺少依赖或本机配置。先在仓库根目录运行 bash scripts/setup.sh。" >&2
  exit 1
fi

cd "$ROOT_DIR/backend"
exec "$PYTHON" simple_server.py
