"""Test o.data.make_local() in shot_007.blend."""
import os
import sys
import bpy

shot_blend = "output/da9f267e-e68c-4eb3-9bcf-5210a9bab20d/blocking_3d/scene_01/shot_files/shot_007.blend"
bpy.ops.wm.open_mainfile(filepath=shot_blend)

for o in list(bpy.data.objects):
    if o.type == 'CAMERA' and o.data:
        if o.data.library is not None or o.data.override_library is not None:
            o.data.make_local()

bpy.context.view_layer.update()

print("\n--- AFTER DATA MAKE_LOCAL ---")
for o in bpy.data.objects:
    if o.type == 'CAMERA':
        print(f"Cam: {o.name:20s} | is_readonly('lens'): {o.data.is_property_readonly('lens')} | library: {o.data.library} | override: {o.data.override_library}")

