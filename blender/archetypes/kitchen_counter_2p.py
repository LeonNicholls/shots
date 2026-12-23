"""
archetypes/kitchen_counter_2p.py
================================

Two characters standing on opposite sides of a kitchen island/counter,
one often working (chopping, washing) while the other talks. The
activity-while-talking dynamic is the dramatic engine — characters can
plausibly avoid sustained eye contact, useful for tense or evasive
conversation.

Layout (top-down, +Y north):
                ┌─────────────────┐
                │ Wall_N (cabinets)│
                │                 │
            WORKER (north side)   │  <- has cutting board / activity
              ▲   │               │
              │   │  KITCHEN      │   <- counter axis is east-west
              │   │  COUNTER      │
              ▼   │               │
            LISTENER (south side) │  <- clean surface, mug
                │                 │
                │ Wall_S          │
                └─────────────────┘
"""

import math

from archetype_helpers import (
    append_asset, make_proxy, build_room_shell,
    apply_lighting_preset, snap_world,
    stand_actor,
    set_skip_environment, is_environment_skipped,
)
from archetypes._camera_kit import (
    add_master_smart, add_two_shot_smart, add_master, add_two_shot, add_mcu_pair, add_cu_pair,
    add_ots_pair, add_insert_smart, add_insert,
    add_cu_pair_smart, add_mcu_pair_smart, add_ots_pair_smart,
)


META = {
    "archetype_id": "kitchen_counter_2p",
    "version":      "1.0.0",
    "description":  "Two characters standing on opposite sides of a "
                    "kitchen island/counter; one often working (chopping, "
                    "washing) while the other talks. Domestic-mundane, "
                    "loaded with subtext. Family conversations, marital "
                    "tension, heart-to-hearts disguised as casual chat.",
    "num_actors":   2,
    "lighting_preset": "cool_naturalistic",
    "room_size_m":  [7.0, 7.0, 2.7],
}




# Blocking pattern — describes actor arrangement independently of environment.
BLOCKING_PATTERN = {
    "pattern_id": "face_to_face_standing_2p",
    "num_actors": 2,
    "arrangement": "face_to_face",
    "zone_requirements": [
        {
            "slot_id": "ACTOR_A",
            "posture": "standing",
            "zone_tags": ["single_standing", "seated_at_bar", "at_counter"],
            "face_target": "",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "standing",
            "zone_tags": ["single_standing", "seated_at_bar", "at_counter"],
            "face_target": "",
        },
    ],
    "hero_prop_surfaces": [],
}

COUNTER_SURFACE_Z = 0.92
WORKER_Y          =  0.70  # north side of counter
LISTENER_Y        = -0.70  # south side of counter
EYE_HEIGHT        = 1.65   # standing
HERO_PROP_Z       = COUNTER_SURFACE_Z + 0.005


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Room — kitchen palette
    build_room_shell(rw, rd, rh,
                     floor_color=(0.65, 0.62, 0.58, 1.0),  # tile
                     wall_color=(0.88, 0.86, 0.82, 1.0),   # warm white
                     ceiling_color=(0.95, 0.95, 0.93, 1.0))

    # 2. Lighting — cool naturalistic with implied window
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 3. Fixed props
    fixed = []

    # Kitchen counter (island) — long axis east-west
    counter = append_asset(props_lib, "kitchen_counter", "COUNTER_01",
                           (0, 0, 0))
    if counter is None:
        counter = make_proxy("COUNTER_01", (2.0, 0.9, COUNTER_SURFACE_Z),
                             (0, 0, COUNTER_SURFACE_Z/2))
    fixed.append({"id": "COUNTER_01", "asset_id": "kitchen_counter",
                  "location": [0, 0, 0]})

    # Stove behind worker (north wall context, gives "kitchen" reading)
    stove = append_asset(props_lib, "stove", "STOVE_01",
                         (-1.5, rd/2 - 0.5, 0), yaw_deg=180)
    if stove is not None:
        fixed.append({"id": "STOVE_01", "asset_id": "stove",
                      "location": [-1.5, rd/2 - 0.5, 0], "yaw_deg": 180})

    # Sink in counter (or behind on cabinet line)
    sink = append_asset(props_lib, "sink_kitchen", "SINK_01",
                        (1.5, rd/2 - 0.5, 0), yaw_deg=180)
    if sink is not None:
        fixed.append({"id": "SINK_01", "asset_id": "sink_kitchen",
                      "location": [1.5, rd/2 - 0.5, 0], "yaw_deg": 180})

    # Refrigerator on east wall for further depth/context. Doors face
    # west (yaw=90) into the room — yaw=270 was facing east into the
    # wall, hiding the doors entirely.
    fridge = append_asset(props_lib, "refrigerator", "FRIDGE_01",
                          (rw/2 - 0.5, 1.5, 0), yaw_deg=90)
    if fridge is not None:
        fixed.append({"id": "FRIDGE_01", "asset_id": "refrigerator",
                      "location": [rw/2 - 0.5, 1.5, 0], "yaw_deg": 90})

    # Knife / activity prop is now dynamic HERO_PROP_1 on the counter surface

    # 4. Actors — both standing on opposite sides of counter.
    # stand_actor sets the position AND auto-faces the other actor.
    actors = []
    actor_a = append_asset(props_lib, "character_standing", "ACTOR_A",
                           (0, WORKER_Y, 0))
    actor_b = append_asset(props_lib, "character_standing", "ACTOR_B",
                           (0, LISTENER_Y, 0))
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.8), (0, WORKER_Y, 0.9))
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.8), (0, LISTENER_Y, 0.9))

    a_data = stand_actor(actor_a, location=(0, WORKER_Y, 0),
                          face_target=actor_b, posture="standing")
    b_data = stand_actor(actor_b, location=(0, LISTENER_Y, 0),
                          face_target=actor_a, posture="standing")

    actors.append({"id": "ACTOR_A", "asset_id": "character_standing",
                   "default_position": "north_counter",
                   "role_hint": "worker", "required": True,
                   "posture": "standing"})
    actors.append({"id": "ACTOR_B", "asset_id": "character_standing",
                   "default_position": "south_counter",
                   "role_hint": "listener", "required": True,
                   "posture": "standing"})

    # 5. Hero props — up to 4 distinct prop slots on counter surface.
    hero_props = []
    mid_x = (actor_a.location.x + actor_b.location.x) / 2
    mid_y = (actor_a.location.y + actor_b.location.y) / 2

    # Determine counter surface Z
    prop_z = HERO_PROP_Z
    if zone_assignments:
        import bpy as _bpy
        best_dist = float('inf')
        best_snap = None
        for obj in _bpy.data.objects:
            sn = obj.get("snap_name", "")
            if (sn.startswith("counter_") or sn.startswith("island_") or sn.startswith("table_") or sn.startswith("crate_")) and sn.endswith("_C"):
                wt = obj.matrix_world.translation
                dist = ((wt.x - mid_x)**2 + (wt.y - mid_y)**2) ** 0.5
                if dist < best_dist:
                    best_dist = dist
                    best_snap = obj
        if best_snap is not None:
            # Find the counter top mesh sibling to get its actual surface Z
            snap_base = best_snap.name.rsplit("_C", 1)[0]
            snap_base = snap_base.replace("__snap_", "__")
            top_name = snap_base + "_top"
            top_obj = _bpy.data.objects.get(top_name)
            if top_obj is not None and top_obj.type == 'MESH':
                surface_z = top_obj.matrix_world.translation.z + top_obj.dimensions.z / 2
                prop_z = surface_z + 0.005
                print(f"  📏 Counter surface at z={surface_z:.3f}, placing props at z={prop_z:.3f}")
            else:
                prop_z = best_snap.matrix_world.translation.z + 0.01

    _PROP_OFFSETS = [
        (-0.30,  0.20),   # HERO_PROP_1 — cutting board / activity (Actor A)
        (0.40,  -0.20),   # HERO_PROP_2 — coffee mug (Actor B)
        (0.0,    0.0),    # HERO_PROP_3 — serving bowl / dish (center)
        (-0.40, -0.15),   # HERO_PROP_4 — ingredient / accessory
    ]
    _PROP_DEFAULTS = [
        ("cutting_board",  "small_object"),
        ("coffee_mug",      "vessel"),
        ("dining_plate",    "vessel"),
        ("drinking_glass",  "vessel"),
    ]

    for idx, ((dx, dy), (default_asset, category)) in enumerate(
            zip(_PROP_OFFSETS, _PROP_DEFAULTS), start=1):
        slot_id = f"HERO_PROP_{idx}"
        px = mid_x + dx
        py = mid_y + dy
        prop_obj = append_asset(props_lib, default_asset, slot_id,
                                (px, py, prop_z))
        if prop_obj is None:
            dim = (0.35, 0.25, 0.02) if default_asset == "cutting_board" else (0.10, 0.10, 0.12)
            prop_obj = make_proxy(slot_id, dim, (px, py, prop_z))
        hero_props.append({
            "id": slot_id,
            "asset_id": default_asset,
            "default_asset": default_asset,
            "surface": "COUNTER_01.surface",
            "category": category,
            "required": False,
            "default_location": [dx, dy]
        })

    # 6. Cameras
    cameras = []

    # Master — high wide from off-axis corner
    add_master_smart(a_data, b_data, offset_x=2.8, offset_y=-2.8, z=2.4, target_x=0, target_y=0, target_z=1.4, name="CAM_master",
               lens_mm=28.0,
               cameras_out=cameras)

    # Two-shot down the counter axis — both characters in profile
    add_two_shot_smart(a_data, b_data, offset_x=rw/2 - 0.5, offset_y=0, z=EYE_HEIGHT, target_x=0, target_y=0, target_z=EYE_HEIGHT - 0.05, name="CAM_2shot_long",
                 lens_mm=35.0,
                 cameras_out=cameras)

    # MCU pair
    add_mcu_pair_smart(a_data, b_data,
                      distance_m=1.4, dirty_lateral=0.35,
                      lens_mm=50.0, cameras_out=cameras)

    # CU pair — uses queried eye Z (from data dict). Distance 1.1m
    # places the camera just past the off-axis actor (worker / listener
    # are ~1.0m apart across the counter), giving 85mm proper face fill.
    add_cu_pair_smart(a_data, b_data,
                     distance_m=1.1, lens_mm=85.0,
                     cameras_out=cameras)

    # OTS pair — eyeline-based; SHOULDER_DROP automatic from "standing"
    # posture (0.18); lens auto-selects from actor separation.
    add_ots_pair_smart(a_data, b_data, cameras_out=cameras)

    # INSERT — dynamic cameras for each hero prop slot
    for idx, (dx, dy) in enumerate(_PROP_OFFSETS, start=1):
        px = mid_x + dx
        py = mid_y + dy
        add_insert_smart(a_data, b_data,
                   offset_x=px, offset_y=py, z=prop_z + 0.45,
                   target_x=px, target_y=py, target_z=prop_z,
                   name=f"CAM_insert_hero_{idx}",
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
