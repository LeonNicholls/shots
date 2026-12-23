"""blender --background --python _verify_export.py
Builds a character at x=15.3 (like barista's lineup slot), exports, then reads
the GLB POSITION accessors AND root bone node to confirm both are recentered."""
import bpy, sys, os, json, struct

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import character_builder as cb

cb.clear_scene()
spec = {"name": "vtest", "location": (15.3, 0, 0)}
cb.build_character(spec)
cb.export_glb_per_character("/tmp/vglb")

with open("/tmp/vglb/vtest.glb", "rb") as f:
    data = f.read()
ver, length = struct.unpack("<II", data[4:12])
off = 12
J = B = None
while off < length:
    clen, ctype = struct.unpack("<II", data[off:off+8])
    chunk = data[off+8:off+8+clen]
    if ctype == 0x4E4F534A: J = json.loads(chunk)
    elif ctype == 0x004E4942: B = chunk
    off += 8 + clen

print("=== root bone node translation ===")
root_t = None
for n in J["nodes"]:
    if n.get("name") == "root":
        root_t = n.get("translation")
        print("  root:", root_t)

print("=== mesh POSITION x-bounds (should straddle 0, not 15) ===")
xmins, xmaxs = [], []
for m in J["meshes"]:
    for p in m["primitives"]:
        acc = J["accessors"][p["attributes"]["POSITION"]]
        xmins.append(acc["min"][0]); xmaxs.append(acc["max"][0])
mesh_ok = abs(min(xmins)) < 1 and abs(max(xmaxs)) < 1
root_ok = root_t is not None and abs(root_t[0]) < 1
print(f"  overall X: min={min(xmins):.3f}  max={max(xmaxs):.3f}")
print("  mesh centered:", "PASS" if mesh_ok else "FAIL")
print("  root centered:", "PASS" if root_ok else "FAIL")
print("  RESULT:", "PASS (mesh+rig at origin)" if mesh_ok and root_ok else "FAIL")
