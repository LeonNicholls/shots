"""
camera_rigs.py
==============

Automated cinematic coverage camera kit generator for 3D standing sets.
During Phase 5 (Finalization), inspects declared action zones and constructs
collision-free, physically grounded cinematic camera coverage:
  - OTS pairs (eyeline-clamped over-the-shoulder) for conversational zones
  - Clean CU (50mm/85mm close-ups) along the eyeline
  - Two-shots (35mm wide) respecting the 180-degree axis
  - MCUs & Profiles for solo/spot zones
"""

from __future__ import annotations

import math
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

try:
    import bpy
    import mathutils
    from mathutils import Vector, Euler
except ImportError:
    bpy = None
    Vector = None
    Euler = None


# Cinematic OTS offset standards (matches review2.md §3.2 & _camera_kit.py)
OTS_BEHIND_DEFAULT_M = 0.45
OTS_LATERAL_DEFAULT_M = 0.40
OTS_AIM_DROP_DEFAULT_M = 0.10
OTS_LATERAL_MIN_M = 0.22
OTS_LATERAL_MAX_M = 0.50
OTS_BEHIND_MIN_M = 0.30
OTS_BEHIND_MAX_M = 0.85


def clamp_ots(lateral: float, behind: float) -> tuple[float, float]:
    clamped_l = max(OTS_LATERAL_MIN_M, min(lateral, OTS_LATERAL_MAX_M))
    clamped_b = max(OTS_BEHIND_MIN_M, min(behind, OTS_BEHIND_MAX_M))
    return clamped_l, clamped_b


_NON_SHELL_MESH_TOKENS = (
    "corridor", "pocket", "vestibule", "exterior", "backdrop", "ground",
    "flange", "bundle", "cable", "cord", "wire", "mat", "carpet", "rug",
    "lamp", "socket", "outlet", "umbilical", "tile_grid", "fan",
)


def _is_interior_shell_mesh(obj) -> bool:
    if getattr(obj, "type", None) != "MESH":
        return False
    if hasattr(obj, "get") and str(obj.get("entity_kind", "")) == "internal_helper":
        return False
    colls = getattr(obj, "users_collection", None) or []
    for c in colls:
        cname = getattr(c, "name", "").lower()
        if "07_exterior" in cname or "exterior" in cname:
            return False
    oname = getattr(obj, "name", "").lower()
    if any(tok in oname for tok in _NON_SHELL_MESH_TOKENS):
        return False
    return True


def _xy_area(obj) -> float:
    bb = getattr(obj, "bound_box", None) or []
    if not bb:
        return 0.0
    xs = []
    ys = []
    for v in bb:
        wv = obj.matrix_world @ mathutils.Vector(v)
        xs.append(wv.x)
        ys.append(wv.y)
    return max(0.0, max(xs) - min(xs)) * max(0.0, max(ys) - min(ys))


def _in_shell_collection(obj) -> bool:
    colls = getattr(obj, "users_collection", None) or []
    return any("01_shell" in getattr(c, "name", "").lower() for c in colls)


def _pick_primary_shell_surface(keyword: str):
    candidates = [
        o for o in bpy.data.objects
        if _is_interior_shell_mesh(o) and keyword in getattr(o, "name", "").lower()
    ]
    if not candidates:
        return None
    exact = [o for o in candidates if o.name.lower() == keyword]
    if exact:
        exact.sort(key=_xy_area, reverse=True)
        return exact[0]
    in_shell = [o for o in candidates if _in_shell_collection(o)]
    if in_shell:
        in_shell.sort(key=_xy_area, reverse=True)
        return in_shell[0]
    candidates.sort(key=_xy_area, reverse=True)
    return candidates[0]


def get_room_bounds(margin=0.35) -> tuple[float, float, float, float, float, float]:
    """Calculates safe interior boundary envelope from shell meshes."""
    min_x = min_y = float('inf')
    max_x = max_y = float('-inf')
    min_z = 0.0
    max_z = 3.0

    floor_obj = _pick_primary_shell_surface("floor")
    if floor_obj is not None:
        for v in floor_obj.bound_box:
            wv = floor_obj.matrix_world @ mathutils.Vector(v)
            min_x = min(min_x, wv.x)
            min_y = min(min_y, wv.y)
            max_x = max(max_x, wv.x)
            max_y = max(max_y, wv.y)
    else:
        interior_meshes = [o for o in bpy.data.objects if _is_interior_shell_mesh(o)]
        shell_objs = [o for o in interior_meshes if _in_shell_collection(o)] or interior_meshes
        if shell_objs:
            for obj in shell_objs:
                for v in obj.bound_box:
                    wv = obj.matrix_world @ mathutils.Vector(v)
                    min_x = min(min_x, wv.x)
                    min_y = min(min_y, wv.y)
                    max_x = max(max_x, wv.x)
                    max_y = max(max_y, wv.y)
        else:
            min_x, max_x = -3.2, 3.2
            min_y, max_y = -3.2, 3.2

    ceiling_obj = _pick_primary_shell_surface("ceiling")
    if ceiling_obj is not None:
        cz = [(ceiling_obj.matrix_world @ mathutils.Vector(v)).z for v in ceiling_obj.bound_box]
        if cz:
            max_z = max(cz)

    return (min_x + margin, max_x - margin, min_y + margin, max_y - margin, min_z + 0.1, max_z - margin)


def clamp_to_bounds(loc: Vector, bounds: tuple[float, float, float, float, float, float]) -> Vector:
    bx_min, bx_max, by_min, by_max, bz_min, bz_max = bounds
    return Vector((
        max(bx_min, min(bx_max, loc.x)),
        max(by_min, min(by_max, loc.y)),
        max(bz_min, min(bz_max, loc.z))
    ))


def point_camera_at(cam_obj, target: Vector):
    """Orients camera to look at target using -Z forward, Y up standard."""
    direction = target - cam_obj.location
    if direction.length < 0.001:
        return
    quat = direction.to_track_quat("-Z", "Y")
    cam_obj.rotation_euler = quat.to_euler()


def spawn_camera(name: str, location: Any, target: Any, lens_mm: float,
                 shot_type: str, use_for: list[str], target_zone: str,
                 collection: Any) -> Any:
    """Spawns and configures a Blender camera object with cinematography metadata."""
    # Check if camera already exists
    existing = bpy.data.objects.get(name)
    if existing:
        cam_obj = existing
        cam_data = existing.data
    else:
        cam_data = bpy.data.cameras.new(name)
        cam_obj = bpy.data.objects.new(name, cam_data)
        collection.objects.link(cam_obj)

    cam_obj.location = location
    cam_data.lens = float(lens_mm)
    cam_data.sensor_width = 36.0
    cam_data.sensor_height = 24.0
    point_camera_at(cam_obj, target)

    # Stamp custom properties for pipeline handoff
    cam_obj["shot_type"] = shot_type
    cam_obj["use_for"] = json.dumps(use_for)
    cam_obj["target_zone"] = target_zone
    cam_obj["is_coverage_cam"] = True

    return cam_obj


def get_eye_level(loc: Vector, posture: str) -> Vector:
    """Returns estimated eye level for an actor at given zone location."""
    posture_l = posture.lower()
    is_seated = posture_l in ("seated", "sitting", "seated_at_bar")
    if is_seated:
        if loc.z < 0.15:
            z_offset = 1.35 if posture_l == "seated_at_bar" else 1.20
        else:
            z_offset = 0.75
    else:
        z_offset = 1.58
    return Vector((loc.x, loc.y, loc.z + z_offset))


def generate_action_zone_camera_kits():
    """Generates standard coverage suites for all valid action zones in the scene.

    Returns a list of camera descriptors for metadata export.
    """
    if not bpy:
        return []

    bpy.context.view_layer.update()

    # Find or create 05_Camera collection
    cam_coll = bpy.data.collections.get("05_Camera") or bpy.data.collections.get("Camera") or bpy.data.collections.get("Cameras")
    if not cam_coll:
        cam_coll = bpy.data.collections.new("05_Camera")
        bpy.context.scene.collection.children.link(cam_coll)

    # Prune any previously auto-generated coverage cameras so stale axes never linger
    stale_cams = [o for o in list(bpy.data.objects) if o.type == 'CAMERA' and bool(o.get("is_coverage_cam"))]
    for sc in stale_cams:
        cam_data = sc.data
        bpy.data.objects.remove(sc, do_unlink=True)
        if cam_data and cam_data.users == 0:
            bpy.data.cameras.remove(cam_data)

    bounds = get_room_bounds(margin=0.35)

    # Gather declared action zones (excluding camera/backdrop/mesh-parent helper anchors)
    ignore_zone_keywords = ["anchor_cam", "anchor_target", "backdrop", "blind", "cables", "fixture"]
    zones = []
    has_explicit_az = any(obj.type == 'EMPTY' and bool(obj.get("is_action_zone")) for obj in bpy.data.objects)

    for obj in bpy.data.objects:
        if obj.type != 'EMPTY':
            continue
        oname = obj.name.lower()
        if any(kw in oname for kw in ignore_zone_keywords):
            continue
        is_az = bool(obj.get("is_action_zone", False))
        if oname.endswith("_anchor") and not is_az:
            continue
        if str(obj.get("entity_kind", "")) == "internal_helper":
            continue
        snap_name = str(obj.get("snap_name", "")).lower()
        if is_az or (not has_explicit_az and ("zone" in oname or "zone" in snap_name)) or oname.endswith("_zone") or snap_name.endswith("_zone"):
            facing = float(obj.get("facing_deg") or obj.get("yaw_deg") or 0.0)
            posture = "seated" if ("chair" in oname or "seat" in oname or "desk" in oname or "couch" in oname) else "standing"
            if obj.get("archetype_tags"):
                try:
                    tags = json.loads(obj["archetype_tags"]) if isinstance(obj["archetype_tags"], str) else obj["archetype_tags"]
                    if any("seated" in t for t in tags):
                        posture = "seated"
                except Exception:
                    pass

            clean_name = re.sub(r'^(anchor_|zone_)', '', obj.name)
            clean_name = re.sub(r'(_zone|_spot)$', '', clean_name)

            zones.append({
                "obj": obj,
                "name": clean_name,
                "loc": obj.matrix_world.translation.copy(),
                "facing_deg": facing,
                "posture": posture,
            })

    print(f"[CameraKit] Found {len(zones)} declared action zones for coverage generation.")

    # Load optional explicit conversational_axes from set_spec.json
    spec_axis_pairs = set()
    spec_candidates = []
    if os.environ.get("OVERLORD_SET_SPEC_PATH"):
        spec_candidates.append(os.environ["OVERLORD_SET_SPEC_PATH"])
    if bpy.data.filepath:
        spec_candidates.append(os.path.join(os.path.dirname(bpy.data.filepath), "set_spec.json"))
    for sp in spec_candidates:
        if sp and os.path.exists(sp):
            try:
                with open(sp, "r", encoding="utf-8") as f:
                    spec_data = json.load(f)
                for ax in spec_data.get("conversational_axes", []) or []:
                    if isinstance(ax, dict) and ax.get("zone_a") and ax.get("zone_b"):
                        ca = re.sub(r'(_zone|_spot)$', '', re.sub(r'^(anchor_|zone_)', '', str(ax["zone_a"]).strip().lower()))
                        cb = re.sub(r'(_zone|_spot)$', '', re.sub(r'^(anchor_|zone_)', '', str(ax["zone_b"]).strip().lower()))
                        if ca and cb and ca != cb:
                            spec_axis_pairs.add(tuple(sorted((ca, cb))))
                break
            except Exception:
                pass

    # Pair conversational zones (many-to-many: a zone may participate in multiple valid axes)
    pairs = []
    seen_pair_keys = set()
    primary_kw = (
        "host", "lead", "doctor", "judge", "executive", "desk",
        "detective", "interrogator", "agent", "officer", "captain", "interviewer", "primary",
    )
    secondary_kw = (
        "visitor", "guest", "patient", "witness", "client", "chair",
        "suspect", "detainee", "interviewee", "secondary",
    )

    for i in range(len(zones)):
        for j in range(i + 1, len(zones)):
            za, zb = zones[i], zones[j]
            na_l, nb_l = za["name"].lower(), zb["name"].lower()
            pair_key = tuple(sorted((na_l, nb_l)))
            if pair_key in seen_pair_keys:
                continue

            dist = (za["loc"] - zb["loc"]).length
            is_spec_axis = pair_key in spec_axis_pairs
            if not is_spec_axis and not (0.8 <= dist <= 4.2):
                continue

            is_authority_pair = (
                (any(k in na_l for k in primary_kw) and any(k in nb_l for k in secondary_kw))
                or (any(k in nb_l for k in primary_kw) and any(k in na_l for k in secondary_kw))
            )

            # Yaw vectors: 0=North (+Y), 90=East (+X), 180=South (-Y), 270=West (-X)
            rad_a = math.radians(za["facing_deg"])
            rad_b = math.radians(zb["facing_deg"])
            fwd_a = Vector((math.sin(rad_a), math.cos(rad_a), 0.0))
            fwd_b = Vector((math.sin(rad_b), math.cos(rad_b), 0.0))
            delta = zb["loc"] - za["loc"]
            delta_xy = Vector((delta.x, delta.y, 0.0))
            if delta_xy.length < 0.01:
                continue
            to_b = delta_xy.normalized()
            dot_ab = fwd_a.dot(to_b)
            dot_ba = fwd_b.dot(-to_b)

            # Mutual facing check (> 0.35 ~ within 69 deg of eyeline on BOTH sides) or explicit spec axis
            mutually_facing = dot_ab > 0.35 and dot_ba > 0.35
            authority_facing = is_authority_pair and dot_ab > 0.15 and dot_ba > 0.15

            if is_spec_axis or mutually_facing or authority_facing:
                # Order primary/authority first when applicable for consistent naming
                if any(k in nb_l for k in primary_kw) and not any(k in na_l for k in primary_kw):
                    pairs.append((zb, za))
                else:
                    pairs.append((za, zb))
                seen_pair_keys.add(pair_key)

    created_descriptors = []

    # 1. Generate Conversational Pairs (OTS pairs, Clean CUs, Two-Shot, Profiles)
    for za, zb in pairs:
        eye_a = get_eye_level(za["loc"], za["posture"])
        eye_b = get_eye_level(zb["loc"], zb["posture"])

        eyeline = (eye_b - eye_a)
        dist = eyeline.length
        if dist < 0.01:
            continue
        dir_ab = eyeline.normalized()

        # Choose lateral normal vector perpendicular to eyeline for camera placement
        # (Z-up cross dir_ab gives right side of line of action)
        normal_right = Vector((-dir_ab.y, dir_ab.x, 0.0)).normalized()

        # OTS A to B (behind A's right shoulder looking at B)
        lat_m, beh_m = clamp_ots(OTS_LATERAL_DEFAULT_M, OTS_BEHIND_DEFAULT_M)
        ots_a_loc = eye_a - (dir_ab * beh_m) + (normal_right * lat_m)
        ots_a_loc.z += 0.05
        ots_a_loc = clamp_to_bounds(ots_a_loc, bounds)
        ots_a_target = eye_b - Vector((0, 0, OTS_AIM_DROP_DEFAULT_M))

        ots_a_name = f"CAM_{za['name']}_to_{zb['name']}_OTS"
        cam_ots_a = spawn_camera(
            name=ots_a_name,
            location=ots_a_loc,
            target=ots_a_target,
            lens_mm=50.0,
            shot_type="OTS",
            use_for=["dialogue_exchange", "confrontation"],
            target_zone=zb["name"],
            collection=cam_coll
        )
        created_descriptors.append({
            "name": ots_a_name,
            "type": "OTS",
            "use_for": ["dialogue_exchange", "confrontation"],
            "lens_mm": 50.0,
            "target_zone": zb["name"]
        })

        # OTS B to A (behind B's shoulder looking at A, respecting 180 line on same normal side)
        ots_b_loc = eye_b + (dir_ab * beh_m) + (normal_right * lat_m)
        ots_b_loc.z += 0.05
        ots_b_loc = clamp_to_bounds(ots_b_loc, bounds)
        ots_b_target = eye_a - Vector((0, 0, OTS_AIM_DROP_DEFAULT_M))

        ots_b_name = f"CAM_{zb['name']}_to_{za['name']}_OTS"
        cam_ots_b = spawn_camera(
            name=ots_b_name,
            location=ots_b_loc,
            target=ots_b_target,
            lens_mm=50.0,
            shot_type="OTS",
            use_for=["dialogue_exchange", "confrontation"],
            target_zone=za["name"],
            collection=cam_coll
        )
        created_descriptors.append({
            "name": ots_b_name,
            "type": "OTS",
            "use_for": ["dialogue_exchange", "confrontation"],
            "lens_mm": 50.0,
            "target_zone": za["name"]
        })

        # Clean CU A (from direction of B towards A, slightly off-axis)
        cu_a_dist = min(1.35, max(0.95, dist * 0.55))
        cu_a_loc = eye_a + (dir_ab * cu_a_dist) + (normal_right * 0.22)
        cu_a_loc = clamp_to_bounds(cu_a_loc, bounds)
        cu_a_name = f"CAM_{za['name']}_CU"
        spawn_camera(
            name=cu_a_name,
            location=cu_a_loc,
            target=eye_a,
            lens_mm=50.0 if cu_a_dist < 1.2 else 65.0,
            shot_type="CU",
            use_for=["emotional_climax", "revelation", "isolation"],
            target_zone=za["name"],
            collection=cam_coll
        )
        created_descriptors.append({
            "name": cu_a_name,
            "type": "CU",
            "use_for": ["emotional_climax", "revelation", "isolation"],
            "lens_mm": 50.0,
            "target_zone": za["name"]
        })

        # Clean CU B (from direction of A towards B)
        cu_b_dist = min(1.35, max(0.95, dist * 0.55))
        cu_b_loc = eye_b - (dir_ab * cu_b_dist) + (normal_right * 0.22)
        cu_b_loc = clamp_to_bounds(cu_b_loc, bounds)
        cu_b_name = f"CAM_{zb['name']}_CU"
        spawn_camera(
            name=cu_b_name,
            location=cu_b_loc,
            target=eye_b,
            lens_mm=50.0 if cu_b_dist < 1.2 else 65.0,
            shot_type="CU",
            use_for=["emotional_climax", "revelation", "isolation"],
            target_zone=zb["name"],
            collection=cam_coll
        )
        created_descriptors.append({
            "name": cu_b_name,
            "type": "CU",
            "use_for": ["emotional_climax", "revelation", "isolation"],
            "lens_mm": 50.0,
            "target_zone": zb["name"]
        })

        # Two-Shot (framing both A and B from the safe side of the line)
        mid_point = (eye_a + eye_b) / 2.0
        two_shot_dist = max(1.8, min(2.8, dist * 1.5))
        two_shot_loc = mid_point + (normal_right * two_shot_dist)
        two_shot_loc.z = max(eye_a.z, eye_b.z) + 0.15
        two_shot_loc = clamp_to_bounds(two_shot_loc, bounds)
        two_shot_name = f"CAM_{za['name']}_{zb['name']}_two_shot"
        spawn_camera(
            name=two_shot_name,
            location=two_shot_loc,
            target=mid_point,
            lens_mm=35.0,
            shot_type="2S",
            use_for=["dialogue_exchange", "establishing"],
            target_zone=f"{za['name']}+{zb['name']}",
            collection=cam_coll
        )
        created_descriptors.append({
            "name": two_shot_name,
            "type": "2S",
            "use_for": ["dialogue_exchange", "establishing"],
            "lens_mm": 35.0,
            "target_zone": f"{za['name']}+{zb['name']}"
        })

    # 2. Solo / Spot Zones (MCU, CU, Profile for individual zones)
    for idx, z in enumerate(zones):
        eye = get_eye_level(z["loc"], z["posture"])
        rad = math.radians(z["facing_deg"])
        fwd = Vector((math.sin(rad), math.cos(rad), 0.0))
        right = Vector((math.cos(rad), -math.sin(rad), 0.0))

        # MCU (Medium close-up ~1.75m in front)
        mcu_name = f"CAM_{z['name']}_MCU"
        if not any(d["name"] == mcu_name for d in created_descriptors):
            mcu_loc = eye + (fwd * 1.75) + (right * 0.25)
            mcu_loc = clamp_to_bounds(mcu_loc, bounds)
            spawn_camera(
                name=mcu_name,
                location=mcu_loc,
                target=eye,
                lens_mm=50.0,
                shot_type="MCU",
                use_for=["dialogue_exchange", "reaction"],
                target_zone=z["name"],
                collection=cam_coll
            )
            created_descriptors.append({
                "name": mcu_name,
                "type": "MCU",
                "use_for": ["dialogue_exchange", "reaction"],
                "lens_mm": 50.0,
                "target_zone": z["name"]
            })

        # Solo CU (if not already spawned in pair)
        cu_name = f"CAM_{z['name']}_CU"
        if not any(d["name"] == cu_name for d in created_descriptors):
            cu_loc = eye + (fwd * 1.15) + (right * 0.15)
            cu_loc = clamp_to_bounds(cu_loc, bounds)
            spawn_camera(
                name=cu_name,
                location=cu_loc,
                target=eye,
                lens_mm=65.0,
                shot_type="CU",
                use_for=["emotional_climax", "revelation", "isolation"],
                target_zone=z["name"],
                collection=cam_coll
            )
            created_descriptors.append({
                "name": cu_name,
                "type": "CU",
                "use_for": ["emotional_climax", "revelation", "isolation"],
                "lens_mm": 65.0,
                "target_zone": z["name"]
            })

        # Profile Shot (90 degrees side profile)
        prof_name = f"CAM_{z['name']}_profile"
        if not any(d["name"] == prof_name for d in created_descriptors):
            prof_loc = eye + (right * 1.65)
            prof_loc = clamp_to_bounds(prof_loc, bounds)
            spawn_camera(
                name=prof_name,
                location=prof_loc,
                target=eye,
                lens_mm=50.0,
                shot_type="PROFILE",
                use_for=["thinking", "transition", "profile"],
                target_zone=z["name"],
                collection=cam_coll
            )
            created_descriptors.append({
                "name": prof_name,
                "type": "PROFILE",
                "use_for": ["thinking", "transition", "profile"],
                "lens_mm": 50.0,
                "target_zone": z["name"]
            })

    print(f"[CameraKit] Successfully generated {len(created_descriptors)} cinematic coverage cameras.")
    return created_descriptors


if __name__ == "__main__":
    cams = generate_action_zone_camera_kits()
    if bpy and bpy.data.filepath:
        try:
            bpy.ops.wm.save_mainfile()
            print(f"[CameraKit] Saved {len(cams)} coverage cameras to {bpy.data.filepath}")
        except Exception as e:
            print(f"[CameraKit] Warning saving blend file: {e}")
    print(f"Total coverage cameras: {len(cams)}")
