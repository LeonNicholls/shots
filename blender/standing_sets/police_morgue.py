"""
standing_sets/police_morgue.py
==============================
Standing set builder for police_morgue.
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


@register_set("police_morgue")
def build_police_morgue():
    """Police morgue / medical examiner's autopsy room — 7.0 × 8.0 ×
    3.0m. Long axis N-S. The defining feature is the WALL OF BODY
    DRAWERS along the east wall (12 refrigerated drawers in a 6×2
    grid) opposite a UTILITY COUNTER + SINK along the west wall,
    with a STAINLESS STEEL AUTOPSY TABLE in the dead center bearing
    a draped sheet over a body, an OVERHEAD EXAMINATION LAMP
    suspended above, and an instrument cart nearby.

    Cinematic vocabulary:
      - The body reveal — sheet pulled back to expose face, the
        loved-one identifies (or fails to)
      - The autopsy in progress — Y-incision, ME at work over
        the body, the visceral procedural beat
      - The "what killed her" beat — ME explains cause of death
        across the body to the detective
      - The body wheel-in — gurney through doors with sheeted
        body, the fresh case arriving
      - The drawer reveal — ME pulls a drawer out (the iconic
        body slides out on tray shot)
      - The toe-tag close-up — tight on the tag with name + case #
      - The shock at recognition — lover, sibling, child on the
        slab, the moment realization hits
      - The ME working alone late at night — listening to music
        or talking to the corpse
      - The detective + ME conversation across the table — the
        exposition scene over the body
      - The "it's not who we thought" reveal — the body isn't
        the expected victim
      - The fluorescent flicker — institutional cold-clinical
        dread, the moment power shifts
      - The wide shot of multiple bodies — mass casualty event,
        every drawer occupied, the scope of the tragedy

    Distinguished from existing sets:
      - vs hospital_or: NOT for living patients — dead body,
        autopsy slab (not surgical table), no anesthesia or
        IV equipment, no surgical lights (instead: a single
        examination lamp), drawers along wall instead of
        equipment cabinets.
      - vs hospital_patient_room: bodies are dead, no medical
        intervention, no patient care equipment.
      - vs police_interrogation_room: medical/forensic context,
        completely different visual vocabulary (stainless
        steel + body drawers vs concrete + table+chairs).
      - First set with: WALL OF 12 REFRIGERATED BODY DRAWERS in
        a 6-column × 2-row grid; STAINLESS AUTOPSY TABLE (E-W
        long-axis pedestal table with dark slab) in center with
        DRAPED SHEET over body; UTILITY COUNTER+SINK using
        segmented technique for visible recessed sink; OVERHEAD
        EXAM LAMP suspended above table; INSTRUMENT CART south
        of table.

    Layout (origin at floor center; door on SOUTH wall centered):
      - Floor: LINOLEUM_PALE
      - Walls: WALL_PAINT_OFF_WHITE (NB2 paints subway tile or
        cooler clinical surface)
      - Ceiling: WALL_PAINT_OFF_WHITE
      - 12 BODY DRAWERS along EAST wall (x=WALL_E - 0.05):
        * 6 columns × 2 rows = 12 drawers
        * Each drawer face: 0.10 × 0.65 × 0.65m
          (depth × width × height)
        * y centers: -2.5, -1.5, -0.5, +0.5, +1.5, +2.5
          (1.0m spacing — 0.65 wide drawer with 0.35 gap
          between adjacent drawers, visible seam pattern)
        * z centers: 0.65 (lower row), 1.45 (upper row)
        * Material: METAL_BRUSHED_STEEL (gleaming stainless)
        * Each drawer has a PLASTIC_BLACK handle (small
          horizontal box centered on face at z=center)
        * NB2 paints: drawer numbers, lock keyways, name
          card slots, ventilation slats
      - AUTOPSY TABLE in CENTER (E-W long axis):
        * Pedestal: 0.30 × 0.30 × 0.92m at (0, 0, 0.46),
          METAL_BRUSHED_STEEL (lighter base)
        * Slab: 0.70 × 2.10 × 0.08m at (0, 0, 0.96),
          STEEL_GREY_DARK (DARK ANCHOR — central focal point)
        * Top of slab at z=1.00m (working height)
        * Body axis: head at WEST end (x=-1.0), feet at
          EAST end (x=+1.0)
      - DRAPED SHEET over body on slab:
        * Mound box: 1.80 × 0.50 × 0.15m at (0, 0, 1.075)
        * x range -0.90 to +0.90 (head and feet stick out
          slightly from sheet)
        * Material: FABRIC_NEUTRAL
        * NB2 paints: drape folds, body shape underneath,
          toe tag visible at foot, hands beneath sheet
      - UTILITY COUNTER + SINK along WEST wall:
        * Counter at x range -3.5 to -3.0 (depth 0.50m
          from wall), y range -2.0 to +2.0 (length 4.0m)
        * Counter height 0.85m + 0.04 top = 0.89m
        * SEGMENTED structure (matches locker_room
          technique): solid lower body z=0–0.74,
          upper body in 2 segments around sink, top in
          2 strips around sink
        * 1 large utility sink at center: location
          (-3.25, 0), size_xy=(0.40, 0.60), depth 0.20m
          (deeper than locker_room sinks — for ME hand
          + arm washing)
        * Counter front: STEEL_GREY_DARK
        * Counter top: STONE_COUNTER_LIGHT
        * Sink basin: METAL_BRUSHED_STEEL
      - INSTRUMENT CART south of autopsy table:
        * 0.40 × 0.60 × 0.85m at (0, -1.5, 0.425)
        * Built with _rect_table — STEEL_GREY_DARK top
          and legs
        * NB2 paints: scalpels, scissors, forceps, bone
          saw, magnifier on tray
      - OVERHEAD EXAMINATION LAMP above autopsy table:
        * Suspension rod: 0.04 × 0.04 × 0.80m at
          (0, 0, 2.60), STEEL_GREY_DARK
        * Lamp head: 0.50 × 0.30 × 0.08m at (0, 0, 2.24),
          EMISSIVE_DAYLIGHT_SKY (cool white emissive,
          casts illumination on the autopsy slab)
      - DOOR centered on SOUTH wall at x=0:
        * Single 1.0m heavy security door
        * Walker enters and sees autopsy table dead
          ahead, drawer wall east, counter west
      - 6 ceiling fluorescents (2 cols × 3 rows) at
        x ∈ {-2.0, +2.0}, y ∈ {-2.5, 0, +2.5},
        energy 180 (calibrated)

    Materials — institutional-medical / forensic palette:
      - Floor: LINOLEUM_PALE (light)
      - Walls: WALL_PAINT_OFF_WHITE (light)
      - Ceiling: WALL_PAINT_OFF_WHITE (light)
      - Drawer fronts: METAL_BRUSHED_STEEL (mid-light, the
        "gleaming stainless wall" — 12 drawer faces in a grid)
      - Drawer handles: PLASTIC_BLACK (small dark accents)
      - Autopsy slab top: STEEL_GREY_DARK (the central DARK
        ANCHOR — the slab is the visual focus of the room)
      - Pedestal: METAL_BRUSHED_STEEL (lighter column under
        dark slab, mirrors the OR convention)
      - Sheet: FABRIC_NEUTRAL (mid-light)
      - Counter front: STEEL_GREY_DARK (DARK ANCHOR on west)
      - Counter top: STONE_COUNTER_LIGHT (light highlight)
      - Sink: METAL_BRUSHED_STEEL
      - Instrument cart: STEEL_GREY_DARK (DARK ANCHOR
        adjacent to table)
      - Exam lamp head: EMISSIVE_DAYLIGHT_SKY
      - Exam lamp rod: STEEL_GREY_DARK
      - Door: STEEL_GREY_DARK + WALL_PAINT_OFF_WHITE trim

    Action zones (6):
      ME_at_table_zone        — ME on NORTH side of table
                                (0, +0.85, 0) facing S — doing
                                autopsy, examining body, the
                                "primary work" pose
      detective_at_table_zone — detective on SOUTH side of table
                                (0, -0.85, 0) facing N — across
                                from ME, the "what did you find"
                                conversation, the "ID-ing the
                                body" reaction beat
      ID_view_zone            — at HEAD END (west end) of table
                                (-1.8, 0, 0) facing E — the
                                "yes that's her" pose, looking
                                down body length, sheet just
                                pulled back
      at_drawer_wall_zone     — at drawer wall (+2.7, 0, 0)
                                facing E — accessing/opening a
                                body drawer, the "let me show
                                you" pose
      at_counter_zone         — at counter/sink (-2.4, 0, 0)
                                facing W — washing hands,
                                cleaning instruments, the post-
                                autopsy ritual
      door_zone               — at south door (0, -3.5, 0)
                                facing N — entering morgue,
                                the detective arrival, the body
                                wheel-in beat (gurney rolls past)

    Iconic shots:
      - Master wide — camera at SE corner (+3.2, -3.5, 1.7),
        look NW: foreground autopsy table broadside, drawer
        wall east, counter west, full room revealed
      - The slab close-up — camera at (-2.0, +1.5, 1.40),
        look at (0, 0, 1.10): three-quarter overhead of
        sheeted body on slab, exam lamp casting light
      - The reveal — camera at (-1.8, 0, 1.50) at ID
        viewer eye level, look at (+1.0, 0, 1.05): down
        the body, sheet partially drawn back, face emerging
      - Across-the-table two-shot — camera at (-1.5, -0.85,
        1.50) at detective shoulder, look at (0, +0.85,
        1.50): detective foreground, ME across table,
        body between them in the medium ground
      - Drawer-pull dramatic — camera at (+0.5, +0.5, 1.20),
        look at (+3.4, +0.5, 0.65): tight on a drawer at
        the moment ME pulls handle, drawer slides out
      - The wall of drawers wide — camera at (-3.0, 0,
        1.60), look at (+3.4, 0, 1.00): full east wall in
        frame, all 12 drawers visible, table in foreground
      - The hand-washing ritual — camera at (-1.5, +1.5,
        1.40), look at (-3.0, 0, 0.95): ME at sink in mid-
        ground, autopsy table in foreground, sheet visible
      - Overhead lamp tight — camera at (0, +0.5, 0.50),
        look up at (0, 0, 2.20): looking up from the
        slab's perspective, exam lamp filling frame
      - The detective entrance — camera at door (0,
        -3.7, 1.65), look N at (0, 0, 1.10): walking-in
        POV, autopsy table revealed at room center,
        ME at work
    """
    with AssetCollection("police_morgue") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 7.0
        D = 8.0
        H = 3.0
        WALL_T = 0.10
        WALL_S = -D / 2     # -4.0
        WALL_N = +D / 2     # +4.0
        WALL_E = +W / 2     # +3.5
        WALL_W = -W / 2     # -3.5

        # Body drawers (12 total, 6 cols × 2 rows on east wall)
        DRAWER_FACE_DEPTH = 0.10
        DRAWER_FACE_W = 0.65         # along y
        DRAWER_FACE_H = 0.65         # along z
        DRAWER_X_C = WALL_E - DRAWER_FACE_DEPTH / 2     # +3.45
        DRAWER_Y_CENTERS = [-2.5, -1.5, -0.5, +0.5, +1.5, +2.5]
        DRAWER_Z_CENTERS = [0.65, 1.45]
        HANDLE_W = 0.20              # handle width along y
        HANDLE_T = 0.04              # handle thickness along z
        HANDLE_PROTRUDE = 0.04       # handle sticks out from drawer face along x

        # Autopsy table (E-W long axis, head at WEST)
        TABLE_X_C = 0.0
        TABLE_Y_C = 0.0
        TABLE_LENGTH = 2.10          # along x (E-W)
        TABLE_WIDTH = 0.70           # along y (N-S)
        SLAB_T = 0.08
        TABLE_TOP_Z = 1.00           # working height
        SLAB_Z_C = TABLE_TOP_Z - SLAB_T / 2     # 0.96
        PEDESTAL_W = 0.30
        PEDESTAL_H = TABLE_TOP_Z - SLAB_T       # 0.92
        PEDESTAL_Z_C = PEDESTAL_H / 2

        # Sheet over body
        SHEET_LENGTH = 1.80          # along x (table long axis)
        SHEET_WIDTH = 0.50           # along y
        SHEET_T = 0.15               # mound height
        SHEET_Z_C = TABLE_TOP_Z + SHEET_T / 2

        # Counter (west wall)
        COUNTER_X_C = WALL_W + 0.25     # -3.25
        COUNTER_Y_C = 0.0               # centered on west wall
        COUNTER_LENGTH = 4.0           # along y
        COUNTER_DEPTH = 0.50           # along x
        COUNTER_H = 0.85
        COUNTER_TOP_T = 0.04
        COUNTER_OVER = 0.10            # overhang
        SINK_X_C = -3.25               # centered on counter depth
        SINK_Y_C = 0.0
        SINK_W_X = 0.40                # width along x (depth direction)
        SINK_D_Y = 0.60                # extent along y (counter length direction)
        SINK_DEPTH = 0.20

        # Instrument cart
        CART_X_C = 0.0
        CART_Y_C = -1.5
        CART_W = 0.40
        CART_D = 0.60
        CART_H = 0.85

        # Overhead exam lamp
        # V2: reduced from 0.50×0.30 to 0.40×0.25 — was contributing
        # too much emissive bounce in white-walled room
        LAMP_HEAD_X = 0.40
        LAMP_HEAD_Y = 0.25
        LAMP_HEAD_Z = 0.06
        LAMP_HEAD_BOT_Z = 2.20
        LAMP_HEAD_Z_C = LAMP_HEAD_BOT_Z + LAMP_HEAD_Z / 2     # 2.24
        LAMP_ROD_T = 0.04
        LAMP_ROD_TOP = H              # ceiling
        LAMP_ROD_BOT = LAMP_HEAD_Z_C + LAMP_HEAD_Z / 2     # 2.28
        LAMP_ROD_Z_C = (LAMP_ROD_TOP + LAMP_ROD_BOT) / 2

        # Door (south, centered)
        DOOR_X = 0.0
        DOOR_W = 1.0
        DOOR_H = 2.10

        # === MATERIALS ===
        MAT_FLOOR        = "LINOLEUM_PALE"
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_DRAWER       = "STEEL_GREY_DARK"          # WAS METAL_BRUSHED_STEEL — flipped dark
        MAT_HANDLE_BLACK = "METAL_BRUSHED_STEEL"      # WAS PLASTIC_BLACK — chrome on dark drawers
        MAT_PEDESTAL     = "STEEL_GREY_DARK"          # WAS METAL_BRUSHED_STEEL — flipped dark
        MAT_SLAB         = "STEEL_GREY_DARK"
        MAT_SHEET        = "FABRIC_NEUTRAL"
        MAT_COUNTER_FRONT = "STEEL_GREY_DARK"
        MAT_COUNTER_TOP  = "STONE_COUNTER_LIGHT"
        MAT_SINK_BASIN   = "METAL_BRUSHED_STEEL"
        MAT_CART         = "STEEL_GREY_DARK"
        MAT_LAMP_HEAD    = "EMISSIVE_DAYLIGHT_SKY"
        MAT_LAMP_ROD     = "STEEL_GREY_DARK"
        MAT_DOOR         = "STEEL_GREY_DARK"
        MAT_DOOR_TRIM    = "WALL_PAINT_OFF_WHITE"
        MAT_DOOR_HANDLE  = "METAL_BRUSHED_STEEL"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL with door ===
        d_half = DOOR_W / 2
        for label, (x0, x1) in [
            ('W', (WALL_W, DOOR_X - d_half)),
            ('E', (DOOR_X + d_half, WALL_E)),
        ]:
            seg_w = x1 - x0
            if seg_w <= 0.001: continue
            _wall_box(f"wall_S_{label}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_S - WALL_T / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="south", wall_normal=(0, +1, 0))
        s_lintel_h = H - DOOR_H
        _wall_box("wall_S_door_lintel",
                  (DOOR_W, WALL_T, s_lintel_h),
                  (DOOR_X, WALL_S - WALL_T / 2,
                   DOOR_H + s_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))

        # === N, E, W WALLS ===
        _wall_box("wall_N", (W, WALL_T, H),
                  (0, WALL_N + WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))
        _wall_box("wall_E", (WALL_T, D, H),
                  (WALL_E + WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))
        _wall_box("wall_W", (WALL_T, D, H),
                  (WALL_W - WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))

        # === DOOR ===
        _interior_door_closed(
            "morgue_door",
            location=(DOOR_X, WALL_S, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=0,
            mat_door=MAT_DOOR,
            mat_trim=MAT_DOOR_TRIM,
            mat_knob=MAT_DOOR_HANDLE,
            knob_side='R',
        )

        # === BODY DRAWERS (12 total, 6 cols × 2 rows on east wall) ===
        for row_idx, dz in enumerate(DRAWER_Z_CENTERS, start=1):
            for col_idx, dy in enumerate(DRAWER_Y_CENTERS, start=1):
                tag = f"drawer_r{row_idx}_c{col_idx}"
                # Drawer face
                box(f"{tag}_face",
                    (DRAWER_FACE_DEPTH, DRAWER_FACE_W, DRAWER_FACE_H),
                    (DRAWER_X_C, dy, dz),
                    material=MAT_DRAWER)
                # Handle protrudes from face
                handle_x_c = (DRAWER_X_C - DRAWER_FACE_DEPTH / 2
                              - HANDLE_PROTRUDE / 2)
                box(f"{tag}_handle",
                    (HANDLE_PROTRUDE, HANDLE_W, HANDLE_T),
                    (handle_x_c, dy, dz),
                    material=MAT_HANDLE_BLACK)

        # === AUTOPSY TABLE ===
        # Pedestal (lighter metal)
        box("autopsy_pedestal",
            (PEDESTAL_W, PEDESTAL_W, PEDESTAL_H),
            (TABLE_X_C, TABLE_Y_C, PEDESTAL_Z_C),
            material=MAT_PEDESTAL)
        # Slab (DARK ANCHOR)
        box("autopsy_slab",
            (TABLE_LENGTH, TABLE_WIDTH, SLAB_T),
            (TABLE_X_C, TABLE_Y_C, SLAB_Z_C),
            material=MAT_SLAB)

        # === SHEET OVER BODY ===
        box("body_sheet",
            (SHEET_LENGTH, SHEET_WIDTH, SHEET_T),
            (TABLE_X_C, TABLE_Y_C, SHEET_Z_C),
            material=MAT_SHEET)

        # === UTILITY COUNTER + SINK (west wall) ===
        # Segmented like locker_room: solid lower body + 2 upper
        # body segments + 2 top strips, with sink filling the gap.
        # Counter long axis = y direction.

        SINK_BOTTOM_Z = COUNTER_H + COUNTER_TOP_T - SINK_DEPTH    # 0.69

        # Sink y range (the gap)
        sink_y_half = SINK_D_Y / 2
        sink_y_lo = SINK_Y_C - sink_y_half      # -0.30
        sink_y_hi = SINK_Y_C + sink_y_half      # +0.30

        # Counter y range
        counter_y_lo = COUNTER_Y_C - COUNTER_LENGTH / 2     # -2.0
        counter_y_hi = COUNTER_Y_C + COUNTER_LENGTH / 2     # +2.0

        # Lower body — SOLID (no gaps), full counter length
        box("counter_lower",
            (COUNTER_DEPTH, COUNTER_LENGTH, SINK_BOTTOM_Z),
            (COUNTER_X_C, COUNTER_Y_C, SINK_BOTTOM_Z / 2),
            material=MAT_COUNTER_FRONT)

        # Upper body — 2 segments around sink y range
        upper_h = COUNTER_H - SINK_BOTTOM_Z
        upper_z_c = SINK_BOTTOM_Z + upper_h / 2
        for idx, (y0, y1) in enumerate([(counter_y_lo, sink_y_lo),
                                          (sink_y_hi, counter_y_hi)],
                                         start=1):
            seg_d = y1 - y0
            if seg_d <= 0.001: continue
            box(f"counter_upper_{idx}",
                (COUNTER_DEPTH, seg_d, upper_h),
                (COUNTER_X_C, (y0 + y1) / 2, upper_z_c),
                material=MAT_COUNTER_FRONT)

        # Counter top — 2 strips around sink
        top_z_c = COUNTER_H + COUNTER_TOP_T / 2
        # Counter depth WITH overhang: extends beyond wall side and into room
        top_x_c = COUNTER_X_C + COUNTER_OVER / 4   # offset toward room
        top_x_size = COUNTER_DEPTH + COUNTER_OVER / 2     # 0.55
        top_segments = [
            ('S', (counter_y_lo - COUNTER_OVER / 2, sink_y_lo)),
            ('N', (sink_y_hi, counter_y_hi + COUNTER_OVER / 2)),
        ]
        for label, (y0, y1) in top_segments:
            seg_d = y1 - y0
            box(f"counter_top_{label}",
                (top_x_size, seg_d, COUNTER_TOP_T),
                (top_x_c, (y0 + y1) / 2, top_z_c),
                material=MAT_COUNTER_TOP)

        # Sink basin (fills the gap)
        _kitchen_sink_basin("morgue_sink",
                            location_xy=(SINK_X_C, SINK_Y_C),
                            size_xy=(SINK_W_X, SINK_D_Y),
                            depth=SINK_DEPTH,
                            top_z=COUNTER_H + COUNTER_TOP_T,
                            material=MAT_SINK_BASIN)

        # === INSTRUMENT CART (south of autopsy table) ===
        _rect_table("instrument_cart",
                    location_xy=(CART_X_C, CART_Y_C),
                    size_xyz=(CART_W, CART_D, CART_H),
                    mat_top=MAT_CART,
                    mat_legs=MAT_CART,
                    leg_inset=0.04)

        # === OVERHEAD EXAM LAMP ===
        # Suspension rod
        rod_h = LAMP_ROD_TOP - LAMP_ROD_BOT
        box("exam_lamp_rod",
            (LAMP_ROD_T, LAMP_ROD_T, rod_h),
            (TABLE_X_C, TABLE_Y_C, LAMP_ROD_Z_C),
            material=MAT_LAMP_ROD)
        # Lamp head (emissive — casts illumination on slab)
        box("exam_lamp_head",
            (LAMP_HEAD_X, LAMP_HEAD_Y, LAMP_HEAD_Z),
            (TABLE_X_C, TABLE_Y_C, LAMP_HEAD_Z_C),
            material=MAT_LAMP_HEAD)

        # === LIGHTING ===
        # 4 ceiling fluorescents (2 cols × 2 rows) at energy 150
        # (V2: reduced from 6 fluorescents at 180 — was washing out
        # the white walls + emissive lamp head bouncing too brightly)
        for fx in [-2.0, +2.0]:
            for fy in [-1.5, +1.5]:
                _ceiling_fluorescent(
                    f"ceil_fluor_{fx:+.1f}_{fy:+.1f}".replace('+', 'p').replace('-', 'n').replace('.', '_'),
                    location_xy=(fx, fy),
                    ceiling_z=H,
                    size_xy=(1.20, 0.30),
                    light_energy=150)

        # === ACTION ZONES ===

        # ME_at_table_zone — north side of table
        action_zone(ac, "ME_at_table_zone",
                    (0, +0.85, 0),
                    facing_deg=180,    # facing S (toward table/body)
                    archetype_tags=[
                        "single_close", "at_autopsy_table_north",
                        "doing_autopsy",
                        "the_ME_primary_work_pose",
                        "examining_body",
                        "the_explaining_cause_of_death_pose",
                        "the_pulling_back_sheet_gesture",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # detective_at_table_zone — south side of table
        action_zone(ac, "detective_at_table_zone",
                    (0, -0.85, 0),
                    facing_deg=0,    # facing N (toward table/ME)
                    archetype_tags=[
                        "single_close", "at_autopsy_table_south",
                        "across_from_ME",
                        "the_what_did_you_find_pose",
                        "the_ID_ing_the_body_reaction",
                        "the_detective_listening_to_ME",
                        "facing_ME_across_body",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # ID_view_zone — at HEAD end (west end) of table
        action_zone(ac, "ID_view_zone",
                    (-1.8, 0, 0),
                    facing_deg=90,    # facing E (down body length)
                    archetype_tags=[
                        "single_close", "at_head_end_of_table",
                        "the_yes_thats_her_pose",
                        "the_loved_one_ID_ing_pose",
                        "looking_down_body_length",
                        "the_grief_at_recognition",
                        "the_first_face_reveal_reaction",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # at_drawer_wall_zone — at body drawer wall
        action_zone(ac, "at_drawer_wall_zone",
                    (+2.7, 0, 0),
                    facing_deg=90,    # facing E (toward drawers)
                    archetype_tags=[
                        "single_close", "at_body_drawer_wall",
                        "the_drawer_pull_pose",
                        "let_me_show_you_pose",
                        "opening_a_drawer",
                        "checking_drawer_contents",
                        "the_walking_along_drawer_wall_pose",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # at_counter_zone — at sink/counter
        action_zone(ac, "at_counter_zone",
                    (-2.4, 0, 0),
                    facing_deg=270,    # facing W (toward counter/sink)
                    archetype_tags=[
                        "single_close", "at_utility_counter",
                        "washing_hands_at_sink",
                        "post_autopsy_cleanup",
                        "the_ME_ritual_handwash",
                        "cleaning_instruments",
                        "the_quiet_moment_at_sink",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # door_zone — at south door
        action_zone(ac, "door_zone",
                    (DOOR_X, WALL_S + 0.5, 0),
                    facing_deg=0,    # facing N (entering)
                    archetype_tags=[
                        "doorway_threshold", "single_entry",
                        "entering_morgue",
                        "the_detective_arrival",
                        "the_body_wheel_in_beat",
                        "the_late_night_drop_off",
                        "the_first_visit_to_ME",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("autopsy_slab_C",
                (TABLE_X_C, TABLE_Y_C, TABLE_TOP_Z))
        ac.snap("autopsy_slab_head_W",
                (TABLE_X_C - TABLE_LENGTH / 2 + 0.20, TABLE_Y_C,
                 TABLE_TOP_Z))
        ac.snap("autopsy_slab_foot_E",
                (TABLE_X_C + TABLE_LENGTH / 2 - 0.20, TABLE_Y_C,
                 TABLE_TOP_Z))
        ac.snap("counter_top_S_C",
                (COUNTER_X_C, (counter_y_lo + sink_y_lo) / 2,
                 COUNTER_H + COUNTER_TOP_T))
        ac.snap("counter_top_N_C",
                (COUNTER_X_C, (sink_y_hi + counter_y_hi) / 2,
                 COUNTER_H + COUNTER_TOP_T))
        ac.snap("instrument_cart_top",
                (CART_X_C, CART_Y_C, CART_H))
        for row_idx, dz in enumerate(DRAWER_Z_CENTERS, start=1):
            for col_idx, dy in enumerate(DRAWER_Y_CENTERS, start=1):
                ac.snap(f"drawer_r{row_idx}_c{col_idx}_face",
                        (DRAWER_X_C - DRAWER_FACE_DEPTH / 2, dy, dz))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -2.50, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 8.00 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -2.50, 1.5))
        ac.snap("anchor_target_wall_north", (0, 4.00, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 2.50, 1.5))
        ac.snap("anchor_target_wall_south", (0, -4.00, 1.5))

        ac.snap("anchor_cam_wall_east", (-2.00, 0, 1.5))
        ac.snap("anchor_target_wall_east", (3.50, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (2.00, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-3.50, 0, 1.5))
