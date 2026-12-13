#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_all.py —— 六个 skill 包的一键验收（Windows / macOS 通用，纯标准库）。

用法：
    python verify_all.py                    # 自动定位同级目录下的六个包
    python verify_all.py --root D:\\pkgs     # 同级找不到时，指定包所在目录
    python verify_all.py --only ue-toolkit  # 只跑指定包（逗号分隔）
    python verify_all.py --out-dir D:\\out   # 指定报告输出目录

行为：
    - 用 sys.executable 启动各包脚本，不依赖 PATH 上是否存在 python3；
    - 逐包执行，记录退出码 / 输出最后 20 行 / 耗时，失败时把完整输出写进报告；
    - 缺 Unity / Blender / UE 时记为「跳过（环境项）」，不计入失败数；
      迁移包不再因「没有目标工程」跳过：不设 MIGRATE_* 时脚本会自动使用
      包内 fixture 的合成工程实跑，报告里标注「使用内置合成工程」；
      输出里出现 FAIL / 未通过 / ERROR 时仍按真实失败处理，不被环境项掩盖；
    - 生成 验证报告-<平台>-<时间>.md 与同名 .json，默认写在脚本所在目录；
    - 退出码：0 = 全部通过（跳过项不算失败），1 = 有失败 / 超时 / 找不到包。

本脚本只读：不写入任何包内文件。各包自测脚本可能按自身设计更新自己的
evidence/ 日志或临时目录，那是包本身的行为，不是本工具所为。
"""

import argparse
import json
import locale
import os
import platform
import queue
import re
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime

VERSION = "1.2"
SCHEMA = "skill-verify-kit/1"
KIT_DIR = os.path.dirname(os.path.abspath(__file__))

TAIL_LINES = 20
DEFAULT_TIMEOUT = 1800          # 单步默认上限（秒）
APPENDIX_LIMIT = 2_000_000      # 单个失败包写入报告的字符上限
STORE_LIMIT = 40_000_000        # 单个步骤最多保留的字符数

# ---------------------------------------------------------------------------
# 包清单
# ---------------------------------------------------------------------------

PACKAGES = [
    {
        "id": "behavior-skill-v2",
        "title": "行为树运行时（六套自测）",
        "script": "scripts/run_tests.py",
        "args": [],
        "timeout": 900,
        "kind": "asserts",
        "expected": 113,
        "expect_label": "条断言",
    },
    {
        "id": "monster-complete-migration-v2",
        "title": "怪物迁移包（安装 / 回滚 / 依赖拒绝）",
        "script": "scripts/verify_install.py",
        "args": [],
        "timeout": 2700,
        "kind": "asserts",
        "expected": 88,
        "expect_label": "条断言",
    },
    {
        "id": "plan-to-playable-whitebox-v2",
        "title": "白盒接口自测",
        "script": "scripts/selftest.py",
        "args": [],
        "timeout": 300,
        "kind": "cases",
        "expected": 8,
        "expect_label": "条用例",
    },
    {
        "id": "natural-language-game-art-v2",
        "title": "自然语言生成美术（配方自测 + Blender 探测）",
        "script": "scripts/selftest.py",
        "args": [],
        "timeout": 300,
        "kind": "cases",
        "expected": 6,
        "expect_label": "条用例",
    },
    {
        "id": "ue-toolkit",
        "title": "UE 工具包（环境探测）",
        "script": "scripts/ue_env.py",
        "args": [],
        "timeout": 180,
        "kind": "ue",
        "expected": None,
        "expect_label": "",
    },
    {
        "id": "experiment-env-isolation-skill",
        "title": "实验环境隔离（两个分发包哈希校验）",
        "script": "scripts/check_dist.py",
        "args": [],
        "timeout": 600,
        "kind": "dist",
        "expected": None,
        "expect_label": "",
    },
]

FAIL_STATUSES = ("FAIL", "TIMEOUT", "ERROR", "MISSING")

# 环境缺失（不是断言失败）的识别规则：退出码非 0 且输出命中关键词时记为跳过。
# 真正的断言失败词优先级更高，避免把真实失败误判成「环境项」。
HARD_FAIL_MARKERS = ("FAIL", "未通过", "ERROR")
ENV_SKIP_RULES = (
    (
        ("找不到 Unity", "未找到 Unity", "先运行：python scripts/unity_env.py"),
        "找不到 Unity 编辑器",
    ),
    (("找不到 Blender", "未找到 Blender"), "找不到 Blender"),
    (("未找到 UE", "找不到 UE"), "未找到 UE"),
)


def env_skip_reason(text):
    """输出像环境缺失时返回原因；有真实失败痕迹或关键词不匹配时返回 None。

    保守原则：只要出现 FAIL / 未通过 / ERROR，就按真实失败处理，
    即使同一段输出里也出现了「找不到 Unity」这类环境关键词。
    """
    text = text or ""
    if any(marker in text for marker in HARD_FAIL_MARKERS):
        return None
    for keywords, reason in ENV_SKIP_RULES:
        if any(keyword in text for keyword in keywords):
            return reason
    return None


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------


def now_local():
    return datetime.now().astimezone()


def fmt_duration(seconds):
    if seconds is None:
        return "—"
    if seconds < 60:
        return "%.1f 秒" % seconds
    minutes, sec = divmod(int(round(seconds)), 60)
    if minutes < 60:
        return "%d 分 %02d 秒" % (minutes, sec)
    hours, minutes = divmod(minutes, 60)
    return "%d 时 %02d 分" % (hours, minutes)


def md_escape(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def platform_friendly():
    if os.name == "nt":
        return "Windows"
    if sys.platform == "darwin":
        return "macOS"
    if sys.platform.startswith("linux"):
        return "Linux"
    return platform.system()


def write_text(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _decode(raw, fallback_encoding):
    for encoding in ("utf-8", fallback_encoding):
        if not encoding:
            continue
        try:
            return raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", "replace")


def _popen(argv, cwd, env):
    kwargs = dict(
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        cwd=cwd,
        env=env,
        bufsize=-1,
    )
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen(argv, **kwargs)


def _kill_tree(proc):
    """超时后连同子进程（Unity 等）一起结束。"""
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=30,
            )
        else:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            except Exception:
                proc.terminate()
    except Exception:
        try:
            proc.terminate()
        except Exception:
            pass
    try:
        proc.wait(timeout=20)
        return
    except Exception:
        pass
    try:
        if os.name != "nt":
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        else:
            proc.kill()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# 执行一个步骤
# ---------------------------------------------------------------------------


def run_step(step, printer):
    started = time.monotonic()
    argv = step["argv"]
    cwd = step["cwd"]
    timeout = step["timeout"]

    printer("")
    printer("▶ %s" % step["display"])
    printer("  目录：%s" % cwd)

    env = os.environ.copy()
    # 让子进程的中文输出稳定为 UTF-8，同时实时刷新，便于本工具逐行读取。
    env["PYTHONIOENCODING"] = "utf-8:replace"
    env["PYTHONUTF8"] = "1"
    env["PYTHONUNBUFFERED"] = "1"

    fallback = locale.getpreferredencoding(False) or "utf-8"
    kind = step["kind"]
    result = {
        "package": step["package"],
        "title": step["title"],
        "kind": step["kind"],
        "display": step["display"],
        "command": step["display"],
        "cwd": cwd,
        "argv": list(argv),
        "expected": step.get("expected"),
        "expect_label": step.get("expect_label") or "",
        "exit": None,
        "status": "ERROR",
        "duration": None,
        "timed_out": False,
        "error": None,
        "summary": "",
        "synthetic": False,
        "lines": [],
        "text": "",
    }

    try:
        proc = _popen(argv, cwd, env)
    except OSError as exc:
        result["duration"] = time.monotonic() - started
        result["error"] = "%s: %s" % (type(exc).__name__, exc)
        result["lines"] = ["[启动失败] " + result["error"]]
        result["summary"] = "无法启动进程"
        printer("  ✗ 启动失败：%s" % result["error"])
        return result

    line_queue = queue.Queue()

    def reader():
        try:
            for raw in proc.stdout:
                line_queue.put(raw)
        except Exception:
            pass
        finally:
            try:
                line_queue.put(None)
            except Exception:
                pass

    thread = threading.Thread(target=reader, name="reader-%s" % step["package"], daemon=True)
    thread.start()

    stored = []
    stored_chars = 0
    deadline = time.monotonic() + timeout
    timed_out = False

    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            timed_out = True
            _kill_tree(proc)
            break
        try:
            raw = line_queue.get(timeout=min(remaining, 1.0))
        except queue.Empty:
            if proc.poll() is not None and not thread.is_alive():
                break
            continue
        if raw is None:
            break
        text = _decode(raw, fallback).rstrip("\r\n")
        result["lines"].append(text)
        if len(result["lines"]) > 50000:
            del result["lines"][:10000]
            result["lines_truncated_tail"] = True
        if stored_chars < STORE_LIMIT:
            stored.append(text)
            stored_chars += len(text) + 1
        printer("  │ " + text)

    # 超时被 kill 后，尽量把已经产生的输出收干净
    if timed_out:
        end = time.monotonic() + 5
        while time.monotonic() < end:
            try:
                raw = line_queue.get(timeout=0.2)
            except queue.Empty:
                if not thread.is_alive():
                    break
                continue
            if raw is None:
                break
            text = _decode(raw, fallback).rstrip("\r\n")
            result["lines"].append(text)
            if stored_chars < STORE_LIMIT:
                stored.append(text)
                stored_chars += len(text) + 1
            printer("  │ " + text)

    try:
        proc.wait(timeout=10)
    except Exception:
        pass
    try:
        proc.stdout.close()
    except Exception:
        pass
    thread.join(timeout=3)

    rc = proc.poll()
    result["duration"] = time.monotonic() - started
    result["exit"] = rc
    result["timed_out"] = timed_out
    result["text"] = "\n".join(stored)
    if timed_out:
        result["status"] = "TIMEOUT"
        result["summary"] = "超过 %d 秒时限，已终止" % timeout
    elif rc == 0:
        result["status"] = "PASS"
    else:
        reason = env_skip_reason(result["text"])
        if reason:
            # Unity / Blender / UE 缺失：是环境项，不是包坏了。
            # （目标工程缺失不再算环境项：迁移包会用内置合成工程实跑。）
            result["status"] = "SKIP"
            result["env_skip"] = True
            result["env_skip_reason"] = reason
            result["summary"] = "环境项：%s（不算失败）" % reason
        else:
            result["status"] = "FAIL"
            result["summary"] = "退出码 %s" % rc

    # 迁移包在不设 MIGRATE_* 时会用包内合成工程实跑，报告里必须说清楚。
    result["synthetic"] = "内置最小工程（合成，非真实项目）" in result["text"]

    if result["status"] in ("PASS", "FAIL"):
        summary, extra = summarize(result)
        result["summary"] = summary
        if result["status"] == "PASS" and extra:
            result["status"] = "FAIL"
            result["error"] = extra
            result["summary"] = extra

    if result["status"] == "PASS" and result["synthetic"]:
        suffix = "使用内置合成工程"
        result["summary"] = (result["summary"] + "；" + suffix) if result["summary"] else suffix

    printer("  → %s：%s（%s）" % (result["status"], result["summary"] or "—", fmt_duration(result["duration"])))
    return result


# ---------------------------------------------------------------------------
# 结果摘要
# ---------------------------------------------------------------------------


def count_case_lines(text):
    passed = len(re.findall(r"^\[PASS\]", text, re.M))
    failed = len(re.findall(r"^\[FAIL\]", text, re.M))
    return passed, failed


def summarize(result):
    """返回 (摘要文本, 额外校验失败原因或 None)。"""
    text = result["text"]
    kind = result["kind"]
    expected = result.get("expected")
    label = result.get("expect_label") or ""

    if kind == "asserts":
        match = re.search(r"PASS=(\d+)\s*FAIL=(\d+)", text)
        if match:
            passed, failed = int(match.group(1)), int(match.group(2))
            total = passed + failed
            summary = "%d/%d 条断言通过" % (passed, total)
            if failed:
                summary += "（%d 条失败）" % failed
            if expected is not None and total < expected:
                return summary, "断言数少于预期（预期 %d %s，实际 %d）" % (expected, label, total)
            return summary, None
        return "未识别到断言统计", None

    if kind == "cases":
        passed, failed = count_case_lines(text)
        total = passed + failed
        summary = "%d/%d 用例通过" % (passed, total) if total else "未识别到用例输出"
        if expected is not None and total < expected:
            return summary, "用例数少于预期（预期 %d %s，实际跑出 %d）" % (expected, label, total)
        if failed:
            return summary, "%d 条用例失败" % failed
        return summary, None

    if kind == "ue":
        version = re.search(r"^版本:\s*(\S+)", text, re.M)
        name = re.search(r"^UnrealEditor-Cmd:\s*(.+)$", text, re.M)
        if version:
            return "UE %s 已找到" % version.group(1).strip(), None
        if name:
            return "UE 已找到（版本未知）", None
        return "未找到 UE（不影响其他包）", None

    if kind == "dist":
        match = re.search(r"结果：(\d+)/(\d+) 一致", text)
        if match:
            matched, total = int(match.group(1)), int(match.group(2))
            return "%d/%d 个文件与清单一致" % (matched, total), None
        return "未识别到校验结论", None

    return "", None


# ---------------------------------------------------------------------------
# 环境探测
# ---------------------------------------------------------------------------


def probe_detail(raw):
    """从探测脚本的输出里挑一行最像结论的文本。"""
    lines = [line.strip() for line in (raw or "").splitlines() if line.strip()]
    for line in lines:
        if line.startswith(("未找到", "找不到", "没有找到", "FATAL", "错误")):
            return line[:300]
    return (lines[-1] if lines else "探测失败")[:300]


def probe_json_any(raw):
    """探测脚本即使退出码非 0 也可能输出一行 JSON（如带 scanned 的失败详情）。"""
    for line in reversed((raw or "").splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            return json.loads(line)
        except ValueError:
            continue
    return None


def probe_script(pkg_dirs, relative, args, timeout=90):
    """运行某包里的探测脚本（--json），返回 (ok, data, raw_text, script_path, error)。"""
    for pkg_id, pkg_dir in pkg_dirs:
        path = os.path.join(pkg_dir, relative)
        if not os.path.isfile(path):
            continue
        argv = [sys.executable, path] + list(args)
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8:replace"
        env["PYTHONUTF8"] = "1"
        try:
            proc = subprocess.run(
                argv,
                cwd=pkg_dir,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                timeout=timeout,
                env=env,
            )
        except Exception as exc:
            return False, None, "", path, "%s: %s" % (type(exc).__name__, exc)
        raw = _decode(proc.stdout or b"", locale.getpreferredencoding(False) or "utf-8")
        data = None
        if proc.returncode == 0:
            for line in reversed(raw.splitlines()):
                line = line.strip()
                if line.startswith("{"):
                    try:
                        data = json.loads(line)
                        break
                    except ValueError:
                        continue
        return data is not None, data, raw, path, None
    return False, None, "", None, "未找到探测脚本 %s" % relative


def collect_environment(pkg_dirs, printer):
    env = {}

    unity = {"found": False, "component": "Unity", "detail": "未找到 unity_env.py（跳过）"}
    ok, data, raw, path, error = probe_script(pkg_dirs, "scripts/unity_env.py", ["--json"], timeout=90)
    if path and ok and data:
        unity = {
            "found": bool(data.get("ok")),
            "component": "Unity",
            "version": data.get("version"),
            "path": data.get("editor"),
            "install_root": data.get("install_root"),
            "mono_dir": data.get("mono_dir"),
            "source": data.get("source"),
            "probe": path,
            "raw": data,
        }
    elif path:
        unity["detail"] = probe_detail(raw)
        unity["probe"] = path
        failed = probe_json_any(raw)
        if failed and failed.get("scanned"):
            unity["scanned"] = failed["scanned"]
            unity["detail"] = "%s（已扫描 %d 处；可设置 UNITY_EDITOR_PATH 后重跑）" % (
                unity["detail"], len(failed["scanned"]))
    env["unity"] = unity

    blender = {"found": False, "component": "Blender", "detail": "未找到 blender_env.py（跳过）"}
    ok, data, raw, path, error = probe_script(pkg_dirs, "scripts/blender_env.py", ["--json"], timeout=90)
    if path and ok and data:
        blender = {
            "found": bool(data.get("ok")),
            "component": "Blender",
            "version": data.get("version"),
            "path": data.get("blender"),
            "source": data.get("source"),
            "probe": path,
            "raw": data,
        }
    elif path:
        blender["detail"] = probe_detail(raw)
        blender["probe"] = path
    env["blender"] = blender

    ue = {"found": False, "component": "Unreal Engine", "detail": "未找到 ue_env.py（跳过）"}
    ok, data, raw, path, error = probe_script(pkg_dirs, "scripts/ue_env.py", ["--json"], timeout=90)
    if path and ok and data:
        ue = {
            "found": bool(data.get("ok")),
            "component": "Unreal Engine",
            "version": data.get("version"),
            "path": data.get("editor"),
            "root": data.get("root"),
            "source": data.get("source"),
            "probe": path,
            "raw": data,
        }
    elif path:
        ue["detail"] = probe_detail(raw)
        ue["probe"] = path
    env["ue"] = ue
    return env


# ---------------------------------------------------------------------------
# 目录定位
# ---------------------------------------------------------------------------


def candidate_bases(root):
    bases = [os.path.dirname(KIT_DIR)]
    if root:
        bases.append(os.path.abspath(os.path.expanduser(root)))
    cwd = os.getcwd()
    if os.path.realpath(cwd) != os.path.realpath(KIT_DIR):
        bases.append(cwd)
    out = []
    seen = set()
    for base in bases:
        if not base or not os.path.isdir(base):
            continue
        real = os.path.realpath(base)
        if real in seen:
            continue
        seen.add(real)
        out.append(os.path.abspath(base))
    return out


def find_packages(bases):
    dirs = []
    for spec in PACKAGES:
        hit = None
        for base in bases:
            candidate = os.path.join(base, spec["id"])
            if os.path.isdir(candidate):
                hit = candidate
                break
        if hit:
            dirs.append((spec["id"], hit))
    return dirs


def find_dist_bundles(bases):
    bundles = []
    seen = set()
    for base in bases:
        try:
            names = sorted(os.listdir(base))
        except OSError:
            continue
        for name in names:
            # Windows 解压可能把中文目录名弄乱码，因此也接受 ASCII 别名（dist-tool-*）
            if not (name.startswith("实验工具分发包") or name.lower().startswith("dist-tool")):
                continue
            path = os.path.join(base, name)
            if not os.path.isdir(path):
                continue
            manifest = os.path.join(path, "分发校验清单.json")
            if not os.path.isfile(manifest):
                continue
            real = os.path.realpath(path)
            if real in seen:
                continue
            seen.add(real)
            bundles.append(path)
    return bundles


# ---------------------------------------------------------------------------
# 步骤构建
# ---------------------------------------------------------------------------


def rel_display(path, cwd):
    try:
        rel = os.path.relpath(path, cwd)
    except Exception:
        rel = path
    if rel.startswith(".."):
        return path
    return rel.replace(os.sep, "/")


def build_steps(spec, pkg_dir, bases, cli_timeout, pkg_dirs, printer):
    script = os.path.join(pkg_dir, spec["script"])
    timeout = cli_timeout or spec["timeout"]
    if not os.path.isfile(script):
        return [{
            "package": spec["id"],
            "title": spec["title"],
            "kind": spec["kind"],
            "display": "python %s" % spec["script"],
            "cwd": pkg_dir,
            "argv": [],
            "timeout": timeout,
            "expected": spec["expected"],
            "expect_label": spec["expect_label"],
            "skip": True,
            "status": "MISSING",
            "summary": "包内缺少入口脚本 %s" % spec["script"],
            "error": "缺少入口脚本 %s" % script,
            "exit": None,
            "duration": 0.0,
            "timed_out": False,
            "lines": ["[缺少入口脚本] %s" % script],
            "text": "",
        }]

    if spec["kind"] == "dist":
        bundles = find_dist_bundles(bases)
        if not bundles:
            return [{
                "package": spec["id"],
                "title": spec["title"],
                "kind": "dist",
                "display": "python %s <分发包>" % spec["script"],
                "cwd": pkg_dir,
                "argv": [],
                "timeout": timeout,
                "expected": None,
                "expect_label": "",
                "skip": True,
                "status": "SKIP",
                "summary": "未找到分发包目录（实验工具分发包*/）",
                "error": None,
                "exit": None,
                "duration": 0.0,
                "timed_out": False,
                "lines": ["[跳过] 同级目录下没有带 分发校验清单.json 的“实验工具分发包*”目录。"],
                "text": "",
            }]
        steps = []
        for bundle in bundles:
            rel = os.path.basename(bundle.rstrip(os.sep))
            steps.append({
                "package": spec["id"],
                "title": spec["title"],
                "kind": "dist",
                "display": "python %s %s" % (spec["script"], rel),
                "cwd": pkg_dir,
                "argv": [sys.executable, script, bundle],
                "timeout": timeout,
                "expected": None,
                "expect_label": "",
                "bundle": bundle,
            })
        return steps

    return [{
        "package": spec["id"],
        "title": spec["title"],
        "kind": spec["kind"],
        "display": "python %s" % spec["script"],
        "cwd": pkg_dir,
        "argv": [sys.executable, script] + list(spec["args"]),
        "timeout": timeout,
        "expected": spec["expected"],
        "expect_label": spec["expect_label"],
    }]


# ---------------------------------------------------------------------------
# 报告
# ---------------------------------------------------------------------------


def status_icon(status):
    return {
        "PASS": "✅ 通过",
        "FAIL": "❌ 失败",
        "TIMEOUT": "⏱ 超时",
        "ERROR": "⚠️ 无法执行",
        "MISSING": "❌ 缺失",
        "SKIP": "⏭ 跳过",
    }.get(status, status)


def env_row(component, label):
    if not component or not component.get("found"):
        detail = (component or {}).get("detail") or "未找到"
        detail = detail if len(detail) <= 160 else detail[:157] + "…"
        return "| %s | ❌ 未找到 | — | — | %s |" % (label, md_escape(detail))
    version = component.get("version") or "未知"
    path = component.get("path") or component.get("root") or "—"
    source = component.get("source") or "—"
    return "| %s | ✅ 找到 | %s | `%s` | %s |" % (
        label, md_escape(version), md_escape(path), md_escape(source))


def build_markdown(ctx):
    lines = []
    add = lines.append
    packages = ctx["packages"]
    totals = ctx["totals"]
    ok = ctx["ok"]

    add("# Skill 一键验收报告")
    add("")
    add("- 生成时间：%s" % ctx["generated_local"])
    add("- 平台：%s %s（%s）" % (ctx["host"]["os"], ctx["host"]["release"], ctx["host"]["machine"]))
    add("- Python：%s（`%s`）" % (ctx["host"]["python"], ctx["host"]["python_executable"]))
    add("- 扫描根目录：%s" % "、".join("`%s`" % p for p in ctx["bases"]))
    add("- 验收结论：**%d 通过 / %d 失败 / %d 跳过**" % (totals["pass"], totals["fail"], totals["skip"]))
    add("- 总耗时：%s" % fmt_duration(ctx["duration"]))
    add("")
    synthetic_steps = [
        step for pkg in packages for step in pkg["steps"] if step.get("synthetic")
    ]
    if ok and totals["skip"]:
        add("> 可执行的项全部通过；有 %d 项因本机缺少前置目录 / 工具而跳过，详情见下表。" % totals["skip"])
    elif ok:
        add("> 六项全部通过。")
    else:
        add("> ⚠️ 有失败项。失败包的完整输出见文末附录，可直接把本文件发回。")
    if synthetic_steps:
        add("")
        add("> **数据源说明：迁移包使用「内置合成工程」实跑（合成，非真实项目）。**"
            " 这些断言验证的是安装 / 回滚 / 依赖拒绝逻辑，**不代表**真实 Unity 工程已完成迁移验收。")
    add("")

    add("## 1. 环境探测")
    add("")
    add("| 组件 | 结果 | 版本 | 路径 | 来源 |")
    add("|---|---|---|---|---|")
    env = ctx["environment"]
    add(env_row(env.get("unity"), "Unity"))
    add(env_row(env.get("blender"), "Blender"))
    add(env_row(env.get("ue"), "Unreal Engine"))
    add("")
    add("> Unity 复用 `behavior-skill-v2/scripts/unity_env.py`（找不到就跳过），"
        "Blender 复用 `natural-language-game-art-v2/scripts/blender_env.py`，"
        "UE 复用 `ue-toolkit/scripts/ue_env.py`。探测不到只影响对应包，不改变其他包的结论。")
    add("")
    unity_env = env.get("unity") or {}
    if not unity_env.get("found") and unity_env.get("scanned"):
        scanned = list(unity_env["scanned"])
        add("### Unity 扫描记录（共 %d 处）" % len(scanned))
        add("")
        for item in scanned[:80]:
            add("- `%s`" % md_escape(item))
        if len(scanned) > 80:
            add("- …（其余 %d 处从略）" % (len(scanned) - 80))
        add("")
        add("> 如果 Unity 装在上述列表之外，设置 `UNITY_EDITOR_PATH=<Unity.exe 完整路径>` "
            "（PowerShell：`$env:UNITY_EDITOR_PATH = \"C:\\...\\Unity.exe\"`）后重跑。")
        add("")

    add("## 2. 逐包结果")
    add("")
    add("| 包 | 命令 | 结果 | 耗时 |")
    add("|---|---|---|---|")
    for pkg in packages:
        if not pkg["steps"]:
            add("| %s | — | ❌ 未找到包目录 | — |" % md_escape(pkg["id"]))
            continue
        for step in pkg["steps"]:
            cell = status_icon(step["status"])
            if step.get("summary"):
                cell += "<br>" + md_escape(step["summary"])
            add("| %s | `%s` | %s | %s |" % (
                md_escape(pkg["id"]),
                md_escape(step["display"]),
                cell,
                fmt_duration(step.get("duration")),
            ))
    add("")

    add("## 3. 逐包详情")
    add("")
    for pkg in packages:
        add("### %s — %s" % (pkg["id"], status_icon(pkg["status"])))
        add("")
        add("- 说明：%s" % pkg["title"])
        add("- 目录：`%s`" % (pkg["dir"] or "（未找到）"))
        if pkg.get("summary"):
            add("- 摘要：%s" % pkg["summary"])
        add("")
        for index, step in enumerate(pkg["steps"], 1):
            multi = len(pkg["steps"]) > 1
            add("#### %s%s — %s" % ("步骤 %d：" % index if multi else "", step["display"], status_icon(step["status"])))
            add("")
            add("- 命令：`%s`" % step["display"])
            add("- 工作目录：`%s`" % step["cwd"])
            add("- 退出码：%s" % ("—" if step.get("exit") is None else step["exit"]))
            add("- 耗时：%s" % fmt_duration(step.get("duration")))
            if step.get("summary"):
                add("- 结论：%s" % step["summary"])
            if step.get("synthetic"):
                add("- 数据源：**内置合成工程**（`fixtures/minimal-project` + `fixtures/verify-harness`，"
                    "合成，非真实项目）")
            if step.get("error"):
                add("- 额外校验：%s" % step["error"])
            add("")
            tail = (step.get("lines") or [])[-TAIL_LINES:]
            if tail:
                add("最后 %d 行输出：" % min(TAIL_LINES, len(step.get("lines") or [])))
                add("")
                add("````text")
                lines.extend(tail)
                add("````")
                add("")

    add("## 4. 失败详情（完整输出）")
    add("")
    failed_steps = [(pkg, step) for pkg in packages for step in pkg["steps"] if step["status"] in FAIL_STATUSES]
    if not failed_steps:
        add("无失败项。")
        add("")
    else:
        for pkg, step in failed_steps:
            add("### %s — %s" % (pkg["id"], status_icon(step["status"])))
            add("")
            add("- 命令：`%s`" % step["display"])
            add("- 工作目录：`%s`" % step["cwd"])
            add("- 退出码：%s，耗时：%s" % (
                "—" if step.get("exit") is None else step["exit"], fmt_duration(step.get("duration"))))
            if step.get("error"):
                add("- 原因：%s" % step["error"])
            add("")
            text = step.get("text") or ""
            truncated = False
            if len(text) > APPENDIX_LIMIT:
                text = text[-APPENDIX_LIMIT:]
                truncated = True
            add("````text")
            add(text if text.strip() else "（无输出）")
            add("````")
            if truncated:
                add("")
                add("> 输出过长，这里只保留最后 %d 个字符。原始日志请在本机重新运行该包脚本查看。" % APPENDIX_LIMIT)
            add("")

    add("## 5. 说明")
    add("")
    add("- 本工具只读：不修改任何包的源码、清单或配置；各包自测脚本可能按自身设计写入自己的 `evidence/` 或临时目录，属于包本身的行为。")
    add("- 迁移包在机器上没有可用 Unity 工程时，会自动用包内 `fixtures/` 的**合成最小工程**实跑，"
        "结果标注为「使用内置合成工程」；它不写入真实工程证据日志，不等同于真实项目验收。"
        "显式设置 `MIGRATE_SOURCE` / `MIGRATE_TARGET` 时仍按真实工程跑。")
    add("- 所有子进程都用当前解释器 `sys.executable` 启动，不依赖系统里是否存在 `python3` 命令。")
    add("- 退出码：0 = 全部通过（跳过项不算失败）；1 = 有失败 / 超时 / 找不到包。")
    add("- `--only <包名>` 可单独重跑某个包，`--root <目录>` 可指定包所在目录。")
    add("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="六个 skill 包的一键验收（Windows / macOS，纯标准库）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--root", default=None, help="包所在目录（同级目录找不到时使用）")
    parser.add_argument("--out-dir", default=KIT_DIR, help="报告输出目录（默认脚本所在目录）")
    parser.add_argument("--timeout", type=int, default=None, help="单步超时秒数（覆盖各包默认值）")
    parser.add_argument("--only", default=None, help="只跑指定包，逗号分隔")
    args = parser.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    printer = lambda message="": print(message, flush=True)

    started = time.monotonic()
    generated = now_local()
    bases = candidate_bases(args.root)
    pkg_dirs = find_packages(bases)

    wanted = None
    if args.only:
        wanted = {item.strip() for item in args.only.split(",") if item.strip()}

    printer("=" * 68)
    printer("skill-verify-kit v%s｜一键验收" % VERSION)
    printer("Python %s（%s）" % (platform.python_version(), sys.executable))
    printer("平台：%s %s（%s）" % (platform_friendly(), platform.release(), platform.machine()))
    printer("扫描根目录：")
    for base in bases:
        printer("  - %s" % base)
    printer("=" * 68)

    if not pkg_dirs:
        printer("")
        printer("✗ 没有找到任何一个包目录。")
        printer("  请把 skill-verify-kit 与六个包放在同一层目录，或用 --root <目录> 指定。")
        return finish_no_packages(bases, started, args)

    for pkg_id, pkg_dir in pkg_dirs:
        printer("  ✓ 找到 %s：%s" % (pkg_id, pkg_dir))
    missing = [
        spec["id"] for spec in PACKAGES
        if spec["id"] not in dict(pkg_dirs) and (not wanted or spec["id"] in wanted)
    ]
    if missing:
        printer("  ✗ 缺失：%s" % "、".join(missing))
    printer("")

    printer("探测环境（Unity / Blender / UE）…")
    environment = collect_environment(pkg_dirs, printer)
    for key, label in (("unity", "Unity"), ("blender", "Blender"), ("ue", "UE")):
        item = environment.get(key) or {}
        if item.get("found"):
            printer("  ✓ %s %s：%s" % (label, item.get("version") or "", item.get("path") or item.get("root") or ""))
        else:
            printer("  – %s：%s" % (label, item.get("detail") or "未找到"))
    printer("")

    results = []
    packages = []
    for spec in PACKAGES:
        if wanted and spec["id"] not in wanted:
            continue
        pkg_dir = dict(pkg_dirs).get(spec["id"])
        pkg_entry = {
            "id": spec["id"],
            "title": spec["title"],
            "dir": pkg_dir,
            "status": "MISSING",
            "summary": "",
            "steps": [],
        }
        if not pkg_dir:
            pkg_entry["summary"] = "同级目录与 --root 下都没有找到该包"
            packages.append(pkg_entry)
            continue

        steps = build_steps(spec, pkg_dir, bases, args.timeout, pkg_dirs, printer)
        for step in steps:
            if step.get("skip"):
                results.append(step)
                pkg_entry["steps"].append(step)
                continue
            step_result = run_step(step, printer)
            results.append(step_result)
            pkg_entry["steps"].append(step_result)

        statuses = [step["status"] for step in pkg_entry["steps"]]
        if not statuses:
            pkg_entry["status"] = "MISSING"
        elif any(status in FAIL_STATUSES for status in statuses):
            pkg_entry["status"] = "FAIL" if "FAIL" in statuses else (
                "TIMEOUT" if "TIMEOUT" in statuses else ("MISSING" if "MISSING" in statuses else "ERROR"))
        elif all(status == "SKIP" for status in statuses):
            pkg_entry["status"] = "SKIP"
        else:
            pkg_entry["status"] = "PASS"

        summaries = [step.get("summary") for step in pkg_entry["steps"] if step.get("summary")]
        pkg_entry["summary"] = "；".join(summaries)
        packages.append(pkg_entry)

    totals = {"pass": 0, "fail": 0, "skip": 0, "packages": len(packages)}
    for pkg in packages:
        if pkg["status"] == "PASS":
            totals["pass"] += 1
        elif pkg["status"] == "SKIP":
            totals["skip"] += 1
        else:
            totals["fail"] += 1

    ok = all(pkg["status"] in ("PASS", "SKIP") for pkg in packages) and bool(packages)
    duration = time.monotonic() - started

    ctx = {
        "generated_local": generated.strftime("%Y-%m-%d %H:%M:%S %z"),
        "host": {
            "os": platform_friendly(),
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "python_executable": sys.executable,
        },
        "bases": bases,
        "environment": environment,
        "results": results,
        "packages": packages,
        "totals": totals,
        "ok": ok,
        "duration": duration,
    }

    platform_label = platform_friendly()
    stamp = generated.strftime("%Y%m%d-%H%M%S")
    out_dir = os.path.abspath(os.path.expanduser(args.out_dir))
    md_path = os.path.join(out_dir, "验证报告-%s-%s.md" % (platform_label, stamp))
    json_path = os.path.join(out_dir, "验证报告-%s-%s.json" % (platform_label, stamp))

    markdown = build_markdown(ctx)

    payload = {
        "schema": SCHEMA,
        "tool": {"name": "skill-verify-kit", "version": VERSION, "script": os.path.abspath(__file__)},
        "generated_at": generated.isoformat(timespec="seconds"),
        "generated_at_local": ctx["generated_local"],
        "host": ctx["host"],
        "roots": bases,
        "environment": environment,
        "results": [],
        "packages": packages,
        "totals": totals,
        "ok": ok,
        "exit_code": 0 if ok else 1,
        "duration_sec": round(duration, 3),
        "report": {"markdown": md_path, "json": json_path},
    }
    payload_packages = []
    for pkg in packages:
        clean = {key: value for key, value in pkg.items() if key != "steps"}
        clean["steps"] = [
            {key: value for key, value in step.items() if key not in ("text", "argv", "lines")}
            for step in pkg["steps"]
        ]
        payload_packages.append(clean)
    payload["packages"] = payload_packages

    for step in results:
        entry = {key: value for key, value in step.items() if key not in ("text", "argv", "lines")}
        entry["output_tail"] = (step.get("lines") or [])[-TAIL_LINES:]
        if step["status"] in FAIL_STATUSES:
            entry["full_output"] = step.get("text") or ""
            entry["full_output_truncated"] = len(entry["full_output"]) > APPENDIX_LIMIT
            if entry["full_output_truncated"]:
                entry["full_output"] = entry["full_output"][-APPENDIX_LIMIT:]
        payload["results"].append(entry)
    try:
        os.makedirs(out_dir, exist_ok=True)
        write_text(md_path, markdown)
        write_text(json_path, json.dumps(payload, ensure_ascii=False, indent=2))
    except OSError as exc:
        printer("")
        printer("✗ 无法写入报告：%s" % exc)
        printer("  请用 --out-dir 指定一个可写目录后重跑，例如：")
        printer("    python verify_all.py --out-dir .")
        return 1

    printer("")
    printer("=" * 68)
    if ok:
        printer("结论：PASS（%d 通过 / 0 失败 / %d 跳过）" % (totals["pass"], totals["skip"]))
    else:
        printer("结论：FAIL（%d 通过 / %d 失败 / %d 跳过）" % (totals["pass"], totals["fail"], totals["skip"]))
        for pkg in packages:
            if pkg["status"] in FAIL_STATUSES:
                printer("  ✗ %s：%s" % (pkg["id"], pkg["status"]))
    printer("报告：")
    printer("  %s" % md_path)
    printer("  %s" % json_path)
    printer("总耗时：%s" % fmt_duration(duration))
    printer("=" * 68)
    return 0 if ok else 1


def finish_no_packages(bases, started, args):
    """一个包都没找到时也产出一份报告，方便用户直接发回。"""
    generated = now_local()
    duration = time.monotonic() - started
    platform_label = platform_friendly()
    stamp = generated.strftime("%Y%m%d-%H%M%S")
    out_dir = os.path.abspath(os.path.expanduser(args.out_dir))
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError as exc:
        print("无法创建报告目录：%s" % exc)
        return 1
    md_path = os.path.join(out_dir, "验证报告-%s-%s.md" % (platform_label, stamp))
    json_path = os.path.join(out_dir, "验证报告-%s-%s.json" % (platform_label, stamp))
    text = "\n".join([
        "# Skill 一键验收报告",
        "",
        "- 生成时间：%s" % generated.strftime("%Y-%m-%d %H:%M:%S %z"),
        "- 平台：%s %s（%s）" % (platform_friendly(), platform.release(), platform.machine()),
        "- Python：%s（`%s`）" % (platform.python_version(), sys.executable),
        "- 扫描根目录：%s" % "、".join("`%s`" % base for base in bases),
        "- 验收结论：**❌ 没有找到任何包目录**",
        "",
        "## 怎么办",
        "",
        "把 `skill-verify-kit` 和六个包目录放到同一层，例如：",
        "",
        "```text",
        "Desktop/",
        "├─ skill-verify-kit/",
        "├─ behavior-skill-v2/",
        "├─ monster-complete-migration-v2/",
        "├─ plan-to-playable-whitebox-v2/",
        "├─ natural-language-game-art-v2/",
        "├─ ue-toolkit/",
        "└─ experiment-env-isolation-skill/",
        "```",
        "",
        "或者用 `python verify_all.py --root <包所在目录>` 指定位置。",
        "",
    ])
    write_text(md_path, text)
    write_text(json_path, json.dumps({
        "schema": SCHEMA,
        "tool": {"name": "skill-verify-kit", "version": VERSION},
        "generated_at": generated.isoformat(timespec="seconds"),
        "host": {
            "os": platform_friendly(),
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "python_executable": sys.executable,
        },
        "roots": bases,
        "packages": [],
        "totals": {"pass": 0, "fail": 1, "skip": 0, "packages": 0},
        "ok": False,
        "exit_code": 1,
        "error": "no package directories found",
        "report": {"markdown": md_path, "json": json_path},
    }, ensure_ascii=False, indent=2))
    print("")
    print("已生成报告：")
    print("  %s" % md_path)
    print("  %s" % json_path)
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n已中断。")
        sys.exit(130)
