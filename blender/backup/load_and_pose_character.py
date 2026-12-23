"""
load_and_pose_character.py
==========================

Sample script: load a rigged character from a .blend file, place it in
the scene, apply an OpenPose pose, and save the result.

Three examples, in order of increasing completeness:

  Example 1 — Just load and place (no pose). The character lands in
              its rest pose. Useful for verifying the rig appends
              correctly.

  Example 2 — Load, place, and pose from an OpenPose JSON. The pose
              is solved frontally (in the image plane).

  Example 3 — Two characters, posed differently, with a camera and
              light. A complete miniature scene you can render.

Run any one of them headlessly:
    blender --background --factory-startup --python load_and_pose_character.py -- \\
        --example 2 \\
        --rig /path/to/female_v1.blend \\
        --pose /path/to/dance_01.json \\
        --out posed_character.blend

If you don't have a rigged .blend yet, you can grab a free one from
mixamo.com: pick any character, "T-pose" download, FBX format, then
import into a fresh Blender file and save as .blend.

Required files relative to this script:
    pose_retarget.py    — the retargeter module from this project
"""

import bpy
import os
import sys
from math import radians

# Make pose_retarget importable when running from the script's directory.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pose_retarget as pr


# ---------------------------------------------------------------------------
# Example 1: minimal load-and-place
# ---------------------------------------------------------------------------

def example_1_load_only(rig_path: str, out_path: str):
    """Load a rigged character into an empty scene at origin, in rest pose."""
    print(f"\n[example 1] load only")
    _reset_scene()

    asset = pr.CharacterAsset(
        id="HERO",
        blend_path=rig_path,
        armature_name="Armature",   # adjust if your rig uses a different name
        bone_map="mixamo",          # 'mixamo' or 'rigify'
        facing_offset_deg=0.0,      # tweak if the rig is authored facing -Y
    )

    armature = pr.append_character(asset, instance_name="HERO_armature")
    armature.location = (0, 0, 0)
    armature.rotation_euler = (0, 0, radians(0))   # facing +Y (north)

    print(f"  appended: {armature.name} ({armature.type})")
    print(f"  bones: {len(armature.pose.bones)}")
    _save(out_path)


# ---------------------------------------------------------------------------
# Example 2: load, place, and pose
# ---------------------------------------------------------------------------

def example_2_load_and_pose(rig_path: str, pose_path: str, out_path: str):
    """Load a rig, place it, and apply an OpenPose BODY_18 pose."""
    print(f"\n[example 2] load + pose")
    _reset_scene()

    # The high-level helper does everything in one call: append, place,
    # parse the OpenPose JSON, retarget bone rotations.
    asset = pr.CharacterAsset(
        id="HERO",
        blend_path=rig_path,
        armature_name="Armature",
        bone_map="mixamo",
    )

    armature = pr.spawn_rigged_character(
        asset=asset,
        instance_name="HERO_armature",
        position=(0, 0, 0),
        facing_deg=0.0,                  # facing +Y
        pose_json_path=pose_path,
    )

    # Inspect what was applied — the helper prints any missed bones,
    # but we can also enumerate the result here.
    posed_bones = [b for b in armature.pose.bones
                   if b.rotation_quaternion != (1.0, 0.0, 0.0, 0.0)]
    print(f"  posed bones: {len(posed_bones)} / {len(armature.pose.bones)}")
    for b in posed_bones[:6]:
        print(f"    {b.name}: {tuple(round(x, 3) for x in b.rotation_quaternion)}")

    _save(out_path)


# ---------------------------------------------------------------------------
# Example 3: a small posed scene with two characters, camera, and light
# ---------------------------------------------------------------------------

def example_3_posed_scene(rig_path: str, pose_path: str, out_path: str):
    """Two characters in different positions and poses, lit and framed
    so the resulting .blend can be rendered directly."""
    print(f"\n[example 3] posed scene")
    _reset_scene()

    asset = pr.CharacterAsset(
        id="HERO",
        blend_path=rig_path,
        armature_name="Armature",
        bone_map="mixamo",
    )

    # First character — posed.
    arm_a = pr.spawn_rigged_character(
        asset=asset,
        instance_name="A_armature",
        position=(-0.6, 0, 0),
        facing_deg=20.0,                 # turned slightly toward partner
        pose_json_path=pose_path,
    )

    # Second character — same rig, no pose (rest), facing the first.
    arm_b = pr.spawn_rigged_character(
        asset=asset,
        instance_name="B_armature",
        position=(+0.6, 0, 0),
        facing_deg=180.0 - 20.0,         # turned slightly toward partner
        pose_json_path=None,
    )

    # Floor plane so the characters don't float in the void.
    _make_floor(size=4.0)

    # Camera — eye-level WS of both characters from the south side.
    cam = _make_camera(name="WS",
                       location=(0, -3.5, 1.55),
                       look_at=(0, 0, 1.30),
                       focal_mm=35,
                       fstop=2.8)
    bpy.context.scene.camera = cam

    # Three-point lighting: warm key, cool fill, rim.
    _make_light("key",  type="AREA",  location=(-1.5, -1.5, 2.5),
                energy=120, color=(1.0, 0.85, 0.6), size=0.6)
    _make_light("fill", type="AREA",  location=( 1.5, -1.5, 2.5),
                energy=40,  color=(0.6, 0.75, 1.0), size=0.8)
    _make_light("rim",  type="SPOT",  location=(0, 1.5, 2.5),
                energy=200, color=(1.0, 1.0, 1.0), size=1.0)

    # Cycles + GPU + OptiX, low samples — this is for blocking review,
    # not final renders.
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "OPTIX"
        prefs.get_devices()
        for d in prefs.devices:
            d.use = True
        scene.cycles.device = "GPU"
    except Exception as e:
        print(f"  [render] GPU/OptiX setup skipped: {e}")
    scene.cycles.samples = 32
    scene.render.resolution_x, scene.render.resolution_y = 1280, 720

    print(f"  characters: {arm_a.name}, {arm_b.name}")
    print(f"  camera: {cam.name}")
    print(f"  ready for: blender -b {os.path.basename(out_path)} -a")

    _save(out_path)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _reset_scene():
    """Wipe the current scene to a known-empty state."""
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


def _make_floor(size: float):
    import bmesh
    mesh = bpy.data.meshes.new("floor_mesh")
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=size)
    bm.to_mesh(mesh); bm.free()
    obj = bpy.data.objects.new("floor", mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _make_camera(name, location, look_at, focal_mm=35, fstop=2.8):
    cam_data = bpy.data.cameras.new(name)
    cam_data.lens = focal_mm
    cam_data.dof.use_dof = True
    cam_data.dof.aperture_fstop = fstop
    cam_obj = bpy.data.objects.new(name, cam_data)
    cam_obj.location = location
    bpy.context.scene.collection.objects.link(cam_obj)

    # Aim the camera using a track-to constraint and a target empty.
    target = bpy.data.objects.new(f"{name}_target", None)
    target.empty_display_type = "PLAIN_AXES"
    target.location = look_at
    bpy.context.scene.collection.objects.link(target)
    cam_data.dof.focus_object = target

    track = cam_obj.constraints.new("TRACK_TO")
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"
    return cam_obj


def _make_light(name, type, location, energy, color, size):
    light_data = bpy.data.lights.new(name, type=type)
    light_data.energy = energy
    light_data.color = color
    if hasattr(light_data, "size"):
        light_data.size = size
    obj = bpy.data.objects.new(name, light_data)
    obj.location = location
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _save(path: str):
    abs_path = os.path.abspath(path)
    bpy.ops.wm.save_as_mainfile(filepath=abs_path)
    print(f"  saved: {abs_path}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _parse_argv():
    argv = sys.argv
    args = argv[argv.index("--") + 1:] if "--" in argv else []
    example = 2
    rig_path = None
    pose_path = None
    out_path = None
    i = 0
    while i < len(args):
        a = args[i]
        if   a == "--example":  example = int(args[i+1]); i += 2
        elif a == "--rig":      rig_path = args[i+1]; i += 2
        elif a == "--pose":     pose_path = args[i+1]; i += 2
        elif a == "--out":      out_path = args[i+1]; i += 2
        else: i += 1
    return example, rig_path, pose_path, out_path


def main():
    example, rig_path, pose_path, out_path = _parse_argv()

    if rig_path is None:
        print("[error] --rig <path/to/character.blend> is required.")
        print("        The .blend should contain an Armature object (Mixamo-named bones by default).")
        sys.exit(1)

    rig_path = os.path.abspath(rig_path)
    if not os.path.exists(rig_path):
        print(f"[error] rig not found: {rig_path}")
        sys.exit(1)

    if example >= 2:
        if pose_path is None:
            print("[error] --pose <path/to/openpose.json> is required for examples 2 and 3.")
            sys.exit(1)
        pose_path = os.path.abspath(pose_path)
        if not os.path.exists(pose_path):
            print(f"[error] pose JSON not found: {pose_path}")
            sys.exit(1)

    if out_path is None:
        out_path = f"example_{example}_output.blend"

    if example == 1:
        example_1_load_only(rig_path, out_path)
    elif example == 2:
        example_2_load_and_pose(rig_path, pose_path, out_path)
    elif example == 3:
        example_3_posed_scene(rig_path, pose_path, out_path)
    else:
        print(f"[error] unknown example: {example} (choose 1, 2, or 3)")
        sys.exit(1)


if __name__ == "__main__":
    main()
