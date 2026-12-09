#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跨平台探测 Unity 编辑器与 Mono 工具链（纯标准库，Windows / macOS / Linux）。

用法：
    python scripts/unity_env.py            # 人类可读：平台 / 编辑器 / 版本 / mono 目录
    python scripts/unity_env.py --json     # 机器可读，供其它脚本 import 或调用
    python scripts/unity_env.py --editor   # 只输出编辑器路径
    python scripts/unity_env.py --mono     # 只输出 mcs / mono 所在目录
    python scripts/unity_env.py --mcs      # 只输出 mcs（Windows 为 mcs.bat）完整路径
    python scripts/unity_env.py --mono-exe # 只输出 mono（Windows 为 mono.exe）完整路径

探测顺序：
    1. 环境变量 UNITY_EDITOR_PATH（可直接指向可执行文件、Unity.app、版本目录或安装根）
       环境变量 UNITY_HUB_EDITORS（Hub 的 Editor 目录，多个用 os.pathsep 分隔）
    2. Unity Hub 配置（Windows）：
         %APPDATA%\\UnityHub\\editors-v2.json
         %APPDATA%\\UnityHub\\secondaryInstallPath.json
       文件不存在或格式不认识时静默跳过。
    3. 各平台常见位置：
         macOS   /Applications/Unity/Hub/Editor/*/Unity.app/Contents/MacOS/Unity
         Windows C:\\Program Files\\Unity\\Hub\\Editor\\*\\Editor\\Unity.exe
                 %LOCALAPPDATA%\\Programs\\Unity\\Hub\\Editor
                 X:\\Unity\\Hub\\Editor、X:\\<任意目录>\\Unity\\Hub\\Editor
                 X:\\unity*\\<版本>\\Editor（例如 D:\\unity-\\<版本>\\Editor）
         Linux   ~/Unity/Hub/Editor/*/Editor/Unity
       有多个版本时选版本号最高的一个（版本串按数字比较，不写死具体版本）。
    4. Windows 注册表（只读，失败不报错）：
         HKCU\\Software\\Unity Technologies\\Installer
         HKLM\\SOFTWARE\\Unity Technologies\\Unity Editor *
    5. 找不到退出码 1，会列出扫过的路径，并打印如何手动指定。

作为库使用：
    import unity_env
    info = unity_env.find_unity()      # dict 或 None
    mono = unity_env.find_mono()       # dict 或 None

退出码：0 = 找到；1 = 没找到 / 参数错误。
"""

import argparse
import glob
import json
import os
import platform
import re
import sys

IS_WINDOWS = os.name == "nt"
IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")

PLATFORM_LABEL = "Windows" if IS_WINDOWS else ("macOS" if IS_MAC else ("Linux" if IS_LINUX else platform.system()))

MCS_NAME = "mcs.bat" if IS_WINDOWS else "mcs"
MONO_NAME = "mono.exe" if IS_WINDOWS else "mono"

# 本次探测实际看过的位置（环境变量、Hub 配置、常见目录、注册表项）。
# 找不到 Unity 时原样打印出来，方便用户判断是「没装」还是「装在别处」。
_SCANNED = []


def _reset_scanned():
    del _SCANNED[:]


def _add_scanned(item):
    item = str(item or "").strip()
    if item and item not in _SCANNED:
        _SCANNED.append(item)


def scanned_paths():
    """返回本次探测扫过的位置（去重、保留顺序）。"""
    return list(_SCANNED)


# --------------------------------------------------------------------------- 基础工具

def _expand(value):
    """展开 ~ 与环境变量，返回绝对路径（不解析符号链接）。"""
    return os.path.abspath(os.path.expanduser(os.path.expandvars(str(value))))


def _is_file(path):
    try:
        return os.path.isfile(path)
    except OSError:
        return False


def _is_dir(path):
    try:
        return os.path.isdir(path)
    except OSError:
        return False


def _hub_config_files():
    """Windows 上 Unity Hub 的编辑器清单 / 自定义安装根配置。"""
    if not IS_WINDOWS:
        return []
    appdata = os.environ.get("APPDATA", "").strip()
    if not appdata:
        appdata = os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
    hub = os.path.join(appdata, "UnityHub")
    return [
        os.path.join(hub, "editors-v2.json"),
        os.path.join(hub, "secondaryInstallPath.json"),
    ]


def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            return json.load(handle)
    except (OSError, ValueError, UnicodeError):
        return None


def _json_paths(data, depth=0):
    """从 Hub 配置里尽量宽松地收集路径字符串（字符串 / 数组 / 常见键）。"""
    out = []

    def walk(value, level):
        if level > 4:
            return
        if isinstance(value, str):
            value = value.strip()
            if value:
                out.append(value)
        elif isinstance(value, list):
            for item in value:
                walk(item, level + 1)
        elif isinstance(value, dict):
            for key in ("location", "path", "installPath", "secondaryInstallPath",
                        "editor", "root", "value"):
                if key in value:
                    walk(value[key], level + 1)

    walk(data, depth)
    return out


def _from_hub_config():
    """读 Unity Hub 的配置，返回找到的最高版本编辑器（或 None）。"""
    editors = []
    for config in _hub_config_files():
        _add_scanned(config)
        data = _read_json(config)
        if data is None:
            continue
        for value in _json_paths(data):
            _add_scanned("hub-config：%s" % value)
            editor = editor_from_install_root(value)
            if editor:
                editors.append(editor)
    if not editors:
        return None
    best = sorted(editors, key=lambda path: (version_key(path), path))[-1]
    return {"editor": best, "source": "hub-config"}


def _registry_values():
    """Windows 注册表里的 Unity 安装位置；任何异常都静默忽略。"""
    if not IS_WINDOWS:
        return []
    try:
        import winreg
    except Exception:
        return []

    out = []

    def read_values(key):
        for name in ("Location", "InstallLocation", "Path", ""):
            try:
                value, _kind = winreg.QueryValueEx(key, name)
            except OSError:
                continue
            if isinstance(value, str) and value.strip():
                out.append(value.strip())

    def read_children(hive, subkey, prefix, view, hive_label):
        _add_scanned("%s\\%s" % (hive_label, subkey))
        try:
            root = winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ | view)
        except OSError:
            return
        try:
            read_values(root)
            index = 0
            while True:
                try:
                    name = winreg.EnumKey(root, index)
                except OSError:
                    break
                index += 1
                if prefix and not name.startswith(prefix):
                    continue
                try:
                    child = winreg.OpenKey(hive, subkey + "\\" + name, 0, winreg.KEY_READ | view)
                except OSError:
                    continue
                try:
                    read_values(child)
                finally:
                    winreg.CloseKey(child)
        finally:
            winreg.CloseKey(root)

    views = [0]
    for flag in ("KEY_WOW64_64KEY", "KEY_WOW64_32KEY"):
        value = getattr(winreg, flag, 0)
        if value and value not in views:
            views.append(value)
    for view in views:
        read_children(winreg.HKEY_CURRENT_USER,
                      r"Software\Unity Technologies\Installer", "", view, "HKCU")
        read_children(winreg.HKEY_LOCAL_MACHINE,
                      r"SOFTWARE\Unity Technologies", "Unity Editor", view, "HKLM")
    return out


def _from_registry():
    """从 Windows 注册表推断编辑器路径（可选，失败不报错）。"""
    editors = []
    for value in _registry_values():
        _add_scanned("registry：%s" % value)
        editor = editor_from_install_root(value)
        if editor:
            editors.append(editor)
    if not editors:
        return None
    best = sorted(editors, key=lambda path: (version_key(path), path))[-1]
    return {"editor": best, "source": "registry"}


def version_key(text):
    """把 <年份>.<次版本>.<补丁>f<n> 之类版本串变成可排序 key；取路径里最后一个版本号。"""
    matches = re.findall(r"(\d{4})\.(\d+)(?:\.(\d+))?([a-z]\d+(?:c\d+)?)?", str(text), re.I)
    if not matches:
        return (0, 0, 0, 0, "")
    year, minor, patch, suffix = matches[-1]
    return (int(year), int(minor), int(patch or 0), 0, suffix or "")


def version_of(editor_path):
    """从编辑器路径推断 Unity 版本；推断不出返回 None。"""
    m = re.search(r"(\d{4}\.\d+\.\d+[a-z]\d+(?:c\d+)?)", str(editor_path), re.I)
    if m:
        return m.group(1)
    m = re.search(r"(\d{4}\.\d+\.\d+)", str(editor_path))
    return m.group(1) if m else None


# --------------------------------------------------------------------------- 路径规范化

def editor_from_install_root(root):
    """把 Hub 版本目录 / 安装根 / Unity.app 规范化成编辑器可执行文件路径。"""
    root = _expand(root)
    if _is_file(root):
        return root

    if IS_MAC:
        # 直接传 Unity.app
        if root.endswith(".app"):
            cand = os.path.join(root, "Contents", "MacOS", "Unity")
            if _is_file(cand):
                return cand
        # 版本目录：.../<版本>
        cand = os.path.join(root, "Unity.app", "Contents", "MacOS", "Unity")
        if _is_file(cand):
            return cand
        # 安装根：.../Unity/Hub/Editor
        hits = glob.glob(os.path.join(root, "*", "Unity.app", "Contents", "MacOS", "Unity"))
        if hits:
            return sorted(hits, key=lambda p: (version_key(os.path.dirname(os.path.dirname(os.path.dirname(p)))), p))[-1]
    else:
        exe = "Unity.exe" if IS_WINDOWS else "Unity"
        # 版本目录：.../<版本>/Editor/Unity(.exe) 或 .../Editor/Unity
        cand = os.path.join(root, "Editor", exe)
        if _is_file(cand):
            return cand
        cand = os.path.join(root, exe)
        if _is_file(cand):
            return cand
        # 安装根：.../Unity/Hub/Editor
        hits = glob.glob(os.path.join(root, "*", "Editor", exe))
        if hits:
            return sorted(hits, key=lambda p: (version_key(os.path.dirname(os.path.dirname(p))), p))[-1]

    # 兜底：把 root 当祖先目录，向下找一层（不无限递归）
    patterns = []
    if IS_MAC:
        patterns.append(os.path.join(root, "*", "*", "Unity.app", "Contents", "MacOS", "Unity"))
    else:
        exe = "Unity.exe" if IS_WINDOWS else "Unity"
        patterns.append(os.path.join(root, "*", "*", "Editor", exe))
    for pat in patterns:
        hits = glob.glob(pat)
        if hits:
            return sorted(hits, key=lambda p: (version_key(p), p))[-1]
    return None


def _hub_roots():
    """返回常见的 Hub Editor 根目录。"""
    roots = []
    if IS_MAC:
        roots += [
            "/Applications/Unity/Hub/Editor",
            os.path.expanduser("~/Applications/Unity/Hub/Editor"),
        ]
    elif IS_WINDOWS:
        for env in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
            base = os.environ.get(env)
            if base:
                roots.append(os.path.join(base, "Unity", "Hub", "Editor"))
        local = os.environ.get("LOCALAPPDATA")
        if local:
            roots.append(os.path.join(local, "Programs", "Unity", "Hub", "Editor"))
        roots += [
            r"C:\Program Files\Unity\Hub\Editor",
            r"D:\Unity\Hub\Editor",
            r"D:\Program Files\Unity\Hub\Editor",
        ]
        for drive in _windows_drives():
            roots.append(os.path.join(drive, "Unity", "Hub", "Editor"))
    else:
        roots += [
            os.path.expanduser("~/Unity/Hub/Editor"),
            "/opt/Unity/Hub/Editor",
            "/opt/unity/Hub/Editor",
            os.path.expanduser("~/.local/share/Unity/Hub/Editor"),
        ]
    # 去重且保序
    out, seen = [], set()
    for r in roots:
        key = os.path.normcase(os.path.abspath(r))
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


def _windows_drives():
    """Windows 常见盘符根（C: 到 Z:）。测试里可替换成临时目录。"""
    return ["%s:\\" % chr(code) for code in range(ord("C"), ord("Z") + 1)]


def _list_subdirs(path):
    """列出一层子目录；没有权限 / 不存在时返回空表，不抛异常。"""
    out = []
    try:
        with os.scandir(path) as entries:
            for entry in entries:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        out.append(entry.path)
                except OSError:
                    continue
    except OSError:
        pass
    return out


def _dirs_named_unity(parent):
    """名字里含 unity 的子目录（不区分大小写，兼容 unity- / Unity2022 等）。"""
    return [
        path for path in _list_subdirs(parent)
        if "unity" in os.path.basename(path).casefold()
    ]


def _windows_candidate_dirs():
    """扫描各盘符下的非标准 Unity 安装目录。

    覆盖：
        X:\\Unity\\Hub\\Editor
        X:\\<任意目录>\\Unity\\Hub\\Editor
        X:\\unity*\\<版本>\\Editor
        X:\\<任意目录>\\unity*\\<版本>\\Editor
    只向下看两层，不做全盘递归。
    """
    found = []
    for drive in _windows_drives():
        base = drive if drive[-1:] in ("\\", "/") else drive + os.sep
        if not _is_dir(base):
            continue
        _add_scanned(base)

        # 盘符根下的标准 Hub 目录
        for rel in (("Unity", "Hub", "Editor"),
                    ("Program Files", "Unity", "Hub", "Editor"),
                    ("Program Files (x86)", "Unity", "Hub", "Editor")):
            candidate = os.path.join(base, *rel)
            if _is_dir(candidate):
                found.append(candidate)
                _add_scanned(candidate)

        # 盘符根下一层的任意目录 / unity* 目录
        for top in _list_subdirs(base):
            candidate = os.path.join(top, "Unity", "Hub", "Editor")
            if _is_dir(candidate):
                found.append(candidate)
                _add_scanned(candidate)

            if "unity" in os.path.basename(top).casefold():
                found.append(top)
                _add_scanned(top)

            # 再下一层：X:\\<任意目录>\\unity*\\<版本>\\Editor
            for child in _dirs_named_unity(top):
                found.append(child)
                _add_scanned(child)
    return found


def _from_windows_search():
    """从盘符扫描结果里选版本最高的编辑器。"""
    editors = []
    for candidate in _windows_candidate_dirs():
        editor = editor_from_install_root(candidate)
        if editor:
            editors.append(editor)
    if not editors:
        return None
    best = sorted(editors, key=lambda path: (version_key(path), path))[-1]
    return {"editor": best, "source": "windows-scan"}


def _from_hub_roots(roots, source):
    """在多个 Hub 根下找所有版本，返回版本最高的编辑器。"""
    hits = []
    for root in roots:
        _add_scanned(root)
        root = _expand(root)
        if not _is_dir(root):
            continue
        if IS_MAC:
            hits += glob.glob(os.path.join(root, "*", "Unity.app", "Contents", "MacOS", "Unity"))
        else:
            exe = "Unity.exe" if IS_WINDOWS else "Unity"
            hits += glob.glob(os.path.join(root, "*", "Editor", exe))
    hits = [h for h in hits if _is_file(h)]
    if not hits:
        return None
    hits.sort(key=lambda p: (version_key(p), p))
    return {"editor": hits[-1], "source": source}


# --------------------------------------------------------------------------- 公共 API

def find_unity():
    """返回 dict(editor, source) 或 None。

    source 取值：env:UNITY_EDITOR_PATH / env:UNITY_HUB_EDITORS /
    hub-config / common / registry。
    """
    _reset_scanned()

    value = os.environ.get("UNITY_EDITOR_PATH", "").strip()
    if value:
        _add_scanned("UNITY_EDITOR_PATH=%s" % value)
        editor = editor_from_install_root(value)
        if editor:
            return {"editor": editor, "source": "env:UNITY_EDITOR_PATH"}
        # 环境变量写错了要明确提示，而不是继续找别的、让用户误以为生效
        return {"editor": None, "source": "env:UNITY_EDITOR_PATH", "invalid": value}

    value = os.environ.get("UNITY_HUB_EDITORS", "").strip()
    if value:
        _add_scanned("UNITY_HUB_EDITORS=%s" % value)
        roots = [p for p in value.split(os.pathsep) if p.strip()]
        hit = _from_hub_roots(roots, "env:UNITY_HUB_EDITORS")
        if hit:
            return hit

    hit = _from_hub_config()
    if hit:
        return hit

    hit = _from_hub_roots(_hub_roots(), "common")
    if hit:
        return hit

    if IS_WINDOWS:
        hit = _from_windows_search()
        if hit:
            return hit

    hit = _from_registry()
    if hit:
        return hit
    return None


def install_root_for(editor):
    """从编辑器路径推出 Hub 版本安装根（macOS 是 Unity.app 的上一级）。"""
    if not editor:
        return None
    editor = _expand(editor)
    parts = editor.replace("\\", "/").split("/")
    for i in range(len(parts) - 1, -1, -1):
        if parts[i].endswith(".app"):
            return "/".join(parts[:i])
    return os.path.dirname(os.path.dirname(editor))


def mono_dir_for(editor):
    """由编辑器可执行文件推出 MonoBleedingEdge/bin。"""
    if not editor:
        return None
    editor = _expand(editor)
    if IS_MAC or ".app" in editor:
        # .../Unity.app/Contents/MacOS/Unity -> .../Unity.app/Contents/MonoBleedingEdge/bin
        parts = editor.replace("\\", "/").split("/")
        for i in range(len(parts) - 1, -1, -1):
            if parts[i].endswith(".app"):
                app = "/".join(parts[: i + 1])
                return os.path.join(app, "Contents", "MonoBleedingEdge", "bin")
    # Windows / Linux: <install>/Editor/Unity(.exe) -> <install>/Editor/Data/MonoBleedingEdge/bin
    editor_dir = os.path.dirname(editor)
    return os.path.join(editor_dir, "Data", "MonoBleedingEdge", "bin")


def find_mono():
    """返回 dict（editor/version/mono_dir/mcs/mono）或 None。"""
    hit = find_unity()
    if not hit:
        return None
    if hit.get("invalid"):
        return {"editor": None, "invalid": hit["invalid"], "source": hit.get("source")}
    if not hit.get("editor"):
        return None
    editor = hit["editor"]
    mono_dir = mono_dir_for(editor)
    if not mono_dir or not _is_dir(mono_dir):
        return {
            "editor": editor,
            "version": version_of(editor),
            "mono_dir": mono_dir,
            "mcs": None,
            "mono": None,
            "source": hit.get("source"),
            "missing": "mono-dir",
        }
    mcs = os.path.join(mono_dir, MCS_NAME)
    if not _is_file(mcs) and not IS_WINDOWS:
        alt = os.path.join(mono_dir, "mcs")
        if _is_file(alt):
            mcs = alt
    mono = os.path.join(mono_dir, MONO_NAME)
    if not _is_file(mono) and not IS_WINDOWS:
        alt = os.path.join(mono_dir, "mono")
        if _is_file(alt):
            mono = alt
    return {
        "editor": editor,
        "version": version_of(editor),
        "mono_dir": mono_dir,
        "mcs": mcs if _is_file(mcs) else None,
        "mono": mono if _is_file(mono) else None,
        "source": hit.get("source"),
    }


# --------------------------------------------------------------------------- 输出

def hint_text():
    if IS_WINDOWS:
        return (
            "设置 UNITY_EDITOR_PATH=<Unity.exe 完整路径> 后重跑，例如（Windows cmd）：\n"
            "  set UNITY_EDITOR_PATH=C:\\Program Files\\Unity\\Hub\\Editor\\<版本>\\Editor\\Unity.exe\n"
            "  python scripts\\unity_env.py\n"
            "也可以只设置 Hub 的 Editor 根目录：\n"
            "  set UNITY_HUB_EDITORS=C:\\Program Files\\Unity\\Hub\\Editor\n"
            "PowerShell：$env:UNITY_EDITOR_PATH = \"C:\\...\\Editor\\Unity.exe\"\n"
            "UNITY_EDITOR_PATH 也可以指向版本目录或 Unity 安装根目录。"
        )
    return (
        "设置 UNITY_EDITOR_PATH=<Unity 可执行文件完整路径> 后重跑，例如：\n"
        '  export UNITY_EDITOR_PATH="/Applications/Unity/Hub/Editor/<版本>/Unity.app/Contents/MacOS/Unity"\n'
        "  python3 scripts/unity_env.py\n"
        '也可以只设置 Hub 的 Editor 根目录：export UNITY_HUB_EDITORS="/Applications/Unity/Hub/Editor"\n'
        "UNITY_EDITOR_PATH 也可以指向 Unity.app、版本目录或 Unity 安装根目录。"
    )


def fail(message, as_json=False):
    scanned = scanned_paths()
    if as_json:
        payload = {
            "ok": False,
            "platform": PLATFORM_LABEL,
            "platform_id": sys.platform,
            "error": message,
            "scanned": scanned,
            "hint": hint_text(),
        }
        print(json.dumps(payload, ensure_ascii=False))
    print("未找到 Unity 编辑器：" + message, file=sys.stderr)
    print("", file=sys.stderr)
    if scanned:
        print("已扫描以下 %d 处位置：" % len(scanned), file=sys.stderr)
        for item in scanned:
            print("  - %s" % item, file=sys.stderr)
        print("", file=sys.stderr)
    print(hint_text(), file=sys.stderr)
    return 1


def payload_from(mono):
    found = bool(mono and mono.get("editor"))
    data = {
        "ok": found and bool(mono.get("mcs")) and bool(mono.get("mono")),
        "platform": PLATFORM_LABEL,
        "platform_id": sys.platform,
        "editor": mono.get("editor") if mono else None,
        "version": mono.get("version") if mono else None,
        "install_root": install_root_for(mono["editor"]) if found else None,
        "mono_dir": mono.get("mono_dir") if mono else None,
        "mcs": mono.get("mcs") if mono else None,
        "mono": mono.get("mono") if mono else None,
        "mcs_name": MCS_NAME,
        "mono_name": MONO_NAME,
        "source": mono.get("source") if mono else None,
    }
    if found and mono.get("missing"):
        data["error"] = "找到 Unity，但 MonoBleedingEdge/bin 不存在：%s" % mono.get("mono_dir")
    elif found and not data["ok"]:
        data["error"] = "找到 Unity，但 mono 目录下缺少 mcs / mono：%s" % mono.get("mono_dir")
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="探测 Unity 编辑器与 Mono 工具链（Windows / macOS / Linux）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    parser.add_argument("--editor", action="store_true", help="只输出编辑器路径")
    parser.add_argument("--mono", action="store_true", help="只输出 mcs / mono 所在目录")
    parser.add_argument("--mcs", action="store_true", help="只输出 mcs 完整路径")
    parser.add_argument("--mono-exe", action="store_true", help="只输出 mono 完整路径")
    parser.add_argument("--quiet", action="store_true", help="失败时不打印指引（--json 下仍然输出 JSON）")
    args = parser.parse_args(argv)

    exclusive = [args.editor, args.mono, args.mcs, args.mono_exe]
    if sum(1 for x in exclusive if x) > 1:
        parser.error("--editor / --mono / --mcs / --mono-exe 只能选一个")

    mono = find_mono()
    if mono and mono.get("invalid"):
        return fail("UNITY_EDITOR_PATH 指向的路径不可用：%s" % mono["invalid"], as_json=args.json)
    if not mono or not mono.get("editor"):
        return fail("没有在环境变量或常见安装位置找到 Unity。", as_json=args.json)
    if mono.get("missing") or not mono.get("mcs") or not mono.get("mono"):
        if args.json:
            print(json.dumps(payload_from(mono), ensure_ascii=False))
        print("找到 Unity 编辑器 %s" % mono["editor"], file=sys.stderr)
        print("但 Mono 工具链不可用：%s" % mono.get("mono_dir"), file=sys.stderr)
        print("", file=sys.stderr)
        print(hint_text(), file=sys.stderr)
        return 1

    if args.editor:
        print(mono["editor"])
    elif args.mono:
        print(mono["mono_dir"])
    elif args.mcs:
        print(mono["mcs"])
    elif args.mono_exe:
        print(mono["mono"])
    elif args.json:
        print(json.dumps(payload_from(mono), ensure_ascii=False))
    else:
        print("平台:      %s (%s)" % (PLATFORM_LABEL, sys.platform))
        print("Unity:     %s" % mono["editor"])
        print("版本:      %s" % (mono.get("version") or "未知（从路径推断不出）"))
        print("来源:      %s" % (mono.get("source") or "未知"))
        print("Mono 目录: %s" % mono["mono_dir"])
        print("mcs:       %s" % mono["mcs"])
        print("mono:      %s" % mono["mono"])
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(errors="replace")
            sys.stderr.reconfigure(errors="replace")
        except Exception:
            pass
    sys.exit(main())
