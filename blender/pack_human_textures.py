"""
Pack all external image textures into human .blend files so they're self-contained.

Usage:
    blender --background --python blender/pack_human_textures.py
    blender --background --python blender/pack_human_textures.py -- --force
"""
import bpy
import os
import sys
import json

# --- CLI args (after the "--" separator) ---
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
FORCE_REPACK = "--force" in argv

humans_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "humans")
registry_path = os.path.join(humans_dir, "human_models.json")

# Known MPFB data roots to search for textures
MPFB_SEARCH_ROOTS = [
    os.path.expanduser("~/.config/blender"),
    "/media/leon/oldlarge/.config/blender",
]

def find_texture_file(img):
    """Try to locate the texture file on disk using multiple strategies."""
    # Strategy 1: absolute filepath as-is
    fpath = bpy.path.abspath(img.filepath)
    if os.path.exists(fpath):
        return fpath

    # Strategy 2: extract the relative path inside mpfb/data/ and search known roots
    raw = img.filepath.replace("\\", "/")
    mpfb_marker = "mpfb/data/"
    idx = raw.find(mpfb_marker)
    if idx >= 0:
        rel = raw[idx:]  # e.g. "mpfb/data/skins/young_caucasian_female2/xxx.png"
        for root in MPFB_SEARCH_ROOTS:
            for ver_dir in sorted(os.listdir(root)) if os.path.isdir(root) else []:
                candidate = os.path.join(root, ver_dir, "extensions", ".user", "blender_org", rel)
                if os.path.exists(candidate):
                    return candidate

    # Strategy 3: search by filename in all MPFB roots
    basename = os.path.basename(raw)
    for root in MPFB_SEARCH_ROOTS:
        if not os.path.isdir(root):
            continue
        for dirpath, _, filenames in os.walk(root):
            if basename in filenames:
                return os.path.join(dirpath, basename)

    return None


with open(registry_path) as f:
    registry = json.load(f)

all_models = registry.get("seated", []) + registry.get("standing", [])

for entry in all_models:
    blend_path = os.path.join(humans_dir, entry["file"])
    if not os.path.exists(blend_path):
        print(f"⚠️  Not found: {blend_path}")
        continue

    print(f"\n{'='*60}")
    print(f"  Processing: {entry['file']}")
    print(f"{'='*60}")

    bpy.ops.wm.open_mainfile(filepath=blend_path)

    packed_count = 0
    newly_packed = 0
    failed_count = 0
    for img in bpy.data.images:
        if img.source != 'FILE':
            continue
        if img.packed_file is not None and not FORCE_REPACK:
            print(f"  ✅ Already packed: {img.name}")
            packed_count += 1
            continue
        if img.packed_file is not None and FORCE_REPACK:
            # Unpack first so we can re-resolve and re-pack from source.
            img.unpack(method='USE_ORIGINAL')
            print(f"  🔄 Unpacked for re-pack: {img.name}")

        found_path = find_texture_file(img)
        if found_path:
            try:
                img.filepath = found_path
                img.reload()
                img.pack()
                packed_count += 1
                newly_packed += 1
                print(f"  📦 Packed: {img.name} ({os.path.basename(found_path)})")
            except Exception as e:
                failed_count += 1
                print(f"  ❌ Failed to pack {img.name}: {e}")
        else:
            failed_count += 1
            print(f"  ❌ Not found anywhere: {img.name} (original: {img.filepath})")

    if newly_packed > 0:
        bpy.ops.wm.save_mainfile()
        print(f"\n  💾 Saved {entry['file']} with {newly_packed} newly packed textures ({packed_count} total)")
    else:
        print(f"\n  ⏭  Skipped save for {entry['file']} (all {packed_count} textures already packed)")

    if failed_count > 0:
        print(f"  ⚠️  {failed_count} textures could not be packed")

print("\n🏁 Done.")
