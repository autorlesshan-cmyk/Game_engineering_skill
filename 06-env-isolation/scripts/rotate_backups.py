#!/usr/bin/env python3
"""备份轮转：只保留最近 N 份，其余删除（默认 dry-run）。

背景：Windows 版实测备份 11 批共 9.6 GB，无上限。本脚本是**建议实现**，
不改原工具行为，供需要时手动或定时调用。

用法：
    python scripts/rotate_backups.py <备份目录> --keep 5            # 只看会删什么
    python scripts/rotate_backups.py <备份目录> --keep 5 --apply    # 真删

备份目录约定：目录名以日期开头（如 20261014-103820-4b00ff55），按名称倒序 = 从新到旧。
退出码：0 正常；1 路径无效；2 参数错误
"""
import argparse
import shutil
import sys
from pathlib import Path


def list_backups(root: Path):
    if not root.is_dir():
        raise SystemExit(f"不是目录：{root}")
    dirs = [d for d in root.iterdir() if d.is_dir()]
    # 名称即为时间戳，倒序 = 最新在前
    return sorted(dirs, key=lambda d: d.name, reverse=True)


def size_of(path: Path) -> int:
    total = 0
    for f in path.rglob("*"):
        if f.is_file():
            try:
                total += f.stat().st_size
            except OSError:
                pass
    return total


def main(argv):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("backup_dir", type=Path)
    p.add_argument("--keep", type=int, default=5)
    p.add_argument("--apply", action="store_true", help="真正删除；不加则只预览")
    args = p.parse_args(argv[1:])

    if args.keep < 1:
        print("--keep 必须 >= 1", file=sys.stderr)
        return 2

    backups = list_backups(args.backup_dir)
    keep, drop = backups[:args.keep], backups[args.keep:]
    freed = sum(size_of(d) for d in drop)

    print(f"共 {len(backups)} 份，保留 {len(keep)} 份，待删 {len(drop)} 份，可释放 {freed/1024/1024/1024:.2f} GB")
    for d in keep:
        print(f"  KEEP {d.name}")
    for d in drop:
        print(f"  DROP {d.name}  {size_of(d)/1024/1024:.0f} MB")

    if not args.apply:
        print("\n（预览模式，未删除；确认后加 --apply）")
        return 0

    for d in drop:
        shutil.rmtree(d)
    print(f"\n已删除 {len(drop)} 份")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
