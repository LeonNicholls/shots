"""
archetypes/backseat_passengers.py
==================================

One to three characters in the rear bench of a sedan or SUV. The
distinguishing geometry is the front-seat backrests and headrests
ahead of the passengers — visible in nearly every shot, dividing the
foreground and creating a sense of rear-cabin enclosure. Common
beats: ride-shares and taxis, family rides, captives transported by
authorities, kidnap victims, escapees crouched low, kids being
driven somewhere they don't want to go.

Layout (top-down, +Y is direction of travel — front of car):

         FRONT (+Y, windshield)
   ┌───────────────────────────────┐
   │                               │
   │  [front_left]  [front_right]  │   ← front seat backrests +
   │                                │     headrests, y=+1.05
   │                                │
   │                                │
   │  [A]      [C]      [B]        │   ← rear bench, y=0
   │  -0.45     0       +0.45      │     A required, C and B optional
   │                                │
   └───────────────────────────────┘
         BACK (-Y, rear window)

ACTOR_A occupies the left side of the bench (driver's-side back).
The 1-actor variant is the most common configuration: lone passenger
on one side of the bench with the other side empty — ride-share,
taxi, brief captive transport. The empty bench beside A is itself a
visual element (the camera sees the unoccupied seat next to them).

ACTOR_B (optional) is the right-side companion. The 2-actor variant
puts conversing pair on opposite sides of the bench — co-conspirators,
the awkward double-date, kidnappers and victim. Both face forward;
glancing at each other requires a 90° head turn.

ACTOR_C (optional) is the middle "squeezed" position. The 3-actor
variant adds the universally cramped middle-seat occupant — kids,
the unwilling chaperone, the smallest member of a group.

Distinct from `car_2p_front_seats`:
    - Rear cabin, not front. No driver, no dashboard, no windshield
      in coverage. Front seats appear as obstacle / foreground frame.
    - Up to 3 actors (vs 2 driver+passenger).
    - Different dramatic register: rear cabin is passenger-only space.

Distinct from `public_transport_row_seating`:
    - Private vehicle, intimate / enclosed feel
    - One row of seats, not multiple rows ahead
    - Front seat backrests immediately ahead create FOREGROUND
      framing; in public transport the seat backs are also foreground
      but at row-spacing, less intimate
    - 3 passengers max (bench width), not many

Coverage philosophy:
    - WIDE master from front cabin — looking back through the gap
      between front seats at the rear bench. The "rearview mirror
      POV" or "front passenger glance back" angle
    - 2-SHOT — both A and B framed, the canonical bench-pair
      configuration
    - MCU clean on each — A, B, C individually. Across-bench angles
      for A and B (the 3/4 angle that car cinematography uses);
      front-center for C (the only useful angle for the middle seat)
    - PROFILE through the side window — A or B in lateral profile
      with the door window beyond as bright background. The
      "watching the world go by" framing
    - OTS B to A — over the right-side passenger's shoulder at the
      left-side passenger. Cross-bench dialogue coverage

DESIGN NOTES:
    - Cabin geometry is inline boxes — bench, front seat backs +
      headrests, door panels, window strips, rear window. No new
      assets in the library.
    - Bench actors are seated via seat_actor() with explicit
      seat_world Vectors (the helper accepts Vectors directly when
      there's no chair asset to query a snap from).
    - Front seats are modeled as backrest + headrest only — the
      cushions are forward of the visible area, no need to
      represent them.
    - Coverage skips driver/front-passenger actors. The dynamic in
      this archetype is between rear passengers; if the script
      requires driver involvement, scene-realization adds an
      ACTOR_DRIVER at front-left at the override stage.
    - Lighting is hand-placed: a strong sun-side window (positive
      x by default, the "afternoon ride" register) plus softer
      lateral and rear fills. Tagged as natural_daylight; scripts
      wanting nighttime ride or noir override at scene-realization.
"""

import math

from mathutils import Vector

from archetype_helpers import (
    append_asset, make_proxy,
    build_room_shell, make_box, make_mat,
    make_area_light, lighting_preset_meta,
    snap_world,
    seat_actor,
    set_skip_environment, is_environment_skipped,
)
from ._camera_kit import (
    add_master, USE_FOR, make_camera,
)


META = {
    "archetype_id": "backseat_passengers",
    "version":      "1.0.0",
    "description":  "One to three characters in the rear bench of a "
                    "sedan or SUV. Front seat backrests and headrests "
                    "ahead provide constant foreground framing. "
                    "Suited for ride-share, captive transport, family "
                    "rides, escapees, or any beat where the dynamic is "
                    "between rear-cabin occupants while a driver is "
                    "implied (or absent) at the front.",
    "num_actors":   3,
    "min_actors":   1,
    "lighting_preset": "natural_daylight",
    "room_size_m":  [1.60, 2.50, 1.60],
}




# Blocking pattern — describes actor arrangement independently of environment.
BLOCKING_PATTERN = {
    "pattern_id": "side_by_side_seated_3p",
    "num_actors": 3,
    "arrangement": "side_by_side",
    "zone_requirements": [
        {
            "slot_id": "ACTOR_A",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "face_to_face_OTS_2P"],
            "face_target": "ACTOR_B",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "face_to_face_OTS_2P"],
            "face_target": "ACTOR_C",
        },
        {
            "slot_id": "ACTOR_C",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "face_to_face_OTS_2P"],
            "face_target": "ACTOR_A",
        },
    ],
    "hero_prop_surfaces": [],
}

# --- Cabin geometry ---
CABIN_W = 1.60
CABIN_D = 2.50
# 1.60m clears the seated head height — character_seated's head top
# is at world z=1.48 when hip is at the bench cushion (z=0.45). An
# earlier 1.40m cabin clipped heads through the ceiling. 1.60 gives
# 0.12m headroom, matching SUV / large-sedan dimensions.
CABIN_H = 1.60

# Bench (rear seat)
BENCH_W = 1.40
BENCH_CUSHION_DEPTH = 0.50
BENCH_CUSHION_TOP_Z = 0.45
BENCH_BACKREST_TOP_Z = 1.10
BENCH_Y_CENTER = +0.15            # cushion center y
BENCH_BACKREST_Y = -0.15          # backrest center y (behind cushion)

# Front seats — backrest + headrest only (cushion is forward, off-screen)
FRONT_SEAT_X_LEFT  = -0.40        # driver
FRONT_SEAT_X_RIGHT = +0.40        # front passenger
FRONT_SEAT_Y       = +1.05        # backrest center y
FRONT_SEAT_BACKREST_TOP_Z = 1.10
FRONT_SEAT_HEADREST_TOP_Z = 1.30

# Side window strips
WINDOW_Z_CENTER = 1.00
WINDOW_HEIGHT   = 0.40
WINDOW_LENGTH   = 2.30

# Actor seat positions (hip-pivot world points) — slightly forward
# of cushion center, where a real seated person's hip lands.
ACTOR_A_SEAT = Vector((-0.45, +0.20, BENCH_CUSHION_TOP_Z))
ACTOR_B_SEAT = Vector((+0.45, +0.20, BENCH_CUSHION_TOP_Z))
ACTOR_C_SEAT = Vector(( 0.00, +0.20, BENCH_CUSHION_TOP_Z))

# All passengers face forward (toward windshield). Eye level
# for character_seated ~1.31m world; pick a target slightly
# above eye for natural forward gaze.
FORWARD_TARGET = (0, +5.0, 1.30)


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Cabin shell
    build_room_shell(rw, rd, rh,
                     floor_color=(0.20, 0.18, 0.16, 1.0),     # dark carpet
                     wall_color=(0.28, 0.26, 0.24, 1.0),      # door panels / interior
                     ceiling_color=(0.55, 0.53, 0.50, 1.0))   # headliner

    # 2. Bench cushion + backrest + 3 headrests
    seat_mat = make_mat("mat_seat", (0.32, 0.30, 0.28, 1.0),
                        roughness=0.65)
    # Cushion
    make_box("BenchCushion",
             (BENCH_W, BENCH_CUSHION_DEPTH, 0.10),
             (0, BENCH_Y_CENTER, BENCH_CUSHION_TOP_Z - 0.05),
             seat_mat)
    # Backrest
    backrest_h = BENCH_BACKREST_TOP_Z - BENCH_CUSHION_TOP_Z
    make_box("BenchBackrest",
             (BENCH_W, 0.10, backrest_h),
             (0, BENCH_BACKREST_Y,
              BENCH_CUSHION_TOP_Z + backrest_h / 2),
             seat_mat)
    # Three headrests at the top of the backrest
    HEADREST_W = 0.25
    HEADREST_D = 0.10
    HEADREST_H = 0.20
    for hr_x in (-0.45, 0.0, +0.45):
        make_box(f"BenchHeadrest_{int(hr_x*100):+d}".replace("+", "p").replace("-", "n"),
                 (HEADREST_W, HEADREST_D, HEADREST_H),
                 (hr_x, BENCH_BACKREST_Y,
                  BENCH_BACKREST_TOP_Z + HEADREST_H / 2),
                 seat_mat)

    # 3. Front seats — backrest + headrest only (cushions are forward
    # of the visible coverage area)
    front_seat_h = FRONT_SEAT_BACKREST_TOP_Z - BENCH_CUSHION_TOP_Z
    for sx, label in [(FRONT_SEAT_X_LEFT,  "FrontSeatLeft"),
                      (FRONT_SEAT_X_RIGHT, "FrontSeatRight")]:
        # Backrest
        make_box(f"{label}Backrest",
                 (0.50, 0.10, front_seat_h),
                 (sx, FRONT_SEAT_Y,
                  BENCH_CUSHION_TOP_Z + front_seat_h / 2),
                 seat_mat)
        # Headrest
        make_box(f"{label}Headrest",
                 (HEADREST_W, HEADREST_D, HEADREST_H),
                 (sx, FRONT_SEAT_Y,
                  FRONT_SEAT_BACKREST_TOP_Z + HEADREST_H / 2),
                 seat_mat)

    # 4. Window strips on side walls and rear
    window_mat = make_mat("mat_window",
                          (0.62, 0.66, 0.74, 1.0),
                          roughness=0.20)
    make_box("WindowLeft",
             (0.04, WINDOW_LENGTH, WINDOW_HEIGHT),
             (-CABIN_W / 2 + 0.025, 0, WINDOW_Z_CENTER),
             window_mat)
    make_box("WindowRight",
             (0.04, WINDOW_LENGTH, WINDOW_HEIGHT),
             (+CABIN_W / 2 - 0.025, 0, WINDOW_Z_CENTER),
             window_mat)
    # Rear window
    make_box("WindowRear",
             (BENCH_W, 0.04, WINDOW_HEIGHT),
             (0, -CABIN_D / 2 + 0.025, WINDOW_Z_CENTER + 0.10),
             window_mat)

    # 5. Lighting — hand-placed for car interior. Right-side window
    # carries the strong sun (the "afternoon ride" default register);
    # left-side and rear are softer fills; front-windshield
    # daylight from north.
    make_area_light(
        "SunRightWindow",
        location=(+CABIN_W / 2 + 0.50, 0, 1.10),
        target=(0, 0, 1.10),
        energy=240.0, size=2.0,
        color=(1.00, 0.94, 0.85))   # warm sun
    make_area_light(
        "FillLeftWindow",
        location=(-CABIN_W / 2 - 0.50, 0, 1.10),
        target=(0, 0, 1.10),
        energy=90.0, size=2.0,
        color=(0.92, 0.95, 1.00))   # cool sky fill
    make_area_light(
        "FillFrontWindshield",
        location=(0, +CABIN_D / 2 + 0.50, 1.30),
        target=(0, +0.50, 1.20),
        energy=120.0, size=1.50,
        color=(1.00, 0.97, 0.92))
    make_area_light(
        "FillRearWindow",
        location=(0, -CABIN_D / 2 - 0.50, 1.10),
        target=(0, -0.30, 1.10),
        energy=60.0, size=1.50,
        color=(0.95, 0.97, 1.00))

    lighting = lighting_preset_meta(META["lighting_preset"])

    # 6. Fixed props log
    fixed = [
        {"id": "BenchCushion",       "asset_id": "_inline_box",
         "location": [0, BENCH_Y_CENTER, BENCH_CUSHION_TOP_Z - 0.05]},
        {"id": "BenchBackrest",      "asset_id": "_inline_box",
         "location": [0, BENCH_BACKREST_Y,
                      BENCH_CUSHION_TOP_Z + backrest_h / 2]},
        {"id": "FrontSeatLeftBackrest",  "asset_id": "_inline_box",
         "location": [FRONT_SEAT_X_LEFT, FRONT_SEAT_Y,
                      BENCH_CUSHION_TOP_Z + front_seat_h / 2]},
        {"id": "FrontSeatRightBackrest", "asset_id": "_inline_box",
         "location": [FRONT_SEAT_X_RIGHT, FRONT_SEAT_Y,
                      BENCH_CUSHION_TOP_Z + front_seat_h / 2]},
        {"id": "FrontSeatLeftHeadrest",  "asset_id": "_inline_box",
         "location": [FRONT_SEAT_X_LEFT, FRONT_SEAT_Y,
                      FRONT_SEAT_BACKREST_TOP_Z + HEADREST_H / 2]},
        {"id": "FrontSeatRightHeadrest", "asset_id": "_inline_box",
         "location": [FRONT_SEAT_X_RIGHT, FRONT_SEAT_Y,
                      FRONT_SEAT_BACKREST_TOP_Z + HEADREST_H / 2]},
    ]

    # 7. Actors
    actors     = []
    actor_data = {}

    actor_specs = [
        ("ACTOR_A", ACTOR_A_SEAT, True,  "bench_left"),
        ("ACTOR_B", ACTOR_B_SEAT, False, "bench_right"),
        ("ACTOR_C", ACTOR_C_SEAT, False, "bench_middle"),
    ]

    for actor_id, seat_world, required, position_label in actor_specs:
        actor = append_asset(props_lib, "character_seated", actor_id,
                             (seat_world.x, seat_world.y, 0))
        if actor is None:
            actor = make_proxy(actor_id, (0.5, 0.5, 1.4),
                               (seat_world.x, seat_world.y, 0.7))
        adata = seat_actor(actor, seat_world,
                           face_target=FORWARD_TARGET,
                           posture="seated")
        actor_data[actor_id] = adata
        actors.append({
            "id": actor_id, "asset_id": "character_seated",
            "default_position": position_label,
            "role_hint": "rear_passenger",
            "required": required, "posture": "seated",
        })

    # 8. No hero prop
    hero_props = []

    # 9. Cameras
    cameras = []

    a_eye = actor_data["ACTOR_A"]["eye"]
    b_eye = actor_data["ACTOR_B"]["eye"]
    c_eye = actor_data["ACTOR_C"]["eye"]

    # --- CAM_master_from_front: from the front of the cabin between
    # front seats, looking back at the bench. The "rearview mirror
    # POV" / "passenger glance back" angle.
    #
    # Camera at (0, +1.20, +1.30) — center of cabin, just north of
    # front seats (y=+1.05), eye level. Target (0, +0.20, +1.20)
    # — bench passengers' chest level. Distance 1.0m. 28mm vertical
    # 0.72m — fits passenger torso + head with margin. Front seats
    # are too far laterally (x=±0.40) at this depth (0.15m) to fit
    # in 28mm horizontal FOV — they fall off the frame edges, which
    # is correct behavior: the master shows the BENCH, not the
    # front seats.
    cam_master = make_camera(
        "CAM_master_from_front",
        location=(0, +1.20, +1.30),
        target=(0, +0.20, +1.20),
        lens_mm=28.0, shot_type="WS",
        use_for=USE_FOR["master"] + ["car_interior",
                                     "rearview_pov"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_master.name, "type": "WS",
                    "use_for": list(USE_FOR["master"]) +
                               ["car_interior", "rearview_pov"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_master.data.lens})

    # --- CAM_2shot_a_b: tighter than master, framed on A and B.
    # When only A is present, this still works (frames A on the
    # left side with empty bench right). When C is present, C is
    # in the middle of frame between A and B.
    #
    # Camera (0, +1.10, +1.30). Target (0, +0.20, +1.30) — at A/B
    # eye level. Distance 0.91m. 35mm horizontal 1.04m — captures
    # both A (x=-0.45) and B (x=+0.45). 35mm vertical 0.59m — fits
    # head + shoulders.
    cam_2shot = make_camera(
        "CAM_2shot_a_b",
        location=(0, +1.10, +1.30),
        target=(0, +0.20, +1.30),
        lens_mm=35.0, shot_type="MS",
        use_for=USE_FOR["two_shot"] + ["car_interior",
                                       "bench_pair"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_2shot.name, "type": "MS",
                    "use_for": list(USE_FOR["two_shot"]) +
                               ["car_interior", "bench_pair"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_2shot.data.lens})

    # --- CAM_mcu_a: clean MCU on A from across the bench. Camera
    # at the right side of the cabin (passenger side), slightly
    # forward of the bench row, looking diagonally at A. The 3/4
    # angle cinema actually uses for car interiors. B and C hidden.
    #
    # Camera at (+0.40, +0.40, +1.30). Target A's eye area.
    # Distance ≈0.96m. 50mm vertical 0.39m. MCU framing.
    a_hide = [f"{aid}:render+shadow" for aid in actor_data
              if aid != "ACTOR_A"]
    cam_mcu_a = make_camera(
        "CAM_mcu_a",
        location=(+0.40, +0.40, +1.30),
        target=(a_eye.x, a_eye.y, a_eye.z - 0.10),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["across_bench",
                                        "car_interior"],
        hide=a_hide, clean=True,
    )
    cameras.append({"name": cam_mcu_a.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["across_bench", "car_interior"],
                    "hide": list(a_hide), "clean": True,
                    "lens_mm": cam_mcu_a.data.lens})

    # --- CAM_mcu_b: mirror of mcu_a — across the bench at B.
    b_hide = [f"{aid}:render+shadow" for aid in actor_data
              if aid != "ACTOR_B"]
    cam_mcu_b = make_camera(
        "CAM_mcu_b",
        location=(-0.40, +0.40, +1.30),
        target=(b_eye.x, b_eye.y, b_eye.z - 0.10),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["across_bench",
                                        "car_interior"],
        hide=b_hide, clean=True,
    )
    cameras.append({"name": cam_mcu_b.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["across_bench", "car_interior"],
                    "hide": list(b_hide), "clean": True,
                    "lens_mm": cam_mcu_b.data.lens})

    # --- CAM_mcu_c: clean MCU on C (middle bench position). The
    # only useful angle for the middle seat is straight from the
    # front — front-center of cabin looking back at C. A and B
    # hidden.
    #
    # Camera at (0, +1.10, +1.30). Target C's eye. Distance 0.93m.
    # 50mm vertical 0.38m. MCU.
    c_hide = [f"{aid}:render+shadow" for aid in actor_data
              if aid != "ACTOR_C"]
    cam_mcu_c = make_camera(
        "CAM_mcu_c",
        location=(0, +1.10, +1.30),
        target=(c_eye.x, c_eye.y, c_eye.z - 0.10),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["middle_seat",
                                        "car_interior",
                                        "front_center"],
        hide=c_hide, clean=True,
    )
    cameras.append({"name": cam_mcu_c.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["middle_seat", "car_interior",
                                "front_center"],
                    "hide": list(c_hide), "clean": True,
                    "lens_mm": cam_mcu_c.data.lens})

    # --- CAM_profile_a_window: A in lateral profile against the
    # left door window. Camera at the right side of the bench row,
    # looking laterally across the cabin at A. The window strip
    # appears as bright background beyond A.
    #
    # Camera at (+0.50, +0.20, +1.30) — right side of cabin, A/B's
    # row, eye level. Target (-0.80, +0.20, +1.20) — left door at
    # window center. Distance 1.30m. 35mm vertical 0.75m.
    # At A's depth (~0.96m from camera): vertical 0.55m — captures
    # A's head + shoulders. A in profile, window beyond.
    cam_profile = make_camera(
        "CAM_profile_a_window",
        location=(+0.50, +0.20, +1.30),
        target=(-0.80, +0.20, +1.20),
        lens_mm=35.0, shot_type="MS",
        use_for=["profile", "car_interior",
                 "window_beyond", "lateral_view"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_profile.name, "type": "MS",
                    "use_for": ["profile", "car_interior",
                                "window_beyond", "lateral_view"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_profile.data.lens})

    # --- CAM_ots_b_to_a: over B's left shoulder at A. Cross-bench
    # dialogue OTS. B faces +Y (yaw=0); B's left shoulder is at
    # world (B.x - 0.21, B.y, 1.30) ≈ (+0.24, +0.20, 1.30). Camera
    # placed slightly behind that shoulder and elevated to clear
    # B's bench backrest (which is at y=BENCH_BACKREST_Y=-0.15,
    # behind the camera position).
    #
    # Camera (+0.24, +0.05, +1.40), target A's eye. Distance ~0.78m.
    # Necessarily tight by the geometric constraint of bench
    # seating (A and B's heads are 0.90m apart laterally).
    # 50mm vertical 0.32m — tight CU framing.
    cam_ots = make_camera(
        "CAM_ots_b_to_a",
        location=(+0.24, +0.05, +1.40),
        target=(a_eye.x, a_eye.y, a_eye.z - 0.05),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["ots"] + ["cross_bench",
                                  "car_interior"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_ots.name, "type": "MCU",
                    "use_for": list(USE_FOR["ots"]) +
                               ["cross_bench", "car_interior"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_ots.data.lens})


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
