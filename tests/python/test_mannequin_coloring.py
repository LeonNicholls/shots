import unittest
import sys
from unittest.mock import MagicMock, patch

# Mock bpy
mock_bpy = MagicMock()
# Mock materials dictionary for bpy.data.materials.get
materials_db = {}
mock_bpy.data.materials.get = lambda name: materials_db.get(name)

def mock_new_material(name):
    mat = MagicMock()
    mat.name = name
    mat.node_tree = MagicMock()
    # Mock bsdf node retrieval
    bsdf = MagicMock()
    bsdf.inputs = {
        "Base Color": MagicMock(),
        "Roughness": MagicMock()
    }
    mat.node_tree.nodes.get.return_value = bsdf
    materials_db[name] = mat
    return mat
mock_bpy.data.materials.new = mock_new_material

sys.modules['bpy'] = mock_bpy
sys.modules['mathutils'] = MagicMock()

class TestMannequinColoring(unittest.TestCase):
    def setUp(self):
        materials_db.clear()
        
    def test_apply_identity_color(self):
        # Import archetype_helpers
        import os
        sys.path.insert(0, os.path.join(os.getcwd(), 'blender'))
        from archetype_helpers import apply_identity_color
        
        # Create a mock actor object with children
        mock_actor = MagicMock()
        mock_actor.type = 'EMPTY'
        
        # Create mock child objects
        child_torso = MagicMock()
        child_torso.type = 'MESH'
        child_torso.name = 'torso'
        child_torso.children = []
        child_torso.data = MagicMock()
        child_torso.data.materials = []
        
        child_head = MagicMock()
        child_head.type = 'MESH'
        child_head.name = 'head'
        child_head.children = []
        child_head.data = MagicMock()
        child_head.data.materials = [MagicMock()] # already has one
        
        child_eye = MagicMock()
        child_eye.type = 'MESH'
        child_eye.name = 'eye_l'
        child_eye.children = []
        child_eye.data = MagicMock()
        child_eye.data.materials = []
        
        mock_actor.children = [child_torso, child_head, child_eye]
        
        # Call apply_identity_color with index 1 (green)
        color_name, color_rgba = apply_identity_color(mock_actor, 1)
        
        self.assertEqual(color_name, 'green')
        self.assertEqual(color_rgba, (0.0, 0.8, 0.1, 1.0))
        
        # Check that torso got the green material appended
        self.assertEqual(len(child_torso.data.materials), 1)
        self.assertEqual(child_torso.data.materials[0].name, 'IDENTITY_GREEN')
        
        # Check that head got its material replaced
        self.assertEqual(len(child_head.data.materials), 1)
        self.assertEqual(child_head.data.materials[0].name, 'IDENTITY_GREEN')
        
        # Check that eye did NOT get the identity material
        self.assertEqual(len(child_eye.data.materials), 0)

    def test_apply_viewport_materials_delegation(self):
        import os
        sys.path.insert(0, os.path.join(os.getcwd(), 'blender'))
        from archetype_helpers import apply_viewport_materials
        
        mock_actor = MagicMock()
        mock_actor.type = 'EMPTY'
        child_torso = MagicMock()
        child_torso.type = 'MESH'
        child_torso.name = 'torso'
        child_torso.children = []
        child_torso.data = MagicMock()
        child_torso.data.materials = []
        mock_actor.children = [child_torso]
        
        mock_rng = MagicMock()
        
        # Call with slot_index=2 (blue)
        res = apply_viewport_materials(mock_actor, mock_rng, slot_index=2)
        self.assertIsNotNone(res)
        color_name, color_rgba = res
        self.assertEqual(color_name, 'blue')
        self.assertEqual(color_rgba, (0.0, 0.1, 0.9, 1.0))
        self.assertEqual(child_torso.data.materials[0].name, 'IDENTITY_BLUE')

    def test_apply_viewport_materials_neutral(self):
        import os
        sys.path.insert(0, os.path.join(os.getcwd(), 'blender'))
        from archetype_helpers import apply_viewport_materials
        
        mock_actor = MagicMock()
        mock_actor.type = 'EMPTY'
        child_torso = MagicMock()
        child_torso.type = 'MESH'
        child_torso.name = 'torso'
        child_torso.children = []
        child_torso.data = MagicMock()
        child_torso.data.materials = []
        
        child_eye = MagicMock()
        child_eye.type = 'MESH'
        child_eye.name = 'eye'
        child_eye.children = []
        child_eye.data = MagicMock()
        child_eye.data.materials = []
        
        mock_actor.children = [child_torso, child_eye]
        mock_rng = MagicMock()
        
        # Call with slot_index=None
        res = apply_viewport_materials(mock_actor, mock_rng, slot_index=None)
        self.assertIsNotNone(res)
        color_name, color_rgba = res
        self.assertEqual(color_name, 'neutral')
        self.assertEqual(color_rgba, (0.6, 0.6, 0.6, 1.0))
        self.assertEqual(child_torso.data.materials[0].name, 'IDENTITY_NEUTRAL')
        self.assertEqual(len(child_eye.data.materials), 0)

if __name__ == '__main__':
    unittest.main()
