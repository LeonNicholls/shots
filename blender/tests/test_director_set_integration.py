#!/usr/bin/env python3
"""
test_director_set_integration.py
================================

Unit tests validating the 5 Director-Set integration components:
1. AST Catalog Duplicate & Ghost Primitive Enforcement (catalog_lint.py)
2. Day/Night Coordinated Lighting State Management (scene_lib.py)
3. Action Zone Coverage Camera Rig Mathematics (camera_rigs.py)
4. Raycast Background Metadata Analysis Contracts (backdrop_analyzer.py)
"""

import math
import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_BLENDER_DIR = os.path.dirname(_HERE)
_GENERATOR_DIR = os.path.join(_BLENDER_DIR, "sets", "generator")

if _GENERATOR_DIR not in sys.path:
    sys.path.insert(0, _GENERATOR_DIR)
if _BLENDER_DIR not in sys.path:
    sys.path.insert(0, _BLENDER_DIR)

from catalog_lint import lint_script_code, CatalogLinter
from camera_rigs import (
    clamp_ots,
    OTS_LATERAL_DEFAULT_M,
    OTS_BEHIND_DEFAULT_M,
)
from backdrop_analyzer import clean_feature_name


class TestCatalogLint(unittest.TestCase):
    """Test AST-based asset catalog duplicate detection and warning logic."""

    def test_duplicate_error_detected(self):
        code = """
import_glb_asset("black_desk_lamp.glb", "Desk_Lamp", (0, 0, 1))
cylinder("Desk_Lamp_Stem", 0.02, 0.4, (0, 0, 1.2))
"""
        errors, warnings = lint_script_code(code)
        self.assertTrue(any(e["type"] == "CATALOG_DUPLICATE_ERROR" for e in errors))
        dup_err = [e for e in errors if e["type"] == "CATALOG_DUPLICATE_ERROR"][0]
        self.assertIn("Desk_Lamp_Stem", dup_err["message"])
        self.assertIn("Desk_Lamp", dup_err["message"])

    def test_procedural_fallback_branch_exempt(self):
        code = """
if os.path.exists("black_desk_lamp.glb"):
    import_glb_asset("black_desk_lamp.glb", "Desk_Lamp", (0, 0, 1))
else:
    cylinder("Desk_Lamp_Stem", 0.02, 0.4, (0, 0, 1.2))
"""
        errors, warnings = lint_script_code(code)
        duplicate_errors = [e for e in errors if e["type"] == "CATALOG_DUPLICATE_ERROR"]
        self.assertEqual(len(duplicate_errors), 0)

    def test_structural_primitives_exempt(self):
        code = """
cube("Wall_North", (4.0, 0.2, 3.0), (0, 2, 1.5))
cube("Wall_South", (4.0, 0.2, 3.0), (0, -2, 1.5))
cube("Floor", (4.0, 4.0, 0.1), (0, 0, 0))
cube("Ceiling", (4.0, 4.0, 0.1), (0, 0, 3.0))
"""
        errors, warnings = lint_script_code(code)
        self.assertEqual(len(errors), 0)
        self.assertEqual(len(warnings), 0)

    def test_location_prefix_isolation(self):
        # Sideboard_Tray and Sideboard_Glass reside on same surface but are different objects
        code = """
import_glb_asset("wine_glass.glb", "Sideboard_Glass_1", (-1.9, 0.35, 0.91))
cylinder("Sideboard_Wine_Cooler", (-1.9, -0.10, 0.99), 0.09, 0.18)
"""
        errors, warnings = lint_script_code(code)
        duplicate_errors = [e for e in errors if e["type"] == "CATALOG_DUPLICATE_ERROR"]
        self.assertEqual(len(duplicate_errors), 0)

    def test_catalog_primitive_error(self):
        code = """
cube("Office_Chair", (0.6, 0.6, 0.9), (0, 0, 0.45))
"""
        errors, warnings = lint_script_code(code)
        self.assertEqual(len(warnings), 0)
        self.assertTrue(any(e["type"] == "CATALOG_PRIMITIVE_ERROR" for e in errors))


class TestCameraRigsMath(unittest.TestCase):
    """Test action zone coverage camera generation mathematics."""

    def test_clamp_ots_within_bounds(self):
        lat, beh = clamp_ots(OTS_LATERAL_DEFAULT_M, OTS_BEHIND_DEFAULT_M)
        self.assertAlmostEqual(lat, OTS_LATERAL_DEFAULT_M)
        self.assertAlmostEqual(beh, OTS_BEHIND_DEFAULT_M)

    def test_clamp_ots_enforces_limits(self):
        lat_too_small, beh_too_small = clamp_ots(0.01, 0.01)
        self.assertGreaterEqual(lat_too_small, 0.15)
        self.assertGreaterEqual(beh_too_small, 0.15)

        lat_too_large, beh_too_large = clamp_ots(5.0, 5.0)
        self.assertLessEqual(lat_too_large, 0.70)
        self.assertLessEqual(beh_too_large, 1.20)

    def test_conversational_proximity_geometry(self):
        # Two zones at (0, 1) and (0, -1)
        pos_a = (0.0, 1.0, 0.74)
        pos_b = (0.0, -1.0, 0.74)
        dist = math.sqrt((pos_a[0] - pos_b[0])**2 + (pos_a[1] - pos_b[1])**2 + (pos_a[2] - pos_b[2])**2)
        # Should be within conversational distance (0.8m to 3.5m)
        self.assertTrue(0.8 <= dist <= 3.5)

        # Eyeline vector from A to B
        eyeline = (pos_b[0] - pos_a[0], pos_b[1] - pos_a[1], pos_b[2] - pos_a[2])
        dir_ab = (eyeline[0] / dist, eyeline[1] / dist, eyeline[2] / dist)
        self.assertAlmostEqual(dir_ab[1], -1.0)
        # Lateral perpendicular vector in XY (dir_ab x Z)
        lateral_vec = (dir_ab[1], -dir_ab[0], 0.0)
        self.assertAlmostEqual(lateral_vec[0], -1.0)
        self.assertAlmostEqual(lateral_vec[1], 0.0)


class TestBackdropAnalyzerContracts(unittest.TestCase):
    """Test raycast background feature cleaning and naming contracts."""

    def test_clean_feature_name(self):
        self.assertEqual(clean_feature_name("obj_filing_cabinet.001"), "filing_cabinet")
        self.assertEqual(clean_feature_name("geo_bookshelf_anchor"), "bookshelf")
        self.assertEqual(clean_feature_name("prop_desk_lamp_02"), "desk_lamp")
        self.assertEqual(clean_feature_name("m_radiator_instance"), "radiator")
        self.assertEqual(clean_feature_name("Wall_North"), "wall_north")


class TestPropAndFocusTargetResolution(unittest.TestCase):
    """Verify camera _FP/_FT rig empties are excluded from prop discovery and voiceover/held subjects resolve to 3D set targets."""

    def test_camera_fp_ft_excluded_and_voiceover_resolved(self):
        import types
        import director_setup
        import render_markers

        class FakeVec:
            def __init__(self, coords=(0.0, 0.0, 0.0)):
                if isinstance(coords, FakeVec):
                    self.x, self.y, self.z = coords.x, coords.y, coords.z
                else:
                    self.x, self.y, self.z = float(coords[0]), float(coords[1]), float(coords[2])

            def copy(self):
                return FakeVec((self.x, self.y, self.z))

            def __add__(self, other):
                return FakeVec((self.x + other.x, self.y + other.y, self.z + other.z))

            def __sub__(self, other):
                return FakeVec((self.x - other.x, self.y - other.y, self.z - other.z))

            def __mul__(self, scalar):
                return FakeVec((self.x * scalar, self.y * scalar, self.z * scalar))

            @property
            def length(self):
                return math.sqrt(self.x ** 2 + self.y ** 2 + self.z ** 2)

        class FakeMatrix:
            def __init__(self, loc):
                self.translation = FakeVec(loc)

            def __matmul__(self, corner):
                c = FakeVec(corner)
                return FakeVec((self.translation.x + c.x, self.translation.y + c.y, self.translation.z + c.z))

        class FakeObj:
            def __init__(self, name, obj_type, loc, props=None):
                self.name = name
                self.type = obj_type
                self.matrix_world = FakeMatrix(loc)
                self.children_recursive = []
                self.parent = None
                self._props = props or {}
                self.bound_box = [(-0.05, -0.05, -0.05), (0.05, 0.05, 0.05)] if obj_type == "MESH" else None

            def get(self, k, default=None):
                return self._props.get(k, default)

        fake_objects = [
            FakeObj("CAM_ECU_CLARA_FP", "EMPTY", (0.0, 0.0, 1.35)),
            FakeObj("CAM_ECU_FOUNTAIN_PEN_FP", "EMPTY", (0.0, 0.0, 1.35)),
            FakeObj("CAM_CU_CARETAKER_NOTEPAD_FP", "EMPTY", (0.0, 0.0, 1.405)),
            FakeObj("CAM_ECU_WATERING_CAN_FP", "EMPTY", (0.0, 0.0, 1.35)),
            FakeObj("CAM_CU_PRUNING_SHEARS_FP", "EMPTY", (0.0, 0.0, 1.405)),
            FakeObj("potting_bench_zone", "EMPTY", (0.0, 2.51, 0.0), {"is_action_zone": True, "facing_deg": 0.0}),
            FakeObj("specimen_shelf_zone", "EMPTY", (-2.51, 2.25, 0.0), {"is_action_zone": True, "facing_deg": 270.0}),
            FakeObj("TERRACOTTA_POTS", "EMPTY", (0.0, 3.57, 0.77), {"is_hero_prop": True}),
            FakeObj("CARE_LETTERS", "EMPTY", (-0.82, 3.35, 0.77), {"is_hero_prop": True}),
            FakeObj("Caretaker_Fountain_Pen", "MESH", (-0.26, 3.21, 0.78)),
            FakeObj("Caretaker_Field_Notepad", "MESH", (-0.08, 3.29, 0.78)),
            FakeObj("Haws_Watering_Vessel_Body", "MESH", (0.98, 3.45, 0.89)),
        ]
        fake_bpy = types.SimpleNamespace(data=types.SimpleNamespace(objects=fake_objects))

        orig_ds_bpy, orig_ds_vec = director_setup.bpy, director_setup.Vector
        orig_rm_bpy = render_markers.bpy
        try:
            director_setup.bpy = fake_bpy
            director_setup.Vector = FakeVec
            render_markers.bpy = fake_bpy

            # 1. render_markers._find_prop_object must ignore CAM_*_FP and match real meshes (or return None for unmodeled)
            self.assertEqual(render_markers._find_prop_object("FOUNTAIN_PEN").name, "Caretaker_Fountain_Pen")
            self.assertEqual(render_markers._find_prop_object("CARETAKER_NOTEPAD").name, "Caretaker_Field_Notepad")
            self.assertEqual(render_markers._find_prop_object("WATERING_CAN").name, "Haws_Watering_Vessel_Body")
            self.assertIsNone(render_markers._find_prop_object("PRUNING_SHEARS"))

            # 2. director_setup.find_prop_or_empty_bounds must find Caretaker_Fountain_Pen at Y=3.21, not CAM_*_FP at (0,0,1.35)
            fpen_loc, _ = director_setup.find_prop_or_empty_bounds("FOUNTAIN_PEN", default_loc=None, prefer_zone=False)
            self.assertIsNotNone(fpen_loc)
            self.assertAlmostEqual(fpen_loc.x, -0.26, places=2)
            self.assertAlmostEqual(fpen_loc.y, 3.21, places=2)

            # 3. Unmodeled prop or voiceover character resolves to placed prop in visual_details
            seq_props = [
                {"id": "TERRACOTTA_POTS", "prompt": "Four weathered hand-thrown red terracotta plant pots with stamped brass number tags."},
                {"id": "CARE_LETTERS", "prompt": "Heavy deckle-edged cream cotton envelopes and folded stationery sheets."},
                {"id": "PRUNING_SHEARS", "prompt": "Forged high-carbon steel bypass pruning shears."},
            ]
            zones = {o.name: o for o in fake_objects if o.get("is_action_zone")}
            shot_clara = {
                "subject": "CLARA",
                "blocking_anchor": "specimen_shelf_zone",
                "visual_details": "At the specimen_shelf_zone, CLARA taps Specimen One of the Four weathered hand-thrown red terracotta plant pots with stamped brass number tags.",
            }
            loc_c, _, eff_id_c = director_setup.resolve_non_char_shot_target(
                "CLARA", shot_clara, seq_props, zones, FakeVec((0, 0, 0)), voice_only_chars={"CLARA", "MARA"}
            )
            self.assertEqual(eff_id_c, "TERRACOTTA_POTS")
            self.assertGreater(loc_c.y, 3.0)

            # 4. Verify all non-room shots in 757869f2-0647-4ae3-b3d3-8e7d88135390 resolve to real 3D prop positions (never origin (0,0,*))
            seq_path = os.path.join(
                os.path.dirname(_BLENDER_DIR),
                "output",
                "757869f2-0647-4ae3-b3d3-8e7d88135390",
                "director",
                "director_sequence.json",
            )
            if os.path.exists(seq_path):
                import json
                with open(seq_path, "r") as f:
                    seq_data = json.load(f)
                all_props = seq_data.get("props", [])
                for shot in seq_data["scenes"][0]["shots"]:
                    subj = shot.get("subject", "room.center")
                    if subj == "room.center" or "master" in subj.lower():
                        continue
                    t_loc, _, eff_id = director_setup.resolve_non_char_shot_target(
                        subj, shot, all_props, zones, FakeVec((0, 0, 0)), voice_only_chars={"CLARA", "MARA"}
                    )
                    self.assertGreater(
                        t_loc.y,
                        3.0,
                        f"{shot['shot_id']} (subj={subj}) resolved to {t_loc.x, t_loc.y, t_loc.z} instead of bench/shelf prop",
                    )
        finally:
            director_setup.bpy = orig_ds_bpy
            director_setup.Vector = orig_ds_vec
            render_markers.bpy = orig_rm_bpy

    def test_ceiling_fixture_excluded_and_tabletop_character_insert_resolved(self):
        import types
        import director_setup
        import render_markers

        class FakeVec:
            def __init__(self, coords=(0.0, 0.0, 0.0)):
                if isinstance(coords, FakeVec):
                    self.x, self.y, self.z = coords.x, coords.y, coords.z
                else:
                    self.x, self.y, self.z = float(coords[0]), float(coords[1]), float(coords[2])

            def copy(self):
                return FakeVec((self.x, self.y, self.z))

            def __add__(self, other):
                return FakeVec((self.x + other.x, self.y + other.y, self.z + other.z))

            def __sub__(self, other):
                return FakeVec((self.x - other.x, self.y - other.y, self.z - other.z))

            def __mul__(self, scalar):
                return FakeVec((self.x * scalar, self.y * scalar, self.z * scalar))

            @property
            def length(self):
                return math.sqrt(self.x ** 2 + self.y ** 2 + self.z ** 2)

        class FakeMatrix:
            def __init__(self, loc):
                self.translation = FakeVec(loc)

            def __matmul__(self, corner):
                c = FakeVec(corner)
                return FakeVec((self.translation.x + c.x, self.translation.y + c.y, self.translation.z + c.z))

        class FakeObj:
            def __init__(self, name, obj_type, loc, props=None, bound_box=None, parent=None):
                self.name = name
                self.type = obj_type
                self.matrix_world = FakeMatrix(loc)
                self.children_recursive = []
                self.parent = parent
                self.users_collection = ()
                self._props = props or {}
                if bound_box is not None:
                    self.bound_box = bound_box
                else:
                    self.bound_box = [(-0.05, -0.05, -0.05), (0.05, 0.05, 0.05)] if obj_type == "MESH" else None

            def get(self, k, default=None):
                return self._props.get(k, default)

        fluor_root = FakeObj("Suspended_Caged_Fluorescent", "EMPTY", (0.0, 0.25, 2.50), {"entity_kind": "ceiling_mounted"})
        fluor_cage = FakeObj("Suspended_Caged_Fluorescent_Cage", "MESH", (0.0, 0.25, 2.50), parent=fluor_root)
        fluor_root.children_recursive = [fluor_cage]

        # Second fixture without entity_kind verifies whole-word tokenization blocks "pen" inside "suspended"
        lamp_mesh = FakeObj("Ceiling_Suspended_Lamp", "MESH", (0.0, -0.25, 2.50))

        table_root = FakeObj("Interrogation_Table", "EMPTY", (0.0, 0.25, 0.0))
        table_slab = FakeObj(
            "Interrogation_Table_TopSlab",
            "MESH",
            (0.0, 0.25, 0.731),
            bound_box=[(-0.75, -0.425, -0.019), (0.75, 0.425, 0.019)],
            parent=table_root,
        )
        table_root.children_recursive = [table_slab]

        confession_sheet = FakeObj(
            "Prop_CONFESSION_SHEET",
            "MESH",
            (0.0, 0.07, 0.756),
            bound_box=[(-0.11, -0.14, -0.005), (0.11, 0.14, 0.005)],
        )
        tourbillon_pouch = FakeObj(
            "Prop_TOURBILLON_POUCH",
            "MESH",
            (0.24, 0.45, 0.764),
            bound_box=[(-0.08, -0.08, -0.015), (0.08, 0.08, 0.015)],
        )
        leather_satchel = FakeObj(
            "Prop_LEATHER_SATCHEL",
            "MESH",
            (0.94, 0.52, 0.17),
            bound_box=[(-0.20, -0.12, -0.17), (0.20, 0.12, 0.17)],
        )
        chair_north = FakeObj(
            "Chair_Detective_North",
            "MESH",
            (0.0, 1.035, 0.44),
            bound_box=[(-0.24, -0.24, -0.44), (0.24, 0.24, 0.44)],
        )
        chair_south = FakeObj(
            "Chair_Suspect_South",
            "MESH",
            (0.0, -0.535, 0.44),
            bound_box=[(-0.24, -0.24, -0.44), (0.24, 0.24, 0.44)],
        )
        detective_zone = FakeObj(
            "detective_seat_zone",
            "EMPTY",
            (0.0, 1.035, 0.0),
            {"is_action_zone": True, "facing_deg": 180.0, "surface_object": "Interrogation_Table"},
        )
        standing_zone = FakeObj(
            "standing_over_table_zone",
            "EMPTY",
            (-1.1, 0.5, 0.0),
            {"is_action_zone": True, "facing_deg": 180.0},
        )

        fake_objects = [
            fluor_root,
            fluor_cage,
            lamp_mesh,
            table_root,
            table_slab,
            confession_sheet,
            tourbillon_pouch,
            leather_satchel,
            chair_north,
            chair_south,
            detective_zone,
            standing_zone,
        ]
        fake_bpy = types.SimpleNamespace(data=types.SimpleNamespace(objects=fake_objects))

        orig_ds_bpy, orig_ds_vec = director_setup.bpy, director_setup.Vector
        orig_rm_bpy = render_markers.bpy
        try:
            director_setup.bpy = fake_bpy
            director_setup.Vector = FakeVec
            render_markers.bpy = fake_bpy

            # 1. Ceiling light / suspended fixtures must never match SIGNING_PEN
            self.assertIsNone(render_markers._find_prop_object("SIGNING_PEN"))
            pen_loc, _ = director_setup.find_prop_or_empty_bounds("SIGNING_PEN", default_loc=None, prefer_zone=False)
            self.assertIsNone(pen_loc)

            seq_props = [
                {"id": "CONFESSION_SHEET", "prompt": "Standard printed confession sheet."},
                {"id": "SIGNING_PEN", "prompt": "Standard institutional matte-black click ballpoint pen."},
                {"id": "COFFEE_CUP", "prompt": "Heavy institutional off-white ceramic coffee mug."},
                {"id": "TOURBILLON_POUCH", "prompt": "Clear heavy-gauge Customs seizure zip-pouch."},
                {"id": "LEATHER_SATCHEL", "prompt": "Worn oxblood-brown leather messenger satchel."},
            ]
            zones = {o.name: o for o in fake_objects if o.get("is_action_zone")}

            # 2. shot_059 tabletop macro across confession sheet must target CONFESSION_SHEET
            shot_059 = {
                "shot_id": "shot_059",
                "shot_type": "INSERT",
                "subject": "SIGNING_PEN",
                "blocking_anchor": "standing_over_table_zone",
                "visual_details": "Macro tabletop insert across confession sheet: PRIYA's gypsum-smudged olive fingers are closed gently around the matte-black barrel of signing pen inside BEN's brass-stained horologist's fingers.",
            }
            loc_59, _, eff_59 = director_setup.resolve_non_char_shot_target(
                "SIGNING_PEN", shot_059, seq_props, zones, FakeVec((0, 0, 0)), char_ids={"PRIYA", "BEN"}
            )
            self.assertEqual(eff_59, "CONFESSION_SHEET")
            self.assertGreaterEqual(loc_59.z, 0.70)
            self.assertLessEqual(loc_59.z, 0.80)

            # 3. shot_055 character-subject tabletop INSERT must resolve to Interrogation_Table surface in front of detective_seat_zone
            shot_055 = {
                "shot_id": "shot_055",
                "shot_type": "INSERT",
                "subject": "PRIYA",
                "blocking_anchor": "detective_seat_zone",
                "visual_details": "Tight tabletop insert: PRIYA's knuckles rest motionless against the scarred dark steel tabletop beside coffee cup, chalky white gypsum plaster dust from leather satchel smudged starkly across her warm olive skin.",
            }
            loc_55, _, eff_55 = director_setup.resolve_non_char_shot_target(
                "PRIYA", shot_055, seq_props, zones, FakeVec((0, 0, 0)), char_ids={"PRIYA", "BEN"}
            )
            self.assertEqual(eff_55, "Interrogation_Table")
            self.assertGreaterEqual(loc_55.x, -0.60)
            self.assertLessEqual(loc_55.x, 0.60)
            self.assertGreaterEqual(loc_55.y, 0.20)
            self.assertLessEqual(loc_55.y, 0.60)
            self.assertGreaterEqual(loc_55.z, 0.74)
            self.assertLessEqual(loc_55.z, 0.78)
        finally:
            director_setup.bpy = orig_ds_bpy
            director_setup.Vector = orig_ds_vec
            render_markers.bpy = orig_rm_bpy


class TestSeatedTablePullbackAndChairPositioning(unittest.TestCase):
    """Verify seated characters and their chairs are pulled back away from overhanging tables when occupied, while unused chairs remain tucked in."""

    def test_seated_table_pullback_and_chair_matching(self):
        import types
        import director_setup

        class FakeVec:
            def __init__(self, coords=(0.0, 0.0, 0.0)):
                if isinstance(coords, FakeVec):
                    self.x, self.y, self.z = coords.x, coords.y, coords.z
                else:
                    self.x, self.y, self.z = float(coords[0]), float(coords[1]), float(coords[2])

            def copy(self):
                return FakeVec((self.x, self.y, self.z))

            def __add__(self, other):
                return FakeVec((self.x + other.x, self.y + other.y, self.z + other.z))

            def __sub__(self, other):
                return FakeVec((self.x - other.x, self.y - other.y, self.z - other.z))

            def __mul__(self, scalar):
                return FakeVec((self.x * scalar, self.y * scalar, self.z * scalar))

            @property
            def length(self):
                return math.sqrt(self.x ** 2 + self.y ** 2 + self.z ** 2)

        class FakeMatrix:
            def __init__(self, loc):
                self.translation = FakeVec(loc)

            def __matmul__(self, corner):
                c = FakeVec(corner)
                return FakeVec((self.translation.x + c.x, self.translation.y + c.y, self.translation.z + c.z))

        class FakeObj:
            def __init__(self, name, obj_type, loc, bbox_half=None, props=None, parent=None):
                self.name = name
                self.type = obj_type
                self.location = FakeVec(loc)
                self.matrix_world = FakeMatrix(loc)
                self.children_recursive = []
                self.parent = parent
                self.hide_render = False
                self.hide_viewport = False
                self.users_collection = []
                self._props = props or {}
                if parent is not None:
                    parent.children_recursive.append(self)
                if bbox_half is not None:
                    hx, hy, hz = bbox_half
                    self.bound_box = [
                        (sx * hx, sy * hy, sz * hz)
                        for sx in (-1.0, 1.0)
                        for sy in (-1.0, 1.0)
                        for sz in (-1.0, 1.0)
                    ]
                else:
                    self.bound_box = None

            def get(self, k, default=None):
                return self._props.get(k, default)

            def __setitem__(self, k, v):
                self._props[k] = v

            def __getitem__(self, k):
                return self._props[k]

        # Simulate house_kitchen geometry:
        # Island_Marble_Top centered at (0.0, 0.15, 0.885) with dims (3.20, 1.40, 0.05) -> Y spans [-0.55, +0.85]
        island_root = FakeObj("Central_Kitchen_Island", "EMPTY", (0.0, 0.15, 0.0))
        island_top = FakeObj("Island_Marble_Top", "MESH", (0.0, 0.15, 0.885), bbox_half=(1.60, 0.70, 0.025), parent=island_root)

        stool_1 = FakeObj("Island_Stool_1", "EMPTY", (-1.02, -0.54, 0.0), props={"asset_file": "kitchen_bar_stool_wood.glb"})
        stool_1_mesh = FakeObj("Island_Stool_1_Mesh", "MESH", (-1.02, -0.54, 0.325), bbox_half=(0.21, 0.21, 0.325), parent=stool_1)

        stool_2 = FakeObj("Island_Stool_2", "EMPTY", (0.0, -0.46, 0.0), props={"asset_file": "kitchen_bar_stool_wood.glb"})
        stool_2_mesh = FakeObj("Island_Stool_2_Mesh", "MESH", (0.0, -0.46, 0.325), bbox_half=(0.21, 0.21, 0.325), parent=stool_2)

        stool_3 = FakeObj("Island_Stool_3", "EMPTY", (1.02, -0.46, 0.0), props={"asset_file": "kitchen_bar_stool_wood.glb"})
        stool_3_mesh = FakeObj("Island_Stool_3_Mesh", "MESH", (1.02, -0.46, 0.325), bbox_half=(0.21, 0.21, 0.325), parent=stool_3)

        fake_objects = [
            island_root,
            island_top,
            stool_1,
            stool_1_mesh,
            stool_2,
            stool_2_mesh,
            stool_3,
            stool_3_mesh,
        ]
        fake_bpy = types.SimpleNamespace(data=types.SimpleNamespace(objects=fake_objects))

        orig_ds_bpy, orig_ds_vec = director_setup.bpy, director_setup.Vector
        try:
            director_setup.bpy = fake_bpy
            director_setup.Vector = FakeVec

            zone_loc = FakeVec((0.0, -0.46, 0.0))
            # 1. Compute pullback when seated at island_seating_side (0.0, -0.46) facing North (0.0 deg)
            pullback = director_setup.compute_seated_table_pullback(zone_loc, 0.0)
            seated_loc = zone_loc + pullback
            # Table south edge is at Y = -0.55; seated_loc.y must be at least 0.35m south of -0.55 (<= -0.90)
            self.assertLessEqual(seated_loc.y, -0.90)
            self.assertAlmostEqual(seated_loc.x, 0.0, places=3)

            # 2. Match the chair object for island_seating_side (should match Island_Stool_2, not Stool_1 or Stool_3)
            matched_chair = director_setup.find_chair_for_zone(zone_loc)
            self.assertIsNotNone(matched_chair)
            self.assertEqual(matched_chair.name, "Island_Stool_2")
            self.assertAlmostEqual(stool_1.location.y, -0.54, places=3)
            self.assertAlmostEqual(stool_3.location.y, -0.46, places=3)

            # 3. Verify get_seat_height_for_zone derives the actual stool top surface height (0.65m) instead of 0.48m fallback
            seat_z = director_setup.get_seat_height_for_zone(zone_loc)
            self.assertAlmostEqual(seat_z, 0.65, places=3)

            # 4. Verify furniture obstacle discovery & collision pushout on the 3.20m-wide kitchen island and barstools
            obstacles = director_setup.discover_furniture_obstacles()
            active_obs = director_setup.get_active_obstacle_boxes(obstacles)
            c_bounds = director_setup.get_central_obstacle_bounds(active_obs)
            self.assertTrue(c_bounds["has_central"])
            self.assertAlmostEqual(c_bounds["sx_min"], -1.60, places=2)
            self.assertAlmostEqual(c_bounds["sx_max"], 1.60, places=2)
            self.assertAlmostEqual(c_bounds["sy_min"], -0.55, places=2)
            self.assertAlmostEqual(c_bounds["sy_max"], 0.85, places=2)
            self.assertFalse(director_setup.has_south_desk_obstacle(active_obs))

            # Old hardcoded narrow-table waypoints (-1.15, -0.50), (-1.15, -0.45), (-1.42, 0.25) must be flagged as colliding
            for bad_xy in ((-1.15, -0.50), (-1.15, -0.45), (-1.42, 0.25), (-1.02, -0.54)):
                hits = director_setup.find_furniture_collisions(bad_xy[0], bad_xy[1], active_obs, posture="standing")
                self.assertGreater(len(hits), 0, f"Expected collision at {bad_xy}, got none")

                pushed = director_setup.resolve_collision_free_pos(
                    FakeVec((bad_xy[0], bad_xy[1], 0.0)),
                    active_obs,
                    posture="standing",
                    room_bounds=(-3.5, 3.5, -3.5, 3.5),
                )
                remaining = director_setup.find_furniture_collisions(pushed.x, pushed.y, active_obs, posture="standing")
                self.assertEqual(len(remaining), 0, f"Pushed pos {(pushed.x, pushed.y)} still collides: {remaining}")
        finally:
            director_setup.bpy = orig_ds_bpy
            director_setup.Vector = orig_ds_vec

    def test_explicit_zone_furniture_bindings_and_movable_props(self):
        """Verify chair_object / seat_pan_z bindings and 08_Dynamic_Props held/surface visibility toggling."""
        import types
        import director_setup

        class FakeVec:
            def __init__(self, coords=(0.0, 0.0, 0.0)):
                if isinstance(coords, FakeVec):
                    self.x, self.y, self.z = coords.x, coords.y, coords.z
                else:
                    self.x, self.y, self.z = float(coords[0]), float(coords[1]), float(coords[2])

            def copy(self):
                return FakeVec((self.x, self.y, self.z))

        class FakeMatrix:
            def __init__(self, loc):
                self.translation = FakeVec(loc)

            def __matmul__(self, corner):
                c = FakeVec(corner)
                return FakeVec((self.translation.x + c.x, self.translation.y + c.y, self.translation.z + c.z))

        class FakeColl:
            def __init__(self, name):
                self.name = name

        class FakeObj:
            def __init__(self, name, obj_type, loc, props=None, collections=None, parent=None, bbox_half=None):
                self.name = name
                self.type = obj_type
                self.location = FakeVec(loc)
                self.matrix_world = FakeMatrix(loc)
                self.children_recursive = []
                self.parent = parent
                if parent is not None:
                    parent.children_recursive.append(self)
                if bbox_half is not None:
                    hx, hy, hz = bbox_half
                    self.bound_box = [
                        (sx * hx, sy * hy, sz * hz)
                        for sx in (-1.0, 1.0)
                        for sy in (-1.0, 1.0)
                        for sz in (-1.0, 1.0)
                    ]
                else:
                    self.bound_box = None
                self._props = dict(props or {})
                self.users_collection = [FakeColl(c) for c in (collections or [])]
                self.hide_viewport = False
                self.hide_render = False
                self.keyframes = []

            def get(self, k, default=None):
                return self._props.get(k, default)

            def __setitem__(self, k, v):
                self._props[k] = v

            def __getitem__(self, k):
                return self._props[k]

            def keyframe_insert(self, data_path="", frame=0):
                val = getattr(self, data_path, None)
                self.keyframes.append((data_path, frame, val))
                return True

        class FakeObjectsList(list):
            def get(self, name, default=None):
                for item in self:
                    if item.name == name:
                        return item
                return default

        suspect_chair = FakeObj(
            "Suspect_Chair",
            "EMPTY",
            (0.0, 0.92, 0.0),
            props={"seat_pan_z": 0.46, "furniture_role": "chair"},
            collections=["04_Furniture"],
        )
        FakeObj("Suspect_Chair_Backrest", "MESH", (0.0, 1.12, 0.68), parent=suspect_chair, collections=["04_Furniture"])

        suspect_zone = FakeObj(
            "suspect_seat_zone",
            "EMPTY",
            (0.0, 0.92, 0.0),
            props={
                "is_action_zone": True,
                "chair_object": "Suspect_Chair",
                "surface_object": "Interrogation_Table",
                "seat_pan_z": 0.46,
            },
            collections=["06_Markers"],
        )
        agent_zone_chair_only = FakeObj(
            "agent_seat_zone",
            "EMPTY",
            (0.0, -0.92, 0.0),
            props={"is_action_zone": True, "chair_object": "Suspect_Chair"},
            collections=["06_Markers"],
        )

        # Movable prop 1: starts on table (default_hidden=False), picked up in beat_2
        prop_bag = FakeObj(
            "Prop_EVIDENCE_BAG",
            "EMPTY",
            (0.12, 0.0, 0.751),
            props={"is_movable_prop": True, "prop_id": "EVIDENCE_BAG", "default_hidden": False},
            collections=["08_Dynamic_Props"],
        )
        prop_bag_mesh = FakeObj(
            "Prop_EVIDENCE_BAG_Mesh",
            "MESH",
            (0.12, 0.0, 0.77),
            parent=prop_bag,
            collections=["08_Dynamic_Props"],
        )

        # Movable prop 2: starts hidden in pocket (default_hidden=True), placed onto table in beat_3
        prop_tin = FakeObj(
            "Prop_GRAVEL_TIN",
            "EMPTY",
            (-0.14, 0.10, 0.751),
            props={"is_movable_prop": True, "prop_id": "GRAVEL_TIN", "default_hidden": True},
            collections=["08_Dynamic_Props"],
        )

        fake_objs = FakeObjectsList([
            suspect_chair,
            suspect_zone,
            agent_zone_chair_only,
            prop_bag,
            prop_bag_mesh,
            prop_tin,
        ])
        fake_bpy = types.SimpleNamespace(data=types.SimpleNamespace(objects=fake_objs))

        orig_ds_bpy, orig_ds_vec = director_setup.bpy, director_setup.Vector
        try:
            director_setup.bpy = fake_bpy
            director_setup.Vector = FakeVec

            # 1. Explicit chair_object resolves directly even if zone_loc is > 0.45m away
            far_loc = FakeVec((0.0, -0.92, 0.0))
            bound_chair = director_setup.find_chair_for_zone(far_loc, zone_obj=agent_zone_chair_only)
            self.assertIs(bound_chair, suspect_chair)
            self.assertEqual(suspect_chair.get("rest_location_xyz"), [0.0, 0.92, 0.0])

            # 2. Explicit seat_pan_z on zone_obj or chair_obj returns exact 0.46m instead of 0.48m fallback
            self.assertAlmostEqual(
                director_setup.get_seat_height_for_zone(FakeVec((0.0, 0.92, 0.0)), zone_obj=suspect_zone),
                0.46,
                places=3,
            )
            self.assertAlmostEqual(
                director_setup.get_seat_height_for_zone(far_loc, zone_obj=agent_zone_chair_only),
                0.46,
                places=3,
            )

            # 2b. Backless barstool (0.854m top) overrides stale 0.444m zone stamp, and explicit 0.854m stamp is honored
            bar_stool_stale = FakeObj("BarStool_2", "EMPTY", (-0.15, 0.60, 0.0), collections=["04_Furniture"])
            FakeObj("BarStool_2_Pad", "MESH", (-0.15, 0.60, 0.427), bbox_half=(0.20, 0.20, 0.427), parent=bar_stool_stale)
            stale_stool_zone = FakeObj(
                "bar_stool_west_zone",
                "EMPTY",
                (-0.15, 0.60, 0.0),
                props={"is_action_zone": True, "chair_object": "BarStool_2", "seat_pan_z": 0.444},
                collections=["06_Markers"],
            )
            fake_objs.extend([bar_stool_stale, stale_stool_zone])
            self.assertAlmostEqual(
                director_setup.get_seat_height_for_zone(FakeVec((-0.15, 0.60, 0.0)), zone_obj=stale_stool_zone),
                0.854,
                places=3,
            )

            backed_chair = FakeObj("Backed_Chair", "EMPTY", (2.0, 0.0, 0.0), collections=["04_Furniture"])
            FakeObj("Backed_Chair_Backrest", "MESH", (2.0, 0.2, 0.45), bbox_half=(0.22, 0.22, 0.45), parent=backed_chair)
            backed_zone = FakeObj(
                "backed_chair_zone",
                "EMPTY",
                (2.0, 0.0, 0.0),
                props={"is_action_zone": True, "chair_object": "Backed_Chair", "seat_pan_z": 0.46},
                collections=["06_Markers"],
            )
            fake_objs.extend([backed_chair, backed_zone])
            self.assertAlmostEqual(
                director_setup.get_seat_height_for_zone(FakeVec((2.0, 0.0, 0.0)), zone_obj=backed_zone),
                0.46,
                places=3,
            )

            explicit_tall_zone = FakeObj(
                "bar_stool_east_zone",
                "EMPTY",
                (1.25, 0.60, 0.0),
                props={"is_action_zone": True, "chair_object": "BarStool_2", "seat_pan_z": 0.854},
                collections=["06_Markers"],
            )
            fake_objs.append(explicit_tall_zone)
            self.assertAlmostEqual(
                director_setup.get_seat_height_for_zone(FakeVec((1.25, 0.60, 0.0)), zone_obj=explicit_tall_zone),
                0.854,
                places=3,
            )

            # 3. Movable prop discovery & beat visibility resolution
            movable = director_setup.discover_movable_props()
            self.assertEqual(set(movable.keys()), {"EVIDENCE_BAG", "GRAVEL_TIN"})

            beat_1 = {
                "beat_id": "beat_1",
                "props": {"EVIDENCE_BAG": {"location": "interrogation_table"}},
                "actors": {"AGENT": {"props_held": []}},
            }
            beat_2 = {
                "beat_id": "beat_2",
                "props": {"EVIDENCE_BAG": {"location": "held_by:AGENT"}},
                "actors": {"AGENT": {"props_held": ["EVIDENCE_BAG"]}},
            }
            beat_3 = {
                "beat_id": "beat_3",
                "props": {
                    "EVIDENCE_BAG": {"location": "interrogation_table"},
                    "GRAVEL_TIN": {"location": "interrogation_table"},
                },
                "actors": {"AGENT": {"props_held": []}},
            }

            # EVIDENCE_BAG: visible on table in beat_1, hidden when held in beat_2, visible again in beat_3
            self.assertFalse(director_setup.resolve_movable_prop_hidden("EVIDENCE_BAG", False, beat_1))
            self.assertTrue(director_setup.resolve_movable_prop_hidden("EVIDENCE_BAG", False, beat_2))
            self.assertFalse(director_setup.resolve_movable_prop_hidden("EVIDENCE_BAG", False, beat_3))

            # GRAVEL_TIN (default_hidden=True): stays hidden in beat_1 & beat_2, becomes visible when placed in beat_3
            self.assertTrue(director_setup.resolve_movable_prop_hidden("GRAVEL_TIN", True, beat_1))
            self.assertTrue(director_setup.resolve_movable_prop_hidden("GRAVEL_TIN", True, beat_2))
            self.assertFalse(director_setup.resolve_movable_prop_hidden("GRAVEL_TIN", True, beat_3))

            # Keyframing propagates hide_render & hide_viewport to child meshes
            director_setup.keyframe_movable_prop_visibility(movable["EVIDENCE_BAG"], True, frame=11)
            self.assertTrue(prop_bag.hide_render)
            self.assertTrue(prop_bag_mesh.hide_render)
            self.assertIn(("hide_render", 11, True), prop_bag_mesh.keyframes)
        finally:
            director_setup.bpy = orig_ds_bpy
            director_setup.Vector = orig_ds_vec


class TestHeldPropAndMacroInsertStaging(unittest.TestCase):
    """Verify unmodeled held-prop inserts resolve to holder MCU and 3D macro inserts focus on the front surface."""

    def test_resolve_held_prop_holder_and_visual_details(self):
        import director_setup

        beat_state = {
            "beat_id": "part1_loose_gravel",
            "actors": {
                "PRIYA": {"character_id": "PRIYA", "zone": "detective_seat_zone", "posture": "seated", "props_held": ["COFFEE_CUP"]},
                "BEN": {"character_id": "BEN", "zone": "suspect_seat_zone", "posture": "seated", "props_held": ["SIGNING_PEN"]},
                "CLARA": {"character_id": "CLARA", "zone": "unknown", "posture": "standing", "props_held": ["VOICE_RECORDER"]},
            },
            "props": {
                "COFFEE_CUP": {"prop_id": "COFFEE_CUP", "location": "held_by:PRIYA"},
                "SIGNING_PEN": {"prop_id": "SIGNING_PEN", "location": "held_by:BEN"},
                "CONFESSION_SHEET": {"prop_id": "CONFESSION_SHEET", "location": "suspect_seat_zone"},
                "VOICE_RECORDER": {"prop_id": "VOICE_RECORDER", "location": "held_by:CLARA"},
            },
        }
        char_ids = ["PRIYA", "BEN", "CLARA"]
        voice_only = {"CLARA"}

        self.assertEqual(
            director_setup.resolve_held_prop_holder_id(
                "COFFEE_CUP", beat_state, char_ids=char_ids, voice_only_chars=voice_only
            ),
            "PRIYA",
        )
        self.assertEqual(
            director_setup.resolve_held_prop_holder_id(
                "SIGNING_PEN", beat_state, char_ids=char_ids, voice_only_chars=voice_only
            ),
            "BEN",
        )
        self.assertIsNone(
            director_setup.resolve_held_prop_holder_id(
                "CONFESSION_SHEET", beat_state, char_ids=char_ids, voice_only_chars=voice_only
            )
        )
        self.assertIsNone(
            director_setup.resolve_held_prop_holder_id(
                "VOICE_RECORDER", beat_state, char_ids=char_ids, voice_only_chars=voice_only
            )
        )

        # Synthetic CoverageValidator template (including malformed prop-as-actor fallback) rewrites cleanly
        rewritten_generic = director_setup.rewrite_visual_details_for_held_prop_mcu(
            "Insert close-up shot of signing pen as tourbillon pouch interacts with, touches, or points towards it.",
            "SIGNING_PEN",
            "BEN",
        )
        self.assertIn("Medium close-up on BEN", rewritten_generic)
        self.assertIn("signing pen", rewritten_generic.lower())
        self.assertNotIn("tourbillon pouch interacts", rewritten_generic.lower())

        # Bespoke scripted insert preserves rich action text while updating shot-scale prefix
        rewritten_bespoke = director_setup.rewrite_visual_details_for_held_prop_mcu(
            "Macro insert on the scarred steel tabletop: BEN's brass-stained horologist thumb freezes dead mid-rub beside the signing pen.",
            "SIGNING_PEN",
            "BEN",
        )
        self.assertTrue(rewritten_bespoke.startswith("Medium close-up"))
        self.assertIn("brass-stained horologist thumb", rewritten_bespoke)

    def test_macro_insert_focus_snaps_to_front_surface_and_buckle_height(self):
        import director_setup

        class SimpleVec:
            def __init__(self, coords=(0.0, 0.0, 0.0)):
                if isinstance(coords, SimpleVec):
                    self.x, self.y, self.z = coords.x, coords.y, coords.z
                else:
                    self.x, self.y, self.z = float(coords[0]), float(coords[1]), float(coords[2])

            def copy(self):
                return SimpleVec((self.x, self.y, self.z))

            def __add__(self, other):
                return SimpleVec((self.x + other.x, self.y + other.y, self.z + other.z))

            def __sub__(self, other):
                return SimpleVec((self.x - other.x, self.y - other.y, self.z - other.z))

            def __mul__(self, scalar):
                return SimpleVec((self.x * scalar, self.y * scalar, self.z * scalar))

            @property
            def length(self):
                return math.sqrt(self.x ** 2 + self.y ** 2 + self.z ** 2)

            def normalized(self):
                ln = self.length
                return SimpleVec((self.x / ln, self.y / ln, self.z / ln)) if ln > 1e-8 else SimpleVec((0.0, 0.0, 0.0))

            def normalize(self):
                n = self.normalized()
                self.x, self.y, self.z = n.x, n.y, n.z
                return self

            def dot(self, other):
                return self.x * other.x + self.y * other.y + self.z * other.z

        orig_ds_bpy, orig_ds_vec = director_setup.bpy, director_setup.Vector
        try:
            director_setup.bpy = None
            director_setup.Vector = SimpleVec

            prop_centroid = SimpleVec((0.35, 0.72, 0.21))
            prop_size = SimpleVec((0.40, 0.28, 0.42))
            vd = "Extreme macro insert under harsh institutional top-light: the heavy solid-brass corner buckle of the leather satchel rests caved inward."

            cam_loc, aim_pos, lens = director_setup.compute_cinematic_framing(
                "INSERT",
                prop_centroid,
                SimpleVec((0.0, -1.0, 1.2)),
                SimpleVec((0.0, 0.0, 0.0)),
                85.0,
                prop_size=prop_size,
                visual_details=vd,
                room_bounds=(-2.1, 2.1, -2.1, 2.1),
            )
            # Buckle macro aims lower than centroid z=0.21 so the lower strap buckle stays well inside the frame
            self.assertLess(aim_pos.z, 0.19)

            surface_ft = director_setup.snap_insert_focus_to_prop_surface(
                "LEATHER_SATCHEL", cam_loc, aim_pos, prop_size
            )
            centroid_dist = (cam_loc - aim_pos).length
            surface_dist = (cam_loc - surface_ft).length
            # Focus plane must advance onto the camera-facing front leather face (~10-16cm closer than interior centroid)
            self.assertLess(surface_dist, centroid_dist - 0.08)
            # Optical axis direction must stay identical (dot product ~ 1.0) so framing does not shift
            dir_orig = (aim_pos - cam_loc).normalized()
            dir_surf = (surface_ft - cam_loc).normalized()
            self.assertGreater(dir_orig.dot(dir_surf), 0.9999)
        finally:
            director_setup.bpy = orig_ds_bpy
            director_setup.Vector = orig_ds_vec


class TestBackdropAnalyzerMannequinBypass(unittest.TestCase):
    """Verify analyze_camera_backdrops steps past foreground Char_* mannequins and filters target cameras."""

    def test_raycast_steps_past_char_mannequins_and_filters_target_cameras(self):
        import types
        import backdrop_analyzer

        class BVec:
            def __init__(self, coords=(0.0, 0.0, 0.0)):
                if isinstance(coords, BVec):
                    self.x, self.y, self.z = coords.x, coords.y, coords.z
                else:
                    self.x, self.y, self.z = float(coords[0]), float(coords[1]), float(coords[2])

            def copy(self):
                return BVec((self.x, self.y, self.z))

            def __add__(self, other):
                return BVec((self.x + other.x, self.y + other.y, self.z + other.z))

            def __radd__(self, other):
                if other == 0:
                    return self.copy()
                return self.__add__(other)

            def __sub__(self, other):
                return BVec((self.x - other.x, self.y - other.y, self.z - other.z))

            def __mul__(self, scalar):
                return BVec((self.x * scalar, self.y * scalar, self.z * scalar))

            def __truediv__(self, scalar):
                return BVec((self.x / scalar, self.y / scalar, self.z / scalar))

            @property
            def length(self):
                return math.sqrt(self.x ** 2 + self.y ** 2 + self.z ** 2)

            def normalized(self):
                ln = self.length
                return BVec((self.x / ln, self.y / ln, self.z / ln)) if ln > 1e-8 else BVec((0.0, 0.0, 0.0))

        class Identity3x3:
            def __matmul__(self, v):
                # Camera looking due North (+Y): local -Z -> +Y, +X -> +X, +Y -> +Z
                return BVec((v.x, -v.z, v.y))

        class FakeCamMat:
            def __init__(self, loc):
                self.translation = BVec(loc)

            def to_3x3(self):
                return Identity3x3()

        class FakeSceneObj:
            def __init__(self, name, obj_type, loc=(0.0, 0.0, 0.0), parent=None, props=None, cam_data=None):
                self.name = name
                self.type = obj_type
                self.matrix_world = FakeCamMat(loc)
                self.parent = parent
                self._props = props or {}
                self.hide_render = False
                self.data = cam_data

            def get(self, k, default=None):
                return self._props.get(k, default)

        char_root = FakeSceneObj("Char_PRIYA", "EMPTY", (0.0, 0.8, 0.0), props={"mannequin_color": "red"})
        char_mesh = FakeSceneObj("Human_Body.001", "MESH", (0.0, 0.8, 1.2), parent=char_root)
        mirror_root = FakeSceneObj("Two_Way_Mirror", "EMPTY", (0.0, 2.2, 1.5))
        mirror_glass = FakeSceneObj("Two_Way_Mirror_Glass", "MESH", (0.0, 2.2, 1.5), parent=mirror_root)

        cam_data = types.SimpleNamespace(lens=85.0, sensor_width=36.0, sensor_height=24.0)
        cam_cu_priya = FakeSceneObj("CAM_CU_PRIYA", "CAMERA", (0.0, -0.5, 1.25), cam_data=cam_data)
        cam_other = FakeSceneObj("CAM_OTHER_UNUSED", "CAMERA", (0.0, 0.0, 1.5), cam_data=cam_data)

        class FakeScene:
            def ray_cast(self, _deps, origin, direction, distance=30.0):
                # Mannequin stands at y=0.8; North observation mirror sits behind her at y=2.2
                if origin.y < 0.79 and direction.y > 0.2:
                    return True, BVec((origin.x, 0.80, origin.z)), BVec((0.0, -1.0, 0.0)), 0, char_mesh, None
                if origin.y < 2.19 and direction.y > 0.2:
                    return True, BVec((origin.x, 2.20, origin.z)), BVec((0.0, -1.0, 0.0)), 0, mirror_glass, None
                return False, BVec((0.0, 0.0, 0.0)), BVec((0.0, 0.0, 1.0)), -1, None, None

        fake_bpy = types.SimpleNamespace(
            context=types.SimpleNamespace(
                evaluated_depsgraph_get=lambda: object(),
                scene=FakeScene(),
            ),
            data=types.SimpleNamespace(objects=[cam_cu_priya, cam_other, char_root, char_mesh, mirror_root, mirror_glass]),
        )

        orig_bpy, orig_vec = backdrop_analyzer.bpy, backdrop_analyzer.Vector
        try:
            backdrop_analyzer.bpy = fake_bpy
            backdrop_analyzer.Vector = BVec

            res = backdrop_analyzer.analyze_camera_backdrops(cameras=[cam_cu_priya])
            self.assertEqual(set(res.keys()), {"CAM_CU_PRIYA"})
            bd = res["CAM_CU_PRIYA"]
            self.assertEqual(bd["background_wall"], "North")
            self.assertTrue(bd["has_observation_mirror"])
            self.assertFalse(bd["has_window"])
            self.assertIn("two_way_mirror", bd["visible_features"])
            for f in bd["visible_features"]:
                self.assertNotIn("char_priya", f)
                self.assertNotIn("human", f)
        finally:
            backdrop_analyzer.bpy = orig_bpy
            backdrop_analyzer.Vector = orig_vec


class TestApproach1InsertTriageAndScreenEdges(unittest.TestCase):
    """Verify director_setup INSERT/hand triage and render_markers 8-sector screen-edge classification."""

    def test_normalize_insert_and_hand_shot_patterns(self):
        import director_setup

        orig_ds_bpy = director_setup.bpy
        try:
            director_setup.bpy = None
            char_ids = ["PRIYA", "BEN", "CLARA"]
            voice_only = {"CLARA"}
            props = [
                {"id": "CONFESSION_SHEET", "prompt": "Typed confession sheet on metal table"},
                {"id": "LEATHER_SATCHEL", "prompt": "Weathered brown leather satchel beside chair"},
                {"id": "TOURBILLON_POUCH", "prompt": "Black velvet watch pouch"},
                {"id": "SIGNING_PEN", "prompt": "Matte black ballpoint signing pen"},
            ]
            beat_state = {
                "beat_id": "beat_1",
                "actors": {
                    "PRIYA": {"character_id": "PRIYA", "zone": "detective_seat_zone", "posture": "seated"},
                    "BEN": {"character_id": "BEN", "zone": "suspect_seat_zone", "posture": "seated", "props_held": ["SIGNING_PEN"]},
                },
                "props": {
                    "CONFESSION_SHEET": {"prop_id": "CONFESSION_SHEET", "location": "suspect_seat_zone"},
                    "LEATHER_SATCHEL": {"prop_id": "LEATHER_SATCHEL", "location": "suspect_seat_zone"},
                    "TOURBILLON_POUCH": {"prop_id": "TOURBILLON_POUCH", "location": "suspect_seat_zone"},
                    "SIGNING_PEN": {"prop_id": "SIGNING_PEN", "location": "held_by:BEN"},
                },
            }

            def fake_bounds(pid):
                if str(pid).strip().upper() == "SIGNING_PEN":
                    return None
                return (0.0, 0.0, 0.75)

            # shot_055: character-subject INSERT -> MCU (50mm) on PRIYA
            s55 = {
                "shot_id": "shot_055",
                "shot_type": "INSERT",
                "subject": "PRIYA",
                "lens_mm": 85,
                "visual_details": "Tight tabletop insert: PRIYA's knuckles rest motionless against the dark steel tabletop.",
            }
            self.assertTrue(
                director_setup.normalize_insert_and_hand_shot(
                    s55, char_ids, voice_only, props, beat_state=beat_state, find_prop_bounds_fn=fake_bounds
                )
            )
            self.assertEqual(s55["shot_type"], "MCU")
            self.assertEqual(s55["subject"], "PRIYA")
            self.assertEqual(s55["lens_mm"], 50)
            self.assertNotIn("interacting_characters", s55)

            # shot_035: held_by:BEN with incidental "beside confession sheet" -> MCU (50mm) on BEN
            s35 = {
                "shot_id": "shot_035",
                "shot_type": "INSERT",
                "subject": "SIGNING_PEN",
                "lens_mm": 85,
                "visual_details": "Macro tabletop insert beside confession sheet: BEN's thumb rubs over the pen barrel.",
            }
            self.assertTrue(
                director_setup.normalize_insert_and_hand_shot(
                    s35, char_ids, voice_only, props, beat_state=beat_state, find_prop_bounds_fn=fake_bounds
                )
            )
            self.assertEqual(s35["shot_type"], "MCU")
            self.assertEqual(s35["subject"], "BEN")
            self.assertEqual(s35["lens_mm"], 50)
            self.assertNotIn("interacting_characters", s35)

            # shot_059: held_by:BEN manipulated across CONFESSION_SHEET by PRIYA & BEN -> CONFESSION_SHEET + ["PRIYA", "BEN"]
            s59 = {
                "shot_id": "shot_059",
                "shot_type": "INSERT",
                "subject": "SIGNING_PEN",
                "lens_mm": 85,
                "visual_details": "Macro tabletop insert across confession sheet: PRIYA's fingers close gently over BEN's fingers clear of the signature block.",
            }
            self.assertTrue(
                director_setup.normalize_insert_and_hand_shot(
                    s59, char_ids, voice_only, props, beat_state=beat_state, find_prop_bounds_fn=fake_bounds
                )
            )
            self.assertEqual(s59["shot_type"], "INSERT")
            self.assertEqual(s59["subject"], "CONFESSION_SHEET")
            self.assertEqual(s59["interacting_characters"], ["PRIYA", "BEN"])

            # shot_006: placed prop INSERT with limb contact -> interacting_characters = ["BEN"]
            s06 = {
                "shot_id": "shot_006",
                "shot_type": "INSERT",
                "subject": "CONFESSION_SHEET",
                "visual_details": "High-angle tabletop insert: BEN's splayed fingertips press into confession sheet.",
            }
            self.assertTrue(
                director_setup.normalize_insert_and_hand_shot(
                    s06, char_ids, voice_only, props, beat_state=beat_state, find_prop_bounds_fn=fake_bounds
                )
            )
            self.assertEqual(s06["interacting_characters"], ["BEN"])

            # shot_027: CoverageValidator boilerplate -> cleaned 0-human prop detail
            s27 = {
                "shot_id": "shot_027",
                "shot_type": "INSERT",
                "subject": "LEATHER_SATCHEL",
                "visual_details": "Insert close-up shot of zipper pocket as PRIYA interacts with, touches, or points towards it.",
            }
            self.assertTrue(
                director_setup.normalize_insert_and_hand_shot(
                    s27, char_ids, voice_only, props, beat_state=beat_state, find_prop_bounds_fn=fake_bounds
                )
            )
            self.assertEqual(s27["visual_details"], "Close-up insert detail shot of leather satchel resting in position.")
            self.assertNotIn("interacting_characters", s27)

            # shot_016: pure 0-human still life -> no mutation, no interacting_characters
            s16 = {
                "shot_id": "shot_016",
                "shot_type": "INSERT",
                "subject": "TOURBILLON_POUCH",
                "visual_details": "Tight macro tabletop insert: black velvet pouch sits centered.",
            }
            self.assertFalse(
                director_setup.normalize_insert_and_hand_shot(
                    s16, char_ids, voice_only, props, beat_state=beat_state, find_prop_bounds_fn=fake_bounds
                )
            )
            self.assertNotIn("interacting_characters", s16)
        finally:
            director_setup.bpy = orig_ds_bpy

    def test_classify_screen_edge_from_cam_delta(self):
        import render_markers

        self.assertEqual(render_markers.classify_screen_edge_from_cam_delta(1.0, 0.0), "right")
        self.assertEqual(render_markers.classify_screen_edge_from_cam_delta(-1.0, 0.0), "left")
        self.assertEqual(render_markers.classify_screen_edge_from_cam_delta(0.0, 1.0), "top")
        self.assertEqual(render_markers.classify_screen_edge_from_cam_delta(0.0, -1.0), "bottom")
        self.assertEqual(render_markers.classify_screen_edge_from_cam_delta(1.0, 1.0), "top_right")
        self.assertEqual(render_markers.classify_screen_edge_from_cam_delta(-1.0, 1.0), "top_left")
        self.assertEqual(render_markers.classify_screen_edge_from_cam_delta(-1.0, -1.0), "bottom_left")
        self.assertEqual(render_markers.classify_screen_edge_from_cam_delta(1.0, -1.0), "bottom_right")
        self.assertEqual(render_markers.classify_screen_edge_from_cam_delta(0.0, 0.0), "bottom")

    def test_architectural_door_frame_and_baffle_never_match_unmodeled_props_or_motifs(self):
        import types
        import director_setup
        import render_markers

        class FakeVec:
            def __init__(self, coords=(0.0, 0.0, 0.0)):
                if isinstance(coords, FakeVec):
                    self.x, self.y, self.z = coords.x, coords.y, coords.z
                else:
                    self.x, self.y, self.z = float(coords[0]), float(coords[1]), float(coords[2])

            def copy(self):
                return FakeVec((self.x, self.y, self.z))

        class FakeMatrix:
            def __init__(self, loc):
                self.translation = FakeVec(loc)

            def __matmul__(self, corner):
                c = FakeVec(corner)
                return FakeVec((self.translation.x + c.x, self.translation.y + c.y, self.translation.z + c.z))

        class FakeColl:
            def __init__(self, name):
                self.name = name

        class FakeObj:
            def __init__(self, name, obj_type, loc, props=None, bound_box=None, parent=None, colls=()):
                self.name = name
                self.type = obj_type
                self.matrix_world = FakeMatrix(loc)
                self.children_recursive = []
                self.parent = parent
                self.users_collection = tuple(FakeColl(c) for c in colls)
                self._props = props or {}
                if bound_box is not None:
                    self.bound_box = bound_box
                else:
                    self.bound_box = [(-0.05, -0.05, -0.05), (0.05, 0.05, 0.05)] if obj_type == "MESH" else None

            def get(self, k, default=None):
                return self._props.get(k, default)

        door_root = FakeObj(
            "Door_East",
            "EMPTY",
            (3.2, 2.0952, 0.0),
            {"wall_category": "doorway", "entity_kind": "floor_standing"},
            colls=("02_Architecture",),
        )
        door_frame_head = FakeObj(
            "Door_East_Frame_Head",
            "MESH",
            (3.2, 2.0952, 2.1275),
            parent=door_root,
            colls=("02_Architecture",),
        )
        door_root.children_recursive = [door_frame_head]

        # Untagged bare door lintel / wall panel meshes (testing structural-token guard even without tags)
        bare_door_lintel = FakeObj("Door_North_Frame_Head", "MESH", (0.0, 3.8, 2.1))
        bare_acoustic_panel = FakeObj("Acoustic_Wall_Panel", "MESH", (0.0, -3.8, 1.5))

        baffle_root = FakeObj(
            "Baffle_South_1",
            "EMPTY",
            (-1.46, -3.856, 0.0),
            {"wall_category": "baffle", "entity_kind": "wall_mounted"},
            colls=("02_Architecture",),
        )
        baffle_panel = FakeObj(
            "Baffle_South_1_Panel",
            "MESH",
            (-1.46, -3.856, 1.65),
            parent=baffle_root,
            colls=("02_Architecture",),
        )
        baffle_root.children_recursive = [baffle_panel]

        wall_art_frame = FakeObj("Framed_Wall_Art_Frame", "MESH", (-2.0, 0.0, 1.6))

        real_ledger = FakeObj(
            "Prop_PROVENANCE_LEDGER",
            "MESH",
            (0.0, -0.02, 0.77),
            {"is_movable_prop": True, "prop_id": "PROVENANCE_LEDGER"},
        )
        fountain_pen = FakeObj("Caretaker_Fountain_Pen", "MESH", (-0.26, 3.21, 0.78))

        fake_objects = [
            door_root,
            door_frame_head,
            bare_door_lintel,
            bare_acoustic_panel,
            baffle_root,
            baffle_panel,
            wall_art_frame,
            real_ledger,
            fountain_pen,
        ]
        fake_bpy = types.SimpleNamespace(data=types.SimpleNamespace(objects=fake_objects))

        orig_ds_bpy, orig_ds_vec = director_setup.bpy, director_setup.Vector
        orig_rm_bpy = render_markers.bpy
        try:
            director_setup.bpy = fake_bpy
            director_setup.Vector = FakeVec
            render_markers.bpy = fake_bpy

            self.assertIsNone(render_markers._find_prop_object("GILDED_RIPPLE_FRAME"))
            self.assertIsNone(director_setup.find_prop_or_empty_bounds("GILDED_RIPPLE_FRAME", default_loc=None, prefer_zone=False)[0])

            self.assertIsNone(render_markers._find_prop_object("DUTCH_OAK_PANEL"))
            self.assertIsNone(director_setup.find_prop_or_empty_bounds("DUTCH_OAK_PANEL", default_loc=None, prefer_zone=False)[0])

            self.assertEqual(render_markers._find_prop_object("PROVENANCE_LEDGER").name, "Prop_PROVENANCE_LEDGER")
            self.assertEqual(render_markers._find_prop_object("FOUNTAIN_PEN").name, "Caretaker_Fountain_Pen")
        finally:
            director_setup.bpy = orig_ds_bpy
            director_setup.Vector = orig_ds_vec
            render_markers.bpy = orig_rm_bpy

    def test_montage_slate_png_and_metadata_helper(self):
        import json
        import tempfile
        import render_markers

        with tempfile.TemporaryDirectory() as tmpdir:
            beauty_path = os.path.join(tmpdir, "beauty.png")
            depth_path = os.path.join(tmpdir, "depth.png")
            metadata_path = os.path.join(tmpdir, "metadata.json")
            shot_entry = {
                "shot_id": "shot_023",
                "shot_type": "INSERT",
                "subject": "GILDED_RIPPLE_FRAME",
                "is_montage": True,
                "montage_veracity": "embellished",
                "motifs": ["GILDED_RIPPLE_FRAME", "AMBER_SIZE_POT"],
                "montage_characters": [],
            }

            render_markers.write_montage_slate_artifacts(
                shot_id="shot_023",
                marker_name="shot_023",
                start_frame=221,
                res_w=320,
                res_h=180,
                shot_entry=shot_entry,
                beauty_path=beauty_path,
                depth_path=depth_path,
                metadata_path=metadata_path,
            )

            with open(beauty_path, "rb") as bf:
                self.assertEqual(bf.read(8), b"\x89PNG\r\n\x1a\n")
            with open(depth_path, "rb") as df:
                self.assertEqual(df.read(8), b"\x89PNG\r\n\x1a\n")
            with open(metadata_path, "r", encoding="utf-8") as mf:
                meta = json.load(mf)
            self.assertTrue(meta["is_montage"])
            self.assertEqual(meta["montage_veracity"], "embellished")
            self.assertIsNone(meta["camera_backdrop"])
            self.assertEqual(meta["characters_in_frame"], [])
            self.assertEqual(
                [p["prop_id"] for p in meta["props_in_frame"]],
                ["GILDED_RIPPLE_FRAME", "AMBER_SIZE_POT"],
            )
            self.assertEqual(meta["props_in_frame"][0]["object_name"], "Motif_GILDED_RIPPLE_FRAME")


class TestBedEdgeSeating(unittest.TestCase):
    """Verify beds classify as seated furniture and seat actors on the open South foot edge."""

    def test_bed_edge_seat_and_stand_transition(self):
        import director_setup

        self.assertEqual(director_setup.classify_furniture_mesh_name("Queen_Bed", "Bed_Mesh"), "chair")

        obstacles = [
            {
                "name": "Queen_Bed",
                "kind": "chair",
                "x_min": -0.807,
                "x_max": 0.807,
                "y_min": 0.191,
                "y_max": 2.210,
                "z_min": 0.0,
                "z_max": 0.55,
            }
        ]
        room_bounds = (-2.25, 2.25, -2.25, 2.25)

        bed_seat = director_setup.resolve_bed_edge_seat(
            (0.0, 0.641),
            "bed_main",
            obstacles,
            room_bounds=room_bounds,
            chair_name="Queen_Bed",
        )
        self.assertIsNotNone(bed_seat)
        self.assertEqual(bed_seat["edge"], "south")
        self.assertEqual(bed_seat["yaw_deg"], 180.0)
        self.assertEqual(bed_seat["lat_axis"], (1.0, 0.0))
        self.assertAlmostEqual(bed_seat["xy"][0], 0.0, places=3)
        self.assertAlmostEqual(bed_seat["xy"][1], 0.321, places=3)

        # Even at +/-42 deg seated hip pivot, calves (~0.26m ahead of pelvis) stay outside mattress y_min=0.191
        for pivot_deg in (-42.0, 0.0, 42.0):
            yaw_rad = math.radians(bed_seat["yaw_deg"] + pivot_deg)
            calf_y = bed_seat["xy"][1] + 0.26 * math.cos(yaw_rad)
            self.assertLess(calf_y, 0.14)
            self.assertLess(calf_y, 0.191)

        stand_xy = director_setup.resolve_chair_side_stand_xy(
            (-0.32, 0.321),
            180.0,
            (1.202, 0.95),
            obstacles,
            room_bounds,
        )
        self.assertAlmostEqual(stand_xy[0], -0.32, places=2)
        self.assertLess(stand_xy[1], 0.191 - 0.28)
        self.assertEqual(
            director_setup.find_furniture_collisions(stand_xy[0], stand_xy[1], obstacles, posture="standing"),
            [],
        )

    def test_discover_room_bounds_supports_floor_main_and_ignores_subslabs(self):
        import types
        import director_setup

        class FakeVec:
            def __init__(self, x, y, z):
                self.x, self.y, self.z = float(x), float(y), float(z)

            def copy(self):
                return FakeVec(self.x, self.y, self.z)

        class FakeMat:
            def __init__(self, dx=0.0, dy=0.0, dz=0.0):
                self.dx, self.dy, self.dz = dx, dy, dz

            def __matmul__(self, v):
                return FakeVec(v.x + self.dx, v.y + self.dy, v.z + self.dz)

        subslab = types.SimpleNamespace(
            name="Closet_SubSlab",
            type="MESH",
            dimensions=FakeVec(0.75, 1.40, 0.10),
            location=FakeVec(-2.7, -0.75, -0.05),
            bound_box=[(-0.375, -0.7, -0.05), (0.375, 0.7, 0.05)],
            matrix_world=FakeMat(-2.7, -0.75, -0.05),
        )
        vestibule = types.SimpleNamespace(
            name="Hall_Vestibule_SubSlab",
            type="MESH",
            dimensions=FakeVec(1.5, 0.85, 0.10),
            location=FakeVec(-1.35, -2.8, -0.05),
            bound_box=[(-0.75, -0.425, -0.05), (0.75, 0.425, 0.05)],
            matrix_world=FakeMat(-1.35, -2.8, -0.05),
        )
        floor_main = types.SimpleNamespace(
            name="Floor_Main",
            type="MESH",
            dimensions=FakeVec(4.8, 4.8, 0.10),
            location=FakeVec(0.0, 0.0, -0.05),
            bound_box=[(-2.4, -2.4, -0.05), (2.4, 2.4, 0.05)],
            matrix_world=FakeMat(0.0, 0.0, -0.05),
        )

        class FakeObjects(list):
            def get(self, name):
                for item in self:
                    if item.name == name:
                        return item
                return None

        fake_bpy = types.SimpleNamespace(
            data=types.SimpleNamespace(objects=FakeObjects([subslab, vestibule, floor_main]))
        )
        orig_bpy, orig_vec = director_setup.bpy, director_setup.Vector
        try:
            director_setup.bpy = fake_bpy
            director_setup.Vector = lambda coords: FakeVec(*coords)
            bounds = director_setup.discover_room_bounds()
        finally:
            director_setup.bpy = orig_bpy
            director_setup.Vector = orig_vec

        self.assertEqual(bounds, (-2.08, 2.08, -2.08, 2.08))

    def test_discover_furniture_obstacles_uses_chair_vertices_over_inflated_bbox(self):
        import types
        import director_setup

        class FakeVec:
            def __init__(self, x, y, z):
                self.x, self.y, self.z = float(x), float(y), float(z)

            def copy(self):
                return FakeVec(self.x, self.y, self.z)

        class IdentityMat:
            def __matmul__(self, v):
                return FakeVec(v.x, v.y, v.z)

        bed_root = types.SimpleNamespace(
            name="Queen_Bed",
            parent=None,
            location=FakeVec(0.0, 1.2, 0.0),
        )
        # Actual mesh vertices start at y_min=0.191, whereas bound_box corners span inflated y_min=0.03
        bed_mesh = types.SimpleNamespace(
            name="Blanket.001",
            type="MESH",
            parent=bed_root,
            hide_render=False,
            hide_viewport=False,
            location=FakeVec(0.0, 1.2, 0.0),
            matrix_world=IdentityMat(),
            bound_box=[(-0.918, 0.03, -0.635), (0.888, 2.501, 1.597)],
            data=types.SimpleNamespace(
                vertices=[
                    types.SimpleNamespace(co=FakeVec(-0.807, 0.191, 0.0)),
                    types.SimpleNamespace(co=FakeVec(0.807, 2.210, 0.55)),
                ]
            ),
        )

        fake_bpy = types.SimpleNamespace(data=types.SimpleNamespace(objects=[bed_root, bed_mesh]))
        orig_bpy, orig_vec = director_setup.bpy, director_setup.Vector
        try:
            director_setup.bpy = fake_bpy
            director_setup.Vector = lambda coords: FakeVec(*coords)
            obs = director_setup.discover_furniture_obstacles()
        finally:
            director_setup.bpy = orig_bpy
            director_setup.Vector = orig_vec

        self.assertEqual(len(obs), 1)
        self.assertEqual(obs[0]["name"], "Queen_Bed")
        self.assertAlmostEqual(obs[0]["y_min"], 0.191, places=3)
        self.assertAlmostEqual(obs[0]["y_max"], 2.210, places=3)

    def test_ms_camera_on_center_room_bed_stays_in_front_hemisphere(self):
        import math
        import director_setup

        class SimpleVec:
            def __init__(self, coords=(0.0, 0.0, 0.0)):
                if isinstance(coords, SimpleVec):
                    self.x, self.y, self.z = coords.x, coords.y, coords.z
                else:
                    self.x, self.y, self.z = float(coords[0]), float(coords[1]), float(coords[2])

            def copy(self):
                return SimpleVec((self.x, self.y, self.z))

            def __add__(self, other):
                return SimpleVec((self.x + other.x, self.y + other.y, self.z + other.z))

            def __sub__(self, other):
                return SimpleVec((self.x - other.x, self.y - other.y, self.z - other.z))

            def __mul__(self, scalar):
                return SimpleVec((self.x * scalar, self.y * scalar, self.z * scalar))

            def __rmul__(self, scalar):
                return self.__mul__(scalar)

            def __truediv__(self, scalar):
                return SimpleVec((self.x / scalar, self.y / scalar, self.z / scalar))

            def __neg__(self):
                return SimpleVec((-self.x, -self.y, -self.z))

            @property
            def length(self):
                return math.sqrt(self.x ** 2 + self.y ** 2 + self.z ** 2)

            def normalized(self):
                ln = self.length
                return SimpleVec((self.x / ln, self.y / ln, self.z / ln)) if ln > 1e-8 else SimpleVec((0.0, 0.0, 0.0))

            def normalize(self):
                n = self.normalized()
                self.x, self.y, self.z = n.x, n.y, n.z
                return self

            def dot(self, other):
                return self.x * other.x + self.y * other.y + self.z * other.z

            def cross(self, other):
                return SimpleVec((
                    self.y * other.z - self.z * other.y,
                    self.z * other.x - self.x * other.z,
                    self.x * other.y - self.y * other.x,
                ))

        orig_ds_bpy, orig_ds_vec = director_setup.bpy, director_setup.Vector
        try:
            director_setup.bpy = None
            director_setup.Vector = SimpleVec
            cam_loc, _, _ = director_setup.compute_cinematic_framing(
                "MS",
                SimpleVec((0.0, 0.32, 1.28)),
                SimpleVec((1.20, 0.95, 1.59)),
                SimpleVec((0.0, 0.0, 0.0)),
                lens_mm=50.0,
                subject_yaw=280.0,
                subject_torso_yaw=222.0,
                room_bounds=(-2.08, 2.08, -2.08, 2.08),
                shot_index=64,
            )
        finally:
            director_setup.bpy = orig_ds_bpy
            director_setup.Vector = orig_ds_vec

        self.assertGreaterEqual(cam_loc.x, -2.08)
        self.assertLessEqual(cam_loc.x, 2.08)
        self.assertGreaterEqual(cam_loc.y, -2.08)
        self.assertLessEqual(cam_loc.y, 2.08)

        subj_fwd = (-math.sin(math.radians(280.0)), math.cos(math.radians(280.0)))
        dx = cam_loc.x - 0.0
        dy = cam_loc.y - 0.32
        norm = math.hypot(dx, dy)
        dot = subj_fwd[0] * (dx / norm) + subj_fwd[1] * (dy / norm)
        self.assertGreaterEqual(dot, 0.40)

    def test_facing_deg_east_west_converts_to_blender_actor_yaw(self):
        import math
        import director_setup
        # Compass CW facing_deg: 0=North (+Y), 90=East (+X), 180=South (-Y), 270=West (-X)
        # Blender CCW yaw_deg:   0=North (+Y), 90=West (-X), 180=South (-Y), 270=East (+X)
        self.assertAlmostEqual(director_setup.facing_deg_to_actor_yaw(0.0), 0.0)
        self.assertAlmostEqual(director_setup.facing_deg_to_actor_yaw(90.0), 270.0)
        self.assertAlmostEqual(director_setup.facing_deg_to_actor_yaw(180.0), 180.0)
        self.assertAlmostEqual(director_setup.facing_deg_to_actor_yaw(270.0), 90.0)

        bench_zone = {"facing_deg": 90.0, "chair_object": "Limestone_Memorial_Bench", "seat_pan_z": 0.46}
        yaw_east = director_setup.zone_facing_to_actor_yaw(bench_zone)
        self.assertAlmostEqual(yaw_east, 270.0)
        rad_yaw = math.radians(yaw_east)
        # Actor forward vector (-sin(yaw), cos(yaw)) must point East (+1, 0), not West (-1, 0)
        self.assertAlmostEqual(-math.sin(rad_yaw), 1.0, places=5)
        self.assertAlmostEqual(math.cos(rad_yaw), 0.0, places=5)

        yaw_only_zone = {"yaw_deg": 270.0}
        self.assertAlmostEqual(director_setup.zone_facing_to_actor_yaw(yaw_only_zone), 270.0)

        class _FakeBenchZone(dict):
            location = (-4.31, -0.18, 0.0)
            rotation_euler = (0.0, 0.0, 0.0)

        z_obj = _FakeBenchZone({"facing_deg": 90.0, "seat_pan_z": 0.46, "archetype_tags": "['single_seated']"})
        _, _, _, fwd_x, fwd_y = director_setup._zone_face_pose(z_obj)
        self.assertAlmostEqual(fwd_x, 1.0, places=5)
        self.assertAlmostEqual(fwd_y, 0.0, places=5)

    def test_resolve_movable_prop_hidden_gates_cross_episode_props(self):
        import director_setup
        active_ep1 = {"ESCROW_DEED", "SPEAKERPHONE"}
        # Prop belonging to another episode is hidden even when default_hidden=False
        self.assertTrue(
            director_setup.resolve_movable_prop_hidden(
                "EP5_USB_DRIVE",
                default_hidden=False,
                beat_state=None,
                active_sequence_prop_ids=active_ep1,
            )
        )
        # Prop active in current episode is revealed even if default_hidden=True
        self.assertFalse(
            director_setup.resolve_movable_prop_hidden(
                "ESCROW_DEED",
                default_hidden=True,
                beat_state=None,
                active_sequence_prop_ids=active_ep1,
            )
        )
        # Held by character in beat_state still hides tabletop mesh even when in active_sequence_prop_ids
        self.assertTrue(
            director_setup.resolve_movable_prop_hidden(
                "ESCROW_DEED",
                default_hidden=False,
                beat_state={"props": {"ESCROW_DEED": {"location": "held_by:HANNAH"}}},
                active_sequence_prop_ids=active_ep1,
            )
        )

    def test_resolve_transition_start_zone(self):
        import director_setup
        # Single-zone NSS blocking (start_zone echoes destination zone) falls back to origin beat's zone
        self.assertEqual(
            director_setup.resolve_transition_start_zone(
                {"start_zone": "anxious_pacing_zone", "zone": "anxious_pacing_zone"},
                {"zone": "waiting_chair_w_zone"},
                "anxious_pacing_zone",
                is_absent_start=False,
            ),
            "waiting_chair_w_zone",
        )
        # Explicit from_zone -> to_zone arrow preserves b_actor.start_zone
        self.assertEqual(
            director_setup.resolve_transition_start_zone(
                {"start_zone": "door_zone", "zone": "board_south_seat_zone"},
                {"zone": "board_east_seat_zone"},
                "board_south_seat_zone",
                is_absent_start=False,
            ),
            "door_zone",
        )
        # Arriving actor ignores stale origin_actor.zone and stays at target start_zone or end_z
        self.assertEqual(
            director_setup.resolve_transition_start_zone(
                {"start_zone": "door_zone", "zone": "door_zone"},
                {"zone": "behind_bar_zone"},
                "door_zone",
                is_absent_start=True,
            ),
            "door_zone",
        )
        # Stationary actor returns end_z when origin matches destination
        self.assertEqual(
            director_setup.resolve_transition_start_zone(
                {"start_zone": "board_west_seat_zone", "zone": "board_west_seat_zone"},
                {"zone": "board_west_seat_zone"},
                "board_west_seat_zone",
                is_absent_start=False,
            ),
            "board_west_seat_zone",
        )

    def test_compute_safe_headroom_z_drop(self):
        import director_setup
        # Normal MS distance keeps full 0.24m drop
        self.assertAlmostEqual(
            director_setup.compute_safe_headroom_z_drop(0.24, 2.29, 35.0),
            0.24,
            places=4,
        )
        # Close MS end-frame (shot_064: dist=1.085m) clamps drop to keep upper-third headroom (~0.138m)
        close_drop = director_setup.compute_safe_headroom_z_drop(0.24, 1.085, 35.0)
        self.assertLess(close_drop, 0.16)
        self.assertAlmostEqual(close_drop, 0.1381, places=3)
        # Close rising MS (shot_112: dist=1.494m) clamps drop (~0.190m)
        rise_drop = director_setup.compute_safe_headroom_z_drop(0.24, 1.494, 35.0)
        self.assertLess(rise_drop, 0.21)
        self.assertAlmostEqual(rise_drop, 0.1901, places=3)

    def test_resolve_actor_overlap_xy(self):
        import director_setup
        tavern_bounds = (-4.5, 4.5, -4.5, 4.5)
        bar_stool_obs = [
            {
                "name": "BarStool_2",
                "kind": "chair",
                "x_min": -0.35,
                "x_max": 0.05,
                "y_min": 0.40,
                "y_max": 0.80,
            }
        ]

        # Case 1: two standing tavern actors overlapping near bar_counter_center_zone / bar_stool_west_zone
        safe_standing = director_setup.resolve_actor_overlap_xy(
            mover_xy=(-0.64, 0.60),
            other_xys=[(-0.58, 0.68)],
            anchor_xy=(-0.64, 0.60),
            furniture_obstacles=bar_stool_obs,
            posture="standing",
            room_bounds=tavern_bounds,
        )
        self.assertIsNotNone(safe_standing)
        self.assertGreaterEqual(math.hypot(safe_standing[0] - (-0.58), safe_standing[1] - 0.68), 0.55)
        self.assertLessEqual(math.hypot(safe_standing[0] - (-0.64), safe_standing[1] - 0.60), 1.25)
        self.assertEqual(
            director_setup.find_furniture_collisions(safe_standing[0], safe_standing[1], bar_stool_obs, posture="standing"),
            [],
        )

        # Case 2: standing actor at bar_counter_center_zone vs seated actor at bar_stool_west_zone (0.44m apart)
        safe_vs_seated = director_setup.resolve_actor_overlap_xy(
            mover_xy=(-0.58, 0.68),
            other_xys=[(-0.15, 0.60)],
            anchor_xy=(-0.58, 0.68),
            furniture_obstacles=bar_stool_obs,
            posture="standing",
            room_bounds=tavern_bounds,
        )
        self.assertIsNotNone(safe_vs_seated)
        self.assertGreaterEqual(math.hypot(safe_vs_seated[0] - (-0.15), safe_vs_seated[1] - 0.60), 0.55)
        self.assertLessEqual(math.hypot(safe_vs_seated[0] - (-0.58), safe_vs_seated[1] - 0.68), 1.25)
        self.assertEqual(
            director_setup.find_furniture_collisions(safe_vs_seated[0], safe_vs_seated[1], bar_stool_obs, posture="standing"),
            [],
        )

    def test_backfill_armature_baseline_before_frame(self):
        import types
        import director_setup

        class _FakeKP:
            def __init__(self, x):
                self.co = types.SimpleNamespace(x=x)

        class _FakeFC:
            def __init__(self, data_path, xs):
                self.data_path = data_path
                self.keyframe_points = [_FakeKP(x) for x in xs]

        class _FakePoseBone:
            def __init__(self, name, loc=(0.0, 0.0, 0.0), rot_mode="XYZ", rot_euler=(0.0, 0.0, 0.0), rot_quat=(1.0, 0.0, 0.0, 0.0)):
                self.name = name
                self.location = loc
                self.rotation_mode = rot_mode
                self.rotation_euler = rot_euler
                self.rotation_quaternion = rot_quat
                self.inserted = []

            def keyframe_insert(self, data_path="", frame=0):
                val = getattr(self, data_path)
                self.inserted.append((data_path, frame, tuple(val)))

        bones = {
            "root": _FakePoseBone("root", loc=(0.0, 0.0, 0.315)),
            "head": _FakePoseBone("head", rot_euler=(0.2, 0.0, 0.0)),
            "spine01": _FakePoseBone("spine01", rot_mode="QUATERNION", rot_quat=(0.9, 0.1, 0.0, 0.0)),
        }
        # head rotation was already keyed at F1 (head-aim); root & spine01 have no keyframes before F161
        fake_action = types.SimpleNamespace(
            fcurves=[_FakeFC('pose.bones["head"].rotation_euler', [1.0, 10.0])]
        )
        fake_arm = types.SimpleNamespace(
            pose=types.SimpleNamespace(bones=bones),
            animation_data=types.SimpleNamespace(action=fake_action),
        )
        baseline = {
            "bones": {
                "root": {"loc": (0.0, 0.0, 0.0), "rot_mode": "XYZ", "rot_euler": (0.0, 0.0, 0.0), "rot_quat": (1.0, 0.0, 0.0, 0.0)},
                "head": {"loc": (0.0, 0.0, 0.0), "rot_mode": "XYZ", "rot_euler": (0.0, 0.0, 0.0), "rot_quat": (1.0, 0.0, 0.0, 0.0)},
                "spine01": {"loc": (0.0, 0.0, 0.0), "rot_mode": "QUATERNION", "rot_euler": (0.0, 0.0, 0.0), "rot_quat": (1.0, 0.0, 0.0, 0.0)},
            }
        }
        count = director_setup._backfill_armature_baseline_before_frame(fake_arm, 161, baseline)
        self.assertGreater(count, 0)
        # root gets baseline (0,0,0) stamped at frames 0 and 160, then its current value (0,0,0.315) is preserved
        self.assertIn(("location", 0, (0.0, 0.0, 0.0)), bones["root"].inserted)
        self.assertIn(("location", 160, (0.0, 0.0, 0.0)), bones["root"].inserted)
        self.assertEqual(bones["root"].location, (0.0, 0.0, 0.315))
        # head rotation was already keyed before F161, so it must NOT be overwritten
        self.assertFalse(any(dp == "rotation_euler" for dp, _, _ in bones["head"].inserted))
        # spine01 quaternion baseline stamped cleanly
        self.assertIn(("rotation_quaternion", 0, (1.0, 0.0, 0.0, 0.0)), bones["spine01"].inserted)
        self.assertIn(("rotation_quaternion", 160, (1.0, 0.0, 0.0, 0.0)), bones["spine01"].inserted)
        self.assertEqual(bones["spine01"].rotation_quaternion, (0.9, 0.1, 0.0, 0.0))

    def test_get_seat_height_prefers_measured_cushion_when_stale(self):
        import types
        import unittest.mock as mock
        import director_setup

        class _V:
            def __init__(self, xyz):
                self.x, self.y, self.z = float(xyz[0]), float(xyz[1]), float(xyz[2])

        class _Mat:
            def __init__(self, xyz):
                self.translation = _V(xyz)

            def __matmul__(self, pt):
                return _V((self.translation.x + pt.x, self.translation.y + pt.y, self.translation.z + pt.z))

        chair = types.SimpleNamespace(
            name="chair_north",
            type="EMPTY",
            matrix_world=_Mat((0.0, 2.6, 0.0)),
            children_recursive=[],
            get=lambda k, d=None: {"asset_file": "office_chair.glb"}.get(k, d),
        )
        zone = types.SimpleNamespace(
            name="board_head_zone",
            get=lambda k, d=None: {"seat_pan_z": 0.50, "chair_object": "chair_north"}.get(k, d),
        )
        orig_bpy = director_setup.bpy
        try:
            director_setup.bpy = types.SimpleNamespace(data=types.SimpleNamespace(objects=[chair]))
            with mock.patch.object(director_setup, "find_chair_for_zone", return_value=chair), \
                 mock.patch.object(director_setup, "measure_chair_seat_pan_z", return_value=0.42):
                # |0.42 - 0.50| = 0.08 > 0.04 -> prefers measured cushion top (0.42m)
                self.assertAlmostEqual(
                    director_setup.get_seat_height_for_zone(_V((0.0, 2.6, 0.0)), zone_obj=zone),
                    0.42,
                    places=3,
                )
            with mock.patch.object(director_setup, "find_chair_for_zone", return_value=chair), \
                 mock.patch.object(director_setup, "measure_chair_seat_pan_z", return_value=0.48):
                # |0.48 - 0.50| = 0.02 <= 0.04 -> preserves explicit zone seat_pan_z (0.50m)
                self.assertAlmostEqual(
                    director_setup.get_seat_height_for_zone(_V((0.0, 2.6, 0.0)), zone_obj=zone),
                    0.50,
                    places=3,
                )
            with mock.patch.object(director_setup, "find_chair_for_zone", return_value=chair), \
                 mock.patch.object(director_setup, "measure_chair_seat_pan_z", return_value=None):
                # No mesh measurement available -> preserves explicit zone seat_pan_z (0.50m)
                self.assertAlmostEqual(
                    director_setup.get_seat_height_for_zone(_V((0.0, 2.6, 0.0)), zone_obj=zone),
                    0.50,
                    places=3,
                )
        finally:
            director_setup.bpy = orig_bpy

    def test_is_handheld_prop_insert_ignores_handwriting_and_surface_resting(self):
        import director_setup
        # shot_032 phrasing: handwriting idiom + explicitly resting on the walnut table
        self.assertFalse(
            director_setup.is_handheld_prop_insert({
                "visual_details": (
                    "Close insert on the Precinct Incident Sheet resting on the walnut table "
                    "with 20:15 and 20:20 written in Hassan's blocky hand and the classification box left blank."
                )
            })
        )
        # Pure handwriting idiom even without surface clause
        self.assertFalse(
            director_setup.is_handheld_prop_insert({
                "visual_details": "Macro insert on the ledger entry scrawled in her tight hand."
            })
        )
        # Genuine handheld prompts
        self.assertTrue(
            director_setup.is_handheld_prop_insert({
                "visual_details": "Close insert of the brass key resting in Claire's open palm."
            })
        )
        self.assertTrue(
            director_setup.is_handheld_prop_insert({
                "visual_details": "Macro insert of the evidence pouch held in his hand beneath fluorescent light."
            })
        )

    def test_resolve_insert_proxy_geometry(self):
        import director_setup
        # Non-document tokens guard against ID/prompt false positives
        self.assertEqual(
            director_setup.resolve_insert_proxy_geometry(
                "BRASS_RECEIPT_STAMP",
                {"name": "Brass Receipt Stamp", "prompt": "Heavy brass stamp pressing a manila form"},
            ),
            ((0.11, 0.065, 0.028), "metallic"),
        )
        self.assertEqual(
            director_setup.resolve_insert_proxy_geometry(
                "KEYCARD_READER",
                {"name": "Keycard Reader", "prompt": "Electronic reader with printed entry log tape"},
            ),
            ((0.11, 0.065, 0.028), "metallic"),
        )
        # prop_id wins even if prompt mentions a brass stamp
        self.assertEqual(
            director_setup.resolve_insert_proxy_geometry(
                "PRECINCT_INCIDENT_SHEET",
                {"name": "Incident Sheet", "prompt": "Paper sheet stamped with a brass stamp"},
            ),
            ((0.216, 0.279, 0.002), "paper"),
        )
        self.assertEqual(
            director_setup.resolve_insert_proxy_geometry("PENSION_STUB"),
            ((0.14, 0.09, 0.002), "paper"),
        )
        self.assertEqual(
            director_setup.resolve_insert_proxy_geometry("HARDSHIP_FOLDERS"),
            ((0.24, 0.31, 0.010), "manila"),
        )
        self.assertEqual(
            director_setup.resolve_insert_proxy_geometry("NOVEMBER_BINDER"),
            ((0.24, 0.30, 0.032), "binder"),
        )
        self.assertEqual(
            director_setup.resolve_insert_proxy_geometry("PLAT_MAP_ROLL_42"),
            ((0.36, 0.26, 0.003), "paper"),
        )
        self.assertEqual(
            director_setup.resolve_insert_proxy_geometry("LOG_2021_B"),
            ((0.24, 0.30, 0.032), "binder"),
        )
        self.assertEqual(
            director_setup.resolve_insert_proxy_geometry("BRASS_KEY"),
            ((0.11, 0.065, 0.028), "metallic"),
        )


if __name__ == "__main__":
    unittest.main()
