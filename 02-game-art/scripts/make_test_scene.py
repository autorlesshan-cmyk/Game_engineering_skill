"""生成一个带骨架、UV、动作的测试 .blend，用于验证 blender_audit.py。

用法：
    blender -b --python scripts/make_test_scene.py -- --out /tmp/art-test.blend
"""
import bpy
import sys

argv = sys.argv
argv = argv[argv.index("--") + 1:] if "--" in argv else []
out = "/tmp/art-test.blend"
if "--out" in argv:
    out = argv[argv.index("--out") + 1]

bpy.ops.wm.read_factory_settings(use_empty=True)

# 网格 + UV
bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 0.5))
body = bpy.context.active_object
body.name = "Body"
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.uv.smart_project()
bpy.ops.object.mode_set(mode="OBJECT")

# 骨架
bpy.ops.object.armature_add(location=(0, 0, 0))
arm = bpy.context.active_object
arm.name = "Rig"
bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode="EDIT")
bone = arm.data.edit_bones[0]
bone.name = "root"
bone.head = (0, 0, 0)
bone.tail = (0, 0, 1)
bpy.ops.object.mode_set(mode="OBJECT")

# 动作
arm.animation_data_create()
action = bpy.data.actions.new("attack")
arm.animation_data.action = action
bpy.context.scene.frame_set(1)
arm.location = (0, 0, 0)
arm.keyframe_insert("location", frame=1)
bpy.context.scene.frame_set(12)
arm.location = (0, 0.5, 0)
arm.keyframe_insert("location", frame=12)

bpy.context.scene.render.fps = 30
bpy.ops.wm.save_as_mainfile(filepath=out)
print("SAVED", out)
