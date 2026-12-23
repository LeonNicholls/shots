"""
archetypes/alley_or_back_door_2p.py
===================================

Two characters standing in a narrow exterior alleyway or back door setting.
Confined space bounded by brick walls, a dumpster, and potentially a doorway.
The "private exterior conversation" typical of crime shows.

Layout (top-down):
    
     WALL (X = -1.75)          WALL (X = +1.75)
    ────────────────           ────────────────
    │ DUMPSTER     │           │ DOORWAY      │
    │ (Y = +3.0)   │           │ (Y = +1.0)   │
    │              │           │              │
    │              │           │              │
    │  ACTOR_A     │           │  ACTOR_B     │
    │  (-X side)   │           │  (+X side)   │
    │    ●         │           │    ●         │
    │     \\        │           │   /          │
    │      \\       │           │  /           │
    │       \\      │           │ /            │
    │        \\     │           │/             │
    │         (eyeline)        │              │
    │              │           │              │
    ────────────────           ────────────────
"""

import math
from mathutils import Vector

from archetype_helpers import (
    append_asset, make_proxy, build_room_shell,
    apply_lighting_preset, lighting_preset_meta, make_area_light, snap_world,
    stand_actor,
    set_skip_environment, is_environment_skipped,
)
from archetypes._camera_kit import (
    add_master_smart, add_two_shot_smart, add_master, add_two_shot, add_mcu_pair_smart, add_cu_pair_smart,
    add_ots_pair_smart, USE_FOR, make_camera,
)

META = {
    "archetype_id": "alley_or_back_door_2p",
    "version":      "1.0.0",
    "description":  "Two characters standing in a narrow alleyway. "
                    "Bounded by walls on both sides, with a dumpster and door. "
                    "Verticality and confinement.",
    "num_actors":   2,
    "lighting_preset": "cool_naturalistic",
    "room_size_m":  [3.5, 12.0, 8.0], # Narrow, deep, tall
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
            "zone_tags": ["single_standing", "doorway_threshold"],
            "face_target": "",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "standing",
            "zone_tags": ["single_standing", "doorway_threshold"],
            "face_target": "",
        },
    ],
    "hero_prop_surfaces": [],
}

# --- Geometry constants ---
ACTOR_X_LEFT     = -0.5
ACTOR_X_RIGHT    =  0.5
ACTOR_Y          =  0.0

def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Environment - Narrow alleyway bounded by tall walls
    build_room_shell(rw, rd, rh,
                     floor_color=(0.15, 0.15, 0.15, 1.0), # asphalt/concrete
                     wall_color=(0.3, 0.25, 0.25, 1.0), # dark brick
                     ceiling_color=(0.0, 0.0, 0.0, 0.0)) # open sky, but confined (walls extend up)

    # 2. Lighting - Override preset default positions to fit inside narrow alley walls
    # cool_naturalistic palette: key=(0.85, 0.92, 1.00), fill=(0.95, 0.97, 1.00)
    make_area_light("KeyLight",
                    location=(-1.0, 0.0, rh - 0.5), # High up on left wall
                    target=(0, 0, 1.0),
                    energy=900.0, size=2.0,
                    color=(0.85, 0.92, 1.00))
    make_area_light("FillLight",
                    location=(1.0, 2.0, rh - 0.5), # High up on right wall
                    target=(0, 0, 1.0),
                    energy=300.0, size=3.0,
                    color=(0.95, 0.97, 1.00))
    lighting = lighting_preset_meta(META["lighting_preset"])

    # 3. Fixed props / dressing
    fixed = []
    
    # A dumpster against the left wall, further down the alley
    dumpster = append_asset(props_lib, "dumpster", "DUMPSTER_01", (-rw/2 + 0.6, 3.0, 0), yaw_deg=90)
    if dumpster is None and not is_environment_skipped():
        dumpster = make_proxy("DUMPSTER_01", (2.0, 1.2, 1.4), (-rw/2 + 0.6, 3.0, 0.7))
        if dumpster is not None:
            dumpster.rotation_euler = (0, 0, math.radians(90))
    if dumpster is not None:
        fixed.append({"id": "DUMPSTER_01", "asset_id": "dumpster", "location": [-rw/2 + 0.6, 3.0, 0], "yaw_deg": 90})

    # A back door on the right wall
    doorway = append_asset(props_lib, "doorway", "DOOR_01", (rw/2, 1.0, 0), yaw_deg=-90)
    if doorway is None and not is_environment_skipped():
        doorway = make_proxy("DOOR_01", (0.1, 1.0, 2.05), (rw/2, 1.0, 1.025))
        if doorway is not None:
            doorway.rotation_euler = (0, 0, math.radians(-90))
    if doorway is not None:
        fixed.append({"id": "DOOR_01", "asset_id": "doorway", "location": [rw/2, 1.0, 0], "yaw_deg": -90})
    
    # Add a trash can
    trash_can = append_asset(props_lib, "trash_can", "TRASH_01", (rw/2 - 0.4, -2.0, 0))
    if trash_can is None and not is_environment_skipped():
        trash_can = make_proxy("TRASH_01", (0.4, 0.4, 0.6), (rw/2 - 0.4, -2.0, 0.3))
    if trash_can is not None:
        fixed.append({"id": "TRASH_01", "asset_id": "trash_can", "location": [rw/2 - 0.4, -2.0, 0]})

    # 4. Actors - Standing, facing each other
    actors = []
    
    actor_a = append_asset(props_lib, "character_standing", "ACTOR_A", (ACTOR_X_LEFT, ACTOR_Y, 0))
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.7), (ACTOR_X_LEFT, ACTOR_Y, 0.85))
        
    actor_b = append_asset(props_lib, "character_standing", "ACTOR_B", (ACTOR_X_RIGHT, ACTOR_Y, 0))
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.7), (ACTOR_X_RIGHT, ACTOR_Y, 0.85))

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
    # Master from down the alley, emphasizing the verticality (tall walls framing them)
    add_master_smart(a_data, b_data, offset_x=3.2, offset_y=-2.8, z=1.5, target_x=0, target_y=0, target_z=1.3, name="CAM_master", lens_mm=35.0, cameras_out=cameras) 
    
    # 2-Shot
    add_two_shot_smart(a_data, b_data, offset_x=2.2, offset_y=-1.8, z=1.5, target_x=0, target_y=0, target_z=1.4, name="CAM_2shot",
                 lens_mm=50.0, cameras_out=cameras)

    # 5b. Smart Pairs (MCU, CU, OTS)
    # The walls are at X = ±1.75. The characters are at X = ±0.5.
    # The MCU and CU cameras are placed in front of them along the Y axis.
    add_mcu_pair_smart(a_data, b_data, distance_m=1.6, cameras_out=cameras)
    add_cu_pair_smart(a_data, b_data, distance_m=1.0, cameras_out=cameras)
    
    # OTS pairs look over the shoulder.
    add_ots_pair_smart(a_data, b_data, behind_m=0.5, lateral_m=0.45, cameras_out=cameras)

    # 5c. High Angle (Surveillance / Confinement look)
    cam_high = make_camera("CAM_high_angle",
                           location=(rw/2 - 0.5, -4.0, 5.0),
                           target=(0, 0, 1.0),
                           lens_mm=35.0, shot_type="WS", use_for=["surveillance", "establishing"], hide=[])
    cameras.append({"name": "CAM_high_angle", "type": "WS", "use_for": ["surveillance", "establishing"], "hide": [], "clean": False, "lens_mm": 35.0})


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
