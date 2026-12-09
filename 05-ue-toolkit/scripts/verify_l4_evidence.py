#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""机器校验 L4 生命周期运行期证据（evidence/ue_runtime_l4.log）。

四个用例（Die / Stun / Multi / Reuse）逐项断言，不靠人眼读日志：
  Die   ：Pawn 销毁、树停止、其他 AI 的树继续跑（有日志/命中）、[BT] Die self=... remaining_ai=N；
  Stun  ：打断返回 Aborted（result=2）、EnterStun 记录 interrupt_cast=1 skill=...、
          被中断的那次施放没有 animEnd switch、打断后冷却照常开始（reject 出现且递减）；
  Multi ：4 个 AI 都活着/有目标/有施放/有命中、hits 账目与 Dummy 一致、
          两两距离 < 50 = 0、**A 的技能冷却时 B 仍能开始同一技能**（冷却按 AI 隔离）；
  Reuse ：destroy 后同位置重建、ReturnToSpawn 出生点缓存重新初始化（第二次 cache = 新 spawn 位置）、
          重建后 CastBestSkill 从 index=0 skipped_cooling=0 开始、旧冷却不串（stale_cooling=0）。

输出：evidence/l4_verify_report.json；全部通过退出码 0，否则 1。
用法：python3 scripts/verify_l4_evidence.py [证据日志路径]
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_LOG = os.path.join(ROOT, "evidence", "ue_runtime_l4.log")
DEFAULT_OUT = os.path.join(ROOT, "evidence", "l4_verify_report.json")

SECTION_RE = re.compile(r"^# 用例 (\d)/4：([A-Za-z]+)")
LINE_RE = re.compile(r"^\[(\d{4}\.\d{2}\.\d{2})-(\d{2})\.(\d{2})\.(\d{2}):(\d{3})\]\[\s*\d+\]")
MODES = ("Die", "Stun", "Multi", "Reuse")


def line_time(line):
    """日志行前缀时间戳 → 秒（同一次运行的相对顺序够用）。"""
    m = LINE_RE.match(line)
    if not m:
        return None
    _date, hh, mm, ss, ms = m.groups()
    return int(hh) * 3600 + int(mm) * 60 + int(ss) + int(ms) / 1000.0


def parse_seconds(line, key):
    """解析 `remaining=2.60s` 这种带秒后缀的值。"""
    m = re.search(r"\b%s=([\d.]+)s" % re.escape(key), line)
    return float(m.group(1)) if m else None


def parse_kv(line, key, cast=float):
    m = re.search(r"\b%s=([^\s,]+)" % re.escape(key), line)
    if not m:
        return None
    try:
        return cast(m.group(1))
    except (TypeError, ValueError):
        return m.group(1)


def payload(line):
    """去掉日志前缀（时间戳/帧号/LogTemp:），只留 [BT]/[TEST] 正文。"""
    m = re.search(r"LogTemp: (.*)$", line)
    return m.group(1) if m else line


def split_sections(text):
    sections = {mode: [] for mode in MODES}
    current = None
    for line in text.splitlines():
        m = SECTION_RE.match(line)
        if m:
            current = m.group(2)
            continue
        # 跳过证据文件头部/断言说明等注释行，只保留真实运行期日志行
        if not line or line.startswith("#"):
            continue
        if current in sections:
            sections[current].append(line)
    return sections


def check(checks, name, ok, detail=""):
    checks.append({"name": name, "ok": bool(ok), "detail": detail})


def find_index(lines, predicate, start=0):
    for index in range(start, len(lines)):
        if predicate(lines[index]):
            return index
    return -1


def verify_die(lines):
    checks = []
    server = "\n".join(lines)
    die_index = find_index(lines, lambda ln: re.search(r"\[BT\] Die self=\S+ remaining_ai=\d+", ln))
    check(checks, "Die 日志含 self/remaining_ai",
          die_index >= 0, payload(lines[die_index]) if die_index >= 0 else "未找到 [BT] Die self=...")
    if die_index >= 0:
        remaining = parse_kv(payload(lines[die_index]), "remaining_ai", int)
        check(checks, "Die 时 remaining_ai=1（另一只 AI 还活着）", remaining == 1, "remaining_ai=%s" % remaining)

    check(checks, "Die 后 Pawn 已销毁（self_valid=0）",
          "[BT] Die destroyed self_valid=0" in server, "")

    result_index = find_index(lines, lambda ln: "[TEST] die RESULT" in ln)
    check(checks, "存在 [TEST] die RESULT", result_index >= 0, "")
    if result_index >= 0:
        result = payload(lines[result_index])
        for key, expected in (("self_destroyed", 1), ("self_tree_running", 0),
                              ("other_ai_alive", 1), ("other_moved_after_die", 1),
                              ("remaining_ai", 1)):
            value = parse_kv(result, key, int)
            check(checks, "die RESULT %s=%d" % (key, expected), value == expected, "%s=%s" % (key, value))
        for key in ("other_casts_after_die", "other_hits_after_die"):
            value = parse_kv(result, key, int)
            check(checks, "die RESULT %s>0（其他 AI 的树继续跑）" % key,
                  value is not None and value > 0, "%s=%s" % (key, value))

    # 其他 AI 的名字 & Die 之后确实还有它的行为树日志/命中
    other_name = None
    for line in lines:
        m = re.search(r"\[TEST\] l4 spawn tag=die-other agent=(\S+)", line)
        if m:
            other_name = m.group(1)
            break
    check(checks, "找到另一只 AI 的 spawn 日志", other_name is not None, str(other_name))
    if other_name and die_index >= 0:
        after = [ln for ln in lines[die_index:]
                 if re.search(r"\[BT\] CastBestSkill (start|hit) ai=%s\b" % re.escape(other_name), ln)]
        check(checks, "Die 之后其他 AI 仍有 CastBestSkill start/hit 日志",
              len(after) > 0, "%d 行" % len(after))
        after_select = [ln for ln in lines[die_index:] if re.search(r"\[BT\] SelectTarget=", ln)]
        check(checks, "Die 之后其他 AI 仍在选敌", len(after_select) > 0, "%d 行" % len(after_select))
        after_hits = [ln for ln in lines[die_index:] if "[TEST] dummy hit" in ln]
        check(checks, "Die 之后其他 AI 仍打出命中", len(after_hits) > 0, "%d 次" % len(after_hits))
    return checks


def verify_stun(lines):
    checks = []
    interrupted_index = find_index(lines, lambda ln: "[BT] skill interrupted" in ln)
    check(checks, "技能任务被打断（skill interrupted）", interrupted_index >= 0,
          payload(lines[interrupted_index]) if interrupted_index >= 0 else "未找到")
    interrupted_cast = None
    if interrupted_index >= 0:
        text = payload(lines[interrupted_index])
        interrupted_cast = parse_kv(text, "cast", int)
        result_code = parse_kv(text, "result", int)
        check(checks, "打断结果为 Aborted（result=2，EBTNodeResult::Aborted）",
              result_code == 2, "result=%s" % result_code)

    stun_index = find_index(lines, lambda ln: "[BT] EnterStun self=" in ln)
    check(checks, "EnterStun 执行并记录 interrupt_cast=1", stun_index >= 0,
          payload(lines[stun_index]) if stun_index >= 0 else "未找到")
    if stun_index >= 0:
        text = payload(lines[stun_index])
        check(checks, "EnterStun interrupt_cast=1", parse_kv(text, "interrupt_cast", int) == 1,
              text)
        check(checks, "EnterStun skill=melee_01", parse_kv(text, "skill", str) == "melee_01", text)
    check(checks, "EnterStun 正常结束（Second 秒后 end）",
          any("[BT] EnterStun end" in ln for ln in lines), "")
    check(checks, "硬直分支执行到最后（stun-branch-exit 日志）",
          any("[BT] stun-branch-exit" in ln for ln in lines), "")

    # 被中断的 cast 不能有 animEnd defer/switch（收招逻辑不执行）
    defer_casts = set()
    switch_casts = set()
    for line in lines:
        text = payload(line)
        if "[BT] animEnd defer" in text:
            defer_casts.add(parse_kv(text, "cast", int))
        if "[BT] animEnd switch" in text:
            switch_casts.add(parse_kv(text, "cast", int))
    if interrupted_cast is not None:
        check(checks, "被打断的 cast=%s 没有 animEnd defer（收招未提交）" % interrupted_cast,
              interrupted_cast not in defer_casts, "defer casts=%s" % sorted(defer_casts))
        check(checks, "被打断的 cast=%s 没有 animEnd switch（没有切回 idle）" % interrupted_cast,
              interrupted_cast not in switch_casts, "switch casts=%s" % sorted(switch_casts))
    check(checks, "后续成功施放仍有 animEnd defer/switch（收招逻辑本身没被删）",
          len(defer_casts) > 0 and len(switch_casts) > 0,
          "defer=%s switch=%s" % (sorted(defer_casts), sorted(switch_casts)))

    # 冷却从打断时刻起算：打断之后、下一次施放开始之前，出现 reject 且 remaining 递减
    if interrupted_index >= 0:
        next_start = find_index(lines, lambda ln: "[BT] skill start id=" in ln, interrupted_index + 1)
        end_index = next_start if next_start >= 0 else len(lines)
        rejects = [ln for ln in lines[interrupted_index:end_index] if "[BT] skill cooldown" in ln]
        remaining_values = [parse_seconds(payload(ln), "remaining") for ln in rejects]
        remaining_values = [v for v in remaining_values if v is not None]
        check(checks, "打断后冷却照常开始（下一次施放前出现 skill cooldown reject）",
              len(rejects) > 0, "%d 行" % len(rejects))
        check(checks, "冷却剩余时间递减（从打断时刻起算）",
              len(remaining_values) >= 2 and remaining_values[0] > remaining_values[-1],
              "remaining=%s" % [round(v, 2) for v in remaining_values])
        check(checks, "冷却结束后再次施放（打断不阻塞后续施放）", next_start >= 0,
              "next_start_index=%d" % next_start)

    result_index = find_index(lines, lambda ln: "[TEST] stun RESULT" in ln)
    check(checks, "存在 [TEST] stun RESULT", result_index >= 0, "")
    if result_index >= 0:
        result = payload(lines[result_index])
        check(checks, "stun RESULT triggered=1", parse_kv(result, "triggered", int) == 1, result)
        check(checks, "stun RESULT interrupts=1", parse_kv(result, "interrupts", int) == 1, result)
        rejects = parse_kv(result, "post_interrupt_rejects", int)
        check(checks, "stun RESULT post_interrupt_rejects>0（冷却拒绝可观察）",
              rejects is not None and rejects > 0, "post_interrupt_rejects=%s" % rejects)
        casts = parse_kv(result, "casts", int)
        check(checks, "stun RESULT casts>=2（打断后冷却结束还能再施放）",
              casts is not None and casts >= 2, "casts=%s" % casts)
    return checks


def verify_multi(lines):
    checks = []
    final_index = find_index(lines, lambda ln: re.search(r"\[TEST\] multi ai=\d+ casts=", ln))
    check(checks, "存在 [TEST] multi ai=N casts= hits= minDist=", final_index >= 0, "")
    if final_index >= 0:
        result = payload(lines[final_index])
        ai = parse_kv(result, "ai", int)
        casts = parse_kv(result, "casts", int)
        hits = parse_kv(result, "hits", int)
        min_dist = parse_kv(result, "minDist", float)
        overlap = parse_kv(result, "overlap_pairs", int)
        alive = parse_kv(result, "alive", int)
        targets_ok = parse_kv(result, "targets_ok", int)
        consistent = parse_kv(result, "hits_consistent", int)
        dummy_hits = parse_kv(result, "dummy_hits", int)
        check(checks, "multi ai=4", ai == 4, "ai=%s" % ai)
        check(checks, "multi casts>0", casts is not None and casts > 0, "casts=%s" % casts)
        check(checks, "multi hits>0", hits is not None and hits > 0, "hits=%s" % hits)
        check(checks, "multi minDist>50（无位置重叠）", min_dist is not None and min_dist > 50,
              "minDist=%s" % min_dist)
        check(checks, "multi overlap_pairs=0（两两距离 < 50 = 0 次）", overlap == 0,
              "overlap_pairs=%s" % overlap)
        check(checks, "4 个 AI 全部存活", alive == 4, "alive=%s" % alive)
        check(checks, "4 个 AI 都选中了目标", targets_ok == 4, "targets_ok=%s" % targets_ok)
        check(checks, "hits 账目一致（每 AI hits 之和 = Dummy 受击数）",
              consistent == 1 and hits == dummy_hits,
              "hits=%s dummy_hits=%s consistent=%s" % (hits, dummy_hits, consistent))

    # 每个 AI 的逐项统计
    agent_lines = [ln for ln in lines if re.search(r"\[TEST\] multi ai\d+ tag=", ln)]
    check(checks, "4 个 AI 各有逐项统计行", len(agent_lines) == 4, "%d 行" % len(agent_lines))
    for line in agent_lines:
        text = payload(line)
        index = parse_kv(text, "ai", int) if False else re.search(r"\[TEST\] multi ai(\d+)", text).group(1)
        casts = parse_kv(text, "casts", int)
        skill_a = parse_kv(text, "skill_a", int)
        hits = parse_kv(text, "hits", int)
        alive = parse_kv(text, "alive", int)
        target = parse_kv(text, "target", str)
        check(checks, "ai%s 独立选敌（target=TargetDummy_0）" % index,
              target == "TargetDummy_0", "target=%s" % target)
        check(checks, "ai%s 有施放（casts>=1）" % index, casts is not None and casts >= 1,
              "casts=%s" % casts)
        check(checks, "ai%s 施放过 skill_a（skill_a>=1）" % index,
              skill_a is not None and skill_a >= 1, "skill_a=%s" % skill_a)
        check(checks, "ai%s 有命中（hits>=1）" % index, hits is not None and hits >= 1,
              "hits=%s" % hits)
        check(checks, "ai%s alive=1" % index, alive == 1, "alive=%s" % alive)

    # 冷却按 AI 隔离：A 的 skill 在冷却（skip）时，B 仍能开始同一技能
    starts = []   # (time, ai, skill, line)
    skips = []
    for line in lines:
        text = payload(line)
        stamp = line_time(line)
        m = re.search(r"\[BT\] CastBestSkill start ai=(\S+) id=(\S+)", text)
        if m:
            starts.append((stamp, m.group(1), m.group(2), text))
            continue
        m = re.search(r"\[BT\] CastBestSkill skip ai=(\S+) id=(\S+) cooling remaining=([\d.]+)s", text)
        if m:
            skips.append((stamp, m.group(1), m.group(2), float(m.group(3)), text))

    isolation_proof = None
    for start_time, start_ai, start_skill, start_text in starts:
        if start_time is None:
            continue
        for skip_time, skip_ai, skip_skill, remaining, skip_text in skips:
            if skip_ai == start_ai or skip_skill != start_skill or remaining <= 0:
                continue
            if skip_time is None or abs(skip_time - start_time) > 1.0:
                continue
            isolation_proof = (start_ai, skip_ai, skip_skill, remaining, skip_text, start_text)
            break
        if isolation_proof:
            break
    check(checks, "冷却按 AI 隔离（A 冷却 skip 的同时 B 能 start 同一技能）",
          isolation_proof is not None,
          "" if isolation_proof is None else
          "%s 开始 %s，同时 %s 的 %s 仍在冷却 remaining=%.2fs" % (
              isolation_proof[0], isolation_proof[2], isolation_proof[1],
              isolation_proof[2], isolation_proof[3]))

    started_ai = {entry[1] for entry in starts}
    started_skills = {entry[2] for entry in starts}
    check(checks, "4 个 AI 都独立开始过施放", len(started_ai) == 4,
          "started_ai=%s" % sorted(started_ai))
    check(checks, "skill_a 与 skill_b 都被独立选择过", {"skill_a", "skill_b"} <= started_skills,
          "skills=%s" % sorted(started_skills))

    overlap_lines = [ln for ln in lines if "[TEST] multi overlap" in ln]
    check(checks, "没有两两距离 < 50 的重叠记录", len(overlap_lines) == 0,
          "%d 行" % len(overlap_lines))
    return checks


def verify_reuse(lines):
    checks = []
    cache_entries = []  # (index, spawn_vec_str)
    for index, line in enumerate(lines):
        m = re.search(r"\[BT\] ReturnToSpawn cache spawn=\(([^)]*)\)", payload(line))
        if m:
            cache_entries.append((index, m.group(1)))
    check(checks, "ReturnToSpawn 出生点缓存日志出现两次（每次树实例初始化一次）",
          len(cache_entries) == 2, "cache 次数=%d" % len(cache_entries))

    destroy_index = find_index(lines, lambda ln: "[TEST] reuse destroy" in ln)
    check(checks, "存在 reuse destroy 日志（旧 AI 的统计快照）", destroy_index >= 0, "")
    old_casts = None
    if destroy_index >= 0:
        text = payload(lines[destroy_index])
        old_casts = parse_kv(text, "casts", int)
        cooldown = parse_kv(text, "cooldown", str)
        check(checks, "旧 AI 被销毁前已有施放（casts>0）",
              old_casts is not None and old_casts > 0, "casts=%s" % old_casts)
        check(checks, "旧 AI 销毁前处于冷却（cooldown 含 skill_a）",
              cooldown is not None and "skill_a" in cooldown, "cooldown=%s" % cooldown)
    check(checks, "旧 Pawn/控制器已销毁（agent_valid=0 controller_valid=0）",
          "[TEST] reuse destroyed" in "\n".join(lines) and
          re.search(r"reuse destroyed .*agent_valid=0 controller_valid=0", "\n".join(lines)) is not None,
          "")

    respawn_index = find_index(lines, lambda ln: "[TEST] reuse respawn" in ln)
    check(checks, "存在 reuse respawn 日志（同位置重新 spawn）", respawn_index >= 0, "")
    respawn_pos = None
    respawn_agent = None
    if respawn_index >= 0:
        text = payload(lines[respawn_index])
        respawn_agent = parse_kv(text, "agent", str)
        pos = re.search(r"pos=\(([^)]*)\)", text)
        expected = re.search(r"expected_pos=\(([^)]*)\)", text)
        respawn_pos = pos.group(1) if pos else None
        expected_pos = expected.group(1) if expected else None
        casts = parse_kv(text, "casts", int)
        cooldown = parse_kv(text, "cooldown", str)
        stale = parse_kv(text, "stale_cooling", int)
        check(checks, "重建后的 Pawn 位置 = 销毁位置", respawn_pos == expected_pos,
              "pos=%s expected=%s" % (respawn_pos, expected_pos))
        check(checks, "重建后统计从 0 开始（casts=0）", casts == 0, "casts=%s" % casts)
        check(checks, "重建后无冷却（cooldown=None）", cooldown == "None", "cooldown=%s" % cooldown)
        check(checks, "旧冷却没有串到新 Pawn（stale_cooling=0）", stale == 0, "stale_cooling=%s" % stale)

    # 第二次 cache 在 destroy 之后，且值 = 重新 spawn 的位置（缓存确实重建，不是残留）
    if len(cache_entries) == 2 and destroy_index >= 0 and respawn_pos is not None:
        second_index, second_spawn = cache_entries[1]
        check(checks, "第二次 ReturnToSpawn cache 发生在 destroy 之后",
              second_index > destroy_index, "cache_index=%d destroy_index=%d" % (second_index, destroy_index))
        check(checks, "第二次 cache 的 spawn = 重新 spawn 的位置（实例缓存重建）",
              second_spawn == respawn_pos, "cache_spawn=(%s) respawn_pos=(%s)" % (second_spawn, respawn_pos))
        check(checks, "两次 cache 的值不同（证明不是复用旧实例缓存）",
              cache_entries[0][1] != cache_entries[1][1],
              "first=(%s) second=(%s)" % (cache_entries[0][1], cache_entries[1][1]))

    # 重建后 CastBestSkill 从初始状态开始：index=0、skipped_cooling=0
    if respawn_index >= 0:
        fresh_selects = []
        for line in lines[respawn_index:]:
            m = re.search(r"\[BT\] CastBestSkill select ai=(\S+) index=(\d+) id=(\S+) skipped_cooling=(\d+)", payload(line))
            if m:
                fresh_selects.append(m.groups())
        check(checks, "重建后有 CastBestSkill 施放（行为树从初始状态重新跑）",
              len(fresh_selects) > 0, "%d 次" % len(fresh_selects))
        if fresh_selects:
            first = fresh_selects[0]
            check(checks, "重建后首次施放选 index=0（CastBestSkill 实例状态复位）",
                  int(first[1]) == 0, "index=%s" % first[1])
            check(checks, "重建后首次施放 skipped_cooling=0（冷却/跳过状态不串）",
                  int(first[3]) == 0, "skipped_cooling=%s" % first[3])
            check(checks, "重建后首次施放的 AI 是新 Pawn",
                  respawn_agent is not None and first[0] == respawn_agent,
                  "select_ai=%s respawn_agent=%s" % (first[0], respawn_agent))

    result_index = find_index(lines, lambda ln: "[TEST] reuse RESULT" in ln)
    check(checks, "存在 [TEST] reuse RESULT", result_index >= 0, "")
    if result_index >= 0:
        result = payload(lines[result_index])
        for key, expected in (("old_destroyed", 1), ("respawned", 1), ("stale_cooldown", 0),
                              ("tree_restarted", 1)):
            value = parse_kv(result, key, int)
            check(checks, "reuse RESULT %s=%d" % (key, expected), value == expected,
                  "%s=%s" % (key, value))
        fresh_casts = parse_kv(result, "fresh_casts", int)
        fresh_hits = parse_kv(result, "fresh_hits", int)
        check(checks, "reuse RESULT fresh_casts>0（重建后树真的在跑）",
              fresh_casts is not None and fresh_casts > 0, "fresh_casts=%s" % fresh_casts)
        check(checks, "reuse RESULT fresh_hits>0（重建后命中账目重新累计）",
              fresh_hits is not None and fresh_hits > 0, "fresh_hits=%s" % fresh_hits)
    return checks


def main():
    log_path = os.path.abspath(os.path.expanduser(sys.argv[1])) if len(sys.argv) > 1 else DEFAULT_LOG
    out_path = DEFAULT_OUT
    if not os.path.isfile(log_path):
        print("找不到证据日志：%s" % log_path, file=sys.stderr)
        return 2
    with open(log_path, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    sections = split_sections(text)
    report = {"source": os.path.relpath(log_path, ROOT), "modes": {}, "ok": True}
    total = passed = 0
    for mode in MODES:
        lines = sections.get(mode) or []
        if not lines:
            checks = [{"name": "找到 %s 用例日志段" % mode, "ok": False, "detail": "日志里没有该用例"}]
        elif mode == "Die":
            checks = verify_die(lines)
        elif mode == "Stun":
            checks = verify_stun(lines)
        elif mode == "Multi":
            checks = verify_multi(lines)
        else:
            checks = verify_reuse(lines)
        mode_ok = all(item["ok"] for item in checks)
        report["modes"][mode] = {"ok": mode_ok, "checks": checks}
        total += len(checks)
        passed += sum(1 for item in checks if item["ok"])
        report["ok"] = report["ok"] and mode_ok

    report["summary"] = "%d/%d checks passed" % (passed, total)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)

    print("L4 证据校验：%s" % report["summary"])
    for mode in MODES:
        item = report["modes"][mode]
        print("  [%s] %s" % ("PASS" if item["ok"] else "FAIL", mode))
        for check_item in item["checks"]:
            if not check_item["ok"]:
                print("      FAIL: %s | %s" % (check_item["name"], check_item["detail"]))
    print("报告：%s" % os.path.relpath(out_path, ROOT))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
