"""Run: blender --background --python _export_test.py
Builds two characters at non-zero X, exports via export_glb_per_character,
then reads back the GLB JSON and prints every node's translation so we can
see exactly what offset (if any) survived into the file."""
import bpy, sys, os, json, struct

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import character_builder as cb

cb.clear_scene()
cb.build_character({"name": "t_origin", "location": (0, 0, 0)})
cb.build_character({"name": "t_far",    "location": (8, 0, 0)})

out = "/tmp/glb_test"
cb.export_glb_per_character(out)

def read_glb_nodes(path):
    with open(path, "rb") as f:
        data = f.read()
    # GLB: 12-byte header, then chunks. First chunk is JSON.
    assert data[:4] == b"glTF"
    json_len = struct.unpack("<I", data[12:16])[0]
    j = json.loads(data[20:20 + json_len])
    return j.get("nodes", [])

for name in ("t_origin", "t_far"):
    p = os.path.join(out, f"{name}.glb")
    print(f"\n=== {name}.glb ===")
    for n in read_glb_nodes(p):
        t = n.get("translation", [0, 0, 0])
        print(f"  node {n.get('name','?'):20s} translation={[round(x,3) for x in t]}")
