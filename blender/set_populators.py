"""
blender/set_populators.py
=========================

Centralized registry and population logic for generating dynamic background extras (mannequins)
across all public standing sets in the Shots project.

Populates seats dynamically with organic position shifts, scale variations, skin and clothing
material diversity, posture leans, and natural head turns, while ensuring shot-to-shot
continuity via index-keyed PRNG seeds.
"""

import bpy
import math
import random
from mathutils import Vector
from archetype_helpers import (
    apply_viewport_materials, apply_posture_lean, make_organic_head_turn, seat_actor
)

# Coordinates and details for passenger seats, diner booths, benches, stools, and office chairs
SET_CONFIGS = {
    "airplane_cabin": {
        "occupancy_rate": 0.50,
        "seats": [
            # West side window/middle/aisle for rows 1..5
            {"id": f"row{r}_seat{s}", "pos": (x, y, 0.46), "yaw": 0, "is_bench": False}
            for r, y in enumerate([-1.70, -0.85, 0.0, 0.85, 1.70], start=1)
            for s, x in enumerate([-1.50, -1.00, -0.50], start=1)
        ] + [
            # East side aisle/middle/window for rows 1..5
            {"id": f"row{r}_seat{s}", "pos": (x, y, 0.46), "yaw": 0, "is_bench": False}
            for r, y in enumerate([-1.70, -0.85, 0.0, 0.85, 1.70], start=1)
            for s, x in enumerate([0.50, 1.00, 1.50], start=4)
        ]
    },
    "subway_car": {
        "occupancy_rate": 0.45,
        "seats": [
            # West bench (facing East = 270)
            # South segment (4 seats)
            {"id": f"subway_W_S_{i}", "pos": (-1.075, y, 0.45), "yaw": 270, "is_bench": True, "bench_axis": "Y"}
            for i, y in enumerate([-4.10, -3.55, -3.00, -2.45])
        ] + [
            # Mid segment (3 seats)
            {"id": f"subway_W_mid_{i}", "pos": (-1.075, y, 0.45), "yaw": 270, "is_bench": True, "bench_axis": "Y"}
            for i, y in enumerate([-0.60, 0.0, 0.60])
        ] + [
            # North segment (4 seats)
            {"id": f"subway_W_N_{i}", "pos": (-1.075, y, 0.45), "yaw": 270, "is_bench": True, "bench_axis": "Y"}
            for i, y in enumerate([2.45, 3.00, 3.55, 4.10])
        ] + [
            # East bench (facing West = 90)
            # South segment (4 seats)
            {"id": f"subway_E_S_{i}", "pos": (1.075, y, 0.45), "yaw": 90, "is_bench": True, "bench_axis": "Y"}
            for i, y in enumerate([-4.10, -3.55, -3.00, -2.45])
        ] + [
            # Mid segment (3 seats)
            {"id": f"subway_E_mid_{i}", "pos": (1.075, y, 0.45), "yaw": 90, "is_bench": True, "bench_axis": "Y"}
            for i, y in enumerate([-0.60, 0.0, 0.60])
        ] + [
            # North segment (4 seats)
            {"id": f"subway_E_N_{i}", "pos": (1.075, y, 0.45), "yaw": 90, "is_bench": True, "bench_axis": "Y"}
            for i, y in enumerate([2.45, 3.00, 3.55, 4.10])
        ]
    },
    "diner": {
        "occupancy_rate": 0.40,
        "seats": [
            # Counter stools (4 stools)
            {"id": f"stool_{i}", "pos": (x, 1.30, 0.70), "yaw": 0, "is_bench": False}
            for i, x in enumerate([-1.5, -0.5, +0.5, +1.5], start=1)
        ] + [
            # Booth benches (4 booths)
            # South bench (facing North = 0)
            {"id": f"booth_{lbl}_S_{idx}", "pos": (x + offset, -3.46, 0.45), "yaw": 0, "is_bench": True, "bench_axis": "X"}
            for lbl, x in zip(['W2', 'W1', 'E1', 'E2'], [-3.0, -1.5, +1.5, +3.0])
            for idx, offset in enumerate([-0.28, +0.28])
        ] + [
            # North bench (facing South = 180)
            {"id": f"booth_{lbl}_N_{idx}", "pos": (x + offset, -2.39, 0.45), "yaw": 180, "is_bench": True, "bench_axis": "X"}
            for lbl, x in zip(['W2', 'W1', 'E1', 'E2'], [-3.0, -1.5, +1.5, +3.0])
            for idx, offset in enumerate([-0.28, +0.28])
        ] + [
            # Table W dining chairs
            {"id": "table_W_N", "pos": (-1.0, 0.0, 0.45), "yaw": 180, "is_bench": False},
            {"id": "table_W_S", "pos": (-1.0, -1.0, 0.45), "yaw": 0, "is_bench": False},
            {"id": "table_W_W", "pos": (-1.50, -0.50, 0.45), "yaw": 270, "is_bench": False},
            {"id": "table_W_E", "pos": (-0.50, -0.50, 0.45), "yaw": 90, "is_bench": False},
            # Table E dining chairs
            {"id": "table_E_N", "pos": (1.0, 0.0, 0.45), "yaw": 180, "is_bench": False},
            {"id": "table_E_S", "pos": (1.0, -1.0, 0.45), "yaw": 0, "is_bench": False},
            {"id": "table_E_W", "pos": (0.50, -0.50, 0.45), "yaw": 270, "is_bench": False},
            {"id": "table_E_E", "pos": (1.50, -0.50, 0.45), "yaw": 90, "is_bench": False},
        ]
    },
    "restaurant_main": {
        "occupancy_rate": 0.40,
        "seats": [
            # Bar stools (5 stools)
            {"id": f"stool_{i}", "pos": (2.50, y, 0.75), "yaw": 270, "is_bench": False}
            for i, y in enumerate([-2.0, -1.0, 0.0, 1.0, 2.0], start=1)
        ] + [
            # Dining tables (6 tables, 2 seats each)
            # Table at (-2.0, 0.0) across from protagonist table is always
            # occupied with a man+woman couple for visual richness.
            {"id": f"table_{r}_{c}_N", "pos": (x, y + 0.6, 0.45), "yaw": 180, "is_bench": False,
             **({"always_occupied": True, "preferred_sex": "male"} if (r == 0 and c == 1) else {})}
            for r, x in enumerate([-2.0, 0.5])
            for c, y in enumerate([-2.0, 0.0, 2.0])
        ] + [
            {"id": f"table_{r}_{c}_S", "pos": (x, y - 0.6, 0.45), "yaw": 0, "is_bench": False,
             **({"always_occupied": True, "preferred_sex": "female"} if (r == 0 and c == 1) else {})}
            for r, x in enumerate([-2.0, 0.5])
            for c, y in enumerate([-2.0, 0.0, 2.0])
        ]
    },
    "tavern": {
        "occupancy_rate": 0.40,
        "seats": [
            # Bar stools (4 stools)
            {"id": f"stool_{i}", "pos": (x, 0.50, 0.69), "yaw": 0, "is_bench": False}
            for i, x in enumerate([-1.5, -0.5, +0.5, +1.5], start=1)
        ] + [
            # Cafe Table W chairs
            {"id": "table_W_chair_W", "pos": (-2.275, -1.0, 0.45), "yaw": 270, "is_bench": False},
            {"id": "table_W_chair_E", "pos": (-0.725, -1.0, 0.45), "yaw": 90, "is_bench": False},
            # Cafe Table E chairs
            {"id": "table_E_chair_W", "pos": (0.725, -1.0, 0.45), "yaw": 270, "is_bench": False},
            {"id": "table_E_chair_E", "pos": (2.275, -1.0, 0.45), "yaw": 90, "is_bench": False},
        ]
    },
    "police_bullpen": {
        "occupancy_rate": 0.45,
        "seats": [
            # Detective desk partner chairs
            {"id": "desk_pair1_A", "pos": (-2.0, 0.625, 0.45), "yaw": 180, "is_bench": False},
            {"id": "desk_pair1_B", "pos": (-2.0, -1.625, 0.45), "yaw": 0, "is_bench": False},
            {"id": "desk_pair2_C", "pos": (2.5, 0.625, 0.45), "yaw": 180, "is_bench": False},
            {"id": "desk_pair2_D", "pos": (2.5, -1.625, 0.45), "yaw": 0, "is_bench": False},
            # Captain's desk chair
            {"id": "captain_chair", "pos": (2.75, 2.95, 0.45), "yaw": 180, "is_bench": False},
        ]
    },
    "briefing_room": {
        "occupancy_rate": 0.45,
        "seats": [
            # West side table chairs
            {"id": f"chair_W_{idx}", "pos": (-1.10, y, 0.45), "yaw": 90, "is_bench": False}
            for idx, y in enumerate([-2.0, -0.7, +0.7, +2.0])
        ] + [
            # East side table chairs
            {"id": f"chair_E_{idx}", "pos": (+1.10, y, 0.45), "yaw": 270, "is_bench": False}
            for idx, y in enumerate([-2.0, -0.7, +0.7, +2.0])
        ]
    },
    "hospital_er_waiting": {
        "occupancy_rate": 0.50,
        "seats": [
            # West row chairs
            {"id": f"waiting_W_{idx}", "pos": (-4.22, y, 0.45), "yaw": 270, "is_bench": True, "bench_axis": "Y"}
            for idx, y in enumerate([-2.50, -1.50, -0.50])
        ] + [
            # East row chairs
            {"id": f"waiting_E_{idx}", "pos": (4.22, y, 0.45), "yaw": 90, "is_bench": True, "bench_axis": "Y"}
            for idx, y in enumerate([-2.50, -1.50, -0.50])
        ]
    },
    "police_waiting_room": {
        "occupancy_rate": 0.50,
        "seats": [
            # West row chairs
            {"id": f"waiting_W_{idx}", "pos": (-2.40, y, 0.45), "yaw": 270, "is_bench": True, "bench_axis": "Y"}
            for idx, y in enumerate([-2.00, -1.25, -0.50])
        ] + [
            # East row chairs
            {"id": f"waiting_E_{idx}", "pos": (2.40, y, 0.45), "yaw": 90, "is_bench": True, "bench_axis": "Y"}
            for idx, y in enumerate([-2.00, -1.25, -0.50])
        ]
    }
}


def populate_background_extras(standing_set_id: str, lib, props_lib_path: str,
                                humans_dir: str = None) -> None:
    """Scans the active standing set configurations, filters against currently active
    actor locations to prevent collisions, and deterministically spawns humanoids with
    organic variation.

    When ``humans_dir`` is provided and contains a valid human_models.json registry,
    spawns realistic FBX human models instead of procedural mannequins. Falls back to
    the old lib.spawn("character_seated") path if FBX loading fails.
    """
    config = SET_CONFIGS.get(standing_set_id)
    if not config:
        print(f"  🎭 [set-populator] No background config registered for '{standing_set_id}'")
        return

    print(f"  🎭 [set-populator] Populating extras for '{standing_set_id}'...")

    # Try to load the FBX human model registry
    human_registry = None
    if humans_dir is None:
        import os
        humans_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "humans")
    try:
        from human_spawner import HumanModelRegistry
        human_registry = HumanModelRegistry(humans_dir)
        print(f"  🎭 [set-populator] Using FBX human models from {humans_dir}")
    except Exception as e:
        print(f"  🎭 [set-populator] FBX registry unavailable ({e}), falling back to mannequins")

    # Collect all active actor positions to avoid spawning on top of them
    active_actor_locations = []
    for obj in bpy.data.objects:
        # Check standard names or custom property hints
        if obj.name.startswith("ACTOR_") or obj.get("actor_role") is not None:
            active_actor_locations.append(obj.matrix_world.translation.copy())

    occupancy_rate = config["occupancy_rate"]
    seats = config["seats"]

    # Track which model IDs have been used to avoid duplicate characters
    # in the same scene. Passed to spawn_seated/spawn_standing so they
    # pick from unused models first.
    used_model_ids = set()

    spawned_count = 0
    for idx, seat in enumerate(seats):
        seat_id = seat["id"]
        pos_raw = seat["pos"]
        default_yaw = seat["yaw"]
        is_bench = seat["is_bench"]

        # Deterministic seed using the unique seat ID ensures perfect shot-to-shot consistency
        rng = random.Random(f"{standing_set_id}_{seat_id}")

        # Occupancy skip roll (bypass for seats marked as always_occupied)
        always_occupied = seat.get("always_occupied", False)
        if not always_occupied and rng.random() > occupancy_rate:
            continue

        seat_loc = Vector(pos_raw)

        # Apply organic spacing offsets along the bench axis if applicable
        if is_bench:
            bench_axis = seat.get("bench_axis", "Y")
            if bench_axis == "Y":
                offset_y = rng.uniform(-0.15, 0.15)
                seat_loc.y += offset_y
            else:
                offset_x = rng.uniform(-0.15, 0.15)
                seat_loc.x += offset_x
            # Small natural depth shift
            offset_depth = rng.uniform(-0.04, 0.04)
            if default_yaw in [90, 270]:
                seat_loc.x += offset_depth
            else:
                seat_loc.y += offset_depth

        # Collision avoidance: skip if too close to any main actor
        is_occupied = False
        for actor_loc in active_actor_locations:
            # 2D horizontal distance check
            dist = ((actor_loc.x - seat_loc.x) ** 2 + (actor_loc.y - seat_loc.y) ** 2) ** 0.5
            if dist < 0.42:
                is_occupied = True
                break

        if is_occupied:
            print(f"    [set-populator] Skipping seat '{seat_id}' (occupied by active actor)")
            continue

        extra_name = f"BG_EXTRA_{standing_set_id}_{seat_id}"
        preferred_sex = seat.get("preferred_sex")
        try:
            extra = None

            # --- FBX human model path ---
            if human_registry and human_registry.seated_models:
                extra = human_registry.spawn_seated(
                    instance_name=extra_name,
                    seat_location=seat_loc,
                    yaw_deg=default_yaw,
                    rng=rng,
                    used_model_ids=used_model_ids,
                    preferred_sex=preferred_sex,
                )

            # --- Fallback: procedural mannequin path ---
            if extra is None:
                extra = lib.spawn("character_seated", extra_name, (seat_loc.x, seat_loc.y, 0), yaw_deg=default_yaw)
                if extra:
                    bpy.context.view_layer.update()
                    seat_actor(extra, seat_loc, face_target=None, posture="seated")
                    extra.rotation_euler[2] = math.radians(default_yaw)
                    # Procedural mannequins need colorization
                    apply_viewport_materials(extra, rng)

            if extra:
                bpy.context.view_layer.update()

                # Record which model was used to prevent duplicates
                model_id = extra.get("spawned_model_id")
                if model_id:
                    used_model_ids.add(model_id)

                # Subtle scale variation — tight range keeps all extras adult-sized
                scale_val = rng.uniform(0.95, 1.05)
                extra.scale = (scale_val, scale_val, scale_val)

                # Relaxed posture leans
                apply_posture_lean(extra, rng, max_tilt_deg=2.0)

                # Natural head turns (look direction)
                make_organic_head_turn(extra, rng, min_yaw_deg=-20, max_yaw_deg=20)

                spawned_count += 1
        except Exception as e:
            print(f"    ⚠️ [set-populator] Error spawning background extra on '{seat_id}': {e}")

    print(f"  🎭 [set-populator] Successfully spawned {spawned_count} background extras.")


def populate_set_dressing(standing_set_id: str, set_root, props_lib_path: str, binding: dict) -> None:
    """Populates set-dressing assets dynamically in the standing set, using deterministic
    variation based on perturbation seed and script configuration.

    Generic for all standing sets — any set with an entry in dressing_catalog.json
    is eligible. Assets are sourced from the dressing library first, with a
    fallback to the main props library for assets that live there (e.g.
    steel_barrel, wooden_pallet, tire_stack used by the warehouse).
    """
    import os
    import json
    import random
    from mathutils import Vector

    # Force view layer update so snap matrices are correctly calculated
    bpy.context.view_layer.update()

    # 1. Resolve paths
    base_dir = os.path.dirname(os.path.abspath(__file__))
    catalog_path = os.path.join(base_dir, "dressing_catalog.json")
    if not os.path.exists(catalog_path):
        print(f"  ⚠️ [set-populator] Dressing catalog not found: {catalog_path}")
        return

    # Load catalog
    try:
        with open(catalog_path, 'r') as f:
            catalog = json.load(f)
    except Exception as e:
        print(f"  ⚠️ [set-populator] Failed to load catalog: {e}")
        return

    set_rules = catalog.get(standing_set_id)
    if not set_rules:
        # No dressing rules for this set — silently skip
        return

    print(f"  🛋️ [set-populator] Populating set dressing for '{standing_set_id}'...")

    dressing_lib_path = os.path.join(os.path.dirname(props_lib_path), "dressing_library.blend")

    # 2. Initialize asset libraries (dressing first, props as fallback)
    from asset_loader import AssetLibrary
    dressing_lib = None
    if os.path.exists(dressing_lib_path):
        dressing_manifest = dressing_lib_path.replace(".blend", ".manifest.json")
        try:
            dressing_lib = AssetLibrary(
                dressing_lib_path,
                manifest_path=dressing_manifest if os.path.exists(dressing_manifest) else None
            )
        except Exception as e:
            print(f"  ⚠️ [set-populator] Failed to load dressing library: {e}")

    # Props library fallback — for assets like steel_barrel, wooden_pallet,
    # tire_stack that live in the main props library, not the dressing library.
    props_lib = None
    if os.path.exists(props_lib_path):
        props_manifest = props_lib_path.replace(".blend", ".manifest.json")
        try:
            props_lib = AssetLibrary(
                props_lib_path,
                manifest_path=props_manifest if os.path.exists(props_manifest) else None
            )
        except Exception as e:
            print(f"  ⚠️ [set-populator] Failed to load props library fallback: {e}")

    if dressing_lib is None and props_lib is None:
        print(f"  ⚠️ [set-populator] No asset libraries available")
        return

    def spawn_asset(asset_id, instance_name, location, yaw_deg):
        """Try dressing library first, fall back to props library.

        AssetLibrary.spawn() returns a proxy fallback (empty mesh with
        is_proxy=True) when the asset_id isn't in its catalog. We must
        detect this and continue to the next library instead of treating
        the invisible proxy as a successful spawn.
        """
        for lib in (dressing_lib, props_lib):
            if lib is None:
                continue
            try:
                root = lib.spawn(asset_id, instance_name, location=location, yaw_deg=yaw_deg)
                if root is not None:
                    # Reject proxy fallbacks — they're empty meshes
                    if root.get("is_proxy"):
                        bpy.data.objects.remove(root, do_unlink=True)
                        continue
                    return root
            except Exception:
                continue
        return None

    # 3. Setup deterministic RNG using perturbation seed
    seed = binding.get("perturbation_seed", 0)
    rng = random.Random(f"dressing_{standing_set_id}_{seed}")

    # 4. Collect active actor locations to avoid collisions
    active_actor_locations = []
    for obj in bpy.data.objects:
        if obj.name.startswith("ACTOR_") or obj.get("actor_role") is not None:
            active_actor_locations.append(obj.matrix_world.translation.copy())

    # Helper to check collision (radius 0.45m)
    def has_collision(pos):
        for act_loc in active_actor_locations:
            dist = ((act_loc.x - pos[0])**2 + (act_loc.y - pos[1])**2)**0.5
            if dist < 0.45:
                return True
        return False

    # Spawned roots list to apply parent and texture overlays
    spawned_instances = []

    # 5. Snap point placements
    snaps_config = set_rules.get("snaps", {})
    for snap_id, snap_info in snaps_config.items():
        # Find snap Empty in set_root children
        snap_obj = None
        for child in set_root.children_recursive:
            if child.get("snap_name") == snap_id:
                snap_obj = child
                break
        
        if snap_obj is None:
            print(f"    [set-populator] Snap '{snap_id}' not found in set_root children")
            continue

        # Get world position
        snap_pos = snap_obj.matrix_world.translation.copy()
        offset = Vector(snap_info.get("offset", [0, 0, 0]))
        spawn_pos = snap_pos + offset
        print(f"      [debug] snap: {snap_id} | snap_pos: {list(snap_pos)} | spawn_pos: {list(spawn_pos)}")

        # Collision check
        if has_collision(spawn_pos):
            print(f"    [set-populator] Skipping snap '{snap_id}' (collision with active actor)")
            continue

        # Pick asset
        assets_list = snap_info.get("assets", [])
        if not assets_list:
            continue
        asset_id = rng.choice(assets_list)
        yaw = snap_info.get("yaw", 0)

        # Spawn
        instance_name = f"DRESSING_{standing_set_id}_{snap_id}"
        spawned_root = spawn_asset(asset_id, instance_name, location=spawn_pos, yaw_deg=yaw)
        if spawned_root:
            spawned_root.parent = set_root
            spawned_instances.append(spawned_root)
        else:
            print(f"    ⚠️ [set-populator] Failed to spawn '{asset_id}' on snap '{snap_id}'")

    # 6. Floor placements
    for item in set_rules.get("floor_placements", []):
        pos = item.get("position", [0, 0, 0])
        if has_collision(pos):
            print(f"    [set-populator] Skipping floor placement '{item['id']}' (collision)")
            continue

        assets_list = item.get("assets", [])
        if not assets_list:
            continue
        asset_id = rng.choice(assets_list)
        yaw = item.get("yaw", 0)

        instance_name = f"DRESSING_{standing_set_id}_{item['id']}"
        spawned_root = spawn_asset(asset_id, instance_name, location=pos, yaw_deg=yaw)
        if spawned_root:
            spawned_root.parent = set_root
            spawned_instances.append(spawned_root)
        else:
            print(f"    ⚠️ [set-populator] Failed to spawn '{asset_id}' on floor: {item['id']}")

    # 7. Ceiling placements
    for item in set_rules.get("ceiling_placements", []):
        pos = item.get("position", [0, 0, 0])
        # Ceiling items usually don't collide with standing actors, skip collision check for CCTV / signs
        assets_list = item.get("assets", [])
        if not assets_list:
            continue
        asset_id = rng.choice(assets_list)
        yaw = item.get("yaw", 0)

        instance_name = f"DRESSING_{standing_set_id}_{item['id']}"
        spawned_root = spawn_asset(asset_id, instance_name, location=pos, yaw_deg=yaw)
        if spawned_root:
            spawned_root.parent = set_root
            spawned_instances.append(spawned_root)
        else:
            print(f"    ⚠️ [set-populator] Failed to spawn '{asset_id}' on ceiling: {item['id']}")

    # 8. Outdoor placements
    for item in set_rules.get("outdoor_placements", []):
        pos = item.get("position", [0, 0, 0])
        assets_list = item.get("assets", [])
        if not assets_list:
            continue
        asset_id = rng.choice(assets_list)
        yaw = item.get("yaw", 0)

        instance_name = f"DRESSING_{standing_set_id}_{item['id']}"
        spawned_root = spawn_asset(asset_id, instance_name, location=pos, yaw_deg=yaw)
        if spawned_root:
            spawned_root.parent = set_root
            spawned_instances.append(spawned_root)
        else:
            print(f"    ⚠️ [set-populator] Failed to spawn '{asset_id}' outdoor: {item['id']}")

    # 9. Apply dynamic texture materials and custom colors
    from asset_materials import assign_image_material
    textures_dir = os.path.join(base_dir, "textures", "dressing")

    for root_inst in [set_root] + spawned_instances:
        # Check all child mesh objects recursive
        for obj in root_inst.children_recursive:
            if obj.type == 'MESH':
                wants_tex = obj.get("wants_texture")
                if wants_tex:
                    tex_id = obj.get("texture_id")
                    if tex_id:
                        tex_path = os.path.join(textures_dir, f"{tex_id}.jpg")
                        fallback = obj.get("fallback_color")
                        assign_image_material(obj, tex_path, fallback_color=fallback)
                elif obj.get("custom_color") is not None:
                    custom_color = obj.get("custom_color")
                    assign_image_material(obj, None, fallback_color=custom_color)

    print(f"  🛋️ [set-populator] Set dressing population complete. Spawned {len(spawned_instances)} objects.")
