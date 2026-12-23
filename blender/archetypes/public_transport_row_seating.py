"""
archetypes/public_transport_row_seating.py
===========================================

Two to four characters seated in the parallel rows of a bus, train,
intercity coach, or commuter rail car. The visual signature is
forward-facing rigidity — characters cannot easily face each other,
so conversation happens in profile against the moving exterior, in
side-by-side glances, or via awkward over-the-shoulder turns to a row
behind. Seat backs constantly frame the foreground of every shot.

Distinct from `car_2p_front_seats`:
    - Public space — strangers may be present, conversations are
      held with reduced privacy
    - Up to 4 actors (2 required); standing room is implied
    - Center aisle separates the two halves of the cabin
    - Tall seat backs at every row provide constant foreground
      occlusion (the "framed by the seats in front" composition)

Layout (top-down, +Y is direction of travel — front of vehicle):

         FRONT (+Y)
   ┌─────────────────────────────────┐
   │ [3L_W] [3L_A] │ ║ │ [3R_A] [3R_W] │   ← row 3, y = +0.95
   │                                 │
   │ [2L_W] [2L_A] │ ║ │ [2R_A] [2R_W] │   ← row 2 (middle), y = 0
   │   A      B          C            │     A and B required;
   │                                 │     C optional, across aisle
   │ [1L_W] [1L_A] │ ║ │ [1R_A] [1R_W] │   ← row 1 (back), y = -0.95
   │           D                     │     D optional, behind B
   │                                 │
   └─────────────────────────────────┘
         BACK (-Y)

Seats are organized as:
    - Row 1 (back), Row 2 (middle), Row 3 (front)
    - Each row: window-left (W), aisle-left (A), aisle-right (A),
      window-right (W)
    - Naming: SEAT_<row>_<side>_<position> (e.g., SEAT_2L_W = row 2,
      left side, window seat)

ACTOR_A occupies the window seat of row 2 left (SEAT_2L_W).
ACTOR_B occupies the aisle seat of row 2 left (SEAT_2L_A), next to A.
This puts the canonical conversing pair side-by-side, sharing a row
with no eye contact possible without turning the head 90°.

Optional additions:
    - ACTOR_C at SEAT_2R_A (across the aisle from B) — the "stranger
      across the aisle" dynamic, or a fellow traveler engaged in a
      lateral-distance conversation
    - ACTOR_D at SEAT_1L_A (the row directly behind B) — enables the
      over-the-shoulder turn-around beat

All actors face +Y (forward). Scripts that need someone turning to
talk to a row-behind passenger override their face_target at scene-
realization time.

Coverage philosophy:
    - WIDE down the aisle — establishes the rigid grid geometry,
      classic vanishing-point composition, all rows visible
    - 2-SHOT FROM FRONT — A and B together, with row 3's empty
      seat backs framing the bottom of the frame
    - MCU each direction (across the aisle) — clean tight on each
      face from the 3/4 angle that actual public-transport
      cinematography uses
    - CAM_cu_a_clean: Close-Up of A
    - CAM_cu_b_clean: Close-Up of B
    - OTS B → A — over B's shoulder at A, very tight by the
      geometric constraint of paired seating (A and B's heads are
      0.55m apart)
    - PROFILE THROUGH WINDOW — from the aisle looking laterally
      across A and B at the window. The "watching the world go by"
      framing
    - OTS A → C across aisle — when C is present, the lateral-
      distance conversation across the central walkway

DESIGN NOTES:
    - Bus seats are a NEW asset (`bus_seat`), distinct from
      `dining_chair`. Tall backrest (z=0.45..1.30 above floor) is
      the signature element — gives every camera a foreground frame.
    - All 12 seats (3 rows × 4 each) are instantiated even when
      most are empty. Empty seats are exactly the visual point —
      they're the foreground occlusion that defines the archetype.
    - Lighting is hand-placed (cool_office preset positions don't
      fit a 2.55m-wide vehicle). Three ceiling-band lights down the
      cabin give even institutional fluorescent illumination; two
      lateral fills simulate daylight from the windows.
    - The catalog notes that real public-transport sequences use
      moving light sources (passing streetlights, sun through
      windows) for the kinetic feel. That's a render-time concern;
      the static reference frame uses steady lighting and lets Veo
      add motion-of-light at video-generation time.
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
    add_master, USE_FOR, make_camera, add_cu_pair,
)


META = {
    "archetype_id": "public_transport_row_seating",
    "version":      "1.0.0",
    "description":  "Two to four characters seated in the parallel "
                    "rows of a bus, train, or commuter rail. Forward-"
                    "facing rigidity: no natural eye contact, "
                    "conversation in profile or via lateral glance "
                    "or row-behind turn. Tall seat backs frame the "
                    "foreground of every shot.",
    "num_actors":   4,
    "min_actors":   2,
    "lighting_preset": "cool_office",
    "room_size_m":  [2.55, 6.0, 2.20],
}




# Blocking pattern — describes actor arrangement independently of environment.
BLOCKING_PATTERN = {
    "pattern_id": "side_by_side_seated_4p",
    "num_actors": 4,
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
            "face_target": "ACTOR_D",
        },
        {
            "slot_id": "ACTOR_D",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "face_to_face_OTS_2P"],
            "face_target": "ACTOR_A",
        },
    ],
    "hero_prop_surfaces": [],
}

# --- Vehicle geometry ---
CABIN_W = 2.55
CABIN_D = 6.0
CABIN_H = 2.20

# Seat columns (x positions)
SEAT_X_L_WINDOW = -1.05    # left side, outermost (against window)
SEAT_X_L_AISLE  = -0.50    # left side, innermost (against aisle)
SEAT_X_R_AISLE  = +0.50    # right side, innermost
SEAT_X_R_WINDOW = +1.05    # right side, outermost

# Row Y positions (vehicle is symmetric around y=0)
SEAT_Y_ROW_1 = -0.95    # back row
SEAT_Y_ROW_2 =  0.00    # middle (action row)
SEAT_Y_ROW_3 = +0.95    # front row

# Window strip on each side wall
WINDOW_Z_CENTER = 1.30
WINDOW_HEIGHT   = 0.55
WINDOW_LENGTH   = 5.00


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Cabin shell
    build_room_shell(rw, rd, rh,
                     floor_color=(0.22, 0.21, 0.20, 1.0),    # dark rubber/carpet
                     wall_color=(0.55, 0.55, 0.58, 1.0),     # light gray
                     ceiling_color=(0.78, 0.78, 0.80, 1.0))  # diffused ceiling

    # 2. Window strips on left + right walls (band of lighter
    # material that reads as "windows" — Veo fills in passing
    # scenery at render time)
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

    # 3. All 12 bus seats — 3 rows × 4 per row. All face +Y (yaw=0).
    # Empty seats provide the foreground occlusion that gives this
    # archetype its visual signature.
    seat_specs = []
    for row_id, row_y in [(1, SEAT_Y_ROW_1),
                          (2, SEAT_Y_ROW_2),
                          (3, SEAT_Y_ROW_3)]:
        for side, x_window, x_aisle in [("L", SEAT_X_L_WINDOW, SEAT_X_L_AISLE),
                                        ("R", SEAT_X_R_WINDOW, SEAT_X_R_AISLE)]:
            seat_specs.append({
                "id":  f"SEAT_{row_id}{side}_W",
                "xy":  (x_window, row_y),
            })
            seat_specs.append({
                "id":  f"SEAT_{row_id}{side}_A",
                "xy":  (x_aisle,  row_y),
            })

    seats_by_id = {}
    fixed = [
        {"id": "WindowLeft",  "asset_id": "_inline_box",
         "location": [-CABIN_W / 2 + 0.025, 0, WINDOW_Z_CENTER]},
        {"id": "WindowRight", "asset_id": "_inline_box",
         "location": [+CABIN_W / 2 - 0.025, 0, WINDOW_Z_CENTER]},
    ]
    for spec in seat_specs:
        sx, sy = spec["xy"]
        seat = append_asset(props_lib, "bus_seat", spec["id"],
                            (sx, sy, 0))
        if seat is None:
            seat = make_proxy(spec["id"], (0.45, 0.55, 1.30),
                              (sx, sy, 0.65))
        seats_by_id[spec["id"]] = seat
        fixed.append({
            "id": spec["id"],
            "asset_id": "bus_seat",
            "location": [sx, sy, 0],
            "yaw_deg": 0,
        })

    # 4. Custom lighting — three ceiling area lights along the cabin
    # length plus two lateral window fills (preset positions don't
    # fit the narrow 2.55m vehicle width)
    for tag, ly in [("LightFront", +2.0),
                    ("LightMid",    0.0),
                    ("LightBack",  -2.0)]:
        make_area_light(
            tag,
            location=(0, ly, CABIN_H - 0.10),
            target=(0, ly, 1.0),
            energy=140.0, size=1.50,
            color=(0.92, 0.95, 1.00))

    # Window-side daylight fills (warmer, simulate exterior light)
    make_area_light(
        "WindowFillLeft",
        location=(-CABIN_W / 2 - 0.50, 0, 1.30),
        target=(0, 0, 1.30),
        energy=200.0, size=2.0,
        color=(1.00, 0.97, 0.92))
    make_area_light(
        "WindowFillRight",
        location=(+CABIN_W / 2 + 0.50, 0, 1.30),
        target=(0, 0, 1.30),
        energy=200.0, size=2.0,
        color=(1.00, 0.97, 0.92))

    lighting = lighting_preset_meta(META["lighting_preset"])

    # 5. Actors — all face +Y (a far-forward target keeps everyone
    # locked toward the windshield direction)
    forward_target = (0, +5.0, 1.40)

    actors     = []
    actor_data = {}

    actor_specs = [
        ("ACTOR_A", "SEAT_2L_W", True,  "window_left_middle_row"),
        ("ACTOR_B", "SEAT_2L_A", True,  "aisle_left_middle_row"),
        ("ACTOR_C", "SEAT_2R_A", False, "aisle_right_middle_row"),
        ("ACTOR_D", "SEAT_1L_A", False, "aisle_left_back_row"),
    ]

    for actor_id, seat_id, required, position_label in actor_specs:
        seat = seats_by_id[seat_id]
        seat_xy = next(spec["xy"] for spec in seat_specs
                       if spec["id"] == seat_id)
        actor = append_asset(props_lib, "character_seated", actor_id,
                             (seat_xy[0], seat_xy[1], 0))
        if actor is None:
            actor = make_proxy(actor_id, (0.5, 0.5, 1.4),
                               (seat_xy[0], seat_xy[1], 0.7))
        adata = seat_actor(actor, seat,
                           face_target=forward_target,
                           posture="seated")
        actor_data[actor_id] = adata
        actors.append({
            "id": actor_id, "asset_id": "character_seated",
            "default_position": position_label,
            "role_hint": "passenger",
            "required": required, "posture": "seated",
        })

    # 6. No hero prop
    hero_props = []

    # 7. Cameras
    cameras = []

    a_eye = actor_data["ACTOR_A"]["eye"]
    b_eye = actor_data["ACTOR_B"]["eye"]

    # --- CAM_master_aisle: from the back of the vehicle, looking
    # straight down the center aisle. Vanishing-point composition,
    # all rows visible, classic public-transport establishing.
    #
    # Distance from (0, -2.50, 1.50) to (0, +2.50, 1.30): 5.00m.
    # 35mm vertical: 5.00 × 20.25/35 = 2.89m. Captures floor to
    # ceiling. Frame width 5.14m — wider than cabin (2.55m), so
    # walls fall outside frame edges with sky/exterior implied.
    cam_master = make_camera(
        "CAM_master_aisle",
        location=(0, -2.50, 1.50),
        target=(0, +2.50, 1.30),
        lens_mm=35.0, shot_type="WS",
        use_for=USE_FOR["master"] + ["vanishing_point",
                                     "transit_geometry"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_master.name, "type": "WS",
                    "use_for": list(USE_FOR["master"]) +
                               ["vanishing_point", "transit_geometry"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_master.data.lens})

    # --- CAM_2shot_a_b_front: from in front of A and B's row,
    # looking back at them. Row 3's empty seat backs frame the
    # bottom of the shot. Heads peek above the row-3 backrest tops.
    #
    # Camera at (-0.775, +2.0, 1.55) — between A's x and B's x,
    # 2m forward of their row, eye-level. Row 3 backrest tops at
    # z=1.30; camera ray to target z=1.40 passes over backrest
    # at z≈1.45, so backrests sit at lower frame edge.
    # Distance ~2.0m. 35mm vertical 1.16m — fits A/B's heads with
    # row-3 backrests as foreground.
    cam_2shot = make_camera(
        "CAM_2shot_a_b_front",
        location=(-0.775, +2.0, 1.55),
        target=(-0.775, 0, 1.40),
        lens_mm=35.0, shot_type="MS",
        use_for=USE_FOR["two_shot"] + ["seat_back_framing",
                                       "transit_geometry"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_2shot.name, "type": "MS",
                    "use_for": list(USE_FOR["two_shot"]) +
                               ["seat_back_framing",
                                "transit_geometry"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_2shot.data.lens})

    # --- CAM_mcu_a: clean MCU on A. Camera placed across the aisle
    # at the right-side aisle seat position, slightly forward, eye
    # level. B hidden so A reads cleanly. The 3/4 angle is what
    # actual public-transport cinematography uses (camera mounted
    # on the seat across from the subject).
    #
    # Camera at (+0.50, +0.30, 1.40). Distance to A's eye ~1.62m.
    # 50mm vertical 0.66m. MCU framing.
    a_hide = [f"{aid}:render+shadow" for aid in actor_data
              if aid != "ACTOR_A"]
    cam_mcu_a = make_camera(
        "CAM_mcu_a",
        location=(+0.50, +0.30, 1.40),
        target=(a_eye.x, a_eye.y, a_eye.z - 0.10),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["across_aisle",
                                        "transit_geometry"],
        hide=a_hide, clean=True,
    )
    cameras.append({"name": cam_mcu_a.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["across_aisle", "transit_geometry"],
                    "hide": list(a_hide), "clean": True,
                    "lens_mm": cam_mcu_a.data.lens})

    # --- CAM_mcu_b: clean MCU on B. Camera also across aisle but
    # angled differently — closer to right-aisle position, at B's
    # eye level. A hidden.
    b_hide = [f"{aid}:render+shadow" for aid in actor_data
              if aid != "ACTOR_B"]
    cam_mcu_b = make_camera(
        "CAM_mcu_b",
        location=(+0.50, +0.30, 1.40),
        target=(b_eye.x, b_eye.y, b_eye.z - 0.10),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["across_aisle",
                                        "transit_geometry"],
        hide=b_hide, clean=True,
    )
    cameras.append({"name": cam_mcu_b.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["across_aisle", "transit_geometry"],
                    "hide": list(b_hide), "clean": True,
                    "lens_mm": cam_mcu_b.data.lens})

    # --- CAM_ots_b_to_a: over B's left shoulder at A. B faces +Y
    # (yaw=0), so B's left shoulder is at world x = ACTOR_B.x - 0.20
    # = -0.70, at shoulder z=1.30 (B is seated, so shoulder is
    # lower than standing 1.50). "Behind B's left shoulder" means
    # in -Y direction.
    #
    # Camera at (-0.70, -0.40, 1.55) — behind B, slightly above
    # B's shoulder, looking forward and to the left at A. Distance
    # to A's eye ~0.71m. 50mm vertical 0.29m — necessarily very
    # tight by the geometric constraint of paired seating.
    cam_ots_b = make_camera(
        "CAM_ots_b_to_a",
        location=(-0.70, -0.40, 1.55),
        target=(a_eye.x, a_eye.y, a_eye.z - 0.10),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["ots"] + ["adjacent_seat",
                                  "transit_geometry"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_ots_b.name, "type": "MCU",
                    "use_for": list(USE_FOR["ots"]) +
                               ["adjacent_seat", "transit_geometry"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_ots_b.data.lens})

    # --- CAM_profile_window: from the aisle, looking laterally
    # across A and B toward the left window. Captures both actors
    # in profile against the moving exterior — the "watching the
    # world go by" framing.
    #
    # Camera height matches SEATED eye level (z=1.31), not standing
    # eye level — the shot reads as "another passenger's POV" rather
    # than looking down on the action. 28mm wide-angle is mandatory
    # because the foreground actor (B) is only ~0.70m from camera;
    # at 35mm the frame at B's depth is 0.38m vertical — too tight
    # to capture shoulders (z=1.10) AND heads (z=1.48). At 28mm
    # the frame at B's depth is 0.51m, comfortably fits both.
    #
    # Camera at (+0.20, 0, 1.31) — center of aisle, B's row,
    # seated-eye level. Target at (-1.27, 0, 1.30) — center of
    # left window strip. Aim is essentially horizontal lateral.
    cam_profile = make_camera(
        "CAM_profile_window",
        location=(+0.20, 0, 1.31),
        target=(-1.27, 0, 1.30),
        lens_mm=28.0, shot_type="MS",
        use_for=["profile", "transit_geometry",
                 "exterior_visible", "lateral_conversation"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_profile.name, "type": "MS",
                    "use_for": ["profile", "transit_geometry",
                                "exterior_visible",
                                "lateral_conversation"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_profile.data.lens})


    # --- Close-Ups (Clean CUs)
    a_cu_pos = a_eye + (Vector((0.50, 0.30, 1.40)) - a_eye) * 0.60
    b_cu_pos = b_eye + (Vector((0.50, 0.30, 1.40)) - b_eye) * 0.60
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
