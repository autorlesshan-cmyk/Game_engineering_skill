"""审计 FBX：网格、骨架、动作、帧范围、三角面。

用法：
  blender -b --python scripts/blender_fbx_audit.py -- --out audit.json file1.fbx [file2.fbx ...]
"""
import bpy, json, sys

argv = sys.argv
argv = argv[argv.index("--") + 1:] if "--" in argv else []
out = "fbx_audit.json"
files = []
i = 0
while i < len(argv):
    if argv[i] == "--out" and i + 1 < len(argv):
        out = argv[i + 1]; i += 2
    else:
        files.append(argv[i]); i += 1

results = []
for path in files:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    try:
        bpy.ops.import_scene.fbx(filepath=path)
    except Exception as exc:
        results.append({"file": path, "error": str(exc)[:200]}); continue

    meshes, arms = [], []
    for ob in bpy.context.scene.objects:
        if ob.type == "MESH":
            me = ob.data
            me.calc_loop_triangles()
            meshes.append({
                "name": ob.name,
                "triangles": len(me.loop_triangles),
                "vertices": len(me.vertices),
                "uv_layers": [u.name for u in me.uv_layers],
                "materials": [m.name for m in me.materials if m],
                "vertex_groups": len(ob.vertex_groups),
            })
        elif ob.type == "ARMATURE":
            arms.append({"name": ob.name, "bones": len(ob.data.bones)})

    actions = []
    for act in bpy.data.actions:
        fr = act.frame_range
        actions.append({"name": act.name, "start": round(fr[0], 1), "end": round(fr[1], 1),
                        "frames": round(fr[1] - fr[0] + 1, 1)})

    results.append({
        "file": path,
        "fps": bpy.context.scene.render.fps,
        "meshes": meshes,
        "armatures": arms,
        "actions": actions,
    })

with open(out, "w", encoding="utf-8") as fh:
    json.dump(results, fh, ensure_ascii=False, indent=2)
print("WROTE", out)
