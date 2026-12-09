#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从源工程重建"迁移后"的目标工程（跨平台，只搭实测环境，不碰源工程）。

背景：verify_install.py 需要 /tmp/migrate-b 已处于"迁移后基线"。如果目标不存在，
本脚本按既有迁移证据重建：复制 → 调整测试桩构建输出路径 → 用迁移包装一次。

用法：
    python scripts/bootstrap_target.py
    MIGRATE_SOURCE=/tmp/archer-unity MIGRATE_TARGET=/tmp/migrate-b python3 scripts/bootstrap_target.py

注意：不覆盖已存在的目标；源工程只读，不修改。
退出码：0 = 完成；2 = 源/目标路径或源工程结构不满足前提。
"""

import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
SOURCE = os.path.abspath(os.path.expanduser(os.environ.get("MIGRATE_SOURCE", "/tmp/archer-unity")))
TARGET = os.path.abspath(os.path.expanduser(os.environ.get("MIGRATE_TARGET", "/tmp/migrate-b")))


def die(message):
    print("FATAL: " + message)
    return 2


def main():
    print("迁移包:  %s" % PKG)
    print("源工程:  %s" % SOURCE)
    print("目标:    %s" % TARGET)
    if not os.path.isdir(SOURCE):
        return die("源工程不存在：%s\n       用 MIGRATE_SOURCE 指定包含 Assets/ 与 ProjectSettings/ 的 Unity 工程。" % SOURCE)
    build_script = os.path.join(SOURCE, "Assets", "Editor", "BuildMultiSkill.cs")
    if not os.path.isfile(build_script):
        return die(
            "源工程缺少 Assets/Editor/BuildMultiSkill.cs：\n"
            "       %s\n"
            "       它不是本次迁移验收所需的那份 archer 源工程（或已被替换）。\n"
            "       请用 MIGRATE_SOURCE 指向正确的源工程；若源工程已丢失，需先从备份恢复。"
            % build_script
        )
    if os.path.exists(TARGET):
        return die("目标已存在，拒绝覆盖：%s\n       如需重建，请人工确认后先移走旧目标。" % TARGET)

    print("复制源工程：%s → %s" % (SOURCE, TARGET))
    shutil.copytree(SOURCE, TARGET)

    # 测试桩：构建输出由 MIG_PLAYER_PATH 覆盖，避免与并发的 /tmp/archer-player.app 互相覆盖。
    # 只改目标副本，不改源工程。
    build_path = os.path.join(TARGET, "Assets", "Editor", "BuildMultiSkill.cs")
    with open(build_path, encoding="utf-8") as fh:
        src = fh.read()
    old = '    const string PlayerPath = "/tmp/archer-player.app";'
    new = (
        "    // 测试桩：构建输出可由 MIG_PLAYER_PATH 覆盖，避免与并发的 /tmp/archer-player.app 互相覆盖。\n"
        '    static readonly string PlayerPath = System.Environment.GetEnvironmentVariable("MIG_PLAYER_PATH") ?? "/tmp/archer-player.app";'
    )
    if "MIG_PLAYER_PATH" not in src:
        if old not in src:
            return die("找不到 PlayerPath 声明，目标版本与预期不符：%s" % build_path)
        with open(build_path, "w", encoding="utf-8", newline="") as fh:
            fh.write(src.replace(old, new))
        print("已为构建脚本加 MIG_PLAYER_PATH 覆盖（测试桩）")
    else:
        print("构建脚本已支持 MIG_PLAYER_PATH，跳过")

    print("安装迁移包，形成迁移后基线")
    rc = subprocess.call([
        sys.executable, os.path.join(PKG, "scripts", "install_monster.py"), "install",
        "--package", PKG, "--target", TARGET,
        "--backup-dir", os.path.join(TARGET, ".migration", "bootstrap-backup"),
    ])
    if rc != 0:
        return die("安装迁移包失败（rc=%s）" % rc)

    print("")
    print("完成。下一步：python scripts/verify_install.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
