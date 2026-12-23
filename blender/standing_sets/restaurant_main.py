"""
standing_sets/restaurant_main.py
================================
Standing set builder for restaurant_main.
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


@register_set("restaurant_main")
def build_restaurant_main():
    """Restaurant Main — 10.0m × 8.0m × 3.5m. A spacious dining room with a
    mahogany bar on the right, floor-to-ceiling windows at the back, kitchen
    access and framed paintings on the left, and entrance/maitre'd at the front.
    The center contains rows of square tables and chairs.

    Layout (origin at floor center):
      - North wall (back): floor-to-ceiling windows.
      - East wall (right): mahogany bar, with a bartender alley and back-bar wine shelves.
      - West wall (left): framed oil paintings and door to kitchen.
      - South wall (front): entrance door and maitre'd stand.
      - Center: 2 rows of 3 square tables with chairs.

    Action zones:
      maitred_zone          - at the entrance stand
      kitchen_door_zone     - near the kitchen door on the west wall
      bartender_zone        - behind the bar
      bar_stool_1_zone      - at the bar
      table_seat_N_zone     - sitting at a center table facing south
      table_seat_S_zone     - sitting at a center table facing north
    """
    with AssetCollection("restaurant_main") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 10.0
        D = 8.0
        H = 3.5
        WALL_T = 0.10
        WALL_S = -D / 2     # -4.0
        WALL_N = +D / 2     # +4.0
        WALL_E = +W / 2     # +5.0
        WALL_W = -W / 2     # -5.0

        # === MATERIALS ===
        MAT_FLOOR         = "CARPET_RESTAURANT"
        MAT_WALL          = "WALL_PAINT_WARM_CHARCOAL"
        MAT_CEILING       = "WALL_PAINT_OFF_WHITE"        # keep ceiling lighter
        MAT_BAR_BODY      = "WOOD_MAHOGANY"               # rich mahogany bar body
        MAT_BAR_TOP       = "MARBLE_BAR_TOP"              # polished marble counter
        MAT_BACKBAR       = "WOOD_MAHOGANY"               # rich backbar shelving
        MAT_TABLE         = "WOOD_CHERRY"                 # warm reddish-brown tables
        MAT_CHAIR_FRAME   = "WOOD_WALNUT"                 # darker walnut chair frames
        MAT_CHAIR_SEAT    = "LEATHER_DARK_BROWN"          # upholstered leather seats
        MAT_PAINTING      = "WOOD_DARK"
        MAT_WINDOW_FRAME  = "STEEL_GREY_DARK"
        MAT_PLATE         = "CERAMIC_WHITE"
        MAT_CUTLERY       = "STEEL_CUTLERY"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL: ENTRANCE AND MAITRE'D (front) ===
        # Entrance door centered at x=0
        DOOR_W, DOOR_H = 1.6, 2.2
        d_half = DOOR_W / 2
        _wall_box("wall_S_W", (WALL_E - d_half, WALL_T, H), (-d_half - (WALL_E - d_half)/2, WALL_S - WALL_T / 2, H / 2), material=MAT_WALL, wall_id="south", wall_normal=(0, 1, 0))
        _wall_box("wall_S_E", (WALL_E - d_half, WALL_T, H), (d_half + (WALL_E - d_half)/2, WALL_S - WALL_T / 2, H / 2), material=MAT_WALL, wall_id="south", wall_normal=(0, 1, 0))
        s_lintel_h = H - DOOR_H
        _wall_box("wall_S_door_lintel", (DOOR_W, WALL_T, s_lintel_h), (0, WALL_S - WALL_T / 2, DOOR_H + s_lintel_h / 2), material=MAT_WALL, wall_id="south", wall_normal=(0, 1, 0))
        
        # Double doors at entrance
        _interior_door_closed("entrance_door_L", location=(-DOOR_W/4, WALL_S, DOOR_H/2), size_wh=(DOOR_W/2, DOOR_H), facing_deg=0, mat_door="GLASS_CLEAR", mat_trim=MAT_WINDOW_FRAME, mat_knob="METAL_BRUSHED_STEEL", knob_side='R')
        _interior_door_closed("entrance_door_R", location=(DOOR_W/4, WALL_S, DOOR_H/2), size_wh=(DOOR_W/2, DOOR_H), facing_deg=0, mat_door="GLASS_CLEAR", mat_trim=MAT_WINDOW_FRAME, mat_knob="METAL_BRUSHED_STEEL", knob_side='L')
        
        # Maitre'd stand (placed near the entrance, away from tables)
        STAND_X, STAND_Y = 2.0, WALL_S + 0.8
        box("maitred_stand", (0.6, 0.5, 1.1), (STAND_X, STAND_Y, 1.1/2), material=MAT_BAR_BODY)

        # === NORTH WALL: FLOOR-TO-CEILING WINDOWS WITH MULLIONS (back) ===
        # Three tall window panels separated by vertical mullions and a
        # horizontal transom bar, giving the window wall a realistic
        # multi-pane look instead of a single poster-like sheet.
        WIN_SILL_H    = 0.20     # sill height from floor
        WIN_TOP_H     = H - 0.20 # top of window opening
        WIN_TOTAL_H   = WIN_TOP_H - WIN_SILL_H
        TRANSOM_Z     = 2.20     # horizontal transom bar height
        MULLION_T     = 0.08     # mullion thickness (X width)
        MULLION_D     = 0.06     # mullion depth (Y)
        N_PANES       = 3
        # Usable window width (between the wall pilasters)
        WIN_AVAIL_W   = W - 1.0  # 9.0m total
        PANE_W        = (WIN_AVAIL_W - (N_PANES - 1) * MULLION_T) / N_PANES

        # Wall pilasters (left and right of window opening)
        _wall_box("wall_N_W", (0.5, WALL_T, H), (-W/2 + 0.25, WALL_N + WALL_T/2, H/2), material=MAT_WALL, wall_id="north", wall_normal=(0, -1, 0))
        _wall_box("wall_N_E", (0.5, WALL_T, H), (W/2 - 0.25, WALL_N + WALL_T/2, H/2), material=MAT_WALL, wall_id="north", wall_normal=(0, -1, 0))

        # Sill wall below windows
        _wall_box("wall_N_sill", (WIN_AVAIL_W, WALL_T, WIN_SILL_H), (0, WALL_N + WALL_T/2, WIN_SILL_H / 2), material=MAT_WALL, wall_id="north", wall_normal=(0, -1, 0))

        # Lintel wall above windows
        lintel_h = H - WIN_TOP_H
        _wall_box("wall_N_lintel", (WIN_AVAIL_W, WALL_T, lintel_h), (0, WALL_N + WALL_T/2, WIN_TOP_H + lintel_h / 2), material=MAT_WALL, wall_id="north", wall_normal=(0, -1, 0))

        # Window sill ledge (projecting inward for visual weight)
        box("window_sill_N", (WIN_AVAIL_W + 0.10, 0.12, 0.04),
            (0, WALL_N - 0.02, WIN_SILL_H), material=MAT_WINDOW_FRAME)

        # Single continuous backplane behind the entire window opening
        # so the skyline texture maps as one panorama, not tiled per pane.
        box("window_backplane_N", (WIN_AVAIL_W, 0.015, WIN_TOTAL_H),
            (0, WALL_N + WALL_T - 0.01, WIN_SILL_H + WIN_TOTAL_H / 2),
            material="EMISSIVE_DAYLIGHT_SKY")

        # Individual glass panes per section (mullions & transom divide visually)
        pane_start_x = -WIN_AVAIL_W / 2 + PANE_W / 2
        for p in range(N_PANES):
            px = pane_start_x + p * (PANE_W + MULLION_T)

            # Lower pane (sill to transom)
            lower_h = TRANSOM_Z - WIN_SILL_H
            lower_z = WIN_SILL_H + lower_h / 2
            box(f"window_pane_N_{p}_lower", (PANE_W, 0.015, lower_h),
                (px, WALL_N - 0.04, lower_z), material="GLASS_CLEAR")

            # Upper pane (transom to top)
            upper_h = WIN_TOP_H - TRANSOM_Z
            upper_z = TRANSOM_Z + upper_h / 2
            box(f"window_pane_N_{p}_upper", (PANE_W, 0.015, upper_h),
                (px, WALL_N - 0.04, upper_z), material="GLASS_CLEAR")

        # Vertical mullions between panes
        for m in range(N_PANES - 1):
            mx = -WIN_AVAIL_W / 2 + (m + 1) * PANE_W + m * MULLION_T + MULLION_T / 2
            box(f"window_mullion_V_{m}", (MULLION_T, MULLION_D, WIN_TOTAL_H),
                (mx, WALL_N - MULLION_D / 2, WIN_SILL_H + WIN_TOTAL_H / 2),
                material=MAT_WINDOW_FRAME)

        # Horizontal transom bar across entire window width
        box("window_transom_H", (WIN_AVAIL_W, MULLION_D, MULLION_T),
            (0, WALL_N - MULLION_D / 2, TRANSOM_Z),
            material=MAT_WINDOW_FRAME)

        # === EAST WALL: MAHOGANY BAR (right) ===
        _wall_box("wall_E", (WALL_T, D, H), (WALL_E + WALL_T / 2, 0, H / 2), material=MAT_WALL, wall_id="east", wall_normal=(-1, 0, 0))
        
        BAR_W = 1.0
        BAR_L = 6.0
        BAR_H = 1.1
        BAR_TOP_T = 0.05     # marble top thickness
        BARTENDER_ALLEY_W = 0.8
        BACKBAR_W = 0.4
        # Bar counter is shifted inwards to allow for bartender alley and back-bar
        BAR_X = WALL_E - BACKBAR_W - BARTENDER_ALLEY_W - BAR_W / 2

        # Bar body (mahogany wood)
        box("bar_counter_body", (BAR_W, BAR_L, BAR_H - BAR_TOP_T),
            (BAR_X, 0, (BAR_H - BAR_TOP_T) / 2), material=MAT_BAR_BODY)
        # Bar top surface (polished marble)
        box("bar_counter_top", (BAR_W + 0.06, BAR_L + 0.04, BAR_TOP_T),
            (BAR_X, 0, BAR_H - BAR_TOP_T / 2), material=MAT_BAR_TOP)

        # Bar foot rail (brass-colored rail along the base, customer side)
        cylinder("bar_foot_rail", 0.025, BAR_L - 0.4,
                 (BAR_X - BAR_W / 2 - 0.08, 0, 0.15),
                 rotation=(90, 0, 0),
                 material="METAL_BRUSHED_STEEL")

        # Bar mat (rubber strip behind the counter, bartender side)
        box("bar_mat", (0.50, BAR_L - 0.5, 0.015),
            (BAR_X + BAR_W / 2 + 0.30, 0, 0.008),
            material="RUBBER_BLACK")
        
        # Bar stools
        for i, y in enumerate([-2.0, -1.0, 0.0, 1.0, 2.0]):
            stool_x = BAR_X - BAR_W/2 - 0.3
            cylinder(f"bar_stool_base_{i}", 0.05, 0.75, (stool_x, y, 0.75/2), material="STEEL_GREY_DARK")
            cylinder(f"bar_stool_seat_{i}", 0.2, 0.05, (stool_x, y, 0.75), material=MAT_CHAIR_SEAT)

        # Back-bar shelves on East Wall
        BACKBAR_X = WALL_E - BACKBAR_W / 2
        box("backbar_base", (BACKBAR_W, BAR_L, 0.9), (BACKBAR_X, 0, 0.45), material=MAT_BACKBAR)

        # Shelves above with bottles
        for i, z in enumerate([1.5, 2.0, 2.5]):
            box(f"backbar_shelf_{i}", (BACKBAR_W, BAR_L, 0.05), (BACKBAR_X, 0, z), material=MAT_BACKBAR)

        # --- Dense bottle population on backbar shelves ---
        # Bottle materials cycle to create visual variety.
        _BOTTLE_MATS = ["BOTTLE_DARK_GREEN", "BOTTLE_AMBER", "BOTTLE_FROSTED"]
        # Different bottle proportions per shelf row for variety
        _SHELF_BOTTLE_SPECS = [
            # (body_r, body_h, neck_r, neck_h, shoulder_h)
            (0.035, 0.18, 0.013, 0.08, 0.03),   # shelf 0: standard wine
            (0.030, 0.15, 0.012, 0.10, 0.03),   # shelf 1: tall spirits
            (0.032, 0.16, 0.014, 0.06, 0.02),   # shelf 2: squat liqueurs
        ]
        for shelf_i, shelf_z in enumerate([1.5, 2.0, 2.5]):
            body_r, body_h, neck_r, neck_h, shoulder_h = _SHELF_BOTTLE_SPECS[shelf_i]
            # Pack bottles at ~12cm spacing across the 6m bar length
            # Leave small margins at the ends
            bottle_spacing = 0.12
            n_bottles = int((BAR_L - 0.4) / bottle_spacing)
            y_start = -(BAR_L - 0.4) / 2
            for b_j in range(n_bottles):
                by = y_start + b_j * bottle_spacing
                # Vary X slightly for depth so they don't look grid-perfect
                bx_offset = 0.02 * (1 if (b_j % 3 == 1) else (-1 if b_j % 3 == 2 else 0))
                bx = BACKBAR_X + bx_offset
                bz_base = shelf_z + 0.025  # just above shelf surface
                mat = _BOTTLE_MATS[(shelf_i + b_j) % len(_BOTTLE_MATS)]
                bname = f"bottle_{shelf_i}_{b_j}"
                # Body (wide lower part)
                cylinder(f"{bname}_body", body_r, body_h,
                         (bx, by, bz_base + body_h / 2),
                         segments=12, smooth=True, material=mat)
                # Shoulder taper (cone from body radius to neck radius)
                cone(f"{bname}_shoulder", body_r, neck_r, shoulder_h,
                     (bx, by, bz_base + body_h + shoulder_h / 2),
                     segments=12, smooth=True, material=mat)
                # Neck (narrow upper part)
                cylinder(f"{bname}_neck", neck_r, neck_h,
                         (bx, by, bz_base + body_h + shoulder_h + neck_h / 2),
                         segments=12, smooth=True, material=mat)

        # Hanging glass rack under the lowest backbar shelf
        # (inverted shelf with stemware silhouettes)
        rack_z = 1.5 - 0.08  # just under shelf_0
        box("glass_rack", (0.30, BAR_L - 1.0, 0.03),
            (BACKBAR_X, 0, rack_z), material=MAT_BACKBAR)
        for j, y in enumerate([-2.0, -1.2, -0.4, 0.4, 1.2, 2.0]):
            # Wine glass silhouettes (inverted thin cylinders, frosted material)
            cylinder(f"stemglass_{j}", 0.03, 0.18,
                     (BACKBAR_X, y, rack_z - 0.10),
                     material="BOTTLE_FROSTED")

        # Glasses and bottles on the bar counter top
        for j, y in enumerate([-1.5, 0.5, 2.0]):
            cylinder(f"bar_glass_{j}", 0.035, 0.10,
                     (BAR_X - 0.15, y, BAR_H + 0.05),
                     material="BOTTLE_FROSTED")
        for j, y in enumerate([-0.5, 1.5]):
            # Use opaque bottle material for bar-top bottles too
            cylinder(f"bar_bottle_{j}", 0.04, 0.28,
                     (BAR_X + 0.15, y, BAR_H + 0.14),
                     material="BOTTLE_AMBER")

        # POS terminal at end of bar
        box("bar_pos_terminal", (0.25, 0.20, 0.30),
            (BAR_X + 0.20, -2.5, BAR_H + 0.15),
            material="PLASTIC_BLACK")

        # === WEST WALL: OIL PAINTINGS AND KITCHEN DOOR (left) ===
        KITCHEN_DOOR_W, KITCHEN_DOOR_H = 1.0, 2.1
        KITCHEN_DOOR_Y = 1.5
        k_d_half = KITCHEN_DOOR_W / 2
        
        _wall_box("wall_W_S", (WALL_T, (WALL_N - KITCHEN_DOOR_Y) - k_d_half, H), (WALL_W - WALL_T/2, KITCHEN_DOOR_Y + k_d_half + ((WALL_N - KITCHEN_DOOR_Y) - k_d_half)/2, H/2), material=MAT_WALL, wall_id="west", wall_normal=(1, 0, 0))
        _wall_box("wall_W_N", (WALL_T, KITCHEN_DOOR_Y - WALL_S - k_d_half, H), (WALL_W - WALL_T/2, WALL_S + (KITCHEN_DOOR_Y - WALL_S - k_d_half)/2, H/2), material=MAT_WALL, wall_id="west", wall_normal=(1, 0, 0))
        w_lintel_h = H - KITCHEN_DOOR_H
        _wall_box("wall_W_door_lintel", (WALL_T, KITCHEN_DOOR_W, w_lintel_h), (WALL_W - WALL_T/2, KITCHEN_DOOR_Y, KITCHEN_DOOR_H + w_lintel_h/2), material=MAT_WALL, wall_id="west", wall_normal=(1, 0, 0))
        
        _interior_door_closed("kitchen_door", location=(WALL_W, KITCHEN_DOOR_Y, KITCHEN_DOOR_H/2), size_wh=(KITCHEN_DOOR_W, KITCHEN_DOOR_H), facing_deg=270, mat_door=MAT_BAR_BODY, mat_trim=MAT_WINDOW_FRAME, mat_knob="METAL_BRUSHED_STEEL", knob_side='R')
        
        # Framed oil paintings
        for i, y in enumerate([-2.5, -0.5]):
            box(f"painting_{i}", (0.05, 1.2, 0.8), (WALL_W + 0.025, y, 1.8), material=MAT_PAINTING)

        # === CENTER: ROWS OF SQUARE TABLES WITH CHAIRS AND PLACE SETTINGS ===
        TABLE_W = 0.9
        TABLE_H = 0.75
        for r, x in enumerate([-2.0, 0.5]):  # 2 columns of tables
            for c, y in enumerate([-2.0, 0.0, 2.0]):  # 3 rows of tables
                t_name = f"table_{r}_{c}"
                box(f"{t_name}_top", (TABLE_W, TABLE_W, 0.04), (x, y, TABLE_H), material=MAT_TABLE)
                cylinder(f"{t_name}_pedestal", 0.1, TABLE_H, (x, y, TABLE_H/2), material="STEEL_GREY_DARK")
                
                # North and South chairs for each table
                for d, cy in [("N", y + 0.6), ("S", y - 0.6)]:
                    c_name = f"{t_name}_chair_{d}"
                    facing = 180 if d == "N" else 0
                    _dining_chair(
                        c_name,
                        seat_center_xy=(x, cy),
                        facing_deg=facing,
                        mat_frame=MAT_CHAIR_FRAME,
                        mat_seat=MAT_CHAIR_SEAT,
                        seat_size_xy=(0.4, 0.4),
                        seat_height=0.45,
                        back_height=0.40
                    )

                    # Place setting at each chair position (on the table surface)
                    # Table top box is 0.04 tall centered at TABLE_H, so the
                    # top surface is at TABLE_H + 0.02.
                    plate_y = y + (0.25 if d == "N" else -0.25)
                    table_surface_z = TABLE_H + 0.02
                    plate_z = table_surface_z + 0.0075  # half plate height
                    ps_name = f"{t_name}_setting_{d}"
                    # Plate
                    cylinder(f"{ps_name}_plate", 0.12, 0.015,
                             (x, plate_y, plate_z), material=MAT_PLATE)
                    # Fork (left of plate)
                    box(f"{ps_name}_fork", (0.015, 0.16, 0.005),
                        (x - 0.16, plate_y, table_surface_z + 0.0025),
                        material=MAT_CUTLERY)
                    # Knife (right of plate)
                    box(f"{ps_name}_knife", (0.015, 0.16, 0.005),
                        (x + 0.16, plate_y, table_surface_z + 0.0025),
                        material=MAT_CUTLERY)

        # === LIGHTING ===
        _ceiling_fluorescent("light_center", location_xy=(0, 0), ceiling_z=H, size_xy=(1.2, 0.3), light_energy=150, light_color=(1.0, 0.95, 0.85))
        for cx in [-2.5, 2.5]:
            for cy in [-2.0, 2.0]:
                point_light(f"ambient_light_{cx}_{cy}", energy=80, color=(1.0, 0.9, 0.8), location=(cx, cy, H - 0.5))

        # === ACTION ZONES ===
        action_zone(ac, "maitred_zone", (STAND_X, STAND_Y - 0.5, 0), facing_deg=0, archetype_tags=["single_standing", "greeting_guest", "reading_menu"], valid_yaw_arc=[0, 360], footprint_radius=0.3)
        action_zone(ac, "kitchen_door_zone", (WALL_W + 0.8, KITCHEN_DOOR_Y, 0), facing_deg=270, archetype_tags=["single_entry", "doorway_threshold", "carrying_tray"], valid_yaw_arc=[0, 360], footprint_radius=0.4)
        action_zone(ac, "bartender_zone", (WALL_E - BACKBAR_W - BARTENDER_ALLEY_W/2, 0.0, 0), facing_deg=270, archetype_tags=["single_standing", "the_bartender_confidant_lean", "cleaning_glass"], valid_yaw_arc=[0, 360], footprint_radius=0.3)
        action_zone(ac, "bar_stool_1_zone", (BAR_X - BAR_W/2 - 0.3, 0.0, 0.75), facing_deg=90, archetype_tags=["single_close", "seated_at_bar", "the_bourbon_alone_pose"], valid_yaw_arc=[0, 360], footprint_radius=0.3)
        action_zone(ac, "table_seat_N_zone", (0.5, 0.0 + 0.6, 0.45), facing_deg=180, archetype_tags=["single_close", "two_shot_seated", "dining_conversation"], valid_yaw_arc=[0, 360], footprint_radius=0.3)
        action_zone(ac, "table_seat_S_zone", (0.5, 0.0 - 0.6, 0.45), facing_deg=0, archetype_tags=["single_close", "two_shot_seated", "dining_conversation"], valid_yaw_arc=[0, 360], footprint_radius=0.3)

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("maitred_stand_top", (STAND_X, STAND_Y, 1.1))
        ac.snap("bar_top_C", (BAR_X, 0, BAR_H))
        ac.snap("table_0_0_C", (-2.0, -2.0, TABLE_H))
        ac.snap("table_1_1_C", (0.5, 0.0, TABLE_H))

        # === BACKGROUND ANCHOR CAMERAS ===
        # Camera positions for generating wall reference images.
        # Convention: anchor_cam_<view> = camera position,
        #             anchor_target_<view> = look-at target.
        # Camera stands near the opposite wall, looks at the named wall.
        # Discovered by render_bg_anchors.py via the "anchor_cam_" prefix.
        ac.snap("anchor_cam_establishing", (0, -D/2 + 1.5, 1.6))
        ac.snap("anchor_target_establishing", (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -D/2 + 1.5, 1.5))
        ac.snap("anchor_target_wall_north", (0, D/2, 1.5))

        ac.snap("anchor_cam_wall_south", (0, D/2 - 1.5, 1.5))
        ac.snap("anchor_target_wall_south", (0, -D/2, 1.5))

        ac.snap("anchor_cam_wall_east", (-W/2 + 1.5, 0, 1.5))
        ac.snap("anchor_target_wall_east", (W/2, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (W/2 - 1.5, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-W/2, 0, 1.5))
