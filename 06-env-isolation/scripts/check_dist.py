#!/usr/bin/env python3
"""分发目录哈希校验：对目录跑一遍，输出缺失 / 不一致 / 清单外文件。

只依赖 Python 标准库，可在 macOS、Linux、Windows 上直接运行。

用法：
    python3 scripts/check_dist.py <目录> [--manifest 清单.json] [--strict] [--json]

判定规则：
    - 清单里的每个文件都必须存在，且 SHA-256 与清单一致；
    - 清单外的文件只提示、不改变一致性结论（加 --strict 才判失败）；
    - 系统垃圾文件（.DS_Store 等）和清单自身自动跳过；
    - 清单可写 "ignore" 通配模式，用于忽略运行记录等非分发内容。

退出码：0 = 清单内全部一致；1 = 有缺失/不一致（或 --strict 下有清单外文件）；2 = 用法或清单错误。
"""

import argparse
import fnmatch
import hashlib
import json
import os
import sys
import unicodedata
from pathlib import Path

# 清单候选文件名，按顺序探测；也可用 --manifest 显式指定。
MANIFEST_NAMES = ("分发校验清单.json", "dist-manifest.json", "manifest.json")

# 任何系统上都不该进入分发校验的垃圾文件。
JUNK_FILES = {".ds_store", "thumbs.db", "desktop.ini", ".localized"}

CHUNK = 1024 * 1024
HEX = set("0123456789abcdef")


def norm_key(raw):
    """把清单/磁盘路径统一成可比形式：NFC、正斜杠、无前导 ./ 与首尾斜杠。"""
    text = unicodedata.normalize("NFC", str(raw)).replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text.strip("/")


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def fatal(message):
    print(message, file=sys.stderr)
    raise SystemExit(2)


def is_hash(value):
    text = str(value).strip().lower()
    return len(text) == 64 and set(text) <= HEX


def load_manifest(path):
    """加载清单。支持三种写法：扁平映射、{files: {...}}、以及带 ignore 的增强格式。"""
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        fatal(f"清单不存在：{path}")
    except json.JSONDecodeError as exc:
        fatal(f"清单不是合法 JSON：{path}（{exc}）")

    ignore = []
    if isinstance(raw, dict) and isinstance(raw.get("files"), dict):
        files = raw["files"]
        ignore = [str(x) for x in raw.get("ignore", []) or []]
        declared = raw.get("count")
    elif isinstance(raw, dict):
        files = raw
        declared = None
    else:
        fatal("清单格式无法识别：应为 {路径: 哈希} 或 {files: {路径: 哈希}}。")

    entries = {}
    for key, value in files.items():
        if not isinstance(value, str) or not is_hash(value):
            fatal(f"清单条目哈希不合法（需要 64 位十六进制）：{key} = {value!r}")
        normalized = norm_key(key)
        if not normalized:
            fatal("清单中存在空路径条目。")
        if normalized in entries:
            fatal(f"清单存在重复路径（规范化后相同）：{key}")
        entries[normalized] = value.strip().lower()

    if declared is not None and int(declared) != len(entries):
        print(f"提示：清单声明 count={declared}，实际条目 {len(entries)} 条。", file=sys.stderr)
    return entries, ignore


def matches_any(relpath, name, patterns):
    for pattern in patterns:
        if fnmatch.fnmatchcase(relpath, pattern) or fnmatch.fnmatchcase(name, pattern):
            return True
    return False


def walk_files(root, skip_path, patterns):
    """遍历目录，返回 [(相对路径, 绝对路径)]，跳过垃圾文件、清单自身和 ignore 模式。"""
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        current = Path(dirpath)
        kept = []
        for name in sorted(dirnames):
            rel = norm_key(current.relative_to(root) / name)
            if matches_any(rel, name, patterns):
                continue
            kept.append(name)
        dirnames[:] = kept
        for name in sorted(filenames):
            if name.casefold() in JUNK_FILES:
                continue
            path = current / name
            if path.resolve() == skip_path:
                continue
            if matches_any(norm_key(path.relative_to(root)), name, patterns):
                continue
            found.append((norm_key(path.relative_to(root)), path))
    found.sort(key=lambda item: item[0])
    return found


def shorten(items, limit):
    if len(items) <= limit:
        return items
    return items[:limit] + [f"…… 其余 {len(items) - limit} 项省略"]


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="校验分发目录与哈希清单是否一致。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="示例：python3 scripts/check_dist.py ~/Desktop/某分发包",
    )
    parser.add_argument("directory", help="待校验目录（分发包根目录）")
    parser.add_argument("--manifest", help="清单路径；默认在目录内自动探测")
    parser.add_argument("--ignore", action="append", default=[], metavar="模式",
                        help="额外忽略规则，通配符，可重复，例如 --ignore '运行记录-*'")
    parser.add_argument("--strict", action="store_true", help="清单外文件也判为失败")
    parser.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    parser.add_argument("--max-list", type=int, default=50, help="每类最多打印条数（默认 50）")
    args = parser.parse_args(argv)

    root = Path(args.directory).expanduser().resolve()
    if not root.is_dir():
        print(f"目录不存在或不是目录：{root}", file=sys.stderr)
        return 2

    if args.manifest:
        manifest = Path(args.manifest).expanduser().resolve()
    else:
        manifest = None
        for name in MANIFEST_NAMES:
            candidate = root / name
            if candidate.is_file():
                manifest = candidate.resolve()
                break
        if manifest is None:
            print(f"目录内找不到清单（{' / '.join(MANIFEST_NAMES)}），请用 --manifest 指定。", file=sys.stderr)
            return 2

    entries, manifest_ignore = load_manifest(manifest)
    patterns = manifest_ignore + list(args.ignore)

    disk = dict(walk_files(root, manifest, patterns))

    missing, mismatch, matched = [], [], 0
    folded = {key.casefold(): key for key in disk}

    for key, expected in sorted(entries.items()):
        actual_path = disk.get(key)
        if actual_path is None:
            alias = folded.get(key.casefold())
            if alias is not None:
                # 大小写不同：在 Windows 上是同一个文件，在严格比对下必须指出。
                mismatch.append({"path": key, "expected": expected,
                                 "actual": sha256_file(disk[alias]),
                                 "reason": f"磁盘上的路径大小写不同：{alias}"})
                disk.pop(alias, None)
            else:
                missing.append(key)
            continue
        actual = sha256_file(actual_path)
        if actual == expected:
            matched += 1
        else:
            mismatch.append({"path": key, "expected": expected, "actual": actual, "reason": "内容与清单不一致"})
        disk.pop(key, None)

    extra = sorted(disk)
    total = len(entries)
    ok = not missing and not mismatch and (not args.strict or not extra)

    if args.json:
        print(json.dumps({
            "directory": str(root),
            "manifest": str(manifest),
            "total": total,
            "matched": matched,
            "missing": missing,
            "mismatch": mismatch,
            "extra": extra,
            "strict": args.strict,
            "ok": ok,
            "verdict": f"{matched}/{total} 一致（缺失 {len(missing)}，不一致 {len(mismatch)}）",
        }, ensure_ascii=False, indent=2))
        return 0 if ok else 1

    print(f"校验目录：{root}")
    print(f"校验清单：{manifest}（{total} 条）")
    print("")

    if missing:
        print(f"缺失 {len(missing)} 项：")
        for item in shorten(missing, args.max_list):
            print(f"  - {item}")
    if mismatch:
        print(f"不一致 {len(mismatch)} 项：")
        for item in shorten(mismatch, args.max_list):
            print(f"  - {item['path']}：{item['reason']}")
            print(f"      清单 {item['expected'][:16]}…  磁盘 {item['actual'][:16]}…")
    if extra:
        print(f"清单外 {len(extra)} 项（仅提示，不改变一致性结论）：")
        for item in shorten(extra, args.max_list):
            print(f"  - {item}")
        print("  若这些文件属于运行记录或本地缓存，分发前请删除，或在清单 ignore 中声明。")
    if not (missing or mismatch or extra):
        print("未发现缺失、不一致或清单外文件。")

    print("")
    verdict = f"{matched}/{total} 一致（缺失 {len(missing)}，不一致 {len(mismatch)}）"
    print(f"结果：{verdict}")
    if ok and extra:
        print("注意：清单外文件未计入判定；加 --strict 可要求分发目录完全等于清单。")
    if not ok:
        if not missing and not mismatch and extra:
            print("结论：--strict 下清单外文件也判为失败；该目录不是干净的分发包。")
        else:
            print("结论：校验未通过，该目录不能作为分发包。")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
