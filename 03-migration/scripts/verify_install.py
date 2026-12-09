#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_install.py —— 迁移包"重复安装 / 回滚 / 依赖分类拒绝"实测（跨平台）。

这是 verify_install.sh 的纯 Python 标准库实现，断言、实验顺序、输出格式保持一致。
Windows / macOS / Linux 都能跑；Unity 路径由 scripts/unity_env.py 探测。

五次实验，全部落在目标工程上（默认 /tmp/migrate-b），每步改前先备份：

  EXP-1 重复安装
    目标先漂移（skill_a 伤害 10→7）→ 安装 #1 覆盖同名文件 → 安装 #2 幂等。
    断言：哈希回到基线；安装 #2 written=0；受管资产全局唯一；场景里每个
          组件只有 1 个；播放器日志伤害仍是 10。

  EXP-2 回滚
    安装（留安装前备份）→ 把技能伤害 10 改成 99 → 构建播放器取证
    → 用备份回滚 → 断言 30 个受管文件哈希回到安装前、伤害回到 10。

  EXP-3 失败场景（缺依赖必须拒绝，不能静默成功）
    a) 包内缺一个依赖文件      → 预检拒绝，目标零改动；
    b) 目标缺一个必需依赖（场景）→ 预检拒绝，目标零改动；
    c) 目标已有同名副本        → 预检拒绝，目标零改动。

  EXP-4 脚本程序集依赖
    移走目标 BtUnityAgent.cs / BtRunnerBehaviour.cs → 目标 Assets/**/*.cs
    里不再有对应类型定义 → 必须 REFUSE[assembly] <类型名>。

  EXP-5 资源引用依赖
    移走目标 Monster.controller / 9CG_Archer.fbx → 必须 REFUSE[asset] <资源路径>。

两种数据源（报告开头会显著标注是哪一种）：

  A. 真实工程模式（MIGRATE_SOURCE / MIGRATE_TARGET 至少设置一个）
     目标必须已处于"迁移后基线"（skill_a 伤害 10）；目标不存在时先跑
     scripts/bootstrap_target.py 从源工程重建。断言跑在真实工程上。

  B. 内置合成工程模式（两个环境变量都不设，默认）
     把 fixtures/minimal-project/（最小 Unity 工程，可被 Unity 正常打开）
     复制到临时目录当源和目标，再叠加 fixtures/verify-harness/ 的合成验收
     场景/构建入口，然后安装迁移包装成基线，跑完全相同的 88 条断言。
     这是"安装器行为"的可复现验收，**不是**真实项目验收：结果不写入
     evidence/ 下的真实工程证据日志，报告里明确标注"合成，非真实项目"。

用法：
    python scripts/verify_install.py                     # 内置合成工程（默认）
    MIGRATE_TARGET=/tmp/migrate-b MIG_SCRATCH=/tmp/mig-verify \
      UNITY_EDITOR_PATH="/Applications/Unity/Hub/Editor/2022.3.62f3c1/Unity.app/Contents/MacOS/Unity" \
      python3 scripts/verify_install.py                  # 真实工程

退出码：0 = 全部断言通过；1 = 有断言失败（失败项逐条打印，目标会被还原到基线）
证据：  evidence/install_rollback.log（仅真实工程模式写入，全量断言，入库）
        evidence/install_depclasses.log（仅真实工程模式写入，同一次运行，依赖分类检测专项证据）
        $MIG_SCRATCH/logs/*.log（原始 Unity / 播放器日志，体积大，不入库）
        $MIG_SCRATCH/run-*/verify_install.log（每次运行都写，合成模式也写）
"""

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import traceback
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)

# 数据源选择：两个环境变量都为空 → 内置合成工程；任一非空 → 真实工程（保持旧行为）。
SOURCE_ENV = os.environ.get("MIGRATE_SOURCE", "").strip()
TARGET_ENV = os.environ.get("MIGRATE_TARGET", "").strip()
SYNTHETIC = not SOURCE_ENV and not TARGET_ENV
FIXTURE = os.path.join(PKG, "fixtures", "minimal-project")
HARNESS = os.path.join(PKG, "fixtures", "verify-harness")
SOURCE = os.path.abspath(os.path.expanduser(SOURCE_ENV or "/tmp/archer-unity"))
TARGET = os.path.abspath(os.path.expanduser(TARGET_ENV or "/tmp/migrate-b"))
SCRATCH = os.path.abspath(os.path.expanduser(os.environ.get("MIG_SCRATCH", "/tmp/mig-verify")))
LOGS = os.path.join(SCRATCH, "logs")
RUN_ID = datetime.now().strftime("%Y%m%d-%H%M%S")
RUN = os.path.join(SCRATCH, "run-" + RUN_ID)
if os.name == "nt":
    PLAYER = os.path.join(SCRATCH, "player", "archer-player.exe")
else:
    PLAYER = os.path.join(SCRATCH, "player", "archer-player.app" if sys.platform == "darwin" else "archer-player")
if os.environ.get("MIG_PLAYER_PATH"):
    PLAYER = os.path.abspath(os.path.expanduser(os.environ["MIG_PLAYER_PATH"]))

LOG = os.path.join(PKG, "evidence", "install_rollback.log")
DEP_LOG = os.path.join(PKG, "evidence", "install_depclasses.log")
RUN_LOG = os.path.join(RUN, "verify_install.log")
RUN_DEP_LOG = os.path.join(RUN, "install_depclasses.log")

# 目标工程内路径。合成模式下 TARGET 在 Verifier.prepare_synthetic() 里被换成临时
# 目录，因此这里只放占位初始值，并统一由 bind_target() 重新绑定。
SKILL_A = SCENE = SCENE_HIDDEN = DUP_FILE = ""
AGENT_CS = AGENT_HIDDEN = RUNNER_CS = RUNNER_HIDDEN = ""
CONTROLLER = CONTROLLER_HIDDEN = MODEL_FBX = MODEL_FBX_HIDDEN = ""


def bind_target(path):
    """绑定目标工程路径；真实/合成两种模式都走这里，避免全局常量指向旧目录。"""
    global TARGET, SKILL_A, SCENE, SCENE_HIDDEN, DUP_FILE
    global AGENT_CS, AGENT_HIDDEN, RUNNER_CS, RUNNER_HIDDEN
    global CONTROLLER, CONTROLLER_HIDDEN, MODEL_FBX, MODEL_FBX_HIDDEN
    TARGET = os.path.abspath(path)
    SKILL_A = os.path.join(TARGET, "Assets", "Resources", "Skills", "skill_a.json")
    SCENE = os.path.join(TARGET, "Assets", "Scenes", "MultiSkill.unity")
    SCENE_HIDDEN = SCENE + ".hidden-for-test"
    DUP_FILE = os.path.join(TARGET, "Assets", "Resources", "Skills", "skill_a 1.json")
    AGENT_CS = os.path.join(TARGET, "Assets", "Scripts", "Runtime", "BtUnityAgent.cs")
    AGENT_HIDDEN = AGENT_CS + ".hidden-for-test"
    RUNNER_CS = os.path.join(TARGET, "Assets", "Scripts", "Runtime", "BtRunnerBehaviour.cs")
    RUNNER_HIDDEN = RUNNER_CS + ".hidden-for-test"
    CONTROLLER = os.path.join(TARGET, "Assets", "Archer", "Monster.controller")
    CONTROLLER_HIDDEN = CONTROLLER + ".hidden-for-test"
    MODEL_FBX = os.path.join(TARGET, "Assets", "Archer", "9CG_Archer.fbx")
    MODEL_FBX_HIDDEN = MODEL_FBX + ".hidden-for-test"


bind_target(TARGET)


# ============================================================================
# 基础工具
# ============================================================================

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_text(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def jget(path, key, default=""):
    try:
        value = load_json(path).get(key, default)
    except (OSError, ValueError):
        return default
    return "" if value is None else value


def count_line(path, pattern):
    try:
        text = read_text(path)
    except OSError:
        return 0
    return sum(1 for line in text.splitlines() if re.search(pattern, line))


def skill_damage(path):
    data = load_json(path)
    for phase in data.get("phases", []):
        for evt in phase.get("events", []):
            if evt.get("type") == "hitbox":
                return str(evt["args"]["damage"])
    return "NO-HITBOX"


def set_skill_damage(path, old, new):
    text = read_text(path)
    old_token = '"damage": %s' % old
    new_token = '"damage": %s' % new
    n = text.count(old_token)
    if n != 1:
        print("替换次数异常: %d" % n)
        return False
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text.replace(old_token, new_token))
    return True


def damage_for(log_path, wanted_skill):
    current = None
    try:
        lines = read_text(log_path).splitlines()
    except OSError:
        return ""
    for line in lines:
        if line.startswith("[BT] skill start "):
            current = line.split()
            current = current[3] if len(current) > 3 else ""
        elif line.startswith("[BT] dummy took "):
            value = line[len("[BT] dummy took "):].split(",")[0].strip()
            if current == wanted_skill:
                return value
    return ""


def managed_total():
    return len(load_json(os.path.join(PKG, "install", "manifest.json"))["files"])


def count_managed_copies(target, pkg):
    manifest = load_json(os.path.join(pkg, "install", "manifest.json"))
    wanted = {}
    for item in manifest["files"]:
        wanted.setdefault(os.path.basename(item["path"]), []).append(item["path"])
    issues = []
    assets = os.path.join(target, "Assets")
    for base, rels in wanted.items():
        for root, _dirs, names in os.walk(assets):
            if base in names:
                actual = os.path.relpath(os.path.join(root, base), target).replace(os.sep, "/")
                if actual not in rels:
                    issues.append("%s -> %s" % (rels[0], actual))
    for item in issues[:5]:
        print("    重复资产: " + item)
    return len(issues)


def same_snapshot(a, b):
    try:
        left = load_json(a)["files"]
        right = load_json(b)["files"]
    except (OSError, ValueError, KeyError) as exc:
        print("    快照读取失败: %s" % exc)
        return False
    diff = [k for k in sorted(set(left) | set(right)) if left.get(k) != right.get(k)]
    if diff:
        print("    差异文件: " + ", ".join(diff[:8]))
        return False
    return True


def find_player_binary(player):
    if os.path.isfile(player):
        return player
    if not os.path.isdir(player):
        return None
    if player.endswith(".app") or sys.platform == "darwin":
        macos_dir = os.path.join(player, "Contents", "MacOS")
        if os.path.isdir(macos_dir):
            for name in sorted(os.listdir(macos_dir)):
                cand = os.path.join(macos_dir, name)
                if os.path.isfile(cand):
                    return cand
    if os.name == "nt":
        hits = []
        for root, _dirs, names in os.walk(player):
            hits += [os.path.join(root, n) for n in names if n.lower().endswith(".exe")]
        return sorted(hits)[0] if hits else None
    for root, _dirs, names in os.walk(player):
        for name in sorted(names):
            cand = os.path.join(root, name)
            if os.path.isfile(cand) and os.access(cand, os.X_OK) and not name.endswith((".dll", ".so", ".dylib", ".json", ".txt")):
                return cand
    return None


# ============================================================================
# 输出 / 断言
# ============================================================================

class Tee(object):
    def __init__(self, stream, *files):
        self.stream = stream
        self.files = files

    def write(self, data):
        try:
            self.stream.write(data)
        except Exception:
            pass
        for fh in self.files:
            try:
                fh.write(data)
            except Exception:
                pass
        return len(data)

    def flush(self):
        try:
            self.stream.flush()
        except Exception:
            pass
        for fh in self.files:
            try:
                fh.flush()
            except Exception:
                pass

    def isatty(self):
        return False

    def fileno(self):
        return self.stream.fileno()


class Verifier(object):
    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.failed_names = []
        self.summary = []
        self.exp_name = None
        self.exp_p0 = 0
        self.exp_f0 = 0
        self.moved = {}
        self.unity_bin = None
        self.total = managed_total()
        self.synthetic = SYNTHETIC
        self.source = SOURCE
        self.synthetic_root = None

    # ---------------------------------------------------------------- 输出

    def section(self, title):
        print("")
        print("=" * 64)
        print("[%s]" % title)
        print("=" * 64)

    def note(self, message):
        print("    " + message)

    def ok(self, name):
        self.passed += 1
        print("ASSERT PASS  %s" % name)

    def bad(self, name):
        self.failed += 1
        self.failed_names.append(name)
        print("ASSERT FAIL  %s" % name)

    def assert_eq(self, name, got, want):
        got = "" if got is None else str(got)
        want = "" if want is None else str(want)
        if got == want:
            self.ok("%s = %s" % (name, got))
        else:
            self.bad("%s（期望 %s，实际 %s）" % (name, want, got))

    def assert_file_contains(self, name, path, pattern):
        try:
            text = read_text(path)
        except OSError:
            text = ""
        if re.search(pattern, text):
            self.ok(name)
        else:
            self.bad("%s（%s 中找不到 '%s'）" % (name, path, pattern))

    def assert_file_absent(self, name, path, pattern):
        try:
            text = read_text(path)
        except OSError:
            text = ""
        if re.search(pattern, text):
            self.bad("%s（%s 中仍出现 '%s'）" % (name, path, pattern))
        else:
            self.ok(name)

    def begin_exp(self, name):
        self.end_exp()
        self.exp_name = name
        self.exp_p0 = self.passed
        self.exp_f0 = self.failed

    def end_exp(self):
        if not self.exp_name:
            return
        p = self.passed - self.exp_p0
        f = self.failed - self.exp_f0
        self.summary.append((self.exp_name, p, f, "PASS" if f == 0 else "FAIL"))
        self.exp_name = None

    # ---------------------------------------------------------------- 外部命令

    def run_capture(self, argv, env=None, timeout=None, cwd=None):
        # 统一 UTF-8，避免 Windows 控制台 cp936 把子进程中文输出解成乱码。
        run_env = dict(os.environ)
        if env:
            run_env.update(env)
        run_env["PYTHONIOENCODING"] = "utf-8:replace"
        run_env["PYTHONUTF8"] = "1"
        try:
            proc = subprocess.run(
                argv,
                cwd=cwd,
                env=run_env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
            return proc.returncode, proc.stdout or ""
        except subprocess.TimeoutExpired as exc:
            out = exc.output or ""
            if isinstance(out, bytes):
                out = out.decode("utf-8", "replace")
            return 124, out + "\n[timeout] 超过 %s 秒被终止\n" % timeout
        except OSError as exc:
            return 127, "[无法启动] %s: %s\n" % (argv[0], exc)

    def snapshot(self, out_path):
        rc, _ = self.run_capture([
            sys.executable, os.path.join(PKG, "scripts", "install_monster.py"), "snapshot",
            "--target", TARGET, "--package", PKG, "--out", out_path,
        ])
        return rc

    def run_install(self, command, backup, report, pkg=None):
        pkg = pkg or PKG
        out_path = report + ".out"
        rc, out = self.run_capture([
            sys.executable, os.path.join(pkg, "scripts", "install_monster.py"), command,
            "--package", pkg, "--target", TARGET,
            "--backup-dir", backup, "--report", report,
        ])
        try:
            with open(out_path, "w", encoding="utf-8", newline="") as fh:
                fh.write(out)
        except OSError:
            pass
        print("$ install_monster.py %s  (rc=%s)" % (command, rc))
        lines = out.rstrip().splitlines()
        for line in lines[:40]:
            print("    " + line)
        return rc

    def build_player(self, tag):
        log = os.path.join(LOGS, "build_%s.log" % tag)
        env = os.environ.copy()
        env["MIG_PLAYER_PATH"] = PLAYER
        if os.path.exists(log):
            try:
                os.remove(log)
            except OSError:
                pass
        started = time.time()
        rc, _ = self.run_capture([
            self.unity_bin, "-batchmode", "-nographics", "-quit",
            "-projectPath", TARGET, "-executeMethod", "BuildMultiSkill.Build",
            "-logFile", log,
        ], env=env, timeout=900)
        elapsed = int(time.time() - started)
        print("$ Unity -executeMethod BuildMultiSkill.Build  (rc=%s, %ss, log=%s)" % (rc, elapsed, log))
        text = ""
        try:
            text = read_text(log)
        except OSError:
            pass
        if rc == 0 and "Build Finished, Result: Success." in text:
            self.ok("构建 %s 成功（%ss）" % (tag, elapsed))
            return True
        self.bad("构建 %s 失败（rc=%s）" % (tag, rc))
        hits = [ln for ln in text.splitlines() if re.search(r"error CS|Build Finished|\[BUILD\]", ln)]
        for line in hits[-10:]:
            print("    | " + line)
        return False

    def run_player(self, tag):
        log = os.path.join(LOGS, "run_%s.log" % tag)
        binary = find_player_binary(PLAYER)
        if not binary:
            self.bad("运行 %s：找不到播放器二进制" % tag)
            return False
        if os.path.exists(log):
            try:
                os.remove(log)
            except OSError:
                pass
        rc, _ = self.run_capture([binary, "-batchmode", "-nographics", "-logFile", log], timeout=240)
        print("$ 播放器 %s  (rc=%s, log=%s)" % (tag, rc, log))
        try:
            lines = read_text(log).splitlines()
        except OSError:
            lines = []
        shown = [ln for ln in lines if re.search(
            r"^\[BT\] (skill registered|skills loaded|tree loaded|skill start|dummy took|skill end)|^\[ART\] RESULT", ln
        )]
        for line in shown[:18]:
            print("    | " + line)
        if rc != 0:
            self.bad("播放器 %s 退出码 %s" % (tag, rc))
            return False
        return True

    # ---------------------------------------------------------------- 收尾

    def restore_file(self, path, hidden, label):
        if self.moved.get(path) and os.path.exists(hidden):
            shutil.move(hidden, path)
            self.moved[path] = False
            print("    [cleanup] 已恢复目标 %s" % label)

    def commit_logs(self):
        """只在完整跑完后覆盖入库证据；早退（目标/Unity 缺失）不动历史证据。

        合成模式不写 evidence/：那两份日志是真实工程跑出来的证据，不能被合成
        工程的同构结果覆盖，否则会让人误以为真实项目也跑过。
        """
        if self.synthetic:
            print("    [log] 内置合成工程模式：不覆盖 evidence/ 下的真实工程证据日志")
            print("    [log] 本次完整日志：%s" % RUN_LOG)
            return True
        try:
            sys.stdout.flush()
            shutil.copyfile(RUN_LOG, LOG)
            shutil.copyfile(RUN_DEP_LOG, DEP_LOG)
        except OSError as exc:
            print("    [log] 写证据日志失败：%s" % exc)
            return False
        return True

    def cleanup(self):
        try:
            self.restore_file(AGENT_CS, AGENT_HIDDEN, "BtUnityAgent.cs")
            self.restore_file(RUNNER_CS, RUNNER_HIDDEN, "BtRunnerBehaviour.cs")
            self.restore_file(CONTROLLER, CONTROLLER_HIDDEN, "Monster.controller")
            self.restore_file(MODEL_FBX, MODEL_FBX_HIDDEN, "9CG_Archer.fbx")
            self.restore_file(SCENE, SCENE_HIDDEN, "场景文件")
            if os.path.exists(DUP_FILE):
                try:
                    os.remove(DUP_FILE)
                    print("    [cleanup] 已删除测试用同名副本")
                except OSError as exc:
                    print("    [cleanup] 删除同名副本失败: %s" % exc)
            if self.synthetic:
                if self.synthetic_root:
                    print("    [cleanup] 合成工程保留在 %s（临时目录，可手动删除）" % self.synthetic_root)
                return
            if os.path.isdir(TARGET):
                self.run_capture([
                    sys.executable, os.path.join(PKG, "scripts", "install_monster.py"), "install",
                    "--package", PKG, "--target", TARGET,
                    "--backup-dir", os.path.join(SCRATCH, "cleanup-backup-" + RUN_ID),
                ])
        except Exception:
            print("    [cleanup] 异常：")
            traceback.print_exc()

    def move_away(self, path, hidden):
        if not os.path.exists(path):
            raise RuntimeError("要移走的文件不存在：%s" % path)
        shutil.move(path, hidden)
        self.moved[path] = True

    # ================================================================ 主流程

    def resolve_unity(self):
        value = os.environ.get("UNITY_BIN", "").strip()
        if value:
            return os.path.abspath(os.path.expanduser(value))
        try:
            sys.path.insert(0, HERE)
            import unity_env
            mono = unity_env.find_mono()
            if mono and mono.get("editor"):
                return mono["editor"]
        except Exception as exc:
            print("unity_env.py 探测失败：%s" % exc)
        return None

    def prepare_synthetic(self):
        """把内置最小工程复制成临时源/目标，再叠加合成验收骨架并装成基线。

        源工程只用于展示"两边都是一样的最小工程"；断言全部落在目标工程上。
        返回 False 表示无法初始化，调用方按 FATAL 退出。
        """
        if not os.path.isdir(FIXTURE):
            print("FATAL: 内置最小工程不存在：%s" % FIXTURE)
            print("       迁移包不完整（fixtures/minimal-project/ 缺失），请重新解压。")
            return False
        if not os.path.isdir(HARNESS):
            print("FATAL: 合成验收骨架不存在：%s" % HARNESS)
            print("       迁移包不完整（fixtures/verify-harness/ 缺失），请重新解压。")
            return False

        root = os.path.join(SCRATCH, "synth-" + RUN_ID)
        source = os.path.join(root, "source")
        target = os.path.join(root, "target")
        if os.path.exists(root):
            shutil.rmtree(root)
        shutil.copytree(FIXTURE, source)
        shutil.copytree(FIXTURE, target)
        overlaid = 0
        for base, _dirs, names in os.walk(HARNESS):
            for name in names:
                if name == "README.md":
                    continue
                src = os.path.join(base, name)
                rel = os.path.relpath(src, HARNESS)
                dst = os.path.join(target, rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)
                overlaid += 1
        # 模拟"目标工程里已有兼容的运行时代码"：预检要求 8 个类型在目标
        # Assets/**/*.cs 里已存在。把包内运行时脚本（含 .meta，保证 GUID 与
        # 合成场景一致）预置进去，迁移包随后安装时才不会按设计拒绝。
        manifest = load_json(os.path.join(PKG, "install", "manifest.json"))
        seeded = 0
        for item in manifest["files"]:
            rel = item["path"]
            if not (rel.endswith(".cs") or rel.endswith(".cs.meta")):
                continue
            src = os.path.join(PKG, "install", "payload", rel)
            dst = os.path.join(target, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            seeded += 1

        self.synthetic_root = root
        self.source = source
        bind_target(target)

        print("源工程副本: %s（内置最小工程）" % source)
        print("目标工程:   %s（内置最小工程 + 合成验收骨架 %d 个文件）" % (target, overlaid))
        print("预置兼容运行时: %d 个 .cs/.meta（模拟目标已有兼容代码）" % seeded)
        print("")
        print("$ 初始化合成目标：install_monster.py install（形成迁移后基线）")
        rc, out = self.run_capture([
            sys.executable, os.path.join(PKG, "scripts", "install_monster.py"), "install",
            "--package", PKG, "--target", TARGET,
            "--backup-dir", os.path.join(root, "bootstrap-backup"),
        ])
        for line in out.rstrip().splitlines()[:20]:
            print("    " + line)
        print("    (rc=%s)" % rc)
        if rc != 0:
            print("FATAL: 合成目标初始化失败（rc=%s）" % rc)
            return False
        return True

    def run(self):
        for path in (LOGS, os.path.join(RUN, "reports"), os.path.dirname(LOG)):
            os.makedirs(path, exist_ok=True)

        self.unity_bin = self.resolve_unity()
        if self.unity_bin:
            # 让 install_monster.py 的预检也能用到跨平台探测结果
            os.environ["UNITY_BIN"] = self.unity_bin

        # ------------------------------------------------------------ 0. 环境与基线
        self.section("0. 环境与基线")
        if self.synthetic:
            print("!" * 64)
            print("数据源：内置最小工程（合成，非真实项目）")
            print("       以下断言验证的是安装器 / 回滚 / 依赖拒绝行为，")
            print("       不是真实美术或真实场景工程的验收结论。")
            print("!" * 64)
        else:
            print("数据源：真实工程（MIGRATE_SOURCE / MIGRATE_TARGET）")
        print("时间:      %s" % datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        print("平台:      %s" % platform.platform())
        print("迁移包:    %s" % PKG)
        print("Unity:     %s" % (self.unity_bin or "未找到"))
        print("本次目录:  %s" % RUN)
        try:
            print("包清单:    %s…（%d 个受管文件）" % (sha256_file(os.path.join(PKG, "install", "manifest.json"))[:16], self.total))
        except OSError:
            pass
        rc, out = self.run_capture(["git", "-C", PKG, "rev-parse", "--short", "HEAD"])
        if rc == 0 and out.strip():
            rc2, subject = self.run_capture(["git", "-C", PKG, "log", "-1", "--format=%s"])
            print("包版本:    %s %s" % (out.strip(), subject.strip() if rc2 == 0 else ""))

        if not self.unity_bin or not os.path.isfile(self.unity_bin):
            print("FATAL: 找不到 Unity：%s" % (self.unity_bin or "（未探测到）"))
            print("       运行 python scripts/unity_env.py 查看探测结果，")
            print("       或设置 UNITY_EDITOR_PATH / UNITY_BIN 指向 Unity 编辑器。")
            return 1

        if self.synthetic:
            if not self.prepare_synthetic():
                return 1
        else:
            print("源工程:    %s" % (SOURCE if SOURCE_ENV else "未指定（只按目标工程跑）"))

        print("目标工程:  %s" % TARGET)
        version_file = os.path.join(TARGET, "ProjectSettings", "ProjectVersion.txt")
        if os.path.isfile(version_file):
            print("目标版本:  %s" % read_text(version_file).splitlines()[0])

        if not os.path.isdir(TARGET):
            print("FATAL: 目标工程不存在：%s" % TARGET)
            print("       需要设置 MIGRATE_SOURCE / MIGRATE_TARGET 指向真实 Unity 工程"
                  "（含 Assets/ 与 ProjectSettings/），")
            print("       或先运行 python scripts/bootstrap_target.py 从源工程重建目标。")
            print("       不设置这两个环境变量时，会自动使用内置合成工程。")
            print("       Windows 示例：")
            print("         set MIGRATE_SOURCE=D:\\path\\to\\source-unity-project")
            print("         set MIGRATE_TARGET=D:\\path\\to\\target-unity-project")
            return 1
        if not os.path.isfile(SKILL_A):
            print("FATAL: 目标缺少 %s，不是迁移后基线。" % SKILL_A)
            return 1
        baseline_damage = skill_damage(SKILL_A)
        if baseline_damage != "10":
            print("FATAL: 目标不在迁移后基线（skill_a 伤害=%s，期望 10）。" % baseline_damage)
            print("       先运行 python scripts/bootstrap_target.py，或人工确认目标状态。")
            return 1

        rc = self.run_install("preflight", os.path.join(RUN, "backup_preflight"), os.path.join(RUN, "reports", "preflight.json"))
        self.assert_eq("预检通过（包完整 + 10 项依赖齐全）", rc, 0)

        self.snapshot(os.path.join(RUN, "snap_baseline.json"))
        base_sha = sha256_file(os.path.join(RUN, "snap_baseline.json"))
        self.assert_eq("基线：skill_a 伤害", skill_damage(SKILL_A), "10")
        self.note("基线快照: %s" % base_sha)

        # ------------------------------------------------------------ EXP-1
        self.begin_exp("EXP-1 repeat-install")
        self.section("EXP-1 重复安装（覆盖同名文件 + 幂等）")

        print("")
        print("--- 1.1 先让目标漂移：skill_a 伤害 10 → 7（模拟同名文件被改过） ---")
        if not set_skill_damage(SKILL_A, 10, 7):
            self.bad("制造漂移失败")
        self.assert_eq("漂移后 skill_a 伤害", skill_damage(SKILL_A), "7")
        self.snapshot(os.path.join(RUN, "snap_drift.json"))
        if same_snapshot(os.path.join(RUN, "snap_drift.json"), os.path.join(RUN, "snap_baseline.json")):
            self.bad("漂移后哈希应与基线不同")
        else:
            self.ok("漂移后哈希与基线不同（确认是真的覆盖测试，不是空转）")

        print("")
        print("--- 1.2 安装 #1：覆盖同名文件 ---")
        rc1 = self.run_install("install", os.path.join(RUN, "backup_install1"), os.path.join(RUN, "reports", "install1.json"))
        self.assert_eq("安装 #1 退出码", rc1, 0)
        self.assert_eq("安装 #1 实际写入文件数", jget(os.path.join(RUN, "reports", "install1.json"), "written"), 1)
        self.assert_eq("安装 #1 未变文件数", jget(os.path.join(RUN, "reports", "install1.json"), "unchanged"), self.total - 1)
        self.snapshot(os.path.join(RUN, "snap_install1.json"))
        if same_snapshot(os.path.join(RUN, "snap_install1.json"), os.path.join(RUN, "snap_baseline.json")):
            self.ok("安装 #1 后 30 个受管文件哈希全部回到基线")
        else:
            self.bad("安装 #1 后哈希未回到基线")
        self.assert_eq("覆盖后 skill_a 伤害", skill_damage(SKILL_A), "10")

        print("")
        print("--- 1.3 安装 #2：同一份包再装一次（重复安装） ---")
        backup1_sha_before = sha256_file(os.path.join(RUN, "backup_install1", "backup.json"))
        rc2 = self.run_install("install", os.path.join(RUN, "backup_install2"), os.path.join(RUN, "reports", "install2.json"))
        self.assert_eq("安装 #2 退出码", rc2, 0)
        self.assert_eq("安装 #2 写入文件数（应为 0）", jget(os.path.join(RUN, "reports", "install2.json"), "written"), 0)
        self.assert_eq("安装 #2 跳过文件数", jget(os.path.join(RUN, "reports", "install2.json"), "unchanged"), self.total)
        backup1_sha_after = sha256_file(os.path.join(RUN, "backup_install1", "backup.json"))
        self.assert_eq("安装 #2 未改写安装 #1 的备份", backup1_sha_after, backup1_sha_before)
        self.snapshot(os.path.join(RUN, "snap_install2.json"))
        if same_snapshot(os.path.join(RUN, "snap_install2.json"), os.path.join(RUN, "snap_baseline.json")):
            self.ok("安装 #2 后 30 个受管文件哈希与基线一致（无副本、无漂移）")
        else:
            self.bad("安装 #2 后哈希与基线不一致")

        print("")
        print("--- 1.4 同备份目录再装一次：必须拒绝覆盖备份 ---")
        rc3 = self.run_install("install", os.path.join(RUN, "backup_install1"), os.path.join(RUN, "reports", "install3.json"))
        self.assert_eq("备份目录已存在时退出码", rc3, 2)
        self.snapshot(os.path.join(RUN, "snap_install3.json"))
        if same_snapshot(os.path.join(RUN, "snap_install3.json"), os.path.join(RUN, "snap_baseline.json")):
            self.ok("被拒绝的安装没有改动目标文件")
        else:
            self.bad("被拒绝的安装改动了目标文件")

        print("")
        print("--- 1.5 静态检查：重复资产 / 重复组件 ---")
        self.assert_eq("受管资产在 Assets 下无第二份副本（重复数）", count_managed_copies(TARGET, PKG), 0)
        for name, guid in [
            ("E2EProbe", "47db677e41a864a88b53919be44f003b"),
            ("BtTestDummy", "4e8bf7e523ba842178827dd29cbfcbd7"),
            ("BtRunnerBehaviour", "fec83ef7e404b4404ac40054528b28e3"),
            ("BtUnityAgent", "e42a08d27152a47b78782fe1fc0471b5"),
        ]:
            try:
                n = count_line(SCENE, r"guid: " + guid)
            except OSError:
                n = 0
            self.assert_eq("场景中 %s 组件数量" % name, n, 1)

        print("")
        print("--- 1.6 重复安装后的行为取证（构建 + 运行播放器） ---")
        if self.build_player("exp1_install2"):
            if self.run_player("exp1_install2"):
                log1 = os.path.join(LOGS, "run_exp1_install2.log")
                self.assert_eq("播放器 skill_a 伤害（重复安装后）", damage_for(log1, "skill_a"), "10")
                self.assert_eq("日志中 skills loaded 次数（重复组件会 >1）", count_line(log1, r"\[BT\] skills loaded 2"), 1)
                self.assert_eq("日志中 tree loaded 次数", count_line(log1, r"\[BT\] tree loaded"), 1)
                self.assert_eq("日志中 skill_a 注册次数（重复资产会 >1）", count_line(log1, r"\[BT\] skill registered skill_a"), 1)
                self.assert_eq("日志中 skill_b 注册次数", count_line(log1, r"\[BT\] skill registered skill_b"), 1)
                self.assert_file_contains("日志出现命中扣血", log1, r"dummy took 10")

        # ------------------------------------------------------------ EXP-2
        self.begin_exp("EXP-2 rollback")
        self.section("EXP-2 回滚（安装前备份 → 改 99 → 回滚）")

        print("")
        print("--- 2.1 安装 #3，并保留安装前备份 ---")
        rc4 = self.run_install("install", os.path.join(RUN, "backup_rollback"), os.path.join(RUN, "reports", "install_rollback_probe.json"))
        self.assert_eq("安装 #3 退出码", rc4, 0)
        backup_json = os.path.join(RUN, "backup_rollback", "backup.json")
        self.assert_eq("安装 #3 备份条目数", len(load_json(backup_json)["entries"]), self.total)
        self.assert_eq("安装 #3 备份中安装前已存在文件数",
                       sum(1 for e in load_json(backup_json)["entries"] if e["existed"]), self.total)
        self.snapshot(os.path.join(RUN, "snap_pre_rollback.json"))
        if same_snapshot(os.path.join(RUN, "snap_pre_rollback.json"), os.path.join(RUN, "snap_baseline.json")):
            self.ok("安装 #3 后哈希==基线（这是回滚目标）")
        else:
            self.bad("安装 #3 后哈希与基线不一致")

        print("")
        print("--- 2.2 安装后修改一处：skill_a 伤害 10 → 99 ---")
        if not set_skill_damage(SKILL_A, 10, 99):
            self.bad("修改 skill_a 失败")
        self.assert_eq("修改后 skill_a 伤害", skill_damage(SKILL_A), "99")
        self.snapshot(os.path.join(RUN, "snap_modified.json"))
        if same_snapshot(os.path.join(RUN, "snap_modified.json"), os.path.join(RUN, "snap_pre_rollback.json")):
            self.bad("修改后哈希应发生变化")
        else:
            self.ok("修改已落到磁盘（哈希与安装前不同）")

        print("")
        print("--- 2.3 修改后的行为取证（应为 99） ---")
        if self.build_player("exp2_modified"):
            if self.run_player("exp2_modified"):
                log2 = os.path.join(LOGS, "run_exp2_modified.log")
                self.assert_eq("播放器 skill_a 伤害（改 99 后）", damage_for(log2, "skill_a"), "99")
                self.assert_file_absent("改 99 后日志不再出现 took 10", log2, r"dummy took 10,")

        print("")
        print("--- 2.4 用安装前备份回滚 ---")
        rc5 = self.run_install("rollback", os.path.join(RUN, "backup_rollback"), os.path.join(RUN, "reports", "rollback.json"))
        self.assert_eq("回滚退出码", rc5, 0)
        self.assert_eq("回滚还原文件数", jget(os.path.join(RUN, "reports", "rollback.json"), "restored"), self.total)
        self.assert_eq("回滚删除文件数（安装前都存在）", jget(os.path.join(RUN, "reports", "rollback.json"), "removed"), 0)

        print("")
        print("--- 2.5 回滚后校验：文件哈希必须回到安装前 ---")
        self.snapshot(os.path.join(RUN, "snap_after_rollback.json"))
        if same_snapshot(os.path.join(RUN, "snap_after_rollback.json"), os.path.join(RUN, "snap_pre_rollback.json")):
            self.ok("回滚后 30 个受管文件哈希与安装前完全一致")
        else:
            self.bad("回滚后哈希与安装前不一致")
        self.assert_eq("回滚后 skill_a 伤害", skill_damage(SKILL_A), "10")
        self.assert_eq("回滚后 skill_a 文件哈希", sha256_file(SKILL_A),
                       load_json(os.path.join(RUN, "snap_pre_rollback.json"))["files"]["Assets/Resources/Skills/skill_a.json"])

        print("")
        print("--- 2.6 回滚后的行为取证（应为 10） ---")
        if self.build_player("exp2_rollback"):
            if self.run_player("exp2_rollback"):
                log3 = os.path.join(LOGS, "run_exp2_rollback.log")
                self.assert_eq("播放器 skill_a 伤害（回滚后）", damage_for(log3, "skill_a"), "10")
                self.assert_file_absent("回滚后日志不再出现 took 99", log3, r"dummy took 99,")

        # ------------------------------------------------------------ EXP-3
        self.begin_exp("EXP-3 refuse-missing")
        self.section("EXP-3 失败场景（缺依赖必须拒绝）")

        print("")
        print("--- 3.1 包内缺一个依赖文件（skill_b.json）→ 必须拒绝 ---")
        pkg_missing = os.path.join(RUN, "pkg_missing")
        shutil.copytree(PKG, pkg_missing, ignore=shutil.ignore_patterns(".git"))
        missing_skill = os.path.join(pkg_missing, "install", "payload", "Assets", "Resources", "Skills", "skill_b.json")
        if os.path.exists(missing_skill):
            os.remove(missing_skill)
        self.note("已构造残缺包: %s（删掉 skill_b.json）" % pkg_missing)
        self.snapshot(os.path.join(RUN, "snap_before_missing_payload.json"))
        rc6 = self.run_install("install", os.path.join(RUN, "backup_refuse_payload"),
                               os.path.join(RUN, "reports", "refuse_payload.json"), pkg_missing)
        self.assert_eq("包内缺文件时安装退出码", rc6, 3)
        refuse_out = os.path.join(RUN, "reports", "refuse_payload.json.out")
        self.assert_file_contains("拒绝原因指出包内缺文件", refuse_out, r"REFUSE\[payload\]")
        self.assert_file_contains("拒绝原因点名 skill_b.json", refuse_out, r"skill_b.json")
        self.assert_file_contains("输出明确声明目标未被修改", refuse_out, r"目标未被修改")
        if os.path.exists(os.path.join(RUN, "backup_refuse_payload")):
            self.bad("被拒绝的安装不应创建备份目录")
        else:
            self.ok("被拒绝的安装未创建备份（未进入写入阶段）")
        self.snapshot(os.path.join(RUN, "snap_after_missing_payload.json"))
        if same_snapshot(os.path.join(RUN, "snap_after_missing_payload.json"), os.path.join(RUN, "snap_before_missing_payload.json")):
            self.ok("包内缺文件：目标 30 个受管文件零改动")
        else:
            self.bad("包内缺文件：目标被改动了")

        print("")
        print("--- 3.2 目标缺一个必需依赖（场景文件）→ 必须拒绝 ---")
        scene_sha_before = sha256_file(SCENE)
        self.move_away(SCENE, SCENE_HIDDEN)
        self.note("已临时移走 %s" % SCENE)
        self.snapshot(os.path.join(RUN, "snap_before_missing_target.json"))
        rc7 = self.run_install("install", os.path.join(RUN, "backup_refuse_target"),
                               os.path.join(RUN, "reports", "refuse_target.json"))
        self.assert_eq("目标缺依赖时安装退出码", rc7, 3)
        target_out = os.path.join(RUN, "reports", "refuse_target.json.out")
        self.assert_file_contains("拒绝原因指出目标缺依赖", target_out, r"REFUSE\[dependency\]")
        self.assert_file_contains("拒绝原因点名 scene-multiskill", target_out, r"scene-multiskill")
        if os.path.exists(os.path.join(RUN, "backup_refuse_target")):
            self.bad("被拒绝的安装不应创建备份目录")
        else:
            self.ok("被拒绝的安装未创建备份（未进入写入阶段）")
        shutil.move(SCENE_HIDDEN, SCENE)
        self.moved[SCENE] = False
        self.assert_eq("场景文件已恢复且哈希不变", sha256_file(SCENE), scene_sha_before)
        self.snapshot(os.path.join(RUN, "snap_after_missing_target.json"))
        if same_snapshot(os.path.join(RUN, "snap_after_missing_target.json"), os.path.join(RUN, "snap_before_missing_target.json")):
            self.ok("目标缺依赖：目标 30 个受管文件零改动")
        else:
            self.bad("目标缺依赖：目标被改动了")

        print("")
        print("--- 3.3 目标已有同名副本（skill_a 1.json）→ 必须拒绝 ---")
        shutil.copy2(SKILL_A, DUP_FILE)
        self.note("已构造同名副本: %s" % os.path.relpath(DUP_FILE, TARGET))
        self.snapshot(os.path.join(RUN, "snap_before_duplicate.json"))
        rc8 = self.run_install("install", os.path.join(RUN, "backup_refuse_duplicate"),
                               os.path.join(RUN, "reports", "refuse_duplicate.json"))
        self.assert_eq("目标有同名副本时安装退出码", rc8, 3)
        self.assert_file_contains("拒绝原因指出重复资产", os.path.join(RUN, "reports", "refuse_duplicate.json.out"),
                                  r"REFUSE\[duplicate\]")
        os.remove(DUP_FILE)
        self.snapshot(os.path.join(RUN, "snap_after_duplicate.json"))
        if same_snapshot(os.path.join(RUN, "snap_after_duplicate.json"), os.path.join(RUN, "snap_before_duplicate.json")):
            self.ok("目标有同名副本：目标 30 个受管文件零改动")
        else:
            self.bad("目标有同名副本：目标被改动了")

        # ------------------------------------------------------------ EXP-4
        self.begin_exp("EXP-4 assembly-missing")
        self.section("EXP-4 脚本程序集依赖（目标缺类型定义 → 预检拒绝）")

        print("")
        print("--- 4.1 移走 BtUnityAgent.cs（目标源码不再定义 BtUnityAgent）→ 必须拒绝 ---")
        agent_sha_before = sha256_file(AGENT_CS)
        self.move_away(AGENT_CS, AGENT_HIDDEN)
        self.note("已临时移走 %s；包内 payload 仍有同名源码，但预检只看目标当前状态" % os.path.relpath(AGENT_CS, TARGET))
        self.snapshot(os.path.join(RUN, "snap_before_missing_assembly_agent.json"))
        rc9 = self.run_install("install", os.path.join(RUN, "backup_refuse_assembly_agent"),
                               os.path.join(RUN, "reports", "refuse_assembly_agent.json"))
        self.assert_eq("目标缺 BtUnityAgent 类型时安装退出码", rc9, 3)
        agent_out = os.path.join(RUN, "reports", "refuse_assembly_agent.json.out")
        self.assert_file_contains("拒绝类别为 assembly", agent_out, r"REFUSE\[assembly\]")
        self.assert_file_contains("拒绝点名缺失类型 BtUnityAgent", agent_out, r"REFUSE\[assembly\] BtUnityAgent")
        self.assert_file_contains("拒绝时声明目标未被修改", agent_out, r"目标未被修改")
        if os.path.exists(os.path.join(RUN, "backup_refuse_assembly_agent")):
            self.bad("缺脚本类型被拒绝时不应创建备份目录")
        else:
            self.ok("缺脚本类型被拒绝：未创建备份（未进入写入阶段）")
        self.snapshot(os.path.join(RUN, "snap_after_missing_assembly_agent.json"))
        if same_snapshot(os.path.join(RUN, "snap_after_missing_assembly_agent.json"), os.path.join(RUN, "snap_before_missing_assembly_agent.json")):
            self.ok("缺脚本类型：目标 30 个受管文件零改动")
        else:
            self.bad("缺脚本类型：目标被改动了")
        shutil.move(AGENT_HIDDEN, AGENT_CS)
        self.moved[AGENT_CS] = False
        self.assert_eq("BtUnityAgent.cs 恢复后哈希不变", sha256_file(AGENT_CS), agent_sha_before)
        rc10 = self.run_install("preflight", os.path.join(RUN, "backup_preflight_assembly_agent"),
                                os.path.join(RUN, "reports", "preflight_assembly_agent_ok.json"))
        self.assert_eq("恢复 BtUnityAgent.cs 后预检通过（拒绝确由该类型缺失引起）", rc10, 0)

        print("")
        print("--- 4.2 移走 BtRunnerBehaviour.cs → 必须拒绝 ---")
        runner_sha_before = sha256_file(RUNNER_CS)
        self.move_away(RUNNER_CS, RUNNER_HIDDEN)
        self.note("已临时移走 %s" % os.path.relpath(RUNNER_CS, TARGET))
        self.snapshot(os.path.join(RUN, "snap_before_missing_assembly_runner.json"))
        rc11 = self.run_install("install", os.path.join(RUN, "backup_refuse_assembly_runner"),
                                os.path.join(RUN, "reports", "refuse_assembly_runner.json"))
        self.assert_eq("目标缺 BtRunnerBehaviour 类型时安装退出码", rc11, 3)
        runner_out = os.path.join(RUN, "reports", "refuse_assembly_runner.json.out")
        self.assert_file_contains("拒绝点名缺失类型 BtRunnerBehaviour", runner_out, r"REFUSE\[assembly\] BtRunnerBehaviour")
        if os.path.exists(os.path.join(RUN, "backup_refuse_assembly_runner")):
            self.bad("缺 BtRunnerBehaviour 被拒绝时不应创建备份目录")
        else:
            self.ok("缺 BtRunnerBehaviour 被拒绝：未创建备份")
        self.snapshot(os.path.join(RUN, "snap_after_missing_assembly_runner.json"))
        if same_snapshot(os.path.join(RUN, "snap_after_missing_assembly_runner.json"), os.path.join(RUN, "snap_before_missing_assembly_runner.json")):
            self.ok("缺 BtRunnerBehaviour：目标 30 个受管文件零改动")
        else:
            self.bad("缺 BtRunnerBehaviour：目标被改动了")
        shutil.move(RUNNER_HIDDEN, RUNNER_CS)
        self.moved[RUNNER_CS] = False
        self.assert_eq("BtRunnerBehaviour.cs 恢复后哈希不变", sha256_file(RUNNER_CS), runner_sha_before)

        # ------------------------------------------------------------ EXP-5
        self.begin_exp("EXP-5 asset-missing")
        self.section("EXP-5 资源引用依赖（目标缺场景引用的控制器/模型 → 预检拒绝）")

        print("")
        print("--- 5.1 移走 Monster.controller（场景 m_Controller 引用）→ 必须拒绝 ---")
        controller_sha_before = sha256_file(CONTROLLER)
        self.move_away(CONTROLLER, CONTROLLER_HIDDEN)
        self.note("已临时移走 %s（不存在独立 .mat/.png：材质/贴图内嵌在 9CG_Archer.fbx，" % os.path.relpath(CONTROLLER, TARGET))
        self.note("  控制器是本节资源引用链上的真实资产；检测方式同样是逐个 os.path.exists）")
        self.snapshot(os.path.join(RUN, "snap_before_missing_asset_controller.json"))
        rc12 = self.run_install("install", os.path.join(RUN, "backup_refuse_asset_controller"),
                                os.path.join(RUN, "reports", "refuse_asset_controller.json"))
        self.assert_eq("目标缺控制器资源时安装退出码", rc12, 3)
        controller_out = os.path.join(RUN, "reports", "refuse_asset_controller.json.out")
        self.assert_file_contains("拒绝类别为 asset", controller_out, r"REFUSE\[asset\]")
        self.assert_file_contains("拒绝点名缺失资源路径", controller_out, r"REFUSE\[asset\] Assets/Archer/Monster.controller")
        self.assert_file_contains("拒绝时声明目标未被修改", controller_out, r"目标未被修改")
        if os.path.exists(os.path.join(RUN, "backup_refuse_asset_controller")):
            self.bad("缺资源被拒绝时不应创建备份目录")
        else:
            self.ok("缺资源被拒绝：未创建备份（未进入写入阶段）")
        self.snapshot(os.path.join(RUN, "snap_after_missing_asset_controller.json"))
        if same_snapshot(os.path.join(RUN, "snap_after_missing_asset_controller.json"), os.path.join(RUN, "snap_before_missing_asset_controller.json")):
            self.ok("缺控制器：目标 30 个受管文件零改动")
        else:
            self.bad("缺控制器：目标被改动了")
        shutil.move(CONTROLLER_HIDDEN, CONTROLLER)
        self.moved[CONTROLLER] = False
        self.assert_eq("Monster.controller 恢复后哈希不变", sha256_file(CONTROLLER), controller_sha_before)

        print("")
        print("--- 5.2 移走 9CG_Archer.fbx（模型 + 内嵌材质/贴图载体）→ 必须拒绝 ---")
        model_sha_before = sha256_file(MODEL_FBX)
        self.move_away(MODEL_FBX, MODEL_FBX_HIDDEN)
        self.note("已临时移走 %s" % os.path.relpath(MODEL_FBX, TARGET))
        self.snapshot(os.path.join(RUN, "snap_before_missing_asset_model.json"))
        rc13 = self.run_install("install", os.path.join(RUN, "backup_refuse_asset_model"),
                                os.path.join(RUN, "reports", "refuse_asset_model.json"))
        self.assert_eq("目标缺模型/材质载体时安装退出码", rc13, 3)
        self.assert_file_contains("拒绝点名缺失模型路径",
                                  os.path.join(RUN, "reports", "refuse_asset_model.json.out"),
                                  r"REFUSE\[asset\] Assets/Archer/9CG_Archer.fbx")
        self.snapshot(os.path.join(RUN, "snap_after_missing_asset_model.json"))
        if same_snapshot(os.path.join(RUN, "snap_after_missing_asset_model.json"), os.path.join(RUN, "snap_before_missing_asset_model.json")):
            self.ok("缺模型/材质载体：目标 30 个受管文件零改动")
        else:
            self.bad("缺模型/材质载体：目标被改动了")
        shutil.move(MODEL_FBX_HIDDEN, MODEL_FBX)
        self.moved[MODEL_FBX] = False
        self.assert_eq("9CG_Archer.fbx 恢复后哈希不变", sha256_file(MODEL_FBX), model_sha_before)

        print("")
        print("--- 5.3 资源恢复后：预检必须重新通过 ---")
        rc14 = self.run_install("preflight", os.path.join(RUN, "backup_preflight_asset"),
                                os.path.join(RUN, "reports", "preflight_asset_ok.json"))
        self.assert_eq("恢复资源后预检通过（拒绝确由资源缺失引起）", rc14, 0)

        # ------------------------------------------------------------ 汇总
        self.section("汇总")
        self.snapshot(os.path.join(RUN, "snap_final.json"))
        if same_snapshot(os.path.join(RUN, "snap_final.json"), os.path.join(RUN, "snap_baseline.json")):
            self.ok("收尾：目标回到基线状态（30 个受管文件哈希==基线，伤害 10）")
        else:
            self.bad("收尾：目标未回到基线状态")
        self.assert_eq("收尾：skill_a 伤害", skill_damage(SKILL_A), "10")
        self.end_exp()

        print("")
        print("实验                      通过  失败  结论")
        print("-" * 56)
        for name, p, f, status in self.summary:
            print("%-24s  %2s    %2s    %s" % (name, p, f, status))
        print("-" * 56)
        print("（基线 2 条在实验之外；收尾 2 条计入最后一个实验）")
        print("总断言: PASS=%d FAIL=%d" % (self.passed, self.failed))

        if self.failed:
            print("")
            print("失败项:")
            for name in self.failed_names:
                print("  - " + name)
            print("")
            print("OVERALL FAIL")
            self.commit_logs()
            return 1

        print("")
        print("OVERALL PASS（重复安装、回滚、payload/assembly/asset 三类依赖拒绝均通过）")
        print("数据源: %s" % ("内置最小工程（合成，非真实项目）" if self.synthetic
                             else "真实工程（%s）" % TARGET))
        if not self.synthetic:
            print("证据日志: %s" % LOG)
        print("原始日志: %s" % LOGS)
        print("总断言数: %d" % self.passed)
        self.commit_logs()
        return 0


def main():
    verifier = Verifier()
    log_handle = dep_handle = None
    original = sys.stdout
    try:
        os.makedirs(RUN, exist_ok=True)
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        log_handle = open(RUN_LOG, "w", encoding="utf-8", errors="replace")
        dep_handle = open(RUN_DEP_LOG, "w", encoding="utf-8", errors="replace")
        sys.stdout = Tee(original, log_handle, dep_handle)
        sys.stderr = sys.stdout
        try:
            rc = verifier.run()
        except Exception:
            traceback.print_exc()
            rc = 1
        finally:
            verifier.cleanup()
    finally:
        try:
            sys.stdout.flush()
        except Exception:
            pass
        sys.stdout = original
        sys.stderr = sys.__stderr__
        for fh in (log_handle, dep_handle):
            if fh:
                try:
                    fh.close()
                except Exception:
                    pass
    return rc


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    sys.exit(main())
