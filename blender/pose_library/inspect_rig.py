"""Inspect canonical MPFB2 neutral rigs and emit blender/pose_library/rig_profile.json.

Run via:
    /home/leon/blender-5.3.0-linux-x64/blender --background --python blender/pose_library/inspect_rig.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import bpy
from mathutils import Vector

SCRIPT_DIR = Path(__file__).resolve().parent
BLENDER_DIR = SCRIPT_DIR.parent
HUMANS_DIR = BLENDER_DIR / "humans"
STANDING_BLEND = HUMANS_DIR / "standing_neutral_01.blend"
SITTING_BLEND = HUMANS_DIR / "sitting_neutral.blend"
OUT_PATH = SCRIPT_DIR / "rig_profile.json"

KEY_BONES = [
    "root",
    "spine05",
    "spine04",
    "spine03",
    "spine02",
    "spine01",
    "neck01",
    "neck02",
    "neck03",
    "head",
    "eye.L",
    "eye.R",
    "jaw",
    "clavicle.L",
    "shoulder01.L",
    "upperarm01.L",
    "upperarm02.L",
    "lowerarm01.L",
    "lowerarm02.L",
    "wrist.L",
    "metacarpal2.L",
    "metacarpal3.L",
    "metacarpal4.L",
    "clavicle.R",
    "shoulder01.R",
    "upperarm01.R",
    "upperarm02.R",
    "lowerarm01.R",
    "lowerarm02.R",
    "wrist.R",
    "metacarpal2.R",
    "metacarpal3.R",
    "metacarpal4.R",
    "pelvis.L",
    "upperleg01.L",
    "upperleg02.L",
    "lowerleg01.L",
    "lowerleg02.L",
    "foot.L",
    "toe1-1.L",
    "toe2-1.L",
    "toe3-1.L",
    "pelvis.R",
    "upperleg01.R",
    "upperleg02.R",
    "lowerleg01.R",
    "lowerleg02.R",
    "foot.R",
    "toe1-1.R",
    "toe2-1.R",
    "toe3-1.R",
    "left_hand_ik",
    "left_elbow_ik",
    "right_hand_ik",
    "right_elbow_ik",
    "left_foot_ik",
    "left_knee_ik",
    "right_foot_ik",
    "right_knee_ik",
    "left_master_grip",
    "right_master_grip",
]


def _vec(v) -> list[float]:
    return [round(float(x), 6) for x in v]


def _mat4(m) -> list[list[float]]:
    return [[round(float(x), 6) for x in row] for row in m]


def _mat3(m) -> list[list[float]]:
    return [[round(float(x), 6) for x in row] for row in m.to_3x3()]


def _measure_bbox_and_hip_z(mesh_obj, pelvis_xy: tuple[float, float]) -> tuple[dict, float]:
    deps = bpy.context.evaluated_depsgraph_get()
    eval_obj = mesh_obj.evaluated_get(deps)
    me = eval_obj.to_mesh()
    try:
        mw = eval_obj.matrix_world
        pts = [mw @ v.co for v in me.vertices]
        xs = [p.x for p in pts]
        ys = [p.y for p in pts]
        zs = [p.z for p in pts]
        bbox = {
            "min": _vec((min(xs), min(ys), min(zs))),
            "max": _vec((max(xs), max(ys), max(zs))),
        }
        px, py = pelvis_xy
        near_zs = sorted(
            p.z for p in pts if (p.x - px) ** 2 + (p.y - py) ** 2 <= 0.18 ** 2
        )
        if near_zs:
            idx = max(0, int(len(near_zs) * 0.10))
            contact_z = float(near_zs[idx])
        else:
            contact_z = float(min(zs))
        return bbox, contact_z
    finally:
        eval_obj.to_mesh_clear()


def _reset_pose(arm_obj) -> None:
    for pb in arm_obj.pose.bones:
        pb.location = (0.0, 0.0, 0.0)
        pb.rotation_euler = (0.0, 0.0, 0.0)
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        pb.scale = (1.0, 1.0, 1.0)


def main() -> int:
    if not STANDING_BLEND.exists():
        print(f"ERROR: missing {STANDING_BLEND}", file=sys.stderr)
        return 1

    # Measure seated contact hip_z from sitting_neutral.blend first
    seated_hip_z = 0.83
    seated_bbox = None
    if SITTING_BLEND.exists():
        bpy.ops.wm.open_mainfile(filepath=str(SITTING_BLEND))
        arm_sit = bpy.data.objects.get("Human.rig")
        mesh_sit = bpy.data.objects.get("Human")
        if arm_sit and mesh_sit:
            bpy.context.view_layer.update()
            root_pb = arm_sit.pose.bones.get("root")
            pxy = (float(root_pb.head.x), float(root_pb.head.y)) if root_pb else (0.0, 0.0)
            seated_bbox, contact_z = _measure_bbox_and_hip_z(mesh_sit, pxy)
            seated_hip_z = round(contact_z, 5)

    # Open canonical standing_neutral_01.blend
    bpy.ops.wm.open_mainfile(filepath=str(STANDING_BLEND))
    arm_obj = bpy.data.objects.get("Human.rig")
    mesh_obj = bpy.data.objects.get("Human")
    if arm_obj is None or mesh_obj is None:
        print("ERROR: Human.rig or Human mesh not found", file=sys.stderr)
        return 1

    bpy.context.view_layer.update()

    # Record initial evaluated neutral joints (the baked neutral standing pose)
    eval_neutral_joints = {}
    for bn in KEY_BONES:
        pb = arm_obj.pose.bones.get(bn)
        if pb is not None:
            eval_neutral_joints[bn] = {
                "head": _vec(pb.head),
                "tail": _vec(pb.tail),
            }

    neutral_bbox, _ = _measure_bbox_and_hip_z(mesh_obj, (0.0, 0.0))

    # Measure anatomical segment lengths on the evaluated neutral pose
    def _h(name: str) -> Vector:
        return Vector(eval_neutral_joints[name]["head"])

    def _t(name: str) -> Vector:
        return Vector(eval_neutral_joints[name]["tail"])

    l_hip = _h("upperleg01.L")
    r_hip = _h("upperleg01.R")
    hip_center = 0.5 * (l_hip + r_hip)

    l_shoulder = _h("upperarm01.L")
    r_shoulder = _h("upperarm01.R")
    shoulder_center = 0.5 * (l_shoulder + r_shoulder)

    l_elbow = _t("upperarm02.L")
    r_elbow = _t("upperarm02.R")
    l_wrist = _h("wrist.L")
    r_wrist = _h("wrist.R")

    l_knee = _t("upperleg02.L")
    r_knee = _t("upperleg02.R")
    l_ankle = _h("foot.L")
    r_ankle = _h("foot.R")
    l_toe = _t("foot.L")
    r_toe = _t("foot.R")

    neck_base = _h("neck01")
    head_base = _h("head")
    head_top = _t("head")
    eye_center = 0.5 * (_h("eye.L") + _h("eye.R"))

    # Use REST-pose bone chain lengths for exact kinematic segment constraints
    def _rest_h(name: str) -> Vector:
        return arm_obj.data.bones[name].head_local.copy()

    def _rest_t(name: str) -> Vector:
        return arm_obj.data.bones[name].tail_local.copy()

    def _chain_len(b1: str, b2: str) -> float:
        return float((_rest_h(b2) - _rest_h(b1)).length)

    pelvis_center_rest = 0.5 * (_rest_h("upperleg01.L") + _rest_h("upperleg01.R"))
    shoulder_center_rest = 0.5 * (_rest_h("upperarm01.L") + _rest_h("upperarm01.R"))

    segments = {
        "pelvis_half_width": round(float((_rest_h("upperleg01.L") - _rest_h("upperleg01.R")).length * 0.5), 5),
        "shoulder_half_width": round(float((_rest_h("upperarm01.L") - _rest_h("upperarm01.R")).length * 0.5), 5),
        "torso_len": round(float((shoulder_center_rest - pelvis_center_rest).length), 5),
        "pelvis_to_spine_mid": round(float((_rest_h("spine03") - pelvis_center_rest).length), 5),
        "spine_mid_to_chest": round(float((_rest_h("spine01") - _rest_h("spine03")).length), 5),
        "chest_to_neck": round(float((_rest_h("neck01") - _rest_h("spine01")).length), 5),
        "neck_len": round(float((_rest_h("head") - _rest_h("neck01")).length), 5),
        "head_len": round(float((_rest_t("head") - _rest_h("head")).length), 5),
        "neck_head_len": round(float((_rest_t("head") - _rest_h("neck01")).length), 5),
        "chest_to_shoulder": round(float((_rest_h("upperarm01.L") - _rest_h("spine01")).length), 5),
        "upperarm_len": round(float((_rest_t("upperarm02.L") - _rest_h("upperarm01.L")).length), 5),
        "forearm_len": round(float((_rest_h("wrist.L") - _rest_t("upperarm02.L")).length), 5),
        "thigh_len": round(float((_rest_t("upperleg02.L") - _rest_h("upperleg01.L")).length), 5),
        "shin_len": round(float((_rest_h("foot.L") - _rest_t("upperleg02.L")).length), 5),
        "foot_len": round(float((_rest_t("foot.L") - _rest_h("foot.L")).length), 5),
        "hand_len": round(float((_rest_t("metacarpal3.L") - _rest_h("wrist.L")).length), 5),
        "standing_hip_z": round(float(hip_center.z), 5),
        "seated_hip_z": seated_hip_z,
        "standing_ankle_z": round(float(0.5 * (l_ankle.z + r_ankle.z)), 5),
        "standing_foot_bottom_z": round(float(neutral_bbox["min"][2]), 5),
        "standing_height": round(float(neutral_bbox["max"][2] - neutral_bbox["min"][2]), 5),
        "eye_height_above_head_base": round(float((eye_center - head_base).length), 5),
    }

    # Dump full rest data for key bones
    bones_out = {}
    missing_bones = []
    for bn in KEY_BONES:
        b = arm_obj.data.bones.get(bn)
        pb = arm_obj.pose.bones.get(bn)
        if b is None or pb is None:
            missing_bones.append(bn)
            continue
        bones_out[bn] = {
            "parent": b.parent.name if b.parent else None,
            "rotation_mode": pb.rotation_mode,
            "head_local": _vec(b.head_local),
            "tail_local": _vec(b.tail_local),
            "length": round(float(b.length), 6),
            "matrix_local_3x3": _mat3(b.matrix_local),
            "matrix_local_4x4": _mat4(b.matrix_local),
            "constraints": [
                {
                    "type": c.type,
                    "name": c.name,
                    "subtarget": getattr(c, "subtarget", None),
                    "influence": round(float(c.influence), 4),
                    "mute": bool(c.mute),
                    "chain_count": int(c.chain_count) if hasattr(c, "chain_count") else None,
                    "use_tail": bool(c.use_tail) if hasattr(c, "use_tail") else None,
                }
                for c in pb.constraints
            ],
        }

    # Also capture default neutral armature-space joint positions for upper_body locking & reference
    neutral_pose_joints = {
        "pelvis": _vec(hip_center),
        "l_hip": _vec(l_hip),
        "r_hip": _vec(r_hip),
        "spine_mid": _vec(_h("spine03")),
        "chest": _vec(_h("spine01")),
        "neck": _vec(neck_base),
        "head": _vec(head_top),
        "head_base": _vec(head_base),
        "eye_center": _vec(eye_center),
        "l_shoulder": _vec(l_shoulder),
        "r_shoulder": _vec(r_shoulder),
        "l_elbow": _vec(l_elbow),
        "r_elbow": _vec(r_elbow),
        "l_wrist": _vec(l_wrist),
        "r_wrist": _vec(r_wrist),
        "l_knee": _vec(l_knee),
        "r_knee": _vec(r_knee),
        "l_ankle": _vec(l_ankle),
        "r_ankle": _vec(r_ankle),
        "l_toe": _vec(l_toe),
        "r_toe": _vec(r_toe),
        "l_hand_tip": _vec(_t("metacarpal3.L")),
        "r_hand_tip": _vec(_t("metacarpal3.R")),
    }

    # Also measure rest-pose positions for solver initialization
    _reset_pose(arm_obj)
    bpy.context.view_layer.update()
    rest_bbox, _ = _measure_bbox_and_hip_z(mesh_obj, (0.0, 0.0))

    profile = {
        "schema_version": 1,
        "canonical_rig": "standing_neutral_01.blend",
        "armature_name": arm_obj.name,
        "mesh_name": mesh_obj.name,
        "total_bones": len(arm_obj.data.bones),
        "coordinate_convention": {
            "right_or_left": "+X = character LEFT (.L), -X = character RIGHT (.R)",
            "forward": "-Y = character FRONT",
            "up": "+Z = UP",
        },
        "ik_parenting": {
            "left_hand_ik": bones_out["left_hand_ik"]["parent"],
            "left_elbow_ik": bones_out["left_elbow_ik"]["parent"],
            "right_hand_ik": bones_out["right_hand_ik"]["parent"],
            "right_elbow_ik": bones_out["right_elbow_ik"]["parent"],
            "left_foot_ik": bones_out["left_foot_ik"]["parent"],
            "left_knee_ik": bones_out["left_knee_ik"]["parent"],
            "right_foot_ik": bones_out["right_foot_ik"]["parent"],
            "right_knee_ik": bones_out["right_knee_ik"]["parent"],
        },
        "segments": segments,
        "neutral_bbox": neutral_bbox,
        "rest_bbox": rest_bbox,
        "seated_neutral_bbox": seated_bbox,
        "neutral_pose_joints": neutral_pose_joints,
        "eval_neutral_joints": eval_neutral_joints,
        "missing_bones": missing_bones,
        "bones": bones_out,
    }

    OUT_PATH.write_text(json.dumps(profile, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_PATH} ({len(bones_out)} bones, missing={missing_bones})")
    print("Segments:", json.dumps(segments, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
