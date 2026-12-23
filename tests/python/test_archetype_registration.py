import unittest
import sys
from unittest.mock import MagicMock, patch

# Mock Blender environment
sys.modules['bpy'] = MagicMock()
sys.modules['mathutils'] = MagicMock()
sys.modules['asset_dsl'] = MagicMock()

# Mock archetype_helpers to avoid actual Blender ops during build() call
mock_helpers = MagicMock()
sys.modules['archetype_helpers'] = mock_helpers

# Mock _camera_kit
sys.modules['archetypes._camera_kit'] = MagicMock()

class TestArchetypeRegistration(unittest.TestCase):
    def test_registration(self):
        """Test that the new archetype is in BUILDERS."""
        from blender.archetypes import BUILDERS
        self.assertIn("car_2p_one_outside_at_window", BUILDERS)
        
    def test_build_callable(self):
        """Test that the build function exists and is callable."""
        from blender.archetypes import BUILDERS
        archetype = BUILDERS["car_2p_one_outside_at_window"]
        
        # Mock snap_world to return something so build() doesn't fail on None access if not handled
        mock_helpers.snap_world.return_value = MagicMock()
        mock_helpers.seat_actor.return_value = {"eye": MagicMock()}
        mock_helpers.stand_actor.return_value = {"eye": MagicMock()}
        
        # Should not raise exception
        result = archetype.build("fake_lib.blend")
        self.assertIsInstance(result, dict)
        self.assertEqual(result["archetype_id"], "car_2p_one_outside_at_window")

if __name__ == '__main__':
    unittest.main()
