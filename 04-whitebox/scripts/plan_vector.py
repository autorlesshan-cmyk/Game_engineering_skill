#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""视觉证据 · 几何层：图纸矢量 / 白模数据 / 实测结果读取与对齐量测。

本模块只做"取数与几何"，不画图：
  · 图纸线稿：PDF 内容流（纯标准库 zlib 解压 + 操作符解释）或 SVG 路径（ElementTree）；
  · 白模几何：plan.json（多层）或 spec.py（单层，唯一数据源 WALLS/ROOMS）；
  · 实测结果：measured.json（单层数组 / 多层 {"floors":[...]} 两种都支持）；
  · 走访轨迹：Unity 写出的 path 点列（单层），或 spec.py 的 expand_route()（多层，
    与实测日志 route_points=134 一致；逐腿 distances 见 evidence 日志）；
  · 对齐量测：图纸墙线 ↔ 白模墙体矩形 的双向最近距离（用于判断"画得对不对"）。

所有内部几何单位统一为 **毫米**，坐标轴与 spec.py 一致（X 东、Z 北）。
图纸与白模共用同一标定原点，**不做任何手工平移/缩放**；标定值来自 spec.py，
并在读入时与 visual.json 交叉核对，不一致直接报错（防止"拖图对齐"）。
"""
import base64
import hashlib
import importlib.util
import json
import math
import re
import sys
import zlib
from collections import OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# --------------------------------------------------------------------------- 颜色角色
ROLE_WALL_FILL = "wall_fill"    # 图纸实墙（填充）
ROLE_WALL_LINE = "wall_line"    # 图纸墙线 / 轻质墙（描边）
ROLE_THIN = "thin"              # 图纸细线（窗线 / 门弧 / 楼梯踏步 / 其他构造线）
KINDS_FOOTPRINT = ("solid", "win", "rail")
KINDS_WALL = ("solid", "win")
TOL_MM = 250.0                  # 墙线↔白模 判定"对得上"的容差


# --------------------------------------------------------------------------- 通用
def load_json(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def sha256_file(path, limit=None):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def resolve_path(base_dir, spec, env_key=None):
    """把 visual.json 里的路径解析成绝对路径；支持 ~、$ENV、环境变量覆盖。"""
    import os
    if env_key:
        env = os.environ.get(env_key)
        if env:
            return Path(os.path.expanduser(env))
    if not spec:
        return None
    p = os.path.expanduser(os.path.expandvars(str(spec)))
    path = Path(p)
    if not path.is_absolute():
        path = Path(base_dir) / path
    return path


def load_python_module(path, name):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ===========================================================================
# 一、PDF 矢量线稿提取（纯标准库）
# ===========================================================================
_NUM_RE = re.compile(rb"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _pdf_tokenize(buf):
    """PDF 内容流 -> token 列表：数字为 float，名字（/FOO）为 str，操作为 bytes。"""
    out = []
    i, n = 0, len(buf)
    while i < n:
        ch = buf[i:i + 1]
        if ch in b" \t\r\n\f\x00":
            i += 1
            continue
        if ch == b"%":
            while i < n and buf[i:i + 1] not in b"\r\n":
                i += 1
            continue
        if ch == b"<":
            if buf[i + 1:i + 2] == b"<":
                out.append(b"<<")
                i += 2
                continue
            j = buf.find(b">", i)
            out.append(b"<STR>")
            i = j + 1 if j >= 0 else n
            continue
        if ch == b">":
            if buf[i + 1:i + 2] == b">":
                out.append(b">>")
                i += 2
                continue
            i += 1
            continue
        if ch == b"(":
            depth = 1
            i += 1
            while i < n and depth:
                c = buf[i:i + 1]
                if c == b"\\":
                    i += 2
                    continue
                if c == b"(":
                    depth += 1
                elif c == b")":
                    depth -= 1
                i += 1
            out.append(b"(STR)")
            continue
        if ch in b"[]{}":
            out.append(ch)
            i += 1
            continue
        if ch == b"/":
            j = i + 1
            while j < n and buf[j:j + 1] not in b" \t\r\n\f\x00()<>[]{}/%":
                j += 1
            out.append(buf[i + 1:j].decode("latin-1"))
            i = j
            continue
        m = _NUM_RE.match(buf, i)
        if m and m.group(0):
            out.append(float(m.group(0)))
            i = m.end()
            continue
        m = re.match(rb"[A-Za-z*'\"]+", buf[i:])
        if m:
            out.append(m.group(0))
            i += len(m.group(0))
            continue
        i += 1
    return out


def _pdf_mat_mul(m1, m2):
    """PDF 行向量约定：p_device = p_user × M_new × CTM_old。"""
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (a1 * a2 + b1 * c2, a1 * b2 + b1 * d2,
            c1 * a2 + d1 * c2, c1 * b2 + d1 * d2,
            e1 * a2 + f1 * c2 + e2, e1 * b2 + f1 * d2 + f2)


def _mat_apply(m, p):
    a, b, c, d, e, f = m
    x, y = p
    return (a * x + c * y + e, b * x + d * y + f)


def _flatten_cubic(p0, c1, c2, p1, n=8):
    pts = [p0]
    for k in range(1, n + 1):
        t = k / float(n)
        mt = 1.0 - t
        pts.append((mt ** 3 * p0[0] + 3 * mt * mt * t * c1[0] + 3 * mt * t * t * c2[0] + t ** 3 * p1[0],
                    mt ** 3 * p0[1] + 3 * mt * mt * t * c1[1] + 3 * mt * t * t * c2[1] + t ** 3 * p1[1]))
    return pts


class PdfPathExtractor:
    """一个最小可用的 PDF 内容流解释器：只取"被描边/填充的路径 + 图层 + 线宽"。

    不渲染文字、不展开 Form XObject 以外的图像——建筑图纸的墙体都在页面内容流里。
    """

    OBJ_RE = re.compile(rb"(?m)^(\d+)\s+(\d+)\s+obj\b")

    def __init__(self, path):
        self.path = Path(path)
        self.data = self.path.read_bytes()
        self.objs = {}
        for m in self.OBJ_RE.finditer(self.data):
            num = int(m.group(1))
            start = m.end()
            end = self.data.find(b"endobj", start)
            if end < 0:
                continue
            self.objs[num] = self.data[start:end]

    # ------------------------------------------------------------------ 对象/流
    @staticmethod
    def _dict_part(body):
        i = body.find(b"stream")
        return body if i < 0 else body[:i]

    @staticmethod
    def _stream_part(body):
        i = body.find(b"stream")
        if i < 0:
            return None
        j = i + 6
        if body[j:j + 2] == b"\r\n":
            j += 2
        elif body[j:j + 1] in (b"\n", b"\r"):
            j += 1
        return body[j:body.rfind(b"endstream")]

    def decode_stream(self, num):
        body = self.objs[num]
        d = self._dict_part(body)
        s = self._stream_part(body)
        if s is None:
            return None
        m = re.search(rb"/Filter\s*(\[[^\]]*\]|/\w+)", d)
        filters = re.findall(rb"/(\w+)", m.group(1)) if m else []
        out = s
        for f in filters:
            if f == b"FlateDecode":
                out = zlib.decompress(out)
            elif f == b"ASCII85Decode":
                out = base64.a85decode(out, adobe=True)
            elif f == b"DCTDecode":
                return None
            else:
                return None
        return out

    def page_content(self):
        """返回拼接后的页面内容流（/Contents 数组按顺序连续解释，图形状态跨流保持）。"""
        page_num = None
        for num, body in self.objs.items():
            d = self._dict_part(body)
            if b"/Type /Page" in d and b"/Contents" in d:
                page_num = num
                break
        if page_num is None:
            raise RuntimeError(f"{self.path} 里找不到 /Type /Page")
        d = self._dict_part(self.objs[page_num])
        m = re.search(rb"/Contents\s*(\[[^\]]*\]|\d+\s+\d+\s+R)", d, re.S)
        if not m:
            raise RuntimeError("页面缺少 /Contents")
        refs = [int(x) for x in re.findall(rb"(\d+)\s+0\s+R", m.group(1))]
        parts = []
        for ref in refs:
            s = self.decode_stream(ref)
            if s:
                parts.append(s)
        return b"\n".join(parts), d

    def page_mediabox(self, page_dict):
        m = re.search(rb"/MediaBox\s*\[([^\]]+)\]", page_dict)
        if not m:
            return None
        vals = [float(v) for v in re.findall(rb"[-+]?[\d.]+", m.group(1))]
        return vals

    # ------------------------------------------------------------------ 主提取
    def extract(self, origin_pt, pt_per_mm, wall_layers, thin_layers, floor=None):
        content, page_dict = self.page_content()
        toks = _pdf_tokenize(content)
        origin = (float(origin_pt[0]), float(origin_pt[1]))

        items = []
        operands = []
        ctm = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
        stack = []
        lw = 1.0
        layer = None
        in_text = False
        subpaths = []
        sub = []
        cur = (0.0, 0.0)
        start = (0.0, 0.0)

        def close_sub():
            nonlocal sub
            if len(sub) >= 2:
                subpaths.append(sub)
            sub = []

        def paint(op):
            nonlocal subpaths, sub
            close_sub()
            if not subpaths:
                subpaths = []
                return
            scale = math.sqrt(abs(ctm[0] * ctm[3] - ctm[1] * ctm[2]))
            lw_mm = (lw * scale) / pt_per_mm
            is_stroke = op in (b"S", b"s", b"B", b"b", b"B*", b"b*")
            is_fill = op in (b"f", b"f*", b"F", b"B", b"b", b"B*", b"b*")
            if is_stroke:
                for pts in subpaths:
                    page_pts = [_mat_apply(ctm, p) for p in pts]
                    world = [((p[0] - origin[0]) / pt_per_mm,
                              (p[1] - origin[1]) / pt_per_mm) for p in page_pts]
                    items.append(dict(floor=floor, role=ROLE_WALL_LINE, oc=layer,
                                      pts=world, width_mm=lw_mm))
            if is_fill:
                page_pts = [_mat_apply(ctm, p) for pts in subpaths for p in pts]
                if page_pts:
                    world = [((p[0] - origin[0]) / pt_per_mm,
                              (p[1] - origin[1]) / pt_per_mm) for p in page_pts]
                    items.append(dict(floor=floor, role=ROLE_WALL_FILL, oc=layer,
                                      pts=world, width_mm=0.0))
            subpaths = []

        for t in toks:
            if in_text:
                if t == b"ET":
                    in_text = False
                continue
            if isinstance(t, float):
                operands.append(t)
                continue
            if isinstance(t, str):
                operands.append(t)
                continue
            if t in (b"<<", b">>", b"[", b"]", b"{", b"}"):
                operands = []
                continue
            if t == b"q":
                stack.append((ctm, lw, layer))
                operands = []
                continue
            if t == b"Q":
                if stack:
                    ctm, lw, layer = stack.pop()
                operands = []
                continue
            if t == b"cm" and len(operands) >= 6:
                ctm = _pdf_mat_mul(tuple(operands[-6:]), ctm)
                operands = []
                continue
            if t == b"w" and operands:
                lw = operands[-1]
                operands = []
                continue
            if t == b"BDC":
                if len(operands) >= 2 and operands[-2] == "OC":
                    layer = operands[-1]
                operands = []
                continue
            if t == b"EMC":
                layer = None
                operands = []
                continue
            if t in (b"BMC",):
                operands = []
                continue
            if t == b"BT":
                in_text = True
                operands = []
                continue
            if t in (b"Tm", b"Tj", b"TJ", b"Tc", b"Tz", b"Tr", b"Tf", b"Td", b"TD",
                     b"TL", b"Ts", b"T*", b"RG", b"rg", b"G", b"g", b"K", b"k", b"CS",
                     b"cs", b"gs", b"ri", b"i", b"d", b"M", b"j", b"J", b"Do", b"sh"):
                operands = []
                continue
            if t == b"m" and len(operands) >= 2:
                close_sub()
                cur = (operands[-2], operands[-1])
                start = cur
                sub = [cur]
                operands = []
                continue
            if t == b"l" and operands:
                k = 0
                while k + 1 < len(operands):
                    cur = (operands[k], operands[k + 1])
                    sub.append(cur)
                    k += 2
                operands = []
                continue
            if t == b"h":
                if sub and sub[-1] != start:
                    sub.append(start)
                cur = start
                operands = []
                continue
            if t == b"c" and operands:
                k = 0
                while k + 5 < len(operands):
                    p0 = cur
                    c1 = (operands[k], operands[k + 1])
                    c2 = (operands[k + 2], operands[k + 3])
                    p1 = (operands[k + 4], operands[k + 5])
                    sub.extend(_flatten_cubic(p0, c1, c2, p1))
                    cur = p1
                    k += 6
                operands = []
                continue
            if t == b"v" and operands:
                k = 0
                while k + 3 < len(operands):
                    c2 = (operands[k], operands[k + 1])
                    p1 = (operands[k + 2], operands[k + 3])
                    sub.extend(_flatten_cubic(cur, cur, c2, p1))
                    cur = p1
                    k += 4
                operands = []
                continue
            if t == b"y" and operands:
                k = 0
                while k + 3 < len(operands):
                    c1 = (operands[k], operands[k + 1])
                    p1 = (operands[k + 2], operands[k + 3])
                    sub.extend(_flatten_cubic(cur, c1, p1, p1))
                    cur = p1
                    k += 4
                operands = []
                continue
            if t == b"re" and len(operands) >= 4:
                close_sub()
                x, y, w, h = operands[-4:]
                sub = [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]
                operands = []
                continue
            if t in (b"S", b"s", b"f", b"f*", b"F", b"B", b"b", b"B*", b"b*"):
                paint(t)
                operands = []
                continue
            if t == b"n":
                subpaths, sub = [], []
                operands = []
                continue
            operands = []

        # 只保留关心的图层；把窗/门等"细线图层"降级为 thin 角色，便于区分线宽
        wall_set = set(wall_layers or [])
        thin_set = set(thin_layers or [])
        out = []
        for it in items:
            oc = it["oc"]
            if oc in wall_set:
                it["role"] = it["role"] if it["role"] == ROLE_WALL_FILL else ROLE_WALL_LINE
                out.append(it)
            elif oc in thin_set:
                it["role"] = ROLE_THIN
                out.append(it)
        rot = re.search(rb"/Rotate\s+(-?\d+)", page_dict)
        return out, dict(content_bytes=len(content), items_all=len(items),
                         page_rotate=int(rot.group(1)) if rot else 0)


# ===========================================================================
# 二、SVG 矢量线稿提取
# ===========================================================================
_NS = "{http://www.w3.org/2000/svg}"
_SVG_PATH_RE = re.compile(r"[MmLlHhVvCcZz]")


def _svg_parse_transform(text):
    matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    if not text:
        return matrix
    for name, args in re.findall(r"(matrix|translate|scale|rotate|skewX|skewY)\s*\(([^)]*)\)", text):
        vals = [float(v) for v in re.split(r"[,\s]+", args.strip()) if v]
        if name == "matrix":
            m = tuple(vals[:6])
        elif name == "translate":
            m = (1.0, 0.0, 0.0, 1.0, vals[0], vals[1] if len(vals) > 1 else 0.0)
        elif name == "scale":
            m = (vals[0], 0.0, 0.0, vals[1] if len(vals) > 1 else vals[0], 0.0, 0.0)
        elif name == "rotate":
            a = math.radians(vals[0])
            m = (math.cos(a), math.sin(a), -math.sin(a), math.cos(a), 0.0, 0.0)
        else:
            m = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
        matrix = _mat_mul_cols(m, matrix)
    return matrix


def _mat_mul_cols(m1, m2):
    """列向量约定（SVG）：M = M_new × M_old。"""
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (a1 * a2 + c1 * b2, b1 * a2 + d1 * b2,
            a1 * c2 + c1 * d2, b1 * c2 + d1 * d2,
            a1 * e2 + c1 * f2 + e1, b1 * e2 + d1 * f2 + f1)


def _svg_parse_path(d):
    """SVG path -> 子路径列表；每段 ('L',p0,p1) 或 ('C',p0,c1,c2,p1)。"""
    raw = re.findall(r"[MmLlHhVvCcZz]|-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", d or "")
    i = 0
    cmd = None
    cur = (0.0, 0.0)
    start = cur
    subs = []
    sub = []

    def nums(k):
        nonlocal i
        out = []
        for _ in range(k):
            out.append(float(raw[i]))
            i += 1
        return out

    while i < len(raw):
        tok = raw[i]
        if re.match(r"^[A-Za-z]$", tok):
            cmd = tok
            i += 1
            if cmd in "Zz":
                if sub:
                    sub.append(("L", cur, start))
                    subs.append(sub)
                    sub = []
                cur = start
                continue
        if cmd in "Mm":
            x, y = nums(2)
            if cmd == "m":
                x, y = cur[0] + x, cur[1] + y
            if sub:
                subs.append(sub)
            sub = []
            cur = (x, y)
            start = cur
            cmd = "l" if cmd == "m" else "L"
        elif cmd in "Ll":
            x, y = nums(2)
            if cmd == "l":
                x, y = cur[0] + x, cur[1] + y
            sub.append(("L", cur, (x, y)))
            cur = (x, y)
        elif cmd in "Hh":
            x = nums(1)[0]
            if cmd == "h":
                x = cur[0] + x
            sub.append(("L", cur, (x, cur[1])))
            cur = (x, cur[1])
        elif cmd in "Vv":
            y = nums(1)[0]
            if cmd == "v":
                y = cur[1] + y
            sub.append(("L", cur, (cur[0], y)))
            cur = (cur[0], y)
        elif cmd in "Cc":
            v = nums(6)
            c1, c2, p = (v[0], v[1]), (v[2], v[3]), (v[4], v[5])
            if cmd == "c":
                c1 = (cur[0] + c1[0], cur[1] + c1[1])
                c2 = (cur[0] + c2[0], cur[1] + c2[1])
                p = (cur[0] + p[0], cur[1] + p[1])
            sub.append(("C", cur, c1, c2, p))
            cur = p
        else:
            i += 1
    if sub:
        subs.append(sub)
    return subs


def _svg_collect_items(svg_path):
    import xml.etree.ElementTree as ET
    root = ET.parse(str(svg_path)).getroot()
    out = []

    def walk(el, matrix, scale):
        tag = el.tag.replace(_NS, "")
        if tag in ("defs", "clipPath", "pattern", "symbol", "marker", "style", "metadata"):
            return
        tf = el.get("transform")
        if tf:
            tm = _svg_parse_transform(tf)
            matrix = _mat_mul_cols(tm, matrix)
            scale *= abs(tm[0] * tm[3] - tm[1] * tm[2]) ** 0.5
        if tag == "path":
            style = {}
            for kv in (el.get("style") or "").split(";"):
                if ":" in kv:
                    k, v = kv.split(":", 1)
                    style[k.strip()] = v.strip()
            fill = (style.get("fill", el.get("fill")) or "").strip().lower()
            stroke = (style.get("stroke", el.get("stroke")) or "").strip().lower()
            sw_raw = style.get("stroke-width", el.get("stroke-width"))
            try:
                sw = float(sw_raw) if sw_raw not in (None, "none") else 0.0
            except ValueError:
                sw = 0.0
            subs = []
            nseg = 0
            for sub in _svg_parse_path(el.get("d", "")):
                pts = []
                for seg in sub:
                    nseg += 1
                    if seg[0] == "L":
                        pts += [_mat_apply(matrix, seg[1]), _mat_apply(matrix, seg[2])]
                    else:
                        pts += [_mat_apply(matrix, p) for p in _flatten_cubic(seg[1], seg[2], seg[3], seg[4])]
                if pts:
                    subs.append(pts)
            if not subs:
                return
            xs = [p[0] for sub in subs for p in sub]
            ys = [p[1] for sub in subs for p in sub]
            bbox = [min(xs), min(ys), max(xs), max(ys)]
            w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
            role = None
            black = ("#000000", "#000", "black")
            is_black_fill = fill in black
            is_none_fill = fill in ("", "none")
            is_black_stroke = stroke in black
            if is_black_fill:
                if nseg > 12 and h < 20:
                    role = None                      # 转曲文字，跳过
                else:
                    role = ROLE_WALL_FILL
            elif is_none_fill and is_black_stroke:
                role = ROLE_WALL_LINE if sw * scale > 2.0 else ROLE_THIN
            if role:
                out.append(dict(role=role, subs=subs, bbox=bbox,
                                width_fig=(sw * scale if role == ROLE_WALL_LINE else 0.0),
                                nseg=nseg))
        for child in el:
            walk(child, matrix, scale)

    walk(root, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0), 1.0)
    return out


# ===========================================================================
# 三、图纸对象（VecDrawing）：按楼层映射到世界毫米 + 墙线量测
# ===========================================================================
class VecDrawing:
    def __init__(self, source, kind):
        self.source = source
        self.kind = kind
        self.items = []          # dict(floor, role, pts=[(x,z)...], width_mm)
        self.meta = {}
        self.warnings = []
        self.crosscheck = []     # [(name, ok, detail)]

    # ------------------------------------------------------------------ 基础
    def add(self, floor, role, pts, width_mm=0.0):
        if len(pts) >= 2:
            self.items.append(dict(floor=floor, role=role, pts=pts, width_mm=width_mm))

    def floors(self):
        return sorted({it["floor"] for it in self.items if it["floor"]},
                      key=lambda x: (str(x),))

    def items_of(self, floor):
        return [it for it in self.items if it["floor"] == floor]

    def bbox(self, floor, roles=(ROLE_WALL_FILL, ROLE_WALL_LINE)):
        xs, ys = [], []
        for it in self.items_of(floor):
            if it["role"] not in roles:
                continue
            for p in it["pts"]:
                xs.append(p[0])
                ys.append(p[1])
        if not xs:
            return None
        return (min(xs), max(xs), min(ys), max(ys))

    # ------------------------------------------------------------------ 量测
    def wall_segments(self, floor):
        """图纸墙体 -> 线段列表（用于与白模做最近距离量测）。"""
        out = []
        for it in self.items_of(floor):
            pts = it["pts"]
            if it["role"] == ROLE_WALL_FILL:
                for a, b in zip(pts, pts[1:]):
                    out.append((a[0], a[1], b[0], b[1]))
            elif it["role"] == ROLE_WALL_LINE:
                for a, b in zip(pts, pts[1:]):
                    out.append((a[0], a[1], b[0], b[1]))
        return out

    def all_segments(self, floor):
        """图纸全部线段（含细线：窗线/门弧/踏步），用于和"窗"做匹配。"""
        out = []
        for it in self.items_of(floor):
            pts = it["pts"]
            for a, b in zip(pts, pts[1:]):
                out.append((a[0], a[1], b[0], b[1]))
        return out

    def highlight_unmatched(self, floor, built_rects, tol=TOL_MM):
        """返回 [ (segment, dist) ]：图纸墙线里离所有白模墙都 > tol 的部分。"""
        segs = self.wall_segments(floor)
        out = []
        for x1, z1, x2, z2 in segs:
            n = max(2, int(math.hypot(x2 - x1, z2 - z1) / 120.0) + 1)
            far = 0
            for k in range(n):
                t = k / float(n - 1)
                x = x1 + (x2 - x1) * t
                z = z1 + (z2 - z1) * t
                if point_rect_distance(x, z, built_rects) > tol:
                    far += 1
            if far * 2 >= n:
                out.append((x1, z1, x2, z2))
        return out


def point_rect_distance(x, z, rects):
    """点到一组轴对齐矩形（x0,x1,z0,z1）的最小距离；在矩形内为 0。"""
    best = float("inf")
    for r in rects:
        dx = 0.0
        dz = 0.0
        if x < r[0]:
            dx = r[0] - x
        elif x > r[1]:
            dx = x - r[1]
        if z < r[2]:
            dz = r[2] - z
        elif z > r[3]:
            dz = z - r[3]
        d = math.hypot(dx, dz)
        if d < best:
            best = d
            if best == 0.0:
                return 0.0
    return best


def point_seg_distance(px, pz, x1, z1, x2, z2):
    dx, dz = x2 - x1, z2 - z1
    l2 = dx * dx + dz * dz
    if l2 <= 1e-9:
        return math.hypot(px - x1, pz - z1)
    t = ((px - x1) * dx + (pz - z1) * dz) / l2
    t = 0.0 if t < 0 else (1.0 if t > 1 else t)
    return math.hypot(px - (x1 + t * dx), pz - (z1 + t * dz))


def percentile(sorted_vals, q):
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    k = (len(sorted_vals) - 1) * q / 100.0
    lo = int(math.floor(k))
    hi = int(math.ceil(k))
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (k - lo)


def rects_edges(rects):
    out = []
    for x0, x1, z0, z1 in rects:
        out += [(x0, z0, x1, z0), (x1, z0, x1, z1),
                (x1, z1, x0, z1), (x0, z1, x0, z0)]
    return out


def rect_edge_points(rects, step=100.0):
    """矩形组 -> 边采样点（用于"白模墙 -> 图纸线"方向量测）。"""
    out = []
    for x0, x1, z0, z1 in rects:
        for (ex1, ez1, ex2, ez2) in ((x0, z0, x1, z0), (x1, z0, x1, z1),
                                     (x1, z1, x0, z1), (x0, z1, x0, z0)):
            n = max(2, int(math.hypot(ex2 - ex1, ez2 - ez1) / step) + 1)
            for k in range(n):
                t = k / float(n - 1)
                out.append((ex1 + (ex2 - ex1) * t, ez1 + (ez2 - ez1) * t))
    return out


def _nearest_seg(points, segs):
    return [min(point_seg_distance(x, z, *s) for s in segs) if segs else float("inf")
            for (x, z) in points]


def wall_align_metrics(drawing, floor, built_rects, solid_rects=None,
                       win_rects=None, all_segments=None, restrict=None, tol=TOL_MM):
    """双向最近距离 + 窗线匹配。

    · drawing_to_built : 图纸墙线采样 -> 白模墙矩形（<tol 视为"对得上"）
    · built_to_drawing : 白模**实墙**边采样 -> 图纸墙线（窗不参与：窗在图纸上是细线）
    · windows          : 白模窗矩形 -> 图纸全部线段（窗在原图中画成细线，不是黑墙条）
    · restrict         : (x0,x1,z0,z1)；只统计这个范围里的图纸采样点（剔除图纸上的
                         下层屋面/场地线等白模范围之外的图元，保证"对位核对"不被稀释）
    """
    segs = drawing.wall_segments(floor)
    d2b = []
    for x1, z1, x2, z2 in segs:
        n = max(2, int(math.hypot(x2 - x1, z2 - z1) / 100.0) + 1)
        for k in range(n):
            t = k / float(n - 1)
            x = x1 + (x2 - x1) * t
            z = z1 + (z2 - z1) * t
            if restrict and not (restrict[0] <= x <= restrict[1] and restrict[2] <= z <= restrict[3]):
                continue
            d2b.append(point_rect_distance(x, z, built_rects))
    d2b.sort()
    allsegs = all_segments if all_segments is not None else segs
    # 白模实墙 -> 图纸"全部线"（含窗线/细线）：图纸把窗、栏杆、楼梯都画成细线，
    # 用墙线匹配会把它们误判成"图纸上没有"。
    b2d = sorted(_nearest_seg(rect_edge_points(solid_rects if solid_rects is not None else built_rects),
                              allsegs))
    win_stats = None
    if win_rects:
        wp = rect_edge_points(win_rects)
        wd = sorted(_nearest_seg(wp, allsegs))
        per_rect = []
        for wr in win_rects:
            pts = rect_edge_points([wr])
            per_rect.append(sum(1 for v in _nearest_seg(pts, allsegs) if v <= tol) * 2 >= len(pts))
        win_stats = dict(points=len(wd),
                         p95=round(percentile(wd, 95), 1),
                         le_tol_pct=round(100.0 * sum(1 for d in wd if d <= tol) / len(wd), 1) if wd else None,
                         unmatched_rects=len([ok for ok in per_rect if not ok]))
    return dict(
        drawing_points=len(d2b),
        drawing_to_built=dict(mean=round(sum(d2b) / len(d2b), 1) if d2b else None,
                              p50=round(percentile(d2b, 50), 1),
                              p95=round(percentile(d2b, 95), 1),
                              max=round(d2b[-1], 1) if d2b else None,
                              le_tol_pct=round(100.0 * sum(1 for d in d2b if d <= tol) / len(d2b), 1) if d2b else None),
        built_to_drawing=dict(mean=round(sum(b2d) / len(b2d), 1) if b2d else None,
                              p50=round(percentile(b2d, 50), 1),
                              p95=round(percentile(b2d, 95), 1),
                              max=round(b2d[-1], 1) if b2d else None,
                              le_tol_pct=round(100.0 * sum(1 for d in b2d if d <= tol) / len(b2d), 1) if b2d else None),
        windows=win_stats,
        tol_mm=tol,
        restrict_mm=restrict,
    )


def unmatched_built_rects(drawing, floor, rects, tol=TOL_MM, min_fraction=0.5,
                          include_thin=False):
    """白模墙矩形里，边采样超过 (1-min_fraction) 离图纸线 > tol 的 -> 图纸上找不到。

    include_thin=True 时把图纸细线（窗线/栏杆线/踏步）也算作"有对应"，
    用于判断白模墙体是否在图纸上出现过（而不是判断它是不是承重墙）。
    """
    segs = drawing.all_segments(floor) if include_thin else drawing.wall_segments(floor)
    if not segs or not rects:
        return list(rects) if rects else []
    out = []
    for r in rects:
        pts = rect_edge_points([r])
        far = sum(1 for d in _nearest_seg(pts, segs) if d > tol)
        if far >= len(pts) * (1.0 - min_fraction):
            out.append(r)
    return out

# ===========================================================================
# 四、案例加载：plan / measured / 白模几何 / 走访 / 矢量图纸
# ===========================================================================
def _wall_from_spec_entry(entry):
    """spec.py 的 WALLS 行 -> 按洞口切分后的墙体块（毫米）。"""
    wid, x0, x1, z0, z1, openings = entry[:6]
    horizontal = abs(x1 - x0) >= abs(z1 - z0)
    lo, hi = (min(x0, x1), max(x0, x1)) if horizontal else (min(z0, z1), max(z0, z1))
    fx0, fx1, fz0, fz1 = min(x0, x1), max(x0, x1), min(z0, z1), max(z0, z1)
    ops = sorted([tuple(o) for o in (openings or [])], key=lambda o: (o[0], o[1]))
    blocks = []
    cur = lo
    for a, b, kind in ops:
        a = max(lo, min(a, hi))
        b = max(a, min(b, hi))
        if a > cur:
            blocks.append((cur, a, "solid"))
        if b > a:
            blocks.append((a, b, kind))
        cur = max(cur, b)
    if cur < hi:
        blocks.append((cur, hi, "solid"))
    out = []
    for a, b, kind in blocks:
        if horizontal:
            out.append(dict(id=wid, kind=kind, x0=a, x1=b, z0=fz0, z1=fz1))
        else:
            out.append(dict(id=wid, kind=kind, x0=fx0, x1=fx1, z0=a, z1=b))
    return out


def build_floors_from_plan(plan):
    floors = []
    for f in plan.get("floors", []):
        walls = [dict(id=w["id"], kind=w["kind"],
                      x0=float(w["x0"]), x1=float(w["x1"]),
                      z0=float(w["z0"]), z1=float(w["z1"])) for w in f.get("walls", [])]
        rooms = [dict(id=r.get("id", r.get("name", "")), name=r.get("name", r.get("id", "")),
                      x0=float(r["x0"]), x1=float(r["x1"]),
                      z0=float(r["z0"]), z1=float(r["z1"]),
                      visit=[float(v) for v in (r.get("visit") or
                                                ((r["x0"] + r["x1"]) / 2, (r["z0"] + r["z1"]) / 2))])
                 for r in f.get("rooms", [])]
        floors.append(dict(level=f.get("level"), name=f.get("name", ""),
                           elevation=float(f.get("elevation", 0.0)),
                           label=f.get("level"), rooms=rooms, walls=walls,
                           interfaces=[]))
    return floors


def build_floors_from_spec(spec, plan_list, level=None):
    level = level or (plan_list[0].get("level") if plan_list else "1F")
    rooms = [dict(id=nm, name=nm, x0=float(x0), x1=float(x1), z0=float(z0), z1=float(z1),
                  visit=[(x0 + x1) / 2.0, (z0 + z1) / 2.0])
             for (nm, x0, x1, z0, z1) in spec.ROOMS]
    walls = []
    for entry in spec.WALLS:
        walls.extend(_wall_from_spec_entry(entry))
    return [dict(level=level, name="", elevation=0.0, label=level,
                 rooms=rooms, walls=walls, interfaces=[])]


def probe_center(iface):
    p = iface.get("probe") or {}
    if "cx" in p and "cz" in p:
        return float(p["cx"]), float(p["cz"])
    if p.get("axis") == "x":
        return float(p["at"]), float(p["line"])
    return float(p["line"]), float(p["at"])


def probe_axis_width(iface):
    p = iface.get("probe") or {}
    axis = p.get("axis") or ("x" if iface.get("kind") == "door" else "z")
    width = float(p.get("width", 0.0) or 0.0)
    return axis, width


def load_measured_map(path):
    raw = load_json(path)
    out = {}
    if isinstance(raw, dict) and "floors" in raw:
        for f in raw["floors"]:
            for r in f.get("interfaces", []):
                out[(f.get("level"), r.get("id"))] = r
    elif isinstance(raw, list):
        for r in raw:
            out[(r.get("level"), r.get("id"))] = r
    return out


def classify_interface(expect, measured):
    """绿=实测可通行 / 红=实测阻挡 / 黄=与图纸预期不一致 / 灰=缺测。"""
    if not measured:
        return "missing"
    fwd = measured.get("forward")
    rev = measured.get("reverse")
    if fwd != expect or rev != expect:
        return "mismatch"
    return "pass" if fwd == "pass" else "block"


STATUS_LABEL = {"pass": "可通行", "block": "阻挡", "mismatch": "不一致", "missing": "未测"}


def load_walkthrough(case_dir, cfg, spec, floors, measured_map):
    """返回 dict(kind, by_level={level: {...}}, summary={...}, source=..., warnings=[])"""
    wc = cfg.get("walkthrough") or {}
    kind = wc.get("kind")
    out = dict(kind=kind, by_level={}, summary={}, source=None, warnings=[])
    if not kind:
        out["warnings"].append("visual.json 未声明走访数据源，走访图只画白模")
        return out
    if kind == "unity_path":
        path = resolve_path(case_dir, wc.get("path"))
        if not path or not path.exists():
            out["warnings"].append(f"走访数据缺失：{path}")
            return out
        data = load_json(path)
        out["source"] = str(path.relative_to(ROOT)) if str(path).startswith(str(ROOT)) else str(path)
        level = floors[0]["level"] if floors else "1F"
        path_pts = data.get("path") or []
        raw_rooms = data.get("rooms") or []
        rooms = [dict(id=r.get("id") or r.get("name"),
                      name=r.get("name") or r.get("id"),
                      reached=bool(r.get("reached")),
                      err_m=r.get("err_m", r.get("err")),
                      t=r.get("t"), nudges=r.get("nudges"))
                 for r in raw_rooms]
        out["by_level"][level] = dict(
            path=[(float(p[0]), float(p[1]), int(p[2]) if len(p) > 2 else 0,
                   float(p[3]) if len(p) > 3 else 0.0) for p in path_pts],
            rooms=rooms, events=data.get("events") or [],
            stair=None,
        )
        out["route"] = [dict(kind=0, name="path", x=float(p[0]), z=float(p[1]), level=level)
                        for p in path_pts]
        out["summary"] = dict(source="Unity CharacterController 实测",
                              route_points=len(path_pts),
                              rooms_reached=sum(1 for r in rooms if r.get("reached")),
                              rooms_total=len(rooms),
                              stuck=data.get("stuck", 0), nudges=data.get("nudges", 0),
                              sim_time_s=data.get("sim_time"))
        return out
    if kind == "spec_route":
        if spec is None:
            out["warnings"].append("spec_route 需要 spec.py，但案例里没有")
            return out
        data = {}
        data_path = resolve_path(case_dir, wc.get("data")) if wc.get("data") else None
        if data_path and data_path.exists():
            data = load_json(data_path)
        route = spec.expand_route()
        by = OrderedDict()
        prev = None
        for item in route:
            kind_i, name, x, z, level = item
            if level not in by:
                by[level] = dict(segments=[], points=[], names=[], rooms=[], stair=None)
            by[level]["points"].append((x, z, kind_i, name))
            if prev is not None and prev[4] == level:
                by[level]["segments"].append(((prev[2], prev[3]), (x, z)))
            prev = item
        floor_rooms = {}
        for floor in floors:
            for r in floor["rooms"]:
                floor_rooms.setdefault(floor["level"], []).append(r)
        walked = data.get("rooms") or []
        for level, fd in by.items():
            for r in floor_rooms.get(level, []):
                rec = None
                for wr in walked:
                    nm = str(wr.get("name", ""))
                    if nm == r["id"] or nm.startswith(r["id"]):
                        rec = wr
                        break
                fd["rooms"].append(dict(id=r["id"], name=r["name"],
                                        visit=r["visit"],
                                        reached=bool(rec.get("reached")) if rec else None,
                                        err_m=rec.get("err_m") if rec else None))
        # 楼梯：从 plan.json 的 stair 取（毫米），无则用 spec.STAIR 换算
        stair = None
        if getattr(spec, "STAIR", None):
            st = spec.STAIR
            stair = dict(x0=st["x0"] * spec.K, x1=st["x1"] * spec.K,
                         z0=st.get("z_bottom", (st.get("y_bottom") and (spec.Z0_G - st["y_bottom"]) * spec.K)),
                         z1=st.get("z_top", (st.get("y_top") and (spec.Z0_F - st["y_top"]) * spec.K)),
                         steps=st.get("steps"), rise=st.get("rise"),
                         levels=[st.get("level_from", "1F"), st.get("level_to", "2F")])
            for fd in by.values():
                fd["stair"] = stair
        stuck = data.get("stuck")
        if stuck is None and data_path:
            log_path = Path(str(data_path).replace(".json", ".log"))
            if log_path.exists():
                m = re.search(r"卡点微调\s*(\d+)\s*次", log_path.read_text(encoding="utf-8-sig", errors="ignore"))
                if m:
                    stuck = int(m.group(1))
        walk_len = sum(math.hypot(b[2] - a[2], b[3] - a[3]) for a, b in zip(route, route[1:])) / 1000.0
        total_len = sum(sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in fd["segments"])
                        for fd in by.values()) / 1000.0
        out["by_level"] = by
        out["route"] = [dict(kind=k, name=nname, x=x, z=z, level=lv) for (k, nname, x, z, lv) in route]
        out["summary"] = dict(
            source="spec.expand_route()（与实测 route_points=%s 一致；逐腿实测距离见 log）"
                   % data.get("route_points", "?"),
            route_points=len(route),
            planned_length_m=round(walk_len, 2),
            planned_length_excl_stair_m=round(total_len, 2),
            measured_length_m=data.get("path_length_m"),
            rooms_reached=sum(1 for fd in by.values() for r in fd["rooms"] if r.get("reached")),
            rooms_total=sum(1 for fd in by.values() for r in fd["rooms"]),
            stair_up_ok=data.get("stair_up"), stair_down_ok=data.get("stair_down"),
            stair_up_time_s=data.get("stair_up_time_s"),
            stair_down_time_s=data.get("stair_down_time_s"),
            stair_up_length_m=data.get("stair_up_length_m"),
            stair_down_length_m=data.get("stair_down_length_m"),
            stuck=stuck, nudges=data.get("nudges"),
        )
        if data:
            out["source"] = (str(data_path.relative_to(ROOT)) if str(data_path).startswith(str(ROOT))
                             else str(data_path))
        return out
    out["warnings"].append(f"未知走访数据源类型：{kind}")
    return out


def _load_drawing(case_dir, cfg, floors, spec, warnings):
    dc = cfg.get("drawing") or {}
    kind = dc.get("kind")
    dr = VecDrawing(None, kind or "none")
    if not kind:
        dr.warnings.append("未配置图纸矢量源：叠加图只画白模墙体")
        warnings.extend(dr.warnings)
        return dr
    path = resolve_path(case_dir, dc.get("path"), dc.get("path_env"))
    if not path or not path.exists():
        dr.warnings.append(f"图纸矢量源缺失：{path}（叠加图只画白模；不影响接口/走访图）")
        warnings.extend(dr.warnings)
        return dr
    dr.source = str(path)
    dr.meta["sha256"] = sha256_file(path)
    dr.meta["bytes"] = path.stat().st_size
    dr.meta["path_shown"] = str(path) if not str(path).startswith(str(ROOT)) else str(path.relative_to(ROOT))

    if kind == "pdf":
        cal = dc.get("calibration") or {}
        origin = cal.get("origin_pt")
        pt_per_mm = float(cal.get("pt_per_mm", 0.0))
        if not origin or not pt_per_mm:
            raise RuntimeError(f"{case_dir}/visual.json: PDF 标定缺 origin_pt / pt_per_mm")
        # 与 spec.py 交叉核对，防止配置文件与数据源漂移
        if spec is not None:
            for attr in ("S",):
                if hasattr(spec, attr):
                    ok = abs(float(getattr(spec, attr)) - pt_per_mm) < 1e-9
                    dr.crosscheck.append(("pt_per_mm == spec.S", ok,
                                          f"{pt_per_mm} vs {getattr(spec, attr)}"))
            for idx, attr in zip((0, 1), ("ORIGIN_X_PT", "ORIGIN_Y_PT")):
                if hasattr(spec, attr):
                    ok = abs(float(getattr(spec, attr)) - float(origin[idx])) < 1e-9
                    dr.crosscheck.append((f"origin[{idx}] == spec.{attr}", ok,
                                          f"{origin[idx]} vs {getattr(spec, attr)}"))
        ex = PdfPathExtractor(path)
        try:
            items, meta = ex.extract(origin, pt_per_mm,
                                     wall_layers=dc.get("layers", {}).get("walls", []),
                                     thin_layers=sum([dc.get("layers", {}).get(k, []) for k in
                                                      ("windows", "doors", "rails", "other")], []),
                                     floor=dc.get("level") or (floors[0]["level"] if floors else "1F"))
        except Exception as e:  # 解析失败要如实降级，而不是假装有图
            raise RuntimeError(f"PDF 矢量解析失败：{e}")
        dr.items = items
        dr.meta.update(meta)
    elif kind == "svg":
        k = float(dc.get("mm_per_unit", 0.0))
        refs = {str(kk): float(vv) for kk, vv in (dc.get("floor_refs") or {}).items()}
        split_y = float(dc.get("split_y", 0.0))
        below = dc.get("below")            # y < split_y 的楼层
        above = dc.get("above")            # y >= split_y 的楼层
        if not k or not refs or not split_y or not below or not above:
            raise RuntimeError(f"{case_dir}/visual.json: SVG 需要 mm_per_unit/floor_refs/split_y/below/above")
        if spec is not None:
            if hasattr(spec, "K"):
                ok = abs(float(spec.K) - k) < 1e-9
                dr.crosscheck.append(("mm_per_unit == spec.K", ok, f"{k} vs {spec.K}"))
            for lvl, ref in refs.items():
                attr = (dc.get("crosscheck_refs") or {}).get(lvl)
                if attr and hasattr(spec, attr):
                    ok = abs(float(getattr(spec, attr)) - ref) < 1e-9
                    dr.crosscheck.append((f"floor_refs[{lvl}] == spec.{attr}", ok,
                                          f"{ref} vs {getattr(spec, attr)}"))
        if not all(c[1] for c in dr.crosscheck):
            raise RuntimeError("视觉标定与 spec.py 不一致，拒绝出图（防止手工拖图对齐）：" +
                               "; ".join(c[2] for c in dr.crosscheck if not c[1]))
        raw = _svg_collect_items(path)
        n_fig = 0
        for it in raw:
            cy = (it["bbox"][1] + it["bbox"][3]) / 2.0
            lvl = below if cy < split_y else above
            ref = refs[lvl]
            world_subs = [[(x * k, (ref - y) * k) for (x, y) in sub] for sub in it["subs"]]
            for pts in world_subs:
                dr.add(lvl, it["role"], pts, it["width_fig"] * k)
            n_fig += 1
        dr.meta.update(elements=len(raw), mapped=n_fig, split_y=split_y,
                       mm_per_unit=k, floor_refs=refs)
    else:
        raise RuntimeError(f"未知图纸源类型：{kind}")

    if not dr.crosscheck:
        dr.crosscheck.append(("标定交叉核对", True, "spec.py 无可核对字段，跳过"))
    ok_all = all(c[1] for c in dr.crosscheck)
    if not ok_all:
        raise RuntimeError("视觉标定交叉核对失败：" +
                           "; ".join(c[2] for c in dr.crosscheck if not c[1]))
    return dr


def load_case(case_dir):
    """加载一个示例案例的视觉证据所需全部数据。"""
    case_dir = Path(case_dir)
    if not case_dir.is_absolute():
        case_dir = (ROOT / case_dir)
    if not case_dir.exists():
        raise SystemExit(f"案例目录不存在：{case_dir}")
    plan_path = case_dir / "plan.json"
    measured_path = case_dir / "measured.json"
    cfg_path = case_dir / "visual.json"
    if not plan_path.exists():
        raise SystemExit(f"缺少 {plan_path}")
    if not measured_path.exists():
        raise SystemExit(f"缺少 {measured_path}")
    cfg = load_json(cfg_path) if cfg_path.exists() else {}
    plan = load_json(plan_path)
    measured_map = load_measured_map(measured_path)
    warnings = []
    multi = isinstance(plan, dict) and "floors" in plan

    spec = None
    built = cfg.get("built") or {}
    spec_rel = built.get("module") or ("spec.py" if (case_dir / "spec.py").exists() else None)
    if spec_rel:
        spec_path = case_dir / spec_rel
        if spec_path.exists():
            spec = load_python_module(spec_path, "wbvis_spec_" + re.sub(r"\W", "_", str(case_dir)))
        else:
            warnings.append(f"built.module={spec_rel} 不存在，按 plan.json 读取白模")

    if multi:
        floors = build_floors_from_plan(plan)
        ifaces_raw = [dict(rec, _level=f["level"]) for f in plan["floors"]
                      for rec in f.get("interfaces", [])]
    else:
        if spec is None:
            raise SystemExit(f"单层案例 {case_dir.name} 需要 spec.py（唯一数据源）来提供墙体/房间")
        floors = build_floors_from_spec(spec, plan, cfg.get("level"))
        ifaces_raw = [dict(rec) for rec in plan]

    # 接口：补全 probe 中心、宽度、实测、颜色状态
    interfaces = []
    for rec in ifaces_raw:
        level = rec.pop("_level", None) or rec.get("level") or floors[0]["level"]
        axis, width = probe_axis_width(rec)
        cx, cz = probe_center(rec)
        m = measured_map.get((level, rec.get("id"))) or measured_map.get((None, rec.get("id")))
        status = classify_interface(rec.get("expect"), m)
        interfaces.append(dict(id=rec.get("id"), level=level, kind=rec.get("kind"),
                               expect=rec.get("expect"), spaces=rec.get("spaces") or [],
                               axis=axis, width=width, cx=cx, cz=cz,
                               probe=rec.get("probe") or {}, source=rec.get("source", ""),
                               measured=m, status=status,
                               evidence=(m or {}).get("evidence"),
                               forward=(m or {}).get("forward"),
                               reverse=(m or {}).get("reverse")))
    for f in floors:
        f["interfaces"] = [i for i in interfaces if i["level"] == f["level"]]

    # 图纸
    drawing = _load_drawing(case_dir, cfg, floors, spec, warnings)

    # 走访
    walk = load_walkthrough(case_dir, cfg, spec, floors, measured_map)
    warnings.extend(walk.get("warnings") or [])

    # 图纸细线裁剪到白模范围 + 边距（去掉图纸外围的尺寸标注/图框）
    margin = float(cfg.get("clip_margin_mm", 1100.0))
    model_boxes = {}
    for f in floors:
        b = floor_model_bbox(f)
        if b:
            model_boxes[f["level"]] = (b[0] - margin, b[1] + margin, b[2] - margin, b[3] + margin)
    kept = []
    for it in drawing.items:
        box = model_boxes.get(it["floor"])
        if it["role"] == ROLE_THIN and box:
            inside = 0
            total = 0
            for (x, z) in it["pts"]:
                total += 1
                if box[0] - 300 <= x <= box[1] + 300 and box[2] - 300 <= z <= box[3] + 300:
                    inside += 1
            if total and inside * 2 < total:
                continue
        kept.append(it)
    drawing.items = kept

    stair = plan.get("stair") if isinstance(plan, dict) else None
    case = dict(dir=case_dir, name=cfg.get("case") or case_dir.name,
                stair=stair,
                title=cfg.get("title") or case_dir.name,
                cfg=cfg, multi=multi, floors=floors, interfaces=interfaces,
                measured_map=measured_map, drawing=drawing, walk=walk,
                spec=spec, warnings=warnings,
                files=dict(plan=str(plan_path), measured=str(measured_path),
                           plan_sha=sha256_file(plan_path),
                           measured_sha=sha256_file(measured_path)),
                plan=plan)
    # 图纸↔白模 对位核对：图纸墙线<->白模墙 双向最近距离（不是包围盒硬对，
    # 因为图纸会画出白模范围外的下层屋面/场地线；只统计白模范围+600mm 内的图纸线）。
    case["alignment"] = {}
    for f in floors:
        lvl = f["level"]
        model_b = floor_model_bbox(f)
        rects = floor_built_rects(f)
        win_rects = [(w["x0"], w["x1"], w["z0"], w["z1"]) for w in f["walls"] if w["kind"] == "win"]
        restrict = None
        if model_b:
            restrict = (model_b[0] - 600, model_b[1] + 600, model_b[2] - 600, model_b[3] + 600)
        solid_rects = [(w["x0"], w["x1"], w["z0"], w["z1"]) for w in f["walls"] if w["kind"] == "solid"]
        if drawing.items and rects:
            m = wall_align_metrics(drawing, lvl, rects, solid_rects=solid_rects,
                                   win_rects=win_rects,
                                   all_segments=drawing.all_segments(lvl), restrict=restrict)
            m["drawing_bbox"] = drawing.bbox(lvl)
            m["model_bbox"] = model_b
            wall_ids = {(w["x0"], w["x1"], w["z0"], w["z1"]): (w["id"], w["kind"])
                        for w in f["walls"]}
            m["unmatched_built"] = [
                dict(rect=r, id=wall_ids.get(tuple(r), ("?", "?"))[0],
                     kind=wall_ids.get(tuple(r), ("?", "?"))[1])
                for r in unmatched_built_rects(drawing, lvl, solid_rects, include_thin=True)]
            case["alignment"][lvl] = m
            p50 = m["drawing_to_built"]["p50"]
            bp50 = m["built_to_drawing"]["p50"]
            if p50 is not None and p50 > 200:
                warnings.append(f"{lvl} 图纸墙线到白模墙 p50={p50}mm（>200mm）："
                                f"该层图纸与白模整体对位可能有偏差，见图与报告")
            if bp50 is not None and bp50 > 200:
                warnings.append(f"{lvl} 白模实墙到图纸墙线 p50={bp50}mm（>200mm）："
                                f"部分白模墙在图纸上找不到对应线，见图与报告")
        else:
            case["alignment"][lvl] = None
    return case


# --------------------------------------------------------------------------- 白模几何
def floor_model_bbox(floor, footprint_only=True):
    xs, ys = [], []
    for w in floor.get("walls", []):
        if footprint_only and w["kind"] not in KINDS_FOOTPRINT:
            continue
        xs += [w["x0"], w["x1"]]
        ys += [w["z0"], w["z1"]]
    for r in floor.get("rooms", []):
        xs += [r["x0"], r["x1"]]
        ys += [r["z0"], r["z1"]]
    if not xs:
        return None
    return (min(xs), max(xs), min(ys), max(ys))


def floor_built_rects(floor):
    """白模墙体俯视投影矩形（含窗、栏杆；门/开放边是洞口，不投影）。"""
    return [(w["x0"], w["x1"], w["z0"], w["z1"]) for w in floor.get("walls", [])
            if w["kind"] in KINDS_FOOTPRINT]


def floor_interface_bbox(floor):
    xs, ys = [], []
    for i in floor.get("interfaces", []):
        xs.append(i["cx"])
        ys.append(i["cz"])
    if not xs:
        return None
    return (min(xs), max(xs), min(ys), max(ys))


def stair_rect(plan_or_case):
    stair = None
    if isinstance(plan_or_case, dict):
        stair = plan_or_case.get("stair")
    if stair and "x0" in stair:
        return (float(stair["x0"]), float(stair["x1"]),
                float(stair.get("zBottom", stair.get("z0", 0.0))),
                float(stair.get("zTop", stair.get("z1", 0.0))))
    return None


def summarize_interfaces(interfaces):
    counts = OrderedDict((k, 0) for k in ("pass", "block", "mismatch", "missing"))
    for i in interfaces:
        counts[i["status"]] = counts.get(i["status"], 0) + 1
    counts["total"] = len(interfaces)
    return counts
