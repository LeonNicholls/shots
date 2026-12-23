"""
standing_sets/executive_office.py
=================================
Standing set builder for executive_office.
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


@register_set("executive_office")
def build_executive_office():
    """Executive Office — 7.0m × 8.0m × 3.0m. The corporate
    counterpart to the Judge's Chambers, completing the public/
    private set pair from the corporate side. Where the boss
    summons employees, deals are closed, the firing happens, the
    deal is signed, the late-night phone call is taken.

    The cinematic complement to office_open_floor:
      - Open floor is the COLLECTIVE working space, executive
        office is the SINGLE-OCCUPANT authority space
      - Open floor is harsh fluorescents and beige fabric, exec
        office is wood floors and city light
      - Open floor is "the team", exec office is "the boss"

    Distinguished from Judge's Chambers (the other private-office
    set):
      - More OPULENT/MODERN feel — executives have private wealth,
        chambers represent state authority
      - WOOD_DARK floor (modern luxury) vs chambers' CARPET_DARK
        (traditional institutional)
      - Floor-to-ceiling window with city skyline view (vs
        chambers' regular window)
      - Sitting area (sofa + armchairs + coffee table) for
        informal meetings — common in exec offices, less so in
        judicial chambers
      - Drinks cabinet — the iconic "let's have a drink"
        executive prop; chambers wouldn't have one
      - Credenza behind desk (display surface) vs chambers'
        bookshelves (legal volumes)
      - No robe — executives don't wear formal authority
        symbols; their authority is wealth and position

    Layout (origin at floor center, long axis north-south, desk at
    NORTH end facing south):
      - Executive desk centered N at (0, +2.5), 2.0×0.90×0.75m
        with slim slab + 2 end panels (matching new desk
        convention from cubicle desks)
      - High-back executive chair behind desk at (0, +3.20)
      - 2 visitor chairs at desk (the formal-meeting position)
        at (±0.7, +1.4), facing north
      - Credenza on north wall behind chair at (0, +3.78), low
        cabinet for displays (awards, family photos, decanters)
      - Floor-to-ceiling glass window on east wall: y=-2 to +2,
        z=0.30 to 2.80, with daylight backdrop beyond for the
        city skyline
      - Drinks cabinet on west wall at (-3.275, -1.5), the
        iconic exec prop with bottles on top
      - Sitting area in south: sofa at (0, -3.50) facing N,
        coffee table at (0, -1.5), 2 armchairs at (±0.7, -0.5)
        facing S — the L-shape with all pieces facing the
        coffee table, armchairs close together (0.55m gap
        between armrests) directly across the table from sofa
      - Door on east wall south of the window at y=-3.0,
        width 1.0m. (Door on east rather than south wall keeps
        the visitor entry path from cutting through the now-
        tighter armchair group; visitor enters from east and
        walks NW to the desk, naturally clearing the sitting
        area.)

    Materials — modern executive vocabulary:
      - Floor: WOOD_DARK (dark parquet — luxury modern)
      - Walls + ceiling: WALL_PAINT_OFF_WHITE
      - Desk: WOOD_DARK with slim slab top + 2 end panels
      - Executive chair: WOOD_DARK + FABRIC_NEUTRAL (NB2 paints
        as black executive leather)
      - Visitor chairs: WOOD_DARK + FABRIC_NEUTRAL (matching
        formal-meeting tone)
      - Sofa + armchairs: WOOD_DARK + FABRIC_NEUTRAL
      - Coffee table: WOOD_DARK
      - Credenza + drinks cabinet: WOOD_DARK
      - Window glass: GLASS_CLEAR (Transparent BSDF — wall
        behind shows through, city visible)
      - Daylight backdrop: EMISSIVE_DAYLIGHT_SKY
      - Lighting: 2 ceiling fluorescents (energy 250 — soft
        institutional) + city daylight from large window

    Action zones (9) — exec office vocabulary:
      exec_at_desk_zone        — executive in chair behind desk,
                                 closing deals, taking phone
                                 calls, signing documents
      visitor_chair_W_zone     — west visitor chair (summoned
                                 employee, business partner)
      visitor_chair_E_zone     — east visitor chair (paired)
      sofa_zone                — on the sofa, the informal
                                 meeting position, "the deal
                                 talk over drinks"
      armchair_W_zone          — west armchair, the "casual
                                 conversation" position
      door_zone                — at south door, "Come in"
      window_zone              — at east window looking out at
                                 city, the contemplation/decision
                                 moment, "looking down on it all"
      drinks_cabinet_zone      — at drinks cabinet, the "let me
                                 pour you a drink" beat, the
                                 "let's celebrate this deal"
                                 moment, the late-night drink
      standing_at_desk_zone    — visitor standing in front of
                                 desk, the confrontational beat,
                                 "I'm not standing for this"

    Iconic shots this set is built for:
      - The summons: medium of employee entering through SE door,
        executive at desk in deep background, the long approach
      - Across the desk: shot/reverse-shot, executive's POV
        looking down at visitor, visitor's POV looking up
      - Wall-of-glass establishing: low angle from sitting area
        looking northeast, exec at desk silhouetted against
        city skyline, the "master of the universe" composition
      - The drink offer: medium of executive at drinks cabinet,
        pouring two glasses, visitor on sofa in background
      - Window contemplation: profile of exec at window, city
        below, decision weighing
      - Sitting-area negotiation: two-shot of executive and
        visitor on sofa/armchair, leaning toward coffee table,
        the deal-making beat
      - The corner office reveal: from doorway looking diagonally
        across the entire room, sitting area in foreground,
        desk in middle, window beyond, the scale of the space
        alone signaling rank
    """
    with AssetCollection("executive_office") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 7.0
        D = 8.0
        H = 3.0
        WALL_T = 0.10
        WALL_S = -D / 2     # -4.0
        WALL_N = +D / 2     # +4.0
        WALL_E = +W / 2     # +3.5
        WALL_W = -W / 2     # -3.5

        # Executive desk (slim slab + end panels, like cubicle desks
        # but bigger)
        DESK_W_DIM       = 2.00
        DESK_D_DIM       = 0.90
        DESK_H_DIM       = 0.75
        DESK_TOP_T       = 0.04
        DESK_X           = 0.0
        DESK_Y           = +2.50    # centered north
        LEG_T            = 0.05

        # Executive chair (high-back, behind desk)
        ECHAIR_X         = 0.0
        ECHAIR_Y         = +3.20
        ECHAIR_W         = 0.60
        ECHAIR_D         = 0.55
        ECHAIR_BACK_H    = 0.85
        ECHAIR_SEAT_T    = 0.06
        ECHAIR_SEAT_TOP_Z = 0.45

        # Visitor chairs (2 across desk)
        VCHAIR_W_X       = -0.70
        VCHAIR_E_X       = +0.70
        VCHAIR_Y         = +1.40

        # Credenza (north wall, behind exec chair)
        CRED_X           = 0.0
        CRED_Y           = WALL_N - 0.225    # +3.775
        CRED_W_DIM       = 1.80
        CRED_D_DIM       = 0.45
        CRED_H_DIM       = 0.85

        # Drinks cabinet (west wall, mid)
        BAR_X            = WALL_W + 0.225    # -3.275
        BAR_Y            = -1.50
        BAR_W_DIM        = 0.80    # in y direction (along wall)
        BAR_D_DIM        = 0.45    # in x direction (perp to wall)
        BAR_H_DIM        = 0.85

        # Sitting area
        SOFA_X           = 0.0
        SOFA_PIVOT_Y     = -3.50    # back of sofa (facing north)
        COFF_X           = 0.0
        COFF_Y           = -1.50
        COFF_W_DIM       = 1.20
        COFF_D_DIM       = 0.60
        COFF_H_DIM       = 0.40
        ARM_W_X          = -0.70    # closer to center (was -1.80)
        ARM_E_X          = +0.70    # closer to center (was +1.80)
        ARM_Y            = -0.50    # closer to coffee table (was -1.00)

        # Door (east wall, south of window — keeps the south-wall
        # entry path from cutting through the now-tighter sitting
        # area; visitor enters from east and walks NW to desk,
        # naturally clearing the armchair group)
        DOOR_Y           = -3.00
        DOOR_W           = 1.00
        DOOR_H           = 2.20

        # Window (east wall, floor-to-ceiling section)
        WIN_Y_S          = -2.00
        WIN_Y_N          = +2.00
        WIN_SILL_Z       = 0.30
        WIN_HEAD_Z       = 2.80

        # === MATERIALS ===
        MAT_FLOOR        = "WOOD_DARK"
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_TRIM         = "STEEL_GREY_DARK"
        MAT_DOOR         = "WOOD_DARK"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"
        MAT_DESK         = "WOOD_DARK"
        MAT_ECHAIR       = "WOOD_DARK"
        MAT_ECHAIR_SEAT  = "FABRIC_NEUTRAL"
        MAT_VCHAIR_F     = "WOOD_DARK"
        MAT_VCHAIR_S     = "FABRIC_NEUTRAL"
        MAT_FURNITURE    = "WOOD_DARK"    # for sofa, armchairs, table
        MAT_GLASS        = "GLASS_CLEAR"
        MAT_SKY          = "EMISSIVE_DAYLIGHT_SKY"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL (solid) ===
        _wall_box("wall_S",
                  (W, WALL_T, H),
                  (0, WALL_S - WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))

        # === NORTH WALL (solid; credenza against) ===
        _wall_box("wall_N",
                  (W, WALL_T, H),
                  (0, WALL_N + WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))

        # === WEST WALL (solid; drinks cabinet against) ===
        _wall_box("wall_W",
                  (WALL_T, D, H),
                  (WALL_W - WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))

        # === EAST WALL (with floor-to-ceiling window AND door) ===
        # The east wall has TWO openings: a large floor-to-ceiling
        # glass window (y range [WIN_Y_S, WIN_Y_N]) and a door south
        # of the window (y range [DOOR_Y - DOOR_W/2, DOOR_Y + DOOR_W/2]).
        # Wall sections are constructed around both openings.
        DOOR_Y_S = DOOR_Y - DOOR_W / 2
        DOOR_Y_N = DOOR_Y + DOOR_W / 2
        # North of window
        n_seg_d = WALL_N - WIN_Y_N
        if n_seg_d > 0.001:
            _wall_box("wall_E_N",
                      (WALL_T, n_seg_d, H),
                      (WALL_E + WALL_T / 2,
                       (WIN_Y_N + WALL_N) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="east", wall_normal=(-1, 0, 0))
        # Between window and door (small section)
        between_d = WIN_Y_S - DOOR_Y_N
        if between_d > 0.001:
            _wall_box("wall_E_between",
                      (WALL_T, between_d, H),
                      (WALL_E + WALL_T / 2,
                       (DOOR_Y_N + WIN_Y_S) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="east", wall_normal=(-1, 0, 0))
        # South of door
        south_seg_d = DOOR_Y_S - WALL_S
        if south_seg_d > 0.001:
            _wall_box("wall_E_S",
                      (WALL_T, south_seg_d, H),
                      (WALL_E + WALL_T / 2,
                       (WALL_S + DOOR_Y_S) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="east", wall_normal=(-1, 0, 0))
        # Above door (lintel)
        e_door_lintel_h = H - DOOR_H
        _wall_box("wall_E_door_lintel",
                  (WALL_T, DOOR_W, e_door_lintel_h),
                  (WALL_E + WALL_T / 2, DOOR_Y,
                   DOOR_H + e_door_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))
        # Below window (sill area)
        _wall_box("wall_E_below_win",
                  (WALL_T, WIN_Y_N - WIN_Y_S, WIN_SILL_Z),
                  (WALL_E + WALL_T / 2,
                   (WIN_Y_S + WIN_Y_N) / 2, WIN_SILL_Z / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))
        # Above window (header)
        e_above_h = H - WIN_HEAD_Z
        _wall_box("wall_E_above_win",
                  (WALL_T, WIN_Y_N - WIN_Y_S, e_above_h),
                  (WALL_E + WALL_T / 2,
                   (WIN_Y_S + WIN_Y_N) / 2,
                   WIN_HEAD_Z + e_above_h / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))
        # Glass panel (in window opening)
        glass_y_center = (WIN_Y_S + WIN_Y_N) / 2
        glass_y_dim = WIN_Y_N - WIN_Y_S
        glass_z_center = (WIN_SILL_Z + WIN_HEAD_Z) / 2
        glass_z_dim = WIN_HEAD_Z - WIN_SILL_Z
        box("win_E_glass",
            (0.02, glass_y_dim, glass_z_dim),
            (WALL_E + 0.01, glass_y_center, glass_z_center),
            material=MAT_GLASS)
        # Daylight / city skyline backdrop beyond window
        backdrop_x = WALL_E + WALL_T + 0.6
        box("win_E_skyline_backdrop",
            (0.02, glass_y_dim + 0.4, glass_z_dim + 0.4),
            (backdrop_x, glass_y_center, glass_z_center),
            material=MAT_SKY)
        # Window frame trim (thin metal frame around opening)
        frame_t = 0.04
        # Top frame
        box("win_E_frame_top",
            (frame_t, glass_y_dim, frame_t),
            (WALL_E - frame_t / 2, glass_y_center,
             WIN_HEAD_Z - frame_t / 2),
            material=MAT_TRIM)
        # Bottom frame
        box("win_E_frame_bot",
            (frame_t, glass_y_dim, frame_t),
            (WALL_E - frame_t / 2, glass_y_center,
             WIN_SILL_Z + frame_t / 2),
            material=MAT_TRIM)

        # === DOOR (closed, east wall, faces west into room) ===
        _interior_door_closed(
            "exec_door",
            location=(WALL_E, DOOR_Y, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=270,    # door opens into room from east wall
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='L',
        )


        # === EXECUTIVE DESK (slim slab + 2 end panels) ===
        # Top
        box("exec_desk_top",
            (DESK_W_DIM + 0.06, DESK_D_DIM + 0.06, DESK_TOP_T),
            (DESK_X, DESK_Y, DESK_H_DIM - DESK_TOP_T / 2),
            material=MAT_DESK)
        # End panels (legs at W and E)
        leg_h = DESK_H_DIM - DESK_TOP_T
        for tag, lx_off in [('legW', -DESK_W_DIM / 2 + LEG_T / 2),
                            ('legE', +DESK_W_DIM / 2 - LEG_T / 2)]:
            box(f"exec_desk_{tag}",
                (LEG_T, DESK_D_DIM, leg_h),
                (DESK_X + lx_off, DESK_Y, leg_h / 2),
                material=MAT_DESK)
        # Front modesty panel (on south face — covers the kneeholes
        # from the visitor side)
        box("exec_desk_modesty",
            (DESK_W_DIM - 0.20, 0.04, leg_h - 0.20),
            (DESK_X, DESK_Y - DESK_D_DIM / 2 + 0.10,
             (leg_h - 0.20) / 2 + 0.10),
            material=MAT_DESK)

        # === EXECUTIVE CHAIR (high-back behind desk) ===
        # Seat
        box("exec_chair_seat",
            (ECHAIR_W, ECHAIR_D, ECHAIR_SEAT_T),
            (ECHAIR_X, ECHAIR_Y,
             ECHAIR_SEAT_TOP_Z - ECHAIR_SEAT_T / 2),
            material=MAT_ECHAIR_SEAT)
        # Backrest (high back, north of seat — exec faces south)
        back_y_center = ECHAIR_Y + ECHAIR_D / 2 + 0.03
        box("exec_chair_back",
            (ECHAIR_W, 0.06, ECHAIR_BACK_H),
            (ECHAIR_X, back_y_center,
             ECHAIR_SEAT_TOP_Z + ECHAIR_BACK_H / 2),
            material=MAT_ECHAIR)
        # Backrest top frame
        box("exec_chair_back_frame",
            (ECHAIR_W + 0.04, 0.08, 0.08),
            (ECHAIR_X, back_y_center,
             ECHAIR_SEAT_TOP_Z + ECHAIR_BACK_H + 0.04),
            material=MAT_ECHAIR)
        # Pedestal
        cylinder("exec_chair_pedestal",
                 0.05, 0.40,
                 (ECHAIR_X, ECHAIR_Y, 0.20),
                 segments=12,
                 material=MAT_TRIM)
        # Base
        cylinder("exec_chair_base",
                 0.32, 0.04,
                 (ECHAIR_X, ECHAIR_Y, 0.02),
                 segments=16,
                 material=MAT_TRIM)

        # === VISITOR CHAIRS (2 across desk, facing north) ===
        for tag, vx in [('W', VCHAIR_W_X), ('E', VCHAIR_E_X)]:
            _dining_chair(
                f"visitor_chair_{tag}",
                seat_center_xy=(vx, VCHAIR_Y),
                facing_deg=0,    # facing north toward desk
                mat_frame=MAT_VCHAIR_F,
                mat_seat=MAT_VCHAIR_S,
            )

        # === CREDENZA (north wall, behind chair) ===
        # Body
        box("credenza_body",
            (CRED_W_DIM, CRED_D_DIM, CRED_H_DIM),
            (CRED_X, CRED_Y, CRED_H_DIM / 2),
            material=MAT_DESK)
        # Top slab (slight overhang on south face)
        box("credenza_top",
            (CRED_W_DIM + 0.04, CRED_D_DIM + 0.04, 0.04),
            (CRED_X, CRED_Y, CRED_H_DIM + 0.02),
            material=MAT_DESK)

        # === DRINKS CABINET (west wall, mid) ===
        # Body
        box("bar_body",
            (BAR_D_DIM, BAR_W_DIM, BAR_H_DIM),
            (BAR_X, BAR_Y, BAR_H_DIM / 2),
            material=MAT_DESK)
        # Top slab
        box("bar_top",
            (BAR_D_DIM + 0.04, BAR_W_DIM + 0.04, 0.04),
            (BAR_X, BAR_Y, BAR_H_DIM + 0.02),
            material=MAT_DESK)
        # 3 bottles on top (varying heights, NB2 paints labels/colors)
        for i, (b_y_off, b_h) in enumerate([
            (-0.30, 0.30),    # tall bottle
            ( 0.00, 0.25),    # medium bottle
            (+0.28, 0.32),    # tall bottle
        ]):
            cylinder(f"bar_bottle_{i}",
                     0.04, b_h,
                     (BAR_X, BAR_Y + b_y_off,
                      BAR_H_DIM + 0.04 + b_h / 2),
                     segments=12,
                     material=MAT_DESK)

        # === SITTING AREA ===
        # Sofa (3-seat, facing north — pivot at back center)
        _sofa_3seat(
            "exec_sofa",
            pivot_xy=(SOFA_X, SOFA_PIVOT_Y),
            facing_deg=0,
            material=MAT_FURNITURE,
        )
        # Coffee table (rectangular, between sofa and armchairs)
        _coffee_table_rect(
            "coffee_table",
            location=(COFF_X, COFF_Y, 0),
            size_xy=(COFF_W_DIM, COFF_D_DIM),
            height=COFF_H_DIM,
            material=MAT_FURNITURE,
        )
        # 2 armchairs facing south (toward sofa across coffee table)
        for tag, ax in [('W', ARM_W_X), ('E', ARM_E_X)]:
            _armchair(
                f"armchair_{tag}",
                pivot_xy=(ax, ARM_Y),
                facing_deg=180,    # facing south
                material=MAT_FURNITURE,
            )

        # === LIGHTING ===
        # 2 ceiling fluorescents (soft for exec office)
        for i, (fx, fy) in enumerate([
            (0, +2.50),    # over desk
            (0, -2.00),    # over sitting area
        ]):
            _ceiling_fluorescent(
                f"fluor_{i}",
                location_xy=(fx, fy),
                ceiling_z=H,
                size_xy=(1.20, 0.30),
                light_energy=250,
            )
        # Daylight shaft from east window (large window = strong
        # daylight)
        spot_light(
            "win_E_shaft",
            energy=500,
            color=(1.0, 0.95, 0.85),
            location=(WALL_E + 1.5, 0, 1.8),
            target_location=(0, 0, 0.8),
            cone_deg=70.0, blend=0.5,
        )

        # === ACTION ZONES ===

        # exec_at_desk_zone — exec in chair behind desk
        action_zone(
            ac, "exec_at_desk_zone",
            (ECHAIR_X, ECHAIR_Y, ECHAIR_SEAT_TOP_Z),
            facing_deg=180,
            archetype_tags=[
                "single_seated", "executive_position",
                "behind_desk", "in_executive_chair",
                "closing_deal", "signing_document",
                "phone_to_ear", "leaning_back_in_chair",
                "the_authority_in_corner_office",
            ],
            valid_yaw_arc=[120, 240],
            footprint_radius=0.5,
        )

        # visitor_chair_W_zone
        action_zone(
            ac, "visitor_chair_W_zone",
            (VCHAIR_W_X, VCHAIR_Y, 0.45),
            facing_deg=0,
            archetype_tags=[
                "single_seated", "summoned_employee",
                "across_desk_from_executive", "in_visitor_chair",
                "anxious_employee", "stoic_business_partner",
                "negotiating_position",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # visitor_chair_E_zone
        action_zone(
            ac, "visitor_chair_E_zone",
            (VCHAIR_E_X, VCHAIR_Y, 0.45),
            facing_deg=0,
            archetype_tags=[
                "single_seated", "summoned_employee",
                "across_desk_from_executive", "in_visitor_chair",
                "second_party_in_negotiation",
                "co_attorney", "second_business_partner",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # sofa_zone — on sofa, informal meeting position
        action_zone(
            ac, "sofa_zone",
            (SOFA_X, SOFA_PIVOT_Y + 0.475, 0.45),
            facing_deg=0,    # facing north
            archetype_tags=[
                "single_seated", "on_sofa",
                "informal_meeting", "leaning_forward_in_conversation",
                "drink_in_hand_seated", "the_deal_talk_position",
                "casual_business_meeting",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # armchair_W_zone — west armchair
        action_zone(
            ac, "armchair_W_zone",
            (ARM_W_X, ARM_Y, 0.45),
            facing_deg=180,    # facing south toward sofa
            archetype_tags=[
                "single_seated", "in_armchair",
                "casual_meeting_position", "leaning_back_armchair",
                "the_corner_office_armchair",
                "executive_at_informal_meeting",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # door_zone — at east-wall door (south of window)
        action_zone(
            ac, "door_zone",
            (WALL_E - 0.50, DOOR_Y, 0),
            facing_deg=270,    # facing west, into room from east-wall door
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "entering_executive_office",
                "leaving_executive_office",
                "the_long_walk_to_the_desk",
                "summoned_arrival",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # window_zone — at east window, looking out
        action_zone(
            ac, "window_zone",
            (+2.80, 0, 0),
            facing_deg=90,    # facing east, looking out
            archetype_tags=[
                "single_close", "at_window",
                "looking_at_city", "contemplating",
                "decision_weighing", "back_to_room",
                "master_of_the_universe", "the_view_from_above",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # drinks_cabinet_zone — at drinks cabinet
        action_zone(
            ac, "drinks_cabinet_zone",
            (BAR_X + 0.50, BAR_Y, 0),
            facing_deg=270,    # facing west toward cabinet
            archetype_tags=[
                "single_close", "at_drinks_cabinet",
                "pouring_drink", "lifting_decanter",
                "the_celebration_drink", "the_late_night_drink",
                "let_me_pour_you_one", "two_glasses_in_hand",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # standing_at_desk_zone — visitor standing in front of desk
        action_zone(
            ac, "standing_at_desk_zone",
            (DESK_X, DESK_Y - DESK_D_DIM / 2 - 0.30, 0),
            facing_deg=0,
            archetype_tags=[
                "single_close", "in_front_of_desk",
                "standing_before_executive",
                "the_confrontational_position",
                "Im_not_standing_for_this",
                "delivering_resignation_in_person",
                "demanding_an_answer",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.30,
        )

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("desk_top_C", (DESK_X, DESK_Y, DESK_H_DIM))
        ac.snap("desk_top_W", (DESK_X - 0.70, DESK_Y, DESK_H_DIM))
        ac.snap("desk_top_E", (DESK_X + 0.70, DESK_Y, DESK_H_DIM))
        ac.snap("exec_chair_seat",
                (ECHAIR_X, ECHAIR_Y, ECHAIR_SEAT_TOP_Z))
        ac.snap("visitor_W_seat", (VCHAIR_W_X, VCHAIR_Y, 0.45))
        ac.snap("visitor_E_seat", (VCHAIR_E_X, VCHAIR_Y, 0.45))
        ac.snap("credenza_top_C",
                (CRED_X, CRED_Y, CRED_H_DIM + 0.04))
        ac.snap("bar_top_C",
                (BAR_X, BAR_Y, BAR_H_DIM + 0.04))
        ac.snap("sofa_seat_C",
                (SOFA_X, SOFA_PIVOT_Y + 0.475, 0.45))
        ac.snap("coffee_table_top",
                (COFF_X, COFF_Y, COFF_H_DIM))
        ac.snap("armchair_W_seat", (ARM_W_X, ARM_Y, 0.45))
        ac.snap("armchair_E_seat", (ARM_E_X, ARM_Y, 0.45))
        ac.snap("window_sill_C", (WALL_E - 0.04, 0, WIN_SILL_Z))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -2.50, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 8.00 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -2.50, 1.5))
        ac.snap("anchor_target_wall_north", (0, 4.00, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 2.50, 1.5))
        ac.snap("anchor_target_wall_south", (0, -4.00, 1.5))

        ac.snap("anchor_cam_wall_east", (-2.00, 0, 1.5))
        ac.snap("anchor_target_wall_east", (3.50, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (2.00, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-3.50, 0, 1.5))
