"""
archetypes/stairwell_encounter.py
==================================

Two characters meet on the stairs of a stairwell — both bodies on
the steps themselves, at different elevations. The visual signature
is vertical separation between two upright actors with horizontal
constraint added by the stairwell walls and the stair geometry
between them. Distinct from `vertical_separation_2p` (balcony /
landing) which puts one actor on a flat platform and the other
elsewhere — here, BOTH actors are mid-flight on the stairs, posture
identical, but feet at different step heights.

Suited for:
    - The chance encounter (descender meets ascender, both pause)
    - The confrontation (the higher figure has the literal high
      ground; power dynamic baked into the geometry)
    - The pursuit pause (one fleeing up, one chasing, the moment
      before the next move)
    - The intimate moment in a narrow vertical space
    - The "you can't get past me" blocking gesture

Layout (side view, looking from +X):

         CEILING (z=5.0)
   ┌─────────────────────────────────┐
   │                                 │
   │              ┌─upper landing──┐ │ z=2.16
   │              │                │ │
   │            ┌─┘ [ACTOR_A]      │ │ ← step 7 tread (z=1.44)
   │          ┌─┘                  │ │     facing -Y, looking down
   │        ┌─┘                    │ │     at B
   │      ┌─┘                      │ │
   │    ┌─┘                        │ │
   │  ┌─┘   [ACTOR_B]              │ │ ← step 3 tread (z=0.72)
   │┌─┘                            │ │     facing +Y, looking up
   │┘                              │ │     at A
   │                                 │ z=0
   └─────────────────────────────────┘
        -3.0 ──── 0 ──── +3.0  (Y axis)

ACTOR_A is on step 7 (upper position), facing -Y (toward B). ACTOR_B
is on step 3 (lower position), facing +Y (toward A). Four-step
separation gives 0.72m vertical and 1.12m horizontal between feet —
1.20m eye-to-eye 3D distance. Close enough to feel charged, far
enough that they're not literally face-to-face.

The stairs themselves are 12 steps with 0.18m rise and 0.28m run
(typical residential), 1.20m wide. Total height 2.16m, total length
3.36m. Lower floor at z=0 (stairs start), upper landing at z=2.16
(stairs end).

Coverage philosophy:
    - WIDE master from below — camera at lower floor eye-level,
      looking up the stairs. The "looking up at the figure on
      the stairs" register, intrinsic to the archetype's power
      dynamics
    - WIDE master from above — camera on upper landing eye-level,
      looking down. The reverse perspective; A's POV territory
    - OTS A → B — over upper actor's shoulder looking down at
      lower actor. Foreground shoulder + descending stairs as
      the spatial signature
    - OTS B → A — over lower actor's shoulder looking up at upper
      actor. Inverse of A→B; the climbing stairs as foreground
    - MCU CLEAN A — from B's eye level, low angle on A (looking
      up at the threatening figure). Iconic confrontation framing
    - MCU CLEAN B — from A's eye level, high angle on B (looking
      down on the lesser figure). The reverse
    - CAM_cu_a_clean: Close-Up of A
    - CAM_cu_b_clean: Close-Up of B
    - PROFILE SIDE — from outside the stairwell (east wall is
      backface-culled for outside-camera views), captures the
      stair geometry and both actors in profile

DESIGN NOTES:
    - Stairs are modeled as 12 cumulative box "steps" — each step
      is a solid box from z=0 up to its tread top. Adjacent boxes
      overlap in z (each wider step contains all narrower ones
      below). This gives a stepped wedge shape from the side
      without needing stringers or undersides.
    - Upper landing is a separate thin slab at z=2.16 extending
      from the top of the stairs to the room's north wall.
    - Side walls and back wall are provided by build_room_shell.
      Wall_East and Wall_West use backface_culling, so outside-
      room cameras (like CAM_profile_side) see through them
      automatically — no explicit hide.
    - Lighting: cool_naturalistic preset positions don't fit a
      narrow vertical stairwell, so lighting is hand-placed —
      a daylight source from the upper landing direction (window
      implied) plus a softer lower fill, both cool-tinted.
"""

import math

from mathutils import Vector

from archetype_helpers import (
    append_asset, make_proxy,
    build_room_shell, make_box, make_mat,
    make_area_light, lighting_preset_meta,
    snap_world,
    stand_actor,
    set_skip_environment, is_environment_skipped,
)
from ._camera_kit import (
    add_master, USE_FOR, make_camera, add_cu_pair,
)


META = {
    "archetype_id": "stairwell_encounter",
    "version":      "1.0.0",
    "description":  "Two characters meet on the stairs of a "
                    "stairwell, both upright on the steps themselves "
                    "at different elevations. Vertical separation as "
                    "the dramatic geometry: the higher figure has "
                    "the literal high ground. Suited for chance "
                    "encounters, confrontations, pursuit pauses, "
                    "intimate moments in narrow vertical space.",
    "num_actors":   2,
    "min_actors":   2,    # the geometry collapses without both
    "lighting_preset": "cool_naturalistic",
    "room_size_m":  [1.40, 6.50, 5.00],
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
            "zone_tags": ["single_standing", "seated_at_bar", "in_corridor"],
            "face_target": "",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "standing",
            "zone_tags": ["single_standing", "seated_at_bar", "in_corridor"],
            "face_target": "",
        },
    ],
    "hero_prop_surfaces": [],
}

# --- Stair geometry ---
STAIR_W   = 1.20    # width of stair flight (X)
STAIR_RUN = 0.28    # depth of each step (Y dimension)
STAIR_RISE = 0.18   # height of each step (Z)
N_STEPS   = 12      # total number of steps
STAIR_LEN_Y = N_STEPS * STAIR_RUN    # 3.36m total
STAIR_TOP_Z = N_STEPS * STAIR_RISE   # 2.16m total

# Stairs centered on origin in Y axis: y range [-1.68, +1.68]
STAIR_Y_START = -STAIR_LEN_Y / 2     # -1.68 (bottom of flight)
STAIR_Y_END   = +STAIR_LEN_Y / 2     # +1.68 (top of flight)

# Upper landing extends from stair top to north wall area
LANDING_Y_START = STAIR_Y_END        # +1.68
LANDING_Y_END   = +3.0
LANDING_LEN_Y   = LANDING_Y_END - LANDING_Y_START    # 1.32

# Actor positions — both on stairs, 4 steps apart
STEP_INDEX_A = 7    # upper actor
STEP_INDEX_B = 3    # lower actor


def _step_tread_y_center(step_index: int) -> float:
    """World y of the center of step `step_index`'s tread."""
    return STAIR_Y_START + (step_index + 0.5) * STAIR_RUN


def _step_tread_z(step_index: int) -> float:
    """World z of the top surface of step `step_index`'s tread."""
    return (step_index + 1) * STAIR_RISE


ACTOR_A_POS = (0.0, _step_tread_y_center(STEP_INDEX_A),
               _step_tread_z(STEP_INDEX_A))
ACTOR_B_POS = (0.0, _step_tread_y_center(STEP_INDEX_B),
               _step_tread_z(STEP_INDEX_B))


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Room shell — stairwell enclosure
    build_room_shell(rw, rd, rh,
                     floor_color=(0.32, 0.30, 0.28, 1.0),     # concrete-ish
                     wall_color=(0.65, 0.65, 0.62, 1.0),      # institutional gray
                     ceiling_color=(0.78, 0.78, 0.76, 1.0))

    # 2. Stair steps — each step is a solid box from floor up to its
    # tread top. Boxes overlap in z (later steps contain volume of
    # earlier steps), forming a stepped wedge shape from the side.
    step_mat = make_mat("mat_step", (0.50, 0.48, 0.45, 1.0),
                        roughness=0.80)
    fixed = []
    for i in range(N_STEPS):
        step_top_z = _step_tread_z(i)
        step_y_ctr = _step_tread_y_center(i)
        make_box(f"Step_{i:02d}",
                 (STAIR_W, STAIR_RUN, step_top_z),
                 (0, step_y_ctr, step_top_z / 2),
                 step_mat)
        fixed.append({
            "id": f"Step_{i:02d}", "asset_id": "_inline_box",
            "location": [0, step_y_ctr, step_top_z / 2],
        })

    # 3. Upper landing — thin slab at z = STAIR_TOP_Z extending from
    # top of stairs to north wall area
    landing_mat = make_mat("mat_landing", (0.42, 0.40, 0.37, 1.0),
                           roughness=0.85)
    LANDING_Y_CTR = (LANDING_Y_START + LANDING_Y_END) / 2
    make_box("UpperLanding",
             (STAIR_W, LANDING_LEN_Y, 0.10),
             (0, LANDING_Y_CTR, STAIR_TOP_Z - 0.05),
             landing_mat)
    fixed.append({
        "id": "UpperLanding", "asset_id": "_inline_box",
        "location": [0, LANDING_Y_CTR, STAIR_TOP_Z - 0.05],
    })

    # 4. Lighting — hand-placed for the stairwell's vertical
    # geometry. cool_naturalistic preset positions don't fit a
    # narrow tall space; substitute custom lights tagged with the
    # same metadata.
    make_area_light(
        "TopLanding_Daylight",
        location=(0, +3.20, 4.50),
        target=(0, +1.0, 2.50),
        energy=400.0, size=2.0,
        color=(0.92, 0.95, 1.00))    # cool natural daylight
    make_area_light(
        "BottomLanding_Fill",
        location=(0, -3.20, 4.20),
        target=(0, -1.0, 2.00),
        energy=180.0, size=1.50,
        color=(0.88, 0.92, 1.00))
    make_area_light(
        "Side_Window",
        # Just inside the west wall (at x=-0.70, light at x=-0.65)
        # so light actually reaches the room interior. An earlier
        # position at x=-1.50 was OUTSIDE the wall and got blocked.
        location=(-0.65, 0, 3.50),
        target=(0, 0, 2.0),
        energy=120.0, size=1.50,
        color=(0.95, 0.97, 1.00))

    lighting = lighting_preset_meta(META["lighting_preset"])

    # 5. Actors — both on stairs, facing each other
    actors     = []
    actor_data = {}

    # ACTOR_A on upper step, facing DOWN at B
    actor_a = append_asset(props_lib, "character_standing",
                           "ACTOR_A", ACTOR_A_POS)
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.85),
                             (ACTOR_A_POS[0], ACTOR_A_POS[1],
                              ACTOR_A_POS[2] + 0.93))
    a_data = stand_actor(
        actor_a,
        location=ACTOR_A_POS,
        face_target=(ACTOR_B_POS[0], ACTOR_B_POS[1],
                     ACTOR_B_POS[2] + 1.79),
        posture="standing")
    actor_data["ACTOR_A"] = a_data
    actors.append({
        "id": "ACTOR_A", "asset_id": "character_standing",
        "default_position": "upper_step",
        "role_hint": "high_ground",
        "required": True, "posture": "standing",
    })

    # ACTOR_B on lower step, facing UP at A
    actor_b = append_asset(props_lib, "character_standing",
                           "ACTOR_B", ACTOR_B_POS)
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.85),
                             (ACTOR_B_POS[0], ACTOR_B_POS[1],
                              ACTOR_B_POS[2] + 0.93))
    b_data = stand_actor(
        actor_b,
        location=ACTOR_B_POS,
        face_target=(ACTOR_A_POS[0], ACTOR_A_POS[1],
                     ACTOR_A_POS[2] + 1.79),
        posture="standing")
    actor_data["ACTOR_B"] = b_data
    actors.append({
        "id": "ACTOR_B", "asset_id": "character_standing",
        "default_position": "lower_step",
        "role_hint": "low_ground",
        "required": True, "posture": "standing",
    })

    # 6. No hero prop
    hero_props = []

    # 7. Cameras
    cameras = []

    a_eye = actor_data["ACTOR_A"]["eye"]
    b_eye = actor_data["ACTOR_B"]["eye"]

    # Action midpoint (between actors' eyes) — used as default
    # framing target for masters
    action_mid_y = (a_eye.y + b_eye.y) / 2
    action_mid_z = (a_eye.z + b_eye.z) / 2

    # --- CAM_master_low_from_below: camera at lower floor eye
    # level, looking up the stairs at the encounter. The iconic
    # "looking up at the figure on the stairs" composition.
    #
    # Camera (0, -2.30, 1.65) — south of stair foot, standing
    # eye level. Target: action midpoint (~y=-0.14, z=2.87).
    # Distance ~2.48m. 35mm vertical 1.43m. Captures both actors
    # with stairs receding upward.
    cam_master_low = make_camera(
        "CAM_master_low_from_below",
        location=(0, -2.30, 1.65),
        target=(0, action_mid_y, action_mid_z),
        lens_mm=35.0, shot_type="WS",
        use_for=USE_FOR["master"] + ["low_angle_up_stairs",
                                     "vertical_separation"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_master_low.name, "type": "WS",
                    "use_for": list(USE_FOR["master"]) +
                               ["low_angle_up_stairs",
                                "vertical_separation"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_master_low.data.lens})

    # --- CAM_master_high_from_above: camera on upper landing eye
    # level, looking down at the encounter. Reverse perspective
    # of master_low — A's POV territory.
    #
    # Camera (0, +2.50, STAIR_TOP_Z + 1.65) — on upper landing,
    # standing eye level. Target: action midpoint.
    cam_master_high = make_camera(
        "CAM_master_high_from_above",
        location=(0, +2.50, STAIR_TOP_Z + 1.65),
        target=(0, action_mid_y, action_mid_z),
        lens_mm=35.0, shot_type="WS",
        use_for=USE_FOR["master"] + ["high_angle_down_stairs",
                                     "vertical_separation"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_master_high.name, "type": "WS",
                    "use_for": list(USE_FOR["master"]) +
                               ["high_angle_down_stairs",
                                "vertical_separation"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_master_high.data.lens})

    # --- CAM_ots_a_to_b: over A's right shoulder looking down at
    # B. A faces -Y (yaw=180), so A's right shoulder is at world
    # x=-0.21 (local +X rotates to world -X). "Behind" A is in
    # world +Y direction.
    #
    # Two geometric requirements drive the camera placement here:
    #   1) The camera-to-target line must CLEAR A's body. A's torso
    #      is at x range ±0.20, plus right arm cylinder extending
    #      to x≈-0.255. Camera at x=-0.45 puts the line at A's
    #      depth (y=0.42) at x=-0.30 — clears body+arm by 0.05m.
    #      An earlier x=-0.21 attempt — directly behind shoulder,
    #      same x — had the camera-to-target line passing through
    #      A's torso, with shoulder filling the entire frame.
    #   2) The shoulder must appear at the FRAME EDGE, not center.
    #      At distance 0.58m and 70mm lens, the shoulder's lateral
    #      offset from aim line (0.13m) is at ~87% of frame
    #      half-width (0.149m) — visible at edge as foreground
    #      occlusion, not filling the entire frame.
    #
    # A's right shoulder world: (-0.21, 0.42, 2.97). Camera 0.50m
    # behind shoulder (+Y world) and 0.18m up, plus 0.24m outboard
    # (-X world) to satisfy both geometric requirements above.
    cam_ots_a = make_camera(
        "CAM_ots_a_to_b",
        location=(-0.45, ACTOR_A_POS[1] + 0.50,
                  ACTOR_A_POS[2] + 1.53 + 0.18),
        target=(b_eye.x, b_eye.y, b_eye.z - 0.20),
        lens_mm=70.0, shot_type="MCU",
        use_for=USE_FOR["ots"] + ["looking_down",
                                  "stair_geometry"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_ots_a.name, "type": "MCU",
                    "use_for": list(USE_FOR["ots"]) +
                               ["looking_down", "stair_geometry"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_ots_a.data.lens})

    # --- CAM_ots_b_to_a: over B's right shoulder looking up at A.
    # B faces +Y (yaw=0), so B's right shoulder is at world x=+0.21.
    # "Behind" B is in world -Y direction. Same geometric
    # constraints as ots_a_to_b — camera offset 0.24m outboard
    # (+X world) and 0.50m back to clear B's body and frame
    # the shoulder properly.
    #
    # B's right shoulder world: (+0.21, -0.70, 2.25).
    cam_ots_b = make_camera(
        "CAM_ots_b_to_a",
        location=(+0.45, ACTOR_B_POS[1] - 0.50,
                  ACTOR_B_POS[2] + 1.53 + 0.18),
        target=(a_eye.x, a_eye.y, a_eye.z - 0.20),
        lens_mm=70.0, shot_type="MCU",
        use_for=USE_FOR["ots"] + ["looking_up",
                                  "stair_geometry"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_ots_b.name, "type": "MCU",
                    "use_for": list(USE_FOR["ots"]) +
                               ["looking_up", "stair_geometry"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_ots_b.data.lens})

    # --- CAM_mcu_a_low_angle: clean MCU on A from B's eye level,
    # looking up. Iconic "looking up at the threatening figure"
    # framing. B hidden so A reads cleanly.
    #
    # Camera at (0, -0.50, b_eye.z) — at B's eye level, just
    # ahead of B (toward A). Target A's eye. Distance ~1.11m.
    # 50mm vertical 0.45m. MCU.
    cam_mcu_a = make_camera(
        "CAM_mcu_a_low_angle",
        location=(0, b_eye.y + 0.12, b_eye.z),
        target=(a_eye.x, a_eye.y, a_eye.z),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["low_angle",
                                        "looking_up",
                                        "stair_geometry"],
        hide=["ACTOR_B:render+shadow"], clean=True,
    )
    cameras.append({"name": cam_mcu_a.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["low_angle", "looking_up",
                                "stair_geometry"],
                    "hide": ["ACTOR_B:render+shadow"], "clean": True,
                    "lens_mm": cam_mcu_a.data.lens})

    # --- CAM_mcu_b_high_angle: clean MCU on B from A's eye level,
    # looking down. The reverse — looking down on the lesser figure.
    # A hidden so B reads cleanly.
    cam_mcu_b = make_camera(
        "CAM_mcu_b_high_angle",
        location=(0, a_eye.y - 0.12, a_eye.z),
        target=(b_eye.x, b_eye.y, b_eye.z),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["high_angle",
                                        "looking_down",
                                        "stair_geometry"],
        hide=["ACTOR_A:render+shadow"], clean=True,
    )
    cameras.append({"name": cam_mcu_b.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["high_angle", "looking_down",
                                "stair_geometry"],
                    "hide": ["ACTOR_A:render+shadow"], "clean": True,
                    "lens_mm": cam_mcu_b.data.lens})

    # --- CAM_profile_side: from outside the east wall, both actors
    # in profile against the stair geometry.
    #
    # IMPORTANT: backface culling is a viewport-only behavior in
    # many render engines (Cycles renders backface-culled materials
    # as opaque). To actually see through the east wall during
    # render, we explicitly hide Wall_East. The Ceiling is also
    # hidden because the camera at z=2.20 looking down at
    # action_mid_z is below the ceiling but its view extends up
    # past the ceiling line at frame top edges.
    #
    # Camera (+1.50, 0, 2.20) — east of stairs, mid-stair midpoint
    # in y, mid-encounter height. Target action midpoint.
    cam_profile = make_camera(
        "CAM_profile_side",
        location=(+1.50, action_mid_y, 2.20),
        target=(0, action_mid_y, action_mid_z),
        lens_mm=35.0, shot_type="MS",
        use_for=USE_FOR["two_shot"] + ["profile",
                                       "stair_geometry",
                                       "vertical_separation"],
        hide=["Wall_East:render+shadow",
              "Ceiling:render+shadow"], clean=False,
    )
    cameras.append({"name": cam_profile.name, "type": "MS",
                    "use_for": list(USE_FOR["two_shot"]) +
                               ["profile", "stair_geometry",
                                "vertical_separation"],
                    "hide": ["Wall_East:render+shadow",
                             "Ceiling:render+shadow"],
                    "clean": False,
                    "lens_mm": cam_profile.data.lens})


    # --- Close-Ups (Clean CUs)
    a_cu_pos = a_eye + (Vector((0, b_eye.y + 0.12, b_eye.z)) - a_eye) * 0.60
    b_cu_pos = b_eye + (Vector((0, a_eye.y - 0.12, a_eye.z)) - b_eye) * 0.60
    add_cu_pair(
        actor_a_id="ACTOR_A", actor_b_id="ACTOR_B",
        a_pos=a_cu_pos, a_target=Vector((a_eye.x, a_eye.y, a_eye.z - 0.08)),
        b_pos=b_cu_pos, b_target=Vector((b_eye.x, b_eye.y, b_eye.z - 0.08)),
        lens_mm=50.0, cameras_out=cameras
    )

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
