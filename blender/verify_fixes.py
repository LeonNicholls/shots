"""Test script to verify FP/FT positioning and local camera data blocks."""
import os
import sys
import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from archetype_helpers import make_camera, spawn_rigged_camera

# Reset scene
bpy.ops.wm.read_factory_settings(use_empty=True)

cam, fp, ft = spawn_rigged_camera("CAM_test", (1.0, 2.0, 1.5), (0.0, 0.0, 1.5), lens_mm=50.0, shot_type="MCU")
bpy.context.view_layer.update()

fp_loc = fp.matrix_world.translation
ft_loc = ft.matrix_world.translation

print(f"FT World Loc: {[round(v, 3) for v in ft_loc]}")
print(f"FP World Loc: {[round(v, 3) for v in fp_loc]}")

diff = (fp_loc - ft_loc).length
assert diff < 0.001, f"FP world loc {fp_loc} does not match FT world loc {ft_loc}! Diff: {diff}"
print("✅ FP and FT world locations match perfectly (no position doubling)!")

# Test camera data library check
assert cam.data.library is None, "Camera data is not local in test spawn"
print("✅ Camera data block is local!")

print("=== FIX_VERIFICATION_SUCCESS ===")
