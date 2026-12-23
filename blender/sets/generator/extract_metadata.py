import bpy
import json
import mathutils
import os
import sys

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR and _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

def main():
    # Update the view layer to ensure all matrices and coordinates are up to date
    bpy.context.view_layer.update()

    # Calculate bounding box dimensions of all mesh objects
    min_x = min_y = min_z = float('inf')
    max_x = max_y = max_z = float('-inf')

    mesh_objs = [obj for obj in bpy.data.objects if obj.type == 'MESH']
    for obj in mesh_objs:
        # Ignore extremely large backdrop/exterior ground planes for scene dimensions if they are marked as exterior
        if "ground" in obj.name.lower() or "exterior" in obj.name.lower() or obj.users_collection and any("exterior" in col.name.lower() for col in obj.users_collection):
            continue
            
        for vertex in obj.bound_box:
            world_vertex = obj.matrix_world @ mathutils.Vector(vertex)
            min_x = min(min_x, world_vertex.x)
            min_y = min(min_y, world_vertex.y)
            min_z = min(min_z, world_vertex.z)
            max_x = max(max_x, world_vertex.x)
            max_y = max(max_y, world_vertex.y)
            max_z = max(max_z, world_vertex.z)

    # Fallback if no meshes found or bounding box is empty
    if not mesh_objs or min_x == float('inf'):
        min_x, min_y, min_z = -5.0, -5.0, 0.0
        max_x, max_y, max_z = 5.0, 5.0, 3.0

    dimensions_m = [
        round(float(max_x - min_x), 2),
        round(float(max_y - min_y), 2),
        round(float(max_z - min_z), 2)
    ]

    # Find action zones and hero props (Empty objects in scene)
    action_zones = []
    hero_props = []
    
    # Helper to parse aliases property
    def parse_aliases(obj, default_name):
        aliases_raw = obj.get("aliases", "")
        alias_list = []
        if isinstance(aliases_raw, str) and aliases_raw.strip():
            alias_list = [a.strip() for a in aliases_raw.split(",") if a.strip()]
        elif hasattr(aliases_raw, '__iter__'):
            alias_list = [str(a).strip() for a in aliases_raw if str(a).strip()]
        
        # Ensure default_name is present
        if default_name and default_name not in alias_list:
            alias_list.insert(0, default_name)
        return alias_list if alias_list else [default_name]

    empties = [obj for obj in bpy.data.objects if obj.type == 'EMPTY']
    has_explicit_az = any(bool(o.get("is_action_zone")) for o in empties)
    for e in empties:
        is_az = bool(e.get("is_action_zone", False))
        is_hp = bool(e.get("is_hero_prop", False))
        snap_name = str(e.get("snap_name", "") or "")
        entity_kind = str(e.get("entity_kind", "") or "")

        # Facing deg parsing
        facing_deg = e.get("facing_deg", 0.0)
        if hasattr(facing_deg, 'to_list'):
            facing_deg = float(facing_deg[0])
        else:
            facing_deg = float(facing_deg)

        loc = [round(float(e.location.x), 3), round(float(e.location.y), 3), round(float(e.location.z), 3)]

        # Hero prop extraction
        if is_hp or (snap_name and not is_az and ("prop" in snap_name.lower() or "hero" in snap_name.lower())) or e.name.startswith("HERO_PROP_"):
            prop_name = snap_name if snap_name else e.name.lower()
            aliases = parse_aliases(e, prop_name)
            hp_entry = {
                "name": prop_name,
                "blender_name": e.name,
                "aliases": aliases,
                "facing_deg": facing_deg,
                "location": loc,
            }
            if e.get("prop_id"):
                hp_entry["prop_id"] = str(e.get("prop_id"))
            if e.get("is_movable_prop") is not None:
                hp_entry["is_movable_prop"] = bool(e.get("is_movable_prop"))
            hero_props.append(hp_entry)
            continue

        # Action zone extraction (exclude camera rigs, backdrop/mesh-parent anchors, and surface-only helpers)
        name_l = e.name.lower()
        snap_l = snap_name.lower()
        is_non_actor_anchor = (
            entity_kind == "internal_helper"
            or name_l.startswith("anchor_cam_")
            or name_l.startswith("anchor_target_")
            or name_l.startswith("anchor_surface_")
            or "backdrop_anchor" in name_l
            or (name_l.endswith("_anchor") and not is_az)
            or (bool(e.get("surface_tags")) and not is_az)
        )
        qualifies_as_zone = (
            is_az
            or name_l.endswith("_zone")
            or name_l.endswith("_spot")
            or snap_l.endswith("_zone")
            or snap_l.endswith("_spot")
            or (not has_explicit_az and (bool(snap_name) or "marker" in name_l))
        )
        if not is_non_actor_anchor and qualifies_as_zone:
            footprint_radius = float(e.get("footprint_radius", 0.5))

            tags_raw = e.get("archetype_tags", '["standing_actor"]')
            archetype_tags = []
            if isinstance(tags_raw, str):
                try:
                    archetype_tags = json.loads(tags_raw)
                except Exception:
                    archetype_tags = [tags_raw]
            elif hasattr(tags_raw, '__iter__'):
                archetype_tags = list(tags_raw)
            else:
                archetype_tags = [str(tags_raw)]

            zone_name = snap_name if snap_name else e.name
            if not zone_name.endswith("_zone") and not zone_name.endswith("_spot"):
                display_name = f"{zone_name}_zone"
            else:
                display_name = zone_name

            aliases = parse_aliases(e, zone_name)

            zone_entry = {
                "name": display_name,
                "blender_name": e.name,
                "aliases": aliases,
                "archetype_tags": archetype_tags,
                "facing_deg": facing_deg,
                "footprint_radius": footprint_radius,
                "location": loc,
            }
            if e.get("chair_object"):
                zone_entry["chair_object"] = str(e.get("chair_object"))
            if e.get("surface_object"):
                zone_entry["surface_object"] = str(e.get("surface_object"))
            if e.get("seat_pan_z") is not None:
                zone_entry["seat_pan_z"] = round(float(e.get("seat_pan_z")), 3)
            action_zones.append(zone_entry)

    # Also collect movable dynamic props from 08_Dynamic_Props or objects tagged is_movable_prop
    dynamic_props = []
    seen_dyn = set()
    for obj in bpy.data.objects:
        is_dyn = bool(obj.get("is_movable_prop", False)) or (
            obj.parent is None
            and obj.users_collection
            and any("08_dynamic_props" in col.name.lower() for col in obj.users_collection)
        )
        if not is_dyn or obj.name in seen_dyn:
            continue
        seen_dyn.add(obj.name)
        prop_id = str(obj.get("prop_id") or obj.name.removeprefix("Prop_"))
        dynamic_props.append({
            "prop_id": prop_id,
            "blender_name": obj.name,
            "location": [round(float(v), 3) for v in obj.matrix_world.translation],
            "default_hidden": bool(obj.get("default_hidden", False)),
        })

    # Get cameras with rich metadata
    camera_descriptors = []
    camera_names = []
    for obj in bpy.data.objects:
        if obj.type == 'CAMERA':
            camera_names.append(obj.name)
            cam_data = obj.data
            use_for_raw = obj.get("use_for", '[]')
            try:
                use_for = json.loads(use_for_raw) if isinstance(use_for_raw, str) else list(use_for_raw)
            except Exception:
                use_for = [str(use_for_raw)]
            shot_type = obj.get("shot_type", "WS" if "wide" in obj.name.lower() or "master" in obj.name.lower() else "MS")
            target_zone = obj.get("target_zone", "")
            camera_descriptors.append({
                "name": obj.name,
                "type": shot_type,
                "use_for": use_for,
                "lens_mm": round(float(cam_data.lens), 1),
                "sensor_width_mm": round(float(cam_data.sensor_width), 1),
                "target_zone": str(target_zone),
                "location": [round(float(v), 3) for v in obj.location],
                "rotation_euler_rad": [round(float(v), 3) for v in obj.rotation_euler]
            })

    active_camera = bpy.context.scene.camera.name if bpy.context.scene.camera else (camera_names[0] if camera_names else None)

    # Raycast camera backdrop metadata
    camera_backdrops = {}
    try:
        from backdrop_analyzer import analyze_camera_backdrops
        camera_backdrops = analyze_camera_backdrops()
    except Exception as e:
        try:
            import backdrop_analyzer
            camera_backdrops = backdrop_analyzer.analyze_camera_backdrops()
        except Exception as ex:
            print(f"[extract_metadata] Warning: Could not analyze camera backdrops: {ex}")

    # Get lighting info (types of lights in the scene)
    lights = []
    for obj in bpy.data.objects:
        if obj.type == 'LIGHT':
            lights.append({
                "name": obj.name,
                "type": obj.data.type,
                "energy": obj.data.energy,
                "color": list(obj.data.color)
            })

    # Get materials
    materials = list(bpy.data.materials.keys())

    # Build metadata package
    metadata = {
        "dimensions_m": dimensions_m,
        "action_zones": action_zones,
        "hero_props": hero_props,
        "dynamic_props": dynamic_props,
        "cameras": camera_names,
        "camera_descriptors": camera_descriptors,
        "camera_backdrops": camera_backdrops,
        "active_camera": active_camera,
        "lights": lights,
        "materials": materials,
        "object_count": len(bpy.data.objects)
    }

    # Print output enclosed in a JSON marker for easy extraction
    print("METADATA_START")
    print(json.dumps(metadata, indent=2))
    print("METADATA_END")

if __name__ == "__main__":
    main()
