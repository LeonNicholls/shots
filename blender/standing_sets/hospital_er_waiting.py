"""
standing_sets/hospital_er_waiting.py
====================================
Standing set builder for hospital_er_waiting.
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


@register_set("hospital_er_waiting")
def build_hospital_er_waiting():
    """Hospital ER waiting room — 9.0m × 6.5m × 2.7m. The chaotic
    public-space anchor for hospital scenes — distinct from the
    intimate patient room, semi-private double room, and working
    nurses' station. This is where:
      - Anxious family wait hours for news on a loved one
      - Patients in pain wait to be triaged
      - Doctors emerge to deliver outcomes (good or bad)
      - The TV is always on, the news always grim, characters
        glance up at it periodically
      - Late-night quiet contrasts with daytime chaos

    Layout (origin at floor center, long axis east-west):
      - Triage counter along NORTH portion (5m wide), centered
        on north wall area (x=-2.5 to +2.5)
      - Open service window above counter (no glass — different
        from the police waiting room's bulletproof partition;
        ER triage is more accessible)
      - Reception area BEHIND counter (north of y=0): triage
        nurse chair + computer monitor on the desk
      - Side partitions full-height east and west of counter,
        closing off the reception
      - Wall header above counter (z=2.10 to ceiling)
      - Waiting area south of counter (3.25m deep)
      - 6 waiting chairs: 3 along east wall facing west,
        3 along west wall facing east — the iconic "rows
        against the walls" ER vocabulary
      - TV mounted high on east wall (z=2.0): the muted news
        screen — an ER signature feature
      - Public entry door on SOUTH wall offset west (x=-2.0,
        width 1.20m — wider for "ambulance crew rolling
        gurney" beats)
      - Treatment door on SOUTH wall offset east (x=+2.0,
        width 0.95m — patients called back through here)

    Materials — institutional but warmer than the holding cell:
      - Floor: LINOLEUM_PALE
      - Walls: WALL_PAINT_OFF_WHITE
      - Counter front: WOOD_DARK
      - Counter top + reception desk: STONE_COUNTER_LIGHT
      - Wall header above counter: WALL_PAINT_OFF_WHITE
      - Chair frames: STEEL_GREY_DARK (the institutional
        attached-chair-row feel)
      - Chair seats: FABRIC_NEUTRAL (NB2 paints vinyl wear)
      - TV body: PLASTIC_BLACK
      - TV screen: EMISSIVE_SCREEN (NB2 paints muted news,
        ticker, weather)
      - Lighting: 4 ceiling fluorescents in 2x2 grid (energy
        350 — bright institutional)

    Action zones (8) — the cinematic vocabulary of ER waiting:
      triage_nurse_zone        — behind counter, "next!" position
      at_triage_window_zone    — civilian at counter, demanding
                                 answers / checking in
      waiting_chair_W_zone     — west-row middle chair, waiting
      waiting_chair_E_zone     — east-row middle chair, waiting
      anxious_pacing_zone      — center of waiting area, the
                                 family member who can't sit still
      entry_door_zone          — at south entry, just walked in
                                 (ambulance arrival, family
                                 rushing in)
      treatment_door_zone      — at treatment door, being called
                                 back, the relief moment
      at_TV_zone               — looking up at the mounted TV,
                                 the "muted news" beat that's
                                 iconic for ER waiting rooms

    Iconic shots this set is built for:
      - Wide establishing: camera at south wall looking north,
        the rows of chairs flanking the open corridor, triage
        counter visible at the back
      - Pacing OS over chair: camera over the shoulder of a
        seated family member, the anxious pacer in mid-frame
      - The doctor emerges: camera at chair area looking east,
        treatment door opens, doctor steps out
      - At the window: tight on civilian at triage glass-less
        counter, nurse on the other side
      - Up at the TV: low angle from chair area looking up at
        the screen, the muted-news beat
      - 3 a.m. quiet: long lens from one end of the waiting
        area, single person huddled in a chair
    """
    with AssetCollection("hospital_er_waiting") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 9.0
        D = 6.5
        H = 2.7
        WALL_T = 0.10
        WALL_S = -D / 2     # -3.25
        WALL_N = +D / 2     # +3.25
        WALL_E = +W / 2     # +4.50
        WALL_W = -W / 2     # -4.50

        # Triage counter (centered E-W, along north side)
        COUNTER_LEN_X      = 5.0    # 5m wide, x=-2.5 to +2.5
        COUNTER_FRONT_T    = 0.10
        COUNTER_TOP_DEPTH  = 0.50
        COUNTER_FRONT_H    = 1.10
        COUNTER_TOP_T      = 0.04
        DESK_DEPTH         = 0.55
        DESK_H             = 0.75
        DESK_TOP_T         = 0.04
        WIN_HEAD_Z         = 2.10    # window opening top (header below)
        COUNTER_X_W = -COUNTER_LEN_X / 2    # -2.5
        COUNTER_X_E = +COUNTER_LEN_X / 2    # +2.5
        COUNTER_FRONT_Y = 0.0    # front face of counter
        COUNTER_BACK_Y  = COUNTER_FRONT_Y + COUNTER_FRONT_T    # 0.10

        # Reception desk behind counter (lower work surface)
        DESK_FRONT_Y = COUNTER_BACK_Y    # 0.10
        DESK_BACK_Y  = DESK_FRONT_Y + DESK_DEPTH    # 0.65

        # Doors (both on south wall, opposite ends)
        ENTRY_X    = -2.0
        ENTRY_W    = 1.20
        ENTRY_H    = 2.20
        TREAT_X    = +2.0
        TREAT_W    = 0.95
        TREAT_H    = 2.10

        # Chairs (along east/west walls, 3 each, facing inward)
        CHAIR_W_X = WALL_W + 0.28    # -4.22, near west wall
        CHAIR_E_X = WALL_E - 0.28    # +4.22, near east wall
        CHAIR_YS  = [-2.50, -1.50, -0.50]    # 3 chairs per row

        # TV mounted high on east wall (over middle of waiting area,
        # clear of the east partition that extends from counter to
        # east wall at y=0 to +0.10)
        TV_X = WALL_E
        TV_Y = -1.50
        TV_Z = 2.00
        TV_W_DIM = 0.80
        TV_T = 0.05
        TV_H_DIM = 0.50

        # Triage nurse chair behind counter
        NURSE_CHAIR_X = 0.0
        NURSE_CHAIR_Y = +0.95    # behind desk

        # Monitor on desk (faces north so nurse facing south can see it)
        # Wait: nurse faces south (toward the public). Monitor should
        # face nurse, i.e., screen faces NORTH. So monitor body sits
        # south of nurse, with screen on north face.
        # Actually, nurse is BEHIND counter, faces SOUTH (toward window).
        # Monitor is ON the desk between nurse and the window. Screen
        # faces north toward nurse.
        MON_X       = 0.0
        MON_Y       = COUNTER_BACK_Y + 0.20    # 0.30, on desk between
                                                # counter and nurse
        MON_BODY_W  = 0.50
        MON_BODY_T  = 0.05
        MON_BODY_H  = 0.30
        MON_Z       = DESK_H + MON_BODY_H / 2    # 0.90

        # === MATERIALS ===
        MAT_FLOOR        = "LINOLEUM_PALE"
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_TRIM         = "STEEL_GREY_DARK"
        MAT_DOOR         = "WOOD_DARK"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"
        MAT_COUNTER_FRONT = "WOOD_DARK"
        MAT_COUNTER_TOP  = "STONE_COUNTER_LIGHT"
        MAT_DESK         = "STONE_COUNTER_LIGHT"
        MAT_PARTITION    = "WALL_PAINT_OFF_WHITE"
        MAT_CHAIR_FRAME  = "STEEL_GREY_DARK"
        MAT_CHAIR_SEAT   = "FABRIC_NEUTRAL"
        MAT_TV_BODY      = "PLASTIC_BLACK"
        MAT_TV_SCREEN    = "EMISSIVE_SCREEN"
        MAT_MON_BODY     = "PLASTIC_BLACK"
        MAT_MON_SCREEN   = "EMISSIVE_SCREEN"
        MAT_NURSE_CHAIR  = "PLASTIC_BLACK"
        MAT_NURSE_SEAT   = "FABRIC_NEUTRAL"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL (with TWO doors: entry and treatment) ===
        # Cut wall into 5 segments around the two doors
        e_half = ENTRY_W / 2    # 0.60
        t_half = TREAT_W / 2    # 0.475
        seg_x_breaks = [
            (WALL_W,            ENTRY_X - e_half),    # west of entry
            (ENTRY_X + e_half,  TREAT_X - t_half),    # between doors
            (TREAT_X + t_half,  WALL_E),              # east of treatment
        ]
        for i, (x0, x1) in enumerate(seg_x_breaks):
            seg_w = x1 - x0
            if seg_w <= 0.001: continue
            _wall_box(f"wall_S_{i}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_S - WALL_T / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="south", wall_normal=(0, +1, 0))
        # Lintel above entry door
        e_lintel_h = H - ENTRY_H
        _wall_box("wall_S_entry_lintel",
                  (ENTRY_W, WALL_T, e_lintel_h),
                  (ENTRY_X, WALL_S - WALL_T / 2,
                   ENTRY_H + e_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))
        # Lintel above treatment door
        t_lintel_h = H - TREAT_H
        _wall_box("wall_S_treat_lintel",
                  (TREAT_W, WALL_T, t_lintel_h),
                  (TREAT_X, WALL_S - WALL_T / 2,
                   TREAT_H + t_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))

        # === NORTH WALL (solid; behind reception) ===
        _wall_box("wall_N",
                  (W, WALL_T, H),
                  (0, WALL_N + WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))

        # === EAST WALL (solid; chairs along + TV mounted) ===
        _wall_box("wall_E",
                  (WALL_T, D, H),
                  (WALL_E + WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))

        # === WEST WALL (solid; chairs along) ===
        _wall_box("wall_W",
                  (WALL_T, D, H),
                  (WALL_W - WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))

        # === ENTRY DOOR (closed, south wall) ===
        _interior_door_closed(
            "entry_door",
            location=(ENTRY_X, WALL_S, ENTRY_H / 2),
            size_wh=(ENTRY_W, ENTRY_H),
            facing_deg=0,    # faces north, into room
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === TREATMENT DOOR (closed, south wall) ===
        _interior_door_closed(
            "treatment_door",
            location=(TREAT_X, WALL_S, TREAT_H / 2),
            size_wh=(TREAT_W, TREAT_H),
            facing_deg=0,
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='L',
        )

        # === TRIAGE COUNTER (front face, top, lower desk) ===
        # Counter front (south face, public-facing)
        box("counter_front",
            (COUNTER_LEN_X, COUNTER_FRONT_T, COUNTER_FRONT_H),
            (0, COUNTER_FRONT_Y + COUNTER_FRONT_T / 2,
             COUNTER_FRONT_H / 2),
            material=MAT_COUNTER_FRONT)
        # Counter top (slim slab on top of counter front)
        # Top extends slightly south for an overhang; spans counter
        # length exactly (no x overhang to avoid colliding with side
        # partitions)
        box("counter_top",
            (COUNTER_LEN_X, COUNTER_TOP_DEPTH, COUNTER_TOP_T),
            (0, COUNTER_FRONT_Y - COUNTER_TOP_DEPTH/2 + COUNTER_FRONT_T/2 + 0.20,
             COUNTER_FRONT_H + COUNTER_TOP_T / 2),
            material=MAT_COUNTER_TOP)
        # Lower work desk behind the counter (where the nurse works)
        box("desk_body",
            (COUNTER_LEN_X, DESK_DEPTH, DESK_H),
            (0, (DESK_FRONT_Y + DESK_BACK_Y) / 2, DESK_H / 2),
            material=MAT_COUNTER_FRONT)
        box("desk_top",
            (COUNTER_LEN_X, DESK_DEPTH, DESK_TOP_T),
            (0, (DESK_FRONT_Y + DESK_BACK_Y) / 2, DESK_H + DESK_TOP_T/2),
            material=MAT_DESK)

        # === SIDE PARTITIONS (full height, east and west of counter) ===
        # Close off the reception area; they form the framing of the
        # service window opening
        for label, (x0, x1) in [
            ('W', (WALL_W, COUNTER_X_W)),
            ('E', (COUNTER_X_E, WALL_E)),
        ]:
            seg_w = x1 - x0
            if seg_w <= 0.001: continue
            box(f"partition_{label}",
                (seg_w, COUNTER_FRONT_T, H),
                ((x0 + x1) / 2, COUNTER_FRONT_Y + COUNTER_FRONT_T / 2, H / 2),
                material=MAT_PARTITION)

        # === WALL HEADER ABOVE COUNTER (open service window between) ===
        header_h = H - WIN_HEAD_Z
        box("counter_wall_header",
            (COUNTER_LEN_X, COUNTER_FRONT_T, header_h),
            (0, COUNTER_FRONT_Y + COUNTER_FRONT_T / 2,
             WIN_HEAD_Z + header_h / 2),
            material=MAT_PARTITION)

        # === MONITOR ON RECEPTION DESK ===
        # Body on desk, screen facing nurse (north)
        box("triage_monitor_body",
            (MON_BODY_W, MON_BODY_T, MON_BODY_H),
            (MON_X, MON_Y, MON_Z),
            material=MAT_MON_BODY)
        # Screen on north face (facing nurse who sits at NURSE_CHAIR_Y)
        box("triage_monitor_screen",
            (MON_BODY_W * 0.85, 0.01, MON_BODY_H * 0.80),
            (MON_X, MON_Y + MON_BODY_T / 2 + 0.005, MON_Z),
            material=MAT_MON_SCREEN)

        # === TRIAGE NURSE OFFICE CHAIR (behind counter) ===
        _office_chair(
            "triage_nurse_chair",
            seat_center_xy=(NURSE_CHAIR_X, NURSE_CHAIR_Y),
            facing_deg=180,    # facing south (toward public window)
            mat_frame=MAT_TRIM,
            mat_seat=MAT_NURSE_SEAT,
        )

        # === WAITING CHAIRS (3 along west wall + 3 along east wall) ===
        # West row: facing east (fdeg=90)
        for i, cy in enumerate(CHAIR_YS):
            _dining_chair(
                f"waiting_chair_W_{i}",
                seat_center_xy=(CHAIR_W_X, cy),
                facing_deg=90,
                mat_frame=MAT_CHAIR_FRAME,
                mat_seat=MAT_CHAIR_SEAT,
            )
        # East row: facing west (fdeg=270)
        for i, cy in enumerate(CHAIR_YS):
            _dining_chair(
                f"waiting_chair_E_{i}",
                seat_center_xy=(CHAIR_E_X, cy),
                facing_deg=270,
                mat_frame=MAT_CHAIR_FRAME,
                mat_seat=MAT_CHAIR_SEAT,
            )

        # === TV MOUNTED ON EAST WALL ===
        # TV body (against wall, mounted high)
        box("tv_body",
            (TV_T, TV_W_DIM, TV_H_DIM),
            (TV_X - TV_T / 2, TV_Y, TV_Z),
            material=MAT_TV_BODY)
        # Screen on west face (facing into room)
        box("tv_screen",
            (0.01, TV_W_DIM * 0.92, TV_H_DIM * 0.88),
            (TV_X - TV_T - 0.005, TV_Y, TV_Z),
            material=MAT_TV_SCREEN)

        # === LIGHTING ===
        # 4 ceiling fluorescents in 2x2 grid (bright institutional)
        for i, (fx, fy) in enumerate([
            (-2.0, -1.5), (+2.0, -1.5),    # waiting area
            (-2.0, +1.5), (+2.0, +1.5),    # reception area
        ]):
            _ceiling_fluorescent(
                f"fluor_{i}",
                location_xy=(fx, fy),
                ceiling_z=H,
                size_xy=(1.20, 0.30),
                light_energy=350,
            )

        # === ACTION ZONES ===

        # triage_nurse_zone — behind counter
        action_zone(
            ac, "triage_nurse_zone",
            (NURSE_CHAIR_X, NURSE_CHAIR_Y, 0.45),
            facing_deg=180,    # facing south (toward public window)
            archetype_tags=[
                "single_seated", "at_reception_desk",
                "triage_nurse_position", "calling_next_patient",
                "checking_records", "delivering_news_through_window",
                "picking_up_phone", "behind_counter",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # at_triage_window_zone — civilian at counter (south side)
        action_zone(
            ac, "at_triage_window_zone",
            (0, COUNTER_FRONT_Y - 0.40, 0),
            facing_deg=0,    # facing north (toward window)
            archetype_tags=[
                "single_at_counter", "at_window_civilian",
                "checking_in", "demanding_answers",
                "asking_about_loved_one", "leaning_on_counter",
                "filling_out_form", "anxious_at_window",
                "showing_insurance_card",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # waiting_chair_W_zone — middle west chair
        action_zone(
            ac, "waiting_chair_W_zone",
            (CHAIR_W_X, CHAIR_YS[1], 0.45),    # middle chair y=-1.5
            facing_deg=90,    # facing east (into the room)
            archetype_tags=[
                "single_seated", "in_waiting_chair",
                "waiting_for_news", "anxious_waiter",
                "exhausted_waiter", "looking_at_phone",
                "head_in_hands", "patient_in_pain_seated",
                "looking_up_at_TV",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # waiting_chair_E_zone — middle east chair
        action_zone(
            ac, "waiting_chair_E_zone",
            (CHAIR_E_X, CHAIR_YS[1], 0.45),    # middle chair y=-1.5
            facing_deg=270,    # facing west (into the room)
            archetype_tags=[
                "single_seated", "in_waiting_chair",
                "waiting_for_news", "anxious_waiter",
                "exhausted_waiter", "head_in_hands",
                "patient_in_pain_seated",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # anxious_pacing_zone — center of waiting area
        action_zone(
            ac, "anxious_pacing_zone",
            (0, -1.5, 0),
            facing_deg=0,
            archetype_tags=[
                "single_close", "pacing", "anxious_pacing",
                "can_not_sit_still", "agitated_family_member",
                "phone_to_ear", "hands_on_head",
                "looking_at_treatment_door", "waiting_for_doctor",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # entry_door_zone — at south entry
        action_zone(
            ac, "entry_door_zone",
            (ENTRY_X, WALL_S + 0.50, 0),
            facing_deg=0,    # facing north (into room)
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "entering_ER", "rushing_into_ER",
                "ambulance_crew_arriving", "family_arriving",
                "walking_in_disoriented",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # treatment_door_zone — at treatment door
        action_zone(
            ac, "treatment_door_zone",
            (TREAT_X, WALL_S + 0.50, 0),
            facing_deg=0,    # facing north (away from door, into room)
            archetype_tags=[
                "doorway_threshold", "single_close",
                "doctor_emerging", "called_back_to_treatment",
                "delivering_news_to_family", "the_relief_moment",
                "the_devastating_news_moment",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # at_TV_zone — looking up at TV on east wall
        action_zone(
            ac, "at_TV_zone",
            (+1.50, -1.50, 0),
            facing_deg=90,    # facing east (toward TV)
            archetype_tags=[
                "single_close", "looking_up", "watching_TV",
                "muted_news_glance", "transfixed_by_news",
                "distracted_from_worry",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("counter_top_C",
                (0, COUNTER_FRONT_Y + COUNTER_TOP_DEPTH/2,
                 COUNTER_FRONT_H + COUNTER_TOP_T))
        ac.snap("counter_top_W",
                (-2.0, COUNTER_FRONT_Y + COUNTER_TOP_DEPTH/2,
                 COUNTER_FRONT_H + COUNTER_TOP_T))
        ac.snap("counter_top_E",
                (+2.0, COUNTER_FRONT_Y + COUNTER_TOP_DEPTH/2,
                 COUNTER_FRONT_H + COUNTER_TOP_T))
        ac.snap("desk_top_C",
                (0, (DESK_FRONT_Y + DESK_BACK_Y)/2, DESK_H + DESK_TOP_T))
        ac.snap("triage_monitor_screen",
                (MON_X, MON_Y + MON_BODY_T/2, MON_Z))
        ac.snap("TV_screen_C",
                (TV_X - TV_T, TV_Y, TV_Z))
        # Representative chair snaps (one per row)
        ac.snap("chair_W_seat_C", (CHAIR_W_X, CHAIR_YS[1], 0.45))
        ac.snap("chair_E_seat_C", (CHAIR_E_X, CHAIR_YS[1], 0.45))
        ac.snap("triage_nurse_seat",
                (NURSE_CHAIR_X, NURSE_CHAIR_Y, 0.45))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -1.75, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 6.50 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -1.75, 1.5))
        ac.snap("anchor_target_wall_north", (0, 3.25, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 1.75, 1.5))
        ac.snap("anchor_target_wall_south", (0, -3.25, 1.5))

        ac.snap("anchor_cam_wall_east", (-3.00, 0, 1.5))
        ac.snap("anchor_target_wall_east", (4.50, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (3.00, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-4.50, 0, 1.5))
