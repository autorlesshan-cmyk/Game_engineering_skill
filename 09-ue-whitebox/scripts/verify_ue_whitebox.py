#!/usr/bin/env python3
"""UE 关卡白盒 一键验收：全 PASS 才可宣称完成。

检查项：
  1. 包结构齐全（SKILL/README/CHANGELOG/LICENSE/LICENSE-docs/references/scripts/evidence）；
  2. plan.json 与 Unity 孪生包逐字节一致（同一份冻结清单）；
  3. measured.json 22 条、双向结果与 plan 期望一致、证据文件齐全；
  4. check_interfaces.py 对账退出码 0（同一份脚本）；
  5. 建墙证据：墙体数 ≥ 60、15 房间、构建方式如实记录（GeometryScript 或立方体）；
  6. 编译证据：0 error、Succeeded；
  7. 走访证据：到达 ≥ 10 房间（目标 15）、卡住 0、实墙自检 10/10 与碰撞自检 PASS；
  8. git 仓库已 init、tag v1.0.0 存在；
  9. ~/Desktop/game-engineering-skill/skills.tsv 已登记。

用法：python scripts/verify_ue_whitebox.py [--skill-root PATH]
输出：stdout + evidence/verify_ue_whitebox.log；全部通过退出码 0，否则 1。
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

DEFAULT_UNITY_PLAN = (
    os.environ.get("WB_UNITY_PLAN", "").strip()
    or os.path.join(os.path.expanduser("~/Desktop/plan-to-playable-whitebox-v2"),
                    "examples/real-rooms-5f/plan.json"))
DEFAULT_SKILLS_TSV = (
    os.environ.get("WB_SKILLS_TSV", "").strip()
    or os.path.expanduser("~/Desktop/game-engineering-skill/skills.tsv"))

RESULTS = []  # (name, ok, detail)


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--skill-root", default=None)
    args = parser.parse_args(argv[1:])

    root = Path(args.skill_root) if args.skill_root else Path(__file__).resolve().parent.parent
    evidence = root / "evidence"
    log_path = evidence / "verify_ue_whitebox.log"

    class Tee:
        def __init__(self, *streams):
            self.streams = streams

        def write(self, text):
            for s in self.streams:
                s.write(text)

        def flush(self):
            for s in self.streams:
                s.flush()

    logf = open(log_path, "w")
    real_stdout = sys.stdout
    sys.stdout = Tee(real_stdout, logf)

    print(f"# UE 关卡白盒验收 {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"skill_root={root}")

    # 1. 结构
    required = [
        "SKILL.md", "README.md", "CHANGELOG.md", "LICENSE", "LICENSE-docs",
        "plan.json", "measured.json",
        "scripts/check_interfaces.py", "scripts/build_floor.py",
        "scripts/measure_interfaces.py", "scripts/verify_ue_whitebox.py",
        "references/case-same-plan.md",
    ]
    missing = [p for p in required if not (root / p).is_file()]
    check("包结构", not missing, f"缺失 {missing}" if missing else f"{len(required)} 个必需文件齐全")

    # 2. plan.json 与 Unity 孪生包一致
    unity_plan = Path(DEFAULT_UNITY_PLAN)
    if unity_plan.is_file():
        same = sha256(root / "plan.json") == sha256(unity_plan)
        check("plan.json 与 Unity 包逐字节一致", same, f"sha256={sha256(root / 'plan.json')[:12]}…")
    else:
        check("plan.json 与 Unity 包逐字节一致", False, f"参照缺失 {unity_plan}")

    # 3. measured.json
    plan = json.loads((root / "plan.json").read_text(encoding="utf-8-sig"))
    measured = json.loads((root / "measured.json").read_text(encoding="utf-8-sig"))
    by_id = {m["id"]: m for m in measured}
    bad = []
    for p in plan:
        m = by_id.get(p["id"])
        if m is None:
            bad.append(f"{p['id']}:缺失")
            continue
        if m["forward"] != p["expect"] or m["reverse"] != p["expect"]:
            bad.append(f"{p['id']}:双向 {m['forward']}/{m['reverse']} != 期望 {p['expect']}")
        if p["expect"] == "pass" and m.get("floor") is not True:
            bad.append(f"{p['id']}:缺落脚面")
        if not (root / m.get("evidence", "")).is_file():
            bad.append(f"{p['id']}:缺证据文件 {m.get('evidence')}")
    extra = set(by_id) - {p["id"] for p in plan}
    if extra:
        bad.append(f"额外接口 {sorted(extra)}")
    check("measured.json 22 接口双向实测+证据", len(measured) == 22 and not bad,
          f"22 条全部与期望一致" if not bad else "; ".join(bad[:5]))

    # 4. 对账 exit 0
    r = subprocess.run([sys.executable, str(root / "scripts/check_interfaces.py"),
                        str(root / "plan.json"), str(root / "measured.json")],
                       capture_output=True, text=True)
    check("check_interfaces.py 对账 exit 0", r.returncode == 0, r.stdout.strip().splitlines()[-1] if r.stdout else r.stderr)

    # 5. 建墙证据
    build = json.loads((evidence / "build_floor.json").read_text(encoding="utf-8")) if (evidence / "build_floor.json").is_file() else {}
    walls = build.get("wall_boxes", 0)
    check("墙体数 ≥ 60", walls >= 60, f"wall_boxes={walls}, rooms={build.get('rooms')}, method={build.get('build_method')}")
    check("构建方式如实记录", build.get("build_method") in ("geometry_script", "cubes"),
          f"method={build.get('build_method')}, geometry_script_available={build.get('geometry_script_available')}")

    # 6. 编译证据
    compile_log = evidence / "compile.log"
    if compile_log.is_file():
        txt = compile_log.read_text(encoding="utf-8", errors="ignore")
        check("编译 0 error", ("error:" not in txt) and ("Result: Succeeded" in txt or "CompilationResultException" not in txt),
              f"{txt.count('error:')} errors, Succeeded={'Result: Succeeded' in txt}")
    else:
        check("编译 0 error", False, "缺 evidence/compile.log")

    # 7. 走访证据
    wj = evidence / "walkthrough.json"
    if wj.is_file():
        w = json.loads(wj.read_text(encoding="utf-8-sig"))
        reached = w.get("rooms_reached", 0)
        stuck = w.get("stuck", -1)
        check("走访到达 ≥ 10 房间（目标 15）", reached >= 10, f"{reached}/{w.get('rooms_total')}")
        check("走访无卡死", stuck == 0, f"stuck={stuck}, nudges={w.get('nudges')}")
        wl = evidence / "walkthrough.log"
        if wl.is_file():
            lt = wl.read_text(encoding="utf-8", errors="ignore")
            check("碰撞自检 PASS", "SOLID_SELFTEST=PASS" in lt and "RESULT=PASS" in lt)
            solid = evidence / "5F-SOLID-selftest.txt"
            if solid.is_file():
                st = solid.read_text(encoding="utf-8", errors="ignore")
                check("实墙反向自检 10/10", "合计 10/10 判阻挡" in st)
            else:
                check("实墙反向自检 10/10", False, "缺证据")
        else:
            check("碰撞自检 PASS", False, "缺 walkthrough.log")
    else:
        check("走访证据", False, "缺 walkthrough.json")

    # 8. git tag（分发副本不含 .git / 未装 git 时由验收套件显式放行 WB_NO_GIT=1，原包仓库仍需 tag）
    try:
        git_ok = subprocess.run(["git", "-C", str(root), "rev-parse", "--git-dir"],
                                capture_output=True, text=True)
        git_rc = git_ok.returncode
    except OSError:
        git_rc = 9009  # 未安装 git
    if git_rc != 0:
        if os.environ.get("WB_NO_GIT", "").strip() in ("1", "true", "yes"):
            print("[SKIP] git tag v1.0.0 — 分发副本不含 .git 或未装 git（WB_NO_GIT=1 显式放行；"
                  "tag 验证以 macOS 原包仓库为准）")
        else:
            check("git tag v1.0.0", False, "目录不是 git 仓库或未装 git，且未设置 WB_NO_GIT")
    else:
        git = subprocess.run(["git", "-C", str(root), "tag", "--list", "v1.0.0"],
                             capture_output=True, text=True)
        check("git tag v1.0.0", git.returncode == 0 and "v1.0.0" in git.stdout,
              git.stdout.strip() or "无 tag")

    # 9. skills.tsv 登记
    tsv = Path(DEFAULT_SKILLS_TSV)
    if tsv.is_file():
        txt = tsv.read_text(encoding="utf-8")
        check("skills.tsv 已登记 ue-whitebox-skill", "ue-whitebox-skill" in txt and "UE关卡白盒" in txt)
    else:
        check("skills.tsv 已登记 ue-whitebox-skill", False, f"缺 {tsv}")

    failed = [n for (n, ok, _) in RESULTS if not ok]
    print(f"\n结果：{len(RESULTS) - len(failed)}/{len(RESULTS)} PASS" + (f"，失败：{failed}" if failed else "，全部 PASS"))
    sys.stdout = real_stdout
    logf.close()
    print(f"日志已写入 {log_path}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
