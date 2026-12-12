#!/usr/bin/env python3
"""check_interfaces.py 的自测：7 个场景，覆盖通过、漏测、额外、双向不符、缺落脚面、待核、非法输入。

用法：python scripts/selftest.py
退出码：0 = 全部通过；1 = 有用例失败
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "check_interfaces.py"
PY = sys.executable

CASES = []


def case(name, plan, measured, expect_exit, evidence=True):
    CASES.append((name, plan, measured, expect_exit, evidence))


PASS_PLAN = [{"level": "1F", "id": "D07", "connects": "a↔b", "source": "图A", "expect": "pass"}]
PASS_MEASURED = [{"level": "1F", "id": "D07", "forward": "pass", "reverse": "pass", "floor": True, "evidence": "ev.txt"}]

case("正常通过", PASS_PLAN, PASS_MEASURED, 0)
case("漏测", PASS_PLAN, [{"level": "1F", "id": "X99", "forward": "pass", "reverse": "pass", "floor": True, "evidence": "ev.txt"}], 1)
case("额外接口", PASS_PLAN, PASS_MEASURED + [{"level": "1F", "id": "X99", "forward": "pass", "reverse": "pass", "floor": True, "evidence": "ev.txt"}], 1)
case("双向不符", PASS_PLAN, [{"level": "1F", "id": "D07", "forward": "pass", "reverse": "block", "floor": True, "evidence": "ev.txt"}], 1)
case("缺落脚面", PASS_PLAN, [{"level": "1F", "id": "D07", "forward": "pass", "reverse": "pass", "floor": False, "evidence": "ev.txt"}], 1)
case("待核不算通过", [{"level": "1F", "id": "D07", "connects": "a↔b", "source": "图A", "expect": "unknown"}], PASS_MEASURED, 1)
case("无证据文件", PASS_PLAN, [{"level": "1F", "id": "D07", "forward": "pass", "reverse": "pass", "floor": True, "evidence": "missing.txt"}], 1)
case("非法输入", [{"level": "1F", "id": "D07", "source": "图A", "expect": "maybe"}], PASS_MEASURED, 2)


MULTI_PLAN = {"floors": [
    {"level": "1F", "interfaces": [
        {"id": "D01", "connects": "a↔b", "source": "图A", "expect": "pass"},
        {"id": "S01", "connects": "1F↔2F", "source": "楼梯", "expect": "pass"}]},
    {"level": "2F", "interfaces": [
        {"id": "D02", "connects": "c↔d", "source": "图B", "expect": "block"}]},
]}
MULTI_MEASURED = {"floors": [
    {"level": "1F", "interfaces": [
        {"id": "D01", "forward": "pass", "reverse": "pass", "floor": True, "evidence": "ev.txt"},
        {"id": "S01", "forward": "pass", "reverse": "pass", "floor": True, "evidence": "ev.txt"}]},
    {"level": "2F", "interfaces": [
        {"id": "D02", "forward": "block", "reverse": "block", "floor": True, "evidence": "ev.txt"}]},
]}
case("多层嵌套-正常通过", MULTI_PLAN, MULTI_MEASURED, 0)
case("多层嵌套-漏一层", MULTI_PLAN, {"floors": MULTI_MEASURED["floors"][:1]}, 1)
case("多层嵌套-双向不符", MULTI_PLAN, {"floors": [
    MULTI_MEASURED["floors"][0],
    {"level": "2F", "interfaces": [
        {"id": "D02", "forward": "pass", "reverse": "block", "floor": True, "evidence": "ev.txt"}]}]}, 1)


def run_case(workdir: Path, name, plan, measured, expect_exit, evidence):
    (workdir / "plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    (workdir / "measured.json").write_text(json.dumps(measured, ensure_ascii=False), encoding="utf-8")
    if evidence:
        (workdir / "ev.txt").write_text("evidence", encoding="utf-8")
    proc = subprocess.run(
        [PY, str(SCRIPT), str(workdir / "plan.json"), str(workdir / "measured.json")],
        capture_output=True, text=True,
    )
    ok = proc.returncode == expect_exit
    print(f"[{'PASS' if ok else 'FAIL'}] {name}  期望 {expect_exit} 实际 {proc.returncode}")
    if not ok:
        print("  stdout:", proc.stdout.strip()[:200])
        print("  stderr:", proc.stderr.strip()[:200])
    return ok


def main():
    failures = 0
    for name, plan, measured, expect_exit, evidence in CASES:
        with tempfile.TemporaryDirectory() as tmp:
            if not run_case(Path(tmp), name, plan, measured, expect_exit, evidence):
                failures += 1
    print("ALL PASS" if failures == 0 else f"{failures} FAILED")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
