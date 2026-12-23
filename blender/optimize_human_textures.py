"""
Optimize packed textures inside human .blend files for background extras.

Background extras are small in frame (50-100px on a 1080p render), so their
textures don't need full resolution. This script:
  1. Opens each .blend from human_models.json
  2. Downscales any packed texture larger than MAX_TEX_SIZE (preserving aspect ratio)
  3. Purges orphaned data blocks (unused materials, meshes, images)
  4. Saves only if changes were made

Usage:
    blender --background --python blender/optimize_human_textures.py
    blender --background --python blender/optimize_human_textures.py -- --max-size 512
    blender --background --python blender/optimize_human_textures.py -- --dry-run
"""
import bpy
import os
import sys
import json

# --- CLI args (after the "--" separator) ---
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []

MAX_TEX_SIZE = 1024
DRY_RUN = "--dry-run" in argv

for i, arg in enumerate(argv):
    if arg == "--max-size" and i + 1 < len(argv):
        MAX_TEX_SIZE = int(argv[i + 1])

humans_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "humans")
registry_path = os.path.join(humans_dir, "human_models.json")

with open(registry_path) as f:
    registry = json.load(f)

all_models = registry.get("seated", []) + registry.get("standing", [])

total_saved_bytes = 0

for entry in all_models:
    blend_path = os.path.join(humans_dir, entry["file"])
    if not os.path.exists(blend_path):
        print(f"⚠️  Not found: {blend_path}")
        continue

    original_size = os.path.getsize(blend_path)

    print(f"\n{'='*60}")
    print(f"  Processing: {entry['file']} ({original_size / 1024 / 1024:.1f} MB)")
    print(f"{'='*60}")

    bpy.ops.wm.open_mainfile(filepath=blend_path)

    resized_count = 0
    skipped_count = 0

    for img in bpy.data.images:
        if img.source != 'FILE' or img.packed_file is None:
            continue

        w, h = img.size[0], img.size[1]
        if w == 0 or h == 0:
            continue

        max_dim = max(w, h)
        if max_dim <= MAX_TEX_SIZE:
            skipped_count += 1
            continue

        # Calculate new dimensions preserving aspect ratio.
        if w >= h:
            new_w = MAX_TEX_SIZE
            new_h = max(1, int(h * MAX_TEX_SIZE / w))
        else:
            new_h = MAX_TEX_SIZE
            new_w = max(1, int(w * MAX_TEX_SIZE / h))

        print(f"  📐 {img.name}: {w}×{h} → {new_w}×{new_h}")

        if not DRY_RUN:
            # Scale the image in-place (modifies pixel data).
            img.scale(new_w, new_h)
            # Re-pack with the new smaller pixel data.
            img.pack()

        resized_count += 1

    # Purge orphaned data blocks (unused materials, meshes, images, etc.).
    purged = 0
    if not DRY_RUN:
        # Repeat purge until nothing is left (dependencies can chain).
        for _ in range(3):
            result = bpy.ops.outliner.orphans_purge(
                do_local_ids=True, do_linked_ids=False, do_recursive=True
            )
            if result != {'FINISHED'}:
                break
            purged += 1

    if resized_count > 0 or purged > 0:
        if not DRY_RUN:
            bpy.ops.wm.save_mainfile()
            new_size = os.path.getsize(blend_path)
            saved = original_size - new_size
            total_saved_bytes += saved
            print(f"  💾 Saved {entry['file']}: {original_size/1024/1024:.1f} MB → {new_size/1024/1024:.1f} MB (saved {saved/1024/1024:.1f} MB)")
        else:
            print(f"  🔍 [dry-run] Would resize {resized_count} textures, purge orphans")
        print(f"  📐 Resized: {resized_count}, Skipped (already ≤{MAX_TEX_SIZE}px): {skipped_count}")
    else:
        print(f"  ⏭  No changes needed (all {skipped_count} textures already ≤{MAX_TEX_SIZE}px)")

if DRY_RUN:
    print(f"\n🔍 Dry run complete. No files were modified.")
else:
    print(f"\n🏁 Done. Total space saved: {total_saved_bytes / 1024 / 1024:.1f} MB")
