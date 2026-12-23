import unittest
import subprocess
import os
import json

class TestBlenderIntegration(unittest.TestCase):
    def setUp(self):
        # Load BLENDER_PATH from .env
        self.blender_path = None
        if os.path.exists(".env"):
            with open(".env", "r") as f:
                for line in f:
                    if line.startswith("BLENDER_PATH="):
                        self.blender_path = line.split("=")[1].strip()
        
        if not self.blender_path:
            self.skipTest("BLENDER_PATH not found in .env")
        
        self.json_path = "test_movie_sequence.json"
        self.props_lib_path = "blender/props_library.blend"
        self.out_blend = "test_scene.blend"

    def test_headless_execution(self):
        # Ensure output doesn't exist
        if os.path.exists(self.out_blend):
            os.remove(self.out_blend)
            
        cmd = [
            self.blender_path,
            "--background",
            "--factory-startup",
            "--python", "blender/scene_builder_v2.py",
            "--",
            "--json", self.json_path,
            "--props-library", self.props_lib_path,
            "--out", self.out_blend
        ]
        
        print(f"Running command: {' '.join(cmd)}")
        result = subprocess.run(cmd, capture_output=True, text=True)
        
        print("STDOUT:", result.stdout)
        print("STDERR:", result.stderr)
        
        self.assertEqual(result.returncode, 0, f"Blender execution failed with code {result.returncode}")
        self.assertTrue(os.path.exists(self.out_blend), "Output .blend file was not created")

    def tearDown(self):
        if os.path.exists(self.out_blend):
            os.remove(self.out_blend)

if __name__ == '__main__':
    unittest.main()
