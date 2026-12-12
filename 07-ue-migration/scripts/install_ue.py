#!/usr/bin/env python3
"""UE 迁移包安装器：预检 → 备份 → 幂等安装 → 不变式校验 → 回滚。

设计目标（对应 SKILL.md 第 5 节第 7 层"独立交付"）：
  * 重复安装不产生重复资产：内容一致时 written=0，不建新备份、不写副本；
  * 回滚以"安装前备份"为准，哈希回到安装前，受管但安装前不存在的文件被删除；
  * 缺依赖必须拒绝，而不是静默成功：预检失败时目标文件一个都不改。

依赖检查按类别给不同拒绝信号（三类 + payload / dependency；
实测原文见 references/case-real-migration.md「三类依赖拒绝」）：
  * payload     包内受管文件缺失/哈希不符              → REFUSE[payload] <相对路径>
  * asset       目标缺少行为树引用的 .uasset/.umap      → REFUSE[asset] <资产路径>
  * module      目标缺模块（.uproject 声明 / Build.cs 及依赖 / 注册入口 / BT 任务类）
                                                        → REFUSE[module] <模块名/文件>
  * redirector  目标存在指向缺失目标的悬空 Redirector   → REFUSE[redirector] <路径> -> <目标>
  * cook-config 目标缺 cook 前置配置（DefaultGame.ini 的 +DirectoriesToAlwaysCook 等）
                                                        → REFUSE[cook-config] <配置文件>
  * dependency  其它必需依赖（工程文件、编辑器等）      → REFUSE[dependency] <依赖 id>

cook-config 来自 manifest 的 cook_requires：这类配置缺失时 cook 不一定报错（退出码仍 0），
但资产不会进 pak，问题会被拖到打包产物运行期才暴露。写在预检里，让用户安装阶段就知道。
实测（UE 5.8）：缺失 +DirectoriesToAlwaysCook=(Path="/Game/AI") 时 cook 成功但 pak 里
没有 Behavior Tree 资产，见 references/case-real-migration.md「Cook 实测」。

注意（UE 与 Unity 的关键差异）：
  * .uasset/.umap 是二进制，不能 grep。asset 预检做"目标磁盘存在性 + 非空"判定；
    引用的权威解析在引擎内由 scripts/deps_report.py（Asset Registry）完成。
  * module 预检扫的是目标源码（.uproject / Build.cs / 模块 .cpp/.h），不是
    目标 Binaries/ 里的 dylib——dylib 是上一次编译的缓存，源码删了符号往往还在，
    用它当通过依据会放过"装完再编译/加载才炸"的场景。
  * redirector 预检扫目标 Content 的 uasset 字节：识别 ObjectRedirector 导出类，
    提取其目标包路径，目标资产在磁盘上缺失即判悬空。

Usage:
    install_ue.py preflight
    install_ue.py install   --backup-dir DIR [--no-backup]
    install_ue.py rollback  --backup-dir DIR [--force]
    install_ue.py verify    --backup-dir DIR
    install_ue.py snapshot  --out FILE

Options:
    --package DIR   迁移包根目录（默认脚本上一级）
    --target DIR    目标工程（默认 /tmp/ue-mig-b）
    --report FILE   额外写一份 JSON 结果，供脚本断言
Exit codes:
    0 = 成功
    2 = 用法 / 路径 / 状态问题
    3 = 预检拒绝（缺 asset / module / redirector / payload / dependency）
    4 = 安装后不变式失败
    5 = 回滚后哈希与备份不符
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime

EXIT_OK, EXIT_USAGE, EXIT_REFUSED, EXIT_INVARIANT, EXIT_ROLLBACK = 0, 2, 3, 4, 5
MANAGED_MARK = ".migration"

# redirector 识别：uasset 导出类的类名以 FName 形式存在名字表里（ASCII 可见）
REDIRECTOR_CLASS_MARK = b"ObjectRedirector"
# 目标包路径：/Game/... 形式的 ASCII 串（redirector 的导入表里是目标包路径）
DEST_PATH_RE = re.compile(rb"/Game/[A-Za-z0-9_/\-\.]+")


# ---------------------------------------------------------------- 基础工具

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def expand(value):
    """展开 ${VAR} / ${VAR:-default}；环境变量缺失且无默认值时保留原样。"""
    def repl(m):
        name, _, default = m.group(1).partition(":-")
        return os.environ.get(name, default if _ else m.group(0))
    return re.sub(r"\$\{([^}]+)\}", repl, value)


def die(code, msg):
    print(msg)
    sys.exit(code)


def load_manifest(pkg):
    path = os.path.join(pkg, "install", "manifest.json")
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except OSError as exc:
        die(EXIT_USAGE, f"读不到清单 {path}: {exc}")
    except json.JSONDecodeError as exc:
        die(EXIT_USAGE, f"清单 JSON 非法: {exc}")
    for key in ("files", "asset_requires", "module_requires"):
        if not isinstance(data.get(key), list) or not data[key]:
            die(EXIT_USAGE, f"清单缺少非空数组 {key}")
    return data


def managed_paths(manifest):
    return [f["path"] for f in manifest["files"]]


def payload_path(pkg, rel):
    return os.path.join(pkg, "install", "payload", rel)


def project_file(target):
    """目标工程根下的 .uproject（第一个即可）。"""
    if not os.path.isdir(target):
        return None
    for name in os.listdir(target):
        if name.endswith(".uproject"):
            return os.path.join(target, name)
    return None


# ---------------------------------------------------------------- 预检：payload

def check_payload(pkg, manifest):
    problems = []
    for f in manifest["files"]:
        rel = f["path"]
        src = payload_path(pkg, rel)
        if not os.path.isfile(src):
            problems.append({"kind": "payload", "id": rel,
                             "message": f"包内缺少文件 install/payload/{rel}"})
            continue
        digest = sha256(src)
        if f.get("sha256") and digest != f["sha256"]:
            problems.append({"kind": "payload", "id": rel,
                             "message": f"包内文件哈希不符（清单 {f['sha256'][:12]}…，实际 {digest[:12]}…）"})
    return problems


# ---------------------------------------------------------------- 预检：asset

def check_assets(target, manifest):
    problems = []
    for rel in manifest["asset_requires"]:
        rel = expand(rel)
        path = os.path.join(target, rel)
        if not os.path.isfile(path) or os.path.getsize(path) == 0:
            problems.append({"kind": "asset", "id": rel,
                             "message": f"目标缺少资源 {rel}（行为树/任务引用的 .uasset/.umap，"
                                        f"装完会在加载或 cook 时报引用丢失）"})
    return problems


# ---------------------------------------------------------------- 预检：module

def read_uproject_modules(target):
    """读目标 .uproject 的 Modules 段（名字 → 条目）。"""
    uproj = project_file(target)
    if not uproj:
        return None, []
    try:
        with open(uproj, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return uproj, []
    modules = {}
    for m in data.get("Modules", []):
        if isinstance(m, dict) and m.get("Name"):
            modules[m["Name"]] = m
    return uproj, modules


def uclass_types_in_file(path):
    """UCLASS 后的类名集合（文本级；对应 BT 任务/服务/装饰器注册）。
    返回时同时保留原名与去 U/A 前缀的形式（UE 类名约定 U/A 前缀）。"""
    found = set()
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return found
    for m in re.finditer(r"\bUCLASS\s*\([^)]*\)\s*\n?\s*(?:class\s+)?\w*\s*([A-Za-z_][A-Za-z0-9_]*)",
                         text, re.M | re.S):
        name = m.group(1)
        found.add(name)
        if len(name) > 1 and name[0] in ("U", "A"):
            found.add(name[1:])
    return found


def check_modules(target, manifest):
    problems = []
    uproj, modules = read_uproject_modules(target)
    if uproj is None:
        problems.append({"kind": "module", "id": "<project>",
                         "message": f"目标没有 .uproject（{target}），无法核对模块声明"})
        return problems
    for mod in manifest["module_requires"]:
        name = mod["name"]
        if name not in modules:
            problems.append({"kind": "module", "id": name,
                             "message": f"目标 .uproject 未声明模块 {name}（代码依赖缺失，"
                                        f"装完会在启动时直接找不到模块）"})
            continue
        build_cs = mod.get("build_cs") or f"Source/{name}/{name}.Build.cs"
        path = os.path.join(target, build_cs)
        if not os.path.isfile(path):
            problems.append({"kind": "module", "id": name,
                             "message": f"目标缺少 {build_cs}（模块 {name} 的编译入口缺失，"
                                        f"装完会在 Build 时报模块不存在）"})
            continue
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                build_text = fh.read()
        except OSError:
            build_text = ""
        for dep in mod.get("build_deps", []):
            if not re.search(r"[\"']" + re.escape(dep) + r"[\"']", build_text):
                problems.append({"kind": "module", "id": name,
                                 "message": f"{build_cs} 缺少依赖模块 {dep}（模块 {name} "
                                            f"编译或链接会失败）"})
        for reg in mod.get("registration", []):
            rfile = os.path.join(target, reg["file"])
            if not os.path.isfile(rfile):
                problems.append({"kind": "module", "id": name,
                                 "message": f"目标缺少注册入口文件 {reg['file']}（模块 {name} "
                                            f"的注册代码缺失）"})
                continue
            try:
                with open(rfile, encoding="utf-8", errors="replace") as fh:
                    rtext = fh.read()
            except OSError:
                rtext = ""
            if reg.get("contains") and reg["contains"] not in rtext:
                problems.append({"kind": "module", "id": name,
                                 "message": f"注册入口 {reg['file']} 缺少 {reg['contains']}"
                                            f"（模块 {name} 不会被加载，装完 BT 任务类不存在）"})
        for task in mod.get("bt_tasks", {}).get("required", []):
            found = False
            for root, _, files in os.walk(os.path.join(target, "Source", name)):
                for fname in files:
                    if fname.endswith(".h") and task in uclass_types_in_file(os.path.join(root, fname)):
                        found = True
                        break
                if found:
                    break
            if not found:
                problems.append({"kind": "module", "id": name,
                                 "message": f"目标源码里找不到 BT 任务类 {task} 的 UCLASS 注册"
                                            f"（模块 {name} 缺行为节点，装完行为树节点会缺失）"})
    return problems


# ---------------------------------------------------------------- 预检：redirector

def scan_redirectors(target):
    """扫目标 Content 的 uasset/umap 字节，找悬空 Redirector。

    Redirector 是移动/改名资产后留下的重定向器（UObjectRedirector），其目标路径
    记录在导入表里（ASCII 可见）。目标资产文件缺失 → 引用悬空。
    返回 [{"redirector": 自身路径, "destination": 目标包路径}, ...]
    """
    dangling = []
    content = os.path.join(target, "Content")
    if not os.path.isdir(content):
        return dangling
    for root, dirs, files in os.walk(content):
        dirs[:] = [d for d in dirs if d not in (MANAGED_MARK, "Collections", "Developers")]
        for fname in files:
            if not (fname.endswith(".uasset") or fname.endswith(".umap")):
                continue
            path = os.path.join(root, fname)
            try:
                with open(path, "rb") as fh:
                    blob = fh.read()
            except OSError:
                continue
            if REDIRECTOR_CLASS_MARK not in blob:
                continue
            own = os.path.relpath(path, target).replace(os.sep, "/")
            own_pkg = "/Game/" + own[len("Content/"):-len(os.path.splitext(fname)[1])]
            seen = set()
            for m in DEST_PATH_RE.finditer(blob):
                dest = m.group(0).decode("ascii", "replace")
                # 对象路径形式 "/Game/.../Pkg.ObjName" → 归一为包路径 "/Game/.../Pkg"
                if "." in dest:
                    head, tail = dest.rsplit(".", 1)
                    if tail and head.rsplit("/", 1)[-1] == tail:
                        dest = head
                if dest == own_pkg or dest in seen:
                    continue
                seen.add(dest)
                rel = dest[len("/Game/"):] + ".uasset"
                dst_file = os.path.join(content, rel)
                if os.path.isfile(dst_file) and os.path.getsize(dst_file) > 0:
                    continue
                if os.path.isfile(os.path.join(content, rel[:-len(".uasset")] + ".umap")):
                    continue
                dangling.append({"redirector": own, "destination": dest})
    return dangling


def check_redirectors(target):
    problems = []
    for d in scan_redirectors(target):
        problems.append({"kind": "redirector", "id": d["redirector"],
                         "message": f"目标存在悬空重定向器 {d['redirector']} -> {d['destination']}"
                                    f"（目标资产缺失，旧路径的引用会在加载/cook 时解析失败）"})
    return problems


# ---------------------------------------------------------------- 预检：cook 前置

def check_cook_requirements(target, manifest):
    """cook / 打包前置检查（cook_requires）。

    这类前置的共同点：文件级预检期就能判，但缺了以后 cook 未必报错——会一路带病
    打包到运行期才炸。目前支持：

      * config_contains：目标配置文件里必须出现的行。
        典型：DefaultGame.ini 的 +DirectoriesToAlwaysCook=(Path="/Game/AI")。
        运行期用字符串路径加载的资产不是关卡硬引用，不写这行 cook 不会打包它们，
        且 cook 自身返回成功（本仓库真实踩坑，见 references/case-real-migration.md）。
      * tool_exists：cook 工具存在性（可选，路径可用 ${VAR} 展开）。
    """
    problems = []
    for req in manifest.get("cook_requires", []):
        kind = req.get("type")
        rel = req.get("path", "")
        path = expand(rel) if os.path.isabs(expand(rel)) else os.path.join(target, expand(rel))
        if kind == "config_contains":
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    text = fh.read()
            except OSError:
                text = ""
            needle = req.get("contains", "")
            if not needle or needle not in text:
                problems.append({
                    "kind": req.get("refuse_kind", "cook-config"),
                    "id": rel,
                    "message": f"目标 {rel} 缺少 cook 前置配置 {needle!r}"
                               f"（{req.get('why', '')}）——该配置缺失时 cook 可能仍成功，"
                               f"但对应资产不会进 pak，问题会拖到打包产物运行期才暴露",
                })
        elif kind == "tool_exists":
            if not os.path.exists(path):
                problems.append({
                    "kind": "cook-tool",
                    "id": req.get("id", rel),
                    "message": f"缺少 cook 工具 {path}（{req.get('why', '')}）",
                })
    return problems


# ---------------------------------------------------------------- 预检：其它依赖

def check_dependency(target, dep):
    chk = dep.get("check") or {}
    kind = chk.get("type")
    if kind == "ue_editor":
        value = os.environ.get("UE_BIN", "").strip() or os.environ.get("UE_EDITOR_CMD", "").strip()
        if value and os.path.isfile(expand(value)):
            return True, expand(value)
        # 兜底：复用同包 ue_env 的跨平台探测（环境变量 / 常见安装目录）
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import ue_env  # noqa: E402
            found = ue_env.find_ue()
            if found and found.get("editor") and os.path.isfile(found["editor"]):
                return True, found["editor"]
        except Exception:
            pass
        return False, "未找到 UnrealEditor-Cmd（设置 UE_BIN 环境变量）"
    raw = chk.get("path", "")
    path = os.path.join(target, expand(raw)) if not os.path.isabs(expand(raw)) else expand(raw)
    if kind in ("file_exists", "dir_exists", "path_exists"):
        ok = {
            "file_exists": os.path.isfile(path),
            "dir_exists": os.path.isdir(path),
            "path_exists": os.path.exists(path),
        }[kind]
        return ok, path
    if kind == "text_contains":
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                ok = expand(chk.get("contains", "")) in fh.read()
        except OSError:
            ok = False
        return ok, path
    return False, f"未知检查类型 {kind}"


# ---------------------------------------------------------------- 预检入口

def preflight(pkg, target, manifest):
    problems = []
    if not os.path.isdir(target):
        problems.append({"kind": "target", "id": "target-root",
                         "message": f"目标工程不存在：{target}"})
        return problems

    problems += check_payload(pkg, manifest)
    problems += check_assets(target, manifest)
    problems += check_modules(target, manifest)
    problems += check_redirectors(target)
    problems += check_cook_requirements(target, manifest)

    for dep in manifest.get("dependencies", []):
        ok, detail = check_dependency(target, dep)
        if not ok and dep.get("required", True):
            problems.append({"kind": "dependency", "id": dep.get("id", "?"),
                             "message": f"缺少必需依赖 {detail}（{dep.get('why', '')}）"})
    return problems


def report_problems(problems):
    for p in problems:
        print(f"REFUSE[{p['kind']}] {p['id']}: {p['message']}")
    print(f"PREFLIGHT FAILED problems={len(problems)}；拒绝安装，目标未被修改")


# ---------------------------------------------------------------- 备份

def backup_state(pkg, target, manifest, backup_dir):
    if os.path.exists(backup_dir) and os.listdir(backup_dir):
        die(EXIT_USAGE, f"备份目录已存在且非空，拒绝覆盖：{backup_dir}")
    os.makedirs(os.path.join(backup_dir, "files"), exist_ok=True)
    entries = []
    for rel in managed_paths(manifest):
        dst = os.path.join(target, rel)
        existed = os.path.isfile(dst)
        entry = {"path": rel, "existed": existed,
                 "sha256": sha256(dst) if existed else None,
                 "size": os.path.getsize(dst) if existed else 0}
        if existed:
            copy = os.path.join(backup_dir, "files", rel)
            os.makedirs(os.path.dirname(copy), exist_ok=True)
            shutil.copy2(dst, copy)
        entries.append(entry)
    payload = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "target": os.path.abspath(target),
        "manifest_sha256": sha256(os.path.join(pkg, "install", "manifest.json")),
        "entries": entries,
    }
    with open(os.path.join(backup_dir, "backup.json"), "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    return payload


def read_backup(backup_dir):
    path = os.path.join(backup_dir, "backup.json")
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except OSError as exc:
        die(EXIT_USAGE, f"读不到备份清单 {path}: {exc}")
    except json.JSONDecodeError as exc:
        die(EXIT_USAGE, f"备份清单 JSON 非法: {exc}")


# ---------------------------------------------------------------- 写入

def atomic_write(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".mig-", dir=os.path.dirname(dst))
    try:
        with os.fdopen(fd, "wb") as out, open(src, "rb") as inp:
            shutil.copyfileobj(inp, out)
        shutil.copymode(src, tmp)
        os.replace(tmp, dst)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def install_files(pkg, target, manifest):
    written = unchanged = 0
    for f in manifest["files"]:
        rel = f["path"]
        src = payload_path(pkg, rel)
        dst = os.path.join(target, rel)
        if os.path.isfile(dst) and sha256(dst) == f["sha256"]:
            unchanged += 1
            continue
        atomic_write(src, dst)
        written += 1
    return written, unchanged


def installed_problems(target, manifest):
    problems = []
    for f in manifest["files"]:
        dst = os.path.join(target, f["path"])
        if not os.path.isfile(dst):
            problems.append(f"安装后缺少 {f['path']}")
        elif sha256(dst) != f["sha256"]:
            problems.append(f"安装后哈希不符 {f['path']}")
    for d in scan_redirectors(target):
        problems.append(f"安装后出现悬空重定向器 {d['redirector']} -> {d['destination']}")
    return problems


# ---------------------------------------------------------------- 命令

def cmd_preflight(args, manifest):
    problems = preflight(args.package, args.target, manifest)
    if problems:
        report_problems(problems)
        result = {"command": "preflight", "ok": False, "problems": problems}
    else:
        print(f"PREFLIGHT OK files={len(manifest['files'])} assets={len(manifest['asset_requires'])} "
              f"modules={len(manifest['module_requires'])} "
              f"cook_requires={len(manifest.get('cook_requires', []))} redirectors=0")
        result = {"command": "preflight", "ok": True, "problems": []}
    return result, (EXIT_OK if not problems else EXIT_REFUSED)


def cmd_install(args, manifest):
    problems = preflight(args.package, args.target, manifest)
    if problems:
        report_problems(problems)
        return {"command": "install", "ok": False, "problems": problems}, EXIT_REFUSED

    backup_dir = args.backup_dir or os.path.join(
        args.target, MANAGED_MARK, "backup-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    backup_info = None
    if not args.no_backup:
        backup_state(args.package, args.target, manifest, backup_dir)
        backup_info = read_backup(backup_dir)
        existing = sum(1 for e in backup_info["entries"] if e["existed"])
        print(f"BACKUP {backup_dir} entries={len(backup_info['entries'])} existing={existing}")

    written, unchanged = install_files(args.package, args.target, manifest)
    print(f"INSTALL written={written} unchanged={unchanged} total={written + unchanged}")

    problems = installed_problems(args.target, manifest)
    if problems:
        for p in problems:
            print(f"INVARIANT FAIL {p}")
        return {"command": "install", "ok": False, "written": written,
                "unchanged": unchanged, "problems": problems}, EXIT_INVARIANT

    print(f"INVARIANTS OK hashes={len(manifest['files'])}/{len(manifest['files'])} redirectors=0")
    result = {
        "command": "install", "ok": True, "target": os.path.abspath(args.target),
        "backup_dir": None if args.no_backup else os.path.abspath(backup_dir),
        "written": written, "unchanged": unchanged, "total": written + unchanged,
        "problems": [],
    }
    print(f"RESULT ok command=install written={written} unchanged={unchanged}")
    return result, EXIT_OK


def cmd_rollback(args, manifest):
    backup_dir = args.backup_dir
    if not backup_dir:
        die(EXIT_USAGE, "rollback 必须指定 --backup-dir")
    info = read_backup(backup_dir)

    current_manifest_sha = sha256(os.path.join(args.package, "install", "manifest.json"))
    if info.get("manifest_sha256") and info["manifest_sha256"] != current_manifest_sha and not args.force:
        die(EXIT_ROLLBACK, "备份记录的包指纹与当前包不一致，拒绝回滚（确认后用 --force）")

    restored = removed = 0
    for entry in info["entries"]:
        rel, dst = entry["path"], os.path.join(args.target, entry["path"])
        if entry["existed"]:
            src = os.path.join(backup_dir, "files", rel)
            if not os.path.isfile(src):
                die(EXIT_ROLLBACK, f"备份里缺少 {rel}，无法回滚")
            atomic_write(src, dst)
            if sha256(dst) != entry["sha256"]:
                die(EXIT_ROLLBACK, f"回滚后哈希不符 {rel}")
            restored += 1
        elif os.path.isfile(dst):
            os.remove(dst)
            removed += 1

    print(f"ROLLBACK RESTORED restored={restored} removed={removed}")

    mismatched = []
    for entry in info["entries"]:
        dst = os.path.join(args.target, entry["path"])
        if entry["existed"]:
            if not os.path.isfile(dst) or sha256(dst) != entry["sha256"]:
                mismatched.append(entry["path"])
        elif os.path.isfile(dst):
            mismatched.append(entry["path"] + "（应不存在）")
    if mismatched:
        for m in mismatched:
            print(f"ROLLBACK FAIL {m}")
        return {"command": "rollback", "ok": False, "mismatched": mismatched}, EXIT_ROLLBACK

    print(f"ROLLBACK VERIFY OK hashes={len(info['entries'])}/{len(info['entries'])}")
    return {"command": "rollback", "ok": True, "restored": restored, "removed": removed,
            "backup_dir": os.path.abspath(backup_dir)}, EXIT_OK


def cmd_verify(args, manifest):
    info = read_backup(args.backup_dir)
    mismatched = []
    for entry in info["entries"]:
        dst = os.path.join(args.target, entry["path"])
        if entry["existed"]:
            if not os.path.isfile(dst) or sha256(dst) != entry["sha256"]:
                mismatched.append(entry["path"])
        elif os.path.isfile(dst):
            mismatched.append(entry["path"] + "（应不存在）")
    if mismatched:
        for m in mismatched:
            print(f"VERIFY FAIL {m}")
        return {"command": "verify", "ok": False, "mismatched": mismatched}, EXIT_ROLLBACK
    print(f"VERIFY OK hashes={len(info['entries'])}/{len(info['entries'])}")
    return {"command": "verify", "ok": True}, EXIT_OK


def cmd_snapshot(args, manifest):
    if not args.out:
        die(EXIT_USAGE, "snapshot 必须指定 --out")
    data = {}
    for rel in managed_paths(manifest):
        path = os.path.join(args.target, rel)
        data[rel] = sha256(path) if os.path.isfile(path) else None
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump({"target": os.path.abspath(args.target), "files": data}, fh,
                  ensure_ascii=False, indent=2, sort_keys=True)
        fh.write("\n")
    print(f"SNAPSHOT {args.out} files={len(data)}")
    return {"command": "snapshot", "ok": True, "out": os.path.abspath(args.out)}, EXIT_OK


def main(argv):
    parser = argparse.ArgumentParser(add_help=True)
    parser.add_argument("command", choices=["preflight", "install", "rollback", "verify", "snapshot"])
    parser.add_argument("--package", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    parser.add_argument("--target", default=os.environ.get("UE_MIGRATE_TARGET", "/tmp/ue-mig-b"))
    parser.add_argument("--backup-dir")
    parser.add_argument("--no-backup", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--report")
    parser.add_argument("--out")
    args = parser.parse_args(argv[1:])

    args.package = os.path.abspath(args.package)
    args.target = os.path.abspath(args.target)
    manifest = load_manifest(args.package)

    handler = {
        "preflight": cmd_preflight,
        "install": cmd_install,
        "rollback": cmd_rollback,
        "verify": cmd_verify,
        "snapshot": cmd_snapshot,
    }[args.command]
    result, code = handler(args, manifest)

    if args.report:
        result["exit"] = code
        with open(args.report, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv))
