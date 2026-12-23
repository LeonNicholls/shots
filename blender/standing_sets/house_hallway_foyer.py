"""
standing_sets/house_hallway_foyer.py
====================================
Standing set builder for house_hallway_foyer.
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


@register_set("house_hallway_foyer")
def build_house_hallway_foyer():
    """Residential hallway + foyer — 3.0m × 4.5m × 2.7m, long axis
    north-south. Combines the entry foyer (south) with a corridor
    leading deeper into the house (north), plus a stair flight
    ascending to an implied second floor.

    The set is the canonical TRANSITIONAL space — it exists for
    arrivals, departures, threshold confrontations, ascents and
    descents, and the iconic "sitting on the stairs" intimate beat.
    Two interior closed doors imply "rest of the house" without
    needing those rooms modeled here.

    Layout (origin at floor center, looking north along +Y):
      - South wall: front entry door (slightly east of center) plus
        narrow vertical sidelight to its east
      - West wall: 10-step stair flight ascending from y=-1.5 to
        y=+1.0, rising z=0 to z=2.0; CEILING IS CUT OUT above the
        stair zone to suggest the stairwell continuing to the
        second floor
      - East wall: console table + wall mirror in the foyer area;
        secondary closed door at y=+0.5 (mid-hallway)
      - North wall: secondary closed door at end of hallway
      - Lighting: foyer pendant + 2 hallway recessed cans + 1 wall
        sconce + daylight shaft from sidelight

    Action zones:
      front_door_zone    — at the threshold, just inside the front door
      stairs_bottom_zone — at the foot of the stairs
      stairs_seated_zone — sitting mid-flight (on step 4, z=0.80)
      hallway_mid_zone   — middle of the hallway
      console_zone       — at the console table

    The front door uses the same _interior_door_closed helper as
    other doors; "exterior door" character emerges from prompt
    context (heavier panel, weather stripping, door window).
    """
    with AssetCollection("house_hallway_foyer") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 3.0
        D = 4.5
        H = 2.7
        WALL_T = 0.10
        WALL_S = -D / 2
        WALL_N = +D / 2
        WALL_E = +W / 2
        WALL_W = -W / 2

        # Front door + sidelight (south wall)
        FDOOR_X      = +0.40    # door center
        FDOOR_W      = 0.95
        FDOOR_H      = 2.20     # exterior door slightly taller than interior
        SIDE_X       = +1.20    # sidelight center
        SIDE_W       = 0.30
        SIDE_H       = 2.20     # full height to lintel line

        # Front door opening edges
        fd_w_edge = FDOOR_X - FDOOR_W / 2   # -0.075
        fd_e_edge = FDOOR_X + FDOOR_W / 2   # +0.875
        sl_w_edge = SIDE_X - SIDE_W / 2     # +1.05
        sl_e_edge = SIDE_X + SIDE_W / 2     # +1.35

        # Interior doors (east wall + north wall)
        IDOOR_W = 0.85
        IDOOR_H = 2.10
        DOOR_A_Y = +0.50    # east wall door center y
        DOOR_B_X = +0.50    # north wall door center x

        # Stair flight (along west wall)
        STAIR_W   = 1.0      # width of flight (along world X)
        STAIR_X_E = WALL_W + STAIR_W       # east edge of stairs (= -0.5)
        N_STEPS   = 10
        TREAD_D   = 0.25
        RISER_H   = 0.20
        STAIR_Y_BOTTOM = -1.50   # bottom of flight (south)
        STAIR_Y_TOP    = STAIR_Y_BOTTOM + N_STEPS * TREAD_D   # +1.00
        STAIR_Z_TOP    = N_STEPS * RISER_H                    # 2.00

        # Console table (east wall, foyer area)
        CONSOLE_X       = WALL_E - 0.15    # +1.35 (against east wall)
        CONSOLE_Y       = -1.00
        CONSOLE_W_LONG  = 0.90    # along Y (long dimension along wall)
        CONSOLE_W_DEEP  = 0.30    # along X (depth from wall)
        CONSOLE_H       = 0.85

        # Wall mirror above console
        MIRROR_W       = 0.60      # along Y on east wall
        MIRROR_H       = 0.80
        MIRROR_T       = 0.02
        MIRROR_FRAME_T = 0.04
        MIRROR_Z       = 1.50      # center z

        # === MATERIALS ===
        MAT_FLOOR        = "WOOD_MEDIUM"           # warm hardwood
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_TRIM         = "WOOD_DARK"
        MAT_DOOR         = "WOOD_DARK"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"
        MAT_STAIR_TREAD  = "WOOD_DARK"             # contrasts with white risers
        MAT_STAIR_RISER  = "WALL_PAINT_OFF_WHITE"
        MAT_NEWEL        = "WOOD_DARK"
        MAT_CONSOLE_TOP  = "WOOD_DARK"
        MAT_CONSOLE_LEG  = "METAL_BRUSHED_STEEL"
        MAT_MIRROR       = "METAL_BRUSHED_STEEL"
        MAT_MIRROR_FRAME = "WOOD_DARK"
        MAT_LIGHT_BODY   = "PLASTIC_BLACK"
        MAT_LIGHT_EMIT   = "EMISSIVE_WARM_PRACTICAL"

        # === FLOOR (full coverage) ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)

        # === CEILING (cut out over stair zone) ===
        # Three rectangular pieces around the stair cutout footprint
        # (x: WALL_W to STAIR_X_E, y: STAIR_Y_BOTTOM to STAIR_Y_TOP).
        # The void above the cutout reads as "stairwell continuing
        # up to the second floor".
        # South strip (south of stairs): y=WALL_S to STAIR_Y_BOTTOM
        south_strip_d = STAIR_Y_BOTTOM - WALL_S    # 0.75
        plane("ceiling_S",
              (W, south_strip_d),
              (0, (WALL_S + STAIR_Y_BOTTOM) / 2, H),
              material=MAT_CEILING)
        # North strip (north of stairs): y=STAIR_Y_TOP to WALL_N
        north_strip_d = WALL_N - STAIR_Y_TOP       # 1.25
        plane("ceiling_N",
              (W, north_strip_d),
              (0, (STAIR_Y_TOP + WALL_N) / 2, H),
              material=MAT_CEILING)
        # East strip (east of stairs, bridging stair zone in y):
        # x=STAIR_X_E to WALL_E, y=STAIR_Y_BOTTOM to STAIR_Y_TOP
        east_strip_w = WALL_E - STAIR_X_E          # 2.00
        east_strip_d = STAIR_Y_TOP - STAIR_Y_BOTTOM # 2.50
        plane("ceiling_E",
              (east_strip_w, east_strip_d),
              ((STAIR_X_E + WALL_E) / 2,
               (STAIR_Y_BOTTOM + STAIR_Y_TOP) / 2, H),
              material=MAT_CEILING)

        # === SOUTH WALL ===
        # Pieces (in order west-to-east):
        #   1. west_section   : x=WALL_W to fd_w_edge (full height)
        #   2. front door     : opening, fd_w_edge to fd_e_edge
        #   3. mullion        : fd_e_edge to sl_w_edge (full height)
        #   4. sidelight      : opening, sl_w_edge to sl_e_edge
        #   5. east_section   : sl_e_edge to WALL_E (full height)
        #   + lintel above front door (z=FDOOR_H to H)
        #   + lintel above sidelight (z=SIDE_H to H, same level)
        west_section_w = fd_w_edge - WALL_W
        _wall_box("wall_S_W_section",
                  (west_section_w, WALL_T, H),
                  ((WALL_W + fd_w_edge) / 2, WALL_S - WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))
        # Mullion (between front door and sidelight, full height)
        mullion_w = sl_w_edge - fd_e_edge
        _wall_box("wall_S_mullion",
                  (mullion_w, WALL_T, H),
                  ((fd_e_edge + sl_w_edge) / 2, WALL_S - WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))
        # East section (east of sidelight, full height)
        east_section_w = WALL_E - sl_e_edge
        _wall_box("wall_S_E_section",
                  (east_section_w, WALL_T, H),
                  ((sl_e_edge + WALL_E) / 2, WALL_S - WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))
        # Lintel above front door
        fd_lintel_h = H - FDOOR_H
        _wall_box("wall_S_above_fdoor",
                  (FDOOR_W, WALL_T, fd_lintel_h),
                  (FDOOR_X, WALL_S - WALL_T / 2,
                   FDOOR_H + fd_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))
        # Lintel above sidelight
        sl_lintel_h = H - SIDE_H
        _wall_box("wall_S_above_sidelight",
                  (SIDE_W, WALL_T, sl_lintel_h),
                  (SIDE_X, WALL_S - WALL_T / 2,
                   SIDE_H + sl_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))

        # === NORTH WALL (door B opening at x=DOOR_B_X) ===
        b_w_edge = DOOR_B_X - IDOOR_W / 2
        b_e_edge = DOOR_B_X + IDOOR_W / 2
        # West of door B
        nw_section_w = b_w_edge - WALL_W
        _wall_box("wall_N_W_section",
                  (nw_section_w, WALL_T, H),
                  ((WALL_W + b_w_edge) / 2,
                   WALL_N + WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))
        # East of door B
        ne_section_w = WALL_E - b_e_edge
        _wall_box("wall_N_E_section",
                  (ne_section_w, WALL_T, H),
                  ((b_e_edge + WALL_E) / 2,
                   WALL_N + WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))
        # Lintel above door B
        b_lintel_h = H - IDOOR_H
        _wall_box("wall_N_above_door_B",
                  (IDOOR_W, WALL_T, b_lintel_h),
                  (DOOR_B_X, WALL_N + WALL_T / 2,
                   IDOOR_H + b_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))

        # === WEST WALL (full, no openings — stair backs against it) ===
        _wall_box("wall_W", (WALL_T, D, H),
                  (WALL_W - WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))

        # === EAST WALL (door A opening at y=DOOR_A_Y) ===
        a_s_edge = DOOR_A_Y - IDOOR_W / 2
        a_n_edge = DOOR_A_Y + IDOOR_W / 2
        # South of door A
        es_section_d = a_s_edge - WALL_S
        _wall_box("wall_E_S_section",
                  (WALL_T, es_section_d, H),
                  (WALL_E + WALL_T / 2,
                   (WALL_S + a_s_edge) / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))
        # North of door A
        en_section_d = WALL_N - a_n_edge
        _wall_box("wall_E_N_section",
                  (WALL_T, en_section_d, H),
                  (WALL_E + WALL_T / 2,
                   (a_n_edge + WALL_N) / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))
        # Lintel above door A
        a_lintel_h = H - IDOOR_H
        _wall_box("wall_E_above_door_A",
                  (WALL_T, IDOOR_W, a_lintel_h),
                  (WALL_E + WALL_T / 2, DOOR_A_Y,
                   IDOOR_H + a_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))

        # === DAYLIGHT BACKDROP BEYOND SIDELIGHT ===
        backdrop_y = WALL_S - WALL_T - 0.5
        box("sidelight_backdrop",
            (SIDE_W + 0.4, 0.02, SIDE_H + 0.2),
            (SIDE_X, backdrop_y, SIDE_H / 2 + 0.1),
            material="EMISSIVE_DAYLIGHT_SKY")

        # === DOORS ===
        # Front door — uses standard interior door helper; "exterior
        # character" comes from NB2 prompt context
        _interior_door_closed(
            "front_door",
            location=(FDOOR_X, WALL_S, FDOOR_H / 2),
            size_wh=(FDOOR_W, FDOOR_H),
            facing_deg=0,    # faces north (into the foyer)
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )
        # Door A (east wall, mid-hallway, "rest of house")
        _interior_door_closed(
            "hall_door_A",
            location=(WALL_E, DOOR_A_Y, IDOOR_H / 2),
            size_wh=(IDOOR_W, IDOOR_H),
            facing_deg=270,    # faces west (into the hallway)
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )
        # Door B (north wall, end of hallway)
        _interior_door_closed(
            "hall_door_B",
            location=(DOOR_B_X, WALL_N, IDOOR_H / 2),
            size_wh=(IDOOR_W, IDOOR_H),
            facing_deg=180,    # faces south (into the hallway)
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === STAIR FLIGHT (west wall, ascending north) ===
        # Pivot: bottom-front-center of flight, on floor.
        # Width is along world X; ascending direction is world +Y.
        stair_pivot_x = WALL_W + STAIR_W / 2   # -1.0 (centered along width)
        _stair_flight(
            "stairs",
            pivot_xy=(stair_pivot_x, STAIR_Y_BOTTOM),
            facing_deg=0,    # ascending in +Y direction
            width=STAIR_W,
            num_steps=N_STEPS,
            tread_depth=TREAD_D,
            riser_height=RISER_H,
            mat_tread=MAT_STAIR_TREAD,
            mat_riser=MAT_STAIR_RISER,
        )

        # === NEWEL POSTS (bottom and top of stair flight) ===
        # Visual cue for "stair flight with handrail" — without the
        # newel, NB2 may not paint a banister. Posts mounted on the
        # east edge (open side) of the stairs.
        NEWEL_W = 0.10
        NEWEL_H = 0.95   # post height above its base
        # Bottom newel — at the east-front corner of the bottom step
        box("stair_newel_bot",
            (NEWEL_W, NEWEL_W, NEWEL_H),
            (STAIR_X_E - NEWEL_W / 2,
             STAIR_Y_BOTTOM + NEWEL_W / 2,
             NEWEL_H / 2),
            material=MAT_NEWEL)
        # Top newel — at the east-back corner of the top step
        box("stair_newel_top",
            (NEWEL_W, NEWEL_W, NEWEL_H),
            (STAIR_X_E - NEWEL_W / 2,
             STAIR_Y_TOP - NEWEL_W / 2,
             STAIR_Z_TOP + NEWEL_H / 2),
            material=MAT_NEWEL)

        # === CONSOLE TABLE (east wall, foyer area) ===
        # 4-leg parsons-style console: top slab + 4 thin legs.
        # Position: against east wall at y=CONSOLE_Y
        console_x_center = CONSOLE_X
        # Top slab
        box("console_top",
            (CONSOLE_W_DEEP, CONSOLE_W_LONG, 0.04),
            (console_x_center, CONSOLE_Y, CONSOLE_H - 0.02),
            material=MAT_CONSOLE_TOP)
        # 4 legs (corners of the top, slightly inset)
        leg_inset = 0.04
        leg_xs = [console_x_center - CONSOLE_W_DEEP / 2 + leg_inset + 0.02,
                  console_x_center + CONSOLE_W_DEEP / 2 - leg_inset - 0.02]
        leg_ys = [CONSOLE_Y - CONSOLE_W_LONG / 2 + leg_inset + 0.02,
                  CONSOLE_Y + CONSOLE_W_LONG / 2 - leg_inset - 0.02]
        for ix, lx in enumerate(leg_xs):
            for iy, ly in enumerate(leg_ys):
                box(f"console_leg_{ix}{iy}",
                    (0.04, 0.04, CONSOLE_H - 0.04),
                    (lx, ly, (CONSOLE_H - 0.04) / 2),
                    material=MAT_CONSOLE_LEG)

        # === MIRROR ABOVE CONSOLE (east wall) ===
        # Same structural pattern as bathroom mirror: METAL_BRUSHED_STEEL
        # surface in a wood frame; bathroom-mirror-finding applies (NB2
        # paints the panel as a mirror but reflection content is
        # hallucinated, not raytraced — fine for foyer beats since
        # the mirror is rarely the centerpiece of a wide shot).
        mirror_x = WALL_E - MIRROR_T / 2 - 0.001
        # Mirror surface
        box("foyer_mirror_surface",
            (MIRROR_T, MIRROR_W, MIRROR_H),
            (mirror_x, CONSOLE_Y, MIRROR_Z),
            material=MAT_MIRROR)
        # Frame (4 sides)
        for side in ('top', 'bot', 'L', 'R'):
            if side == 'top':
                fy = CONSOLE_Y
                fy_size = MIRROR_W + 2 * MIRROR_FRAME_T
                fz = MIRROR_Z + MIRROR_H / 2 + MIRROR_FRAME_T / 2
                fz_size = MIRROR_FRAME_T
            elif side == 'bot':
                fy = CONSOLE_Y
                fy_size = MIRROR_W + 2 * MIRROR_FRAME_T
                fz = MIRROR_Z - MIRROR_H / 2 - MIRROR_FRAME_T / 2
                fz_size = MIRROR_FRAME_T
            elif side == 'L':
                fy = CONSOLE_Y - MIRROR_W / 2 - MIRROR_FRAME_T / 2
                fy_size = MIRROR_FRAME_T
                fz = MIRROR_Z
                fz_size = MIRROR_H
            else:  # 'R'
                fy = CONSOLE_Y + MIRROR_W / 2 + MIRROR_FRAME_T / 2
                fy_size = MIRROR_FRAME_T
                fz = MIRROR_Z
                fz_size = MIRROR_H
            box(f"foyer_mirror_frame_{side}",
                (MIRROR_T + 0.01, fy_size, fz_size),
                (mirror_x, fy, fz),
                material=MAT_MIRROR_FRAME)

        # === LIGHTING ===
        # Foyer pendant — hangs from south ceiling strip, near front door
        _pendant_light(
            "foyer_pendant",
            ceiling_xy=(FDOOR_X, -1.85),
            ceiling_z=H,
            drop_to_z=2.05,
            base_mat=MAT_LIGHT_BODY,
            shade_mat=MAT_LIGHT_EMIT,
        )

        # Hallway recessed cans — 2 along the east ceiling strip
        _recessed_can(
            "hall_can_S", (+0.5, +0.0), ceiling_z=H,
            housing_mat=MAT_LIGHT_BODY,
            emissive_mat=MAT_LIGHT_EMIT,
            light_color=(1.0, 0.92, 0.78),
            light_energy=70,
        )
        _recessed_can(
            "hall_can_N", (+0.5, +1.7), ceiling_z=H,
            housing_mat=MAT_LIGHT_BODY,
            emissive_mat=MAT_LIGHT_EMIT,
            light_color=(1.0, 0.92, 0.78),
            light_energy=70,
        )

        # Wall sconce — east wall, between door A and north end
        _wall_sconce(
            "hall_sconce",
            location=(WALL_E, +1.50, 1.70),
            facing_deg=270,    # faces west (into hallway)
            mat_body=MAT_LIGHT_BODY,
            mat_emit=MAT_LIGHT_EMIT,
        )

        # Daylight shaft from sidelight — warm afternoon light into foyer
        spot_light(
            "sidelight_shaft",
            energy=350,
            color=(1.0, 0.93, 0.80),
            location=(SIDE_X, WALL_S - 1.5, 1.4),
            target_location=(0.0, 0.0, 0.6),
            cone_deg=70.0, blend=0.5,
        )

        # === ACTION ZONES ===

        # front_door_zone — at the threshold, just inside the front door.
        # The signature beat: arrival, departure, threshold confrontation.
        action_zone(
            ac, "front_door_zone",
            (FDOOR_X, WALL_S + 0.50, 0),
            facing_deg=0,    # facing north into the foyer
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "answering_door", "leaving", "arriving",
                "embrace_at_door", "interrupting_threshold",
                "threshold_refusal",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.6,
        )

        # stairs_bottom_zone — at the foot of the stairs, looking up
        action_zone(
            ac, "stairs_bottom_zone",
            (stair_pivot_x, STAIR_Y_BOTTOM - 0.20, 0),
            facing_deg=0,    # facing up the stairs (north)
            archetype_tags=[
                "stair_base", "single_pause",
                "ascending", "looking_up", "starting_climb",
                "calling_upstairs",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # stairs_seated_zone — sitting mid-flight on step 4. Z=0.80
        # (top of step 4). Position is on tread 4 between front and back.
        # Tread 4 y range: (3 * TREAD_D - NOSING) to (4 * TREAD_D)
        # in local stair coords = -0.025 to 1.0 in global from
        # STAIR_Y_BOTTOM. So tread 4 y = STAIR_Y_BOTTOM + 3*TREAD_D + 0.10
        # = -1.5 + 0.75 + 0.10 = -0.65
        action_zone(
            ac, "stairs_seated_zone",
            (stair_pivot_x, STAIR_Y_BOTTOM + 3 * TREAD_D + 0.10, 0.80),
            facing_deg=180,    # facing south (down the stairs)
            archetype_tags=[
                "single_seated", "stair_seated",
                "intimate_pause", "phone_call_seated",
                "thinking_alone", "crying_alone_stair",
                "child_listening_secretly",
            ],
            valid_yaw_arc=[90, 270],
            footprint_radius=0.5,
        )

        # hallway_mid_zone — middle of the hallway, traversing
        action_zone(
            ac, "hallway_mid_zone",
            (+0.5, +0.5, 0),
            facing_deg=0,
            archetype_tags=[
                "single_traversing", "corridor_walk",
                "passing_through", "decision_point",
                "overhearing_through_door",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # console_zone — at the console table
        action_zone(
            ac, "console_zone",
            (console_x_center - CONSOLE_W_DEEP / 2 - 0.30,
             CONSOLE_Y, 0),
            facing_deg=90,    # facing east toward console
            archetype_tags=[
                "single_close", "putting_down_keys",
                "checking_mail", "looking_in_mirror_oblique",
                "self_examination_oblique",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("console_top_C",
                (console_x_center, CONSOLE_Y, CONSOLE_H))
        ac.snap("console_top_L",
                (console_x_center,
                 CONSOLE_Y - CONSOLE_W_LONG / 2 + 0.10,
                 CONSOLE_H))
        ac.snap("console_top_R",
                (console_x_center,
                 CONSOLE_Y + CONSOLE_W_LONG / 2 - 0.10,
                 CONSOLE_H))
        # Top of step 1 (first tread) for setting down a bag
        ac.snap("stair_bottom_step",
                (stair_pivot_x,
                 STAIR_Y_BOTTOM + TREAD_D / 2,
                 RISER_H))
        # Just inside front door for floor mat
        ac.snap("door_threshold",
                (FDOOR_X, WALL_S + 0.40, 0.001))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -0.75, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 4.50 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -0.75, 1.5))
        ac.snap("anchor_target_wall_north", (0, 2.25, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 0.75, 1.5))
        ac.snap("anchor_target_wall_south", (0, -2.25, 1.5))

        ac.snap("anchor_cam_wall_east", (-0.49, 0, 1.5))
        ac.snap("anchor_target_wall_east", (1.50, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (0.49, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-1.50, 0, 1.5))
