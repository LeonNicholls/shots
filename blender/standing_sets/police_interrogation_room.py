"""
standing_sets/police_interrogation_room.py
==========================================
Standing set builder for police_interrogation_room.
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


@register_set("police_interrogation_room")
def build_police_interrogation_room():
    """Police interrogation room — 3.0m × 3.5m × 2.7m. Intentionally
    small and oppressive. The signature one-way mirror covers most
    of the north wall; suspect sits facing it (so viewing-room
    observers see suspect's face), detective sits with their back
    to the mirror across the table. Single overhead fluorescent
    fixture provides harsh institutional lighting.

    Layout (origin at floor center, looking north toward mirror):
      - Table: 0.7m × 1.2m × 0.75m, centered, long axis N-S
      - Suspect chair: south end of table, FACING NORTH (toward mirror)
      - Detective chair: north end of table, FACING SOUTH (back to
        mirror, eyes on suspect)
      - One-way mirror: north wall, 2.0m × 1.4m, METAL_BRUSHED_STEEL
        panel + STEEL_GREY_DARK frame, mounted at sill z=0.85, head
        z=2.25; centered horizontally
      - Door: east wall, north portion (y=+1.0) — near the detective
        end. Detective enters dramatically; suspect is already
        seated and cuffed (suspect doesn't see who comes in)
      - Single ceiling fluorescent panel directly above table
      - Walls: institutional green; floor: pale linoleum

    Mirror finding (carried from house_bathroom validation): NB2
    paints mirror SURFACES correctly (treating the brushed metal
    panel as glass) but does NOT raytrace reflections — reflection
    content is hallucinated. For the iconic "view through the
    mirror from the viewing room" shot, the camera must be POSITIONED
    in the adjacent viewing room set (Wave 2 next-up); cameras inside
    the interrogation room framing the mirror straight-on will
    produce unreliable mirror content. Actor-at-mirror beats (suspect
    examining their own reflection) work because the actor dominates
    the frame and prompted reflection content is plausible.

    Action zones (5):
      suspect_seat_zone        — at suspect chair, facing mirror
      detective_seat_zone      — at detective chair, facing suspect
      standing_over_table_zone — east of table, leaning over (the
                                 "intimidation" stance from the side)
      door_zone                — at the door (entering/leaving)
      back_corner_zone         — SW corner, silent-observer position
                                 for good cop / bad cop beats

    The standing_over_table_zone is positioned EAST of the table
    (not at the detective chair) so it represents a distinct pose
    from "stood up from chair". A detective there is invading the
    suspect's space from the side rather than across the table —
    different blocking from the detective_seat_zone.
    """
    with AssetCollection("police_interrogation_room") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 3.0
        D = 3.5
        H = 2.7
        WALL_T = 0.10
        WALL_S = -D / 2    # -1.75
        WALL_N = +D / 2    # +1.75
        WALL_E = +W / 2    # +1.5
        WALL_W = -W / 2    # -1.5

        # Door (east wall, north portion — near detective end)
        DOOR_Y = +1.0
        DOOR_W = 0.85
        DOOR_H = 2.10

        # Table (small, centered)
        TABLE_W   = 0.70    # along X
        TABLE_L   = 1.20    # along Y
        TABLE_H   = 0.75

        # Chairs
        CHAIR_S   = 0.45
        CHAIR_SH  = 0.45
        CHAIR_BH  = 0.50

        # Suspect chair: south of table south edge
        SUSPECT_Y = -(TABLE_L / 2 + CHAIR_S / 2 + 0.10)    # -0.925
        # Detective chair: north of table north edge
        DETECTIVE_Y = +(TABLE_L / 2 + CHAIR_S / 2 + 0.10)    # +0.925

        # One-way mirror (north wall, mounted on interior face)
        MIRROR_W    = 2.0
        MIRROR_H    = 1.4
        MIRROR_SILL = 0.85
        MIRROR_HEAD = 2.25

        # === MATERIALS ===
        MAT_FLOOR        = "LINOLEUM_PALE"
        MAT_WALL         = "WALL_PAINT_INSTITUTIONAL_GREEN"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_TRIM         = "STEEL_GREY_DARK"
        MAT_DOOR         = "WOOD_DARK"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"
        MAT_TABLE        = "STEEL_GREY_DARK"
        MAT_CHAIR_FRAME  = "STEEL_GREY_DARK"
        MAT_CHAIR_SEAT   = "PLASTIC_BLACK"    # institutional, uncomfortable
        MAT_MIRROR       = "METAL_BRUSHED_STEEL"
        MAT_MIRROR_FRAME = "STEEL_GREY_DARK"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL (solid) ===
        _wall_box("wall_S", (W, WALL_T, H),
                  (0, WALL_S - WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))

        # === NORTH WALL (solid; mirror mounted on interior face) ===
        _wall_box("wall_N", (W, WALL_T, H),
                  (0, WALL_N + WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))

        # === WEST WALL (solid) ===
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
            "interrogation_door",
            location=(WALL_E, DOOR_Y, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=270,    # faces west (into the room)
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === ONE-WAY MIRROR (north wall) ===
        # METAL_BRUSHED_STEEL panel + STEEL_GREY_DARK frame, per the
        # bathroom mirror finding. The mirror is large and dominant
        # — the room's defining visual element.
        mirror_y_panel = WALL_N - 0.01    # 1cm proud of interior face
        mirror_y_frame = WALL_N - 0.015   # frame slightly more proud
        mirror_z_center = (MIRROR_SILL + MIRROR_HEAD) / 2
        # Mirror panel
        box("mirror_panel",
            (MIRROR_W, 0.02, MIRROR_H),
            (0, mirror_y_panel, mirror_z_center),
            material=MAT_MIRROR)
        # Frame — 4 thin boxes around the mirror
        frame_t = 0.04
        # Top frame
        box("mirror_frame_top",
            (MIRROR_W + 2 * frame_t, 0.03, frame_t),
            (0, mirror_y_frame, MIRROR_HEAD + frame_t / 2),
            material=MAT_MIRROR_FRAME)
        # Bottom frame
        box("mirror_frame_bot",
            (MIRROR_W + 2 * frame_t, 0.03, frame_t),
            (0, mirror_y_frame, MIRROR_SILL - frame_t / 2),
            material=MAT_MIRROR_FRAME)
        # Left frame
        box("mirror_frame_L",
            (frame_t, 0.03, MIRROR_H),
            (-MIRROR_W / 2 - frame_t / 2,
             mirror_y_frame, mirror_z_center),
            material=MAT_MIRROR_FRAME)
        # Right frame
        box("mirror_frame_R",
            (frame_t, 0.03, MIRROR_H),
            (+MIRROR_W / 2 + frame_t / 2,
             mirror_y_frame, mirror_z_center),
            material=MAT_MIRROR_FRAME)

        # === TABLE (centered, all-metal interrogation table) ===
        _rect_table(
            "interrogation_table",
            location_xy=(0, 0),
            size_xyz=(TABLE_W, TABLE_L, TABLE_H),
            mat_top=MAT_TABLE,
            mat_legs=MAT_TABLE,
            leg_inset=0.08,
        )

        # === CHAIRS ===
        # Suspect chair (south end, facing north toward mirror)
        _dining_chair(
            "chair_suspect",
            seat_center_xy=(0, SUSPECT_Y),
            facing_deg=0,    # facing north
            mat_frame=MAT_CHAIR_FRAME,
            mat_seat=MAT_CHAIR_SEAT,
            seat_size_xy=(CHAIR_S, CHAIR_S),
            seat_height=CHAIR_SH,
            back_height=CHAIR_BH,
        )
        # Detective chair (north end, facing south toward suspect)
        _dining_chair(
            "chair_detective",
            seat_center_xy=(0, DETECTIVE_Y),
            facing_deg=180,    # facing south
            mat_frame=MAT_CHAIR_FRAME,
            mat_seat=MAT_CHAIR_SEAT,
            seat_size_xy=(CHAIR_S, CHAIR_S),
            seat_height=CHAIR_SH,
            back_height=CHAIR_BH,
        )

        # === LIGHTING ===
        # Single ceiling fluorescent panel directly above table —
        # the iconic "harsh single overhead" interrogation light.
        # Energy bumped above bullpen baseline (300) to 400 for
        # the harsh-cast feel.
        _ceiling_fluorescent(
            "fluor_overhead",
            location_xy=(0, 0),
            ceiling_z=H,
            size_xy=(1.20, 0.30),
            light_energy=400,
        )

        # === ACTION ZONES ===

        # suspect_seat_zone — at suspect chair, facing mirror
        action_zone(
            ac, "suspect_seat_zone",
            (0, SUSPECT_Y, CHAIR_SH),
            facing_deg=0,
            archetype_tags=[
                "single_seated", "seated_at_table",
                "suspect_position", "facing_mirror",
                "psychological_pressure", "vulnerable_seat",
                "two_shot_across_table", "subject_of_interrogation",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # detective_seat_zone — at detective chair, facing suspect
        action_zone(
            ac, "detective_seat_zone",
            (0, DETECTIVE_Y, CHAIR_SH),
            facing_deg=180,
            archetype_tags=[
                "single_seated", "seated_at_table",
                "detective_position", "interrogating",
                "back_to_mirror", "two_shot_across_table",
                "controlling_the_room",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # standing_over_table_zone — east side of table, leaning over.
        # A distinct pose from "stood up from detective chair":
        # detective walks AROUND the table to invade suspect's space
        # from the side. The classic intimidation move.
        action_zone(
            ac, "standing_over_table_zone",
            (+0.65, 0, 0),
            facing_deg=270,    # facing west, toward table
            archetype_tags=[
                "single_close", "leaning_over_table",
                "intimidating_pose", "approaching_suspect",
                "looming_over_suspect", "slamming_evidence",
                "side_of_table_lean",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # door_zone — at the door (entering/leaving)
        action_zone(
            ac, "door_zone",
            (WALL_E - 0.50, DOOR_Y, 0),
            facing_deg=270,    # facing west, into room
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "entering_interrogation", "leaving_interrogation",
                "watching_from_doorway", "dramatic_entrance",
                "slamming_door",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.5,
        )

        # back_corner_zone — SW corner, opposite the door, observing.
        # The "good cop / bad cop" silent-second-detective position.
        # Visible in the camera-south-of-suspect shot looking north.
        action_zone(
            ac, "back_corner_zone",
            (-1.10, -1.40, 0),
            facing_deg=0,    # facing north, observing
            archetype_tags=[
                "single_standing", "second_detective_observing",
                "good_cop_in_corner", "back_against_wall",
                "arms_crossed_watching", "silent_witness",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("table_top_C", (0, 0, TABLE_H))
        ac.snap("table_top_suspect", (0, -0.35, TABLE_H))
        ac.snap("table_top_detective", (0, +0.35, TABLE_H))
        ac.snap("mirror_C", (0, mirror_y_panel, mirror_z_center))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -0.58, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 3.50 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -0.58, 1.5))
        ac.snap("anchor_target_wall_north", (0, 1.75, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 0.58, 1.5))
        ac.snap("anchor_target_wall_south", (0, -1.75, 1.5))

        ac.snap("anchor_cam_wall_east", (-0.49, 0, 1.5))
        ac.snap("anchor_target_wall_east", (1.50, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (0.49, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-1.50, 0, 1.5))
