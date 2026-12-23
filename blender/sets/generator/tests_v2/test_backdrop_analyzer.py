"""Unit tests for backdrop_analyzer.py window detection and lighting classification (no bpy required)."""

from __future__ import annotations

import math
import os
import sys
import unittest
from unittest import mock

_GEN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _GEN_DIR not in sys.path:
    sys.path.insert(0, _GEN_DIR)

import backdrop_analyzer  # noqa: E402


class _FakeVec:
    def __init__(self, x=0.0, y=0.0, z=0.0):
        if isinstance(x, (tuple, list)):
            x, y, z = x[0], x[1], x[2]
        self.x = float(x)
        self.y = float(y)
        self.z = float(z)

    def copy(self):
        return _FakeVec(self.x, self.y, self.z)

    def __add__(self, other):
        return _FakeVec(self.x + other.x, self.y + other.y, self.z + other.z)

    def __sub__(self, other):
        return _FakeVec(self.x - other.x, self.y - other.y, self.z - other.z)

    def __mul__(self, s):
        return _FakeVec(self.x * s, self.y * s, self.z * s)

    def __truediv__(self, s):
        return _FakeVec(self.x / s, self.y / s, self.z / s)

    @property
    def length(self):
        return math.sqrt(self.x ** 2 + self.y ** 2 + self.z ** 2)

    def normalized(self):
        ln = self.length or 1.0
        return _FakeVec(self.x / ln, self.y / ln, self.z / ln)


class _FakeMat:
    def __init__(self, translation):
        self.translation = _FakeVec(*translation)

    def to_3x3(self):
        return self

    def __matmul__(self, v):
        return _FakeVec(v.x, v.y, v.z)


class _FakeObj:
    def __init__(self, name, obj_type="MESH", parent=None, props=None, translation=(0.0, 0.0, 0.0), light_color=(1.0, 1.0, 1.0)):
        self.name = name
        self.type = obj_type
        self.parent = parent
        self._props = props or {}
        self.users_collection = []
        self.hide_render = False
        self.matrix_world = _FakeMat(translation)
        if obj_type == "CAMERA":
            self.data = type("CamData", (), {"lens": 35.0, "sensor_width": 36.0, "sensor_height": 20.25})()
        elif obj_type == "LIGHT":
            self.data = type("LightData", (), {"color": light_color})()

    def get(self, key, default=None):
        return self._props.get(key, default)


class _FakeScene:
    def __init__(self, hit_obj, hit_normal=(0.0, -1.0, 0.0), hit_loc=(0.0, 3.0, 1.5)):
        self._hit_obj = hit_obj
        self._hit_normal = _FakeVec(*hit_normal)
        self._hit_loc = _FakeVec(*hit_loc)

    def ray_cast(self, depsgraph, origin, direction, distance=30.0):
        return True, self._hit_loc, self._hit_normal, 0, self._hit_obj, None


class TestBackdropAnalyzer(unittest.TestCase):
    def _run_with_scene(self, hit_obj, lights=None):
        cam = _FakeObj("CAM_master_wide", obj_type="CAMERA", translation=(0.0, -2.0, 1.5))
        all_objs = [cam] + (lights or [])
        fake_bpy = type(
            "FakeBpy",
            (),
            {
                "context": type(
                    "Ctx",
                    (),
                    {
                        "evaluated_depsgraph_get": staticmethod(lambda: None),
                        "scene": _FakeScene(hit_obj),
                    },
                )(),
                "data": type("Data", (), {"objects": all_objs})(),
            },
        )()
        with mock.patch.object(backdrop_analyzer, "bpy", fake_bpy), mock.patch.object(
            backdrop_analyzer, "Vector", _FakeVec
        ):
            return backdrop_analyzer.analyze_camera_backdrops([cam])["CAM_master_wide"]

    def test_french_balcony_doors_window_detected(self) -> None:
        win_root = _FakeObj("Window_north_french_balcony_doors", obj_type="EMPTY")
        win_glass = _FakeObj("Win_north_french_balcony_doors_Glass", obj_type="MESH", parent=win_root)
        res = self._run_with_scene(win_glass)
        self.assertTrue(res["has_window"])
        self.assertTrue(res["has_exterior_window"])
        self.assertFalse(any("SOLID WINDOWLESS" in g for g in res["hallucination_guards"]))

    def test_credenza_zone_fill_not_red_alert(self) -> None:
        wall = _FakeObj("Wall_North_Solid", obj_type="MESH")
        credenza_light = _FakeObj("ZoneFill_credenza_phone_zone", obj_type="LIGHT", translation=(0.0, 2.5, 1.5), light_color=(1.0, 0.9, 0.75))
        res = self._run_with_scene(wall, lights=[credenza_light])
        self.assertNotEqual(res["primary_lighting"], "red_alert")

        red_light = _FakeObj("Alarm_Red_Light", obj_type="LIGHT", translation=(0.0, 2.5, 1.5), light_color=(1.0, 0.1, 0.1))
        res_red = self._run_with_scene(wall, lights=[red_light])
        self.assertEqual(res_red["primary_lighting"], "red_alert")

    def test_two_way_mirror_stays_observation_mirror(self) -> None:
        mirror_root = _FakeObj("Window_two_way_mirror", obj_type="EMPTY")
        mirror_mesh = _FakeObj("two_way_mirror_glass", obj_type="MESH", parent=mirror_root)
        res = self._run_with_scene(mirror_mesh)
        self.assertTrue(res["has_observation_mirror"])
        self.assertFalse(res["has_window"])

    def test_hidden_collection_light_ignored_for_primary_lighting(self) -> None:
        wall = _FakeObj("Wall_North_Solid", obj_type="MESH")
        hidden_col = type("Col", (), {"name": "Lighting_State_speakerphone_alert_red", "hide_render": True})()
        inactive_red = _FakeObj(
            "Window_Key_speakerphone_alert_red",
            obj_type="LIGHT",
            translation=(0.0, 2.9, 1.5),
            light_color=(1.0, 0.78, 0.61),
        )
        inactive_red.users_collection = [hidden_col]
        active_col = type("Col", (), {"name": "Lighting_State_normal_warm_night", "hide_render": False})()
        active_lamp = _FakeObj(
            "Practical_table_lamp_light",
            obj_type="LIGHT",
            translation=(0.0, 1.5, 1.5),
            light_color=(1.0, 0.75, 0.45),
        )
        active_lamp.users_collection = [active_col]
        res = self._run_with_scene(wall, lights=[inactive_red, active_lamp])
        self.assertEqual(res["primary_lighting"], "tungsten_warm")


if __name__ == "__main__":
    unittest.main()
