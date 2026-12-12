#!/usr/bin/env python3
"""从源工程采集迁移包快照：payload 文件 + install/manifest.json。

采集范围（对应 SKILL.md 依赖清单的四个层）：
  * 资产层   Content/AI/*.uasset（行为树；黑板 *_BB.uasset 是目标侧契约 → asset_requires）
  * 模块层   Source/** 全部文件（.uproject 的模块声明属于目标，不采集）
  * 配置层   Config/DefaultGame.ini + DefaultEngine.ini（含 +DirectoriesToAlwaysCook）
  * 打包层   cook_requires：cook 前置配置（缺了 cook 不报错但资产不进 pak）

用法：
    python3 scripts/make_manifest.py --source ~/Documents/ue-cpp [--note "快照说明"]

输出：
    install/payload/...            与源工程相对路径一致的受管文件副本
    install/manifest.json          受管文件（sha256）+ asset_requires + module_requires
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
PAYLOAD = os.path.join(PKG, "install", "payload")

ASSET_GLOBS = ("Content/AI/*.uasset",)
CONFIG_FILES = ("Config/DefaultGame.ini", "Config/DefaultEngine.ini")
SOURCE_DIR = "Source"

MODULE_REQUIRES = [
    {
        "name": "UETasks",
        "build_cs": "Source/UETasks/UETasks.Build.cs",
        "build_deps": ["Core", "CoreUObject", "Engine", "AIModule", "GameplayTasks",
                       "NavigationSystem"],
        "registration": [
            {"file": "Source/UETasks/Private/UETasksModule.cpp",
             "contains": "IMPLEMENT_PRIMARY_GAME_MODULE"}
        ],
        "bt_tasks": {
            "required": ["BTTask_CastSkill", "BTTask_MoveToTarget", "BTTask_SelectTarget"]
        },
    },
]

DEPENDENCIES = [
    {"id": "project-file", "required": True,
     "check": {"type": "file_exists", "path": "UETasks.uproject"},
     "why": "目标必须有自己的 .uproject（模块 UETasks 的声明所在）"},
    {"id": "editor", "required": False,
     "check": {"type": "ue_editor"},
     "why": "文件级预检不需要编辑器；安装后的 Asset Registry / -game 验收需要"},
]

# cook 前置：缺了以后 cook 不一定报错，但资产不进 pak（真实踩坑：AI 树按字符串路径加载，
# 不是关卡硬引用；没有这行 cook 会跳过 Content/AI，打包产物运行期 BT asset not found）。
COOK_REQUIRES = [
    {
        "type": "config_contains",
        "path": "Config/DefaultGame.ini",
        "contains": '+DirectoriesToAlwaysCook=(Path="/Game/AI")',
        "refuse_kind": "cook-config",
        "why": "运行期用字符串路径加载 /Game/AI 行为树，资产不是关卡硬引用；"
               "不写进 cook 列表时 cook 不会打包 AI 资产（cook 退出码仍为 0），"
               "打包产物里缺树",
    }
]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def collect(source):
    files = []
    import glob
    for g in ASSET_GLOBS:
        for p in sorted(glob.glob(os.path.join(source, g))):
            base = os.path.basename(p)
            if base.endswith("_BB.uasset"):
                continue  # 黑板 = 目标侧契约（asset_requires）
            files.append(os.path.relpath(p, source))
    for root, dirs, names in os.walk(os.path.join(source, SOURCE_DIR)):
        dirs[:] = [d for d in dirs if d not in ("__pycache__",)]
        for n in sorted(names):
            if n.endswith((".h", ".cpp", ".cs")):
                files.append(os.path.relpath(os.path.join(root, n), source))
    files += [f for f in CONFIG_FILES]
    files.sort()
    return files


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default=os.path.expanduser("~/Documents/ue-cpp"))
    parser.add_argument("--note", default="从源工程采集的交付快照")
    args = parser.parse_args(argv)
    source = os.path.abspath(os.path.expanduser(args.source))
    if not os.path.isdir(source):
        print("源工程不存在：%s" % source)
        return 2

    rels = collect(source)
    blackboards = sorted(
        [os.path.relpath(p, source) for p in __import__("glob").glob(
            os.path.join(source, "Content/AI/*_BB.uasset"))])

    if os.path.isdir(PAYLOAD):
        shutil.rmtree(PAYLOAD)
    entries = []
    for rel in rels:
        src = os.path.join(source, rel)
        dst = os.path.join(PAYLOAD, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        entries.append({"path": rel.replace(os.sep, "/"), "sha256": sha256(src)})

    manifest = {
        "meta": {
            "name": "ue-bt-monster",
            "version": "1.1.0",
            "engine": "5.8",
            "source_project": "UETasks",
            "baseline_note": args.note,
            "delivery_unit": "Content/AI 行为树 + Source/UETasks 模块 + Config 配置",
        },
        "files": entries,
        "asset_requires": [b.replace(os.sep, "/") for b in blackboards],
        "module_requires": MODULE_REQUIRES,
        "cook_requires": COOK_REQUIRES,
        "dependencies": DEPENDENCIES,
    }
    out = os.path.join(PKG, "install", "manifest.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    print("MANIFEST %s" % out)
    print("files=%d asset_requires=%d module_requires=%d cook_requires=%d" % (
        len(entries), len(blackboards), len(MODULE_REQUIRES), len(COOK_REQUIRES)))
    for b in blackboards:
        print("  asset_requires: %s" % b)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
