"""
standing_sets/parking_garage.py
===============================
Standing set builder for parking_garage.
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


@register_set("parking_garage")
def build_parking_garage():
    """Parking garage — 12.0m × 17.0m × 2.7m. Underground concrete
    parking structure with realistic two-sided 90° parking layout:
    8 parking spaces (2.5m × 5.0m each, 4 per side), 6.5m two-way
    driving aisle, 4 concrete pillars at row/aisle boundaries,
    exposed pipes, fluorescent strip lighting plus single warm
    pendant over central aisle (the "lone light over the deal" beat).

    The first set with INTERIOR PILLARS as a primary cinematic
    feature. The pillars create natural framing zones, hiding
    spots for "emerging from behind the pillar" reveals, and
    long sightlines down the aisle for "approaching figure"
    beats. Distinguished from elevator (claustrophobic, single
    enclosed cabin) and warehouse (open industrial space, no
    pillars) by this columnar geometry.

    Cinematic vocabulary:
      - The clandestine meeting (the briefcase exchange,
        "follow the money", Deep Throat in All the President's
        Men)
      - The car ambush — gun pull through window, the trunk
        pop, the trunk reveal of body/evidence/contraband
      - The pursuit on foot through pillars (Bourne, Heat)
      - The lone figure in vast empty aisle at night
      - The tire-screech getaway (heard offscreen, lighting
        flashes from headlights)
      - The meeting with informant between cars
      - The headlights in fog (NB2 paints atmosphere)
      - The echoing footsteps approaching from distance
      - The CCTV blind spot — "no cameras here"
      - The down-ramp shot, headlights sweeping
      - "I'll meet you in the parking garage"
      - The valet handoff
      - The iconic noir parking-garage pact

    Distinguished from existing sets:
      - First set with INTERIOR PILLARS (6 of them) as
        cinematic framing devices — vs warehouse (open),
        any office (no pillars), any house (residential)
      - Lowest "large room" ceiling (2.7m vs courtroom 3.6,
        diner 3.0) — gives industrial-claustrophobic feel
      - Concrete-on-concrete material palette (vs warm
        diner / hospital sterile / office institutional)
      - Long sightlines (12m east-west axis) support
        "approach from distance" cinematics not possible
        in smaller sets

    Layout (origin at floor center, door on SOUTH wall east):
      - Floor: CONCRETE_FLOOR (light gray concrete slab) with
        WHITE PAINTED PARKING LINES delineating 8 spaces
      - Walls: STEEL_GREY_DARK (mid-dark industrial gray)
      - Ceiling: STEEL_GREY_DARK (low at 2.7m, oppressive)
      - PARKING SPACES (realistic dimensions):
        * 4 spaces per row × 2 rows = 8 spaces total
        * Each space: 2.5m wide × 5.0m deep
        * North row: y range +3.5 to +8.5 (cars nose-in toward
          north wall)
        * South row: y range -8.5 to -3.5 (cars nose-in toward
          south wall)
        * Space x boundaries: -5.0, -2.5, 0.0, +2.5, +5.0
        * White lines: 5 vertical column-boundary lines per row
          (each 0.10m wide × 5.0m long) + 1 horizontal aisle-edge
          line per row (0.10m wide × 10.0m long along x)
      - DRIVING AISLE: y range -3.5 to +3.5 = 7.0m at row
        boundaries, 6.5m clear between pillar boundaries —
        wide enough for two cars to pass in opposite directions
      - 4 concrete pillars at corners of aisle/row boundaries:
        x positions: -2.5, +2.5 (column boundaries between
        space 1-2 and space 3-4 of each row — 5m column spacing)
        y positions: -3.5, +3.5 (at the aisle/parking-row edge)
        Each pillar 0.50 × 0.50 × 2.70m (full height to ceiling)
      - Pedestrian door on south wall, offset east at x=+4
        (the stairwell-exit door — actor enters into south
        parking row at space 4 location, walks N through
        the parking row to reach the aisle)
      - EXIT sign above door (EMISSIVE_SCREEN, NB2 paints text)
      - 2 exposed ceiling pipes running along x:
        * pipe_warm at y=+1.0, z=2.55, RUSTED_METAL_WARM
          (orangey rust — the warm color anchor)
        * pipe_cool at y=-1.0, z=2.50, METAL_BRUSHED_STEEL
          (cool metal contrast)
      - 6 ceiling fluorescents in 3×2 grid over the parking
        rows (at y=±6.0, x=-3, 0, +3 — well clear of pillars
        and aisle), energy 200
      - 1 warm pendant centered over aisle at (0, 0):
        the "single light over the deal" iconic beat —
        EMISSIVE_WARM_PRACTICAL shade dropping to z=2.30,
        provides intimate warm pool of light contrasting
        the cold fluorescents

    Materials — industrial concrete vocabulary:
      - Floor: CONCRETE_FLOOR
      - Parking lines: PAPER_WHITE (white painted lines)
      - Walls: STEEL_GREY_DARK
      - Ceiling: STEEL_GREY_DARK
      - Pillars: CONCRETE_FLOOR (matches floor — feels
        like the slab extends upward)
      - Pipe (warm): RUSTED_METAL_WARM
      - Pipe (cool): METAL_BRUSHED_STEEL
      - Door: STEEL_GREY_DARK (steel security door)
      - Door trim: WALL_PAINT_OFF_WHITE (lighter trim
        for visual contrast against dark walls)
      - Door handle: METAL_BRUSHED_STEEL
      - EXIT sign: EMISSIVE_SCREEN
      - Pendant base: STEEL_GREY_DARK
      - Pendant shade: EMISSIVE_WARM_PRACTICAL

    Action zones (6):
      center_aisle_zone           — middle of aisle, the long-walk
                                    cinematic, lone-figure beat
      near_NW_pillar_zone         — west of NW pillar (in NW parking
                                    row), facing east toward aisle
                                    (emerging beat)
      near_NE_pillar_zone         — east of NE pillar (in NE parking
                                    row), facing west
      near_SW_pillar_zone         — west of SW pillar
      near_SE_pillar_zone         — east of SE pillar
      door_zone                   — at stairwell exit (in SE parking
                                    space), the arrival beat
                                    ("I came alone")

    Iconic shots:
      - Long aisle wide: camera at one end (e.g., -5.5, 0, 1.5),
        look toward opposite end. Pillars frame the aisle in
        receding perspective. Single pendant glow at center.
      - The approach: camera at center aisle, lone figure
        at far end walking toward camera, pillars passing
        in foreground
      - Behind the pillar reveal: camera at one side of
        middle pillar, actor steps out from behind pillar
        into frame (the "you weren't supposed to be here" beat)
      - Two-shot at center: camera looking down aisle from
        side, two actors meet at center under the pendant
      - Headlights sweep (NB2 animates): camera low, headlight
        beams sweep across pillars, actor silhouetted
      - Ramp arrival: camera at stairwell door, actor enters
        and surveys garage before walking forward
    """
    with AssetCollection("parking_garage") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 12.0
        D = 17.0
        H = 2.7
        WALL_T = 0.20    # thick concrete walls
        WALL_S = -D / 2    # -8.5
        WALL_N = +D / 2    # +8.5
        WALL_E = +W / 2    # +6.0
        WALL_W = -W / 2    # -6.0

        # Pillars (4 in 2x2 grid — column spacing 5m, row spacing 7m)
        PILLAR_SIZE = 0.50
        PILLAR_H = H
        PILLAR_X_POSITIONS = [-2.5, +2.5]
        PILLAR_Y_POSITIONS = [-3.5, +3.5]

        # Parking spaces — realistic dimensions
        SPACE_WIDTH    = 2.5     # space width (E-W)
        SPACE_DEPTH    = 5.0     # space depth (N-S, from aisle to wall)
        # 4 spaces per row, x boundaries at column lines:
        SPACE_X_BOUNDARIES = [-5.0, -2.5, 0.0, +2.5, +5.0]
        # Row centers (mean of aisle edge and wall):
        NORTH_ROW_Y_C = +6.0    # midpoint of y=+3.5 to +8.5
        SOUTH_ROW_Y_C = -6.0
        # Aisle edge y (front of each parking row):
        NORTH_AISLE_EDGE_Y = +3.5
        SOUTH_AISLE_EDGE_Y = -3.5

        # Parking line markings
        LINE_W = 0.10
        LINE_T = 0.005
        LINE_Z = 0.0025

        # Door (south wall, offset east — at the corner of east row)
        DOOR_X = +4.0
        DOOR_W = 1.00
        DOOR_H = 2.10

        # === MATERIALS ===
        MAT_FLOOR     = "CONCRETE_FLOOR"
        MAT_WALL      = "STEEL_GREY_DARK"
        MAT_CEILING   = "STEEL_GREY_DARK"
        MAT_PILLAR    = "CONCRETE_FLOOR"
        MAT_PIPE_WARM = "RUSTED_METAL_WARM"
        MAT_PIPE_COOL = "METAL_BRUSHED_STEEL"
        MAT_DOOR      = "STEEL_GREY_DARK"
        MAT_TRIM      = "WALL_PAINT_OFF_WHITE"
        MAT_HANDLE    = "METAL_BRUSHED_STEEL"
        MAT_EXIT_SIGN = "EMISSIVE_SCREEN"
        MAT_LINE      = "PAPER_WHITE"            # painted parking lines

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL (with door at east end) ===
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

        # === DOOR (south wall, faces north into garage) ===
        _interior_door_closed(
            "garage_pedestrian_door",
            location=(DOOR_X, WALL_S, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=0,
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === EXIT SIGN (above door) ===
        box("exit_sign",
            (0.40, 0.05, 0.20),
            (DOOR_X, WALL_S + 0.025, DOOR_H + 0.30),
            material=MAT_EXIT_SIGN)

        # === PARKING LINE MARKINGS ===
        # White painted lines on floor delineating parking spaces.
        # 4 spaces per row × 2 rows = 8 spaces total. Each space is
        # 2.5m × 5.0m (realistic US parking space). Vertical lines
        # mark column boundaries between adjacent spaces; horizontal
        # lines mark the aisle edge (front of each parking row).
        # Lines drawn at z just above floor — pillars draw over them
        # at intersection points (visually realistic: real garage
        # paint is hidden under pillar bases).
        # 5 vertical lines per row at column boundaries
        for i, lx in enumerate(SPACE_X_BOUNDARIES):
            box(f"line_N_v{i}",
                (LINE_W, SPACE_DEPTH, LINE_T),
                (lx, NORTH_ROW_Y_C, LINE_Z),
                material=MAT_LINE)
            box(f"line_S_v{i}",
                (LINE_W, SPACE_DEPTH, LINE_T),
                (lx, SOUTH_ROW_Y_C, LINE_Z),
                material=MAT_LINE)
        # 2 horizontal aisle-edge lines (front of each parking row)
        SPACES_TOTAL_W = SPACE_WIDTH * 4    # 10.0m
        box("line_N_aisle_edge",
            (SPACES_TOTAL_W, LINE_W, LINE_T),
            (0, NORTH_AISLE_EDGE_Y, LINE_Z),
            material=MAT_LINE)
        box("line_S_aisle_edge",
            (SPACES_TOTAL_W, LINE_W, LINE_T),
            (0, SOUTH_AISLE_EDGE_Y, LINE_Z),
            material=MAT_LINE)

        # === PILLARS (4 in 2x2 grid, full height — at the column
        # boundaries between space 1-2 and space 3-4 of each row,
        # at the aisle/parking-row boundary) ===
        col_labels = ['W', 'E']    # x = -2.5, +2.5
        row_labels = ['S', 'N']    # y = -3.5, +3.5
        for px, col_lbl in zip(PILLAR_X_POSITIONS, col_labels):
            for py, row_lbl in zip(PILLAR_Y_POSITIONS, row_labels):
                box(f"pillar_{row_lbl}{col_lbl}",
                    (PILLAR_SIZE, PILLAR_SIZE, PILLAR_H),
                    (px, py, PILLAR_H / 2),
                    material=MAT_PILLAR)

        # === EXPOSED CEILING PIPES (along x axis) ===
        box("pipe_warm",
            (W, 0.10, 0.10),
            (0, +1.0, 2.55),
            material=MAT_PIPE_WARM)
        box("pipe_cool",
            (W, 0.08, 0.08),
            (0, -1.0, 2.50),
            material=MAT_PIPE_COOL)

        # === LIGHTING ===
        # 6 ceiling fluorescents in 3x2 grid over the parking rows
        # (positioned at row centers y=±6, well clear of pillars
        # at y=±3.5 and the aisle)
        fluor_idx = 0
        for fx in [-3, 0, +3]:
            for fy in [-6.0, +6.0]:
                _ceiling_fluorescent(
                    f"fluor_{fluor_idx}",
                    location_xy=(fx, fy),
                    ceiling_z=H,
                    size_xy=(1.20, 0.30),
                    light_energy=200,
                )
                fluor_idx += 1
        # Single warm pendant over aisle center — the cinematic
        # "lone light over the deal" beat
        _pendant_light(
            "pendant_aisle_center",
            ceiling_xy=(0, 0),
            ceiling_z=H,
            drop_to_z=2.30,
            base_mat="STEEL_GREY_DARK",
            shade_mat="EMISSIVE_WARM_PRACTICAL",
            shade_radius=0.16,
            shade_height=0.18,
        )

        # === ACTION ZONES ===
        # center_aisle_zone — middle of garage, the lone-figure
        # / approach / clandestine-meeting beat
        action_zone(
            ac, "center_aisle_zone",
            (0, 0, 0),
            facing_deg=180,    # facing south toward exit
            archetype_tags=[
                "single_close", "in_garage_aisle",
                "the_long_walk_through_garage",
                "approaching_through_pillars",
                "the_lone_figure_in_aisle",
                "the_clandestine_meeting_position",
                "echoing_footsteps",
                "under_the_lone_pendant_light",
                "the_briefcase_exchange_position",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.30,
        )

        # 4 corner-pillar zones — pillars now at (±2.5, ±3.5)
        # Actor stands ~1m west or east of pillar (in the parking
        # row, near the aisle/row boundary), facing the aisle/pillar
        corner_pillar_specs = [
            ("near_NW_pillar_zone", -3.5, +3.5, 90,
             "northwest", "west_of_pillar_facing_east"),
            ("near_NE_pillar_zone", +3.5, +3.5, 270,
             "northeast", "east_of_pillar_facing_west"),
            ("near_SW_pillar_zone", -3.5, -3.5, 90,
             "southwest", "west_of_pillar_facing_east"),
            ("near_SE_pillar_zone", +3.5, -3.5, 270,
             "southeast", "east_of_pillar_facing_west"),
        ]
        for zone_name, zx, zy, fdeg, corner_lbl, position_lbl in \
                corner_pillar_specs:
            action_zone(
                ac, zone_name,
                (zx, zy, 0),
                facing_deg=fdeg,
                archetype_tags=[
                    "single_close", "next_to_pillar",
                    f"behind_{corner_lbl}_pillar",
                    f"{position_lbl}",
                    "obscured_by_pillar",
                    "the_emerging_from_behind_pillar_beat",
                    "the_hiding_position",
                    "the_pillar_pursuit_cover",
                    "weapons_drawn_at_pillar",
                ],
                valid_yaw_arc=[0, 360],
                footprint_radius=0.25,
            )

        # door_zone — at stairwell exit
        action_zone(
            ac, "door_zone",
            (DOOR_X, WALL_S + 0.50, 0),
            facing_deg=0,    # facing north into garage
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "entering_garage", "leaving_garage",
                "the_stairwell_exit_door",
                "the_arrival_at_meeting",
                "I_came_alone_position",
                "scanning_garage_before_advancing",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.30,
        )

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("aisle_center", (0, 0, 0))
        ac.snap("aisle_center_under_pendant", (0, 0, 0))
        for px, col_lbl in zip(PILLAR_X_POSITIONS, col_labels):
            for py, row_lbl in zip(PILLAR_Y_POSITIONS, row_labels):
                ac.snap(f"pillar_{row_lbl}{col_lbl}_top",
                        (px, py, PILLAR_H))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -7.00, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 17.00 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -7.00, 1.5))
        ac.snap("anchor_target_wall_north", (0, 8.50, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 7.00, 1.5))
        ac.snap("anchor_target_wall_south", (0, -8.50, 1.5))

        ac.snap("anchor_cam_wall_east", (-4.50, 0, 1.5))
        ac.snap("anchor_target_wall_east", (6.00, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (4.50, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-6.00, 0, 1.5))
