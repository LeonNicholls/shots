"""
standing_sets/house_kitchen.py
==============================
Standing set builder for house_kitchen.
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


@register_set("house_kitchen")
def build_house_kitchen():
    """Suburban middle-class kitchen with central island — 5.5m × 4.5m
    × 2.7m. Designed for the two canonical micro-drama kitchen beats:
    meal-prep (working at island prep side, sink, or stove) and
    late-night confrontation (two characters separated by the island
    as a physical/emotional barrier).

    Layout (origin at floor center):
      - North wall: continuous L-counter run with sink (centered, with
        window above for backlight), stove east of sink, fridge against
        the east wall.
      - Island: 2.4m × 1.0m base centered slightly south of room center.
        Counter top has a 0.30m overhang on the south side for bar-stool
        seating.
      - South wall: doorway near the east corner (x=+1.5) so anyone
        entering sees the island broadside, with sink/stove visible
        in the back.
      - Window above sink (north wall) — afternoon light source, also
        creates "silhouette at sink" beats with character backlit.
      - 2 warm pendants over island + 4 cool recessed cans + range hood
        downlight = layered three-source kitchen lighting.

    Action zones:
      island_prep_side    — north side of island, working at counter
      island_seating_side — south side at bar stools
      sink_zone           — at the kitchen sink (working, looking out)
      stove_zone          — at the cooktop (cooking, back to camera)
      fridge_zone         — at the fridge
      doorway_zone        — south wall doorway

    Prop attachment snaps:
      island_top_W/C/E    — surfaces along the island top
      counter_top_W/E     — north wall counter surfaces
      stove_burner        — pot/pan position on cooktop
      sink_basin          — items in the sink (mug, vegetables)
      fridge_top          — items on top of the fridge (cookbooks)
    """
    with AssetCollection("house_kitchen") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 5.5
        D = 4.5
        H = 2.7
        WALL_T = 0.10
        WALL_S = -D / 2
        WALL_N = +D / 2
        WALL_E = +W / 2
        WALL_W = -W / 2

        # Counter geometry (against north wall)
        COUNTER_H        = 0.92
        COUNTER_DEPTH    = 0.62
        COUNTER_TOP_T    = 0.04
        COUNTER_FRONT_Y  = WALL_N - COUNTER_DEPTH  # 1.63
        COUNTER_TOP_Z    = COUNTER_H + COUNTER_TOP_T / 2

        # === MATERIALS ===
        MAT_FLOOR        = "LINOLEUM_PALE"
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_TRIM         = "WOOD_DARK"
        MAT_COUNTER_TOP  = "STONE_COUNTER_LIGHT"
        MAT_CABINET      = "WOOD_DARK"
        MAT_SINK_BASIN   = "METAL_BRUSHED_STEEL"
        MAT_FAUCET       = "METAL_BRUSHED_STEEL"
        MAT_STOVE_BODY   = "METAL_BRUSHED_STEEL"
        MAT_COOKTOP      = "PLASTIC_BLACK"
        MAT_FRIDGE       = "METAL_BRUSHED_STEEL"
        MAT_HOOD         = "METAL_BRUSHED_STEEL"
        MAT_PENDANT_BODY = "PLASTIC_BLACK"
        MAT_PENDANT_SHADE = "EMISSIVE_WARM_PRACTICAL"
        MAT_CAN_HOUSING  = "PLASTIC_BLACK"
        MAT_CAN_EMIT     = "EMISSIVE_FLUORESCENT"
        MAT_STOOL_SEAT   = "WOOD_DARK"
        MAT_STOOL_LEGS   = "STEEL_GREY_DARK"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL (with doorway near east corner) ===
        door_y_center  = WALL_S       # door is on south wall
        door_x_center  = +1.5         # near east corner
        door_half_w    = 0.45
        door_head      = 2.10
        sw_y = WALL_S - WALL_T / 2

        # Wall segments west and east of doorway
        sw_seg_xs = [
            (WALL_W, door_x_center - door_half_w),
            (door_x_center + door_half_w, WALL_E),
        ]
        for i, (x0, x1) in enumerate(sw_seg_xs):
            seg_w = x1 - x0
            if seg_w <= 0.001:
                continue
            _wall_box(f"wall_S_seg_{i}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, sw_y, H / 2),
                      material=MAT_WALL,
                      wall_id="south", wall_normal=(0, +1, 0))
        # Lintel above doorway
        above_h = H - door_head
        _wall_box("wall_S_above_door", (2 * door_half_w, WALL_T, above_h),
                  (door_x_center, sw_y, door_head + above_h / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))
        # Doorway trim
        trim_t = 0.03
        box("doorway_S_trim_W",
            (trim_t, 0.04, door_head + trim_t),
            (door_x_center - door_half_w - trim_t / 2, WALL_S + 0.02,
             (door_head + trim_t) / 2),
            material=MAT_TRIM)
        box("doorway_S_trim_E",
            (trim_t, 0.04, door_head + trim_t),
            (door_x_center + door_half_w + trim_t / 2, WALL_S + 0.02,
             (door_head + trim_t) / 2),
            material=MAT_TRIM)
        box("doorway_S_trim_top",
            (2 * door_half_w + 2 * trim_t, 0.04, trim_t),
            (door_x_center, WALL_S + 0.02, door_head + trim_t / 2),
            material=MAT_TRIM)

        # === NORTH WALL (with window above sink) ===
        win_x_center = -0.5    # centered above sink area
        win_half_w   = 0.75    # 1.5m wide (slightly wider than sink)
        win_sill     = 1.05    # just above counter top + faucet clearance
        win_head     = 2.25
        nw_y = WALL_N + WALL_T / 2

        # Wall segments left/right of window, full height
        nw_seg_xs = [
            (WALL_W, win_x_center - win_half_w),
            (win_x_center + win_half_w, WALL_E),
        ]
        for i, (x0, x1) in enumerate(nw_seg_xs):
            seg_w = x1 - x0
            if seg_w <= 0.001:
                continue
            _wall_box(f"wall_N_seg_{i}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, nw_y, H / 2),
                      material=MAT_WALL,
                      wall_id="north", wall_normal=(0, -1, 0))
        # Sill panel below window
        _wall_box("wall_N_below_win", (2 * win_half_w, WALL_T, win_sill),
                  (win_x_center, nw_y, win_sill / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))
        # Lintel above window
        above_h = H - win_head
        _wall_box("wall_N_above_win", (2 * win_half_w, WALL_T, above_h),
                  (win_x_center, nw_y, win_head + above_h / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))
        # Window trim (interior face)
        win_h_total = win_head - win_sill
        win_z = (win_sill + win_head) / 2
        box("window_N_trim_top", (2 * win_half_w + 0.06, 0.04, trim_t),
            (win_x_center, WALL_N - 0.02, win_head + trim_t / 2),
            material=MAT_TRIM)
        box("window_N_trim_bot", (2 * win_half_w + 0.06, 0.04, trim_t),
            (win_x_center, WALL_N - 0.02, win_sill - trim_t / 2),
            material=MAT_TRIM)
        box("window_N_trim_W", (trim_t, 0.04, win_h_total + 2 * trim_t),
            (win_x_center - win_half_w - trim_t / 2, WALL_N - 0.02, win_z),
            material=MAT_TRIM)
        box("window_N_trim_E", (trim_t, 0.04, win_h_total + 2 * trim_t),
            (win_x_center + win_half_w + trim_t / 2, WALL_N - 0.02, win_z),
            material=MAT_TRIM)
        # Bright sky backdrop beyond the window
        backdrop_y = WALL_N + WALL_T + 0.5
        box("window_N_backdrop",
            (2 * win_half_w + 1.0, 0.02, win_h_total + 1.0),
            (win_x_center, backdrop_y, win_z),
            material="EMISSIVE_DAYLIGHT_SKY")

        # === EAST WALL (full, no openings) ===
        _wall_box("wall_E", (WALL_T, D, H),
                  (WALL_E + WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))

        # === WEST WALL (full, no openings) ===
        _wall_box("wall_W", (WALL_T, D, H),
                  (WALL_W - WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))

        # === NORTH WALL COUNTER RUN ===
        # Position constants for counter elements
        sink_x_center  = -0.5
        sink_w         = 1.0     # opening width along X
        sink_d         = 0.50    # opening depth along Y
        sink_depth     = 0.22    # how deep the basin recesses

        stove_x_center = +0.6
        stove_w        = 0.80    # standard 30-inch range
        stove_d        = 0.62    # matches counter depth

        fridge_x_start = +1.90
        fridge_x_end   = WALL_E
        fridge_d       = 0.70    # standard freestanding fridge depth
        fridge_h       = 1.85
        fridge_y_back  = WALL_N
        fridge_y_front = fridge_y_back - fridge_d

        # Counter top sections — split around sink (cutout) and stove
        # (replaced by stove body) and ending at fridge.
        counter_y_center = (COUNTER_FRONT_Y + WALL_N) / 2

        # Section 1: west wall to sink left edge
        sec1_x_start = WALL_W
        sec1_x_end   = sink_x_center - sink_w / 2  # -1.0
        sec1_w       = sec1_x_end - sec1_x_start   # 1.75
        sec1_x_c     = (sec1_x_start + sec1_x_end) / 2

        # Cabinet body
        box("counter_body_W", (sec1_w, COUNTER_DEPTH, COUNTER_H),
            (sec1_x_c, counter_y_center, COUNTER_H / 2),
            material=MAT_CABINET)
        # Counter top
        box("counter_top_W", (sec1_w, COUNTER_DEPTH, COUNTER_TOP_T),
            (sec1_x_c, counter_y_center, COUNTER_TOP_Z),
            material=MAT_COUNTER_TOP)

        # Sink area: cabinet body present, no counter top here
        # (replaced by sink basin opening)
        box("counter_body_sink", (sink_w, COUNTER_DEPTH, COUNTER_H),
            (sink_x_center, counter_y_center, COUNTER_H / 2),
            material=MAT_CABINET)
        # Counter rim around sink (north strip + south strip — leaves
        # a hole for the basin in the center of the counter)
        rim_d_S = (COUNTER_FRONT_Y + sink_d) - COUNTER_FRONT_Y  # naive
        # Actually simpler: build the counter top with two strips,
        # one forward of the sink, one behind.
        sink_y_center = COUNTER_FRONT_Y + 0.10 + sink_d / 2  # 5cm + half basin
        sink_y_front  = sink_y_center - sink_d / 2
        sink_y_back   = sink_y_center + sink_d / 2
        # Strip in front of sink
        front_strip_d = sink_y_front - COUNTER_FRONT_Y
        if front_strip_d > 0.001:
            box("counter_top_sink_S",
                (sink_w, front_strip_d, COUNTER_TOP_T),
                (sink_x_center,
                 (COUNTER_FRONT_Y + sink_y_front) / 2,
                 COUNTER_TOP_Z),
                material=MAT_COUNTER_TOP)
        # Strip behind sink
        back_strip_d = WALL_N - sink_y_back
        if back_strip_d > 0.001:
            box("counter_top_sink_N",
                (sink_w, back_strip_d, COUNTER_TOP_T),
                (sink_x_center,
                 (sink_y_back + WALL_N) / 2,
                 COUNTER_TOP_Z),
                material=MAT_COUNTER_TOP)
        # Sink basin (recessed into the cabinet)
        _kitchen_sink_basin(
            "sink_basin",
            location_xy=(sink_x_center, sink_y_center),
            size_xy=(sink_w * 0.92, sink_d),  # slightly inset from rim
            depth=sink_depth,
            top_z=COUNTER_H,
            material=MAT_SINK_BASIN,
        )
        # Faucet — vertical body at the back, spout extending forward
        faucet_y = sink_y_back + 0.05
        cylinder("sink_faucet_body", 0.018, 0.30,
                 (sink_x_center, faucet_y, COUNTER_H + 0.04 + 0.15),
                 segments=8, material=MAT_FAUCET)
        # Spout: horizontal cylinder pointing forward (-Y)
        cylinder("sink_faucet_spout", 0.015, 0.18,
                 (sink_x_center, faucet_y - 0.09, COUNTER_H + 0.32),
                 segments=8, rotation=(90, 0, 0),
                 material=MAT_FAUCET)

        # Section 2: between sink and stove
        sec2_x_start = sink_x_center + sink_w / 2  # 0.0
        sec2_x_end   = stove_x_center - stove_w / 2  # 0.20
        sec2_w       = sec2_x_end - sec2_x_start   # 0.20
        sec2_x_c     = (sec2_x_start + sec2_x_end) / 2
        if sec2_w > 0.05:
            box("counter_body_M", (sec2_w, COUNTER_DEPTH, COUNTER_H),
                (sec2_x_c, counter_y_center, COUNTER_H / 2),
                material=MAT_CABINET)
            box("counter_top_M", (sec2_w, COUNTER_DEPTH, COUNTER_TOP_T),
                (sec2_x_c, counter_y_center, COUNTER_TOP_Z),
                material=MAT_COUNTER_TOP)

        # === STOVE (freestanding range) ===
        # Body — full height from floor to counter top, width = stove_w
        stove_body_h = COUNTER_H + COUNTER_TOP_T  # match counter top z
        box("stove_body", (stove_w, stove_d, stove_body_h),
            (stove_x_center, counter_y_center, stove_body_h / 2),
            material=MAT_STOVE_BODY)
        # Cooktop — black glass surface on top
        cooktop_t = 0.02
        box("stove_cooktop", (stove_w, stove_d - 0.04, cooktop_t),
            (stove_x_center, counter_y_center,
             stove_body_h + cooktop_t / 2),
            material=MAT_COOKTOP)
        # 4 burner circles (2x2 grid on cooktop)
        burner_z = stove_body_h + cooktop_t + 0.005
        for i, (bx, by) in enumerate([
                (-0.18, -0.12), (+0.18, -0.12),
                (-0.18, +0.12), (+0.18, +0.12)]):
            cylinder(f"stove_burner_{i}", 0.07, 0.005,
                     (stove_x_center + bx, counter_y_center + by, burner_z),
                     segments=20,
                     material=MAT_COOKTOP)
        # Oven door — slightly inset from stove front
        oven_door_t = 0.03
        box("stove_oven_door",
            (stove_w - 0.04, oven_door_t, COUNTER_H * 0.72),
            (stove_x_center,
             counter_y_center - stove_d / 2 + oven_door_t / 2,
             COUNTER_H * 0.72 / 2 + 0.05),
            material=MAT_STOVE_BODY)
        # Oven door handle
        cylinder("stove_oven_handle", 0.015, stove_w - 0.16,
                 (stove_x_center,
                  counter_y_center - stove_d / 2 - 0.04,
                  COUNTER_H * 0.72 + 0.02),
                 segments=8, rotation=(0, 90, 0),
                 material=MAT_FAUCET)
        # Control panel — thin strip at the back, above the cooktop
        box("stove_controls",
            (stove_w, 0.05, 0.08),
            (stove_x_center,
             counter_y_center + stove_d / 2 - 0.025,
             stove_body_h + cooktop_t + 0.04),
            material=MAT_STOVE_BODY)

        # Section 3: between stove and fridge
        sec3_x_start = stove_x_center + stove_w / 2  # 1.00
        sec3_x_end   = fridge_x_start                # 1.90
        sec3_w       = sec3_x_end - sec3_x_start    # 0.90
        sec3_x_c     = (sec3_x_start + sec3_x_end) / 2
        box("counter_body_E", (sec3_w, COUNTER_DEPTH, COUNTER_H),
            (sec3_x_c, counter_y_center, COUNTER_H / 2),
            material=MAT_CABINET)
        box("counter_top_E", (sec3_w, COUNTER_DEPTH, COUNTER_TOP_T),
            (sec3_x_c, counter_y_center, COUNTER_TOP_Z),
            material=MAT_COUNTER_TOP)

        # === FRIDGE (freestanding tall appliance) ===
        fridge_w     = fridge_x_end - fridge_x_start  # 0.85
        fridge_x_c   = (fridge_x_start + fridge_x_end) / 2
        fridge_y_c   = (fridge_y_back + fridge_y_front) / 2
        # Body
        box("fridge_body", (fridge_w, fridge_d, fridge_h),
            (fridge_x_c, fridge_y_c, fridge_h / 2),
            material=MAT_FRIDGE)
        # Two doors (top freezer + bottom fridge — split at 1/3 from top)
        door_t = 0.03
        door_y = fridge_y_front - door_t / 2
        # Upper (freezer) door
        upper_door_h = fridge_h * 0.30
        box("fridge_door_upper",
            (fridge_w - 0.04, door_t, upper_door_h - 0.02),
            (fridge_x_c, door_y,
             fridge_h - upper_door_h / 2),
            material=MAT_FRIDGE)
        # Lower (fridge) door
        lower_door_h = fridge_h * 0.68
        box("fridge_door_lower",
            (fridge_w - 0.04, door_t, lower_door_h - 0.02),
            (fridge_x_c, door_y, lower_door_h / 2 + 0.02),
            material=MAT_FRIDGE)
        # Door handles — vertical bars on the right side of each door
        handle_x = fridge_x_c + fridge_w / 2 - 0.10
        cylinder("fridge_handle_upper", 0.015, upper_door_h * 0.7,
                 (handle_x, door_y - 0.04,
                  fridge_h - upper_door_h / 2),
                 segments=8, material=MAT_FAUCET)
        cylinder("fridge_handle_lower", 0.015, lower_door_h * 0.6,
                 (handle_x, door_y - 0.04, lower_door_h / 2 + 0.02),
                 segments=8, material=MAT_FAUCET)

        # === UPPER CABINETS (west of sink only) ===
        # Window precludes upper cabinets above sink; stove area has
        # range hood instead; gap between stove and fridge is too
        # narrow for a useful upper cabinet.
        upper_x_start = WALL_W
        upper_x_end   = win_x_center - win_half_w  # -1.25
        upper_w       = upper_x_end - upper_x_start  # 1.50
        upper_x_c     = (upper_x_start + upper_x_end) / 2
        upper_d       = 0.30
        upper_z_bot   = 1.40
        upper_z_top   = 2.30
        upper_h       = upper_z_top - upper_z_bot
        upper_y_c     = WALL_N - upper_d / 2
        box("upper_cabinet_W", (upper_w, upper_d, upper_h),
            (upper_x_c, upper_y_c, (upper_z_bot + upper_z_top) / 2),
            material=MAT_CABINET)

        # === RANGE HOOD (above stove) ===
        hood_w = stove_w
        hood_d = 0.40
        hood_h = 0.40
        hood_z_bot = 1.55  # above cooktop with clearance
        hood_z_top = hood_z_bot + hood_h
        hood_x_c = stove_x_center
        hood_y_c = WALL_N - hood_d / 2
        box("range_hood", (hood_w, hood_d, hood_h),
            (hood_x_c, hood_y_c, (hood_z_bot + hood_z_top) / 2),
            material=MAT_HOOD)
        # Hood vent shaft — narrower box rising from hood top to ceiling
        vent_w = hood_w * 0.4
        vent_d = hood_d * 0.6
        box("range_hood_vent",
            (vent_w, vent_d, H - hood_z_top),
            (hood_x_c, hood_y_c, (hood_z_top + H) / 2),
            material=MAT_HOOD)
        # Hood downlight — bright cool light pointing down at cooktop
        area_light(
            "hood_downlight",
            energy=120, color=(0.96, 0.97, 1.0),
            location=(hood_x_c, hood_y_c, hood_z_bot - 0.02),
            size=(hood_w * 0.7, hood_d * 0.5),
        )

        # === KITCHEN ISLAND ===
        # Cabinet base centered slightly south of room center; counter
        # top extends 0.30m past the cabinet's south face for bar-stool
        # knee clearance.
        island_x_c     = 0.0
        island_base_y  = -0.20  # cabinet base center
        island_base_w  = 2.40
        island_base_d  = 1.00
        island_base_h  = COUNTER_H

        # Cabinet base
        box("island_base", (island_base_w, island_base_d, island_base_h),
            (island_x_c, island_base_y, island_base_h / 2),
            material=MAT_CABINET)

        # Counter top — extends 0.30m past south face for seating
        island_top_overhang_S = 0.30
        island_top_d = island_base_d + island_top_overhang_S
        island_top_y_c = island_base_y - island_top_overhang_S / 2
        box("island_top",
            (island_base_w, island_top_d, COUNTER_TOP_T),
            (island_x_c, island_top_y_c, COUNTER_TOP_Z),
            material=MAT_COUNTER_TOP)

        # Bar stools at south side, tucked under the overhang
        stool_y = island_base_y - island_base_d / 2 - island_top_overhang_S - 0.30
        _bar_stool("stool_W", (-0.45, stool_y, 0),
                   seat_mat=MAT_STOOL_SEAT, legs_mat=MAT_STOOL_LEGS)
        _bar_stool("stool_E", (+0.45, stool_y, 0),
                   seat_mat=MAT_STOOL_SEAT, legs_mat=MAT_STOOL_LEGS)

        # === LIGHTING ===

        # Window backlight — strong directional cool-warm afternoon
        # sun coming through north window, casting onto sink area and
        # extending toward the island. Same shaft approach as living
        # room. Spot is positioned NORTH of the wall (outside) aiming
        # south into the kitchen.
        spot_light(
            "window_shaft_N",
            energy=1500, color=(1.0, 0.92, 0.78),
            location=(win_x_center, WALL_N + 0.5, 1.7),
            target_location=(win_x_center + 0.5, -0.5, 0),
            cone_deg=22.0, blend=0.30,
        )

        # Pendants over the island — 2 warm fixtures hanging at 1.55 m
        # (about 65 cm above the island top, standard pendant drop).
        pendant_drop_z = 1.55
        for i, px in enumerate([-0.60, +0.60]):
            _pendant_light(
                f"pendant_{i}",
                ceiling_xy=(px, island_top_y_c),
                ceiling_z=H,
                drop_to_z=pendant_drop_z,
                base_mat=MAT_PENDANT_BODY,
                shade_mat=MAT_PENDANT_SHADE,
                shade_radius=0.13,
                shade_height=0.18,
            )

        # Recessed ceiling cans — 4 cans in a 2x2 grid covering the
        # main work corridor and walking space. Avoids the island
        # pendant zone (the pendants handle that).
        for i, (cx_, cy_) in enumerate([
                (-1.50, +0.80),  # NW (over west counter zone)
                (+1.50, +0.80),  # NE (over fridge / east counter)
                (-1.50, -1.50),  # SW (toward south wall)
                (+1.50, -1.50),  # SE (over doorway)
        ]):
            _recessed_can(f"can_{i}", (cx_, cy_), ceiling_z=H,
                          housing_mat=MAT_CAN_HOUSING,
                          emissive_mat=MAT_CAN_EMIT)

        # === ACTION ZONES ===

        # Working at the island's prep side (north face). Camera south
        # frames the worker over their counter, with stove/sink/window
        # in the background.
        action_zone(
            ac, "island_prep_side",
            (island_x_c, island_base_y + island_base_d / 2 + 0.20, 0),
            facing_deg=180,    # facing south, toward bar stools
            archetype_tags=[
                "working_at_counter", "face_to_face_OTS_2P",
                "standing_over_seated", "single_close",
            ],
            valid_yaw_arc=[90, 270],
            footprint_radius=0.6,
        )

        # At the bar stools (seated). Camera north frames the seated
        # character with the prep-side counter and beyond.
        action_zone(
            ac, "island_seating_side",
            (island_x_c, stool_y, 0.65),
            facing_deg=0,      # facing north, toward island
            archetype_tags=[
                "face_to_face_OTS_2P", "single_close",
                "listening_seated", "two_shot_seated",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.8,
        )

        # At the sink (working, washing, looking out window). Backlit
        # by the window — strong silhouette potential.
        action_zone(
            ac, "sink_zone",
            (sink_x_center, COUNTER_FRONT_Y - 0.30, 0),
            facing_deg=0,      # facing north (toward sink and window)
            archetype_tags=[
                "working_at_counter", "back_to_camera",
                "single_close", "looking_out", "backlit_silhouette",
            ],
            valid_yaw_arc=[180, 360],
            footprint_radius=0.4,
        )

        # At the stove (cooking). Strong overhead light from range hood
        # makes this a "lit cooktop" beat.
        action_zone(
            ac, "stove_zone",
            (stove_x_center, COUNTER_FRONT_Y - 0.30, 0),
            facing_deg=0,
            archetype_tags=[
                "working_at_counter", "back_to_camera", "single_close",
            ],
            valid_yaw_arc=[180, 360],
            footprint_radius=0.4,
        )

        # At the fridge (opening, getting things). The fridge is
        # against the east wall so the camera arc is more constrained.
        action_zone(
            ac, "fridge_zone",
            (fridge_x_c - 0.20, fridge_y_front - 0.40, 0),
            facing_deg=45,     # facing NE (toward open fridge door)
            archetype_tags=[
                "working_at_appliance", "back_to_camera",
                "single_close",
            ],
            valid_yaw_arc=[-45, 225],
            footprint_radius=0.5,
        )

        # Doorway entry. South wall, near east corner.
        action_zone(
            ac, "doorway_zone",
            (door_x_center, WALL_S + 0.30, 0),
            facing_deg=0,      # facing north, into the kitchen
            archetype_tags=[
                "arrival_close", "entrance_reveal", "single_entry",
                "doorway_threshold",
            ],
            valid_yaw_arc=[270, 90],
            footprint_radius=0.5,
        )

        # at_fridge_zone — alias for fridge_zone
        action_zone(
            ac, "at_fridge_zone",
            (fridge_x_c - 0.20, fridge_y_front - 0.40, 0),
            facing_deg=45,
            archetype_tags=[
                "working_at_appliance", "back_to_camera",
                "single_close",
            ],
            valid_yaw_arc=[-45, 225],
            footprint_radius=0.5,
        )

        # at_stove_zone — alias for stove_zone
        action_zone(
            ac, "at_stove_zone",
            (stove_x_center, COUNTER_FRONT_Y - 0.30, 0),
            facing_deg=0,
            archetype_tags=[
                "working_at_counter", "back_to_camera", "single_close",
            ],
            valid_yaw_arc=[180, 360],
            footprint_radius=0.4,
        )

        # at_sink_zone — alias for sink_zone
        action_zone(
            ac, "at_sink_zone",
            (sink_x_center, COUNTER_FRONT_Y - 0.30, 0),
            facing_deg=0,
            archetype_tags=[
                "working_at_counter", "back_to_camera",
                "single_close", "looking_out", "backlit_silhouette",
            ],
            valid_yaw_arc=[180, 360],
            footprint_radius=0.4,
        )

        # === PROP ATTACHMENT SNAPS ===

        # Island top surfaces (for cutting boards, ingredients, knife
        # blocks, fruit bowls, mugs)
        ac.snap("island_top_W", (-0.80, island_top_y_c, COUNTER_TOP_Z))
        ac.snap("island_top_C", (0.0,   island_top_y_c, COUNTER_TOP_Z))
        ac.snap("island_top_E", (+0.80, island_top_y_c, COUNTER_TOP_Z))

        # North counter surfaces
        ac.snap("counter_top_W_anchor",
                (sec1_x_c, counter_y_center, COUNTER_TOP_Z))
        ac.snap("counter_top_E_anchor",
                (sec3_x_c, counter_y_center, COUNTER_TOP_Z))

        # Stove burner (for spawning a pot/pan)
        ac.snap("stove_burner",
                (stove_x_center, counter_y_center,
                 stove_body_h + cooktop_t))

        # Sink basin (items in the sink — vegetables, dirty mug)
        ac.snap("sink_basin",
                (sink_x_center, sink_y_center,
                 COUNTER_H - sink_depth + 0.02))

        # Fridge top (cookbooks, decorative items)
        ac.snap("fridge_top",
                (fridge_x_c, fridge_y_c, fridge_h + 0.02))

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
