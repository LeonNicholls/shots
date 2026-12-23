import unittest
import sys
import os
from unittest.mock import patch, MagicMock

# Mock bpy and mathutils if they are not available
try:
    import bpy
except ImportError:
    sys.modules['bpy'] = MagicMock()
    sys.modules['mathutils'] = MagicMock()
    sys.modules['bmesh'] = MagicMock()

from blender import scene_builder_v2 as sb2

class TestSceneBuilderV2CLI(unittest.TestCase):
    def test_parse_argv(self):
        test_args = [
            "blender", "--background", "--python", "blender/scene_builder_v2.py", "--",
            "--json", "test.json",
            "--props-library", "lib.blend",
            "--out", "out.blend"
        ]
        with patch.object(sys, 'argv', test_args):
            json_path, props_lib, out_path = sb2._parse_argv()
            
            self.assertEqual(json_path, "test.json")
            self.assertEqual(props_lib, "lib.blend")
            self.assertEqual(out_path, "out.blend")

if __name__ == '__main__':
    unittest.main()
