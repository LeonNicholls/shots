"""Unit tests for sandboxed LLM Python bespoke hero-prop codegen."""

import os
import sys
import tempfile
import unittest
from unittest import mock

_GEN_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _GEN_DIR not in sys.path:
    sys.path.insert(0, _GEN_DIR)

import hero_codegen  # noqa: E402
from llm_client import LLMResult  # noqa: E402
from solver import SolvedPlacement  # noqa: E402


class TestHeroCodegen(unittest.TestCase):
    def test_ast_validator_blocks_unsafe_constructs_and_accepts_clean_builder(self) -> None:
        clean = """
import math
import scene_lib

def build_hero_prop(root, dims, mat, trim_mat, coll):
    w, d, h = float(dims[0]), float(dims[1]), float(dims[2])
    scene_lib.cube("Base", (0.0, 0.0, h * 0.25), (w, d, h * 0.5), mat, parent=root, coll=coll)
    scene_lib.cylinder("Dial", (0.0, 0.0, h * 0.65), min(w, d) * 0.25, h * 0.3, trim_mat, parent=root, coll=coll)
"""
        ok, errs = hero_codegen.validate_hero_builder_code(clean)
        self.assertTrue(ok, errs)

        bad_cases = [
            "import os\ndef build_hero_prop(root, dims, mat, trim_mat, coll):\n    os.system('echo hi')\n",
            "def build_hero_prop(root, dims, mat, trim_mat, coll):\n    open('/etc/passwd').read()\n",
            "import bpy\ndef build_hero_prop(root, dims, mat, trim_mat, coll):\n    bpy.ops.wm.quit_blender()\n",
            "def build_hero_prop(root, dims, mat, trim_mat, coll):\n    return ().__class__.__bases__\n",
            "def wrong_name(a):\n    return a\n",
        ]
        for bad in bad_cases:
            bad_ok, bad_errs = hero_codegen.validate_hero_builder_code(bad)
            self.assertFalse(bad_ok, f"Expected failure for:\n{bad}")
            self.assertGreater(len(bad_errs), 0)

    def test_generate_bespoke_hero_scripts_writes_validated_script(self) -> None:
        valid_src = """
import scene_lib

def build_hero_prop(root, dims, mat, trim_mat, coll):
    w, d, h = float(dims[0]), float(dims[1]), float(dims[2])
    scene_lib.cube("Chassis", (0.0, 0.0, h * 0.5), (w, d, h), mat, parent=root, coll=coll)
"""
        solved_stub = type(
            "SolvedStub",
            (),
            {
                "placements": [
                    SolvedPlacement(
                        id="reel_tape_recorder",
                        label="Vintage reel-to-reel tape recorder",
                        role="hero_prop",
                        asset_id=None,
                        resolution_mode="primitive_proxy",
                        proxy_shape="box",
                        location_xyz=[0.0, 0.0, 0.75],
                        dims_m=[0.42, 0.30, 0.22],
                        scale_xyz=[1.0, 1.0, 1.0],
                        compass_deg=180.0,
                        yaw_deg=0.0,
                        front_axis="-Y",
                        directional=True,
                        is_desk=False,
                        is_movable_prop=True,
                        prop_id="REEL_TAPE_RECORDER",
                        series_persists=False,
                        material_tint=None,
                    )
                ]
            },
        )()

        calls = {"n": 0}

        def fake_gen(*args, **kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                return LLMResult(data={"python_code": "import subprocess\ndef build_hero_prop(root, dims, mat, trim_mat, coll): pass", "notes": "bad"}, provider="ollama", model="mock", cost_usd=0.001)
            return LLMResult(data={"python_code": valid_src, "notes": "ok"}, provider="ollama", model="mock", cost_usd=0.002)

        with tempfile.TemporaryDirectory() as tmpdir, mock.patch("llm_client.generate_structured_json", side_effect=fake_gen):
            scripts, cost = hero_codegen.generate_bespoke_hero_scripts(
                solved_stub,
                {"description": "1970s wiretap post"},
                tmpdir,
                provider="ollama",
                model="mock",
            )
        self.assertEqual(calls["n"], 2)
        self.assertIn("reel_tape_recorder", scripts)
        self.assertAlmostEqual(cost, 0.003, places=4)
        self.assertEqual(solved_stub.placements[0].bespoke_script_path, scripts["reel_tape_recorder"])

    def test_sandbox_allows_reversed_builtin_and_skips_tiny_props(self) -> None:
        tiny_usb = SolvedPlacement(
            id="usb_drive",
            label="Steel flash drive",
            role="dynamic_prop",
            asset_id=None,
            resolution_mode="primitive_proxy",
            proxy_shape="box",
            location_xyz=[0.0, 0.0, 0.75],
            dims_m=[0.07, 0.04, 0.04],
            scale_xyz=[1.0, 1.0, 1.0],
            compass_deg=180.0,
            yaw_deg=0.0,
            front_axis="-Y",
            directional=False,
            is_desk=False,
            is_movable_prop=True,
            prop_id="USB_DRIVE",
            series_persists=False,
            material_tint=None,
        )
        self.assertFalse(hero_codegen._is_codegen_candidate(tiny_usb))

        src = """
def build_hero_prop(root, dims, mat, trim_mat, coll):
    vals = list(reversed([1, 2, 3]))
    coll["vals"] = vals
    root.children_recursive.append(coll["mesh"])
"""
        with tempfile.TemporaryDirectory() as tmpdir:
            sp = os.path.join(tmpdir, "rev.py")
            with open(sp, "w", encoding="utf-8") as f:
                f.write(src)
            fake_root = type("Root", (), {"children_recursive": []})()
            fake_coll = {"mesh": type("M", (), {"type": "MESH"})()}
            ok, err = hero_codegen.execute_sandboxed_hero_builder(sp, fake_root, (0.3, 0.3, 0.3), None, None, fake_coll)
        self.assertTrue(ok, err)
        self.assertEqual(fake_coll["vals"], [3, 2, 1])

    def test_validator_rejects_children_link(self) -> None:
        bad_src = """
import scene_lib

def build_hero_prop(root, dims, mat, trim_mat, coll):
    box = scene_lib.cube("Body", (0.0, 0.0, 0.2), dims, mat, coll=coll)
    root.children.link(box)
"""
        ok, errs = hero_codegen.validate_hero_builder_code(bad_src)
        self.assertFalse(ok)
        self.assertTrue(any("children.link" in e for e in errs), errs)

    def test_sandbox_rejects_empty_vertex_mesh_and_accepts_populated_mesh(self) -> None:
        src_empty = """
def build_hero_prop(root, dims, mat, trim_mat, coll):
    root.children_recursive.append(coll["mesh"])
"""
        with tempfile.TemporaryDirectory() as tmpdir:
            sp = os.path.join(tmpdir, "mesh_check.py")
            with open(sp, "w", encoding="utf-8") as f:
                f.write(src_empty)

            empty_mesh = type("EmptyM", (), {"type": "MESH", "data": type("D", (), {"vertices": [], "polygons": []})()})()
            fake_root = type("Root", (), {"children_recursive": []})()
            ok, err = hero_codegen.execute_sandboxed_hero_builder(sp, fake_root, (0.3, 0.3, 0.3), None, None, {"mesh": empty_mesh})
            self.assertFalse(ok)
            self.assertIn("no vertices/faces", err)

            pop_mesh = type("PopM", (), {"type": "MESH", "data": type("D", (), {"vertices": [0, 1, 2, 3], "polygons": [0]})()})()
            fake_root2 = type("Root", (), {"children_recursive": []})()
            ok2, err2 = hero_codegen.execute_sandboxed_hero_builder(sp, fake_root2, (0.3, 0.3, 0.3), None, None, {"mesh": pop_mesh})
            self.assertTrue(ok2, err2)

    def test_synthesize_normalizes_tabs_to_spaces(self) -> None:
        mixed_src = "import scene_lib\n\ndef build_hero_prop(root, dims, mat, trim_mat, coll):\n\tw, d, h = dims\n    scene_lib.cube('Body', (0, 0, h*0.5), (w, d, h), mat, parent=root, coll=coll)\n"
        fake_res = LLMResult(data={"python_code": mixed_src, "notes": "ok"}, cost_usd=0.0, provider="mock", model="m")
        with mock.patch("llm_client.generate_structured_json", return_value=fake_res):
            code, errs, _cost = hero_codegen.synthesize_hero_prop_code(
                {"id": "flutes", "label": "Champagne Flutes", "dims_m": [0.2, 0.2, 0.25]},
                {"slug": "PENTHOUSE"},
                provider="ollama",
                model="gemma4:26b",
            )
        self.assertIsNotNone(code, errs)
        self.assertNotIn("\t", code)

    def test_validator_rejects_scene_lib_kwargs_and_accepts_iv_pole_furniture(self) -> None:
        bad_kw_src = """
import scene_lib

def build_hero_prop(root, dims, mat, trim_mat, coll):
    scene_lib.cube("Base", pos=(0, 0, 0.2), size=(0.3, 0.3, 0.3), material=mat, parent=root, coll=coll)
"""
        ok, errs = hero_codegen.validate_hero_builder_code(bad_kw_src)
        self.assertFalse(ok)
        self.assertTrue(any("Invalid keyword argument 'pos='" in e for e in errs), errs)
        self.assertTrue(any("Invalid keyword argument 'size='" in e for e in errs), errs)

        iv_pole = SolvedPlacement(
            id="iv_pole_1",
            label="Medical IV Pole Stand",
            role="furniture",
            asset_id=None,
            resolution_mode="primitive_proxy",
            proxy_shape="cylinder",
            location_xyz=[0.5, 0.5, 0.0],
            dims_m=[0.3, 0.3, 1.8],
            scale_xyz=[1.0, 1.0, 1.0],
            compass_deg=180.0,
            yaw_deg=0.0,
            front_axis="-Y",
            directional=False,
            is_desk=False,
            is_movable_prop=False,
            prop_id=None,
            series_persists=False,
            material_tint=None,
        )
        self.assertTrue(hero_codegen._is_codegen_candidate(iv_pole))

    def test_normalizes_from_mathutils_import_mathutils_and_executes(self) -> None:
        import os
        import tempfile
        from unittest import mock

        bad_import_src = """from mathutils import mathutils
import scene_lib

def build_hero_prop(root, dims, mat, trim_mat, coll):
    v = mathutils.Vector((0.0, 0.0, 0.1))
    scene_lib.cube("Frame", (v.x, v.y, dims[2] * 0.5), dims, mat, parent=root, coll=coll)
"""
        normalized = hero_codegen._normalize_hero_code(bad_import_src)
        self.assertIn("import mathutils", normalized)
        self.assertNotIn("from mathutils import mathutils", normalized)

        ok, errs = hero_codegen.validate_hero_builder_code(normalized)
        self.assertTrue(ok, errs)

        fake_root = mock.MagicMock()
        fake_child = mock.MagicMock()
        fake_child.type = "MESH"
        del fake_child.data  # Use pure-Python mock shortcut in _has_real_geometry
        fake_root.children_recursive = [fake_child]

        fake_mathutils = mock.MagicMock()
        fake_mathutils.Vector = lambda xyz: mock.MagicMock(x=xyz[0], y=xyz[1], z=xyz[2])
        fake_scene_lib = mock.MagicMock()

        with tempfile.TemporaryDirectory() as tmpdir:
            script_path = os.path.join(tmpdir, "frame.py")
            with open(script_path, "w", encoding="utf-8") as f:
                f.write(bad_import_src)
            with mock.patch.dict("sys.modules", {"mathutils": fake_mathutils, "scene_lib": fake_scene_lib}):
                ok_exec, err_exec = hero_codegen.execute_sandboxed_hero_builder(
                    script_path, fake_root, (0.28, 0.08, 0.32), mock.MagicMock(), mock.MagicMock(), mock.MagicMock()
                )
        self.assertTrue(ok_exec, err_exec)
        fake_scene_lib.cube.assert_called_once()

    def test_rejects_bare_cube_cylinder_kwargs_and_reuses_duplicate_stems(self) -> None:
        from types import SimpleNamespace
        from unittest import mock
        import tempfile

        bare_bad_src = """
from scene_lib import cube, cylinder

def build_hero_prop(root, dims, mat, trim_mat, coll):
    cylinder(name="Base", pos=(0, 0, 0.1), radius=0.1, depth=0.2, mat=mat, parent=root, coll=coll)
    cube(name="Body", scale=(0.2, 0.2, 0.2), mat=mat, parent=root, coll=coll)
"""
        ok, errs = hero_codegen.validate_hero_builder_code(bare_bad_src)
        self.assertFalse(ok)
        self.assertTrue(any("Invalid keyword argument 'pos='" in e for e in errs), errs)
        self.assertTrue(any("Invalid keyword argument 'scale='" in e for e in errs), errs)

        def _cand(pid: str, label: str) -> SolvedPlacement:
            return SolvedPlacement(
                id=pid,
                label=label,
                role="hero_prop",
                asset_id=None,
                resolution_mode="primitive_proxy",
                proxy_shape="box",
                location_xyz=[0.0, 0.0, 0.8],
                dims_m=[0.2, 0.2, 0.2],
                scale_xyz=[1.0, 1.0, 1.0],
                compass_deg=180.0,
                yaw_deg=0.0,
                front_axis="-Y",
                directional=False,
                is_desk=False,
                is_movable_prop=False,
                prop_id=None,
                series_persists=False,
                material_tint=None,
            )

        solved = SimpleNamespace(
            placements=[
                _cand("booth_w2_condiments", "Condiment Caddy"),
                _cand("booth_w1_condiments", "Condiment Caddy"),
                _cand("table_e_condiments", "Condiment Caddy"),
                _cand("pie_display_case", "Pie Display Case"),
            ]
        )
        valid_src = """
import scene_lib

def build_hero_prop(root, dims, mat, trim_mat, coll):
    scene_lib.cube("Part", (0.0, 0.0, dims[2] * 0.5), dims, mat, parent=root, coll=coll)
"""
        with tempfile.TemporaryDirectory() as tmpdir:
            with mock.patch.object(
                hero_codegen,
                "synthesize_hero_prop_code",
                return_value=(valid_src, [], 0.01),
            ) as mock_synth:
                generated, total_cost = hero_codegen.generate_bespoke_hero_scripts(
                    solved,
                    {"slug": "INT. DINER - DAY"},
                    tmpdir,
                    provider="ollama",
                    model="gemma4:26b",
                    max_props=4,
                )
        self.assertEqual(mock_synth.call_count, 2)
        self.assertAlmostEqual(total_cost, 0.02, places=4)
        self.assertEqual(set(generated.keys()), {"booth_w2_condiments", "booth_w1_condiments", "table_e_condiments", "pie_display_case"})
        self.assertEqual(generated["booth_w1_condiments"], generated["booth_w2_condiments"])
        self.assertEqual(generated["table_e_condiments"], generated["booth_w2_condiments"])
        self.assertNotEqual(generated["pie_display_case"], generated["booth_w2_condiments"])

    def test_validate_rejects_unlinked_mesh_datablock_and_codegen_uses_fast_role(self) -> None:
        unlinked_code = """
import bpy
import bmesh

def build_hero_prop(root, dims, mat, trim_mat, coll):
    mesh = bpy.data.meshes.new("tray_frame_mesh")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=0.1)
    bm.to_mesh(mesh)
    bm.free()
    return root
"""
        ok_bad, errs_bad = hero_codegen.validate_hero_builder_code(unlinked_code)
        self.assertFalse(ok_bad)
        self.assertTrue(any("bpy.data.objects.new" in e for e in errs_bad), errs_bad)

        linked_code = """
import bpy
import bmesh

def build_hero_prop(root, dims, mat, trim_mat, coll):
    mesh = bpy.data.meshes.new("tray_frame_mesh")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=0.1)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new("tray_frame", mesh)
    coll.objects.link(obj)
    obj.parent = root
    return root
"""
        ok_good, errs_good = hero_codegen.validate_hero_builder_code(linked_code)
        self.assertTrue(ok_good, errs_good)

        seen_kwargs: list[dict] = []

        def fake_gen(*args, **kwargs):
            seen_kwargs.append(kwargs)
            return LLMResult(
                data={"python_code": linked_code, "notes": "ok"},
                provider="ollama",
                model="gemma4:26b",
                cost_usd=0.0,
            )

        with mock.patch("llm_client.generate_structured_json", side_effect=fake_gen):
            code, errs, _cost = hero_codegen.synthesize_hero_prop_code(
                {"id": "silver_tray", "label": "Silver Serving Tray", "dims_m": [0.3, 0.2, 0.04]},
                {"description": "Luxury salon"},
                provider="ollama",
                model="gemma4:26b",
            )
        self.assertIsNotNone(code)
        self.assertEqual(errs, [])
        self.assertEqual(seen_kwargs[0]["role"], "fast")

    def test_normalize_multi_name_self_import_and_block_hallucinated_attrs(self) -> None:
        raw_src = "from mathutils import mathutils, Vector\n"
        norm = hero_codegen._normalize_hero_code(raw_src)
        self.assertEqual(norm, "import mathutils\nfrom mathutils import Vector")

        bad_self = """
from mathutils import mathutils, Vector
import scene_lib

def build_hero_prop(root, dims, mat, trim_mat, coll):
    scene_lib.cube("b", (0, 0, 0.05), (0.1, 0.1, 0.1), mat, parent=root, coll=coll)
    return root
"""
        ok_self, errs_self = hero_codegen.validate_hero_builder_code(bad_self)
        self.assertFalse(ok_self)
        self.assertTrue(any("self-import" in e for e in errs_self), errs_self)

        bad_hallucinated = """
import bpy

def build_hero_prop(root, dims, mat, trim_mat, coll):
    obj = bpy.data.objects.new("x", bpy.data.meshes.new("m"))
    root.may_depend(obj)
    obj.collocation = coll
    return root
"""
        ok_h, errs_h = hero_codegen.validate_hero_builder_code(bad_hallucinated)
        self.assertFalse(ok_h)
        self.assertTrue(any("may_depend" in e for e in errs_h), errs_h)
        self.assertTrue(any("collocation" in e for e in errs_h), errs_h)

    def test_validator_rejects_six_tuple_cube_location(self) -> None:
        bad_src = """
from scene_lib import cube

def build_hero_prop(root, dims, mat, trim_mat, coll):
    w, d, h = dims
    cube("Trim_Top", (0, 0, h/2, w, d, 0.005), (w, d, 0.005), trim_mat, parent=root, coll=coll)
"""
        ok, errs = hero_codegen.validate_hero_builder_code(bad_src)
        self.assertFalse(ok)
        self.assertTrue(any("argument 1 must be a 3-tuple" in e and "got 6 items" in e for e in errs), errs)

    def test_validator_catches_stale_bmesh_lookup_and_undefined_typo(self) -> None:
        stale_bm_src = """
import bmesh
import bpy

def build_hero_prop(root, dims, mat, trim_mat, coll):
    bm = bmesh.new()
    bm.verts.new((0, 0, 0))
    bm.verts.ensure_lookup_table()
    c = bm.verts.new((0, 0, 1))
    bm.faces.new((c, bm.verts[0], bm.verts[0]))
    mesh = bpy.data.meshes.new("m")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new("o", mesh)
    coll.objects.link(obj)
    obj.parent = root
"""
        ok_bm, errs_bm = hero_codegen.validate_hero_builder_code(stale_bm_src)
        self.assertFalse(ok_bm)
        self.assertTrue(any("ensure_lookup_table" in e for e in errs_bm), errs_bm)

        good_bm_src = """
import bmesh
import bpy

def build_hero_prop(root, dims, mat, trim_mat, coll):
    bm = bmesh.new()
    bm.verts.new((0, 0, 0))
    c = bm.verts.new((0, 0, 1))
    bm.verts.ensure_lookup_table()
    bm.faces.new((c, bm.verts[0], bm.verts[0]))
    mesh = bpy.data.meshes.new("m")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new("o", mesh)
    coll.objects.link(obj)
    obj.parent = root
"""
        ok_good, errs_good = hero_codegen.validate_hero_builder_code(good_bm_src)
        self.assertTrue(ok_good, errs_good)

        typo_src = """
from scene_lib import cylinder

def build_hero_prop(root, dims, mat, trim_mat, coll):
    w, d, h = dims
    cylinder("lid", (0, 0, h * 0.5), w * 0.4, h * 0.1, mat, parent=root, coll=cll)
"""
        ok_typo, errs_typo = hero_codegen.validate_hero_builder_code(typo_src)
        self.assertFalse(ok_typo)
        self.assertTrue(any("Undefined identifier 'cll'" in e for e in errs_typo), errs_typo)


if __name__ == "__main__":
    unittest.main()
