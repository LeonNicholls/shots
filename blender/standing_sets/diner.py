"""
standing_sets/diner.py
======================
Standing set builder for diner.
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


@register_set("diner")
def build_diner():
    """Diner — 9.0m × 7.5m × 3.0m. Classic Route 66 Americana diner
    with multiple booths, free-standing tables with red-vinyl chairs,
    counter with stools, visible grill with hood vent. The iconic
    24-hour diner setting — packed seating capacity for the full
    diner-as-social-space cinematic vocabulary.

    DESIGN NOTE: Earlier (v1) version had only 2 booths (corners of
    south wall) and a counter. Current version expands to a fully
    populated diner: 4 booths along south wall + 2 free-standing
    tables with 4 chairs each in the middle of the floor, matching
    classic Route 66 Americana reference (red vinyl on every seat,
    chrome trim, checkered floor painted by NB2 from prompt).

    Cinematic vocabulary:
      - The road trip stop, 3am breakfast
      - "What can I get ya, hon?" — the waitress with coffee pot
      - Detective questioning a witness over coffee
      - Two strangers meet at the counter
      - The diner booth conversation: criminals planning, lovers
        reuniting, parents with kids
      - The lonely diner at the end of the counter
      - The cook visible at grill, calling "order up"
      - The car-chase fugitive ducking into a diner
      - The packed lunch rush — multiple beats happening across
        booths and tables, the waitress weaves between them

    Distinguished from existing food/social sets:
      - tavern: bar with bottles, dim warm pub atmosphere,
        social drinking. Diner is BRIGHT, casual, food-focused.
      - restaurant_booth: single booth, more upscale restaurant
      - office_break_room: workplace fluorescent, sterile
      - house_kitchen: residential
      - Diner: PUBLIC EATING + counter culture, the iconic
        American social space

    Layout (origin at floor center, counter on NORTH wall):
      - Counter (5.0m long × 0.55m deep × 1.00m tall) along
        north wall — slightly LOWER than tavern bar (1.10m) to
        differentiate the eating-counter feel from drinking-bar
      - Counter top (with south overhang for elbows)
      - Cook alley between counter back and grill (0.95m wide)
      - Grill against north wall: 4.0m × 0.40m × 0.85m + cooking
        surface + hood vent above (chrome ventilation hood at
        z=1.60-2.00 — the iconic visual marker of "diner")
      - Pie display case on counter top, west end (GLASS_CLEAR)
      - Cash register on counter top, east end (PLASTIC_BLACK)
      - 4 chrome-and-vinyl bar stools at y=+0.55 (METAL_BRUSHED_STEEL
        pedestal + PLASTIC_BLACK seat — the iconic diner stool)
      - 4 vinyl booths along south wall at x=-3.0, -1.5, +1.5, +3.0
        (length 1.20 each, with 0.30m gap between adjacent booths
        and 0.40m gap between middle booths and door)
      - Door centered south wall at x=0 (between booths W1 and E1)
      - 2 free-standing tables in middle of floor:
        * Table W at (-1.0, -0.30), 0.80×0.80m × 0.74m height
        * Table E at (+1.0, -0.30), same dimensions
        * Each table has 4 dining chairs (N, S, E, W) at offset
          0.50m from table center — the classic 4-top diner table
          with red-vinyl chrome chairs
      - Server walking corridor between tables runs at x=0,
        connecting door to counter (0.275m clearance from chair
        edges — tight but realistic diner)

    Materials — classic Route 66 Americana vocabulary:
      - Floor: LINOLEUM_PALE (NB2 paints checkered B/W from prompt)
      - Walls: WALL_PAINT_OFF_WHITE (clean bright)
      - Ceiling: WALL_PAINT_OFF_WHITE
      - Counter front: STEEL_GREY_DARK (chrome trim feel)
      - Counter top: STONE_COUNTER_LIGHT (Formica/laminate)
      - Grill body: METAL_BRUSHED_STEEL (stainless steel)
      - Grill cooking surface: STEEL_GREY_DARK (blackened)
      - Hood vent: METAL_BRUSHED_STEEL (chrome hood)
      - Bar stools: METAL_BRUSHED_STEEL pedestal +
        PLASTIC_BLACK seat (chrome and red/blue vinyl —
        NB2 paints color)
      - Booth benches: WOOD_MEDIUM frame + FABRIC_NEUTRAL
        upholstery (NB2 paints "red vinyl" or "blue vinyl"
        from prompt)
      - Booth tables: STONE_COUNTER_LIGHT top +
        STEEL_GREY_DARK base (chrome trim + Formica)
      - Free-standing tables: STONE_COUNTER_LIGHT top +
        STEEL_GREY_DARK legs (matching booth tables)
      - Free-standing chairs: STEEL_GREY_DARK frame (chrome) +
        FABRIC_NEUTRAL seat (NB2 paints red vinyl)
      - Pie case: GLASS_CLEAR (display dome)
      - Cash register: PLASTIC_BLACK
      - Door: WOOD_DARK
      - Lighting: 2 ceiling fluorescents over counter (bright
        diner light) + 4 warm pendants — 2 over booths + 2
        over free-standing tables (intimate Americana feel)

    Action zones (16):
      cook_at_grill_zone     — cook at grill, "order up", flipping
                               burgers, the visible-cook beat
      stool_1_zone           — W-most stool, lone diner / end seat
      stool_2_zone           — second-W stool
      stool_3_zone           — second-E stool
      stool_4_zone           — E-most stool
      booth_W2_S_zone        — south bench of W-most booth
      booth_W2_N_zone        — north bench of W-most booth
      booth_W1_S_zone        — south bench of W-middle booth
      booth_W1_N_zone        — north bench of W-middle booth
      booth_E1_S_zone        — south bench of E-middle booth
      booth_E1_N_zone        — north bench of E-middle booth
      booth_E2_S_zone        — south bench of E-most booth
      booth_E2_N_zone        — north bench of E-most booth
      table_W_chair_N_zone   — north chair of west free-standing table
      table_W_chair_S_zone   — south chair of west free-standing table
      table_E_chair_N_zone   — north chair of east free-standing table
      table_E_chair_S_zone   — south chair of east free-standing table
      door_zone              — entry beat, "let me get a table"

    Iconic shots:
      - The Hopper "Nighthawks" wide: from outside looking in
        (or wide interior establishing), counter dominating, a
        few patrons scattered, the late-night feel
      - At the counter two-shot: side angle on counter, two
        characters at adjacent stools, conversation
      - Across the booth: shot/reverse-shot at booth, two
        characters facing each other across vinyl bench tops
      - Across the table: similar shot/reverse-shot at
        free-standing table, but with chairs (chrome backs
        visible behind characters)
      - Cook's POV through grill pass-through: looking south
        over grill at customers
      - Order up: medium of grill cook setting plate on
        pass-through, hood vent looming above
      - The packed-diner wide: lots of chairs and booths
        visible, layered seating depth
      - The waitress walks: tracking shot of waitress moving
        from counter through center aisle to booth row
    """
    with AssetCollection("diner") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 9.0
        D = 7.5
        H = 3.0
        WALL_T = 0.10
        WALL_S = -D / 2     # -3.75
        WALL_N = +D / 2     # +3.75
        WALL_E = +W / 2     # +4.5
        WALL_W = -W / 2     # -4.5

        # Counter (along north wall — eating counter, slightly lower
        # than tavern bar for variety)
        COUNTER_W_DIM    = 5.00
        COUNTER_FRONT_D  = 0.55
        COUNTER_HEIGHT   = 1.00
        COUNTER_TOP_T    = 0.04
        COUNTER_TOP_OVER = 0.10    # south overhang for elbows
        COUNTER_X_C      = 0.0
        COUNTER_Y_F      = +1.85   # counter south face
        COUNTER_Y_B      = COUNTER_Y_F + COUNTER_FRONT_D    # +2.40

        # Grill (against north wall, behind cook alley)
        GRILL_W_DIM      = 4.00
        GRILL_DEPTH      = 0.40
        GRILL_HEIGHT     = 0.85
        GRILL_X_C        = 0.0
        GRILL_Y_C        = WALL_N - GRILL_DEPTH / 2    # +3.55

        # Hood vent (above grill, ceiling-mounted chrome)
        HOOD_W           = 4.00
        HOOD_D           = 0.50
        HOOD_H           = 0.40
        HOOD_Y_C         = WALL_N - HOOD_D / 2    # +3.50
        HOOD_Z_C         = 1.80    # z range 1.60 to 2.00

        # Pie display case on counter top (west end)
        PIE_X            = -2.00
        PIE_W            = 0.45
        PIE_D            = 0.40
        PIE_H            = 0.35

        # Cash register on counter top (east end)
        REG_X            = +2.20
        REG_W            = 0.30
        REG_D            = 0.25
        REG_H            = 0.30

        # Bar stools (4 along counter, south side)
        STOOL_Y          = +1.30
        STOOL_X_POSITIONS = [-1.5, -0.5, +0.5, +1.5]
        STOOL_PED_R      = 0.07
        STOOL_PED_H      = 0.65
        STOOL_SEAT_R     = 0.18
        STOOL_SEAT_T     = 0.05
        STOOL_BASE_R     = 0.22
        STOOL_BASE_T     = 0.03

        # Booths (4 along south wall, length 1.20m each)
        BOOTH_X_POSITIONS = [-3.0, -1.5, +1.5, +3.0]
        BOOTH_LABELS      = ['W2', 'W1', 'E1', 'E2']
        BOOTH_LEN         = 1.20    # bench length (along x)
        BENCH_DEPTH       = 0.50    # bench depth (back+seat)
        BOOTH_TABLE_D     = 0.65    # table depth (between benches)
        BOOTH_S_BENCH_Y_PIVOT = WALL_S    # south bench back at south wall
        BOOTH_N_BENCH_Y_PIVOT = (BOOTH_S_BENCH_Y_PIVOT + BENCH_DEPTH
                                 + BOOTH_TABLE_D + BENCH_DEPTH)
                                 # = -3.75 + 0.50 + 0.65 + 0.50 = -2.10
        BOOTH_TABLE_Y     = (BOOTH_S_BENCH_Y_PIVOT + BENCH_DEPTH
                             + BOOTH_TABLE_D / 2)
                             # = -3.75 + 0.50 + 0.325 = -2.925
        BOOTH_TABLE_H     = 0.74
        # Sitter center on bench seat — local Y from pivot (back
        # exterior) to seat cushion midpoint = (BACK_T + SEAT_DEPTH/2)
        # ≈ 0.29. Used to position sitter action zones on the bench.
        SITTER_LOCAL_Y    = 0.29

        # Free-standing tables (2 in middle of floor)
        TABLE_W_X         = -1.0
        TABLE_E_X         = +1.0
        TABLE_Y           = -0.50
        TABLE_SIZE        = 0.80    # square table (W and D)
        TABLE_H           = 0.74
        # Chair offset from table center (tucked-in pattern)
        CHAIR_OFFSET      = 0.50
        DINING_R          = 0.225   # chair half-footprint

        # Door (south wall, centered)
        DOOR_X           = 0.0
        DOOR_W           = 1.00
        DOOR_H           = 2.10

        # === MATERIALS ===
        MAT_FLOOR        = "LINOLEUM_PALE"
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_COUNTER_FRONT = "STEEL_GREY_DARK"
        MAT_COUNTER_TOP  = "STONE_COUNTER_LIGHT"
        MAT_GRILL_BODY   = "METAL_BRUSHED_STEEL"
        MAT_GRILL_TOP    = "STEEL_GREY_DARK"
        MAT_HOOD         = "METAL_BRUSHED_STEEL"
        MAT_STOOL_PED    = "METAL_BRUSHED_STEEL"
        MAT_STOOL_SEAT   = "PLASTIC_BLACK"
        MAT_BOOTH_FRAME  = "WOOD_MEDIUM"
        MAT_BOOTH_CUSH   = "FABRIC_NEUTRAL"
        MAT_BOOTH_TBL_T  = "STONE_COUNTER_LIGHT"
        MAT_BOOTH_TBL_L  = "STEEL_GREY_DARK"
        MAT_TABLE_TOP    = "STONE_COUNTER_LIGHT"
        MAT_TABLE_LEGS   = "STEEL_GREY_DARK"
        MAT_CHAIR_FRAME  = "STEEL_GREY_DARK"
        MAT_CHAIR_SEAT   = "FABRIC_NEUTRAL"
        MAT_PIE_CASE     = "GLASS_CLEAR"
        MAT_REGISTER     = "PLASTIC_BLACK"
        MAT_DOOR         = "WOOD_DARK"
        MAT_TRIM         = "STEEL_GREY_DARK"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"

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

        # === DOOR (south wall, faces north into room) ===
        _interior_door_closed(
            "diner_door",
            location=(DOOR_X, WALL_S, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=0,
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === COUNTER (front block + top with overhang) ===
        box("counter_front",
            (COUNTER_W_DIM, COUNTER_FRONT_D, COUNTER_HEIGHT),
            (COUNTER_X_C, (COUNTER_Y_F + COUNTER_Y_B) / 2,
             COUNTER_HEIGHT / 2),
            material=MAT_COUNTER_FRONT)
        box("counter_top",
            (COUNTER_W_DIM, COUNTER_FRONT_D + COUNTER_TOP_OVER,
             COUNTER_TOP_T),
            (COUNTER_X_C,
             (COUNTER_Y_F - COUNTER_TOP_OVER / 2 + COUNTER_Y_B) / 2,
             COUNTER_HEIGHT + COUNTER_TOP_T / 2),
            material=MAT_COUNTER_TOP)

        # === GRILL (against north wall) ===
        box("grill_body",
            (GRILL_W_DIM, GRILL_DEPTH, GRILL_HEIGHT),
            (GRILL_X_C, GRILL_Y_C, GRILL_HEIGHT / 2),
            material=MAT_GRILL_BODY)
        # Grill cooking surface
        box("grill_top",
            (GRILL_W_DIM, GRILL_DEPTH, 0.04),
            (GRILL_X_C, GRILL_Y_C, GRILL_HEIGHT + 0.02),
            material=MAT_GRILL_TOP)

        # === HOOD VENT (above grill, ceiling-mounted) ===
        box("hood_vent",
            (HOOD_W, HOOD_D, HOOD_H),
            (GRILL_X_C, HOOD_Y_C, HOOD_Z_C),
            material=MAT_HOOD)

        # === PIE DISPLAY CASE (on counter top, west end) ===
        box("pie_case",
            (PIE_W, PIE_D, PIE_H),
            (PIE_X, (COUNTER_Y_F + COUNTER_Y_B) / 2,
             COUNTER_HEIGHT + COUNTER_TOP_T + PIE_H / 2),
            material=MAT_PIE_CASE)

        # === CASH REGISTER (on counter top, east end) ===
        box("cash_register",
            (REG_W, REG_D, REG_H),
            (REG_X, (COUNTER_Y_F + COUNTER_Y_B) / 2,
             COUNTER_HEIGHT + COUNTER_TOP_T + REG_H / 2),
            material=MAT_REGISTER)

        # === BAR STOOLS (4 along counter south face) ===
        for s_i, sx in enumerate(STOOL_X_POSITIONS):
            tag = f"stool_{s_i + 1}"
            cylinder(f"{tag}_base",
                     STOOL_BASE_R, STOOL_BASE_T,
                     (sx, STOOL_Y, STOOL_BASE_T / 2),
                     segments=16,
                     material=MAT_STOOL_PED)
            cylinder(f"{tag}_pedestal",
                     STOOL_PED_R, STOOL_PED_H,
                     (sx, STOOL_Y, STOOL_PED_H / 2),
                     segments=12,
                     material=MAT_STOOL_PED)
            cylinder(f"{tag}_seat",
                     STOOL_SEAT_R, STOOL_SEAT_T,
                     (sx, STOOL_Y, STOOL_PED_H + STOOL_SEAT_T / 2),
                     segments=16,
                     material=MAT_STOOL_SEAT)

        # === BOOTHS (4 along south wall) ===
        for tag, bx in zip(BOOTH_LABELS, BOOTH_X_POSITIONS):
            # South bench (back at south wall, faces north)
            _restaurant_booth_bench(
                f"booth_{tag}_bench_S",
                pivot_xy=(bx, BOOTH_S_BENCH_Y_PIVOT),
                facing_deg=0,    # facing N toward partner
                length=BOOTH_LEN,
                mat_frame=MAT_BOOTH_FRAME,
                mat_cushion=MAT_BOOTH_CUSH,
            )
            # North bench (back at lobby side, faces south)
            _restaurant_booth_bench(
                f"booth_{tag}_bench_N",
                pivot_xy=(bx, BOOTH_N_BENCH_Y_PIVOT),
                facing_deg=180,    # facing S toward partner
                length=BOOTH_LEN,
                mat_frame=MAT_BOOTH_FRAME,
                mat_cushion=MAT_BOOTH_CUSH,
            )
            # Booth table (between benches)
            _rect_table(
                f"booth_{tag}_table",
                location_xy=(bx, BOOTH_TABLE_Y),
                size_xyz=(BOOTH_LEN, BOOTH_TABLE_D, BOOTH_TABLE_H),
                mat_top=MAT_BOOTH_TBL_T,
                mat_legs=MAT_BOOTH_TBL_L,
            )

        # === FREE-STANDING TABLES (2 in middle of floor) ===
        for tag, tx in [('W', TABLE_W_X), ('E', TABLE_E_X)]:
            # Table
            _rect_table(
                f"table_{tag}",
                location_xy=(tx, TABLE_Y),
                size_xyz=(TABLE_SIZE, TABLE_SIZE, TABLE_H),
                mat_top=MAT_TABLE_TOP,
                mat_legs=MAT_TABLE_LEGS,
            )
            # 4 dining chairs around table (N, S, E, W),
            # tucked in (chair seat partially under table top)
            chair_specs = [
                ('N', tx,                   TABLE_Y + CHAIR_OFFSET, 180),
                ('S', tx,                   TABLE_Y - CHAIR_OFFSET, 0),
                ('W', tx - CHAIR_OFFSET,    TABLE_Y,                90),
                ('E', tx + CHAIR_OFFSET,    TABLE_Y,                270),
            ]
            for cside, cx, cy, cfdeg in chair_specs:
                _dining_chair(
                    f"table_{tag}_chair_{cside}",
                    seat_center_xy=(cx, cy),
                    facing_deg=cfdeg,
                    mat_frame=MAT_CHAIR_FRAME,
                    mat_seat=MAT_CHAIR_SEAT,
                )

        # === LIGHTING ===
        # 2 ceiling fluorescents over counter (bright diner light)
        for i, (fx, fy) in enumerate([
            (-1.50, +2.10),
            (+1.50, +2.10),
        ]):
            _ceiling_fluorescent(
                f"fluor_{i}",
                location_xy=(fx, fy),
                ceiling_z=H,
                size_xy=(1.20, 0.30),
                light_energy=320,
            )
        # 2 warm pendants over middle 2 booths (intimate booth feel)
        for tag, bx in [('W1', -1.5), ('E1', +1.5)]:
            _pendant_light(
                f"pendant_booth_{tag}",
                ceiling_xy=(bx, BOOTH_TABLE_Y),
                ceiling_z=H,
                drop_to_z=2.00,
                base_mat="STEEL_GREY_DARK",
                shade_mat="EMISSIVE_WARM_PRACTICAL",
                shade_radius=0.16,
                shade_height=0.18,
            )
        # 2 warm pendants over free-standing tables (intimate dining)
        for tag, tx in [('W', TABLE_W_X), ('E', TABLE_E_X)]:
            _pendant_light(
                f"pendant_table_{tag}",
                ceiling_xy=(tx, TABLE_Y),
                ceiling_z=H,
                drop_to_z=2.05,
                base_mat="STEEL_GREY_DARK",
                shade_mat="EMISSIVE_WARM_PRACTICAL",
                shade_radius=0.14,
                shade_height=0.16,
            )

        # === ACTION ZONES ===

        # cook_at_grill_zone — cook standing in cook alley at grill
        action_zone(
            ac, "cook_at_grill_zone",
            (0.0, GRILL_Y_C - GRILL_DEPTH / 2 - 0.30, 0),
            facing_deg=0,    # facing N toward grill
            archetype_tags=[
                "single_close", "at_grill",
                "cook_position", "flipping_burgers",
                "calling_order_up", "the_short_order_cook",
                "behind_pass_through", "wiping_hands_on_apron",
                "the_visible_cook_beat",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # 4 bar stool zones
        position_labels = ["W-most", "second-W",
                           "second-E", "E-most"]
        for i, sx in enumerate(STOOL_X_POSITIONS):
            tag_set = ["stool_1_zone", "stool_2_zone",
                       "stool_3_zone", "stool_4_zone"][i]
            action_zone(
                ac, tag_set,
                (sx, STOOL_Y, 0.70),
                facing_deg=0,    # facing N toward counter
                archetype_tags=[
                    "single_seated", "on_diner_stool",
                    f"{position_labels[i]}_stool",
                    "eating_at_counter", "drinking_coffee_at_counter",
                    "the_lone_diner_at_counter",
                    "elbows_on_counter", "leaning_forward_at_counter",
                ],
                valid_yaw_arc=[0, 360],
                footprint_radius=0.30,
            )

        # 8 booth seat zones (4 booths × 2 sides each)
        # Sitter on bench seat is at SITTER_LOCAL_Y (~0.29) from
        # the pivot's back exterior face, in the +Y local direction
        # (toward the partner across the table).
        # For S bench facing N (fdeg=0): world Y = pivot_y + 0.29
        # For N bench facing S (fdeg=180): world Y = pivot_y - 0.29
        S_BENCH_SITTER_Y = BOOTH_S_BENCH_Y_PIVOT + SITTER_LOCAL_Y
        N_BENCH_SITTER_Y = BOOTH_N_BENCH_Y_PIVOT - SITTER_LOCAL_Y
        for tag, bx in zip(BOOTH_LABELS, BOOTH_X_POSITIONS):
            # South bench zone (facing N)
            action_zone(
                ac, f"booth_{tag}_S_zone",
                (bx, S_BENCH_SITTER_Y, 0.45),
                facing_deg=0,
                archetype_tags=[
                    "single_seated", "in_diner_booth",
                    "south_bench_facing_north",
                    f"booth_{tag.lower()}",
                    "across_from_partner_at_booth",
                    "the_diner_booth_conversation",
                    "the_witness_questioning_position",
                    "intimate_booth_meeting",
                ],
                valid_yaw_arc=[0, 360],
                footprint_radius=0.30,
            )
            # North bench zone (facing S)
            action_zone(
                ac, f"booth_{tag}_N_zone",
                (bx, N_BENCH_SITTER_Y, 0.45),
                facing_deg=180,
                archetype_tags=[
                    "single_seated", "in_diner_booth",
                    "north_bench_facing_south",
                    f"booth_{tag.lower()}",
                    "across_from_partner_at_booth",
                    "the_diner_booth_conversation",
                    "back_to_room_facing_partner",
                    "intimate_booth_meeting",
                ],
                valid_yaw_arc=[0, 360],
                footprint_radius=0.30,
            )

        # 4 free-standing table chair zones (N and S chairs only —
        # the cinematic "across the table" two-shot positions)
        table_chair_specs = [
            ("table_W_chair_N_zone", TABLE_W_X, TABLE_Y + CHAIR_OFFSET, 180,
             "north_chair_west_table_facing_south"),
            ("table_W_chair_S_zone", TABLE_W_X, TABLE_Y - CHAIR_OFFSET, 0,
             "south_chair_west_table_facing_north"),
            ("table_E_chair_N_zone", TABLE_E_X, TABLE_Y + CHAIR_OFFSET, 180,
             "north_chair_east_table_facing_south"),
            ("table_E_chair_S_zone", TABLE_E_X, TABLE_Y - CHAIR_OFFSET, 0,
             "south_chair_east_table_facing_north"),
        ]
        for zone_name, cx, cy, fdeg, position_label in table_chair_specs:
            action_zone(
                ac, zone_name,
                (cx, cy, 0.45),
                facing_deg=fdeg,
                archetype_tags=[
                    "single_seated", "on_diner_chair",
                    "at_free_standing_table",
                    f"{position_label}",
                    "across_table_two_shot",
                    "the_diner_table_conversation",
                    "red_vinyl_chrome_chair",
                    "casual_dining_position",
                ],
                valid_yaw_arc=[0, 360],
                footprint_radius=0.25,
            )

        # door_zone — at south door
        action_zone(
            ac, "door_zone",
            (DOOR_X, WALL_S + 0.50, 0),
            facing_deg=0,
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "entering_diner", "leaving_diner",
                "the_road_trip_arrival",
                "scanning_for_open_seat",
                "the_late_night_arrival",
                "fugitive_ducking_in",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("counter_top_C",
                (COUNTER_X_C, (COUNTER_Y_F + COUNTER_Y_B) / 2,
                 COUNTER_HEIGHT + COUNTER_TOP_T))
        ac.snap("counter_top_W",
                (COUNTER_X_C - 1.5, (COUNTER_Y_F + COUNTER_Y_B) / 2,
                 COUNTER_HEIGHT + COUNTER_TOP_T))
        ac.snap("counter_top_E",
                (COUNTER_X_C + 1.5, (COUNTER_Y_F + COUNTER_Y_B) / 2,
                 COUNTER_HEIGHT + COUNTER_TOP_T))
        ac.snap("grill_top_C",
                (GRILL_X_C, GRILL_Y_C, GRILL_HEIGHT + 0.04))
        ac.snap("pie_case_top",
                (PIE_X, (COUNTER_Y_F + COUNTER_Y_B) / 2,
                 COUNTER_HEIGHT + COUNTER_TOP_T + PIE_H))
        for s_i, sx in enumerate(STOOL_X_POSITIONS):
            ac.snap(f"stool_{s_i + 1}_seat",
                    (sx, STOOL_Y, STOOL_PED_H + STOOL_SEAT_T))
        for tag, bx in zip(BOOTH_LABELS, BOOTH_X_POSITIONS):
            ac.snap(f"booth_{tag}_table_top",
                    (bx, BOOTH_TABLE_Y, BOOTH_TABLE_H))
        ac.snap("table_W_top", (TABLE_W_X, TABLE_Y, TABLE_H))
        ac.snap("table_E_top", (TABLE_E_X, TABLE_Y, TABLE_H))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -2.25, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 7.50 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -2.25, 1.5))
        ac.snap("anchor_target_wall_north", (0, 3.75, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 2.25, 1.5))
        ac.snap("anchor_target_wall_south", (0, -3.75, 1.5))

        ac.snap("anchor_cam_wall_east", (-3.00, 0, 1.5))
        ac.snap("anchor_target_wall_east", (4.50, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (3.00, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-4.50, 0, 1.5))
