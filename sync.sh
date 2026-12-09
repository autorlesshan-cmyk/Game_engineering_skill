#!/usr/bin/env bash
# 把六个 skill 包同步进 monorepo（单向上行），并按需提交/推送。
#   ./sync.sh            同步 + 显示差异
#   ./sync.sh --commit   同步 + commit
#   ./sync.sh --push     同步 + commit + push
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
DESKTOP="$(dirname "$HERE")"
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

syncone() {
  local src="$1" dst="$2"
  if [ ! -d "$DESKTOP/$src" ]; then echo "跳过（不存在）：$src"; return 0; fi
  mkdir -p "$HERE/$dst"
  rsync -a --delete "${EXC[@]}" "$DESKTOP/$src/" "$HERE/$dst/"
  echo "同步 $src -> $dst"
}

syncone behavior-skill-v2              01-behavior-tree
syncone natural-language-game-art-v2   02-game-art
syncone monster-complete-migration-v2  03-migration
syncone plan-to-playable-whitebox-v2   04-whitebox
syncone ue-toolkit                     05-ue-toolkit
syncone experiment-env-isolation-skill 06-env-isolation
syncone skill-verify-kit               verify

if [ -f "$DESKTOP/Skill完成度总览.md" ]; then
  mkdir -p "$HERE/docs"
  cp "$DESKTOP/Skill完成度总览.md" "$HERE/docs/完成度总览.md"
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
