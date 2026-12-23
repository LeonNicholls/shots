"""
standing_sets/psych_ward_observation.py
=======================================
Standing set builder for psych_ward_observation.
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


@register_set("psych_ward_observation")
def build_psych_ward_observation():
    """Psych ward observation room — 4.0 × 7.0 × 2.7m total
    footprint, divided into TWO connected rooms by an observation
    window in the central east-west divider wall:

      • PATIENT CELL (north half, 4 × 4m): padded soft cell with
        FABRIC_NEUTRAL padding panels on all 4 interior walls, a
        thin mattress on the floor in the NW corner, and a heavy
        security door on the east wall.
      • OBSERVATION ROOM (south half, 4 × 3m): observer's post
        with desk + monitor + office chair facing the observation
        window, plus its own door on the east wall.

    The defining feature is the OBSERVATION WINDOW (1.5 × 1.0m
    GLASS_CLEAR panel at z=0.80–1.80) in the divider wall — the
    one-way-glass setup where the psychiatrist observes the
    patient. Padding wraps around the window on the cell side
    (to keep the patient from breaking it), and the desk on the
    observer side is positioned right under the window so the
    seated observer's eye level lines up with the glass.

    Cinematic vocabulary:
      - The patient curled in the corner — catatonic, pulled
        inward on the mattress, knees to chest, the iconic
        psychiatric image
      - The patient at the window — fingers pressed against the
        glass, locked eyes with the observer (the "she's
        looking right at me" beat)
      - The patient pacing — middle of the cell, the manic
        repetition, the OCD energy, the trapped-animal blocking
      - The patient throwing themselves at the wall — padding
        absorbs the impact (slow-motion shot favorite)
      - The observer's clinical detachment — taking notes while
        the patient suffers, separated by 0.05m of glass and an
        emotional chasm
      - The observation reveal — camera pulls back from the
        window's patient-side surface to reveal the watcher's
        face on the other side
      - The empty-cell shock — observer arrives to find the
        cell empty (mattress disturbed, no patient — where did
        they go?)
      - The therapy-through-the-glass conversation — observer
        on intercom, patient on cell side, the intimate
        cross-room dialogue
      - The "she's not improving" beat — observer to colleague
        in the obs room, gesturing toward the window
      - The escape — patient charges the security door, padding
        absorbs them
      - The lights flickering — institutional cold-fluorescent
        dread, the moment power goes out and the cell goes dark
      - The straitjacket reveal — patient enters cell already
        restrained, the door locks behind them

    Distinguished from existing sets:
      - vs prison_cell: PSYCHIATRIC space, PADDED soft walls
        (not bars), no toilet visible, padded wall panels are
        the dominant texture, observation window is the focal
        feature.
      - vs hospital_patient_room: BARE — no medical equipment,
        no IV pole, no monitors, no bed frame. Just a mattress
        on the floor and padded walls.
      - vs hospital_or: not surgical — no operating table, no
        equipment, just the cell and observation post.
      - vs courtroom or police_interrogation_room: the
        observation is one-way, asymmetric — observer can
        watch indefinitely, patient may or may not see them
        depending on cell-side mirror finish (NB2 paints the
        glass appropriately).
      - First set with: TWO CONNECTED ROOMS in a single
        standing set, divided by an observation window;
        FABRIC_NEUTRAL PADDED WALL PANELS as primary wall
        texture; MINIMALIST patient-side furniture (just a
        floor mattress); the cell+observer DUALITY captured
        in one set so the camera can shoot in either room.

    Layout (origin at floor center of total room; divider at y=0):
      - Total footprint: W=4.0, D=7.0, H=2.7m
      - WALL_S=-3.0, WALL_N=+4.0, WALL_E=+2.0, WALL_W=-2.0
      - DIVIDER_Y=0 (east-west wall splitting the space)
      - PATIENT CELL: y=0 to +4.0 (north half, 4×4m)
        * 8 padding panels on interior walls (wraps around
          the door cutout on east wall and the observation
          window cutout on south divider)
        * Mattress (FABRIC_NEUTRAL, 0.80 × 1.90 × 0.10m) at
          NW corner: position (-1.5, +2.95, 0.05)
        * Heavy security door on east wall at y=+2.0
        * LINOLEUM_PALE floor
      - OBSERVATION ROOM: y=-3.0 to 0 (south half, 4×3m)
        * Desk (WOOD_DARK top + STEEL_GREY_DARK legs, 1.20 ×
          0.60 × 0.75m) at (0, -0.5, ...) — pulled south of
          divider so observer can sit between desk and window
        * Monitor (PLASTIC_BLACK, 0.40 × 0.05 × 0.30m) on
          desk top facing south
        * Office chair (_office_chair) at (0, -1.2) facing
          north toward desk + window beyond
        * Door on east wall at y=-1.5
        * LINOLEUM_PALE floor
      - DIVIDER WALL at y=0: structured around observation
        window cutout
        * Below window (z=0 to 0.80): solid wall, full x
        * Left of window (z=0.80 to 1.80, x=-2.0 to -0.75):
          solid wall
        * Right of window (z=0.80 to 1.80, x=+0.75 to +2.0):
          solid wall
        * Above window (z=1.80 to 2.7): solid wall, full x
        * GLASS PANEL (1.5 × 1.0m, GLASS_CLEAR) at
          (0, 0, 1.30)
      - Lighting:
        * 2 ceiling fluorescents in patient cell at (±1.0,
          +2.0), energy 180
        * 1 ceiling fluorescent in obs room at (0, -1.5),
          energy 180

    Materials — institutional-medical / psychiatric palette:
      - Floor: LINOLEUM_PALE (both rooms)
      - Base walls: WALL_PAINT_OFF_WHITE
      - Patient cell padding: FABRIC_NEUTRAL (NB2 paints the
        quilted/diamond stitching pattern)
      - Mattress: FABRIC_NEUTRAL (matches padding for visual
        cohesion)
      - Observation window glass: GLASS_CLEAR (Transparent BSDF)
      - Desk top: WOOD_DARK (warm dark anchor)
      - Desk legs: STEEL_GREY_DARK
      - Monitor: PLASTIC_BLACK (small dark anchor)
      - Office chair seat: FABRIC_NEUTRAL
      - Office chair frame: STEEL_GREY_DARK
      - Doors: STEEL_GREY_DARK + WALL_PAINT_OFF_WHITE trim
      - Door knobs: METAL_BRUSHED_STEEL

    Action zones (7):
      patient_corner_zone     — NW corner on mattress
                                (-1.5, +3.0, 0.10) facing 180 —
                                the curled / catatonic / fetal
                                pose, knees to chest against the
                                padded corner
      patient_pacing_zone     — middle of cell (0, +2.0, 0)
                                facing 0 — the manic pacing /
                                trapped-animal blocking, free to
                                rotate
      patient_at_window_zone  — close to obs window on cell side
                                (0, +0.7, 0) facing 180 — the
                                fingers-on-glass pose, locked
                                eyes with observer
      patient_door_zone       — entering cell from corridor
                                (+1.5, +2.0, 0) facing 270 —
                                the orderly-leads-patient-in
                                beat, the straitjacket entry,
                                the post-violence drag-in
      observer_at_desk_zone   — seated at observer's desk
                                (0, -1.2, 0.45) facing 0 — the
                                clinical-detachment pose, taking
                                notes while watching
      observer_at_window_zone — standing close to obs window on
                                obs side (0, -0.4, 0) facing 0 —
                                the "she's looking right at me"
                                close-up, the leaning-in beat
      obs_door_zone           — entering observation room from
                                corridor (+1.5, -1.5, 0) facing
                                270 — colleague arrival, the
                                "what's her status" beat

    Iconic shots:
      - Wide establishing — camera at (-1.8, -2.7, 1.7) looking
        NE across both rooms: foreground obs room, observation
        window in middle, padded cell beyond. The full set
        revealed in one shot.
      - The observer's POV — camera at obs desk eye level
        (0, -1.2, 1.10) looking N at the obs window,
        patient visible in cell beyond
      - The patient's POV reverse — camera at patient eye level
        in cell (0, +0.5, 1.50) looking S, observer visible
        through window
      - Through-the-glass two-shot — camera at (0, +0.5, 1.30)
        looking south at the observation window, patient
        reflection on cell side + observer visible behind
        glass (the layered shot)
      - The corner pose tight — camera at (-0.5, +3.0, 1.0)
        looking NW at curled patient on mattress, padded
        walls framing the figure
      - The pacing tracking — handheld camera follows pacing
        patient circling the cell center, padding walls
        spinning past
      - The empty-cell reveal — camera enters cell from door
        (east wall, y=+2.0), pans across to mattress —
        empty
      - The wall slam — slow motion, patient throws shoulder
        into padded wall, padding absorbs, character pulls
        back, still standing
      - The note-taking close — camera tight on observer's
        hand writing on legal pad at desk, tilt up to face,
        pull back to reveal window and patient beyond
    """
    with AssetCollection("psych_ward_observation") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 4.0
        D_TOTAL = 7.0
        H = 2.7
        WALL_T = 0.10
        WALL_S = -3.0
        WALL_N = +4.0
        WALL_E = +2.0
        WALL_W = -2.0
        DIVIDER_Y = 0.0       # east-west wall between rooms

        # Observation window (in divider wall)
        OBS_WIN_W = 1.5
        OBS_WIN_H = 1.0
        OBS_WIN_X_C = 0.0
        OBS_WIN_Z_C = 1.30
        OBS_WIN_Z_BOT = OBS_WIN_Z_C - OBS_WIN_H / 2     # 0.80
        OBS_WIN_Z_TOP = OBS_WIN_Z_C + OBS_WIN_H / 2     # 1.80
        OBS_WIN_X_LEFT = OBS_WIN_X_C - OBS_WIN_W / 2    # -0.75
        OBS_WIN_X_RIGHT = OBS_WIN_X_C + OBS_WIN_W / 2   # +0.75

        # Patient cell padding
        PAD_T = 0.05          # padding panel thickness

        # Doors (both on east wall)
        DOOR_W = 1.0
        DOOR_H = 2.10
        CELL_DOOR_Y = +2.0
        OBS_DOOR_Y = -1.5

        # Mattress
        MATT_X_C = -1.5
        MATT_Y_C = +2.95
        MATT_W = 0.80
        MATT_L = 1.90
        MATT_T = 0.10

        # Desk in obs room
        DESK_X_C = 0.0
        DESK_Y_C = -0.5
        DESK_W = 1.20
        DESK_D = 0.60
        DESK_H_DIM = 0.75

        # Office chair
        CHAIR_X_C = 0.0
        CHAIR_Y_C = -1.2

        # Monitor on desk
        MON_W = 0.40
        MON_D = 0.05
        MON_H = 0.30
        MON_Y_C = DESK_Y_C - 0.20    # near front edge of desk
        MON_Z_C = DESK_H_DIM + MON_H / 2

        # === MATERIALS ===
        MAT_FLOOR        = "LINOLEUM_PALE"
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_PADDING      = "FABRIC_NEUTRAL"
        MAT_MATTRESS     = "FABRIC_NEUTRAL"
        MAT_OBS_GLASS    = "GLASS_CLEAR"
        MAT_DESK_TOP     = "WOOD_DARK"
        MAT_DESK_LEGS    = "STEEL_GREY_DARK"
        MAT_CHAIR_FRAME  = "STEEL_GREY_DARK"
        MAT_CHAIR_SEAT   = "FABRIC_NEUTRAL"
        MAT_MONITOR      = "PLASTIC_BLACK"
        MAT_DOOR         = "STEEL_GREY_DARK"
        MAT_DOOR_TRIM    = "WALL_PAINT_OFF_WHITE"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"

        # === FLOOR & CEILING ===
        plane("floor", (W, D_TOTAL),
              (0, (WALL_S + WALL_N) / 2, 0.001),
              material=MAT_FLOOR)
        plane("ceiling", (W, D_TOTAL),
              (0, (WALL_S + WALL_N) / 2, H),
              material=MAT_CEILING)

        # === PERIMETER WALLS ===

        # NORTH wall (full, no opening)
        _wall_box("wall_N", (W, WALL_T, H),
                  (0, WALL_N + WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))

        # SOUTH wall (full, no opening)
        _wall_box("wall_S", (W, WALL_T, H),
                  (0, WALL_S - WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))

        # WEST wall (full, no opening, runs full D_TOTAL)
        _wall_box("wall_W", (WALL_T, D_TOTAL, H),
                  (WALL_W - WALL_T / 2, (WALL_S + WALL_N) / 2,
                   H / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))

        # EAST wall — has TWO doors. Break into 3 wall segments + 2
        # lintels above doors.
        d_half = DOOR_W / 2
        # E wall segments: SOUTH-of-obs-door, between-doors, NORTH-of-cell-door
        e_segments = [
            ('S_of_obs', (WALL_S, OBS_DOOR_Y - d_half)),
            ('between', (OBS_DOOR_Y + d_half, CELL_DOOR_Y - d_half)),
            ('N_of_cell', (CELL_DOOR_Y + d_half, WALL_N)),
        ]
        for label, (y0, y1) in e_segments:
            seg_d = y1 - y0
            if seg_d <= 0.001: continue
            _wall_box(f"wall_E_{label}", (WALL_T, seg_d, H),
                      (WALL_E + WALL_T / 2, (y0 + y1) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="east", wall_normal=(-1, 0, 0))
        # Lintels above each door
        e_lintel_h = H - DOOR_H
        for door_y, door_label in [(OBS_DOOR_Y, "obs"),
                                    (CELL_DOOR_Y, "cell")]:
            _wall_box(f"wall_E_{door_label}_lintel",
                      (WALL_T, DOOR_W, e_lintel_h),
                      (WALL_E + WALL_T / 2, door_y,
                       DOOR_H + e_lintel_h / 2),
                      material=MAT_WALL,
                      wall_id="east", wall_normal=(-1, 0, 0))

        # === DIVIDER WALL (between cell and obs room, at y=0) ===
        # Structured as 4 segments around the observation window cutout.
        # 1. Below window (z=0 to OBS_WIN_Z_BOT) — solid, full x
        below_h = OBS_WIN_Z_BOT
        _wall_box("wall_div_below_win",
                  (W, WALL_T, below_h),
                  (0, DIVIDER_Y, below_h / 2),
                  material=MAT_WALL,
                  wall_id="divider", wall_normal=(0, +1, 0))
        # 2. Above window (z=OBS_WIN_Z_TOP to H) — solid, full x
        above_h = H - OBS_WIN_Z_TOP
        _wall_box("wall_div_above_win",
                  (W, WALL_T, above_h),
                  (0, DIVIDER_Y, OBS_WIN_Z_TOP + above_h / 2),
                  material=MAT_WALL,
                  wall_id="divider", wall_normal=(0, +1, 0))
        # 3. Left of window (z=OBS_WIN_Z_BOT to OBS_WIN_Z_TOP)
        left_w = (OBS_WIN_X_LEFT - WALL_W)
        _wall_box("wall_div_left_of_win",
                  (left_w, WALL_T, OBS_WIN_H),
                  ((WALL_W + OBS_WIN_X_LEFT) / 2, DIVIDER_Y,
                   OBS_WIN_Z_C),
                  material=MAT_WALL,
                  wall_id="divider", wall_normal=(0, +1, 0))
        # 4. Right of window
        right_w = (WALL_E - OBS_WIN_X_RIGHT)
        _wall_box("wall_div_right_of_win",
                  (right_w, WALL_T, OBS_WIN_H),
                  ((OBS_WIN_X_RIGHT + WALL_E) / 2, DIVIDER_Y,
                   OBS_WIN_Z_C),
                  material=MAT_WALL,
                  wall_id="divider", wall_normal=(0, +1, 0))
        # Glass panel
        box("obs_window_glass",
            (OBS_WIN_W, 0.04, OBS_WIN_H),
            (OBS_WIN_X_C, DIVIDER_Y, OBS_WIN_Z_C),
            material=MAT_OBS_GLASS)

        # === DOORS ===
        # Cell door (north half on east wall)
        _interior_door_closed(
            "cell_door",
            location=(WALL_E, CELL_DOOR_Y, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=270,    # door faces W (into cell)
            mat_door=MAT_DOOR,
            mat_trim=MAT_DOOR_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )
        # Observer door (south half on east wall)
        _interior_door_closed(
            "obs_door",
            location=(WALL_E, OBS_DOOR_Y, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=270,    # door faces W (into obs room)
            mat_door=MAT_DOOR,
            mat_trim=MAT_DOOR_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === PATIENT CELL PADDING (8 panels on interior walls) ===
        # Padding sits 0.05m INSIDE each wall, FABRIC_NEUTRAL, NB2
        # paints quilted pattern.

        # NORTH wall padding (full, against N wall on south face)
        box("padding_N",
            (W, PAD_T, H),
            (0, WALL_N - PAD_T / 2, H / 2),
            material=MAT_PADDING)

        # WEST wall padding (full cell length, against W wall east face)
        # Cell y range: 0 to +4.0
        box("padding_W",
            (PAD_T, 4.0, H),
            (WALL_W + PAD_T / 2, +2.0, H / 2),
            material=MAT_PADDING)

        # EAST wall padding (cell side, around the cell door)
        # Cell door at y=+2.0, width 1.0m → door y range +1.5 to +2.5
        # Padding: south of door (y=0 to +1.5) + north of door (y=+2.5 to +4.0)
        box("padding_E_S_of_cell_door",
            (PAD_T, 1.5, H),
            (WALL_E - PAD_T / 2, +0.75, H / 2),
            material=MAT_PADDING)
        box("padding_E_N_of_cell_door",
            (PAD_T, 1.5, H),
            (WALL_E - PAD_T / 2, +3.25, H / 2),
            material=MAT_PADDING)

        # DIVIDER wall padding (cell side / north face), around obs window
        # Window x range: -0.75 to +0.75; window z range: 0.80 to 1.80
        # 4 padding panels around window
        # Below window (full x, z=0 to 0.80)
        box("padding_div_below_win",
            (W, PAD_T, OBS_WIN_Z_BOT),
            (0, DIVIDER_Y + WALL_T / 2 + PAD_T / 2,
             OBS_WIN_Z_BOT / 2),
            material=MAT_PADDING)
        # Above window (full x, z=1.80 to H)
        box("padding_div_above_win",
            (W, PAD_T, H - OBS_WIN_Z_TOP),
            (0, DIVIDER_Y + WALL_T / 2 + PAD_T / 2,
             OBS_WIN_Z_TOP + (H - OBS_WIN_Z_TOP) / 2),
            material=MAT_PADDING)
        # Left of window (x=-2.0 to -0.75, z=0.80 to 1.80)
        box("padding_div_left_of_win",
            (left_w, PAD_T, OBS_WIN_H),
            ((WALL_W + OBS_WIN_X_LEFT) / 2,
             DIVIDER_Y + WALL_T / 2 + PAD_T / 2,
             OBS_WIN_Z_C),
            material=MAT_PADDING)
        # Right of window
        box("padding_div_right_of_win",
            (right_w, PAD_T, OBS_WIN_H),
            ((OBS_WIN_X_RIGHT + WALL_E) / 2,
             DIVIDER_Y + WALL_T / 2 + PAD_T / 2,
             OBS_WIN_Z_C),
            material=MAT_PADDING)

        # === MATTRESS in patient cell NW corner ===
        box("mattress",
            (MATT_W, MATT_L, MATT_T),
            (MATT_X_C, MATT_Y_C, MATT_T / 2),
            material=MAT_MATTRESS)

        # === DESK in observation room ===
        _rect_table("obs_desk",
                    location_xy=(DESK_X_C, DESK_Y_C),
                    size_xyz=(DESK_W, DESK_D, DESK_H_DIM),
                    mat_top=MAT_DESK_TOP,
                    mat_legs=MAT_DESK_LEGS,
                    leg_inset=0.08)

        # === MONITOR on desk ===
        box("monitor",
            (MON_W, MON_D, MON_H),
            (DESK_X_C, MON_Y_C, MON_Z_C),
            material=MAT_MONITOR)
        # Monitor stand (small box base)
        box("monitor_stand",
            (0.10, 0.15, 0.05),
            (DESK_X_C, MON_Y_C, DESK_H_DIM + 0.025),
            material=MAT_MONITOR)

        # === OFFICE CHAIR for observer ===
        _office_chair("obs_chair",
                      seat_center_xy=(CHAIR_X_C, CHAIR_Y_C),
                      facing_deg=0,    # facing N (toward desk + window)
                      mat_frame=MAT_CHAIR_FRAME,
                      mat_seat=MAT_CHAIR_SEAT)

        # === LIGHTING ===
        # 2 fluorescents in patient cell at energy 180
        _ceiling_fluorescent("ceil_fluor_cell_W",
                             location_xy=(-1.0, +2.0),
                             ceiling_z=H,
                             size_xy=(1.20, 0.30),
                             light_energy=180)
        _ceiling_fluorescent("ceil_fluor_cell_E",
                             location_xy=(+1.0, +2.0),
                             ceiling_z=H,
                             size_xy=(1.20, 0.30),
                             light_energy=180)
        # 1 fluorescent in observation room at energy 180
        _ceiling_fluorescent("ceil_fluor_obs",
                             location_xy=(0.0, -1.5),
                             ceiling_z=H,
                             size_xy=(1.20, 0.30),
                             light_energy=180)

        # === ACTION ZONES ===

        # patient_corner_zone — NW corner on mattress
        action_zone(ac, "patient_corner_zone",
                    (-1.5, +3.0, MATT_T),
                    facing_deg=180,    # facing S (away from corner)
                    archetype_tags=[
                        "single_close", "on_mattress",
                        "in_padded_corner",
                        "the_curled_catatonic_pose",
                        "the_fetal_position",
                        "knees_to_chest",
                        "the_iconic_psych_patient_pose",
                        "the_corner_huddle",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # patient_pacing_zone — middle of cell
        action_zone(ac, "patient_pacing_zone",
                    (0, +2.0, 0),
                    facing_deg=0,
                    archetype_tags=[
                        "single_close", "in_center_of_cell",
                        "the_pacing_pose",
                        "the_manic_circling",
                        "the_trapped_animal_blocking",
                        "the_OCD_repetition",
                        "free_rotation_for_pacing_loop",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # patient_at_window_zone — close to obs window on cell side
        action_zone(ac, "patient_at_window_zone",
                    (0, +0.7, 0),
                    facing_deg=180,    # facing S (toward window/observer)
                    archetype_tags=[
                        "single_close", "at_observation_window_cell_side",
                        "the_fingers_on_glass_pose",
                        "the_locked_eyes_with_observer",
                        "the_silent_plea",
                        "the_glass_separation_intimacy",
                        "the_rage_at_the_glass",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # patient_door_zone — at cell door
        action_zone(ac, "patient_door_zone",
                    (+1.5, CELL_DOOR_Y, 0),
                    facing_deg=270,    # facing W (entering cell)
                    archetype_tags=[
                        "doorway_threshold", "single_entry",
                        "entering_padded_cell",
                        "the_orderly_leads_patient_in",
                        "the_straitjacket_entry",
                        "the_post_violence_drag_in",
                        "the_first_committal",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # observer_at_desk_zone — seated at desk in obs room
        action_zone(ac, "observer_at_desk_zone",
                    (CHAIR_X_C, CHAIR_Y_C, 0.45),
                    facing_deg=0,    # facing N (toward desk + window)
                    archetype_tags=[
                        "single_seated", "at_observer_desk",
                        "the_clinical_detachment_pose",
                        "taking_notes_while_watching",
                        "the_psychiatrist_observing",
                        "the_legal_pad_writing",
                        "facing_through_observation_window",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # observer_at_window_zone — standing close to obs window on obs side
        action_zone(ac, "observer_at_window_zone",
                    (0, -0.4, 0),
                    facing_deg=0,    # facing N (toward window/patient)
                    archetype_tags=[
                        "single_close", "at_observation_window_obs_side",
                        "the_close_up_at_glass",
                        "she_is_looking_right_at_me",
                        "the_leaning_in_to_glass",
                        "the_what_is_she_doing_pose",
                        "shes_not_improving",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # obs_door_zone — at observer door
        action_zone(ac, "obs_door_zone",
                    (+1.5, OBS_DOOR_Y, 0),
                    facing_deg=270,    # facing W (entering obs room)
                    archetype_tags=[
                        "doorway_threshold", "single_entry",
                        "entering_observation_room",
                        "the_colleague_arrival",
                        "whats_her_status",
                        "shift_change_obs_post",
                    ],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("mattress_C",
                (MATT_X_C, MATT_Y_C, MATT_T))
        ac.snap("desk_top_C",
                (DESK_X_C, DESK_Y_C, DESK_H_DIM))
        ac.snap("obs_window_C",
                (OBS_WIN_X_C, DIVIDER_Y, OBS_WIN_Z_C))
        ac.snap("obs_window_cell_side",
                (OBS_WIN_X_C, DIVIDER_Y + WALL_T / 2 + 0.10,
                 OBS_WIN_Z_C))
        ac.snap("obs_window_obs_side",
                (OBS_WIN_X_C, DIVIDER_Y - WALL_T / 2 - 0.10,
                 OBS_WIN_Z_C))
        ac.snap("cell_floor_C", (0, +2.0, 0))
        ac.snap("obs_room_floor_C", (0, -1.5, 0))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -2.00, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 7.00 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -2.00, 1.5))
        ac.snap("anchor_target_wall_north", (0, 3.50, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 2.00, 1.5))
        ac.snap("anchor_target_wall_south", (0, -3.50, 1.5))

        ac.snap("anchor_cam_wall_east", (-0.66, 0, 1.5))
        ac.snap("anchor_target_wall_east", (2.00, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (0.66, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-2.00, 0, 1.5))
