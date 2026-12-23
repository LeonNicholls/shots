"""
debug_male_rig.py
=================

Diagnose why the male rig isn't deforming when bones are posed. Three
checks:

1. Print the bone hierarchy — confirm whether bones are parented in
   chains (UpperArm parent of Forearm, etc.) or all flat off the root.
2. Print the mesh's Armature modifier target — confirm it's bound to
   the appended armature.
3. Set bip L UpperArm's rotation directly with rotation_quaternion
   (90° around Z) and save. If the mesh visibly rotates, the rig is
   fine and our retargeter math is the problem. If not, something
   deeper is broken.

Run:
    blender --background --factory-startup --python debug_male_rig.py -- \
        --rig male.blend \
        --out male_debug.blend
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
    out = "male_debug.blend"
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
        id="HERO", blend_path=rig,
        armature_name="bip", bone_map="biped", facing_offset_deg=-90,
    )
    armature = pr.spawn_rigged_character(
        asset=asset, instance_name="HERO_armature",
        position=(0, 0, 0), facing_deg=0.0, pose_json_path=None,
    )

    print("\n=== Bone hierarchy ===")
    print(f"  total bones: {len(armature.pose.bones)}")
    roots = [b for b in armature.pose.bones if b.parent is None]
    print(f"  root-level bones (parent=None): {len(roots)}")
    for r in roots:
        n_descendants = len(r.children_recursive) if hasattr(r, 'children_recursive') else 'n/a'
        print(f"    {r.name}: {len(r.children)} children, {n_descendants} descendants")

    print("\n=== Specific bone parentage (key chains) ===")
    for name in ["bip L UpperArm", "bip L Forearm", "bip L Hand",
                 "bip R UpperArm", "bip R Forearm",
                 "bip L Thigh", "bip L Calf", "bip L Foot",
                 "bip Spine", "bip Neck", "bip Head"]:
        b = armature.pose.bones.get(name)
        if b is None:
            print(f"  {name}: NOT FOUND")
            continue
        parent = b.parent.name if b.parent else "<no parent>"
        print(f"  {name:25s}  parent: {parent}")

    print("\n=== Mesh modifier bindings ===")
    meshes = [o for o in bpy.data.objects if o.type == 'MESH']
    print(f"  {len(meshes)} mesh object(s)")
    for m in meshes:
        for mod in m.modifiers:
            if mod.type == 'ARMATURE':
                tgt = mod.object.name if mod.object else 'NONE'
                print(f"  {m.name}: modifier '{mod.name}' -> {tgt}")
                print(f"    use_vertex_groups = {mod.use_vertex_groups}")
                print(f"    use_bone_envelopes = {mod.use_bone_envelopes}")

    print("\n=== Direct rotation test ===")
    # Rotate bip L UpperArm 90° around Y (which in armature space should
    # swing the arm forward). If the mesh visibly responds, the deform
    # path is working and our retargeter math is the issue.
    target_bone_name = "bip L UpperArm"
    pb = armature.pose.bones.get(target_bone_name)
    if pb:
        # 90° around armature Z = rotate the arm forward/backward
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = Quaternion((0, 0, 1), math.radians(90))
        print(f"  set {target_bone_name} rotation_quaternion = 90° around Z")
        print(f"  read back: {tuple(round(x,3) for x in pb.rotation_quaternion)}")
        bpy.context.view_layer.update()
        print(f"  after update: {tuple(round(x,3) for x in pb.rotation_quaternion)}")
    else:
        print(f"  {target_bone_name} not found")

    bpy.ops.wm.save_as_mainfile(filepath=out)
    print(f"\n  saved: {out}")
    print(f"  Open {out} in Blender. The character's left upper arm should be rotated 90°.")
    print(f"  If it is — our retargeter math is the bug, rig is fine.")
    print(f"  If not — something prevents the bone from deforming the mesh.")


if __name__ == "__main__":
    main()
