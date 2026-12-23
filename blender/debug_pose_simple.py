"""
debug_pose_simple.py
====================

The simplest possible test: after spawning a rigged character, set ONE
bone's rotation_quaternion to a known value, save, and confirm it
persisted. If this doesn't work, nothing in apply_openpose_to_armature
will work either.

Run:
    blender --background --factory-startup --python debug_pose_simple.py -- \
        --rig female_base_mesh.blend \
        --out simple_pose_test.blend
"""
import bpy
import sys
import os
import math
from mathutils import Quaternion

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pose_retarget as pr


def parse_argv():
    argv = sys.argv
    args = argv[argv.index("--") + 1:] if "--" in argv else []
    rig = None
    out = "simple_pose_test.blend"
    for i, a in enumerate(args):
        if a == "--rig": rig = args[i + 1]
        elif a == "--out": out = args[i + 1]
    return rig, out


def reset_scene():
    for o in list(bpy.data.objects): bpy.data.objects.remove(o, do_unlink=True)
    for m in list(bpy.data.meshes): bpy.data.meshes.remove(m)
    for c in list(bpy.data.collections): bpy.data.collections.remove(c)


def main():
    rig, out = parse_argv()
    rig = os.path.abspath(rig)
    out = os.path.abspath(out)
    reset_scene()

    asset = pr.CharacterAsset(
        id="HERO", blend_path=rig, armature_name="Armature", bone_map="mixamo",
    )
    armature = pr.spawn_rigged_character(
        asset=asset, instance_name="HERO_armature",
        position=(0, 0, 0), facing_deg=0.0, pose_json_path=None,
    )

    print(f"\n--- After spawn ---")
    print(f"  armature mode: {armature.mode}")
    print(f"  bones: {len(armature.pose.bones)}")

    # Pick a bone we'll definitely see if it rotates: the left arm.
    bone_name = "mixamorig:LeftArm"
    pb = armature.pose.bones.get(bone_name)
    if pb is None:
        print(f"  [FATAL] no bone named {bone_name}")
        return

    print(f"  before: {bone_name}.rotation_quaternion = {tuple(pb.rotation_quaternion)}")
    print(f"  before: {bone_name}.matrix_basis = {pb.matrix_basis.to_quaternion()}")

    # Method A: set rotation_quaternion directly (bone-local pose space).
    # 90° around Z should swing the arm noticeably.
    target = Quaternion((0, 0, 1), math.radians(90))
    pb.rotation_mode = "QUATERNION"
    pb.rotation_quaternion = target

    print(f"\n--- After direct rotation_quaternion write ---")
    print(f"  pb.rotation_quaternion = {tuple(pb.rotation_quaternion)}")
    print(f"  pb.matrix_basis        = {pb.matrix_basis.to_quaternion()}")

    bpy.context.view_layer.update()
    print(f"\n--- After view_layer.update ---")
    print(f"  pb.rotation_quaternion = {tuple(pb.rotation_quaternion)}")
    print(f"  pb.matrix_basis        = {pb.matrix_basis.to_quaternion()}")

    # Save and report.
    bpy.ops.wm.save_as_mainfile(filepath=out)
    print(f"\n  saved: {out}")

    # Re-read the bone after saving to see what actually persisted.
    pb_after = armature.pose.bones[bone_name]
    print(f"\n--- After save (still in memory) ---")
    print(f"  pb.rotation_quaternion = {tuple(pb_after.rotation_quaternion)}")


if __name__ == "__main__":
    main()
