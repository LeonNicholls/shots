"""
archetypes/restaurant_2p_table.py
=================================

Two characters seated across a restaurant table. Hero prop on table
surface (envelope, document, ring box). Strong tradition for confrontation,
reveal, breakup, marriage proposal, recruitment scenes.

Layout (top-down, +Y north):
                   ┌─────────────┐
                   │   Wall_N    │
                   │             │
            ACTOR_A (north chair)│
              ▲    │             │
              │    │  TABLE      │   <- center of room
              ▼    │             │
            ACTOR_B (south chair)│
                   │   Wall_S    │
                   └─────────────┘
"""

import math
from mathutils import Vector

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
    "archetype_id": "restaurant_2p_table",
    "version":      "2.0.0",
    "description":  "Two characters seated across a small dining table in "
                    "an upscale restaurant. Hero prop on table surface. "
                    "Suitable for confrontation, reveal, intimate dialogue, "
                    "breakup, marriage proposal.",
    "num_actors":   2,
    "lighting_preset": "warm_practical",
    "room_size_m":  [8.0, 8.0, 3.0],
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
            "zone_tags": ["single_seated", "two_shot_seated", "dining_conversation", "face_to_face_OTS_2P"],
            "face_target": "ACTOR_B",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "dining_conversation", "face_to_face_OTS_2P"],
            "face_target": "ACTOR_A",
        },
    ],
    "hero_prop_surfaces": ["table_surface"],
}

# --- Geometry constants (meters) ---
TABLE_HEIGHT     = 0.75   # square_table top surface
ACTOR_DISTANCE_Y = 0.75   # distance from table center to seated actor
EYE_HEIGHT       = 1.38   # seated-at-table eye height (from floor)
HERO_PROP_Z      = TABLE_HEIGHT + 0.01


def build(props_lib: str, zone_assignments: dict = None) -> dict:
    """Build the seed scene. Returns a template.json-shaped dict."""

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Room shell — warm-tone palette appropriate to upscale dining
    build_room_shell(rw, rd, rh,
                     floor_color=(0.32, 0.22, 0.18, 1.0),   # dark wood
                     wall_color=(0.55, 0.42, 0.35, 1.0),    # warm taupe
                     ceiling_color=(0.20, 0.18, 0.16, 1.0)) # dark to disappear

    # 2. Lighting — skip when standing set provides its own
    if not is_environment_skipped():
        lighting = apply_lighting_preset(META["lighting_preset"])
    else:
        lighting = {"preset": META["lighting_preset"],
                    "key_kelvin": 2200, "fill_kelvin": 2800,
                    "palette": "warm_amber"}

    # 3. Fixed props — only in standalone mode (standing set provides furniture)
    fixed = []
    table = None
    chair_a = None
    chair_b = None

    if not is_environment_skipped():
        table = append_asset(props_lib, "square_table", "TABLE_01", (0, 0, 0))
        if table is None:
            table = make_proxy("TABLE_01", (1.0, 1.0, TABLE_HEIGHT),
                               (0, 0, TABLE_HEIGHT/2))
        fixed.append({"id": "TABLE_01", "asset_id": "square_table",
                      "location": [0, 0, 0]})

        # Two dining chairs facing each other across the table
        chair_a = append_asset(props_lib, "dining_chair", "CHAIR_A",
                               (0,  ACTOR_DISTANCE_Y, 0), yaw_deg=180)
        chair_b = append_asset(props_lib, "dining_chair", "CHAIR_B",
                               (0, -ACTOR_DISTANCE_Y, 0), yaw_deg=0)
        fixed.append({"id": "CHAIR_A", "asset_id": "dining_chair",
                      "location": [0,  ACTOR_DISTANCE_Y, 0], "yaw_deg": 180})
        fixed.append({"id": "CHAIR_B", "asset_id": "dining_chair",
                      "location": [0, -ACTOR_DISTANCE_Y, 0], "yaw_deg": 0})



    # 4. Actors
    actors = []
    actor_a = append_asset(props_lib, "character_seated_at_table", "ACTOR_A",
                           (0,  ACTOR_DISTANCE_Y, 0))
    actor_b = append_asset(props_lib, "character_seated_at_table", "ACTOR_B",
                           (0, -ACTOR_DISTANCE_Y, 0))
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.5),
                             (0, ACTOR_DISTANCE_Y, 0.75))
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.5),
                             (0, -ACTOR_DISTANCE_Y, 0.75))

    # Place actors at standing set zone positions when available,
    # otherwise seat them on the archetype's own chairs
    if zone_assignments and "ACTOR_A" in zone_assignments:
        # Seat both actors at their zones WITHOUT facing first, so both
        # reach their final positions before computing yaw. This avoids
        # the bug where actor_a faces actor_b's pre-move spawn position.
        seat_actor(actor_a, zone_assignments["ACTOR_A"],
                   face_target=None, posture="seated_at_table")
        seat_actor(actor_b, zone_assignments["ACTOR_B"],
                   face_target=None, posture="seated_at_table")
        # Now both actors are at their final positions — re-face them.
        a_data = seat_actor(actor_a, zone_assignments["ACTOR_A"],
                            face_target=actor_b, posture="seated_at_table")
        b_data = seat_actor(actor_b, zone_assignments["ACTOR_B"],
                            face_target=actor_a, posture="seated_at_table")
    else:
        a_data = seat_actor(actor_a, chair_a, face_target=actor_b,
                            posture="seated_at_table")
        b_data = seat_actor(actor_b, chair_b, face_target=actor_a,
                            posture="seated_at_table")

    actors.append({"id": "ACTOR_A", "asset_id": "character_seated_at_table",
                   "default_position": "north", "required": True,
                   "posture": "seated_at_table"})
    actors.append({"id": "ACTOR_B", "asset_id": "character_seated_at_table",
                   "default_position": "south", "required": True,
                   "posture": "seated_at_table"})

    # 5. Hero props — up to 3 distinct prop slots on table surface.
    # When using zone assignments, actors are at zone positions (not origin).
    # Place props relative to the midpoint between the two actors
    # (which is the table center).
    hero_props = []
    mid_x = (actor_a.location.x + actor_b.location.x) / 2
    mid_y = (actor_a.location.y + actor_b.location.y) / 2

    # Determine the table surface Z. In set-aware mode, query the standing
    # set's actual table geometry instead of using the archetype's hardcoded
    # TABLE_HEIGHT (which may differ from the set's table thickness).
    prop_z = HERO_PROP_Z
    if zone_assignments:
        import bpy as _bpy
        best_dist = float('inf')
        best_snap = None
        for obj in _bpy.data.objects:
            sn = obj.get("snap_name", "")
            if sn.startswith("table_") and sn.endswith("_C"):
                wt = obj.matrix_world.translation
                dist = ((wt.x - mid_x)**2 + (wt.y - mid_y)**2) ** 0.5
                if dist < best_dist:
                    best_dist = dist
                    best_snap = obj
        if best_snap is not None:
            # Find the table top mesh sibling to get its actual surface Z.
            # Snap empties are named e.g. "restaurant_main__snap_table_1_2_C"
            # while table tops are "restaurant_main__table_1_2_top".
            # Strip the "snap_" segment from the snap name to get the base.
            snap_base = best_snap.name.rsplit("_C", 1)[0]
            snap_base = snap_base.replace("__snap_", "__")
            top_name = snap_base + "_top"
            top_obj = _bpy.data.objects.get(top_name)
            if top_obj is not None and top_obj.type == 'MESH':
                # Surface = center Z + half thickness
                surface_z = top_obj.matrix_world.translation.z + top_obj.dimensions.z / 2
                prop_z = surface_z + 0.01
                print(f"  📏 Table surface at z={surface_z:.3f}, placing props at z={prop_z:.3f}")
            else:
                # Fall back to snap point Z + small clearance
                prop_z = best_snap.matrix_world.translation.z + 0.02

    # Each slot has a distinct (dx, dy) offset from the table center so
    # multiple props don't overlap.  Offsets are small enough to stay
    # within a 0.9 m × 0.9 m table top.
    _PROP_OFFSETS = [
        (0.0,   0.25),   # HERO_PROP_1 — centered on plate in front of Actor A (North)
        (0.0,  -0.25),   # HERO_PROP_2 — centered on plate in front of Actor B (South)
        (-0.22, 0.15),   # HERO_PROP_3 — left-side of Actor A (North-West)
        (0.22, -0.15),   # HERO_PROP_4 — right-side of Actor B (South-East)
        (0.20,  0.0),    # HERO_PROP_5 — far right, neutral
    ]
    _PROP_DEFAULTS = [
        ("dessert_plate",   "plated_food"),
        ("dessert_plate",   "plated_food"),
        ("letter_envelope", "flat_paper_object"),
        ("letter_envelope", "flat_paper_object"),
        ("letter_envelope", "flat_paper_object"),
    ]

    for idx, ((dx, dy), (default_asset, category)) in enumerate(
            zip(_PROP_OFFSETS, _PROP_DEFAULTS), start=1):
        slot_id = f"HERO_PROP_{idx}"
        px = mid_x + dx
        py = mid_y + dy
        prop_obj = append_asset(props_lib, default_asset, slot_id,
                                (px, py, prop_z))
        if prop_obj is None:
            prop_obj = make_proxy(slot_id, (0.16, 0.10, 0.005),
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

    # Master — high wide from off-axis corner
    add_master_smart(a_data, b_data, offset_x=3.2, offset_y=-3.2, z=2.0, target_x=0, target_y=0, target_z=1.1, name="CAM_master",
               lens_mm=24.0,
               cameras_out=cameras)

    # Two-shot — from one side, both faces visible at three-quarter
    add_two_shot_smart(a_data, b_data, offset_x=2.6, offset_y=0, z=EYE_HEIGHT + 0.05, target_x=0, target_y=0, target_z=EYE_HEIGHT - 0.05, name="CAM_2shot",
                 lens_mm=35.0,
                 cameras_out=cameras)

    # MCU pair — slight 3/4 angle (dirty) + clean.
    add_mcu_pair_smart(a_data, b_data,
                      distance_m=1.8, dirty_lateral=0.30,
                      lens_mm=50.0,
                      cameras_out=cameras)

    # CU pair — tight on each face.
    add_cu_pair_smart(a_data, b_data,
                     distance_m=1.0, lens_mm=85.0,
                     cameras_out=cameras)

    # OTS pair — eyeline-based; lens auto-selects from actor separation.
    # SHOULDER_DROP automatic from posture ("seated_at_table" → 0.05).
    add_ots_pair_smart(a_data, b_data,
                      cameras_out=cameras)

    # INSERT — one camera per hero prop slot, each aimed at the specific prop.
    # The ArchetypeMatcher LLM selects the correct CAM_insert_hero_N based on
    # which prop the shot's visual_details focuses on.
    for idx, (dx, dy) in enumerate(_PROP_OFFSETS, start=1):
        add_insert_smart(a_data, b_data,
                   offset_x=dx, offset_y=dy, z=prop_z + 0.45,
                   target_x=dx, target_y=dy, target_z=prop_z,
                   name=f"CAM_insert_hero_{idx}",
                   lens_mm=65.0,
                   cameras_out=cameras)

    # 7. Return template.json metadata

    set_skip_environment(False)
    # Clean up the environment flag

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
