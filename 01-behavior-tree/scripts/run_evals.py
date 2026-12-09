#!/usr/bin/env python3
"""Run / record behavior evals for this skill.

These evals are prompts with expected behavior, not unit tests. This script
gives them a home and a pass/fail ledger so coverage is visible.

Usage:
    python scripts/run_evals.py --list
    python scripts/run_evals.py --record E1=pass
    python scripts/run_evals.py --report
    python scripts/run_evals.py --reset
Exit codes:
    0 = ok
    1 = unknown case / bad record syntax
    2 = eval file missing or invalid
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVALS = os.path.join(ROOT, "evals", "evals.json")
RESULTS = os.path.join(ROOT, "evals", "results.json")
VALID = ("pass", "fail", "skip")


def load_evals():
    try:
        with open(EVALS, encoding="utf-8") as fh:
            return json.load(fh)["cases"]
    except OSError as exc:
        print(f"cannot read {EVALS}: {exc}")
        sys.exit(2)
    except (json.JSONDecodeError, KeyError) as exc:
        print(f"invalid evals file: {exc}")
        sys.exit(2)


def load_results():
    try:
        with open(RESULTS, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError):
        return {}


def save_results(data):
    with open(RESULTS, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def main(argv):
    cases = load_evals()
    by_id = {c["id"]: c for c in cases}

    if "--list" in argv or len(argv) == 1:
        for c in cases:
            print(f"{c['id']:>3}  [{c['layer']}]  {c['prompt']}")
            print(f"      -> {c['expect']}")
        print(f"\n{len(cases)} case(s). Record with: --record <id>=pass|fail|skip")
        return 0

    if "--reset" in argv:
        if os.path.exists(RESULTS):
            os.remove(RESULTS)
        print("results cleared")
        return 0

    if "--record" in argv:
        idx = argv.index("--record")
        if idx + 1 >= len(argv):
            print("--record needs an argument like E1=pass")
            return 1
        raw = argv[idx + 1]
        if "=" not in raw:
            print("record must be <id>=<pass|fail|skip>")
            return 1
        cid, verdict = raw.split("=", 1)
        cid, verdict = cid.strip(), verdict.strip().lower()
        if cid not in by_id:
            print(f"unknown case: {cid}")
            return 1
        if verdict not in VALID:
            print(f"verdict must be one of {VALID}")
            return 1
        data = load_results()
        data[cid] = verdict
        save_results(data)
        print(f"recorded {cid}={verdict}")
        return 0

    if "--report" in argv:
        data = load_results()
        counts = {"pass": 0, "fail": 0, "skip": 0, "unrun": 0}
        for c in cases:
            raw = data.get(c["id"], "unrun")
            v = raw.get("verdict", "unrun") if isinstance(raw, dict) else raw
            counts[v] += 1
            print(f"{c['id']:>3}  {v}")
        total = len(cases)
        print(f"\npass {counts['pass']}/{total}  fail {counts['fail']}  skip {counts['skip']}  unrun {counts['unrun']}")
        return 0

    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
