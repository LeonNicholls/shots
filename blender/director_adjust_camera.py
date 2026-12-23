"""Atomic Blender CLI helper to nudge, re-aim, re-lens, or rebind a shot camera.

Usage:
    blender --background <staged.blend> --python blender/director_adjust_camera.py -- \
        --shot shot_003 --offset-local 0.15,0.0,0.35 --aim-actor LIEUTENANT \
        --report-json /tmp/adjust_report.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Iterable, Optional, Sequence

try:
    import bpy
    from mathutils import Euler, Vector
    from bpy_extras.object_utils import world_to_camera_view
except ImportError:
    bpy = None
    Euler = None
    Vector = None
    world_to_camera_view = None


def _normalize_shot_id(raw: str) -> str:
    """Normalize '3', 'shot_3', 'shot_003' -> 'shot_003'."""
    m = re.match(r"^(?:shot_?)?(\d+)$", str(raw or "").strip(), re.IGNORECASE)
    if m:
        return f"shot_{int(m.group(1)):03d}"
    return str(raw or "").strip()


def _parse_vec3(raw: str, label: str = "vector") -> tuple[float, float, float]:
    """Parse 'x,y,z' string into a 3-tuple of floats."""
    parts = [p.strip() for p in str(raw).split(",")]
    if len(parts) != 3:
        raise ValueError(f"Expected 3 comma-separated floats for {label}, got '{raw}'")
    try:
        return (float(parts[0]), float(parts[1]), float(parts[2]))
    except ValueError as exc:
        raise ValueError(f"Invalid numeric values for {label}: '{raw}'") from exc


def _compute_local_offset_world(
    rot_3x3: Sequence[Sequence[float]],
    right: float,
    up: float,
    forward: float,
) -> tuple[float, float, float]:
    """Convert camera-local (right, up, forward) meters into world-space (dx, dy, dz).

    In Blender camera local coordinates: +X = right, +Y = up, -Z = forward.
    Passing a positive `forward` value moves the camera closer along its look axis (-Z).
    """
    lx, ly, lz = float(right), float(up), -float(forward)
    wx = rot_3x3[0][0] * lx + rot_3x3[0][1] * ly + rot_3x3[0][2] * lz
    wy = rot_3x3[1][0] * lx + rot_3x3[1][1] * ly + rot_3x3[1][2] * lz
    wz = rot_3x3[2][0] * lx + rot_3x3[2][1] * ly + rot_3x3[2][2] * lz
    return (float(wx), float(wy), float(wz))


def _assert_safe_save_path(
    input_blend: str,
    save_as: Optional[str],
    allow_source_edit: bool = False,
) -> str:
    """Resolve and validate the output .blend path so catalog set files are never clobbered."""
    target = os.path.abspath(save_as if save_as else input_blend)
    norm = target.replace("\\", "/")

    if not allow_source_edit:
        if "/blender/sets/" in norm:
            raise ValueError(
                f"Refusing to overwrite catalog set .blend '{target}' without --allow-source-edit."
            )
        if not save_as:
            base = os.path.basename(norm)
            if "_staged.blend" not in base and "/output/" not in norm:
                raise ValueError(
                    f"Refusing in-place overwrite of non-staged .blend '{target}'. "
                    "Pass --save-as or --allow-source-edit."
                )
    return target


def _iter_action_fcurves(action: Any) -> Iterable[Any]:
    """Yield F-curves from either legacy Blender 4.x actions or Blender 5.x slotted actions."""
    if action is None:
        return []
    legacy = getattr(action, "fcurves", None)
    if legacy:
        return list(legacy)
    found = []
    for layer in getattr(action, "layers", []) or []:
        for strip in getattr(layer, "strips", []) or []:
            for bag in getattr(strip, "channelbags", []) or []:
                for fc in getattr(bag, "fcurves", []) or []:
                    found.append(fc)
    return found


def _shift_fcurves_in_window(
    anim_owner: Any,
    data_path: str,
    deltas: Sequence[float],
    start_frame: int,
    end_frame: int,
) -> bool:
    """Shift existing keyframes matching `data_path` inside [start_frame, end_frame]."""
    ad = getattr(anim_owner, "animation_data", None)
    action = getattr(ad, "action", None) if ad else None
    if action is None:
        return False

    shifted = False
    for fc in _iter_action_fcurves(action):
        if getattr(fc, "data_path", None) != data_path:
            continue
        idx = int(getattr(fc, "array_index", 0))
        if idx >= len(deltas):
            continue
        delta = float(deltas[idx])
        if abs(delta) < 1e-9:
            continue
        for kp in getattr(fc, "keyframe_points", []) or []:
            fr = float(kp.co[0])
            if start_frame - 0.01 <= fr <= end_frame + 0.01:
                kp.co[1] = float(kp.co[1]) + delta
                kp.handle_left[1] = float(kp.handle_left[1]) + delta
                kp.handle_right[1] = float(kp.handle_right[1]) + delta
                shifted = True
        if shifted:
            fc.update()
    return shifted


def _set_fcurves_in_window(
    anim_owner: Any,
    data_path: str,
    values: Sequence[float],
    start_frame: int,
    end_frame: int,
) -> bool:
    """Overwrite keyframes matching `data_path` inside [start_frame, end_frame]."""
    ad = getattr(anim_owner, "animation_data", None)
    action = getattr(ad, "action", None) if ad else None
    if action is None:
        return False

    updated = False
    for fc in _iter_action_fcurves(action):
        if getattr(fc, "data_path", None) != data_path:
            continue
        idx = int(getattr(fc, "array_index", 0))
        if idx >= len(values):
            continue
        val = float(values[idx])
        for kp in getattr(fc, "keyframe_points", []) or []:
            fr = float(kp.co[0])
            if start_frame - 0.01 <= fr <= end_frame + 0.01:
                dy = val - float(kp.co[1])
                kp.co[1] = val
                kp.handle_left[1] = float(kp.handle_left[1]) + dy
                kp.handle_right[1] = float(kp.handle_right[1]) + dy
                updated = True
        if updated:
            fc.update()
    return updated


def _copy_object_and_link(src_obj: Any, new_name: str, copy_data: bool = True) -> Any:
    """Duplicate a Blender object cleanly and link it into the same collections as `src_obj`."""
    existing = bpy.data.objects.get(new_name)
    if existing is not None:
        return existing
    dup = src_obj.copy()
    dup.name = new_name
    if copy_data and getattr(src_obj, "data", None) is not None:
        dup.data = src_obj.data.copy()
        dup.data.name = new_name
    if getattr(src_obj, "animation_data", None) and src_obj.animation_data.action:
        dup.animation_data_create()
        dup.animation_data.action = src_obj.animation_data.action.copy()
        if hasattr(src_obj.animation_data, "action_slot") and src_obj.animation_data.action_slot:
            try:
                dup.animation_data.action_slot = dup.animation_data.action.slots[0]
            except Exception:
                pass
    linked = False
    for col in getattr(src_obj, "users_collection", []) or []:
        col.objects.link(dup)
        linked = True
    if not linked:
        bpy.context.scene.collection.objects.link(dup)
    return dup


def _resolve_shot_marker_and_window(
    scene: Any,
    shot_id: str,
    manifest_path: Optional[str] = None,
) -> tuple[Any, int, int]:
    """Locate the timeline marker for `shot_id` and its [start_frame, end_frame] window."""
    norm_target = _normalize_shot_id(shot_id)
    markers = sorted(scene.timeline_markers, key=lambda m: m.frame)
    marker = None
    marker_idx = -1
    for i, m in enumerate(markers):
        if _normalize_shot_id(m.name) == norm_target or m.name == shot_id:
            marker = m
            marker_idx = i
            break
    if marker is None:
        avail = [m.name for m in markers]
        raise ValueError(
            f"No timeline marker found for shot '{shot_id}'. Available markers: {avail}"
        )

    start_frame = int(marker.frame)
    end_frame = start_frame + 24

    if marker_idx + 1 < len(markers):
        end_frame = max(start_frame, int(markers[marker_idx + 1].frame) - 1)

    if manifest_path and os.path.isfile(manifest_path):
        try:
            with open(manifest_path, "r", encoding="utf-8") as mf:
                man = json.load(mf)
            for ms in man.get("shots", []):
                if _normalize_shot_id(ms.get("shot_id", "")) == norm_target:
                    if ms.get("marker_frame") is not None:
                        start_frame = int(ms["marker_frame"])
                    if ms.get("end_frame") is not None:
                        end_frame = int(ms["end_frame"])
                    else:
                        end_frame = start_frame
                    break
        except Exception:
            pass

    return marker, start_frame, end_frame


def _find_actor_root(actor_id: str) -> Optional[Any]:
    """Find the character root object matching `actor_id`."""
    target = str(actor_id or "").strip().upper()
    if not target:
        return None
    for obj in bpy.data.objects:
        cid = str(obj.get("character_id", "")).strip().upper()
        if cid == target and not obj.hide_render:
            return obj
    for obj in bpy.data.objects:
        cid = str(obj.get("character_id", "")).strip().upper()
        if cid == target:
            return obj
    cand_names = [f"Char_{actor_id}", f"Char_{target}", actor_id, target]
    for cname in cand_names:
        obj = bpy.data.objects.get(cname)
        if obj is not None:
            return obj
    return None


def _resolve_actor_eye_world_pos(
    actor_root: Any,
    posture: str = "standing",
) -> "Vector":
    """Compute world-space eye height for `actor_root` (per cameras.md rules)."""
    children = list(getattr(actor_root, "children_recursive", []))
    armature = next((c for c in children if getattr(c, "type", None) == "ARMATURE"), None)
    meshes = [c for c in children if getattr(c, "type", None) == "MESH"]
    if getattr(actor_root, "type", None) == "MESH":
        meshes = [actor_root] + meshes
    trans_obj = armature or (meshes[0] if meshes else None) or actor_root

    if not getattr(actor_root, "hide_viewport", False) and meshes:
        xs, ys, zs = [], [], []
        for m in meshes:
            if not getattr(m, "bound_box", None):
                continue
            mw = m.matrix_world
            for co in m.bound_box:
                wp = mw @ Vector(co)
                xs.append(wp.x)
                ys.append(wp.y)
                zs.append(wp.z)
        if zs:
            cx = 0.5 * (min(xs) + max(xs))
            cy = 0.5 * (min(ys) + max(ys))
            eye_z = max(zs) - 0.14
            return Vector((cx, cy, eye_z))

    origin = (
        actor_root.location.copy()
        if getattr(actor_root, "hide_viewport", False)
        else trans_obj.matrix_world.translation.copy()
    )
    p = str(posture or "standing").lower()
    z_off = 1.15 if ("sit" in p or "seat" in p) else 1.58
    return Vector((origin.x, origin.y, origin.z + z_off))


def _load_shot_posture(
    sequence_path: Optional[str],
    shot_id: str,
    actor_id: str,
) -> str:
    if not sequence_path or not os.path.isfile(sequence_path):
        return "standing"
    try:
        with open(sequence_path, "r", encoding="utf-8") as sf:
            seq = json.load(sf)
        norm_target = _normalize_shot_id(shot_id)
        for sc in seq.get("scenes", []):
            for sh in sc.get("shots", []):
                if _normalize_shot_id(sh.get("shot_id", "")) == norm_target:
                    postures = sh.get("character_postures") or {}
                    for k, v in postures.items():
                        if str(k).strip().upper() == str(actor_id).strip().upper():
                            return str(v)
    except Exception:
        pass
    return "standing"


def _is_character_mesh(obj: Any) -> bool:
    curr = obj
    while curr is not None:
        if curr.get("mannequin_color") or curr.get("character_id") or str(curr.name).startswith("Char_"):
            return True
        curr = getattr(curr, "parent", None)
    return False


def adjust_camera_in_scene(args: argparse.Namespace) -> dict[str, Any]:
    """Execute the camera adjustment in the currently loaded Blender scene."""
    if bpy is None:
        raise RuntimeError("Blender bpy module is required to run adjust_camera_in_scene.")

    scene = bpy.context.scene
    marker, start_frame, end_frame = _resolve_shot_marker_and_window(
        scene, args.shot, args.manifest
    )

    scene.frame_set(start_frame)
    bpy.context.view_layer.update()

    orig_cam = marker.camera
    if orig_cam is None:
        raise ValueError(f"Timeline marker '{marker.name}' has no bound camera.")

    rebound = False
    cloned = False

    if args.bind_camera:
        new_cam = bpy.data.objects.get(args.bind_camera)
        if new_cam is None or new_cam.type != "CAMERA":
            avail_cams = [o.name for o in bpy.data.objects if o.type == "CAMERA"]
            raise ValueError(
                f"Camera '{args.bind_camera}' not found. Available cameras: {avail_cams}"
            )
        marker.camera = new_cam
        cam_obj = new_cam
        rebound = True
    else:
        cam_obj = orig_cam

    has_spatial_or_lens_edit = any(
        [
            args.offset_local,
            args.offset_world,
            args.set_location,
            args.lens_mm is not None,
            args.aim_actor,
            args.aim_point,
            args.aim_offset,
        ]
    )

    # Shared-camera isolation when --scope shot (default)
    if args.scope == "shot" and has_spatial_or_lens_edit:
        other_markers = [
            m
            for m in scene.timeline_markers
            if m != marker and m.camera == cam_obj
        ]
        if other_markers:
            norm_id = _normalize_shot_id(args.shot)
            adj_cam_name = f"CAM_adj_{norm_id}"
            adj_cam = _copy_object_and_link(cam_obj, adj_cam_name, copy_data=True)

            track_c = next(
                (c for c in adj_cam.constraints if c.type == "TRACK_TO" and c.target),
                None,
            )
            if track_c is not None:
                adj_ft = _copy_object_and_link(
                    track_c.target, f"{adj_cam_name}_FT", copy_data=False
                )
                track_c.target = adj_ft

            dof = getattr(adj_cam.data, "dof", None)
            if dof is not None and getattr(dof, "focus_object", None) is not None:
                adj_fp = _copy_object_and_link(
                    dof.focus_object, f"{adj_cam_name}_FP", copy_data=False
                )
                dof.focus_object = adj_fp

            marker.camera = adj_cam
            cam_obj = adj_cam
            cloned = True
            bpy.context.view_layer.update()

    # Resolve TRACK_TO target and DoF focus object
    track_constraint = next(
        (c for c in cam_obj.constraints if c.type == "TRACK_TO" and c.target),
        None,
    )
    ft_obj = track_constraint.target if track_constraint else None
    dof_obj = getattr(getattr(cam_obj.data, "dof", None), "focus_object", None)
    fp_obj = dof_obj if dof_obj and dof_obj != ft_obj else None

    # 1. Position updates
    cam_world_delta: Optional[tuple[float, float, float]] = None
    if args.set_location:
        loc_xyz = _parse_vec3(args.set_location, "--set-location")
        if not _set_fcurves_in_window(cam_obj, "location", loc_xyz, start_frame, end_frame):
            cam_obj.location = Vector(loc_xyz)
            if getattr(cam_obj, "animation_data", None) and cam_obj.animation_data.action:
                cam_obj.keyframe_insert(data_path="location", frame=start_frame)
    else:
        dx, dy, dz = 0.0, 0.0, 0.0
        if args.offset_local:
            r, u, f = _parse_vec3(args.offset_local, "--offset-local")
            rot = cam_obj.matrix_world.to_3x3()
            lx, ly, lz = _compute_local_offset_world(rot, r, u, f)
            dx += lx
            dy += ly
            dz += lz
        if args.offset_world:
            wx, wy, wz = _parse_vec3(args.offset_world, "--offset-world")
            dx += wx
            dy += wy
            dz += wz
        if abs(dx) > 1e-9 or abs(dy) > 1e-9 or abs(dz) > 1e-9:
            cam_world_delta = (dx, dy, dz)
            if not _shift_fcurves_in_window(
                cam_obj, "location", cam_world_delta, start_frame, end_frame
            ):
                cam_obj.location = cam_obj.location + Vector(cam_world_delta)
                if getattr(cam_obj, "animation_data", None) and cam_obj.animation_data.action:
                    cam_obj.keyframe_insert(data_path="location", frame=start_frame)

    # 2. Lens update
    if args.lens_mm is not None:
        if args.lens_mm <= 0:
            raise ValueError(f"--lens-mm must be > 0, got {args.lens_mm}")
        if not _set_fcurves_in_window(
            cam_obj.data, "lens", [float(args.lens_mm)], start_frame, end_frame
        ):
            cam_obj.data.lens = float(args.lens_mm)
            if getattr(cam_obj.data, "animation_data", None) and cam_obj.data.animation_data.action:
                cam_obj.data.keyframe_insert(data_path="lens", frame=start_frame)

    bpy.context.view_layer.update()

    # 3. Aim updates
    aim_target_world: Optional[Vector] = None
    if args.aim_actor:
        actor_root = _find_actor_root(args.aim_actor)
        if actor_root is None:
            raise ValueError(f"Actor '{args.aim_actor}' not found in .blend scene.")
        posture = _load_shot_posture(args.sequence, args.shot, args.aim_actor)
        aim_target_world = _resolve_actor_eye_world_pos(actor_root, posture)
    elif args.aim_point:
        aim_target_world = Vector(_parse_vec3(args.aim_point, "--aim-point"))

    if args.aim_offset:
        aox, aoy, aoz = _parse_vec3(args.aim_offset, "--aim-offset")
        if aim_target_world is not None:
            aim_target_world = aim_target_world + Vector((aox, aoy, aoz))
        elif ft_obj is not None:
            delta_aim = (aox, aoy, aoz)
            if not _shift_fcurves_in_window(ft_obj, "location", delta_aim, start_frame, end_frame):
                ft_obj.location = ft_obj.location + Vector(delta_aim)
                if getattr(ft_obj, "animation_data", None) and ft_obj.animation_data.action:
                    ft_obj.keyframe_insert(data_path="location", frame=start_frame)
            if fp_obj is not None:
                if not _shift_fcurves_in_window(fp_obj, "location", delta_aim, start_frame, end_frame):
                    fp_obj.location = fp_obj.location + Vector(delta_aim)
                    if getattr(fp_obj, "animation_data", None) and fp_obj.animation_data.action:
                        fp_obj.keyframe_insert(data_path="location", frame=start_frame)
            aim_target_world = ft_obj.matrix_world.translation.copy() + Vector(delta_aim)

    if aim_target_world is not None and (args.aim_actor or args.aim_point):
        if ft_obj is not None:
            vals = (aim_target_world.x, aim_target_world.y, aim_target_world.z)
            if not _set_fcurves_in_window(ft_obj, "location", vals, start_frame, end_frame):
                ft_obj.location = aim_target_world.copy()
                if getattr(ft_obj, "animation_data", None) and ft_obj.animation_data.action:
                    ft_obj.keyframe_insert(data_path="location", frame=start_frame)
            if fp_obj is not None:
                if not _set_fcurves_in_window(fp_obj, "location", vals, start_frame, end_frame):
                    fp_obj.location = aim_target_world.copy()
                    if getattr(fp_obj, "animation_data", None) and fp_obj.animation_data.action:
                        fp_obj.keyframe_insert(data_path="location", frame=start_frame)
        else:
            direction = aim_target_world - cam_obj.matrix_world.translation
            if direction.length > 1e-5:
                rot_euler = direction.to_track_quat("-Z", "Y").to_euler()
                cam_obj.rotation_euler = rot_euler
                if getattr(cam_obj, "animation_data", None) and cam_obj.animation_data.action:
                    cam_obj.keyframe_insert(data_path="rotation_euler", frame=start_frame)

    # 4. Post-adjustment verification
    scene.frame_set(start_frame)
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()

    final_loc = cam_obj.matrix_world.translation.copy()
    verify_target = aim_target_world or (
        ft_obj.matrix_world.translation.copy() if ft_obj is not None else None
    )
    target_ndc: Optional[list[float]] = None
    in_frame: Optional[bool] = None
    obstructed = False
    blocker_name: Optional[str] = None

    if verify_target is not None:
        ndc = world_to_camera_view(scene, cam_obj, verify_target)
        u, v, depth = float(ndc.x), float(ndc.y), float(ndc.z)
        target_ndc = [round(u, 4), round(v, 4), round(depth, 4)]
        in_frame = (0.05 <= u <= 0.95) and (0.05 <= v <= 0.95) and (depth > 0.1)

        ray_vec = verify_target - final_loc
        dist = ray_vec.length
        if dist > 0.2:
            ray_dir = ray_vec.normalized()
            cur_origin = final_loc + ray_dir * 0.05
            remaining = dist - 0.2
            for _ in range(8):
                hit, hit_loc, _norm, _face, hit_obj, _mat = scene.ray_cast(
                    depsgraph, cur_origin, ray_dir, distance=remaining
                )
                if not hit:
                    break
                if hit_obj and not _is_character_mesh(hit_obj):
                    obstructed = True
                    blocker_name = hit_obj.name
                    break
                step = (hit_loc - cur_origin).length + 0.02
                if step >= remaining:
                    break
                cur_origin = hit_loc + ray_dir * 0.02
                remaining -= step

    save_path = _assert_safe_save_path(
        bpy.data.filepath,
        args.save_as,
        allow_source_edit=args.allow_source_edit,
    )
    os.makedirs(os.path.dirname(save_path), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=save_path)

    return {
        "ok": True,
        "shot_id": _normalize_shot_id(args.shot),
        "marker_name": marker.name,
        "start_frame": start_frame,
        "end_frame": end_frame,
        "previous_camera": orig_cam.name,
        "camera_name": cam_obj.name,
        "cloned_for_shot": cloned,
        "rebound_camera": rebound,
        "location": [round(float(c), 4) for c in final_loc],
        "lens_mm": round(float(cam_obj.data.lens), 2),
        "target_world": (
            [round(float(c), 4) for c in verify_target]
            if verify_target is not None
            else None
        ),
        "target_ndc": target_ndc,
        "in_frame": in_frame,
        "obstructed": obstructed,
        "blocker_name": blocker_name,
        "saved_blend": save_path,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Atomically nudge, re-aim, re-lens, or rebind a shot camera in a staged .blend."
    )
    parser.add_argument("--shot", required=True, help="Target shot ID (e.g. shot_003 or 3)")
    parser.add_argument("--sequence", default=None, help="Path to director_sequence.json")
    parser.add_argument("--manifest", default=None, help="Path to render_manifest.json")
    parser.add_argument(
        "--scope",
        choices=["shot", "camera"],
        default="shot",
        help="Clone shared camera for this shot ('shot', default) or mutate shared camera ('camera').",
    )
    parser.add_argument("--bind-camera", default=None, help="Rebind marker to existing camera name")
    parser.add_argument(
        "--offset-local",
        default=None,
        help="Camera-local delta 'right,up,forward' in meters (+forward moves closer along -Z)",
    )
    parser.add_argument("--offset-world", default=None, help="World delta 'dx,dy,dz' in meters")
    parser.add_argument("--set-location", default=None, help="Absolute world location 'x,y,z'")
    parser.add_argument("--lens-mm", type=float, default=None, help="Focal length in mm")
    parser.add_argument("--aim-actor", default=None, help="Aim camera at character ID's eye position")
    parser.add_argument("--aim-point", default=None, help="Aim camera at world point 'x,y,z'")
    parser.add_argument("--aim-offset", default=None, help="Shift look-at target by world 'dx,dy,dz'")
    parser.add_argument("--save-as", default=None, help="Output .blend path (defaults to staged input)")
    parser.add_argument(
        "--allow-source-edit",
        action="store_true",
        help="Allow modifying non-staged source .blend files",
    )
    parser.add_argument("--report-json", default=None, help="Write JSON report to this file path")
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    if argv is None:
        if "--" in sys.argv:
            argv = sys.argv[sys.argv.index("--") + 1 :]
        else:
            argv = sys.argv[1:]
    parser = _build_parser()
    args = parser.parse_args(argv)
    report = adjust_camera_in_scene(args)
    if args.report_json:
        os.makedirs(os.path.dirname(os.path.abspath(args.report_json)), exist_ok=True)
        with open(args.report_json, "w", encoding="utf-8") as rf:
            json.dump(report, rf, indent=2)
    print("ADJUST_CAMERA_JSON:" + json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
