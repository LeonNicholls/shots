"""
archetypes/monologue_solo.py
============================

One character speaking — direct-to-camera (documentary, testimonial,
narration) or to an unseen listener. Single subject, varied camera
angles for editing variety. Critical for narrator-driven content and
historical-parallels formats.

Layout (top-down, +Y forward):
                    ┌───────────────┐
                    │   Wall_N      │
                    │  (backdrop)   │
                    │               │
                    │   ACTOR_A     │
                    │  (single)     │
                    │               │
                    │   Wall_S      │
                    └───────────────┘

No dirty/clean problem here — single subject, all cameras are clean
by definition. Variation comes from angle, lens, and lighting variant.
"""

import math

from archetype_helpers import (
    append_asset, make_proxy, build_room_shell,
    apply_lighting_preset, snap_world,
    stand_actor,
    set_skip_environment, is_environment_skipped,
)
from archetypes._camera_kit import (
    add_monologue_camera, USE_FOR, make_camera,
)


META = {
    "archetype_id": "monologue_solo",
    "version":      "1.0.0",
    "description":  "One character speaking direct-to-camera or to an "
                    "unseen listener. Documentary, testimonial, narration, "
                    "voice-over framing. Single subject with varied angles "
                    "for editing variety. Highly relevant for historical-"
                    "parallels and narrator-driven formats.",
    "num_actors":   1,
    "lighting_preset": "documentary",
    "room_size_m":  [6.0, 6.0, 2.8],
}




# Blocking pattern — describes actor arrangement independently of environment.
BLOCKING_PATTERN = {
    "pattern_id": "face_to_face_standing_1p",
    "num_actors": 1,
    "arrangement": "face_to_face",
    "zone_requirements": [
        {
            "slot_id": "ACTOR_A",
            "posture": "standing",
            "zone_tags": ["single_standing", "single_dramatic"],
            "face_target": "",
        },
    ],
    "hero_prop_surfaces": [],
}

SUBJECT_Y      =  0.00
EYE_HEIGHT     =  1.65   # standing default
EYE_HEIGHT_SIT =  1.20


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Room — neutral palette, simple backdrop
    build_room_shell(rw, rd, rh,
                     floor_color=(0.45, 0.40, 0.35, 1.0),
                     wall_color=(0.65, 0.62, 0.58, 1.0),
                     ceiling_color=(0.85, 0.85, 0.83, 1.0))

    # 2. Lighting — documentary-default, with one window light implied
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 3. Fixed props — bookshelf for visual depth/intellectual context.
    # Author can swap this for kitchen, outdoor backdrop, etc. when tuning.
    fixed = []
    bookshelf = append_asset(props_lib, "bookshelf", "BOOKSHELF",
                             (-1.8, rd/2 - 0.3, 0), yaw_deg=180)
    if bookshelf is not None:
        fixed.append({"id": "BOOKSHELF", "asset_id": "bookshelf",
                      "location": [-1.8, rd/2 - 0.3, 0], "yaw_deg": 180})

    # Framed photo or window — secondary depth element
    photo = append_asset(props_lib, "framed_photo", "WALL_DRESS",
                         (1.5, rd/2 - 0.05, 1.6), yaw_deg=180)
    if photo is not None:
        fixed.append({"id": "WALL_DRESS", "asset_id": "framed_photo",
                      "location": [1.5, rd/2 - 0.05, 1.6], "yaw_deg": 180})

    # 4. Actor — standing, facing camera (south, toward audience).
    # Face target: a point south of subject (audience POV).
    actors = []
    actor_a = append_asset(props_lib, "character_standing", "ACTOR_A",
                           (0, SUBJECT_Y, 0))
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.8),
                             (0, SUBJECT_Y, 0.9))
    a_data = stand_actor(actor_a, location=(0, SUBJECT_Y, 0),
                          face_target=(0, SUBJECT_Y - 5.0),
                          posture="standing")
    actors.append({"id": "ACTOR_A", "asset_id": "character_standing",
                   "default_position": "center", "required": True,
                   "posture": "standing"})

    # 5. No hero props for monologue (the subject IS the hero)
    hero_props = []

    # 6. Cameras — many varied angles for editing variety.
    # All are clean (no other actor exists). Subject faces south (-Y),
    # so cameras placed at -Y (south of subject) get frontal views.
    cameras = []

    # Query the ACTUAL eye position from the asset's `eye` snap. The
    # EYE_HEIGHT constant (1.65) is an estimate; the asset's actual
    # eye may be at a different Z (commonly 1.50-1.75 for standing
    # characters). For tight CU framing at 85mm, even a 5cm error
    # puts the head off-center in frame — at the distances used here,
    # 5cm is enough to crop the top of the head out.
    eye_world = snap_world(actor_a, "eye") if not actor_a.get("is_proxy") else None
    EYE_Z = eye_world.z if eye_world is not None else EYE_HEIGHT
    # Camera target — used by all CU/MCU/profile/ECU cameras for accurate
    # face framing.
    eye = (0, SUBJECT_Y, EYE_Z)

    # Wide standing — full body in environment
    add_monologue_camera(
        "CAM_ws",
        location=(0, SUBJECT_Y - 4.0, EYE_HEIGHT - 0.30),
        target=(0, SUBJECT_Y, EYE_HEIGHT - 0.40),
        shot_type="WS", kind="monologue_frontal", lens_mm=24.0,
        cameras_out=cameras,
    )

    # Medium — waist-up
    add_monologue_camera(
        "CAM_ms",
        location=(0, SUBJECT_Y - 2.5, EYE_HEIGHT - 0.10),
        target=(0, SUBJECT_Y, EYE_HEIGHT - 0.20),
        shot_type="MS", kind="monologue_frontal", lens_mm=35.0,
        cameras_out=cameras,
    )

    # MCU frontal — direct address, looking into lens
    add_monologue_camera(
        "CAM_mcu_frontal",
        location=(0, SUBJECT_Y - 1.8, EYE_Z),
        target=eye,
        shot_type="MCU", kind="monologue_frontal", lens_mm=50.0,
        cameras_out=cameras,
    )

    # MCU 3/4 left — testimonial style (subject's right side)
    add_monologue_camera(
        "CAM_mcu_3q_left",
        location=(-0.7, SUBJECT_Y - 1.6, EYE_Z),
        target=eye,
        shot_type="MCU", kind="monologue_3q", lens_mm=50.0,
        cameras_out=cameras,
    )

    # MCU 3/4 right
    add_monologue_camera(
        "CAM_mcu_3q_right",
        location=(0.7, SUBJECT_Y - 1.6, EYE_Z),
        target=eye,
        shot_type="MCU", kind="monologue_3q", lens_mm=50.0,
        cameras_out=cameras,
    )

    # CU frontal — tight, eyes locked to lens
    add_monologue_camera(
        "CAM_cu_frontal",
        location=(0, SUBJECT_Y - 1.0, EYE_Z),
        target=eye,
        shot_type="CU", kind="monologue_frontal", lens_mm=85.0,
        cameras_out=cameras,
    )

    # CU 3/4 left
    add_monologue_camera(
        "CAM_cu_3q_left",
        location=(-0.5, SUBJECT_Y - 0.9, EYE_Z),
        target=eye,
        shot_type="CU", kind="monologue_3q", lens_mm=85.0,
        cameras_out=cameras,
    )

    # CU 3/4 right
    add_monologue_camera(
        "CAM_cu_3q_right",
        location=(0.5, SUBJECT_Y - 0.9, EYE_Z),
        target=eye,
        shot_type="CU", kind="monologue_3q", lens_mm=85.0,
        cameras_out=cameras,
    )

    # ECU eyes — extreme close, for landing key emotional moments
    add_monologue_camera(
        "CAM_ecu_eyes",
        location=(0, SUBJECT_Y - 0.50, EYE_Z + 0.02),
        target=(0, SUBJECT_Y, EYE_Z + 0.02),
        shot_type="ECU", kind="monologue_eyes", lens_mm=85.0,
        cameras_out=cameras,
    )

    # Profile left — pure side, thinking/transitional beats
    add_monologue_camera(
        "CAM_profile_left",
        location=(-1.6, SUBJECT_Y, EYE_Z),
        target=eye,
        shot_type="MCU", kind="profile", lens_mm=85.0,
        cameras_out=cameras,
    )

    # Profile right
    add_monologue_camera(
        "CAM_profile_right",
        location=(1.6, SUBJECT_Y, EYE_Z),
        target=eye,
        shot_type="MCU", kind="profile", lens_mm=85.0,
        cameras_out=cameras,
    )

    # Low 3/4 — heroic / authoritative angle
    add_monologue_camera(
        "CAM_low_3q",
        location=(-0.4, SUBJECT_Y - 1.2, 0.85),
        target=eye,
        shot_type="MCU", kind="low", lens_mm=35.0,
        cameras_out=cameras,
    )

    # High 3/4 — vulnerable / smallness
    add_monologue_camera(
        "CAM_high_3q",
        location=(0.4, SUBJECT_Y - 1.2, EYE_HEIGHT + 0.55),
        target=eye,
        shot_type="MCU", kind="high", lens_mm=50.0,
        cameras_out=cameras,
    )


    set_skip_environment(False)
    # Clean up the environment flag

    return {
        "archetype_id": META["archetype_id"],
        "version":      META["version"],
        "description":  META["description"],
        "room":         {"size_m": META["room_size_m"]},
        "slots": {
            "actors":      actors,
            "hero_props":  hero_props,
            "fixed_props": fixed,
        },
        "cameras":  cameras,
        "lighting": lighting,
        "blocking_pattern": BLOCKING_PATTERN,
    }
