"""
archetypes/bedside_intimate.py
===============================

Both characters in bed together — pillow talk, post-conflict
reconciliation, dawn conversation. Distinct geometry from
`bedside_visitor`: both characters at similar eye-level, often
facing each other on side, intimate proximity.

Layout (top-down, +Y north — headboard at +Y, characters lie east-west
across bed but propped against headboard):

       ┌────────────────────────┐
       │  Wall_N (headboard)    │
       │  ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓       │
       │                        │
       │  ACTOR_A     ACTOR_B   │  <- both heads at headboard,
       │   (left)     (right)   │     eye-level very close
       │                        │
       │  ─────── BED ───────   │
       │                        │
       │                        │
       └────────────────────────┘

Both characters are propped/lying with heads at top (north end) of
bed, eye-level similar, very close together. They face each other
(turned on side) for "looking at me" beats, or face up for "looking
at ceiling together" beats.

Suited for: pillow talk, post-conflict reconciliation, dawn
conversation, vulnerability-disclosure beats, the "are you awake?"
opening.

Lighting almost always single-source soft — bedside lamp, window,
fire — selected via lighting preset.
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
    "archetype_id": "bedside_intimate",
    "version":      "1.0.0",
    "description":  "Both characters in bed together. Pillow talk, "
                    "post-conflict reconciliation, dawn conversation. "
                    "Highly intimate register — single-source soft "
                    "lighting, similar eye levels, very close proximity.",
    "num_actors":   2,
    "lighting_preset": "soft_intimate",
    "room_size_m":  [4.5, 5.5, 2.7],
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
            "zone_tags": ["single_standing", "at_bedside"],
            "face_target": "",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "standing",
            "zone_tags": ["single_standing", "at_bedside"],
            "face_target": "",
        },
    ],
    "hero_prop_surfaces": [],
}

# --- Geometry constants ---
# Bed centered at BED_CENTER_Y, headboard at NORTH end. Bed asset is
# 2.0m deep, so the headboard reads at world y = BED_CENTER_Y + 1.0.
# Actors sit upright on the mattress with their backs toward the
# pillow_block, turned to face each other across the lateral axis
# (this is "sitting up in bed talking" — the seated-pose substitute
# for the unavailable character_lying asset).
BED_CENTER_Y     =  0.20
BED_HEADBOARD_Y  =  BED_CENTER_Y + 1.00   # =1.20, north end of mattress
BED_PILLOW_Y     =  BED_HEADBOARD_Y - 0.30  # =0.90, where bed's pillow_block sits
BED_MATTRESS_Z   =  0.55    # mattress top above floor
HEAD_Y           =  BED_PILLOW_Y - 0.25     # =0.65, hip Y for upright sitting
ACTOR_A_X        = -0.50    # west side of bed (slightly wider than before
ACTOR_B_X        =  0.50    # for character_seated leg clearance)
EYE_Z_LYING      =  BED_MATTRESS_Z + 0.65   # ~1.20m for upright seated
EYE_HEIGHT       =  EYE_Z_LYING   # FALLBACK


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Room — warm muted bedroom palette
    build_room_shell(rw, rd, rh,
                     floor_color=(0.32, 0.26, 0.22, 1.0),
                     wall_color=(0.55, 0.50, 0.55, 1.0),
                     ceiling_color=(0.70, 0.65, 0.65, 1.0))

    # 2. Lighting — soft intimate (single source, often a bedside lamp)
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 3. Fixed props
    fixed = []

    # Bed centered, headboard against north wall. yaw=0 means bed's
    # forward (foot direction) is +Y... wait, that's not what we want.
    # Convention: bed's "head" snap is at the headboard end. We want
    # headboard at north (+Y) end. If asset is authored such that
    # bed local +Y is toward the foot, then we need yaw=180 to put
    # the headboard at the world's +Y. Asset convention assumed:
    # bed local +Y points toward FOOT, so yaw=180 puts head at world +Y.
    bed = append_asset(props_lib, "bed", "BED_01",
                       (0, BED_CENTER_Y, 0), yaw_deg=180)
    if bed is None:
        bed = make_proxy("BED_01", (1.6, 2.1, BED_MATTRESS_Z),
                         (0, BED_CENTER_Y, BED_MATTRESS_Z/2))
    fixed.append({"id": "BED_01", "asset_id": "bed",
                  "location": [0, BED_CENTER_Y, 0], "yaw_deg": 180})

    # Two pillows are already integrated into the bed asset (the
    # pillow_block at the head end). We deliberately do NOT add separate
    # throw_pillow assets here — they'd overlap the bed's built-in
    # pillows and read as "two pillows on top of one big body pillow."

    # Nightstand on B's side (east) with table lamp — primary light source.
    # Position at the actual bed-edge (BED_PILLOW_Y), not BED_HEADBOARD_Y
    # which would put the nightstand past the head of the bed.
    nightstand = append_asset(props_lib, "nightstand", "NIGHTSTAND_01",
                              (rw/2 - 0.40, BED_PILLOW_Y, 0))
    if nightstand is not None:
        fixed.append({"id": "NIGHTSTAND_01", "asset_id": "nightstand",
                      "location": [rw/2 - 0.40, BED_PILLOW_Y, 0]})

    lamp = append_asset(props_lib, "table_lamp", "LAMP_01",
                        (rw/2 - 0.40, BED_PILLOW_Y, 0.55))
    if lamp is not None:
        fixed.append({"id": "LAMP_01", "asset_id": "table_lamp",
                      "location": [rw/2 - 0.40, BED_PILLOW_Y, 0.55]})

    # 4. Actors. Without a character_lying asset, we use upright seated
    # characters facing each other across the lateral axis of the bed:
    # ACTOR_A on the west side, ACTOR_B on the east side. They sit with
    # backs near the pillow_block, turning toward each other to talk.
    # The intimacy is conveyed by physical proximity and by the bed
    # context, not by a literal lying pose.
    actors = []

    # Z lift: character_seated's hip-snap sits ~0.45m above its origin,
    # so to put hips on the mattress (z=0.55) the origin goes at z=0.10.
    ACTOR_LIFT_Z = BED_MATTRESS_Z - 0.45

    actor_a = append_asset(props_lib, "character_seated",
                           "ACTOR_A",
                           (ACTOR_A_X, HEAD_Y, ACTOR_LIFT_Z))
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.0),
                             (ACTOR_A_X, HEAD_Y, BED_MATTRESS_Z + 0.05))
    actor_b = append_asset(props_lib, "character_seated",
                           "ACTOR_B",
                           (ACTOR_B_X, HEAD_Y, ACTOR_LIFT_Z))
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.0),
                             (ACTOR_B_X, HEAD_Y, BED_MATTRESS_Z + 0.05))

    # Both face each other across the bed's lateral (X) axis.
    a_data = stand_actor(actor_a, location=None,
                         face_target=actor_b, posture="seated")
    b_data = stand_actor(actor_b, location=None,
                         face_target=actor_a, posture="seated")

    actors.append({"id": "ACTOR_A", "asset_id": "character_seated",
                   "default_position": "bed_left",
                   "required": True, "posture": "seated"})
    actors.append({"id": "ACTOR_B", "asset_id": "character_seated",
                   "default_position": "bed_right",
                   "required": True, "posture": "seated"})

    # 5. Hero prop — none required; the proximity IS the moment.
    # Optional: a book, a glass of water on nightstand.
    hero_props = []

    # 6. Cameras
    cameras = []

    EYE_Z_A = a_data["eye"].z
    EYE_Z_B = b_data["eye"].z
    EYE_Z_AVG = (EYE_Z_A + EYE_Z_B) / 2

    eye_a = (ACTOR_A_X, HEAD_Y, EYE_Z_A)
    eye_b = (ACTOR_B_X, HEAD_Y, EYE_Z_B)

    # Master from FOOT of bed — signature framing for this archetype.
    # Camera south of bed, looking north, both heads visible against
    # headboard. Both characters in deep frame, environment around bed.
    add_master_smart(a_data, b_data, offset_x=0, offset_y=BED_CENTER_Y - 1.8, z=EYE_Z_AVG + 0.65, target_x=0, target_y=HEAD_Y, target_z=EYE_Z_AVG, name="CAM_master_foot",
               lens_mm=35.0,
               cameras_out=cameras)

    # Profile 2-shot from side (east) — both faces in profile,
    # very close together. Classic "pillow talk" framing.
    # Camera east of bed at eye height. 50mm at ~1.8m gives natural
    # face fill of both heads in profile.
    add_two_shot_smart(a_data, b_data, offset_x=rw/2 - 0.60, offset_y=HEAD_Y, z=EYE_Z_AVG, target_x=0, target_y=HEAD_Y, target_z=EYE_Z_AVG, name="CAM_2shot_profile_east",
                 lens_mm=50.0,
                 cameras_out=cameras)

    # Profile 2-shot from west — mirror, but with headboard backdrop.
    add_two_shot_smart(a_data, b_data, offset_x=-rw/2 + 0.60, offset_y=HEAD_Y, z=EYE_Z_AVG, target_x=0, target_y=HEAD_Y, target_z=EYE_Z_AVG, name="CAM_2shot_profile_west",
                 lens_mm=50.0,
                 cameras_out=cameras)

    # MCU pair — frontal singles. Each character looking at the OTHER,
    # so the camera is positioned at the other actor's location-ish.
    # "MCU of A looking at B" → camera near B's eye, looking at A.
    # Subject distance ~0.8m (the gap between them). 50mm to keep frame
    # comfortable with shoulders + face at this short distance.
    # MCU pair — frontal singles. Each character looking at the OTHER,
    # so the camera is positioned at the other actor's location-ish.
    # "MCU of A looking at B" → camera near B's eye, looking at A.
    # Subject distance ~0.8m (the gap between them). 50mm to keep frame
    # comfortable with shoulders + face at this short distance.
    #
    # Aim drops 0.15m below the eye to put eyes at the upper third of
    # frame (cinematic head-and-shoulders convention) — without this,
    # eyes land at frame center and the top of the head clips.
    MCU_AIM_DROP = 0.15
    mcu_target_a = (eye_a[0], eye_a[1], eye_a[2] - MCU_AIM_DROP)
    mcu_target_b = (eye_b[0], eye_b[1], eye_b[2] - MCU_AIM_DROP)
    add_mcu_pair(
        actor_a_id="ACTOR_A", actor_b_id="ACTOR_B",
        # MCU of A: camera just past B (east of A), looking west at A
        a_dirty_pos=(ACTOR_B_X + 0.10, HEAD_Y - 0.05, EYE_Z_A),
        a_dirty_target=mcu_target_a,
        a_clean_pos=(ACTOR_B_X + 0.30, HEAD_Y, EYE_Z_A),
        a_clean_target=mcu_target_a,
        # MCU of B: mirror — camera just past A, looking east at B
        b_dirty_pos=(ACTOR_A_X - 0.10, HEAD_Y - 0.05, EYE_Z_B),
        b_dirty_target=mcu_target_b,
        b_clean_pos=(ACTOR_A_X - 0.30, HEAD_Y, EYE_Z_B),
        b_clean_target=mcu_target_b,
        lens_mm=50.0,
        cameras_out=cameras,
    )

    # CU pair — clean, very tight. Distance ~0.5-0.6m, use 35mm
    # (per tight-space lens cheat sheet — 85mm at 0.6m won't fit a
    # face). Aim drops 0.08m for upper-third eye placement.
    CU_AIM_DROP = 0.08
    cu_target_a = (eye_a[0], eye_a[1], eye_a[2] - CU_AIM_DROP)
    cu_target_b = (eye_b[0], eye_b[1], eye_b[2] - CU_AIM_DROP)
    add_cu_pair(
        actor_a_id="ACTOR_A", actor_b_id="ACTOR_B",
        a_pos=(ACTOR_B_X - 0.10, HEAD_Y, EYE_Z_A),
        a_target=cu_target_a,
        b_pos=(ACTOR_A_X + 0.10, HEAD_Y, EYE_Z_B),
        b_target=cu_target_b,
        lens_mm=35.0,
        cameras_out=cameras,
    )

    # OTS pair — over each other's shoulder. The other actor's body
    # acts as a foreground silhouette on one EDGE of the frame; the
    # speaker's face fills the rest.
    #
    # Lateral offset: 0.40m. The previous value of 0.08m put the camera
    # essentially directly behind the foreground head, which renders as
    # "looking through the back of someone's head." 0.40m moves the
    # foreground shoulder to the side of frame, leaving the speaker's
    # face clear in the main frame area.
    #
    # Lens 35mm at this distance fits foreground shoulder + background
    # face comfortably.
    SHOULDER_DROP_LYING = 0.05
    OTS_LATERAL = 0.40
    AIM_DROP = 0.08
    add_ots_pair(
        actor_a_id="ACTOR_A", actor_b_id="ACTOR_B",
        # Over B's shoulder, looking west at A. Camera east of B and
        # well NORTH of B (B's right side from B's POV).
        a_over_b_pos=(ACTOR_B_X + 0.30, HEAD_Y + OTS_LATERAL,
                      EYE_Z_B - SHOULDER_DROP_LYING),
        a_over_b_target=(eye_a[0], eye_a[1], eye_a[2] - AIM_DROP),
        # Over A's shoulder, looking east at B. Mirror: camera west of
        # A and well NORTH of A.
        b_over_a_pos=(ACTOR_A_X - 0.30, HEAD_Y + OTS_LATERAL,
                      EYE_Z_A - SHOULDER_DROP_LYING),
        b_over_a_target=(eye_b[0], eye_b[1], eye_b[2] - AIM_DROP),
        lens_mm=35.0,
        cameras_out=cameras,
    )

    # SIGNATURE: "looking at the ceiling together" — top-down 2-shot.
    # Camera directly above both actors, looking straight down. Both
    # faces visible to camera (because they're lying on backs OR turned
    # toward camera up). Used for "I have something to tell you" beats
    # of mutual vulnerability where neither faces the other.
    cam_overhead = make_camera(
        "CAM_overhead_2shot",
        location=(0, HEAD_Y - 0.05, EYE_Z_AVG + 1.30),
        target=(0, HEAD_Y, EYE_Z_AVG),
        lens_mm=35.0, shot_type="MS",
        use_for=["intimate", "vulnerable", "internal_moment",
                 "dialogue_exchange"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_overhead.name, "type": "MS",
                    "use_for": ["intimate", "vulnerable", "internal_moment",
                                "dialogue_exchange"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_overhead.data.lens})

    # Tight CU from above — single character looking up, vulnerable.
    cam_overhead_a = make_camera(
        "CAM_overhead_a",
        location=(ACTOR_A_X, HEAD_Y - 0.05, EYE_Z_A + 0.85),
        target=eye_a,
        lens_mm=50.0, shot_type="CU",
        use_for=["vulnerable", "internal_moment"],
        hide=["ACTOR_B:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_overhead_a.name, "type": "CU",
                    "use_for": ["vulnerable", "internal_moment"],
                    "hide": ["ACTOR_B:render+shadow"], "clean": True,
                    "lens_mm": cam_overhead_a.data.lens})

    cam_overhead_b = make_camera(
        "CAM_overhead_b",
        location=(ACTOR_B_X, HEAD_Y - 0.05, EYE_Z_B + 0.85),
        target=eye_b,
        lens_mm=50.0, shot_type="CU",
        use_for=["vulnerable", "internal_moment"],
        hide=["ACTOR_A:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_overhead_b.name, "type": "CU",
                    "use_for": ["vulnerable", "internal_moment"],
                    "hide": ["ACTOR_A:render+shadow"], "clean": True,
                    "lens_mm": cam_overhead_b.data.lens})

    # INSERT — clasped hands on the sheets between them
    add_insert_smart(a_data, b_data, offset_x=0, offset_y=HEAD_Y - 0.30, z=BED_MATTRESS_Z + 0.45, target_x=0, target_y=HEAD_Y - 0.30, target_z=BED_MATTRESS_Z + 0.05, name="CAM_insert_hands",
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
