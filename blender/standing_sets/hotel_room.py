"""
standing_sets/hotel_room.py
===========================
Standing set builder for hotel_room.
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


@register_set("hotel_room")
def build_hotel_room():
    """Hotel room — 4.0m × 5.5m × 2.7m, long axis north-south.

    Two-queen-bed configuration (the iconic hotel setup that
    distinguishes from the residential bedroom). Long-narrow room
    proportions matching real hotel layouts. Entry corridor at the
    south end with bathroom door (east wall) and closet (west wall)
    framing the corridor before it opens into the main room.

    Main room: two queen beds against the west wall with shared
    nightstand between, TV+credenza opposite on the east wall, desk
    under window on the north wall, framed art on the wall above the
    bed headboards.

    Layout (origin at floor center):
      - Entry door:    south wall, centered on x=0
      - Bathroom door: east wall, in corridor at y=-2.0
      - Closet doors:  west wall, in corridor at y=-2.0
      - Window:        north wall, centered above desk at x=+0.5
      - North bed:     pivot (-1.95, +1.78), facing east
      - South bed:     pivot (-1.95, -0.29), facing east
      - Shared nightstand: between beds at (-1.80, +0.745)
      - TV+credenza:   east wall, centered at (+1.775, +0.745)
      - Desk:          north wall under window, center (+0.5, +2.45)
      - Desk chair:    pulled out south of desk at (+0.5, +1.85)
      - Wall art:      west wall above headboards at (-1.97, +0.745, 1.7)

    Action zones:
      bed_N              — sitting/lying on north bed (faces south)
      bed_S              — sitting/lying on south bed (faces north)
      desk_zone          — at the desk chair (faces north toward desk)
      room_entry_zone    — just inside the entry door (faces north)
      between_beds_zone  — at the foot of the beds (faces west)
      bathroom_door_zone — at the bathroom door (faces east)
    """
    with AssetCollection("hotel_room") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 4.0
        D = 5.5
        H = 2.7
        WALL_T = 0.10
        WALL_S = -D / 2
        WALL_N = +D / 2
        WALL_E = +W / 2
        WALL_W = -W / 2

        # Door positions
        ENTRY_DOOR_X       = 0.0
        ENTRY_DOOR_W       = 0.90
        ENTRY_DOOR_H       = 2.10
        BATH_DOOR_Y        = -2.00
        BATH_DOOR_W        = 0.80
        BATH_DOOR_H        = 2.05
        CLOSET_Y           = -2.00
        CLOSET_W           = 1.20
        CLOSET_H           = 2.20

        # Window — shifted east of room center so the desk fits east
        # of the north bed's foot (bed foot reaches x=+0.15; desk west
        # edge needs clearance past that). Keeping desk centered under
        # window means both shift together.
        WIN_X_CENTER = 0.85
        WIN_W        = 1.60
        WIN_SILL     = 0.90
        WIN_HEAD     = 2.40

        # === MATERIALS ===
        MAT_FLOOR        = "CARPET_DARK"
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_TRIM         = "WOOD_DARK"
        MAT_FURNITURE    = "WOOD_DARK"
        MAT_BED_FRAME    = "WOOD_DARK"
        MAT_BED_SOFT     = "FABRIC_NEUTRAL"
        MAT_DESK_TOP     = "WOOD_MEDIUM"
        MAT_DESK_LEGS    = "STEEL_GREY_DARK"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"
        MAT_LAMP_BASE    = "PLASTIC_BLACK"
        MAT_LAMP_SHADE   = "EMISSIVE_WARM_PRACTICAL"
        MAT_TV_BODY      = "PLASTIC_BLACK"
        MAT_TV_SCREEN    = "EMISSIVE_SCREEN"
        MAT_CURTAIN      = "FABRIC_NEUTRAL"
        MAT_CAN_HOUSING  = "PLASTIC_BLACK"
        MAT_CAN_EMIT     = "EMISSIVE_WARM_PRACTICAL"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL (entry door opening centered) ===
        # Wall segments left/right of entry door + lintel above
        ed_half = ENTRY_DOOR_W / 2
        for side, (x0, x1) in [
            ('W', (WALL_W, ENTRY_DOOR_X - ed_half)),
            ('E', (ENTRY_DOOR_X + ed_half, WALL_E)),
        ]:
            seg_w = x1 - x0
            if seg_w <= 0.001:
                continue
            _wall_box(f"wall_S_{side}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_S - WALL_T / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="south", wall_normal=(0, +1, 0))
        # Lintel above entry door
        above_h = H - ENTRY_DOOR_H
        _wall_box("wall_S_above_door",
                  (ENTRY_DOOR_W, WALL_T, above_h),
                  (ENTRY_DOOR_X, WALL_S - WALL_T / 2,
                   ENTRY_DOOR_H + above_h / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))

        # === EAST WALL (bathroom door opening at y=BATH_DOOR_Y) ===
        bd_half = BATH_DOOR_W / 2
        for side, (y0, y1) in [
            ('S', (WALL_S, BATH_DOOR_Y - bd_half)),
            ('N', (BATH_DOOR_Y + bd_half, WALL_N)),
        ]:
            seg_w = y1 - y0
            if seg_w <= 0.001:
                continue
            _wall_box(f"wall_E_{side}", (WALL_T, seg_w, H),
                      (WALL_E + WALL_T / 2, (y0 + y1) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="east", wall_normal=(-1, 0, 0))
        # Lintel above bathroom door
        bath_above_h = H - BATH_DOOR_H
        _wall_box("wall_E_above_bath",
                  (WALL_T, BATH_DOOR_W, bath_above_h),
                  (WALL_E + WALL_T / 2, BATH_DOOR_Y,
                   BATH_DOOR_H + bath_above_h / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))

        # === WEST WALL (closet opening at y=CLOSET_Y) ===
        cl_half = CLOSET_W / 2
        for side, (y0, y1) in [
            ('S', (WALL_S, CLOSET_Y - cl_half)),
            ('N', (CLOSET_Y + cl_half, WALL_N)),
        ]:
            seg_w = y1 - y0
            if seg_w <= 0.001:
                continue
            _wall_box(f"wall_W_{side}", (WALL_T, seg_w, H),
                      (WALL_W - WALL_T / 2, (y0 + y1) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="west", wall_normal=(+1, 0, 0))
        # Lintel above closet
        cl_above_h = H - CLOSET_H
        _wall_box("wall_W_above_closet",
                  (WALL_T, CLOSET_W, cl_above_h),
                  (WALL_W - WALL_T / 2, CLOSET_Y,
                   CLOSET_H + cl_above_h / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))

        # === NORTH WALL (window opening above desk) ===
        win_half = WIN_W / 2
        for side, (x0, x1) in [
            ('W', (WALL_W, WIN_X_CENTER - win_half)),
            ('E', (WIN_X_CENTER + win_half, WALL_E)),
        ]:
            seg_w = x1 - x0
            if seg_w <= 0.001:
                continue
            _wall_box(f"wall_N_{side}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_N + WALL_T / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="north", wall_normal=(0, -1, 0))
        # Wall segment below window (sill area)
        _wall_box("wall_N_below_win",
                  (WIN_W, WALL_T, WIN_SILL),
                  (WIN_X_CENTER, WALL_N + WALL_T / 2, WIN_SILL / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))
        # Wall segment above window
        win_above_h = H - WIN_HEAD
        _wall_box("wall_N_above_win",
                  (WIN_W, WALL_T, win_above_h),
                  (WIN_X_CENTER, WALL_N + WALL_T / 2,
                   WIN_HEAD + win_above_h / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))
        # Daylight backdrop beyond window
        backdrop_y = WALL_N + WALL_T + 0.5
        box("win_N_backdrop",
            (WIN_W + 1.0, 0.02, WIN_HEAD - WIN_SILL + 0.6),
            (WIN_X_CENTER, backdrop_y,
             (WIN_SILL + WIN_HEAD) / 2),
            material="EMISSIVE_DAYLIGHT_SKY")
        # Window trim (interior face)
        trim_t = 0.03
        # Top trim
        box("win_N_trim_top",
            (WIN_W + 0.06, 0.04, trim_t),
            (WIN_X_CENTER, WALL_N - 0.02, WIN_HEAD + trim_t / 2),
            material=MAT_TRIM)
        # Sill
        box("win_N_sill",
            (WIN_W + 0.10, 0.08, 0.04),
            (WIN_X_CENTER, WALL_N - 0.04, WIN_SILL - 0.02),
            material=MAT_TRIM)
        # Side trims
        for side, x_off in [('W', -1), ('E', +1)]:
            box(f"win_N_trim_{side}",
                (trim_t, 0.04, WIN_HEAD - WIN_SILL + trim_t),
                (WIN_X_CENTER + x_off * (win_half + trim_t / 2),
                 WALL_N - 0.02,
                 (WIN_SILL + WIN_HEAD) / 2),
                material=MAT_TRIM)

        # === ENTRY DOOR (closed, on south wall) ===
        # Door panel mounted in south wall opening, facing north
        _interior_door_closed(
            "entry_door",
            location=(ENTRY_DOOR_X, WALL_S, ENTRY_DOOR_H / 2),
            size_wh=(ENTRY_DOOR_W, ENTRY_DOOR_H),
            facing_deg=0,    # faces north (into the room)
            mat_door=MAT_FURNITURE,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === BATHROOM DOOR (closed, on east wall in corridor) ===
        _interior_door_closed(
            "bath_door",
            location=(WALL_E, BATH_DOOR_Y, BATH_DOOR_H / 2),
            size_wh=(BATH_DOOR_W, BATH_DOOR_H),
            facing_deg=270,   # faces west (into the room)
            mat_door=MAT_FURNITURE,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === CLOSET DOORS (double doors, on west wall in corridor) ===
        _closet_doors_double(
            "closet",
            location=(WALL_W + 0.04, CLOSET_Y, CLOSET_H / 2),
            size_wh=(CLOSET_W, CLOSET_H),
            facing_deg=90,    # faces east (into the room)
            mat_door=MAT_FURNITURE,
            mat_knob=MAT_HANDLE,
        )

        # === BEDS (two queens against west wall, foot extending east) ===
        # North bed
        bed_N_pivot_y = +1.78
        _bed_queen(
            "bed_N",
            pivot_xy=(WALL_W + 0.05, bed_N_pivot_y),
            facing_deg=90,
            mat_frame=MAT_BED_FRAME,
            mat_soft=MAT_BED_SOFT,
        )
        # South bed
        bed_S_pivot_y = -0.29
        _bed_queen(
            "bed_S",
            pivot_xy=(WALL_W + 0.05, bed_S_pivot_y),
            facing_deg=90,
            mat_frame=MAT_BED_FRAME,
            mat_soft=MAT_BED_SOFT,
        )

        # === SHARED NIGHTSTAND (between beds, against west wall) ===
        nightstand_xy = (-1.80, +0.745)
        _side_table_square(
            "nightstand",
            location=(nightstand_xy[0], nightstand_xy[1], 0),
            size=0.45,
            height=0.55,
            material=MAT_FURNITURE,
        )

        # Lamp on shared nightstand
        _table_lamp(
            "nightstand_lamp",
            location=(nightstand_xy[0], nightstand_xy[1], 0.55),
            base_mat=MAT_LAMP_BASE,
            shade_mat=MAT_LAMP_SHADE,
            base_height=0.25,
            shade_height=0.20,
            shade_radius_top=0.16,
        )

        # === TV + CREDENZA (east wall, opposite the beds) ===
        _tv_with_stand(
            "tv",
            stand_center_xy=(+1.775, +0.745),
            screen_size_xy=(1.40, 0.85),
            facing_deg=270,
            mat_stand=MAT_FURNITURE,
            mat_frame=MAT_TV_BODY,
            mat_screen=MAT_TV_SCREEN,
            stand_size=(1.50, 0.45, 0.55),
        )

        # === DESK (north wall, under window) ===
        # Shifted east of the bed foot — bed extends to x=+0.15; desk
        # west edge sits at x=+0.35 with 20 cm clearance.
        DESK_X      = +0.85
        DESK_Y      = +2.45    # 5cm gap from north wall (wall at +2.75, desk back at +2.70)
        DESK_W      = 1.00
        DESK_D      = 0.50
        DESK_H      = 0.75
        DESK_TOP_T  = 0.04
        # Desk top
        box("desk_top", (DESK_W, DESK_D, DESK_TOP_T),
            (DESK_X, DESK_Y, DESK_H - DESK_TOP_T / 2),
            material=MAT_DESK_TOP)
        # 4 legs
        leg_section = 0.04
        leg_inset = 0.05
        leg_h = DESK_H - DESK_TOP_T
        for sgn_x in (-1, +1):
            for sgn_y in (-1, +1):
                tag = f"{'p' if sgn_x > 0 else 'n'}{'p' if sgn_y > 0 else 'n'}"
                box(f"desk_leg_{tag}",
                    (leg_section, leg_section, leg_h),
                    (DESK_X + sgn_x * (DESK_W / 2 - leg_inset),
                     DESK_Y + sgn_y * (DESK_D / 2 - leg_inset),
                     leg_h / 2),
                    material=MAT_DESK_LEGS)

        # Desk lamp on west corner of desk top — smaller than the
        # nightstand lamp (task light scale)
        _table_lamp(
            "desk_lamp",
            location=(DESK_X - DESK_W / 2 + 0.10,
                      DESK_Y - DESK_D / 2 + 0.10,
                      DESK_H),
            base_mat=MAT_LAMP_BASE,
            shade_mat=MAT_LAMP_SHADE,
            base_height=0.20,
            shade_height=0.13,
            shade_radius_top=0.10,
        )

        # === DESK CHAIR (pulled out south of desk) ===
        CHAIR_X      = DESK_X
        CHAIR_Y      = DESK_Y - DESK_D / 2 - 0.30   # 30cm south of desk front
        CHAIR_W      = 0.45
        CHAIR_SEAT_H = 0.43
        CHAIR_BACK_H = 0.45
        # Seat
        box("desk_chair_seat", (CHAIR_W, CHAIR_W, 0.04),
            (CHAIR_X, CHAIR_Y, CHAIR_SEAT_H + 0.02),
            material=MAT_FURNITURE)
        # 4 legs
        for sgn_x in (-1, +1):
            for sgn_y in (-1, +1):
                tag = f"{'p' if sgn_x > 0 else 'n'}{'p' if sgn_y > 0 else 'n'}"
                box(f"desk_chair_leg_{tag}",
                    (leg_section, leg_section, CHAIR_SEAT_H),
                    (CHAIR_X + sgn_x * (CHAIR_W / 2 - 0.04),
                     CHAIR_Y + sgn_y * (CHAIR_W / 2 - 0.04),
                     CHAIR_SEAT_H / 2),
                    material=MAT_FURNITURE)
        # Back panel — chair faces north (toward desk), so back is south side
        box("desk_chair_back", (CHAIR_W, 0.04, CHAIR_BACK_H),
            (CHAIR_X, CHAIR_Y - CHAIR_W / 2 + 0.02,
             CHAIR_SEAT_H + 0.04 + CHAIR_BACK_H / 2),
            material=MAT_FURNITURE)

        # === WALL ART (single piece above headboards on west wall) ===
        ART_X = WALL_W + 0.025  # frame slightly forward of wall
        ART_Y = +0.745          # centered between beds
        ART_Z = 1.70            # above headboard tops
        ART_THICKNESS_X = 0.05
        ART_W_Y = 1.50
        ART_H_Z = 0.60
        box("wall_art",
            (ART_THICKNESS_X, ART_W_Y, ART_H_Z),
            (ART_X, ART_Y, ART_Z),
            material=MAT_FURNITURE)

        # === BLACKOUT CURTAINS (north wall, flanking window) ===
        # Curtain rod above the window — thin horizontal box
        # (the cylinder primitive is Z-axis only, so a box is cleaner
        # for a horizontal rod than rotating a cylinder)
        rod_y = WALL_N - 0.06
        rod_z = WIN_HEAD + 0.10
        rod_length = WIN_W + 0.40
        box("curtain_rod",
            (rod_length, 0.04, 0.04),
            (WIN_X_CENTER, rod_y, rod_z),
            material=MAT_HANDLE)

        # Two curtain panels — full-height, gathered to each side
        curtain_panel_w = 0.45    # gathered width (X direction)
        curtain_panel_t = 0.05    # thickness (Y direction, into room)
        curtain_z_top = rod_z - 0.02
        curtain_y     = WALL_N - 0.10  # 10cm in from wall interior
        # West panel — west of window opening
        box("curtain_W",
            (curtain_panel_w, curtain_panel_t, curtain_z_top),
            (WIN_X_CENTER - win_half - curtain_panel_w / 2 + 0.05,
             curtain_y, curtain_z_top / 2),
            material=MAT_CURTAIN)
        # East panel
        box("curtain_E",
            (curtain_panel_w, curtain_panel_t, curtain_z_top),
            (WIN_X_CENTER + win_half + curtain_panel_w / 2 - 0.05,
             curtain_y, curtain_z_top / 2),
            material=MAT_CURTAIN)

        # === LIGHTING ===
        # Window shaft — warm afternoon spot from outside
        spot_light(
            "win_shaft",
            energy=600,
            color=(1.0, 0.92, 0.78),
            location=(WIN_X_CENTER + 0.5, WALL_N + 1.5, 2.20),
            target_location=(WIN_X_CENTER, WALL_N - 0.5, 1.0),
            cone_deg=70.0, blend=0.4,
        )

        # 4 warm recessed cans for ambient — distributed in main room
        # (north of corridor) at corners-ish positions
        for i, (cx_, cy_) in enumerate([
                (-0.7, -0.5),    # SW main room
                (+0.7, -0.5),    # SE main room
                (-0.7, +1.7),    # NW (over north bed area)
                (+0.7, +1.7),    # NE (over credenza area)
        ]):
            _recessed_can(
                f"can_{i}", (cx_, cy_), ceiling_z=H,
                housing_mat=MAT_CAN_HOUSING,
                emissive_mat=MAT_CAN_EMIT,
                light_color=(1.0, 0.88, 0.72),
                light_energy=35,
            )

        # 1 can in entry corridor
        _recessed_can(
            "can_corridor", (0, -2.30), ceiling_z=H,
            housing_mat=MAT_CAN_HOUSING,
            emissive_mat=MAT_CAN_EMIT,
            light_color=(1.0, 0.88, 0.72),
            light_energy=35,
        )

        # === ACTION ZONES ===

        # bed_N — sitting/lying on north bed, facing south (toward
        # south bed for two-shot conversations)
        # Bed mattress center: pivot x + half bed length
        # Bed length 2.10m, pivot at x=-1.95, mattress center at x=-0.90
        bed_mattress_top_z = 0.55
        action_zone(
            ac, "bed_N", (-0.90, bed_N_pivot_y, bed_mattress_top_z),
            facing_deg=180,    # facing south
            archetype_tags=[
                "lying_in_bed", "sitting_on_bed", "single_intimate",
                "two_shot_seated", "phone_call_alone",
                "luggage_open_on_bed", "post_shower_seated",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.9,
        )

        # bed_S — sitting/lying on south bed, facing north
        action_zone(
            ac, "bed_S", (-0.90, bed_S_pivot_y, bed_mattress_top_z),
            facing_deg=0,
            archetype_tags=[
                "lying_in_bed", "sitting_on_bed", "single_intimate",
                "two_shot_seated", "phone_call_alone",
                "luggage_open_on_bed", "post_shower_seated",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.9,
        )

        # desk_zone — at the desk chair, facing north toward desk
        # and the window beyond
        action_zone(
            ac, "desk_zone", (CHAIR_X, CHAIR_Y, CHAIR_SEAT_H),
            facing_deg=0,
            archetype_tags=[
                "single_workspace", "writing_seated",
                "laptop_seated", "single_close",
                "looking_out_window",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.6,
        )

        # room_entry_zone — just inside the entry door, facing north
        # into the room (arrival/exit beats)
        action_zone(
            ac, "room_entry_zone", (0, WALL_S + 0.50, 0),
            facing_deg=0,
            archetype_tags=[
                "arrival_close", "entrance_reveal",
                "single_entry", "doorway_threshold",
                "luggage_drop", "blocking_exit",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.7,
        )

        # between_beds_zone — at the foot of the beds, facing west
        # toward the beds (wide blocking shot of the room)
        action_zone(
            ac, "between_beds_zone", (-0.30, +0.745, 0),
            facing_deg=270,    # facing west toward the beds
            archetype_tags=[
                "single_pacing", "phone_call_pacing",
                "argument_2P_facing", "blocking_command",
                "scolding_seated_listener",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.8,
        )

        # bathroom_door_zone — at the bathroom door, facing east
        action_zone(
            ac, "bathroom_door_zone",
            (WALL_E - 0.60, BATH_DOOR_Y, 0),
            facing_deg=90,    # facing east toward the bathroom door
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "post_shower_emerging", "interrupting_intimate",
            ],
            valid_yaw_arc=[0, 270],
            footprint_radius=0.5,
        )

        # === PROP ATTACHMENT SNAPS ===

        # Nightstand top — water bottle, phone charger, alarm clock
        ac.snap("nightstand_top",
                (nightstand_xy[0], nightstand_xy[1], 0.55))

        # Desk top — laptop, papers, room service tray
        ac.snap("desk_top_C", (DESK_X, DESK_Y, DESK_H))

        # Credenza top (next to TV) — ice bucket, brochures, tray
        ac.snap("credenza_top_C", (+1.775, +0.745, 0.55))

        # Bed pillow snaps for both beds (frame 0.30 + mattress 0.25 + 0.05)
        bed_pillow_z = 0.60
        # North bed pillows — bed extends from x=-1.95 (head) east
        # Pillow sits near the head end at x ~ -1.65 (30cm east of head)
        bed_N_pillow_x = -1.65
        ac.snap("bed_N_pillow_W",
                (bed_N_pillow_x, bed_N_pivot_y - 0.35, bed_pillow_z))
        ac.snap("bed_N_pillow_E",
                (bed_N_pillow_x, bed_N_pivot_y + 0.35, bed_pillow_z))
        # South bed pillows
        bed_S_pillow_x = -1.65
        ac.snap("bed_S_pillow_W",
                (bed_S_pillow_x, bed_S_pivot_y - 0.35, bed_pillow_z))
        ac.snap("bed_S_pillow_E",
                (bed_S_pillow_x, bed_S_pivot_y + 0.35, bed_pillow_z))

        # Bed foot snaps — for luggage on the foot of the bed
        bed_foot_x = +0.05    # near the foot end
        ac.snap("bed_N_foot",
                (bed_foot_x, bed_N_pivot_y, bed_pillow_z))
        ac.snap("bed_S_foot",
                (bed_foot_x, bed_S_pivot_y, bed_pillow_z))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -1.25, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 5.50 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -1.25, 1.5))
        ac.snap("anchor_target_wall_north", (0, 2.75, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 1.25, 1.5))
        ac.snap("anchor_target_wall_south", (0, -2.75, 1.5))

        ac.snap("anchor_cam_wall_east", (-0.66, 0, 1.5))
        ac.snap("anchor_target_wall_east", (2.00, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (0.66, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-2.00, 0, 1.5))
