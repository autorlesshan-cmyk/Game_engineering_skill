#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""case-monster-apartment 公共数据层（纯标准库）。

职责：
  1. 从两个上游包**读**数据，不复制：
       - 白盒几何：plan-to-playable-whitebox-v2/examples/real-rooms-5f/WbRoomsData.cs
       - 接口清单：plan-to-playable-whitebox-v2/examples/real-rooms-5f/plan.json
       - 行为树：behavior-skill-v2/runtime（C# 源，由 Unity 工程直接链接，本文件只定位路径）
  2. 把图纸毫米坐标换算成与白盒完全一致的 Unity 世界坐标（WbRooms.cs 里的 Local()）：
       x_world = X/1000 - 7.43      z_world = Z/1000 - 11.6435
  3. 提供 Python 侧同口径的"可行走网格 + A* + 门洞穿越判定"，用于跑 Unity 之前的预检
     （`preflight.py`）与出图（`plot_case.py`）。跑完后以 Unity 播放器写出的数据为准，
     Python 网格只做预检，不参与产出数字。

所有坐标：函数入参用**图纸毫米**，内部换算成米；输出 PNG 用 px()。
"""
import json
import math
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)

# ---------------------------------------------------------------- 上游包定位

def _first_existing(paths):
    for p in paths:
        if p and os.path.exists(p):
            return os.path.abspath(p)
    return None


UPSTREAM_WHITEBOX = _first_existing([
    os.environ.get("CASE_WHITEBOX_DIR"),
    os.path.join(os.path.dirname(PKG), "plan-to-playable-whitebox-v2"),
    os.path.expanduser("~/Desktop/游戏技能集/01-代码/plan-to-playable-whitebox-v2"),
])
UPSTREAM_BT = _first_existing([
    os.environ.get("CASE_BT_DIR"),
    os.path.join(os.path.dirname(PKG), "behavior-skill-v2"),
    os.path.expanduser("~/Desktop/游戏技能集/01-代码/behavior-skill-v2"),
])

WHITEBOX_EXAMPLE = os.path.join(UPSTREAM_WHITEBOX, "examples", "real-rooms-5f") if UPSTREAM_WHITEBOX else None
PLAN_JSON = os.path.join(WHITEBOX_EXAMPLE, "plan.json") if WHITEBOX_EXAMPLE else None
WB_DATA_CS = os.path.join(WHITEBOX_EXAMPLE, "WbRoomsData.cs") if WHITEBOX_EXAMPLE else None
WB_ROOMS_CS = os.path.join(WHITEBOX_EXAMPLE, "WbRooms.cs") if WHITEBOX_EXAMPLE else None
BT_RUNTIME = os.path.join(UPSTREAM_BT, "runtime") if UPSTREAM_BT else None
BT_SKILLS = os.path.join(UPSTREAM_BT, "skills") if UPSTREAM_BT else None
BT_UNITY = os.path.join(UPSTREAM_BT, "unity") if UPSTREAM_BT else None

WX0 = 7.43      # 白盒 WbRooms.Local() 的原点平移（米）
WZ0 = 11.6435
H_WALL_FULL = 2800.0
DOOR_TOP = 2100.0

# 胶囊体：半径与高度与白盒 WbRooms.cs 一致（r=0.3，落脚 y=0），案例里怪物略窄
CAPSULE_R = 0.30
CAPSULE_H = 1.80
WALL_MARGIN = 0.02      # 移动时额外留的余量（只影响导航，不影响校验口径）

PLAN_X_MIN, PLAN_X_MAX = -400.0, 15300.0
PLAN_Z_MIN, PLAN_Z_MAX = -1400.0, 23100.0


def wx(x_mm):
    return x_mm / 1000.0 - WX0


def wz(z_mm):
    return z_mm / 1000.0 - WZ0


def mm_from_world_x(x):
    return (x + WX0) * 1000.0


def mm_from_world_z(z):
    return (z + WZ0) * 1000.0


# ---------------------------------------------------------------- 白盒数据

def parse_wb_rooms_data(path=None):
    """解析 WbRoomsData.cs：盒体、房间矩形。返回 dict，坐标为图纸毫米。"""
    path = path or WB_DATA_CS
    if not path or not os.path.exists(path):
        raise FileNotFoundError(f"找不到白盒数据源 WbRoomsData.cs：{path}")
    src = open(path, encoding="utf-8").read()

    def arr(name):
        m = re.search(r"public static readonly float\[\]\s+" + name + r"\s*=\s*new float\[\]\s*\{(.*?)\};", src, re.S)
        if not m:
            raise ValueError(f"WbRoomsData.cs 缺少数组 {name}")
        body = re.sub(r"//.*", "", m.group(1))
        return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", body)]

    def strs(name):
        m = re.search(r"public static readonly string\[\]\s+" + name + r"\s*=\s*new string\[\]\s*\{(.*?)\};", src, re.S)
        if not m:
            raise ValueError(f"WbRoomsData.cs 缺少数组 {name}")
        return re.findall(r'"([^"]*)"', m.group(1))

    boxes = []
    flat = arr("Boxes")
    names = strs("BoxNames")
    for i, nm in enumerate(names):
        k = i * 6
        boxes.append(dict(name=nm, x0=flat[k], x1=flat[k + 1], z0=flat[k + 2],
                          z1=flat[k + 3], y0=flat[k + 4], y1=flat[k + 5]))
    rooms = []
    flat = arr("Rooms")
    names = strs("RoomNames")
    for i, nm in enumerate(names):
        k = i * 4
        rooms.append(dict(name=nm, x0=flat[k], x1=flat[k + 1], z0=flat[k + 2], z1=flat[k + 3],
                          cx=(flat[k] + flat[k + 1]) / 2.0, cz=(flat[k + 2] + flat[k + 3]) / 2.0))
    for r in rooms:
        r["area"] = (r["x1"] - r["x0"]) * (r["z1"] - r["z0"])
    return dict(boxes=boxes, rooms=rooms, source=path)


def load_plan(path=None):
    """plan.json：22 条冻结接口（门/窗/开放边）。"""
    path = path or PLAN_JSON
    if not path or not os.path.exists(path):
        raise FileNotFoundError(f"找不到接口清单 plan.json：{path}")
    raw = json.load(open(path, encoding="utf-8"))
    out = []
    for e in raw:
        p = e["probe"]
        out.append(dict(id=e["id"], kind=e["kind"], expect=e["expect"],
                        axis=p["axis"], line=float(p["line"]), at=float(p["at"]),
                        width=float(p["width"]), height=float(p.get("height", 900)),
                        radius=float(p.get("radius", 300)),
                        spaces=list(e.get("spaces", [])),
                        source=e.get("source", "")))
    return out


# ---------------------------------------------------------------- 碰撞/导航

class Space:
    """一层楼的空间查询。坐标统一用图纸毫米（float），避免来回换算。"""

    def __init__(self, radius_mm=300.0, wall_margin_mm=20.0, cell_mm=50.0):
        data = parse_wb_rooms_data()
        self.boxes = data["boxes"]
        self.rooms = sorted(data["rooms"], key=lambda r: r["area"])  # 小的优先，处理阳台∈客厅
        self.interfaces = load_plan()
        self.radius = float(radius_mm)
        self.margin = float(wall_margin_mm)
        self.cell = float(cell_mm)
        # 可挡人的墙：与胶囊竖段 [0, H] 相交且底部高于地板
        self.walls = [b for b in self.boxes
                      if b["y0"] < CAPSULE_H * 1000.0 - 1.0 and b["y1"] > 20.0]
        self.doors = [i for i in self.interfaces if i["kind"] in ("door", "open") and i["expect"] == "pass"]
        self.windows = [i for i in self.interfaces if i["kind"] == "win"]
        self._grid = None

    # ---- 点 / 圆碰撞 ----
    def point_in_wall(self, x, z, y=900.0):
        for b in self.walls:
            if b["x0"] <= x <= b["x1"] and b["z0"] <= z <= b["z1"]:
                if b["y0"] <= y <= b["y1"]:
                    return b
        return None

    def circle_blocked(self, x, z, r=None):
        """圆心(x,z)半径 r 的圆是否与任一墙块相交（2D，墙块按 y 过滤）。"""
        r = self.radius if r is None else r
        for b in self.walls:
            cx = min(max(x, b["x0"]), b["x1"])
            cz = min(max(z, b["z0"]), b["z1"])
            dx = x - cx
            dz = z - cz
            if dx * dx + dz * dz < r * r:
                return b
        return None

    def circle_penetration(self, x, z, r=None):
        """穿墙深度（mm）：圆与墙块的最小间隙的负值；未接触返回 <=0。校验口径。"""
        r = self.radius if r is None else r
        worst = -1e9
        for b in self.walls:
            cx = min(max(x, b["x0"]), b["x1"])
            cz = min(max(z, b["z0"]), b["z1"])
            dx = x - cx
            dz = z - cz
            d = math.sqrt(dx * dx + dz * dz)
            worst = max(worst, r - d)
        return worst

    def segments_clear(self, p, q, r=None, step=None):
        """线段 p->q（毫米二元组）是否对半径 r 的圆一直可通行。"""
        r = (self.radius if r is None else r) + self.margin
        dx, dz = q[0] - p[0], q[1] - p[1]
        length = math.hypot(dx, dz)
        if length < 1e-6:
            return self.circle_blocked(p[0], p[1], r) is None
        step = step or self.cell * 0.5
        n = max(1, int(math.ceil(length / step)))
        for i in range(n + 1):
            t = i / n
            if self.circle_blocked(p[0] + dx * t, p[1] + dz * t, r) is not None:
                return False
        return True

    def room_at(self, x, z):
        for r in self.rooms:
            if r["x0"] <= x <= r["x1"] and r["z0"] <= z <= r["z1"]:
                return r["name"]
        return None  # 过道/走廊等未命名空间

    def door_crossings(self, x0, z0, x1, z1):
        """从 (x0,z0) 走到 (x1,z1) 穿过了哪些接口（返回 id 列表）。"""
        out = []
        for g in self.doors:
            if g["axis"] == "x":
                a, b = z0 - g["line"], z1 - g["line"]
                if a == 0 or b == 0 or (a > 0) == (b > 0):
                    continue
                t = a / (a - b)
                x = x0 + (x1 - x0) * t
                if abs(x - g["at"]) <= g["width"] / 2.0:
                    out.append(g["id"])
            else:
                a, b = x0 - g["line"], x1 - g["line"]
                if a == 0 or b == 0 or (a > 0) == (b > 0):
                    continue
                t = a / (a - b)
                z = z0 + (z1 - z0) * t
                if abs(z - g["at"]) <= g["width"] / 2.0:
                    out.append(g["id"])
        return out

    def door_center(self, gid):
        for g in self.doors:
            if g["id"] == gid:
                return (g["at"], g["line"]) if g["axis"] == "x" else (g["line"], g["at"])
        raise KeyError(gid)

    def nearest_wall_clearance(self, x, z):
        best = 1e9
        for b in self.walls:
            cx = min(max(x, b["x0"]), b["x1"])
            cz = min(max(z, b["z0"]), b["z1"])
            best = min(best, math.hypot(x - cx, z - cz))
        return best

    # ---- 可行走网格 + A* ----
    def grid(self):
        if self._grid is not None:
            return self._grid
        c = self.cell
        r = self.radius + self.margin
        nx = int(math.ceil((PLAN_X_MAX - PLAN_X_MIN) / c))
        nz = int(math.ceil((PLAN_Z_MAX - PLAN_Z_MIN) / c))
        walk = bytearray(nx * nz)
        # 先按墙块 AABB 膨胀把格子标 blocked，再对边缘格做圆精确判定
        blocked = bytearray(nx * nz)
        for b in self.walls:
            i0 = max(0, int((b["x0"] - r - PLAN_X_MIN) / c))
            i1 = min(nx - 1, int((b["x1"] + r - PLAN_X_MIN) / c) + 1)
            j0 = max(0, int((b["z0"] - r - PLAN_Z_MIN) / c))
            j1 = min(nz - 1, int((b["z1"] + r - PLAN_Z_MIN) / c) + 1)
            for j in range(j0, j1 + 1):
                z = PLAN_Z_MIN + (j + 0.5) * c
                for i in range(i0, i1 + 1):
                    x = PLAN_X_MIN + (i + 0.5) * c
                    if b["x0"] - r < x < b["x1"] + r and b["z0"] - r < z < b["z1"] + r:
                        blocked[j * nx + i] = 1
        for j in range(nz):
            z = PLAN_Z_MIN + (j + 0.5) * c
            for i in range(nx):
                if not blocked[j * nx + i]:
                    walk[j * nx + i] = 1
                    continue
                x = PLAN_X_MIN + (i + 0.5) * c
                if self.circle_blocked(x, z, r) is None:
                    walk[j * nx + i] = 1
        self._grid = dict(nx=nx, nz=nz, cell=c, walk=walk,
                          minx=PLAN_X_MIN, minz=PLAN_Z_MIN)
        return self._grid

    def _cell_of(self, x, z):
        g = self.grid()
        i = int((x - g["minx"]) / g["cell"])
        j = int((z - g["minz"]) / g["cell"])
        return max(0, min(g["nx"] - 1, i)), max(0, min(g["nz"] - 1, j))

    def cell_center(self, i, j):
        g = self.grid()
        return g["minx"] + (i + 0.5) * g["cell"], g["minz"] + (j + 0.5) * g["cell"]

    def _nearest_walkable(self, x, z):
        g = self.grid()
        i, j = self._cell_of(x, z)
        if g["walk"][j * g["nx"] + i]:
            return i, j
        for rad in range(1, 40):
            for dj in range(-rad, rad + 1):
                for di in range(-rad, rad + 1):
                    if max(abs(di), abs(dj)) != rad:
                        continue
                    ii, jj = i + di, j + dj
                    if 0 <= ii < g["nx"] and 0 <= jj < g["nz"] and g["walk"][jj * g["nx"] + ii]:
                        return ii, jj
        return None

    def astar(self, start, goal):
        """start/goal 为毫米坐标；返回毫米坐标路径点列表（含简化），不可达返回 []。"""
        s = self._nearest_walkable(*start)
        t = self._nearest_walkable(*goal)
        if s is None or t is None:
            return []
        g = self.grid()
        nx, nz, cell, walk = g["nx"], g["nz"], g["cell"], g["walk"]
        si, sj = s
        ti, tj = t
        import heapq
        N = nx * nz
        INF = float("inf")
        dist = [INF] * N
        prev = [-1] * N
        start_idx = sj * nx + si
        goal_idx = tj * nx + ti
        dist[start_idx] = 0.0
        # 8 邻接
        moves = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
                 (1, 1, 1.41421356), (1, -1, 1.41421356), (-1, 1, 1.41421356), (-1, -1, 1.41421356)]
        h = lambda i, j: math.hypot(i - ti, j - tj)
        pq = [(h(si, sj), 0.0, start_idx)]
        done = bytearray(N)
        while pq:
            _, d, idx = heapq.heappop(pq)
            if done[idx]:
                continue
            done[idx] = 1
            if idx == goal_idx:
                break
            ci, cj = idx % nx, idx // nx
            for di, dj, cost in moves:
                ii, jj = ci + di, cj + dj
                if ii < 0 or jj < 0 or ii >= nx or jj >= nz:
                    continue
                nidx = jj * nx + ii
                if not walk[nidx] or done[nidx]:
                    continue
                # 斜向不许切墙角
                if di and dj:
                    if not walk[cj * nx + ii] or not walk[jj * nx + ci]:
                        continue
                nd = d + cost
                if nd + 1e-9 < dist[nidx]:
                    dist[nidx] = nd
                    prev[nidx] = idx
                    heapq.heappush(pq, (nd + h(ii, jj), nd, nidx))
        if not done[goal_idx]:
            return []
        cells = []
        idx = goal_idx
        while idx != -1:
            cells.append((idx % nx, idx // nx))
            if idx == start_idx:
                break
            idx = prev[idx]
        cells.reverse()
        pts = [self.cell_center(i, j) for i, j in cells]
        pts[0] = (start[0], start[1])
        pts[-1] = (goal[0], goal[1])
        return self._smooth(pts)

    def _smooth(self, pts):
        if len(pts) <= 2:
            return pts
        out = [pts[0]]
        i = 0
        while i < len(pts) - 1:
            j = len(pts) - 1
            while j > i + 1 and not self.segments_clear(pts[i], pts[j]):
                j -= 1
            out.append(pts[j])
            i = j
        return out


def path_length_mm(pts):
    return sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
               for i in range(len(pts) - 1))


# ---------------------------------------------------------------- 案例配置

def load_config(path=None):
    path = path or os.path.join(PKG, "config", "case.json")
    cfg = json.load(open(path, encoding="utf-8"))
    cfg["_path"] = path
    return cfg


if __name__ == "__main__":
    sp = Space()
    print("upstream whitebox:", UPSTREAM_WHITEBOX)
    print("upstream bt     :", UPSTREAM_BT)
    print("boxes:", len(sp.boxes), " walls-blocking:", len(sp.walls),
          " rooms:", len(sp.rooms), " pass interfaces:", len(sp.doors))
    g = sp.grid()
    print("grid:", g["nx"], "x", g["nz"], "cell_mm=", g["cell"],
          "walkable=", sum(g["walk"]))
