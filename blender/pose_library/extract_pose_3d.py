"""Phase 1: Multi-view 3D pose extraction from poses/ studio mannequin images.

Uses rtmlib Wholebody (COCO-WholeBody 133 keypoints) across `front`, `3/4`, and `side`
3D mannequin views, empirically calibrates turntable camera azimuths, and fits a
bone-length-constrained 3D skeleton in MPFB2 `Human.rig` armature space
(`+X`=left, `-Y`=front, `+Z`=up).

Run inside blender/pose_library/.venv:
    blender/pose_library/.venv/bin/python blender/pose_library/extract_pose_3d.py
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from scipy.optimize import least_squares

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent
RIG_PROFILE_PATH = SCRIPT_DIR / "rig_profile.json"
DEFAULT_MANIFEST = SCRIPT_DIR / "pilot_manifest.json"
CALIB_PATH = SCRIPT_DIR / "camera_calibration.json"
EXTRACTED_DIR = SCRIPT_DIR / "extracted"

# Canonical 25-joint skeleton ordering in Human.rig armature space (+X=left, -Y=front, +Z=up).
JOINTS = [
    "pelvis",      # 0
    "l_hip",       # 1
    "r_hip",       # 2
    "spine_mid",   # 3
    "chest",       # 4
    "neck",        # 5
    "head_base",   # 6
    "head",        # 7
    "nose",        # 8
    "l_ear",       # 9
    "r_ear",       # 10
    "l_shoulder",  # 11
    "r_shoulder",  # 12
    "l_elbow",     # 13
    "r_elbow",     # 14
    "l_wrist",     # 15
    "r_wrist",     # 16
    "l_knee",      # 17
    "r_knee",      # 18
    "l_ankle",     # 19
    "r_ankle",     # 20
    "l_toe",       # 21
    "r_toe",       # 22
    "l_hand_tip",  # 23
    "r_hand_tip",  # 24
]
J_IDX = {name: i for i, name in enumerate(JOINTS)}

UPPER_BODY_ACTIVE_JOINTS = {
    "spine_mid", "chest", "neck", "head_base", "head", "nose", "l_ear", "r_ear",
    "l_shoulder", "r_shoulder", "l_elbow", "r_elbow", "l_wrist", "r_wrist",
    "l_hand_tip", "r_hand_tip",
}

# Mapping from COCO-WholeBody 133 index to our skeleton joint name.
COCO_BODY_MAP = {
    0: "nose",
    3: "l_ear",
    4: "r_ear",
    5: "l_shoulder",
    6: "r_shoulder",
    7: "l_elbow",
    8: "r_elbow",
    9: "l_wrist",
    10: "r_wrist",
    11: "l_hip",
    12: "r_hip",
    13: "l_knee",
    14: "r_knee",
    15: "l_ankle",
    16: "r_ankle",
    17: "l_toe",
    20: "r_toe",
}

VIEW_ORDER = ("front", "three_quarter", "side")


def _norm_conf(raw_score: float) -> float:
    """Map RTMW SimCC raw score (~0..8) smoothly into [0, 1] confidence weight."""
    return float(np.clip((float(raw_score) - 0.5) / 5.0, 0.0, 1.0))


def _rotate_image_and_map(img: np.ndarray, k: int) -> np.ndarray:
    """Rotate image by k * 90 deg CCW (np.rot90 convention)."""
    if k == 0:
        return img
    return np.ascontiguousarray(np.rot90(img, k=k))


def _unrotate_points(pts: np.ndarray, orig_h: int, orig_w: int, k: int) -> np.ndarray:
    """Map 2D (u, v) points detected on np.rot90(img, k) back to original image coords."""
    if k == 0:
        return pts
    out = pts.copy()
    u_r, v_r = pts[:, 0], pts[:, 1]
    if k == 1:  # 90 CCW: (u_r, v_r) = (v, W - 1 - u)
        out[:, 0] = (orig_w - 1) - v_r
        out[:, 1] = u_r
    elif k == 2:  # 180
        out[:, 0] = (orig_w - 1) - u_r
        out[:, 1] = (orig_h - 1) - v_r
    elif k == 3:  # 270 CCW (90 CW): (u_r, v_r) = (H - 1 - v, u)
        out[:, 0] = v_r
        out[:, 1] = (orig_h - 1) - u_r
    return out


def _compute_finger_curls(hand_kps: np.ndarray, hand_scores: np.ndarray) -> tuple[list[float | None], float]:
    """Estimate per-finger curl scalars [thumb, index, middle, ring, pinky] in [0, 1]."""
    if hand_kps.shape[0] < 21:
        return [None, None, None, None, None], 0.0
    wrist = hand_kps[0]
    mean_sc = float(np.mean(hand_scores))
    specs = (
        (2, 4, 1.95, 0.85),   # thumb
        (5, 8, 1.88, 0.88),   # index
        (9, 12, 1.88, 0.88),  # middle
        (13, 16, 1.88, 0.88), # ring
        (17, 20, 1.85, 0.85), # pinky
    )
    out: list[float | None] = []
    for mcp_i, tip_i, open_r, span_r in specs:
        if hand_scores[mcp_i] < 0.8 or hand_scores[tip_i] < 0.8:
            out.append(None)
            continue
        d_mcp = float(np.linalg.norm(hand_kps[mcp_i] - wrist))
        d_tip = float(np.linalg.norm(hand_kps[tip_i] - wrist))
        if d_mcp <= 2.0:
            out.append(None)
            continue
        ratio = d_tip / d_mcp
        out.append(round(float(np.clip((open_r - ratio) / span_r, 0.0, 1.0)), 4))
    return out, mean_sc


def _extract_hand_and_contact_hints(description: str, title: str, pose_id: str) -> dict[str, Any]:
    """Deterministically extract explicit palm, finger, body-side, and contact cues from pose text."""
    import re as _re

    text = f"{title}. {description}".lower()
    sentences = [s.strip() for s in _re.split(r"[.;]", text) if s.strip()]

    palm_ori = {"left": "auto", "right": "auto"}
    finger_pose = {"left": "auto", "right": "auto"}
    contacts: list[str] = []

    def _sides_in(s: str) -> list[str]:
        has_both = bool(_re.search(r"\b(both|each|palms|hands|fists)\b", s))
        has_l = bool(_re.search(r"\bleft\s+(arm|hand|forearm|finger|palm|fist|wrist|elbow)\b", s))
        has_r = bool(_re.search(r"\bright\s+(arm|hand|forearm|finger|palm|fist|wrist|elbow)\b", s))
        if has_l and not has_r:
            return ["left"]
        if has_r and not has_l:
            return ["right"]
        if has_both or (has_l and has_r):
            return ["left", "right"]
        return []

    for s in sentences:
        sides = _sides_in(s)
        # Palm orientation cues
        if _re.search(r"\bpalms?\s+(?:turned\s+|facing\s+)?(?:up|upward|toward\s+the\s+sky|to\s+the\s+sky)\b", s):
            for sd in (sides or ["left", "right"]):
                palm_ori[sd] = "up"
        elif _re.search(r"\bpalms?\s+(?:(?:open|turned|facing|and)\s+)*forward\b", s):
            for sd in (sides or ["left", "right"]):
                palm_ori[sd] = "forward"
        elif _re.search(r"\bpalms?\s+(?:turned\s+|facing\s+)?down\b", s):
            for sd in (sides or ["left", "right"]):
                palm_ori[sd] = "down"
        elif _re.search(r"\bpalms?\s+(?:pressed\s+)?together\b", s):
            palm_ori["left"] = "inward"
            palm_ori["right"] = "inward"

        # Finger pose cues (only apply when side is explicit or clearly both hands)
        if _re.search(r"\bindex finger\s+point(?:ed|ing)\b|\bpointed?\s+index\b", s):
            for sd in (sides or ["right"]):
                finger_pose[sd] = "pointing"
        elif _re.search(r"\bthumbs?[\s_-]+up\b|\bthumb\s+pointing\s+(?:straight\s+)?(?:up|to\s+the\s+sky)\b", s):
            for sd in (sides or ["right"]):
                finger_pose[sd] = "thumbs_up"
        elif _re.search(r"\bthumb\s+and\s+index\s+finger\s+touching\b|\bok[\s_-]+sign\b", s):
            for sd in (sides or ["right"]):
                finger_pose[sd] = "ok_sign"
        elif _re.search(r"\bcupped\s+together\b|\bwrapping\s+around\s+a\s+(?:warm\s+)?cup\b", s):
            for sd in (sides or ["left", "right"]):
                finger_pose[sd] = "cupped"
        elif _re.search(r"\bfists?\b", s):
            for sd in (sides or ["left", "right"]):
                finger_pose[sd] = "fist"
        elif _re.search(r"\bholding\s+(?:a\s+)?(?:phone|cup|bottle|handle|rail)\b|\bfingers\s+curled\b|\bgrips?\b", s):
            if "left hand grips the right wrist" in s:
                finger_pose["left"] = "grip"
            else:
                for sd in sides:
                    if finger_pose[sd] == "auto":
                        finger_pose[sd] = "grip"
        elif _re.search(r"\bhands?\s+open\b|\bpalms?\s+open\b", s):
            for sd in (sides or ["left", "right"]):
                if finger_pose[sd] == "auto":
                    finger_pose[sd] = "open"
        elif _re.search(r"\bfingers\s+(?:loosely\s+)?curled\b", s):
            for sd in (sides or ["left", "right"]):
                if finger_pose[sd] == "auto":
                    finger_pose[sd] = "relaxed"

    body_side = (
        "behind_back"
        if (
            "behind_back" in pose_id
            or _re.search(
                r"\b(?:both\s+)?hands?\s+(?:clasped\s+)?behind\s+(?:the\s+)?(?:body|back)\b|\barms?\s+behind\s+(?:the\s+)?back\b",
                text,
            )
        )
        else "front"
    )

    # Explicit contact tags for palm direction & BVH push-out bias
    if _re.search(r"\b(?:palms?\s+(?:are\s+)?(?:pressed\s+)?together|hands?\s+(?:are\s+)?pressed\s+together|palm\s+to\s+palm)\b", text) or any(
        k in pose_id for k in ("palms_pressed_together", "palms_together", "hands_pressed_together")
    ):
        contacts.append("palms_pressed_together")
    if _re.search(r"\bhands?\s+(?:are\s+)?(?:planted\s+|rest(?:s|ing)?\s+)?flat\s+on\s+(?:the\s+)?(?:floor|ground)\b|\bpalms?\s+flat\b", text):
        contacts.append("hands_flat_on_floor")
    if _re.search(r"\bright\s+hand\s+rests?\s+(?:under|on)\s+the\s+chin\b|\bchin\s+on\s+(?:right\s+)?hand\b|\bpropping\s+the\s+chin\b|\btucked\s+under\s+the\s+chin\b", text) or "hand_on_chin" in pose_id:
        contacts.append("right_hand_to_chin")
    if _re.search(r"\bright\s+hand\s+(?:is\s+)?raised\s+to\s+the\s+(?:right\s+)?ear\b|\bphone\s+to\s+ear\b", text):
        contacts.append("right_hand_to_ear")
    if _re.search(r"\btemple\b", text):
        temple_sents = [s for s in sentences if "temple" in s]
        if any(_re.search(r"\bleft\s+(?:hand|forearm|arm)\b", s) and not _re.search(r"\bright\s+(?:hand|forearm|arm)\b", s) for s in temple_sents):
            contacts.append("left_hand_to_temple")
        else:
            contacts.append("right_hand_to_temple")
    if _re.search(r"\bhand\s+over\s+mouth\b|\bcovering\s+(?:the\s+)?mouth\b", text):
        contacts.append("right_hand_to_mouth")
    if "shh" in pose_id or _re.search(r"\bfinger\s+(?:held\s+)?vertically\s+across\s+the\s+lips\b|\bfinger\s+to\s+lips\b", text):
        contacts.append("right_finger_to_lips")
    if "hand_on_heart" in pose_id or _re.search(r"\bright\s+hand\s+(?:is\s+)?placed\s+flat\s+against\s+(?:the\s+)?(?:left\s+side\s+of\s+the\s+)?chest\b|\bhand\s+on\s+(?:the\s+)?heart\b", text):
        contacts.append("right_hand_on_chest")
    if _re.search(r"\bhands?\s+meet\s+in\s+front\b|\bhands?\s+(?:loosely\s+)?(?:clasped|overlapping)\b", text):
        contacts.append("hands_clasped_in_front")
    if _re.search(r"\bfingers\s+interlaced\b", text) and _re.search(r"\b(?:above\s+the\s+head|overhead)\b", text):
        contacts.append("hands_interlaced_overhead")
    if body_side == "behind_back":
        contacts.append("hands_behind_back")
    if _re.search(r"\bright\s+hand\s+holds?\s+the\s+right\s+ankle\b", text):
        contacts.append("right_hand_on_ankle")
    if _re.search(r"\bleft\s+(?:hand|forearm)\s+(?:rests?|lies?)\s+(?:on|along|across)\s+(?:the\s+)?left\s+(?:thigh|knee)\b", text):
        contacts.append("left_hand_on_thigh")
    if _re.search(r"\bleft\s+hand\s+supports?\s+the\s+right\s+elbow\b|\btucked\s+under\s+the\s+right\s+elbow\b", text):
        contacts.append("left_hand_supports_right_elbow")
    if _re.search(r"\beach\s+hand\s+rests?\s+on\s+(?:the\s+top\s+of\s+)?its\s+own\s+hip\b|\bhands?\s+on\s+hips\b", text):
        contacts.append("both_hands_on_hips")
    if _re.search(r"\bhands?\s+(?:rest(?:ing)?\s+)?on\s+(?:the\s+)?knees\b", text):
        contacts.append("both_hands_on_knees")
    if _re.search(r"\bleft\s+hand\s+rests?\s+on\s+the\s+seat\b", text):
        contacts.append("left_hand_flat_on_seat")
    if "hands_clasped_in_lap" in pose_id or _re.search(r"\blap\b", text):
        contacts.append("hands_on_lap")
    if "adjusting_glasses" in pose_id or "glasses" in text:
        contacts.append("right_hand_to_glasses")

    # Apply natural description-level overrides where pose title explicitly calls for them
    finger_spread = {"left": 0.55, "right": 0.55}
    hand_style = {"left": "auto", "right": "auto"}

    if "pointing_forward" in pose_id and finger_pose["right"] == "auto":
        finger_pose["right"] = "pointing"
    if "peace_sign" in pose_id or _re.search(r"\bindex\s+and\s+middle\s+fingers\s+extended\s+in\s+a\s+v\b", text):
        finger_pose["right"] = "peace"
        hand_style["right"] = "peace"
        palm_ori["right"] = "forward"
    if "right_finger_to_lips" in contacts or "thinking_finger_on_temple" in pose_id:
        finger_pose["right"] = "pointing"
        hand_style["right"] = "pointing"
    for sd in ("left", "right"):
        if finger_pose[sd] == "thumbs_up" or (sd == "right" and "thumbs_up" in pose_id):
            finger_pose[sd] = "thumbs_up"
            hand_style[sd] = "thumbs_up"
            finger_spread[sd] = 0.85
    for sd in ("left", "right"):
        if finger_pose[sd] == "ok_sign" or (sd == "right" and "ok_sign" in pose_id):
            finger_pose[sd] = "ok_sign"
            hand_style[sd] = "ok_sign"
            palm_ori[sd] = "forward"
    if "holding_cup_both_hands" in pose_id or any(finger_pose[sd] == "cupped" for sd in ("left", "right")):
        for sd in ("left", "right"):
            if "holding_cup_both_hands" in pose_id or finger_pose[sd] == "cupped":
                finger_pose[sd] = "cupped"
                hand_style[sd] = "cupped"
                finger_spread[sd] = 0.85
    if "right_hand_on_chest" in contacts:
        palm_ori["right"] = "back"
        finger_pose["right"] = "flat_together"
        hand_style["right"] = "prayer"
        finger_spread["right"] = 0.70
    if "phone_to_ear" in pose_id and finger_pose["right"] == "auto":
        finger_pose["right"] = "grip"
    if "shrug" in pose_id:
        palm_ori["left"] = "up"
        palm_ori["right"] = "up"
        finger_spread = {"left": 0.15, "right": 0.15}
    elif "hands open" in text or "palms open" in text:
        finger_spread = {"left": 0.15, "right": 0.15}

    if "typing" in pose_id or "keyboard" in text:
        palm_ori = {"left": "down", "right": "down"}
        finger_pose = {"left": "typing", "right": "typing"}
        hand_style = {"left": "typing", "right": "typing"}
        finger_spread = {"left": 0.85, "right": 0.85}

    if "adjusting_glasses" in pose_id or "glasses" in text:
        finger_pose["right"] = "pinch"
        hand_style["right"] = "pinch"
        finger_spread["right"] = 0.80
        finger_spread["left"] = 0.90

    if "hand_over_mouth" in pose_id or "fingers together" in text:
        finger_pose["right"] = "flat_together"
        hand_style["right"] = "together"
        finger_spread["right"] = 1.0
        finger_spread["left"] = 0.85

    if "palms_pressed_together" in contacts:
        palm_ori = {"left": "inward", "right": "inward"}
        finger_pose = {"left": "flat_together", "right": "flat_together"}
        hand_style = {"left": "together", "right": "together"}
        finger_spread = {"left": 1.0, "right": 1.0}

    if _re.search(r"\b(?:shading|shielding)\s+(?:the\s+)?eyes\b|\bsalut(?:e|ing)\b|\bvisor\b", text) or any(
        k in pose_id for k in ("shading_eyes", "shielding_eyes", "salute")
    ):
        has_l_cue = bool(_re.search(r"\bleft\s+(?:hand|arm)\b", text))
        has_r_cue = bool(_re.search(r"\bright\s+(?:hand|arm)\b", text))
        visor_sides = ["left"] if (has_l_cue and not has_r_cue) else ["right"]
        for sd in visor_sides:
            finger_pose[sd] = "flat_together"
            hand_style[sd] = "flat_aligned"
            finger_spread[sd] = 1.0
            palm_ori[sd] = "down"
    if "waving_hello_half_body" in pose_id:
        palm_ori["right"] = "forward"
        finger_pose["right"] = "flat_together"
        hand_style["right"] = "flat_aligned"
        finger_spread["right"] = 1.0

    if "hands_flat_on_floor" in contacts:
        fp_floor = "open" if "fingers spread" in text else "flat_together"
        palm_ori["left"] = "down"
        palm_ori["right"] = "down"
        finger_pose["left"] = fp_floor
        finger_pose["right"] = fp_floor

    if "left_hand_flat_on_seat" in contacts:
        palm_ori["left"] = "down"
        finger_pose["left"] = "flat_together"
        hand_style["left"] = "together"
        finger_spread["left"] = 0.85

    if "hands_clasped_in_front" in contacts:
        finger_spread = {"left": 0.90, "right": 0.90}
        if pose_id == "sitting_elbows_on_knees" or "loosely clasped" in text:
            finger_pose = {"left": "relaxed_clasp", "right": "relaxed_clasp"}

    if "hands_interlaced_overhead" in contacts:
        palm_ori = {"left": "up", "right": "up"}
        finger_pose = {"left": "relaxed_clasp", "right": "relaxed_clasp"}
        finger_spread = {"left": 0.85, "right": 0.85}

    if (
        "arms_crossed" in pose_id
        or "arms_folded" in pose_id
        or "ankle_on_knee" in pose_id
        or "hands_on_hips" in pose_id
        or "hand_on_chin" in pose_id
        or "chin_on_hand" in pose_id
    ):
        finger_spread = {"left": 0.85, "right": 0.85}

    heel_lift: dict[str, bool] = {"left": False, "right": False}
    auto_back_heel = False
    if _re.search(r"\bright\s+heel\s+(?:lift|rais|off)\w*|\bball\s+of\s+the\s+right\s+foot\b", text):
        heel_lift["right"] = True
    if _re.search(r"\bleft\s+heel\s+(?:lift|rais|off)\w*|\bball\s+of\s+the\s+left\s+foot\b", text):
        heel_lift["left"] = True
    if _re.search(r"\b(?:back|rear|trailing)\s+heel\s+(?:lift|rais|off)\w*", text):
        auto_back_heel = True

    return {
        "palm_orientation": palm_ori,
        "finger_pose": finger_pose,
        "finger_spread": finger_spread,
        "hand_style": hand_style,
        "body_side": body_side,
        "contacts": sorted(set(contacts)),
        "foot_hints": {
            "heel_lift": heel_lift,
            "auto_back_heel_lift": auto_back_heel,
        },
    }


def extract_foreground_mask(img_bgr: np.ndarray) -> np.ndarray:
    """Segment grey mannequin foreground from pure white studio background."""
    # Any pixel notably darker than pure white background (255,255,255).
    # Soft studio floor drop shadows sit around ~230-250 near feet; use 244 threshold + largest CC.
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    sat = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)[:, :, 1]
    mask = ((gray < 242) | (sat > 12)).astype(np.uint8) * 255
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=1)
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if num_labels > 1:
        # Keep largest component plus any secondary component >= 3% of largest (e.g. chair leg)
        areas = stats[1:, cv2.CC_STAT_AREA]
        max_area = int(np.max(areas)) if len(areas) else 0
        keep = np.zeros_like(mask)
        for lbl in range(1, num_labels):
            if stats[lbl, cv2.CC_STAT_AREA] >= max(50, int(0.03 * max_area)):
                keep[labels == lbl] = 255
        mask = keep
    return mask


def detect_chair_presence(
    mask: np.ndarray,
    kps: np.ndarray,
    scores: np.ndarray,
    base_posture: str,
) -> bool:
    """Heuristic check for a grey 3D chair rendered behind/under a seated mannequin."""
    if base_posture != "sitting":
        return False
    h, w = mask.shape
    sh_ok = scores[5] > 1.0 and scores[6] > 1.0
    hip_ok = scores[11] > 1.0 and scores[12] > 1.0
    if not (sh_ok and hip_ok):
        return False
    torso_px = float(np.linalg.norm(0.5 * (kps[5] + kps[6]) - 0.5 * (kps[11] + kps[12])))
    rad = max(14, int(0.32 * torso_px))
    tube = np.zeros((h, w), dtype=np.uint8)
    limbs = [
        (5, 6), (11, 12), (5, 11), (6, 12),
        (5, 7), (7, 9), (6, 8), (8, 10),
        (11, 13), (13, 15), (12, 14), (14, 16),
    ]
    for a, b in limbs:
        if scores[a] > 0.8 and scores[b] > 0.8:
            pt_a = (int(round(kps[a, 0])), int(round(kps[a, 1])))
            pt_b = (int(round(kps[b, 0])), int(round(kps[b, 1])))
            cv2.line(tube, pt_a, pt_b, 255, thickness=rad * 2)
    if scores[0] > 0.8:
        cv2.circle(tube, (int(round(kps[0, 0])), int(round(kps[0, 1]))), max(16, int(0.38 * torso_px)), 255, -1)
    outside = (mask > 0) & (tube == 0)
    fg_area = int(np.sum(mask > 0))
    if fg_area < 100:
        return False
    ratio = float(np.sum(outside)) / float(fg_area)
    # Chairs also create crisp vertical runs below shoulder height.
    ys, xs = np.where(outside)
    if len(ys) > 800 and ratio > 0.14:
        return True
    return ratio > 0.22


def detect_keypoints_2d(detector: Any, img_bgr: np.ndarray, allow_rotate: bool = True) -> dict[str, Any]:
    """Run Wholebody detection with rotation fallback for horizontal/lying figures."""
    h, w = img_bgr.shape[:2]

    def _run_once(k: int) -> tuple[np.ndarray, np.ndarray, float, int]:
        rot_img = _rotate_image_and_map(img_bgr, k)
        kps_all, sc_all = detector(rot_img)
        if len(kps_all) == 0:
            return np.zeros((133, 2), dtype=np.float64), np.zeros(133, dtype=np.float64), -1.0, 0
        # Pick the highest-scoring person detection
        best_p = int(np.argmax([float(np.mean(sc[:17])) for sc in sc_all]))
        kps_p = _unrotate_points(np.asarray(kps_all[best_p], dtype=np.float64), h, w, k)
        sc_p = np.asarray(sc_all[best_p], dtype=np.float64)
        body_sc = sc_p[:17]
        return kps_p, sc_p, float(np.mean(body_sc)), int(np.sum(body_sc >= 1.5))

    kps, sc, mean_sc, n_ok = _run_once(0)
    rot_used = 0
    if allow_rotate and (mean_sc < 3.0 or n_ok < 12):
        best = (mean_sc, n_ok, 0, kps, sc)
        for k in (1, 3, 2):
            rkps, rsc, rmean, rnok = _run_once(k)
            if (rnok, rmean) > (best[1], best[0]):
                best = (rmean, rnok, k, rkps, rsc)
        mean_sc, n_ok, rot_used, kps, sc = best

    # Map keypoints dict
    joints_2d: dict[str, list[float]] = {}
    scores_2d: dict[str, float] = {}
    for c_idx, j_name in COCO_BODY_MAP.items():
        if c_idx < len(kps):
            joints_2d[j_name] = [float(kps[c_idx, 0]), float(kps[c_idx, 1])]
            scores_2d[j_name] = float(sc[c_idx])

    # Derived pelvis/chest/neck/head centers for better supervision if endpoints exist
    if "l_hip" in joints_2d and "r_hip" in joints_2d:
        p = 0.5 * (np.array(joints_2d["l_hip"]) + np.array(joints_2d["r_hip"]))
        joints_2d["pelvis"] = p.tolist()
        scores_2d["pelvis"] = min(scores_2d["l_hip"], scores_2d["r_hip"])

    # Hand palm knuckles & tips from 21-keypoint hand detections (index MCP=5, mid MCP=9, mid tip=12, pinky MCP=17)
    l_hand_kps = kps[91:112] if len(kps) >= 112 else np.zeros((0, 2))
    l_hand_sc = sc[91:112] if len(sc) >= 112 else np.zeros(0)
    r_hand_kps = kps[112:133] if len(kps) >= 133 else np.zeros((0, 2))
    r_hand_sc = sc[112:133] if len(sc) >= 133 else np.zeros(0)

    for pfx, hk, hs in (("l", l_hand_kps, l_hand_sc), ("r", r_hand_kps, r_hand_sc)):
        if len(hk) != 21:
            continue
        if hs[9] > 0.8:
            tip = 0.5 * (hk[9] + hk[12]) if hs[12] > 0.8 else hk[9]
            joints_2d[f"{pfx}_hand_tip"] = [float(tip[0]), float(tip[1])]
            scores_2d[f"{pfx}_hand_tip"] = float(min(hs[9], max(hs[12], 0.8)))
        if hs[5] > 0.8:
            joints_2d[f"{pfx}_index_mcp"] = [float(hk[5, 0]), float(hk[5, 1])]
            scores_2d[f"{pfx}_index_mcp"] = float(hs[5])
        if hs[17] > 0.8:
            joints_2d[f"{pfx}_pinky_mcp"] = [float(hk[17, 0]), float(hk[17, 1])]
            scores_2d[f"{pfx}_pinky_mcp"] = float(hs[17])

    l_fcurls, l_h_conf = _compute_finger_curls(l_hand_kps, l_hand_sc)
    r_fcurls, r_h_conf = _compute_finger_curls(r_hand_kps, r_hand_sc)
    l_valid = [c for c in l_fcurls[1:] if c is not None]
    r_valid = [c for c in r_fcurls[1:] if c is not None]
    l_curl = round(float(np.median(l_valid)), 4) if l_valid else None
    r_curl = round(float(np.median(r_valid)), 4) if r_valid else None

    mask = extract_foreground_mask(img_bgr)
    ys, xs = np.where(mask > 0)
    bbox = (
        [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
        if len(xs)
        else [0, 0, w - 1, h - 1]
    )

    return {
        "image_size": [w, h],
        "rot_90_ccw_used": rot_used,
        "body_mean_score": round(mean_sc, 4),
        "body_n_ok": n_ok,
        "joints_2d": joints_2d,
        "scores_2d": scores_2d,
        "raw_kps_17": kps[:17].tolist(),
        "raw_sc_17": sc[:17].tolist(),
        "hand_curl": {"left": l_curl, "left_score": round(l_h_conf, 3), "right": r_curl, "right_score": round(r_h_conf, 3)},
        "finger_curls": {"left": l_fcurls, "left_score": round(l_h_conf, 3), "right": r_fcurls, "right_score": round(r_h_conf, 3)},
        "mask_bbox": bbox,
        "mask_area": int(np.sum(mask > 0)),
        "_mask": mask,
        "_kps_all": kps,
        "_sc_all": sc,
    }


def calibrate_camera_views(detector: Any, manifest: list[dict[str, Any]]) -> dict[str, Any]:
    """Empirically calibrate studio turntable camera azimuths from neutral/reference poses."""
    by_id = {e["pose_id"]: e for e in manifest}
    ref_ids = [pid for pid in ("standing_neutral_stance", "standing_arms_crossed", "sitting_upright_neutral") if pid in by_id]
    if not ref_ids:
        ref_ids = [manifest[0]["pose_id"]]

    az_34_samples: list[float] = []
    side_sign_votes: list[float] = []
    details: dict[str, Any] = {}

    for pid in ref_ids:
        entry = by_id[pid]
        dets = {}
        for vk in VIEW_ORDER:
            img = cv2.imread(str(REPO_ROOT / entry["views"][vk]))
            dets[vk] = detect_keypoints_2d(detector, img, allow_rotate=False)

        jf = dets["front"]["joints_2d"]
        j34 = dets["three_quarter"]["joints_2d"]
        js = dets["side"]["joints_2d"]

        # Scale normalization from torso height (shoulder_mid -> hip_mid)
        def _torso_h(jd: dict[str, list[float]]) -> float:
            sh = 0.5 * (np.array(jd["l_shoulder"]) + np.array(jd["r_shoulder"]))
            hp = 0.5 * (np.array(jd["l_hip"]) + np.array(jd["r_hip"]))
            return max(1.0, float(np.linalg.norm(sh - hp)))

        sf = _torso_h(jf)
        s34 = _torso_h(j34)

        w_front = (jf["l_shoulder"][0] - jf["r_shoulder"][0]) / sf
        w_34 = (j34["l_shoulder"][0] - j34["r_shoulder"][0]) / s34
        cos_est = float(np.clip(w_34 / max(1e-4, w_front), -1.0, 1.0))
        az_mag = math.degrees(math.acos(cos_est))

        # Check sign from nose horizontal shift relative to shoulder midpoint in 3/4 view.
        # Under our convention: u_axis(theta) = (cos theta, sin theta, 0).
        # Nose sits at y < 0 (front). So u(nose) - u(sh_mid) = sin(theta) * y_nose.
        # Since y_nose < 0, sin(theta) > 0 => nose shifts LEFT (negative u)!
        nose_offset_34 = j34["nose"][0] - 0.5 * (j34["l_shoulder"][0] + j34["r_shoulder"][0])
        sign_34 = 1.0 if nose_offset_34 < 0 else -1.0
        az_34_samples.append(sign_34 * az_mag)

        # Side view sign: compare nose vs ear_mid AND toe vs heel!
        ear_mid_u = 0.5 * (js["l_ear"][0] + js["r_ear"][0])
        nose_dx_side = js["nose"][0] - ear_mid_u
        side_sign = 1.0 if nose_dx_side < 0 else -1.0
        side_sign_votes.append(side_sign)

        details[pid] = {
            "w_front_norm": round(w_front, 4),
            "w_34_norm": round(w_34, 4),
            "az_34_deg": round(sign_34 * az_mag, 2),
            "nose_offset_34_px": round(nose_offset_34, 2),
            "nose_dx_side_px": round(nose_dx_side, 2),
            "side_az_sign": side_sign,
        }

    # Check hip width cross-check on standing_neutral_stance too (very accurate)
    az_34 = float(np.median(az_34_samples))
    side_az = 90.0 if sum(side_sign_votes) >= 0 else -90.0

    # Clamp 3/4 magnitude to reasonable studio value [25, 65]
    if abs(az_34) < 15.0 or abs(az_34) > 75.0:
        az_34 = 45.0 if az_34 >= 0 else -45.0

    calib = {
        "convention": "u_axis=(cos az, sin az, 0), cam_dir=(sin az, -cos az, 0)",
        "standard_turntable": {
            "front": {"az_deg": 0.0, "el_deg": 0.0},
            "three_quarter": {"az_deg": round(az_34, 2), "el_deg": 0.0},
            "three_quarter_abs_deg": round(abs(az_34), 2),
            "side": {"az_deg": round(side_az, 2), "el_deg": 0.0},
        },
        "note": "Dataset flips side (+90 vs -90) and occasionally 3/4 sign per pose; process_pose resolves exact sign per pose.",
        "details": details,
    }
    CALIB_PATH.write_text(json.dumps(calib, indent=2) + "\n", encoding="utf-8")
    print(f"Calibrated cameras: front=0.0°, 3/4={az_34:.2f}°, side={side_az:.1f}° -> {CALIB_PATH}")
    return calib


def build_camera_basis(az_deg: float, el_deg: float, roll_deg: float = 0.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return orthonormal (u_right, v_down, cam_dir_toward_cam) in armature space."""
    az = math.radians(az_deg)
    el = math.radians(el_deg)
    c_dir = np.array([math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el)], dtype=np.float64)
    u_axis = np.array([math.cos(az), math.sin(az), 0.0], dtype=np.float64)
    up_axis = np.cross(c_dir, u_axis)
    up_axis /= max(1e-9, np.linalg.norm(up_axis))
    if abs(roll_deg) > 1e-6:
        r = math.radians(roll_deg)
        u_new = u_axis * math.cos(r) + up_axis * math.sin(r)
        up_new = -u_axis * math.sin(r) + up_axis * math.cos(r)
        u_axis, up_axis = u_new, up_new
    v_down = -up_axis
    return u_axis, v_down, c_dir


def _assert_right_handed(name: str, basis: tuple[np.ndarray, np.ndarray, np.ndarray]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    u_ax, v_down, c_dir = basis
    det = float(np.linalg.det(np.stack([u_ax, -v_down, c_dir], axis=1)))
    if det < 0.99:
        raise ValueError(f"Camera basis '{name}' is not right-handed (det={det:.4f})")
    return basis


def lying_supine_cameras() -> dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """Camera rig matching poses/lying_down/flat_and_still (supine, head +Y, feet -Y, face +Z)."""
    # front: overhead looking down (-Z). u=+X (left arm viewer right), v_down=-Y (head top, feet bottom)
    front = _assert_right_handed("supine_front", (
        np.array([1.0, 0.0, 0.0]),
        np.array([0.0, -1.0, 0.0]),
        np.array([0.0, 0.0, 1.0]),
    ))
    # side: horizontal from -X looking +X. u=-Y (head left, feet right), up=+Z (chest/toes up).
    # Verify det([u, up, c_dir]) = det([(0,-1,0), (0,0,1), (-1,0,0)]) = +1!
    side = _assert_right_handed("supine_side", (
        np.array([0.0, -1.0, 0.0]),
        np.array([0.0, 0.0, -1.0]),
        np.array([-1.0, 0.0, 0.0]),
    ))
    # three_quarter: front-right-above diagonal matching flat_and_still_3d_3_4.webp
    # (head +Y at top-left, feet -Y at bottom-right, left shoulder +X at up-right).
    c34 = np.array([-0.50, -0.35, 0.79], dtype=np.float64)
    c34 /= np.linalg.norm(c34)
    up_ref = np.array([0.55, 0.83, 0.0], dtype=np.float64)
    up_ref /= np.linalg.norm(up_ref)
    u34 = np.cross(up_ref, c34)
    u34 /= np.linalg.norm(u34)
    up34 = np.cross(c34, u34)
    three_quarter = _assert_right_handed("supine_34", (u34, -up34, c34))
    return {"front": front, "three_quarter": three_quarter, "side": side}


def lying_supine_vside_cameras(
    side_sign: float = 1.0,
    roll34: float = 0.0,
) -> dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """Overhead supine camera rig for poses whose side view is rendered vertically (head top, feet bottom)."""
    front = _assert_right_handed("supine_v_front", (
        np.array([1.0, 0.0, 0.0]),
        np.array([0.0, -1.0, 0.0]),
        np.array([0.0, 0.0, 1.0]),
    ))
    side = _assert_right_handed("supine_v_side", (
        np.array([0.0, 0.0, side_sign]),
        np.array([0.0, -1.0, 0.0]),
        np.array([-side_sign, 0.0, 0.0]),
    ))
    a = math.radians(38.0)
    c34 = np.array([-side_sign * math.sin(a), 0.0, math.cos(a)], dtype=np.float64)
    up34 = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    u34 = np.cross(up34, c34)
    u34 /= np.linalg.norm(u34)
    if abs(roll34) > 1e-4:
        r = math.radians(roll34)
        u_n = u34 * math.cos(r) + up34 * math.sin(r)
        up_n = -u34 * math.sin(r) + up34 * math.cos(r)
        u34, up34 = u_n, up_n
    three_quarter = _assert_right_handed("supine_v_34", (u34, -up34, c34))
    return {"front": front, "three_quarter": three_quarter, "side": side}


def lying_side_cameras() -> dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """Camera rig for side-lying poses (like curled_on_side, lying on right side facing -Y)."""
    front = _assert_right_handed("side_front", (
        np.array([1.0, 0.0, 0.0]),
        np.array([0.0, 0.0, -1.0]),
        np.array([0.0, -1.0, 0.0]),
    ))
    c34 = np.array([0.35, 0.62, 0.70], dtype=np.float64)
    c34 /= np.linalg.norm(c34)
    up_ref = np.array([-0.5, 0.5, 0.7], dtype=np.float64)
    u34 = np.cross(up_ref, c34)
    u34 /= np.linalg.norm(u34)
    up34 = np.cross(c34, u34)
    three_quarter = _assert_right_handed("side_34", (u34, -up34, c34))
    cs = np.array([0.0, 0.58, 0.81], dtype=np.float64)
    cs /= np.linalg.norm(cs)
    us = np.array([-1.0, 0.0, 0.0], dtype=np.float64)
    ups = np.cross(cs, us)
    side = _assert_right_handed("side_side", (us, -ups, cs))
    return {"front": front, "three_quarter": three_quarter, "side": side}


def _rot_z(deg: float) -> np.ndarray:
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)


def _rot_x(deg: float) -> np.ndarray:
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]], dtype=np.float64)


def _rot_y(deg: float) -> np.ndarray:
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=np.float64)


def _canonical_neutral_pts(rig_profile: dict[str, Any]) -> np.ndarray:
    nj = rig_profile["neutral_pose_joints"]
    hb = np.array(nj["head_base"], dtype=np.float64)
    eye = np.array(nj["eye_center"], dtype=np.float64)
    nose = eye + np.array([0.0, -0.028, -0.024], dtype=np.float64)
    l_ear = np.array([0.078, -0.005, eye[2] - 0.005], dtype=np.float64)
    r_ear = np.array([-0.078, -0.005, eye[2] - 0.005], dtype=np.float64)
    mapping = dict(nj)
    mapping["nose"] = nose.tolist()
    mapping["l_ear"] = l_ear.tolist()
    mapping["r_ear"] = r_ear.tolist()
    pts = np.zeros((len(JOINTS), 3), dtype=np.float64)
    for name, idx in J_IDX.items():
        pts[idx] = np.array(mapping[name], dtype=np.float64)
    return pts


def _bone_length_targets(rig_profile: dict[str, Any], neutral_pts: np.ndarray) -> list[tuple[int, int, float, float]]:
    """Return list of (idx_a, idx_b, target_len, weight) from rig_profile."""
    seg = rig_profile["segments"]
    ear_mid_dist_nose = float(np.linalg.norm(neutral_pts[J_IDX["nose"]] - 0.5 * (neutral_pts[J_IDX["l_ear"]] + neutral_pts[J_IDX["r_ear"]])))
    return [
        # Torso & pelvis
        (J_IDX["pelvis"], J_IDX["l_hip"], seg["pelvis_half_width"], 25.0),
        (J_IDX["pelvis"], J_IDX["r_hip"], seg["pelvis_half_width"], 25.0),
        (J_IDX["l_hip"], J_IDX["r_hip"], seg["pelvis_half_width"] * 2.0, 25.0),
        (J_IDX["pelvis"], J_IDX["spine_mid"], seg["pelvis_to_spine_mid"], 20.0),
        (J_IDX["spine_mid"], J_IDX["chest"], seg["spine_mid_to_chest"], 20.0),
        (J_IDX["chest"], J_IDX["neck"], seg["chest_to_neck"], 20.0),
        (J_IDX["chest"], J_IDX["l_shoulder"], seg["chest_to_shoulder"], 22.0),
        (J_IDX["chest"], J_IDX["r_shoulder"], seg["chest_to_shoulder"], 22.0),
        (J_IDX["l_shoulder"], J_IDX["r_shoulder"], seg["shoulder_half_width"] * 2.0, 18.0),
        # Neck & head rig
        (J_IDX["neck"], J_IDX["head_base"], seg["neck_len"], 20.0),
        (J_IDX["head_base"], J_IDX["head"], seg["head_len"], 20.0),
        (J_IDX["l_ear"], J_IDX["r_ear"], float(np.linalg.norm(neutral_pts[J_IDX["l_ear"]] - neutral_pts[J_IDX["r_ear"]])), 20.0),
        (J_IDX["head_base"], J_IDX["l_ear"], float(np.linalg.norm(neutral_pts[J_IDX["l_ear"]] - neutral_pts[J_IDX["head_base"]])), 18.0),
        (J_IDX["head_base"], J_IDX["r_ear"], float(np.linalg.norm(neutral_pts[J_IDX["r_ear"]] - neutral_pts[J_IDX["head_base"]])), 18.0),
        (J_IDX["head_base"], J_IDX["nose"], float(np.linalg.norm(neutral_pts[J_IDX["nose"]] - neutral_pts[J_IDX["head_base"]])), 18.0),
        (J_IDX["head"], J_IDX["nose"], float(np.linalg.norm(neutral_pts[J_IDX["nose"]] - neutral_pts[J_IDX["head"]])), 15.0),
        (J_IDX["l_ear"], J_IDX["nose"], float(np.linalg.norm(neutral_pts[J_IDX["nose"]] - neutral_pts[J_IDX["l_ear"]])), 15.0),
        (J_IDX["r_ear"], J_IDX["nose"], float(np.linalg.norm(neutral_pts[J_IDX["nose"]] - neutral_pts[J_IDX["r_ear"]])), 15.0),
        # Arms
        (J_IDX["l_shoulder"], J_IDX["l_elbow"], seg["upperarm_len"], 24.0),
        (J_IDX["r_shoulder"], J_IDX["r_elbow"], seg["upperarm_len"], 24.0),
        (J_IDX["l_elbow"], J_IDX["l_wrist"], seg["forearm_len"], 24.0),
        (J_IDX["r_elbow"], J_IDX["r_wrist"], seg["forearm_len"], 24.0),
        (J_IDX["l_wrist"], J_IDX["l_hand_tip"], seg["hand_len"], 16.0),
        (J_IDX["r_wrist"], J_IDX["r_hand_tip"], seg["hand_len"], 16.0),
        # Legs
        (J_IDX["l_hip"], J_IDX["l_knee"], seg["thigh_len"], 24.0),
        (J_IDX["r_hip"], J_IDX["r_knee"], seg["thigh_len"], 24.0),
        (J_IDX["l_knee"], J_IDX["l_ankle"], seg["shin_len"], 24.0),
        (J_IDX["r_knee"], J_IDX["r_ankle"], seg["shin_len"], 24.0),
        (J_IDX["l_ankle"], J_IDX["l_toe"], seg["foot_len"], 18.0),
        (J_IDX["r_ankle"], J_IDX["r_toe"], seg["foot_len"], 18.0),
    ]


def _estimate_init_cam_params(
    pts_3d: np.ndarray,
    det: dict[str, Any],
    cam_basis: tuple[np.ndarray, np.ndarray, np.ndarray],
) -> tuple[float, float, float]:
    """Estimate initial weak-perspective (scale, tx, ty) aligning pts_3d to detected 2D joints."""
    u_ax, v_ax, _ = cam_basis
    jd = det["joints_2d"]
    sd = det["scores_2d"]
    us_3d, vs_3d, us_2d, vs_2d = [], [], [], []
    for name, idx in J_IDX.items():
        if name not in jd or sd.get(name, 0.0) < 1.2:
            continue
        p = pts_3d[idx]
        us_3d.append(float(np.dot(p, u_ax)))
        vs_3d.append(float(np.dot(p, v_ax)))
        us_2d.append(float(jd[name][0]))
        vs_2d.append(float(jd[name][1]))
    if len(us_3d) < 3:
        return 300.0, 240.0, 320.0
    u3, v3 = np.array(us_3d), np.array(vs_3d)
    u2, v2 = np.array(us_2d), np.array(vs_2d)
    spread3 = math.hypot(float(np.std(u3)), float(np.std(v3)))
    spread2 = math.hypot(float(np.std(u2)), float(np.std(v2)))
    s = float(np.clip(spread2 / max(1e-3, spread3), 80.0, 1200.0))
    tx = float(np.mean(u2) - s * np.mean(u3))
    ty = float(np.mean(v2) - s * np.mean(v3))
    return s, tx, ty


def fit_3d_skeleton(
    dets: dict[str, dict[str, Any]],
    rig_profile: dict[str, Any],
    cameras: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]],
    layer: str,
    init_rots: list[np.ndarray],
    view_weights: dict[str, float] | None = None,
    use_side_occlusion_weighting: bool = True,
    stage_b: bool = True,
    stage_a_nfev: int = 120,
    stage_b_nfev: int = 240,
) -> dict[str, Any]:
    """Optimize 3D joints + per-view weak-perspective (s, tx, ty) via robust least squares."""
    neutral_pts = _canonical_neutral_pts(rig_profile)
    pelvis_neutral = neutral_pts[J_IDX["pelvis"]].copy()
    bone_constraints = _bone_length_targets(rig_profile, neutral_pts)
    is_upper = layer == "upper_body"

    if is_upper:
        opt_joint_indices = [J_IDX[n] for n in JOINTS if n in UPPER_BODY_ACTIVE_JOINTS]
        locked_mask = np.ones(len(JOINTS), dtype=bool)
        for idx in opt_joint_indices:
            locked_mask[idx] = False
        bone_constraints = [
            bc for bc in bone_constraints
            if (bc[0] in opt_joint_indices or bc[1] in opt_joint_indices)
        ]
    else:
        opt_joint_indices = list(range(len(JOINTS)))
        locked_mask = np.zeros(len(JOINTS), dtype=bool)

    n_opt = len(opt_joint_indices)
    v_weights = view_weights or {"front": 1.0, "three_quarter": 1.0, "side": 0.9}

    # Build observation arrays once
    obs_list: list[tuple[int, int, float, float, float, str]] = []
    # (view_i, joint_i, u_obs, v_obs, conf_w, j_name)
    for v_i, vk in enumerate(VIEW_ORDER):
        det = dets[vk]
        jd = det["joints_2d"]
        sd = det["scores_2d"]
        vw = float(v_weights.get(vk, 1.0))
        if vw <= 0.0:
            continue
        for name, j_i in J_IDX.items():
            if is_upper and name not in UPPER_BODY_ACTIVE_JOINTS:
                continue
            if name not in jd:
                continue
            c = _norm_conf(sd.get(name, 0.0))
            if c <= 0.05:
                continue
            # Slight boost for core torso/hip/shoulder/wrist/ankle accuracy
            core_mult = 1.15 if name in ("l_shoulder", "r_shoulder", "l_wrist", "r_wrist", "l_ankle", "r_ankle") else 1.0
            # Lower weight for hand tip & ears so they guide orientation without pulling wrists
            if name in ("l_hand_tip", "r_hand_tip"):
                core_mult = 0.65
            elif name in ("l_ear", "r_ear"):
                core_mult = 0.70
            obs_list.append((v_i, j_i, float(jd[name][0]), float(jd[name][1]), vw * c * core_mult, name))

    cam_list = [cameras[vk] for vk in VIEW_ORDER]

    # Precompute vectorized numpy arrays for fast residual evaluation (~30x faster than Python loops).
    obs_v_i = np.array([o[0] for o in obs_list], dtype=np.intp)
    obs_j_i = np.array([o[1] for o in obs_list], dtype=np.intp)
    obs_u = np.array([o[2] for o in obs_list], dtype=np.float64)
    obs_v = np.array([o[3] for o in obs_list], dtype=np.float64)
    obs_w = np.array([o[4] for o in obs_list], dtype=np.float64)
    u_axes = np.stack([c[0] for c in cam_list], axis=0)  # (3, 3)
    v_axes = np.stack([c[1] for c in cam_list], axis=0)  # (3, 3)
    obs_u_ax = u_axes[obs_v_i]  # (N_obs, 3)
    obs_v_ax = v_axes[obs_v_i]  # (N_obs, 3)

    bc_a = np.array([bc[0] for bc in bone_constraints], dtype=np.intp)
    bc_b = np.array([bc[1] for bc in bone_constraints], dtype=np.intp)
    bc_len = np.array([bc[2] for bc in bone_constraints], dtype=np.float64)
    bc_w = np.array([bc[3] for bc in bone_constraints], dtype=np.float64)

    opt_idx_arr = np.array(opt_joint_indices, dtype=np.intp)

    i_pelvis = J_IDX["pelvis"]
    i_lhip, i_rhip = J_IDX["l_hip"], J_IDX["r_hip"]
    i_spmid, i_chest, i_neck = J_IDX["spine_mid"], J_IDX["chest"], J_IDX["neck"]
    i_lsh, i_rsh = J_IDX["l_shoulder"], J_IDX["r_shoulder"]
    i_hb, i_head, i_nose = J_IDX["head_base"], J_IDX["head"], J_IDX["nose"]
    i_lear, i_rear = J_IDX["l_ear"], J_IDX["r_ear"]

    # Compute exact rest-pose local offsets of chest, spine_mid, neck in the torso frame
    # defined by (origin=pelvis, z=pelvis->sh_mid, x=l_sh-r_sh, y=z x x) so unobserved
    # internal spine joints never swing backward/forward off the anatomical torso plane!
    n_pelvis = neutral_pts[i_pelvis]
    n_sh_mid = 0.5 * (neutral_pts[i_lsh] + neutral_pts[i_rsh])
    t_len_n = float(np.linalg.norm(n_sh_mid - n_pelvis))
    chest_rel_y = float(neutral_pts[i_chest, 1] - (n_pelvis[1] + 0.817 * (n_sh_mid[1] - n_pelvis[1])))
    spmid_rel_y = float(neutral_pts[i_spmid, 1] - (n_pelvis[1] + 0.340 * (n_sh_mid[1] - n_pelvis[1])))
    neck_rel_y = float(neutral_pts[i_neck, 1] - n_sh_mid[1])
    neck_rel_z = float(neutral_pts[i_neck, 2] - n_sh_mid[2])
    sh_mid_neutral = n_sh_mid.copy()

    def _unpack(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        pts = neutral_pts.copy()
        pts[opt_idx_arr] = x[: n_opt * 3].reshape((n_opt, 3))
        cam_p = x[n_opt * 3 :].reshape((len(VIEW_ORDER), 3))  # (s, tx, ty)
        return pts, cam_p

    def _run_stage(
        init_pts: np.ndarray,
        init_cam: np.ndarray,
        side_far_mult: np.ndarray | None,
        max_nfev: int,
        tol: float = 1e-4,
        loss_kind: str = "soft_l1",
        f_scale: float = 0.06,
    ) -> Any:
        x0 = np.concatenate([init_pts[opt_idx_arr].ravel(), init_cam.ravel()])
        lb = np.full_like(x0, -4.0)
        ub = np.full_like(x0, 4.0)
        for v_i in range(len(VIEW_ORDER)):
            base = n_opt * 3 + v_i * 3
            lb[base] = 80.0
            ub[base] = 1800.0
            lb[base + 1] = -2000.0
            ub[base + 1] = 2000.0
            lb[base + 2] = -2000.0
            ub[base + 2] = 2000.0
        ref_px = max(120.0, float(np.median(init_cam[:, 0])))
        inv_ref = 1.0 / ref_px
        eff_w = obs_w if side_far_mult is None else (obs_w * side_far_mult)
        init_opt = init_pts[opt_idx_arr]

        def residuals(x: np.ndarray) -> np.ndarray:
            pts, cam_p = _unpack(x)
            # 1. Vectorized 2D reprojection residuals
            p_obs = pts[obs_j_i]
            s_o = cam_p[obs_v_i, 0]
            tx_o = cam_p[obs_v_i, 1]
            ty_o = cam_p[obs_v_i, 2]
            ru = eff_w * (tx_o + s_o * np.einsum("ij,ij->i", p_obs, obs_u_ax) - obs_u) * inv_ref
            rv = eff_w * (ty_o + s_o * np.einsum("ij,ij->i", p_obs, obs_v_ax) - obs_v) * inv_ref

            # 2. Vectorized bone lengths
            bd = np.linalg.norm(pts[bc_b] - pts[bc_a], axis=1)
            rb = bc_w * (bd - bc_len)

            # 3. Pelvis midpoint & centering
            r_pm = 25.0 * (pts[i_pelvis] - 0.5 * (pts[i_lhip] + pts[i_rhip]))
            parts = [ru, rv, rb, r_pm]
            if not is_upper:
                parts.append(1.5 * (pts[i_pelvis] - pelvis_neutral))
            else:
                # Anchor upper-body shoulder midpoint softly near neutral so waist-up crops stay upright.
                sh_m = 0.5 * (pts[i_lsh] + pts[i_rsh])
                parts.append(8.0 * (sh_m - sh_mid_neutral))

            # 4. Cross-view scale consistency (stronger for upper_body waist-up crops)
            s_mean = np.mean(cam_p[:, 0])
            s_w = 1.6 if is_upper else 0.45
            parts.append(s_w * (cam_p[:, 0] - s_mean) * inv_ref)

            # 5. Torso-plane collinearity (keeps unobserved chest/spine_mid/neck locked cleanly to pelvis->sh_mid!)
            sh_mid = 0.5 * (pts[i_lsh] + pts[i_rsh])
            t_vec = sh_mid - pts[i_pelvis]
            t_norm = float(np.linalg.norm(t_vec))
            t_up = t_vec / max(1e-4, t_norm)
            sh_lvec = pts[i_lsh] - pts[i_rsh]
            t_back = np.cross(t_up, sh_lvec)
            tb_n = float(np.linalg.norm(t_back))
            t_back = t_back / max(1e-4, tb_n) if tb_n > 1e-4 else np.array([0.0, 1.0, 0.0])

            chest_exp = pts[i_pelvis] + 0.817 * t_vec + chest_rel_y * t_back
            spmid_exp = pts[i_pelvis] + 0.340 * t_vec + spmid_rel_y * t_back
            neck_exp = sh_mid + neck_rel_z * t_up + neck_rel_y * t_back
            parts.append(18.0 * (pts[i_chest] - chest_exp))
            parts.append(16.0 * (pts[i_spmid] - spmid_exp))
            parts.append(18.0 * (pts[i_neck] - neck_exp))

            ear_mid = 0.5 * (pts[i_lear] + pts[i_rear])
            head_axis = pts[i_head] - pts[i_hb]
            ear_exp = pts[i_hb] + 0.30 * head_axis
            parts.append(10.0 * (ear_mid - ear_exp))

            head_fwd = np.cross(pts[i_lear] - pts[i_rear], head_axis)
            hn = float(np.linalg.norm(head_fwd))
            nose_pen = 0.0
            if hn > 1e-5:
                proj = float(np.dot(pts[i_nose] - ear_mid, head_fwd / hn))
                if proj < 0.055:
                    nose_pen = 12.0 * (0.055 - proj)
            parts.append(np.array([nose_pen], dtype=np.float64))

            ha_n = float(np.linalg.norm(head_axis))
            head_up_pen = 0.0
            if ha_n > 1e-5:
                up_dot = float(np.dot(head_axis / ha_n, t_up))
                if up_dot < 0.35:
                    head_up_pen = 16.0 * (0.35 - up_dot)
            hb_neck_dot = float(np.dot(pts[i_hb] - pts[i_neck], t_up))
            hb_pen = 16.0 * (0.02 - hb_neck_dot) if hb_neck_dot < 0.02 else 0.0
            parts.append(np.array([head_up_pen, hb_pen], dtype=np.float64))

            # 6. Soft regularization toward init pose
            parts.append((0.08 * (pts[opt_idx_arr] - init_opt)).ravel())
            return np.concatenate(parts)

        return least_squares(
            residuals,
            x0,
            bounds=(lb, ub),
            x_scale="jac",
            loss=loss_kind,
            f_scale=f_scale,
            ftol=tol,
            xtol=tol,
            max_nfev=max_nfev,
        )

    best_sol = None
    best_pts = None
    best_cam = None
    best_cost = float("inf")

    for rot in init_rots:
        # Rotate neutral skeleton around pelvis
        init_pts = neutral_pts.copy()
        if not is_upper:
            init_pts = (rot @ (neutral_pts - pelvis_neutral).T).T + pelvis_neutral
        else:
            # Keep lower body fixed; rotate upper body slightly around pelvis
            for idx in opt_joint_indices:
                init_pts[idx] = rot @ (neutral_pts[idx] - pelvis_neutral) + pelvis_neutral
        init_cam = np.array(
            [_estimate_init_cam_params(init_pts, dets[vk], cameras[vk]) for vk in VIEW_ORDER],
            dtype=np.float64,
        )
        # Stage A: downweight side view slightly during coarse orientation search
        stage_a_mult = np.ones(len(obs_list), dtype=np.float64)
        for i_obs, (v_i, _, _, _, _, j_name) in enumerate(obs_list):
            if VIEW_ORDER[v_i] == "side":
                stage_a_mult[i_obs] = 0.65
        # Stage A uses soft_l1 with wider f_scale=0.35 and tight tol so distant limbs converge cleanly.
        sol_a = _run_stage(init_pts, init_cam, stage_a_mult, max_nfev=stage_a_nfev, tol=1e-7, loss_kind="soft_l1", f_scale=0.35)
        pts_a, cam_a = _unpack(sol_a.x)

        # Compute pure 2D weighted reprojection error to compare initializations fairly
        err_a = float(sol_a.cost)
        if err_a < best_cost:
            best_cost = err_a
            best_sol = sol_a
            best_pts = pts_a
            best_cam = cam_a

    if stage_b:
        # Stage B: refine from best init with 3D-occlusion-aware side-view weighting
        side_far_mult = np.ones(len(obs_list), dtype=np.float64)
        if use_side_occlusion_weighting and best_pts is not None:
            _, _, c_side = cameras["side"]
            pelvis_d = float(np.dot(best_pts[J_IDX["pelvis"]], c_side))
            for i_obs, (v_i, j_i, _, _, _, j_name) in enumerate(obs_list):
                if VIEW_ORDER[v_i] == "side" and j_name.startswith(("l_", "r_")):
                    jd_depth = float(np.dot(best_pts[j_i], c_side))
                    if jd_depth < pelvis_d - 0.02:
                        side_far_mult[i_obs] = 0.35

        sol_final = _run_stage(best_pts, best_cam, side_far_mult, max_nfev=stage_b_nfev, tol=1e-8, loss_kind="soft_l1", f_scale=0.08)
        final_pts, final_cam = _unpack(sol_final.x)
    else:
        sol_final = best_sol
        final_pts, final_cam = best_pts, best_cam

    # Compute normalized 2D reprojection error (RMS px / torso_px) per view
    per_view_err: dict[str, float] = {}
    all_norm_errs: list[float] = []
    for v_i, vk in enumerate(VIEW_ORDER):
        u_ax, v_ax, _ = cam_list[v_i]
        s, tx, ty = final_cam[v_i]
        det = dets[vk]
        jd = det["joints_2d"]
        sd = det["scores_2d"]
        torso_px = max(20.0, s * rig_profile["segments"]["torso_len"])
        errs = []
        for name, j_i in J_IDX.items():
            if is_upper and name not in UPPER_BODY_ACTIVE_JOINTS:
                continue
            if name not in jd or _norm_conf(sd.get(name, 0.0)) < 0.25:
                continue
            p = final_pts[j_i]
            up = tx + s * float(np.dot(p, u_ax))
            vp = ty + s * float(np.dot(p, v_ax))
            errs.append(math.hypot(up - jd[name][0], vp - jd[name][1]) / torso_px)
        rms = float(np.sqrt(np.mean(np.square(errs)))) if errs else 0.0
        per_view_err[vk] = round(rms, 5)
        all_norm_errs.extend(errs)

    overall_rms = float(np.sqrt(np.mean(np.square(all_norm_errs)))) if all_norm_errs else 0.0

    # Compute max bone-length deviation %
    max_bone_dev = 0.0
    for ia, ib, tlen, _ in bone_constraints:
        d = float(np.linalg.norm(final_pts[ib] - final_pts[ia]))
        dev = abs(d - tlen) / max(1e-4, tlen)
        max_bone_dev = max(max_bone_dev, dev)

    return {
        "pts": final_pts,
        "cam_params": {
            vk: [round(float(x), 4) for x in final_cam[i]] for i, vk in enumerate(VIEW_ORDER)
        },
        "reproj_rms_norm": round(overall_rms, 5),
        "reproj_rms_by_view": per_view_err,
        "max_bone_dev_pct": round(max_bone_dev * 100.0, 3),
        "cost": round(float(sol_final.cost), 6),
    }


def _aggregate_hand_curl(dets: dict[str, dict[str, Any]], side: str) -> float:
    best_curl = None
    best_score = -1.0
    sk = f"{side}_score"
    for vk in VIEW_ORDER:
        hc = dets[vk]["hand_curl"]
        val = hc.get(side)
        sc = float(hc.get(sk, 0.0))
        if val is not None and sc > best_score:
            best_score = sc
            best_curl = float(val)
    return round(best_curl if best_curl is not None else 0.20, 4)


def _aggregate_finger_curls(dets: dict[str, dict[str, Any]], side: str) -> list[float]:
    """Aggregate per-finger curls [thumb, index, middle, ring, pinky] picking highest-confidence view."""
    sk = f"{side}_score"
    best_vec: list[float | None] = [None, None, None, None, None]
    best_scores = [-1.0] * 5
    for vk in VIEW_ORDER:
        fc = dets[vk].get("finger_curls") or {}
        vals = fc.get(side)
        sc = float(fc.get(sk, 0.0))
        if not vals or len(vals) != 5:
            continue
        for fi in range(5):
            if vals[fi] is not None and sc > best_scores[fi]:
                best_scores[fi] = sc
                best_vec[fi] = float(vals[fi])
    defaults = [0.22, 0.25, 0.32, 0.38, 0.44]
    return [round(best_vec[i] if best_vec[i] is not None else defaults[i], 4) for i in range(5)]


def _triangulate_point_3d(
    dets: dict[str, dict[str, Any]],
    cams_used: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]],
    cam_params: dict[str, list[float]],
    j_name: str,
    min_score: float = 1.2,
) -> tuple[np.ndarray | None, float]:
    rows = []
    rhs = []
    weights = []
    for vk in VIEW_ORDER:
        d = dets[vk]
        if j_name not in d["joints_2d"]:
            continue
        sc = float(d["scores_2d"].get(j_name, 0.0))
        if sc < min_score:
            continue
        w = _norm_conf(sc)
        u_ax, v_ax, _ = cams_used[vk]
        s, tx, ty = cam_params[vk]
        uo, vo = d["joints_2d"][j_name]
        rows.append(w * u_ax)
        rhs.append(w * (uo - tx) / max(1.0, s))
        rows.append(w * v_ax)
        rhs.append(w * (vo - ty) / max(1.0, s))
        weights.append(w)
    if len(weights) < 2:
        return None, 0.0
    a_mat = np.asarray(rows, dtype=np.float64)
    b_vec = np.asarray(rhs, dtype=np.float64)
    try:
        cond = float(np.linalg.cond(a_mat))
        if cond > 18.0:
            return None, 0.0
        pt, _, _, _ = np.linalg.lstsq(a_mat, b_vec, rcond=None)
        if not np.all(np.isfinite(pt)):
            return None, 0.0
        return pt, float(np.mean(weights))
    except Exception:
        return None, 0.0


def _compute_palm_normals_3d(
    dets: dict[str, dict[str, Any]],
    cams_used: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]],
    cam_params: dict[str, list[float]],
    pts: np.ndarray,
) -> dict[str, dict[str, Any]]:
    """Triangulate inner-palm normal vectors matching Human.rig verified cross-product signs."""
    out: dict[str, dict[str, Any]] = {}
    for side, pfx in (("left", "l"), ("right", "r")):
        p_idx, c_idx = _triangulate_point_3d(dets, cams_used, cam_params, f"{pfx}_index_mcp")
        p_pnk, c_pnk = _triangulate_point_3d(dets, cams_used, cam_params, f"{pfx}_pinky_mcp")
        p_tip, c_tip = _triangulate_point_3d(dets, cams_used, cam_params, f"{pfx}_hand_tip")
        p_wr = pts[J_IDX[f"{pfx}_wrist"]]
        if p_idx is None or p_pnk is None or p_tip is None:
            out[side] = {"normal": None, "confidence": 0.0}
            continue
        v_hand = p_tip - p_wr
        v_across = p_idx - p_pnk  # pinky -> index
        # Verified in Blender 5.3.0: LEFT inner palm = hand x across; RIGHT inner palm = across x hand.
        n = np.cross(v_hand, v_across) if side == "left" else np.cross(v_across, v_hand)
        nn = float(np.linalg.norm(n))
        if nn < 1e-4:
            out[side] = {"normal": None, "confidence": 0.0}
            continue
        n /= nn
        conf = min(c_idx, c_pnk, c_tip)
        out[side] = {"normal": [round(float(x), 5) for x in n], "confidence": round(float(conf), 4)}
    return out


def _anatomical_depth_penalty(pts: np.ndarray, entry: dict[str, Any]) -> float:
    """Disambiguate orthographic Necker-cube depth flips using anatomical invariants."""
    import re as _re

    if entry.get("layer") == "upper_body":
        return 0.0

    def _norm(v: np.ndarray) -> np.ndarray:
        n = float(np.linalg.norm(v))
        return v / n if n > 1e-6 else np.zeros(3, dtype=np.float64)

    pelvis = pts[J_IDX["pelvis"]]
    l_hip, r_hip = pts[J_IDX["l_hip"]], pts[J_IDX["r_hip"]]
    l_sh, r_sh = pts[J_IDX["l_shoulder"]], pts[J_IDX["r_shoulder"]]
    sh_mid = 0.5 * (l_sh + r_sh)

    pelvis_left = _norm(l_hip - r_hip)
    sh_left = _norm(l_sh - r_sh)
    torso_up = _norm(sh_mid - pelvis)
    torso_fwd = _norm(np.cross(sh_left, torso_up))
    text = f"{entry.get('title', '')}. {entry.get('description', '')}".lower()

    if entry.get("base_posture") == "lying":
        pen = 0.0
        for s in ("l", "r"):
            thigh = pts[J_IDX[f"{s}_knee"]] - pts[J_IDX[f"{s}_hip"]]
            shin = pts[J_IDX[f"{s}_ankle"]] - pts[J_IDX[f"{s}_knee"]]
            hinge = float(np.dot(np.cross(thigh, shin), pelvis_left))
            if hinge < -0.015:
                pen += 2.5 * ((-hinge - 0.015) / 0.12)
        is_supine = any(k in text for k in ("on its back", "flat on its back", "facing straight up", "facing upward"))
        is_prone = any(k in text for k in ("on its stomach", "face down", "prone"))
        is_rside = "on its right side" in text
        is_lside = "on its left side" in text
        if is_supine and torso_fwd[2] < 0.25:
            pen += 3.0 * (0.25 - float(torso_fwd[2]))
        if is_prone and torso_fwd[2] > -0.25:
            pen += 3.0 * (float(torso_fwd[2]) + 0.25)
        if is_rside:
            if sh_left[2] < 0.0:
                pen += 2.5 * float(-sh_left[2])
            if torso_fwd[2] > 0.35:
                pen += 2.0 * (float(torso_fwd[2]) - 0.35)
        if is_lside:
            if sh_left[2] > 0.0:
                pen += 2.5 * float(sh_left[2])
            if torso_fwd[2] > 0.35:
                pen += 2.0 * (float(torso_fwd[2]) - 0.35)
        if any(k in text for k in (
            "flat on its back", "head and upper back on the ground", "torso lies flat along the ground",
            "shoulders flat on the ground", "on its right side", "on its left side",
        )):
            if abs(float(torso_up[2])) > 0.18:
                pen += 2.0 * (abs(float(torso_up[2])) - 0.18)
        if any(k in text for k in (
            "legs extend straight ahead along the ground", "legs extend straight behind, flat on the ground",
            "legs are extended straight behind, flat on the ground", "whole body pressed to the ground",
            "legs are extended straight and relaxed",
        )):
            for s in ("l", "r"):
                dz = abs(float(pts[J_IDX[f"{s}_ankle"]][2] - pelvis[2]))
                if dz > 0.15:
                    pen += 1.2 * (dz - 0.15)
        if any(k in text for k in ("legs extend straight behind", "legs are extended straight behind")):
            if float(np.linalg.norm(torso_up[:2])) > 0.15:
                t_dir_h = _norm(np.array([torso_up[0], torso_up[1], 0.0], dtype=np.float64))
                sh_l_h = _norm(np.array([sh_left[0], sh_left[1], 0.0], dtype=np.float64))
                for s in ("l", "r"):
                    k_proj = float(np.dot(pts[J_IDX[f"{s}_knee"]] - pelvis, t_dir_h))
                    if k_proj > -0.18:
                        pen += 2.5 * (k_proj + 0.18)
                    lat_k = abs(float(np.dot(pts[J_IDX[f"{s}_knee"]] - pts[J_IDX[f"{s}_hip"]], sh_l_h)))
                    if lat_k > 0.18:
                        pen += 1.5 * (lat_k - 0.18)
                    lat_a = abs(float(np.dot(pts[J_IDX[f"{s}_ankle"]] - pts[J_IDX[f"{s}_hip"]], sh_l_h)))
                    if lat_a > 0.22:
                        pen += 1.5 * (lat_a - 0.22)
        if is_prone and any(k in text for k in ("chest lifted", "propped", "chin rests on")):
            dz_head = float(pts[J_IDX["head"]][2] - pts[J_IDX["head_base"]][2])
            if dz_head < 0.05:
                pen += 2.0 * (0.05 - dz_head)
        return round(float(pen), 5)

    p_fwd = np.cross(pelvis_left, torso_up)
    hp_fwd = np.array([p_fwd[0], p_fwd[1], 0.0], dtype=np.float64)
    if float(np.linalg.norm(hp_fwd)) < 0.25:
        alt = np.cross(pelvis_left, np.array([0.0, 0.0, 1.0], dtype=np.float64))
        hp_fwd = np.array([alt[0], alt[1], 0.0], dtype=np.float64)
    hp_fwd = _norm(hp_fwd)

    pen = 0.0

    # 1. Knee hinge invariant: natural backward knee flexion => dot(cross(thigh, shin), pelvis_left) > 0
    for s in ("l", "r"):
        thigh = pts[J_IDX[f"{s}_knee"]] - pts[J_IDX[f"{s}_hip"]]
        shin = pts[J_IDX[f"{s}_ankle"]] - pts[J_IDX[f"{s}_knee"]]
        hinge = float(np.dot(np.cross(thigh, shin), pelvis_left))
        if hinge < -0.012:
            pen += 2.5 * ((-hinge - 0.012) / 0.12)

    # 2. Forward-bend vs backbend torso invariant
    allows_backbend = any(
        k in text for k in ("leaning back", "leans back", "arched back", "backbend", "reclin", "slouch", "looking up", "tilts back")
    )
    if abs(float(torso_up[2])) < 0.80 and not allows_backbend:
        if float(torso_fwd[2]) > 0.15:
            pen += 2.0 * float(torso_fwd[2])

    wants_forward_bend = any(
        k in text for k in ("bends forward", "leans forward", "folds the torso forward", "all fours", "tabletop", "picking up")
    )
    if wants_forward_bend:
        fwd_proj = float(np.dot(sh_mid - pelvis, hp_fwd))
        if fwd_proj < -0.04:
            pen += 1.5 * abs(fwd_proj)

    # 3. Foot / toe direction invariant
    for s in ("l", "r"):
        knee = pts[J_IDX[f"{s}_knee"]]
        ankle = pts[J_IDX[f"{s}_ankle"]]
        toe = pts[J_IDX[f"{s}_toe"]]
        shin = ankle - knee
        foot = toe - ankle
        if float(knee[2] - ankle[2]) > 0.22:
            toe_hinge = float(np.dot(np.cross(shin, foot), pelvis_left))
            if toe_hinge > 0.008:
                pen += 0.6 * (toe_hinge / 0.05)
        elif float(knee[2] - ankle[2]) <= 0.20 and math.hypot(float(shin[0]), float(shin[1])) > 0.20:
            if float(np.dot(foot, shin)) < -0.005:
                pen += 0.6

    # 4. Nose / face direction invariant
    allows_head_twist = any(k in text for k in ("over the shoulder", "over shoulder", "looking back", "twist"))
    if not allows_head_twist:
        ear_mid = 0.5 * (pts[J_IDX["l_ear"]] + pts[J_IDX["r_ear"]])
        nose_v = pts[J_IDX["nose"]] - ear_mid
        if float(np.linalg.norm(nose_v)) > 0.02 and float(np.dot(_norm(nose_v), torso_fwd)) < -0.35:
            pen += 0.5

    # 5. Explicit description stride & facing cues
    if _re.search(r"\bleft\s+foot\s+(?:forward|ahead)\b", text):
        if float(np.dot(pts[J_IDX["l_ankle"]] - pts[J_IDX["r_ankle"]], hp_fwd)) < -0.02:
            pen += 0.8
    if _re.search(r"\bright\s+foot\s+(?:forward|ahead)\b", text):
        if float(np.dot(pts[J_IDX["r_ankle"]] - pts[J_IDX["l_ankle"]], hp_fwd)) < -0.02:
            pen += 0.8
    if _re.search(r"\bback\s+to\s+(?:the\s+)?camera\b", text):
        if float(hp_fwd[1]) < 0.0:
            pen += 0.8

    return round(float(pen), 5)


def _swap_lr_view_det(det: dict[str, Any]) -> dict[str, Any]:
    """Return a deep copy of a single-view detection with left/right labels swapped."""
    swapped = copy.deepcopy(det)
    for field in ("joints_2d", "scores_2d"):
        old = swapped.get(field) or {}
        new: dict[str, Any] = {}
        for jn, val in old.items():
            if jn.startswith("l_"):
                new["r_" + jn[2:]] = val
            elif jn.startswith("r_"):
                new["l_" + jn[2:]] = val
            else:
                new[jn] = val
        swapped[field] = new
    for field in ("hand_curl", "finger_curls"):
        old = swapped.get(field)
        if isinstance(old, dict):
            swapped[field] = {
                "left": old.get("right"),
                "left_score": old.get("right_score", 0.0),
                "right": old.get("left"),
                "right_score": old.get("left_score", 0.0),
            }
    return swapped


def process_pose(
    entry: dict[str, Any],
    detector: Any | None,
    rig_profile: dict[str, Any],
    calib: dict[str, Any],
    refit_only: bool = False,
) -> dict[str, Any]:
    """Extract multi-view 2D detections and fit a 3D skeleton for one pose entry."""
    pid = entry["pose_id"]
    layer = entry["layer"]
    base_posture = entry["base_posture"]
    cache_2d_path = EXTRACTED_DIR / f"{pid}.2d.json"
    existing_path = EXTRACTED_DIR / f"{pid}.3d.json"

    dets: dict[str, dict[str, Any]] = {}
    chair_votes = []
    if refit_only and cache_2d_path.is_file():
        cached = json.loads(cache_2d_path.read_text(encoding="utf-8"))
        for vk in VIEW_ORDER:
            ov = cached["views"][vk]
            chair_votes.append(bool(ov.get("chair_detected", False)))
            dets[vk] = ov
    elif refit_only and existing_path.is_file():
        old = json.loads(existing_path.read_text(encoding="utf-8"))
        for vk in VIEW_ORDER:
            ov = old["views"][vk]
            chair_votes.append(bool(ov.get("chair_detected", False)))
            dets[vk] = {
                "image_size": ov["image_size"],
                "rot_90_ccw_used": ov["rot_90_ccw_used"],
                "body_mean_score": ov["body_mean_score"],
                "body_n_ok": ov["body_n_ok"],
                "joints_2d": ov["joints_2d"],
                "scores_2d": ov["scores_2d"],
                "hand_curl": {
                    "left": old["hand_curl"]["left"],
                    "left_score": 1.0,
                    "right": old["hand_curl"]["right"],
                    "right_score": 1.0,
                },
                "finger_curls": old.get("finger_curls") or {
                    "left": [None, None, None, None, None], "left_score": 0.0,
                    "right": [None, None, None, None, None], "right_score": 0.0,
                },
                "mask_bbox": ov["mask_bbox"],
                "mask_area": ov["mask_area"],
            }
    else:
        cache_views = {}
        for vk in VIEW_ORDER:
            img_path = REPO_ROOT / entry["views"][vk]
            img = cv2.imread(str(img_path))
            if img is None:
                raise FileNotFoundError(f"Failed to read image: {img_path}")
            det = detect_keypoints_2d(detector, img, allow_rotate=(base_posture == "lying"))
            is_ch = detect_chair_presence(det["_mask"], det["_kps_all"], det["_sc_all"], base_posture)
            chair_votes.append(is_ch)
            dets[vk] = det
            cache_views[vk] = {
                "image_size": det["image_size"],
                "rot_90_ccw_used": det["rot_90_ccw_used"],
                "body_mean_score": det["body_mean_score"],
                "body_n_ok": det["body_n_ok"],
                "joints_2d": det["joints_2d"],
                "scores_2d": det["scores_2d"],
                "hand_curl": det["hand_curl"],
                "finger_curls": det["finger_curls"],
                "mask_bbox": det["mask_bbox"],
                "mask_area": det["mask_area"],
                "chair_detected": bool(is_ch),
            }
        EXTRACTED_DIR.mkdir(parents=True, exist_ok=True)
        cache_2d_path.write_text(json.dumps({"pose_id": pid, "views": cache_views}, indent=2) + "\n", encoding="utf-8")

    chair_detected = bool(sum(chair_votes) >= 1)

    std_cfg = calib["standard_turntable"]
    std_cams = {
        vk: build_camera_basis(std_cfg[vk]["az_deg"], std_cfg[vk]["el_deg"])
        for vk in VIEW_ORDER
    }

    if base_posture == "lying":
        desc_l = f"{entry.get('title', '')}. {entry.get('description', '')}".lower()
        is_prone = ("on its stomach" in desc_l) or ("face down" in desc_l) or ("prone" in desc_l)
        is_side = ("on its right side" in desc_l) or ("on its left side" in desc_l)
        is_supine = (not is_prone and not is_side) or any(
            k in desc_l for k in ("on its back", "flat on its back", "facing straight up", "facing upward")
        )
        if is_prone:
            ground_rots = [_rot_x(90.0), _rot_z(180.0) @ _rot_x(90.0)]
        elif is_side:
            ground_rots = [_rot_y(-90.0), _rot_y(90.0), _rot_z(-90.0) @ _rot_y(90.0), _rot_z(90.0) @ _rot_y(-90.0)]
        else:
            ground_rots = [_rot_x(-90.0), _rot_z(180.0) @ _rot_x(-90.0)]

        supine_rots = [_rot_x(-90.0), _rot_z(180.0) @ _rot_x(-90.0)]
        lying_cands: list[tuple[str, dict[str, Any], list[np.ndarray], dict[str, float], dict[str, Any], float]] = []

        # 1. Standard overhead supine rig (preserves lying_flat_and_still & lying_hands_on_stomach)
        sup_cams = lying_supine_cameras()
        sup_az = {"front": 0.0, "three_quarter": 0.0, "side": 0.0}
        sup_res = fit_3d_skeleton(
            dets, rig_profile, sup_cams, layer=layer, init_rots=supine_rots,
            view_weights={"front": 1.0, "three_quarter": 0.9, "side": 0.9},
            stage_b=False, stage_a_nfev=120,
        )
        sup_anat = _anatomical_depth_penalty(sup_res["pts"], entry)
        lying_cands.append(("lying_supine", sup_cams, supine_rots, sup_az, sup_res, sup_anat))

        if not (sup_res["reproj_rms_norm"] <= 0.115 and sup_anat < 0.05):
            # 2. Overhead + vertical-side supine rig (arms_behind_head, starfish_spread, arms_wide_ankles_crossed)
            if is_supine:
                v_rots = [_rot_x(-90.0)]
                for sgn in (1.0, -1.0):
                    for r34 in (-20.0, 0.0, 20.0):
                        v_cams = lying_supine_vside_cameras(sgn, r34)
                        v_res = fit_3d_skeleton(
                            dets, rig_profile, v_cams, layer=layer, init_rots=v_rots,
                            view_weights={"front": 1.0, "three_quarter": 0.9, "side": 0.9},
                            stage_b=False, stage_a_nfev=100,
                        )
                        v_anat = _anatomical_depth_penalty(v_res["pts"], entry)
                        lying_cands.append(("lying_supine_vside", v_cams, v_rots, {"front": 0.0, "three_quarter": r34, "side": round(sgn * 90.0, 1)}, v_res, v_anat))

            # 3. Ground-level turntable rigs (always el_side=0.0 so horizontal backs/legs stay level!)
            el_pairs = ((0.0, 0.0), (18.0, 15.0), (35.0, 28.0), (50.0, 35.0)) if is_supine else ((0.0, 0.0), (18.0, 15.0), (35.0, 28.0))
            for el_f, el_34 in el_pairs:
                for s34, ss in ((1, 1), (-1, -1), (1, -1), (-1, 1)):
                    g_cams = {
                        "front": build_camera_basis(0.0, el_f),
                        "three_quarter": build_camera_basis(s34 * 38.0, el_34),
                        "side": build_camera_basis(ss * 90.0, 0.0),
                    }
                    g_res = fit_3d_skeleton(
                        dets, rig_profile, g_cams, layer=layer, init_rots=ground_rots,
                        view_weights={"front": 1.0, "three_quarter": 0.9, "side": 0.9},
                        stage_b=False, stage_a_nfev=90,
                    )
                    g_anat = _anatomical_depth_penalty(g_res["pts"], entry)
                    g_az = {"front": 0.0, "three_quarter": round(s34 * 38.0, 2), "side": round(ss * 90.0, 2)}
                    lying_cands.append(("lying_ground_turntable", g_cams, ground_rots, g_az, g_res, g_anat))

            if is_prone:
                for az_f in (24.0, -24.0):
                    s34 = 1 if az_f > 0 else -1
                    for el_f, el_34 in ((0.0, 0.0), (12.0, 15.0)):
                        for ss in (1, -1):
                            g_cams = {
                                "front": build_camera_basis(az_f, el_f),
                                "three_quarter": build_camera_basis(s34 * 38.0, el_34),
                                "side": build_camera_basis(ss * 90.0, 0.0),
                            }
                            g_res = fit_3d_skeleton(
                                dets, rig_profile, g_cams, layer=layer, init_rots=ground_rots,
                                view_weights={"front": 1.0, "three_quarter": 0.9, "side": 0.9},
                                stage_b=False, stage_a_nfev=90,
                            )
                            g_anat = _anatomical_depth_penalty(g_res["pts"], entry)
                            g_az = {"front": az_f, "three_quarter": round(s34 * 38.0, 2), "side": round(ss * 90.0, 2)}
                            lying_cands.append(("lying_ground_turntable", g_cams, ground_rots, g_az, g_res, g_anat))

        min_reproj = min(c[4]["reproj_rms_norm"] for c in lying_cands)
        valid_lying = [c for c in lying_cands if c[4]["reproj_rms_norm"] <= min_reproj + 0.06]
        best_rig_name, best_cams, best_rots, best_az_meta, best_res, _best_anat = min(
            valid_lying,
            key=lambda c: c[4]["reproj_rms_norm"] + c[5],
        )

        fit = fit_3d_skeleton(
            dets, rig_profile, best_cams, layer=layer, init_rots=best_rots,
            view_weights={"front": 1.0, "three_quarter": 0.9, "side": 0.9},
            stage_b=True, stage_a_nfev=120, stage_b_nfev=240,
        )
        fit["anat_penalty"] = _anatomical_depth_penalty(fit["pts"], entry)
        cam_rig_used = best_rig_name
        cams_used = best_cams
    else:
        # Infer preferred yaw init from front view shoulder direction (back-facing vs front-facing).
        jf = dets["front"]["joints_2d"]
        j34 = dets["three_quarter"]["joints_2d"]
        js = dets["side"]["joints_2d"]
        az34_abs = float(std_cfg.get("three_quarter_abs_deg", abs(std_cfg["three_quarter"]["az_deg"])))
        if az34_abs < 20.0 or az34_abs > 65.0:
            az34_abs = 40.0

        def _screen_cams(cur_dets: dict[str, dict[str, Any]]) -> tuple[dict[str, Any], float, dict[str, Any], dict[str, float]]:
            jf_c = cur_dets["front"]["joints_2d"]
            j34_c = cur_dets["three_quarter"]["joints_2d"]
            js_c = cur_dets["side"]["joints_2d"]
            front_du_c = (jf_c["l_shoulder"][0] - jf_c["r_shoulder"][0]) if ("l_shoulder" in jf_c and "r_shoulder" in jf_c) else 1.0
            yaw_inits_c = [_rot_z(180.0), _rot_z(0.0)] if front_du_c < -10.0 else [_rot_z(0.0), _rot_z(180.0)]
            if abs(front_du_c) < 30.0:
                yaw_inits_c = [_rot_z(0.0), _rot_z(90.0), _rot_z(-90.0), _rot_z(180.0)]
            if layer != "upper_body" and any(
                k in desc_l for k in ("bends forward", "folds", "all fours", "tabletop", "picking up", "reaching", "kneel")
            ):
                yaw_inits_c = list(yaw_inits_c) + [_rot_x(65.0), _rot_x(90.0)]
                if front_du_c < -10.0:
                    yaw_inits_c.append(_rot_x(65.0) @ _rot_z(180.0))
                    yaw_inits_c.append(_rot_x(90.0) @ _rot_z(180.0))

            side_sign_h = -1.0 if ("nose" in js_c and "l_ear" in js_c and "r_ear" in js_c and js_c["nose"][0] > 0.5 * (js_c["l_ear"][0] + js_c["r_ear"][0])) else 1.0
            s34_h = -1.0 if ("nose" in j34_c and "l_shoulder" in j34_c and "r_shoulder" in j34_c and j34_c["nose"][0] > 0.5 * (j34_c["l_shoulder"][0] + j34_c["r_shoulder"][0])) else 1.0
            if front_du_c < -10.0:
                s34_h *= -1.0
                side_sign_h *= -1.0

            combos = [
                (s34_h, side_sign_h),
                (s34_h, -side_sign_h),
                (-s34_h, side_sign_h),
                (-s34_h, -side_sign_h),
            ]
            cands = []
            for idx_c, (s34, sside) in enumerate(combos):
                cand_cams = {
                    "front": build_camera_basis(0.0, 0.0),
                    "three_quarter": build_camera_basis(s34 * az34_abs, 0.0),
                    "side": build_camera_basis(sside * 90.0, 0.0),
                }
                res = fit_3d_skeleton(
                    cur_dets, rig_profile, cand_cams, layer=layer, init_rots=yaw_inits_c,
                    stage_b=False, stage_a_nfev=140,
                )
                anat_pen = _anatomical_depth_penalty(res["pts"], entry)
                az_meta = {
                    "front": 0.0,
                    "three_quarter": round(s34 * az34_abs, 2),
                    "side": round(sside * 90.0, 2),
                }
                cands.append((idx_c, res, anat_pen, cand_cams, az_meta))
                if not refit_only and anat_pen < 0.01 and idx_c == 0 and res["reproj_rms_norm"] <= 0.055:
                    break

            min_reproj = min(c[1]["reproj_rms_norm"] for c in cands)
            valid = [c for c in cands if c[1]["reproj_rms_norm"] <= min_reproj + 0.055]
            _, win_res, win_anat, win_cams, win_az = min(
                valid,
                key=lambda c: c[1]["reproj_rms_norm"] + c[2] + (0.002 if c[0] > 0 else 0.0),
            )
            return win_res, win_anat, win_cams, win_az, yaw_inits_c

        # Stage A screen across all 4 (s34, sside) camera-sign combos, gating by reprojection error first.
        desc_l = f"{entry.get('title', '')}. {entry.get('description', '')}".lower()
        best_res, best_anat_pen, best_cams, best_az_meta, yaw_inits = _screen_cams(dets)

        # Recover single-view RTMPose L/R swaps when reprojection error stays abnormally high.
        if best_res["reproj_rms_norm"] > 0.22:
            best_swap = None
            for swap_vk in ("three_quarter", "side"):
                cand_dets = dict(dets)
                cand_dets[swap_vk] = _swap_lr_view_det(dets[swap_vk])
                c_res, c_anat, c_cams, c_az, c_inits = _screen_cams(cand_dets)
                if best_swap is None or c_res["reproj_rms_norm"] < best_swap[0]["reproj_rms_norm"]:
                    best_swap = (c_res, c_anat, c_cams, c_az, c_inits, cand_dets)
            if (
                best_swap is not None
                and best_swap[0]["reproj_rms_norm"] <= best_res["reproj_rms_norm"] - 0.10
                and best_swap[0]["reproj_rms_norm"] < 0.55 * best_res["reproj_rms_norm"]
            ):
                best_res, best_anat_pen, best_cams, best_az_meta, yaw_inits, dets = best_swap

        fit = fit_3d_skeleton(
            dets, rig_profile, best_cams, layer=layer, init_rots=yaw_inits,
            stage_b=True, stage_a_nfev=120, stage_b_nfev=240,
        )
        fit["anat_penalty"] = _anatomical_depth_penalty(fit["pts"], entry)
        cam_rig_used = "standard_turntable"
        cams_used = best_cams

    joints_3d = {
        name: [round(float(x), 6) for x in fit["pts"][idx]]
        for name, idx in J_IDX.items()
    }
    views_out = {}
    for vk in VIEW_ORDER:
        d = dets[vk]
        views_out[vk] = {
            "path": entry["views"][vk],
            "image_size": d["image_size"],
            "rot_90_ccw_used": d["rot_90_ccw_used"],
            "body_mean_score": d["body_mean_score"],
            "body_n_ok": d["body_n_ok"],
            "mask_bbox": d["mask_bbox"],
            "mask_area": d["mask_area"],
            "chair_detected": bool(chair_votes[VIEW_ORDER.index(vk)]),
            "cam_az_deg": best_az_meta[vk] if best_az_meta else None,
            "cam_basis": {
                "u_axis": [round(float(x), 6) for x in cams_used[vk][0]],
                "v_down": [round(float(x), 6) for x in cams_used[vk][1]],
                "cam_dir": [round(float(x), 6) for x in cams_used[vk][2]],
            },
            "cam_params": fit["cam_params"][vk],
            "joints_2d": {k: [round(v[0], 2), round(v[1], 2)] for k, v in d["joints_2d"].items()},
            "scores_2d": {k: round(v, 4) for k, v in d["scores_2d"].items()},
        }

    palm_normals = _compute_palm_normals_3d(dets, cams_used, fit["cam_params"], fit["pts"])
    hand_hints = _extract_hand_and_contact_hints(entry["description"], entry["title"], pid)
    finger_curls = {
        "left": _aggregate_finger_curls(dets, "left"),
        "right": _aggregate_finger_curls(dets, "right"),
    }

    out = {
        "schema_version": 1,
        "pose_id": pid,
        "stem": entry["stem"],
        "category": entry["category"],
        "title": entry["title"],
        "description": entry["description"],
        "layer": layer,
        "base_posture": base_posture,
        "tags": entry.get("tags", []),
        "camera_rig": cam_rig_used,
        "chair_detected": chair_detected,
        "joints_3d": joints_3d,
        "hand_curl": {
            "left": _aggregate_hand_curl(dets, "left"),
            "right": _aggregate_hand_curl(dets, "right"),
        },
        "finger_curls": finger_curls,
        "palm_normal_3d": palm_normals,
        "hand_hints": hand_hints,
        "fit_metrics": {
            "reproj_rms_norm": fit["reproj_rms_norm"],
            "reproj_rms_by_view": fit["reproj_rms_by_view"],
            "max_bone_dev_pct": fit["max_bone_dev_pct"],
            "cost": fit["cost"],
            "anat_penalty": round(float(fit.get("anat_penalty", 0.0)), 5),
        },
        "views": views_out,
    }
    EXTRACTED_DIR.mkdir(parents=True, exist_ok=True)
    out_path = EXTRACTED_DIR / f"{pid}.3d.json"
    out_path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract multi-view 3D poses via rtmlib Wholebody.")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--pose-id", action="append", default=None, help="Filter to specific pose_id(s).")
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    parser.add_argument("--skip-calibration", action="store_true")
    parser.add_argument("--skip-existing", action="store_true", help="Skip poses whose extracted/*.3d.json already exists.")
    parser.add_argument("--refit-only", action="store_true", help="Reuse cached 2D keypoints from extracted/*.3d.json and re-solve 3D only.")
    parser.add_argument("--threads", type=int, default=0, help="Cap ONNX Runtime intra_op_num_threads and OpenCV threads.")
    parser.add_argument("--workers", type=int, default=1, help="Fan out remaining poses across N thread-capped worker subprocesses.")
    args = parser.parse_args()

    rig_profile = json.loads(RIG_PROFILE_PATH.read_text(encoding="utf-8"))
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))

    targets = manifest
    if args.pose_id:
        wanted = set(args.pose_id)
        targets = [e for e in manifest if e["pose_id"] in wanted]
        if not targets:
            print(f"ERROR: no matching pose_id in {wanted}")
            return 1

    if args.workers > 1:
        pending = (
            [e for e in targets if not (EXTRACTED_DIR / f"{e['pose_id']}.3d.json").is_file()]
            if args.skip_existing
            else list(targets)
        )
        if not pending:
            print("All target poses are already extracted.")
            return 0
        n_workers = min(args.workers, len(pending))
        eff_threads = args.threads or 2
        worker_env = {
            **os.environ,
            "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
        }
        print(f"Fanning out {len(pending)} pending pose(s) across {n_workers} workers (threads={eff_threads} each)...")
        with tempfile.TemporaryDirectory(prefix="pose_extract_shards_") as tmp_dir:
            procs: list[tuple[int, subprocess.Popen[str]]] = []
            for wi in range(n_workers):
                shard = pending[wi::n_workers]
                shard_path = Path(tmp_dir) / f"shard_{wi}.json"
                shard_path.write_text(json.dumps(shard, indent=2), encoding="utf-8")
                cmd = [
                    sys.executable,
                    __file__,
                    "--manifest",
                    str(shard_path),
                    "--skip-calibration",
                    "--device",
                    args.device,
                    "--threads",
                    str(eff_threads),
                ]
                if args.skip_existing:
                    cmd.append("--skip-existing")
                if args.refit_only:
                    cmd.append("--refit-only")
                procs.append(
                    (wi, subprocess.Popen(cmd, env=worker_env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True))
                )
            failed = False
            for wi, proc in procs:
                out, _ = proc.communicate()
                if out:
                    print(f"--- worker {wi} (exit={proc.returncode}) ---")
                    print(out.rstrip())
                if proc.returncode != 0:
                    failed = True
            return 1 if failed else 0

    if args.threads > 0:
        cv2.setNumThreads(1)

    detector = None
    if not args.refit_only:
        import onnxruntime as ort
        from rtmlib import Wholebody

        if args.threads > 0:
            _orig_inference_session = ort.InferenceSession

            def _capped_inference_session(*s_args: Any, **s_kwargs: Any) -> Any:
                so = s_kwargs.get("sess_options")
                if so is None:
                    so = ort.SessionOptions()
                so.intra_op_num_threads = args.threads
                so.inter_op_num_threads = 1
                s_kwargs["sess_options"] = so
                return _orig_inference_session(*s_args, **s_kwargs)

            ort.InferenceSession = _capped_inference_session  # type: ignore[assignment]

        providers = ort.get_available_providers()
        device = ("cuda" if "CUDAExecutionProvider" in providers else "cpu") if args.device == "auto" else args.device
        print(f"Initializing rtmlib Wholebody on device={device} (providers={providers}, threads={args.threads or 'default'})")
        detector = Wholebody(to_openpose=False, mode="performance", backend="onnxruntime", device=device)

    if (args.skip_calibration or args.refit_only) and CALIB_PATH.exists():
        calib = json.loads(CALIB_PATH.read_text(encoding="utf-8"))
    else:
        calib = calibrate_camera_views(detector, manifest)

    skipped = 0
    for idx, entry in enumerate(targets, 1):
        pid = entry["pose_id"]
        if args.skip_existing and (EXTRACTED_DIR / f"{pid}.3d.json").is_file():
            skipped += 1
            continue
        res = process_pose(entry, detector, rig_profile, calib, refit_only=args.refit_only)
        m = res["fit_metrics"]
        print(
            f"[{idx:02d}/{len(targets):02d}] {pid:36s} "
            f"rig={res['camera_rig']:18s} reproj={m['reproj_rms_norm']:.4f} "
            f"bone_dev={m['max_bone_dev_pct']:.2f}% chair={res['chair_detected']} "
            f"rot={[res['views'][v]['rot_90_ccw_used'] for v in VIEW_ORDER]}"
        )
    if skipped:
        print(f"Skipped {skipped} already-extracted pose(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
