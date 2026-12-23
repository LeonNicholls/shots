"""
render_bg_anchors.py
====================

Renders background anchor reference images for a standing set.

For each wall of the set, produces a canonical reference image that
downstream prompt assembly attaches to shot prompts for visual
continuity. The generative model then copies the wall's appearance
instead of re-interpreting a text description.

Anchor cameras are discovered from snap points on the standing set
using the naming convention:
    anchor_cam_<view>   — camera position
    anchor_target_<view> — look-at target

Where <view> is one of: establishing, wall_north, wall_south,
wall_east, wall_west.

Usage (Blender headless):
    blender --background --python blender/render_bg_anchors.py -- \
        --props-library blender/props_library.blend \
        --set-id restaurant_main \
        --out-dir output/bg_anchors/restaurant_main

    Add --force to regenerate existing images.
"""

import bpy
import json
import os
import sys
import math
from mathutils import Vector

# Local modules
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    from asset_loader import AssetLibrary
except ImportError:
    AssetLibrary = None

try:
    from archetype_helpers import reset_scene
except ImportError:
    reset_scene = None


# The views we look for on the standing set.  Each must have a pair
# of snaps: anchor_cam_<key> and anchor_target_<key>.
_ANCHOR_VIEWS = [
    "establishing",
    "wall_north",
    "wall_south",
    "wall_east",
    "wall_west",
]


def _discover_anchor_views(set_root):
    """Walk the set's children and return {view_key: (cam_pos, target_pos, focal_length)}.

    Only views that have both anchor_cam_<key> and anchor_target_<key>
    snaps are included. If the camera snap has a ``focal_length`` custom
    property, that value is returned; otherwise ``None`` is used and the
    caller should fall back to a default.
    """
    cam_snaps = {}      # key -> (position, focal_length_or_None)
    target_snaps = {}

    for child in set_root.children_recursive:
        sn = child.get("snap_name")
        if not sn:
            continue
        if sn.startswith("anchor_cam_"):
            key = sn[len("anchor_cam_"):]
            cam_snaps[key] = (
                child.matrix_world.translation.copy(),
                child.get("focal_length"),
            )
        elif sn.startswith("anchor_target_"):
            key = sn[len("anchor_target_"):]
            target_snaps[key] = child.matrix_world.translation.copy()

    views = {}
    for key in cam_snaps:
        if key in target_snaps:
            cam_pos, fl = cam_snaps[key]
            views[key] = (cam_pos, target_snaps[key], fl)

    return views


def _setup_render():
    """Configure EEVEE render settings for anchor images."""
    bpy.context.scene.render.engine = 'BLENDER_EEVEE'
    bpy.context.scene.render.resolution_x = 1920
    bpy.context.scene.render.resolution_y = 1080
    bpy.context.scene.render.film_transparent = False

    eevee = bpy.context.scene.eevee
    if hasattr(eevee, 'use_gtao'):
        eevee.use_gtao = True
    if hasattr(eevee, 'use_ssr'):
        eevee.use_ssr = True
    if hasattr(eevee, 'shadow_pool_size'):
        eevee.shadow_pool_size = '1024'

    # Color settings
    bpy.context.scene.render.image_settings.color_mode = 'RGB'
    bpy.context.scene.render.image_settings.color_depth = '8'
    bpy.context.scene.render.image_settings.file_format = 'PNG'


def _ensure_scene_materials():
    """Apply fallback materials to any mesh objects without materials.

    Mirrors the logic in render_scene.py so anchor renders look
    consistent with per-shot renders.
    """
    from render_scene import _ensure_scene_materials as _esm
    _esm()


def _create_camera(name, location, target, focal_length=35.0):
    """Create a camera aimed at target with the given focal length."""
    cam_data = bpy.data.cameras.new(name + "_data")
    cam_data.lens = focal_length
    cam_data.clip_start = 0.1
    cam_data.clip_end = 100.0

    cam_obj = bpy.data.objects.new(name, cam_data)
    bpy.context.scene.collection.objects.link(cam_obj)

    cam_obj.location = location
    direction = Vector(target) - Vector(location)
    if direction.length > 1e-6:
        cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

    return cam_obj


def _remove_camera(cam_obj):
    """Clean up a temporary camera."""
    cam_data = cam_obj.data
    bpy.data.objects.remove(cam_obj, do_unlink=True)
    bpy.data.cameras.remove(cam_data)


def render_bg_anchors(props_lib_path, set_id, out_dir, force=False):
    """Main entry point: render background anchor images for a set.

    Returns a dict mapping view keys to output file paths.
    """
    print(f"🖼  Rendering background anchors for: {set_id}")

    os.makedirs(out_dir, exist_ok=True)

    # 1. Reset scene
    if reset_scene:
        reset_scene()
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)

    # 2. Load props library and spawn the standing set
    if not AssetLibrary:
        print("  ❌ AssetLibrary not available")
        return {}

    manifest_path = props_lib_path.replace(".blend", ".manifest.json")
    lib = AssetLibrary(
        props_lib_path,
        manifest_path=manifest_path if os.path.exists(manifest_path) else None,
    )

    try:
        set_root = lib.spawn(set_id, f"SET_{set_id}", (0, 0, 0), yaw_deg=0)
        print(f"  ✅ Spawned standing set: {set_id}")
    except Exception as e:
        print(f"  ❌ Failed to spawn standing set: {e}")
        return {}

    bpy.context.view_layer.update()

    # 3. Discover anchor views
    views = _discover_anchor_views(set_root)
    if not views:
        print(f"  ⚠️  No anchor camera snaps found on {set_id}")
        return {}

    print(f"  📷 Found anchor views: {', '.join(sorted(views.keys()))}")

    # 4. Apply materials
    try:
        _ensure_scene_materials()
    except Exception as e:
        print(f"  ⚠️  Material setup skipped: {e}")

    # 5. Setup rendering
    _setup_render()

    # Increase EEVEE shadow pool for standing set lights
    if hasattr(bpy.context.scene, 'eevee'):
        bpy.context.scene.eevee.shadow_pool_size = '1024'

    # 6. Render each view
    output_paths = {}

    for view_key in sorted(views.keys()):
        cam_pos, target_pos, view_focal = views[view_key]

        # Output filename
        if view_key == "establishing":
            out_name = "establishing.png"
        elif view_key.startswith("wall_"):
            wall_dir = view_key[len("wall_"):]
            out_name = f"wall_{wall_dir}.png"
        else:
            out_name = f"{view_key}.png"

        out_path = os.path.join(out_dir, out_name)

        # Skip if exists and not forcing
        if os.path.exists(out_path) and not force:
            print(f"  ⏭  Skipping {view_key} (already exists)")
            output_paths[view_key] = out_path
            continue

        # Create temporary camera (use per-view focal length if set)
        fl = view_focal if view_focal is not None else 35.0
        cam_obj = _create_camera(f"ANCHOR_CAM_{view_key}", cam_pos, target_pos,
                                  focal_length=fl)
        bpy.context.scene.camera = cam_obj
        bpy.context.view_layer.update()

        # Render
        bpy.context.scene.render.filepath = out_path
        bpy.ops.render.render(write_still=True)
        print(f"  ✅ Rendered {view_key} -> {out_name}")

        # Clean up camera
        _remove_camera(cam_obj)
        output_paths[view_key] = out_path

    # 7. Write manifest
    manifest = {
        "set_id": set_id,
        "views": {k: os.path.basename(v) for k, v in output_paths.items()},
    }
    manifest_out = os.path.join(out_dir, "bg_anchors.json")
    with open(manifest_out, 'w') as f:
        json.dump(manifest, f, indent=2)

    print(f"🏁 Background anchors complete: {len(output_paths)} images")
    return output_paths


def _parse_argv():
    import argparse
    if "--" in sys.argv:
        argv = sys.argv[sys.argv.index("--") + 1:]
    else:
        argv = []

    parser = argparse.ArgumentParser(
        description="Render background anchor reference images for a standing set."
    )
    parser.add_argument("--props-library", required=True,
                        help="Path to props_library.blend")
    parser.add_argument("--set-id", required=True,
                        help="Standing set ID (e.g. 'restaurant_main')")
    parser.add_argument("--out-dir", required=True,
                        help="Output directory for anchor images")
    parser.add_argument("--force", action="store_true",
                        help="Regenerate even if images already exist")
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = _parse_argv()
    render_bg_anchors(args.props_library, args.set_id, args.out_dir,
                      force=args.force)
