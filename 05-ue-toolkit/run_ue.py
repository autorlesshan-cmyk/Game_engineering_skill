#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""UE 工具链一键运行（跨平台）：生成行为树 → 校验结构 → 依赖报告。

用法：
    python run_ue.py <项目.uproject> <规格.json> [资产路径]
    python run_ue.py ue-project/UETasks.uproject trees/monster_melee.json /Game/AI

引擎路径由 scripts/ue_env.py 探测（顺序）：
    UE_ENGINE_ROOT / UE_ROOT 环境变量
    → 从本次 .uproject 的 EngineAssociation 反查 Windows 注册表
      （或由 UE_PROJECT 指定的工程反查）
    → 平台常见安装目录（macOS /Users/Shared/Epic Games/UE_5.8，
       Windows C:\\Program Files\\Epic Games\\UE_5.5）
    → Windows where UnrealEditor-Cmd
也可以直接设置 UE_BIN 指向 UnrealEditor-Cmd。

退出码：0 = 三步都成功且报告无 issue；1 = 有步骤失败；2 = 参数/环境问题。
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _load_env():
    scripts = os.path.join(HERE, "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import ue_env
    return ue_env


def _run(argv, env, timeout):
    """执行子进程并收集输出。

    输出走临时文件而不是 subprocess.PIPE：UE 的 UnrealTraceServer 会 fork 成守护进程
    并继承父进程的 stdout；用 PIPE 时 editor 退出后守护进程仍占着写端，
    subprocess.run 会一直等 EOF，整条流水线卡死（macOS 实测踩到）。
    """
    with tempfile.TemporaryFile() as out_file:
        try:
            proc = subprocess.run(
                argv,
                env=env,
                stdout=out_file,
                stderr=subprocess.STDOUT,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            out_file.seek(0)
            out = out_file.read().decode("utf-8", "replace")
            return 124, out + "\n[timeout] 超过 %s 秒被终止\n" % timeout
        except OSError as exc:
            return 127, "[无法启动] %s: %s\n" % (argv[0], exc)
        out_file.seek(0)
        return proc.returncode, out_file.read().decode("utf-8", "replace")


def _filter(out, limit=3):
    lines = [ln.rstrip() for ln in out.splitlines() if "Python script" in ln or "Error" in ln or "error" in ln]
    return lines[-limit:] if lines else [ln.rstrip() for ln in out.splitlines() if ln.strip()][-limit:]


def _load_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def main(argv=None):
    parser = argparse.ArgumentParser(description="UE 工具链一键运行：生成 → 校验 → 依赖报告")
    parser.add_argument("project", nargs="?", help=".uproject 路径")
    parser.add_argument("spec", nargs="?", help="行为树 JSON 规格")
    parser.add_argument("asset_path", nargs="?", default="/Game/AI", help="资产路径（默认 /Game/AI）")
    parser.add_argument("--timeout", type=int, default=600, help="单步超时秒数（默认 600）")
    parser.add_argument("--dry-run", action="store_true", help="只打印将执行的命令")
    args = parser.parse_args(argv)

    if not args.project or not args.spec:
        parser.error("需要 .uproject 与规格 JSON")

    project = os.path.abspath(os.path.expanduser(args.project))
    spec = os.path.abspath(os.path.expanduser(args.spec))
    if not os.path.isfile(project):
        print("找不到 .uproject：%s" % project, file=sys.stderr)
        return 2
    if not os.path.isfile(spec):
        print("找不到规格 JSON：%s" % spec, file=sys.stderr)
        return 2
    try:
        with open(spec, encoding="utf-8") as fh:
            spec_data = json.load(fh)
    except (OSError, ValueError) as exc:
        print("规格 JSON 读不了：%s" % exc, file=sys.stderr)
        return 2
    name = spec_data.get("name")
    if not name:
        print("规格 JSON 缺少 name 字段：%s" % spec, file=sys.stderr)
        return 2

    try:
        ue_env = _load_env()
        # 把本次工程路径带进探测：只给 .uproject 也能按 EngineAssociation 反查。
        ue = ue_env.find_ue(project_path=project)
    except Exception as exc:
        print("无法加载 scripts/ue_env.py：%s" % exc, file=sys.stderr)
        return 2

    print("UE 环境")
    print("=" * 64)
    if not ue or not ue.get("editor"):
        print("找不到 UnrealEditor-Cmd。", file=sys.stderr)
        print("先运行：python scripts/ue_env.py", file=sys.stderr)
        print(ue_env.hint_text(), file=sys.stderr)
        return 2
    for note in ue.get("notes") or []:
        print("提示:            %s" % note, file=sys.stderr)
    print("平台:            %s" % ue_env.PLATFORM_LABEL)
    print("UE 根目录:       %s" % ue["root"])
    print("版本:            %s" % (ue.get("version") or "未知"))
    print("UnrealEditor-Cmd: %s" % ue["editor"])
    project_info = ue.get("project") or {}
    if project_info.get("association"):
        print("EngineAssociation: %s" % project_info["association"])
    print("项目:            %s" % project)
    print("规格:            %s" % spec)

    env = os.environ.copy()
    steps = [
        ("1/3 生成行为树", "bt_from_json.py",
         {"DSH_BT_JSON": spec, "DSH_BT_PATH": args.asset_path}),
        ("2/3 校验结构", "validate_bt.py",
         {"DSH_BT_SPEC": spec, "DSH_BT_ASSET": "%s/%s" % (args.asset_path, name)}),
        ("3/3 依赖报告", "deps_report.py",
         {"DSH_ASSET": "%s/%s" % (args.asset_path, name),
          "DSH_DEPS_OUT": os.path.join(os.path.dirname(spec), "deps_report.json")}),
    ]

    failed = False
    started_at = time.time()
    for index, (label, script, extra_env) in enumerate(steps, 1):
        script_path = os.path.join(HERE, "scripts", script)
        cmd = [
            ue["editor"], project,
            "-run=pythonscript",
            "-script=" + script_path,
            "-nullrhi", "-unattended", "-nosplash", "-stdout",
        ]
        step_env = env.copy()
        step_env.update(extra_env)
        print("")
        print("== %s" % label)
        print("   $ %s" % " ".join('"%s"' % part if " " in part else part for part in cmd[:3] + ["..."]))
        if args.dry_run:
            continue
        started = time.time()
        rc, out = _run(cmd, step_env, args.timeout)
        elapsed = time.time() - started
        for line in _filter(out):
            print("   | " + line)
        print("   rc=%s  %.1fs" % (rc, elapsed))
        if rc != 0:
            failed = True
            print("   步骤失败，停止后续步骤。", file=sys.stderr)
            break

    if args.dry_run:
        print("\n[dry-run] 未实际执行。")
        return 0

    print("")
    print("== 结果")
    base = os.path.dirname(spec)

    def fresh(path):
        # 只认本次运行生成/更新的报告，避免把上次的旧结果当成本次成功
        try:
            return os.path.isfile(path) and os.path.getmtime(path) >= started_at - 2
        except OSError:
            return False

    build_path = os.path.join(base, "bt_build_report.json")
    validate_path = os.path.join(base, "bt_validate_report.json")
    build = _load_json(build_path) if fresh(build_path) else None
    validate = _load_json(validate_path) if fresh(validate_path) else None
    if build:
        print("bt_build_report.json:    ok=%s issues=%s" % (build.get("ok"), build.get("errors", [])[:1]))
        if not build.get("ok"):
            failed = True
    else:
        print("bt_build_report.json:    未生成")
        failed = True
    if validate:
        print("bt_validate_report.json: ok=%s issues=%s" % (validate.get("ok"), validate.get("issues", [])[:5]))
        if not validate.get("ok"):
            failed = True
    else:
        print("bt_validate_report.json: 未生成")
        failed = True

    deps_path = os.path.join(base, "deps_report.json")
    deps = _load_json(deps_path) if fresh(deps_path) else None
    if deps:
        print("deps_report.json:        %d 项依赖 independent=%s missing=%s" % (
            len(deps.get("dependencies", [])), deps.get("independent"), deps.get("missing")))
        if deps.get("independent") is False:
            failed = True
    else:
        print("deps_report.json:        未生成")
        failed = True

    return 1 if failed else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(errors="replace")
            sys.stderr.reconfigure(errors="replace")
        except Exception:
            pass
    sys.exit(main())
