#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Windows 输出解析的回归测试（纯标准库，不需要 Windows）。

覆盖两个曾在 Windows 上暴露的问题：
1. 子进程输出是 CRLF、首行可能带 BOM、中文被错误解码成乱码时，
   run_tests.py 仍应数对每套的 [PASS] 条数（113 条）；
2. verify_all.py 的「环境项跳过」判定能识别 Windows 上的目标工程缺失，
   但不会被 FAIL / ERROR 等真实失败词带偏。

运行：
    python3 tests/test_windows_output_parse.py
"""

import importlib.util
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT_DIR = HERE.parent
PKG_ROOT = KIT_DIR.parent

RUN_TESTS_PATH = PKG_ROOT / "behavior-skill-v2" / "scripts" / "run_tests.py"
VERIFY_ALL_PATH = KIT_DIR / "verify_all.py"

SUITES = [
    ("BtSelfTest", 30),
    ("SkillSelfTest", 12),
    ("ReactiveSelfTest", 8),
    ("TodoSelfTest", 9),
    ("MultiSkillSelfTest", 34),
    ("AnimEndSelfTest", 20),
]
EXPECTED_TOTAL = sum(count for _name, count in SUITES)  # 113


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RunTestsWindowsParseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_module(RUN_TESTS_PATH, "run_tests_windows_parse_under_test")

    def test_crlf_bom_and_mojibake_count_113(self):
        """模拟 Windows：CRLF + 每套首行 BOM + UTF-8 被当 GBK 解码后的乱码。"""
        chunks = []
        for _suite, count in SUITES:
            chunks.append("\ufeff")  # 每个子进程首行的 BOM
            for index in range(count):
                # 中文乱码只是干扰项，[PASS] 标记本身仍是 ASCII
                chunks.append("[PASS] 鍓嶆憞娴嬭瘯 %d\r\n" % index)
            chunks.append("ALL PASS\r\n")
        text = "".join(chunks)

        passed, failed, all_pass = self.mod.parse_counts(text)
        self.assertEqual(EXPECTED_TOTAL, passed, "CRLF/BOM 下少算了 [PASS]")
        self.assertEqual(0, failed)
        self.assertTrue(all_pass)

    def test_cr_only_and_leading_spaces(self):
        """兼容只有 \\r 的行尾和行首空白。"""
        text = "\ufeff  [PASS] a\r [PASS] b\r  ALL PASS\r"
        passed, failed, all_pass = self.mod.parse_counts(text)
        self.assertEqual(2, passed)
        self.assertEqual(0, failed)
        self.assertTrue(all_pass)

    def test_real_failure_still_counted(self):
        text = "[PASS] a\r\n[FAIL] b  期望 1 实际 0\r\n1 FAILED\r\n"
        passed, failed, all_pass = self.mod.parse_counts(text)
        self.assertEqual(1, passed)
        self.assertEqual(1, failed)
        self.assertFalse(all_pass)


class VerifyAllEnvSkipTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_module(VERIFY_ALL_PATH, "verify_all_env_skip_under_test")

    def test_unity_missing_is_skip(self):
        text = "Unity 环境探测\r\n找不到 Unity 编辑器。\r\n先运行：python scripts/unity_env.py\r\n"
        self.assertEqual("找不到 Unity 编辑器", self.mod.env_skip_reason(text))

    def test_target_missing_is_skip(self):
        text = ("[0. 环境与基线]\r\nFATAL: 目标工程不存在：C:\\tmp\\migrate-b\r\n"
                "需要设置 MIGRATE_SOURCE / MIGRATE_TARGET 指向真实 Unity 工程\r\n")
        self.assertEqual("缺少目标工程（MIGRATE_TARGET）", self.mod.env_skip_reason(text))

    def test_real_failure_not_swallowed_by_env_keyword(self):
        text = ("找不到 Unity 编辑器。\r\n[FAIL] BtSelfTest 期望 30 实际 29\r\n"
                "结果: FAIL（失败套件：BtSelfTest）\r\n")
        self.assertIsNone(self.mod.env_skip_reason(text),
                          "真实 FAIL 不能被环境项判定吞掉")

    def test_error_marker_not_swallowed(self):
        text = "MIGRATE_TARGET 未设置\r\nERROR: 无法加载工程\r\n"
        self.assertIsNone(self.mod.env_skip_reason(text))


if __name__ == "__main__":
    sys.exit(unittest.main())
