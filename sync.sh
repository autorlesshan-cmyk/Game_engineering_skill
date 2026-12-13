#!/usr/bin/env bash
# 把桌面上各 skill 包同步进本仓库（单向上行）。
#   ./sync.sh            同步 + 显示差异
#   ./sync.sh --commit   同步 + commit
#   ./sync.sh --push     同步 + commit + push
#
# 新增 skill：在 skills.tsv 里加一行（目录名 + 桌面包名），再跑本脚本即可。
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
DESKTOP="$(dirname "$HERE")"          # 01-代码
BUNDLE="$(dirname "$DESKTOP")"          # 游戏技能集
MANIFEST="$HERE/skills.tsv"
DO_COMMIT=0; DO_PUSH=0
for arg in "$@"; do
  case "$arg" in
    --commit) DO_COMMIT=1 ;;
    --push) DO_COMMIT=1; DO_PUSH=1 ;;
    *) echo "未知参数：$arg"; exit 2 ;;
  esac
done

EXC=(--exclude=.git --exclude=__pycache__ --exclude='*.pyc'
     --exclude=Library/ --exclude=Temp/ --exclude=Logs/ --exclude=obj/
     --exclude=.DS_Store --exclude=runtime-win/)

[ -f "$MANIFEST" ] || { echo "缺少 $MANIFEST"; exit 1; }

while IFS=$'\t' read -r folder pkg note; do
  case "$folder" in ''|'#'*) continue ;; esac
  if [ ! -d "$DESKTOP/$pkg" ]; then echo "跳过（桌面上没有）：${pkg}"; continue; fi
  mkdir -p "${HERE}/${folder}"
  rsync -a --delete "${EXC[@]}" "${DESKTOP}/${pkg}/" "${HERE}/${folder}/"
  echo "同步 ${pkg} -> ${folder}（${note:-}）"
done < "$MANIFEST"

# 验收工具与总览单独处理
if [ -d "$DESKTOP/skill-verify-kit" ]; then
  mkdir -p "$HERE/verify"
  rsync -a --delete "${EXC[@]}" "$DESKTOP/skill-verify-kit/" "$HERE/verify/"
  echo "同步 skill-verify-kit -> verify"
fi
if [ -f "$BUNDLE/04-文档/Skill完成度总览.md" ]; then
  mkdir -p "$HERE/docs"
  cp "$BUNDLE/04-文档/Skill完成度总览.md" "$HERE/docs/完成度总览.md"
  echo "同步 完成度总览.md -> docs/"
fi

python3 "$HERE/scripts/update_versions.py" "$HERE" || true

echo; echo "=== 变更概览 ==="
git -C "$HERE" status --porcelain | head -20

if [ "$DO_COMMIT" -eq 1 ]; then
  if [ -z "$(git -C "$HERE" status --porcelain)" ]; then echo "没有变更，跳过提交。"; exit 0; fi
  git -C "$HERE" add -A
  git -C "$HERE" commit -q -m "sync: 同步各 skill 包 $(date '+%Y-%m-%d %H:%M')"
  echo "已提交：$(git -C "$HERE" log --oneline -1)"
fi

if [ "$DO_PUSH" -eq 1 ]; then
  git -C "$HERE" push origin main
  echo "已推送。"
fi
