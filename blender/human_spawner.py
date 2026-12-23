"""
human_spawner.py
================

Blend-file human model spawner for background extras in standing sets.

Appends MakeHuman models from .blend files into Blender scenes, wrapping
them in an Empty root with the correct naming convention, custom properties,
and vertical offset so they sit flush on chair surfaces.

Usage (inside Blender):
    from human_spawner import HumanModelRegistry

    registry = HumanModelRegistry("/path/to/blender/humans")
    root = registry.spawn_seated(
        instance_name="BG_EXTRA_diner_stool_1",
        seat_location=Vector((0.5, 1.3, 0.70)),
        yaw_deg=0,
        rng=random.Random(42),
    )
"""

import bpy
import os
import json
import math
from mathutils import Vector
from typing import Optional, Tuple


class HumanModelRegistry:
    """Loads the human_models.json registry and provides spawning methods."""

    def __init__(self, humans_dir: str):
        self.humans_dir = os.path.abspath(humans_dir)
        registry_path = os.path.join(self.humans_dir, "human_models.json")
        if not os.path.exists(registry_path):
            raise FileNotFoundError(f"Human models registry not found: {registry_path}")

        with open(registry_path, "r") as f:
            self._registry = json.load(f)

        self.seated_models = self._registry.get("seated", [])
        self.standing_models = self._registry.get("standing", [])

        # Cache: model_id -> list of root objects from the first append.
        # Subsequent spawns duplicate these instead of re-loading from disk,
        # sharing mesh/material/texture data blocks to save memory.
        self._loaded_models: dict = {}

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def spawn_seated(
        self,
        instance_name: str,
        seat_location: Vector,
        yaw_deg: float,
        rng,
        used_model_ids: set = None,
        preferred_sex: str = None,
    ) -> Optional[bpy.types.Object]:
        """Spawn a random seated human model at the given seat position.

        Args:
            instance_name: Blender object name (e.g. "BG_EXTRA_diner_stool_1").
            seat_location: (x, y, seat_z) world position from SET_CONFIGS.
            yaw_deg: facing direction in degrees.
            rng: deterministic random.Random instance for model selection.
            used_model_ids: optional set of model IDs already spawned in this
                scene. When provided, the spawner avoids picking a model whose
                ID is in this set. If all models are exhausted, falls back to
                allowing duplicates.
            preferred_sex: optional "male" or "female" to constrain model
                selection. Falls back to any sex if no matching model is
                available.

        Returns:
            Root Empty object, or None on failure.
        """
        if not self.seated_models:
            return None
        model = self._pick_unique(self.seated_models, rng, used_model_ids,
                                  preferred_sex=preferred_sex)
        return self._spawn(model, instance_name, seat_location, yaw_deg, pose="seated")

    def spawn_standing(
        self,
        instance_name: str,
        location: Vector,
        yaw_deg: float,
        rng,
        used_model_ids: set = None,
    ) -> Optional[bpy.types.Object]:
        """Spawn a random standing human model at the given position.

        Args:
            instance_name: Blender object name.
            location: (x, y, z) world position.
            yaw_deg: facing direction in degrees.
            rng: deterministic random.Random instance for model selection.
            used_model_ids: optional set of model IDs already used (see spawn_seated).

        Returns:
            Root Empty object, or None on failure.
        """
        if not self.standing_models:
            return None
        model = self._pick_unique(self.standing_models, rng, used_model_ids)
        return self._spawn(model, instance_name, location, yaw_deg, pose="standing")

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    @staticmethod
    def _pick_unique(models: list, rng, used_ids: set = None,
                     preferred_sex: str = None) -> dict:
        """Pick a model not yet used in this scene. Falls back to allowing
        duplicates only when every model in the list has been used.

        When preferred_sex is set, filters the pool to models matching
        that sex first. Falls back to any sex if no matches remain."""
        pool = models
        # Apply sex filter if requested
        if preferred_sex:
            sex_filtered = [m for m in pool if m.get("sex") == preferred_sex]
            if sex_filtered:
                pool = sex_filtered
        # Apply uniqueness filter
        if used_ids is not None:
            available = [m for m in pool if m["id"] not in used_ids]
            if available:
                return rng.choice(available)
        # All models exhausted or no tracking — allow duplicates
        return rng.choice(pool)

    def _append_from_blend(self, model_entry: dict) -> Optional[list]:
        """Append a model's collection from its .blend file. Returns the
        list of root (parentless) objects, or None on failure."""
        blend_path = os.path.join(self.humans_dir, model_entry["file"])
        if not os.path.exists(blend_path):
            print(f"  ⚠️ [human-spawner] Blend file not found: {blend_path}")
            return None

        collection_name = model_entry.get("collection", "Collection")
        before_objs = set(bpy.data.objects)

        try:
            with bpy.data.libraries.load(blend_path, link=False) as (data_from, data_to):
                if collection_name in data_from.collections:
                    data_to.collections = [collection_name]
                else:
                    print(f"  ⚠️ [human-spawner] Collection '{collection_name}' not found in {blend_path}")
                    print(f"     Available: {data_from.collections}")
                    return None

            for coll in data_to.collections:
                if coll is not None:
                    bpy.context.scene.collection.children.link(coll)
        except Exception as e:
            print(f"  ⚠️ [human-spawner] Blend append failed: {e}")
            return None

        new_objs = set(bpy.data.objects) - before_objs
        if not new_objs:
            print(f"  ⚠️ [human-spawner] No objects appended from {blend_path}")
            return None

        imported_roots = [o for o in new_objs if o.parent is None]
        return imported_roots

    def _duplicate_hierarchy(self, src_roots: list) -> list:
        """Deep-duplicate a list of root objects and their children.

        Mesh and material data blocks are shared (not copied) to save
        memory. Armature data blocks are deep-copied so each instance
        has independent pose/bone state. After duplication, Armature
        modifiers on meshes are remapped to the new armature copy.
        """
        # Phase 1: Duplicate all objects, building a src→dup mapping.
        obj_map: dict = {}  # src object → dup object
        dup_roots = []
        for src in src_roots:
            self._duplicate_object_tree(src, obj_map)
            dup_roots.append(obj_map[src])

        # Phase 2: Re-establish parent-child hierarchy on duplicates.
        for src, dup in obj_map.items():
            if src.parent is not None and src.parent in obj_map:
                dup.parent = obj_map[src.parent]

        # Phase 3: Remap Armature modifiers to the new armature copies.
        for src, dup in obj_map.items():
            for mod in dup.modifiers:
                if mod.type == 'ARMATURE' and mod.object in obj_map:
                    mod.object = obj_map[mod.object]

        return dup_roots

    def _duplicate_object_tree(self, src, obj_map: dict):
        """Recursively duplicate src and all its descendants into obj_map."""
        dup = src.copy()
        # Deep-copy armature data so pose bones are independent per instance.
        # Mesh data is shared (shallow) to save memory — only the Object
        # wrapper needs independent transforms.
        if dup.data and src.type == 'ARMATURE':
            dup.data = src.data.copy()
        bpy.context.scene.collection.objects.link(dup)
        obj_map[src] = dup
        for child in src.children:
            self._duplicate_object_tree(child, obj_map)

    def _spawn(
        self,
        model_entry: dict,
        instance_name: str,
        location: Vector,
        yaw_deg: float,
        pose: str,
    ) -> Optional[bpy.types.Object]:
        """Append a human model from a .blend file and wrap it in a root Empty.

        Uses a cache: the first spawn of a given model appends from disk;
        subsequent spawns duplicate the cached objects, sharing mesh and
        texture data blocks to avoid redundant memory usage.
        """
        model_id = model_entry["id"]
        hip_z = model_entry.get("hip_z", 0.0)

        # Load the template from disk on first use. The template objects are
        # hidden and serve only as a pristine source for duplication — they are
        # never used directly in the scene. This prevents downstream mutations
        # (e.g., head turns, posture leans) from contaminating the cache.
        if model_id not in self._loaded_models:
            imported_roots = self._append_from_blend(model_entry)
            if imported_roots is None:
                return None
            # Hide template objects so they don't render.
            for r in imported_roots:
                r.hide_viewport = True
                r.hide_render = True
                for child in r.children_recursive:
                    child.hide_viewport = True
                    child.hide_render = True
            self._loaded_models[model_id] = imported_roots

        obj_roots = self._duplicate_hierarchy(self._loaded_models[model_id])
        # Ensure duplicates are visible.
        for r in obj_roots:
            r.hide_viewport = False
            r.hide_render = False
            for child in r.children_recursive:
                child.hide_viewport = False
                child.hide_render = False

        # Create a wrapper Empty so the naming convention matches BG_EXTRA_*.
        root = bpy.data.objects.new(instance_name, None)
        root.empty_display_type = "PLAIN_AXES"
        root.empty_display_size = 0.1
        bpy.context.scene.collection.objects.link(root)

        # Parent all roots under our wrapper.
        for obj_root in obj_roots:
            obj_root.parent = root

        # Mark as background extra for frustum counting and hide/show logic.
        root["is_background_extra"] = True
        root["spawned_model_id"] = model_id

        # Position the root. For seated models, offset Z so the hip
        # contact point aligns with the seat surface.
        seat_z = location.z if hasattr(location, "z") else location[2]
        if pose == "seated":
            z_offset = seat_z - hip_z
        else:
            z_offset = 0.0

        root.location = Vector((location[0], location[1], z_offset))

        # MakeHuman models face -Y by default. Blender's character
        # convention (and SET_CONFIGS yaw) assumes +Y forward. Adding 180°
        # to the yaw corrects this so yaw=0 means the character faces +Y.
        root.rotation_euler = (0, 0, math.radians(yaw_deg + 180))

        bpy.context.view_layer.update()
        return root


