"""新进程回读 /Game/Archer 真实导入资产（证明导入结果持久化到磁盘，不是同进程内存态）。"""
import json
import unreal

OUT = "/tmp/realanim/asset_verify.json"
report = {"schema": "ue_realanim_asset_verify/1", "engine": str(unreal.SystemLibrary.get_engine_version())}


def log(msg):
    unreal.log("[UE-ASSET] " + str(msg))


def safe(fn, default=None):
    try:
        return fn()
    except Exception as exc:
        log("ERR " + str(exc))
        return default


mesh = unreal.load_asset("/Game/Archer/SK_Archer.SK_Archer")
combo = unreal.load_asset("/Game/Archer/AS_Combo_02.AS_Combo_02")
idle = unreal.load_asset("/Game/Archer/AS_Idle.AS_Idle")

report["mesh_exists"] = mesh is not None
report["combo_exists"] = combo is not None
report["idle_exists"] = idle is not None

if mesh:
    st = unreal.ArtAssetTools.get_skeletal_mesh_stats(mesh)
    report["mesh"] = {
        "path": mesh.get_path_name(),
        "bones": int(st.bones),
        "sockets": int(st.sockets),
        "skeleton": str(st.skeleton_path),
        "socket_details": [str(s) for s in st.socket_details],
        "bone_names": [str(b) for b in st.bone_names],
    }
    log("mesh bones=%d sockets=%d skeleton=%s socket=%s" % (
        st.bones, st.sockets, st.skeleton_path, [str(s) for s in st.socket_details]))
    log("bone_names=" + ",".join(str(b) for b in st.bone_names))

if combo:
    st = unreal.ArtAssetTools.get_anim_sequence_stats(combo)
    report["combo"] = {"path": combo.get_path_name(), "length": float(st.length), "frames": int(st.frames),
                       "fps": float(st.frame_rate), "skeleton": str(st.skeleton_path)}
    log("combo len=%.4f frames=%d fps=%.3f skeleton=%s" % (
        st.length, st.frames, st.frame_rate, st.skeleton_path))

if idle:
    st = unreal.ArtAssetTools.get_anim_sequence_stats(idle)
    report["idle"] = {"path": idle.get_path_name(), "length": float(st.length), "frames": int(st.frames),
                      "fps": float(st.frame_rate), "skeleton": str(st.skeleton_path)}
    log("idle len=%.4f frames=%d fps=%.3f skeleton=%s" % (
        st.length, st.frames, st.frame_rate, st.skeleton_path))

if mesh and combo:
    report["skeleton_matches"] = report["mesh"]["skeleton"] == report["combo"]["skeleton"] == report.get("idle", {}).get("skeleton")
    log("skeleton_matches_combo_idle=%d" % (1 if report["skeleton_matches"] else 0))

report["ok"] = bool(mesh and combo and idle and report.get("skeleton_matches"))
with open(OUT, "w", encoding="utf-8") as fh:
    json.dump(report, fh, ensure_ascii=False, indent=2)
log("DONE ok=%d -> %s" % (1 if report["ok"] else 0, OUT))
