#!/usr/bin/env bash
# 兼容入口（macOS / Linux）：内部调用跨平台的 verify_install.py。
# 用法：bash scripts/verify_install.sh
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${PYTHON:-python3}"
command -v "$PY" >/dev/null 2>&1 || { echo "找不到 $PY" >&2; exit 2; }
exec "$PY" "$HERE/verify_install.py" "$@"
