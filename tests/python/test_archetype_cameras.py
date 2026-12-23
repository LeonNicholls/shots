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
mock_camera_kit = MagicMock()
# Mock make_camera to return an object with a .name and .data.lens
def mock_make_camera_func(name, **kwargs):
    cam = MagicMock()
    cam.name = name
    cam.data.lens = kwargs.get("lens_mm", 50.0)
    return cam
mock_camera_kit.make_camera.side_effect = mock_make_camera_func

def mock_add_master(name, **kwargs):
    kwargs["cameras_out"].append({"name": name, "type": "WS"})
mock_camera_kit.add_master.side_effect = mock_add_master

def mock_add_mcu_pair(**kwargs):
    kwargs["cameras_out"].append({"name": "CAM_mcu_a", "type": "MCU"})
    kwargs["cameras_out"].append({"name": "CAM_mcu_b", "type": "MCU"})
mock_camera_kit.add_mcu_pair.side_effect = mock_add_mcu_pair

def mock_add_cu_pair(**kwargs):
    kwargs["cameras_out"].append({"name": "CAM_cu_a", "type": "CU"})
    kwargs["cameras_out"].append({"name": "CAM_cu_b", "type": "CU"})
mock_camera_kit.add_cu_pair.side_effect = mock_add_cu_pair

def mock_add_two_shot(name, **kwargs):
    kwargs["cameras_out"].append({"name": name, "type": "MS"})
mock_camera_kit.add_two_shot.side_effect = mock_add_two_shot

def mock_add_monologue_camera(name, **kwargs):
    kwargs["cameras_out"].append({"name": name, "type": kwargs.get("shot_type", "MCU")})
mock_camera_kit.add_monologue_camera.side_effect = mock_add_monologue_camera

sys.modules['archetypes._camera_kit'] = mock_camera_kit

# Now we can import the project code
from blender.archetypes.car_2p_one_outside_at_window import build

class TestArchetypeCameras(unittest.TestCase):
    def test_camera_list(self):
        """Test that all required cameras are generated."""
        
        # Setup mocks
        mock_helpers.append_asset.return_value = MagicMock()
        mock_helpers.snap_world.return_value = Vector((0,0,0))
        mock_helpers.seat_actor.return_value = {"eye": Vector((0,0,1.1))}
        mock_helpers.stand_actor.return_value = {"eye": Vector((0,0,1.7))}
        
        # Run build
        result = build("fake.blend")
        
        camera_names = [c["name"] for c in result["cameras"]]
        
        expected = [
            "CAM_master",
            "CAM_2shot",
            "CAM_mcu_a", "CAM_mcu_b",
            "CAM_cu_a", "CAM_cu_b",
            "CAM_ots_a_over_b",
            "CAM_ots_b_over_a",
            "CAM_pov_a", "CAM_pov_b"
        ]
        
        for name in expected:
            with self.subTest(camera=name):
                self.assertIn(name, camera_names)

if __name__ == '__main__':
    unittest.main()
