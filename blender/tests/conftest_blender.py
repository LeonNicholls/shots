"""
conftest_blender.py
====================

Blender-specific test setup for the set builder harness. Provides:
  - Scene wipe between tests
  - Material library initialization
  - AST-based set ID discovery (no module imports)
"""

import ast
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_BLENDER_DIR = os.path.dirname(_HERE)
_STANDING_SETS_DIR = os.path.join(_BLENDER_DIR, "standing_sets")

# Ensure blender/ is on the path for imports
if _BLENDER_DIR not in sys.path:
    sys.path.insert(0, _BLENDER_DIR)


def discover_set_ids() -> list[str]:
    """Discover all set_ids from @register_set decorators via AST.
    No module imports — pure static analysis."""
    set_ids = []
    if not os.path.isdir(_STANDING_SETS_DIR):
        return set_ids

    for fname in sorted(os.listdir(_STANDING_SETS_DIR)):
        if not fname.endswith(".py") or fname.startswith("_"):
            continue
        fpath = os.path.join(_STANDING_SETS_DIR, fname)
        try:
            with open(fpath, "r", encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=fpath)
        except SyntaxError:
            continue

        for node in ast.iter_child_nodes(tree):
            if isinstance(node, ast.FunctionDef):
                for dec in node.decorator_list:
                    if (
                        isinstance(dec, ast.Call)
                        and isinstance(dec.func, ast.Name)
                        and dec.func.id == "register_set"
                        and dec.args
                        and isinstance(dec.args[0], ast.Constant)
                        and isinstance(dec.args[0].value, str)
                    ):
                        set_ids.append(dec.args[0].value)
    return set_ids


def wipe_scene():
    """Remove all objects, meshes, materials, lights, and cameras from
    the current scene. Used between test runs to prevent cross-contamination."""
    import bpy

    # Deselect all
    bpy.ops.object.select_all(action='DESELECT')

    # Remove all objects
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)

    # Purge orphan data
    for mesh in list(bpy.data.meshes):
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)
    for mat in list(bpy.data.materials):
        if mat.users == 0:
            bpy.data.materials.remove(mat)
    for light in list(bpy.data.lights):
        if light.users == 0:
            bpy.data.lights.remove(light)
    for cam in list(bpy.data.cameras):
        if cam.users == 0:
            bpy.data.cameras.remove(cam)

    # Clear collections (except master)
    scene_col = bpy.context.scene.collection
    for child in list(scene_col.children):
        scene_col.children.unlink(child)
        bpy.data.collections.remove(child)


def init_materials():
    """Build all materials from MATERIAL_SPECS. Called once before all tests."""
    from asset_materials import build_all_materials
    build_all_materials()
