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
"""

import bpy
import os
from math import radians
from mathutils import Vector
from typing import Optional, Tuple


class AssetLibrary:
    def __init__(self, blend_path: str):
        if not os.path.exists(blend_path):
            raise FileNotFoundError(f"Props library not found: {blend_path}")
        self.blend_path = os.path.abspath(blend_path)
        # Discover available collections without appending — peek at the blend
        with bpy.data.libraries.load(self.blend_path, link=False) as (src, dst):
            self.available = list(src.collections)

    def spawn(self, asset_id: str, instance_name: str,
              location: Tuple[float, float, float] = (0, 0, 0),
              yaw_deg: float = 0.0) -> bpy.types.Object:
        """Append a fresh copy of `asset_id` from the library, position it,
        rotate it around Z, and return its root object."""
        if asset_id not in self.available:
            raise ValueError(
                f"Asset '{asset_id}' not in library. Available: {self.available[:5]}…"
            )

        before_objs = set(bpy.data.objects)
        before_colls = set(bpy.data.collections)
        with bpy.data.libraries.load(self.blend_path, link=False) as (src, dst):
            dst.collections = [asset_id]
        new_colls = set(bpy.data.collections) - before_colls
        new_objs = set(bpy.data.objects) - before_objs

        # Each spawn must have a unique collection name so multiple instances coexist.
        # Blender auto-appends .001, .002 to repeated names.
        coll = next((c for c in new_colls if c.name.startswith(asset_id)), None)
        if coll is None:
            raise RuntimeError(f"appending {asset_id} did not produce a collection")
        coll.name = f"{instance_name}_collection"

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
