import unittest
import json
import os
import sys
from unittest.mock import MagicMock, patch

# Mock bpy and mathutils if they are not available
try:
    import bpy
    from mathutils import Vector, Euler
except ImportError:
    sys.modules['bpy'] = MagicMock()
    sys.modules['mathutils'] = MagicMock()
    sys.modules['bmesh'] = MagicMock()
    # We need a real-ish Vector for some math tests
    class MockVector:
        def __init__(self, v):
            self.x, self.y, self.z = v
            self.length = (self.x**2 + self.y**2 + self.z**2)**0.5
        def __add__(self, other): return MockVector((self.x + other.x, self.y + other.y, self.z + other.z))
        def __sub__(self, other): return MockVector((self.x - other.x, self.y - other.y, self.z - other.z))
        def __iter__(self): return iter((self.x, self.y, self.z))
        def __getitem__(self, i): return [self.x, self.y, self.z][i]
        def rotate(self, euler):
            # Simplified rotation around Z for tests
            import math
            angle = euler.z # Blender uses radians
            cos_a = math.cos(angle)
            sin_a = math.sin(angle)
            nx = self.x * cos_a - self.y * sin_a
            ny = self.x * sin_a + self.y * cos_a
            self.x, self.y = nx, ny

    class MockEuler:
        def __init__(self, v, order):
            self.x, self.y, self.z = v
    
    sys.modules['mathutils'].Vector = MockVector
    sys.modules['mathutils'].Euler = MockEuler

# We'll implement scene_builder_v2.py in the blender directory
# For now, we expect it to fail to import or fail tests
try:
    from blender import scene_builder_v2 as sb2
except ImportError:
    sb2 = None

class TestSceneBuilderV2(unittest.TestCase):
    def setUp(self):
        self.sample_json = {
            "scene_id": "SCENE_01",
            "room": {
                "size_m": [10, 10, 4],
                "wall_anchors": {"north": [], "south": [], "east": [], "west": []},
                "loc_tag": "test room"
            },
            "furniture": [
                {
                    "id": "table_1",
                    "asset": "dining_table",
                    "anchor": "room.center",
                    "yaw_deg": 0
                },
                {
                    "id": "chair_S",
                    "asset": "dining_chair",
                    "anchor": "table_1.seat_S1",
                    "face": "table_1"
                }
            ],
            "actors": [],
            "hand_props": [],
            "shots": []
        }

    def test_resolver_exists(self):
        self.assertIsNotNone(sb2, "scene_builder_v2.py should exist")

    def test_dependency_sort(self):
        # table_1 (room.center) -> chair_S (table_1.seat_S1)
        # Expected order: table_1, chair_S
        order = sb2.get_resolution_order(self.sample_json["furniture"])
        ids = [f["id"] for f in order]
        self.assertEqual(ids, ["table_1", "chair_S"])

    def test_cycle_detection(self):
        invalid_furniture = [
            {"id": "A", "anchor": "B.snap"},
            {"id": "B", "anchor": "A.snap"}
        ]
        with self.assertRaises(ValueError) as cm:
            sb2.get_resolution_order(invalid_furniture)
        self.assertIn("Circular dependency", str(cm.exception))

    def test_anchor_resolution_room(self):
        # room.center in a 10x10x4 room should be (0, 0, 0) if room is centered
        # or (5, 5, 0) if room starts at (0,0)
        # The PRD says room.center is "Floor center of the room"
        room = self.sample_json["room"]
        pos = sb2.resolve_anchor("room.center", room, {})
        self.assertEqual(tuple(pos), (0, 0, 0)) # Assuming centered room as per scene_builder.py logic

    def test_offset_local(self):
        # Anchor at (0,0,0), yaw 0, offset (1,0,0) -> result (1,0,0)
        # Anchor at (0,0,0), yaw 90, offset (1,0,0) -> result (0,1,0) (rotated 90 deg CCW in Blender)
        # Wait, Blender rotations are CCW. North is +Y, East is +X.
        # Yaw 90 (East) means local +Y points East (+X).
        # So local offset (0, 1, 0) (forward) becomes world (+1, 0, 0).
        room = self.sample_json["room"]
        entity = {"id": "E1", "anchor": "room.center", "offset_local": [0, 1, 0], "yaw_deg": 90}
        pos = sb2.get_world_position(entity, room, {})
        self.assertAlmostEqual(pos.x, 1.0)
        self.assertAlmostEqual(pos.y, 0.0)

    def test_face_logic(self):
        # A at (0,0,0), B at (1,0,0)
        # A face B -> A yaw should be 90 (East)
        room = self.sample_json["room"]
        entity_world_data = {
            "B": {"position": sb2.Vector((1, 0, 0))}
        }
        entity_A = {"id": "A", "anchor": "room.center", "face": "B"}
        yaw = sb2.get_target_yaw(entity_A, room, entity_world_data, [])
        self.assertAlmostEqual(yaw, 90.0)

    def test_face_logic_seated(self):
        # Seated actor facing room center
        room = self.sample_json["room"]
        entity_world_data = {
            "chair_S": {"position": sb2.Vector((0, -2, 0))}
        }
        # Mocking seat snap resolution
        with patch('blender.scene_builder_v2.resolve_anchor') as mock_resolve:
            mock_resolve.return_value = sb2.Vector((0, -2, 0))
            actor = {"id": "MARK", "seated_on": "chair_S", "face": "room"}
            # own_pos (0, -2, 0), target_pos (0, 0, 0)
            # diff (0, 2, 0) -> atan2(0, 2) = 0 (North)
            yaw = sb2.get_target_yaw(actor, room, entity_world_data, [])
            self.assertAlmostEqual(yaw, 0.0)

    def test_actor_seated_binding(self):
        # Actor MARK seated_on chair_S
        # chair_S is at (0, -1, 0)
        # result: MARK should be at chair_S position
        room = self.sample_json["room"]
        entity_world_data = {
            "chair_S": {"position": sb2.Vector((0, -1, 0))}
        }
        actor = {"id": "MARK", "posture": "seated", "seated_on": "chair_S"}
        pos = sb2.get_actor_world_position(actor, room, entity_world_data)
        self.assertEqual(tuple(pos), (0, -1, 0))

    def test_hand_prop_on_surface(self):
        # Prop cake_1 on table_1.surface
        # table_1.surface is at (0, 0, 0.8)
        # result: cake_1 should be at (0, 0, 0.8)
        room = self.sample_json["room"]
        entity_world_data = {
            "table_1": {"position": sb2.Vector((0, 0, 0))} # base pos
        }
        # Mocking snap lookup for the test
        with patch('blender.scene_builder_v2.resolve_anchor') as mock_resolve:
            mock_resolve.return_value = sb2.Vector((0, 0, 0.8))
            prop = {"id": "cake_1", "on": "table_1.surface"}
            pos = sb2.get_prop_world_position(prop, room, entity_world_data)
            self.assertEqual(tuple(pos), (0, 0, 0.8))

    def test_shot_mcu_placement(self):
        # MCU of MARK.
        # MARK is at (0,0,0), facing 0 (North, +Y).
        # MCU expects camera looking at eye (0, 0, 1.45).
        # We expect camera to be in front of actor (+Y direction) looking back.
        room = self.sample_json["room"]
        entity_world_data = {
            "MARK": {
                "position": sb2.Vector((0, 0, 0)),
                "yaw": 0, # Facing North
                "eye_pos": sb2.Vector((0, 0, 1.45))
            }
        }
        shot = {
            "shot_id": "SHOT_002",
            "shot_type": "MCU",
            "subject": "MARK",
            "angle": "frontal",
            "height": "eye_level"
        }
        # Mocking eye pos lookup
        with patch('blender.scene_builder_v2.resolve_anchor') as mock_resolve:
            mock_resolve.return_value = sb2.Vector((0, 0, 1.45))
            cam_pos, cam_target = sb2.get_camera_transform(shot, room, entity_world_data)
            # Frontal MCU: camera should be at some distance in +Y (facing actor)
            # and looking at eye.
            self.assertGreater(cam_pos.y, 0)
            self.assertAlmostEqual(cam_pos.x, 0)
            self.assertEqual(tuple(cam_target), (0, 0, 1.45))

if __name__ == '__main__':
    unittest.main()
