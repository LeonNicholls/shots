"""
standing_sets/restaurant_booth.py
=================================
Standing set builder for restaurant_booth.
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


@register_set("restaurant_booth")
def build_restaurant_booth():
    """Restaurant booth — 4m × 4m × 2.7m. A single high-back upholstered
    booth against the east wall, two parallel benches separated by a
    rectangular table. The west wall has a wide arched opening leading
    to "the rest of the restaurant" (a warm interior backdrop beyond).

    The booth is the focused two-shot location — designed for date
    conversations, family meals, business meetings, and the iconic
    micro-drama beat of one character arriving at a booth where another
    is already seated.

    Layout (origin at floor center):
      - Booth occupies x=0.5 to x=2.0 (east wall), y=-0.85 to y=+0.85.
      - North bench: pivot at (1.25, +0.85), facing south (180°).
      - South bench: pivot at (1.25, -0.85), facing north (0°).
      - Table: centered at (1.25, 0, 0) on the floor, 1.0m × 0.6m × 0.75m.
      - East wall solid (booth's far end); west wall has arched opening.
      - Pendant directly over table for warm key light.
      - Two wall sconces on east wall above table for atmospheric uplight.
      - Two recessed cans in aisle area for warm ambient.

    Action zones:
      booth_seat_N    — sitting on north bench (faces south)
      booth_seat_S    — sitting on south bench (faces north)
      booth_arrival   — at the booth's open (west) end (arrival/exit)

    Prop attachment snaps:
      table_top_N     — north side of table (north-bench-sitter's place)
      table_top_S     — south side of table
      table_top_C     — center of table (shared: candle, breadbasket)
      booth_seat_N_lap — pillow/coat draped over north bench
      booth_seat_S_lap — same on south
    """
    with AssetCollection("restaurant_booth") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 4.0
        D = 4.0
        H = 2.7
        WALL_T = 0.10
        WALL_S = -D / 2
        WALL_N = +D / 2
        WALL_E = +W / 2
        WALL_W = -W / 2

        # Booth
        BOOTH_X_START   = 0.50    # west end of booth (open end)
        BOOTH_X_END     = WALL_E  # east end against east wall
        BOOTH_X_CENTER  = (BOOTH_X_START + BOOTH_X_END) / 2  # 1.25
        BOOTH_LENGTH    = BOOTH_X_END - BOOTH_X_START         # 1.50
        BOOTH_BENCH_Y   = 0.85    # bench-back-exterior y position (±)

        # === MATERIALS ===
        MAT_FLOOR        = "WOOD_DARK"        # restaurant floors lean dark
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_TRIM         = "WOOD_DARK"
        MAT_BENCH_FRAME  = "WOOD_DARK"
        MAT_BENCH_CUSH   = "FABRIC_NEUTRAL"   # vinyl/leather upholstery
        MAT_TABLE_TOP    = "STONE_COUNTER_LIGHT"  # marble / quartz top
        MAT_TABLE_LEGS   = "STEEL_GREY_DARK"
        MAT_PENDANT_BODY = "PLASTIC_BLACK"
        MAT_PENDANT_SHADE = "EMISSIVE_WARM_PRACTICAL"
        MAT_SCONCE_BODY  = "WOOD_DARK"
        MAT_SCONCE_EMIT  = "EMISSIVE_WARM_PRACTICAL"
        MAT_CAN_HOUSING  = "PLASTIC_BLACK"
        MAT_CAN_EMIT     = "EMISSIVE_WARM_PRACTICAL"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === EAST WALL (full, no openings — booth's far wall) ===
        _wall_box("wall_E", (WALL_T, D, H),
                  (WALL_E + WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))

        # === NORTH WALL (full) ===
        _wall_box("wall_N", (W, WALL_T, H),
                  (0, WALL_N + WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))

        # === SOUTH WALL (full) ===
        _wall_box("wall_S", (W, WALL_T, H),
                  (0, WALL_S - WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))

        # === WEST WALL (with wide arched opening to rest of restaurant) ===
        arch_y_center = 0.0
        arch_half_w   = 0.80    # 1.6m wide opening
        arch_head     = 2.20
        ww_x = WALL_W - WALL_T / 2

        ww_seg_ys = [
            (WALL_S, arch_y_center - arch_half_w),
            (arch_y_center + arch_half_w, WALL_N),
        ]
        for i, (y0, y1) in enumerate(ww_seg_ys):
            seg_w = y1 - y0
            if seg_w <= 0.001:
                continue
            _wall_box(f"wall_W_seg_{i}", (WALL_T, seg_w, H),
                      (ww_x, (y0 + y1) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="west", wall_normal=(+1, 0, 0))
        # Lintel above arch
        above_h = H - arch_head
        _wall_box("wall_W_above_arch", (WALL_T, 2 * arch_half_w, above_h),
                  (ww_x, arch_y_center, arch_head + above_h / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))
        # Trim around the opening (interior face)
        trim_t = 0.03
        box("arch_W_trim_top",
            (0.04, 2 * arch_half_w + 0.06, trim_t),
            (WALL_W + 0.02, arch_y_center, arch_head + trim_t / 2),
            material=MAT_TRIM)
        box("arch_W_trim_S",
            (0.04, trim_t, arch_head + trim_t),
            (WALL_W + 0.02,
             arch_y_center - arch_half_w - trim_t / 2,
             (arch_head + trim_t) / 2),
            material=MAT_TRIM)
        box("arch_W_trim_N",
            (0.04, trim_t, arch_head + trim_t),
            (WALL_W + 0.02,
             arch_y_center + arch_half_w + trim_t / 2,
             (arch_head + trim_t) / 2),
            material=MAT_TRIM)
        # Warm interior backdrop visible through the arch
        backdrop_x = WALL_W - WALL_T - 0.5
        box("arch_W_backdrop",
            (0.02, 2 * arch_half_w + 1.0, arch_head + 0.6),
            (backdrop_x, arch_y_center, arch_head / 2),
            material="EMISSIVE_WARM_AMBIENT")

        # === BOOTH BENCHES ===
        # North bench: pivot at back-exterior face, facing south
        _restaurant_booth_bench(
            "bench_N",
            pivot_xy=(BOOTH_X_CENTER, +BOOTH_BENCH_Y),
            facing_deg=180,
            length=BOOTH_LENGTH,
            mat_frame=MAT_BENCH_FRAME,
            mat_cushion=MAT_BENCH_CUSH,
        )
        # South bench: facing north
        _restaurant_booth_bench(
            "bench_S",
            pivot_xy=(BOOTH_X_CENTER, -BOOTH_BENCH_Y),
            facing_deg=0,
            length=BOOTH_LENGTH,
            mat_frame=MAT_BENCH_FRAME,
            mat_cushion=MAT_BENCH_CUSH,
        )

        # === TABLE ===
        # Rectangular table with stone top + 4 metal legs. Centered
        # between the benches.
        TABLE_W      = 1.00       # X (along the booth's length)
        TABLE_D      = 0.60       # Y (between benches)
        TABLE_H      = 0.75
        TABLE_TOP_T  = 0.04
        TABLE_X      = BOOTH_X_CENTER
        # Stone top
        box("table_top", (TABLE_W, TABLE_D, TABLE_TOP_T),
            (TABLE_X, 0, TABLE_H - TABLE_TOP_T / 2),
            material=MAT_TABLE_TOP)
        # 4 thin metal legs at the corners
        leg_section = 0.04
        leg_inset = 0.06
        leg_h = TABLE_H - TABLE_TOP_T
        for sgn_x in (-1, +1):
            for sgn_y in (-1, +1):
                tag = f"{'p' if sgn_x > 0 else 'n'}{'p' if sgn_y > 0 else 'n'}"
                box(f"table_leg_{tag}",
                    (leg_section, leg_section, leg_h),
                    (TABLE_X + sgn_x * (TABLE_W / 2 - leg_inset),
                     0 + sgn_y * (TABLE_D / 2 - leg_inset),
                     leg_h / 2),
                    material=MAT_TABLE_LEGS)

        # === PENDANT OVER TABLE ===
        # Hangs at 1.55m above the floor (just below sconce height,
        # ~80cm above the table top — standard restaurant pendant drop).
        _pendant_light(
            "pendant_table",
            ceiling_xy=(TABLE_X, 0),
            ceiling_z=H,
            drop_to_z=1.55,
            base_mat=MAT_PENDANT_BODY,
            shade_mat=MAT_PENDANT_SHADE,
            shade_radius=0.18,
            shade_height=0.20,
        )

        # === WALL SCONCES ===
        # Two on the east wall, one above each bench's back panel area,
        # at typical sconce height (1.55m). They face west into the room.
        # The east wall interior face is at WALL_E; sconce body sits in
        # front of that face.
        for side, sgn in [('N', +1), ('S', -1)]:
            _wall_sconce(
                f"sconce_{side}",
                location=(WALL_E, sgn * 0.45, 1.55),
                facing_deg=270,    # facing west, into the room
                mat_body=MAT_SCONCE_BODY,
                mat_emit=MAT_SCONCE_EMIT,
            )

        # === RECESSED CANS (ambient in aisle area) ===
        # Two warm cans in the aisle (west side of room), providing soft
        # ambient fill. Restaurant lighting unifies on warm tones — these
        # use the warm practical material at lower energy than kitchen
        # cans so they don't compete with the pendant.
        for i, (cx_, cy_) in enumerate([
                (-0.5, +1.0),
                (-0.5, -1.0),
        ]):
            _recessed_can(
                f"can_{i}", (cx_, cy_), ceiling_z=H,
                housing_mat=MAT_CAN_HOUSING,
                emissive_mat=MAT_CAN_EMIT,
                light_color=(1.0, 0.85, 0.65),
                light_energy=40,
            )

        # === ACTION ZONES ===

        # Sitting on the north bench, facing the south bench across
        # the table. Position at the seat-cushion top center.
        # Compute world Y of north bench seat center:
        # pivot y=+0.85, facing 180° (local +Y -> world -Y)
        # seat structure local y range: 0.08 to 0.42, center 0.25
        # world y = 0.85 - 0.25 = 0.60
        action_zone(
            ac, "booth_seat_N", (BOOTH_X_CENTER, +0.60, 0.45),
            facing_deg=180,
            archetype_tags=[
                "face_to_face_OTS_2P", "single_close",
                "two_shot_seated", "dining_conversation",
                "listening_seated",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.7,
        )

        # Sitting on the south bench, facing the north bench
        action_zone(
            ac, "booth_seat_S", (BOOTH_X_CENTER, -0.60, 0.45),
            facing_deg=0,
            archetype_tags=[
                "face_to_face_OTS_2P", "single_close",
                "two_shot_seated", "dining_conversation",
                "listening_seated",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.7,
        )

        # At the booth's open end — where someone arrives, hesitates,
        # or stands to leave. Just west of the booth, in the aisle.
        action_zone(
            ac, "booth_arrival",
            (BOOTH_X_START - 0.30, 0.0, 0),
            facing_deg=90,    # facing east, toward the booth
            archetype_tags=[
                "arrival_close", "doorway_threshold",
                "single_entry", "interrupting_intimate",
            ],
            valid_yaw_arc=[0, 180],
            footprint_radius=0.5,
        )

        # === PROP ATTACHMENT SNAPS ===

        # Table surfaces — for plates, glasses, menus, candles
        # North side of table (where north-bench-sitter's items go)
        ac.snap("table_top_N",
                (BOOTH_X_CENTER, +0.20, TABLE_H))
        ac.snap("table_top_S",
                (BOOTH_X_CENTER, -0.20, TABLE_H))
        ac.snap("table_top_C",
                (BOOTH_X_CENTER, 0, TABLE_H))

        # Bench seat surfaces — for drape items, coats, bags
        ac.snap("booth_seat_N_lap",
                (BOOTH_X_CENTER, +0.60, 0.45))
        ac.snap("booth_seat_S_lap",
                (BOOTH_X_CENTER, -0.60, 0.45))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -0.66, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 4.00 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -0.66, 1.5))
        ac.snap("anchor_target_wall_north", (0, 2.00, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 0.66, 1.5))
        ac.snap("anchor_target_wall_south", (0, -2.00, 1.5))

        ac.snap("anchor_cam_wall_east", (-0.66, 0, 1.5))
        ac.snap("anchor_target_wall_east", (2.00, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (0.66, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-2.00, 0, 1.5))
