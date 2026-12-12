#!/usr/bin/env python3
"""收尾清理：杀掉 UE 遗留在后台的 CrashReportClient / UnrealTraceServer。

为什么需要：无头 UE 崩溃或超时被杀时，引擎会拉起 CrashReportClient，
它不退出且持续占 CPU；UnrealTraceServer 会变成孤儿进程。
这些进程不影响正确性，但会让机器越来越慢。
"""
import platform
import subprocess
import sys

TARGETS = ("CrashReportClient", "UnrealTraceServer", "ShaderCompileWorker")


def kill_on_mac_linux():
    killed = []
    for name in TARGETS:
        try:
            out = subprocess.run(["pgrep", "-f", name], capture_output=True, text=True, timeout=10)
        except Exception:
            continue
        for pid in (out.stdout or "").split():
            if pid.isdigit() and int(pid) != __import__("os").getpid():
                try:
                    subprocess.run(["kill", "-9", pid], timeout=5)
                    killed.append((name, pid))
                except Exception:
                    pass
    return killed


def kill_on_windows():
    killed = []
    for name in TARGETS:
        try:
            out = subprocess.run(["taskkill", "/F", "/IM", name + ".exe"],
                                 capture_output=True, text=True, timeout=15)
            if out.returncode == 0:
                killed.append((name, "taskkill"))
        except Exception:
            pass
    return killed


def main():
    system = platform.system()
    if system == "Windows":
        killed = kill_on_windows()
    elif system in ("Darwin", "Linux"):
        killed = kill_on_mac_linux()
    else:
        killed = []
    if killed:
        print("已清理 UE 残留进程 %d 个：" % len(killed))
        for name, pid in killed:
            print("  - %s (%s)" % (name, pid))
    else:
        print("没有发现 UE 残留进程")
    return 0


if __name__ == "__main__":
    sys.exit(main())
