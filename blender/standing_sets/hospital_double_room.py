"""
standing_sets/hospital_double_room.py
=====================================
Standing set builder for hospital_double_room.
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


@register_set("hospital_double_room")
def build_hospital_double_room():
    """Hospital double patient room — 5.5m × 4.5m × 2.7m. The
    two-bed semi-private hospital room: two beds parallel to each
    other against the headwall, separated by a privacy curtain
    hanging from a ceiling track.

    The defining feature is the privacy curtain — the fabric panel
    that anchors this set as "double room" rather than "single room
    with extra bed." It enables the cinematic vocabulary of the
    semi-private space: divergent storylines side-by-side, the
    curtain-pulled-back reveal, the family of one patient receiving
    news while another patient's family is right there, the
    patient-A-recovers-while-patient-B-declines parallel structure.

    Layout (origin at floor center, long axis east-west):
      - Both beds along NORTH wall (heads against headwall),
        feet pointing south (the standard hospital semi-private
        layout)
      - Bed A on west (x=-0.975), Bed B on east (x=+0.975),
        with 1.0m gap between them for the curtain corridor
      - Privacy curtain at x=0, spanning the full 2m bed length,
        drawn CLOSED (hanging from track at z=2.30 to floor at
        z=0.10) — NB2 paints the fabric texture / pleats / hooks
      - Door on WEST wall (perpendicular to bed orientation, at
        y=-1.0): visitor enters near foot of bed A, walks east
        through the room past the curtain to reach bed B
      - Window on SOUTH wall (centered, the foot-of-bed view)
        with daylight backdrop
      - Per bed: vitals monitor wall-mounted on N wall above
        headboard, IV pole beside bed near head (outside the bed,
        away from the curtain), visitor chair beside bed near
        chest level (outside, between bed and side wall)

    Materials — institutional but warmer than the holding cell:
      - Floor: LINOLEUM_PALE
      - Walls: WALL_PAINT_OFF_WHITE
      - Bed frame: METAL_BRUSHED_STEEL (the institutional adjustable-
        bed feel)
      - Mattress + pillow: PAPER_WHITE
      - Headboard: WOOD_MEDIUM (introduces warmth — distinguishes
        this from a hospital corridor)
      - Privacy curtain: FABRIC_NEUTRAL (NB2 paints pleats, light
        diffusion, slight transparency feel)
      - Curtain track: METAL_BRUSHED_STEEL
      - Visitor chairs: WOOD_MEDIUM frame + FABRIC_NEUTRAL seat
      - Lighting: 2 ceiling fluorescents (one per bed area, energy
        250) + south window daylight shaft

    Action zones (6) — the cinematic vocabulary of two-bed beats:
      patient_A_in_bed_zone     — west bed, head on pillow
      patient_B_in_bed_zone     — east bed, head on pillow
      visitor_A_chair_zone      — west of bed A, facing east
      visitor_B_chair_zone      — east of bed B, facing west
      doorway_zone              — at west door, just entered
      at_curtain_zone           — south end of curtain, the
                                  "pulling the curtain back" beat,
                                  "doctor moving between patients"

    The mirror pairing of patient_A/patient_B and visitor_A/visitor_B
    supports the canonical two-parallel-storylines composition. The
    at_curtain_zone enables the dramatic "curtain pulled back to reveal
    the other patient's situation" reveal — a classic hospital-drama
    beat.

    Iconic shots this set is built for:
      - Two-bed wide: camera at the foot of beds looking north,
        both beds visible flanking the curtain center
      - Through-curtain shadow: camera on bed A side, curtain
        translucent, silhouette of activity on bed B side
      - The reveal: camera tracks with curtain being pulled back,
        bed B and its situation revealed
      - Bedside vigil two-shot: tight on visitor + patient at
        bed A, curtain visible in periphery, bed B implied
        beyond
      - Doctor making rounds: walking from bed A to bed B,
        curtain being parted as the actor moves
    """
    with AssetCollection("hospital_double_room") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 5.5
        D = 4.5
        H = 2.7
        WALL_T = 0.10
        WALL_S = -D / 2     # -2.25
        WALL_N = +D / 2     # +2.25
        WALL_E = +W / 2     # +2.75
        WALL_W = -W / 2     # -2.75

        # Bed dimensions (matching the single patient room style)
        BED_LEN       = 2.00
        BED_WIDTH     = 0.95
        FRAME_H       = 0.40
        MATTRESS_T    = 0.20
        PILLOW_LEN    = 0.50
        PILLOW_T      = 0.10
        HEADBOARD_T   = 0.10
        HEADBOARD_H   = 1.00

        # Bed positions: heads against north wall, beds run N-S
        BED_A_X = -0.975
        BED_B_X = +0.975
        BED_HEAD_Y    = WALL_N - HEADBOARD_T              # +2.15
        BED_FOOT_Y    = BED_HEAD_Y - BED_LEN              # +0.15
        BED_CENTER_Y  = (BED_HEAD_Y + BED_FOOT_Y) / 2     # +1.15

        # Privacy curtain (between beds, drawn closed)
        CURTAIN_X = 0.0
        CURTAIN_T = 0.04
        CURTAIN_Z_TOP = 2.30
        CURTAIN_Z_BOT = 0.10

        # IV poles (beside bed near head, outside the bed)
        IV_A_X = -1.73
        IV_B_X = +1.73
        IV_Y   = +1.85    # near head end, north of visitor chair
        IV_BASE_R = 0.20
        IV_POLE_R = 0.02
        IV_TOP_Z  = 1.85

        # Visitor chairs (beside bed at chest level, outside bed)
        CHAIR_A_X = -1.73
        CHAIR_B_X = +1.73
        CHAIR_Y   = +1.30    # chest level of patient

        # Wall-mounted vitals monitors (above each bed on N wall)
        MONITOR_W = 0.40
        MONITOR_T = 0.05
        MONITOR_H = 0.30
        MONITOR_Z = 1.80

        # Door (W wall)
        DOOR_Y = -1.00
        DOOR_W = 0.95
        DOOR_H = 2.10

        # Window (S wall)
        WIN_X = 0.0
        WIN_W = 2.00
        WIN_SILL = 0.85
        WIN_HEAD = 2.30

        # === MATERIALS ===
        MAT_FLOOR        = "LINOLEUM_PALE"
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_TRIM         = "STEEL_GREY_DARK"
        MAT_DOOR         = "WOOD_DARK"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"
        MAT_BED_FRAME    = "METAL_BRUSHED_STEEL"
        MAT_MATTRESS     = "PAPER_WHITE"
        MAT_PILLOW       = "PAPER_WHITE"
        MAT_HEADBOARD    = "WOOD_MEDIUM"
        MAT_CURTAIN      = "FABRIC_NEUTRAL"
        MAT_CURTAIN_TRACK = "METAL_BRUSHED_STEEL"
        MAT_MONITOR_BODY = "PLASTIC_BLACK"
        MAT_MONITOR_SCREEN = "EMISSIVE_SCREEN"
        MAT_IV_POLE      = "METAL_BRUSHED_STEEL"
        MAT_CHAIR_FRAME  = "WOOD_MEDIUM"
        MAT_CHAIR_SEAT   = "FABRIC_NEUTRAL"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL (with window) ===
        ww_half = WIN_W / 2
        for label, (x0, x1) in [
            ('W', (WALL_W, WIN_X - ww_half)),
            ('E', (WIN_X + ww_half, WALL_E)),
        ]:
            seg_w = x1 - x0
            if seg_w <= 0.001: continue
            _wall_box(f"wall_S_{label}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_S - WALL_T / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="south", wall_normal=(0, +1, 0))
        # Below window (sill section)
        _wall_box("wall_S_below_win",
                  (WIN_W, WALL_T, WIN_SILL),
                  (WIN_X, WALL_S - WALL_T / 2, WIN_SILL / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))
        # Above window
        s_above_h = H - WIN_HEAD
        _wall_box("wall_S_above_win",
                  (WIN_W, WALL_T, s_above_h),
                  (WIN_X, WALL_S - WALL_T / 2,
                   WIN_HEAD + s_above_h / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))
        # Daylight backdrop beyond window
        backdrop_y = WALL_S - WALL_T - 0.5
        box("win_S_backdrop",
            (WIN_W + 0.4, 0.02, WIN_HEAD - WIN_SILL + 0.4),
            (WIN_X, backdrop_y, (WIN_SILL + WIN_HEAD) / 2),
            material="EMISSIVE_DAYLIGHT_SKY")
        # Window trim (sill)
        box("win_S_sill",
            (WIN_W + 0.10, 0.08, 0.04),
            (WIN_X, WALL_S + 0.04, WIN_SILL - 0.02),
            material=MAT_TRIM)

        # === NORTH WALL (solid; headboards mount against it) ===
        _wall_box("wall_N",
                  (W, WALL_T, H),
                  (0, WALL_N + WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))

        # === EAST WALL (solid) ===
        _wall_box("wall_E",
                  (WALL_T, D, H),
                  (WALL_E + WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))

        # === WEST WALL (with door) ===
        d_half = DOOR_W / 2
        for label, (y0, y1) in [
            ('S', (WALL_S, DOOR_Y - d_half)),
            ('N', (DOOR_Y + d_half, WALL_N)),
        ]:
            seg_w = y1 - y0
            if seg_w <= 0.001: continue
            _wall_box(f"wall_W_{label}", (WALL_T, seg_w, H),
                      (WALL_W - WALL_T / 2, (y0 + y1) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="west", wall_normal=(+1, 0, 0))
        # Lintel above door
        w_lintel_h = H - DOOR_H
        _wall_box("wall_W_lintel",
                  (WALL_T, DOOR_W, w_lintel_h),
                  (WALL_W - WALL_T / 2, DOOR_Y,
                   DOOR_H + w_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))

        # === DOOR (closed, west wall) ===
        _interior_door_closed(
            "patient_door",
            location=(WALL_W, DOOR_Y, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=90,    # faces east, into room
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === BEDS (A and B) ===
        for tag, bed_x in [('A', BED_A_X), ('B', BED_B_X)]:
            # Headboard against N wall
            box(f"bed_{tag}_headboard",
                (BED_WIDTH, HEADBOARD_T, HEADBOARD_H),
                (bed_x, BED_HEAD_Y + HEADBOARD_T / 2, HEADBOARD_H / 2),
                material=MAT_HEADBOARD)
            # Bed frame
            box(f"bed_{tag}_frame",
                (BED_WIDTH, BED_LEN, FRAME_H),
                (bed_x, BED_CENTER_Y, FRAME_H / 2),
                material=MAT_BED_FRAME)
            # Mattress on top (slightly inset on width)
            box(f"bed_{tag}_mattress",
                (BED_WIDTH - 0.04, BED_LEN, MATTRESS_T),
                (bed_x, BED_CENTER_Y, FRAME_H + MATTRESS_T / 2),
                material=MAT_MATTRESS)
            # Pillow at head end
            pillow_y = BED_HEAD_Y - PILLOW_LEN / 2
            box(f"bed_{tag}_pillow",
                (PILLOW_LEN, PILLOW_LEN, PILLOW_T),
                (bed_x, pillow_y,
                 FRAME_H + MATTRESS_T + PILLOW_T / 2),
                material=MAT_PILLOW)

        # === WALL-MOUNTED VITALS MONITORS (one per bed) ===
        for tag, mx in [('A', BED_A_X), ('B', BED_B_X)]:
            # Body mounted on N wall interior face
            box(f"monitor_{tag}_body",
                (MONITOR_W, MONITOR_T, MONITOR_H),
                (mx, WALL_N - MONITOR_T / 2, MONITOR_Z),
                material=MAT_MONITOR_BODY)
            # Screen on south face (visible from camera looking north)
            box(f"monitor_{tag}_screen",
                (MONITOR_W * 0.85, 0.01, MONITOR_H * 0.80),
                (mx, WALL_N - MONITOR_T - 0.005, MONITOR_Z),
                material=MAT_MONITOR_SCREEN)

        # === IV POLES (one per bed, beside bed near head) ===
        for tag, ix in [('A', IV_A_X), ('B', IV_B_X)]:
            # Base disc
            cylinder(f"iv_{tag}_base",
                     IV_BASE_R, 0.05,
                     (ix, IV_Y, 0.025),
                     segments=16,
                     material=MAT_IV_POLE)
            # Vertical pole
            cylinder(f"iv_{tag}_pole",
                     IV_POLE_R, IV_TOP_Z - 0.05,
                     (ix, IV_Y, 0.05 + (IV_TOP_Z - 0.05) / 2),
                     segments=12,
                     material=MAT_IV_POLE)
            # Top horizontal arm (where IV bag would hang; NB2 paints
            # the bag and tubing)
            arm_y_offset = -0.15    # arm extends toward bed (south of pole)
            box(f"iv_{tag}_arm",
                (0.04, 0.30, 0.03),
                (ix, IV_Y + arm_y_offset, IV_TOP_Z + 0.015),
                material=MAT_IV_POLE)

        # === VISITOR CHAIRS (one per bed, outside, facing patient) ===
        # Chair A: west of bed A, faces east toward patient
        _dining_chair(
            "visitor_chair_A",
            seat_center_xy=(CHAIR_A_X, CHAIR_Y),
            facing_deg=90,
            mat_frame=MAT_CHAIR_FRAME,
            mat_seat=MAT_CHAIR_SEAT,
        )
        # Chair B: east of bed B, faces west toward patient
        _dining_chair(
            "visitor_chair_B",
            seat_center_xy=(CHAIR_B_X, CHAIR_Y),
            facing_deg=270,
            mat_frame=MAT_CHAIR_FRAME,
            mat_seat=MAT_CHAIR_SEAT,
        )

        # === PRIVACY CURTAIN (between beds, drawn closed) ===
        # Track (slightly extended N-S beyond the bed length so curtain
        # could in principle slide past the foot of beds)
        track_y_min = BED_FOOT_Y - 0.20
        track_y_max = BED_HEAD_Y + 0.05
        track_y_center = (track_y_min + track_y_max) / 2
        track_y_length = track_y_max - track_y_min
        box("curtain_track",
            (0.04, track_y_length, 0.04),
            (CURTAIN_X, track_y_center, CURTAIN_Z_TOP),
            material=MAT_CURTAIN_TRACK)
        # Curtain fabric (drawn closed, hanging from track)
        # Spans the bed length; NB2 paints fabric texture / pleats
        curtain_y_min = BED_FOOT_Y
        curtain_y_max = BED_HEAD_Y
        curtain_y_center = (curtain_y_min + curtain_y_max) / 2
        curtain_y_length = curtain_y_max - curtain_y_min
        curtain_h = CURTAIN_Z_TOP - CURTAIN_Z_BOT
        box("curtain_fabric",
            (CURTAIN_T, curtain_y_length, curtain_h),
            (CURTAIN_X, curtain_y_center,
             (CURTAIN_Z_TOP + CURTAIN_Z_BOT) / 2),
            material=MAT_CURTAIN)

        # === LIGHTING ===
        # 2 ceiling fluorescents — one over each bed area
        for tag, fx in [('A', BED_A_X), ('B', BED_B_X)]:
            _ceiling_fluorescent(
                f"fluor_{tag}",
                location_xy=(fx, BED_CENTER_Y),
                ceiling_z=H,
                size_xy=(1.20, 0.30),
                light_energy=250,
            )
        # Daylight shaft from south window
        spot_light(
            "win_S_shaft",
            energy=400,
            color=(1.0, 0.95, 0.85),
            location=(WIN_X, WALL_S - 1.5, 1.8),
            target_location=(0, 0, 0.8),
            cone_deg=55.0, blend=0.5,
        )

        # === ACTION ZONES ===

        # patient_A_in_bed_zone — west bed
        action_zone(
            ac, "patient_A_in_bed_zone",
            (BED_A_X, BED_CENTER_Y, FRAME_H + MATTRESS_T),
            facing_deg=180,    # facing south (foot of bed direction)
            archetype_tags=[
                "single_supine", "in_bed", "patient_position",
                "lying_on_back", "head_on_pillow", "asleep_in_bed",
                "weak_in_bed", "looking_at_visitor",
                "unconscious", "recovering",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # patient_B_in_bed_zone — east bed
        action_zone(
            ac, "patient_B_in_bed_zone",
            (BED_B_X, BED_CENTER_Y, FRAME_H + MATTRESS_T),
            facing_deg=180,
            archetype_tags=[
                "single_supine", "in_bed", "patient_position",
                "lying_on_back", "head_on_pillow", "asleep_in_bed",
                "weak_in_bed", "different_condition_from_neighbor",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # visitor_A_chair_zone — west of bed A, facing east
        action_zone(
            ac, "visitor_A_chair_zone",
            (CHAIR_A_X, CHAIR_Y, 0.45),
            facing_deg=90,
            archetype_tags=[
                "single_seated", "at_bedside", "visitor_position",
                "vigil_at_bedside", "holding_patient_hand",
                "talking_to_patient", "anxious_visitor",
                "praying_at_bedside", "reading_to_patient",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # visitor_B_chair_zone — east of bed B, facing west
        action_zone(
            ac, "visitor_B_chair_zone",
            (CHAIR_B_X, CHAIR_Y, 0.45),
            facing_deg=270,
            archetype_tags=[
                "single_seated", "at_bedside", "visitor_position",
                "vigil_at_bedside", "holding_patient_hand",
                "talking_to_patient", "anxious_visitor",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # doorway_zone — at west door, just entered
        action_zone(
            ac, "doorway_zone",
            (WALL_W + 0.50, DOOR_Y, 0),
            facing_deg=90,    # facing east, into room
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "entering_patient_room", "leaving_patient_room",
                "doctor_entering", "delivering_news",
                "checking_on_patients", "making_rounds",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # at_curtain_zone — south end of curtain corridor, the
        # "pulling the curtain back" / "doctor moving between
        # patients" beat
        action_zone(
            ac, "at_curtain_zone",
            (0, BED_FOOT_Y - 0.40, 0),
            facing_deg=0,    # facing north, toward curtain
            archetype_tags=[
                "single_close", "at_curtain", "between_beds",
                "pulling_curtain_back", "drawing_curtain",
                "doctor_between_patients", "moving_between_beds",
                "the_reveal_moment",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # === PROP ATTACHMENT SNAPS ===
        pillow_z_top = FRAME_H + MATTRESS_T + PILLOW_T
        for tag, bed_x in [('A', BED_A_X), ('B', BED_B_X)]:
            ac.snap(f"bed_{tag}_pillow",
                    (bed_x, BED_HEAD_Y - PILLOW_LEN / 2, pillow_z_top))
            ac.snap(f"bed_{tag}_foot",
                    (bed_x, BED_FOOT_Y, FRAME_H + MATTRESS_T))
            ac.snap(f"monitor_{tag}_screen",
                    (bed_x, WALL_N - MONITOR_T, MONITOR_Z))
        ac.snap("iv_A_top", (IV_A_X, IV_Y, IV_TOP_Z))
        ac.snap("iv_B_top", (IV_B_X, IV_Y, IV_TOP_Z))
        ac.snap("visitor_A_chair_seat", (CHAIR_A_X, CHAIR_Y, 0.45))
        ac.snap("visitor_B_chair_seat", (CHAIR_B_X, CHAIR_Y, 0.45))
        ac.snap("curtain_C", (0, BED_CENTER_Y, 1.20))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -0.75, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 4.50 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -0.75, 1.5))
        ac.snap("anchor_target_wall_north", (0, 2.25, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 0.75, 1.5))
        ac.snap("anchor_target_wall_south", (0, -2.25, 1.5))

        ac.snap("anchor_cam_wall_east", (-1.25, 0, 1.5))
        ac.snap("anchor_target_wall_east", (2.75, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (1.25, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-2.75, 0, 1.5))
