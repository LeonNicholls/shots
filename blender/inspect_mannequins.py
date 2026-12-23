"""Inspect mannequin positions across base_scene.blend and shot blend files."""
import os
import sys
import bpy

base_blend = "output/da9f267e-e68c-4eb3-9bcf-5210a9bab20d/blocking_3d/scene_01/base_scene.blend"
shot_blend = "output/da9f267e-e68c-4eb3-9bcf-5210a9bab20d/blocking_3d/scene_01/shot_files/shot_001.blend"

if os.path.exists(base_blend):
    print(f"\n--- BASE SCENE: {base_blend} ---")
    bpy.ops.wm.open_mainfile(filepath=base_blend)
    for obj in bpy.data.objects:
        if any(k in obj.name for k in ["LIEUTENANT", "DR_VALENTINE", "CHLOE", "Char_"]):
            print(f"Obj: {obj.name:30s} | Loc: {[round(v, 3) for v in obj.location]} | WorldLoc: {[round(v, 3) for v in obj.matrix_world.translation]} | Parent: {obj.parent.name if obj.parent else None}")

if os.path.exists(shot_blend):
    print(f"\n--- SHOT 001: {shot_blend} ---")
    bpy.ops.wm.open_mainfile(filepath=shot_blend)
    for obj in bpy.data.objects:
        if any(k in obj.name for k in ["LIEUTENANT", "DR_VALENTINE", "CHLOE", "Char_"]):
            print(f"Obj: {obj.name:30s} | Loc: {[round(v, 3) for v in obj.location]} | WorldLoc: {[round(v, 3) for v in obj.matrix_world.translation]} | Parent: {obj.parent.name if obj.parent else None} | Override: {obj.override_library}")
