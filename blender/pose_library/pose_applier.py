"""Reusable MPFB2 neutral-rig JSON pose preset applier (pure bpy + mathutils).

Applies schema_version=1 JSON pose presets generated from standing_neutral_01.blend
onto an MPFB2 default_ik armature (`Human.rig` or duplicated `Char_*.rig`).

Zero external pip dependencies so Phase 4 (director_setup.py / neutral_actor_spawner.py)
can import this directly inside Blender.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import bpy
from mathutils import Euler, Matrix, Quaternion, Vector

_BASELINE_POSES: dict[int, dict[str, Any]] = {}
_SPINE_COMPOSE_BONES = ("spine04", "spine03", "spine02", "spine01")

UPPER_BODY_FK_BONES = (
    "spine04",
    "spine03",
    "spine02",
    "spine01",
    "clavicle.L",
    "shoulder01.L",
    "upperarm01.L",
    "lowerarm01.L",
    "lowerarm02.L",
    "clavicle.R",
    "shoulder01.R",
    "upperarm01.R",
    "lowerarm01.R",
    "lowerarm02.R",
    "neck01",
    "neck02",
    "neck03",
    "head",
)

UPPER_BODY_IK_BONES = (
    "left_elbow_ik",
    "left_hand_ik",
    "right_elbow_ik",
    "right_hand_ik",
)

HEAD_AIM_BONES = {"neck01", "neck02", "neck03", "head"}
_FINGER_SEG_BONES_R = tuple(
    f"finger{f}-{s}.R" for f in (1, 2, 3, 4, 5) for s in (1, 2, 3)
)
_FINGER_SEG_BONES_L = tuple(
    f"finger{f}-{s}.L" for f in (1, 2, 3, 4, 5) for s in (1, 2, 3)
)

UPPER_BODY_GRIP_BONES = (
    "left_master_grip",
    "right_master_grip",
    "left_finger1_grip",
    "left_finger2_grip",
    "left_finger3_grip",
    "left_finger4_grip",
    "left_finger5_grip",
    "right_finger1_grip",
    "right_finger2_grip",
    "right_finger3_grip",
    "right_finger4_grip",
    "right_finger5_grip",
) + _FINGER_SEG_BONES_L + _FINGER_SEG_BONES_R

RIGHT_HAND_HOLD_BONES = {
    "upperarm01.R",
    "lowerarm01.R",
    "lowerarm02.R",
    "right_hand_ik",
    "right_elbow_ik",
    "right_master_grip",
    "right_finger1_grip",
    "right_finger2_grip",
    "right_finger3_grip",
    "right_finger4_grip",
    "right_finger5_grip",
    *_FINGER_SEG_BONES_R,
}

LEG_IK_BONES = ("left_knee_ik", "left_foot_ik", "right_knee_ik", "right_foot_ik")
ARM_IK_BONES = UPPER_BODY_IK_BONES
ALL_IK_BONES = ARM_IK_BONES + LEG_IK_BONES

DECOUPLED_IK_TIP_BONES = ("lowerarm02.L", "lowerarm02.R", "lowerleg02.L", "lowerleg02.R")
LIMB_IK_LIMIT_BONES = (
    "upperarm01.L", "upperarm02.L", "lowerarm01.L", "lowerarm02.L",
    "upperarm01.R", "upperarm02.R", "lowerarm01.R", "lowerarm02.R",
    "upperleg01.L", "upperleg02.L", "lowerleg01.L", "lowerleg02.L",
    "upperleg01.R", "upperleg02.R", "lowerleg01.R", "lowerleg02.R",
)


def configure_mpfb_ik_mode(
    arm_obj: bpy.types.Object,
    decoupled: bool = True,
    skip_right_arm: bool = False,
) -> None:
    """Switch MPFB2 limb IK between decoupled 2-bone chains (Option A) and default 4-bone chains.

    Decoupled mode prevents `lowerarm02`/`lowerleg02` IK (`chain_count=4`) from overwriting
    `upperarm02`/`upperleg02` elbow/knee IK (`chain_count=2`) and relaxes limb IK rotation
    limits that otherwise block natural crossed-arm, raised-hand, and crouched poses.
    Purely runtime on the in-memory armature — does not modify any `.blend` file on disk.
    """
    chain_len = 2 if decoupled else 4
    for bn in DECOUPLED_IK_TIP_BONES:
        if skip_right_arm and bn == "lowerarm02.R":
            continue
        pb = arm_obj.pose.bones.get(bn)
        if pb is None:
            continue
        for c in pb.constraints:
            if c.type == "IK":
                c.chain_count = chain_len

    for bn in LIMB_IK_LIMIT_BONES:
        if skip_right_arm and bn in ("upperarm01.R", "upperarm02.R", "lowerarm01.R", "lowerarm02.R"):
            continue
        pb = arm_obj.pose.bones.get(bn)
        if pb is None:
            continue
        if decoupled:
            pb.use_ik_limit_x = False
            pb.use_ik_limit_y = False
            pb.use_ik_limit_z = False
        elif bn in ("upperarm01.L", "upperarm01.R", "lowerarm01.L", "lowerarm01.R"):
            pb.use_ik_limit_x = True
            pb.use_ik_limit_y = True
            pb.use_ik_limit_z = False
        elif bn in ("upperleg01.L", "upperleg01.R"):
            pb.use_ik_limit_x = True
            pb.use_ik_limit_y = True
            pb.use_ik_limit_z = True
        elif bn in ("lowerleg01.L", "lowerleg01.R"):
            pb.use_ik_limit_x = True
            pb.use_ik_limit_y = True
            pb.use_ik_limit_z = False

FK_APPLY_ORDER = (
    "root",
    "spine05",
    "spine04",
    "spine03",
    "spine02",
    "spine01",
    "clavicle.L",
    "shoulder01.L",
    "upperarm01.L",
    "lowerarm01.L",
    "lowerarm02.L",
    "clavicle.R",
    "shoulder01.R",
    "upperarm01.R",
    "lowerarm01.R",
    "lowerarm02.R",
    "neck01",
    "neck02",
    "neck03",
    "head",
)


def _is_finger_bone(name: str) -> bool:
    return name.startswith("finger") or name.startswith("metacarpal") or name.endswith("_grip")


def get_bone_base_matrix(pb: bpy.types.PoseBone) -> Matrix:
    """Return the armature-space transform of `pb` when its pose basis is identity."""
    if pb.parent is not None:
        return pb.parent.matrix @ pb.parent.bone.matrix_local.inverted() @ pb.bone.matrix_local
    return pb.bone.matrix_local.copy()


def set_bone_arm_pose(
    pb: bpy.types.PoseBone,
    target_head_arm: Vector | None = None,
    target_rot_arm_3x3: Matrix | None = None,
) -> None:
    """Set `pb.location` and/or `pb.rotation_*` so its armature-space head/orientation match targets.

    Assumes `bpy.context.view_layer.update()` has been called after modifying any parent bones.
    """
    m_base = get_bone_base_matrix(pb)
    if target_head_arm is not None:
        pb.location = m_base.inverted() @ Vector(target_head_arm)
    if target_rot_arm_3x3 is not None:
        r_local = m_base.to_3x3().inverted() @ target_rot_arm_3x3
        if pb.rotation_mode == "QUATERNION":
            pb.rotation_quaternion = r_local.to_quaternion()
        else:
            mode = pb.rotation_mode if len(pb.rotation_mode) == 3 else "XYZ"
            pb.rotation_euler = r_local.to_euler(mode)


def reset_mpfb_pose(arm_obj: bpy.types.Object, layer: str = "full_body") -> None:
    """Zero pose bone channels cleanly (full body or upper body only)."""
    if layer == "upper_body":
        target_names = set(UPPER_BODY_FK_BONES) | set(UPPER_BODY_IK_BONES) | set(UPPER_BODY_GRIP_BONES)
        for pb in arm_obj.pose.bones:
            if pb.name in target_names or _is_finger_bone(pb.name):
                pb.location = (0.0, 0.0, 0.0)
                pb.rotation_euler = (0.0, 0.0, 0.0)
                pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
                pb.scale = (1.0, 1.0, 1.0)
        return

    for pb in arm_obj.pose.bones:
        pb.location = (0.0, 0.0, 0.0)
        pb.rotation_euler = (0.0, 0.0, 0.0)
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        pb.scale = (1.0, 1.0, 1.0)


def _baseline_bone_names() -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for bn in (*FK_APPLY_ORDER, *ALL_IK_BONES, *UPPER_BODY_GRIP_BONES):
        if bn not in seen:
            seen.add(bn)
            out.append(bn)
    return out


def capture_baseline_pose(arm_obj: bpy.types.Object) -> dict[str, Any]:
    """Idempotently capture the rig's original resting/spawn pose before applying any preset."""
    ptr = arm_obj.as_pointer()
    cached = _BASELINE_POSES.get(ptr)
    if cached is not None and cached.get("name") == arm_obj.name:
        return cached

    tip_pb = arm_obj.pose.bones.get("lowerarm02.L")
    was_decoupled = False
    if tip_pb is not None:
        for c in tip_pb.constraints:
            if c.type == "IK":
                was_decoupled = c.chain_count == 2
                break

    bones: dict[str, dict[str, Any]] = {}
    for bn in _baseline_bone_names():
        pb = arm_obj.pose.bones.get(bn)
        if pb is None:
            continue
        bones[bn] = {
            "loc": tuple(float(v) for v in pb.location),
            "rot_euler": tuple(float(v) for v in pb.rotation_euler),
            "rot_quat": tuple(float(v) for v in pb.rotation_quaternion),
            "rot_mode": str(pb.rotation_mode),
        }

    rec = {
        "name": arm_obj.name,
        "was_decoupled": was_decoupled,
        "bones": bones,
    }
    _BASELINE_POSES[ptr] = rec
    return rec


def restore_baseline_pose(
    arm_obj: bpy.types.Object,
    layer: str = "full_body",
    frame: int | None = None,
    respect_head_aim: bool = False,
    respect_hand_hold: bool = False,
) -> None:
    """Restore cached baseline channels (idempotent if none was captured yet)."""
    cached = _BASELINE_POSES.get(arm_obj.as_pointer())
    if cached is None or cached.get("name") != arm_obj.name:
        return

    skip_bones: set[str] = set()
    if respect_head_aim:
        skip_bones |= HEAD_AIM_BONES
    if respect_hand_hold:
        skip_bones |= RIGHT_HAND_HOLD_BONES

    if layer == "upper_body":
        allowed = set(UPPER_BODY_FK_BONES) | set(UPPER_BODY_IK_BONES) | set(UPPER_BODY_GRIP_BONES)
    else:
        allowed = set(_baseline_bone_names())

    for bn, bstate in cached["bones"].items():
        if bn not in allowed or bn in skip_bones:
            continue
        pb = arm_obj.pose.bones.get(bn)
        if pb is None:
            continue
        pb.rotation_mode = bstate["rot_mode"]
        pb.location = bstate["loc"]
        pb.rotation_euler = bstate["rot_euler"]
        pb.rotation_quaternion = bstate["rot_quat"]
        if frame is not None:
            _keyframe_bone(pb, frame, include_loc=True)

    if layer == "full_body" and not cached.get("was_decoupled", False):
        configure_mpfb_ik_mode(arm_obj, decoupled=False, skip_right_arm=respect_hand_hold)
    bpy.context.view_layer.update()


def _keyframe_bone(pb: bpy.types.PoseBone, frame: int, include_loc: bool = True) -> None:
    if include_loc:
        pb.keyframe_insert(data_path="location", frame=frame)
    if pb.rotation_mode == "QUATERNION":
        pb.keyframe_insert(data_path="rotation_quaternion", frame=frame)
    else:
        pb.keyframe_insert(data_path="rotation_euler", frame=frame)


def _is_canonical_rig_match(arm_obj: bpy.types.Object, preset: dict[str, Any]) -> bool:
    """Check whether `arm_obj` matches the canonical rest heads stored in `preset`."""
    expected_heads = preset.get("canonical_ik_rest_heads")
    if not expected_heads:
        return True
    for bn, exp in expected_heads.items():
        b = arm_obj.data.bones.get(bn)
        if b is None:
            return False
        if (b.head_local - Vector(exp)).length > 0.015:
            return False
    return True


def _set_euler_xyz(pb: bpy.types.PoseBone | None, deg_xyz: tuple[float, float, float], frame: int | None) -> None:
    if pb is None:
        return
    pb.rotation_mode = "XYZ"
    pb.rotation_euler = tuple(math.radians(v) for v in deg_xyz)
    if frame is not None:
        pb.keyframe_insert(data_path="rotation_euler", frame=frame)


def apply_finger_curls(
    arm_obj: bpy.types.Object,
    side: str,
    curls: list[float] | tuple[float, ...],
    spread: float = 0.55,
    style: str = "auto",
    frame: int | None = None,
) -> None:
    """Apply 3-joint per-finger curls `[thumb, index, middle, ring, pinky]` + adduction.

    Uses verified MPFB2 `Human.rig` constraints:
    - `finger{2..5}-1` copies `Z` (inf=1.0) from `finger*_grip`, while `finger{2..5}-2/3`
      only constrain `X` (inf=0.33), so we drive PIP/DIP `Z` directly for anatomical curl.
    - `finger{2..5}_grip.rotation_euler.x` adducts fingers together with identical sign on L & R.
    - `left_master_grip` / `right_master_grip` zeroed first (child grips use `ADD`).
    """
    pfx = "left" if side == "left" else "right"
    side_sfx = "L" if side == "left" else "R"
    _set_euler_xyz(arm_obj.pose.bones.get(f"{pfx}_master_grip"), (0.0, 0.0, 0.0), frame)

    if len(curls) != 5:
        return

    finger_sign = 1.0 if side == "left" else -1.0
    thumb_sign = -finger_sign
    sp = max(0.0, min(1.0, float(spread)))

    # Thumb (idx == 0)
    c0 = max(0.0, min(1.0, float(curls[0])))
    gy, s2x, s3x = 0.0, 0.0, 0.0
    if style == "prayer":
        # Verified in Blender 5.3.0: X=-30 aligns thumb downward beside index; Z=finger_sign*25 brings it into palm plane.
        gx, gz, s2z, s3z = -30.0, finger_sign * 25.0, 0.0, 0.0
    elif style == "thumbs_up":
        # Verified in Blender 5.3.0: all 3 thumb phalanges collinear along radial edge (ang12=0.08d, ang23=0.35d).
        gx, gy, gz = 81.5, thumb_sign * (-17.0), finger_sign * 34.5
        s2x, s2z = -8.0, thumb_sign * (-6.0)
        s3x, s3z = -51.5, thumb_sign * (-15.5)
    elif style == "flat_aligned":
        # Verified in Blender 5.3.0: dir=(-0.015, -0.358, -0.934), thumb aligned flat beside index.
        gx, gy, gz, s2z, s3z = -55.0, 0.0, finger_sign * 10.0, 0.0, 0.0
    elif style == "peace":
        # Tucks thumb cleanly over curled ring/pinky fingers.
        gx, gy, gz, s2z, s3z = -26.0, 0.0, thumb_sign * 54.0, thumb_sign * 50.0, thumb_sign * 45.0
    elif style == "pointing":
        # Verified in Blender 5.3.0: tucks thumb inward against the curled middle knuckle.
        gx, gz, s2z, s3z = -30.0, thumb_sign * 52.0, thumb_sign * 50.0, thumb_sign * 45.0
    elif style == "cupped":
        gx, gy, gz, s2z, s3z = -12.0, 0.0, thumb_sign * 18.0, thumb_sign * 14.0, thumb_sign * 12.0
    elif style == "ok_sign":
        # Verified via Blender 5.3.0 coordinate descent after reset_mpfb_pose: 0.26mm tip contact, 8.0cm open circle.
        gx, gy, gz, s2z, s3z = -10.0, finger_sign * 22.0, thumb_sign * 15.0, thumb_sign * 13.0, thumb_sign * 27.5
    elif style == "together":
        gx, gz, s2z, s3z = 0.0, thumb_sign * 24.0, thumb_sign * 12.0, thumb_sign * 10.0
    elif style == "pinch":
        gx, gz, s2z, s3z = 14.0, thumb_sign * 30.0, thumb_sign * 22.0, thumb_sign * 24.0
    else:
        gx = 18.0 * c0
        gz = thumb_sign * (14.0 * sp + 34.0 * c0)
        s2z = thumb_sign * 42.0 * c0
        s3z = thumb_sign * 40.0 * c0
    _set_euler_xyz(arm_obj.pose.bones.get(f"{pfx}_finger1_grip"), (gx, gy, gz), frame)
    _set_euler_xyz(arm_obj.pose.bones.get(f"finger1-2.{side_sfx}"), (s2x, 0.0, s2z), frame)
    _set_euler_xyz(arm_obj.pose.bones.get(f"finger1-3.{side_sfx}"), (s3x, 0.0, s3z), frame)

    # Fingers 2..5 (verified identical adduction X sign on L and R)
    adduct_deg = {2: 28.0, 3: 2.0, 4: -14.0, 5: -26.0}
    for idx in range(1, 5):
        f = idx + 1
        c = max(0.0, min(1.0, float(curls[idx])))
        if style == "prayer":
            # Verified in Blender 5.3.0: cancels MPFB2's ~28 deg resting inward finger cup so all 4 fingers lie dead-flat.
            mcp, pip, dip = -22.0, -8.0, -8.0
        elif style == "flat_aligned":
            mcp, pip, dip = -22.0, -8.0, -8.0
        elif style == "peace" and idx in (1, 2):
            mcp, pip, dip = -22.0, -8.0, -8.0
        elif style == "peace":
            mcp, pip, dip = 66.0 * c, 84.0 * c, 60.0 * c
        elif style == "pointing" and idx == 1:
            # Verified in Blender 5.3.0: dead-straight index finger along hand axis.
            mcp, pip, dip = -22.0, -8.0, -8.0
        elif style in ("pointing", "thumbs_up"):
            mcp, pip, dip = 66.0 * c, 84.0 * c, 60.0 * c
        elif style == "cupped":
            mcp, pip, dip = 18.0, 34.0, 22.0
        elif style == "ok_sign" and idx == 1:
            mcp, pip, dip = 14.5, 55.0, 43.5
        elif style == "ok_sign":
            mcp, pip, dip = -16.0, -4.0, -4.0
        elif style == "typing":
            mcp, pip, dip = 16.0 * c, 58.0 * c, 42.0 * c
        elif style == "pinch" and c < 0.35:
            mcp, pip, dip = 14.0 * c, 36.0 * c, 24.0 * c
        elif c <= 0.45:
            mcp, pip, dip = 36.0 * c, 62.0 * c, 42.0 * c
        else:
            mcp, pip, dip = 62.0 * c, 78.0 * c, 52.0 * c
        if style == "pointing" and idx == 1:
            adduct = 0.0
        elif style == "flat_aligned":
            adduct = {2: 14.0, 3: 2.0, 4: -10.0, 5: -20.0}[f]
        elif style == "peace" and idx == 1:
            adduct = -22.0
        elif style == "peace" and idx == 2:
            adduct = 18.0
        elif style == "cupped":
            adduct = adduct_deg[f] * 0.85
        elif style == "ok_sign" and idx == 1:
            adduct = 23.0
        elif style == "ok_sign":
            adduct = {3: 4.0, 4: -4.0, 5: -10.0}[f]
        else:
            adduct = adduct_deg[f] * sp
        _set_euler_xyz(
            arm_obj.pose.bones.get(f"{pfx}_finger{f}_grip"),
            (adduct, 0.0, finger_sign * mcp),
            frame,
        )
        _set_euler_xyz(arm_obj.pose.bones.get(f"finger{f}-2.{side_sfx}"), (0.0, 0.0, finger_sign * pip), frame)
        _set_euler_xyz(arm_obj.pose.bones.get(f"finger{f}-3.{side_sfx}"), (0.0, 0.0, finger_sign * dip), frame)


def apply_hand_curl(arm_obj: bpy.types.Object, side: str, curl: float, frame: int | None = None) -> None:
    """Apply uniform finger curl (`0.0` open .. `1.0` fist) using verified per-finger Z-curl axes."""
    c = max(0.0, min(1.0, float(curl)))
    apply_finger_curls(arm_obj, side, [c * 0.85, c, c, c, c], frame=frame)


def load_pose_preset(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def apply_pose_preset(
    arm_obj: bpy.types.Object,
    preset: dict[str, Any],
    frame: int | None = None,
    layer: str = "auto",
    respect_head_aim: bool = False,
    respect_hand_hold: bool = False,
) -> None:
    """Apply a schema_version=1 JSON pose preset to an MPFB2 armature.

    Args:
        arm_obj: Target Blender armature object (`Human.rig`).
        preset: Parsed preset dict.
        frame: Optional timeline frame to keyframe applied channels.
        layer: `"auto"` (use `preset["layer"]`), `"full_body"`, or `"upper_body"`.
        respect_head_aim: If True, skip writing neck/head bones so eye-line aiming wins.
        respect_hand_hold: If True, skip writing right arm IK / grip so prop-holding IK wins.
    """
    baseline = capture_baseline_pose(arm_obj)
    eff_layer = preset.get("layer", "full_body") if layer == "auto" else layer
    bones_data: dict[str, dict[str, Any]] = preset.get("bones", {})
    skip_bones: set[str] = set()
    if respect_head_aim:
        skip_bones |= HEAD_AIM_BONES
    if respect_hand_hold:
        skip_bones |= RIGHT_HAND_HOLD_BONES

    use_direct = _is_canonical_rig_match(arm_obj, preset)

    if eff_layer == "upper_body":
        allowed_fk = set(UPPER_BODY_FK_BONES)
        allowed_ik = set(UPPER_BODY_IK_BONES)
        if not use_direct:
            restore_baseline_pose(
                arm_obj,
                layer="upper_body",
                respect_head_aim=respect_head_aim,
                respect_hand_hold=respect_hand_hold,
            )
        else:
            reset_mpfb_pose(arm_obj, layer="upper_body")
    else:
        allowed_fk = set(FK_APPLY_ORDER)
        allowed_ik = set(ALL_IK_BONES)
        reset_mpfb_pose(arm_obj, layer="full_body")

    configure_mpfb_ik_mode(arm_obj, decoupled=True, skip_right_arm=respect_hand_hold)

    # 1. Apply FK chain in parent-to-child order
    baseline_bones = baseline.get("bones", {})
    for bn in FK_APPLY_ORDER:
        if bn not in allowed_fk or bn in skip_bones:
            continue
        spec = bones_data.get(bn)
        pb = arm_obj.pose.bones.get(bn)
        if spec is None or pb is None:
            continue
        if "loc" in spec and spec["loc"] is not None:
            pb.location = tuple(float(v) for v in spec["loc"])
        if "rot_xyz" in spec and spec["rot_xyz"] is not None:
            rot_preset = Euler(tuple(float(v) for v in spec["rot_xyz"]), "XYZ")
            if eff_layer == "upper_body" and not use_direct and bn in _SPINE_COMPOSE_BONES and bn in baseline_bones:
                bstate = baseline_bones[bn]
                q_base = (
                    Quaternion(bstate["rot_quat"])
                    if bstate["rot_mode"] == "QUATERNION"
                    else Euler(bstate["rot_euler"], bstate["rot_mode"] if len(bstate["rot_mode"]) == 3 else "XYZ").to_quaternion()
                )
                q_final = q_base @ rot_preset.to_quaternion()
                if pb.rotation_mode == "QUATERNION":
                    pb.rotation_quaternion = q_final
                else:
                    pb.rotation_mode = "XYZ"
                    pb.rotation_euler = q_final.to_euler("XYZ")
            else:
                if pb.rotation_mode == "QUATERNION":
                    pb.rotation_quaternion = rot_preset.to_quaternion()
                else:
                    pb.rotation_mode = "XYZ"
                    pb.rotation_euler = rot_preset
        if frame is not None:
            _keyframe_bone(pb, frame, include_loc=("loc" in spec and spec["loc"] is not None))

    bpy.context.view_layer.update()

    # 2. Apply IK targets (direct local transforms on canonical rig, or semantic retarget)
    ik_arm = preset.get("ik_targets_arm", {})
    ik_rots_arm = preset.get("ik_rots_arm", {})
    ik_chest = preset.get("ik_targets_chest", {})
    ik_rots_chest = preset.get("ik_rots_chest", {})
    spine01_pb = arm_obj.pose.bones.get("spine01")

    for bn in ALL_IK_BONES:
        if bn not in allowed_ik or bn in skip_bones:
            continue
        pb = arm_obj.pose.bones.get(bn)
        if pb is None:
            continue
        spec = bones_data.get(bn)
        if use_direct and spec is not None:
            if "loc" in spec and spec["loc"] is not None:
                pb.location = tuple(float(v) for v in spec["loc"])
            if "rot_xyz" in spec and spec["rot_xyz"] is not None:
                rot = Euler(tuple(float(v) for v in spec["rot_xyz"]), "XYZ")
                if pb.rotation_mode == "QUATERNION":
                    pb.rotation_quaternion = rot.to_quaternion()
                else:
                    pb.rotation_mode = "XYZ"
                    pb.rotation_euler = rot
        elif eff_layer == "upper_body" and bn in UPPER_BODY_IK_BONES and bn in ik_chest and spine01_pb is not None:
            target_arm = spine01_pb.matrix @ Vector(ik_chest[bn])
            target_rot = (
                spine01_pb.matrix.to_3x3() @ Euler(tuple(float(v) for v in ik_rots_chest[bn]), "XYZ").to_matrix()
                if bn in ik_rots_chest
                else None
            )
            set_bone_arm_pose(pb, target_head_arm=target_arm, target_rot_arm_3x3=target_rot)
        elif bn in ik_arm:
            target_rot = (
                Euler(tuple(float(v) for v in ik_rots_arm[bn]), "XYZ").to_matrix()
                if bn in ik_rots_arm
                else None
            )
            set_bone_arm_pose(pb, target_head_arm=Vector(ik_arm[bn]), target_rot_arm_3x3=target_rot)
        if frame is not None:
            _keyframe_bone(pb, frame, include_loc=True)

    # 3. Finger curls (prefer per-finger controls; fall back to uniform hand_curl)
    finger_curls = preset.get("finger_curls") or {}
    finger_spread = preset.get("finger_spread") or {}
    hand_style = preset.get("hand_style") or {}
    hand_curl = preset.get("hand_curl") or {}
    if "left" in finger_curls:
        apply_finger_curls(
            arm_obj,
            "left",
            finger_curls["left"],
            spread=finger_spread.get("left", 0.55),
            style=hand_style.get("left", "auto"),
            frame=frame,
        )
    elif "left" in hand_curl:
        apply_hand_curl(arm_obj, "left", hand_curl["left"], frame=frame)

    if "right_master_grip" not in skip_bones:
        if "right" in finger_curls:
            apply_finger_curls(
                arm_obj,
                "right",
                finger_curls["right"],
                spread=finger_spread.get("right", 0.55),
                style=hand_style.get("right", "auto"),
                frame=frame,
            )
        elif "right" in hand_curl:
            apply_hand_curl(arm_obj, "right", hand_curl["right"], frame=frame)

    bpy.context.view_layer.update()
