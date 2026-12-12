#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ue-art-skill 证据断言（机器可判）。

对 evidence/ 下的真实运行产物做断言：
  1. 编译：UETasks（游戏目标）+ UETasksEditor（编辑器目标）0 error；
  2. Socket 挂点跟随：-game 日志 [ARTPROBE] SOCKET RESULT ... PASS=1，
     三次误差（吸附/跟随1/跟随2）均 < 1e-3 cm，位移 > 100 cm；
  3. 可见性时序：visible_before_ready=0、show_applies=1、second_apply_accepted=0、
     hidden_after_show=0、PASS=1；
  4. Data Validation：ue_validate_report.json 的 summary_line 为
     "校验 N 个资产、X 通过/Y 警告"（N>0、X>0），且编辑器官方子系统 checked>=N；
  5. 制作单：check_recipe.log 出现 OK；
  6. 结构审计：fbx_audit.json 有网格/骨架/动作记录；
  7. 五段采样：five_segment JSON 恰好 5 个采样点（起/触达/极值/回收/结束）且帧序单调，
     PNG 存在。

用法：
    python3 scripts/verify_ue_art.py [evidence_dir] [--log evidence/verify_ue_art.log]

退出码：0 = 全 PASS；1 = 有 FAIL；2 = 证据缺失。
只依赖标准库。
"""
import json
import os
import re
import sys

FAILS = []
TOTAL = [0]
LOG_FILE = [None]


def emit(line):
    print(line)
    if LOG_FILE[0] is not None:
        LOG_FILE[0].write(line + "\n")


def check(name, ok, detail=""):
    TOTAL[0] += 1
    status = "PASS" if ok else "FAIL"
    line = "%s %s%s" % (status, name, (" | " + detail) if detail else "")
    emit(line)
    if not ok:
        FAILS.append(name)


def read_text(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def main(argv):
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    evidence = os.path.join(here, "evidence")
    log_path = None
    i = 0
    while i < len(argv):
        if argv[i] == "--log" and i + 1 < len(argv):
            log_path = argv[i + 1]
            i += 2
        else:
            evidence = argv[i]
            i += 1
    os.makedirs(os.path.dirname(os.path.abspath(log_path)) if log_path else evidence, exist_ok=True)
    if log_path:
        LOG_FILE[0] = open(log_path, "w", encoding="utf-8")

    # ---------------------------------------------------------------- 1. 编译
    for label, fn in (("编译 UETasks(游戏目标) 0 error", "compile_game.log"),
                      ("编译 UETasksEditor(编辑器目标) 0 error", "compile_editor.log")):
        p = os.path.join(evidence, fn)
        if not os.path.exists(p):
            check(label, False, "缺证据文件 %s" % fn)
            continue
        text = read_text(p)
        ok = "Result: Succeeded" in text and not re.search(r"\b[Ee]rror\b", text)
        check(label, ok, "日志包含 Result: Succeeded 且无 error 行")

    # ---------------------------------------------------------------- 2. Socket 挂点跟随
    game_log_p = os.path.join(evidence, "artprobe_game.log")
    game_log = read_text(game_log_p) if os.path.exists(game_log_p) else ""
    m = re.search(r"\[ARTPROBE\] SOCKET RESULT snap_error_cm=([-\d.e]+) follow1_error_cm=([-\d.e]+) "
                  r"follow2_error_cm=([-\d.e]+) disp1_cm=([-\d.e]+) disp2_cm=([-\d.e]+) "
                  r"tolerance_cm=([-\d.e]+) PASS=(\d)", game_log)
    if not m:
        check("Socket 挂点跟随（-game 日志 SOCKET RESULT）", False, "找不到 SOCKET RESULT 行")
    else:
        snap, f1, f2, d1, d2, tol, passed = (float(m.group(1)), float(m.group(2)), float(m.group(3)),
                                             float(m.group(4)), float(m.group(5)),
                                             float(m.group(6)), int(m.group(7)))
        errs = (snap, f1, f2)
        detail = ("snap=%.6f follow1=%.6f follow2=%.6f cm（阈值 %.4f cm）"
                  " disp1=%.1f disp2=%.1f cm" % (snap, f1, f2, tol, d1, d2))
        check("Socket 挂点跟随（-game 日志 SOCKET RESULT）",
              passed == 1 and all(0 <= e < 1e-3 for e in errs) and d1 > 100 and d2 > 100,
              detail)

    # ---------------------------------------------------------------- 3. 可见性时序
    m = re.search(r"\[ARTPROBE\] VISIBILITY RESULT frames_total=(\d+) visible_before_ready=(\d+) "
                  r"show_applies=(\d+) second_apply_accepted=(\d+) hidden_after_show=(\d+) PASS=(\d)",
                  game_log)
    if not m:
        check("可见性时序（-game 日志 VISIBILITY RESULT）", False, "找不到 VISIBILITY RESULT 行")
    else:
        total, vbr, shows, second, hidden, passed = map(int, m.groups())
        detail = ("frames_total=%d visible_before_ready=%d show_applies=%d "
                  "second_apply_accepted=%d hidden_after_show=%d"
                  % (total, vbr, shows, second, hidden))
        check("可见性时序（就绪前可见帧数=0、只显现一次、二次 Apply 被拒）",
              passed == 1 and vbr == 0 and shows == 1 and second == 0 and hidden == 0 and total > 0,
              detail)

    # ---------------------------------------------------------------- 4. Data Validation
    report_p = os.path.join(evidence, "ue_validate_report.json")
    if not os.path.exists(report_p):
        check("Data Validation 报告", False, "缺 ue_validate_report.json")
    else:
        rep = read_json(report_p)
        line = str(rep.get("summary_line", ""))
        m = re.match(r"校验 (\d+) 个资产、(\d+) 通过/(\d+) 警告", line)
        if not m:
            check("Data Validation 汇总行格式", False, "summary_line=%r" % line)
        else:
            n, passed, warned = map(int, m.groups())
            dv = rep.get("editor_validator_subsystem", {})
            check("Data Validation：%s" % line,
                  n > 0 and passed > 0 and dv.get("checked", -1) >= n,
                  "官方子系统 checked=%s valid=%s invalid=%s warnings=%s skipped=%s"
                  % (dv.get("checked"), dv.get("valid"), dv.get("invalid"),
                     dv.get("warnings"), dv.get("skipped")))
            sms = rep.get("static_meshes", [])
            if sms:
                sm = sms[0]
                check("结构统计：静态网格 %s tris=%s verts=%s mats=%s lods=%s sockets=%s"
                      % (sm.get("name"), sm.get("triangles"), sm.get("vertices"),
                         sm.get("materials"), sm.get("lods"), sm.get("sockets")),
                      sm.get("triangles") == 12 and sm.get("vertices") == 24
                      and sm.get("sockets") == ["Sock_Prop"], "")

    # ---------------------------------------------------------------- 5. 制作单
    p = os.path.join(evidence, "check_recipe.log")
    if os.path.exists(p) and "OK:" in read_text(p):
        check("制作单校验 check_recipe.py", True, read_text(p).strip().splitlines()[-1])
    else:
        check("制作单校验 check_recipe.py", False, "check_recipe.log 无 OK 行")

    # ---------------------------------------------------------------- 6. 结构审计
    p = os.path.join(evidence, "fbx_audit.json")
    if not os.path.exists(p):
        check("Blender FBX 结构审计", False, "缺 fbx_audit.json")
    else:
        audit = read_json(p)
        n_arms = sum(len(r.get("armatures", [])) for r in audit)
        n_acts = sum(len(r.get("actions", [])) for r in audit)
        n_meshes = sum(len(r.get("meshes", [])) for r in audit)
        bones = [a["bones"] for r in audit for a in r.get("armatures", [])]
        check("Blender FBX 结构审计", n_arms > 0 and n_acts > 0 and n_meshes > 0,
              "网格=%d 骨架=%d（骨骼=%s） 动作=%d" % (n_meshes, n_arms, bones, n_acts))

    # ---------------------------------------------------------------- 7. 五段采样
    p = os.path.join(evidence, "five_segment_Combo_Attack_02_All.json")
    if not os.path.exists(p):
        check("五段动作采样 JSON", False, "缺 five_segment_Combo_Attack_02_All.json")
    else:
        d = read_json(p)
        keys = [s.get("key") for s in d.get("samples", [])]
        frames = [s.get("frame") for s in d.get("samples", [])]
        mono = all(frames[i] <= frames[i + 1] for i in range(len(frames) - 1))
        expected = ["start", "contact", "extreme", "recover", "end"]
        check("五段动作采样（起/触达/极值/回收/结束）",
              keys == expected and mono,
              "keys=%s frames=%s clip=%s fps=%s bones=%s"
              % (keys, frames, d.get("clip"), d.get("fps"), d.get("bone_count")))
        png = os.path.join(evidence, "five_segment_Combo_Attack_02_All.png")
        check("五段动作采样 PNG", os.path.exists(png) and os.path.getsize(png) > 10000,
              "%s（%d 字节）" % (png, os.path.getsize(png) if os.path.exists(png) else 0))

    emit("")
    emit("RESULT: %d PASS / %d FAIL" % (TOTAL[0] - len(FAILS), len(FAILS)))
    if LOG_FILE[0] is not None:
        LOG_FILE[0].close()
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
