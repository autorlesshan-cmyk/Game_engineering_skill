#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跨平台探测 Unreal Engine 安装与 UnrealEditor-Cmd（纯标准库）。

用法：
    python scripts/ue_env.py                 # 人类可读：平台 / UE 根 / 版本 / UnrealEditor-Cmd
    python scripts/ue_env.py --json          # 机器可读
    python scripts/ue_env.py --editor        # 只输出 UnrealEditor-Cmd 路径
    python scripts/ue_env.py --root          # 只输出 UE 安装根目录
    python scripts/ue_env.py --version       # 只输出版本
    python scripts/ue_env.py --project "D:/项目/我的项目.uproject"

探测顺序（先命中先返回）：
    1. 环境变量 UE_ENGINE_ROOT / UE_ROOT（可指向 UE 安装根，或 Engine 目录）
       兼容旧变量 UE_BIN（直接指向 UnrealEditor-Cmd）
    2. 环境变量 UE_PROJECT（.uproject 路径）：读 EngineAssociation，再查注册表
         HKLM\\SOFTWARE\\EpicGames\\Unreal Engine\\<关联值> -> InstalledDirectory
         HKCU\\SOFTWARE\\Epic Games\\Unreal Engine\\Builds -> {GUID} -> 源码构建目录
         （兼容无空格的 EpicGames 写法；GUID 忽略大小写与花括号）
    3. 常见安装位置：
         macOS   /Users/Shared/Epic Games/UE_5.8
         Windows C:\\Program Files\\Epic Games\\UE_5.5
         Linux   ~/UnrealEngine-5.8、/opt/UnrealEngine
       有多个 UE_* 时，若工程给了版本号优先同版本，否则选版本号最高的一个。
    4. Windows：where UnrealEditor-Cmd（从 PATH 找）
       找不到退出码 1，并列出扫过的路径与两种手动指定方法。

路径处理：
    Windows 路径统一交给 pathlib（PureWindowsPath / Path），因此
    D:/a/b、D:\\a\\b、含空格与中文的路径都能识别，不做字符串拼接。

退出码：0 = 找到；1 = 没找到 / 参数错误。
"""

import argparse
import json
import os
import platform
import re
import subprocess
import sys
from pathlib import Path, PureWindowsPath

IS_WINDOWS = os.name == "nt"
IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")
HOST_PLATFORM_ID = "win32" if IS_WINDOWS else ("darwin" if IS_MAC else ("linux" if IS_LINUX else sys.platform))
PLATFORM_LABEL = "Windows" if IS_WINDOWS else ("macOS" if IS_MAC else ("Linux" if IS_LINUX else platform.system()))

# 常见安装位置里可能出现的 UE 版本目录
_VERSION_RE = re.compile(r"(?:UE[_-]?|UnrealEngine[-_ ]?)(\d+)\.(\d+)(?:\.(\d+))?", re.I)
_BARE_VERSION_RE = re.compile(r"(\d+)\.(\d+)(?:\.(\d+))?")
_ASSOCIATION_VERSION_RE = re.compile(r"^\d+\.\d+(?:\.\d+)?$")


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------
def _clean(value):
    """去掉首尾空白；如果整段被成对引号包住（set VAR="..."）也一并去掉。"""
    text = str(value).strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1].strip()
    return text


def _path_obj(value, platform_id=None):
    """按目标平台返回 pathlib 路径对象（不访问文件系统）。

    Windows 用 PureWindowsPath，这样在 macOS/Linux 上跑单元测试也能正确
    推导出 C:\\...\\Engine\\Binaries\\Win64\\UnrealEditor-Cmd.exe。
    """
    pid = platform_id or HOST_PLATFORM_ID
    text = _clean(value)
    if pid == "win32":
        return PureWindowsPath(text)
    return Path(text)


def normalize_windows_path(value):
    """把 D:/a/b、D:\\a\\b、混合斜杠统一成 Windows 反斜杠形式（纯路径运算）。"""
    return PureWindowsPath(_clean(value))


def _is_file(path):
    try:
        return os.path.isfile(path)
    except OSError:
        return False


def _basename(value):
    text = _clean(value)
    if "\\" in text or re.match(r"^[A-Za-z]:", text):
        return PureWindowsPath(text).name
    return Path(text).name


def version_key(text):
    matches = _VERSION_RE.findall(str(text))
    if not matches:
        matches = _BARE_VERSION_RE.findall(str(text))
    if not matches:
        return (0, 0, 0)
    major, minor, patch = matches[-1]
    return (int(major), int(minor), int(patch or 0))


def version_of(root):
    text = _basename(root)
    matches = _VERSION_RE.findall(text)
    if not matches:
        matches = _BARE_VERSION_RE.findall(text)
    if not matches:
        return None
    major, minor, patch = matches[-1]
    return "%s.%s%s" % (major, minor, ("." + patch) if patch else "")


def _minor_version(text):
    match = re.search(r"(\d+)\.(\d+)", str(text))
    return (int(match.group(1)), int(match.group(2))) if match else None


# ---------------------------------------------------------------------------
# 路径推导
# ---------------------------------------------------------------------------
def derive_editor(root, platform_id=None):
    """由 UE 根目录（或 Engine 目录）推导 UnrealEditor-Cmd 的完整路径。"""
    pid = platform_id or HOST_PLATFORM_ID
    base = _path_obj(root, pid)
    if base.name.casefold() == "engine":
        engine = base
    else:
        engine = base / "Engine"
    if pid == "win32":
        return str(engine / "Binaries" / "Win64" / "UnrealEditor-Cmd.exe")
    if pid == "darwin":
        return str(engine / "Binaries" / "Mac" / "UnrealEditor-Cmd")
    return str(engine / "Binaries" / "Linux" / "UnrealEditor-Cmd")


def root_from_editor(editor, platform_id=None):
    """从 .../<Root>/Engine/Binaries/<平台>/UnrealEditor-Cmd 反推 <Root>。"""
    pid = platform_id or HOST_PLATFORM_ID
    path = _path_obj(editor, pid)
    for parent in path.parents:
        if parent.name.casefold() == "engine":
            return str(parent.parent)
    # 不在标准 Engine 结构里：向上退三级（Win64/平台 -> Binaries -> Engine）
    current = path.parent
    for _ in range(3):
        if current.parent == current:
            break
        current = current.parent
    return str(current)


def editor_for(root, platform_id=None, is_file=None):
    """root 可以是 UE 根目录、Engine 目录，或 UnrealEditor-Cmd 文件本身。"""
    pid = platform_id or HOST_PLATFORM_ID
    check = is_file or _is_file
    text = _clean(root)
    if not text:
        return None
    normalized = str(_path_obj(text, pid))
    if check(normalized):
        return normalized
    candidate = derive_editor(normalized, pid)
    if check(candidate):
        return candidate
    # 通用兜底：root/Engine/Binaries/<任意平台>/UnrealEditor-Cmd*
    if pid == HOST_PLATFORM_ID:
        try:
            hits = sorted(Path(normalized).glob("Engine/Binaries/*/UnrealEditor-Cmd*"))
        except OSError:
            hits = []
        for hit in hits:
            if _is_file(str(hit)):
                return str(hit)
    return None


# ---------------------------------------------------------------------------
# .uproject 与注册表
# ---------------------------------------------------------------------------
def _project_file(value):
    text = _clean(value)
    return Path(os.path.expandvars(os.path.expanduser(text)))


def engine_association(project):
    """读 .uproject 的 EngineAssociation。

    返回 (association, error)：
      - 成功：(如 "5.8" / "{GUID}", None)
      - 失败：(None, 具体原因)
    允许路径含空格、中文；Windows 上正反斜杠混用交给 pathlib。
    """
    path = _project_file(project)
    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            data = json.load(handle)
    except OSError as exc:
        return None, "读不到 .uproject：%s（%s）" % (path, exc)
    except ValueError as exc:
        return None, ".uproject 不是合法 JSON：%s（%s）" % (path, exc)
    if not isinstance(data, dict):
        return None, ".uproject 顶层不是 JSON 对象：%s" % path
    if "EngineAssociation" not in data:
        return None, "缺少 EngineAssociation：%s" % path
    association = str(data.get("EngineAssociation") or "").strip()
    if not association:
        return None, "EngineAssociation 为空：%s" % path
    return association, None


def _installed_dir(value):
    """registry 里 <关联值> 的值：允许是字符串，也允许是含 InstalledDirectory 的 dict。"""
    if isinstance(value, dict):
        for key in ("InstalledDirectory", "installed_directory", "path", "Path"):
            if value.get(key):
                return str(value[key])
        return None
    if value is None:
        return None
    return str(value)


def _assoc_key(value):
    """关联值归一化：去空白、忽略大小写、忽略 GUID 外层花括号。

    这样 {GUID}、guid、{guid} 都能匹配注册表里的同一条记录；
    源码构建用分支名（非 GUID）时也按同样规则比较。
    """
    text = _clean(value)
    if len(text) >= 2 and text[0] == "{" and text[-1] == "}":
        text = text[1:-1]
    return text.casefold()


def resolve_association(association, registry=None, platform_id=None):
    """按 EngineAssociation 从注册表数据推出引擎根与 UnrealEditor-Cmd。

    registry 形如（read_registry() 的返回值，单元测试可注入）：
        {
          "engine": {"5.5": r"C:\\Program Files\\Epic Games\\UE_5.5"},
          "builds": {"{GUID}": r"D:\\UnrealEngine"},
        }
    纯计算，不访问文件系统；是否真的存在由调用方（find_ue）校验。
    """
    pid = platform_id or HOST_PLATFORM_ID
    association = _clean(association)
    if not association:
        return None
    registry = registry or {}
    engines = registry.get("engine") or {}
    builds = registry.get("builds") or {}

    target = _assoc_key(association)
    root = None
    source = None

    # 1) 发行版：HKLM\SOFTWARE\EpicGames\Unreal Engine\<关联值>\InstalledDirectory
    for key, value in engines.items():
        if _assoc_key(key) == target:
            root = _installed_dir(value)
            if root:
                source = "registry:HKLM"
                break
    # 2) 源码构建：HKCU\SOFTWARE\Epic Games\Unreal Engine\Builds\{GUID}
    if not root:
        for key, value in builds.items():
            if _assoc_key(key) == target:
                root = _installed_dir(value)
                if root:
                    source = "registry:HKCU\\...\\Builds"
                    break
    if not root:
        return None

    root = str(_path_obj(root, pid))
    editor = derive_editor(root, pid)
    version = version_of(root)
    if not version and _ASSOCIATION_VERSION_RE.match(association):
        version = association
    return {
        "association": association,
        "root": root,
        "editor": editor,
        "version": version,
        "source": source,
    }


def read_registry():
    """把 Windows 注册表里与 UE 相关的键读成普通 dict；非 Windows 返回空表。"""
    data = {"engine": {}, "builds": {}}
    if not IS_WINDOWS:
        return data
    try:
        import winreg
    except ImportError:  # pragma: no cover - 仅在异常环境触发
        return data

    access = winreg.KEY_READ
    if hasattr(winreg, "KEY_WOW64_64KEY"):
        access |= winreg.KEY_WOW64_64KEY

    # HKLM：64 位 / WOW6432Node，以及 "EpicGames" 与 "Epic Games" 两种写法
    for subkey in (
        r"SOFTWARE\EpicGames\Unreal Engine",
        r"SOFTWARE\Epic Games\Unreal Engine",
        r"SOFTWARE\WOW6432Node\EpicGames\Unreal Engine",
        r"SOFTWARE\WOW6432Node\Epic Games\Unreal Engine",
    ):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, subkey, 0, access) as key:
                index = 0
                while True:
                    try:
                        name = winreg.EnumKey(key, index)
                    except OSError:
                        break
                    index += 1
                    if name in data["engine"]:
                        continue
                    try:
                        with winreg.OpenKey(key, name) as child:
                            installed, _ = winreg.QueryValueEx(child, "InstalledDirectory")
                    except OSError:
                        continue
                    if installed:
                        data["engine"][name] = installed
        except OSError:
            continue

    # 源码构建：UE 实际写的是 "Epic Games"（带空格）；也兼容无空格写法
    for subkey in (
        r"SOFTWARE\Epic Games\Unreal Engine\Builds",
        r"SOFTWARE\EpicGames\Unreal Engine\Builds",
    ):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, access) as key:
                index = 0
                while True:
                    try:
                        name, value, _ = winreg.EnumValue(key, index)
                    except OSError:
                        break
                    index += 1
                    if value and name not in data["builds"]:
                        data["builds"][name] = value
        except OSError:
            continue
    return data


# ---------------------------------------------------------------------------
# 常见安装位置 / where
# ---------------------------------------------------------------------------


def _registry_installed_dirs(platform_id=None, env=None):
    """Windows：从注册表枚举所有已安装 UE 版本的 InstalledDirectory。
    很多机器把引擎装在 D:/unreal engine/Epic Games/UE_5.5 这种非默认位置，
    只有注册表最可靠。"""
    pid = platform_id or HOST_PLATFORM_ID
    if pid != "win32":
        return []
    try:
        import winreg  # type: ignore
    except Exception:
        return []
    roots = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Epic Games\Unreal Engine"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\EpicGames\Unreal Engine"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Epic Games\Unreal Engine"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Epic Games\Unreal Engine"),
    ]
    out = []
    for hive, path in roots:
        try:
            with winreg.OpenKey(hive, path) as key:
                count = winreg.QueryInfoKey(key)[0]
                for i in range(count):
                    sub = winreg.EnumKey(key, i)
                    try:
                        with winreg.OpenKey(hive, path + "\\" + sub) as sk:
                            val, _ = winreg.QueryValueEx(sk, "InstalledDirectory")
                            if val:
                                out.append(str(val))
                    except OSError:
                        continue
        except OSError:
            continue
    return out


def _candidates(platform_id=None, env=None):
    pid = platform_id or HOST_PLATFORM_ID
    env = os.environ if env is None else env
    bases = []
    if pid == "darwin":
        bases = [Path("/Users/Shared/Epic Games"),
                 Path.home() / "Applications" / "Epic Games"]
        patterns = ("UE_*", "UnrealEngine*")
    elif pid == "win32":
        for name in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
            value = _clean(env.get(name, ""))
            if value:
                bases.append(Path(value) / "Epic Games")
        bases.append(Path("C:/Program Files/Epic Games"))
        # 注册表里的实际安装目录（覆盖 D:\unreal engine\Epic Games\UE_5.5 这类自定义位置）
        for installed in _registry_installed_dirs(platform_id=pid, env=env):
            cleaned = _clean(installed)
            if not cleaned:
                continue
            path = Path(cleaned)
            if path.name and path.name.upper().startswith("UE_"):
                bases.append(path.parent)      # 形如 .../Epic Games，再 glob UE_*
            else:
                bases.append(path)             # 形如 .../Epic Games/UE_5.5
                bases.append(path.parent)
        # 全盘扫一层：X:\*\Epic Games\UE_*（引擎常被装到自定义文件夹里）
        for letter in "CDEFGH":
            drive = Path(letter + ":/")
            try:
                if not drive.exists():
                    continue
            except OSError:
                continue
            try:
                for sub in drive.iterdir():
                    if not sub.is_dir():
                        continue
                    try:
                        if sub.name.casefold() in ("epic games", "unreal engine"):
                            bases.append(sub)
                        else:
                            bases.append(sub / "Epic Games")
                    except OSError:
                        continue
            except OSError:
                continue
        patterns = ("UE_*", "UnrealEngine*")
    else:
        bases = [Path.home(), Path("/opt"), Path("/usr/local")]
        patterns = ("UnrealEngine*",)

    out = []
    seen = set()
    for base in bases:
        key = str(base).casefold()
        if key in seen:
            continue
        seen.add(key)
        for pattern in patterns:
            try:
                hits = sorted(base.glob(pattern))
            except OSError:
                hits = []
            for hit in hits:
                text = str(hit)
                if text not in out:
                    out.append(text)
    return out


def where_editor(env=None):
    """Windows：where UnrealEditor-Cmd，返回第一个结果。"""
    if not IS_WINDOWS:
        return None
    try:
        proc = subprocess.run(
            ["where", "UnrealEditor-Cmd"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            universal_newlines=True,
            timeout=15,
            env=(env if env is not None else None),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    for line in (proc.stdout or "").splitlines():
        text = _clean(line)
        if text:
            return text
    return None


def _choose_common(hits, project_info):
    """在一个平台的多个 UE_* 里选一个：优先工程版本，否则版本最高。"""
    association = (project_info or {}).get("association")
    wanted = _minor_version(association) if association else None
    if wanted is not None:
        matched = [pair for pair in hits if _minor_version(version_of(pair[0]) or "") == wanted]
        if matched:
            hits = matched
    hits = sorted(hits, key=lambda pair: (version_key(version_of(pair[0]) or pair[0]), pair[1]))
    return hits[-1]


# ---------------------------------------------------------------------------
# 主探测
# ---------------------------------------------------------------------------
def find_ue(env=None, registry=None, platform_id=None, project_path=None,
            candidates=None, which=None, is_file=None):
    """按固定顺序探测 UE。所有路径先转 pathlib 再判断，避免字符串拼接。

    参数均可注入，便于单元测试：
        env          环境变量映射（默认 os.environ）
        registry     注册表数据（默认 read_registry()）
        platform_id  "win32" / "darwin" / "linux"（默认当前系统）
        project_path 额外的 .uproject 路径（run_ue.py 会传）
        candidates   覆盖常见安装目录候选列表（默认 _candidates()）
        which        覆盖 where 探测函数（默认 where_editor）
        is_file      覆盖文件存在判断（默认 os.path.isfile）
    """
    env = os.environ if env is None else env
    pid = platform_id or HOST_PLATFORM_ID
    check = is_file or _is_file
    scanned = []
    notes = []
    project_info = None

    def make_result(root, editor, source):
        version = version_of(root) if root else None
        association = (project_info or {}).get("association")
        if not version and association and _ASSOCIATION_VERSION_RE.match(association):
            version = association
        return {
            "root": str(root) if root else None,
            "editor": editor,
            "version": version,
            "source": source,
            "scanned": list(scanned),
            "notes": list(notes),
            "project": project_info,
            "platform_id": pid,
        }

    # 1) 环境变量：UE_ENGINE_ROOT / UE_ROOT，兼容旧 UE_BIN
    for var in ("UE_ENGINE_ROOT", "UE_ROOT"):
        value = _clean(env.get(var, ""))
        if not value:
            continue
        editor = editor_for(value, pid, check)
        if editor:
            return make_result(root_from_editor(editor, pid), editor, "env:" + var)
        scanned.append(value)
        notes.append("%s=%s 无效：该路径下没有 UnrealEditor-Cmd" % (var, value))

    bin_value = _clean(env.get("UE_BIN", ""))
    if bin_value:
        editor = editor_for(bin_value, pid, check)
        if editor:
            return make_result(root_from_editor(editor, pid), editor, "env:UE_BIN")
        scanned.append(bin_value)
        notes.append("UE_BIN=%s 无效：不是可用的 UnrealEditor-Cmd" % bin_value)

    # 2) UE_PROJECT：读 EngineAssociation 后查注册表
    project_value = _clean(env.get("UE_PROJECT", "")) or _clean(project_path or "")
    if project_value:
        project_file = _project_file(project_value)
        association, error = engine_association(project_file)
        project_info = {"path": str(project_file), "association": association}
        if error:
            project_info["error"] = error
            notes.append(error)
        scanned.append(str(project_file))
        if association:
            reg = registry if registry is not None else read_registry()
            resolved = resolve_association(association, reg, pid)
            if resolved:
                editor = resolved["editor"]
                if check(editor):
                    return make_result(resolved["root"], editor, "project:" + resolved["source"])
                scanned.append(editor)
                notes.append("注册表指向的引擎不存在：%s" % editor)
            elif pid == "win32":
                notes.append("注册表里没有 EngineAssociation=%s 的记录（HKCU Builds 也没有）"
                             % association)
            else:
                notes.append("当前平台没有注册表，改在常见安装目录里匹配 EngineAssociation=%s"
                             % association)

    # 3) 常见安装目录
    candidate_roots = candidates if candidates is not None else _candidates(pid, env)
    hits = []
    for root in candidate_roots:
        root_text = str(root)
        if root_text not in scanned:
            scanned.append(root_text)
        editor = editor_for(root_text, pid, check)
        if editor:
            hits.append((root_text, editor))
    if hits:
        root, editor = _choose_common(hits, project_info)
        return make_result(root, editor, "common")

    # 4) Windows：where UnrealEditor-Cmd
    finder = which
    if finder is None and pid == "win32" and IS_WINDOWS:
        finder = where_editor
    if finder is not None:
        found = finder()
        if found:
            found = _clean(found)
            if found not in scanned:
                scanned.append(found)
            if check(found):
                return make_result(root_from_editor(found, pid), found, "where")
            notes.append("where 找到的路径不可用：%s" % found)
        else:
            notes.append("where UnrealEditor-Cmd 没有结果")

    return {
        "root": None,
        "editor": None,
        "version": None,
        "source": None,
        "scanned": scanned,
        "notes": notes,
        "project": project_info,
        "platform_id": pid,
    }


# ---------------------------------------------------------------------------
# 提示 / CLI
# ---------------------------------------------------------------------------
def hint_text(platform_id=None):
    pid = platform_id or HOST_PLATFORM_ID
    example_project = r"D:\unreal engine\project\我的项目\我的项目.uproject"
    if pid == "win32":
        return (
            "如何手动指定（Windows，任选一种）：\n"
            "  1) 指定引擎根：\n"
            "     set UE_ENGINE_ROOT=C:\\Program Files\\Epic Games\\UE_5.5\n"
            "     python scripts\\ue_env.py\n"
            "  2) 指定工程（自动从注册表反查，推荐）：\n"
            "     set UE_PROJECT=" + example_project + "\n"
            "     python scripts\\ue_env.py\n"
            "PowerShell 写法：\n"
            '  $env:UE_ENGINE_ROOT = "C:\\Program Files\\Epic Games\\UE_5.5"\n'
            '  $env:UE_PROJECT = "' + example_project + '"\n'
            "旧变量 UE_ROOT / UE_BIN 仍然可用；路径可含空格、中文，正反斜杠均可。"
        )
    if pid == "darwin":
        return (
            "如何手动指定（macOS，任选一种）：\n"
            '  export UE_ENGINE_ROOT="/Users/Shared/Epic Games/UE_5.8"\n'
            '  export UE_PROJECT="/path/to/我的项目/我的项目.uproject"\n'
            "  python3 scripts/ue_env.py\n"
            "macOS 没有注册表；UE_PROJECT 会退回常见安装目录匹配版本号。"
        )
    return (
        "如何手动指定（Linux，任选一种）：\n"
        '  export UE_ENGINE_ROOT="$HOME/UnrealEngine-5.8"\n'
        '  export UE_PROJECT="/path/to/我的项目/我的项目.uproject"\n'
        "  python3 scripts/ue_env.py"
    )


def _failure_text(hit):
    notes = hit.get("notes") or []
    scanned = hit.get("scanned") or []
    lines = ["没有找到可用的 UnrealEditor-Cmd。"]
    if notes:
        lines.append("")
        lines.append("说明：")
        lines.extend("  - " + note for note in notes)
    if scanned:
        lines.append("")
        lines.append("已扫过的路径（%d 个）：" % len(scanned))
        lines.extend("  - " + path for path in scanned)
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="探测 Unreal Engine 与 UnrealEditor-Cmd")
    parser.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    parser.add_argument("--editor", action="store_true", help="只输出 UnrealEditor-Cmd 路径")
    parser.add_argument("--root", action="store_true", help="只输出 UE 安装根目录")
    parser.add_argument("--version", action="store_true", help="只输出版本")
    parser.add_argument("--project", help=".uproject 路径（等价于设置 UE_PROJECT）")
    args = parser.parse_args(argv)

    exclusive = [args.editor, args.root, args.version]
    if sum(1 for x in exclusive if x) > 1:
        parser.error("--editor / --root / --version 只能选一个")

    hit = find_ue(project_path=args.project)
    if not hit or not hit.get("editor"):
        detail = _failure_text(hit or {})
        if args.json:
            print(json.dumps({
                "ok": False,
                "platform": PLATFORM_LABEL,
                "platform_id": hit.get("platform_id", HOST_PLATFORM_ID) if hit else HOST_PLATFORM_ID,
                "error": detail,
                "scanned": hit.get("scanned", []) if hit else [],
                "notes": hit.get("notes", []) if hit else [],
                "project": hit.get("project") if hit else None,
                "hint": hint_text(),
            }, ensure_ascii=False))
        print(detail, file=sys.stderr)
        print("", file=sys.stderr)
        print(hint_text(), file=sys.stderr)
        return 1

    if args.editor:
        print(hit["editor"])
    elif args.root:
        print(hit["root"])
    elif args.version:
        if not hit.get("version"):
            print("无法从路径推断 UE 版本：%s" % hit["root"], file=sys.stderr)
            return 1
        print(hit["version"])
    elif args.json:
        print(json.dumps({
            "ok": True,
            "platform": PLATFORM_LABEL,
            "platform_id": hit.get("platform_id", HOST_PLATFORM_ID),
            "root": hit["root"],
            "version": hit.get("version"),
            "editor": hit["editor"],
            "editor_name": _basename(hit["editor"]),
            "source": hit.get("source"),
            "project": hit.get("project"),
            "scanned": hit.get("scanned", []),
            "notes": hit.get("notes", []),
            "hint": hint_text(),
        }, ensure_ascii=False))
    else:
        print("平台:            %s (%s)" % (PLATFORM_LABEL, sys.platform))
        print("UE 根目录:       %s" % hit["root"])
        print("版本:            %s" % (hit.get("version") or "未知（从路径推断不出）"))
        print("UnrealEditor-Cmd: %s" % hit["editor"])
        print("来源:            %s" % (hit.get("source") or "未知"))
        project = hit.get("project") or {}
        if project.get("path"):
            print("工程:            %s (EngineAssociation=%s)"
                  % (project["path"], project.get("association") or "无"))
        for note in hit.get("notes") or []:
            print("提示:            %s" % note)
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(errors="replace")
            sys.stderr.reconfigure(errors="replace")
        except Exception:
            pass
    sys.exit(main())
