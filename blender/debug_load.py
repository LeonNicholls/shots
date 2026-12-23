"""
debug_load.py
=============

Diagnostic — figure out what bpy.data.libraries.load is actually
returning in Blender 5.x. Run with the same --rig argument that's
failing.
"""
import bpy
import sys
import os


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
    print(f"exists: {os.path.exists(rig_path)}")
    print()

    print("=== Pre-load object count ===")
    print(f"  bpy.data.objects: {len(bpy.data.objects)}")
    for o in bpy.data.objects:
        print(f"    {o.name}: type={o.type}  pyobj={type(o).__name__}")

    print()
    print("=== Inspecting blend file (without loading) ===")
    with bpy.data.libraries.load(rig_path, link=False) as (src, dst):
        print(f"  src.objects (type={type(src.objects).__name__}):")
        for o in src.objects:
            print(f"    {o!r}  pyobj={type(o).__name__}")
        # Trigger an actual load.
        dst.objects = list(src.objects)
        print(f"  dst.objects after assignment: {dst.objects!r}")

    print()
    print("=== Post-load — what arrived in bpy.data.objects ===")
    for o in bpy.data.objects:
        print(f"  pyobj={type(o).__name__}  name={getattr(o, 'name', '?')}  "
              f"type={getattr(o, 'type', '?')}")

    print()
    print("=== Post-load — looking at dst.objects more carefully ===")
    # In Blender 5.x, dst.objects may now be the loaded objects directly,
    # not the names. Re-check inside a new context to see what it returns.
    print(f"  Trying to access first element directly:")
    try:
        first = list(bpy.data.objects)[0]
        print(f"    {type(first).__name__}: {first!r}")
        print(f"    first.location: {getattr(first, 'location', 'NO ATTR')}")
        print(f"    first.type: {getattr(first, 'type', 'NO ATTR')}")
    except Exception as e:
        print(f"    error: {e}")


if __name__ == "__main__":
    main()
