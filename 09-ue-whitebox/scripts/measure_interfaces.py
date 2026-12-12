#!/usr/bin/env python3
"""UE 关卡白盒 · 22 接口双向实测驱动（配合 C++ probe）。

分工：
  - 建墙：scripts/build_floor.py（UE 编辑器 Python，把 rooms.md/spec.py 的墙坐标建成 /Game/Maps/Wb5F）
  - 实测：UE 工程模块 UETasks 里的 AWbProbeRunner（双向 capsule 扫掠 + 落脚面）与
          AWbWalkerPawn（连续走访 15 房间），命令行 -game -wbprobe 触发，写 measured.json + evidence/
  - 本脚本：启动 UE 实测 → 等引擎退出 → 用同一份 check_interfaces.py 对账，退出码透传

用法：
    python scripts/measure_interfaces.py [--project PATH] [--engine ROOT] [--map NAME]
                                        [--out DIR] [--plan FILE] [--timeout SEC] [--skip-ue]

退出码：0 = 对账通过；1 = 有待处理项；2 = 输入/运行错误。
"""
import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

DEFAULT_ENGINE = "/Users/Shared/Epic Games/UE_5.8"
DEFAULT_PROJECT = os.path.expanduser("~/Documents/ue-cpp/UETasks.uproject")
DEFAULT_MAP = "/Game/Maps/Wb5F"


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", default=DEFAULT_PROJECT, help="UE 工程 .uproject")
    parser.add_argument("--engine", default=DEFAULT_ENGINE, help="UE 安装根目录")
    parser.add_argument("--map", default=DEFAULT_MAP, help="白盒关卡")
    parser.add_argument("--out", default=None, help="输出根（默认包根）")
    parser.add_argument("--plan", default=None, help="plan.json（默认 <out>/plan.json）")
    parser.add_argument("--timeout", type=int, default=1200, help="UE 实测最长秒数")
    parser.add_argument("--skip-ue", action="store_true", help="不启动 UE，只对已有 measured.json 对账")
    args = parser.parse_args(argv[1:])

    skill_root = Path(__file__).resolve().parent.parent
    out = Path(args.out) if args.out else skill_root
    plan = Path(args.plan) if args.plan else out / "plan.json"
    measured = out / "measured.json"
    evidence = out / "evidence"

    if not plan.is_file():
        print(f"错误：plan.json 不存在：{plan}", file=sys.stderr)
        return 2

    if not args.skip_ue:
        editor = Path(args.engine) / "Engine/Binaries/Mac/UnrealEditor-Cmd"
        if not editor.is_file():
            print(f"错误：找不到 UE 编辑器：{editor}", file=sys.stderr)
            return 2
        if not Path(args.project).is_file():
            print(f"错误：找不到工程：{args.project}", file=sys.stderr)
            return 2

        evidence.mkdir(parents=True, exist_ok=True)
        cmd = [str(editor), args.project, args.map,
               "-game", "-nullrhi", "-unattended", "-nosplash", "-stdout", "-wbprobe"]
        env = os.environ.copy()
        env["WB_UE_OUT"] = str(out)
        env["WB_UE_PLAN"] = str(plan)
        print("启动 UE 实测：", " ".join(cmd))
        t0 = time.time()
        with open(evidence / "ue_game_stdout.log", "w") as logf:
            try:
                proc = subprocess.run(cmd, env=env, stdout=logf, stderr=subprocess.STDOUT, timeout=args.timeout)
                print(f"UE 退出码 {proc.returncode}，用时 {time.time() - t0:.1f}s")
            except subprocess.TimeoutExpired:
                print(f"错误：UE 实测超时（>{args.timeout}s），详见 evidence/ue_game_stdout.log", file=sys.stderr)
                return 2

        if not measured.is_file():
            print(f"错误：measured.json 未生成：{measured}", file=sys.stderr)
            return 2

    checker = skill_root / "scripts" / "check_interfaces.py"
    print(f"对账：{checker.name} {plan} {measured}")
    result = subprocess.run([sys.executable, str(checker), str(plan), str(measured)])
    return result.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv))
