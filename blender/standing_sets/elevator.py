"""
standing_sets/elevator.py
=========================
Standing set builder for elevator.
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


@register_set("elevator")
def build_elevator():
    """Elevator — 2.0m × 1.7m × 2.4m. Modern passenger elevator
    cabin interior: chrome panels, sliding double-leaf doors,
    side-mounted control panel, handrails on three walls,
    mirrored back wall, ceiling fluorescent panel, floor
    indicator above door.

    The smallest interior standing set so far. Claustrophobic by
    design — the cinematic power of an elevator is the FORCED
    proximity, the "no escape" geometry, the way time suspends
    between floors.

    Cinematic vocabulary:
      - The awkward elevator ride (strangers in a small box)
      - The villain reveal in the elevator (close quarters,
        no escape — the moment the protagonist realizes they're
        trapped with the antagonist)
      - The kiss in the elevator (forced intimacy)
      - The fight in the elevator (claustrophobic combat —
        characters can't separate, no room to swing)
      - The descent — characters processing news, looking down
      - The elevator stops — power outage, between floors,
        the trapped beat, claustrophobia building
      - "Going down" — the doom signifier, falling into hell
      - The mirror reflection beat — actor faces back wall,
        sees themselves, has the moment of self-confrontation
      - The control panel beat — pressing button, selecting
        destination floor, the choice moment
      - Arrival reveal — doors open onto something dramatic
        (the body in the lobby, the gun-pointed-at-you reveal,
        the empty floor that should have been bustling)
      - The crowded lunch-hour ride — many passengers,
        whispered conversations, awkward closeness
      - The going-up character climbs to power; going-down
        climbs to despair

    Distinguished from existing sets:
      - Smallest interior set: 1.7m depth induces inherent
        claustrophobia (vs hospital patient room 4m, hotel
        4m+ depths)
      - Sliding double-leaf doors (vs hinged doors elsewhere) —
        cinematically distinct: the WAITING for doors to open,
        the SLOW REVEAL, the irreversible descent timer
      - Mirrored back wall: enables "reflection beat" cinematics
        unique to this set (see also: bathroom_mirror, but
        elevator mirror is more public/exposed)
      - Single environment, no pass-through — characters cannot
        retreat to another room; they must exit via the door

    Layout (origin at floor center, door on SOUTH wall):
      - Cabin interior: 2.0m wide × 1.7m deep × 2.4m tall
      - Walls: thinner than building walls (0.05m) since cabin
        walls are panel skins, not structural
      - Floor: CARPET_DARK (dark commercial carpet, anchors
        the eye and gives the cabin visual weight)
      - Back wall (north): METAL_BRUSHED_STEEL (the "mirror" —
        NB2 paints reflection effect from prompt; our material
        gives the polished metallic visual cue, and reads
        clearly as a bright highlight against the dark
        wood-paneled side walls)
      - Side walls (east, west): WOOD_DARK (warm dark
        paneling — iconic upscale-elevator vocabulary)
      - Front wall (south, around door): WOOD_DARK
        (matches sides)
      - Door: 1.00m wide × 2.10m tall opening, with two
        sliding chrome panels (METAL_BRUSHED_STEEL) meeting
        at center in CLOSED position (cinematically: the
        closed-doors elevator interior, doors can be
        prompted to "open" via NB2 animation)
      - Control panel: south wall east of door (x=+0.75),
        STEEL_GREY_DARK backplate with 4 EMISSIVE_FLUORESCENT
        button dots stacked vertically (z=0.95 to 1.25)
      - Floor indicator: above door (z=2.20), EMISSIVE_SCREEN
        glowing strip (NB2 paints floor number)
      - Handrails: chrome bars at z=0.90m on N (back), W, E
        walls — METAL_BRUSHED_STEEL
      - Ceiling: WALL_PAINT_OFF_WHITE with large recessed
        fluorescent panel covering most of ceiling

    Materials — upscale office/hotel elevator vocabulary
    (chosen for value contrast — dark floor and warm wood
    paneling anchor the eye, with chrome accents flashing
    as highlights against the wood):
      - Floor: CARPET_DARK (dark commercial carpet — the
        anchor that gives the cabin visual weight)
      - Ceiling: WALL_PAINT_OFF_WHITE (light, pushes down)
      - Back wall (interior face): METAL_BRUSHED_STEEL
        (mirror)
      - Side walls (interior face): WOOD_DARK (warm dark
        paneling — iconic upscale elevator, distinguishes
        this set from the sterile-white hospital corridors)
      - Front wall around door: WOOD_DARK (matches sides)
      - Door panels: METAL_BRUSHED_STEEL (chrome — flashes
        as accent against wood)
      - Door seam (the visible center line): natural geometry
      - Control panel backplate: STEEL_GREY_DARK
      - Control panel buttons: EMISSIVE_FLUORESCENT (lit)
      - Floor indicator: EMISSIVE_SCREEN (digital display)
      - Handrails: METAL_BRUSHED_STEEL (chrome — accent
        against wood walls)
      - Ceiling fluorescent: handled by helper

    Action zones (6):
      center_facing_door_zone — actor in middle of cabin facing
                                south, the standard "awaiting
                                arrival" pose
      back_wall_zone          — actor against back wall facing
                                south, the mirror-reflection beat
      west_wall_zone          — actor leaning against west wall
                                facing east (avoiding-gaze pose)
      east_wall_zone          — actor leaning against east wall
                                facing west (the looking-at-other-
                                passenger pose)
      doorway_zone            — actor at door threshold facing
                                north, just-entered cabin or
                                about-to-exit beat
      at_panel_zone           — actor at control panel pressing
                                button, the floor-selection beat

    Iconic shots:
      - Two-shot at corners: camera on diagonal, actor west and
        actor east, awkward eye contact across cabin
      - Mirror reflection: camera at south end facing north,
        actor at center, back-wall mirror visible behind them
      - Pressing the button: tight on actor at panel,
        emissive button lights up
      - The doors closing: camera at center facing south,
        watching doors slide shut (NB2 animates close)
      - The doors opening: camera inside facing south, doors
        part to reveal exterior beat
      - Tight overhead: camera high looking down, claustrophobic
        cabin floor visible
      - Panel POV: camera at panel level looking up at actor's
        finger pressing button
    """
    with AssetCollection("elevator") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 2.0
        D = 1.7
        H = 2.4
        WALL_T = 0.05    # cabin walls thinner than building walls
        WALL_S = -D / 2    # -0.85
        WALL_N = +D / 2    # +0.85
        WALL_E = +W / 2    # +1.00
        WALL_W = -W / 2    # -1.00

        # Door
        DOOR_W = 1.00
        DOOR_H = 2.10
        PANEL_T = 0.04
        d_half = DOOR_W / 2    # 0.50
        # Door panels sit slightly proud of south wall interior face
        PANEL_Y_C = WALL_S + PANEL_T / 2

        # Control panel (south wall east side)
        PANEL_X       = +0.75
        PANEL_W       = 0.15
        PANEL_DEPTH   = 0.04
        PANEL_H       = 0.40
        PANEL_Z_C     = 1.10

        # Buttons (4 stacked)
        BUTTON_Z_LIST = [0.95, 1.05, 1.15, 1.25]
        BUTTON_W      = 0.04
        BUTTON_DEPTH  = 0.01
        BUTTON_H_DIM  = 0.03

        # Floor indicator
        IND_W   = 0.30
        IND_DEPTH = 0.04
        IND_H   = 0.12
        IND_Z_C = DOOR_H + 0.15    # 2.25

        # Handrails
        RAIL_Z      = 0.90
        RAIL_T      = 0.04
        RAIL_OFFSET = 0.05    # distance from wall

        # === MATERIALS ===
        MAT_FLOOR        = "CARPET_DARK"           # dark anchor
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_WALL_BACK    = "METAL_BRUSHED_STEEL"    # mirror
        MAT_WALL_SIDE    = "WOOD_DARK"              # warm dark paneling
        MAT_WALL_FRONT   = "WOOD_DARK"              # matches sides
        MAT_DOOR_PANEL   = "METAL_BRUSHED_STEEL"
        MAT_HANDRAIL     = "METAL_BRUSHED_STEEL"
        MAT_PANEL_BACK   = "STEEL_GREY_DARK"
        MAT_BUTTON       = "EMISSIVE_FLUORESCENT"
        MAT_INDICATOR    = "EMISSIVE_SCREEN"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === NORTH WALL (back, mirrored) ===
        _wall_box("wall_N",
                  (W, WALL_T, H),
                  (0, WALL_N + WALL_T / 2, H / 2),
                  material=MAT_WALL_BACK,
                  wall_id="north", wall_normal=(0, -1, 0))

        # === EAST WALL ===
        _wall_box("wall_E",
                  (WALL_T, D, H),
                  (WALL_E + WALL_T / 2, 0, H / 2),
                  material=MAT_WALL_SIDE,
                  wall_id="east", wall_normal=(-1, 0, 0))

        # === WEST WALL ===
        _wall_box("wall_W",
                  (WALL_T, D, H),
                  (WALL_W - WALL_T / 2, 0, H / 2),
                  material=MAT_WALL_SIDE,
                  wall_id="west", wall_normal=(+1, 0, 0))

        # === SOUTH WALL (with door opening) ===
        # Wall left of door (x from WALL_W to -d_half)
        wall_S_W_w = -d_half - WALL_W    # 0.50
        wall_S_W_x_c = (WALL_W + (-d_half)) / 2    # -0.75
        _wall_box("wall_S_W",
                  (wall_S_W_w, WALL_T, H),
                  (wall_S_W_x_c, WALL_S - WALL_T / 2, H / 2),
                  material=MAT_WALL_FRONT,
                  wall_id="south", wall_normal=(0, +1, 0))
        # Wall right of door
        wall_S_E_w = WALL_E - d_half    # 0.50
        wall_S_E_x_c = (d_half + WALL_E) / 2    # +0.75
        _wall_box("wall_S_E",
                  (wall_S_E_w, WALL_T, H),
                  (wall_S_E_x_c, WALL_S - WALL_T / 2, H / 2),
                  material=MAT_WALL_FRONT,
                  wall_id="south", wall_normal=(0, +1, 0))
        # Lintel above door
        lintel_h = H - DOOR_H    # 0.30
        _wall_box("wall_S_lintel",
                  (DOOR_W, WALL_T, lintel_h),
                  (0, WALL_S - WALL_T / 2,
                   DOOR_H + lintel_h / 2),
                  material=MAT_WALL_FRONT,
                  wall_id="south", wall_normal=(0, +1, 0))

        # === DOOR PANELS (closed, meeting at center) ===
        for tag, x_c in [('L', -d_half / 2), ('R', +d_half / 2)]:
            box(f"door_panel_{tag}",
                (d_half, PANEL_T, DOOR_H),
                (x_c, PANEL_Y_C, DOOR_H / 2),
                material=MAT_DOOR_PANEL)

        # === FLOOR INDICATOR (above door) ===
        box("floor_indicator",
            (IND_W, IND_DEPTH, IND_H),
            (0, WALL_S + IND_DEPTH / 2, IND_Z_C),
            material=MAT_INDICATOR)

        # === CONTROL PANEL (south wall east side) ===
        # Backplate (mounted on south wall, protrudes into cabin)
        box("control_panel_back",
            (PANEL_W, PANEL_DEPTH, PANEL_H),
            (PANEL_X, WALL_S + PANEL_DEPTH / 2, PANEL_Z_C),
            material=MAT_PANEL_BACK)
        # 4 buttons (lit, stacked vertically)
        for b_i, bz in enumerate(BUTTON_Z_LIST):
            box(f"button_{b_i}",
                (BUTTON_W, BUTTON_DEPTH, BUTTON_H_DIM),
                (PANEL_X,
                 WALL_S + PANEL_DEPTH + BUTTON_DEPTH / 2,
                 bz),
                material=MAT_BUTTON)

        # === HANDRAILS (back, west, east walls) ===
        # Back wall handrail (along x)
        box("handrail_N",
            (W - 0.20, RAIL_T, RAIL_T),
            (0, WALL_N - RAIL_OFFSET - RAIL_T / 2, RAIL_Z),
            material=MAT_HANDRAIL)
        # West wall handrail (along y)
        box("handrail_W",
            (RAIL_T, D - 0.20, RAIL_T),
            (WALL_W + RAIL_OFFSET + RAIL_T / 2, 0, RAIL_Z),
            material=MAT_HANDRAIL)
        # East wall handrail (along y)
        box("handrail_E",
            (RAIL_T, D - 0.20, RAIL_T),
            (WALL_E - RAIL_OFFSET - RAIL_T / 2, 0, RAIL_Z),
            material=MAT_HANDRAIL)

        # === CEILING LIGHT ===
        # Large recessed fluorescent panel covering most of ceiling
        _ceiling_fluorescent(
            "ceiling_light",
            location_xy=(0, 0),
            ceiling_z=H,
            size_xy=(1.50, 1.20),
            light_energy=280,
        )

        # === ACTION ZONES ===

        # center_facing_door_zone — middle of cabin facing south
        action_zone(
            ac, "center_facing_door_zone",
            (0, 0, 0),
            facing_deg=180,
            archetype_tags=[
                "single_close", "standing_in_elevator",
                "the_awkward_elevator_pose",
                "facing_doors", "awaiting_arrival",
                "the_descent_processing_news",
                "between_floors_suspended_time",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.25,
        )

        # back_wall_zone — against back wall facing south
        action_zone(
            ac, "back_wall_zone",
            (0, +0.50, 0),
            facing_deg=180,
            archetype_tags=[
                "single_close", "back_against_wall",
                "leaning_against_back_wall",
                "the_mirror_reflection_beat",
                "the_villain_at_back_of_elevator",
                "the_self_confrontation_pose",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.25,
        )

        # west_wall_zone — leaning against west wall facing east
        action_zone(
            ac, "west_wall_zone",
            (-0.65, 0, 0),
            facing_deg=90,
            archetype_tags=[
                "single_close", "leaning_against_side_wall",
                "west_side_of_elevator",
                "the_avoiding_gaze_pose",
                "two_strangers_corner_position",
                "casual_lean_arms_crossed",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.25,
        )

        # east_wall_zone — leaning against east wall facing west
        action_zone(
            ac, "east_wall_zone",
            (+0.65, 0, 0),
            facing_deg=270,
            archetype_tags=[
                "single_close", "leaning_against_side_wall",
                "east_side_of_elevator",
                "the_looking_at_other_passenger_pose",
                "two_strangers_corner_position",
                "casual_lean_arms_crossed",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.25,
        )

        # doorway_zone — at door threshold facing north (just entered)
        action_zone(
            ac, "doorway_zone",
            (0, -0.45, 0),
            facing_deg=0,
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "just_entered_elevator",
                "scanning_cabin_for_floor_button",
                "the_late_arrival_squeeze_in",
                "about_to_exit_when_doors_open",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.25,
        )

        # at_panel_zone — at control panel pressing button
        action_zone(
            ac, "at_panel_zone",
            (+0.55, -0.55, 0),
            facing_deg=180,
            archetype_tags=[
                "single_close", "at_control_panel",
                "pressing_floor_button",
                "the_floor_selection_beat",
                "the_villain_at_panel",
                "selecting_destination_floor",
                "finger_on_button_close_up",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.22,
        )

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("center_floor", (0, 0, 0))
        ac.snap("ceiling_center", (0, 0, H))
        ac.snap("control_panel_face",
                (PANEL_X, WALL_S + PANEL_DEPTH, PANEL_Z_C))
        ac.snap("door_seam_floor", (0, WALL_S, 0))
        ac.snap("door_seam_top", (0, WALL_S, DOOR_H))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -0.28, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 1.70 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -0.28, 1.5))
        ac.snap("anchor_target_wall_north", (0, 0.85, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 0.28, 1.5))
        ac.snap("anchor_target_wall_south", (0, -0.85, 1.5))

        ac.snap("anchor_cam_wall_east", (-0.33, 0, 1.5))
        ac.snap("anchor_target_wall_east", (1.00, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (0.33, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-1.00, 0, 1.5))
