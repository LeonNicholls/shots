"""
standing_sets/office_break_room.py
==================================
Standing set builder for office_break_room.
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


@register_set("office_break_room")
def build_office_break_room():
    """Office Break Room / Kitchenette — 5.5m × 4.5m × 2.7m. The
    workplace counterpart to house_kitchen — the SHARED utility
    space where the office's social life happens. Where the chance
    encounter occurs ("oh, I didn't see you there"), where gossip
    spreads ("did you hear about..."), where the lunch interrupt
    drops major news on someone heating leftovers, where the
    awkward Friday birthday cake gathering is held, where two
    employees step in to "talk privately" (escaping the open
    floor), where stress-eating happens after a hard meeting,
    where new employees nervously try to figure out the coffee
    maker.

    Cinematic complement to office_open_floor and executive_office:
      - Open floor is the WORK space (heads down, fluorescents,
        sterile)
      - Exec office is the AUTHORITY space (alone, opulent,
        decisive)
      - Break room is the SOCIAL space (informal, off-stage,
        where actual people-talking happens)

    Distinguished from house_kitchen and restaurant_booth:
      - House kitchen is residential (dishwasher, gas range,
        warm wood). Break room has institutional appliances
        (microwave + coffee maker only — no real cooking),
        linoleum floor, fluorescent lighting.
      - Restaurant booth is a CUSTOMER-FACING dining space
        (booths, server access). Break room is EMPLOYEE-ONLY
        utility space (small square tables, no waitstaff).

    Layout (origin at floor center, kitchen counter on NORTH wall):
      - North wall: counter cabinet with sink + microwave +
        coffee maker on top, upper cabinets above, fridge at
        east end of counter
      - East wall: vending machine in southern portion
      - West wall: bulletin board (north portion) + water
        cooler (south portion) — the iconic "watercooler chat"
        position
      - South-center: 2 small square tables (0.90×0.90m), each
        with 2 chairs (north and south sides), allowing 2
        independent conversations
      - South wall: door (centered) — entry from main office

    The two-table layout supports the classic break-room beat
    of "table A is having one conversation; table B is having a
    different conversation; the two groups occasionally glance
    at each other." Cinematically, this allows shot/reverse-
    shot intercutting between tables.

    Materials — institutional break room vocabulary:
      - Floor: LINOLEUM_PALE (easy-clean institutional)
      - Walls + ceiling: WALL_PAINT_OFF_WHITE
      - Counter cabinets: WOOD_MEDIUM (basic functional)
      - Counter top: STONE_COUNTER_LIGHT (laminate/formica feel)
      - Sink: STEEL_BLUE_DRUM (stainless steel basin)
      - Faucet: METAL_BRUSHED_STEEL
      - Microwave + coffee maker + vending body: PLASTIC_BLACK
      - Fridge: METAL_BRUSHED_STEEL
      - Vending glass + water cooler bottle: GLASS_CLEAR
      - Vending display: EMISSIVE_SCREEN
      - Tables: WOOD_MEDIUM top + STEEL_GREY_DARK legs
      - Chairs: STEEL_GREY_DARK frame + PLASTIC_BLACK seat
        (cafeteria-style)
      - Bulletin board: WOOD_DARK (cork board)
      - Lighting: 4 ceiling fluorescents in 2×2 grid (energy
        350 — bright office lighting)

    Action zones (10) — full break-room cinematic vocabulary:
      coffee_station_zone     — at coffee maker, the "morning
                                coffee" beat, the "first one in"
                                moment, the chance encounter
      microwave_zone          — at microwave, "heating lunch,"
                                the lunch-interrupt beat
      fridge_zone             — at fridge, rummaging, the
                                "whose lunch is this" beat
      vending_machine_zone    — at vending machine, the "stuck
                                snack" physical-comedy beat
      water_cooler_zone       — at water cooler, the iconic
                                gossip / watercooler-chat beat
      table_W_N_seat          — north chair at west table
      table_W_S_seat          — south chair at west table
      table_E_N_seat          — north chair at east table
      table_E_S_seat          — south chair at east table
      door_zone               — at south door, entry/exit

    Iconic shots:
      - Wide establishing: from doorway looking N, the counter
        and fridge dominating the back wall, two tables in
        foreground, vending machine on right
      - Coffee station two-shot: medium of two characters at
        coffee maker, the chance encounter
      - Watercooler gossip: two characters at water cooler,
        west wall, leaning in conspiratorially
      - The lunch interrupt: medium of character heating lunch,
        someone enters with bad news
      - Across-the-table conversation: shot/reverse-shot at
        one table, the "private chat" beat
      - Vending machine fail: low angle on character thumping
        vending machine, snack stuck in spiral
    """
    with AssetCollection("office_break_room") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 5.5
        D = 4.5
        H = 2.7
        WALL_T = 0.10
        WALL_S = -D / 2     # -2.25
        WALL_N = +D / 2     # +2.25
        WALL_E = +W / 2     # +2.75
        WALL_W = -W / 2     # -2.75

        # Counter (north wall)
        # Counter occupies x = -2.50 to +1.0 (3.50m wide), centered
        # at x = -0.75. Cabinet split into 2 sections around the sink
        # cutout to allow the recessed basin to sit in the gap.
        COUNTER_BODY_H   = 0.86    # cabinet body height
        COUNTER_TOP_T    = 0.04    # countertop slab thickness
        COUNTER_SURFACE_Z = COUNTER_BODY_H + COUNTER_TOP_T    # 0.90
        COUNTER_X_W      = -2.50   # west edge of counter
        COUNTER_X_E      = +1.00   # east edge of counter
        COUNTER_DEPTH    = 0.60    # cabinet depth (front-to-wall)
        COUNTER_TOP_DEPTH = 0.65   # top slab (with overhang)
        COUNTER_Y_S      = WALL_N - COUNTER_DEPTH    # +1.65
        COUNTER_Y_C      = (COUNTER_Y_S + WALL_N) / 2    # +1.95

        # Sink (in counter, gap between cabinet sections)
        SINK_X           = -1.20
        SINK_Y           = COUNTER_Y_C + 0.0
        SINK_W           = 0.50    # gap width in counter
        SINK_D           = 0.40    # depth of sink basin opening
        SINK_DEPTH       = 0.15    # how far basin recesses

        # Cabinet section endpoints
        CAB_W_X_START    = COUNTER_X_W
        CAB_W_X_END      = SINK_X - SINK_W / 2    # -1.45
        CAB_E_X_START    = SINK_X + SINK_W / 2    # -0.95
        CAB_E_X_END      = COUNTER_X_E

        # Microwave on counter (east end)
        MICRO_X          = +0.50
        MICRO_W          = 0.50
        MICRO_D          = 0.40
        MICRO_H          = 0.30

        # Coffee maker on counter (west end)
        COFFEE_X         = -2.10
        COFFEE_W         = 0.30
        COFFEE_D         = 0.25
        COFFEE_H         = 0.40

        # Upper cabinets (above counter)
        UPPER_CAB_H      = 0.70
        UPPER_CAB_D      = 0.35
        UPPER_CAB_Z_BOT  = 1.50

        # Fridge (east end of north wall, beside counter)
        FRIDGE_W         = 0.65
        FRIDGE_D         = 0.65
        FRIDGE_H         = 1.80
        FRIDGE_X         = +2.175    # x range +1.85 to +2.50
        FRIDGE_Y         = WALL_N - FRIDGE_D / 2    # +1.925

        # Vending machine (east wall, south portion)
        VEND_X           = WALL_E - 0.40    # +2.35
        VEND_Y           = -1.00
        VEND_W           = 0.85    # along wall (y direction)
        VEND_D           = 0.80    # perpendicular to wall (x direction)
        VEND_H           = 1.85

        # Water cooler (west wall, south portion)
        COOL_X           = WALL_W + 0.25    # -2.50
        COOL_Y           = -1.50
        COOL_W           = 0.40
        COOL_D           = 0.40
        COOL_BODY_H      = 1.00
        COOL_BOTTLE_R    = 0.16
        COOL_BOTTLE_H    = 0.30

        # Bulletin board (west wall, north portion)
        BB_X             = WALL_W + 0.025
        BB_Y             = +0.50
        BB_W             = 1.20    # along wall
        BB_D             = 0.04    # off wall
        BB_H             = 0.80    # tall
        BB_Z_C           = 1.40    # vertical center

        # Tables (south-center)
        TABLE_W_X        = -1.00
        TABLE_E_X        = +1.00
        TABLE_Y          = -0.50
        TABLE_W_DIM      = 0.90
        TABLE_D_DIM      = 0.90
        TABLE_H          = 0.75

        # Chairs at tables
        CHAIR_N_Y        = -0.10    # north of table center, facing S
        CHAIR_S_Y        = -0.90    # south of table center, facing N

        # Door (south wall, centered)
        DOOR_X           = 0.0
        DOOR_W           = 1.00
        DOOR_H           = 2.10

        # Trash can (south of counter, near coffee station)
        TRASH_X          = -2.30
        TRASH_Y          = +1.15
        TRASH_R          = 0.20
        TRASH_H          = 0.65

        # === MATERIALS ===
        MAT_FLOOR        = "LINOLEUM_PALE"
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_DOOR         = "WOOD_MEDIUM"
        MAT_TRIM         = "STEEL_GREY_DARK"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"
        MAT_CAB_BODY     = "WOOD_MEDIUM"
        MAT_COUNTER_TOP  = "STONE_COUNTER_LIGHT"
        MAT_SINK         = "STEEL_BLUE_DRUM"
        MAT_FAUCET       = "METAL_BRUSHED_STEEL"
        MAT_APPLIANCE    = "PLASTIC_BLACK"
        MAT_FRIDGE       = "METAL_BRUSHED_STEEL"
        MAT_GLASS        = "GLASS_CLEAR"
        MAT_SCREEN       = "EMISSIVE_SCREEN"
        MAT_TABLE_TOP    = "WOOD_MEDIUM"
        MAT_TABLE_LEGS   = "STEEL_GREY_DARK"
        MAT_CHAIR_FRAME  = "STEEL_GREY_DARK"
        MAT_CHAIR_SEAT   = "PLASTIC_BLACK"
        MAT_BULLETIN     = "WOOD_DARK"
        MAT_TRASH        = "PLASTIC_BLACK"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL (with door) ===
        d_half = DOOR_W / 2
        for label, (x0, x1) in [
            ('W', (WALL_W, DOOR_X - d_half)),
            ('E', (DOOR_X + d_half, WALL_E)),
        ]:
            seg_w = x1 - x0
            if seg_w <= 0.001: continue
            _wall_box(f"wall_S_{label}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_S - WALL_T / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="south", wall_normal=(0, +1, 0))
        # Lintel above door
        s_lintel_h = H - DOOR_H
        _wall_box("wall_S_door_lintel",
                  (DOOR_W, WALL_T, s_lintel_h),
                  (DOOR_X, WALL_S - WALL_T / 2,
                   DOOR_H + s_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))

        # === NORTH, EAST, WEST WALLS (solid) ===
        _wall_box("wall_N",
                  (W, WALL_T, H),
                  (0, WALL_N + WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))
        _wall_box("wall_E",
                  (WALL_T, D, H),
                  (WALL_E + WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))
        _wall_box("wall_W",
                  (WALL_T, D, H),
                  (WALL_W - WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))

        # === DOOR (closed, south wall, faces north into room) ===
        _interior_door_closed(
            "break_door",
            location=(DOOR_X, WALL_S, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=0,
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === COUNTER (cabinet bodies + tops, split around sink) ===
        # Cabinet WEST section (coffee maker side)
        cab_w_w = CAB_W_X_END - CAB_W_X_START
        if cab_w_w > 0.001:
            box("counter_cab_W",
                (cab_w_w, COUNTER_DEPTH, COUNTER_BODY_H),
                ((CAB_W_X_START + CAB_W_X_END) / 2, COUNTER_Y_C,
                 COUNTER_BODY_H / 2),
                material=MAT_CAB_BODY)
        # Cabinet EAST section (microwave side)
        cab_e_w = CAB_E_X_END - CAB_E_X_START
        if cab_e_w > 0.001:
            box("counter_cab_E",
                (cab_e_w, COUNTER_DEPTH, COUNTER_BODY_H),
                ((CAB_E_X_START + CAB_E_X_END) / 2, COUNTER_Y_C,
                 COUNTER_BODY_H / 2),
                material=MAT_CAB_BODY)
        # Counter top WEST section (with overhang on south face)
        if cab_w_w > 0.001:
            box("counter_top_W",
                (cab_w_w, COUNTER_TOP_DEPTH, COUNTER_TOP_T),
                ((CAB_W_X_START + CAB_W_X_END) / 2,
                 (COUNTER_Y_S - 0.05 + WALL_N) / 2,
                 COUNTER_BODY_H + COUNTER_TOP_T / 2),
                material=MAT_COUNTER_TOP)
        # Counter top EAST section
        if cab_e_w > 0.001:
            box("counter_top_E",
                (cab_e_w, COUNTER_TOP_DEPTH, COUNTER_TOP_T),
                ((CAB_E_X_START + CAB_E_X_END) / 2,
                 (COUNTER_Y_S - 0.05 + WALL_N) / 2,
                 COUNTER_BODY_H + COUNTER_TOP_T / 2),
                material=MAT_COUNTER_TOP)

        # === SINK (recessed basin in gap between cabinet sections) ===
        _kitchen_sink_basin(
            "sink",
            location_xy=(SINK_X, SINK_Y),
            size_xy=(SINK_W, SINK_D),
            depth=SINK_DEPTH,
            top_z=COUNTER_SURFACE_Z,
            material=MAT_SINK,
        )
        # Faucet (vertical pipe behind sink, against wall)
        cylinder("sink_faucet",
                 0.015, 0.30,
                 (SINK_X, SINK_Y + SINK_D / 2 + 0.05,
                  COUNTER_SURFACE_Z + 0.15),
                 segments=8,
                 material=MAT_FAUCET)
        # Faucet spout (horizontal arm bent forward)
        box("sink_faucet_spout",
            (0.02, 0.20, 0.02),
            (SINK_X, SINK_Y + 0.05,
             COUNTER_SURFACE_Z + 0.27),
            material=MAT_FAUCET)

        # === MICROWAVE (on counter, east end) ===
        box("microwave_body",
            (MICRO_W, MICRO_D, MICRO_H),
            (MICRO_X, COUNTER_Y_C - 0.05,
             COUNTER_SURFACE_Z + MICRO_H / 2),
            material=MAT_APPLIANCE)
        # Microwave display screen
        box("microwave_screen",
            (0.10, 0.005, 0.04),
            (MICRO_X + 0.15, COUNTER_Y_C - 0.05 - MICRO_D / 2 - 0.005,
             COUNTER_SURFACE_Z + MICRO_H * 0.65),
            material=MAT_SCREEN)

        # === COFFEE MAKER (on counter, west end) ===
        box("coffee_maker_body",
            (COFFEE_W, COFFEE_D, COFFEE_H),
            (COFFEE_X, COUNTER_Y_C,
             COUNTER_SURFACE_Z + COFFEE_H / 2),
            material=MAT_APPLIANCE)
        # Glass carafe (in front of body, partially exposed)
        cylinder("coffee_carafe",
                 0.07, 0.18,
                 (COFFEE_X, COUNTER_Y_C - COFFEE_D / 2 - 0.05,
                  COUNTER_SURFACE_Z + 0.09),
                 segments=12,
                 material=MAT_GLASS)

        # === UPPER CABINETS (above counter, mounted on north wall) ===
        upper_w = COUNTER_X_E - COUNTER_X_W
        upper_x_c = (COUNTER_X_W + COUNTER_X_E) / 2
        upper_y_c = WALL_N - UPPER_CAB_D / 2
        box("upper_cabinets",
            (upper_w, UPPER_CAB_D, UPPER_CAB_H),
            (upper_x_c, upper_y_c,
             UPPER_CAB_Z_BOT + UPPER_CAB_H / 2),
            material=MAT_CAB_BODY)

        # === FRIDGE (north wall, east of counter) ===
        box("fridge_body",
            (FRIDGE_W, FRIDGE_D, FRIDGE_H),
            (FRIDGE_X, FRIDGE_Y, FRIDGE_H / 2),
            material=MAT_FRIDGE)
        # Fridge door handle (vertical bar on south face, near west edge)
        cylinder("fridge_handle",
                 0.015, 0.40,
                 (FRIDGE_X - FRIDGE_W / 2 + 0.10,
                  FRIDGE_Y - FRIDGE_D / 2 - 0.02,
                  1.20),
                 segments=8,
                 material=MAT_HANDLE)
        # Fridge door seam (visible horizontal break — top freezer
        # door, common style)
        box("fridge_door_seam",
            (FRIDGE_W, 0.005, 0.02),
            (FRIDGE_X, FRIDGE_Y - FRIDGE_D / 2 - 0.0025,
             FRIDGE_H * 0.62),
            material=MAT_TRIM)

        # === VENDING MACHINE (east wall, south portion) ===
        box("vending_body",
            (VEND_D, VEND_W, VEND_H),
            (VEND_X, VEND_Y, VEND_H / 2),
            material=MAT_APPLIANCE)
        # Glass display window (west face, showing products)
        glass_x = VEND_X - VEND_D / 2
        box("vending_glass",
            (0.02, VEND_W - 0.10, VEND_H * 0.70),
            (glass_x - 0.005, VEND_Y, 1.05),
            material=MAT_GLASS)
        # Top branding panel (lit, where logo goes)
        box("vending_branding",
            (0.02, VEND_W - 0.10, 0.20),
            (glass_x - 0.005, VEND_Y, VEND_H - 0.20),
            material=MAT_SCREEN)
        # Coin slot / number pad area (small dark rectangle on right)
        box("vending_keypad",
            (0.02, 0.20, 0.30),
            (glass_x - 0.005, VEND_Y - VEND_W / 2 + 0.20, 0.95),
            material=MAT_TRIM)

        # === WATER COOLER (west wall, south portion) ===
        # Body (the dispenser unit)
        box("cooler_body",
            (COOL_W, COOL_D, COOL_BODY_H),
            (COOL_X, COOL_Y, COOL_BODY_H / 2),
            material=MAT_APPLIANCE)
        # Water bottle (inverted on top, classic 5-gallon jug)
        cylinder("cooler_bottle",
                 COOL_BOTTLE_R, COOL_BOTTLE_H,
                 (COOL_X, COOL_Y,
                  COOL_BODY_H + COOL_BOTTLE_H / 2),
                 segments=16,
                 material=MAT_GLASS)
        # Tap nozzles (2 small protrusions on front)
        for tag, tap_z in [('hot', 0.55), ('cold', 0.45)]:
            cylinder(f"cooler_tap_{tag}",
                     0.02, 0.06,
                     (COOL_X + COOL_W / 2 + 0.03,
                      COOL_Y - 0.05 if tag == 'hot' else COOL_Y + 0.05,
                      tap_z),
                     segments=8,
                     material=MAT_HANDLE)

        # === BULLETIN BOARD (west wall, north portion) ===
        box("bulletin_board",
            (BB_D, BB_W, BB_H),
            (BB_X, BB_Y, BB_Z_C),
            material=MAT_BULLETIN)

        # === TABLES (2 small tables in south-center) ===
        for tag, tx in [('W', TABLE_W_X), ('E', TABLE_E_X)]:
            _rect_table(
                f"table_{tag}",
                location_xy=(tx, TABLE_Y),
                size_xyz=(TABLE_W_DIM, TABLE_D_DIM, TABLE_H),
                mat_top=MAT_TABLE_TOP,
                mat_legs=MAT_TABLE_LEGS,
            )

        # === CHAIRS (4 chairs total: 2 per table, N and S sides) ===
        chair_configs = [
            ('W_N', TABLE_W_X, CHAIR_N_Y, 180),    # west table, N chair, faces S
            ('W_S', TABLE_W_X, CHAIR_S_Y, 0),      # west table, S chair, faces N
            ('E_N', TABLE_E_X, CHAIR_N_Y, 180),    # east table, N chair, faces S
            ('E_S', TABLE_E_X, CHAIR_S_Y, 0),      # east table, S chair, faces N
        ]
        for tag, cx, cy, fdeg in chair_configs:
            _dining_chair(
                f"chair_{tag}",
                seat_center_xy=(cx, cy),
                facing_deg=fdeg,
                mat_frame=MAT_CHAIR_FRAME,
                mat_seat=MAT_CHAIR_SEAT,
            )

        # === TRASH CAN (south of counter, near coffee station) ===
        cylinder("trash_can",
                 TRASH_R, TRASH_H,
                 (TRASH_X, TRASH_Y, TRASH_H / 2),
                 segments=16,
                 material=MAT_TRASH)

        # === LIGHTING ===
        # 4 ceiling fluorescents in 2x2 grid (bright office lighting)
        for i, (fx, fy) in enumerate([
            (-1.20, +1.00),
            (+1.20, +1.00),
            (-1.20, -1.00),
            (+1.20, -1.00),
        ]):
            _ceiling_fluorescent(
                f"fluor_{i}",
                location_xy=(fx, fy),
                ceiling_z=H,
                size_xy=(1.20, 0.30),
                light_energy=350,
            )

        # === ACTION ZONES ===

        # coffee_station_zone — at coffee maker
        action_zone(
            ac, "coffee_station_zone",
            (COFFEE_X, COUNTER_Y_S - 0.60, 0),
            facing_deg=0,    # facing N toward coffee maker
            archetype_tags=[
                "single_close", "at_coffee_maker",
                "morning_coffee_beat", "pouring_coffee",
                "the_first_one_in", "chance_encounter_at_coffee",
                "stirring_creamer", "filling_mug",
                "waiting_for_brew",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # microwave_zone — at microwave
        action_zone(
            ac, "microwave_zone",
            (MICRO_X, COUNTER_Y_S - 0.50, 0),
            facing_deg=0,    # facing N
            archetype_tags=[
                "single_close", "at_microwave",
                "heating_lunch", "watching_microwave_count_down",
                "pulling_lunch_from_microwave",
                "the_lunch_interrupt_target",
                "leaning_against_counter_waiting",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # fridge_zone — at fridge
        action_zone(
            ac, "fridge_zone",
            (FRIDGE_X, FRIDGE_Y - FRIDGE_D / 2 - 0.55, 0),
            facing_deg=0,    # facing N
            archetype_tags=[
                "single_close", "at_fridge",
                "fridge_open_searching",
                "the_whose_lunch_is_this_beat",
                "rummaging_for_food", "checking_expiration_dates",
                "putting_lunch_away",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # vending_machine_zone — at vending machine
        action_zone(
            ac, "vending_machine_zone",
            (VEND_X - VEND_D / 2 - 0.50, VEND_Y, 0),
            facing_deg=90,    # facing E toward vending
            archetype_tags=[
                "single_close", "at_vending_machine",
                "the_stuck_snack_beat", "thumping_machine",
                "selecting_snack", "inserting_coins",
                "kicking_the_machine",
                "physical_comedy_position",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # water_cooler_zone — at water cooler
        action_zone(
            ac, "water_cooler_zone",
            (COOL_X + COOL_W / 2 + 0.40, COOL_Y, 0),
            facing_deg=270,    # facing W toward cooler
            archetype_tags=[
                "single_close", "at_water_cooler",
                "filling_paper_cup", "the_watercooler_chat",
                "leaning_in_conspiratorially",
                "did_you_hear_about", "the_gossip_position",
                "polite_smalltalk_beat",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # table_W_N_seat — north chair at west table, facing S
        action_zone(
            ac, "table_W_N_seat",
            (TABLE_W_X, CHAIR_N_Y, 0.45),
            facing_deg=180,
            archetype_tags=[
                "single_seated", "at_break_room_table",
                "eating_lunch", "private_conversation",
                "facing_kitchen_counter",
                "looking_up_from_lunch",
                "scrolling_phone_at_table",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # table_W_S_seat — south chair at west table, facing N
        action_zone(
            ac, "table_W_S_seat",
            (TABLE_W_X, CHAIR_S_Y, 0.45),
            facing_deg=0,
            archetype_tags=[
                "single_seated", "at_break_room_table",
                "eating_lunch", "facing_door_at_table",
                "stress_eating", "across_table_conversation",
                "looking_up_from_lunch_at_door",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # table_E_N_seat — north chair at east table, facing S
        action_zone(
            ac, "table_E_N_seat",
            (TABLE_E_X, CHAIR_N_Y, 0.45),
            facing_deg=180,
            archetype_tags=[
                "single_seated", "at_break_room_table",
                "facing_kitchen_counter",
                "second_table_conversation",
                "stealing_glances_at_other_table",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # table_E_S_seat — south chair at east table, facing N
        action_zone(
            ac, "table_E_S_seat",
            (TABLE_E_X, CHAIR_S_Y, 0.45),
            facing_deg=0,
            archetype_tags=[
                "single_seated", "at_break_room_table",
                "facing_door_at_table",
                "second_table_conversation",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # door_zone — at south door
        action_zone(
            ac, "door_zone",
            (DOOR_X, WALL_S + 0.50, 0),
            facing_deg=0,
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "entering_break_room", "leaving_break_room",
                "stepping_in_for_private_chat",
                "the_dramatic_entrance_with_news",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("counter_top_W_C",
                (-1.975, COUNTER_Y_C, COUNTER_SURFACE_Z))
        ac.snap("counter_top_E_C",
                (+0.025, COUNTER_Y_C, COUNTER_SURFACE_Z))
        ac.snap("microwave_top",
                (MICRO_X, COUNTER_Y_C - 0.05,
                 COUNTER_SURFACE_Z + MICRO_H))
        ac.snap("coffee_maker_top",
                (COFFEE_X, COUNTER_Y_C,
                 COUNTER_SURFACE_Z + COFFEE_H))
        ac.snap("fridge_top",
                (FRIDGE_X, FRIDGE_Y, FRIDGE_H))
        ac.snap("table_W_top",
                (TABLE_W_X, TABLE_Y, TABLE_H))
        ac.snap("table_E_top",
                (TABLE_E_X, TABLE_Y, TABLE_H))
        ac.snap("chair_W_N_seat",
                (TABLE_W_X, CHAIR_N_Y, 0.45))
        ac.snap("chair_W_S_seat",
                (TABLE_W_X, CHAIR_S_Y, 0.45))
        ac.snap("chair_E_N_seat",
                (TABLE_E_X, CHAIR_N_Y, 0.45))
        ac.snap("chair_E_S_seat",
                (TABLE_E_X, CHAIR_S_Y, 0.45))
        ac.snap("water_cooler_top",
                (COOL_X, COOL_Y, COOL_BODY_H + COOL_BOTTLE_H))
        ac.snap("trash_can_top",
                (TRASH_X, TRASH_Y, TRASH_H))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -0.75, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 4.50 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -0.75, 1.5))
        ac.snap("anchor_target_wall_north", (0, 2.25, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 0.75, 1.5))
        ac.snap("anchor_target_wall_south", (0, -2.25, 1.5))

        ac.snap("anchor_cam_wall_east", (-1.25, 0, 1.5))
        ac.snap("anchor_target_wall_east", (2.75, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (1.25, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-2.75, 0, 1.5))
