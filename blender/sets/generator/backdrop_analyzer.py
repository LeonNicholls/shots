"""
backdrop_analyzer.py
====================

Raycasts camera field-of-view cones into 3D scene geometry to determine the
ground-truth physical background behind subjects:
  - Dominant background wall (North, South, East, West)
  - Visible architectural features & dressing props
  - Window presence (solid wall vs. window/blinds)
  - Exterior visibility
  - Primary motivated lighting influence

This metadata is exported to `set_spec.json`, `<set_id>.json`, and `metadata.json`
to eliminate background diffusion hallucinations (e.g., hallucinating windows on solid interior walls).
"""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

try:
    import bpy
    import mathutils
    from mathutils import Vector
except ImportError:
    bpy = None
    Vector = None


def resolve_wall_from_hit(hit_obj, hit_normal: Vector, hit_loc: Vector, bounds) -> str:
    """Identifies wall name (North, South, East, West) from hit object name and normal."""
    name_l = hit_obj.name.lower()
    if "north" in name_l:
        return "North"
    if "south" in name_l:
        return "South"
    if "east" in name_l:
        return "East"
    if "west" in name_l:
        return "West"
    if "ceiling" in name_l:
        return "Ceiling"
    if "floor" in name_l:
        return "Floor"

    # Evaluate hit normal vector
    if abs(hit_normal.z) > 0.85:
        return "Floor" if hit_normal.z > 0 else "Ceiling"

    if abs(hit_normal.y) > abs(hit_normal.x):
        # Wall facing along Y axis
        return "North" if hit_normal.y < 0 else "South"
    else:
        # Wall facing along X axis
        return "East" if hit_normal.x < 0 else "West"


_NOISE_FEATURE_TOKENS = frozenset({
    "box", "cube", "cylinder", "plane", "sphere", "torus", "cone",
    "defaultmaterial", "material", "mesh", "object", "node", "root",
    "cubo", "sketchfab", "sketchfab_model", "scene", "trim",
})

_IGNORE_FEATURE_PREFIXES = (
    "floor", "ceiling", "wall", "room", "shell", "camera", "empty", "light",
    "pier", "lintel", "sill", "baseboard", "molding", "char_", "human", "armature",
)


def _is_character_or_rig_object(hit_obj) -> bool:
    """Returns True if hit_obj belongs to a spawned character mannequin or rig rather than set architecture."""
    if hit_obj is None:
        return False
    curr = hit_obj
    visited = set()
    while curr is not None and id(curr) not in visited:
        visited.add(id(curr))
        cname = str(getattr(curr, "name", "") or "").lower()
        if cname.startswith(("char_", "human", "armature")) or "bone_shape" in cname or "mannequin" in cname:
            return True
        getter = getattr(curr, "get", None)
        if callable(getter) and (getter("mannequin_color") or getter("actor_role")):
            return True
        for col in getattr(curr, "users_collection", []) or []:
            col_name = str(getattr(col, "name", "") or "").lower()
            if col_name == "08_actors" or col_name.startswith("char_"):
                return True
        curr = getattr(curr, "parent", None)
    return False


def _walk_to_semantic_root(hit_obj):
    """Walks up parent pointers to the semantic asset/prop root Empty or top-level object."""
    curr = hit_obj
    visited = set()
    while getattr(curr, "parent", None) is not None:
        parent = curr.parent
        pid = id(parent)
        if pid in visited:
            break
        visited.add(pid)
        pname = str(getattr(parent, "name", "")).lower()
        if any(pname.startswith(p) for p in ("room", "shell", "collection", "scene", "master_")):
            break
        curr = parent
    return curr


def clean_feature_name(obj_name: str) -> str:
    """Strips primitive prefixes, sub-mesh component suffixes, and numbering to return clean semantic feature name."""
    s = re.sub(r'^(obj_|mesh_|geo_|m_|prop_|asset_)', '', str(obj_name).lower())
    s = re.sub(r'(\.\d+|\_\d+)$', '', s)
    s = re.sub(
        r'(_steelslab_bottom|_steelslab_top|_steelslab|_frame_bottom|_frame_top|_frame_left|_frame_right'
        r'|_matboard|_canvas|_topslab|_apron_[nsew]|_panel|_fin|_model|_group|_assembly|_anchor|_instance)$',
        '',
        s,
    )
    s = re.sub(r'[_\s]+', '_', s).strip('_')
    return s


def resolve_semantic_feature_name(hit_obj) -> str:
    """Resolves a raycast hit mesh to its clean parent asset/prop semantic name, or '' if shell/noise."""
    if hit_obj is None:
        return ""
    root_obj = _walk_to_semantic_root(hit_obj)
    getter = getattr(root_obj, "get", None)
    raw_name = ""
    if callable(getter):
        raw_name = str(getter("prop_id") or getter("snap_name") or "")
    if not raw_name:
        raw_name = str(getattr(root_obj, "name", "") or getattr(hit_obj, "name", ""))

    low_raw = raw_name.lower()
    if any(low_raw.startswith(ign) for ign in _IGNORE_FEATURE_PREFIXES):
        return ""

    feat = clean_feature_name(raw_name)
    if len(feat) <= 2 or feat in _NOISE_FEATURE_TOKENS:
        return ""
    if any(feat.startswith(ign) for ign in _IGNORE_FEATURE_PREFIXES):
        return ""
    return feat


def analyze_camera_backdrops(cameras=None):
    """Performs raycone analysis for cameras in the Blender scene.

    Args:
        cameras: Optional iterable of target camera objects. Defaults to all scene cameras.

    Returns:
        dict: { camera_name: { background_wall, visible_features, has_window, has_exterior_view, has_observation_mirror, primary_lighting } }
    """
    if not bpy:
        return {}

    depsgraph = bpy.context.evaluated_depsgraph_get()
    scene = bpy.context.scene

    results = {}
    if cameras is None:
        cameras = [obj for obj in bpy.data.objects if obj.type == 'CAMERA']
    else:
        cameras = [obj for obj in cameras if obj is not None and getattr(obj, "type", None) == 'CAMERA']

    # Sample grid across camera FOV (center, corners, edges)
    # Using 9 normalized sample points in [-0.35, 0.35] (covering center 70% of frame)
    sample_points = [
        (0.0, 0.0),       # Center
        (-0.32, -0.22),   # Bottom-Left
        (0.32, -0.22),    # Bottom-Right
        (-0.32, 0.22),    # Top-Left
        (0.32, 0.22),     # Top-Right
        (0.0, 0.26),      # Top-Center
        (0.0, -0.26),     # Bottom-Center
        (-0.35, 0.0),     # Mid-Left
        (0.35, 0.0),      # Mid-Right
    ]

    # Gather lights for lighting attribution (skip lights hidden directly or via a hidden collection)
    def _is_light_render_visible(light_obj) -> bool:
        if getattr(light_obj, "hide_render", False):
            return False
        cols = getattr(light_obj, "users_collection", None) or []
        if cols and all(getattr(c, "hide_render", False) for c in cols):
            return False
        data = getattr(light_obj, "data", None)
        if data is not None and getattr(data, "energy", 1.0) <= 0.0:
            return False
        return True

    active_lights = [o for o in bpy.data.objects if o.type == 'LIGHT' and _is_light_render_visible(o)]

    for cam in cameras:
        cam_data = cam.data
        cam_matrix = cam.matrix_world
        cam_loc = cam_matrix.translation.copy()

        # Optical axis vectors
        cam_fwd = (cam_matrix.to_3x3() @ Vector((0, 0, -1))).normalized()
        cam_right = (cam_matrix.to_3x3() @ Vector((1, 0, 0))).normalized()
        cam_up = (cam_matrix.to_3x3() @ Vector((0, 1, 0))).normalized()

        lens_mm = cam_data.lens
        sensor_w = cam_data.sensor_width
        sensor_h = cam_data.sensor_height

        theta_h = 2.0 * math.atan(sensor_w / (2.0 * lens_mm))
        theta_v = 2.0 * math.atan(sensor_h / (2.0 * lens_mm))

        wall_votes = []
        features = set()
        has_window = False
        has_exterior_view = False
        has_observation_mirror = False
        hit_locations = []

        for u, v in sample_points:
            # Ray direction through camera lens
            offset_x = u * math.tan(theta_h / 2.0) * 2.0
            offset_y = v * math.tan(theta_v / 2.0) * 2.0
            ray_dir = (cam_fwd + (cam_right * offset_x) + (cam_up * offset_y)).normalized()

            # Cast ray (stepping past foreground character mannequins to hit set architecture behind them)
            ray_origin = cam_loc + (ray_dir * 0.1)
            rem_dist = 30.0
            hit = False
            loc = None
            normal = None
            hit_obj = None
            for _hop in range(6):
                h_ok, h_loc, h_norm, _idx, h_obj, _mat = scene.ray_cast(
                    depsgraph,
                    ray_origin,
                    ray_dir,
                    distance=max(0.1, rem_dist),
                )
                if not h_ok or h_obj is None:
                    hit = False
                    hit_obj = None
                    break
                if _is_character_or_rig_object(h_obj):
                    step_d = (h_loc - ray_origin).length + 0.08
                    rem_dist -= step_d
                    if rem_dist <= 0.1:
                        hit = False
                        hit_obj = None
                        break
                    ray_origin = h_loc + (ray_dir * 0.08)
                    continue
                hit = True
                loc = h_loc
                normal = h_norm
                hit_obj = h_obj
                break

            if hit and hit_obj:
                hit_locations.append(loc)
                oname = hit_obj.name.lower()
                root_obj = _walk_to_semantic_root(hit_obj)
                root_name_l = str(getattr(root_obj, "name", "")).lower()
                combined_name = f"{oname} {root_name_l}".strip()

                # Distinguish interior two-way / observation mirrors from exterior windows
                is_interior_mirror = any(
                    m in combined_name for m in ["mirror", "two_way", "two-way", "one_way", "one-way", "observation"]
                )
                is_window_opening = (
                    "window" in combined_name
                    or oname.startswith("win_")
                    or root_name_l.startswith("window_")
                    or (callable(getattr(root_obj, "get", None)) and root_obj.get("opening_kind") == "window")
                )
                if is_interior_mirror:
                    has_observation_mirror = True
                elif (
                    is_window_opening
                    or "drape" in combined_name
                    or ("door" not in combined_name and any(w in combined_name for w in ["blind", "glass", "curtain", "aperture"]))
                ):
                    has_window = True
                if any(w in combined_name for w in ["exterior", "backdrop", "sky", "city", "ground"]):
                    has_window = True
                    has_exterior_view = True

                # Determine wall
                wall_name = resolve_wall_from_hit(hit_obj, normal, loc, None)
                if wall_name:
                    wall_votes.append(wall_name)

                # Collect semantic architectural or dressing feature
                feat = resolve_semantic_feature_name(hit_obj)
                if feat:
                    features.add(feat)

        # Determine dominant wall
        dominant_wall = "North"
        if wall_votes:
            # Pick most common wall excluding Floor/Ceiling if possible
            wall_counts = Counter(wall_votes)
            vertical_walls = {k: v for k, v in wall_counts.items() if k not in ("Floor", "Ceiling")}
            if vertical_walls:
                dominant_wall = max(vertical_walls, key=vertical_walls.get)
            else:
                dominant_wall = max(wall_counts, key=wall_counts.get)

        # Attribute primary lighting
        primary_lighting = "neutral_ambient"
        if active_lights and hit_locations:
            avg_hit = sum(hit_locations, Vector((0, 0, 0))) / len(hit_locations)
            closest_light = min(active_lights, key=lambda l: (l.matrix_world.translation - avg_hit).length)
            lname = closest_light.name.lower()
            if "tungsten" in lname or "task" in lname or "lamp" in lname or "warm" in lname:
                primary_lighting = "tungsten_warm"
            elif "fluorescent" in lname or "troffer" in lname or "cool" in lname:
                primary_lighting = "cool_fluorescent"
            elif "neon" in lname:
                primary_lighting = "moody_neon"
            elif "alert" in lname or re.search(r"(?:^|[_\-\s])red(?:$|[_\-\s])", lname):
                primary_lighting = "red_alert"
            elif "sun" in lname or "day" in lname or "window" in lname:
                primary_lighting = "daylight"
            else:
                c = closest_light.data.color
                if c[0] > 0.8 and c[1] < 0.4:
                    primary_lighting = "red_alert"
                elif c[2] > 0.7 and c[0] < 0.5:
                    primary_lighting = "cool_fluorescent"
                elif c[0] > 0.8 and c[1] > 0.7 and c[2] < 0.6:
                    primary_lighting = "tungsten_warm"

        # Cap features to top 6 relevant items
        sorted_features = sorted(list(features))[:6]
        has_exterior_window = bool(has_window or has_exterior_view)
        hallucination_guards: List[str] = []
        if not has_exterior_window:
            hallucination_guards.append(
                "SOLID WINDOWLESS INTERIOR BACKGROUND: Do NOT add exterior windows, daylight, blinds, sky, trees, or city skylines behind the subject."
            )
        if has_observation_mirror:
            hallucination_guards.append(
                "INTERIOR TWO-WAY OBSERVATION MIRROR: Render as dark silvered interior observation glass reflecting the room — NEVER as an exterior window or outdoor view."
            )

        results[cam.name] = {
            "background_wall": dominant_wall,
            "visible_features": sorted_features,
            "has_window": has_window,
            "has_exterior_window": has_exterior_window,
            "has_exterior_view": has_exterior_view,
            "has_observation_mirror": has_observation_mirror,
            "hallucination_guards": hallucination_guards,
            "primary_lighting": primary_lighting,
        }

    return results


if __name__ == "__main__":
    import json
    backdrops = analyze_camera_backdrops()
    print(json.dumps(backdrops, indent=2))
