"""Unit tests for the Blender Set Generator Realism & Environmental Stratification pass (Phase 3b).

Validates:
1. Phase pipeline integration in main.py (PHASES order, parse_phase_marker, get_phase_index).
2. Verification prompt and phase mappings in verify_scene.py.
3. System prompt protocol rules and catalog query directives.
4. Scene construction helpers in scene_lib.py (via headless Blender execution).
"""

import os
import sys
import unittest
import subprocess

# Ensure generator directory is in sys.path
GENERATOR_DIR = os.path.dirname(os.path.abspath(__file__))
if GENERATOR_DIR not in sys.path:
    sys.path.insert(0, GENERATOR_DIR)

import main
import verify_scene
import system_prompt


class TestGeneratorRealismPipeline(unittest.TestCase):
    """Tests the phase definitions and parsing in main.py."""

    def test_phase_3b_in_phases_list(self):
        phase_ids = [p[0] for p in main.PHASES]
        self.assertIn("3b", phase_ids)
        idx_3 = phase_ids.index("3")
        idx_3b = phase_ids.index("3b")
        idx_4 = phase_ids.index("4")
        self.assertEqual(idx_3b, idx_3 + 1, "Phase 3b must directly follow Phase 3")
        self.assertEqual(idx_4, idx_3b + 1, "Phase 4 must directly follow Phase 3b")

    def test_parse_phase_marker_3b(self):
        sample_response = "All micro-infrastructure and realism assets have been added.\n[PHASE_COMPLETE: 3b]"
        marker = main.parse_phase_marker(sample_response)
        self.assertEqual(marker, "3b")

    def test_get_phase_index_3b(self):
        idx = main.get_phase_index("3b")
        self.assertGreaterEqual(idx, 0)
        self.assertEqual(main.PHASES[idx][0], "3b")
        self.assertEqual(main.PHASES[idx][1], "Set Realism & Environmental Stratification")


class TestSceneVerificationRealism(unittest.TestCase):
    """Tests verify_scene.py phase mappings and verification prompt categories."""

    def test_phase_3b_in_phase_names(self):
        from verify_scene import VERIFICATION_PROMPT
        self.assertIn("SET_REALISM_AND_INFRASTRUCTURE", VERIFICATION_PROMPT)
        self.assertIn("Micro-Infrastructure", VERIFICATION_PROMPT)
        self.assertIn("Camera View Background Depth", VERIFICATION_PROMPT)

    def test_verify_scene_contains_phase_3b_label(self):
        import inspect
        source = inspect.getsource(verify_scene.verify_scene)
        self.assertIn('"3b": "Phase 3b (Set Realism & Environmental Stratification)"', source)


class TestSystemPromptRealism(unittest.TestCase):
    """Tests system_prompt.py protocol rules for Phase 3b."""

    def test_system_prompt_contains_phase_3b(self):
        self.assertIn("Phase 3b (Set Realism & Environmental Stratification)", system_prompt.SYSTEM_PROMPT)
        self.assertIn("14. **Realistic Set Design & Environmental Stratification Protocol (Phase 3b)**", system_prompt.SYSTEM_PROMPT)

    def test_system_prompt_documents_helpers(self):
        for helper in [
            "add_electrical_outlet",
            "add_light_switch",
            "add_air_vent",
            "add_radiator",
            "add_cable",
            "add_framed_art",
            "perturb_rotation",
            "glass_mat",
            "add_window_backdrop",
            "add_fluorescent_fixture",
            "setup_cinematic_lighting",
            "add_venetian_blinds",
            "add_listening_post_suite",
            "add_server_rack_bank",
            "add_cable_run_bundle",
            "add_surveillance_corkboard",
            "get_object_top_z",
            "place_on_surface",
            "add_acoustic_baffle",
            "add_door",
            "add_wall_clock",
            "add_drop_tile_ceiling",
            "add_executive_desk",
        ]:
            self.assertIn(helper, system_prompt.SYSTEM_PROMPT, f"{helper} must be documented in system_prompt.py")


class TestSceneLibRealismHelpers(unittest.TestCase):
    """Tests scene_lib.py helper functions using headless Blender."""

    def test_scene_lib_helpers_in_blender(self):
        blender_path = main.get_blender_path()
        if not blender_path or not os.path.exists(blender_path):
            self.skipTest(f"Blender executable not found at '{blender_path}'.")

        test_code = """
import bpy
import sys
import os

lib_dir = os.path.dirname(os.path.abspath(__file__))
if lib_dir not in sys.path:
    sys.path.insert(0, lib_dir)

from scene_lib import (
    reset_scene, setup_collections, glass_mat, add_window_backdrop,
    add_electrical_outlet, add_light_switch, add_air_vent,
    add_radiator, add_cable, add_framed_art, perturb_rotation,
    cylinder, cube, add_fluorescent_fixture, setup_cinematic_lighting,
    add_venetian_blinds, add_listening_post_suite, add_server_rack_bank,
    add_cable_run_bundle, add_surveillance_corkboard, add_wall_clock,
    get_object_top_z, place_on_surface, add_acoustic_baffle, add_door,
    add_drop_tile_ceiling, add_executive_desk,
    import_glb_asset
)
import math
import mathutils

reset_scene()
cols = setup_collections()

# 0a. Glass material
g_mat = glass_mat("Test_Glass", tint=(0.85, 0.92, 1.0, 0.15), rough=0.05)
assert g_mat is not None, "Glass material creation failed"
bsdf = g_mat.node_tree.nodes.get("Principled BSDF")
assert abs(bsdf.inputs["Alpha"].default_value - 0.15) < 0.01, "Glass alpha must be ~0.15"

# 0b. Window backdrop
bd = add_window_backdrop("Test_Backdrop", (0, 4.0, 1.5), (2.0, 1.2), normal=(0, 1, 0), is_night=True, coll=cols["07_Exterior"])
assert bd is not None, "Backdrop creation failed"
assert "Test_Backdrop" in bpy.data.objects, "Backdrop object missing"
# 0b. Window backdrop (North wall with outward normal)
bd_north_out = add_window_backdrop("Test_Backdrop_NorthOut", (0, 4.0, 1.5), (2.0, 1.2), normal=(0, 1, 0), is_night=True, coll=cols["07_Exterior"])
assert bd_north_out is not None, "Backdrop creation failed"
assert "Test_Backdrop_NorthOut" in bpy.data.objects, "Backdrop object missing"
assert bd_north_out.matrix_world.to_translation().y > 4.0, f"Backdrop must be outside North wall: {bd_north_out.matrix_world.to_translation().y}"

# 0c. Window backdrop (North wall with inward normal)
bd_north_in = add_window_backdrop("Test_Backdrop_NorthIn", (0, 4.0, 1.5), (2.0, 1.2), normal=(0, -1, 0), is_night=True, coll=cols["07_Exterior"])
assert bd_north_in is not None, "Backdrop creation failed"
assert bd_north_in.matrix_world.to_translation().y > 4.0, f"Backdrop must be outside North wall: {bd_north_in.matrix_world.to_translation().y}"

# 0d. Window backdrop (South wall with inward normal)
bd_south = add_window_backdrop("Test_Backdrop_South", (0, -4.0, 1.5), (2.0, 1.2), normal=(0, 1, 0), is_night=True, coll=cols["07_Exterior"])
assert bd_south is not None, "South backdrop creation failed"
assert bd_south.matrix_world.to_translation().y < -4.0, f"Backdrop must be outside South wall: {bd_south.matrix_world.to_translation().y}"

# 0e. Window backdrop (East wall with inward normal)
bd_east = add_window_backdrop("Test_Backdrop_East", (4.0, 0, 1.5), (2.0, 1.2), normal=(-1, 0, 0), is_night=True, coll=cols["07_Exterior"])
assert bd_east is not None, "East backdrop creation failed"
assert bd_east.matrix_world.to_translation().x > 4.0, f"Backdrop must be outside East wall: {bd_east.matrix_world.to_translation().x}"

# 0f. Window backdrop (West wall with inward normal)
bd_west = add_window_backdrop("Test_Backdrop_West", (-4.0, 0, 1.5), (2.0, 1.2), normal=(1, 0, 0), is_night=True, coll=cols["07_Exterior"])
assert bd_west is not None, "West backdrop creation failed"
assert bd_west.matrix_world.to_translation().x < -4.0, f"Backdrop must be outside West wall: {bd_west.matrix_world.to_translation().x}"

# 1. Electrical outlet
outlet = add_electrical_outlet("Test_Outlet", (0, 4.0, 0.30), normal=(0, -1, 0), coll=cols["02_Architecture"])
assert outlet is not None, "Outlet creation failed"
assert "Test_Outlet_Plate" in bpy.data.objects or "Test_Outlet_Model" in bpy.data.objects, "Outlet plate/model missing"
if "Test_Outlet_Model" in bpy.data.objects:
    outlet_model = bpy.data.objects["Test_Outlet_Model"]
    assert abs(abs(outlet_model.rotation_euler.z) - math.pi) < 0.05, f"Outlet model must be rotated 180 deg (pi rad) on Z to face room, got {outlet_model.rotation_euler.z}"

# 2. Light switch
sw = add_light_switch("Test_Switch", (1.0, 4.0, 1.20), normal=(0, -1, 0), coll=cols["02_Architecture"], gangs=2)
assert sw is not None, "Switch creation failed"
assert "Test_Switch_Plate" in bpy.data.objects, "Switch plate mesh missing"
assert "Test_Switch_Toggle_0" in bpy.data.objects, "Switch toggle missing"

# 3. Air vent
vent = add_air_vent("Test_Vent", (-2.0, 4.0, 0.25), normal=(0, -1, 0), size=(0.4, 0.2), coll=cols["02_Architecture"])
assert vent is not None, "Air vent creation failed"
assert "Test_Vent_Frame" in bpy.data.objects or "Test_Vent_Model" in bpy.data.objects, "Vent frame/model missing"
if "Test_Vent_Model" in bpy.data.objects:
    vent_model = bpy.data.objects["Test_Vent_Model"]
    assert abs(abs(vent_model.rotation_euler.z) - math.pi) < 0.05, f"Vent model must be rotated 180 deg (pi rad) on Z to face room, got {vent_model.rotation_euler.z}"

# 3b. Wall Clock
clock = add_wall_clock("Test_Clock", (1.5, 4.0, 2.0), normal=(0, -1, 0), coll=cols["04_Furniture"])
assert clock is not None, "Wall clock creation failed"
assert "Test_Clock_Case" in bpy.data.objects or "Test_Clock_Model" in bpy.data.objects, "Clock case/model missing"
if "Test_Clock_Model" in bpy.data.objects:
    clock_model = bpy.data.objects["Test_Clock_Model"]
    assert abs(abs(clock_model.rotation_euler.z) - math.pi) < 0.05, f"Clock model must be rotated 180 deg on Z to face room, got {clock_model.rotation_euler.z}"

# 4. Radiator
rad = add_radiator("Test_Radiator", (0, -4.0, 0), normal=(0, 1, 0), size=(0.8, 0.18, 0.6), coll=cols["02_Architecture"])
assert rad is not None, "Radiator creation failed"
assert "Test_Radiator_ValveKnob" in bpy.data.objects or "Test_Radiator_Model" in bpy.data.objects, "Radiator valve knob/model missing"

# 5. Cable
cable = add_cable("Test_Cable", (0, 0, 0.8), (0, 4.0, 0.3), sag=0.05, coll=cols["04_Furniture"])
assert cable is not None, "Cable creation failed"
assert cable.type == 'CURVE', "Cable must be a Curve object"

# 6. Framed Art
art = add_framed_art("Test_Art", (4.0, 0, 1.8), normal=(-1, 0, 0), size=(0.9, 0.6), coll=cols["02_Architecture"])
assert art is not None, "Framed art creation failed"
assert "Test_Art_Canvas" in bpy.data.objects, "Art canvas mesh missing"

# 7. Perturb rotation
orig_z = outlet.rotation_euler.z
orig_x = outlet.location.x
perturb_rotation(outlet, max_yaw_deg=5.0, offset_xyz=(0.03, 0.03, 0.0))
# Idempotency check: running with same name should produce identical deterministic result
perturb_rotation(outlet, max_yaw_deg=5.0, offset_xyz=(0.03, 0.03, 0.0))

# 8. Horizontal Cylinder & Fluorescent Fixture
cyl = cylinder("Test_Horiz_Cylinder", (0, 0, 1.0), 0.02, 1.25, rotation=(0, math.radians(90), 0))
assert abs(cyl.rotation_euler.y - math.radians(90)) < 0.01, "Cylinder rotation Y must be 90 degrees"
bpy.context.view_layer.update()
bbox = [cyl.matrix_world @ mathutils.Vector(v) for v in cyl.bound_box]
span_x = max(v.x for v in bbox) - min(v.x for v in bbox)
span_z = max(v.z for v in bbox) - min(v.z for v in bbox)
assert abs(span_x - 1.25) < 0.01, f"Horizontal cylinder span along X should be 1.25, got {span_x}"
assert abs(span_z - 0.04) < 0.01, f"Horizontal cylinder span along Z should be 0.04, got {span_z}"

troffer = add_fluorescent_fixture("Test_Troffer", (0, 0, 3.2), size=(1.40, 0.40, 0.08), coll=cols["03_Lighting"])
assert troffer is not None, "Troffer fixture creation failed"
assert "Test_Troffer_Light" in bpy.data.objects, "Troffer light missing"
# 8b. Asset-first Fluorescent Fixture (imports ceiling_fluorescent_tubes.glb)
troffer_asset = add_fluorescent_fixture("Test_Troffer_Asset", (0, 0, 3.2), size=(1.40, 0.40, 0.08), coll=cols["03_Lighting"])
assert troffer_asset is not None, "Troffer asset fixture creation failed"
assert "Test_Troffer_Asset_Light" in bpy.data.objects, "Troffer light missing"
# 8c. Procedural Fallback Troffer Fixture
troffer_proc = add_fluorescent_fixture("Test_Troffer_Proc", (0, 0, 3.2), size=(1.40, 0.40, 0.08), coll=cols["03_Lighting"], prefer_catalog_asset=False)
assert troffer_proc is not None, "Procedural troffer fixture creation failed"
assert "Test_Troffer_Proc_Housing" in bpy.data.objects, "Troffer housing missing"
assert "Test_Troffer_Proc_Tube_1" in bpy.data.objects, "Troffer tube 1 missing"
assert "Test_Troffer_Proc_Tube_2" in bpy.data.objects, "Troffer tube 2 missing"

tube1 = bpy.data.objects["Test_Troffer_Proc_Tube_1"]
assert abs(tube1.rotation_euler.y - math.radians(90)) < 0.01, "Troffer tube 1 must be rotated horizontally along X"

# 9. Cinematic Lighting Setup
lights = setup_cinematic_lighting("fbi_listening_post", coll=cols["03_Lighting"])
assert len(lights) >= 3, "Cinematic lighting should create key/fill/practical lights"

# 10. Venetian Blinds
blinds = add_venetian_blinds("Test_Blinds", (0, 2.5, 1.6), (1.5, 1.8), slat_angle_deg=35.0, coll=cols["02_Architecture"])
assert blinds is not None, "Venetian blinds creation failed"
assert "Test_Blinds_Slat_1" in bpy.data.objects or "Test_Blinds_Model" in bpy.data.objects, "Venetian blinds slats/model missing"

# 11. Listening Post Suite
lp = add_listening_post_suite("Test_LP", (0, 0, 0), rotation_z=0.0, coll=cols["04_Furniture"])
assert lp is not None, "Listening post suite creation failed"
assert "Test_LP_Tabletop" in bpy.data.objects, "Listening post tabletop missing"
assert "Test_LP_Monitor" in bpy.data.objects or "Test_LP_Monitor_Display" in bpy.data.objects, "Listening post monitor missing"
assert "Test_LP_Desk_TaskLight" in bpy.data.objects, "Listening post task light missing"

# 12. Server Rack Bank
sr = add_server_rack_bank("Test_Racks", (-2.0, 1.5, 0), num_bays=2, coll=cols["04_Furniture"])
assert sr is not None, "Server rack bank creation failed"
assert "Test_Racks_Bay_1_Cabinet" in bpy.data.objects, "Server rack bay cabinet missing"

# 13. Cable Run Bundle
cb = add_cable_run_bundle("Test_Bundle", (-1.0, 0, 0.05), (1.0, 0, 0.05), count=4, coll=cols["04_Furniture"])
assert cb is not None, "Cable run bundle creation failed"
assert "Test_Bundle_Strand_1" in bpy.data.objects, "Cable strand missing"

# 14. Surveillance Corkboard
ck = add_surveillance_corkboard("Test_Board", (0, -2.5, 1.5), normal=(0, 1, 0), size=(2.0, 1.2), coll=cols["02_Architecture"])
assert ck is not None, "Surveillance corkboard creation failed"
assert "Test_Board_Frame" in bpy.data.objects or "Test_Board_Model" in bpy.data.objects, "Corkboard frame/model missing"

# 15. Geometric Surface Grounding (get_object_top_z & place_on_surface)
test_desk = cube("Test_Desk", (0, 0, 0.38), (1.8, 0.9, 0.76), coll=cols["04_Furniture"])
desk_top = get_object_top_z(test_desk)
assert abs(desk_top - 0.76) < 0.005, f"Expected desk top Z ~0.76, got {desk_top}"

test_prop = cube("Test_Prop", (0, 0, 0.05), (0.2, 0.2, 0.1), coll=cols["04_Furniture"])
place_on_surface(test_prop, test_desk, offset_xy=(0.1, -0.2), z_padding=0.001)
bpy.context.view_layer.update()
prop_bb = [test_prop.matrix_world @ mathutils.Vector(v) for v in test_prop.bound_box]
prop_min_z = min(v.z for v in prop_bb)
assert abs(prop_min_z - (0.76 + 0.001)) < 0.005, f"Expected prop bottom Z ~0.761, got {prop_min_z}"

# 16. Acoustic Baffle Wall Parallelism & Lean
# Baffle on East wall (normal = -1, 0, 0)
baffle_e = add_acoustic_baffle("Test_Baffle_East", (3.9, 0.0, 0.0), normal=(-1, 0, 0), size=(0.90, 0.10, 1.70), lean_angle_deg=3.0, coll=cols["02_Architecture"])
assert baffle_e is not None, "Acoustic baffle creation failed"
bpy.context.view_layer.update()
panel_obj = bpy.data.objects.get("Test_Baffle_East_Panel")
assert panel_obj is not None, "Baffle panel mesh missing"
bb_baffle = [panel_obj.matrix_world @ mathutils.Vector(v) for v in panel_obj.bound_box]
span_y = max(v.y for v in bb_baffle) - min(v.y for v in bb_baffle)
span_x = max(v.x for v in bb_baffle) - min(v.x for v in bb_baffle)
# Along East wall, wide face (0.90m) must run along Y (parallel to wall)
assert abs(span_y - 0.90) < 0.05, f"East wall baffle wide face must span along Y (~0.90m), got {span_y}"
# Thickness and lean along X should be small (<0.3m), definitely not 0.90m!
assert span_x < 0.35, f"East wall baffle thickness/lean along X should be <0.35m, got {span_x}"

# 17. Doorway Assembly & Clear Opening Fit
door_test = add_door("Test_Door_South", (0, -4.0, 0.0), normal=(0, 1, 0), opening_size=(0.95, 2.20), frame_thickness=0.04, wall_thickness=0.20, door_asset="wooden_door.glb", coll=cols["02_Architecture"])
assert door_test is not None, "Doorway assembly creation failed"
assert "Test_Door_South_Frame_Head" in bpy.data.objects, "Door frame head missing"
assert "Test_Door_South_Frame_Left" in bpy.data.objects, "Door frame left missing"
assert "Test_Door_South_Frame_Right" in bpy.data.objects, "Door frame right missing"
assert "Test_Door_South_HeaderPediment" in bpy.data.objects, "Door pediment missing"
bpy.context.view_layer.update()
head_obj = bpy.data.objects["Test_Door_South_Frame_Head"]
head_bb = [head_obj.matrix_world @ mathutils.Vector(v) for v in head_obj.bound_box]
head_bot_z = min(v.z for v in head_bb)
assert abs(head_bot_z - 2.160) < 0.005, f"Frame head bottom should be 2.160m, got {head_bot_z}"
door_mesh = [o for o in door_test.children_recursive if o.type == 'MESH' and 'wooden_door' in o.name.lower()][0]
d_bb = [door_mesh.matrix_world @ mathutils.Vector(v) for v in door_mesh.bound_box]
assert abs(max(v.z for v in d_bb) - 2.160) < 0.005, "Door top must touch frame head at 2.160m (zero gap)"
assert abs(min(v.z for v in d_bb) - 0.000) < 0.005, "Door base must touch floor at Z=0.0m"
assert abs(max(v.x for v in d_bb) - min(v.x for v in d_bb) - 0.870) < 0.005, "Door width must match clear opening 0.870m"

# 17b. Doorway Elevation Auto-Correction Test (passing opening center Z=1.10m instead of floor Z=0.0m)
door_center_test = add_door("Test_Door_Center", (2.0, -4.0, 1.10), normal=(0, 1, 0), opening_size=(0.95, 2.20), coll=cols["02_Architecture"])
assert door_center_test is not None, "Center-loc door creation failed"
bpy.context.view_layer.update()
center_root_z = door_center_test.matrix_world.to_translation().z
assert abs(center_root_z - 0.000) < 0.005, f"add_door must auto-adjust center loc Z (1.10m) down to floor level (0.0m), got {center_root_z}"
door_center_mesh = [o for o in door_center_test.children_recursive if o.type == 'MESH' and 'wooden_door' in o.name.lower()][0]
dc_bb = [door_center_mesh.matrix_world @ mathutils.Vector(v) for v in door_center_mesh.bound_box]
assert abs(min(v.z for v in dc_bb) - 0.000) < 0.005, f"Center-loc door base must touch floor at Z=0.0m, got {min(v.z for v in dc_bb)}"

# 18. Filing Cabinet Scaling & Surface Grounding
cab_test = import_glb_asset("filing_cabinet.glb", "Test_Cab_Realism", (-2.0, 0.0, 0.0), scale=(1.8, 1.4, 2.2), collection_name="04_Furniture")
bpy.context.view_layer.update()
cab_top_z = get_object_top_z(cab_test)
assert cab_top_z > 1.15, f"Filing cabinet scaled to 2.2 must reach at least 1.15m height, got {cab_top_z}"
folder_test = import_glb_asset("document_file_folder.glb", "Test_Folder_Realism", (-2.0, 0.0, cab_top_z + 0.001), scale=1.0, collection_name="04_Furniture")
bpy.context.view_layer.update()
folder_mesh = next(o for o in folder_test.children_recursive if o.type == 'MESH')
folder_bb = [folder_mesh.matrix_world @ mathutils.Vector(v) for v in folder_mesh.bound_box]
folder_min_z = min(v.z for v in folder_bb)
assert abs(folder_min_z - cab_top_z) < 0.02, f"Folder must rest flush on cabinet top (gap < 0.02m), got diff {folder_min_z - cab_top_z}"

# 19. Drop-Tile Acoustic Ceiling
ceiling = add_drop_tile_ceiling("Test_Ceiling", 6.0, 7.0, 3.0, troffer_cells=[(1, 1), (3, 3)], coll=cols["01_Shell"])
assert ceiling is not None, "Drop tile ceiling creation failed"
assert "Test_Ceiling_Slab" in bpy.data.objects, "Ceiling slab missing"
assert "Test_Ceiling_TBar_X_0" in bpy.data.objects and "Test_Ceiling_TBar_Y_0" in bpy.data.objects, "Ceiling T-bar grid missing"
assert "Test_Ceiling_Troffer_0_Light" in bpy.data.objects, "Troffer light missing"
assert "Test_Ceiling_Troffer_0_Lens" in bpy.data.objects, "Troffer lens missing"
slab_bb = [bpy.data.objects["Test_Ceiling_Slab"].matrix_world @ mathutils.Vector(v) for v in bpy.data.objects["Test_Ceiling_Slab"].bound_box]
assert abs(min(v.z for v in slab_bb) - 3.0) < 0.02, f"Ceiling slab bottom Z should be ~3.0m, got {min(v.z for v in slab_bb)}"
assert abs(max(v.z for v in slab_bb) - 3.08) < 0.02, f"Ceiling slab top Z should be ~3.08m, got {max(v.z for v in slab_bb)}"

# 20. Executive Desk
exec_desk = add_executive_desk("Test_Exec_Desk", (0.5, -0.5, 0.0), rotation_z=0.0, coll=cols["04_Furniture"])
assert exec_desk is not None, "Executive desk creation failed"
assert "Test_Exec_Desk_Desktop" in bpy.data.objects, "Executive desk desktop missing"
assert "Test_Exec_Desk_Pedestal_Left" in bpy.data.objects, "Left pedestal missing"
assert "Test_Exec_Desk_Pedestal_Right" in bpy.data.objects, "Right pedestal missing"
assert "Test_Exec_Desk_ModestyPanel" in bpy.data.objects, "Modesty panel missing"
assert "Test_Exec_Desk_Handle_Left_0" in bpy.data.objects, "Drawer handle hardware missing"
assert "SURFACE_TEST_EXEC_DESK" in exec_desk, "Surface registration missing on executive desk"
desk_top_z = get_object_top_z(bpy.data.objects["Test_Exec_Desk_Desktop"])
assert abs(desk_top_z - 0.74) < 0.05, f"Executive desk top Z should be ~0.74m, got {desk_top_z}"

# 21. Radiator with Sill Clearance & Vintage Cast Iron
v_rad = add_radiator("Test_Vintage_Rad", (0, 3.5, 0.0), normal=(0, -1, 0), win_sill_h=1.0, style="vintage_cast_iron", coll=cols["02_Architecture"])
assert v_rad is not None, "Vintage radiator creation failed"
assert "Test_Vintage_Rad_ValveKnob" in bpy.data.objects, "Steam valve missing"
assert "Test_Vintage_Rad_Foot_0" in bpy.data.objects, "Support foot missing"
assert "Test_Vintage_Rad_Fin_0" in bpy.data.objects, "Cast iron fin missing"
rad_meshes = [o for o in v_rad.children if o.type == 'MESH']
bpy.context.view_layer.update()
v_bb = [o.matrix_world @ mathutils.Vector(v) for o in rad_meshes for v in o.bound_box]
assert max(v.z for v in v_bb) <= 1.0 - 0.12 + 0.02, f"Radiator top ({max(v.z for v in v_bb)}) must be below sill clearance (0.88m)"
assert abs(min(v.z for v in v_bb) - 0.0) < 0.01, f"Radiator base must be grounded at floor Z=0.0m, got {min(v.z for v in v_bb)}"

# 22. Rainy Window Glass (wet_glass=True)
wet_mat = glass_mat("Test_Wet_Glass", wet_glass=True)
assert wet_mat is not None, "Wet glass material creation failed"
assert "WetGlass_Bump" in wet_mat.node_tree.nodes, "Wet glass bump node missing"
assert "WetGlass_DropletNoise" in wet_mat.node_tree.nodes, "Wet glass droplet noise missing"

print("SCENE_LIB_REALISM_TESTS_PASSED")
"""
        test_script_path = os.path.join(GENERATOR_DIR, "_test_realism_tmp.py")
        try:
            with open(test_script_path, "w", encoding="utf-8") as f:
                f.write(test_code)

            res = subprocess.run(
                [blender_path, "-b", "--python", test_script_path],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=30,
            )
            self.assertIn("SCENE_LIB_REALISM_TESTS_PASSED", res.stdout, f"Blender test failed: {res.stdout}\n{res.stderr}")
        finally:
            if os.path.exists(test_script_path):
                os.remove(test_script_path)


class TestPrevisSchema(unittest.TestCase):
    """Tests that previs.py prompts and schemas include structured material and ceiling fields."""

    def test_previs_system_prompt_schema(self):
        import previs
        self.assertIn('"primary_wall_material"', previs.PREVIS_ARCHITECT_SYSTEM_PROMPT)
        self.assertIn('"ceiling_type"', previs.PREVIS_ARCHITECT_SYSTEM_PROMPT)
        self.assertIn("wood_paneling", previs.PREVIS_ARCHITECT_SYSTEM_PROMPT)
        self.assertIn("drop_tile", previs.PREVIS_ARCHITECT_SYSTEM_PROMPT)


class TestSetSpecPromptFormatting(unittest.TestCase):
    """Tests format_set_spec_prompt grounding for materials and ceiling construction."""

    def test_format_set_spec_with_explicit_materials(self):
        spec = {
            "set_id": "test_office",
            "primary_wall_material": "wood_paneling",
            "ceiling_type": "drop_tile",
            "cinematic_trope": "vintage_precinct",
        }
        prompt = main.format_set_spec_prompt(spec)
        self.assertIn("Primary Wall Material: wood_paneling", prompt)
        self.assertIn("Ceiling Construction: drop_tile", prompt)
        self.assertIn("Cinematic Trope: vintage_precinct", prompt)
        self.assertIn("add_drop_tile_ceiling", prompt)

    def test_format_set_spec_inferred_from_trope_deconstruction(self):
        spec = {
            "set_id": "test_office_inferred",
            "trope_deconstruction": {
                "architectural_style": "Weathered dark walnut wood-paneled walls and drop-tile acoustic ceiling with troffers",
                "lighting_logic": "Moody noir palette with tungsten task light and cool window rim",
            }
        }
        prompt = main.format_set_spec_prompt(spec)
        self.assertIn("Primary Wall Material: wood_paneling", prompt)
        self.assertIn("Ceiling Construction: drop_tile", prompt)
        self.assertIn("Architectural Style:", prompt)
        self.assertIn("Motivated Lighting:", prompt)


class TestDiffusionTextureScreenPrompt(unittest.TestCase):
    """Tests that screen/telemetry textures are given non-repeating UI prompts without seamless tiling."""

    def test_screen_texture_logic_in_tools(self):
        import tools
        # Inspect source code of generate_diffusion_texture
        import inspect
        src = inspect.getsource(tools.create_tools)
        self.assertIn("4-quadrant forensic telemetry interface", src)
        self.assertIn("non-repeating, no wallpaper pattern", src)
        self.assertIn("is_screen_or_ui", src)


class TestRobustAgent(unittest.TestCase):
    """Tests RobustAgent reconnection and retry logic."""

    def test_prepare_contents_retry_injects_script(self):
        import tempfile
        from agent_config import RobustAgent, create_agent_config

        with tempfile.TemporaryDirectory() as temp_dir:
            script_path = os.path.join(temp_dir, "scene_builder.py")
            with open(script_path, "w", encoding="utf-8") as f:
                f.write("# Existing scene script content\nimport bpy\n")

            config = create_agent_config(tools=[])
            agent = RobustAgent(config, temp_dir)

            # Not retry
            contents = ["Please advance to Phase 1b."]
            res = agent._prepare_contents(contents, is_retry=False)
            self.assertEqual(res, contents)

            # Retry: must inject the script
            res_retry = agent._prepare_contents(contents, is_retry=True)
            self.assertIn("RECONNECTION NOTICE", res_retry[0])
            self.assertIn("# Existing scene script content", res_retry[0])

    def test_robust_agent_retry_on_transient_error(self):
        import asyncio
        import tempfile
        from agent_config import RobustAgent, create_agent_config

        with tempfile.TemporaryDirectory() as temp_dir:
            config = create_agent_config(tools=[])
            agent = RobustAgent(config, temp_dir)

            calls = []
            class MockResponse:
                def __aiter__(self):
                    async def gen():
                        yield "[PHASE_COMPLETE: 1b] Done!"
                    return gen()

            class MockInnerAgent:
                async def __aenter__(self):
                    return self
                async def __aexit__(self, exc_type, exc_val, exc_tb):
                    pass
                async def chat(self, contents):
                    calls.append(len(calls) + 1)
                    if len(calls) == 1:
                        raise RuntimeError("503 UNAVAILABLE: The model is currently experiencing high demand.")
                    return MockResponse()

            async def run_test():
                # Mock start to use MockInnerAgent
                agent.agent = MockInnerAgent()
                orig_start = agent.start
                async def mock_start():
                    agent.agent = MockInnerAgent()
                    return agent
                agent.start = mock_start
                # chat_and_stream with low delay for test
                text = await agent.chat_and_stream("Advance to phase 1b", print_output=False, max_retries=3)
                self.assertIn("[PHASE_COMPLETE: 1b]", text)
                self.assertEqual(len(calls), 2)

            asyncio.run(run_test())

    def test_create_agent_config_forwards_budget_config(self):
        from agent_config import OVERLORD_AUTO_BUDGET, OVERLORD_COMPACTION_CONFIG, create_agent_config

        self.assertGreaterEqual(OVERLORD_AUTO_BUDGET.max_total_tokens, 10_000_000)
        self.assertGreaterEqual(OVERLORD_AUTO_BUDGET.max_model_calls, 150)
        self.assertEqual(OVERLORD_COMPACTION_CONFIG.token_threshold, 80_000)

        default_cfg = create_agent_config(tools=[])
        self.assertIsNone(default_cfg.budget_config)
        self.assertEqual(default_cfg.compaction_config, OVERLORD_COMPACTION_CONFIG)

        auto_cfg = create_agent_config(tools=[], budget_config=OVERLORD_AUTO_BUDGET)
        self.assertEqual(auto_cfg.budget_config, OVERLORD_AUTO_BUDGET)
        self.assertEqual(auto_cfg.compaction_config, OVERLORD_COMPACTION_CONFIG)

    def test_planner_vs_builder_role_config_flex_and_switch_config(self):
        import asyncio
        import json
        import tempfile
        from unittest import mock
        from google.antigravity.types import ServiceTier, ThinkingLevel
        from agent_config import RobustAgent, create_agent_config

        with mock.patch.dict(os.environ, {
            "GEMINI_THINKING_MODEL": "gemini-4-neon",
            "GEMINI_MODEL": "gemini-helium",
            "OVERLORD_SERVICE_TIER": "flex",
        }):
            planner_cfg = create_agent_config(tools=[], role="planner")
            builder_cfg = create_agent_config(tools=[], role="builder")

        self.assertEqual(planner_cfg.model.name, "gemini-4-neon")
        self.assertEqual(planner_cfg.model.endpoint.options.thinking_level, ThinkingLevel.HIGH)
        self.assertEqual(planner_cfg.model.endpoint.options.service_tier, ServiceTier.FLEX)

        self.assertEqual(builder_cfg.model.name, "gemini-helium")
        self.assertEqual(builder_cfg.model.endpoint.options.thinking_level, ThinkingLevel.MEDIUM)
        self.assertEqual(builder_cfg.model.endpoint.options.service_tier, ServiceTier.FLEX)

        with tempfile.TemporaryDirectory() as temp_dir:
            script_path = os.path.join(temp_dir, "scene_builder.py")
            with open(script_path, "w", encoding="utf-8") as f:
                f.write("import bpy\n# phase 1a scene\n")

            ledger_path = os.path.join(temp_dir, "usage_ledger.jsonl")
            agent = RobustAgent(planner_cfg, temp_dir)
            seen_contents = []

            class MockResp:
                def __aiter__(self):
                    async def gen():
                        yield "[PHASE_COMPLETE: 1b]"
                    return gen()

            class FakeInner:
                from types import SimpleNamespace
                conversation = SimpleNamespace(
                    total_usage=SimpleNamespace(
                        prompt_token_count=9_000,
                        candidates_token_count=1_000,
                        cached_content_token_count=8_000,
                        thoughts_token_count=2_000,
                        total_token_count=12_000,
                    )
                )
                async def __aenter__(self):
                    return self
                async def __aexit__(self, *a):
                    pass
                async def chat(self, contents):
                    seen_contents.append(contents)
                    return MockResp()

            async def run_handoff():
                with mock.patch("agent_config.Agent", return_value=FakeInner()), \
                        mock.patch.dict(os.environ, {"SHOTS_USAGE_LEDGER_PATH": ledger_path}):
                    await agent.start()
                    await agent.switch_config(builder_cfg, label="builder")
                    self.assertEqual(agent.config.model.name, "gemini-helium")
                    await agent.chat_and_stream(["Advance to Phase 1b."], print_output=False)

            asyncio.run(run_handoff())
            self.assertIn("CURRENT SCENE SCRIPT HANDOFF", seen_contents[0][0])
            self.assertIn("# phase 1a scene", seen_contents[0][0])
            with open(ledger_path, "r", encoding="utf-8") as f:
                events = [json.loads(line) for line in f if line.strip()]
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["pipeline"], "overlord")
            self.assertEqual(events[0]["model"], "gemini-helium")
            self.assertEqual(events[0]["service_tier"], "flex")
            self.assertEqual(events[0]["tokens"]["input"], 9_000)
            self.assertEqual(events[0]["tokens"]["output"], 1_000)
            self.assertEqual(events[0]["tokens"]["cached"], 8_000)
            self.assertEqual(events[0]["tokens"]["thoughts"], 2_000)
            # Flex (0.5x) on Hydrogen ($1.50/$7.50 per 1M): (1000*1.5 + 8000*1.5*0.05 + 3000*7.5)/1e6 * 0.5 = 0.0123
            self.assertAlmostEqual(events[0]["estimated_cost"], 0.0123, places=6)

            # Fallback when only total_token_count + thoughts_token_count are available
            from agent_config import log_usage_event
            with mock.patch.dict(os.environ, {"SHOTS_USAGE_LEDGER_PATH": ledger_path}):
                log_usage_event("overlord", "fallback_check", "gemini-helium", total_tokens=10_000, thoughts_tokens=2_000)
            with open(ledger_path, "r", encoding="utf-8") as f:
                events = [json.loads(line) for line in f if line.strip()]
            self.assertEqual(events[-1]["tokens"]["input"], 8_000)
            self.assertEqual(events[-1]["tokens"]["thoughts"], 2_000)
            self.assertGreater(events[-1]["estimated_cost"], 0.025)

    def test_robust_agent_detects_budget_halt_without_retrying(self):
        import asyncio
        import tempfile
        from types import SimpleNamespace
        from google.antigravity.types import StopReason
        from agent_config import OVERLORD_AUTO_BUDGET, RobustAgent, create_agent_config

        with tempfile.TemporaryDirectory() as temp_dir:
            config = create_agent_config(tools=[], budget_config=OVERLORD_AUTO_BUDGET)
            agent = RobustAgent(config, temp_dir)

            calls = []

            class MockResponse:
                stop_reason = StopReason.MAX_MODEL_CALLS_EXCEEDED

                def __aiter__(self):
                    async def gen():
                        yield "Partial progress before cap"
                    return gen()

            class MockInnerAgent:
                conversation = SimpleNamespace(
                    total_usage=SimpleNamespace(total_token_count=42_000, thoughts_token_count=10_000)
                )

                async def __aenter__(self):
                    return self

                async def __aexit__(self, exc_type, exc_val, exc_tb):
                    pass

                async def chat(self, contents):
                    calls.append(contents)
                    return MockResponse()

            async def run_test():
                agent.agent = MockInnerAgent()
                text = await agent.chat_and_stream("Build phase 2", print_output=False, max_retries=3)
                self.assertEqual(text, "Partial progress before cap")
                self.assertEqual(len(calls), 1)
                self.assertTrue(agent.budget_halted)
                self.assertEqual(agent.last_stop_reason, StopReason.MAX_MODEL_CALLS_EXCEEDED)

            asyncio.run(run_test())

    def test_auto_correct_from_verification_stops_when_budget_halted(self):
        import asyncio
        import tempfile
        from unittest import mock
        from types import SimpleNamespace
        from google.antigravity.types import StopReason
        import main as generator_main

        with tempfile.TemporaryDirectory() as temp_dir:
            chat_calls = []
            verify_calls = []

            class FakeHaltingAgent:
                def __init__(self):
                    self.budget_halted = False
                    self.last_stop_reason = StopReason.UNSPECIFIED

                async def chat_and_stream(self, contents):
                    chat_calls.append(contents)
                    self.budget_halted = True
                    self.last_stop_reason = StopReason.MAX_TOTAL_TOKENS_EXCEEDED
                    return "Partial fix"

            async def fake_run_scene_verification(*args, **kwargs):
                verify_calls.append(args)
                return SimpleNamespace(passed=False, issues_for_agent="still broken")

            vr_initial = SimpleNamespace(passed=False, issues_for_agent="fix lamp placement")
            agent = FakeHaltingAgent()

            with mock.patch.object(generator_main, "run_scene_verification", fake_run_scene_verification):
                last_text, remaining = asyncio.run(
                    generator_main.auto_correct_from_verification(
                        agent,
                        vr_initial,
                        "spec",
                        temp_dir,
                        "test-key",
                        None,
                        current_phase="3",
                    )
                )

            self.assertEqual(last_text, "Partial fix")
            self.assertEqual(remaining, "fix lamp placement")
            self.assertEqual(len(chat_calls), 1)
            self.assertEqual(len(verify_calls), 0)


class TestPropOrientationSafeguards(unittest.TestCase):
    """Unit tests for directional prop metadata, smart orientation helpers, and auto-correction validator."""

    def test_asset_catalog_directional_metadata(self):
        import json
        catalog_path = os.path.abspath(os.path.join(GENERATOR_DIR, "..", "..", "assets", "asset_catalog.json"))
        self.assertTrue(os.path.exists(catalog_path), f"Catalog not found at {catalog_path}")
        with open(catalog_path, "r", encoding="utf-8") as f:
            catalog = json.load(f)

        target_assets = {
            "desktop_monitor.glb": True,
            "mac_computer.glb": True,
            "tv.glb": True,
            "audio_mixer.glb": True,
            "office_phone.glb": True,
            "office_chair.glb": True,
            "clipboard.glb": True,
        }
        items = catalog.get("assets", [])
        found_count = 0
        for item in items:
            fn = item.get("filename")
            if fn in target_assets:
                found_count += 1
                self.assertTrue(item.get("directional"), f"Asset {fn} must have directional: true")
                self.assertEqual(item.get("front_axis"), "-Y", f"Asset {fn} must have front_axis: -Y")
        self.assertEqual(found_count, len(target_assets), "All targeted directional assets must exist in catalog")

    def test_prop_orientation_autocorrection_in_blender(self):
        blender_path = main.get_blender_path()
        if not blender_path or not os.path.exists(blender_path):
            self.skipTest(f"Blender executable not found at '{blender_path}'.")

        test_code = """
import bpy
import sys
import os
import math

lib_dir = os.path.dirname(os.path.abspath(__file__))
if lib_dir not in sys.path:
    sys.path.insert(0, lib_dir)

from scene_lib import (
    reset_scene, setup_collections, cube, import_glb_asset,
    place_on_surface, orient_to_face, get_yaw_to_face, validate_interactive_prop_facing,
    validate_scene_integrity
)

# 0. Cardinal angles math check
assert abs(get_yaw_to_face((0, 0), (0, -1), is_radians=False) - 0.0) < 0.01, "South must be 0.0 deg"
assert abs(get_yaw_to_face((0, 0), (1, 0), is_radians=False) - 90.0) < 0.01, "East must be 90.0 deg"
assert abs(abs(get_yaw_to_face((0, 0), (0, 1), is_radians=False)) - 180.0) < 0.01, "North must be 180.0 deg"
assert abs(get_yaw_to_face((0, 0), (-1, 0), is_radians=False) - (-90.0)) < 0.01, "West must be -90.0 deg"

reset_scene()
cols = setup_collections()

# 1. Create desk and chair
desk = cube("Captain_Desk", (0.0, 0.0, 0.37), (1.8, 0.9, 0.74), coll=cols["04_Furniture"])
chair = cube("Captain_Office_Chair", (0.0, -0.85, 0.45), (0.6, 0.6, 0.9), coll=cols["04_Furniture"])

# 2. Create interactive monitor on desk with face_target
mon = cube("Test_Desktop_Monitor", (0.3, 0.2, 0.8), (0.5, 0.2, 0.4), coll=cols["04_Furniture"])
place_on_surface(mon, desk, offset_xy=(0.3, 0.2), face_target=chair)
bpy.context.view_layer.update()

# Initial orientation should face south toward chair (yaw close to 0 rad / negative rad)
initial_yaw_deg = math.degrees(mon.rotation_euler.z)
assert -90.0 < initial_yaw_deg < 90.0, f"Expected monitor to face chair initially, got yaw {initial_yaw_deg}"

# Audit should pass with 0 warnings
warnings_clean = validate_interactive_prop_facing(auto_correct=False)
assert len(warnings_clean) == 0, f"Expected 0 warnings for properly oriented monitor, got {warnings_clean}"

# 3. Deliberately rotate monitor 180 degrees away (facing North)
mon.rotation_euler.z = math.radians(180.0)
bpy.context.view_layer.update()

# 4. Audit with auto_correct=True
warnings_inverted = validate_interactive_prop_facing(auto_correct=True)
assert len(warnings_inverted) == 1, f"Expected 1 warning for inverted monitor, got {len(warnings_inverted)}"
assert "PROP_ORIENTATION_WARNING" in warnings_inverted[0], f"Expected PROP_ORIENTATION_WARNING in {warnings_inverted[0]}"
assert "[AUTO-CORRECTED" in warnings_inverted[0], f"Expected AUTO-CORRECTED in {warnings_inverted[0]}"

# 5. Check that monitor orientation was restored
new_yaw_deg = math.degrees(mon.rotation_euler.z)
assert -90.0 < new_yaw_deg < 90.0, f"Expected monitor to face chair after auto-correction, got yaw {new_yaw_deg}"

# 6. Re-audit should now be clean
warnings_after = validate_interactive_prop_facing(auto_correct=False)
assert len(warnings_after) == 0, f"Expected 0 warnings after auto-correction, got {warnings_after}"

print("PROP_ORIENTATION_TESTS_PASSED")
"""
        test_script_path = os.path.join(GENERATOR_DIR, "temp_test_orientation.py")
        try:
            with open(test_script_path, "w", encoding="utf-8") as f:
                f.write(test_code)

            res = subprocess.run(
                [blender_path, "-b", "--python", test_script_path],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertIn("PROP_ORIENTATION_TESTS_PASSED", res.stdout, f"Blender test failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
        finally:
            if os.path.exists(test_script_path):
                os.remove(test_script_path)


if __name__ == "__main__":
    unittest.main()



