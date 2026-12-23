import os
import json
import math

try:
    import bpy
    import mathutils
except ImportError:
    bpy = None
    mathutils = None


def classify_asset(filename, description):
    """
    Derive default category and tags for an asset based on filename and description keywords.
    """
    desc_lower = description.lower()
    file_lower = filename.lower()

    category = "prop"
    tags = [t for t in desc_lower.replace(",", "").split() if len(t) > 2]

    words = set(desc_lower.replace(",", " ").replace("_", " ").replace("-", " ").replace(".", " ").split())
    file_words = set(file_lower.replace(",", " ").replace("_", " ").replace("-", " ").replace(".", " ").split())
    all_words = words.union(file_words)

    def matches_any(keywords, substrings=()):
        if any(w in all_words for w in keywords):
            return True
        if any(any(sub in w for sub in substrings) for w in all_words):
            return True
        return False

    if matches_any(["car", "pickup", "sedan", "suv", "minivan", "wagon", "coupe", "cruiser", "van", "truck", "bus", "ambulance", "taxi", "police"]):
        category = "vehicle"
    elif matches_any(["chair", "stool", "sofa", "couch", "armchair"], ["chair", "sofa", "couch", "stool"]):
        category = "seating"
    elif matches_any(["table", "desk"]):
        category = "table"
    elif matches_any(["dresser", "bookshelf", "cabinet", "shelves", "drawers", "stand"]):
        category = "storage"
    elif matches_any(["lamp", "candle", "lantern", "candlestick", "votive", "sconce"]):
        category = "lighting"
    elif matches_any(["bed"]):
        category = "bed"
    elif matches_any(["cup", "mug", "saucer", "plate", "glass", "carafe", "pitcher", "tray", "platter", "coaster", "decanter"]):
        category = "dinnerware"
    elif matches_any(["fork", "knife", "spoon"]):
        category = "cutlery"
    elif matches_any(["cake", "slice", "carton"]):
        category = "food"
    elif matches_any(["pan", "pot", "kettle"]):
        category = "kitchenware"
    elif matches_any(["computer", "laptop", "tv", "machine", "clock", "phone", "microphone", "headphones", "mixer", "radio", "monitor", "speaker"]):
        category = "electronics"
    elif matches_any(["bin", "mirror", "case", "ashtray", "paperweight"]):
        category = "decor"

    tags.append(category)
    tags = sorted(list(set(tags)))
    return category, tags


def merge_entry(existing_entry, filename, description, dimensions):
    """
    Merge an asset's data, preserving manual edits from existing_entry (e.g. category,
    tags, description, custom fields) while updating dimensions_m from the .glb file.
    If existing_entry is None, derives default category and tags.

    Returns:
        tuple (entry_dict, is_preserved_bool)
    """
    if existing_entry is not None:
        merged = dict(existing_entry)
        # Always update dimensions_m from the GLB geometry
        merged["dimensions_m"] = dimensions
        # Ensure filename casing is canonical
        merged["filename"] = filename
        if not merged.get("description") and description:
            merged["description"] = description
        if not merged.get("category"):
            default_cat, _ = classify_asset(filename, merged.get("description", description))
            merged["category"] = default_cat
        if not merged.get("tags"):
            _, default_tags = classify_asset(filename, merged.get("description", description))
            merged["tags"] = default_tags
        return merged, True
    else:
        default_cat, default_tags = classify_asset(filename, description)
        new_entry = {
            "filename": filename,
            "description": description,
            "category": default_cat,
            "tags": default_tags,
            "dimensions_m": dimensions,
        }
        return new_entry, False


def load_existing_catalog(catalog_path):
    """
    Load existing catalog from JSON file. Returns a dict mapping lower-case filename
    to the entry dict.
    """
    existing_catalog = {}
    if os.path.exists(catalog_path):
        try:
            with open(catalog_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            for item in data.get("assets", []):
                fn = item.get("filename", "")
                if fn:
                    existing_catalog[fn.lower()] = item
        except Exception as e:
            print(f"Warning: Could not read existing catalog {catalog_path}: {e}")
    return existing_catalog


def parse_assets_txt(assets_txt_path):
    """
    Parse assets.txt lines into a list of (filename, description) tuples.
    """
    entries = []
    if not os.path.exists(assets_txt_path):
        return entries
    with open(assets_txt_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or ":" not in line:
                continue
            parts = line.split(":", 1)
            filename_part = parts[0].strip()
            description = parts[1].strip()

            if not filename_part.endswith(".glb"):
                filename = filename_part + ".glb"
            else:
                filename = filename_part

            entries.append((filename, description))
    return entries


def measure_dimensions_bpy(glb_path):
    """
    Import GLB into Blender headlessly, calculate scale-preserving bounding box dimensions
    in Blender's upright (+Z Up) space with horizontal yaw un-rotated, returning [width, depth, height].
    """
    # Clear existing scene
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete(use_global=False)
    for block in (bpy.data.meshes, bpy.data.materials, bpy.data.images, bpy.data.objects):
        for item in list(block):
            block.remove(item)

    # Import GLB
    bpy.ops.import_scene.gltf(filepath=glb_path)

    # Find all objects in the imported scene
    bpy.context.view_layer.update()
    new_objs = [obj for obj in bpy.data.objects]
    if not new_objs:
        return [0.0, 0.0, 0.0]

    roots = [obj for obj in new_objs if obj.parent is None]
    root_obj = roots[0] if roots else new_objs[0]

    mesh_objs = [obj for obj in new_objs if obj.type == 'MESH']
    if not mesh_objs:
        return [0.0, 0.0, 0.0]

    # In Blender, +Z is Up. The glTF importer converts glTF's +Y Up to Blender's +Z Up.
    # To prevent yaw-rotated models from returning inflated horizontal bounds,
    # un-yaw the horizontal coordinates around the Z-axis while keeping Z (height) upright.
    M_rot = root_obj.matrix_world.to_3x3()
    v_x = M_rot @ mathutils.Vector((1.0, 0.0, 0.0))
    if abs(v_x.x) > 1e-5 or abs(v_x.y) > 1e-5:
        yaw = math.atan2(v_x.y, v_x.x)
    else:
        v_y = M_rot @ mathutils.Vector((0.0, 1.0, 0.0))
        if abs(v_y.x) > 1e-5 or abs(v_y.y) > 1e-5:
            yaw = math.atan2(v_y.y, v_y.x) - math.pi / 2.0
        else:
            yaw = 0.0

    R_unyaw = mathutils.Matrix.Rotation(-yaw, 4, 'Z')

    min_x = min_y = min_z = float('inf')
    max_x = max_y = max_z = float('-inf')

    for obj in mesh_objs:
        for vertex in obj.bound_box:
            w_vert = obj.matrix_world @ mathutils.Vector(vertex)
            p_rot = R_unyaw @ w_vert
            min_x = min(min_x, p_rot.x)
            min_y = min(min_y, p_rot.y)
            min_z = min(min_z, p_rot.z)
            max_x = max(max_x, p_rot.x)
            max_y = max(max_y, p_rot.y)
            max_z = max(max_z, p_rot.z)

    width = max_x - min_x
    depth = max_y - min_y
    height = max_z - min_z
    return [round(width, 3), round(depth, 3), round(height, 3)]


def main():
    if bpy is None:
        print("Error: bpy is not available. Please run this script through Blender:")
        print("  blender -b -P blender/assets/generate_catalog.py")
        return

    # Paths resolved dynamically relative to this script
    assets_dir = os.path.dirname(os.path.abspath(__file__))
    workspace_dir = os.path.abspath(os.path.join(assets_dir, "..", ".."))
    assets_txt_path = os.path.join(assets_dir, "assets.txt")
    output_json_path = os.path.join(assets_dir, "asset_catalog.json")
    recommended_json_path = os.path.join(assets_dir, "recommended_assets.json")

    if not os.path.exists(assets_txt_path):
        print(f"Error: {assets_txt_path} not found.")
        return

    # Load existing catalog to preserve manual edits
    existing_catalog = load_existing_catalog(output_json_path)
    if existing_catalog:
        print(f"Loaded existing catalog with {len(existing_catalog)} assets from {output_json_path}")

    # Parse assets.txt
    entries = parse_assets_txt(assets_txt_path)

    # Retain any existing catalog items with GLB files on disk not explicitly in assets.txt
    known_filenames = {fn.lower() for fn, _ in entries}
    for key, old_item in existing_catalog.items():
        if key not in known_filenames:
            fn = old_item.get("filename", "")
            if fn and os.path.exists(os.path.join(assets_dir, fn)):
                entries.append((fn, old_item.get("description", "")))
                known_filenames.add(key)

    catalog_entries = []
    processed_filenames = set()
    preserved_count = 0
    new_count = 0

    # Process each asset in Blender to extract dimensions
    for filename, description in entries:
        file_lower = filename.lower()
        if file_lower in processed_filenames:
            continue
        processed_filenames.add(file_lower)

        glb_path = os.path.join(assets_dir, filename)
        if not os.path.exists(glb_path):
            print(f"Warning: GLB file {glb_path} does not exist.")
            continue

        try:
            dimensions = measure_dimensions_bpy(glb_path)
        except Exception as e:
            print(f"Error measuring {filename}: {e}")
            continue

        existing_entry = existing_catalog.get(file_lower)
        merged_entry, is_preserved = merge_entry(existing_entry, filename, description, dimensions)
        catalog_entries.append(merged_entry)
        if is_preserved:
            preserved_count += 1
        else:
            new_count += 1

    # Save catalog as JSON
    with open(output_json_path, "w", encoding="utf-8") as f:
        json.dump({"assets": catalog_entries}, f, indent=2)

    print(f"Catalog successfully written to {output_json_path} with {len(catalog_entries)} entries "
          f"({preserved_count} preserved from existing catalog, {new_count} newly added).")

    # Check recommended assets status
    if os.path.exists(recommended_json_path):
        try:
            with open(recommended_json_path, "r", encoding="utf-8") as rf:
                rec_data = json.load(rf)
            rec_targets = rec_data.get("target_assets", [])
            catalog_files = {e["filename"].lower() for e in catalog_entries}
            catalog_bases = {e["filename"].replace(".glb", "").lower() for e in catalog_entries}
            fulfilled = [
                t for t in rec_targets
                if t.get("target_filename", "").lower() in catalog_files or t.get("id", "").lower() in catalog_bases
            ]
            pending = [t for t in rec_targets if t not in fulfilled]
            print(f"Recommended Assets Status: {len(fulfilled)}/{len(rec_targets)} fulfilled, {len(pending)} pending acquisition/authoring.")
        except Exception as e:
            print(f"Note: Could not check recommended assets: {e}")


if __name__ == "__main__":
    main()
