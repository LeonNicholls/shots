"""
standing_sets/police_waiting_room.py
====================================
Standing set builder for police_waiting_room.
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


@register_set("police_waiting_room")
def build_police_waiting_room():
    """Police waiting room — 5.5m × 5.0m × 2.7m. The public-facing
    reception of a police station: civilians come here to file
    reports, wait for news, witnesses get summoned, lawyers arrive,
    families confront, reporters camp out. Distinct from hospital
    waiting rooms by the bulletproof glass partition between public
    and officer — the structural feature that visually defines this
    set as "police" rather than generic public reception.

    Layout (origin at floor center, long axis east-west):
      - WAITING AREA on south half (y < 0): 6 chairs along east and
        west walls (3 per side, facing inward), bulletin board on
        south wall, public entry door on south wall
      - RECEPTION AREA on north half (y > +0.50): officer's desk
        and chair, computer monitor, filing cabinets along east wall,
        staff door on north wall leading deeper into station
      - COUNTER at the boundary (y=0 to +0.50):
          * Counter front (public-facing, WOOD_DARK, z=0..1.10)
          * Bulletproof GLASS partition (z=1.10..2.20) — the
            iconic "talk to the cop through the glass" feature
          * Solid wall header above glass (z=2.20..H)
          * Lower work surface behind for the officer (z=0..0.75)
      - Side partitions east and west of counter (full height,
        WALL_PAINT_OFF_WHITE) close off the waiting area from the
        reception area

    Materials — institutional but less harsh than holding cell:
      - Floor: LINOLEUM_PALE (waxed institutional flooring)
      - Walls: WALL_PAINT_OFF_WHITE
      - Counter front: WOOD_DARK (laminated wood, common in older
        precincts)
      - Counter top: STONE_COUNTER_LIGHT
      - Glass partition: GLASS_CLEAR (NB2 paints tinting, scratches,
        fingerprints, the speak-through grille and paper slot)
      - Bulletin board: FABRIC_NEUTRAL surface (cork-like) +
        WOOD_DARK frame
      - Chairs: STEEL_GREY_DARK frame + FABRIC_NEUTRAL seat
      - Lighting: 4 ceiling fluorescents in 2x2 grid, energy 350

    Action zones (8) — the cinematic vocabulary of police-waiting-
    room scenes:
      officer_at_desk_zone        — behind counter, working at monitor
      public_at_counter_zone      — civilian at counter front, talking
                                    through glass (filing report,
                                    asking for someone, demanding
                                    answers)
      waiting_chair_W_zone        — sitting in west row, facing east
      waiting_chair_E_zone        — sitting in east row, facing west
      anxious_pacing_zone         — middle of waiting area, the nervous
                                    family-member-pacing beat
      bulletin_board_zone         — at south wall, reading WANTED
                                    posters / missing persons / public
                                    notices
      entry_door_zone             — at public entry door, just walked in
      staff_door_zone             — at staff door, officer arriving
                                    or departing

    Iconic shots this set is built for:
      - The arrival: camera at low angle from waiting area looking
        north toward the counter, civilian walking up to the glass,
        officer behind glass dimly visible, bulletproof glass with
        slight tint cutting the frame horizontally
      - Through-glass two-shot: camera at the counter, civilian on
        one side, officer on other, glass between them — the police-
        procedural staple
      - Wide establishing: from entry door looking in, full waiting
        area visible, chairs along walls, counter ahead, bulletin
        board peripheral
      - Anxious-family beat: tight on character pacing in waiting
        area, glance at counter, glance at clock, glance at door
      - WANTED poster moment: camera near south wall, character
        recognizing someone on the bulletin board (the "wait, that's
        him..." reveal)
    """
    with AssetCollection("police_waiting_room") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 5.5
        D = 5.0
        H = 2.7
        WALL_T = 0.10
        WALL_S = -D / 2     # -2.5
        WALL_N = +D / 2     # +2.5
        WALL_E = +W / 2     # +2.75
        WALL_W = -W / 2     # -2.75

        # Counter
        COUNTER_LEN_X    = 4.0
        COUNTER_FRONT_T  = 0.10
        COUNTER_DESK_DEPTH = 0.40
        COUNTER_FRONT_H  = 1.10
        COUNTER_DESK_H   = 0.75
        COUNTER_TOP_T    = 0.04
        GLASS_TOP_Z      = 2.20
        # Counter front at y=0 to +COUNTER_FRONT_T, faces south
        cf_center_y      = +COUNTER_FRONT_T / 2          # +0.05
        desk_y           = COUNTER_FRONT_T + COUNTER_DESK_DEPTH / 2    # +0.30

        # Officer chair (north of desk, facing south)
        OFFICER_CHAIR_X = 0.0
        OFFICER_CHAIR_Y = (COUNTER_FRONT_T + COUNTER_DESK_DEPTH
                          + 0.05 + 0.25)    # +0.80

        # Public entry door (south wall)
        PUBLIC_DOOR_X = -1.0
        PUBLIC_DOOR_W = 0.95
        PUBLIC_DOOR_H = 2.10

        # Staff/interior door (north wall)
        STAFF_DOOR_X = +1.0
        STAFF_DOOR_W = 0.85
        STAFF_DOOR_H = 2.10

        # Bulletin board (south wall, mounted on interior face)
        BB_X    = +1.0
        BB_W    = 1.50
        BB_H    = 1.00
        BB_SILL = 0.95

        # Waiting chairs (along east and west walls, facing inward)
        CHAIR_W_X = WALL_W + 0.25 + 0.10    # close to west wall
        CHAIR_E_X = WALL_E - 0.25 - 0.10    # close to east wall
        CHAIR_Y_POSITIONS = [-2.00, -1.25, -0.50]    # 3 per side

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
        MAT_DESK_BODY    = "WOOD_DARK"
        MAT_GLASS        = "GLASS_CLEAR"
        MAT_CHAIR_FRAME  = "STEEL_GREY_DARK"
        MAT_CHAIR_SEAT   = "FABRIC_NEUTRAL"
        MAT_OFFICER_CHAIR_FRAME = "STEEL_GREY_DARK"
        MAT_OFFICER_CHAIR_SEAT  = "FABRIC_NEUTRAL"
        MAT_FILE_CAB     = "STEEL_GREY_DARK"
        MAT_BB_SURFACE   = "FABRIC_NEUTRAL"
        MAT_BB_FRAME     = "WOOD_DARK"
        MAT_MONITOR_BODY = "PLASTIC_BLACK"
        MAT_MONITOR_SCREEN = "EMISSIVE_SCREEN"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL (with public entry door) ===
        d_half = PUBLIC_DOOR_W / 2
        for label, (x0, x1) in [
            ('W', (WALL_W, PUBLIC_DOOR_X - d_half)),
            ('E', (PUBLIC_DOOR_X + d_half, WALL_E)),
        ]:
            seg_w = x1 - x0
            if seg_w <= 0.001: continue
            _wall_box(f"wall_S_{label}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_S - WALL_T / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="south", wall_normal=(0, +1, 0))
        # Lintel above public door
        s_lintel_h = H - PUBLIC_DOOR_H
        _wall_box("wall_S_lintel",
                  (PUBLIC_DOOR_W, WALL_T, s_lintel_h),
                  (PUBLIC_DOOR_X, WALL_S - WALL_T / 2,
                   PUBLIC_DOOR_H + s_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))

        # === NORTH WALL (with staff door) ===
        sd_half = STAFF_DOOR_W / 2
        for label, (x0, x1) in [
            ('W', (WALL_W, STAFF_DOOR_X - sd_half)),
            ('E', (STAFF_DOOR_X + sd_half, WALL_E)),
        ]:
            seg_w = x1 - x0
            if seg_w <= 0.001: continue
            _wall_box(f"wall_N_{label}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_N + WALL_T / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="north", wall_normal=(0, -1, 0))
        # Lintel above staff door
        n_lintel_h = H - STAFF_DOOR_H
        _wall_box("wall_N_lintel",
                  (STAFF_DOOR_W, WALL_T, n_lintel_h),
                  (STAFF_DOOR_X, WALL_N + WALL_T / 2,
                   STAFF_DOOR_H + n_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))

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

        # === DOORS ===
        # Public entry door (south wall)
        _interior_door_closed(
            "public_door",
            location=(PUBLIC_DOOR_X, WALL_S, PUBLIC_DOOR_H / 2),
            size_wh=(PUBLIC_DOOR_W, PUBLIC_DOOR_H),
            facing_deg=0,    # faces north, into waiting room
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )
        # Staff/interior door (north wall)
        _interior_door_closed(
            "staff_door",
            location=(STAFF_DOOR_X, WALL_N, STAFF_DOOR_H / 2),
            size_wh=(STAFF_DOOR_W, STAFF_DOOR_H),
            facing_deg=180,    # faces south, into reception
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === RECEPTION COUNTER (with bulletproof glass partition) ===
        # Counter front (public-facing, WOOD_DARK, z=0..COUNTER_FRONT_H)
        box("counter_front",
            (COUNTER_LEN_X, COUNTER_FRONT_T, COUNTER_FRONT_H),
            (0, cf_center_y, COUNTER_FRONT_H / 2),
            material=MAT_COUNTER_FRONT)
        # Counter top (slab on top, slight Y overhang for elbow lip;
        # X size matches counter front to align with side partitions)
        box("counter_top",
            (COUNTER_LEN_X, COUNTER_FRONT_T + 0.10, COUNTER_TOP_T),
            (0, cf_center_y, COUNTER_FRONT_H + COUNTER_TOP_T / 2),
            material=MAT_COUNTER_TOP)
        # BULLETPROOF GLASS PARTITION (z=counter_top_z..GLASS_TOP_Z)
        # Glass starts at the TOP of the counter top (z=1.14), not at
        # the top of the counter front (z=1.10), to avoid overlapping
        # with the counter top slab. NB2 sees GLASS_CLEAR material in
        # cycles render and paints tinting, fingerprints, scratches,
        # the speak-through grille and paper slot from prompt context
        glass_z0 = COUNTER_FRONT_H + COUNTER_TOP_T
        glass_h = GLASS_TOP_Z - glass_z0
        box("glass_partition",
            (COUNTER_LEN_X, COUNTER_FRONT_T, glass_h),
            (0, cf_center_y, glass_z0 + glass_h / 2),
            material=MAT_GLASS)

        # === BULLETPROOF GLASS HARDWARE ===
        # Visible metal frame, speak-through grille, and paper slot
        # mounted on the PUBLIC SIDE of the glass partition. Without
        # these features, transparent glass with the off-white wall
        # behind renders identically to the wall, leaving NB2 no
        # signal that this is glass rather than another section of
        # wall. The frame + grille + slot combination is unambiguous
        # "police bulletproof glass" vocabulary that NB2 will style
        # appropriately (perforated grille, paper slit, tinted glass,
        # fingerprints, the whole police-station character).
        # All hardware mounts on the south face of the glass and
        # protrudes 6-8cm into the public area — realistic for real
        # bulletproof glass installations where the speak-through
        # hardware is visible from both sides.
        hardware_y = cf_center_y - COUNTER_FRONT_T / 2 - 0.03    # -0.03

        # Top frame trim — horizontal metal strip delineating glass
        # from the wall header above it
        box("glass_frame_top",
            (COUNTER_LEN_X, 0.06, 0.04),
            (0, hardware_y, GLASS_TOP_Z - 0.02),
            material="METAL_BRUSHED_STEEL")

        # Bottom frame trim — horizontal metal strip delineating
        # glass from the counter top below it
        box("glass_frame_bot",
            (COUNTER_LEN_X, 0.06, 0.04),
            (0, hardware_y, glass_z0 + 0.02),
            material="METAL_BRUSHED_STEEL")

        # Speak-through grille — perforated metal panel at conversation
        # height (NB2 paints the perforations). The signature "police
        # glass" feature: when civilians and officers talk through the
        # glass, this is what they speak through.
        box("glass_grille",
            (0.30, 0.08, 0.18),
            (0, cf_center_y - COUNTER_FRONT_T / 2 - 0.04, 1.50),
            material="METAL_BRUSHED_STEEL")

        # Paper slot — metal-rimmed slit at counter level for sliding
        # paperwork through (driver's license, witness statement, etc.)
        box("glass_paper_slot",
            (0.40, 0.06, 0.06),
            (0, hardware_y, glass_z0 + 0.08),
            material="METAL_BRUSHED_STEEL")
        # Wall header above glass (z=GLASS_TOP_Z..H)
        header_h = H - GLASS_TOP_Z
        box("counter_header",
            (COUNTER_LEN_X, COUNTER_FRONT_T, header_h),
            (0, cf_center_y, GLASS_TOP_Z + header_h / 2),
            material=MAT_WALL)
        # Lower work surface (officer's desk top)
        desk_top_t = 0.04
        box("desk_top",
            (COUNTER_LEN_X, COUNTER_DESK_DEPTH, desk_top_t),
            (0, desk_y, COUNTER_DESK_H - desk_top_t / 2),
            material=MAT_DESK)
        # Desk body / cabinetry
        desk_body_h = COUNTER_DESK_H - desk_top_t
        box("desk_body",
            (COUNTER_LEN_X, COUNTER_DESK_DEPTH - 0.02, desk_body_h),
            (0, desk_y, desk_body_h / 2),
            material=MAT_DESK_BODY)

        # === SIDE PARTITIONS (full height, east and west of counter) ===
        # West partition (WALL_W to counter_west_edge)
        counter_west_x = -COUNTER_LEN_X / 2     # -2.0
        counter_east_x = +COUNTER_LEN_X / 2     # +2.0
        west_part_w = counter_west_x - WALL_W
        if west_part_w > 0.001:
            _wall_box("partition_W",
                      (west_part_w, COUNTER_FRONT_T, H),
                      ((WALL_W + counter_west_x) / 2,
                       cf_center_y, H / 2),
                      material=MAT_WALL,
                      wall_id="partition", wall_normal=(0, -1, 0))
        # East partition (counter_east_edge to WALL_E)
        east_part_w = WALL_E - counter_east_x
        if east_part_w > 0.001:
            _wall_box("partition_E",
                      (east_part_w, COUNTER_FRONT_T, H),
                      ((counter_east_x + WALL_E) / 2,
                       cf_center_y, H / 2),
                      material=MAT_WALL,
                      wall_id="partition", wall_normal=(0, -1, 0))

        # === OFFICER CHAIR (behind counter, facing south) ===
        _office_chair(
            "officer_chair",
            seat_center_xy=(OFFICER_CHAIR_X, OFFICER_CHAIR_Y),
            facing_deg=180,    # faces south, toward public/glass
            mat_frame=MAT_OFFICER_CHAIR_FRAME,
            mat_seat=MAT_OFFICER_CHAIR_SEAT,
        )

        # === OFFICER COMPUTER MONITOR (on desk, facing officer) ===
        # Officer is north of monitor; screen on north face
        mon_w, mon_t, mon_h = 0.42, 0.05, 0.32
        mon_x = OFFICER_CHAIR_X
        mon_y = desk_y    # centered on desk
        mon_z = COUNTER_DESK_H + mon_h / 2
        box("monitor_body",
            (mon_w, mon_t, mon_h),
            (mon_x, mon_y, mon_z),
            material=MAT_MONITOR_BODY)
        # Screen on north face (visible to officer at chair north of monitor)
        box("monitor_screen",
            (mon_w * 0.9, 0.01, mon_h * 0.85),
            (mon_x, mon_y + mon_t / 2 + 0.005, mon_z),
            material=MAT_MONITOR_SCREEN)

        # === FILING CABINETS (along east wall in reception area) ===
        cab_x = WALL_E - 0.25    # against east wall
        for i, cy in enumerate([+1.50, +2.00]):
            _filing_cabinet(
                f"file_cab_{i}",
                location_xy=(cab_x, cy),
                facing_deg=270,    # drawers face west into reception
                mat_body=MAT_FILE_CAB,
                mat_handle=MAT_HANDLE,
            )

        # === WAITING CHAIRS (3 per side along E and W walls) ===
        for cy in CHAIR_Y_POSITIONS:
            tag = f"y{int(cy*100):+04d}".replace('+','p').replace('-','n')
            # West row (faces east toward center)
            _dining_chair(
                f"chair_W_{tag}",
                seat_center_xy=(CHAIR_W_X, cy),
                facing_deg=90,    # faces east
                mat_frame=MAT_CHAIR_FRAME,
                mat_seat=MAT_CHAIR_SEAT,
            )
            # East row (faces west toward center)
            _dining_chair(
                f"chair_E_{tag}",
                seat_center_xy=(CHAIR_E_X, cy),
                facing_deg=270,    # faces west
                mat_frame=MAT_CHAIR_FRAME,
                mat_seat=MAT_CHAIR_SEAT,
            )

        # === BULLETIN BOARD (south wall, mounted on interior face) ===
        bb_z_center = BB_SILL + BB_H / 2
        bb_t = 0.03
        bb_y = WALL_S + bb_t / 2 + 0.001    # mounted on interior wall face
        bb_frame_t = 0.04
        # Cork surface
        box("bulletin_surface",
            (BB_W, bb_t, BB_H),
            (BB_X, bb_y, bb_z_center),
            material=MAT_BB_SURFACE)
        # Frame on 4 sides
        for side in ('top', 'bot', 'L', 'R'):
            if side == 'top':
                fw, fh = BB_W + 2 * bb_frame_t, bb_frame_t
                fx, fz = BB_X, bb_z_center + BB_H / 2 + bb_frame_t / 2
            elif side == 'bot':
                fw, fh = BB_W + 2 * bb_frame_t, bb_frame_t
                fx, fz = BB_X, bb_z_center - BB_H / 2 - bb_frame_t / 2
            elif side == 'L':
                fw, fh = bb_frame_t, BB_H
                fx, fz = BB_X - BB_W / 2 - bb_frame_t / 2, bb_z_center
            else:    # 'R'
                fw, fh = bb_frame_t, BB_H
                fx, fz = BB_X + BB_W / 2 + bb_frame_t / 2, bb_z_center
            box(f"bulletin_frame_{side}",
                (fw, bb_t + 0.01, fh),
                (fx, bb_y, fz),
                material=MAT_BB_FRAME)

        # === LIGHTING ===
        # 4 ceiling fluorescents in 2x2 grid
        for tag, cx, cy in [
            ('SW', -1.5, -1.2),
            ('SE', +1.5, -1.2),
            ('NW', -1.5, +1.2),
            ('NE', +1.5, +1.2),
        ]:
            _ceiling_fluorescent(
                f"fluor_{tag}",
                location_xy=(cx, cy),
                ceiling_z=H,
                size_xy=(1.20, 0.30),
                light_energy=350,
            )

        # === ACTION ZONES ===

        # officer_at_desk_zone — behind counter, working at monitor
        action_zone(
            ac, "officer_at_desk_zone",
            (OFFICER_CHAIR_X, OFFICER_CHAIR_Y, 0.45),
            facing_deg=180,    # faces south, toward public
            archetype_tags=[
                "single_seated", "at_desk", "officer_position",
                "behind_glass", "looking_at_monitor",
                "filing_paperwork", "phone_call_seated",
                "stamping_documents",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # public_at_counter_zone — civilian at counter, talking
        # through bulletproof glass
        action_zone(
            ac, "public_at_counter_zone",
            (0, -0.40, 0),
            facing_deg=0,    # faces north, toward officer through glass
            archetype_tags=[
                "single_close", "at_counter", "public_position",
                "talking_through_glass", "filing_report",
                "asking_for_someone", "demanding_answers",
                "leaning_on_counter", "showing_id",
                "handing_paperwork_through_slot",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # waiting_chair_W_zone — sitting in west row
        action_zone(
            ac, "waiting_chair_W_zone",
            (CHAIR_W_X, CHAIR_Y_POSITIONS[1], 0.45),    # middle chair
            facing_deg=90,    # faces east toward center
            archetype_tags=[
                "single_seated", "in_waiting_chair", "public_position",
                "anxious_waiting", "head_in_hands",
                "checking_phone", "head_against_wall",
                "talking_to_other_person_seated",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # waiting_chair_E_zone — sitting in east row
        action_zone(
            ac, "waiting_chair_E_zone",
            (CHAIR_E_X, CHAIR_Y_POSITIONS[1], 0.45),
            facing_deg=270,    # faces west toward center
            archetype_tags=[
                "single_seated", "in_waiting_chair", "public_position",
                "anxious_waiting", "head_in_hands",
                "checking_phone", "talking_to_other_person_seated",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # anxious_pacing_zone — middle of waiting area
        action_zone(
            ac, "anxious_pacing_zone",
            (0, -1.30, 0),
            facing_deg=0,
            archetype_tags=[
                "single_standing", "pacing", "public_position",
                "anxious_family_member", "checking_door",
                "checking_clock", "looking_at_counter",
                "frustrated_waiting", "phone_call_standing",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # bulletin_board_zone — at south wall, reading WANTED posters
        action_zone(
            ac, "bulletin_board_zone",
            (BB_X, WALL_S + 0.50, 0),
            facing_deg=180,    # faces south, toward bulletin board
            archetype_tags=[
                "single_close", "at_bulletin_board", "public_position",
                "reading_wanted_posters", "scanning_missing_persons",
                "recognition_moment", "thats_him_realization",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # entry_door_zone — at public entry, just walked in
        action_zone(
            ac, "entry_door_zone",
            (PUBLIC_DOOR_X, WALL_S + 0.50, 0),
            facing_deg=0,    # faces north, into room
            archetype_tags=[
                "doorway_threshold", "single_entry", "public_position",
                "entering_station", "leaving_station",
                "first_arrival", "uncertain_walking_in",
                "dramatic_exit",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # staff_door_zone — at staff door, officer arriving/departing
        action_zone(
            ac, "staff_door_zone",
            (STAFF_DOOR_X, WALL_N - 0.50, 0),
            facing_deg=180,    # faces south, into reception
            archetype_tags=[
                "doorway_threshold", "single_entry", "officer_position",
                "officer_arriving", "officer_departing",
                "summoning_witness", "calling_next_person",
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
        ac.snap("desk_top_C", (OFFICER_CHAIR_X, desk_y, COUNTER_DESK_H))
        ac.snap("bulletin_C", (BB_X, bb_y, bb_z_center))
        ac.snap("monitor_screen_pos",
                (mon_x, mon_y + mon_t / 2, mon_z))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -1.00, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 5.00 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -1.00, 1.5))
        ac.snap("anchor_target_wall_north", (0, 2.50, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 1.00, 1.5))
        ac.snap("anchor_target_wall_south", (0, -2.50, 1.5))

        ac.snap("anchor_cam_wall_east", (-1.25, 0, 1.5))
        ac.snap("anchor_target_wall_east", (2.75, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (1.25, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-2.75, 0, 1.5))
