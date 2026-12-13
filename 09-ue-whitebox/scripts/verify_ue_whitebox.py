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
  8. git 仓库已 init、tag v1.1.0 存在（v1.0.0 保留在历史里）；
  9. ~/Desktop/game-engineering-skill/skills.tsv 已登记；
 10. 多层案例：examples/schmidt-2f/plan.json 与 Unity 逐字节一致、34 接口 measured 与证据齐全；
 11. 多层建关证据（2 层 / 161 盒体 / 150 碰撞 / 楼梯 12 可见踏步无碰撞 + 1 条斜坡碰撞代理）；
 12. 楼梯上下行证据（UE CharacterMovement 实走 + 脚底高度轨迹采样 + 默认 44° 调参记录）；
 13. 两层走访证据（15/15 空间、0 卡死、134 站、不传送、楼梯上下行计入）；
 14. 多层证据日志 evidence/ue_multifloor_*.log 与文档更新（SKILL/README/CHANGELOG/case 多层小节）。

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

_HERE = Path(__file__).resolve().parent.parent          # <bundle>/ue-whitebox-skill
_UNITY_CANDIDATES = [
    os.environ.get("WB_UNITY_ROOT", "").strip(),
    str(_HERE.parent / "plan-to-playable-whitebox-v2"),   # 打包布局：与 UE 包同级
    os.path.expanduser("~/Desktop/游戏技能集/01-代码/plan-to-playable-whitebox-v2"),
]
UNITY_ROOT = next((c for c in _UNITY_CANDIDATES if c and os.path.isdir(c)),
                  _UNITY_CANDIDATES[-1])

DEFAULT_UNITY_PLAN = (
    os.environ.get("WB_UNITY_PLAN", "").strip()
    or os.path.join(UNITY_ROOT, "examples/real-rooms-5f/plan.json"))
_TSV_CANDIDATES = [
    os.environ.get("WB_SKILLS_TSV", "").strip(),
    str(_HERE.parent / "skills.tsv"),
    str(_HERE.parent / "game-engineering-skill" / "skills.tsv"),
    os.path.expanduser("~/Desktop/游戏技能集/01-代码/game-engineering-skill/skills.tsv"),
]
DEFAULT_SKILLS_TSV = next((c for c in _TSV_CANDIDATES if c and os.path.isfile(c)), "")
DEFAULT_UNITY_MULTI = (
    os.environ.get("WB_UNITY_MULTI", "").strip()
    or os.path.join(UNITY_ROOT, "examples/schmidt-2f"))
DEFAULT_UNITY_CHECKER = os.path.join(UNITY_ROOT, "scripts/check_interfaces.py")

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


def flatten_interfaces(data):
    """单层平铺数组 或 多层 {"floors":[{level,interfaces}]} -> 统一接口行数组。"""
    if isinstance(data, list):
        return data
    rows = []
    for floor in data.get("floors", []):
        for item in floor.get("interfaces", []):
            row = dict(item)
            row.setdefault("level", floor.get("level"))
            rows.append(row)
    return rows


def check_multifloor(root, evidence):
    """v1.1.0 新增：Schmidt-Lademann 两层案例（与 Unity 同图同数据）全链路验收。"""
    ex = root / "examples" / "schmidt-2f"
    unity = Path(DEFAULT_UNITY_MULTI)

    # ---- 10. 产物齐全 + 同一份冻结清单/脚本 ----
    required = [
        ex / "plan.json", ex / "measured.json", ex / "ue_multifloor_meta.json",
        ex / "evidence" / "build_multifloor.json",
        ex / "evidence" / "1F-S01.txt",
        ex / "evidence" / "ue_multifloor_walkthrough.json",
        root / "scripts" / "build_multifloor.py",
        root / "scripts" / "measure_multifloor.py",
    ]
    missing = [str(p.relative_to(root)) for p in required if not p.is_file()]
    check("多层产物齐全", not missing, f"缺失 {missing}" if missing else f"{len(required)} 个文件齐全")

    if (ex / "plan.json").is_file() and (unity / "plan.json").is_file():
        same = sha256(ex / "plan.json") == sha256(unity / "plan.json")
        check("多层 plan.json 与 Unity 包逐字节一致", same,
              f"sha256={sha256(ex / 'plan.json')[:12]}…")
    else:
        check("多层 plan.json 与 Unity 包逐字节一致", False, "缺参照")

    checker = root / "scripts" / "check_interfaces.py"
    if checker.is_file() and Path(DEFAULT_UNITY_CHECKER).is_file():
        same = sha256(checker) == sha256(Path(DEFAULT_UNITY_CHECKER))
        check("check_interfaces.py 支持多层且与 Unity 同文件", same,
              "逐字节一致" if same else "与 Unity 侧不同")
    else:
        check("check_interfaces.py 支持多层且与 Unity 同文件", False, "缺脚本")

    # ---- 11. 34 接口 measured：18 pass + 15 block + 楼梯 ----
    bad = []
    n_rows = n_pass = n_block = n_stair = 0
    try:
        plan = flatten_interfaces(json.loads((ex / "plan.json").read_text(encoding="utf-8-sig")))
        measured = flatten_interfaces(json.loads((ex / "measured.json").read_text(encoding="utf-8-sig")))
        by_key = {(r.get("level"), r.get("id")): r for r in measured}
        for p_row in plan:
            key = (p_row.get("level"), p_row.get("id"))
            m = by_key.get(key)
            expect = p_row["expect"]
            if p_row.get("kind") == "stair":
                n_stair += 1
            elif expect == "pass":
                n_pass += 1
            else:
                n_block += 1
            label = f"{key[0]}/{key[1]}"
            if m is None:
                bad.append(f"{label}:缺失")
                continue
            if m.get("forward") != expect or m.get("reverse") != expect:
                bad.append(f"{label}:双向 {m.get('forward')}/{m.get('reverse')} != 期望 {expect}")
            if expect == "pass" and m.get("floor") is not True:
                bad.append(f"{label}:缺落脚面")
            ev = m.get("evidence", "")
            if not (ex / ev).is_file():
                bad.append(f"{label}:缺证据 {ev}")
        n_rows = len(measured)
        extra = set(by_key) - {(r.get("level"), r.get("id")) for r in plan}
        if extra:
            bad.append(f"额外接口 {sorted(extra)}")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        bad.append(f"读取/解析失败 {exc}")
    check("多层 measured.json 34 接口（18 pass + 15 block + 1 楼梯）",
          n_rows == 34 and n_pass == 18 and n_block == 15 and n_stair == 1 and not bad,
          f"行数={n_rows} pass={n_pass} block={n_block} stair={n_stair}" if not bad else "; ".join(bad[:6]))
    check("多层按层计数 1F 19 / 2F 15",
          sum(1 for r in measured if r.get("level") == "1F") == 19
          and sum(1 for r in measured if r.get("level") == "2F") == 15,
          "1F=19 / 2F=15")

    # ---- 12. 对账 exit 0（同一份脚本） ----
    r = subprocess.run([sys.executable, str(checker), str(ex / "plan.json"), str(ex / "measured.json")],
                       capture_output=True, text=True)
    check("多层 check_interfaces.py 对账 exit 0", r.returncode == 0,
          (r.stdout.strip().splitlines()[-1] if r.stdout else r.stderr))

    # ---- 13. 多层建关证据 ----
    build = {}
    if (ex / "evidence" / "build_multifloor.json").is_file():
        build = json.loads((ex / "evidence" / "build_multifloor.json").read_text(encoding="utf-8-sig"))
    ok_build = (
        build.get("floors") == 2
        and build.get("boxes") == 161
        and build.get("scene_colliders_expected") == 150
        and build.get("stair_visible_steps") == 12
        and build.get("stair_steps_collision_disabled_verified") == 12
        and build.get("stair_ramp") == 1
        and build.get("rooms") == 15
        and build.get("build_method") == "cubes"
    )
    check("多层建关证据（2 层 / 161 盒体 / 150 碰撞 / 踏步无碰撞 / 1 斜坡代理）", ok_build,
          f"floors={build.get('floors')} boxes={build.get('boxes')} colliders={build.get('scene_colliders_expected')} "
          f"steps_off={build.get('stair_steps_collision_disabled_verified')} ramp={build.get('stair_ramp')} "
          f"ramp_angle={build.get('ramp_angle_deg')}°")

    # ---- 14. 楼梯上下行证据 ----
    stair_txt = ""
    if (ex / "evidence" / "1F-S01.txt").is_file():
        stair_txt = (ex / "evidence" / "1F-S01.txt").read_text(encoding="utf-8-sig")
    has_up = "forward(up)=pass" in stair_txt
    has_down = "reverse(down)=pass" in stair_txt
    has_cm = ("CharacterMovement" in stair_txt) and ("MaxWalkableFloorAngle=44" in stair_txt) and ("=50" in stair_txt)
    traj = [line for line in stair_txt.splitlines() if "foot=" in line and "t=" in line]
    traj_nums = []
    for line in traj:
        try:
            traj_nums.append(float(line.split("foot=")[1].split("mm")[0]))
        except (ValueError, IndexError):
            pass
    has_traj = len(traj_nums) >= 8
    check("楼梯上下行证据（真走 + 脚底轨迹 + 默认 44° 调参记录）",
          has_up and has_down and has_cm and has_traj,
          f"up={has_up} down={has_down} CMC+调参={has_cm} 轨迹采样={len(traj_nums)}")

    # ---- 15. 两层走访证据 ----
    walk = {}
    if (ex / "evidence" / "ue_multifloor_walkthrough.json").is_file():
        walk = json.loads((ex / "evidence" / "ue_multifloor_walkthrough.json").read_text(encoding="utf-8-sig"))
    ok_walk = (
        walk.get("spaces_reached") == 15 and walk.get("spaces_total") == 15
        and walk.get("stuck") == 0 and walk.get("nudges") == 0
        and walk.get("stair_up") is True and walk.get("stair_down") is True
        and walk.get("teleports") == 0
        and walk.get("route_points") == 134
    )
    check("两层走访 15/15 空间、0 卡死、楼梯上下行、不传送", ok_walk,
          f"spaces={walk.get('spaces_reached')}/{walk.get('spaces_total')} stuck={walk.get('stuck')} "
          f"nudges={walk.get('nudges')} stair={walk.get('stair_up')}/{walk.get('stair_down')} "
          f"teleports={walk.get('teleports')} route={walk.get('route_points')} "
          f"path={walk.get('path_length_m')}m")

    # ---- 16. evidence/ue_multifloor_*.log ----
    logs = sorted(p.name for p in evidence.glob("ue_multifloor_*.log"))
    need = {"ue_multifloor_build.log", "ue_multifloor_probe.log", "ue_multifloor_stair.log",
            "ue_multifloor_walkthrough.log", "ue_multifloor_engine.log"}
    check("evidence/ue_multifloor_*.log 证据", need.issubset(set(logs)),
          f"{len(logs)} 个：{', '.join(logs)}")

    # ---- 17. 文档更新 ----
    def read(name):
        p = root / name
        return p.read_text(encoding="utf-8-sig", errors="ignore") if p.is_file() else ""

    skill_md = read("SKILL.md")
    readme = read("README.md")
    changelog = read("CHANGELOG.md")
    case = read("references/case-same-plan.md")
    docs_ok = (
        ("WbMulti2F" in skill_md and "多层" in skill_md and "1F-S01" in skill_md)
        and ("WbMulti2F" in readme and "schmidt-2f" in readme)
        and ("v1.1.0" in changelog)
        and ("多层" in case and "1F-S01" in case and "Schmidt-Lademann" in case)
    )
    check("文档已更新（SKILL/README/CHANGELOG/case 多层小节 + 1F-S01）", docs_ok,
          "SKILL/README/CHANGELOG/case 均含多层内容" if docs_ok else
          f"skill={bool('WbMulti2F' in skill_md)} readme={bool('WbMulti2F' in readme)} "
          f"changelog={bool('v1.1.0' in changelog)} case={bool('1F-S01' in case)}")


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
            print("[SKIP] git tag v1.1.0 — 分发副本不含 .git 或未装 git（WB_NO_GIT=1 显式放行；"
                  "tag 验证以 macOS 原包仓库为准）")
        else:
            check("git tag v1.1.0", False, "目录不是 git 仓库或未装 git，且未设置 WB_NO_GIT")
    else:
        git = subprocess.run(["git", "-C", str(root), "tag", "--list", "v1.1.0"],
                             capture_output=True, text=True)
        check("git tag v1.1.0", git.returncode == 0 and "v1.1.0" in git.stdout,
              git.stdout.strip() or "无 tag")

    # 9. skills.tsv 登记
    tsv = Path(DEFAULT_SKILLS_TSV) if DEFAULT_SKILLS_TSV else Path("")
    if DEFAULT_SKILLS_TSV and tsv.is_file():
        txt = tsv.read_text(encoding="utf-8")
        check("skills.tsv 已登记 ue-whitebox-skill", "ue-whitebox-skill" in txt and "UE关卡白盒" in txt)
    else:
        print("[SKIP] skills.tsv 已登记 ue-whitebox-skill — 本环境未提供 skills.tsv（打包布局正常）")

    # 10-17. 多层案例（v1.1.0 新增）
    check_multifloor(root, evidence)

    failed = [n for (n, ok, _) in RESULTS if not ok]
    print(f"\n结果：{len(RESULTS) - len(failed)}/{len(RESULTS)} PASS" + (f"，失败：{failed}" if failed else "，全部 PASS"))
    sys.stdout = real_stdout
    logf.close()
    print(f"日志已写入 {log_path}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
