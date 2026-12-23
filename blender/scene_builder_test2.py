"""
scene_builder.py
================

Build a deterministic Blender blocking scene centered around the world origin:

- table centered on (0, 0)
- two chairs on the XY floor plane (z=0)
- one primitive seated character in each chair, facing each other
- envelope, water glass, and cake resting on the tabletop
- optional use of props_library.blend via asset_loader.py
- procedural fallbacks if any library asset is missing

Run:

    blender --background --factory-startup --python blender/scene_builder.py -- \
        --json /path/to/movie_sequence.json \
        --props-library blender/props_library.blend \
        --out output/scene_preview.blend
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import bpy
from mathutils import Vector

_HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

try:
    from asset_loader import AssetLibrary  # type: ignore
except Exception:
    AssetLibrary = None  # type: ignore


Vec3 = Tuple[float, float, float]

TABLE_CENTER = Vector((0.0, 0.0, 0.0))
TABLE_SURFACE_FALLBACK_Z = 0.75

CHAIR_DISTANCE_Y = 1.05
SOUTH_SEAT = Vector((0.0, -CHAIR_DISTANCE_Y, 0.0))
NORTH_SEAT = Vector((0.0, +CHAIR_DISTANCE_Y, 0.0))
SOUTH_YAW_DEG = 0.0
NORTH_YAW_DEG = 180.0

SEATED_HIP_Z = 0.50
SEATED_EYE_Z = 1.38

ASSET_IDS = {
    "table": "dining_table",
    "chair": "dining_chair",
    "cake": "cake",
    "envelope": "letter_envelope",
    "glass": "drinking_glass",
}


@dataclass
class ShotHint:
    shot_id: str
    shot_type: str = "WS"
    anchor_id: Optional[str] = None


@dataclass
class JsonContext:
    scene_id: str = "origin_table_scene"
    character_ids: List[str] = field(default_factory=lambda: ["CHARACTER_A", "CHARACTER_B"])
    shots: List[ShotHint] = field(default_factory=list)


# -----------------------------------------------------------------------------
# CLI / JSON
# -----------------------------------------------------------------------------


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build an origin-centered two-person table scene.")
    parser.add_argument("--json", dest="json_path", default=None, help="Optional movie_sequence.json path")
    parser.add_argument("--scene-index", type=int, default=0, help="Scene index to read names/shots from")
    parser.add_argument("--props-library", default=None, help="Optional props_library.blend path")
    parser.add_argument("--out", default="output/scene_preview.blend", help="Output .blend file")
    parser.add_argument("--no-json-cameras", action="store_true", help="Only create the default preview camera")
    return parser.parse_args(argv)


def read_json_context(json_path: Optional[str], scene_index: int) -> JsonContext:
    """Use JSON for names/camera hints only. Layout remains centered around origin."""
    ctx = JsonContext()
    if not json_path or not os.path.exists(json_path):
        return ctx

    try:
        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        scenes = data.get("scenes") or []
        if not scenes:
            return ctx

        scene = scenes[min(max(scene_index, 0), len(scenes) - 1)]
        ctx.scene_id = str(scene.get("scene_id") or ctx.scene_id)

        ids: List[str] = []
        for actor in scene.get("blocking_data", {}).get("actors", []):
            actor_id = actor.get("id")
            if actor_id and actor_id not in ids:
                ids.append(str(actor_id))
        for cast_member in scene.get("scene_bible", {}).get("cast", []):
            cast_id = cast_member.get("id")
            if cast_id and cast_id not in ids:
                ids.append(str(cast_id))
        if len(ids) >= 2:
            ctx.character_ids = ids[:2]

        for sh in scene.get("shots", []):
            cam = sh.get("camera") or {}
            ctx.shots.append(ShotHint(
                shot_id=str(sh.get("shot_id") or f"SHOT_{len(ctx.shots)+1:03d}"),
                shot_type=str(cam.get("shot_type") or cam.get("size") or "MS"),
                anchor_id=sh.get("blocking_anchor") or sh.get("subject"),
            ))
    except Exception as exc:
        print(f"[warn] Could not read JSON context from {json_path}: {exc}")

    return ctx


# -----------------------------------------------------------------------------
# Scene utilities
# -----------------------------------------------------------------------------


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()

    for coll in list(bpy.data.collections):
        try:
            bpy.data.collections.remove(coll)
        except Exception:
            pass

    for datablocks in (bpy.data.meshes, bpy.data.materials, bpy.data.cameras, bpy.data.lights, bpy.data.curves):
        for datablock in list(datablocks):
            if datablock.users == 0:
                datablocks.remove(datablock)


def collection(name: str) -> bpy.types.Collection:
    coll = bpy.data.collections.get(name)
    if coll:
        return coll
    coll = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(coll)
    return coll


def move_to_collection(obj: bpy.types.Object, coll_name: str) -> None:
    coll = collection(coll_name)
    if obj.name not in coll.objects:
        coll.objects.link(obj)
    for old in list(obj.users_collection):
        if old != coll:
            old.objects.unlink(obj)


def move_hierarchy_to_collection(root: bpy.types.Object, coll_name: str) -> None:
    move_to_collection(root, coll_name)
    for child in root.children_recursive:
        move_to_collection(child, coll_name)


def mat(name: str, color: Tuple[float, float, float, float], roughness: float = 0.65) -> bpy.types.Material:
    existing = bpy.data.materials.get(name)
    if existing:
        return existing

    m = bpy.data.materials.new(name)
    m.diffuse_color = color
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = color
        bsdf.inputs["Roughness"].default_value = roughness
        if "Alpha" in bsdf.inputs:
            bsdf.inputs["Alpha"].default_value = color[3]
    if color[3] < 1.0:
        m.blend_method = "BLEND"
        m.use_screen_refraction = True
    return m


def assign_mat(obj: bpy.types.Object, material: bpy.types.Material) -> bpy.types.Object:
    if obj.data and hasattr(obj.data, "materials"):
        obj.data.materials.clear()
        obj.data.materials.append(material)
    return obj


# -----------------------------------------------------------------------------
# Bounding-box placement fix
# -----------------------------------------------------------------------------


def hierarchy_mesh_objects(root: bpy.types.Object) -> List[bpy.types.Object]:
    """Return mesh objects in a hierarchy, including root if it is itself a mesh."""
    objs = [root] + list(root.children_recursive)
    return [obj for obj in objs if obj.type == "MESH" and obj.data is not None]


def hierarchy_world_bounds(root: bpy.types.Object) -> Optional[Tuple[Vector, Vector]]:
    """Return world-space min/max corners for all mesh geometry under root."""
    bpy.context.view_layer.update()

    mins = Vector((float("inf"), float("inf"), float("inf")))
    maxs = Vector((float("-inf"), float("-inf"), float("-inf")))
    found = False

    for obj in hierarchy_mesh_objects(root):
        for corner in obj.bound_box:
            world = obj.matrix_world @ Vector(corner)
            mins.x = min(mins.x, world.x)
            mins.y = min(mins.y, world.y)
            mins.z = min(mins.z, world.z)
            maxs.x = max(maxs.x, world.x)
            maxs.y = max(maxs.y, world.y)
            maxs.z = max(maxs.z, world.z)
            found = True

    if not found:
        return None
    return mins, maxs


def place_hierarchy_bottom_at(root: bpy.types.Object, target_z: float, label: str = "asset") -> None:
    """Move the root so the lowest visible mesh point sits on target_z.

    This is the critical correction for the issue where table/chair legs appear
    below the XY floor plane. We do not trust the asset root/origin; we place by
    visible geometry contact.
    """
    bounds = hierarchy_world_bounds(root)
    if bounds is None:
        return

    mins, _ = bounds
    dz = float(target_z) - float(mins.z)
    if abs(dz) > 1e-5:
        root.location.z += dz
        bpy.context.view_layer.update()
        print(f"[align] {label}: bottom -> z={target_z:.3f} (shift {dz:+.3f})")


def hierarchy_top_z(root: bpy.types.Object, fallback: float = TABLE_SURFACE_FALLBACK_Z) -> float:
    bounds = hierarchy_world_bounds(root)
    if bounds is None:
        return fallback
    _, maxs = bounds
    return float(maxs.z)


# -----------------------------------------------------------------------------
# Primitive geometry
# -----------------------------------------------------------------------------


def empty_obj(name: str, loc: Vec3, yaw_deg: float = 0.0, coll_name: Optional[str] = None) -> bpy.types.Object:
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_type = "PLAIN_AXES"
    obj.empty_display_size = 0.15
    obj.location = loc
    obj.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
    bpy.context.scene.collection.objects.link(obj)
    if coll_name:
        move_to_collection(obj, coll_name)
    return obj


def cube_obj(
    name: str,
    size: Vec3,
    loc: Vec3,
    material: Optional[bpy.types.Material] = None,
    rot: Vec3 = (0.0, 0.0, 0.0),
    parent: Optional[bpy.types.Object] = None,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 0), rotation=(0, 0, 0))
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = size
    obj.rotation_euler = rot
    if parent:
        obj.parent = parent
    obj.location = loc
    if material:
        assign_mat(obj, material)
    return obj


def cyl_obj(
    name: str,
    radius: float,
    depth: float,
    loc: Vec3,
    material: Optional[bpy.types.Material] = None,
    rot: Vec3 = (0.0, 0.0, 0.0),
    vertices: int = 32,
    parent: Optional[bpy.types.Object] = None,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cylinder_add(vertices=vertices, radius=radius, depth=depth, location=(0, 0, 0), rotation=(0, 0, 0))
    obj = bpy.context.object
    obj.name = name
    obj.rotation_euler = rot
    if parent:
        obj.parent = parent
    obj.location = loc
    if material:
        assign_mat(obj, material)
    return obj


def sphere_obj(
    name: str,
    radius: float,
    loc: Vec3,
    material: Optional[bpy.types.Material] = None,
    parent: Optional[bpy.types.Object] = None,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=radius, location=(0, 0, 0))
    obj = bpy.context.object
    obj.name = name
    if parent:
        obj.parent = parent
    obj.location = loc
    if material:
        assign_mat(obj, material)
    return obj


def cylinder_between_local(
    name: str,
    parent: bpy.types.Object,
    p1: Vec3,
    p2: Vec3,
    radius: float,
    material: bpy.types.Material,
    vertices: int = 16,
) -> bpy.types.Object:
    v1 = Vector(p1)
    v2 = Vector(p2)
    direction = v2 - v1
    length = max(direction.length, 0.001)
    midpoint = (v1 + v2) * 0.5
    quat = direction.to_track_quat("Z", "Y")
    return cyl_obj(name, radius, length, tuple(midpoint), material=material, rot=tuple(quat.to_euler()), vertices=vertices, parent=parent)


# -----------------------------------------------------------------------------
# Asset library facade
# -----------------------------------------------------------------------------


class LibraryFacade:
    def __init__(self, blend_path: Optional[str]):
        self.library = None
        self.available = set()

        if blend_path and AssetLibrary is not None and os.path.exists(blend_path):
            try:
                self.library = AssetLibrary(blend_path)  # type: ignore[misc]
                self.available = set(getattr(self.library, "available", []))
                print(f"[ok] Loaded props library: {blend_path}")
            except Exception as exc:
                print(f"[warn] Could not load props library; using fallbacks: {exc}")
        elif blend_path:
            print(f"[warn] Props library not found or asset_loader unavailable: {blend_path}")

    def spawn(self, asset_id: str, instance_name: str, loc: Vec3, yaw_deg: float = 0.0) -> Optional[bpy.types.Object]:
        if not self.library or asset_id not in self.available:
            return None
        try:
            root = self.library.spawn(asset_id, instance_name, loc, yaw_deg)  # type: ignore[union-attr]
            bpy.context.view_layer.update()
            move_hierarchy_to_collection(root, "Props")
            return root
        except Exception as exc:
            print(f"[warn] Failed to spawn asset '{asset_id}', using fallback: {exc}")
            return None


# -----------------------------------------------------------------------------
# Scene construction
# -----------------------------------------------------------------------------


def setup_units_and_render() -> None:
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 64
    scene.view_settings.view_transform = "Filmic"
    scene.render.resolution_x = 1600
    scene.render.resolution_y = 900


def build_floor() -> bpy.types.Object:
    floor = cube_obj(
        "FLOOR_top_is_xy_plane_z0",
        (6.0, 5.0, 0.04),
        (0.0, 0.0, -0.02),
        mat("mat_floor_warm_gray", (0.42, 0.40, 0.36, 1.0)),
    )
    move_to_collection(floor, "Room")
    return floor


def build_table(lib: LibraryFacade) -> Tuple[bpy.types.Object, float]:
    root = lib.spawn(ASSET_IDS["table"], "TABLE_origin_centered", tuple(TABLE_CENTER), 0.0)
    if root:
        place_hierarchy_bottom_at(root, 0.0, "TABLE_origin_centered")
        return root, hierarchy_top_z(root, TABLE_SURFACE_FALLBACK_Z)

    wood = mat("mat_table_dark_wood", (0.28, 0.14, 0.06, 1.0))
    table_root = empty_obj("TABLE_origin_centered", (0, 0, 0), coll_name="Props")
    top = cube_obj("TABLE_top", (1.60, 0.90, 0.08), (0.0, 0.0, 0.71), wood, parent=table_root)
    move_to_collection(top, "Props")
    for sx in (-0.65, 0.65):
        for sy in (-0.32, 0.32):
            leg = cube_obj(f"TABLE_leg_{sx:+.1f}_{sy:+.1f}", (0.08, 0.08, 0.71), (sx, sy, 0.355), wood, parent=table_root)
            move_to_collection(leg, "Props")
    return table_root, TABLE_SURFACE_FALLBACK_Z


def build_chair_fallback(name: str, loc: Vec3, yaw_deg: float) -> bpy.types.Object:
    wood = mat("mat_chair_walnut", (0.22, 0.11, 0.05, 1.0))
    cushion = mat("mat_chair_cushion", (0.12, 0.12, 0.14, 1.0))
    root = empty_obj(name, loc, yaw_deg, coll_name="Props")

    parts = [
        cube_obj(f"{name}_seat", (0.52, 0.48, 0.08), (0.0, 0.03, 0.45), cushion, parent=root),
        cube_obj(f"{name}_backrest", (0.56, 0.08, 0.70), (0.0, -0.24, 0.82), wood, rot=(math.radians(8), 0, 0), parent=root),
    ]

    for sx in (-0.20, 0.20):
        for sy in (-0.15, 0.22):
            parts.append(cube_obj(f"{name}_leg_{sx:+.1f}_{sy:+.1f}", (0.055, 0.055, 0.45), (sx, sy, 0.225), wood, parent=root))

    for part in parts:
        move_to_collection(part, "Props")
    return root


def build_chairs(lib: LibraryFacade) -> Dict[str, bpy.types.Object]:
    chairs: Dict[str, bpy.types.Object] = {}
    for key, loc, yaw in (
        ("south", SOUTH_SEAT, SOUTH_YAW_DEG),
        ("north", NORTH_SEAT, NORTH_YAW_DEG),
    ):
        name = f"CHAIR_{key}_facing_table"
        root = lib.spawn(ASSET_IDS["chair"], name, tuple(loc), yaw)
        if root:
            place_hierarchy_bottom_at(root, 0.0, name)
        else:
            root = build_chair_fallback(name, tuple(loc), yaw)
        chairs[key] = root
    return chairs


def build_table_prop_fallback(kind: str, name: str, loc: Vec3, yaw_deg: float = 0.0) -> bpy.types.Object:
    root = empty_obj(name, loc, yaw_deg, coll_name="Props")

    if kind == "envelope":
        paper = mat("mat_envelope_offwhite", (0.92, 0.88, 0.76, 1.0))
        flap = mat("mat_envelope_flap", (0.82, 0.78, 0.68, 1.0))
        body = cube_obj(f"{name}_body", (0.32, 0.20, 0.008), (0, 0, 0.004), paper, parent=root)
        seam = cube_obj(f"{name}_flap_hint", (0.26, 0.012, 0.003), (0, -0.035, 0.010), flap, rot=(0, 0, math.radians(18)), parent=root)
        move_to_collection(body, "Props")
        move_to_collection(seam, "Props")

    elif kind == "glass":
        glass_mat = mat("mat_water_glass_transparent", (0.82, 0.95, 1.0, 0.35), roughness=0.05)
        water_mat = mat("mat_water", (0.45, 0.70, 1.0, 0.45), roughness=0.02)
        outer = cyl_obj(f"{name}_glass", 0.045, 0.12, (0, 0, 0.06), glass_mat, vertices=48, parent=root)
        water = cyl_obj(f"{name}_water", 0.040, 0.065, (0, 0, 0.045), water_mat, vertices=48, parent=root)
        move_to_collection(outer, "Props")
        move_to_collection(water, "Props")

    elif kind == "cake":
        cake_mat = mat("mat_cake_red_velvet", (0.45, 0.04, 0.035, 1.0))
        frosting = mat("mat_cake_frosting", (0.95, 0.90, 0.84, 1.0))
        plate_mat = mat("mat_plate_white", (0.95, 0.94, 0.90, 1.0))
        plate = cyl_obj(f"{name}_plate", 0.18, 0.018, (0, 0, 0.009), plate_mat, vertices=64, parent=root)
        cake = cyl_obj(f"{name}_cake_body", 0.13, 0.09, (0, 0, 0.065), cake_mat, vertices=64, parent=root)
        icing = cyl_obj(f"{name}_icing", 0.132, 0.012, (0, 0, 0.116), frosting, vertices=64, parent=root)
        move_to_collection(plate, "Props")
        move_to_collection(cake, "Props")
        move_to_collection(icing, "Props")

    return root


def place_table_props(lib: LibraryFacade, surface_z: float) -> Dict[str, bpy.types.Object]:
    placements = {
        "envelope": ("ENVELOPE_on_table", (-0.34, -0.10, surface_z), -12.0),
        "glass": ("WATER_GLASS_on_table", (0.34, -0.12, surface_z), 0.0),
        "cake": ("CAKE_on_table", (0.03, 0.20, surface_z), 0.0),
    }

    out: Dict[str, bpy.types.Object] = {}
    for kind, (name, loc, yaw) in placements.items():
        root = lib.spawn(ASSET_IDS[kind], name, loc, yaw)
        if root:
            place_hierarchy_bottom_at(root, surface_z, name)
        else:
            root = build_table_prop_fallback(kind, name, loc, yaw)
        out[kind] = root
    return out


def build_character(character_id: str, loc: Vec3, yaw_deg: float, variant: int) -> bpy.types.Object:
    """Build a low-poly seated humanoid. Local +Y is the facing direction."""
    coll_name = f"Character_{character_id}"
    root = empty_obj(f"{character_id}_root", loc, yaw_deg, coll_name=coll_name)

    skin = mat(f"mat_{character_id}_skin", (0.66, 0.48, 0.35, 1.0) if variant == 0 else (0.50, 0.36, 0.28, 1.0))
    shirt = mat(f"mat_{character_id}_shirt", (0.10, 0.14, 0.24, 1.0) if variant == 0 else (0.30, 0.10, 0.12, 1.0))
    pants = mat(f"mat_{character_id}_pants", (0.06, 0.07, 0.08, 1.0))
    shoes = mat(f"mat_{character_id}_shoes", (0.02, 0.02, 0.018, 1.0))
    hair = mat(f"mat_{character_id}_hair", (0.05, 0.035, 0.025, 1.0))

    parts: List[bpy.types.Object] = []
    parts.append(cube_obj(f"{character_id}_pelvis", (0.32, 0.22, 0.14), (0.0, 0.00, SEATED_HIP_Z + 0.02), pants, parent=root))
    parts.append(cube_obj(f"{character_id}_torso", (0.38, 0.22, 0.58), (0.0, 0.06, 0.88), shirt, rot=(math.radians(-5), 0, 0), parent=root))
    parts.append(cyl_obj(f"{character_id}_neck", 0.045, 0.12, (0.0, 0.06, 1.20), skin, parent=root))
    parts.append(sphere_obj(f"{character_id}_head", 0.14, (0.0, 0.07, 1.36), skin, parent=root))
    parts.append(cube_obj(f"{character_id}_hair_cap", (0.24, 0.18, 0.07), (0.0, 0.04, 1.47), hair, parent=root))

    arm_specs = [
        ((-0.20, 0.06, 1.08), (-0.25, 0.32, 0.90), (-0.18, 0.58, TABLE_SURFACE_FALLBACK_Z + 0.03)),
        ((+0.20, 0.06, 1.08), (+0.25, 0.32, 0.90), (+0.18, 0.58, TABLE_SURFACE_FALLBACK_Z + 0.03)),
    ]
    for idx, (shoulder, elbow, hand) in enumerate(arm_specs):
        side = "L" if idx == 0 else "R"
        parts.append(cylinder_between_local(f"{character_id}_upper_arm_{side}", root, shoulder, elbow, 0.045, shirt))
        parts.append(cylinder_between_local(f"{character_id}_forearm_{side}", root, elbow, hand, 0.038, skin))
        parts.append(sphere_obj(f"{character_id}_hand_{side}", 0.050, hand, skin, parent=root))

    leg_specs = [
        ((-0.11, 0.04, 0.48), (-0.13, 0.48, 0.48), (-0.13, 0.62, 0.08)),
        ((+0.11, 0.04, 0.48), (+0.13, 0.48, 0.48), (+0.13, 0.62, 0.08)),
    ]
    for idx, (hip, knee, ankle) in enumerate(leg_specs):
        side = "L" if idx == 0 else "R"
        parts.append(cylinder_between_local(f"{character_id}_thigh_{side}", root, hip, knee, 0.060, pants))
        parts.append(cylinder_between_local(f"{character_id}_shin_{side}", root, knee, ankle, 0.050, pants))
        parts.append(cube_obj(f"{character_id}_shoe_{side}", (0.10, 0.22, 0.06), (ankle[0], ankle[1] + 0.05, 0.035), shoes, parent=root))

    for obj in parts:
        move_to_collection(obj, coll_name)

    return root


def build_characters(character_ids: Sequence[str]) -> Dict[str, bpy.types.Object]:
    char_a = character_ids[0] if len(character_ids) > 0 else "CHARACTER_A"
    char_b = character_ids[1] if len(character_ids) > 1 else "CHARACTER_B"
    return {
        char_a: build_character(char_a, tuple(SOUTH_SEAT), SOUTH_YAW_DEG, 0),
        char_b: build_character(char_b, tuple(NORTH_SEAT), NORTH_YAW_DEG, 1),
    }


# -----------------------------------------------------------------------------
# Cameras / lighting
# -----------------------------------------------------------------------------


def look_at(obj: bpy.types.Object, target: Vec3) -> None:
    direction = Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def add_camera(name: str, loc: Vec3, target: Vec3, lens_mm: float = 35.0, fstop: float = 5.6) -> bpy.types.Object:
    cam_data = bpy.data.cameras.new(name)
    cam_data.lens = lens_mm
    cam_data.dof.use_dof = True
    cam_data.dof.aperture_fstop = fstop
    cam_data.dof.focus_distance = (Vector(target) - Vector(loc)).length

    cam = bpy.data.objects.new(name, cam_data)
    cam.location = loc
    bpy.context.scene.collection.objects.link(cam)
    look_at(cam, target)
    move_to_collection(cam, "Cameras")
    return cam


def character_world_info(root: bpy.types.Object) -> Tuple[Vector, Vector, Vector]:
    forward = (root.rotation_euler.to_matrix() @ Vector((0, 1, 0))).normalized()
    right = (root.rotation_euler.to_matrix() @ Vector((1, 0, 0))).normalized()
    eye = root.location + Vector((0, 0, SEATED_EYE_Z))
    return eye, forward, right


def shot_camera_pose(shot: ShotHint, character_roots: Dict[str, bpy.types.Object]) -> Tuple[Vec3, Vec3, float]:
    roots = list(character_roots.items())
    if len(roots) < 2:
        return (3.2, -4.0, 2.2), (0.0, 0.0, 0.85), 28.0

    a_id, a_root = roots[0]
    b_id, b_root = roots[1]
    target_root = a_root
    other_root = b_root

    anchor_id = (shot.anchor_id or "").upper()
    for cid, root in roots:
        if cid.upper() == anchor_id:
            target_root = root
            other_root = b_root if cid == a_id else a_root
            break

    target_eye, target_forward, target_right = character_world_info(target_root)
    shot_type = (shot.shot_type or "MS").upper()

    if "OTS" in shot_type or "OVER" in shot_type:
        _, other_fwd, other_right = character_world_info(other_root)
        cam_pos = other_root.location + other_fwd * 0.30 + other_right * 0.25 + Vector((0, 0, 1.25))
        return tuple(cam_pos), tuple(target_eye + Vector((0, 0, -0.08))), 50.0

    if "CU" in shot_type or "CLOSE" in shot_type:
        cam_pos = target_root.location + target_forward * 0.95 + target_right * 0.18 + Vector((0, 0, 1.25))
        return tuple(cam_pos), tuple(target_eye + Vector((0, 0, -0.04))), 70.0

    if "MS" in shot_type or "MED" in shot_type:
        cam_pos = target_root.location + target_forward * 1.30 + target_right * 0.35 + Vector((0, 0, 1.15))
        return tuple(cam_pos), tuple(target_eye + Vector((0, 0, -0.15))), 45.0

    return (3.2, -4.0, 2.2), (0.0, 0.0, 0.85), 28.0


def add_cameras(ctx: JsonContext, character_roots: Dict[str, bpy.types.Object], no_json_cameras: bool) -> None:
    default_cam = add_camera("CAM_PREVIEW_wide_origin_table", (3.2, -4.0, 2.2), (0.0, 0.0, 0.85), 28.0, 6.3)
    bpy.context.scene.camera = default_cam

    if no_json_cameras or not ctx.shots:
        return

    first_json_cam: Optional[bpy.types.Object] = None
    for shot in ctx.shots:
        try:
            loc, target, lens = shot_camera_pose(shot, character_roots)
            cam = add_camera(f"CAM_{shot.shot_id}", loc, target, lens, 4.0)
            first_json_cam = first_json_cam or cam
        except Exception as exc:
            print(f"[warn] Could not create camera for {shot.shot_id}: {exc}")

    if first_json_cam:
        bpy.context.scene.camera = first_json_cam


def add_lighting() -> None:
    bpy.ops.object.light_add(type="AREA", location=(0.0, -0.2, 3.0))
    key = bpy.context.object
    key.name = "LIGHT_large_softbox_over_table"
    key.data.energy = 520
    key.data.size = 4.0
    move_to_collection(key, "Lighting")

    bpy.ops.object.light_add(type="POINT", location=(2.8, -3.0, 1.6))
    fill = bpy.context.object
    fill.name = "LIGHT_soft_camera_fill"
    fill.data.energy = 75
    fill.data.shadow_soft_size = 4.0
    move_to_collection(fill, "Lighting")


# -----------------------------------------------------------------------------
# Build / save
# -----------------------------------------------------------------------------


def build_scene(ctx: JsonContext, props_library_path: Optional[str], no_json_cameras: bool = False) -> None:
    clear_scene()
    setup_units_and_render()

    lib = LibraryFacade(props_library_path)

    build_floor()
    _, surface_z = build_table(lib)
    build_chairs(lib)
    place_table_props(lib, surface_z)
    chars = build_characters(ctx.character_ids)
    add_lighting()
    add_cameras(ctx, chars, no_json_cameras)

    center = empty_obj("ACTION_CENTER_origin", (0.0, 0.0, surface_z), 0.0, coll_name="SceneHelpers")
    center.empty_display_size = 0.25

    bpy.context.view_layer.update()
    print("[ok] Built centered table scene")
    print("     floor plane: z=0, XY plane")
    print(f"     table surface z: {surface_z:.3f}")


def save_blend(out_path: str) -> None:
    out_path = os.path.abspath(out_path)
    out_dir = os.path.dirname(out_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=out_path)
    print(f"[ok] Saved {out_path}")


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    args = parse_args(argv)
    ctx = read_json_context(args.json_path, args.scene_index)
    build_scene(ctx, args.props_library, args.no_json_cameras)
    save_blend(args.out)


if __name__ == "__main__":
    main()

