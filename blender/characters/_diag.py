"""blender --background --python _diag.py
Print the true object locations and data coords so we stop guessing."""
import bpy, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import character_builder as cb

cb.clear_scene()
cb.build_character({"name": "d", "location": (15.3, 0, 0)})

for o in bpy.data.objects:
    print(f"\nOBJECT {o.name}  type={o.type}")
    print("  .location      :", tuple(round(x,3) for x in o.location))
    print("  matrix_world.tr:", tuple(round(x,3) for x in o.matrix_world.translation))
    print("  parent         :", o.parent.name if o.parent else None)
    if o.type == 'MESH':
        xs = [(o.matrix_world @ v.co).x for v in o.data.vertices]
        lxs = [v.co.x for v in o.data.vertices]
        print(f"  vert WORLD x   : {min(xs):.3f}..{max(xs):.3f}")
        print(f"  vert LOCAL x   : {min(lxs):.3f}..{max(lxs):.3f}")
    if o.type == 'ARMATURE':
        for b in o.data.bones:
            if b.name == 'root':
                print("  root bone head (armature-local):", tuple(round(x,3) for x in b.head_local))
