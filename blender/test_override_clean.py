"""Test clean library override creation on shot_001.blend without orphan warnings."""
import os
import sys
import bpy

base_blend = "output/da9f267e-e68c-4eb3-9bcf-5210a9bab20d/blocking_3d/scene_01/base_scene.blend"
test_shot_blend = "output/da9f267e-e68c-4eb3-9bcf-5210a9bab20d/blocking_3d/scene_01/shot_files/test_clean_shot.blend"

bpy.ops.wm.read_factory_settings(use_empty=True)
abs_base_path = os.path.abspath(base_blend)

# 1. Link Master_Set and Char_* collections
top_cols = ["Master_Set", "Char_LIEUTENANT", "Char_DR_VALENTINE", "Char_CHLOE"]
with bpy.data.libraries.load(abs_base_path, link=True) as (data_from, data_to):
    data_to.collections = [c for c in data_from.collections if c in top_cols]

# 2. Link Master_Set directly into scene collection
for col in data_to.collections:
    if col.name == "Master_Set":
        bpy.context.scene.collection.children.link(col)

# 3. Add collection instances for Char_* and create library overrides
override_empties = []
for col in data_to.collections:
    if col.name.startswith("Char_"):
        bpy.ops.object.collection_instance_add(collection=col.name)
        emp = bpy.context.active_object
        override_empties.append(emp)

bpy.ops.object.select_all(action='DESELECT')
for emp in override_empties:
    emp.select_set(True)
    bpy.context.view_layer.objects.active = emp
    try:
        bpy.ops.object.make_override_library()
    except Exception as e:
        print(f"Error making override: {e}")

# 4. Append cameras directly (link=False) as 100% local objects
with bpy.data.libraries.load(abs_base_path, link=False) as (data_from, data_to):
    data_to.objects = [n for n in data_from.objects if n.startswith("CAM_") or n.endswith("_FP") or n.endswith("_FT")]

for obj in data_to.objects:
    if obj and obj.name not in bpy.context.scene.collection.objects:
        bpy.context.scene.collection.objects.link(obj)

# Save test shot file
bpy.ops.wm.save_as_mainfile(filepath=test_shot_blend)
print(f"Saved {test_shot_blend}")

# Now re-open test shot file and check for warnings/overrides!
print("\n--- RE-OPENING TEST SHOT FILE ---")
bpy.ops.wm.open_mainfile(filepath=test_shot_blend)

print("\n--- OBJECT OVERRIDE STATUS ---")
for o in bpy.data.objects:
    if o.name in ["LIEUTENANT", "DR_VALENTINE", "DR_VALENTINE_seated", "CHLOE"]:
        print(f"Obj: {o.name:25s} | override: {o.override_library} | library: {o.library}")

print("✅ Test complete!")
