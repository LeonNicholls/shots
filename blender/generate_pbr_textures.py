#!/usr/bin/env python3
"""
generate_pbr_textures.py
========================
Downloads and prepares PBR textures for environmental materials from ambientCG.
If downloads fail, generates synthetic fallback textures using Pillow.
"""

import os
import urllib.request
import zipfile
import shutil
import tempfile
from PIL import Image

# Default flat specifications from asset_materials.py for fallbacks
MATERIAL_FALLBACK_SPECS = {
    "RUSTED_METAL_WARM": {"color": (107, 76, 56), "roughness": 0.85, "metallic": True},
    "STEEL_GREY_DARK": {"color": (46, 48, 51), "roughness": 0.45, "metallic": True},
    "STEEL_BLUE_DRUM": {"color": (31, 56, 89), "roughness": 0.55, "metallic": True},
    "METAL_BRUSHED_STEEL": {"color": (166, 166, 168), "roughness": 0.45, "metallic": True},
    "CONCRETE_FLOOR": {"color": (107, 107, 110), "roughness": 0.95, "metallic": False},
    "RUBBER_BLACK": {"color": (10, 10, 10), "roughness": 0.75, "metallic": False},
    "WOOD_PALE": {"color": (158, 122, 82), "roughness": 0.85, "metallic": False},
    "WOOD_MEDIUM": {"color": (107, 71, 46), "roughness": 0.75, "metallic": False},
    "WOOD_DARK": {"color": (46, 26, 15), "roughness": 0.65, "metallic": False},
    "WALL_PAINT_OFF_WHITE": {"color": (217, 212, 204), "roughness": 0.90, "metallic": False},
    "WALL_PAINT_INSTITUTIONAL_GREEN": {"color": (166, 184, 153), "roughness": 0.90, "metallic": False},
    "LINOLEUM_PALE": {"color": (199, 191, 173), "roughness": 0.55, "metallic": False},
    "CARPET_DARK": {"color": (51, 46, 38), "roughness": 1.0, "metallic": False},
    "STONE_COUNTER_LIGHT": {"color": (199, 194, 184), "roughness": 0.30, "metallic": False},
    "FABRIC_NEUTRAL": {"color": (140, 128, 115), "roughness": 0.95, "metallic": False},
    "PLASTIC_BLACK": {"color": (15, 15, 18), "roughness": 0.40, "metallic": False},
    "PAPER_WHITE": {"color": (224, 217, 204), "roughness": 0.95, "metallic": False},
    "CAKE_RED_VELVET": {"color": (140, 20, 20), "roughness": 0.85, "metallic": False},
    "FROSTING_WHITE": {"color": (242, 237, 230), "roughness": 0.60, "metallic": False},
    "WOOD_MAHOGANY": {"color": (64, 23, 15), "roughness": 0.55, "metallic": False},
    "WOOD_WALNUT": {"color": (41, 28, 20), "roughness": 0.60, "metallic": False},
    "WOOD_OAK": {"color": (133, 102, 71), "roughness": 0.70, "metallic": False},
    "LEATHER_BLACK": {"color": (13, 13, 15), "roughness": 0.65, "metallic": False},
    "LEATHER_BROWN": {"color": (64, 38, 20), "roughness": 0.65, "metallic": False},
    "LEATHER_DARK_BROWN": {"color": (38, 20, 13), "roughness": 0.70, "metallic": False},
    "CANVAS_TAN": {"color": (173, 158, 128), "roughness": 0.85, "metallic": False},
    "FABRIC_NAPKIN": {"color": (230, 224, 217), "roughness": 0.95, "metallic": False},
    "CERAMIC_WHITE": {"color": (235, 230, 224), "roughness": 0.25, "metallic": False},
    "MARBLE_BAR_TOP": {"color": (209, 199, 184), "roughness": 0.25, "metallic": False},
    "PAPER_MANILA": {"color": (217, 199, 158), "roughness": 0.90, "metallic": False},
}

AMBIENT_CG_MAPS = {
    "WOOD_DARK": "Wood066",
    "WOOD_MEDIUM": "Wood027",
    "WOOD_PALE": "Wood035",
    "CONCRETE_FLOOR": "Concrete019",
    "CARPET_DARK": "Carpet013",
    "FABRIC_NEUTRAL": "Fabric030",
    "WALL_PAINT_OFF_WHITE": "Plaster001",
    "WALL_PAINT_INSTITUTIONAL_GREEN": "Plaster001", # use plaster as base, apply tint in shader
    "STONE_COUNTER_LIGHT": "Marble009",
    "METAL_BRUSHED_STEEL": "Metal009",
    "LINOLEUM_PALE": "Tiles107",
    "RUSTED_METAL_WARM": "Metal034",
    "STEEL_GREY_DARK": "Metal009",
    "STEEL_BLUE_DRUM": "Paint004",
    "RUBBER_BLACK": "Plastic001",
    "PLASTIC_BLACK": "Plastic001",
    "PAPER_WHITE": "Paper001",
    "CAKE_RED_VELVET": "Sponge001",
    "FROSTING_WHITE": "Plaster001",
    "WOOD_MAHOGANY": "Wood062",
    "WOOD_WALNUT": "Wood051",
    "WOOD_OAK": "Wood015",
    "LEATHER_BLACK": "Leather026",
    "LEATHER_BROWN": "Leather001",
    "LEATHER_DARK_BROWN": "Leather007",
    "CANVAS_TAN": "Fabric014",
    "FABRIC_NAPKIN": "Fabric001",
    "CERAMIC_WHITE": "Porcelain001",
    "MARBLE_BAR_TOP": "Marble012",
    "PAPER_MANILA": "Paper002"
}

def create_fallback_textures(name, out_dir):
    """Generate simple solid color fallback textures using PIL."""
    os.makedirs(out_dir, exist_ok=True)
    spec = MATERIAL_FALLBACK_SPECS.get(name, {"color": (128, 128, 128), "roughness": 0.5, "metallic": False})
    
    # 1. Albedo
    color = spec["color"]
    albedo = Image.new("RGB", (512, 512), color)
    albedo.save(os.path.join(out_dir, "albedo.jpg"), "JPEG")
    
    # 2. Roughness
    r_val = int(spec["roughness"] * 255)
    roughness = Image.new("L", (512, 512), r_val)
    roughness.save(os.path.join(out_dir, "roughness.jpg"), "JPEG")
    
    # 3. Normal (flat normal color: 128, 128, 255)
    normal = Image.new("RGB", (512, 512), (128, 128, 255))
    normal.save(os.path.join(out_dir, "normal.jpg"), "JPEG")
    
    print(f"  [fallback] Generated solid textures for {name} in {out_dir}")

def download_and_extract(name, cg_id, out_dir):
    """Download a 1K texture zip from ambientCG, extract, and rename maps."""
    os.makedirs(out_dir, exist_ok=True)
    
    # Check if we already have files
    if (os.path.exists(os.path.join(out_dir, "albedo.jpg")) and
        os.path.exists(os.path.join(out_dir, "roughness.jpg")) and
        os.path.exists(os.path.join(out_dir, "normal.jpg"))):
        print(f"  [exists] PBR textures for {name} already exist. Skipping.")
        return True

    zip_filename = f"{cg_id}_1K-JPG.zip"
    url = f"https://ambientcg.com/get?file={zip_filename}"
    
    temp_dir = tempfile.mkdtemp()
    zip_path = os.path.join(temp_dir, zip_filename)
    
    try:
        print(f"  Downloading {zip_filename} from ambientCG...")
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=30) as response, open(zip_path, 'wb') as out_file:
            shutil.copyfileobj(response, out_file)
            
        print(f"  Extracting {zip_filename}...")
        with zipfile.ZipFile(zip_path, 'r') as zip_ref:
            zip_ref.extractall(temp_dir)
            
        # Scan extracted files and move/rename
        found_albedo = False
        found_roughness = False
        found_normal = False
        found_ao = False
        
        for f in os.listdir(temp_dir):
            low = f.lower()
            src = os.path.join(temp_dir, f)
            if os.path.isdir(src):
                continue
                
            if "color" in low or "diffuse" in low:
                if name == "CAKE_RED_VELVET":
                    img_temp = Image.open(src).convert('L').convert('RGB')
                    img_temp.save(os.path.join(out_dir, "albedo.jpg"))
                else:
                    shutil.copy2(src, os.path.join(out_dir, "albedo.jpg"))
                found_albedo = True
            elif "roughness" in low:
                shutil.copy2(src, os.path.join(out_dir, "roughness.jpg"))
                found_roughness = True
            elif "normalgl" in low:
                shutil.copy2(src, os.path.join(out_dir, "normal.jpg"))
                found_normal = True
            elif "normal" in low and not found_normal: # fallback if NormalGL not found
                shutil.copy2(src, os.path.join(out_dir, "normal.jpg"))
                found_normal = True
            elif "ambientocclusion" in low or "ao" in low:
                shutil.copy2(src, os.path.join(out_dir, "ao.jpg"))
                found_ao = True
                
        if found_albedo and found_roughness and found_normal:
            print(f"  [ok] Successfully installed ambientCG textures for {name}")
            return True
        else:
            print(f"  [warn] Missing critical maps in downloaded ZIP for {name}. Falling back.")
            return False
            
    except Exception as e:
        print(f"  [error] Failed download/extract for {name} ({e}). Falling back.")
        return False
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)

def main():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    textures_pbr_dir = os.path.join(base_dir, "textures", "pbr")
    os.makedirs(textures_pbr_dir, exist_ok=True)
    
    print("Preparing PBR textures...")
    for name, cg_id in AMBIENT_CG_MAPS.items():
        out_dir = os.path.join(textures_pbr_dir, name.lower())
        success = download_and_extract(name, cg_id, out_dir)
        if not success:
            create_fallback_textures(name, out_dir)

if __name__ == "__main__":
    main()
