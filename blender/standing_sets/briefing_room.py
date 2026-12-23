"""
standing_sets/briefing_room.py
==============================
Standing set builder for briefing_room.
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


@register_set("briefing_room")
def build_briefing_room():
    """Briefing room — 7.0m × 9.0m × 3.0m. Conference / team-meeting
    set with a long rectangular table running N-S, 8 office chairs
    arranged 4-per-side along the long edges, podium at the north
    head of the table, and a 2.5m × 1.5m projector screen mounted
    on the north wall behind the podium. Door on south wall offset
    east so attendees can enter and walk along the side of the
    table to take a seat without being blocked by the table itself.

    Cinematic vocabulary:
      - The mission briefing — military, FBI, police, intelligence
        team gathered around the table while the lead points at
        the projector screen ("here's what we know about him")
      - The corporate strategy session — boardroom planning, the
        CEO at the head, the team listening intently
      - The detective's case-board presentation — suspect photos
        and theories projected, the timeline laid out
      - The "we have a leak" intelligence beat — quiet tension as
        someone realizes who in the room is the mole
      - The pre-mission tactical briefing — maps, target photos,
        roles assigned, "everyone clear?"
      - The post-disaster debrief — the long table, exhausted
        team, the after-action analysis
      - The "play the footage" projector reveal — lights dim
        (NB2 paints), screen illuminates with revelation
      - The arrival-late-to-meeting beat — door cracks open at
        south, attendee slips into a back seat
      - The pivotal meeting — decision being made around the
        table, all heads turn toward the deciding character
      - The interrogation briefing — coordinating who plays good
        cop / bad cop before going in

    Distinguished from existing sets:
      - vs courtroom_main: NOT a formal trial setting — this is
        STRATEGIC PLANNING. No judge's bench, no jury box,
        no witness stand. Single long table + presenter at head,
        no public gallery.
      - vs office_open_floor: NOT working desks — single LONG
        TABLE for collective meetings; cubicle row vs single
        long planning surface.
      - vs executive_office: COMMUNAL meeting space (one
        presenter + 8 attendees), not single executive's
        domain. No personal desk.
      - vs judges_chambers: not personal study, group
        coordination set. Multiple chairs around table, not
        single desk + visitor chair.
      - vs office_break_room: formal/strategic, not casual.
        Long table + projector vs round small table + coffee.
      - First set with: PROJECTOR SCREEN as a prominent wall
        feature, PODIUM at one end of a table for a presenter,
        8-CHAIR LONG CONFERENCE TABLE arrangement.

    Layout (origin at floor center, door on SOUTH wall offset east):
      - Floor: CARPET_DARK (entire floor as DARK ANCHOR — the
        institutional briefing room aesthetic, also serves the
        value-contrast role learned from elevator and OR fixes)
      - Walls: WALL_PAINT_OFF_WHITE
      - Ceiling: WALL_PAINT_OFF_WHITE
      - LONG CONFERENCE TABLE at room center:
        * Position: (0, 0, 0)
        * Size: 1.20m × 5.00m × 0.75m (W × L × H)
        * Long axis runs N-S
        * Material: WOOD_DARK top + STEEL_GREY_DARK legs
      - 8 OFFICE CHAIRS around the table:
        * 4 along W side: seats at (-1.10, y) facing E (90°)
          for y ∈ {-2.0, -0.7, +0.7, +2.0}
        * 4 along E side: seats at (+1.10, y) facing W (270°)
          for same y values
        * Material: STEEL_GREY_DARK frame + FABRIC_NEUTRAL seat
        * Office-chair style (single pedestal, swivel base —
          NB2 paints 5-leg star base with casters, lumbar
          support, armrests)
      - PODIUM at NORTH head of table:
        * Position: (0, +3.0, 0)
        * Size: 0.50m × 0.50m × 1.10m + slight overhang on
          top reading surface
        * Material: WOOD_DARK
        * Located between the table north end (+2.5) and the
          projector screen on the north wall (+4.45)
        * Presenter stands BEHIND podium at (0, +3.40),
          facing south to address the team (with the projector
          screen behind them)
      - PROJECTOR SCREEN on NORTH wall, behind podium:
        * Position center: (0, WALL_N - 0.03, 1.75)
        * Size: 2.5m wide × 1.5m tall (z range 1.0 to 2.5)
        * Surface: PAPER_WHITE (the iconic light-from-projector
          focal point — also serves as a LIGHT HIGHLIGHT
          element against the dark carpet for value variety)
        * Frame: STEEL_GREY_DARK (top, bottom, sides)
        * NB2 paints: projected content (slides, photos,
          maps, footage, evidence, suspect mugshots)
      - DOOR on south wall, OFFSET EAST at x=+2.5:
        * Single 1.0m swing door
        * Offset is intentional — walker enters and walks
          alongside the east row of chairs to reach a seat,
          rather than walking INTO the table if door were
          centered
      - 4 ceiling fluorescents in 2x2 grid at (±1.5, ±2.0),
        energy 180 — calibrated moderate ambient (post OR-fix
        lessons: enough for institutional sterile read,
        not enough to bleach the wall paint or wash out the
        WOOD_DARK table)

    Materials — institutional briefing-room vocabulary:
      - Floor: CARPET_DARK (DARK ANCHOR — entire floor)
      - Walls: WALL_PAINT_OFF_WHITE
      - Ceiling: WALL_PAINT_OFF_WHITE
      - Table top: WOOD_DARK (dark anchor at room center)
      - Table legs: STEEL_GREY_DARK
      - Chair frames: STEEL_GREY_DARK
      - Chair seats: FABRIC_NEUTRAL (mid-tone for variety)
      - Podium: WOOD_DARK
      - Projector screen: PAPER_WHITE (light highlight, the
        focal point of the room)
      - Screen frame: STEEL_GREY_DARK
      - Door: WOOD_DARK + STEEL_GREY_DARK trim

    Action zones (6):
      presenter_zone        — actor at podium, facing south toward
                              the team (the briefing pose, pointing
                              at projector screen behind them)
      seat_front_W_zone     — actor at front-W chair (-1.10, +2.0)
                              facing E — closest to presenter on W
                              side, the senior team member
                              position
      seat_front_E_zone     — actor at front-E chair (+1.10, +2.0)
                              facing W — closest to presenter on E
      seat_back_W_zone      — actor at back-W chair (-1.10, -2.0)
                              facing E — far from presenter on W
                              side, the "back row listener" or
                              "the late arrival" position
      seat_back_E_zone      — actor at back-E chair (+1.10, -2.0)
                              facing W
      door_zone             — actor at south door (entering for
                              briefing, leaving after, the late
                              arrival)

    Iconic shots:
      - Wide establishing — camera at SE corner at z=1.7 looking
        NW across the table to the podium and projector screen
      - Presenter from audience POV — camera at one of the
        front seats (e.g., front-W) looking N down the table
        toward presenter at podium with screen behind
      - Audience reverse — camera behind presenter at
        (0, +3.6, 1.6) looking south down the table at the
        team listening (the "addressing the team" reverse)
      - Tight on screen — close on projector screen with
        NB2-painted content (mugshots, map, intel)
      - Around the table 2-shot — across the table from W
        side to E side, 2 team members in conversation
      - The late arrival — door cracks open south, character
        slips in to back row, camera catches the glance from
        presenter at podium
      - The pause — wide of full table, everyone silent,
        looking at presenter who just delivered bad news
    """
    with AssetCollection("briefing_room") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 7.0
        D = 9.0
        H = 3.0
        WALL_T = 0.10
        WALL_S = -D / 2     # -4.5
        WALL_N = +D / 2     # +4.5
        WALL_E = +W / 2     # +3.5
        WALL_W = -W / 2     # -3.5

        # Long conference table (long axis N-S)
        TABLE_W = 1.20         # along x
        TABLE_L = 5.0          # along y
        TABLE_H = 0.75
        TABLE_X_C = 0.0
        TABLE_Y_C = 0.0

        # Chair positions (4 per side)
        CHAIR_X_W = -1.10
        CHAIR_X_E = +1.10
        CHAIR_Y_POS = [-2.0, -0.7, +0.7, +2.0]

        # Podium at north head of table
        PODIUM_X = 0.0
        PODIUM_Y = +3.0
        PODIUM_W = 0.50
        PODIUM_D = 0.50
        PODIUM_H = 1.10

        # Presenter standing position (behind podium, facing south)
        PRESENTER_Y = +3.40

        # Projector screen on north wall
        SCREEN_W = 2.5
        SCREEN_H = 1.5
        SCREEN_Z_C = 1.75      # z range 1.0 to 2.5

        # Door on south wall, OFFSET EAST
        DOOR_X = +2.5
        DOOR_W = 1.0
        DOOR_H = 2.10

        # === MATERIALS ===
        MAT_FLOOR        = "CARPET_DARK"
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_TABLE_TOP    = "WOOD_DARK"
        MAT_TABLE_LEGS   = "STEEL_GREY_DARK"
        MAT_CHAIR_FRAME  = "STEEL_GREY_DARK"
        MAT_CHAIR_SEAT   = "FABRIC_NEUTRAL"
        MAT_PODIUM       = "WOOD_DARK"
        MAT_SCREEN       = "PAPER_WHITE"
        MAT_SCREEN_FRAME = "STEEL_GREY_DARK"
        MAT_DOOR         = "WOOD_DARK"
        MAT_DOOR_TRIM    = "STEEL_GREY_DARK"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL with door (offset east) ===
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
            "briefing_door",
            location=(DOOR_X, WALL_S, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=0,
            mat_door=MAT_DOOR,
            mat_trim=MAT_DOOR_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === LONG CONFERENCE TABLE ===
        _rect_table("conference_table",
                    location_xy=(TABLE_X_C, TABLE_Y_C),
                    size_xyz=(TABLE_W, TABLE_L, TABLE_H),
                    mat_top=MAT_TABLE_TOP,
                    mat_legs=MAT_TABLE_LEGS)

        # === 8 OFFICE CHAIRS AROUND TABLE ===
        for cy in CHAIR_Y_POS:
            tag_y = f"{cy:+.1f}".replace('+', 'p').replace('-', 'n').replace('.', '_')
            _office_chair(f"chair_W_{tag_y}",
                          seat_center_xy=(CHAIR_X_W, cy),
                          facing_deg=90,    # facing E (toward table)
                          mat_frame=MAT_CHAIR_FRAME,
                          mat_seat=MAT_CHAIR_SEAT)
            _office_chair(f"chair_E_{tag_y}",
                          seat_center_xy=(CHAIR_X_E, cy),
                          facing_deg=270,   # facing W (toward table)
                          mat_frame=MAT_CHAIR_FRAME,
                          mat_seat=MAT_CHAIR_SEAT)

        # === PODIUM (north head of table) ===
        # Lectern body
        box("podium_body",
            (PODIUM_W, PODIUM_D, PODIUM_H),
            (PODIUM_X, PODIUM_Y, PODIUM_H / 2),
            material=MAT_PODIUM)
        # Top reading surface (slight overhang)
        box("podium_top",
            (PODIUM_W + 0.10, PODIUM_D + 0.05, 0.04),
            (PODIUM_X, PODIUM_Y, PODIUM_H + 0.02),
            material=MAT_PODIUM)

        # === PROJECTOR SCREEN (north wall, behind podium) ===
        # Screen surface
        box("projector_screen",
            (SCREEN_W, 0.04, SCREEN_H),
            (0, WALL_N - 0.03, SCREEN_Z_C),
            material=MAT_SCREEN)
        # Frame: top, bottom, left, right
        box("screen_frame_top",
            (SCREEN_W + 0.10, 0.06, 0.05),
            (0, WALL_N - 0.04, SCREEN_Z_C + SCREEN_H / 2 + 0.025),
            material=MAT_SCREEN_FRAME)
        box("screen_frame_bot",
            (SCREEN_W + 0.10, 0.06, 0.05),
            (0, WALL_N - 0.04, SCREEN_Z_C - SCREEN_H / 2 - 0.025),
            material=MAT_SCREEN_FRAME)
        box("screen_frame_W",
            (0.05, 0.06, SCREEN_H + 0.10),
            (-SCREEN_W / 2 - 0.025, WALL_N - 0.04, SCREEN_Z_C),
            material=MAT_SCREEN_FRAME)
        box("screen_frame_E",
            (0.05, 0.06, SCREEN_H + 0.10),
            (+SCREEN_W / 2 + 0.025, WALL_N - 0.04, SCREEN_Z_C),
            material=MAT_SCREEN_FRAME)

        # === LIGHTING ===
        # 4 ceiling fluorescents in 2x2 grid, energy 180 (calibrated
        # from OR/records-room lessons — moderate ambient that
        # preserves the WOOD_DARK table and CARPET_DARK floor as
        # readable dark anchors without bleaching)
        for fx in [-1.5, +1.5]:
            for fy in [-2.0, +2.0]:
                _ceiling_fluorescent(
                    f"ceil_fluor_{fx:+.1f}_{fy:+.1f}".replace('+', 'p').replace('-', 'n').replace('.', '_'),
                    location_xy=(fx, fy),
                    ceiling_z=H,
                    size_xy=(1.20, 0.30),
                    light_energy=180)

        # === ACTION ZONES ===

        # presenter_zone — at podium facing south, addressing team
        action_zone(ac, "presenter_zone",
                    (PODIUM_X, PRESENTER_Y, 0),
                    facing_deg=180,    # facing S (toward audience)
                    archetype_tags=[
                        "single_close", "at_podium",
                        "presenting_to_team",
                        "the_briefing_pose",
                        "addressing_the_room",
                        "the_mission_briefing_speaker",
                        "the_lead_at_the_head_of_table",
                        "pointing_at_projector_screen_behind",
                        "delivering_the_intel",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 4 corner-of-table seat zones (front near presenter,
        # back far from presenter)
        for tag, cx, cy, fdeg in [
            ("front_W", CHAIR_X_W, CHAIR_Y_POS[3], 90),
            ("front_E", CHAIR_X_E, CHAIR_Y_POS[3], 270),
            ("back_W",  CHAIR_X_W, CHAIR_Y_POS[0], 90),
            ("back_E",  CHAIR_X_E, CHAIR_Y_POS[0], 270),
        ]:
            facing_label = "facing_presenter_from_W" if "W" in tag else "facing_presenter_from_E"
            position_label = "near_presenter" if "front" in tag else "far_from_presenter"
            archetype_tags = [
                "single_seated", "at_conference_table",
                f"team_member_{tag}_seat",
                "listening_to_briefing",
                "the_team_meeting_attendee",
                facing_label,
                position_label,
            ]
            if "back" in tag:
                archetype_tags.extend([
                    "the_late_arrival_seat",
                    "the_back_row_listener_pose",
                ])
            else:
                archetype_tags.extend([
                    "the_senior_team_member_seat",
                    "the_inner_circle_position",
                ])
            action_zone(ac, f"seat_{tag}_zone",
                        (cx, cy, 0.45),
                        facing_deg=fdeg,
                        archetype_tags=archetype_tags,
                        valid_yaw_arc=[0, 360],
                        footprint_radius=0.30)

        # door_zone — at south door
        action_zone(ac, "door_zone",
                    (DOOR_X, WALL_S + 0.50, 0),
                    facing_deg=0,    # facing N (entering)
                    archetype_tags=[
                        "doorway_threshold", "single_entry",
                        "entering_briefing_room",
                        "arriving_late_to_meeting",
                        "leaving_after_briefing",
                        "the_attendee_arrival_beat",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("table_top_C",
                (TABLE_X_C, TABLE_Y_C, TABLE_H))
        ac.snap("table_top_N", (0, +TABLE_L / 2, TABLE_H))
        ac.snap("table_top_S", (0, -TABLE_L / 2, TABLE_H))
        ac.snap("podium_top",
                (PODIUM_X, PODIUM_Y, PODIUM_H + 0.04))
        ac.snap("screen_C",
                (0, WALL_N - 0.03, SCREEN_Z_C))
        ac.snap("east_walking_path_S",
                (DOOR_X, WALL_S + 0.80, 0))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -3.00, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 9.00 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -3.00, 1.5))
        ac.snap("anchor_target_wall_north", (0, 4.50, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 3.00, 1.5))
        ac.snap("anchor_target_wall_south", (0, -4.50, 1.5))

        ac.snap("anchor_cam_wall_east", (-2.00, 0, 1.5))
        ac.snap("anchor_target_wall_east", (3.50, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (2.00, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-3.50, 0, 1.5))
