"""
archetypes/office_desk_2p.py
============================

One character (authority) seated behind a desk; one character (visitor)
seated across. Power-asymmetric geometry — distinct from
`restaurant_2p_table` because the desk is a divider with directional
ownership. Suited for interrogation, performance review, hiring/firing,
investigation.

Layout (top-down, +Y north):
                ┌─────────────────┐
                │ Wall_N (window) │
                │                 │
        AUTHORITY (north of desk) │  filing_cabinet
            ▲   │                 │
            │   │  DESK           │   <- center of room
            │   │                 │
        VISITOR (south of desk)   │
                │                 │
                │ Wall_S (door)   │
                └─────────────────┘
"""

import bpy
import math
from mathutils import Vector

from archetype_helpers import (
    append_asset, make_proxy, build_room_shell,
    apply_lighting_preset, snap_world, place_seated_on_furniture,
    seat_actor, stand_actor,
    set_skip_environment, is_environment_skipped,
    register_posture_variants,
)
from archetypes._camera_kit import (
    add_master_smart, add_two_shot_smart, add_master, add_two_shot, add_mcu_pair, add_cu_pair,
    add_ots_pair, add_insert_smart, add_insert,
    add_cu_pair_smart, add_mcu_pair_smart, add_ots_pair_smart,
)


META = {
    "archetype_id": "office_desk_2p",
    "version":      "2.0.0",
    "description":  "One character seated behind a desk (authority); "
                    "one across (visitor). Asymmetric power dynamic. "
                    "Suited for interrogation, performance review, "
                    "hiring/firing, investigation, professional consultation.",
    "num_actors":   2,
    "lighting_preset": "cool_office",
    "room_size_m":  [6.0, 7.0, 3.0],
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
            "zone_tags": ["single_seated", "two_shot_seated", "at_desk", "face_to_face_OTS_2P"],
            "face_target": "ACTOR_B",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "at_desk", "face_to_face_OTS_2P"],
            "face_target": "ACTOR_A",
        },
    ],
    "hero_prop_surfaces": ["desk_surface"],
}

# --- Geometry constants ---
DESK_SURFACE_Z   = 0.75
ACTOR_AUTHORITY_Y = -0.55   # behind desk (south side from desk's POV)
ACTOR_VISITOR_Y  =  0.65    # in front of desk (north side)
EYE_HEIGHT_AUTH  = 1.40     # slightly higher (authority chair is taller)
EYE_HEIGHT_VIS   = 1.32
HERO_PROP_Z      = DESK_SURFACE_Z + 0.005


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Room shell — institutional palette
    build_room_shell(rw, rd, rh,
                     floor_color=(0.32, 0.30, 0.28, 1.0),  # carpet
                     wall_color=(0.78, 0.76, 0.72, 1.0),   # neutral office
                     ceiling_color=(0.92, 0.92, 0.92, 1.0))

    # 2. Lighting
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 3. Fixed props
    fixed = []

    # Desk in the center; authority side is -Y, visitor side is +Y
    desk = append_asset(props_lib, "desk", "DESK_01", (0, 0, 0))
    if desk is None:
        desk = make_proxy("DESK_01", (1.6, 0.8, DESK_SURFACE_Z),
                          (0, 0, DESK_SURFACE_Z/2))
    fixed.append({"id": "DESK_01", "asset_id": "desk",
                  "location": [0, 0, 0]})

    # Office chair on authority side (slightly higher, back to wall)
    auth_chair = append_asset(props_lib, "office_chair", "CHAIR_AUTH",
                              (0, ACTOR_AUTHORITY_Y - 0.30, 0), yaw_deg=0)
    if auth_chair is None:
        auth_chair = make_proxy("CHAIR_AUTH", (0.5, 0.5, 1.1),
                                (0, ACTOR_AUTHORITY_Y - 0.30, 0.55))
    fixed.append({"id": "CHAIR_AUTH", "asset_id": "office_chair",
                  "location": [0, ACTOR_AUTHORITY_Y - 0.30, 0],
                  "yaw_deg": 0})

    # Visitor chair — plain dining_chair, lower than office_chair to
    # encode the subtle authority gradient
    vis_chair = append_asset(props_lib, "dining_chair", "CHAIR_VIS",
                             (0, ACTOR_VISITOR_Y + 0.15, 0), yaw_deg=180)
    if vis_chair is None:
        vis_chair = make_proxy("CHAIR_VIS", (0.45, 0.45, 0.95),
                               (0, ACTOR_VISITOR_Y + 0.15, 0.475))
    fixed.append({"id": "CHAIR_VIS", "asset_id": "dining_chair",
                  "location": [0, ACTOR_VISITOR_Y + 0.15, 0],
                  "yaw_deg": 180})

    # Authority-side desk dressing — lamp + computer monitor + papers
    # (these establish ownership of the desk without being hero props)
    lamp = append_asset(props_lib, "table_lamp", "DESK_LAMP",
                        (-0.55, -0.20, HERO_PROP_Z))
    if lamp is not None:
        fixed.append({"id": "DESK_LAMP", "asset_id": "table_lamp",
                      "location": [-0.55, -0.20, HERO_PROP_Z]})

    monitor = append_asset(props_lib, "computer_monitor", "MONITOR",
                           (0.40, -0.20, HERO_PROP_Z), yaw_deg=180)
    if monitor is not None:
        fixed.append({"id": "MONITOR", "asset_id": "computer_monitor",
                      "location": [0.40, -0.20, HERO_PROP_Z],
                      "yaw_deg": 180})

    # Filing cabinet behind authority for spatial weight. Drawers face
    # east (yaw=270) into the room, toward the characters; default yaw=0
    # would point drawers north into the wall.
    cabinet = append_asset(props_lib, "filing_cabinet", "CABINET",
                           (-1.8, -ACTOR_AUTHORITY_Y - 1.0, 0),
                           yaw_deg=270)
    if cabinet is not None:
        fixed.append({"id": "CABINET", "asset_id": "filing_cabinet",
                      "location": [-1.8, -ACTOR_AUTHORITY_Y - 1.0, 0],
                      "yaw_deg": 270})

    # 4. Actors — register posture variants and pose them
    actors = []

    a_variants = register_posture_variants(
        "ACTOR_A", props_lib,
        ["seated_at_table", "standing"],
        "seated_at_table",
        (0, ACTOR_AUTHORITY_Y - 0.10, 0),
        0.0
    )
    actor_a = bpy.data.objects.get("ACTOR_A")
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.5),
                             (0, ACTOR_AUTHORITY_Y - 0.10, 0.75))
    actor_a_standing = bpy.data.objects.get("ACTOR_A__standing")
    if actor_a_standing is None:
        actor_a_standing = make_proxy("ACTOR_A__standing", (0.5, 0.5, 1.8),
                                      (0, ACTOR_AUTHORITY_Y - 0.10, 0.9))
        actor_a_standing.hide_render = True
        actor_a_standing.hide_viewport = True

    b_variants = register_posture_variants(
        "ACTOR_B", props_lib,
        ["seated_at_table", "standing"],
        "seated_at_table",
        (0, ACTOR_VISITOR_Y + 0.05, 0),
        180.0
    )
    actor_b = bpy.data.objects.get("ACTOR_B")
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.5),
                             (0, ACTOR_VISITOR_Y + 0.05, 0.75))
    actor_b_standing = bpy.data.objects.get("ACTOR_B__standing")
    if actor_b_standing is None:
        actor_b_standing = make_proxy("ACTOR_B__standing", (0.5, 0.5, 1.8),
                                      (0, ACTOR_VISITOR_Y + 0.05, 0.9))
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
        a_data = seat_actor(actor_a, auth_chair, face_target=actor_b,
                            posture="seated_at_table")
        b_data = seat_actor(actor_b, vis_chair, face_target=actor_a,
                            posture="seated_at_table")
        stand_actor(actor_a_standing, location=(0, ACTOR_AUTHORITY_Y - 0.10, 0), face_target=actor_b_standing, posture="standing")
        stand_actor(actor_b_standing, location=(0, ACTOR_VISITOR_Y + 0.05, 0), face_target=actor_a_standing, posture="standing")

    actors.append({"id": "ACTOR_A", "asset_id": "character_seated_at_table",
                   "default_position": "behind_desk",
                   "role_hint": "authority", "required": True,
                   "posture": "seated_at_table"})
    actors.append({"id": "ACTOR_B", "asset_id": "character_seated_at_table",
                   "default_position": "across_desk",
                   "role_hint": "visitor", "required": True,
                   "posture": "seated_at_table"})

    # 5. Hero props — up to 4 distinct prop slots on desk surface.
    # Place props relative to the midpoint between the two actors
    # (which is the desk center).
    hero_props = []
    mid_x = (actor_a.location.x + actor_b.location.x) / 2
    mid_y = (actor_a.location.y + actor_b.location.y) / 2

    # Determine desk surface Z
    prop_z = HERO_PROP_Z
    if zone_assignments:
        import bpy as _bpy
        best_dist = float('inf')
        best_snap = None
        for obj in _bpy.data.objects:
            sn = obj.get("snap_name", "")
            if (sn.startswith("desk_") or sn.startswith("table_")) and sn.endswith("_C"):
                wt = obj.matrix_world.translation
                dist = ((wt.x - mid_x)**2 + (wt.y - mid_y)**2) ** 0.5
                if dist < best_dist:
                    best_dist = dist
                    best_snap = obj
        if best_snap is not None:
            # Find the desk top mesh sibling to get its actual surface Z
            snap_base = best_snap.name.rsplit("_C", 1)[0]
            snap_base = snap_base.replace("__snap_", "__")
            top_name = snap_base + "_top"
            top_obj = _bpy.data.objects.get(top_name)
            if top_obj is not None and top_obj.type == 'MESH':
                surface_z = top_obj.matrix_world.translation.z + top_obj.dimensions.z / 2
                prop_z = surface_z + 0.005
                print(f"  📏 Desk surface at z={surface_z:.3f}, placing props at z={prop_z:.3f}")
            else:
                prop_z = best_snap.matrix_world.translation.z + 0.01

    _PROP_OFFSETS = [
        (0.0,   0.25),   # HERO_PROP_1 — in front of visitor (Actor B)
        (-0.35, -0.15),   # HERO_PROP_2 — in front of authority (Actor A)
        (0.30,   0.20),   # HERO_PROP_3 — side of visitor
        (0.35,  -0.20),   # HERO_PROP_4 — side of authority
    ]
    _PROP_DEFAULTS = [
        ("document_stack", "flat_paper_object"),
        ("laptop",         "electronic_device"),
        ("coffee_cup",     "drinkware"),
        ("mug",            "drinkware"),
    ]

    for idx, ((dx, dy), (default_asset, category)) in enumerate(
            zip(_PROP_OFFSETS, _PROP_DEFAULTS), start=1):
        slot_id = f"HERO_PROP_{idx}"
        px = mid_x + dx
        py = mid_y + dy
        prop_obj = append_asset(props_lib, default_asset, slot_id,
                                (px, py, prop_z))
        if prop_obj is None:
            # small proxy dimensions
            prop_obj = make_proxy(slot_id, (0.20, 0.15, 0.01),
                                  (px, py, prop_z))
        hero_props.append({
            "id": slot_id,
            "asset_id": default_asset,
            "default_asset": default_asset,
            "surface": "DESK_01.surface",
            "category": category,
            "required": False,
            "default_location": [dx, dy]
        })

    # 6. Cameras
    cameras = []

    # Master — from the door side (south), high wide
    add_master_smart(a_data, b_data, offset_x=2.5, offset_y=2.5, z=2.1, target_x=0, target_y=-0.2, target_z=1.2, name="CAM_master",
               lens_mm=24.0,
               cameras_out=cameras)

    # Two-shot — from the side, looking across the desk axis
    # Slightly favoring authority (the desk owns the space)
    add_two_shot_smart(a_data, b_data, offset_x=2.4, offset_y=0.0, z=EYE_HEIGHT_AUTH, target_x=0, target_y=ACTOR_AUTHORITY_Y, target_z=EYE_HEIGHT_AUTH - 0.05, name="CAM_2shot_authority",
                 lens_mm=35.0,
                 cameras_out=cameras)

    # MCU pair — A is authority, B is visitor. Smart helpers use the
    # actor data dicts; auto-detect distance and lens.
    add_mcu_pair_smart(a_data, b_data,
                      distance_m=1.5, dirty_lateral=0.30,
                      lens_mm=50.0,
                      cameras_out=cameras)

    # CU pair — clean only.
    add_cu_pair_smart(a_data, b_data,
                     distance_m=1.0, lens_mm=85.0,
                     cameras_out=cameras)

    # OTS pair — eyeline-based; lens auto-selects from actor separation.
    # SHOULDER_DROP automatic from posture.
    add_ots_pair_smart(a_data, b_data, cameras_out=cameras)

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
