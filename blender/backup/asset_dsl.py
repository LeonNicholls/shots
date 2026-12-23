"""
asset_dsl.py
============

A tiny vocabulary for building props library assets. Every asset builder
function uses these helpers and nothing else (plus bpy/bmesh for special
cases). The goal is for asset code to read like a spec, not modeling code.

Conventions
-----------
- All assets are modeled at real-world scale, in METERS.
- The asset's "origin" sits at the natural floor-contact point.
- Snap points are child Empties named `snap_<name>`, in asset-local space.
- Each asset goes into its own Collection named after the asset id.

Isolation
---------
Each `AssetCollection` build runs scoped to a single scene: at __enter__,
that scene's collection tree (and its objects/meshes) is wiped. Other
scenes in the file are NOT touched. The driver script keeps assets alive
in a separate "library" scene that the per-build wipe never reaches.
"""

import bpy
import bmesh
from math import radians
from mathutils import Vector
from typing import Iterable, Optional, Tuple, Set

Vec3 = Tuple[float, float, float]


# ---------------------------------------------------------------------------
# Build state
# ---------------------------------------------------------------------------

_active_asset: Optional["AssetCollection"] = None


def _collect_recursive(coll: bpy.types.Collection,
                       acc_colls: Set[bpy.types.Collection],
                       acc_objs: Set[bpy.types.Object]):
    """Walk a collection's tree, accumulating every nested collection and
    every object reachable from it."""
    for o in coll.objects:
        acc_objs.add(o)
    for c in coll.children:
        acc_colls.add(c)
        _collect_recursive(c, acc_colls, acc_objs)


def _wipe_scene_scoped(scene: bpy.types.Scene):
    """Remove every object and child collection reachable from `scene`'s
    master collection. Data-blocks referenced ONLY by this scene are then
    purged; data-blocks shared with other scenes are left alone.

    This is the surgical version of "wipe the scene" — it never touches
    objects that live in a different scene's collection tree.
    """
    colls: Set[bpy.types.Collection] = set()
    objs:  Set[bpy.types.Object]     = set()
    _collect_recursive(scene.collection, colls, objs)

    # Remove objects first (do_unlink frees them from all collections).
    # Only delete those whose users_scene is just this scene; if an object
    # also lives in another scene, just unlink it from this one's tree.
    for o in list(objs):
        # If the object is referenced by another scene, just unlink locally.
        other_scenes = [s for s in o.users_scene if s is not scene]
        if other_scenes:
            for c in list(o.users_collection):
                c.objects.unlink(o)
            continue
        try:
            bpy.data.objects.remove(o, do_unlink=True)
        except ReferenceError:
            pass

    # Remove the child collections of the scene root, but not the scene's
    # own master collection (which can't be deleted).
    for c in list(colls):
        # If this collection is also linked under another scene, just unlink.
        if any(c.name in s.collection.children for s in bpy.data.scenes if s is not scene):
            scene.collection.children.unlink(c)
            continue
        try:
            bpy.data.collections.remove(c)
        except ReferenceError:
            pass

    # Orphan-mesh purge for this scene's leftovers. Meshes with zero users
    # would otherwise persist as orphans and grow the file over time.
    for m in list(bpy.data.meshes):
        if m.users == 0:
            bpy.data.meshes.remove(m)


class AssetCollection:
    """Context manager that wipes the *active* scene's contents, then routes
    every object created inside the `with` block into a fresh collection
    named after the asset.

    Other scenes in the file are unaffected — that's how the driver script
    keeps already-built assets alive in a sidecar 'library' scene.
    """
    def __init__(self, asset_id: str):
        self.asset_id = asset_id
        self.scene: Optional[bpy.types.Scene] = None
        self.collection: Optional[bpy.types.Collection] = None
        self.root: Optional[bpy.types.Object] = None
        self._created: list = []

    def __enter__(self):
        global _active_asset
        self.scene = bpy.context.scene
        _wipe_scene_scoped(self.scene)
        self.collection = bpy.data.collections.new(self.asset_id)
        self.scene.collection.children.link(self.collection)
        _active_asset = self
        return self

    def __exit__(self, exc_type, exc, tb):
        global _active_asset
        if self.root is None and self._created:
            self.root = self._created[0]
        if self.root is not None:
            # Force the dependency graph to bake current world matrices before
            # we read them — without this, matrix_world reflects stale state
            # because we just created and linked these objects.
            bpy.context.view_layer.update()
            root_world_inv = self.root.matrix_world.inverted()
            for o in self._created:
                if o is not self.root and o.parent is None:
                    # Standard "parent without changing world transform" recipe.
                    # The naive form (matrix_parent_inverse = parent_world_inv)
                    # only works when the child's matrix_world is identity at
                    # the moment of assignment, which it isn't here — every
                    # object was created with a non-trivial location.
                    child_world = o.matrix_world.copy()
                    o.parent = self.root
                    o.matrix_parent_inverse = root_world_inv @ child_world
                    # Reset local transform so the world matrix is fully
                    # encoded by matrix_parent_inverse. This makes downstream
                    # math (e.g. snap-point lookup) more predictable.
                    o.location = (0, 0, 0)
                    o.rotation_euler = (0, 0, 0)
                    o.scale = (1, 1, 1)
        _active_asset = None

    def track(self, obj: bpy.types.Object):
        for c in list(obj.users_collection):
            c.objects.unlink(obj)
        self.collection.objects.link(obj)
        if obj not in self._created:
            self._created.append(obj)
        return obj

    def snap(self, name: str, location: Vec3,
             parent: Optional[bpy.types.Object] = None):
        # bpy.data.objects is a GLOBAL namespace — `snap_top` from one asset
        # collides with `snap_top` from another, even with per-scene isolation,
        # because the data-block names are file-wide. We namespace the
        # internal name with the asset id, and store the bare snap name as a
        # custom property — that's what the runtime helper queries.
        emp = bpy.data.objects.new(f"{self.asset_id}__snap_{name}", None)
        emp["snap_name"] = name              # runtime contract
        emp["snap_asset"] = self.asset_id
        emp.empty_display_type = "PLAIN_AXES"
        emp.empty_display_size = 0.05
        emp.location = Vector(location)
        self.collection.objects.link(emp)
        self._created.append(emp)
        if parent is not None:
            emp.parent = parent
        return emp


def _track(obj: bpy.types.Object) -> bpy.types.Object:
    if _active_asset is None:
        return obj
    return _active_asset.track(obj)


def _new_mesh_obj(name: str, mesh: bpy.types.Mesh,
                  location: Vec3, rotation: Vec3) -> bpy.types.Object:
    """Create a mesh object linked exactly once — into the active asset's
    collection, never via the scene default. This avoids Blender's
    name-collision auto-suffix path that previously turned `snap_top`
    into `snap_top.001`.

    The data-block name is namespaced with the asset id (e.g.
    `dining_table__top`) so common names like `top`, `seat`, `body` don't
    collide across assets in the global bpy.data.objects table. The
    mesh-name follows the same convention.
    """
    if _active_asset is not None:
        full_name = f"{_active_asset.asset_id}__{name}"
        # Rename the mesh too, since meshes share the global namespace.
        mesh.name = f"{_active_asset.asset_id}__{mesh.name}"
    else:
        full_name = name
    obj = bpy.data.objects.new(full_name, mesh)
    obj["asset_obj_name"] = name        # bare local name, queryable at runtime
    obj.location = Vector(location)
    obj.rotation_euler = (radians(rotation[0]),
                          radians(rotation[1]),
                          radians(rotation[2]))
    if _active_asset is not None:
        _active_asset.collection.objects.link(obj)
        _active_asset._created.append(obj)
    else:
        bpy.context.scene.collection.objects.link(obj)
    return obj


# ---------------------------------------------------------------------------
# Primitive constructors
# ---------------------------------------------------------------------------

def box(name: str, size: Vec3, location: Vec3 = (0, 0, 0),
        rotation: Vec3 = (0, 0, 0)) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name + "_mesh")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    bm.to_mesh(mesh); bm.free()
    return _new_mesh_obj(name, mesh, location, rotation)


def cylinder(name: str, radius: float, height: float,
             location: Vec3 = (0, 0, 0), segments: int = 24,
             rotation: Vec3 = (0, 0, 0)) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name + "_mesh")
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, segments=segments,
                          radius1=radius, radius2=radius, depth=height)
    bm.to_mesh(mesh); bm.free()
    return _new_mesh_obj(name, mesh, location, rotation)


def cone(name: str, radius_bottom: float, radius_top: float, height: float,
         location: Vec3 = (0, 0, 0), segments: int = 24) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name + "_mesh")
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, segments=segments,
                          radius1=radius_bottom, radius2=radius_top, depth=height)
    bm.to_mesh(mesh); bm.free()
    return _new_mesh_obj(name, mesh, location, (0, 0, 0))


def sphere(name: str, radius: float, location: Vec3 = (0, 0, 0)) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name + "_mesh")
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=20, v_segments=12, radius=radius)
    bm.to_mesh(mesh); bm.free()
    return _new_mesh_obj(name, mesh, location, (0, 0, 0))


def torus(name: str, major: float, minor: float, location: Vec3 = (0, 0, 0),
          rotation: Vec3 = (0, 0, 0)) -> bpy.types.Object:
    bpy.ops.mesh.primitive_torus_add(
        major_radius=major, minor_radius=minor,
        major_segments=24, minor_segments=12,
        location=location,
        rotation=(radians(rotation[0]), radians(rotation[1]), radians(rotation[2])),
    )
    obj = bpy.context.active_object
    if _active_asset is not None:
        obj.name = f"{_active_asset.asset_id}__{name}"
        if obj.data:
            obj.data.name = f"{_active_asset.asset_id}__{name}_mesh"
    else:
        obj.name = name
    obj["asset_obj_name"] = name
    return _track(obj)


def plane(name: str, size_xy: Tuple[float, float], location: Vec3 = (0, 0, 0),
          rotation: Vec3 = (0, 0, 0)) -> bpy.types.Object:
    return box(name, (size_xy[0], size_xy[1], 0.005), location, rotation)


def origin_empty(name: str = "origin") -> bpy.types.Object:
    """An invisible Empty at the active asset's local origin. Use this as
    `ac.root` when the asset's natural anchor (floor-center, hinge, etc.)
    doesn't coincide with any single piece of geometry — e.g. a bookshelf
    that should be positioned by its center-base, not its left wall.

    The empty is named `<asset_id>__<name>` and has the standard
    `asset_obj_name` custom property so the manifest treats it as a
    regular non-snap object.
    """
    if _active_asset is None:
        raise RuntimeError("origin_empty() must be called inside an AssetCollection")
    full_name = f"{_active_asset.asset_id}__{name}"
    emp = bpy.data.objects.new(full_name, None)
    emp["asset_obj_name"] = name
    emp.empty_display_type = "PLAIN_AXES"
    emp.empty_display_size = 0.10
    _active_asset.collection.objects.link(emp)
    _active_asset._created.append(emp)
    return emp


# ---------------------------------------------------------------------------
# Composite helpers
# ---------------------------------------------------------------------------

def four_legs(name_prefix: str, top_w: float, top_d: float, top_z: float,
              leg_section: float = 0.05, inset: float = 0.05) -> Iterable[bpy.types.Object]:
    legs = []
    for sx, sy in [(-1, -1), (-1, 1), (1, -1), (1, 1)]:
        leg = box(
            f"{name_prefix}_leg_{'p' if sx>0 else 'n'}{'p' if sy>0 else 'n'}",
            (leg_section, leg_section, top_z),
            (sx * (top_w/2 - inset), sy * (top_d/2 - inset), top_z/2),
        )
        legs.append(leg)
    return legs


def five_spoke_base(name_prefix: str, span: float = 0.30) -> bpy.types.Object:
    post = cylinder(f"{name_prefix}_post", 0.04, 0.50, (0, 0, 0.25))
    for i in range(5):
        angle_deg = i * 72.0
        box(f"{name_prefix}_spoke_{i}", (span, 0.04, 0.03),
            (span/2, 0, 0.03), rotation=(0, 0, angle_deg))
    return post
