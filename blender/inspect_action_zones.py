"""Inspect Action Zone coordinates and character placements in base_scene.blend."""
import os
import sys
import bpy

base_blend = "output/da9f267e-e68c-4eb3-9bcf-5210a9bab20d/blocking_3d/scene_01/base_scene.blend"
bpy.ops.wm.open_mainfile(filepath=base_blend)

print("\n--- ACTION ZONES / EMPTIES IN BASE_SCENE.BLEND ---")
for obj in bpy.data.objects:
    if "zone" in obj.name.lower() or "slot" in obj.name.lower() or obj.type == 'EMPTY':
        if not obj.name.endswith("_FP") and not obj.name.endswith("_FT"):
            print(f"Empty: {obj.name:35s} | Loc: {[round(v, 3) for v in obj.location]} | Parent: {obj.parent.name if obj.parent else None}")

print("\n--- COLLECTIONS IN BASE_SCENE.BLEND ---")
for col in bpy.data.collections:
    print(f"Collection: {col.name} | Objects: {[o.name for o in col.objects]}")

