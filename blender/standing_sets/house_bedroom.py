"""
standing_sets/house_bedroom.py
==============================
Standing set builder for house_bedroom.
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


@register_set("house_bedroom")
def build_house_bedroom():
    """Suburban primary bedroom — 4.5m × 4.5m × 2.7m. Designed for
    the canonical micro-drama bedroom beats: late-night pillow
    conversations, morning argument before work, returning home
    exhausted, lying-awake-at-night solitary contemplation,
    dressing/packing departure scenes, partner-blocking-exit
    confrontations.

    Layout (origin at floor center):
      - Queen bed centered against the NORTH wall, headboard at wall.
      - Two nightstands flanking the bed at the head end, each with
        a warm practical lamp.
      - Window centered on the EAST wall — morning sun source for
        "morning argument before work" beats.
      - Built-in closet centered on the WEST wall, double doors.
      - Doorway near the west corner of the SOUTH wall.
      - Six-drawer dresser on the SOUTH wall, east of the doorway.
      - Curtain panels flanking the window for both day and night
        styling.

    Lighting: window shaft + two warm bedside lamps + a single dim
    ceiling fixture. NB2 can render any time of day from this base
    by promoting/suppressing different sources at the prompt.

    Action zones:
      bed_main           — at bed center (lying or sitting in bed)
      bed_west_side      — west edge of bed (sitting on edge)
      bed_east_side      — east edge of bed
      dresser_zone       — at the dresser (getting dressed, packing)
      closet_zone        — at the closet doors (selecting outfit)
      doorway_zone       — south wall doorway (entering/leaving)
      window_zone        — at the east window (looking out)

    Prop attachment snaps:
      nightstand_W_top / nightstand_E_top — water glass, phone, alarm,
                                             books, framed photo
      dresser_top         — items on top of dresser (jewelry, photos)
      bed_pillow_W / E    — pillow positions (for swapping styled
                            pillows or removing for "unmade" beats)
    """
    with AssetCollection("house_bedroom") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 4.5
        D = 4.5
        H = 2.7
        WALL_T = 0.10
        WALL_S = -D / 2
        WALL_N = +D / 2
        WALL_E = +W / 2
        WALL_W = -W / 2

        # === MATERIALS ===
        MAT_FLOOR        = "WOOD_MEDIUM"
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_TRIM         = "WOOD_DARK"
        MAT_FURNITURE    = "WOOD_DARK"     # bed, dresser, nightstands, closet
        MAT_BED_SOFT     = "FABRIC_NEUTRAL"  # mattress, pillows, comforter
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"
        MAT_LAMP_BASE    = "PLASTIC_BLACK"
        MAT_LAMP_SHADE   = "EMISSIVE_WARM_PRACTICAL"
        MAT_CURTAIN      = "FABRIC_NEUTRAL"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL (with doorway, west portion) ===
        door_x_center = -1.4
        door_half_w   = 0.45
        door_head     = 2.10
        sw_y = WALL_S - WALL_T / 2

        sw_seg_xs = [
            (WALL_W, door_x_center - door_half_w),
            (door_x_center + door_half_w, WALL_E),
        ]
        for i, (x0, x1) in enumerate(sw_seg_xs):
            seg_w = x1 - x0
            if seg_w <= 0.001:
                continue
            _wall_box(f"wall_S_seg_{i}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, sw_y, H / 2),
                      material=MAT_WALL,
                      wall_id="south", wall_normal=(0, +1, 0))
        above_h = H - door_head
        _wall_box("wall_S_above_door", (2 * door_half_w, WALL_T, above_h),
                  (door_x_center, sw_y, door_head + above_h / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))
        # Doorway trim
        trim_t = 0.03
        box("doorway_S_trim_W",
            (trim_t, 0.04, door_head + trim_t),
            (door_x_center - door_half_w - trim_t / 2, WALL_S + 0.02,
             (door_head + trim_t) / 2),
            material=MAT_TRIM)
        box("doorway_S_trim_E",
            (trim_t, 0.04, door_head + trim_t),
            (door_x_center + door_half_w + trim_t / 2, WALL_S + 0.02,
             (door_head + trim_t) / 2),
            material=MAT_TRIM)
        box("doorway_S_trim_top",
            (2 * door_half_w + 2 * trim_t, 0.04, trim_t),
            (door_x_center, WALL_S + 0.02, door_head + trim_t / 2),
            material=MAT_TRIM)

        # === NORTH WALL (full, no openings — bed is against it) ===
        _wall_box("wall_N", (W, WALL_T, H),
                  (0, WALL_N + WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))

        # === EAST WALL (with window) ===
        win_y_center = 0.0
        win_half_w   = 0.6     # 1.2m wide
        win_sill     = 0.85
        win_head     = 2.35
        ew_x = WALL_E + WALL_T / 2

        ew_seg_ys = [
            (WALL_S, win_y_center - win_half_w),
            (win_y_center + win_half_w, WALL_N),
        ]
        for i, (y0, y1) in enumerate(ew_seg_ys):
            seg_w = y1 - y0
            if seg_w <= 0.001:
                continue
            _wall_box(f"wall_E_seg_{i}", (WALL_T, seg_w, H),
                      (ew_x, (y0 + y1) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="east", wall_normal=(-1, 0, 0))
        # Sill below window
        _wall_box("wall_E_below_win", (WALL_T, 2 * win_half_w, win_sill),
                  (ew_x, win_y_center, win_sill / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))
        # Lintel above window
        above_h = H - win_head
        _wall_box("wall_E_above_win", (WALL_T, 2 * win_half_w, above_h),
                  (ew_x, win_y_center, win_head + above_h / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))
        # Window trim (interior face)
        win_h_total = win_head - win_sill
        win_z = (win_sill + win_head) / 2
        box("window_E_trim_top",
            (0.04, 2 * win_half_w + 0.06, trim_t),
            (WALL_E - 0.02, win_y_center, win_head + trim_t / 2),
            material=MAT_TRIM)
        box("window_E_trim_bot",
            (0.04, 2 * win_half_w + 0.06, trim_t),
            (WALL_E - 0.02, win_y_center, win_sill - trim_t / 2),
            material=MAT_TRIM)
        box("window_E_trim_S",
            (0.04, trim_t, win_h_total + 2 * trim_t),
            (WALL_E - 0.02, win_y_center - win_half_w - trim_t / 2, win_z),
            material=MAT_TRIM)
        box("window_E_trim_N",
            (0.04, trim_t, win_h_total + 2 * trim_t),
            (WALL_E - 0.02, win_y_center + win_half_w + trim_t / 2, win_z),
            material=MAT_TRIM)
        # Sky backdrop beyond window
        backdrop_x = WALL_E + WALL_T + 0.5
        box("window_E_backdrop",
            (0.02, 2 * win_half_w + 1.0, win_h_total + 1.0),
            (backdrop_x, win_y_center, win_z),
            material="EMISSIVE_DAYLIGHT_SKY")

        # Curtain panels flanking window — fabric strips just inside
        # the room, hanging from a curtain rod above the trim.
        curtain_x   = WALL_E - 0.18           # 18cm into the room
        curtain_top_z = win_head + 0.10
        curtain_bot_z = win_sill - 0.20       # extends below sill
        curtain_h     = curtain_top_z - curtain_bot_z
        curtain_z_c   = (curtain_top_z + curtain_bot_z) / 2
        curtain_w     = 0.30
        # Side panels (gathered to the sides — typical "drapes pulled
        # back" appearance)
        for side, sgn in [('S', -1), ('N', +1)]:
            cy = win_y_center + sgn * (win_half_w + curtain_w / 2 + 0.03)
            box(f"curtain_E_{side}", (0.04, curtain_w, curtain_h),
                (curtain_x, cy, curtain_z_c),
                material=MAT_CURTAIN)
        # Curtain rod — thin horizontal cylinder spanning the window
        rod_length = 2 * win_half_w + 0.80
        cylinder("curtain_rod_E", 0.012, rod_length,
                 (curtain_x - 0.02, win_y_center, curtain_top_z + 0.05),
                 segments=8,
                 rotation=(90, 0, 0),
                 material=MAT_HANDLE)

        # === WEST WALL (with closet opening) ===
        closet_y_center = 0.0
        closet_half_w   = 1.0   # 2.0m total opening width
        closet_head     = 2.20
        ww_x = WALL_W - WALL_T / 2

        ww_seg_ys = [
            (WALL_S, closet_y_center - closet_half_w),
            (closet_y_center + closet_half_w, WALL_N),
        ]
        for i, (y0, y1) in enumerate(ww_seg_ys):
            seg_w = y1 - y0
            if seg_w <= 0.001:
                continue
            _wall_box(f"wall_W_seg_{i}", (WALL_T, seg_w, H),
                      (ww_x, (y0 + y1) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="west", wall_normal=(+1, 0, 0))
        # Lintel above closet
        above_h = H - closet_head
        _wall_box("wall_W_above_closet",
                  (WALL_T, 2 * closet_half_w, above_h),
                  (ww_x, closet_y_center, closet_head + above_h / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))
        # Closet door frame trim (top + jambs, on interior face)
        box("closet_W_trim_top",
            (0.04, 2 * closet_half_w + 0.06, trim_t),
            (WALL_W + 0.02, closet_y_center, closet_head + trim_t / 2),
            material=MAT_TRIM)
        box("closet_W_trim_S",
            (0.04, trim_t, closet_head + trim_t),
            (WALL_W + 0.02,
             closet_y_center - closet_half_w - trim_t / 2,
             (closet_head + trim_t) / 2),
            material=MAT_TRIM)
        box("closet_W_trim_N",
            (0.04, trim_t, closet_head + trim_t),
            (WALL_W + 0.02,
             closet_y_center + closet_half_w + trim_t / 2,
             (closet_head + trim_t) / 2),
            material=MAT_TRIM)
        # Closet doors (closed, flush with interior wall face)
        # Doors face into the room (+X direction = facing_deg=90 since
        # +X corresponds to facing_deg=90 in scene_builder convention).
        _closet_doors_double(
            "closet",
            location=(WALL_W + 0.04, closet_y_center, closet_head / 2),
            size_wh=(2 * closet_half_w, closet_head),
            facing_deg=90,    # facing east (into the room)
            mat_door=MAT_FURNITURE,
            mat_knob=MAT_HANDLE,
        )

        # === BED + NIGHTSTANDS + LAMPS ===
        # Bed pivot at headboard-wall junction. North wall interior is
        # at y=WALL_N=2.25; we put the headboard back 5cm in front of
        # the wall (typical real-world gap).
        bed_pivot = (0.0, WALL_N - 0.05)
        _bed_queen("bed", bed_pivot,
                   facing_deg=180,    # foot extends south (-Y)
                   mat_frame=MAT_FURNITURE,
                   mat_soft=MAT_BED_SOFT)

        # Nightstands at the head end of the bed, flanking it.
        # Bed frame width = 1.65, so half-width = 0.825. Nightstand
        # depth 0.40, width 0.50, height 0.60. Position the nightstand
        # so it sits ~3cm beside the bed and ~5cm from the wall.
        ns_w, ns_d, ns_h = 0.50, 0.40, 0.60
        ns_x_offset = 0.825 + 0.03 + ns_w / 2     # 1.105
        ns_y = WALL_N - 0.05 - ns_d / 2           # 2.00
        for side, sgn in [('W', -1), ('E', +1)]:
            ns_x = sgn * ns_x_offset
            # Body
            box(f"nightstand_{side}_body", (ns_w, ns_d, ns_h),
                (ns_x, ns_y, ns_h / 2),
                material=MAT_FURNITURE)
            # Drawer face — single drawer in the nightstand
            face_t = 0.02
            box(f"nightstand_{side}_drawer",
                (ns_w - 0.06, face_t, 0.18),
                (ns_x, ns_y - ns_d / 2 - face_t / 2, ns_h / 2 + 0.10),
                material=MAT_FURNITURE)
            # Drawer pull (small horizontal cylinder)
            cylinder(f"nightstand_{side}_handle",
                     0.012, 0.08,
                     (ns_x, ns_y - ns_d / 2 - face_t - 0.012,
                      ns_h / 2 + 0.10),
                     segments=8, rotation=(0, -90, 0),
                     material=MAT_HANDLE)
            # Lamp on top of the nightstand
            _table_lamp(f"lamp_{side}",
                        (ns_x, ns_y, ns_h),
                        base_mat=MAT_LAMP_BASE,
                        shade_mat=MAT_LAMP_SHADE,
                        base_height=0.25,
                        shade_height=0.20,
                        shade_radius_top=0.16)

        # === DRESSER ===
        # On south wall, east of the doorway. Dresser depth 0.50.
        dresser_x = +0.6
        dresser_pivot = (dresser_x, WALL_S + 0.05)  # back 5cm from wall
        _dresser_6drawer("dresser", dresser_pivot,
                         facing_deg=0,     # facing north, +Y direction
                         mat_body=MAT_FURNITURE,
                         mat_handle=MAT_HANDLE)

        # === LIGHTING ===

        # Window shaft — warm morning sun from outside the east window,
        # angled into the room and downward. Hits the floor near the
        # foot of the bed for a strong cinematic morning beat.
        spot_light(
            "window_shaft_E",
            energy=1000, color=(1.0, 0.92, 0.78),
            location=(WALL_E + 0.5, win_y_center, 1.7),
            target_location=(-0.5, win_y_center - 0.5, 0),
            cone_deg=22.0, blend=0.30,
        )

        # Ceiling light — single dim warm fixture for general fill.
        # Lower energy than living room (30 vs 60) since bedrooms are
        # intentionally more intimate than public rooms.
        area_light(
            "ceiling_fill",
            energy=30, color=(0.96, 0.92, 0.86),
            location=(0, -0.3, H - 0.05),
            size=(1.5, 1.5),
        )

        # (Bedside lamp point lights are baked into _table_lamp.)

        # === ACTION ZONES ===

        # At bed center — covers "lying in bed", "sitting up in bed",
        # "two-shot in bed" (couple). Position at center of mattress,
        # at mattress-top z.
        # Mattress center y in world: pivot_y - mat_local_y_center
        #   = 2.20 - (0.10 + 2.03/2) = 2.20 - 1.115 = 1.085
        bed_center_y = WALL_N - 0.05 - (0.10 + 2.03 / 2)
        action_zone(
            ac, "bed_main", (0, bed_center_y, 0.55),
            facing_deg=180,    # facing south, the foot of the bed
            archetype_tags=[
                "lying_in_bed", "sitting_on_bed_edge",
                "single_close", "two_shot_seated",
                "intimate_pillow_talk",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=1.0,
        )

        # West side of bed — for "partner sitting on the edge"
        # or "standing beside bed talking down" beats.
        action_zone(
            ac, "bed_west_side", (-0.95, bed_center_y, 0),
            facing_deg=90,     # facing east, toward bed
            archetype_tags=[
                "sitting_on_bed_edge", "standing_over_seated",
                "single_close",
            ],
            valid_yaw_arc=[0, 180],
            footprint_radius=0.4,
        )

        # East side of bed
        action_zone(
            ac, "bed_east_side", (+0.95, bed_center_y, 0),
            facing_deg=270,    # facing west, toward bed
            archetype_tags=[
                "sitting_on_bed_edge", "standing_over_seated",
                "single_close",
            ],
            valid_yaw_arc=[180, 360],
            footprint_radius=0.4,
        )

        # At the dresser — getting dressed, packing, drawer-search
        # beats. The actor stands NORTH of the dresser (which is
        # against the south wall) and faces south to use it.
        action_zone(
            ac, "dresser_zone", (dresser_x, WALL_S + 0.55 + 0.30, 0),
            facing_deg=180,    # facing south, toward the dresser
            archetype_tags=[
                "working_at_furniture", "back_to_camera",
                "single_close", "dressing_packing",
            ],
            valid_yaw_arc=[90, 270],
            footprint_radius=0.5,
        )

        # At the closet — selecting clothes, hanging up jacket.
        action_zone(
            ac, "closet_zone", (-1.6, 0, 0),
            facing_deg=270,    # facing west, toward closet doors
            archetype_tags=[
                "working_at_furniture", "single_close",
                "selecting_outfit",
            ],
            valid_yaw_arc=[180, 360],
            footprint_radius=0.5,
        )

        # Doorway — entry/exit beats, and "blocking the doorway"
        # confrontations.
        action_zone(
            ac, "doorway_zone", (door_x_center, WALL_S + 0.30, 0),
            facing_deg=0,      # facing north, into bedroom
            archetype_tags=[
                "arrival_close", "entrance_reveal", "single_entry",
                "doorway_threshold", "blocking_exit",
            ],
            valid_yaw_arc=[270, 90],
            footprint_radius=0.5,
        )

        # At the window — looking out, contemplative.
        action_zone(
            ac, "window_zone", (+1.5, win_y_center, 0),
            facing_deg=90,     # facing east, toward window
            archetype_tags=[
                "backlit_silhouette", "looking_out",
                "contemplative", "single_dramatic",
            ],
            valid_yaw_arc=[180, 360],
            footprint_radius=0.5,
        )

        # === PROP ATTACHMENT SNAPS ===

        # Nightstand surfaces — water glass, phone, alarm clock, books
        ns_top_z = ns_h
        ac.snap("nightstand_W_top", (-ns_x_offset, ns_y, ns_top_z))
        ac.snap("nightstand_E_top", (+ns_x_offset, ns_y, ns_top_z))

        # Dresser top — jewelry, framed photo, scattered keys
        ac.snap("dresser_top",
                (dresser_x, WALL_S + 0.05 + 0.25, 0.85))

        # Pillow positions (for swapping or removing for "unmade" beats)
        pillow_y = bed_center_y + 2.03 / 2 - 0.30  # near head end
        # Pillow z on top of mattress
        pillow_z = 0.30 + 0.25 + 0.05  # frame + mattress + pillow_half
        ac.snap("bed_pillow_W", (-0.35, pillow_y, pillow_z))
        ac.snap("bed_pillow_E", (+0.35, pillow_y, pillow_z))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -0.75, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 4.50 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -0.75, 1.5))
        ac.snap("anchor_target_wall_north", (0, 2.25, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 0.75, 1.5))
        ac.snap("anchor_target_wall_south", (0, -2.25, 1.5))

        ac.snap("anchor_cam_wall_east", (-0.75, 0, 1.5))
        ac.snap("anchor_target_wall_east", (2.25, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (0.75, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-2.25, 0, 1.5))
