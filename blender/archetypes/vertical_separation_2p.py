"""
archetypes/vertical_separation_2p.py
=====================================

Two characters at significantly different heights — staircase, balcony,
raised platform, ladder, cliff edge. The geometric asymmetry encodes
power, danger, distance, hierarchy.

Layout (top-down + side view, +Y north, +Z up):

    Side view:                       Top view:
    ┌─────────┐                      ┌────────────┐
    │ ACTOR_A │ <- top of stairs     │            │
    │   ▲     │    z=1.5             │  ACTOR_A   │
    │  /│     │                      │     ▲      │
    │ / │     │                      │     │      │
    │/  │  ACTOR_B                   │     │stairs│
    │   │   ▼                        │     │      │
    │   │  z=0.0                     │  ACTOR_B   │
    └───┴─────┘                      └────────────┘

ACTOR_A is up high (top of stairs / on balcony / on platform). ACTOR_B
is at floor level. Coverage encodes the high/low rhetoric: low-angle
heroic on A, high-angle vulnerable on B, and the reverses (high-angle
on A = undermined; low-angle on B = defiant).
"""

import math

from archetype_helpers import (
    append_asset, make_proxy, build_room_shell,
    apply_lighting_preset, snap_world,
    stand_actor,
    set_skip_environment, is_environment_skipped,
)
from archetypes._camera_kit import (
    add_master_smart, add_two_shot_smart, add_master, add_two_shot, add_mcu_pair, add_cu_pair,
    add_ots_pair, add_insert_smart, add_insert, USE_FOR, make_camera,
)


META = {
    "archetype_id": "vertical_separation_2p",
    "version":      "1.0.0",
    "description":  "Two characters with significant vertical separation "
                    "(staircase, balcony, raised platform). Geometric "
                    "asymmetry encodes power/danger/hierarchy. Coverage "
                    "emphasizes high-low rhetoric and its reverses.",
    "num_actors":   2,
    "lighting_preset": "cool_naturalistic",
    "room_size_m":  [6.0, 8.0, 4.5],   # tall ceiling for the height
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
            "zone_tags": ["single_standing"],
            "face_target": "",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "standing",
            "zone_tags": ["single_standing"],
            "face_target": "",
        },
    ],
    "hero_prop_surfaces": [],
}

# --- Geometry constants ---
# Staircase rises north (+Y direction) and up (+Z). A is at the top
# landing, B is at the bottom near south end.
STAIR_TOP_Y      =  1.50    # actor A's Y position on landing
STAIR_TOP_Z      =  1.50    # 1.5m height differential — significant
STAIR_BOTTOM_Y   = -1.50    # actor B's Y position at base
STAIR_BOTTOM_Z   =  0.00
EYE_HEIGHT       =  1.65    # standing — FALLBACK


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Room — interior corridor / foyer with high ceiling
    build_room_shell(rw, rd, rh,
                     floor_color=(0.32, 0.27, 0.24, 1.0),
                     wall_color=(0.78, 0.74, 0.68, 1.0),
                     ceiling_color=(0.85, 0.82, 0.78, 1.0))

    # 2. Lighting — cool naturalistic, often window-dominant for staircase
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 3. Fixed props
    fixed = []

    # Staircase asset — runs from south end (bottom) to north (top landing)
    staircase = append_asset(props_lib, "staircase", "STAIRCASE_01",
                             (0, 0, 0), yaw_deg=0)
    if staircase is None:
        # Proxy: a series of stacked boxes approximating treads
        staircase = make_proxy("STAIRCASE_01",
                               (1.6, 2.5, STAIR_TOP_Z),
                               (0, 0, STAIR_TOP_Z/2),
                               color=(0.45, 0.40, 0.35, 1.0))
    fixed.append({"id": "STAIRCASE_01", "asset_id": "staircase",
                  "location": [0, 0, 0]})

    # Bannister/railing on stairs — visual anchor, also justifies hand grip
    railing = append_asset(props_lib, "railing", "RAILING_01",
                           (0.80, 0, 0))
    if railing is not None:
        fixed.append({"id": "RAILING_01", "asset_id": "railing",
                      "location": [0.80, 0, 0]})

    # Wall sconce on staircase wall — practical light, dramatic shadows
    sconce = append_asset(props_lib, "wall_sconce", "STAIR_SCONCE",
                          (-rw/2 + 0.20, 0, 2.20),
                          yaw_deg=90)
    if sconce is not None:
        fixed.append({"id": "STAIR_SCONCE", "asset_id": "wall_sconce",
                      "location": [-rw/2 + 0.20, 0, 2.20], "yaw_deg": 90})

    # 4. Actors — both standing
    actors = []

    # ACTOR_A at top of stairs, facing down at B.
    actor_a = append_asset(props_lib, "character_standing", "ACTOR_A",
                           (0, STAIR_TOP_Y, STAIR_TOP_Z))
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.8),
                             (0, STAIR_TOP_Y, STAIR_TOP_Z + 0.9))

    # ACTOR_B at bottom, facing up toward A.
    actor_b = append_asset(props_lib, "character_standing", "ACTOR_B",
                           (0, STAIR_BOTTOM_Y, STAIR_BOTTOM_Z))
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.8),
                             (0, STAIR_BOTTOM_Y, 0.9))

    a_data = stand_actor(actor_a, location=(0, STAIR_TOP_Y, STAIR_TOP_Z),
                          face_target=actor_b, posture="standing")
    b_data = stand_actor(actor_b, location=(0, STAIR_BOTTOM_Y, STAIR_BOTTOM_Z),
                          face_target=actor_a, posture="standing")

    actors.append({"id": "ACTOR_A", "asset_id": "character_standing",
                   "default_position": "top_of_stairs",
                   "role_hint": "elevated",
                   "required": True, "posture": "standing"})
    actors.append({"id": "ACTOR_B", "asset_id": "character_standing",
                   "default_position": "base_of_stairs",
                   "role_hint": "lower",
                   "required": True, "posture": "standing"})

    # 5. Hero prop — none required (the geometry IS the drama)
    hero_props = []

    # 6. Cameras
    cameras = []

    EYE_Z_A = a_data["eye"].z
    EYE_Z_B = b_data["eye"].z

    eye_a = (0, STAIR_TOP_Y, EYE_Z_A)
    eye_b = (0, STAIR_BOTTOM_Y, EYE_Z_B)

    # Master — wide from side, captures the height differential.
    # Camera at mid-staircase X, well off to side, showing both actors
    # and the staircase between them.
    add_master("CAM_master",
               location=(rw/2 - 0.50, 0, EYE_Z_A + 0.30),
               target=(0, 0, (EYE_Z_A + EYE_Z_B) / 2),
               lens_mm=28.0,
               cameras_out=cameras)

    # 2-shot from south — looking up the stairs, B in foreground (back of
    # head visible), A in deep background up high. Classic "speaker is
    # above" framing.
    cam_2shot_south = make_camera(
        "CAM_2shot_from_below",
        location=(0, STAIR_BOTTOM_Y - 1.5, EYE_Z_B - 0.20),
        target=(0, STAIR_TOP_Y, EYE_Z_A - 0.10),
        lens_mm=35.0, shot_type="WS",
        use_for=["establishing", "confrontation"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_2shot_south.name, "type": "WS",
                    "use_for": ["establishing", "confrontation"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_2shot_south.data.lens})

    # MCU pair — frontal individual coverage at each actor's eye level.
    # Camera at A: from south and slightly elevated (near A's Z), looking
    # north at A. Camera at B: from north at B's Z, looking south at B.
    add_mcu_pair(
        actor_a_id="ACTOR_A", actor_b_id="ACTOR_B",
        # MCU of A — camera at A's level, ~1.5m south of A
        a_dirty_pos=(0.30, STAIR_TOP_Y - 1.5, EYE_Z_A),
        a_dirty_target=eye_a,
        a_clean_pos=(0, STAIR_TOP_Y - 1.8, EYE_Z_A),
        a_clean_target=eye_a,
        # MCU of B — camera at B's level, ~1.5m north of B
        b_dirty_pos=(-0.30, STAIR_BOTTOM_Y + 1.5, EYE_Z_B),
        b_dirty_target=eye_b,
        b_clean_pos=(0, STAIR_BOTTOM_Y + 1.8, EYE_Z_B),
        b_clean_target=eye_b,
        lens_mm=50.0,
        cameras_out=cameras,
    )

    # CU pair — close, individual emotional beats. Distance ~1.2m, 85mm.
    add_cu_pair(
        actor_a_id="ACTOR_A", actor_b_id="ACTOR_B",
        a_pos=(0, STAIR_TOP_Y - 1.2, EYE_Z_A),
        a_target=eye_a,
        b_pos=(0, STAIR_BOTTOM_Y + 1.2, EYE_Z_B),
        b_target=eye_b,
        lens_mm=85.0,
        cameras_out=cameras,
    )

    # The four high/low rhetoric cameras — the SIGNATURE shots for this
    # archetype. These encode the dramatic meaning of the geometry.

    # 1. LOW-ANGLE on A — heroic/threatening (A looks larger-than-life
    # from B's POV). Camera at B's eye height, looking sharply UP at A.
    cam_low_a = make_camera(
        "CAM_low_a",
        location=(0, STAIR_BOTTOM_Y + 0.5, EYE_Z_B - 0.20),
        target=eye_a,
        lens_mm=35.0, shot_type="MCU",
        use_for=["heroic", "confrontation"],
        hide=["ACTOR_B:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_low_a.name, "type": "MCU",
                    "use_for": ["heroic", "confrontation"],
                    "hide": ["ACTOR_B:render+shadow"], "clean": True,
                    "lens_mm": cam_low_a.data.lens})

    # 2. HIGH-ANGLE on B — vulnerable/supplicant (B diminished from A's POV).
    # Camera at A's eye height, looking sharply DOWN at B.
    cam_high_b = make_camera(
        "CAM_high_b",
        location=(0, STAIR_TOP_Y - 0.5, EYE_Z_A + 0.20),
        target=eye_b,
        lens_mm=50.0, shot_type="MCU",
        use_for=["vulnerable", "internal_moment"],
        hide=["ACTOR_A:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_high_b.name, "type": "MCU",
                    "use_for": ["vulnerable", "internal_moment"],
                    "hide": ["ACTOR_A:render+shadow"], "clean": True,
                    "lens_mm": cam_high_b.data.lens})

    # 3. HIGH-ANGLE on A — UNDERMINING (A no longer commanding, looks
    # exposed from above). Camera above A, looking down at A.
    cam_high_a = make_camera(
        "CAM_high_a",
        location=(0.50, STAIR_TOP_Y + 0.30, EYE_Z_A + 1.20),
        target=eye_a,
        lens_mm=50.0, shot_type="MCU",
        use_for=["vulnerable", "revelation"],
        hide=["ACTOR_B:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_high_a.name, "type": "MCU",
                    "use_for": ["vulnerable", "revelation"],
                    "hide": ["ACTOR_B:render+shadow"], "clean": True,
                    "lens_mm": cam_high_a.data.lens})

    # 4. LOW-ANGLE on B — DEFIANT (B small but unbowed, refuses to be
    # diminished). Camera below B, looking up at B.
    cam_low_b = make_camera(
        "CAM_low_b",
        location=(-0.50, STAIR_BOTTOM_Y - 0.30, 0.30),
        target=eye_b,
        lens_mm=50.0, shot_type="MCU",
        use_for=["heroic", "confrontation"],
        hide=["ACTOR_A:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_low_b.name, "type": "MCU",
                    "use_for": ["heroic", "confrontation"],
                    "hide": ["ACTOR_A:render+shadow"], "clean": True,
                    "lens_mm": cam_low_b.data.lens})

    # Profile pair — pure side, both at their respective heights.
    # Useful for "talking past each other" beats or the reflective moment.
    cam_profile_a = make_camera(
        "CAM_profile_a",
        location=(rw/2 - 0.50, STAIR_TOP_Y, EYE_Z_A),
        target=eye_a,
        lens_mm=85.0, shot_type="MCU",
        use_for=USE_FOR["profile"],
        hide=["ACTOR_B:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_profile_a.name, "type": "MCU",
                    "use_for": list(USE_FOR["profile"]),
                    "hide": ["ACTOR_B:render+shadow"], "clean": True,
                    "lens_mm": cam_profile_a.data.lens})

    cam_profile_b = make_camera(
        "CAM_profile_b",
        location=(rw/2 - 0.50, STAIR_BOTTOM_Y, EYE_Z_B),
        target=eye_b,
        lens_mm=85.0, shot_type="MCU",
        use_for=USE_FOR["profile"],
        hide=["ACTOR_A:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_profile_b.name, "type": "MCU",
                    "use_for": list(USE_FOR["profile"]),
                    "hide": ["ACTOR_A:render+shadow"], "clean": True,
                    "lens_mm": cam_profile_b.data.lens})

    # INSERT — hand gripping railing (physical tension manifest)
    add_insert("CAM_insert_railing",
               location=(0.95, 0.30, 1.20),
               target=(0.80, 0.30, 1.05),
               lens_mm=85.0,
               cameras_out=cameras)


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
