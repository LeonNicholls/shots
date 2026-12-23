"""
debug_append.py
===============

Step-by-step replay of pose_retarget.append_character to find where
'tuple' creeps in. Run with --rig <path>.
"""
import bpy
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def parse_argv():
    argv = sys.argv
    args = argv[argv.index("--") + 1:] if "--" in argv else []
    rig = None
    for i, a in enumerate(args):
        if a == "--rig":
            rig = args[i + 1]
    return rig


def main():
    rig_path = os.path.abspath(parse_argv())
    print(f"rig: {rig_path}")

    armature_name = "Armature"

    print("\n--- Step 1: snapshot pre-load object set ---")
    before = set(bpy.data.objects)
    print(f"  before count: {len(before)}")

    print("\n--- Step 2: bpy.data.libraries.load with link=False ---")
    with bpy.data.libraries.load(rig_path, link=False) as (src, dst):
        # In 5.x src.objects is a list of strings.
        names_in_src = list(src.objects)
        print(f"  source object names: {names_in_src}")
        if armature_name not in names_in_src:
            print(f"  '{armature_name}' NOT in source — fallback to all objects")
        dst.objects = names_in_src
        print(f"  dst.objects assigned: {dst.objects}")

    print("\n--- Step 3: snapshot post-load — what's new? ---")
    after = set(bpy.data.objects)
    new_objs_set = after - before
    print(f"  after count: {len(after)}")
    print(f"  new_objs (set, len {len(new_objs_set)}):")
    for i, o in enumerate(new_objs_set):
        print(f"    [{i}] type={type(o).__name__} repr={o!r}")
        if hasattr(o, "name"):
            print(f"        .name = {o.name!r}")
        if hasattr(o, "type"):
            print(f"        .type = {o.type!r}")

    new_objs_list = list(new_objs_set)

    print("\n--- Step 4: link to scene collection ---")
    scene_coll = bpy.context.scene.collection
    for o in new_objs_list:
        try:
            if o.name in scene_coll.objects:
                print(f"  {o.name}: already linked, skipping")
            else:
                scene_coll.objects.link(o)
                print(f"  {o.name}: linked")
        except Exception as e:
            print(f"  {o.name}: link failed — {e}")

    print("\n--- Step 5: find the armature ---")
    candidates = [(i, o) for i, o in enumerate(new_objs_list) if o.type == "ARMATURE"]
    print(f"  candidates: {len(candidates)}")
    for i, o in candidates:
        print(f"    [{i}] {o.name} (startswith '{armature_name}': {o.name.startswith(armature_name)})")

    armature = next((o for o in new_objs_list
                     if o.type == "ARMATURE" and o.name.startswith(armature_name)), None)
    if armature is None:
        armature = next((o for o in new_objs_list if o.type == "ARMATURE"), None)
    print(f"  selected armature: type={type(armature).__name__} repr={armature!r}")

    print("\n--- Step 6: rename and assign location ---")
    if armature is None:
        print("  no armature found — aborting")
        return
    armature.name = "TEST_armature"
    print(f"  renamed: {armature.name}")
    armature.location = (1.0, 2.0, 3.0)
    print(f"  location = {armature.location!r}")
    print("OK")


if __name__ == "__main__":
    main()
