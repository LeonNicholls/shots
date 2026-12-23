"""blender --background --python _verify2.py
Reproduce the REAL export path: build all characters from the spec, export GLBs,
then check barista.glb (a late lineup slot, big offset) for mesh+rig at origin."""
import bpy, sys, os, json, struct

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import character_builder as cb

cb.build_from_json("characters.json")           # full lineup, like the real run
cb.export_glb_per_character("/tmp/v2glb")

def check(name):
    with open(f"/tmp/v2glb/{name}.glb","rb") as f: data=f.read()
    _,length = struct.unpack("<II", data[4:12]); off=12; J=None
    while off<length:
        clen,ctype = struct.unpack("<II", data[off:off+8])
        ch=data[off+8:off+8+clen]
        if ctype==0x4E4F534A: J=json.loads(ch)
        off+=8+clen
    root_t=None
    for n in J["nodes"]:
        if n.get("name")=="root": root_t=n.get("translation")
    xs=[]
    for m in J["meshes"]:
        for p in m["primitives"]:
            a=J["accessors"][p["attributes"]["POSITION"]]
            xs.append(a["min"][0]); xs.append(a["max"][0])
    mesh_ok = max(abs(min(xs)),abs(max(xs))) < 1
    root_ok = root_t is not None and abs(root_t[0])<1
    print(f"{name:14s} mesh_x[{min(xs):.2f},{max(xs):.2f}] root_x={root_t[0] if root_t else '?':.2f} "
          f"-> {'PASS' if mesh_ok and root_ok else 'FAIL'}")

for n in ("barista","officer_rivera","fisherman","surveyor"):
    check(n)
