#!/usr/bin/env python3
"""
test_set_builders.py
=====================

Headless Blender test harness for standing set builders. Imports each
registered builder, calls it, and validates structural invariants on
the resulting scene graph — without rendering a single pixel.

Run:
    blender --background --factory-startup --python blender/tests/test_set_builders.py

Or via npm:
    npm run test:sets

Exit codes:
    0 = all tests passed
    1 = one or more tests failed
"""

import os
import sys
import traceback
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_BLENDER_DIR = os.path.dirname(_HERE)
sys.path.insert(0, _BLENDER_DIR)

import bpy
from conftest_blender import discover_set_ids, wipe_scene, init_materials


# ---------------------------------------------------------------------------
# Invariant checks
# ---------------------------------------------------------------------------

def check_no_exception(set_id: str, builder_fn) -> list[str]:
    """Invariant 1: The builder must not raise."""
    errors = []
    try:
        builder_fn()
    except Exception as e:
        errors.append(f"build_{set_id}() raised {type(e).__name__}: {e}")
        traceback.print_exc()
    return errors


def check_floor_exists() -> list[str]:
    """Invariant 2: At least one object with 'floor' in its name."""
    for obj in bpy.data.objects:
        if "floor" in obj.name.lower():
            return []
    return ["No object with 'floor' in its name found"]


def check_action_zones() -> list[str]:
    """Invariant 3: At least one empty named snap_*_zone."""
    for obj in bpy.data.objects:
        if obj.type == "EMPTY" and "zone" in obj.name.lower():
            return []
    return ["No action zone snap point (snap_*_zone) found"]


def check_anchor_cameras() -> list[str]:
    """Invariant 4: At least one empty named snap_anchor_cam_* or anchor_cam_*."""
    for obj in bpy.data.objects:
        name_lower = obj.name.lower()
        if obj.type == "EMPTY" and "anchor_cam" in name_lower:
            return []
    return ["No anchor camera snap point (anchor_cam_*) found"]


def check_materials_assigned() -> list[str]:
    """Invariant 5: No mesh object with zero material slots."""
    unassigned = []
    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        if obj.data is None:
            continue
        if len(obj.data.materials) == 0:
            unassigned.append(obj.name)
    if unassigned:
        # Cap the list to avoid spamming
        sample = unassigned[:5]
        suffix = f" (and {len(unassigned) - 5} more)" if len(unassigned) > 5 else ""
        return [f"Mesh objects with no material: {', '.join(sample)}{suffix}"]
    return []


def check_bounding_box() -> list[str]:
    """Invariant 6: Scene bounding box ≤ 30m in any axis."""
    from mathutils import Vector
    if not bpy.data.objects:
        return ["No objects in scene"]

    min_corner = Vector((float('inf'), float('inf'), float('inf')))
    max_corner = Vector((float('-inf'), float('-inf'), float('-inf')))

    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        for corner in obj.bound_box:
            world_corner = obj.matrix_world @ Vector(corner)
            for i in range(3):
                min_corner[i] = min(min_corner[i], world_corner[i])
                max_corner[i] = max(max_corner[i], world_corner[i])

    if min_corner[0] == float('inf'):
        return []  # No mesh objects, skip

    extent = max_corner - min_corner
    max_axis = max(extent)
    if max_axis > 30.0:
        return [f"Scene bounding box exceeds 30m: {extent.x:.1f} × {extent.y:.1f} × {extent.z:.1f}"]
    return []


def check_orphan_objects() -> list[str]:
    """Invariant 7: Every object is in at least one collection."""
    orphans = []
    for obj in bpy.data.objects:
        if len(obj.users_collection) == 0:
            orphans.append(obj.name)
    if orphans:
        sample = orphans[:5]
        suffix = f" (and {len(orphans) - 5} more)" if len(orphans) > 5 else ""
        return [f"Orphan objects (no collection): {', '.join(sample)}{suffix}"]
    return []


# ---------------------------------------------------------------------------
# Test runner
# ---------------------------------------------------------------------------

ALL_CHECKS = [
    ("floor_exists", check_floor_exists),
    ("action_zones", check_action_zones),
    ("anchor_cameras", check_anchor_cameras),
    ("materials_assigned", check_materials_assigned),
    ("bounding_box", check_bounding_box),
    ("orphan_objects", check_orphan_objects),
]


def run_test_for_set(set_id: str, builder_fn) -> tuple[int, int, list[str]]:
    """Run all invariant checks for a single set builder.
    Returns (passed_count, failed_count, error_messages)."""
    passed = 0
    failed = 0
    errors = []

    # Invariant 1: no exception
    build_errors = check_no_exception(set_id, builder_fn)
    if build_errors:
        # If build fails, skip remaining checks
        return 0, 1, build_errors

    passed += 1  # build succeeded

    # Run remaining invariants
    for check_name, check_fn in ALL_CHECKS:
        check_errors = check_fn()
        if check_errors:
            failed += 1
            for e in check_errors:
                errors.append(f"  [{check_name}] {e}")
        else:
            passed += 1

    return passed, failed, errors


def main():
    print("\n" + "=" * 70)
    print("  Standing Set Builder — Headless Blender Test Harness")
    print("=" * 70 + "\n")

    # Initialize materials once
    print("Initializing material library...")
    init_materials()

    # Discover all set IDs
    set_ids = discover_set_ids()
    print(f"Discovered {len(set_ids)} standing sets to test.\n")

    if not set_ids:
        print("ERROR: No set IDs discovered. Check standing_sets/ directory.")
        sys.exit(1)

    # Import all builders (this triggers @register_set)
    import standing_sets  # noqa: F401
    from registry import get_set_builder

    total_passed = 0
    total_failed = 0
    failed_sets = []

    for i, set_id in enumerate(set_ids, 1):
        print(f"[{i}/{len(set_ids)}] Testing '{set_id}'...", end=" ", flush=True)

        # Clean scene
        wipe_scene()
        init_materials()

        start = time.time()
        try:
            builder_fn = get_set_builder(set_id)
        except KeyError as e:
            print(f"SKIP (builder not found: {e})")
            total_failed += 1
            failed_sets.append((set_id, [str(e)]))
            continue

        passed, failed, errors = run_test_for_set(set_id, builder_fn)
        elapsed = time.time() - start

        total_passed += passed
        total_failed += failed

        if failed == 0:
            print(f"PASS ({passed} checks, {elapsed:.2f}s)")
        else:
            print(f"FAIL ({failed} failures)")
            for e in errors:
                print(f"    {e}")
            failed_sets.append((set_id, errors))

    # Summary
    print("\n" + "=" * 70)
    print(f"  Results: {total_passed} passed, {total_failed} failed, "
          f"{len(set_ids)} sets tested")
    print("=" * 70)

    if failed_sets:
        print(f"\n❌ {len(failed_sets)} set(s) with failures:\n")
        for set_id, errs in failed_sets:
            print(f"  {set_id}:")
            for e in errs:
                print(f"    {e}")
        print()
        sys.exit(1)
    else:
        print("\n✅ All set builders passed structural validation.\n")
        sys.exit(0)


if __name__ == "__main__":
    main()
