"""Inspect camera object properties in shot_007.blend."""
import os
import sys
import bpy

shot_blend = "output/da9f267e-e68c-4eb3-9bcf-5210a9bab20d/blocking_3d/scene_01/shot_files/shot_007.blend"
bpy.ops.wm.open_mainfile(filepath=shot_blend)

print("\n--- CAMERA OBJECT PROPERTIES IN SHOT_007.BLEND ---")
for o in bpy.data.objects:
    if o.type == 'CAMERA':
        print(f"\nObject Name: {o.name}")
        print(f"  o.library: {o.library}")
        print(f"  o.override_library: {o.override_library}")
        if o.override_library:
            print(f"  override reference: {o.override_library.reference}")
            print(f"  override is_system_override: {o.override_library.is_system_override}")
        if o.data:
            print(f"  Data Name: {o.data.name}")
            print(f"  o.data.library: {o.data.library}")
            print(f"  o.data.override_library: {o.data.override_library}")
            print(f"  o.data.is_property_readonly('lens'): {o.data.is_property_readonly('lens')}")

