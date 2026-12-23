"""
standing_sets/apartment_loft.py
===============================
Standing set builder for apartment_loft.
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


@register_set("apartment_loft")
def build_apartment_loft():
    """Apartment loft — 8.0m × 9.0m × 3.5m. Single open-plan urban
    loft: hardwood floor, exposed brick on north wall, large
    industrial window with fire escape platform outside, kitchen
    along east wall, living area in south-center, bedroom alcove
    in northwest corner separated by a 1.4m half-wall divider.

    The first set with: open-plan single-room (kitchen + living +
    bed all in one), exposed brick wall, fire escape, bedroom alcove
    with half-wall divider, and high ceiling (3.5m vs typical 2.7m).

    Cinematic vocabulary:
      - The artist's loft, the writer's loft, the detective's
        apartment — the iconic urban-creative space
      - The case board on the brick wall (mystery/thriller)
      - The lonely city dweller looking out at the skyline
      - Morning routine: coffee at counter, light through
        industrial windows, jazz on the radio
      - The breakup conversation — open plan means no escape,
        characters cannot retreat to another room
      - The friend stops by, sits at the counter while host
        cooks — the casual urban hospitality beat
      - Dancing in the living room, music playing
      - Reading on the couch, late-night work at desk
      - Climbing out the fire escape — smoke break, getting
        air, watching the city from above
      - The fire escape as a private exterior — an escape
        from inside, but still anchored to the building
      - The bedroom alcove as a SEMI-PRIVATE intimate space —
        actor calls out from bed, partially visible from main
        space; the morning waking-up beat
      - The "I made it in the city" beat (looking at the
        cityscape through industrial window)

    Distinguished from existing sets:
      - vs house_living_room: SINGLE OPEN-PLAN ROOM (not
        separated rooms), urban industrial vs suburban
        residential, hardwood floor + brick + steel vs
        carpet + drywall + wood trim
      - vs hotel_room: lived-in personal space with kitchen
        and bedroom, not transient lodging
      - vs office: residential, has bed + sofa + kitchen
      - vs warehouse: smaller, residential, much more
        furniture and finished surfaces
      - First set with a HALF-WALL room divider and
        first set with a FIRE ESCAPE exterior platform

    Layout (origin at floor center, door on SOUTH wall east):
      - Floor: WOOD_MEDIUM (iconic loft hardwood, warm tone)
      - North wall (entire wall): RUSTED_METAL_WARM
        (representing exposed brick — warm orange-brown
        reads as old brick; NB2 paints brick texture
        from prompt context). One large 3.0m × 2.0m
        industrial multi-pane window centered on this wall.
      - East, west, south walls: WALL_PAINT_OFF_WHITE
      - Ceiling: WALL_PAINT_OFF_WHITE (3.5m high — loft scale)
      - BEDROOM ALCOVE in NW corner:
        * Half-wall divider at y=+1.0, from WALL_W to x=-1.0
          (3.0m long, 1.4m tall) — separates alcove from main
          space without isolating it; actor in bed can be
          partially visible from main space
        * Queen bed with headboard against WALL_W, foot
          extending east; pivot at (-3.95, +2.75)
        * 2 side tables flanking the bed (north and south
          sides of mattress)
      - LIVING AREA in south-center of main space:
        * 3-seat sofa at (-1.5, -2.0) facing north (sitter
          looks toward window/brick wall — the iconic
          "watching the city through industrial window" beat)
        * Coffee table at (-1.5, -0.30), 1.20m × 0.60m
        * Armchair at (0, -0.30) facing west (toward sofa
          group across coffee table — completes conversation
          pit)
      - KITCHEN along east wall:
        * Counter from y=-1.0 to +3.0 (4m long × 0.5m deep,
          0.92m tall) with STONE_COUNTER_LIGHT top
          (Formica/laminate) and WOOD_DARK front cabinets
        * Sink at (+3.75, +0.5) — kitchen_sink_basin
        * Stove top at (+3.75, +1.5) — STEEL_GREY_DARK
        * Refrigerator at NE corner (+3.675, +3.40),
          0.65m × 0.80m × 1.80m, METAL_BRUSHED_STEEL
      - DOOR on south wall offset east at x=+2.5 (the
        loft's front door)
      - LARGE NORTH WINDOW: 3.0m wide × 2.0m tall industrial
        multi-pane (with mullion crosses), at x=-1 to +2,
        z=1.0 to 3.0, GLASS_CLEAR with STEEL_GREY_DARK frame
      - FIRE ESCAPE platform outside north window:
        * 1.5m × 0.8m metal grate platform at z=0.05
          (simulating second-story fire escape)
        * Railing on north, east, west sides at z=1.05
        * Material: RUSTED_METAL_WARM (old urban iron)

    Materials — urban industrial loft vocabulary:
      - Floor: WOOD_MEDIUM (warm hardwood)
      - North brick wall: RUSTED_METAL_WARM (exposed brick)
      - Other walls: WALL_PAINT_OFF_WHITE
      - Ceiling: WALL_PAINT_OFF_WHITE
      - Half-wall divider: WALL_PAINT_OFF_WHITE
      - Door: WOOD_DARK with STEEL_GREY_DARK trim
      - Window glass: GLASS_CLEAR
      - Window frame & mullions: STEEL_GREY_DARK
      - Fire escape (platform + rails): RUSTED_METAL_WARM
      - Sofa: FABRIC_NEUTRAL (NB2 paints upholstery color)
      - Armchair: FABRIC_NEUTRAL
      - Coffee table: WOOD_DARK
      - Bed frame: WOOD_DARK
      - Bed soft (mattress, pillows, comforter): FABRIC_NEUTRAL
      - Side tables: WOOD_DARK
      - Kitchen counter top: STONE_COUNTER_LIGHT
      - Kitchen counter front: WOOD_DARK
      - Stove top: STEEL_GREY_DARK
      - Refrigerator: METAL_BRUSHED_STEEL
      - Sink basin: METAL_BRUSHED_STEEL
      - Pendant fixtures: STEEL_GREY_DARK base +
        EMISSIVE_WARM_PRACTICAL shade

    Action zones (7):
      sofa_zone               — actor seated on 3-seat sofa,
                                facing north (toward window —
                                the watching-the-city pose)
      armchair_zone           — actor seated in armchair,
                                facing west (toward sofa for
                                conversation)
      kitchen_counter_zone    — actor at kitchen counter facing
                                east (cooking, washing dishes,
                                making coffee)
      bed_zone                — actor sitting on south edge of
                                bed in alcove, facing south
                                (waking up / late night thinking)
      window_zone             — actor at large industrial window
                                facing north (looking out at city
                                — the lonely city dweller pose)
      fire_escape_zone        — actor on fire escape platform
                                outside window (smoke break,
                                watching city, climbed out for
                                air — the iconic loft beat)
      door_zone               — actor at front door (arriving
                                home, friend dropping by)

    Iconic shots:
      - Wide establishing: camera at SE corner, looking NW
        across living area to brick wall and bedroom alcove,
        showing open plan + alcove + window
      - Watching the city: camera behind sofa (south side),
        actor on sofa looking out window through industrial
        glass at the (NB2-painted) skyline
      - The fire escape silhouette: camera inside loft, low
        angle through window, actor silhouetted on fire escape
        platform against (NB2-painted) sky
      - Across the half-wall: actor in bed alcove visible
        over half-wall from main space — the partial-privacy
        framing
      - Kitchen morning: tight on actor at counter making
        coffee, window in background
      - At the door: medium of actor at front door (arrival
        or departure beat)
      - The conversation pit: 2-shot sofa + armchair, coffee
        table between them
    """
    with AssetCollection("apartment_loft") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 8.0
        D = 9.0
        H = 3.5
        WALL_T = 0.10
        WALL_S = -D / 2    # -4.5
        WALL_N = +D / 2    # +4.5
        WALL_E = +W / 2    # +4.0
        WALL_W = -W / 2    # -4.0

        # Bedroom alcove half-wall
        ALCOVE_HW_X_W = WALL_W           # -4.0
        ALCOVE_HW_X_E = -1.0
        ALCOVE_HW_Y = +1.0
        ALCOVE_HW_HEIGHT = 1.40
        ALCOVE_HW_T = 0.10

        # North window (large industrial multi-pane)
        WINDOW_X_W = -1.0
        WINDOW_X_E = +2.0
        WINDOW_Z_BOT = 1.0
        WINDOW_Z_TOP = 3.0

        # Door (south wall, offset east)
        DOOR_X = +2.5
        DOOR_W = 1.0
        DOOR_H = 2.10

        # Kitchen counter (along east wall)
        COUNTER_BACK_X    = WALL_E              # +4.0
        COUNTER_FRONT_X   = WALL_E - 0.50       # +3.5
        COUNTER_X_C       = WALL_E - 0.25       # +3.75
        COUNTER_Y_S       = -1.0
        COUNTER_Y_N       = +3.0
        COUNTER_HEIGHT    = 0.92
        COUNTER_TOP_T     = 0.04
        COUNTER_OVER      = 0.10                # west overhang

        # Refrigerator (NE corner against east wall)
        FRIDGE_X_C  = WALL_E - 0.325            # +3.675 (depth 0.65)
        FRIDGE_Y_C  = +3.40
        FRIDGE_W_Y  = 0.80
        FRIDGE_D_X  = 0.65
        FRIDGE_H    = 1.80

        # Bed (in alcove, head against WALL_W)
        BED_PIVOT_X = WALL_W + 0.05             # -3.95
        BED_PIVOT_Y = +2.75

        # Side tables flanking bed (along bed length, on
        # north and south sides of mattress)
        SIDE_TBL_W  = 0.50
        SIDE_TBL_D  = 0.50
        SIDE_TBL_H  = 0.55
        SIDE_TBL_X  = -3.5    # along bed width

        # Sofa, coffee table, armchair
        SOFA_PIVOT  = (-1.5, -2.0)
        TABLE_C     = (-1.5, -0.30)
        TABLE_SIZE  = (1.20, 0.60)
        TABLE_H     = 0.40
        ARMCHAIR_PIVOT = (0, -0.30)

        # Fire escape platform (outside north wall)
        FE_X_C = (WINDOW_X_W + WINDOW_X_E) / 2    # +0.5
        FE_Y_C = WALL_N + WALL_T + 0.40           # outside wall
        FE_W   = 1.50
        FE_D   = 0.80
        FE_T   = 0.05

        # === MATERIALS ===
        MAT_FLOOR        = "WOOD_MEDIUM"
        MAT_BRICK_WALL   = "RUSTED_METAL_WARM"      # exposed brick
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_HALF_WALL    = "WALL_PAINT_OFF_WHITE"
        MAT_DOOR         = "WOOD_DARK"
        MAT_DOOR_TRIM    = "STEEL_GREY_DARK"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"
        MAT_GLASS        = "GLASS_CLEAR"
        MAT_WINDOW_FRAME = "STEEL_GREY_DARK"
        MAT_FIRE_ESCAPE  = "RUSTED_METAL_WARM"
        MAT_SOFA_FABRIC  = "FABRIC_NEUTRAL"
        MAT_BED_FRAME    = "WOOD_DARK"
        MAT_BED_SOFT     = "FABRIC_NEUTRAL"
        MAT_TABLE_TOP    = "WOOD_DARK"
        MAT_COUNTER_TOP  = "STONE_COUNTER_LIGHT"
        MAT_COUNTER_FRONT = "WOOD_DARK"
        MAT_APPLIANCE    = "METAL_BRUSHED_STEEL"
        MAT_STOVE_TOP    = "STEEL_GREY_DARK"
        MAT_PENDANT_BASE = "STEEL_GREY_DARK"
        MAT_PENDANT_GLOW = "EMISSIVE_WARM_PRACTICAL"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL (with door) ===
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
        # Lintel above door
        s_lintel_h = H - DOOR_H
        _wall_box("wall_S_door_lintel",
                  (DOOR_W, WALL_T, s_lintel_h),
                  (DOOR_X, WALL_S - WALL_T / 2,
                   DOOR_H + s_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))

        # === NORTH BRICK WALL (with large industrial window) ===
        # Wall portions: W of window, E of window
        for label, (x0, x1) in [
            ('W', (WALL_W, WINDOW_X_W)),
            ('E', (WINDOW_X_E, WALL_E)),
        ]:
            seg_w = x1 - x0
            if seg_w <= 0.001: continue
            _wall_box(f"wall_N_{label}",
                      (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_N + WALL_T / 2, H / 2),
                      material=MAT_BRICK_WALL,
                      wall_id="north", wall_normal=(0, -1, 0))
        # Lintel above window
        n_lintel_h = H - WINDOW_Z_TOP
        _wall_box("wall_N_lintel",
                  (WINDOW_X_E - WINDOW_X_W, WALL_T, n_lintel_h),
                  ((WINDOW_X_W + WINDOW_X_E) / 2,
                   WALL_N + WALL_T / 2,
                   WINDOW_Z_TOP + n_lintel_h / 2),
                  material=MAT_BRICK_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))
        # Sill below window
        _wall_box("wall_N_sill",
                  (WINDOW_X_E - WINDOW_X_W, WALL_T, WINDOW_Z_BOT),
                  ((WINDOW_X_W + WINDOW_X_E) / 2,
                   WALL_N + WALL_T / 2,
                   WINDOW_Z_BOT / 2),
                  material=MAT_BRICK_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))

        # Window glass
        box("window_glass",
            (WINDOW_X_E - WINDOW_X_W, 0.04,
             WINDOW_Z_TOP - WINDOW_Z_BOT),
            ((WINDOW_X_W + WINDOW_X_E) / 2,
             WALL_N + 0.02,
             (WINDOW_Z_BOT + WINDOW_Z_TOP) / 2),
            material=MAT_GLASS)
        # Window mullions (dividing into 4 panes — vertical center
        # + horizontal center)
        box("window_mullion_v",
            (0.05, 0.10, WINDOW_Z_TOP - WINDOW_Z_BOT),
            ((WINDOW_X_W + WINDOW_X_E) / 2,
             WALL_N + 0.05,
             (WINDOW_Z_BOT + WINDOW_Z_TOP) / 2),
            material=MAT_WINDOW_FRAME)
        box("window_mullion_h",
            (WINDOW_X_E - WINDOW_X_W, 0.10, 0.05),
            ((WINDOW_X_W + WINDOW_X_E) / 2,
             WALL_N + 0.05,
             (WINDOW_Z_BOT + WINDOW_Z_TOP) / 2),
            material=MAT_WINDOW_FRAME)

        # === EAST, WEST WALLS (solid) ===
        _wall_box("wall_E", (WALL_T, D, H),
                  (WALL_E + WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))
        _wall_box("wall_W", (WALL_T, D, H),
                  (WALL_W - WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))

        # === FRONT DOOR ===
        _interior_door_closed(
            "loft_entry_door",
            location=(DOOR_X, WALL_S, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=0,
            mat_door=MAT_DOOR,
            mat_trim=MAT_DOOR_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === BEDROOM ALCOVE HALF-WALL DIVIDER ===
        hw_w = ALCOVE_HW_X_E - ALCOVE_HW_X_W    # 3.0
        box("alcove_half_wall",
            (hw_w, ALCOVE_HW_T, ALCOVE_HW_HEIGHT),
            ((ALCOVE_HW_X_W + ALCOVE_HW_X_E) / 2,
             ALCOVE_HW_Y, ALCOVE_HW_HEIGHT / 2),
            material=MAT_HALF_WALL)

        # === BED IN ALCOVE ===
        # Pivot at headboard wall junction (head against WALL_W),
        # foot extending east. facing_deg=90 → local +Y → world +X
        _bed_queen("bed",
                   pivot_xy=(BED_PIVOT_X, BED_PIVOT_Y),
                   facing_deg=90,
                   mat_frame=MAT_BED_FRAME,
                   mat_soft=MAT_BED_SOFT)

        # === SIDE TABLES (flanking bed N and S sides) ===
        # Bed mattress y range: 2.75 ± 0.76 = 1.99 to 3.51
        # Side table N at y=+3.81 (just north of mattress)
        # Side table S at y=+1.69 (just south of mattress)
        for tag, sty in [('N', +3.81), ('S', +1.69)]:
            box(f"bed_sidetable_{tag}",
                (SIDE_TBL_W, SIDE_TBL_D, SIDE_TBL_H),
                (SIDE_TBL_X, sty, SIDE_TBL_H / 2),
                material=MAT_BED_FRAME)

        # === LIVING AREA: SOFA + COFFEE TABLE + ARMCHAIR ===
        _sofa_3seat("sofa",
                    pivot_xy=SOFA_PIVOT,
                    facing_deg=0,    # facing N
                    material=MAT_SOFA_FABRIC)
        _coffee_table_rect("coffee_table",
                           location=(TABLE_C[0], TABLE_C[1], 0),
                           size_xy=TABLE_SIZE,
                           height=TABLE_H,
                           material=MAT_TABLE_TOP)
        _armchair("armchair",
                  pivot_xy=ARMCHAIR_PIVOT,
                  facing_deg=270,    # facing W (toward sofa)
                  material=MAT_SOFA_FABRIC)

        # === KITCHEN: COUNTER + APPLIANCES + REFRIGERATOR ===
        # Counter front block
        box("counter_front",
            (0.50, COUNTER_Y_N - COUNTER_Y_S, COUNTER_HEIGHT),
            (COUNTER_X_C, (COUNTER_Y_S + COUNTER_Y_N) / 2,
             COUNTER_HEIGHT / 2),
            material=MAT_COUNTER_FRONT)
        # Counter top with west overhang
        box("counter_top",
            (0.50 + COUNTER_OVER,
             COUNTER_Y_N - COUNTER_Y_S, COUNTER_TOP_T),
            (COUNTER_X_C - COUNTER_OVER / 2,
             (COUNTER_Y_S + COUNTER_Y_N) / 2,
             COUNTER_HEIGHT + COUNTER_TOP_T / 2),
            material=MAT_COUNTER_TOP)
        # Sink basin
        _kitchen_sink_basin("sink",
                            location_xy=(COUNTER_X_C, +0.5),
                            size_xy=(0.40, 0.40),
                            depth=0.20,
                            top_z=COUNTER_HEIGHT + COUNTER_TOP_T,
                            material=MAT_APPLIANCE)
        # Stove top (range top integrated into counter)
        box("stove_top",
            (0.50, 0.65, 0.04),
            (COUNTER_X_C, +1.5,
             COUNTER_HEIGHT + COUNTER_TOP_T + 0.02),
            material=MAT_STOVE_TOP)
        # Refrigerator (separate appliance, north of counter)
        box("fridge",
            (FRIDGE_D_X, FRIDGE_W_Y, FRIDGE_H),
            (FRIDGE_X_C, FRIDGE_Y_C, FRIDGE_H / 2),
            material=MAT_APPLIANCE)

        # === FIRE ESCAPE PLATFORM (outside north window) ===
        box("fire_escape_platform",
            (FE_W, FE_D, FE_T),
            (FE_X_C, FE_Y_C, FE_T / 2),
            material=MAT_FIRE_ESCAPE)
        # 3 railings (north, east, west — south is against window)
        # North rail (front edge facing away from building)
        box("fire_escape_rail_N",
            (FE_W, 0.04, 0.04),
            (FE_X_C, FE_Y_C + FE_D / 2 - 0.02, 1.05),
            material=MAT_FIRE_ESCAPE)
        # East rail
        box("fire_escape_rail_E",
            (0.04, FE_D, 0.04),
            (FE_X_C + FE_W / 2 - 0.02, FE_Y_C, 1.05),
            material=MAT_FIRE_ESCAPE)
        # West rail
        box("fire_escape_rail_W",
            (0.04, FE_D, 0.04),
            (FE_X_C - FE_W / 2 + 0.02, FE_Y_C, 1.05),
            material=MAT_FIRE_ESCAPE)
        # Vertical posts at front corners (railing supports)
        for tag, px in [('NW', FE_X_C - FE_W / 2 + 0.02),
                        ('NE', FE_X_C + FE_W / 2 - 0.02)]:
            box(f"fire_escape_post_{tag}",
                (0.04, 0.04, 1.05),
                (px, FE_Y_C + FE_D / 2 - 0.02, 1.05 / 2),
                material=MAT_FIRE_ESCAPE)

        # === LIGHTING ===
        # Pendant over living area
        _pendant_light("pendant_living",
                       ceiling_xy=(-1.5, -1.0),
                       ceiling_z=H,
                       drop_to_z=2.20,
                       base_mat=MAT_PENDANT_BASE,
                       shade_mat=MAT_PENDANT_GLOW,
                       shade_radius=0.18,
                       shade_height=0.20)
        # 2 pendants over kitchen counter
        for i, py in enumerate([+0.0, +2.0]):
            _pendant_light(f"pendant_kitchen_{i}",
                           ceiling_xy=(COUNTER_X_C - 0.10, py),
                           ceiling_z=H,
                           drop_to_z=2.40,
                           base_mat=MAT_PENDANT_BASE,
                           shade_mat=MAT_PENDANT_GLOW,
                           shade_radius=0.14,
                           shade_height=0.16)
        # Pendant over bed in alcove
        _pendant_light("pendant_bedroom",
                       ceiling_xy=(-2.93, +2.75),
                       ceiling_z=H,
                       drop_to_z=2.40,
                       base_mat=MAT_PENDANT_BASE,
                       shade_mat=MAT_PENDANT_GLOW,
                       shade_radius=0.16,
                       shade_height=0.18)

        # === ACTION ZONES ===

        # sofa_zone — actor seated on 3-seat sofa, facing N
        action_zone(ac, "sofa_zone",
                    (-1.5, -1.525, 0.45),
                    facing_deg=0,
                    archetype_tags=[
                        "single_seated", "on_sofa",
                        "the_loft_sofa_evening_pose",
                        "facing_window_for_city_view",
                        "the_late_night_reading_pose",
                        "watching_the_city_from_the_couch",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # armchair_zone — facing W toward sofa
        action_zone(ac, "armchair_zone",
                    (0, -0.30, 0.45),
                    facing_deg=270,
                    archetype_tags=[
                        "single_seated", "on_armchair",
                        "facing_sofa_for_conversation",
                        "the_loft_conversation_pit",
                        "the_friend_visiting_position",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # kitchen_counter_zone — actor at counter facing E
        action_zone(ac, "kitchen_counter_zone",
                    (COUNTER_FRONT_X - 0.40, +1.0, 0),
                    facing_deg=90,
                    archetype_tags=[
                        "single_close", "at_kitchen_counter",
                        "cooking_breakfast",
                        "the_morning_coffee_pose",
                        "leaning_on_counter_chatting",
                        "washing_dishes_at_sink",
                        "the_urban_kitchen_beat",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # bed_zone — sitting on south edge of bed in alcove
        action_zone(ac, "bed_zone",
                    (-2.93, +1.85, 0.55),
                    facing_deg=180,
                    archetype_tags=[
                        "single_seated", "on_bed_edge",
                        "sitting_on_bed_edge_facing_room",
                        "the_morning_wake_up_pose",
                        "the_late_night_thinking_pose",
                        "the_loft_alcove_intimate_beat",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # window_zone — actor at large industrial window, facing N
        action_zone(ac, "window_zone",
                    (+0.5, +3.5, 0),
                    facing_deg=0,
                    archetype_tags=[
                        "single_close", "at_window",
                        "looking_out_at_city",
                        "the_lonely_city_dweller_pose",
                        "the_morning_light_through_window",
                        "the_industrial_window_silhouette",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # fire_escape_zone — actor on fire escape platform outside
        action_zone(ac, "fire_escape_zone",
                    (FE_X_C, FE_Y_C, 0.05),
                    facing_deg=180,
                    archetype_tags=[
                        "single_close", "on_fire_escape",
                        "the_smoke_break_pose",
                        "watching_the_city_from_above",
                        "climbing_out_for_air",
                        "the_iconic_loft_fire_escape_beat",
                        "facing_back_toward_apartment",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.25)

        # door_zone — at front door
        action_zone(ac, "door_zone",
                    (DOOR_X, WALL_S + 0.50, 0),
                    facing_deg=0,
                    archetype_tags=[
                        "doorway_threshold", "single_entry",
                        "entering_loft", "leaving_loft",
                        "the_arriving_home_beat",
                        "the_friend_dropping_by_beat",
                        "the_loft_front_door",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("counter_top_C",
                (COUNTER_X_C - COUNTER_OVER / 2, +1.0,
                 COUNTER_HEIGHT + COUNTER_TOP_T))
        ac.snap("counter_top_S",
                (COUNTER_X_C - COUNTER_OVER / 2, -0.5,
                 COUNTER_HEIGHT + COUNTER_TOP_T))
        ac.snap("coffee_table_top",
                (TABLE_C[0], TABLE_C[1], TABLE_H))
        ac.snap("bed_top",
                (-2.93, +2.75, 0.55))
        ac.snap("window_sill",
                (+0.5, WALL_N - 0.05, WINDOW_Z_BOT))
        ac.snap("fire_escape_center",
                (FE_X_C, FE_Y_C, FE_T))
        ac.snap("brick_wall_E_face_center",
                (+3.0, WALL_N - 0.05, 1.5))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -3.00, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 9.00 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -3.00, 1.5))
        ac.snap("anchor_target_wall_north", (0, 4.50, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 3.00, 1.5))
        ac.snap("anchor_target_wall_south", (0, -4.50, 1.5))

        ac.snap("anchor_cam_wall_east", (-2.50, 0, 1.5))
        ac.snap("anchor_target_wall_east", (4.00, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (2.50, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-4.00, 0, 1.5))
