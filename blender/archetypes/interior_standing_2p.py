"""
archetypes/interior_standing_2p.py
==================================

Two characters standing in a neutral room interior, facing each other and talking.
Suited for general conversations, arguments, or casual chats.
"""

import math

from archetype_helpers import (
    append_asset, make_proxy, build_room_shell,
    apply_lighting_preset,
    stand_actor,
    set_skip_environment, is_environment_skipped,
)
from archetypes._camera_kit import (
    generate_coverage_for_pair,
)

META = {
    "archetype_id": "interior_standing_2p",
    "version":      "1.0.0",
    "description":  "Two characters standing in an interior room, facing each other and talking. "
                    "Suited for general conversations, arguments, or casual chats.",
    "num_actors":   2,
    "lighting_preset": "cool_naturalistic",
    "room_size_m":  [5.0, 5.0, 2.7],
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
            "zone_tags": ["single_standing", "interior_standing"],
            "face_target": "",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "standing",
            "zone_tags": ["single_standing", "interior_standing"],
            "face_target": "",
        },
    ],
    "hero_prop_surfaces": [],
}

# --- Geometry constants ---
ACTOR_Y_A =  0.6
ACTOR_Y_B = -0.6
ACTOR_X   =  0.0

def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Environment - room shell (neutral modern palette)
    build_room_shell(rw, rd, rh,
                     floor_color=(0.35, 0.25, 0.18, 1.0),   # warm wood parquet
                     wall_color=(0.85, 0.82, 0.78, 1.0),    # neutral beige
                     ceiling_color=(0.95, 0.95, 0.93, 1.0)) # off-white

    # 2. Lighting
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 3. Fixed props / dressing
    fixed = []

    # Bookshelf on the West wall (X = -rw/2 + 0.3)
    bookshelf = append_asset(props_lib, "bookshelf", "BOOKSHELF_01", (-rw/2 + 0.30, 0.0, 0.0), yaw_deg=90)
    if bookshelf is None and not is_environment_skipped():
        bookshelf = make_proxy("BOOKSHELF_01", (0.3, 0.8, 1.8), (-rw/2 + 0.15, 0.0, 0.9))
        if bookshelf is not None:
            bookshelf.rotation_euler = (0, 0, math.radians(90))
    if bookshelf is not None:
        fixed.append({"id": "BOOKSHELF_01", "asset_id": "bookshelf", "location": [-rw/2 + 0.30, 0.0, 0.0], "yaw_deg": 90})

    # Floor lamp in the NW corner
    floor_lamp = append_asset(props_lib, "floor_lamp", "FLOOR_LAMP_01", (-rw/2 + 0.50, rd/2 - 0.50, 0.0), yaw_deg=0)
    if floor_lamp is None and not is_environment_skipped():
        floor_lamp = make_proxy("FLOOR_LAMP_01", (0.4, 0.4, 1.6), (-rw/2 + 0.50, rd/2 - 0.50, 0.8))
    if floor_lamp is not None:
        fixed.append({"id": "FLOOR_LAMP_01", "asset_id": "floor_lamp", "location": [-rw/2 + 0.50, rd/2 - 0.50, 0.0], "yaw_deg": 0})

    # Framed photo on the East wall (X = rw/2 - 0.05, Z = 1.7)
    photo = append_asset(props_lib, "framed_photo", "WALL_PHOTO_01", (rw/2 - 0.05, 0.0, 1.7), yaw_deg=270)
    if photo is None and not is_environment_skipped():
        photo = make_proxy("WALL_PHOTO_01", (0.05, 0.7, 0.5), (rw/2 - 0.025, 0.0, 1.7))
        if photo is not None:
            photo.rotation_euler = (0, 0, math.radians(270))
    if photo is not None:
        fixed.append({"id": "WALL_PHOTO_01", "asset_id": "framed_photo", "location": [rw/2 - 0.05, 0.0, 1.7], "yaw_deg": 270})

    # 4. Actors - Standing, facing each other
    actors = []

    actor_a = append_asset(props_lib, "character_standing", "ACTOR_A", (ACTOR_X, ACTOR_Y_A, 0))
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.7), (ACTOR_X, ACTOR_Y_A, 0.85))

    actor_b = append_asset(props_lib, "character_standing", "ACTOR_B", (ACTOR_X, ACTOR_Y_B, 0))
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.7), (ACTOR_X, ACTOR_Y_B, 0.85))

    # Staging: ACTOR_A faces South (-Y), ACTOR_B faces North (+Y)
    a_data = stand_actor(actor_a, (ACTOR_X, ACTOR_Y_A), face_target=(ACTOR_X, ACTOR_Y_B), posture="standing")
    b_data = stand_actor(actor_b, (ACTOR_X, ACTOR_Y_B), face_target=(ACTOR_X, ACTOR_Y_A), posture="standing")

    actors.append({"id": "ACTOR_A", "asset_id": "character_standing",
                   "default_position": "north",
                   "required": True, "posture": "standing"})
    actors.append({"id": "ACTOR_B", "asset_id": "character_standing",
                   "default_position": "south",
                   "required": True, "posture": "standing"})

    # 5. Cameras
    cameras = []
    generate_coverage_for_pair(a_data, b_data, cameras=cameras)

    set_skip_environment(False)

    return {
        "archetype_id": META["archetype_id"],
        "version":      META["version"],
        "description":  META["description"],
        "room":         {"size_m": META["room_size_m"]},
        "slots": {
            "actors":      actors,
            "hero_props":  [],
            "fixed_props": fixed,
        },
        "cameras":  cameras,
        "lighting": lighting,
        "blocking_pattern": BLOCKING_PATTERN,
    }
