"""
standing_sets/elevator_lobby.py
===============================
Standing set builder for elevator_lobby.
"""

from math import radians
from mathutils import Vector
import bpy

from asset_dsl import (
    AssetCollection,
    box, cylinder, cone, sphere, torus, plane,
    origin_empty,
)
from registry import register_set
from ._common import *


@register_set("elevator_lobby")
def build_elevator_lobby():
    """Elevator lobby + hallway — 13.0m × 6.0m × 2.8m. H-shape corridor.

    The cinematic hallway-with-elevators set. A main E-W corridor of
    2.5m width runs through the middle, with TWO PERPENDICULAR BRANCHES
    flanking each end — characters can walk to the elevators from off-
    camera (entering via the branches) and walk OFF-camera after leaving
    the elevators (turning left or right into the branches). This is
    the iconic blocking layout for chase scenes, paranoid waits, and
    the "doors ding open and someone emerges" moment.

    On the main hallway NORTH wall: two elevator doors (closed sliding
    METAL_BRUSHED_STEEL panels with frame trim and floor indicators),
    plus an UP/DOWN call button between them. Two office/apartment doors
    flank the elevators (one on each side, x=±3).

    On the main hallway SOUTH wall: two more office/apartment doors
    (x=±2), positioned to give actors a "knock at my door" or "enter/
    exit room" beat opposite from the elevators.

    At each end of the main hallway, the corridor OPENS into a 2.5m-wide
    perpendicular corridor running N-S (length 6m). These branches give
    actors a place to walk off-camera, and give the camera a long lens
    one-point-perspective shot down the main hallway with the branch
    receding past it.

    CINEMATIC VOCABULARY:
      * the_elevator_doors_ding_open
      * the_doors_close_just_in_time
      * the_lover_runs_to_catch_elevator
      * the_villain_emerges_from_elevator
      * the_two_people_meet_at_elevator (awkward small talk)
      * the_floor_indicator_watch_pose
      * the_dejected_office_worker_walk_home
      * the_chase_down_hallway
      * the_kubrick_one_point_perspective
      * the_lynch_corridor_dread
      * the_disappear_around_corner
      * the_someone_waits_at_my_door_at_night
      * the_panic_repeated_button_press_pose
      * the_office_drama_hallway_meeting
      * the_perp_walk_to_interrogation
      * the_one_last_look_back_before_doors_close

    DISTINCT FROM:
      - elevator: that's the INTERIOR of the elevator CAR (2×1.7×2.4m,
        closed box with mirror); this is the LOBBY OUTSIDE the elevator
        with corridor extending in 3 directions
      - house_hallway_foyer: residential narrow hallway with stairs
        and front door; this is wider commercial/hotel corridor with
        elevators and branching off-camera escape routes
      - office_open_floor: the bullpen workspace; this is the transitional
        corridor connecting offices to elevators
    """
    with AssetCollection("elevator_lobby") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 13.0
        D = 6.0
        H = 2.8
        WALL_T = 0.10
        WALL_W = -W / 2     # -6.5
        WALL_E = +W / 2     # +6.5
        WALL_S = -D / 2     # -3.0
        WALL_N = +D / 2     # +3.0

        # H-shape corridor extents:
        # Main hallway:  x range [-4, +4], y range [-1.25, +1.25]
        # West perp:     x range [-6.5, -4], y range [-3, +3]
        # East perp:     x range [+4, +6.5], y range [-3, +3]
        MAIN_X_LO = -4.0
        MAIN_X_HI = +4.0
        MAIN_Y_LO = -1.25
        MAIN_Y_HI = +1.25
        HALL_W_PERP = MAIN_X_LO - WALL_W       # 2.5 (perp corridor width)
        # Filled (solid building) regions:
        #   NORTH-CENTER:  x [-4, +4], y [+1.25, +3]
        #   SOUTH-CENTER:  x [-4, +4], y [-3, -1.25]

        # === ELEVATOR DOORS (on main hallway N wall) ===
        ELEV_DOOR_W = 1.20
        ELEV_DOOR_H = 2.10
        ELEV_X_POSITIONS = [-0.90, +0.90]    # 2 elevators, 1.8m apart
        ELEV_FRAME_T = 0.08
        ELEV_FRAME_DEPTH = 0.10

        # === INTERIOR DOORS (offices/apartments) ===
        # V2: north wall now has ONLY elevators (no office doors) — the
        # wall with elevators is the dedicated "elevator bank" face.
        # Office doors remain on the south wall only.
        INT_DOOR_W = 0.90
        INT_DOOR_H = 2.10
        DOORS_NORTH_X = []                   # was [-3.0, +3.0]; no doors on N wall
        DOORS_SOUTH_X = [-2.0, +2.0]

        # === CALL BUTTON (between elevators) ===
        CALL_BTN_X = 0.0
        CALL_BTN_Z = 1.20
        CALL_BTN_PLATE_W = 0.10
        CALL_BTN_PLATE_H = 0.20
        CALL_BTN_PLATE_D = 0.02

        # === MATERIALS ===
        MAT_FLOOR          = "CARPET_DARK"
        MAT_WALL           = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING        = "WALL_PAINT_OFF_WHITE"
        MAT_DOOR           = "WOOD_DARK"
        MAT_DOOR_TRIM      = "METAL_BRUSHED_STEEL"
        MAT_DOOR_HANDLE    = "METAL_BRUSHED_STEEL"
        MAT_ELEV_DOOR      = "METAL_BRUSHED_STEEL"
        MAT_ELEV_FRAME     = "STEEL_GREY_DARK"
        MAT_CALL_BASE      = "STEEL_GREY_DARK"
        MAT_CALL_LIGHT     = "EMISSIVE_SCREEN"
        MAT_FLOOR_IND_BASE = "STEEL_GREY_DARK"
        MAT_FLOOR_IND_LIGHT = "EMISSIVE_SCREEN"

        # === FLOOR & CEILING (single planes; walls block view of non-corridor) ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === EXTERIOR WALLS (bounding box) ===
        _wall_box("wall_W", (WALL_T, D, H),
                  (WALL_W - WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))
        _wall_box("wall_E", (WALL_T, D, H),
                  (WALL_E + WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))
        # North wall (dead-ends of perp branches; main hallway section
        # is handled separately below with elevator/door openings)
        _wall_box("wall_N_perp_W",
                  (HALL_W_PERP, WALL_T, H),
                  ((WALL_W + MAIN_X_LO) / 2, WALL_N + WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))
        _wall_box("wall_N_perp_E",
                  (HALL_W_PERP, WALL_T, H),
                  ((MAIN_X_HI + WALL_E) / 2, WALL_N + WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))
        # South wall (dead-ends of perp branches)
        _wall_box("wall_S_perp_W",
                  (HALL_W_PERP, WALL_T, H),
                  ((WALL_W + MAIN_X_LO) / 2, WALL_S - WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))
        _wall_box("wall_S_perp_E",
                  (HALL_W_PERP, WALL_T, H),
                  ((MAIN_X_HI + WALL_E) / 2, WALL_S - WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))

        # === INTERIOR WALLS at x=±4 (perp east/west boundaries with
        # opening for main hallway at y range [-1.25, +1.25]) ===
        # Each side has 2 segments: north of main hall and south of main hall
        for x_pos, normal_x, wall_id_label, body_offset_sign in [
            (MAIN_X_LO, -1, "west_perp_east", +1),    # body extends east (into solid)
            (MAIN_X_HI, +1, "east_perp_west", -1),    # body extends west (into solid)
        ]:
            body_x = x_pos + body_offset_sign * WALL_T / 2
            # North segment: y = +1.25 to +3
            n_len = WALL_N - MAIN_Y_HI
            tag = "neg4" if x_pos < 0 else "pos4"
            _wall_box(f"wall_int_x{tag}_N",
                      (WALL_T, n_len, H),
                      (body_x, (MAIN_Y_HI + WALL_N) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id=wall_id_label, wall_normal=(normal_x, 0, 0))
            # South segment: y = -3 to -1.25
            s_len = MAIN_Y_LO - WALL_S
            _wall_box(f"wall_int_x{tag}_S",
                      (WALL_T, s_len, H),
                      (body_x, (WALL_S + MAIN_Y_LO) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id=wall_id_label, wall_normal=(normal_x, 0, 0))

        # === MAIN HALLWAY NORTH WALL (y=+1.25) with elevators only ===
        # V2: no office doors on this wall (it's the elevator bank).
        # Wall body extends north (into north-center solid building)
        n_wall_body_y = MAIN_Y_HI + WALL_T / 2
        n_openings = sorted([
            (ELEV_X_POSITIONS[0] - ELEV_DOOR_W / 2,
             ELEV_X_POSITIONS[0] + ELEV_DOOR_W / 2,
             ELEV_DOOR_H, 'elev_W'),
            (ELEV_X_POSITIONS[1] - ELEV_DOOR_W / 2,
             ELEV_X_POSITIONS[1] + ELEV_DOOR_W / 2,
             ELEV_DOOR_H, 'elev_E'),
        ])
        prev_x = MAIN_X_LO
        for x0, x1, op_h, op_tag in n_openings:
            if x0 - prev_x > 0.001:
                seg_w = x0 - prev_x
                _wall_box(f"wall_main_N_seg_before_{op_tag}",
                          (seg_w, WALL_T, H),
                          ((prev_x + x0) / 2, n_wall_body_y, H / 2),
                          material=MAT_WALL,
                          wall_id="main_N", wall_normal=(0, -1, 0))
            # Lintel above opening
            lintel_h = H - op_h
            _wall_box(f"wall_main_N_lintel_{op_tag}",
                      (x1 - x0, WALL_T, lintel_h),
                      ((x0 + x1) / 2, n_wall_body_y, op_h + lintel_h / 2),
                      material=MAT_WALL,
                      wall_id="main_N", wall_normal=(0, -1, 0))
            prev_x = x1
        if MAIN_X_HI - prev_x > 0.001:
            seg_w = MAIN_X_HI - prev_x
            _wall_box("wall_main_N_seg_end",
                      (seg_w, WALL_T, H),
                      ((prev_x + MAIN_X_HI) / 2, n_wall_body_y, H / 2),
                      material=MAT_WALL,
                      wall_id="main_N", wall_normal=(0, -1, 0))

        # === MAIN HALLWAY SOUTH WALL (y=-1.25) with 2 office doors ===
        s_wall_body_y = MAIN_Y_LO - WALL_T / 2
        s_openings = sorted([
            (DOORS_SOUTH_X[0] - INT_DOOR_W / 2,
             DOORS_SOUTH_X[0] + INT_DOOR_W / 2,
             INT_DOOR_H, 'SW_door'),
            (DOORS_SOUTH_X[1] - INT_DOOR_W / 2,
             DOORS_SOUTH_X[1] + INT_DOOR_W / 2,
             INT_DOOR_H, 'SE_door'),
        ])
        prev_x = MAIN_X_LO
        for x0, x1, op_h, op_tag in s_openings:
            if x0 - prev_x > 0.001:
                seg_w = x0 - prev_x
                _wall_box(f"wall_main_S_seg_before_{op_tag}",
                          (seg_w, WALL_T, H),
                          ((prev_x + x0) / 2, s_wall_body_y, H / 2),
                          material=MAT_WALL,
                          wall_id="main_S", wall_normal=(0, +1, 0))
            lintel_h = H - op_h
            _wall_box(f"wall_main_S_lintel_{op_tag}",
                      (x1 - x0, WALL_T, lintel_h),
                      ((x0 + x1) / 2, s_wall_body_y, op_h + lintel_h / 2),
                      material=MAT_WALL,
                      wall_id="main_S", wall_normal=(0, +1, 0))
            prev_x = x1
        if MAIN_X_HI - prev_x > 0.001:
            seg_w = MAIN_X_HI - prev_x
            _wall_box("wall_main_S_seg_end",
                      (seg_w, WALL_T, H),
                      ((prev_x + MAIN_X_HI) / 2, s_wall_body_y, H / 2),
                      material=MAT_WALL,
                      wall_id="main_S", wall_normal=(0, +1, 0))

        # === OFFICE/APARTMENT DOORS (2 north + 2 south) ===
        for dx in DOORS_NORTH_X:
            tag = f"NW" if dx < 0 else f"NE"
            _interior_door_closed(
                f"office_door_{tag}",
                location=(dx, MAIN_Y_HI, INT_DOOR_H / 2),
                size_wh=(INT_DOOR_W, INT_DOOR_H),
                facing_deg=180,    # door faces south (into main hallway)
                mat_door=MAT_DOOR,
                mat_trim=MAT_DOOR_TRIM,
                mat_knob=MAT_DOOR_HANDLE,
                knob_side='R',
            )
        for dx in DOORS_SOUTH_X:
            tag = f"SW" if dx < 0 else f"SE"
            _interior_door_closed(
                f"office_door_{tag}",
                location=(dx, MAIN_Y_LO, INT_DOOR_H / 2),
                size_wh=(INT_DOOR_W, INT_DOOR_H),
                facing_deg=0,      # door faces north (into main hallway)
                mat_door=MAT_DOOR,
                mat_trim=MAT_DOOR_TRIM,
                mat_knob=MAT_DOOR_HANDLE,
                knob_side='R',
            )

        # === ELEVATOR DOORS (closed sliding panels, 2 panels per elevator) ===
        # Body is set INTO the wall slightly (the panels recess into door frame)
        elev_panel_y = MAIN_Y_HI + 0.025    # slightly behind the wall face
        for elev_idx, ex in enumerate(ELEV_X_POSITIONS, start=1):
            panel_w = ELEV_DOOR_W / 2 - 0.015     # small gap in middle
            for side, side_x_offset in [('L', -ELEV_DOOR_W / 4 - 0.0075),
                                         ('R', +ELEV_DOOR_W / 4 + 0.0075)]:
                box(f"elev_{elev_idx}_door_{side}",
                    (panel_w, 0.05, ELEV_DOOR_H),
                    (ex + side_x_offset, elev_panel_y, ELEV_DOOR_H / 2),
                    material=MAT_ELEV_DOOR)
            # Door frame trim (left, right, top — STEEL_GREY_DARK accent around door)
            frame_y = MAIN_Y_HI - 0.01
            # Left jamb (extends slightly past door height for the header overlap)
            box(f"elev_{elev_idx}_frame_L",
                (ELEV_FRAME_T, ELEV_FRAME_DEPTH, ELEV_DOOR_H + ELEV_FRAME_T),
                (ex - ELEV_DOOR_W / 2 - ELEV_FRAME_T / 2, frame_y,
                 (ELEV_DOOR_H + ELEV_FRAME_T) / 2),
                material=MAT_ELEV_FRAME)
            # Right jamb
            box(f"elev_{elev_idx}_frame_R",
                (ELEV_FRAME_T, ELEV_FRAME_DEPTH, ELEV_DOOR_H + ELEV_FRAME_T),
                (ex + ELEV_DOOR_W / 2 + ELEV_FRAME_T / 2, frame_y,
                 (ELEV_DOOR_H + ELEV_FRAME_T) / 2),
                material=MAT_ELEV_FRAME)
            # Header (top frame)
            box(f"elev_{elev_idx}_frame_top",
                (ELEV_DOOR_W + ELEV_FRAME_T * 2, ELEV_FRAME_DEPTH, ELEV_FRAME_T),
                (ex, frame_y, ELEV_DOOR_H + ELEV_FRAME_T / 2),
                material=MAT_ELEV_FRAME)
            # Floor indicator panel (above the frame header)
            ind_z = ELEV_DOOR_H + ELEV_FRAME_T + 0.15
            box(f"elev_{elev_idx}_floor_indicator_base",
                (0.50, 0.04, 0.20),
                (ex, MAIN_Y_HI - 0.02, ind_z),
                material=MAT_FLOOR_IND_BASE)
            box(f"elev_{elev_idx}_floor_indicator_screen",
                (0.40, 0.005, 0.10),
                (ex, MAIN_Y_HI - 0.043, ind_z),
                material=MAT_FLOOR_IND_LIGHT)

        # === CALL BUTTON PANEL (between the two elevators) ===
        box("elev_call_button_plate",
            (CALL_BTN_PLATE_W, CALL_BTN_PLATE_D, CALL_BTN_PLATE_H),
            (CALL_BTN_X, MAIN_Y_HI - CALL_BTN_PLATE_D / 2, CALL_BTN_Z),
            material=MAT_CALL_BASE)
        # UP button (small glowing square)
        box("elev_call_button_up",
            (0.04, 0.005, 0.04),
            (CALL_BTN_X, MAIN_Y_HI - CALL_BTN_PLATE_D - 0.003,
             CALL_BTN_Z + 0.05),
            material=MAT_CALL_LIGHT)
        # DOWN button
        box("elev_call_button_down",
            (0.04, 0.005, 0.04),
            (CALL_BTN_X, MAIN_Y_HI - CALL_BTN_PLATE_D - 0.003,
             CALL_BTN_Z - 0.05),
            material=MAT_CALL_LIGHT)

        # === LIGHTING ===
        # 4 ceiling fluorescents in main hallway (running E-W along centerline)
        for fx in [-3.0, -1.0, +1.0, +3.0]:
            _ceiling_fluorescent(
                f"main_fluor_x{fx:+.1f}".replace('+', 'p').replace('-', 'n').replace('.', '_'),
                location_xy=(fx, 0),
                ceiling_z=H,
                size_xy=(1.20, 0.30),
                light_energy=150,
            )
        # 2 fluorescents in west perp (along the branch, running N-S long axis)
        for fy in [-1.8, +1.8]:
            _ceiling_fluorescent(
                f"perp_W_fluor_y{fy:+.1f}".replace('+', 'p').replace('-', 'n').replace('.', '_'),
                location_xy=(-5.25, fy),
                ceiling_z=H,
                size_xy=(0.30, 1.20),
                light_energy=150,
            )
        # 2 fluorescents in east perp
        for fy in [-1.8, +1.8]:
            _ceiling_fluorescent(
                f"perp_E_fluor_y{fy:+.1f}".replace('+', 'p').replace('-', 'n').replace('.', '_'),
                location_xy=(+5.25, fy),
                ceiling_z=H,
                size_xy=(0.30, 1.20),
                light_energy=150,
            )

        # === ACTION ZONES ===
        # 1. mid_hallway_zone — center of main hall, chase blocking
        action_zone(ac, "mid_hallway_zone",
                    (0, 0, 0),
                    facing_deg=90,    # facing E (toward east branch)
                    archetype_tags=[
                        "single_open", "in_hallway",
                        "the_chase_down_hallway",
                        "the_kubrick_one_point_perspective",
                        "the_lynch_corridor_dread",
                        "the_walking_with_purpose_pose",
                        "the_office_drama_hallway_meeting",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 2. at_elevator_1_zone — in front of west elevator
        action_zone(ac, "at_elevator_1_zone",
                    (ELEV_X_POSITIONS[0], +0.5, 0),
                    facing_deg=0,    # facing N (toward elevator doors)
                    archetype_tags=[
                        "single_close", "at_elevator",
                        "the_elevator_doors_ding_open",
                        "waiting_for_elevator",
                        "the_floor_indicator_watch_pose",
                        "the_doors_close_just_in_time",
                        "the_one_last_look_back_before_doors_close",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 3. at_elevator_2_zone — in front of east elevator
        action_zone(ac, "at_elevator_2_zone",
                    (ELEV_X_POSITIONS[1], +0.5, 0),
                    facing_deg=0,    # facing N
                    archetype_tags=[
                        "single_close", "at_elevator",
                        "the_villain_emerges_from_elevator",
                        "the_lover_runs_to_catch_elevator",
                        "waiting_for_elevator",
                        "the_two_people_meet_at_elevator",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 4. at_call_button_zone — pressing UP/DOWN button
        action_zone(ac, "at_call_button_zone",
                    (CALL_BTN_X, +0.7, 0),
                    facing_deg=0,    # facing N (toward button)
                    archetype_tags=[
                        "single_close", "at_call_button",
                        "pressing_elevator_button",
                        "the_panic_repeated_button_press_pose",
                        "waiting_for_elevator",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 5. at_office_door_SW_zone
        # V2: NW/NE office door zones removed (those doors no longer
        # exist on the elevator-bank wall). SW/SE remain.
        action_zone(ac, "at_office_door_SW_zone",
                    (DOORS_SOUTH_X[0], -0.7, 0),
                    facing_deg=180,    # facing S (toward door)
                    archetype_tags=[
                        "single_close", "doorway_threshold",
                        "knocking_at_door",
                        "entering_office",
                        "the_keycard_swipe_pose",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 6. at_office_door_SE_zone
        action_zone(ac, "at_office_door_SE_zone",
                    (DOORS_SOUTH_X[1], -0.7, 0),
                    facing_deg=180,
                    archetype_tags=[
                        "single_close", "doorway_threshold",
                        "knocking_at_door",
                        "entering_office",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 7. in_west_perp_branch_zone — off-camera position in west perp
        # (character has "disappeared around the corner")
        action_zone(ac, "in_west_perp_branch_zone",
                    (-5.25, +2.0, 0),
                    facing_deg=180,    # facing S (away from main hall, walking off)
                    archetype_tags=[
                        "single_open", "in_perpendicular_branch",
                        "the_disappear_around_corner",
                        "off_camera_walk_pose",
                        "in_west_branch",
                        "approaching_main_hallway_from_branch",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 8. in_east_perp_branch_zone — off-camera position in east perp
        action_zone(ac, "in_east_perp_branch_zone",
                    (+5.25, -2.0, 0),
                    facing_deg=0,    # facing N (toward main hall, approaching)
                    archetype_tags=[
                        "single_open", "in_perpendicular_branch",
                        "the_disappear_around_corner",
                        "off_camera_walk_pose",
                        "in_east_branch",
                        "approaching_main_hallway_from_branch",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # === SNAP POINTS ===
        # Elevator door faces (for the "ding" arrival framing)
        for elev_idx, ex in enumerate(ELEV_X_POSITIONS, start=1):
            ac.snap(f"elevator_{elev_idx}_door_face",
                    (ex, MAIN_Y_HI, ELEV_DOOR_H / 2))
            ac.snap(f"elevator_{elev_idx}_floor_indicator_face",
                    (ex, MAIN_Y_HI,
                     ELEV_DOOR_H + ELEV_FRAME_T + 0.15))
        # Call button (for finger-press close-up framing)
        ac.snap("call_button_face",
                (CALL_BTN_X, MAIN_Y_HI, CALL_BTN_Z))
        # Office door faces
        for dx in DOORS_NORTH_X:
            tag = "NW" if dx < 0 else "NE"
            ac.snap(f"office_door_{tag}_face",
                    (dx, MAIN_Y_HI, INT_DOOR_H / 2))
        for dx in DOORS_SOUTH_X:
            tag = "SW" if dx < 0 else "SE"
            ac.snap(f"office_door_{tag}_face",
                    (dx, MAIN_Y_LO, INT_DOOR_H / 2))
        # Hall corner reference points (for one-point perspective shots)
        ac.snap("west_intersection_C",
                (MAIN_X_LO, 0, H / 2))
        ac.snap("east_intersection_C",
                (MAIN_X_HI, 0, H / 2))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -1.50, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 6.00 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -1.50, 1.5))
        ac.snap("anchor_target_wall_north", (0, 3.00, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 1.50, 1.5))
        ac.snap("anchor_target_wall_south", (0, -3.00, 1.5))

        ac.snap("anchor_cam_wall_east", (-5.00, 0, 1.5))
        ac.snap("anchor_target_wall_east", (6.50, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (5.00, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-6.50, 0, 1.5))
