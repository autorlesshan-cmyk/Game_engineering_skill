#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ue_env.py 的 UE_PROJECT 反查与 Windows 路径单元测试（纯标准库）。

覆盖验收要求：
  - 构造假 .uproject（含 EngineAssociation） + 注入假注册表 dict；
  - 中文 + 空格路径；
  - 正斜杠 / 反斜杠混用；
  - EngineAssociation 为 {GUID} 的源码构建；
  - Windows 注册表 InstalledDirectory -> UnrealEditor-Cmd.exe；
  - macOS 常见目录回退（不依赖真实 UE，测试里造一个假引擎目录）。

运行：
    python3 tests/test_ue_project.py
    python3 -m unittest discover -s tests -v
"""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLKIT = HERE.parent
UE_ENV_PATH = TOOLKIT / "scripts" / "ue_env.py"

_spec = importlib.util.spec_from_file_location("ue_env_under_test", str(UE_ENV_PATH))
ue_env = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ue_env)


class UProjectTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="ue_env_test_")
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def make_project(self, association="5.5", dirname="我的 项目", filename="我的项目.uproject",
                     include=True):
        base = self.tmp / dirname
        base.mkdir(parents=True, exist_ok=True)
        data = {"FileVersion": 3}
        if include:
            data["EngineAssociation"] = association
        path = base / filename
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return path

    def make_fake_engine(self, root, platform_id="darwin"):
        """造一个假的 UE 目录树，只放 UnrealEditor-Cmd 占位文件。"""
        editor = ue_env.derive_editor(str(root), platform_id)
        path = Path(editor)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/sh\n", encoding="utf-8")
        return editor


class EngineAssociationTest(UProjectTestCase):
    def test_reads_association_from_chinese_space_path(self):
        project = self.make_project("5.8", dirname="我的 项目 目录", filename="我的项目.uproject")
        association, error = ue_env.engine_association(project)
        self.assertIsNone(error)
        self.assertEqual(association, "5.8")

    def test_missing_association_reports_reason(self):
        project = self.make_project(include=False)
        association, error = ue_env.engine_association(project)
        self.assertIsNone(association)
        self.assertIn("EngineAssociation", error)

    def test_nonexistent_project_reports_reason(self):
        association, error = ue_env.engine_association(self.tmp / "不存在" / "没有.uproject")
        self.assertIsNone(association)
        self.assertIn("读不到", error)


class RegistryResolveTest(UProjectTestCase):
    def test_installed_directory_with_forward_slashes(self):
        registry = {
            "engine": {"5.5": "C:/Program Files/Epic Games/UE_5.5"},
            "builds": {},
        }
        hit = ue_env.resolve_association("5.5", registry, platform_id="win32")
        self.assertIsNotNone(hit)
        self.assertEqual(hit["root"], r"C:\Program Files\Epic Games\UE_5.5")
        self.assertEqual(
            hit["editor"],
            r"C:\Program Files\Epic Games\UE_5.5\Engine\Binaries\Win64\UnrealEditor-Cmd.exe",
        )
        self.assertEqual(hit["version"], "5.5")
        self.assertEqual(hit["source"], "registry:HKLM")

    def test_mixed_slashes_with_chinese_and_spaces(self):
        registry = {
            "engine": {"5.5": "D:/unreal engine/project\\我的项目\\UE_5.5"},
            "builds": {},
        }
        hit = ue_env.resolve_association("5.5", registry, platform_id="win32")
        self.assertEqual(hit["root"], r"D:\unreal engine\project\我的项目\UE_5.5")
        self.assertEqual(
            hit["editor"],
            r"D:\unreal engine\project\我的项目\UE_5.5\Engine\Binaries\Win64\UnrealEditor-Cmd.exe",
        )

    def test_installed_directory_dict_form(self):
        registry = {
            "engine": {"5.4": {"InstalledDirectory": "E:/Epic Games/UE_5.4"}},
            "builds": {},
        }
        hit = ue_env.resolve_association("5.4", registry, platform_id="win32")
        self.assertEqual(hit["root"], r"E:\Epic Games\UE_5.4")

    def test_guid_source_build_case_insensitive(self):
        guid_upper = "{8F3A2C1D-0000-1111-2222-333344445555}"
        registry = {
            "engine": {},
            "builds": {guid_upper: r"D:\Source\UnrealEngine"},
        }
        hit = ue_env.resolve_association(guid_upper.lower(), registry, platform_id="win32")
        self.assertIsNotNone(hit)
        self.assertEqual(hit["root"], r"D:\Source\UnrealEngine")
        self.assertEqual(
            hit["editor"],
            r"D:\Source\UnrealEngine\Engine\Binaries\Win64\UnrealEditor-Cmd.exe",
        )
        self.assertIn("Builds", hit["source"])

    def test_guid_match_ignores_outer_braces(self):
        guid = "{8F3A2C1D-0000-1111-2222-333344445555}"
        registry = {"engine": {}, "builds": {guid: r"D:\Build\UE5"}}
        hit = ue_env.resolve_association(guid.strip("{}").lower(), registry, platform_id="win32")
        self.assertIsNotNone(hit)
        self.assertEqual(hit["root"], r"D:\Build\UE5")

    def test_unknown_association_returns_none(self):
        self.assertIsNone(ue_env.resolve_association("6.0", {"engine": {}, "builds": {}}, "win32"))

    def test_engine_dir_input(self):
        self.assertEqual(
            ue_env.derive_editor(r"D:\Epic\UE_5.5\Engine", "win32"),
            r"D:\Epic\UE_5.5\Engine\Binaries\Win64\UnrealEditor-Cmd.exe",
        )

    def test_normalize_windows_path_mixed(self):
        normalized = ue_env.normalize_windows_path(
            "D:/unreal engine/project\\我的项目/我的项目.uproject"
        )
        self.assertEqual(
            str(normalized),
            r"D:\unreal engine\project\我的项目\我的项目.uproject",
        )


class FindUeFlowTest(UProjectTestCase):
    def test_ue_project_reverse_lookup_on_windows(self):
        """完整链路：UE_PROJECT -> EngineAssociation -> 假注册表 -> Win64 编辑器。"""
        project = self.make_project("5.5", dirname="我的 项目", filename="我的项目.uproject")
        expected = (
            r"D:\unreal engine\project\我的项目\UE_5.5"
            r"\Engine\Binaries\Win64\UnrealEditor-Cmd.exe"
        )
        registry = {
            "engine": {"5.5": "D:/unreal engine/project\\我的项目/UE_5.5"},
            "builds": {},
        }
        hit = ue_env.find_ue(
            env={"UE_PROJECT": str(project)},
            registry=registry,
            platform_id="win32",
            candidates=[],
            which=lambda: None,
            is_file=lambda path: path == expected,
        )
        self.assertIsNotNone(hit["editor"])
        self.assertEqual(hit["editor"], expected)
        self.assertEqual(hit["root"], r"D:\unreal engine\project\我的项目\UE_5.5")
        self.assertTrue(hit["source"].startswith("project:registry:HKLM"))
        self.assertEqual(hit["project"]["association"], "5.5")

    def test_guid_project_reverse_lookup_on_windows(self):
        guid = "{8F3A2C1D-0000-1111-2222-333344445555}"
        project = self.make_project(guid)
        expected = r"D:\Source\UnrealEngine\Engine\Binaries\Win64\UnrealEditor-Cmd.exe"
        registry = {"engine": {}, "builds": {guid: r"D:\Source\UnrealEngine"}}
        hit = ue_env.find_ue(
            env={"UE_PROJECT": str(project)},
            registry=registry,
            platform_id="win32",
            candidates=[],
            which=lambda: None,
            is_file=lambda path: path == expected,
        )
        self.assertEqual(hit["editor"], expected)
        self.assertIn("Builds", hit["source"])

    def test_env_engine_root_wins_over_project(self):
        project = self.make_project("5.5")
        env_root = r"C:\Program Files\Epic Games\UE_5.6"
        expected = env_root + r"\Engine\Binaries\Win64\UnrealEditor-Cmd.exe"
        hit = ue_env.find_ue(
            env={"UE_ENGINE_ROOT": env_root, "UE_PROJECT": str(project)},
            registry={"engine": {"5.5": r"D:\Other\UE_5.5"}, "builds": {}},
            platform_id="win32",
            candidates=[],
            which=lambda: None,
            is_file=lambda path: path == expected,
        )
        self.assertEqual(hit["source"], "env:UE_ENGINE_ROOT")
        self.assertEqual(hit["editor"], expected)

    def test_macos_common_dir_fallback_with_project(self):
        """macOS 无注册表：UE_PROJECT 的版本号用于在常见目录里挑对引擎。"""
        engine_root = self.tmp / "UE_5.8"
        editor = self.make_fake_engine(engine_root, "darwin")
        project = self.make_project("5.8")
        hit = ue_env.find_ue(
            env={"UE_PROJECT": str(project)},
            registry={"engine": {}, "builds": {}},
            platform_id="darwin",
            candidates=[str(engine_root)],
            which=lambda: None,
        )
        self.assertEqual(hit["editor"], editor)
        self.assertEqual(hit["root"], str(engine_root))
        self.assertEqual(hit["source"], "common")
        self.assertEqual(hit["project"]["association"], "5.8")

    def test_common_prefers_matching_version(self):
        root_55 = self.tmp / "UE_5.5"
        root_58 = self.tmp / "UE_5.8"
        editor_55 = self.make_fake_engine(root_55, "darwin")
        self.make_fake_engine(root_58, "darwin")
        project = self.make_project("5.5")
        hit = ue_env.find_ue(
            env={"UE_PROJECT": str(project)},
            registry={"engine": {}, "builds": {}},
            platform_id="darwin",
            candidates=[str(root_58), str(root_55)],
            which=lambda: None,
        )
        self.assertEqual(hit["editor"], editor_55)

    def test_missing_association_still_falls_back_to_common(self):
        engine_root = self.tmp / "UE_5.8"
        editor = self.make_fake_engine(engine_root, "darwin")
        project = self.make_project(include=False)
        hit = ue_env.find_ue(
            env={"UE_PROJECT": str(project)},
            registry={"engine": {}, "builds": {}},
            platform_id="darwin",
            candidates=[str(engine_root)],
            which=lambda: None,
        )
        self.assertEqual(hit["editor"], editor)
        self.assertTrue(any("EngineAssociation" in note for note in hit["notes"]))

    def test_failure_lists_scanned_paths_and_reason(self):
        project = self.make_project("5.5")
        common_dir = r"C:\Program Files\Epic Games"
        hit = ue_env.find_ue(
            env={"UE_PROJECT": str(project)},
            registry={"engine": {}, "builds": {}},
            platform_id="win32",
            candidates=[common_dir],
            which=lambda: None,
        )
        self.assertIsNone(hit["editor"])
        self.assertIn(str(project), hit["scanned"])
        self.assertIn(common_dir, hit["scanned"])
        self.assertTrue(any("EngineAssociation=5.5" in note for note in hit["notes"]))
        text = ue_env._failure_text(hit)
        self.assertIn(common_dir, text)
        self.assertIn("set UE_ENGINE_ROOT=", ue_env.hint_text("win32"))

    def test_where_is_last_resort(self):
        expected = r"C:\Tools\UE_5.5\Engine\Binaries\Win64\UnrealEditor-Cmd.exe"
        hit = ue_env.find_ue(
            env={},
            registry={"engine": {}, "builds": {}},
            platform_id="win32",
            candidates=[],
            which=lambda: expected,
            is_file=lambda path: path == expected,
        )
        self.assertEqual(hit["source"], "where")
        self.assertEqual(hit["editor"], expected)
        self.assertEqual(hit["root"], r"C:\Tools\UE_5.5")


class HintTest(unittest.TestCase):
    def test_windows_hint_contains_user_command(self):
        text = ue_env.hint_text("win32")
        self.assertIn(
            r"set UE_PROJECT=D:\unreal engine\project\我的项目\我的项目.uproject",
            text,
        )
        self.assertIn("set UE_ENGINE_ROOT=", text)

    def test_no_source_message_lists_scanned_paths(self):
        fake = {"scanned": [r"C:\Program Files\Epic Games\UE_5.5"], "notes": ["UE_PROJECT 无效"]}
        text = ue_env._failure_text(fake)
        self.assertIn(r"C:\Program Files\Epic Games\UE_5.5", text)
        self.assertIn("UE_PROJECT 无效", text)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(errors="replace")
        except Exception:
            pass
    unittest.main(verbosity=2)
