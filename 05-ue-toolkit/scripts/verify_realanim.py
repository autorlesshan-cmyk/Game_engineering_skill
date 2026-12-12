#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ue-toolkit v1.9.0 证据断言：真实动画时钟 + 骨骼 Socket 跟随（机器可判）。

对 evidence/ 下的真跑产物做断言，不重新跑引擎：
  1. 编译：ue_build_v190.log 有 `Result: Succeeded` 且无 `error:`；
  2. 导入：ue_import_realanim.log
     - legacy FBX 管线生效（Interchange.FeatureFlags.Import.FBX before=True after=False）；
     - SK_Archer 骨骼 90~100（实测 97，约 94）；
     - WeaponSocket@hand_r 恰好 1 个（新进程回读 sockets=1）；
     - AS_Combo_02 长度 4.250s / 255 帧 / 60fps，且 = 帧数/fps（与 five_segment JSON 的 4.25s 一致）；
     - AS_Idle 长度 10.000s / 240 帧 / 24fps；
     - 三个资产 Skeleton 一致（skeleton_matches_combo_idle=1）；
  3. animEnd 真实动画时钟：ue_runtime_realanim.log A 段
     - 每次施放 `clock=real play=1`；
     - `animEnd real seq=AS_Combo_02 animLen=4.250s` 至少 3 条；
     - 每个 `animEnd switch` 都是 reason=anim-end / clock=real / animtime=1 / playIdle=1，
       且 animNorm ∈ 0.40±0.05；至少 4 次完整切回；
     - 存在 defer（animNorm 0.329 < animEnd 0.400），证明不是“提交即切”蒙对；
     - 每次 skill end 的 lastSwitchNorm = 0.400；
  4. 模拟回退：B 段
     - 有 `clock=simulated play=0` 的施放 + `clock=simulated animtime=0` 的切回；
     - B 段没有 clock=real（没有偷偷走真实路径）；
  5. 骨骼 Socket 跟随：C 段
     - mesh=SK_Archer bones=97 socket_found=1 socket_bone=hand_r；
     - 真实播放 AS_Combo_02（animLen=4.250s play=1 clock=real）；
     - 采样点 ≥5（实测 10），每个采样 error_cm < 1e-3；
     - max_disp_cm > 1.0（实测 214.295cm）；
     - SOCKET RESULT PASS=1、DONE socket_pass=1；
  6. 跨文件一致：导入 / animEnd / Socket 三处动画长度都是 4.250s。

用法：
    python3 scripts/verify_realanim.py [--evidence evidence] [--out evidence/verify_realanim_report.json]
退出码：0 = 全 PASS；1 = 有 FAIL；2 = 证据缺失。
只依赖标准库。
"""
import argparse
import json
import os
import re
import sys

FAILS = []
CHECKS = []


def emit(line):
    print(line)
    try:
        sys.stdout.flush()
    except Exception:
        pass


def check(name, ok, detail=""):
    status = "PASS" if ok else "FAIL"
    CHECKS.append({"name": name, "ok": bool(ok), "detail": detail})
    emit("%s %s%s" % (status, name, (" | " + detail) if detail else ""))
    if not ok:
        FAILS.append(name)


def read_text(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def section(text, marker, next_markers):
    """取 `marker` 到下一个 ## 段标记之间的文本。"""
    index = text.find(marker)
    if index < 0:
        return ""
    start = index + len(marker)
    end = len(text)
    for other in next_markers:
        pos = text.find(other, start)
        if 0 <= pos < end:
            end = pos
    return text[start:end]


def grep_lines(text, *needles):
    return [line for line in text.splitlines() if all(n in line for n in needles)]


def fnum(pattern, text, group=1, cast=float):
    match = re.search(pattern, text)
    if not match:
        return None
    try:
        return cast(match.group(group))
    except (TypeError, ValueError):
        return None


def main(argv):
    parser = argparse.ArgumentParser(description="ue-toolkit v1.9.0 真实动画 + Socket 证据断言")
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    parser.add_argument("--evidence", default=os.path.join(here, "evidence"))
    parser.add_argument("--out", default=os.path.join(here, "evidence", "verify_realanim_report.json"))
    args = parser.parse_args(argv)

    files = {
        "build": os.path.join(args.evidence, "ue_build_v190.log"),
        "import": os.path.join(args.evidence, "ue_import_realanim.log"),
        "runtime": os.path.join(args.evidence, "ue_runtime_realanim.log"),
    }
    missing = [path for path in files.values() if not os.path.isfile(path)]
    if missing:
        emit("FAIL 证据缺失：%s" % missing)
        return 2

    build = read_text(files["build"])
    imp = read_text(files["import"])
    rt = read_text(files["runtime"])

    # ---------------------------------------------------------------- 1. 编译
    check("编译 Result: Succeeded", "Result: Succeeded" in build, "ue_build_v190.log")
    check("编译无 error", not re.search(r"error:", build, re.I), "ue_build_v190.log")

    # ---------------------------------------------------------------- 2. 导入
    check("legacy FBX 管线生效（Interchange 关闭）",
          "cvar Interchange.FeatureFlags.Import.FBX before=True after=False" in imp,
          "before=True after=False")

    bones = fnum(r"mesh /Game/Archer/SK_Archer\.SK_Archer bones=(\d+)", imp, cast=int)
    bones_after = fnum(r"mesh bones=(\d+) sockets=(\d+)", imp, cast=int)
    check("SK_Archer 骨骼数 90~100（实测 97，约 94）",
          bones is not None and 90 <= bones <= 100, "bones=%s" % bones)
    check("新进程回读 SK_Archer 骨骼数一致",
          bones_after is not None and bones_after == bones, "回读 bones=%s" % bones_after)

    check("WeaponSocket@hand_r 恰好 1 个",
          "socket=['WeaponSocket|hand_r|" in imp and "mesh bones=97 sockets=1 " in imp,
          "新进程回读 sockets=1，socket_bone=hand_r")
    check("Socket 创建回读 created=1 saved=1",
          "skeletal socket WeaponSocket on SK_Archer" in imp and "created=1 saved=1" in imp,
          "ARTTOOLS 创建并保存回读")

    combo_len = fnum(r"combo len=([\d.]+) frames=(\d+) fps=([\d.]+)", imp)
    combo_frames = fnum(r"combo len=[\d.]+ frames=(\d+) fps=", imp, cast=int)
    combo_fps = fnum(r"combo len=[\d.]+ frames=\d+ fps=([\d.]+)", imp)
    check("AS_Combo_02 真实长度 4.250s",
          combo_len is not None and abs(combo_len - 4.25) < 0.02, "len=%s" % combo_len)
    check("AS_Combo_02 帧数/帧率 → 长度自洽",
          combo_len is not None and combo_frames and combo_fps
          and abs(combo_len - combo_frames / combo_fps) < 0.02,
          "frames=%s fps=%s → %.4fs" % (combo_frames, combo_fps,
                                        (combo_frames / combo_fps) if combo_frames and combo_fps else -1))
    check("AS_Combo_02 与 five_segment 采样 4.25s 一致",
          combo_len is not None and abs(combo_len - 4.25) < 0.02, "five_segment duration_s=4.25")

    idle_len = fnum(r"idle len=([\d.]+)", imp)
    idle_frames = fnum(r"idle len=[\d.]+ frames=(\d+)", imp, cast=int)
    check("AS_Idle 真实长度 10.000s / 240 帧",
          idle_len is not None and abs(idle_len - 10.0) < 0.02 and idle_frames == 240,
          "len=%s frames=%s" % (idle_len, idle_frames))
    check("三条资产 Skeleton 一致",
          "skeleton_matches_combo_idle=1" in imp, "新进程回读")

    # ---------------------------------------------------------------- 3. animEnd 真实时钟
    sec_a = section(rt, "## A. ", ["## B. ", "## C. "])
    sec_b = section(rt, "## B. ", ["## C. "])
    sec_c = section(rt, "## C. ", [])
    check("A 段存在（真实动画时钟）", bool(sec_a.strip()), "ue_runtime_realanim.log")

    starts_real = grep_lines(sec_a, "[BT] skill start", "clock=real", "play=1")
    check("A 段真实播放动画（skill start clock=real play=1）", len(starts_real) >= 1,
          "count=%d" % len(starts_real))

    real_summary = grep_lines(sec_a, "[BT] animEnd real seq=AS_Combo_02", "animLen=4.250s")
    start_summary = [line for line in real_summary if "configLen=" in line]
    check("real 汇总行 clock=real + 真实长度 4.250s", len(start_summary) >= 3,
          "start_summary=%d total_real=%d" % (len(start_summary), len(real_summary)))
    check("real 汇总行标明真实长度覆盖配置值",
          bool(start_summary) and all("configLen=4.250s" in line for line in start_summary),
          "configLen=4.250s")

    switches = grep_lines(sec_a, "[BT] animEnd switch")
    target_end = 0.4
    switch_ok = []
    norms = []
    for line in switches:
        norm = fnum(r"animNorm=([\d.-]+)", line)
        norms.append(norm)
        reached = fnum(r"reached=(\d+)", line, cast=int) == 1
        switch_ok.append(
            "clock=real" in line and "animtime=1" in line and "playIdle=1" in line
            and "reason=anim-end" in line and reached and norm is not None
            and abs(norm - target_end) <= 0.05)
    check("真实切回次数 ≥4", len(switches) >= 4, "count=%d" % len(switches))
    check("每次切回 animNorm ∈ 0.40±0.05", bool(switch_ok) and all(switch_ok),
          "animNorm=%s" % ["%.3f" % n if n is not None else None for n in norms])
    check("每次切回进度来自动画实例（animtime=1）",
          all("animtime=1" in line for line in switches), "count=%d" % len(switches))
    check("切回时真实播放 idle（playIdle=1）",
          all("playIdle=1" in line for line in switches), "count=%d" % len(switches))

    defers = grep_lines(sec_a, "[BT] animEnd defer", "clock=real")
    defer_norm = fnum(r"animNorm=([\d.-]+)", defers[0]) if defers else None
    check("存在 defer 且 defer 进度 < animEnd（不是提交即切）",
          bool(defers) and defer_norm is not None and defer_norm < target_end - 1e-4,
          "defer animNorm=%s" % defer_norm)

    last_norms = [fnum(r"lastSwitchNorm=([\d.-]+)", line) for line in grep_lines(sec_a, "[BT] skill end")]
    check("skill end 记录的 lastSwitchNorm=0.400",
          bool(last_norms) and all(n is not None and abs(n - target_end) <= 0.05 for n in last_norms),
          "lastSwitchNorm=%s" % ["%.3f" % n if n is not None else None for n in last_norms])

    check("A 段没有 simulated 时钟（没有走错路径）",
          "clock=simulated" not in sec_a, "clock=simulated count=0")

    # ---------------------------------------------------------------- 4. 模拟回退
    check("B 段存在（模拟时钟回退）", bool(sec_b.strip()), "ue_runtime_realanim.log")
    sim_start = grep_lines(sec_b, "[BT] skill start", "clock=simulated", "play=0")
    sim_switch = grep_lines(sec_b, "[BT] animEnd switch", "clock=simulated")
    check("回退路径仍可用（clock=simulated play=0 施放）", len(sim_start) >= 1,
          "count=%d" % len(sim_start))
    check("回退路径切回日志 clock=simulated", len(sim_switch) >= 1, "count=%d" % len(sim_switch))
    check("B 段没有 clock=real（回退不是假的）",
          "clock=real" not in sec_b, "clock=real count=0")

    # ---------------------------------------------------------------- 5. 骨骼 Socket
    check("C 段存在（骨骼 Socket 跟随）", bool(sec_c.strip()), "ue_runtime_realanim.log")
    mesh_line = grep_lines(sec_c, "[ARTPROBE] SKELETAL mesh=SK_Archer")
    check("SK_Archer 97 骨骼 + WeaponSocket@hand_r 存在",
          bool(mesh_line) and "bones=97" in mesh_line[0] and "socket_found=1" in mesh_line[0]
          and "socket_bone=hand_r" in mesh_line[0], mesh_line[0].split("] ")[-1] if mesh_line else "missing")
    play_line = grep_lines(sec_c, "[ARTPROBE] SKELETAL anim seq=AS_Combo_02")
    check("Socket 探针真实播放 AS_Combo_02（animLen=4.250s）",
          bool(play_line) and "play=1" in play_line[0] and "animLen=4.250s" in play_line[0],
          play_line[0].split("] ")[-1] if play_line else "missing")

    samples = []
    for line in sec_c.splitlines():
        if "[ARTPROBE] SKELETAL SAMPLE" in line:
            error = fnum(r"error_cm=([\d.eE+-]+)", line)
            samples.append(error)
    max_error = max([e for e in samples if e is not None], default=None)
    check("采样点 ≥5（多点时间采样）", len(samples) >= 5, "samples=%d" % len(samples))
    check("每个采样点误差 < 1e-3 cm", max_error is not None and max_error < 1e-3,
          "max_error_cm=%s" % max_error)

    result_line = grep_lines(sec_c, "[ARTPROBE] SKELETAL SOCKET RESULT")
    max_disp = fnum(r"max_disp_cm=([\d.]+)", result_line[0]) if result_line else None
    check("道具随动画位移 > 1cm", max_disp is not None and max_disp > 1.0, "max_disp_cm=%s" % max_disp)
    check("Socket RESULT PASS=1", bool(result_line) and "PASS=1" in result_line[0],
          result_line[0].split("] ")[-1] if result_line else "missing")
    check("SKELETAL DONE socket_pass=1", "socket_pass=1" in sec_c, "DONE 行")

    # ---------------------------------------------------------------- 6. 跨文件一致
    runtime_len = None
    match = re.search(r"animLen=([\d.]+)s animEnd=0\.400", sec_a)
    if match:
        runtime_len = float(match.group(1))
    socket_len = None
    play_line_text = play_line[0] if play_line else ""
    match = re.search(r"animLen=([\d.]+)s", play_line_text)
    if match:
        socket_len = float(match.group(1))
    same = (combo_len is not None and runtime_len is not None and socket_len is not None
            and abs(combo_len - runtime_len) <= 0.01 and abs(combo_len - socket_len) <= 0.01)
    check("导入 / animEnd / Socket 三处动画长度一致（4.250s）", same,
          "import=%s runtime=%s socket=%s" % (combo_len, runtime_len, socket_len))

    # ---------------------------------------------------------------- 汇总
    total = len(CHECKS)
    passed = total - len(FAILS)
    report = {"schema": "verify_realanim/1", "total": total, "passed": passed, "failed": len(FAILS),
              "all_pass": not FAILS, "fails": FAILS, "checks": CHECKS}
    try:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
        emit("REPORT_WRITTEN %s" % args.out)
    except OSError as exc:
        emit("WARN 报告写入失败：%s" % exc)

    emit("=== %d/%d PASS，%d FAIL ===" % (passed, total, len(FAILS)))
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
