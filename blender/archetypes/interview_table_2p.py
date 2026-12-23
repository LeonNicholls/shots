"""
archetypes/interview_table_2p.py
=================================

Two characters across a small table, slightly closer than restaurant
geometry, often with documents, a recording device, or a desk lamp
between them. Distinct from `office_desk_2p` (no power-asymmetric desk)
and from `restaurant_2p_table` (more transactional, less social).

Both characters at near-equal weight — no authority gradient. The
recording device or document on the table grounds the scene in
information-gathering rather than relationship.

Layout (top-down, +Y north):
                   ┌─────────────┐
                   │   Wall_N    │
                   │             │
            ACTOR_A (north chair)│  <- subject / interviewee
              ▲    │             │
              │    │  TABLE      │
              │    │  [recorder] │
              ▼    │             │
            ACTOR_B (south chair)│  <- interviewer
                   │   Wall_S    │
                   └─────────────┘

Suited for: journalist interviews, therapy intake, casting auditions,
talking-head explanatory formats, true-crime interrogations,
investigative docu-style.

Lighting: documentary register (flat, clear, neutral) by default.
Alternate "interrogation" register uses harder key + less fill —
selectable via the lighting preset override.
"""

import bpy
import math

from archetype_helpers import (
    append_asset, make_proxy, build_room_shell,
    apply_lighting_preset, snap_world, place_seated_on_furniture,
    seat_actor, stand_actor,
    set_skip_environment, is_environment_skipped,
    register_posture_variants,
)
from archetypes._camera_kit import (
    add_master_smart, add_two_shot_smart, add_master, add_two_shot, add_mcu_pair, add_cu_pair,
    add_ots_pair, add_insert_smart, add_insert, USE_FOR, make_camera,
    add_cu_pair_smart, add_mcu_pair_smart, add_ots_pair_smart,
)


META = {
    "archetype_id": "interview_table_2p",
    "version":      "1.0.0",
    "description":  "Two characters across a small table — no power "
                    "asymmetry. Recording device / documents between "
                    "them ground the scene in information-gathering. "
                    "Suited for journalist interviews, therapy intake, "
                    "casting auditions, talking-head and interrogation "
                    "formats.",
    "num_actors":   2,
    "lighting_preset": "documentary",
    "room_size_m":  [5.0, 6.0, 2.8],
    "posture_variants": {
        "ACTOR_A": {
            "seated_at_table": {
                "asset_id": "character_seated_at_table",
                "object_name": "ACTOR_A",
                "default_posture": "seated_at_table"
            },
            "standing": {
                "asset_id": "character_standing",
                "object_name": "ACTOR_A__standing",
                "default_posture": "standing"
            }
        },
        "ACTOR_B": {
            "seated_at_table": {
                "asset_id": "character_seated_at_table",
                "object_name": "ACTOR_B",
                "default_posture": "seated_at_table"
            },
            "standing": {
                "asset_id": "character_standing",
                "object_name": "ACTOR_B__standing",
                "default_posture": "standing"
            }
        }
    }
}




# Blocking pattern — describes actor arrangement independently of environment.
BLOCKING_PATTERN = {
    "pattern_id": "face_to_face_seated_2p",
    "num_actors": 2,
    "arrangement": "face_to_face",
    "zone_requirements": [
        {
            "slot_id": "ACTOR_A",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "face_to_face_OTS_2P", "face_to_face_OTS_2P"],
            "face_target": "ACTOR_B",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "face_to_face_OTS_2P", "face_to_face_OTS_2P"],
            "face_target": "ACTOR_A",
        },
    ],
    "hero_prop_surfaces": ["table_surface"],
}

# --- Geometry constants ---
TABLE_HEIGHT     = 0.75   # standard table top
TABLE_LEN_X      = 1.10   # short axis: actors closer than restaurant
TABLE_LEN_Y      = 0.90   # north-south depth (between actors)
ACTOR_DISTANCE_Y = 0.55   # distance from table center to seated actor
                          # (table half-depth 0.45 + 0.10 chair offset)
HERO_PROP_Z      = TABLE_HEIGHT + 0.01
EYE_HEIGHT       = 1.30   # FALLBACK; queried per-actor


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Room — neutral, slightly cool. Avoids implicating a specific
    # setting (could be a newsroom, a clinic, a precinct).
    build_room_shell(rw, rd, rh,
                     floor_color=(0.38, 0.36, 0.34, 1.0),
                     wall_color=(0.72, 0.72, 0.70, 1.0),
                     ceiling_color=(0.86, 0.86, 0.86, 1.0))

    # 2. Lighting — documentary by default
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 3. Fixed props
    fixed = []

    # Small interview table at center
    table = append_asset(props_lib, "small_table", "TABLE_01",
                         (0, 0, 0))
    if table is None:
        table = make_proxy("TABLE_01",
                           (TABLE_LEN_X, TABLE_LEN_Y, TABLE_HEIGHT),
                           (0, 0, TABLE_HEIGHT/2))
    fixed.append({"id": "TABLE_01", "asset_id": "small_table",
                  "location": [0, 0, 0]})

    # Two chairs across the table.
    # CHAIR_NORTH: north of table, faces -Y (south, toward south chair) → yaw=180
    # CHAIR_SOUTH: south of table, faces +Y (north) → yaw=0
    chair_n = append_asset(props_lib, "dining_chair", "CHAIR_NORTH",
                           (0, ACTOR_DISTANCE_Y, 0), yaw_deg=180)
    if chair_n is None:
        chair_n = make_proxy("CHAIR_NORTH", (0.45, 0.45, 0.95),
                             (0, ACTOR_DISTANCE_Y, 0.475))
    fixed.append({"id": "CHAIR_NORTH", "asset_id": "dining_chair",
                  "location": [0, ACTOR_DISTANCE_Y, 0], "yaw_deg": 180})

    chair_s = append_asset(props_lib, "dining_chair", "CHAIR_SOUTH",
                           (0, -ACTOR_DISTANCE_Y, 0), yaw_deg=0)
    if chair_s is None:
        chair_s = make_proxy("CHAIR_SOUTH", (0.45, 0.45, 0.95),
                             (0, -ACTOR_DISTANCE_Y, 0.475))
    fixed.append({"id": "CHAIR_SOUTH", "asset_id": "dining_chair",
                  "location": [0, -ACTOR_DISTANCE_Y, 0], "yaw_deg": 0})

    # Desk lamp on table — practical light, also signals "interview"
    lamp = append_asset(props_lib, "table_lamp", "TABLE_LAMP",
                        (-0.40, 0.10, TABLE_HEIGHT))
    if lamp is not None:
        fixed.append({"id": "TABLE_LAMP", "asset_id": "table_lamp",
                      "location": [-0.40, 0.10, TABLE_HEIGHT]})

    # 4. Actors — register posture variants and pose them
    actors = []

    a_variants = register_posture_variants(
        "ACTOR_A", props_lib,
        ["seated_at_table", "standing"],
        "seated_at_table",
        (0, ACTOR_DISTANCE_Y, 0),
        180.0
    )
    actor_a = bpy.data.objects.get("ACTOR_A")
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.4),
                             (0, ACTOR_DISTANCE_Y, 0.7))
    actor_a_standing = bpy.data.objects.get("ACTOR_A__standing")
    if actor_a_standing is None:
        actor_a_standing = make_proxy("ACTOR_A__standing", (0.5, 0.5, 1.8),
                                      (0, ACTOR_DISTANCE_Y, 0.9))
        actor_a_standing.hide_render = True
        actor_a_standing.hide_viewport = True

    b_variants = register_posture_variants(
        "ACTOR_B", props_lib,
        ["seated_at_table", "standing"],
        "seated_at_table",
        (0, -ACTOR_DISTANCE_Y, 0),
        0.0
    )
    actor_b = bpy.data.objects.get("ACTOR_B")
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.4),
                             (0, -ACTOR_DISTANCE_Y, 0.7))
    actor_b_standing = bpy.data.objects.get("ACTOR_B__standing")
    if actor_b_standing is None:
        actor_b_standing = make_proxy("ACTOR_B__standing", (0.5, 0.5, 1.8),
                                      (0, -ACTOR_DISTANCE_Y, 0.9))
        actor_b_standing.hide_render = True
        actor_b_standing.hide_viewport = True

    if zone_assignments and "ACTOR_A" in zone_assignments:
        a_data = seat_actor(actor_a, zone_assignments["ACTOR_A"],
                            face_target=actor_b, posture="seated_at_table")
        b_data = seat_actor(actor_b, zone_assignments["ACTOR_B"],
                            face_target=actor_a, posture="seated_at_table")
        stand_actor(actor_a_standing, location=actor_a.location, face_target=actor_b_standing, posture="standing")
        stand_actor(actor_b_standing, location=actor_b.location, face_target=actor_a_standing, posture="standing")
    else:
        a_data = seat_actor(actor_a, chair_n, face_target=actor_b,
                            posture="seated_at_table")
        b_data = seat_actor(actor_b, chair_s, face_target=actor_a,
                            posture="seated_at_table")
        stand_actor(actor_a_standing, location=(0, ACTOR_DISTANCE_Y, 0), face_target=actor_b_standing, posture="standing")
        stand_actor(actor_b_standing, location=(0, -ACTOR_DISTANCE_Y, 0), face_target=actor_a_standing, posture="standing")

    actors.append({"id": "ACTOR_A", "asset_id": "character_seated_at_table",
                   "default_position": "north_chair",
                   "role_hint": "subject",
                   "required": True, "posture": "seated_at_table"})
    actors.append({"id": "ACTOR_B", "asset_id": "character_seated_at_table",
                   "default_position": "south_chair",
                   "role_hint": "interviewer",
                   "required": True, "posture": "seated_at_table"})

    # 5. Hero props — up to 3 distinct prop slots on table surface.
    hero_props = []
    mid_x = (actor_a.location.x + actor_b.location.x) / 2
    mid_y = (actor_a.location.y + actor_b.location.y) / 2

    # Determine table surface Z
    prop_z = HERO_PROP_Z
    if zone_assignments:
        import bpy as _bpy
        best_dist = float('inf')
        best_snap = None
        for obj in _bpy.data.objects:
            sn = obj.get("snap_name", "")
            if (sn.startswith("table_") or sn.startswith("desk_")) and sn.endswith("_C"):
                wt = obj.matrix_world.translation
                dist = ((wt.x - mid_x)**2 + (wt.y - mid_y)**2) ** 0.5
                if dist < best_dist:
                    best_dist = dist
                    best_snap = obj
        if best_snap is not None:
            # Find the table top mesh sibling to get its actual surface Z
            snap_base = best_snap.name.rsplit("_C", 1)[0]
            snap_base = snap_base.replace("__snap_", "__")
            top_name = snap_base + "_top"
            top_obj = _bpy.data.objects.get(top_name)
            if top_obj is not None and top_obj.type == 'MESH':
                surface_z = top_obj.matrix_world.translation.z + top_obj.dimensions.z / 2
                prop_z = surface_z + 0.005
                print(f"  📏 Table surface at z={surface_z:.3f}, placing props at z={prop_z:.3f}")
            else:
                prop_z = best_snap.matrix_world.translation.z + 0.01

    _PROP_OFFSETS = [
        (0.0,   0.0),    # HERO_PROP_1 — audio recorder (center)
        (0.30, -0.20),   # HERO_PROP_2 — notepad/document (interviewer's side)
        (-0.25, 0.20),   # HERO_PROP_3 — water glass (interviewee's side)
    ]
    _PROP_DEFAULTS = [
        ("audio_recorder", "small_object"),
        ("notepad",        "flat_paper_object"),
        ("coffee_cup",     "drinkware"),
    ]

    for idx, ((dx, dy), (default_asset, category)) in enumerate(
            zip(_PROP_OFFSETS, _PROP_DEFAULTS), start=1):
        slot_id = f"HERO_PROP_{idx}"
        px = mid_x + dx
        py = mid_y + dy
        prop_obj = append_asset(props_lib, default_asset, slot_id,
                                (px, py, prop_z))
        if prop_obj is None:
            prop_obj = make_proxy(slot_id, (0.20, 0.15, 0.01),
                                  (px, py, prop_z))
        hero_props.append({
            "id": slot_id,
            "asset_id": default_asset,
            "default_asset": default_asset,
            "surface": "TABLE_01.surface",
            "category": category,
            "required": False,
            "default_location": [dx, dy]
        })

    # 6. Cameras
    cameras = []

    EYE_Z_A = a_data["eye"].z
    EYE_Z_B = b_data["eye"].z
    EYE_Z_AVG = (EYE_Z_A + EYE_Z_B) / 2

    eye_a = (a_data["eye"].x, a_data["eye"].y, EYE_Z_A)
    eye_b = (b_data["eye"].x, b_data["eye"].y, EYE_Z_B)

    # Master — wide off-axis, captures both characters with the table
    # and recording device between them. Camera at table-side eye level.
    add_master_smart(a_data, b_data, offset_x=2.2, offset_y=-2.0, z=EYE_Z_AVG + 0.10, target_x=0, target_y=0, target_z=EYE_Z_AVG - 0.10, name="CAM_master",
               lens_mm=35.0,
               cameras_out=cameras)

    # 2-shot from side — both in profile, classic documentary "two-up"
    # framing. Used for editorial cuts that are agnostic to who speaks.
    add_two_shot_smart(a_data, b_data, offset_x=-2.5, offset_y=0, z=EYE_Z_AVG, target_x=0.5, target_y=0, target_z=EYE_Z_AVG, name="CAM_2shot_profile",
                 lens_mm=85.0,
                 cameras_out=cameras)

    # MCU pair — frontal individual coverage at ~1.5m, 50mm.
    add_mcu_pair_smart(a_data, b_data,
                      distance_m=1.5, dirty_lateral=0.25,
                      lens_mm=50.0, cameras_out=cameras)

    # CU pair — clean, eyes-locked. ~1.0m, 85mm.
    add_cu_pair_smart(a_data, b_data,
                     distance_m=1.0, lens_mm=85.0,
                     cameras_out=cameras)

    # OTS pair — eyeline-based; lens auto-selects from separation.
    # SHOULDER_DROP automatic from posture.
    add_ots_pair_smart(a_data, b_data, cameras_out=cameras)

    # Direct-to-camera framing for A — the "talking head" testimonial
    # moment when A speaks past the interviewer to the audience.
    # Camera at B's seat position, B hidden. Lens 50mm at ~1.1m.
    cam_dtc = make_camera(
        "CAM_direct_to_camera_a",
        location=(0, -ACTOR_DISTANCE_Y, EYE_Z_A),
        target=eye_a,
        lens_mm=50.0, shot_type="MCU",
        use_for=["monologue", "testimony", "internal_moment"],
        hide=["ACTOR_B:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_dtc.name, "type": "MCU",
                    "use_for": ["monologue", "testimony", "internal_moment"],
                    "hide": ["ACTOR_B:render+shadow"], "clean": True,
                    "lens_mm": cam_dtc.data.lens})

    # INSERT — one camera per hero prop slot, each aimed at the specific prop.
    for idx, (dx, dy) in enumerate(_PROP_OFFSETS, start=1):
        add_insert_smart(a_data, b_data,
                   offset_x=dx, offset_y=dy, z=prop_z + 0.45,
                   target_x=dx, target_y=dy, target_z=prop_z,
                   name=f"CAM_insert_hero_{idx}",
                   lens_mm=65.0,
                   cameras_out=cameras)


    set_skip_environment(False)
    # Clean up the environment flag

    return {
        "archetype_id": META["archetype_id"],
        "version":      META["version"],
        "description":  META["description"],
        "room":         {"size_m": META["room_size_m"]},
        "slots": {
            "actors":      actors,
            "hero_props":  hero_props,
            "fixed_props": fixed,
        },
        "cameras":  cameras,
        "lighting": lighting,
        "blocking_pattern": BLOCKING_PATTERN,
        "posture_variants": {
            "ACTOR_A": a_variants,
            "ACTOR_B": b_variants,
        }
    }
