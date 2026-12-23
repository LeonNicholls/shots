"""
standing_sets/house_living_room.py
==================================
Standing set builder for house_living_room.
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


@register_set("house_living_room")
def build_house_living_room():
    """Suburban middle-class living room — 5.5m × 5.0m × 2.7m.

    Layout (origin at floor center):
      - Sofa centered on the SOUTH wall, facing north (+Y).
      - Coffee table directly in front of the sofa.
      - Armchairs flanking east and west, angled inward toward center.
      - TV stand against the NORTH wall, TV mounted above; screen faces
        south toward the seating.
      - Two windows on the EAST wall (afternoon sun source).
      - Doorway entry on the WEST wall, near the south corner so an
        entrant naturally faces the seating area.

    Action zones:
      sofa_main          — primary 1-2 person seated zone on the sofa
      armchair_E         — east armchair (angled toward center)
      armchair_W         — west armchair
      standing_center    — between coffee table and TV (pacing zone)
      doorway_zone       — at the west doorway (entry/exit beats)
      window_zone        — at the east windows (looking out)

    Prop attachment snaps (small dressing items at runtime):
      coffee_table_top   — surface for mugs, books, phone, paperwork
      side_table_E_top   — east side-table surface
      side_table_W_top   — west side-table surface
      sofa_seat_L/C/R    — for throw pillows, blankets, props
      armchair_E_seat / armchair_W_seat — for items on chairs
      tv_screen_anchor   — for swapping screen content
    """
    with AssetCollection("house_living_room") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 5.5     # east-west extent (X)
        D = 5.0     # north-south extent (Y)
        H = 2.7     # ceiling height
        WALL_T = 0.10
        # Wall x-faces in world coords (interior faces of the walls):
        WALL_S = -D / 2
        WALL_N = +D / 2
        WALL_E = +W / 2
        WALL_W = -W / 2

        # === MATERIALS ===
        MAT_FLOOR     = "WOOD_MEDIUM"
        MAT_WALL      = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING   = "WALL_PAINT_OFF_WHITE"
        MAT_TRIM      = "WOOD_DARK"
        MAT_SOFA      = "FABRIC_NEUTRAL"
        MAT_COFFEE    = "WOOD_DARK"
        MAT_SIDE_TBL  = "WOOD_MEDIUM"
        MAT_TV_BODY   = "PLASTIC_BLACK"
        MAT_TV_SCREEN = "EMISSIVE_SCREEN"
        MAT_LAMP_BASE = "PLASTIC_BLACK"
        MAT_LAMP_SHADE = "EMISSIVE_WARM_PRACTICAL"
        MAT_RUG       = "FABRIC_NEUTRAL"

        # === FLOOR ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)

        # === CEILING ===
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL (full, no openings) ===
        # Wall thickness extends OUTWARD from the room (so interior
        # face is at WALL_S, exterior face at WALL_S - WALL_T).
        _wall_box("wall_S", (W, WALL_T, H),
                  (0, WALL_S - WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))

        # === NORTH WALL (full, no openings) ===
        _wall_box("wall_N", (W, WALL_T, H),
                  (0, WALL_N + WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))

        # === EAST WALL (with two windows) ===
        # Window specs: y-center, half-width, sill z, head z
        win_y_centers = (-1.0, +1.0)
        win_half_w    = 0.6     # window is 1.2 m wide
        win_sill      = 0.75
        win_head      = 2.25
        # Wall x-position (interior face at WALL_E)
        ew_x = WALL_E + WALL_T / 2

        # Vertical wall segments: outside the window range, full-height.
        # We split along Y at the window edges. Going from south to
        # north: south-of-w1, between-windows, north-of-w2.
        ew_seg_ys = [
            (WALL_S, win_y_centers[0] - win_half_w),                       # south seg
            (win_y_centers[0] + win_half_w, win_y_centers[1] - win_half_w), # between
            (win_y_centers[1] + win_half_w, WALL_N),                        # north seg
        ]
        for i, (y0, y1) in enumerate(ew_seg_ys):
            seg_w = y1 - y0
            if seg_w <= 0.001:
                continue
            _wall_box(f"wall_E_seg_{i}", (WALL_T, seg_w, H),
                      (ew_x, (y0 + y1) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="east", wall_normal=(-1, 0, 0))

        # Sill panels (below each window) and lintel panels (above).
        for i, yc in enumerate(win_y_centers):
            # Below window
            _wall_box(f"wall_E_below_w{i}", (WALL_T, 2 * win_half_w, win_sill),
                      (ew_x, yc, win_sill / 2),
                      material=MAT_WALL,
                      wall_id="east", wall_normal=(-1, 0, 0))
            # Above window
            above_h = H - win_head
            _wall_box(f"wall_E_above_w{i}", (WALL_T, 2 * win_half_w, above_h),
                      (ew_x, yc, win_head + above_h / 2),
                      material=MAT_WALL,
                      wall_id="east", wall_normal=(-1, 0, 0))

        # Window glass + trim
        # NB: there is intentionally NO glass pane. Domestic windows
        # treated as opaque glass read as framed paintings hung on
        # the wall in the conditioning passes. Instead we leave the
        # window opening as a genuine hole through the wall and
        # place a bright emissive backdrop OUTSIDE — the opening
        # reads as a hot rectangle of sky in beauty pass and as a
        # legitimate depth recess in depth pass. NB2 paints actual
        # exterior detail (clouds, neighboring houses, trees,
        # whatever fits the scene) at styling time.
        for i, yc in enumerate(win_y_centers):
            win_h_total = win_head - win_sill
            win_z = (win_sill + win_head) / 2
            # Trim — top, bottom, left (south), right (north)
            trim_t = 0.03
            box(f"window_E_{i}_trim_top",
                (0.04, 2 * win_half_w + 0.06, trim_t),
                (WALL_E - 0.02, yc, win_head + trim_t / 2),
                material=MAT_TRIM)
            box(f"window_E_{i}_trim_bot",
                (0.04, 2 * win_half_w + 0.06, trim_t),
                (WALL_E - 0.02, yc, win_sill - trim_t / 2),
                material=MAT_TRIM)
            box(f"window_E_{i}_trim_S",
                (0.04, trim_t, win_h_total + 2 * trim_t),
                (WALL_E - 0.02, yc - win_half_w - trim_t / 2, win_z),
                material=MAT_TRIM)
            box(f"window_E_{i}_trim_N",
                (0.04, trim_t, win_h_total + 2 * trim_t),
                (WALL_E - 0.02, yc + win_half_w + trim_t / 2, win_z),
                material=MAT_TRIM)
            # Emissive sky backdrop, 0.5 m past the exterior wall face.
            # Sized larger than the opening so it fills the visible
            # frame at oblique camera angles from inside the room.
            backdrop_x = WALL_E + WALL_T + 0.5
            box(f"window_E_{i}_backdrop",
                (0.02, 2 * win_half_w + 1.0, win_h_total + 1.0),
                (backdrop_x, yc, win_z),
                material="EMISSIVE_DAYLIGHT_SKY")

        # === WEST WALL (with one doorway) ===
        # Door specs
        door_y_center = -1.5
        door_half_w   = 0.45    # 0.9 m wide
        door_head     = 2.10
        ww_x = WALL_W - WALL_T / 2

        # Two vertical wall segments (south and north of door), full height
        ww_seg_ys = [
            (WALL_S, door_y_center - door_half_w),
            (door_y_center + door_half_w, WALL_N),
        ]
        for i, (y0, y1) in enumerate(ww_seg_ys):
            seg_w = y1 - y0
            if seg_w <= 0.001:
                continue
            _wall_box(f"wall_W_seg_{i}", (WALL_T, seg_w, H),
                      (ww_x, (y0 + y1) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="west", wall_normal=(+1, 0, 0))

        # Lintel above the doorway
        above_h = H - door_head
        _wall_box("wall_W_above_door", (WALL_T, 2 * door_half_w, above_h),
                  (ww_x, door_y_center, door_head + above_h / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))

        # Doorway trim — left jamb, right jamb, head
        trim_t = 0.03
        box("doorway_W_trim_S",
            (0.04, trim_t, door_head + trim_t),
            (WALL_W + 0.02, door_y_center - door_half_w - trim_t / 2,
             (door_head + trim_t) / 2),
            material=MAT_TRIM)
        box("doorway_W_trim_N",
            (0.04, trim_t, door_head + trim_t),
            (WALL_W + 0.02, door_y_center + door_half_w + trim_t / 2,
             (door_head + trim_t) / 2),
            material=MAT_TRIM)
        box("doorway_W_trim_top",
            (0.04, 2 * door_half_w + 2 * trim_t, trim_t),
            (WALL_W + 0.02, door_y_center, door_head + trim_t / 2),
            material=MAT_TRIM)

        # === SOFA ===
        # Pivot is at back center of sofa, 5cm gap from south wall.
        sofa_pivot = (0, WALL_S + 0.05, 0)
        _sofa_3seat("sofa", (sofa_pivot[0], sofa_pivot[1]),
                    facing_deg=0, material=MAT_SOFA)

        # === COFFEE TABLE ===
        # In front of sofa with ~40cm knee gap
        coffee_xy = (0, -0.85, 0)
        _coffee_table_rect("coffee_table", coffee_xy,
                           size_xy=(1.2, 0.6), height=0.40,
                           material=MAT_COFFEE)

        # === ARMCHAIRS ===
        # Pivots out beyond the coffee table on each side, angled inward
        # toward room center. East armchair faces SW (240°), west
        # armchair faces SE (120°).
        _armchair("armchair_E", (+1.85, -0.85),
                  facing_deg=240, material=MAT_SOFA)
        _armchair("armchair_W", (-1.85, -0.85),
                  facing_deg=120, material=MAT_SOFA)

        # === SIDE TABLES ===
        # Flanking the sofa, snug against the south wall.
        _side_table_square("side_table_E", (+1.30, -2.20, 0),
                           size=0.50, height=0.55, material=MAT_SIDE_TBL)
        _side_table_square("side_table_W", (-1.30, -2.20, 0),
                           size=0.50, height=0.55, material=MAT_SIDE_TBL)

        # === LAMPS ===
        # On top of side tables. cz argument is the table top z (0.55).
        _table_lamp("lamp_E", (+1.30, -2.20, 0.55),
                    base_mat=MAT_LAMP_BASE, shade_mat=MAT_LAMP_SHADE)
        _table_lamp("lamp_W", (-1.30, -2.20, 0.55),
                    base_mat=MAT_LAMP_BASE, shade_mat=MAT_LAMP_SHADE)

        # === TV STAND + TV ===
        # Stand against north wall, TV faces south (toward seating).
        # facing_deg=180 means TV's local +Y aligns with world -Y.
        tv_stand_xy = (0, WALL_N - 0.45 / 2 - 0.05)
        _tv_with_stand("tv", tv_stand_xy,
                       screen_size_xy=(1.4, 0.85),
                       facing_deg=180,
                       mat_stand=MAT_SIDE_TBL,
                       mat_frame=MAT_TV_BODY,
                       mat_screen=MAT_TV_SCREEN)

        # === RUG ===
        # Centered between sofa front and coffee table front, sized to
        # cover the seating zone.
        _rug_rect("rug", (0, -1.0, 0), size_xy=(4.0, 2.5),
                  material=MAT_RUG)

        # === LIGHTING ===

        # 1. Window shafts — strong directional warm afternoon sun
        #    coming through each east window, casting visible cones
        #    onto the floor and west wall. Same approach as warehouse:
        #    shaft body is prompt-time info, geometry is floor impact.
        warm_sun = (1.0, 0.92, 0.78)
        for i, yc in enumerate(win_y_centers):
            spot_light(
                f"window_shaft_E_{i}",
                energy=1200, color=warm_sun,
                location=(+W / 2 + 0.5, yc, 1.7),
                # Aim down and into the room (target points west and low)
                target_location=(-1.0, yc - 0.5, 0),
                cone_deg=22.0, blend=0.30,
            )

        # 2. Ceiling fill — soft warm overall room illumination so
        #    cameras pointing at non-sunlit surfaces aren't black.
        area_light(
            "ceiling_fill",
            energy=60, color=(0.96, 0.92, 0.86),
            location=(0, 0, H - 0.05),
            size=(2.0, 2.0),
        )

        # 3. TV light wash — small area light in front of the TV
        #    pointing south. Creates the characteristic blue glow on
        #    sofa-watcher's faces and adds key/fill conditioning info
        #    for "TV on" beats.
        area_light(
            "tv_wash",
            energy=40, color=(0.55, 0.70, 0.95),
            location=(0, WALL_N - 0.6, 1.0),
            size=(1.4, 0.85),
            # Default rotation (0,0,0) emits down. We want -Y. Rotate
            # -90 around X so local -Z points to world -Y.
            rotation_deg=(-90, 0, 0),
        )

        # (Practical lamp point-lights are baked into _table_lamp above.)

        # === ACTION ZONES ===
        # facing_deg follows scene_builder convention: 0°=+Y, 90°=+X CW.

        action_zone(
            ac, "sofa_main", (0, WALL_S + 0.55, 0.50),
            facing_deg=0,    # facing north (toward TV)
            archetype_tags=[
                "face_to_face_OTS_2P", "single_close",
                "listening_seated", "two_shot_seated",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=1.2,
        )

        action_zone(
            ac, "armchair_E", (+1.85, -0.85, 0.50),
            facing_deg=240,  # facing SW (toward sofa-coffee-table center)
            archetype_tags=[
                "face_to_face_OTS_2P", "standing_over_seated",
                "single_close", "listening_seated",
            ],
            valid_yaw_arc=[60, 300],
            footprint_radius=0.7,
        )

        action_zone(
            ac, "armchair_W", (-1.85, -0.85, 0.50),
            facing_deg=120,  # facing SE
            archetype_tags=[
                "face_to_face_OTS_2P", "standing_over_seated",
                "single_close", "listening_seated",
            ],
            valid_yaw_arc=[-120, 120],
            footprint_radius=0.7,
        )

        action_zone(
            ac, "standing_center", (0, +0.4, 0),
            facing_deg=180,  # facing south, toward sofa
            archetype_tags=[
                "standing_over_seated", "single_dramatic",
                "pacing", "confrontation_standing",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.7,
        )

        action_zone(
            ac, "doorway_zone", (WALL_W + 0.3, door_y_center, 0),
            facing_deg=90,  # facing east, into the room
            archetype_tags=[
                "arrival_close", "entrance_reveal", "single_entry",
                "doorway_threshold",
            ],
            valid_yaw_arc=[0, 180],
            footprint_radius=0.6,
        )

        action_zone(
            ac, "window_zone", (+1.85, +1.0, 0),
            facing_deg=90,  # facing east, looking out the window
            archetype_tags=[
                "backlit_silhouette", "single_dramatic",
                "looking_out", "contemplative",
            ],
            valid_yaw_arc=[180, 360],
            footprint_radius=0.5,
        )

        # === PROP ATTACHMENT SNAPS ===

        # Surfaces for runtime dressing
        ac.snap("coffee_table_top",  (0, -0.85, 0.40))
        ac.snap("side_table_E_top",  (+1.30, -2.20, 0.55))
        ac.snap("side_table_W_top",  (-1.30, -2.20, 0.55))

        # Sofa seat positions (for throw pillows, props, etc.)
        ac.snap("sofa_seat_L", (-0.60, WALL_S + 0.05 + 0.475, 0.35))
        ac.snap("sofa_seat_C", (0,     WALL_S + 0.05 + 0.475, 0.35))
        ac.snap("sofa_seat_R", (+0.60, WALL_S + 0.05 + 0.475, 0.35))

        # Armchair seat positions
        ac.snap("armchair_E_seat", (+1.85, -0.85, 0.35))
        ac.snap("armchair_W_seat", (-1.85, -0.85, 0.35))

        # TV screen anchor — for replacing screen content via styling
        # (e.g. "screen shows a paused news broadcast")
        ac.snap("tv_screen_anchor",
                (0, WALL_N - 0.45 + 0.04, 0.50 + 0.05 + 0.85 / 2))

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
