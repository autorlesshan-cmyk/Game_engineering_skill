#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""机器校验多 AI 群体验证证据（evidence/ue_runtime_swarm8.log）。

对齐 Unity 侧那次验证的口径（8 只怪 + 1 目标 / 30 秒 / 施放·命中 / 最小间距 / 0 异常 / 0 NaN / 0 堆叠）：
  - 规模   ：AI 数量 = 8（begin 行 / 逐 AI 统计行 / 汇总行三处一致），跑满 30 秒（state 采样 0.25s 一次，
             覆盖 t≈0 → t=30.00，run_seconds=30）；
  - 施放/命中：总 casts>0、hits>0；每只 AI casts>=1、hits>=1；逐 AI 之和 = 总数；
             行为树 `[BT] CastBestSkill start` 事件数 = 总施放数；`[TEST] dummy hit` 数 = 总命中数
             = Dummy 受击计数 hits_consistent=1；
  - 间距   ：minDist>50（重叠阈值）、overlap_pairs=0 且日志里没有 `multi overlap` 行；
  - 异常   ：anomalies=0、nan=0、invalid_samples=0、alive=8、brain_running=8、targets_ok=8；
             运行段内没有 Error/Warning/Ensure/Fatal 行；
  - 冷却隔离：a) runner 每个采样点检查“同一技能 A 在冷却、B 已冷却完（可施放）”并记
             `[TEST] multi cooldown-isolation`（采样计数 >0，且 cooling_ai != free_ai）；
             b) 日志窗口证据：1.5s 内同时出现“B start 某技能”与“A skip 同一技能 cooling remaining>0”
             ——若冷却全局共享，B 不可能 start；
           c) 8 只 AI 都独立 start 过施放；
  - 性能   ：perf 行存在且 frames/avgFps/p95/max 可解析（-nullrhi headless 口径，30s 内 GC 次数也记录）。

输出：evidence/swarm8_verify_report.json；全部通过退出码 0，否则 1。
用法：python3 scripts/verify_swarm8.py [证据日志路径]
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_LOG = os.path.join(ROOT, "evidence", "ue_runtime_swarm8.log")
DEFAULT_OUT = os.path.join(ROOT, "evidence", "swarm8_verify_report.json")

AI_EXPECTED = 8
RUN_SECONDS_EXPECTED = 30.0
OVERLAP_DISTANCE = 50.0

# Unity 侧已验收数字（仅用于报告里做对照，不作为通过条件）
UNITY_REFERENCE = {
    "ai": 8,
    "targets": 1,
    "run_seconds": 30,
    "casts": 56,
    "hits": 48,
    "anomalies": 0,
    "nan": 0,
    "overlaps": 0,
    "min_spacing_m": 1.377,
}

LINE_RE = re.compile(r"^\[(\d{4}\.\d{2}\.\d{2})-(\d{2})\.(\d{2})\.(\d{2}):(\d{3})\]\[\s*\d+\]")


def line_time(line):
    """日志行前缀时间戳 → 秒（同一次运行的相对顺序够用）。"""
    m = LINE_RE.match(line)
    if not m:
        return None
    _date, hh, mm, ss, ms = m.groups()
    return int(hh) * 3600 + int(mm) * 60 + int(ss) + int(ms) / 1000.0


def payload(line):
    """去掉日志前缀（时间戳/帧号/LogTemp:），只留 [BT]/[TEST] 正文。"""
    m = re.search(r"LogTemp: (.*)$", line)
    return m.group(1) if m else line


def parse_kv(text, key, cast=float):
    m = re.search(r"\b%s=([^\s,]+)" % re.escape(key), text)
    if not m:
        return None
    try:
        return cast(m.group(1))
    except (TypeError, ValueError):
        return m.group(1)


def check(checks, name, ok, detail=""):
    checks.append({"name": name, "ok": bool(ok), "detail": detail})


def main():
    log_path = os.path.abspath(os.path.expanduser(sys.argv[1])) if len(sys.argv) > 1 else DEFAULT_LOG
    if not os.path.isfile(log_path):
        print("找不到证据日志：%s" % log_path, file=sys.stderr)
        return 2

    raw_lines = open(log_path, encoding="utf-8", errors="replace").read().splitlines()
    # 证据文件头部是 # 注释；其余都是原始运行段日志
    lines = [ln for ln in raw_lines if ln and not ln.startswith("#")]
    bodies = [(ln, payload(ln)) for ln in lines]

    checks = []
    metrics = {}

    # ------------------------------------------------------------------
    # 1) begin / spawn / tree-start
    # ------------------------------------------------------------------
    begin = None
    spawns = []
    tree_starts = []
    for line, body in bodies:
        m = re.search(r"\[TEST\] multi begin ais=(\d+) runSeconds=([\d.]+) stagger=([\d.]+) "
                      r"radius=([\d.]+) tree=(\S+) dummy=(\S+) pos=\(([^)]*)\)", body)
        if m:
            begin = {
                "ai": int(m.group(1)), "run_seconds": float(m.group(2)),
                "stagger": float(m.group(3)), "radius": float(m.group(4)),
                "tree": m.group(5), "dummy": m.group(6), "pos": m.group(7),
            }
            continue
        m = re.search(r"\[TEST\] l4 spawn tag=multi-ai(\d+) agent=(\S+) pos=\(([^)]*)\) "
                      r"tree=(\S+) start_delay=([\d.]+)", body)
        if m:
            spawns.append({"index": int(m.group(1)), "agent": m.group(2), "pos": m.group(3),
                           "tree": m.group(4), "start_delay": float(m.group(5))})
            continue
        m = re.search(r"\[TEST\] l4 tree-start tag=multi-ai(\d+) agent=(\S+) tree=(\S+) "
                      r"t=([\d.]+) run=(\d+)", body)
        if m:
            tree_starts.append({"index": int(m.group(1)), "agent": m.group(2),
                                "t": float(m.group(4)), "run": int(m.group(5))})

    check(checks, "找到 8 AI 用例 begin 行", begin is not None,
          "未找到 [TEST] multi begin")
    if begin:
        metrics["begin"] = begin
        check(checks, "begin ais=8", begin["ai"] == AI_EXPECTED, "ais=%s" % begin["ai"])
        check(checks, "begin runSeconds=30", abs(begin["run_seconds"] - RUN_SECONDS_EXPECTED) < 1e-6,
              "runSeconds=%s" % begin["run_seconds"])
        check(checks, "begin 树 = BT_MonsterSwarm8", "BT_MonsterSwarm8" in begin["tree"],
              "tree=%s" % begin["tree"])
    check(checks, "8 条 spawn 行（ai0..ai7 齐全）",
          len(spawns) == AI_EXPECTED and sorted(s["index"] for s in spawns) == list(range(AI_EXPECTED)),
          "spawns=%d" % len(spawns))
    metrics["spawns"] = spawns
    check(checks, "8 条 tree-start 且 run=1",
          len(tree_starts) == AI_EXPECTED and all(t["run"] == 1 for t in tree_starts),
          "tree_starts=%d" % len(tree_starts))

    # ------------------------------------------------------------------
    # 2) 逐 AI 统计行
    # ------------------------------------------------------------------
    per_ai = {}
    for line, body in bodies:
        m = re.search(r"\[TEST\] multi ai(\d+) tag=(\S+) name=(\S+) alive=(\d+) brain_running=(\d+) "
                      r"pos=\(([^)]*)\) target=(\S+) casts=(\d+) skill_a=(\d+) skill_b=(\d+) "
                      r"hits=(\d+) rejects=(\d+) cooldown=(.*)$", body)
        if m:
            per_ai[int(m.group(1))] = {
                "tag": m.group(2), "name": m.group(3), "alive": int(m.group(4)),
                "brain_running": int(m.group(5)), "pos": m.group(6), "target": m.group(7),
                "casts": int(m.group(8)), "skill_a": int(m.group(9)), "skill_b": int(m.group(10)),
                "hits": int(m.group(11)), "rejects": int(m.group(12)), "cooldown": m.group(13),
            }
    metrics["per_ai"] = {str(k): v for k, v in sorted(per_ai.items())}
    check(checks, "8 只 AI 各有逐项统计行", len(per_ai) == AI_EXPECTED,
          "per_ai=%d" % len(per_ai))
    for index in range(AI_EXPECTED):
        item = per_ai.get(index)
        ok = item is not None
        check(checks, "ai%d 有统计行" % index, ok, "" if ok else "缺失")
        if not ok:
            continue
        check(checks, "ai%d alive=1 brain_running=1" % index,
              item["alive"] == 1 and item["brain_running"] == 1,
              "alive=%d brain_running=%d" % (item["alive"], item["brain_running"]))
        check(checks, "ai%d target=TargetDummy_0" % index,
              item["target"] == "TargetDummy_0", "target=%s" % item["target"])
        check(checks, "ai%d 有施放（casts>=1）" % index, item["casts"] >= 1,
              "casts=%d" % item["casts"])
        check(checks, "ai%d 有命中（hits>=1）" % index, item["hits"] >= 1,
              "hits=%d" % item["hits"])

    # ------------------------------------------------------------------
    # 3) 汇总行 / perf 行 / 逐 AI 账目一致性
    # ------------------------------------------------------------------
    summary = None
    for line, body in bodies:
        m = re.search(r"\[TEST\] multi ai=(\d+) casts=(\d+) hits=(\d+) minDist=([\d.]+) "
                      r"overlap_pairs=(\d+) samples=(\d+) alive=(\d+) brain_running=(\d+) "
                      r"targets_ok=(\d+) dummy_hits=(-?\d+) hits_consistent=(\d+) anomalies=(\d+) "
                      r"nan=(\d+) invalid_samples=(\d+) cooldown_iso_samples=(\d+) run_seconds=([\d.]+)",
                      body)
        if m:
            summary = {
                "ai": int(m.group(1)), "casts": int(m.group(2)), "hits": int(m.group(3)),
                "minDist": float(m.group(4)), "overlap_pairs": int(m.group(5)),
                "samples": int(m.group(6)), "alive": int(m.group(7)),
                "brain_running": int(m.group(8)), "targets_ok": int(m.group(9)),
                "dummy_hits": int(m.group(10)), "hits_consistent": int(m.group(11)),
                "anomalies": int(m.group(12)), "nan": int(m.group(13)),
                "invalid_samples": int(m.group(14)), "cooldown_iso_samples": int(m.group(15)),
                "run_seconds": float(m.group(16)),
            }
    metrics["summary"] = summary
    check(checks, "存在 [TEST] multi ai=N casts=... 汇总行", summary is not None, "")
    if summary:
        check(checks, "汇总 ai=8", summary["ai"] == AI_EXPECTED, "ai=%d" % summary["ai"])
        check(checks, "汇总 run_seconds=30", abs(summary["run_seconds"] - RUN_SECONDS_EXPECTED) < 1e-6,
              "run_seconds=%s" % summary["run_seconds"])
        check(checks, "总施放 casts>0", summary["casts"] > 0, "casts=%d" % summary["casts"])
        check(checks, "总命中 hits>0", summary["hits"] > 0, "hits=%d" % summary["hits"])
        check(checks, "命中账目一致 hits == dummy_hits",
              summary["hits"] == summary["dummy_hits"], "hits=%d dummy_hits=%d" % (
                  summary["hits"], summary["dummy_hits"]))
        check(checks, "hits_consistent=1", summary["hits_consistent"] == 1,
              "hits_consistent=%d" % summary["hits_consistent"])
        check(checks, "minDist>50（无重叠）", summary["minDist"] > OVERLAP_DISTANCE,
              "minDist=%.1f" % summary["minDist"])
        check(checks, "overlap_pairs=0（<50 重叠采样次数为 0）", summary["overlap_pairs"] == 0,
              "overlap_pairs=%d" % summary["overlap_pairs"])
        check(checks, "alive=8（30 秒后存活数）", summary["alive"] == AI_EXPECTED,
              "alive=%d" % summary["alive"])
        check(checks, "brain_running=8（行为树都在跑）", summary["brain_running"] == AI_EXPECTED,
              "brain_running=%d" % summary["brain_running"])
        check(checks, "targets_ok=8（都锁定同一目标）", summary["targets_ok"] == AI_EXPECTED,
              "targets_ok=%d" % summary["targets_ok"])
        check(checks, "anomalies=0（异常计数）", summary["anomalies"] == 0,
              "anomalies=%d" % summary["anomalies"])
        check(checks, "nan=0（NaN 位置计数）", summary["nan"] == 0, "nan=%d" % summary["nan"])
        check(checks, "invalid_samples=0", summary["invalid_samples"] == 0,
              "invalid_samples=%d" % summary["invalid_samples"])
        check(checks, "冷却隔离运行时采样 cooldown_iso_samples>0",
              summary["cooldown_iso_samples"] > 0,
              "cooldown_iso_samples=%d" % summary["cooldown_iso_samples"])
        # 逐 AI 账目一致性
        sum_casts = sum(v["casts"] for v in per_ai.values())
        sum_hits = sum(v["hits"] for v in per_ai.values())
        sum_skill_a = sum(v["skill_a"] for v in per_ai.values())
        sum_skill_b = sum(v["skill_b"] for v in per_ai.values())
        check(checks, "逐 AI casts 之和 = 总 casts", sum_casts == summary["casts"],
              "%d vs %d" % (sum_casts, summary["casts"]))
        check(checks, "逐 AI hits 之和 = 总 hits", sum_hits == summary["hits"],
              "%d vs %d" % (sum_hits, summary["hits"]))
        check(checks, "skill_a/skill_b 都被使用过（>0）",
              sum_skill_a > 0 and sum_skill_b > 0, "skill_a=%d skill_b=%d" % (sum_skill_a, sum_skill_b))
        metrics["skill_totals"] = {"skill_a": sum_skill_a, "skill_b": sum_skill_b}

    perf = None
    for line, body in bodies:
        m = re.search(r"\[TEST\] multi perf duration=([\d.]+) frames=(\d+) avgFps=([\d.]+) "
                      r"frameAvgMs=([\d.]+) frameP95Ms=([\d.]+) frameMaxMs=([\d.]+) "
                      r"hitches50=(\d+) hitches100=(\d+) gcCount=(\d+) gcMs=([\d.]+)", body)
        if m:
            perf = {"duration": float(m.group(1)), "frames": int(m.group(2)),
                    "avg_fps": float(m.group(3)), "avg_ms": float(m.group(4)),
                    "p95_ms": float(m.group(5)), "max_ms": float(m.group(6)),
                    "hitches50": int(m.group(7)), "hitches100": int(m.group(8)),
                    "gc_count": int(m.group(9)), "gc_ms": float(m.group(10))}
    metrics["frame"] = perf
    check(checks, "存在 30s 帧时间统计 perf 行", perf is not None, "")
    if perf:
        check(checks, "perf duration≈30s", abs(perf["duration"] - RUN_SECONDS_EXPECTED) < 0.5,
              "duration=%.2f" % perf["duration"])
        check(checks, "perf frames>0 且 avgFps>0",
              perf["frames"] > 0 and perf["avg_fps"] > 0,
              "frames=%d avgFps=%.1f" % (perf["frames"], perf["avg_fps"]))
        check(checks, "frameP95Ms <= frameMaxMs", perf["p95_ms"] <= perf["max_ms"] + 1e-6,
              "p95=%.2f max=%.2f" % (perf["p95_ms"], perf["max_ms"]))
        check(checks, "GC 次数/耗时已记录（>=0）", perf["gc_count"] >= 0 and perf["gc_ms"] >= 0,
              "gcCount=%d gcMs=%.2f" % (perf["gc_count"], perf["gc_ms"]))

    # ------------------------------------------------------------------
    # 4) 30 秒覆盖 + 状态采样
    # ------------------------------------------------------------------
    states = []
    for line, body in bodies:
        m = re.search(r"\[TEST\] multi state t=([\d.]+) samples=(\d+) all_valid=(\d+) alive=(\d+) "
                      r"minDist=([\d.]+) pair=(\S+) positions=\[([^\]]*)\] targets=\[([^\]]*)\] "
                      r"casts=\[([^\]]*)\] cooldown_iso_samples=(\d+)", body)
        if m:
            states.append({
                "t": float(m.group(1)), "samples": int(m.group(2)), "all_valid": int(m.group(3)),
                "alive": int(m.group(4)), "minDist": float(m.group(5)),
                "positions": [p for p in m.group(7).split("),(")],
                "targets": m.group(8).split(","),
                "casts": [int(x) for x in m.group(9).split(",") if x],
                "iso": int(m.group(10)),
            })
    metrics["state_samples"] = len(states)
    check(checks, "有 30s 状态采样", len(states) > 0, "states=%d" % len(states))
    if states:
        first_t, last_t = states[0]["t"], states[-1]["t"]
        check(checks, "30s 覆盖：首采样 t<=1.0", first_t <= 1.0, "first_t=%.2f" % first_t)
        check(checks, "30s 覆盖：末采样 t>=29.5", last_t >= 29.5, "last_t=%.2f" % last_t)
        check(checks, "采样数 >= 100（0.25s 间隔）", len(states) >= 100, "states=%d" % len(states))
        check(checks, "所有采样 all_valid=1", all(s["all_valid"] == 1 for s in states), "")
        check(checks, "所有采样 alive=8", all(s["alive"] == AI_EXPECTED for s in states), "")
        settled = [s for s in states if s["t"] >= 6.0]  # 8 只 AI 最晚 5.6s 启动
        check(checks, "全部 AI 启动后（t>=6.0）所有采样 8 只都有目标 TargetDummy_0",
              len(settled) > 0 and all(s["targets"] == ["TargetDummy_0"] * AI_EXPECTED for s in settled),
              "settled_samples=%d" % len(settled))
        check(checks, "最后一次采样 8 只 AI 都有目标",
              states[-1]["targets"] == ["TargetDummy_0"] * AI_EXPECTED,
              "targets=%s" % states[-1]["targets"])
        min_dist_seen = min(s["minDist"] for s in states)
        check(checks, "采样期最小两两间距 > 50", min_dist_seen > OVERLAP_DISTANCE,
              "min=%.1f" % min_dist_seen)
        overlap_lines = [b for _ln, b in bodies if "[TEST] multi overlap" in b]
        check(checks, "无 <50 重叠日志行", len(overlap_lines) == 0, "%d 行" % len(overlap_lines))

    # ------------------------------------------------------------------
    # 5) 冷却按 AI 隔离的证据
    # ------------------------------------------------------------------
    iso_example = None
    starts = []
    skips = []
    dummy_hits = 0
    for line, body in bodies:
        m = re.search(r"\[TEST\] multi cooldown-isolation t=([\d.]+) skill=(\S+) cooling_ai=(\S+) "
                      r"cooling_remaining=([\d.]+)s cooling_casts=(\d+) free_ai=(\S+) free_casts=(\d+)",
                      body)
        if m:
            iso_example = {"t": float(m.group(1)), "skill": m.group(2),
                           "cooling_ai": m.group(3), "remaining": float(m.group(4)),
                           "cooling_casts": int(m.group(5)), "free_ai": m.group(6),
                           "free_casts": int(m.group(7))}
            continue
        stamp = line_time(line)
        m = re.search(r"\[BT\] CastBestSkill start ai=(\S+) id=(\S+)", body)
        if m:
            starts.append((stamp, m.group(1), m.group(2)))
            continue
        m = re.search(r"\[BT\] CastBestSkill skip ai=(\S+) id=(\S+) cooling remaining=([\d.]+)s", body)
        if m:
            skips.append((stamp, m.group(1), m.group(2), float(m.group(3))))
            continue
        if "[TEST] dummy hit" in body:
            dummy_hits += 1

    check(checks, "存在同一时刻冷却隔离采样行（multi cooldown-isolation）",
          iso_example is not None, "")
    if iso_example:
        check(checks, "隔离采样里 cooling_ai != free_ai（不是同一个 AI）",
              iso_example["cooling_ai"] != iso_example["free_ai"],
              "%s vs %s" % (iso_example["cooling_ai"], iso_example["free_ai"]))
        check(checks, "隔离采样里 A 仍在冷却（remaining>0）",
              iso_example["remaining"] > 0, "remaining=%.2fs" % iso_example["remaining"])
        check(checks, "隔离采样里两边都施放过同一技能",
              iso_example["cooling_casts"] > 0 and iso_example["free_casts"] > 0,
              "cooling_casts=%d free_casts=%d" % (
                  iso_example["cooling_casts"], iso_example["free_casts"]))

    # 窗口证据：B start 同一技能的同时（±1.5s），A 还在冷却（skip remaining>0）
    window_proof = None
    for start_time, start_ai, start_skill in starts:
        if start_time is None:
            continue
        for skip_time, skip_ai, skip_skill, remaining in skips:
            if skip_time is None or skip_ai == start_ai or skip_skill != start_skill:
                continue
            if remaining <= 0 or abs(skip_time - start_time) > 1.5:
                continue
            window_proof = {"start_ai": start_ai, "skill": start_skill,
                            "start_t": start_time, "cooling_ai": skip_ai,
                            "cooling_remaining": remaining, "skip_t": skip_time}
            break
        if window_proof:
            break
    check(checks, "窗口证据：1.5s 内 B 能 start 同一技能而 A 仍在冷却 skip（冷却按 AI 隔离）",
          window_proof is not None,
          "" if window_proof is None else
          "%s 在 t=%.2f 开始 %s，%s 同一时刻剩余冷却 %.2fs 被 skip" % (
              window_proof["start_ai"], window_proof["start_t"], window_proof["skill"],
              window_proof["cooling_ai"], window_proof["cooling_remaining"]))
    metrics["cooldown_isolation"] = {
        "runtime_samples": summary["cooldown_iso_samples"] if summary else None,
        "example": iso_example,
        "window_proof": window_proof,
        "start_events": len(starts),
        "skip_events": len(skips),
    }

    check(checks, "8 只 AI 都独立开始过施放", len({s[1] for s in starts}) == AI_EXPECTED,
          "started_ai=%d" % len({s[1] for s in starts}))

    # 行为树施放事件数 = 汇总 casts；Dummy 受击数 = 汇总 hits
    if summary:
        check(checks, "行为树 CastBestSkill start 数 = 总 casts",
              len(starts) == summary["casts"], "starts=%d casts=%d" % (len(starts), summary["casts"]))
        check(checks, "Dummy 受击日志数 = 总 hits",
              dummy_hits == summary["hits"], "dummy_hit_lines=%d hits=%d" % (dummy_hits, summary["hits"]))

    # 逐 AI 行为树 start 次数 = 逐 AI casts；skill_a/skill_b 也一致
    starts_by_ai = {}
    starts_by_ai_skill = {}
    for _stamp, ai_name, skill in starts:
        starts_by_ai[ai_name] = starts_by_ai.get(ai_name, 0) + 1
        starts_by_ai_skill[(ai_name, skill)] = starts_by_ai_skill.get((ai_name, skill), 0) + 1
    per_ai_ok = True
    details = []
    for index, item in sorted(per_ai.items()):
        name = item["name"]
        got = starts_by_ai.get(name, 0)
        got_a = starts_by_ai_skill.get((name, "skill_a"), 0)
        got_b = starts_by_ai_skill.get((name, "skill_b"), 0)
        ok = got == item["casts"] and got_a == item["skill_a"] and got_b == item["skill_b"]
        per_ai_ok = per_ai_ok and ok
        if not ok:
            details.append("ai%d(%s) bt=%d/%d a=%d/%d b=%d/%d" % (
                index, name, got, item["casts"], got_a, item["skill_a"], got_b, item["skill_b"]))
    check(checks, "逐 AI 行为树 start 次数/技能分布 = 统计行（按 AI 隔离记账）",
          per_ai_ok and len(per_ai) == AI_EXPECTED, "; ".join(details))

    # ------------------------------------------------------------------
    # 6) 运行段无 Error/Warning/Ensure/Fatal
    # ------------------------------------------------------------------
    bad_lines = []
    for line in lines:
        if re.search(r"\b(Error|Warning|Ensure|Fatal)\b", line):
            bad_lines.append(line)
    check(checks, "运行段无 Error/Warning/Ensure/Fatal 行", len(bad_lines) == 0,
          "%d 行" % len(bad_lines))
    metrics["runtime_error_lines"] = len(bad_lines)

    # ------------------------------------------------------------------
    # 7) 与 Unity 侧对照（信息项，不作为通过条件）
    # ------------------------------------------------------------------
    comparison = {}
    if summary:
        comparison = {
            "casts": {"ue": summary["casts"], "unity": UNITY_REFERENCE["casts"],
                      "delta": summary["casts"] - UNITY_REFERENCE["casts"]},
            "hits": {"ue": summary["hits"], "unity": UNITY_REFERENCE["hits"],
                     "delta": summary["hits"] - UNITY_REFERENCE["hits"]},
            "min_spacing_m": {"ue": round(summary["minDist"] / 100.0, 3),
                              "unity": UNITY_REFERENCE["min_spacing_m"],
                              "delta": round(summary["minDist"] / 100.0 - UNITY_REFERENCE["min_spacing_m"], 3)},
            "anomalies": {"ue": summary["anomalies"], "unity": UNITY_REFERENCE["anomalies"]},
            "nan": {"ue": summary["nan"], "unity": UNITY_REFERENCE["nan"]},
            "overlaps": {"ue": summary["overlap_pairs"], "unity": UNITY_REFERENCE["overlaps"]},
            "note": "UE 世界单位 cm；UE 8 AI 停在半径 180 的圆上 → 相邻间距 137.77cm ≈ 1.377m，与 Unity 同几何口径",
        }

    report = {
        "source": os.path.relpath(log_path, ROOT),
        "metrics": metrics,
        "unity_comparison": comparison,
        "checks": checks,
        "ok": all(item["ok"] for item in checks),
        "summary": "%d/%d checks passed" % (
            sum(1 for item in checks if item["ok"]), len(checks)),
    }
    out_path = DEFAULT_OUT
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)

    print("8 AI / 30s 证据校验：%s" % report["summary"])
    for item in checks:
        if not item["ok"]:
            print("  FAIL: %s | %s" % (item["name"], item["detail"]))
    if summary:
        print("  规模：ai=%d run_seconds=%.1f samples=%d" % (
            summary["ai"], summary["run_seconds"], summary["samples"]))
        print("  施放/命中：casts=%d hits=%d dummy_hits=%d hits_consistent=%d" % (
            summary["casts"], summary["hits"], summary["dummy_hits"], summary["hits_consistent"]))
        print("  间距：minDist=%.1f cm (%.3f m) overlap_pairs=%d" % (
            summary["minDist"], summary["minDist"] / 100.0, summary["overlap_pairs"]))
        print("  异常：anomalies=%d nan=%d invalid_samples=%d alive=%d targets_ok=%d" % (
            summary["anomalies"], summary["nan"], summary["invalid_samples"],
            summary["alive"], summary["targets_ok"]))
        print("  冷却隔离：运行时采样=%d 次，窗口证据=%s" % (
            summary["cooldown_iso_samples"], "有" if window_proof else "无"))
    print("报告：%s" % os.path.relpath(out_path, ROOT))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
