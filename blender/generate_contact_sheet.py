#!/usr/bin/env python3
"""
generate_contact_sheet.py
==========================

After a props_library.blend rebuild, render one 256×144 establishing thumbnail
per standing set and stitch them into a single grid image.

30 seconds of scrolling catches:
  - Missing sets (the registration bug's last line of defense)
  - Broken materials
  - Lighting regressions
  - Doubles as the library's visual catalog

Usage:
    blender --background --factory-startup --python blender/generate_contact_sheet.py -- \\
        --library blender/props_library.blend \\
        --out blender/contact_sheet.png \\
        --cols 6

Without Blender (generates a placeholder from the catalog):
    python3 blender/generate_contact_sheet.py --catalog-only
"""

import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------------------
# Catalog-only mode (no Blender) — generates a text-based summary
# ---------------------------------------------------------------------------

def catalog_only():
    """Generate a text-based contact sheet from the standing set catalog."""
    catalog_path = os.path.join(_HERE, "standing_sets_catalog.json")
    if not os.path.exists(catalog_path):
        print("❌ standing_sets_catalog.json not found. Run generate_set_catalog.py first.")
        sys.exit(1)

    with open(catalog_path, "r") as f:
        catalog = json.load(f)

    sets = catalog.get("sets", {})
    print(f"\n📋 Standing Set Contact Sheet — {len(sets)} sets\n")
    print(f"{'Set ID':<32} {'Dimensions (W×D×H)':>20} {'Zones':>6}")
    print("-" * 62)
    for set_id, meta in sorted(sets.items()):
        dims = meta.get("dimensions_m", [0, 0, 0])
        dim_str = f"{dims[0]:.0f}×{dims[1]:.0f}×{dims[2]:.0f}m"
        zones = len(meta.get("action_zones", []))
        print(f"  {set_id:<30} {dim_str:>20} {zones:>6}")

    print(f"\n✅ {len(sets)} standing sets in catalog")
    missing = _check_manifest_coverage(sets)
    if missing:
        print(f"\n⚠️  {len(missing)} sets in catalog but NOT in props_library manifest:")
        for s in sorted(missing):
            print(f"    - {s}")


def _check_manifest_coverage(catalog_sets: dict) -> set:
    """Check which catalog sets are missing from the props library manifest."""
    manifest_path = os.path.join(_HERE, "props_library.manifest.json")
    if not os.path.exists(manifest_path):
        return set()

    with open(manifest_path, "r") as f:
        manifest = json.load(f)

    manifest_assets = set(manifest.get("assets", {}).keys())
    # Exclude known non-set entries from the catalog (dressing-only items)
    dressing_ids = {"steel_barrel", "wooden_pallet", "tire_stack"}
    catalog_set_ids = set(catalog_sets.keys()) - dressing_ids

    return catalog_set_ids - manifest_assets


# ---------------------------------------------------------------------------
# Blender mode — renders actual thumbnails
# ---------------------------------------------------------------------------

def render_contact_sheet(library_path: str, out_path: str, cols: int = 6,
                         thumb_w: int = 256, thumb_h: int = 144):
    """Render establishing thumbnails for each standing set and stitch into a grid."""
    import bpy

    catalog_path = os.path.join(_HERE, "standing_sets_catalog.json")
    with open(catalog_path, "r") as f:
        catalog = json.load(f)

    sets = catalog.get("sets", {})
    # Exclude dressing-only entries
    dressing_ids = {"steel_barrel", "wooden_pallet", "tire_stack"}
    set_ids = sorted(k for k in sets.keys() if k not in dressing_ids)

    print(f"📷 Rendering contact sheet: {len(set_ids)} sets, {thumb_w}×{thumb_h}px each")

    # Load the props library
    if not os.path.exists(library_path):
        print(f"❌ Library not found: {library_path}")
        sys.exit(1)

    # Open the library blend
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(library_path))

    # Set up render settings for thumbnails
    scene = bpy.context.scene
    scene.render.resolution_x = thumb_w
    scene.render.resolution_y = thumb_h
    scene.render.resolution_percentage = 100
    try:
        scene.render.engine = 'BLENDER_EEVEE'
    except TypeError:
        scene.render.engine = 'BLENDER_EEVEE_NEXT'
    scene.render.image_settings.file_format = 'PNG'

    # Render each set's establishing view
    thumb_dir = os.path.join(os.path.dirname(out_path), ".contact_sheet_thumbs")
    os.makedirs(thumb_dir, exist_ok=True)

    rendered = []
    for set_id in set_ids:
        # Find the set's collection
        coll = bpy.data.collections.get(set_id)
        if coll is None:
            print(f"  ⚠️  Set '{set_id}' not found in library — SKIPPED")
            continue

        # Find anchor_cam_establishing snap
        cam_pos = None
        target_pos = None
        for obj in coll.objects:
            snap_name = obj.get("snap_name", "")
            if snap_name == "anchor_cam_establishing":
                cam_pos = obj.matrix_world.translation.copy()
            elif snap_name == "anchor_target_establishing":
                target_pos = obj.matrix_world.translation.copy()

        if cam_pos is None or target_pos is None:
            print(f"  ⚠️  Set '{set_id}' has no establishing anchors — SKIPPED")
            continue

        # Create temporary camera
        cam_data = bpy.data.cameras.new(f"thumb_cam_{set_id}")
        cam_data.lens = 24
        cam_obj = bpy.data.objects.new(f"thumb_cam_{set_id}", cam_data)
        scene.collection.objects.link(cam_obj)
        cam_obj.location = cam_pos

        # Point camera at target
        from mathutils import Vector
        direction = Vector(target_pos) - Vector(cam_pos)
        cam_obj.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()

        scene.camera = cam_obj

        # Hide all collections except this one
        for c in bpy.data.collections:
            c.hide_render = (c.name != set_id)

        # Render
        thumb_path = os.path.join(thumb_dir, f"{set_id}.png")
        scene.render.filepath = thumb_path
        bpy.ops.render.render(write_still=True)
        rendered.append((set_id, thumb_path))

        # Cleanup camera
        bpy.data.objects.remove(cam_obj)
        bpy.data.cameras.remove(cam_data)

        print(f"  ✅ {set_id}")

    # Stitch thumbnails into a grid using Blender's compositor
    # (or PIL if available)
    if rendered:
        try:
            _stitch_grid(rendered, out_path, cols, thumb_w, thumb_h)
            print(f"\n✅ Contact sheet saved: {out_path} ({len(rendered)} sets)")
        except Exception as e:
            print(f"\n⚠️  Grid stitching failed ({e}), thumbnails saved in: {thumb_dir}")
    else:
        print("\n❌ No sets rendered")


def _stitch_grid(rendered: list, out_path: str, cols: int,
                 thumb_w: int, thumb_h: int):
    """Stitch thumbnail images into a grid using bpy compositing."""
    import bpy

    rows = (len(rendered) + cols - 1) // cols
    grid_w = cols * thumb_w
    grid_h = rows * thumb_h

    # Create a new image for the grid
    grid = bpy.data.images.new("contact_sheet", grid_w, grid_h)
    pixels = [0.0] * (grid_w * grid_h * 4)  # RGBA

    for idx, (set_id, thumb_path) in enumerate(rendered):
        # Load thumbnail
        thumb = bpy.data.images.load(thumb_path)
        thumb_pixels = list(thumb.pixels)

        # Calculate grid position
        col = idx % cols
        row = rows - 1 - (idx // cols)  # Flip Y for top-to-bottom

        # Copy pixels
        for y in range(thumb_h):
            for x in range(thumb_w):
                src_idx = (y * thumb_w + x) * 4
                dst_x = col * thumb_w + x
                dst_y = row * thumb_h + y
                dst_idx = (dst_y * grid_w + dst_x) * 4
                for c in range(4):
                    pixels[dst_idx + c] = thumb_pixels[src_idx + c]

        bpy.data.images.remove(thumb)

    grid.pixels = pixels
    grid.filepath_raw = os.path.abspath(out_path)
    grid.file_format = 'PNG'
    grid.save()
    bpy.data.images.remove(grid)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_argv():
    argv = sys.argv
    args = argv[argv.index("--") + 1:] if "--" in argv else argv[1:]

    library_path = os.path.join(_HERE, "props_library.blend")
    out_path = os.path.join(_HERE, "contact_sheet.png")
    cols = 6
    catalog_mode = False

    i = 0
    while i < len(args):
        if args[i] == "--library":
            library_path = args[i + 1]; i += 2
        elif args[i] == "--out":
            out_path = args[i + 1]; i += 2
        elif args[i] == "--cols":
            cols = int(args[i + 1]); i += 2
        elif args[i] == "--catalog-only":
            catalog_mode = True; i += 1
        else:
            i += 1

    return library_path, out_path, cols, catalog_mode


def main():
    library_path, out_path, cols, catalog_mode = parse_argv()

    if catalog_mode:
        catalog_only()
    else:
        render_contact_sheet(library_path, out_path, cols)


if __name__ == "__main__":
    main()
