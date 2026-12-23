"""
standing_sets/hospital_or.py
============================
Standing set builder for hospital_or.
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


@register_set("hospital_or")
def build_hospital_or():
    """Hospital operating room — 6.5m × 7.5m × 3.2m. Modern surgical
    theater with single-pedestal operating table at room center,
    twin overhead surgical lights on swing arms, anesthesia machine
    + vital signs monitor at patient's head, mayo instrument stand,
    IV poles, sterile supply table along west wall, tall storage
    cabinet on east wall, double-swing entry doors on south wall.
    Pale linoleum floor, surgical-green walls, white ceiling.

    Cinematic vocabulary:
      - The dramatic surgery — life or death on the table, the
        surgeon's gloved hands extending into the wound
      - "We're losing him" — heart monitor flatline, defibrillator
        paddles, chest compressions, the room going still
      - The new surgeon's first solo procedure — overhead lights
        blazing, the team watching for hesitation
      - The illegal underground operation — gangster patched up
        in a corrupted OR, no anesthesiologist, dim lights only
      - The transplant — multi-team, the running clock
      - The wrong patient / surgical mistake — the realization
        beat
      - Through the sterile drape — anesthesiologist's view from
        the head, looking down the patient's body to the
        surgical site
      - The aftermath — empty OR after a long surgery, drape
        being removed, lights still hot
      - The teaching surgery — through observation gallery
        (NB2 paints the gallery window into the wall if the
        prompt calls for it)
      - The surgical scrub-in — surgeon entering with hands
        held up after scrubbing, gowning beat (from outside the
        OR, into the OR)

    Distinguished from existing sets:
      - vs hospital_patient_room: ACTIVE surgical procedure
        space, not recovery — operating table with pedestal
        instead of patient bed, overhead surgical lights
        instead of room lights, dense equipment array vs
        homely room
      - vs hospital_double_room: single-table surgical vs
        twin-bed recovery
      - vs hospital_er_waiting: where the urgent rush ENDS —
        ER waiting is the queue, OR is the operation
      - vs hospital_nurses_station: the destination room
        (nurses station is the hub between rooms)
      - First set with: OVERHEAD SURGICAL LIGHTS (twin
        EMISSIVE_DAYLIGHT_SKY discs on swing arms — the
        iconic UFO-shaped bright dome over the patient),
        OPERATING TABLE (single pedestal with narrow padded
        top — NOT a bed), ANESTHESIA MACHINE at patient head,
        MAYO STAND (wheeled surgical instrument tray),
        IV POLES flanking the patient

    Layout (origin at floor center, doors on SOUTH wall):
      - Floor: LINOLEUM_PALE (medical-grade linoleum, easy
        clean — NB2 paints sterile sheen, slight reflectivity)
      - Walls: WALL_PAINT_INSTITUTIONAL_GREEN (the iconic
        "surgical green" — designed in the 1900s to reduce
        eye strain after staring at red blood)
      - Ceiling: WALL_PAINT_OFF_WHITE
      - OPERATING TABLE at room center:
        * Long axis N-S, head at north (the iconic
          patient-feet-toward-doors orientation)
        * Pedestal: cylinder radius 0.20, height 0.80m,
          centered at (0, 0) — STEEL_GREY_DARK
        * Top: 0.55m wide × 2.00m long × 0.05m thick at
          z=0.80-0.85 — METAL_BRUSHED_STEEL (padded top
          NB2 paints surgical drapes covering patient)
      - 2 OVERHEAD SURGICAL LIGHTS suspended over table:
        * Light W: at (-0.40, 0, 2.40) — disc with arm to
          ceiling
        * Light E: at (+0.40, 0, 2.40) — disc with arm
        * Each: cylinder disc radius 0.30 × 0.08 thick,
          EMISSIVE_DAYLIGHT_SKY (bright cool white)
        * Arm: thin cylinder from disc to ceiling at z=H
        * NB2 paints the multi-bulb cluster pattern
          inside the disc reflector
      - ANESTHESIA MACHINE at NW of patient head:
        * Position: (-0.80, +1.70, 0)
        * Size: 0.60m wide × 0.50m deep × 1.50m tall
        * Material: METAL_BRUSHED_STEEL body
        * Topped with monitor box: PLASTIC_BLACK +
          EMISSIVE_SCREEN face
        * NB2 paints: gas tanks, ventilator, tubes
      - VITAL SIGNS MONITOR on stand at NE of patient head:
        * Pole: cylinder radius 0.025 × 1.40m at
          (+0.80, +1.70, 0.70), STEEL_GREY_DARK
        * Screen: 0.50 × 0.10 × 0.40 box at z=1.55,
          EMISSIVE_SCREEN (NB2 paints heart trace,
          BP, SpO2, etc.)
      - MAYO INSTRUMENT STAND east of patient lower body:
        * Pole: cylinder radius 0.025 × 1.20m at
          (+1.30, -0.50, 0.60)
        * Tray: 0.50 × 0.30 × 0.04 box at z=1.20,
          METAL_BRUSHED_STEEL (NB2 paints scalpels,
          retractors, gauze, etc.)
      - 2 IV POLES flanking patient at chest level:
        * IV pole W: cylinder radius 0.02 × 1.80m at
          (-1.30, +0.80, 0.90)
        * IV pole E: at (+1.30, +0.80, 0.90)
        * Material: STEEL_GREY_DARK
        * NB2 paints: IV bag, drip line, tape
      - STERILE SUPPLY TABLE along west wall:
        * Position center: (-2.95, -1.0, 0)
        * Size: 0.60m deep × 1.80m long × 0.85m tall
        * Material: METAL_BRUSHED_STEEL
        * NB2 paints: instrument trays, sterile-pack
          envelopes, gauze rolls
      - TALL STORAGE CABINET against east wall:
        * Position center: (+2.95, +1.0, 0)
        * Size: 0.50m deep × 1.80m long × 1.80m tall
        * Material: METAL_BRUSHED_STEEL
        * NB2 paints: glass front, stacked supplies inside
      - DOOR on south wall, centered (single swing door
        for cinematic clarity — NB2 can paint as double
        swing if prompt calls for it)
      - 4 ceiling fluorescents in 2×2 grid (ambient sterile
        light, energy 250) at (±1.5, ±2.0)

    Materials — sterile surgical vocabulary:
      - Floor: LINOLEUM_PALE
      - Walls: WALL_PAINT_INSTITUTIONAL_GREEN
      - Ceiling: WALL_PAINT_OFF_WHITE
      - Operating table top: METAL_BRUSHED_STEEL
      - Operating table pedestal: STEEL_GREY_DARK
      - Surgical light discs: EMISSIVE_DAYLIGHT_SKY
      - Surgical light arms: STEEL_GREY_DARK
      - Anesthesia machine body: METAL_BRUSHED_STEEL
      - Anesthesia monitor: PLASTIC_BLACK + EMISSIVE_SCREEN
      - Vital signs monitor: EMISSIVE_SCREEN
      - Vital signs stand: STEEL_GREY_DARK
      - Mayo stand pole: STEEL_GREY_DARK
      - Mayo stand tray: METAL_BRUSHED_STEEL
      - IV poles: STEEL_GREY_DARK
      - Supply table: METAL_BRUSHED_STEEL
      - Wall cabinet: METAL_BRUSHED_STEEL
      - Door: STEEL_GREY_DARK + METAL_BRUSHED_STEEL kickplate
      - Fluorescent panels: EMISSIVE_FLUORESCENT

    Action zones (6):
      patient_table_zone        — patient lying supine on operating
                                  table (z=0.85, the surgical site
                                  presented under the lights)
      lead_surgeon_zone         — east of table facing west, the
                                  primary operator's standing
                                  position (the "right side of the
                                  patient" convention for most
                                  abdominal procedures)
      assistant_surgeon_zone    — west of table facing east, across
                                  from the lead surgeon (the second
                                  set of hands, retracting tissue)
      anesthesiologist_zone     — north of patient head facing south
                                  (at the head of the patient,
                                  behind the sterile drape, managing
                                  the airway and drugs)
      circulating_nurse_zone    — at the supply table on west wall
                                  (the unsterile team member, fetches
                                  supplies, fills out the count)
      door_zone                 — at the south door (entering the OR
                                  in scrubbed gown, or rushing the
                                  patient out)

    Iconic shots:
      - Bird's-eye over surgery: high overhead camera looking
        straight down at table, both surgical lights flanking,
        team gathered (the dramatic God-view operating shot)
      - Through the lights: low angle from foot of table looking
        up the body toward the head, surgical lights blazing
        downward as silhouettes
      - Surgeon's eyeline: tight on lead surgeon at east side,
        looking down at the surgical site, mask + headlight,
        focused intensity
      - The flatline: tight on vital signs monitor screen
        showing the line going flat, then pull back to reveal
        the room reacting
      - Anesthesia POV: from north of patient head looking south
        down the body, drape in foreground, surgical site
        in middle ground, surgeons hovering
      - Door push-through: gurney rushing in through south doors,
        camera tracking with it as it approaches the table
      - The empty OR: wide static shot after surgery, table
        empty, drapes piled, lights still on, the after-the-storm
        beat
    """
    with AssetCollection("hospital_or") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 6.5
        D = 7.5
        H = 3.2
        WALL_T = 0.10
        WALL_S = -D / 2     # -3.75
        WALL_N = +D / 2     # +3.75
        WALL_E = +W / 2     # +3.25
        WALL_W = -W / 2     # -3.25

        # Operating table (centered, long axis N-S)
        TABLE_X_C = 0.0
        TABLE_Y_C = 0.0
        TABLE_W_X = 0.55
        TABLE_L_Y = 2.00
        TABLE_TOP_Z = 0.85
        TABLE_TOP_T = 0.05
        PEDESTAL_R = 0.20
        PEDESTAL_H = 0.80

        # Surgical lights
        LIGHT_DISC_R = 0.30
        LIGHT_DISC_T = 0.08
        LIGHT_DISC_Z = 2.40
        LIGHT_W_XY = (-0.40, 0.0)
        LIGHT_E_XY = (+0.40, 0.0)

        # Anesthesia machine (NW of patient head)
        ANESTH_X_C = -0.80
        ANESTH_Y_C = +1.70
        ANESTH_W = 0.60     # along x
        ANESTH_D = 0.50     # along y
        ANESTH_H = 1.50

        # Vital signs monitor (NE of patient head)
        VITAL_X_C = +0.80
        VITAL_Y_C = +1.70
        VITAL_POLE_H = 1.40
        VITAL_SCREEN_W = 0.50    # along x
        VITAL_SCREEN_D = 0.10    # along y
        VITAL_SCREEN_T = 0.40    # along z
        VITAL_SCREEN_Z_C = 1.55  # screen center z

        # Mayo instrument stand (east of patient lower body)
        MAYO_X_C = +1.30
        MAYO_Y_C = -0.50
        MAYO_TRAY_W = 0.50    # along x
        MAYO_TRAY_D = 0.30    # along y
        MAYO_TRAY_T = 0.04
        MAYO_TRAY_Z = 1.20

        # IV poles (flanking patient at chest level)
        IV_POLE_R = 0.02
        IV_POLE_H = 1.80
        IV_POLE_W_XY = (-1.30, +0.80)
        IV_POLE_E_XY = (+1.30, +0.80)

        # Supply table (along west wall)
        SUPPLY_TBL_DEPTH = 0.60
        SUPPLY_TBL_LEN = 1.80
        SUPPLY_TBL_H = 0.85
        SUPPLY_TBL_X_C = WALL_W + SUPPLY_TBL_DEPTH / 2     # -2.95
        SUPPLY_TBL_Y_C = -1.0

        # Wall cabinet (along east wall)
        CABINET_DEPTH = 0.50
        CABINET_LEN = 1.80
        CABINET_H = 1.80
        CABINET_X_C = WALL_E - CABINET_DEPTH / 2           # +3.0
        CABINET_Y_C = +1.0

        # Door (south wall, centered)
        DOOR_X = 0.0
        DOOR_W = 1.20
        DOOR_H = 2.20

        # === MATERIALS ===
        MAT_FLOOR        = "LINOLEUM_PALE"
        MAT_WALL         = "WALL_PAINT_INSTITUTIONAL_GREEN"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_TABLE_TOP    = "STEEL_GREY_DARK"        # dark padded OR-table top (anchor)
        MAT_PEDESTAL     = "METAL_BRUSHED_STEEL"    # light steel column under dark top
        MAT_PEDESTAL_BASE = "STEEL_GREY_DARK"
        MAT_LIGHT_DISC   = "EMISSIVE_DAYLIGHT_SKY"
        MAT_LIGHT_ARM    = "STEEL_GREY_DARK"
        MAT_EQUIPMENT    = "METAL_BRUSHED_STEEL"    # anesthesia body, mayo tray
        MAT_DARK_FURN    = "STEEL_GREY_DARK"        # supply table, wall cabinet (anchors)
        MAT_MONITOR_BODY = "PLASTIC_BLACK"
        MAT_SCREEN       = "EMISSIVE_SCREEN"
        MAT_POLE         = "STEEL_GREY_DARK"
        MAT_DOOR         = "STEEL_GREY_DARK"
        MAT_DOOR_TRIM    = "WALL_PAINT_OFF_WHITE"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"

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

        # === N, E, W WALLS (solid) ===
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
            "or_entry_door",
            location=(DOOR_X, WALL_S, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=0,
            mat_door=MAT_DOOR,
            mat_trim=MAT_DOOR_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === OPERATING TABLE ===
        # Pedestal (single column at center)
        cylinder("table_pedestal",
                 radius=PEDESTAL_R,
                 height=PEDESTAL_H,
                 location=(TABLE_X_C, TABLE_Y_C, PEDESTAL_H / 2),
                 segments=24,
                 material=MAT_PEDESTAL)
        # Pedestal base (wider plate at floor)
        cylinder("table_pedestal_base",
                 radius=PEDESTAL_R + 0.10,
                 height=0.04,
                 location=(TABLE_X_C, TABLE_Y_C, 0.02),
                 segments=24,
                 material=MAT_PEDESTAL_BASE)
        # Table top (narrow padded surface)
        box("table_top",
            (TABLE_W_X, TABLE_L_Y, TABLE_TOP_T),
            (TABLE_X_C, TABLE_Y_C,
             TABLE_TOP_Z - TABLE_TOP_T / 2),
            material=MAT_TABLE_TOP)

        # === SURGICAL LIGHTS (2 swing-arm overhead lights) ===
        for tag, (lx, ly) in [('W', LIGHT_W_XY),
                              ('E', LIGHT_E_XY)]:
            # Disc (the bright "UFO" reflector head)
            cylinder(f"surg_light_{tag}_disc",
                     radius=LIGHT_DISC_R,
                     height=LIGHT_DISC_T,
                     location=(lx, ly, LIGHT_DISC_Z),
                     segments=24,
                     material=MAT_LIGHT_DISC)
            # Arm from disc to ceiling
            arm_top_z = H - 0.02
            arm_bot_z = LIGHT_DISC_Z + LIGHT_DISC_T / 2
            cylinder(f"surg_light_{tag}_arm",
                     radius=0.025,
                     height=arm_top_z - arm_bot_z,
                     location=(lx, ly,
                              (arm_top_z + arm_bot_z) / 2),
                     segments=12,
                     material=MAT_LIGHT_ARM)

        # === ANESTHESIA MACHINE (NW of patient head) ===
        box("anesthesia_body",
            (ANESTH_W, ANESTH_D, ANESTH_H),
            (ANESTH_X_C, ANESTH_Y_C, ANESTH_H / 2),
            material=MAT_EQUIPMENT)
        # Monitor on top of anesthesia machine
        box("anesthesia_monitor",
            (ANESTH_W - 0.10, ANESTH_D - 0.10, 0.30),
            (ANESTH_X_C, ANESTH_Y_C, ANESTH_H + 0.15),
            material=MAT_MONITOR_BODY)
        # Monitor screen face
        box("anesthesia_monitor_screen",
            (ANESTH_W - 0.20, 0.04, 0.20),
            (ANESTH_X_C,
             ANESTH_Y_C - ANESTH_D / 2 + 0.02,
             ANESTH_H + 0.15),
            material=MAT_SCREEN)

        # === VITAL SIGNS MONITOR ON STAND ===
        cylinder("vital_pole",
                 radius=0.025,
                 height=VITAL_POLE_H,
                 location=(VITAL_X_C, VITAL_Y_C, VITAL_POLE_H / 2),
                 segments=12,
                 material=MAT_POLE)
        # Pole base (wider plate at floor)
        cylinder("vital_pole_base",
                 radius=0.20,
                 height=0.03,
                 location=(VITAL_X_C, VITAL_Y_C, 0.015),
                 segments=20,
                 material=MAT_POLE)
        # Screen at top
        box("vital_screen",
            (VITAL_SCREEN_W, VITAL_SCREEN_D, VITAL_SCREEN_T),
            (VITAL_X_C, VITAL_Y_C, VITAL_SCREEN_Z_C),
            material=MAT_SCREEN)

        # === MAYO INSTRUMENT STAND ===
        cylinder("mayo_pole",
                 radius=0.025,
                 height=MAYO_TRAY_Z,
                 location=(MAYO_X_C, MAYO_Y_C, MAYO_TRAY_Z / 2),
                 segments=12,
                 material=MAT_POLE)
        # Pole base
        cylinder("mayo_pole_base",
                 radius=0.20,
                 height=0.03,
                 location=(MAYO_X_C, MAYO_Y_C, 0.015),
                 segments=20,
                 material=MAT_POLE)
        # Tray on top
        box("mayo_tray",
            (MAYO_TRAY_W, MAYO_TRAY_D, MAYO_TRAY_T),
            (MAYO_X_C, MAYO_Y_C, MAYO_TRAY_Z + MAYO_TRAY_T / 2),
            material=MAT_EQUIPMENT)

        # === IV POLES (2, flanking patient) ===
        for tag, (px, py) in [('W', IV_POLE_W_XY),
                              ('E', IV_POLE_E_XY)]:
            cylinder(f"iv_pole_{tag}",
                     radius=IV_POLE_R,
                     height=IV_POLE_H,
                     location=(px, py, IV_POLE_H / 2),
                     segments=12,
                     material=MAT_POLE)
            # Base
            cylinder(f"iv_pole_{tag}_base",
                     radius=0.18,
                     height=0.03,
                     location=(px, py, 0.015),
                     segments=20,
                     material=MAT_POLE)
            # T-arm at top (cross piece for IV bag hooks)
            box(f"iv_pole_{tag}_top_arm",
                (0.30, 0.03, 0.03),
                (px, py, IV_POLE_H - 0.05),
                material=MAT_POLE)

        # === STERILE SUPPLY TABLE (along west wall) ===
        box("supply_table",
            (SUPPLY_TBL_DEPTH, SUPPLY_TBL_LEN, SUPPLY_TBL_H),
            (SUPPLY_TBL_X_C, SUPPLY_TBL_Y_C, SUPPLY_TBL_H / 2),
            material=MAT_DARK_FURN)

        # === WALL CABINET (along east wall) ===
        box("wall_cabinet",
            (CABINET_DEPTH, CABINET_LEN, CABINET_H),
            (CABINET_X_C, CABINET_Y_C, CABINET_H / 2),
            material=MAT_DARK_FURN)

        # === LIGHTING ===
        # 4 ceiling fluorescents in 2x2 grid (ambient sterile light,
        # energy 150 — moderate; surgical lights provide the
        # dramatic spot illumination, ambient kept lower so the
        # institutional-green walls and dark equipment read clearly
        # without bleaching)
        for fx in [-1.5, +1.5]:
            for fy in [-2.0, +2.0]:
                _ceiling_fluorescent(
                    f"ceil_fluor_{fx:+.0f}_{fy:+.0f}".replace('+', 'p').replace('-', 'n'),
                    location_xy=(fx, fy),
                    ceiling_z=H,
                    size_xy=(1.20, 0.30),
                    light_energy=150)

        # === ACTION ZONES ===

        # patient_table_zone — patient lying supine on table
        action_zone(ac, "patient_table_zone",
                    (TABLE_X_C, TABLE_Y_C, TABLE_TOP_Z + 0.10),
                    facing_deg=0,
                    archetype_tags=[
                        "single_lying", "on_operating_table",
                        "draped_patient_under_lights",
                        "the_surgical_subject",
                        "the_unconscious_body_on_the_table",
                        "patient_head_north_feet_south",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.20)

        # lead_surgeon_zone — east of table facing west
        action_zone(ac, "lead_surgeon_zone",
                    (+0.70, 0.0, 0),
                    facing_deg=270,
                    archetype_tags=[
                        "single_close", "lead_surgeon",
                        "operating_at_table",
                        "the_primary_operator_position",
                        "leaning_over_patient_intensely",
                        "the_focused_surgeon_pose",
                        "right_side_of_patient_convention",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # assistant_surgeon_zone — west of table facing east
        action_zone(ac, "assistant_surgeon_zone",
                    (-0.70, 0.0, 0),
                    facing_deg=90,
                    archetype_tags=[
                        "single_close", "assistant_surgeon",
                        "across_from_lead",
                        "second_pair_of_hands",
                        "retracting_holding_suctioning",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # anesthesiologist_zone — north of patient head, facing S
        action_zone(ac, "anesthesiologist_zone",
                    (0.0, +1.30, 0),
                    facing_deg=180,
                    archetype_tags=[
                        "single_close", "anesthesiologist",
                        "at_patient_head",
                        "behind_sterile_drape",
                        "managing_airway_and_drugs",
                        "the_quiet_pilot_at_the_head",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # circulating_nurse_zone — at supply table on west wall
        action_zone(ac, "circulating_nurse_zone",
                    (SUPPLY_TBL_X_C + SUPPLY_TBL_DEPTH / 2 + 0.40,
                     SUPPLY_TBL_Y_C, 0),
                    facing_deg=270,
                    archetype_tags=[
                        "single_close", "circulating_nurse",
                        "at_supply_table",
                        "fetching_sterile_supplies",
                        "the_unsterile_team_member",
                        "filling_out_the_count",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # door_zone — at south door
        action_zone(ac, "door_zone",
                    (DOOR_X, WALL_S + 0.50, 0),
                    facing_deg=0,
                    archetype_tags=[
                        "doorway_threshold", "single_entry",
                        "entering_the_or",
                        "scrubbed_in_arrival",
                        "the_gurney_push_through",
                        "leaving_the_or_post_surgery",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("table_top_C",
                (TABLE_X_C, TABLE_Y_C, TABLE_TOP_Z))
        ac.snap("table_top_head_end",
                (TABLE_X_C, TABLE_Y_C + TABLE_L_Y / 2, TABLE_TOP_Z))
        ac.snap("table_top_foot_end",
                (TABLE_X_C, TABLE_Y_C - TABLE_L_Y / 2, TABLE_TOP_Z))
        ac.snap("mayo_tray_top",
                (MAYO_X_C, MAYO_Y_C, MAYO_TRAY_Z + MAYO_TRAY_T))
        ac.snap("supply_table_top_S",
                (SUPPLY_TBL_X_C, SUPPLY_TBL_Y_C - 0.6, SUPPLY_TBL_H))
        ac.snap("supply_table_top_N",
                (SUPPLY_TBL_X_C, SUPPLY_TBL_Y_C + 0.6, SUPPLY_TBL_H))
        ac.snap("under_surg_light_W",
                (LIGHT_W_XY[0], LIGHT_W_XY[1],
                 LIGHT_DISC_Z - LIGHT_DISC_T / 2))
        ac.snap("under_surg_light_E",
                (LIGHT_E_XY[0], LIGHT_E_XY[1],
                 LIGHT_DISC_Z - LIGHT_DISC_T / 2))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -2.25, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 7.50 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -2.25, 1.5))
        ac.snap("anchor_target_wall_north", (0, 3.75, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 2.25, 1.5))
        ac.snap("anchor_target_wall_south", (0, -3.75, 1.5))

        ac.snap("anchor_cam_wall_east", (-1.75, 0, 1.5))
        ac.snap("anchor_target_wall_east", (3.25, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (1.75, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-3.25, 0, 1.5))
