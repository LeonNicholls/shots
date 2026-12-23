"""
archetypes/bathroom_mirror_psychological.py
============================================

A character (or two) in front of a bathroom vanity mirror. The
camera captures the physical body and the reflected face
simultaneously, or isolates one or the other for dramatic emphasis.
The mirror is a physical manifestation of duality — staring into
it forces self-confrontation; refusing to look signals guilt or
avoidance.

Layout (top-down, +Y north — vanity and mirror on north wall):

       NORTH WALL (+Y, y=+1.25)
   ┌──────┬──────────────┬──────┐
   │      │   [MIRROR]   │      │   ← mirror on wall, z=1.10..1.90
   │      └──────────────┘      │
   │   ┌────────────────────┐   │
   │   │      VANITY        │   ← counter, top z=0.85, depth 0.50
   │   └────────────────────┘   │     (y=+0.75 to +1.25)
   │                            │
   │           [A]              │   ← y=+0.65 (10cm back from
   │            ↑ faces +Y      │     vanity edge)
   │                            │
   │          [B]?              │   ← optional, y=+0.05
   │           ↑ faces +Y       │     (0.60m behind A)
   │                            │
   └────────────────────────────┘
              SOUTH WALL (-Y)

ACTOR_A stands 10cm back from the vanity edge, facing the mirror
(+Y). Distance to mirror surface (y=+1.24): 0.59m — close enough
to clearly see one's reflection, far enough that hands rest on
the vanity counter naturally.

ACTOR_B (optional) stands 0.60m behind A, also facing +Y. The
two-person variant — confidant, lover, antagonist watching A or
addressing A through the mirror. Both visible in mirror at render
time; physical bodies appear in profile or rear when shot from
appropriate angles.

Coverage philosophy:
    - WIDE master from behind — A's back in foreground, mirror
      filling middle ground, the reflection (rendered by Veo)
      establishing geography
    - MCU MIRROR-CLEAN — tight on the mirror surface, camera
      slightly off-axis to dodge the camera-reflection trap
      (the signature physical-production gotcha). Veo renders
      A's face filling the mirror at video-gen time
    - CU MIRROR-DIRTY — over A's shoulder at the mirror; A's
      back-of-head fills foreground, the reflection beyond
    - PROFILE REAL — from the west, lateral. Captures A's
      physical profile; the mirror is perpendicular to camera
      view (a thin vertical band at frame edge) and reads as
      "we are seeing the body, not the reflection"
    - IMPOSSIBLE FRONTAL — camera AT the mirror plane, looking
      back at A's face. The signature trick shot. In physical
      production this requires twin actors, painted-out mirrors,
      or stitched plates (Contact, Terminator 2, Force Majeure).
      In our digital reference, it's just a coordinate

DESIGN NOTES:
    - The mirror is a slightly blue-tinted plane mounted on the
      north wall. Veo handles the reflection rendering; the
      reference frame just needs the geometry to be unambiguous.
    - Cameras looking at the mirror are placed slightly off-axis
      (small lateral offset) to avoid the "selfie" perpendicular
      angle. This matches physical-production convention and
      gives Veo the right cinematographic cue.
    - Lighting is hand-placed: a warm vanity light directly
      above the mirror (the practical motivated source) plus a
      dim cool ambient fill. The catalog stipulates "background
      falls into shadow" — we approximate with low ambient.
    - 1 required actor + 1 optional. The two-person variant
      enables the "addressing each other through the mirror"
      and "watching from behind" beats common in psychological
      cinema. min_actors=1, num_actors=2.
"""

import math

from archetype_helpers import (
    append_asset, make_proxy,
    build_room_shell, make_box, make_mat,
    make_area_light, lighting_preset_meta,
    snap_world,
    stand_actor,
    set_skip_environment, is_environment_skipped,
)
from ._camera_kit import (
    add_master, USE_FOR, make_camera,
)


META = {
    "archetype_id": "bathroom_mirror_psychological",
    "version":      "1.0.0",
    "description":  "One or two characters at a bathroom vanity "
                    "mirror, where physical body and reflected face "
                    "share the frame. The mirror as physical "
                    "manifestation of duality. Suited for "
                    "introspection, fractured-identity, post-act "
                    "guilt, masking-of-intentions, or any beat "
                    "where the dramatic question is the character's "
                    "relationship with the self.",
    "num_actors":   2,
    "min_actors":   1,
    "lighting_preset": "warm_practical",
    "room_size_m":  [3.0, 2.5, 2.4],
}




# Blocking pattern — describes actor arrangement independently of environment.
BLOCKING_PATTERN = {
    "pattern_id": "face_to_face_standing_2p",
    "num_actors": 2,
    "arrangement": "face_to_face",
    "zone_requirements": [
        {
            "slot_id": "ACTOR_A",
            "posture": "standing",
            "zone_tags": ["single_standing", "at_mirror"],
            "face_target": "",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "standing",
            "zone_tags": ["single_standing", "at_mirror"],
            "face_target": "",
        },
    ],
    "hero_prop_surfaces": [],
}

# --- Bathroom geometry ---
ROOM_W = 3.0
ROOM_D = 2.5
ROOM_H = 2.4

# Vanity (against north wall)
VANITY_W = 1.40
VANITY_D = 0.50
VANITY_H = 0.85
VANITY_Y_CENTER = +ROOM_D / 2 - VANITY_D / 2    # 1.0
VANITY_Z_CENTER = VANITY_H / 2                  # 0.425

# Mirror (mounted on north wall, above vanity)
MIRROR_W = 0.80
MIRROR_H = 0.80
MIRROR_T = 0.02
MIRROR_Z_CENTER = 1.50    # spans z=1.10 to z=1.90
MIRROR_Y = +ROOM_D / 2 - MIRROR_T / 2 - 0.01    # ~1.23 (just inside wall)

# Actor positions
ACTOR_A_POS = (0.0, +0.65, 0)      # 10cm back from vanity front edge
ACTOR_B_POS = (0.0, +0.05, 0)      # 0.60m behind A

MIRROR_FACE_TARGET = (0, MIRROR_Y, MIRROR_Z_CENTER)


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Bathroom shell
    build_room_shell(rw, rd, rh,
                     floor_color=(0.78, 0.76, 0.72, 1.0),    # tile
                     wall_color=(0.82, 0.80, 0.76, 1.0),     # off-white
                     ceiling_color=(0.92, 0.92, 0.92, 1.0))

    # 2. Vanity counter — single block, no basin cutout. Veo can
    # interpret a flat vanity surface; the basin is a render-time
    # detail that doesn't affect blocking.
    vanity_mat = make_mat("mat_vanity", (0.45, 0.42, 0.38, 1.0),
                          roughness=0.55)
    make_box("VanityCounter",
             (VANITY_W, VANITY_D, VANITY_H),
             (0, VANITY_Y_CENTER, VANITY_Z_CENTER),
             vanity_mat)

    # 3. Mirror — slightly blue-tinted reflective-feeling plane
    # mounted on the north wall above the vanity. Veo handles the
    # actual reflection at video-gen time; our reference just needs
    # the unambiguous mirror-shape signal.
    mirror_mat = make_mat("mat_mirror",
                          (0.62, 0.68, 0.78, 1.0),
                          roughness=0.05)
    make_box("Mirror",
             (MIRROR_W, MIRROR_T, MIRROR_H),
             (0, MIRROR_Y, MIRROR_Z_CENTER),
             mirror_mat)

    # Optional thin frame around the mirror for visual anchor
    frame_mat = make_mat("mat_mirror_frame",
                         (0.30, 0.28, 0.26, 1.0),
                         roughness=0.40)
    FRAME_T = 0.04
    # Top frame
    make_box("MirrorFrameTop",
             (MIRROR_W + 2 * FRAME_T, FRAME_T, FRAME_T),
             (0, MIRROR_Y, MIRROR_Z_CENTER + MIRROR_H / 2 + FRAME_T / 2),
             frame_mat)
    # Bottom frame
    make_box("MirrorFrameBottom",
             (MIRROR_W + 2 * FRAME_T, FRAME_T, FRAME_T),
             (0, MIRROR_Y, MIRROR_Z_CENTER - MIRROR_H / 2 - FRAME_T / 2),
             frame_mat)
    # Left and right frame
    for sx, side in [(-1, "Left"), (+1, "Right")]:
        make_box(f"MirrorFrame{side}",
                 (FRAME_T, FRAME_T, MIRROR_H),
                 (sx * (MIRROR_W / 2 + FRAME_T / 2), MIRROR_Y, MIRROR_Z_CENTER),
                 frame_mat)

    # 4. Lighting — hand-placed for the bathroom register.
    # Warm vanity light directly above the mirror (the practical
    # motivated source for this archetype) + dim cool ambient fill
    # from ceiling for the surrounding room (catalog: "background
    # falls into shadow")
    make_area_light(
        "VanityLight",
        location=(0, VANITY_Y_CENTER + 0.20, ROOM_H - 0.15),
        target=(0, ACTOR_A_POS[1], 1.50),
        energy=140.0, size=0.80,
        color=(1.00, 0.86, 0.72))    # 2900K warm
    make_area_light(
        "AmbientFill",
        location=(0, -0.50, ROOM_H - 0.10),
        target=(0, 0, 1.0),
        energy=20.0, size=1.20,
        color=(0.95, 0.97, 1.00))    # cool low ambient

    lighting = lighting_preset_meta(META["lighting_preset"])

    # 5. Fixed props log
    fixed = [
        {"id": "VanityCounter",     "asset_id": "_inline_box",
         "location": [0, VANITY_Y_CENTER, VANITY_Z_CENTER]},
        {"id": "Mirror",            "asset_id": "_inline_box",
         "location": [0, MIRROR_Y, MIRROR_Z_CENTER]},
        {"id": "MirrorFrameTop",    "asset_id": "_inline_box",
         "location": [0, MIRROR_Y, MIRROR_Z_CENTER + MIRROR_H / 2 + FRAME_T / 2]},
        {"id": "MirrorFrameBottom", "asset_id": "_inline_box",
         "location": [0, MIRROR_Y, MIRROR_Z_CENTER - MIRROR_H / 2 - FRAME_T / 2]},
        {"id": "MirrorFrameLeft",   "asset_id": "_inline_box",
         "location": [-(MIRROR_W / 2 + FRAME_T / 2), MIRROR_Y, MIRROR_Z_CENTER]},
        {"id": "MirrorFrameRight",  "asset_id": "_inline_box",
         "location": [+(MIRROR_W / 2 + FRAME_T / 2), MIRROR_Y, MIRROR_Z_CENTER]},
    ]

    # 6. Actors
    actors     = []
    actor_data = {}

    # ACTOR_A — at the vanity, facing the mirror
    actor_a = append_asset(props_lib, "character_standing",
                           "ACTOR_A", ACTOR_A_POS)
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.85),
                             (ACTOR_A_POS[0], ACTOR_A_POS[1], 0.93))
    a_data = stand_actor(
        actor_a,
        location=ACTOR_A_POS,
        face_target=MIRROR_FACE_TARGET,
        posture="standing")
    actor_data["ACTOR_A"] = a_data
    actors.append({
        "id": "ACTOR_A", "asset_id": "character_standing",
        "default_position": "at_vanity",
        "role_hint": "self_confronting",
        "required": True, "posture": "standing",
    })

    # ACTOR_B — optional, behind A, facing the mirror (or A)
    actor_b = append_asset(props_lib, "character_standing",
                           "ACTOR_B", ACTOR_B_POS)
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.85),
                             (ACTOR_B_POS[0], ACTOR_B_POS[1], 0.93))
    b_data = stand_actor(
        actor_b,
        location=ACTOR_B_POS,
        face_target=MIRROR_FACE_TARGET,
        posture="standing")
    actor_data["ACTOR_B"] = b_data
    actors.append({
        "id": "ACTOR_B", "asset_id": "character_standing",
        "default_position": "behind_a",
        "role_hint": "watcher",
        "required": False, "posture": "standing",
    })

    # 7. No hero prop
    hero_props = []

    # 8. Cameras
    cameras = []

    a_eye = a_data["eye"]

    # --- CAM_master_reflection: wide from behind both actors,
    # eye level. A's back fills foreground, vanity + mirror visible
    # in middle ground. The reflection (rendered by Veo) lives in
    # the upper-middle of the frame.
    #
    # Camera at (0, -0.80, 1.65). Target at (0, MIRROR_Y, 1.40)
    # so aim is slightly downward, mirror at upper portion of
    # frame, vanity at middle. Distance ~2.05m. 35mm vertical
    # 1.18m, horizontal 2.10m — captures actor body + mirror
    # frame.
    cam_master = make_camera(
        "CAM_master_reflection",
        location=(0, -0.80, 1.65),
        target=(0, MIRROR_Y, 1.40),
        lens_mm=35.0, shot_type="WS",
        use_for=USE_FOR["master"] + ["mirror_geometry",
                                     "reflection_visible"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_master.name, "type": "WS",
                    "use_for": list(USE_FOR["master"]) +
                               ["mirror_geometry",
                                "reflection_visible"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_master.data.lens})

    # --- CAM_mcu_mirror_clean: tight on the mirror surface, camera
    # well off-axis (eastward by 0.50m) for two reasons:
    #
    #   1) Clear A's body. With the camera at A's row depth
    #      (y=+0.40) and looking at the mirror, the line of sight
    #      crosses A's body plane (y=+0.65) at:
    #        x_at_body = x_cam + 0.301·(x_target − x_cam)
    #      A's torso edge is at x≈+0.18 and the right arm hangs at
    #      x≈+0.23, so the line must clear ~+0.30 at A's depth.
    #      With x_cam=+0.50, x_target=+0.10:
    #        x_at_body = +0.50 + 0.301·(-0.40) = +0.380 ✓
    #      (An earlier attempt at x_cam=+0.30 produced x_at_body
    #      = +0.18 — exactly on the torso/arm boundary, which is
    #      what made A's right arm occlude the mirror.)
    #
    #   2) Avoid the camera-reflection trap. The camera's reflection
    #      lands on the mirror plane at the same x as the camera —
    #      so x=+0.50, outside the mirror's x range [-0.40, +0.40].
    #      Camera does NOT reflect into frame.
    #
    # Camera (+0.50, +0.40, 1.55), target (+0.10, +1.23, +1.65).
    # Distance ~0.93m. 50mm vertical 0.376m. A's face reflection
    # (Veo renders it at video time) appears at mirror surface
    # position ~(+0.19, +1.23, +1.70) — slightly right of frame
    # center, near top of frame. Cinematic off-center placement.
    cam_mcu_mirror = make_camera(
        "CAM_mcu_mirror_clean",
        location=(+0.50, +0.40, 1.55),
        target=(+0.10, +1.23, +1.65),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["mirror_only",
                                        "reflection_visible",
                                        "off_axis_to_avoid_camera_reflection"],
        hide=[], clean=True,
    )
    cameras.append({"name": cam_mcu_mirror.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["mirror_only", "reflection_visible",
                                "off_axis_to_avoid_camera_reflection"],
                    "hide": [], "clean": True,
                    "lens_mm": cam_mcu_mirror.data.lens})

    # --- CAM_cu_mirror_dirty: over A's right shoulder at the
    # mirror. A's back-of-head and shoulder fill the foreground
    # left; the reflection (rendered by Veo) sits in the middle
    # of frame.
    #
    # A faces +Y (yaw=0); A's right shoulder is at world
    # x=+0.21, y=A.y, z=1.53. Camera placed ~0.20m behind that
    # shoulder (-Y side) and slightly elevated.
    cam_cu_dirty = make_camera(
        "CAM_cu_mirror_dirty",
        location=(+0.30, +0.30, 1.75),
        target=(-0.10, MIRROR_Y, 1.55),
        lens_mm=50.0, shot_type="CU",
        use_for=USE_FOR["ots"] + ["mirror_with_body_foreground",
                                  "reflection_visible"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_cu_dirty.name, "type": "CU",
                    "use_for": list(USE_FOR["ots"]) +
                               ["mirror_with_body_foreground",
                                "reflection_visible"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_cu_dirty.data.lens})

    # --- CAM_profile_real: from the west wall, lateral profile.
    # Captures A's physical profile; the mirror is perpendicular
    # to camera (visible only as a thin vertical edge at frame
    # right). The shot reads as "we are seeing the body, not
    # the reflection" — grounding the scene in physical reality
    # before / after a mirror sequence.
    #
    # Camera at (-1.20, +0.65, 1.65) — west wall area, A's row,
    # eye level. Target at (+0.10, +0.65, 1.55) — slightly east
    # of A's centerline (so we see A's far profile rather than
    # near-cheek). Distance ~1.30m. 50mm vertical 0.53m.
    cam_profile = make_camera(
        "CAM_profile_real",
        location=(-1.20, +0.65, 1.65),
        target=(+0.10, +0.65, 1.55),
        lens_mm=50.0, shot_type="MCU",
        use_for=["profile", "physical_reality",
                 "mirror_excluded"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_profile.name, "type": "MCU",
                    "use_for": ["profile", "physical_reality",
                                "mirror_excluded"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_profile.data.lens})

    # --- CAM_impossible_frontal: camera AT the mirror plane,
    # looking back at A's face. The signature trick shot — in
    # physical production this requires twin actors, painted-out
    # mirrors, or stitched plates (Contact, Terminator 2, Force
    # Majeure). Trivial in our digital reference.
    #
    # Camera at (0, MIRROR_Y - 0.05, 1.65) — just south of mirror
    # surface, eye level. Target at A's eye position. Distance
    # ~0.55m. 35mm vertical 0.32m — tight CU on A's face. Veo
    # renders this as "the reflection looks back at the audience."
    cam_impossible = make_camera(
        "CAM_impossible_frontal",
        location=(0, MIRROR_Y - 0.05, 1.65),
        target=(a_eye.x, a_eye.y, a_eye.z - 0.05),
        lens_mm=35.0, shot_type="CU",
        use_for=["impossible_frontal", "signature_shot",
                 "reflection_pov"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_impossible.name, "type": "CU",
                    "use_for": ["impossible_frontal",
                                "signature_shot",
                                "reflection_pov"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_impossible.data.lens})


    set_skip_environment(False)
    # Clean up the environment flag

    return {
        "archetype_id": META["archetype_id"],
        "version":      META["version"],
        "description":  META["description"],
        "room": {"size_m": META["room_size_m"]},
        "slots": {
            "actors":      actors,
            "hero_props":  hero_props,
            "fixed_props": fixed,
        },
        "cameras":  cameras,
        "lighting": lighting,
        "blocking_pattern": BLOCKING_PATTERN,
    }
