import unittest
import sys
from unittest.mock import MagicMock, patch, call

# 1. Mock Blender environment BEFORE other imports
class Vector:
    def __init__(self, items):
        if isinstance(items, Vector):
            self.x, self.y, self.z = items.x, items.y, items.z
        else:
            self.x, self.y, self.z = items
    def __getitem__(self, i):
        return [self.x, self.y, self.z][i]
    def copy(self):
        return Vector((self.x, self.y, self.z))
    def __repr__(self):
        return f"Vector(({self.x}, {self.y}, {self.z}))"

mock_mathutils = MagicMock()
mock_mathutils.Vector = Vector
sys.modules['mathutils'] = mock_mathutils

sys.modules['bpy'] = MagicMock()
sys.modules['asset_dsl'] = MagicMock()

# Mock archetype_helpers
mock_helpers = MagicMock()
sys.modules['archetype_helpers'] = mock_helpers

# Mock _camera_kit
sys.modules['archetypes._camera_kit'] = MagicMock()

# Now we can import the project code
from blender.archetypes.car_2p_one_outside_at_window import build

class TestArchetypeSpatial(unittest.TestCase):
    def test_spatial_placement(self):
        """Test that actors are placed correctly relative to the vehicle."""
        
        # Setup mocks
        mock_car = MagicMock()
        mock_car.get.return_value = False # Not a proxy
        mock_helpers.append_asset.side_effect = [mock_car, MagicMock(), MagicMock()]
        
        # Define mock snap positions
        seat_pos = Vector((-0.5, 0.45, 0.5))
        window_pos = Vector((-0.9, 0.45, 1.1))
        
        def mock_snap_world(obj, name):
            if name == "seat_driver": return seat_pos
            if name == "window_driver": return window_pos
            return None
        mock_helpers.snap_world.side_effect = mock_snap_world
        
        mock_helpers.seat_actor.return_value = {"eye": Vector((0,0,0))}
        mock_helpers.stand_actor.return_value = {"eye": Vector((0,0,0))}
        
        # Run build
        build("fake.blend")
        
        # Verify car was appended
        mock_helpers.append_asset.assert_any_call("fake.blend", "car_proxy", "CAR_01", (0, 0, 0))
        
        # Verify Actor A (Driver) was seated at seat_pos
        # seat_actor(actor, chair, face_target=..., posture="seated")
        self.assertEqual(mock_helpers.seat_actor.call_args[0][1], seat_pos)
        
        # Verify Actor B (Outside) was placed outside the window
        # stand_actor(actor, location=..., face_target=...)
        b_loc = mock_helpers.stand_actor.call_args[0][1]
        # Actor B should be at window_pos.x - 0.6 (approx)
        self.assertLess(b_loc[0], window_pos.x)
        self.assertAlmostEqual(b_loc[1], window_pos.y)

if __name__ == '__main__':
    unittest.main()
