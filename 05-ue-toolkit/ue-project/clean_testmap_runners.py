"""清理 TestMap 里历史遗留的运行期验证 Actor（v1.9.0 起 -game 用 GameMode 命令行开关 spawn）。"""
import json
import unreal

LEVEL = "/Game/Maps/TestMap"
RUNNER_CLASSES = ("RuntimeTestRunner", "RuntimeTestRunnerFull", "RuntimeTestRunnerParity",
                  "RuntimeTestRunnerL4", "ArtWiringProbe", "SkeletalSocketProbe")
report = {"level": LEVEL, "removed": [], "saved": False}

try:
    level_editor = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    level_editor.load_level(LEVEL)
    try:
        actors = unreal.EditorLevelLibrary.get_all_level_actors()
    except Exception:
        actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors()
    for actor in actors:
        try:
            name = actor.get_class().get_name()
        except Exception:
            continue
        if name in RUNNER_CLASSES:
            try:
                unreal.EditorLevelLibrary.destroy_actor(actor)
            except Exception:
                unreal.get_editor_subsystem(unreal.EditorActorSubsystem).destroy_actor(actor)
            report["removed"].append(name)
    report["saved"] = bool(level_editor.save_current_level())
    unreal.log("[CLEANMAP] removed=%s saved=%s" % (report["removed"], report["saved"]))
except Exception as exc:
    report["err"] = str(exc)
    unreal.log("[CLEANMAP] ERROR %s" % exc)

with open("/tmp/realanim/clean_map_report.json", "w", encoding="utf-8") as fh:
    json.dump(report, fh, ensure_ascii=False, indent=2)
print("[CLEANMAP] " + json.dumps(report, ensure_ascii=False))
