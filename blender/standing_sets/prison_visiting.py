"""
standing_sets/prison_visiting.py
================================
Standing set builder for prison_visiting.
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


@register_set("prison_visiting")
def build_prison_visiting():
    """Prison visiting room — 7.0m × 5.0m × 2.7m. Long room divided
    east-west by a wall-to-wall glass-and-counter partition along
    y=0, separating visitor side (north) from prisoner side (south).
    4 phone booths along the partition with prison telephones
    mounted on each side. Two separate entrance doors — visitor
    door on north wall (offset west), prisoner door on south wall
    (offset east) — so visitors and prisoners enter from different
    corners and never meet in person.

    Cinematic vocabulary:
      - The iconic phone-to-glass conversation — visitor and
        prisoner on opposite sides, phones to ear, faces
        mirrored across glass
      - The hand-on-glass moment — longing, grief, the
        impossible touch (silent palm pressed to glass on
        each side, fingers spread)
      - The whisper conspiracy — leaning close to glass to
        plan something illegal (escape, hit, corruption),
        eyes darting to check for guards
      - The lawyer visit — confidential briefing, papers
        pressed to glass, the legal-pad conversation
      - The first visit — emotional weight, the awkward
        "hello, how are they treating you" beat
      - The last visit before execution — the heaviest
        version, the goodbye
      - The rejection visit — visitor says "I won't see
        her again" and stands up; prisoner watches them
        leave through the glass
      - The wife's tears, the prisoner's stoic mask —
        emotional asymmetry across the partition
      - The corrupt guard signal — subtle eye contact or
        gesture between prisoner and visitor (or guard),
        passing of secret information
      - The mirror-shot dialogue — camera positioned so
        BOTH characters are visible across the glass,
        their reflections overlapping

    Distinguished from existing sets:
      - vs prison_cell: NOT cells — meeting space with
        glass divider; both visitor and prisoner come
        TO this room from elsewhere
      - vs police_holding_cell: prison-specific, visitor
        access (not lawyer-only or processing area)
      - vs police_waiting_room (which has bulletproof
        glass partition): waiting room is for civilians
        meeting officers; visiting room is for civilians
        meeting INMATES through phones across glass
      - vs office_reception: glass+phones+stools booth
        layout is distinctly carceral
      - First set with: GLASS PARTITION dividing the
        room into TWO HALVES, PRISON TELEPHONES mounted
        on both sides of the partition, TWO SEPARATE
        ENTRANCES (one per side, never meeting), the
        iconic MIRRORED-SEAT booth arrangement (visitor
        and prisoner stools facing each other across
        the glass)

    Layout (origin at floor center, partition along y=0):
      - Floor: CONCRETE_FLOOR (institutional, both sides)
      - Walls: WALL_PAINT_INSTITUTIONAL_GREEN (sickly
        carceral green, both halves)
      - Ceiling: WALL_PAINT_OFF_WHITE
      - GLASS PARTITION at y=0, wall-to-wall (x range
        WALL_W to WALL_E, full 7.0m):
        * Lower concrete counter wall: z=0 to 0.85m,
          0.10m thick at y=0, STEEL_GREY_DARK
        * Counter ledges (one each side): z=0.85 to 0.90,
          0.20m deep, STEEL_GREY_DARK — where visitors
          and prisoners rest their elbows / phones
        * Glass section above: z=0.90 to 2.50, 0.04m
          thick, GLASS_CLEAR (Transparent BSDF — see
          through both ways)
      - 4 PHONE BOOTHS along partition (booth centers
        at x = -2.25, -0.75, +0.75, +2.25, each 1.5m
        wide), separated by 5 vertical mullions at
        x ∈ {-3, -1.5, 0, +1.5, +3}:
        * Each mullion: 0.05m × 0.10m × 1.60m at z=1.70
          (extending through glass section), STEEL_GREY_DARK
        * Per booth: 2 prison phones (one each side),
          0.15 × 0.05 × 0.30m each, mounted on
          partition at z=1.25, PLASTIC_BLACK (NB2
          paints handset cord, keypad, dial)
        * Per booth: 2 stools (one each side, fixed-
          floor), seat at z=0.45, STEEL_GREY_DARK
      - 8 stools total (4 visitor + 4 prisoner),
        positioned at y=±0.85 (visitor side y=+0.85,
        prisoner side y=-0.85)
      - VISITOR DOOR on NORTH wall, OFFSET WEST at
        x=-2.5 (visitor enters NW corner of north half)
      - PRISONER DOOR on SOUTH wall, OFFSET EAST at
        x=+2.5 (prisoner enters SE corner of south
        half — diagonal asymmetry creates cinematic
        interest, the two never meet in person)
      - 4 ceiling fluorescents in 2x2 grid at
        (±1.5, ±1.0), energy 180

    Materials — institutional carceral vocabulary:
      - Floor: CONCRETE_FLOOR
      - Walls: WALL_PAINT_INSTITUTIONAL_GREEN
      - Ceiling: WALL_PAINT_OFF_WHITE
      - Partition counter base: STEEL_GREY_DARK (large
        dark anchor running the room's length at y=0)
      - Counter ledges: STEEL_GREY_DARK
      - Glass: GLASS_CLEAR (Transparent BSDF — the
        iconic see-through divider)
      - Mullions: STEEL_GREY_DARK
      - Stools (seat + legs): STEEL_GREY_DARK
      - Phones: PLASTIC_BLACK
      - Doors: STEEL_GREY_DARK (heavy security doors)
      - Door trim: WALL_PAINT_OFF_WHITE

    Action zones (6):
      visitor_seated_zone        — visitor seated at booth 2
                                   (x=-0.75, y=+0.85), facing S
                                   (the primary conversation
                                   booth — phone to ear, face
                                   close to glass)
      prisoner_seated_zone       — prisoner seated at booth 2
                                   (x=-0.75, y=-0.85), facing N
                                   (MIRRORED across glass —
                                   the iconic two-shot)
      visitor_far_booth_zone     — visitor at booth 4 (x=+2.25,
                                   y=+0.85) — alternative booth
                                   for blocking variety, the
                                   "couple in the corner" pose
      prisoner_far_booth_zone    — prisoner at booth 4
                                   (x=+2.25, y=-0.85, mirrored)
      visitor_door_zone          — visitor entering at NW
                                   door (-2.5, +2.0), facing S
                                   (the arrival-for-visit beat)
      prisoner_door_zone         — prisoner entering at SE
                                   door (+2.5, -2.0), facing N
                                   (the arrival-from-cellblock
                                   beat, often handcuffed and
                                   escorted)

    Iconic shots:
      - Wide establishing — camera at one corner (e.g., NW)
        at z=1.7 looking diagonally across to the SE corner,
        full partition visible, both sides visible
      - The mirrored two-shot — camera positioned along
        partition axis (e.g., at (-3.0, 0, 1.4) looking
        east), visitor on one side and prisoner on the
        other separated by glass + mullion in foreground
      - Visitor POV through glass — camera at visitor
        seated position (-0.75, +0.85, 1.30) looking S
        toward prisoner across counter
      - Prisoner POV reverse — camera at (-0.75, -0.85,
        1.30) looking N toward visitor (the reverse shot)
      - Hand-on-glass tight — close on hand pressed to
        glass at z=1.50, partial reflection of opposite
        hand
      - Phone-to-ear close-up — tight on visitor or
        prisoner with phone handset to ear, face filling
        frame, glass behind softly framing the other party
      - The departure — prisoner door cracks open south,
        guard escorts prisoner away, visitor watches
        through glass; reverse: visitor leaves through
        north door
      - Down-the-row tracking — camera tracking past
        booths from one end of the partition to the
        other, multiple booths visible
    """
    with AssetCollection("prison_visiting") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 7.0
        D = 5.0
        H = 2.7
        WALL_T = 0.10
        WALL_S = -D / 2     # -2.5
        WALL_N = +D / 2     # +2.5
        WALL_E = +W / 2     # +3.5
        WALL_W = -W / 2     # -3.5

        # Partition (along y=0, wall-to-wall)
        PARTITION_Y = 0.0
        PARTITION_T = 0.10           # thickness of lower counter wall
        COUNTER_H = 0.85             # top of solid counter
        LEDGE_DEPTH = 0.20           # ledge sticks out on each side
        LEDGE_T = 0.05               # ledge thickness (z)
        GLASS_BOT_Z = 0.90           # bottom of glass section
        GLASS_TOP_Z = 2.50           # top of glass section
        GLASS_T = 0.04               # glass thickness

        # Mullions (5 between booths)
        MULLION_X_POSITIONS = [-3.0, -1.5, 0.0, +1.5, +3.0]
        MULLION_T = 0.10             # x-thickness
        MULLION_D = 0.10             # y-thickness

        # Phone booths (4 booths between the 5 mullions)
        BOOTH_X_CENTERS = [-2.25, -0.75, +0.75, +2.25]

        # Phones
        PHONE_W = 0.15
        PHONE_D = 0.05
        PHONE_H = 0.30
        PHONE_Z_C = 1.25
        PHONE_VISITOR_Y = +0.075     # north of partition
        PHONE_PRISONER_Y = -0.075    # south of partition

        # Stools
        STOOL_VISITOR_Y = +0.85
        STOOL_PRISONER_Y = -0.85
        STOOL_SEAT_H = 0.45
        STOOL_DIAM = 0.36

        # Doors
        DOOR_W = 1.0
        DOOR_H = 2.10
        VISITOR_DOOR_X = -2.5        # NW of north wall
        PRISONER_DOOR_X = +2.5       # SE of south wall

        # === MATERIALS ===
        MAT_FLOOR        = "CONCRETE_FLOOR"
        MAT_WALL         = "WALL_PAINT_INSTITUTIONAL_GREEN"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_PARTITION    = "STEEL_GREY_DARK"
        MAT_GLASS        = "GLASS_CLEAR"
        MAT_MULLION      = "STEEL_GREY_DARK"
        MAT_STOOL        = "STEEL_GREY_DARK"
        MAT_PHONE        = "PLASTIC_BLACK"
        MAT_DOOR         = "STEEL_GREY_DARK"
        MAT_DOOR_TRIM    = "WALL_PAINT_OFF_WHITE"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === NORTH WALL with visitor door (offset west) ===
        d_half = DOOR_W / 2
        for label, (x0, x1) in [
            ('W', (WALL_W, VISITOR_DOOR_X - d_half)),
            ('E', (VISITOR_DOOR_X + d_half, WALL_E)),
        ]:
            seg_w = x1 - x0
            if seg_w <= 0.001: continue
            _wall_box(f"wall_N_{label}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_N + WALL_T / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="north", wall_normal=(0, -1, 0))
        # Lintel above visitor door
        n_lintel_h = H - DOOR_H
        _wall_box("wall_N_door_lintel",
                  (DOOR_W, WALL_T, n_lintel_h),
                  (VISITOR_DOOR_X, WALL_N + WALL_T / 2,
                   DOOR_H + n_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))

        # === SOUTH WALL with prisoner door (offset east) ===
        for label, (x0, x1) in [
            ('W', (WALL_W, PRISONER_DOOR_X - d_half)),
            ('E', (PRISONER_DOOR_X + d_half, WALL_E)),
        ]:
            seg_w = x1 - x0
            if seg_w <= 0.001: continue
            _wall_box(f"wall_S_{label}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_S - WALL_T / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="south", wall_normal=(0, +1, 0))
        # Lintel above prisoner door
        s_lintel_h = H - DOOR_H
        _wall_box("wall_S_door_lintel",
                  (DOOR_W, WALL_T, s_lintel_h),
                  (PRISONER_DOOR_X, WALL_S - WALL_T / 2,
                   DOOR_H + s_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))

        # === E, W WALLS ===
        _wall_box("wall_E", (WALL_T, D, H),
                  (WALL_E + WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))
        _wall_box("wall_W", (WALL_T, D, H),
                  (WALL_W - WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))

        # === DOORS ===
        # Visitor door on north wall (knob_side='L' so it opens outward
        # to the north corridor)
        _interior_door_closed(
            "visitor_door",
            location=(VISITOR_DOOR_X, WALL_N, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=180,    # door faces south (into room)
            mat_door=MAT_DOOR,
            mat_trim=MAT_DOOR_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='L',
        )
        # Prisoner door on south wall
        _interior_door_closed(
            "prisoner_door",
            location=(PRISONER_DOOR_X, WALL_S, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=0,     # door faces north (into room)
            mat_door=MAT_DOOR,
            mat_trim=MAT_DOOR_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === GLASS+COUNTER PARTITION at y=0 (wall-to-wall) ===
        # Lower concrete counter wall (z=0 to 0.85)
        box("partition_counter_wall",
            (W, PARTITION_T, COUNTER_H),
            (0, PARTITION_Y, COUNTER_H / 2),
            material=MAT_PARTITION)
        # Counter ledge — north side (visitor side)
        box("counter_ledge_N",
            (W, LEDGE_DEPTH, LEDGE_T),
            (0, PARTITION_Y + PARTITION_T / 2 + LEDGE_DEPTH / 2,
             COUNTER_H + LEDGE_T / 2),
            material=MAT_PARTITION)
        # Counter ledge — south side (prisoner side)
        box("counter_ledge_S",
            (W, LEDGE_DEPTH, LEDGE_T),
            (0, PARTITION_Y - PARTITION_T / 2 - LEDGE_DEPTH / 2,
             COUNTER_H + LEDGE_T / 2),
            material=MAT_PARTITION)
        # Glass section (z=0.90 to 2.50)
        box("partition_glass",
            (W, GLASS_T, GLASS_TOP_Z - GLASS_BOT_Z),
            (0, PARTITION_Y,
             (GLASS_BOT_Z + GLASS_TOP_Z) / 2),
            material=MAT_GLASS)

        # === MULLIONS (5 between booths) ===
        for mul_idx, mx in enumerate(MULLION_X_POSITIONS, start=1):
            box(f"mullion_{mul_idx}",
                (MULLION_T * 0.5, MULLION_D, GLASS_TOP_Z - GLASS_BOT_Z),
                (mx, PARTITION_Y,
                 (GLASS_BOT_Z + GLASS_TOP_Z) / 2),
                material=MAT_MULLION)

        # === PHONES (8 — one per booth side) ===
        for booth_idx, bx in enumerate(BOOTH_X_CENTERS, start=1):
            tag = f"booth_{booth_idx}"
            # Visitor phone (north side of partition)
            box(f"{tag}_phone_visitor",
                (PHONE_W, PHONE_D, PHONE_H),
                (bx, PHONE_VISITOR_Y, PHONE_Z_C),
                material=MAT_PHONE)
            # Prisoner phone (south side, mirrored)
            box(f"{tag}_phone_prisoner",
                (PHONE_W, PHONE_D, PHONE_H),
                (bx, PHONE_PRISONER_Y, PHONE_Z_C),
                material=MAT_PHONE)

        # === STOOLS (8 — one per booth side) ===
        for booth_idx, bx in enumerate(BOOTH_X_CENTERS, start=1):
            tag = f"booth_{booth_idx}"
            # Visitor stool (north side)
            _bar_stool(f"{tag}_stool_visitor",
                       location=(bx, STOOL_VISITOR_Y, 0),
                       seat_mat=MAT_STOOL,
                       legs_mat=MAT_STOOL,
                       seat_height=STOOL_SEAT_H,
                       seat_diameter=STOOL_DIAM)
            # Prisoner stool (south side, mirrored)
            _bar_stool(f"{tag}_stool_prisoner",
                       location=(bx, STOOL_PRISONER_Y, 0),
                       seat_mat=MAT_STOOL,
                       legs_mat=MAT_STOOL,
                       seat_height=STOOL_SEAT_H,
                       seat_diameter=STOOL_DIAM)

        # === LIGHTING ===
        # 4 ceiling fluorescents in 2x2 grid (energy 180, calibrated)
        for fx in [-1.5, +1.5]:
            for fy in [-1.0, +1.0]:
                _ceiling_fluorescent(
                    f"ceil_fluor_{fx:+.1f}_{fy:+.1f}".replace('+', 'p').replace('-', 'n').replace('.', '_'),
                    location_xy=(fx, fy),
                    ceiling_z=H,
                    size_xy=(1.20, 0.30),
                    light_energy=180)

        # === ACTION ZONES ===

        # visitor_seated_zone — at booth 2 visitor side (x=-0.75)
        action_zone(ac, "visitor_seated_zone",
                    (-0.75, STOOL_VISITOR_Y, STOOL_SEAT_H),
                    facing_deg=180,    # facing S (toward glass)
                    archetype_tags=[
                        "single_seated", "visitor_at_phone_booth",
                        "phone_to_ear_at_glass",
                        "the_iconic_visitor_pose",
                        "the_concerned_loved_one_at_glass",
                        "leaning_close_to_glass",
                        "hand_to_glass_moment",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # prisoner_seated_zone — at booth 2 prisoner side (mirrored)
        action_zone(ac, "prisoner_seated_zone",
                    (-0.75, STOOL_PRISONER_Y, STOOL_SEAT_H),
                    facing_deg=0,    # facing N (toward glass)
                    archetype_tags=[
                        "single_seated", "prisoner_at_phone_booth",
                        "phone_to_ear_at_glass",
                        "the_iconic_inmate_pose",
                        "the_stoic_prisoner_at_glass",
                        "leaning_close_to_glass",
                        "mirrored_to_visitor_seated",
                        "hand_to_glass_moment",
                        "in_orange_jumpsuit",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # visitor_far_booth_zone — at booth 4 (x=+2.25)
        action_zone(ac, "visitor_far_booth_zone",
                    (+2.25, STOOL_VISITOR_Y, STOOL_SEAT_H),
                    facing_deg=180,
                    archetype_tags=[
                        "single_seated", "visitor_at_far_booth",
                        "phone_to_ear_at_glass",
                        "the_couple_in_the_corner",
                        "alternative_booth_for_blocking",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # prisoner_far_booth_zone — at booth 4 prisoner side (mirrored)
        action_zone(ac, "prisoner_far_booth_zone",
                    (+2.25, STOOL_PRISONER_Y, STOOL_SEAT_H),
                    facing_deg=0,
                    archetype_tags=[
                        "single_seated", "prisoner_at_far_booth",
                        "phone_to_ear_at_glass",
                        "mirrored_to_visitor_far_booth",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # visitor_door_zone — at NW visitor entrance
        action_zone(ac, "visitor_door_zone",
                    (VISITOR_DOOR_X, WALL_N - 0.50, 0),
                    facing_deg=180,    # facing S (entering)
                    archetype_tags=[
                        "doorway_threshold", "single_entry",
                        "entering_visiting_room",
                        "the_arrival_for_visit",
                        "the_first_visit_nervousness",
                        "the_loved_one_arriving",
                        "civilian_entry",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # prisoner_door_zone — at SE prisoner entrance
        action_zone(ac, "prisoner_door_zone",
                    (PRISONER_DOOR_X, WALL_S + 0.50, 0),
                    facing_deg=0,    # facing N (entering)
                    archetype_tags=[
                        "doorway_threshold", "single_entry",
                        "prisoner_entering_visiting_room",
                        "escorted_arrival_from_cellblock",
                        "the_inmate_arrival_beat",
                        "handcuffs_being_removed",
                        "carceral_entry",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # === PROP ATTACHMENT SNAPS ===
        for booth_idx, bx in enumerate(BOOTH_X_CENTERS, start=1):
            ac.snap(f"booth_{booth_idx}_visitor_counter_top",
                    (bx, +0.20, COUNTER_H + LEDGE_T))
            ac.snap(f"booth_{booth_idx}_prisoner_counter_top",
                    (bx, -0.20, COUNTER_H + LEDGE_T))
            ac.snap(f"booth_{booth_idx}_visitor_seated",
                    (bx, STOOL_VISITOR_Y, STOOL_SEAT_H))
            ac.snap(f"booth_{booth_idx}_prisoner_seated",
                    (bx, STOOL_PRISONER_Y, STOOL_SEAT_H))
        ac.snap("partition_glass_C", (0, 0, 1.70))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -1.00, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 5.00 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -1.00, 1.5))
        ac.snap("anchor_target_wall_north", (0, 2.50, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 1.00, 1.5))
        ac.snap("anchor_target_wall_south", (0, -2.50, 1.5))

        ac.snap("anchor_cam_wall_east", (-2.00, 0, 1.5))
        ac.snap("anchor_target_wall_east", (3.50, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (2.00, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-3.50, 0, 1.5))
