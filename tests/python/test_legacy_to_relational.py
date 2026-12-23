import unittest
import json
import os
import sys

# Mock sb2 if needed
try:
    from scripts import legacy_to_relational as l2r
except ImportError:
    l2r = None

class TestLegacyToRelational(unittest.TestCase):
    def setUp(self):
        self.legacy_data = {
            "movie_id": "test_movie",
            "scenes": [{
                "scene_id": "SCENE_01",
                "scene_bible": {
                    "room_size_m": [10, 10, 4],
                    "cast": [{"id": "SARAH", "posture": "seated"}]
                },
                "blocking_data": {
                    "actors": [{"id": "SARAH", "position": [5, 4.3, 0], "orientation": 0}],
                    "props": [
                        {"id": "DINING_TABLE", "position": [5, 5, 0], "yaw": 0},
                        {"id": "CAKE_PLATE", "position": [5, 5, 0.8]}
                    ]
                },
                "shots": [{
                    "shot_id": "SHOT_001",
                    "blocking_data": {
                        "camera": {"position": [6, 4.3, 1.45], "yaw": 270}
                    }
                }]
            }]
        }

    def test_converter_exists(self):
        self.assertIsNotNone(l2r, "legacy_to_relational.py should exist")

    def test_convert_seated_actor(self):
        # Should infer chair and table
        result = l2r.convert_scene(self.legacy_data["scenes"][0])
        actors = result["actors"]
        self.assertEqual(actors[0]["id"], "SARAH")
        self.assertEqual(actors[0]["posture"], "seated_at_table")
        self.assertIn("chair", actors[0]["seated_on"])

    def test_convert_hand_prop(self):
        # CAKE_PLATE should be on table_1.surface
        result = l2r.convert_scene(self.legacy_data["scenes"][0])
        props = result["hand_props"]
        cake = next(p for p in props if "CAKE" in p["id"].upper())
        self.assertEqual(cake["on"], "table_1.surface")

if __name__ == '__main__':
    unittest.main()
