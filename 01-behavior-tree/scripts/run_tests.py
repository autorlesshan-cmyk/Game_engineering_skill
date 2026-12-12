#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""编译并运行行为树运行时的八套自测（跨平台，纯标准库）。

先用同目录的 unity_env.py 探测 Unity 自带的 Mono，再逐套：
    mcs -out:<临时目录>/<套件>.exe runtime/*.cs runtime/Net/*.cs tests/<套件>.cs
    mono <套件>.exe

用法：
    python scripts/run_tests.py                  # macOS / Linux 常用 python3
    python scripts/run_tests.py --keep           # 保留临时 exe，便于排查
    python scripts/run_tests.py --only BtSelfTest,SkillSelfTest
    python scripts/run_tests.py --json           # 机器可读汇总

退出码：0 = 八套全部 ALL PASS 且断言数符合预期；1 = 有失败；2 = 找不到 Mono 工具链。
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RUNTIME_DIR = os.path.join(ROOT, "runtime")
TESTS_DIR = os.path.join(ROOT, "tests")

SUITES = [
    ("BtSelfTest", 30),
    ("SkillSelfTest", 12),
    ("ReactiveSelfTest", 8),
    ("TodoSelfTest", 9),
    ("MultiSkillSelfTest", 34),
    ("AnimEndSelfTest", 20),
    # 编辑器产物（Unity 技能编辑器生成的 skills/editor_sword_dance.json）能否被运行时加载
    ("EditorArtifactSelfTest", 14),
    # 引擎无关的多人同步：协议/服务端权威/预测回滚/乱序丢包/确定性/重连
    ("MultiplayerSelfTest", 86),
]
EXPECTED_TOTAL = sum(n for _, n in SUITES)  # 213


def _load_env_module():
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import unity_env  # noqa: F401  (同目录模块)
    return unity_env


def _cmd_for_platform(argv):
    """Windows 上 .bat 需要经 cmd /c 启动；其余直接 exec。"""
    if os.name == "nt" and argv and str(argv[0]).lower().endswith((".bat", ".cmd")):
        return ["cmd", "/c"] + list(argv)
    return list(argv)


def _child_env():
    """统一子进程的 I/O 编码：Windows 控制台默认 cp936，不固定会乱码。"""
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8:replace"
    env["PYTHONUTF8"] = "1"
    return env


def _run(argv, timeout, cwd=None):
    try:
        proc = subprocess.run(
            _cmd_for_platform(argv),
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=_child_env(),
            timeout=timeout,
        )
        return proc.returncode, proc.stdout or ""
    except subprocess.TimeoutExpired as exc:
        out = exc.output or ""
        if isinstance(out, bytes):
            out = out.decode("utf-8", "replace")
        return 124, out + "\n[timeout] 超过 %s 秒被终止\n" % timeout
    except OSError as exc:
        return 127, "[无法启动] %s: %s\n" % (argv[0], exc)


def _count_marker(text, marker):
    """按行精确统计 [PASS] / [FAIL]，兼容 \\r\\n、BOM、行首空白。"""
    count = 0
    for line in (text or "").splitlines():
        line = line.lstrip("\ufeff").strip()
        if line.startswith(marker):
            count += 1
    return count


def parse_counts(text):
    passed = _count_marker(text, "[PASS]")
    failed = _count_marker(text, "[FAIL]")
    all_pass = any(
        line.lstrip("\ufeff").strip() == "ALL PASS"
        for line in (text or "").splitlines()
    )
    return passed, failed, all_pass


def main(argv=None):
    parser = argparse.ArgumentParser(description="编译并运行八套行为树自测")
    parser.add_argument("--keep", action="store_true", help="保留临时编译产物")
    parser.add_argument("--only", default="", help="只跑指定套件，逗号分隔")
    parser.add_argument("--json", action="store_true", help="输出 JSON 汇总")
    parser.add_argument("--timeout", type=int, default=180, help="每套超时秒数（默认 180）")
    args = parser.parse_args(argv)

    try:
        unity_env = _load_env_module()
        mono = unity_env.find_mono()
    except Exception as exc:  # 导入失败也要给人话
        print("无法加载 scripts/unity_env.py：%s" % exc, file=sys.stderr)
        return 2

    print("Unity 环境探测")
    print("=" * 64)
    if not mono or not mono.get("editor"):
        print("找不到 Unity 编辑器。", file=sys.stderr)
        print("先运行：python scripts/unity_env.py", file=sys.stderr)
        return 2
    print("平台:  %s" % unity_env.PLATFORM_LABEL)
    print("Unity: %s" % mono["editor"])
    print("Mono:  %s" % (mono.get("mono_dir") or "未找到"))
    print("mcs:   %s" % (mono.get("mcs") or "未找到"))
    print("mono:  %s" % (mono.get("mono") or "未找到"))
    if not mono.get("mcs") or not mono.get("mono"):
        print("", file=sys.stderr)
        print("Mono 工具链不完整。请确认 Unity 安装完整，或用 UNITY_EDITOR_PATH 指向正确版本：", file=sys.stderr)
        print(unity_env.hint_text(), file=sys.stderr)
        return 2

    selected = [s for s in SUITES if not args.only or s[0] in {x.strip() for x in args.only.split(",")}]
    if not selected:
        print("没有匹配的套件：%s" % args.only, file=sys.stderr)
        return 2

    # runtime/ 与 runtime/Net/ 一起编译（Net 是引擎无关的多人同步层，不进 Unity 也能跑）
    runtime_sources = []
    for dirpath, _dirnames, filenames in os.walk(RUNTIME_DIR):
        for name in sorted(filenames):
            if name.endswith(".cs"):
                runtime_sources.append(os.path.join(dirpath, name))
    runtime_sources.sort()
    if not runtime_sources:
        print("runtime/ 下没有 .cs 文件：%s" % RUNTIME_DIR, file=sys.stderr)
        return 1

    work = tempfile.mkdtemp(prefix="bt-tests-")
    results = []
    print("")
    print("开始编译 / 运行（临时目录：%s）" % work)
    print("=" * 64)
    try:
        for index, (suite, expected) in enumerate(selected, 1):
            test_source = os.path.join(TESTS_DIR, suite + ".cs")
            exe = os.path.join(work, suite + ".exe")
            print("\n[%d/%d] %s" % (index, len(selected), suite))
            if not os.path.isfile(test_source):
                print("  找不到测试源文件：%s" % test_source)
                results.append({"suite": suite, "expected": expected, "passed": 0, "failed": 0,
                                "status": "FAIL", "error": "missing source", "seconds": 0.0})
                continue

            started = time.time()
            rc, build_out = _run(
                [mono["mcs"], "-out:" + exe] + runtime_sources + [test_source],
                timeout=args.timeout,
                cwd=ROOT,
            )
            if rc != 0 or not os.path.isfile(exe):
                print("  编译失败（rc=%s）" % rc)
                for line in (build_out or "").strip().splitlines()[-20:]:
                    print("  | " + line)
                results.append({"suite": suite, "expected": expected, "passed": 0, "failed": 0,
                                "status": "FAIL", "error": "compile rc=%s" % rc,
                                "seconds": round(time.time() - started, 2)})
                continue

            rc, run_out = _run([mono["mono"], exe], timeout=args.timeout, cwd=ROOT)
            elapsed = time.time() - started
            passed, failed, all_pass = parse_counts(run_out)
            ok = rc == 0 and failed == 0 and all_pass and passed == expected
            status = "PASS" if ok else "FAIL"

            # 原样输出测试明细；最后一行 ALL PASS 是既有约定
            for line in run_out.rstrip().splitlines():
                print("  " + line)
            if rc != 0:
                print("  进程退出码：%s" % rc)
            if passed != expected:
                print("  断言数异常：期望 %d，实际 %d" % (expected, passed))
            if not all_pass and failed == 0:
                print("  未出现 ALL PASS 收尾行")

            results.append({
                "suite": suite,
                "expected": expected,
                "passed": passed,
                "failed": failed,
                "status": status,
                "exit_code": rc,
                "seconds": round(elapsed, 2),
            })
    finally:
        if args.keep:
            print("\n临时文件保留在：%s" % work)
        else:
            shutil.rmtree(work, ignore_errors=True)

    total_pass = sum(r["passed"] for r in results)
    total_fail = sum(r["failed"] for r in results)
    failed_suites = [r["suite"] for r in results if r["status"] != "PASS"]

    print("")
    print("汇总")
    print("=" * 64)
    print("%-22s %6s %6s %6s  %s" % ("套件", "期望", "通过", "失败", "状态"))
    print("-" * 64)
    for r in results:
        print("%-22s %6d %6d %6d  %s" % (r["suite"], r["expected"], r["passed"], r["failed"], r["status"]))
    print("-" * 64)
    print("总计: PASS=%d FAIL=%d（期望 %d 条）" % (total_pass, total_fail, EXPECTED_TOTAL))

    ok = not failed_suites and total_pass == EXPECTED_TOTAL and total_fail == 0
    if ok:
        print("结果: ALL PASS（八套共 %d 条）" % total_pass)
    else:
        print("结果: FAIL（失败套件：%s）" % (", ".join(failed_suites) or "断言数不符"))
    if args.json:
        print(json.dumps({
            "ok": ok,
            "platform": getattr(unity_env, "PLATFORM_LABEL", sys.platform),
            "editor": mono["editor"],
            "mono_dir": mono.get("mono_dir"),
            "suites": results,
            "total_passed": total_pass,
            "total_failed": total_fail,
            "expected_total": EXPECTED_TOTAL,
        }, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    sys.exit(main())
