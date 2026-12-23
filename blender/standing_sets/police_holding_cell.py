"""
standing_sets/police_holding_cell.py
====================================
Standing set builder for police_holding_cell.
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


@register_set("police_holding_cell")
def build_police_holding_cell():
    """Police holding cell + corridor — 5.0m × 3.5m × 2.7m. The
    "thrown in the cell" set: small cell with concrete bench and
    stainless steel toilet/sink combo, separated from a narrow
    corridor by vertical iron bars. Distinct vocabulary from prison
    cells (which are longer-stay, more residential) — holding cells
    are temporary, harsh, dehumanizing by design.

    Layout (origin at floor center, long axis east-west):
      - Cell occupies the EAST 3m (x=-0.5..+2.5)
      - Corridor occupies the WEST 2m (x=-2.5..-0.5)
      - Vertical iron bars at x=-0.5 separate cell from corridor;
        bars run the full 3.5m N-S extent of the room
      - Concrete wall ABOVE bars (z=2.30..H) closes the cell at top
      - Concrete bench along the cell's north wall (2.0m long,
        suitable for sitting or curled-up lying)
      - Stainless steel toilet/sink combo unit in the cell's SE corner
        (the iconic open-plan jail fixture; NB2 paints toilet + sink
        + plumbing details from the unified silver block)
      - Officer entry door on south wall in corridor portion at
        x=-1.5 — for "officer enters corridor, walks to cell"
        sequences

    Materials — fully institutional, no warmth:
      - Floor: CONCRETE_FLOOR (raw concrete, no covering)
      - Walls: WALL_PAINT_INSTITUTIONAL_GREEN (the same paint as
        the interrogation room — same color signaling the same
        bureaucratic chain of custody, but no soft furnishings to
        absorb it)
      - Bars + bench: STEEL_GREY_DARK and CONCRETE_FLOOR
        respectively
      - Toilet combo: METAL_BRUSHED_STEEL
      - Lighting: 2 caged ceiling fluorescents (cell + corridor),
        energy 300 — harsh, cold, no daylight (basement of the
        precinct, no windows)

    Action zones (5) — the cinematic vocabulary of holding-cell beats:
      prisoner_at_bars_zone     — inside cell, gripping bars,
                                  "let me out!", talking through bars
      prisoner_on_bench_zone    — sitting on bench: head in hands,
                                  slouched, curled-up lying down,
                                  thinking
      prisoner_pacing_zone      — middle of cell, pacing, thinking
      officer_at_bars_zone      — corridor side at bars: interrogating
                                  through bars, lawyer consulting,
                                  delivering news
      officer_in_corridor_zone  — mid-corridor, "officer walking past
                                  cells", arriving at the cell

    The mirror pairing of prisoner_at_bars_zone and officer_at_bars_zone
    enables the canonical "two-shot through bars" composition: one
    actor inside cell at bars, one in corridor at bars, both at the
    same Y position. Camera positioned to one side of the bars frames
    both characters with the iron bars visually between them.

    Cinematic shots this set is built for:
      - Two-shot through bars: camera at (+1.50, 0, 1.50) looking
        west, prisoner gripping bars in foreground (inside), officer
        beyond bars in corridor, the bars cutting the frame vertically
      - Wide cell interior: camera at the bars looking east into
        the cell, prisoner on bench, toilet visible in corner, the
        full cramped horror of confinement
      - Corridor shot: camera at the south door looking north up
        corridor, cell visible to the right through bars
      - Claustrophobic POV: camera inside cell at prisoner-eye-height,
        bars filling foreground, suggestion of corridor beyond
      - Top-down isolation: camera high in cell looking down at
        prisoner alone on bench, bench taking up tiny portion of frame
    """
    with AssetCollection("police_holding_cell") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 5.0
        D = 3.5
        H = 2.7
        WALL_T = 0.10
        WALL_S = -D / 2     # -1.75
        WALL_N = +D / 2     # +1.75
        WALL_E = +W / 2     # +2.50 (back of cell)
        WALL_W = -W / 2     # -2.50 (back of corridor)

        # Bars wall (between cell and corridor)
        BARS_X = -0.50
        BARS_HEIGHT = 2.20    # bars go up to 2.20; concrete above

        # Officer entry door (south wall, in corridor portion)
        DOOR_X = -1.50
        DOOR_W = 0.85
        DOOR_H = 2.10

        # Cell bench (along north wall)
        BENCH_X_C = +1.30
        BENCH_W   = 2.00      # length E-W
        BENCH_D   = 0.40      # depth N-S (against wall)
        BENCH_H   = 0.45
        BENCH_Y_C = WALL_N - BENCH_D / 2 - 0.001    # 1.549 (against N wall)

        # Toilet/sink combo (SE corner of cell)
        TOILET_X  = +2.00
        TOILET_Y  = -1.30
        TOILET_W  = 0.50
        TOILET_D  = 0.55
        TOILET_H  = 0.85

        # === MATERIALS ===
        MAT_FLOOR    = "CONCRETE_FLOOR"
        MAT_WALL     = "WALL_PAINT_INSTITUTIONAL_GREEN"
        MAT_CEILING  = "WALL_PAINT_OFF_WHITE"
        MAT_BARS     = "STEEL_GREY_DARK"
        MAT_BENCH    = "CONCRETE_FLOOR"
        MAT_TOILET   = "METAL_BRUSHED_STEEL"
        MAT_DOOR     = "STEEL_GREY_DARK"
        MAT_TRIM     = "STEEL_GREY_DARK"
        MAT_HANDLE   = "METAL_BRUSHED_STEEL"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL ===
        # Cell portion (continuous, no door on cell side)
        cell_S_w = WALL_E - BARS_X
        _wall_box("wall_S_cell",
                  (cell_S_w, WALL_T, H),
                  ((BARS_X + WALL_E) / 2, WALL_S - WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))
        # Corridor portion (with officer door cutout)
        d_half = DOOR_W / 2
        for label, (x0, x1) in [
            ('W', (WALL_W, DOOR_X - d_half)),
            ('E', (DOOR_X + d_half, BARS_X)),
        ]:
            seg_w = x1 - x0
            if seg_w <= 0.001: continue
            _wall_box(f"wall_S_corr_{label}",
                      (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_S - WALL_T / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="south", wall_normal=(0, +1, 0))
        # Lintel above officer door
        s_lintel_h = H - DOOR_H
        _wall_box("wall_S_lintel",
                  (DOOR_W, WALL_T, s_lintel_h),
                  (DOOR_X, WALL_S - WALL_T / 2,
                   DOOR_H + s_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))

        # === NORTH WALL (solid, full extent) ===
        _wall_box("wall_N",
                  (W, WALL_T, H),
                  (0, WALL_N + WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))

        # === EAST WALL (back of cell, solid) ===
        _wall_box("wall_E",
                  (WALL_T, D, H),
                  (WALL_E + WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))

        # === WEST WALL (back of corridor, solid) ===
        _wall_box("wall_W",
                  (WALL_T, D, H),
                  (WALL_W - WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))

        # === OFFICER ENTRY DOOR (south wall, corridor portion) ===
        _interior_door_closed(
            "officer_door",
            location=(DOOR_X, WALL_S, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=0,    # faces north, into corridor
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === BARS WALL (between cell and corridor) ===
        _vertical_bars_wall(
            "bars",
            location_xy_center=(BARS_X, 0),
            axis='y',
            wall_length=D,
            height=BARS_HEIGHT,
            mat_bars=MAT_BARS,
        )
        # Concrete wall above bars (z=BARS_HEIGHT + rail_thickness to ceiling)
        # Bars helper rail thickness is 0.10, so concrete starts at z=2.30
        ABOVE_BARS_Z0 = BARS_HEIGHT + 0.10    # 2.30
        above_bars_h = H - ABOVE_BARS_Z0
        _wall_box("bars_concrete_above",
                  (WALL_T, D, above_bars_h),
                  (BARS_X, 0, ABOVE_BARS_Z0 + above_bars_h / 2),
                  material=MAT_WALL,
                  wall_id="bars_partition", wall_normal=(+1, 0, 0))

        # === CONCRETE BENCH (north wall of cell) ===
        box("bench",
            (BENCH_W, BENCH_D, BENCH_H),
            (BENCH_X_C, BENCH_Y_C, BENCH_H / 2),
            material=MAT_BENCH)

        # === TOILET/SINK COMBO (SE corner of cell) ===
        # Single stainless steel block; NB2 paints the bowl, sink
        # basin, faucet, push-button, and plumbing details
        box("toilet_combo",
            (TOILET_W, TOILET_D, TOILET_H),
            (TOILET_X, TOILET_Y, TOILET_H / 2),
            material=MAT_TOILET)

        # === LIGHTING ===
        # 2 caged ceiling fluorescents — one over cell, one over corridor
        for tag, cx, cy in [
            ('cell', +1.0, 0.0),
            ('corr', -1.5, 0.0),
        ]:
            _ceiling_fluorescent(
                f"fluor_{tag}",
                location_xy=(cx, cy),
                ceiling_z=H,
                size_xy=(0.80, 0.30),
                light_energy=300,
            )

        # === ACTION ZONES ===

        # prisoner_at_bars_zone — inside cell, gripping bars
        action_zone(
            ac, "prisoner_at_bars_zone",
            (BARS_X + 0.40, 0, 0),
            facing_deg=270,    # faces west, toward bars/corridor
            archetype_tags=[
                "single_close", "at_bars", "prisoner_position",
                "gripping_bars", "let_me_out_pose",
                "shouting_through_bars", "head_pressed_to_bars",
                "talking_through_bars",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # prisoner_on_bench_zone — sitting on the concrete bench
        action_zone(
            ac, "prisoner_on_bench_zone",
            (BENCH_X_C, BENCH_Y_C, BENCH_H),
            facing_deg=180,    # faces south, away from north wall
            archetype_tags=[
                "single_seated", "on_bench", "prisoner_position",
                "head_in_hands", "waiting_in_cell", "slouched",
                "lying_down_curled", "thinking",
                "praying", "broken_pose",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # prisoner_pacing_zone — middle of cell
        action_zone(
            ac, "prisoner_pacing_zone",
            (1.0, 0, 0),
            facing_deg=270,
            archetype_tags=[
                "single_standing", "pacing", "prisoner_position",
                "in_middle_of_cell", "thinking_through_options",
                "staring_at_wall", "frustrated",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # officer_at_bars_zone — corridor side at bars, mirror of
        # prisoner_at_bars_zone for through-bars two-shots
        action_zone(
            ac, "officer_at_bars_zone",
            (BARS_X - 0.40, 0, 0),
            facing_deg=90,    # faces east, toward cell
            archetype_tags=[
                "single_close", "at_bars_outside", "officer_position",
                "talking_to_prisoner", "delivering_news",
                "lawyer_consulting", "interrogating_through_bars",
                "two_shot_through_bars",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # officer_in_corridor_zone — mid-corridor, walking past
        action_zone(
            ac, "officer_in_corridor_zone",
            (-1.5, 0, 0),
            facing_deg=0,
            archetype_tags=[
                "single_traversing", "walking_corridor",
                "officer_position", "walking_past_cells",
                "officer_arriving_at_cell", "checking_on_prisoner",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("bench_C", (BENCH_X_C, BENCH_Y_C, BENCH_H))
        ac.snap("bench_W", (BENCH_X_C - 0.60, BENCH_Y_C, BENCH_H))
        ac.snap("bench_E", (BENCH_X_C + 0.60, BENCH_Y_C, BENCH_H))
        ac.snap("toilet_top", (TOILET_X, TOILET_Y, TOILET_H))
        ac.snap("at_bars_inside", (BARS_X + 0.05, 0, 1.20))
        ac.snap("at_bars_outside", (BARS_X - 0.05, 0, 1.20))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -0.58, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 3.50 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -0.58, 1.5))
        ac.snap("anchor_target_wall_north", (0, 1.75, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 0.58, 1.5))
        ac.snap("anchor_target_wall_south", (0, -1.75, 1.5))

        ac.snap("anchor_cam_wall_east", (-1.00, 0, 1.5))
        ac.snap("anchor_target_wall_east", (2.50, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (1.00, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-2.50, 0, 1.5))
