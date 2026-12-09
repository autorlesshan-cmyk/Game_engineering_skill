import unreal, json

out = {}
try:
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    les.load_level("/Game/Maps/TestMap")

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
        if class_name in ("RuntimeTestRunner", "RuntimeTestRunnerFull"):
            try:
                unreal.EditorLevelLibrary.destroy_actor(actor)
            except Exception:
                unreal.get_editor_subsystem(unreal.EditorActorSubsystem).destroy_actor(actor)
            removed.append(class_name)

    runner = unreal.EditorLevelLibrary.spawn_actor_from_class(unreal.RuntimeTestRunnerFull, unreal.Vector(0, 0, 0))
    out["removed"] = removed
    out["spawned"] = str(runner) if runner else None
    les.save_current_level()
    out["saved"] = True
except Exception as exc:
    import traceback
    out["err"] = traceback.format_exc()[-800:]

with open("/Users/hanzijian/Documents/ue-cpp/place_full_report.json", "w", encoding="utf-8") as fh:
    json.dump(out, fh, ensure_ascii=False, indent=2)
