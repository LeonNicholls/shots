"""
archetypes/exterior_parking_lot_2p.py
=====================================

Two characters standing outdoors in a parking lot, facing each other.
A typical "we shouldn't be talking here" clandestine meeting.
Open asphalt space with parked cars as background dressing.

Layout (top-down):
    
         [PARKED CARS BACKGROUND]
                 
    ACTOR_A                  ACTOR_B
   (-X side)                (+X side)
      ●                        ●
       \\                      /
        \\                    /
         \\                  /
          \\                /
           \\              /
            \\            /
              (eyeline)

ACTOR_A on left (X=-0.6), ACTOR_B on right (X=+0.6). Distance: 1.2m.
Slightly wider than standard indoor conversation, appropriate for an outdoor space.

Coverage:
  - CAM_master: wide establishing shot showing the cars
  - CAM_2shot: standard two-shot
  - CAM_mcu_a / CAM_cu_a: coverage on A
  - CAM_mcu_b / CAM_cu_b: coverage on B
  - CAM_ots_a_over_b / CAM_ots_b_over_a: over the shoulder
"""

import math
from mathutils import Vector

from archetype_helpers import (
    append_asset, make_proxy,
    apply_lighting_preset, make_mat, make_plane,
    stand_actor,
    set_skip_environment, is_environment_skipped,
)
from archetypes._camera_kit import (
    add_master_smart, add_two_shot_smart, add_master, add_two_shot, add_mcu_pair_smart, add_cu_pair_smart,
    add_ots_pair_smart, USE_FOR, make_camera,
)

META = {
    "archetype_id": "exterior_parking_lot_2p",
    "version":      "1.0.0",
    "description":  "Two characters standing in a parking lot. "
                    "Open space with cars as background dressing. "
                    "Neutral outdoor lighting, clandestine meeting vibe.",
    "num_actors":   2,
    "lighting_preset": "cool_naturalistic",
    "room_size_m":  [20.0, 20.0, 10.0], # Open environment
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
            "zone_tags": ["single_standing", "outdoor_seated"],
            "face_target": "",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "standing",
            "zone_tags": ["single_standing", "outdoor_seated"],
            "face_target": "",
        },
    ],
    "hero_prop_surfaces": [],
}

# --- Geometry constants ---
ACTOR_X_LEFT     = -0.6
ACTOR_X_RIGHT    =  0.6
ACTOR_Y          =  0.0

def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Outdoor environment - large asphalt ground plane
    ground_mat = make_mat("mat_asphalt", (0.12, 0.12, 0.12, 1.0))
    make_plane("Ground", (rw, rd), (0, 0, 0), (0, 0, 0), ground_mat)

    # 2. Lighting
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 3. Fixed props / dressing
    fixed = []
    
    # Add parked cars scattered around
    # Orientation: yaw_deg=90 or 0 depending on parking spot
    car_positions = [
        ("CAR_01", -3.5, -4.0, 0),   # Behind A
        ("CAR_02",  4.0, -3.5, 180), # Behind B
        ("CAR_03", -5.0,  5.0, 90),  # Background deep
        ("CAR_04",  4.5,  6.0, 90),  # Background deep
        ("CAR_05",  0.0,  8.0, 90),  # Background center
    ]
    
    for car_id, tx, ty, yaw in car_positions:
        car = append_asset(props_lib, "car_proxy", car_id, (tx, ty, 0), yaw_deg=yaw)
        if car is None and not is_environment_skipped():
            car = make_proxy(car_id, (1.8, 4.5, 1.55), (tx, ty, 0.775))
            if car is not None:
                car.rotation_euler = (0, 0, math.radians(yaw))
        if car is not None:
            fixed.append({"id": car_id, "asset_id": "car_proxy", "location": [tx, ty, 0], "yaw_deg": yaw})

    # Add a lamp post for atmosphere (especially if switched to night lighting)
    lamp = append_asset(props_lib, "lamp_post", "LAMP_01", (-4.0, 2.0, 0))
    if lamp is None and not is_environment_skipped():
        lamp = make_proxy("LAMP_01", (0.3, 0.3, 3.6), (-4.0, 2.0, 1.8))
    if lamp is not None:
        fixed.append({"id": "LAMP_01", "asset_id": "lamp_post", "location": [-4.0, 2.0, 0]})

    # 4. Actors - Standing
    actors = []
    
    actor_a = append_asset(props_lib, "character_standing", "ACTOR_A", (ACTOR_X_LEFT, ACTOR_Y, 0))
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.7), (ACTOR_X_LEFT, ACTOR_Y, 0.85))
        
    actor_b = append_asset(props_lib, "character_standing", "ACTOR_B", (ACTOR_X_RIGHT, ACTOR_Y, 0))
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.7), (ACTOR_X_RIGHT, ACTOR_Y, 0.85))

    # Face each other
    a_data = stand_actor(actor_a, (ACTOR_X_LEFT, ACTOR_Y), face_target=(ACTOR_X_RIGHT, ACTOR_Y), posture="standing")
    b_data = stand_actor(actor_b, (ACTOR_X_RIGHT, ACTOR_Y), face_target=(ACTOR_X_LEFT, ACTOR_Y), posture="standing")

    actors.append({"id": "ACTOR_A", "asset_id": "character_standing",
                   "default_position": "left",
                   "required": True, "posture": "standing"})
    actors.append({"id": "ACTOR_B", "asset_id": "character_standing",
                   "default_position": "right",
                   "required": True, "posture": "standing"})

    # 5. Cameras
    cameras = []
    
    # 5a. Master & 2-Shot
    # Master from a distance, looking past the characters towards the background cars
    add_master_smart(a_data, b_data, offset_x=3.5, offset_y=-3.0, z=1.5, target_x=0, target_y=0, target_z=1.3, name="CAM_master", lens_mm=35.0, cameras_out=cameras) # 35mm to see environment
    
    # 2-Shot
    add_two_shot_smart(a_data, b_data, offset_x=2.5, offset_y=-2.0, z=1.5, target_x=0, target_y=0, target_z=1.4, name="CAM_2shot",
                  lens_mm=50.0, cameras_out=cameras)

    # 5b. Smart Pairs (MCU, CU, OTS)
    add_mcu_pair_smart(a_data, b_data, distance_m=1.8, cameras_out=cameras)
    add_cu_pair_smart(a_data, b_data, distance_m=1.0, cameras_out=cameras)
    add_ots_pair_smart(a_data, b_data, behind_m=0.5, lateral_m=0.45, cameras_out=cameras)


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
