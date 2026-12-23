"""
scene_builder.py
================

Build a Blender scene from a CineNode `movie_sequence.json`, using the
shared `props_library.blend` asset library for every prop and the table.

Compared to the previous version, this file no longer contains any
geometry construction for props — it just maps JSON ids to library
asset ids, spawns instances, and uses snap points to place dependent
items (cake on table surface, etc.). The asset library is the single
source of truth for prop dimensions and anchors.

Two character paths are supported:

  1. Rigged-mesh characters via `pose_retarget.spawn_rigged_character`
     when an entry exists for the character id in the asset registry.
  2. Primitive-humanoid fallback otherwise — same hierarchical-primitive
     rig as before, used when no rigged asset is registered.

Run headlessly:
    blender --background --factory-startup --python scene_builder.py -- \
        --json /path/to/movie_sequence.json \
        --props-library /path/to/props_library.blend \
        --pose-library /path/to/poses_dir \
        --asset-registry /path/to/asset_registry.json \
        --out scene.blend

Conventions (unchanged):
    +X = east, +Y = north, +Z = up
    Character `orientation` (deg, around z): 0° = facing +Y (north).
"""

import bpy
import bmesh
import json
import math
import os
import sys
from math import radians, sin, cos
from mathutils import Vector
from dataclasses import dataclass, field
from typing import List, Tuple, Optional, Dict, Any

# Local modules
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# pose_retarget is only needed for rigged-character spawning. If it's missing
# (or pulls in a dependency we don't have), we fall back to primitive
# humanoids and continue — that path never touches `pr`.
try:
    import pose_retarget as pr  # type: ignore
    _POSE_RETARGET_OK = True
except Exception as _e:
    print(f"[scene_builder] pose_retarget unavailable ({_e}); rigged characters disabled.")
    pr = None  # type: ignore
    _POSE_RETARGET_OK = False

from asset_loader import AssetLibrary

Vec3 = Tuple[float, float, float]

# ---------------------------------------------------------------------------
# Mappings — the small bridge between the JSON's vocabulary and the library.
# ---------------------------------------------------------------------------

CARDINAL_TO_DEG = {"north": 0.0, "east": 90.0, "south": 180.0, "west": 270.0}

# JSON prop id -> asset id in props_library.blend.
# Anything not in this dict falls back to a generic crate proxy (see below).
JSON_PROP_TO_ASSET = {
    "TABLE":            "dining_table",
    "RED_VELVET_CAKE":  "cake",
    "WHITE_ENVELOPE":   "letter_envelope",
    "VOTIVE_CANDLE":    "drinking_glass",   # closest silhouette in v1 lib
    "WINE_GLASS":       "wine_glass",
    "WINE_BOTTLE":      "bottle",
    "COFFEE_MUG":       "coffee_mug",
    "PLATE":            "plate",
    "BOOK":             "book",
    "PHONE":            "phone_mobile",
    "LAPTOP":           "laptop",
    "HANDGUN":          "handgun",
    "KEYS":             "keys_on_ring",
    "FRAMED_PHOTO":     "framed_photo",
    # Furniture (when the JSON spells out specific seating)
    "DINING_CHAIR":     "dining_chair",
    "OFFICE_CHAIR":     "office_chair",
    "ARMCHAIR":         "armchair",
    "SOFA":             "sofa_3seat",
    "BAR_STOOL":        "bar_stool",
    "BENCH":            "bench",
    "BED":              "bed_queen",
    "COFFEE_TABLE":     "coffee_table",
    "NIGHTSTAND":       "nightstand",
    "BOOKSHELF":        "bookshelf",
    "DESK":             "desk",
    "FIREPLACE":        "fireplace",
}

# When the JSON puts a small prop near a larger one (cake on table, candle
# on table, etc.), we want the small prop's *bottom* to sit on the larger
# prop's surface snap point. This dict says which JSON-id-to-snap-id pairs
# trigger that "snap-onto" placement. Everything else uses raw position.
SNAP_ONTO_RULES = {
    # (host_id, guest_id) -> (host_snap, guest_snap)
    # If guest's position falls within the host's bounding XY footprint and
    # within ±0.05m of the host's surface z, snap the guest onto the surface.
}

# Posture string -> pose key (resolved via pose library)
POSTURE_TO_POSE_KEY = {
    "seated":                  "seated_neutral",
    "seated, neutral":         "seated_neutral",
    "seated, hands on table":  "seated_hands_on_table",
    "seated, defensive":       "seated_defensive",
    "seated, leaning in":      "seated_leaning_in",
    "seated, rigid":           "seated_defensive",
    "standing":                "standing_neutral",
    "dancing":                 "dance_01",
}

# Primitive humanoid pose presets (used when no rigged asset is registered).
PRIMITIVE_POSE_PRESETS: Dict[str, Dict[str, float]] = {
    "seated_neutral": {
        "spine_lean": 0, "head_yaw": 0, "head_pitch": 0,
        "shoulder_L_forward": 5,  "shoulder_L_side": -8,  "elbow_L_bend": 25,
        "shoulder_R_forward": 5,  "shoulder_R_side":  8,  "elbow_R_bend": 25,
    },
    "seated_hands_on_table": {
        "spine_lean": -10, "head_yaw": 0, "head_pitch": -8,
        "shoulder_L_forward": 55, "shoulder_L_side": -5, "elbow_L_bend": 95,
        "shoulder_R_forward": 55, "shoulder_R_side":  5, "elbow_R_bend": 95,
    },
    "seated_defensive": {
        "spine_lean": 4, "head_yaw": 0, "head_pitch": -2,
        "shoulder_L_forward": 32, "shoulder_L_side": -22, "elbow_L_bend": 105,
        "shoulder_R_forward": 32, "shoulder_R_side":  22, "elbow_R_bend": 105,
    },
    "seated_leaning_in": {
        "spine_lean": -22, "head_yaw": 0, "head_pitch": -4,
        "shoulder_L_forward": 40, "shoulder_L_side": -8, "elbow_L_bend": 70,
        "shoulder_R_forward": 40, "shoulder_R_side":  8, "elbow_R_bend": 70,
    },
}

SEATED_HIP_Z = 0.45
SEATED_EYE_Z = 1.45

# ---------------------------------------------------------------------------
# Internal scene rep
# ---------------------------------------------------------------------------

@dataclass
class CharacterSpec:
    id: str
    position: Vec3
    facing_deg: float
    posture: str = "seated"
    pose_key: str = "seated_neutral"
    eye_z: float = SEATED_EYE_Z

@dataclass
class PropSpec:
    """A prop pulled from the JSON. `asset_id` is the resolved library
    collection name; `position` is where the JSON wants it."""
    id: str                     # JSON id (e.g. "RED_VELVET_CAKE")
    asset_id: Optional[str]     # library asset id (None => unknown, use proxy)
    position: Vec3
    yaw_deg: float = 0.0

@dataclass
class CameraSpec:
    position: Vec3
    yaw_deg: float
    focal_mm: float
    fstop: float

@dataclass
class ShotSpec:
    id: str
    kind: str
    anchor_id: str
    explicit: Optional[CameraSpec] = None
    subject: Optional[str] = None
    over: Optional[str] = None
    focal_mm: float = 50.0
    fstop: float = 2.8

@dataclass
class SceneConfig:
    room_size: Vec3 = (10, 10, 4)
    coverage_side: str = "east"
    characters: List[CharacterSpec] = field(default_factory=list)
    props: List[PropSpec] = field(default_factory=list)
    shots: List[ShotSpec] = field(default_factory=list)
    establishing_camera: Optional[CameraSpec] = None
    output_blend: str = "scene.blend"

# ---------------------------------------------------------------------------
# Rigged-character asset registry (unchanged)
# ---------------------------------------------------------------------------

@dataclass
class CharacterEntry:
    asset: Any   # pr.CharacterAsset when pose_retarget is available
    pose_aliases: Dict[str, str] = field(default_factory=dict)

CHARACTER_ASSET_REGISTRY: Dict[str, CharacterEntry] = {}

def load_asset_registry(path: str):
    if not _POSE_RETARGET_OK:
        print("[asset-registry] skipped: pose_retarget unavailable.")
        return
    if not os.path.exists(path):
        print(f"[asset-registry] not found: {path} — falling back to primitives for all characters")
        return
    with open(path, "r") as f:
        raw = json.load(f)
    base_dir = os.path.dirname(os.path.abspath(path))
    for char_id, entry in raw.items():
        if char_id.startswith("_"):
            continue
        blend_path = entry["blend_path"]
        if not os.path.isabs(blend_path):
            blend_path = os.path.join(base_dir, blend_path)
        asset = pr.CharacterAsset(
            id=char_id,
            blend_path=blend_path,
            armature_name=entry.get("armature_name", "Armature"),
            bone_map=entry.get("bone_map", "mixamo"),
            facing_offset_deg=float(entry.get("facing_offset_deg", 0.0)),
        )
        CHARACTER_ASSET_REGISTRY[char_id] = CharacterEntry(
            asset=asset, pose_aliases=entry.get("pose_aliases", {}),
        )
        print(f"[asset-registry] {char_id}: {asset.blend_path} ({asset.bone_map})")

# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------

def parse_focal(s):
    if isinstance(s, (int, float)): return float(s)
    return float(str(s).lower().replace("mm", "").strip())

def parse_fstop(s):
    if isinstance(s, (int, float)): return float(s)
    return float(str(s).lower().replace("f/", "").replace("f", "").strip())

def parse_facing(value):
    if isinstance(value, (int, float)): return float(value)
    return CARDINAL_TO_DEG[str(value).lower().strip()]

def resolve_pose_key(posture: str) -> str:
    return POSTURE_TO_POSE_KEY.get(posture.lower().strip(), "seated_neutral")

def resolve_asset_id(json_prop_id: str) -> Optional[str]:
    """Return the library asset id for a JSON prop, or None if unknown."""
    return JSON_PROP_TO_ASSET.get(json_prop_id)

# ---------------------------------------------------------------------------
# JSON loader
# ---------------------------------------------------------------------------

def load_scene_from_json(json_path: str, scene_index: int = 0) -> SceneConfig:
    with open(json_path, "r") as f:
        data = json.load(f)
    scene = data["scenes"][scene_index]
    bible = scene["scene_bible"]
    blocking = scene["blocking_data"]

    room_size = tuple(bible.get("room_size_m", blocking.get("room_dimensions", [10, 10, 4])))
    coverage_side = bible.get("axis_of_action", {}).get("side_for_coverage", "east")

    # Characters (unchanged)
    cast_info = {c["id"]: c for c in bible.get("cast", [])}
    characters: List[CharacterSpec] = []
    for actor in blocking.get("actors", []):
        cid = actor["id"]
        info = cast_info.get(cid, {})
        posture = info.get("posture", "seated")
        seated = "seat" in posture.lower()
        hip_z = SEATED_HIP_Z if seated else 0.0
        eye_z = SEATED_EYE_Z if seated else 1.65
        x, y, _ = actor["position"]
        orientation = actor.get("orientation")
        if orientation is None:
            orientation = parse_facing(info.get("facing", "north"))
        characters.append(CharacterSpec(
            id=cid,
            position=(float(x), float(y), float(hip_z)),
            facing_deg=float(orientation),
            posture=posture,
            pose_key=resolve_pose_key(posture),
            eye_z=eye_z,
        ))

    # Props — now just resolved against the asset registry, no geometry math.
    props: List[PropSpec] = []
    for p in blocking.get("props", []):
        pid = p["id"]
        asset_id = resolve_asset_id(pid)
        if asset_id is None:
            print(f"[warn] unknown JSON prop id: {pid} — will use generic proxy")
        props.append(PropSpec(
            id=pid,
            asset_id=asset_id,
            position=tuple(map(float, p["position"])),
            yaw_deg=float(p.get("yaw", 0.0)),
        ))

    # Shots (unchanged)
    shots: List[ShotSpec] = []
    for sh in scene.get("shots", []):
        cam_block = sh.get("blocking_data", {}).get("camera")
        cam_meta = sh.get("camera", {})
        explicit: Optional[CameraSpec] = None
        if cam_block and "position" in cam_block and "yaw" in cam_block:
            try: focal_mm = parse_focal(cam_meta.get("focal_length", "50mm"))
            except ValueError: focal_mm = 50.0
            try: fstop = parse_fstop(cam_meta.get("aperture", "f/2.8"))
            except ValueError: fstop = 2.8
            explicit = CameraSpec(
                position=tuple(map(float, cam_block["position"])),
                yaw_deg=float(cam_block["yaw"]),
                focal_mm=focal_mm, fstop=fstop,
            )
        shots.append(ShotSpec(
            id=sh["shot_id"],
            kind=cam_meta.get("shot_type", "MS"),
            anchor_id=sh.get("blocking_anchor", ""),
            explicit=explicit,
            subject=sh.get("blocking_anchor"),
            focal_mm=parse_focal(cam_meta.get("focal_length", "50mm")) if cam_meta else 50.0,
            fstop=parse_fstop(cam_meta.get("aperture", "f/2.8")) if cam_meta else 2.8,
        ))

    establishing: Optional[CameraSpec] = None
    est = blocking.get("establishing_camera")
    if est and "position" in est and "yaw" in est:
        establishing = CameraSpec(
            position=tuple(map(float, est["position"])),
            yaw_deg=float(est["yaw"]),
            focal_mm=24.0, fstop=4.0,
        )

    return SceneConfig(
        room_size=room_size, coverage_side=coverage_side,
        characters=characters, props=props, shots=shots,
        establishing_camera=establishing,
        output_blend=f"{scene['scene_id'].lower()}.blend",
    )

# ---------------------------------------------------------------------------
# Scene-level builders
# ---------------------------------------------------------------------------

def clear_scene():
    for c in list(bpy.data.collections): bpy.data.collections.remove(c)
    for o in list(bpy.data.objects): bpy.data.objects.remove(o, do_unlink=True)
    for m in list(bpy.data.meshes): bpy.data.meshes.remove(m)
    for cam in list(bpy.data.cameras): bpy.data.cameras.remove(cam)
    for lt in list(bpy.data.lights): bpy.data.lights.remove(lt)

def get_or_make_collection(name):
    if name in bpy.data.collections: return bpy.data.collections[name]
    coll = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(coll)
    return coll

def link_to(obj, coll_name):
    coll = get_or_make_collection(coll_name)
    for c in obj.users_collection: c.objects.unlink(obj)
    coll.objects.link(obj)

# Room shell — still inline because the room is scene-specific (sized per
# scene_bible.room_size_m), not a reusable library asset.
def build_room(size: Vec3):
    w, d, h = size
    def _box(name, sz, loc):
        mesh = bpy.data.meshes.new(name + "_mesh")
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, vec=sz, verts=bm.verts)
        bm.to_mesh(mesh); bm.free()
        obj = bpy.data.objects.new(name, mesh)
        obj.location = Vector(loc)
        bpy.context.scene.collection.objects.link(obj)
        return obj
    parts = {
        "floor":      _box("floor",      (w, d, 0.05), (w/2, d/2, -0.025)),
        "ceiling":    _box("ceiling",    (w, d, 0.05), (w/2, d/2, h + 0.025)),
        "wall_north": _box("wall_north", (w, 0.1, h),  (w/2, d, h/2)),
        "wall_south": _box("wall_south", (w, 0.1, h),  (w/2, 0, h/2)),
        "wall_east":  _box("wall_east",  (0.1, d, h),  (w, d/2, h/2)),
        "wall_west":  _box("wall_west",  (0.1, d, h),  (0, d/2, h/2)),
    }
    for o in parts.values(): link_to(o, "Room")
    return parts

def build_props(props: List[PropSpec], library: AssetLibrary) -> Dict[str, bpy.types.Object]:
    """Spawn every prop from the library. Returns a dict of JSON id -> root object."""
    placed: Dict[str, bpy.types.Object] = {}
    for prop in props:
        instance_name = f"PROP_{prop.id}"
        if prop.asset_id and prop.asset_id in library.available:
            try:
                root = library.spawn(
                    asset_id=prop.asset_id,
                    instance_name=instance_name,
                    location=prop.position,
                    yaw_deg=prop.yaw_deg,
                )
                # Re-collection: each spawned asset starts in its own
                # collection from the library; consolidate under "Props".
                link_to(root, "Props")
                for child in root.children_recursive:
                    link_to(child, "Props")
                placed[prop.id] = root
                continue
            except Exception as e:
                print(f"  [warn] spawn({prop.asset_id}) for {prop.id} failed: {e}")

        # Fallback: a labeled crate (10cm cube) at the given position.
        mesh = bpy.data.meshes.new(f"{instance_name}_proxy_mesh")
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=0.10)
        bm.to_mesh(mesh); bm.free()
        obj = bpy.data.objects.new(f"{instance_name}_proxy", mesh)
        obj.location = Vector((prop.position[0], prop.position[1], prop.position[2] + 0.05))
        bpy.context.scene.collection.objects.link(obj)
        link_to(obj, "Props")
        placed[prop.id] = obj
    return placed

# ---------------------------------------------------------------------------
# Character placement
# ---------------------------------------------------------------------------

def build_rigged_character(spec: CharacterSpec, entry: CharacterEntry,
                           pose_library) -> Optional[bpy.types.Object]:
    if not _POSE_RETARGET_OK:
        raise RuntimeError("pose_retarget unavailable")
    pose_key = entry.pose_aliases.get(spec.posture, spec.pose_key)
    pose_json_path: Optional[str] = None
    if pose_library is not None:
        pose_json_path = pose_library.resolve(pose_key)
        if pose_json_path is None:
            print(f"  [pose] {spec.id}: no JSON found for key '{pose_key}' in {pose_library.root}")

    armature = pr.spawn_rigged_character(
        asset=entry.asset,
        instance_name=f"{spec.id}_armature",
        position=spec.position,
        facing_deg=spec.facing_deg,
        pose_json_path=pose_json_path,
    )
    link_to(armature, f"Character_{spec.id}")
    for child in armature.children_recursive:
        link_to(child, f"Character_{spec.id}")
    return armature

def _make_box(name, size, location, rotation=(0,0,0)):
    mesh = bpy.data.meshes.new(name + "_mesh")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    bm.to_mesh(mesh); bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = Vector(location)
    obj.rotation_euler = (radians(rotation[0]), radians(rotation[1]), radians(rotation[2]))
    bpy.context.scene.collection.objects.link(obj)
    return obj

def _make_cylinder(name, radius, height, location):
    mesh = bpy.data.meshes.new(name + "_mesh")
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, segments=24, radius1=radius, radius2=radius, depth=height)
    bm.to_mesh(mesh); bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = Vector(location)
    bpy.context.scene.collection.objects.link(obj)
    return obj

def _make_sphere(name, radius, location):
    mesh = bpy.data.meshes.new(name + "_mesh")
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=20, v_segments=12, radius=radius)
    bm.to_mesh(mesh); bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = Vector(location)
    bpy.context.scene.collection.objects.link(obj)
    return obj

def _make_empty(name, location):
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_type = "PLAIN_AXES"
    obj.empty_display_size = 0.1
    obj.location = Vector(location)
    bpy.context.scene.collection.objects.link(obj)
    return obj

def build_primitive_character(spec: CharacterSpec) -> Dict[str, bpy.types.Object]:
    """Hierarchical primitive humanoid — fallback when no rigged asset exists."""
    coll = f"Character_{spec.id}"
    parts: Dict[str, bpy.types.Object] = {}
    root = _make_empty(f"{spec.id}_root", spec.position)
    root.rotation_euler = (0, 0, radians(spec.facing_deg))
    parts["root"] = root
    pelvis = _make_box(f"{spec.id}_pelvis", (0.30, 0.20, 0.10), (0, 0, 0))
    pelvis.parent = root
    parts["pelvis"] = pelvis
    torso_pivot = _make_empty(f"{spec.id}_torso_pivot", (0, 0, 0.05))
    torso_pivot.parent = root
    torso = _make_box(f"{spec.id}_torso", (0.36, 0.22, 0.55), (0, 0, 0.275))
    torso.parent = torso_pivot
    parts["torso_pivot"] = torso_pivot; parts["torso"] = torso
    neck_pivot = _make_empty(f"{spec.id}_neck_pivot", (0, 0, 0.55))
    neck_pivot.parent = torso_pivot
    head = _make_sphere(f"{spec.id}_head", 0.13, (0, 0, 0.13))
    head.parent = neck_pivot
    parts["neck_pivot"] = neck_pivot; parts["head"] = head
    for side, sx in [("L", +1), ("R", -1)]:
        shoulder = _make_empty(f"{spec.id}_shoulder_{side}", (sx*0.20, 0, 0.50))
        shoulder.parent = torso_pivot
        upper = _make_cylinder(f"{spec.id}_upper_arm_{side}", 0.04, 0.27, (0, 0, -0.135))
        upper.parent = shoulder
        elbow = _make_empty(f"{spec.id}_elbow_{side}", (0, 0, -0.27))
        elbow.parent = shoulder
        forearm = _make_cylinder(f"{spec.id}_forearm_{side}", 0.035, 0.25, (0, 0, -0.125))
        forearm.parent = elbow
        parts[f"shoulder_{side}"] = shoulder; parts[f"upper_arm_{side}"] = upper
        parts[f"elbow_{side}"] = elbow; parts[f"forearm_{side}"] = forearm
    for side, sx in [("L", +1), ("R", -1)]:
        hip = _make_empty(f"{spec.id}_hip_{side}", (sx*0.10, 0, 0))
        hip.parent = root; hip.rotation_euler = (radians(90), 0, 0)
        thigh = _make_cylinder(f"{spec.id}_thigh_{side}", 0.06, 0.45, (0, 0, -0.225))
        thigh.parent = hip
        knee = _make_empty(f"{spec.id}_knee_{side}", (0, 0, -0.45))
        knee.parent = hip; knee.rotation_euler = (radians(-90), 0, 0)
        shin = _make_cylinder(f"{spec.id}_shin_{side}", 0.05, 0.42, (0, 0, -0.21))
        shin.parent = knee
        parts[f"hip_{side}"] = hip; parts[f"thigh_{side}"] = thigh
        parts[f"knee_{side}"] = knee; parts[f"shin_{side}"] = shin
    for o in parts.values():
        if o is not parts["root"]: link_to(o, coll)
    link_to(parts["root"], coll)
    return parts

def apply_primitive_pose(parts, pose_key: str):
    p = PRIMITIVE_POSE_PRESETS.get(pose_key, PRIMITIVE_POSE_PRESETS["seated_neutral"])
    parts["torso_pivot"].rotation_euler = (radians(p["spine_lean"]), 0, 0)
    parts["neck_pivot"].rotation_euler = (radians(p["head_pitch"]), 0, radians(p["head_yaw"]))
    for side in ("L", "R"):
        parts[f"shoulder_{side}"].rotation_euler = (
            radians(p[f"shoulder_{side}_forward"]),
            radians(p[f"shoulder_{side}_side"]), 0,
        )
        parts[f"elbow_{side}"].rotation_euler = (radians(p[f"elbow_{side}_bend"]), 0, 0)

def place_character(spec: CharacterSpec, pose_library):
    entry = CHARACTER_ASSET_REGISTRY.get(spec.id)
    if entry is not None and _POSE_RETARGET_OK and os.path.exists(entry.asset.blend_path):
        try:
            return build_rigged_character(spec, entry, pose_library)
        except Exception as e:
            print(f"  [rigged-fail] {spec.id}: {e} — falling back to primitive")
    parts = build_primitive_character(spec)
    apply_primitive_pose(parts, spec.pose_key)
    return parts

# ---------------------------------------------------------------------------
# Camera placement (unchanged)
# ---------------------------------------------------------------------------

def _coverage_perp(a_to_b, side):
    perp = Vector((-a_to_b.y, a_to_b.x, 0))
    if perp.length == 0:
        return Vector((-1, 0, 0)) if side == "west" else Vector((1, 0, 0))
    perp.normalize()
    if (side == "west" and perp.x > 0) or (side == "east" and perp.x < 0):
        perp = -perp
    return perp

def _resolve_anchor_z(anchor_id, characters, props):
    for c in characters:
        if c.id == anchor_id: return c.eye_z
    for p in props:
        if p.id == anchor_id: return p.position[2]
    return None

def _yaw_to_lookat(cam_pos, yaw_deg, look_z, distance=2.0):
    yaw_rad = radians(yaw_deg)
    return Vector((
        cam_pos[0] + distance * sin(yaw_rad),
        cam_pos[1] + distance * cos(yaw_rad),
        look_z if look_z is not None else cam_pos[2],
    ))

def make_camera(name, position, look_at, focal_mm, fstop=2.8):
    cam_data = bpy.data.cameras.new(name)
    cam_data.lens = focal_mm
    cam_data.dof.use_dof = True
    cam_data.dof.aperture_fstop = fstop
    cam_obj = bpy.data.objects.new(name, cam_data)
    cam_obj.location = Vector(position)
    bpy.context.scene.collection.objects.link(cam_obj)
    target = _make_empty(f"{name}_target", tuple(look_at))
    cam_data.dof.focus_object = target
    track = cam_obj.constraints.new("TRACK_TO")
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"; track.up_axis = "UP_Y"
    link_to(cam_obj, "Cameras"); link_to(target, "Cameras")
    return cam_obj

def derive_camera_fallback(shot, characters, side):
    if len(characters) < 2:
        raise ValueError(f"{shot.id}: need >=2 characters for fallback derivation")
    char_by_id = {c.id: c for c in characters}
    a, b = characters[0], characters[1]
    eye_z = a.eye_z
    a_eye = (a.position[0], a.position[1], eye_z)
    b_eye = (b.position[0], b.position[1], eye_z)
    k = shot.kind.upper()
    if k in ("WS", "EWS"): return _ws_or_ms(a_eye, b_eye, eye_z, side, 3.5)
    if k == "MS":          return _ws_or_ms(a_eye, b_eye, eye_z, side, 2.0)
    if k in ("MCU","CU","ECU"):
        subj_id = shot.subject or shot.anchor_id or a.id
        subj = char_by_id.get(subj_id, a)
        partner = next((c for c in characters if c.id != subj.id), b)
        return _cu(subj.position, partner.position, eye_z, side)
    if k == "OTS":
        if not shot.over or not shot.subject:
            raise ValueError(f"OTS shot {shot.id} needs both 'over' and 'subject'")
        return _ots(char_by_id[shot.over].position,
                    char_by_id[shot.subject].position, eye_z, side)
    raise ValueError(f"Unknown shot kind: {shot.kind}")

def _ws_or_ms(a_eye, b_eye, eye_z, side, distance):
    a, b = Vector(a_eye), Vector(b_eye)
    mid = (a + b) * 0.5
    a_to_b = (b - a); a_to_b.z = 0
    perp = _coverage_perp(a_to_b, side)
    cam = Vector((mid.x, mid.y, eye_z)) + perp * distance
    return tuple(cam), Vector((mid.x, mid.y, eye_z - 0.1))

def _ots(fg, subj, eye_z, side):
    fg, subj = Vector(fg), Vector(subj)
    f2s = (subj - fg); f2s.z = 0; f2s.normalize()
    perp = _coverage_perp(f2s, side)
    cam = Vector((fg.x, fg.y, eye_z + 0.05)) - f2s * 0.35 + perp * 0.25
    return tuple(cam), Vector((subj.x, subj.y, eye_z))

def _cu(subj, partner, eye_z, side):
    subj, partner = Vector(subj), Vector(partner)
    eyeline = (partner - subj); eyeline.z = 0; eyeline.normalize()
    perp = _coverage_perp(eyeline, side)
    cam = Vector((subj.x, subj.y, eye_z)) + eyeline * 0.9 + perp * 0.25
    return tuple(cam), Vector((subj.x, subj.y, eye_z))

# ---------------------------------------------------------------------------
# Top-level orchestrator
# ---------------------------------------------------------------------------

def build_scene(config: SceneConfig, library: AssetLibrary,
                pose_library) -> Dict[str, Any]:
    clear_scene()
    out: Dict[str, Any] = {"characters": {}, "cameras": {}, "props": {}}

    build_room(config.room_size)
    out["props"] = build_props(config.props, library)

    for ch in config.characters:
        out["characters"][ch.id] = place_character(ch, pose_library)

    for shot in config.shots:
        if shot.explicit is not None:
            anchor_z = _resolve_anchor_z(shot.anchor_id, config.characters, config.props)
            look_at = _yaw_to_lookat(shot.explicit.position, shot.explicit.yaw_deg, anchor_z)
            cam = make_camera(shot.id, shot.explicit.position, look_at,
                              shot.explicit.focal_mm, shot.explicit.fstop)
        else:
            try:
                pos, look = derive_camera_fallback(shot, config.characters, config.coverage_side)
                cam = make_camera(shot.id, pos, look, shot.focal_mm, shot.fstop)
            except ValueError as e:
                print(f"  [skip] {shot.id}: {e}"); continue
        out["cameras"][shot.id] = cam

    if config.establishing_camera is not None:
        e = config.establishing_camera
        anchor_z = _resolve_anchor_z("TABLE", config.characters, config.props)
        look_at = _yaw_to_lookat(e.position, e.yaw_deg, anchor_z)
        cam = make_camera("ESTABLISHING", e.position, look_at, e.focal_mm, e.fstop)
        out["cameras"]["ESTABLISHING"] = cam

    if config.shots:
        first = out["cameras"].get(config.shots[0].id)
        if first: bpy.context.scene.camera = first

    light_data = bpy.data.lights.new("KeyLight", type="AREA")
    light_data.energy = 80; light_data.size = 0.5; light_data.color = (1.0, 0.85, 0.6)
    light_obj = bpy.data.objects.new("KeyLight", light_data)
    table = next((p for p in config.props if p.id == "TABLE"), None)
    if table:
        light_obj.location = (table.position[0], table.position[1], table.position[2] + 1.0)
    elif config.characters:
        cs = config.characters
        cx = sum(c.position[0] for c in cs)/len(cs); cy = sum(c.position[1] for c in cs)/len(cs)
        light_obj.location = (cx, cy, 1.8)
    bpy.context.scene.collection.objects.link(light_obj)
    link_to(light_obj, "Lighting")
    return out

# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _parse_argv():
    argv = sys.argv
    args = argv[argv.index("--") + 1:] if "--" in argv else []
    json_path = None; scene_index = 0; out_path = None
    pose_lib = None; asset_registry = None; props_lib = None
    i = 0
    while i < len(args):
        a = args[i]
        if   a == "--json":             json_path = args[i+1]; i += 2
        elif a == "--scene-index":      scene_index = int(args[i+1]); i += 2
        elif a == "--out":              out_path = args[i+1]; i += 2
        elif a == "--pose-library":     pose_lib = args[i+1]; i += 2
        elif a == "--asset-registry":   asset_registry = args[i+1]; i += 2
        elif a == "--props-library":    props_lib = args[i+1]; i += 2
        else: i += 1
    return json_path, scene_index, out_path, pose_lib, asset_registry, props_lib

if __name__ == "__main__":
    json_path, scene_index, out_path, pose_lib_dir, asset_reg_path, props_lib_path = _parse_argv()
    if json_path is None:
        json_path = os.environ.get("MOVIE_SEQUENCE_JSON", "movie_sequence.json")
    if props_lib_path is None:
        props_lib_path = os.environ.get("PROPS_LIBRARY", "props_library.blend")

    # Resolve relative paths against the user's CWD up front, so any
    # later cwd changes (Blender's startup, addon init, etc.) can't make
    # them disappear.
    json_path = os.path.abspath(json_path)
    props_lib_path = os.path.abspath(props_lib_path)

    if not os.path.exists(json_path):
        print(f"[error] JSON not found: {json_path}")
        print(f"        cwd is: {os.getcwd()}")
        print(f"        pass --json with an absolute path or set MOVIE_SEQUENCE_JSON.")
        sys.exit(1)
    if not os.path.exists(props_lib_path):
        print(f"[error] Props library not found: {props_lib_path}")
        print(f"        cwd is: {os.getcwd()}")
        sys.exit(1)

    if asset_reg_path:
        load_asset_registry(asset_reg_path)

    pose_library = None
    if pose_lib_dir and os.path.isdir(pose_lib_dir):
        if _POSE_RETARGET_OK:
            pose_library = pr.PoseLibrary(root=pose_lib_dir)
            print(f"[pose-library] {pose_lib_dir}")
        else:
            print(f"[pose-library] ignored ({pose_lib_dir}): pose_retarget unavailable")

    library = AssetLibrary(props_lib_path)
    print(f"[props-library] {props_lib_path} ({len(library.available)} assets)")

    print(f"Loading scene from {json_path} (scene index {scene_index})")
    config = load_scene_from_json(json_path, scene_index)
    print(f"  Room: {config.room_size}, coverage side: {config.coverage_side}")
    for c in config.characters:
        rigged = "rigged" if c.id in CHARACTER_ASSET_REGISTRY else "primitive"
        print(f"  {c.id}: {rigged} | posture='{c.posture}' -> pose_key='{c.pose_key}' | facing {c.facing_deg}°")
    for p in config.props:
        marker = p.asset_id if p.asset_id else "<proxy>"
        print(f"  prop {p.id} -> {marker} @ {p.position}")
    print(f"  Shots: {[(s.id, s.kind, 'explicit' if s.explicit else 'derive') for s in config.shots]}")

    result = build_scene(config, library, pose_library)

    save_path = os.path.abspath(out_path or config.output_blend)
    bpy.ops.wm.save_as_mainfile(filepath=save_path)
    print(f"Saved {save_path}")
    print(f"Cameras: {list(result['cameras'].keys())}")
    print(f"Props placed: {list(result['props'].keys())}")
