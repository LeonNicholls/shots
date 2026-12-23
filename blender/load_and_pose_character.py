"""
load_and_pose_character.py
==========================

Sample script: load a character (using simple shape fallback), place it in
the scene, and save the result.

This script replaces the previous version that used rigged meshes and OpenPose.
It now strictly uses the primitive humanoid builder from scene_builder.py.

Usage:
    blender --background --factory-startup --python load_and_pose_character.py -- \
        --out posed_character.blend
"""

import bpy
import os
import sys
from math import radians
from dataclasses import dataclass, field
from typing import List, Tuple, Dict, Any

# Make blender modules importable from the script's directory.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import scene_builder as sb

def _reset_scene():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    for m in list(bpy.data.meshes):
        bpy.data.meshes.remove(m)
    for c in list(bpy.data.collections):
        bpy.data.collections.remove(c)
    for cam in list(bpy.data.cameras):
        bpy.data.cameras.remove(cam)
    for lt in list(bpy.data.lights):
        bpy.data.lights.remove(lt)

def _save(path: str):
    abs_path = os.path.abspath(path)
    bpy.ops.wm.save_as_mainfile(filepath=abs_path)
    print(f"  saved:       {abs_path}")

def main():
    argv = sys.argv
    args = argv[argv.index("--") + 1:] if "--" in argv else []
    
    out_path = "character_fallback.blend"
    i = 0
    while i < len(args):
        if args[i] == "--out":
            out_path = args[i+1]
            i += 2
        else:
            i += 1

    print("\n[simple-shapes] generating character fallback scene")
    _reset_scene()
    
    # Create a default scene collection for objects
    if "Scene Collection" not in bpy.data.collections:
        scene_collection = bpy.data.collections.new("Scene Collection")
        bpy.context.scene.collection.children.link(scene_collection)

    spec = sb.CharacterSpec(
        id="HERO",
        position=(0, 0, 0),
        facing_deg=0.0,
        pose_key="standing_01",
        eye_z=1.75
    )

    parts = sb.build_primitive_character(spec)
    sb.apply_primitive_pose(parts, spec.pose_key)

    print(f"  generated character: {spec.id}")
    print(f"  parts count: {len(parts)}")
    
    _save(out_path)

if __name__ == "__main__":
    main()
