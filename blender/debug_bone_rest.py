"""
debug_bone_rest.py
==================

Print the rest-pose direction of every bone in the MIXAMO map after
spawn_rigged_character normalizes the character. This tells us what
rotations we should be computing in apply_openpose_to_armature.
"""
import bpy
import sys
import os
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pose_retarget as pr


def parse_argv():
    argv = sys.argv
    args = argv[argv.index("--") + 1:] if "--" in argv else []
    rig = None
    for i, a in enumerate(args):
        if a == "--rig": rig = args[i + 1]
    return rig


def reset_scene():
    for o in list(bpy.data.objects): bpy.data.objects.remove(o, do_unlink=True)
    for m in list(bpy.data.meshes): bpy.data.meshes.remove(m)
    for c in list(bpy.data.collections): bpy.data.collections.remove(c)


def main():
    rig = os.path.abspath(parse_argv())
    reset_scene()

    asset = pr.CharacterAsset(
        id="HERO", blend_path=rig, armature_name="Armature", bone_map="mixamo",
    )
    armature = pr.spawn_rigged_character(
        asset=asset, instance_name="HERO_armature",
        position=(0, 0, 0), facing_deg=0.0, pose_json_path=None,
    )

    bone_map = pr.BONE_MAPS["mixamo"]
    bones_of_interest = [bone_map.head] + list(bone_map.limbs.values())

    print("\n--- Bone rest directions (armature space) ---")
    print("  bone                              head_local        tail_local        direction       length")
    for bone_name in bones_of_interest:
        b = armature.pose.bones.get(bone_name)
        if b is None:
            # Try suffix match
            suffix = bone_name.split(":")[-1] if ":" in bone_name else bone_name
            for pb in armature.pose.bones:
                if pb.name == suffix or pb.name.endswith(":" + suffix):
                    b = pb
                    break
        if b is None:
            print(f"  {bone_name}: NOT FOUND")
            continue

        # bone.matrix_local is the rest matrix in armature space.
        # bone.head_local / bone.tail_local are the rest endpoints.
        head = b.bone.head_local
        tail = b.bone.tail_local
        direction = (tail - head)
        length = direction.length
        if length > 0:
            direction = direction / length
        h = tuple(round(x, 2) for x in head)
        t = tuple(round(x, 2) for x in tail)
        d = tuple(round(x, 3) for x in direction)
        print(f"  {bone_name:35s} {h}  {t}  {d}  {length:.3f}")

    # Also print the armature's world matrix to check what space the rest
    # data is currently in.
    print("\n--- Armature world matrix ---")
    print(armature.matrix_world)
    print(f"  location: {tuple(armature.location)}")
    print(f"  rotation: {tuple(armature.rotation_euler)}")
    print(f"  scale:    {tuple(armature.scale)}")


if __name__ == "__main__":
    main()
