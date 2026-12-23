import sys
import os
import json

# Add blender dir to path to find archetype_generator
sys.path.insert(0, os.path.join(os.getcwd(), 'blender'))

# Mock bpy and mathutils before importing archetype_generator
class MockBpy:
    class types:
        class Object: pass
    class data:
        objects = {}
        collections = []
        materials = []
        lights = []
        cameras = []
        meshes = []
        @staticmethod
        def collections_remove(c): pass
    class ops:
        class object:
            @staticmethod
            def select_all(action): pass
            @staticmethod
            def delete(): pass
        class wm:
            @staticmethod
            def save_as_mainfile(filepath): pass

sys.modules['bpy'] = MockBpy

class MockMathutils:
    class Vector:
        def __init__(self, *args): pass
    class Euler:
        def __init__(self, *args): pass

sys.modules['mathutils'] = MockMathutils

def test_load_manifest():
    print("Testing load_manifest...")
    try:
        from archetype_generator import load_manifest
    except ImportError:
        print("FAIL: load_manifest not found in archetype_generator.py")
        sys.exit(1)

    test_manifest = "test_manifest.json"
    data = {"test": "data"}
    with open(test_manifest, "w") as f:
        json.dump(data, f)
    
    try:
        loaded = load_manifest(test_manifest)
        if loaded == data:
            print("SUCCESS: load_manifest loaded correctly.")
        else:
            print(f"FAIL: load_manifest returned {loaded}, expected {data}")
            sys.exit(1)
    except Exception as e:
        print(f"FAIL: load_manifest raised exception: {e}")
        sys.exit(1)
    finally:
        if os.path.exists(test_manifest):
            os.remove(test_manifest)

def test_load_manifest_error_handling():
    from archetype_generator import load_manifest
    print("Testing load_manifest error handling...")
    
    # Case 1: Missing file (should return {})
    loaded = load_manifest("non_existent.json")
    if loaded == {}:
        print("SUCCESS: load_manifest handled missing file correctly.")
    else:
        print(f"FAIL: load_manifest returned {loaded} for missing file.")
        sys.exit(1)
        
    # Case 2: Malformed JSON (should return {})
    test_manifest = "malformed.json"
    with open(test_manifest, "w") as f:
        f.write("{ invalid json")
    
    try:
        loaded = load_manifest(test_manifest)
        if loaded == {}:
             print("SUCCESS: load_manifest handled malformed file correctly.")
        else:
            print(f"FAIL: load_manifest returned {loaded} for malformed file.")
            sys.exit(1)
    except Exception as e:
        print(f"FAIL: load_manifest raised exception for malformed file: {e}")
        sys.exit(1)
    finally:
        if os.path.exists(test_manifest):
            os.remove(test_manifest)

def test_generate_archetype_signature():
    from archetype_generator import generate_archetype
    import inspect
    print("Testing generate_archetype signature...")
    sig = inspect.signature(generate_archetype)
    if 'props_lib' in sig.parameters:
        print("SUCCESS: generate_archetype accepts props_lib.")
    else:
        print(f"FAIL: generate_archetype parameters: {sig.parameters}")
        sys.exit(1)

def test_append_asset_signature():
    from archetype_generator import append_asset
    import inspect
    print("Testing append_asset signature...")
    sig = inspect.signature(append_asset)
    # Expected: (blend_path, asset_id, instance_name)
    if 'blend_path' in sig.parameters and 'asset_id' in sig.parameters:
        print("SUCCESS: append_asset has correct signature.")
    else:
        print(f"FAIL: append_asset parameters: {sig.parameters}")
        sys.exit(1)

if __name__ == "__main__":
    test_load_manifest()
    test_load_manifest_error_handling()
    test_generate_archetype_signature()
    test_append_asset_signature()
