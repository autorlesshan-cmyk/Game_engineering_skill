"""Blender 结构审计：包围盒、三角面、UV、骨架、形态键、动作。

用法（Blender 命令行）：
    blender -b model.blend --python scripts/blender_audit.py -- --out audit.json [--frame-action attack --frame 12]

只读：不修改场景、不保存文件。
"""
import bpy
import json
import sys
from mathutils import Vector


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    out = "audit.json"
    frame_action = None
    frame = None
    i = 0
    while i < len(argv):
        if argv[i] == "--out" and i + 1 < len(argv):
            out = argv[i + 1]; i += 2
        elif argv[i] == "--frame-action" and i + 1 < len(argv):
            frame_action = argv[i + 1]; i += 2
        elif argv[i] == "--frame" and i + 1 < len(argv):
            frame = int(argv[i + 1]); i += 2
        else:
            i += 1
    return out, frame_action, frame


def mesh_report(obj):
    me = obj.data
    me.calc_loop_triangles()
    world = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    xs = [v.x for v in world]; ys = [v.y for v in world]; zs = [v.z for v in world]
    return {
        "name": obj.name,
        "triangles": len(me.loop_triangles),
        "vertices": len(me.vertices),
        "uv_layers": [uv.name for uv in me.uv_layers],
        "materials": [m.name if m else None for m in me.materials],
        "shape_keys": len(me.shape_keys.key_blocks) if me.shape_keys else 0,
        "bbox_world": {
            "min": [min(xs), min(ys), min(zs)],
            "max": [max(xs), max(ys), max(zs)],
            "size": [max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)],
        },
        "modifiers": [m.type for m in obj.modifiers],
        "vertex_groups": len(obj.vertex_groups),
    }


def armature_report(obj):
    bones = obj.data.bones
    return {
        "name": obj.name,
        "bones": len(bones),
        "bone_names": [b.name for b in bones][:40],
        "bone_heads": {b.name: [round(v, 4) for v in b.head_local] for b in list(bones)[:20]},
    }


def action_report(act):
    fr = act.frame_range
    return {
        "name": act.name,
        "frame_range": [fr[0], fr[1]],
        "fcurves": len(act.fcurves) if hasattr(act, "fcurves") else None,
    }


def main():
    out, frame_action, frame = parse_args()
    scene = bpy.context.scene

    meshes = [mesh_report(o) for o in scene.objects if o.type == "MESH"]
    armatures = [armature_report(o) for o in scene.objects if o.type == "ARMATURE"]
    actions = [action_report(a) for a in bpy.data.actions]

    result = {
        "file": bpy.data.filepath,
        "fps": scene.render.fps,
        "meshes": meshes,
        "armatures": armatures,
        "actions": actions,
        "totals": {
            "triangles": sum(m["triangles"] for m in meshes),
            "materials": len({mat for m in meshes for mat in m["materials"] if mat}),
            "bones": sum(a["bones"] for a in armatures),
            "shape_keys": sum(m["shape_keys"] for m in meshes),
        },
    }

    # 采样帧：把指定动作设为活动并求值，输出骨骼位置
    if frame_action and frame is not None:
        arm = next((o for o in scene.objects if o.type == "ARMATURE"), None)
        act = bpy.data.actions.get(frame_action)
        if arm and act:
            if not arm.animation_data:
                arm.animation_data_create()
            arm.animation_data.action = act
            scene.frame_set(frame)
            depsgraph = bpy.context.evaluated_depsgraph_get()
            evaluated = arm.evaluated_get(depsgraph)
            result["frame_sample"] = {
                "action": frame_action,
                "frame": frame,
                "bones": {b.name: [round(v, 4) for v in b.head_local] for b in evaluated.data.bones},
            }
        else:
            result["frame_sample"] = {"error": "找不到骨架或动作"}

    with open(out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print("WROTE", out)


main()
