"""
archetypes/car_2p_one_outside_at_window.py
==========================================

Interaction between a driver inside a vehicle and a second person standing
outside at the driver's window, leaning down to talk through it.
Typical for traffic stops, drug deals, or quick goodbyes.

Layout (top-down, +Y forward through windshield):
                   (windshield, +Y forward)
                          ▲
                          │
           DRIVER         │      
        (-X side)         │       
        ACTOR_A           │       
                  ┌───────┴───────┐
      ACTOR_B     │   CAR_PROXY   │
     (Outside)    └───────────────┘
                       (rear)

Geometry:
- Actor A: Seated at `seat_driver` (-X side).
- Actor B: Standing outside the driver window (-X side).
- Actor B leans toward `window_driver` snap point.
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
    "archetype_id": "car_2p_one_outside_at_window",
    "version":      "1.1.0",
    "description":  "Driver inside vehicle, second character standing at "
                    "the driver's window leaning down to talk through it. "
                    "Cop traffic stop, drug deal, last-words goodbye.",
    "num_actors":   2,
    "lighting_preset": "car_night",
    "room_size_m":  [12.0, 15.0, 4.0],
}



# Blocking pattern — describes actor arrangement independently of environment.
BLOCKING_PATTERN = {
    "pattern_id": "face_to_face_standing_2p",
    "num_actors": 2,
    "arrangement": "face_to_face",
    "zone_requirements": [
        {
            "slot_id": "ACTOR_A",
            "posture": "seated",
            "zone_tags": ['single_seated', 'two_shot_seated', 'in_vehicle'],
            "face_target": "ACTOR_B",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "standing",
            "zone_tags": ['single_standing', 'in_vehicle'],
            "face_target": "ACTOR_A",
        },
    ],
    "hero_prop_surfaces": [],
}

# Fallbacks if asset snaps are missing (matching the fixed car_proxy builder)
DRIVER_SEAT_LOCAL = Vector((-0.45, 0.4, 0.40))
DRIVER_WINDOW_LOCAL = Vector((-0.9, 0.4, 1.1))

def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Outer environment
    build_room_shell(rw, rd, rh,
                     floor_color=(0.1, 0.1, 0.12, 1.0),
                     wall_color=(0.05, 0.05, 0.07, 1.0),
                     ceiling_color=(0.02, 0.02, 0.04, 1.0))

    # 2. Lighting
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 3. Fixed props
    fixed = []
    # Spawn car oriented +Y forward (yaw=0)
    car = append_asset(props_lib, "car_proxy", "CAR_01", (0, 0, 0), yaw_deg=0)
    if car is None:
        car = make_proxy("CAR_01", (1.8, 4.5, 1.45), (0, 0, 0.725))
    fixed.append({"id": "CAR_01", "asset_id": "car_proxy", "location": [0, 0, 0]})

    # Query snaps
    seat_world = snap_world(car, "seat_driver")
    window_world = snap_world(car, "window_driver")
    
    if seat_world is None:
        seat_world = DRIVER_SEAT_LOCAL.copy()
    if window_world is None:
        window_world = DRIVER_WINDOW_LOCAL.copy()

    # 4. Actors
    actors = []
    
    # Actor A: Driver (Seated)
    actor_a = append_asset(props_lib, "character_seated", "ACTOR_A", (seat_world.x, seat_world.y, 0))
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.2), (seat_world.x, seat_world.y, seat_world.z + 0.6))
    
    # Actor B: Outside (Standing)
    # Stand outside the window (further -X).
    b_start_pos = Vector((window_world.x - 0.6, window_world.y, 0))
    actor_b = append_asset(props_lib, "character_standing", "ACTOR_B", (b_start_pos.x, b_start_pos.y, 0))
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.7), (b_start_pos.x, b_start_pos.y, 0.85))

    # Place and orient actors using smart helpers
    # Actor A faces forward (+Y)
    a_data = seat_actor(actor_a, seat_world, face_target=(seat_world.x, seat_world.y + 5.0), posture="seated")
    # Actor B faces the driver
    b_data = stand_actor(actor_b, (b_start_pos.x, b_start_pos.y), face_target=seat_world)

    # 4b. Custom Pose: Actor B leans down into the window
    arm_b = next((o for o in actor_b.children_recursive if o.type == 'ARMATURE'), None)
    if arm_b:
        # Apply forward lean to spine bones (Mixamo naming)
        for bname in ["mixamorig:Spine", "mixamorig:Spine1"]:
            pb = arm_b.pose.bones.get(bname)
            if pb:
                pb.rotation_mode = 'XYZ'
                pb.rotation_euler.x = math.radians(25)
        # Tilt neck up slightly to maintain eye contact with the seated driver
        neck = arm_b.pose.bones.get("mixamorig:Neck")
        if neck:
            neck.rotation_mode = 'XYZ'
            neck.rotation_euler.x = math.radians(-15)
        
        # Force a world update so the eye snap position is correct for camera targeting
        try:
            import bpy
            bpy.context.view_layer.update()
            # Re-fetch eye position from the posed actor
            from archetype_helpers import snap_world as _sw
            b_data["eye"] = _sw(actor_b, "eye") or b_data["eye"]
            b_data["shoulder"] = _sw(actor_b, "shoulder") or b_data["shoulder"]
        except (RuntimeError, AttributeError):
            pass

    actors.append({"id": "ACTOR_A", "asset_id": "character_seated",
                   "default_position": "driver", "role_hint": "driver",
                   "required": True, "posture": "seated"})
    actors.append({"id": "ACTOR_B", "asset_id": "character_standing",
                   "default_position": "outside_window", "role_hint": "visitor",
                   "required": True, "posture": "standing"})

    # 5. Cameras
    cameras = []
    eye_a = a_data["eye"]
    eye_b = b_data["eye"]
    
    # 5a. Master & 2-Shot
    # Profile 2-shot: perpendicular to the car's length (looking +X)
    add_two_shot("CAM_2shot",
                 location=(window_world.x - 3.0, window_world.y, (eye_a.z + eye_b.z)/2),
                 target=(window_world.x, window_world.y, (eye_a.z + eye_b.z)/2),
                 lens_mm=35.0, cameras_out=cameras)
    
    # Master from front-left angle
    add_master_smart(a_data, b_data, offset_x=window_world.x - 4.0, offset_y=window_world.y + 3.0, z=2.5, target_x=0, target_y=0, target_z=0.8, name="CAM_master", lens_mm=24.0, cameras_out=cameras)

    # 5b. Smart Pairs (MCU, CU, OTS)
    # MCU & CU use clean singles with default logic
    add_mcu_pair_smart(a_data, b_data, distance_m=1.1, cameras_out=cameras)
    add_cu_pair_smart(a_data, b_data, distance_m=0.7, cameras_out=cameras)

    # OTS pair: This captures the "Heavily Asymmetric" look because A is seated
    # (low eyes/shoulders) and B is standing/leaning (high shoulders).
    # CAM_ots_a_over_b: Show B's shoulder (high), frame A (low) -> looking DOWN
    # CAM_ots_b_over_a: Show A's shoulder (low), frame B (high) -> looking UP
    add_ots_pair_smart(a_data, b_data, behind_m=0.5, lateral_m=0.45, cameras_out=cameras)

    # 5c. POV Shots
    add_monologue_camera("CAM_pov_a", location=eye_a, target=eye_b, shot_type="CU", kind="pov", 
                         lens_mm=35.0, hide=["ACTOR_A:render+shadow"], cameras_out=cameras)
    add_monologue_camera("CAM_pov_b", location=eye_b, target=eye_a, shot_type="CU", kind="pov", 
                         lens_mm=35.0, hide=["ACTOR_B:render+shadow"], cameras_out=cameras)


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
