"""
archetypes/crowd_protagonist.py
================================

A single dramatic protagonist embedded in a crowd of anonymous bodies —
the visual signature of "the one among many." Universal across protest,
plaza, station-concourse, religious-gathering, market, parade, or any
moment where a specific identified person is surrounded by indistinct
others.

Layout (top-down, +Y north — protagonist at origin facing south):

                  ┌────────────────────────────────────┐
                  │                                    │
                  │       [08]              [05]       │   ← outer ring
                  │       NW                NE         │     (~1.5m radius)
                  │                                    │
                  │                                    │
                  │              [01]                  │   ← inner ring
                  │              N                     │     (~0.7m radius)
                  │                                    │
                  │   [04]      [P]      [02]          │   ← protagonist
                  │   W       (origin)   E             │     at center
                  │                                    │
                  │              [03]                  │
                  │              S                     │
                  │                                    │
                  │                                    │
                  │       [07]              [06]       │
                  │       SW                SE         │
                  │                                    │
                  └────────────────────────────────────┘
                                   ▼ camera south
                              (master shot)

The crowd is arranged in TWO CONCENTRIC RINGS:
    - Inner (radius ~0.7m): 4 bodies at compass cardinals N/E/S/W.
      These are the "immediate physical presence" — close enough that
      a tight lens still captures them as foreground/edge bodies, and
      they appear as full figures in any wide.
    - Outer (radius ~1.5m): 4 bodies at compass intercardinals
      NE/SE/SW/NW. These give depth, fill out the wide master, and
      provide foreground OTS opportunities through their shoulders.

Each crowd member has a hand-tuned yaw — NOT all facing the protagonist
(that reads cult-like), NOT all facing random-different directions
(that reads chaotic). About 1/3 face the protagonist, the rest face
varied directions consistent with "people moving through the space."

ACTOR_PROTAGONIST is required. CROWD_01..04 (inner ring) are required —
without those four, the protagonist doesn't read as "in a crowd"; they
read as "alone with some background figures." CROWD_05..08 (outer ring)
are optional density — present in any reasonable crowd shot but
omittable for tighter MCU-only coverage.

Coverage philosophy:
    - WIDE establishing — protagonist + immediate crowd legible
    - TIGHT on protagonist — long lens, crowd compressed/blurred
    - CAM_cu_protagonist_clean: Close-Up of protagonist
    - HIGH ANGLE — protagonist as one figure among many (the
      "Where's Waldo" framing — strong "isolated by crowd" read)
    - OTS THROUGH CROWD — voyeur angle past a foreground crowd
      member's shoulder. Different from a dialogue OTS — the
      foreground actor isn't a participant, just visual cover.
    - PROTAGONIST POV — what they see when surveying the crowd
    - LOW SILHOUETTE — protagonist towering against crowd torsos
      (low angle, eye-level on crowd shoulders)

Environment is OUTDOORS — open ground plane, no walls, natural-daylight
lighting preset. The "crowd" geometry doesn't depend on a specific
location (plaza, street, field); the writer/director assigns the
context downstream. For an INDOOR variant (lecture hall, courtroom
gallery, parliament), use the dedicated archetype instead.

DESIGN NOTES (Tier 3):
    - 9 actors at v1 maximum. Veo's crowd-fill behavior can extend the
      visible crowd density beyond the 8 we instantiate, so 8 explicit
      bodies is enough to anchor the reference frame. If a future scene
      genuinely needs 20+ identified crowd members, that's a different
      archetype (`crowd_dense`).
    - Protagonist faces SOUTH by default (toward the master camera).
      For "protagonist confronts crowd" beats where we should see their
      back, the writer can override face_target to flip the staging.
    - No environmental dressing (trees, posts, vehicles). The crowd IS
      the dramatic content; visual anchor in cinema comes from the
      faces, not the architecture. (Compare `monologue_solo_outdoor`
      which DOES use trees and posts because the crowd of 8 isn't
      there to anchor depth.)
"""

import math

from archetype_helpers import (
    append_asset, make_proxy, make_plane, make_mat,
    apply_lighting_preset, snap_world,
    stand_actor,
    set_skip_environment, is_environment_skipped,
)
from ._camera_kit import (
    add_master, USE_FOR, make_camera,
)


META = {
    "archetype_id": "crowd_protagonist",
    "version":      "1.0.0",
    "description":  "Single protagonist embedded in a crowd of "
                    "anonymous bodies. The 'one among many' geometry. "
                    "Suited for protest scenes, plaza/street crowds, "
                    "station concourses, marketplaces, rallies, "
                    "religious gatherings — any beat where the "
                    "dramatic question is the protagonist's "
                    "individuation against an indistinct mass.",
    "num_actors":   9,    # 1 protagonist + 8 crowd
    "min_actors":   5,    # protagonist + inner ring of 4
    "lighting_preset": "natural_daylight",
    "room_size_m":  [10.0, 10.0, 4.0],
}




# Blocking pattern — describes actor arrangement independently of environment.
BLOCKING_PATTERN = {
    "pattern_id": "face_to_face_standing_9p",
    "num_actors": 9,
    "arrangement": "face_to_face",
    "zone_requirements": [
        {
            "slot_id": "ACTOR_PROTAGONIST",
            "posture": "standing",
            "zone_tags": ["single_standing"],
            "face_target": "",
        },
    ],
    "hero_prop_surfaces": [],
}

# --- Geometry constants ---
# Crowd ring radii (with hand-applied jitter so positions don't read as
# perfectly geometric)
INNER_R = 0.72
OUTER_R = 1.48

# Inner ring positions (cardinal compass) — slight ±5cm jitter
INNER_POSITIONS = {
    1: (+0.04, +INNER_R - 0.02),    # N — protagonist's back
    2: (+INNER_R + 0.02, +0.06),    # E
    3: (-0.05, -INNER_R - 0.04),    # S — between camera and protagonist
    4: (-INNER_R - 0.03, -0.04),    # W
}

# Outer ring positions (intercardinal) — slight ±10cm jitter
OUTER_POSITIONS = {
    5: (+OUTER_R * 0.71 + 0.05, +OUTER_R * 0.71 - 0.04),    # NE
    6: (+OUTER_R * 0.71 - 0.06, -OUTER_R * 0.71 + 0.03),    # SE
    7: (-OUTER_R * 0.71 - 0.04, -OUTER_R * 0.71 - 0.05),    # SW
    8: (-OUTER_R * 0.71 + 0.07, +OUTER_R * 0.71 + 0.04),    # NW
}

# Crowd member yaws — hand-tuned for natural-feeling variety.
# About 1/3 face the protagonist, the rest face varied directions
# consistent with "people moving through the space." Yaw values are in
# Blender's convention: 0° = facing +Y (north), CCW positive when
# looking down the Z axis.
CROWD_YAWS = {
    1: 175,    # N member, facing south — looking at protagonist's back
    2: 250,    # E member, facing south-southwest — passing through
    3:  20,    # S member, facing N-NE — facing away from camera, NOT at protagonist
    4:  85,    # W member, facing east — toward protagonist, oblique
    5: 200,    # NE member, facing south-southwest
    6: 310,    # SE member, facing northwest — TOWARD protagonist (used for OTS)
    7:   5,    # SW member, facing north — walking past protagonist
    8: 165,    # NW member, facing south-southeast
}

# Protagonist defaults
PROTAGONIST_POS = (0.0, 0.0, 0.0)
PROTAGONIST_FACE_TARGET = (0.0, -3.0, 1.65)    # faces south (toward master cam)


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Outdoor "room" — ground plane only, no walls/ceiling. Sky is
    # implied by the natural_daylight preset (sun + sky + bounce).
    ground_mat = make_mat("mat_ground", (0.45, 0.43, 0.38, 1.0))
    make_plane("Ground",
               (rw * 1.5, rd * 1.5),
               (0, 0, 0), (0, 0, 0),
               ground_mat)

    # 2. Lighting
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 3. No fixed props — crowd geometry IS the dramatic content
    fixed = []

    # 4. Actors
    actors     = []
    actor_data = {}

    # --- ACTOR_PROTAGONIST: standing at origin, facing south.
    actor_protagonist = append_asset(props_lib, "character_standing",
                                     "ACTOR_PROTAGONIST",
                                     PROTAGONIST_POS)
    if actor_protagonist is None:
        actor_protagonist = make_proxy("ACTOR_PROTAGONIST",
                                       (0.5, 0.5, 1.85),
                                       (PROTAGONIST_POS[0],
                                        PROTAGONIST_POS[1], 0.93))
    protagonist_data = stand_actor(
        actor_protagonist,
        location=PROTAGONIST_POS,
        face_target=PROTAGONIST_FACE_TARGET,
        posture="standing")
    actor_data["ACTOR_PROTAGONIST"] = protagonist_data
    actors.append({
        "id": "ACTOR_PROTAGONIST",
        "asset_id": "character_standing",
        "default_position": "crowd_center",
        "role_hint": "protagonist",
        "required": True,
        "posture": "standing",
    })

    # --- Inner ring crowd (1..4) — REQUIRED. These are the bodies
    # immediately around the protagonist; without them, the
    # protagonist reads as "alone with bystanders," not "in a crowd."
    for n, (cx, cy) in INNER_POSITIONS.items():
        actor_id = f"ACTOR_CROWD_{n:02d}"
        actor = append_asset(props_lib, "character_standing", actor_id,
                             (cx, cy, 0))
        if actor is None:
            actor = make_proxy(actor_id, (0.5, 0.5, 1.85),
                               (cx, cy, 0.93))
        # We use stand_actor with location to get the proper world
        # eye/head/hand snaps for camera math, then override the yaw
        # explicitly (face_target is awkward when the desired facing
        # direction isn't a specific point but a compass bearing).
        cdata = stand_actor(actor,
                            location=(cx, cy, 0),
                            face_target=None,
                            posture="standing")
        # Apply explicit yaw
        yaw_rad = math.radians(CROWD_YAWS[n])
        if hasattr(actor, "rotation_euler"):
            actor.rotation_euler = (0, 0, yaw_rad)
        elif isinstance(actor, dict):
            actor["yaw_deg"] = CROWD_YAWS[n]
        actor_data[actor_id] = cdata

        actors.append({
            "id": actor_id,
            "asset_id": "character_standing",
            "default_position": f"crowd_inner_{n:02d}",
            "role_hint": "crowd_member",
            "required": True,
            "posture": "standing",
            "yaw_deg": CROWD_YAWS[n],
        })

    # --- Outer ring crowd (5..8) — OPTIONAL. Density layer; provides
    # OTS foregrounds and depth for high-angle / wide framings.
    for n, (cx, cy) in OUTER_POSITIONS.items():
        actor_id = f"ACTOR_CROWD_{n:02d}"
        actor = append_asset(props_lib, "character_standing", actor_id,
                             (cx, cy, 0))
        if actor is None:
            actor = make_proxy(actor_id, (0.5, 0.5, 1.85),
                               (cx, cy, 0.93))
        cdata = stand_actor(actor,
                            location=(cx, cy, 0),
                            face_target=None,
                            posture="standing")
        yaw_rad = math.radians(CROWD_YAWS[n])
        if hasattr(actor, "rotation_euler"):
            actor.rotation_euler = (0, 0, yaw_rad)
        elif isinstance(actor, dict):
            actor["yaw_deg"] = CROWD_YAWS[n]
        actor_data[actor_id] = cdata

        actors.append({
            "id": actor_id,
            "asset_id": "character_standing",
            "default_position": f"crowd_outer_{n:02d}",
            "role_hint": "crowd_member",
            "required": False,
            "posture": "standing",
            "yaw_deg": CROWD_YAWS[n],
        })

    # 5. No hero prop
    hero_props = []

    # 6. Cameras
    cameras = []

    p_eye = protagonist_data["eye"]    # protagonist eye in world

    # --- CAM_master: wide establishing. South of protagonist, slightly
    # above eye-level (1.75m for a slight "looking down at the scene"
    # feel rather than dead-eye-level). 35mm captures protagonist +
    # immediate crowd including some outer-ring bodies.
    #
    # Distance from (0, -3.5) to protagonist eye (~0, 0, 1.65) ≈ 3.5m.
    # 35mm: vertical = 3.5 × 20.25/35 = 2.03m. Horizontal = 3.5 × 36/35
    # = 3.6m. Frame contents: protagonist head-to-foot, inner-ring
    # crowd at frame edges, outer-ring partially clipped.
    add_master("CAM_master",
               location=(0, -3.5, 1.75),
               target=(p_eye.x, p_eye.y, p_eye.z - 0.10),
               lens_mm=35.0,
               cameras_out=cameras)

    # --- CAM_protagonist_single: 85mm long-lens isolation. Crowd
    # remains visible (clean=False) but lens compression and shallow
    # depth-of-field (in render) push them into a soft background mass.
    # The dramatic read is "individual against blur of others."
    #
    # Distance from (0, -4.5) to protagonist eye ≈ 4.5m. 85mm:
    # vertical = 4.5 × 20.25/85 = 1.07m. MCU framing with eye in upper
    # third (aim drop 0.10).
    cam_p_single = make_camera(
        "CAM_protagonist_single",
        location=(0, -4.5, 1.70),
        target=(p_eye.x, p_eye.y, p_eye.z - 0.10),
        lens_mm=85.0, shot_type="MCU",
        use_for=USE_FOR["mcu_dirty"] + ["isolation_in_crowd",
                                        "protagonist_focus"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_p_single.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_dirty"]) +
                               ["isolation_in_crowd",
                                "protagonist_focus"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_p_single.data.lens})

    # --- CAM_high_angle_wide: from above and slightly south. Shows
    # the geometry of crowd around protagonist as a top-down-ish
    # composition. The "Where's Waldo" framing — protagonist visible
    # as one figure in a constellation.
    #
    # Position (0, -2.0, 4.5) — 4.5m above ground, 2m south of origin.
    # Aiming at (0, 0, 0.5) — looks down toward floor plane near
    # protagonist's feet, so the camera's view is pitched ~65° below
    # horizontal. 24mm wide includes all 8 crowd + protagonist.
    cam_high_wide = make_camera(
        "CAM_high_angle_wide",
        location=(0, -2.0, 4.5),
        target=(0, 0, 0.5),
        lens_mm=24.0, shot_type="WS",
        use_for=["high_angle", "establishing", "block_geometry",
                 "isolation_in_crowd"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_high_wide.name, "type": "WS",
                    "use_for": ["high_angle", "establishing",
                                "block_geometry",
                                "isolation_in_crowd"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_high_wide.data.lens})

    # --- CAM_ots_through_crowd: voyeur angle through CROWD_06's
    # shoulder at the protagonist. CROWD_06 (SE of protagonist, faces
    # NW = roughly toward protagonist) provides foreground cover.
    #
    # CROWD_06 at (~+0.99, -1.02). Camera placed BEHIND CROWD_06
    # (opposite of facing) so CROWD_06's shoulder is in foreground.
    # Behind-direction for yaw=310° (facing direction NW = (-0.766,
    # +0.643)) → behind = (+0.766, -0.643). Camera offset 0.50m in
    # behind-direction puts it at (~+1.37, -1.34). Lateral offset
    # perpendicular (+0.20m to right) = (+0.643, +0.766) × 0.20 =
    # (+0.13, +0.15) → final camera (~+1.50, -1.19).
    c6_pos = OUTER_POSITIONS[6]
    c6_yaw_rad = math.radians(CROWD_YAWS[6])
    c6_fwd_x  = -math.sin(c6_yaw_rad)
    c6_fwd_y  =  math.cos(c6_yaw_rad)
    c6_back_x = -c6_fwd_x
    c6_back_y = -c6_fwd_y
    # Lateral perpendicular (CCW 90°): (-fwd_y, +fwd_x)
    c6_lat_x = -c6_fwd_y
    c6_lat_y = +c6_fwd_x
    cam_ots_pos = (c6_pos[0] + c6_back_x * 0.55 + c6_lat_x * 0.18,
                   c6_pos[1] + c6_back_y * 0.55 + c6_lat_y * 0.18,
                   1.55)
    cam_ots = make_camera(
        "CAM_ots_through_crowd",
        location=cam_ots_pos,
        target=(p_eye.x, p_eye.y, p_eye.z - 0.05),
        lens_mm=70.0, shot_type="MCU",
        use_for=USE_FOR["ots"] + ["voyeur", "crowd_perspective"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_ots.name, "type": "MCU",
                    "use_for": list(USE_FOR["ots"]) +
                               ["voyeur", "crowd_perspective"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_ots.data.lens})

    # --- CAM_protagonist_pov: from just behind protagonist's head
    # (slight +Y offset since protagonist faces -Y), looking out into
    # the crowd. Captures CROWD_03 (immediately south) plus outer-ring
    # CROWD_06 / CROWD_07. The "what the protagonist sees" angle.
    #
    # Camera at (0, +0.15, p_eye.z + 0.05). Target south at
    # (0, -3.0, p_eye.z - 0.10). Lens 50mm — natural human-eye
    # equivalent. Vertical extent at distance 3.15m: 3.15 × 20.25/50 =
    # 1.28m. Frame contains crowd member heads/torsos centered on
    # CROWD_03's position.
    cam_pov = make_camera(
        "CAM_protagonist_pov",
        location=(0, +0.15, p_eye.z + 0.05),
        target=(0, -3.0, p_eye.z - 0.10),
        lens_mm=50.0, shot_type="MS",
        use_for=USE_FOR["pov"] + ["protagonist_pov", "subjective"],
        hide=["ACTOR_PROTAGONIST:render+shadow"],
        clean=False,
    )
    cameras.append({"name": cam_pov.name, "type": "MS",
                    "use_for": list(USE_FOR["pov"]) +
                               ["protagonist_pov", "subjective"],
                    "hide": ["ACTOR_PROTAGONIST:render+shadow"],
                    "clean": False,
                    "lens_mm": cam_pov.data.lens})

    # --- CAM_low_silhouette: low angle from south, looking up at
    # protagonist. Crowd torsos visible at frame edges/foreground.
    # Protagonist reads as towering against the crowd.
    #
    # Camera at (0, -1.8, 0.50) — knee-height, 1.8m south of origin.
    # Target at protagonist's eye. 35mm so we get protagonist
    # head-to-feet plus surrounding crowd torsos at frame edges.
    # Vertical at distance 1.87m: 1.87 × 20.25/35 = 1.08m.
    cam_low = make_camera(
        "CAM_low_silhouette",
        location=(0, -1.8, 0.50),
        target=(p_eye.x, p_eye.y, p_eye.z),
        lens_mm=35.0, shot_type="MS",
        use_for=USE_FOR["low"] + ["isolation_in_crowd",
                                  "protagonist_focus"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_low.name, "type": "MS",
                    "use_for": list(USE_FOR["low"]) +
                               ["isolation_in_crowd",
                                "protagonist_focus"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_low.data.lens})


    # --- CAM_cu_protagonist_clean: clean CU on protagonist.
    # Camera placed in front of protagonist at 1.0m, all crowd hidden.
    cu_hide = [f"ACTOR_CROWD_{n:02d}:render+shadow" for n in range(1, 9)]
    cam_cu_protagonist = make_camera(
        "CAM_cu_protagonist_clean",
        location=(0.0, -1.0, p_eye.z),
        target=(p_eye.x, p_eye.y, p_eye.z - 0.08),
        lens_mm=85.0, shot_type="CU",
        use_for=USE_FOR["cu_clean"],
        hide=cu_hide, clean=True,
    )
    cameras.append({"name": cam_cu_protagonist.name, "type": "CU",
                    "use_for": list(USE_FOR["cu_clean"]),
                    "hide": cu_hide, "clean": True,
                    "lens_mm": cam_cu_protagonist.data.lens})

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
