"""
standing_sets/house_dining_room.py
==================================
Standing set builder for house_dining_room.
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


@register_set("house_dining_room")
def build_house_dining_room():
    """Residential formal dining room — 4.5m × 5.0m × 2.7m, long axis
    north-south. Six-seat rectangular table centered in the room
    with a chandelier above, sideboard along the west wall, large
    daylight window on the north wall, archway to "kitchen beyond"
    on the east wall, and a closed door to the rest of the house on
    the south wall.

    The cinematic anchor is the cross-table two-shot — head and foot
    of the table separated by 2.0m of polished walnut, ideally framed
    by the north-wall window in the background. Two-shot blocking
    options also exist along the long sides (parent/child side-by-
    side, couple's-quarrel across the table).

    Layout:
      - Table: 0.95m × 2.00m × 0.75m, centered at origin
      - Chairs: 2 west + 2 east (long sides, 0.55m N/S of center) +
                head (north end) + foot (south end)
      - Sideboard: 0.40 × 1.40 × 0.85, west wall, north of west chairs
      - Window:    north wall, 2.0m wide, sill 0.85m, head 2.30m
      - Door:      south wall, x=-1.0 (west of center)
      - Archway:   east wall, mid-room, 1.5m wide × 2.4m tall, no
                   door panel; "kitchen beyond" backdrop with
                   EMISSIVE_WARM_AMBIENT for the warm-room-glimpsed-
                   through-the-doorway feel

    Action zones:
      head_seat_zone     — north end (host/parent/presiding position)
      foot_seat_zone     — south end (guest/visitor position)
      table_seat_W_zone  — south-west chair
      table_seat_E_zone  — south-east chair
      sideboard_zone     — at sideboard, fetching/placing dishes
      archway_zone       — at archway, entering or leaving with food
    """
    with AssetCollection("house_dining_room") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 4.5
        D = 5.0
        H = 2.7
        WALL_T = 0.10
        WALL_S = -D / 2
        WALL_N = +D / 2
        WALL_E = +W / 2
        WALL_W = -W / 2

        # Door (south wall)
        DOOR_X = -1.0
        DOOR_W = 0.85
        DOOR_H = 2.10

        # Window (north wall, large)
        WIN_X    = 0.0
        WIN_W    = 2.0
        WIN_SILL = 0.85
        WIN_HEAD = 2.30

        # Archway (east wall, no door)
        ARCH_Y = 0.0
        ARCH_W = 1.50
        ARCH_H = 2.40

        # Table
        TABLE_W = 0.95     # along X
        TABLE_L = 2.00     # along Y
        TABLE_H = 0.75

        # Chairs
        CHAIR_S  = 0.45    # square seat
        CHAIR_SH = 0.45    # seat top z
        CHAIR_BH = 0.50    # back height (above seat top)

        # Sideboard
        SIDEBOARD_DEEP = 0.40    # along X (depth from wall)
        SIDEBOARD_LONG = 1.40    # along Y (length along wall)
        SIDEBOARD_H    = 0.85
        SIDEBOARD_X    = WALL_W + SIDEBOARD_DEEP / 2    # against west wall
        SIDEBOARD_Y    = +1.70

        # === MATERIALS ===
        MAT_FLOOR        = "WOOD_MEDIUM"
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_TRIM         = "WOOD_DARK"
        MAT_DOOR         = "WOOD_DARK"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"
        MAT_TABLE_TOP    = "WOOD_DARK"
        MAT_TABLE_LEG    = "WOOD_DARK"
        MAT_CHAIR_FRAME  = "WOOD_DARK"
        MAT_CHAIR_SEAT   = "FABRIC_NEUTRAL"
        MAT_SIDEBOARD    = "WOOD_DARK"
        MAT_LIGHT_BODY   = "PLASTIC_BLACK"
        MAT_LIGHT_EMIT   = "EMISSIVE_WARM_PRACTICAL"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL (door at x=DOOR_X) ===
        d_half = DOOR_W / 2
        for side, (x0, x1) in [
            ('W', (WALL_W, DOOR_X - d_half)),
            ('E', (DOOR_X + d_half, WALL_E)),
        ]:
            seg_w = x1 - x0
            if seg_w <= 0.001:
                continue
            _wall_box(f"wall_S_{side}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_S - WALL_T / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="south", wall_normal=(0, +1, 0))
        # Lintel above door
        s_lintel_h = H - DOOR_H
        _wall_box("wall_S_above_door",
                  (DOOR_W, WALL_T, s_lintel_h),
                  (DOOR_X, WALL_S - WALL_T / 2,
                   DOOR_H + s_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))

        # === NORTH WALL (large window opening centered on x=WIN_X) ===
        w_half = WIN_W / 2
        for side, (x0, x1) in [
            ('W', (WALL_W, WIN_X - w_half)),
            ('E', (WIN_X + w_half, WALL_E)),
        ]:
            seg_w = x1 - x0
            if seg_w <= 0.001:
                continue
            _wall_box(f"wall_N_{side}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_N + WALL_T / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="north", wall_normal=(0, -1, 0))
        # Below window (sill area)
        _wall_box("wall_N_below_win",
                  (WIN_W, WALL_T, WIN_SILL),
                  (WIN_X, WALL_N + WALL_T / 2, WIN_SILL / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))
        # Above window
        n_above_h = H - WIN_HEAD
        _wall_box("wall_N_above_win",
                  (WIN_W, WALL_T, n_above_h),
                  (WIN_X, WALL_N + WALL_T / 2,
                   WIN_HEAD + n_above_h / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))
        # Daylight backdrop beyond window
        n_backdrop_y = WALL_N + WALL_T + 0.5
        box("win_N_backdrop",
            (WIN_W + 0.4, 0.02, WIN_HEAD - WIN_SILL + 0.4),
            (WIN_X, n_backdrop_y, (WIN_SILL + WIN_HEAD) / 2),
            material="EMISSIVE_DAYLIGHT_SKY")
        # Window trim (interior face)
        trim_t = 0.03
        # Top trim
        box("win_N_trim_top",
            (WIN_W + 0.06, 0.04, trim_t),
            (WIN_X, WALL_N - 0.02, WIN_HEAD + trim_t / 2),
            material=MAT_TRIM)
        # Sill
        box("win_N_sill",
            (WIN_W + 0.10, 0.08, 0.04),
            (WIN_X, WALL_N - 0.04, WIN_SILL - 0.02),
            material=MAT_TRIM)
        # Side trims
        for side, x_off in [('W', -1), ('E', +1)]:
            box(f"win_N_trim_{side}",
                (trim_t, 0.04, WIN_HEAD - WIN_SILL + trim_t),
                (WIN_X + x_off * (w_half + trim_t / 2),
                 WALL_N - 0.02,
                 (WIN_SILL + WIN_HEAD) / 2),
                material=MAT_TRIM)

        # === WEST WALL (full, no openings — sideboard is against it) ===
        _wall_box("wall_W", (WALL_T, D, H),
                  (WALL_W - WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))

        # === EAST WALL (open archway at y=ARCH_Y) ===
        a_half = ARCH_W / 2
        for side, (y0, y1) in [
            ('S', (WALL_S, ARCH_Y - a_half)),
            ('N', (ARCH_Y + a_half, WALL_N)),
        ]:
            seg_w = y1 - y0
            if seg_w <= 0.001:
                continue
            _wall_box(f"wall_E_{side}", (WALL_T, seg_w, H),
                      (WALL_E + WALL_T / 2, (y0 + y1) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="east", wall_normal=(-1, 0, 0))
        # Lintel above archway
        a_lintel_h = H - ARCH_H
        _wall_box("wall_E_above_arch",
                  (WALL_T, ARCH_W, a_lintel_h),
                  (WALL_E + WALL_T / 2, ARCH_Y,
                   ARCH_H + a_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))
        # "Kitchen beyond" warm backdrop (suggests adjacent room glow)
        e_backdrop_x = WALL_E + WALL_T + 0.5
        box("arch_E_backdrop",
            (0.02, ARCH_W + 0.3, ARCH_H + 0.2),
            (e_backdrop_x, ARCH_Y, ARCH_H / 2 + 0.05),
            material="EMISSIVE_WARM_AMBIENT")
        # Archway trim casing (interior face)
        # Top trim (across header)
        box("arch_E_trim_top",
            (0.04, ARCH_W + 0.06, trim_t),
            (WALL_E - 0.02, ARCH_Y, ARCH_H + trim_t / 2),
            material=MAT_TRIM)
        # Side trims (vertical along archway opening)
        for side, y_off in [('S', -1), ('N', +1)]:
            box(f"arch_E_trim_{side}",
                (0.04, trim_t, ARCH_H + trim_t),
                (WALL_E - 0.02,
                 ARCH_Y + y_off * (a_half + trim_t / 2),
                 (ARCH_H + trim_t) / 2),
                material=MAT_TRIM)

        # === DOOR (closed, on south wall) ===
        _interior_door_closed(
            "dining_door",
            location=(DOOR_X, WALL_S, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=0,    # faces north (into the dining room)
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === DINING TABLE (centered in room) ===
        _rect_table(
            "dining_table",
            location_xy=(0, 0),
            size_xyz=(TABLE_W, TABLE_L, TABLE_H),
            mat_top=MAT_TABLE_TOP,
            mat_legs=MAT_TABLE_LEG,
            leg_inset=0.12,
        )

        # === DINING CHAIRS (6 around table) ===
        # West side: 2 chairs facing east (toward table)
        for tag, sy in [('W_S', -0.55), ('W_N', +0.55)]:
            _dining_chair(
                f"chair_{tag}",
                seat_center_xy=(-0.85, sy),
                facing_deg=90,    # facing east, toward table
                mat_frame=MAT_CHAIR_FRAME,
                mat_seat=MAT_CHAIR_SEAT,
                seat_size_xy=(CHAIR_S, CHAIR_S),
                seat_height=CHAIR_SH,
                back_height=CHAIR_BH,
            )
        # East side: 2 chairs facing west (toward table)
        for tag, sy in [('E_S', -0.55), ('E_N', +0.55)]:
            _dining_chair(
                f"chair_{tag}",
                seat_center_xy=(+0.85, sy),
                facing_deg=270,    # facing west, toward table
                mat_frame=MAT_CHAIR_FRAME,
                mat_seat=MAT_CHAIR_SEAT,
                seat_size_xy=(CHAIR_S, CHAIR_S),
                seat_height=CHAIR_SH,
                back_height=CHAIR_BH,
            )
        # Foot of table (south end) — facing north toward table
        _dining_chair(
            "chair_foot",
            seat_center_xy=(0, -1.45),
            facing_deg=0,
            mat_frame=MAT_CHAIR_FRAME,
            mat_seat=MAT_CHAIR_SEAT,
            seat_size_xy=(CHAIR_S, CHAIR_S),
            seat_height=CHAIR_SH,
            back_height=CHAIR_BH,
        )
        # Head of table (north end) — facing south toward table,
        # framed by the north window from a foot-of-table camera angle
        _dining_chair(
            "chair_head",
            seat_center_xy=(0, +1.45),
            facing_deg=180,
            mat_frame=MAT_CHAIR_FRAME,
            mat_seat=MAT_CHAIR_SEAT,
            seat_size_xy=(CHAIR_S, CHAIR_S),
            seat_height=CHAIR_SH,
            back_height=CHAIR_BH,
        )

        # === SIDEBOARD (against west wall, north of west chairs) ===
        # Body box (cabinet) + top slab (slight overhang) + 3 handles
        box("sideboard_body",
            (SIDEBOARD_DEEP, SIDEBOARD_LONG, SIDEBOARD_H - 0.04),
            (SIDEBOARD_X, SIDEBOARD_Y, (SIDEBOARD_H - 0.04) / 2),
            material=MAT_SIDEBOARD)
        # Top slab (slight overhang on the front and ends)
        box("sideboard_top",
            (SIDEBOARD_DEEP + 0.04, SIDEBOARD_LONG + 0.04, 0.04),
            (SIDEBOARD_X + 0.02, SIDEBOARD_Y, SIDEBOARD_H - 0.02),
            material=MAT_SIDEBOARD)
        # Front-face handles (3 small spheres for drawer/door cues)
        sb_front_x = SIDEBOARD_X + SIDEBOARD_DEEP / 2 + 0.025
        for i, hy in enumerate([-0.45, 0.0, +0.45]):
            sphere(f"sideboard_handle_{i}",
                   0.025,
                   (sb_front_x, SIDEBOARD_Y + hy, 0.50),
                   material=MAT_HANDLE)

        # === LIGHTING ===
        # Chandelier — large pendant centered above the table
        _pendant_light(
            "chandelier",
            ceiling_xy=(0, 0),
            ceiling_z=H,
            drop_to_z=1.65,    # ~0.90m above table top (z=0.75)
            base_mat=MAT_LIGHT_BODY,
            shade_mat=MAT_LIGHT_EMIT,
            shade_radius=0.30,
            shade_height=0.20,
        )
        # Recessed cans for general fill (diagonal corners, away from
        # the chandelier so light isn't redundantly stacked)
        _recessed_can(
            "can_NW", (-1.5, +1.5), ceiling_z=H,
            housing_mat=MAT_LIGHT_BODY,
            emissive_mat=MAT_LIGHT_EMIT,
            light_color=(1.0, 0.92, 0.78),
            light_energy=70,
        )
        _recessed_can(
            "can_SE", (+1.5, -1.5), ceiling_z=H,
            housing_mat=MAT_LIGHT_BODY,
            emissive_mat=MAT_LIGHT_EMIT,
            light_color=(1.0, 0.92, 0.78),
            light_energy=70,
        )
        # Daylight shaft from north window (warm afternoon-evening)
        spot_light(
            "win_N_shaft",
            energy=400,
            color=(1.0, 0.93, 0.80),
            location=(0, WALL_N + 1.5, 1.8),
            target_location=(0, 0, 0.6),
            cone_deg=70.0, blend=0.5,
        )

        # === ACTION ZONES ===

        # head_seat_zone — north end (host/parent/presiding)
        action_zone(
            ac, "head_seat_zone", (0, +1.45, CHAIR_SH),
            facing_deg=180,    # facing south, toward the table
            archetype_tags=[
                "single_seated", "seated_at_table",
                "head_of_table", "host_position",
                "patriarch_seat", "presiding",
                "two_shot_across_table",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.6,
        )

        # foot_seat_zone — south end (visitor/guest)
        action_zone(
            ac, "foot_seat_zone", (0, -1.45, CHAIR_SH),
            facing_deg=0,    # facing north, toward the table
            archetype_tags=[
                "single_seated", "seated_at_table",
                "foot_of_table", "guest_position",
                "two_shot_across_table",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.6,
        )

        # table_seat_W_zone — south-west chair
        action_zone(
            ac, "table_seat_W_zone", (-0.85, -0.55, CHAIR_SH),
            facing_deg=90,    # facing east, toward the table
            archetype_tags=[
                "single_seated", "seated_at_table",
                "side_seat", "two_shot_across_table",
                "side_by_side_with_north_neighbor",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # table_seat_E_zone — south-east chair
        action_zone(
            ac, "table_seat_E_zone", (+0.85, -0.55, CHAIR_SH),
            facing_deg=270,    # facing west, toward the table
            archetype_tags=[
                "single_seated", "seated_at_table",
                "side_seat", "two_shot_across_table",
                "side_by_side_with_north_neighbor",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # sideboard_zone — at the sideboard, fetching dishes / placing
        # something down. Standing east of sideboard, facing west.
        action_zone(
            ac, "sideboard_zone",
            (SIDEBOARD_X + SIDEBOARD_DEEP / 2 + 0.40, SIDEBOARD_Y, 0),
            facing_deg=270,    # facing west, toward sideboard
            archetype_tags=[
                "single_close", "fetching_dish",
                "putting_down_serving",
                "looking_for_something", "side_action",
                "back_to_dining_table",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # archway_zone — at the kitchen archway, entering/leaving
        action_zone(
            ac, "archway_zone",
            (WALL_E - 0.40, ARCH_Y, 0),
            facing_deg=270,    # facing west, into the dining room
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "entering_with_food", "leaving_for_kitchen",
                "watching_from_doorway", "interrupting_meal",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("table_top_C", (0, 0, TABLE_H))
        ac.snap("table_top_head", (0, +0.85, TABLE_H))
        ac.snap("table_top_foot", (0, -0.85, TABLE_H))
        ac.snap("sideboard_top_C",
                (SIDEBOARD_X, SIDEBOARD_Y, SIDEBOARD_H))
        ac.snap("sideboard_top_L",
                (SIDEBOARD_X, SIDEBOARD_Y - 0.50, SIDEBOARD_H))
        ac.snap("sideboard_top_R",
                (SIDEBOARD_X, SIDEBOARD_Y + 0.50, SIDEBOARD_H))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -1.00, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 5.00 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -1.00, 1.5))
        ac.snap("anchor_target_wall_north", (0, 2.50, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 1.00, 1.5))
        ac.snap("anchor_target_wall_south", (0, -2.50, 1.5))

        ac.snap("anchor_cam_wall_east", (-0.75, 0, 1.5))
        ac.snap("anchor_target_wall_east", (2.25, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (0.75, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-2.25, 0, 1.5))
