"""
standing_sets/convenience_store.py
==================================
Standing set builder for convenience_store.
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


@register_set("convenience_store")
def build_convenience_store():
    """Convenience store / small grocery — 10.0 × 8.0 × 2.7m. Modern
    gray retail style. The defining elements are TWO DOUBLE-SIDED
    GONDOLA AISLES running N-S through the center, FIVE VERTICAL
    SINGLE-DOOR COMMERCIAL REFRIGERATORS along the north wall (the
    iconic "cooler wall"), an ICE CREAM CHEST FREEZER along the
    east wall, SINGLE-SIDED WALL SHELVING along the west wall, a
    CHECKOUT COUNTER in the SW corner with a CIGARETTE CABINET
    WALL mounted above it, and a STOREFRONT GLASS DOOR offset east
    on the south wall.

    Cinematic vocabulary:
      - The robbery — gun across the counter, "give me the money,
        all of it", clerk's hands going up, robber pacing
      - The clerk reading magazine — dead-eyed graveyard shift,
        bell jingling at door entry
      - The chase down the aisles — cop pursuing suspect, gondolas
        as obstacles, the cross-aisle dodge
      - The midnight beer run — lonely customer at the cooler
        wall, blue light from inside the fridge on their face
      - The post-tragedy comfort buy — character at counter
        buying cigarettes and a lottery ticket
      - The hostage situation — clerk hidden under counter, robber
        pacing the aisles with gun
      - The kid stealing candy — small thief stealthily working
        an aisle, the over-shoulder reveal
      - The Tarantino moment — characters arguing over snacks
        and pop in front of the chest freezer
      - The CCTV reveal — surveillance footage POV from corner
        camera looking down at the counter
      - The energy-drink reach — forensic flashback "what was she
        buying?" close-up on the cooler door opening
      - The end-of-shift cleanup — clerk wiping the counter,
        bringing in the sidewalk display
      - The storefront-window shot — customer visible from the
        outside through glass door, bell ringing as they leave

    Distinguished from existing sets:
      - vs warehouse: retail-organized, customer-facing displays,
        smaller and more curated, has checkout/refrigeration/
        product display features specific to consumer retail.
      - vs office_break_room: not employee space, full retail
        store with multiple aisles and a serving counter.
      - vs restaurant_booth: not for eating, no booth seating,
        all goods are pre-packaged.
      - vs tavern: not a bar, retail-only, no alcohol service.
      - First set with: DOUBLE-SIDED GONDOLA SHELVING running
        through the center (2 aisles), VERTICAL COMMERCIAL
        REFRIGERATORS as a wall of coolers, CHEST ICE CREAM
        FREEZER (horizontal with glass top), CHECKOUT COUNTER
        with CIGARETTE CABINET WALL behind clerk (the iconic
        wall of locked-glass cigarette displays), SINGLE-SIDED
        WALL SHELVING along perimeter wall, STOREFRONT GLASS
        DOOR.

    Layout (origin at floor center; door on SOUTH wall offset east):
      - Floor: LINOLEUM_PALE (institutional polished tile)
      - Walls: WALL_PAINT_OFF_WHITE (clean retail neutral)
      - Ceiling: WALL_PAINT_OFF_WHITE
      - 2 GONDOLA AISLES running N-S through center:
        * Gondola 1 at x=-1.5, y range -1 to +3 (length 4m)
        * Gondola 2 at x=+1.5, y range -1 to +3 (length 4m)
        * Each: 0.80m wide × 4.0m long × 1.80m tall
        * Solid body: STEEL_GREY_DARK (DARK ANCHOR mass
          on each gondola)
        * 4 SHELF SURFACES per side (8 per gondola): each
          0.40m deep × 4.0m long × 0.03m thick at z=0.30,
          0.70, 1.10, 1.50, METAL_BRUSHED_STEEL (lighter
          shelves protrude from each side for visible
          "shelving unit" structure — NB2 paints product
          display on shelves)
      - 5 COMMERCIAL REFRIGERATORS along NORTH wall:
        * Each: 0.78m wide × 0.80m deep × 2.10m tall
        * Body: STEEL_GREY_DARK (the iconic dark cooler
          frame)
        * Glass front door: 0.78 × 0.04 × 1.95m at front
          face, GLASS_CLEAR (Transparent BSDF — NB2 paints
          interior wire shelves with bottles/cans/products
          visible through glass)
        * y center: +3.60 (touching north wall)
        * x centers: -1.6, -0.8, 0.0, +0.8, +1.6 (5 fridges
          centered, with 0.02m visible seams between)
        * The "cooler wall" — full north wall feature
      - ICE CREAM CHEST FREEZER along EAST wall:
        * Rotated parallel to east wall (long axis N-S)
        * Body: 0.80 × 1.50 × 0.85m at (+4.60, -1.5, 0.425),
          STEEL_GREY_DARK
        * Glass top: 0.80 × 1.50 × 0.10m at (+4.60, -1.5,
          0.90), GLASS_CLEAR (NB2 paints ice cream tubs
          visible through glass)
      - SINGLE-SIDED WALL SHELVES along WEST wall:
        * Length: 6.0m (y range -3 to +3)
        * Depth: 0.40m extending into room from wall
        * Back panel: 0.05 × 6.0 × 2.10 at (x=-4.95),
          STEEL_GREY_DARK
        * 5 SHELF SURFACES at z=0.30, 0.70, 1.10, 1.50,
          1.90: each 0.40 × 6.0 × 0.03, METAL_BRUSHED_STEEL
      - CHECKOUT COUNTER (south wall, west portion):
        * Length: 3.0m (x range -4.5 to -1.5)
        * Depth: 0.80m (y range -4.0 to -3.20)
        * Height: 1.10m
        * Front body: 3.0 × 0.80 × 1.10m at (-3, -3.60,
          0.55), STEEL_GREY_DARK
        * Top with overhang: 3.10 × 0.85 × 0.04m at
          (-3, -3.575, 1.12), STONE_COUNTER_LIGHT
        * NB2 paints register, scanner, lottery display,
          impulse buys
      - CIGARETTE CABINET WALL above counter:
        * Mounted on south wall behind clerk
        * x range: -4.5 to -1.5 (matches counter)
        * z range: 1.30 to 2.50 (height 1.20m)
        * Depth: 0.30m extending from wall
        * Body: 3.0 × 0.30 × 1.20m at (-3, -3.85, 1.90),
          WOOD_DARK (warm dark anchor — the locked
          cigarette display)
        * Glass front: 3.0 × 0.04 × 1.20m at (-3, -3.70,
          1.90), GLASS_CLEAR
        * NB2 paints individual cigarette packs in vertical
          columns visible through glass, with wooden
          shelf dividers
      - STOREFRONT GLASS DOOR:
        * South wall, offset east at x=+3
        * 1.0m × 2.10m
        * Door material: GLASS_CLEAR (transparent storefront)
        * Frame trim: METAL_BRUSHED_STEEL (chrome trim)
        * Knob: METAL_BRUSHED_STEEL
      - 8 ceiling fluorescents (4 cols × 2 rows) at energy
        150 — bright commercial retail lighting calibrated
        for white-walled rooms

    Materials — modern gray retail palette:
      - Floor: LINOLEUM_PALE (light institutional tile)
      - Walls: WALL_PAINT_OFF_WHITE (light)
      - Ceiling: WALL_PAINT_OFF_WHITE
      - Gondola bodies: STEEL_GREY_DARK (DARK ANCHOR — 2 large
        masses in center)
      - Gondola shelves: METAL_BRUSHED_STEEL (lighter shelf
        surfaces protruding from dark gondola bodies)
      - Refrigerator bodies: STEEL_GREY_DARK (DARK ANCHOR —
        full N wall)
      - Refrigerator door glass: GLASS_CLEAR
      - Ice cream freezer body: STEEL_GREY_DARK
      - Freezer glass top: GLASS_CLEAR
      - Wall shelf back panel: STEEL_GREY_DARK
      - Wall shelf surfaces: METAL_BRUSHED_STEEL
      - Counter front: STEEL_GREY_DARK (DARK ANCHOR — south
        wall west)
      - Counter top: STONE_COUNTER_LIGHT (light highlight)
      - Cigarette cabinet body: WOOD_DARK (warm dark anchor —
        the iconic display)
      - Cigarette cabinet glass: GLASS_CLEAR
      - Storefront door: GLASS_CLEAR
      - Door trim: METAL_BRUSHED_STEEL (chrome storefront)
      - Door knob: METAL_BRUSHED_STEEL
      - Fluorescent panels: EMISSIVE_FLUORESCENT

    Action zones (8):
      clerk_at_counter_zone     — behind counter (-3, -3.60,
                                  0) facing N — the graveyard-
                                  shift clerk pose, behind
                                  cash register
      customer_at_counter_zone  — at counter front (-3, -2.7,
                                  0) facing S — the customer/
                                  robber/comfort-buyer pose
      browsing_W_aisle_zone     — between W wall shelves and
                                  gondola 1 (-3, 0, 0) facing
                                  E — the W aisle browse pose
      browsing_central_aisle_zone — between the two gondolas
                                    (0, 0, 0) facing E — THE
                                    CHASE BLOCKING POSITION,
                                    the central aisle that
                                    leads to the cooler wall
      browsing_E_aisle_zone     — between gondola 2 and east
                                  wall (+3, 0, 0) facing E —
                                  the E aisle browse pose
      at_freezer_zone           — at ice cream chest freezer
                                  (+3.6, -1.5, 0) facing E —
                                  the meet-cute / Tarantino
                                  argument blocking
      at_fridge_zone            — at refrigerator wall (0,
                                  +2.5, 0) facing N — the
                                  midnight beer run, the
                                  energy-drink reach
      door_entry_zone           — at storefront door (+3,
                                  -3.5, 0) facing N — the
                                  bell-rings entry, the
                                  customer arrival, the
                                  robber's entrance

    Iconic shots:
      - Master wide — camera at SE corner (+4.5, -3.7, 1.7),
        look NW: storefront foreground, full store revealed,
        gondolas + cooler wall + checkout counter visible
      - Down the central aisle — camera at (0, -2, 1.65) look
        N at (0, +3.5, 1.5): tunnel-vision shot through the
        gondolas to the cooler wall
      - The robbery — camera at (-2, -2.5, 1.5) look at
        (-3, -3.6, 1.6): three-quarter on counter showing
        clerk's face above counter top, cigarette cabinet
        looming behind, robber's shoulder in foreground
      - The cooler-wall midnight buy — camera at (0, +1, 1.4)
        look at (0, +3.5, 1.4): customer's POV walking up to
        fridges, the blue light of cooler interiors visible
      - The chest freezer Tarantino — camera at (+1.5, -2,
        1.5) look at (+4.5, -1.5, 1.0): two characters
        argued over the freezer in middle ground, full east
        wall context
      - The CCTV-corner shot — camera at (-4.5, +3.5, 2.5)
        look at (0, -3, 0.5): high corner POV looking down
        at counter and aisles, surveillance camera framing
      - The chase break-out — camera at (+3, -3, 1.65) look
        at (-3, +3, 1.5): diagonal through store, suspect
        running toward the back, cop foreground
      - The clerk's POV reverse — camera at clerk eye level
        (-3, -3.6, 1.65) look S at door (+3, -4, 1.65):
        full view of customer space, door visible at right
      - Ice cream freezer top-down — camera at (+4.6, -1.5,
        1.8) look down: showing the glass top opening up,
        the iconic moment
      - NE-counter master — 22.78mm wide camera at (+4.89,
        -0.96, 1.78) look SW at (1.93, -3.71, 1.0): east
        aisle POV across the gondolas toward checkout counter
        and cigarette cabinet, full store depth visible
    """
    with AssetCollection("convenience_store") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 10.0
        D = 8.0
        H = 2.7
        WALL_T = 0.10
        WALL_S = -D / 2     # -4.0
        WALL_N = +D / 2     # +4.0
        WALL_E = +W / 2     # +5.0
        WALL_W = -W / 2     # -5.0

        # Door (south wall, offset east — main storefront)
        # V3: moved from x=+3 to x=+3.5 to give walker clearance from
        # gondola 3 (now at x=+2.5).
        DOOR_X = +3.5
        DOOR_W = 1.0
        DOOR_H = 2.10

        # Storage door (V3: MOVED from south wall to WEST WALL — physically
        # the storage room is back-of-house, not on the same building face
        # as the storefront entrance).
        STORAGE_DOOR_Y = -3.25         # in clerk workspace y range
        STORAGE_DOOR_W = 0.80          # narrower than storefront (back-of-house)
        STORAGE_DOOR_H = 2.10

        # Gondola aisles — V3: 3 gondolas instead of 2 (more product space)
        # Centers at x = -2.5, 0.0, +2.5 with 1.70m aisles between them
        # and between outer gondolas and wall shelves.
        GOND_X_POSITIONS = [-2.5, 0.0, +2.5]
        GOND_DEPTH = 0.80
        GOND_LENGTH = 3.0
        GOND_H = 1.80
        GOND_Y_C = +0.5             # gondolas y range -1 to +2
        SHELF_Z_LEVELS = [0.30, 0.70, 1.10, 1.50]
        SHELF_DEPTH_PER_SIDE = 0.40
        SHELF_T = 0.03

        # Refrigerators (north wall)
        FRIDGE_W = 0.78
        FRIDGE_D = 0.80
        FRIDGE_H_DIM = 2.10
        FRIDGE_GAP = 0.02
        FRIDGE_Y_C = WALL_N - FRIDGE_D / 2     # +3.60
        FRIDGE_X_CENTERS = [-4.0, -3.2, -2.4, -1.6, -0.8, 0.0, +0.8, +1.6, +2.4, +3.2, +4.0]
        FRIDGE_GLASS_T = 0.04
        FRIDGE_GLASS_INSET_Z = 0.10

        # Ice cream chest freezer (east wall, rotated parallel)
        FREEZER_X_C = WALL_E - 0.40     # +4.60
        FREEZER_Y_C = -1.5
        FREEZER_W_X = 0.80
        FREEZER_L_Y = 1.50
        FREEZER_BODY_H = 0.85
        FREEZER_GLASS_H = 0.10

        # West wall shelves — V3: shortened so they don't overrun the
        # counter. Old: y -3 to +3 (length 6m, going behind counter).
        # New: y -1.7 to +3 (length 4.7m, stops north of counter front
        # at y=-2.0 with 0.30m clearance).
        WSHELF_X_BACK = WALL_W + 0.05      # -4.95
        WSHELF_X_FRONT = WALL_W + 0.40     # -4.60
        WSHELF_X_C = WALL_W + 0.20         # -4.80
        WSHELF_Y_LO = -1.7                 # was -3.0
        WSHELF_Y_HI = +3.0
        WSHELF_LENGTH = WSHELF_Y_HI - WSHELF_Y_LO     # 4.7
        WSHELF_Y_C = (WSHELF_Y_LO + WSHELF_Y_HI) / 2  # +0.65
        WSHELF_LEVELS = [0.30, 0.70, 1.10, 1.50, 1.90]
        WSHELF_DEPTH = 0.40

        # East wall shelves (single-side, mirror of west)
        ESHELF_X_BACK = WALL_E - 0.05      # +4.95
        ESHELF_X_FRONT = WALL_E - 0.40     # +4.60
        ESHELF_X_C = WALL_E - 0.20         # +4.80
        ESHELF_LEVELS = [0.30, 0.70, 1.10, 1.50, 1.90]
        ESHELF_DEPTH = 0.40
        # Sections (y0, y1) — wraps around freezer at y -2.25 to -0.75
        ESHELF_SECTIONS = [
            ('S', (-3.5, -2.25)),       # length 1.25m, south of freezer
            ('N', (-0.75, +3.0)),       # length 3.75m, north of freezer
        ]

        # Checkout counter — V3: L-SHAPED, extends all the way to west
        # wall so west side is closed. Main run x=-5 to -1.5 (length
        # 3.5m), with east L-extension closing off east access to clerk
        # workspace.
        COUNTER_X_LO = WALL_W              # -5.0 (touches west wall)
        COUNTER_X_HI = -1.5
        COUNTER_LENGTH = COUNTER_X_HI - COUNTER_X_LO     # 3.5
        COUNTER_X_C = (COUNTER_X_LO + COUNTER_X_HI) / 2  # -3.25
        COUNTER_DEPTH = 0.80               # along y
        COUNTER_H = 1.10
        COUNTER_TOP_T = 0.04
        COUNTER_OVER = 0.10
        COUNTER_Y_C = -2.40                # y range -2.80 to -2.00

        # Counter L-extension (closes east access to clerk workspace)
        L_EXT_X_HI = COUNTER_X_HI          # -1.5
        L_EXT_X_LO = COUNTER_X_HI - 0.20   # -1.7
        L_EXT_X_C = (L_EXT_X_LO + L_EXT_X_HI) / 2     # -1.6
        L_EXT_W = L_EXT_X_HI - L_EXT_X_LO              # 0.20
        L_EXT_Y_LO = -3.70                  # at cig cabinet front
        L_EXT_Y_HI = -2.00                  # at counter front face
        L_EXT_Y_C = (L_EXT_Y_LO + L_EXT_Y_HI) / 2     # -2.85
        L_EXT_D = L_EXT_Y_HI - L_EXT_Y_LO              # 1.70

        # Cigarette cabinet — V3: extended to full counter back length
        # (was 2m on left only, now 3.5m matching counter).
        CIG_LENGTH = COUNTER_LENGTH        # 3.5 (was 2.0)
        CIG_X_C = COUNTER_X_C              # -3.25 (was -3.5)
        CIG_DEPTH = 0.30
        CIG_H = 1.20
        CIG_Z_BOTTOM = 1.30
        CIG_Z_C = CIG_Z_BOTTOM + CIG_H / 2     # 1.90
        CIG_Y_BACK = WALL_S + 0.05         # -3.95
        CIG_Y_C = WALL_S + CIG_DEPTH / 2   # -3.85
        CIG_GLASS_Y = WALL_S + CIG_DEPTH   # -3.70

        # === MATERIALS ===
        MAT_FLOOR        = "LINOLEUM_PALE"
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_GOND_BODY    = "STEEL_GREY_DARK"
        MAT_SHELF        = "METAL_BRUSHED_STEEL"
        MAT_FRIDGE_BODY  = "STEEL_GREY_DARK"
        MAT_GLASS        = "GLASS_CLEAR"
        MAT_FREEZER_BODY = "STEEL_GREY_DARK"
        MAT_WSHELF_BACK  = "STEEL_GREY_DARK"
        MAT_COUNTER_FRONT = "STEEL_GREY_DARK"
        MAT_COUNTER_TOP  = "STONE_COUNTER_LIGHT"
        MAT_CIG_BODY     = "WOOD_DARK"
        MAT_DOOR         = "GLASS_CLEAR"            # storefront glass door
        MAT_DOOR_TRIM    = "METAL_BRUSHED_STEEL"
        MAT_DOOR_HANDLE  = "METAL_BRUSHED_STEEL"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL with storefront door only ===
        # V3: storage door MOVED to west wall (back-of-house), so south
        # wall now only has the storefront entrance.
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
        _wall_box("wall_S_storefront_lintel",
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
        # === WEST WALL with storage door (V3) ===
        # Storage door is in west wall (back-of-house). Wall split into
        # 2 segments + lintel above door.
        sd_half = STORAGE_DOOR_W / 2
        for label, (y0, y1) in [
            ('S', (WALL_S, STORAGE_DOOR_Y - sd_half)),
            ('N', (STORAGE_DOOR_Y + sd_half, WALL_N)),
        ]:
            seg_d = y1 - y0
            if seg_d <= 0.001: continue
            _wall_box(f"wall_W_{label}", (WALL_T, seg_d, H),
                      (WALL_W - WALL_T / 2, (y0 + y1) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="west", wall_normal=(+1, 0, 0))
        # Lintel above storage door
        sd_lintel_h = H - STORAGE_DOOR_H
        _wall_box("wall_W_storage_lintel",
                  (WALL_T, STORAGE_DOOR_W, sd_lintel_h),
                  (WALL_W - WALL_T / 2, STORAGE_DOOR_Y,
                   STORAGE_DOOR_H + sd_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))

        # === STOREFRONT GLASS DOOR ===
        _interior_door_closed(
            "storefront_door",
            location=(DOOR_X, WALL_S, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=0,
            mat_door=MAT_DOOR,
            mat_trim=MAT_DOOR_TRIM,
            mat_knob=MAT_DOOR_HANDLE,
            knob_side='R',
        )

        # === OUTSIDE GAS STATION BACKDROP ===
        # A virtual wall outside the storefront glass door to show a gas station outside.
        # Height 3.0m, width 4.0m to cover camera viewing angles.
        box("storefront_gas_station_backdrop",
            (4.0, 0.02, 3.0),
            (DOOR_X, WALL_S - 0.8, 1.5),
            material="EMISSIVE_DAYLIGHT_SKY")

        # === STORAGE DOOR (back-of-house, on WEST wall) ===
        # V3: moved from south wall to west wall — physically the
        # storage room is on the back-of-house side, not the same face
        # as the storefront entrance.
        _interior_door_closed(
            "storage_door",
            location=(WALL_W, STORAGE_DOOR_Y, STORAGE_DOOR_H / 2),
            size_wh=(STORAGE_DOOR_W, STORAGE_DOOR_H),
            facing_deg=90,    # door faces east (into store/clerk workspace)
            mat_door="STEEL_GREY_DARK",       # heavy back-of-house door
            mat_trim=MAT_WALL,
            mat_knob=MAT_DOOR_HANDLE,
            knob_side='L',
        )

        # === GONDOLA AISLES (3 double-sided shelving units, V3) ===
        # V3: 3 gondolas at x=-2.5, 0, +2.5 (was 2 at -1.5, +1.5).
        # 4 aisles between/around them, each 1.70m wide.
        for idx, gx in enumerate(GOND_X_POSITIONS, start=1):
            tag = f"{idx}"
            # Main body (DARK ANCHOR)
            box(f"gondola_{tag}_body",
                (GOND_DEPTH, GOND_LENGTH, GOND_H),
                (gx, GOND_Y_C, GOND_H / 2),
                material=MAT_GOND_BODY)
            # Shelves on each side (4 levels per side, 8 per gondola)
            for side, side_offset in [('W', -SHELF_DEPTH_PER_SIDE / 2),
                                       ('E', +SHELF_DEPTH_PER_SIDE / 2)]:
                shelf_x_c = gx + side_offset
                for level_idx, sz in enumerate(SHELF_Z_LEVELS, start=1):
                    box(f"gondola_{tag}_shelf_{side}_L{level_idx}",
                        (SHELF_DEPTH_PER_SIDE, GOND_LENGTH, SHELF_T),
                        (shelf_x_c, GOND_Y_C, sz),
                        material=MAT_SHELF)

        # === COMMERCIAL REFRIGERATORS (5 along north wall) ===
        for idx, fx in enumerate(FRIDGE_X_CENTERS, start=1):
            # Hollow Body Assembly (DARK ANCHOR)
            panel_t = 0.02
            # Left panel
            box(f"fridge_{idx}_side_L",
                (panel_t, FRIDGE_D, FRIDGE_H_DIM),
                (fx - FRIDGE_W / 2 + panel_t / 2, FRIDGE_Y_C, FRIDGE_H_DIM / 2),
                material=MAT_FRIDGE_BODY)
            # Right panel
            box(f"fridge_{idx}_side_R",
                (panel_t, FRIDGE_D, FRIDGE_H_DIM),
                (fx + FRIDGE_W / 2 - panel_t / 2, FRIDGE_Y_C, FRIDGE_H_DIM / 2),
                material=MAT_FRIDGE_BODY)
            # Back panel
            box(f"fridge_{idx}_back",
                (FRIDGE_W - 2 * panel_t, panel_t, FRIDGE_H_DIM),
                (fx, WALL_N - panel_t / 2, FRIDGE_H_DIM / 2),
                material=MAT_FRIDGE_BODY)
            # Top panel
            box(f"fridge_{idx}_top",
                (FRIDGE_W - 2 * panel_t, FRIDGE_D - panel_t, panel_t),
                (fx, FRIDGE_Y_C - panel_t / 2, FRIDGE_H_DIM - panel_t / 2),
                material=MAT_FRIDGE_BODY)
            # Bottom kickplate
            box(f"fridge_{idx}_bottom",
                (FRIDGE_W - 2 * panel_t, FRIDGE_D - panel_t, 0.10),
                (fx, FRIDGE_Y_C - panel_t / 2, 0.05),
                material=MAT_FRIDGE_BODY)
            # Glass front door (south face)
            glass_y = FRIDGE_Y_C - FRIDGE_D / 2 + FRIDGE_GLASS_T / 2
            glass_h = FRIDGE_H_DIM - 2 * FRIDGE_GLASS_INSET_Z
            box(f"fridge_{idx}_glass",
                (FRIDGE_W - 2 * panel_t, FRIDGE_GLASS_T, glass_h),
                (fx, glass_y, FRIDGE_H_DIM / 2),
                material=MAT_GLASS)

        # === ICE CREAM CHEST FREEZER (along east wall) ===
        # Body
        box("freezer_body",
            (FREEZER_W_X, FREEZER_L_Y, FREEZER_BODY_H),
            (FREEZER_X_C, FREEZER_Y_C, FREEZER_BODY_H / 2),
            material=MAT_FREEZER_BODY)
        # Glass top
        box("freezer_glass_top",
            (FREEZER_W_X, FREEZER_L_Y, FREEZER_GLASS_H),
            (FREEZER_X_C, FREEZER_Y_C,
             FREEZER_BODY_H + FREEZER_GLASS_H / 2),
            material=MAT_GLASS)
        # Freezer products facade (inside the freezer, visible through the glass top)
        freezer_facade = box("freezer_products_facade",
                             (FREEZER_W_X - 0.04, FREEZER_L_Y - 0.04, 0.01),
                             (FREEZER_X_C, FREEZER_Y_C, FREEZER_BODY_H + 0.006),
                             material="PAPER_WHITE")
        freezer_facade["wants_texture"] = True
        freezer_facade["texture_id"] = "freezer_products"
        freezer_facade["fallback_color"] = (0.9, 0.9, 0.9, 1.0)

        SHELF_SIDE_T = 0.04
        # === SINGLE-SIDED WALL SHELVES (west wall) ===
        # V3: shortened to y -1.7 to +3 (was -3 to +3). Stops just
        # north of counter front (y=-2.0) with 0.30m clearance.
        wshelf_len_adj = WSHELF_LENGTH - 2 * SHELF_SIDE_T
        # Back panel
        box("wshelf_back",
            (0.05, wshelf_len_adj, 2.10),
            (WSHELF_X_BACK, WSHELF_Y_C, 1.05),
            material=MAT_WSHELF_BACK)
        # Side panels to close the gaps
        box("wshelf_side_S",
            (WSHELF_DEPTH, SHELF_SIDE_T, 2.10),
            (WSHELF_X_C, WSHELF_Y_LO + SHELF_SIDE_T / 2, 1.05),
            material=MAT_WSHELF_BACK)
        box("wshelf_side_N",
            (WSHELF_DEPTH, SHELF_SIDE_T, 2.10),
            (WSHELF_X_C, WSHELF_Y_HI - SHELF_SIDE_T / 2, 1.05),
            material=MAT_WSHELF_BACK)
        # 5 shelf surfaces
        for level_idx, sz in enumerate(WSHELF_LEVELS, start=1):
            box(f"wshelf_L{level_idx}",
                (WSHELF_DEPTH, wshelf_len_adj, SHELF_T),
                (WSHELF_X_C, WSHELF_Y_C, sz),
                material=MAT_SHELF)

        # === SINGLE-SIDED WALL SHELVES (east wall, V2 added) ===
        # Two sections wrapping around the freezer:
        #   south section: y -3.5 to -2.25 (length 1.25m)
        #   north section: y -0.75 to +3.0 (length 3.75m)
        for sec_label, (sec_y0, sec_y1) in ESHELF_SECTIONS:
            sec_len = sec_y1 - sec_y0
            sec_y_c = (sec_y0 + sec_y1) / 2
            sec_len_adj = sec_len - 2 * SHELF_SIDE_T
            # Back panel
            box(f"eshelf_{sec_label}_back",
                (0.05, sec_len_adj, 2.10),
                (ESHELF_X_BACK, sec_y_c, 1.05),
                material=MAT_WSHELF_BACK)
            # Side panels to close the gaps
            box(f"eshelf_{sec_label}_side_S",
                (ESHELF_DEPTH, SHELF_SIDE_T, 2.10),
                (ESHELF_X_C, sec_y0 + SHELF_SIDE_T / 2, 1.05),
                material=MAT_WSHELF_BACK)
            box(f"eshelf_{sec_label}_side_N",
                (ESHELF_DEPTH, SHELF_SIDE_T, 2.10),
                (ESHELF_X_C, sec_y1 - SHELF_SIDE_T / 2, 1.05),
                material=MAT_WSHELF_BACK)
            # 5 shelf surfaces
            for level_idx, sz in enumerate(ESHELF_LEVELS, start=1):
                box(f"eshelf_{sec_label}_L{level_idx}",
                    (ESHELF_DEPTH, sec_len_adj, SHELF_T),
                    (ESHELF_X_C, sec_y_c, sz),
                    material=MAT_SHELF)

        # === CHECKOUT COUNTER (L-shape, V3) ===
        # V3: counter extends all the way to west wall (length 3.5m) so
        # west side is closed. East side closed by L-extension running
        # from counter south face to cig cabinet front.
        # Front body (main counter)
        box("counter_front",
            (COUNTER_LENGTH, COUNTER_DEPTH, COUNTER_H),
            (COUNTER_X_C, COUNTER_Y_C, COUNTER_H / 2),
            material=MAT_COUNTER_FRONT)
        # Counter top with overhang on N (customer side) and ends
        box("counter_top",
            (COUNTER_LENGTH + COUNTER_OVER,
             COUNTER_DEPTH + COUNTER_OVER / 2,
             COUNTER_TOP_T),
            (COUNTER_X_C, COUNTER_Y_C - COUNTER_OVER / 4,
             COUNTER_H + COUNTER_TOP_T / 2),
            material=MAT_COUNTER_TOP)

        # L-EXTENSION on east end (closes east access to clerk space)
        box("counter_L_ext_front",
            (L_EXT_W, L_EXT_D, COUNTER_H),
            (L_EXT_X_C, L_EXT_Y_C, COUNTER_H / 2),
            material=MAT_COUNTER_FRONT)
        # L-extension top
        box("counter_L_ext_top",
            (L_EXT_W, L_EXT_D, COUNTER_TOP_T),
            (L_EXT_X_C, L_EXT_Y_C, COUNTER_H + COUNTER_TOP_T / 2),
            material=MAT_COUNTER_TOP)

        # === CIGARETTE CABINET WALL ===
        # Hollow Body Assembly (mounted on south wall above counter)
        panel_t = 0.02
        # Left panel
        box("cig_cabinet_side_L",
            (panel_t, CIG_DEPTH, CIG_H),
            (CIG_X_C - CIG_LENGTH / 2 + panel_t / 2, CIG_Y_C, CIG_Z_C),
            material=MAT_CIG_BODY)
        # Right panel
        box("cig_cabinet_side_R",
            (panel_t, CIG_DEPTH, CIG_H),
            (CIG_X_C + CIG_LENGTH / 2 - panel_t / 2, CIG_Y_C, CIG_Z_C),
            material=MAT_CIG_BODY)
        # Back panel
        box("cig_cabinet_back",
            (CIG_LENGTH - 2 * panel_t, panel_t, CIG_H),
            (CIG_X_C, WALL_S + panel_t / 2, CIG_Z_C),
            material=MAT_CIG_BODY)
        # Top panel
        box("cig_cabinet_top",
            (CIG_LENGTH - 2 * panel_t, CIG_DEPTH - panel_t, panel_t),
            (CIG_X_C, CIG_Y_C + panel_t / 2, CIG_Z_C + CIG_H / 2 - panel_t / 2),
            material=MAT_CIG_BODY)
        # Bottom panel
        box("cig_cabinet_bottom",
            (CIG_LENGTH - 2 * panel_t, CIG_DEPTH - panel_t, panel_t),
            (CIG_X_C, CIG_Y_C + panel_t / 2, CIG_Z_C - CIG_H / 2 + panel_t / 2),
            material=MAT_CIG_BODY)
        # Glass front
        box("cig_cabinet_glass",
            (CIG_LENGTH - 2 * panel_t, 0.04, CIG_H),
            (CIG_X_C, CIG_GLASS_Y, CIG_Z_C),
            material=MAT_GLASS)

        # === MAGAZINE RACK ===
        # Backed against south wall at x = 2.0.
        # Width: 0.8m, depth: 0.40m, height: 1.4m.
        box("magazine_rack", (0.8, 0.4, 1.4), (2.0, WALL_S + 0.20, 0.7), material="WOOD_DARK")
        mag_facade = box("magazine_rack_facade",
                         (0.76, 0.01, 1.36),
                         (2.0, WALL_S + 0.40 + 0.005, 0.7),
                         material="PAPER_WHITE")
        mag_facade["wants_texture"] = True
        mag_facade["texture_id"] = "magazine_rack"
        mag_facade["fallback_color"] = (0.8, 0.8, 0.8, 1.0)

        # === BEVERAGE / COFFEE STATION (south wall, east of ATM) ===
        # Centered at x = 0.6, backed against south wall (y = -4.0).
        # Width: 1.6m, depth: 0.70m, height: 1.0m.
        BEV_X_C = 0.6
        BEV_Y_C = WALL_S + 0.35            # -3.65
        BEV_W = 1.6
        BEV_D = 0.7
        BEV_H = 1.0
        BEV_TOP_T = 0.04
        
        # 1. Cabinet Base (DARK WOOD matching MAT_CIG_BODY)
        box("beverage_counter_front",
            (BEV_W, BEV_D, BEV_H),
            (BEV_X_C, BEV_Y_C, BEV_H / 2),
            material=MAT_CIG_BODY)
            
        # 2. Solid Surface Countertop (STONE_COUNTER_LIGHT)
        box("beverage_counter_top",
            (BEV_W + 0.04, BEV_D + 0.02, BEV_TOP_T),
            (BEV_X_C, BEV_Y_C - 0.01, BEV_H + BEV_TOP_T / 2),
            material=MAT_COUNTER_TOP)
            
        # 3. Built-in Front Cup Dispensers & Trash chute (on the north face, y = -3.30)
        bev_front_y = BEV_Y_C + BEV_D / 2   # -3.30
        
        # 4 circular cup dispenser faces and cups nesting inside
        # Spaced out at x = 0.0, 0.2, 0.4, 0.6 relative to center (0.6)
        for c_idx, offset_x in enumerate([0.0, 0.2, 0.4, 0.6]):
            disp_x = BEV_X_C + offset_x
            # Dispenser rings
            cylinder(f"beverage_cup_dispenser_{c_idx}",
                     0.08, 0.01,
                     (disp_x, bev_front_y - 0.005, 0.7),
                     rotation=(90, 0, 0),
                     material="PLASTIC_BLACK")
            # Nested white cups sticking out slightly
            cylinder(f"beverage_cups_{c_idx}",
                     0.07, 0.08,
                     (disp_x, bev_front_y + 0.03, 0.7),
                     rotation=(90, 0, 0),
                     material="PAPER_WHITE")
                     
        # Built-in trash chute frame and slot on left side (x = 0.6 - 0.6 = 0.0)
        box("beverage_trash_frame",
            (0.22, 0.01, 0.15),
            (BEV_X_C - 0.6, bev_front_y - 0.005, 0.7),
            material="PLASTIC_BLACK")
        box("beverage_trash_opening",
            (0.18, 0.015, 0.11),
            (BEV_X_C - 0.6, bev_front_y - 0.002, 0.7),
            material="STEEL_GREY_DARK")

        # 4. On-top Equipment: Dedicated Coffee Brewers (left)
        # Urn base tray (re-centered to x = BEV_X_C - 0.45 = 0.15, width 0.55)
        box("beverage_urn_base",
            (0.55, 0.45, 0.05),
            (BEV_X_C - 0.45, BEV_Y_C, BEV_H + BEV_TOP_T + 0.025),
            material="PLASTIC_BLACK")
        # Urn 1 (re-centered to x = BEV_X_C - 0.55 = 0.05)
        cylinder("beverage_urn_1_body",
                 0.09, 0.45,
                 (BEV_X_C - 0.55, BEV_Y_C, BEV_H + BEV_TOP_T + 0.05 + 0.225),
                 material="METAL_BRUSHED_STEEL")
        cylinder("beverage_urn_1_lid",
                 0.095, 0.03,
                 (BEV_X_C - 0.55, BEV_Y_C, BEV_H + BEV_TOP_T + 0.05 + 0.45 + 0.015),
                 material="PLASTIC_BLACK")
        box("beverage_urn_1_nozzle",
            (0.04, 0.08, 0.08),
            (BEV_X_C - 0.55, BEV_Y_C + 0.12, BEV_H + BEV_TOP_T + 0.20),
            material="PLASTIC_BLACK")
        # Urn 2 (re-centered to x = BEV_X_C - 0.35 = 0.25)
        cylinder("beverage_urn_2_body",
                 0.09, 0.45,
                 (BEV_X_C - 0.35, BEV_Y_C, BEV_H + BEV_TOP_T + 0.05 + 0.225),
                 material="METAL_BRUSHED_STEEL")
        cylinder("beverage_urn_2_lid",
                 0.095, 0.03,
                 (BEV_X_C - 0.35, BEV_Y_C, BEV_H + BEV_TOP_T + 0.05 + 0.45 + 0.015),
                 material="PLASTIC_BLACK")
        box("beverage_urn_2_nozzle",
            (0.04, 0.08, 0.08),
            (BEV_X_C - 0.35, BEV_Y_C + 0.12, BEV_H + BEV_TOP_T + 0.20),
            material="PLASTIC_BLACK")

        # 5. On-top Equipment: Specialized Cappuccino Dispenser (right, re-centered to x = BEV_X_C + 0.50 = 1.10)
        box("beverage_capp_body",
            (0.45, 0.45, 0.55),
            (BEV_X_C + 0.50, BEV_Y_C, BEV_H + BEV_TOP_T + 0.275),
            material="PLASTIC_BLACK")
        # Cappuccino dispenser display with custom graphics texture
        capp_disp = box("beverage_capp_display",
                        (0.41, 0.01, 0.35),
                        (BEV_X_C + 0.50, BEV_Y_C + 0.221, BEV_H + BEV_TOP_T + 0.32),
                        material="PAPER_WHITE")
        capp_disp["wants_texture"] = True
        capp_disp["texture_id"] = "cappuccino_dispenser"
        capp_disp["fallback_color"] = (0.2, 0.1, 0.05, 1.0)
        # Cappuccino nozzles
        cylinder("beverage_capp_nozzle_L",
                 0.015, 0.08,
                 (BEV_X_C + 0.40, BEV_Y_C + 0.21, BEV_H + BEV_TOP_T + 0.04),
                 material="METAL_BRUSHED_STEEL")
        cylinder("beverage_capp_nozzle_R",
                 0.015, 0.08,
                 (BEV_X_C + 0.60, BEV_Y_C + 0.21, BEV_H + BEV_TOP_T + 0.04),
                 material="METAL_BRUSHED_STEEL")

        # 6. On-top Equipment: Condiment Organizer (middle, re-centered to x = BEV_X_C + 0.05 = 0.65)
        box("beverage_condiment_base",
            (0.25, 0.35, 0.12),
            (BEV_X_C + 0.05, BEV_Y_C, BEV_H + BEV_TOP_T + 0.06),
            material="PLASTIC_BLACK")
        box("beverage_condiment_packets",
            (0.22, 0.32, 0.08),
            (BEV_X_C + 0.05, BEV_Y_C, BEV_H + BEV_TOP_T + 0.14),
            material="PAPER_WHITE")

        # === LIGHTING ===
        # 8 ceiling fluorescents (4 cols × 2 rows) at energy 150
        for fx in [-3.5, -1.0, +1.0, +3.5]:
            for fy in [-1.5, +1.5]:
                _ceiling_fluorescent(
                    f"ceil_fluor_{fx:+.1f}_{fy:+.1f}".replace('+', 'p').replace('-', 'n').replace('.', '_'),
                    location_xy=(fx, fy),
                    ceiling_z=H,
                    size_xy=(1.20, 0.30),
                    light_energy=150)

        # === ACTION ZONES ===

        # clerk_at_counter_zone — IN clerk workspace behind counter
        # V2: position updated — clerk workspace now exists between
        # counter back (y=-2.80) and cig cabinet (y=-3.70).
        action_zone(ac, "clerk_at_counter_zone",
                    (COUNTER_X_C, -3.25, 0),
                    facing_deg=0,    # facing N (toward customers/store)
                    archetype_tags=[
                        "single_standing",
                        "single_close", "behind_counter",
                        "the_clerk_pose",
                        "the_graveyard_shift_pose",
                        "the_cashier_pose",
                        "behind_register",
                        "the_robbery_victim_pose",
                        "the_clerk_reading_magazine",
                        "cigarette_wall_behind",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # at_storage_door_zone — clerk going through back-of-house door
        # V3: storage door now on WEST wall, not south wall.
        action_zone(ac, "at_storage_door_zone",
                    (WALL_W + 0.50, STORAGE_DOOR_Y, 0),
                    facing_deg=270,    # facing W (toward storage door on west wall)
                    archetype_tags=[
                        "doorway_threshold", "single_entry",
                        "going_to_storage",
                        "the_clerk_supplies_run",
                        "back_of_house_access",
                        "the_clerk_disappears_pose",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # customer_at_counter_zone — at counter front
        # V2: counter front now at y=-2.0 (pulled forward from south wall)
        action_zone(ac, "customer_at_counter_zone",
                    (COUNTER_X_C, -1.5, 0),
                    facing_deg=180,    # facing S (toward clerk)
                    archetype_tags=[
                        "single_standing",
                        "single_close", "at_counter",
                        "the_customer_pose",
                        "buying_at_register",
                        "the_robber_at_counter",
                        "the_comfort_buy_pose",
                        "asking_for_cigarettes",
                        "facing_clerk_across_counter",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # browsing_W_aisle_zone — between W wall shelves and gondola 1
        # V3: gondola 1 now at x=-2.5 (was -1.5); W aisle now at x=-3.75
        action_zone(ac, "browsing_W_aisle_zone",
                    (-3.75, 0, 0),
                    facing_deg=90,    # facing E (toward gondola 1)
                    archetype_tags=[
                        "single_close", "in_W_aisle",
                        "browsing_shelves",
                        "the_aisle_browse_pose",
                        "between_wall_shelves_and_gondola",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # browsing_central_aisle_zone — between gondola 1 and gondola 2
        # V3: with 3 gondolas, this is the aisle between the W and
        # center gondolas. Customer is in the middle aisle of the store.
        action_zone(ac, "browsing_central_aisle_zone",
                    (-1.25, 0, 0),
                    facing_deg=90,
                    archetype_tags=[
                        "single_close", "in_central_aisle",
                        "browsing_shelves",
                        "the_chase_blocking_position",
                        "between_two_gondolas",
                        "central_axis_facing_cooler_wall",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # browsing_E_aisle_zone — between gondola 3 and east shelves
        # V3: gondola 3 at x=+2.5 (new); E aisle now at x=+3.75
        action_zone(ac, "browsing_E_aisle_zone",
                    (+3.75, 0, 0),
                    facing_deg=90,
                    archetype_tags=[
                        "single_close", "in_E_aisle",
                        "browsing_shelves",
                        "between_gondola_and_east_wall_shelves",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # at_freezer_zone — at ice cream chest freezer
        # V3: gondola 3 east face at +2.90, freezer west face at +4.20
        action_zone(ac, "at_freezer_zone",
                    (+3.55, FREEZER_Y_C, 0),
                    facing_deg=90,    # facing E (toward freezer)
                    archetype_tags=[
                        "single_close", "at_ice_cream_freezer",
                        "the_meet_cute_pose",
                        "the_tarantino_freezer_argument",
                        "reaching_into_chest_freezer",
                        "the_late_night_ice_cream_run",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # at_fridge_zone — at refrigerator wall
        # V2: gondolas shortened to give cooler-browse space; customer
        # now has 1.20m clearance between gondola N end (y=+2.0) and
        # fridge front (y=+3.20).
        action_zone(ac, "at_fridge_zone",
                    (0, +2.6, 0),
                    facing_deg=0,    # facing N (toward fridges)
                    archetype_tags=[
                        "single_close", "at_cooler_wall",
                        "the_midnight_beer_run",
                        "the_energy_drink_reach",
                        "opening_fridge_door",
                        "the_blue_light_on_face",
                        "what_was_she_buying_forensic_pose",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # door_entry_zone — at storefront entrance
        action_zone(ac, "door_entry_zone",
                    (DOOR_X, WALL_S + 0.5, 0),
                    facing_deg=0,    # facing N (entering)
                    archetype_tags=[
                        "doorway_threshold", "single_entry",
                        "entering_store",
                        "the_bell_rings_entry",
                        "the_customer_arrival",
                        "the_robber_entrance",
                        "storefront_threshold",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # coffee_station_zone — standing at coffee station
        action_zone(ac, "coffee_station_zone",
                    (0.6, -3.0, 0),
                    facing_deg=180,    # facing S (toward coffee station)
                    archetype_tags=[
                        "single_close", "at_coffee_station",
                        "making_coffee", "pouring_coffee",
                        "customer_pose"
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # at_magazine_rack_zone — standing at magazine rack
        action_zone(ac, "at_magazine_rack_zone",
                    (2.0, -3.0, 0),
                    facing_deg=180,    # facing S (toward magazine rack)
                    archetype_tags=[
                        "single_close", "at_magazine_rack",
                        "reading_magazine", "customer_pose"
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("counter_top_C",
                (COUNTER_X_C, COUNTER_Y_C, COUNTER_H + COUNTER_TOP_T))
        ac.snap("counter_top_E_register",
                (COUNTER_X_C + COUNTER_LENGTH / 2 - 0.40,
                 COUNTER_Y_C, COUNTER_H + COUNTER_TOP_T))
        ac.snap("counter_top_W_lottery",
                (COUNTER_X_C - COUNTER_LENGTH / 2 + 0.40,
                 COUNTER_Y_C, COUNTER_H + COUNTER_TOP_T))
        ac.snap("freezer_top_C",
                (FREEZER_X_C, FREEZER_Y_C,
                 FREEZER_BODY_H + FREEZER_GLASS_H))
        ac.snap("magazine_rack_top", (2.0, WALL_S + 0.20, 1.4))
        ac.snap("cig_cabinet_glass_C",
                (CIG_X_C, CIG_GLASS_Y, CIG_Z_C))
        for idx, fx in enumerate(FRIDGE_X_CENTERS, start=1):
            ac.snap(f"fridge_{idx}_glass_face",
                    (fx, FRIDGE_Y_C - FRIDGE_D / 2, FRIDGE_H_DIM / 2))
        for idx, gx in enumerate(GOND_X_POSITIONS, start=1):
            tag = f"{idx}"
            ac.snap(f"gondola_{tag}_face_W",
                    (gx - GOND_DEPTH / 2, GOND_Y_C, GOND_H / 2))
            ac.snap(f"gondola_{tag}_face_E",
                    (gx + GOND_DEPTH / 2, GOND_Y_C, GOND_H / 2))
            ac.snap(f"gondola_{tag}_endcap_S",
                    (gx, GOND_Y_C - GOND_LENGTH / 2, GOND_H / 2))
            ac.snap(f"gondola_{tag}_endcap_N",
                    (gx, GOND_Y_C + GOND_LENGTH / 2, GOND_H / 2))

        # Wall shelves snaps
        ac.snap("wall_shelves_W_face", (WSHELF_X_FRONT, WSHELF_Y_C, 1.05))
        ac.snap("wall_shelves_E_S_face", (ESHELF_X_FRONT, -2.875, 1.05))
        ac.snap("wall_shelves_E_N_face", (ESHELF_X_FRONT, 1.125, 1.05))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -2.50, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 8.00 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -2.50, 1.5))
        ac.snap("anchor_target_wall_north", (0, 4.00, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 2.50, 1.5))
        ac.snap("anchor_target_wall_south", (0, -4.00, 1.5))

        ac.snap("anchor_cam_wall_east", (-3.50, 0, 1.5))
        ac.snap("anchor_target_wall_east", (5.00, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (3.50, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-5.00, 0, 1.5))

        # Master NE-counter — 22.78mm wide from NE area looking SW
        # toward checkout counter. Captures counter, gondola aisles,
        # and cigarette cabinet wall in one wide establishing frame.
        # Position / aim derived from manual Blender camera placement.
        ne_cam = ac.snap("anchor_cam_master_ne_counter",
                         (4.8937, -0.9572, 1.7848))
        ne_cam["focal_length"] = 22.78
        ac.snap("anchor_target_master_ne_counter", (1.93, -3.71, 1.0))

        # Master camera: SW overview — ultra-wide overhead from the
        # lottery/west end of the counter looking NE across the store.
        # Captures counter run, aisles, and fridge wall in a sweeping
        # surveillance-style establishing frame.
        # Position / aim derived from manual Blender camera placement.
        sw_cam = ac.snap("anchor_cam_master_sw_overview",
                         (-4.94, -3.07, 1.90))
        sw_cam["focal_length"] = 17.84
        ac.snap("anchor_target_master_sw_overview", (-1.85, -2.53, 1.0))

        # Master camera: NE overview — ultra-wide overhead from the
        # NE fridge corner looking SW toward the counter and entrance.
        # Mirrors the SW overview from the opposite diagonal corner.
        # Position / aim derived from manual Blender camera placement.
        ne_ov_cam = ac.snap("anchor_cam_master_ne_overview",
                            (4.79, -1.79, 2.08))
        ne_ov_cam["focal_length"] = 30.81
        ac.snap("anchor_target_master_ne_overview", (0.87, -2.86, 1.0))

        # Master camera: NW aisle — ultra-wide from the NW fridge
        # corner looking SE down the gondola aisles toward the counter
        # and entrance. Nearly level angle captures aisle depth.
        # Position / aim derived from manual Blender camera placement.
        nw_cam = ac.snap("anchor_cam_master_nw_aisle",
                         (-4.55, 2.54, 1.70))
        nw_cam["focal_length"] = 17.84
        ac.snap("anchor_target_master_nw_aisle", (0.47, 3.63, 1.0))

        # Master camera: W counter — ultra-wide from the west wall
        # mid-store looking SE toward the checkout counter and entrance.
        # Position / aim derived from manual Blender camera placement.
        w_cam = ac.snap("anchor_cam_master_w_counter",
                        (-4.57, -0.55, 1.80))
        w_cam["focal_length"] = 17.84
        ac.snap("anchor_target_master_w_counter", (-1.00, -3.76, 1.0))

        # Master camera: E counter — mid-focal from the east aisle
        # area looking west toward the checkout counter. Tighter lens
        # than the ultra-wide overviews for a more focused counter view.
        # Position / aim derived from manual Blender camera placement.
        e_cam = ac.snap("anchor_cam_master_e_counter",
                        (2.13, -1.59, 1.63))
        e_cam["focal_length"] = 28.45
        ac.snap("anchor_target_master_e_counter", (-3.12, -3.25, 1.0))
