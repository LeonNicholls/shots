"""
asset_loader.py
===============

Runtime helper for using `props_library.blend` in scene assembly.

Usage:
    library = AssetLibrary("props_library.blend")
    table = library.spawn("dining_table",
                          instance_name="DINING_TABLE_01",
                          location=(5, 5, 0),
                          yaw_deg=0)
    surface_world = library.snap_world(table, "surface")
    # Now place a cake on the table:
    cake = library.spawn("cake",
                         instance_name="CAKE_01",
                         location=tuple(surface_world))

Material deduplication
----------------------
When a collection is appended from the library blend, Blender pulls in
its dependent material data-blocks alongside the geometry. If those
materials already exist in the destination file (because a prior spawn
brought them in, or because build_all_materials() ran in this session),
Blender renames the new ones with .001/.002 suffixes. Spawn() calls
deduplicate_materials() after each append to collapse those suffixed
duplicates back onto the canonical name.
"""

import bpy
import os
import json
from math import radians
from mathutils import Vector
from typing import Optional, Tuple

# Defensive import — material deduplication is a nice-to-have but the
# loader still works without asset_materials available.
try:
    from asset_materials import deduplicate_materials
except ImportError:
    def deduplicate_materials():
        return 0


class AssetLibrary:
    def __init__(self, blend_path: str, manifest_path: Optional[str] = None):
        if not os.path.exists(blend_path):
            raise FileNotFoundError(f"Props library not found: {blend_path}")
        self.blend_path = os.path.abspath(blend_path)
        
        self.manifest_path = None
        self.asset_data = {}
        self.available = []

        if manifest_path:
            if os.path.exists(manifest_path):
                self.manifest_path = os.path.abspath(manifest_path)
                with open(self.manifest_path, 'r') as f:
                    manifest = json.load(f)
                    self.asset_data = manifest.get("assets", {})
                    self.available = list(self.asset_data.keys())
        
        if not self.available:
            # Discover available collections without appending — peek at the blend
            with bpy.data.libraries.load(self.blend_path, link=False) as (src, dst):
                self.available = list(src.collections)

        # Discover custom sets dynamically from blender/sets/*.json
        self.custom_sets = {}
        sets_dir = os.path.join(os.path.dirname(self.blend_path), "sets")
        if os.path.exists(sets_dir):
            for file in os.listdir(sets_dir):
                if file.endswith(".json") and file != "sets_registry.json":
                    try:
                        with open(os.path.join(sets_dir, file), 'r') as sf:
                            set_meta = json.load(sf)
                            set_id = set_meta.get("set_id")
                            b_path = set_meta.get("blend_path")
                            coll_name = set_meta.get("collection_name")
                            if set_id and b_path:
                                abs_b_path = os.path.abspath(b_path)
                                if not os.path.exists(abs_b_path):
                                    abs_b_path = os.path.abspath(os.path.join(sets_dir, b_path))
                                self.custom_sets[set_id] = {
                                    "blend_path": abs_b_path,
                                    "collection_name": coll_name or set_id,
                                    "action_zones": set_meta.get("action_zones", [])
                                }
                                if set_id not in self.available:
                                    self.available.append(set_id)
                    except Exception as e:
                        print(f"⚠️ [AssetLibrary] Failed to load custom set config {file}: {e}")

    def spawn(self, asset_id: str, instance_name: str,
              location: Tuple[float, float, float] = (0, 0, 0),
              yaw_deg: float = 0.0,
              prop_prompt: str = "") -> bpy.types.Object:
        """Append a fresh copy of `asset_id` from the library, position it,
        rotate it around Z, and return its root object."""
        if asset_id not in self.available:
            return self._create_proxy_fallback(asset_id, instance_name, location, prop_prompt)

        is_custom = asset_id in self.custom_sets
        source_blend = self.custom_sets[asset_id]["blend_path"] if is_custom else self.blend_path
        source_coll = self.custom_sets[asset_id]["collection_name"] if is_custom else asset_id

        before_objs = set(bpy.data.objects)
        before_colls = set(bpy.data.collections)
        before_worlds = set(bpy.data.worlds)
        with bpy.data.libraries.load(source_blend, link=False) as (src, dst):
            if is_custom:
                dst.collections = src.collections
            else:
                dst.collections = [source_coll]
            if is_custom and src.worlds:
                dst.worlds = [w for w in src.worlds if w == "World"] or [src.worlds[0]]
        new_colls = set(bpy.data.collections) - before_colls
        new_objs = set(bpy.data.objects) - before_objs

        if is_custom:
            new_worlds = set(bpy.data.worlds) - before_worlds
            if new_worlds:
                imported_world = list(new_worlds)[0]
                bpy.context.scene.world = imported_world
                print(f"  🌍 Loaded and set world from {source_blend}: {imported_world.name}")
                if imported_world.use_nodes:
                    for node in imported_world.node_tree.nodes:
                        if node.bl_idname == 'ShaderNodeTexEnvironment' and node.image:
                            try:
                                node.image.pack()
                                print(f"  📦 Packed environment texture: {node.image.name}")
                            except Exception as e:
                                print(f"  ⚠️ Failed to pack environment texture: {e}")

        # Collapse any duplicated material data-blocks back to their
        # canonical names. Cheap (single pass over bpy.data.materials)
        # and prevents .001/.002 accumulation across many spawns.
        deduplicate_materials()

        # Each spawn must have a unique collection name so multiple instances coexist.
        # Blender auto-appends .001, .002 to repeated names.
        coll = next((c for c in new_colls if c.name.startswith(source_coll)), None)
        if coll is None and not is_custom:
            # Maybe it failed to load for some reason, try fallback
            return self._create_proxy_fallback(asset_id, instance_name, location, prop_prompt)

        if coll is not None:
            coll.name = f"{instance_name}_collection"

        # If this is a custom set, stamp action zone properties onto matching objects
        if is_custom:
            custom_info = self.custom_sets[asset_id]
            action_zones = custom_info.get("action_zones", [])
            for obj in new_objs:
                # Find matching zone in JSON metadata by name or snap_name, handling Blender duplicate suffixes (e.g. .001)
                def clean_suffix(name_str):
                    if name_str and "." in name_str:
                        parts = name_str.rsplit(".", 1)
                        if len(parts) == 2 and parts[1].isdigit():
                            return parts[0]
                    return name_str

                obj_name_clean = clean_suffix(obj.name)
                obj_snap_name = obj.get("snap_name") or obj.name
                obj_snap_clean = clean_suffix(obj_snap_name)

                matching_zone = None
                for zone in action_zones:
                    b_name = zone.get("blender_name") or zone.get("name")
                    if b_name == obj_snap_clean or b_name == obj_name_clean:
                        matching_zone = zone
                        break

                if matching_zone:
                    # Stamp properties
                    obj["snap_name"] = matching_zone["name"]
                    obj["is_action_zone"] = True
                    obj["archetype_tags"] = list(matching_zone.get("archetype_tags", []))
                    if "aliases" in matching_zone:
                        obj["aliases"] = ",".join(matching_zone["aliases"])
                    if "facing_deg" in matching_zone:
                        obj["facing_deg"] = float(matching_zone["facing_deg"])
                    elif "facing_deg" not in obj:
                        obj["facing_deg"] = 0.0
                    if "footprint_radius" in matching_zone:
                        obj["footprint_radius"] = float(matching_zone["footprint_radius"])
                    elif "footprint_radius" not in obj:
                        obj["footprint_radius"] = 1.0

        # For custom sets, link top-level imported collections to the scene collection
        # to preserve original Outliner hierarchy (e.g. 01_Shell, 02_Architecture, 03_Lighting, etc.)
        if is_custom:
            all_child_colls = set()
            for c in new_colls:
                for child in c.children:
                    all_child_colls.add(child)
            top_level_colls = [c for c in new_colls if c not in all_child_colls]
            
            for c in top_level_colls:
                if c.name not in bpy.context.scene.collection.children:
                    try:
                        bpy.context.scene.collection.children.link(c)
                    except Exception:
                        pass
            
            # Only link objects to Scene Collection if they aren't part of any imported collection
            for obj in new_objs:
                if not obj.users_collection:
                    bpy.context.scene.collection.objects.link(obj)
        else:
            # Link objects into the scene so they're visible
            for obj in new_objs:
                if not any(c in obj.users_collection for c in [bpy.context.scene.collection]):
                    bpy.context.scene.collection.objects.link(obj)

        # Find the root: the only top-level (parent-less) non-snap object in the
        # asset. If there's more than one, parent them to a fresh empty.
        non_snap_roots = [o for o in new_objs
                          if o.parent is None and o.get("snap_name") is None]
        if len(non_snap_roots) == 1:
            root = non_snap_roots[0]
        else:
            root = bpy.data.objects.new(f"{instance_name}_root", None)
            root.empty_display_type = "PLAIN_AXES"
            bpy.context.scene.collection.objects.link(root)
            for o in non_snap_roots:
                o.parent = root

        # Also re-parent any orphan snap empties to the root
        for o in new_objs:
            if o.get("snap_name") is not None and o.parent is None:
                o.parent = root

        root.name = instance_name
        root.location = Vector(location)
        root.rotation_euler = (0, 0, radians(yaw_deg))
        return root

    def _create_proxy_fallback(self, asset_id: str, instance_name: str,
                               location: Tuple[float, float, float],
                               prop_prompt: str = "") -> bpy.types.Object:
        """Create a shaped proxy when an asset is missing, using the shape classifier."""
        # Orange color for proxy props to distinguish them from red actor proxies
        orange_color = (1.0, 0.5, 0.0, 1.0)
        
        try:
            from prop_shape_classifier import classify_prop_shape, SHAPES
            shape = classify_prop_shape(asset_id, prop_prompt)
            dims = SHAPES[shape]["default_dims"]
            
            from archetype_helpers import make_proxy
            root = make_proxy(
                name=instance_name,
                size=dims,
                location=location,
                color=orange_color,
                shape=shape
            )
            if root is not None:
                root["original_asset_id"] = asset_id
                return root
        except Exception as e:
            print(f"  ⚠️ Failed to create shaped proxy via make_proxy: {e}. Falling back to basic empty mesh.")
            
        # Fallback to original empty mesh behavior if anything fails
        mesh = bpy.data.meshes.new(asset_id)
        root = bpy.data.objects.new(instance_name, mesh)
        bpy.context.scene.collection.objects.link(root)
        root.location = Vector(location)
        root.color = (1, 0, 0, 1) # Red for warning
        root["is_proxy"] = True
        root["original_asset_id"] = asset_id
        return root

    @staticmethod
    def snap_world(instance_root: bpy.types.Object, name: str) -> Optional[Vector]:
        """Return the world-space position of a snap point on a spawned instance."""
        for child in instance_root.children_recursive:
            if child.get("snap_name") == name:
                return child.matrix_world.translation.copy()
        return None

    @staticmethod
    def list_snaps(instance_root: bpy.types.Object) -> dict:
        """Diagnostic: enumerate snap points on an instance with their world positions."""
        out = {}
        for child in instance_root.children_recursive:
            sn = child.get("snap_name")
            if sn is not None:
                out[sn] = list(child.matrix_world.translation)
        return out
