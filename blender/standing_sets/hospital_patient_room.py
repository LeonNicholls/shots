"""
standing_sets/hospital_patient_room.py
======================================
Standing set builder for hospital_patient_room.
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


@register_set("hospital_patient_room")
def build_hospital_patient_room():
    """Hospital single patient room — 4.0m × 3.5m × 2.7m. The
    canonical "vigil at the bedside" set: patient in adjustable
    bed, visitor chair pulled close to the patient's right hand,
    IV pole standing opposite the visitor, wall-mounted vitals
    monitor on the headwall, daylight streaming across the bed
    from a window on the perpendicular wall.

    Layout (origin at floor center, long axis east-west):
      - Bed: head against WEST wall (the "headwall"), foot pointing
        east into the room. Headboard + base/frame + mattress +
        pillow modeled inline.
      - Visitor chair: south of bed, near the head — patient's right
        hand position. Facing north toward bed.
      - IV pole: north of bed, near the head — opposite the visitor
        so bedside access is unobstructed.
      - Vitals monitor: wall-mounted on the west headwall, above
        the bed (EMISSIVE_SCREEN at z=1.50).
      - Window: north wall, centered, 2.0m wide. Daylight streams
        in across the bed.
      - Door: east wall, south portion (y=-1.0), 0.95m wide for
        gurney/wheelchair access (wider than residential 0.85m).
      - 2 ceiling fluorescent panels at calmer energy (250) than
        bullpen (300) or interrogation (400) — the patient room
        is intentionally lit for rest.

    The bed orientation (head-at-headwall, perpendicular to door
    direction) is the canonical hospital private-room layout: medical
    staff have unobstructed access to patient's chest and the
    headwall equipment, visitor sits at patient's right, doorway
    sightline runs across the foot of the bed for staff approach.

    Action zones (4):
      patient_in_bed_zone   — patient supine on mattress, head west
      visitor_chair_zone    — at the visitor chair, holding hand
      bedside_zone          — standing on north side of bed (doctor
                              or nurse examining patient)
      doorway_zone          — at the door (entering with chart or
                              announcement)
    """
    with AssetCollection("hospital_patient_room") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 4.0
        D = 3.5
        H = 2.7
        WALL_T = 0.10
        WALL_S = -D / 2    # -1.75
        WALL_N = +D / 2    # +1.75
        WALL_E = +W / 2    # +2.0
        WALL_W = -W / 2    # -2.0

        # Door (east wall, south portion — wider for hospital use)
        DOOR_Y = -1.0
        DOOR_W = 0.95
        DOOR_H = 2.10

        # Window (north wall, centered)
        WIN_X    = 0.0
        WIN_W    = 2.0
        WIN_SILL = 0.85
        WIN_HEAD = 2.30

        # Bed dimensions
        BED_LEN     = 2.00
        BED_WID     = 0.95
        FRAME_H     = 0.30    # base/frame height
        MATTRESS_H  = 0.20
        HEADBOARD_T = 0.10
        HEADBOARD_TOP_Z = 0.90
        # Bed runs E-W, head at west wall
        # Headboard occupies westernmost 0.10m (against wall)
        # Mattress + frame extend east of headboard
        BED_FRAME_X_W = WALL_W + HEADBOARD_T    # -1.90
        BED_FRAME_X_E = BED_FRAME_X_W + BED_LEN # +0.10
        BED_FRAME_X   = (BED_FRAME_X_W + BED_FRAME_X_E) / 2    # -0.90
        BED_Y         = 0.0

        # Visitor chair (south of bed, near head end)
        CHAIR_S      = 0.45
        CHAIR_SH     = 0.45
        CHAIR_BH     = 0.50
        VCHAIR_X     = -1.50    # near head end of bed
        VCHAIR_Y     = -0.80    # south of bed

        # IV pole (north of bed, near head end)
        IV_X         = -1.50
        IV_Y         = +0.75
        IV_BASE_R    = 0.20
        IV_POLE_R    = 0.02
        IV_POLE_TOP_Z = 1.84

        # Vitals monitor (mounted on the east face of the headboard
        # — realistic for hospital "headwall panels" where medical
        # equipment integrates with the bed head)
        MONITOR_W    = 0.40
        MONITOR_T    = 0.05
        MONITOR_H    = 0.30
        MONITOR_X    = WALL_W + HEADBOARD_T + MONITOR_T / 2    # -1.875
        MONITOR_Y    = 0.0
        MONITOR_Z    = 1.50

        # === MATERIALS ===
        MAT_FLOOR        = "LINOLEUM_PALE"
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_TRIM         = "STEEL_GREY_DARK"
        MAT_DOOR         = "WOOD_DARK"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"
        MAT_BED_FRAME    = "STEEL_GREY_DARK"
        MAT_MATTRESS     = "FABRIC_NEUTRAL"
        MAT_PILLOW       = "PAPER_WHITE"
        MAT_HEADBOARD    = "STEEL_GREY_DARK"
        MAT_CHAIR_FRAME  = "STEEL_GREY_DARK"
        MAT_CHAIR_SEAT   = "FABRIC_NEUTRAL"
        MAT_IV_POLE      = "METAL_BRUSHED_STEEL"
        MAT_MONITOR_BODY = "PLASTIC_BLACK"
        MAT_MONITOR_SCREEN = "EMISSIVE_SCREEN"
        MAT_LIGHT_PANEL  = "EMISSIVE_FLUORESCENT"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL (solid) ===
        _wall_box("wall_S", (W, WALL_T, H),
                  (0, WALL_S - WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))

        # === NORTH WALL (window) ===
        win_w_half = WIN_W / 2
        for side, (x0, x1) in [
            ('W', (WALL_W, WIN_X - win_w_half)),
            ('E', (WIN_X + win_w_half, WALL_E)),
        ]:
            seg_w = x1 - x0
            if seg_w <= 0.001:
                continue
            _wall_box(f"wall_N_{side}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_N + WALL_T / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="north", wall_normal=(0, -1, 0))
        # Below window
        _wall_box("wall_N_below_win",
                  (WIN_W, WALL_T, WIN_SILL),
                  (WIN_X, WALL_N + WALL_T / 2, WIN_SILL / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))
        # Above window
        n_above_h = H - WIN_HEAD
        _wall_box("wall_N_above_win",
                  (WIN_W, WALL_T, n_above_h),
                  (WIN_X, WALL_N + WALL_T / 2,
                   WIN_HEAD + n_above_h / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))
        # Daylight backdrop beyond window
        backdrop_y = WALL_N + WALL_T + 0.5
        box("win_N_backdrop",
            (WIN_W + 0.4, 0.02, WIN_HEAD - WIN_SILL + 0.4),
            (WIN_X, backdrop_y, (WIN_SILL + WIN_HEAD) / 2),
            material="EMISSIVE_DAYLIGHT_SKY")
        # Window trim
        trim_t = 0.03
        box("win_N_trim_top",
            (WIN_W + 0.06, 0.04, trim_t),
            (WIN_X, WALL_N - 0.02, WIN_HEAD + trim_t / 2),
            material=MAT_TRIM)
        box("win_N_sill",
            (WIN_W + 0.10, 0.08, 0.04),
            (WIN_X, WALL_N - 0.04, WIN_SILL - 0.02),
            material=MAT_TRIM)

        # === WEST WALL (headwall, solid; monitor mounted on it) ===
        _wall_box("wall_W", (WALL_T, D, H),
                  (WALL_W - WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))

        # === EAST WALL (door at y=DOOR_Y) ===
        d_half = DOOR_W / 2
        for side, (y0, y1) in [
            ('S', (WALL_S, DOOR_Y - d_half)),
            ('N', (DOOR_Y + d_half, WALL_N)),
        ]:
            seg_w = y1 - y0
            if seg_w <= 0.001:
                continue
            _wall_box(f"wall_E_{side}", (WALL_T, seg_w, H),
                      (WALL_E + WALL_T / 2, (y0 + y1) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="east", wall_normal=(-1, 0, 0))
        # Lintel above door
        e_lintel_h = H - DOOR_H
        _wall_box("wall_E_above_door",
                  (WALL_T, DOOR_W, e_lintel_h),
                  (WALL_E + WALL_T / 2, DOOR_Y,
                   DOOR_H + e_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))

        # === DOOR (closed, east wall) ===
        _interior_door_closed(
            "patient_room_door",
            location=(WALL_E, DOOR_Y, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=270,    # faces west, into the room
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === HOSPITAL BED ===
        # Headboard (vertical panel against west wall)
        box("bed_headboard",
            (HEADBOARD_T, BED_WID, HEADBOARD_TOP_Z),
            (WALL_W + HEADBOARD_T / 2, BED_Y, HEADBOARD_TOP_Z / 2),
            material=MAT_HEADBOARD)
        # Bed base/frame (under mattress)
        box("bed_frame",
            (BED_LEN, BED_WID, FRAME_H),
            (BED_FRAME_X, BED_Y, FRAME_H / 2),
            material=MAT_BED_FRAME)
        # Mattress
        box("bed_mattress",
            (BED_LEN, BED_WID, MATTRESS_H),
            (BED_FRAME_X, BED_Y, FRAME_H + MATTRESS_H / 2),
            material=MAT_MATTRESS)
        # Pillow (at head end of mattress)
        PILLOW_LEN = 0.50
        PILLOW_WID = 0.50
        PILLOW_T   = 0.10
        pillow_x = BED_FRAME_X_W + PILLOW_LEN / 2 + 0.05    # 5cm from headboard
        box("bed_pillow",
            (PILLOW_LEN, PILLOW_WID, PILLOW_T),
            (pillow_x, BED_Y, FRAME_H + MATTRESS_H + PILLOW_T / 2),
            material=MAT_PILLOW)

        # === VITALS MONITOR (wall-mounted on west headwall) ===
        # Body
        box("monitor_body",
            (MONITOR_T, MONITOR_W, MONITOR_H),
            (MONITOR_X, MONITOR_Y, MONITOR_Z),
            material=MAT_MONITOR_BODY)
        # Screen (slightly proud of body, on east face — pointing into room)
        box("monitor_screen",
            (0.01, MONITOR_W * 0.85, MONITOR_H * 0.85),
            (MONITOR_X + MONITOR_T / 2 + 0.005, MONITOR_Y, MONITOR_Z),
            material=MAT_MONITOR_SCREEN)

        # === IV POLE ===
        # Base (flat disc on floor)
        cylinder("iv_base",
                 IV_BASE_R, 0.04,
                 (IV_X, IV_Y, 0.02),
                 segments=24,
                 material=MAT_IV_POLE)
        # Vertical pole
        pole_h = IV_POLE_TOP_Z - 0.04
        cylinder("iv_pole",
                 IV_POLE_R, pole_h,
                 (IV_X, IV_Y, 0.04 + pole_h / 2),
                 segments=12,
                 material=MAT_IV_POLE)
        # Top hook structure — a small horizontal cap at top
        # (NB2 paints the actual hook, hanging IV bag, drip line,
        # and labels from prompt context)
        cylinder("iv_top_cap",
                 IV_POLE_R * 2, 0.02,
                 (IV_X, IV_Y, IV_POLE_TOP_Z),
                 segments=12,
                 material=MAT_IV_POLE)

        # === VISITOR CHAIR ===
        _dining_chair(
            "visitor_chair",
            seat_center_xy=(VCHAIR_X, VCHAIR_Y),
            facing_deg=0,    # facing north, toward bed
            mat_frame=MAT_CHAIR_FRAME,
            mat_seat=MAT_CHAIR_SEAT,
            seat_size_xy=(CHAIR_S, CHAIR_S),
            seat_height=CHAIR_SH,
            back_height=CHAIR_BH,
        )

        # === LIGHTING ===
        # 2 ceiling fluorescent panels — calmer energy than bullpen/
        # interrogation; the patient room is lit for rest, not work.
        _ceiling_fluorescent(
            "fluor_W", location_xy=(-1.0, +0.5),
            ceiling_z=H, size_xy=(1.20, 0.30),
            light_energy=250,
        )
        _ceiling_fluorescent(
            "fluor_E", location_xy=(+1.0, -0.5),
            ceiling_z=H, size_xy=(1.20, 0.30),
            light_energy=250,
        )
        # Daylight shaft from north window
        spot_light(
            "win_N_shaft",
            energy=400,
            color=(1.0, 0.95, 0.85),    # warm-ish daylight
            location=(WIN_X, WALL_N + 1.5, 1.8),
            target_location=(BED_FRAME_X, 0, 0.6),
            cone_deg=70.0, blend=0.5,
        )

        # === ACTION ZONES ===

        # patient_in_bed_zone — patient supine on mattress, head west
        action_zone(
            ac, "patient_in_bed_zone",
            (-1.5, 0.0, FRAME_H + MATTRESS_H),    # mattress top, head end
            facing_deg=270,    # head pointing west (toward headwall)
            archetype_tags=[
                "single_lying", "patient_in_bed",
                "lying_supine", "recovering", "sleeping",
                "unconscious", "dying_patient",
                "head_at_west_pillow",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # visitor_chair_zone — at the visitor chair, holding hand
        action_zone(
            ac, "visitor_chair_zone",
            (VCHAIR_X, VCHAIR_Y, CHAIR_SH),
            facing_deg=0,    # facing north, toward bed
            archetype_tags=[
                "single_seated", "at_patient_bedside",
                "holding_hand", "vigil_at_bedside",
                "family_member_visiting", "grieving_visitor",
                "two_shot_with_patient",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # bedside_zone — doctor/nurse standing at north side of bed
        action_zone(
            ac, "bedside_zone",
            (-0.50, +0.80, 0),
            facing_deg=180,    # facing south, toward bed
            archetype_tags=[
                "single_close", "examining_patient",
                "doctor_at_bedside", "nurse_checking_vitals",
                "delivering_diagnosis", "leaning_over_patient",
                "back_to_window",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # doorway_zone — at the door (entering with chart, etc.)
        action_zone(
            ac, "doorway_zone",
            (WALL_E - 0.50, DOOR_Y, 0),
            facing_deg=270,    # facing west, into room
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "doctor_entering_with_chart",
                "family_arriving", "leaving_room",
                "watching_from_doorway", "delivering_news",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # at_bedside_zone — alias for bedside_zone
        action_zone(
            ac, "at_bedside_zone",
            (-0.50, +0.80, 0),
            facing_deg=180,
            archetype_tags=[
                "single_close", "examining_patient",
                "doctor_at_bedside", "nurse_checking_vitals",
                "delivering_diagnosis", "leaning_over_patient",
                "back_to_window",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # at_doorway_zone — alias for doorway_zone
        action_zone(
            ac, "at_doorway_zone",
            (WALL_E - 0.50, DOOR_Y, 0),
            facing_deg=270,
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "doctor_entering_with_chart",
                "family_arriving", "leaving_room",
                "watching_from_doorway", "delivering_news",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("bed_C", (BED_FRAME_X, BED_Y, FRAME_H + MATTRESS_H))
        ac.snap("bed_pillow", (pillow_x, BED_Y,
                               FRAME_H + MATTRESS_H + PILLOW_T))
        ac.snap("bed_foot", (BED_FRAME_X_E - 0.30, BED_Y,
                             FRAME_H + MATTRESS_H))
        ac.snap("monitor_screen_C",
                (MONITOR_X + MONITOR_T / 2, MONITOR_Y, MONITOR_Z))
        ac.snap("iv_top", (IV_X, IV_Y, IV_POLE_TOP_Z))
        ac.snap("visitor_chair_seat",
                (VCHAIR_X, VCHAIR_Y, CHAIR_SH))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -0.58, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 3.50 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -0.58, 1.5))
        ac.snap("anchor_target_wall_north", (0, 1.75, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 0.58, 1.5))
        ac.snap("anchor_target_wall_south", (0, -1.75, 1.5))

        ac.snap("anchor_cam_wall_east", (-0.66, 0, 1.5))
        ac.snap("anchor_target_wall_east", (2.00, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (0.66, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-2.00, 0, 1.5))
