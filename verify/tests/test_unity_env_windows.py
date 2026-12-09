#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""unity_env.py 的 Windows 非标准安装路径单元测试（纯标准库）。

背景：Windows 上的 Unity 不一定装在
    C:\\Program Files\\Unity\\Hub\\Editor\\<版本>\\Editor\\Unity.exe
也可能装在任意盘符、任意目录名、任意版本下，例如：
    D:\\unity-\\2022.3.27f1c1\\Editor\\Unity.exe

本测试在 macOS / Linux 上构造等价的假目录（用 Unity.exe 占位），把
unity_env 的 IS_WINDOWS / IS_MAC 和盘符列表替换掉，验证探测逻辑：

    python3 tests/test_unity_env_windows.py

不依赖真实 Unity，也不会改动任何真实安装。
"""

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT_DIR = HERE.parent
BEHAVIOR_PKG = KIT_DIR.parent / "behavior-skill-v2"
UNITY_ENV_PATH = BEHAVIOR_PKG / "scripts" / "unity_env.py"

ENV_KEYS = (
    "UNITY_EDITOR_PATH",
    "UNITY_HUB_EDITORS",
    "APPDATA",
    "LOCALAPPDATA",
    "ProgramFiles",
    "ProgramFiles(x86)",
    "ProgramW6432",
)


def load_unity_env():
    """按文件路径加载被测模块，避免不同包里的同名模块互相干扰。"""
    spec = importlib.util.spec_from_file_location(
        "unity_env_windows_under_test", str(UNITY_ENV_PATH))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class WindowsNonStandardUnityTest(unittest.TestCase):
    def setUp(self):
        self._saved_env = {key: os.environ.get(key) for key in ENV_KEYS}
        self.tmp = tempfile.TemporaryDirectory(prefix="unity_env_test_")
        self.root = Path(self.tmp.name)
        self.drive = self.root / "D"
        self.drive.mkdir()
        self.appdata = self.root / "appdata"
        (self.appdata / "UnityHub").mkdir(parents=True)

        self.mod = load_unity_env()
        self.mod.IS_WINDOWS = True
        self.mod.IS_MAC = False
        self.mod.IS_LINUX = False
        # 只扫描测试用的假盘符，不碰真实 C/D 盘
        self.mod._windows_drives = lambda: [str(self.drive)]

        for key in ENV_KEYS:
            os.environ.pop(key, None)
        os.environ["APPDATA"] = str(self.appdata)

    def tearDown(self):
        for key, value in self._saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self.tmp.cleanup()

    def make_editor(self, parent_rel, version):
        """在假盘符下创建 <parent>/<version>/Editor/Unity.exe，返回 exe 路径。"""
        editor_dir = self.drive / parent_rel / version / "Editor"
        editor_dir.mkdir(parents=True, exist_ok=True)
        exe = editor_dir / "Unity.exe"
        exe.write_text("fake unity", encoding="utf-8")
        return exe

    def test_exact_user_path_d_unity_dash(self):
        """用户机器上的真实布局：D:\\unity-\\2022.3.27f1c1\\Editor\\Unity.exe"""
        expected = self.make_editor("unity-", "2022.3.27f1c1")
        hit = self.mod.find_unity()
        self.assertIsNotNone(hit, "没有探测到 D:\\unity-\\... 下的 Unity")
        self.assertEqual(expected, Path(hit["editor"]))
        self.assertEqual("windows-scan", hit["source"])

    def test_arbitrary_dir_name_and_version_case_insensitive(self):
        """任意目录名 / 版本号 / 大小写：D:\\Tools\\Unity-9\\2024.1.2f1\\Editor\\Unity.exe"""
        self.make_editor("unity-", "2022.3.27f1c1")
        expected = self.make_editor("Tools/Unity-9", "2024.1.2f1")
        hit = self.mod.find_unity()
        self.assertIsNotNone(hit, "没有探测到嵌套的 Unity-9 目录")
        self.assertEqual(expected, Path(hit["editor"]), "应选版本号最高的编辑器")

    def test_hub_editors_v2_config_is_read(self):
        """Unity Hub 的 editors-v2.json 里的 location 应被采纳。"""
        expected = self.make_editor("custom/Unity2022", "2023.2.10f1")
        (self.appdata / "UnityHub" / "editors-v2.json").write_text(
            '[{"version": "2023.2.10f1", "location": "%s"}]'
            % expected.parent.parent.as_posix(),
            encoding="utf-8",
        )
        hit = self.mod.find_unity()
        self.assertIsNotNone(hit, "没有读取 editors-v2.json")
        self.assertEqual(expected, Path(hit["editor"]))
        self.assertEqual("hub-config", hit["source"])

    def test_secondary_install_path_is_read(self):
        """secondaryInstallPath.json 指向的 Hub 根目录应被扫描。"""
        expected = self.make_editor("custom/Unity2022", "2023.2.10f1")
        hub_root = expected.parent.parent.parent  # .../custom（其下直接是版本目录）
        (self.appdata / "UnityHub" / "secondaryInstallPath.json").write_text(
            '"%s"' % hub_root.as_posix(), encoding="utf-8")
        hit = self.mod.find_unity()
        self.assertIsNotNone(hit, "没有读取 secondaryInstallPath.json")
        self.assertEqual(expected, Path(hit["editor"]))
        self.assertEqual("hub-config", hit["source"])

    def test_not_found_lists_scanned_paths(self):
        """找不到时应能列出扫过的路径，供报告/指引使用。"""
        hit = self.mod.find_unity()
        self.assertIsNone(hit)
        scanned = self.mod.scanned_paths()
        self.assertTrue(scanned, "扫过路径列表为空")
        self.assertTrue(any("UnityHub" in item for item in scanned),
                        "扫过路径里应包含 UnityHub 配置")


if __name__ == "__main__":
    sys.exit(unittest.main())
