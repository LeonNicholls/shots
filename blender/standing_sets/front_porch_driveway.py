"""
standing_sets/front_porch_driveway.py
=====================================
Standing set builder for front_porch_driveway.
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


@register_set("front_porch_driveway")
def build_front_porch_driveway():
    """Front Porch & Driveway — 13m × 10m × 3.5m. American suburban
    front exterior: house facade with central front door flanked by
    windows, a covered front porch with steps down to a concrete
    walkway, asphalt driveway on the east side, lawn in front, and
    a sidewalk running along the curb. The classic "unexpected visit"
    set — the spatial language of someone arriving, hand raised to
    knock, while inside the homeowner decides whether to open.

    The visitor's approach is staged as a sequence of zones — sidewalk
    → walkway → porch step → porch → door — each a distinct beat the
    camera can hold for tension. Long-lens compression from the
    sidewalk makes the walkway approach feel endless; from the side,
    the same path becomes a brisk traverse. The driveway anchors car
    arrivals/departures and "getting out, walking to the door" beats.

    Coordinate system:
    - +Y is INTO the property (toward the house)
    - -Y is toward the street (south edge)
    - House faces -Y (south, looking toward the street)
    - Door at (0, +5, 1.025); driveway on east side (+X)

    Lighting: a single warm sun area light from south-west (afternoon
    feel) plus two warm practical porch lights flanking the door for
    night-scene flexibility. Day and night scenes both render
    plausibly from this lighting; NB2 paints the sky and dials the
    practicals on/off via prompt.

    CINEMATIC VOCABULARY:
      * the_unexpected_visit_pose (visitor at door, hand raised)
      * the_cop_at_the_door (death notification, plainclothes detective)
      * the_jehovahs_witness_at_the_door
      * the_process_server_with_papers
      * the_ex_showing_up_uninvited
      * the_pizza_delivery
      * the_halloween_trick_or_treaters
      * the_neighbor_checking_in (wellness check)
      * the_door_to_door_salesman
      * the_paranoid_peering_through_curtains (from inside)
      * the_cracked_door_conversation
      * the_chain_door_glance
      * the_doorbell_ring_no_answer
      * the_knock_and_wait
      * the_lingering_after_knock (visitor waiting too long)
      * the_walk_of_shame_back_to_car
      * the_realtor_for_sale_showing
      * the_arrival_in_driveway_pose
      * the_checking_mail_innocuous_pose
      * the_kids_playing_on_lawn
      * the_packages_on_porch
      * the_dog_at_the_door (sound from inside)
      * the_overheard_argument_inside
      * the_burglar_casing_pose (at window, peering in)
      * the_suspicious_stranger_lingering

    Action zones (10 total):
      at_door_outside_zone, on_porch_zone, on_porch_step_zone,
      on_walkway_zone, on_sidewalk_zone, through_window_zone,
      in_driveway_zone, at_mailbox_zone, on_lawn_zone, driveway_end_zone
    """
    with AssetCollection("front_porch_driveway") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 13.0       # east-west extent
        D = 10.0       # north-south extent
        H = 3.5        # set height (porch roof + slop above)

        # === KEY Y POSITIONS (south to north) ===
        STREET_Y = -5.0           # south edge of set / street side
        CURB_Y = -4.3             # where curb meets street
        SIDEWALK_S = -4.3
        SIDEWALK_N = -3.0         # north edge of sidewalk
        PORCH_S = +3.2            # south edge of porch deck
        HOUSE_FACE_Y = +5.0       # house front facade
        HOUSE_DEPTH = 2.0         # how far house extends back
        HOUSE_BACK_Y = HOUSE_FACE_Y + HOUSE_DEPTH    # +7.0

        # === KEY X POSITIONS ===
        HOUSE_FACE_X_LO = -3.0    # left edge of house facade
        HOUSE_FACE_X_HI = +3.0    # right edge of facade
        DRIVEWAY_X_LO = +3.0      # driveway west edge (touches house)
        DRIVEWAY_X_HI = +6.5      # driveway east edge
        DRIVEWAY_Y_LO = SIDEWALK_N    # -3.0 (meets sidewalk)
        DRIVEWAY_Y_HI = +4.5          # stops short of facade (planted strip)
        WALKWAY_X_LO = -0.5
        WALKWAY_X_HI = +0.5

        # === MATERIALS ===
        MAT_LAWN          = "CARPET_DARK"          # grass stand-in (NB2 repaints)
        MAT_WALK          = "CONCRETE_FLOOR"
        MAT_DRIVE         = "CONCRETE_FLOOR"
        MAT_STREET        = "RUBBER_BLACK"         # asphalt stand-in
        MAT_SIDEWALK      = "STONE_COUNTER_LIGHT"  # lighter pour vs drive
        MAT_CURB          = "STEEL_GREY_DARK"
        MAT_PORCH_DECK    = "WOOD_MEDIUM"
        MAT_HOUSE_WALL    = "WALL_PAINT_OFF_WHITE"
        MAT_DOOR          = "WOOD_DARK"
        MAT_TRIM          = "WOOD_PALE"
        MAT_KNOB          = "STEEL_GREY_DARK"
        MAT_WINDOW        = "GLASS_CLEAR"
        MAT_WIN_FRAME     = "WOOD_DARK"
        MAT_WIN_BACKPLANE = "PLASTIC_BLACK"        # dark interior beyond
        MAT_ROOF          = "WOOD_DARK"
        MAT_POST          = "WOOD_DARK"
        MAT_PORCH_LIGHT   = "EMISSIVE_WARM_PRACTICAL"
        MAT_LIGHT_HOUSING = "STEEL_GREY_DARK"
        MAT_BUSH          = "CARPET_DARK"          # green stand-in
        MAT_DOORMAT       = "RUBBER_BLACK"
        MAT_MAILBOX_POST  = "WOOD_DARK"
        MAT_MAILBOX_BODY  = "METAL_BRUSHED_STEEL"

        # === GROUND BASE (lawn) ===
        plane("lawn", (W, D), location=(0, 0, 0.001), material=MAT_LAWN)

        # === STREET (south of curb) ===
        plane("street", (W, CURB_Y - STREET_Y),
              location=(0, (STREET_Y + CURB_Y) / 2, 0.002),
              material=MAT_STREET)

        # === CURB (raised lip between street and sidewalk) ===
        curb_d = 0.10
        box("curb",
            (W, curb_d, 0.15),
            (0, CURB_Y + curb_d / 2, 0.075),
            material=MAT_CURB)

        # === SIDEWALK ===
        plane("sidewalk", (W, SIDEWALK_N - SIDEWALK_S),
              location=(0, (SIDEWALK_S + SIDEWALK_N) / 2, 0.008),
              material=MAT_SIDEWALK)

        # === DRIVEWAY ===
        plane("driveway",
              (DRIVEWAY_X_HI - DRIVEWAY_X_LO, DRIVEWAY_Y_HI - DRIVEWAY_Y_LO),
              location=((DRIVEWAY_X_LO + DRIVEWAY_X_HI) / 2,
                       (DRIVEWAY_Y_LO + DRIVEWAY_Y_HI) / 2, 0.005),
              material=MAT_DRIVE)

        # === PORCH DECK ===
        PORCH_W = 4.0
        PORCH_X_LO = -PORCH_W / 2     # -2.0
        PORCH_X_HI = +PORCH_W / 2     # +2.0
        PORCH_Z_TOP = 0.18            # deck top above ground
        porch_d = HOUSE_FACE_Y - PORCH_S
        box("porch_deck",
            (PORCH_W, porch_d, PORCH_Z_TOP),
            (0, (PORCH_S + HOUSE_FACE_Y) / 2, PORCH_Z_TOP / 2),
            material=MAT_PORCH_DECK)

        # === PORCH STEPS (3 steps descending from porch to walkway) ===
        N_STEPS = 3
        STEP_RISE = PORCH_Z_TOP / N_STEPS    # 0.06
        STEP_TREAD = 0.25
        STEP_W = 1.8
        # Step base extends from y = PORCH_S - N_STEPS*STEP_TREAD = +2.45 to PORCH_S
        STEP_BASE_Y = PORCH_S - N_STEPS * STEP_TREAD   # +2.45
        for i in range(N_STEPS):
            step_z_top = (i + 1) * STEP_RISE
            step_y_lo = PORCH_S - (N_STEPS - i) * STEP_TREAD
            step_y_hi = PORCH_S - (N_STEPS - 1 - i) * STEP_TREAD
            box(f"porch_step_{i+1}",
                (STEP_W, STEP_TREAD, step_z_top),
                (0, (step_y_lo + step_y_hi) / 2, step_z_top / 2),
                material=MAT_PORCH_DECK)

        # === WALKWAY (from sidewalk to base of porch steps) ===
        walk_w = WALKWAY_X_HI - WALKWAY_X_LO
        walk_y_lo = SIDEWALK_N        # -3.0
        walk_y_hi = STEP_BASE_Y       # +2.45
        plane("walkway", (walk_w, walk_y_hi - walk_y_lo),
              location=((WALKWAY_X_LO + WALKWAY_X_HI) / 2,
                       (walk_y_lo + walk_y_hi) / 2, 0.006),
              material=MAT_WALK)

        # === PORCH POSTS (2 columns at front corners supporting roof) ===
        POST_X = [PORCH_X_LO + 0.20, PORCH_X_HI - 0.20]   # ±1.80
        POST_T = 0.15
        POST_BASE_Z = PORCH_Z_TOP
        POST_TOP_Z = 2.55
        POST_H = POST_TOP_Z - POST_BASE_Z
        for post_x in POST_X:
            tag = 'W' if post_x < 0 else 'E'
            box(f"porch_post_{tag}",
                (POST_T, POST_T, POST_H),
                (post_x, PORCH_S + 0.10, POST_BASE_Z + POST_H / 2),
                material=MAT_POST)

        # === PORCH ROOF ===
        ROOF_T = 0.15
        ROOF_X_LO = PORCH_X_LO - 0.10
        ROOF_X_HI = PORCH_X_HI + 0.10
        ROOF_Y_LO = PORCH_S - 0.10
        ROOF_Y_HI = HOUSE_FACE_Y + 0.10
        box("porch_roof",
            (ROOF_X_HI - ROOF_X_LO, ROOF_Y_HI - ROOF_Y_LO, ROOF_T),
            ((ROOF_X_LO + ROOF_X_HI) / 2, (ROOF_Y_LO + ROOF_Y_HI) / 2,
             POST_TOP_Z + ROOF_T / 2),
            material=MAT_ROOF)

        # === HOUSE FACADE (with door + 2 window openings) ===
        FACADE_H = 3.0
        WALL_T = 0.12
        DOOR_W = 0.90
        DOOR_H = 2.05
        DOOR_X = 0
        WIN_W_DIM = 1.20
        WIN_H_DIM = 1.40
        WIN_Z_C = 1.60
        WIN_X_W = -2.0
        WIN_X_E = +2.0
        WIN_Z_LO = WIN_Z_C - WIN_H_DIM / 2    # 0.90
        WIN_Z_HI = WIN_Z_C + WIN_H_DIM / 2    # 2.30

        # Wall body extends NORTH (into the house) from the facade line
        wall_body_y = HOUSE_FACE_Y + WALL_T / 2

        # 4 vertical full-height segments (between openings)
        wall_x_segments = [
            (HOUSE_FACE_X_LO, WIN_X_W - WIN_W_DIM / 2),       # -3.00 to -2.60
            (WIN_X_W + WIN_W_DIM / 2, DOOR_X - DOOR_W / 2),   # -1.40 to -0.45
            (DOOR_X + DOOR_W / 2, WIN_X_E - WIN_W_DIM / 2),   # +0.45 to +1.40
            (WIN_X_E + WIN_W_DIM / 2, HOUSE_FACE_X_HI),       # +2.60 to +3.00
        ]
        for k, (x0, x1) in enumerate(wall_x_segments):
            _wall_box(f"facade_seg{k}",
                      (x1 - x0, WALL_T, FACADE_H),
                      ((x0 + x1) / 2, wall_body_y, FACADE_H / 2),
                      material=MAT_HOUSE_WALL,
                      wall_id="facade", wall_normal=(0, -1, 0))

        # Window sills (below windows) + lintels (above windows)
        for win_x in [WIN_X_W, WIN_X_E]:
            tag = 'W' if win_x < 0 else 'E'
            # Sill (below window): z = 0 to WIN_Z_LO
            _wall_box(f"facade_win_{tag}_sill",
                      (WIN_W_DIM, WALL_T, WIN_Z_LO),
                      (win_x, wall_body_y, WIN_Z_LO / 2),
                      material=MAT_HOUSE_WALL,
                      wall_id="facade", wall_normal=(0, -1, 0))
            # Lintel (above window): z = WIN_Z_HI to FACADE_H
            win_lintel_h = FACADE_H - WIN_Z_HI
            _wall_box(f"facade_win_{tag}_lintel",
                      (WIN_W_DIM, WALL_T, win_lintel_h),
                      (win_x, wall_body_y, WIN_Z_HI + win_lintel_h / 2),
                      material=MAT_HOUSE_WALL,
                      wall_id="facade", wall_normal=(0, -1, 0))

        # Door lintel (above door)
        door_lintel_h = FACADE_H - DOOR_H
        _wall_box("facade_door_lintel",
                  (DOOR_W, WALL_T, door_lintel_h),
                  (DOOR_X, wall_body_y, DOOR_H + door_lintel_h / 2),
                  material=MAT_HOUSE_WALL,
                  wall_id="facade", wall_normal=(0, -1, 0))

        # === HOUSE SIDE WALLS (just enough to give the house volume) ===
        for side, side_x in [('W', HOUSE_FACE_X_LO), ('E', HOUSE_FACE_X_HI)]:
            wall_normal = (-1, 0, 0) if side == 'W' else (+1, 0, 0)
            wall_body_x = side_x + (-WALL_T / 2 if side == 'W' else +WALL_T / 2)
            _wall_box(f"house_side_{side}",
                      (WALL_T, HOUSE_DEPTH, FACADE_H),
                      (wall_body_x, HOUSE_FACE_Y + HOUSE_DEPTH / 2, FACADE_H / 2),
                      material=MAT_HOUSE_WALL,
                      wall_id=f"house_side_{side}", wall_normal=wall_normal)

        # House back wall (closes the form for any oblique angles)
        _wall_box("house_back",
                  (HOUSE_FACE_X_HI - HOUSE_FACE_X_LO, WALL_T, FACADE_H),
                  (0, HOUSE_BACK_Y - WALL_T / 2, FACADE_H / 2),
                  material=MAT_HOUSE_WALL,
                  wall_id="house_back", wall_normal=(0, +1, 0))

        # House roof (above the facade height)
        box("house_roof",
            (HOUSE_FACE_X_HI - HOUSE_FACE_X_LO + 0.20, HOUSE_DEPTH + 0.20, 0.12),
            (0, HOUSE_FACE_Y + HOUSE_DEPTH / 2, FACADE_H + 0.06),
            material=MAT_ROOF)

        # === FRONT DOOR (closed, swinging into house) ===
        _interior_door_closed(
            "front_door",
            location=(DOOR_X, HOUSE_FACE_Y, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=180,    # door face points S (outward, toward porch)
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_KNOB,
            knob_side='L',     # puts knob at world +X (visitor's right)
        )

        # === FRONT WINDOWS (glass + dark interior backplane + frames) ===
        for win_x in [WIN_X_W, WIN_X_E]:
            tag = 'W' if win_x < 0 else 'E'
            # Glass pane (slightly proud of facade exterior)
            box(f"window_{tag}_pane",
                (WIN_W_DIM, 0.015, WIN_H_DIM),
                (win_x, HOUSE_FACE_Y - 0.04, WIN_Z_C),
                material=MAT_WINDOW)
            # Dark backplane (suggests dim interior beyond)
            box(f"window_{tag}_backplane",
                (WIN_W_DIM - 0.04, 0.015, WIN_H_DIM - 0.04),
                (win_x, HOUSE_FACE_Y + WALL_T - 0.01, WIN_Z_C),
                material=MAT_WIN_BACKPLANE)
            # Window frames (4 sides, proud of facade exterior)
            frame_t = 0.04
            frame_d = 0.03
            frame_y = HOUSE_FACE_Y - 0.05
            box(f"window_{tag}_frame_top",
                (WIN_W_DIM + 2 * frame_t, frame_d, frame_t),
                (win_x, frame_y, WIN_Z_HI + frame_t / 2),
                material=MAT_WIN_FRAME)
            box(f"window_{tag}_frame_bot",
                (WIN_W_DIM + 2 * frame_t, frame_d, frame_t),
                (win_x, frame_y, WIN_Z_LO - frame_t / 2),
                material=MAT_WIN_FRAME)
            box(f"window_{tag}_frame_L",
                (frame_t, frame_d, WIN_H_DIM + 2 * frame_t),
                (win_x - WIN_W_DIM / 2 - frame_t / 2, frame_y, WIN_Z_C),
                material=MAT_WIN_FRAME)
            box(f"window_{tag}_frame_R",
                (frame_t, frame_d, WIN_H_DIM + 2 * frame_t),
                (win_x + WIN_W_DIM / 2 + frame_t / 2, frame_y, WIN_Z_C),
                material=MAT_WIN_FRAME)

        # === PORCH LIGHTS (wall sconces flanking door) ===
        for light_x in [-0.70, +0.70]:
            tag = 'W' if light_x < 0 else 'E'
            # Cylindrical housing protruding from wall
            cylinder(f"porch_light_{tag}_housing",
                     radius=0.07,
                     height=0.18,
                     location=(light_x, HOUSE_FACE_Y - 0.10, 1.95),
                     segments=12,
                     rotation=(90, 0, 0),    # rotate Z-axis to Y-axis
                     material=MAT_LIGHT_HOUSING)
            # Emissive bulb at the end of housing
            sphere(f"porch_light_{tag}_bulb",
                   radius=0.05,
                   location=(light_x, HOUSE_FACE_Y - 0.16, 1.95),
                   material=MAT_PORCH_LIGHT)
            # Point light source for actual illumination
            point_light(f"porch_light_{tag}_light",
                        energy=20,
                        color=(1.0, 0.85, 0.65),
                        location=(light_x, HOUSE_FACE_Y - 0.25, 1.95))

        # === DOORMAT (in front of door) ===
        box("doormat",
            (0.70, 0.45, 0.012),
            (0, HOUSE_FACE_Y - 0.30, PORCH_Z_TOP + 0.012 / 2),
            material=MAT_DOORMAT)

        # === BUSHES (flanking porch steps) ===
        for bush_x in [-2.20, +2.20]:
            tag = 'W' if bush_x < 0 else 'E'
            sphere(f"bush_{tag}",
                   radius=0.35,
                   location=(bush_x, PORCH_S - 0.40, 0.35),
                   material=MAT_BUSH)

        # === MAILBOX (curbside, east side) ===
        MAILBOX_X = +6.0
        MAILBOX_Y = SIDEWALK_S - 0.20    # just south of sidewalk
        MAILBOX_POST_H = 1.10
        cylinder("mailbox_post",
                 radius=0.04,
                 height=MAILBOX_POST_H,
                 location=(MAILBOX_X, MAILBOX_Y, MAILBOX_POST_H / 2),
                 segments=8,
                 material=MAT_MAILBOX_POST)
        box("mailbox_body",
            (0.20, 0.45, 0.20),
            (MAILBOX_X, MAILBOX_Y, MAILBOX_POST_H + 0.10),
            material=MAT_MAILBOX_BODY)

        # === SUN (warm afternoon key light from south-west) ===
        area_light("sun_key",
                   energy=200,
                   color=(1.0, 0.95, 0.85),
                   location=(+8, -8, 6),
                   size=(8, 8))

        # === ACTION ZONES (10 total) ===

        # 1. at_door_outside_zone — visitor at door (the climactic beat)
        action_zone(ac, "at_door_outside_zone",
                    (DOOR_X, HOUSE_FACE_Y - 0.55, PORCH_Z_TOP),
                    facing_deg=0,    # facing N (toward door)
                    archetype_tags=[
                        "single_close", "at_front_door_outside",
                        "the_unexpected_visit_pose",
                        "the_cop_at_the_door",
                        "the_jehovahs_witness_at_the_door",
                        "the_process_server_with_papers",
                        "the_ex_showing_up_uninvited",
                        "the_pizza_delivery",
                        "the_door_to_door_salesman",
                        "the_doorbell_ring_no_answer",
                        "the_knock_and_wait",
                        "the_lingering_after_knock",
                        "the_neighbor_checking_in",
                        "the_halloween_trick_or_treaters",
                        "the_packages_on_porch",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 2. on_porch_zone — on porch (not directly at door)
        action_zone(ac, "on_porch_zone",
                    (0, PORCH_S + 0.50, PORCH_Z_TOP),
                    facing_deg=0,
                    archetype_tags=[
                        "single_close", "on_porch",
                        "the_lingering_after_knock",
                        "the_walk_of_shame_back_to_car",
                        "the_multiple_visitors_on_porch",
                        "the_halloween_trick_or_treaters",
                        "the_overheard_argument_inside",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.40)

        # 3. on_porch_step_zone — mid-approach on porch steps
        action_zone(ac, "on_porch_step_zone",
                    (0, PORCH_S - 0.40, STEP_RISE * 1.5),
                    facing_deg=0,    # ascending toward house
                    archetype_tags=[
                        "single_close", "on_porch_steps",
                        "the_mid_approach_pose",
                        "the_climbing_steps",
                        "the_hesitating_on_steps",
                        "the_descending_after_no_answer",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 4. on_walkway_zone — mid-walkway, committed to visit
        action_zone(ac, "on_walkway_zone",
                    (0, 0.0, 0),
                    facing_deg=0,
                    archetype_tags=[
                        "single_close", "on_walkway",
                        "the_committed_approach_pose",
                        "the_walking_to_the_door",
                        "the_long_walk_to_the_door",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 5. on_sidewalk_zone — on sidewalk in front of house
        action_zone(ac, "on_sidewalk_zone",
                    (-1.0, (SIDEWALK_S + SIDEWALK_N) / 2, 0),
                    facing_deg=0,    # toward house
                    archetype_tags=[
                        "single_close", "on_sidewalk",
                        "the_just_arrived_pose",
                        "the_pausing_to_check_address",
                        "the_walking_past_the_house",
                        "the_suspicious_stranger_lingering",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 6. through_window_zone — outside the west window, peering in
        action_zone(ac, "through_window_zone",
                    (WIN_X_W, HOUSE_FACE_Y - 0.30, 0),
                    facing_deg=0,    # facing house, looking up at window
                    archetype_tags=[
                        "single_close", "at_window_outside",
                        "the_peering_through_window_pose",
                        "the_burglar_casing_pose",
                        "the_checking_if_anyone_home",
                        "the_paranoid_neighbor_pose",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.25)

        # 7. in_driveway_zone — middle of driveway (at parked car)
        action_zone(ac, "in_driveway_zone",
                    ((DRIVEWAY_X_LO + DRIVEWAY_X_HI) / 2, +1.0, 0),
                    facing_deg=270,    # facing west (toward house)
                    archetype_tags=[
                        "single_close", "in_driveway",
                        "the_arrival_in_driveway_pose",
                        "the_getting_out_of_car",
                        "the_unloading_groceries",
                        "the_at_car_with_keys",
                        "the_returning_home_pose",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 8. at_mailbox_zone — at curbside mailbox
        action_zone(ac, "at_mailbox_zone",
                    (MAILBOX_X - 0.50, MAILBOX_Y, 0),
                    facing_deg=90,    # facing east (toward mailbox)
                    archetype_tags=[
                        "single_close", "at_mailbox",
                        "the_checking_mail_innocuous_pose",
                        "the_mailman_delivery",
                        "the_paper_route_pose",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.25)

        # 9. on_lawn_zone — middle of front yard
        action_zone(ac, "on_lawn_zone",
                    (-3.5, 0, 0),
                    facing_deg=0,
                    archetype_tags=[
                        "single_close", "on_lawn",
                        "the_kids_playing_on_lawn",
                        "the_lawn_mower_neighbor",
                        "the_gardening_pose",
                        "the_dog_on_the_lawn",
                        "the_realtor_for_sale_showing",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # 10. driveway_end_zone — driveway meets sidewalk (transition)
        action_zone(ac, "driveway_end_zone",
                    ((DRIVEWAY_X_LO + DRIVEWAY_X_HI) / 2,
                     DRIVEWAY_Y_LO + 0.30, 0),
                    facing_deg=0,    # facing house
                    archetype_tags=[
                        "single_close", "at_driveway_entrance",
                        "the_just_walked_up_pose",
                        "the_pausing_before_walking_to_door",
                        "the_about_to_leave_pose",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # === SNAP POINTS ===
        # Door (for knock framing, hand on knob, doorbell)
        ac.snap("front_door_face",
                (DOOR_X, HOUSE_FACE_Y - 0.05, DOOR_H / 2))
        ac.snap("front_door_knob",
                (DOOR_X + DOOR_W / 2 - 0.08, HOUSE_FACE_Y - 0.06, 1.00))
        ac.snap("doorbell_face",
                (DOOR_X + DOOR_W / 2 + 0.15, HOUSE_FACE_Y - 0.04, 1.40))
        # Windows (outside-facing for peer-in framing)
        ac.snap("window_W_face",
                (WIN_X_W, HOUSE_FACE_Y - 0.05, WIN_Z_C))
        ac.snap("window_E_face",
                (WIN_X_E, HOUSE_FACE_Y - 0.05, WIN_Z_C))
        # Windows (inside-facing — for "homeowner watches through window" camera)
        ac.snap("window_W_inside_face",
                (WIN_X_W, HOUSE_FACE_Y + WALL_T + 0.05, WIN_Z_C))
        ac.snap("window_E_inside_face",
                (WIN_X_E, HOUSE_FACE_Y + WALL_T + 0.05, WIN_Z_C))
        # Driveway car spawn (for sedan/suv asset)
        ac.snap("driveway_car_spot",
                ((DRIVEWAY_X_LO + DRIVEWAY_X_HI) / 2, +1.5, 0))
        # Porch step top (where steps meet porch)
        ac.snap("porch_top_step_C",
                (0, PORCH_S, PORCH_Z_TOP))
        # Mailbox face
        ac.snap("mailbox_face",
                (MAILBOX_X - 0.13, MAILBOX_Y, MAILBOX_POST_H + 0.10))
        # Lawn center (for kids/dog blocking)
        ac.snap("lawn_center_C", (-2.0, +0.5, 0))
        # Approach sightlines (long-lens compression from sidewalk to door)
        ac.snap("approach_sightline_far",
                (0, SIDEWALK_N, 1.65))
        ac.snap("approach_sightline_near",
                (0, PORCH_S - 0.60, 1.65))
        # House facade corners (for blocking and three-quarter angles)
        ac.snap("house_corner_SW",
                (HOUSE_FACE_X_LO, HOUSE_FACE_Y, 0))
        ac.snap("house_corner_SE",
                (HOUSE_FACE_X_HI, HOUSE_FACE_Y, 0))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -3.50, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 10.00 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -3.50, 1.5))
        ac.snap("anchor_target_wall_north", (0, 5.00, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 3.50, 1.5))
        ac.snap("anchor_target_wall_south", (0, -5.00, 1.5))

        ac.snap("anchor_cam_wall_east", (-5.00, 0, 1.5))
        ac.snap("anchor_target_wall_east", (6.50, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (5.00, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-6.50, 0, 1.5))
