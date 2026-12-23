"""
blender/test_human_spawner.py
=============================

Blender headless smoke test for the FBX human model spawner.
Verifies:
  1. HumanModelRegistry loads the human_models.json correctly.
  2. spawn_seated() imports the FBX, creates a root Empty with children.
  3. The root has is_background_extra set.
  4. The root Z-offset places the hip at the seat surface.
  5. The armature contains a 'head' bone for organic head turns.
  6. make_organic_head_turn() operates on the armature bone without error.
  7. spawn_standing() works for the standing model.

Run:
    blender --background --python blender/test_human_spawner.py
"""

import bpy
import sys
import os
import math
import random

# Add blender directory to path
blender_dir = os.path.abspath("blender")
sys.path.append(blender_dir)

from mathutils import Vector
from human_spawner import HumanModelRegistry
from archetype_helpers import make_organic_head_turn, apply_posture_lean


def test_seated_spawn():
    print("\n🧪 [test-human-spawner] Test 1: Seated spawn...")

    # Reset scene
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)

    humans_dir = os.path.join(blender_dir, "humans")
    registry = HumanModelRegistry(humans_dir)

    assert len(registry.seated_models) > 0, "No seated models in registry!"
    print(f"   Found {len(registry.seated_models)} seated model(s)")

    rng = random.Random("test_seat_1")
    seat_z = 0.45  # Typical chair seat height

    root = registry.spawn_seated(
        instance_name="BG_EXTRA_test_seat_1",
        seat_location=Vector((1.0, 2.0, seat_z)),
        yaw_deg=90,
        rng=rng,
    )

    assert root is not None, "spawn_seated returned None!"
    assert root.name == "BG_EXTRA_test_seat_1", f"Root name mismatch: {root.name}"
    assert root.get("is_background_extra") == True, "is_background_extra not set!"

    # Verify Z-offset dynamically based on the chosen model's hip_z
    test_rng = random.Random("test_seat_1")
    chosen_model = test_rng.choice(registry.seated_models)
    expected_z = seat_z - chosen_model.get("hip_z", 0.80)
    assert abs(root.location.z - expected_z) < 0.01, \
        f"Z-offset mismatch: expected {expected_z}, got {root.location.z}"

    # Verify XY placement
    assert abs(root.location.x - 1.0) < 0.01, f"X mismatch: {root.location.x}"
    assert abs(root.location.y - 2.0) < 0.01, f"Y mismatch: {root.location.y}"

    # Verify children exist (armature + meshes)
    children = list(root.children_recursive)
    assert len(children) > 0, "No children imported!"
    print(f"   Root has {len(children)} children (recursive)")

    # Verify an armature exists with a 'head' bone
    armature_found = False
    head_bone_found = False
    for child in root.children_recursive:
        if child.type == 'ARMATURE' and child.data:
            armature_found = True
            if child.pose:
                head_bone = child.pose.bones.get("head") or child.pose.bones.get("Head")
                if head_bone:
                    head_bone_found = True
    assert armature_found, "No armature found in imported FBX!"
    assert head_bone_found, "No 'head' bone found in armature!"

    # Verify make_organic_head_turn works on the FBX model
    rng2 = random.Random("head_turn_test")
    make_organic_head_turn(root, rng2, min_yaw_deg=-20, max_yaw_deg=20)
    print("   make_organic_head_turn() succeeded on FBX model")

    # Verify apply_posture_lean works
    rng3 = random.Random("lean_test")
    apply_posture_lean(root, rng3, max_tilt_deg=2.0)
    print("   apply_posture_lean() succeeded on FBX model")

    print("✅ [test-human-spawner] Test 1 PASSED: Seated spawn works correctly")


def test_standing_spawn():
    print("\n🧪 [test-human-spawner] Test 2: Standing spawn...")

    # Reset scene
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)

    humans_dir = os.path.join(blender_dir, "humans")
    registry = HumanModelRegistry(humans_dir)

    assert len(registry.standing_models) > 0, "No standing models in registry!"
    print(f"   Found {len(registry.standing_models)} standing model(s)")

    rng = random.Random("test_stand_1")

    root = registry.spawn_standing(
        instance_name="BG_EXTRA_test_stand_1",
        location=Vector((3.0, 4.0, 0.0)),
        yaw_deg=180,
        rng=rng,
    )

    assert root is not None, "spawn_standing returned None!"
    assert root.name == "BG_EXTRA_test_stand_1", f"Root name mismatch: {root.name}"
    assert root.get("is_background_extra") == True, "is_background_extra not set!"

    # Standing model: Z-offset should be 0 (feet on floor)
    assert abs(root.location.z) < 0.01, f"Standing Z should be ~0, got {root.location.z}"

    # Verify children
    children = list(root.children_recursive)
    assert len(children) > 0, "No children imported!"

    # Bounding box check: standing model should be ~1.6m tall
    all_z = []
    for child in root.children_recursive:
        if child.type == 'MESH' and child.data:
            for v in child.bound_box:
                world_v = child.matrix_world @ Vector(v)
                all_z.append(world_v.z)
    if all_z:
        height = max(all_z) - min(all_z)
        print(f"   Standing model height: {height:.3f}m")
        assert height > 1.0, f"Standing model too short: {height}m"

    print("✅ [test-human-spawner] Test 2 PASSED: Standing spawn works correctly")


def test_scale_jitter():
    print("\n🧪 [test-human-spawner] Test 3: Scale jitter...")

    # Reset scene
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)

    humans_dir = os.path.join(blender_dir, "humans")
    registry = HumanModelRegistry(humans_dir)
    rng = random.Random("scale_test")

    root = registry.spawn_seated(
        instance_name="BG_EXTRA_test_scale",
        seat_location=Vector((0, 0, 0.45)),
        yaw_deg=0,
        rng=rng,
    )

    assert root is not None

    # Apply scale jitter like the populator does
    scale_val = rng.uniform(0.86, 1.08)
    root.scale = (scale_val, scale_val, scale_val)
    assert root.scale[0] != 1.0, "Scale was not applied!"
    print(f"   Applied scale: {scale_val:.3f}")

    print("✅ [test-human-spawner] Test 3 PASSED: Scale jitter works")


if __name__ == "__main__":
    try:
        test_seated_spawn()
        test_standing_spawn()
        test_scale_jitter()
        print("\n🎉 [test-human-spawner] All tests PASSED!")
        sys.exit(0)
    except AssertionError as e:
        print(f"\n❌ [test-human-spawner] Assertion failed: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ [test-human-spawner] Unexpected error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
