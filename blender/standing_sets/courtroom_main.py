"""
standing_sets/courtroom_main.py
===============================
Standing set builder for courtroom_main.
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


@register_set("courtroom_main")
def build_courtroom_main():
    """Main courtroom — 9.0m × 12.0m × 3.6m. The legal-drama anchor:
    the judge's bench, the witness stand, the jury box, the counsel
    tables, the lectern, the bar, the gallery. One of the most
    cinematically iconic interior spaces in film and television.

    Distinguished from every other set in the corpus by:
      - Substantially TALLER ceiling (3.6m vs typical 2.7m) — the
        institutional gravitas of a hall of justice
      - Hierarchical staging: judge elevated on a 0.30m platform,
        bench front 1.40m tall — judge looks DOWN on the proceedings
      - Bilateral symmetry: defense and prosecution mirror each
        other across the center aisle
      - The bar itself: the low railing at y=-1.0 dividing the
        well of the court from the public gallery, with a gate gap
        in the center — a literal architectural feature with deep
        narrative weight ("approach the bench", "members of the
        bar")
      - Wood-paneled formality: WOOD_DARK throughout the formal
        furniture vs WOOD_MEDIUM floor and pews — a more
        tonally-rich material palette than the institutional
        white-and-steel of hospital sets

    Layout (origin at floor center, long axis north-south, judge at
    NORTH, gallery at SOUTH):
      - JUDGE'S BENCH at north end: 3m wide × 1m deep raised
        platform (z=0 to 0.30); bench front (paneled wall, 1.40m
        tall) faces south into the courtroom; bench top (slim slab
        with slight south overhang) at z=1.42; judge's high-back
        executive chair on platform behind, head visible above
        bench front when seated
      - PLATFORM extends from bench to north wall, providing
        judge's walking area
      - WITNESS STAND immediately east of bench (NE area):
        chair facing south with a 0.80m partition in front and
        small writing surface, the half-hidden witness look
      - JURY BOX along east wall: 8 chairs in 2 rows of 4
        (front row at x=+3.5, back row at x=+4.0), all facing
        WEST into the well; low partition wall at x=+3.0
        between jury and well
      - COUNSEL TABLES symmetric in the well: defense at
        x=-1.5, prosecution at x=+1.5; each 1.5m × 0.8m with
        2 chairs facing north
      - LECTERN centered between counsel tables and bench,
        where attorneys argue from
      - BAR at y=-1.0 (E-W railing), 0.90m tall, with a 1m
        gate gap in the center
      - GALLERY: 4 rows of pews × 2 sides flanking a 1.5m
        central aisle; pews face north toward bench
      - PUBLIC ENTRY: south wall centered, 1.50m wide × 2.20m
        tall (the wide doors of a courthouse)
      - CHAMBERS DOOR: north wall offset west (x=-3.5), where
        judge enters from chambers

    Materials — wood-paneled formality:
      - Floor: WOOD_MEDIUM (parquet)
      - Walls + ceiling: WALL_PAINT_OFF_WHITE
      - Bench, witness stand, counsel tables, lectern, bar,
        doors: WOOD_DARK (the gravitas)
      - Pews: WOOD_MEDIUM (matches floor, distinguishes from
        the formal furniture)
      - Jury chairs: STEEL_GREY_DARK frame + FABRIC_NEUTRAL
        seat (functional courthouse seating)
      - Counsel chairs + judge's chair + witness chair:
        WOOD_DARK frame + FABRIC_NEUTRAL seat (formal
        upholstered chairs)
      - Lighting: 6 ceiling fluorescents in 3x2 grid, energy
        400 (compensating for the taller ceiling)

    Action zones (11) — the full courtroom cinematic vocabulary:
      judge_bench_zone           — judge in chair, banging gavel,
                                   ruling, observing proceedings
      witness_stand_zone         — witness in chair, testifying,
                                   under cross-examination
      lectern_zone               — attorney at lectern, opening
                                   statement, closing argument,
                                   examining witness
      defense_table_zone         — defense attorney/defendant at
                                   west table
      prosecution_table_zone     — prosecutor at east table
      jury_front_zone            — front-row juror (foreperson
                                   reading verdict, jurors react)
      jury_back_zone             — back-row juror (group reaction
                                   shots from jury)
      gallery_front_zone         — west front pew (the family,
                                   the press, the witnesses)
      well_pacing_zone           — attorney pacing east of center,
                                   facing the jury — the iconic
                                   cross-examination position
      public_entry_zone          — at south entry, the audience
                                   arrives, defendant brought in
      chambers_door_zone         — at chambers door, judge enters
                                   "ALL RISE!"

    Iconic shots this set is built for:
      - Wide establishing: low angle from public_entry looking
        north up the aisle, bench rising imposingly at the back,
        counsel tables flanking, bar in mid-frame
      - The objection volley: attorney at lectern in foreground,
        bench in background, judge framed between attorney's
        head and the bench front
      - Witness POV: looking south from witness stand, the entire
        courtroom in front, defendant at table in mid-ground,
        gallery beyond
      - Cross-examination pacing: medium following attorney as
        they pace, jury box visible to the east, counsel table
        and lectern flowing past
      - Verdict moment: tight on jury foreperson standing at
        front-row chair, OS over judge's shoulder
      - The gallery reaction: low angle from the well looking
        south at the front row of pews, the family's faces in
        rows
      - "All rise!": camera at chambers door looking south as
        judge emerges, the courtroom rising in the background
      - The defendant's moment: 90-degree from defense table,
        defendant's face and body language as verdict comes
    """
    with AssetCollection("courtroom_main") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 9.0
        D = 12.0
        H = 3.6
        WALL_T = 0.10
        WALL_S = -D / 2     # -6.0
        WALL_N = +D / 2     # +6.0
        WALL_E = +W / 2     # +4.5
        WALL_W = -W / 2     # -4.5

        # Bench + judge platform (north end)
        BENCH_FRONT_Y    = +4.0    # south face of bench front
        BENCH_FRONT_T    = 0.10
        BENCH_FRONT_H    = 1.40    # tall paneled wall facing the well
        BENCH_TOP_DEPTH  = 0.50
        BENCH_TOP_T      = 0.04
        BENCH_LEN_X      = 3.00    # bench width E-W
        BENCH_X_W        = -BENCH_LEN_X / 2    # -1.5
        BENCH_X_E        = +BENCH_LEN_X / 2    # +1.5
        PLATFORM_TOP_Z   = 0.60
        PLATFORM_DEPTH   = 1.95    # extends from y=+4.0 to y=+5.95
                                    # (south face of north wall)
        PLATFORM_Y_S     = BENCH_FRONT_Y    # +4.0
        PLATFORM_Y_N     = BENCH_FRONT_Y + PLATFORM_DEPTH    # +5.95

        # Judge's chair (high-back executive on platform)
        JCHAIR_X         = 0.0
        JCHAIR_Y         = +4.80    # behind bench, on platform
        JCHAIR_W         = 0.55
        JCHAIR_D         = 0.50
        JCHAIR_BACK_H    = 0.80    # tall back
        JCHAIR_SEAT_T    = 0.06
        JCHAIR_SEAT_TOP_Z = PLATFORM_TOP_Z + 0.45    # 0.75

        # Witness stand (west of bench, between bench and west wall —
        # judge's right when judge faces south; opposite the jury
        # box on the east). This places witness and jury facing each
        # other across the well, the canonical configuration that
        # supports cross-examination camerawork.
        WIT_CHAIR_X      = -2.30
        WIT_CHAIR_Y      = +3.50
        WIT_PARTITION_Y  = +2.70    # south of chair, moved forward for legroom
                                     # half-wall of the witness box
        WIT_PARTITION_W  = 1.20    # x extent
        WIT_PARTITION_T  = 0.05
        WIT_PARTITION_H  = 0.80
        WIT_DESK_Y       = WIT_PARTITION_Y - 0.02    # offset slightly south for capping overhang
        WIT_DESK_W       = 1.20    # extended to span side-to-side
        WIT_DESK_D       = 0.30    # increased depth to overlap the partition wall
        WIT_DESK_T       = 0.04
        WIT_DESK_TOP_Z   = WIT_PARTITION_H + WIT_DESK_T / 2

        # Jury box (along east wall)
        JURY_PARTITION_X = +2.60    # west boundary of jury box
        JURY_PARTITION_Y_S = +1.50
        JURY_PARTITION_Y_N = +4.50
        JURY_PARTITION_T  = 0.05
        JURY_PARTITION_H  = 0.90
        JURY_FRONT_X     = +3.30    # front row x
        JURY_BACK_X      = +4.10    # back row x
        JURY_YS          = [+1.90, +2.80, +3.70]              # 3 chairs per row

        # Counsel tables
        TABLE_W_X        = -1.50    # defense table center
        TABLE_E_X        = +1.50    # prosecution table center
        TABLE_Y          = +1.50    # both tables centered y
        TABLE_LEN        = 1.50    # x extent
        TABLE_DEPTH      = 0.80    # y extent
        TABLE_H          = 0.75    # surface height
        TABLE_TOP_T      = 0.04
        # Counsel chairs (2 per table, facing north)
        COUNSEL_CHAIR_Y  = +0.80    # south of tables (table y range
                                     # +1.10 to +1.90)

        # Lectern (centered between tables and bench)
        LECT_X           = 0.0
        LECT_Y           = +2.70
        LECT_W_DIM       = 0.50
        LECT_D_DIM       = 0.40
        LECT_H_DIM       = 1.00

        # Bar (E-W railing at y=-1.0, with center gate gap)
        BAR_Y            = -1.00
        BAR_T            = 0.05
        BAR_H            = 0.90
        GATE_HALF_W      = 0.50    # gap from x=-0.5 to +0.5 (1m)

        # Gallery (4 rows × 2 sides, flanking 1.5m central aisle)
        AISLE_HALF_W     = 0.75    # aisle from x=-0.75 to +0.75
        PEW_W_X_W        = WALL_W + 0.10    # west pew west edge
        PEW_W_X_E        = -AISLE_HALF_W    # west pew east edge
        PEW_E_X_W        = +AISLE_HALF_W
        PEW_E_X_E        = WALL_E - 0.10
        PEW_SEAT_DEPTH   = 0.50
        PEW_SEAT_T       = 0.06
        PEW_SEAT_TOP_Z   = 0.45
        PEW_BACK_T       = 0.06
        PEW_BACK_H       = 0.45
        PEW_FRONT_YS     = [-1.80, -2.80, -3.80, -4.80]    # seat-front y
                            # row 1 (closest to bar) -> row 4 (south)

        # Public entry door (south wall)
        ENTRY_X          = 0.0
        ENTRY_W          = 1.50
        ENTRY_H          = 2.20

        # Chambers door (north wall, offset west of bench)
        CHAMB_X          = -3.50
        CHAMB_W          = 0.90
        CHAMB_H          = 2.10

        # === MATERIALS ===
        MAT_FLOOR        = "CARPET_COURTROOM"
        MAT_WALL         = "WOOD_DARK"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_TRIM         = "WOOD_DARK"
        MAT_DOOR         = "WOOD_WALNUT"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"
        MAT_BENCH_BODY   = "WOOD_MAHOGANY"
        MAT_BENCH_TOP    = "WOOD_OAK"
        MAT_PLATFORM     = "WOOD_MAHOGANY"      # matches bench/furniture wood
        MAT_TABLE_BODY   = "WOOD_WALNUT"
        MAT_TABLE_TOP    = "WOOD_OAK"
        MAT_LECTERN_BODY = "WOOD_WALNUT"
        MAT_LECTERN_TOP  = "WOOD_OAK"
        MAT_BAR          = "WOOD_MAHOGANY"
        MAT_PEW          = "WOOD_WALNUT"
        MAT_JCHAIR       = "WOOD_MAHOGANY"
        MAT_JCHAIR_SEAT  = "FABRIC_NEUTRAL"
        MAT_WIT_CHAIR_F  = "WOOD_WALNUT"
        MAT_WIT_CHAIR_S  = "FABRIC_NEUTRAL"
        MAT_COUNSEL_CHAIR_F = "WOOD_WALNUT"
        MAT_COUNSEL_CHAIR_S = "FABRIC_NEUTRAL"
        MAT_JURY_CHAIR_F = "WOOD_WALNUT"      # matches formal wood chairs
        MAT_JURY_CHAIR_S = "FABRIC_NEUTRAL"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # Helper for procedural wainscoting, molding, pilasters and panels
        def _add_wall_decorations(name_prefix, d_min, d_max, const_val, d_axis, normal, wall_id,
                                 draw_baseboard=True, draw_chair_rail=True,
                                 draw_lower_panels=True, draw_upper_panels=True,
                                 draw_pilasters=True, draw_crown=True):
            c_axis = 1 if normal[1] != 0 else 0
            n_sign = normal[c_axis]
            
            segment_len = d_max - d_min
            if segment_len <= 0.001:
                return

            if segment_len < 0.8:
                return

            # Determine number of bays (approx 1.8m spacing)
            num_bays = max(1, round(segment_len / 1.8))
            
            pilaster_w = 0.25
            pilaster_d = 0.03
            
            centers = []
            if num_bays == 1:
                centers = [d_min + pilaster_w / 2, d_max - pilaster_w / 2]
            else:
                centers.append(d_min + pilaster_w / 2)
                for i in range(1, num_bays):
                    centers.append(d_min + i * (segment_len / num_bays))
                centers.append(d_max - pilaster_w / 2)
                
            # 1. Baseboard (Z: 0 to 0.15)
            if draw_baseboard:
                baseboard_d = 0.025
                baseboard_h = 0.15
                c_pos = const_val + n_sign * (baseboard_d / 2)
                size = [0, 0, baseboard_h]
                size[d_axis] = segment_len
                size[c_axis] = baseboard_d
                loc = [0, 0, baseboard_h / 2]
                loc[d_axis] = (d_min + d_max) / 2
                loc[c_axis] = c_pos
                _wall_box(f"{name_prefix}_baseboard", size, loc, material=MAT_WALL, wall_id=wall_id, wall_normal=normal)
                
            # 2. Chair Rail (Z: 0.90 to 0.98)
            if draw_chair_rail:
                chair_d = 0.035
                chair_h = 0.08
                c_pos_chair = const_val + n_sign * (chair_d / 2)
                size_chair = [0, 0, chair_h]
                size_chair[d_axis] = segment_len
                size_chair[c_axis] = chair_d
                loc_chair = [0, 0, 0.90 + chair_h / 2]
                loc_chair[d_axis] = (d_min + d_max) / 2
                loc_chair[c_axis] = c_pos_chair
                _wall_box(f"{name_prefix}_chair_rail", size_chair, loc_chair, material=MAT_WALL, wall_id=wall_id, wall_normal=normal)
                
            # 3. Crown Frieze (Z: 3.35 to 3.60)
            if draw_crown:
                crown_d = 0.045
                crown_h = 0.25
                c_pos_crown = const_val + n_sign * (crown_d / 2)
                size_crown = [0, 0, crown_h]
                size_crown[d_axis] = segment_len
                size_crown[c_axis] = crown_d
                loc_crown = [0, 0, 3.35 + crown_h / 2]
                loc_crown[d_axis] = (d_min + d_max) / 2
                loc_crown[c_axis] = c_pos_crown
                _wall_box(f"{name_prefix}_crown", size_crown, loc_crown, material=MAT_WALL, wall_id=wall_id, wall_normal=normal)

            # 4. Vertical Pilasters
            if draw_pilasters:
                for idx, c in enumerate(centers):
                    p_size = [0, 0, 3.6]
                    p_size[d_axis] = pilaster_w
                    p_size[c_axis] = pilaster_d
                    p_loc = [0, 0, 1.8]
                    p_loc[d_axis] = c
                    p_loc[c_axis] = const_val + n_sign * (pilaster_d / 2)
                    _wall_box(f"{name_prefix}_pilaster_{idx}", p_size, p_loc, material=MAT_WALL, wall_id=wall_id, wall_normal=normal)
                    
            # 5. Decorative Inset Frames
            frame_d = 0.015
            frame_w = 0.04
            for idx in range(len(centers) - 1):
                bay_min = centers[idx] + pilaster_w / 2
                bay_max = centers[idx + 1] - pilaster_w / 2
                bay_w = bay_max - bay_min
                if bay_w <= 0.20:
                    continue
                
                inset = 0.08
                p_d1 = bay_min + inset
                p_d2 = bay_max - inset
                if (p_d2 - p_d1) <= 0.10:
                    continue
                    
                for z_min, z_max, active_draw, frame_label in [
                    (0.25, 0.80, draw_lower_panels, "lower"),
                    (1.10, 3.25, draw_upper_panels, "upper")
                ]:
                    if not active_draw:
                        continue
                        
                    def add_frame_piece(p_name, d_start, d_end, hz_min, hz_max):
                        w_d = d_end - d_start
                        w_h = hz_max - hz_min
                        if w_d <= 0.001 or w_h <= 0.001:
                            return
                        f_size = [0, 0, w_h]
                        f_size[d_axis] = w_d
                        f_size[c_axis] = frame_d
                        f_loc = [0, 0, hz_min + w_h / 2]
                        f_loc[d_axis] = (d_start + d_end) / 2
                        f_loc[c_axis] = const_val + n_sign * (frame_d / 2)
                        _wall_box(p_name, f_size, f_loc, material=MAT_WALL, wall_id=wall_id, wall_normal=normal)
                        
                    frame_id = f"{name_prefix}_bay_{idx}_{frame_label}"
                    add_frame_piece(f"{frame_id}_bot", p_d1, p_d2, z_min, z_min + frame_w)
                    add_frame_piece(f"{frame_id}_top", p_d1, p_d2, z_max - frame_w, z_max)
                    add_frame_piece(f"{frame_id}_left", p_d1, p_d1 + frame_w, z_min + frame_w, z_max - frame_w)
                    add_frame_piece(f"{frame_id}_right", p_d2 - frame_w, p_d2, z_min + frame_w, z_max - frame_w)

        # === SOUTH WALL (with public entry door) ===
        e_half = ENTRY_W / 2
        for label, (x0, x1) in [
            ('W', (WALL_W, ENTRY_X - e_half)),
            ('E', (ENTRY_X + e_half, WALL_E)),
        ]:
            seg_w = x1 - x0
            if seg_w <= 0.001: continue
            _wall_box(f"wall_S_{label}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_S - WALL_T / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="south", wall_normal=(0, +1, 0))
            _add_wall_decorations(f"decor_S_{label}", x0, x1, WALL_S, 0, (0, 1, 0), "south")

        # Lintel above entry door
        e_lintel_h = H - ENTRY_H
        _wall_box("wall_S_entry_lintel",
                  (ENTRY_W, WALL_T, e_lintel_h),
                  (ENTRY_X, WALL_S - WALL_T / 2,
                   ENTRY_H + e_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))
        _add_wall_decorations("decor_S_entry_lintel", ENTRY_X - e_half, ENTRY_X + e_half, WALL_S, 0, (0, 1, 0), "south",
                              draw_baseboard=False, draw_chair_rail=False, draw_lower_panels=False,
                              draw_upper_panels=False, draw_pilasters=False, draw_crown=True)

        # === NORTH WALL (with chambers door, offset west) ===
        c_half = CHAMB_W / 2
        for label, (x0, x1) in [
            ('W', (WALL_W, CHAMB_X - c_half)),
            ('E', (CHAMB_X + c_half, WALL_E)),
        ]:
            seg_w = x1 - x0
            if seg_w <= 0.001: continue
            _wall_box(f"wall_N_{label}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_N + WALL_T / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="north", wall_normal=(0, -1, 0))
            _add_wall_decorations(f"decor_N_{label}", x0, x1, WALL_N, 0, (0, -1, 0), "north")

        # Lintel above chambers door
        c_lintel_h = H - CHAMB_H
        _wall_box("wall_N_chamb_lintel",
                  (CHAMB_W, WALL_T, c_lintel_h),
                  (CHAMB_X, WALL_N + WALL_T / 2,
                   CHAMB_H + c_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))
        _add_wall_decorations("decor_N_chamb_lintel", CHAMB_X - c_half, CHAMB_X + c_half, WALL_N, 0, (0, -1, 0), "north",
                              draw_baseboard=False, draw_chair_rail=False, draw_lower_panels=False,
                              draw_upper_panels=False, draw_pilasters=False, draw_crown=True)

        # === EAST WALL (solid; jury box along) ===
        _wall_box("wall_E",
                  (WALL_T, D, H),
                  (WALL_E + WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))
        _add_wall_decorations("decor_E", -D / 2, D / 2, WALL_E, 1, (-1, 0, 0), "east")

        # === WEST WALL (solid) ===
        _wall_box("wall_W",
                  (WALL_T, D, H),
                  (WALL_W - WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))
        _add_wall_decorations("decor_W", -D / 2, D / 2, WALL_W, 1, (+1, 0, 0), "west")

        # === PUBLIC ENTRY DOOR (closed, south wall) ===
        _interior_door_closed(
            "public_entry_door",
            location=(ENTRY_X, WALL_S, ENTRY_H / 2),
            size_wh=(ENTRY_W, ENTRY_H),
            facing_deg=0,    # faces north (into room)
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === CHAMBERS DOOR (closed, north wall) ===
        _interior_door_closed(
            "chambers_door",
            location=(CHAMB_X, WALL_N, CHAMB_H / 2),
            size_wh=(CHAMB_W, CHAMB_H),
            facing_deg=180,    # faces south (into room from chambers)
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='L',
        )

        # === JUDGE'S BENCH ===
        # Raised platform (wood, extends from bench front to N wall)
        platform_y_center = (PLATFORM_Y_S + PLATFORM_Y_N) / 2
        box("judge_platform",
            (BENCH_LEN_X, PLATFORM_DEPTH, PLATFORM_TOP_Z),
            (0, platform_y_center, PLATFORM_TOP_Z / 2),
            material=MAT_PLATFORM)
        # Bench front (paneled wall, public-facing)
        box("bench_front",
            (BENCH_LEN_X, BENCH_FRONT_T, BENCH_FRONT_H),
            (0, BENCH_FRONT_Y + BENCH_FRONT_T / 2, BENCH_FRONT_H / 2),
            material=MAT_BENCH_BODY)
        # Bench top (slim slab with slight south overhang)
        bench_top_y_center = BENCH_FRONT_Y + BENCH_TOP_DEPTH / 2 - 0.05
        box("bench_top",
            (BENCH_LEN_X, BENCH_TOP_DEPTH, BENCH_TOP_T),
            (0, bench_top_y_center, BENCH_FRONT_H + BENCH_TOP_T / 2),
            material=MAT_BENCH_TOP)

        # === JUDGE'S CHAIR (high-back executive on platform) ===
        # Seat
        box("judge_chair_seat",
            (JCHAIR_W, JCHAIR_D, JCHAIR_SEAT_T),
            (JCHAIR_X, JCHAIR_Y, JCHAIR_SEAT_TOP_Z + JCHAIR_SEAT_T / 2 - JCHAIR_SEAT_T),
            material=MAT_JCHAIR_SEAT)
        # Backrest (high back, north of seat — judge faces south)
        back_y_center = JCHAIR_Y + JCHAIR_D / 2 + 0.03
        box("judge_chair_back",
            (JCHAIR_W, 0.06, JCHAIR_BACK_H),
            (JCHAIR_X, back_y_center,
             JCHAIR_SEAT_TOP_Z + JCHAIR_BACK_H / 2),
            material=MAT_JCHAIR)
        # Backrest frame (wood band on top of upholstered back)
        box("judge_chair_back_frame",
            (JCHAIR_W + 0.04, 0.08, 0.08),
            (JCHAIR_X, back_y_center,
             JCHAIR_SEAT_TOP_Z + JCHAIR_BACK_H + 0.04),
            material=MAT_JCHAIR)
        # Pedestal
        cylinder("judge_chair_pedestal",
                 0.05, 0.40,
                 (JCHAIR_X, JCHAIR_Y, PLATFORM_TOP_Z + 0.20),
                 segments=12,
                 material=MAT_TRIM)
        # Base (wide disc on platform)
        cylinder("judge_chair_base",
                 0.30, 0.04,
                 (JCHAIR_X, JCHAIR_Y, PLATFORM_TOP_Z + 0.02),
                 segments=16,
                 material=MAT_TRIM)

        # === WITNESS STAND ===
        # Front partition (the half-wall between witness and well)
        box("witness_partition_S",
            (WIT_PARTITION_W, WIT_PARTITION_T, WIT_PARTITION_H),
            (WIT_CHAIR_X,
             WIT_PARTITION_Y + WIT_PARTITION_T / 2,
             WIT_PARTITION_H / 2),
            material=MAT_BENCH_BODY)
        # Symmetrical side partitions enclosing the witness box and providing leg space
        # Depth is 1.10m, running from front partition (Y=2.70) to back of the box (Y=3.80)
        box("witness_partition_inner",
            (WIT_PARTITION_T, 1.10, WIT_PARTITION_H),
            (WIT_CHAIR_X + WIT_PARTITION_W / 2 - WIT_PARTITION_T / 2,
             3.25, WIT_PARTITION_H / 2),
            material=MAT_BENCH_BODY)
        box("witness_partition_outer",
            (WIT_PARTITION_T, 1.10, WIT_PARTITION_H),
            (WIT_CHAIR_X - WIT_PARTITION_W / 2 + WIT_PARTITION_T / 2,
             3.25, WIT_PARTITION_H / 2),
            material=MAT_BENCH_BODY)
        # Small writing surface
        box("witness_desk",
            (WIT_DESK_W, WIT_DESK_D, WIT_DESK_T),
            (WIT_CHAIR_X, WIT_DESK_Y + WIT_DESK_D / 2,
             WIT_DESK_TOP_Z),
            material=MAT_BENCH_TOP)
        # Witness chair (uses dining_chair, facing south)
        _dining_chair(
            "witness_chair",
            seat_center_xy=(WIT_CHAIR_X, WIT_CHAIR_Y),
            facing_deg=180,    # facing south, into courtroom
            mat_frame=MAT_WIT_CHAIR_F,
            mat_seat=MAT_WIT_CHAIR_S,
        )

        # === JURY BOX ===
        # West-side partition (low wall between jury and well)
        jury_p_y_center = (JURY_PARTITION_Y_S + JURY_PARTITION_Y_N) / 2
        jury_p_length = JURY_PARTITION_Y_N - JURY_PARTITION_Y_S
        box("jury_partition",
            (JURY_PARTITION_T, jury_p_length, JURY_PARTITION_H),
            (JURY_PARTITION_X + JURY_PARTITION_T / 2, jury_p_y_center,
             JURY_PARTITION_H / 2),
            material=MAT_BENCH_BODY)
        # 6 jury chairs (2 rows × 3, all facing west into the well)
        for row, jx in [('front', JURY_FRONT_X), ('back', JURY_BACK_X)]:
            for i, jy in enumerate(JURY_YS):
                _dining_chair(
                    f"jury_chair_{row}_{i}",
                    seat_center_xy=(jx, jy),
                    facing_deg=270,    # facing west
                    mat_frame=MAT_JURY_CHAIR_F,
                    mat_seat=MAT_JURY_CHAIR_S,
                )

        # === COUNSEL TABLES ===
        for tag, tx in [('defense', TABLE_W_X), ('prosecution', TABLE_E_X)]:
            # Table body
            box(f"{tag}_table_body",
                (TABLE_LEN, TABLE_DEPTH, TABLE_H),
                (tx, TABLE_Y, TABLE_H / 2),
                material=MAT_TABLE_BODY)
            # Table top (slight overhang)
            box(f"{tag}_table_top",
                (TABLE_LEN + 0.04, TABLE_DEPTH + 0.04, TABLE_TOP_T),
                (tx, TABLE_Y, TABLE_H + TABLE_TOP_T / 2),
                material=MAT_TABLE_TOP)
            # 2 chairs per table (south of table, facing north)
            chair_x_offsets = [-0.45, +0.45]    # left and right of
                                                  # table center
            for i, dx in enumerate(chair_x_offsets):
                _dining_chair(
                    f"{tag}_chair_{i}",
                    seat_center_xy=(tx + dx, COUNSEL_CHAIR_Y),
                    facing_deg=0,    # facing north toward bench
                    mat_frame=MAT_COUNSEL_CHAIR_F,
                    mat_seat=MAT_COUNSEL_CHAIR_S,
                )

        # === LECTERN ===
        box("lectern",
            (LECT_W_DIM, LECT_D_DIM, LECT_H_DIM),
            (LECT_X, LECT_Y, LECT_H_DIM / 2),
            material=MAT_LECTERN_BODY)
        # Slanted top for lectern reading surface (slim slab on top
        # of body, slightly larger)
        box("lectern_top",
            (LECT_W_DIM + 0.06, LECT_D_DIM + 0.06, 0.04),
            (LECT_X, LECT_Y, LECT_H_DIM + 0.02),
            material=MAT_LECTERN_TOP)

        # === BAR (E-W railing at y=-1.0, with center gate gap) ===
        # Posts mark the GATE EDGES, just outside the 1m gate opening.
        # Bars terminate at posts (no structural overlap).
        BAR_POST_T       = 0.08
        BAR_POST_W_X     = -GATE_HALF_W - BAR_POST_T / 2    # -0.54
        BAR_POST_E_X     = +GATE_HALF_W + BAR_POST_T / 2    # +0.54
        # West bar section (terminates at west post)
        bar_w_x0 = WALL_W + WALL_T / 2 + 0.001
        bar_w_x1 = BAR_POST_W_X - BAR_POST_T / 2    # -0.58 (just west of post)
        bar_w_len = bar_w_x1 - bar_w_x0
        box("bar_W",
            (bar_w_len, BAR_T, BAR_H),
            ((bar_w_x0 + bar_w_x1) / 2, BAR_Y, BAR_H / 2),
            material=MAT_BAR)
        # East bar section (terminates at east post)
        bar_e_x0 = BAR_POST_E_X + BAR_POST_T / 2    # +0.58
        bar_e_x1 = WALL_E - WALL_T / 2 - 0.001
        bar_e_len = bar_e_x1 - bar_e_x0
        box("bar_E",
            (bar_e_len, BAR_T, BAR_H),
            ((bar_e_x0 + bar_e_x1) / 2, BAR_Y, BAR_H / 2),
            material=MAT_BAR)
        # Bar end posts (small vertical accents at gate openings)
        for tag, bx in [('W', BAR_POST_W_X), ('E', BAR_POST_E_X)]:
            box(f"bar_post_{tag}",
                (BAR_POST_T, BAR_POST_T, BAR_H + 0.10),
                (bx, BAR_Y, (BAR_H + 0.10) / 2),
                material=MAT_BAR)

        # === GALLERY PEWS (4 rows × 2 sides) ===
        for row_i, pew_front_y in enumerate(PEW_FRONT_YS):
            seat_back_y = pew_front_y - PEW_SEAT_DEPTH
            seat_y_center = (pew_front_y + seat_back_y) / 2
            back_y_center = seat_back_y - PEW_BACK_T / 2

            for side, x0, x1 in [
                ('W', PEW_W_X_W, PEW_W_X_E),
                ('E', PEW_E_X_W, PEW_E_X_E),
            ]:
                pew_x_center = (x0 + x1) / 2
                pew_len = x1 - x0
                # Pew seat (slim slab)
                box(f"pew_{row_i}_{side}_seat",
                    (pew_len, PEW_SEAT_DEPTH, PEW_SEAT_T),
                    (pew_x_center, seat_y_center,
                     PEW_SEAT_TOP_Z - PEW_SEAT_T / 2),
                    material=MAT_PEW)
                # Pew base (under seat, makes it look solid not floating)
                box(f"pew_{row_i}_{side}_base",
                    (pew_len, PEW_SEAT_DEPTH - 0.10, PEW_SEAT_TOP_Z - PEW_SEAT_T),
                    (pew_x_center, seat_y_center,
                     (PEW_SEAT_TOP_Z - PEW_SEAT_T) / 2),
                    material=MAT_PEW)
                # Pew backrest (south of seat)
                box(f"pew_{row_i}_{side}_back",
                    (pew_len, PEW_BACK_T, PEW_BACK_H),
                    (pew_x_center, back_y_center,
                     PEW_SEAT_TOP_Z + PEW_BACK_H / 2),
                    material=MAT_PEW)

        # === LIGHTING (6 ceiling fluorescents in 3x2 grid) ===
        for i, (fx, fy) in enumerate([
            (-3.0, -3.5), (0.0, -3.5), (+3.0, -3.5),    # gallery row
            (-3.0, +2.0), (0.0, +2.0), (+3.0, +2.0),    # well row
        ]):
            _ceiling_fluorescent(
                f"fluor_{i}",
                location_xy=(fx, fy),
                ceiling_z=H,
                size_xy=(1.20, 0.30),
                light_energy=400,
            )

        # === ACTION ZONES ===

        # judge_bench_zone — judge in chair on platform
        action_zone(
            ac, "judge_bench_zone",
            (JCHAIR_X, JCHAIR_Y, JCHAIR_SEAT_TOP_Z),
            facing_deg=180,    # facing south, into courtroom
            archetype_tags=[
                "single_seated", "judge_position",
                "presiding_over_court", "looking_down_at_attorney",
                "banging_gavel", "ruling_objection",
                "delivering_sentence", "questioning_witness",
                "the_authority", "high_back_chair",
            ],
            valid_yaw_arc=[120, 240],    # judge looks south-ish only
            footprint_radius=0.5,
        )

        # witness_stand_zone — witness in chair, partition in front
        action_zone(
            ac, "witness_stand_zone",
            (WIT_CHAIR_X, WIT_CHAIR_Y, 0.45),
            facing_deg=180,    # facing south, into courtroom
            archetype_tags=[
                "single_seated", "witness_position",
                "testifying_under_oath", "being_cross_examined",
                "breaking_down_in_tears", "stoic_witness",
                "evasive_witness", "swearing_in",
                "behind_partition", "head_and_shoulders_visible",
            ],
            valid_yaw_arc=[90, 270],    # witness looks south-ish
            footprint_radius=0.4,
        )

        # lectern_zone — attorney at lectern, facing bench
        action_zone(
            ac, "lectern_zone",
            (LECT_X, LECT_Y - LECT_D_DIM / 2 - 0.30, 0),
            facing_deg=0,    # facing north toward bench
            archetype_tags=[
                "single_close", "at_lectern",
                "opening_statement", "closing_argument",
                "examining_witness", "addressing_jury",
                "addressing_judge", "looking_up_at_bench",
                "behind_podium",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # defense_lawyer_zone — defense attorney at center-aisle side (inner chair)
        action_zone(
            ac, "defense_lawyer_zone",
            (TABLE_W_X + 0.45, COUNSEL_CHAIR_Y, 0.45),
            facing_deg=0,    # facing north toward bench
            archetype_tags=[
                "single_seated", "at_counsel_table",
                "defense_position", "defense_lawyer_seated",
                "attorney_at_table", "objecting_from_table",
                "consulting_with_client", "taking_notes",
                "facing_bench",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # defense_defendant_zone — defendant at outer side (outer chair)
        action_zone(
            ac, "defense_defendant_zone",
            (TABLE_W_X - 0.45, COUNSEL_CHAIR_Y, 0.45),
            facing_deg=0,    # facing north toward bench
            archetype_tags=[
                "single_seated", "at_counsel_table",
                "defense_position", "defendant_seated",
                "taking_notes", "facing_bench",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # prosecution_table_zone — prosecutor at center-aisle side
        action_zone(
            ac, "prosecution_table_zone",
            (TABLE_E_X - 0.45, COUNSEL_CHAIR_Y, 0.45),
            facing_deg=0,    # facing north
            archetype_tags=[
                "single_seated", "at_counsel_table",
                "prosecution_position", "attorney_at_table",
                "objecting_from_table", "taking_notes",
                "consulting_with_co_counsel", "facing_bench",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # jury_front_zone — front-row juror (foreperson position
        # at chair closest to judge)
        action_zone(
            ac, "jury_front_zone",
            (JURY_FRONT_X, JURY_YS[2], 0.45),    # closest to judge
            facing_deg=270,    # facing west, into well
            archetype_tags=[
                "single_seated", "juror_position",
                "front_row_juror", "foreperson_position",
                "reading_verdict", "standing_to_announce",
                "making_eye_contact_with_defendant",
                "reacting_to_testimony",
            ],
            valid_yaw_arc=[180, 360],
            footprint_radius=0.4,
        )

        # jury_back_zone — back-row juror, representative
        action_zone(
            ac, "jury_back_zone",
            (JURY_BACK_X, JURY_YS[1], 0.45),
            facing_deg=270,    # facing west
            archetype_tags=[
                "single_seated", "juror_position",
                "back_row_juror", "reacting_to_testimony",
                "taking_notes", "looking_skeptical",
                "exchanging_glance_with_other_juror",
            ],
            valid_yaw_arc=[180, 360],
            footprint_radius=0.4,
        )

        # gallery_front_zone — front pew west, the family's seat
        gallery_x = (PEW_W_X_W + PEW_W_X_E) / 2    # west pew center
        gallery_y = (PEW_FRONT_YS[0] + (PEW_FRONT_YS[0] - PEW_SEAT_DEPTH)) / 2
        action_zone(
            ac, "gallery_front_zone",
            (gallery_x, gallery_y, 0.45),
            facing_deg=0,    # facing north toward bench
            archetype_tags=[
                "single_seated", "in_gallery", "spectator",
                "family_member_watching", "press_in_gallery",
                "anxious_supporter", "concerned_relative",
                "next_witness_waiting", "front_row_observer",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # well_pacing_zone — attorney pacing in well, facing jury
        action_zone(
            ac, "well_pacing_zone",
            (+1.50, +2.70, 0),
            facing_deg=90,    # facing east toward jury
            archetype_tags=[
                "single_close", "pacing_in_well",
                "cross_examining_witness", "addressing_jury",
                "dramatic_pause_attorney",
                "walking_toward_jury", "rhetorical_attorney",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # public_entry_zone — at south entry, audience arrives
        action_zone(
            ac, "public_entry_zone",
            (ENTRY_X, WALL_S + 0.50, 0),
            facing_deg=0,    # facing north into courtroom
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "entering_courtroom", "leaving_courtroom",
                "defendant_brought_in", "spectators_filing_in",
                "looking_around_for_seat",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # chambers_door_zone — at chambers door, judge entering
        action_zone(
            ac, "chambers_door_zone",
            (CHAMB_X, WALL_N - 0.50, 0),
            facing_deg=180,    # facing south into courtroom
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "judge_entering", "all_rise_moment",
                "judge_leaving", "robe_visible",
                "emerging_from_chambers",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("bench_top_C",
                (0, bench_top_y_center, BENCH_FRONT_H + BENCH_TOP_T))
        ac.snap("bench_top_W",
                (-1.0, bench_top_y_center, BENCH_FRONT_H + BENCH_TOP_T))
        ac.snap("bench_top_E",
                (+1.0, bench_top_y_center, BENCH_FRONT_H + BENCH_TOP_T))
        ac.snap("witness_desk_C",
                (WIT_CHAIR_X, WIT_DESK_Y + WIT_DESK_D / 2,
                 WIT_DESK_TOP_Z + WIT_DESK_T))
        ac.snap("witness_chair_seat",
                (WIT_CHAIR_X, WIT_CHAIR_Y, 0.45))
        ac.snap("judge_chair_seat",
                (JCHAIR_X, JCHAIR_Y, JCHAIR_SEAT_TOP_Z))
        ac.snap("lectern_top",
                (LECT_X, LECT_Y, LECT_H_DIM + 0.04))
        ac.snap("defense_table_C",
                (TABLE_W_X, TABLE_Y, TABLE_H + TABLE_TOP_T))
        ac.snap("prosecution_table_C",
                (TABLE_E_X, TABLE_Y, TABLE_H + TABLE_TOP_T))
        ac.snap("jury_front_seat_C",
                (JURY_FRONT_X, JURY_YS[2], 0.45))
        ac.snap("pew_W_front_C",
                (gallery_x, gallery_y, PEW_SEAT_TOP_Z))
        ac.snap("gate_threshold_C",
                (0, BAR_Y, 0.001))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -4.50, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 12.00 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -4.50, 1.5))
        ac.snap("anchor_target_wall_north", (0, 6.00, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 4.50, 1.5))
        ac.snap("anchor_target_wall_south", (0, -6.00, 1.5))

        ac.snap("anchor_cam_wall_east", (-3.00, 0, 1.5))
        ac.snap("anchor_target_wall_east", (4.50, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (3.00, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-4.50, 0, 1.5))
