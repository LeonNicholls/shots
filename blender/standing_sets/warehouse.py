"""
standing_sets/warehouse.py
==========================
Standing set builder for warehouse.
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


@register_set("warehouse")
def build_warehouse():
    """Industrial warehouse — ~18m × 13m × 5m. Rusted corrugated metal
    walls punctured by light shafts, suspended fluorescent fixtures
    along the ceiling, central steel support pillar.

    Origin at floor center. Long axis runs east-west (X). The roll-up
    vehicle door is on the SOUTH wall (-Y); a human-scale service door
    is on the WEST wall (-X).

    Action zones (queried via library.snap_world(root, name)):

      center_floor       — main standoff space (face-to-face, group)
      crate_opening_zone — graveside/crate interaction spot (face-to-face, group)
      pillar_cover_n/s   — flanking the central pillar (cover_reveal)
      shaft_E_zone       — caught in eastern light shaft (silhouette)
      shaft_W_zone       — caught in western light shaft (silhouette)
      barrel_cluster_NE  — pre-staged northeast prop area
      barrel_cluster_SW  — pre-staged southwest prop area
      roll_door_zone     — south entry, vehicle-scale arrival
      service_door_zone  — west entry, human-scale arrival

    Prop attachment snaps (where the scene builder spawns dressing):

      barrel_anchor_1..6 — for steel_barrel spawns
      pallet_anchor_1..4 — for wooden_pallet spawns (against walls)
      tire_anchor_1..2   — for tire_stack spawns
    """
    with AssetCollection("warehouse") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 18.0    # east-west extent (X)
        D = 13.0    # north-south extent (Y)
        H = 5.0     # ceiling height
        # ~234 m² ≈ 2520 sq ft, matching the spec.

        # Material assignments — see asset_materials.MATERIAL_SPECS.
        MAT_FLOOR    = "CONCRETE_FLOOR"
        MAT_WALL     = "RUSTED_METAL_WARM"
        MAT_CEILING  = "RUSTED_METAL_WARM"
        MAT_STRUCT   = "STEEL_GREY_DARK"      # trusses, stringers, pillar
        MAT_FIXTURE  = "METAL_BRUSHED_STEEL"  # fluorescent housings
        MAT_TUBE     = "EMISSIVE_FLUORESCENT" # the lit panel under housing
        MAT_HARDWARE = "STEEL_GREY_DARK"      # suspension rods, base plates

        # === FLOOR ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)

        # === WALLS ===
        # All four walls are corrugated panels. Door openings are
        # produced by splitting a wall into two segments with a gap;
        # a thin lintel spans the top of the gap.

        # NORTH wall (full, no openings) — y = +D/2, ribs face -Y
        _corrugated_wall_x("wall_n", W, H, (0, +D / 2, H / 2),
                           rib_inward_y=-1, material=MAT_WALL)

        # SOUTH wall — split around a 3.5 m roll-up door.
        roll_door_w = 3.5
        roll_door_h = 3.0  # roll-up door clearance
        seg_w = (W - roll_door_w) / 2
        # West segment of south wall
        _corrugated_wall_x(
            "wall_s_W", seg_w, H,
            (-(roll_door_w / 2 + seg_w / 2), -D / 2, H / 2),
            rib_inward_y=+1, material=MAT_WALL,
        )
        # East segment of south wall
        _corrugated_wall_x(
            "wall_s_E", seg_w, H,
            (+(roll_door_w / 2 + seg_w / 2), -D / 2, H / 2),
            rib_inward_y=+1, material=MAT_WALL,
        )
        # Lintel above the roll-up door (no ribs, just a flat panel)
        box("wall_s_lintel",
            (roll_door_w, 0.04, H - roll_door_h),
            (0, -D / 2, roll_door_h + (H - roll_door_h) / 2),
            material=MAT_WALL)

        # EAST wall — full, ribs face -X
        _corrugated_wall_y("wall_e", D, H, (+W / 2, 0, H / 2),
                           rib_inward_x=-1, material=MAT_WALL)

        # WEST wall — split around a 1.0 m service door.
        svc_door_w = 1.0
        svc_door_h = 2.2
        svc_seg_d = (D - svc_door_w) / 2
        _corrugated_wall_y(
            "wall_w_N", svc_seg_d, H,
            (-W / 2, +(svc_door_w / 2 + svc_seg_d / 2), H / 2),
            rib_inward_x=+1, material=MAT_WALL,
        )
        _corrugated_wall_y(
            "wall_w_S", svc_seg_d, H,
            (-W / 2, -(svc_door_w / 2 + svc_seg_d / 2), H / 2),
            rib_inward_x=+1, material=MAT_WALL,
        )
        # Lintel above the service door
        box("wall_w_lintel",
            (0.04, svc_door_w, H - svc_door_h),
            (-W / 2, 0, svc_door_h + (H - svc_door_h) / 2),
            material=MAT_WALL)

        # === ROOF ===
        # Corrugated ceiling plate. Real warehouse ceilings are
        # corrugated metal on trusses; we approximate with a flat
        # plate and add visible truss beams below.
        ceiling_t = 0.04
        plane("ceiling", (W, D), (0, 0, H + ceiling_t / 2),
              material=MAT_CEILING)

        # I-beam trusses spanning east-west, every ~3 m along Y.
        truss_z = H - 0.30
        truss_ys = [-D / 2 + 1.5, -D / 2 + 4.5,
                    -D / 2 + 7.5, -D / 2 + 10.5]
        for i, y in enumerate(truss_ys):
            _truss_beam(f"truss_{i}", W, (0, y, truss_z), axis="X",
                        material=MAT_STRUCT)

        # Two longitudinal stringers (visual rhythm; also support the
        # fluorescent fixtures).
        for i, x in enumerate([-W / 4, +W / 4]):
            box(f"stringer_{i}", (0.08, D, 0.15),
                (x, 0, truss_z - 0.10),
                material=MAT_STRUCT)

        # === CENTRAL SUPPORT PILLAR ===
        # Single steel column near the visual center, slightly north of
        # the geometric center to leave the main standoff area open.
        pillar_r = 0.10
        cylinder("pillar", pillar_r, H, (0, +1.0, H / 2),
                 smooth=True, material=MAT_STRUCT)
        box("pillar_base", (0.40, 0.40, 0.04), (0, +1.0, 0.02),
            material=MAT_STRUCT)
        box("pillar_cap", (0.30, 0.30, 0.03), (0, +1.0, H - 0.015),
            material=MAT_STRUCT)

        # === FLUORESCENT FIXTURES ===
        # Eight fixtures: 4 along Y × 2 columns. Each is a thin housing
        # box plus suspension rods plus an area light underneath. The
        # underside panel uses EMISSIVE_FLUORESCENT so the fixture reads
        # as a bright source in the beauty pass even without volume
        # scattering.
        fixture_z = H - 0.40
        fixture_l = 1.20
        cool_white = (0.92, 0.95, 1.0)
        fixture_ys = [-D / 2 + 2.5, -D / 2 + 5.5,
                      -D / 2 + 8.5, -D / 2 + 11.5]
        for i, y in enumerate(fixture_ys):
            for j, x in enumerate([-W / 4, +W / 4]):
                # Fixture housing — brushed metal box, slightly thicker
                # than the emissive panel below.
                box(f"fixture_{i}_{j}",
                    (0.10, fixture_l, 0.05),
                    (x, y, fixture_z),
                    material=MAT_FIXTURE)
                # Emissive underside (so the bright tube is geometric,
                # not just a light)
                box(f"fixture_{i}_{j}_tube",
                    (0.08, fixture_l - 0.04, 0.01),
                    (x, y, fixture_z - 0.03),
                    material=MAT_TUBE)
                # Two suspension rods from truss to fixture
                for k, dy in enumerate(
                        [-fixture_l / 2 + 0.10, +fixture_l / 2 - 0.10]):
                    cylinder(f"fixture_{i}_{j}_rod_{k}",
                             0.005, 0.30,
                             (x, y + dy, fixture_z + 0.175),
                             material=MAT_HARDWARE)
                # Area light underneath, shining down (default rotation)
                area_light(
                    f"fluoro_{i}_{j}",
                    energy=200, color=cool_white,
                    location=(x, y, fixture_z - 0.06),
                    size=(0.10, fixture_l),
                )

        # === LIGHT-SHAFT SPOTS ===
        # The visual signature. Spot lights aimed inward through "holes"
        # in the side walls — narrow cones at angled trajectories
        # produce the dramatic crisscrossing shafts that land on the
        # floor. Going with Option B (no Cycles volume scattering): the
        # shaft bodies are prompt-time information for NB2; here we
        # only need the floor-impact pattern in the beauty/depth passes.
        warm_shaft = (1.0, 0.85, 0.70)

        # East wall: 3 shafts coming through, angled down-and-west
        east_shafts = [
            (3.8, -3.5),   # (z height, y position)
            (4.0, +1.5),
            (3.6, +5.0),
        ]
        for i, (sz, sy) in enumerate(east_shafts):
            spot_light(
                f"shaft_E_{i}",
                energy=1500, color=warm_shaft,
                location=(+W / 2 - 0.08, sy, sz),
                target_location=(-W / 4, sy - 1.5, 0),
                cone_deg=8.0, blend=0.06,
            )

        # West wall: 3 shafts angled down-and-east
        west_shafts = [
            (4.1, -1.5),
            (3.7, +3.5),
            (3.9, -4.5),
        ]
        for i, (sz, sy) in enumerate(west_shafts):
            spot_light(
                f"shaft_W_{i}",
                energy=1500, color=warm_shaft,
                location=(-W / 2 + 0.08, sy, sz),
                target_location=(+W / 4, sy + 1.5, 0),
                cone_deg=8.0, blend=0.06,
            )

        # Two additional high-roof shafts coming through the ceiling
        # near the trusses (rust-hole sunbeams from above).
        for i, (sx, sy) in enumerate([(-2.0, +2.0), (+3.5, -2.5)]):
            spot_light(
                f"shaft_roof_{i}",
                energy=1200, color=warm_shaft,
                location=(sx, sy, H - 0.05),
                target_location=(sx + 1.0, sy + 1.0, 0),
                cone_deg=10.0, blend=0.08,
            )

        # === DOOR EXTERIOR FACADES ===
        # Flat textured backdrop planes behind each door opening,
        # simulating an industrial yard visible through the doorways.
        # Named with "backdrop" so render_scene._apply_backdrop_textures()
        # picks them up and swaps in the real texture at render time.

        # Roll-up door (south wall) — oversized to prevent seeing edges.
        # Door opening is 3.5 × 3.0m; backdrop is 8.0 × 5.0m for margin.
        box("warehouse_roll_door_backdrop",
            (8.0, 0.02, 5.0),
            (0, -D / 2 - 1.5, 2.5),
            material="EMISSIVE_DAYLIGHT_SKY")

        # Service door (west wall) — oversized backdrop.
        # Door opening is 1.0 × 2.2m; backdrop is 4.0 × 4.0m for margin.
        box("warehouse_service_door_backdrop",
            (0.02, 4.0, 4.0),
            (-W / 2 - 1.5, 0, 2.0),
            material="EMISSIVE_DAYLIGHT_SKY")

        # === ADDITIONAL SUPPORT POLES ===
        # Reference photo shows 2-3 vertical steel columns. The existing
        # central pillar is at (0, +1.0). Add two flanking columns to
        # frame the main standoff space without obstructing action zones.
        for i, (px, py) in enumerate([(-4.0, +1.0), (+4.0, +1.0)]):
            cylinder(f"pillar_side_{i}", pillar_r, H,
                     (px, py, H / 2), smooth=True, material=MAT_STRUCT)
            box(f"pillar_side_{i}_base", (0.40, 0.40, 0.04),
                (px, py, 0.02), material=MAT_STRUCT)
            box(f"pillar_side_{i}_cap", (0.30, 0.30, 0.03),
                (px, py, H - 0.015), material=MAT_STRUCT)

        # === HORIZONTAL PIPE RUNS ===
        # Industrial conduit/piping along the north wall interior,
        # running east-west at two heights. Adds the plumbing vocabulary
        # visible in the reference photo.
        pipe_r = 0.04
        for i, pz in enumerate([3.5, 4.0]):
            cylinder(f"pipe_N_{i}", pipe_r, W,
                     (0, +D / 2 - 0.30, pz),
                     rotation=(0, 90, 0),
                     smooth=True, material=MAT_STRUCT)

        # === ACTION ZONES ===
        # facing_deg follows scene_builder convention: 0° = +Y,
        # 90° = +X, 180° = -Y, 270° = -X.

        # Central standoff — the main action space.
        # Offset X to avoid direct line-of-sight to the central
        # pillar at (0, +1.0).
        action_zone(
            ac, "center_floor", (-1.5, -2.0, 0),
            facing_deg=0,
            archetype_tags=[
                "face_to_face_OTS_2P", "standoff_3P",
                "group_around_object", "single_standing",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=2.5,
        )

        # Crate opening zone (specifically for scenes interacting with the central crate)
        action_zone(
            ac, "crate_opening_zone", (-1.5, -2.0, 0),
            facing_deg=0,
            archetype_tags=[
                "face_to_face_OTS_2P", "group_around_object", "single_standing",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=1.5,
        )

        # Pillar cover — character peeks from behind the central pillar.
        # _n is the position to the north of the pillar (character faces
        # south, peeking around toward the standoff area).
        action_zone(
            ac, "pillar_cover_n", (0, +1.6, 0),
            facing_deg=180,
            archetype_tags=["cover_reveal", "single_close"],
            valid_yaw_arc=[120, 240],
            footprint_radius=0.5,
        )
        action_zone(
            ac, "pillar_cover_s", (0, +0.4, 0),
            facing_deg=0,
            archetype_tags=["cover_reveal", "single_close"],
            valid_yaw_arc=[-60, 60],
            footprint_radius=0.5,
        )

        # Light-shaft silhouette zones — character standing in a beam,
        # backlit by the shaft. Camera goes opposite the light source.
        action_zone(
            ac, "shaft_E_zone", (-1.5, +1.0, 0),
            facing_deg=270,  # facing west; light comes from east
            archetype_tags=["backlit_silhouette", "single_dramatic"],
            valid_yaw_arc=[180, 360],
            footprint_radius=0.7,
        )
        action_zone(
            ac, "shaft_W_zone", (+1.5, +3.0, 0),
            facing_deg=90,   # facing east; light comes from west
            archetype_tags=["backlit_silhouette", "single_dramatic"],
            valid_yaw_arc=[0, 180],
            footprint_radius=0.7,
        )

        # Pre-staged barrel cluster zones — interrogation/dealing feel.
        action_zone(
            ac, "barrel_cluster_NE", (+5.0, +4.0, 0),
            facing_deg=225,  # facing toward room center, SW
            archetype_tags=[
                "face_to_face_OTS_2P", "standing_over_seated",
                "group_around_object", "single_standing",
            ],
            valid_yaw_arc=[90, 360],
            footprint_radius=1.8,
        )
        action_zone(
            ac, "barrel_cluster_SW", (-5.0, -3.0, 0),
            facing_deg=45,   # facing toward room center, NE
            archetype_tags=[
                "face_to_face_OTS_2P", "standing_over_seated",
                "group_around_object", "single_standing",
            ],
            valid_yaw_arc=[-90, 180],
            footprint_radius=1.8,
        )

        # Door thresholds — entry/arrival zones.
        action_zone(
            ac, "roll_door_zone", (0, -D / 2 + 1.5, 0),
            facing_deg=0,    # facing into the warehouse (+Y)
            archetype_tags=["arrival_wide", "entrance_reveal", "doorway_threshold"],
            valid_yaw_arc=[0, 180],
            footprint_radius=2.0,
        )
        action_zone(
            ac, "service_door_zone", (-W / 2 + 1.0, 0, 0),
            facing_deg=90,   # facing east, into the warehouse
            archetype_tags=["single_entry", "arrival_close", "doorway_threshold"],
            valid_yaw_arc=[0, 180],
            footprint_radius=1.0,
        )

        # === PROP ATTACHMENT SNAPS ===
        # Plain snaps (no metadata) — the scene builder spawns dressing
        # props at these points.

        # Steel barrels — six total, two clusters of three (matching
        # the action zones above so cameras have something to compose
        # against in interrogation beats).
        ac.snap("barrel_anchor_1", (+4.5, +3.5, 0))
        ac.snap("barrel_anchor_2", (+5.6, +4.6, 0))
        ac.snap("barrel_anchor_3", (+5.0, +3.0, 0))
        ac.snap("barrel_anchor_4", (-5.5, -2.0, 0))
        ac.snap("barrel_anchor_5", (-4.5, -3.5, 0))
        ac.snap("barrel_anchor_6", (-5.0, -1.4, 0))

        # Wooden pallets — leaning against the long walls.
        ac.snap("pallet_anchor_1", (+W / 2 - 0.50, -3.0, 0))
        ac.snap("pallet_anchor_2", (+W / 2 - 0.50, +5.5, 0))
        ac.snap("pallet_anchor_3", (-W / 2 + 0.50, +2.5, 0))
        ac.snap("pallet_anchor_4", (-W / 2 + 0.50, -5.0, 0))

        # Tire stacks — corner clutter.
        ac.snap("tire_anchor_1", (+W / 2 - 1.20, -5.5, 0))
        ac.snap("tire_anchor_2", (-W / 2 + 1.20, +5.5, 0))

        # === SIMULATED TEXTURED FACADES (SET DRESSING) ===
        # 1. 3D Volumetric industrial forklift near SW corner
        # Main chassis body
        forklift_body = box("warehouse_forklift_body", (1.2, 0.9, 0.6), (-6.0, -3.0, 0.3), material="FORKLIFT_YELLOW")
        # Rear engine/counterweight block
        box("warehouse_forklift_counterweight", (0.3, 0.9, 0.75), (-6.45, -3.0, 0.375), material="FORKLIFT_YELLOW")
        # Front cowling/dashboard block
        box("warehouse_forklift_cowling", (0.2, 0.9, 0.8), (-5.5, -3.0, 0.4), material="FORKLIFT_YELLOW")

        # Front Mast vertical rails
        box("warehouse_forklift_mast_L", (0.08, 0.08, 1.8), (-5.35, -3.2, 0.9), material=MAT_STRUCT)
        box("warehouse_forklift_mast_R", (0.08, 0.08, 1.8), (-5.35, -2.8, 0.9), material=MAT_STRUCT)

        # Front Forks (extending east/+X)
        box("warehouse_forklift_fork_L", (0.9, 0.08, 0.04), (-4.9, -3.2, 0.08), material=MAT_STRUCT)
        box("warehouse_forklift_fork_R", (0.9, 0.08, 0.04), (-4.9, -2.8, 0.08), material=MAT_STRUCT)

        # Cabin cage vertical supports
        cylinder("warehouse_forklift_post_FL", 0.02, 1.15, (-5.5, -3.3, 1.175), material=MAT_STRUCT)
        cylinder("warehouse_forklift_post_FR", 0.02, 1.15, (-5.5, -2.7, 1.175), material=MAT_STRUCT)
        cylinder("warehouse_forklift_post_BL", 0.02, 1.15, (-6.5, -3.3, 1.175), material=MAT_STRUCT)
        cylinder("warehouse_forklift_post_BR", 0.02, 1.15, (-6.5, -2.7, 1.175), material=MAT_STRUCT)
        
        # Cabin Roof
        box("warehouse_forklift_roof", (1.1, 0.8, 0.04), (-6.0, -3.0, 1.75), material="FORKLIFT_YELLOW")

        # Cabin Interior Details
        # Seat (cushioned black chair block inside cabin)
        box("warehouse_forklift_seat_base", (0.35, 0.35, 0.1), (-6.0, -3.0, 0.65), material="PLASTIC_BLACK")
        box("warehouse_forklift_seat_back", (0.08, 0.35, 0.35), (-6.15, -3.0, 0.875), material="PLASTIC_BLACK")
        # Steering Wheel & column (facing driver)
        cylinder("warehouse_forklift_steering_column", 0.015, 0.35, (-5.7, -3.0, 0.825), rotation=(0, -45, 0), material=MAT_STRUCT)
        torus("warehouse_forklift_steering_wheel", major=0.10, minor=0.012, location=(-5.82, -3.0, 0.95), rotation=(0, -45, 0), smooth=True, material="PLASTIC_BLACK")
        # Control levers
        cylinder("warehouse_forklift_lever_1", 0.008, 0.15, (-5.6, -3.15, 0.8), rotation=(15, 0, 0), material=MAT_STRUCT)
        cylinder("warehouse_forklift_lever_2", 0.008, 0.15, (-5.6, -3.20, 0.8), rotation=(-10, 0, 0), material=MAT_STRUCT)

        # Wheels (4 dark cylinders, rotated 90 degrees around X)
        cylinder("warehouse_forklift_wheel_FL", 0.25, 0.2, (-5.6, -3.4, 0.25), rotation=(90, 0, 0), smooth=True, material="PLASTIC_BLACK")
        cylinder("warehouse_forklift_wheel_FR", 0.25, 0.2, (-5.6, -2.6, 0.25), rotation=(90, 0, 0), smooth=True, material="PLASTIC_BLACK")
        cylinder("warehouse_forklift_wheel_BL", 0.25, 0.2, (-6.4, -3.4, 0.25), rotation=(90, 0, 0), smooth=True, material="PLASTIC_BLACK")
        cylinder("warehouse_forklift_wheel_BR", 0.25, 0.2, (-6.4, -2.6, 0.25), rotation=(90, 0, 0), smooth=True, material="PLASTIC_BLACK")

        # 2. 3D Closed wooden crate near north wall
        _make_crate_3d("warehouse_crate_closed", (-5.0, +5.5, 0.5), (1.0, 1.0, 1.0), open_crate=False)

        # 3. 3D Open wooden crate showing a glowing interior near north wall
        _make_crate_3d("warehouse_crate_open", (+5.0, +5.5, 0.5), (1.0, 1.0, 1.0), open_crate=True)

        # 4. 3D Open wooden crate near center floor/crate opening zone
        _make_crate_3d("warehouse_crate_center_open", (-1.5, -1.0, 0.5), (1.0, 1.0, 1.0), open_crate=True)
        ac.snap("crate_center_open_C", (-1.5, -1.0, 1.0))

        # === BACKGROUND ANCHOR CAMERAS ===
        cam_snap = ac.snap("anchor_cam_establishing", (6.6462, -4.5608, 4.1329))
        cam_snap["focal_length"] = 32.6
        ac.snap("anchor_target_establishing", (-2.9171, 0.1217, 0.0))

        # Master Camera (Promoted to CAM_master)
        cam_snap = ac.snap("anchor_cam_master", (6.6462, -4.5608, 4.1329))
        cam_snap["focal_length"] = 32.6
        ac.snap("anchor_target_master", (-2.9171, 0.1217, 0.0))

        ac.snap("anchor_cam_wall_north", (0, -5.00, 1.5))
        ac.snap("anchor_target_wall_north", (0, 6.50, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 5.00, 1.5))
        ac.snap("anchor_target_wall_south", (0, -6.50, 1.5))

        ac.snap("anchor_cam_wall_east", (-7.50, 0, 1.5))
        ac.snap("anchor_target_wall_east", (9.00, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (7.50, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-9.00, 0, 1.5))

        # Northwest High Master Camera
        cam_snap = ac.snap("anchor_cam_master_nw_high", (-8.917, 4.7576, 4.0313))
        cam_snap["focal_length"] = 30.3
        ac.snap("anchor_target_master_nw_high", (1.2436, 0.4614, 0.0))

        # Southwest High Master Camera
        cam_snap = ac.snap("anchor_cam_master_sw_high", (-5.6325, -4.8209, 2.9424))
        cam_snap["focal_length"] = 30.82
        ac.snap("anchor_target_master_sw_high", (2.0535, 2.8437, 0.0))

        # Northeast Master Camera
        cam_snap = ac.snap("anchor_cam_master_ne", (8.8395, 6.1863, 1.5939))
        cam_snap["focal_length"] = 30.82
        ac.snap("anchor_target_master_ne", (1.4222, 0.7517, 0.0))
