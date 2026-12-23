"""
standing_sets/office_open_floor.py
==================================
Standing set builder for office_open_floor.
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


@register_set("office_open_floor")
def build_office_open_floor():
    """Office — Open Floor + Cubicles. 8.0m × 6.5m × 2.7m.
    The corporate/journalism/tech-startup vocabulary anchor: the
    open-floor working space with 4 cubicles in a 2×2 grid, center
    aisles between them, and the harsh fluorescent lighting that
    reads instantly as "American workplace."

    Distinguished from related sets:
      - Police bullpen has the same architectural template but
        with police-specific cues (evidence bags, bulletin boards
        with case photos, gun-belt lockers, the steel-and-grime
        material palette)
      - Hospital nurses' station has working desks but is
        organized around patient care, not individual workstations
      - Private offices (captain's office, judge's chambers) are
        single-occupant authority spaces; this is the COLLECTIVE
        working space for the rank-and-file
      - Boardrooms are formal meeting spaces; this is daily-grind
        working space

    The cubicle is the structural feature: 1.4m tall fabric
    partition walls forming a 3-walled "U" with the open face
    toward an aisle. Workers sit FACING the back wall (away from
    aisle), monitor against partition, with their BACKS to the
    aisle — the classic cubicle vulnerability that drives the
    entire "someone walks up behind you" cinematic vocabulary.
    Whether played for comedy (a colleague startling), drama (a
    boss demanding to talk), or horror (a stalker arriving), the
    "back to the aisle" geometry IS the dramatic engine.

    Layout (origin at floor center, long axis east-west):
      - 4 cubicles in 2×2 grid:
        NW (-1.5, +1.5) opens south
        NE (+1.5, +1.5) opens south
        SW (-1.5, -1.5) opens north
        SE (+1.5, -1.5) opens north
      - All 4 cubicles open onto the center E-W aisle (y=-0.6 to
        +0.6) — N pair workers face north (back to aisle), S pair
        face south (back to aisle), so the two pairs sit
        back-to-back across the aisle
      - Center N-S aisle: x=-0.6 to +0.6 (1.2m wide, runs from
        south door to north perimeter)
      - Each cubicle: 2.0m × 1.8m with 1.4m tall fabric partitions
        on 3 sides (open face toward aisle)
      - Inside each cubicle: 1.6m × 0.6m desk against back wall,
        office chair, computer monitor on desk facing the worker
      - 2 filing cabinets along north perimeter wall (the "going
        to look something up" beat)
      - Door centered on south wall, opening into the center
        N-S aisle (visitor enters and walks straight up the
        corridor with cubicles on either side)
      - 6 ceiling fluorescents in 3×2 grid (energy 350 — the
        iconic harsh fluorescent overhead)

    Materials — corporate office vocabulary:
      - Floor: CARPET_DARK (the institutional office carpet)
      - Walls + ceiling: WALL_PAINT_OFF_WHITE
      - Cubicle partitions: FABRIC_NEUTRAL (the off-white fabric
        panel that NB2 paints as commercial-cubicle texture —
        Steelcase-style fabric weave, cable slots at top, slight
        wear at corners)
      - Desks: WOOD_MEDIUM (typical office desk laminate)
      - Office chairs: STEEL_GREY_DARK frame + FABRIC_NEUTRAL
        seat (the iconic black-and-gray office chair)
      - Monitors: PLASTIC_BLACK body + EMISSIVE_SCREEN
      - Filing cabinets: STEEL_GREY_DARK body + METAL_BRUSHED_STEEL
        handles (the institutional 4-drawer filing cabinet)

    Action zones (7) — open-floor cinematic vocabulary:
      cubicle_NW_zone        — NW worker at desk, monitor in face,
                               back to aisle, the "head down typing"
                               position
      cubicle_NE_zone        — NE worker, mirror of NW
      cubicle_SW_zone        — SW worker, faces south
      cubicle_SE_zone        — SE worker, faces south
      center_aisle_zone      — at the cross of the aisles, the
                               "boss surveys the floor" position,
                               "addressing the team" beat
      door_zone              — at south door, the entry/exit
      filing_cabinet_zone    — at north filing cabinets, the
                               "going to look something up" beat,
                               the "secret meeting at the
                               cabinets" trope

    Iconic shots this set is built for:
      - The arrival: camera at door looking north up the center
        aisle, cubicles flanking, worker heads visible above
        partitions, fluorescents receding to back wall
      - Behind-the-cubicle stalker: camera at center aisle behind
        a worker's chair, OS shot of monitor with worker's head
        in foreground — the iconic "approaching coworker" or
        "boss arriving" composition
      - The reveal-over-partition: medium of one worker's head
        rising above the partition to look at adjacent cubicle —
        the gossip exchange, the "did you see that email?" beat
      - Wide open-floor: high angle from north corner showing all
        4 cubicles, the tops of monitors, the central aisle's
        cross — establishes scale of the team
      - The address: camera at center aisle facing east or west,
        speaker in foreground addressing the team, multiple
        worker heads visible above partitions reacting
      - At the cabinets: tight on two figures by the filing
        cabinets, the "private conversation in semi-public
        space" beat
    """
    with AssetCollection("office_open_floor") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 8.0
        D = 6.5
        H = 2.7
        WALL_T = 0.10
        WALL_S = -D / 2     # -3.25
        WALL_N = +D / 2     # +3.25
        WALL_E = +W / 2     # +4.0
        WALL_W = -W / 2     # -4.0

        # Cubicle parameters
        CUB_W           = 2.0    # cubicle width (E-W)
        CUB_D           = 1.8    # cubicle depth (N-S)
        PARTITION_T     = 0.05
        PARTITION_H     = 1.40

        # Internal cubicle furniture parameters
        DESK_W_DIM      = 1.60
        DESK_D_DIM      = 0.60
        DESK_H_DIM      = 0.75
        DESK_TOP_T      = 0.04
        MONITOR_W       = 0.45
        MONITOR_T       = 0.04
        MONITOR_H       = 0.30
        CHAIR_OFFSET    = 0.10    # chair offset from cubicle center

        # Cubicle layout (2x2 grid)
        # (tag, cx, cy, open_face) — all open onto center E-W aisle
        CUBICLES = [
            ('NW', -1.5, +1.5, 'S'),
            ('NE', +1.5, +1.5, 'S'),
            ('SW', -1.5, -1.5, 'N'),
            ('SE', +1.5, -1.5, 'N'),
        ]

        # Filing cabinets (along north perimeter)
        FILE_CAB_X_W    = -3.00
        FILE_CAB_X_E    = +3.00
        FILE_CAB_Y      = +2.85    # 0.40m south of N wall (with depth
                                    # 0.50, back at +3.10, 0.15m gap)

        # Door (south wall, centered)
        DOOR_X          = 0.0
        DOOR_W          = 1.00
        DOOR_H          = 2.10

        # === MATERIALS ===
        MAT_FLOOR        = "CARPET_DARK"
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_TRIM         = "STEEL_GREY_DARK"
        MAT_DOOR         = "WOOD_DARK"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"
        MAT_PARTITION    = "FABRIC_NEUTRAL"
        MAT_DESK         = "WOOD_MEDIUM"
        MAT_CHAIR_FRAME  = "STEEL_GREY_DARK"
        MAT_CHAIR_SEAT   = "FABRIC_NEUTRAL"
        MAT_MONITOR_BODY = "PLASTIC_BLACK"
        MAT_MONITOR_SCREEN = "EMISSIVE_SCREEN"
        MAT_KEYBOARD     = "PLASTIC_BLACK"
        MAT_FILING_BODY  = "STEEL_GREY_DARK"
        MAT_FILING_HANDLE = "METAL_BRUSHED_STEEL"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL (with door) ===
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

        # === DOOR ===
        _interior_door_closed(
            "office_door",
            location=(DOOR_X, WALL_S, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=0,    # facing north (into office)
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === CUBICLES (4 cubicles in 2×2 grid) ===
        for tag, cx, cy, open_face in CUBICLES:
            cub_x0 = cx - CUB_W / 2
            cub_x1 = cx + CUB_W / 2
            cub_y0 = cy - CUB_D / 2
            cub_y1 = cy + CUB_D / 2

            # Partition walls (3 walls, skip open face)
            if open_face != 'N':
                box(f"cub_{tag}_wall_N",
                    (CUB_W, PARTITION_T, PARTITION_H),
                    (cx, cub_y1 + PARTITION_T / 2, PARTITION_H / 2),
                    material=MAT_PARTITION)
            if open_face != 'S':
                box(f"cub_{tag}_wall_S",
                    (CUB_W, PARTITION_T, PARTITION_H),
                    (cx, cub_y0 - PARTITION_T / 2, PARTITION_H / 2),
                    material=MAT_PARTITION)
            box(f"cub_{tag}_wall_W",
                (PARTITION_T, CUB_D, PARTITION_H),
                (cub_x0 - PARTITION_T / 2, cy, PARTITION_H / 2),
                material=MAT_PARTITION)
            box(f"cub_{tag}_wall_E",
                (PARTITION_T, CUB_D, PARTITION_H),
                (cub_x1 + PARTITION_T / 2, cy, PARTITION_H / 2),
                material=MAT_PARTITION)

            # Determine desk position based on open face. Pull desk
            # 0.05m away from back wall so desk top overhang doesn't
            # clip the partition.
            if open_face == 'S':    # back wall = N, person faces N
                desk_y_center = cub_y1 - DESK_D_DIM / 2 - 0.05
                chair_y = cy - CHAIR_OFFSET
                face_deg = 0
                monitor_back_y = desk_y_center + DESK_D_DIM / 2 - 0.05
                screen_y = monitor_back_y - MONITOR_T / 2 - 0.005
            else:    # open_face == 'N', back wall = S, person faces S
                desk_y_center = cub_y0 + DESK_D_DIM / 2 + 0.05
                chair_y = cy + CHAIR_OFFSET
                face_deg = 180
                monitor_back_y = desk_y_center - DESK_D_DIM / 2 + 0.05
                screen_y = monitor_back_y + MONITOR_T / 2 + 0.005

            # Desk top (slim slab visible as work surface; with slight
            # overhang on all sides for the typical desk lip)
            box(f"cub_{tag}_desk_top",
                (DESK_W_DIM + 0.04, DESK_D_DIM + 0.04, DESK_TOP_T),
                (cx, desk_y_center, DESK_H_DIM - DESK_TOP_T / 2),
                material=MAT_DESK)
            # End panels (legs at W and E edges of desk; replaces the
            # solid desk body — gives the slim profile that reads as
            # "desk" rather than "block")
            LEG_T = 0.04
            LEG_H = DESK_H_DIM - DESK_TOP_T
            for leg_label, lx_offset in [
                ('legW', -DESK_W_DIM / 2 + LEG_T / 2),
                ('legE', +DESK_W_DIM / 2 - LEG_T / 2),
            ]:
                box(f"cub_{tag}_desk_{leg_label}",
                    (LEG_T, DESK_D_DIM, LEG_H),
                    (cx + lx_offset, desk_y_center, LEG_H / 2),
                    material=MAT_DESK)

            # Keyboard on desk (between worker and monitor)
            if open_face == 'S':
                kb_y = desk_y_center - 0.10
            else:
                kb_y = desk_y_center + 0.10
            box(f"cub_{tag}_keyboard",
                (0.40, 0.15, 0.02),
                (cx, kb_y, DESK_H_DIM + 0.01),
                material=MAT_KEYBOARD)

            # Office chair
            _office_chair(
                f"cub_{tag}_chair",
                seat_center_xy=(cx, chair_y),
                facing_deg=face_deg,
                mat_frame=MAT_CHAIR_FRAME,
                mat_seat=MAT_CHAIR_SEAT,
            )

            # Monitor body (against back wall on desk surface)
            mon_z_center = DESK_H_DIM + MONITOR_H / 2
            box(f"cub_{tag}_monitor_body",
                (MONITOR_W, MONITOR_T, MONITOR_H),
                (cx, monitor_back_y, mon_z_center),
                material=MAT_MONITOR_BODY)
            # Monitor screen (face toward person)
            box(f"cub_{tag}_monitor_screen",
                (MONITOR_W * 0.85, 0.01, MONITOR_H * 0.80),
                (cx, screen_y, mon_z_center),
                material=MAT_MONITOR_SCREEN)

        # === FILING CABINETS (north perimeter) ===
        for tag, fx in [('W', FILE_CAB_X_W), ('E', FILE_CAB_X_E)]:
            _filing_cabinet(
                f"file_cab_{tag}",
                location_xy=(fx, FILE_CAB_Y),
                facing_deg=180,    # facing south, back against N wall
                mat_body=MAT_FILING_BODY,
                mat_handle=MAT_FILING_HANDLE,
            )

        # === LIGHTING (6 ceiling fluorescents in 3×2 grid) ===
        for i, (fx, fy) in enumerate([
            (-2.5, +1.5), (0.0, +1.5), (+2.5, +1.5),    # north row
            (-2.5, -1.5), (0.0, -1.5), (+2.5, -1.5),    # south row
        ]):
            _ceiling_fluorescent(
                f"fluor_{i}",
                location_xy=(fx, fy),
                ceiling_z=H,
                size_xy=(1.20, 0.30),
                light_energy=350,
            )

        # === PRINTER STATION (west wall) ===
        # Small stand with printer on top. Centered at x = -3.75, y = 0.0
        box("printer_stand", (0.50, 0.60, 0.75), (-3.75, 0.0, 0.375), material="STEEL_GREY_DARK")
        box("printer_body", (0.40, 0.50, 0.30), (-3.75, 0.0, 0.75 + 0.15), material="PLASTIC_BLACK")
        box("printer_paper_tray", (0.30, 0.40, 0.02), (-3.65, 0.0, 0.75 + 0.30 + 0.01), material="PAPER_WHITE")

        # === WATER COOLER (east wall) ===
        # Classic bottled water dispenser. Centered at x = +3.75, y = 0.0
        cylinder("water_cooler_base", 0.18, 0.90, (+3.75, 0.0, 0.45), segments=16, material="PLASTIC_BLACK")
        cylinder("water_cooler_bottle", 0.16, 0.45, (+3.75, 0.0, 0.90 + 0.225), segments=16, material="GLASS_CLEAR")
        cylinder("water_cooler_dispenser", 0.04, 0.40, (+3.75 - 0.13, +0.08, 0.60), segments=8, material="METAL_BRUSHED_STEEL")

        # === ACTION ZONES ===

        # 4 cubicle worker zones
        for tag, cx, cy, open_face in CUBICLES:
            chair_y = cy - CHAIR_OFFSET if open_face == 'S' else cy + CHAIR_OFFSET
            face_deg = 0 if open_face == 'S' else 180
            action_zone(
                ac, f"cubicle_{tag}_zone",
                (cx, chair_y, 0.45),
                facing_deg=face_deg,
                archetype_tags=[
                    "single_seated", "at_desk", "in_cubicle",
                    "office_worker_position", "looking_at_monitor",
                    "typing_at_keyboard", "phone_to_ear",
                    "head_down_working", "back_to_aisle",
                    "fluorescent_lit_seated",
                ],
                valid_yaw_arc=[0, 360],
                footprint_radius=0.4,
            )

        # center_aisle_zone — at the cross of aisles
        action_zone(
            ac, "center_aisle_zone",
            (0, 0, 0),
            facing_deg=0,
            archetype_tags=[
                "single_close", "in_aisle",
                "boss_walking_past", "between_cubicles",
                "addressing_team", "delivering_news_to_office",
                "the_arrival_at_team", "office_corridor",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # door_zone — at south door
        action_zone(
            ac, "door_zone",
            (DOOR_X, WALL_S + 0.50, 0),
            facing_deg=0,
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "entering_office", "leaving_office",
                "the_arrival", "starting_the_day",
                "ending_the_day",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # filing_cabinet_zone — at east filing cabinet
        action_zone(
            ac, "filing_cabinet_zone",
            (FILE_CAB_X_E, FILE_CAB_Y - 0.55, 0),
            facing_deg=0,
            archetype_tags=[
                "single_close", "at_filing_cabinet",
                "filing_papers", "looking_up_records",
                "drawer_open", "rifling_through_files",
                "private_conversation_at_cabinets",
                "at_records",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # at_printer_zone — at the printer
        action_zone(
            ac, "at_printer_zone",
            (-3.20, 0.0, 0),
            facing_deg=270,    # facing west, toward printer
            archetype_tags=[
                "single_close", "at_printer", "waiting_for_printout",
                "office_worker_standing",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # at_water_cooler_zone — at the water cooler
        action_zone(
            ac, "at_water_cooler_zone",
            (+3.20, 0.0, 0),
            facing_deg=90,     # facing east, toward water cooler
            archetype_tags=[
                "single_close", "at_water_cooler", "drinking_water",
                "office_gossip", "office_worker_standing",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # === PROP ATTACHMENT SNAPS ===
        for tag, cx, cy, open_face in CUBICLES:
            if open_face == 'S':
                desk_y = cy + CUB_D / 2 - DESK_D_DIM / 2 - 0.05
                chair_y_snap = cy - CHAIR_OFFSET
                monitor_y = desk_y + DESK_D_DIM / 2 - 0.05
            else:
                desk_y = cy - CUB_D / 2 + DESK_D_DIM / 2 + 0.05
                chair_y_snap = cy + CHAIR_OFFSET
                monitor_y = desk_y - DESK_D_DIM / 2 + 0.05
            ac.snap(f"cub_{tag}_desk_top_C",
                    (cx, desk_y, DESK_H_DIM))
            ac.snap(f"cub_{tag}_chair_seat",
                    (cx, chair_y_snap, 0.45))
            ac.snap(f"cub_{tag}_monitor_screen",
                    (cx, monitor_y, DESK_H_DIM + MONITOR_H / 2))
        ac.snap("file_cab_W_top",
                (FILE_CAB_X_W, FILE_CAB_Y, 1.30))
        ac.snap("file_cab_E_top",
                (FILE_CAB_X_E, FILE_CAB_Y, 1.30))
        ac.snap("printer_top", (-3.75, 0.0, 0.75))
        ac.snap("water_cooler_top", (+3.75, 0.0, 0.90))
        ac.snap("center_aisle_floor",
                (0, 0, 0.001))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -1.75, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 6.50 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -1.75, 1.5))
        ac.snap("anchor_target_wall_north", (0, 3.25, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 1.75, 1.5))
        ac.snap("anchor_target_wall_south", (0, -3.25, 1.5))

        ac.snap("anchor_cam_wall_east", (-2.50, 0, 1.5))
        ac.snap("anchor_target_wall_east", (4.00, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (2.50, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-4.00, 0, 1.5))
