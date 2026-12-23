import bpy
import sys
import os

# Add blender/ to path
sys.path.append(os.path.abspath('blender'))

from asset_loader import AssetLibrary

def verify_asset_loader():
    blend_path = "blender/props_library.blend"
    manifest_path = "blender/props_library.manifest.json"
    
    print(f"Loading library from {blend_path}")
    lib = AssetLibrary(blend_path, manifest_path=manifest_path)
    
    print(f"Available assets: {len(lib.available)}")
    print(f"First 5: {lib.available[:5]}")
    
    # Verify manifest data is loaded
    if lib.asset_data:
        print("[ok] Manifest data loaded")
    else:
        print("[error] Manifest data NOT loaded")
        return False

    # Test spawn with known asset (headless doesn't actually load unless we run in blender)
    # But we can check if it attempts to load or falls back.
    
    # For manual verification, we should run this inside Blender.
    
    return True

if __name__ == "__main__":
    if verify_asset_loader():
        print("Asset Loader Verification: SUCCESS")
    else:
        print("Asset Loader Verification: FAILED")
        sys.exit(1)
