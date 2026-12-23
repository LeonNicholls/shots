"""
standing_sets/airplane_cabin.py
===============================
Standing set builder for airplane_cabin.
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


@register_set("airplane_cabin")
def build_airplane_cabin():
    """Airplane Cabin — 3.6m × 5.5m × 2.2m. Narrow-body economy cabin.

    The iconic 3-3 economy class cabin. 5 rows of 6 passenger seats
    separated by a narrow 0.58m center aisle. Overhead bins running the
    full length on both sides taper the cabin width at bin level
    (0.80m aisle between bins) — the recognizable airplane "tube"
    shape. Small rectangular windows along each side wall, one per
    row, EMIT daylight (EMISSIVE_DAYLIGHT_SKY) as the iconic in-cabin
    light source — every face by a window is half lit by sky-blue
    daylight and half by warm strip light from the bin underside.

    The cabin runs N-S with forward (cockpit/nose) at +Y and aft
    (galley/lavatory) at -Y. Seats face forward (+Y direction). Rows
    are at 0.85m pitch (standard economy). Row 3 (y=0) is the canonical
    "camera row" with action zones positioned at each of the six seats
    plus aisle positions for cart service, bathroom queues, and
    overhead-bin reaches.

    CINEMATIC VOCABULARY:
      * the_window_seat_stare (Lost in Translation, Up in the Air)
      * the_lost_in_translation_pose
      * the_middle_seat_anxiety (squished between strangers)
      * the_aisle_seat_boundary
      * the_cart_service_pose
      * the_flight_attendant_stance
      * the_pre_flight_safety_demo
      * the_turbulence_grip_armrest
      * the_asleep_on_neighbor_shoulder
      * the_reading_paperback_under_light
      * the_laptop_work_on_tray_table
      * the_is_there_a_doctor_pose
      * the_overhead_bin_open_pose
      * the_bourne_seatback_exchange
      * the_bathroom_queue_pose
      * the_in_flight_contemplation
      * the_passenger_swap_in_aisle

    DISTINCT FROM:
      - Any other set in the library — this is the FIRST transportation
        set. No comparable confined-tube interior with rows of seats
        and daylight windows exists otherwise.
      - It is NOT a bus (which would have larger windows and a
        different seat configuration), NOT a train (which has facing
        seats), NOT a car (single row).
    """
    with AssetCollection("airplane_cabin") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 3.6     # cabin width (real 737 is 3.54m)
        D = 8.5     # total length: 1.5m galley + 5.5m cabin + 1.5m lavatory
        H = 2.2     # cabin height at ceiling
        WALL_T = 0.10
        WALL_W = -W / 2     # -1.80
        WALL_E = +W / 2     # +1.80
        WALL_S = -D / 2     # -4.25 (lavatory back wall)
        WALL_N = +D / 2     # +4.25 (galley back wall)

        # === SECTION BOUNDARIES ===
        # The cabin is the seat area in the middle. Passengers face
        # FORWARD (+Y, toward cockpit/nose). Lavatories extend NORTH
        # (toward cockpit, in front of seated passengers), GALLEY
        # extends SOUTH (toward tail, behind seated passengers). The
        # aisle flows continuously through all three sections.
        CABIN_Y_LO = -2.75       # cabin-galley transition (galley is south/aft)
        CABIN_Y_HI = +2.75       # cabin-lavatory transition (lavatory is north/forward)
        GALLEY_Y_LO = WALL_S             # -4.25 (galley back wall, tail)
        GALLEY_Y_HI = CABIN_Y_LO         # -2.75
        LAVATORY_Y_LO = CABIN_Y_HI       # +2.75
        LAVATORY_Y_HI = WALL_N           # +4.25 (lavatory back wall, forward)

        # === SEAT LAYOUT (3-3 economy config) ===
        N_ROWS = 5
        ROW_PITCH = 0.85
        # Row y positions centered on y=0: [-1.7, -0.85, 0, +0.85, +1.7]
        ROW_Y_POSITIONS = [(-N_ROWS / 2 + i + 0.5) * ROW_PITCH
                            for i in range(N_ROWS)]

        # 6 seats per row: 3 west block + 3 east block (window-middle-aisle)
        SEAT_X_W_WINDOW = -1.50
        SEAT_X_W_MIDDLE = -1.00
        SEAT_X_W_AISLE  = -0.50
        SEAT_X_E_AISLE  = +0.50
        SEAT_X_E_MIDDLE = +1.00
        SEAT_X_E_WINDOW = +1.50

        SEAT_X_POSITIONS = [
            SEAT_X_W_WINDOW, SEAT_X_W_MIDDLE, SEAT_X_W_AISLE,
            SEAT_X_E_AISLE,  SEAT_X_E_MIDDLE, SEAT_X_E_WINDOW,
        ]

        # Seat dimensions
        SEAT_W_DIM = 0.42        # along x (seat width)
        SEAT_D_DIM = 0.48        # along y (seat depth, cushion)
        CUSHION_H = 0.10
        SEAT_HEIGHT = 0.46       # z center of cushion
        BACK_H = 0.70
        BACK_THICK = 0.08

        # === AISLE ===
        # Aisle x range: from east face of W aisle seat (-0.29) to west face of E aisle seat (+0.29)
        AISLE_X_LO = SEAT_X_W_AISLE + SEAT_W_DIM / 2    # -0.29
        AISLE_X_HI = SEAT_X_E_AISLE - SEAT_W_DIM / 2    # +0.29

        # === OVERHEAD BINS ===
        BIN_DEPTH = 1.40         # x extent (from wall toward aisle)
        BIN_BOTTOM_Z = 1.80
        BIN_TOP_Z = H             # touches ceiling
        BIN_X_W_C = WALL_W + BIN_DEPTH / 2     # -1.10
        BIN_X_E_C = WALL_E - BIN_DEPTH / 2     # +1.10
        BIN_Y_LO = CABIN_Y_LO + 0.10    # -2.65 (bins stay in cabin section)
        BIN_Y_HI = CABIN_Y_HI - 0.10    # +2.65
        BIN_LEN = BIN_Y_HI - BIN_Y_LO          # 5.30
        BIN_H = BIN_TOP_Z - BIN_BOTTOM_Z       # 0.40

        # === WINDOWS (per row, both sides) ===
        WINDOW_W_Y = 0.25         # window width (along y, cabin length)
        WINDOW_H_Z = 0.35         # window height
        WINDOW_DEPTH = 0.04       # depth (into cabin from wall)
        WINDOW_Z_C = 1.10         # eye-level when seated

        # === STRIP LIGHTS (under bin underside, full length) ===
        STRIP_W = 0.10
        STRIP_H = 0.02
        STRIP_Z = BIN_BOTTOM_Z - STRIP_H / 2 - 0.005

        # === ARMRESTS ===
        ARMREST_W = 0.04
        ARMREST_D = 0.50
        ARMREST_H = 0.05
        ARMREST_Z = SEAT_HEIGHT + CUSHION_H / 2 + ARMREST_H / 2

        # === MATERIALS ===
        MAT_FLOOR          = "CARPET_DARK"
        MAT_WALL           = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING        = "WALL_PAINT_OFF_WHITE"
        MAT_SEAT_FABRIC    = "FABRIC_NEUTRAL"
        MAT_SEAT_FRAME     = "STEEL_GREY_DARK"
        MAT_BIN            = "WALL_PAINT_OFF_WHITE"
        MAT_WINDOW         = "EMISSIVE_DAYLIGHT_SKY"
        MAT_STRIP_LIGHT    = "EMISSIVE_FLUORESCENT"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === WALLS (4 plain bounding walls) ===
        _wall_box("wall_W", (WALL_T, D, H),
                  (WALL_W - WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))
        _wall_box("wall_E", (WALL_T, D, H),
                  (WALL_E + WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))
        _wall_box("wall_N_forward", (W, WALL_T, H),
                  (0, WALL_N + WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="north_forward", wall_normal=(0, -1, 0))
        _wall_box("wall_S_aft", (W, WALL_T, H),
                  (0, WALL_S - WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="south_aft", wall_normal=(0, +1, 0))

        # === PASSENGER SEATS (5 rows × 6 seats = 30 seats) ===
        for row_idx, row_y in enumerate(ROW_Y_POSITIONS, start=1):
            for seat_idx, sx in enumerate(SEAT_X_POSITIONS, start=1):
                # Cushion (horizontal pad)
                box(f"row{row_idx}_seat{seat_idx}_cushion",
                    (SEAT_W_DIM, SEAT_D_DIM, CUSHION_H),
                    (sx, row_y, SEAT_HEIGHT),
                    material=MAT_SEAT_FABRIC)
                # Back (vertical, south of cushion — seat faces +Y forward)
                back_y = row_y - SEAT_D_DIM / 2 - BACK_THICK / 2
                back_z = SEAT_HEIGHT + CUSHION_H / 2 + BACK_H / 2
                box(f"row{row_idx}_seat{seat_idx}_back",
                    (SEAT_W_DIM, BACK_THICK, BACK_H),
                    (sx, back_y, back_z),
                    material=MAT_SEAT_FABRIC)

        # === ARMRESTS (between seats within each block) ===
        # West block: armrests between window-middle and middle-aisle (2 per row)
        # East block: armrests between aisle-middle and middle-window (2 per row)
        for row_idx, row_y in enumerate(ROW_Y_POSITIONS, start=1):
            armrest_xs_W = [
                (SEAT_X_W_WINDOW + SEAT_X_W_MIDDLE) / 2,    # -1.25
                (SEAT_X_W_MIDDLE + SEAT_X_W_AISLE) / 2,     # -0.75
            ]
            armrest_xs_E = [
                (SEAT_X_E_AISLE + SEAT_X_E_MIDDLE) / 2,     # +0.75
                (SEAT_X_E_MIDDLE + SEAT_X_E_WINDOW) / 2,    # +1.25
            ]
            for side_tag, armrest_xs in [('W', armrest_xs_W),
                                          ('E', armrest_xs_E)]:
                for ax_idx, ax in enumerate(armrest_xs, start=1):
                    box(f"row{row_idx}_armrest_{side_tag}_{ax_idx}",
                        (ARMREST_W, ARMREST_D, ARMREST_H),
                        (ax, row_y, ARMREST_Z),
                        material=MAT_SEAT_FRAME)

        # === OVERHEAD BINS (2 long boxes flanking the ceiling) ===
        for side, bin_x_c in [('W', BIN_X_W_C), ('E', BIN_X_E_C)]:
            box(f"overhead_bin_{side}",
                (BIN_DEPTH, BIN_LEN, BIN_H),
                (bin_x_c, (BIN_Y_LO + BIN_Y_HI) / 2,
                 (BIN_BOTTOM_Z + BIN_TOP_Z) / 2),
                material=MAT_BIN)

        # === WINDOWS (one per row, both sides, emissive daylight) ===
        for row_idx, row_y in enumerate(ROW_Y_POSITIONS, start=1):
            # West window (against west wall, slightly proud into cabin)
            box(f"window_W_row{row_idx}",
                (WINDOW_DEPTH, WINDOW_W_Y, WINDOW_H_Z),
                (WALL_W + WINDOW_DEPTH / 2, row_y, WINDOW_Z_C),
                material=MAT_WINDOW)
            # East window
            box(f"window_E_row{row_idx}",
                (WINDOW_DEPTH, WINDOW_W_Y, WINDOW_H_Z),
                (WALL_E - WINDOW_DEPTH / 2, row_y, WINDOW_Z_C),
                material=MAT_WINDOW)

        # === STRIP LIGHTS (under each bin, full cabin length) ===
        # Position just inboard of bin underside, glow toward aisle
        for side, x_pos in [
            ('W', BIN_X_W_C + BIN_DEPTH / 2 - STRIP_W / 2 - 0.05),
            ('E', BIN_X_E_C - BIN_DEPTH / 2 + STRIP_W / 2 + 0.05),
        ]:
            box(f"strip_light_{side}",
                (STRIP_W, BIN_LEN, STRIP_H),
                (x_pos, (BIN_Y_LO + BIN_Y_HI) / 2, STRIP_Z),
                material=MAT_STRIP_LIGHT)

        # Note: cabin lighting is provided ENTIRELY by emissive windows
        # + strip lights. Galley adds a fluorescent for the FA work area.

        # === GALLEY (south extension, y -4.25 to -2.75, BEHIND passengers) ===
        # Side cabinets along E/W walls, counter + overhead unit across
        # the back (south end, tail of aircraft). The corridor flows
        # south into the open work area between the side cabinets,
        # terminating at the back counter at the tail.
        MAT_GALLEY_CABINET    = "STEEL_GREY_DARK"
        MAT_GALLEY_COUNTER_TOP = "METAL_BRUSHED_STEEL"
        MAT_APPLIANCE         = "STEEL_GREY_DARK"
        MAT_APPLIANCE_SCREEN  = "EMISSIVE_SCREEN"

        # Galley side cabinet dimensions
        GALLEY_CAB_DEPTH = 0.50       # x depth from wall
        GALLEY_CAB_X_W_LO = WALL_W                # -1.80
        GALLEY_CAB_X_W_HI = WALL_W + GALLEY_CAB_DEPTH    # -1.30
        GALLEY_CAB_X_E_LO = WALL_E - GALLEY_CAB_DEPTH    # +1.30
        GALLEY_CAB_X_E_HI = WALL_E                # +1.80
        GALLEY_CAB_Y_LO = GALLEY_Y_LO             # -4.25
        GALLEY_CAB_Y_HI = GALLEY_Y_HI - 0.10      # -2.85 (slight inset from cabin)
        GALLEY_CAB_LEN = GALLEY_CAB_Y_HI - GALLEY_CAB_Y_LO    # 1.40

        # West galley cabinet (tall floor-to-ceiling unit)
        box("galley_cab_W",
            (GALLEY_CAB_DEPTH, GALLEY_CAB_LEN, H),
            ((GALLEY_CAB_X_W_LO + GALLEY_CAB_X_W_HI) / 2,
             (GALLEY_CAB_Y_LO + GALLEY_CAB_Y_HI) / 2, H / 2),
            material=MAT_GALLEY_CABINET)
        # East galley cabinet (mirror)
        box("galley_cab_E",
            (GALLEY_CAB_DEPTH, GALLEY_CAB_LEN, H),
            ((GALLEY_CAB_X_E_LO + GALLEY_CAB_X_E_HI) / 2,
             (GALLEY_CAB_Y_LO + GALLEY_CAB_Y_HI) / 2, H / 2),
            material=MAT_GALLEY_CABINET)

        # Back counter (across the SOUTH end of galley, between side cabinets)
        GALLEY_COUNTER_X_LO = GALLEY_CAB_X_W_HI        # -1.30
        GALLEY_COUNTER_X_HI = GALLEY_CAB_X_E_LO        # +1.30
        GALLEY_COUNTER_W = GALLEY_COUNTER_X_HI - GALLEY_COUNTER_X_LO    # 2.60
        GALLEY_COUNTER_Y_LO = GALLEY_Y_LO              # -4.25 (back wall)
        GALLEY_COUNTER_Y_HI = -3.75                    # 0.50m from back wall
        GALLEY_COUNTER_D = GALLEY_COUNTER_Y_HI - GALLEY_COUNTER_Y_LO    # 0.50
        GALLEY_COUNTER_H_DIM = 1.00
        GALLEY_COUNTER_TOP_T = 0.04
        GALLEY_OVERHEAD_Z_LO = 1.40
        GALLEY_OVERHEAD_Z_HI = H

        # Counter body
        box("galley_counter_body",
            (GALLEY_COUNTER_W, GALLEY_COUNTER_D, GALLEY_COUNTER_H_DIM),
            ((GALLEY_COUNTER_X_LO + GALLEY_COUNTER_X_HI) / 2,
             (GALLEY_COUNTER_Y_LO + GALLEY_COUNTER_Y_HI) / 2,
             GALLEY_COUNTER_H_DIM / 2),
            material=MAT_GALLEY_CABINET)
        # Counter top (stainless, with slight overhang on cabin side = +Y)
        box("galley_counter_top",
            (GALLEY_COUNTER_W, GALLEY_COUNTER_D + 0.05, GALLEY_COUNTER_TOP_T),
            ((GALLEY_COUNTER_X_LO + GALLEY_COUNTER_X_HI) / 2,
             (GALLEY_COUNTER_Y_LO + GALLEY_COUNTER_Y_HI) / 2 + 0.025,
             GALLEY_COUNTER_H_DIM + GALLEY_COUNTER_TOP_T / 2),
            material=MAT_GALLEY_COUNTER_TOP)
        # Overhead cabinet (mounted under ceiling above counter)
        box("galley_overhead_cabinet",
            (GALLEY_COUNTER_W, GALLEY_COUNTER_D,
             GALLEY_OVERHEAD_Z_HI - GALLEY_OVERHEAD_Z_LO),
            ((GALLEY_COUNTER_X_LO + GALLEY_COUNTER_X_HI) / 2,
             (GALLEY_COUNTER_Y_LO + GALLEY_COUNTER_Y_HI) / 2,
             (GALLEY_OVERHEAD_Z_LO + GALLEY_OVERHEAD_Z_HI) / 2),
            material=MAT_GALLEY_CABINET)

        # Coffee maker (on counter, west position)
        APPLIANCE_W = 0.30
        APPLIANCE_H = 0.40
        APPLIANCE_Z_C = GALLEY_COUNTER_H_DIM + GALLEY_COUNTER_TOP_T + APPLIANCE_H / 2
        # Counter is at south end; appliances face NORTH (cabin side) for visibility
        APPLIANCE_Y_C = -4.00    # center of counter top
        box("galley_coffee_maker_body",
            (APPLIANCE_W, APPLIANCE_W, APPLIANCE_H),
            (-0.50, APPLIANCE_Y_C, APPLIANCE_Z_C),
            material=MAT_APPLIANCE)
        # Coffee maker screen (small emissive face, facing cabin = +Y)
        box("galley_coffee_maker_screen",
            (APPLIANCE_W - 0.06, 0.005, 0.06),
            (-0.50, APPLIANCE_Y_C + APPLIANCE_W / 2 + 0.003,
             APPLIANCE_Z_C + 0.10),
            material=MAT_APPLIANCE_SCREEN)
        # Oven/warmer (on counter, east position)
        box("galley_oven_body",
            (APPLIANCE_W, APPLIANCE_W, APPLIANCE_H),
            (+0.50, APPLIANCE_Y_C, APPLIANCE_Z_C),
            material=MAT_APPLIANCE)
        # Oven screen (facing cabin = +Y)
        box("galley_oven_screen",
            (APPLIANCE_W - 0.06, 0.005, 0.06),
            (+0.50, APPLIANCE_Y_C + APPLIANCE_W / 2 + 0.003,
             APPLIANCE_Z_C + 0.10),
            material=MAT_APPLIANCE_SCREEN)

        # Galley work-area fluorescent (brighter than cabin)
        _ceiling_fluorescent(
            "galley_fluor",
            location_xy=(0, -3.30),
            ceiling_z=H,
            size_xy=(1.20, 0.30),
            light_energy=180,    # slightly brighter than cabin
        )

        # === LAVATORIES (north extension, y +2.75 to +4.25, FORWARD of passengers) ===
        # Two booths flanking a 1.4m-wide central walkway, located at
        # the front of the cabin (forward toward cockpit). Booth doors
        # face inward (toward the walkway). Partial south walls at
        # y=+2.75 close off the booths from the cabin while leaving
        # the central walkway open as a corridor continuation.
        MAT_LAV_DOOR = "WOOD_DARK"

        LAV_X_W_OUTER = WALL_W                # -1.80 (booth west wall = cabin west wall)
        LAV_X_W_INNER = -0.70                 # booth east wall (with door)
        LAV_X_E_INNER = +0.70                 # mirror
        LAV_X_E_OUTER = WALL_E                # +1.80
        LAV_DOOR_W = 0.55
        LAV_DOOR_H = 1.95
        LAV_DOOR_Y_C = (LAVATORY_Y_LO + LAVATORY_Y_HI) / 2    # +3.50

        # === Lavatory SOUTH walls (partial, with central walkway opening) ===
        # West lav south wall: from west wall to west lav's east wall
        west_lavS_len = LAV_X_W_INNER - LAV_X_W_OUTER    # 1.10
        # Cabin-facing face at y=+2.75 (LAVATORY_Y_LO); wall body extends NORTH into lav
        lav_S_wall_body_y = LAVATORY_Y_LO + WALL_T / 2    # +2.80 (body north of +2.75)
        _wall_box("wall_lav_S_W",
                  (west_lavS_len, WALL_T, H),
                  ((LAV_X_W_OUTER + LAV_X_W_INNER) / 2,
                   lav_S_wall_body_y, H / 2),
                  material=MAT_WALL,
                  wall_id="lav_south", wall_normal=(0, -1, 0))
        # East lav south wall (mirror)
        east_lavS_len = LAV_X_E_OUTER - LAV_X_E_INNER    # 1.10
        _wall_box("wall_lav_S_E",
                  (east_lavS_len, WALL_T, H),
                  ((LAV_X_E_INNER + LAV_X_E_OUTER) / 2,
                   lav_S_wall_body_y, H / 2),
                  material=MAT_WALL,
                  wall_id="lav_south", wall_normal=(0, -1, 0))

        # === Lavatory INNER walls (with door openings, facing the walkway) ===
        # West lav east wall (at x=-0.70, separating west lav from walkway)
        # Body extends west (into lav interior); face at x=-0.70 visible from walkway
        lav_W_east_body_x = LAV_X_W_INNER - WALL_T / 2    # -0.75
        # North wall segment of inner wall (above door, toward forward bulkhead)
        n_seg_y0 = LAV_DOOR_Y_C + LAV_DOOR_W / 2    # +3.775
        n_seg_y1 = LAVATORY_Y_HI                     # +4.25
        n_seg_len = n_seg_y1 - n_seg_y0
        if n_seg_len > 0.001:
            _wall_box("wall_lav_W_east_N_seg",
                      (WALL_T, n_seg_len, H),
                      (lav_W_east_body_x, (n_seg_y0 + n_seg_y1) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="west_lav_east", wall_normal=(+1, 0, 0))
        # South wall segment of inner wall (below door, toward cabin)
        s_seg_y0 = LAVATORY_Y_LO                     # +2.75
        s_seg_y1 = LAV_DOOR_Y_C - LAV_DOOR_W / 2    # +3.225
        s_seg_len = s_seg_y1 - s_seg_y0
        if s_seg_len > 0.001:
            _wall_box("wall_lav_W_east_S_seg",
                      (WALL_T, s_seg_len, H),
                      (lav_W_east_body_x, (s_seg_y0 + s_seg_y1) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="west_lav_east", wall_normal=(+1, 0, 0))
        # Lintel above door
        lav_lintel_h = H - LAV_DOOR_H    # 0.25
        _wall_box("wall_lav_W_east_lintel",
                  (WALL_T, LAV_DOOR_W, lav_lintel_h),
                  (lav_W_east_body_x, LAV_DOOR_Y_C, LAV_DOOR_H + lav_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="west_lav_east", wall_normal=(+1, 0, 0))

        # East lav west wall (mirror at x=+0.70)
        lav_E_west_body_x = LAV_X_E_INNER + WALL_T / 2    # +0.75
        if n_seg_len > 0.001:
            _wall_box("wall_lav_E_west_N_seg",
                      (WALL_T, n_seg_len, H),
                      (lav_E_west_body_x, (n_seg_y0 + n_seg_y1) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="east_lav_west", wall_normal=(-1, 0, 0))
        if s_seg_len > 0.001:
            _wall_box("wall_lav_E_west_S_seg",
                      (WALL_T, s_seg_len, H),
                      (lav_E_west_body_x, (s_seg_y0 + s_seg_y1) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="east_lav_west", wall_normal=(-1, 0, 0))
        _wall_box("wall_lav_E_west_lintel",
                  (WALL_T, LAV_DOOR_W, lav_lintel_h),
                  (lav_E_west_body_x, LAV_DOOR_Y_C, LAV_DOOR_H + lav_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="east_lav_west", wall_normal=(-1, 0, 0))

        # === LAVATORY DOORS (both booths) ===
        _interior_door_closed(
            "lavatory_door_W",
            location=(LAV_X_W_INNER, LAV_DOOR_Y_C, LAV_DOOR_H / 2),
            size_wh=(LAV_DOOR_W, LAV_DOOR_H),
            facing_deg=90,    # door faces east (into central walkway)
            mat_door=MAT_LAV_DOOR,
            mat_trim=MAT_SEAT_FRAME,
            mat_knob="METAL_BRUSHED_STEEL",
            knob_side='R',
        )
        _interior_door_closed(
            "lavatory_door_E",
            location=(LAV_X_E_INNER, LAV_DOOR_Y_C, LAV_DOOR_H / 2),
            size_wh=(LAV_DOOR_W, LAV_DOOR_H),
            facing_deg=270,    # door faces west
            mat_door=MAT_LAV_DOOR,
            mat_trim=MAT_SEAT_FRAME,
            mat_knob="METAL_BRUSHED_STEEL",
            knob_side='L',
        )

        # Note: cabin lighting is provided ENTIRELY by emissive windows
        # + strip lights. Galley adds a fluorescent for the FA work area.

        # === OVERHEAD BIN SEPARATORS (per-row divisions) ===
        # Visible dark seams imply individual bins, one per row.
        # Each separator has TWO parts: a thin strip across the bin
        # bottom face (visible looking up from seat) AND a vertical
        # strip on the bin's inboard front face (visible from aisle).
        MAT_BIN_SEAM = "STEEL_GREY_DARK"
        BIN_SEAM_T = 0.022             # y-thickness of seam strip
        BIN_SEAM_PROTRUDE = 0.012      # how far seam protrudes below/inboard of bin

        # Seam y positions: midpoints between consecutive rows (4 seams between 5 rows)
        seam_y_positions = [(ROW_Y_POSITIONS[i] + ROW_Y_POSITIONS[i+1]) / 2
                            for i in range(N_ROWS - 1)]

        for side, bin_x_c in [('W', BIN_X_W_C), ('E', BIN_X_E_C)]:
            # Inboard face of bin (toward aisle)
            bin_front_x = (bin_x_c + BIN_DEPTH / 2) if side == 'W' \
                          else (bin_x_c - BIN_DEPTH / 2)
            front_dir = +1 if side == 'W' else -1   # protrusion direction
            for i, y_seam in enumerate(seam_y_positions):
                # Bottom-face seam (thin strip across the bin underside)
                box(f"bin_seam_{side}_{i}_bottom",
                    (BIN_DEPTH, BIN_SEAM_T, BIN_SEAM_PROTRUDE),
                    (bin_x_c, y_seam, BIN_BOTTOM_Z - BIN_SEAM_PROTRUDE / 2),
                    material=MAT_BIN_SEAM)
                # Front-face vertical seam (between adjacent bin doors)
                box(f"bin_seam_{side}_{i}_front",
                    (BIN_SEAM_PROTRUDE, BIN_SEAM_T, BIN_TOP_Z - BIN_BOTTOM_Z),
                    (bin_front_x + front_dir * BIN_SEAM_PROTRUDE / 2,
                     y_seam, (BIN_BOTTOM_Z + BIN_TOP_Z) / 2),
                    material=MAT_BIN_SEAM)

        # === PSU PANELS + PER-SEAT FEATURES ===
        # Dark recessed PSU strip running under each bin, with per-seat
        # air vents (gaspers) and reading lights hanging below. The
        # strip light sits ABOVE the PSU at the inboard edge (different
        # z), so the two layers read separately from below.
        MAT_PSU         = "STEEL_GREY_DARK"
        MAT_PSU_VENT    = "PLASTIC_BLACK"
        MAT_PSU_LIGHT   = "EMISSIVE_WARM_AMBIENT"

        # PSU panel sits below the bin bottom but above the per-seat features,
        # and clears the strip light z range (1.775–1.795).
        PSU_T = 0.020
        PSU_Z_HI = STRIP_Z - STRIP_H / 2 - 0.003    # ~1.772 (just below strip light)
        PSU_Z_LO = PSU_Z_HI - PSU_T                  # ~1.752
        PSU_Z_C  = (PSU_Z_LO + PSU_Z_HI) / 2

        # PSU x range: full bin width (covers all 3 seats per side)
        PSU_X_W_LO = WALL_W + 0.02                   # -1.78
        PSU_X_W_HI = BIN_X_W_C + BIN_DEPTH / 2 - 0.02   # -0.42
        PSU_X_E_LO = -PSU_X_W_HI                     # +0.42
        PSU_X_E_HI = -PSU_X_W_LO                     # +1.78

        for side, (psu_x_lo, psu_x_hi) in [('W', (PSU_X_W_LO, PSU_X_W_HI)),
                                            ('E', (PSU_X_E_LO, PSU_X_E_HI))]:
            box(f"psu_strip_{side}",
                (psu_x_hi - psu_x_lo, BIN_LEN, PSU_T),
                ((psu_x_lo + psu_x_hi) / 2,
                 (BIN_Y_LO + BIN_Y_HI) / 2, PSU_Z_C),
                material=MAT_PSU)

        # Per-seat features: air vent (forward of row) + reading light (aft of row)
        # 3 seats per side × 5 rows × 2 features = 30 features per side
        VENT_R = 0.013
        VENT_H = 0.014
        LIGHT_R = 0.010
        LIGHT_H = 0.005
        FEATURE_Z_HI = PSU_Z_LO    # features hang from PSU bottom
        FEATURE_DY_VENT  = -0.10   # vent slightly FORWARD of row center (-Y relative... wait, passengers face +Y, so forward = +Y. Place vent slightly +Y of cushion center)
        FEATURE_DY_LIGHT = +0.10   # light slightly aft of row center (over passenger's shoulder)

        # Note on placement: passengers face +Y (forward toward cockpit/lavatories).
        # A real PSU has the air vent toward the front-edge (closer to your head
        # when leaning back). Reading light is centered or slightly aft. Use
        # the +Y direction as "forward" for vent, -Y for light.
        SEAT_X_LIST_W = [SEAT_X_W_WINDOW, SEAT_X_W_MIDDLE, SEAT_X_W_AISLE]
        SEAT_X_LIST_E = [SEAT_X_E_AISLE,  SEAT_X_E_MIDDLE, SEAT_X_E_WINDOW]
        SEAT_LABELS_W = ['win', 'mid', 'ais']
        SEAT_LABELS_E = ['ais', 'mid', 'win']

        for side, x_positions, labels in [
            ('W', SEAT_X_LIST_W, SEAT_LABELS_W),
            ('E', SEAT_X_LIST_E, SEAT_LABELS_E),
        ]:
            for row_idx, row_y in enumerate(ROW_Y_POSITIONS, start=1):
                for x_seat, label in zip(x_positions, labels):
                    # Air vent (small dark cylindrical gasper, forward of row)
                    cylinder(
                        f"psu_{side}_R{row_idx}_{label}_vent",
                        radius=VENT_R,
                        height=VENT_H,
                        location=(x_seat, row_y + 0.10,
                                  FEATURE_Z_HI - VENT_H / 2),
                        segments=8,
                        material=MAT_PSU_VENT,
                    )
                    # Reading light (small emissive disc, aft of row)
                    cylinder(
                        f"psu_{side}_R{row_idx}_{label}_light",
                        radius=LIGHT_R,
                        height=LIGHT_H,
                        location=(x_seat, row_y - 0.10,
                                  FEATURE_Z_HI - LIGHT_H / 2),
                        segments=8,
                        material=MAT_PSU_LIGHT,
                    )

        # === ACTION ZONES (10 total) ===
        # Canonical "camera row" = row 3 (y=0, middle of the 5 rows)
        CAMERA_ROW_Y = 0.0

        # 1. window_seat_W_zone — west window seat, the iconic stare-out pose
        action_zone(ac, "window_seat_W_zone",
                    (SEAT_X_W_WINDOW, CAMERA_ROW_Y, SEAT_HEIGHT),
                    facing_deg=0,    # facing N (forward in plane)
                    archetype_tags=[
                        "single_seated", "in_window_seat",
                        "the_window_seat_stare",
                        "the_lost_in_translation_pose",
                        "looking_out_window",
                        "the_in_flight_contemplation",
                        "the_pre_flight_safety_demo",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.22)

        # 2. middle_seat_W_zone — the middle seat squeeze
        action_zone(ac, "middle_seat_W_zone",
                    (SEAT_X_W_MIDDLE, CAMERA_ROW_Y, SEAT_HEIGHT),
                    facing_deg=0,
                    archetype_tags=[
                        "single_seated", "in_middle_seat",
                        "the_middle_seat_anxiety",
                        "the_squished_between_strangers_pose",
                        "the_turbulence_grip_armrest",
                        "the_asleep_on_neighbor_shoulder",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.22)

        # 3. aisle_seat_W_zone — west aisle seat
        action_zone(ac, "aisle_seat_W_zone",
                    (SEAT_X_W_AISLE, CAMERA_ROW_Y, SEAT_HEIGHT),
                    facing_deg=0,
                    archetype_tags=[
                        "single_seated", "in_aisle_seat",
                        "the_aisle_seat_boundary",
                        "the_reading_paperback_under_light",
                        "the_laptop_work_on_tray_table",
                        "looking_down_aisle",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.22)

        # 4. window_seat_E_zone — east window seat
        action_zone(ac, "window_seat_E_zone",
                    (SEAT_X_E_WINDOW, CAMERA_ROW_Y, SEAT_HEIGHT),
                    facing_deg=0,
                    archetype_tags=[
                        "single_seated", "in_window_seat",
                        "the_window_seat_stare",
                        "looking_out_window",
                        "the_in_flight_contemplation",
                        "the_bourne_seatback_exchange",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.22)

        # 5. aisle_seat_E_zone — east aisle seat
        action_zone(ac, "aisle_seat_E_zone",
                    (SEAT_X_E_AISLE, CAMERA_ROW_Y, SEAT_HEIGHT),
                    facing_deg=0,
                    archetype_tags=[
                        "single_seated", "in_aisle_seat",
                        "the_aisle_seat_boundary",
                        "the_laptop_work_on_tray_table",
                        "the_facing_cart_service_pose",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.22)

        # 6. in_aisle_FWD_zone — flight attendant / cart service position
        # at the forward end of the aisle (near the cockpit partition)
        action_zone(ac, "in_aisle_FWD_zone",
                    (0, +2.0, 0),
                    facing_deg=180,    # facing S (toward passengers, looking down aisle)
                    archetype_tags=[
                        "single_close", "in_aisle",
                        "the_cart_service_pose",
                        "the_flight_attendant_stance",
                        "the_pre_flight_safety_demo",
                        "the_is_there_a_doctor_pose",
                        "looking_down_the_aisle",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.25)

        # 7. in_aisle_AFT_zone — bathroom queue / galley approach
        action_zone(ac, "in_aisle_AFT_zone",
                    (0, -2.0, 0),
                    facing_deg=0,    # facing N (toward forward of cabin)
                    archetype_tags=[
                        "single_close", "in_aisle",
                        "the_bathroom_queue_pose",
                        "the_walking_to_galley",
                        "approaching_lavatory",
                        "stretching_in_aisle",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.25)

        # 8. standing_in_aisle_zone — middle of aisle, overhead bin reach
        action_zone(ac, "standing_in_aisle_zone",
                    (0, 0, 0),
                    facing_deg=270,    # facing W (reaching into west bin)
                    archetype_tags=[
                        "single_close", "in_aisle",
                        "the_overhead_bin_open_pose",
                        "the_getting_up_to_stretch",
                        "the_passenger_swap_in_aisle",
                        "the_boarding_pose",
                        "stuck_in_aisle_during_boarding",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.25)

        # 9. in_galley_zone — flight attendant at galley work area (AFT, tail end)
        action_zone(ac, "in_galley_zone",
                    (0, -3.30, 0),
                    facing_deg=180,    # facing S (toward counter / appliances)
                    archetype_tags=[
                        "single_close", "in_galley",
                        "the_flight_attendant_galley_pose",
                        "the_coffee_prep_pose",
                        "the_cart_loading_pose",
                        "the_cabin_prep_pose",
                        "the_drinks_service_prep",
                        "the_galley_gossip_pose",
                        "the_back_of_the_plane_chat",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.25)

        # 10. at_lavatory_zone — in central walkway between lavatory booths (FORWARD)
        action_zone(ac, "at_lavatory_zone",
                    (0, LAV_DOOR_Y_C, 0),
                    facing_deg=270,    # facing W (toward west lav door)
                    archetype_tags=[
                        "single_close", "at_lavatory_door",
                        "the_lavatory_queue_pose",
                        "waiting_for_lavatory",
                        "the_returning_from_lavatory",
                        "the_awkward_aisle_encounter",
                        "the_mile_high_anticipation",
                        "between_cabin_and_cockpit",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.25)

        # === SNAP POINTS ===
        # Seat tops (for placing tray-table props, drinks, books, laptops)
        for row_idx, row_y in enumerate(ROW_Y_POSITIONS, start=1):
            for seat_idx, sx in enumerate(SEAT_X_POSITIONS, start=1):
                ac.snap(f"row{row_idx}_seat{seat_idx}_top",
                        (sx, row_y, SEAT_HEIGHT + CUSHION_H / 2))
        # Window faces (for shooting the daylight glow)
        for row_idx, row_y in enumerate(ROW_Y_POSITIONS, start=1):
            ac.snap(f"window_W_row{row_idx}_face",
                    (WALL_W + WINDOW_DEPTH, row_y, WINDOW_Z_C))
            ac.snap(f"window_E_row{row_idx}_face",
                    (WALL_E - WINDOW_DEPTH, row_y, WINDOW_Z_C))
        # Bin underside (for hanging cabin signage or service items)
        ac.snap("bin_W_underside_C",
                (BIN_X_W_C, 0, BIN_BOTTOM_Z))
        ac.snap("bin_E_underside_C",
                (BIN_X_E_C, 0, BIN_BOTTOM_Z))
        # Aisle reference points (forward + aft, for long-lens through-cabin shots)
        ac.snap("aisle_FWD_C", (0, +2.5, 1.0))    # near lavatories (forward)
        ac.snap("aisle_AFT_C", (0, -2.5, 1.0))    # near galley (aft)
        # Galley snap points (south end)
        ac.snap("galley_counter_top_C",
                (0, -4.0, GALLEY_COUNTER_H_DIM + GALLEY_COUNTER_TOP_T))
        ac.snap("galley_coffee_maker_face",
                (-0.50, -3.85, APPLIANCE_Z_C))
        ac.snap("galley_oven_face",
                (+0.50, -3.85, APPLIANCE_Z_C))
        # Lavatory door snap points (for "going in/out" framing, north end)
        ac.snap("lavatory_door_W_face",
                (LAV_X_W_INNER, LAV_DOOR_Y_C, LAV_DOOR_H / 2))
        ac.snap("lavatory_door_E_face",
                (LAV_X_E_INNER, LAV_DOOR_Y_C, LAV_DOOR_H / 2))
        # Section transition points (for long-lens through-shots)
        ac.snap("cabin_galley_transition_C",
                (0, CABIN_Y_LO, 1.0))    # at -2.75 (cabin meets galley aft)
        ac.snap("cabin_lavatory_transition_C",
                (0, CABIN_Y_HI, 1.0))    # at +2.75 (cabin meets lavatory forward)

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -2.75, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 8.50 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -2.75, 1.5))
        ac.snap("anchor_target_wall_north", (0, 4.25, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 2.75, 1.5))
        ac.snap("anchor_target_wall_south", (0, -4.25, 1.5))

        ac.snap("anchor_cam_wall_east", (-0.59, 0, 1.5))
        ac.snap("anchor_target_wall_east", (1.80, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (0.59, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-1.80, 0, 1.5))
