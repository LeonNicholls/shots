"""
archetypes/interior_standing_3p.py
==================================

Three characters standing in a neutral room interior, arranged in a conversational triangle.
Suited for general group conversations, confrontations, interventions, or multi-person debriefs.
"""

import math

from archetype_helpers import (
    append_asset, make_proxy, build_room_shell,
    apply_lighting_preset,
    stand_actor,
    set_skip_environment, is_environment_skipped,
)
from archetypes._camera_kit import (
    add_master_smart, USE_FOR, make_camera, add_cu_pair,
)

META = {
    "archetype_id": "interior_standing_3p",
    "version":      "1.0.0",
    "description":  "Three characters standing in an interior room, arranged in a triangular formation. "
                    "Suited for group conversations, confrontations, or three-way debriefs.",
    "num_actors":   3,
    "lighting_preset": "cool_naturalistic",
    "room_size_m":  [5.5, 5.5, 2.7],
}

# Blocking pattern — describes actor arrangement independently of environment.
BLOCKING_PATTERN = {
    "pattern_id": "face_to_face_standing_3p",
    "num_actors": 3,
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
        {
            "slot_id": "ACTOR_C",
            "posture": "standing",
            "zone_tags": ["single_standing", "interior_standing"],
            "face_target": "",
        },
    ],
    "hero_prop_surfaces": [],
}

# --- Geometry constants (Triangular formation) ---
ACTOR_A_POS = (0.0,  0.9, 0.0)   # North
ACTOR_B_POS = (-0.95, -0.7, 0.0)  # South-West
ACTOR_C_POS = (0.95, -0.7, 0.0)   # South-East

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

    # Bookshelf on the West wall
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

    # Framed photo on the East wall
    photo = append_asset(props_lib, "framed_photo", "WALL_PHOTO_01", (rw/2 - 0.05, 0.0, 1.7), yaw_deg=270)
    if photo is None and not is_environment_skipped():
        photo = make_proxy("WALL_PHOTO_01", (0.05, 0.7, 0.5), (rw/2 - 0.025, 0.0, 1.7))
        if photo is not None:
            photo.rotation_euler = (0, 0, math.radians(270))
    if photo is not None:
        fixed.append({"id": "WALL_PHOTO_01", "asset_id": "framed_photo", "location": [rw/2 - 0.05, 0.0, 1.7], "yaw_deg": 270})

    # 4. Actors - Standing in triangular formation
    actors = []

    actor_a = append_asset(props_lib, "character_standing", "ACTOR_A", ACTOR_A_POS)
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.7), (ACTOR_A_POS[0], ACTOR_A_POS[1], 0.85))

    actor_b = append_asset(props_lib, "character_standing", "ACTOR_B", ACTOR_B_POS)
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.7), (ACTOR_B_POS[0], ACTOR_B_POS[1], 0.85))

    actor_c = append_asset(props_lib, "character_standing", "ACTOR_C", ACTOR_C_POS)
    if actor_c is None:
        actor_c = make_proxy("ACTOR_C", (0.5, 0.5, 1.7), (ACTOR_C_POS[0], ACTOR_C_POS[1], 0.85))

    # Staging: A faces South center (0, -0.7), B faces A (0, 0.9), C faces A (0, 0.9)
    a_data = stand_actor(actor_a, (ACTOR_A_POS[0], ACTOR_A_POS[1]), face_target=(0.0, -0.7), posture="standing")
    b_data = stand_actor(actor_b, (ACTOR_B_POS[0], ACTOR_B_POS[1]), face_target=(ACTOR_A_POS[0], ACTOR_A_POS[1]), posture="standing")
    c_data = stand_actor(actor_c, (ACTOR_C_POS[0], ACTOR_C_POS[1]), face_target=(ACTOR_A_POS[0], ACTOR_A_POS[1]), posture="standing")

    actors.append({"id": "ACTOR_A", "asset_id": "character_standing",
                   "default_position": "north",
                   "required": True, "posture": "standing"})
    actors.append({"id": "ACTOR_B", "asset_id": "character_standing",
                   "default_position": "south_west",
                   "required": True, "posture": "standing"})
    actors.append({"id": "ACTOR_C", "asset_id": "character_standing",
                   "default_position": "south_east",
                   "required": True, "posture": "standing"})

    # 5. Cameras
    cameras = []

    eye_a = (a_data["eye"].x, a_data["eye"].y, a_data["eye"].z)
    eye_b = (b_data["eye"].x, b_data["eye"].y, b_data["eye"].z)
    eye_c = (c_data["eye"].x, c_data["eye"].y, c_data["eye"].z)

    # Master wide shot - high angle south looking north
    add_master_smart(a_data, b_data, offset_x=0.0, offset_y=-2.4, z=1.70, target_x=0.0, target_y=0.0, target_z=1.30, name="CAM_master",
                     lens_mm=28.0, cameras_out=cameras)

    # 2-shot pairs
    cam_ab = make_camera(
        "CAM_2shot_ab",
        location=(0.8, -1.8, 1.55),
        target=(-0.47, 0.1, 1.45),
        lens_mm=50.0, shot_type="MS",
        use_for=["dialogue_exchange", "confrontation"],
        hide=["ACTOR_C:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_ab.name, "type": "MS", "use_for": ["dialogue_exchange", "confrontation"],
                    "hide": ["ACTOR_C:render+shadow"], "clean": True, "lens_mm": cam_ab.data.lens})

    cam_ac = make_camera(
        "CAM_2shot_ac",
        location=(-0.8, -1.8, 1.55),
        target=(0.47, 0.1, 1.45),
        lens_mm=50.0, shot_type="MS",
        use_for=["dialogue_exchange", "confrontation"],
        hide=["ACTOR_B:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_ac.name, "type": "MS", "use_for": ["dialogue_exchange", "confrontation"],
                    "hide": ["ACTOR_B:render+shadow"], "clean": True, "lens_mm": cam_ac.data.lens})

    cam_bc = make_camera(
        "CAM_2shot_bc",
        location=(0.0, 1.8, 1.55),
        target=(0.0, -0.7, 1.45),
        lens_mm=50.0, shot_type="MS",
        use_for=["dialogue_exchange", "confrontation"],
        hide=["ACTOR_A:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_bc.name, "type": "MS", "use_for": ["dialogue_exchange", "confrontation"],
                    "hide": ["ACTOR_A:render+shadow"], "clean": True, "lens_mm": cam_bc.data.lens})

    # MCU individual clean shots
    cam_mcu_a = make_camera(
        "CAM_mcu_actor_a",
        location=(0.0, -0.5, eye_a[2]),
        target=eye_a,
        lens_mm=85.0, shot_type="MCU",
        use_for=list(USE_FOR["mcu_clean"]),
        hide=["ACTOR_B:render+shadow", "ACTOR_C:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_mcu_a.name, "type": "MCU", "use_for": list(USE_FOR["mcu_clean"]),
                    "hide": ["ACTOR_B:render+shadow", "ACTOR_C:render+shadow"], "clean": True, "lens_mm": cam_mcu_a.data.lens})

    cam_mcu_b = make_camera(
        "CAM_mcu_actor_b",
        location=(0.4, 0.4, eye_b[2]),
        target=eye_b,
        lens_mm=85.0, shot_type="MCU",
        use_for=list(USE_FOR["mcu_clean"]),
        hide=["ACTOR_A:render+shadow", "ACTOR_C:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_mcu_b.name, "type": "MCU", "use_for": list(USE_FOR["mcu_clean"]),
                    "hide": ["ACTOR_A:render+shadow", "ACTOR_C:render+shadow"], "clean": True, "lens_mm": cam_mcu_b.data.lens})

    cam_mcu_c = make_camera(
        "CAM_mcu_actor_c",
        location=(-0.4, 0.4, eye_c[2]),
        target=eye_c,
        lens_mm=85.0, shot_type="MCU",
        use_for=list(USE_FOR["mcu_clean"]),
        hide=["ACTOR_A:render+shadow", "ACTOR_B:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_mcu_c.name, "type": "MCU", "use_for": list(USE_FOR["mcu_clean"]),
                    "hide": ["ACTOR_A:render+shadow", "ACTOR_B:render+shadow"], "clean": True, "lens_mm": cam_mcu_c.data.lens})

    # CU clean shots
    cam_cu_a = make_camera(
        "CAM_cu_actor_a",
        location=(0.0, -0.1, eye_a[2]),
        target=eye_a,
        lens_mm=85.0, shot_type="CU",
        use_for=list(USE_FOR["cu_clean"]),
        hide=["ACTOR_B:render+shadow", "ACTOR_C:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_cu_a.name, "type": "CU", "use_for": list(USE_FOR["cu_clean"]),
                    "hide": ["ACTOR_B:render+shadow", "ACTOR_C:render+shadow"], "clean": True, "lens_mm": cam_cu_a.data.lens})

    cam_cu_b = make_camera(
        "CAM_cu_actor_b",
        location=(-0.2, 0.1, eye_b[2]),
        target=eye_b,
        lens_mm=85.0, shot_type="CU",
        use_for=list(USE_FOR["cu_clean"]),
        hide=["ACTOR_A:render+shadow", "ACTOR_C:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_cu_b.name, "type": "CU", "use_for": list(USE_FOR["cu_clean"]),
                    "hide": ["ACTOR_A:render+shadow", "ACTOR_C:render+shadow"], "clean": True, "lens_mm": cam_cu_b.data.lens})

    cam_cu_c = make_camera(
        "CAM_cu_actor_c",
        location=(0.2, 0.1, eye_c[2]),
        target=eye_c,
        lens_mm=85.0, shot_type="CU",
        use_for=list(USE_FOR["cu_clean"]),
        hide=["ACTOR_A:render+shadow", "ACTOR_B:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_cu_c.name, "type": "CU", "use_for": list(USE_FOR["cu_clean"]),
                    "hide": ["ACTOR_A:render+shadow", "ACTOR_B:render+shadow"], "clean": True, "lens_mm": cam_cu_c.data.lens})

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
