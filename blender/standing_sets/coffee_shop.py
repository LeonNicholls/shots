"""
standing_sets/coffee_shop.py
============================
Standing set builder for coffee_shop.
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


@register_set("coffee_shop")
def build_coffee_shop():
    """Coffee shop / Starbucks-style cafe — 12.0m × 9.0m × 3.0m.

    The classic third-place coffee shop. Open layout designed to guide
    customers from the south entrance toward the long west-wall counter.
    Customer flow: queue past pastry display → order at register →
    move north along counter watching baristas craft drinks at the
    espresso machines → continue to hand-off plane to pick up drink.

    Behind the counter sits the BARISTA WORKSPACE — a 1m-wide service
    aisle between the counter back and the supply-shelf wall. Baristas
    move freely between register, espresso bar, and hand-off plane,
    and exit to the back-of-house through a storage door on the west
    wall.

    The eastern half of the room is given over to seating: a 3.5m
    communal table down the spine where freelancers/writers camp with
    laptops; an armchair cluster in the SE corner where dates linger
    over flat whites; multiple small 2-seater tables for intimate
    conversations; and a window bar along the east wall with stools
    facing out (the iconic laptop-camper position). Retail shelves on
    the north wall display whole-bean bags and branded mugs.

    CINEMATIC VOCABULARY:
      * the_freelancer_with_laptop (communal table)
      * the_first_date_armchair_pose (SE armchair cluster)
      * the_breakup_conversation (across 2-seater)
      * the_job_interview (armchair cluster, suit and notepad)
      * the_what_can_i_get_started_pose (customer at register)
      * the_barista_crafting_pose (behind espresso machines)
      * the_pickup_pose (at hand-off plane, watching cup arrive)
      * the_morning_rush_blur (line of customers at register)
      * the_screenwriter_drafts_pose (third-act crisis at communal table)
      * the_recognition_moment (entering, locking eyes with someone)
      * the_wifi_camper (4-hour sit, three drinks, window bar)
      * the_laptop_open_with_headphones
      * the_barista_supplies_run (going to back-of-house through storage)
      * the_window_bar_solo_pose (alone at window with laptop)

    DISTINCT FROM:
      - restaurant_booth: that's seated table service with food; this
        is counter-service walk-up with drinks-focused menu
      - tavern: alcohol-based bar venue; this is a daytime cafe
      - office_break_room: employee-only space; this is customer-facing
        retail with register and queue
      - diner: that has counter-seating and table service; this has
        a queue-and-pickup counter with no seating AT the counter
    """
    with AssetCollection("coffee_shop") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 12.0
        D = 9.0
        H = 3.0
        WALL_T = 0.10
        WALL_W = -W / 2     # -6.0
        WALL_E = +W / 2     # +6.0
        WALL_S = -D / 2     # -4.5
        WALL_N = +D / 2     # +4.5

        # Storefront door (south wall, offset east of center)
        DOOR_X = +2.0
        DOOR_W = 1.0
        DOOR_H = 2.10

        # Storage door (west wall, south end — back-of-house access)
        STORAGE_DOOR_Y = -3.5
        STORAGE_DOOR_W = 0.80
        STORAGE_DOOR_H = 2.10

        # === SUPPLY SHELVES (mounted on west wall, BEHIND barista) ===
        SUPPLY_X_BACK = WALL_W + 0.05            # -5.95 (against wall)
        SUPPLY_X_C = WALL_W + 0.20               # -5.80
        SUPPLY_X_FRONT = WALL_W + 0.40           # -5.60 (east face)
        SUPPLY_DEPTH = 0.40
        SUPPLY_Y_LO = -2.5
        SUPPLY_Y_HI = +3.5
        SUPPLY_Y_C = (SUPPLY_Y_LO + SUPPLY_Y_HI) / 2     # +0.5
        SUPPLY_LENGTH = SUPPLY_Y_HI - SUPPLY_Y_LO         # 6.0
        SUPPLY_LEVELS = [0.40, 0.80, 1.20, 1.60, 2.00]

        # === BARISTA WORKSPACE (1m wide, between supply shelves and counter back) ===
        BARISTA_X_LO = WALL_W + SUPPLY_DEPTH     # -5.6
        BARISTA_X_HI = BARISTA_X_LO + 1.0        # -4.6 (= counter back)

        # === COUNTER (pulled forward, customer-facing) ===
        COUNTER_DEPTH = 1.0
        COUNTER_X_BACK = BARISTA_X_HI            # -4.6 (barista side)
        COUNTER_X_FRONT = COUNTER_X_BACK + COUNTER_DEPTH    # -3.6 (customer side)
        COUNTER_X_C = (COUNTER_X_BACK + COUNTER_X_FRONT) / 2    # -4.1
        # Three sections along Y axis:
        PASTRY_Y_LO, PASTRY_Y_HI = -3.0, -1.5
        PASTRY_Y_C = (PASTRY_Y_LO + PASTRY_Y_HI) / 2     # -2.25
        PASTRY_LEN = PASTRY_Y_HI - PASTRY_Y_LO            # 1.5
        PASTRY_H = 0.85
        PASTRY_BODY_H = 0.55
        PASTRY_GLASS_H = 0.30

        MAIN_Y_LO, MAIN_Y_HI = -1.5, +1.5
        MAIN_Y_C = (MAIN_Y_LO + MAIN_Y_HI) / 2            # 0.0
        MAIN_LEN = MAIN_Y_HI - MAIN_Y_LO                  # 3.0
        MAIN_H = 1.10

        HANDOFF_Y_LO, HANDOFF_Y_HI = +1.5, +3.0
        HANDOFF_Y_C = (HANDOFF_Y_LO + HANDOFF_Y_HI) / 2   # +2.25
        HANDOFF_LEN = HANDOFF_Y_HI - HANDOFF_Y_LO         # 1.5
        HANDOFF_H = 0.95

        COUNTER_TOP_T = 0.04
        COUNTER_OVER = 0.10

        # Register / POS — south end of main counter (customer's first stop)
        REGISTER_X_C = COUNTER_X_C - 0.10        # slightly back from front
        REGISTER_Y_C = -1.0                       # south end of main counter
        REGISTER_W = 0.35
        REGISTER_D = 0.25
        REGISTER_H_DIM = 0.30

        # Espresso machines (on main counter top, north of register)
        ESPRESSO_W = 0.45
        ESPRESSO_H_DIM = 0.50
        ESPRESSO_X_C = COUNTER_X_C + 0.15        # toward customer side for visibility
        ESPRESSO_Y_POS = [+0.0, +0.6, +1.2]      # 3 machines, north of register

        # === COMMUNAL TABLE (center spine) ===
        COMMUNAL_X_C = +1.0
        COMMUNAL_Y_C = 0.0
        COMMUNAL_W = 0.80
        COMMUNAL_L = 3.5
        COMMUNAL_H = 0.75
        COMMUNAL_CHAIR_OFFSET = 0.65
        COMMUNAL_CHAIR_Y_POSITIONS = [-1.2, 0.0, +1.2]

        # === ARMCHAIR CLUSTER (SE corner) ===
        ARMCHAIR_W_X = +3.0
        ARMCHAIR_E_X = +5.0
        ARMCHAIR_CLUSTER_Y = -2.5
        COFFEE_TABLE_X = +4.0
        COFFEE_TABLE_Y = -2.5

        # === SMALL 2-SEATER TABLES (5 total) ===
        # V2: NW table moved from (-3, +3.5) to (-1.5, +3.5) to clear
        # the customer_at_handoff_zone in front of the hand-off plane.
        SMALL_TABLES = [
            ('N_west', -1.5, +3.5),     # north of hand-off, east of counter
            ('NE',     +5.0, +3.0),     # NE corner (south of retail shelves)
            ('S_west', -1.5, -3.0),     # south central, between counter and door
            ('S_mid',  +1.0, -3.5),     # south of communal table
            ('E_mid',  +4.0, +1.0),     # east of communal, south of NE 2-seater
        ]
        SEATER_W = 0.70
        SEATER_H = 0.75
        SEATER_CHAIR_OFFSET = 0.55

        # === WINDOW BAR (along east wall, CENTER of wall) ===
        # V2: moved from south end (y -3 to -0.5) to center (y -1.25 to
        # +1.25) — previously the southernmost stool at (+5, -2.5)
        # collided with the east armchair which is also at (+5, -2.5).
        BAR_X_BACK = WALL_E - 0.05               # +5.95 (against wall)
        BAR_X_FRONT = WALL_E - 0.40              # +5.60 (room side)
        BAR_X_C = WALL_E - 0.20                  # +5.80
        BAR_DEPTH = 0.40
        BAR_Y_LO = -1.25
        BAR_Y_HI = +1.25
        BAR_Y_C = (BAR_Y_LO + BAR_Y_HI) / 2      # 0.0 (center of east wall)
        BAR_LENGTH = BAR_Y_HI - BAR_Y_LO          # 2.5
        BAR_H = 1.05
        BAR_STOOL_X = WALL_E - 1.00              # +5.00 (1m off wall, west of bar)
        BAR_STOOL_Y_POS = [-1.0, 0.0, +1.0]      # 3 stools, centered on bar

        # === RETAIL SHELVES (north wall, east half — coffee beans / mugs) ===
        RETAIL_X_LO = +1.0
        RETAIL_X_HI = +4.0
        RETAIL_X_C = (RETAIL_X_LO + RETAIL_X_HI) / 2     # +2.5
        RETAIL_LENGTH = RETAIL_X_HI - RETAIL_X_LO         # 3.0
        RETAIL_DEPTH = 0.40
        RETAIL_Y_BACK = WALL_N - 0.05                     # +4.45
        RETAIL_Y_C = WALL_N - RETAIL_DEPTH / 2            # +4.30
        RETAIL_LEVELS = [0.30, 0.70, 1.10, 1.50, 1.90]

        # === MATERIALS ===
        MAT_FLOOR              = "LINOLEUM_PALE"
        MAT_WALL               = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING            = "WALL_PAINT_OFF_WHITE"
        MAT_COUNTER_FRONT      = "WOOD_DARK"
        MAT_COUNTER_TOP        = "STONE_COUNTER_LIGHT"
        MAT_PASTRY_GLASS       = "GLASS_CLEAR"
        MAT_PASTRY_BODY        = "WOOD_DARK"
        MAT_REGISTER           = "STEEL_GREY_DARK"
        MAT_REGISTER_SCREEN    = "EMISSIVE_SCREEN"
        MAT_ESPRESSO           = "STEEL_GREY_DARK"
        MAT_SUPPLY_BACK        = "STEEL_GREY_DARK"
        MAT_SUPPLY_SHELF       = "WOOD_DARK"
        MAT_COMMUNAL_TOP       = "WOOD_DARK"
        MAT_COMMUNAL_LEGS      = "STEEL_GREY_DARK"
        MAT_DCHAIR_FRAME       = "STEEL_GREY_DARK"
        MAT_DCHAIR_SEAT        = "FABRIC_NEUTRAL"
        MAT_ARMCHAIR           = "FABRIC_NEUTRAL"
        MAT_COFFEE_TABLE       = "WOOD_DARK"
        MAT_SMALL_TABLE        = "WOOD_DARK"
        MAT_BAR_TOP            = "WOOD_DARK"
        MAT_BAR_LEGS           = "STEEL_GREY_DARK"
        MAT_BAR_STOOL_SEAT     = "WOOD_DARK"
        MAT_BAR_STOOL_LEGS     = "STEEL_GREY_DARK"
        MAT_RETAIL_BACK        = "STEEL_GREY_DARK"
        MAT_RETAIL_SHELF       = "WOOD_DARK"
        MAT_DOOR               = "GLASS_CLEAR"
        MAT_DOOR_TRIM          = "METAL_BRUSHED_STEEL"
        MAT_HANDLE             = "METAL_BRUSHED_STEEL"
        MAT_STORAGE_DOOR       = "STEEL_GREY_DARK"
        MAT_PENDANT_BASE       = "STEEL_GREY_DARK"
        MAT_PENDANT_SHADE      = "EMISSIVE_WARM_AMBIENT"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL with storefront door ===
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
        s_lintel_h = H - DOOR_H
        _wall_box("wall_S_door_lintel",
                  (DOOR_W, WALL_T, s_lintel_h),
                  (DOOR_X, WALL_S - WALL_T / 2,
                   DOOR_H + s_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))

        # === N, E walls ===
        _wall_box("wall_N", (W, WALL_T, H),
                  (0, WALL_N + WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))
        _wall_box("wall_E", (WALL_T, D, H),
                  (WALL_E + WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))

        # === WEST WALL with storage door (back-of-house access) ===
        sd_half = STORAGE_DOOR_W / 2
        for label, (y0, y1) in [
            ('S', (WALL_S, STORAGE_DOOR_Y - sd_half)),
            ('N', (STORAGE_DOOR_Y + sd_half, WALL_N)),
        ]:
            seg_d = y1 - y0
            if seg_d <= 0.001: continue
            _wall_box(f"wall_W_{label}", (WALL_T, seg_d, H),
                      (WALL_W - WALL_T / 2, (y0 + y1) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="west", wall_normal=(+1, 0, 0))
        sd_lintel_h = H - STORAGE_DOOR_H
        _wall_box("wall_W_storage_lintel",
                  (WALL_T, STORAGE_DOOR_W, sd_lintel_h),
                  (WALL_W - WALL_T / 2, STORAGE_DOOR_Y,
                   STORAGE_DOOR_H + sd_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))

        # === STOREFRONT GLASS DOOR ===
        _interior_door_closed(
            "storefront_door",
            location=(DOOR_X, WALL_S, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=0,
            mat_door=MAT_DOOR,
            mat_trim=MAT_DOOR_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === STORAGE DOOR (back-of-house, west wall) ===
        _interior_door_closed(
            "storage_door",
            location=(WALL_W, STORAGE_DOOR_Y, STORAGE_DOOR_H / 2),
            size_wh=(STORAGE_DOOR_W, STORAGE_DOOR_H),
            facing_deg=90,    # door faces east (into barista workspace)
            mat_door=MAT_STORAGE_DOOR,
            mat_trim=MAT_WALL,
            mat_knob=MAT_HANDLE,
            knob_side='L',
        )

        # === SUPPLY SHELVES (west wall behind barista) ===
        # Back panel
        box("supply_shelves_back",
            (0.05, SUPPLY_LENGTH, 2.20),
            (SUPPLY_X_BACK, SUPPLY_Y_C, 1.10),
            material=MAT_SUPPLY_BACK)
        # 5 shelf surfaces
        for level_idx, sz in enumerate(SUPPLY_LEVELS, start=1):
            box(f"supply_shelf_L{level_idx}",
                (SUPPLY_DEPTH, SUPPLY_LENGTH, 0.03),
                (SUPPLY_X_C, SUPPLY_Y_C, sz),
                material=MAT_SUPPLY_SHELF)

        # === COUNTER: PASTRY DISPLAY (south, glass front) ===
        box("pastry_display_body",
            (COUNTER_DEPTH, PASTRY_LEN, PASTRY_BODY_H),
            (COUNTER_X_C, PASTRY_Y_C, PASTRY_BODY_H / 2),
            material=MAT_PASTRY_BODY)
        box("pastry_display_glass",
            (COUNTER_DEPTH, PASTRY_LEN, PASTRY_GLASS_H),
            (COUNTER_X_C, PASTRY_Y_C,
             PASTRY_BODY_H + PASTRY_GLASS_H / 2),
            material=MAT_PASTRY_GLASS)
        box("pastry_display_top",
            (COUNTER_DEPTH + COUNTER_OVER, PASTRY_LEN + 0.02,
             COUNTER_TOP_T),
            (COUNTER_X_C + COUNTER_OVER / 2, PASTRY_Y_C,
             PASTRY_H + COUNTER_TOP_T / 2),
            material=MAT_COUNTER_TOP)

        # === COUNTER: MAIN SECTION (register + espresso) ===
        box("counter_main_front",
            (COUNTER_DEPTH, MAIN_LEN, MAIN_H),
            (COUNTER_X_C, MAIN_Y_C, MAIN_H / 2),
            material=MAT_COUNTER_FRONT)
        box("counter_main_top",
            (COUNTER_DEPTH + COUNTER_OVER, MAIN_LEN + 0.02,
             COUNTER_TOP_T),
            (COUNTER_X_C + COUNTER_OVER / 2, MAIN_Y_C,
             MAIN_H + COUNTER_TOP_T / 2),
            material=MAT_COUNTER_TOP)

        # === COUNTER: HAND-OFF PLANE (north) ===
        box("handoff_plane_front",
            (COUNTER_DEPTH, HANDOFF_LEN, HANDOFF_H),
            (COUNTER_X_C, HANDOFF_Y_C, HANDOFF_H / 2),
            material=MAT_COUNTER_FRONT)
        box("handoff_plane_top",
            (COUNTER_DEPTH + COUNTER_OVER, HANDOFF_LEN + 0.02,
             COUNTER_TOP_T),
            (COUNTER_X_C + COUNTER_OVER / 2, HANDOFF_Y_C,
             HANDOFF_H + COUNTER_TOP_T / 2),
            material=MAT_COUNTER_TOP)

        # === REGISTER / POS (on counter top, south end of main counter) ===
        # Register body
        box("register_body",
            (REGISTER_W, REGISTER_D, REGISTER_H_DIM),
            (REGISTER_X_C, REGISTER_Y_C,
             MAIN_H + COUNTER_TOP_T + REGISTER_H_DIM / 2),
            material=MAT_REGISTER)
        # Register screen (small emissive face on customer side)
        box("register_screen",
            (0.02, REGISTER_D - 0.04, REGISTER_H_DIM - 0.06),
            (REGISTER_X_C + REGISTER_W / 2 + 0.005, REGISTER_Y_C,
             MAIN_H + COUNTER_TOP_T + REGISTER_H_DIM / 2),
            material=MAT_REGISTER_SCREEN)

        # === ESPRESSO MACHINES (3 on main counter, north of register) ===
        for idx, ey in enumerate(ESPRESSO_Y_POS, start=1):
            box(f"espresso_machine_{idx}",
                (ESPRESSO_W, ESPRESSO_W, ESPRESSO_H_DIM),
                (ESPRESSO_X_C, ey,
                 MAIN_H + COUNTER_TOP_T + ESPRESSO_H_DIM / 2),
                material=MAT_ESPRESSO)

        # === COMMUNAL TABLE (center spine) ===
        _rect_table("communal_table",
                    location_xy=(COMMUNAL_X_C, COMMUNAL_Y_C),
                    size_xyz=(COMMUNAL_W, COMMUNAL_L, COMMUNAL_H),
                    mat_top=MAT_COMMUNAL_TOP,
                    mat_legs=MAT_COMMUNAL_LEGS,
                    leg_inset=0.10)
        for side_tag, side_offset, facing in [
            ('W', -COMMUNAL_CHAIR_OFFSET, 90),
            ('E', +COMMUNAL_CHAIR_OFFSET, 270),
        ]:
            chair_x = COMMUNAL_X_C + side_offset
            for cy_idx, cy in enumerate(COMMUNAL_CHAIR_Y_POSITIONS, start=1):
                _dining_chair(
                    f"communal_chair_{side_tag}_{cy_idx}",
                    seat_center_xy=(chair_x, cy),
                    facing_deg=facing,
                    mat_frame=MAT_DCHAIR_FRAME,
                    mat_seat=MAT_DCHAIR_SEAT,
                )

        # === ARMCHAIR CLUSTER (SE corner) ===
        _armchair("armchair_W",
                  pivot_xy=(ARMCHAIR_W_X, ARMCHAIR_CLUSTER_Y),
                  facing_deg=90,    # facing E
                  material=MAT_ARMCHAIR)
        _armchair("armchair_E",
                  pivot_xy=(ARMCHAIR_E_X, ARMCHAIR_CLUSTER_Y),
                  facing_deg=270,   # facing W
                  material=MAT_ARMCHAIR)
        _coffee_table_rect(
            "armchair_coffee_table",
            location=(COFFEE_TABLE_X, COFFEE_TABLE_Y, 0),
            size_xy=(0.60, 0.60),
            height=0.42,
            material=MAT_COFFEE_TABLE,
        )

        # === 5 SMALL 2-SEATER TABLES ===
        for tag, sx, sy in SMALL_TABLES:
            _rect_table(
                f"small_table_{tag}",
                location_xy=(sx, sy),
                size_xyz=(SEATER_W, SEATER_W, SEATER_H),
                mat_top=MAT_SMALL_TABLE,
                mat_legs=MAT_COMMUNAL_LEGS,
                leg_inset=0.08,
            )
            _dining_chair(
                f"small_table_{tag}_chair_S",
                seat_center_xy=(sx, sy - SEATER_CHAIR_OFFSET),
                facing_deg=0,    # facing N
                mat_frame=MAT_DCHAIR_FRAME,
                mat_seat=MAT_DCHAIR_SEAT,
            )
            _dining_chair(
                f"small_table_{tag}_chair_N",
                seat_center_xy=(sx, sy + SEATER_CHAIR_OFFSET),
                facing_deg=180,    # facing S
                mat_frame=MAT_DCHAIR_FRAME,
                mat_seat=MAT_DCHAIR_SEAT,
            )

        # === WINDOW BAR (along east wall, south section) ===
        # Bar counter front
        box("window_bar_front",
            (BAR_DEPTH, BAR_LENGTH, BAR_H),
            (BAR_X_C, BAR_Y_C, BAR_H / 2),
            material=MAT_BAR_LEGS)
        # Bar counter top
        box("window_bar_top",
            (BAR_DEPTH + COUNTER_OVER / 2, BAR_LENGTH + 0.02,
             COUNTER_TOP_T),
            (BAR_X_C - COUNTER_OVER / 4, BAR_Y_C,
             BAR_H + COUNTER_TOP_T / 2),
            material=MAT_BAR_TOP)
        # 3 bar stools facing east toward bar
        for idx, sy in enumerate(BAR_STOOL_Y_POS, start=1):
            _bar_stool(
                f"bar_stool_{idx}",
                location=(BAR_STOOL_X, sy, 0),
                seat_mat=MAT_BAR_STOOL_SEAT,
                legs_mat=MAT_BAR_STOOL_LEGS,
                seat_height=0.65,
                seat_diameter=0.36,
            )

        # === RETAIL SHELVES (north wall, east half) ===
        box("retail_back",
            (RETAIL_LENGTH, 0.05, 2.10),
            (RETAIL_X_C, RETAIL_Y_BACK, 1.05),
            material=MAT_RETAIL_BACK)
        for level_idx, sz in enumerate(RETAIL_LEVELS, start=1):
            box(f"retail_L{level_idx}",
                (RETAIL_LENGTH, RETAIL_DEPTH, 0.03),
                (RETAIL_X_C, RETAIL_Y_C, sz),
                material=MAT_RETAIL_SHELF)

        # === LIGHTING ===
        # 6 ceiling fluorescents (3 cols × 2 rows) — calibrated 150
        for fx_idx, fx in enumerate([-3.0, 0.0, +3.0], start=1):
            for fy_idx, fy in enumerate([-1.5, +1.5], start=1):
                _ceiling_fluorescent(
                    f"ceil_fluor_{fx_idx}_{fy_idx}",
                    location_xy=(fx, fy),
                    ceiling_z=H,
                    size_xy=(1.20, 0.30),
                    light_energy=150,
                )

        # 3 warm pendants over communal table
        for cy_idx, cy in enumerate(COMMUNAL_CHAIR_Y_POSITIONS, start=1):
            _pendant_light(
                f"pendant_communal_{cy_idx}",
                ceiling_xy=(COMMUNAL_X_C, cy),
                ceiling_z=H,
                drop_to_z=2.20,
                base_mat=MAT_PENDANT_BASE,
                shade_mat=MAT_PENDANT_SHADE,
                shade_radius=0.13,
                shade_height=0.18,
            )

        # 1 warm pendant over armchair cluster
        _pendant_light(
            "pendant_armchair",
            ceiling_xy=(COFFEE_TABLE_X, COFFEE_TABLE_Y),
            ceiling_z=H,
            drop_to_z=2.20,
            base_mat=MAT_PENDANT_BASE,
            shade_mat=MAT_PENDANT_SHADE,
            shade_radius=0.16,
            shade_height=0.20,
        )

        # 1 warm pendant over window bar (mid)
        _pendant_light(
            "pendant_window_bar",
            ceiling_xy=(BAR_STOOL_X + 0.30, BAR_Y_C),
            ceiling_z=H,
            drop_to_z=2.20,
            base_mat=MAT_PENDANT_BASE,
            shade_mat=MAT_PENDANT_SHADE,
            shade_radius=0.13,
            shade_height=0.18,
        )

        # === ACTION ZONES ===
        # 1. customer_at_register_zone — at register
        action_zone(ac, "customer_at_register_zone",
                    (-3.0, REGISTER_Y_C, 0),
                    facing_deg=270,    # facing W (toward register/barista)
                    archetype_tags=[
                        "single_close", "at_register",
                        "the_what_can_i_get_started_pose",
                        "ordering_coffee",
                        "the_morning_rush_pose",
                        "the_indecisive_customer",
                        "paying_at_register",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 2. barista_at_register_zone — behind counter at register
        action_zone(ac, "barista_at_register_zone",
                    (-5.1, REGISTER_Y_C, 0),
                    facing_deg=90,    # facing E (toward customer)
                    archetype_tags=[
                        "single_close", "behind_counter",
                        "the_cashier_pose",
                        "the_register_pose",
                        "taking_order",
                        "facing_customer_across_counter",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 3. customer_at_handoff_zone
        action_zone(ac, "customer_at_handoff_zone",
                    (-3.0, HANDOFF_Y_C, 0),
                    facing_deg=270,    # facing W
                    archetype_tags=[
                        "single_close", "at_handoff_plane",
                        "the_pickup_pose",
                        "waiting_for_drink",
                        "the_name_called_pose",
                        "drink_in_hand",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 4. barista_at_espresso_zone
        action_zone(ac, "barista_at_espresso_zone",
                    (-5.1, +0.6, 0),
                    facing_deg=90,
                    archetype_tags=[
                        "single_close", "at_espresso_machines",
                        "the_barista_crafting_pose",
                        "making_drinks",
                        "steaming_milk_pose",
                        "the_latte_art_pose",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 5. at_storage_door_zone — barista going to back-of-house
        action_zone(ac, "at_storage_door_zone",
                    (-5.2, STORAGE_DOOR_Y, 0),
                    facing_deg=270,    # facing W (toward door)
                    archetype_tags=[
                        "doorway_threshold", "single_entry",
                        "going_to_storage",
                        "the_barista_supplies_run",
                        "back_of_house_access",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 6. at_communal_table_zone
        action_zone(ac, "at_communal_table_zone",
                    (COMMUNAL_X_C - COMMUNAL_CHAIR_OFFSET, 0.0, 0.45),
                    facing_deg=90,
                    archetype_tags=[
                        "single_seated", "at_communal_table",
                        "the_freelancer_with_laptop",
                        "the_screenwriter_drafts_pose",
                        "the_long_sit",
                        "the_wifi_camper",
                        "headphones_on_pose",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 7. at_armchair_zone
        action_zone(ac, "at_armchair_zone",
                    (ARMCHAIR_W_X, ARMCHAIR_CLUSTER_Y, 0.45),
                    facing_deg=90,
                    archetype_tags=[
                        "single_seated", "in_armchair",
                        "the_first_date_armchair_pose",
                        "the_job_interview_pose",
                        "the_comfortable_pose",
                        "the_long_conversation_pose",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 8. at_2seater_zone — at small table (intimate conversation)
        # Use NE 2-seater as the canonical zone position
        ne_x, ne_y = +5.0, +3.0
        action_zone(ac, "at_2seater_zone",
                    (ne_x, ne_y - SEATER_CHAIR_OFFSET, 0.45),
                    facing_deg=0,
                    archetype_tags=[
                        "single_seated", "at_2seater_table",
                        "the_intimate_conversation_pose",
                        "the_breakup_conversation",
                        "the_recognition_moment",
                        "the_first_date_table_pose",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 9. at_window_bar_zone — sitting at window bar (the laptop camper)
        action_zone(ac, "at_window_bar_zone",
                    (BAR_STOOL_X, BAR_Y_C, 0.65),
                    facing_deg=90,    # facing E (toward bar / window)
                    archetype_tags=[
                        "single_seated", "at_window_bar",
                        "the_window_bar_solo_pose",
                        "the_wifi_camper",
                        "the_solo_reader_pose",
                        "looking_out_window",
                        "the_laptop_camper",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 10. door_entry_zone
        action_zone(ac, "door_entry_zone",
                    (DOOR_X, WALL_S + 0.5, 0),
                    facing_deg=0,
                    archetype_tags=[
                        "doorway_threshold", "single_entry",
                        "entering_coffee_shop",
                        "the_recognition_moment",
                        "the_arriving_pose",
                        "scanning_for_seat",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # === SNAP POINTS ===
        ac.snap("counter_main_top_C",
                (COUNTER_X_FRONT, MAIN_Y_C, MAIN_H + COUNTER_TOP_T))
        ac.snap("handoff_plane_top_C",
                (COUNTER_X_FRONT, HANDOFF_Y_C, HANDOFF_H + COUNTER_TOP_T))
        ac.snap("pastry_display_top_C",
                (COUNTER_X_FRONT, PASTRY_Y_C, PASTRY_H + COUNTER_TOP_T))
        ac.snap("register_top",
                (REGISTER_X_C, REGISTER_Y_C,
                 MAIN_H + COUNTER_TOP_T + REGISTER_H_DIM))
        ac.snap("communal_table_top_C",
                (COMMUNAL_X_C, COMMUNAL_Y_C, COMMUNAL_H))
        ac.snap("coffee_table_top_C",
                (COFFEE_TABLE_X, COFFEE_TABLE_Y, 0.42))
        for tag, sx, sy in SMALL_TABLES:
            ac.snap(f"small_table_{tag}_top_C", (sx, sy, SEATER_H))
        ac.snap("window_bar_top_C", (BAR_X_FRONT, BAR_Y_C, BAR_H))
        for idx, ey in enumerate(ESPRESSO_Y_POS, start=1):
            ac.snap(f"espresso_machine_{idx}_top",
                    (ESPRESSO_X_C, ey,
                     MAIN_H + COUNTER_TOP_T + ESPRESSO_H_DIM))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -3.00, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 9.00 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -3.00, 1.5))
        ac.snap("anchor_target_wall_north", (0, 4.50, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 3.00, 1.5))
        ac.snap("anchor_target_wall_south", (0, -4.50, 1.5))

        ac.snap("anchor_cam_wall_east", (-4.50, 0, 1.5))
        ac.snap("anchor_target_wall_east", (6.00, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (4.50, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-6.00, 0, 1.5))
