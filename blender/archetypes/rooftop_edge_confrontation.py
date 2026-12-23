"""
archetypes/rooftop_edge_confrontation.py
=========================================

Two characters on the rooftop of a tall building, near the edge.
The canonical "elevated confrontation" — one character has their back
to the void; the other is advancing or holding a position. The drop
beyond the parapet is the third character of the scene.

Layout (top-down, +Y north — back of roof at +Y, parapet/edge at -Y):

         ┌────────────────────────────────────────┐
         │                                        │
         │              [vent]    ┌─────────┐     │   ← y = +2 to +2.75
         │  [-2.5,+1.5]           │ access  │     │     access stair-house
         │                        │  [door] │     │     (door faces -Y)
         │                        └────╥────┘     │
         │                              [HVAC]    │   ← y = +1
         │                              [+2.5,    │
         │                               +1.0]    │
         │                                        │
         │              [B]                       │   ← y = -1.4
         │              ↓                         │     (advancing,
         │              ↓ confrontation axis      │      faces -Y)
         │              ↑                         │
         │              [A]                       │   ← y = -2.7
         │              ↑ (cornered, faces +Y)    │
         │                                        │
         │ ════════════════════════════════════   │   ← y = -3.0
         │              (parapet, 0.40m)          │
         └────────────────────────────────────────┘
                       │
                       │  ↓↓↓ building facade ↓↓↓
                       │  (vertical wall going down
                       │   from rooftop to z=-15)
                       │
                       ▼ void

A is at y=-2.70 (just 0.30m from the parapet); B is at y=-1.40 (1.30m
from A). They face each other along the Y axis. A's back is to the
drop. The dramatic question is whether B will close the remaining
1.60m to push A over, or whether A can find a way past B.

The building facade is modeled as a vertical plane going from z=0
down to z=-15, so the vertigo-down camera renders something
(the wall of the building below) rather than empty world background.

Coverage philosophy:
    - WIDE establishing — both actors visible against the sky and
      the parapet line, "epic" scale
    - MCU each direction — clean tight on each face (the cornered
      face of A, the implacable face of B)
    - CAM_cu_a_clean: Close-Up of A
    - CAM_cu_b_clean: Close-Up of B
    - OTS B → A (with the parapet visible behind A, the void implied
      in the deep background) — visual stakes maxed
    - OTS A → B from the void (camera floats beyond the parapet,
      looking BACK at the rooftop). Only achievable with cranes/drones
      in physical production; trivial in our digital reference
    - LOW ANGLE HEROIC — both actors silhouetted against open sky
      from a low angle. The "mythic / final" register
    - VERTIGO DOWN — over the parapet, looking straight down the
      side of the building. Establishes the lethal stakes

DESIGN NOTES:
    - The facade is a single vertical plane at y=-3.04 going from
      z=0 to z=-15. It's not a "real" building — just enough geometry
      that the over-the-edge cameras render a wall going down. Veo
      can interpret this as building wall + city below + sky as
      appropriate to the script's setting.
    - Lighting preset is `golden_hour` (warm sun + cool sky shadow).
      This is the most cinematically useful default — sunset
      confrontations are a rooftop-archetype staple. Scripts needing
      noir-night or harsh-noon override the preset at scene-realization
      time.
    - HVAC unit and vent pipe are environmental dressing (depth cues
      for cameras with parallax). Placed away from the action axis
      so they don't compete for attention.
    - 2-actor v1. Larger configurations (a posse vs. the hero, a
      group of mourners) would be different archetypes. The 1-vs-1
      confrontation is the canonical case.
    - Parapet at 0.40m is intentionally LOW — knee-height, not
      protective. A character backed against it is in immediate
      physical danger. Some real building parapets are 1.0–1.2m
      (code-required); the dramatic version is shorter for visible
      stakes.
"""

import math

from archetype_helpers import (
    append_asset, make_proxy,
    make_box, make_plane, make_mat,
    apply_lighting_preset,
    snap_world,
    stand_actor,
    set_skip_environment, is_environment_skipped,
)
from ._camera_kit import (
    add_master, USE_FOR, make_camera,
    add_cu_pair_smart,
)


META = {
    "archetype_id": "rooftop_edge_confrontation",
    "version":      "1.0.0",
    "description":  "Two characters on a rooftop near the edge; one "
                    "with their back to the parapet, the other "
                    "advancing or holding position. The drop is the "
                    "third character. Suited for climactic chases, "
                    "philosophical-leap moments, fugitive cornered "
                    "beats, or any scene where the dramatic stakes "
                    "are 'lethal Z-axis.'",
    "num_actors":   2,
    "min_actors":   2,
    "lighting_preset": "golden_hour",
    "room_size_m":  [8.0, 6.0, 4.0],    # roof footprint; height nominal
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
            "zone_tags": ["single_standing"],
            "face_target": "",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "standing",
            "zone_tags": ["single_standing"],
            "face_target": "",
        },
    ],
    "hero_prop_surfaces": [],
}

# --- Geometry constants ---
ROOF_W = 8.0
ROOF_D = 6.0
ROOF_CENTER_Y = 0.0    # roof spans y = -3 to +3
EDGE_Y = -3.0          # south edge (where parapet/drop is)

PARAPET_H = 0.40
PARAPET_T = 0.20

FACADE_DEPTH = 15.0    # building wall extends from z=0 down to z=-15

# Actors
ACTOR_A_POS = (-0.30, -2.70, 0)    # cornered, back to parapet
ACTOR_B_POS = (-0.30, -1.40, 0)    # advancing

# Roof dressing
HVAC_POS  = (+2.5, +1.0, 0)
HVAC_SIZE = (1.00, 0.80, 0.80)
VENT_POS  = (-2.5, +1.5, 0)
VENT_SIZE = (0.30, 0.30, 1.20)

# Roof stair-house — visible "how they got up here" anchor.
# Placed back-center; door faces -Y so it points toward the action.
ACCESS_POS  = (0.0, +2.0, 0)
ACCESS_SIZE = (2.00, 1.50, 2.40)
DOOR_W = 0.85
DOOR_H = 2.00
DOOR_T = 0.05


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Roof surface — flat plane at z=0
    roof_mat = make_mat("mat_roof",  (0.32, 0.30, 0.28, 1.0),
                        roughness=0.85)
    make_plane("RoofSurface",
               (rw, rd),
               (0, 0, 0), (0, 0, 0),
               roof_mat)

    # 2. Parapet (low wall along south edge)
    parapet_mat = make_mat("mat_parapet", (0.40, 0.38, 0.34, 1.0),
                           roughness=0.80)
    make_box("Parapet",
             (rw, PARAPET_T, PARAPET_H),
             (0, EDGE_Y + PARAPET_T / 2, PARAPET_H / 2),
             parapet_mat)

    # 3. Building facade — vertical plane below the edge, going down.
    # Plane normal points to -Y (so visible from south of parapet
    # where the over-the-edge cameras live). Default plane normal is
    # +Z; rotation -90° around X gives normal at +Y; we want -Y so
    # rotate +90° around X (gives normal at -Y).
    facade_mat = make_mat("mat_facade", (0.34, 0.34, 0.36, 1.0),
                          roughness=0.65)
    make_plane("BuildingFacade",
               (rw, FACADE_DEPTH),
               (0, EDGE_Y - 0.04, -FACADE_DEPTH / 2),
               (math.radians(90), 0, 0),
               facade_mat)

    # 4. Roof dressing — HVAC unit + vent pipe (environmental,
    # provide foreground/parallax depth cues for various cameras)
    hvac_mat = make_mat("mat_hvac", (0.50, 0.50, 0.52, 1.0),
                        roughness=0.50)
    make_box("HVACUnit",
             HVAC_SIZE,
             (HVAC_POS[0], HVAC_POS[1], HVAC_SIZE[2] / 2),
             hvac_mat)

    vent_mat = make_mat("mat_vent", (0.36, 0.36, 0.38, 1.0),
                        roughness=0.60)
    make_box("VentPipe",
             VENT_SIZE,
             (VENT_POS[0], VENT_POS[1], VENT_SIZE[2] / 2),
             vent_mat)

    # Roof stair-house — body + door slab. The body is a single
    # closed box; the "door" is a thin contrasting slab pressed
    # against the south face. Keeps the geometry trivial while
    # giving Veo a clear "this is a doorway" visual cue.
    access_body_mat = make_mat("mat_access_body",
                               (0.42, 0.40, 0.38, 1.0), roughness=0.75)
    make_box("AccessBody",
             ACCESS_SIZE,
             (ACCESS_POS[0], ACCESS_POS[1], ACCESS_SIZE[2] / 2),
             access_body_mat)

    access_door_mat = make_mat("mat_access_door",
                               (0.18, 0.18, 0.20, 1.0), roughness=0.40)
    make_box("AccessDoor",
             (DOOR_W, DOOR_T, DOOR_H),
             (ACCESS_POS[0],
              ACCESS_POS[1] - ACCESS_SIZE[1] / 2 - DOOR_T / 2,
              DOOR_H / 2),
             access_door_mat)

    # 5. Lighting — golden_hour (warm low sun + cool sky shadow)
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 6. Fixed props log
    fixed = [
        {"id": "RoofSurface",     "asset_id": "_inline_plane",
         "location": [0, 0, 0]},
        {"id": "Parapet",         "asset_id": "_inline_box",
         "location": [0, EDGE_Y + PARAPET_T / 2, PARAPET_H / 2]},
        {"id": "BuildingFacade",  "asset_id": "_inline_plane",
         "location": [0, EDGE_Y - 0.04, -FACADE_DEPTH / 2]},
        {"id": "HVACUnit",        "asset_id": "_inline_box",
         "location": [HVAC_POS[0], HVAC_POS[1], HVAC_SIZE[2] / 2]},
        {"id": "VentPipe",        "asset_id": "_inline_box",
         "location": [VENT_POS[0], VENT_POS[1], VENT_SIZE[2] / 2]},
        {"id": "AccessBody",      "asset_id": "_inline_box",
         "location": [ACCESS_POS[0], ACCESS_POS[1],
                      ACCESS_SIZE[2] / 2]},
        {"id": "AccessDoor",      "asset_id": "_inline_box",
         "location": [ACCESS_POS[0],
                      ACCESS_POS[1] - ACCESS_SIZE[1] / 2 - DOOR_T / 2,
                      DOOR_H / 2]},
    ]

    # 7. Actors
    actors     = []
    actor_data = {}

    # ACTOR_A — cornered, back to parapet, faces +Y (toward B)
    actor_a = append_asset(props_lib, "character_standing",
                           "ACTOR_A", ACTOR_A_POS)
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.85),
                             (ACTOR_A_POS[0], ACTOR_A_POS[1], 0.93))
    a_data = stand_actor(
        actor_a,
        location=ACTOR_A_POS,
        face_target=(ACTOR_B_POS[0], ACTOR_B_POS[1], 1.65),
        posture="standing")
    actor_data["ACTOR_A"] = a_data
    actors.append({
        "id": "ACTOR_A", "asset_id": "character_standing",
        "default_position": "near_edge",
        "role_hint": "cornered",
        "required": True, "posture": "standing",
    })

    # ACTOR_B — advancing, faces -Y (toward A and the edge)
    actor_b = append_asset(props_lib, "character_standing",
                           "ACTOR_B", ACTOR_B_POS)
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.85),
                             (ACTOR_B_POS[0], ACTOR_B_POS[1], 0.93))
    b_data = stand_actor(
        actor_b,
        location=ACTOR_B_POS,
        face_target=(ACTOR_A_POS[0], ACTOR_A_POS[1], 1.65),
        posture="standing")
    actor_data["ACTOR_B"] = b_data
    actors.append({
        "id": "ACTOR_B", "asset_id": "character_standing",
        "default_position": "advancing",
        "role_hint": "aggressor",
        "required": True, "posture": "standing",
    })

    # 8. No hero prop — the drop IS the dramatic content
    hero_props = []

    # 9. Cameras
    cameras = []

    a_eye = a_data["eye"]
    b_eye = b_data["eye"]

    # --- CAM_master_skyline: from north-east corner, eye level,
    # looking SW at the action with the parapet/edge visible at frame
    # bottom. Establishes the rooftop geography and the 1.30m gap
    # between A and B.
    #
    # Distance from (+2.5, +1.5, 1.50) to (-0.30, -2.0, 1.40):
    # sqrt(7.84 + 12.25 + 0.01) ≈ 4.49m. 35mm vertical: 4.49 ×
    # 20.25/35 = 2.60m. Heads (z=1.79) and parapet (z=0.40)
    # comfortably both in frame.
    cam_master = make_camera(
        "CAM_master_skyline",
        location=(+2.5, +1.5, 1.50),
        target=(-0.30, -2.0, 1.40),
        lens_mm=35.0, shot_type="WS",
        use_for=USE_FOR["master"] + ["epic_scale", "rooftop_geometry"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_master.name, "type": "WS",
                    "use_for": list(USE_FOR["master"]) +
                               ["epic_scale", "rooftop_geometry"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_master.data.lens})

    # --- CAM_mcu_a: clean tight on A. Camera between actors at A's
    # eye level, B hidden so the framing isolates A against the sky
    # (with the parapet just below frame).
    #
    # A is at y=-2.70 facing +Y; camera placed in front of A
    # (toward +Y) at y=-1.85. Distance ~0.85m. 35mm vertical 0.49m.
    a_hide = ["ACTOR_B:render+shadow"]
    cam_mcu_a = make_camera(
        "CAM_mcu_a",
        location=(ACTOR_A_POS[0], -1.85, a_eye.z),
        target=(a_eye.x, a_eye.y, a_eye.z - 0.10),
        lens_mm=35.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["cornered", "vulnerability"],
        hide=a_hide, clean=True,
    )
    cameras.append({"name": cam_mcu_a.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["cornered", "vulnerability"],
                    "hide": list(a_hide), "clean": True,
                    "lens_mm": cam_mcu_a.data.lens})

    # --- CAM_mcu_b: clean tight on B. Mirror — camera between actors
    # at y=-2.20, A hidden.
    b_hide = ["ACTOR_A:render+shadow"]
    cam_mcu_b = make_camera(
        "CAM_mcu_b",
        location=(ACTOR_B_POS[0], -2.20, b_eye.z),
        target=(b_eye.x, b_eye.y, b_eye.z - 0.10),
        lens_mm=35.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["aggressor", "implacable"],
        hide=b_hide, clean=True,
    )
    cameras.append({"name": cam_mcu_b.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["aggressor", "implacable"],
                    "hide": list(b_hide), "clean": True,
                    "lens_mm": cam_mcu_b.data.lens})

    # --- CAM_ots_b_to_a_abyss: behind B's right shoulder, looking
    # at A. The parapet line and void are visible BEHIND A in this
    # framing — the visual stakes shot.
    #
    # B faces -Y (yaw=180), so B's right shoulder ends up at world
    # x = ACTOR_B.x - 0.20 = -0.50, y = ACTOR_B.y = -1.40. Camera
    # placed BEHIND that shoulder (in +Y, since B faces -Y) at
    # (-0.50, -1.00, 1.65). Looking at A at (-0.30, -2.62, 1.79).
    # Distance ~1.66m.
    cam_ots_b_to_a = make_camera(
        "CAM_ots_b_to_a_abyss",
        location=(-0.50, -1.00, 1.65),
        target=(a_eye.x, a_eye.y, a_eye.z - 0.10),
        lens_mm=50.0, shot_type="MS",
        use_for=USE_FOR["ots"] + ["lethal_stakes",
                                  "edge_visible"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_ots_b_to_a.name, "type": "MS",
                    "use_for": list(USE_FOR["ots"]) +
                               ["lethal_stakes", "edge_visible"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_ots_b_to_a.data.lens})

    # --- CAM_ots_a_to_b_from_void: over A's right shoulder looking
    # at B. A faces +Y, so A's right shoulder is at world x =
    # ACTOR_A.x + 0.20 = -0.10, y = ACTOR_A.y = -2.70. "Behind A's
    # shoulder" is in -Y direction — beyond the parapet, in the void.
    # Camera at y = -3.20 (0.20m past parapet). In physical
    # production this requires a crane/drone; here it's a single
    # camera placement.
    cam_ots_a_to_b = make_camera(
        "CAM_ots_a_to_b_from_void",
        location=(-0.10, -3.20, 1.65),
        target=(b_eye.x, b_eye.y, b_eye.z - 0.10),
        lens_mm=50.0, shot_type="MS",
        use_for=USE_FOR["ots"] + ["from_abyss", "rooftop_signature"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_ots_a_to_b.name, "type": "MS",
                    "use_for": list(USE_FOR["ots"]) +
                               ["from_abyss", "rooftop_signature"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_ots_a_to_b.data.lens})

    # --- CAM_low_angle_hero: very low, east of the action axis,
    # looking up. Both actors silhouetted against the open sky —
    # the mythic "larger than life" register. Wide lens (24mm) so
    # both fit despite the close distance.
    #
    # Distance from (+1.8, -2.05, 0.30) to actors center ~(-0.30,
    # -2.05, 1.40): sqrt(4.41 + 0 + 1.21) = 2.37m. 24mm vertical:
    # 2.37 × 20.25/24 = 2.00m. Frame z: 0.40..2.40 — captures both
    # actors floor-to-head, with sky as the +Z half of the frame.
    cam_low = make_camera(
        "CAM_low_angle_hero",
        location=(+1.8, -2.05, 0.30),
        target=(-0.30, -2.05, 1.40),
        lens_mm=24.0, shot_type="WS",
        use_for=USE_FOR["low"] + ["mythic", "epic_scale",
                                  "silhouette_against_sky"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_low.name, "type": "WS",
                    "use_for": list(USE_FOR["low"]) +
                               ["mythic", "epic_scale",
                                "silhouette_against_sky"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_low.data.lens})

    # --- CAM_vertigo_down: just past the parapet, looking straight
    # down the building facade. Establishes lethal stakes — the
    # building wall recedes to vanishing point. 24mm wide-angle so
    # the wall fills the frame without needing extreme depth.
    #
    # Camera at (-0.30, -3.10, 0.30) — directly past the edge,
    # near roof level. Aimed straight down (target z=-12).
    cam_vertigo = make_camera(
        "CAM_vertigo_down",
        location=(-0.30, -3.10, 0.30),
        target=(-0.30, -3.10, -12.0),
        lens_mm=24.0, shot_type="WS",
        use_for=["vertigo", "lethal_stakes", "drop_reveal",
                 "rooftop_signature"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_vertigo.name, "type": "WS",
                    "use_for": ["vertigo", "lethal_stakes",
                                "drop_reveal", "rooftop_signature"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_vertigo.data.lens})

    # --- CAM_2shot_past_edge: camera in the void past the parapet,
    # slightly east of the action axis, looking back NW at both
    # actors with the parapet as a strong horizontal foreground
    # element. The "establishing the danger" shot — viewer can see
    # the actors are already on the dangerous side of the parapet.
    #
    # Distance from (+1.20, -4.20, 1.50) to (+0.30, -2.05, 0.90):
    # sqrt(0.81 + 4.62 + 0.36) ≈ 2.41m. 24mm vertical: 2.03m,
    # frame z = -0.12..1.92. Parapet (0..0.40) sits in lower
    # portion, actor heads (z=1.79) at upper portion.
    #
    # Target is biased east (+0.30) of the actors' x=-0.30 so the
    # 2-shot anchors at frame-left while HVAC catches the right
    # edge for parallax depth.
    cam_past_edge = make_camera(
        "CAM_2shot_past_edge",
        location=(+1.20, -4.20, 1.50),
        target=(+0.30, -2.05, 0.90),
        lens_mm=24.0, shot_type="WS",
        use_for=USE_FOR["two_shot"] + ["edge_visible",
                                       "rooftop_signature",
                                       "stakes_visible"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_past_edge.name, "type": "WS",
                    "use_for": list(USE_FOR["two_shot"]) +
                               ["edge_visible", "rooftop_signature",
                                "stakes_visible"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_past_edge.data.lens})


    # --- Close-Ups (Clean CUs)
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
