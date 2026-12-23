"""
standing_sets/police_captain_office.py
======================================
Standing set builder for police_captain_office.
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


@register_set("police_captain_office")
def build_police_captain_office():
    """Police captain's office (standalone) — 4.5m × 5.0m × 2.7m,
    long axis north-south. The canonical "you're off the case"
    set: distinct from the captain's office embedded in the bullpen
    NE corner — this version has full walls (not glass partitions),
    a window with city view (not interior glass to the bullpen),
    and richer dressing for scenes where the captain's office is
    the focus.

    Layout (origin at floor center, long axis north-south):
      - Door on south wall at x=-1.5 — visitor enters and faces
        the captain across the room (the iconic "summons to the
        captain's office" entry composition)
      - Captain's desk at the north end, large executive desk
        (1.80 × 0.85m) facing south toward the visitor
      - Captain's executive chair behind the desk
      - 2 visitor chairs in front of the desk, facing north
      - Window on north wall behind the captain — daylight backdrop
        (city view), enables silhouette compositions and the
        "captain rising from chair against the city" beat
      - Bookshelves on east wall (2 units, NB2 paints law books,
        case files, awards)
      - Filing cabinets on west wall (2 units)
      - Floor: WOOD_DARK (executive feel; departs from the
        institutional LINOLEUM_PALE of the hospital corridor and
        the WALL_PAINT_INSTITUTIONAL_GREEN of the interrogation room)
      - 2 ceiling recessed cans (warm executive lighting, NOT
        fluorescent troffers like the bullpen) + desk lamp + window
        daylight shaft
      - Computer monitor + desk lamp on the desk surface

    Action zones (7) — the cinematic vocabulary of captain's-office
    scenes:
      captain_at_desk_zone        — captain seated, the dressing-down
                                    posture, on-the-phone-with-mayor
      captain_standing_zone       — captain behind desk, leaning over
                                    or rising; faces both south
                                    (toward visitor) and north
                                    (toward window)
      visitor_chair_W_zone        — detective seated, getting reamed
      visitor_chair_E_zone        — detective seated (or partner)
      before_desk_standing_zone   — "I won't sit down" defiance pose,
                                    eye-level with seated captain
      at_window_zone              — captain or detective at window,
                                    looking out at the city (the
                                    contemplation beat, "the night
                                    we lost three officers")
      door_threshold_zone         — at door, entering or leaving;
                                    the dramatic exit ("we're done
                                    here") position

    Iconic shots this set is built for:
      - Dressing-down two-shot: camera south of desk looking north,
        captain seated mid-frame, detective(s) in foreground in
        visitor chairs (back of head visible), captain in focus
      - Silhouette at window: captain backlit by daylight, visible
        from south side of room
      - Wide establishing: from door looking in, captain at desk,
        full scope of office visible
      - Phone call with mayor: tight on captain at desk, hand
        gripping receiver, free hand on temple
    """
    with AssetCollection("police_captain_office") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 4.5
        D = 5.0
        H = 2.7
        WALL_T = 0.10
        WALL_S = -D / 2     # -2.5
        WALL_N = +D / 2     # +2.5
        WALL_E = +W / 2     # +2.25
        WALL_W = -W / 2     # -2.25

        # Door (south wall)
        DOOR_X = -1.0
        DOOR_W = 0.85
        DOOR_H = 2.10

        # Window (north wall, behind captain — city view)
        WIN_W = 1.5
        WIN_X = 0.0
        WIN_SILL = 0.90
        WIN_HEAD = 2.30

        # Captain's desk
        DESK_W   = 1.80
        DESK_D   = 0.85
        DESK_H   = 0.75
        DESK_TOP_T = 0.04
        DESK_X   = 0.0
        DESK_Y   = +1.10      # north of center, leaving generous space behind for chair

        # Captain's chair (office chair, behind desk)
        CAPT_CHAIR_X = 0.0
        CAPT_CHAIR_Y = DESK_Y + DESK_D / 2 + 0.05 + 0.25    # +2.025

        # Visitor chairs (south of desk, facing north toward captain)
        VISITOR_CHAIR_W_X = -0.50
        VISITOR_CHAIR_E_X = +0.50
        DINING_R = 0.225
        VISITOR_CHAIR_Y = (DESK_Y - DESK_D / 2) - 0.08 - DINING_R
        # = 0.875 - 0.08 - 0.225 = 0.570

        # === MATERIALS ===
        MAT_FLOOR        = "WOOD_DARK"
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_TRIM         = "WOOD_DARK"
        MAT_DOOR         = "WOOD_DARK"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"
        MAT_DESK         = "WOOD_DARK"
        MAT_DESK_TOP     = "WOOD_DARK"
        MAT_CAPT_CHAIR_FRAME = "PLASTIC_BLACK"
        MAT_CAPT_CHAIR_SEAT  = "PLASTIC_BLACK"    # executive black leather feel
        MAT_VISITOR_CHAIR_FRAME = "WOOD_MEDIUM"
        MAT_VISITOR_CHAIR_SEAT  = "FABRIC_NEUTRAL"
        MAT_BOOKSHELF_FRAME = "WOOD_DARK"
        MAT_BOOKS        = "WOOD_MEDIUM"          # blocks of books, NB2 paints spines
        MAT_FILE_CAB     = "STEEL_GREY_DARK"
        MAT_LAMP_BASE    = "STEEL_GREY_DARK"
        MAT_LAMP_SHADE   = "EMISSIVE_WARM_PRACTICAL"
        MAT_MONITOR_BODY = "PLASTIC_BLACK"
        MAT_MONITOR_SCREEN = "EMISSIVE_SCREEN"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL (with door) ===
        d_half = DOOR_W / 2
        for side, (x0, x1) in [
            ('W', (WALL_W, DOOR_X - d_half)),
            ('E', (DOOR_X + d_half, WALL_E)),
        ]:
            seg_w = x1 - x0
            if seg_w <= 0.001: continue
            _wall_box(f"wall_S_{side}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_S - WALL_T / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="south", wall_normal=(0, +1, 0))
        # Lintel above door
        s_lintel_h = H - DOOR_H
        _wall_box("wall_S_lintel",
                  (DOOR_W, WALL_T, s_lintel_h),
                  (DOOR_X, WALL_S - WALL_T / 2,
                   DOOR_H + s_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))

        # === NORTH WALL (with window) ===
        wh = WIN_W / 2
        for side, (x0, x1) in [
            ('W', (WALL_W, WIN_X - wh)),
            ('E', (WIN_X + wh, WALL_E)),
        ]:
            seg_w = x1 - x0
            if seg_w <= 0.001: continue
            _wall_box(f"wall_N_{side}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_N + WALL_T / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="north", wall_normal=(0, -1, 0))
        # Below window (sill)
        _wall_box("wall_N_below_win",
                  (WIN_W, WALL_T, WIN_SILL),
                  (WIN_X, WALL_N + WALL_T / 2, WIN_SILL / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))
        # Above window
        n_above_h = H - WIN_HEAD
        _wall_box("wall_N_above_win",
                  (WIN_W, WALL_T, n_above_h),
                  (WIN_X, WALL_N + WALL_T / 2, WIN_HEAD + n_above_h / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))
        # Daylight backdrop beyond window
        backdrop_y = WALL_N + WALL_T + 0.5
        box("win_N_backdrop",
            (WIN_W + 0.4, 0.02, WIN_HEAD - WIN_SILL + 0.4),
            (WIN_X, backdrop_y, (WIN_SILL + WIN_HEAD) / 2),
            material="EMISSIVE_DAYLIGHT_SKY")
        # Window trim
        box("win_N_sill",
            (WIN_W + 0.10, 0.08, 0.04),
            (WIN_X, WALL_N - 0.04, WIN_SILL - 0.02),
            material=MAT_TRIM)
        box("win_N_trim_top",
            (WIN_W + 0.06, 0.04, 0.03),
            (WIN_X, WALL_N - 0.02, WIN_HEAD + 0.015),
            material=MAT_TRIM)

        # === EAST WALL (solid) ===
        _wall_box("wall_E", (WALL_T, D, H),
                  (WALL_E + WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))

        # === WEST WALL (solid) ===
        _wall_box("wall_W", (WALL_T, D, H),
                  (WALL_W - WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))

        # === DOOR (closed, south wall) ===
        _interior_door_closed(
            "office_door",
            location=(DOOR_X, WALL_S, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=0,    # faces north, into the room
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === CAPTAIN'S DESK ===
        # Desk top (with slight overhang on all sides)
        box("desk_top",
            (DESK_W + 0.04, DESK_D + 0.04, DESK_TOP_T),
            (DESK_X, DESK_Y, DESK_H - DESK_TOP_T / 2),
            material=MAT_DESK_TOP)
        # Desk body (the cabinetry below the top — modeled as a solid
        # block with a kneehole cutout on the south face for legs)
        # For simplicity, model as 3 boxes: left pedestal, right pedestal,
        # and a thin modesty panel on the north side
        ped_w = 0.40
        kneehole_w = DESK_W - 2 * ped_w
        ped_h = DESK_H - DESK_TOP_T
        # Left pedestal (drawers)
        box("desk_ped_L",
            (ped_w, DESK_D, ped_h),
            (DESK_X - DESK_W / 2 + ped_w / 2, DESK_Y, ped_h / 2),
            material=MAT_DESK)
        # Right pedestal
        box("desk_ped_R",
            (ped_w, DESK_D, ped_h),
            (DESK_X + DESK_W / 2 - ped_w / 2, DESK_Y, ped_h / 2),
            material=MAT_DESK)
        # Modesty panel on north face (back of desk, between pedestals)
        modesty_t = 0.03
        box("desk_modesty",
            (kneehole_w, modesty_t, ped_h - 0.05),
            (DESK_X, DESK_Y + DESK_D / 2 - modesty_t / 2,
             (ped_h - 0.05) / 2 + 0.025),
            material=MAT_DESK)

        # === CAPTAIN'S EXECUTIVE CHAIR (office chair, behind desk) ===
        _office_chair(
            "capt_chair",
            seat_center_xy=(CAPT_CHAIR_X, CAPT_CHAIR_Y),
            facing_deg=180,    # faces south toward the visitors / door
            mat_frame=MAT_CAPT_CHAIR_FRAME,
            mat_seat=MAT_CAPT_CHAIR_SEAT,
        )

        # === 2 VISITOR CHAIRS (south of desk, facing north) ===
        for tag, vx in [('W', VISITOR_CHAIR_W_X), ('E', VISITOR_CHAIR_E_X)]:
            _dining_chair(
                f"visitor_chair_{tag}",
                seat_center_xy=(vx, VISITOR_CHAIR_Y),
                facing_deg=0,    # faces north toward captain
                mat_frame=MAT_VISITOR_CHAIR_FRAME,
                mat_seat=MAT_VISITOR_CHAIR_SEAT,
            )

        # === COMPUTER MONITOR ON DESK ===
        # Positioned slightly off-center on the desk (typical for a
        # captain — they don't put the monitor in the middle of the
        # desk; it's typically pushed to one side leaving working
        # surface clear)
        mon_w, mon_t, mon_h = 0.42, 0.05, 0.32
        mon_x = DESK_X - 0.45    # west side of desk
        mon_y = DESK_Y + 0.10    # toward captain's side (north)
        mon_z = DESK_H + mon_h / 2
        box("monitor_body",
            (mon_w, mon_t, mon_h),
            (mon_x, mon_y, mon_z),
            material=MAT_MONITOR_BODY)
        # Screen on south face (visible to captain seated north of monitor)
        box("monitor_screen",
            (mon_w * 0.9, 0.01, mon_h * 0.85),
            (mon_x, mon_y - mon_t / 2 - 0.005, mon_z),
            material=MAT_MONITOR_SCREEN)
        # Monitor stand
        stand_h = 0.08
        box("monitor_stand",
            (0.18, 0.18, stand_h),
            (mon_x, mon_y, DESK_H + stand_h / 2),
            material=MAT_MONITOR_BODY)

        # === DESK LAMP (warm practical) ===
        lamp_x = DESK_X + 0.65    # east side of desk (opposite monitor)
        lamp_y = DESK_Y + 0.20
        _table_lamp(
            "desk_lamp",
            location=(lamp_x, lamp_y, DESK_H),
            base_mat=MAT_LAMP_BASE,
            shade_mat=MAT_LAMP_SHADE,
            base_height=0.25,
            shade_height=0.15,
            shade_radius_top=0.13,
        )

        # === BOOKSHELVES ON EAST WALL (2 units) ===
        bs_depth = 0.40
        bs_x = WALL_E - bs_depth / 2     # 2.05; bookshelf back against E wall
        bs_height = 1.80
        # Bookshelf S (south unit)
        _bookshelf(
            "bookshelf_S",
            location_xy=(bs_x, -1.20),
            facing_deg=270,    # books face west (into room)
            mat_frame=MAT_BOOKSHELF_FRAME,
            mat_books=MAT_BOOKS,
            width=1.20, depth=bs_depth, height=bs_height,
            n_shelves=4,
        )
        # Bookshelf N (north unit)
        _bookshelf(
            "bookshelf_N",
            location_xy=(bs_x, +0.10),
            facing_deg=270,
            mat_frame=MAT_BOOKSHELF_FRAME,
            mat_books=MAT_BOOKS,
            width=1.20, depth=bs_depth, height=bs_height,
            n_shelves=4,
        )

        # === FILING CABINETS ON WEST WALL (2 units) ===
        cab_x = WALL_W + 0.25    # against west wall
        for i, cy in enumerate([-1.30, -0.55]):
            _filing_cabinet(
                f"file_cab_{i}",
                location_xy=(cab_x, cy),
                facing_deg=90,    # drawers face east into room
                mat_body=MAT_FILE_CAB,
                mat_handle=MAT_HANDLE,
            )

        # === LIGHTING ===
        # 2 recessed cans (executive lighting, warm — not the harsh
        # fluorescent troffers of the bullpen)
        for tag, cx, cy in [
            ('S', 0.0, -0.80),
            ('N', 0.0, +1.30),
        ]:
            _recessed_can(
                f"can_{tag}",
                location_xy=(cx, cy),
                ceiling_z=H,
                light_energy=180,
                light_color=(1.0, 0.92, 0.78),
            )
        # Daylight shaft from north window casting south into the room
        spot_light(
            "win_N_shaft",
            energy=450,
            color=(1.0, 0.95, 0.85),
            location=(WIN_X, WALL_N + 1.5, 1.8),
            target_location=(0, 0, 0.8),
            cone_deg=55.0, blend=0.5,
        )

        # === ACTION ZONES ===

        # captain_at_desk_zone — seated at executive chair
        action_zone(
            ac, "captain_at_desk_zone",
            (CAPT_CHAIR_X, CAPT_CHAIR_Y, 0.45),
            facing_deg=180,    # faces south, toward visitors
            archetype_tags=[
                "single_seated", "at_desk", "captain_position",
                "phone_call_seated", "dressing_down_seated",
                "reviewing_files", "looking_at_monitor",
                "head_in_hands", "leaning_back_authoritative",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # captain_standing_zone — behind desk, standing; covers both
        # leaning-on-desk (facing south) and at-window-from-desk (facing
        # north) poses. Cinematic semantic: "chair pushed back" — the
        # zone occupies the space the chair sits in at default position;
        # scripts using this zone should reposition the chair to clear
        # the standing space, or accept the chair-overlap as the "captain
        # has rolled the chair back" beat.
        action_zone(
            ac, "captain_standing_zone",
            (DESK_X, DESK_Y + DESK_D / 2 + 0.10, 0),
            facing_deg=180,    # default faces south; yaw_arc allows N
            archetype_tags=[
                "single_standing", "behind_desk", "captain_position",
                "leaning_on_desk", "rising_from_chair",
                "pacing_behind_desk", "hands_on_desk_confrontation",
                "chair_pushed_back",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # visitor_chair_W_zone — west visitor chair, facing north
        action_zone(
            ac, "visitor_chair_W_zone",
            (VISITOR_CHAIR_W_X, VISITOR_CHAIR_Y, 0.45),
            facing_deg=0,
            archetype_tags=[
                "single_seated", "visitor_chair", "facing_authority",
                "getting_reamed_out", "defending_decision",
                "two_shot_with_partner", "delivering_bad_news_seated",
                "receiving_orders",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # visitor_chair_E_zone — east visitor chair, facing north
        action_zone(
            ac, "visitor_chair_E_zone",
            (VISITOR_CHAIR_E_X, VISITOR_CHAIR_Y, 0.45),
            facing_deg=0,
            archetype_tags=[
                "single_seated", "visitor_chair", "facing_authority",
                "getting_reamed_out", "partner_seated",
                "two_shot_with_partner",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # before_desk_standing_zone — south of desk, standing; the
        # "I won't sit down" defiance pose
        action_zone(
            ac, "before_desk_standing_zone",
            (DESK_X, VISITOR_CHAIR_Y + 0.20, 0),
            facing_deg=0,    # facing north, toward captain
            archetype_tags=[
                "single_standing", "before_desk", "facing_authority",
                "refusing_to_sit", "defiance_pose",
                "presenting_evidence", "delivering_news_standing",
                "two_shot_standoff",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # at_window_zone — at the east side of the window, looking out
        # at the city. The captain has walked AROUND the chair to reach
        # the window (chair stays in place; captain steps to the side).
        # Position east of chair (x=+0.65) avoids chair footprint while
        # remaining within window x range (-0.75 to +0.75)
        action_zone(
            ac, "at_window_zone",
            (+0.65, WALL_N - 0.20, 0),
            facing_deg=0,    # faces north, toward window
            archetype_tags=[
                "single_standing", "at_window", "looking_out",
                "contemplation_pose", "brooding", "silhouette",
                "back_to_camera", "considering_decision",
                "captain_alone_at_night",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.3,
        )

        # door_threshold_zone — at door, entering or leaving
        action_zone(
            ac, "door_threshold_zone",
            (DOOR_X, WALL_S + 0.50, 0),
            facing_deg=0,    # facing north, into the room
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "entering_office", "leaving_office",
                "summoned_to_captain", "dramatic_exit",
                "we_are_done_here_exit",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("desk_top_C", (DESK_X, DESK_Y, DESK_H))
        ac.snap("desk_top_W", (DESK_X - 0.50, DESK_Y, DESK_H))
        ac.snap("desk_top_E", (DESK_X + 0.50, DESK_Y, DESK_H))
        ac.snap("desk_top_visitor_edge", (DESK_X, DESK_Y - DESK_D / 2, DESK_H))
        ac.snap("monitor_screen_pos",
                (mon_x, mon_y - mon_t / 2, mon_z))
        ac.snap("bookshelf_S_top", (bs_x, -1.20, bs_height))
        ac.snap("bookshelf_N_top", (bs_x, +0.10, bs_height))
        ac.snap("visitor_chair_W_seat",
                (VISITOR_CHAIR_W_X, VISITOR_CHAIR_Y, 0.45))
        ac.snap("visitor_chair_E_seat",
                (VISITOR_CHAIR_E_X, VISITOR_CHAIR_Y, 0.45))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -1.00, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 5.00 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -1.00, 1.5))
        ac.snap("anchor_target_wall_north", (0, 2.50, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 1.00, 1.5))
        ac.snap("anchor_target_wall_south", (0, -2.50, 1.5))

        ac.snap("anchor_cam_wall_east", (-0.75, 0, 1.5))
        ac.snap("anchor_target_wall_east", (2.25, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (0.75, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-2.25, 0, 1.5))
