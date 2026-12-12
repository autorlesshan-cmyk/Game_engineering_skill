#!/usr/bin/env python3
"""UE 两层白盒 · 逐层双向实测 + 楼梯上下行 + 两层走访 驱动（配合 C++ 多层 probe）。

分工：
  - 建关：scripts/build_multifloor.py（UE 编辑器 Python，只读 Unity 侧 spec.py 建 /Game/Maps/WbMulti2F）
  - 实测：工程模块 UETasks 的 AWbMultiProbeRunner（33 接口逐层双向扫掠 + 12 实墙自检）
          与 AWbMultiWalkerPawn（楼梯 CharacterMovement 实走 + 两层 134 站连续走访）
  - 本脚本：启动 UE 实测 → 等引擎退出 → 收集日志 → 用同一份 check_interfaces.py 对账，退出码透传

用法：
    python scripts/measure_multifloor.py [--project PATH] [--engine ROOT] [--map NAME]
                                        [--out DIR] [--plan FILE] [--timeout SEC] [--skip-ue]

默认 --out = <skill>/examples/schmidt-2f（plan.json / measured.json / evidence/ 都在这里，
与 Unity 孪生包的 examples/schmidt-2f/ 目录一一对应，便于逐接口对照）。

退出码：0 = 对账通过；1 = 有待处理项；2 = 输入/运行错误。
"""
import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

DEFAULT_ENGINE = "/Users/Shared/Epic Games/UE_5.8"
DEFAULT_PROJECT = os.path.expanduser("~/Documents/ue-cpp/UETasks.uproject")
DEFAULT_MAP = "/Game/Maps/WbMulti2F"
ENGINE_LOG = os.path.expanduser("~/Library/Logs/UETasks/UETasks.log")

# 根 evidence/ 下保留的日志副本（验收要求 evidence/ue_multifloor_*.log）
LOG_COPIES = {
    "build_multifloor.log": "ue_multifloor_build.log",
    "ue_multifloor_probe.log": "ue_multifloor_probe.log",
    "ue_multifloor_stair.log": "ue_multifloor_stair.log",
    "ue_multifloor_walkthrough.log": "ue_multifloor_walkthrough.log",
    "ue_multifloor_summary.log": "ue_multifloor_summary.log",
}


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", default=DEFAULT_PROJECT, help="UE 工程 .uproject")
    parser.add_argument("--engine", default=DEFAULT_ENGINE, help="UE 安装根目录")
    parser.add_argument("--map", default=DEFAULT_MAP, help="两层白盒关卡")
    parser.add_argument("--out", default=None, help="输出根（默认 <skill>/examples/schmidt-2f）")
    parser.add_argument("--plan", default=None, help="plan.json（默认 <out>/plan.json）")
    parser.add_argument("--timeout", type=int, default=1200, help="UE 实测最长秒数")
    parser.add_argument("--skip-ue", action="store_true", help="不启动 UE，只对已有 measured.json 对账")
    args = parser.parse_args(argv[1:])

    skill_root = Path(__file__).resolve().parent.parent
    out = Path(args.out) if args.out else skill_root / "examples" / "schmidt-2f"
    plan = Path(args.plan) if args.plan else out / "plan.json"
    meta = out / "ue_multifloor_meta.json"
    measured = out / "measured.json"
    evidence = out / "evidence"
    root_evidence = skill_root / "evidence"

    if not plan.is_file():
        print(f"错误：plan.json 不存在：{plan}", file=sys.stderr)
        return 2
    if not meta.is_file():
        print(f"错误：ue_multifloor_meta.json 不存在：{meta}（先跑 scripts/build_multifloor.py）",
              file=sys.stderr)
        return 2

    evidence.mkdir(parents=True, exist_ok=True)

    if not args.skip_ue:
        editor = Path(args.engine) / "Engine/Binaries/Mac/UnrealEditor-Cmd"
        if not editor.is_file():
            print(f"错误：找不到 UE 编辑器：{editor}", file=sys.stderr)
            return 2
        if not Path(args.project).is_file():
            print(f"错误：找不到工程：{args.project}", file=sys.stderr)
            return 2

        # 先清掉上一轮的产物，避免把旧 measured.json 当新结果
        for stale in (measured, evidence / "probe_rows.json"):
            if stale.is_file():
                stale.unlink()

        cmd = [str(editor), args.project, args.map,
               "-game", "-nullrhi", "-unattended", "-nosplash", "-stdout", "-wbmprobe"]
        env = os.environ.copy()
        env["WB_UE_OUT"] = str(out)
        env["WB_UE_PLAN"] = str(plan)
        env["WB_UE_META"] = str(meta)
        print("启动 UE 两层实测：", " ".join(cmd))
        print(f"  WB_UE_OUT={out}")
        print(f"  WB_UE_PLAN={plan}")
        print(f"  WB_UE_META={meta}")
        stdout_log = evidence / "ue_game_stdout.log"
        t0 = time.time()
        with open(stdout_log, "w") as logf:
            try:
                proc = subprocess.run(cmd, env=env, stdout=logf, stderr=subprocess.STDOUT,
                                      timeout=args.timeout)
                print(f"UE 退出码 {proc.returncode}，用时 {time.time() - t0:.1f}s")
            except subprocess.TimeoutExpired:
                print(f"错误：UE 实测超时（>{args.timeout}s），详见 {stdout_log}", file=sys.stderr)
                return 2

        if not measured.is_file():
            print(f"错误：measured.json 未生成：{measured}（详见 evidence/ue_game_stdout.log）",
                  file=sys.stderr)
            return 2

        # -game 的 LogTemp 只进引擎日志文件：把 [WBMULTI] 行抽出来做证据
        try:
            if Path(ENGINE_LOG).is_file():
                lines = Path(ENGINE_LOG).read_text(encoding="utf-8", errors="ignore").splitlines()
                keep = [ln for ln in lines if "[WBMULTI]" in ln]
                (evidence / "ue_multifloor_engine.log").write_text(
                    "\n".join(keep[-400:]) + "\n", encoding="utf-8")
                print(f"引擎日志 [WBMULTI] 行数：{len(keep)}")
        except OSError as exc:
            print(f"警告：读取引擎日志失败：{exc}", file=sys.stderr)

    # 根 evidence/ 下放日志副本（原件在 examples/schmidt-2f/evidence/）
    root_evidence.mkdir(parents=True, exist_ok=True)
    copied = []
    for src_name, dst_name in LOG_COPIES.items():
        src = evidence / src_name
        if src.is_file():
            shutil.copyfile(src, root_evidence / dst_name)
            copied.append(dst_name)
    # 引擎 stdout / 引擎 [WBMULTI] 日志也复制一份（验收要求 evidence/ue_multifloor_*.log）
    extra = {
        "ue_multifloor_engine.log": "ue_multifloor_engine.log",
        "ue_game_stdout.log": "ue_multifloor_game_stdout.log",
    }
    for src_name, dst_name in extra.items():
        src = evidence / src_name
        if src.is_file():
            shutil.copyfile(src, root_evidence / dst_name)
            copied.append(dst_name)
    print(f"日志副本（{root_evidence}）：{', '.join(copied) if copied else '无'}")

    checker = skill_root / "scripts" / "check_interfaces.py"
    print(f"对账：{checker.name} {plan} {measured}")
    result = subprocess.run([sys.executable, str(checker), str(plan), str(measured)])
    print(f"check_exit={result.returncode}")
    return result.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv))
