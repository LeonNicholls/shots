"""
standing_sets/subway_car.py
===========================
Standing set builder for subway_car.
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


@register_set("subway_car")
def build_subway_car():
    """Subway train car — 2.80m × 9.0m × 2.60m. Interior section of a
    metro train car with side benches running along both long walls,
    2 sliding doors per side, 2 end-of-car doors connecting to adjacent
    cars, vertical grab poles, continuous overhead handrails, and
    ceiling fluorescent strips.

    The car runs north-south. Side benches face inward (passengers
    sitting on west bench face east, etc). End doors at +Y and -Y
    connect to adjacent cars; passengers can pass through them.
    The aisle (between the two benches, 1.70m wide) runs the full
    length of the car. Side door openings at y=±1.5 split each bench
    into three segments (south, middle, north), with vertical poles
    at the bench-door transitions for the iconic "subway pole grab".

    Side windows are PLASTIC_BLACK panels suggesting the dark tunnel
    beyond the train. End-of-car door windows are also dark — visible
    seam frames in a STEEL_GREY_DARK material against METAL_BRUSHED_STEEL
    walls. The whole car reads as classic NYC subway stainless steel.

    CINEMATIC VOCABULARY:
      * the_rush_hour_crush (packed standing, no personal space)
      * the_subway_nap (head dropping, dozing on bench)
      * the_subway_eye_contact_avoidance (staring at ads above)
      * the_phone_scroll_pose (head down, doomscrolling)
      * the_listening_to_music_pose (earbuds, head bobbing)
      * the_overhead_pole_grab (one-handed pole hold)
      * the_swaying_with_the_train (standing, no handhold)
      * the_about_to_get_off_pose (at the door, watching for stop)
      * the_lean_against_door_pose
      * the_homeless_sleeper (lying on bench, late night)
      * the_busker_performer (entertaining captive audience)
      * the_late_night_isolated_rider (empty car, single passenger)
      * the_subway_thousand_yard_stare
      * the_anxious_glance_at_other_passenger
      * the_subway_announcer_voice_listener (looking up at speaker)
      * the_door_open_threshold (transitional, just boarded)
      * the_unwanted_seatmate (squished closer than wanted)
      * the_facing_someone_across_the_aisle (the eye contact moment)
      * the_train_car_brawl
      * the_subway_proposal (or any public spectacle)
      * the_inter_car_door_through_passage (through end door)

    Action zones (10 total):
      seated_W_S_zone, seated_W_mid_zone, seated_W_N_zone — west bench
      seated_E_S_zone, seated_E_mid_zone, seated_E_N_zone — east bench
      holding_pole_S_zone, holding_pole_N_zone — at vertical grab poles
      at_door_W_zone — by west doors (south door position)
      standing_aisle_center_zone — middle of car aisle

    Snap points include side door faces (4), end door faces (2),
    pole grab heights (2), and through-car sightlines for vanishing
    point shots through the end doors.
    """
    with AssetCollection("subway_car") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 2.80    # interior car width
        D = 9.0     # car length (section shown)
        H = 2.60    # interior height
        WALL_T = 0.10
        WALL_W = -W / 2     # -1.40
        WALL_E = +W / 2     # +1.40
        WALL_S = -D / 2     # -4.50
        WALL_N = +D / 2     # +4.50

        # === MATERIALS ===
        MAT_FLOOR        = "RUBBER_BLACK"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_WALL         = "METAL_BRUSHED_STEEL"
        MAT_BENCH        = "PLASTIC_BLACK"
        MAT_POLE         = "METAL_BRUSHED_STEEL"
        MAT_RAIL         = "METAL_BRUSHED_STEEL"
        MAT_DOOR         = "METAL_BRUSHED_STEEL"
        MAT_DOOR_WINDOW  = "PLASTIC_BLACK"
        MAT_SIDE_WINDOW  = "PLASTIC_BLACK"
        MAT_WIN_FRAME    = "STEEL_GREY_DARK"
        MAT_FLUOR        = "EMISSIVE_FLUORESCENT"

        # === SIDE DOOR PARAMETERS ===
        SIDE_DOOR_W_Y = 1.30        # door width along y (cabin length)
        SIDE_DOOR_H = 2.10
        SIDE_DOOR_T = 0.05          # depth along x
        SIDE_DOOR_Y_CENTERS = [-1.5, +1.5]

        # === END DOOR PARAMETERS ===
        END_DOOR_W = 0.70
        END_DOOR_H = 1.95

        # === FLOOR ===
        plane("floor", (W, D), location=(0, 0, 0.001), material=MAT_FLOOR)

        # === CEILING ===
        plane("ceiling", (W, D), location=(0, 0, H), material=MAT_CEILING)

        # === SIDE WALLS (with door openings) ===
        # Each side wall has 2 door openings at y=±1.5 (width 1.30m).
        # 3 wall segments + 2 lintels (above each door opening).
        wall_segments_y = [
            (WALL_S, SIDE_DOOR_Y_CENTERS[0] - SIDE_DOOR_W_Y / 2),   # -4.50 to -2.15
            (SIDE_DOOR_Y_CENTERS[0] + SIDE_DOOR_W_Y / 2,
             SIDE_DOOR_Y_CENTERS[1] - SIDE_DOOR_W_Y / 2),            # -0.85 to +0.85
            (SIDE_DOOR_Y_CENTERS[1] + SIDE_DOOR_W_Y / 2, WALL_N),    # +2.15 to +4.50
        ]
        for side, side_x in [('W', WALL_W), ('E', WALL_E)]:
            wall_normal = (+1, 0, 0) if side == 'W' else (-1, 0, 0)
            wall_body_x = side_x + (WALL_T / 2 if side == 'W' else -WALL_T / 2)
            # Wall segments
            for i, (y0, y1) in enumerate(wall_segments_y):
                seg_len = y1 - y0
                _wall_box(f"wall_side_{side}_seg{i}",
                          (WALL_T, seg_len, H),
                          (wall_body_x, (y0 + y1) / 2, H / 2),
                          material=MAT_WALL,
                          wall_id=f"side_{side}", wall_normal=wall_normal)
            # Lintels above door openings
            lintel_h = H - SIDE_DOOR_H
            for j, door_y in enumerate(SIDE_DOOR_Y_CENTERS):
                _wall_box(f"wall_side_{side}_lintel{j}",
                          (WALL_T, SIDE_DOOR_W_Y, lintel_h),
                          (wall_body_x, door_y, SIDE_DOOR_H + lintel_h / 2),
                          material=MAT_WALL,
                          wall_id=f"side_{side}", wall_normal=wall_normal)

        # === END WALLS (with center end-door opening) ===
        end_door_x_lo = -END_DOOR_W / 2
        end_door_x_hi = +END_DOOR_W / 2
        for end, end_y in [('S', WALL_S), ('N', WALL_N)]:
            wall_normal = (0, +1, 0) if end == 'S' else (0, -1, 0)
            wall_body_y = end_y + (WALL_T / 2 if end == 'S' else -WALL_T / 2)
            # West segment
            west_len = end_door_x_lo - WALL_W
            _wall_box(f"wall_end_{end}_W",
                      (west_len, WALL_T, H),
                      ((WALL_W + end_door_x_lo) / 2, wall_body_y, H / 2),
                      material=MAT_WALL,
                      wall_id=f"end_{end}", wall_normal=wall_normal)
            # East segment
            east_len = WALL_E - end_door_x_hi
            _wall_box(f"wall_end_{end}_E",
                      (east_len, WALL_T, H),
                      ((end_door_x_hi + WALL_E) / 2, wall_body_y, H / 2),
                      material=MAT_WALL,
                      wall_id=f"end_{end}", wall_normal=wall_normal)
            # Lintel above end door
            lintel_h = H - END_DOOR_H
            _wall_box(f"wall_end_{end}_lintel",
                      (END_DOOR_W, WALL_T, lintel_h),
                      (0, wall_body_y, END_DOOR_H + lintel_h / 2),
                      material=MAT_WALL,
                      wall_id=f"end_{end}", wall_normal=wall_normal)

        # === SIDE DOORS (4 closed sliding doors with windows) ===
        # Each door: METAL_BRUSHED_STEEL panel with a wide dark window
        # in the upper half and a vertical center seam showing where
        # the two sliding panels meet.
        WIN_W_Y = 0.85          # window width along y
        WIN_H_Z = 1.10          # window height
        WIN_Z_C = 1.45          # window z center
        for side, side_x in [('W', WALL_W), ('E', WALL_E)]:
            inside_dir = +1 if side == 'W' else -1
            door_x = side_x + inside_dir * (SIDE_DOOR_T / 2)
            for door_y in SIDE_DOOR_Y_CENTERS:
                tag = 'S' if door_y < 0 else 'N'
                # Steel door panel
                box(f"side_door_{side}_{tag}_panel",
                    (SIDE_DOOR_T, SIDE_DOOR_W_Y, SIDE_DOOR_H),
                    (door_x, door_y, SIDE_DOOR_H / 2),
                    material=MAT_DOOR)
                # Dark window (proud on inside face)
                box(f"side_door_{side}_{tag}_window",
                    (0.012, WIN_W_Y, WIN_H_Z),
                    (door_x + inside_dir * (SIDE_DOOR_T / 2 + 0.005),
                     door_y, WIN_Z_C),
                    material=MAT_DOOR_WINDOW)
                # Vertical center seam (where the two sliding panels meet)
                box(f"side_door_{side}_{tag}_seam",
                    (0.014, 0.025, SIDE_DOOR_H),
                    (door_x + inside_dir * (SIDE_DOOR_T / 2 + 0.006),
                     door_y, SIDE_DOOR_H / 2),
                    material=MAT_WIN_FRAME)

        # === END DOORS (2 inter-car doors) ===
        _interior_door_closed(
            "end_door_S",
            location=(0, WALL_S, END_DOOR_H / 2),
            size_wh=(END_DOOR_W, END_DOOR_H),
            facing_deg=0,    # door face points N (into car interior)
            mat_door=MAT_DOOR,
            mat_trim=MAT_WIN_FRAME,
            mat_knob="STEEL_GREY_DARK",
            knob_side='R',
        )
        _interior_door_closed(
            "end_door_N",
            location=(0, WALL_N, END_DOOR_H / 2),
            size_wh=(END_DOOR_W, END_DOOR_H),
            facing_deg=180,   # door face points S
            mat_door=MAT_DOOR,
            mat_trim=MAT_WIN_FRAME,
            mat_knob="STEEL_GREY_DARK",
            knob_side='L',
        )
        # End door windows (small upper window per end door)
        END_WIN_W_X = 0.40
        END_WIN_H_Z = 0.55
        END_WIN_Z_C = END_DOOR_H - END_WIN_H_Z / 2 - 0.15
        for end, end_y, face_dir in [('S', WALL_S, +1), ('N', WALL_N, -1)]:
            box(f"end_door_{end}_window",
                (END_WIN_W_X, 0.010, END_WIN_H_Z),
                (0, end_y + face_dir * 0.07, END_WIN_Z_C),
                material=MAT_DOOR_WINDOW)

        # === BENCHES ===
        # 3 segments per side: south, middle, north (split by side doors).
        # Bench depth 0.45m, height 0.45m (typical molded plastic subway bench).
        BENCH_DEPTH = 0.45
        BENCH_H_DIM = 0.45
        # Bench y ranges (cleared from wall body)
        bench_segments_y = [
            (WALL_S + WALL_T,
             SIDE_DOOR_Y_CENTERS[0] - SIDE_DOOR_W_Y / 2),    # -4.40 to -2.15
            (SIDE_DOOR_Y_CENTERS[0] + SIDE_DOOR_W_Y / 2,
             SIDE_DOOR_Y_CENTERS[1] - SIDE_DOOR_W_Y / 2),    # -0.85 to +0.85
            (SIDE_DOOR_Y_CENTERS[1] + SIDE_DOOR_W_Y / 2,
             WALL_N - WALL_T),                                # +2.15 to +4.40
        ]
        BENCH_TAGS = ['S', 'mid', 'N']
        # Bench x center: against the side wall body (which extends WALL_T inboard)
        BENCH_X_W_C = WALL_W + WALL_T + BENCH_DEPTH / 2     # -1.075
        BENCH_X_E_C = WALL_E - WALL_T - BENCH_DEPTH / 2     # +1.075
        for side, bench_x_c in [('W', BENCH_X_W_C), ('E', BENCH_X_E_C)]:
            for i, (y0, y1) in enumerate(bench_segments_y):
                tag = BENCH_TAGS[i]
                box(f"bench_{side}_{tag}",
                    (BENCH_DEPTH, y1 - y0, BENCH_H_DIM),
                    (bench_x_c, (y0 + y1) / 2, BENCH_H_DIM / 2),
                    material=MAT_BENCH)

        # === SIDE WINDOWS ===
        # 1 large window panel per bench segment (above the bench).
        # Centered vertically around z=1.30 (above seated heads ~z=1.20).
        SIDE_WIN_W_Y = 1.20         # width along y
        SIDE_WIN_H_Z = 0.60         # height along z
        SIDE_WIN_Z_C = 1.45         # z center (just above seated head level)
        for side, side_x in [('W', WALL_W), ('E', WALL_E)]:
            window_dir = +1 if side == 'W' else -1
            # Window pane sits flush with wall interior face, slightly proud
            win_x = side_x + window_dir * (WALL_T + 0.005)
            for i, (y0, y1) in enumerate(bench_segments_y):
                tag = BENCH_TAGS[i]
                win_y_c = (y0 + y1) / 2
                # Window pane (dark tunnel view)
                box(f"side_window_{side}_{tag}",
                    (0.012, SIDE_WIN_W_Y, SIDE_WIN_H_Z),
                    (win_x, win_y_c, SIDE_WIN_Z_C),
                    material=MAT_SIDE_WINDOW)
                # Window frame: 4 thin strips around the window
                frame_t = 0.030
                frame_x = side_x + window_dir * (WALL_T + 0.008)
                # Top frame
                box(f"side_window_{side}_{tag}_frame_top",
                    (0.014, SIDE_WIN_W_Y + 2 * frame_t, frame_t),
                    (frame_x, win_y_c,
                     SIDE_WIN_Z_C + SIDE_WIN_H_Z / 2 + frame_t / 2),
                    material=MAT_WIN_FRAME)
                # Bottom frame
                box(f"side_window_{side}_{tag}_frame_bot",
                    (0.014, SIDE_WIN_W_Y + 2 * frame_t, frame_t),
                    (frame_x, win_y_c,
                     SIDE_WIN_Z_C - SIDE_WIN_H_Z / 2 - frame_t / 2),
                    material=MAT_WIN_FRAME)
                # Left frame (south side)
                box(f"side_window_{side}_{tag}_frame_L",
                    (0.014, frame_t, SIDE_WIN_H_Z),
                    (frame_x, win_y_c - SIDE_WIN_W_Y / 2 - frame_t / 2,
                     SIDE_WIN_Z_C),
                    material=MAT_WIN_FRAME)
                # Right frame (north side)
                box(f"side_window_{side}_{tag}_frame_R",
                    (0.014, frame_t, SIDE_WIN_H_Z),
                    (frame_x, win_y_c + SIDE_WIN_W_Y / 2 + frame_t / 2,
                     SIDE_WIN_Z_C),
                    material=MAT_WIN_FRAME)

        # === VERTICAL POLES ===
        # 2 poles in aisle at the bench-door transitions (y=±0.85)
        # Iconic for "holding pole" pose; placed where boarding passengers
        # naturally grab on entering through the doors.
        POLE_R = 0.025
        POLE_Y_POSITIONS = [-0.85, +0.85]
        for pole_y in POLE_Y_POSITIONS:
            tag = 'S' if pole_y < 0 else 'N'
            cylinder(f"pole_{tag}",
                     radius=POLE_R,
                     height=H,
                     location=(0, pole_y, H / 2),
                     segments=12,
                     material=MAT_POLE)

        # === OVERHEAD HANDRAILS ===
        # 2 continuous horizontal pipes running the car length, mounted
        # at z=1.95 above the benches for standing passengers to grip.
        RAIL_R = 0.020
        RAIL_Z = 1.95
        RAIL_LEN = 8.0           # y range -4.0 to +4.0
        RAIL_X_W = -0.85         # inboard of west bench
        RAIL_X_E = +0.85
        for side, rail_x in [('W', RAIL_X_W), ('E', RAIL_X_E)]:
            cylinder(f"overhead_rail_{side}",
                     radius=RAIL_R,
                     height=RAIL_LEN,
                     location=(rail_x, 0, RAIL_Z),
                     segments=12,
                     rotation=(90, 0, 0),    # rotate Z-axis to Y-axis
                     material=MAT_RAIL)

        # === CEILING FLUORESCENT STRIPS ===
        # 2 long continuous emissive strips running car length.
        # Real subway cars have continuous LED/fluorescent strips, not
        # discrete panels — use a single long emissive box per side +
        # discrete point lights for actual illumination.
        FLUOR_T = 0.025
        FLUOR_W_DIM = 0.30
        FLUOR_LEN = D - 0.6      # 8.4m, slight inset from end walls
        FLUOR_Z_C = H - FLUOR_T / 2 - 0.001
        FLUOR_X_W = -0.55
        FLUOR_X_E = +0.55
        for side, fluor_x in [('W', FLUOR_X_W), ('E', FLUOR_X_E)]:
            # Visible emissive strip
            box(f"ceil_fluor_strip_{side}",
                (FLUOR_W_DIM, FLUOR_LEN, FLUOR_T),
                (fluor_x, 0, FLUOR_Z_C),
                material=MAT_FLUOR)
            # Distributed point lights along strip for actual illumination
            for light_y in [-3.0, -1.0, +1.0, +3.0]:
                point_light(f"ceil_fluor_{side}_y{int(light_y*10)}_light",
                            energy=150,
                            color=(0.95, 0.98, 1.0),
                            location=(fluor_x, light_y, FLUOR_Z_C - 0.15))

        # === ACTION ZONES (10 total) ===
        SEATED_Z = BENCH_H_DIM     # 0.45m (on top of bench)
        SEATED_X_W = BENCH_X_W_C   # -1.075 (bench center)
        SEATED_X_E = BENCH_X_E_C   # +1.075
        SEATED_Y_S = (bench_segments_y[0][0] + bench_segments_y[0][1]) / 2    # -3.275
        SEATED_Y_MID = 0.0
        SEATED_Y_N = (bench_segments_y[2][0] + bench_segments_y[2][1]) / 2    # +3.275

        # 1. seated_W_S — west bench, south section
        action_zone(ac, "seated_W_S_zone",
                    (SEATED_X_W, SEATED_Y_S, SEATED_Z),
                    facing_deg=90,     # facing east (toward east bench)
                    archetype_tags=[
                        "single_close", "seated_on_bench",
                        "the_subway_nap",
                        "the_phone_scroll_pose",
                        "the_listening_to_music_pose",
                        "the_subway_eye_contact_avoidance",
                        "the_late_night_isolated_rider",
                        "the_unwanted_seatmate",
                        "the_subway_thousand_yard_stare",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.25)

        # 2. seated_W_mid — west bench, middle section
        action_zone(ac, "seated_W_mid_zone",
                    (SEATED_X_W, SEATED_Y_MID, SEATED_Z),
                    facing_deg=90,
                    archetype_tags=[
                        "single_close", "seated_on_bench",
                        "the_subway_eye_contact_avoidance",
                        "the_rush_hour_crush",
                        "the_subway_announcer_voice_listener",
                        "the_facing_someone_across_the_aisle",
                        "the_unwanted_seatmate",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.25)

        # 3. seated_W_N — west bench, north section
        action_zone(ac, "seated_W_N_zone",
                    (SEATED_X_W, SEATED_Y_N, SEATED_Z),
                    facing_deg=90,
                    archetype_tags=[
                        "single_close", "seated_on_bench",
                        "the_subway_nap",
                        "the_phone_scroll_pose",
                        "the_homeless_sleeper",
                        "the_late_night_isolated_rider",
                        "the_subway_thousand_yard_stare",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.25)

        # 4. seated_E_S — east bench, south section
        action_zone(ac, "seated_E_S_zone",
                    (SEATED_X_E, SEATED_Y_S, SEATED_Z),
                    facing_deg=270,    # facing west
                    archetype_tags=[
                        "single_close", "seated_on_bench",
                        "the_subway_nap",
                        "the_phone_scroll_pose",
                        "the_listening_to_music_pose",
                        "the_subway_eye_contact_avoidance",
                        "the_unwanted_seatmate",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.25)

        # 5. seated_E_mid — east bench, middle section
        action_zone(ac, "seated_E_mid_zone",
                    (SEATED_X_E, SEATED_Y_MID, SEATED_Z),
                    facing_deg=270,
                    archetype_tags=[
                        "single_close", "seated_on_bench",
                        "the_subway_eye_contact_avoidance",
                        "the_rush_hour_crush",
                        "the_facing_someone_across_the_aisle",
                        "the_phone_scroll_pose",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.25)

        # 6. seated_E_N — east bench, north section
        action_zone(ac, "seated_E_N_zone",
                    (SEATED_X_E, SEATED_Y_N, SEATED_Z),
                    facing_deg=270,
                    archetype_tags=[
                        "single_close", "seated_on_bench",
                        "the_phone_scroll_pose",
                        "the_late_night_isolated_rider",
                        "the_subway_thousand_yard_stare",
                        "the_subway_nap",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.25)

        # 7. holding_pole_S_zone — at south vertical pole
        action_zone(ac, "holding_pole_S_zone",
                    (0, POLE_Y_POSITIONS[0], 0),
                    facing_deg=180,    # facing south (toward south door)
                    archetype_tags=[
                        "single_close", "standing_with_pole",
                        "the_overhead_pole_grab",
                        "the_swaying_with_the_train",
                        "the_rush_hour_pole_holder",
                        "the_about_to_get_off_pose",
                        "the_phone_scroll_standing",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 8. holding_pole_N_zone — at north vertical pole
        action_zone(ac, "holding_pole_N_zone",
                    (0, POLE_Y_POSITIONS[1], 0),
                    facing_deg=0,     # facing north (toward north door)
                    archetype_tags=[
                        "single_close", "standing_with_pole",
                        "the_overhead_pole_grab",
                        "the_swaying_with_the_train",
                        "the_rush_hour_pole_holder",
                        "the_about_to_get_off_pose",
                        "the_phone_scroll_standing",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 9. at_door_W_zone — by west sliding door (south side)
        action_zone(ac, "at_door_W_zone",
                    (-0.95, SIDE_DOOR_Y_CENTERS[0], 0),
                    facing_deg=270,    # facing west (toward door)
                    archetype_tags=[
                        "single_close", "at_subway_door",
                        "the_about_to_get_off_pose",
                        "the_watching_for_my_stop",
                        "the_lean_against_door_pose",
                        "the_door_open_threshold",
                        "the_boarding_subway_pose",
                        "the_anxious_glance_check_for_stop",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 10. standing_aisle_center_zone — center of car aisle
        action_zone(ac, "standing_aisle_center_zone",
                    (0, 0, 0),
                    facing_deg=0,
                    archetype_tags=[
                        "single_close", "standing_in_aisle",
                        "the_swaying_with_the_train",
                        "the_holding_overhead_strap",
                        "the_late_night_alone_in_car",
                        "the_subway_announcer_voice_listener",
                        "the_phone_scroll_standing",
                        "the_busker_performer",
                        "the_train_car_brawl",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # === SNAP POINTS ===
        # Side door faces (4) — for "doors opening/closing" framing
        for side, side_x in [('W', WALL_W), ('E', WALL_E)]:
            inside_dir = +1 if side == 'W' else -1
            for door_y in SIDE_DOOR_Y_CENTERS:
                tag = 'S' if door_y < 0 else 'N'
                ac.snap(f"side_door_{side}_{tag}_face",
                        (side_x + inside_dir * SIDE_DOOR_T,
                         door_y, SIDE_DOOR_H / 2))
        # End door faces (2) — for "through to next car" sightlines
        ac.snap("end_door_S_face",
                (0, WALL_S + 0.05, END_DOOR_H / 2))
        ac.snap("end_door_N_face",
                (0, WALL_N - 0.05, END_DOOR_H / 2))
        # Pole grab heights (for hand-on-pole framing)
        for pole_y in POLE_Y_POSITIONS:
            tag = 'S' if pole_y < 0 else 'N'
            ac.snap(f"pole_{tag}_grab_height",
                    (0, pole_y, 1.50))
        # Car center (geometric center, for through-shots)
        ac.snap("car_center_C", (0, 0, H / 2))
        # Long-axis sightlines (vanishing-point shots through end doors)
        ac.snap("through_S_sightline_C", (0, -3.5, 1.50))
        ac.snap("through_N_sightline_C", (0, +3.5, 1.50))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -3.00, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 9.00 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -3.00, 1.5))
        ac.snap("anchor_target_wall_north", (0, 4.50, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 3.00, 1.5))
        ac.snap("anchor_target_wall_south", (0, -4.50, 1.5))

        ac.snap("anchor_cam_wall_east", (-0.46, 0, 1.5))
        ac.snap("anchor_target_wall_east", (1.40, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (0.46, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-1.40, 0, 1.5))
