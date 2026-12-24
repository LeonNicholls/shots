"""Unit and integration tests for desk-chair orientation and ergonomic validator rule.

Tests:
1. Desk properly facing operator chair passes with 0 warnings.
2. Inverted desk (modesty panel facing chair) triggers DESK_CHAIR_FACING_WARNING and auto-corrects.
3. Inverted operator chair triggers CHAIR_FACING_WARNING and auto-corrects.
4. Visitor chair on operator/drawer side triggers VISITOR_SEATING_WARNING.
5. Catalog asset desk inherits directional and desk metadata and participates in validation.
6. Universal scene integrity gate incorporates desk-chair validation cleanly.
"""

import os
import sys
import unittest
import subprocess
import shutil

GENERATOR_DIR = os.path.dirname(os.path.abspath(__file__))
if GENERATOR_DIR not in sys.path:
    sys.path.insert(0, GENERATOR_DIR)

from finalize import get_blender_path


class TestDeskChairValidator(unittest.TestCase):
    """Tests the desk-chair validator rule via headless Blender."""

    def test_desk_chair_validator_in_blender(self):
        blender_path = get_blender_path()
        if not blender_path or (not shutil.which(blender_path) and not os.path.exists(blender_path)):
            self.skipTest(f"Blender executable not found at '{blender_path}'.")

        test_code = r"""
import bpy
import sys
import os
import math
import mathutils

lib_dir = os.path.dirname(os.path.abspath(__file__))
if lib_dir not in sys.path:
    sys.path.insert(0, lib_dir)

from scene_lib import (
    reset_scene, setup_collections, add_executive_desk,
    import_glb_asset, validate_desk_chair_facing, validate_scene_integrity,
    validate_office_layout, add_empty, cube, get_object_bottom_z
)

# -------------------------------------------------------------------------
# Test 1: Desk properly facing operator chair -> 0 warnings
# -------------------------------------------------------------------------
reset_scene()
cols = setup_collections()
desk = add_executive_desk("Test_Desk_1", (0.0, 0.0, 0.0), rotation_z=0.0, coll=cols["04_Furniture"])
chair = import_glb_asset("office_chair.glb", "Captain_Chair_1", (0.0, -0.8, 0.0), rotation_z=180.0, collection_name="04_Furniture")

bpy.context.view_layer.update()
warnings = validate_desk_chair_facing(auto_correct=False)
assert len(warnings) == 0, f"Expected 0 warnings for correctly oriented desk, got: {warnings}"
print("TEST 1 PASSED: Correctly oriented desk produces 0 warnings.")

# -------------------------------------------------------------------------
# Test 2: Inverted desk (modesty panel facing chair) triggers warning and auto-corrects
# -------------------------------------------------------------------------
reset_scene()
cols = setup_collections()
# Inverted: rotation_z = 180.0 turns operator face -Y toward +Y (away from chair at -Y)
desk = add_executive_desk("Test_Desk_2", (0.0, 0.0, 0.0), rotation_z=180.0, coll=cols["04_Furniture"])
chair = import_glb_asset("office_chair.glb", "Captain_Chair_2", (0.0, -0.8, 0.0), rotation_z=180.0, collection_name="04_Furniture")

bpy.context.view_layer.update()
warnings_no_fix = validate_desk_chair_facing(auto_correct=False)
assert len(warnings_no_fix) == 1, f"Expected 1 warning for inverted desk, got: {warnings_no_fix}"
assert "DESK_CHAIR_FACING_WARNING" in warnings_no_fix[0], f"Expected DESK_CHAIR_FACING_WARNING, got: {warnings_no_fix[0]}"

# Now run with auto_correct=True
warnings_fixed = validate_desk_chair_facing(auto_correct=True)
assert len(warnings_fixed) == 1
assert "AUTO-CORRECTED" in warnings_fixed[0]

# After auto-correction, re-auditing should produce 0 warnings
bpy.context.view_layer.update()
warnings_after = validate_desk_chair_facing(auto_correct=False)
assert len(warnings_after) == 0, f"Expected 0 warnings after auto-correction, got: {warnings_after}"

# Desk rotation should now be approximately 0 degrees
deg_z = abs(math.degrees(desk.rotation_euler.z)) % 360
assert deg_z < 5.0 or deg_z > 355.0, f"Desk yaw after auto-correction should be ~0 deg, got {deg_z} deg"
print("TEST 2 PASSED: Inverted desk detected and auto-corrected.")

# -------------------------------------------------------------------------
# Test 3: Inverted operator chair triggers warning and auto-corrects
# -------------------------------------------------------------------------
reset_scene()
cols = setup_collections()
desk = add_executive_desk("Test_Desk_3", (0.0, 0.0, 0.0), rotation_z=0.0, coll=cols["04_Furniture"])
# Chair facing South (rotation_z=0.0 means -Y faces -Y away from desk)
chair = import_glb_asset("office_chair.glb", "Captain_Chair_3", (0.0, -0.8, 0.0), rotation_z=0.0, collection_name="04_Furniture")

bpy.context.view_layer.update()
c_warnings = validate_desk_chair_facing(auto_correct=False)
assert len(c_warnings) == 1, f"Expected 1 warning for inverted chair, got: {c_warnings}"
assert "CHAIR_FACING_WARNING" in c_warnings[0]

# Auto-correct chair
c_warnings_fix = validate_desk_chair_facing(auto_correct=True)
assert "AUTO-CORRECTED" in c_warnings_fix[0]

bpy.context.view_layer.update()
c_warnings_after = validate_desk_chair_facing(auto_correct=False)
assert len(c_warnings_after) == 0, f"Expected 0 warnings after chair auto-correction, got: {c_warnings_after}"
print("TEST 3 PASSED: Inverted chair detected and auto-corrected.")

# -------------------------------------------------------------------------
# Test 4: Visitor chair on operator/drawer side triggers warning
# -------------------------------------------------------------------------
reset_scene()
cols = setup_collections()
desk = add_executive_desk("Test_Desk_4", (0.0, 0.0, 0.0), rotation_z=0.0, coll=cols["04_Furniture"])
chair = import_glb_asset("office_chair.glb", "Captain_Chair_4", (0.0, -0.8, 0.0), rotation_z=180.0, collection_name="04_Furniture")
# Visitor chair placed on South side (same as operator chair)
vis_chair = import_glb_asset("dark_wood_chair.glb", "Visitor_Chair_Bad", (0.6, -0.8, 0.0), rotation_z=180.0, collection_name="04_Furniture")

bpy.context.view_layer.update()
v_warnings = validate_desk_chair_facing(auto_correct=False)
assert any("VISITOR_SEATING_WARNING" in w for w in v_warnings), f"Expected VISITOR_SEATING_WARNING, got: {v_warnings}"
print("TEST 4 PASSED: Visitor chair on drawer side caught.")

# -------------------------------------------------------------------------
# Test 5: Catalog asset desk metadata tagging & validation
# -------------------------------------------------------------------------
reset_scene()
cols = setup_collections()
asset_desk = import_glb_asset("executive_desk.glb", "Catalog_Desk", (0.0, 0.0, 0.0), rotation_z=180.0, collection_name="04_Furniture")
assert asset_desk.get("is_desk") == True, "Catalog desk must have is_desk=True"
assert asset_desk.get("directional") == True, "Catalog desk must have directional=True"
assert asset_desk.get("operator_face") == "-Y", "Catalog desk must have operator_face=-Y"

chair_5 = import_glb_asset("office_chair.glb", "Executive_Office_Chair", (0.0, -0.9, 0.0), rotation_z=180.0, collection_name="04_Furniture")
bpy.context.view_layer.update()

cat_warnings = validate_desk_chair_facing(auto_correct=True)
assert any("DESK_CHAIR_FACING_WARNING" in w for w in cat_warnings), f"Expected warning for inverted catalog desk, got: {cat_warnings}"
assert any("AUTO-CORRECTED" in w for w in cat_warnings)

bpy.context.view_layer.update()
cat_clean = validate_desk_chair_facing(auto_correct=False)
assert len(cat_clean) == 0, f"Expected 0 warnings for catalog desk after auto-correct, got: {cat_clean}"
print("TEST 5 PASSED: Catalog asset desk correctly tagged and audited.")

# -------------------------------------------------------------------------
# Test 6: Universal scene integrity validator integration
# -------------------------------------------------------------------------
reset_scene()
cols = setup_collections()
# Add a minimal room floor
mesh = bpy.data.meshes.new("FloorMesh")
floor_obj = bpy.data.objects.new("Floor", mesh)
cols["01_Shell"].objects.link(floor_obj)
import bmesh
bm = bmesh.new()
bmesh.ops.create_cube(bm, size=10.0)
bm.to_mesh(mesh)
bm.free()

desk_6 = add_executive_desk("Executive_Desk_6", (0.0, 0.0, 0.0), rotation_z=180.0, coll=cols["04_Furniture"])
chair_6 = import_glb_asset("office_chair.glb", "Task_Chair_6", (0.0, -0.8, 0.0), rotation_z=180.0, collection_name="04_Furniture")

integrity_warnings, bounds = validate_scene_integrity(min_z_floor=0.0)
assert any("DESK_CHAIR_FACING_WARNING" in w for w in integrity_warnings), "Scene integrity audit must include desk-chair checks"
print("TEST 6 PASSED: validate_scene_integrity incorporates desk-chair validation.")

print("\nALL 6 DESK-CHAIR VALIDATOR TESTS PASSED SUCCESSFULLY!")
# -------------------------------------------------------------------------
# Test 7: Visitor chair flanking desk triggers VISITOR_SEATING_FLANK_WARNING and auto-corrects
# -------------------------------------------------------------------------
reset_scene()
cols = setup_collections()
desk_7 = add_executive_desk("Test_Desk_7", (0.0, 0.0, 0.0), rotation_z=0.0, coll=cols["04_Furniture"])
chair_7 = import_glb_asset("office_chair.glb", "Captain_Chair_7", (0.0, -0.8, 0.0), rotation_z=180.0, collection_name="04_Furniture")
# Visitor chairs placed on East/West side flanks:
vis_w = import_glb_asset("dark_wood_chair.glb", "Visitor_Chair_W", (-1.4, 0.0, 0.0), rotation_z=90.0, collection_name="04_Furniture")
vis_e = import_glb_asset("dark_wood_chair.glb", "Visitor_Chair_E", (1.4, 0.0, 0.0), rotation_z=270.0, collection_name="04_Furniture")

bpy.context.view_layer.update()
flank_warns = validate_desk_chair_facing(auto_correct=False)
assert any("VISITOR_SEATING_FLANK_WARNING" in w for w in flank_warns), f"Expected flank warning, got: {flank_warns}"

# Auto-correct flanking chairs
fixed_warns = validate_desk_chair_facing(auto_correct=True)
assert any("AUTO-CORRECTED visitor chair" in w for w in fixed_warns)

bpy.context.view_layer.update()
# In desk local space, visitor chairs should now be at Y > 0.5 (front of desk)
assert vis_w.location.y > 0.5, f"Expected visitor chair W to be moved in front of desk, got Y={vis_w.location.y}"
assert vis_e.location.y > 0.5, f"Expected visitor chair E to be moved in front of desk, got Y={vis_e.location.y}"
print("TEST 7 PASSED: Flanking visitor chairs detected and auto-corrected to front of desk.")

# -------------------------------------------------------------------------
# Test 8: Command position check (chair with back to entrance door)
# -------------------------------------------------------------------------
reset_scene()
cols = setup_collections()
# Entrance door marker on South wall
door = add_empty("Door_Entrance", (0.0, -2.5, 0.0), coll=cols["02_Architecture"])

# Desk at Y=0, Captain chair at Y=0.8 (North) facing away from door (facing North = 180 deg)
desk_8 = add_executive_desk("Test_Desk_8", (0.0, 0.0, 0.0), rotation_z=0.0, coll=cols["04_Furniture"])
chair_8 = import_glb_asset("office_chair.glb", "Captain_Chair_8", (0.0, 0.8, 0.0), rotation_z=180.0, collection_name="04_Furniture")

bpy.context.view_layer.update()
cmd_warns = validate_desk_chair_facing(auto_correct=False)
assert any("COMMAND_POSITION_WARNING" in w for w in cmd_warns), f"Expected COMMAND_POSITION_WARNING, got: {cmd_warns}"

# Auto-correct command position using validate_office_layout
cmd_fixed = validate_office_layout(auto_correct=True)
assert any("AUTO-CORRECTED" in w for w in cmd_fixed)

bpy.context.view_layer.update()
# Chair should now face South toward door (yaw close to 0)
deg_c = abs(math.degrees(chair_8.rotation_euler.z)) % 360
assert deg_c < 10.0 or deg_c > 350.0, f"Chair should face South (~0 deg), got {deg_c} deg"
print("TEST 8 PASSED: Command position warning detected and chair auto-corrected to face entrance.")

print("\nALL 8 DESK-CHAIR VALIDATOR TESTS PASSED SUCCESSFULLY!")

# -------------------------------------------------------------------------
# Test 9: desk_operator_chair must NOT be misclassified as a desk
# -------------------------------------------------------------------------
reset_scene()
cols = setup_collections()
desk_9 = add_executive_desk("executive_desk", (0.0, 0.24, 0.0), rotation_z=180.0, coll=cols["04_Furniture"])
desk_9["is_desk"] = True
desk_9["front_axis"] = "-Y"
desk_9["operator_face"] = "-Y"
chair_9 = import_glb_asset("office_chair.glb", "desk_operator_chair", (0.0, 1.00, 0.0), rotation_z=0.0, collection_name="04_Furniture")
armchair_9 = import_glb_asset("armchair.glb", "reading_armchair", (-1.8, 1.35, 0.0), rotation_z=90.0, collection_name="04_Furniture")
orig_chair_yaw = round(math.degrees(chair_9.rotation_euler.z) % 360.0, 1)

bpy.context.view_layer.update()
warns_9 = validate_desk_chair_facing(auto_correct=True)
assert not any("Desk 'desk_operator_chair'" in w for w in warns_9), f"Chair misclassified as desk: {warns_9}"
new_chair_yaw = round(math.degrees(chair_9.rotation_euler.z) % 360.0, 1)
assert new_chair_yaw == orig_chair_yaw, f"desk_operator_chair yaw changed from {orig_chair_yaw} to {new_chair_yaw}"
print("TEST 9 PASSED: desk_operator_chair is treated as a chair, not a desk.")

# -------------------------------------------------------------------------
# Test 10: Wall-backed executive desk skips COMMAND_POSITION_WARNING
# -------------------------------------------------------------------------
reset_scene()
cols = setup_collections()
cube("Floor", (0.0, 0.0, -0.05), (6.0, 6.0, 0.1), coll=cols["01_Shell"])
add_empty("Door_Entrance", (0.0, 2.5, 0.0), coll=cols["02_Architecture"])
add_executive_desk("exec_desk_wall", (0.0, -2.0, 0.0), rotation_z=0.0, coll=cols["04_Furniture"])
import_glb_asset("office_chair.glb", "exec_chair_wall", (0.0, -1.2, 0.0), rotation_z=0.0, collection_name="04_Furniture")
bpy.context.view_layer.update()
warns_10 = validate_desk_chair_facing(auto_correct=False)
assert not any("COMMAND_POSITION_WARNING" in w for w in warns_10), f"Wall-backed desk should skip command position: {warns_10}"
print("TEST 10 PASSED: Wall-backed executive desk skips COMMAND_POSITION_WARNING.")

# -------------------------------------------------------------------------
# Test 11: Vanity / makeup counter skips COMMAND_POSITION_WARNING
# -------------------------------------------------------------------------
reset_scene()
cols = setup_collections()
add_empty("Door_Entrance", (0.0, -2.5, 0.0), coll=cols["02_Architecture"])
add_executive_desk("makeup_counter", (0.0, 0.0, 0.0), rotation_z=0.0, coll=cols["04_Furniture"])
import_glb_asset("office_chair.glb", "vanity_stool", (0.0, 0.8, 0.0), rotation_z=180.0, collection_name="04_Furniture")
bpy.context.view_layer.update()
warns_11 = validate_desk_chair_facing(auto_correct=False)
assert not any("COMMAND_POSITION_WARNING" in w for w in warns_11), f"Vanity counter should skip command position: {warns_11}"
print("TEST 11 PASSED: Vanity counter skips COMMAND_POSITION_WARNING.")

# -------------------------------------------------------------------------
# Test 12: Vertex-accurate grounding for range_gas_oven.glb
# -------------------------------------------------------------------------
reset_scene()
cols = setup_collections()
range_obj = import_glb_asset("range_gas_oven.glb", "commercial_range_test", (0.0, 0.0, 0.0), rotation_z=0.0, scale=(1.0, 1.0, 1.0), collection_name="04_Furniture")
bpy.context.view_layer.update()
range_bot_z = get_object_bottom_z(range_obj)
assert abs(range_bot_z) < 0.02, f"Expected range_gas_oven.glb bottom_z near 0.0, got {range_bot_z:.4f}"
print(f"TEST 12 PASSED: range_gas_oven.glb grounded accurately (bottom_z={range_bot_z:.4f}).")

# -------------------------------------------------------------------------
# Test 13: desk_stapler_p2s must NOT be misclassified as a desk
# -------------------------------------------------------------------------
reset_scene()
cols = setup_collections()
add_empty("Door_Entrance", (0.0, -2.5, 0.0), coll=cols["02_Architecture"])
stapler_13 = import_glb_asset("stapler.glb", "desk_stapler_p2s", (0.0, 0.0, 0.74), rotation_z=0.0, collection_name="04_Furniture")
chair_13 = import_glb_asset("office_chair.glb", "chair_pair2_s", (0.0, -0.8, 0.0), rotation_z=180.0, collection_name="04_Furniture")
bpy.context.view_layer.update()
warns_13 = validate_desk_chair_facing(auto_correct=False)
assert not any("desk_stapler_p2s" in w for w in warns_13), f"Stapler misclassified as desk: {warns_13}"
print("TEST 13 PASSED: desk_stapler_p2s is ignored and not treated as a desk.")
"""
        import tempfile
        test_script_path = os.path.join(GENERATOR_DIR, "_tmp_test_desk_chair_validator.py")
        try:
            with open(test_script_path, "w", encoding="utf-8") as f:
                f.write(test_code)

            cmd = [
                blender_path,
                "-b",
                "--python-exit-code",
                "1",
                "--python",
                test_script_path
            ]
            res = subprocess.run(cmd, cwd=GENERATOR_DIR, capture_output=True, text=True, timeout=90)
            print("STDOUT:\n", res.stdout)
            print("STDERR:\n", res.stderr)
            self.assertEqual(res.returncode, 0, f"Blender test failed with exit code {res.returncode}:\n{res.stderr}\n{res.stdout}")
            self.assertIn("ALL 6 DESK-CHAIR VALIDATOR TESTS PASSED SUCCESSFULLY!", res.stdout)
            self.assertIn("ALL 8 DESK-CHAIR VALIDATOR TESTS PASSED SUCCESSFULLY!", res.stdout)
        finally:
            if os.path.exists(test_script_path):
                os.remove(test_script_path)


if __name__ == "__main__":
    unittest.main()
