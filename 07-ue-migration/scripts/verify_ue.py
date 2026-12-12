#!/usr/bin/env python3
"""UE 交付迁移端到端验收：断言全部写死，机器可判。

流程（对应 SKILL.md 七层闸门 + references/case-real-migration.md 的实测）：
  setup               源工程 A → 目标工程 B（rsync，Windows 无 rsync 时退回 copytree），删 Library/Intermediate/Saved
  refuse-asset        删黑板资产 → 预检 REFUSE[asset]，拒绝且零改动
  refuse-module       删 Build.cs / 移除 AIModule 依赖 → 预检 REFUSE[module]，拒绝且零改动
  refuse-redirector   编辑器构造 ObjectRedirector 并删除其目标 → 预检 REFUSE[redirector]
  install             漂移后安装（written>0）→ 幂等重装（written=0）→ 回滚（哈希恢复）
  place+game          headless -game 跑行为树，日志 [BT]/[TEST] 判定
  deps-report         Asset Registry 依赖报告：完整时 independent=true；
                      删黑板后 missing 命中、independent=false

用法：
    python3 scripts/verify_ue.py                 # 全流程
    python3 scripts/verify_ue.py --only NAME     # 只跑某阶段（名称见 --list）
环境变量：
    UE_SOURCE    源工程（默认 ~/Documents/ue-cpp）
    UE_TARGET    目标工程（默认 /tmp/ue-mig-b）
    UE_BIN       直接指定 UnrealEditor-Cmd
证据输出：evidence/verify_ue.log（全量）+ evidence/ 下各阶段原始日志。
退出码：0 = 全 PASS；1 = 有 FAIL；2 = 环境问题。
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
SCRIPTS = HERE
EVIDENCE = os.path.join(PKG, "evidence")
STASH = os.path.join(tempfile.gettempdir(), "ue-verify-stash")
sys.path.insert(0, SCRIPTS)

import ue_env          # noqa: E402
import install_ue      # noqa: E402  (复用 load_manifest / sha256 / managed_paths)

SOURCE = os.path.abspath(os.path.expanduser(
    os.environ.get("UE_SOURCE", os.path.expanduser("~/Documents/ue-cpp"))))
TARGET = os.path.abspath(os.path.expanduser(
    os.environ.get("UE_TARGET", os.path.join(tempfile.gettempdir(), "ue-mig-b"))))

_ue = ue_env.find_ue()
EDITOR = (_ue or {}).get("editor") or os.environ.get("UE_BIN") or \
    "/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor-Cmd"

# ---------------------------------------------------------------- 写死的验收常数
BB_ASSET = "Content/AI/BT_MonsterFull_BB.uasset"          # REFUSE[asset] 场景
BUILD_CS = "Source/UETasks/UETasks.Build.cs"               # REFUSE[module] 场景 1
MODULE_DEP = "AIModule"                                    # REFUSE[module] 场景 2
DRIFT_TREE = "Content/AI/BT_MonsterDie.uasset"             # 安装漂移（payload 文件）
CONFIG_FILE = "Config/DefaultGame.ini"                     # 安装/回滚漂移
REDIR_OLD = "/Game/AI/ZZ_ProbeTarget"                    # redirector 所在包（旧路径）
REDIR_NEW = "/Game/AI/ZZ_ProbeTarget_Moved"              # 改名后路径（测试中删除 → 悬空）
REDIR_FILE = "Content/AI/ZZ_ProbeTarget.uasset"           # redirector 的磁盘文件
GAME_TREE = "/Game/AI/BT_MonsterFull.BT_MonsterFull"       # -game 验收树
GAME_RUN_SECONDS = "8"
DEP_ASSET = "/Game/AI/BT_MonsterFull"                      # deps_report 对象
DEP_BB = "/Game/AI/BT_MonsterFull_BB"                      # 依赖报告里的黑板

ASSERTS = []
PHASE = "init"


def check(name, cond, detail=""):
    ASSERTS.append({"phase": PHASE, "name": name, "ok": bool(cond), "detail": str(detail)})
    print("ASSERT %s  %s%s" % ("PASS" if cond else "FAIL", name,
                               ("  (%s)" % detail) if detail else ""))
    return bool(cond)


def phase(name, title):
    global PHASE
    PHASE = name
    print("\n" + "=" * 78)
    print("PHASE %-18s %s" % (name, title))
    print("=" * 78)


def log(msg):
    print(msg, flush=True)


# ---------------------------------------------------------------- 子进程

def run_cmd(argv, log_path, timeout=600, cwd=None, env=None):
    """输出进文件而不是 PIPE：UE 的 UnrealTraceServer 会 fork 成守护进程并继承
    stdout，用 PIPE 时进程退出后守护进程仍占着写端，subprocess 会一直等 EOF。"""
    os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)
    with open(log_path, "wb") as out:
        proc = subprocess.run(argv, stdout=out, stderr=subprocess.STDOUT,
                              timeout=timeout, cwd=cwd, env=env)
    return proc.returncode


def run_editor(args, log_path, timeout=900, env=None):
    return run_cmd([EDITOR, os.path.join(TARGET, "UETasks.uproject")] + args,
                   log_path, timeout=timeout, env=env)


def copy_tree(src, dst, log_path, timeout=900):
    """源工程 A → 目标 B 全量复制（--delete 语义）。

    macOS/Linux 用 rsync；Windows 默认没有 rsync，退回 shutil.copytree（同样
    排除 Library/Intermediate/Saved 等生成目录）。两种路径的行为一致。
    """
    if os.path.isdir(dst):
        shutil.rmtree(dst, ignore_errors=True)
    excludes = ("Library", "Intermediate", "Saved", ".DS_Store", ".migration")
    if shutil.which("rsync"):
        argv = ["rsync", "-a"]
        for name in excludes:
            argv.append("--exclude=" + name + "/")
        argv += [src.rstrip("/") + "/", dst.rstrip("/") + "/"]
        return run_cmd(argv, log_path, timeout=timeout)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(*excludes))
    with open(log_path, "w", encoding="utf-8") as fh:
        fh.write("[copy_tree] rsync 不可用（Windows 常见），已用 shutil.copytree 完成复制"
                 "（排除 %s）\n" % "/".join(excludes))
    return 0


def module_binary(project):
    """本平台下 UETasks 模块的编译产物路径（复制自源工程的 Binaries）。"""
    if os.name == "nt":
        for name in ("UnrealEditor-UETasks.dll", "UETasks.dll"):
            path = os.path.join(project, "Binaries", "Win64", name)
            if os.path.isfile(path):
                return path
        return os.path.join(project, "Binaries", "Win64", "UnrealEditor-UETasks.dll")
    for name in ("libUnrealEditor-UETasks.dylib", "UnrealEditor-UETasks.dylib"):
        path = os.path.join(project, "Binaries", "Mac", name)
        if os.path.isfile(path):
            return path
    return os.path.join(project, "Binaries", "Mac", "libUnrealEditor-UETasks.dylib")


def engine_log_candidates():
    """-game 模式下 [BT]/[TEST] 所在引擎日志的候选路径（平台相关）。"""
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA", "")
        if local:
            yield os.path.join(local, "UETasks", "Saved", "Logs", "UETasks.log")
    yield os.path.expanduser("~/Library/Logs/UETasks/UETasks.log")


def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def managed_hashes():
    manifest = install_ue.load_manifest(PKG)
    out = {}
    for f in manifest["files"]:
        p = os.path.join(TARGET, f["path"])
        out[f["path"]] = sha256(p) if os.path.isfile(p) else None
    return out


def preflight(log_path, report_path=None):
    argv = [sys.executable, os.path.join(SCRIPTS, "install_ue.py"), "preflight",
            "--package", PKG, "--target", TARGET]
    if report_path:
        argv += ["--report", report_path]
    rc = run_cmd(argv, log_path)
    return rc, read(log_path)


def install(backup_dir, log_path, report_path):
    argv = [sys.executable, os.path.join(SCRIPTS, "install_ue.py"), "install",
            "--package", PKG, "--target", TARGET, "--backup-dir", backup_dir,
            "--report", report_path]
    rc = run_cmd(argv, log_path)
    return rc, read(log_path)


def rollback(backup_dir, log_path):
    argv = [sys.executable, os.path.join(SCRIPTS, "install_ue.py"), "rollback",
            "--package", PKG, "--target", TARGET, "--backup-dir", backup_dir]
    rc = run_cmd(argv, log_path)
    return rc, read(log_path)


# ---------------------------------------------------------------- 阶段

def phase_setup():
    phase("setup", "A → B 复制（rsync，Windows 退回 copytree），删 Library/Intermediate/Saved")
    check("源工程存在", os.path.isdir(SOURCE), SOURCE)
    check("源 .uproject 存在", os.path.isfile(os.path.join(SOURCE, "UETasks.uproject")))
    check("编辑器存在", os.path.isfile(EDITOR), EDITOR)
    shutil.rmtree(STASH, ignore_errors=True)
    os.makedirs(STASH, exist_ok=True)

    rc = copy_tree(SOURCE, TARGET, os.path.join(EVIDENCE, "setup_copy.log"), timeout=900)
    check("工程复制成功", rc == 0, "rc=%d" % rc)
    for d in ("Library", "Intermediate", "Saved"):
        path = os.path.join(TARGET, d)
        if os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
        check("目标无 %s" % d, not os.path.exists(path))
    check("目标 .uproject 存在", os.path.isfile(os.path.join(TARGET, "UETasks.uproject")))
    check("目标模块编译产物已就位（复制自源工程的 Binaries）",
          os.path.isfile(module_binary(TARGET)), module_binary(TARGET))
    src_ai = set(os.listdir(os.path.join(SOURCE, "Content/AI")))
    dst_ai = set(os.listdir(os.path.join(TARGET, "Content/AI")))
    check("Content/AI 资产数一致", src_ai == dst_ai,
          "源=%d 目标=%d" % (len(src_ai), len(dst_ai)))

    manifest = install_ue.load_manifest(PKG)
    missing = [f["path"] for f in manifest["files"]
               if not os.path.isfile(os.path.join(TARGET, f["path"]))]
    check("目标已具备全部受管文件", not missing, "缺失=%s" % missing[:3])
    with open(os.path.join(STASH, "baseline_hashes.json"), "w", encoding="utf-8") as fh:
        json.dump(managed_hashes(), fh, sort_keys=True, indent=2)
    log("setup 完成，基线哈希 %d 个受管文件" % len(managed_hashes()))


def _assert_untouched(baseline, refuse_kind):
    check("预检拒绝后未创建备份目录",
          not os.path.exists(os.path.join(TARGET, ".migration")))
    now = managed_hashes()
    check("受管文件哈希与操作前一致", now == baseline,
          "不一致=%s" % [k for k in now if now[k] != baseline.get(k)][:3])


def phase_refuse_asset():
    phase("refuse-asset", "删黑板资产 → REFUSE[asset]，写入前拒绝")
    baseline = managed_hashes()
    stash_file = os.path.join(STASH, os.path.basename(BB_ASSET))
    shutil.copy2(os.path.join(TARGET, BB_ASSET), stash_file)
    os.remove(os.path.join(TARGET, BB_ASSET))
    log_path = os.path.join(EVIDENCE, "refuse_asset.log")
    rc, out = preflight(log_path)
    check("preflight 退出码 = 3", rc == 3, "rc=%d" % rc)
    check("拒绝信号 REFUSE[asset]", "REFUSE[asset] %s" % BB_ASSET in out, BB_ASSET)
    check("拒绝理由含‘加载或 cook 时报引用丢失’", "引用丢失" in out)
    _assert_untouched(baseline, "asset")
    shutil.copy2(stash_file, os.path.join(TARGET, BB_ASSET))
    rc2, out2 = preflight(os.path.join(EVIDENCE, "refuse_asset_restore.log"))
    check("恢复资产后预检通过（拒绝确由该资产缺失引起）", rc2 == 0, "rc=%d" % rc2)


def phase_refuse_module():
    phase("refuse-module", "删 Build.cs / 移除依赖模块 → REFUSE[module]，写入前拒绝")
    baseline = managed_hashes()

    # 场景 1：Build.cs 整个缺失
    stash_build = os.path.join(STASH, "UETasks.Build.cs")
    shutil.copy2(os.path.join(TARGET, BUILD_CS), stash_build)
    os.remove(os.path.join(TARGET, BUILD_CS))
    baseline = managed_hashes()   # 在构造缺失之后取基线：断言"预检零改动"
    rc, out = preflight(os.path.join(EVIDENCE, "refuse_module_buildcs.log"))
    check("preflight 退出码 = 3（缺 Build.cs）", rc == 3, "rc=%d" % rc)
    check("拒绝信号 REFUSE[module]（缺 Build.cs）", "REFUSE[module] UETasks" in out)
    check("拒绝理由含 Build.cs 路径", "UETasks.Build.cs" in out)
    _assert_untouched(baseline, "module")
    shutil.copy2(stash_build, os.path.join(TARGET, BUILD_CS))

    # 场景 2：Build.cs 存在但缺 AIModule 依赖
    text = read(os.path.join(TARGET, BUILD_CS))
    stripped = re.sub(r'"\s*%s\s*"\s*,' % re.escape(MODULE_DEP), "", text)
    check("构造缺依赖 Build.cs", MODULE_DEP not in stripped
          and MODULE_DEP in text, MODULE_DEP)
    with open(os.path.join(TARGET, BUILD_CS), "w", encoding="utf-8") as fh:
        fh.write(stripped)
    baseline = managed_hashes()   # 同上：构造之后取基线
    rc, out = preflight(os.path.join(EVIDENCE, "refuse_module_dep.log"))
    check("preflight 退出码 = 3（缺 %s）" % MODULE_DEP, rc == 3, "rc=%d" % rc)
    check("拒绝信号 REFUSE[module]（缺 %s）" % MODULE_DEP, "REFUSE[module] UETasks" in out)
    check("拒绝理由点名依赖模块 %s" % MODULE_DEP, MODULE_DEP in out)
    _assert_untouched(baseline, "module")
    shutil.copy2(stash_build, os.path.join(TARGET, BUILD_CS))
    rc2, _ = preflight(os.path.join(EVIDENCE, "refuse_module_restore.log"))
    check("恢复 Build.cs 后预检通过", rc2 == 0, "rc=%d" % rc2)


MAKE_REDIRECTOR_PY = r'''"""在目标工程里复刻真实悬空 Redirector：地图引用 → 改名留重定向器 → 删目标。

机制（与内容浏览器一致）：资产被关卡硬引用时，改名无法就地更新地图引用，
AssetRenameManager 会在旧路径留下 ObjectRedirector；再把改名后的资产删掉，重定向器悬空。
本脚本随后把地图里的引用清掉并保存（地图恢复干净），悬空 redirector 留在磁盘给预检判。
"""
import json
import os
import traceback
import unreal

OUT = os.environ.get("DSH_PLACE_OUT", "/tmp/ue_make_redirector.json")
OLD = "/Game/AI/ZZ_ProbeTarget"
NEW = "/Game/AI/ZZ_ProbeTarget_Moved"
report = {"steps": []}


def save():
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)


def step(label, **kw):
    report["steps"].append({"name": label, **kw})
    save()
    unreal.log("MAKEREDIR %s %s" % (label, json.dumps(kw, ensure_ascii=False, default=str)))


def main():
    try:
        for p in (OLD, NEW):
            if unreal.EditorAssetLibrary.does_asset_exist(p):
                unreal.EditorAssetLibrary.delete_asset(p)
        unreal.EditorAssetLibrary.duplicate_asset("/Engine/BasicShapes/Cube", OLD)
        unreal.EditorAssetLibrary.save_asset(OLD)
        target_file = os.path.join(unreal.Paths.project_dir(), "Content/AI/ZZ_ProbeTarget.uasset")
        step("target_ready", exists=os.path.isfile(target_file))

        lvl = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
        lvl.load_level("/Game/Maps/TestMap")
        actor = unreal.EditorLevelLibrary.spawn_actor_from_class(
            unreal.StaticMeshActor, unreal.Vector(0.0, 0.0, 100.0))
        mesh = unreal.load_asset(OLD)
        comp = actor.get_component_by_class(unreal.StaticMeshComponent)
        comp.set_editor_property("static_mesh", mesh)
        saved_map = unreal.EditorLevelLibrary.save_current_level()
        step("map_reference", actor=str(actor.get_name()) if actor else None,
             saved=bool(saved_map))

        unreal.EditorAssetLibrary.rename_asset(OLD, NEW)
        step("renamed", redirector_file=os.path.isfile(target_file),
             moved_file=os.path.isfile(os.path.join(unreal.Paths.project_dir(),
                                                    "Content/AI/ZZ_ProbeTarget_Moved.uasset")))

        reg = unreal.AssetRegistryHelpers.get_asset_registry()
        reg.scan_paths_synchronous(["/Game"])
        redirectors = reg.get_assets_by_class(
            unreal.TopLevelAssetPath("/Script/CoreUObject", "ObjectRedirector"))
        step("registry_redirectors", count=len(redirectors),
             paths=[str(a.package_name) for a in redirectors][:20])

        unreal.EditorAssetLibrary.delete_asset(NEW)
        step("target_deleted", moved_still_exists=os.path.isfile(
            os.path.join(unreal.Paths.project_dir(), "Content/AI/ZZ_ProbeTarget_Moved.uasset")),
            redirector_still_exists=os.path.isfile(target_file))

        if actor:
            unreal.EditorLevelLibrary.destroy_actor(actor)
            unreal.EditorLevelLibrary.save_current_level()
        step("map_cleaned")

        with open(target_file, "rb") as fh:
            blob = fh.read()
        step("bytes", size=len(blob), has_class_mark=b"ObjectRedirector" in blob,
             has_destination=("/Game/AI/ZZ_ProbeTarget_Moved").encode() in blob)
        report["ok"] = True
    except Exception as exc:
        report["ok"] = False
        report["error"] = repr(exc)
        report["traceback"] = traceback.format_exc()
    save()
    unreal.log("MAKEREDIR_DONE %s" % OUT)


main()
'''


def phase_refuse_redirector():
    phase("refuse-redirector", "构造悬空 ObjectRedirector → REFUSE[redirector]，写入前拒绝")
    baseline = managed_hashes()
    script_path = os.path.join(STASH, "ue_make_redirector.py")
    with open(script_path, "w", encoding="utf-8") as fh:
        fh.write(MAKE_REDIRECTOR_PY)
    env = dict(os.environ, DSH_PLACE_OUT=os.path.join(EVIDENCE, "make_redirector_report.json"))
    rc = run_editor(["-run=pythonscript", "-script=" + script_path,
                     "-nullrhi", "-unattended", "-nosplash", "-stdout"],
                    os.path.join(EVIDENCE, "make_redirector_engine.log"), env=env)
    report = read_json(os.path.join(EVIDENCE, "make_redirector_report.json"))
    ok = (report or {}).get("ok")
    check("编辑器构造 redirector 成功", rc == 0 and ok is True, "rc=%d ok=%s" % (rc, ok))
    check("redirector 资产文件落盘",
          os.path.isfile(os.path.join(TARGET, REDIR_FILE)), REDIR_FILE)
    check("redirector 目标已删除（悬空）",
          not os.path.isfile(os.path.join(TARGET, "Content/AI/ZZ_ProbeTarget_Moved.uasset")))
    reg_step = next((s for s in (report or {}).get("steps", [])
                     if s.get("name") == "registry_redirectors"), {})
    check("Asset Registry 识别为 ObjectRedirector",
          (reg_step.get("count") or 0) >= 1 and REDIR_OLD in reg_step.get("paths", []),
          reg_step)
    byte_step = next((s for s in (report or {}).get("steps", [])
                      if s.get("name") == "bytes"), {})
    check("redirector 文件含类标记与目标路径",
          byte_step.get("has_class_mark") is True and byte_step.get("has_destination") is True,
          byte_step)

    rc, out = preflight(os.path.join(EVIDENCE, "refuse_redirector.log"))
    check("preflight 退出码 = 3（悬空 redirector）", rc == 3, "rc=%d" % rc)
    check("拒绝信号 REFUSE[redirector]",
          "REFUSE[redirector] %s" % REDIR_FILE in out, REDIR_FILE)
    check("拒绝理由给出悬空目标路径",
          "ZZ_ProbeTarget" in out and "ZZ_ProbeTarget_Moved" in out)
    _assert_untouched(baseline, "redirector")

    os.remove(os.path.join(TARGET, REDIR_FILE))
    rc2, _ = preflight(os.path.join(EVIDENCE, "refuse_redirector_cleanup.log"))
    check("清掉 redirector 后预检通过", rc2 == 0, "rc=%d" % rc2)


def phase_install_rollback():
    phase("install-rollback", "漂移安装（written>0）→ 幂等重装（written=0）→ 回滚（哈希恢复）")
    manifest = install_ue.load_manifest(PKG)
    n_files = len(manifest["files"])

    # 漂移：删一个 payload 树 + 改配置
    stash_tree = os.path.join(STASH, os.path.basename(DRIFT_TREE))
    shutil.copy2(os.path.join(TARGET, DRIFT_TREE), stash_tree)
    os.remove(os.path.join(TARGET, DRIFT_TREE))
    ini = os.path.join(TARGET, CONFIG_FILE)
    with open(ini, "a", encoding="utf-8") as fh:
        fh.write("\n; migration drift marker (should be overwritten by install)\n")
    check("漂移后受管哈希与清单不一致",
          sha256(ini) != [f for f in manifest["files"] if f["path"] == CONFIG_FILE][0]["sha256"])

    b1 = os.path.join(STASH, "backup-1")
    rc, out = install(b1, os.path.join(EVIDENCE, "install_main.log"),
                      os.path.join(EVIDENCE, "install_report_1.json"))
    m = re.search(r"INSTALL written=(\d+) unchanged=(\d+)", out)
    check("install #1 退出码 0", rc == 0, "rc=%d" % rc)
    check("install #1 覆盖了漂移文件", m and int(m.group(1)) >= 2,
          "written=%s unchanged=%s" % (m.group(1), m.group(2)) if m else out[-200:])
    check("install #1 不变式通过", "INVARIANTS OK hashes=%d/%d" % (n_files, n_files) in out)
    check("install #1 备份已创建", os.path.isfile(os.path.join(b1, "backup.json")))
    now = managed_hashes()
    check("安装后受管哈希 == 清单",
          all(f["path"] in now and now[f["path"]] == f["sha256"] for f in manifest["files"]))
    drift_tree = os.path.join(TARGET, DRIFT_TREE)
    check("安装后漂移树已恢复",
          os.path.isfile(drift_tree) and sha256(drift_tree) ==
          [f for f in manifest["files"] if f["path"] == DRIFT_TREE][0]["sha256"])

    b2 = os.path.join(STASH, "backup-2")
    rc, out = install(b2, os.path.join(EVIDENCE, "install_repeat.log"),
                      os.path.join(EVIDENCE, "install_report_2.json"))
    m = re.search(r"INSTALL written=(\d+) unchanged=(\d+)", out)
    check("install #2 退出码 0", rc == 0, "rc=%d" % rc)
    check("install #2 幂等（written=0）", m and int(m.group(1)) == 0 and int(m.group(2)) == n_files,
          "written=%s unchanged=%s" % (m.group(1), m.group(2)) if m else out[-200:])

    # 安装后漂移 → 回滚
    with open(ini, "a", encoding="utf-8") as fh:
        fh.write("\n; post-install drift (should be rolled back)\n")
    check("安装后漂移生效", sha256(ini) !=
          [f for f in manifest["files"] if f["path"] == CONFIG_FILE][0]["sha256"])
    rc, out = rollback(b2, os.path.join(EVIDENCE, "rollback.log"))
    check("rollback 退出码 0", rc == 0, "rc=%d" % rc)
    check("rollback 恢复输出", "ROLLBACK RESTORED restored=%d removed=0" % n_files in out)
    check("rollback 校验输出", "ROLLBACK VERIFY OK hashes=%d/%d" % (n_files, n_files) in out)
    check("回滚后配置哈希恢复",
          sha256(ini) == [f for f in manifest["files"] if f["path"] == CONFIG_FILE][0]["sha256"])

    # 回滚把安装撤掉了 → 重装到交付状态
    b3 = os.path.join(STASH, "backup-3")
    rc, out = install(b3, os.path.join(EVIDENCE, "install_final.log"),
                      os.path.join(EVIDENCE, "install_report_3.json"))
    m = re.search(r"INSTALL written=(\d+) unchanged=(\d+)", out)
    check("install #3（交付状态）退出码 0", rc == 0, "rc=%d" % rc)
    check("install #3 不变式通过", "INVARIANTS OK" in out)


def phase_place_runner():
    phase("place-runner", "编辑器把 RuntimeTestRunnerFull 放进目标关卡（树=BT_MonsterFull）")
    env = dict(os.environ,
               DSH_TREE=GAME_TREE, DSH_RUN_SECONDS=GAME_RUN_SECONDS,
               DSH_RUNNER_CLASS="RuntimeTestRunnerFull",
               DSH_PLACE_OUT=os.path.join(EVIDENCE, "place_tree_report.json"))
    rc = run_editor(["-run=pythonscript",
                     "-script=" + os.path.join(SCRIPTS, "ue_place_runner.py"),
                     "-nullrhi", "-unattended", "-nosplash", "-stdout"],
                    os.path.join(EVIDENCE, "place_runner_engine.log"), env=env)
    report = read_json(os.path.join(EVIDENCE, "place_tree_report.json"))
    check("放置 runner 编辑器退出码 0", rc == 0, "rc=%d" % rc)
    check("放置报告 ok+saved", (report or {}).get("ok") is True and (report or {}).get("saved") is True)
    props = (report or {}).get("properties", {})
    check("关卡里的 runner 树 = BT_MonsterFull", props.get("tree_path") == GAME_TREE, props)
    check("关卡里的 runner 时长 = 8s",
          abs(float(props.get("run_seconds") or 0) - float(GAME_RUN_SECONDS)) < 0.01, props)


def phase_game_run():
    phase("game-run", "headless -game 跑行为树，日志 [BT]/[TEST] 判定")
    log_path = os.path.join(EVIDENCE, "game_run_bt.log")
    rc = run_editor(["/Game/Maps/TestMap", "-game", "-nullrhi", "-unattended",
                     "-nosplash", "-stdout"], log_path, timeout=600)
    # -game 模式下 LogTemp 行不进 stdout（进平台日志文件），
    # 与 ue-toolkit 历史证据一致：判定以引擎日志为准，stdout 作辅助。
    engine_log = None
    for candidate in engine_log_candidates():
        if os.path.isfile(candidate):
            engine_log = candidate
            break
    engine_copy = os.path.join(EVIDENCE, "game_run_engine.log")
    if engine_log:
        shutil.copy2(engine_log, engine_copy)
        log("引擎日志已拷贝到 evidence/game_run_engine.log（%s）" % engine_log)
    else:
        log("注意：未找到引擎日志（扫过 %s，改用 stdout）"
            % [c for c in engine_log_candidates()])
    out = read(log_path) + "\n" + read(engine_copy)
    check("-game 退出码 0", rc == 0, "rc=%d" % rc)
    check("行为树启动：[TEST] RunBehaviorTree=1", "[TEST] RunBehaviorTree=1" in out)
    check("行为树名 = BT_MonsterFull", "tree=BT_MonsterFull" in out)
    check("选敌：SelectTarget=TargetDummy", "[BT] SelectTarget=TargetDummy" in out)
    check("技能执行：[BT] skill start", "[BT] skill start" in out)
    check("命中统计：[TEST] RESULT t=… hits=",
          "[TEST] RESULT t=" in out and "hits=" in out)
    n_bt = len(re.findall(r"\[BT\]", out))
    check("[BT] 日志行数 >= 20", n_bt >= 20, "count=%d" % n_bt)


def _run_deps(asset, out_json, log_path):
    env = dict(os.environ, DSH_ASSET=asset, DSH_DEPS_OUT=out_json)
    rc = run_editor(["-run=pythonscript",
                     "-script=" + os.path.join(SCRIPTS, "deps_report.py"),
                     "-nullrhi", "-unattended", "-nosplash", "-stdout"],
                    log_path, env=env)
    return rc, read_json(out_json)


def phase_deps_report():
    phase("deps-report", "Asset Registry 依赖报告：闭合时 independent=true；断裂时命中 missing")
    rc, report = _run_deps(DEP_ASSET, os.path.join(EVIDENCE, "deps_report_ok.json"),
                           os.path.join(EVIDENCE, "deps_report_ok_engine.log"))
    check("deps_report 编辑器退出码 0", rc == 0, "rc=%d" % rc)
    check("deps_report 无错误", (report or {}).get("error") is None, (report or {}).get("error"))
    check("independent=true（引用闭合）", (report or {}).get("independent") is True)
    deps = [d.get("path") for d in (report or {}).get("dependencies", [])]
    check("依赖列表含黑板资产", DEP_BB in deps, deps)
    modules = [d.get("path") for d in (report or {}).get("modules", [])]
    check("模块依赖含 /Script/UETasks", "/Script/UETasks" in modules, modules)
    check("模块依赖含 /Script/AIModule", "/Script/AIModule" in modules, modules)
    check("missing 为空", (report or {}).get("missing") == [])
    check("工程无悬空 redirector",
          all(not r.get("dangling") for r in (report or {}).get("redirectors", [])))

    # 断裂场景：临时删掉黑板 → 依赖报告必须命中 missing、independent=false
    stash_bb = os.path.join(STASH, os.path.basename(BB_ASSET))
    shutil.copy2(os.path.join(TARGET, BB_ASSET), stash_bb)
    os.remove(os.path.join(TARGET, BB_ASSET))
    rc, report2 = _run_deps(DEP_ASSET, os.path.join(EVIDENCE, "deps_report_broken.json"),
                            os.path.join(EVIDENCE, "deps_report_broken_engine.log"))
    check("断裂场景 deps_report 退出码 0", rc == 0, "rc=%d" % rc)
    check("断裂场景 independent=false", (report2 or {}).get("independent") is False)
    check("断裂场景 missing 命中黑板资产", DEP_BB in (report2 or {}).get("missing", []),
          (report2 or {}).get("missing"))
    shutil.copy2(stash_bb, os.path.join(TARGET, BB_ASSET))


def phase_final():
    phase("final", "收尾：预检通过 + 受管哈希与清单一致")
    rc, out = preflight(os.path.join(EVIDENCE, "final_preflight.log"))
    check("最终预检通过", rc == 0, "rc=%d" % rc)
    manifest = install_ue.load_manifest(PKG)
    now = managed_hashes()
    check("最终受管哈希 == 清单",
          all(now[f["path"]] == f["sha256"] for f in manifest["files"]),
          "不一致=%s" % [k for k in now if now[k] != [f for f in manifest["files"]
                                                      if f["path"] == k][0]["sha256"]][:3])


PHASES = [
    ("setup", phase_setup),
    ("refuse-asset", phase_refuse_asset),
    ("refuse-module", phase_refuse_module),
    ("refuse-redirector", phase_refuse_redirector),
    ("install-rollback", phase_install_rollback),
    ("place-runner", phase_place_runner),
    ("game-run", phase_game_run),
    ("deps-report", phase_deps_report),
    ("final", phase_final),
]


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--only")
    parser.add_argument("--list", action="store_true")
    args = parser.parse_args(argv)
    if args.list:
        print(" ".join(n for n, _ in PHASES))
        return 0
    names = [args.only] if args.only else [n for n, _ in PHASES]

    log_path = os.path.join(EVIDENCE, "verify_ue.log")
    os.makedirs(EVIDENCE, exist_ok=True)

    class Tee:
        def __init__(self):
            self.file = open(log_path, "w", encoding="utf-8")
            self.term = sys.stdout

        def write(self, data):
            self.file.write(data)
            self.file.flush()
            return self.term.write(data)

        def flush(self):
            self.file.flush()
            self.term.flush()

    tee = Tee()
    old = sys.stdout
    sys.stdout = tee
    try:
        t0 = time.time()
        log("UE 迁移端到端验收（verify_ue.py）")
        log("源工程 : %s" % SOURCE)
        log("目标工程: %s" % TARGET)
        log("编辑器 : %s" % EDITOR)
        log("时间   : %s" % time.strftime("%Y-%m-%d %H:%M:%S"))
        for name, fn in PHASES:
            if name in names:
                try:
                    fn()
                except Exception as exc:
                    check("阶段 %s 无异常" % name, False, repr(exc))
        passed = sum(1 for a in ASSERTS if a["ok"])
        failed = [a for a in ASSERTS if not a["ok"]]
        phase("summary", "断言总览")
        for a in ASSERTS:
            if not a["ok"]:
                log("FAIL  [%s] %s  (%s)" % (a["phase"], a["name"], a["detail"]))
        log("总断言: PASS=%d FAIL=%d  用时 %.0f 秒" % (passed, len(failed), time.time() - t0))
        overall = "OVERALL PASS" if not failed else "OVERALL FAIL"
        log(overall)
        log("日志: %s" % os.path.abspath(log_path))
        return 0 if not failed else 1
    finally:
        sys.stdout = old
        tee.file.close()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
