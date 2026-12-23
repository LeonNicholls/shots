"""
standing_sets/police_bullpen.py
===============================
Standing set builder for police_bullpen.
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


@register_set("police_bullpen")
def build_police_bullpen():
    """Police detective bullpen — 8.0m × 7.0m × 3.0m. Open-plan office
    with two pairs of partner desks, captain's office in the NE
    corner with half-glass partitions, evidence/case board on the
    south wall, filing cabinets along the north portion of the west
    wall, large daylight window on the north wall, fluorescent
    ceiling panels throughout, and a single entry door on the east
    wall. The first institutional set in the corpus.

    Layout (origin at floor center, looking north):
      - Pair 1 desks: west-center (x=-2.0), two desks pushed long-
        edge-to-long-edge forming a 1.5×1.5 work island; detectives
        face each other across it
      - Pair 2 desks: east-center (x=+2.5), mirrors pair 1 across
        the central aisle. Both pairs at y_center=-0.5, leaving the
        south half of the bullpen as a clear entry foyer with room
        to walk in from the east-wall door
      - Captain's office: NE corner, 2.5m × 2.0m, partitioned from
        bullpen by half-glass walls (solid kick wall below z=1.0,
        open glass area z=1.0–2.40, solid top frame z=2.40–H)
      - Captain's south partition has the door (west end); west
        partition has glass only (no door)
      - Evidence board: 2.5m × 1.5m on south wall, centered
      - 4 filing cabinets along west wall, north section
      - Window: north wall, bullpen-only portion (4m wide)
      - 5 ceiling fluorescent panels (4 in main bullpen, 1 in
        captain's office)

    Action zones (7):
      detective_pair1_N_zone — chair A (north-facing chair of pair 1)
      detective_pair2_S_zone — chair D (south-facing chair of pair 2)
      captain_seat_zone      — captain's chair behind captain's desk
      captain_door_zone      — outside captain's office door, in bullpen
      evidence_board_zone    — at the case board, presenting
      bullpen_aisle_zone     — between desk pairs, walk-and-talk zone
      bullpen_entry_zone     — at the entry door (east wall, south)

    The captain's-office partitions use the same "half-glass" pattern
    that the interrogation viewing room and hospital nurses' station
    will use — solid kick wall below knee-height, open glass area
    above with NB2 painting actual glass at styling time.
    """
    with AssetCollection("police_bullpen") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 8.0
        D = 7.0
        H = 3.0
        WALL_T = 0.10
        WALL_S = -D / 2    # -3.5
        WALL_N = +D / 2    # +3.5
        WALL_E = +W / 2    # +4.0
        WALL_W = -W / 2    # -4.0

        # Captain's office partitions (interior to bullpen)
        CAPT_W_PART = +1.5     # west partition x (interior face into bullpen)
        CAPT_S_PART = +1.5     # south partition y (interior face into bullpen)
        # Captain's office occupies x: CAPT_W_PART..WALL_E, y: CAPT_S_PART..WALL_N

        # Half-glass partition z bands
        KICK_TOP   = 1.00      # top of solid lower kick wall
        GLASS_TOP  = 2.40      # top of open glass area / bottom of top frame

        # Captain's office door (on south partition)
        CAPT_DOOR_X      = +1.925   # door center x (door span +1.5..+2.35)
        CAPT_DOOR_W      = 0.85
        CAPT_DOOR_H      = 2.10

        # Bullpen entry door (east wall, south part)
        ENTRY_DOOR_Y     = -2.0
        ENTRY_DOOR_W     = 0.85
        ENTRY_DOOR_H     = 2.10

        # Bullpen north window (bullpen-only portion of north wall)
        WIN_X    = -1.0
        WIN_W    = 4.0
        WIN_SILL = 1.0
        WIN_HEAD = 2.30

        # Detective desks
        DESK_LEN  = 1.5
        DESK_DEEP = 0.75
        DESK_H    = 0.75

        # Pair 1 desks (west side)
        PAIR1_X = -2.0
        PAIR1_Y_CENTER = -0.50
        PAIR1_DESK_N_Y = PAIR1_Y_CENTER + DESK_DEEP / 2    # +0.125 - wait
        # Actually two desks pushed together long-edge-to-long-edge:
        # Combined span = 2 * DESK_DEEP = 1.50m along Y.
        # North desk center y = PAIR1_Y_CENTER + DESK_DEEP/2 = -0.125
        # South desk center y = PAIR1_Y_CENTER - DESK_DEEP/2 = -0.875
        PAIR1_DESK_N_Y = PAIR1_Y_CENTER + DESK_DEEP / 2     # -0.125
        PAIR1_DESK_S_Y = PAIR1_Y_CENTER - DESK_DEEP / 2     # -0.875

        # Pair 2 desks (east, mirrors pair 1 across central aisle).
        # Originally at y_center=-2.0 but that put pair 2 directly
        # across from the east-wall entry door with only 0.75m of
        # corridor — actors had no room to enter the room. Moved
        # north to free the south-east corner as a proper entry foyer.
        PAIR2_X = +2.5
        PAIR2_Y_CENTER = -0.50
        PAIR2_DESK_N_Y = PAIR2_Y_CENTER + DESK_DEEP / 2     # -0.125
        PAIR2_DESK_S_Y = PAIR2_Y_CENTER - DESK_DEEP / 2     # -0.875

        # Captain's desk (inside captain's office, against north wall)
        CAPT_DESK_X = +2.75
        CAPT_DESK_Y = +2.30

        # === MATERIALS ===
        MAT_FLOOR        = "CARPET_DARK"           # institutional commercial carpet
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_TRIM         = "STEEL_GREY_DARK"
        MAT_DOOR         = "WOOD_DARK"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"
        MAT_DESK_TOP     = "WOOD_MEDIUM"           # govt-office wood desk top
        MAT_DESK_LEG     = "STEEL_GREY_DARK"       # metal desk frame
        MAT_CHAIR_FRAME  = "STEEL_GREY_DARK"
        MAT_CHAIR_SEAT   = "FABRIC_NEUTRAL"
        MAT_CABINET      = "STEEL_GREY_DARK"       # metal filing cabinets
        MAT_BOARD_SURFACE = "PAPER_WHITE"          # whiteboard/cork surface
        MAT_BOARD_FRAME  = "WOOD_DARK"
        MAT_PARTITION    = "STEEL_GREY_DARK"       # metal partition framing
        MAT_LIGHT_PANEL  = "EMISSIVE_FLUORESCENT"
        MAT_LIGHT_HOUSING = "PLASTIC_BLACK"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL (solid, evidence board mounted on interior face) ===
        _wall_box("wall_S", (W, WALL_T, H),
                  (0, WALL_S - WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))

        # === NORTH WALL (window in bullpen-only portion) ===
        win_w_half = WIN_W / 2
        for side, (x0, x1) in [
            ('W', (WALL_W, WIN_X - win_w_half)),
            ('E', (WIN_X + win_w_half, WALL_E)),
        ]:
            seg_w = x1 - x0
            if seg_w <= 0.001:
                continue
            _wall_box(f"wall_N_{side}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_N + WALL_T / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="north", wall_normal=(0, -1, 0))
        # Below window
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
        # Daylight backdrop beyond window (city outside upper-floor HQ)
        backdrop_y = WALL_N + WALL_T + 0.5
        box("win_N_backdrop",
            (WIN_W + 0.4, 0.02, WIN_HEAD - WIN_SILL + 0.4),
            (WIN_X, backdrop_y, (WIN_SILL + WIN_HEAD) / 2),
            material="EMISSIVE_DAYLIGHT_SKY")
        # Window trim
        trim_t = 0.03
        box("win_N_trim_top",
            (WIN_W + 0.06, 0.04, trim_t),
            (WIN_X, WALL_N - 0.02, WIN_HEAD + trim_t / 2),
            material=MAT_TRIM)
        box("win_N_sill",
            (WIN_W + 0.10, 0.08, 0.04),
            (WIN_X, WALL_N - 0.04, WIN_SILL - 0.02),
            material=MAT_TRIM)

        # === WEST WALL (solid; filing cabinets against it inside) ===
        _wall_box("wall_W", (WALL_T, D, H),
                  (WALL_W - WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))

        # === EAST WALL (entry door at south part) ===
        ed_half = ENTRY_DOOR_W / 2
        for side, (y0, y1) in [
            ('S', (WALL_S, ENTRY_DOOR_Y - ed_half)),
            ('N', (ENTRY_DOOR_Y + ed_half, WALL_N)),
        ]:
            seg_w = y1 - y0
            if seg_w <= 0.001:
                continue
            _wall_box(f"wall_E_{side}", (WALL_T, seg_w, H),
                      (WALL_E + WALL_T / 2, (y0 + y1) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="east", wall_normal=(-1, 0, 0))
        # Lintel above entry door
        e_lintel_h = H - ENTRY_DOOR_H
        _wall_box("wall_E_above_door",
                  (WALL_T, ENTRY_DOOR_W, e_lintel_h),
                  (WALL_E + WALL_T / 2, ENTRY_DOOR_Y,
                   ENTRY_DOOR_H + e_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))

        # === BULLPEN ENTRY DOOR (east wall) ===
        _interior_door_closed(
            "bullpen_entry_door",
            location=(WALL_E, ENTRY_DOOR_Y, ENTRY_DOOR_H / 2),
            size_wh=(ENTRY_DOOR_W, ENTRY_DOOR_H),
            facing_deg=270,    # faces west (into the bullpen)
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === CAPTAIN'S OFFICE PARTITIONS ===
        # Both partitions follow the half-glass pattern:
        #   - z=0..KICK_TOP: solid lower kick wall
        #   - z=KICK_TOP..GLASS_TOP: open (NB2 paints glass)
        #   - z=GLASS_TOP..H: solid top frame
        # The south partition also has the captain's door embedded.

        # --- South partition (y=CAPT_S_PART), spans x=CAPT_W_PART..WALL_E ---
        capt_door_w_edge = CAPT_DOOR_X - CAPT_DOOR_W / 2     # +1.5
        capt_door_e_edge = CAPT_DOOR_X + CAPT_DOOR_W / 2     # +2.35
        # Kick wall east of captain's door: x=capt_door_e_edge..WALL_E
        kick_w = WALL_E - capt_door_e_edge
        _wall_box("capt_S_kick_E",
                  (kick_w, WALL_T, KICK_TOP),
                  ((capt_door_e_edge + WALL_E) / 2,
                   CAPT_S_PART - WALL_T / 2,
                   KICK_TOP / 2),
                  material=MAT_PARTITION,
                  wall_id="capt_south", wall_normal=(0, -1, 0))
        # Door lintel: above door (z=CAPT_DOOR_H..GLASS_TOP) over door span
        capt_lintel_h = GLASS_TOP - CAPT_DOOR_H
        _wall_box("capt_S_door_lintel",
                  (CAPT_DOOR_W, WALL_T, capt_lintel_h),
                  (CAPT_DOOR_X, CAPT_S_PART - WALL_T / 2,
                   CAPT_DOOR_H + capt_lintel_h / 2),
                  material=MAT_PARTITION,
                  wall_id="capt_south", wall_normal=(0, -1, 0))
        # Top frame: above glass (z=GLASS_TOP..H), full partition width
        capt_top_h = H - GLASS_TOP
        capt_S_partition_w = WALL_E - CAPT_W_PART
        _wall_box("capt_S_top_frame",
                  (capt_S_partition_w, WALL_T, capt_top_h),
                  ((CAPT_W_PART + WALL_E) / 2,
                   CAPT_S_PART - WALL_T / 2,
                   GLASS_TOP + capt_top_h / 2),
                  material=MAT_PARTITION,
                  wall_id="capt_south", wall_normal=(0, -1, 0))

        # --- West partition (x=CAPT_W_PART), spans y=CAPT_S_PART..WALL_N ---
        capt_W_partition_d = WALL_N - CAPT_S_PART
        # Kick wall: full partition length
        _wall_box("capt_W_kick",
                  (WALL_T, capt_W_partition_d, KICK_TOP),
                  (CAPT_W_PART - WALL_T / 2,
                   (CAPT_S_PART + WALL_N) / 2,
                   KICK_TOP / 2),
                  material=MAT_PARTITION,
                  wall_id="capt_west", wall_normal=(-1, 0, 0))
        # Top frame: full partition length
        _wall_box("capt_W_top_frame",
                  (WALL_T, capt_W_partition_d, capt_top_h),
                  (CAPT_W_PART - WALL_T / 2,
                   (CAPT_S_PART + WALL_N) / 2,
                   GLASS_TOP + capt_top_h / 2),
                  material=MAT_PARTITION,
                  wall_id="capt_west", wall_normal=(-1, 0, 0))

        # === CAPTAIN'S DOOR (closed, on south partition) ===
        _interior_door_closed(
            "capt_door",
            location=(CAPT_DOOR_X, CAPT_S_PART, CAPT_DOOR_H / 2),
            size_wh=(CAPT_DOOR_W, CAPT_DOOR_H),
            facing_deg=180,    # faces south (into the bullpen)
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === DETECTIVE DESKS — PAIR 1 (west) ===
        # Two desks pushed together long-edge-to-long-edge form a
        # 1.5×1.5 partner work island. Detectives face each other.
        _rect_table(
            "desk_pair1_N",
            location_xy=(PAIR1_X, PAIR1_DESK_N_Y),
            size_xyz=(DESK_LEN, DESK_DEEP, DESK_H),
            mat_top=MAT_DESK_TOP,
            mat_legs=MAT_DESK_LEG,
            leg_inset=0.10,
        )
        _rect_table(
            "desk_pair1_S",
            location_xy=(PAIR1_X, PAIR1_DESK_S_Y),
            size_xyz=(DESK_LEN, DESK_DEEP, DESK_H),
            mat_top=MAT_DESK_TOP,
            mat_legs=MAT_DESK_LEG,
            leg_inset=0.10,
        )

        # === DETECTIVE DESKS — PAIR 2 (east-south) ===
        _rect_table(
            "desk_pair2_N",
            location_xy=(PAIR2_X, PAIR2_DESK_N_Y),
            size_xyz=(DESK_LEN, DESK_DEEP, DESK_H),
            mat_top=MAT_DESK_TOP,
            mat_legs=MAT_DESK_LEG,
            leg_inset=0.10,
        )
        _rect_table(
            "desk_pair2_S",
            location_xy=(PAIR2_X, PAIR2_DESK_S_Y),
            size_xyz=(DESK_LEN, DESK_DEEP, DESK_H),
            mat_top=MAT_DESK_TOP,
            mat_legs=MAT_DESK_LEG,
            leg_inset=0.10,
        )

        # === DETECTIVE OFFICE CHAIRS ===
        # Pair 1 chair A (north of pair 1, facing south)
        _office_chair(
            "chair_pair1_A",
            seat_center_xy=(PAIR1_X, +0.625),
            facing_deg=180,
            mat_frame=MAT_CHAIR_FRAME,
            mat_seat=MAT_CHAIR_SEAT,
        )
        # Pair 1 chair B (south of pair 1, facing north)
        _office_chair(
            "chair_pair1_B",
            seat_center_xy=(PAIR1_X, -1.625),
            facing_deg=0,
            mat_frame=MAT_CHAIR_FRAME,
            mat_seat=MAT_CHAIR_SEAT,
        )
        # Pair 2 chair C (north of pair 2, facing south)
        _office_chair(
            "chair_pair2_C",
            seat_center_xy=(PAIR2_X, +0.625),
            facing_deg=180,
            mat_frame=MAT_CHAIR_FRAME,
            mat_seat=MAT_CHAIR_SEAT,
        )
        # Pair 2 chair D (south of pair 2, facing north)
        _office_chair(
            "chair_pair2_D",
            seat_center_xy=(PAIR2_X, -1.625),
            facing_deg=0,
            mat_frame=MAT_CHAIR_FRAME,
            mat_seat=MAT_CHAIR_SEAT,
        )

        # === CAPTAIN'S DESK + CHAIR (inside captain's office) ===
        _rect_table(
            "capt_desk",
            location_xy=(CAPT_DESK_X, CAPT_DESK_Y),
            size_xyz=(1.5, 0.75, 0.75),
            mat_top=MAT_DESK_TOP,
            mat_legs=MAT_DESK_LEG,
            leg_inset=0.10,
        )
        _office_chair(
            "capt_chair",
            seat_center_xy=(CAPT_DESK_X, CAPT_DESK_Y + 0.65),
            facing_deg=180,    # facing south, toward captain's door
            mat_frame=MAT_CHAIR_FRAME,
            mat_seat=MAT_CHAIR_SEAT,
        )

        # === FILING CABINETS (west wall, north section) ===
        # 4 cabinets at y=+1.20, +1.70, +2.20, +2.70
        cab_x = WALL_W + 0.50 / 2    # against west wall, depth 0.50
        for i, cy in enumerate([+1.20, +1.70, +2.20, +2.70]):
            _filing_cabinet(
                f"file_cab_{i}",
                location_xy=(cab_x, cy),
                facing_deg=90,    # drawers face east (into bullpen)
                mat_body=MAT_CABINET,
                mat_handle=MAT_HANDLE,
            )

        # === EVIDENCE BOARD (south wall, centered) ===
        BOARD_W       = 2.5
        BOARD_H       = 1.5
        BOARD_X       = 0.0
        BOARD_Z_CENTER = 1.55    # range z=0.80..2.30
        BOARD_T       = 0.04
        FRAME_T       = 0.04
        # Mount surface just inside south wall (offset from wall by 0.02)
        board_y = WALL_S + BOARD_T / 2 + 0.001
        # Board surface (the white/cork pinning area)
        box("evidence_board_surface",
            (BOARD_W, BOARD_T, BOARD_H),
            (BOARD_X, board_y, BOARD_Z_CENTER),
            material=MAT_BOARD_SURFACE)
        # Frame on 4 sides
        for side in ('top', 'bot', 'L', 'R'):
            if side == 'top':
                fw = BOARD_W + 2 * FRAME_T
                fh = FRAME_T
                fx = BOARD_X
                fz = BOARD_Z_CENTER + BOARD_H / 2 + FRAME_T / 2
            elif side == 'bot':
                fw = BOARD_W + 2 * FRAME_T
                fh = FRAME_T
                fx = BOARD_X
                fz = BOARD_Z_CENTER - BOARD_H / 2 - FRAME_T / 2
            elif side == 'L':
                fw = FRAME_T
                fh = BOARD_H
                fx = BOARD_X - BOARD_W / 2 - FRAME_T / 2
                fz = BOARD_Z_CENTER
            else:    # 'R'
                fw = FRAME_T
                fh = BOARD_H
                fx = BOARD_X + BOARD_W / 2 + FRAME_T / 2
                fz = BOARD_Z_CENTER
            box(f"evidence_board_frame_{side}",
                (fw, BOARD_T + 0.01, fh),
                (fx, board_y, fz),
                material=MAT_BOARD_FRAME)

        # === LIGHTING ===
        # 4 ceiling fluorescent panels in main bullpen (grid layout)
        for tag, lx, ly in [
            ('NW', -2.0, +1.5),
            ('NE', +0.5, +1.0),    # offset east, away from captain's office
            ('SW', -2.0, -2.0),
            ('SE', +1.0, -2.0),
        ]:
            _ceiling_fluorescent(
                f"fluor_{tag}",
                location_xy=(lx, ly),
                ceiling_z=H,
                size_xy=(1.20, 0.30),
                light_energy=300,
            )
        # 1 fluorescent in captain's office
        _ceiling_fluorescent(
            "fluor_capt",
            location_xy=(CAPT_DESK_X, CAPT_DESK_Y - 0.5),
            ceiling_z=H,
            size_xy=(1.20, 0.30),
            light_energy=250,
        )

        # Daylight shaft from north window
        spot_light(
            "win_N_shaft",
            energy=300,
            color=(0.95, 0.97, 1.0),    # slightly cool daylight
            location=(WIN_X, WALL_N + 1.5, 1.8),
            target_location=(WIN_X, -1.0, 0.6),
            cone_deg=80.0, blend=0.5,
        )

        # === ACTION ZONES ===

        # detective_pair1_N_zone — chair A seat
        action_zone(
            ac, "detective_pair1_N_zone",
            (PAIR1_X, +0.625, 0.45),
            facing_deg=180,    # facing south, toward desk
            archetype_tags=[
                "single_seated", "seated_at_desk",
                "detective_at_work", "phone_call_seated",
                "looking_at_screen", "paperwork",
                "two_shot_partner_across_desk",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # detective_pair2_S_zone — chair D seat
        action_zone(
            ac, "detective_pair2_S_zone",
            (PAIR2_X, -1.625, 0.45),
            facing_deg=0,    # facing north, toward desk
            archetype_tags=[
                "single_seated", "seated_at_desk",
                "detective_at_work", "phone_call_seated",
                "two_shot_partner_across_desk",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # captain_seat_zone — captain's chair behind captain's desk
        action_zone(
            ac, "captain_seat_zone",
            (CAPT_DESK_X, CAPT_DESK_Y + 0.65, 0.45),
            facing_deg=180,    # facing south, toward door
            archetype_tags=[
                "single_seated", "seated_at_desk",
                "captain_position", "authority_seat",
                "boss_chair", "delivering_orders",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # captain_door_zone — outside captain's office, just south of door
        action_zone(
            ac, "captain_door_zone",
            (CAPT_DOOR_X, CAPT_S_PART - 0.60, 0),
            facing_deg=0,    # facing north toward door
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "summoned_to_captain", "leaving_captain",
                "watching_through_glass", "eavesdropping_outside_office",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # evidence_board_zone — at the case board, presenting the case
        action_zone(
            ac, "evidence_board_zone",
            (BOARD_X, WALL_S + 0.80, 0),
            facing_deg=180,    # facing south, toward the board
            archetype_tags=[
                "single_close", "presenting_case",
                "explaining_to_team", "examining_evidence",
                "pinning_photo", "string_theory_moment",
                "group_at_board",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.6,
        )

        # bullpen_aisle_zone — south of both desk pairs, in the open
        # entry foyer area. Useful for "address the bullpen" beats
        # where someone stands central and calls out to all detectives.
        action_zone(
            ac, "bullpen_aisle_zone",
            (0.0, -2.0, 0),
            facing_deg=0,
            archetype_tags=[
                "single_traversing", "walk_and_talk",
                "passing_through", "calling_across_room",
                "group_meeting_standing", "addressing_the_room",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.6,
        )

        # bullpen_entry_zone — at the entry door (east wall, south)
        action_zone(
            ac, "bullpen_entry_zone",
            (WALL_E - 0.60, ENTRY_DOOR_Y, 0),
            facing_deg=270,    # facing west, into bullpen
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "entering_bullpen", "leaving_bullpen",
                "bringing_in_suspect", "perp_walk",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("desk_pair1_N_C",
                (PAIR1_X, PAIR1_DESK_N_Y, DESK_H))
        ac.snap("desk_pair1_S_C",
                (PAIR1_X, PAIR1_DESK_S_Y, DESK_H))
        ac.snap("desk_pair2_N_C",
                (PAIR2_X, PAIR2_DESK_N_Y, DESK_H))
        ac.snap("desk_pair2_S_C",
                (PAIR2_X, PAIR2_DESK_S_Y, DESK_H))
        ac.snap("capt_desk_C",
                (CAPT_DESK_X, CAPT_DESK_Y, 0.75))
        ac.snap("evidence_board_C",
                (BOARD_X, board_y, BOARD_Z_CENTER))
        ac.snap("file_cabinet_C",
                (cab_x, +1.95, 1.30))    # top of middle cabinet

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -2.00, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 7.00 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -2.00, 1.5))
        ac.snap("anchor_target_wall_north", (0, 3.50, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 2.00, 1.5))
        ac.snap("anchor_target_wall_south", (0, -3.50, 1.5))

        ac.snap("anchor_cam_wall_east", (-2.50, 0, 1.5))
        ac.snap("anchor_target_wall_east", (4.00, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (2.50, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-4.00, 0, 1.5))
