"""
archetypes/walking_corridor_2p.py
==================================

Two characters walking side-by-side down a corridor — the canonical
walk-and-talk staging (Sorkin / West Wing / ER convention). Both
actors are in mid-stride pose; Veo animates the actual motion from
this static reference frame.

Layout (top-down, +Y north — corridor axis along Y):

         WALL (east, x=+1.5)                 ▲ +Y
    ┌──────────────────────────┐             │ walking
    │                          │             │ direction
    │                       ┌──┤  ← east-side
    │                       │  │     doorway
    │                       └──┤
    │                          │
    │       A   ●     ●   B    │   ← actors at Y=0,
    │       │    GAP    │      │     mid-stride
    │       └──┐     ┌──┘      │
    │          │     │         │
    │  ┌──┐                    │
    │  │  │                    │
    │  └──┤                    │  ← west-side doorway
    │                          │
    └──────────────────────────┘
         WALL (west, x=-1.5)

ACTOR_A on left (X=-0.40), ACTOR_B on right (X=+0.40), both facing
+Y. 0.80m apart — comfortable conversation distance for moving pair.

Coverage:
  - CAM_master: corridor establishing
  - CAM_tracking_2shot_front: ahead of pair, both faces visible
    (THE iconic walk-and-talk frame)
  - CAM_tracking_2shot_behind: behind pair, corridor stretches ahead
  - CAM_tracking_mcu_a: alongside-and-ahead of A, ¾ profile
  - CAM_tracking_mcu_b: alongside-and-ahead of B, ¾ profile
  - CAM_arrival_locked_low: low fixed angle, characters approach
  - CAM_departure_locked_high: high fixed angle, characters walk away
  - CAM_cu_a_clean: Close-Up of A
  - CAM_cu_b_clean: Close-Up of B

Used for: walk-and-talk dialogue, journey/transition beats, the
"thinking aloud while moving" scene, "explaining-while-walking"
exposition (procedural drama and political-drama convention).

DESIGN NOTES (Tier 3):
  - First archetype to use a mid-action pose asset. The character is
    a static snapshot of motion; Veo synthesizes the actual gait.
  - The corridor is parametric in length but otherwise minimally
    dressed — two doorways break up the wall planes, but the focal
    interest is the geometry (long, narrow) rather than the props.
"""

import math

from archetype_helpers import (
    append_asset, make_proxy, build_room_shell,
    apply_lighting_preset, lighting_preset_meta, make_area_light,
    snap_world,
    stand_actor,
    set_skip_environment, is_environment_skipped,
)
from ._camera_kit import (
    add_master, USE_FOR, make_camera,
    add_cu_pair_smart,
)


META = {
    "archetype_id": "walking_corridor_2p",
    "version":      "1.0.0",
    "description":  "Two characters walking side-by-side down a "
                    "corridor — the canonical walk-and-talk staging. "
                    "Both in mid-stride pose; Veo animates the walk. "
                    "Suited for journey beats, exposition-while-"
                    "moving, Sorkin-style continuous dialogue.",
    "num_actors":   2,
    "min_actors":   2,
    "lighting_preset": "cool_office",
    "room_size_m":  [3.0, 12.0, 2.7],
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
            "zone_tags": ["single_standing", "in_corridor"],
            "face_target": "",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "standing",
            "zone_tags": ["single_standing", "in_corridor"],
            "face_target": "",
        },
    ],
    "hero_prop_surfaces": [],
}

# --- Geometry constants ---
ACTOR_X_LEFT     = -0.40
ACTOR_X_RIGHT    =  0.40
ACTOR_Y          =  0.0    # midway along corridor
WALK_FORWARD_Y   = +5.0    # face_target — well ahead of actors

# Doorways on side walls — visual interest in the otherwise empty
# corridor. West doorway sits behind the actors (visible in
# forward-tracking shots). East doorway sits ahead (visible in
# behind-tracking shots).
WALL_X_W         = -1.50    # west wall surface (x = -room_width/2)
WALL_X_E         =  1.50    # east wall surface
DOOR_W_Y         = -3.0
DOOR_E_Y         = +3.0


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Corridor shell — institutional palette
    build_room_shell(rw, rd, rh,
                     floor_color=(0.55, 0.56, 0.58, 1.0),    # light gray
                     wall_color=(0.86, 0.85, 0.82, 1.0),     # off-white
                     ceiling_color=(0.92, 0.92, 0.90, 1.0))  # near-white

    # 2. Lighting — the kit's cool_office preset places lights at
    # positions designed for a square room (KeyLight at (0,0,2.8),
    # WindowLight at (3,0,1.8)) which leave the lights OUTSIDE a long
    # narrow corridor and produce a dark render. Override with three
    # ceiling-mounted area lights distributed along the corridor
    # length (like fluorescent strips). Same color/kelvin metadata as
    # cool_office, just relocated to fit the geometry.
    OFFICE_FLUORESCENT = (0.92, 0.95, 1.00)
    LIGHT_Z = rh - 0.10   # just below ceiling
    light_objs = []
    for label, ly in [("KeyLight",  -3.0),
                      ("CenterLight", 0.0),
                      ("FillLight",  +3.0)]:
        lt = make_area_light(label,
                             location=(0, ly, LIGHT_Z),
                             target=(0, ly, 0),    # downward
                             energy=400.0, size=1.6,
                             color=OFFICE_FLUORESCENT)
        light_objs.append(lt)
    lighting = lighting_preset_meta(META["lighting_preset"])

    # 3. Fixed props — two doorways on opposite side walls.
    #
    # The doorway asset is built with its "wall thickness" along Y
    # (10cm) and its "frame width" along X (90cm + frame). For doors
    # in a Y-running side wall, we rotate yaw=90° so wall thickness
    # aligns with X (perpendicular to the wall), and offset the
    # origin by 0.05m into the corridor so the doorway's outer face
    # is flush with the wall plane.
    fixed = []

    # West-side doorway (behind actors)
    door_w = append_asset(props_lib, "doorway", "DOOR_WEST",
                          (WALL_X_W + 0.05, DOOR_W_Y, 0),
                          yaw_deg=90)
    if door_w is None:
        door_w = make_proxy("DOOR_WEST", (0.10, 1.00, 2.05),
                            (WALL_X_W + 0.05, DOOR_W_Y, 1.025))
    fixed.append({"id": "DOOR_WEST", "asset_id": "doorway",
                  "location": [WALL_X_W + 0.05, DOOR_W_Y, 0],
                  "yaw_deg": 90})

    # East-side doorway (ahead of actors)
    door_e = append_asset(props_lib, "doorway", "DOOR_EAST",
                          (WALL_X_E - 0.05, DOOR_E_Y, 0),
                          yaw_deg=90)
    if door_e is None:
        door_e = make_proxy("DOOR_EAST", (0.10, 1.00, 2.05),
                            (WALL_X_E - 0.05, DOOR_E_Y, 1.025))
    fixed.append({"id": "DOOR_EAST", "asset_id": "doorway",
                  "location": [WALL_X_E - 0.05, DOOR_E_Y, 0],
                  "yaw_deg": 90})

    # 4. Actors — mid-stride, both facing +Y (walking direction).
    #    character_mid_stride origin is at floor level between the
    #    feet, so place at z=0.
    actors     = []
    actor_data = {}

    actor_a = append_asset(props_lib, "character_mid_stride",
                           "ACTOR_A",
                           (ACTOR_X_LEFT, ACTOR_Y, 0))
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.85),
                             (ACTOR_X_LEFT, ACTOR_Y, 0.93))

    actor_b = append_asset(props_lib, "character_mid_stride",
                           "ACTOR_B",
                           (ACTOR_X_RIGHT, ACTOR_Y, 0))
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.85),
                             (ACTOR_X_RIGHT, ACTOR_Y, 0.93))

    forward_pt = (0, WALK_FORWARD_Y, 0)
    a_data = stand_actor(actor_a,
                         location=(ACTOR_X_LEFT, ACTOR_Y, 0),
                         face_target=forward_pt,
                         posture="standing")
    b_data = stand_actor(actor_b,
                         location=(ACTOR_X_RIGHT, ACTOR_Y, 0),
                         face_target=forward_pt,
                         posture="standing")
    actor_data["ACTOR_A"] = a_data
    actor_data["ACTOR_B"] = b_data

    actors.append({"id": "ACTOR_A", "asset_id": "character_mid_stride",
                   "default_position": "left",
                   "role_hint": "walker_left",
                   "required": True, "posture": "standing"})
    actors.append({"id": "ACTOR_B", "asset_id": "character_mid_stride",
                   "default_position": "right",
                   "role_hint": "walker_right",
                   "required": True, "posture": "standing"})

    # 5. No hero prop — the walking IS the dramatic content
    hero_props = []

    # 6. Cameras
    cameras = []

    eye_a = a_data["eye"]
    eye_b = b_data["eye"]
    EYE_Z = (eye_a.z + eye_b.z) / 2.0   # ≈ 1.79 for character_mid_stride

    # --- Master: from south end of corridor, looking down its length.
    # Wide establishing — corridor geometry plus walking pair.
    add_master("CAM_master",
               location=(0, -rd/2 + 0.5, 1.80),
               target=(0, ACTOR_Y, EYE_Z - 0.15),
               lens_mm=24.0,
               cameras_out=cameras)

    # --- Tracking 2-shot from FRONT: camera ahead of the pair,
    # facing south (camera retreats as actors advance). Both faces
    # visible. The iconic walk-and-talk frame.
    #
    # 50mm at 3.0m → vertical extent 1.215m (per Blender's 20.25mm
    # vertical sensor at 16:9). Aim at EYE_Z - 0.10 puts heads in
    # upper portion, frame cuts at hip — clean Medium Shot of pair.
    cam_front = make_camera(
        "CAM_tracking_2shot_front",
        location=(0, ACTOR_Y + 3.0, EYE_Z - 0.05),
        target=(0, ACTOR_Y, EYE_Z - 0.10),
        lens_mm=50.0, shot_type="MS",
        use_for=["walk_and_talk", "two_shot_dialogue", "establishing"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_front.name, "type": "MS",
                    "use_for": ["walk_and_talk", "two_shot_dialogue",
                                "establishing"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_front.data.lens})

    # --- Tracking 2-shot from BEHIND: camera following the pair,
    # corridor stretches ahead. Sees backs of heads/shoulders.
    # Establishes "we're going somewhere together."
    cam_behind = make_camera(
        "CAM_tracking_2shot_behind",
        location=(0, ACTOR_Y - 2.5, 1.40),
        target=(0, ACTOR_Y, EYE_Z - 0.05),
        lens_mm=35.0, shot_type="MS",
        use_for=["journey", "establishing", "walk_and_talk"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_behind.name, "type": "MS",
                    "use_for": ["journey", "establishing", "walk_and_talk"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_behind.data.lens})

    # --- Tracking MCU on ACTOR_A: camera off the LEFT side, slightly
    # ahead of A. Three-quarter profile of A walking toward camera;
    # B is in the background on the far side, partially visible.
    #
    # Distance ≈ √(0.6² + 1.5²) = 1.62m. 50mm at 1.62m → 0.66m
    # vertical extent. Aim drop 0.10 puts eye at upper third.
    cam_mcu_a = make_camera(
        "CAM_tracking_mcu_a",
        location=(-1.0, ACTOR_Y + 1.5, EYE_Z),
        target=(eye_a.x, eye_a.y, eye_a.z - 0.10),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["walking_individual"],
        hide=["ACTOR_B:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_mcu_a.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["walking_individual"],
                    "hide": ["ACTOR_B:render+shadow"], "clean": True,
                    "lens_mm": cam_mcu_a.data.lens})

    # --- Tracking MCU on ACTOR_B: mirror of MCU A.
    cam_mcu_b = make_camera(
        "CAM_tracking_mcu_b",
        location=(+1.0, ACTOR_Y + 1.5, EYE_Z),
        target=(eye_b.x, eye_b.y, eye_b.z - 0.10),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["walking_individual"],
        hide=["ACTOR_A:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_mcu_b.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["walking_individual"],
                    "hide": ["ACTOR_A:render+shadow"], "clean": True,
                    "lens_mm": cam_mcu_b.data.lens})

    # --- Locked-off arrival, low angle: characters approach the
    # camera. Camera fixed at low height (0.6m, knee/hip level),
    # off-center, far end of corridor. Heroic upward angle — common
    # for "characters arrive on a mission" scene transitions.
    cam_arrival = make_camera(
        "CAM_arrival_locked_low",
        location=(-0.3, ACTOR_Y + 4.0, 0.60),
        target=(0, ACTOR_Y, 1.40),
        lens_mm=35.0, shot_type="MS",
        use_for=["scene_transition", "arrival", "heroic"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_arrival.name, "type": "MS",
                    "use_for": ["scene_transition", "arrival", "heroic"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_arrival.data.lens})

    # --- Locked-off departure, high angle: characters walk away,
    # camera fixed near ceiling looking down the corridor after them.
    # "End of conversation" / "they continue without us" beat.
    cam_departure = make_camera(
        "CAM_departure_locked_high",
        location=(0, ACTOR_Y - 4.0, 2.40),
        target=(0, ACTOR_Y + 3.0, 1.20),
        lens_mm=35.0, shot_type="WS",
        use_for=["scene_transition", "departure", "journey"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_departure.name, "type": "WS",
                    "use_for": ["scene_transition", "departure", "journey"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_departure.data.lens})

    # Close-Ups (Clean CUs)
    add_cu_pair_smart(a_data, b_data, distance_m=0.7, cameras_out=cameras)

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
