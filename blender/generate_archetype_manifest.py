import ast
import json
import os
import sys

def extract_archetypes(archetypes_dir: str) -> dict:
    archetypes = {}
    
    for filename in sorted(os.listdir(archetypes_dir)):
        if not filename.endswith(".py") or filename.startswith("_") or filename == "__init__.py":
            continue
            
        filepath = os.path.join(archetypes_dir, filename)
        with open(filepath, "r", encoding="utf-8") as f:
            try:
                tree = ast.parse(f.read(), filename=filename)
            except Exception as e:
                print(f"❌ Error parsing AST of {filename}: {e}", file=sys.stderr)
                continue
                
        meta = None
        blocking_pattern = None
        
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        if target.id == "META":
                            try:
                                meta = ast.literal_eval(node.value)
                            except Exception as e:
                                print(f"⚠️ Failed to evaluate META in {filename}: {e}", file=sys.stderr)
                        elif target.id == "BLOCKING_PATTERN":
                            try:
                                blocking_pattern = ast.literal_eval(node.value)
                            except Exception as e:
                                print(f"⚠️ Failed to evaluate BLOCKING_PATTERN in {filename}: {e}", file=sys.stderr)
                                
        if meta and "archetype_id" in meta:
            arch_id = meta["archetype_id"]
            archetypes[arch_id] = {
                "archetype_id": arch_id,
                "description": meta.get("description", ""),
                "num_actors": meta.get("num_actors", 0),
                "room_size_m": meta.get("room_size_m", [5.0, 5.0, 3.0]),
                "lighting_preset": meta.get("lighting_preset", "cool_naturalistic"),
                "zone_requirements": blocking_pattern.get("zone_requirements", []) if blocking_pattern else [],
                "hero_prop_surfaces": blocking_pattern.get("hero_prop_surfaces", []) if blocking_pattern else [],
            }
            print(f"✅ Extracted archetype: {arch_id}")
        else:
            print(f"⚠️ No META found or missing archetype_id in {filename}")
            
    return archetypes

def main():
    here = os.path.dirname(os.path.abspath(__file__))
    archetypes_dir = os.path.join(here, "archetypes")
    manifest_path = os.path.join(here, "archetype_manifest.json")
    
    if not os.path.isdir(archetypes_dir):
        # Maybe run from workspace root
        archetypes_dir = os.path.abspath(os.path.join("blender", "archetypes"))
        manifest_path = os.path.abspath(os.path.join("blender", "archetype_manifest.json"))
        
    print(f"Scanning archetypes in: {archetypes_dir}")
    manifest = extract_archetypes(archetypes_dir)
    
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
        
    print(f"🎉 Wrote {manifest_path} with {len(manifest)} archetypes.")

if __name__ == "__main__":
    main()
