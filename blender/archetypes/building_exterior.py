"""
archetypes/building_exterior.py
===============================

Neoclassical or monolithic building exterior facade block-out. Features:
- A massive ground plane (30m x 30m) with sidewalk strip and curb.
- A grand elevated landing platform at Z = 1.2m.
- A wide flight of 8 stone steps rising from Y = 1.5m to Y = 4.5m.
- An imposing concrete facade wall with base course, cornice, and
  secondary mid-floor cornice for strong horizontal articulation.
- 6 evenly-spaced Doric columns (cylinders) spanning the portico.
- A 5x2 grid of recessed window openings on the facade.
- A grand double-door entrance with pediment and decorative pilasters.
- Two lamp post bases flanking the stairs.
- Cameras for dramatic low-angle establishing shots and tight entrance shots.
- Zero required actors.

v2.0.0 — enriched geometry for better AI structural conditioning.
Significantly more facade detail (columns, windows, cornices) than v1
so the depth/normal maps give the AI enough signal to generate
realistic courthouses, government buildings, libraries, etc.
"""

import math

from archetype_helpers import (
    apply_lighting_preset,
    make_mat, make_plane, make_box, make_cylinder,
    set_skip_environment,
)
from archetypes._camera_kit import (
    USE_FOR, make_camera,
)

META = {
    "archetype_id": "building_exterior",
    "version":      "2.0.0",
    "description":  "Neoclassical institutional building exterior facade with "
                    "Doric columns, recessed windows, cornices, grand entrance "
                    "with pediment, stone steps, and sidewalk. Provides rich "
                    "structural depth-conditioning for exterior establishing shots "
                    "of courthouses, government buildings, libraries, and similar.",
    "num_actors":   0,
    "lighting_preset": "natural_daylight",
    "room_size_m":  [60.0, 30.0, 25.0],
}

BLOCKING_PATTERN = {
    "pattern_id": "building_exterior_establishing",
    "num_actors": 0,
    "arrangement": "monologue",
    "zone_requirements": [],
    "hero_prop_surfaces": [],
}

# --- Geometry constants ---

# Overall dimensions
FACADE_W = 60.0     # full width of facade wall
FACADE_T = 0.5      # facade wall thickness
FACADE_H = 25.0     # facade wall height
FACADE_Y = 7.5      # Y position of facade wall center

# Platform / stairs
PLATFORM_W = 20.0   # widened from 12m to match column span
PLATFORM_D = 3.0
PLATFORM_H = 1.2
PLATFORM_Y = 6.0
NUM_STEPS = 8
STAIR_Y_START = 1.5
STAIR_Y_END = 4.5

# Columns — 6 Doric columns evenly across the portico
NUM_COLUMNS = 6
COLUMN_RADIUS = 0.50
COLUMN_HEIGHT = 10.0
COLUMN_SPAN_W = 16.0   # total span of the column row (outermost to outermost)
COLUMN_Y = 5.5          # front edge of landing, slightly in front of facade
COLUMN_Z_BASE = PLATFORM_H  # columns sit on top of the platform

# Base course — darker stone band at the bottom of the facade
BASE_COURSE_H = 0.8
BASE_COURSE_PROUD = 0.10   # how far it projects forward from the facade

# Cornice — projecting horizontal band at the top of the facade
CORNICE_H = 1.2
CORNICE_PROUD = 0.40       # forward projection

# Secondary cornice — thinner band separating implied floors
MID_CORNICE_H = 0.4
MID_CORNICE_Z = 8.0        # height of the mid-floor division
MID_CORNICE_PROUD = 0.15

# Windows — 5 columns x 2 rows
WIN_COLS = 5
WIN_ROWS = 2
WIN_W = 1.8         # window opening width
WIN_H = 2.5         # window opening height
WIN_FRAME_T = 0.15  # frame border thickness
WIN_RECESS_D = 0.20 # how deep the window recess is into the facade
# Window row Z centers (bottom of window opening)
WIN_ROW_Z = [3.0, 10.5]   # first floor, second floor

# Door / entrance
DOOR_W = 3.0
DOOR_H = 4.0
DOOR_LEAF_W = 2.6
DOOR_LEAF_H = 3.6
DOOR_Y = FACADE_Y
DOOR_Z_BOTTOM = PLATFORM_H

# Pediment — projecting cap above the entrance
PEDIMENT_W = 5.0
PEDIMENT_H = 1.0
PEDIMENT_D = 0.6
PEDIMENT_Z = DOOR_Z_BOTTOM + DOOR_H + 0.1

# Decorative pilasters flanking the door
PILASTER_W = 0.40
PILASTER_D = 0.25
PILASTER_H = DOOR_H + PEDIMENT_H + 0.5

# Sidewalk
SIDEWALK_W = FACADE_W
SIDEWALK_D = 3.0
SIDEWALK_Y = -1.0   # in front of the stairs
CURB_H = 0.15

# Lamp post bases

def build(props_lib: str, zone_assignments: dict = None) -> dict:
    # Set skip environment flag
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # ===================================================================
    # 1. Materials
    # ===================================================================
    # Dark grey concrete ground (street level)
    ground_mat = make_mat("mat_ground", (0.25, 0.25, 0.25, 1.0), roughness=0.8)
    # Slate grey stone for stairs/landing
    stairs_mat = make_mat("mat_stairs", (0.35, 0.35, 0.35, 1.0), roughness=0.6)
    # Lighter concrete facade/pillars
    facade_mat = make_mat("mat_facade", (0.52, 0.50, 0.47, 1.0), roughness=0.7)
    # Dark bronze/brown doors
    door_mat = make_mat("mat_doors", (0.15, 0.10, 0.08, 1.0), roughness=0.4)
    # Door frame
    frame_mat = make_mat("mat_frame", (0.20, 0.18, 0.16, 1.0), roughness=0.5)
    # Base course — darker, rougher stone
    base_mat = make_mat("mat_base_course", (0.30, 0.28, 0.26, 1.0), roughness=0.85)
    # Cornice — lighter, smoother stone
    cornice_mat = make_mat("mat_cornice", (0.58, 0.56, 0.52, 1.0), roughness=0.55)
    # Window recess — near-black void
    win_recess_mat = make_mat("mat_win_recess", (0.08, 0.08, 0.10, 1.0), roughness=0.9)
    # Window frame — medium gray
    win_frame_mat = make_mat("mat_win_frame", (0.40, 0.38, 0.36, 1.0), roughness=0.5)
    # Pediment — warm light stone
    pediment_mat = make_mat("mat_pediment", (0.55, 0.52, 0.46, 1.0), roughness=0.6)
    # Sidewalk — lighter concrete
    sidewalk_mat = make_mat("mat_sidewalk", (0.48, 0.47, 0.45, 1.0), roughness=0.75)
    # Curb — medium gray
    curb_mat = make_mat("mat_curb", (0.38, 0.37, 0.35, 1.0), roughness=0.7)

    # ===================================================================
    # 2. Ground plane + sidewalk + curb
    # ===================================================================
    make_plane("Ground", (rw, rd), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), ground_mat)

    # Sidewalk strip — slightly raised, lighter material
    make_box("Sidewalk", (SIDEWALK_W, SIDEWALK_D, 0.08),
             (0.0, SIDEWALK_Y, 0.04), sidewalk_mat)

    # Curb — step between street and sidewalk
    make_box("Curb", (SIDEWALK_W, 0.20, CURB_H),
             (0.0, SIDEWALK_Y - SIDEWALK_D / 2 - 0.10, CURB_H / 2), curb_mat)

    # ===================================================================
    # 3. Landing platform (widened for column portico)
    # ===================================================================
    make_box("Platform", (PLATFORM_W, PLATFORM_D, PLATFORM_H),
             (0.0, PLATFORM_Y, PLATFORM_H / 2), stairs_mat)

    # Flight of 8 stone stairs
    step_height_incr = PLATFORM_H / NUM_STEPS
    step_run = (STAIR_Y_END - STAIR_Y_START) / NUM_STEPS

    for i in range(NUM_STEPS):
        step_height = (i + 1) * step_height_incr
        step_y_start = STAIR_Y_START + i * step_run
        step_depth = STAIR_Y_END - step_y_start
        y_center = step_y_start + step_depth / 2.0
        z_center = step_height / 2.0
        make_box(f"Step_{i}", (PLATFORM_W, step_depth, step_height),
                 (0.0, y_center, z_center), stairs_mat)

    # ===================================================================
    # 4. Facade wall
    # ===================================================================
    make_box("FacadeWall", (FACADE_W, FACADE_T, FACADE_H),
             (0.0, FACADE_Y, FACADE_H / 2), facade_mat)

    # Base course — slightly proud band at the bottom
    make_box("BaseCourse",
             (FACADE_W, FACADE_T + BASE_COURSE_PROUD, BASE_COURSE_H),
             (0.0, FACADE_Y - BASE_COURSE_PROUD / 2, BASE_COURSE_H / 2),
             base_mat)

    # Top cornice — projecting horizontal band at the top
    cornice_z = FACADE_H - CORNICE_H / 2
    make_box("TopCornice",
             (FACADE_W + 0.4, FACADE_T + CORNICE_PROUD, CORNICE_H),
             (0.0, FACADE_Y - CORNICE_PROUD / 2, cornice_z),
             cornice_mat)

    # Secondary mid-floor cornice
    make_box("MidCornice",
             (FACADE_W, FACADE_T + MID_CORNICE_PROUD, MID_CORNICE_H),
             (0.0, FACADE_Y - MID_CORNICE_PROUD / 2, MID_CORNICE_Z),
             cornice_mat)

    # ===================================================================
    # 5. Columns — 6 Doric cylinders across the portico
    # ===================================================================
    col_spacing = COLUMN_SPAN_W / (NUM_COLUMNS - 1)
    col_start_x = -COLUMN_SPAN_W / 2

    for i in range(NUM_COLUMNS):
        col_x = col_start_x + i * col_spacing
        col_z_center = COLUMN_Z_BASE + COLUMN_HEIGHT / 2
        make_cylinder(f"Column_{i}", COLUMN_RADIUS, COLUMN_HEIGHT,
                      (col_x, COLUMN_Y, col_z_center), facade_mat)

    # ===================================================================
    # 6. Windows — 5 columns x 2 rows on the facade
    # ===================================================================
    # Window X positions: evenly spaced, avoiding the center entrance area
    # Columns are at x = [-8, -4.8, -1.6, +1.6, +4.8, +8]
    # Place windows between columns and also further out on the facade wings
    win_x_positions = [-18.0, -12.0, -6.0, 6.0, 12.0]

    for row_idx, row_z_base in enumerate(WIN_ROW_Z):
        for col_idx, win_x in enumerate(win_x_positions):
            wname = f"WinRecess_r{row_idx}_c{col_idx}"
            fname = f"WinFrame_r{row_idx}_c{col_idx}"
            win_z_center = row_z_base + WIN_H / 2

            # Window recess (dark void box recessed into the facade)
            make_box(wname, (WIN_W, WIN_RECESS_D, WIN_H),
                     (win_x, FACADE_Y - WIN_RECESS_D / 2, win_z_center),
                     win_recess_mat)

            # Window frame (slightly larger box around the recess)
            make_box(fname,
                     (WIN_W + WIN_FRAME_T * 2, 0.08,
                      WIN_H + WIN_FRAME_T * 2),
                     (win_x, FACADE_Y - FACADE_T / 2 - 0.04, win_z_center),
                     win_frame_mat)

    # ===================================================================
    # 7. Entrance — door frame, double doors, pediment, pilasters
    # ===================================================================
    # Door frame
    door_z_center = DOOR_Z_BOTTOM + DOOR_H / 2
    make_box("DoorFrame", (DOOR_W, 0.6, DOOR_H),
             (0.0, DOOR_Y, door_z_center), frame_mat)

    # Double doors
    door_leaf_z = DOOR_Z_BOTTOM + DOOR_LEAF_H / 2
    make_box("DoubleDoors", (DOOR_LEAF_W, 0.2, DOOR_LEAF_H),
             (0.0, DOOR_Y + 0.2, door_leaf_z), door_mat)

    # Pediment — projecting cap above the entrance
    make_box("Pediment", (PEDIMENT_W, PEDIMENT_D, PEDIMENT_H),
             (0.0, FACADE_Y - PEDIMENT_D / 2 + FACADE_T / 2, PEDIMENT_Z),
             pediment_mat)

    # Decorative pilasters flanking the door
    pilaster_z_center = DOOR_Z_BOTTOM + PILASTER_H / 2
    make_box("Pilaster_L", (PILASTER_W, PILASTER_D, PILASTER_H),
             (-DOOR_W / 2 - PILASTER_W / 2, FACADE_Y - PILASTER_D / 2,
              pilaster_z_center), facade_mat)
    make_box("Pilaster_R", (PILASTER_W, PILASTER_D, PILASTER_H),
             (+DOOR_W / 2 + PILASTER_W / 2, FACADE_Y - PILASTER_D / 2,
              pilaster_z_center), facade_mat)



    # ===================================================================
    # 9. Lights (Daylight)
    # ===================================================================
    lighting = apply_lighting_preset(META["lighting_preset"])

    # ===================================================================
    # 10. Fixed props registry
    # ===================================================================
    fixed = [
        {"id": "Sidewalk",   "asset_id": "_inline_box",
         "location": [0.0, SIDEWALK_Y, 0.04]},
        {"id": "Curb",       "asset_id": "_inline_box",
         "location": [0.0, SIDEWALK_Y - SIDEWALK_D / 2 - 0.10, CURB_H / 2]},
        {"id": "BaseCourse", "asset_id": "_inline_box",
         "location": [0.0, FACADE_Y, BASE_COURSE_H / 2]},
        {"id": "TopCornice", "asset_id": "_inline_box",
         "location": [0.0, FACADE_Y, cornice_z]},
        {"id": "MidCornice", "asset_id": "_inline_box",
         "location": [0.0, FACADE_Y, MID_CORNICE_Z]},
        {"id": "Pediment",   "asset_id": "_inline_box",
         "location": [0.0, FACADE_Y, PEDIMENT_Z]},
        {"id": "Pilaster_L", "asset_id": "_inline_box",
         "location": [-DOOR_W / 2 - PILASTER_W / 2, FACADE_Y, pilaster_z_center]},
        {"id": "Pilaster_R", "asset_id": "_inline_box",
         "location": [+DOOR_W / 2 + PILASTER_W / 2, FACADE_Y, pilaster_z_center]},

    ]

    # Register columns
    for i in range(NUM_COLUMNS):
        col_x = col_start_x + i * col_spacing
        col_z_center = COLUMN_Z_BASE + COLUMN_HEIGHT / 2
        fixed.append({
            "id": f"Column_{i}", "asset_id": "_inline_cylinder",
            "location": [col_x, COLUMN_Y, col_z_center],
        })

    actors = []
    hero_props = []

    # ===================================================================
    # 11. Cameras
    # ===================================================================
    cameras = []

    # EWS Wide establishing — low-angle looking up the stairs toward
    # the columns and double doors
    cam_establishing = make_camera(
        "CAM_establishing",
        location=(0.0, -12.0, 0.5),
        target=(0.0, 7.5, 3.0),
        lens_mm=24.0, shot_type="EWS",
        use_for=["establishing", "transition"],
        hide=[], clean=True,
    )
    cameras.append({
        "name": cam_establishing.name,
        "type": "EWS",
        "use_for": ["establishing", "transition"],
        "hide": [],
        "clean": True,
        "lens_mm": cam_establishing.data.lens,
    })

    # MS Medium shot — closer, looking straight at the entrance
    cam_tight_entrance = make_camera(
        "CAM_tight_entrance",
        location=(0.0, -4.0, 3.0),
        target=(0.0, 7.7, 3.0),
        lens_mm=50.0, shot_type="MS",
        use_for=["establishing", "transition"],
        hide=[], clean=True,
    )
    cameras.append({
        "name": cam_tight_entrance.name,
        "type": "MS",
        "use_for": ["establishing", "transition"],
        "hide": [],
        "clean": True,
        "lens_mm": cam_tight_entrance.data.lens,
    })

    set_skip_environment(False)

    return {
        "archetype_id": META["archetype_id"],
        "version":      META["version"],
        "description":  META["description"],
        "room": {"size_m": META["room_size_m"]},
        "slots": {
            "actors":      actors,
            "hero_props":  hero_props,
            "fixed_props": fixed,
        },
        "cameras":  cameras,
        "lighting": lighting,
        "blocking_pattern": BLOCKING_PATTERN,
    }
