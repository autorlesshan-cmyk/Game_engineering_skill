# -*- coding: utf-8 -*-
import json, math, sys, os
sys.path.insert(0, '/tmp/wb/spec')
from spec import *

CLEAR = 650.0   # 探测点离墙中心线
DOOR_TOP = 2100.0
SILL = 900.0

def expand(w):
    wid, x0, x1, z0, z1, ops = w
    horiz = (x1-x0) >= (z1-z0)
    a0, a1 = (x0, x1) if horiz else (z0, z1)
    out = []   # (x0,x1,z0,z1,y0,y1,part)
    ops = sorted(ops)
    cur = a0
    def box(s0, s1, y0, y1, part, thin=None):
        if s1 - s0 < 1 or y1 - y0 < 1: return
        if horiz:
            zz0, zz1 = z0, z1
            if thin:
                zc = (z0+z1)/2.0; zz0, zz1 = zc-thin/2, zc+thin/2
            out.append((s0, s1, zz0, zz1, y0, y1, wid+"_"+part))
        else:
            xx0, xx1 = x0, x1
            if thin:
                xc = (x0+x1)/2.0; xx0, xx1 = xc-thin/2, xc+thin/2
            out.append((xx0, xx1, s0, s1, y0, y1, wid+"_"+part))
    for (o0, o1, kind) in ops:
        box(cur, o0, 0, H, "A")
        if kind == 'door':
            box(o0, o1, DOOR_TOP, H, "L")
        else:
            box(o0, o1, 0, SILL, "S")
            box(o0, o1, SILL, DOOR_TOP, "G", thin=60)
            box(o0, o1, DOOR_TOP, H, "L")
        cur = o1
    box(cur, a1, 0, H, "B")
    return out

BOXES = []
for w in WALLS:
    BOXES += expand(w)

# ---------------- 2D 校核 ----------------
def blocks_at(x, z, y=900):
    for (bx0,bx1,bz0,bz1,by0,by1,nm) in BOXES:
        if by0 - 1 <= y <= by1 + 1 and bx0-1 <= x <= bx1+1 and bz0-1 <= z <= bz1+1:
            return nm
    return None

def probe2d(it):
    ax = it['axis']; line = it['line']; at = it['at']
    res = {}
    for d in (+1, -1):
        hits = []
        for s in range(-int(CLEAR), int(CLEAR)+1, 10):
            if ax == 'x':  x, z = at + 0.0, line + d*s
            else:          x, z = line + d*s, at + 0.0
            h = blocks_at(x, z)
            if h: hits.append((s, h))
        res['forward' if d > 0 else 'reverse'] = 'block' if hits else 'pass'
    return res

bad = []
for it in INTERFACES:
    r = probe2d(it)
    ok = (r['forward'] == it['expect'] == r['reverse'])
    if not ok:
        bad.append((it['id'], it['expect'], r))
print("2D 校核不通过：", len(bad))
for b in bad: print("   ", b)

# 反向自检 2D
solid_bad = []
for (nm, ax, line, at, note) in SOLID:
    it = dict(axis=ax, line=line, at=at)
    r = probe2d(it)
    if r['forward'] != 'block': solid_bad.append((nm, r))
print("实墙自检 2D 不通过：", len(solid_bad), solid_bad)

json.dump(BOXES, open('/tmp/wb/spec/boxes.json','w'))
print("boxes:", len(BOXES))

# ---------------- 输出 plan.json ----------------
plan = []
for it in INTERFACES:
    plan.append({
        "level": "5F", "id": it['id'], "expect": it['expect'], "kind": it['kind'],
        "spaces": [it['a'], it['b']],
        "source": it['src'],
        "probe": {"axis": it['axis'], "line": it['line'], "at": it['at'], "width": it['w'],
                  "height": 900, "radius": 300, "clearance": int(CLEAR)},
    })
json.dump(plan, open('/tmp/wb/spec/plan.json','w'), ensure_ascii=False, indent=1)
print("plan interfaces:", len(plan))

# ---------------- 输出 C# 数据 ----------------
def f(v): return ("%.1ff" % v)
lines = []
lines.append("// 由 /tmp/wb/spec/build.py 自动生成，勿手改 —— 唯一数据源 spec.py")
lines.append("public static class WbRoomsData {")
lines.append("    public const float H = 2.8f;")
lines.append("    public static readonly float[] Boxes = new float[] {")
for (x0,x1,z0,z1,y0,y1,nm) in BOXES:
    lines.append("        %s,%s,%s,%s,%s,%s," % (f(x0),f(x1),f(z0),f(z1),f(y0),f(y1)))
lines.append("    };")
lines.append("    public static readonly string[] BoxNames = new string[] {")
lines.append("        " + ",".join('"%s"' % b[6] for b in BOXES))
lines.append("    };")
lines.append("    public static readonly float[] Rooms = new float[] {")
for (nm,x0,x1,z0,z1) in ROOMS:
    lines.append("        %s,%s,%s,%s," % (f(x0),f(x1),f(z0),f(z1)))
lines.append("    };")
lines.append("    public static readonly string[] RoomNames = new string[] {")
lines.append("        " + ",".join('"%s"' % r[0] for r in ROOMS))
lines.append("    };")
lines.append("    // id, axis(0=x墙/1=z墙), line, at, clearance, expect(1=pass,0=block), w")
lines.append("    public static readonly float[] Probes = new float[] {")
for it in INTERFACES:
    ax = 0 if it['axis']=='x' else 1
    ex = 1 if it['expect']=='pass' else 0
    lines.append("        %d,%s,%s,%s,%d,%s," % (ax, f(it['line']), f(it['at']), f(CLEAR), ex, f(it['w'])))
lines.append("    };")
lines.append("    public static readonly string[] ProbeIds = new string[] {")
lines.append("        " + ",".join('"%s"' % it['id'] for it in INTERFACES))
lines.append("    };")
lines.append("    // 实墙反向自检: axis, line, at")
lines.append("    public static readonly float[] Solids = new float[] {")
for (nm, ax, line, at, note) in SOLID:
    lines.append("        %d,%s,%s," % (0 if ax=='x' else 1, f(line), f(at)))
lines.append("    };")
lines.append("    public static readonly string[] SolidNames = new string[] {")
lines.append("        " + ",".join('"%s"' % s[0] for s in SOLID))
lines.append("    };")
lines.append("}")
open('/tmp/wb/Assets/Scripts/WbRoomsData.cs','w').write("\n".join(lines)+"\n")
print("wrote WbRoomsData.cs", len(lines), "lines")
