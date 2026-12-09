#!/usr/bin/env bash
# 兼容入口：macOS / Linux 包装，内部调用跨平台的 run_ue.py。
# 用法：./run_ue.sh <项目.uproject> <规格.json> [资产路径]
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${PYTHON:-python3}"
if ! command -v "$PY" >/dev/null 2>&1; then
    echo "找不到 $PY；请安装 Python 3，或用 PYTHON=/path/to/python3 指定。" >&2
    exit 2
fi
exec "$PY" "$HERE/run_ue.py" "$@"
