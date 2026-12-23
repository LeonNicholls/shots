"""Test cleaning up duplicate linked cameras in shot_007.blend."""
import os
import sys
import bpy

shot_blend = "output/da9f267e-e68c-4eb3-9bcf-5210a9bab20d/blocking_3d/scene_01/shot_files/shot_007.blend"
bpy.ops.wm.open_mainfile(filepath=shot_blend)

# 1. Make camera objects local
bpy.ops.object.select_all(action='DESELECT')
for o in list(bpy.data.objects):
    if (o.type == 'CAMERA' or (o.type == 'EMPTY' and (o.name.endswith('_FP') or o.name.endswith('_FT')))):
        if o.override_library is not None:
            o.select_set(True)

if bpy.context.selected_objects:
    bpy.context.view_layer.objects.active = bpy.context.selected_objects[0]
    bpy.ops.object.make_local(type='SELECT_OBJECT')

# 2. Make camera data blocks local
for o in list(bpy.data.objects):
    if o.type == 'CAMERA' and o.data:
        if o.data.library is not None or o.data.override_library is not None:
            o.data.make_local()

# 3. Remove lingering linked duplicate cameras
for o in list(bpy.data.objects):
    if (o.type == 'CAMERA' or (o.type == 'EMPTY' and (o.name.endswith('_FP') or o.name.endswith('_FT')))):
        if o.library is not None:
            bpy.data.objects.remove(o, do_unlink=True)

bpy.context.view_layer.update()

print("\n--- FINAL CLEAN CAMERA OBJECTS IN SCENE ---")
for o in bpy.data.objects:
    if o.type == 'CAMERA':
        print(f"Cam: {o.name:20s} | is_readonly('lens'): {o.data.is_property_readonly('lens')} | library: {o.library} | data.library: {o.data.library}")
