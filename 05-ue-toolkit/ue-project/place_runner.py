import unreal, json
out={}
try:
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    les.load_level("/Game/Maps/TestMap")
    actor = unreal.EditorLevelLibrary.spawn_actor_from_class(unreal.RuntimeTestRunner, unreal.Vector(0,0,0))
    out["spawned"]=str(actor) if actor else None
    les.save_current_level()
    out["saved"]=True
except Exception as e:
    out["err"]=f"{type(e).__name__}: {str(e)[:300]}"
open("/Users/hanzijian/Documents/ue-cpp/place_report.json","w").write(json.dumps(out,ensure_ascii=False,indent=2))
