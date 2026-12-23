"""
standing_sets/hospital_nurses_station.py
========================================
Standing set builder for hospital_nurses_station.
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


@register_set("hospital_nurses_station")
def build_hospital_nurses_station():
    """Hospital nurses' station + corridor — 10.0m × 6.0m × 2.7m. The
    largest set in the Wave 2 corpus and the canonical "hospital
    wing" anchor: a working nurses' station on the south side with
    a perpendicular corridor running E-W across the north side,
    patient-room doors lining the corridor wall, and a daylight
    window terminating the corridor view at the west end.

    Layout (origin at floor center, long axis east-west):
      - Corridor: north half (y=0..+3), full 10m E-W, ENCLOSED by
        full-height partition wall at y=0 (the partition has the
        counter as a service window cut into it; staff door on east
        end for nurse access)
      - Nurses' station: south half (y=-3..0), enclosed behind the
        partition
      - Counter at the partition (y=-0.50..0): patron-facing high
        front (1.10m) + service window opening (z=1.10..2.10) +
        wall header above (z=2.10..H) + lower work surface behind
        (0.75m)
      - Staff door on partition at x=+4.0, allows nurse entry from
        corridor into the enclosed station
      - 2 patient room doors on north wall at x=±3, leading to
        rooms beyond (NB2 paints signage / room numbers)
      - Corridor end door on east wall at y=+1.5 — "main hallway
        continues that way"
      - Window on west wall at y=+1.5, sill 0.85, head 2.30 — the
        iconic "hallway leading to light" composition
      - Whiteboard on south wall behind station (NB2 paints patient
        list, room assignments, schedules)
      - 3 waiting chairs along corridor's north wall, facing south
        — for "anxious family in the hallway" beats
      - 4 filing cabinets along station's west wall, drawers face
        east — fills the visible space behind the counter
      - 2 office chairs at the counter desk; 2 computer monitors
        on the desk (hidden from corridor by the high counter front,
        visible from station-side)
      - 6 ceiling fluorescents in 3×2 grid: 3 along corridor at
        y=+1.5, 3 over station at y=-1.5; energy 350 (bright clinical)
      - Daylight shaft from west window casting down the corridor

    Action zones (8) — sized for the cinematic vocabulary:
      nurse_at_station_zone   — west chair, working at desk
      second_nurse_zone       — east chair, second nurse
      counter_visitor_zone    — corridor side of counter, leaning on
                                it ("Where's my mother?")
      corridor_walking_zone   — mid-corridor, walk-and-talk position
      waiting_chair_zone      — center waiting chair, "anxious family"
      patient_door_W_zone     — at the west patient room door
      patient_door_E_zone     — at the east patient room door
      corridor_end_zone       — at the east-wall corridor end door,
                                entry/exit ("doctor arriving, code blue")

    The partition-wall fix was discovered during cycles validation:
    the original counter-only boundary read as one open room because
    the upper space (z=1.10..H) was visually continuous. Hospital
    corridors require enclosure on both long sides; the partition +
    service-window pattern creates a proper enclosed corridor while
    preserving the patron-counter interaction. This is now the
    canonical pattern for any "service window in a wall" set —
    DMV counters, clerk windows, hotel reception, will-call ticket
    booths.
    """
    with AssetCollection("hospital_nurses_station") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 10.0
        D = 6.0
        H = 2.7
        WALL_T = 0.10
        WALL_S = -D / 2    # -3.0
        WALL_N = +D / 2    # +3.0
        WALL_E = +W / 2    # +5.0
        WALL_W = -W / 2    # -5.0

        # Patient room doors (north wall, leading to "patient rooms beyond")
        DOOR_PATIENT_W_X = -3.0
        DOOR_PATIENT_E_X = +3.0
        PATIENT_DOOR_W = 0.95
        PATIENT_DOOR_H = 2.10

        # Corridor end door (east wall, in corridor portion)
        DOOR_END_Y = +1.5
        DOOR_END_W = 0.95
        DOOR_END_H = 2.10

        # Window (west wall, in corridor portion — daylight terminus)
        WIN_Y = +1.5
        WIN_W = 1.5
        WIN_SILL = 0.85
        WIN_HEAD = 2.30

        # Counter
        COUNTER_LEN_X    = 4.0      # E-W length
        COUNTER_FRONT_T  = 0.10     # patron-facing wall thickness
        COUNTER_DESK_DEPTH = 0.40   # work surface depth
        COUNTER_FRONT_H  = 1.10     # patron-side counter height
        COUNTER_DESK_H   = 0.75     # work surface height
        COUNTER_TOP_T    = 0.04
        cf_center_y      = -COUNTER_FRONT_T / 2    # -0.05
        desk_y           = -(COUNTER_FRONT_T + COUNTER_DESK_DEPTH / 2)    # -0.30

        # Office chairs (behind counter, facing north)
        CHAIR_W_X = -1.0
        CHAIR_E_X = +0.5
        CHAIR_Y   = -0.80    # 0.05m gap from desk south edge

        # Whiteboard (S wall, behind station)
        WB_W    = 2.5
        WB_H    = 1.0
        WB_X    = 0.0
        WB_SILL = 1.20

        # === MATERIALS ===
        MAT_FLOOR        = "LINOLEUM_PALE"
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_TRIM         = "STEEL_GREY_DARK"
        MAT_DOOR         = "WOOD_DARK"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"
        MAT_COUNTER_FRONT = "WOOD_MEDIUM"
        MAT_COUNTER_TOP  = "STONE_COUNTER_LIGHT"
        MAT_DESK         = "STONE_COUNTER_LIGHT"
        MAT_DESK_BODY    = "WOOD_MEDIUM"
        MAT_CHAIR_FRAME  = "STEEL_GREY_DARK"
        MAT_CHAIR_SEAT   = "FABRIC_NEUTRAL"
        MAT_MONITOR_BODY = "PLASTIC_BLACK"
        MAT_MONITOR_SCREEN = "EMISSIVE_SCREEN"
        MAT_WB_SURFACE   = "PAPER_WHITE"
        MAT_WB_FRAME     = "WOOD_DARK"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL (solid; whiteboard mounted on interior face) ===
        _wall_box("wall_S", (W, WALL_T, H),
                  (0, WALL_S - WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))

        # === NORTH WALL (with 2 patient doors) ===
        d_half_p = PATIENT_DOOR_W / 2
        boundaries = [
            (WALL_W, DOOR_PATIENT_W_X - d_half_p),
            (DOOR_PATIENT_W_X + d_half_p, DOOR_PATIENT_E_X - d_half_p),
            (DOOR_PATIENT_E_X + d_half_p, WALL_E),
        ]
        for i, (x0, x1) in enumerate(boundaries):
            seg_w = x1 - x0
            if seg_w <= 0.001: continue
            _wall_box(f"wall_N_seg{i}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_N + WALL_T / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="north", wall_normal=(0, -1, 0))
        # Lintels above patient doors
        n_lintel_h = H - PATIENT_DOOR_H
        for label, door_x in [('W', DOOR_PATIENT_W_X), ('E', DOOR_PATIENT_E_X)]:
            _wall_box(f"wall_N_lintel_{label}",
                      (PATIENT_DOOR_W, WALL_T, n_lintel_h),
                      (door_x, WALL_N + WALL_T / 2,
                       PATIENT_DOOR_H + n_lintel_h / 2),
                      material=MAT_WALL,
                      wall_id="north", wall_normal=(0, -1, 0))

        # === EAST WALL (corridor end door at y=DOOR_END_Y) ===
        e_d_half = DOOR_END_W / 2
        for side, (y0, y1) in [
            ('S', (WALL_S, DOOR_END_Y - e_d_half)),
            ('N', (DOOR_END_Y + e_d_half, WALL_N)),
        ]:
            seg_w = y1 - y0
            if seg_w <= 0.001: continue
            _wall_box(f"wall_E_{side}", (WALL_T, seg_w, H),
                      (WALL_E + WALL_T / 2, (y0 + y1) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="east", wall_normal=(-1, 0, 0))
        e_lintel_h = H - DOOR_END_H
        _wall_box("wall_E_lintel",
                  (WALL_T, DOOR_END_W, e_lintel_h),
                  (WALL_E + WALL_T / 2, DOOR_END_Y,
                   DOOR_END_H + e_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))

        # === WEST WALL (corridor-end window at y=WIN_Y) ===
        win_h = WIN_W / 2
        for side, (y0, y1) in [
            ('S', (WALL_S, WIN_Y - win_h)),
            ('N', (WIN_Y + win_h, WALL_N)),
        ]:
            seg_w = y1 - y0
            if seg_w <= 0.001: continue
            _wall_box(f"wall_W_{side}", (WALL_T, seg_w, H),
                      (WALL_W - WALL_T / 2, (y0 + y1) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="west", wall_normal=(+1, 0, 0))
        # Below window (sill)
        _wall_box("wall_W_below_win",
                  (WALL_T, WIN_W, WIN_SILL),
                  (WALL_W - WALL_T / 2, WIN_Y, WIN_SILL / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))
        # Above window
        w_above_h = H - WIN_HEAD
        _wall_box("wall_W_above_win",
                  (WALL_T, WIN_W, w_above_h),
                  (WALL_W - WALL_T / 2, WIN_Y,
                   WIN_HEAD + w_above_h / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))
        # Daylight backdrop beyond window
        backdrop_x = WALL_W - WALL_T - 0.5
        box("win_W_backdrop",
            (0.02, WIN_W + 0.4, WIN_HEAD - WIN_SILL + 0.4),
            (backdrop_x, WIN_Y, (WIN_SILL + WIN_HEAD) / 2),
            material="EMISSIVE_DAYLIGHT_SKY")
        # Window trim
        trim_t = 0.03
        box("win_W_trim_top",
            (0.04, WIN_W + 0.06, trim_t),
            (WALL_W + 0.02, WIN_Y, WIN_HEAD + trim_t / 2),
            material=MAT_TRIM)
        box("win_W_sill",
            (0.08, WIN_W + 0.10, 0.04),
            (WALL_W + 0.04, WIN_Y, WIN_SILL - 0.02),
            material=MAT_TRIM)

        # === DOORS ===
        # 2 patient room doors on N wall
        for label, door_x in [('W', DOOR_PATIENT_W_X), ('E', DOOR_PATIENT_E_X)]:
            _interior_door_closed(
                f"patient_door_{label}",
                location=(door_x, WALL_N, PATIENT_DOOR_H / 2),
                size_wh=(PATIENT_DOOR_W, PATIENT_DOOR_H),
                facing_deg=180,    # faces south, into corridor
                mat_door=MAT_DOOR,
                mat_trim=MAT_TRIM,
                mat_knob=MAT_HANDLE,
                knob_side='R',
            )
        # Corridor end door on E wall
        _interior_door_closed(
            "corridor_end_door",
            location=(WALL_E, DOOR_END_Y, DOOR_END_H / 2),
            size_wh=(DOOR_END_W, DOOR_END_H),
            facing_deg=270,    # faces west, into corridor
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === NURSES' STATION COUNTER ===
        # Patron-facing front (high, 1.10m)
        box("counter_front",
            (COUNTER_LEN_X, COUNTER_FRONT_T, COUNTER_FRONT_H),
            (0, cf_center_y, COUNTER_FRONT_H / 2),
            material=MAT_COUNTER_FRONT)
        # Counter top (slab on top, slight Y overhang for elbow-rest lip;
        # X size matches counter front to align cleanly with partition wall
        # edges)
        box("counter_top",
            (COUNTER_LEN_X, COUNTER_FRONT_T + 0.10, COUNTER_TOP_T),
            (0, cf_center_y, COUNTER_FRONT_H + COUNTER_TOP_T / 2),
            material=MAT_COUNTER_TOP)
        # Lower work surface (desk top)
        desk_top_t = 0.04
        box("desk_top",
            (COUNTER_LEN_X, COUNTER_DESK_DEPTH, desk_top_t),
            (0, desk_y, COUNTER_DESK_H - desk_top_t / 2),
            material=MAT_DESK)
        # Desk body / cabinetry under work surface
        desk_body_h = COUNTER_DESK_H - desk_top_t
        box("desk_body",
            (COUNTER_LEN_X, COUNTER_DESK_DEPTH - 0.02, desk_body_h),
            (0, desk_y, desk_body_h / 2),
            material=MAT_DESK_BODY)

        # === OFFICE CHAIRS (behind counter) ===
        for tag, cx in [('W', CHAIR_W_X), ('E', CHAIR_E_X)]:
            _office_chair(
                f"nurse_chair_{tag}",
                seat_center_xy=(cx, CHAIR_Y),
                facing_deg=0,    # facing north toward desk
                mat_frame=MAT_CHAIR_FRAME,
                mat_seat=MAT_CHAIR_SEAT,
            )

        # === COMPUTER MONITORS (on desk surface) ===
        # Hidden from corridor side by the 1.10m counter front; visible
        # from the station-side (south of counter)
        mon_w, mon_t, mon_h = 0.40, 0.05, 0.30
        mon_z = COUNTER_DESK_H + mon_h / 2
        for tag, mx in [('W', CHAIR_W_X), ('E', CHAIR_E_X)]:
            box(f"monitor_{tag}_body",
                (mon_w, mon_t, mon_h),
                (mx, desk_y, mon_z),
                material=MAT_MONITOR_BODY)
            # Screen on north face (visible to nurse seated south of monitor)
            box(f"monitor_{tag}_screen",
                (mon_w * 0.9, 0.01, mon_h * 0.85),
                (mx, desk_y + mon_t / 2 + 0.005, mon_z),
                material=MAT_MONITOR_SCREEN)

        # === WHITEBOARD ON SOUTH WALL ===
        wb_z_center = WB_SILL + WB_H / 2
        wb_t = 0.04
        wb_y = WALL_S + wb_t / 2 + 0.001
        wb_frame_t = 0.04
        # Whiteboard surface
        box("whiteboard_surface",
            (WB_W, wb_t, WB_H),
            (WB_X, wb_y, wb_z_center),
            material=MAT_WB_SURFACE)
        # Frame on 4 sides
        for side in ('top', 'bot', 'L', 'R'):
            if side == 'top':
                fw, fh = WB_W + 2 * wb_frame_t, wb_frame_t
                fx, fz = WB_X, wb_z_center + WB_H / 2 + wb_frame_t / 2
            elif side == 'bot':
                fw, fh = WB_W + 2 * wb_frame_t, wb_frame_t
                fx, fz = WB_X, wb_z_center - WB_H / 2 - wb_frame_t / 2
            elif side == 'L':
                fw, fh = wb_frame_t, WB_H
                fx, fz = WB_X - WB_W / 2 - wb_frame_t / 2, wb_z_center
            else:    # 'R'
                fw, fh = wb_frame_t, WB_H
                fx, fz = WB_X + WB_W / 2 + wb_frame_t / 2, wb_z_center
            box(f"whiteboard_frame_{side}",
                (fw, wb_t + 0.01, fh),
                (fx, wb_y, fz),
                material=MAT_WB_FRAME)

        # === LIGHTING ===
        # 6 ceiling fluorescents — 3 along corridor (north row),
        # 3 over station (south row); energy 350 for bright clinical
        for tag, cx, cy in [
            ('corr_W', -3.0, +1.5),
            ('corr_M',  0.0, +1.5),
            ('corr_E', +3.0, +1.5),
            ('stat_W', -2.0, -1.5),
            ('stat_M',  0.0, -1.5),
            ('stat_E', +2.0, -1.5),
        ]:
            _ceiling_fluorescent(
                f"fluor_{tag}",
                location_xy=(cx, cy),
                ceiling_z=H,
                size_xy=(1.20, 0.30),
                light_energy=350,
            )
        # Daylight shaft from west window, casting east down the corridor
        spot_light(
            "win_W_shaft",
            energy=400,
            color=(1.0, 0.95, 0.85),
            location=(WALL_W - 1.5, WIN_Y, 1.8),
            target_location=(0, WIN_Y, 0.8),
            cone_deg=60.0, blend=0.5,
        )

        # === CORRIDOR PARTITION (encloses corridor; counter is service window) ===
        # Cycles-validation finding: counter-only boundary (1.10m) left
        # the upper space (z=1.10..H) visually continuous, so the set
        # read as one open room rather than corridor + station. Adding
        # a full-height interior partition wall at y=0 with the counter
        # acting as a service-window cutout creates a properly enclosed
        # corridor. Staff door on east end allows nurse access into
        # the now-enclosed station.
        partition_y_center = -COUNTER_FRONT_T / 2    # -0.05, matches counter front
        WINDOW_HEAD = 2.10                            # top of service window
        STAFF_DOOR_X = +4.0                           # in east section of partition
        STAFF_DOOR_W = 0.85
        STAFF_DOOR_H = 2.10
        sd_half      = STAFF_DOOR_W / 2
        counter_west_x = -COUNTER_LEN_X / 2           # -2.0
        counter_east_x = +COUNTER_LEN_X / 2           # +2.0

        # West partition (full height, WALL_W to counter west edge)
        west_part_w = counter_west_x - WALL_W
        _wall_box("partition_W",
                  (west_part_w, COUNTER_FRONT_T, H),
                  ((WALL_W + counter_west_x) / 2,
                   partition_y_center, H / 2),
                  material=MAT_WALL,
                  wall_id="partition", wall_normal=(0, +1, 0))

        # Window header above counter (z=WINDOW_HEAD to ceiling)
        header_h = H - WINDOW_HEAD
        _wall_box("partition_header",
                  (COUNTER_LEN_X, COUNTER_FRONT_T, header_h),
                  (0, partition_y_center, WINDOW_HEAD + header_h / 2),
                  material=MAT_WALL,
                  wall_id="partition", wall_normal=(0, +1, 0))

        # East partition south of staff door (counter east to staff door W edge)
        sd_west_edge  = STAFF_DOOR_X - sd_half        # +3.575
        sd_east_edge  = STAFF_DOOR_X + sd_half        # +4.425
        east_part_w_S = sd_west_edge - counter_east_x
        if east_part_w_S > 0.001:
            _wall_box("partition_E_S",
                      (east_part_w_S, COUNTER_FRONT_T, H),
                      ((counter_east_x + sd_west_edge) / 2,
                       partition_y_center, H / 2),
                      material=MAT_WALL,
                      wall_id="partition", wall_normal=(0, +1, 0))

        # East partition north of staff door (staff door E edge to WALL_E)
        east_part_w_N = WALL_E - sd_east_edge
        if east_part_w_N > 0.001:
            _wall_box("partition_E_N",
                      (east_part_w_N, COUNTER_FRONT_T, H),
                      ((sd_east_edge + WALL_E) / 2,
                       partition_y_center, H / 2),
                      material=MAT_WALL,
                      wall_id="partition", wall_normal=(0, +1, 0))

        # Lintel above staff door
        sd_lintel_h = H - STAFF_DOOR_H
        _wall_box("partition_staff_lintel",
                  (STAFF_DOOR_W, COUNTER_FRONT_T, sd_lintel_h),
                  (STAFF_DOOR_X, partition_y_center,
                   STAFF_DOOR_H + sd_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="partition", wall_normal=(0, +1, 0))

        # Staff door (closed)
        _interior_door_closed(
            "staff_door",
            location=(STAFF_DOOR_X, 0, STAFF_DOOR_H / 2),
            size_wh=(STAFF_DOOR_W, STAFF_DOOR_H),
            facing_deg=0,    # faces north, into corridor
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === WAITING CHAIRS (corridor's north wall) ===
        # 3 chairs facing south, in the central section of the corridor
        # between the two patient room doors. For "anxious family
        # member waiting in the hallway" beats.
        WAIT_CHAIR_Y = +2.65    # backrest near WALL_N=+3.0
        for tag, cx in [('W', -1.5), ('M', 0.0), ('E', +1.5)]:
            _dining_chair(
                f"wait_chair_{tag}",
                seat_center_xy=(cx, WAIT_CHAIR_Y),
                facing_deg=180,    # faces south, toward counter
                mat_frame=MAT_CHAIR_FRAME,
                mat_seat=MAT_CHAIR_SEAT,
            )

        # === FILING CABINETS (station's west wall) ===
        # 4 metal filing cabinets stacked along the west wall in the
        # enclosed station area. Drawers face east into the working
        # zone. Fills the previously-sparse area visible behind the
        # counter from corridor side (through the service window).
        cab_x = WALL_W + 0.25    # against west wall, depth/2 inset
        for i, cy in enumerate([-2.5, -2.0, -1.5, -1.0]):
            _filing_cabinet(
                f"file_cab_{i}",
                location_xy=(cab_x, cy),
                facing_deg=90,    # drawers face east
                mat_body="STEEL_GREY_DARK",
                mat_handle=MAT_HANDLE,
            )

        # === ACTION ZONES ===

        # nurse_at_station_zone — west chair, working at desk
        action_zone(
            ac, "nurse_at_station_zone",
            (CHAIR_W_X, CHAIR_Y, 0.45),
            facing_deg=0,
            archetype_tags=[
                "single_seated", "at_desk", "nurse_position",
                "phone_call_seated", "charting", "looking_at_monitor",
                "typing_at_keyboard", "picking_up_phone",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # second_nurse_zone — east chair, second nurse
        action_zone(
            ac, "second_nurse_zone",
            (CHAIR_E_X, CHAIR_Y, 0.45),
            facing_deg=0,
            archetype_tags=[
                "single_seated", "at_desk", "second_nurse",
                "two_shot_at_station", "conferring_with_colleague",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # counter_visitor_zone — corridor side of counter, leaning on it
        action_zone(
            ac, "counter_visitor_zone",
            (0, +0.40, 0),
            facing_deg=180,    # facing south, toward nurse
            archetype_tags=[
                "single_close", "at_counter", "asking_for_info",
                "leaning_on_counter", "visitor_at_reception",
                "demanding_answers", "anxious_family_member",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # corridor_walking_zone — mid-corridor, walk-and-talk position
        action_zone(
            ac, "corridor_walking_zone",
            (0, +1.8, 0),
            facing_deg=270,    # facing west, toward window terminus
            archetype_tags=[
                "single_traversing", "walking_corridor",
                "doctor_walking", "patient_being_wheeled",
                "anxious_pacing", "running_to_emergency",
                "two_shot_walk_and_talk",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.6,
        )

        # waiting_chair_zone — center waiting chair, family in hallway
        action_zone(
            ac, "waiting_chair_zone",
            (0.0, WAIT_CHAIR_Y, 0.45),
            facing_deg=180,
            archetype_tags=[
                "single_seated", "waiting_for_news",
                "anxious_family_member", "head_in_hands",
                "waiting_in_corridor", "vigil_in_hallway",
                "praying_in_hospital", "phone_call_seated",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # patient_door_W_zone — at the west patient door
        action_zone(
            ac, "patient_door_W_zone",
            (DOOR_PATIENT_W_X, +2.40, 0),
            facing_deg=0,
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "entering_patient_room", "leaving_patient_room",
                "knocking_on_door", "hesitating_at_door",
                "delivering_news_at_door",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # patient_door_E_zone — at the east patient door
        action_zone(
            ac, "patient_door_E_zone",
            (DOOR_PATIENT_E_X, +2.40, 0),
            facing_deg=0,
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "entering_patient_room", "leaving_patient_room",
                "knocking_on_door", "hesitating_at_door",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # corridor_end_zone — at the east-wall corridor end door
        action_zone(
            ac, "corridor_end_zone",
            (WALL_E - 0.50, DOOR_END_Y, 0),
            facing_deg=270,    # facing west, into corridor
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "entering_wing", "leaving_wing",
                "doctor_arriving", "code_blue_entry",
                "looking_down_corridor",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("counter_top_C",
                (0, cf_center_y, COUNTER_FRONT_H + COUNTER_TOP_T))
        ac.snap("counter_top_W",
                (-1.5, cf_center_y, COUNTER_FRONT_H + COUNTER_TOP_T))
        ac.snap("counter_top_E",
                (+1.5, cf_center_y, COUNTER_FRONT_H + COUNTER_TOP_T))
        ac.snap("desk_top_W", (CHAIR_W_X, desk_y, COUNTER_DESK_H))
        ac.snap("desk_top_E", (CHAIR_E_X, desk_y, COUNTER_DESK_H))
        ac.snap("whiteboard_C", (WB_X, wb_y, wb_z_center))
        ac.snap("corridor_floor_C", (0, +1.5, 0.001))    # for prop placement

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -1.50, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 6.00 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -1.50, 1.5))
        ac.snap("anchor_target_wall_north", (0, 3.00, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 1.50, 1.5))
        ac.snap("anchor_target_wall_south", (0, -3.00, 1.5))

        ac.snap("anchor_cam_wall_east", (-3.50, 0, 1.5))
        ac.snap("anchor_target_wall_east", (5.00, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (3.50, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-5.00, 0, 1.5))
