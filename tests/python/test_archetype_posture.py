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

class TestArchetypePosture(unittest.TestCase):
    def test_leaning_posture_applied(self):
        """Test that Actor B's bones are rotated for leaning."""
        
        # Setup mocks
        mock_car = MagicMock()
        mock_car.get.return_value = False
        
        mock_actor_a = MagicMock(name="ACTOR_A")
        mock_actor_b = MagicMock(name="ACTOR_B")
        
        # Armature setup for Actor B
        mock_armature = MagicMock(name="Armature_B")
        mock_actor_b.children_recursive = [mock_armature]
        mock_armature.type = 'ARMATURE'
        
        mock_spine = MagicMock(name="Spine")
        mock_spine1 = MagicMock(name="Spine1")
        mock_armature.pose.bones.get.side_effect = lambda name: {
            "mixamorig:Spine": mock_spine,
            "mixamorig:Spine1": mock_spine1
        }.get(name)
        
        mock_helpers.append_asset.side_effect = [mock_car, mock_actor_a, mock_actor_b]
        mock_helpers.snap_world.return_value = Vector((0,0,0))
        mock_helpers.seat_actor.return_value = {"eye": Vector((0,0,0))}
        mock_helpers.stand_actor.return_value = {"eye": Vector((0,0,0))}
        
        # Run build
        build("fake.blend")
        
        # Check if bone rotations were set.
        # When we do `bone.rotation_euler.x = val`, the `x` attribute becomes the value.
        import math
        self.assertAlmostEqual(mock_spine.rotation_euler.x, math.radians(25))
        self.assertAlmostEqual(mock_spine1.rotation_euler.x, math.radians(25))

if __name__ == '__main__':
    unittest.main()
