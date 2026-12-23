"""
standing_sets/records_room.py
=============================
Standing set builder for records_room.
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


@register_set("records_room")
def build_records_room():
    """Records room — 8.0m × 10.0m × 3.0m. Institutional archive
    with 4 long parallel shelf rows (each 6m long × 2.10m tall)
    running north-south, creating cinematic aisle sightlines.
    Reading desk at north end for spreading out files. Single
    door at south wall opens directly onto the central aisle.

    Cinematic vocabulary:
      - The detective digging through old case files (the
        iconic "looking for the lead" beat)
      - The reporter searching old archives at midnight, alone
      - The whistleblower copying classified documents
      - The lawyer pulling old case files (the law firm
        associate sent to find one specific binder)
      - The clandestine meeting between shelves — two
        characters whispering across an aisle, hidden from view
      - The midnight infiltration — sneaking in after hours,
        flashlight beam down the aisle
      - The stack of boxes about to fall — comedic or dramatic
      - The "I found it!" reveal — pulling a specific file from
        the shelf, holding it up to the fluorescent light
      - The cardboard box being carried out — leaving with the
        evidence
      - The long tracking shot — camera following character
        down the central aisle, shelves receding into perspective
      - The ladder reach — actor climbing for a top-shelf box
      - The dust cloud — pulling a long-untouched file
      - The labyrinthine search — character lost in the rows

    Distinguished from existing sets:
      - vs office_open_floor: NOT working desks for staff —
        this is STORAGE, with shelves replacing cubicles.
      - vs warehouse: NOT industrial pallets — this is
        document/file storage with folders, binders, boxes,
        on tall metal shelving with narrow aisles.
      - vs judges_chambers: institutional archive (could be
        any organization's records room — court, news, gov,
        corporate), not personal study.
      - vs office_break_room / office_reception: not a
        social/work space, archival storage with one small
        reading area only.
      - First set with: LONG PARALLEL SHELF ROWS as the
        defining geometry (4 shelves, each 6m long, creating
        narrow aisles of cinematic perspective depth),
        VERTICAL TIERED SHELVING with multiple levels of
        contents visible.

    Layout (origin at floor center, door on SOUTH wall):
      - Floor: LINOLEUM_PALE (institutional pale linoleum)
      - Walls (all 4): WALL_PAINT_OFF_WHITE (faded
        institutional paint — NB2 paints water stains,
        scuff marks, faded labels)
      - Ceiling: WALL_PAINT_OFF_WHITE
      - 4 PARALLEL SHELF ROWS at x = -3, -1, +1, +3:
        * Each shelf is 0.50m deep (along x) × 6.0m long
          (along y, from y=-3 to y=+3) × 2.10m tall
        * Each shelf has 5 contents levels with 4 dividers
          between them, plus kickplate at floor and top cap
        * Contents alternate: WOOD_DARK (boxes/binders),
          FABRIC_NEUTRAL (folders), PAPER_WHITE (paper
          stacks — light highlight middle for value variety),
          FABRIC_NEUTRAL, WOOD_DARK
        * 4 corner posts per shelf at the corners
        * Frame elements (kickplate, dividers, top cap,
          posts): STEEL_GREY_DARK
      - AISLES between shelves:
        * Side aisles (next to W and E walls): 0.75m
          wide each (the "squeeze through" aisles)
        * Inner aisles (between adjacent shelf rows):
          1.50m wide each — comfortable for browsing
          and tracking shots, narrow enough to feel
          intimate
        * Central aisle (between shelves 2 and 3):
          1.50m wide — door opens directly onto this
          aisle for the iconic "looking down the
          archive" entrance shot
      - READING DESK at north end:
        * Position: (0, +4.0, 0)
        * Size: 2.0m × 0.80m × 0.75m
        * Material: WOOD_DARK top + STEEL_GREY_DARK legs
      - 1 READING CHAIR south of desk:
        * Position: (0, +3.30) facing north (toward desk)
        * _dining_chair (institutional plain chair)
      - DOOR on south wall, centered at x=0:
        * Single 1.0m wide swing door
        * Walker enters and looks directly down the
          central aisle (the iconic entrance shot)
      - 6 ceiling fluorescents (3 columns × 2 rows over
        the inner aisles, energy 180 — the institutional
        cool-white archive feel without bleaching)

    Materials — institutional archive vocabulary:
      - Floor: LINOLEUM_PALE
      - Walls: WALL_PAINT_OFF_WHITE
      - Ceiling: WALL_PAINT_OFF_WHITE
      - Shelf frames (kickplate, dividers, top cap, posts):
        STEEL_GREY_DARK (the dark anchor — 4 large dark
        masses creating value contrast against pale
        room)
      - Shelf contents level 1, 5: WOOD_DARK (warm dark)
      - Shelf contents level 2, 4: FABRIC_NEUTRAL (mid)
      - Shelf contents level 3 (middle): PAPER_WHITE
        (light highlight, value variety)
      - Reading desk top: WOOD_DARK
      - Reading desk legs: STEEL_GREY_DARK
      - Reading chair frame: WOOD_DARK
      - Reading chair seat/back: FABRIC_NEUTRAL
      - Door: WOOD_DARK + STEEL_GREY_DARK trim

    Action zones (5):
      central_aisle_zone        — actor in center of central
                                  aisle, facing N (looking down
                                  the long sightline — the
                                  iconic tracking-shot pose)
      west_aisle_browsing_zone  — actor in W inner aisle facing E
                                  (browsing shelf 2 for a file —
                                  the pulling-files-from-shelf
                                  pose)
      east_aisle_browsing_zone  — actor in E inner aisle facing W
                                  (browsing shelf 3)
      reading_desk_zone         — actor seated at reading desk
                                  facing N (spreading out files,
                                  late-night research, lone
                                  researcher)
      door_zone                 — actor at south door (entering
                                  the archives, leaving with
                                  files)

    Iconic shots:
      - Central aisle wide: camera at door at z=1.5 looking
        N down the central aisle, shelves receding to the
        reading desk at the back wall — the dramatic
        "archive perspective" master shot
      - Tracking down aisle: camera tracking with character
        walking N, shelves slipping by on both sides
      - Behind the shelf reveal: camera behind one shelf
        looking down the aisle, character emerging into
        view from the next aisle over
      - Pulling the file: tight on character's hands at
        eye-level shelf (z=1.50), pulling a folder out,
        dust falling
      - Reading desk wide: camera in central aisle looking
        N at reading desk at the back, character seated
        with files spread out, single pool of fluorescent
        light overhead
      - Across the aisle: 2-shot of two characters in
        adjacent aisles, separated by a shelf row,
        whispering across (the clandestine meeting beat)
      - High angle from shelf top: camera up at z=2.5
        looking down at the aisles, geometric grid of
        shelves like a maze
    """
    with AssetCollection("records_room") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 8.0
        D = 10.0
        H = 3.0
        WALL_T = 0.10
        WALL_S = -D / 2     # -5.0
        WALL_N = +D / 2     # +5.0
        WALL_E = +W / 2     # +4.0
        WALL_W = -W / 2     # -4.0

        # Shelves (4 parallel rows running N-S)
        SHELF_X_POSITIONS = [-3.0, -1.0, +1.0, +3.0]
        SHELF_DEPTH = 0.50      # along X
        SHELF_LEN = 6.0         # along Y, from y=-3 to +3
        SHELF_HEIGHT = 2.10

        # 5 contents levels per shelf
        # Level z-ranges: 0.10-0.46, 0.50-0.86, 0.90-1.26, 1.30-1.66, 1.70-2.06
        # Contents are 0.36m thick with 0.04m gap (divider) between them
        SHELF_LEVEL_CONTENTS = [
            ("WOOD_DARK",       0.28),    # level 1 (bottom — heavy boxes)
            ("FABRIC_NEUTRAL",  0.68),    # level 2 (folders)
            ("PAPER_WHITE",     1.08),    # level 3 (paper stacks — light highlight)
            ("FABRIC_NEUTRAL",  1.48),    # level 4 (folders)
            ("WOOD_DARK",       1.88),    # level 5 (top — boxes)
        ]
        SHELF_LEVEL_HEIGHT = 0.36
        SHELF_DIVIDER_Z = [0.48, 0.88, 1.28, 1.68]    # between levels
        SHELF_TOP_CAP_Z = 2.08

        # Reading desk (north end)
        DESK_X = 0.0
        DESK_Y = +4.0
        DESK_W = 2.0
        DESK_D = 0.80
        DESK_H = 0.75

        # Reading chair (south of desk)
        CHAIR_X = 0.0
        CHAIR_Y = +3.30

        # Door (south wall, centered)
        DOOR_X = 0.0
        DOOR_W = 1.0
        DOOR_H = 2.10

        # === MATERIALS ===
        MAT_FLOOR        = "LINOLEUM_PALE"
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_SHELF_FRAME  = "STEEL_GREY_DARK"
        MAT_DESK_TOP     = "WOOD_DARK"
        MAT_DESK_LEGS    = "STEEL_GREY_DARK"
        MAT_CHAIR_FRAME  = "WOOD_DARK"
        MAT_CHAIR_SEAT   = "FABRIC_NEUTRAL"
        MAT_DOOR         = "WOOD_DARK"
        MAT_DOOR_TRIM    = "STEEL_GREY_DARK"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"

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

        # === N, E, W WALLS ===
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

        # === DOOR ===
        _interior_door_closed(
            "records_door",
            location=(DOOR_X, WALL_S, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=0,
            mat_door=MAT_DOOR,
            mat_trim=MAT_DOOR_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === SHELVES (4 parallel rows running N-S) ===
        for shelf_idx, sx in enumerate(SHELF_X_POSITIONS, start=1):
            tag = f"shelf_{shelf_idx}"

            # Kickplate at floor
            box(f"{tag}_kickplate",
                (SHELF_DEPTH, SHELF_LEN, 0.10),
                (sx, 0, 0.05),
                material=MAT_SHELF_FRAME)

            # 5 contents levels (alternating materials per level)
            for lvl_idx, (mat, z_c) in enumerate(
                    SHELF_LEVEL_CONTENTS, start=1):
                box(f"{tag}_contents_L{lvl_idx}",
                    (SHELF_DEPTH - 0.02, SHELF_LEN - 0.05,
                     SHELF_LEVEL_HEIGHT),
                    (sx, 0, z_c),
                    material=mat)

            # 4 horizontal dividers (visible between contents levels)
            for div_idx, dz in enumerate(SHELF_DIVIDER_Z, start=1):
                box(f"{tag}_divider_{div_idx}",
                    (SHELF_DEPTH, SHELF_LEN, 0.04),
                    (sx, 0, dz),
                    material=MAT_SHELF_FRAME)

            # Top cap
            box(f"{tag}_top_cap",
                (SHELF_DEPTH, SHELF_LEN, 0.04),
                (sx, 0, SHELF_TOP_CAP_Z),
                material=MAT_SHELF_FRAME)

            # 4 corner posts
            for tag_corner, dx, dy in [
                ('SW', -SHELF_DEPTH / 2 + 0.025, -SHELF_LEN / 2 + 0.025),
                ('SE', +SHELF_DEPTH / 2 - 0.025, -SHELF_LEN / 2 + 0.025),
                ('NW', -SHELF_DEPTH / 2 + 0.025, +SHELF_LEN / 2 - 0.025),
                ('NE', +SHELF_DEPTH / 2 - 0.025, +SHELF_LEN / 2 - 0.025),
            ]:
                box(f"{tag}_post_{tag_corner}",
                    (0.05, 0.05, SHELF_HEIGHT),
                    (sx + dx, dy, SHELF_HEIGHT / 2),
                    material=MAT_SHELF_FRAME)

        # === READING DESK (north end) ===
        _rect_table("reading_desk",
                    location_xy=(DESK_X, DESK_Y),
                    size_xyz=(DESK_W, DESK_D, DESK_H),
                    mat_top=MAT_DESK_TOP,
                    mat_legs=MAT_DESK_LEGS)

        # === READING CHAIR ===
        _dining_chair("reading_chair",
                      seat_center_xy=(CHAIR_X, CHAIR_Y),
                      facing_deg=0,    # facing N (toward desk)
                      mat_frame=MAT_CHAIR_FRAME,
                      mat_seat=MAT_CHAIR_SEAT)

        # === LIGHTING ===
        # 6 ceiling fluorescents (3 columns over inner aisles × 2 rows)
        # at energy 180 — moderate ambient that lets the
        # institutional-pale walls and dark shelf masses read clearly
        # without bleaching out
        for fx in [-2.0, 0.0, +2.0]:
            for fy in [-2.5, +2.5]:
                _ceiling_fluorescent(
                    f"ceil_fluor_{fx:+.1f}_{fy:+.1f}".replace('+', 'p').replace('-', 'n').replace('.', '_'),
                    location_xy=(fx, fy),
                    ceiling_z=H,
                    size_xy=(1.20, 0.30),
                    light_energy=180)

        # === ACTION ZONES ===

        # central_aisle_zone — long sightline tracking shot
        action_zone(ac, "central_aisle_zone",
                    (0, 0, 0),
                    facing_deg=0,    # looking N down the aisle
                    archetype_tags=[
                        "single_close", "in_central_aisle",
                        "looking_down_aisle",
                        "the_long_sightline_tracking_shot",
                        "between_shelves_walking",
                        "the_archive_aisle_pose",
                        "the_searching_for_a_lead_pose",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # west_aisle_browsing_zone — browsing shelf 2 from the west
        action_zone(ac, "west_aisle_browsing_zone",
                    (-2.0, 0, 0),
                    facing_deg=90,    # facing E (toward shelf 2)
                    archetype_tags=[
                        "single_close", "browsing_shelf",
                        "pulling_a_file_from_shelf",
                        "the_searching_archive_pose",
                        "scanning_for_a_specific_box",
                        "the_detective_at_the_shelf_pose",
                        "reading_a_label_close_up",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # east_aisle_browsing_zone — browsing shelf 3 from the east
        action_zone(ac, "east_aisle_browsing_zone",
                    (+2.0, 0, 0),
                    facing_deg=270,    # facing W (toward shelf 3)
                    archetype_tags=[
                        "single_close", "browsing_shelf",
                        "pulling_a_file_from_shelf",
                        "the_searching_archive_pose",
                        "scanning_for_a_specific_box",
                        "the_reporter_finding_evidence_pose",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # reading_desk_zone — seated at desk
        action_zone(ac, "reading_desk_zone",
                    (CHAIR_X, CHAIR_Y, 0.45),
                    facing_deg=0,    # facing N (toward desk)
                    archetype_tags=[
                        "single_seated", "at_reading_desk",
                        "spreading_files_on_table",
                        "the_late_night_research_pose",
                        "studying_documents",
                        "the_lone_researcher_at_desk",
                        "the_breakthrough_moment_at_desk",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # door_zone — at south door
        action_zone(ac, "door_zone",
                    (DOOR_X, WALL_S + 0.50, 0),
                    facing_deg=0,    # facing N (entering)
                    archetype_tags=[
                        "doorway_threshold", "single_entry",
                        "entering_archives",
                        "the_first_step_into_the_records_room",
                        "leaving_archives_with_files",
                        "the_arrival_at_the_archive",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("reading_desk_top_C",
                (DESK_X, DESK_Y, DESK_H))
        for shelf_idx, sx in enumerate(SHELF_X_POSITIONS, start=1):
            for lvl_idx in range(1, 6):
                z_c = SHELF_LEVEL_CONTENTS[lvl_idx - 1][1]
                ac.snap(f"shelf_{shelf_idx}_L{lvl_idx}_E_face",
                        (sx + SHELF_DEPTH / 2, 0, z_c))
                ac.snap(f"shelf_{shelf_idx}_L{lvl_idx}_W_face",
                        (sx - SHELF_DEPTH / 2, 0, z_c))
        ac.snap("central_aisle_C", (0, 0, 0))
        ac.snap("end_of_central_aisle_N", (0, +3.0, 0))
        ac.snap("end_of_central_aisle_S", (0, -3.0, 0))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -3.50, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 10.00 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -3.50, 1.5))
        ac.snap("anchor_target_wall_north", (0, 5.00, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 3.50, 1.5))
        ac.snap("anchor_target_wall_south", (0, -5.00, 1.5))

        ac.snap("anchor_cam_wall_east", (-2.50, 0, 1.5))
        ac.snap("anchor_target_wall_east", (4.00, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (2.50, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-4.00, 0, 1.5))
