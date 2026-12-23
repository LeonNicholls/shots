import unittest
import sys
import os
import json
from unittest.mock import MagicMock, patch

# Mock bpy and mathutils before importing AssetLibrary
sys.modules['bpy'] = MagicMock()
sys.modules['mathutils'] = MagicMock()

from blender.asset_loader import AssetLibrary

class TestAssetLibrary(unittest.TestCase):
    def setUp(self):
        self.blend_path = "fake_library.blend"
        self.manifest_path = "fake_manifest.json"
        self.manifest_data = {
            "library_blend": "fake_library.blend",
            "asset_count": 2,
            "assets": {
                "cake": {
                    "collection": "cake",
                    "snap_points": {
                        "top": [0, 0, 0.05]
                    }
                },
                "table": {
                    "collection": "table",
                    "snap_points": {
                        "surface": [0, 0, 0.75]
                    }
                }
            }
        }

    @patch('os.path.exists')
    @patch('builtins.open', new_callable=unittest.mock.mock_open)
    @patch('json.load')
    def test_init_with_manifest(self, mock_json_load, mock_open, mock_exists):
        mock_exists.return_value = True
        mock_json_load.return_value = self.manifest_data
        
        # Test that it loads available assets from manifest
        library = AssetLibrary(self.blend_path, manifest_path=self.manifest_path)
        
        self.assertEqual(library.manifest_path, os.path.abspath(self.manifest_path))
        self.assertIn("cake", library.available)
        self.assertIn("table", library.available)
        self.assertEqual(library.asset_data["cake"]["snap_points"]["top"], [0, 0, 0.05])

    @patch('os.path.exists')
    @patch('builtins.open', new_callable=unittest.mock.mock_open)
    @patch('json.load')
    def test_spawn_missing_asset_fallback(self, mock_json_load, mock_open, mock_exists):
        mock_exists.return_value = True
        mock_json_load.return_value = self.manifest_data
        
        library = AssetLibrary(self.blend_path, manifest_path=self.manifest_path)
        
        # Mocking spawn to simulate failure or checking how it handles unknown asset
        # The spec says: "Implement robust error handling in asset_loader.py to fall back to simple shapes if an asset fails to load"
        # Wait, if spawn fails, it should probably return a proxy object instead of raising ValueError.
        
        with patch('blender.asset_loader.bpy.data.meshes.new') as mock_mesh_new, \
             patch('blender.asset_loader.bpy.data.objects.new') as mock_obj_new:
            
            mock_proxy = MagicMock()
            mock_obj_new.return_value = mock_proxy
            
            # Asset not in manifest
            root = library.spawn("unknown_asset", "UNKNOWN_01")
            
            self.assertEqual(root, mock_proxy)
            mock_mesh_new.assert_called_once()
            mock_obj_new.assert_called_with("UNKNOWN_01", unittest.mock.ANY)

    @patch('os.path.exists')
    @patch('builtins.open', new_callable=unittest.mock.mock_open)
    @patch('json.load')
    def test_snap_world_from_manifest(self, mock_json_load, mock_open, mock_exists):
        mock_exists.return_value = True
        mock_json_load.return_value = self.manifest_data
        
        library = AssetLibrary(self.blend_path, manifest_path=self.manifest_path)
        
        mock_instance = MagicMock()
        mock_instance.matrix_world = MagicMock()
        # Mock matrix_world @ Vector(snap_pos)
        mock_instance.matrix_world.__matmul__.return_value = MagicMock()
        
        # We need to test if snap_world uses manifest data when spatial info is missing in scene?
        # Or maybe it's just a faster way to get snap points.
        # Let's see how snap_world is implemented currently: it iterates children.
        
if __name__ == '__main__':
    unittest.main()
