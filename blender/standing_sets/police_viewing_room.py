"""
standing_sets/police_viewing_room.py
====================================
Standing set builder for police_viewing_room.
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


@register_set("police_viewing_room")
def build_police_viewing_room():
    """Police viewing room (observation room) — 3.0m × 2.5m × 2.7m.
    The dim closet-sized space adjacent to an interrogation room
    where other detectives, attorneys, parents, etc. observe through
    the one-way mirror. Pairs cinematically with police_interrogation_room
    as a SEPARATE self-contained set (scripts pick one per shot;
    cross-room sequences cut between the two at edit time).

    Layout (origin at floor center, looking south toward mirror):
      - Mirror window: south wall, 2.0m × 1.4m (matches interrogation
        mirror geometry exactly so the two sets read as the same
        physical mirror). Sill 0.85, head 2.25, centered.
      - 2 observer chairs side-by-side facing south at y=+0.5,
        x=±0.5. The canonical "two observers watching" composition.
      - Door: north wall, centered. Observers enter with their back
        to the mirror, walk south to chairs.
      - Single dim ceiling can (energy 50) — viewing rooms are kept
        DARK to minimize reflections in the glass that could alert
        the suspect on the other side.
      - Carpeted floor (sound-dampening, light-absorbing).

    Mirror handling — INVERTED from interrogation_room:
      The interrogation room uses a METAL_BRUSHED_STEEL panel which
      NB2 paints as a mirror surface. Here the SAME wall is a
      TRANSPARENT WINDOW from the observer side, so the model is:
        - Wall opening (no panel) at the same x/z extent as the
          interrogation room mirror
        - STEEL_GREY_DARK frame around the opening
        - EMISSIVE_FLUORESCENT backdrop south of the wall, providing
          the "bright interrogation room beyond" glow
      NB2 paints the actual transparent glass + suspect/table scene
      visible through the window from prompt context. The structural
      cue is "glass window into a bright lit room" — different from
      the "metal panel" cue on the interrogation side.

    Action zones (4):
      observer_seat_W_zone — west chair, watching through glass
      observer_seat_E_zone — east chair, watching through glass
      at_mirror_zone       — standing close to glass, hand-on-glass,
                             intent gaze; the "studying the suspect"
                             pose
      door_zone            — entering/leaving the observation room
    """
    with AssetCollection("police_viewing_room") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 3.0
        D = 2.5
        H = 2.7
        WALL_T = 0.10
        WALL_S = -D / 2    # -1.25
        WALL_N = +D / 2    # +1.25
        WALL_E = +W / 2    # +1.5
        WALL_W = -W / 2    # -1.5

        # Door (north wall, centered)
        DOOR_X = 0.0
        DOOR_W = 0.85
        DOOR_H = 2.10

        # Mirror window (south wall, matches interrogation_room geometry)
        MIRROR_W    = 2.0
        MIRROR_H    = 1.4
        MIRROR_SILL = 0.85
        MIRROR_HEAD = 2.25
        m_x_west = -MIRROR_W / 2     # -1.0
        m_x_east = +MIRROR_W / 2     # +1.0
        mirror_z_center = (MIRROR_SILL + MIRROR_HEAD) / 2

        # Observer chairs (side-by-side, facing south)
        CHAIR_S   = 0.45
        CHAIR_SH  = 0.45
        CHAIR_BH  = 0.50
        CHAIR_W_X = -0.50
        CHAIR_E_X = +0.50
        CHAIR_Y   = +0.50

        # === MATERIALS ===
        MAT_FLOOR        = "CARPET_DARK"
        MAT_WALL         = "WALL_PAINT_INSTITUTIONAL_GREEN"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_TRIM         = "STEEL_GREY_DARK"
        MAT_DOOR         = "WOOD_DARK"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"
        MAT_CHAIR_FRAME  = "STEEL_GREY_DARK"
        MAT_CHAIR_SEAT   = "FABRIC_NEUTRAL"
        MAT_MIRROR_FRAME = "STEEL_GREY_DARK"
        MAT_LIGHT_BODY   = "PLASTIC_BLACK"
        MAT_LIGHT_EMIT   = "EMISSIVE_WARM_PRACTICAL"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL (with mirror window opening) ===
        # West of mirror
        seg_w_west = m_x_west - WALL_W
        _wall_box("wall_S_W", (seg_w_west, WALL_T, H),
                  ((WALL_W + m_x_west) / 2,
                   WALL_S - WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))
        # East of mirror
        seg_w_east = WALL_E - m_x_east
        _wall_box("wall_S_E", (seg_w_east, WALL_T, H),
                  ((m_x_east + WALL_E) / 2,
                   WALL_S - WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))
        # Below mirror (kick wall)
        _wall_box("wall_S_below_mirror",
                  (MIRROR_W, WALL_T, MIRROR_SILL),
                  (0, WALL_S - WALL_T / 2, MIRROR_SILL / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))
        # Above mirror (top frame area)
        s_above_h = H - MIRROR_HEAD
        _wall_box("wall_S_above_mirror",
                  (MIRROR_W, WALL_T, s_above_h),
                  (0, WALL_S - WALL_T / 2,
                   MIRROR_HEAD + s_above_h / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))

        # Backdrop beyond the mirror — bright emissive panel
        # suggesting the lit interrogation room visible through the
        # one-way glass. NB2 paints actual scene from prompt context.
        backdrop_y = WALL_S - WALL_T - 0.5
        box("interrogation_backdrop",
            (MIRROR_W + 0.4, 0.02, MIRROR_H + 0.4),
            (0, backdrop_y, mirror_z_center),
            material="EMISSIVE_FLUORESCENT")

        # Mirror frame on the interior (viewing-room) face
        frame_t = 0.04
        frame_y = WALL_S - 0.015
        # Top frame
        box("mirror_frame_top",
            (MIRROR_W + 2 * frame_t, 0.03, frame_t),
            (0, frame_y, MIRROR_HEAD + frame_t / 2),
            material=MAT_MIRROR_FRAME)
        # Bottom frame
        box("mirror_frame_bot",
            (MIRROR_W + 2 * frame_t, 0.03, frame_t),
            (0, frame_y, MIRROR_SILL - frame_t / 2),
            material=MAT_MIRROR_FRAME)
        # Left frame
        box("mirror_frame_L",
            (frame_t, 0.03, MIRROR_H),
            (-MIRROR_W / 2 - frame_t / 2, frame_y, mirror_z_center),
            material=MAT_MIRROR_FRAME)
        # Right frame
        box("mirror_frame_R",
            (frame_t, 0.03, MIRROR_H),
            (+MIRROR_W / 2 + frame_t / 2, frame_y, mirror_z_center),
            material=MAT_MIRROR_FRAME)

        # === NORTH WALL (door at center) ===
        d_half = DOOR_W / 2
        for side, (x0, x1) in [
            ('W', (WALL_W, DOOR_X - d_half)),
            ('E', (DOOR_X + d_half, WALL_E)),
        ]:
            seg_w = x1 - x0
            if seg_w <= 0.001:
                continue
            _wall_box(f"wall_N_{side}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_N + WALL_T / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="north", wall_normal=(0, -1, 0))
        # Lintel above door
        n_lintel_h = H - DOOR_H
        _wall_box("wall_N_above_door",
                  (DOOR_W, WALL_T, n_lintel_h),
                  (DOOR_X, WALL_N + WALL_T / 2,
                   DOOR_H + n_lintel_h / 2),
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

        # === DOOR (closed, north wall) ===
        _interior_door_closed(
            "viewing_door",
            location=(DOOR_X, WALL_N, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=180,    # faces south, into the room
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === OBSERVER CHAIRS (side-by-side, facing south) ===
        _dining_chair(
            "chair_W",
            seat_center_xy=(CHAIR_W_X, CHAIR_Y),
            facing_deg=180,    # facing south, toward mirror
            mat_frame=MAT_CHAIR_FRAME,
            mat_seat=MAT_CHAIR_SEAT,
            seat_size_xy=(CHAIR_S, CHAIR_S),
            seat_height=CHAIR_SH,
            back_height=CHAIR_BH,
        )
        _dining_chair(
            "chair_E",
            seat_center_xy=(CHAIR_E_X, CHAIR_Y),
            facing_deg=180,
            mat_frame=MAT_CHAIR_FRAME,
            mat_seat=MAT_CHAIR_SEAT,
            seat_size_xy=(CHAIR_S, CHAIR_S),
            seat_height=CHAIR_SH,
            back_height=CHAIR_BH,
        )

        # === LIGHTING ===
        # Single DIM ceiling can — viewing rooms are deliberately
        # kept dark to minimize reflections in the one-way glass.
        # Energy 50 is much lower than typical residential (70) or
        # office (300+) values.
        _recessed_can(
            "can_C", (0, +0.40), ceiling_z=H,
            housing_mat=MAT_LIGHT_BODY,
            emissive_mat=MAT_LIGHT_EMIT,
            light_color=(1.0, 0.85, 0.65),    # warm dim
            light_energy=50,
        )

        # === ACTION ZONES ===

        # observer_seat_W_zone — west chair, watching through glass
        action_zone(
            ac, "observer_seat_W_zone",
            (CHAIR_W_X, CHAIR_Y, CHAIR_SH),
            facing_deg=180,
            archetype_tags=[
                "single_seated", "watching_through_glass",
                "observer_position", "captain_observing",
                "DA_observing", "parent_watching_child",
                "two_shot_seated_observers",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # observer_seat_E_zone — east chair, watching through glass
        action_zone(
            ac, "observer_seat_E_zone",
            (CHAIR_E_X, CHAIR_Y, CHAIR_SH),
            facing_deg=180,
            archetype_tags=[
                "single_seated", "watching_through_glass",
                "observer_position", "second_observer",
                "two_shot_seated_observers",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # at_mirror_zone — standing close to the glass, intent gaze.
        # The "hand-on-mirror, studying the suspect" pose.
        action_zone(
            ac, "at_mirror_zone",
            (0, -0.85, 0),
            facing_deg=180,    # facing south, toward mirror
            archetype_tags=[
                "single_close", "intently_watching",
                "hand_on_glass", "leaning_into_mirror",
                "studying_suspect", "back_to_observers",
                "between_observer_chairs",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # door_zone — at the door (entering/leaving)
        action_zone(
            ac, "door_zone",
            (0, WALL_N - 0.60, 0),
            facing_deg=180,    # facing south, into the room
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "entering_observation", "leaving_observation",
                "summoned_to_viewing", "interrupting_meeting",
                "behind_observers",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("chair_W_seat", (CHAIR_W_X, CHAIR_Y, CHAIR_SH))
        ac.snap("chair_E_seat", (CHAIR_E_X, CHAIR_Y, CHAIR_SH))
        ac.snap("mirror_C", (0, WALL_S, mirror_z_center))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -0.41, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 2.50 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -0.41, 1.5))
        ac.snap("anchor_target_wall_north", (0, 1.25, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 0.41, 1.5))
        ac.snap("anchor_target_wall_south", (0, -1.25, 1.5))

        ac.snap("anchor_cam_wall_east", (-0.49, 0, 1.5))
        ac.snap("anchor_target_wall_east", (1.50, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (0.49, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-1.50, 0, 1.5))
