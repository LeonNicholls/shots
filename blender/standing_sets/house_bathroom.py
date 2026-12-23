"""
standing_sets/house_bathroom.py
===============================
Standing set builder for house_bathroom.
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


@register_set("house_bathroom")
def build_house_bathroom():
    """Residential bathroom — 2.5m × 3.0m × 2.7m, long axis north-south.

    Three-fixture layout: alcove bathtub on west wall, vanity with
    mirror on north wall (the cinematic anchor), floor-mount toilet
    on east wall (south end). Door on south wall, offset to the west
    side. Small high window on east wall above toilet for ventilation
    cue and a daylight shaft.

    The mirror over the vanity is the signature element. The "mirror
    two-shot" — character on one side of the room, reflection on the
    other — is the iconic bathroom beat (post-confrontation
    self-examination, makeup application before a difficult dinner,
    splashing water on the face after crying). NB2 reads the
    METAL_BRUSHED_STEEL panel above the vanity in bathroom-prompt
    context as a mirror and paints reflections accordingly.

    Layout (origin at floor center):
      - Door:    south wall, x=-0.50 (west side)
      - Bathtub: west wall, centered y=0 (extends y=-0.75 to +0.75)
      - Vanity:  north wall, centered x=0
      - Mirror:  north wall above vanity, centered x=0
      - Toilet:  east wall, y=-0.40 (south end)
      - Window:  east wall above toilet, small frosted-style

    Action zones:
      mirror_zone        — at vanity, facing the mirror (north)
      toilet_seated_zone — sitting on toilet seat
      bathtub_zone       — kneeling beside the bathtub
      door_zone          — at the entry door
    """
    with AssetCollection("house_bathroom") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 2.5
        D = 3.0
        H = 2.7
        WALL_T = 0.10
        WALL_S = -D / 2
        WALL_N = +D / 2
        WALL_E = +W / 2
        WALL_W = -W / 2

        # Door — south wall, west side
        DOOR_X = -0.50
        DOOR_W = 0.85
        DOOR_H = 2.10

        # Window — east wall, above toilet
        WIN_Y_CENTER = -0.40
        WIN_W        = 0.60
        WIN_SILL     = 1.60
        WIN_HEAD     = 2.30

        # === MATERIALS ===
        MAT_FLOOR        = "STONE_COUNTER_LIGHT"   # white tile
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_TRIM         = "WOOD_DARK"
        MAT_PORCELAIN    = "STONE_COUNTER_LIGHT"   # tubs, toilets
        MAT_VANITY_BASE  = "WOOD_DARK"
        MAT_VANITY_TOP   = "STONE_COUNTER_LIGHT"
        MAT_FAUCET       = "METAL_BRUSHED_STEEL"
        MAT_MIRROR       = "METAL_BRUSHED_STEEL"
        MAT_MIRROR_FRAME = "WOOD_DARK"
        MAT_DOOR         = "WOOD_DARK"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"
        MAT_LIGHT_BODY   = "PLASTIC_BLACK"
        MAT_LIGHT_EMIT   = "EMISSIVE_WARM_PRACTICAL"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL (door opening at x=DOOR_X) ===
        d_half = DOOR_W / 2
        for side, (x0, x1) in [
            ('W', (WALL_W, DOOR_X - d_half)),
            ('E', (DOOR_X + d_half, WALL_E)),
        ]:
            seg_w = x1 - x0
            if seg_w <= 0.001:
                continue
            _wall_box(f"wall_S_{side}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_S - WALL_T / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="south", wall_normal=(0, +1, 0))
        # Lintel above door
        lintel_h = H - DOOR_H
        _wall_box("wall_S_above_door",
                  (DOOR_W, WALL_T, lintel_h),
                  (DOOR_X, WALL_S - WALL_T / 2, DOOR_H + lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))

        # === NORTH WALL (full, no openings — vanity wall) ===
        _wall_box("wall_N", (W, WALL_T, H),
                  (0, WALL_N + WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))

        # === WEST WALL (full, no openings — bathtub wall) ===
        _wall_box("wall_W", (WALL_T, D, H),
                  (WALL_W - WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))

        # === EAST WALL (small window opening above toilet) ===
        win_half = WIN_W / 2
        for side, (y0, y1) in [
            ('S', (WALL_S, WIN_Y_CENTER - win_half)),
            ('N', (WIN_Y_CENTER + win_half, WALL_N)),
        ]:
            seg_w = y1 - y0
            if seg_w <= 0.001:
                continue
            _wall_box(f"wall_E_{side}", (WALL_T, seg_w, H),
                      (WALL_E + WALL_T / 2, (y0 + y1) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="east", wall_normal=(-1, 0, 0))
        # Below window (sill area)
        _wall_box("wall_E_below_win", (WALL_T, WIN_W, WIN_SILL),
                  (WALL_E + WALL_T / 2, WIN_Y_CENTER, WIN_SILL / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))
        # Above window
        win_above_h = H - WIN_HEAD
        _wall_box("wall_E_above_win", (WALL_T, WIN_W, win_above_h),
                  (WALL_E + WALL_T / 2, WIN_Y_CENTER,
                   WIN_HEAD + win_above_h / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))
        # Daylight backdrop beyond window
        backdrop_x = WALL_E + WALL_T + 0.5
        box("win_E_backdrop",
            (0.02, WIN_W + 0.4, WIN_HEAD - WIN_SILL + 0.4),
            (backdrop_x, WIN_Y_CENTER, (WIN_SILL + WIN_HEAD) / 2),
            material="EMISSIVE_DAYLIGHT_SKY")
        # Window trim (interior face)
        trim_t = 0.03
        # Top trim
        box("win_E_trim_top",
            (0.04, WIN_W + 0.06, trim_t),
            (WALL_E - 0.02, WIN_Y_CENTER, WIN_HEAD + trim_t / 2),
            material=MAT_TRIM)
        # Sill
        box("win_E_sill",
            (0.08, WIN_W + 0.10, 0.04),
            (WALL_E - 0.04, WIN_Y_CENTER, WIN_SILL - 0.02),
            material=MAT_TRIM)
        # Side trims
        for side, y_off in [('S', -1), ('N', +1)]:
            box(f"win_E_trim_{side}",
                (0.04, trim_t, WIN_HEAD - WIN_SILL + trim_t),
                (WALL_E - 0.02,
                 WIN_Y_CENTER + y_off * (win_half + trim_t / 2),
                 (WIN_SILL + WIN_HEAD) / 2),
                material=MAT_TRIM)

        # === DOOR (closed, on south wall) ===
        _interior_door_closed(
            "bath_entry_door",
            location=(DOOR_X, WALL_S, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=0,    # faces north (into the bathroom)
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === BATHTUB (alcove on west wall) ===
        _bathtub_alcove(
            "bathtub",
            pivot_xy=(WALL_W, 0),
            facing_deg=90,    # faces east, into room
            length=1.50,
            width=0.75,
            height=0.55,
            mat_porcelain=MAT_PORCELAIN,
            mat_faucet=MAT_FAUCET,
        )

        # === TOILET (east wall, near south end) ===
        TOILET_Y = -0.40
        _toilet_floor_mount(
            "toilet",
            pivot_xy=(WALL_E, TOILET_Y),
            facing_deg=270,    # faces west, into room
            mat_porcelain=MAT_PORCELAIN,
        )

        # === VANITY + SINK + MIRROR (north wall) ===
        VANITY_W        = 0.90    # along X (east-west)
        VANITY_D        = 0.50    # along Y (depth from wall)
        VANITY_H        = 0.85    # countertop top z
        VANITY_X        = 0.0
        VANITY_Y_CENTER = WALL_N - VANITY_D / 2

        # Cabinet base
        box("vanity_base",
            (VANITY_W, VANITY_D, VANITY_H - 0.04),
            (VANITY_X, VANITY_Y_CENTER, (VANITY_H - 0.04) / 2),
            material=MAT_VANITY_BASE)
        # Counter top (slight overhang on the front)
        box("vanity_top",
            (VANITY_W + 0.04, VANITY_D + 0.02, 0.04),
            (VANITY_X, VANITY_Y_CENTER, VANITY_H - 0.02),
            material=MAT_VANITY_TOP)

        # Vessel sink basin — cylindrical bowl sitting on top of the
        # counter (modern design, easier to model than a recessed
        # undermount basin without boolean ops)
        BASIN_R = 0.18
        BASIN_H = 0.10
        cylinder("basin", BASIN_R, BASIN_H,
                 (VANITY_X, VANITY_Y_CENTER, VANITY_H + BASIN_H / 2),
                 segments=24,
                 material=MAT_VANITY_TOP)

        # Faucet — vertical column behind the basin (cylinder primitives
        # are Z-axis only, so a vertical column with a sphere handle on
        # top is the cleanest cue; NB2 paints the spout from prompt)
        FAUCET_BASE_Y = VANITY_Y_CENTER + VANITY_D / 4
        cylinder("faucet_body", 0.025, 0.30,
                 (VANITY_X, FAUCET_BASE_Y, VANITY_H + 0.15),
                 segments=12,
                 material=MAT_FAUCET)
        sphere("faucet_handle", 0.03,
               (VANITY_X, FAUCET_BASE_Y, VANITY_H + 0.32),
               material=MAT_FAUCET)

        # Mirror above vanity — METAL_BRUSHED_STEEL surface in a wood
        # frame. The brushed-steel material reads as "reflective panel"
        # in the structural pass; bathroom prompt context drives NB2 to
        # paint actual reflections.
        MIRROR_W       = 0.70
        MIRROR_H       = 0.90
        MIRROR_T       = 0.02
        MIRROR_FRAME_T = 0.04
        MIRROR_Z       = VANITY_H + 0.20 + MIRROR_H / 2  # 20cm gap above counter
        mirror_y       = WALL_N - MIRROR_T / 2 - 0.001
        # Mirror surface
        box("mirror_surface",
            (MIRROR_W, MIRROR_T, MIRROR_H),
            (VANITY_X, mirror_y, MIRROR_Z),
            material=MAT_MIRROR)
        # Frame (thin border on 4 sides)
        for side in ('top', 'bot', 'L', 'R'):
            if side == 'top':
                fw, fh = MIRROR_W + 2 * MIRROR_FRAME_T, MIRROR_FRAME_T
                fx_off = 0
                fz = MIRROR_Z + MIRROR_H / 2 + MIRROR_FRAME_T / 2
            elif side == 'bot':
                fw, fh = MIRROR_W + 2 * MIRROR_FRAME_T, MIRROR_FRAME_T
                fx_off = 0
                fz = MIRROR_Z - MIRROR_H / 2 - MIRROR_FRAME_T / 2
            elif side == 'L':
                fw, fh = MIRROR_FRAME_T, MIRROR_H
                fx_off = -(MIRROR_W / 2 + MIRROR_FRAME_T / 2)
                fz = MIRROR_Z
            else:  # 'R'
                fw, fh = MIRROR_FRAME_T, MIRROR_H
                fx_off = +(MIRROR_W / 2 + MIRROR_FRAME_T / 2)
                fz = MIRROR_Z
            box(f"mirror_frame_{side}",
                (fw, MIRROR_T + 0.01, fh),
                (VANITY_X + fx_off, mirror_y, fz),
                material=MAT_MIRROR_FRAME)

        # === WALL SCONCES (flanking mirror) ===
        # Two warm sconces just outside the mirror frame for atmospheric
        # uplight and face illumination. Classic vanity-light placement.
        for side, x_off in [('L', -1), ('R', +1)]:
            _wall_sconce(
                f"sconce_{side}",
                location=(VANITY_X + x_off * (MIRROR_W / 2 + 0.20),
                          WALL_N, MIRROR_Z),
                facing_deg=180,    # faces south (into bathroom)
                mat_body=MAT_LIGHT_BODY,
                mat_emit=MAT_LIGHT_EMIT,
            )

        # === TOWEL RACK (east wall, between toilet and door) ===
        # Horizontal bar with brackets on each end
        TOWEL_Y = -1.00
        TOWEL_Z = 1.20
        box("towel_rack",
            (0.04, 0.50, 0.04),
            (WALL_E - 0.05, TOWEL_Y, TOWEL_Z),
            material=MAT_FAUCET)
        for end, y_off in [('S', -0.25), ('N', +0.25)]:
            box(f"towel_rack_bracket_{end}",
                (0.06, 0.04, 0.10),
                (WALL_E - 0.04, TOWEL_Y + y_off, TOWEL_Z),
                material=MAT_FAUCET)

        # === LIGHTING ===
        # Single warm ceiling can in center of bathroom for general fill
        _recessed_can(
            "ceiling_can", (0, 0), ceiling_z=H,
            housing_mat=MAT_LIGHT_BODY,
            emissive_mat=MAT_LIGHT_EMIT,
            light_color=(1.0, 0.92, 0.78),
            light_energy=80,
        )

        # Daylight shaft from window — small, since window is small
        spot_light(
            "win_shaft",
            energy=200,
            color=(1.0, 0.95, 0.85),
            location=(WALL_E + 1.0, WIN_Y_CENTER, 2.0),
            target_location=(0.5, WIN_Y_CENTER, 0.8),
            cone_deg=60.0, blend=0.4,
        )

        # === ACTION ZONES ===

        # mirror_zone — standing at the vanity, facing the mirror.
        # Position is 0.40m south of the vanity counter (15cm gap
        # from the user's body to the vanity edge), giving a 0.65m
        # mirror distance — typical "leaning over the sink" stance.
        action_zone(
            ac, "mirror_zone",
            (VANITY_X, VANITY_Y_CENTER - 0.40, 0),
            facing_deg=0,    # facing north toward mirror
            archetype_tags=[
                "single_close", "mirror_reflection",
                "single_intimate", "self_examination",
                "looking_in_mirror", "splashing_face",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # toilet_seated_zone — sitting on the toilet seat.
        # Toilet bowl center at world x = +0.90 (computed: pivot
        # x=+1.25, bowl extends back-to-front from local y=0.20 to
        # 0.50, center at local y=0.35; with facing_deg=270, world
        # x = 1.25 - 0.35 = 0.90).
        action_zone(
            ac, "toilet_seated_zone", (+0.90, TOILET_Y, 0.45),
            facing_deg=270,    # facing west, into the room
            archetype_tags=[
                "single_seated", "single_intimate",
                "phone_call_seated", "crying_alone",
                "sickness_seated", "private_moment_seated",
            ],
            valid_yaw_arc=[180, 360],
            footprint_radius=0.6,
        )

        # bathtub_zone — kneeling beside the bathtub on the floor
        # (washing someone, scrubbing, crime-scene kneel, etc.).
        # Inside-tub beats place character manually at z>0.
        action_zone(
            ac, "bathtub_zone", (-0.30, 0, 0),
            facing_deg=270,    # facing west toward the tub
            archetype_tags=[
                "single_kneeling", "bathing_someone",
                "scrubbing_seated", "child_bath",
                "crime_scene_kneeling",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.6,
        )

        # door_zone — at the entry door, just inside the bathroom
        action_zone(
            ac, "door_zone",
            (DOOR_X, WALL_S + 0.40, 0),
            facing_deg=0,    # facing north into the room
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "interrupting_intimate", "discovering_alone",
                "blocking_exit",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("vanity_top_C",
                (VANITY_X, VANITY_Y_CENTER, VANITY_H))
        ac.snap("vanity_top_L",
                (VANITY_X - VANITY_W / 2 + 0.10,
                 VANITY_Y_CENTER, VANITY_H))
        ac.snap("vanity_top_R",
                (VANITY_X + VANITY_W / 2 - 0.10,
                 VANITY_Y_CENTER, VANITY_H))
        ac.snap("toilet_seat_top",
                (+0.90, TOILET_Y, 0.45))
        ac.snap("bathtub_rim_C",
                (-0.85, 0, 0.55))
        ac.snap("towel_rack_anchor",
                (WALL_E - 0.05, TOWEL_Y, TOWEL_Z))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -0.49, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 3.00 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -0.49, 1.5))
        ac.snap("anchor_target_wall_north", (0, 1.50, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 0.49, 1.5))
        ac.snap("anchor_target_wall_south", (0, -1.50, 1.5))

        ac.snap("anchor_cam_wall_east", (-0.41, 0, 1.5))
        ac.snap("anchor_target_wall_east", (1.25, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (0.41, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-1.25, 0, 1.5))
