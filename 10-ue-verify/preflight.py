"""开工前的环境自检：能在 5 秒内发现的失败，绝不拖到 20 分钟后才报。

每条检查返回 (level, code, message)：
  level = "fail"   硬失败，直接终止并给出修复指引
  level = "warn"   继续，但可能影响结果
  level = "info"   记录
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

IS_WIN = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"


def _vswhere_candidates():
    roots = [os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")]
    out = []
    for r in roots:
        if not r:
            continue
        p = Path(r) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
        if p.is_file():
            out.append(p)
    return out


def check_visual_studio():
    """Windows 编译 UE C++ 必须有 VS2022 + MSVC。提前查，别等 UBT 报错。"""
    if not IS_WIN:
        return ("info", "vs", "非 Windows 平台，跳过 Visual Studio 检查")
    vs = _vswhere_candidates()
    if not vs:
        return ("fail", "vs",
                "没有找到 Visual Studio 安装器(vswhere.exe)。\n"
                "  需要安装 Visual Studio 2022 并勾选工作负载：\n"
                "    「使用 C++ 的游戏开发」(Game development with C++)\n"
                "  下载：https://visualstudio.microsoft.com/downloads/\n"
                "  装完重启电脑，再重新双击 run.bat。")
    cmd = [str(vs[0]), "-latest", "-products", "*",
           "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
           "-property", "installationPath"]
    import subprocess
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except Exception as exc:
        return ("warn", "vs", "调用 vswhere 失败（%r），继续但编译可能失败" % exc)
    path = (r.stdout or "").strip()
    if not path:
        return ("fail", "vs",
                "Visual Studio 装了，但缺少 C++ 工具链(MSVC x64)。\n"
                "  打开 Visual Studio Installer → 修改 → 勾选\n"
                "    「使用 C++ 的游戏开发」→ 修改，装完重试。")
    return ("info", "vs", "MSVC 工具链：%s" % path)


def check_path_ascii(kit_dir: Path):
    """UE/UBT 在非 ASCII 路径上容易出问题，提前提示。"""
    bad = [ch for ch in str(kit_dir) if ord(ch) > 127]
    if bad:
        return ("fail", "path",
                "解压路径含中文或非 ASCII 字符：%s\n"
                "  UE 构建工具链对非 ASCII 路径支持不稳定。\n"
                "  请把包解压到纯英文路径，例如 D:\\ue-verify\\" % kit_dir)
    return ("info", "path", "路径：%s" % kit_dir)


def check_space(kit_dir: Path):
    need_gb = 15
    try:
        usage = shutil.disk_usage(str(kit_dir))
        free_gb = usage.free / (1024 ** 3)
    except Exception as exc:
        return ("warn", "space", "无法读取磁盘剩余空间（%r）" % exc)
    if free_gb < need_gb:
        return ("fail", "space",
                "剩余磁盘空间不足：%.1f GB，至少需要 %d GB（编译 + 临时工程）" % (free_gb, need_gb))
    return ("info", "space", "剩余空间：%.1f GB" % free_gb)


def check_python():
    v = sys.version_info
    if v < (3, 9):
        return ("fail", "python", "Python 版本过低：%s，需要 3.9+" % sys.version.split()[0])
    return ("info", "python", "Python %s（%s）" % (sys.version.split()[0], sys.executable))


def check_oneDrive(kit_dir: Path):
    p = str(kit_dir).lower()
    if "onedrive" in p:
        return ("warn", "onedrive",
                "包放在 OneDrive 同步目录里，编译时可能因文件锁失败。\n"
                "  建议解压到本地盘，例如 D:\\ue-verify\\")
    return ("info", "onedrive", "不在 OneDrive 目录")


def check_engine(module, project_hint=None):
    """引擎探测：复用 ue-toolkit 的 ue_env。"""
    try:
        ue, src = module.probe() if hasattr(module, "probe") else (None, None)
    except Exception as exc:
        return ("fail", "engine", "引擎探测异常：%r" % exc)
    if not ue or not ue.get("editor"):
        hint = ""
        try:
            hint = module.hint_text()
        except Exception:
            pass
        return ("fail", "engine",
                "没有找到 UnrealEditor-Cmd。\n" + hint)
    return ("info", "engine", "UE %s：%s（来源 %s）"
            % (ue.get("version") or "未知", ue["editor"], ue.get("source")))


def run_all(kit_dir, module=None):
    results = []
    results.append(check_python())
    results.append(check_path_ascii(kit_dir))
    results.append(check_oneDrive(kit_dir))
    results.append(check_space(kit_dir))
    if IS_WIN:
        results.append(check_visual_studio())
    else:
        results.append(("info", "vs", "非 Windows 平台，跳过 Visual Studio 检查"))
    if module is not None:
        results.append(check_engine(module))
    failures = [r for r in results if r[0] == "fail"]
    warnings = [r for r in results if r[0] == "warn"]
    return {"ok": not failures, "results": results,
            "failures": failures, "warnings": warnings}


def format_report(pre):
    lines = ["## 0. 环境自检", ""]
    mark = {"fail": "FAIL", "warn": "WARN", "info": "OK"}
    for level, code, msg in pre["results"]:
        lines.append("- [%s] %s：%s" % (mark.get(level, level), code, msg.replace("\n", "\n  ")))
    return "\n".join(lines)


if __name__ == "__main__":
    print("preflight 自检（仅本地环境）")
    for level, code, msg in run_all(Path.cwd())["results"]:
        print("[%s] %s: %s" % (level, code, msg))
