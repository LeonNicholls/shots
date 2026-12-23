"""
standing_sets/locker_room.py
============================
Standing set builder for locker_room.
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


@register_set("locker_room")
def build_locker_room():
    """Locker room — 8.0m × 6.0m × 2.7m. Informal communal prep
    space. Rows of vertical metal lockers along east and west
    walls (8 lockers per wall, 16 total). Two long changing benches
    running north-south parallel to the lockers. 3-sink vanity
    counter with mirror at the north wall (the shaving/grooming
    cinematic). Single door on south wall opens onto the central
    aisle. Generic enough to read as sports, police, or military
    locker room — NB2 paints uniform / equipment context from
    prompt.

    Cinematic vocabulary:
      - The pre-game pep talk — coach addresses team in middle of
        room, players seated on benches looking up, full uniforms
      - The post-loss silence — heads hung on the bench, gear
        scattered on the floor, the camera holds in stillness
      - The cop suiting up at start of shift — vest, badge,
        sidearm into duty belt, last look in the mirror before
        going out
      - The cop unloading after a long shift — badge tossed in
        locker, gear stripped off, exhausted slump on bench
      - The military squad gearing up — helmets clipped, vests
        zipped, weapons checked, the team moves as one
      - The hidden contraband / evidence in a locker — someone
        pulls something out from behind the gear, the reveal beat
      - The locker-room confrontation — argument escalating
        between team members, often physical
      - The rookie hazing — older players cornering the new guy
      - The mirror moment — character at sink, shaving, looking
        at themselves, the introspective beat
      - The "I'm hanging it up" beat — final cleanout of the
        locker, packing gear into a duffel, the retirement scene
      - The phone-call-in-the-locker-room — quick private call
        away from the field/shift
      - The team huddle break — players bursting out of the room
        toward the door to take the field

    Distinguished from existing sets:
      - vs office_break_room: PHYSICAL-ACTIVITY prep space, rows
        of vertical lockers (not cabinets), bench seating (not
        round dining table), no kitchen / coffee station, mirror
        + vanity for grooming.
      - vs prison_cell: free people in COMMUNAL informal space,
        no bars, more open, has benches and grooming station,
        decentralized identity (no one's "cell").
      - vs tavern: not social drinking — institutional gear/
        changing space.
      - First set with: ROWS OF VERTICAL FULL-HEIGHT METAL
        LOCKERS as defining wall feature (16 lockers, 8 per
        wall), CHANGING BENCHES parallel to lockers,
        VANITY+MIRROR grooming station.

    Layout (origin at floor center, door on SOUTH wall centered):
      - Floor: LINOLEUM_PALE (institutional easy-clean tile —
        NB2 paints subtle wet patches near showers)
      - Walls: WALL_PAINT_OFF_WHITE
      - Ceiling: WALL_PAINT_OFF_WHITE
      - 16 LOCKERS (vertical full-height metal):
        * 8 along W wall (x range -4.00 to -3.55), 8 along E
          wall (x range +3.55 to +4.00)
        * Each locker: 0.45m deep × 0.49m wide × 1.80m tall,
          centered at z=0.90
        * Y centers: -1.75, -1.25, -0.75, -0.25, +0.25, +0.75,
          +1.25, +1.75 (8 lockers spaced 0.50m apart, total
          y span ~4m — leaves 1m gap each end of wall)
        * 0.01m gaps between adjacent lockers (visible seams
          at boundaries)
        * Material: STEEL_GREY_DARK (large dark anchor masses
          along both E and W walls)
        * NB2 paints: locker doors with handles, ventilation
          slats, padlocks, name plates, scuff marks
      - 2 CHANGING BENCHES running N-S in the middle:
        * Bench W at x=-1.5, bench E at x=+1.5
        * Each bench: 0.40m × 3.00m × 0.45m (W × L × H)
        * Seat slab: 0.40 × 3.00 × 0.04 at z=0.475
        * 4 metal legs at corners: 0.04 × 0.04 × 0.43 each
        * Material: WOOD_DARK seat + STEEL_GREY_DARK legs
      - VANITY COUNTER on NORTH wall:
        * Counter front body: 4.00m × 0.50m × 0.85m at
          (0, +2.75, 0.425), STEEL_GREY_DARK
        * Counter top: 4.10m × 0.55m × 0.04m at
          (0, +2.725, 0.87) with slight overhang,
          STONE_COUNTER_LIGHT
        * 3 sink basin recesses (using _kitchen_sink_basin)
          at x ∈ {-2, 0, +2}, METAL_BRUSHED_STEEL
        * Mirror above vanity: 4.00 × 0.04 × 1.00 at
          (0, +2.95, 1.50) — z range 1.0 to 2.0
        * Mirror material: METAL_BRUSHED_STEEL (suggests
          reflective surface; NB2 paints reflection from
          prompt context)
      - DOOR on south wall, CENTERED at x=0:
        * Single 1.0m swing door
        * Walker enters and looks straight N down the central
          aisle (between benches), past lockers on both sides,
          to the vanity at the back
      - 6 ceiling fluorescents (3 columns × 2 rows over the
        central aisle and bench positions) at energy 180

    Materials — institutional locker-room vocabulary:
      - Floor: LINOLEUM_PALE (light)
      - Walls: WALL_PAINT_OFF_WHITE (light)
      - Ceiling: WALL_PAINT_OFF_WHITE (light)
      - Lockers: STEEL_GREY_DARK (DARK ANCHORS — 16 vertical
        masses against E and W walls)
      - Bench seats: WOOD_DARK (warm dark mid-tone)
      - Bench legs: STEEL_GREY_DARK
      - Vanity counter front: STEEL_GREY_DARK
      - Vanity counter top: STONE_COUNTER_LIGHT (light highlight)
      - Sink basins: METAL_BRUSHED_STEEL
      - Mirror surface: METAL_BRUSHED_STEEL (NB2 paints reflection)
      - Door: STEEL_GREY_DARK + WALL_PAINT_OFF_WHITE trim
      - Fluorescent panels: EMISSIVE_FLUORESCENT

    Action zones (7):
      at_W_locker_zone     — actor at W locker bank (x=-2.8, y=0)
                             facing W (toward locker) — accessing
                             gear, putting on uniform, the
                             changing pose
      at_E_locker_zone     — actor at E locker bank (mirror)
      on_W_bench_zone      — actor seated on W bench (x=-1.5, y=0,
                             z=0.50) facing W (toward W lockers,
                             tying laces / putting on boots /
                             post-loss head-in-hands)
      on_E_bench_zone      — actor seated on E bench (mirror)
      at_sink_zone         — actor at vanity sink (x=0, y=+1.9)
                             facing N — washing face / shaving /
                             looking at self in mirror, the
                             grooming/introspection pose
      center_aisle_zone    — actor standing in middle of room
                             (x=0, y=0) facing N — the coach
                             addressing the team, the captain's
                             pep talk, the "listen up" beat
      door_zone            — at south door (x=0, y=-2.0) facing N
                             — entering the locker room (arrival
                             before shift, return from field)

    Iconic shots:
      - Master wide — camera at SE corner z=1.7 looking NW
        across the room: bench in foreground, lockers along
        both walls receding, vanity at far end
      - The pep talk — camera behind speaker at center_aisle,
        shooting south down the room past benches at seated
        team listening
      - Reverse from the bench — camera at on_W_bench POV,
        looking up at speaker in center aisle
      - Locker reveal — camera tight on a single locker (e.g.
        at +3.55, +0.25, 1.50 looking E), door swinging open
        to reveal contents (NB2 paints whatever's inside)
      - Mirror moment — camera at (0, +1.0, 1.6) looking N at
        actor at sink, with their reflection in the mirror
        ahead (a doubled subject — front of face + reflection)
      - Down the aisle tracking — camera at door height tracking
        N down the central aisle past benches and lockers, the
        post-shift exhausted walk in
      - The full-team dress — camera high looking down at
        whole room, multiple actors at various lockers /
        benches getting ready
    """
    with AssetCollection("locker_room") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 8.0
        D = 6.0
        H = 2.7
        WALL_T = 0.10
        WALL_S = -D / 2     # -3.0
        WALL_N = +D / 2     # +3.0
        WALL_E = +W / 2     # +4.0
        WALL_W = -W / 2     # -4.0

        # Lockers (8 per wall, 16 total)
        LOCKER_DEPTH = 0.45
        LOCKER_W = 0.49        # slightly less than 0.50 spacing → visible seams
        LOCKER_H = 1.80
        LOCKER_X_W = WALL_W + LOCKER_DEPTH / 2     # -3.775
        LOCKER_X_E = WALL_E - LOCKER_DEPTH / 2     # +3.775
        LOCKER_Y_CENTERS = [-1.75, -1.25, -0.75, -0.25,
                            +0.25, +0.75, +1.25, +1.75]
        LOCKER_Z_C = LOCKER_H / 2                  # 0.90

        # Benches (2 long benches running N-S)
        BENCH_X_W = -1.5
        BENCH_X_E = +1.5
        BENCH_W_X = 0.40       # bench width along x
        BENCH_L = 3.00         # along y
        BENCH_SEAT_T = 0.04
        BENCH_SEAT_TOP_Z = 0.50    # top of bench seat
        BENCH_LEG_H = 0.43

        # Vanity counter (north wall)
        VANITY_X_C = 0.0
        VANITY_Y_C = WALL_N - 0.25     # +2.75 (depth 0.50 from N wall)
        VANITY_W = 4.0
        VANITY_D = 0.50
        VANITY_H = 0.85
        VANITY_TOP_T = 0.04
        VANITY_OVER = 0.10
        SINK_X_POSITIONS = [-1.3, 0.0, +1.3]    # moved inward from ±2 (was beyond vanity edge)
        SINK_W = 0.40                            # sink x-width
        SINK_D = 0.40                            # sink y-depth (slightly less than full counter)
        SINK_DEPTH = 0.15                        # how deep the basin recesses

        # Mirror
        MIRROR_W = 4.0
        MIRROR_H = 1.00
        MIRROR_Z_C = 1.50

        # Door (south wall, centered)
        DOOR_X = 0.0
        DOOR_W = 1.0
        DOOR_H = 2.10

        # === MATERIALS ===
        MAT_FLOOR        = "LINOLEUM_PALE"
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_LOCKER       = "STEEL_GREY_DARK"
        MAT_BENCH_SEAT   = "WOOD_DARK"
        MAT_BENCH_LEGS   = "STEEL_GREY_DARK"
        MAT_VANITY_FRONT = "STEEL_GREY_DARK"
        MAT_VANITY_TOP   = "STONE_COUNTER_LIGHT"
        MAT_SINK_BASIN   = "METAL_BRUSHED_STEEL"
        MAT_MIRROR       = "METAL_BRUSHED_STEEL"
        MAT_DOOR         = "STEEL_GREY_DARK"
        MAT_DOOR_TRIM    = "WALL_PAINT_OFF_WHITE"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL with door (centered) ===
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
            "locker_room_door",
            location=(DOOR_X, WALL_S, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=0,
            mat_door=MAT_DOOR,
            mat_trim=MAT_DOOR_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === LOCKERS (16 total, 8 per wall) ===
        for side, x_c in [('W', LOCKER_X_W), ('E', LOCKER_X_E)]:
            for idx, ly in enumerate(LOCKER_Y_CENTERS, start=1):
                tag = f"locker_{side}_{idx:02d}"
                box(tag,
                    (LOCKER_DEPTH, LOCKER_W, LOCKER_H),
                    (x_c, ly, LOCKER_Z_C),
                    material=MAT_LOCKER)

        # === BENCHES (2, running N-S) ===
        for tag, bx in [('W', BENCH_X_W), ('E', BENCH_X_E)]:
            # Seat slab
            box(f"bench_{tag}_seat",
                (BENCH_W_X, BENCH_L, BENCH_SEAT_T),
                (bx, 0, BENCH_SEAT_TOP_Z - BENCH_SEAT_T / 2),
                material=MAT_BENCH_SEAT)
            # 4 legs at corners (slightly inset)
            for sgn_x in [-1, +1]:
                for sgn_y in [-1, +1]:
                    leg_tag = f"{'p' if sgn_x > 0 else 'n'}{'p' if sgn_y > 0 else 'n'}"
                    box(f"bench_{tag}_leg_{leg_tag}",
                        (0.04, 0.04, BENCH_LEG_H),
                        (bx + sgn_x * (BENCH_W_X / 2 - 0.05),
                         sgn_y * (BENCH_L / 2 - 0.10),
                         BENCH_LEG_H / 2),
                        material=MAT_BENCH_LEGS)

        # === VANITY COUNTER (north wall) ===
        # Counter is broken into segments with gaps for sinks so the
        # basin recesses are actually visible (the DSL has no boolean
        # cutter to punch holes into a solid box).
        #
        # Z structure:
        #   z = 0     to 0.74  → SOLID front lower body (one box,
        #                        spans full counter x range — preserves
        #                        the "knee panel" so south view doesn't
        #                        see through to the wall)
        #   z = 0.74  to 0.85  → UPPER front body in 4 SEGMENTS
        #                        (gaps at sink x ranges)
        #   z = 0.85  to 0.89  → COUNTER TOP in 4 STRIPS (matching
        #                        gaps; outer 2 strips have overhang)
        # Sinks (z=0.74 to 0.89, depth 0.15) fill the gaps — basin
        # walls visible as recessed sink rims through the top + upper-
        # front gaps.

        # Compute x ranges of segments (between sink gaps)
        sink_half = SINK_W / 2
        seg_x_ranges = []
        prev_x = VANITY_X_C - VANITY_W / 2     # -2.0
        for sx in SINK_X_POSITIONS:
            gap_start = sx - sink_half
            gap_end = sx + sink_half
            if gap_start > prev_x + 0.001:
                seg_x_ranges.append((prev_x, gap_start))
            prev_x = gap_end
        if prev_x < VANITY_X_C + VANITY_W / 2 - 0.001:
            seg_x_ranges.append((prev_x, VANITY_X_C + VANITY_W / 2))
        # Result with sinks at -1.3, 0, +1.3 and SINK_W=0.40:
        #   [(-2.0, -1.5), (-1.1, -0.2), (0.2, 1.1), (1.5, 2.0)]

        SINK_BOTTOM_Z = VANITY_H + VANITY_TOP_T - SINK_DEPTH    # 0.74

        # 1. LOWER FRONT BODY — SOLID box from floor to sink bottom level
        box("vanity_front_lower",
            (VANITY_W, VANITY_D, SINK_BOTTOM_Z),
            (VANITY_X_C, VANITY_Y_C, SINK_BOTTOM_Z / 2),
            material=MAT_VANITY_FRONT)

        # 2. UPPER FRONT BODY — 4 segments with gaps for sinks
        upper_h = VANITY_H - SINK_BOTTOM_Z       # 0.11
        upper_z_c = SINK_BOTTOM_Z + upper_h / 2
        for idx, (x0, x1) in enumerate(seg_x_ranges, start=1):
            seg_w = x1 - x0
            seg_x_c = (x0 + x1) / 2
            box(f"vanity_front_upper_{idx}",
                (seg_w, VANITY_D, upper_h),
                (seg_x_c, VANITY_Y_C, upper_z_c),
                material=MAT_VANITY_FRONT)

        # 3. COUNTER TOP — 4 strips with gaps for sinks (outer 2
        #    strips get the overhang)
        top_z_c = VANITY_H + VANITY_TOP_T / 2
        top_y_c = VANITY_Y_C - VANITY_OVER / 4    # +2.725
        top_y_size = VANITY_D + VANITY_OVER / 2   # 0.55
        for idx, (x0, x1) in enumerate(seg_x_ranges, start=1):
            # Apply west overhang to first strip, east overhang to last
            x0_eff = x0 - VANITY_OVER / 2 if idx == 1 else x0
            x1_eff = x1 + VANITY_OVER / 2 if idx == len(seg_x_ranges) else x1
            seg_w = x1_eff - x0_eff
            seg_x_c = (x0_eff + x1_eff) / 2
            box(f"vanity_top_{idx}",
                (seg_w, top_y_size, VANITY_TOP_T),
                (seg_x_c, top_y_c, top_z_c),
                material=MAT_VANITY_TOP)

        # 4. SINK BASINS — 3 recessed basins filling the gaps
        for idx, sx in enumerate(SINK_X_POSITIONS, start=1):
            _kitchen_sink_basin(f"sink_{idx}",
                                location_xy=(sx, VANITY_Y_C),
                                size_xy=(SINK_W, SINK_D),
                                depth=SINK_DEPTH,
                                top_z=VANITY_H + VANITY_TOP_T,
                                material=MAT_SINK_BASIN)

        # === MIRROR (above vanity, mounted on N wall) ===
        box("vanity_mirror",
            (MIRROR_W, 0.04, MIRROR_H),
            (VANITY_X_C, WALL_N - 0.025, MIRROR_Z_C),
            material=MAT_MIRROR)

        # === LIGHTING ===
        # 6 ceiling fluorescents (3 columns × 2 rows) at energy 180
        for fx in [-2.5, 0.0, +2.5]:
            for fy in [-1.5, +1.5]:
                _ceiling_fluorescent(
                    f"ceil_fluor_{fx:+.1f}_{fy:+.1f}".replace('+', 'p').replace('-', 'n').replace('.', '_'),
                    location_xy=(fx, fy),
                    ceiling_z=H,
                    size_xy=(1.20, 0.30),
                    light_energy=180)

        # === ACTION ZONES ===

        # at_W_locker_zone — actor at W locker bank
        action_zone(ac, "at_W_locker_zone",
                    (-2.8, 0, 0),
                    facing_deg=270,    # facing W (toward W locker)
                    archetype_tags=[
                        "single_close", "at_locker",
                        "accessing_gear",
                        "the_changing_pose",
                        "putting_on_uniform",
                        "the_locker_open_reveal_pose",
                        "the_post_shift_unloading",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # at_E_locker_zone — actor at E locker bank (mirror)
        action_zone(ac, "at_E_locker_zone",
                    (+2.8, 0, 0),
                    facing_deg=90,    # facing E (toward E locker)
                    archetype_tags=[
                        "single_close", "at_locker",
                        "accessing_gear",
                        "the_changing_pose",
                        "putting_on_uniform",
                        "the_locker_open_reveal_pose",
                        "alternate_locker_for_blocking",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # on_W_bench_zone — seated on W bench facing W
        action_zone(ac, "on_W_bench_zone",
                    (BENCH_X_W, 0, BENCH_SEAT_TOP_Z),
                    facing_deg=270,
                    archetype_tags=[
                        "single_seated", "on_bench",
                        "tying_laces_or_boots",
                        "the_changing_seated_pose",
                        "the_post_loss_head_in_hands",
                        "the_pre_game_jersey_on_seated_pose",
                        "facing_W_locker_for_gear_access",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # on_E_bench_zone — seated on E bench facing E (mirror)
        action_zone(ac, "on_E_bench_zone",
                    (BENCH_X_E, 0, BENCH_SEAT_TOP_Z),
                    facing_deg=90,
                    archetype_tags=[
                        "single_seated", "on_bench",
                        "tying_laces_or_boots",
                        "the_changing_seated_pose",
                        "the_post_loss_head_in_hands",
                        "alternate_bench_for_blocking",
                        "facing_E_locker_for_gear_access",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # at_sink_zone — at vanity sink, facing N at mirror
        action_zone(ac, "at_sink_zone",
                    (0, +1.9, 0),
                    facing_deg=0,    # facing N (at mirror)
                    archetype_tags=[
                        "single_close", "at_sink",
                        "looking_in_mirror",
                        "the_grooming_pose",
                        "shaving_at_sink",
                        "washing_face_after_shift",
                        "the_introspective_mirror_moment",
                        "the_pre_shift_self_check",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # center_aisle_zone — coach/captain addressing team
        action_zone(ac, "center_aisle_zone",
                    (0, 0, 0),
                    facing_deg=0,    # facing N (or any)
                    archetype_tags=[
                        "single_close", "in_center_of_room",
                        "addressing_the_team",
                        "the_coach_pep_talk_pose",
                        "the_captain_listen_up_pose",
                        "the_sergeant_briefing_squad",
                        "between_the_benches",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # door_zone — at south door
        action_zone(ac, "door_zone",
                    (DOOR_X, WALL_S + 0.50, 0),
                    facing_deg=0,    # facing N (entering)
                    archetype_tags=[
                        "doorway_threshold", "single_entry",
                        "entering_locker_room",
                        "the_arrival_before_shift",
                        "the_return_from_field",
                        "the_pre_game_arrival",
                        "the_post_loss_walk_in",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("vanity_top_C",
                (VANITY_X_C, VANITY_Y_C - VANITY_OVER / 4,
                 VANITY_H + VANITY_TOP_T))
        for idx, sx in enumerate(SINK_X_POSITIONS, start=1):
            ac.snap(f"sink_{idx}_top",
                    (sx, VANITY_Y_C, VANITY_H + VANITY_TOP_T))
        ac.snap("bench_W_seat_C",
                (BENCH_X_W, 0, BENCH_SEAT_TOP_Z))
        ac.snap("bench_E_seat_C",
                (BENCH_X_E, 0, BENCH_SEAT_TOP_Z))
        for side, x_c in [('W', LOCKER_X_W), ('E', LOCKER_X_E)]:
            for idx, ly in enumerate(LOCKER_Y_CENTERS, start=1):
                front_x = (LOCKER_X_W + LOCKER_DEPTH / 2
                           if side == 'W'
                           else LOCKER_X_E - LOCKER_DEPTH / 2)
                ac.snap(f"locker_{side}_{idx:02d}_face",
                        (front_x, ly, LOCKER_Z_C))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -1.50, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 6.00 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -1.50, 1.5))
        ac.snap("anchor_target_wall_north", (0, 3.00, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 1.50, 1.5))
        ac.snap("anchor_target_wall_south", (0, -3.00, 1.5))

        ac.snap("anchor_cam_wall_east", (-2.50, 0, 1.5))
        ac.snap("anchor_target_wall_east", (4.00, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (2.50, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-4.00, 0, 1.5))
