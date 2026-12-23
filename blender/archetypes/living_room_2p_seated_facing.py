"""
archetypes/living_room_2p_seated_facing.py
==========================================

Two characters seated on opposing furniture (sofa + armchair) facing each
other across a coffee table. Domestic conversation pattern: marriage
discussions, parent-child confrontations, breakup conversations, grief.
The home setting implies safety even when conversation is hard.

Layout (top-down, +Y north):
                ┌─────────────────┐
                │     Wall_N      │
                │                 │
                │      SOFA       │
                │     ACTOR_A     │
                │   (couch_C)     │
                │                 │
                │   COFFEE_TABLE  │   <- center
                │                 │
                │     ARMCHAIR    │
                │     ACTOR_B     │
                │                 │
                │     Wall_S      │
                └─────────────────┘
"""

import math

from archetype_helpers import (
    append_asset, make_proxy, build_room_shell,
    apply_lighting_preset, snap_world,
    seat_actor,
    set_skip_environment, is_environment_skipped,
)
from archetypes._camera_kit import (
    add_master_smart, add_two_shot_smart, add_master, add_two_shot, add_mcu_pair, add_cu_pair,
    add_ots_pair, add_insert_smart, add_insert,
    add_cu_pair_smart, add_mcu_pair_smart, add_ots_pair_smart,
)


META = {
    "archetype_id": "living_room_2p_seated_facing",
    "version":      "1.0.0",
    "description":  "Two characters seated on opposing furniture "
                    "(sofa + armchair) facing each other across a coffee "
                    "table in a living room. Domestic, often serious. "
                    "Suited for: marriage discussions, parent-child "
                    "confrontations, breakup, bad news from a friend, grief.",
    "num_actors":   2,
    "lighting_preset": "warm_practical",
    "room_size_m":  [7.0, 8.0, 2.8],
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
            "zone_tags": ["single_seated", "two_shot_seated", "in_seating_area", "face_to_face_OTS_2P"],
            "face_target": "ACTOR_B",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "in_seating_area", "face_to_face_OTS_2P"],
            "face_target": "ACTOR_A",
        },
    ],
    "hero_prop_surfaces": ["table_surface"],
}

# Lower than dining: cushion seat at 0.45m, eye-level approx 1.15m
SOFA_Y           =  1.10
ARMCHAIR_Y       = -1.10
COFFEE_TABLE_Z   =  0.40
EYE_HEIGHT       =  1.15
HERO_PROP_Z      = COFFEE_TABLE_Z + 0.005


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Room — warmer domestic palette
    build_room_shell(rw, rd, rh,
                     floor_color=(0.45, 0.32, 0.22, 1.0),  # wood floor
                     wall_color=(0.85, 0.78, 0.68, 1.0),   # warm cream
                     ceiling_color=(0.95, 0.93, 0.88, 1.0))

    # 2. Lighting
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 3. Fixed props
    fixed = []

    # Sofa on north side, facing south
    sofa = append_asset(props_lib, "sofa_3seat", "SOFA_01",
                        (0, SOFA_Y + 0.40, 0), yaw_deg=180)
    if sofa is None:
        sofa = make_proxy("SOFA_01", (2.2, 0.95, 0.85),
                          (0, SOFA_Y + 0.40, 0.425))
    fixed.append({"id": "SOFA_01", "asset_id": "sofa_3seat",
                  "location": [0, SOFA_Y + 0.40, 0], "yaw_deg": 180})

    # Armchair on south side, facing north
    armchair = append_asset(props_lib, "armchair", "ARMCHAIR_01",
                            (0, ARMCHAIR_Y - 0.30, 0), yaw_deg=0)
    if armchair is None:
        armchair = make_proxy("ARMCHAIR_01", (0.95, 0.95, 0.90),
                              (0, ARMCHAIR_Y - 0.30, 0.45))
    fixed.append({"id": "ARMCHAIR_01", "asset_id": "armchair",
                  "location": [0, ARMCHAIR_Y - 0.30, 0], "yaw_deg": 0})

    # Coffee table between them
    coffee = append_asset(props_lib, "coffee_table", "COFFEE_TABLE",
                          (0, 0, 0))
    if coffee is None:
        coffee = make_proxy("COFFEE_TABLE", (1.1, 0.55, COFFEE_TABLE_Z),
                            (0, 0, COFFEE_TABLE_Z/2))
    fixed.append({"id": "COFFEE_TABLE", "asset_id": "coffee_table",
                  "location": [0, 0, 0]})

    # Floor lamp behind sofa for warm practical
    lamp = append_asset(props_lib, "floor_lamp", "FLOOR_LAMP",
                        (-1.6, SOFA_Y + 0.80, 0))
    if lamp is not None:
        fixed.append({"id": "FLOOR_LAMP", "asset_id": "floor_lamp",
                      "location": [-1.6, SOFA_Y + 0.80, 0]})

    # Framed photo on north wall — anchors the geometry visually
    photo = append_asset(props_lib, "framed_photo", "WALL_PHOTO",
                         (0, rd/2 - 0.05, 1.7), yaw_deg=180)
    if photo is not None:
        fixed.append({"id": "WALL_PHOTO", "asset_id": "framed_photo",
                      "location": [0, rd/2 - 0.05, 1.7], "yaw_deg": 180})

    # 4. Actors — character_seated. seat_actor lifts each onto its
    # furniture's seat snap AND faces the other actor.
    actors = []
    actor_a = append_asset(props_lib, "character_seated", "ACTOR_A",
                           (0, SOFA_Y, 0))
    actor_b = append_asset(props_lib, "character_seated", "ACTOR_B",
                           (0, ARMCHAIR_Y, 0))
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.5), (0, SOFA_Y, 0.75))
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.5), (0, ARMCHAIR_Y, 0.75))

    a_data = seat_actor(actor_a, sofa, face_target=actor_b, posture="seated")
    b_data = seat_actor(actor_b, armchair, face_target=actor_a, posture="seated")

    actors.append({"id": "ACTOR_A", "asset_id": "character_seated",
                   "default_position": "north_sofa",
                   "required": True, "posture": "seated"})
    actors.append({"id": "ACTOR_B", "asset_id": "character_seated",
                   "default_position": "south_armchair",
                   "required": True, "posture": "seated"})

    # 5. Hero prop — book on coffee table (or photo album, document)
    hero_props = []

    # Determine table surface Z
    prop_z = HERO_PROP_Z
    if zone_assignments:
        import bpy as _bpy
        best_dist = float('inf')
        best_snap = None
        for obj in _bpy.data.objects:
            sn = obj.get("snap_name", "")
            if (sn.startswith("table_") or sn.startswith("coffee_table_") or sn.startswith("desk_")) and sn.endswith("_C"):
                wt = obj.matrix_world.translation
                dist = ((wt.x - 0.0)**2 + (wt.y - 0.0)**2) ** 0.5
                if dist < best_dist:
                    best_dist = dist
                    best_snap = obj
        if best_snap is not None:
            snap_base = best_snap.name.rsplit("_C", 1)[0]
            snap_base = snap_base.replace("__snap_", "__")
            top_name = snap_base + "_top"
            top_obj = _bpy.data.objects.get(top_name)
            if top_obj is not None and top_obj.type == 'MESH':
                surface_z = top_obj.matrix_world.translation.z + top_obj.dimensions.z / 2
                prop_z = surface_z + 0.005
                print(f"  📏 Coffee table surface at z={surface_z:.3f}, placing props at z={prop_z:.3f}")
            else:
                prop_z = best_snap.matrix_world.translation.z + 0.01

    _PROP_OFFSETS = [
        (0.0,   -0.10),   # HERO_PROP_1
        (-0.35,  0.10),   # HERO_PROP_2
    ]
    _PROP_DEFAULTS = [
        ("book",       "flat_object"),
        ("coffee_mug", "vessel"),
    ]

    for idx, ((dx, dy), (default_asset, category)) in enumerate(
            zip(_PROP_OFFSETS, _PROP_DEFAULTS), start=1):
        slot_id = f"HERO_PROP_{idx}"
        hero = append_asset(props_lib, default_asset, slot_id,
                            (dx, dy, prop_z))
        if hero is None:
            if category == "flat_object":
                hero = make_proxy(slot_id, (0.20, 0.28, 0.04),
                                  (dx, dy, prop_z + 0.02))
            else:
                hero = make_proxy(slot_id, (0.07, 0.07, 0.18),
                                  (dx, dy, prop_z + 0.09))
        hero_props.append({"id": slot_id,
                           "asset_id": default_asset,
                           "default_asset": default_asset,
                           "surface": "COFFEE_TABLE.surface",
                           "category": category,
                           "required": False})

    # 6. Cameras
    cameras = []

    # Master — wide off-axis from corner
    add_master_smart(a_data, b_data, offset_x=3.0, offset_y=-3.0, z=1.9, target_x=0, target_y=0, target_z=1.0, name="CAM_master",
               lens_mm=28.0,
               cameras_out=cameras)

    # Two-shot — from the side, both in profile/three-quarter
    add_two_shot_smart(a_data, b_data, offset_x=2.5, offset_y=0, z=EYE_HEIGHT, target_x=0, target_y=0, target_z=EYE_HEIGHT - 0.10, name="CAM_2shot",
                 lens_mm=35.0,
                 cameras_out=cameras)

    # MCU pair — across the coffee table
    add_mcu_pair_smart(a_data, b_data,
                      distance_m=1.7, dirty_lateral=0.35,
                      lens_mm=50.0, cameras_out=cameras)

    # CU pair — domestic emotional beats. Uses queried eyes (from data dict).
    add_cu_pair_smart(a_data, b_data,
                     distance_m=1.0, lens_mm=85.0,
                     cameras_out=cameras)

    # OTS pair — eyeline-based. SHOULDER_DROP automatic from "seated"
    # posture (0.05). Lens auto-selects from actor separation.
    add_ots_pair_smart(a_data, b_data, cameras_out=cameras)

    # INSERT — hero prop on coffee table
    add_insert_smart(a_data, b_data, offset_x=0.0, offset_y=-0.10, z=prop_z + 0.45, target_x=0.0, target_y=-0.10, target_z=prop_z, name="CAM_insert_hero_1",
               lens_mm=85.0,
               cameras_out=cameras)
    add_insert_smart(a_data, b_data, offset_x=-0.35, offset_y=0.10, z=prop_z + 0.45, target_x=-0.35, target_y=0.10, target_z=prop_z, name="CAM_insert_hero_2",
               lens_mm=85.0,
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
    }
