import unittest
import sys
from unittest.mock import MagicMock

# Mock bpy and mathutils
sys.modules['bpy'] = MagicMock()
sys.modules['mathutils'] = MagicMock()
sys.modules['asset_dsl'] = MagicMock()

class TestPropsManifest(unittest.TestCase):
    def test_car_proxy_in_builders(self):
        """Test that car_proxy is registered in the main BUILDERS dictionary."""
        from blender.asset_builders import BUILDERS
        self.assertIn("car_proxy", BUILDERS)
        
if __name__ == '__main__':
    unittest.main()
