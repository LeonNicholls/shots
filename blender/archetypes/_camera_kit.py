"""
archetypes/_camera_kit.py
=========================

Standard camera-coverage builders. Each archetype assembles its camera
list from these primitives, with archetype-specific positions.

Naming convention (per PRD §6.1):
    CAM_<type>_<subject>[_<modifier>]

Hide-mode default (per PRD §6.2): `render+shadow`. The hidden actor
is acoustically present but visually absent — same as a clean live-action
single. Authors can override per-camera.

`use_for` taxonomy (per PRD §6.3):
    establishing, dialogue_exchange, reaction, isolation,
    internal_moment, emotional_climax, revelation, confrontation,
    intimate, surveillance, object_focus, transition,
    heroic, vulnerable, thinking
"""

from typing import List, Dict, Any, Optional, Tuple
import mathutils

# At runtime this resolves via the package layout; in the source.py
# snapshot the helpers (including make_camera) are already inlined
# above this section, so the symbol is already in scope.
from archetype_helpers import make_camera, lens_for_distance


def _vec3(v):
    """Coerce a Vector or tuple to a 3-tuple (x, y, z)."""
    if hasattr(v, "x"):
        return (v.x, v.y, v.z)
    return tuple(v)


# ---------------------------------------------------------------------------
# Use-for tag presets — each camera role has a distinct dramatic intent.
# These are what differentiate dirty MCUs from clean MCUs in the matcher.
# ---------------------------------------------------------------------------

USE_FOR = {
    "master":      ["establishing"],
    "two_shot":    ["dialogue_exchange", "establishing"],
    "mcu_dirty":   ["dialogue_exchange", "reaction"],
    "mcu_clean":   ["isolation", "internal_moment"],
    "cu_dirty":    ["dialogue_exchange", "intimate"],
    "cu_clean":    ["emotional_climax", "revelation"],
    "ots":         ["dialogue_exchange", "confrontation"],
    "insert":      ["object_focus", "reveal"],
    "profile":     ["thinking", "transition", "profile"],
    "low":         ["heroic"],
    "high":        ["vulnerable"],
    "pov":         ["intimate", "surveillance"],
    "monologue_frontal": ["dialogue_exchange", "establishing"],
    "monologue_3q":      ["dialogue_exchange", "internal_moment"],
    "monologue_eyes":    ["emotional_climax", "revelation"],
}


# ---------------------------------------------------------------------------
# OTS framing constraints (from cinematic conventions)
# Values validated against rendered output — see review2.md §3.2
# ---------------------------------------------------------------------------

OTS_BEHIND_DEFAULT_M = 0.45      # distance past FG shoulder along eyeline
OTS_LATERAL_DEFAULT_M = 0.40     # perpendicular offset from eyeline
OTS_AIM_DROP_DEFAULT_M = 0.10    # target Z offset below eye

# Validated ranges — clamp_ots_offset() enforces these
OTS_LATERAL_MIN_M = 0.22
OTS_LATERAL_MAX_M = 0.50
OTS_BEHIND_MIN_M = 0.30
OTS_BEHIND_MAX_M = 0.85


def clamp_ots_offset(lateral: float, behind: float) -> tuple:
    """Clamp OTS camera offsets to the validated range.
    Logs a warning if values were out of range."""
    clamped_lateral = max(OTS_LATERAL_MIN_M, min(lateral, OTS_LATERAL_MAX_M))
    clamped_behind = max(OTS_BEHIND_MIN_M, min(behind, OTS_BEHIND_MAX_M))
    if clamped_lateral != lateral or clamped_behind != behind:
        print(f"  ⚠️  OTS offset clamped: lateral {lateral:.2f}→{clamped_lateral:.2f}, "
              f"behind {behind:.2f}→{clamped_behind:.2f}")
    return (clamped_lateral, clamped_behind)


# ---------------------------------------------------------------------------
# Vertical (9:16) framing adjustments for micro-drama
# ---------------------------------------------------------------------------

VERTICAL_HEADROOM_RATIO = 0.08     # tighter than 16:9's ~0.12
VERTICAL_DEFAULT_LENS_MM = 50.0    # longer than 16:9's typical 35mm
VERTICAL_UI_SAFE_TOP = 0.12        # fraction of frame eaten by platform UI
VERTICAL_UI_SAFE_BOTTOM = 0.20


# ---------------------------------------------------------------------------
# Camera-coverage helpers used by 2-actor archetypes
# ---------------------------------------------------------------------------

def add_master(name: str, location, target, lens_mm: float = 24.0,
               cameras_out: Optional[List[Dict[str, Any]]] = None):
    """Establishing wide shot. Shows whole staging."""
    cam = make_camera(name, location, target, lens_mm=lens_mm,
                      shot_type="WS", use_for=USE_FOR["master"], hide=[])
    if cameras_out is not None:
        cameras_out.append(_meta(cam, "WS", USE_FOR["master"], [], False))
    return cam


def add_two_shot(name: str, location, target, lens_mm: float = 35.0,
                 cameras_out: Optional[List[Dict[str, Any]]] = None):
    """Both characters in frame. Standard dialogue coverage anchor."""
    cam = make_camera(name, location, target, lens_mm=lens_mm,
                      shot_type="MS", use_for=USE_FOR["two_shot"], hide=[])
    if cameras_out is not None:
        cameras_out.append(_meta(cam, "MS", USE_FOR["two_shot"], [], False))
    return cam


def add_mcu_pair(actor_a_id: str, actor_b_id: str,
                 a_dirty_pos, a_dirty_target,
                 b_dirty_pos, b_dirty_target,
                 a_clean_pos=None, a_clean_target=None,
                 b_clean_pos=None, b_clean_target=None,
                 lens_mm: float = 50.0,
                 cameras_out: Optional[List[Dict[str, Any]]] = None,
                 is_world_space: bool = False):
    """Add MCU coverage for both actors with dirty + clean variants.
    Clean variants hide the off-axis actor with render+shadow modes
    by default. Falls back to dirty position if clean coords aren't given."""
    a_clean_pos = a_clean_pos or a_dirty_pos
    a_clean_target = a_clean_target or a_dirty_target
    b_clean_pos = b_clean_pos or b_dirty_pos
    b_clean_target = b_clean_target or b_dirty_target

    cams = [
        (f"CAM_mcu_a_dirty", a_dirty_pos, a_dirty_target, [],
         "MCU", USE_FOR["mcu_dirty"], False),
        (f"CAM_mcu_a_clean", a_clean_pos, a_clean_target,
         [f"{actor_b_id}:render+shadow"],
         "MCU", USE_FOR["mcu_clean"], True),
        (f"CAM_mcu_b_dirty", b_dirty_pos, b_dirty_target, [],
         "MCU", USE_FOR["mcu_dirty"], False),
        (f"CAM_mcu_b_clean", b_clean_pos, b_clean_target,
         [f"{actor_a_id}:render+shadow"],
         "MCU", USE_FOR["mcu_clean"], True),
    ]
    out = []
    for name, pos, target, hide, shot_type, use_for, clean in cams:
        cam = make_camera(name, pos, target, lens_mm=lens_mm,
                          shot_type=shot_type, use_for=use_for,
                          hide=hide, clean=clean, is_world_space=is_world_space)
        out.append(cam)
        if cameras_out is not None:
            cameras_out.append(_meta(cam, shot_type, use_for, hide, clean))
    return out


def add_cu_pair(actor_a_id: str, actor_b_id: str,
                a_pos, a_target, b_pos, b_target,
                lens_mm: float = 50.0,
                cameras_out: Optional[List[Dict[str, Any]]] = None,
                is_world_space: bool = False):
    """CU coverage for both actors. CUs are clean-only by convention —
    the camera position is geometrically inside the off-axis actor's body."""
    cams = [
        (f"CAM_cu_a_clean", a_pos, a_target, [f"{actor_b_id}:render+shadow"]),
        (f"CAM_cu_b_clean", b_pos, b_target, [f"{actor_a_id}:render+shadow"]),
    ]
    out = []
    for name, pos, target, hide in cams:
        cam = make_camera(name, pos, target, lens_mm=lens_mm,
                          shot_type="CU", use_for=USE_FOR["cu_clean"],
                          hide=hide, clean=True, is_world_space=is_world_space)
        out.append(cam)
        if cameras_out is not None:
            cameras_out.append(_meta(cam, "CU", USE_FOR["cu_clean"],
                                     hide, True))
    return out


def add_ots_pair(actor_a_id: str, actor_b_id: str,
                 a_over_b_pos, a_over_b_target,
                 b_over_a_pos, b_over_a_target,
                 lens_mm: float = 50.0,
                 cameras_out: Optional[List[Dict[str, Any]]] = None,
                 is_world_space: bool = False):
    """Over-the-shoulder pair. Both inherently dirty (the shoulder is
    the foreground compositional element). No hiding."""
    cams = [
        (f"CAM_ots_a_over_b", a_over_b_pos, a_over_b_target),
        (f"CAM_ots_b_over_a", b_over_a_pos, b_over_a_target),
    ]
    out = []
    for name, pos, target in cams:
        cam = make_camera(name, pos, target, lens_mm=lens_mm,
                          shot_type="OTS", use_for=USE_FOR["ots"],
                          hide=[], clean=False, is_world_space=is_world_space)
        out.append(cam)
        if cameras_out is not None:
            cameras_out.append(_meta(cam, "OTS", USE_FOR["ots"], [], False))
    return out


def add_insert(name: str, location, target, lens_mm: float = 85.0,
               hide: Optional[List[str]] = None,
               cameras_out: Optional[List[Dict[str, Any]]] = None,
               is_world_space: bool = False):
    """Hero-prop or detail INSERT shot. Tight close on a small object."""
    cam = make_camera(name, location, target, lens_mm=lens_mm,
                      shot_type="INSERT", use_for=USE_FOR["insert"],
                      hide=hide or [], clean=False, is_world_space=is_world_space)
    if cameras_out is not None:
        cameras_out.append(_meta(cam, "INSERT", USE_FOR["insert"],
                                 hide or [], False))
    return cam


# ---------------------------------------------------------------------------
# Specialty cameras for monologue and POV-driven archetypes
# ---------------------------------------------------------------------------

def add_monologue_camera(name: str, location, target,
                         shot_type: str, kind: str,
                         lens_mm: float = 50.0,
                         hide: Optional[List[str]] = None,
                         cameras_out: Optional[List[Dict[str, Any]]] = None):
    """Single-subject camera for monologue archetype.
    `kind` is one of: monologue_frontal, monologue_3q, monologue_eyes,
    profile, low, high — selects the use_for tags."""
    use_for = USE_FOR.get(kind, USE_FOR["monologue_3q"])
    cam = make_camera(name, location, target, lens_mm=lens_mm,
                      shot_type=shot_type, use_for=use_for,
                      hide=hide or [], clean=False)
    if cameras_out is not None:
        cameras_out.append(_meta(cam, shot_type, use_for, hide or [], False))
    return cam


def add_pov(name: str, subject_id: str, location, target, lens_mm: float = 35.0,
            hide: Optional[List[str]] = None,
            cameras_out: Optional[List[Dict[str, Any]]] = None):
    """POV camera, hiding the subject (we're seeing through their eyes)."""
    h = list(hide or [])
    h.append(f"{subject_id}:render+shadow")
    cam = make_camera(name, location, target, lens_mm=lens_mm,
                      shot_type="POV", use_for=USE_FOR["pov"],
                      hide=h, clean=True)
    if cameras_out is not None:
        cameras_out.append(_meta(cam, "POV", USE_FOR["pov"], h, True))
    return cam


# ---------------------------------------------------------------------------
# Internal: convert a camera object + spec to a template.json entry
# ---------------------------------------------------------------------------

def _meta(cam, shot_type: str, use_for: List[str],
          hide: List[str], clean: bool) -> Dict[str, Any]:
    return {
        "name": cam.name,
        "type": shot_type,
        "use_for": list(use_for),
        "hide": list(hide),
        "clean": bool(clean),
        "lens_mm": cam.data.lens,
    }


# ---------------------------------------------------------------------------
# Smart pair helpers — operate on actor-data dicts from seat_actor /
# stand_actor. Camera positions computed from each actor's facing
# direction; lenses auto-selected from the cheat sheet (with warnings).
#
# These eliminate the boilerplate of "query eye, derive position, pass to
# add_*_pair", and prevent the bugs that caused all of Tier 1 iteration:
#   - hardcoded eye height instead of querying
#   - 85mm lens at 0.6m distance (face won't fit)
#   - SHOULDER_DROP=0.18 used for seated OTS (should be 0.05)
#   - subtractions from room midpoint instead of subject position
# ---------------------------------------------------------------------------

def _check_lens(lens_mm: float, distance_m: float, shot_type: str) -> None:
    """Warn if a user-specified lens is wrong for the distance."""
    recommended = lens_for_distance(distance_m, shot_type)
    if lens_mm > recommended * 1.5 and distance_m < 1.0:
        print(f"  ⚠️  {shot_type} lens {lens_mm}mm at {distance_m:.2f}m — "
              f"face won't fit. Recommend {recommended}mm.")


def _compute_basis(a_data, b_data, arrangement: str) -> Tuple[mathutils.Vector, mathutils.Vector, mathutils.Vector]:
    """Computes (mid, axis, perp) basis vectors from the two actors."""
    eye_a = a_data["eye"]
    eye_b = b_data["eye"]
    mid = (eye_a + eye_b) / 2.0
    
    vec = (eye_a - eye_b).copy()
    vec.z = 0
    
    if arrangement == "face_to_face":
        if vec.length > 0.01:
            axis = vec.normalized()
        else:
            axis = mathutils.Vector((0, 1, 0))
        perp = mathutils.Vector((axis.y, -axis.x, 0))
    elif arrangement == "side_by_side":
        fa = a_data["facing"].copy()
        fa.z = 0
        fb = b_data["facing"].copy()
        fb.z = 0
        axis = (fa + fb).copy()
        if axis.length > 0.01:
            axis.normalize()
        else:
            axis = mathutils.Vector((0, 1, 0))
        perp_vec = (eye_b - eye_a).copy()
        perp_vec.z = 0
        if perp_vec.length > 0.01:
            perp = perp_vec.normalized()
        else:
            perp = mathutils.Vector((1, 0, 0))
    else:
        raise ValueError(f"Unknown arrangement: {arrangement}")
        
    return mid, axis, perp

def _apply_basis(mid, axis, perp, offset_x, offset_y, z) -> Tuple[float, float, float]:
    """Transforms an archetype-space (X,Y) offset into the world-space local basis."""
    loc = mid + perp * offset_x + axis * offset_y
    return (loc.x, loc.y, z)


def add_master_smart(actor_a_data, actor_b_data,
                     offset_x: float, offset_y: float,
                     z: float, target_z: float,
                     target_x: float = 0.0, target_y: float = 0.0,
                     lens_mm: float = 24.0,
                     arrangement: str = "face_to_face",
                     name: str = "CAM_master",
                     cameras_out: Optional[List[Dict[str, Any]]] = None):
    """Smart establishing wide shot that adapts to the actors' actual world positions."""
    mid, axis, perp = _compute_basis(actor_a_data, actor_b_data, arrangement)
    loc = _apply_basis(mid, axis, perp, offset_x, offset_y, z)
    tgt = _apply_basis(mid, axis, perp, target_x, target_y, target_z)
    return add_master(name, location=loc, target=tgt, lens_mm=lens_mm, cameras_out=cameras_out)


def add_two_shot_smart(actor_a_data, actor_b_data,
                       offset_x: float, offset_y: float,
                       z: float, target_z: float,
                       target_x: float = 0.0, target_y: float = 0.0,
                       lens_mm: float = 35.0,
                       arrangement: str = "face_to_face",
                       name: str = "CAM_2shot",
                       cameras_out: Optional[List[Dict[str, Any]]] = None):
    """Smart 2-shot that adapts to the actors' actual world positions."""
    mid, axis, perp = _compute_basis(actor_a_data, actor_b_data, arrangement)
    loc = _apply_basis(mid, axis, perp, offset_x, offset_y, z)
    tgt = _apply_basis(mid, axis, perp, target_x, target_y, target_z)
    return add_two_shot(name, location=loc, target=tgt, lens_mm=lens_mm, cameras_out=cameras_out)


def add_insert_smart(actor_a_data, actor_b_data,
                     offset_x: float, offset_y: float,
                     z: float, target_z: float,
                     target_x: float = 0.0, target_y: float = 0.0,
                     lens_mm: float = 85.0,
                     arrangement: str = "face_to_face",
                     name: str = "CAM_insert",
                     hide: Optional[List[str]] = None,
                     cameras_out: Optional[List[Dict[str, Any]]] = None):
    """Smart insert shot that adapts to the actors' actual world positions."""
    mid, axis, perp = _compute_basis(actor_a_data, actor_b_data, arrangement)
    loc = _apply_basis(mid, axis, perp, offset_x, offset_y, z)
    tgt = _apply_basis(mid, axis, perp, target_x, target_y, target_z)
    return add_insert(name, location=loc, target=tgt, lens_mm=lens_mm, hide=hide, cameras_out=cameras_out)


def add_cu_pair_smart(actor_a_data, actor_b_data,
                      distance_m: float = 0.7,
                      lens_mm: Optional[float] = None,
                      aim_drop: float = 0.08,
                      cameras_out: Optional[List[Dict[str, Any]]] = None):
    """CU pair using actor-data dicts. Camera placed in front of each
    actor at `distance_m`, looking slightly BELOW the eye so the eyes
    sit at the upper third of the frame and the whole head reads clearly
    (rather than the eyes landing at frame center, which crops the
    forehead/hairline at the top).

    "In front of" means: along the actor's facing direction. If the actor
    is facing +Y, the camera is placed Y+distance_m in front.

    Args:
        distance_m: camera-to-eye distance.
        lens_mm: explicit override; otherwise auto-selected from cheat sheet.
        aim_drop: Z offset BELOW the eye for the camera target. 0.08m
            puts the aim around the nose/mouth, which lands the eyes
            in the upper third of frame at typical CU framings. Set to
            0.0 for an eye-centered framing.

    Returns the camera objects.
    """
    if lens_mm is None:
        lens_mm = lens_for_distance(distance_m, "CU")
    else:
        _check_lens(lens_mm, distance_m, "CU")

    eye_a = actor_a_data["eye"]
    eye_b = actor_b_data["eye"]
    fa = actor_a_data["facing"]
    fb = actor_b_data["facing"]

    a_pos = (eye_a.x + fa.x * distance_m,
             eye_a.y + fa.y * distance_m,
             eye_a.z)
    b_pos = (eye_b.x + fb.x * distance_m,
             eye_b.y + fb.y * distance_m,
             eye_b.z)
    # Target slightly below eye — camera tilts down a few degrees,
    # eyes land at upper third of frame (cinematic convention).
    a_target = (eye_a.x, eye_a.y, eye_a.z - aim_drop)
    b_target = (eye_b.x, eye_b.y, eye_b.z - aim_drop)

    return add_cu_pair(
        actor_a_id=actor_a_data["id"],
        actor_b_id=actor_b_data["id"],
        a_pos=a_pos, a_target=a_target,
        b_pos=b_pos, b_target=b_target,
        lens_mm=lens_mm,
        cameras_out=cameras_out,
        is_world_space=True,
    )


def add_mcu_pair_smart(actor_a_data, actor_b_data,
                       distance_m: float = 1.2,
                       dirty_lateral: float = 0.20,
                       lens_mm: Optional[float] = None,
                       aim_drop: float = 0.15,
                       cameras_out: Optional[List[Dict[str, Any]]] = None):
    """MCU pair — clean (centered, in front of each actor) + dirty
    (offset laterally by `dirty_lateral` for 3/4 angle).

    Lens defaults to the cheat-sheet value for the chosen distance.
    `aim_drop` of 0.15m targets the upper chest, putting eyes in the
    upper third for a "head + shoulders" composition.
    """
    if lens_mm is None:
        lens_mm = lens_for_distance(distance_m, "MCU")
    else:
        _check_lens(lens_mm, distance_m, "MCU")

    eye_a = actor_a_data["eye"]
    eye_b = actor_b_data["eye"]
    fa = actor_a_data["facing"]
    fb = actor_b_data["facing"]

    # Right-hand vectors (perpendicular to facing)
    # When yaw=0 (facing +Y), right is +X. yaw_to_forward gives
    # forward = (-sin, cos, 0). Rotating 90° clockwise gives
    # right = (cos, sin, 0).
    ra_x, ra_y = fa.y, -fa.x   # NOTE: swap & negate one to get perpendicular
    rb_x, rb_y = fb.y, -fb.x

    a_clean = (eye_a.x + fa.x * distance_m,
               eye_a.y + fa.y * distance_m, eye_a.z)
    a_dirty = (a_clean[0] + ra_x * dirty_lateral,
               a_clean[1] + ra_y * dirty_lateral, a_clean[2])
    b_clean = (eye_b.x + fb.x * distance_m,
               eye_b.y + fb.y * distance_m, eye_b.z)
    b_dirty = (b_clean[0] + rb_x * dirty_lateral,
               b_clean[1] + rb_y * dirty_lateral, b_clean[2])
    a_target = (eye_a.x, eye_a.y, eye_a.z - aim_drop)
    b_target = (eye_b.x, eye_b.y, eye_b.z - aim_drop)

    return add_mcu_pair(
        actor_a_id=actor_a_data["id"],
        actor_b_id=actor_b_data["id"],
        a_dirty_pos=a_dirty, a_dirty_target=a_target,
        a_clean_pos=a_clean, a_clean_target=a_target,
        b_dirty_pos=b_dirty, b_dirty_target=b_target,
        b_clean_pos=b_clean, b_clean_target=b_target,
        lens_mm=lens_mm,
        cameras_out=cameras_out,
        is_world_space=True,
    )


def add_ots_pair_smart(actor_a_data, actor_b_data,
                       behind_m: float = 0.45,
                       lateral_m: float = 0.40,
                       aim_drop: float = 0.10,
                       lens_mm: Optional[float] = None,
                       cameras_out: Optional[List[Dict[str, Any]]] = None):
    """OTS pair using actor-data dicts. Camera positioned along the
    EYELINE (the line connecting the two actors' eyes) — slightly past
    the foreground actor's shoulder, offset perpendicular to the eyeline.

    This is the cinematically correct rule: OTS framing depends on the
    line between the two actors, NOT on which way either is facing. An
    earlier version of this helper used the foreground actor's facing
    direction, which broke for any geometry where actors face a shared
    point (table conversations, ensemble scenes) rather than each other.

    Args:
        behind_m: distance past the foreground shoulder along the eyeline.
            Sets how big the foreground shoulder appears in frame.
        lateral_m: perpendicular offset from the eyeline. Pushes the
            foreground shoulder to the SIDE of the frame so the
            background subject's face reads cleanly. Too small (e.g.
            0.10m) puts the foreground head directly in front of the
            lens. 0.40m is the standard "shoulder hugs frame edge" value.
        aim_drop: target Z offset below the eye. 0.10m drops the aim to
            the chin/upper chest, putting eyes in the upper portion of
            frame and ensuring the whole head is visible.
        lens_mm: optional override. If None, lens scales with actor
            separation: <1.2m → 35mm, 1.2-2.5m → 50mm, >2.5m → 85mm.

    SHOULDER_DROP is automatic from each actor's posture.
    """
    eye_a = actor_a_data["eye"]
    eye_b = actor_b_data["eye"]
    sh_a = actor_a_data["shoulder"]
    sh_b = actor_b_data["shoulder"]

    # Eyeline A→B (XY plane only — we don't tilt the camera up/down)
    ex = eye_b.x - eye_a.x
    ey = eye_b.y - eye_a.y
    separation = (ex * ex + ey * ey) ** 0.5
    if separation < 0.001:
        # Degenerate — actors at same position. Pick arbitrary direction.
        ux, uy = 0.0, 1.0
    else:
        ux = ex / separation
        uy = ey / separation
    # Perpendicular to the eyeline (right side when going A→B)
    px, py = uy, -ux

    # OTS subject A (camera shows B's shoulder, frames A):
    # Position past B along the eyeline (continuing A→B past B), offset
    # perpendicular. Result: camera looks back along eyeline at A, with
    # B's shoulder as foreground silhouette.
    cam_for_a = (sh_b.x + ux * behind_m + px * lateral_m,
                 sh_b.y + uy * behind_m + py * lateral_m,
                 sh_b.z)

    # OTS subject B (camera shows A's shoulder, frames B):
    # Position past A in the OPPOSITE direction along the eyeline.
    cam_for_b = (sh_a.x - ux * behind_m + px * lateral_m,
                 sh_a.y - uy * behind_m + py * lateral_m,
                 sh_a.z)

    if lens_mm is None:
        # Lens scales with actor separation:
        # close pair (intimate) → wide lens to fit FG shoulder
        # mid pair (typical indoor) → 50mm
        # far pair (long-axis like head-to-foot of dining table) → 85mm
        if separation < 1.2:
            lens_mm = 35.0
        elif separation < 2.5:
            lens_mm = 50.0
        else:
            lens_mm = 85.0

    return add_ots_pair(
        actor_a_id=actor_a_data["id"],
        actor_b_id=actor_b_data["id"],
        a_over_b_pos=cam_for_a,
        a_over_b_target=(eye_a.x, eye_a.y, eye_a.z - aim_drop),
        b_over_a_pos=cam_for_b,
        b_over_a_target=(eye_b.x, eye_b.y, eye_b.z - aim_drop),
        lens_mm=lens_mm,
        cameras_out=cameras_out,
        is_world_space=True,
    )


def add_profile_pair_smart(actor_a_data, actor_b_data,
                           distance_m: float = 2.0,
                           lens_mm: float = 50.0,
                           cameras_out: Optional[List[Dict[str, Any]]] = None):
    """Profile-pair: pure side angle on each actor (camera perpendicular
    to actor's facing, on the right-hand side). The other actor is
    hidden via render+shadow.
    """
    out = []
    for fg, bg, side_label in [(actor_a_data, actor_b_data, "a"),
                                (actor_b_data, actor_a_data, "b")]:
        eye = fg["eye"]
        # Right-side perpendicular
        f = fg["facing"]
        r_x, r_y = f.y, -f.x
        cam_pos = (eye.x + r_x * distance_m,
                   eye.y + r_y * distance_m,
                   eye.z)
        cam = make_camera(
            f"CAM_profile_{side_label}",
            cam_pos, _vec3(eye),
            lens_mm=lens_mm, shot_type="MS",
            use_for=USE_FOR["profile"],
            hide=[f"{bg['id']}:render+shadow"],
            clean=True,
            is_world_space=True,
        )
        out.append(cam)
        if cameras_out is not None:
            cameras_out.append(_meta(cam, "MS", USE_FOR["profile"],
                                     [f"{bg['id']}:render+shadow"], True))
    return out


def add_behind_pair_smart(actor_a_data, actor_b_data,
                           distance_m: float = 1.8,
                           lens_mm: float = 35.0,
                           cameras_out: Optional[List[Dict[str, Any]]] = None):
    """Behind-pair: camera positioned behind each actor, looking past them
    towards what they are facing (along their facing direction).
    """
    out = []
    for fg, bg, side_label in [(actor_a_data, actor_b_data, "a"),
                                (actor_b_data, actor_a_data, "b")]:
        eye = fg["eye"]
        f = fg["facing"]
        # Perpendicular vector to facing direction (right side)
        r_x, r_y = f.y, -f.x
        mag = (r_x * r_x + r_y * r_y) ** 0.5
        if mag > 0.001:
            r_x /= mag
            r_y /= mag
        else:
            r_x, r_y = 0.0, 1.0

        # Position behind the actor, slightly offset up and right/left to look over shoulder/back
        cam_pos = (eye.x - f.x * distance_m + r_x * 0.35,
                   eye.y - f.y * distance_m + r_y * 0.35,
                   eye.z + 0.20)
        # Target in front of the actor
        cam_tgt = (eye.x + f.x * 2.0,
                   eye.y + f.y * 2.0,
                   eye.z - 0.40)
        cam = make_camera(
            f"CAM_behind_{side_label}",
            cam_pos, cam_tgt,
            lens_mm=lens_mm, shot_type="MS",
            use_for=USE_FOR["profile"] + ["behind", "action_focus"],
            hide=[],
            clean=False,
            is_world_space=True,
        )
        out.append(cam)
        if cameras_out is not None:
            cameras_out.append(_meta(cam, "MS", USE_FOR["profile"] + ["behind", "action_focus"],
                                     [], False))
    return out


def _find_zone_object_in_scene(zone_name: str):
    import bpy
    if not zone_name:
        return None
    if zone_name.startswith("room."):
        zone_name = zone_name[len("room."):]
    for obj in bpy.data.objects:
        sn = obj.get("snap_name")
        if sn == zone_name:
            return obj
        if obj.name == zone_name:
            return obj
    for obj in bpy.data.objects:
        sn = obj.get("snap_name")
        if sn and zone_name in sn:
            return obj
        if zone_name in obj.name:
            return obj
    return None


def add_doorway_camera(zone_name: str, prefix: str = "",
                       cameras_out: Optional[List[Dict[str, Any]]] = None):
    import bpy
    import math
    from mathutils import Vector
    from archetype_helpers import make_camera, yaw_to_forward
    
    zone_obj = _find_zone_object_in_scene(zone_name)
    if not zone_obj:
        print(f"  ⚠️  add_doorway_camera: Zone '{zone_name}' object not found in scene.")
        return None
        
    zone_pos = zone_obj.matrix_world.translation.copy()
    facing_deg = zone_obj.get("facing_deg", 0.0)
    
    # Forward vector points inside the store
    f_vec = yaw_to_forward(facing_deg)
    # Right-side perpendicular vector
    p_vec = Vector((f_vec.y, -f_vec.x, 0.0))
    
    # Place camera ~3.0m inside along f_vec, offset laterally by -1.2m (left side)
    cam_pos = zone_pos + f_vec * 3.0 + p_vec * (-1.2)
    cam_pos.z = zone_pos.z + 1.6
    
    # Target is at head height on the door/zone
    cam_tgt = (zone_pos.x, zone_pos.y, zone_pos.z + 1.4)
    
    cam_name = f"CAM_{prefix}doorway" if prefix else "CAM_doorway"
    
    cam = make_camera(
        cam_name,
        cam_pos,
        cam_tgt,
        lens_mm=28.0,
        shot_type="WS",
        use_for=["establishing", "doorway", "entrance", "exit"],
        hide=[],
        clean=False
    )
    
    if cameras_out is not None:
        cameras_out.append(_meta(cam, "WS", ["establishing", "doorway", "entrance", "exit"], [], False))
        
    return cam


def generate_coverage_for_pair(actor_a_data, actor_b_data,
                                prefix: str = "",
                                cameras: list = None) -> list:
    """Generate standard 2P coverage set from resolved actor positions.
    Calls add_master_smart, add_two_shot_smart, add_mcu_pair_smart,
    add_cu_pair_smart, add_ots_pair_smart, and add_profile_pair_smart.
    Prefix namespaces cameras per beat: 'beat_03_' -> 'CAM_beat_03_master'.
    """
    import bpy
    generated = []

    # Keep track of starting index in cameras list to rename them in metadata
    start_idx = len(cameras) if cameras is not None else 0

    # Determine arrangement by facing directions
    fa = actor_a_data["facing"].copy()
    fa.z = 0
    fb = actor_b_data["facing"].copy()
    fb.z = 0
    if fa.length > 0.01:
        fa.normalize()
    if fb.length > 0.01:
        fb.normalize()
    
    # If they are facing in roughly the same direction (dot product > 0.5), it's side_by_side.
    # Otherwise, it's face_to_face.
    dot_val = fa.dot(fb)
    arrangement = "side_by_side" if dot_val > 0.5 else "face_to_face"

    # Calculate distance between actors
    eye_a = actor_a_data["eye"]
    eye_b = actor_b_data["eye"]
    vec = (eye_a - eye_b).copy()
    vec.z = 0
    dist = vec.length

    # Dynamically scale camera distance based on actor separation
    # If they are far apart, push the camera further back to frame both.
    master_dist = max(3.5, dist * 0.8)
    two_shot_dist = max(2.2, dist * 0.6)

    if arrangement == "face_to_face":
        # Master and Two Shot need to be offset laterally (along perp, which is offset_x)
        # offset_y (along axis) is 0.0 to stay centered between them.
        master_x = master_dist
        master_y = 0.0
        two_shot_x = two_shot_dist
        two_shot_y = 0.0
    else:
        # side_by_side: offset in front of them (along axis, which is offset_y)
        # offset_x (along perp) is 0.0 to stay centered.
        master_x = 0.0
        master_y = master_dist
        two_shot_x = 0.0
        two_shot_y = two_shot_dist

    # 1. Master Establishing WS
    add_master_smart(
        actor_a_data, actor_b_data,
        offset_x=master_x, offset_y=master_y, z=1.75, target_z=1.45,
        arrangement=arrangement,
        name=f"CAM_{prefix}master" if prefix else "CAM_master",
        cameras_out=cameras
    )

    # 2. Two shot MS
    add_two_shot_smart(
        actor_a_data, actor_b_data,
        offset_x=two_shot_x, offset_y=two_shot_y, z=1.55, target_z=1.45,
        arrangement=arrangement,
        name=f"CAM_{prefix}two_shot" if prefix else "CAM_2shot",
        cameras_out=cameras
    )

    # 3. MCU Pair (distance = 1.2m, lateral offset = 0.2m)
    add_mcu_pair_smart(
        actor_a_data, actor_b_data,
        distance_m=1.2, dirty_lateral=0.20, aim_drop=0.15,
        cameras_out=cameras
    )

    # 4. CU Pair (distance = 0.7m, aim drop = 0.08)
    add_cu_pair_smart(
        actor_a_data, actor_b_data,
        distance_m=0.7, aim_drop=0.08,
        cameras_out=cameras
    )

    # 5. OTS Pair
    add_ots_pair_smart(
        actor_a_data, actor_b_data,
        behind_m=0.45, lateral_m=0.40, aim_drop=0.10,
        cameras_out=cameras
    )

    # 6. Profile Pair (distance = 2.0m)
    add_profile_pair_smart(
        actor_a_data, actor_b_data,
        distance_m=2.0, lens_mm=50.0,
        cameras_out=cameras
    )

    # 7. Behind Pair (distance = 1.8m)
    add_behind_pair_smart(
        actor_a_data, actor_b_data,
        distance_m=1.8, lens_mm=35.0,
        cameras_out=cameras
    )

    # 8. Doorway Camera if either actor is at a doorway
    for act_data in [actor_a_data, actor_b_data]:
        z_name = act_data.get("zone", "")
        if z_name:
            z_lower = z_name.lower()
            if any(w in z_lower for w in ["door", "entry", "exit", "entrance"]):
                add_doorway_camera(z_name, prefix=prefix, cameras_out=cameras)
                break

    # Find all cameras created in this step (which don't have the prefix in their names yet)
    # We rename the camera objects in Blender, and update the metadata names in `cameras`
    if cameras is not None:
        for i in range(start_idx, len(cameras)):
            meta_entry = cameras[i]
            old_name = meta_entry["name"]

            # Skip if it already has the prefix (e.g. Master and Two-shot we passed the prefixed name directly)
            if prefix and not old_name.startswith(f"CAM_{prefix}"):
                if old_name.startswith("CAM_"):
                    new_name = f"CAM_{prefix}{old_name[4:]}"
                else:
                    new_name = f"CAM_{prefix}{old_name}"

                # Update the Blender object name
                cam_obj = bpy.data.objects.get(old_name)
                if cam_obj:
                    cam_obj.name = new_name

                # Update the metadata name
                meta_entry["name"] = new_name

    # Gather the camera objects to return
    if prefix:
        for obj in bpy.data.objects:
            if obj.type == 'CAMERA' and obj.name.startswith(f"CAM_{prefix}"):
                generated.append(obj)
    else:
        names = [entry["name"] for entry in cameras[start_idx:]] if cameras else []
        for name in names:
            obj = bpy.data.objects.get(name)
            if obj:
                generated.append(obj)

    return generated


def generate_coverage_for_solo(actor_data,
                               prefix: str = "",
                               cameras: list = None) -> list:
    """Generate standard 1P coverage from a single actor's data.
    Creates: establishing WS, frontal MCU, 3/4 MCU (left+right), profile.
    """
    import bpy
    eye = actor_data["eye"]
    f = actor_data["facing"]
    actor_id = actor_data["id"]
    posture = actor_data["posture"]

    # Perpendicular vectors (right side)
    r_x, r_y = f.y, -f.x

    generated = []

    # 1. Establishing WS (distance = 4.0m)
    ws_pos = (eye.x + f.x * 4.0, eye.y + f.y * 4.0, eye.z + 0.4)
    ws_target = (eye.x, eye.y, eye.z - 0.4)
    cam_ws = make_camera(
        f"CAM_{prefix}master" if prefix else "CAM_master",
        ws_pos, ws_target, lens_mm=28.0,
        shot_type="WS", use_for=USE_FOR["master"],
        hide=[], clean=False
    )
    generated.append(cam_ws)
    if cameras is not None:
        cameras.append(_meta(cam_ws, "WS", USE_FOR["master"], [], False))

    # 2. Frontal MCU (distance = 1.2m)
    mcu_pos = (eye.x + f.x * 1.2, eye.y + f.y * 1.2, eye.z)
    mcu_target = (eye.x, eye.y, eye.z - 0.15)
    cam_mcu = make_camera(
        f"CAM_{prefix}mcu_frontal" if prefix else "CAM_mcu_frontal",
        mcu_pos, mcu_target, lens_mm=50.0,
        shot_type="MCU", use_for=USE_FOR["monologue_frontal"],
        hide=[], clean=False
    )
    generated.append(cam_mcu)
    if cameras is not None:
        cameras.append(_meta(cam_mcu, "MCU", USE_FOR["monologue_frontal"], [], False))

    # 3. 3/4 MCU Left (distance = 1.2m, offset laterally left = -0.3m)
    mcu_l_pos = (mcu_pos[0] - r_x * 0.3, mcu_pos[1] - r_y * 0.3, mcu_pos[2])
    cam_mcu_l = make_camera(
        f"CAM_{prefix}mcu_3q_left" if prefix else "CAM_mcu_3q_left",
        mcu_l_pos, mcu_target, lens_mm=50.0,
        shot_type="MCU", use_for=USE_FOR["monologue_3q"],
        hide=[], clean=False
    )
    generated.append(cam_mcu_l)
    if cameras is not None:
        cameras.append(_meta(cam_mcu_l, "MCU", USE_FOR["monologue_3q"], [], False))

    # 4. 3/4 MCU Right (distance = 1.2m, offset laterally right = 0.3m)
    mcu_r_pos = (mcu_pos[0] + r_x * 0.3, mcu_pos[1] + r_y * 0.3, mcu_pos[2])
    cam_mcu_r = make_camera(
        f"CAM_{prefix}mcu_3q_right" if prefix else "CAM_mcu_3q_right",
        mcu_r_pos, mcu_target, lens_mm=50.0,
        shot_type="MCU", use_for=USE_FOR["monologue_3q"],
        hide=[], clean=False
    )
    generated.append(cam_mcu_r)
    if cameras is not None:
        cameras.append(_meta(cam_mcu_r, "MCU", USE_FOR["monologue_3q"], [], False))

    # 5. Profile Right (distance = 2.0m)
    prof_pos = (eye.x + r_x * 2.0, eye.y + r_y * 2.0, eye.z)
    cam_prof = make_camera(
        f"CAM_{prefix}profile" if prefix else "CAM_profile",
        prof_pos, _vec3(eye), lens_mm=50.0,
        shot_type="MS", use_for=USE_FOR["profile"],
        hide=[], clean=False
    )
    generated.append(cam_prof)
    if cameras is not None:
        cameras.append(_meta(cam_prof, "MS", USE_FOR["profile"], [], False))

    # 6. Behind (distance = 1.8m)
    behind_pos = (eye.x - f.x * 1.8, eye.y - f.y * 1.8, eye.z + 0.20)
    behind_tgt = (eye.x + f.x * 2.0, eye.y + f.y * 2.0, eye.z - 0.40)
    cam_behind = make_camera(
        f"CAM_{prefix}behind" if prefix else "CAM_behind",
        behind_pos, behind_tgt, lens_mm=35.0,
        shot_type="MS", use_for=USE_FOR["profile"] + ["behind", "action_focus"],
        hide=[], clean=False
    )
    generated.append(cam_behind)
    if cameras is not None:
        cameras.append(_meta(cam_behind, "MS", USE_FOR["profile"] + ["behind", "action_focus"], [], False))

    # 7. Doorway Camera if actor is at a doorway
    z_name = actor_data.get("zone", "")
    if z_name:
        z_lower = z_name.lower()
        if any(w in z_lower for w in ["door", "entry", "exit", "entrance"]):
            cam_doorway = add_doorway_camera(z_name, prefix=prefix, cameras_out=cameras)
            if cam_doorway:
                generated.append(cam_doorway)

    return generated

