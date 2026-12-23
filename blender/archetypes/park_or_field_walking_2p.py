"""
archetypes/park_or_field_walking_2p.py
======================================

Two characters walking side-by-side outdoors — the exterior walk-and-talk.
Open space, no constraining walls, sky/horizon background.
Both actors are in mid-stride pose; Veo animates the actual motion from
this static reference frame.

Layout (top-down, +Y north — walking direction):

        [Open space, trees, horizon]
                 ▲ +Y
                 │ walking
                 │ direction

           A   ●     ●   B
           │    GAP    │
           └──┐     ┌──┘
              │     │

ACTOR_A on left (X=-0.45), ACTOR_B on right (X=+0.45), both facing
+Y. 0.90m apart — comfortable conversation distance for moving pair in
an open exterior (slightly wider than indoor corridor).

Coverage:
  - CAM_tracking_master: wide tracking shot ahead of them
  - CAM_tracking_2shot_front: ahead of pair, both faces visible
  - CAM_tracking_2shot_behind: behind pair, following them
  - CAM_tracking_mcu_a: alongside-and-ahead of A, ¾ profile
  - CAM_tracking_mcu_b: alongside-and-ahead of B, ¾ profile
  - CAM_tracking_profile_a: walking alongside A, strict profile
  - CAM_tracking_profile_b: walking alongside B, strict profile
  - CAM_cu_a_clean: Close-Up of A
  - CAM_cu_b_clean: Close-Up of B

Used for: exterior walk-and-talk dialogue, park strolls, open-field
conversations, "Aaron Sorkin but outside".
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
    add_master_smart, add_two_shot_smart, add_master, add_two_shot, USE_FOR, make_camera,
    add_cu_pair_smart,
)

META = {
    "archetype_id": "park_or_field_walking_2p",
    "version":      "1.0.0",
    "description":  "Two characters walking side-by-side outdoors. "
                    "Open space, unconstrained camera movement. "
                    "Both in mid-stride pose; Veo animates the walk. ",
    "num_actors":   2,
    "lighting_preset": "golden_hour",
    "room_size_m":  [30.0, 30.0, 10.0], # Very large open environment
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
            "zone_tags": ["single_standing", "in_corridor", "outdoor_seated"],
            "face_target": "",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "standing",
            "zone_tags": ["single_standing", "in_corridor", "outdoor_seated"],
            "face_target": "",
        },
    ],
    "hero_prop_surfaces": [],
}

# --- Geometry constants ---
ACTOR_X_LEFT     = -0.45
ACTOR_X_RIGHT    =  0.45
ACTOR_Y          =  0.0
WALK_FORWARD_Y   = +10.0

def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Outdoor environment - large ground plane
    ground_mat = make_mat("mat_grass", (0.30, 0.45, 0.20, 1.0))
    make_plane("Ground", (rw, rd), (0, 0, 0), (0, 0, 0), ground_mat)

    # 2. Lighting
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 3. Fixed props / dressing
    fixed = []
    
    # Add some trees scattered around to provide parallax during the tracking shots
    tree_positions = [
        ("TREE_01", -4.0, 5.0),
        ("TREE_02",  5.0, 8.0),
        ("TREE_03", -6.0, -3.0),
        ("TREE_04",  4.0, -5.0),
        ("TREE_05", -2.0, 12.0),
        ("TREE_06",  3.0, 15.0),
    ]
    
    for tree_id, tx, ty in tree_positions:
        tree = append_asset(props_lib, "tree", tree_id, (tx, ty, 0))
        if tree is None:
            tree = make_proxy(tree_id, (1.0, 1.0, 3.0), (tx, ty, 1.5))
        fixed.append({"id": tree_id, "asset_id": "tree", "location": [tx, ty, 0]})

    # 4. Actors - Mid-stride pose
    actors = []
    
    actor_a = append_asset(props_lib, "character_mid_stride", "ACTOR_A", (ACTOR_X_LEFT, ACTOR_Y, 0))
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.7), (ACTOR_X_LEFT, ACTOR_Y, 0.85))
        
    actor_b = append_asset(props_lib, "character_mid_stride", "ACTOR_B", (ACTOR_X_RIGHT, ACTOR_Y, 0))
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.7), (ACTOR_X_RIGHT, ACTOR_Y, 0.85))

    a_data = stand_actor(actor_a, (ACTOR_X_LEFT, ACTOR_Y), face_target=(ACTOR_X_LEFT, WALK_FORWARD_Y), posture="standing")
    b_data = stand_actor(actor_b, (ACTOR_X_RIGHT, ACTOR_Y), face_target=(ACTOR_X_RIGHT, WALK_FORWARD_Y), posture="standing")

    actors.append({"id": "ACTOR_A", "asset_id": "character_mid_stride",
                   "default_position": "walking_left",
                   "required": True, "posture": "standing"})
    actors.append({"id": "ACTOR_B", "asset_id": "character_mid_stride",
                   "default_position": "walking_right",
                   "required": True, "posture": "standing"})

    # 5. Cameras
    cameras = []
    eye_a = a_data["eye"]
    eye_b = b_data["eye"]
    sh_a = a_data["shoulder"]
    sh_b = b_data["shoulder"]

    center_x = (ACTOR_X_LEFT + ACTOR_X_RIGHT) / 2.0
    eye_z_avg = (eye_a.z + eye_b.z) / 2.0
    sh_z_avg = (sh_a.z + sh_b.z) / 2.0

    # 5a. Tracking Master (Wide, ahead, pulling back)
    # Open exterior allows for a very wide lens and deep background
    cam_master = make_camera("CAM_tracking_master",
                             location=(center_x, ACTOR_Y + 5.0, 1.5),
                             target=(center_x, ACTOR_Y, 1.0),
                             lens_mm=24.0, shot_type="WS", use_for=USE_FOR["master"], hide=[])
    cameras.append({"name": "CAM_tracking_master", "type": "WS", "use_for": USE_FOR["master"], "hide": [], "clean": False, "lens_mm": 24.0})

    # 5b. Tracking 2-Shots
    # Frontal (pulling back)
    cam_2shot_f = make_camera("CAM_tracking_2shot_front",
                              location=(center_x, ACTOR_Y + 2.5, eye_z_avg - 0.1),
                              target=(center_x, ACTOR_Y, eye_z_avg - 0.15),
                              lens_mm=35.0, shot_type="MS", use_for=USE_FOR["two_shot"], hide=[])
    cameras.append({"name": "CAM_tracking_2shot_front", "type": "MS", "use_for": USE_FOR["two_shot"], "hide": [], "clean": False, "lens_mm": 35.0})

    # Behind (following)
    cam_2shot_b = make_camera("CAM_tracking_2shot_behind",
                              location=(center_x, ACTOR_Y - 2.5, eye_z_avg),
                              target=(center_x, ACTOR_Y + 2.0, eye_z_avg),
                              lens_mm=35.0, shot_type="MS", use_for=["transition", "establishing"], hide=[])
    cameras.append({"name": "CAM_tracking_2shot_behind", "type": "MS", "use_for": ["transition", "establishing"], "hide": [], "clean": False, "lens_mm": 35.0})

    # 5c. Tracking MCUs (3/4 angle, ahead and outboard, pulling back)
    # For A (left side) -> camera is +X (right of A's forward line, looking back left at A)
    # Since they are walking side-by-side, a clean 3/4 frontal of A must be outboard (left of A)
    # Wait, A is at -0.45. To get a clean shot without B, we put the camera at X < -0.45.
    cam_mcu_a = make_camera("CAM_tracking_mcu_a",
                            location=(ACTOR_X_LEFT - 1.0, ACTOR_Y + 1.5, eye_a.z),
                            target=(ACTOR_X_LEFT, ACTOR_Y, eye_a.z - 0.1),
                            lens_mm=50.0, shot_type="MCU", use_for=USE_FOR["mcu_clean"], hide=["ACTOR_B:render+shadow"], clean=True)
    cameras.append({"name": "CAM_tracking_mcu_a", "type": "MCU", "use_for": USE_FOR["mcu_clean"], "hide": ["ACTOR_B:render+shadow"], "clean": True, "lens_mm": 50.0})

    # For B (right side) -> camera is +X (outboard right)
    cam_mcu_b = make_camera("CAM_tracking_mcu_b",
                            location=(ACTOR_X_RIGHT + 1.0, ACTOR_Y + 1.5, eye_b.z),
                            target=(ACTOR_X_RIGHT, ACTOR_Y, eye_b.z - 0.1),
                            lens_mm=50.0, shot_type="MCU", use_for=USE_FOR["mcu_clean"], hide=["ACTOR_A:render+shadow"], clean=True)
    cameras.append({"name": "CAM_tracking_mcu_b", "type": "MCU", "use_for": USE_FOR["mcu_clean"], "hide": ["ACTOR_A:render+shadow"], "clean": True, "lens_mm": 50.0})

    # 5d. Strict Profile Tracking (trucking alongside)
    # Camera trucks parallel to A
    cam_prof_a = make_camera("CAM_tracking_profile_a",
                             location=(ACTOR_X_LEFT - 2.0, ACTOR_Y, eye_a.z),
                             target=eye_a,
                             lens_mm=50.0, shot_type="MCU", use_for=USE_FOR["profile"], hide=["ACTOR_B:render+shadow"], clean=True)
    cameras.append({"name": "CAM_tracking_profile_a", "type": "MCU", "use_for": USE_FOR["profile"], "hide": ["ACTOR_B:render+shadow"], "clean": True, "lens_mm": 50.0})

    # Camera trucks parallel to B
    cam_prof_b = make_camera("CAM_tracking_profile_b",
                             location=(ACTOR_X_RIGHT + 2.0, ACTOR_Y, eye_b.z),
                             target=eye_b,
                             lens_mm=50.0, shot_type="MCU", use_for=USE_FOR["profile"], hide=["ACTOR_A:render+shadow"], clean=True)
    cameras.append({"name": "CAM_tracking_profile_b", "type": "MCU", "use_for": USE_FOR["profile"], "hide": ["ACTOR_A:render+shadow"], "clean": True, "lens_mm": 50.0})

    # 5e. Over-the-Shoulder Tracking
    # Since they are walking forward and occasionally turning heads inward to talk,
    # an OTS shot looks from slightly ahead and outboard, over the opposite shoulder.
    # Looking at A over B's shoulder: camera is ahead of B, pointing at A.
    cam_ots_a = make_camera("CAM_tracking_ots_a_over_b",
                            location=(ACTOR_X_RIGHT + 0.3, ACTOR_Y + 1.2, sh_b.z + 0.1),
                            target=(ACTOR_X_LEFT, ACTOR_Y, eye_a.z - 0.1),
                            lens_mm=50.0, shot_type="OTS", use_for=USE_FOR["ots"], hide=[])
    cameras.append({"name": "CAM_tracking_ots_a_over_b", "type": "OTS", "use_for": USE_FOR["ots"], "hide": [], "clean": False, "lens_mm": 50.0})

    # Looking at B over A's shoulder: camera is ahead of A, pointing at B.
    cam_ots_b = make_camera("CAM_tracking_ots_b_over_a",
                            location=(ACTOR_X_LEFT - 0.3, ACTOR_Y + 1.2, sh_a.z + 0.1),
                            target=(ACTOR_X_RIGHT, ACTOR_Y, eye_b.z - 0.1),
                            lens_mm=50.0, shot_type="OTS", use_for=USE_FOR["ots"], hide=[])
    cameras.append({"name": "CAM_tracking_ots_b_over_a", "type": "OTS", "use_for": USE_FOR["ots"], "hide": [], "clean": False, "lens_mm": 50.0})

    # 5f. Close-Ups (Clean CUs)
    add_cu_pair_smart(a_data, b_data, distance_m=0.7, cameras_out=cameras)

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
