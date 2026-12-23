"""
archetypes/waiting_room_2p.py
=============================

Two characters seated in adjacent institutional chairs along a wall.
Both face forward (not each other), occasionally turning to talk.
Typical for hospital waiting rooms, police stations, or antechambers.

Layout (top-down, +Y forward):
                   (Windshield/Front direction, +Y forward)
                          ▲
                          │
      ACTOR_A          ACTOR_B
      (seated)         (seated)
      ┌───────┐       ┌───────┐
      │ CHAIR │       │ CHAIR │
      └───────┘       └───────┘
    ─────────────────────────────────── (Wall at -Y)
"""

import math
from mathutils import Vector

from archetype_helpers import (
    append_asset, make_proxy, build_room_shell,
    apply_lighting_preset, snap_world,
    seat_actor, stand_actor,
    set_skip_environment, is_environment_skipped,
)
from archetypes._camera_kit import (
    add_master_smart, add_two_shot_smart, add_master, add_two_shot, add_mcu_pair_smart, add_cu_pair_smart,
    add_ots_pair_smart, add_monologue_camera, USE_FOR,
    make_camera,
)

META = {
    "archetype_id": "waiting_room_2p",
    "version":      "1.0.0",
    "description":  "Two characters seated in adjacent chairs along a wall, "
                    "both facing forward. Hospital waiting rooms, police stations.",
    "num_actors":   2,
    "lighting_preset": "office_fluorescent",
    "room_size_m":  [8.0, 6.0, 3.0],
}



# Blocking pattern — describes actor arrangement independently of environment.
BLOCKING_PATTERN = {
    "pattern_id": "face_to_face_seated_2p",
    "num_actors": 2,
    "arrangement": "face_to_face",
    "zone_requirements": [
        {
            "slot_id": "ACTOR_A",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "in_seating_area", "face_to_face_OTS_2P"],
            "face_target": "ACTOR_B",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "in_seating_area", "face_to_face_OTS_2P"],
            "face_target": "ACTOR_A",
        },
    ],
    "hero_prop_surfaces": [],
}

def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Outer environment
    build_room_shell(rw, rd, rh,
                     floor_color=(0.2, 0.2, 0.22, 1.0),
                     wall_color=(0.7, 0.7, 0.65, 1.0))

    # 2. Lighting
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 3. Fixed props
    fixed = []
    # Row of chairs against the back wall
    chairs_y = -rd/2 + 0.6
    chairs = append_asset(props_lib, "waiting_room_chairs", "CHAIRS_01", (0, chairs_y, 0))
    if chairs is None:
        chairs = make_proxy("CHAIRS_01", (1.8, 0.6, 0.8), (0, chairs_y, 0.4))
    fixed.append({"id": "CHAIRS_01", "asset_id": "waiting_room_chairs", "location": [0, chairs_y, 0]})

    # Query snaps
    seat_l = snap_world(chairs, "seat_L") or Vector((-0.6, chairs_y, 0.45))
    seat_c = snap_world(chairs, "seat_C") or Vector((0, chairs_y, 0.45))

    # 4. Actors
    actors = []
    
    # Actor A: Seated Left
    actor_a = append_asset(props_lib, "character_seated", "ACTOR_A", (seat_l.x, seat_l.y, 0))
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.2), (seat_l.x, seat_l.y, seat_l.z + 0.6))
    
    # Actor B: Seated Center (Adjacent)
    actor_b = append_asset(props_lib, "character_seated", "ACTOR_B", (seat_c.x, seat_c.y, 0))
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.2), (seat_c.x, seat_c.y, seat_c.z + 0.6))

    # Both face forward (+Y)
    # Target points are well ahead of them
    a_data = seat_actor(actor_a, seat_l, face_target=(seat_l.x, seat_l.y + 5.0), posture="seated")
    b_data = seat_actor(actor_b, seat_c, face_target=(seat_c.x, seat_c.y + 5.0), posture="seated")

    actors.append({"id": "ACTOR_A", "asset_id": "character_seated",
                   "default_position": "seat_l", "role_hint": "waiting_person",
                   "required": True, "posture": "seated"})
    actors.append({"id": "ACTOR_B", "asset_id": "character_seated",
                   "default_position": "seat_c", "role_hint": "waiting_person",
                   "required": True, "posture": "seated"})

    # 5. Cameras
    cameras = []
    eye_a = a_data["eye"]
    eye_b = b_data["eye"]
    
    # 5a. Master & 2-Shot
    # Frontal Master
    add_master_smart(a_data, b_data, offset_x=0, offset_y=chairs_y + 4.0, z=1.6, target_x=0, target_y=chairs_y, target_z=0.8, name="CAM_master", lens_mm=24.0, cameras_out=cameras)
    
    # Frontal 2-Shot
    add_two_shot_smart(a_data, b_data, offset_x= (seat_l.x + seat_c.x)/2, offset_y=chairs_y + 2.5, z=1.2 , target_x= (seat_l.x + seat_c.x)/2, target_y=chairs_y, target_z=1.0 , name="CAM_2shot",
                 lens_mm=35.0, cameras_out=cameras)

    # 5b. Smart Pairs (MCU, CU, OTS)
    # MCUs and CUs will be frontal clean singles by default logic
    add_mcu_pair_smart(a_data, b_data, distance_m=1.2, cameras_out=cameras)
    add_cu_pair_smart(a_data, b_data, distance_m=0.8, cameras_out=cameras)

    # OTS pair: Characters face forward. The smart helper looks down the row of seats.
    # Instead, we want to look from the front (+Y), across the foreground character's shoulder.
    sh_a = a_data["shoulder"]
    sh_b = b_data["shoulder"]
    
    # CAM_ots_a_over_b: Show B's shoulder, frame A.
    # Place camera in front of B (+Y) and slightly outboard (+X), looking back at A.
    pos_a_over_b = (eye_b.x + 0.5, eye_b.y + 0.8, sh_b.z)
    target_a = (eye_a.x, eye_a.y, eye_a.z - 0.10)
    
    # CAM_ots_b_over_a: Show A's shoulder, frame B.
    # Place camera in front of A (+Y) and slightly outboard (-X), looking back at B.
    pos_b_over_a = (eye_a.x - 0.5, eye_a.y + 0.8, sh_a.z)
    target_b = (eye_b.x, eye_b.y, eye_b.z - 0.10)
    
    from archetypes._camera_kit import add_ots_pair
    add_ots_pair("ACTOR_A", "ACTOR_B", 
                 a_over_b_pos=pos_a_over_b, a_over_b_target=target_a,
                 b_over_a_pos=pos_b_over_a, b_over_a_target=target_b,
                 lens_mm=50.0, cameras_out=cameras)

    # 5c. Profile shots
    # High-profile look from the side, hiding the other actor
    add_monologue_camera("CAM_profile_a", location=(seat_l.x - 2.0, seat_l.y, eye_a.z), 
                         target=eye_a, shot_type="MCU", kind="profile", lens_mm=50.0, 
                         hide=["ACTOR_B:render+shadow"], cameras_out=cameras)
    add_monologue_camera("CAM_profile_b", location=(seat_c.x + 2.0, seat_c.y, eye_b.z), 
                         target=eye_b, shot_type="MCU", kind="profile", lens_mm=50.0, 
                         hide=["ACTOR_A:render+shadow"], cameras_out=cameras)


    set_skip_environment(False)
    # Clean up the environment flag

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
