#!/usr/bin/env python3
"""把运行期验收用的 runner 放进目标关卡（在引擎内运行）。

用途：迁移验收第 5 层闸门"完整行为"——在目标工程里放一个 RuntimeTestRunnerFull，
`-game` 启动后自动 spawn 测试 Pawn + Dummy 并跑行为树，日志输出 [BT]/[TEST] 行。

环境变量：
  DSH_LEVEL         关卡资产路径（默认 /Game/Maps/TestMap）
  DSH_TREE          行为树资产路径（默认 /Game/AI/BT_MonsterFull.BT_MonsterFull）
  DSH_RUN_SECONDS   跑多少秒（默认 8）
  DSH_RUNNER_CLASS  runner 类名（默认 RuntimeTestRunnerFull）
  DSH_PLACE_OUT     报告输出路径（默认 <工程>/place_tree_report.json）

运行：
    DSH_TREE=/Game/AI/BT_MonsterFull.BT_MonsterFull \
      UnrealEditor-Cmd <工程>.uproject -run=pythonscript -script=ue_place_runner.py \
      -nullrhi -unattended -nosplash -stdout
"""
import json
import os
import sys
import traceback

import unreal

LEVEL = os.environ.get("DSH_LEVEL", "/Game/Maps/TestMap")
TREE = os.environ.get("DSH_TREE", "/Game/AI/BT_MonsterFull.BT_MonsterFull")
RUN_SECONDS = float(os.environ.get("DSH_RUN_SECONDS", "8"))
RUNNER_CLASS = os.environ.get("DSH_RUNNER_CLASS", "RuntimeTestRunnerFull")
RUNNER_CLASSES = ("RuntimeTestRunner", "RuntimeTestRunnerFull", "RuntimeTestRunnerParity",
                  "RuntimeTestRunnerL4")

try:
    OUT = os.environ.get("DSH_PLACE_OUT") or os.path.join(unreal.Paths.project_dir(),
                                                          "place_tree_report.json")
except Exception:
    OUT = os.environ.get("DSH_PLACE_OUT", "/tmp/place_tree_report.json")

report = {"level": LEVEL, "tree": TREE, "run_seconds": RUN_SECONDS,
          "runner_class": RUNNER_CLASS, "out": OUT}


def destroy_runner(actor):
    try:
        unreal.EditorLevelLibrary.destroy_actor(actor)
    except Exception:
        unreal.get_editor_subsystem(unreal.EditorActorSubsystem).destroy_actor(actor)


def main():
    try:
        level_editor = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
        level_editor.load_level(LEVEL)

        removed = []
        try:
            actors = unreal.EditorLevelLibrary.get_all_level_actors()
        except Exception:
            actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors()
        for actor in actors:
            try:
                class_name = actor.get_class().get_name()
            except Exception:
                continue
            if class_name in RUNNER_CLASSES:
                destroy_runner(actor)
                removed.append(class_name)
        report["removed"] = removed

        runner_cls = getattr(unreal, RUNNER_CLASS, None)
        if runner_cls is None:
            raise RuntimeError("找不到 runner 类：unreal.%s" % RUNNER_CLASS)
        runner = unreal.EditorLevelLibrary.spawn_actor_from_class(
            runner_cls, unreal.Vector(0.0, 0.0, 0.0))
        if runner is None:
            raise RuntimeError("spawn_actor_from_class 返回 None")
        runner.set_editor_property("tree_path", TREE)
        runner.set_editor_property("run_seconds", RUN_SECONDS)
        applied = {"tree_path": str(runner.get_editor_property("tree_path")),
                   "run_seconds": str(runner.get_editor_property("run_seconds"))}
        report["spawned"] = str(runner.get_path_name())
        report["properties"] = applied

        saved = unreal.EditorLevelLibrary.save_current_level()
        report["saved"] = bool(saved)
        report["ok"] = bool(saved)
    except Exception as exc:
        report["ok"] = False
        report["error"] = repr(exc)
        report["traceback"] = traceback.format_exc()

    os.makedirs(os.path.dirname(os.path.abspath(OUT)), exist_ok=True)
    try:
        with open(OUT, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
    except OSError as exc:
        report["write_error"] = repr(exc)
    unreal.log("PLACE_RESULT ok=%s saved=%s tree=%s out=%s" % (
        report.get("ok"), report.get("saved"), TREE, OUT))
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
