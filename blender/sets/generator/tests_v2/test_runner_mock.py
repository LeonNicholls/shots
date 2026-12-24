"""Offline mocked end-to-end tests for main.py CLI, provider parity, and review patch loop."""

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

import main as main_v2  # noqa: E402
from llm_client import LLMResult  # noqa: E402


def _valid_blueprint(set_id: str) -> dict:
    return {
        "set_id": set_id,
        "room": {"dimensions_m": [6.0, 7.0, 3.0], "ceiling_type": "flat"},
        "openings": [
            {"id": "door_s", "kind": "door", "wall": "south", "offset_along_m": 1.5, "width_m": 0.95, "height_m": 2.15}
        ],
        "architecture_modules": [],
        "placements": [
            {
                "id": "desk_1",
                "label": "Desk",
                "role": "furniture",
                "asset_id": "executive_desk.glb",
                "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 1.6, "facing": "south"},
            },
            {
                "id": "chair_1",
                "label": "Chair",
                "role": "furniture",
                "asset_id": "office_chair.glb",
                "anchor": {"mode": "relative_to", "target_id": "desk_1", "relation": "behind", "distance_m": 0.45, "facing": "toward_target"},
            },
        ],
        "action_zones": [
            {
                "id": "host_zone",
                "posture": "seated",
                "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 2.2},
                "facing": "south",
                "chair_id": "chair_1",
                "surface_id": "desk_1",
            }
        ],
        "lighting": {"preset": "office_day", "time_of_day": "day", "contrast_ratio": "balanced", "practicals": []},
    }


def _write_dummy_png(path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.new("RGB", (64, 36), (110, 120, 130)).save(path, "PNG")


class TestRunnerMock(unittest.TestCase):
    def test_cli_flag_parity(self) -> None:
        parser = main_v2.build_arg_parser()
        args = parser.parse_args(
            [
                "--set-spec", "some_spec.json",
                "--provider", "ollama",
                "--no-vision-review",
                "--no-textures",
                "--no-bespoke-codegen",
                "--no-sim-memory",
                "--cycles",
                "--offline-metadata",
                "--auto-complete",
                "--clean-session",
                "--render-coverage-sheet",
            ]
        )
        self.assertEqual(args.provider, "ollama")
        self.assertTrue(args.no_vision_review)
        self.assertTrue(args.no_textures)
        self.assertTrue(args.no_bespoke_codegen)
        self.assertTrue(args.no_sim_memory)
        self.assertTrue(args.cycles)
        self.assertTrue(args.offline_metadata)
        self.assertTrue(args.auto_complete)

    def test_mocked_pipeline_repair_and_review_patch_loop_across_providers(self) -> None:
        for provider in ("gemini", "ollama", "ollama-cloud"):
            with self.subTest(provider=provider), tempfile.TemporaryDirectory() as tmpdir:
                spec_path = os.path.join(tmpdir, "office_spec.json")
                with open(spec_path, "w", encoding="utf-8") as f:
                    json.dump({"set_id": "mock_office", "dimensions_m": [6.0, 7.0, 3.0], "zones": [{"id": "host_zone", "posture": "seated", "facing": "south"}]}, f)

                sess_dir = os.path.join(tmpdir, "session")
                out_dir = os.path.join(tmpdir, "out")

                # Attempt 1: invalid schema; Attempt 2: valid blueprint
                synth_calls = {"n": 0}

                def fake_gen(*args, **kwargs):
                    synth_calls["n"] += 1
                    if synth_calls["n"] == 1:
                        return LLMResult(data={"set_id": "mock_office"}, provider=provider, model="mock-planner", cost_usd=0.001)
                    return LLMResult(data=_valid_blueprint("mock_office"), provider=provider, model="mock-planner", cost_usd=0.002)

                # Review 1: REVISE with patch; Review 2: PASS
                rev_calls = {"n": 0}

                def fake_review(*args, **kwargs):
                    rev_calls["n"] += 1
                    if rev_calls["n"] == 1:
                        return (
                            {
                                "status": "REVISE",
                                "summary": "Add north window for daylight.",
                                "issues": ["Missing window"],
                                "patches": [{"op": "add", "section": "openings", "value": {"id": "win_n", "kind": "window", "wall": "north", "width_m": 2.0}}],
                            },
                            LLMResult(data={}, provider=provider, model="mock-vision", cost_usd=0.001),
                        )
                    return (
                        {"status": "PASS", "summary": "Looks good.", "issues": [], "patches": []},
                        LLMResult(data={}, provider=provider, model="mock-vision", cost_usd=0.001),
                    )

                def fake_render(blender_path, blend_path, sdir, use_cycles=False):
                    paths = [
                        os.path.join(sdir, "preview_master_wide.png"),
                        os.path.join(sdir, "preview_master_reverse.png"),
                        os.path.join(sdir, "preview_plan_topdown.png"),
                    ]
                    for p in paths:
                        _write_dummy_png(p)
                    return paths

                def fake_finalize(set_id, sdir, desc, **kwargs):
                    os.makedirs(out_dir, exist_ok=True)
                    jpath = os.path.join(out_dir, f"{set_id}.json")
                    with open(jpath, "w", encoding="utf-8") as jf:
                        json.dump({"set_id": set_id, "render_engine": kwargs.get("render_engine")}, jf)
                    return jpath

                args = main_v2.build_arg_parser().parse_args(
                    [
                        "--set-spec", spec_path,
                        "--provider", provider,
                        "--no-textures",
                        "--no-bespoke-codegen",
                        "--session-dir", sess_dir,
                        "--output-dir", out_dir,
                        "--offline-metadata",
                    ]
                )

                with mock.patch.object(main_v2, "generate_structured_json", side_effect=fake_gen), \
                     mock.patch.object(main_v2, "review_rendered_set", side_effect=fake_review), \
                     mock.patch.object(main_v2, "_run_blender_compiler", return_value={"warnings": [], "zone_visibility": {}}), \
                     mock.patch.object(main_v2, "_render_preview_views", side_effect=fake_render), \
                     mock.patch.object(main_v2, "finalize_set", side_effect=fake_finalize), \
                     mock.patch.object(main_v2, "prepare_gpu_for_blender"):
                    final_json = main_v2.run_pipeline(args)

                self.assertTrue(os.path.isfile(final_json))
                self.assertEqual(synth_calls["n"], 2)
                self.assertEqual(rev_calls["n"], 2)
                with open(os.path.join(sess_dir, "session_metrics.json"), "r", encoding="utf-8") as mf:
                    metrics = json.load(mf)
                self.assertTrue(metrics["passed"])
                self.assertEqual(metrics["llm_calls"], 4)
                with open(os.path.join(sess_dir, "blueprint.json"), "r", encoding="utf-8") as bf:
                    bp = json.load(bf)
                self.assertEqual(len(bp["openings"]), 2)

    def test_no_vision_review_and_from_blueprint(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            bp_file = os.path.join(tmpdir, "bp.json")
            with open(bp_file, "w", encoding="utf-8") as f:
                json.dump(_valid_blueprint("direct_set"), f)
            sess_dir = os.path.join(tmpdir, "session")
            out_dir = os.path.join(tmpdir, "out")

            def fake_render(blender_path, blend_path, sdir, use_cycles=False):
                paths = [os.path.join(sdir, "preview_master_wide.png")]
                _write_dummy_png(paths[0])
                return paths

            def fake_finalize(set_id, sdir, desc, **kwargs):
                os.makedirs(out_dir, exist_ok=True)
                jpath = os.path.join(out_dir, f"{set_id}.json")
                with open(jpath, "w", encoding="utf-8") as jf:
                    json.dump({"set_id": set_id}, jf)
                return jpath

            args = main_v2.build_arg_parser().parse_args(
                [
                    "--set-id", "direct_set",
                    "--from-blueprint", bp_file,
                    "--no-vision-review",
                    "--no-textures",
                    "--offline-metadata",
                    "--session-dir", sess_dir,
                    "--output-dir", out_dir,
                ]
            )
            with mock.patch.object(main_v2, "generate_structured_json", side_effect=AssertionError("LLM should not be called")), \
                 mock.patch.object(main_v2, "review_rendered_set", side_effect=AssertionError("VLM should not be called")), \
                 mock.patch.object(main_v2, "_run_blender_compiler", return_value={"warnings": [], "zone_visibility": {}}), \
                 mock.patch.object(main_v2, "_render_preview_views", side_effect=fake_render), \
                 mock.patch.object(main_v2, "finalize_set", side_effect=fake_finalize), \
                 mock.patch.object(main_v2, "prepare_gpu_for_blender"):
                main_v2.run_pipeline(args)

            with open(os.path.join(sess_dir, "session_metrics.json"), "r", encoding="utf-8") as mf:
                metrics = json.load(mf)
            self.assertTrue(metrics["passed"])
            self.assertEqual(metrics["llm_calls"], 0)

    def test_generate_reference_with_local_ollama_and_comfyui(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            spec_path = os.path.join(tmpdir, "salon_spec.json")
            with open(spec_path, "w", encoding="utf-8") as f:
                json.dump({"set_id": "penthouse_salon", "dimensions_m": [7.0, 8.0, 3.2], "zones": [{"id": "host_zone", "posture": "seated", "facing": "south"}]}, f)
            sess_dir = os.path.join(tmpdir, "session")
            out_dir = os.path.join(tmpdir, "out")
            previs_calls: list[dict] = []

            def fake_previs(set_spec, output_image_path=None, **kwargs):
                previs_calls.append({"set_spec": set_spec, "output_image_path": output_image_path, **kwargs})
                _write_dummy_png(output_image_path)
                return output_image_path, {"cinematic_trope": "luxury_salon"}

            def fake_gen(*args, **kwargs):
                return LLMResult(data=_valid_blueprint("penthouse_salon"), provider="ollama", model="qwen4:35b-a3b-q4_K_M", cost_usd=0.0)

            def fake_render(blender_path, blend_path, sdir, use_cycles=False):
                paths = [os.path.join(sdir, "preview_master_wide.png")]
                _write_dummy_png(paths[0])
                return paths

            def fake_finalize(set_id, sdir, desc, **kwargs):
                os.makedirs(out_dir, exist_ok=True)
                jpath = os.path.join(out_dir, f"{set_id}.json")
                with open(jpath, "w", encoding="utf-8") as jf:
                    json.dump({"set_id": set_id}, jf)
                return jpath

            args = main_v2.build_arg_parser().parse_args(
                [
                    "--set-spec", spec_path,
                    "--provider", "ollama",
                    "--planner-model", "ollama:qwen4:35b-a3b-q4_K_M",
                    "--vision-model", "ollama:gemma4:26b",
                    "--fast-model", "ollama:gemma4:26b",
                    "--image-provider", "comfyui",
                    "--generate-reference",
                    "--clean-session",
                    "--auto-complete",
                    "--no-vision-review",
                    "--no-textures",
                    "--no-bespoke-codegen",
                    "--offline-metadata",
                    "--session-dir", sess_dir,
                    "--output-dir", out_dir,
                ]
            )
            import previs as previs_mod

            with mock.patch.object(previs_mod, "generate_set_previs", side_effect=fake_previs), \
                 mock.patch.object(main_v2, "free_comfyui_vram") as mock_free_comfy, \
                 mock.patch.object(main_v2, "generate_structured_json", side_effect=fake_gen), \
                 mock.patch.object(main_v2, "_run_blender_compiler", return_value={"warnings": [], "zone_visibility": {}}), \
                 mock.patch.object(main_v2, "_render_preview_views", side_effect=fake_render), \
                 mock.patch.object(main_v2, "finalize_set", side_effect=fake_finalize), \
                 mock.patch.object(main_v2, "prepare_gpu_for_blender"):
                main_v2.run_pipeline(args)

            self.assertEqual(len(previs_calls), 1)
            self.assertEqual(previs_calls[0]["provider"], "ollama")
            self.assertEqual(previs_calls[0]["model_name"], "qwen4:35b-a3b-q4_K_M")
            self.assertEqual(previs_calls[0]["image_provider"], "comfyui")
            mock_free_comfy.assert_called_once_with(only_if_dirty=False)

    def test_single_pass_previews_and_zero_ollama_cost_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            ledger_path = os.path.join(tmpdir, "usage_ledger.jsonl")
            with open(ledger_path, "w", encoding="utf-8") as lf:
                lf.write(json.dumps({"pipeline": "overlord", "session_id": "cost_iso_session", "estimated_cost": 61.1968}) + "\n")

            bp_file = os.path.join(tmpdir, "bp.json")
            with open(bp_file, "w", encoding="utf-8") as f:
                json.dump(_valid_blueprint("cost_iso"), f)

            sess_dir = os.path.join(tmpdir, "session")
            out_dir = os.path.join(tmpdir, "out")
            p1 = os.path.join(sess_dir, "preview_master_wide.png")
            _write_dummy_png(p1)

            def fake_compile(*args, **kwargs):
                _write_dummy_png(p1)
                return {"warnings": [], "zone_visibility": {}, "preview_paths": [p1]}

            def fake_finalize(set_id, sdir, desc, **kwargs):
                os.makedirs(out_dir, exist_ok=True)
                jpath = os.path.join(out_dir, f"{set_id}.json")
                with open(jpath, "w", encoding="utf-8") as jf:
                    json.dump({"set_id": set_id}, jf)
                return jpath

            args = main_v2.build_arg_parser().parse_args(
                [
                    "--set-id", "cost_iso",
                    "--from-blueprint", bp_file,
                    "--provider", "ollama",
                    "--no-vision-review",
                    "--no-textures",
                    "--offline-metadata",
                    "--session-dir", sess_dir,
                    "--output-dir", out_dir,
                ]
            )
            with mock.patch.dict(os.environ, {"SHOTS_USAGE_LEDGER_PATH": ledger_path}), \
                 mock.patch.object(main_v2, "_run_blender_compiler", side_effect=fake_compile), \
                 mock.patch.object(main_v2, "_render_preview_views", side_effect=AssertionError("Fallback render should not run when preview_paths returned")), \
                 mock.patch.object(main_v2, "finalize_set", side_effect=fake_finalize), \
                 mock.patch.object(main_v2, "prepare_gpu_for_blender"):
                main_v2.run_pipeline(args)

            with open(os.path.join(sess_dir, "session_metrics.json"), "r", encoding="utf-8") as mf:
                metrics = json.load(mf)
            self.assertEqual(metrics["est_cost_usd"], 0.0)

    def test_prepare_prompt_set_spec_partitions_held_and_excess_props(self) -> None:
        hero_props = [
            {"id": f"HELD_{i}", "prompt": "Held prop", "placement": {"type": "held", "character": "ALICE"}, "series_persists": True}
            for i in range(3)
        ] + [
            {"id": f"PROP_{i}", "prompt": "Table prop", "placement": {"type": "surface", "zone": "t_zone"}, "series_persists": True, "episode_appearances": 2}
            for i in range(12)
        ]
        spec = {"set_id": "ep_set", "merged_episode_count": 3, "hero_props": hero_props}
        prompt_spec, stats = main_v2._prepare_prompt_set_spec(spec)
        self.assertEqual(stats["kept"], 8)
        self.assertEqual(stats["held_omitted"], 3)
        self.assertEqual(stats["ephemeral_omitted"], 4)
        self.assertEqual(len(prompt_spec["hero_props"]), 8)
        # Disk input remains unmutated
        self.assertEqual(len(spec["hero_props"]), 15)

    def test_quiet_flag_and_log_solved_summary(self) -> None:
        from catalog_index import CatalogIndex
        from blueprint_schema import parse_blueprint
        from solver import solve_blueprint

        parser = main_v2.build_arg_parser()
        args = parser.parse_args(["--set-id", "log_test", "--quiet"])
        self.assertTrue(args.quiet)
        bp, errs = parse_blueprint(_valid_blueprint("log_test"))
        self.assertEqual(errs, [])
        res = solve_blueprint(bp, catalog=CatalogIndex.from_file())
        assert res.solved is not None
        main_v2._log_solved_summary(res.solved, res, stage_label="Test")

    def test_stage1_completeness_gate_retries_empty_placements_blueprint(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            spec_path = os.path.join(tmpdir, "office_spec.json")
            with open(spec_path, "w", encoding="utf-8") as f:
                json.dump({"set_id": "retry_office", "dimensions_m": [6.0, 7.0, 3.0], "zones": [{"id": "host_zone", "posture": "seated", "facing": "south"}]}, f)

            sess_dir = os.path.join(tmpdir, "session")
            out_dir = os.path.join(tmpdir, "out")
            prompts_seen: list[str] = []
            synth_calls = {"n": 0}

            def fake_gen(sys_prompt, user_prompt, *args, **kwargs):
                prompts_seen.append(user_prompt)
                synth_calls["n"] += 1
                if synth_calls["n"] == 1:
                    empty_bp = _valid_blueprint("retry_office")
                    empty_bp["placements"] = []
                    return LLMResult(data=empty_bp, provider="ollama", model="mock-planner", cost_usd=0.0)
                return LLMResult(data=_valid_blueprint("retry_office"), provider="ollama", model="mock-planner", cost_usd=0.0)

            def fake_compile(blender_path, solved_path, out_blend, report_path, **kwargs):
                preview_png = os.path.join(sess_dir, "preview_master_wide.png")
                _write_dummy_png(preview_png)
                rep = {"set_id": "retry_office", "blend_path": out_blend, "warnings": [], "preview_paths": [preview_png]}
                with open(report_path, "w", encoding="utf-8") as rf:
                    json.dump(rep, rf)
                with open(out_blend, "wb") as bf:
                    bf.write(b"BLEND")
                return rep

            def fake_finalize(blend_path, *args, **kwargs):
                json_out = os.path.splitext(blend_path)[0] + ".json"
                with open(json_out, "w", encoding="utf-8") as jf:
                    json.dump({"set_id": "retry_office"}, jf)
                return json_out

            args = main_v2.build_arg_parser().parse_args(
                [
                    "--set-spec", spec_path,
                    "--provider", "ollama",
                    "--no-vision-review",
                    "--no-textures",
                    "--no-bespoke-codegen",
                    "--offline-metadata",
                    "--session-dir", sess_dir,
                    "--output-dir", out_dir,
                ]
            )
            with mock.patch.object(main_v2, "generate_structured_json", side_effect=fake_gen), \
                 mock.patch.object(main_v2, "_run_blender_compiler", side_effect=fake_compile), \
                 mock.patch.object(main_v2, "finalize_set", side_effect=fake_finalize), \
                 mock.patch.object(main_v2, "prepare_gpu_for_blender"):
                main_v2.run_pipeline(args)

            self.assertEqual(synth_calls["n"], 2)
            self.assertGreaterEqual(len(prompts_seen), 2)
            self.assertIn("SELF-IMPROVEMENT MEMORY GUARDRAILS", prompts_seen[0])
            self.assertIn("placements is empty", prompts_seen[1])

    def test_default_pbr_textures_and_no_sim_memory_opt_out(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            spec_path = os.path.join(tmpdir, "office_spec.json")
            with open(spec_path, "w", encoding="utf-8") as f:
                json.dump({"set_id": "tex_def_office", "dimensions_m": [6.0, 7.0, 3.0], "zones": [{"id": "host_zone", "posture": "seated", "facing": "south"}]}, f)

            sess_dir = os.path.join(tmpdir, "session")
            out_dir = os.path.join(tmpdir, "out")
            prompts_seen: list[str] = []

            def fake_gen(sys_prompt, user_prompt, *args, **kwargs):
                prompts_seen.append(user_prompt)
                return LLMResult(data=_valid_blueprint("tex_def_office"), provider="ollama", model="mock-planner", cost_usd=0.0)

            def fake_compile(blender_path, solved_path, out_blend, report_path, **kwargs):
                preview_png = os.path.join(sess_dir, "preview_master_wide.png")
                _write_dummy_png(preview_png)
                rep = {"set_id": "tex_def_office", "blend_path": out_blend, "warnings": [], "preview_paths": [preview_png]}
                with open(report_path, "w", encoding="utf-8") as rf:
                    json.dump(rep, rf)
                return rep

            def fake_finalize(blend_path, *args, **kwargs):
                json_out = os.path.splitext(blend_path)[0] + ".json"
                with open(json_out, "w", encoding="utf-8") as jf:
                    json.dump({"set_id": "tex_def_office"}, jf)
                return json_out

            fake_tex = {"wall": {"diffuse": "/tmp/fake_w.png"}, "floor": {"diffuse": "/tmp/fake_f.png"}}
            args = main_v2.build_arg_parser().parse_args(
                [
                    "--set-spec", spec_path,
                    "--provider", "ollama",
                    "--no-vision-review",
                    "--no-sim-memory",
                    "--no-bespoke-codegen",
                    "--offline-metadata",
                    "--session-dir", sess_dir,
                    "--output-dir", out_dir,
                ]
            )
            with mock.patch.object(main_v2, "generate_structured_json", side_effect=fake_gen), \
                 mock.patch.object(main_v2, "synthesize_set_pbr_textures", return_value=fake_tex) as mock_tex, \
                 mock.patch.object(main_v2, "_run_blender_compiler", side_effect=fake_compile), \
                 mock.patch.object(main_v2, "finalize_set", side_effect=fake_finalize), \
                 mock.patch.object(main_v2, "prepare_gpu_for_blender"):
                main_v2.run_pipeline(args)

            mock_tex.assert_called_once()
            self.assertNotIn("SELF-IMPROVEMENT MEMORY GUARDRAILS", prompts_seen[0])
            with open(os.path.join(sess_dir, "solved_blueprint.json"), "r", encoding="utf-8") as sf:
                solved_d = json.load(sf)
            self.assertEqual(solved_d["palette"]["wall_textures"], fake_tex["wall"])
            self.assertEqual(solved_d["palette"]["floor_textures"], fake_tex["floor"])

    def test_mixed_provider_routes_finalize_and_codegen_to_fast_target_and_preserves_scripts(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            spec_path = os.path.join(tmpdir, "salon_spec.json")
            with open(spec_path, "w", encoding="utf-8") as f:
                json.dump({"set_id": "mixed_set", "dimensions_m": [6.0, 7.0, 3.0], "zones": [{"id": "host_zone", "posture": "seated", "facing": "south"}]}, f)

            sess_dir = os.path.join(tmpdir, "session")
            out_dir = os.path.join(tmpdir, "out")
            fake_script = os.path.join(sess_dir, "hero_props", "silver_trolley.py")
            os.makedirs(os.path.dirname(fake_script), exist_ok=True)
            with open(fake_script, "w", encoding="utf-8") as sf:
                sf.write("def build_hero_prop(root, dims, mat, trim_mat, coll): pass\n")

            bp_data = _valid_blueprint("mixed_set")
            bp_data["placements"].append(
                {
                    "id": "silver_trolley",
                    "label": "Tea trolley",
                    "role": "hero_prop",
                    "asset_id": None,
                    "proxy_dims_m": [0.75, 0.45, 0.78],
                    "anchor": {"mode": "floor", "x_m": 1.2, "y_m": 0.0},
                }
            )

            rev_calls = {"n": 0}
            finalize_kwargs: list[dict] = []
            codegen_kwargs: list[dict] = []

            def fake_gen(*args, **kwargs):
                return LLMResult(data=bp_data, provider="gemini", model="gemini-4-neon", cost_usd=0.01)

            def fake_cg(solved, *args, **kwargs):
                codegen_kwargs.append(kwargs)
                for p in solved.placements:
                    if p.id == "silver_trolley":
                        p.bespoke_script_path = fake_script
                return {"silver_trolley": fake_script}, 0.0

            def fake_review(*args, **kwargs):
                rev_calls["n"] += 1
                if rev_calls["n"] == 1:
                    return (
                        {"status": "REVISE", "summary": "Add north window.", "issues": ["Window"], "patches": [{"op": "add", "section": "openings", "value": {"id": "win_n", "kind": "window", "wall": "north", "width_m": 2.0}}]},
                        LLMResult(data={}, provider="ollama", model="qwen4", cost_usd=0.0),
                    )
                return ({"status": "PASS", "summary": "OK", "issues": [], "patches": []}, LLMResult(data={}, provider="ollama", model="qwen4", cost_usd=0.0))

            def fake_compile(blender_path, solved_path, out_blend, report_path, **kwargs):
                preview_png = os.path.join(sess_dir, "preview_master_wide.png")
                _write_dummy_png(preview_png)
                rep = {"set_id": "mixed_set", "blend_path": out_blend, "warnings": [], "preview_paths": [preview_png]}
                with open(report_path, "w", encoding="utf-8") as rf:
                    json.dump(rep, rf)
                return rep

            def fake_finalize(*args, **kwargs):
                finalize_kwargs.append(kwargs)
                os.makedirs(out_dir, exist_ok=True)
                jp = os.path.join(out_dir, "mixed_set.json")
                with open(jp, "w", encoding="utf-8") as jf:
                    json.dump({"set_id": "mixed_set"}, jf)
                return jp

            args = main_v2.build_arg_parser().parse_args(
                [
                    "--set-spec", spec_path,
                    "--provider", "gemini",
                    "--planner-model", "gemini:gemini-4-neon",
                    "--vision-model", "ollama:qwen4:35b-a3b-q4_K_M",
                    "--fast-model", "ollama:gemma4:26b",
                    "--no-textures",
                    "--session-dir", sess_dir,
                    "--output-dir", out_dir,
                ]
            )
            with mock.patch.object(main_v2, "generate_structured_json", side_effect=fake_gen), \
                 mock.patch.object(main_v2, "generate_bespoke_hero_scripts", side_effect=fake_cg), \
                 mock.patch.object(main_v2, "review_rendered_set", side_effect=fake_review), \
                 mock.patch.object(main_v2, "_run_blender_compiler", side_effect=fake_compile), \
                 mock.patch.object(main_v2, "finalize_set", side_effect=fake_finalize), \
                 mock.patch.object(main_v2, "prepare_gpu_for_blender"):
                main_v2.run_pipeline(args)

            self.assertEqual(codegen_kwargs[0]["provider"], "ollama")
            self.assertEqual(codegen_kwargs[0]["model"], "gemma4:26b")
            self.assertEqual(finalize_kwargs[0]["provider"], "ollama")
            self.assertEqual(finalize_kwargs[0]["model_name"], "gemma4:26b")
            with open(os.path.join(sess_dir, "solved_blueprint.json"), "r", encoding="utf-8") as sf:
                solved_d = json.load(sf)
            trolley = next(p for p in solved_d["placements"] if p["id"] == "silver_trolley")
            self.assertEqual(trolley["bespoke_script_path"], fake_script)

    def test_multiset_spec_stripping_and_metrics_overrides(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            spec_path = os.path.join(tmpdir, "multi_spec.json")
            with open(spec_path, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "set_id": "primary_set",
                        "slug": "INT. PRIMARY - NIGHT",
                        "dimensions_m": [6.0, 7.0, 3.0],
                        "zones": [],
                        "hero_props": [],
                        "sets": [
                            {"set_id": "primary_set", "slug": "INT. PRIMARY - NIGHT", "dimensions_m": [6.0, 7.0, 3.0], "zones": [], "hero_props": []},
                            {"set_id": "secondary_set", "slug": "INT. SECONDARY - DAY", "dimensions_m": [5.0, 5.0, 2.8], "zones": [], "hero_props": []},
                        ],
                    },
                    f,
                )
            args_default = main_v2.build_arg_parser().parse_args(["--set-spec", spec_path, "--strict-spec"])
            sid, spec, _desc = main_v2._load_set_spec(args_default)
            self.assertEqual(sid, "primary_set")
            self.assertNotIn("sets", spec)

            args_sel = main_v2.build_arg_parser().parse_args(["--set-spec", spec_path, "--set-id", "secondary_set", "--strict-spec"])
            sid2, spec2, _desc2 = main_v2._load_set_spec(args_sel)
            self.assertEqual(sid2, "secondary_set")
            self.assertEqual(spec2["dimensions_m"], [5.0, 5.0, 2.8])
            self.assertNotIn("sets", spec2)

            sess_dir = os.path.join(tmpdir, "sess")
            out_dir = os.path.join(tmpdir, "out")
            bp_data = _valid_blueprint("primary_set")
            seen_review_kwargs: list[dict] = []

            def fake_gen(*args, **kwargs):
                return LLMResult(data=bp_data, provider="gemini", model="gemini-helium", cost_usd=0.01)

            def fake_review(*args, **kwargs):
                seen_review_kwargs.append(kwargs)
                return ({"status": "PASS", "summary": "OK", "issues": [], "patches": []}, LLMResult(data={}, provider="ollama", model="qwen4:35b-a3b-q4_K_M", cost_usd=0.0))

            def fake_compile(blender_path, solved_path, out_blend, report_path, **kwargs):
                preview_png = os.path.join(sess_dir, "preview_master_wide.png")
                _write_dummy_png(preview_png)
                rep = {"set_id": "primary_set", "blend_path": out_blend, "warnings": [], "preview_paths": [preview_png]}
                with open(report_path, "w", encoding="utf-8") as rf:
                    json.dump(rep, rf)
                return rep

            def fake_finalize(*args, **kwargs):
                os.makedirs(out_dir, exist_ok=True)
                jp = os.path.join(out_dir, "primary_set.json")
                with open(jp, "w", encoding="utf-8") as jf:
                    json.dump({"set_id": "primary_set"}, jf)
                return jp

            args_run = main_v2.build_arg_parser().parse_args(
                [
                    "--set-spec", spec_path,
                    "--provider", "gemini",
                    "--planner-model", "gemini:gemini-helium",
                    "--vision-model", "ollama:qwen4:35b-a3b-q4_K_M",
                    "--fast-model", "ollama:gemma4:26b",
                    "--no-textures",
                    "--no-bespoke-codegen",
                    "--session-dir", sess_dir,
                    "--output-dir", out_dir,
                ]
            )
            with mock.patch.object(main_v2, "generate_structured_json", side_effect=fake_gen), \
                 mock.patch.object(main_v2, "review_rendered_set", side_effect=fake_review), \
                 mock.patch.object(main_v2, "_run_blender_compiler", side_effect=fake_compile), \
                 mock.patch.object(main_v2, "finalize_set", side_effect=fake_finalize), \
                 mock.patch.object(main_v2, "prepare_gpu_for_blender"):
                main_v2.run_pipeline(args_run)

            self.assertEqual(seen_review_kwargs[0]["provider"], "ollama")
            self.assertEqual(seen_review_kwargs[0]["model"], "qwen4:35b-a3b-q4_K_M")
            with open(os.path.join(sess_dir, "session_metrics.json"), "r", encoding="utf-8") as mf:
                metrics = json.load(mf)
            self.assertEqual(metrics["models"]["planner"], "gemini-helium")
            self.assertEqual(metrics["models"]["verifier"], "qwen4:35b-a3b-q4_K_M")
            self.assertEqual(metrics["models"]["fast"], "gemma4:26b")

    def test_finalize_preserves_explicit_set_spec_lighting_preset(self) -> None:
        import finalize as finalize_mod

        with tempfile.TemporaryDirectory() as tmpdir:
            sess_dir = os.path.join(tmpdir, "session")
            out_dir = os.path.join(tmpdir, "out")
            os.makedirs(sess_dir, exist_ok=True)
            with open(os.path.join(sess_dir, "session_scene.blend"), "wb") as bf:
                bf.write(b"BLEND_DUMMY")
            with open(os.path.join(sess_dir, "set_spec.json"), "w", encoding="utf-8") as sf:
                json.dump(
                    {
                        "set_id": "preset_test",
                        "lighting_preset": "warm_amber_luxury_night",
                        "zones": [],
                        "hero_props": [],
                    },
                    sf,
                )

            fake_phys = {
                "dimensions_m": [7.5, 6.0, 3.2],
                "action_zones": [],
                "hero_props": [],
                "camera_descriptors": [],
                "camera_backdrops": {},
            }
            fake_meta = {
                "lighting_style": "luxurious moody night",
                "lighting_preset": "dark_opulence",
                "summary": "Luxury salon.",
                "description": "Opulent salon at night.",
                "keywords": ["luxury"],
                "compatible_archetypes": ["interior_standing_2p"],
                "wall_features": {"north": "n", "south": "s", "east": "e", "west": "w"},
            }
            with mock.patch.object(finalize_mod, "finalize_blend_in_single_pass", return_value=fake_phys), \
                 mock.patch.object(finalize_mod, "generate_cinematic_metadata", return_value=fake_meta), \
                 mock.patch("ollama_adapter.prepare_gpu_for_blender"):
                out_json = finalize_mod.finalize_set(
                    "preset_test",
                    sess_dir,
                    "Opulent salon at night.",
                    output_dir=out_dir,
                )
            with open(out_json, "r", encoding="utf-8") as jf:
                exported = json.load(jf)
            self.assertEqual(exported["lighting_preset"], "warm_amber_luxury_night")

    def test_ollama_structured_level_think_routing_for_muse_glimmer(self) -> None:
        import llm_client as llm_mod

        calls = []

        def fake_ollama(model, system_prompt, user_prompt, json_schema, **kwargs):
            calls.append((model, kwargs))
            return {"ok": True}, {"input_tokens": 10, "output_tokens": 5}

        with mock.patch.object(llm_mod, "ollama_chat_structured", side_effect=fake_ollama), \
             mock.patch.object(llm_mod, "log_usage_event"):
            llm_mod._call_ollama_structured(
                "sys",
                "user",
                {"type": "object"},
                model="muse-glimmer-1.5",
                mode="ollama",
                role="planner",
                purpose="set_blueprint",
            )
            llm_mod._call_ollama_structured(
                "sys",
                "user",
                {"type": "object"},
                model="qwen4:35b-a3b-q4_K_M",
                mode="ollama",
                role="vision",
                purpose="staging_review",
            )
            llm_mod._call_ollama_structured(
                "sys",
                "user",
                {"type": "object"},
                model="qwen4:35b-a3b-q4_K_M",
                mode="ollama",
                role="fast",
                purpose="hero_codegen",
            )

        self.assertEqual(calls[0][1]["think"], "medium")
        self.assertEqual(calls[0][1]["max_output_tokens"], 24576)
        self.assertEqual(calls[0][1]["timeout_s"], 420.0)
        self.assertIs(calls[1][1]["think"], False)
        self.assertEqual(calls[1][1]["max_output_tokens"], 16384)
        self.assertIs(calls[2][1]["think"], False)
        self.assertEqual(calls[2][1]["max_output_tokens"], 16384)

    def test_run_pipeline_records_warning_counts_from_compile_report(self) -> None:
        from llm_client import LLMResult

        with tempfile.TemporaryDirectory() as tmpdir:
            spec_path = os.path.join(tmpdir, "warn_spec.json")
            out_dir = os.path.join(tmpdir, "out")
            sess_dir = os.path.join(tmpdir, "session")
            os.makedirs(sess_dir, exist_ok=True)
            with open(spec_path, "w", encoding="utf-8") as sf:
                json.dump(
                    {
                        "set_id": "warn_test",
                        "dimensions_m": [6.0, 7.0, 3.0],
                        "zones": [{"id": "host_zone", "posture": "seated", "facing": "south"}],
                        "hero_props": [],
                    },
                    sf,
                )

            bp = {
                "set_id": "warn_test",
                "room": {"dimensions_m": [6.0, 7.0, 3.0], "ceiling_type": "flat"},
                "openings": [{"id": "door_s", "kind": "door", "wall": "south", "offset_along_m": 1.5, "width_m": 0.95, "height_m": 2.15}],
                "placements": [
                    {
                        "id": "desk_1",
                        "label": "Executive Desk",
                        "role": "furniture",
                        "asset_id": "executive_desk.glb",
                        "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 1.6, "facing": "south"},
                    },
                    {
                        "id": "chair_1",
                        "label": "Office Chair",
                        "role": "furniture",
                        "asset_id": "office_chair.glb",
                        "anchor": {"mode": "relative_to", "target_id": "desk_1", "relation": "in_front_of", "distance_m": 0.7, "facing": "toward_target"},
                    },
                ],
                "action_zones": [{"id": "host_zone", "posture": "seated", "chair_id": "chair_1", "surface_id": "desk_1"}],
            }

            def fake_gen(*_args, **_kwargs):
                return LLMResult(data=bp, provider="ollama", model="muse-glimmer-1.5", cost_usd=0.0)

            def fake_compile(_bp, _solved, out_blend, _report, **_kwargs):
                with open(out_blend, "wb") as bf:
                    bf.write(b"BLEND")
                png_path = os.path.join(sess_dir, "preview_master_wide.png")
                from PIL import Image
                Image.new("RGB", (64, 36), (120, 120, 120)).save(png_path)
                return {
                    "warnings": [
                        "PROP_OVERHANG_WARNING: Prop 'lamp' overhangs desk.",
                        "PROP_OVERHANG_WARNING: Prop 'pen' overhangs desk.",
                        "WALKABILITY_WARNING: Zone blocked.",
                    ],
                    "zone_visibility": {},
                    "preview_paths": [png_path],
                }

            def fake_finalize(*_args, **_kwargs):
                out_json = os.path.join(out_dir, "warn_test.json")
                os.makedirs(out_dir, exist_ok=True)
                with open(out_json, "w", encoding="utf-8") as jf:
                    json.dump({"set_id": "warn_test"}, jf)
                return out_json

            args_run = main_v2.build_arg_parser().parse_args(
                [
                    "--set-spec", spec_path,
                    "--output-dir", out_dir,
                    "--session-dir", sess_dir,
                    "--provider", "ollama",
                    "--planner-model", "ollama:muse-glimmer-1.5",
                    "--vision-model", "ollama:qwen4:35b-a3b-q4_K_M",
                    "--fast-model", "ollama:qwen4:35b-a3b-q4_K_M",
                    "--no-vision-review",
                    "--no-textures",
                    "--no-bespoke-codegen",
                ]
            )
            with mock.patch.object(main_v2, "generate_structured_json", side_effect=fake_gen), \
                 mock.patch.object(main_v2, "_run_blender_compiler", side_effect=fake_compile), \
                 mock.patch.object(main_v2, "finalize_set", side_effect=fake_finalize), \
                 mock.patch.object(main_v2, "prepare_gpu_for_blender"), \
                 mock.patch.object(main_v2, "prepare_gpu_for_ollama"):
                main_v2.run_pipeline(args_run)

            with open(os.path.join(sess_dir, "session_metrics.json"), "r", encoding="utf-8") as mf:
                metrics = json.load(mf)
            self.assertEqual(metrics["warning_counts"].get("PROP_OVERHANG_WARNING"), 2)
            self.assertEqual(metrics["warning_counts"].get("WALKABILITY_WARNING"), 1)

    def test_review_rendered_set_includes_hidden_focals(self) -> None:
        import reviewer as reviewer_mod
        from blueprint_schema import parse_blueprint
        from llm_client import LLMResult

        bp, errs = parse_blueprint(
            {
                "set_id": "focal_test",
                "room": {"dimensions_m": [6.0, 7.0, 3.0], "ceiling_type": "flat"},
                "openings": [],
                "placements": [],
                "action_zones": [],
            }
        )
        self.assertIsNotNone(bp, f"unexpected parse errs: {errs}")
        seen_prompts = []

        def fake_vision(_sys, user_prompt, _imgs, _schema, **_kwargs):
            seen_prompts.append(user_prompt)
            return LLMResult(data={"status": "PASS", "summary": "ok", "issues": [], "patches": []})

        with tempfile.TemporaryDirectory() as tmpdir:
            img_path = os.path.join(tmpdir, "wide.png")
            from PIL import Image
            Image.new("RGB", (32, 18), (100, 100, 100)).save(img_path)
            with mock.patch.object(reviewer_mod, "run_vision_review", side_effect=fake_vision):
                reviewer_mod.review_rendered_set(
                    {"set_id": "focal_test", "walls": {}, "zones": [], "hero_props": []},
                    bp,
                    [img_path],
                    {
                        "warnings": [],
                        "zone_visibility": {},
                        "focal_visibility": {
                            "executive_desk": [],
                            "coffee_table": ["CAM_master_wide"],
                        },
                    },
                )
        self.assertEqual(len(seen_prompts), 1)
        self.assertIn('"hidden_focals":["executive_desk"]', seen_prompts[0])
        self.assertNotIn("coffee_table", seen_prompts[0].split("hidden_focals")[1].split("]")[0])


if __name__ == "__main__":
    unittest.main()
