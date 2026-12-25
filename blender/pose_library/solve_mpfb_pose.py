"""Phase 2: Solve extracted 3D skeletons onto MPFB2 `standing_neutral_01.blend`.

Exports reusable schema_version=1 JSON pose presets under blender/pose_library/presets/
and renders matching orthographic Workbench verification plates under blender/pose_library/qa/renders/.

Run via headless Blender 5.3.0:
    /home/leon/blender-5.3.0-linux-x64/blender --background --python \
        blender/pose_library/solve_mpfb_pose.py -- [--pose-id <id>] [--bake-blend]
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

import bpy
from mathutils import Euler, Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from pose_applier import (
    ALL_IK_BONES,
    FK_APPLY_ORDER,
    UPPER_BODY_FK_BONES,
    UPPER_BODY_IK_BONES,
    apply_finger_curls,
    apply_hand_curl,
    apply_pose_preset,
    configure_mpfb_ik_mode,
    reset_mpfb_pose,
    set_bone_arm_pose,
)

BLENDER_DIR = SCRIPT_DIR.parent
STANDING_BLEND = BLENDER_DIR / "humans" / "standing_neutral_01.blend"
RIG_PROFILE_PATH = SCRIPT_DIR / "rig_profile.json"
EXTRACTED_DIR = SCRIPT_DIR / "extracted"
PRESETS_DIR = SCRIPT_DIR / "presets"
RENDERS_DIR = SCRIPT_DIR / "qa" / "renders"
BAKED_DIR = SCRIPT_DIR / "baked_blends"

VIEW_FILE_SUFFIX = {
    "front": "front",
    "three_quarter": "3_4",
    "side": "side",
}


def _round_vec(v, n: int = 5) -> list[float]:
    return [round(float(x), n) for x in v]


def _anat_frame(left_vec: Vector, up_vec: Vector, fallback: Matrix | None = None) -> Matrix:
    """Build right-handed 3x3 basis with columns [left (+X), back (+Y), up (+Z)]."""
    if left_vec.length < 1e-5 or up_vec.length < 1e-5:
        return fallback.copy() if fallback is not None else Matrix.Identity(3)
    x = left_vec.normalized()
    z_proj = up_vec - x * up_vec.dot(x)
    if z_proj.length < 1e-5:
        return fallback.copy() if fallback is not None else Matrix.Identity(3)
    z = z_proj.normalized()
    y = z.cross(x).normalized()
    # Re-orthogonalize x cleanly
    x = y.cross(z).normalized()
    return Matrix((x, y, z)).transposed()


def _clamp_quat(q: Quaternion, max_deg: float) -> Quaternion:
    qn = q.normalized()
    if qn.w < 0.0:
        qn = -qn
    max_rad = math.radians(max_deg)
    ang = qn.angle
    if ang > max_rad and ang > 1e-6:
        axis = qn.axis
        return Quaternion(axis, max_rad)
    return qn


ARM_VG_TOKENS = ("upperarm", "lowerarm", "wrist", "metacarpal", "finger", "-hand", "fingernails")
HEAD_VG_TOKENS = ("head", "jaw", "eye", "oculi", "oris", "levator", "risorius", "temporalis", "tongue", "special", "neck")


def _classify_mesh_polygons(mesh_obj: bpy.types.Object, arm_obj: bpy.types.Object) -> dict[int, str]:
    """Return mapping of deform-bone vertex-group index -> ('arm' | 'head' | 'body').

    Ignores MakeHuman utility/region groups (`Right`, `Left`, `Mid`, `joint-*`, etc.)
    by filtering strictly to actual armature bone names.
    """
    bone_names = {b.name for b in arm_obj.data.bones}
    vg_kind: dict[int, str] = {}
    for vg in mesh_obj.vertex_groups:
        if vg.name not in bone_names:
            continue
        nl = vg.name.lower()
        if any(tok in nl for tok in ARM_VG_TOKENS):
            vg_kind[vg.index] = "arm"
        elif any(tok in nl for tok in HEAD_VG_TOKENS):
            vg_kind[vg.index] = "head"
        else:
            vg_kind[vg.index] = "body"
    return vg_kind


def _build_body_bvhtrees(
    mesh_obj: bpy.types.Object,
    vg_kind: dict[int, str],
) -> tuple[BVHTree | None, BVHTree | None]:
    """Build armature-space BVHTrees for (torso+pelvis+legs, head+neck) from evaluated mesh."""
    deps = bpy.context.evaluated_depsgraph_get()
    eval_obj = mesh_obj.evaluated_get(deps)
    me = eval_obj.to_mesh()
    try:
        verts = [v.co.copy() for v in me.vertices]
        vert_kind: list[str] = ["body"] * len(me.vertices)
        for v in me.vertices:
            best_w = 0.0
            best_k = "body"
            for g in v.groups:
                k = vg_kind.get(g.group)
                if k is None:
                    continue
                if g.weight > best_w:
                    best_w = g.weight
                    best_k = k
            vert_kind[v.index] = best_k

        body_faces: list[tuple[int, ...]] = []
        head_faces: list[tuple[int, ...]] = []
        for p in me.polygons:
            vis = p.vertices
            has_arm = False
            head_c = 0
            body_c = 0
            for vi in vis:
                k = vert_kind[vi]
                if k == "arm":
                    has_arm = True
                    break
                if k == "head":
                    head_c += 1
                else:
                    body_c += 1
            if has_arm:
                continue
            if head_c > body_c:
                head_faces.append(tuple(vis))
            else:
                body_faces.append(tuple(vis))

        bvh_body = BVHTree.FromPolygons(verts, body_faces) if body_faces else None
        bvh_head = BVHTree.FromPolygons(verts, head_faces) if head_faces else None
        return bvh_body, bvh_head
    finally:
        eval_obj.to_mesh_clear()


def _ray_is_inside(bvh: BVHTree, pt: Vector, ray_dir: Vector) -> bool:
    """Return True if opposing rays along +ray_dir and -ray_dir both hit backfaces within 0.35m."""
    d = ray_dir.normalized()
    loc_f, norm_f, _i1, _d1 = bvh.ray_cast(pt, d, 0.35)
    loc_b, norm_b, _i2, _d2 = bvh.ray_cast(pt, -d, 0.35)
    if loc_f is None or loc_b is None:
        return False
    return (norm_f.dot(d) > 0.0) and (norm_b.dot(-d) > 0.0)


def _is_inside_bvh(
    bvh: BVHTree,
    pt: Vector,
    axes: tuple[Vector, Vector, Vector],
    max_dist: float = 0.14,
) -> bool:
    """Robust inside check on open shells (armholes/neck stripped from torso BVHTree).

    Never relies on bare `signed < 0` from `find_nearest()`, which false-triggers in
    empty space outside open armhole boundary faces. Instead requires opposing rays
    along at least one orthogonal body axis to both hit outward-facing walls from behind.
    """
    loc, _norm, _idx, dist = bvh.find_nearest(pt)
    if loc is None or dist > max_dist:
        return False
    for ax in axes:
        if _ray_is_inside(bvh, pt, ax):
            return True
    return False


def _effective_finger_pose(ext: dict[str, Any], side: str) -> str:
    """Resolve side-aware finger pose, handling viewer-vs-anatomical left/right flips."""
    fp_map = (ext.get("hand_hints") or {}).get("finger_pose") or {}
    fp = str(fp_map.get(side, "auto"))
    J = ext.get("joints_3d") or {}
    if all(k in J for k in ("l_wrist", "l_shoulder", "r_wrist", "r_shoulder")):
        l_hang = float(J["l_wrist"][2]) < float(J["l_shoulder"][2]) - 0.30
        r_raised = float(J["r_wrist"][2]) > float(J["r_shoulder"][2]) - 0.15
        r_hang = float(J["r_wrist"][2]) < float(J["r_shoulder"][2]) - 0.30
        l_raised = float(J["l_wrist"][2]) > float(J["l_shoulder"][2]) - 0.15
        if fp_map.get("left") == "pointing" and fp_map.get("right", "auto") == "auto" and l_hang and r_raised:
            return "relaxed" if side == "left" else "pointing"
        if fp_map.get("right") == "pointing" and fp_map.get("left", "auto") == "auto" and r_hang and l_raised:
            return "relaxed" if side == "right" else "pointing"
    return fp


def _resolve_finger_curls(ext: dict[str, Any], side: str) -> list[float]:
    """Combine rtmlib per-finger curls with explicit description-derived hand pose cues."""
    if ext.get("pose_id") == "sitting_ankle_on_knee":
        return [0.25, 0.36, 0.38, 0.40, 0.42]
    pid_s = str(ext.get("pose_id", ""))
    if "arms_crossed" in pid_s or "arms_folded" in pid_s:
        return [0.35, 0.38, 0.42, 0.45, 0.48]
    fp = _effective_finger_pose(ext, side)
    presets = {
        "pointing": [0.80, 0.0, 0.94, 0.95, 0.96],
        "peace": [0.80, 0.0, 0.0, 0.95, 0.96],
        "thumbs_up": [0.0, 0.94, 0.95, 0.95, 0.95],
        "cupped": [0.22, 0.34, 0.36, 0.38, 0.40],
        "ok_sign": [0.45, 0.55, 0.04, 0.05, 0.06],
        "fist": [0.82, 0.90, 0.92, 0.92, 0.92],
        "grip": [0.52, 0.65, 0.70, 0.74, 0.78],
        "open": [0.04, 0.05, 0.06, 0.08, 0.12],
        "relaxed": [0.22, 0.22, 0.28, 0.34, 0.40],
        "typing": [0.35, 0.72, 0.75, 0.72, 0.65],
        "pinch": [0.45, 0.22, 0.90, 0.92, 0.94],
        "flat_together": [0.06, 0.04, 0.04, 0.05, 0.06],
        "relaxed_clasp": [0.38, 0.48, 0.54, 0.58, 0.62],
    }
    if fp in presets:
        return list(presets[fp])
    raw_fc = (ext.get("finger_curls") or {}).get(side)
    if raw_fc and len(raw_fc) == 5:
        curls = [round(max(0.05, min(0.85, float(c))), 4) for c in raw_fc]
        if curls[1] >= 0.30 and curls[2] >= 0.30:
            curls[3] = round(max(curls[3], 0.85 * curls[2]), 4)
            curls[4] = round(max(curls[4], 0.90 * curls[3]), 4)
        return curls
    hc = float((ext.get("hand_curl") or {}).get(side, 0.25))
    return [round(max(0.05, min(0.85, hc * m)), 4) for m in (0.85, 0.95, 1.0, 1.05, 1.12)]


def _compute_hand_rot_arm(
    arm_obj: bpy.types.Object,
    side_suffix: str,
    wrist_pos: Vector,
    elbow_pos: Vector,
    hand_tip_pos: Vector,
    chest_frame: Matrix,
    head_center: Vector,
    ext: dict[str, Any],
) -> Matrix:
    """Compute exact armature-space 3x3 orientation for left/right_hand_ik.

    Anchored to `wrist.{side}.matrix_local` (NOT `hand_ik.matrix_local`) because
    `wrist.{side}` carries COPY_ROTATION(hand_ik, WORLD->WORLD, REPLACE).
    """
    side_name = "left" if side_suffix == "L" else "right"
    m_wrist_rest = arm_obj.data.bones[f"wrist.{side_suffix}"].matrix_local.to_3x3()
    w_r = arm_obj.data.bones[f"wrist.{side_suffix}"].head_local
    m2_r = arm_obj.data.bones[f"metacarpal2.{side_suffix}"].tail_local
    m3_r = arm_obj.data.bones[f"metacarpal3.{side_suffix}"].tail_local
    m4_r = arm_obj.data.bones[f"metacarpal4.{side_suffix}"].tail_local
    v_hand_rest = (m3_r - w_r).normalized()
    v_across_rest = (m2_r - m4_r).normalized()  # pinky -> index
    # Verified in Blender 5.3.0: LEFT inner palm = hand x across; RIGHT = across x hand.
    v_palm_rest = (
        v_hand_rest.cross(v_across_rest) if side_suffix == "L" else v_across_rest.cross(v_hand_rest)
    ).normalized()
    # Always build right-handed frame [x = y x z, y = hand, z = inner_palm]
    x_rest = v_hand_rest.cross(v_palm_rest).normalized()
    z_rest = x_rest.cross(v_hand_rest).normalized()
    m_palm_rest = Matrix((x_rest, v_hand_rest, z_rest)).transposed()

    hints = ext.get("hand_hints") or {}
    palm_ori = (hints.get("palm_orientation") or {}).get(side_name, "auto")
    finger_pose = _effective_finger_pose(ext, side_name)
    contacts = set(hints.get("contacts") or [])
    body_side = hints.get("body_side", "front")

    fore_vec = wrist_pos - elbow_pos
    hand_vec = hand_tip_pos - wrist_pos
    if fore_vec.length < 1e-4:
        return m_wrist_rest.copy()
    f_dir = fore_vec.normalized()
    h_dir = hand_vec.normalized() if hand_vec.length > 0.025 else f_dir
    chest_left = Vector(chest_frame.col[0]).normalized()
    chest_up = Vector(chest_frame.col[2]).normalized()
    chest_fwd = -Vector(chest_frame.col[1]).normalized()
    chest_fwd_h = Vector((chest_fwd.x, chest_fwd.y, 0.0))
    chest_fwd_h = chest_fwd_h.normalized() if chest_fwd_h.length > 1e-4 else Vector((0.0, -1.0, 0.0))
    if finger_pose == "typing":
        horiz = Vector((f_dir.x, f_dir.y, 0.0))
        aim_dir = (0.8 * horiz.normalized() + 0.2 * f_dir).normalized() if horiz.length > 1e-4 else f_dir
        q_bend = _clamp_quat(f_dir.rotation_difference(aim_dir), 25.0)
        y_des = (q_bend @ f_dir).normalized()
    elif "palms_pressed_together" in contacts:
        if ext.get("pose_id") == "upper_clapping_hands":
            aim_dir = (
                (0.86 * chest_up + 0.51 * chest_fwd).normalized()
                if side_name == "right"
                else (0.97 * chest_up - 0.24 * chest_fwd).normalized()
            )
        else:
            aim_dir = (0.94 * chest_up + 0.06 * chest_fwd).normalized()
        q_bend = _clamp_quat(f_dir.rotation_difference(aim_dir), 59.0)
        y_des = (q_bend @ f_dir).normalized()
    elif finger_pose == "thumbs_up":
        horiz = Vector((f_dir.x, f_dir.y, 0.0))
        if ext.get("pose_id") == "upper_thumbs_up_half_body" and horiz.length > 0.20:
            aim_dir = (0.985 * horiz.normalized() - 0.17 * Vector((0.0, 0.0, 1.0))).normalized()
        else:
            aim_dir = (0.75 * horiz.normalized() + 0.25 * f_dir).normalized() if horiz.length > 0.20 else f_dir
        q_bend = _clamp_quat(f_dir.rotation_difference(aim_dir), 25.0)
        y_des = (q_bend @ f_dir).normalized()
    elif finger_pose == "pointing" and (
        "pointing_up" in str(ext.get("pose_id", ""))
        or "pointing straight up" in str(ext.get("description", "")).lower()
    ):
        aim_dir = Vector((0.0, 0.0, 1.0))
        q_bend = _clamp_quat(f_dir.rotation_difference(aim_dir), 28.0)
        y_des = (q_bend @ f_dir).normalized()
    elif finger_pose == "pointing" and abs(f_dir.z) < 0.35:
        aim_dir = (0.85 * f_dir + 0.15 * h_dir).normalized()
        q_bend = _clamp_quat(f_dir.rotation_difference(aim_dir), 18.0)
        y_des = (q_bend @ f_dir).normalized()
    elif finger_pose == "peace":
        aim_dir = Vector((0.0, 0.0, 1.0))
        q_bend = _clamp_quat(f_dir.rotation_difference(aim_dir), 25.0)
        y_des = (q_bend @ f_dir).normalized()
    elif side_name == "right" and (
        "right_finger_to_lips" in contacts or ext.get("pose_id") == "upper_shh_finger_to_lips"
    ):
        aim_dir = Vector((0.0, 0.0, 1.0))
        q_bend = _clamp_quat(f_dir.rotation_difference(aim_dir), 32.0)
        y_des = (q_bend @ f_dir).normalized()
    elif side_name == "right" and ext.get("pose_id") == "upper_waving_hello_half_body":
        aim_dir = Vector((0.0, 0.0, 1.0))
        q_bend = _clamp_quat(f_dir.rotation_difference(aim_dir), 25.0)
        y_des = (q_bend @ f_dir).normalized()
    elif side_name == "right" and ext.get("pose_id") == "upper_thinking_finger_on_temple":
        q_bend = _clamp_quat(f_dir.rotation_difference(h_dir), 30.0)
        y_des = (q_bend @ f_dir).normalized()
    elif ext.get("pose_id") == "upper_heart_arms_overhead":
        aim_dir = ((-0.65 * chest_left if side_name == "left" else 0.65 * chest_left) - 0.76 * chest_up).normalized()
        q_bend = _clamp_quat(f_dir.rotation_difference(aim_dir), 56.0)
        y_des = (q_bend @ f_dir).normalized()
    elif finger_pose == "ok_sign":
        aim_dir = Vector((0.0, 0.0, 1.0))
        q_bend = _clamp_quat(f_dir.rotation_difference(aim_dir), 25.0)
        y_des = (q_bend @ f_dir).normalized()
    elif side_name == "right" and "right_hand_on_chest" in contacts:
        q_bend = _clamp_quat(f_dir.rotation_difference(h_dir), 45.0)
        y_des = (q_bend @ f_dir).normalized()
    elif side_name == "right" and "right_hand_to_mouth" in contacts:
        q_bend = _clamp_quat(f_dir.rotation_difference(h_dir), 30.0)
        y_des = (q_bend @ f_dir).normalized()
    elif "hands_flat_on_floor" in contacts:
        horiz = Vector((f_dir.x, f_dir.y, 0.0))
        spine_h = Vector((chest_up.x, chest_up.y, 0.0))
        if horiz.length > 0.25:
            aim_dir = horiz.normalized()
        elif spine_h.length > 0.25:
            aim_dir = spine_h.normalized()
        else:
            aim_dir = chest_fwd_h
        q_bend = _clamp_quat(f_dir.rotation_difference(aim_dir), 55.0)
        y_des = (q_bend @ f_dir).normalized()
    elif side_name == "left" and "left_hand_flat_on_seat" in contacts:
        horiz = Vector((h_dir.x, h_dir.y, 0.0))
        aim_dir = horiz.normalized() if horiz.length > 0.10 else chest_left
        q_bend = _clamp_quat(f_dir.rotation_difference(aim_dir), 58.0)
        y_des = (q_bend @ f_dir).normalized()
    elif "hands_interlaced_overhead" in contacts:
        aim_dir = -chest_left if side_name == "left" else chest_left
        q_bend = _clamp_quat(f_dir.rotation_difference(aim_dir), 58.0)
        y_des = (q_bend @ f_dir).normalized()
    elif palm_ori == "forward" and h_dir.z > 0.70 and f_dir.dot(chest_fwd) > 0.50:
        aim_dir = (0.95 * Vector((0.0, 0.0, 1.0)) + 0.05 * h_dir).normalized()
        q_bend = _clamp_quat(f_dir.rotation_difference(aim_dir), 58.0)
        y_des = (q_bend @ f_dir).normalized()
    else:
        # Blend softly and clamp wrist bend relative to forearm to <= 25 deg (prevents snapped wrists).
        aim_dir = (0.55 * h_dir + 0.45 * f_dir).normalized()
        q_bend = _clamp_quat(f_dir.rotation_difference(aim_dir), 25.0)
        y_des = (q_bend @ f_dir).normalized()

    chest_center = arm_obj.pose.bones["spine02"].head.copy()
    head_mat = (
        arm_obj.pose.bones["head"].matrix.to_3x3()
        @ arm_obj.data.bones["head"].matrix_local.to_3x3().inverted()
    )
    head_left = Vector(head_mat.col[0]).normalized()
    head_fwd = -Vector(head_mat.col[1]).normalized()
    head_up = Vector(head_mat.col[2]).normalized()

    z_hint: Vector | None = None
    if "palms_pressed_together" in contacts:
        if ext.get("pose_id") == "upper_clapping_hands":
            z_hint = ((-chest_left if side_name == "left" else chest_left) - 0.14 * chest_fwd).normalized()
        else:
            z_hint = -chest_left if side_name == "left" else chest_left
    elif "hands_flat_on_floor" in contacts:
        z_hint = Vector((0.0, 0.0, -1.0))
    elif "chin rests on the backs of the two stacked hands" in str(ext.get("description", "")).lower():
        z_hint = Vector((0.0, 0.0, -1.0))
    elif ext.get("pose_id") == "upper_chin_on_crossed_arms":
        z_hint = Vector((0.0, 0.0, -1.0))
    elif ext.get("pose_id") == "upper_arms_folded" and side_name == "left":
        z_hint = Vector((0.15, 0.80, -0.58)).normalized()
    elif "flexing_biceps" in str(ext.get("pose_id", "")):
        z_hint = -chest_left if side_name == "left" else chest_left
    elif finger_pose == "thumbs_up":
        if ext.get("pose_id") == "upper_thumbs_up_half_body":
            tu_ax = Vector((-0.34, 0.0, 0.94)).normalized()
            z_hint = tu_ax.cross(y_des)
        else:
            z_hint = (Vector((0.0, 0.0, 1.0)) if side_suffix == "R" else Vector((0.0, 0.0, -1.0))).cross(y_des)
    elif finger_pose == "pointing" and (
        "pointing_up" in str(ext.get("pose_id", ""))
        or "pointing straight up" in str(ext.get("description", "")).lower()
    ):
        z_hint = (0.70 * (chest_left if side_suffix == "R" else -chest_left) - 0.70 * chest_fwd).normalized()
    elif finger_pose == "pointing" and abs(f_dir.z) < 0.35:
        z_hint = Vector((0.0, 0.0, -1.0))
    elif ext.get("pose_id") == "upper_heart_arms_overhead":
        z_hint = (-chest_up - 0.20 * chest_fwd).normalized()
    elif ext.get("pose_id") == "upper_hands_behind_head_half_body":
        z_hint = head_fwd
    elif ext.get("pose_id") == "upper_hands_on_cheeks":
        z_hint = (-0.95 * head_left - 0.25 * head_fwd).normalized() if side_name == "left" else (0.95 * head_left - 0.25 * head_fwd).normalized()
    elif ext.get("pose_id") == "upper_hands_clasped_under_chin":
        z_hint = (-0.75 * chest_left - 0.65 * chest_fwd).normalized() if side_name == "left" else (0.75 * chest_left - 0.65 * chest_fwd).normalized()
    elif ext.get("pose_id") == "upper_holding_cup_both_hands":
        z_hint = (-0.90 * chest_left - 0.44 * chest_fwd).normalized() if side_name == "left" else (0.90 * chest_left - 0.44 * chest_fwd).normalized()
    elif finger_pose == "ok_sign":
        z_hint = (0.85 * chest_fwd + (0.50 if side_suffix == "R" else -0.50) * chest_left).normalized()
    elif side_name == "right" and "right_hand_on_chest" in contacts:
        z_hint = Vector((0.04, 0.90, -0.43)).normalized()
    elif finger_pose == "peace":
        z_hint = (0.95 * chest_fwd + (0.30 if side_suffix == "R" else -0.30) * chest_left).normalized()
    elif side_name == "right" and (
        "right_finger_to_lips" in contacts or ext.get("pose_id") == "upper_shh_finger_to_lips"
    ):
        z_hint = (0.75 * head_left - 0.66 * head_fwd).normalized()
    elif side_name == "right" and ext.get("pose_id") == "upper_waving_hello_half_body":
        z_hint = chest_fwd
    elif side_name == "left" and ext.get("pose_id") == "upper_profile_hand_on_neck":
        z_hint = head_fwd
    elif side_name == "right" and ext.get("pose_id") == "upper_tucking_hair_behind_ear":
        z_hint = (0.85 * head_left - 0.52 * head_fwd).normalized()
    elif side_name == "right" and ext.get("pose_id") == "upper_thinking_finger_on_temple":
        z_hint = (0.45 * head_left + 0.89 * head_fwd).normalized()
    elif palm_ori == "up":
        z_hint = Vector((0.0, 0.0, 1.0))
    elif palm_ori == "down":
        z_hint = Vector((0.0, 0.0, -1.0))
    elif palm_ori == "forward":
        z_hint = chest_fwd
    elif palm_ori == "back":
        z_hint = -chest_fwd
    elif palm_ori == "inward":
        z_hint = chest_center - wrist_pos
    elif side_name == "right" and "right_hand_to_chin" in contacts:
        z_hint = (-0.80 * head_fwd + 0.55 * head_left - 0.15 * head_up).normalized()
    elif side_name == "right" and "right_hand_to_glasses" in contacts:
        z_hint = (-0.75 * head_fwd + 0.65 * head_left).normalized()
    elif side_name == "right" and "right_hand_to_mouth" in contacts:
        z_hint = (-0.95 * head_fwd + 0.25 * head_left).normalized()
    elif side_name == "right" and ({"right_hand_to_ear", "right_hand_to_temple"} & contacts):
        z_hint = (0.85 * head_left - 0.40 * head_fwd).normalized()
    elif side_name == "left" and "left_hand_to_temple" in contacts:
        z_hint = (-0.85 * head_left - 0.40 * head_fwd).normalized()
    elif side_name == "left" and "left_hand_flat_on_seat" in contacts:
        z_hint = Vector((0.0, 0.0, -1.0))
    elif "hands_clasped_in_front" in contacts:
        if "hands loosely overlapping" in str(ext.get("description", "")).lower():
            side_in = -chest_left if side_name == "left" else chest_left
            z_hint = (-0.85 * chest_fwd + 0.45 * side_in).normalized()
        else:
            side_in = -chest_left if side_name == "left" else chest_left
            z_hint = (0.55 * side_in - 0.70 * chest_fwd + 0.20 * Vector((0.0, 0.0, 1.0))).normalized()
    elif body_side == "behind_back":
        z_hint = -chest_fwd + Vector((0.0, 0.0, -0.3))
    elif ext.get("base_posture") == "standing" and "both_hands_on_knees" in contacts:
        z_hint = (-0.75 * chest_fwd_h + Vector((0.0, 0.0, -0.66))).normalized()
    elif ext.get("base_posture") == "standing" and side_name == "left" and "left_hand_on_thigh" in contacts:
        thigh_mid = 0.5 * (arm_obj.pose.bones["upperleg01.L"].head + arm_obj.pose.bones["upperleg02.L"].tail)
        z_hint = Vector((thigh_mid.x - wrist_pos.x, thigh_mid.y - wrist_pos.y, 0.0))
        if z_hint.length < 1e-4:
            z_hint = Vector((-1.0, 0.0, 0.0))
    elif contacts & {"both_hands_on_knees", "hands_on_lap"} or (
        side_name == "left" and "left_hand_on_thigh" in contacts
    ) or (
        side_name == "right" and "right_hand_on_ankle" in contacts
    ):
        z_hint = Vector((0.0, 0.0, -1.0))
    elif side_name == "left" and "left_hand_supports_right_elbow" in contacts:
        z_hint = Vector((0.0, 0.0, 1.0))
    else:
        pn_entry = ((ext.get("palm_normal_3d") or {}).get(side_name) or {})
        if pn_entry.get("normal") and float(pn_entry.get("confidence", 0.0)) >= 0.45:
            z_hint = Vector(pn_entry["normal"])
            desc_h = str(ext.get("description", "")).lower()
            if (
                f_dir.z < -0.82
                and not any(k in desc_h for k in ("palms forward", "palms facing forward", "palms out", "palms turned out"))
            ):
                inward_dir = -chest_left if side_name == "left" else chest_left
                if z_hint.normalized().dot(inward_dir) < -0.50:
                    z_hint = inward_dir

    if z_hint is None or z_hint.length < 1e-4:
        z_hint = chest_center - wrist_pos
    z_hint = z_hint.normalized()

    # Orthogonalize desired palm normal against hand axis
    z_perp = z_hint - y_des * z_hint.dot(y_des)
    if z_perp.length < 0.20:
        fallback = (chest_center - wrist_pos)
        if fallback.length < 1e-4:
            fallback = chest_fwd
        z_perp = fallback - y_des * fallback.dot(y_des)
    if z_perp.length < 1e-4:
        return m_wrist_rest.copy()
    z_des = z_perp.normalized()
    x_des = y_des.cross(z_des).normalized()
    z_des = x_des.cross(y_des).normalized()
    m_palm_des = Matrix((x_des, y_des, z_des)).transposed()
    return m_palm_des @ m_palm_rest.inverted() @ m_wrist_rest


def _measure_wrist_twist_deg(arm_obj: bpy.types.Object, side_suffix: str) -> float:
    """Measure signed longitudinal twist (deg around bone Y-axis) from lowerarm02 to wrist vs rest."""
    la_p = arm_obj.pose.bones[f"lowerarm02.{side_suffix}"]
    wr_p = arm_obj.pose.bones[f"wrist.{side_suffix}"]
    r_rest = (
        arm_obj.data.bones[f"lowerarm02.{side_suffix}"].matrix_local.to_3x3().inverted()
        @ arm_obj.data.bones[f"wrist.{side_suffix}"].matrix_local.to_3x3()
    )
    r_cur = la_p.matrix.to_3x3().inverted() @ wr_p.matrix.to_3x3()
    q = (r_rest.inverted() @ r_cur).to_quaternion()
    q_tw = Quaternion((q.w, 0.0, q.y, 0.0))
    if q_tw.magnitude < 1e-6:
        return 0.0
    q_tw.normalize()
    if q_tw.w < 0.0:
        q_tw = -q_tw
    ang = math.degrees(2.0 * math.acos(min(1.0, q_tw.w)))
    return ang if q_tw.y >= 0.0 else -ang


def _solve_elbow_on_sphere_intersection(
    sh: Vector,
    wr: Vector,
    r_upper: float,
    r_fore: float,
    pole_hint: Vector,
) -> Vector | None:
    """Return the point on ||e - sh|| = r_upper and ||e - wr|| = r_fore closest to pole_hint."""
    axis = wr - sh
    d = axis.length
    if d < 1e-4 or d >= r_upper + r_fore or d <= abs(r_upper - r_fore):
        return None
    u = axis / d
    x = (d * d - r_fore * r_fore + r_upper * r_upper) / (2.0 * d)
    h_sq = r_upper * r_upper - x * x
    if h_sq <= 0.0:
        return sh + u * x
    h = math.sqrt(h_sq)
    center = sh + u * x
    perp = pole_hint - center
    perp = perp - u * perp.dot(u)
    if perp.length < 1e-5:
        ref = Vector((0.0, 0.0, 1.0))
        perp = ref - u * ref.dot(u)
        if perp.length < 1e-5:
            ref = Vector((1.0, 0.0, 0.0))
            perp = ref - u * ref.dot(u)
    return center + perp.normalized() * h


def _untwist_arm_and_wrist(
    arm_obj: bpy.types.Object,
    side_suffix: str,
    prefix: str,
    w_tgt: Vector,
    hand_rot: Matrix,
    max_wrist_twist_deg: float = 55.0,
) -> Matrix:
    """Distribute pronation/supination roll into lowerarm01/02 (and mild upperarm01), never shoulder01."""
    pb_ha = arm_obj.pose.bones[f"{prefix}_hand_ik"]
    pb_ua1 = arm_obj.pose.bones[f"upperarm01.{side_suffix}"]
    pb_la1 = arm_obj.pose.bones[f"lowerarm01.{side_suffix}"]
    pb_la2 = arm_obj.pose.bones[f"lowerarm02.{side_suffix}"]
    for pb_r in (pb_ua1, pb_la1, pb_la2):
        pb_r.rotation_mode = "XYZ"
        pb_r.rotation_euler = (0.0, 0.0, 0.0)
    set_bone_arm_pose(pb_ha, target_head_arm=w_tgt, target_rot_arm_3x3=hand_rot)
    bpy.context.view_layer.update()

    twist_deg = _measure_wrist_twist_deg(arm_obj, side_suffix)
    if abs(twist_deg) > 18.0:
        la2_deg = min(55.0, abs(twist_deg) * 0.48)
        la1_deg = min(45.0, abs(twist_deg) * 0.35)
        ua1_deg = min(22.0, max(0.0, (abs(twist_deg) - 65.0) * 0.35))
        best_sign = 1.0
        best_abs = abs(twist_deg)
        for sign in (1.0, -1.0):
            pb_ua1.rotation_euler = (0.0, math.radians(sign * ua1_deg), 0.0)
            pb_la1.rotation_euler = (0.0, math.radians(sign * la1_deg), 0.0)
            pb_la2.rotation_euler = (0.0, math.radians(sign * la2_deg), 0.0)
            bpy.context.view_layer.update()
            cand_tw = abs(_measure_wrist_twist_deg(arm_obj, side_suffix))
            if cand_tw < best_abs:
                best_abs = cand_tw
                best_sign = sign
        if best_abs < abs(twist_deg):
            pb_ua1.rotation_euler = (0.0, math.radians(best_sign * ua1_deg), 0.0)
            pb_la1.rotation_euler = (0.0, math.radians(best_sign * la1_deg), 0.0)
            pb_la2.rotation_euler = (0.0, math.radians(best_sign * la2_deg), 0.0)
        else:
            pb_ua1.rotation_euler = (0.0, 0.0, 0.0)
            pb_la1.rotation_euler = (0.0, 0.0, 0.0)
            pb_la2.rotation_euler = (0.0, 0.0, 0.0)
        bpy.context.view_layer.update()

        twist_deg = _measure_wrist_twist_deg(arm_obj, side_suffix)
        if abs(twist_deg) > 22.0:
            step = min(25.0, abs(twist_deg) * 0.45)
            cur_la1 = math.degrees(pb_la1.rotation_euler[1])
            cur_la2 = math.degrees(pb_la2.rotation_euler[1])
            best_pair = (cur_la1, cur_la2)
            best_abs = abs(twist_deg)
            for sign in (1.0, -1.0):
                n_la1 = max(-60.0, min(60.0, cur_la1 + sign * step))
                n_la2 = max(-60.0, min(60.0, cur_la2 + sign * step))
                pb_la1.rotation_euler = (0.0, math.radians(n_la1), 0.0)
                pb_la2.rotation_euler = (0.0, math.radians(n_la2), 0.0)
                bpy.context.view_layer.update()
                cand_tw = abs(_measure_wrist_twist_deg(arm_obj, side_suffix))
                if cand_tw < best_abs:
                    best_abs = cand_tw
                    best_pair = (n_la1, n_la2)
            pb_la1.rotation_euler = (0.0, math.radians(best_pair[0]), 0.0)
            pb_la2.rotation_euler = (0.0, math.radians(best_pair[1]), 0.0)
            bpy.context.view_layer.update()

    twist_deg = _measure_wrist_twist_deg(arm_obj, side_suffix)
    if abs(twist_deg) > max_wrist_twist_deg:
        excess_deg = abs(twist_deg) - max_wrist_twist_deg
        wrist_y_axis = Vector(arm_obj.pose.bones[f"wrist.{side_suffix}"].matrix.to_3x3().col[1]).normalized()
        best_hand_rot = hand_rot.copy()
        best_abs = abs(twist_deg)
        for sign in (1.0, -1.0):
            cand_h = Matrix.Rotation(math.radians(sign * excess_deg), 3, wrist_y_axis) @ hand_rot
            set_bone_arm_pose(pb_ha, target_head_arm=w_tgt, target_rot_arm_3x3=cand_h)
            bpy.context.view_layer.update()
            cand_tw = abs(_measure_wrist_twist_deg(arm_obj, side_suffix))
            if cand_tw < best_abs:
                best_abs = cand_tw
                best_hand_rot = cand_h
        hand_rot = best_hand_rot
        set_bone_arm_pose(pb_ha, target_head_arm=w_tgt, target_rot_arm_3x3=hand_rot)
        bpy.context.view_layer.update()
    return hand_rot


def _clamp_yaw_toward(vec_xy: Vector, ref_xy: Vector, max_deg: float) -> Vector:
    v = Vector((vec_xy.x, vec_xy.y, 0.0))
    r = Vector((ref_xy.x, ref_xy.y, 0.0))
    if r.length < 1e-4:
        return v.normalized() if v.length > 1e-4 else Vector((0.0, -1.0, 0.0))
    rn = r.normalized()
    if v.length < 1e-4:
        return rn
    vn = v.normalized()
    ang = math.atan2(rn.x * vn.y - rn.y * vn.x, max(-1.0, min(1.0, rn.dot(vn))))
    max_rad = math.radians(max_deg)
    if abs(ang) <= max_rad:
        return vn
    clamped = math.copysign(max_rad, ang)
    return (Matrix.Rotation(clamped, 3, "Z") @ rn).normalized()


def _clamp_foot_yaw(
    vec_xy: Vector,
    ref_xy: Vector,
    side_suffix: str,
    max_out_deg: float = 32.0,
    max_in_deg: float = 6.0,
) -> Vector:
    """Asymmetric anatomical foot yaw clamp allowing natural turnout while preventing pigeon-toe crossing."""
    v = Vector((vec_xy.x, vec_xy.y, 0.0))
    r = Vector((ref_xy.x, ref_xy.y, 0.0))
    if r.length < 1e-4:
        return v.normalized() if v.length > 1e-4 else Vector((0.0, -1.0, 0.0))
    rn = r.normalized()
    if v.length < 1e-4:
        return rn
    vn = v.normalized()
    ang = math.atan2(rn.x * vn.y - rn.y * vn.x, max(-1.0, min(1.0, rn.dot(vn))))
    lo = math.radians(-max_in_deg if side_suffix == "L" else -max_out_deg)
    hi = math.radians(max_out_deg if side_suffix == "L" else max_in_deg)
    clamped = max(lo, min(hi, ang))
    return (Matrix.Rotation(clamped, 3, "Z") @ rn).normalized()


def _foot_wants_heel_lift(
    side_name: str,
    ankle_pos: Vector,
    other_ankle_pos: Vector,
    toe_pos: Vector,
    pelvis_pos: Vector,
    pelvis_fwd_h: Vector,
    min_ankle_z: float,
    ext: dict[str, Any],
) -> bool:
    foot_hints = (ext.get("hand_hints") or {}).get("foot_hints") or {}
    hl_map = foot_hints.get("heel_lift") or {}
    is_trailing = (
        (ankle_pos - pelvis_pos).dot(pelvis_fwd_h) < -0.14
        and (other_ankle_pos - ankle_pos).dot(pelvis_fwd_h) > 0.18
    )
    other_is_trailing = (
        (other_ankle_pos - pelvis_pos).dot(pelvis_fwd_h) < -0.14
        and (ankle_pos - other_ankle_pos).dot(pelvis_fwd_h) > 0.18
    )
    any_hint = bool(hl_map.get("left")) or bool(hl_map.get("right")) or bool(foot_hints.get("auto_back_heel_lift"))
    wants_hint = (
        (bool(hl_map.get(side_name)) and (is_trailing or not other_is_trailing))
        or (any_hint and is_trailing)
    )
    geom_lift = is_trailing and (ankle_pos.z - min_ankle_z) > 0.035 and (ankle_pos.z - toe_pos.z) > 0.095
    return bool(wants_hint or geom_lift)


def _compute_foot_rot_arm(
    arm_obj: bpy.types.Object,
    side_suffix: str,
    ankle_pos: Vector,
    other_ankle_pos: Vector,
    toe_pos: Vector,
    knee_pos: Vector,
    pelvis_pos: Vector,
    pelvis_fwd: Vector,
    base_posture: str,
    min_ankle_z: float,
    ext: dict[str, Any],
) -> Matrix:
    """Compute 3-axis orthonormal armature-space rotation for left/right_foot_ik.

    In MPFB2 standing rest pose, foot sole normal faces -Z (col[2] of foot.{side}.matrix_local)
    and foot forward axis runs along -Y.
    """
    side_name = "left" if side_suffix == "L" else "right"
    ik_name = f"{side_name}_foot_ik"
    rest_ik_mat = arm_obj.data.bones[ik_name].matrix_local.to_3x3()
    rest_foot = arm_obj.data.bones[f"foot.{side_suffix}"].tail_local - arm_obj.data.bones[f"foot.{side_suffix}"].head_local
    y_rest_h = Vector((rest_foot.x, rest_foot.y, 0.0))
    y_rest_h = y_rest_h.normalized() if y_rest_h.length > 1e-4 else Vector((0.0, -1.0, 0.0))
    z_sole_rest = Vector((0.0, 0.0, -1.0))
    x_rest = y_rest_h.cross(z_sole_rest).normalized()
    m_foot_rest = Matrix((x_rest, y_rest_h, z_sole_rest)).transposed()

    pelvis_fwd_h = Vector((pelvis_fwd.x, pelvis_fwd.y, 0.0))
    pelvis_fwd_h = pelvis_fwd_h.normalized() if pelvis_fwd_h.length > 1e-4 else Vector((0.0, -1.0, 0.0))
    foot_vec = toe_pos - ankle_pos
    shin_xy = Vector((ankle_pos.x - knee_pos.x, ankle_pos.y - knee_pos.y, 0.0))
    shin_drop_z = knee_pos.z - ankle_pos.z

    def _build_from_yz(y_des: Vector, z_sole_hint: Vector) -> Matrix:
        yn = y_des.normalized()
        zp = z_sole_hint - yn * z_sole_hint.dot(yn)
        if zp.length < 1e-4:
            zp = Vector((0.0, 0.0, -1.0)) - yn * (-yn.z)
        if zp.length < 1e-4:
            return rest_ik_mat.copy()
        zn = zp.normalized()
        xn = yn.cross(zn).normalized()
        zn = xn.cross(yn).normalized()
        m_des = Matrix((xn, yn, zn)).transposed()
        return (m_des @ m_foot_rest.inverted()) @ rest_ik_mat

    desc_l = str(ext.get("description", "")).lower()
    # 1. Kneeling horizontal shin: tucked toes (sprinter crouch) or instep flat on floor.
    if base_posture == "kneeling" and shin_drop_z <= 0.12 and shin_xy.length > 0.24:
        toes_tucked = ("toes tucked" in desc_l) or (shin_drop_z < -0.04 and (ankle_pos.z - toe_pos.z) > 0.08)
        if toes_tucked:
            y_des = (0.35 * pelvis_fwd_h + 0.94 * Vector((0.0, 0.0, -1.0))).normalized()
            return _build_from_yz(y_des, -pelvis_fwd_h)
        shin_h = shin_xy.normalized()
        y_des = (0.96 * shin_h + 0.04 * Vector((0.0, 0.0, -1.0))).normalized()
        return _build_from_yz(y_des, Vector((0.0, 0.0, 1.0)))

    # 2. Trailing heel-lifted foot (e.g. pushing a cart / walking push-off).
    if base_posture != "lying" and shin_drop_z > 0.12 and _foot_wants_heel_lift(
        side_name, ankle_pos, other_ankle_pos, toe_pos, pelvis_pos, pelvis_fwd_h, min_ankle_z, ext
    ):
        y_h = _clamp_foot_yaw(foot_vec, pelvis_fwd_h, side_suffix, max_out_deg=30.0, max_in_deg=6.0)
        pitch_rad = math.radians(32.0)
        y_des = (math.cos(pitch_rad) * y_h + math.sin(pitch_rad) * Vector((0.0, 0.0, -1.0))).normalized()
        x_h = y_h.cross(Vector((0.0, 0.0, -1.0))).normalized()
        z_sole_des = x_h.cross(y_des).normalized()
        return _build_from_yz(y_des, z_sole_des)

    # 2b. Lifted toe-touch foot (e.g. standing_weight_on_one_leg: only toes touch the ground).
    if (
        base_posture == "standing"
        and "toes touch the ground" in desc_l
        and shin_drop_z > 0.12
        and (ankle_pos.z - min_ankle_z) > 0.025
    ):
        y_h = _clamp_foot_yaw(foot_vec, pelvis_fwd_h, side_suffix, max_out_deg=32.0, max_in_deg=6.0)
        pitch_rad = math.radians(26.0)
        y_des = (math.cos(pitch_rad) * y_h + math.sin(pitch_rad) * Vector((0.0, 0.0, -1.0))).normalized()
        x_h = y_h.cross(Vector((0.0, 0.0, -1.0))).normalized()
        z_sole_des = x_h.cross(y_des).normalized()
        return _build_from_yz(y_des, z_sole_des)

    # 3. Planted flat foot (standing, sitting, AND half-kneeling/squat front foot).
    if base_posture != "lying" and shin_drop_z > 0.12 and (ankle_pos.z - min_ankle_z) < 0.14:
        y_h = _clamp_foot_yaw(foot_vec, pelvis_fwd_h, side_suffix, max_out_deg=32.0, max_in_deg=6.0)
        return _build_from_yz(y_h, Vector((0.0, 0.0, -1.0)))

    # 3b. Crossed sitting ankle resting on opposite knee: align foot along lower leg, sole facing down-and-back.
    if base_posture == "sitting" and shin_drop_z <= 0.14 and shin_xy.length > 0.24 and (ankle_pos.z - min_ankle_z) > 0.20:
        shin_dir = (ankle_pos - knee_pos).normalized()
        fv = foot_vec.normalized() if foot_vec.length > 0.02 else shin_dir
        y_des = (0.72 * shin_dir + 0.28 * fv).normalized()
        z_sole_hint = (-0.35 * pelvis_fwd_h + 0.94 * Vector((0.0, 0.0, -1.0))).normalized()
        return _build_from_yz(y_des, z_sole_hint)

    # 4. Lying / airborne / crossed foot fallback anchored to shin direction.
    if base_posture == "lying":
        shin_dir = ankle_pos - knee_pos
        shin_dir = shin_dir.normalized() if shin_dir.length > 0.05 else Vector((0.0, -1.0, 0.0))
        if abs(ankle_pos.z - knee_pos.z) < 0.18:
            if any(k in desc_l for k in ("on its back", "facing upward", "facing straight up")):
                y_des = (0.85 * Vector((0.0, 0.0, 1.0)) + 0.52 * shin_dir).normalized()
                return _build_from_yz(y_des, shin_dir)
            if ("on its stomach" in desc_l) or ("prone" in desc_l):
                return _build_from_yz(shin_dir, Vector((0.0, 0.0, 1.0)))
    if foot_vec.length < 0.02:
        return rest_ik_mat.copy()
    shin_up = knee_pos - ankle_pos
    sole_hint = -shin_up.normalized() if shin_up.length > 0.05 else Vector((0.0, 0.0, -1.0))
    return _build_from_yz(foot_vec.normalized(), sole_hint)


def _arm_clearance_samples(arm_obj: bpy.types.Object, side: str) -> list[tuple[Vector, float, str]]:
    """Return sample points `(pos_arm, t_along_arm, kind)` along forearm + hand."""
    el = arm_obj.pose.bones[f"upperarm02.{side}"].tail.copy()
    wr = arm_obj.pose.bones[f"wrist.{side}"].head.copy()
    samples: list[tuple[Vector, float, str]] = []
    for t in (0.0, 0.25, 0.50, 0.75, 1.0):
        samples.append((el.lerp(wr, t), t, "forearm"))
    for bn in (f"metacarpal3.{side}", f"finger2-3.{side}", f"finger5-3.{side}"):
        pb = arm_obj.pose.bones.get(bn)
        if pb is not None:
            samples.append((pb.tail.copy(), 1.0, "hand"))
    return samples


def _measure_penetration_and_wrist_bend(
    arm_obj: bpy.types.Object,
    bvh_body: BVHTree | None,
    bvh_head: BVHTree | None,
    chest_frame: Matrix,
) -> dict[str, Any]:
    """Measure deepest arm/hand interior penetration and max wrist bend angle."""
    axes = (
        Vector(chest_frame.col[0]).normalized(),
        -Vector(chest_frame.col[1]).normalized(),
        Vector(chest_frame.col[2]).normalized(),
    )
    max_pen = 0.0
    pen_count = 0
    for side in ("L", "R"):
        for pt, _t, _kind in _arm_clearance_samples(arm_obj, side):
            for bvh in (bvh_body, bvh_head):
                if bvh is None:
                    continue
                loc, _norm, _idx, dist = bvh.find_nearest(pt)
                if loc is None:
                    continue
                if _is_inside_bvh(bvh, pt, axes):
                    depth = float(dist)
                    max_pen = max(max_pen, depth)
                    if depth > 0.005:
                        pen_count += 1
                    break

    max_bend_deg = 0.0
    max_twist_deg = 0.0
    for side in ("L", "R"):
        f_vec = arm_obj.pose.bones[f"wrist.{side}"].head - arm_obj.pose.bones[f"upperarm02.{side}"].tail
        h_vec = arm_obj.pose.bones[f"metacarpal3.{side}"].tail - arm_obj.pose.bones[f"wrist.{side}"].head
        if f_vec.length > 1e-4 and h_vec.length > 1e-4:
            ang = math.degrees(f_vec.normalized().angle(h_vec.normalized(), 0.0))
            max_bend_deg = max(max_bend_deg, ang)
        max_twist_deg = max(max_twist_deg, abs(_measure_wrist_twist_deg(arm_obj, side)))

    return {
        "max_penetration_m": round(float(max_pen), 5),
        "penetrating_samples": int(pen_count),
        "max_wrist_bend_deg": round(float(max_bend_deg), 2),
        "max_wrist_twist_deg": round(float(max_twist_deg), 2),
    }


def _measure_mesh_verts_arm(mesh_obj: bpy.types.Object) -> list[Vector]:
    deps = bpy.context.evaluated_depsgraph_get()
    eval_obj = mesh_obj.evaluated_get(deps)
    me = eval_obj.to_mesh()
    try:
        return [v.co.copy() for v in me.vertices]
    finally:
        eval_obj.to_mesh_clear()


def _solve_pose(
    arm_obj: bpy.types.Object,
    mesh_obj: bpy.types.Object,
    ext: dict[str, Any],
    rig_profile: dict[str, Any],
    poly_groups: tuple[list[int], list[int]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    layer = ext["layer"]
    base_posture = ext["base_posture"]
    is_upper = layer == "upper_body"
    J = {k: Vector(v) for k, v in ext["joints_3d"].items()}
    neutral_pelvis = Vector(rig_profile["neutral_pose_joints"]["pelvis"])
    seg = rig_profile["segments"]

    reset_mpfb_pose(arm_obj, layer="full_body")
    configure_mpfb_ik_mode(arm_obj, decoupled=True)
    bpy.context.view_layer.update()

    # 1. Pelvis / root (full_body only) — subtract neutral rig's resting torso tilt
    # so neutral stance maps to root.rot_xyz == (0, 0, 0) with zero double-counted spine curve.
    nj = rig_profile["neutral_pose_joints"]
    nj_pelvis = Vector(nj["pelvis"])
    nj_sh_mid = 0.5 * (Vector(nj["l_shoulder"]) + Vector(nj["r_shoulder"]))
    nj_head_up = Vector(nj["head"]) - Vector(nj["head_base"])
    nj_l_ear = nj_head_up * 0.0 + Vector((1.0, 0.0, 0.0))
    R_torso_rest = _anat_frame(Vector(nj["l_shoulder"]) - Vector(nj["r_shoulder"]), nj_sh_mid - nj_pelvis)
    R_head_rest = _anat_frame(nj_l_ear, nj_head_up)

    sh_mid = 0.5 * (J["l_shoulder"] + J["r_shoulder"])
    desc_l = ext["description"].lower()
    is_flat_supine = base_posture == "lying" and (
        ("flat" in ext["pose_id"])
        or ("flat on its back" in desc_l)
        or ("whole body pressed to the ground" in desc_l)
    )
    is_back_flat_supine = (
        base_posture == "lying"
        and not is_flat_supine
        and any(k in desc_l for k in ("head and upper back on the ground", "torso lies flat along the ground", "shoulders flat on the ground"))
    )
    sup_up = Vector((sh_mid.x - J["pelvis"].x, sh_mid.y - J["pelvis"].y, 0.0))
    if is_flat_supine and sup_up.length > 1e-4:
        sup_up = sup_up.normalized()
        sup_left = Vector((sup_up.y, -sup_up.x, 0.0)).normalized()
        flat_z = float(J["pelvis"].z)
        for jk in ("pelvis", "l_hip", "r_hip", "spine_mid", "chest", "neck", "head_base"):
            if jk in J:
                J[jk].z = flat_z
        for jk in ("head", "l_shoulder", "r_shoulder"):
            if jk in J:
                J[jk].z = flat_z + 0.01
        for jk in ("l_knee", "r_knee"):
            if jk in J:
                J[jk].z = flat_z - 0.02
        for jk in ("l_ankle", "r_ankle"):
            if jk in J:
                J[jk].z = flat_z - 0.04
        for jk in ("l_toe", "r_toe"):
            if jk in J:
                J[jk].z = flat_z + 0.08
        if "behind the back of the head" in desc_l:
            for jk in ("l_elbow", "r_elbow"):
                if jk in J:
                    J[jk].z = flat_z - 0.02
            for jk in ("l_wrist", "r_wrist"):
                if jk in J:
                    J[jk].z = flat_z - 0.03
        elif "on the stomach" not in desc_l:
            for jk in ("l_elbow", "r_elbow", "l_wrist", "r_wrist", "l_hand_tip", "r_hand_tip"):
                if jk in J:
                    J[jk].z = flat_z - 0.03
        sh_mid = 0.5 * (J["l_shoulder"] + J["r_shoulder"])
    else:
        is_flat_supine = False

    if is_back_flat_supine:
        flat_z = float(J["pelvis"].z)
        for jk in ("spine_mid", "chest", "neck", "head_base", "l_shoulder", "r_shoulder"):
            if jk in J:
                J[jk].z = flat_z
        if "head" in J:
            J["head"].z = flat_z + 0.01
        if "nose" in J:
            J["nose"].z = flat_z + 0.10
        if "arms rest out to the sides" in desc_l:
            for s in ("l", "r"):
                if f"{s}_elbow" in J and f"{s}_wrist" in J and f"{s}_shoulder" in J:
                    J[f"{s}_elbow"].z = flat_z - 0.02
                    J[f"{s}_wrist"].z = flat_z - 0.02
                    sh_p = J[f"{s}_shoulder"]
                    wr_p = J[f"{s}_wrist"]
                    el_p = J[f"{s}_elbow"]
                    t_dir = sh_mid - J["pelvis"]
                    t_h = Vector((t_dir.x, t_dir.y, 0.0))
                    if t_h.length > 1e-4 and (el_p - sh_p).dot(t_h.normalized()) > 0.06:
                        J[f"{s}_elbow"] = sh_p.lerp(wr_p, 0.52)
        sh_mid = 0.5 * (J["l_shoulder"] + J["r_shoulder"])

    if base_posture == "lying" and not is_flat_supine and any(
        k in desc_l for k in (
            "legs extend straight ahead along the ground",
            "legs extend straight behind, flat on the ground",
            "legs are extended straight behind, flat on the ground",
        )
    ):
        leg_z = float(J["pelvis"].z) - 0.02
        is_prone_legs = "behind" in desc_l
        for s in ("l", "r"):
            if f"{s}_knee" in J:
                J[f"{s}_knee"].z = leg_z
            if f"{s}_ankle" in J:
                J[f"{s}_ankle"].z = leg_z
            if f"{s}_toe" in J:
                J[f"{s}_toe"].z = leg_z - 0.01 if is_prone_legs else leg_z + 0.09
        if is_prone_legs:
            t_fwd_h = Vector((sh_mid.x - J["pelvis"].x, sh_mid.y - J["pelvis"].y, 0.0))
            if t_fwd_h.length > 0.10:
                t_fwd_h.normalize()
                for s in ("l", "r"):
                    hip_p = J[f"{s}_hip"]
                    if f"{s}_knee" in J and (J[f"{s}_knee"] - J["pelvis"]).dot(t_fwd_h) > -0.18:
                        k_p = hip_p - t_fwd_h * seg["thigh_len"]
                        k_p.z = leg_z
                        a_p = k_p - t_fwd_h * seg["shin_len"]
                        a_p.z = leg_z
                        t_p = a_p - t_fwd_h * seg["foot_len"]
                        t_p.z = leg_z - 0.01
                        J[f"{s}_knee"] = k_p
                        J[f"{s}_ankle"] = a_p
                        J[f"{s}_toe"] = t_p

    if base_posture == "lying" and "on its stomach" in desc_l and "knees are bent" in desc_l:
        floor_z = float(J["pelvis"].z) - 0.02
        for s in ("l", "r"):
            if f"{s}_knee" in J:
                dz_k = floor_z - float(J[f"{s}_knee"].z)
                J[f"{s}_knee"].z = floor_z
                for jk in (f"{s}_ankle", f"{s}_toe"):
                    if jk in J:
                        J[jk].z += dz_k

    if base_posture == "lying" and "on its right side" in desc_l:
        pz = float(J["pelvis"].z)
        for jk, off in (("spine_mid", 0.01), ("chest", 0.02), ("neck", 0.03), ("head_base", 0.04), ("r_shoulder", -0.02)):
            if jk in J:
                J[jk].z = pz + off
        if "l_shoulder" in J:
            J["l_shoulder"].z = min(float(J["l_shoulder"].z), pz + 0.20)
        sh_mid = 0.5 * (J["l_shoulder"] + J["r_shoulder"])

    if base_posture == "standing" and "forming a t shape" in desc_l:
        py = float(J["pelvis"].y)
        px = float(J["pelvis"].x)
        hip_hw = max(0.08, 0.5 * abs(float(J["l_hip"].x - J["r_hip"].x)))
        J["l_hip"].x, J["l_hip"].y = px + hip_hw, py
        J["r_hip"].x, J["r_hip"].y = px - hip_hw, py
        sh_hw = max(0.14, 0.5 * abs(float(J["l_shoulder"].x - J["r_shoulder"].x)))
        sh_z = 0.5 * float(J["l_shoulder"].z + J["r_shoulder"].z)
        J["l_shoulder"].x, J["l_shoulder"].y, J["l_shoulder"].z = px + sh_hw, py, sh_z
        J["r_shoulder"].x, J["r_shoulder"].y, J["r_shoulder"].z = px - sh_hw, py, sh_z
        for s, sgn in (("l", 1.0), ("r", -1.0)):
            sh_p = J[f"{s}_shoulder"]
            J[f"{s}_elbow"] = Vector((sh_p.x + sgn * seg["upperarm_len"], py, float(J[f"{s}_elbow"].z)))
            J[f"{s}_wrist"] = Vector((sh_p.x + sgn * (seg["upperarm_len"] + seg["forearm_len"]), py, float(J[f"{s}_wrist"].z)))
            J[f"{s}_hand_tip"] = Vector((sh_p.x + sgn * (seg["upperarm_len"] + seg["forearm_len"] + seg["hand_len"]), py, float(J[f"{s}_hand_tip"].z)))
        for jk in ("spine_mid", "chest", "neck", "head_base", "head"):
            if jk in J:
                J[jk].y = py
        sh_mid = 0.5 * (J["l_shoulder"] + J["r_shoulder"])

    if base_posture == "standing" and "hands_behind_head" in ext["pose_id"]:
        px = float(J["pelvis"].x)
        for lk, rk in (("l_shoulder", "r_shoulder"), ("l_elbow", "r_elbow"), ("l_wrist", "r_wrist"), ("l_hand_tip", "r_hand_tip")):
            avg_z = 0.5 * (float(J[lk].z) + float(J[rk].z))
            avg_y = max(float(J[lk].y), float(J[rk].y)) if "wrist" in lk else 0.5 * (float(J[lk].y) + float(J[rk].y))
            half_x = 0.5 * abs(float(J[lk].x) - float(J[rk].x))
            if "hand_tip" in lk:
                J[lk] = Vector((px - 0.015, avg_y, avg_z))
                J[rk] = Vector((px + 0.015, avg_y, avg_z))
            else:
                J[lk] = Vector((px + half_x, avg_y, avg_z))
                J[rk] = Vector((px - half_x, avg_y, avg_z))
        sh_mid = 0.5 * (J["l_shoulder"] + J["r_shoulder"])

    if ext["pose_id"] == "standing_neutral_stance":
        px, py = float(J["pelvis"].x), float(J["pelvis"].y)
        dy_corr = (py + 0.0135) - float(sh_mid.y)
        hip_hw = 0.5 * abs(float(J["l_hip"].x - J["r_hip"].x))
        J["l_hip"].x, J["l_hip"].y = px + hip_hw, py
        J["r_hip"].x, J["r_hip"].y = px - hip_hw, py
        sh_hw = 0.5 * abs(float(J["l_shoulder"].x - J["r_shoulder"].x))
        sh_z = 0.5 * float(J["l_shoulder"].z + J["r_shoulder"].z)
        J["l_shoulder"] = Vector((px + sh_hw, py + 0.0135, sh_z))
        J["r_shoulder"] = Vector((px - sh_hw, py + 0.0135, sh_z))
        J["spine_mid"].y = py + 0.004
        J["chest"].y = py + 0.010
        for jk in ("l_elbow", "r_elbow", "l_wrist", "r_wrist", "l_hand_tip", "r_hand_tip"):
            if jk in J:
                J[jk].y += 0.65 * dy_corr
        sh_mid = 0.5 * (J["l_shoulder"] + J["r_shoulder"])

    if ext["pose_id"] == "standing_one_hand_on_hip":
        py = float(J["pelvis"].y)
        dy_corr = (py + 0.0135) - float(sh_mid.y)
        if dy_corr > 0.02:
            for jk in ("spine_mid", "chest", "neck", "l_shoulder", "r_shoulder", "head_base", "head", "nose", "l_ear", "r_ear"):
                if jk in J:
                    J[jk].y += dy_corr
            for jk in ("l_elbow", "r_elbow", "l_wrist", "r_wrist", "l_hand_tip", "r_hand_tip"):
                if jk in J:
                    J[jk].y += 0.55 * dy_corr
            sh_y_avg = 0.5 * (float(J["l_shoulder"].y) + float(J["r_shoulder"].y))
            J["l_shoulder"].y = 0.5 * float(J["l_shoulder"].y) + 0.5 * sh_y_avg
            J["r_shoulder"].y = 0.5 * float(J["r_shoulder"].y) + 0.5 * sh_y_avg
            sh_mid = 0.5 * (J["l_shoulder"] + J["r_shoulder"])

    if ext["pose_id"] == "standing_on_tiptoes":
        px, py = float(J["pelvis"].x), float(J["pelvis"].y)
        sh_hw = 0.5 * abs(float(J["l_shoulder"].x - J["r_shoulder"].x))
        sh_z = 0.5 * (float(J["l_shoulder"].z) + float(J["r_shoulder"].z))
        J["l_shoulder"] = Vector((px + sh_hw, py + 0.010, sh_z))
        J["r_shoulder"] = Vector((px - sh_hw, py + 0.010, sh_z))
        el_hw = 0.5 * abs(float(J["l_elbow"].x - J["r_elbow"].x))
        el_z = 0.5 * (float(J["l_elbow"].z) + float(J["r_elbow"].z))
        J["l_elbow"] = Vector((px + el_hw, py + 0.032, el_z))
        J["r_elbow"] = Vector((px - el_hw, py + 0.032, el_z))
        wr_hw = 0.5 * abs(float(J["l_wrist"].x - J["r_wrist"].x))
        wr_z = 0.5 * (float(J["l_wrist"].z) + float(J["r_wrist"].z))
        J["l_wrist"] = Vector((px + wr_hw, py - 0.015, wr_z))
        J["r_wrist"] = Vector((px - wr_hw, py - 0.015, wr_z))
        ht_hw = 0.5 * abs(float(J["l_hand_tip"].x - J["r_hand_tip"].x))
        ht_z = 0.5 * (float(J["l_hand_tip"].z) + float(J["r_hand_tip"].z))
        J["l_hand_tip"] = Vector((px + ht_hw, py - 0.022, ht_z))
        J["r_hand_tip"] = Vector((px - ht_hw, py - 0.022, ht_z))
        sh_mid = 0.5 * (J["l_shoulder"] + J["r_shoulder"])

    if ext["pose_id"] == "standing_walking_toward_camera":
        px, py = float(J["pelvis"].x), float(J["pelvis"].y)
        hip_hw = 0.5 * abs(float(J["l_hip"].x - J["r_hip"].x))
        hip_z_avg = 0.5 * (float(J["l_hip"].z) + float(J["r_hip"].z))
        J["l_hip"] = Vector((px + hip_hw, py, hip_z_avg + 0.008))
        J["r_hip"] = Vector((px - hip_hw, py, hip_z_avg - 0.008))
        sh_hw = 0.5 * abs(float(J["l_shoulder"].x - J["r_shoulder"].x))
        sh_z_avg = 0.5 * (float(J["l_shoulder"].z) + float(J["r_shoulder"].z))
        J["l_shoulder"] = Vector((px + sh_hw, py - 0.010, sh_z_avg))
        J["r_shoulder"] = Vector((px - sh_hw, py + 0.010, sh_z_avg))
        J["spine_mid"].y = py + 0.002
        J["chest"].y = py + 0.004
        sh_mid = 0.5 * (J["l_shoulder"] + J["r_shoulder"])

    if "flexing_biceps" in ext["pose_id"]:
        sh_y = 0.5 * (float(J["l_shoulder"].y) + float(J["r_shoulder"].y))
        sh_z = 0.5 * (float(J["l_shoulder"].z) + float(J["r_shoulder"].z))
        sh_hw = 0.5 * abs(float(J["l_shoulder"].x - J["r_shoulder"].x))
        J["l_shoulder"] = Vector((+sh_hw, sh_y, sh_z))
        J["r_shoulder"] = Vector((-sh_hw, sh_y, sh_z))
        el_x = abs(float(J["l_elbow"].x))
        el_y = sh_y - 0.015
        el_z = float(J["l_elbow"].z)
        wr_x = abs(float(J["l_wrist"].x))
        wr_y = sh_y - 0.020
        wr_z = float(J["l_wrist"].z)
        ht_x = abs(float(J["l_hand_tip"].x))
        ht_y = sh_y - 0.035
        ht_z = float(J["l_hand_tip"].z)
        J["l_elbow"], J["r_elbow"] = Vector((+el_x, el_y, el_z)), Vector((-el_x, el_y, el_z))
        J["l_wrist"], J["r_wrist"] = Vector((+wr_x, wr_y, wr_z)), Vector((-wr_x, wr_y, wr_z))
        J["l_hand_tip"], J["r_hand_tip"] = Vector((+ht_x, ht_y, ht_z)), Vector((-ht_x, ht_y, ht_z))
        sh_mid = 0.5 * (J["l_shoulder"] + J["r_shoulder"])

    if ext["pose_id"] == "standing_pointing_to_the_side":
        sh_y = 0.5 * (float(J["l_shoulder"].y) + float(J["r_shoulder"].y))
        J["l_shoulder"].y = sh_y
        J["r_shoulder"].y = sh_y
        r_sh = J["r_shoulder"]
        sh_z = float(r_sh.z)
        J["r_elbow"] = Vector((r_sh.x - seg["upperarm_len"], sh_y, sh_z + 0.005))
        J["r_wrist"] = Vector((r_sh.x - (seg["upperarm_len"] + seg["forearm_len"]), sh_y, sh_z + 0.010))
        J["r_hand_tip"] = Vector((r_sh.x - (seg["upperarm_len"] + seg["forearm_len"] + seg["hand_len"]), sh_y, sh_z + 0.010))
        sh_mid = 0.5 * (J["l_shoulder"] + J["r_shoulder"])

    if ext["pose_id"] == "upper_heart_arms_overhead":
        sh_y = 0.5 * (float(J["l_shoulder"].y) + float(J["r_shoulder"].y))
        sh_z = 0.5 * (float(J["l_shoulder"].z) + float(J["r_shoulder"].z))
        sh_hw = 0.5 * abs(float(J["l_shoulder"].x - J["r_shoulder"].x))
        J["l_shoulder"] = Vector((+sh_hw, sh_y, sh_z))
        J["r_shoulder"] = Vector((-sh_hw, sh_y, sh_z))
        J["l_elbow"], J["r_elbow"] = Vector((+0.295, sh_y - 0.010, 1.545)), Vector((-0.295, sh_y - 0.010, 1.545))
        J["l_wrist"], J["r_wrist"] = Vector((+0.112, sh_y - 0.010, 1.755)), Vector((-0.112, sh_y - 0.010, 1.755))
        J["l_hand_tip"], J["r_hand_tip"] = Vector((+0.006, sh_y - 0.010, 1.685)), Vector((-0.006, sh_y - 0.010, 1.685))
        sh_mid = 0.5 * (J["l_shoulder"] + J["r_shoulder"])

    if ext["pose_id"] == "upper_ok_sign":
        sh_y = 0.5 * (float(J["l_shoulder"].y) + float(J["r_shoulder"].y))
        sh_z = 0.5 * (float(J["l_shoulder"].z) + float(J["r_shoulder"].z))
        sh_hw = 0.5 * abs(float(J["l_shoulder"].x - J["r_shoulder"].x))
        J["l_shoulder"] = Vector((+sh_hw, sh_y, sh_z))
        J["r_shoulder"] = Vector((-sh_hw, sh_y, sh_z))
        J["r_elbow"] = Vector((-0.255, sh_y - 0.025, 1.155))
        J["r_wrist"] = Vector((-0.255, sh_y - 0.070, 1.390))
        J["r_hand_tip"] = Vector((-0.255, sh_y - 0.070, 1.490))
        sh_mid = 0.5 * (J["l_shoulder"] + J["r_shoulder"])

    if ext["pose_id"] == "upper_pointing_at_camera_half_body":
        sh_y = 0.5 * (float(J["l_shoulder"].y) + float(J["r_shoulder"].y))
        sh_z = 0.5 * (float(J["l_shoulder"].z) + float(J["r_shoulder"].z))
        sh_hw = 0.5 * abs(float(J["l_shoulder"].x - J["r_shoulder"].x))
        J["l_shoulder"] = Vector((+sh_hw, sh_y, sh_z))
        J["r_shoulder"] = Vector((-sh_hw, sh_y, sh_z))
        r_sh = J["r_shoulder"]
        J["r_elbow"] = Vector((r_sh.x, sh_y - seg["upperarm_len"], sh_z))
        J["r_wrist"] = Vector((r_sh.x, sh_y - (seg["upperarm_len"] + seg["forearm_len"]), sh_z))
        J["r_hand_tip"] = Vector((r_sh.x, sh_y - (seg["upperarm_len"] + seg["forearm_len"] + seg["hand_len"]), sh_z))
        sh_mid = 0.5 * (J["l_shoulder"] + J["r_shoulder"])

    if ext["pose_id"] == "upper_thumbs_up_half_body":
        sh_y = 0.5 * (float(J["l_shoulder"].y) + float(J["r_shoulder"].y))
        sh_z = 0.5 * (float(J["l_shoulder"].z) + float(J["r_shoulder"].z))
        sh_hw = 0.5 * abs(float(J["l_shoulder"].x - J["r_shoulder"].x))
        J["l_shoulder"] = Vector((+sh_hw, sh_y, sh_z))
        J["r_shoulder"] = Vector((-sh_hw, sh_y, sh_z))
        J["r_elbow"] = Vector((-0.235, sh_y - 0.025, 1.135))
        J["r_wrist"] = Vector((-0.235, sh_y - 0.250, 1.135))
        J["r_hand_tip"] = Vector((-0.235, sh_y - 0.350, 1.120))
        sh_mid = 0.5 * (J["l_shoulder"] + J["r_shoulder"])

    hip_left = J["l_hip"] - J["r_hip"]
    sh_left = J["l_shoulder"] - J["r_shoulder"]
    torso_up_tgt = sh_mid - J["pelvis"]
    is_hugging_shins = ("hugging_shins" in ext["pose_id"]) or ("chin rests on top of the knees" in desc_l)
    is_forward_fold = (
        not is_upper
        and not is_flat_supine
        and not is_hugging_shins
        and (
            ("folded_forward" in ext["pose_id"])
            or ("folds the torso forward" in desc_l)
            or (base_posture == "kneeling" and torso_up_tgt.length > 1e-4 and torso_up_tgt.normalized().z < 0.25)
        )
    )
    if is_upper:
        R_pelvis = Matrix.Identity(3)
        if ext["pose_id"] == "upper_chin_on_crossed_arms":
            lean_rad = math.radians(34.0)
            R_chest_abs = _anat_frame(
                Vector((1.0, 0.0, 0.0)),
                Vector((0.0, -math.sin(lean_rad), math.cos(lean_rad))),
                fallback=R_torso_rest,
            )
        else:
            R_chest_abs = _anat_frame(sh_left, torso_up_tgt, fallback=R_torso_rest)
    elif is_flat_supine:
        R_pelvis_abs = _anat_frame(sup_left, sup_up)
        R_pelvis = R_pelvis_abs @ R_torso_rest.inverted()
        R_chest_abs = R_pelvis_abs.copy()
        pb_root = arm_obj.pose.bones["root"]
        rest_offset = pb_root.bone.head_local - neutral_pelvis
        root_head_target = J["pelvis"] + R_pelvis @ rest_offset
        set_bone_arm_pose(
            pb_root,
            target_head_arm=root_head_target,
            target_rot_arm_3x3=R_pelvis @ pb_root.bone.matrix_local.to_3x3(),
        )
        bpy.context.view_layer.update()
    else:
        pelvis_to_spmid = J["spine_mid"] - J["pelvis"]
        spmid_to_sh = sh_mid - J["spine_mid"]
        hip_left_use = hip_left.copy()
        sh_left_use = sh_left.copy()
        if is_forward_fold:
            hip_left_use.z = 0.0
            sh_left_use.z = 0.0
            torso_h = Vector((torso_up_tgt.x, torso_up_tgt.y, 0.0))
            if torso_h.length > 0.10:
                torso_h.normalize()
            else:
                torso_h = Vector((0.0, -1.0, 0.0))
            pelvis_up = (0.72 * torso_h + 0.28 * Vector((0.0, 0.0, 1.0))).normalized()
            chest_up = (0.95 * torso_h + 0.05 * Vector((0.0, 0.0, -1.0))).normalized()
        elif is_hugging_shins:
            pelvis_up = (0.85 * Vector((0.0, 0.0, 1.0)) + 0.15 * torso_up_tgt.normalized()).normalized()
            chest_up = (0.55 * Vector((0.0, 0.0, 1.0)) + 0.45 * torso_up_tgt.normalized()).normalized()
        else:
            pelvis_up = (
                (0.65 * pelvis_to_spmid.normalized() + 0.35 * torso_up_tgt.normalized()).normalized()
                if pelvis_to_spmid.length > 0.08
                else torso_up_tgt
            )
            chest_up = (
                (0.65 * spmid_to_sh.normalized() + 0.35 * torso_up_tgt.normalized()).normalized()
                if spmid_to_sh.length > 0.12
                else torso_up_tgt
            )
        R_pelvis_abs = _anat_frame(hip_left_use, pelvis_up, fallback=R_torso_rest)
        R_pelvis = R_pelvis_abs @ R_torso_rest.inverted()
        if is_back_flat_supine:
            sh_left_flat = Vector((sh_left_use.x, sh_left_use.y, 0.0))
            torso_up_flat = Vector((torso_up_tgt.x, torso_up_tgt.y, 0.0))
            R_chest_abs = _anat_frame(sh_left_flat, torso_up_flat, fallback=R_torso_rest)
        else:
            R_chest_abs = _anat_frame(sh_left_use, chest_up, fallback=R_torso_rest)
        pb_root = arm_obj.pose.bones["root"]
        rest_offset = pb_root.bone.head_local - neutral_pelvis
        root_head_target = J["pelvis"] + R_pelvis @ rest_offset
        set_bone_arm_pose(
            pb_root,
            target_head_arm=root_head_target,
            target_rot_arm_3x3=R_pelvis @ pb_root.bone.matrix_local.to_3x3(),
        )
        bpy.context.view_layer.update()

    # 2. Spine FK (distribute hip-to-shoulder twist & torso bend cleanly relative to R_torso_rest)
    R_chest = R_chest_abs @ R_torso_rest.inverted()

    if is_upper:
        q_total = _clamp_quat((R_pelvis.inverted() @ R_chest).to_quaternion(), 35.0)
        q_step = Quaternion((1.0, 0.0, 0.0, 0.0)).slerp(q_total, 0.25)
        r_accum = R_pelvis.copy()
        for bn in ("spine04", "spine03", "spine02", "spine01"):
            r_accum = r_accum @ q_step.to_matrix()
            pb = arm_obj.pose.bones[bn]
            set_bone_arm_pose(pb, target_rot_arm_3x3=r_accum @ pb.bone.matrix_local.to_3x3())
            bpy.context.view_layer.update()
    else:
        spine_max_deg = 75.0 if is_forward_fold else 50.0
        q_twist = _clamp_quat((R_pelvis.inverted() @ R_chest).to_quaternion(), spine_max_deg)
        r_accum = R_pelvis.copy()
        for bn, frac in (("spine05", 0.20), ("spine04", 0.20), ("spine03", 0.20), ("spine02", 0.20), ("spine01", 0.20)):
            q_step = Quaternion((1.0, 0.0, 0.0, 0.0)).slerp(q_twist, frac)
            r_accum = r_accum @ q_step.to_matrix()
            pb = arm_obj.pose.bones[bn]
            set_bone_arm_pose(pb, target_rot_arm_3x3=r_accum @ pb.bone.matrix_local.to_3x3())
            bpy.context.view_layer.update()

    # Evaluated chest delta frame after spine solve
    R_chest_eval = arm_obj.pose.bones["spine01"].matrix.to_3x3() @ arm_obj.data.bones["spine01"].matrix_local.to_3x3().inverted()

    # 3. Clavicles (shoulder elevation / shrugs / protraction)
    for side, sh_key in (("L", "l_shoulder"), ("R", "r_shoulder")):
        pb_clav = arm_obj.pose.bones.get(f"clavicle.{side}")
        if pb_clav is None:
            continue
        cur_dir = (arm_obj.pose.bones[f"upperarm01.{side}"].head - pb_clav.head)
        sh_tgt = J[sh_key].copy()
        if ext["pose_id"] == "upper_chin_on_crossed_arms":
            sh_tgt += Vector((0.0, -0.030, 0.025))
        tgt_dir = sh_tgt - pb_clav.head
        if cur_dir.length > 1e-4 and tgt_dir.length > 1e-4:
            q_delta = _clamp_quat(cur_dir.normalized().rotation_difference(tgt_dir.normalized()), 18.0)
            target_rot = q_delta.to_matrix() @ pb_clav.matrix.to_3x3()
            set_bone_arm_pose(pb_clav, target_rot_arm_3x3=target_rot)
    bpy.context.view_layer.update()

    # 4. Neck & Head (subtract resting head tilt so neutral gaze is flat)
    chest_up_eval = Vector(R_chest_eval.col[2]).normalized()
    ear_left = J["l_ear"] - J["r_ear"]
    head_up = J["head"] - J["head_base"]
    ear_mid = 0.5 * (J["l_ear"] + J["r_ear"])
    if head_up.length < 1e-4 or head_up.normalized().dot(chest_up_eval) < 0.20:
        alt_up = ear_mid - J["head_base"]
        if alt_up.length > 0.015 and alt_up.normalized().dot(chest_up_eval) >= 0.20:
            head_up = alt_up.normalized()
        else:
            head_up = chest_up_eval.copy()
    if is_hugging_shins:
        chest_left_h = Vector(R_chest_eval.col[0]).normalized()
        chest_fwd_h = -Vector(R_chest_eval.col[1]).normalized()
        head_up = (0.30 * chest_fwd_h + 0.95 * Vector((0.0, 0.0, 1.0))).normalized()
        R_head_abs = _anat_frame(chest_left_h, head_up, fallback=R_head_rest)
    elif base_posture == "lying" and "chin rests on" in desc_l:
        t_fwd_h = Vector((sh_mid.x - J["pelvis"].x, sh_mid.y - J["pelvis"].y, 0.0))
        t_fwd_h = t_fwd_h.normalized() if t_fwd_h.length > 0.10 else Vector((0.0, -1.0, 0.0))
        t_left_h = Vector((-t_fwd_h.y, t_fwd_h.x, 0.0)).normalized()
        head_up = (0.08 * t_fwd_h + 0.997 * Vector((0.0, 0.0, 1.0))).normalized()
        R_head_abs = _anat_frame(t_left_h, head_up, fallback=R_head_rest)
    elif is_flat_supine and not any(k in desc_l for k in ("head turns", "tilts", "looking to")):
        R_head_abs = _anat_frame(sup_left, sup_up, fallback=R_head_rest)
    elif base_posture == "standing" and "forming a t shape" in desc_l:
        R_head_abs = _anat_frame(Vector((1.0, 0.0, 0.0)), Vector((0.0, 0.0, 1.0)), fallback=R_head_rest)
    elif "head tilts back" in desc_l and "looking upward" in desc_l:
        c_left_h = Vector((R_chest_eval.col[0][0], R_chest_eval.col[0][1], 0.0))
        c_left_h = c_left_h.normalized() if c_left_h.length > 1e-4 else Vector((1.0, 0.0, 0.0))
        c_fwd_h = Vector((c_left_h.y, -c_left_h.x, 0.0)).normalized()
        head_up = (-0.62 * c_fwd_h + 0.78 * Vector((0.0, 0.0, 1.0))).normalized()
        R_head_abs = _anat_frame(c_left_h, head_up, fallback=R_head_rest)
    elif ext["pose_id"] in (
        "standing_neutral_stance",
        "standing_one_hand_on_hip",
        "standing_walking_toward_camera",
        "standing_wide_power_stance",
        "upper_flexing_biceps",
    ):
        R_head_abs = _anat_frame(Vector((1.0, 0.0, 0.0)), Vector((0.0, 0.0, 1.0)), fallback=R_head_rest)
    elif ext["pose_id"] == "upper_chin_on_crossed_arms":
        R_head_abs = _anat_frame(Vector((1.0, 0.0, 0.0)), Vector((0.0, -0.38, 0.925)).normalized(), fallback=R_head_rest)
    elif "leaning_on_wall" in ext["pose_id"]:
        head_up_lvl = Vector((head_up.x, 0.0, max(0.10, head_up.z))).normalized()
        R_head_abs = _anat_frame(ear_left, head_up_lvl, fallback=R_head_rest)
        nose_vec = J["nose"] - ear_mid
        head_fwd = -Vector(R_head_abs.col[1])
        if nose_vec.length > 0.02 and head_fwd.dot(nose_vec) < 0.0:
            R_head_abs = _anat_frame(-ear_left, head_up_lvl, fallback=R_head_rest)
    elif "tiptoes" in ext["pose_id"]:
        c_left_h = Vector((R_chest_eval.col[0][0], R_chest_eval.col[0][1], 0.0))
        c_left_h = c_left_h.normalized() if c_left_h.length > 1e-4 else Vector((1.0, 0.0, 0.0))
        c_fwd_h = Vector((c_left_h.y, -c_left_h.x, 0.0)).normalized()
        head_up = (-0.20 * c_fwd_h + 0.98 * Vector((0.0, 0.0, 1.0))).normalized()
        R_head_abs = _anat_frame(c_left_h, head_up, fallback=R_head_rest)
    else:
        R_head_abs = _anat_frame(ear_left, head_up, fallback=R_head_rest)
        nose_vec = J["nose"] - ear_mid
        head_fwd = -Vector(R_head_abs.col[1])
        if nose_vec.length > 0.02 and head_fwd.dot(nose_vec) < 0.0:
            R_head_abs = _anat_frame(-ear_left, head_up, fallback=R_head_rest)
    R_head_tgt = R_head_abs @ R_head_rest.inverted()

    q_head_delta = _clamp_quat((R_chest_eval.inverted() @ R_head_tgt).to_quaternion(), 95.0)
    r_accum_h = R_chest_eval.copy()
    for bn, weight in (("neck01", 0.20), ("neck02", 0.25), ("neck03", 0.20), ("head", 0.35)):
        q_step = Quaternion((1.0, 0.0, 0.0, 0.0)).slerp(q_head_delta, weight)
        r_accum_h = r_accum_h @ q_step.to_matrix()
        pb = arm_obj.pose.bones[bn]
        set_bone_arm_pose(pb, target_rot_arm_3x3=r_accum_h @ pb.bone.matrix_local.to_3x3())
        bpy.context.view_layer.update()

    # 5. Solve LEGS FIRST (full_body only, parented to None) so BVHTree includes final posed thighs/knees/shins!
    ground_offset_z = 0.0
    hip_z = float(seg["standing_hip_z"])
    seat_height_m = None
    ik_targets_arm: dict[str, Vector] = {}

    if not is_upper:
        max_leg_reach = 0.99 * (seg["thigh_len"] + seg["shin_len"])
        min_ankle_z = min(J["l_ankle"].z, J["r_ankle"].z)
        pelvis_fwd_eval = -Vector(R_pelvis.col[1]).normalized()
        pelvis_fwd_h = Vector((pelvis_fwd_eval.x, pelvis_fwd_eval.y, 0.0))
        pelvis_fwd_h = pelvis_fwd_h.normalized() if pelvis_fwd_h.length > 1e-4 else Vector((0.0, -1.0, 0.0))
        pelvis_eval_ctr = 0.5 * (arm_obj.pose.bones["upperleg01.L"].head + arm_obj.pose.bones["upperleg01.R"].head)
        for side, prefix in (("L", "left"), ("R", "right")):
            side_l = "l" if side == "L" else "r"
            other_l = "r" if side == "L" else "l"
            hip_eval = arm_obj.pose.bones[f"upperleg01.{side}"].head.copy()
            k_tgt = J[f"{side_l}_knee"].copy()
            a_tgt = J[f"{side_l}_ankle"].copy()
            other_a = J[f"{other_l}_ankle"].copy()
            t_tgt = J[f"{side_l}_toe"].copy()

            hip_delta = hip_eval - J[f"{side_l}_hip"]
            if hip_delta.length < 0.20:
                k_tgt += hip_delta * 0.5
                a_tgt += hip_delta * 0.5
                t_tgt += hip_delta * 0.5

            shin_xy_l = Vector((a_tgt.x - k_tgt.x, a_tgt.y - k_tgt.y, 0.0))
            if (
                base_posture == "kneeling"
                and (k_tgt.z - a_tgt.z) <= 0.12
                and shin_xy_l.length > 0.24
                and (("toes tucked" in desc_l) or ((k_tgt.z - a_tgt.z) < -0.04 and (a_tgt.z - t_tgt.z) > 0.08))
            ):
                a_tgt.z = min(a_tgt.z, k_tgt.z + 0.085)

            if base_posture == "sitting" and "perches on the front edge" in desc_l:
                target_kn_z = hip_eval.z - 0.055
                dz_an = (target_kn_z - 0.395) - a_tgt.z
                k_tgt.z = target_kn_z
                a_tgt.z += dz_an
                t_tgt.z += dz_an

            if base_posture != "lying" and (k_tgt.z - a_tgt.z) > 0.12 and _foot_wants_heel_lift(
                prefix, a_tgt, other_a, t_tgt, pelvis_eval_ctr, pelvis_fwd_h, min_ankle_z, ext
            ):
                a_tgt.z = max(a_tgt.z, min_ankle_z + 0.055)
                t_tgt.z = min(t_tgt.z, a_tgt.z - 0.070)

            if is_hugging_shins:
                dx_k = k_tgt.x - hip_eval.x
                if abs(dx_k) < 0.085:
                    k_tgt.x = hip_eval.x + (0.085 if side == "L" else -0.085)
                k_tgt.y = min(k_tgt.y, pelvis_eval_ctr.y - 0.30)

            ha = a_tgt - hip_eval
            if ha.length > max_leg_reach:
                a_tgt = hip_eval + ha.normalized() * max_leg_reach

            # Anti-hyperextension knee pole guard: keep knee pole forward of hip->ankle line.
            if base_posture != "lying":
                ha_v = a_tgt - hip_eval
                ha_len = ha_v.length
                if ha_len > 0.10:
                    ha_dir = ha_v / ha_len
                    t_proj = max(0.20, min(0.80, (k_tgt - hip_eval).dot(ha_dir) / ha_len))
                    line_pt = hip_eval + ha_dir * (t_proj * ha_len)
                    fwd_off = (k_tgt - line_pt).dot(pelvis_fwd_eval)
                    if fwd_off < 0.02:
                        k_tgt = k_tgt + pelvis_fwd_eval * (0.025 - fwd_off)

            pb_kn = arm_obj.pose.bones[f"{prefix}_knee_ik"]
            pb_ft = arm_obj.pose.bones[f"{prefix}_foot_ik"]
            set_bone_arm_pose(pb_kn, target_head_arm=k_tgt)
            foot_rot = _compute_foot_rot_arm(
                arm_obj, side, a_tgt, other_a, t_tgt, k_tgt, pelvis_eval_ctr, pelvis_fwd_eval, base_posture, min_ankle_z, ext
            )
            set_bone_arm_pose(pb_ft, target_head_arm=a_tgt, target_rot_arm_3x3=foot_rot)
            ik_targets_arm[f"{prefix}_knee_ik"] = k_tgt
            ik_targets_arm[f"{prefix}_foot_ik"] = a_tgt
        bpy.context.view_layer.update()

        if base_posture == "standing" and "toes touch the ground" in desc_l:
            touch_side = "R" if J["r_ankle"].z > J["l_ankle"].z else "L"
            touch_pfx = "right" if touch_side == "R" else "left"
            touch_l = "r" if touch_side == "R" else "l"
            other_l = "l" if touch_side == "R" else "r"
            pb_ft_touch = arm_obj.pose.bones[f"{touch_pfx}_foot_ik"]
            hip_touch = arm_obj.pose.bones[f"upperleg01.{touch_side}"].head.copy()
            k_touch = ik_targets_arm[f"{touch_pfx}_knee_ik"]
            a_touch = ik_targets_arm[f"{touch_pfx}_foot_ik"].copy()
            other_a_touch = ik_targets_arm[f"{'left' if touch_side == 'R' else 'right'}_foot_ik"].copy()
            t_touch = J[f"{touch_l}_toe"].copy()
            for _tt_iter in range(3):
                verts_tt = _measure_mesh_verts_arm(mesh_obj)
                if touch_side == "R":
                    lifted_zs = [v.z for v in verts_tt if v.x < 0.0 and v.z < 0.25]
                    planted_zs = [v.z for v in verts_tt if v.x > 0.0 and v.z < 0.25]
                else:
                    lifted_zs = [v.z for v in verts_tt if v.x > 0.0 and v.z < 0.25]
                    planted_zs = [v.z for v in verts_tt if v.x < 0.0 and v.z < 0.25]
                if not lifted_zs or not planted_zs:
                    break
                dz_touch = min(planted_zs) - min(lifted_zs)
                if abs(dz_touch) <= 0.003:
                    break
                cand_a = a_touch + Vector((0.0, 0.0, dz_touch))
                ha_t = cand_a - hip_touch
                if ha_t.length > max_leg_reach:
                    cand_a = hip_touch + ha_t.normalized() * max_leg_reach
                a_touch = cand_a
                pb_kn_touch = arm_obj.pose.bones[f"{touch_pfx}_knee_ik"]
                k_new = _solve_elbow_on_sphere_intersection(
                    hip_touch, a_touch, 0.99 * seg["thigh_len"], 0.99 * seg["shin_len"], k_touch
                )
                if k_new is not None:
                    k_touch = k_new
                    set_bone_arm_pose(pb_kn_touch, target_head_arm=k_touch)
                    ik_targets_arm[f"{touch_pfx}_knee_ik"] = k_touch.copy()
                min_az_t = min(a_touch.z, other_a_touch.z)
                foot_rot_t = _compute_foot_rot_arm(
                    arm_obj, touch_side, a_touch, other_a_touch, t_touch, k_touch, pelvis_eval_ctr, pelvis_fwd_eval, base_posture, min_az_t, ext
                )
                set_bone_arm_pose(pb_ft_touch, target_head_arm=a_touch, target_rot_arm_3x3=foot_rot_t)
                ik_targets_arm[f"{touch_pfx}_foot_ik"] = a_touch.copy()
                bpy.context.view_layer.update()

    # 6. Solve ARMS (parented to spine01) with 3-joint per-finger curls + adduction, exact wrist-rest palm frames,
    #    and iterative mesh-BVHTree clearance against torso, pelvis, thighs/legs, and head.
    hints_all = ext.get("hand_hints") or {}
    contacts_all = set(hints_all.get("contacts") or [])
    finger_curls = {
        "left": _resolve_finger_curls(ext, "left"),
        "right": _resolve_finger_curls(ext, "right"),
    }
    finger_spread = {
        "left": float((hints_all.get("finger_spread") or {}).get("left", 0.55)),
        "right": float((hints_all.get("finger_spread") or {}).get("right", 0.55)),
    }
    hand_style = {
        "left": str((hints_all.get("hand_style") or {}).get("left", "auto")),
        "right": str((hints_all.get("hand_style") or {}).get("right", "auto")),
    }
    for _sd in ("left", "right"):
        eff_fp = _effective_finger_pose(ext, _sd)
        if eff_fp == "pointing":
            hand_style[_sd] = "pointing"
            finger_spread[_sd] = 0.70
        elif eff_fp == "thumbs_up":
            hand_style[_sd] = "thumbs_up"
            finger_spread[_sd] = 0.85
        elif eff_fp == "cupped":
            hand_style[_sd] = "cupped"
            finger_spread[_sd] = 0.85
        elif eff_fp == "ok_sign" or (_sd == "right" and "ok_sign" in ext["pose_id"]):
            hand_style[_sd] = "ok_sign"
        elif eff_fp == "peace" or (_sd == "right" and "peace_sign" in ext["pose_id"]):
            hand_style[_sd] = "peace"
    if ext["pose_id"] in ("upper_shielding_eyes_half_body", "upper_standing_salute", "upper_waving_hello_half_body"):
        finger_curls["right"] = [0.0, 0.0, 0.0, 0.0, 0.0]
        hand_style["right"] = "flat_aligned"
        finger_spread["right"] = 1.0
    if ext["pose_id"] == "upper_profile_hand_on_neck":
        finger_curls["left"] = [0.16, 0.14, 0.16, 0.18, 0.22]
        hand_style["left"] = "together"
        finger_spread["left"] = 0.85
    if ext["pose_id"] == "upper_tucking_hair_behind_ear":
        finger_curls["right"] = [0.22, 0.20, 0.24, 0.28, 0.32]
        hand_style["right"] = "together"
        finger_spread["right"] = 0.85
    if "right_hand_on_chest" in contacts_all:
        finger_curls["right"] = [0.12, 0.14, 0.16, 0.18, 0.20]
        hand_style["right"] = "together"
        finger_spread["right"] = 0.95
    if ext["pose_id"] == "upper_hand_over_mouth":
        finger_curls["right"] = [0.16, 0.14, 0.16, 0.18, 0.22]
        hand_style["right"] = "together"
        finger_spread["right"] = 0.90
    if ext["pose_id"] == "upper_hands_behind_head_half_body":
        for _side in ("left", "right"):
            finger_curls[_side] = [0.22, 0.26, 0.30, 0.34, 0.38]
            hand_style[_side] = "together"
            finger_spread[_side] = 0.70
    if ext["pose_id"] == "upper_hands_clasped_under_chin":
        for _side in ("left", "right"):
            finger_curls[_side] = [0.42, 0.56, 0.62, 0.66, 0.70]
            hand_style[_side] = "together"
            finger_spread[_side] = 0.85
    if ext["pose_id"] == "upper_hands_on_cheeks":
        for _side in ("left", "right"):
            finger_curls[_side] = [0.06, 0.04, 0.04, 0.05, 0.06]
            hand_style[_side] = "together"
            finger_spread[_side] = 0.90
    if ext["pose_id"] == "upper_heart_arms_overhead":
        for _side in ("left", "right"):
            finger_curls[_side] = [0.22, 0.26, 0.28, 0.30, 0.32]
            hand_style[_side] = "together"
            finger_spread[_side] = 0.90
    if "palms_pressed_together" in contacts_all:
        for _side in ("left", "right"):
            finger_curls[_side] = [0.0, 0.0, 0.0, 0.0, 0.0]
            finger_spread[_side] = 1.0
            hand_style[_side] = "prayer"
    elif "chin rests on the backs of the two stacked hands" in desc_l:
        for _side in ("left", "right"):
            finger_curls[_side] = [0.18, 0.14, 0.16, 0.18, 0.22]
            finger_spread[_side] = 0.90
            hand_style[_side] = "together"
    if ext["pose_id"] == "upper_clapping_hands":
        finger_spread = {"left": 0.0, "right": 0.0}
    if ext["pose_id"] == "upper_arms_folded":
        finger_curls["left"] = [0.42, 0.52, 0.56, 0.60, 0.64]
        hand_style["left"] = "together"
        hand_style["right"] = "together"
        finger_spread["left"] = 0.90
        finger_spread["right"] = 0.90
    if ext["pose_id"] == "upper_chin_on_crossed_arms":
        for _side in ("left", "right"):
            finger_curls[_side] = [0.20, 0.18, 0.20, 0.22, 0.25]
            finger_spread[_side] = 0.85
            hand_style[_side] = "together"
    if "left_hand_to_temple" in contacts_all:
        finger_curls["left"] = [0.22, 0.14, 0.16, 0.18, 0.22]
        finger_spread["left"] = 0.90
        hand_style["left"] = "together"
    if "hands_interlaced_overhead" in contacts_all:
        for _side in ("left", "right"):
            finger_curls[_side] = [0.25, 0.30, 0.35, 0.38, 0.42]
            finger_spread[_side] = 0.65
    apply_finger_curls(arm_obj, "left", finger_curls["left"], spread=finger_spread["left"], style=hand_style["left"])
    apply_finger_curls(arm_obj, "right", finger_curls["right"], spread=finger_spread["right"], style=hand_style["right"])
    bpy.context.view_layer.update()

    bvh_body, bvh_head = _build_body_bvhtrees(mesh_obj, poly_groups)
    # Snap sitting_ankle_on_knee palms directly onto raycast skin top of the crossed leg.
    leg_contact_overrides: dict[str, dict[str, Vector]] = {}
    if ext["pose_id"] == "sitting_ankle_on_knee" and bvh_body is not None:
        r_knee_ref = arm_obj.pose.bones["upperleg02.R"].tail.lerp(arm_obj.pose.bones["upperleg01.R"].head, 0.12)
        hit_rk, _n1, _i1, _d1 = bvh_body.ray_cast(r_knee_ref + Vector((0.0, 0.0, 0.35)), Vector((0.0, 0.0, -1.0)), 0.65)
        if hit_rk is not None:
            w_r = hit_rk + Vector((0.02, 0.065, 0.022))
            leg_contact_overrides["R"] = {
                "w": w_r,
                "ht": hit_rk + Vector((-0.01, -0.045, -0.005)),
                "max_e_z": w_r.z + 0.16,
            }
        r_ankle_ref = arm_obj.pose.bones["foot.R"].head.lerp(arm_obj.pose.bones["lowerleg02.R"].head, 0.18)
        hit_la, _n2, _i2, _d2 = bvh_body.ray_cast(r_ankle_ref + Vector((0.0, 0.0, 0.35)), Vector((0.0, 0.0, -1.0)), 0.65)
        if hit_la is not None:
            leg_contact_overrides["L"] = {
                "w": hit_la + Vector((0.03, 0.065, 0.022)),
                "ht": hit_la + Vector((-0.045, -0.02, -0.005)),
            }

    if (
        base_posture == "sitting"
        and "left_hand_on_thigh" in contacts_all
        and bvh_body is not None
        and "L" not in leg_contact_overrides
    ):
        l_thigh_ref = arm_obj.pose.bones["upperleg02.L"].tail.lerp(arm_obj.pose.bones["upperleg01.L"].head, 0.18)
        hit_lt, _n_lt, _i_lt, _d_lt = bvh_body.ray_cast(l_thigh_ref + Vector((0.0, 0.0, 0.35)), Vector((0.0, 0.0, -1.0)), 0.65)
        if hit_lt is not None and (J["l_wrist"].z - hit_lt.z) > 0.08:
            pelvis_fwd_s = -Vector(R_pelvis.col[1])
            pf_h = Vector((pelvis_fwd_s.x, pelvis_fwd_s.y, 0.0))
            pf_h = pf_h.normalized() if pf_h.length > 1e-4 else Vector((0.0, -1.0, 0.0))
            leg_contact_overrides["L"] = {
                "w": hit_lt - 0.05 * pf_h + Vector((0.0, 0.0, 0.025)),
                "ht": hit_lt + 0.05 * pf_h + Vector((0.0, 0.0, 0.005)),
            }

    if (
        "right_hand_to_chin" in contacts_all
        and bvh_head is not None
        and (
            ((hints_all.get("finger_pose") or {}).get("right") == "fist")
            or ("chin_on_fist" in ext["pose_id"])
            or ("hand_on_chin_half_body" in ext["pose_id"])
            or ("tucked under the chin" in desc_l)
        )
    ):
        hb = arm_obj.pose.bones["head"]
        hmat = hb.matrix.to_3x3() @ arm_obj.data.bones["head"].matrix_local.to_3x3().inverted()
        h_left = Vector(hmat.col[0]).normalized()
        h_fwd = -Vector(hmat.col[1]).normalized()
        h_up = Vector(hmat.col[2]).normalized()
        chin_hit, _cn, _ci, _cd = bvh_head.ray_cast(hb.head + 0.085 * h_fwd - 0.14 * h_up, h_up, 0.30)
        if chin_hit is not None and (J["r_hand_tip"] - chin_hit).length > 0.045:
            fist_top = chin_hit - 0.010 * h_up - 0.008 * h_left
            u_vec = fist_top - J["r_elbow"]
            u_dir = u_vec.normalized() if u_vec.length > 1e-4 else h_up
            w_des = fist_top - 0.072 * u_dir
            sh_r = arm_obj.pose.bones["upperarm01.R"].head.copy()
            max_chin_reach = 0.97 * (seg["upperarm_len"] + seg["forearm_len"])
            if (w_des - sh_r).length > max_chin_reach:
                w_des = sh_r + (w_des - sh_r).normalized() * max_chin_reach
            e_des = _solve_elbow_on_sphere_intersection(
                sh_r, w_des, 0.975 * seg["upperarm_len"], 0.975 * seg["forearm_len"], J["r_elbow"]
            )
            ov_r: dict[str, Vector] = {"w": w_des, "ht": fist_top}
            if e_des is not None:
                ov_r["e"] = e_des
            leg_contact_overrides["R"] = ov_r

    is_chin_on_hands = (
        base_posture == "lying"
        and "chin rests on the backs of the two stacked hands" in desc_l
    )
    if is_chin_on_hands and bvh_head is not None:
        hb = arm_obj.pose.bones["head"]
        hmat = hb.matrix.to_3x3() @ arm_obj.data.bones["head"].matrix_local.to_3x3().inverted()
        h_left = Vector(hmat.col[0]).normalized()
        h_fwd = -Vector(hmat.col[1]).normalized()
        h_up = Vector(hmat.col[2]).normalized()
        chin_hit, _cn, _ci, _cd = bvh_head.ray_cast(hb.head + 0.085 * h_fwd - 0.14 * h_up, h_up, 0.30)
        if chin_hit is not None:
            floor_el_z = min(float(J["pelvis"].z) - 0.03, float(chin_hit.z) - 0.28)
            for side_c, s_sgn, z_off in (("L", 1.0, -0.014), ("R", -1.0, -0.032)):
                sh_c = arm_obj.pose.bones[f"upperarm01.{side_c}"].head.copy()
                w_c = chin_hit + s_sgn * 0.068 * h_left + z_off * h_up - 0.005 * h_fwd
                ht_c = chin_hit - s_sgn * 0.055 * h_left + z_off * h_up + 0.008 * h_fwd
                e_pole = Vector((sh_c.x, sh_c.y, floor_el_z)) + 0.06 * h_fwd + s_sgn * 0.03 * h_left
                e_c = _solve_elbow_on_sphere_intersection(
                    sh_c, w_c, 0.975 * seg["upperarm_len"], 0.975 * seg["forearm_len"], e_pole
                )
                ov_c: dict[str, Vector] = {"w": w_c, "ht": ht_c}
                if e_c is not None:
                    ov_c["e"] = e_c
                leg_contact_overrides[side_c] = ov_c

    if "left_hand_to_temple" in contacts_all and bvh_head is not None:
        hb = arm_obj.pose.bones["head"]
        hmat = hb.matrix.to_3x3() @ arm_obj.data.bones["head"].matrix_local.to_3x3().inverted()
        h_left = Vector(hmat.col[0]).normalized()
        h_fwd = -Vector(hmat.col[1]).normalized()
        h_up = Vector(hmat.col[2]).normalized()
        t_hit, _tn, _ti, _td = bvh_head.ray_cast(hb.head + 0.065 * h_up + 0.015 * h_fwd + 0.24 * h_left, -h_left, 0.35)
        if t_hit is not None:
            sh_l = arm_obj.pose.bones["upperarm01.L"].head.copy()
            w_l = t_hit + 0.022 * h_left - 0.055 * h_up - 0.012 * h_fwd
            ht_l = t_hit + 0.014 * h_left + 0.045 * h_up + 0.008 * h_fwd
            e_l = _solve_elbow_on_sphere_intersection(
                sh_l, w_l, 0.975 * seg["upperarm_len"], 0.975 * seg["forearm_len"], J["l_elbow"]
            )
            ov_l: dict[str, Vector] = {"w": w_l, "ht": ht_l}
            if e_l is not None:
                ov_l["e"] = e_l
            leg_contact_overrides["L"] = ov_l

    if base_posture == "standing" and "both_hands_on_knees" in contacts_all and bvh_body is not None:
        pelvis_fwd_s = -Vector(R_pelvis.col[1])
        pf_h = Vector((pelvis_fwd_s.x, pelvis_fwd_s.y, 0.0))
        pf_h = pf_h.normalized() if pf_h.length > 1e-4 else Vector((0.0, -1.0, 0.0))
        for side_k in ("L", "R"):
            kn_ref = arm_obj.pose.bones[f"upperleg02.{side_k}"].tail.copy()
            ray_dir = (-0.65 * pf_h + Vector((0.0, 0.0, -0.76))).normalized()
            k_hit, _kn, _ki, _kd = bvh_body.ray_cast(kn_ref + 0.18 * pf_h + Vector((0.0, 0.0, 0.18)), ray_dir, 0.45)
            if k_hit is not None:
                sh_k = arm_obj.pose.bones[f"upperarm01.{side_k}"].head.copy()
                w_k = k_hit + Vector((0.0, 0.0, 0.052)) + 0.012 * pf_h
                ht_k = k_hit - Vector((0.0, 0.0, 0.045)) + 0.018 * pf_h
                e_pole = sh_k.lerp(w_k, 0.5) - 0.04 * pf_h + (0.03 if side_k == "L" else -0.03) * Vector((1.0, 0.0, 0.0))
                e_k = _solve_elbow_on_sphere_intersection(
                    sh_k, w_k, 0.985 * seg["upperarm_len"], 0.985 * seg["forearm_len"], e_pole
                )
                ov_k: dict[str, Vector] = {"w": w_k, "ht": ht_k}
                if e_k is not None:
                    ov_k["e"] = e_k
                leg_contact_overrides[side_k] = ov_k

    if base_posture == "standing" and "hands loosely overlapping" in desc_l:
        pelvis_fwd_s = -Vector(R_pelvis.col[1])
        pf_h = Vector((pelvis_fwd_s.x, pelvis_fwd_s.y, 0.0))
        pf_h = pf_h.normalized() if pf_h.length > 1e-4 else Vector((0.0, -1.0, 0.0))
        pl_h = Vector((-pf_h.y, pf_h.x, 0.0)).normalized()
        hip_ctr = 0.5 * (arm_obj.pose.bones["upperleg01.L"].head + arm_obj.pose.bones["upperleg01.R"].head)
        for side_o, w_o, ht_o, j_el_o in (
            ("L", hip_ctr + 0.036 * pl_h + 0.145 * pf_h - Vector((0.0, 0.0, 0.015)), hip_ctr - 0.032 * pl_h + 0.148 * pf_h - Vector((0.0, 0.0, 0.095)), J["l_elbow"]),
            ("R", hip_ctr - 0.036 * pl_h + 0.168 * pf_h - Vector((0.0, 0.0, 0.015)), hip_ctr + 0.032 * pl_h + 0.172 * pf_h - Vector((0.0, 0.0, 0.095)), J["r_elbow"]),
        ):
            sh_o = arm_obj.pose.bones[f"upperarm01.{side_o}"].head.copy()
            e_o = _solve_elbow_on_sphere_intersection(
                sh_o, w_o, 0.975 * seg["upperarm_len"], 0.975 * seg["forearm_len"], j_el_o
            )
            ov_o: dict[str, Vector] = {"w": w_o, "ht": ht_o}
            if e_o is not None:
                ov_o["e"] = e_o
            leg_contact_overrides[side_o] = ov_o

    if "hands_interlaced_overhead" in contacts_all:
        sh_l = arm_obj.pose.bones["upperarm01.L"].head.copy()
        sh_r = arm_obj.pose.bones["upperarm01.R"].head.copy()
        sh_ctr = 0.5 * (sh_l + sh_r)
        mid_y = 0.5 * (float(J["l_wrist"].y) + float(J["r_wrist"].y))
        mid_z = min(sh_ctr.z + 0.95 * (seg["upperarm_len"] + seg["forearm_len"]), 0.5 * (float(J["l_wrist"].z) + float(J["r_wrist"].z)))
        ch_left = Vector(R_chest_eval.col[0]).normalized()
        for side_oh, sh_oh, w_oh, ht_oh, lat_s in (
            ("L", sh_l, Vector((sh_ctr.x + 0.056, mid_y, mid_z)), Vector((sh_ctr.x - 0.045, mid_y - 0.006, mid_z + 0.025)), 0.08),
            ("R", sh_r, Vector((sh_ctr.x - 0.056, mid_y, mid_z)), Vector((sh_ctr.x + 0.045, mid_y + 0.006, mid_z + 0.025)), -0.08),
        ):
            e_oh = _solve_elbow_on_sphere_intersection(
                sh_oh, w_oh, 0.98 * seg["upperarm_len"], 0.98 * seg["forearm_len"], sh_oh.lerp(w_oh, 0.5) + lat_s * ch_left
            )
            ov_oh: dict[str, Vector] = {"w": w_oh, "ht": ht_oh}
            if e_oh is not None:
                ov_oh["e"] = e_oh
            leg_contact_overrides[side_oh] = ov_oh

    if ext["pose_id"] == "upper_arms_folded":
        sh_l = arm_obj.pose.bones["upperarm01.L"].head.copy()
        w_l = Vector((-0.078, -0.162, 1.132))
        ht_l = Vector((-0.142, -0.130, 1.124))
        e_l = _solve_elbow_on_sphere_intersection(
            sh_l, w_l, 0.975 * seg["upperarm_len"], 0.975 * seg["forearm_len"], Vector((0.165, -0.140, 1.128))
        )
        ov_af: dict[str, Vector] = {"w": w_l, "ht": ht_l}
        if e_l is not None:
            ov_af["e"] = e_l
        leg_contact_overrides["L"] = ov_af

    if ext["pose_id"] == "upper_chin_on_crossed_arms" and bvh_head is not None:
        hb = arm_obj.pose.bones["head"]
        hmat = hb.matrix.to_3x3() @ arm_obj.data.bones["head"].matrix_local.to_3x3().inverted()
        h_fwd = -Vector(hmat.col[1]).normalized()
        h_up = Vector(hmat.col[2]).normalized()
        chin_hit, _cn, _ci, _cd = bvh_head.ray_cast(hb.head + 0.085 * h_fwd - 0.14 * h_up, h_up, 0.30)
        if chin_hit is not None:
            top_z = float(chin_hit.z) - 0.026
            cy = float(chin_hit.y)
            for side_ca, w_ca, ht_ca, el_pole in (
                ("L", Vector((-0.035, cy + 0.002, top_z - 0.004)), Vector((-0.115, cy + 0.025, top_z - 0.012)), Vector((+0.215, cy - 0.030, top_z - 0.065))),
                ("R", Vector((+0.025, cy + 0.040, top_z - 0.048)), Vector((+0.100, cy + 0.060, top_z - 0.030)), Vector((-0.215, cy - 0.035, top_z - 0.075))),
            ):
                sh_ca = arm_obj.pose.bones[f"upperarm01.{side_ca}"].head.copy()
                e_ca = _solve_elbow_on_sphere_intersection(
                    sh_ca, w_ca, 0.975 * seg["upperarm_len"], 0.975 * seg["forearm_len"], el_pole
                )
                ov_ca: dict[str, Vector] = {"w": w_ca, "ht": ht_ca}
                if e_ca is not None:
                    ov_ca["e"] = e_ca
                leg_contact_overrides[side_ca] = ov_ca

    if ext["pose_id"] == "upper_finger_pointing_up":
        sh_r = arm_obj.pose.bones["upperarm01.R"].head.copy()
        w_r = J["r_wrist"].copy()
        e_pole = Vector((w_r.x - 0.006, w_r.y + 0.012, w_r.z - seg["forearm_len"]))
        e_r = _solve_elbow_on_sphere_intersection(
            sh_r, w_r, 0.975 * seg["upperarm_len"], 0.975 * seg["forearm_len"], e_pole
        )
        if e_r is not None:
            w_r = Vector((e_r.x + 0.005, e_r.y - 0.015, e_r.z + 0.975 * seg["forearm_len"]))
        leg_contact_overrides["R"] = {
            "w": w_r,
            "ht": w_r + Vector((0.0, 0.0, 0.10)),
            **({"e": e_r} if e_r is not None else {}),
        }

    if "right_hand_on_chest" in contacts_all and bvh_body is not None:
        w_hit, w_norm, _wi, _wd = bvh_body.ray_cast(Vector((-0.025, -0.35, 1.195)), Vector((0.0, 1.0, 0.0)), 0.50)
        h_hit, h_norm, _hi, _hd = bvh_body.ray_cast(Vector((0.055, -0.35, 1.280)), Vector((0.0, 1.0, 0.0)), 0.50)
        if w_hit is not None and h_hit is not None:
            sh_r = arm_obj.pose.bones["upperarm01.R"].head.copy()
            w_r = w_hit + 0.014 * w_norm.normalized()
            ht_r = h_hit + 0.010 * h_norm.normalized()
            e_r = _solve_elbow_on_sphere_intersection(
                sh_r, w_r, 0.975 * seg["upperarm_len"], 0.975 * seg["forearm_len"], Vector((-0.195, -0.145, 1.115))
            )
            ov_hrt: dict[str, Vector] = {"w": w_r, "ht": ht_r}
            if e_r is not None:
                ov_hrt["e"] = e_r
            leg_contact_overrides["R"] = ov_hrt

    if "right_hand_to_mouth" in contacts_all and bvh_head is not None:
        hb = arm_obj.pose.bones["head"]
        hmat = hb.matrix.to_3x3() @ arm_obj.data.bones["head"].matrix_local.to_3x3().inverted()
        h_left = Vector(hmat.col[0]).normalized()
        h_fwd = -Vector(hmat.col[1]).normalized()
        h_up = Vector(hmat.col[2]).normalized()
        mouth_hit, _mn, _mi, _md = bvh_head.ray_cast(hb.head - 0.010 * h_up + 0.24 * h_fwd, -h_fwd, 0.40)
        if mouth_hit is not None:
            sh_r = arm_obj.pose.bones["upperarm01.R"].head.copy()
            w_r = mouth_hit + 0.024 * h_fwd - 0.130 * h_up - 0.062 * h_left
            ht_r = mouth_hit + 0.016 * h_fwd - 0.036 * h_up + 0.004 * h_left
            e_r = _solve_elbow_on_sphere_intersection(
                sh_r, w_r, 0.975 * seg["upperarm_len"], 0.975 * seg["forearm_len"], Vector((-0.115, -0.130, 1.110))
            )
            ov_mth: dict[str, Vector] = {"w": w_r, "ht": ht_r}
            if e_r is not None:
                ov_mth["e"] = e_r
            leg_contact_overrides["R"] = ov_mth

    if ext["pose_id"] == "upper_hands_behind_head_half_body" and bvh_head is not None:
        hb = arm_obj.pose.bones["head"]
        hmat = hb.matrix.to_3x3() @ arm_obj.data.bones["head"].matrix_local.to_3x3().inverted()
        h_left = Vector(hmat.col[0]).normalized()
        h_fwd = -Vector(hmat.col[1]).normalized()
        h_up = Vector(hmat.col[2]).normalized()
        occ_hit, _on, _oi, _od = bvh_head.ray_cast(hb.head + 0.060 * h_up - 0.28 * h_fwd, h_fwd, 0.45)
        if occ_hit is not None:
            for side_bh, s_sgn, ht_y_off in (("L", 1.0, -0.022), ("R", -1.0, -0.032)):
                sh_bh = arm_obj.pose.bones[f"upperarm01.{side_bh}"].head.copy()
                w_bh = occ_hit + s_sgn * 0.060 * h_left - 0.020 * h_fwd
                ht_bh = occ_hit - s_sgn * 0.048 * h_left + ht_y_off * h_fwd
                el_pole = occ_hit + s_sgn * 0.31 * h_left + 0.03 * h_fwd - 0.02 * h_up
                e_bh = _solve_elbow_on_sphere_intersection(
                    sh_bh, w_bh, 0.975 * seg["upperarm_len"], 0.975 * seg["forearm_len"], el_pole
                )
                ov_bh: dict[str, Vector] = {"w": w_bh, "ht": ht_bh}
                if e_bh is not None:
                    ov_bh["e"] = e_bh
                leg_contact_overrides[side_bh] = ov_bh

    if ext["pose_id"] == "upper_hands_clasped_under_chin" and bvh_head is not None and bvh_body is not None:
        hb = arm_obj.pose.bones["head"]
        hmat = hb.matrix.to_3x3() @ arm_obj.data.bones["head"].matrix_local.to_3x3().inverted()
        h_fwd = -Vector(hmat.col[1]).normalized()
        h_up = Vector(hmat.col[2]).normalized()
        chin_hit, _cn, _ci, _cd = bvh_head.ray_cast(hb.head + 0.085 * h_fwd - 0.14 * h_up, h_up, 0.30)
        chest_hit, _chn, _chi, _chd = bvh_body.ray_cast(Vector((0.0, -0.35, 1.32)), Vector((0.0, 1.0, 0.0)), 0.50)
        if chin_hit is not None:
            ctr_y = min(float(chin_hit.y) - 0.018, (float(chest_hit.y) - 0.055) if chest_hit is not None else -0.175)
            ctr = Vector((float(chin_hit.x), ctr_y, float(chin_hit.z) - 0.062))
            for side_uc, w_uc, ht_uc, el_pole in (
                ("L", ctr + Vector((0.036, -0.008, -0.028)), ctr + Vector((-0.028, -0.022, 0.048)), Vector((0.125, -0.115, 1.11))),
                ("R", ctr + Vector((-0.036, 0.008, -0.028)), ctr + Vector((0.028, -0.006, 0.048)), Vector((-0.125, -0.115, 1.11))),
            ):
                sh_uc = arm_obj.pose.bones[f"upperarm01.{side_uc}"].head.copy()
                e_uc = _solve_elbow_on_sphere_intersection(
                    sh_uc, w_uc, 0.975 * seg["upperarm_len"], 0.975 * seg["forearm_len"], el_pole
                )
                ov_uc: dict[str, Vector] = {"w": w_uc, "ht": ht_uc}
                if e_uc is not None:
                    ov_uc["e"] = e_uc
                leg_contact_overrides[side_uc] = ov_uc

    if ext["pose_id"] == "upper_hands_on_cheeks" and bvh_head is not None:
        hb = arm_obj.pose.bones["head"]
        hmat = hb.matrix.to_3x3() @ arm_obj.data.bones["head"].matrix_local.to_3x3().inverted()
        h_left = Vector(hmat.col[0]).normalized()
        h_fwd = -Vector(hmat.col[1]).normalized()
        h_up = Vector(hmat.col[2]).normalized()
        for side_ck, sl_ck, s_sgn in (("L", "l", 1.0), ("R", "r", -1.0)):
            ch_hit, _ckn, _cki, _ckd = bvh_head.ray_cast(
                hb.head + 0.035 * h_up + 0.055 * h_fwd + s_sgn * 0.24 * h_left,
                -s_sgn * h_left,
                0.40,
            )
            if ch_hit is not None:
                sh_ck = arm_obj.pose.bones[f"upperarm01.{side_ck}"].head.copy()
                w_ck = ch_hit + s_sgn * 0.022 * h_left - 0.110 * h_up + 0.008 * h_fwd
                ht_ck = ch_hit + s_sgn * 0.014 * h_left + 0.000 * h_up - 0.008 * h_fwd
                e_ck = _solve_elbow_on_sphere_intersection(
                    sh_ck, w_ck, 0.975 * seg["upperarm_len"], 0.975 * seg["forearm_len"], J[f"{sl_ck}_elbow"] - Vector((0.0, 0.0, 0.02))
                )
                ov_ck: dict[str, Vector] = {"w": w_ck, "ht": ht_ck}
                if e_ck is not None:
                    ov_ck["e"] = e_ck
                leg_contact_overrides[side_ck] = ov_ck

    if ext["pose_id"] == "upper_holding_cup_both_hands":
        for side_cp, s_sgn in (("L", 1.0), ("R", -1.0)):
            sh_cp = arm_obj.pose.bones[f"upperarm01.{side_cp}"].head.copy()
            w_cp = Vector((s_sgn * 0.070, -0.175, 1.242))
            ht_cp = Vector((s_sgn * 0.040, -0.248, 1.272))
            e_cp = _solve_elbow_on_sphere_intersection(
                sh_cp, w_cp, 0.975 * seg["upperarm_len"], 0.975 * seg["forearm_len"], Vector((s_sgn * 0.165, -0.045, 1.085))
            )
            ov_cp: dict[str, Vector] = {"w": w_cp, "ht": ht_cp}
            if e_cp is not None:
                ov_cp["e"] = e_cp
            leg_contact_overrides[side_cp] = ov_cp

    if ext["pose_id"] == "upper_peace_sign":
        sh_r = arm_obj.pose.bones["upperarm01.R"].head.copy()
        w_r = Vector((-0.175, -0.130, 1.365))
        e_r = _solve_elbow_on_sphere_intersection(
            sh_r, w_r, 0.975 * seg["upperarm_len"], 0.975 * seg["forearm_len"], Vector((-0.195, -0.115, 1.135))
        )
        leg_contact_overrides["R"] = {
            "w": w_r,
            "ht": w_r + Vector((0.0, 0.0, 0.10)),
            **({"e": e_r} if e_r is not None else {}),
        }

    if ext["pose_id"] == "upper_profile_hand_on_neck" and bvh_head is not None:
        hb = arm_obj.pose.bones["head"]
        hmat = hb.matrix.to_3x3() @ arm_obj.data.bones["head"].matrix_local.to_3x3().inverted()
        h_left = Vector(hmat.col[0]).normalized()
        h_fwd = -Vector(hmat.col[1]).normalized()
        h_up = Vector(hmat.col[2]).normalized()
        neck_ref = arm_obj.pose.bones["neck02"].head.copy()
        neck_hit, _nn, _ni, _nd = bvh_head.ray_cast(neck_ref - 0.25 * h_fwd, h_fwd, 0.40)
        if neck_hit is None:
            neck_hit = hb.head - 0.035 * h_up - 0.065 * h_fwd
        sh_l = arm_obj.pose.bones["upperarm01.L"].head.copy()
        w_l = neck_hit + 0.055 * h_left - 0.022 * h_fwd - 0.010 * h_up
        ht_l = neck_hit - 0.032 * h_left - 0.020 * h_fwd + 0.005 * h_up
        e_l = _solve_elbow_on_sphere_intersection(
            sh_l, w_l, 0.975 * seg["upperarm_len"], 0.975 * seg["forearm_len"], J["l_elbow"] + Vector((0.0, 0.04, 0.02))
        )
        ov_nk: dict[str, Vector] = {"w": w_l, "ht": ht_l}
        if e_l is not None:
            ov_nk["e"] = e_l
        leg_contact_overrides["L"] = ov_nk

    if ext["pose_id"] == "upper_shh_finger_to_lips" and bvh_head is not None:
        hb = arm_obj.pose.bones["head"]
        hmat = hb.matrix.to_3x3() @ arm_obj.data.bones["head"].matrix_local.to_3x3().inverted()
        h_left = Vector(hmat.col[0]).normalized()
        h_fwd = -Vector(hmat.col[1]).normalized()
        h_up = Vector(hmat.col[2]).normalized()
        mouth_hit, _mn, _mi, _md = bvh_head.ray_cast(hb.head - 0.020 * h_up + 0.24 * h_fwd, -h_fwd, 0.40)
        if mouth_hit is not None:
            sh_r = arm_obj.pose.bones["upperarm01.R"].head.copy()
            w_r = mouth_hit + 0.036 * h_fwd - 0.168 * h_up - 0.001 * h_left
            e_r = _solve_elbow_on_sphere_intersection(
                sh_r, w_r, 0.975 * seg["upperarm_len"], 0.975 * seg["forearm_len"], Vector((-0.145, -0.140, 1.120))
            )
            leg_contact_overrides["R"] = {
                "w": w_r,
                "ht": w_r + Vector((0.0, 0.0, 0.10)),
                **({"e": e_r} if e_r is not None else {}),
            }

    if ext["pose_id"] == "upper_thinking_finger_on_temple" and bvh_head is not None:
        hb = arm_obj.pose.bones["head"]
        hmat = hb.matrix.to_3x3() @ arm_obj.data.bones["head"].matrix_local.to_3x3().inverted()
        h_left = Vector(hmat.col[0]).normalized()
        h_fwd = -Vector(hmat.col[1]).normalized()
        h_up = Vector(hmat.col[2]).normalized()
        t_hit, _tn, _ti, _td = bvh_head.ray_cast(hb.head + 0.042 * h_up + 0.035 * h_fwd - 0.24 * h_left, h_left, 0.40)
        if t_hit is not None:
            sh_r = arm_obj.pose.bones["upperarm01.R"].head.copy()
            u_dir = (0.40 * h_left + 0.92 * h_up).normalized()
            w_r = t_hit - 0.172 * u_dir - 0.054 * h_left + 0.014 * h_fwd + 0.020 * h_up
            ht_r = w_r + 0.150 * u_dir
            e_r = _solve_elbow_on_sphere_intersection(
                sh_r, w_r, 0.975 * seg["upperarm_len"], 0.975 * seg["forearm_len"], Vector((-0.23, -0.20, 1.15))
            )
            ov_tm: dict[str, Vector] = {"w": w_r, "ht": ht_r}
            if e_r is not None:
                ov_tm["e"] = e_r
            leg_contact_overrides["R"] = ov_tm

    if ext["pose_id"] == "upper_tucking_hair_behind_ear" and bvh_head is not None:
        hb = arm_obj.pose.bones["head"]
        hmat = hb.matrix.to_3x3() @ arm_obj.data.bones["head"].matrix_local.to_3x3().inverted()
        h_left = Vector(hmat.col[0]).normalized()
        h_fwd = -Vector(hmat.col[1]).normalized()
        h_up = Vector(hmat.col[2]).normalized()
        ear_hit, _en, _ei, _ed = bvh_head.ray_cast(hb.head + 0.045 * h_up - 0.015 * h_fwd - 0.24 * h_left, h_left, 0.40)
        if ear_hit is not None:
            sh_r = arm_obj.pose.bones["upperarm01.R"].head.copy()
            w_r = ear_hit - 0.048 * h_left - 0.055 * h_up + 0.025 * h_fwd
            ht_r = ear_hit - 0.004 * h_left + 0.042 * h_up - 0.015 * h_fwd
            e_r = _solve_elbow_on_sphere_intersection(
                sh_r, w_r, 0.975 * seg["upperarm_len"], 0.975 * seg["forearm_len"], sh_r + Vector((-0.14, -0.05, -0.15))
            )
            ov_hr: dict[str, Vector] = {"w": w_r, "ht": ht_r}
            if e_r is not None:
                ov_hr["e"] = e_r
            leg_contact_overrides["R"] = ov_hr

    chest_axes = (
        Vector(R_chest_eval.col[0]).normalized(),
        -Vector(R_chest_eval.col[1]).normalized(),
        Vector(R_chest_eval.col[2]).normalized(),
    )
    chest_fwd = chest_axes[1]
    head_center = 0.5 * (arm_obj.pose.bones["head"].head + arm_obj.pose.bones["head"].tail)
    body_side = hints_all.get("body_side", "front")
    pelvis_pos = 0.5 * (arm_obj.pose.bones["upperleg01.L"].head + arm_obj.pose.bones["upperleg01.R"].head)
    max_arm_reach = 0.98 * (seg["upperarm_len"] + seg["forearm_len"])

    prayer_wrists: dict[str, Vector] = {}
    prayer_elbows: dict[str, Vector] = {}
    if "palms_pressed_together" in contacts_all:
        chest_left_p, chest_fwd_p, chest_up_p = chest_axes
        sternum = arm_obj.pose.bones["spine02"].head.copy()
        mid_w = 0.5 * (J["l_wrist"] + J["r_wrist"])
        rel_s = mid_w - sternum
        lat = rel_s.dot(chest_left_p)
        mid_w = mid_w - chest_left_p * lat
        fwd_off = (mid_w - sternum).dot(chest_fwd_p)
        if fwd_off < 0.19:
            mid_w = mid_w + chest_fwd_p * (0.19 - fwd_off)
        if mid_w.z < sternum.z + 0.02:
            mid_w.z = sternum.z + 0.02
        half_sep = 0.028 if ext["pose_id"] == "upper_clapping_hands" else 0.013
        prayer_wrists["L"] = mid_w + chest_left_p * half_sep
        prayer_wrists["R"] = mid_w - chest_left_p * half_sep
        for side_p, s_sign in (("L", 1.0), ("R", -1.0)):
            sh_p = arm_obj.pose.bones[f"upperarm01.{side_p}"].head.copy()
            c_pole = mid_w + (s_sign * 0.48 * chest_left_p - 0.86 * chest_up_p - 0.16 * chest_fwd_p) * 0.30
            e_p = _solve_elbow_on_sphere_intersection(
                sh_p, prayer_wrists[side_p], 0.975 * seg["upperarm_len"], 0.975 * seg["forearm_len"], c_pole
            )
            if e_p is not None:
                prayer_elbows[side_p] = e_p

    arm_state: dict[str, dict[str, Vector]] = {}
    for side, prefix in (("L", "left"), ("R", "right")):
        side_l = "l" if side == "L" else "r"
        sh_eval = arm_obj.pose.bones[f"upperarm01.{side}"].head.copy()
        w_tgt = prayer_wrists[side].copy() if side in prayer_wrists else J[f"{side_l}_wrist"].copy()
        e_tgt = prayer_elbows[side].copy() if side in prayer_elbows else J[f"{side_l}_elbow"].copy()
        ht_tgt = J[f"{side_l}_hand_tip"].copy()

        # Only blend shoulder delta slightly for upper_body (where lower body is locked);
        # avoid pulling wrists backward into thighs/chest on full_body poses.
        if is_upper:
            sh_delta = sh_eval - J[f"{side_l}_shoulder"]
            if sh_delta.length < 0.20:
                w_tgt += sh_delta * 0.30
                e_tgt += sh_delta * 0.30
                ht_tgt += sh_delta * 0.30

        ov = leg_contact_overrides.get(side)
        if ov is not None:
            w_tgt = ov["w"].copy()
            ht_tgt = ov["ht"].copy()
            if "e" in ov and ov["e"] is not None:
                e_tgt = ov["e"].copy()
            if "max_e_z" in ov:
                e_tgt.z = min(e_tgt.z, ov["max_e_z"])

        if is_forward_fold and "hands_flat_on_floor" in contacts_all:
            floor_z = min(
                arm_obj.pose.bones["upperleg02.L"].tail.z,
                arm_obj.pose.bones["upperleg02.R"].tail.z,
                arm_obj.pose.bones["foot.L"].head.z,
                arm_obj.pose.bones["foot.R"].head.z,
            )
            w_tgt.z = max(w_tgt.z, floor_z + 0.02)
            e_tgt.z = max(e_tgt.z, floor_z + 0.055)
            ht_tgt.z = w_tgt.z - 0.005

        old_w = w_tgt.copy()
        sw = w_tgt - sh_eval
        if sw.length > max_arm_reach:
            w_tgt = sh_eval + sw.normalized() * max_arm_reach
        se = e_tgt - sh_eval
        min_upper = 0.95 * seg["upperarm_len"]
        max_upper = 1.00 * seg["upperarm_len"]
        if se.length > 1e-4:
            if se.length < min_upper:
                e_tgt = sh_eval + se.normalized() * min_upper
            elif se.length > max_upper:
                e_tgt = sh_eval + se.normalized() * max_upper

        if ((hints_all.get("palm_orientation") or {}).get(prefix) == "down") and w_tgt.z < sh_eval.z - 0.25:
            sw_v = w_tgt - sh_eval
            sw_len = sw_v.length
            if sw_len > 0.10:
                sw_dir = sw_v / sw_len
                t_el = max(0.25, min(0.75, (e_tgt - sh_eval).dot(sw_dir) / sw_len))
                el_line = sh_eval + sw_dir * (t_el * sw_len)
                fwd_el = (e_tgt - el_line).dot(chest_fwd)
                if fwd_el > 0.005:
                    e_tgt = e_tgt - chest_fwd * (fwd_el + 0.018)

        pb_el = arm_obj.pose.bones[f"{prefix}_elbow_ik"]
        pb_ha = arm_obj.pose.bones[f"{prefix}_hand_ik"]
        set_bone_arm_pose(pb_el, target_head_arm=e_tgt)
        bpy.context.view_layer.update()
        eval_el = arm_obj.pose.bones[f"upperarm02.{side}"].tail.copy()
        ew = w_tgt - eval_el
        min_fore = 0.95 * seg["forearm_len"]
        max_fore = 0.99 * seg["forearm_len"]
        if ew.length > 1e-4:
            if ew.length < min_fore:
                w_tgt = eval_el + ew.normalized() * min_fore
            elif ew.length > max_fore:
                w_tgt = eval_el + ew.normalized() * max_fore
        ht_tgt = ht_tgt + (w_tgt - old_w)

        arm_state[side] = {"sh": sh_eval, "e": e_tgt, "w": w_tgt, "ht": ht_tgt}
        hand_rot = _compute_hand_rot_arm(arm_obj, side, w_tgt, eval_el, ht_tgt, R_chest_eval, head_center, ext)
        _untwist_arm_and_wrist(arm_obj, side, prefix, w_tgt, hand_rot)
    bpy.context.view_layer.update()

    # Iterative BVHTree clearance pushing forearms + hands out of torso/pelvis/legs/head
    # while preserving elbow->wrist kinematic reach so lowerarm02 IK stays attached.
    for _iter in range(8):
        moved_any = False
        for side, prefix in (("L", "left"), ("R", "right")):
            st = arm_state[side]
            push_w = Vector((0.0, 0.0, 0.0))
            push_e = Vector((0.0, 0.0, 0.0))
            hit_w = False
            hit_e = False
            for pt, t, kind in _arm_clearance_samples(arm_obj, side):
                best_push = Vector((0.0, 0.0, 0.0))
                hand_margin = 0.0 if (
                    side == "R" and "right_hand_on_chest" in contacts_all
                ) else (
                    0.002 if (base_posture == "standing" and "both_hands_on_knees" in contacts_all) else (
                        0.004 if (ext["pose_id"] == "sitting_ankle_on_knee" or "hands loosely overlapping" in desc_l) else 0.012
                    )
                )
                head_margin = 0.0 if (
                    is_chin_on_hands
                    or ext["pose_id"] in (
                        "upper_chin_on_crossed_arms",
                        "upper_hands_behind_head_half_body",
                        "upper_hands_on_cheeks",
                        "upper_profile_hand_on_neck",
                        "upper_shh_finger_to_lips",
                        "upper_thinking_finger_on_temple",
                        "upper_tucking_hair_behind_ear",
                    )
                    or (side == "R" and bool({"right_hand_to_chin", "right_hand_to_mouth"} & contacts_all))
                    or (side == "L" and "left_hand_to_temple" in contacts_all)
                ) else 0.008
                forearm_margin = 0.004 if (side == "R" and "right_hand_on_chest" in contacts_all) else 0.016
                for bvh, margin in (
                    (bvh_body, forearm_margin if kind == "forearm" else hand_margin),
                    (bvh_head, head_margin),
                ):
                    if bvh is None:
                        continue
                    loc, norm, _idx, dist = bvh.find_nearest(pt)
                    if loc is None:
                        continue
                    is_in = _is_inside_bvh(bvh, pt, chest_axes)
                    signed = (pt - loc).dot(norm)
                    if not is_in and (signed < 0.0 or signed >= margin or dist >= margin):
                        continue
                    push_dir = norm.normalized()
                    if bvh is bvh_body:
                        # On sitting thigh/knee/shin hits, always push UP onto top of leg.
                        rel_p = pt - pelvis_pos
                        if base_posture == "sitting" and pt.z <= pelvis_pos.z + 0.16 and rel_p.dot(chest_fwd) > 0.06:
                            push_dir = (0.55 * Vector((0.0, 0.0, 1.0)) + 0.45 * push_dir).normalized()
                        # On front-of-body poses, bias strictly-inside torso/pelvis exits out the FRONT (-Y) never behind!
                        elif is_in and body_side != "behind_back" and pt.z > pelvis_pos.z - 0.14:
                            if push_dir.dot(chest_fwd) < 0.25:
                                push_dir = (0.75 * chest_fwd + 0.25 * push_dir).normalized()
                    req = (dist + margin) if is_in else (margin - signed)
                    cand = push_dir * min(0.08, max(0.0, req))
                    if cand.length > best_push.length:
                        best_push = cand
                if best_push.length > 0.002:
                    if t >= 0.45:
                        if best_push.length > push_w.length:
                            push_w = best_push
                            hit_w = True
                        if best_push.length * 0.45 > push_e.length:
                            push_e = best_push * 0.45
                            hit_e = True
                    else:
                        if best_push.length > push_e.length:
                            push_e = best_push
                            hit_e = True
                        if best_push.length * 0.45 > push_w.length:
                            push_w = best_push * 0.45
                            hit_w = True

            if hit_w or hit_e:
                if "palms_pressed_together" in contacts_all or ext["pose_id"] == "upper_hands_clasped_under_chin":
                    push_w = push_w - chest_axes[0] * push_w.dot(chest_axes[0])
                moved_any = True
                old_w = st["w"].copy()
                st["w"] = st["w"] + push_w
                st["e"] = st["e"] + push_e
                sw = st["w"] - st["sh"]
                if sw.length > max_arm_reach:
                    st["w"] = st["sh"] + sw.normalized() * max_arm_reach
                se = st["e"] - st["sh"]
                min_upper = 0.95 * seg["upperarm_len"]
                max_upper = 1.00 * seg["upperarm_len"]
                if se.length > 1e-4:
                    if se.length < min_upper:
                        st["e"] = st["sh"] + se.normalized() * min_upper
                    elif se.length > max_upper:
                        st["e"] = st["sh"] + se.normalized() * max_upper

                pb_el = arm_obj.pose.bones[f"{prefix}_elbow_ik"]
                pb_ha = arm_obj.pose.bones[f"{prefix}_hand_ik"]
                set_bone_arm_pose(pb_el, target_head_arm=st["e"])
                bpy.context.view_layer.update()
                eval_el = arm_obj.pose.bones[f"upperarm02.{side}"].tail.copy()
                # Keep wrist on rigid forearm shell around evaluated elbow so lowerarm02 IK stays attached.
                ew = st["w"] - eval_el
                min_fore = 0.95 * seg["forearm_len"]
                max_fore = 0.99 * seg["forearm_len"]
                if ew.length > 1e-4:
                    if ew.length < min_fore:
                        st["w"] = eval_el + ew.normalized() * min_fore
                    elif ew.length > max_fore:
                        st["w"] = eval_el + ew.normalized() * max_fore
                st["ht"] = st["ht"] + (st["w"] - old_w)

                hand_rot = _compute_hand_rot_arm(arm_obj, side, st["w"], eval_el, st["ht"], R_chest_eval, head_center, ext)
                set_bone_arm_pose(pb_ha, target_head_arm=st["w"], target_rot_arm_3x3=hand_rot)
        bpy.context.view_layer.update()
        if not moved_any:
            break

    # Final global untwist pass after BVH clearance so saved IK & shoulder rotations stay <= 68 deg.
    for side, prefix in (("L", "left"), ("R", "right")):
        st = arm_state[side]
        eval_el = arm_obj.pose.bones[f"upperarm02.{side}"].tail.copy()
        hand_rot = _compute_hand_rot_arm(arm_obj, side, st["w"], eval_el, st["ht"], R_chest_eval, head_center, ext)
        _untwist_arm_and_wrist(arm_obj, side, prefix, st["w"], hand_rot)
    bpy.context.view_layer.update()

    for side, prefix in (("L", "left"), ("R", "right")):
        ik_targets_arm[f"{prefix}_elbow_ik"] = arm_state[side]["e"].copy()
        ik_targets_arm[f"{prefix}_hand_ik"] = arm_state[side]["w"].copy()

    # Keep scalar hand_curl synchronized for backward compatibility
    hc = {
        "left": round(float(sum(finger_curls["left"][1:]) / 4.0), 4),
        "right": round(float(sum(finger_curls["right"][1:]) / 4.0), 4),
    }

    # 7. Grounding (full_body only: shift root + root-space leg IK targets so min_mesh_z == 0.0)
    if not is_upper:
        verts = _measure_mesh_verts_arm(mesh_obj)
        min_z = min(v.z for v in verts)
        dz = -min_z
        ground_offset_z = dz

        pb_root = arm_obj.pose.bones["root"]
        new_root_head = pb_root.head.copy() + Vector((0.0, 0.0, dz))
        set_bone_arm_pose(pb_root, target_head_arm=new_root_head)
        for lk in ("left_knee_ik", "left_foot_ik", "right_knee_ik", "right_foot_ik"):
            pb_l = arm_obj.pose.bones[lk]
            new_l_head = pb_l.head.copy() + Vector((0.0, 0.0, dz))
            set_bone_arm_pose(pb_l, target_head_arm=new_l_head)
            ik_targets_arm[lk] = new_l_head
        bpy.context.view_layer.update()

        for ak in UPPER_BODY_IK_BONES:
            ik_targets_arm[ak] = arm_obj.pose.bones[ak].head.copy()

        verts_g = _measure_mesh_verts_arm(mesh_obj)
        px, py = float(pb_root.head.x), float(pb_root.head.y)
        pelvis_head_z = float(pb_root.head.z)
        near_zs = [
            v.z for v in verts_g
            if (v.x - px) ** 2 + (v.y - py) ** 2 <= 0.18 ** 2 and v.z <= pelvis_head_z + 0.02
        ]
        if base_posture == "sitting":
            seat_height_m = round(float(min(near_zs) + 0.015), 5) if near_zs else 0.45
            hip_z = round(float(pelvis_head_z - seat_height_m), 5)
        else:
            hip_z = round(float(pelvis_head_z), 5)
    else:
        for ak in UPPER_BODY_IK_BONES:
            ik_targets_arm[ak] = arm_obj.pose.bones[ak].head.copy()

    # Record chest-space arm IK targets & orientations for retargeting onto non-canonical rigs (e.g. sitting_neutral.blend)
    sp1_inv = arm_obj.pose.bones["spine01"].matrix.inverted()
    sp1_rot_inv = sp1_inv.to_3x3()
    ik_targets_chest = {
        ak: _round_vec(sp1_inv @ arm_obj.pose.bones[ak].head)
        for ak in UPPER_BODY_IK_BONES
    }
    ik_rots_chest = {
        ak: _round_vec((sp1_rot_inv @ arm_obj.pose.bones[ak].matrix.to_3x3()).to_euler("XYZ"), 6)
        for ak in UPPER_BODY_IK_BONES
    }

    # Capture bone-local pose channels
    bones_out: dict[str, dict[str, Any]] = {}
    fk_list = UPPER_BODY_FK_BONES if is_upper else FK_APPLY_ORDER
    ik_list = UPPER_BODY_IK_BONES if is_upper else ALL_IK_BONES
    ik_rots_arm = {
        bn: _round_vec(arm_obj.pose.bones[bn].matrix.to_3x3().to_euler("XYZ"), 6)
        for bn in ik_list
    }

    for bn in fk_list:
        pb = arm_obj.pose.bones[bn]
        rec: dict[str, Any] = {
            "rot_xyz": _round_vec(pb.rotation_euler if pb.rotation_mode != "QUATERNION" else pb.rotation_quaternion.to_euler("XYZ"), 6)
        }
        if bn == "root":
            rec["loc"] = _round_vec(pb.location, 6)
        bones_out[bn] = rec

    for bn in ik_list:
        pb = arm_obj.pose.bones[bn]
        bones_out[bn] = {
            "loc": _round_vec(pb.location, 6),
            "rot_xyz": _round_vec(pb.rotation_euler if pb.rotation_mode != "QUATERNION" else pb.rotation_quaternion.to_euler("XYZ"), 6),
        }

    # Record canonical rest heads for safety checking during Phase 4 retargeting
    canonical_ik_rest_heads = {
        bn: _round_vec(arm_obj.data.bones[bn].head_local, 6)
        for bn in ALL_IK_BONES
    }

    # Evaluate final joint health metrics BEFORE round-trip
    eval_joints = {
        "pelvis": 0.5 * (arm_obj.pose.bones["upperleg01.L"].head + arm_obj.pose.bones["upperleg01.R"].head),
        "l_hip": arm_obj.pose.bones["upperleg01.L"].head.copy(),
        "r_hip": arm_obj.pose.bones["upperleg01.R"].head.copy(),
        "spine_mid": arm_obj.pose.bones["spine03"].head.copy(),
        "chest": arm_obj.pose.bones["spine01"].head.copy(),
        "neck": arm_obj.pose.bones["neck01"].head.copy(),
        "head_base": arm_obj.pose.bones["head"].head.copy(),
        "head": arm_obj.pose.bones["head"].tail.copy(),
        "l_shoulder": arm_obj.pose.bones["upperarm01.L"].head.copy(),
        "r_shoulder": arm_obj.pose.bones["upperarm01.R"].head.copy(),
        "l_elbow": arm_obj.pose.bones["upperarm02.L"].tail.copy(),
        "r_elbow": arm_obj.pose.bones["upperarm02.R"].tail.copy(),
        "l_wrist": arm_obj.pose.bones["wrist.L"].head.copy(),
        "r_wrist": arm_obj.pose.bones["wrist.R"].head.copy(),
        "l_knee": arm_obj.pose.bones["upperleg02.L"].tail.copy(),
        "r_knee": arm_obj.pose.bones["upperleg02.R"].tail.copy(),
        "l_ankle": arm_obj.pose.bones["foot.L"].head.copy(),
        "r_ankle": arm_obj.pose.bones["foot.R"].head.copy(),
        "l_toe": arm_obj.pose.bones["foot.L"].tail.copy(),
        "r_toe": arm_obj.pose.bones["foot.R"].tail.copy(),
    }

    wrist_err_l = (eval_joints["l_wrist"] - ik_targets_arm["left_hand_ik"]).length
    wrist_err_r = (eval_joints["r_wrist"] - ik_targets_arm["right_hand_ik"]).length
    elbow_err_l = (eval_joints["l_elbow"] - ik_targets_arm["left_elbow_ik"]).length
    elbow_err_r = (eval_joints["r_elbow"] - ik_targets_arm["right_elbow_ik"]).length
    verts_final = _measure_mesh_verts_arm(mesh_obj)
    min_z_final = min(v.z for v in verts_final)
    has_nan = any(
        not math.isfinite(x)
        for v in eval_joints.values()
        for x in (v.x, v.y, v.z)
    )

    bvh_body_f, bvh_head_f = _build_body_bvhtrees(mesh_obj, poly_groups)
    geom_health = _measure_penetration_and_wrist_bend(arm_obj, bvh_body_f, bvh_head_f, R_chest_eval)

    preset: dict[str, Any] = {
        "schema_version": 1,
        "pose_id": ext["pose_id"],
        "stem": ext["stem"],
        "category": ext["category"],
        "title": ext["title"],
        "description": ext["description"],
        "layer": layer,
        "base_posture": base_posture,
        "canonical_rig": "standing_neutral_01.blend",
        "hip_z": hip_z,
        "seat_height_m": seat_height_m,
        "ground_offset_z": round(float(ground_offset_z), 5),
        "canonical_ik_rest_heads": canonical_ik_rest_heads,
        "bones": bones_out,
        "ik_targets_arm": {k: _round_vec(v) for k, v in ik_targets_arm.items()},
        "ik_rots_arm": ik_rots_arm,
        "ik_targets_chest": ik_targets_chest,
        "ik_rots_chest": ik_rots_chest,
        "hand_curl": {
            "left": round(float(hc.get("left", 0.20)), 4),
            "right": round(float(hc.get("right", 0.20)), 4),
        },
        "finger_curls": finger_curls,
        "finger_spread": finger_spread,
        "hand_style": hand_style,
        "hand_hints": ext.get("hand_hints", {}),
        "tags": ext.get("tags", []),
    }

    # 8. Exact round-trip verification: reset -> apply_pose_preset -> compare eval joints
    reset_mpfb_pose(arm_obj, layer="full_body")
    apply_pose_preset(arm_obj, preset, layer="auto")
    max_rt_err = 0.0
    for jn, ref_p in eval_joints.items():
        if jn == "pelvis":
            cur_p = 0.5 * (arm_obj.pose.bones["upperleg01.L"].head + arm_obj.pose.bones["upperleg01.R"].head)
        elif jn == "l_hip":
            cur_p = arm_obj.pose.bones["upperleg01.L"].head
        elif jn == "r_hip":
            cur_p = arm_obj.pose.bones["upperleg01.R"].head
        elif jn == "spine_mid":
            cur_p = arm_obj.pose.bones["spine03"].head
        elif jn == "chest":
            cur_p = arm_obj.pose.bones["spine01"].head
        elif jn == "neck":
            cur_p = arm_obj.pose.bones["neck01"].head
        elif jn == "head_base":
            cur_p = arm_obj.pose.bones["head"].head
        elif jn == "head":
            cur_p = arm_obj.pose.bones["head"].tail
        elif jn == "l_shoulder":
            cur_p = arm_obj.pose.bones["upperarm01.L"].head
        elif jn == "r_shoulder":
            cur_p = arm_obj.pose.bones["upperarm01.R"].head
        elif jn == "l_elbow":
            cur_p = arm_obj.pose.bones["upperarm02.L"].tail
        elif jn == "r_elbow":
            cur_p = arm_obj.pose.bones["upperarm02.R"].tail
        elif jn == "l_wrist":
            cur_p = arm_obj.pose.bones["wrist.L"].head
        elif jn == "r_wrist":
            cur_p = arm_obj.pose.bones["wrist.R"].head
        elif jn == "l_knee":
            cur_p = arm_obj.pose.bones["upperleg02.L"].tail
        elif jn == "r_knee":
            cur_p = arm_obj.pose.bones["upperleg02.R"].tail
        elif jn == "l_ankle":
            cur_p = arm_obj.pose.bones["foot.L"].head
        elif jn == "r_ankle":
            cur_p = arm_obj.pose.bones["foot.R"].head
        elif jn == "l_toe":
            cur_p = arm_obj.pose.bones["foot.L"].tail
        elif jn == "r_toe":
            cur_p = arm_obj.pose.bones["foot.R"].tail
        else:
            continue
        max_rt_err = max(max_rt_err, float((cur_p - ref_p).length))

    health = {
        "has_nan": has_nan,
        "wrist_err_l_m": round(float(wrist_err_l), 5),
        "wrist_err_r_m": round(float(wrist_err_r), 5),
        "elbow_err_l_m": round(float(elbow_err_l), 5),
        "elbow_err_r_m": round(float(elbow_err_r), 5),
        "max_penetration_m": geom_health["max_penetration_m"],
        "penetrating_samples": geom_health["penetrating_samples"],
        "max_wrist_bend_deg": geom_health["max_wrist_bend_deg"],
        "max_wrist_twist_deg": geom_health["max_wrist_twist_deg"],
        "min_mesh_z_m": round(float(min_z_final), 5),
        "roundtrip_max_err_m": round(float(max_rt_err), 6),
        "eval_joints": {k: _round_vec(v, 5) for k, v in eval_joints.items()},
    }
    return preset, health


def _setup_workbench_scene(scene: bpy.types.Scene, mesh_obj: bpy.types.Object) -> bpy.types.Object:
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.resolution_x = 480
    scene.render.resolution_y = 640
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.film_transparent = False

    # Pure white background + clean studio clay mannequin look matching source WebPs.
    if scene.world is None:
        scene.world = bpy.data.worlds.new("QA_World")
    scene.world.color = (1.0, 1.0, 1.0)
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = "SINGLE"
    scene.display.shading.single_color = (0.76, 0.76, 0.78)
    scene.display.shading.show_cavity = True
    scene.display.shading.cavity_type = "BOTH"
    scene.display.shading.show_object_outline = False
    scene.display.shading.show_shadows = False

    cam_data = bpy.data.cameras.new("QA_OrthoCam")
    cam_data.type = "ORTHO"
    cam_obj = bpy.data.objects.new("QA_OrthoCam", cam_data)
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    # Hide armature helper bone shapes if any
    for obj in bpy.data.objects:
        if obj.type == "ARMATURE":
            obj.hide_render = True
        elif obj == mesh_obj:
            obj.hide_render = False
            obj.hide_viewport = False
    return cam_obj


def _render_verification_views(
    scene: bpy.types.Scene,
    cam_obj: bpy.types.Object,
    mesh_obj: bpy.types.Object,
    arm_obj: bpy.types.Object,
    ext: dict[str, Any],
    health: dict[str, Any],
) -> None:
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    pid = ext["pose_id"]
    is_upper = ext["layer"] == "upper_body"

    verts = _measure_mesh_verts_arm(mesh_obj)
    waist_z = None
    if is_upper:
        waist_z = float(arm_obj.pose.bones["spine04"].head.z)
        crop_verts = [v for v in verts if v.z >= waist_z]
        if len(crop_verts) > 50:
            verts = crop_verts

    w_px, h_px = 480, 640
    aspect = w_px / h_px
    eval_joints = {k: Vector(v) for k, v in health["eval_joints"].items()}
    # Add eye/nose/ear approx for projection error measurement
    eye_l = arm_obj.pose.bones["eye.L"].head.copy()
    eye_r = arm_obj.pose.bones["eye.R"].head.copy()
    head_mat = arm_obj.pose.bones["head"].matrix.to_3x3() @ arm_obj.data.bones["head"].matrix_local.to_3x3().inverted()
    eval_joints["nose"] = 0.5 * (eye_l + eye_r) + head_mat @ Vector((0.0, -0.028, -0.024))
    eval_joints["l_ear"] = 0.5 * (eye_l + eye_r) + head_mat @ Vector((0.078, 0.071, -0.005))
    eval_joints["r_ear"] = 0.5 * (eye_l + eye_r) + head_mat @ Vector((-0.078, 0.071, -0.005))

    proj_out: dict[str, Any] = {
        "pose_id": pid,
        "health": {k: v for k, v in health.items() if k != "eval_joints"},
        "views": {},
    }

    for vk in ("front", "three_quarter", "side"):
        cb = ext["views"][vk]["cam_basis"]
        u_ax = Vector(cb["u_axis"]).normalized()
        v_down = Vector(cb["v_down"]).normalized()
        c_dir = Vector(cb["cam_dir"]).normalized()
        up_ax = -v_down

        # Project mesh verts into camera u/up coords to compute exact bbox
        us = [v.dot(u_ax) for v in verts]
        vs = [v.dot(up_ax) for v in verts]
        u_min, u_max = min(us), max(us)
        v_min, v_max = (waist_z, max(vs)) if (is_upper and waist_z is not None) else (min(vs), max(vs))
        u_ctr = 0.5 * (u_min + u_max)
        span_u = max(0.25, (u_max - u_min) * 1.18)
        if is_upper and waist_z is not None:
            span_v = max(0.25, (v_max - v_min) * 1.10)
            ortho_scale = max(span_v, span_u / aspect)
            # Pin bottom of orthographic frame directly at waist_z so hips don't leak into bust crop.
            v_ctr = v_min + ortho_scale * 0.5
        else:
            span_v = max(0.25, (v_max - v_min) * 1.18)
            ortho_scale = max(span_v, span_u / aspect)
            v_ctr = 0.5 * (v_min + v_max)
        cam_obj.data.ortho_scale = ortho_scale
        cam_obj.data.clip_start = 0.1
        cam_obj.data.clip_end = 20.0

        # Camera center in world/armature space
        target_c = u_ax * u_ctr + up_ax * v_ctr + c_dir * 0.0
        # Include depth center so near/far clipping never trims body
        ds = [v.dot(c_dir) for v in verts]
        d_ctr = 0.5 * (min(ds) + max(ds))
        target_c = u_ax * u_ctr + up_ax * v_ctr + c_dir * d_ctr
        cam_pos = target_c + c_dir * 5.0
        cam_obj.location = cam_pos
        # Blender camera local axes: +X=right (u_ax), +Y=up (up_ax), +Z=backward toward cam (c_dir)
        rot_m = Matrix((u_ax, up_ax, c_dir)).transposed()
        cam_obj.rotation_euler = rot_m.to_euler("XYZ")

        out_png = RENDERS_DIR / f"{pid}_{VIEW_FILE_SUFFIX[vk]}.png"
        scene.render.filepath = str(out_png)
        bpy.ops.render.render(write_still=True)

        # Project evaluated joints into 480x640 pixel coords
        scale_px_per_m = h_px / ortho_scale
        j_proj = {}
        for jn, pt in eval_joints.items():
            du = (pt - target_c).dot(u_ax)
            dv = (pt - target_c).dot(v_down)
            j_proj[jn] = [
                round(w_px * 0.5 + du * scale_px_per_m, 2),
                round(h_px * 0.5 + dv * scale_px_per_m, 2),
            ]
        proj_out["views"][vk] = {
            "render_path": f"blender/pose_library/qa/renders/{out_png.name}",
            "ortho_scale": round(float(ortho_scale), 5),
            "joints_2d": j_proj,
        }

    (RENDERS_DIR / f"{pid}.proj.json").write_text(json.dumps(proj_out, indent=2) + "\n", encoding="utf-8")


def _parse_args() -> tuple[list[str] | None, Path | None, bool, bool, bool]:
    argv = sys.argv
    args = argv[argv.index("--") + 1:] if "--" in argv else []
    pose_ids = []
    manifest_path: Path | None = None
    bake_blend = False
    skip_render = False
    skip_existing = False
    i = 0
    while i < len(args):
        if args[i] == "--pose-id" and i + 1 < len(args):
            pose_ids.append(args[i + 1])
            i += 2
        elif args[i] == "--manifest" and i + 1 < len(args):
            manifest_path = Path(args[i + 1])
            i += 2
        elif args[i] == "--bake-blend":
            bake_blend = True
            i += 1
        elif args[i] == "--skip-render":
            skip_render = True
            i += 1
        elif args[i] == "--skip-existing":
            skip_existing = True
            i += 1
        else:
            i += 1
    return (pose_ids or None), manifest_path, bake_blend, skip_render, skip_existing


def main() -> int:
    pose_ids, manifest_path, bake_blend, skip_render, skip_existing = _parse_args()
    rig_profile = json.loads(RIG_PROFILE_PATH.read_text(encoding="utf-8"))
    ext_files = sorted(EXTRACTED_DIR.glob("*.3d.json"))
    if manifest_path is not None:
        manifest_entries = json.loads(manifest_path.read_text(encoding="utf-8"))
        allowed_ids = {e["pose_id"] for e in manifest_entries}
        ext_files = [p for p in ext_files if p.name.replace(".3d.json", "") in allowed_ids]
    if pose_ids:
        wanted = set(pose_ids)
        ext_files = [p for p in ext_files if p.name.replace(".3d.json", "") in wanted]
    if skip_existing:
        filtered = []
        skipped = 0
        for p in ext_files:
            pid = p.name.replace(".3d.json", "")
            preset_ok = (PRESETS_DIR / f"{pid}.json").is_file()
            proj_ok = skip_render or (RENDERS_DIR / f"{pid}.proj.json").is_file()
            if preset_ok and proj_ok:
                skipped += 1
            else:
                filtered.append(p)
        ext_files = filtered
        if skipped:
            print(f"Skipping {skipped} already-solved pose(s).")
        if not ext_files:
            print("All target poses are already solved.")
            return 0
    if not ext_files:
        print("ERROR: no extracted *.3d.json files found", file=sys.stderr)
        return 1

    PRESETS_DIR.mkdir(parents=True, exist_ok=True)
    if bake_blend:
        BAKED_DIR.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.open_mainfile(filepath=str(STANDING_BLEND))
    scene = bpy.context.scene
    arm_obj = bpy.data.objects["Human.rig"]
    mesh_obj = bpy.data.objects["Human"]
    cam_obj = _setup_workbench_scene(scene, mesh_obj)
    poly_groups = _classify_mesh_polygons(mesh_obj, arm_obj)

    for idx, ef in enumerate(ext_files, 1):
        ext = json.loads(ef.read_text(encoding="utf-8"))
        preset, health = _solve_pose(arm_obj, mesh_obj, ext, rig_profile, poly_groups)
        out_preset = PRESETS_DIR / f"{ext['pose_id']}.json"
        out_preset.write_text(json.dumps(preset, indent=2) + "\n", encoding="utf-8")

        if bake_blend:
            bpy.ops.wm.save_as_mainfile(filepath=str(BAKED_DIR / f"{ext['pose_id']}.blend"), copy=True)

        if not skip_render:
            _render_verification_views(scene, cam_obj, mesh_obj, arm_obj, ext, health)

        print(
            f"[{idx:02d}/{len(ext_files):02d}] {ext['pose_id']:36s} "
            f"rt_err={health['roundtrip_max_err_m']*1000:.2f}mm "
            f"wrist=({health['wrist_err_l_m']:.3f},{health['wrist_err_r_m']:.3f})m "
            f"pen={health['max_penetration_m']*100:.1f}cm({health['penetrating_samples']}) "
            f"wbend={health['max_wrist_bend_deg']:.0f}deg nan={health['has_nan']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
