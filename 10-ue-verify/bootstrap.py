#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""UE 验收工程准备 + 编译（被 verify_all_ue.py 复用，也可独立运行）。

三步：
  1. probe           探测本机 Unreal Engine（复用 ue-toolkit 的 ue_env.py：
                     环境变量 UE_ENGINE_ROOT / UE_ROOT / UE_BIN → UE_PROJECT
                     注册表反查 → 常见安装目录 → Windows where）；
  2. prepare         把随包工程 ue-project/ 复制到本机临时目录（macOS /tmp，
                     Windows %TEMP%），并把 .uproject 的 EngineAssociation 改写为
                     探测到的引擎版本（5.5 / 5.8 自动适配）；
  3. build           用引擎自带的 Build.sh（Windows 为 Build.bat）编译
                     UETasksEditor 目标，带 -NoUBA（避免 Unreal Build Accelerator
                     在 5.8 / Windows 上的已知问题）。

所有引擎调用都把输出写进临时日志文件而不是 PIPE（UnrealTraceServer 会 fork
守护进程并继承 stdout，PIPE 会挂死）。

用法：
    python bootstrap.py                      # 探测 + 准备 + 编译，末尾输出 JSON
    python bootstrap.py --skip-build         # 只探测 + 准备
    python bootstrap.py --json OUT.json      # 把报告写到文件
    python bootstrap.py --project-dir DIR    # 用指定目录当工程目录（会先清空）
退出码：0 = 编译成功；1 = 编译失败（日志见 runs/）；2 = 探测/准备失败。
"""
import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

KIT = Path(__file__).resolve().parent
IS_WINDOWS = os.name == "nt"
IS_MAC = sys.platform == "darwin"
PLATFORM_LABEL = "Windows" if IS_WINDOWS else ("macOS" if IS_MAC else "Linux")

# 复制随包工程时排除的生成目录
EXCLUDED_DIRS = ("Binaries", "Intermediate", "Saved", "Library",
                 "DerivedDataCache", "__pycache__", ".git")


# ---------------------------------------------------------------- 探测
def load_ue_env(toolkit_scripts_dir=None):
    """加载 ue_env 模块：优先 ue-toolkit 包里的 scripts/ue_env.py，其次随包 vendor。"""
    candidates = []
    if toolkit_scripts_dir:
        candidates.append(Path(toolkit_scripts_dir) / "ue_env.py")
    candidates.append(KIT / "vendor" / "ue_env.py")
    for cand in candidates:
        if cand.is_file():
            spec = importlib.util.spec_from_file_location("ue_verify_ue_env", str(cand))
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module, cand
    return None, None


def probe(toolkit_scripts_dir=None):
    """探测引擎，返回 (ue, module, source_path)。ue 为 find_ue() 的 dict。"""
    module, path = load_ue_env(toolkit_scripts_dir)
    if module is None:
        return None, None, None
    return module.find_ue(), module, path


def normalize_root(root):
    """root 可能是引擎根或 Engine 目录，统一为引擎根。"""
    if not root:
        return None
    root = Path(str(root))
    if root.name.casefold() == "engine":
        return root.parent
    return root


# ---------------------------------------------------------------- 工程准备
def default_temp_base():
    """本机临时根目录：macOS 用 /tmp，Windows 用 %TEMP%。"""
    if IS_MAC:
        return "/tmp"
    return tempfile.gettempdir()


def prepare_project(ue, dest_dir=None, base_temp=None):
    """复制随包工程到临时目录，并改写 EngineAssociation 为探测到的版本。

    返回 (project_dir, info)。info 含旧/新 association 与版本信息。
    """
    src = KIT / "ue-project"
    if not src.is_dir():
        raise RuntimeError("随包工程缺失：%s" % src)
    if dest_dir is None:
        base = Path(base_temp or default_temp_base())
        dest_dir = base / ("ue-verify-kit-%d" % os.getpid()) / "project"
    dest_dir = Path(dest_dir)
    if dest_dir.exists():
        shutil.rmtree(dest_dir, ignore_errors=True)
    shutil.copytree(src, dest_dir, ignore=shutil.ignore_patterns(*EXCLUDED_DIRS))

    uproj = dest_dir / "UETasks.uproject"
    data = json.loads(uproj.read_text(encoding="utf-8-sig"))
    old = str(data.get("EngineAssociation") or "")
    new_assoc = None
    version = str(ue.get("version") or "") if ue else ""
    m = re.match(r"(\d+)\.(\d+)", version)
    if m:
        new_assoc = "%s.%s" % (m.group(1), m.group(2))
        data["EngineAssociation"] = new_assoc
        uproj.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                         encoding="utf-8")
    return dest_dir, {"old_association": old, "new_association": new_assoc}


# ---------------------------------------------------------------- 编译
def _cmd_quote(text):
    if " " in text and not (text.startswith('"') and text.endswith('"')):
        return '"' + text + '"'
    return text




def read_text_any(path):
    """读日志：先 UTF-8，失败退 GBK(936)，最后 latin-1。Windows 下 UBT 输出常是 GBK。"""
    raw = b""
    try:
        raw = Path(path).read_bytes()
    except OSError:
        return ""
    for enc in ("utf-8", "gbk", "cp936", "latin-1"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", "replace")


def build_command(project_dir, ue, is_windows=None):
    """构造 UETasksEditor 的编译命令（-NoUBA，输出进日志文件）。"""
    is_windows = IS_WINDOWS if is_windows is None else is_windows
    root = normalize_root(ue.get("root"))
    if not root or not (root / "Engine").is_dir():
        raise RuntimeError("引擎根目录不可用：%s" % root)
    if is_windows:
        script = root / "Engine" / "Build" / "BatchFiles" / "Build.bat"
        platform_name = "Win64"
    else:
        script = root / "Engine" / "Build" / "BatchFiles" / \
            ("Mac" if IS_MAC else "Linux") / "Build.sh"
        platform_name = "Mac" if IS_MAC else "Linux"
    if not script.is_file():
        raise RuntimeError("找不到引擎构建脚本：%s" % script)
    uproj = str(Path(project_dir) / "UETasks.uproject")
    args = ["UETasksEditor", platform_name, "Development",
            "-Project=" + uproj, "-NoUBA", "-WaitMutex"]
    if is_windows:
        # 直接把命令行交给 CreateProcess：
        #   1) 不能再包 cmd /c "..."——整串带引号会被 cmd 当成一个程序名，0 秒失败；
        #   2) Windows 的 CreateProcess 会自动对 .bat 走 cmd.exe。
        return "%s %s" % (_cmd_quote(str(script)), " ".join(_cmd_quote(a) for a in args))
    return [str(script)] + args


def run_cmd(argv, log_path, timeout, cwd=None, env=None, shell=False):
    """输出进文件而不是 PIPE（UnrealTraceServer 挂 PIPE 的已知坑）。"""
    os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)
    with open(log_path, "wb") as out:
        try:
            proc = subprocess.run(argv, stdout=out, stderr=subprocess.STDOUT,
                                  timeout=timeout, cwd=cwd, env=env, shell=shell)
            return proc.returncode
        except subprocess.TimeoutExpired:
            out.write(("\n[bootstrap] 超过 %d 秒被终止\n" % timeout).encode("utf-8", "replace"))
            return 124




def diagnose_engine(ue):
    """引擎/UBT 状态诊断：编译失败时把真相写进报告，别再猜。"""
    from pathlib import Path as _P
    import json as _json
    root = _P(normalize_root(ue.get("root")) or "")
    out = {}
    if not root or not root.is_dir():
        return {"error": "引擎根目录不可用：%s" % root}
    bv = root / "Engine" / "Build" / "Build.version"
    out["build_version"] = read_text_any(bv) if bv.is_file() else "(缺失 Engine/Build/Build.version)"
    for rel in ("Engine/Binaries/Win64/UnrealEditor.modules",
                "Engine/Binaries/DotNET/UnrealBuildTool/UnrealBuildTool.dll",
                "Engine/Binaries/Win64/UnrealBuildTool.exe",
                "Engine/Source/Programs/UnrealBuildTool/UnrealBuildTool.csproj",
                "Engine/Config/BaseEngine.ini",
                "Engine/Plugins/Runtime"):
        out[rel] = (_P(root) / rel).exists()
    # UBT 自己怎么看平台
    ubt = root / "Engine" / "Binaries" / "DotNET" / "UnrealBuildTool" / "UnrealBuildTool.dll"
    if ubt.is_file():
        log = _P(os.environ.get("TEMP", "/tmp")) / "ubt_query.txt"
        try:
            proj_dir = _P(ue.get("_project_dir") or ".")
            uproj_candidates = list(proj_dir.glob("*.uproject")) if proj_dir.is_dir() else []
            proj_arg = ("-Project=" + str(uproj_candidates[0])) if uproj_candidates else ""
            argv = ["dotnet", str(ubt), "-Mode=QueryTargets"] + ([proj_arg] if proj_arg else [])
            rc = run_cmd(argv, str(log), timeout=120)
            out["ubt_query_rc"] = rc
            out["ubt_query_tail"] = read_text_any(log)[-2000:]
        except Exception as exc:
            out["ubt_query_error"] = repr(exc)
    return out


def build_via_ubt_direct(project_dir, ue, log_path, timeout=2400):
    """备用入口：直接调引擎自带的 UnrealBuildTool.exe（不经过 Build.bat）。"""
    root = Path(normalize_root(ue.get("root")) or "")
    exe = root / "Engine" / "Binaries" / "Win64" / "UnrealBuildTool.exe"
    if not exe.is_file():
        return None, ["未找到 Engine/Binaries/Win64/UnrealBuildTool.exe"]
    uproj = str(Path(project_dir) / "UETasks.uproject")
    cmd = [str(exe), "UETasksEditor", "Win64", "Development",
           "-Project=" + uproj, "-NoUBA", "-WaitMutex"]
    rc = run_cmd(cmd, log_path, timeout, env=os.environ.copy())
    text = read_text_any(log_path)
    all_lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()]
    return rc, all_lines[-25:]


def build(project_dir, ue, log_path, timeout=2400):
    """编译 UETasksEditor，返回 (rc, 错误摘要行列表)。"""
    cmd = build_command(project_dir, ue)
    use_shell = IS_WINDOWS          # .bat 必须经 cmd.exe 执行
    rc = run_cmd(cmd, log_path, timeout, env=os.environ.copy(), shell=use_shell)
    text = read_text_any(log_path)
    all_lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()]
    error_lines = [ln for ln in all_lines
                   if re.search(r"\berror\b|error C\d+|Error:|Failed to build|ERROR:",
                                ln, re.I)]
    joined = "\n".join(all_lines)
    if rc != 0 and re.search(r"not a valid platform", joined, re.I):
        alt_log = str(log_path) + ".ubt-direct.log"
        alt_rc, alt_lines = build_via_ubt_direct(project_dir, ue, alt_log, timeout)
        error_lines = ["[Build.bat 报平台无效，已尝试 UnrealBuildTool.exe 备用入口：rc=%s]" % alt_rc]
        error_lines += ["---- 备用入口输出 ----"] + alt_lines
        error_lines += ["---- 原 Build.bat 日志末尾 ----"] + all_lines[-25:]
        return (alt_rc if alt_rc not in (None,) else rc), error_lines[-40:]
    if not error_lines:
        # 没有匹配到错误关键字时，保留原始尾部，避免报告出现空的错误块
        error_lines = ["（未匹配到 error 关键字，以下为日志末尾 %d 行）" % min(25, len(all_lines))]
        error_lines += all_lines[-25:]
    return rc, error_lines[-40:]


# ---------------------------------------------------------------- CLI
def main(argv=None):
    parser = argparse.ArgumentParser(description="UE 验收工程准备 + 编译")
    parser.add_argument("--skip-build", action="store_true", help="只探测 + 准备工程")
    parser.add_argument("--project-dir", help="工程目录（默认 <临时根>/ue-verify-kit-<pid>/project）")
    parser.add_argument("--json", help="把 JSON 报告写到文件")
    parser.add_argument("--build-timeout", type=int, default=2400, help="编译超时秒数")
    parser.add_argument("--toolkit-scripts", help="ue-toolkit 的 scripts 目录（优先加载其 ue_env.py）")
    args = parser.parse_args(argv)

    report = {"platform": PLATFORM_LABEL, "steps": {}}
    t0 = time.time()

    ue, module, source_path = probe(args.toolkit_scripts)
    report["env_source"] = str(source_path) if source_path else None
    if not ue or not ue.get("editor"):
        print("探测失败：没有找到可用的 UnrealEditor-Cmd。", file=sys.stderr)
        if module:
            print(module._failure_text(ue), file=sys.stderr)
            print(module.hint_text(), file=sys.stderr)
        report["ok"] = False
        report["error"] = "未找到 UnrealEditor-Cmd"
        if args.json:
            Path(args.json).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
        return 2
    print("探测成功：UE %s（%s）" % (ue.get("version") or "未知", ue["editor"]))
    print("来源：%s" % ue.get("source"))
    for note in ue.get("notes") or []:
        print("提示：%s" % note)
    report["ue"] = ue

    # 准备工程
    try:
        project_dir, info = prepare_project(ue, args.project_dir)
    except Exception as exc:
        report["ok"] = False
        report["error"] = "准备工程失败：%r" % exc
        if args.json:
            Path(args.json).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
        return 2
    report["project_dir"] = str(project_dir)
    report["association"] = info
    print("工程目录：%s" % project_dir)
    print("EngineAssociation：%s -> %s" % (info["old_association"],
                                          info["new_association"] or "(未改写)"))

    # 改写后用工程反查一次：Windows 上应命中注册表，验证改写正确
    re_probe = module.find_ue(project_path=str(Path(project_dir) / "UETasks.uproject"))
    report["re_probe"] = {
        "editor": re_probe.get("editor"),
        "version": re_probe.get("version"),
        "source": re_probe.get("source"),
        "notes": re_probe.get("notes") or [],
    }
    print("改写后反查：%s" % (re_probe.get("editor") or "未命中（继续用已探测编辑器）"))

    if args.skip_build:
        report["ok"] = True
        report["build"] = {"skipped": True}
        if args.json:
            Path(args.json).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
        return 0

    # 编译
    log_path = project_dir.parent / "build.log"
    print("开始编译 UETasksEditor（-NoUBA，日志：%s）……" % log_path)
    started = time.time()
    rc, error_lines = build(project_dir, ue, str(log_path), args.build_timeout)
    elapsed = time.time() - started
    report["build"] = {
        "rc": rc, "elapsed_s": round(elapsed, 1), "log": str(log_path),
        "error_lines": error_lines,
    }
    print("编译结束：rc=%d  用时 %.0f 秒" % (rc, elapsed))
    if rc != 0:
        print("编译错误摘要（完整日志见 %s）：" % log_path, file=sys.stderr)
        for line in error_lines:
            print("  " + line, file=sys.stderr)
        report["ok"] = False
        if args.json:
            Path(args.json).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
        return 1
    report["ok"] = True
    if args.json:
        Path(args.json).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
