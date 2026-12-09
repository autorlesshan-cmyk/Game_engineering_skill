"""把运行期验证用的 runner 放进关卡，并配置行为树 / 计时参数。

环境变量：
  DSH_LEVEL         关卡资产路径（默认 /Game/Maps/TestMap）
  DSH_TREE          行为树资产路径（默认 /Game/AI/BT_MonsterFull.BT_MonsterFull）
  DSH_RUN_SECONDS   跑多少秒（默认 8）
  DSH_DESTROY_AT    多少秒后销毁目标 Dummy 模拟“目标清空”（默认 -1 = 不销毁；仅 Full runner）
  DSH_RUNNER_CLASS  运行期 runner 类名（默认 RuntimeTestRunnerFull；
                    v1.5.0 新增 RuntimeTestRunnerParity；
                    v1.7.0 新增 RuntimeTestRunnerL4）
  DSH_L4_MODE       v1.7.0：L4 用例模式（Die/Stun/Multi/Reuse），仅 RuntimeTestRunnerL4 用
  DSH_SECONDARY_TREE v1.7.0：第二棵树（仅 Die 用例：另一只 AI 的战斗树）
  DSH_STUN_AT        v1.7.0：Stun 用例置 bStunned 的时刻（默认 1.5）
  DSH_AI_COUNT      v1.8.0：Multi 用例 AI 数量（默认 8；配合 DSH_TREE=BT_MonsterSwarm8 跑 8 AI）
  DSH_SWARM_RADIUS  v1.8.0：Multi 用例 AI 围绕 Dummy 的出生半径（默认 600）
  DSH_PLACE_OUT     报告输出路径（默认 <Project>/place_tree_report.json）

用法示例（v1.4.0 巡逻验证）：
  DSH_TREE=/Game/AI/BT_MonsterPatrol.BT_MonsterPatrol \
  DSH_DESTROY_AT=2.0 \
  UnrealEditor-Cmd <Project>.uproject -run=pythonscript -script=place_tree_runner.py \
      -nullrhi -unattended -nosplash -stdout
"""
import json
import os
import traceback

import unreal

LEVEL = os.environ.get("DSH_LEVEL", "/Game/Maps/TestMap")
TREE = os.environ.get("DSH_TREE", "/Game/AI/BT_MonsterFull.BT_MonsterFull")
RUN_SECONDS = float(os.environ.get("DSH_RUN_SECONDS", "8"))
DESTROY_AT = float(os.environ.get("DSH_DESTROY_AT", "-1"))
RUNNER_CLASS = os.environ.get("DSH_RUNNER_CLASS", "RuntimeTestRunnerFull")
RUNNER_CLASSES = ("RuntimeTestRunner", "RuntimeTestRunnerFull", "RuntimeTestRunnerParity",
                  "RuntimeTestRunnerL4")
L4_MODE = os.environ.get("DSH_L4_MODE", "Multi")
SECONDARY_TREE = os.environ.get("DSH_SECONDARY_TREE", "")
STUN_AT = float(os.environ.get("DSH_STUN_AT", "1.5"))
# v1.8.0：Multi 用例多 AI 规模（默认 8，可配 16；也支持命令行 -ai=N 覆盖）
AI_COUNT = int(os.environ.get("DSH_AI_COUNT", "8"))
SWARM_RADIUS = float(os.environ.get("DSH_SWARM_RADIUS", "600"))

try:
    OUT = os.environ.get("DSH_PLACE_OUT") or os.path.join(unreal.Paths.project_dir(), "place_tree_report.json")
except Exception:
    OUT = os.environ.get("DSH_PLACE_OUT", "/tmp/place_tree_report.json")

report = {"level": LEVEL, "tree": TREE, "run_seconds": RUN_SECONDS,
          "runner_class": RUNNER_CLASS, "destroy_target_at": DESTROY_AT, "out": OUT}
if RUNNER_CLASS == "RuntimeTestRunnerL4":
    report.update({"l4_mode": L4_MODE, "secondary_tree": SECONDARY_TREE, "stun_at": STUN_AT,
                   "ai_count": AI_COUNT, "swarm_radius": SWARM_RADIUS})


def destroy_runner(actor):
    try:
        unreal.EditorLevelLibrary.destroy_actor(actor)
    except Exception:
        unreal.get_editor_subsystem(unreal.EditorActorSubsystem).destroy_actor(actor)


def main():
    try:
        level_editor = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
        level_editor.load_level(LEVEL)

        # 清掉旧的运行期验证 actor，避免两个 runner 同时退出进程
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
            raise RuntimeError(f"找不到 runner 类：unreal.{RUNNER_CLASS}")
        runner = unreal.EditorLevelLibrary.spawn_actor_from_class(
            runner_cls, unreal.Vector(0.0, 0.0, 0.0))
        if runner is None:
            raise RuntimeError("spawn_actor_from_class 返回 None")
        runner.set_editor_property("tree_path", TREE)
        runner.set_editor_property("run_seconds", RUN_SECONDS)
        applied = {"tree_path": str(runner.get_editor_property("tree_path")),
                   "run_seconds": str(runner.get_editor_property("run_seconds"))}
        if RUNNER_CLASS == "RuntimeTestRunnerL4":
            # v1.7.0：L4 用例属性（Die/Stun/Multi/Reuse + 第二棵树 + 各用例时刻）
            def set_prop(name, value):
                try:
                    runner.set_editor_property(name, value)
                    applied[name] = str(runner.get_editor_property(name))
                except Exception as exc:
                    report.setdefault("warnings", []).append(f"{name} 未设置：{exc}")

            set_prop("mode", L4_MODE)
            set_prop("secondary_tree_path", SECONDARY_TREE)
            set_prop("stun_at", STUN_AT)
            set_prop("destroy_at", DESTROY_AT if DESTROY_AT > 0 else 2.5)
            # v1.8.0：多 AI 规模参数化（8 默认，可扩 16）
            set_prop("ai_count", AI_COUNT)
            set_prop("swarm_radius", SWARM_RADIUS)
        else:
            try:
                runner.set_editor_property("destroy_target_at", DESTROY_AT)
                applied["destroy_target_at"] = str(runner.get_editor_property("destroy_target_at"))
            except Exception as exc:
                report.setdefault("warnings", []).append(f"destroy_target_at 未设置：{exc}")
        report["runner_class"] = RUNNER_CLASS
        report["spawned"] = str(runner)
        report["properties"] = applied
        report["saved"] = bool(level_editor.save_current_level())
    except Exception as exc:
        report["err"] = traceback.format_exc()[-1200:]
        report["saved"] = False

    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print(f"[place] runner={RUNNER_CLASS} tree={TREE} run={RUN_SECONDS} destroyAt={DESTROY_AT} "
          f"saved={report.get('saved')} -> {OUT}")


main()
