#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跨平台探测 UnrealEngine 的 UnrealEditor-Cmd（纯标准库）。

用法：
    python ue_env.py                  # 人类可读
    python ue_env.py --editor         # 只输出 UnrealEditor-Cmd 路径
    python ue_env.py --root           # 只输出引擎根目录
    python ue_env.py --json           # 机器可读

探测顺序（先命中先返回）：
    1. 环境变量 UE_BIN（直接指向 UnrealEditor-Cmd）
    2. 环境变量 UE_ENGINE_ROOT / UE_ROOT（引擎根或 Engine 目录）
    3. 平台常见安装目录：
         macOS   /Users/Shared/Epic Games/UE_5.8
         Windows C:\\Program Files\\Epic Games\\UE_5.8
         Linux   ~/UnrealEngine-5.8、/opt/UnrealEngine
    找不到退出码 1。

其它脚本（install_ue.py / verify_ue.py）通过 `import ue_env` 复用，不写死路径。
"""
import argparse
import json
import os
import platform
import sys

IS_WINDOWS = os.name == "nt"
IS_MAC = sys.platform == "darwin"

if IS_WINDOWS:
    CANDIDATE_ROOTS = [
        r"C:\Program Files\Epic Games\UE_5.8", r"C:\Program Files\Epic Games\UE_5.7",
        r"C:\Program Files\Epic Games\UE_5.6", r"C:\Program Files\Epic Games\UE_5.5",
        r"C:\Program Files\Epic Games\UE_5.4",
    ]
    BIN_SUBDIR = os.path.join("Engine", "Binaries", "Win64")
    EDITOR_NAME = "UnrealEditor-Cmd.exe"
elif IS_MAC:
    CANDIDATE_ROOTS = [
        "/Users/Shared/Epic Games/UE_5.8", "/Users/Shared/Epic Games/UE_5.7",
        "/Users/Shared/Epic Games/UE_5.6", "/Users/Shared/Epic Games/UE_5.5",
        "/Users/Shared/Epic Games/UE_5.4",
    ]
    BIN_SUBDIR = os.path.join("Engine", "Binaries", "Mac")
    EDITOR_NAME = "UnrealEditor-Cmd"
else:
    CANDIDATE_ROOTS = [os.path.expanduser("~/UnrealEngine-5.8"), "/opt/UnrealEngine"]
    BIN_SUBDIR = os.path.join("Engine", "Binaries", "Linux")
    EDITOR_NAME = "UnrealEditor-Cmd"


def _editor_from_root(root):
    for sub in (BIN_SUBDIR, os.path.join("Binaries", "Win64"), os.path.join("Binaries", "Mac")):
        path = os.path.join(root, sub, EDITOR_NAME)
        if os.path.isfile(path):
            return path
    return None


def _root_from_editor(editor):
    # Engine/Binaries/<platform>/UnrealEditor-Cmd → 引擎根
    for _ in range(4):
        parent = os.path.dirname(editor)
        if os.path.basename(parent).lower() == "engine":
            return parent
        editor = parent
    return None


def find_ue():
    """返回 {"root": ..., "editor": ...} 或 None。"""
    direct = os.environ.get("UE_BIN", "").strip()
    if direct and os.path.isfile(direct):
        return {"root": _root_from_editor(direct), "editor": direct}

    for var in ("UE_ENGINE_ROOT", "UE_ROOT"):
        root = os.environ.get(var, "").strip()
        if root:
            if os.path.basename(root).lower() == "engine":
                root = os.path.dirname(root)
            editor = _editor_from_root(root)
            if editor:
                return {"root": root, "editor": editor}

    for root in CANDIDATE_ROOTS:
        editor = _editor_from_root(root)
        if editor:
            return {"root": root, "editor": editor}
    return None


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--editor", action="store_true")
    parser.add_argument("--root", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    ue = find_ue()
    if not ue:
        if args.json:
            print(json.dumps({"error": "未找到 UnrealEditor-Cmd", "platform": platform.system()}))
        else:
            print("未找到 UnrealEditor-Cmd（设置 UE_BIN 或 UE_ENGINE_ROOT）")
        return 1
    if args.json:
        print(json.dumps(ue, ensure_ascii=False))
        return 0
    if args.editor:
        print(ue["editor"])
        return 0
    if args.root:
        print(ue["root"] or "")
        return 0
    print("UE root  : %s" % ue["root"])
    print("EditorCmd: %s" % ue["editor"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
