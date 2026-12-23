"""
archetypes/elevator_confined_tension.py
========================================

Two to five characters trapped in the tight box of a commercial
elevator car. Forced standing proximity, all facing the doors, no
escape until the doors open. The pressure-cooker geometry where
small gestures (a glance at the floor numbers, a hand near a pocket,
a held breath) become massive narrative beats because broad movement
is impossible.

Distinct from `car_2p_front_seats`:
    - STANDING (not seated). No console between the actors.
    - Up to 5 actors, not just 2.
    - Door is a theatrical curtain (closed = sealed in;
      opening = release-of-tension).

Distinct from `threshold_2p`:
    - Both/all actors are inside the same enclosed box. There is no
      "stranger at the door" asymmetry. The space is the antagonist.

Layout (top-down, +Y north — back of car at +Y, doors at -Y):

         ┌──────────────────────────┐
         │ ──── handrail ─────────  │   ← back wall (+Y)
         │                          │
         │   [D]               [E]  │   ← optional back corners
         │                          │
         │            [C]           │   ← optional center-back
         │                          │
         │   [B]               [A]  │   ← required, mid-car
         │   ←──────── facing ──    │
         │                          │
         │       │     │            │   ← door seam at center
         └───────┴─────┴────────────┘
                       ▲
                  doors closed (-Y)

A and B stand mid-car at x=±0.35, both facing -Y (toward the doors).
This is the canonical "two strangers in an elevator" geometry — close
enough that their personal space overlaps, far enough that they can
pretend it doesn't.

C/D/E are optional density (peak commute, busy hotel). When present,
the OTS shots through C/D/E shoulders work as additional coverage
beats. When absent (just A and B alone in the car), the geometry
focuses entirely on the central pair.

Coverage philosophy:
    - HIGH-ANGLE OVERHEAD — establishes the cramped floor plan from
      the corner of the ceiling. The "rat in a maze" framing.
    - 2-SHOT FROM DOORS — both actors, the back wall behind them.
      The fourth-wall camera position (in physical production, this
      is shot with the doors removed).
    - MCU each direction — tight on each actor's face from the
      door-side. Long lens compresses the back wall close behind.
    - OTS each direction — over A's shoulder at B (and reverse).
      In the elevator's tight space, OTS is necessarily very close
      and very compressed; foreground shoulders are LARGE in frame.
      That's the cinematic point — visual claustrophobia.
    - INSERT button panel — the "ticking clock" of floor numbers.
      Universally a beat in elevator scenes.

DESIGN NOTES:
    - The car interior is 1.5m × 2.0m × 2.4m. Real commercial passenger
      elevators are this size. Cameras have very limited room to maneuver
      — most front-of-car cameras sit just inside the door line at
      y=-0.90, accepting close-quarter framing as the cinematic feature
      of the archetype.
    - Doors are CLOSED in v1 (the canonical pressure-cooker state).
      A future variant `elevator_doors_opening` could model the
      transitional moment with one door-panel object animated.
    - All actors face -Y (the doors). This matches universal elevator
      social convention. Scripts that need other configurations
      (turning to confront, leaning into a wall) override individual
      face_targets at scene-realization time.
    - Lighting is HAND-PLACED rather than from a preset. The kit's
      cool_office preset puts lights at z=2.8 and offsets that don't
      fit a 1.5m wide box.
"""

import math

from archetype_helpers import (
    append_asset, make_proxy,
    build_room_shell, make_box, make_mat,
    make_area_light, lighting_preset_meta,
    snap_world,
    stand_actor,
    set_skip_environment, is_environment_skipped,
)
from ._camera_kit import (
    add_master, USE_FOR, make_camera,
)


META = {
    "archetype_id": "elevator_confined_tension",
    "version":      "1.0.0",
    "description":  "Two to five characters confined in a commercial "
                    "elevator car, all facing the doors. Forced "
                    "standing proximity, no escape, the box itself "
                    "as antagonist. Suited for awkward-encounter, "
                    "pre-confrontation, hostile-stranger, or "
                    "trapped-with-target beats.",
    "num_actors":   5,    # 2 required + 3 optional density
    "min_actors":   2,    # the canonical pair
    "lighting_preset": "cool_office",
    "room_size_m":  [1.5, 2.0, 2.4],
}




# Blocking pattern — describes actor arrangement independently of environment.
BLOCKING_PATTERN = {
    "pattern_id": "face_to_face_standing_5p",
    "num_actors": 5,
    "arrangement": "face_to_face",
    "zone_requirements": [
        {
            "slot_id": "ACTOR_A",
            "posture": "standing",
            "zone_tags": ["single_standing", "confined_space"],
            "face_target": "ACTOR_B",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "standing",
            "zone_tags": ["single_standing", "confined_space"],
            "face_target": "ACTOR_C",
        },
        {
            "slot_id": "ACTOR_C",
            "posture": "standing",
            "zone_tags": ["single_standing", "confined_space"],
            "face_target": "ACTOR_D",
        },
        {
            "slot_id": "ACTOR_D",
            "posture": "standing",
            "zone_tags": ["single_standing", "confined_space"],
            "face_target": "ACTOR_E",
        },
        {
            "slot_id": "ACTOR_E",
            "posture": "standing",
            "zone_tags": ["single_standing", "confined_space"],
            "face_target": "ACTOR_A",
        },
    ],
    "hero_prop_surfaces": [],
}

# --- Geometry constants ---
CAR_W = 1.5
CAR_D = 2.0
CAR_H = 2.4

DOOR_T   = 0.04        # door panel thickness
DOOR_H   = 2.00        # door height (header is the rest, 0.40m)
DOOR_GAP = 0.04        # center seam gap (visible vertical line)

HEADER_H = CAR_H - DOOR_H
HEADER_INSET_Y = -CAR_D / 2 + 0.03    # just inside south wall

# Floor indicator panel (the small backlit display above doors)
INDICATOR_W = 0.32
INDICATOR_H = 0.10

# Button panel — vertical strip on EAST wall near the doors, hand-height
BUTTON_PANEL_X = +CAR_W / 2 - 0.025    # just inside east wall
BUTTON_PANEL_Y = -CAR_D / 2 + 0.30     # 30cm in from doors
BUTTON_PANEL_Z = 1.20                  # waist height
BUTTON_PANEL_SIZE = (0.04, 0.10, 0.50)

# Handrail on back wall
HANDRAIL_Z = 0.95
HANDRAIL_SIZE = (CAR_W - 0.20, 0.04, 0.04)

# Actor positions
ACTOR_A_POS = (+0.35,  0.00, 0)    # required, mid-car center-right
ACTOR_B_POS = (-0.35,  0.00, 0)    # required, mid-car center-left
ACTOR_C_POS = ( 0.00, +0.55, 0)    # optional, center-back
ACTOR_D_POS = (-0.45, +0.65, 0)    # optional, back-left corner
ACTOR_E_POS = (+0.45, +0.65, 0)    # optional, back-right corner

# All actors face -Y (toward the doors)
DOOR_FACE_TARGET = (0, -3.0, 1.65)


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Room shell — interior of elevator car
    build_room_shell(rw, rd, rh,
                     floor_color=(0.20, 0.20, 0.22, 1.0),    # dark commercial floor
                     wall_color=(0.55, 0.55, 0.58, 1.0),     # cool gray wall
                     ceiling_color=(0.85, 0.85, 0.85, 1.0))  # diffused ceiling panel

    # 2. Doors (south wall) — two panels meeting at center seam.
    # The Wall_South plane built by build_room_shell stays in place
    # and is visible through the small seam gap (reading as the
    # "shaft behind the doors").
    door_mat = make_mat("mat_door", (0.62, 0.62, 0.66, 1.0),
                        roughness=0.40)    # brushed-metal feel
    header_mat = make_mat("mat_header", (0.40, 0.40, 0.42, 1.0),
                          roughness=0.60)
    indicator_mat = make_mat("mat_indicator",
                             (0.10, 0.05, 0.02, 1.0),
                             roughness=0.30)    # near-black with amber tint

    # Door header (the strip above the doors holding the indicator)
    make_box("DoorHeader",
             (CAR_W, 0.06, HEADER_H),
             (0, HEADER_INSET_Y, DOOR_H + HEADER_H / 2),
             header_mat)

    # Floor indicator panel on header
    make_box("FloorIndicator",
             (INDICATOR_W, 0.02, INDICATOR_H),
             (0, HEADER_INSET_Y + 0.02, DOOR_H + HEADER_H / 2),
             indicator_mat)

    # Left door panel — from x=-CAR_W/2 to x=-DOOR_GAP/2
    left_door_w = (CAR_W - DOOR_GAP) / 2
    make_box("DoorPanelLeft",
             (left_door_w, DOOR_T, DOOR_H),
             (-(DOOR_GAP / 2 + left_door_w / 2),
              -CAR_D / 2 + DOOR_T / 2 + 0.02,
              DOOR_H / 2),
             door_mat)

    # Right door panel — mirror
    make_box("DoorPanelRight",
             (left_door_w, DOOR_T, DOOR_H),
             (+(DOOR_GAP / 2 + left_door_w / 2),
              -CAR_D / 2 + DOOR_T / 2 + 0.02,
              DOOR_H / 2),
             door_mat)

    # 3. Button panel (east wall, near doors)
    panel_mat = make_mat("mat_button_panel",
                         (0.28, 0.28, 0.30, 1.0),
                         roughness=0.40)
    make_box("ButtonPanel",
             BUTTON_PANEL_SIZE,
             (BUTTON_PANEL_X, BUTTON_PANEL_Y, BUTTON_PANEL_Z),
             panel_mat)

    # 4. Handrail on back wall
    rail_mat = make_mat("mat_handrail",
                        (0.70, 0.70, 0.72, 1.0),
                        roughness=0.30)
    make_box("HandrailBack",
             HANDRAIL_SIZE,
             (0, +CAR_D / 2 - 0.04, HANDRAIL_Z),
             rail_mat)

    # 5. Lighting — hand-placed for the tight box. Single bright
    # ceiling-panel area light (cool fluorescent feel) plus a faint
    # fill from the door direction (simulates indirect light leaking
    # from the elevator shaft / lobby through door gaps).
    make_area_light(
        "CeilingPanel",
        location=(0, 0, CAR_H - 0.10),
        target=(0, 0, 1.0),
        energy=180.0, size=1.20,
        color=(0.92, 0.95, 1.00))
    make_area_light(
        "DoorsFill",
        location=(0, -CAR_D / 2 + 0.10, 1.50),
        target=(0, +0.5, 1.20),
        energy=60.0, size=0.80,
        color=(0.90, 0.93, 1.00))

    lighting = lighting_preset_meta(META["lighting_preset"])

    # 6. Fixed props — door panels, header, indicator, button panel,
    # handrail. Logged for the scene template so downstream tooling
    # knows about them.
    fixed = [
        {"id": "DoorHeader",      "asset_id": "_inline_box",
         "location": [0, HEADER_INSET_Y, DOOR_H + HEADER_H / 2]},
        {"id": "FloorIndicator",  "asset_id": "_inline_box",
         "location": [0, HEADER_INSET_Y + 0.02, DOOR_H + HEADER_H / 2]},
        {"id": "DoorPanelLeft",   "asset_id": "_inline_box",
         "location": [-(DOOR_GAP / 2 + left_door_w / 2),
                      -CAR_D / 2 + DOOR_T / 2 + 0.02,
                      DOOR_H / 2]},
        {"id": "DoorPanelRight",  "asset_id": "_inline_box",
         "location": [+(DOOR_GAP / 2 + left_door_w / 2),
                      -CAR_D / 2 + DOOR_T / 2 + 0.02,
                      DOOR_H / 2]},
        {"id": "ButtonPanel",     "asset_id": "_inline_box",
         "location": [BUTTON_PANEL_X, BUTTON_PANEL_Y, BUTTON_PANEL_Z]},
        {"id": "HandrailBack",    "asset_id": "_inline_box",
         "location": [0, +CAR_D / 2 - 0.04, HANDRAIL_Z]},
    ]

    # 7. Actors
    actors     = []
    actor_data = {}

    actor_specs = [
        ("ACTOR_A", ACTOR_A_POS, True,  "front_right"),
        ("ACTOR_B", ACTOR_B_POS, True,  "front_left"),
        ("ACTOR_C", ACTOR_C_POS, False, "center_back"),
        ("ACTOR_D", ACTOR_D_POS, False, "back_left"),
        ("ACTOR_E", ACTOR_E_POS, False, "back_right"),
    ]

    for actor_id, pos, required, position_label in actor_specs:
        actor = append_asset(props_lib, "character_standing", actor_id, pos)
        if actor is None:
            actor = make_proxy(actor_id, (0.5, 0.5, 1.85),
                               (pos[0], pos[1], 0.93))
        adata = stand_actor(
            actor,
            location=pos,
            face_target=DOOR_FACE_TARGET,
            posture="standing")
        actor_data[actor_id] = adata
        actors.append({
            "id": actor_id,
            "asset_id": "character_standing",
            "default_position": position_label,
            "role_hint": "passenger",
            "required": required,
            "posture": "standing",
        })

    # 8. No hero prop — the elevator IS the dramatic content
    hero_props = []

    # 9. Cameras
    cameras = []

    a_eye = actor_data["ACTOR_A"]["eye"]
    b_eye = actor_data["ACTOR_B"]["eye"]

    # --- CAM_master_ceiling: high-angle from upper back-right corner,
    # looking diagonally toward front-center at chest height. The
    # "rat in maze" framing — full floor plan plus actor faces from
    # above. 18mm wide-angle is needed for this volume; anything
    # narrower clips the sides of the box.
    #
    # Target is at (0, -0.10, 1.30) — chest height, slightly biased
    # toward the front actors (their y=0 vs. back actors' y=+0.55 to
    # +0.65). Aiming at chest rather than floor keeps the camera
    # pitch around 32° downward instead of 51°, so the front actors
    # are properly framed within the shot rather than crammed at the
    # bottom edge while the closer back-corner actors dominate.
    #
    # Distance from (+0.70, +0.95, 2.30) to (0, -0.10, 1.30):
    # sqrt(0.49 + 1.1025 + 1.0) ≈ 1.62m. 18mm vertical: 1.62 ×
    # 20.25/18 = 1.82m. Frame z: 0.39..2.21 — heads visible in
    # upper portion, some floor visible below for "looking down
    # into the box" read.
    cam_master = make_camera(
        "CAM_master_ceiling",
        location=(+0.70, +0.95, 2.30),
        target=(0, -0.10, 1.30),
        lens_mm=18.0, shot_type="WS",
        use_for=USE_FOR["master"] + ["high_angle", "block_geometry",
                                     "confinement"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_master.name, "type": "WS",
                    "use_for": list(USE_FOR["master"]) +
                               ["high_angle", "block_geometry",
                                "confinement"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_master.data.lens})

    # --- CAM_2shot_front: from just inside the door line, looking
    # back into the car at A and B. The "fourth wall" camera — in
    # physical production this requires removing the doors. Here the
    # doors stay closed (their reference geometry); the camera sits
    # 10cm inside them at eye level.
    #
    # Distance ~0.91m. 24mm horizontal: 0.91 × 36/24 = 1.37m.
    # A and B span x = -0.55 to +0.55 (1.10m) — fits with 0.13m
    # margin each side. Vertical 0.77m, captures heads (z=1.79) and
    # mid-torso (z=1.10).
    cam_2shot = make_camera(
        "CAM_2shot_front",
        location=(0, -0.90, 1.65),
        target=(0, 0, 1.55),
        lens_mm=24.0, shot_type="MS",
        use_for=USE_FOR["two_shot"] + ["confinement"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_2shot.name, "type": "MS",
                    "use_for": list(USE_FOR["two_shot"]) +
                               ["confinement"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_2shot.data.lens})

    # --- CAM_mcu_a_front: tight on A from the door line.
    # CLEAN — B (and any optional actors) hidden so the framing
    # isolates A against the back wall as background.
    #
    # Distance from (+0.35, -0.90, 1.70) to A_eye (~+0.35, -0.08, 1.79):
    # sqrt(0 + 0.67 + 0.008) ≈ 0.82m. 35mm vertical: 0.82 × 20.25/35
    # = 0.47m. MCU framing — head and upper shoulders.
    a_hide = [f"{aid}:render+shadow" for aid in actor_data
              if aid != "ACTOR_A"]
    cam_mcu_a = make_camera(
        "CAM_mcu_a_front",
        location=(+0.35, -0.90, 1.70),
        target=(a_eye.x, a_eye.y, a_eye.z - 0.10),
        lens_mm=35.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["confinement"],
        hide=a_hide, clean=True,
    )
    cameras.append({"name": cam_mcu_a.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["confinement"],
                    "hide": list(a_hide), "clean": True,
                    "lens_mm": cam_mcu_a.data.lens})

    # --- CAM_mcu_b_front: mirror — tight on B
    b_hide = [f"{aid}:render+shadow" for aid in actor_data
              if aid != "ACTOR_B"]
    cam_mcu_b = make_camera(
        "CAM_mcu_b_front",
        location=(-0.35, -0.90, 1.70),
        target=(b_eye.x, b_eye.y, b_eye.z - 0.10),
        lens_mm=35.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["confinement"],
        hide=b_hide, clean=True,
    )
    cameras.append({"name": cam_mcu_b.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["confinement"],
                    "hide": list(b_hide), "clean": True,
                    "lens_mm": cam_mcu_b.data.lens})

    # --- CAM_ots_a_to_b: behind A's right shoulder, looking at B.
    # Both actors face -Y (yaw=180), so each actor's RIGHT shoulder
    # ends up on the WORLD -X side of their body (yaw=180 mirrors
    # left/right). A at x=+0.35 → A's right shoulder at world
    # x = +0.35 - 0.20 = +0.15. Camera placed BEHIND that shoulder
    # (in +Y direction since A faces -Y) gives the OTS angle.
    #
    # Distance from (+0.15, +0.40, 1.65) to B_eye (-0.35, -0.08, 1.79):
    # sqrt(0.25 + 0.230 + 0.020) ≈ 0.71m. 35mm vertical: 0.41m.
    # Tight MCU on B's face with A's right shoulder/back-of-head
    # filling foreground. Tight by design — the elevator has no
    # room for a longer OTS.
    cam_ots_a = make_camera(
        "CAM_ots_a_to_b",
        location=(+0.15, +0.40, 1.65),
        target=(b_eye.x, b_eye.y, b_eye.z - 0.10),
        lens_mm=35.0, shot_type="MCU",
        use_for=USE_FOR["ots"] + ["confinement"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_ots_a.name, "type": "MCU",
                    "use_for": list(USE_FOR["ots"]) + ["confinement"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_ots_a.data.lens})

    # --- CAM_ots_b_to_a: mirror. B's right shoulder at world
    # x = -0.35 - 0.20 = -0.55. Camera at (-0.55, +0.40, 1.65).
    # That's only 0.20m from the west wall, but inside the box.
    cam_ots_b = make_camera(
        "CAM_ots_b_to_a",
        location=(-0.55, +0.40, 1.65),
        target=(a_eye.x, a_eye.y, a_eye.z - 0.10),
        lens_mm=35.0, shot_type="MCU",
        use_for=USE_FOR["ots"] + ["confinement"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_ots_b.name, "type": "MCU",
                    "use_for": list(USE_FOR["ots"]) + ["confinement"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_ots_b.data.lens})

    # --- CAM_insert_panel: close-up on the button panel — the
    # universal "ticking clock" beat of elevator scenes (watching
    # the floor numbers count up or down). Camera positioned
    # ~35cm from the panel, framing it in the center of the shot.
    cam_insert = make_camera(
        "CAM_insert_panel",
        location=(+0.40, BUTTON_PANEL_Y, BUTTON_PANEL_Z + 0.10),
        target=(BUTTON_PANEL_X, BUTTON_PANEL_Y, BUTTON_PANEL_Z),
        lens_mm=50.0, shot_type="CU",
        use_for=USE_FOR["insert"] + ["ticking_clock", "tension_anchor"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_insert.name, "type": "CU",
                    "use_for": list(USE_FOR["insert"]) +
                               ["ticking_clock", "tension_anchor"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_insert.data.lens})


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
