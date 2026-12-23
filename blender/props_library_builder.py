"""
props_library_builder.py
========================

Driver script. Runs every asset builder in `asset_builders.BUILDERS`,
collects each asset's data-blocks into a master 'PropsLibrary' scene,
and saves the result as a single `.blend` plus a manifest JSON.

Why two scenes
--------------
Each asset build wipes its scene's contents at __enter__ to guarantee
isolation (see asset_dsl.py for the rationale). To prevent that wipe from
destroying previously-built assets, finished assets are moved into a
sidecar 'PropsLibrary' scene that the per-build wipe never touches.

When all builders have run, we make the library scene the active scene
and save. The working scene is removed first, since saving with two
scenes would persist the empty working scene as well.

Materials
---------
The shared material library (asset_materials.MATERIAL_SPECS) is built
once at startup, before any asset builders run, so that material names
are resolvable when builders pass `material="..."` to DSL primitives.
Materials live across builds — `_wipe_scene_scoped` purges orphan meshes
but intentionally leaves materials alone.

Run headlessly:
    blender --background --factory-startup --python props_library_builder.py -- \
        --out props_library.blend \
        --manifest props_library.manifest.json
"""

import bpy
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
sys.path.insert(0, _HERE)

import asset_dsl  # noqa: E402
from asset_builders import BUILDERS  # noqa: E402

# Material library. Imported defensively — the build still works without
# it; assets just render flat-default-grey if asset_materials isn't
# present.
try:
    from asset_materials import build_all_materials, MATERIAL_SPECS
    _MATERIALS_AVAILABLE = True
except ImportError:
    _MATERIALS_AVAILABLE = False
    MATERIAL_SPECS = {}


WORK_SCENE_NAME = "WorkScene"
LIBRARY_SCENE_NAME = "PropsLibrary"


def setup_scenes():
    """Ensure exactly two scenes exist: the working scene (active) and the
    library scene (initially empty)."""
    # Rename Blender's default startup scene so our names are deterministic.
    default = bpy.data.scenes[0]
    default.name = WORK_SCENE_NAME

    # Remove any extra scenes from a stale state.
    for s in list(bpy.data.scenes):
        if s.name not in (WORK_SCENE_NAME, LIBRARY_SCENE_NAME):
            bpy.data.scenes.remove(s)

    # Create the library scene if needed.
    if LIBRARY_SCENE_NAME not in bpy.data.scenes:
        bpy.data.scenes.new(LIBRARY_SCENE_NAME)

    # Wipe the working scene of Blender's default cube/camera/light.
    work = bpy.data.scenes[WORK_SCENE_NAME]
    asset_dsl._wipe_scene_scoped(work)

    # Make the working scene active so AssetCollection builds into it.
    bpy.context.window.scene = work


def setup_materials():
    """Build the shared material library before any asset builders run.
    Idempotent and safe to call multiple times."""
    if not _MATERIALS_AVAILABLE:
        print("  [skip] asset_materials.py not available — flat-default shading")
        return 0
    build_all_materials()
    return len(MATERIAL_SPECS)


def stash_to_library(asset_id: str) -> dict:
    """Move a freshly-built asset's collection from the working scene into
    the library scene. Returns the manifest entry for the asset."""
    coll = bpy.data.collections.get(asset_id)
    if coll is None:
        raise RuntimeError(f"build of '{asset_id}' produced no collection")

    snaps = {}
    objects = []
    for obj in coll.objects:
        snap_name = obj.get("snap_name")
        if snap_name is not None:
            # During build, the asset's root is at origin, so an empty's
            # world position equals its asset-local position. We read
            # matrix_world here (not .location) because parenting may have
            # baked the local transform into matrix_parent_inverse.
            snaps[snap_name] = list(obj.matrix_world.translation)
        else:
            objects.append(obj.get("asset_obj_name", obj.name))

    work = bpy.data.scenes[WORK_SCENE_NAME]
    lib  = bpy.data.scenes[LIBRARY_SCENE_NAME]
    if coll.name in work.collection.children:
        work.collection.children.unlink(coll)
    if coll.name not in lib.collection.children:
        lib.collection.children.link(coll)

    return {"collection": asset_id, "objects": objects, "snap_points": snaps}


def build_all() -> dict:
    manifest = {}
    failures = []
    work = bpy.data.scenes[WORK_SCENE_NAME]
    for asset_id, builder in BUILDERS.items():
        try:
            # Make absolutely sure each build runs in the working scene.
            bpy.context.window.scene = work
            builder()
            entry = stash_to_library(asset_id)
            manifest[asset_id] = entry
            print(f"  [ok] {asset_id}: {len(entry['objects'])} objects, "
                  f"{len(entry['snap_points'])} snap points")
        except Exception as e:
            print(f"  [FAIL] {asset_id}: {e}")
            failures.append((asset_id, str(e)))
    if failures:
        print(f"\n{len(failures)} asset(s) failed:")
        for aid, err in failures:
            print(f"  - {aid}: {err}")
    return manifest


def finalize_for_save():
    """Switch to the library scene and remove the (now-empty) working scene
    so the saved .blend contains only the library."""
    work = bpy.data.scenes[WORK_SCENE_NAME]
    lib  = bpy.data.scenes[LIBRARY_SCENE_NAME]

    # Clear the working scene of any leftovers (e.g. orphan empties).
    asset_dsl._wipe_scene_scoped(work)

    # Switch active scene to the library, then remove the working scene.
    bpy.context.window.scene = lib
    bpy.data.scenes.remove(work)


def parse_argv():
    argv = sys.argv
    args = argv[argv.index("--") + 1:] if "--" in argv else []
    out_path = "props_library.blend"
    manifest_path = "props_library.manifest.json"
    i = 0
    while i < len(args):
        if args[i] == "--out":
            out_path = args[i + 1]; i += 2
        elif args[i] == "--manifest":
            manifest_path = args[i + 1]; i += 2
        else:
            i += 1
    return out_path, manifest_path


def main():
    out_path, manifest_path = parse_argv()
    print(f"Building props library — {len(BUILDERS)} assets")

    setup_scenes()

    n_mats = setup_materials()
    if n_mats > 0:
        print(f"Built {n_mats} shared materials")

    manifest = build_all()
    finalize_for_save()

    save_path = os.path.abspath(out_path)
    bpy.ops.wm.save_as_mainfile(filepath=save_path)
    print(f"\nSaved {save_path}")

    manifest_full = {
        "library_blend": os.path.basename(save_path),
        "asset_count": len(manifest),
        "material_count": n_mats,
        "assets": manifest,
    }
    manifest_full_path = os.path.abspath(manifest_path)
    with open(manifest_full_path, "w") as f:
        json.dump(manifest_full, f, indent=2)
    print(f"Saved {manifest_full_path}")

    print("\n=== ASSET SUMMARY ===")
    for aid, info in sorted(manifest.items()):
        snaps = ", ".join(sorted(info["snap_points"].keys()))
        print(f"  {aid:24s}  ({len(info['objects'])} objs)  snap_points: {snaps}")


if __name__ == "__main__":
    main()
