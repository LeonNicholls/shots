import unittest
import json
import os

class TestRealManifest(unittest.TestCase):
    def test_manifest_load(self):
        """Test that the real manifest is valid JSON and contains car_proxy."""
        manifest_path = "props_library.manifest.json"
        self.assertTrue(os.path.exists(manifest_path))
        with open(manifest_path, 'r') as f:
            data = json.load(f)
        
        self.assertIn("assets", data)
        self.assertIn("car_proxy", data["assets"])
        
        car_asset = data["assets"]["car_proxy"]
        self.assertIn("snap_points", car_asset)
        self.assertIn("seat_driver", car_asset["snap_points"])
        self.assertIn("window_driver", car_asset["snap_points"])

if __name__ == '__main__':
    unittest.main()
