#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跨平台探测 Blender 可执行文件（纯标准库，Windows / macOS / Linux）。

用法：
    python scripts/blender_env.py             # 人类可读：平台 / 路径 / 版本 / 来源
    python scripts/blender_env.py --json      # 机器可读
    python scripts/blender_env.py --blender   # 只输出 Blender 可执行文件路径
    python scripts/blender_env.py --version   # 只输出版本（推断不出时返回 1）

探测顺序：
    1. 环境变量 BLENDER_PATH（可指向可执行文件、Blender.app 或安装目录）
    2. 常见位置：
         macOS   /Applications/Blender.app/Contents/MacOS/Blender
                 ~/Library/Application Support/Steam/steamapps/common/Blender/Blender.app/Contents/MacOS/Blender
         Windows C:\\Program Files\\Blender Foundation\\Blender*\\blender.exe
                 C:\\Program Files (x86)\\Steam\\steamapps\\common\\Blender\\blender.exe
         Linux   /usr/bin/blender、/usr/local/bin/blender、~/blender*/blender
       有多个版本时选版本号最高的一个。
    3. 找不到退出码 1，并打印如何手动指定。

文档里的示例：
    B="$(python3 scripts/blender_env.py --blender)"
    "$B" -b model.blend --python scripts/blender_audit.py -- --out audit.json

退出码：0 = 找到；1 = 没找到 / 参数错误。
"""

import argparse
import glob
import json
import os
import platform
import re
import sys

IS_WINDOWS = os.name == "nt"
IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")
PLATFORM_LABEL = "Windows" if IS_WINDOWS else ("macOS" if IS_MAC else ("Linux" if IS_LINUX else platform.system()))


def _expand(value):
    return os.path.abspath(os.path.expanduser(os.path.expandvars(str(value))))


def _is_file(path):
    try:
        return os.path.isfile(path)
    except OSError:
        return False


def _is_dir(path):
    try:
        return os.path.isdir(path)
    except OSError:
        return False


def version_key(text):
    matches = re.findall(r"(\d+)\.(\d+)(?:\.(\d+))?", str(text))
    if not matches:
        return (0, 0, 0, "")
    major, minor, patch = matches[-1]
    return (int(major), int(minor), int(patch or 0), "")


def version_of(path):
    """从路径推断 Blender 版本（如 /Blender 4.2/blender.exe、Blender.app/Contents/Resources/4.2）。"""
    text = str(path)
    # macOS .app：版本号常写在 Contents/Resources/<major.minor> 目录名里
    marker = os.sep + os.path.join("Contents", "MacOS") + os.sep
    if marker in text:
        resources = text.split(marker)[0] + os.sep + os.path.join("Contents", "Resources")
        try:
            for name in sorted(os.listdir(resources)):
                if re.fullmatch(r"\d+\.\d+(?:\.\d+)?", name):
                    return name
        except OSError:
            pass
    patterns = [
        r"Blender[ _-]?(\d+\.\d+(?:\.\d+)?)",
        r"Contents[/\\]Resources[/\\](\d+\.\d+(?:\.\d+)?)",
        r"blender[/\\](\d+\.\d+(?:\.\d+)?)",
    ]
    for pat in patterns:
        m = re.search(pat, text, re.I)
        if m:
            return m.group(1)
    return None


def blender_from(value):
    """把 BLENDER_PATH 或安装目录规范化为可执行文件路径。"""
    value = _expand(value)
    if _is_file(value):
        return value
    if not _is_dir(value):
        return None

    if IS_MAC:
        if value.endswith(".app"):
            cand = os.path.join(value, "Contents", "MacOS", "Blender")
            return cand if _is_file(cand) else None
        for cand in (
            os.path.join(value, "Blender.app", "Contents", "MacOS", "Blender"),
            os.path.join(value, "Contents", "MacOS", "Blender"),
            os.path.join(value, "blender"),
        ):
            if _is_file(cand):
                return cand
        hits = glob.glob(os.path.join(value, "*", "Blender.app", "Contents", "MacOS", "Blender"))
        if hits:
            hits.sort(key=lambda p: (version_key(version_of(p) or ""), p))
            return hits[-1]
    else:
        exe = "blender.exe" if IS_WINDOWS else "blender"
        for cand in (os.path.join(value, exe), os.path.join(value, "Contents", "MacOS", "Blender")):
            if _is_file(cand):
                return cand
        hits = glob.glob(os.path.join(value, "*", exe))
        if hits:
            hits.sort(key=lambda p: (version_key(version_of(p) or ""), p))
            return hits[-1]
    return None


def _candidates():
    if IS_MAC:
        return [
            "/Applications/Blender.app/Contents/MacOS/Blender",
            os.path.expanduser("~/Applications/Blender.app/Contents/MacOS/Blender"),
            os.path.expanduser(
                "~/Library/Application Support/Steam/steamapps/common/Blender/Blender.app/Contents/MacOS/Blender"
            ),
        ]
    if IS_WINDOWS:
        roots = []
        for env in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
            base = os.environ.get(env)
            if base:
                roots.append(os.path.join(base, "Blender Foundation"))
                roots.append(os.path.join(base, "Steam", "steamapps", "common", "Blender"))
        roots += [
            r"C:\Program Files\Blender Foundation",
            r"C:\Program Files (x86)\Steam\steamapps\common\Blender",
        ]
        local = os.environ.get("LOCALAPPDATA")
        if local:
            roots.append(os.path.join(local, "Programs", "Blender Foundation"))
        out = []
        for root in roots:
            out += glob.glob(os.path.join(root, "Blender*", "blender.exe"))
            out.append(os.path.join(root, "blender.exe"))
        return out
    return [
        "/usr/bin/blender",
        "/usr/local/bin/blender",
        "/snap/bin/blender",
        os.path.expanduser("~/blender"),  # 允许是目录，后面再展开
    ]


def find_blender():
    value = os.environ.get("BLENDER_PATH", "").strip()
    if value:
        path = blender_from(value)
        if path:
            return {"blender": path, "source": "env:BLENDER_PATH", "version": version_of(path)}
        return {"blender": None, "source": "env:BLENDER_PATH", "invalid": value}

    hits = []
    for cand in _candidates():
        if _is_dir(cand):
            found = blender_from(cand)
            if found:
                hits.append(found)
        elif _is_file(cand):
            hits.append(cand)
    if hits:
        hits = sorted(set(hits), key=lambda p: (version_key(version_of(p) or ""), p))
        path = hits[-1]
        return {"blender": path, "source": "common", "version": version_of(path)}
    return None


def hint_text():
    if IS_WINDOWS:
        return (
            "如何手动指定（Windows cmd）：\n"
            "  set BLENDER_PATH=C:\\Program Files\\Blender Foundation\\Blender 4.2\\blender.exe\n"
            "  python scripts\\blender_env.py\n"
            "PowerShell：$env:BLENDER_PATH = \"C:\\...\\blender.exe\"\n"
            "BLENDER_PATH 也可以指向 Blender.app 或 Blender 安装目录。"
        )
    if IS_MAC:
        return (
            "如何手动指定（macOS）：\n"
            '  export BLENDER_PATH="/Applications/Blender.app/Contents/MacOS/Blender"\n'
            "  python3 scripts/blender_env.py\n"
            "BLENDER_PATH 也可以指向 Blender.app 或 Blender 安装目录。\n"
            "Steam 安装路径示例：\n"
            '  export BLENDER_PATH="$HOME/Library/Application Support/Steam/steamapps/common/Blender/Blender.app/Contents/MacOS/Blender"'
        )
    return (
        "如何手动指定（Linux）：\n"
        '  export BLENDER_PATH="/usr/bin/blender"\n'
        "  python3 scripts/blender_env.py"
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description="探测 Blender 可执行文件（Windows / macOS / Linux）")
    parser.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    parser.add_argument("--blender", action="store_true", help="只输出 Blender 可执行文件路径")
    parser.add_argument("--version", action="store_true", help="只输出版本（推断不出时退出码 1）")
    args = parser.parse_args(argv)

    hit = find_blender()
    if not hit or not hit.get("blender"):
        detail = ""
        if hit and hit.get("invalid"):
            detail = "BLENDER_PATH 指向的路径不可用：%s" % hit["invalid"]
        else:
            detail = "没有在环境变量或常见安装位置找到 Blender。"
        if args.json:
            print(json.dumps({
                "ok": False,
                "platform": PLATFORM_LABEL,
                "platform_id": sys.platform,
                "error": detail,
                "hint": hint_text(),
            }, ensure_ascii=False))
        print("未找到 Blender：%s" % detail, file=sys.stderr)
        print("", file=sys.stderr)
        print(hint_text(), file=sys.stderr)
        return 1

    if args.blender:
        print(hit["blender"])
        return 0
    if args.version:
        if hit.get("version"):
            print(hit["version"])
            return 0
        print("无法从路径推断 Blender 版本：%s" % hit["blender"], file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps({
            "ok": True,
            "platform": PLATFORM_LABEL,
            "platform_id": sys.platform,
            "blender": hit["blender"],
            "version": hit.get("version"),
            "source": hit.get("source"),
            "hint": hint_text(),
        }, ensure_ascii=False))
        return 0

    print("平台:    %s (%s)" % (PLATFORM_LABEL, sys.platform))
    print("Blender: %s" % hit["blender"])
    print("版本:    %s" % (hit.get("version") or "未知（从路径推断不出）"))
    print("来源:    %s" % (hit.get("source") or "未知"))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(errors="replace")
            sys.stderr.reconfigure(errors="replace")
        except Exception:
            pass
    sys.exit(main())
