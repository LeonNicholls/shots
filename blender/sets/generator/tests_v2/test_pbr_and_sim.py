"""Unit tests for AI PBR texture synthesis + caching and SIM prompt guidance injection."""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

from PIL import Image

_GEN_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _GEN_DIR not in sys.path:
    sys.path.insert(0, _GEN_DIR)

import comfyui_client  # noqa: E402
import pbr_textures  # noqa: E402
import sim_metrics  # noqa: E402
import texture_maps  # noqa: E402


class TestPbrAndSim(unittest.TestCase):
    def test_synthesize_pbr_textures_generates_maps_hits_cache_and_handles_opt_out(self) -> None:
        solved_stub = type(
            "SolvedStub",
            (),
            {
                "palette": {
                    "wall_style": "exposed_brick",
                    "wall_rgb": [0.55, 0.30, 0.22],
                    "floor_style": "hardwood",
                    "floor_rgb": [0.28, 0.18, 0.12],
                }
            },
        )()
        spec = {"slug": "INT. LOFT - DAY", "description": "Brick loft"}

        calls = {"n": 0}

        def fake_comfy_tex(prompt: str, output_path: str, width: int = 1024, height: int = 1024, seed=None) -> str:
            calls["n"] += 1
            os.makedirs(os.path.dirname(output_path), exist_ok=True)
            Image.new("RGB", (16, 16), (140, 95, 70)).save(output_path, "PNG")
            return output_path

        with tempfile.TemporaryDirectory() as tmpdir:
            cache_dir = os.path.join(tmpdir, "tex_cache")
            sess_dir = os.path.join(tmpdir, "session")

            with mock.patch.object(comfyui_client, "generate_texture", side_effect=fake_comfy_tex), \
                 mock.patch.object(comfyui_client, "free_vram_if_dirty"):
                res1 = pbr_textures.synthesize_set_pbr_textures(
                    solved_stub,
                    spec,
                    sess_dir,
                    provider="ollama",
                    image_provider="comfyui",
                    cache_dir=cache_dir,
                    enabled=True,
                )
            self.assertEqual(calls["n"], 2)
            for surf in ("wall", "floor"):
                self.assertIn(surf, res1)
                self.assertTrue(os.path.isfile(res1[surf]["diffuse"]))
                self.assertTrue(os.path.isfile(res1[surf]["normal"]))
                self.assertTrue(os.path.isfile(res1[surf]["roughness"]))

            # Second run hits style cache with 0 generator calls
            with mock.patch.object(comfyui_client, "generate_texture", side_effect=AssertionError("Should use cache")), \
                 mock.patch.object(comfyui_client, "free_vram_if_dirty"):
                res2 = pbr_textures.synthesize_set_pbr_textures(
                    solved_stub,
                    spec,
                    sess_dir,
                    provider="ollama",
                    image_provider="comfyui",
                    cache_dir=cache_dir,
                    enabled=True,
                )
            self.assertEqual(res1, res2)

            # Opt-out returns {}
            self.assertEqual(
                pbr_textures.synthesize_set_pbr_textures(solved_stub, spec, sess_dir, cache_dir=cache_dir, enabled=False),
                {},
            )

            # Offline backend degrades cleanly to {}
            with mock.patch.object(comfyui_client, "generate_texture", side_effect=ConnectionError("offline")), \
                 mock.patch.object(comfyui_client, "free_vram_if_dirty"):
                res_err = pbr_textures.synthesize_set_pbr_textures(
                    solved_stub,
                    spec,
                    sess_dir,
                    cache_dir=os.path.join(tmpdir, "empty_cache"),
                    enabled=True,
                )
            self.assertEqual(res_err, {})

    def test_load_overlord_sim_guidance_filters_active_and_respects_budget(self) -> None:
        guidance = sim_metrics.load_overlord_sim_guidance()
        self.assertIn("BLUEPRINT_COMPLETENESS_AND_ANCHORS", guidance)
        self.assertIn("HULL_ENCLOSURE_AND_WINGS", guidance)
        self.assertLessEqual(len(guidance), 2200)

        with tempfile.TemporaryDirectory() as tmpdir:
            sim_p = os.path.join(tmpdir, "sim.json")
            with open(sim_p, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "schema_version": 1,
                        "harness": "blender/sets/generator",
                        "problems": [
                            {
                                "problem_id": "PRUNED_RULE",
                                "symptom": "Old v1 bug",
                                "entries": [{"entry_id": "e1", "status": "pruned", "modification": "Should not appear"}],
                            },
                            {
                                "problem_id": "ACTIVE_RULE",
                                "symptom": "Bad facing",
                                "entries": [{"entry_id": "e2", "status": "active", "modification": "Use cardinal snap"}],
                            },
                        ],
                    },
                    f,
                )
            filtered = sim_metrics.load_overlord_sim_guidance(sim_p)
            self.assertIn("ACTIVE_RULE", filtered)
            self.assertNotIn("PRUNED_RULE", filtered)

    def test_surface_texture_prompt_excludes_scene_objects_and_narrative(self) -> None:
        prompt = pbr_textures._surface_texture_prompt(
            "wall",
            "cream_silk_over_walnut_wainscoting",
            [0.82, 0.78, 0.68],
            {
                "slug": "INT. PENTHOUSE - NIGHT",
                "description": "Wide shot with rainy windows, laptop, brass lamp, and speakerphone on desk.",
            },
        ).lower()
        self.assertIn("cream silk over walnut wainscoting", prompt)
        self.assertNotIn("laptop", prompt)
        self.assertNotIn("speakerphone", prompt)
        self.assertNotIn("rainy", prompt)

    def test_floor_prompt_strips_rug_overlay_and_trim_border_removes_dark_edge(self) -> None:
        floor_prompt = pbr_textures._surface_texture_prompt(
            "floor",
            "herringbone_walnut_parquet_with_persian_rug",
            [0.24, 0.20, 0.17],
            {},
        ).lower()
        self.assertIn("herringbone walnut parquet", floor_prompt)
        self.assertNotIn("persian", floor_prompt)
        self.assertNotIn("rug", floor_prompt)

        with tempfile.TemporaryDirectory() as tmpdir:
            img_path = os.path.join(tmpdir, "swatch.png")
            img = Image.new("RGB", (200, 200), (240, 240, 240))
            px = img.load()
            for y in range(200):
                for x in range(200):
                    if x < 3 or x >= 197 or y < 3 or y >= 197:
                        px[x, y] = (0, 0, 0)
            img.save(img_path)

            texture_maps.trim_border_margin(img_path, border_frac=0.025)
            out = Image.open(img_path)
            self.assertEqual(out.size, (200, 200))
            self.assertGreaterEqual(out.getpixel((0, 0))[0], 200)
            self.assertGreaterEqual(out.getpixel((199, 199))[0], 200)

    def test_natural_pigment_avoids_bleached_rgb_while_white_painted_keeps_rgb(self) -> None:
        brick_p = pbr_textures._surface_texture_prompt("wall", "exposed_brick", [0.85, 0.85, 0.85], {}).lower()
        self.assertIn("rich authentic natural material color", brick_p)
        self.assertNotIn("85%", brick_p)

        white_brick_p = pbr_textures._surface_texture_prompt("wall", "white_painted_brick", [0.90, 0.90, 0.90], {}).lower()
        self.assertIn("base color rgb (90%, 90%, 90%)", white_brick_p)

    def test_pbr_textures_evicts_ollama_only_before_uncached_comfyui(self) -> None:
        solved_stub = type(
            "SolvedStub",
            (),
            {
                "palette": {
                    "wall_style": "exposed_brick",
                    "wall_rgb": [0.55, 0.30, 0.22],
                    "floor_style": "hardwood",
                    "floor_rgb": [0.30, 0.20, 0.12],
                }
            },
        )()

        def _fake_comfy_tex(prompt, output_path, width=1024, height=1024, seed=None):
            os.makedirs(os.path.dirname(output_path), exist_ok=True)
            Image.new("RGB", (64, 64), (120, 80, 60)).save(output_path)
            return output_path

        with tempfile.TemporaryDirectory() as tmpdir:
            import ollama_adapter

            with (
                mock.patch.object(ollama_adapter, "prepare_gpu_for_comfyui", return_value=[]) as mock_prep,
                mock.patch.object(comfyui_client, "generate_texture", side_effect=_fake_comfy_tex),
                mock.patch.object(comfyui_client, "free_vram_if_dirty"),
            ):
                pbr_textures.synthesize_set_pbr_textures(
                    solved_stub,
                    {"set_id": "vram_test"},
                    tmpdir,
                    provider="ollama",
                    image_provider="comfyui",
                    cache_dir=tmpdir,
                    local_ollama_models=["qwen4:35b-a3b-q4_K_M"],
                )
                self.assertEqual(mock_prep.call_count, 1)
                mock_prep.assert_called_with(["qwen4:35b-a3b-q4_K_M"])

                pbr_textures.synthesize_set_pbr_textures(
                    solved_stub,
                    {"set_id": "vram_test"},
                    tmpdir,
                    provider="ollama",
                    image_provider="comfyui",
                    cache_dir=tmpdir,
                    local_ollama_models=["qwen4:35b-a3b-q4_K_M"],
                )
                self.assertEqual(mock_prep.call_count, 1)

    def test_detects_and_trims_white_swatch_border_with_drop_shadow(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            bordered_path = os.path.join(tmpdir, "wood_bordered.png")
            img = Image.new("RGB", (256, 256), (252, 252, 252))
            px = img.load()
            for y in range(14, 242):
                for x in range(14, 242):
                    # Subtle wood variation in the interior
                    shade = ((x * 7 + y * 13) % 28) - 14
                    px[x, y] = (125 + shade, 84 + shade // 2, 52 + shade // 3)
            # Soft drop shadow strip on bottom/right edge inside white frame
            for x in range(14, 244):
                px[x, 242] = (210, 210, 210)
            for y in range(14, 244):
                px[242, y] = (210, 210, 210)
            img.save(bordered_path)

            self.assertTrue(texture_maps.has_uniform_frame_border(bordered_path))
            texture_maps.trim_border_margin(bordered_path, border_frac=0.025)
            self.assertFalse(texture_maps.has_uniform_frame_border(bordered_path))
            out = Image.open(bordered_path)
            self.assertEqual(out.size, (256, 256))
            for corner in ((0, 0), (255, 0), (0, 255), (255, 255)):
                r, g, b = out.getpixel(corner)
                self.assertLess(r, 180, f"Corner {corner} still bright: {(r, g, b)}")

            # Uniform painted wall must NOT trigger false border detection
            flat_path = os.path.join(tmpdir, "flat_wall.png")
            Image.new("RGB", (256, 256), (210, 200, 185)).save(flat_path)
            self.assertFalse(texture_maps.has_uniform_frame_border(flat_path))

    def test_surface_texture_prompt_includes_coarse_rgb_color_words(self) -> None:
        dark_floor = pbr_textures._surface_texture_prompt("floor", "herringbone_parquet", [0.2, 0.1, 0.1], {}).lower()
        self.assertIn("deep dark warm brown tone", dark_floor)
        self.assertIn("base color rgb (20%, 10%, 10%)", dark_floor)

        slate_wall = pbr_textures._surface_texture_prompt("wall", "plaster", [0.25, 0.35, 0.45], {}).lower()
        self.assertIn("slate blue tone", slate_wall)
        self.assertIn("base color rgb (25%, 35%, 45%)", slate_wall)

    def test_clean_surface_style_strips_multi_wall_cardinal_clauses(self) -> None:
        self.assertEqual(
            pbr_textures._clean_surface_style(
                "wall",
                "exposed warm orange-brown brick on north wall, off-white plaster on east, west and south walls",
            ),
            "exposed warm orange-brown brick",
        )
        self.assertEqual(
            pbr_textures._clean_surface_style("wall", "exposed brick north, plaster other"),
            "exposed brick",
        )
        self.assertEqual(
            pbr_textures._clean_surface_style("wall", "cream_silk_over_walnut_wainscoting"),
            "cream_silk_over_walnut_wainscoting",
        )


if __name__ == "__main__":
    unittest.main()
