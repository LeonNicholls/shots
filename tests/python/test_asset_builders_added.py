import unittest
import sys
from unittest.mock import MagicMock

# Mock bpy and mathutils before importing anything that uses them
sys.modules['bpy'] = MagicMock()
sys.modules['mathutils'] = MagicMock()

# Mock asset_dsl components if needed, or just let them be imported if they don't depend on real bpy too much
# In this case, asset_dsl likely uses bpy, so mocking it is good.
sys.modules['asset_dsl'] = MagicMock()

class TestAssetBuildersAdded(unittest.TestCase):
    def test_build_car_proxy_exists(self):
        """Test that build_car_proxy is defined and registered in ADDED_BUILDERS."""
        try:
            from blender.asset_builders_added import ADDED_BUILDERS, build_car_proxy
            self.assertIn("car_proxy", ADDED_BUILDERS)
            self.assertEqual(ADDED_BUILDERS["car_proxy"], build_car_proxy)
        except ImportError:
            self.fail("Could not import build_car_proxy or ADDED_BUILDERS from blender.asset_builders_added")
        except AttributeError:
            self.fail("build_car_proxy not found in blender.asset_builders_added")

if __name__ == '__main__':
    unittest.main()
