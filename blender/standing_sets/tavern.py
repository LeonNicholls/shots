"""
standing_sets/tavern.py
=======================
Standing set builder for tavern.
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


@register_set("tavern")
def build_tavern():
    """Tavern — 7.0m × 5.0m × 3.0m. Old-world warm pub aesthetic
    (heavy wood, dim warm lighting, bottle wall) that NB2 can dress
    as English pub, Western saloon, fantasy tavern, or modern
    speakeasy from the prompt.

    Cinematic vocabulary:
      - The lone drinker at the bar (iconic isolated character beat)
      - The bartender wiping glasses, offering counsel
      - "What'll it be?" — the order beat
      - The mysterious stranger walks in (door entry)
      - The card game / deal at the corner table
      - Last call
      - The quiet conversation between regulars at a corner table

    Distinguished from existing food/drink sets:
      - restaurant_booth: customer dining (booths, family vibe,
        food-focused, server access)
      - office_break_room: workplace, fluorescent, sterile
      - house_kitchen: residential, bright, family
      - Tavern: PUBLIC SOCIAL DRINKING space, warm dim wood
        atmosphere, stranger-friendly, iconic "everyone gathers"
        beat

    Layout (origin at floor center, bar along NORTH wall):
      - Bar (4.0m long, 1.10m tall) along north wall, with bar
        top (slight south overhang for armrest)
      - Back-bar against north wall (the bottle wall): lower
        base cabinet + counter + upper shelf unit with 2
        intermediate shelves between end panels and top cap,
        mirror back panel, 18 bottles distributed across 3
        shelf compartments
      - Bartender's working alley: 0.60m wide between bar back
        and back-bar front
      - 4 bar stools at y=+0.50 (south of bar, x=-1.5/-0.5/+0.5/+1.5)
      - 2 cafe tables in south half at (±1.5, -1.0), 0.70×0.70m
        each, with 2 chairs per table flanking E and W sides
        (different from break room's N/S pattern — for variety)
      - Door on south wall, centered (visitor enters and sees
        bar straight ahead, the iconic "stranger walks in" shot)

    Materials — old-world tavern vocabulary:
      - Floor: WOOD_DARK (heavy planking)
      - Walls: WOOD_MEDIUM (warm wood paneling — distinguishes
        from break room's painted walls and reception's
        off-white)
      - Ceiling: WALL_PAINT_OFF_WHITE (lighter contrast)
      - Bar front, top, back-bar, tables, chairs: WOOD_DARK
      - Bar stool pedestals + seats: WOOD_DARK
      - Bottles: alternating GLASS_CLEAR (clear spirits — vodka,
        gin) and WOOD_DARK (amber spirits — whiskey, scotch,
        rum) for visual variety
      - Mirror back panel: METAL_BRUSHED_STEEL (the iconic
        bar mirror behind bottles)
      - Lighting: 3 warm pendants over bar + 2 wall sconces
        (intimate dim atmosphere — dramatically different from
        the bright fluorescent office sets)

    Action zones (10):
      bartender_zone        — behind bar, "what'll it be"
      stool_1_zone          — W-most bar stool
      stool_2_zone          — second-W bar stool
      stool_3_zone          — second-E bar stool
      stool_4_zone          — E-most bar stool
      table_W_seat_W        — west chair of west table
      table_W_seat_E        — east chair of west table
      table_E_seat_W        — west chair of east table
      table_E_seat_E        — east chair of east table
      door_zone             — at south door, "stranger walks in"

    Iconic shots:
      - The arrival: from door looking N, bar dominating frame,
        bottles glittering on back-bar, stools like a row of
        invitations
      - The lone drinker: tight on character at stool, bar
        bottles in soft focus background
      - Across the bar: bartender's POV looking S over bar at
        seated patron, the counsel-giving beat
      - The corner table: medium of two characters at cafe
        table, intimate conspiratorial framing
      - The mirror reveal: shot OF the back-bar mirror showing
        a character's reflection while they're seemingly looking
        elsewhere
    """
    with AssetCollection("tavern") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 7.0
        D = 5.0
        H = 3.0
        WALL_T = 0.10
        WALL_S = -D / 2     # -2.50
        WALL_N = +D / 2     # +2.50
        WALL_E = +W / 2     # +3.50
        WALL_W = -W / 2     # -3.50

        # Bar (along north wall)
        BAR_W_DIM        = 4.00    # bar length east-west
        BAR_FRONT_DEPTH  = 0.50    # bar depth (front to back)
        BAR_HEIGHT       = 1.10    # bar height (chest-high for standing)
        BAR_TOP_T        = 0.04
        BAR_X_C          = 0.0
        BAR_Y_FRONT      = +1.00   # bar south face (visitor side)
        BAR_Y_BACK       = BAR_Y_FRONT + BAR_FRONT_DEPTH    # +1.50
        BAR_TOP_OVERHANG = 0.10    # south face overhang

        # Back-bar (against north wall, the bottle wall)
        BACKBAR_W_DIM    = 3.50
        BACKBAR_DEPTH    = 0.40
        BACKBAR_X_C      = 0.0
        BACKBAR_Y_C      = WALL_N - BACKBAR_DEPTH / 2    # +2.30
        BACKBAR_LOWER_H  = 0.85    # height of lower cabinet base
        BACKBAR_UPPER_H  = 1.05    # height of upper shelf unit
        BACKBAR_TOTAL_H  = BACKBAR_LOWER_H + BACKBAR_UPPER_H + 0.04 + 0.04
                                            # +0.04 counter + +0.04 top cap
        # Upper shelf unit z range: bottom z to top z
        BACKBAR_UPPER_Z_BOT = BACKBAR_LOWER_H + 0.04    # 0.89
        BACKBAR_UPPER_Z_TOP = BACKBAR_UPPER_Z_BOT + BACKBAR_UPPER_H  # 1.94
        END_PANEL_T      = 0.04
        SHELF_T          = 0.02

        # Bar stools (south of bar, patron seating)
        STOOL_Y          = +0.50
        STOOL_X_POSITIONS = [-1.5, -0.5, +0.5, +1.5]
        STOOL_PED_R      = 0.08
        STOOL_PED_H      = 0.69
        STOOL_SEAT_R     = 0.20
        STOOL_SEAT_T     = 0.06
        STOOL_BASE_R     = 0.25
        STOOL_BASE_T     = 0.03

        # Cafe tables (south half)
        CAFE_TABLE_Y     = -1.00
        CAFE_TABLE_W_X   = -1.50
        CAFE_TABLE_E_X   = +1.50
        CAFE_TABLE_DIM   = 0.70
        CAFE_TABLE_H     = 0.74

        # Cafe chairs (E and W sides of each table)
        CHAIR_OFFSET     = 0.775    # distance from table center to chair center

        # Door (south wall, centered)
        DOOR_X           = 0.0
        DOOR_W           = 1.00
        DOOR_H           = 2.10

        # Bottles on back-bar shelves
        BOTTLE_R         = 0.04
        BOTTLE_X_POSITIONS = [-1.50, -0.90, -0.30, +0.30, +0.90, +1.50]
        # Compartment z bottoms (where bottles sit):
        # Compartment 1: z=0.89 (lower cabinet top)
        # Compartment 2: z=1.20 (mid-low shelf top)
        # Compartment 3: z=1.55 (mid-high shelf top)
        SHELF_1_Z        = 1.20    # mid-low shelf top
        SHELF_2_Z        = 1.55    # mid-high shelf top
        # Bottles in each compartment have varying heights
        BOTTLE_HEIGHTS_C1 = [0.30, 0.28, 0.30, 0.26, 0.28, 0.30]
        BOTTLE_HEIGHTS_C2 = [0.32, 0.28, 0.30, 0.32, 0.30, 0.28]
        BOTTLE_HEIGHTS_C3 = [0.28, 0.32, 0.30, 0.28, 0.30, 0.32]

        # === MATERIALS ===
        MAT_FLOOR        = "WOOD_DARK"
        MAT_WALL         = "WOOD_MEDIUM"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_BAR          = "WOOD_DARK"
        MAT_BACKBAR      = "WOOD_DARK"
        MAT_MIRROR       = "METAL_BRUSHED_STEEL"
        MAT_STOOL        = "WOOD_DARK"
        MAT_TABLE_TOP    = "WOOD_DARK"
        MAT_TABLE_LEGS   = "WOOD_DARK"
        MAT_CHAIR_FRAME  = "WOOD_DARK"
        MAT_CHAIR_SEAT   = "FABRIC_NEUTRAL"
        MAT_DOOR         = "WOOD_DARK"
        MAT_TRIM         = "STEEL_GREY_DARK"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"
        MAT_PENDANT_BODY = "STEEL_GREY_DARK"
        MAT_PENDANT_SHADE = "EMISSIVE_WARM_PRACTICAL"
        MAT_SCONCE_BODY  = "STEEL_GREY_DARK"
        MAT_SCONCE_EMIT  = "EMISSIVE_WARM_PRACTICAL"
        # Bottles alternate between clear and amber
        BOTTLE_MATERIALS = ["GLASS_CLEAR", "WOOD_DARK"]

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

        # === NORTH, EAST, WEST WALLS (solid wood paneling) ===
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
            "tavern_door",
            location=(DOOR_X, WALL_S, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=0,
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === BAR (front block + top with overhang) ===
        # Front block (solid, visitor-facing tall)
        box("bar_front_block",
            (BAR_W_DIM, BAR_FRONT_DEPTH, BAR_HEIGHT),
            (BAR_X_C, (BAR_Y_FRONT + BAR_Y_BACK) / 2, BAR_HEIGHT / 2),
            material=MAT_BAR)
        # Bar top (with south overhang for armrest)
        box("bar_top",
            (BAR_W_DIM, BAR_FRONT_DEPTH + BAR_TOP_OVERHANG, BAR_TOP_T),
            (BAR_X_C,
             (BAR_Y_FRONT - BAR_TOP_OVERHANG / 2 + BAR_Y_BACK) / 2,
             BAR_HEIGHT + BAR_TOP_T / 2),
            material=MAT_BAR)

        # === BACK-BAR (against north wall, the bottle wall) ===
        # Lower base cabinet
        box("backbar_lower",
            (BACKBAR_W_DIM, BACKBAR_DEPTH, BACKBAR_LOWER_H),
            (BACKBAR_X_C, BACKBAR_Y_C, BACKBAR_LOWER_H / 2),
            material=MAT_BACKBAR)
        # Lower base counter top
        box("backbar_lower_top",
            (BACKBAR_W_DIM, BACKBAR_DEPTH + 0.02, 0.04),
            (BACKBAR_X_C, BACKBAR_Y_C - 0.01,
             BACKBAR_LOWER_H + 0.02),
            material=MAT_BACKBAR)
        # Upper shelf unit — end panels (W and E)
        for tag, lx_off in [
            ('W', -BACKBAR_W_DIM / 2 + END_PANEL_T / 2),
            ('E', +BACKBAR_W_DIM / 2 - END_PANEL_T / 2),
        ]:
            box(f"backbar_endpanel_{tag}",
                (END_PANEL_T, BACKBAR_DEPTH, BACKBAR_UPPER_H),
                (BACKBAR_X_C + lx_off, BACKBAR_Y_C,
                 (BACKBAR_UPPER_Z_BOT + BACKBAR_UPPER_Z_TOP) / 2),
                material=MAT_BACKBAR)
        # Mirror back panel (against north wall, behind shelves)
        box("backbar_mirror",
            (BACKBAR_W_DIM - 0.10, 0.04, BACKBAR_UPPER_H - 0.04),
            (BACKBAR_X_C, WALL_N - 0.05,
             (BACKBAR_UPPER_Z_BOT + BACKBAR_UPPER_Z_TOP) / 2),
            material=MAT_MIRROR)
        # 2 intermediate shelves (creating 3 bottle compartments)
        for tag, sz in [('1', SHELF_1_Z), ('2', SHELF_2_Z)]:
            box(f"backbar_shelf_{tag}",
                (BACKBAR_W_DIM - 0.10, BACKBAR_DEPTH - 0.05, SHELF_T),
                (BACKBAR_X_C, BACKBAR_Y_C, sz - SHELF_T / 2),
                material=MAT_BACKBAR)
        # Top cap
        box("backbar_top_cap",
            (BACKBAR_W_DIM, BACKBAR_DEPTH, 0.04),
            (BACKBAR_X_C, BACKBAR_Y_C,
             BACKBAR_UPPER_Z_TOP - 0.02),
            material=MAT_BACKBAR)

        # === BOTTLES (18 across 3 shelf compartments) ===
        compartments = [
            (BACKBAR_LOWER_H + 0.04, BOTTLE_HEIGHTS_C1),    # z_bottom=0.89
            (SHELF_1_Z, BOTTLE_HEIGHTS_C2),
            (SHELF_2_Z, BOTTLE_HEIGHTS_C3),
        ]
        for c_i, (z_bot, heights) in enumerate(compartments):
            for b_i, (bx, bh) in enumerate(zip(BOTTLE_X_POSITIONS,
                                                heights)):
                bottle_mat = BOTTLE_MATERIALS[(c_i + b_i) % 2]
                cylinder(f"bottle_{c_i}_{b_i}",
                         BOTTLE_R, bh,
                         (bx, BACKBAR_Y_C, z_bot + bh / 2),
                         segments=10,
                         material=bottle_mat)

        # === BAR STOOLS (4 along bar south face) ===
        for s_i, sx in enumerate(STOOL_X_POSITIONS):
            tag = f"stool_{s_i + 1}"
            # Base disc (stability)
            cylinder(f"{tag}_base",
                     STOOL_BASE_R, STOOL_BASE_T,
                     (sx, STOOL_Y, STOOL_BASE_T / 2),
                     segments=16,
                     material=MAT_STOOL)
            # Pedestal
            cylinder(f"{tag}_pedestal",
                     STOOL_PED_R, STOOL_PED_H,
                     (sx, STOOL_Y, STOOL_PED_H / 2),
                     segments=12,
                     material=MAT_STOOL)
            # Seat (round disc)
            cylinder(f"{tag}_seat",
                     STOOL_SEAT_R, STOOL_SEAT_T,
                     (sx, STOOL_Y, STOOL_PED_H + STOOL_SEAT_T / 2),
                     segments=16,
                     material=MAT_STOOL)

        # === CAFE TABLES (2 in south half) ===
        for tag, tx in [('W', CAFE_TABLE_W_X), ('E', CAFE_TABLE_E_X)]:
            _rect_table(
                f"cafe_table_{tag}",
                location_xy=(tx, CAFE_TABLE_Y),
                size_xyz=(CAFE_TABLE_DIM, CAFE_TABLE_DIM, CAFE_TABLE_H),
                mat_top=MAT_TABLE_TOP,
                mat_legs=MAT_TABLE_LEGS,
            )

        # === CAFE CHAIRS (2 per table, E/W flanking) ===
        chair_configs = [
            # West table chairs
            ('W_W', CAFE_TABLE_W_X - CHAIR_OFFSET, 90),     # facing E
            ('W_E', CAFE_TABLE_W_X + CHAIR_OFFSET, 270),    # facing W
            # East table chairs
            ('E_W', CAFE_TABLE_E_X - CHAIR_OFFSET, 90),
            ('E_E', CAFE_TABLE_E_X + CHAIR_OFFSET, 270),
        ]
        for tag, cx, fdeg in chair_configs:
            _dining_chair(
                f"cafe_chair_{tag}",
                seat_center_xy=(cx, CAFE_TABLE_Y),
                facing_deg=fdeg,
                mat_frame=MAT_CHAIR_FRAME,
                mat_seat=MAT_CHAIR_SEAT,
            )

        # === LIGHTING ===
        # 3 warm pendants over bar
        for i, px in enumerate([-1.5, 0.0, +1.5]):
            _pendant_light(
                f"pendant_{i}",
                ceiling_xy=(px, BAR_Y_FRONT - 0.10),    # over bar top
                ceiling_z=H,
                drop_to_z=2.00,    # shade bottom at z=2.00
                base_mat=MAT_PENDANT_BODY,
                shade_mat=MAT_PENDANT_SHADE,
                shade_radius=0.18,
                shade_height=0.20,
            )
        # 2 wall sconces (east and west walls, mid-room)
        _wall_sconce(
            "sconce_W",
            location=(WALL_W + 0.04, -0.50, 1.80),
            facing_deg=90,    # facing E into room from west wall
            mat_body=MAT_SCONCE_BODY,
            mat_emit=MAT_SCONCE_EMIT,
        )
        _wall_sconce(
            "sconce_E",
            location=(WALL_E - 0.04, -0.50, 1.80),
            facing_deg=270,    # facing W into room from east wall
            mat_body=MAT_SCONCE_BODY,
            mat_emit=MAT_SCONCE_EMIT,
        )

        # === ACTION ZONES ===

        # bartender_zone — behind bar, in the alley between bar and back-bar
        action_zone(
            ac, "bartender_zone",
            (0.0, BAR_Y_BACK + 0.30, 0),
            facing_deg=180,    # facing south toward patrons
            archetype_tags=[
                "single_close", "behind_bar",
                "bartender_position", "wiping_glasses",
                "pouring_drink", "leaning_on_bar_back",
                "what_will_it_be", "the_bartender_counsel",
                "polishing_bar_top", "checking_tab",
            ],
            valid_yaw_arc=[120, 240],
            footprint_radius=0.4,
        )

        # 4 bar stool zones
        for i, sx in enumerate(STOOL_X_POSITIONS):
            tag_set = ["stool_1_zone", "stool_2_zone",
                       "stool_3_zone", "stool_4_zone"][i]
            position_label = ["W-most", "second-W",
                              "second-E", "E-most"][i]
            action_zone(
                ac, tag_set,
                (sx, STOOL_Y, 0.75),
                facing_deg=0,    # facing N toward bar
                archetype_tags=[
                    "single_seated", "on_bar_stool",
                    f"{position_label}_stool",
                    "drinking_at_bar", "lone_drinker",
                    "elbows_on_bar", "leaning_forward_at_bar",
                    "the_iconic_bar_seat",
                ],
                valid_yaw_arc=[0, 360],
                footprint_radius=0.30,
            )

        # 4 cafe table seat zones
        cafe_zones = [
            ("table_W_seat_W", CAFE_TABLE_W_X - CHAIR_OFFSET, 90,
             "west_chair_west_table"),
            ("table_W_seat_E", CAFE_TABLE_W_X + CHAIR_OFFSET, 270,
             "east_chair_west_table"),
            ("table_E_seat_W", CAFE_TABLE_E_X - CHAIR_OFFSET, 90,
             "west_chair_east_table"),
            ("table_E_seat_E", CAFE_TABLE_E_X + CHAIR_OFFSET, 270,
             "east_chair_east_table"),
        ]
        for zone_name, cx, fdeg, position_label in cafe_zones:
            action_zone(
                ac, zone_name,
                (cx, CAFE_TABLE_Y, 0.45),
                facing_deg=fdeg,
                archetype_tags=[
                    "single_seated", "at_cafe_table",
                    f"{position_label}",
                    "intimate_conversation_position",
                    "the_corner_table_beat",
                    "card_game_position",
                    "the_quiet_drink_position",
                ],
                valid_yaw_arc=[0, 360],
                footprint_radius=0.30,
            )

        # door_zone — at south door
        action_zone(
            ac, "door_zone",
            (DOOR_X, WALL_S + 0.50, 0),
            facing_deg=0,
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "entering_tavern", "leaving_tavern",
                "the_stranger_walks_in",
                "the_dramatic_entrance",
                "scanning_the_room_on_arrival",
                "last_call_departure",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("bar_top_C",
                (BAR_X_C, (BAR_Y_FRONT + BAR_Y_BACK) / 2,
                 BAR_HEIGHT + BAR_TOP_T))
        ac.snap("bar_top_W",
                (BAR_X_C - 1.5, (BAR_Y_FRONT + BAR_Y_BACK) / 2,
                 BAR_HEIGHT + BAR_TOP_T))
        ac.snap("bar_top_E",
                (BAR_X_C + 1.5, (BAR_Y_FRONT + BAR_Y_BACK) / 2,
                 BAR_HEIGHT + BAR_TOP_T))
        ac.snap("backbar_lower_top_C",
                (BACKBAR_X_C, BACKBAR_Y_C, BACKBAR_LOWER_H + 0.04))
        for s_i, sx in enumerate(STOOL_X_POSITIONS):
            ac.snap(f"stool_{s_i + 1}_seat",
                    (sx, STOOL_Y, STOOL_PED_H + STOOL_SEAT_T))
        ac.snap("cafe_table_W_top",
                (CAFE_TABLE_W_X, CAFE_TABLE_Y, CAFE_TABLE_H))
        ac.snap("cafe_table_E_top",
                (CAFE_TABLE_E_X, CAFE_TABLE_Y, CAFE_TABLE_H))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -1.00, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 5.00 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -1.00, 1.5))
        ac.snap("anchor_target_wall_north", (0, 2.50, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 1.00, 1.5))
        ac.snap("anchor_target_wall_south", (0, -2.50, 1.5))

        ac.snap("anchor_cam_wall_east", (-2.00, 0, 1.5))
        ac.snap("anchor_target_wall_east", (3.50, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (2.00, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-3.50, 0, 1.5))
