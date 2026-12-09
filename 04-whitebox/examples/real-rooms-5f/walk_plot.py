#!/usr/bin/env python3
"""5F 连续走访轨迹 2D 俯视图。

输入：evidence/walkthrough.json（Unity CharacterController 实走后写出的轨迹点）
      WbRoomsData.cs（墙块 / 房间中心，单一数据源 spec.py 生成）
      plan.json（22 条接口的门洞位置）
输出：evidence/walkthrough_path.png

用法：python3 walk_plot.py [evidence/walkthrough.json] [evidence/walkthrough_path.png]
"""
import json
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

BASE = Path(__file__).resolve().parent
SRC = BASE / "WbRoomsData.cs"
PLAN = BASE / "plan.json"
JSON = Path(sys.argv[1]) if len(sys.argv) > 1 else BASE / "evidence" / "walkthrough.json"
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else BASE / "evidence" / "walkthrough_path.png"

FONT = "/System/Library/Fonts/Hiragino Sans GB.ttc"


def font(size):
    try:
        return ImageFont.truetype(FONT, size)
    except Exception:
        return ImageFont.load_default()


def arr(name):
    m = re.search(r"public static readonly float\[\] " + name + r" = new float\[\] \{(.*?)\};", SRC.read_text(), re.S)
    return [float(x) for x in re.findall(r"-?\d+\.?\d*", m.group(1))]


def names(name):
    m = re.search(r"public static readonly string\[\] " + name + r" = new string\[\] \{(.*?)\};", SRC.read_text(), re.S)
    return re.findall(r'"([^"]*)"', m.group(1))


B = arr("Boxes")
BN = names("BoxNames")
R4 = arr("Rooms")
RN = names("RoomNames")

walls = []
for i, n in enumerate(BN):
    x0, x1, z0, z1, y0, y1 = B[i * 6:i * 6 + 6]
    walls.append(dict(n=n, x0=x0, x1=x1, z0=z0, z1=z1, y0=y0, y1=y1))
rooms = []
for i, n in enumerate(RN):
    x0, x1, z0, z1 = R4[i * 4:i * 4 + 4]
    rooms.append(dict(n=n, x0=x0, x1=x1, z0=z0, z1=z1, cx=(x0 + x1) / 2, cz=(z0 + z1) / 2))
gates = []
for e in json.loads(PLAN.read_text()):
    p = e["probe"]
    gates.append(dict(id=e["id"], kind=e["kind"], axis=p["axis"], line=p["line"], at=p["at"], w=p["width"]))

data = json.loads(JSON.read_text())
path = data["path"]
reached = {r["name"]: r for r in data["rooms"]}

# ---- 画布 ----
S = 0.056
M = 46
HEAD = 96
FOOT = 150
W = int(14860 * S) + 2 * M + 150
H = int(23287 * S) + HEAD + FOOT + 40
img = Image.new("RGB", (W, H), "#ffffff")
d = ImageDraw.Draw(img)

xmin, xmax, zmin, zmax = -700, 15600, -1600, 23500


def px(x, z):
    return M + (x - xmin) * S, HEAD + (zmax - z) * S


# 房间底色（按到达情况）
for r in rooms:
    rec = reached.get(r["n"])
    fill = "#eef7ee" if rec and rec["reached"] else ("#fdeeee" if rec else "#f7f7f7")
    a = px(r["x0"], r["z0"])
    b = px(r["x1"], r["z1"])
    d.rectangle([a[0], b[1], b[0], a[1]], fill=fill, outline="#c8c8c8", width=1)

# 墙块：y0<1900 为可挡人的墙，浅色是过梁/窗上墙
for w in walls:
    a = px(w["x0"], w["z0"])
    b = px(w["x1"], w["z1"])
    if w["y0"] < 1900 and w["y1"] > 100:
        d.rectangle([a[0], b[1], b[0], a[1]], fill="#c9ccd1", outline="#8b9098")
    else:
        d.rectangle([a[0], b[1], b[0], a[1]], fill="#eceef1", outline="#d0d3d8")

# 门洞 / 开放边
for g in gates:
    if g["kind"] == "win":
        continue
    if g["axis"] == "x":  # 墙沿 X，洞口沿 X
        x0, x1 = g["at"] - g["w"] / 2, g["at"] + g["w"] / 2
        a = px(x0, g["line"])
        b = px(x1, g["line"])
    else:  # 墙沿 Z，洞口沿 Z
        z0, z1 = g["at"] - g["w"] / 2, g["at"] + g["w"] / 2
        a = px(g["line"], z0)
        b = px(g["line"], z1)
    color = "#2ca02c" if g["id"].startswith("5F-D") else "#17becf"
    d.line([a, b], fill=color, width=3)
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    d.text((mx + 3, my - 12), g["id"].replace("5F-", ""), font=font(11), fill=color)

# 轨迹
def draw_path(phase, color, width):
    seg = [p for p in path if p[2] == phase]
    if not seg:
        return
    pts = [px(p[0], p[1]) for p in seg]
    d.line(pts, fill=color, width=width, joint="curve")


draw_path(0, "#1f77b4", 4)
draw_path(1, "#e377c2", 3)

# 房间代表点
for r in rooms:
    rec = reached.get(r["n"])
    x, y = px(r["cx"], r["cz"])
    ok = bool(rec and rec["reached"])
    col = "#0a7a2f" if ok else "#b00020"
    d.ellipse([x - 5, y - 5, x + 5, y + 5], fill=col, outline="white")
    label = r["n"]
    if rec:
        label += f" {rec['err']:.2f}m"
    tw = d.textlength(label, font=font(15))
    if x + 11 + tw > W - 12:   # 靠右墙的房间把标签放左边
        tx = x - 11 - tw
        d.rectangle([tx - 2, y - 10, x - 7, y + 9], fill="white")
        d.text((tx, y - 10), label, font=font(15), fill=col)
    else:
        d.rectangle([x + 7, y - 10, x + 11 + tw, y + 9], fill="white")
        d.text((x + 9, y - 10), label, font=font(15), fill=col)

# 起点 / 终点
if path:
    sx, sy = px(path[0][0], path[0][1])
    d.polygon([(sx, sy - 10), (sx - 9, sy + 7), (sx + 9, sy + 7)], fill="#111111")
    d.text((sx + 12, sy - 6), "起点(入户门外)", font=font(13), fill="#111111")
    ex, ey = px(path[-1][0], path[-1][1])
    d.rectangle([ex - 7, ey - 7, ex + 7, ey + 7], fill="#111111")
    d.text((ex + 12, ey - 6), "终点(回入户)", font=font(13), fill="#111111")

# 卡住点
for e in data["events"]:
    x, y = px(e["x"], e["z"])
    d.line([x - 10, y - 10, x + 10, y + 10], fill="#d62728", width=4)
    d.line([x - 10, y + 10, x + 10, y - 10], fill="#d62728", width=4)
    d.text((x + 12, y - 8), f"STUCK {e['no']} {e['verdict']}", font=font(12), fill="#d62728")

# 标题与图例
d.text((M, 18), "幸福里 5-2002（五层）· Play 连续走访实测轨迹", font=font(26), fill="#111111")
d.text((M, 54), "CharacterController  r=0.30m  h=1.80m  起点脚底 y=0.10m  —  房间中心逐间抵达，全程无传送",
       font=font(15), fill="#444444")

ok = data["rooms_reached"]
total = data["rooms_total"]
legend = [
    ("#1f77b4", f"RUN A 逐房间走访（{total} 间，到达 {ok}/{total}）"),
    ("#e377c2", "RUN B 入户 → 主卧 → 入户 往返"),
    ("#2ca02c", "门洞（10 门 + 6 开放边）"),
    ("#c9ccd1", "墙块（挡人）   #eceef1 过梁/窗上墙"),
]
ly = H - FOOT + 8
for i, (c, t) in enumerate(legend):
    yy = ly + i * 21
    d.rectangle([M, yy + 4, M + 22, yy + 14], fill=c)
    d.text((M + 30, yy), t, font=font(14), fill="#222222")
log_path = JSON.parent / "walkthrough.log"
tight = None
if log_path.exists():
    for line in log_path.read_text(errors="ignore").splitlines():
        m = re.search(r"\[GATE\] (\S+) 洞口净宽=(\d+)mm 到门洞中心侧偏=(\d+)mm 体表到门框净距=(-?\d+)mm", line)
        if m:
            g = dict(id=m.group(1), w=int(m.group(2)), off=int(m.group(3)), clear=int(m.group(4)))
            if tight is None or g["clear"] < tight["clear"]:
                tight = g

d.text((M + 560, ly), f"卡住事件 {data['stuck']} 次 · 微调 {data['nudges']} 次", font=font(14), fill="#222222")
d.text((M + 560, ly + 21), f"模拟行走 {data['sim_time']:.1f}s · 轨迹点 {len(path)}", font=font(14), fill="#222222")
d.text((M + 560, ly + 42), "数据：evidence/walkthrough.json（Unity 播放器实测）", font=font(13), fill="#666666")
if tight:
    d.text((M + 560, ly + 66), f"最紧门洞 {tight['id']}：净宽 {tight['w']}mm，体表净距 {tight['clear']}mm", font=font(13), fill="#b00020")
    for g in gates:
        if g["id"] == tight["id"]:
            gx, gy = px(g["at"], g["line"])
            d.ellipse([gx - 16, gy - 16, gx + 16, gy + 16], outline="#d62728", width=3)
            d.text((gx + 18, gy + 8), f"最紧 {tight['w']}mm", font=font(12), fill="#d62728")

img.save(OUT)
print(f"wrote {OUT} ({W}x{H})")
