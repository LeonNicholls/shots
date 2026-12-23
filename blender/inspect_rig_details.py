"""Inspect RiggedCamera.blend constraints in detail."""
import os
import sys
import bpy

rig_path = "blender/cameras/RiggedCamera.blend"
bpy.ops.wm.open_mainfile(filepath=rig_path)

for obj in bpy.data.objects:
    print(f"\nObject: {obj.name} (type: {obj.type})")
    print(f"  Location: {obj.location}")
    print(f"  Rotation Euler: {obj.rotation_euler}")
    print(f"  Constraints:")
    for c in obj.constraints:
        print(f"    - Type: {c.type} | Name: {c.name}")
        for prop in dir(c):
            if not prop.startswith("_") and prop in ["target", "track_axis", "up_axis", "use_target_z", "subtarget", "influence"]:
                print(f"      {prop}: {getattr(c, prop)}")
