"""
standing_sets/prison_cell.py
============================
Standing set builder for prison_cell.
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


@register_set("prison_cell")
def build_prison_cell():
    """Prison cell — 2.5m × 3.5m × 2.7m. Single tight permanent
    incarceration cell: concrete floor, institutional-green walls,
    bunk bed (bottom + top) along east wall with ladder, stainless
    steel toilet-sink combo in NW corner, vertical steel bars
    spanning the entire south wall as the cell's only "opening" to
    the outside corridor.

    Cinematic vocabulary:
      - The arrival beat — new inmate enters cell, bars slam shut
        behind them, the camera lingers on the closing door
      - The lying-on-bunk staring-at-ceiling beat — existential
        despair, sleepless planning, the long night in prison
      - Gripping the bars looking out — the iconic "freedom
        denied" pose, calling to the corridor, defiance
      - The cellmate conversation — one inmate on top bunk
        speaking down to the other on bottom (or vice versa)
      - The broken man at the sink — washing face, looking at
        self in (NB2-painted) reflection over the steel basin
      - Pacing the cell — measuring its length back and forth
      - The shakedown — guard searches cell while inmate
        stands at bars
      - The note passing — between cells through bars
      - The contraband-hidden-in-mattress moment

    Distinguished from existing sets:
      - vs police_holding_cell (5.0×3.5m, just a bench):
        TEMPORARY vs PERMANENT, bench-only vs bunk-toilet-bars,
        relatively spacious vs tight (2.5m wide). Holding cell
        is "you'll be out by morning"; prison cell is "this is
        your home now".
      - vs hospital_patient_room: institutional but harsh and
        carceral, not medical. Bars vs door, no medical equipment.
      - First set with VERTICAL STEEL BARS as a wall element,
        first set with a BUNK BED (two stacked sleeping levels).

    Layout (origin at floor center, bars on SOUTH wall):
      - Floor: CONCRETE_FLOOR (light gray concrete slab)
      - Walls (N, E, W): WALL_PAINT_INSTITUTIONAL_GREEN
        (sickly pale green — the iconic institutional/
        carceral interior color)
      - Ceiling: WALL_PAINT_INSTITUTIONAL_GREEN
      - SOUTH WALL = BARS (no solid wall):
        * 17 vertical steel bars spanning x=-1.20 to +1.20,
          spaced ~0.15m apart, each cylinder 0.025m radius
          × 2.70m height (full ceiling)
        * Top horizontal frame at z=H-0.03 (steel beam)
        * Bottom horizontal frame at z=0.03 (steel sill)
        * Material: STEEL_GREY_DARK
        * NB2 paints: which bars form the door, the locking
          mechanism, the hallway beyond, other cells across
      - BUNK BED in NE corner against E and N walls:
        * x range +0.40 to +1.25 (depth 0.85m — single bunk)
        * y range -0.30 to +1.70 (length 2.0m — head against
          north wall, foot facing south toward bars)
        * Bottom bunk frame at z=0.40, mattress surface z=0.55
        * Top bunk frame at z=1.40, mattress surface z=1.55
        * 1.0m gap between bunks (sit-up clearance on bottom)
        * Top-to-ceiling: 1.15m (sit-up clearance on top)
        * 2 vertical support posts at south end
        * Footboards at south end (bottom + top)
        * Pillows at north end (against the wall)
        * Material: STEEL_GREY_DARK frame + FABRIC_NEUTRAL
          mattress + PAPER_WHITE pillow
      - LADDER at south end of bunk, west side:
        * 2 vertical rails + 4 rungs at z=0.30, 0.65, 1.00, 1.35
        * Material: STEEL_GREY_DARK
      - STAINLESS STEEL TOILET-SINK COMBO in NW corner:
        * x range -1.25 to -0.65 (depth 0.60m from west wall)
        * y range +1.20 to +1.70 (width 0.50m against north wall)
        * Height 0.85m
        * Recessed sink basin indication on top
        * Toilet bowl indication on south face
        * Material: METAL_BRUSHED_STEEL (the iconic stainless
          jail commode — toilet on bottom, sink integrated
          on top, single welded unit)
      - 1 ceiling fluorescent panel centered (cool institutional
        light, lower energy 200 — the oppressive sterile feel)

    Materials — institutional carceral vocabulary:
      - Floor: CONCRETE_FLOOR
      - Walls: WALL_PAINT_INSTITUTIONAL_GREEN
      - Ceiling: WALL_PAINT_INSTITUTIONAL_GREEN
      - Bunk frame, posts, ladder, footboards: STEEL_GREY_DARK
      - Mattresses: FABRIC_NEUTRAL (NB2 paints thin gray prison
        mattress with stripes / institutional pattern)
      - Pillows: PAPER_WHITE (rough prison-issue pillow)
      - Toilet-sink combo: METAL_BRUSHED_STEEL
      - Bars (vertical + horizontal frame): STEEL_GREY_DARK
      - Fluorescent panel: EMISSIVE_FLUORESCENT

    Action zones (6):
      bottom_bunk_lying_zone  — actor lying on bottom mattress
                                staring up at top bunk slats
                                (the existential despair pose,
                                unable to sleep)
      bottom_bunk_sitting_zone — actor sitting on south edge of
                                bottom bunk facing south toward
                                bars (the pondering-freedom pose,
                                first day in prison beat)
      top_bunk_lying_zone     — actor lying on top bunk staring
                                at ceiling (planning escape, the
                                long night)
      bars_zone               — actor at south bars facing them
                                (gripping bars, looking out, the
                                iconic prison silhouette beat,
                                calling to corridor)
      toilet_zone             — actor at toilet-sink, facing
                                north (washing face, looking at
                                NB2-painted reflection — the
                                broken man at sink pose)
      center_zone             — actor standing in middle of cell
                                (pacing, the arrival beat,
                                surveying their new home)

    Iconic shots:
      - Through-the-bars wide: camera in hallway south of cell
        looking north through bars at bunk + toilet — the
        "looking into the cage" master shot
      - Reverse through bars: camera inside cell at bars
        looking south through bars to (NB2-painted) corridor
        — the "looking out" subjective shot
      - Bunk-level low: camera at bottom bunk z=0.55 looking
        south, foot of bunk + bars receding to corridor
      - Top-bunk POV: camera at top bunk z=1.55 looking down
        across cell at bottom bunk and toilet
      - Pacing wide: camera at NW corner above toilet, looking
        SE across cell to bars
      - The bars slam: tight on bars from inside, the moment
        they close (NB2 paints motion + clang)
    """
    with AssetCollection("prison_cell") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 2.5
        D = 3.5
        H = 2.7
        WALL_T = 0.10
        WALL_S = -D / 2    # -1.75 (this is the BARS side)
        WALL_N = +D / 2    # +1.75
        WALL_E = +W / 2    # +1.25
        WALL_W = -W / 2    # -1.25

        # Bunk bed (NE corner, against E and N walls)
        BUNK_W = 0.85          # along x (depth from east wall)
        BUNK_L = 2.00          # along y (length)
        BUNK_X_C = WALL_E - BUNK_W / 2     # +0.825
        BUNK_Y_C = WALL_N - BUNK_L / 2     # +0.75
        BUNK_BOT_FRAME_Z = 0.40
        BUNK_BOT_MATT_TOP_Z = 0.55
        BUNK_TOP_FRAME_Z = 1.40
        BUNK_TOP_MATT_TOP_Z = 1.55

        # Toilet-sink combo (NW corner)
        TOILET_D = 0.60        # along x (depth from west wall)
        TOILET_W = 0.50        # along y (width along north wall)
        TOILET_H = 0.85
        TOILET_X_C = WALL_W + TOILET_D / 2    # -0.95
        TOILET_Y_C = WALL_N - TOILET_W / 2    # +1.50

        # Bars on south wall
        BAR_RADIUS = 0.025
        BAR_X_W = -1.20
        BAR_X_E = +1.20
        BAR_COUNT = 17

        # Ladder (south end of bunk, west side)
        # Ladder (west of bunk's south end — rails just west of bunk
        # so they don't pierce the mattress geometry visually)
        LADDER_X = BUNK_X_C - BUNK_W / 2 - 0.02       # +0.38
        LADDER_RAIL_S_Y = -0.10
        LADDER_RAIL_N_Y = +0.10

        # === MATERIALS ===
        MAT_FLOOR        = "CONCRETE_FLOOR"
        MAT_WALL         = "WALL_PAINT_INSTITUTIONAL_GREEN"
        MAT_CEILING      = "WALL_PAINT_INSTITUTIONAL_GREEN"
        MAT_BUNK_FRAME   = "STEEL_GREY_DARK"
        MAT_MATTRESS     = "FABRIC_NEUTRAL"
        MAT_PILLOW       = "PAPER_WHITE"
        MAT_TOILET_SINK  = "METAL_BRUSHED_STEEL"
        MAT_TOILET_DARK  = "STEEL_GREY_DARK"  # for sink basin recess
        MAT_BARS         = "STEEL_GREY_DARK"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOLID WALLS (N, E, W — south is bars only) ===
        _wall_box("wall_N", (W, WALL_T, H),
                  (0, WALL_N + WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))
        _wall_box("wall_E", (WALL_T, D, H),
                  (WALL_E + WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))
        _wall_box("wall_W", (WALL_T, D, H),
                  (WALL_W - WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))

        # === BARS on SOUTH wall ===
        # Top horizontal frame (steel beam at top of bars)
        box("bars_top_frame",
            (W, 0.06, 0.06),
            (0, WALL_S - 0.03, H - 0.03),
            material=MAT_BARS)
        # Bottom horizontal frame (steel sill)
        box("bars_bot_frame",
            (W, 0.06, 0.06),
            (0, WALL_S - 0.03, 0.03),
            material=MAT_BARS)
        # Vertical bars (17 bars at ~0.15m spacing)
        for i in range(BAR_COUNT):
            x = BAR_X_W + (BAR_X_E - BAR_X_W) * i / (BAR_COUNT - 1)
            cylinder(f"bar_v{i:02d}",
                     radius=BAR_RADIUS,
                     height=H,
                     location=(x, WALL_S - 0.03, H / 2),
                     segments=12,
                     material=MAT_BARS)

        # === BUNK BED ===
        # Bottom bunk frame slab (under mattress)
        box("bunk_bot_frame",
            (BUNK_W, BUNK_L, 0.10),
            (BUNK_X_C, BUNK_Y_C, BUNK_BOT_FRAME_Z + 0.05),
            material=MAT_BUNK_FRAME)
        # Bottom mattress
        box("bunk_bot_mattress",
            (BUNK_W - 0.05, BUNK_L - 0.05, 0.15),
            (BUNK_X_C, BUNK_Y_C,
             BUNK_BOT_MATT_TOP_Z - 0.075),
            material=MAT_MATTRESS)
        # Bottom pillow (north end, against wall)
        box("bunk_bot_pillow",
            (BUNK_W - 0.20, 0.40, 0.08),
            (BUNK_X_C, BUNK_Y_C + BUNK_L / 2 - 0.25,
             BUNK_BOT_MATT_TOP_Z + 0.04),
            material=MAT_PILLOW)
        # Top bunk frame slab
        box("bunk_top_frame",
            (BUNK_W, BUNK_L, 0.10),
            (BUNK_X_C, BUNK_Y_C, BUNK_TOP_FRAME_Z + 0.05),
            material=MAT_BUNK_FRAME)
        # Top mattress
        box("bunk_top_mattress",
            (BUNK_W - 0.05, BUNK_L - 0.05, 0.15),
            (BUNK_X_C, BUNK_Y_C,
             BUNK_TOP_MATT_TOP_Z - 0.075),
            material=MAT_MATTRESS)
        # Top pillow
        box("bunk_top_pillow",
            (BUNK_W - 0.20, 0.40, 0.08),
            (BUNK_X_C, BUNK_Y_C + BUNK_L / 2 - 0.25,
             BUNK_TOP_MATT_TOP_Z + 0.04),
            material=MAT_PILLOW)
        # Support posts at south end of bunk (top bunk needs posts)
        for tag, px in [
            ('SW', BUNK_X_C - BUNK_W / 2 + 0.025),
            ('SE', BUNK_X_C + BUNK_W / 2 - 0.025),
        ]:
            box(f"bunk_post_{tag}",
                (0.05, 0.05, 1.65),
                (px, BUNK_Y_C - BUNK_L / 2 + 0.025, 0.825),
                material=MAT_BUNK_FRAME)
        # Footboards at south end of each bunk level
        for tag, z in [('bot', BUNK_BOT_MATT_TOP_Z),
                       ('top', BUNK_TOP_MATT_TOP_Z)]:
            box(f"bunk_foot_{tag}",
                (BUNK_W, 0.05, 0.20),
                (BUNK_X_C,
                 BUNK_Y_C - BUNK_L / 2 + 0.025,
                 z + 0.10),
                material=MAT_BUNK_FRAME)

        # === LADDER (west of bunk south end — rails just outside
        # bunk's x-footprint so they don't pierce the mattress) ===
        for tag, ly in [('S', LADDER_RAIL_S_Y),
                        ('N', LADDER_RAIL_N_Y)]:
            box(f"ladder_rail_{tag}",
                (0.04, 0.04, 1.55),
                (LADDER_X, ly, 0.775),
                material=MAT_BUNK_FRAME)
        for i, z in enumerate([0.30, 0.65, 1.00, 1.35]):
            box(f"ladder_rung_{i}",
                (0.04, LADDER_RAIL_N_Y - LADDER_RAIL_S_Y, 0.04),
                (LADDER_X,
                 (LADDER_RAIL_S_Y + LADDER_RAIL_N_Y) / 2,
                 z),
                material=MAT_BUNK_FRAME)

        # === STAINLESS TOILET-SINK COMBO (NW corner) ===
        # Main body
        box("toilet_sink_body",
            (TOILET_D, TOILET_W, TOILET_H),
            (TOILET_X_C, TOILET_Y_C, TOILET_H / 2),
            material=MAT_TOILET_SINK)
        # Sink basin recess on top (slightly darker rectangle
        # indicating sink basin — NB2 paints faucet, drain)
        box("toilet_sink_basin_top",
            (TOILET_D - 0.20, TOILET_W - 0.20, 0.04),
            (TOILET_X_C, TOILET_Y_C, TOILET_H + 0.02),
            material=MAT_TOILET_DARK)
        # Toilet bowl indicator on south face (cutout box —
        # NB2 paints the bowl opening details)
        box("toilet_bowl_front",
            (0.30, 0.04, 0.20),
            (TOILET_X_C,
             TOILET_Y_C - TOILET_W / 2 - 0.02,
             0.30),
            material=MAT_TOILET_DARK)

        # === LIGHTING ===
        # Single ceiling fluorescent in middle of cell (cool
        # institutional light, lower energy for oppressive feel)
        _ceiling_fluorescent("cell_light",
                             location_xy=(0, 0),
                             ceiling_z=H,
                             size_xy=(0.80, 0.30),
                             light_energy=200)

        # === ACTION ZONES ===

        # bottom_bunk_lying_zone — lying on bottom mattress
        action_zone(ac, "bottom_bunk_lying_zone",
                    (BUNK_X_C, BUNK_Y_C, BUNK_BOT_MATT_TOP_Z),
                    facing_deg=0,
                    archetype_tags=[
                        "single_lying", "on_bottom_bunk",
                        "lying_staring_at_top_bunk_slats",
                        "the_existential_despair_pose",
                        "unable_to_sleep_in_cell",
                        "the_long_night_in_prison",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.20)

        # bottom_bunk_sitting_zone — sitting on south edge of
        # bottom bunk facing south toward bars
        action_zone(ac, "bottom_bunk_sitting_zone",
                    (BUNK_X_C,
                     BUNK_Y_C - BUNK_L / 2 - 0.15,
                     BUNK_BOT_MATT_TOP_Z),
                    facing_deg=180,
                    archetype_tags=[
                        "single_seated", "on_bunk_edge",
                        "sitting_on_bunk_facing_bars",
                        "the_pondering_freedom_pose",
                        "the_first_day_in_prison_beat",
                        "the_visitor_just_left_pose",
                        "head_in_hands_on_bunk",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # top_bunk_lying_zone — lying on top bunk
        action_zone(ac, "top_bunk_lying_zone",
                    (BUNK_X_C, BUNK_Y_C, BUNK_TOP_MATT_TOP_Z),
                    facing_deg=0,
                    archetype_tags=[
                        "single_lying", "on_top_bunk",
                        "lying_staring_at_ceiling",
                        "the_planning_escape_pose",
                        "talking_down_to_cellmate_below",
                        "the_long_night_in_prison",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.20)

        # bars_zone — at south bars looking out
        action_zone(ac, "bars_zone",
                    (0, WALL_S + 0.45, 0),
                    facing_deg=180,
                    archetype_tags=[
                        "single_close", "at_prison_bars",
                        "gripping_the_bars_looking_out",
                        "the_iconic_prison_bars_silhouette",
                        "the_defiant_intimidating_pose",
                        "calling_to_someone_in_corridor",
                        "the_freedom_denied_beat",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # toilet_zone — at toilet-sink facing north
        action_zone(ac, "toilet_zone",
                    (-0.85, +0.85, 0),
                    facing_deg=0,
                    archetype_tags=[
                        "single_close", "at_toilet_sink",
                        "washing_face_at_steel_basin",
                        "looking_at_self_in_reflection",
                        "the_broken_man_at_sink_pose",
                        "splashing_water_on_face",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # center_zone — pacing in middle of cell
        action_zone(ac, "center_zone",
                    (0, 0, 0),
                    facing_deg=0,
                    archetype_tags=[
                        "single_close", "standing_in_cell",
                        "pacing_the_cell_back_and_forth",
                        "the_arrival_in_new_cell_beat",
                        "surveying_my_new_home",
                        "the_just_arrived_inmate_pose",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("bottom_bunk_top",
                (BUNK_X_C, BUNK_Y_C, BUNK_BOT_MATT_TOP_Z))
        ac.snap("top_bunk_top",
                (BUNK_X_C, BUNK_Y_C, BUNK_TOP_MATT_TOP_Z))
        ac.snap("toilet_top",
                (TOILET_X_C, TOILET_Y_C, TOILET_H))
        ac.snap("cell_center_floor", (0, 0, 0))
        ac.snap("bars_face_center", (0, WALL_S, 1.5))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -0.58, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 3.50 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -0.58, 1.5))
        ac.snap("anchor_target_wall_north", (0, 1.75, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 0.58, 1.5))
        ac.snap("anchor_target_wall_south", (0, -1.75, 1.5))

        ac.snap("anchor_cam_wall_east", (-0.41, 0, 1.5))
        ac.snap("anchor_target_wall_east", (1.25, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (0.41, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-1.25, 0, 1.5))
