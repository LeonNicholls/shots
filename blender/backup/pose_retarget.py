"""
pose_retarget.py
================

Apply OpenPose BODY_18 2D keypoints to a rigged Blender armature.

Approach (the honest tradeoff)
------------------------------
A 2D OpenPose pose has 18 (x, y) keypoints in image space. That's
underdetermined for 3D bone rotations: there's a 1-parameter family of
out-of-plane rotations that produce any given 2D silhouette, and we just
pick one — the "frontal" interpretation that assumes the source pose was
captured by a camera looking along the character's facing axis.

Concretely we solve each bone's rotation from the *direction vector*
between its parent and child keypoints, in the canvas's image plane. This
is the same trick ControlNet's OpenPose preprocessor uses internally and
it is good enough for blocking renders that will be re-styled by Nano
Banana 2 — but it will not produce a correct 3D pose viewable from
arbitrary angles. That's a real limitation; it just doesn't matter for
this pipeline because the structural pass is rendered through the same
camera that will be used to generate the final shot.

Bone-name mapping
-----------------
Different rigs name their bones differently. A `BoneMap` says "the
right-shoulder bone is called X in this rig" and one is registered per
character (or per .blend file). Two presets ship: `MIXAMO` and `RIGIFY`.

Coordinate conventions
----------------------
OpenPose 2D: origin top-left, +x right, +y DOWN.
Blender armature pose-space: depends on the rig's rest pose. We use
`Matrix.Rotation` and `to_quaternion()` to assign rotations in pose space
on top of the rest pose, which is rig-agnostic as long as the rest pose
faces +Y (north) — both Mixamo and Rigify default rest poses do.
"""

import bpy
import json
import math
import os
from math import radians, atan2, sqrt
from mathutils import Vector, Matrix, Quaternion
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# OpenPose BODY_18 keypoint schema
# ---------------------------------------------------------------------------

KP = {
    "nose": 0, "neck": 1,
    "rsho": 2, "relb": 3, "rwri": 4,
    "lsho": 5, "lelb": 6, "lwri": 7,
    "rhip": 8, "rknee": 9, "rank": 10,
    "lhip": 11, "lknee": 12, "lank": 13,
    "reye": 14, "leye": 15, "rear": 16, "lear": 17,
}

# Each "limb" is a (parent_keypoint, child_keypoint) pair. The bone that
# corresponds to the parent kp is rotated so its head→tail direction
# matches the parent→child direction in image space.
LIMBS = [
    ("neck",  "nose"),     # head
    ("neck",  "rsho"),     # right collarbone-ish (we fold this into the spine in mapping)
    ("neck",  "lsho"),
    ("rsho",  "relb"),     # right upper arm
    ("relb",  "rwri"),     # right forearm
    ("lsho",  "lelb"),     # left upper arm
    ("lelb",  "lwri"),     # left forearm
    ("neck",  "rhip"),     # spine (right side anchor)
    ("neck",  "lhip"),     # spine (left side anchor)
    ("rhip",  "rknee"),    # right thigh
    ("rknee", "rank"),     # right shin
    ("lhip",  "lknee"),    # left thigh
    ("lknee", "lank"),     # left shin
]

# ---------------------------------------------------------------------------
# Per-rig bone name maps.
# ---------------------------------------------------------------------------

@dataclass
class BoneMap:
    """Maps OpenPose limb (parent_kp, child_kp) -> armature bone name.

    The bone whose head sits at the parent keypoint gets rotated so its
    tail points at the child keypoint.

    Also names the root/hips bone for whole-character orientation, and the
    head bone for the head-direction limb.
    """
    name: str
    hips: str
    head: str
    limbs: Dict[Tuple[str, str], str]

# Mixamo standard names (what you get from mixamo.com auto-rigged FBX).
MIXAMO = BoneMap(
    name="mixamo",
    hips="mixamorig:Hips",
    head="mixamorig:Head",
    limbs={
        ("neck", "nose"):  "mixamorig:Neck",
        ("rsho", "relb"):  "mixamorig:RightArm",
        ("relb", "rwri"):  "mixamorig:RightForeArm",
        ("lsho", "lelb"):  "mixamorig:LeftArm",
        ("lelb", "lwri"):  "mixamorig:LeftForeArm",
        ("rhip", "rknee"): "mixamorig:RightUpLeg",
        ("rknee","rank"):  "mixamorig:RightLeg",
        ("lhip", "lknee"): "mixamorig:LeftUpLeg",
        ("lknee","lank"):  "mixamorig:LeftLeg",
    },
)

# Rigify metarig (Blender's built-in human metarig output).
RIGIFY = BoneMap(
    name="rigify",
    hips="hips",
    head="head",
    limbs={
        ("neck", "nose"):  "neck",
        ("rsho", "relb"):  "upper_arm.R",
        ("relb", "rwri"):  "forearm.R",
        ("lsho", "lelb"):  "upper_arm.L",
        ("lelb", "lwri"):  "forearm.L",
        ("rhip", "rknee"): "thigh.R",
        ("rknee","rank"):  "shin.R",
        ("lhip", "lknee"): "thigh.L",
        ("lknee","lank"):  "shin.L",
    },
)

BONE_MAPS: Dict[str, BoneMap] = {
    "mixamo": MIXAMO,
    "rigify": RIGIFY,
}

# ---------------------------------------------------------------------------
# Loading characters from .blend libraries
# ---------------------------------------------------------------------------

@dataclass
class CharacterAsset:
    """Where to find a rigged character on disk and how its bones are named."""
    id: str
    blend_path: str
    armature_name: str          # name of the Armature object inside the .blend
    bone_map: str = "mixamo"    # key into BONE_MAPS
    facing_offset_deg: float = 0.0  # rest-pose facing relative to +Y; some rigs
                                    # are authored facing -Y (toward camera).

# Registry — populated by the pipeline (or read from a sidecar config).
CHARACTER_ASSETS: Dict[str, CharacterAsset] = {}

def register_character(asset: CharacterAsset):
    CHARACTER_ASSETS[asset.id] = asset

def append_character(asset: CharacterAsset, instance_name: str) -> bpy.types.Object:
    """Append the armature (and its skinned mesh children) from a .blend file
    into the current scene. Returns the armature object, renamed to instance_name.

    Uses bpy.data.libraries.load — the recommended data-block-level append API.
    Linked meshes follow their armature via existing parenting/modifiers in the
    source file."""
    if not os.path.exists(asset.blend_path):
        raise FileNotFoundError(f"Character blend not found: {asset.blend_path}")

    before = set(bpy.data.objects)
    with bpy.data.libraries.load(asset.blend_path, link=False) as (src, dst):
        if asset.armature_name not in src.objects:
            raise ValueError(
                f"Armature '{asset.armature_name}' not found in {asset.blend_path}. "
                f"Available: {list(src.objects)}"
            )
        # Append the armature plus everything that mentions it; simplest robust
        # heuristic is "append all objects in the file" since these blends are
        # supposed to be character-only.
        dst.objects = list(src.objects)

    new_objs = [o for o in (set(bpy.data.objects) - before)]
    for o in new_objs:
        bpy.context.scene.collection.objects.link(o)

    armature = next((o for o in new_objs if o.type == "ARMATURE"
                     and o.name.startswith(asset.armature_name)), None)
    if armature is None:
        # Fallback: any armature among the appended objects.
        armature = next((o for o in new_objs if o.type == "ARMATURE"), None)
    if armature is None:
        raise ValueError(f"No armature object appended from {asset.blend_path}")

    # Rename armature to a deterministic per-instance name. Skinned meshes
    # reference the armature via modifier; renaming the object is fine.
    armature.name = instance_name
    return armature

# ---------------------------------------------------------------------------
# OpenPose JSON IO
# ---------------------------------------------------------------------------

@dataclass
class Pose2D:
    """Parsed OpenPose BODY_18 frame in image-plane coordinates.
    Y is in image-down convention (origin top-left)."""
    keypoints: Dict[str, Tuple[float, float, float]]  # name -> (x, y, conf)
    canvas: Tuple[int, int]                           # (w, h)

def load_openpose_json(path: str, frame: int = 0, person: int = 0) -> Pose2D:
    with open(path, "r") as f:
        raw = json.load(f)

    # The schema can be either a list of frames (animated) or a single dict
    # (static). Some tools wrap a single frame in a list, as in your example.
    frame_obj = raw[frame] if isinstance(raw, list) else raw
    if "people" not in frame_obj or len(frame_obj["people"]) == 0:
        raise ValueError(f"No people in OpenPose JSON: {path}")

    flat = frame_obj["people"][person]["pose_keypoints_2d"]
    if len(flat) < 18 * 3:
        raise ValueError(f"Expected BODY_18 (54 floats), got {len(flat)}: {path}")

    keypoints: Dict[str, Tuple[float, float, float]] = {}
    for name, idx in KP.items():
        x, y, c = flat[idx*3 : idx*3 + 3]
        keypoints[name] = (float(x), float(y), float(c))

    w = int(frame_obj.get("canvas_width", 1))
    h = int(frame_obj.get("canvas_height", 1))
    return Pose2D(keypoints=keypoints, canvas=(w, h))

# ---------------------------------------------------------------------------
# 2D -> bone rotation solve
# ---------------------------------------------------------------------------

def _to_blender_2d(pose: Pose2D, name: str) -> Optional[Tuple[float, float]]:
    """Return a 2D point in a Blender-friendly frame: origin at canvas center,
    +x right, +y UP (we flip y), normalized to canvas height = 2.0.

    Returns None if confidence is below threshold."""
    x, y, c = pose.keypoints.get(name, (0, 0, 0))
    if c < 0.2:
        return None
    w, h = pose.canvas
    nx = (x - w/2) / (h/2)
    ny = -(y - h/2) / (h/2)   # flip y to image-up
    return (nx, ny)

def _limb_direction(pose: Pose2D, parent: str, child: str) -> Optional[Vector]:
    """Unit vector from parent kp to child kp in Blender 2D frame.
    Returns None if either keypoint is missing/low-confidence."""
    p = _to_blender_2d(pose, parent)
    q = _to_blender_2d(pose, child)
    if p is None or q is None:
        return None
    v = Vector((q[0] - p[0], q[1] - p[1], 0))
    if v.length < 1e-6:
        return None
    v.normalize()
    return v

def _rotation_to_align_y_with(direction: Vector) -> Quaternion:
    """In Blender, bones point along their local +Y axis at rest. To make a
    bone point along `direction` (a unit vector), we need the rotation that
    takes (0, 1, 0) -> direction.

    For 2D-driven retargeting, `direction` lies in the XY plane — so the
    resulting rotation is a pure roll around Z. That's exactly the
    silhouette-preserving frontal solution we want.
    """
    rest = Vector((0.0, 1.0, 0.0))
    # Edge case: direction is parallel/antiparallel
    if abs(direction.dot(rest) - 1.0) < 1e-6:
        return Quaternion((1, 0, 0, 0))
    if abs(direction.dot(rest) + 1.0) < 1e-6:
        return Quaternion((0, 0, 0, 1))   # 180° around Z
    # General: rotation_difference does the right thing
    return rest.rotation_difference(direction)

def _set_bone_rotation(armature: bpy.types.Object, bone_name: str,
                       quat_world: Quaternion):
    """Set a pose bone's rotation in pose space, accounting for its rest matrix.

    The user gives us a rotation in armature-object space ("I want this bone
    pointing in direction D"). Blender stores pose rotations in the bone's
    local rest space. We convert by:
        local = rest_inv @ world @ rest
    where rest is the bone's rest matrix in armature-object space.
    """
    pose_bone = armature.pose.bones.get(bone_name)
    if pose_bone is None:
        # Silently skip missing bones — different rigs have different anatomies.
        return False

    rest = pose_bone.bone.matrix_local.to_quaternion()
    local = rest.inverted() @ quat_world @ rest
    pose_bone.rotation_mode = "QUATERNION"
    pose_bone.rotation_quaternion = local
    return True

# ---------------------------------------------------------------------------
# Public: apply a pose to an armature
# ---------------------------------------------------------------------------

def apply_openpose_to_armature(armature: bpy.types.Object,
                               pose: Pose2D,
                               bone_map: BoneMap,
                               clear_existing: bool = True) -> Dict[str, bool]:
    """Apply BODY_18 keypoints to a rigged armature.

    Returns a dict of {bone_name: applied?} so the caller can log misses.
    """
    if armature.type != "ARMATURE":
        raise TypeError(f"{armature.name} is not an armature")

    # Make sure we're operating in pose mode on this armature.
    bpy.context.view_layer.objects.active = armature
    prev_mode = armature.mode
    if prev_mode != "POSE":
        bpy.ops.object.mode_set(mode="POSE")

    if clear_existing:
        for pb in armature.pose.bones:
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = Quaternion((1, 0, 0, 0))
            pb.location = Vector((0, 0, 0))

    applied: Dict[str, bool] = {}
    for (parent_kp, child_kp), bone_name in bone_map.limbs.items():
        direction = _limb_direction(pose, parent_kp, child_kp)
        if direction is None:
            applied[bone_name] = False
            continue
        rot = _rotation_to_align_y_with(direction)
        applied[bone_name] = _set_bone_rotation(armature, bone_name, rot)

    # Head: nose-relative-to-neck gives a simple head tilt.
    head_dir = _limb_direction(pose, "neck", "nose")
    if head_dir is not None and bone_map.head:
        rot = _rotation_to_align_y_with(head_dir)
        applied[bone_map.head] = _set_bone_rotation(armature, bone_map.head, rot)

    if prev_mode != "POSE":
        bpy.ops.object.mode_set(mode=prev_mode)

    return applied

# ---------------------------------------------------------------------------
# Pose registry — resolves posture strings / pose keys to JSON files.
# ---------------------------------------------------------------------------

@dataclass
class PoseLibrary:
    """A directory of OpenPose JSON files. Lookup is by either explicit key
    (filename without extension) or, eventually, by embedding similarity on
    a posture string. v1 ships with exact-name lookup + a small alias dict."""
    root: str
    aliases: Dict[str, str] = field(default_factory=dict)

    def resolve(self, posture_or_key: str) -> Optional[str]:
        # 1. Explicit key
        candidate = os.path.join(self.root, f"{posture_or_key}.json")
        if os.path.exists(candidate):
            return candidate
        # 2. Alias
        alias = self.aliases.get(posture_or_key.lower().strip())
        if alias:
            candidate = os.path.join(self.root, f"{alias}.json")
            if os.path.exists(candidate):
                return candidate
        return None

# ---------------------------------------------------------------------------
# Convenience: full character-spawn function used by the scene builder.
# ---------------------------------------------------------------------------

def spawn_rigged_character(asset: CharacterAsset,
                           instance_name: str,
                           position: Tuple[float, float, float],
                           facing_deg: float,
                           pose_json_path: Optional[str]) -> bpy.types.Object:
    """Append the rigged character, place at `position`, yaw to `facing_deg`,
    and (optionally) apply an OpenPose pose."""
    armature = append_character(asset, instance_name)

    armature.location = Vector(position)
    armature.rotation_euler = (0, 0, radians(facing_deg + asset.facing_offset_deg))

    if pose_json_path is not None:
        pose = load_openpose_json(pose_json_path)
        bone_map = BONE_MAPS[asset.bone_map]
        result = apply_openpose_to_armature(armature, pose, bone_map)
        missed = [b for b, ok in result.items() if not ok]
        if missed:
            print(f"  [pose] {instance_name}: {len(missed)} bones not applied: {missed[:5]}")

    return armature
