#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""解释器引导：本案例出图/校验需要 Pillow，而 macOS 自带 python3 默认没有。

做法：当前解释器 import 不到 PIL 时，按候选清单找一个**带 Pillow 的 python**，
用 os.execv 原地重跑同一命令（对用户仍是一条命令）。找不到就打印安装提示退出。

候选顺序：
  1. 环境变量 CASE_PYTHON / DSH_PYTHON
  2. 本机已有的 python3.x（/opt/homebrew、/usr/local、/Library/Frameworks）
  3. DSH 运行时自带 python（~/.dsh/dsh-runtimes/*/dependencies/python/bin/python3）
"""
import glob
import os
import subprocess
import sys

REQUIRED = "PIL"


def _has_pillow(python):
    try:
        p = subprocess.run([python, "-c", "import PIL"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=20)
        return p.returncode == 0
    except Exception:
        return False


def _candidates():
    out = []
    for env in ("CASE_PYTHON", "DSH_PYTHON"):
        v = os.environ.get(env)
        if v:
            out.append(v)
    out += sorted(glob.glob(os.path.expanduser("~/.dsh/dsh-runtimes/*/dependencies/python/bin/python3")))
    out += ["/opt/homebrew/bin/python3.13", "/opt/homebrew/bin/python3.12", "/opt/homebrew/bin/python3",
            "/usr/local/bin/python3.13", "/usr/local/bin/python3.12", "/usr/local/bin/python3",
            "/opt/homebrew/opt/python@3.12/bin/python3.12", "/opt/homebrew/opt/python@3.13/bin/python3.13"]
    out += sorted(glob.glob("/Library/Frameworks/Python.framework/Versions/*/bin/python3"), reverse=True)
    out += ["/usr/bin/python3", sys.executable]
    seen, uniq = set(), []
    for p in out:
        if not p or p in seen:
            continue
        seen.add(p)
        if os.path.isfile(p) and os.access(p, os.X_OK):
            uniq.append(p)
    return uniq


def ensure_pillow():
    try:
        import PIL  # noqa: F401
        return
    except Exception:
        pass
    me = os.path.realpath(sys.executable)
    for cand in _candidates():
        if os.path.realpath(cand) == me:
            continue
        if _has_pillow(cand):
            sys.stderr.write("[bootstrap] 当前解释器没有 Pillow，改用 %s 重跑\n" % cand)
            try:
                os.execv(cand, [cand] + sys.argv)
            except OSError:
                continue
    sys.stderr.write(
        "[bootstrap] 找不到带 Pillow 的 Python。请先安装（二选一）：\n"
        "  /usr/bin/python3 -m pip install --user pillow\n"
        "  brew install python3 && python3 -m pip install pillow\n"
        "或设置环境变量 CASE_PYTHON 指向一个带 Pillow 的 python3。\n")
    raise SystemExit(3)
