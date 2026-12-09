import unreal, json
out={}
try:
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    ok = les.new_level("/Game/Maps/TestMap")
    out["new_level"]=bool(ok)
    les.save_current_level()
    out["saved"]=True
except Exception as e:
    out["err"]=f"{type(e).__name__}: {str(e)[:200]}"
open("/Users/hanzijian/Documents/ue-cpp/map_report.json","w").write(json.dumps(out,ensure_ascii=False,indent=2))
