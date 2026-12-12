#!/bin/bash
# ue-verify-kit macOS 启动器：双击运行，窗口保留到最后。

cd "$(dirname "$0")" || exit 1

PY=""
for cand in python3 python; do
    if command -v "$cand" >/dev/null 2>&1 && \
       "$cand" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
        PY="$cand"
        break
    fi
done

if [ -z "$PY" ]; then
    echo
    echo "没有找到 Python 3.9 或更高版本。"
    echo "请到 https://www.python.org/downloads/ 安装 3.9+，装好后重新双击本文件。"
    echo
    read -n 1 -s -r -p "按任意键关闭窗口……"
    echo
    exit 1
fi

echo "使用解释器：$PY（$("$PY" -V 2>&1)）"
echo
"$PY" -u verify_all_ue.py "$@"
rc=$?

echo
if [ "$rc" -eq 0 ]; then
    echo "验收通过。请把生成的 验证报告-*.md 发回。"
else
    echo "有失败项。请把 验证报告-*.md 发回，报告里有失败包的完整输出与 API 定位。"
fi
echo
read -n 1 -s -r -p "按任意键关闭窗口……"
echo
exit "$rc"
