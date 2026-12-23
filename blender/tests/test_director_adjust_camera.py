"""Unit tests for blender/director_adjust_camera.py pure helpers and safety checks."""

import os
import shutil
import sys
import unittest
from pathlib import Path

_BLENDER_DIR = Path(__file__).resolve().parents[1]
if str(_BLENDER_DIR) not in sys.path:
    sys.path.insert(0, str(_BLENDER_DIR))

from director_adjust_camera import (  # noqa: E402
    _assert_safe_save_path,
    _compute_local_offset_world,
    _iter_action_fcurves,
    _normalize_shot_id,
    _parse_vec3,
)


class TestDirectorAdjustCameraHelpers(unittest.TestCase):
    def test_normalize_shot_id(self):
        self.assertEqual(_normalize_shot_id("3"), "shot_003")
        self.assertEqual(_normalize_shot_id("shot_12"), "shot_012")
        self.assertEqual(_normalize_shot_id("shot_004"), "shot_004")
        self.assertEqual(_normalize_shot_id("custom_id"), "custom_id")

    def test_parse_vec3(self):
        self.assertEqual(_parse_vec3("0.1, -0.5, 2.25"), (0.1, -0.5, 2.25))
        with self.assertRaises(ValueError):
            _parse_vec3("1.0,2.0")
        with self.assertRaises(ValueError):
            _parse_vec3("1.0,abc,3.0")

    def test_compute_local_offset_world_identity_and_rotated(self):
        # Identity rotation: camera +X=world +X, +Y=world +Y, forward (-Z)=world -Z
        ident = (
            (1.0, 0.0, 0.0),
            (0.0, 1.0, 0.0),
            (0.0, 0.0, 1.0),
        )
        dx, dy, dz = _compute_local_offset_world(ident, right=0.5, up=0.2, forward=1.0)
        self.assertAlmostEqual(dx, 0.5)
        self.assertAlmostEqual(dy, 0.2)
        self.assertAlmostEqual(dz, -1.0)

        # Camera rotated +90deg around Z: local +X -> world +Y, local -Z -> world -Z
        rot_z90 = (
            (0.0, -1.0, 0.0),
            (1.0, 0.0, 0.0),
            (0.0, 0.0, 1.0),
        )
        dx2, dy2, dz2 = _compute_local_offset_world(rot_z90, right=1.0, up=0.0, forward=0.0)
        self.assertAlmostEqual(dx2, 0.0)
        self.assertAlmostEqual(dy2, 1.0)
        self.assertAlmostEqual(dz2, 0.0)

    def test_assert_safe_save_path_protects_catalog_sets(self):
        with self.assertRaises(ValueError):
            _assert_safe_save_path(
                "/repo/blender/sets/office_set.blend",
                save_as=None,
                allow_source_edit=False,
            )
        with self.assertRaises(ValueError):
            _assert_safe_save_path(
                "/tmp/random_scene.blend",
                save_as=None,
                allow_source_edit=False,
            )

        ok_staged = _assert_safe_save_path(
            "/repo/output/m1/director/office_set_staged.blend",
            save_as=None,
            allow_source_edit=False,
        )
        self.assertTrue(ok_staged.endswith("office_set_staged.blend"))

        ok_save_as = _assert_safe_save_path(
            "/repo/blender/sets/office_set.blend",
            save_as="/repo/output/m1/director/custom_staged.blend",
            allow_source_edit=False,
        )
        self.assertTrue(ok_save_as.endswith("custom_staged.blend"))

    def test_iter_action_fcurves_supports_legacy_and_blender5_slotted(self):
        class LegacyAction:
            fcurves = ["fc1", "fc2"]

        class Bag:
            def __init__(self, fcs):
                self.fcurves = fcs

        class Strip:
            def __init__(self, bags):
                self.channelbags = bags

        class Layer:
            def __init__(self, strips):
                self.strips = strips

        class SlottedAction:
            layers = [Layer([Strip([Bag(["sfc1", "sfc2"])])])]

        self.assertEqual(list(_iter_action_fcurves(LegacyAction())), ["fc1", "fc2"])
        self.assertEqual(list(_iter_action_fcurves(SlottedAction())), ["sfc1", "sfc2"])
        self.assertEqual(list(_iter_action_fcurves(None)), [])

    @unittest.skipUnless(shutil.which("blender"), "Blender binary not available on PATH")
    def test_blender_binary_present_smoke(self):
        self.assertIsNotNone(shutil.which("blender"))


if __name__ == "__main__":
    unittest.main()
