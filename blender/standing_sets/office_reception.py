"""
standing_sets/office_reception.py
=================================
Standing set builder for office_reception.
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


@register_set("office_reception")
def build_office_reception():
    """Office Reception / Waiting Room — 6.5m × 5.5m × 3.0m. The
    public-facing entry to a corporate office. Where the visitor
    signs in / announces themselves, where the receptionist is the
    first impression and gatekeeper, where job interview candidates
    wait nervously, where vendors and clients wait to be called
    back.

    Cinematic complement to office_open_floor + executive_office +
    office_break_room — completing the corporate four-set:
      - Reception is the PUBLIC-FACING space (where outsiders first
        encounter the company)
      - Open floor is the COLLECTIVE work space
      - Exec office is the SINGLE-OCCUPANT authority space
      - Break room is the SOCIAL utility space

    Distinguished from other waiting rooms in the library:
      - police_waiting_room: bulletproof glass partition,
        hardware grille, cold institutional. Reception is OPEN
        (welcoming, no protective partition).
      - hospital_er_waiting: triage counter, many chairs (6+,
        for high-volume waiting in distress). Reception has
        FEWER chairs (3, for low-volume corporate appointments)
        and a regular reception desk.
      - house_hallway_foyer: residential entry, family scale.
        Reception is COMMERCIAL scale, with a paid greeter
        behind a desk.

    Iconic beats this set is built for:
      - The arrival: visitor walks through main door, scans the
        room, approaches reception desk
      - "I'm here to see Mr. Smith" — visitor announcing
        themselves at desk, receptionist looking up
      - "Please have a seat, he'll be right with you" —
        receptionist gesturing toward waiting chairs
      - The waiting limbo — flipping through magazines,
        glancing at watch, checking phone
      - "He'll see you now" — receptionist at desk gesturing
        toward inner door
      - The interview candidate — sitting too straight,
        rehearsing answers under breath
      - The receptionist phone call — answering "Smith
        Industries, how may I direct your call"
      - The departure — visitor exits through main door,
        rcptionist returns to monitor

    Layout (origin at floor center, reception desk at NORTH):
      - Reception desk at (0, +1.55), 2.5m wide × 0.60m deep,
        L-SHAPED in cross-section: tall front block (1.15m,
        visitor side) hides the receptionist's lower body and
        work area; lower work surface (0.75m, receptionist
        side) where keyboard/monitor/phone sit
      - Receptionist office chair at (0, +2.20) facing south
        (toward visitor)
      - Computer monitor + keyboard + phone on work surface
      - Logo wall on north wall behind desk (NB2 paints
        company logo)
      - Inner door on north wall offset east at x=+2.0 (leads
        to inner offices)
      - 3 waiting chairs along west wall: chair_S at
        (-3.025, -1.80), chair_M at (-3.025, -0.50), chair_N
        at (-3.025, +0.80), all facing east into the lobby
      - 2 small side tables between chairs (for water bottles,
        magazines, phone)
      - Coffee table at (-1.5, -0.50) — center of lobby, in
        front of waiting chairs, magazines on top
      - Plant in NW corner at (-2.80, +2.30)
      - Main entry door on south wall, centered, width 1.20m
        (slightly wider than internal doors — main entry)

    Materials — modern corporate reception vocabulary:
      - Floor: WOOD_DARK (modern luxury hardwood; distinct
        from break room's LINOLEUM_PALE and chambers' CARPET_DARK)
      - Walls + ceiling: WALL_PAINT_OFF_WHITE
      - Reception desk: WOOD_DARK front block + STONE_COUNTER_LIGHT
        counter top (light/dark contrast at the visitor's eye
        level)
      - Receptionist chair: STEEL_GREY_DARK + FABRIC_NEUTRAL
        (modern office chair)
      - Waiting chairs: WOOD_MEDIUM frame + FABRIC_NEUTRAL seat
        (warmer/softer than receptionist's chair — for guest
        comfort)
      - Side tables + coffee table: WOOD_DARK
      - Plant: PLASTIC_BLACK pot + WALL_PAINT_INSTITUTIONAL_GREEN
        body (NB2 paints leafy greenery)
      - Logo wall: STEEL_GREY_DARK (dark contrasting accent
        wall behind desk where company logo goes)
      - Lighting: 4 RECESSED CANS (softer than open floor's
        harsh fluorescents — corporate hospitality lighting)

    Action zones (9):
      receptionist_at_desk_zone   — receptionist in chair behind
                                    desk, "may I help you?",
                                    answering phone, typing
      visitor_at_desk_zone        — visitor at south face of
                                    desk, "I'm here to see..."
                                    leaning on counter
      waiting_chair_S_zone        — south waiting chair
      waiting_chair_M_zone        — middle waiting chair
      waiting_chair_N_zone        — north waiting chair
      main_door_zone              — at south entrance,
                                    arrival/departure beat
      inner_door_zone             — at north inner door,
                                    "they'll see you now"
      standing_in_lobby_zone      — center of lobby on feet,
                                    pacing, anxious waiting
      coffee_table_zone           — leaning over coffee table,
                                    grabbing magazine

    Iconic shots:
      - The arrival establishing: from main door looking N,
        reception desk dominating the back wall, waiting chairs
        on left, the long approach to the desk
      - At-the-desk two-shot: medium of visitor and receptionist
        with the L-shape desk between them, the receptionist
        slightly elevated behind their counter
      - Waiting-room wide: from desk POV looking S, three
        waiting chairs in a row, lobby foreground, main door
        visible
      - Through-the-glass walk: receptionist's POV watching
        visitor approach from south door
      - The summons: medium of receptionist gesturing toward
        inner door, visitor rising from waiting chair
    """
    with AssetCollection("office_reception") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 6.5
        D = 5.5
        H = 3.0
        WALL_T = 0.10
        WALL_S = -D / 2     # -2.75
        WALL_N = +D / 2     # +2.75
        WALL_E = +W / 2     # +3.25
        WALL_W = -W / 2     # -3.25

        # Reception desk (L-shape: tall front + lower back work surface)
        DESK_X_C         = 0.0
        DESK_W_DIM       = 2.50
        DESK_S           = +1.25    # south face of desk
        DESK_FRONT_DEPTH = 0.30     # depth of tall front block
        DESK_BACK_DEPTH  = 0.30     # depth of lower work surface
        DESK_FRONT_H     = 1.15     # height of tall front block
        DESK_BACK_H      = 0.75     # height of work surface
        COUNTER_TOP_T    = 0.04
        END_PANEL_T      = 0.05

        # Receptionist chair
        RECEP_CHAIR_X    = 0.0
        RECEP_CHAIR_Y    = +2.20

        # Logo wall (north wall, behind desk)
        LOGO_X           = 0.0
        LOGO_Y           = WALL_N - 0.025    # +2.725
        LOGO_W           = 1.50
        LOGO_D           = 0.04
        LOGO_H           = 0.80
        LOGO_Z_C         = 1.80

        # Inner door (north wall, offset east)
        INNER_DOOR_X     = +2.00
        INNER_DOOR_W     = 1.00
        INNER_DOOR_H     = 2.10

        # Main entry door (south wall, centered)
        MAIN_DOOR_X      = 0.0
        MAIN_DOOR_W      = 1.20
        MAIN_DOOR_H      = 2.20

        # Waiting chairs (3 along west wall, facing east)
        WAIT_X           = WALL_W + 0.225    # -3.025
        WAIT_S_Y         = -1.80
        WAIT_M_Y         = -0.50
        WAIT_N_Y         = +0.80

        # Side tables between chairs
        SIDE_TBL_W_DIM   = 0.40
        SIDE_TBL_D_DIM   = 0.40
        SIDE_TBL_H       = 0.55
        SIDE_TBL_1_Y     = (WAIT_S_Y + WAIT_M_Y) / 2    # -1.15
        SIDE_TBL_2_Y     = (WAIT_M_Y + WAIT_N_Y) / 2    # +0.15

        # Coffee table (center-west, in front of waiting chairs)
        COFF_X           = -1.50
        COFF_Y           = -0.50
        COFF_W_DIM       = 0.90
        COFF_D_DIM       = 0.50
        COFF_H_DIM       = 0.40

        # Plant (NW corner)
        PLANT_X          = -2.80
        PLANT_Y          = +2.30
        PLANT_POT_R      = 0.20
        PLANT_POT_H      = 0.40
        PLANT_BODY_R     = 0.30
        PLANT_BODY_H     = 0.80

        # === MATERIALS ===
        MAT_FLOOR        = "WOOD_DARK"
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_DESK_FRONT   = "WOOD_DARK"
        MAT_DESK_TOP     = "WOOD_DARK"
        MAT_COUNTER_TOP  = "STONE_COUNTER_LIGHT"
        MAT_RECEP_FRAME  = "STEEL_GREY_DARK"
        MAT_RECEP_SEAT   = "FABRIC_NEUTRAL"
        MAT_VCHAIR_F     = "WOOD_MEDIUM"
        MAT_VCHAIR_S     = "FABRIC_NEUTRAL"
        MAT_SIDE_TBL     = "WOOD_DARK"
        MAT_COFF_TBL     = "WOOD_DARK"
        MAT_PLANT_POT    = "PLASTIC_BLACK"
        MAT_PLANT_BODY   = "WALL_PAINT_INSTITUTIONAL_GREEN"
        MAT_LOGO_WALL    = "STEEL_GREY_DARK"
        MAT_DOOR         = "WOOD_DARK"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"
        MAT_TRIM         = "STEEL_GREY_DARK"
        MAT_APPLIANCE    = "PLASTIC_BLACK"
        MAT_SCREEN       = "EMISSIVE_SCREEN"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL (with main entry door) ===
        d_half = MAIN_DOOR_W / 2
        for label, (x0, x1) in [
            ('W', (WALL_W, MAIN_DOOR_X - d_half)),
            ('E', (MAIN_DOOR_X + d_half, WALL_E)),
        ]:
            seg_w = x1 - x0
            if seg_w <= 0.001: continue
            _wall_box(f"wall_S_{label}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_S - WALL_T / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="south", wall_normal=(0, +1, 0))
        # Lintel above main door
        s_lintel_h = H - MAIN_DOOR_H
        _wall_box("wall_S_door_lintel",
                  (MAIN_DOOR_W, WALL_T, s_lintel_h),
                  (MAIN_DOOR_X, WALL_S - WALL_T / 2,
                   MAIN_DOOR_H + s_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))

        # === NORTH WALL (with inner door) ===
        nd_half = INNER_DOOR_W / 2
        for label, (x0, x1) in [
            ('W', (WALL_W, INNER_DOOR_X - nd_half)),
            ('E', (INNER_DOOR_X + nd_half, WALL_E)),
        ]:
            seg_w = x1 - x0
            if seg_w <= 0.001: continue
            _wall_box(f"wall_N_{label}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_N + WALL_T / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="north", wall_normal=(0, -1, 0))
        # Lintel above inner door
        n_lintel_h = H - INNER_DOOR_H
        _wall_box("wall_N_door_lintel",
                  (INNER_DOOR_W, WALL_T, n_lintel_h),
                  (INNER_DOOR_X, WALL_N + WALL_T / 2,
                   INNER_DOOR_H + n_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))

        # === EAST AND WEST WALLS (solid) ===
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

        # === MAIN ENTRY DOOR (south wall, faces north into room) ===
        _interior_door_closed(
            "main_door",
            location=(MAIN_DOOR_X, WALL_S, MAIN_DOOR_H / 2),
            size_wh=(MAIN_DOOR_W, MAIN_DOOR_H),
            facing_deg=0,
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === INNER DOOR (north wall, faces south into room) ===
        _interior_door_closed(
            "inner_door",
            location=(INNER_DOOR_X, WALL_N, INNER_DOOR_H / 2),
            size_wh=(INNER_DOOR_W, INNER_DOOR_H),
            facing_deg=180,
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='L',
        )

        # === RECEPTION DESK (L-shape: tall front + low back) ===
        # Front block (visitor-facing, tall solid)
        box("desk_front_block",
            (DESK_W_DIM, DESK_FRONT_DEPTH, DESK_FRONT_H),
            (DESK_X_C, DESK_S + DESK_FRONT_DEPTH / 2,
             DESK_FRONT_H / 2),
            material=MAT_DESK_FRONT)
        # Counter top (top of front block, with slight south overhang
        # — the "lip" visitor leans on)
        box("desk_counter_top",
            (DESK_W_DIM, DESK_FRONT_DEPTH + 0.04, COUNTER_TOP_T),
            (DESK_X_C, DESK_S + DESK_FRONT_DEPTH / 2 - 0.02,
             DESK_FRONT_H + COUNTER_TOP_T / 2),
            material=MAT_COUNTER_TOP)
        # Work surface (slim slab, receptionist side, behind front block)
        WORK_Y_C = DESK_S + DESK_FRONT_DEPTH + DESK_BACK_DEPTH / 2
        box("desk_work_surface",
            (DESK_W_DIM, DESK_BACK_DEPTH, COUNTER_TOP_T),
            (DESK_X_C, WORK_Y_C, DESK_BACK_H - COUNTER_TOP_T / 2),
            material=MAT_DESK_TOP)
        # End panels (W and E supports for work surface)
        end_panel_h = DESK_BACK_H - COUNTER_TOP_T
        for tag, lx_off in [
            ('W', -DESK_W_DIM / 2 + END_PANEL_T / 2),
            ('E', +DESK_W_DIM / 2 - END_PANEL_T / 2),
        ]:
            box(f"desk_end_panel_{tag}",
                (END_PANEL_T, DESK_BACK_DEPTH, end_panel_h),
                (DESK_X_C + lx_off, WORK_Y_C, end_panel_h / 2),
                material=MAT_DESK_FRONT)

        # === COMPUTER MONITOR ON WORK SURFACE ===
        # Monitor at south end of work surface (just behind front block),
        # screen faces north toward receptionist
        MON_W = 0.45
        MON_D = 0.04
        MON_H = 0.32
        mon_y = DESK_S + DESK_FRONT_DEPTH + 0.12    # 0.12m north of front block
        box("monitor_body",
            (MON_W, MON_D, MON_H),
            (DESK_X_C, mon_y,
             DESK_BACK_H + MON_H / 2),
            material=MAT_APPLIANCE)
        # Screen on north face (facing receptionist)
        box("monitor_screen",
            (MON_W * 0.85, 0.005, MON_H * 0.80),
            (DESK_X_C, mon_y + MON_D / 2 + 0.0025,
             DESK_BACK_H + MON_H / 2),
            material=MAT_SCREEN)

        # === KEYBOARD ON WORK SURFACE ===
        kb_y = WORK_Y_C    # middle of work surface
        box("keyboard",
            (0.40, 0.15, 0.02),
            (DESK_X_C, kb_y, DESK_BACK_H + 0.01),
            material=MAT_APPLIANCE)

        # === PHONE ON WORK SURFACE (west of monitor) ===
        box("phone_base",
            (0.20, 0.15, 0.05),
            (-0.60, mon_y, DESK_BACK_H + 0.025),
            material=MAT_APPLIANCE)
        # Phone receiver (on top, slim cylinder-like box)
        box("phone_receiver",
            (0.18, 0.04, 0.04),
            (-0.60, mon_y, DESK_BACK_H + 0.07),
            material=MAT_APPLIANCE)

        # === LOGO WALL (decorative panel on north wall behind desk) ===
        box("logo_wall",
            (LOGO_W, LOGO_D, LOGO_H),
            (LOGO_X, LOGO_Y, LOGO_Z_C),
            material=MAT_LOGO_WALL)

        # === RECEPTIONIST CHAIR (office chair behind desk, facing S) ===
        _office_chair(
            "receptionist_chair",
            seat_center_xy=(RECEP_CHAIR_X, RECEP_CHAIR_Y),
            facing_deg=180,
            mat_frame=MAT_RECEP_FRAME,
            mat_seat=MAT_RECEP_SEAT,
        )

        # === WAITING CHAIRS (3 along west wall, facing east) ===
        for tag, wy in [('S', WAIT_S_Y), ('M', WAIT_M_Y), ('N', WAIT_N_Y)]:
            _dining_chair(
                f"wait_chair_{tag}",
                seat_center_xy=(WAIT_X, wy),
                facing_deg=90,    # facing east into lobby
                mat_frame=MAT_VCHAIR_F,
                mat_seat=MAT_VCHAIR_S,
            )

        # === SIDE TABLES (between waiting chairs) ===
        for tag, st_y in [('1', SIDE_TBL_1_Y), ('2', SIDE_TBL_2_Y)]:
            _coffee_table_rect(
                f"side_table_{tag}",
                location=(WAIT_X, st_y, 0),
                size_xy=(SIDE_TBL_W_DIM, SIDE_TBL_D_DIM),
                height=SIDE_TBL_H,
                material=MAT_SIDE_TBL,
            )

        # === COFFEE TABLE (center of lobby, in front of waiting chairs) ===
        _coffee_table_rect(
            "coffee_table",
            location=(COFF_X, COFF_Y, 0),
            size_xy=(COFF_W_DIM, COFF_D_DIM),
            height=COFF_H_DIM,
            material=MAT_COFF_TBL,
        )

        # === PLANT (NW corner) ===
        cylinder("plant_pot",
                 PLANT_POT_R, PLANT_POT_H,
                 (PLANT_X, PLANT_Y, PLANT_POT_H / 2),
                 segments=16,
                 material=MAT_PLANT_POT)
        cylinder("plant_body",
                 PLANT_BODY_R, PLANT_BODY_H,
                 (PLANT_X, PLANT_Y, PLANT_POT_H + PLANT_BODY_H / 2),
                 segments=16,
                 material=MAT_PLANT_BODY)

        # === LIGHTING ===
        # 4 recessed cans (softer than fluorescents — corporate
        # hospitality lighting)
        for i, (fx, fy) in enumerate([
            (-1.50, +1.00),
            (+1.50, +1.00),
            (-1.50, -1.00),
            (+1.50, -1.00),
        ]):
            _recessed_can(
                f"can_{i}",
                location_xy=(fx, fy),
                ceiling_z=H,
                light_color=(1.0, 0.95, 0.88),    # slightly warm
                light_energy=80,
            )

        # === ACTION ZONES ===

        # receptionist_at_desk_zone — at receptionist chair
        action_zone(
            ac, "receptionist_at_desk_zone",
            (RECEP_CHAIR_X, RECEP_CHAIR_Y, 0.45),
            facing_deg=180,    # facing S toward visitor
            archetype_tags=[
                "single_seated", "behind_reception_desk",
                "in_office_chair", "the_gatekeeper_position",
                "answering_phone", "typing_at_keyboard",
                "looking_up_at_visitor",
                "may_I_help_you", "checking_appointments",
                "the_first_impression",
            ],
            valid_yaw_arc=[120, 240],
            footprint_radius=0.4,
        )

        # visitor_at_desk_zone — visitor at south face of desk
        action_zone(
            ac, "visitor_at_desk_zone",
            (DESK_X_C, DESK_S - 0.40, 0),
            facing_deg=0,    # facing N toward receptionist
            archetype_tags=[
                "single_close", "at_reception_desk",
                "leaning_on_counter",
                "Im_here_to_see", "signing_in",
                "showing_ID", "asking_for_directions",
                "the_arrival_announcement",
                "delivering_documents",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # waiting_chair_S_zone
        action_zone(
            ac, "waiting_chair_S_zone",
            (WAIT_X, WAIT_S_Y, 0.45),
            facing_deg=90,    # facing east
            archetype_tags=[
                "single_seated", "in_waiting_chair",
                "the_interview_candidate_position",
                "checking_phone_in_lobby",
                "flipping_through_magazine",
                "watching_for_being_called",
                "waiting_anxiously",
                "rehearsing_answers_under_breath",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # waiting_chair_M_zone
        action_zone(
            ac, "waiting_chair_M_zone",
            (WAIT_X, WAIT_M_Y, 0.45),
            facing_deg=90,
            archetype_tags=[
                "single_seated", "in_waiting_chair",
                "middle_chair_position",
                "checking_watch", "waiting_in_lobby",
                "the_patient_visitor",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # waiting_chair_N_zone
        action_zone(
            ac, "waiting_chair_N_zone",
            (WAIT_X, WAIT_N_Y, 0.45),
            facing_deg=90,
            archetype_tags=[
                "single_seated", "in_waiting_chair",
                "north_chair_closest_to_desk",
                "earshot_of_receptionist",
                "overhearing_phone_call",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # main_door_zone — at south entrance
        action_zone(
            ac, "main_door_zone",
            (MAIN_DOOR_X, WALL_S + 0.50, 0),
            facing_deg=0,
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "entering_lobby", "leaving_lobby",
                "the_arrival_threshold",
                "the_departure_threshold",
                "scanning_room_on_arrival",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # inner_door_zone — at north door
        action_zone(
            ac, "inner_door_zone",
            (INNER_DOOR_X, WALL_N - 0.50, 0),
            facing_deg=180,    # facing S, exiting inner offices
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "to_inner_offices", "from_inner_offices",
                "summoned_visitor_position",
                "they_will_see_you_now",
                "the_executive_emerging",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # standing_in_lobby_zone — center of lobby on feet
        action_zone(
            ac, "standing_in_lobby_zone",
            (0, -0.50, 0),
            facing_deg=0,
            archetype_tags=[
                "single_close", "standing_in_lobby",
                "anxious_pacing", "waiting_on_feet",
                "checking_watch_pacing",
                "the_visitor_taking_in_room",
                "scanning_for_directions",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.30,
        )

        # coffee_table_zone — at coffee table (magazines)
        action_zone(
            ac, "coffee_table_zone",
            (COFF_X, COFF_Y - COFF_D_DIM / 2 - 0.30, 0),
            facing_deg=0,    # facing N toward coffee table
            archetype_tags=[
                "single_close", "at_coffee_table",
                "leaning_over_to_grab_magazine",
                "reaching_for_publications",
                "browsing_magazines",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.30,
        )

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("counter_top_C",
                (DESK_X_C, DESK_S + DESK_FRONT_DEPTH / 2,
                 DESK_FRONT_H + COUNTER_TOP_T))
        ac.snap("counter_top_W",
                (DESK_X_C - 0.80, DESK_S + DESK_FRONT_DEPTH / 2,
                 DESK_FRONT_H + COUNTER_TOP_T))
        ac.snap("counter_top_E",
                (DESK_X_C + 0.80, DESK_S + DESK_FRONT_DEPTH / 2,
                 DESK_FRONT_H + COUNTER_TOP_T))
        ac.snap("work_surface_C",
                (DESK_X_C, WORK_Y_C, DESK_BACK_H))
        ac.snap("monitor_screen_pos",
                (DESK_X_C, mon_y + MON_D / 2,
                 DESK_BACK_H + MON_H / 2))
        ac.snap("receptionist_chair_seat",
                (RECEP_CHAIR_X, RECEP_CHAIR_Y, 0.45))
        ac.snap("wait_chair_S_seat", (WAIT_X, WAIT_S_Y, 0.45))
        ac.snap("wait_chair_M_seat", (WAIT_X, WAIT_M_Y, 0.45))
        ac.snap("wait_chair_N_seat", (WAIT_X, WAIT_N_Y, 0.45))
        ac.snap("side_table_1_top",
                (WAIT_X, SIDE_TBL_1_Y, SIDE_TBL_H))
        ac.snap("side_table_2_top",
                (WAIT_X, SIDE_TBL_2_Y, SIDE_TBL_H))
        ac.snap("coffee_table_top",
                (COFF_X, COFF_Y, COFF_H_DIM))
        ac.snap("plant_top",
                (PLANT_X, PLANT_Y,
                 PLANT_POT_H + PLANT_BODY_H))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -1.25, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 5.50 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -1.25, 1.5))
        ac.snap("anchor_target_wall_north", (0, 2.75, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 1.25, 1.5))
        ac.snap("anchor_target_wall_south", (0, -2.75, 1.5))

        ac.snap("anchor_cam_wall_east", (-1.75, 0, 1.5))
        ac.snap("anchor_target_wall_east", (3.25, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (1.75, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-3.25, 0, 1.5))
