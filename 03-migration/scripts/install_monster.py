#!/usr/bin/env python3
"""迁移包安装器：预检 → 备份 → 幂等安装 → 不变式校验 → 回滚。

设计目标（对应 SKILL.md 第 5 节第 7 层"独立交付"）：
  * 重复安装不产生重复资产/重复组件：内容一致时 written=0，不建新备份、不写副本；
  * 回滚以"安装前备份"为准，哈希回到安装前，受管但安装前不存在的文件被删除；
  * 缺依赖必须拒绝，而不是静默成功：预检失败时目标文件一个都不改。

依赖检查按类别给不同拒绝信号（payload / assembly / asset 三类 + 既有 dependency；
实测见 references/case-real-migration.md「依赖分类检测」）：
  * payload    包内受管文件缺失/哈希不符        → REFUSE[payload] <相对路径>
  * assembly   目标 Assets/**/*.cs 里找不到类型定义 → REFUSE[assembly] <类型名>
  * asset      目标缺少场景/控制器引用的资源     → REFUSE[asset] <资源相对路径>
  * dependency 其它必需依赖（场景、构建入口等）  → REFUSE[dependency] <依赖 id>

Usage:
    install_monster.py preflight
    install_monster.py install   --backup-dir DIR [--no-backup]
    install_monster.py rollback  --backup-dir DIR [--force]
    install_monster.py verify    --backup-dir DIR
    install_monster.py snapshot  --out FILE

Options:
    --package DIR   迁移包根目录（默认脚本上一级）
    --target DIR    目标工程（默认 /tmp/migrate-b）
    --report FILE   额外写一份 JSON 结果，供脚本断言
Exit codes:
    0 = 成功
    2 = 用法 / 路径 / 状态问题
    3 = 预检拒绝（缺依赖、包不完整、目标有同名副本）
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
    for key in ("files", "dependencies", "assembly_requires", "asset_requires"):
        if not isinstance(data.get(key), list) or not data[key]:
            die(EXIT_USAGE, f"清单缺少非空数组 {key}")
    for key in ("assembly_requires", "asset_requires"):
        bad = [v for v in data[key] if not isinstance(v, str) or not v.strip()]
        if bad:
            die(EXIT_USAGE, f"清单 {key} 必须是非空字符串数组，非法项: {bad[:3]}")
    return data


def managed_paths(manifest):
    return [f["path"] for f in manifest["files"]]


def payload_path(pkg, rel):
    return os.path.join(pkg, "install", "payload", rel)


# ---------------------------------------------------------------- 预检

def check_dependency(target, dep):
    chk = dep.get("check") or {}
    kind = chk.get("type")
    if kind == "unity_editor":
        # 跨平台：UNITY_BIN / UNITY_EDITOR_PATH 优先，否则用 unity_env.py 探测
        value = os.environ.get("UNITY_BIN", "").strip() or os.environ.get("UNITY_EDITOR_PATH", "").strip()
        if value and os.path.isfile(expand(value)):
            return True, expand(value)
        try:
            import unity_env
            mono = unity_env.find_mono()
            if mono and mono.get("editor"):
                return True, mono["editor"]
        except Exception:
            pass
        return False, "未找到 Unity 编辑器（设置 UNITY_EDITOR_PATH 或用 unity_env.py 探测）"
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


# 类型定义：class/struct/interface/enum 后跟名字。只做文本级判定，不解析 C#。
CS_TYPE_DECL = re.compile(r"\b(?:class|struct|interface|enum)\s+([A-Za-z_][A-Za-z0-9_]*)")


def defined_types(target):
    """扫描目标 Assets/**/*.cs，返回 {类型名: 定义所在文件（相对 target）}。

    为什么不看 Library/ScriptAssemblies：那是上一次编译的缓存，源码删了 DLL 里
    往往还留着类型名，用它做通过依据正好会放过"装完再炸"的场景。
    """
    found = {}
    assets = os.path.join(target, "Assets")
    if not os.path.isdir(assets):
        return found
    for root, dirs, files in os.walk(assets):
        dirs[:] = [d for d in dirs if d not in (MANAGED_MARK, "Library", "Temp", "obj")]
        for name in files:
            if not name.endswith(".cs"):
                continue
            path = os.path.join(root, name)
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    text = fh.read()
            except OSError:
                continue
            for match in CS_TYPE_DECL.finditer(text):
                found.setdefault(match.group(1), os.path.relpath(path, target))
    return found


def scan_duplicates(target, manifest):
    """受管文件在目标里出现第二份（不同路径的同名文件 / Unity 的 "name 1.ext"）即算重复资产。"""
    wanted = {}
    for f in manifest["files"]:
        rel = f["path"]
        if rel.endswith(".meta"):
            continue
        base = os.path.basename(rel)
        stem, ext = os.path.splitext(base)
        wanted[base] = (rel, stem, ext)
    dupes = []
    assets = os.path.join(target, "Assets")
    if not os.path.isdir(assets):
        return dupes
    for root, dirs, files in os.walk(assets):
        dirs[:] = [d for d in dirs if d not in (MANAGED_MARK, "Library", "Temp", "obj")]
        for name in files:
            for base, (rel, stem, ext) in wanted.items():
                numbered = re.fullmatch(re.escape(stem) + r" \d+" + re.escape(ext), name)
                if name != base and not numbered:
                    continue
                actual = os.path.relpath(os.path.join(root, name), target)
                if actual.replace(os.sep, "/") != rel:
                    dupes.append({"expected": rel, "found": actual})
    return dupes


def preflight(pkg, target, manifest):
    problems = []
    if not os.path.isdir(target):
        problems.append({"kind": "target", "id": "target-root",
                         "message": f"目标工程不存在：{target}"})
        return problems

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

    types = None
    for type_name in manifest["assembly_requires"]:
        if types is None:
            types = defined_types(target)
        if type_name not in types:
            problems.append({"kind": "assembly", "id": type_name,
                             "message": f"目标 Assets/**/*.cs 里找不到类型 {type_name} 的定义"
                                        f"（脚本程序集依赖缺失，装完会在运行时报类型/脚本解析失败）"})

    for rel in manifest["asset_requires"]:
        rel = expand(rel)
        if not os.path.exists(os.path.join(target, rel)):
            problems.append({"kind": "asset", "id": rel,
                             "message": f"目标缺少资源 {rel}"
                                        f"（场景/控制器引用的材质、贴图或控制器，装完会丢引用）"})

    for dep in manifest["dependencies"]:
        ok, detail = check_dependency(target, dep)
        if not ok and dep.get("required", True):
            problems.append({"kind": "dependency", "id": dep.get("id", "?"),
                             "message": f"缺少必需依赖 {detail}（{dep.get('why', '')}）"})

    for d in scan_duplicates(target, manifest):
        problems.append({"kind": "duplicate", "id": d["expected"],
                         "message": f"目标已有同名副本 {d['found']}，拒绝覆盖（先人工确认哪一份在被引用）"})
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
    for d in scan_duplicates(target, manifest):
        problems.append(f"安装后出现重复资产 {d['expected']} -> {d['found']}")
    return problems


# ---------------------------------------------------------------- 命令

def cmd_preflight(args, manifest):
    problems = preflight(args.package, args.target, manifest)
    if problems:
        report_problems(problems)
        result = {"command": "preflight", "ok": False, "problems": problems}
    else:
        print(f"PREFLIGHT OK dependencies={len(manifest['dependencies'])} "
              f"assemblies={len(manifest['assembly_requires'])} "
              f"assets={len(manifest['asset_requires'])} files={len(manifest['files'])}")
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

    print(f"INVARIANTS OK hashes={len(manifest['files'])}/{len(manifest['files'])} duplicates=0")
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
    parser.add_argument("--target", default=os.environ.get("MIGRATE_TARGET", "/tmp/migrate-b"))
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
