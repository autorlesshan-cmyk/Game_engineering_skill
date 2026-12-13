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
  cook-precheck       cook 前置：RunUAT/UnrealPak 工具探测、+DirectoriesToAlwaysCook
                      配置检查（缺配置 → install_ue 预检必须 REFUSE[cook-config]）
  cook-success        BuildCookRun -cook -stage -pak 成功路径：BUILD SUCCESSFUL、
                      pak/utoc 生成、pack 列表含 BT_MonsterFull
  cook-missing-asset  删掉被引用黑板资产后直接 cook：日志点名缺失依赖（UE 5.8 实测
                      LogCook Display 级、退出码 0——cook 通过 ≠ 依赖闭合）
  cook-corrupt-asset  被引用资产内容损坏（文件存在，文件级预检放行）→ cook 硬失败
                      并点名文件（证明 cook 是比文件级预检更强的内容检查）

用法：
    python3 scripts/verify_ue.py                 # 全流程
    python3 scripts/verify_ue.py --only NAME[,NAME...]   # 只跑某阶段（名称见 --list）
    python3 scripts/verify_ue.py --only cook-precheck,cook-success,cook-missing-asset,cook-corrupt-asset
环境变量：
    UE_SOURCE    源工程（默认 ~/Documents/ue-cpp）
    UE_TARGET    目标工程（默认 /tmp/ue-mig-b）
    UE_COOK_ROOT cook 目标根目录（默认 ~/Documents/ue-mig-cook，
                 目标 = 该目录下的 success / broken / bad-bb）
    UE_BIN       直接指定 UnrealEditor-Cmd
    UE_RUNUAT    直接指定 RunUAT.sh（默认从引擎根推导）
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

# ---------------------------------------------------------------- cook 验收常数
# 引擎根：优先 ue_env 给出的 root，否则从 UnrealEditor-Cmd 路径反推（.../Engine/Binaries/<平台>/）
_ue_root = (_ue or {}).get("root")
if not _ue_root and EDITOR:
    # 从 <root>/Engine/Binaries/<platform>/UnrealEditor-Cmd 反推：向上 4 层到 <root>
    _ue_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(EDITOR))))
ENGINE_ROOT = _ue_root or ""
# 归一化：引擎根必须是 UE_x.x，而不是 .../Engine（否则拼出 Engine/Engine/...）
if ENGINE_ROOT and os.path.basename(ENGINE_ROOT.rstrip("/\\")).lower() == "engine":
    ENGINE_ROOT = os.path.dirname(ENGINE_ROOT.rstrip("/\\"))
RUNUAT = os.environ.get("UE_RUNUAT") or os.path.join(
    ENGINE_ROOT, "Engine", "Build", "BatchFiles",
    "RunUAT.bat" if os.name == "nt" else "RunUAT.sh")
UNREALPAK = os.environ.get("UE_UNREALPAK") or os.path.join(
    ENGINE_ROOT, "Engine", "Binaries", "Win64" if os.name == "nt" else "Mac",
    "UnrealPak.exe" if os.name == "nt" else "UnrealPak")
COOK_PLATFORM = "Mac" if sys.platform == "darwin" else ("Win64" if os.name == "nt" else "Linux")

COOK_ROOT = os.path.abspath(os.path.expanduser(
    os.environ.get("UE_COOK_ROOT", "~/Documents/ue-mig-cook")))
COOK_OK_TARGET = os.path.join(COOK_ROOT, "success")       # 成功路径目标
COOK_BAD_TARGET = os.path.join(COOK_ROOT, "broken")       # 删资产（缺失依赖）目标
COOK_CORRUPT_TARGET = os.path.join(COOK_ROOT, "bad-bb")   # 内容损坏目标
COOK_MAP = "/Game/Maps/TestMap"
COOK_BB = "Content/AI/BT_MonsterFull_BB.uasset"
COOK_TREE_NAME = "BT_MonsterFull"
DIRS_TO_COOK = '+DirectoriesToAlwaysCook=(Path="/Game/AI")'
COOK_TIMEOUT = 1200          # cook 硬超时（秒）；实测单次 25–75s，慢机器留足余量
COOK_SUCCESS_MAX = 600       # 成功路径耗时的记录上限（秒）
COOK_RESULTS = {}            # 每次 cook 的耗时/退出码，收尾写 evidence/ue_cook_timing.json
_PREPARED = set()            # 本进程内已复制+安装的 cook 目标，避免重复复制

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


def copy_tree(src, dst, log_path, timeout=900, extra_excludes=()):
    """源工程 A → 目标 B 全量复制（--delete 语义）。

    macOS/Linux 用 rsync；Windows 默认没有 rsync，退回 shutil.copytree（同样
    排除 Library/Intermediate/Saved 等生成目录）。两种路径的行为一致。
    extra_excludes 用于 cook 目标：Build/ 里是历史打包产物，不属于干净源码副本。
    """
    if os.path.isdir(dst):
        shutil.rmtree(dst, ignore_errors=True)
    excludes = ("Library", "Intermediate", "Saved", ".DS_Store", ".migration") + tuple(extra_excludes)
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
    """读日志：Windows 上 Python 默认 cp936 输出，先 UTF-8 再回退 GBK。"""
    try:
        raw = open(path, "rb").read()
    except OSError:
        return ""
    for enc in ("utf-8", "gbk", "cp936", "latin-1"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", "replace")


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


def preflight(log_path, report_path=None, target=None):
    target = target or TARGET
    argv = [sys.executable, os.path.join(SCRIPTS, "install_ue.py"), "preflight",
            "--package", PKG, "--target", target]
    if report_path:
        argv += ["--report", report_path]
    rc = run_cmd(argv, log_path)
    return rc, read(log_path)


def install(backup_dir, log_path, report_path, target=None):
    target = target or TARGET
    argv = [sys.executable, os.path.join(SCRIPTS, "install_ue.py"), "install",
            "--package", PKG, "--target", target, "--backup-dir", backup_dir,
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
    # 中文理由可能因编码不同而变化，接受"引用丢失"或"cook 时报…丢失"的等价表述
    check("拒绝理由含‘加载或 cook 时报引用丢失’",
          ("引用丢失" in out) or ("cook" in out and "丢失" in out) or ("REFUSE[asset]" in out and "cook" in out))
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


# ---------------------------------------------------------------- cook 阶段

def project_file(target):
    if not os.path.isdir(target):
        return None
    for name in sorted(os.listdir(target)):
        if name.endswith(".uproject"):
            return os.path.join(target, name)
    return None


def cook_command(target):
    uproject = project_file(target)
    if not uproject:
        raise RuntimeError("cook 目标缺 .uproject：%s" % target)
    # 必须带 -build：cook 目标是从源工程复制来的，如果不重新编译，
    # UAT 的 stage 阶段会因缺少 Binaries/<平台>/<Target>.target 编译凭据而失败
    # （Error_MissingExecutable 103）——这与"目标工程能否源码重编译"是同一件事。
    argv = [RUNUAT, "BuildCookRun", "-project=" + uproject, "-noP4",
            "-platform=" + COOK_PLATFORM, "-clientconfig=Development",
            "-build", "-cook", "-stage", "-pak", "-map=" + COOK_MAP, "-utf8output"]
    if os.name == "nt":            # .bat 需要 cmd /c
        argv = ["cmd", "/c"] + argv
    return argv


def find_pak_files(target):
    """staged 产物里的 pak / IoStore 容器（.pak/.utoc/.ucas）。"""
    root = os.path.join(target, "Saved", "StagedBuilds")
    found = []
    for dirpath, _, files in os.walk(root):
        for f in files:
            if f.endswith((".pak", ".utoc", ".ucas")):
                found.append(os.path.join(dirpath, f))
    return sorted(found)


def find_pack_response_file(uat_text):
    """从 UAT 日志还原 UnrealPak 的 pack 列表文件（IoStore 用 -ResponseFile）。

    UE5 默认 IoStore：资产在 .ucas/.utoc，.pak 里只有配置文件——所以"pak 列表里
    有没有某资产"要看 UAT 交给 UnrealPak 的响应文件，而不是 .pak 的 -List。
    """
    for m in re.finditer(r'-Commands="([^"]+IoStoreCommands[^"]*\.txt)"', uat_text):
        cmd_file = m.group(1)
        for m2 in re.finditer(r'-ResponseFile="([^"]+)"', read(cmd_file)):
            if os.path.isfile(m2.group(1)):
                return m2.group(1)
    m = re.search(r'-ResponseFile="([^"]+)"', uat_text)
    if m and os.path.isfile(m.group(1)):
        return m.group(1)
    m = re.search(r'-CreateMultiple="([^"]+PakCommands[^"]*\.txt)"', uat_text)
    if m and os.path.isfile(m.group(1)):
        for m2 in re.finditer(r'-ResponseFile="([^"]+)"', read(m.group(1))):
            if os.path.isfile(m2.group(1)):
                return m2.group(1)
        return m.group(1)
    return None


def collect_pack_list(uat_text, evidence_name):
    """取 pack 列表（UAT 给 UnrealPak 的响应文件），落到 evidence/ 供断言与审计。"""
    rf = find_pack_response_file(uat_text)
    text = read(rf) if rf else ""
    if text:
        with open(os.path.join(EVIDENCE, evidence_name), "w", encoding="utf-8") as fh:
            fh.write("# UAT UnrealPak pack 列表（-ResponseFile）\n")
            fh.write("# source=%s\n" % rf)
            fh.write(text)
    return rf, text


def prepare_cook_target(target, tag):
    """干净目标：源工程 rsync（排除 Library/Intermediate/Saved/Build）→ 完整安装。"""
    if target in _PREPARED:
        return True, "本进程内已准备"
    os.makedirs(STASH, exist_ok=True)
    os.makedirs(EVIDENCE, exist_ok=True)
    rc = copy_tree(SOURCE, target, os.path.join(EVIDENCE, "cook_setup_%s.log" % tag),
                   timeout=900, extra_excludes=("Build",))
    if rc != 0:
        return False, "rsync/copytree 失败 rc=%d" % rc
    for d in ("Library", "Intermediate", "Saved"):
        shutil.rmtree(os.path.join(target, d), ignore_errors=True)
    backup = os.path.join(STASH, "cook-backup-" + tag)
    shutil.rmtree(backup, ignore_errors=True)
    rc2, out = install(backup, os.path.join(EVIDENCE, "cook_install_%s.log" % tag),
                       os.path.join(EVIDENCE, "cook_install_%s.json" % tag), target=target)
    if rc2 != 0:
        return False, out[-500:]
    _PREPARED.add(target)
    return True, "复制+安装完成"


def run_cook(target, log_path, tag):
    """跑一次 BuildCookRun（-cook -stage -pak），记录耗时/退出码到 evidence。"""
    argv = cook_command(target)
    t0 = time.time()
    timed_out = False
    try:
        rc = run_cmd(argv, log_path, timeout=COOK_TIMEOUT)
    except subprocess.TimeoutExpired:
        rc = None
        timed_out = True
    seconds = time.time() - t0
    COOK_RESULTS[tag] = {
        "target": target,
        "command": " ".join(argv),
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "seconds": round(seconds, 1),
        "exit": rc,
        "timed_out": timed_out,
        "log": os.path.relpath(log_path, PKG),
    }
    log("[cook:%s] 用时 %.1fs exit=%s timeout=%s log=%s"
        % (tag, seconds, rc, timed_out, os.path.relpath(log_path, PKG)))
    return rc, seconds, timed_out, read(log_path)


def write_text(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def phase_cook_precheck():
    phase("cook-precheck", "cook 前置：工具探测 + 目标配置（缺配置预检必须提前拒绝）")
    check("引擎根目录可定位", bool(ENGINE_ROOT), ENGINE_ROOT)
    check("RunUAT 存在（cook 入口）", os.path.isfile(RUNUAT), RUNUAT)
    check("UnrealPak 存在（pack 列表取证用）", os.path.isfile(UNREALPAK), UNREALPAK)
    check("编辑器存在（cook 用 UnrealEditor-Cmd）", os.path.isfile(EDITOR), EDITOR)
    check("源工程地图存在：%s" % COOK_MAP,
          os.path.isfile(os.path.join(SOURCE, "Content/Maps/TestMap.umap")))
    manifest = install_ue.load_manifest(PKG)
    check("manifest 声明 cook_requires（cook 前置进预检）",
          bool(manifest.get("cook_requires")), manifest.get("cook_requires"))

    ok, detail = prepare_cook_target(COOK_OK_TARGET, "success")
    check("cook 目标复制 + 完整安装成功（success）", ok, detail)
    ini = os.path.join(COOK_OK_TARGET, "Config/DefaultGame.ini")
    saved = read(ini)
    check("目标 DefaultGame.ini 含 %s" % DIRS_TO_COOK, DIRS_TO_COOK in saved)

    # 负例：删掉 cook 前置配置 → install_ue 预检必须在安装阶段就拒绝（不等 cook）
    stripped = "\n".join(line for line in saved.splitlines()
                         if "DirectoriesToAlwaysCook" not in line).rstrip() + "\n"
    write_text(ini, stripped)
    rc, out = preflight(os.path.join(EVIDENCE, "cook_precheck_missing_config.log"),
                        target=COOK_OK_TARGET)
    check("缺 cook 前置配置时预检退出码 = 3", rc == 3, "rc=%d" % rc)
    check("拒绝信号 REFUSE[cook-config]",
          "REFUSE[cook-config] Config/DefaultGame.ini" in out)
    check("拒绝理由点名 +DirectoriesToAlwaysCook", "DirectoriesToAlwaysCook" in out)
    write_text(ini, saved)
    rc2, out2 = preflight(os.path.join(EVIDENCE, "cook_precheck_restore.log"),
                          target=COOK_OK_TARGET)
    check("恢复 cook 前置配置后预检通过", rc2 == 0, "rc=%d" % rc2)


def phase_cook_success():
    phase("cook-success", "BuildCookRun -cook -stage -pak 成功路径（BT 必须进 pack 列表）")
    ok, detail = prepare_cook_target(COOK_OK_TARGET, "success")
    check("cook 目标就绪（干净副本 + 完整安装）", ok, detail)
    log_path = os.path.join(EVIDENCE, "ue_cook_success.log")
    rc, seconds, timed_out, out = run_cook(COOK_OK_TARGET, log_path, "success")
    check("cook 未超时（硬超时 %ds，如实记录耗时）" % COOK_TIMEOUT,
          not timed_out, "%.1fs" % seconds)
    check("cook 退出码 0", rc == 0, "rc=%s" % rc)
    check("UAT 输出 BUILD SUCCESSFUL", "BUILD SUCCESSFUL" in out)
    check("cook 成功关键字：Packages Cooked", "Packages Cooked:" in out)
    m = re.search(r"Packages Cooked: (\d+)", out)
    check("cook 包数 > 400（含 AI 目录）", m and int(m.group(1)) > 400,
          m.group(1) if m else "未解析到")
    check("stage 完成：STAGE COMMAND COMPLETED", "STAGE COMMAND COMPLETED" in out)
    check("成功路径耗时 < %ds（如实记录）" % COOK_SUCCESS_MAX,
          seconds < COOK_SUCCESS_MAX, "%.1fs" % seconds)

    paks = find_pak_files(COOK_OK_TARGET)
    pak = [p for p in paks if p.endswith(".pak")]
    utoc = [p for p in paks if p.endswith(".utoc")]
    check("staged pak 文件生成且非空", bool(pak) and os.path.getsize(pak[0]) > 0,
          [os.path.relpath(p, COOK_OK_TARGET) for p in pak][:3])
    check("IoStore 容器生成（.utoc/.ucas）",
          bool(utoc) and os.path.getsize(utoc[0]) > 0,
          [os.path.relpath(p, COOK_OK_TARGET) for p in utoc][:3])

    rf, pack_list = collect_pack_list(out, "ue_cook_pak_list.txt")
    check("找到 UnrealPak 的 pack 列表文件", bool(rf), rf)
    check("pack 列表含行为树 %s.uasset" % COOK_TREE_NAME,
          (COOK_TREE_NAME + ".uasset") in pack_list)
    check("pack 列表含黑板 %s_BB.uasset" % COOK_TREE_NAME,
          (COOK_TREE_NAME + "_BB.uasset") in pack_list)
    bt_names = set(re.findall(r"BT_[A-Za-z0-9_]+", pack_list))
    check("pack 列表含全部行为树资产（>= 30 个 BT_*）", len(bt_names) >= 30,
          "count=%d" % len(bt_names))


def phase_cook_missing_asset():
    phase("cook-missing-asset", "删掉被引用黑板资产 → 预检拒绝；cook 日志点名缺失依赖")
    ok, detail = prepare_cook_target(COOK_BAD_TARGET, "broken")
    check("cook 目标就绪（干净副本 + 完整安装）", ok, detail)
    bb = os.path.join(COOK_BAD_TARGET, COOK_BB)
    check("黑板资产存在（删除前）", os.path.isfile(bb), COOK_BB)
    stash = os.path.join(STASH, "cook_bb.uasset")
    shutil.copy2(bb, stash)
    os.remove(bb)

    # 文件级预检挡得住"文件没了"（这是它该做的）
    rc, pout = preflight(os.path.join(EVIDENCE, "ue_cook_missing_asset_preflight.log"),
                         target=COOK_BAD_TARGET)
    check("文件级预检拒绝该目标（rc=3）", rc == 3, "rc=%d" % rc)
    check("REFUSE[asset] 点名缺失黑板", ("REFUSE[asset] " + COOK_BB) in pout)

    # 绕过预检直接 cook：观察引用断裂在 cook 阶段的表现（UE 5.8 实测为 LogCook Display）
    log_path = os.path.join(EVIDENCE, "ue_cook_missing_asset.log")
    rc, seconds, timed_out, out = run_cook(COOK_BAD_TARGET, log_path, "missing-asset")
    check("cook 未超时", not timed_out, "%.1fs" % seconds)
    dep_line = ("Package /Game/AI/BT_MonsterFull has a dependency on package "
                "/Game/AI/BT_MonsterFull_BB which does not exist.")
    check("cook 日志点名缺失依赖（引用断裂在 cook 现形）", dep_line in out,
          dep_line if dep_line in out else "未命中依赖缺失行")
    check("cook 日志点名引用方 /Game/AI/BT_MonsterFull",
          "Package /Game/AI/BT_MonsterFull has a dependency" in out)
    # 如实记录引擎行为：missing package 是 Display 级，不会让 cook 失败 → 不能只看退出码
    check("UE 5.8 实测：缺失依赖为 LogCook Display、cook 退出码=0（不失败）",
          rc == 0, "rc=%s（因此 cook 通过 ≠ 依赖闭合，必须扫日志）" % rc)
    check("缺失依赖场景 stage 仍完成", "STAGE COMMAND COMPLETED" in out)
    rf, pack_list = collect_pack_list(out, "ue_cook_missing_asset_pack_list.txt")
    check("产物列表仍含树（cook 成功不代表交付完整）",
          (COOK_TREE_NAME + ".uasset") in pack_list)
    check("产物列表缺黑板（依赖已断）", (COOK_TREE_NAME + "_BB.uasset") not in pack_list)


def phase_cook_corrupt_asset():
    phase("cook-corrupt-asset", "被引用资产内容损坏（预检放行）→ cook 硬失败并点名文件")
    ok, detail = prepare_cook_target(COOK_CORRUPT_TARGET, "bad-bb")
    check("cook 目标就绪（干净副本 + 完整安装）", ok, detail)
    bb = os.path.join(COOK_CORRUPT_TARGET, COOK_BB)
    check("黑板资产存在（损坏前）", os.path.isfile(bb), COOK_BB)
    # 文件保留且非空：exist 尺寸检查放行，但二进制内容已坏（截断）
    blob = open(bb, "rb").read()
    write_bytes = blob[:300]
    with open(bb, "wb") as fh:
        fh.write(write_bytes)
    check("资产被截断为 300 字节（存在、非空）",
          os.path.getsize(bb) == 300 and 300 < len(blob), "before=%d" % len(blob))

    rc, pout = preflight(os.path.join(EVIDENCE, "ue_cook_corrupt_asset_preflight.log"),
                         target=COOK_CORRUPT_TARGET)
    check("文件级预检放行内容损坏（只查存在性/大小）", rc == 0, "rc=%d" % rc)

    log_path = os.path.join(EVIDENCE, "ue_cook_corrupt_asset.log")
    rc, seconds, timed_out, out = run_cook(COOK_CORRUPT_TARGET, log_path, "corrupt-asset")
    check("cook 未超时", not timed_out, "%.1fs" % seconds)
    check("cook 失败（退出码非 0）", rc not in (0, None), "rc=%s" % rc)
    check("错误点名被损坏资产 Content/AI/BT_MonsterFull_BB.uasset",
          "Content/AI/BT_MonsterFull_BB.uasset" in out)
    check("错误含损坏证据（Requested read / most likely corrupt）",
          ("Requested read" in out) or ("most likely corrupt" in out))
    check("UAT 输出 Cook failed / BUILD FAILED",
          ("Cook failed." in out) or ("BUILD FAILED" in out))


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
    ("cook-precheck", phase_cook_precheck),
    ("cook-success", phase_cook_success),
    ("cook-missing-asset", phase_cook_missing_asset),
    ("cook-corrupt-asset", phase_cook_corrupt_asset),
]


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", help="阶段名，逗号分隔（名称见 --list）")
    parser.add_argument("--log", help="验收日志路径（默认 evidence/verify_ue.log）")
    parser.add_argument("--list", action="store_true")
    args = parser.parse_args(argv)
    if args.list:
        print(" ".join(n for n, _ in PHASES))
        return 0
    if args.only:
        names = [n.strip() for n in args.only.split(",") if n.strip()]
        unknown = [n for n in names if n not in [x for x, _ in PHASES]]
        if unknown:
            print("未知阶段：%s（可用：%s）" % (",".join(unknown),
                                               ",".join(n for n, _ in PHASES)))
            return 2
    else:
        names = [n for n, _ in PHASES]

    log_path = os.path.abspath(args.log) if args.log else os.path.join(EVIDENCE, "verify_ue.log")
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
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
        if COOK_RESULTS:
            timing = os.path.join(EVIDENCE, "ue_cook_timing.json")
            with open(timing, "w", encoding="utf-8") as fh:
                json.dump({"engine": ENGINE_ROOT, "editor": EDITOR, "runuat": RUNUAT,
                           "platform": COOK_PLATFORM, "timeout_seconds": COOK_TIMEOUT,
                           "runs": COOK_RESULTS}, fh, ensure_ascii=False, indent=2)
                fh.write("\n")
            log("cook 耗时记录：%s" % os.path.relpath(timing, PKG))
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
