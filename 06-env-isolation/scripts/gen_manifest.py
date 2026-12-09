#!/usr/bin/env python3
"""从目录自动生成分发哈希清单，解决"手工维护会漏"的问题。

只依赖 Python 标准库。生成结果可直接被 check_dist.py 校验。

用法：
    python3 scripts/gen_manifest.py <目录> [-o 清单.json] [--flat] [--exclude 模式]... [--verify]

默认会跳过版本控制目录、缓存、系统垃圾文件、编辑器临时文件，以及本工具自己的运行记录目录。
输出是确定性的：同样的目录内容得到逐字节相同的清单，便于 diff 审阅。
"""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # 复用模块时不生成 __pycache__，避免污染分发目录
sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_dist import JUNK_FILES, norm_key, sha256_file  # noqa: E402  复用同一套规范化与哈希

DEFAULT_EXCLUDES = (
    ".svn", ".git", ".hg", "__pycache__", "*.pyc", "*.pyo",
    "*.tmp", "*.bak", "*.swp", "*.orig",
    "窗口运行-*", "运行记录*",
)
DEFAULT_OUTPUT_NAMES = ("分发校验清单.json", "dist-manifest.json", "manifest.json")
SELF_NAMES = set(DEFAULT_OUTPUT_NAMES)


def should_skip(rel, name, patterns):
    for pattern in patterns:
        if name == pattern or rel == pattern:
            return True
        from fnmatch import fnmatchcase
        if fnmatchcase(name, pattern) or fnmatchcase(rel, pattern):
            return True
    return False


def collect(root, output_path, patterns):
    files = {}
    total_bytes = 0
    for dirpath, dirnames, filenames in os.walk(root):
        current = Path(dirpath)
        kept = []
        for name in sorted(dirnames):
            rel = norm_key(current.relative_to(root) / name)
            if should_skip(rel, name, patterns):
                continue
            kept.append(name)
        dirnames[:] = kept
        for name in sorted(filenames):
            path = current / name
            if name.casefold() in JUNK_FILES or name in SELF_NAMES:
                continue
            if path.resolve() == output_path:
                continue
            rel = norm_key(path.relative_to(root))
            if should_skip(rel, name, patterns):
                continue
            files[rel] = sha256_file(path)
            total_bytes += path.stat().st_size
    return files, total_bytes


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="扫描目录并生成 SHA-256 分发清单。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="示例：python3 scripts/gen_manifest.py ~/Desktop/某分发包 -o /tmp/list.json --verify",
    )
    parser.add_argument("directory", help="要扫描的目录（分发包根目录）")
    parser.add_argument("-o", "--output", help="输出清单路径；默认写到目录下的 dist-manifest.json")
    parser.add_argument("--flat", action="store_true",
                        help="只输出 {路径: 哈希} 扁平映射，兼容旧版清单")
    parser.add_argument("--exclude", action="append", default=[], metavar="模式",
                        help="额外排除规则，通配符，可重复")
    parser.add_argument("--ignore", action="append", default=[], metavar="模式",
                        help="写入清单 ignore 字段的模式（只影响 check_dist 的提示范围）")
    parser.add_argument("--stamp", action="store_true", help="写入生成时间（默认不写，保持输出可重复）")
    parser.add_argument("--verify", action="store_true", help="生成后立即用同一套逻辑回验")
    parser.add_argument("--json", action="store_true", help="把生成摘要以 JSON 打到 stdout")
    args = parser.parse_args(argv)

    root = Path(args.directory).expanduser().resolve()
    if not root.is_dir():
        print(f"目录不存在或不是目录：{root}", file=sys.stderr)
        return 2

    output = Path(args.output).expanduser() if args.output else root / "dist-manifest.json"
    if not output.is_absolute():
        output = (Path.cwd() / output).resolve()
    if output.is_dir():
        print(f"输出路径是目录：{output}", file=sys.stderr)
        return 2

    patterns = list(DEFAULT_EXCLUDES) + list(args.exclude)

    files, total_bytes = collect(root, output, patterns)
    if not files:
        print("目录内没有可纳入清单的文件，已停止（不会写出空清单）。", file=sys.stderr)
        return 2

    ordered = {key: files[key] for key in sorted(files)}
    if args.flat:
        payload = ordered
    else:
        payload = {
            "schema": 1,
            "generator": "gen_manifest.py",
            "note": "相对路径 → SHA-256（小写十六进制）。路径统一用 / 分隔，区分大小写。",
            "count": len(ordered),
            "files": ordered,
        }
        if args.ignore:
            payload["ignore"] = list(args.ignore)
        if args.stamp:
            import datetime
            payload["generated_at"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(text, encoding="utf-8")

    verified = None
    if args.verify:
        from check_dist import load_manifest
        entries, _ = load_manifest(output)
        bad = [key for key, value in entries.items() if files.get(key) != value]
        missing = [key for key in entries if key not in files]
        verified = {"checked": len(entries), "mismatch": bad, "missing": missing}

    if args.json:
        print(json.dumps({
            "directory": str(root),
            "output": str(output),
            "count": len(ordered),
            "bytes": total_bytes,
            "format": "flat" if args.flat else "rich",
            "verified": verified,
        }, ensure_ascii=False, indent=2))
        return 0

    print(f"已扫描：{root}")
    print(f"已写入：{output}")
    print(f"条目：{len(ordered)} 个文件，{total_bytes / 1024 / 1024:.2f} MB")
    if args.verify:
        state = "一致" if not verified["mismatch"] and not verified["missing"] else "存在问题"
        print(f"回验：{verified['checked']} 条，{state}")
        if verified["mismatch"] or verified["missing"]:
            print("回验失败，清单不可用。", file=sys.stderr)
            return 1
    print("下一步：python3 scripts/check_dist.py <目录> --manifest " + str(output))
    return 0


if __name__ == "__main__":
    sys.exit(main())
