#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""五段动作采样：起 / 触达 / 极值 / 回收 / 结束。

对 FBX 动作逐帧烘焙采样（骨骼世界坐标），用**手部骨骼速度曲线 + 位移**切出五段，
输出 JSON（帧号 / 秒 / 归一化进度 / 关键骨骼世界坐标 / 手部速度）与一张轨迹投影 PNG。

两种运行方式（同一文件）：

1) Blender 内采样（只依赖 Blender 自带 Python；只读，不改 FBX）：
       B="$(python3 scripts/blender_env.py --blender)"
       "$B" -b --python scripts/blender_five_segment.py -- \
           --fbx /tmp/archer-work/Combo_Attack_02_All.fbx \
           --out evidence/five_segment_Combo_Attack_02_All.json \
           --png evidence/five_segment_Combo_Attack_02_All.png \
           --hand hand_r
   Blender 自带 Python 没有 Pillow，--png 会自动尝试用 --plot-python 指定的解释器
   二次调用本脚本的 --plot 模式出图（本机：dsh 运行时里的 python3，带 Pillow）。

2) 只出图（需要 Pillow），从已写好的 JSON 重画，可复现：
       python3 scripts/blender_five_segment.py --plot evidence/five_segment_xxx.json \
           --png evidence/five_segment_xxx.png

五段判定（规则写死在代码里，参数见 JSON 的 method 字段；**不精确**的段在 JSON 与 PNG 上都标 heuristic）：

  起   start   触达帧之前，第一个满足「连续 3 帧 5帧平滑手速 <= 峰值 10%」的帧；
              找不到则回退首帧并标注 fallback。
              为什么是启发式：「稳定」没有唯一阈值，换阈值会漂 1-2 帧。
  触达 contact 手部骨骼（默认 hand_r）逐帧速度的**原始 argmax**。规则确定，但峰值可能落
              在单帧跳变上；同时给出 5 帧滑动的平滑峰值帧做对照（method.smoothed_peak）。
  极值 extreme 触达帧之后、到「速度首次回落到全片平均以下」再顺延 0.20s 的窗口内，
              手部相对触达帧位置的**位移最大值帧**。为什么是启发式：「位移」可从起点/从根骨
              量，窗口长度也自定；换成「离 pelvis 最远」会得到不同帧。
  回收 recover 极值帧之后，手速**原始值**首次 < 全片平均速度（不含首帧占位的 0）的帧。
              规则按需求字面实现；由于手在极值处已几乎停住，本段常与极值帧相邻（JSON note 会写明）。
  结束   end     动作最后一帧。确定。

只用 Blender 自带 Python + 标准库 + （画图时的）Pillow，不碰 Unity、不联网。
"""

import argparse
import json
import os
import sys

try:
    import bpy                      # noqa: F401  (Blender 内才存在)
    from mathutils import Vector    # noqa: F401
    HAVE_BPY = True
except Exception:                   # 普通 python 下 import 失败即进入画图模式
    HAVE_BPY = False

SCHEMA = "five_segment/1"
KEY_BONES = ("pelvis", "head", "hand_l", "hand_r")

SEG_META = [
    ("start",   "起",   "动作第一个稳定帧",                     "heuristic"),
    ("contact", "触达", "手部骨骼速度峰值",                     "deterministic"),
    ("extreme", "极值", "速度峰值之后的位移极值帧",             "heuristic"),
    ("recover", "回收", "速度回落到平均以下的第一帧",           "heuristic"),
    ("end",     "结束", "动作最后一帧",                         "deterministic"),
]


# ---------------------------------------------------------------- 采样（Blender）

def _parse_args(argv):
    ap = argparse.ArgumentParser(description="五段动作采样（Blender / Pillow 双模式）")
    ap.add_argument("--fbx", help="FBX 路径（采样模式必填）")
    ap.add_argument("--out", help="JSON 输出路径")
    ap.add_argument("--png", help="PNG 输出路径")
    ap.add_argument("--clip", help="片段名，默认取 FBX 文件名")
    ap.add_argument("--hand", default="hand_r", help="主手骨骼，默认 hand_r")
    ap.add_argument("--fps", type=float, default=None, help="覆盖场景 fps")
    ap.add_argument("--plot", metavar="JSON", help="画图模式：从 JSON 重画 PNG")
    ap.add_argument("--plot-python", default=os.environ.get("DSH_PYTHON"),
                    help="带 Pillow 的 python3，用于 Blender 内二次调用出图")
    return ap.parse_args(argv)


def _sample(fbx, clip, hand, fps_override):
    scene = bpy.context.scene
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=fbx)
    scene = bpy.context.scene

    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if not arms:
        raise RuntimeError("FBX 里没有骨架：%s" % fbx)
    # 选「有动作 + 骨骼最多」的骨架（防止 FBX 内混入空 armature）
    arms.sort(key=lambda o: (bool(o.animation_data and o.animation_data.action),
                             len(o.data.bones)), reverse=True)
    arm = arms[0]
    act = arm.animation_data.action if arm.animation_data else None
    if act is None:
        raise RuntimeError("骨架 %s 上没有动作（FBX 可能只有模型/绑定）" % arm.name)

    fps = float(fps_override or (scene.render.fps / max(scene.render.fps_base, 1e-9)))
    f0, f1 = int(round(act.frame_range[0])), int(round(act.frame_range[1]))
    if f1 <= f0:
        raise RuntimeError("动作帧范围异常：%s" % (act.frame_range,))

    missing = [b for b in KEY_BONES if b not in arm.data.bones]
    if hand not in arm.data.bones:
        raise RuntimeError("骨架里没有骨骼 %r；可用骨骼示例：%s"
                           % (hand, [b.name for b in arm.data.bones][:12]))
    names = [b for b in KEY_BONES if b in arm.data.bones]
    if hand not in names:
        names.append(hand)

    pos = {n: [] for n in names}
    for f in range(f0, f1 + 1):
        scene.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        ae = arm.evaluated_get(dg)
        mw = ae.matrix_world
        pose = ae.pose.bones
        for n in names:
            pos[n].append((mw @ pose[n].head).copy())

    # 逐帧速度：v[i] = |p[i]-p[i-1]| * fps；首帧无前帧，置 0（不参与均值）
    def speeds(points):
        out = [0.0]
        for i in range(1, len(points)):
            out.append((points[i] - points[i - 1]).length * fps)
        return out

    hand_spd = speeds(pos[hand])
    hand_pts = pos[hand]

    # 5 帧中心平滑（画图与「起」判定用；触达仍取原始 argmax）
    def smooth(seq, half=2):
        out = []
        for i in range(len(seq)):
            a, b = max(0, i - half), min(len(seq), i + half + 1)
            out.append(sum(seq[a:b]) / (b - a))
        return out

    hand_sm = smooth(hand_spd)

    seg = _segment(hand_spd, hand_sm, hand_pts, fps, f0)

    both = {}
    for h in ("hand_l", "hand_r"):
        if h in names:
            s = hand_spd if h == hand else speeds(pos[h])
            peak = max(range(len(s)), key=lambda i: s[i])
            both[h] = {
                "peak_frame": peak + f0,
                "peak_speed_mps": round(s[peak], 3),
                "mean_speed_mps": round(sum(s[1:]) / max(len(s) - 1, 1), 3),
                "peak_offset_m": round((pos[h][peak] - pos[h][max(peak - 1, 0)]).length, 4),
            }

    # 连击片段里会有多次出手：把明显的手速爆发列出来，避免把「全片最快一击」当成整段动作
    strikes = []
    thr = 0.5 * max(hand_spd)
    last = -10 ** 9
    for i in range(1, len(hand_spd) - 1):
        if hand_spd[i] >= thr and hand_spd[i] >= hand_spd[i - 1] and hand_spd[i] >= hand_spd[i + 1]:
            if i - last >= int(0.2 * fps):
                strikes.append({"frame": i + f0, "speed_mps": round(hand_spd[i], 3)})
                last = i

    sm_peak_i = max(range(len(hand_sm)), key=lambda i: hand_sm[i])
    seg_picks = seg["picks"]
    disp_series = seg["disp_from_contact"]
    rest = seg["rest"]
    notes = {
        "start": ("未找到连续 3 帧稳定 → 回退首帧（如实标注 fallback）"
                  if seg["start_fallback"] else
                  "触达前首个连续 3 帧 5帧平滑速度 ≤ 0.10×峰值(%.2f m/s)" % (0.10 * max(hand_spd))),
        "contact": "原始 argmax（%.2f m/s，单帧位移 %.2f m）；5帧平滑峰值在 f%d，本 clip 检出 %d 次手速爆发"
                   % (hand_spd[seg_picks["contact"]],
                      (hand_pts[seg_picks["contact"]] - hand_pts[max(seg_picks["contact"] - 1, 0)]).length,
                      sm_peak_i + f0, len(strikes)),
        "extreme": "相对触达帧位移 %.2f m；窗口=触达..(手速首次低于全片均值 f%d)+0.20s"
                   % (disp_series[seg_picks["extreme"]], rest + f0),
        "recover": "极值后 %d 帧手速 %.2f < 全片均速 %.2f m/s%s"
                   % (seg_picks["recover"] - seg_picks["extreme"],
                      hand_spd[seg_picks["recover"]], seg["mean_speed_mps"],
                      "（极值处手已近停，故与极值相邻）"
                      if seg_picks["recover"] - seg_picks["extreme"] <= 1 else ""),
        "end": "动作末帧",
    }
    for smp in seg["samples"]:
        smp["note"] = notes[smp["key"]]
        smp["hand_disp_from_contact_m"] = disp_series[smp["frame"] - f0]

    data = {
        "schema": SCHEMA,
        "clip": clip,
        "source": fbx,
        "fps": round(fps, 4),
        "frame_range": [f0, f1],
        "frame_count": f1 - f0 + 1,
        "duration_s": round((f1 - f0) / fps, 4),
        "armature": arm.name,
        "bone_count": len(arm.data.bones),
        "action": act.name,
        "primary_hand": hand,
        "method": {
            "sampling": "Blender 逐帧 frame_set + evaluated depsgraph，取 pose bone head 的 matrix_world 坐标",
            "speed": "v[i] = |p[i]-p[i-1]| * fps (m/s)，首帧置 0",
            "smoothing": "5 帧中心滑动均值（仅用于『起』判定与画图，触达用原始值）",
            "start": "起：触达帧之前，首个连续 3 帧平滑手速 <= 0.10*峰值 的帧；找不到则回退首帧并标记",
            "contact": "触达：手部速度原始 argmax",
            "extreme": "极值：触达帧..(速度首次低于全片均值 + 0.20s) 窗口内，相对触达帧位置位移最大的帧",
            "recover": "回收：极值帧之后，原始手速首次 < 全片均速（不含首帧 0）的帧",
            "end": "结束：动作最后一帧",
            "thresholds": {
                "stable_ratio_of_peak": 0.10,
                "start_confirm_frames": 3,
                "extreme_window_grace_s": 0.20,
                "smooth_half_window": 2,
            },
            "heuristic_segments": [k for k, _, _, kind in SEG_META if kind == "heuristic"],
            "peak_is_smoothed": False,
            "mean_speed_mps": seg["mean_speed_mps"],
            "start_fallback": seg["start_fallback"],
            "start_note": ("未找到稳定帧，回退到首帧" if seg["start_fallback"]
                           else "命中 3 帧连续稳定判据"),
            "smoothed_peak": {
                "frame": sm_peak_i + f0,
                "speed_mps": round(hand_sm[sm_peak_i], 3),
                "note": "5 帧平滑后的峰值帧，仅作触达帧稳健性对照；本采样点的触达取原始 argmax",
            },
        },
        "per_hand": both,
        "strike_candidates": strikes,
        "samples": seg["samples"],
        "series": {
            "frame": list(range(f0, f1 + 1)),
            "hand_speed": [round(v, 4) for v in hand_spd],
            "hand_speed_smoothed": [round(v, 4) for v in hand_sm],
            "hand_disp_from_contact": seg["disp_from_contact"],
        },
        "trajectory": {n: [[round(c, 4) for c in p] for p in pos[n]] for n in names},
    }
    return data


def _segment(spd, sm, pts, fps, f0):
    n = len(spd)                      # n = 帧数
    mean_s = sum(spd[1:]) / max(n - 1, 1)

    # --- 触达：原始 argmax
    touch = max(range(n), key=lambda i: spd[i])

    # --- 起：触达前首个「连续 3 帧平滑速度 <= 10% 峰值」
    peak = spd[touch]
    thr = 0.10 * peak
    start_i, start_fallback = 0, True
    for i in range(0, max(touch - 2, 1)):
        if i + 2 < n and all(sm[j] <= thr for j in range(i, i + 3)):
            start_i, start_fallback = i, False
            break

    # --- 极值：触达后到「速度回落到均值 + 0.20s」窗口内的最大位移帧
    rest = next((i for i in range(touch + 1, n) if spd[i] < mean_s), n - 1)
    win_end = min(n - 1, rest + int(round(0.20 * fps)))
    disp = [(pts[i] - pts[touch]).length for i in range(n)]
    extreme = max(range(touch, win_end + 1), key=lambda i: disp[i])

    # --- 回收：极值后首个原始速度 < 均值
    recover = next((i for i in range(extreme + 1, n) if spd[i] < mean_s), n - 1)

    end_i = n - 1
    picks = {"start": start_i, "contact": touch, "extreme": extreme,
             "recover": recover, "end": end_i}

    samples = []
    for i, (key, label, desc, kind) in enumerate(SEG_META):
        f = picks[key]
        s = {
            "i": i,
            "key": key,
            "label": label,
            "rule": desc,
            "frame": f + f0,
            "time_s": round(f / fps, 4),
            "progress": round(f / max(n - 1, 1), 4),
            "hand_speed_mps": round(spd[f], 3),
            "hand_speed_smoothed_mps": round(sm[f], 3),
            "judgement": "heuristic" if kind == "heuristic" else "deterministic",
        }
        samples.append(s)

    # 关键骨骼世界坐标在 _attach_bones() 里按同样帧号从整段轨迹补齐
    disp_r = [round(d, 4) for d in disp]
    return {"samples": samples, "disp_from_contact": disp_r, "mean_speed_mps": round(mean_s, 3),
            "picks": picks, "rest": rest, "start_fallback": start_fallback}


# ---------------------------------------------------------------- 画图（Pillow）

def _font(size):
    from PIL import ImageFont
    cands = [
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
        "/Library/Fonts/Arial Unicode.ttf",
    ]
    for p in cands:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    try:
        return ImageFont.load_default(size)
    except Exception:
        return ImageFont.load_default()


COLORS = {
    "start":   (0.22, 0.60, 0.24),
    "contact": (0.85, 0.10, 0.10),
    "extreme": (0.85, 0.45, 0.05),
    "recover": (0.10, 0.40, 0.85),
    "end":     (0.35, 0.35, 0.35),
}


def _rgb(c):
    return (int(c[0] * 255), int(c[1] * 255), int(c[2] * 255))


def _speed_color(t):
    """蓝 -> 青 -> 黄 -> 红 的速度色标（t in 0..1）"""
    t = max(0.0, min(1.0, t))
    if t < 0.33:
        u = t / 0.33
        return (int(30 + 20 * u), int(90 + 150 * u), int(200 - 60 * u))
    if t < 0.66:
        u = (t - 0.33) / 0.33
        return (int(50 + 190 * u), int(240 - 60 * u), int(140 - 110 * u))
    u = (t - 0.66) / 0.34
    return (int(240 - 40 * u), int(180 - 150 * u), int(30 - 20 * u))


def _vtext(img, xy, text, font, fill):
    """竖排文字（旋转 90°），用于 Y 轴标题。"""
    from PIL import Image, ImageDraw
    bbox = font.getbbox(text)
    w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    tmp = Image.new("RGBA", (w + 6, h + 8), (255, 255, 255, 0))
    ImageDraw.Draw(tmp).text((3 - bbox[0], 4 - bbox[1]), text, font=font, fill=fill)
    tmp = tmp.rotate(90, expand=True)
    img.paste(tmp, xy, tmp)


def _wrap(draw, text, font, maxw):
    lines, cur = [], ""
    for ch in text:
        if draw.textlength(cur + ch, font=font) > maxw and cur:
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines


def _axes(d, img, box, xr, yr, font, xticks=5, yticks=5,
          xlabel="", ylabel="", xfmt="%.2f", yfmt="%.2f"):
    """在 box 内画坐标区，返回 (tx, ty) 两个映射函数。"""
    x0, y0, x1, y1 = box
    padl, padr, padt, padb = 74, 26, 44, 52
    px0, py0, px1, py1 = x0 + padl, y0 + padt, x1 - padr, y1 - padb
    xmin, xmax = xr
    ymin, ymax = yr

    def tx(x):
        return px0 + (x - xmin) / (xmax - xmin) * (px1 - px0)

    def ty(y):
        return py1 - (y - ymin) / (ymax - ymin) * (py1 - py0)

    for k in range(xticks + 1):
        gx = xmin + (xmax - xmin) * k / xticks
        d.line([(tx(gx), py0), (tx(gx), py1)], fill=(236, 236, 236))
        d.text((tx(gx) - 14, py1 + 9), xfmt % gx, font=font, fill=(115, 115, 115))
    for k in range(yticks + 1):
        gy = ymin + (ymax - ymin) * k / yticks
        d.line([(px0, ty(gy)), (px1, ty(gy))], fill=(236, 236, 236))
        d.text((x0 + 14, ty(gy) - 8), yfmt % gy, font=font, fill=(115, 115, 115))
    d.rectangle([px0, py0, px1, py1], outline=(130, 130, 130))
    d.text(((px0 + px1) / 2 - len(xlabel) * 8, y1 - 30), xlabel, font=font, fill=(70, 70, 70))
    _vtext(img, (x0 + 32, (py0 + py1) // 2 - 42), ylabel, font, (70, 70, 70))
    return tx, ty


def render_png(data, png_path):
    from PIL import Image, ImageDraw

    W, H = 1600, 1264
    img = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(img)
    f_title, f_sub, f_panel = _font(27), _font(15), _font(20)
    f_tick, f_cell, f_note, f_seg = _font(14), _font(17), _font(14), _font(21)

    clip, fps, hand = data["clip"], data["fps"], data["primary_hand"]
    f0, f1 = data["frame_range"]
    samples, series, traj = data["samples"], data["series"], data["trajectory"]
    frames, spd, sm = series["frame"], series["hand_speed"], series["hand_speed_smoothed"]
    vmax = max(spd) or 1.0

    # 去根：每帧减去 pelvis 世界坐标，让「手相对身体」的轨迹可读（根位移不重复画一遍）
    origin = traj["pelvis"]
    rel = {b: [[p[k] - origin[i][k] for k in range(3)] for i, p in enumerate(pts)]
           for b, pts in traj.items()}
    hp = rel[hand]

    d.text((40, 22), "五段动作采样 · %s · %g fps · f%d-%d · %.2fs · %s"
           % (clip, fps, f0, f1, data["duration_s"], hand), font=f_title, fill=(25, 25, 25))
    d.text((40, 60), "轨迹=关键骨骼世界坐标每帧减去骨盆位置（去根）后的投影；颜色=手部速度（蓝慢→红快）；"
                     "圈号=五段采样点；起/极值/回收为启发式判定，详见下表",
           font=f_sub, fill=(95, 95, 95))

    # ---------------- 侧视 Y-Z
    box_a = (40, 92, 800, 930)
    d.rectangle(box_a, outline=(205, 205, 205))
    d.text((box_a[0] + 14, box_a[1] + 10), "侧视  ΔY(前后) - ΔZ(高度)   [m, 相对骨盆]", font=f_panel, fill=(35, 35, 35))
    allp = rel["head"] + rel["hand_l"] + hp
    xr = (min(p[1] for p in allp) - 0.05, max(p[1] for p in allp) + 0.05)
    yr = (min(p[2] for p in allp) - 0.05, max(p[2] for p in allp) + 0.05)
    tx, ty = _axes(d, img, box_a, xr, yr, f_tick, xlabel="ΔY (m)", ylabel="ΔZ (m)")
    for b, col in (("head", (215, 215, 215)), ("hand_l", (205, 205, 215))):
        d.line([(tx(p[1]), ty(p[2])) for p in rel[b]], fill=col, width=2)
    for i in range(1, len(hp)):
        d.line([(tx(hp[i - 1][1]), ty(hp[i - 1][2])), (tx(hp[i][1]), ty(hp[i][2]))],
               fill=_speed_color(spd[i] / vmax), width=3)
    d.ellipse([tx(0) - 4, ty(0) - 4, tx(0) + 4, ty(0) + 4], fill=(120, 120, 120))
    d.text((tx(0) + 7, ty(0) + 4), "骨盆", font=f_tick, fill=(130, 130, 130))

    # ---------------- 俯视 X-Y
    box_b = (830, 92, 1560, 500)
    d.rectangle(box_b, outline=(205, 205, 205))
    d.text((box_b[0] + 14, box_b[1] + 10), "俯视  ΔX(左右) - ΔY(前后)   [m, 相对骨盆]", font=f_panel, fill=(35, 35, 35))
    xr2 = (min(p[0] for p in allp) - 0.05, max(p[0] for p in allp) + 0.05)
    yr2 = (min(p[1] for p in allp) - 0.05, max(p[1] for p in allp) + 0.05)
    tx2, ty2 = _axes(d, img, box_b, xr2, yr2, f_tick, xlabel="ΔX (m)", ylabel="ΔY (m)")
    for b, col in (("head", (215, 215, 215)), ("hand_l", (205, 205, 215))):
        d.line([(tx2(p[0]), ty2(p[1])) for p in rel[b]], fill=col, width=2)
    for i in range(1, len(hp)):
        d.line([(tx2(hp[i - 1][0]), ty2(hp[i - 1][1])), (tx2(hp[i][0]), ty2(hp[i][1]))],
               fill=_speed_color(spd[i] / vmax), width=3)
    d.ellipse([tx2(0) - 4, ty2(0) - 4, tx2(0) + 4, ty2(0) + 4], fill=(120, 120, 120))

    # ---------------- 速度曲线
    box_c = (830, 530, 1560, 930)
    d.rectangle(box_c, outline=(205, 205, 205))
    d.text((box_c[0] + 14, box_c[1] + 10), "手部速度 %s (m/s) - 帧     灰=原始  蓝=5帧平滑" % hand,
           font=f_panel, fill=(35, 35, 35))
    txs, tys = _axes(d, img, box_c, (f0, f1), (0.0, vmax * 1.12), f_tick,
                     xticks=5, yticks=5, xlabel="frame", ylabel="m/s",
                     xfmt="%d", yfmt="%.1f")
    d.line([(txs(f), tys(spd[i])) for i, f in enumerate(frames)], fill=(178, 178, 178))
    d.line([(txs(f), tys(sm[i])) for i, f in enumerate(frames)], fill=(40, 100, 205), width=2)

    # ---------------- 五个采样点
    for s in samples:
        i = s["frame"] - f0
        color = _rgb(COLORS.get(s["key"], (0, 0, 0)))
        dy = -26 if s["i"] % 2 == 0 else 8
        for (px, py) in ((tx(hp[i][1]), ty(hp[i][2])), (tx2(hp[i][0]), ty2(hp[i][1]))):
            d.ellipse([px - 9, py - 9, px + 9, py + 9], fill=color, outline=(255, 255, 255), width=2)
            d.text((px + 11, py + dy), "%d" % (s["i"] + 1), font=f_seg, fill=color)
        cx, cy = txs(frames[i]), tys(spd[i])
        d.line([(cx, box_c[1] + 44), (cx, box_c[3] - 52)], fill=color, width=1)
        d.ellipse([cx - 7, cy - 7, cx + 7, cy + 7], fill=color, outline=(255, 255, 255), width=2)
        lx = cx + 8 if s["i"] % 2 == 0 else cx - 62
        lx = min(max(lx, box_c[0] + 40), box_c[2] - 76)
        ly = min(max(cy - 30, box_c[1] + 50), box_c[3] - 64)
        d.text((lx, ly), "%d %s" % (s["i"] + 1, s["label"]), font=f_tick, fill=color)

    # ---------------- 数值表
    top = 948
    d.rectangle([40, top, 1560, H - 16], outline=(205, 205, 205))
    d.text((56, top + 10), "五段采样点（手速=原始逐帧速度；进度=(帧-首帧)/(末帧-首帧)）", font=f_panel, fill=(35, 35, 35))
    cols = [60, 105, 185, 265, 360, 480, 610, 745, 900]
    heads = ["#", "段", "帧", "秒", "归一化", "手速 m/s", "平滑 m/s", "判定", "说明"]
    for cx, h in zip(cols, heads):
        d.text((cx, top + 46), h, font=f_note, fill=(125, 125, 125))
    for k, s in enumerate(samples):
        ry = top + 72 + 44 * k
        color = _rgb(COLORS.get(s["key"], (0, 0, 0)))
        d.rectangle([cols[0], ry + 4, cols[0] + 12, ry + 16], fill=color)
        d.text((cols[0] + 18, ry), str(s["i"] + 1), font=f_cell, fill=(45, 45, 45))
        d.text((cols[1], ry), s["label"], font=f_seg, fill=color)
        d.text((cols[2], ry), str(s["frame"]), font=f_cell, fill=(45, 45, 45))
        d.text((cols[3], ry), "%.3f" % s["time_s"], font=f_cell, fill=(45, 45, 45))
        d.text((cols[4], ry), "%.3f" % s["progress"], font=f_cell, fill=(45, 45, 45))
        d.text((cols[5], ry), "%.2f" % s["hand_speed_mps"], font=f_cell, fill=(45, 45, 45))
        d.text((cols[6], ry), "%.2f" % s["hand_speed_smoothed_mps"], font=f_cell, fill=(45, 45, 45))
        d.text((cols[7], ry), s["judgement"], font=f_note, fill=(150, 90, 20) if s["judgement"] == "heuristic" else (40, 110, 70))
        for li, line in enumerate(_wrap(d, s.get("note", ""), f_note, 620)[:2]):
            d.text((cols[8], ry + li * 18), line, font=f_note, fill=(95, 95, 95))

    img.save(png_path)
    return png_path


# ---------------------------------------------------------------- 组装 / 入口

def _attach_bones(data):
    """把关键骨骼世界坐标补进每个采样点。"""
    f0 = data["frame_range"][0]
    traj = data["trajectory"]
    for s in data["samples"]:
        i = s["frame"] - f0
        s["bones"] = {b: traj[b][i] for b in traj}
    return data


def main():
    args = _parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])

    if args.plot:
        with open(args.plot, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        png = args.png or (os.path.splitext(args.plot)[0] + ".png")
        render_png(data, png)
        print("PNG_WRITTEN %s" % png)
        return 0

    if not HAVE_BPY:
        print("不在 Blender 里运行：只支持 --plot JSON --png OUT", file=sys.stderr)
        return 2
    if not args.fbx:
        print("缺少 --fbx", file=sys.stderr)
        return 2

    clip = args.clip or os.path.splitext(os.path.basename(args.fbx))[0]
    data = _sample(args.fbx, clip, args.hand, args.fps)
    data = _attach_bones(data)

    samples_out = data["samples"]
    out_path = args.out or ("five_segment_%s.json" % clip)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)

    # 采样的确定性自查：五段必须单调不减
    fr = [s["frame"] for s in samples_out]
    if any(fr[i] > fr[i + 1] for i in range(len(fr) - 1)):
        raise RuntimeError("五段帧序非单调：%s" % fr)

    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    print("JSON_WRITTEN %s" % out_path)

    if args.png:
        try:
            render_png(data, args.png)
            print("PNG_WRITTEN %s" % args.png)
        except Exception as exc:
            if args.plot_python and os.path.exists(args.plot_python):
                import subprocess
                cmd = [args.plot_python, os.path.abspath(__file__),
                       "--plot", os.path.abspath(out_path), "--png", os.path.abspath(args.png)]
                r = subprocess.run(cmd, capture_output=True, text=True)
                if r.returncode == 0:
                    print("PNG_WRITTEN %s (via %s)" % (args.png, args.plot_python))
                else:
                    print("PNG_FAILED %s | %s" % (r.stderr.strip()[-400:], r.stdout.strip()[-200:]),
                          file=sys.stderr)
                    return 1
            else:
                print("PNG_SKIPPED 没有 Pillow（%s）；用 --plot-python 指定带 Pillow 的 python3"
                      % exc, file=sys.stderr)
                return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
