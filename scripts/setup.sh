#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

command -v python3 >/dev/null || { echo "需要 Python 3.9+" >&2; exit 1; }
command -v npm >/dev/null || { echo "需要 Node.js 20.19+ 或 22.12+（含 npm）" >&2; exit 1; }

if [ ! -x "$ROOT_DIR/.venv/bin/python" ]; then
  python3 -m venv "$ROOT_DIR/.venv"
fi

"$ROOT_DIR/.venv/bin/python" -m pip install -r "$ROOT_DIR/backend/requirements.txt"
npm ci --prefix "$ROOT_DIR/app"

if [ ! -e "$ROOT_DIR/backend/.env" ]; then
  umask 077
  "$ROOT_DIR/.venv/bin/python" - "$ROOT_DIR/backend/.env.example" "$ROOT_DIR/backend/.env" <<'PY'
from pathlib import Path
import secrets
import sys

template = Path(sys.argv[1]).read_text(encoding="utf-8")
placeholder = "AUTH_SECRET=\n"
if template.count(placeholder) != 1:
    raise SystemExit("配置模板缺少唯一的 AUTH_SECRET=，请检查 backend/.env.example")
config = template.replace(placeholder, "AUTH_SECRET=" + secrets.token_hex(32) + "\n", 1)
Path(sys.argv[2]).write_text(config, encoding="utf-8")
PY
  echo "已创建 backend/.env 并生成本机登录密钥。"
else
  echo "保留现有 backend/.env，未改动其中的凭据。"
fi

echo "安装完成。请在 backend/.env 填入自己的模型 API Key，然后运行 bash scripts/dev.sh。"
