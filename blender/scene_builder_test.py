"""
scene_builder.py
================

Build a minimal Blender preview scene centered on the world origin:
    - dining_table at (0, 0, 0)
    - two dining_chairs facing each other across the table
    - a primitive humanoid character seated in each chair
    - cake, water glass, and letter envelope on the tabletop
    - a key light and a framing camera so the .blend opens looking at
      the action

All furniture sits flat on the X/Y plane (the floor). Chair-to-table
geometry is resolved through the table's `seat_E`/`seat_W` snap points
and the chair's `seat` snap point, so the layout stays correct if the
underlying asset dimensions ever change.

Invocation (matches the production scene_builder for parity):
    blender --background --factory-startup --python scene_builder.py -- \\
        --json   /path/to/movie_sequence.json \\
        --props-library blender/props_library.blend \\
        --out    output/scene_preview.blend

The --json argument is accepted but ignored — this script always emits
the same hardcoded composition for sanity-checking the props library
and the seated-character placement math.
"""

import bpy
import bmesh
import os
import sys
from math import radians
from mathutils import Vector
from typing import Tuple

# AssetLibrary lives next to this file in the production layout.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from asset_loader import AssetLibrary  # noqa: E402

Vec3 = Tuple[float, float, float]

# Keep this in lockstep with the production scene_builder so the seated
# pose and the chair geometry agree.
SEATED_HIP_Z = 0.45


# ---------------------------------------------------------------------------
# Tiny primitive helpers (self-contained — this script is the scene builder)
# ---------------------------------------------------------------------------

def _link(obj):
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _make_box(name, size, location):
    mesh = bpy.data.meshes.new(name + "_mesh")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    bm.to_mesh(mesh); bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = Vector(location)
    return _link(obj)


def _make_cylinder(name, radius, height, location):
    mesh = bpy.data.meshes.new(name + "_mesh")
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, segments=20, radius1=radius, radius2=radius, depth=height)
    bm.to_mesh(mesh); bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = Vector(location)
    return _link(obj)


def _make_sphere(name, radius, location):
    mesh = bpy.data.meshes.new(name + "_mesh")
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=18, v_segments=10, radius=radius)
    bm.to_mesh(mesh); bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = Vector(location)
    return _link(obj)


def _make_empty(name, location):
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_type = "PLAIN_AXES"
    obj.empty_display_size = 0.1
    obj.location = Vector(location)
    return _link(obj)


# ---------------------------------------------------------------------------
# Seated primitive humanoid
# ---------------------------------------------------------------------------

def build_seated_character(name: str, position: Vec3, facing_deg: float) -> bpy.types.Object:
    """Low-poly humanoid in a sitting pose. `position` is (x, y, hip_z) of
    the pelvis; `facing_deg` rotates around +Z (0 = facing +Y).

    Sitting is achieved by pitching each hip 90° forward (thighs out front)
    and pitching each knee -90° (shins drop straight down again)."""
    root = _make_empty(f"{name}_root", (position[0], position[1], 0))
    root.rotation_euler = (0, 0, radians(facing_deg))

    # Pelvis at hip height
    pelvis_h = 0.15
    pelvis = _make_box(f"{name}_pelvis", (0.30, 0.20, pelvis_h),
                       (0, 0, position[2]))
    pelvis.parent = root

    # Torso rises from the top of the pelvis
    torso_pivot = _make_empty(f"{name}_torso_pivot", (0, 0, pelvis_h / 2))
    torso_pivot.parent = pelvis
    torso_h = 0.55
    torso = _make_box(f"{name}_torso", (0.36, 0.22, torso_h),
                      (0, 0, torso_h / 2))
    torso.parent = torso_pivot

    # Neck + head
    neck_pivot = _make_empty(f"{name}_neck_pivot", (0, 0, torso_h))
    neck_pivot.parent = torso_pivot
    neck_len = 0.10
    neck = _make_cylinder(f"{name}_neck", 0.05, neck_len, (0, 0, neck_len / 2))
    neck.parent = neck_pivot
    head = _make_sphere(f"{name}_head", 0.13, (0, 0, neck_len + 0.13))
    head.parent = neck_pivot

    # Arms — shoulders pitched 30° forward so the hands settle near the lap
    for side, sx in (("L", +1), ("R", -1)):
        shoulder = _make_empty(f"{name}_shoulder_{side}",
                               (sx * 0.20, 0, torso_h - 0.05))
        shoulder.parent = torso_pivot
        shoulder.rotation_euler = (radians(30), radians(sx * -10), 0)
        upper_len = 0.27
        upper = _make_cylinder(f"{name}_upper_arm_{side}",
                               0.04, upper_len, (0, 0, -upper_len / 2))
        upper.parent = shoulder
        elbow = _make_empty(f"{name}_elbow_{side}", (0, 0, -upper_len))
        elbow.parent = shoulder
        elbow.rotation_euler = (radians(45), 0, 0)
        fore_len = 0.25
        fore = _make_cylinder(f"{name}_forearm_{side}",
                              0.035, fore_len, (0, 0, -fore_len / 2))
        fore.parent = elbow

    # Legs — sitting pose: hip 90° forward, knee -90° back to vertical
    for side, sx in (("L", +1), ("R", -1)):
        hip = _make_empty(f"{name}_hip_{side}", (sx * 0.10, 0, -pelvis_h / 2))
        hip.parent = pelvis
        hip.rotation_euler = (radians(90), 0, 0)
        thigh_len = 0.45
        thigh = _make_cylinder(f"{name}_thigh_{side}",
                               0.06, thigh_len, (0, 0, -thigh_len / 2))
        thigh.parent = hip
        knee = _make_empty(f"{name}_knee_{side}", (0, 0, -thigh_len))
        knee.parent = hip
        knee.rotation_euler = (radians(-90), 0, 0)
        shin_len = 0.42
        shin = _make_cylinder(f"{name}_shin_{side}",
                              0.05, shin_len, (0, 0, -shin_len / 2))
        shin.parent = knee

    return root


# ---------------------------------------------------------------------------
# Scene assembly
# ---------------------------------------------------------------------------

def clear_scene():
    """Wipe everything inherited from --factory-startup (default cube etc.)."""
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    for c in list(bpy.data.collections):
        bpy.data.collections.remove(c)
    for m in list(bpy.data.meshes):
        bpy.data.meshes.remove(m)
    for cam in list(bpy.data.cameras):
        bpy.data.cameras.remove(cam)
    for lt in list(bpy.data.lights):
        bpy.data.lights.remove(lt)


def add_floor_pad():
    """Modest floor pad so the table+chairs aren't floating in a void."""
    return _make_box("floor", (6, 6, 0.02), (0, 0, -0.01))


def add_key_light():
    light_data = bpy.data.lights.new("key_light", type="AREA")
    light_data.energy = 800
    light_data.size = 1.5
    light = bpy.data.objects.new("key_light", light_data)
    light.location = (1.5, 1.5, 3.0)
    light.rotation_euler = (radians(35), radians(15), radians(45))
    bpy.context.scene.collection.objects.link(light)
    return light


def add_preview_camera():
    cam_data = bpy.data.cameras.new("preview_camera")
    cam_data.lens = 35
    cam = bpy.data.objects.new("preview_camera", cam_data)
    cam.location = (3.5, -3.5, 2.2)
    bpy.context.scene.collection.objects.link(cam)

    target = _make_empty("preview_camera_target", (0, 0, 0.9))
    track = cam.constraints.new("TRACK_TO")
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"

    bpy.context.scene.camera = cam
    return cam


def build_preview_scene(library: AssetLibrary):
    clear_scene()
    add_floor_pad()

    # ---- Table at the world origin ---------------------------------------
    table = library.spawn("dining_table",
                          instance_name="DINING_TABLE",
                          location=(0, 0, 0),
                          yaw_deg=0)

    # Resolve world positions of the table's snap points. matrix_world is
    # computed lazily, so flush the depsgraph before reading any snaps.
    bpy.context.view_layer.update()
    seat_e_floor = library.snap_world(table, "seat_E")     # (+0.85, 0, 0)
    seat_w_floor = library.snap_world(table, "seat_W")     # (-0.85, 0, 0)
    surface      = library.snap_world(table, "surface")    # ( 0,    0, 0.75)

    # ---- Two chairs facing each other ------------------------------------
    # A dining_chair's front (where the legs go) is +Y by convention. To
    # make the east-side chair face the table, rotate it 90° (turning +Y
    # into world -X). The west-side chair gets 270° (turning +Y into +X).
    chair_e = library.spawn("dining_chair",
                            instance_name="CHAIR_EAST",
                            location=tuple(seat_e_floor),
                            yaw_deg=90)
    chair_w = library.spawn("dining_chair",
                            instance_name="CHAIR_WEST",
                            location=tuple(seat_w_floor),
                            yaw_deg=270)

    bpy.context.view_layer.update()
    seat_e_world = library.snap_world(chair_e, "seat") or Vector(seat_e_floor)
    seat_w_world = library.snap_world(chair_w, "seat") or Vector(seat_w_floor)

    # ---- Two seated characters facing each other -------------------------
    # Pelvis is centered over the chair's seat snap, at the standard hip Z.
    build_seated_character(
        "CHAR_EAST",
        position=(seat_e_world.x, seat_e_world.y, SEATED_HIP_Z),
        facing_deg=90,    # faces -X (toward table center)
    )
    build_seated_character(
        "CHAR_WEST",
        position=(seat_w_world.x, seat_w_world.y, SEATED_HIP_Z),
        facing_deg=270,   # faces +X (toward table center)
    )

    # ---- Tabletop props ---------------------------------------------------
    # cake, letter_envelope, and drinking_glass all have bottom-rooted
    # origins, so plant them on `surface.z` (= 0.75 for a dining table).
    z_top = surface.z
    library.spawn("cake",
                  instance_name="CAKE",
                  location=(0.00, 0.00, z_top),
                  yaw_deg=0)
    library.spawn("letter_envelope",
                  instance_name="ENVELOPE",
                  location=(-0.25, 0.20, z_top),
                  yaw_deg=15)
    library.spawn("drinking_glass",
                  instance_name="WATER_GLASS",
                  location=(0.30, 0.20, z_top),
                  yaw_deg=0)

    add_key_light()
    add_preview_camera()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _parse_argv():
    argv = sys.argv
    args = argv[argv.index("--") + 1:] if "--" in argv else []
    json_path = None
    props_lib = None
    out_path = "scene_preview.blend"
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--json":
            json_path = args[i + 1]; i += 2
        elif a == "--props-library":
            props_lib = args[i + 1]; i += 2
        elif a == "--out":
            out_path = args[i + 1]; i += 2
        else:
            i += 1
    return json_path, props_lib, out_path


def main():
    json_path, props_lib, out_path = _parse_argv()
    if not props_lib:
        raise SystemExit("--props-library is required")

    if json_path:
        # Accepted for parity with the production scene_builder; this
        # preview ignores the JSON contents and always builds the same
        # composition.
        print(f"(json supplied: {json_path} — ignored by preview)")

    print(f"Loading props library: {props_lib}")
    library = AssetLibrary(props_lib)

    print("Building preview scene…")
    build_preview_scene(library)

    save_path = os.path.abspath(out_path)
    out_dir = os.path.dirname(save_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=save_path)
    print(f"Saved {save_path}")


if __name__ == "__main__":
    main()
