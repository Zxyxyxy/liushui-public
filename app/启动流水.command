#!/bin/zsh
# macOS 双击启动用户端与后端；首次使用先执行 scripts/setup.sh 并配置 backend/.env。

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)" || exit 1
cd "$ROOT_DIR" || exit 1
exec bash scripts/dev.sh
