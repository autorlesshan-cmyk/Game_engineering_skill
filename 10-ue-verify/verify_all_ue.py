#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""四条 UE skill 一键验收总控：探测引擎 → 准备工程 → 编译 → 逐条验证 → 汇总报告。

流程：
  1. 探测本机 Unreal Engine（复用 ue-toolkit 的 scripts/ue_env.py：UE_ENGINE_ROOT /
     UE_PROJECT 注册表反查 / 常见安装目录 / where，找不到时优先 vendor 副本）；
  2. 把随包工程 ue-project/ 复制到本机临时目录（macOS /tmp，Windows %TEMP%），并把
     .uproject 的 EngineAssociation 改写为探测到的引擎版本（5.5 / 5.8 自动适配）；
  3. 用 Build.sh（Windows 为 Build.bat）编译 UETasksEditor，必须 -NoUBA；
     编译失败如实记录完整错误日志，不跳过；
  4. 逐条跑四个包的验证入口（每条独立日志、独立退出码）：
       01  ue-toolkit        scripts/ue_env.py + run_ue.py（生成/校验/依赖）
       02  ue-migration-skill scripts/verify_ue.py（端到端：拒绝/安装/回滚/-game 实跑）
       03  ue-art-skill      scripts/verify_ue_art.py（证据断言）
       04  ue-whitebox-skill scripts/verify_ue_whitebox.py（证据断言 + 对账）
  5. 汇总报告：四条线 PASS/FAIL 表 + 环境探测 + 完整失败输出 + 失败 API 定位
     （哪个包、哪个脚本、哪个 API），写 验证报告-<平台>-<时间>.md/.json。

所有引擎调用都把输出写进临时日志文件而不是 PIPE（UnrealTraceServer 会 fork 守护
进程并继承 stdout，用 PIPE 时进程退出后仍占着写端导致挂死——已知坑）。

用法：
    python verify_all_ue.py                     # 全流程
    python verify_all_ue.py --only 02-ue-migration   # 只跑一条线
    python verify_all_ue.py --skip-build        # 跳过编译（工程 Binaries 已存在时）
    python verify_all_ue.py --packages-dir DIR  # 四个 skill 包所在目录（默认本套件上一级）
    python verify_all_ue.py --timeout 7200      # 每条线的超时秒数
    python verify_all_ue.py --list              # 列出可 --only 的线

退出码：0 = 四条线全部 PASS；1 = 有 FAIL；2 = 环境探测/工程准备失败。
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

KIT = Path(__file__).resolve().parent
try:
    KIT_VERSION = (KIT / "VERSION").read_text(encoding="utf-8").strip()
except Exception:
    KIT_VERSION = "unknown"
sys.path.insert(0, str(KIT))

import bootstrap  # noqa: E402  复用探测/准备/编译逻辑

IS_WINDOWS = os.name == "nt"
IS_MAC = sys.platform == "darwin"
PLATFORM_LABEL = "Windows" if IS_WINDOWS else ("macOS" if IS_MAC else "Linux")

PACKAGE_NAMES = ["ue-toolkit", "ue-migration-skill", "ue-art-skill", "ue-whitebox-skill"]

# 四条线的定义（顺序即执行顺序）
LINES = [
    {
        "id": "01-ue-toolkit",
        "package": "ue-toolkit",
        "label": "UE 行为树工具链",
        "entry": "python scripts/ue_env.py + python run_ue.py <工程> <规格> /Game/AI",
        "timeout": 2700,
    },
    {
        "id": "02-ue-migration",
        "package": "ue-migration-skill",
        "label": "UE 交付迁移",
        "entry": "python scripts/verify_ue.py（UE_SOURCE=<准备工程> UE_TARGET=<临时>/ue-mig-b）",
        "timeout": 5400,
    },
    {
        "id": "03-ue-art",
        "kind": "evidence",
        "package": "ue-art-skill",
        "label": "UE 美术验收",
        "entry": "python scripts/verify_ue_art.py evidence/",
        "timeout": 600,
    },
    {
        "id": "04-ue-whitebox",
        "kind": "evidence",
        "package": "ue-whitebox-skill",
        "label": "UE 关卡白盒",
        "entry": "python scripts/verify_ue_whitebox.py --skill-root <包>",
        "timeout": 600,
    },
]

TOOLKIT_SPEC = "monster_melee.json"

# 5.5 / 5.8 已知差异风险 API（用于失败时定位）
RISK_APIS = [
    "GeometryScriptLibrary",
    "ValueOrBBKey",
    "EditorValidatorSubsystem",
    "UEditorValidatorBase",
    "DataValidation",
]


# ---------------------------------------------------------------- 基础工具
def run_cmd(argv, log_path, timeout, cwd=None, env=None):
    """输出进文件而不是 PIPE（UnrealTraceServer 挂 PIPE 的已知坑）。"""
    os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)
    with open(log_path, "wb") as out:
        try:
            proc = subprocess.run(argv, stdout=out, stderr=subprocess.STDOUT,
                                  timeout=timeout, cwd=cwd, env=env)
            return proc.returncode
        except subprocess.TimeoutExpired:
            out.write(("\n[verify_all] 超过 %d 秒被终止\n" % timeout).encode("utf-8", "replace"))
            return 124
        except OSError as exc:
            out.write(("[verify_all] 无法启动：%s\n" % exc).encode("utf-8", "replace"))
            return 127


def _decode_any(data):
    """Windows 上 UBT/控制台输出常是 GBK，先 UTF-8 再回退，别把报告写成乱码。"""
    if isinstance(data, str):
        return data
    for enc in ("utf-8", "gbk", "cp936", "latin-1"):
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", "replace")


def read_text(path, max_bytes=200 * 1024):
    """读文本日志；超长时保留头尾各一半（完整失败输出不能把报告撑爆）。"""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return ""
    if len(data) <= max_bytes:
        return _decode_any(data)
    half = max_bytes // 2
    head = _decode_any(data[:half])
    tail = _decode_any(data[-half:])
    return head + "\n……（中间 %d 字节省略）……\n" % (len(data) - max_bytes) + tail




def _error_highlights(path, limit=25):
    """从日志里挑出真正的错误行：LogPython Error / Traceback / error C#### / ERROR:。"""
    import re as _re
    text = read_text(path, max_bytes=4 * 1024 * 1024)
    pats = _re.compile(r"(LogPython: Error|Traceback \(most recent|error C\d+|ERROR:|Failed to build|Exception)")
    hits = [ln.rstrip() for ln in text.splitlines() if pats.search(ln)]
    return hits[-limit:]


def read_tail(path, lines=80):
    text = read_text(path)
    return [ln.rstrip() for ln in text.splitlines() if ln.strip()][-lines:]


def find_packages(packages_dir):
    """在 packages_dir（默认套件上一级）里定位四个 skill 包。"""
    found = {}
    for name in PACKAGE_NAMES:
        for base in (packages_dir, KIT.parent):
            cand = Path(base) / name
            if (cand / "scripts").is_dir() and (
                    (cand / "run_ue.py").is_file() or
                    (cand / "scripts" / "verify_ue.py").is_file() or
                    (cand / "scripts" / "verify_ue_art.py").is_file() or
                    (cand / "scripts" / "verify_ue_whitebox.py").is_file()):
                found[name] = cand.resolve()
                break
    return found


def base_env(ue, project_dir):
    env = os.environ.copy()
    if ue.get("root"):
        env["UE_ENGINE_ROOT"] = str(ue["root"])
        env["UE_ROOT"] = str(ue["root"])
    if ue.get("editor"):
        env["UE_BIN"] = str(ue["editor"])
    env["UE_PROJECT"] = str(Path(project_dir) / "UETasks.uproject")
    # 分发副本不含 .git：让"git tag / skills.tsv"这类仓库级断言显式跳过而不是失败
    env.setdefault("WB_NO_GIT", "1")
    return env


# ---------------------------------------------------------------- 各条线
def line_toolkit(env, project_dir, pkg, workdir, timeout, temp_base=None):
    """ue-toolkit：环境探测记录 + run_ue.py（生成 → 校验 → 依赖）。"""
    steps = []
    probe_log = workdir / "ue_env_probe.log"
    rc = run_cmd([sys.executable, str(pkg / "scripts" / "ue_env.py"), "--json"],
                 str(probe_log), 120, env=env)
    steps.append({"name": "ue_env.py 探测", "rc": rc, "log": str(probe_log)})

    spec = workdir / TOOLKIT_SPEC
    src_spec = pkg / "trees" / TOOLKIT_SPEC
    if not src_spec.is_file():
        return 2, workdir, ["随包规格缺失：%s" % src_spec], steps
    shutil.copy2(src_spec, spec)

    log_path = workdir / "run_ue.log"
    cmd = [sys.executable, str(pkg / "run_ue.py"),
           str(Path(project_dir) / "UETasks.uproject"),
           str(spec), "/Game/AI", "--timeout", "900"]
    rc = run_cmd(cmd, str(log_path), timeout, env=env)
    return rc, workdir, read_tail(log_path), steps


def line_migration(env, project_dir, pkg, workdir, timeout, temp_base):
    """ue-migration-skill：端到端 verify_ue.py，源工程 = 准备好的工程。"""
    target = Path(temp_base) / "ue-mig-b"
    env = dict(env)
    env["UE_SOURCE"] = str(project_dir)
    env["UE_TARGET"] = str(target)
    log_path = workdir / "verify_ue.log"
    cmd = [sys.executable, str(pkg / "scripts" / "verify_ue.py")]
    rc = run_cmd(cmd, str(log_path), timeout, env=env)
    return rc, workdir, read_tail(log_path), []


def line_art(env, project_dir, pkg, workdir, timeout, temp_base=None):
    """ue-art-skill：证据断言（evidence/ 下的运行产物）。"""
    log_path = workdir / "verify_ue_art.log"
    cmd = [sys.executable, str(pkg / "scripts" / "verify_ue_art.py"),
           str(pkg / "evidence"), "--log", str(log_path)]
    rc = run_cmd(cmd, str(workdir / "verify_ue_art_stdout.log"), timeout, env=env)
    return rc, workdir, read_tail(log_path), []


def line_whitebox(env, project_dir, pkg, workdir, timeout, temp_base=None):
    """ue-whitebox-skill：证据断言 + Unity 孪生计划对账（外部参照缺失时用随包参照）。"""
    env = dict(env)
    default_plan = os.path.expanduser(
        "~/Desktop/游戏技能集/01-代码/plan-to-playable-whitebox-v2/examples/real-rooms-5f/plan.json")
    kit_plan = KIT / "references" / "plan-to-playable-whitebox-v2" / "examples" / \
        "real-rooms-5f" / "plan.json"
    if not Path(default_plan).is_file() and kit_plan.is_file():
        env["WB_UNITY_PLAN"] = str(kit_plan)
    default_tsv = os.path.expanduser("~/Desktop/game-engineering-skill/skills.tsv")
    kit_tsv = KIT / "references" / "skills.tsv"
    if not Path(default_tsv).is_file() and kit_tsv.is_file():
        env["WB_SKILLS_TSV"] = str(kit_tsv)
    if not (pkg / ".git").exists():
        env["WB_NO_GIT"] = "1"
    log_path = workdir / "verify_ue_whitebox.log"
    cmd = [sys.executable, str(pkg / "scripts" / "verify_ue_whitebox.py"),
           "--skill-root", str(pkg)]
    rc = run_cmd(cmd, str(log_path), timeout, env=env)
    return rc, workdir, read_tail(log_path), []


LINE_RUNNERS = {
    "01-ue-toolkit": line_toolkit,
    "02-ue-migration": line_migration,
    "03-ue-art": line_art,
    "04-ue-whitebox": line_whitebox,
}


# ---------------------------------------------------------------- 失败定位
def locate_failure(line_result):
    """失败时定位：哪个包、哪个脚本、哪个 API。"""
    out = {"package": line_result["package"], "scripts": set(), "error_lines": [],
           "unreal_apis": set(), "risk_apis": set()}
    for log_name, log_path in line_result.get("logs", {}).items():
        text = read_text(log_path, max_bytes=4 * 1024 * 1024)
        for m in re.finditer(r"-script=(\S+)", text):
            out["scripts"].add(m.group(1))
        for m in re.finditer(r"LogPython:\s*Error[:\s]*(.{0,200})", text):
            out["error_lines"].append("[%s] %s" % (log_name, m.group(1).strip()))
        for m in re.finditer(
                r"(AttributeError|NameError|ModuleNotFoundError|ImportError|TypeError)"
                r"[^\n]{0,200}", text):
            out["error_lines"].append("[%s] %s" % (log_name, m.group(0).strip()))
        apis = re.findall(r"unreal\.([A-Za-z_][A-Za-z0-9_]*)", text)
        out["unreal_apis"] |= set(apis)
    for api in RISK_APIS:
        if any(api in line for line in out["error_lines"]) or \
                api in out["unreal_apis"]:
            out["risk_apis"].add(api)
    out["scripts"] = sorted(out["scripts"])
    out["error_lines"] = out["error_lines"][:25]
    out["unreal_apis"] = sorted(out["unreal_apis"])
    out["risk_apis"] = sorted(out["risk_apis"])
    return out


def line_detail(line_result):
    """从各线日志里抽取关键结论行。"""
    rid = line_result["id"]
    text = read_text(line_result.get("primary_log", ""), max_bytes=2 * 1024 * 1024)
    if rid == "01-ue-toolkit":
        hits = [ln for ln in text.splitlines()
                if "bt_build_report" in ln or "bt_validate_report" in ln
                or "deps_report.json" in ln or ln.startswith("== 结果")]
        return hits[-12:]
    if rid == "02-ue-migration":
        hits = [ln for ln in text.splitlines()
                if ln.startswith("总断言") or ln.startswith("OVERALL")
                or "PHASE summary" in ln]
        fails = [ln for ln in text.splitlines() if ln.startswith("FAIL")]
        return hits + fails[:12]
    if rid == "03-ue-art":
        hits = [ln for ln in text.splitlines() if ln.startswith("RESULT:")]
        fails = [ln for ln in text.splitlines() if ln.startswith("FAIL")]
        return hits + fails[:12]
    if rid == "04-ue-whitebox":
        hits = [ln for ln in text.splitlines()
                if ln.startswith("结果：") or ln.startswith("[FAIL]")]
        return hits[-12:]
    return []


# ---------------------------------------------------------------- 报告
def _md_escape(text):
    return str(text).replace("|", "\\|").replace("\n", "<br>")


def write_reports(run_dir, report):
    ts = report["meta"]["timestamp"]
    base = "验证报告-%s-%s" % (report["meta"]["platform"], ts)
    md_path = KIT / (base + ".md")
    json_path = KIT / (base + ".json")

    env = report["env"]
    lines = report["lines"]
    expected = len(LINES)
    passed = sum(1 for ln in lines if ln["status"] == "PASS")
    failed = [ln for ln in lines if ln["status"] != "PASS"]
    if len(lines) < expected:
        verdict = "未完成（仅执行 %d/%d 条线，%d PASS）——请查看下方阻断原因" % (
            len(lines), expected, passed)
    elif failed:
        verdict = "存在失败（%d/%d PASS）" % (passed, expected)
    else:
        verdict = "全部通过（%d/%d PASS）" % (passed, expected)

    out = []
    out.append("# UE 四条 Skill 一键验收报告")
    out.append("")
    out.append("- 生成时间：%s" % report["meta"]["datetime"])
    out.append("- 平台：%s（%s）" % (env.get("platform"), env.get("machine", "")))
    out.append("- Python：%s" % env.get("python"))
    out.append("- 套件目录：`%s`" % report["meta"]["kit"])
    out.append("- **套件版本：%s**" % report["meta"].get("kit_version", "unknown"))
    kind_note = ""
    ev = [ln for ln in lines if ln.get("kind") == "evidence"]
    if ev:
        kind_note = "；其中 %d 条为证据校验（不依赖引擎）" % len(ev)
    out.append("- 验收结论：**%s**%s" % (verdict, kind_note))
    out.append("")
    out.append("## 1. 环境探测")
    out.append("")
    if (env.get("ue") or {}).get("editor"):
        ue = env["ue"]
        out.append("| 组件 | 结果 | 版本 | 路径 | 来源 |")
        out.append("|---|---|---|---|---|")
        out.append("| Unreal Engine | ✅ 找到 | %s | `%s` | %s |"
                   % (ue.get("version") or "未知", _md_escape(ue.get("editor")),
                      ue.get("source") or "—"))
    else:
        out.append("**❌ 未找到 UnrealEngine**，原因见下方说明。")
    out.append("")
    if env.get("notes"):
        out.append("探测提示：")
        out.append("")
        for note in env["notes"]:
            out.append("- %s" % note)
        out.append("")
    out.append("- 探测脚本：%s（ue-toolkit v1.8.0 同款，支持 UE_ENGINE_ROOT / UE_PROJECT 注册表反查）"
               % report["env"].get("env_source"))
    out.append("")

    assoc = report["build"].get("association") or {}
    out.append("## 2. 工程准备与编译")
    out.append("")
    out.append("- 临时工程：`%s`" % _md_escape(report["build"].get("project_dir")))
    out.append("- EngineAssociation：`%s` → `%s`（自动适配本机版本）"
               % (assoc.get("old_association"), assoc.get("new_association") or "(未改写)"))
    rp = report["build"].get("re_probe") or {}
    out.append("- 改写后按工程反查引擎：%s（来源 %s）"
               % (rp.get("editor") or "未命中", rp.get("source") or "—"))
    b = report["build"].get("build") or {}
    if b.get("skipped"):
        out.append("- 编译：**跳过**（--skip-build）")
    else:
        out.append("- 编译：UETasksEditor %s Development `-NoUBA` → 退出码 %s，用时 %.0f 秒（日志 `%s`）"
                   % (b.get("platform"), b.get("rc"), b.get("elapsed_s") or 0,
                      _md_escape(b.get("log"))))
        if b.get("rc") not in (0, None):
            out.append("")
            out.append("**编译失败，错误摘要（完整日志见上）：**")
            out.append("")
            out.append("```text")
            out.extend(b.get("error_lines") or [])
            out.append("```")
            diag = report["build"].get("diagnostics")
            if diag:
                out.append("")
                out.append("**引擎诊断（判定安装是否完整）：**")
                out.append("")
                out.append("```text")
                for k, v in diag.items():
                    text_v = str(v).replace("\n", " | ")
                    out.append("%s: %s" % (k, text_v[:600]))
                out.append("```")
    out.append("")

    out.append("## 3. 四条线结果")
    out.append("")
    out.append("| # | 包 | 验证入口 | 结果 | 退出码 | 耗时 | 日志 |")
    out.append("|---|---|---|---|---|---|---|")
    for ln in lines:
        if ln["status"] == "PASS":
            mark = "✅ 证据校验通过（未跑引擎）" if ln.get("kind") == "evidence" else "✅ PASS"
        else:
            mark = "❌ FAIL"
        out.append("| %s | %s | %s | %s | %s | %.0f 秒 | `%s` |"
                   % (ln["id"], ln["package"], _md_escape(ln["entry"]), mark,
                      ln["rc"], ln["duration_s"],
                      _md_escape(os.path.relpath(ln["primary_log"], KIT))))
    out.append("")

    out.append("## 4. 逐线详情")
    out.append("")
    for ln in lines:
        status = "✅ 通过" if ln["status"] == "PASS" else "❌ 失败"
        out.append("### %s %s — %s" % (ln["id"], ln["package"], status))
        out.append("")
        out.append("- 说明：%s" % ln["label"])
        out.append("- 命令：`%s`" % _md_escape(ln["entry"]))
        out.append("- 退出码：%s；耗时 %.0f 秒" % (ln["rc"], ln["duration_s"]))
        detail = ln.get("detail") or []
        if detail:
            out.append("")
            out.append("关键输出：")
            out.append("")
            out.append("```text")
            out.extend(detail)
            out.append("```")
        out.append("")
        out.append("末尾 %d 行：" % len(ln.get("tail") or []))
        out.append("")
        out.append("```text")
        out.extend(ln.get("tail") or [])
        out.append("```")
        if ln["status"] != "PASS":
            out.append("")
            out.append("#### 失败输出（完整）")
            out.append("")
            out.append("```text")
            out.append(read_text(ln["primary_log"]))
            out.append("```")
            loc = ln.get("locate") or {}
            out.append("")
            out.append("#### 失败 API 定位（哪个包 / 哪个脚本 / 哪个 API）")
            out.append("")
            out.append("- 包：`%s`" % loc.get("package"))
            out.append("- 涉及的脚本：%s" % (", ".join("`%s`" % s for s in loc.get("scripts", [])) or "未能从日志解析"))
            if loc.get("risk_apis"):
                out.append("- 命中 5.5/5.8 已知差异风险 API：%s（见 README「UE 5.5 与 5.8 的预期差异」）"
                           % ", ".join("`%s`" % a for a in loc["risk_apis"]))
            if loc.get("error_lines"):
                out.append("- 错误行摘录：")
                out.append("")
                out.append("```text")
                out.extend(loc["error_lines"])
                out.append("```")
        out.append("")

    if failed:
        out.append("## 5. UE 5.5 / 5.8 差异排查指引")
        out.append("")
        out.append("若失败发生在 5.5 且上方定位命中了风险 API，请对照 README.md 的"
                   "「UE 5.5 与 5.8 的预期差异」章节：")
        out.append("")
        out.append("- `ValueOrBBKey_*`：5.4+ 均有，5.5 应有；")
        out.append("- `EditorValidatorSubsystem` / `UEditorValidatorBase`：5.x 均有；")
        out.append("- `GeometryScriptLibrary`：5.8 本就不暴露（白盒 skill 已用立方体放置规避），"
                   "5.5 同样大概率不可用；")
        out.append("- 若命中未知 API：报告里已给出「哪个包 / 哪个脚本 / 哪个 API」，"
                   "据此回包修复后重跑即可。")
        out.append("")

    out.append("## 附：产物位置")
    out.append("")
    out.append("- 报告：`%s` / `%s`" % (md_path.name, json_path.name))
    out.append("- 逐线日志：`runs/%s/`" % ts)
    out.append("- 临时工程：`%s`（可整目录删除）" % _md_escape(report["build"].get("project_dir")))
    out.append("")

    md_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    # 报告副本进 runs 目录，方便整包带走
    shutil.copy2(md_path, run_dir / md_path.name)
    shutil.copy2(json_path, run_dir / json_path.name)
    return md_path, json_path


# ---------------------------------------------------------------- 主流程
def main(argv=None):
    global print
    import functools
    print = functools.partial(print, flush=True)  # 重定向到文件/管道时也实时出日志
    parser = argparse.ArgumentParser(description="四条 UE skill 一键验收")
    parser.add_argument("--packages-dir", help="四个 skill 包所在目录（默认套件上一级）")
    parser.add_argument("--only", help="只跑指定线（--list 查看 id）")
    parser.add_argument("--list", action="store_true", help="列出各线 id")
    parser.add_argument("--preflight-only", action="store_true", help="只做环境自检后退出")
    parser.add_argument("--skip-build", action="store_true", help="跳过编译（Binaries 已存在时）")
    parser.add_argument("--timeout", type=int, default=0, help="覆盖每条线的超时秒数")
    parser.add_argument("--build-timeout", type=int, default=2400, help="编译超时秒数")
    parser.add_argument("--keep-temp", action="store_true", help="结束后保留临时工程（默认即保留，见报告）")
    args = parser.parse_args(argv)

    if args.list:
        for ln in LINES:
            print("%s\t%s\t%s" % (ln["id"], ln["package"], ln["entry"]))
        return 0

    t0 = time.time()
    timestamp = time.strftime("%Y%m%d-%H%M%S")
    run_dir = KIT / "runs" / timestamp
    run_dir.mkdir(parents=True, exist_ok=True)

    # 输出同时写日志（崩溃也能留下现场）
    try:
        _log = open(KIT / "verify-run.log", "w", encoding="utf-8", errors="replace")
        sys.stdout = _Tee(sys.__stdout__, _log)
        sys.stderr = _Tee(sys.__stderr__, _log)
    except Exception:
        pass

    import preflight
    pre = preflight.run_all(KIT)
    if not pre["ok"]:
        print("环境自检未通过，先修好再跑（不用等编译）：")
        print(preflight.format_report(pre))
        try:
            (KIT / "preflight-failed.txt").write_text(
                preflight.format_report(pre), encoding="utf-8")
        except Exception:
            pass
        return 3
    print(preflight.format_report(pre))
    print()
    if args.preflight_only:
        print("仅自检模式：环境检查通过。")
        return 0

    print("UE 四条 Skill 一键验收（verify_all_ue.py）")
    print("平台：%s" % PLATFORM_LABEL)
    print("套件：%s" % KIT)
    print("套件版本：%s" % KIT_VERSION)
    print("=" * 78)

    # 定位四个包
    packages_dir = Path(args.packages_dir).resolve() if args.packages_dir else KIT.parent
    pkgs = find_packages(packages_dir)
    missing = [n for n in PACKAGE_NAMES if n not in pkgs]
    if missing:
        print("缺少 skill 包：%s" % ", ".join(missing), file=sys.stderr)
        print("请把四个包放在 %s 下，或用 --packages-dir 指定。" % packages_dir,
              file=sys.stderr)
        return 2
    for name in PACKAGE_NAMES:
        print("包 %s：%s" % (name, pkgs[name]))

    report = {
        "meta": {"timestamp": timestamp, "platform": PLATFORM_LABEL, "kit": str(KIT),
                 "kit_version": KIT_VERSION,
                 "datetime": time.strftime("%Y-%m-%d %H:%M:%S %z")},
        "env": {}, "build": {}, "lines": [],
    }

    # 1. 探测引擎（优先用 ue-toolkit 包的 ue_env.py）
    print("\n== 1/4 探测引擎")
    ue, module, env_source = bootstrap.probe(str(pkgs["ue-toolkit"] / "scripts"))
    report["env"].update({
        "platform": PLATFORM_LABEL,
        "machine": "%s %s" % (sys.platform, os.uname().machine if hasattr(os, "uname") else ""),
        "python": sys.version.split()[0],
        "env_source": str(env_source) if env_source else None,
        "ue": ue,
        "notes": (ue or {}).get("notes") or [],
    })
    if not ue or not ue.get("editor"):
        print("❌ 没有找到可用的 UnrealEditor-Cmd。", file=sys.stderr)
        if module:
            print(module._failure_text(ue), file=sys.stderr)
            print(module.hint_text(), file=sys.stderr)
        write_reports(run_dir, report)
        return 2
    _persist_engine_path(ue)
    print("✅ UE %s" % (ue.get("version") or "未知"))
    print("   编辑器：%s" % ue["editor"])
    print("   来源：%s" % ue.get("source"))
    for note in ue.get("notes") or []:
        print("   提示：%s" % note)

    # 2. 准备工程（复制 + 改写 EngineAssociation）
    print("\n== 2/4 准备工程")
    try:
        project_dir, assoc = bootstrap.prepare_project(ue)
    except Exception as exc:
        print("❌ 准备工程失败：%r" % exc, file=sys.stderr)
        report["build"] = {"error": repr(exc)}
        write_reports(run_dir, report)
        return 2
    report["build"]["project_dir"] = str(project_dir)
    report["build"]["association"] = assoc
    print("✅ 临时工程：%s" % project_dir)
    print("   EngineAssociation：%s → %s" % (assoc["old_association"],
                                            assoc["new_association"] or "(未改写)"))

    # 改写后按工程反查（Windows 注册表应命中；命中则改用反查结果，保持一致）
    re_probe = module.find_ue(project_path=str(Path(project_dir) / "UETasks.uproject"))
    report["build"]["re_probe"] = {
        "editor": re_probe.get("editor"), "version": re_probe.get("version"),
        "source": re_probe.get("source"), "notes": re_probe.get("notes") or [],
    }
    print("   改写后反查：%s" % (re_probe.get("editor") or "未命中（继续用已探测编辑器）"))
    if re_probe.get("editor"):
        ue = re_probe

    # 3. 编译
    build_log = run_dir / "build.log"
    report["build"]["build"] = {"log": str(build_log)}
    if args.skip_build:
        print("\n== 3/4 编译（--skip-build 跳过）")
        report["build"]["build"]["skipped"] = True
    else:
        print("\n== 3/4 编译 UETasksEditor（-NoUBA）")
        print("   日志：%s" % build_log)
        started = time.time()
        rc, error_lines = bootstrap.build(project_dir, ue, str(build_log), args.build_timeout)
        elapsed = time.time() - started
        report["build"]["build"].update({
            "rc": rc, "elapsed_s": round(elapsed, 1),
            "platform": "Win64" if IS_WINDOWS else ("Mac" if IS_MAC else "Linux"),
            "error_lines": error_lines,
        })
        if rc != 0:
            print("❌ 编译失败（rc=%d，%.0f 秒）。完整错误已记录，不跳过；"
                  "依赖二进制的线将以真实失败呈现。" % (rc, elapsed))
            for line in error_lines:
                print("   " + line)
            diag = None
            try:
                diag = bootstrap.diagnose_engine(dict(ue, _project_dir=str(project_dir)))
            except Exception as exc:
                diag = {"error": repr(exc)}
            report["build"]["diagnostics"] = diag
            if diag:
                print("   -- 引擎诊断 --")
                for k, v in diag.items():
                    print("   %s: %s" % (k, v))
        else:
            print("✅ 编译成功（%.0f 秒）" % elapsed)

    # 4. 逐条跑四个包
    print("\n== 4/4 逐条验证（四条线）")
    env = base_env(ue, project_dir)
    temp_base = bootstrap.default_temp_base()
    for spec in LINES:
        if args.only and spec["id"] != args.only:
            continue
        timeout = args.timeout or spec["timeout"]
        workdir = run_dir / spec["id"]
        workdir.mkdir(parents=True, exist_ok=True)
        print("\n---- %s  %s" % (spec["id"], spec["label"]))
        print("     %s" % spec["entry"])
        started = time.time()
        runner = LINE_RUNNERS[spec["id"]]
        rc, wd, tail, steps = runner(env, project_dir, pkgs[spec["package"]],
                                     workdir, timeout, temp_base)
        elapsed = time.time() - started
        primary = {
            "01-ue-toolkit": wd / "run_ue.log",
            "02-ue-migration": wd / "verify_ue.log",
            "03-ue-art": wd / "verify_ue_art.log",
            "04-ue-whitebox": wd / "verify_ue_whitebox.log",
        }[spec["id"]]
        logs = {f.name: str(f) for f in wd.glob("*") if f.is_file()}
        line_result = {
            "id": spec["id"], "package": spec["package"], "label": spec["label"],
            "entry": spec["entry"], "rc": rc,
            "status": "PASS" if rc == 0 else "FAIL",
            "duration_s": round(elapsed, 1),
            "primary_log": str(primary), "logs": logs,
            "tail": tail, "detail": [], "steps": steps,
        }
        if line_result["status"] == "PASS":
            print("     ✅ PASS（rc=%d，%.0f 秒）" % (rc, elapsed))
        else:
            print("     ❌ FAIL（rc=%d，%.0f 秒）" % (rc, elapsed))
            for ln in tail:
                print("     | " + ln[:160])
        report["lines"].append(line_result)

    # 5. 汇总
    for line_result in report["lines"]:
        line_result["detail"] = line_detail(line_result)
        if line_result["status"] != "PASS":
            line_result["locate"] = locate_failure(line_result)

    passed = sum(1 for ln in report["lines"] if ln["status"] == "PASS")
    failed = len(report["lines"]) - passed
    print("\n" + "=" * 78)
    print("汇总：PASS=%d/4  FAIL=%d  总用时 %.0f 秒" % (passed, failed, time.time() - t0))
    md_path, json_path = write_reports(run_dir, report)
    print("报告：%s" % md_path)
    print("      %s" % json_path)
    if failed or len(report["lines"]) < len(LINES):
        print("结论：存在失败或未跑完，请把 %s 发回。" % md_path.name)
        return 1
    print("结论：四条线全部 PASS。")
    return 0





class _Tee(object):
    """把 stdout 同时写到控制台和 verify-run.log，崩溃前的输出也留得住。"""

    def __init__(self, *streams):
        self.streams = streams

    def write(self, data):
        for st in self.streams:
            try:
                st.write(data)
                st.flush()
            except Exception:
                pass
        return len(data) if data else 0

    def flush(self):
        for st in self.streams:
            try:
                st.flush()
            except Exception:
                pass

    def isatty(self):
        return False




def _persist_engine_path(ue):
    """把探测到的引擎根目录写进用户目录，重新解压新包也不会丢。"""
    try:
        editor = (ue or {}).get("editor")
        if not editor:
            return
        base = Path(editor)
        root = None
        for parent in [base] + list(base.parents):
            if (parent / "Engine" / "Build").exists():
                root = parent
                break
        if root is None:
            return
        home = Path(os.path.expanduser("~")) / ".ue-verify"
        home.mkdir(parents=True, exist_ok=True)
        (home / "paths.bat").write_text(
            'rem auto-generated by ue-verify-kit\nset "UE_ENGINE_ROOT=%s"\n' % root,
            encoding="utf-8")
        print("   已记住引擎路径：%s（写入 ~/.ue-verify/paths.bat）" % root)
    except Exception:
        pass


def _safe_entry():
    import traceback
    try:
        return main()
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    except Exception:
        try:
            with open(KIT / "last-error.txt", "w", encoding="utf-8", errors="replace") as f:
                f.write("verify_all_ue crashed before writing a report:\n")
                f.write(traceback.format_exc())
        except Exception:
            pass
        print("FATAL: unexpected error, see last-error.txt", file=sys.stderr)
        traceback.print_exc()
        return 2

def _cleanup_leftovers():
    """跑完清理 UE 残留进程（崩溃上报/孤儿的 trace 服务会一直占 CPU）。"""
    try:
        script = KIT / "scripts" / "cleanup_ue_leftovers.py"
        if script.is_file():
            subprocess.run([sys.executable, str(script)], timeout=60,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


if __name__ == "__main__":
    _rc = _safe_entry()
    _cleanup_leftovers()
    sys.exit(_rc)

if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(errors="replace")
            sys.stderr.reconfigure(errors="replace")
        except Exception:
            pass
    sys.exit(main())
