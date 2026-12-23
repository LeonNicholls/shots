"""Offline unit tests for multi-provider (Gemini, local Ollama, Ollama Cloud) Overlord routing."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import urllib.error
from unittest.mock import MagicMock, patch

from PIL import Image as PILImage

GENERATOR_DIR = Path(__file__).resolve().parent
if str(GENERATOR_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATOR_DIR))

# Import ollama_adapter first so scripts/writer/ollama_client.py is registered without
# placing scripts/writer ahead of GENERATOR_DIR on sys.path (which both have agent_config.py).
import ollama_adapter  # noqa: E402
import ollama_client  # noqa: E402
import agent_config  # noqa: E402
import verify_scene as verify_scene_mod  # noqa: E402
import previs as previs_mod  # noqa: E402
import tools as tools_mod  # noqa: E402
import finalize as finalize_mod  # noqa: E402
import main as overlord_main  # noqa: E402


def _make_png_bytes(width: int = 1600, height: int = 900) -> bytes:
    img = PILImage.new("RGB", (width, height), color=(40, 120, 200))
    from PIL import ImageDraw

    draw = ImageDraw.Draw(img)
    draw.rectangle(
        [width // 4, height // 4, (width * 3) // 4, (height * 3) // 4],
        fill=(220, 200, 180),
    )
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class _FakeUrllibResponse:
    def __init__(self, payload: dict):
        self._raw = json.dumps(payload).encode("utf-8")
        self.status = 200

    def __enter__(self) -> "_FakeUrllibResponse":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def read(self) -> bytes:
        return self._raw


class TestOllamaRoutingAndPrimitives(unittest.TestCase):
    def setUp(self) -> None:
        ollama_client._NO_VISION_MODELS.clear()

    def test_resolve_provider_and_model_targets(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(ollama_adapter.resolve_overlord_provider(None), "gemini")
            self.assertEqual(ollama_adapter.resolve_overlord_provider("ollama"), "ollama")
            self.assertEqual(ollama_adapter.resolve_overlord_provider("ollama-cloud"), "ollama-cloud")

        with patch.dict(os.environ, {"OVERLORD_PROVIDER": "ollama"}, clear=True):
            self.assertEqual(ollama_adapter.resolve_overlord_provider(None), "ollama")
            planner = ollama_adapter.resolve_overlord_model_target("planner")
            builder = ollama_adapter.resolve_overlord_model_target("builder")
            vision = ollama_adapter.resolve_overlord_model_target("vision")
            self.assertEqual(planner["provider"], "ollama")
            self.assertFalse(planner["is_cloud"])
            self.assertEqual(planner["mode"], "ollama")
            self.assertEqual(planner["model"], ollama_adapter.DEFAULT_LOCAL_OVERLORD_PLANNER_MODEL)
            self.assertEqual(builder["model"], ollama_adapter.DEFAULT_LOCAL_OVERLORD_BUILDER_MODEL)
            self.assertEqual(vision["model"], ollama_adapter.DEFAULT_LOCAL_OVERLORD_VISION_MODEL)

        with patch.dict(os.environ, {}, clear=True):
            cloud_builder = ollama_adapter.resolve_overlord_model_target(
                "builder", provider="ollama-cloud"
            )
            cloud_planner = ollama_adapter.resolve_overlord_model_target(
                "planner", provider="ollama-cloud"
            )
            cloud_fast = ollama_adapter.resolve_overlord_model_target(
                "fast", provider="ollama-cloud"
            )
            self.assertTrue(cloud_builder["is_cloud"])
            self.assertEqual(cloud_builder["mode"], "ollama-cloud")
            self.assertEqual(cloud_planner["model"], ollama_adapter.DEFAULT_CLOUD_OVERLORD_PLANNER_MODEL)
            self.assertEqual(cloud_builder["model"], ollama_adapter.DEFAULT_CLOUD_OVERLORD_BUILDER_MODEL)
            self.assertEqual(cloud_fast["model"], ollama_adapter.DEFAULT_CLOUD_OVERLORD_FAST_MODEL)

            override = ollama_adapter.resolve_overlord_model_target(
                "builder", provider="gemini", explicit_model="ollama:kimi-k3.1-pro:cloud"
            )
            self.assertEqual(override["provider"], "ollama")
            self.assertEqual(override["mode"], "ollama-cloud")
            self.assertTrue(override["is_cloud"])
            self.assertEqual(override["model"], "kimi-k3.1-pro:cloud")

    def test_encode_image_and_vision_400_fallback(self) -> None:
        png_bytes = _make_png_bytes(1600, 900)
        b64_from_bytes = ollama_client.encode_image_for_ollama(png_bytes, max_edge=640)
        decoded = PILImage.open(io.BytesIO(base64.b64decode(b64_from_bytes)))
        self.assertLessEqual(max(decoded.size), 640)
        decoded.close()

        with tempfile.TemporaryDirectory() as tmp:
            img_path = Path(tmp) / "shot.png"
            img_path.write_bytes(png_bytes)
            b64_from_path = ollama_client.encode_image_for_ollama(str(img_path), max_edge=512)
            self.assertTrue(len(b64_from_path) > 10)

            from google.antigravity.types import Image as AgyImage

            agy_img = AgyImage.from_file(str(img_path))
            text, imgs = ollama_adapter.extract_text_and_images(["inspect", agy_img], max_edge=512)
            self.assertIn("inspect", text)
            self.assertEqual(len(imgs), 1)

        calls: list[dict] = []

        def fake_urlopen(req, timeout=None):
            body = json.loads(req.data.decode("utf-8"))
            calls.append(body)
            has_images = any("images" in m for m in body.get("messages", []))
            if has_images:
                raise urllib.error.HTTPError(
                    req.full_url,
                    400,
                    "Bad Request",
                    hdrs=None,
                    fp=io.BytesIO(b"model does not support vision images"),
                )
            return _FakeUrllibResponse(
                {
                    "message": {"role": "assistant", "content": "text fallback ok"},
                    "done": True,
                    "done_reason": "stop",
                    "prompt_eval_count": 20,
                    "eval_count": 5,
                }
            )

        with patch.object(ollama_client.urllib.request, "urlopen", side_effect=fake_urlopen):
            reply = ollama_client.ollama_chat(
                "text-only:latest",
                [{"role": "user", "content": "describe", "images": ["abc"]}],
            )

        self.assertEqual(reply["text"], "text fallback ok")
        self.assertEqual(len(calls), 2)
        self.assertIn("images", calls[0]["messages"][0])
        self.assertNotIn("images", calls[1]["messages"][0])
        self.assertFalse(ollama_adapter.model_supports_vision("text-only:latest"))

    def test_unload_local_ollama_model(self) -> None:
        posted: list[tuple[str, dict]] = []

        def fake_urlopen(req, timeout=None):
            posted.append((req.full_url, json.loads(req.data.decode("utf-8"))))
            return _FakeUrllibResponse({"done": True})

        with patch.object(ollama_client.urllib.request, "urlopen", side_effect=fake_urlopen):
            self.assertTrue(ollama_client.unload_local_ollama_model("gemma4:26b"))
            self.assertEqual(len(posted), 1)
            self.assertTrue(posted[0][0].endswith("/api/chat"))
            self.assertEqual(posted[0][1]["keep_alive"], 0)
            self.assertEqual(posted[0][1]["model"], "gemma4:26b")

            # Cloud models are remote and should not hit local unload
            self.assertFalse(ollama_client.unload_local_ollama_model("kimi-k3.1-pro:cloud"))
            self.assertEqual(len(posted), 1)

        with patch.dict(os.environ, {"OVERLORD_OLLAMA_FREE_VRAM": "0"}):
            with patch.object(ollama_client.urllib.request, "urlopen", side_effect=fake_urlopen):
                self.assertFalse(ollama_client.unload_local_ollama_model("gemma4:26b"))
                self.assertEqual(len(posted), 1)

    def test_compact_ollama_messages_strips_old_images_and_scripts(self) -> None:
        huge_code = "x = 1\n" * 1500
        messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "old frame", "images": ["b64old1", "b64old2"]},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "write_blender_script",
                            "arguments": json.dumps({"code": huge_code}),
                        },
                    }
                ],
            },
            {"role": "tool", "content": "ok " + ("y" * 2000), "tool_name": "write_blender_script"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_2",
                        "type": "function",
                        "function": {
                            "name": "patch_blender_script",
                            "arguments": json.dumps(
                                {"target_code": huge_code, "replacement_code": huge_code}
                            ),
                        },
                    }
                ],
            },
            {"role": "user", "content": "latest frame", "images": ["b64latest"]},
            {"role": "assistant", "content": "done"},
        ]
        compacted = ollama_client.compact_ollama_messages(messages, max_chars=20_000)
        self.assertNotIn("images", compacted[1])
        self.assertIn("images", compacted[5])
        raw_a2 = compacted[2]["tool_calls"][0]["function"]["arguments"]
        compacted_args = json.loads(raw_a2) if isinstance(raw_a2, str) else raw_a2
        self.assertLess(len(compacted_args["code"]), len(huge_code))
        raw_a4 = compacted[4]["tool_calls"][0]["function"]["arguments"]
        patch_args = json.loads(raw_a4) if isinstance(raw_a4, str) else raw_a4
        self.assertIn("compacted", patch_args["target_code"])

    def test_gemini_uppercase_schema_normalized_for_ollama(self) -> None:
        gemini_schema = {
            "type": "OBJECT",
            "properties": {
                "cinematic_trope": {"type": "STRING"},
                "passed": {"type": "BOOLEAN"},
                "checks": {
                    "type": "ARRAY",
                    "items": {
                        "type": "OBJECT",
                        "properties": {
                            "note": {"type": "STRING", "nullable": True},
                        },
                        "required": ["note"],
                    },
                },
            },
            "required": ["cinematic_trope", "passed", "checks"],
        }
        captured_payloads: list[dict] = []

        def fake_urlopen(req, timeout=None):
            body = json.loads(req.data.decode("utf-8"))
            captured_payloads.append(body)
            return _FakeUrllibResponse(
                {
                    "message": {
                        "role": "assistant",
                        "content": json.dumps(
                            {
                                "cinematic_trope": "rooftop_standoff",
                                "passed": True,
                                "checks": [{"note": None}],
                            }
                        ),
                    },
                    "done": True,
                    "done_reason": "stop",
                    "prompt_eval_count": 40,
                    "eval_count": 20,
                }
            )

        ollama_client._NO_SCHEMA_FORMAT_MODELS.clear()
        with patch.object(ollama_client.urllib.request, "urlopen", side_effect=fake_urlopen):
            parsed, _usage = ollama_client.ollama_chat_structured(
                "qwen4:35b-a3b-q4_K_M",
                "Sys",
                "User",
                gemini_schema,
            )

        self.assertEqual(parsed["cinematic_trope"], "rooftop_standoff")
        self.assertEqual(len(captured_payloads), 1)
        sent_fmt = captured_payloads[0]["format"]
        self.assertEqual(sent_fmt["type"], "object")
        self.assertEqual(sent_fmt["properties"]["cinematic_trope"]["type"], "string")
        self.assertEqual(sent_fmt["properties"]["passed"]["type"], "boolean")
        self.assertEqual(sent_fmt["properties"]["checks"]["type"], "array")
        note_schema = sent_fmt["properties"]["checks"]["items"]["properties"]["note"]
        self.assertEqual(note_schema["type"], ["string", "null"])
        self.assertNotIn("nullable", note_schema)
        self.assertEqual(ollama_client._NO_SCHEMA_FORMAT_MODELS, set())

    def test_compact_prompt_and_context_overflow_recovery(self) -> None:
        import system_prompt

        self.assertLess(len(system_prompt.COMPACT_SYSTEM_PROMPT), 15_000)
        compact_prompt = system_prompt.get_system_prompt_with_archetypes(
            ["unknown_arch"], {}, authoritative_dims=[14.0, 14.0, 4.0], compact=True
        )
        full_prompt = system_prompt.get_system_prompt_with_archetypes(
            ["unknown_arch"], {}, authoritative_dims=[14.0, 14.0, 4.0], compact=False
        )
        self.assertLess(len(compact_prompt), 15_000)
        self.assertGreater(len(full_prompt), 80_000)

        local_cfg = agent_config.create_agent_config(
            [], role="planner", provider="ollama", model_name="qwen4:35b-a3b-q4_K_M"
        )
        cloud_cfg = agent_config.create_agent_config(
            [], role="planner", provider="ollama-cloud", model_name="kimi-k3.1-pro:cloud"
        )
        self.assertEqual(local_cfg.system_instructions, system_prompt.COMPACT_SYSTEM_PROMPT)
        self.assertEqual(cloud_cfg.system_instructions, system_prompt.SYSTEM_PROMPT)

        # Verify ollama_chat_with_tools compacts and retries on HTTP 400 context overflow
        call_count = 0

        def fake_chat(model, messages, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise RuntimeError(
                    'HTTP 400 Bad Request: {"error":"request (33728 tokens) exceeds the available context size (32768 tokens), try increasing it"}'
                )
            return {
                "text": "recovered after compaction",
                "thinking": "",
                "tool_calls": [],
                "input_tokens": 500,
                "output_tokens": 20,
                "thoughts_tokens": 0,
                "cached_tokens": 0,
                "total_tokens": 520,
                "done_reason": "stop",
                "model": model,
                "is_cloud": False,
            }

        huge_msg = "A" * 20_000
        msgs = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": huge_msg, "images": ["b64_old"]},
            {"role": "assistant", "content": huge_msg},
            {"role": "user", "content": "latest question"},
        ]
        with patch.object(ollama_client, "ollama_chat", side_effect=fake_chat):
            res = ollama_client.ollama_chat_with_tools("qwen4:35b-a3b-q4_K_M", msgs, [])

        self.assertEqual(call_count, 2)
        self.assertEqual(res["text"], "recovered after compaction")
        self.assertNotIn("images", msgs[1])

    def test_phase_clamp_signatures_black_frame_and_stale_render_guards(self) -> None:
        import system_prompt

        # 1. Exact scene_lib signatures present in COMPACT_SYSTEM_PROMPT & total size remains < 10k chars
        self.assertLess(len(system_prompt.COMPACT_SYSTEM_PROMPT), 10_000)
        for token in ("rough=", "normal_path=", "local_loc", "setup_world(color="):
            self.assertIn(token, system_prompt.COMPACT_SYSTEM_PROMPT)

        # 2. clamp_phase_marker blocks premature skips (e.g., 1b -> 3b)
        self.assertEqual(overlord_main.clamp_phase_marker("1a", None, expected_next_id="1a"), "1a")
        self.assertEqual(overlord_main.clamp_phase_marker("3b", None, expected_next_id="1a"), "1a")
        self.assertEqual(overlord_main.clamp_phase_marker("3b", "1a", expected_next_id="1b"), "1b")
        self.assertEqual(overlord_main.clamp_phase_marker("2", "1b"), "2")
        self.assertEqual(overlord_main.clamp_phase_marker("5", "1b"), "2")
        self.assertIsNone(overlord_main.clamp_phase_marker("unknown_phase", "1a"))

        # 3. Black-frame check catches >= 64px pitch-black render before calling VLM, while passing bright render
        with tempfile.TemporaryDirectory() as tmp:
            black_png = Path(tmp) / "black_render.png"
            PILImage.new("RGB", (128, 128), color=(0, 0, 0)).save(black_png)
            with patch.object(ollama_adapter, "ollama_chat_structured") as mock_vlm:
                res_black = asyncio.run(
                    verify_scene_mod.verify_scene(
                        "A sunlit rooftop.",
                        render_path=str(black_png),
                        overview_path="",
                        topdown_path="",
                        api_key=None,
                        current_phase="1a",
                        provider="ollama",
                        vision_model="gemma4:26b",
                    )
                )
            mock_vlm.assert_not_called()
            self.assertFalse(res_black.passed)
            self.assertEqual(res_black.checks[0]["category"], "RENDER_VISIBILITY")

            bright_png = Path(tmp) / "bright_render.png"
            bright_png.write_bytes(_make_png_bytes(128, 128))
            with patch.object(
                ollama_adapter,
                "ollama_chat_structured",
                return_value=(
                    {"checks": [{"category": "ROOM_STRUCTURE", "status": "PASS", "details": "ok"}], "summary": "Phase 1a ok", "passed": True},
                    {"input_tokens": 50, "output_tokens": 20, "total_tokens": 70, "is_cloud": False},
                ),
            ):
                res_bright = asyncio.run(
                    verify_scene_mod.verify_scene(
                        "A sunlit rooftop.",
                        render_path=str(bright_png),
                        overview_path="",
                        topdown_path="",
                        api_key=None,
                        current_phase="1a",
                        provider="ollama",
                        vision_model="gemma4:26b",
                    )
                )
            self.assertTrue(res_bright.passed)

            # 4. Stale render guard in run_scene_verification
            stale_render = Path(tmp) / "phase1a_render.png"
            stale_render.write_bytes(_make_png_bytes(128, 128))
            future_ts = os.path.getmtime(stale_render) + 10.0

            vr_none = asyncio.run(
                overlord_main.run_scene_verification(
                    tmp,
                    "/bin/false",
                    "spec",
                    None,
                    None,
                    "1a",
                    vision_provider="ollama",
                    vision_model="gemma4:26b",
                    min_render_mtime=future_ts,
                    require_fresh_render=False,
                )
            )
            self.assertIsNone(vr_none)

            vr_stale = asyncio.run(
                overlord_main.run_scene_verification(
                    tmp,
                    "/bin/false",
                    "spec",
                    None,
                    None,
                    "4",
                    vision_provider="ollama",
                    vision_model="gemma4:26b",
                    min_render_mtime=future_ts,
                    require_fresh_render=True,
                )
            )
            self.assertIsNotNone(vr_stale)
            self.assertFalse(vr_stale.passed)
            self.assertEqual(vr_stale.checks[0]["category"], "FRESH_RENDER_MISSING")

    def test_word_boundary_ui_texture_repetition_abort_and_local_budget(self) -> None:
        # 1. Word-boundary UI texture match: 'buildings' must NOT trigger forensic telemetry UI prompt
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp) / "tex_cache"
            cache_dir.mkdir()
            captured_prompts: list[str] = []

            def fake_comfy_tex(prompt, output_path, width=1024, height=1024, seed=None):
                captured_prompts.append(prompt)
                Path(output_path).write_bytes(_make_png_bytes(64, 64))
                return output_path

            with patch.object(tools_mod, "_get_texture_cache_root", return_value=str(cache_dir)):
                with patch("comfyui_client.generate_texture", side_effect=fake_comfy_tex):
                    with patch("comfyui_client.make_seamless", side_effect=lambda src, dst: Path(dst).write_bytes(Path(src).read_bytes())):
                        tools_list = tools_mod.create_tools(tmp, "/bin/false")
                        gen_tex = next(t for t in tools_list if t.__name__ == "generate_diffusion_texture")
                        gen_tex(
                            "dark moody night city skyline, distant buildings with lit windows",
                            "night_city_skyline",
                            seamless=True,
                        )
                        gen_tex(
                            "sci-fi holographic medical status readouts",
                            "wall_hud_display",
                            seamless=True,
                        )

            self.assertEqual(len(captured_prompts), 2)
            self.assertNotIn("forensic telemetry", captured_prompts[0].lower())
            self.assertIn("seamless tileable texture", captured_prompts[0].lower())
            self.assertIn("forensic telemetry interface", captured_prompts[1].lower())

        # 2. Repetition loop helper & early stream abort + repeat_penalty retry
        self.assertTrue(ollama_client._has_repetition_loop("Error: Synthetic exception occurred" * 16))
        self.assertFalse(ollama_client._has_repetition_loop("=" * 500))

        class _RepeatingStreamResp:
            def __init__(self, lines: list[bytes]):
                self._lines = lines
                self.status = 200

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return None

            def __iter__(self):
                return iter(self._lines)

        rep_lines = [
            (json.dumps({"message": {"role": "assistant", "content": "Error: Synthetic exception occurred"}}) + "\n").encode("utf-8")
            for _ in range(40)
        ] + [b'{"done": true, "done_reason": "stop"}\n']
        ok_lines = [
            (json.dumps({"message": {"role": "assistant", "content": "Clean recovery answer."}, "done": True, "done_reason": "stop", "prompt_eval_count": 30, "eval_count": 5}) + "\n").encode("utf-8")
        ]
        stream_bodies: list[dict] = []

        def fake_urlopen(req, timeout=None):
            body = json.loads(req.data.decode("utf-8"))
            stream_bodies.append(body)
            if len(stream_bodies) == 1:
                return _RepeatingStreamResp(rep_lines)
            return _RepeatingStreamResp(ok_lines)

        msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": "build"}]
        with patch.object(ollama_client.urllib.request, "urlopen", side_effect=fake_urlopen):
            out = ollama_client.ollama_chat_with_tools("qwen4:35b-a3b-q4_K_M", msgs, [])

        self.assertEqual(len(stream_bodies), 2)
        self.assertIsNone(stream_bodies[0].get("options", {}).get("repeat_penalty"))
        self.assertEqual(stream_bodies[1].get("options", {}).get("repeat_penalty"), 1.18)
        self.assertEqual(out["text"], "Clean recovery answer.")

        # 3. Local Ollama budget scaling & env override
        local_b = agent_config.resolve_overlord_auto_budget("ollama", "qwen4:35b-a3b-q4_K_M")
        cloud_b = agent_config.resolve_overlord_auto_budget("ollama-cloud", "kimi-k3.1-pro:cloud")
        gem_b = agent_config.resolve_overlord_auto_budget("gemini", "gemini-4-neon")
        self.assertEqual(local_b.max_model_calls, 500)
        self.assertEqual(local_b.max_total_tokens, 24_000_000)
        self.assertEqual(cloud_b.max_model_calls, 450)
        self.assertEqual(cloud_b.max_total_tokens, 18_000_000)
        self.assertEqual(gem_b.max_model_calls, 150)
        with patch.dict(os.environ, {"OVERLORD_AUTO_MAX_CALLS": "420", "OVERLORD_AUTO_MAX_TOKENS": "30000000"}):
            over_b = agent_config.resolve_overlord_auto_budget("ollama", "qwen4:35b-a3b-q4_K_M")
            self.assertEqual(over_b.max_model_calls, 420)
            self.assertEqual(over_b.max_total_tokens, 30_000_000)


class TestOverlordAgentAndStages(unittest.TestCase):
    def setUp(self) -> None:
        ollama_client._NO_VISION_MODELS.clear()

    def test_robust_agent_tool_loop_ledger_and_switch_config(self) -> None:
        tool_calls_executed: list[str] = []

        def sample_tool(name: str) -> str:
            """Sample tool for Overlord agent loop."""
            tool_calls_executed.append(name)
            return f"created:{name}"

        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / "usage.jsonl"
            planner_cfg = agent_config.create_agent_config(
                [sample_tool],
                role="planner",
                provider="ollama",
                model_name="qwen4:35b-a3b-q4_K_M",
            )
            builder_cfg = agent_config.create_agent_config(
                [sample_tool],
                role="builder",
                provider="ollama-cloud",
                model_name="mistral-large-4:cloud",
            )
            self.assertIsInstance(planner_cfg, ollama_adapter.OllamaOverlordAgentConfig)

            responses = [
                {
                    "text": "",
                    "thinking": "",
                    "tool_calls": [
                        {
                            "id": "tc1",
                            "type": "function",
                            "function": {
                                "name": "sample_tool",
                                "arguments": {"name": "crate"},
                            },
                        }
                    ],
                    "input_tokens": 1000,
                    "output_tokens": 200,
                    "thoughts_tokens": 0,
                    "cached_tokens": 0,
                    "total_tokens": 1200,
                    "done_reason": "stop",
                    "model": "qwen4:35b-a3b-q4_K_M",
                    "is_cloud": False,
                },
                {
                    "text": "Phase 1a complete.",
                    "thinking": "",
                    "tool_calls": [],
                    "input_tokens": 1500,
                    "output_tokens": 300,
                    "thoughts_tokens": 0,
                    "cached_tokens": 0,
                    "total_tokens": 1800,
                    "done_reason": "stop",
                    "model": "qwen4:35b-a3b-q4_K_M",
                    "is_cloud": False,
                },
                {
                    "text": "Phase 1b complete on cloud.",
                    "thinking": "",
                    "tool_calls": [],
                    "input_tokens": 2000,
                    "output_tokens": 500,
                    "thoughts_tokens": 0,
                    "cached_tokens": 0,
                    "total_tokens": 2500,
                    "done_reason": "stop",
                    "model": "mistral-large-4:cloud",
                    "is_cloud": True,
                },
            ]
            call_iter = iter(responses)

            async def run_flow():
                with patch.dict(os.environ, {"SHOTS_USAGE_LEDGER_PATH": str(ledger_path)}):
                    with patch.object(
                        ollama_client, "ollama_chat", side_effect=lambda *a, **k: next(call_iter)
                    ):
                        robust = agent_config.RobustAgent(planner_cfg, session_dir=tmp)
                        await robust.start()
                        r1 = await robust.chat_and_stream("Build phase 1a")
                        await robust.switch_config(builder_cfg)
                        r2 = await robust.chat_and_stream("Build phase 1b")
                        await robust.stop()
                        return r1, r2

            r1, r2 = asyncio.run(run_flow())
            self.assertIn("Phase 1a complete", r1)
            self.assertIn("Phase 1b complete", r2)
            self.assertEqual(tool_calls_executed, ["crate"])

            entries = [json.loads(line) for line in ledger_path.read_text().splitlines() if line.strip()]
            self.assertEqual(len(entries), 2)
            self.assertEqual(entries[0]["provider"], "ollama")
            self.assertEqual(entries[0]["estimated_cost"], 0.0)
            self.assertEqual(entries[1]["provider"], "ollama-cloud")
            self.assertGreater(entries[1]["estimated_cost"], 0.0)

    def test_verify_scene_ollama_skips_pregate_and_uses_images(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            render_path = Path(tmp) / "render.png"
            overview_path = Path(tmp) / "overview.png"
            topdown_path = Path(tmp) / "topdown.png"
            for p in (render_path, overview_path, topdown_path):
                p.write_bytes(_make_png_bytes(640, 360))

            captured: dict = {}

            def fake_structured(model, sys_inst, user_prompt, schema, images=None, **kwargs):
                captured["model"] = model
                captured["images"] = images
                return (
                    {
                        "passed": True,
                        "checks": [{"name": "ROOM_STRUCTURE", "passed": True, "detail": "Well grounded."}],
                        "summary": "All good.",
                    },
                    {"input_tokens": 200, "output_tokens": 50, "total_tokens": 250, "is_cloud": False},
                )

            with patch.object(verify_scene_mod, "_run_decision_pregate") as mock_pregate:
                with patch.object(
                    ollama_adapter, "ollama_chat_structured", side_effect=fake_structured
                ):
                    result = asyncio.run(
                        verify_scene_mod.verify_scene(
                            "A small diner booth.",
                            render_path=str(render_path),
                            overview_path=str(overview_path),
                            topdown_path=str(topdown_path),
                            api_key=None,
                            provider="ollama",
                            vision_model="gemma4:26b",
                        )
                    )

            mock_pregate.assert_not_called()
            self.assertTrue(result.passed)
            self.assertEqual(result.summary, "All good.")
            self.assertEqual(captured["model"], "gemma4:26b")
            self.assertEqual(len(captured["images"]), 3)

    def test_previs_local_ollama_routes_to_comfyui_without_gemini_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_img = Path(tmp) / "ref.png"
            unloaded: list[str] = []
            generated: list[tuple] = []

            def fake_structured(model, sys_inst, user_prompt, schema, **kwargs):
                return (
                    {
                        "cinematic_trope": "blue_collar_garage",
                        "primary_wall_material": "concrete",
                        "ceiling_type": "exposed",
                        "trope_deconstruction": {
                            "architectural_style": "Low concrete garage",
                            "lighting_logic": "Overhead fluorescent tubes",
                            "focal_points": ["Steel workbench"],
                            "characteristic_clutter": ["Wrenches", "Oil rag"],
                        },
                        "visual_prompt": "24mm wide establishing shot of empty concrete garage.",
                    },
                    {"input_tokens": 100, "output_tokens": 80, "total_tokens": 180, "is_cloud": False},
                )

            def fake_unload(model):
                unloaded.append(model)
                return True

            def fake_gen_texture(prompt, output_path, width=1024, height=1024, seed=None):
                generated.append((prompt, output_path, width, height))
                Path(output_path).write_bytes(_make_png_bytes(width, height))
                return output_path

            with patch.dict(os.environ, {}, clear=True):
                with patch.object(
                    ollama_adapter, "ollama_chat_structured", side_effect=fake_structured
                ):
                    with patch.object(
                        ollama_adapter, "unload_local_ollama_model", side_effect=fake_unload
                    ):
                        with patch(
                            "comfyui_client.generate_texture", side_effect=fake_gen_texture
                        ):
                            path, prompt_json = previs_mod.generate_set_previs(
                                {"set_id": "garage", "description": "Oil-stained garage"},
                                output_image_path=str(out_img),
                                api_key=None,
                                provider="ollama",
                                model_name="qwen4:35b-a3b-q4_K_M",
                                image_provider="auto",
                            )

            self.assertEqual(Path(path), out_img.resolve())
            self.assertTrue(out_img.exists())
            self.assertIn("qwen4:35b-a3b-q4_K_M", unloaded)
            self.assertEqual(generated[0][2], 1344)
            self.assertEqual(generated[0][3], 768)
            self.assertEqual(
                prompt_json["visual_prompt"],
                "24mm wide establishing shot of empty concrete garage.",
            )

    def test_search_catalog_tools_vram_and_finalize_metadata(self) -> None:
        fake_catalog = [
            {
                "filename": "bar_stool_wood.glb",
                "description": "worn wooden bar stool",
                "category": "seating",
                "dimensions_m": [0.45, 0.45, 0.78],
            },
            {
                "filename": "hospital_gurney.glb",
                "description": "wheeled hospital gurney bed",
                "category": "seating",
                "dimensions_m": [2.0, 0.8, 0.9],
            },
        ]
        with patch.object(tools_mod, "get_asset_catalog_data", return_value=fake_catalog):
            with patch.object(
                ollama_adapter,
                "ollama_chat_structured",
                return_value=(
                    {"suitable_filenames": ["bar_stool_wood.glb"]},
                    {"input_tokens": 50, "output_tokens": 20, "total_tokens": 70, "is_cloud": False},
                ),
            ):
                hits = tools_mod.search_asset_catalog(
                    category="seating",
                    context="dim dive bar interior",
                    fast_provider="ollama",
                    fast_model="qwen4:35b-a3b-q4_K_M",
                )
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["filename"], "bar_stool_wood.glb")

        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp) / "tex_cache"
            cache_dir.mkdir()
            unloaded: list[str] = []

            def fake_comfy_tex(prompt, output_path, width=1024, height=1024, seed=None):
                Path(output_path).write_bytes(_make_png_bytes(128, 128))
                return output_path

            with patch.object(tools_mod, "_get_texture_cache_root", return_value=str(cache_dir)):
                with patch.object(
                    ollama_adapter,
                    "unload_local_ollama_model",
                    side_effect=lambda m: unloaded.append(m) or True,
                ):
                    with patch("comfyui_client.generate_texture", side_effect=fake_comfy_tex):
                        tools_list = tools_mod.create_tools(
                            session_dir=tmp,
                            blender_path="/bin/false",
                            fast_provider="ollama",
                            fast_model="qwen4:35b-a3b-q4_K_M",
                            local_ollama_models=["qwen4:35b-a3b-q4_K_M", "gemma4:26b"],
                        )
                        gen_tex_tool = next(
                            t for t in tools_list if t.__name__ == "generate_diffusion_texture"
                        )
                        result_msg = gen_tex_tool(
                            "aquamarine quartz terrazzo speckles",
                            "terrazzo_sample",
                            seamless=False,
                        )
                        self.assertEqual(result_msg, "textures/terrazzo_sample_diffuse.png")
                        self.assertEqual(unloaded, ["qwen4:35b-a3b-q4_K_M", "gemma4:26b"])

        with patch.object(
            ollama_adapter,
            "ollama_chat_structured",
            return_value=(
                {
                    "mood_tags": ["gritty"],
                    "lighting_style": "Fluorescent",
                    "style_keywords": ["industrial"],
                    "architectural_notes": "Concrete walls",
                    "anchor_elements": ["Steel Workbench"],
                },
                {"input_tokens": 80, "output_tokens": 40, "total_tokens": 120, "is_cloud": False},
            ),
        ):
            meta = finalize_mod.generate_cinematic_metadata(
                "A concrete workshop.",
                api_key=None,
                provider="ollama",
                model_name="qwen4:35b-a3b-q4_K_M",
            )
            self.assertEqual(meta["mood_tags"], ["gritty"])
            self.assertEqual(meta["anchor_elements"], ["Steel Workbench"])

    def test_main_cli_flags_and_missing_key_behavior(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            with patch.object(
                sys,
                "argv",
                [
                    "main.py",
                    "--provider",
                    "ollama",
                    "--thinking-model",
                    "qwen4:35b-a3b-q4_K_M",
                    "--model",
                    "qwen4:35b-a3b-q4_K_M",
                    "--vision-model",
                    "gemma4:26b",
                    "--fast-model",
                    "gemma4:26b",
                    "--image-provider",
                    "comfyui",
                    "--set-spec",
                    "/nonexistent/set_spec.json",
                ],
            ):
                # Expect FileNotFoundError/exit because set_spec doesn't exist,
                # NOT because GEMINI_API_KEY is missing.
                with self.assertRaises(SystemExit) as ctx:
                    overlord_main.main()
                self.assertEqual(ctx.exception.code, 1)

    def test_phase5_fresh_render_selection_blank_frame_and_overwrite_guard(self) -> None:
        # 1. find_latest_renders(min_mtime=...) prefers fresh Phase 5 render over older 'wide' render
        with tempfile.TemporaryDirectory() as tmp:
            old_wide = Path(tmp) / "qa_master_wide.png"
            old_wide.write_bytes(_make_png_bytes(128, 128))
            old_ts = os.path.getmtime(old_wide) - 10.0
            os.utime(old_wide, (old_ts, old_ts))

            turn_start = old_ts + 5.0
            fresh_render = Path(tmp) / "final_overview.png"
            fresh_ov = Path(tmp) / "final_overview_overview.png"
            fresh_render.write_bytes(_make_png_bytes(128, 128))
            fresh_ov.write_bytes(_make_png_bytes(128, 128))
            new_ts = turn_start + 2.0
            os.utime(fresh_render, (new_ts, new_ts))
            os.utime(fresh_ov, (new_ts, new_ts))

            r_path, ov_path, _ = overlord_main.find_latest_renders(tmp, min_mtime=turn_start)
            self.assertEqual(r_path, str(fresh_render))
            self.assertEqual(ov_path, str(fresh_ov))

            # 2. Flat uniform blank grey render is rejected before calling VLM
            flat_png = Path(tmp) / "flat_blank.png"
            PILImage.new("RGB", (128, 128), color=(55, 55, 55)).save(flat_png)
            with patch.object(ollama_adapter, "ollama_chat_structured") as mock_vlm:
                res_flat = asyncio.run(
                    verify_scene_mod.verify_scene(
                        "Rooftop set.",
                        render_path=str(flat_png),
                        overview_path="",
                        topdown_path="",
                        api_key=None,
                        current_phase="5",
                        provider="ollama",
                        vision_model="gemma4:26b",
                    )
                )
            mock_vlm.assert_not_called()
            self.assertFalse(res_flat.passed)
            self.assertEqual(res_flat.checks[0]["category"], "RENDER_VISIBILITY")

            # 3. write_blender_script rejects destructive shrink overwrite of existing scene_builder.py
            tools_list = tools_mod.create_tools(tmp, "/bin/false")
            write_fn = next(t for t in tools_list if t.__name__ == "write_blender_script")
            big_script = "\n".join(f"x_{i} = {i}" for i in range(100)) + "\n"
            res_init = write_fn(big_script)
            self.assertIn("SUCCESS", res_init.upper())

            stub = "import bpy\nbpy.ops.wm.open_mainfile(filepath='session_scene.blend')\n"
            res_wipe = write_fn(stub)
            self.assertIn("Destructive overwrite blocked", res_wipe)
            preserved = (Path(tmp) / "scene_builder.py").read_text(encoding="utf-8")
            self.assertIn("x_99 = 99", preserved)

    def test_auto_render_fallback_and_stale_marker_ignore(self) -> None:
        # 1. Stale past-phase marker is ignored when advancing to expected_next_id
        self.assertIsNone(overlord_main.clamp_phase_marker("1a", "1a", expected_next_id="1b"))
        self.assertEqual(overlord_main.clamp_phase_marker("1b", "1a", expected_next_id="1b"), "1b")

        # 2. Freshly updated session_scene.blend triggers auto-render fallback instead of FRESH_RENDER_MISSING
        with tempfile.TemporaryDirectory() as tmp:
            blend_path = Path(tmp) / "session_scene.blend"
            blend_path.write_bytes(b"BLENDER_FAKE")
            turn_start = os.path.getmtime(blend_path) - 1.0

            auto_render_calls: list[tuple] = []

            def fake_render_viewport(camera_name: str = "", output_filename: str = "render.png") -> str:
                auto_render_calls.append((camera_name, output_filename))
                out = Path(tmp) / output_filename
                out.write_bytes(_make_png_bytes(128, 128))
                return str(out)

            fake_render_viewport.__name__ = "render_viewport"

            with patch.object(overlord_main, "create_tools", return_value=[fake_render_viewport]):
                with patch.object(overlord_main, "extract_object_inventory", return_value=([], [])):
                    with patch.object(
                        ollama_adapter,
                        "ollama_chat_structured",
                        return_value=(
                            {
                                "checks": [{"category": "ROOM_STRUCTURE", "status": "PASS", "details": "ok"}],
                                "summary": "Phase 1b ok",
                                "passed": True,
                            },
                            {"input_tokens": 50, "output_tokens": 20, "total_tokens": 70, "is_cloud": False},
                        ),
                    ):
                        vr_auto = asyncio.run(
                            overlord_main.run_scene_verification(
                                tmp,
                                "/bin/false",
                                "spec",
                                None,
                                None,
                                "1b",
                                vision_provider="ollama",
                                vision_model="gemma4:26b",
                                min_render_mtime=turn_start,
                                require_fresh_render=True,
                                local_ollama_models=["qwen4:35b-a3b-q4_K_M"],
                            )
                        )
            self.assertEqual(len(auto_render_calls), 1)
            self.assertEqual(auto_render_calls[0][1], "phase1b_auto_render.png")
            self.assertTrue(vr_auto.passed)

            # 3. Stale session_scene.blend older than turn_start must NOT trigger auto-render
            old_ts = turn_start - 30.0
            os.utime(blend_path, (old_ts, old_ts))
            for png in Path(tmp).glob("*.png"):
                png.unlink()
            with patch.object(overlord_main, "create_tools") as mock_ct:
                vr_missing = asyncio.run(
                    overlord_main.run_scene_verification(
                        tmp,
                        "/bin/false",
                        "spec",
                        None,
                        None,
                        "1b",
                        vision_provider="ollama",
                        vision_model="gemma4:26b",
                        min_render_mtime=turn_start,
                        require_fresh_render=True,
                    )
                )
            mock_ct.assert_not_called()
            self.assertFalse(vr_missing.passed)
            self.assertEqual(vr_missing.checks[0]["category"], "FRESH_RENDER_MISSING")

    def test_phase4_guards_and_prompt_clarifications(self) -> None:
        from system_prompt import COMPACT_SYSTEM_PROMPT
        import main as overlord_main
        import inspect

        # 1. COMPACT_SYSTEM_PROMPT includes the 3 clarifications and stays < 10k chars
        self.assertLess(len(COMPACT_SYSTEM_PROMPT), 10_000)
        self.assertIn("FULL dimensions", COMPACT_SYSTEM_PROMPT)
        self.assertIn("agent tools", COMPACT_SYSTEM_PROMPT)
        self.assertIn('entity_kind="wall_mounted"', COMPACT_SYSTEM_PROMPT)

        with tempfile.TemporaryDirectory() as tmp:
            tools_list = tools_mod.create_tools(tmp, "/bin/false")
            tool_map = {t.__name__: t for t in tools_list}
            write_fn = tool_map["write_blender_script"]
            patch_fn = tool_map["patch_blender_script"]

            # Seed an existing multi-phase scene_builder.py with >= 90 lines + geometry + camera
            geom_lines = [
                "import bpy",
                "from scene_lib import reset_scene, cube, camera, mat, textured_mat, setup_collections",
                "reset_scene()",
                "cols = setup_collections()",
                "m_floor = mat('Floor', (0.3, 0.3, 0.3, 1.0))",
                "cube('Floor', (0, 0, -0.1), (14.0, 14.0, 0.2), m=m_floor, coll=cols['01_Shell'])",
                "camera('CAM_master_wide', (0, -5, 2.0), (0, 0, 1.0), focal_length=24.0)",
            ] + [f"prop_{i} = {i}" for i in range(90)]
            self.assertIn("SUCCESS", write_fn("\n".join(geom_lines) + "\n").upper())

            # 2a. Phase-4-only rewrite (> 40% line count!) that drops geometry/cameras must be blocked
            phase4_only = "\n".join(
                ["import bpy", "from scene_lib import textured_mat", "m = textured_mat('m', '//textures/a.png')"]
                + [f"tex_{i} = {i}" for i in range(45)]
            )
            res_drop = write_fn(phase4_only)
            self.assertIn("Destructive overwrite blocked", res_drop)

            # 2b. Script calling generate_diffusion_texture / generate_material_maps inside scene_builder.py must be blocked
            bad_write = "\n".join(geom_lines + ["d = generate_diffusion_texture('concrete', 'roof')", "maps = generate_material_maps(d)"])
            res_tool_write = write_fn(bad_write)
            self.assertIn("agent tool(s)", res_tool_write)
            self.assertIn("generate_diffusion_texture", res_tool_write)

            # 2c. Patch adding tool call into Blender script must be blocked; valid textured_mat patch + comment succeeds
            res_tool_patch = patch_fn(
                "prop_89 = 89",
                "prop_89 = 89\nd = generate_diffusion_texture('concrete', 'roof')",
            )
            self.assertIn("agent tool(s)", res_tool_patch)

            res_ok_patch = patch_fn(
                "prop_89 = 89",
                "prop_89 = 89\n# Generated via generate_diffusion_texture tool first\nm_roof = textured_mat('Roof', '//textures/roof_diffuse.png')",
            )
            self.assertIn("Successfully patched scene_builder.py", res_ok_patch)

        # 3. Embedded audit in main.py and validate_scene_integrity in scene_lib.py use 3-layer geometry/entity_kind/LLM checks instead of brittle keyword lists
        inv_src = inspect.getsource(overlord_main.extract_object_inventory)
        for token in ("_is_attached_to_structure", "_resolve_entity_kind", "entity_kind", "AUDIT_CANDIDATES_JSON:"):
            self.assertIn(token, inv_src)
        self.assertNotIn("wall_mounted_prop_kw", inv_src)
        sl_src = (Path(__file__).resolve().parent / "scene_lib.py").read_text(encoding="utf-8")
        for token in ("_is_attached_to_structure_sl", "resolve_entity_kind", "entity_kind", "wall_mounted"):
            self.assertIn(token, sl_src)
        self.assertNotIn("wall_mounted_prop_kw", sl_src)

    def test_context_preservation_phase_lock_and_grounded_ollama_verify(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # 1. RobustAgent.switch_config keeps session intact when planner & builder use same Ollama model
            cfg_plan = agent_config.OllamaOverlordAgentConfig(
                model_name="ollama:qwen4:35b-a3b-q4_K_M",
                role="planner",
                provider="ollama",
            )
            cfg_same = agent_config.OllamaOverlordAgentConfig(
                model_name="ollama:qwen4:35b-a3b-q4_K_M",
                role="builder",
                provider="ollama",
            )
            cfg_diff = agent_config.OllamaOverlordAgentConfig(
                model_name="ollama:gemma4:26b",
                role="builder",
                provider="ollama",
            )
            r_agent = agent_config.RobustAgent(cfg_plan, tmp)

            async def _exercise_switch() -> None:
                await r_agent.start()
                orig = r_agent.agent
                await r_agent.switch_config(cfg_same, label="builder")
                self.assertIs(r_agent.agent, orig)
                self.assertEqual(r_agent.config.role, "builder")
                await r_agent.switch_config(cfg_diff, label="builder")
                self.assertIsNot(r_agent.agent, orig)
                await r_agent.stop()

            asyncio.run(_exercise_switch())

            # 2. Post-1a full rewrite lock in write_blender_script (not cleared by reset_session_turn_state)
            tools_list = tools_mod.create_tools(tmp, "/bin/false")
            write_fn = next(t for t in tools_list if t.__name__ == "write_blender_script")
            full_geom = "\n".join(
                [
                    "import bpy",
                    "from scene_lib import reset_scene, cube, camera, setup_collections",
                    "reset_scene()",
                    "cols = setup_collections()",
                    "cube('Floor', (0, 0, -0.1), (14.0, 14.0, 0.2), coll=cols['01_Shell'])",
                    "camera('CAM_master_wide', (0, -5, 2.0), (0, 0, 1.0))",
                ]
                + [f"v_{i} = {i}" for i in range(45)]
            )
            tools_mod.set_session_phase(tmp, "1a")
            self.assertIn("SUCCESS", write_fn(full_geom).upper())

            tools_mod.set_session_phase(tmp, "1b")
            tools_mod.reset_session_turn_state(tmp)
            res_locked = write_fn(full_geom)
            self.assertIn("disabled after Phase 1a", res_locked)
            self.assertIn("Phase 1b", res_locked)
            tools_mod.set_session_phase(tmp, None)

            # 3. Ollama verify_scene omits original reference image and enforces observed_render_description first
            render_png = Path(tmp) / "render.png"
            ref_png = Path(tmp) / "ref.png"
            render_png.write_bytes(_make_png_bytes(128, 128))
            PILImage.new("RGB", (128, 128), color=(210, 170, 120)).save(ref_png)

            captured: dict = {}

            def fake_structured(model_name, sys_prompt, user_prompt, schema, images=None, timeout_s=None):
                captured["user_prompt"] = user_prompt
                captured["schema"] = schema
                captured["images"] = list(images or [])
                return (
                    {
                        "observed_render_description": "Enclosed dark brick room lighting mismatch.",
                        "checks": [{"category": "ROOM_STRUCTURE", "status": "FAIL", "details": "enclosed room"}],
                        "summary": "Phase 1b failed",
                        "passed": False,
                    },
                    {"input_tokens": 20, "output_tokens": 10, "total_tokens": 30, "is_cloud": False},
                )

            with patch.object(ollama_adapter, "ollama_chat_structured", side_effect=fake_structured):
                vr = asyncio.run(
                    verify_scene_mod.verify_scene(
                        "Open-air rooftop.",
                        render_path=str(render_png),
                        overview_path="",
                        topdown_path="",
                        reference_image_path=str(ref_png),
                        api_key=None,
                        current_phase="1b",
                        provider="ollama",
                        vision_model="gemma4:26b",
                    )
                )
            self.assertFalse(vr.passed)
            self.assertEqual(len(captured["images"]), 1)
            self.assertNotIn("original reference image", captured["user_prompt"])
            self.assertEqual(captured["schema"]["required"][0], "observed_render_description")

    def test_floor_datum_prompts_and_warning_plumbing(self) -> None:
        from system_prompt import COMPACT_SYSTEM_PROMPT, SYSTEM_PROMPT
        import inspect

        self.assertLess(len(COMPACT_SYSTEM_PROMPT), 10_000)
        self.assertIn("playable walking deck MUST be at `Z=0`", COMPACT_SYSTEM_PROMPT)
        self.assertIn("Playable Floor Datum", SYSTEM_PROMPT)
        self.assertIn("visible_shadow=False", COMPACT_SYSTEM_PROMPT)
        self.assertIn("visible_shadow = False", SYSTEM_PROMPT)
        self.assertIn("synthesized in Phase 4", verify_scene_mod.VERIFICATION_PROMPT)

        self.assertIn("FLOOR_DATUM_WARNING", verify_scene_mod.BLOCKING_SCENE_WARNING_CODES)
        inv_src = inspect.getsource(overlord_main.extract_object_inventory)
        self.assertIn("FLOOR_DATUM_WARNING", inv_src)
        self.assertIn("_is_attached_to_structure", inv_src)
        self.assertIn("_resolve_entity_kind", inv_src)
        self.assertIn("AUDIT_CANDIDATES_JSON", inv_src)

        tools_src = (Path(__file__).resolve().parent / "tools.py").read_text(encoding="utf-8")
        self.assertIn('"FLOOR_DATUM_WARNING"', tools_src)
        sl_src = (Path(__file__).resolve().parent / "scene_lib.py").read_text(encoding="utf-8")
        self.assertIn("FLOOR_DATUM_WARNING", sl_src)
        self.assertIn("_is_attached_to_structure_sl", sl_src)

    def test_patch_blender_script_resilience_and_chainlink_prompt_rules(self) -> None:
        from system_prompt import COMPACT_SYSTEM_PROMPT, SYSTEM_PROMPT

        # 1. Open chain-link fence rules present & COMPACT_SYSTEM_PROMPT remains < 10k chars
        self.assertLess(len(COMPACT_SYSTEM_PROMPT), 10_000)
        self.assertIn("chain-link fence", SYSTEM_PROMPT.lower())
        self.assertIn("alpha", SYSTEM_PROMPT.lower())
        self.assertIn("chain-link fence", COMPACT_SYSTEM_PROMPT.lower())
        self.assertIn("alpha-slab", COMPACT_SYSTEM_PROMPT.lower())

        # 2. patch_blender_script tolerates read_blender_script line-number prefixes & trailing whitespace
        with tempfile.TemporaryDirectory() as tmp:
            tools_list = tools_mod.create_tools(tmp, "/bin/false")
            patch_fn = next(t for t in tools_list if t.__name__ == "patch_blender_script")
            script_path = Path(tmp) / "scene_builder.py"
            script_path.write_text(
                "import bpy   \n"
                "from scene_lib import cube, setup_collections\n"
                "cols = setup_collections()\n"
                "fence_post_a = cube('PostA', (0, 0, 1), (0.05, 0.05, 2), coll=cols['02_Architecture'])   \n"
                "fence_post_b = cube('PostB', (2, 0, 1), (0.05, 0.05, 2), coll=cols['02_Architecture'])\n"
                "dup_line = 1\n"
                "dup_line = 1\n",
                encoding="utf-8",
            )

            # 2a. Target & replacement carry accidental `  4 | ` prefixes from read_blender_script()
            res_nums = patch_fn(
                "   4 | fence_post_a = cube('PostA', (0, 0, 1), (0.05, 0.05, 2), coll=cols['02_Architecture'])   ",
                "   4 | fence_post_a = cube('PostA_Updated', (0, 0, 1), (0.06, 0.06, 2), coll=cols['02_Architecture'])",
            )
            self.assertIn("Successfully patched scene_builder.py", res_nums)
            updated = script_path.read_text(encoding="utf-8")
            self.assertIn("PostA_Updated", updated)
            self.assertNotIn("   4 | ", updated)

            # 2b. Trailing whitespace differences match uniquely while preserving line breaks
            res_ws = patch_fn(
                "fence_post_a = cube('PostA_Updated', (0, 0, 1), (0.06, 0.06, 2), coll=cols['02_Architecture'])   \n"
                "fence_post_b = cube('PostB', (2, 0, 1), (0.05, 0.05, 2), coll=cols['02_Architecture'])   ",
                "fence_post_a = cube('PostA_Updated', (0, 0, 1), (0.06, 0.06, 2), coll=cols['02_Architecture'])\n"
                "fence_post_b = cube('PostB_Updated', (2, 0, 1), (0.06, 0.06, 2), coll=cols['02_Architecture'])",
            )
            self.assertIn("Successfully patched scene_builder.py", res_ws)
            updated2 = script_path.read_text(encoding="utf-8")
            self.assertIn("PostB_Updated", updated2)
            self.assertIn("PostB_Updated', (2, 0, 1), (0.06, 0.06, 2), coll=cols['02_Architecture'])\ndup_line = 1", updated2)

            # 2c. Genuinely missing & ambiguous targets still fail cleanly
            res_missing = patch_fn("does_not_exist = 999", "does_not_exist = 1")
            self.assertIn("was not found", res_missing)

            res_ambig = patch_fn("dup_line = 1   ", "dup_line = 2")
            self.assertIn("found 2 times", res_ambig)

    def test_missing_catalog_glb_rejected_and_placeholder_patch_blocked(self) -> None:
        tools_src = (Path(__file__).resolve().parent / "tools.py").read_text(encoding="utf-8")
        sl_src = (Path(__file__).resolve().parent / "scene_lib.py").read_text(encoding="utf-8")
        main_src = (Path(__file__).resolve().parent / "main.py").read_text(encoding="utf-8")

        self.assertIn("ASSET_FALLBACK_PROXY_WARNING", verify_scene_mod.BLOCKING_SCENE_WARNING_CODES)
        self.assertIn("ASSET_FALLBACK_PROXY_WARNING", sl_src)
        self.assertIn("ASSET_FALLBACK_PROXY_WARNING", main_src)
        self.assertIn("_is_attached_to_structure_sl", sl_src)
        self.assertIn("_is_attached_to_structure", main_src)
        self.assertIn("entity_kind", sl_src)
        self.assertIn("AUDIT_CANDIDATES_JSON", main_src)
        self.assertIn("CATALOG_MISSING_ASSET_ERROR", tools_src)
        self.assertLessEqual(ollama_client.default_message_char_budget("kimi-k3.1-pro:cloud"), 120_000)

        with tempfile.TemporaryDirectory() as tmp:
            tools_list = tools_mod.create_tools(tmp, "/bin/false")
            tool_map = {t.__name__: t for t in tools_list}
            write_fn = tool_map["write_blender_script"]
            patch_fn = tool_map["patch_blender_script"]

            # 1. Hallucinated .glb in write_blender_script is rejected with suggestion
            bad_write = "\n".join(
                [
                    "import bpy",
                    "from scene_lib import reset_scene, cube, camera, setup_collections, import_glb_asset",
                    "reset_scene()",
                    "cols = setup_collections()",
                    "cube('Floor', (0, 0, -0.1), (14.0, 14.0, 0.2), coll=cols['01_Shell'])",
                    "camera('CAM_master_wide', (0, -5, 2.0), (0, 0, 1.0))",
                    "import_glb_asset('nonexistent_wooden_crate_99.glb', 'Crate_Bad', (1, 1, 0))",
                ]
                + [f"v_{i} = {i}" for i in range(40)]
            )
            res_bad_write = write_fn(bad_write)
            self.assertIn("does not exist in blender/assets/", res_bad_write)

            # 2. Valid catalog .glb (crate.glb) in write_blender_script succeeds
            good_write = bad_write.replace("nonexistent_wooden_crate_99.glb", "crate.glb").replace("Crate_Bad", "Crate_OK")
            self.assertIn("SUCCESS", write_fn(good_write).upper())

            # 3. Hallucinated .glb in patch_blender_script is rejected
            res_bad_patch = patch_fn(
                "v_0 = 0",
                "v_0 = 0\nimport_glb_asset('cardboard_box.glb', 'Box_Bad', (2, 2, 0))",
            )
            self.assertIn("does not exist in blender/assets/", res_bad_patch)

            # 4. Compacted placeholder passed as target_code is rejected with read_blender_script hint
            res_placeholder = patch_fn(
                "[compacted — call read_blender_script() before patching]",
                "v_0 = 1",
            )
            self.assertIn("read_blender_script(", res_placeholder)

    def test_run_blender_logs_traceback_and_turn1_phase_gates_on_verification(self) -> None:
        import inspect
        import subprocess
        from io import StringIO

        # 1. run_blender prints [Tools] run_blender failed when Blender outputs a Traceback
        with tempfile.TemporaryDirectory() as tmp:
            tools_list = tools_mod.create_tools(tmp, "/bin/false")
            run_fn = next(t for t in tools_list if t.__name__ == "run_blender")
            (Path(tmp) / "scene_builder.py").write_text("print('hi')\n", encoding="utf-8")

            fake_proc = subprocess.CompletedProcess(
                args=["/bin/false", "-b", "-P", "scene_builder.py"],
                returncode=0,
                stdout=(
                    "Traceback (most recent call last):\n"
                    '  File "scene_builder.py", line 10, in <module>\n'
                    "TypeError: cylinder() got an unexpected keyword argument 'foo'\n"
                ),
                stderr="",
            )
            buf = StringIO()
            with patch.object(tools_mod.subprocess, "run", return_value=fake_proc), patch("sys.stdout", buf):
                out = run_fn()
            self.assertIn("TypeError: cylinder()", out)
            self.assertIn("[Tools] run_blender failed (rc=0): TypeError: cylinder()", buf.getvalue())

        # 2. main.py Turn 1 initial and deferred Turn 1 gate current_phase_id on verification with require_fresh_render=bool(marker)
        main_src = (Path(__file__).resolve().parent / "main.py").read_text(encoding="utf-8")
        self.assertIn("require_fresh_render=bool(marker)", main_src)
        loop_src = inspect.getsource(overlord_main.interactive_loop)
        self.assertGreaterEqual(loop_src.count("require_fresh_render=bool(marker)"), 2)
        self.assertIn('verify_phase = marker or current_phase_id or "1a"', loop_src)

    def test_generic_gltf_texture_filter(self) -> None:
        for pat in (tools_mod._GENERIC_GLTF_TEXTURE_RE, finalize_mod._GENERIC_GLTF_TEXTURE_RE):
            self.assertIsNotNone(pat.match("Image_0.jpg"))
            self.assertIsNotNone(pat.match("Image_4.001.png"))
            self.assertIsNone(pat.match("hillside_grass_moss_roughness.png"))
            self.assertIsNone(pat.match("roof_deck_concrete_diffuse.png"))

    def test_compact_prompt_signatures_wrapup_nudge_and_script_autorun(self) -> None:
        from system_prompt import COMPACT_SYSTEM_PROMPT

        # 1. COMPACT_SYSTEM_PROMPT has exact architectural helper signatures and stays < 10k chars
        self.assertLess(len(COMPACT_SYSTEM_PROMPT), 10_000)
        for sig in (
            "add_door(",
            "add_window_backdrop(",
            "add_venetian_blinds(",
            "add_framed_art(",
            "add_surveillance_corkboard(",
            "add_wall_clock(",
        ):
            self.assertIn(sig, COMPACT_SYSTEM_PROMPT)

        # 2. ollama_chat_with_tools injects wrapup_nudge with 2 rounds left and sets hit_round_cap
        def dummy_tool(x: str = "ok") -> str:
            return f"ran:{x}"

        captured_nudge_contents: list[str] = []

        def fake_loop_chat(model, messages, **kwargs):
            for m in messages:
                if m.get("role") == "tool" and "[SYSTEM NOTICE:" in str(m.get("content") or ""):
                    captured_nudge_contents.append(str(m["content"]))
            return {
                "text": "",
                "thinking": "",
                "tool_calls": [
                    {
                        "id": "tc_loop",
                        "type": "function",
                        "function": {"name": "dummy_tool", "arguments": {"x": "patch"}},
                    }
                ],
                "input_tokens": 20,
                "output_tokens": 10,
                "thoughts_tokens": 0,
                "cached_tokens": 0,
                "total_tokens": 30,
                "done_reason": "stop",
                "model": model,
                "is_cloud": False,
            }

        msgs = [{"role": "user", "content": "Build"}]
        with patch.object(ollama_client, "ollama_chat", side_effect=fake_loop_chat):
            capped_res = ollama_client.ollama_chat_with_tools(
                "qwen4:35b-a3b-q4_K_M",
                msgs,
                [dummy_tool],
                max_tool_rounds=4,
                wrapup_nudge="Call run_blender and render_viewport now.",
            )
        self.assertTrue(capped_res["hit_round_cap"])
        self.assertGreaterEqual(len(captured_nudge_contents), 1)
        self.assertIn("Call run_blender and render_viewport now.", captured_nudge_contents[0])

        # Normal exit without hitting max_tool_rounds sets hit_round_cap=False
        with patch.object(
            ollama_client,
            "ollama_chat",
            return_value={
                "text": "Done",
                "thinking": "",
                "tool_calls": [],
                "input_tokens": 10,
                "output_tokens": 5,
                "thoughts_tokens": 0,
                "cached_tokens": 0,
                "total_tokens": 15,
                "done_reason": "stop",
                "model": "qwen4:35b-a3b-q4_K_M",
                "is_cloud": False,
            },
        ):
            clean_res = ollama_client.ollama_chat_with_tools(
                "qwen4:35b-a3b-q4_K_M",
                [{"role": "user", "content": "Done"}],
                [dummy_tool],
                max_tool_rounds=4,
                wrapup_nudge="Call run_blender and render_viewport now.",
            )
        self.assertFalse(clean_res["hit_round_cap"])

        # 3. run_scene_verification auto-runs run_blender() + render_viewport() when scene_builder.py is newer
        with tempfile.TemporaryDirectory() as tmp:
            script_path = Path(tmp) / "scene_builder.py"
            blend_path = Path(tmp) / "session_scene.blend"
            script_path.write_text("import bpy\n", encoding="utf-8")
            turn_start = os.path.getmtime(script_path) - 1.0

            events: list[str] = []

            def fake_run_blender_ok() -> str:
                events.append("run_blender")
                blend_path.write_bytes(b"BLENDER_UPDATED")
                return "AUTOMATIC_SAVE_SUCCESS"

            fake_run_blender_ok.__name__ = "run_blender"

            def fake_render_vp_ok(camera_name: str = "", output_filename: str = "render.png") -> str:
                events.append(f"render_viewport:{output_filename}")
                out = Path(tmp) / output_filename
                out.write_bytes(_make_png_bytes(128, 128))
                return str(out)

            fake_render_vp_ok.__name__ = "render_viewport"

            with patch.object(
                overlord_main,
                "create_tools",
                return_value=[fake_run_blender_ok, fake_render_vp_ok],
            ):
                with patch.object(overlord_main, "extract_object_inventory", return_value=([], [])):
                    with patch.object(
                        ollama_adapter,
                        "ollama_chat_structured",
                        return_value=(
                            {
                                "checks": [{"category": "ROOM_STRUCTURE", "status": "PASS", "details": "ok"}],
                                "summary": "Auto-run ok",
                                "passed": True,
                            },
                            {"input_tokens": 50, "output_tokens": 20, "total_tokens": 70, "is_cloud": False},
                        ),
                    ):
                        vr_ok = asyncio.run(
                            overlord_main.run_scene_verification(
                                tmp,
                                "/bin/false",
                                "spec",
                                None,
                                None,
                                "1a",
                                vision_provider="ollama",
                                vision_model="gemma4:26b",
                                min_render_mtime=turn_start,
                                require_fresh_render=True,
                            )
                        )
            self.assertEqual(events, ["run_blender", "render_viewport:phase1a_auto_render.png"])
            self.assertTrue(vr_ok.passed)

        # 4. If auto-run run_blender() crashes, report BLENDER_SCRIPT_ERROR with traceback instead of FRESH_RENDER_MISSING
        with tempfile.TemporaryDirectory() as tmp:
            script_path = Path(tmp) / "scene_builder.py"
            script_path.write_text("add_door('D', location=(0, 0, 0))\n", encoding="utf-8")
            turn_start = os.path.getmtime(script_path) - 1.0

            def fake_run_blender_crash() -> str:
                return (
                    "Traceback (most recent call last):\n"
                    '  File "scene_builder.py", line 1, in <module>\n'
                    "TypeError: add_door() got an unexpected keyword argument 'location'\n"
                )

            fake_run_blender_crash.__name__ = "run_blender"

            with patch.object(overlord_main, "create_tools", return_value=[fake_run_blender_crash]):
                vr_err = asyncio.run(
                    overlord_main.run_scene_verification(
                        tmp,
                        "/bin/false",
                        "spec",
                        None,
                        None,
                        "1a",
                        vision_provider="ollama",
                        vision_model="gemma4:26b",
                        min_render_mtime=turn_start,
                        require_fresh_render=True,
                    )
                )
            self.assertFalse(vr_err.passed)
            self.assertEqual(vr_err.checks[0]["category"], "BLENDER_SCRIPT_ERROR")
            self.assertIn("TypeError: add_door()", vr_err.checks[0]["details"])

    def test_unified_vram_handoffs_across_comfyui_ollama_and_blender(self) -> None:
        import comfyui_client
        import subprocess

        # 1. comfyui_client.free_vram posts /free {unload_models, free_memory}, clears dirty flag,
        #    and honors OVERLORD_OLLAMA_FREE_VRAM=0 / OVERLORD_FREE_VRAM=0.
        posted_free: list[tuple[str, dict]] = []

        class _FreeResp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return b""

        def fake_free_urlopen(req, timeout=None):
            posted_free.append((req.full_url, json.loads(req.data.decode("utf-8"))))
            return _FreeResp()

        comfyui_client._COMFYUI_VRAM_DIRTY = True
        with patch.object(comfyui_client.urllib.request, "urlopen", side_effect=fake_free_urlopen):
            self.assertTrue(comfyui_client.free_vram("http://127.0.0.1:8188/"))
        self.assertFalse(comfyui_client._COMFYUI_VRAM_DIRTY)
        self.assertEqual(
            posted_free,
            [("http://127.0.0.1:8188/free", {"unload_models": True, "free_memory": True})],
        )

        # free_vram_if_dirty is a 0ms no-op when clean, and posts once when dirty
        posted_free.clear()
        with patch.object(comfyui_client.urllib.request, "urlopen", side_effect=fake_free_urlopen):
            self.assertFalse(comfyui_client.free_vram_if_dirty())
            self.assertEqual(posted_free, [])
            comfyui_client._COMFYUI_VRAM_DIRTY = True
            self.assertTrue(comfyui_client.free_vram_if_dirty())
            self.assertEqual(len(posted_free), 1)
            self.assertFalse(comfyui_client._COMFYUI_VRAM_DIRTY)

        # Disabled via env
        posted_free.clear()
        comfyui_client._COMFYUI_VRAM_DIRTY = True
        with patch.dict(os.environ, {"OVERLORD_FREE_VRAM": "0"}):
            with patch.object(comfyui_client.urllib.request, "urlopen", side_effect=fake_free_urlopen):
                self.assertFalse(comfyui_client.free_vram())
                self.assertFalse(ollama_client.unload_local_ollama_model("gemma4:26b"))
        self.assertEqual(posted_free, [])
        with patch.dict(os.environ, {"OVERLORD_OLLAMA_FREE_VRAM": "0"}):
            comfyui_client._COMFYUI_VRAM_DIRTY = True
            with patch.object(comfyui_client.urllib.request, "urlopen", side_effect=fake_free_urlopen):
                self.assertFalse(comfyui_client.free_vram())
        self.assertEqual(posted_free, [])
        comfyui_client._COMFYUI_VRAM_DIRTY = False

        # 2. previs.generate_set_previs() and tools.generate_diffusion_texture() flush ComfyUI VRAM afterwards
        with tempfile.TemporaryDirectory() as tmp:
            out_img = Path(tmp) / "previs_ref.png"
            previs_free_calls: list[bool] = []

            def fake_previs_structured(model, sys_inst, user_prompt, schema, **kwargs):
                return (
                    {
                        "cinematic_trope": "office",
                        "primary_wall_material": "plaster",
                        "ceiling_type": "drop_tile",
                        "trope_deconstruction": {
                            "architectural_style": "Night manager office",
                            "lighting_logic": "Desk lamp",
                            "focal_points": ["Desk"],
                            "characteristic_clutter": ["Ledger"],
                        },
                        "visual_prompt": "Wide shot of back office.",
                    },
                    {"input_tokens": 50, "output_tokens": 30, "total_tokens": 80, "is_cloud": False},
                )

            def fake_gen_tex_previs(prompt, output_path, width=1024, height=1024, seed=None):
                Path(output_path).write_bytes(_make_png_bytes(width, height))
                return output_path

            with patch.object(ollama_adapter, "ollama_chat_structured", side_effect=fake_previs_structured), \
                 patch.object(ollama_adapter, "unload_local_ollama_model", return_value=True), \
                 patch("comfyui_client.generate_texture", side_effect=fake_gen_tex_previs), \
                 patch("comfyui_client.free_vram", side_effect=lambda *a, **k: previs_free_calls.append(True) or True):
                previs_mod.generate_set_previs(
                    {"set_id": "back_office", "description": "Back office"},
                    output_image_path=str(out_img),
                    api_key=None,
                    provider="ollama",
                    model_name="qwen4:35b-a3b-q4_K_M",
                    image_provider="comfyui",
                )
            self.assertEqual(previs_free_calls, [True])

            # tools.generate_diffusion_texture()
            cache_dir = Path(tmp) / "tex_cache"
            cache_dir.mkdir()
            tex_events: list[str] = []

            def fake_tool_gen(prompt, output_path, width=1024, height=1024, seed=None):
                tex_events.append("gen")
                Path(output_path).write_bytes(_make_png_bytes(128, 128))
                return output_path

            def fake_tool_free(*a, **k):
                tex_events.append("free_comfy")
                return True

            with patch.object(tools_mod, "_get_texture_cache_root", return_value=str(cache_dir)), \
                 patch.object(ollama_adapter, "unload_local_ollama_model", side_effect=lambda m: tex_events.append(f"unload:{m}") or True), \
                 patch("comfyui_client.generate_texture", side_effect=fake_tool_gen), \
                 patch("comfyui_client.free_vram", side_effect=fake_tool_free):
                tlist = tools_mod.create_tools(
                    session_dir=tmp,
                    blender_path="/bin/false",
                    local_ollama_models=["qwen4:35b-a3b-q4_K_M"],
                )
                gen_tex = next(t for t in tlist if t.__name__ == "generate_diffusion_texture")
                res_tex = gen_tex("iridescent bismuth crystal lattice", "bismuth_panel", seamless=False)
            self.assertIn("textures/bismuth_panel_diffuse.png", res_tex)
            self.assertEqual(tex_events, ["unload:qwen4:35b-a3b-q4_K_M", "gen", "free_comfy"])

        # 3. tools.render_viewport() evicts Ollama + dirty ComfyUI even for EEVEE renders
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "session_scene.blend").write_bytes(b"FAKE")
            eevee_events: list[str] = []

            def fake_blender_proc(*args, **kwargs):
                eevee_events.append("blender")
                (Path(tmp) / "phase1a_check.png").write_bytes(_make_png_bytes(64, 64))
                return subprocess.CompletedProcess(args=["blender"], returncode=0, stdout="RENDER_SUCCESS", stderr="")

            with patch.object(ollama_adapter, "unload_local_ollama_model", side_effect=lambda m: eevee_events.append(f"unload:{m}") or True), \
                 patch("comfyui_client.free_vram_if_dirty", side_effect=lambda *a, **k: eevee_events.append("free_comfy_dirty") or True), \
                 patch.object(tools_mod.subprocess, "run", side_effect=fake_blender_proc):
                tlist = tools_mod.create_tools(
                    session_dir=tmp,
                    blender_path="/bin/false",
                    local_ollama_models=["qwen4:35b-a3b-q4_K_M"],
                )
                rv_fn = next(t for t in tlist if t.__name__ == "render_viewport")
                rv_out = rv_fn("", "phase1a_check.png", engine="EEVEE")
            self.assertIn("RENDER_SUCCESS", rv_out)
            self.assertEqual(eevee_events, ["free_comfy_dirty", "unload:qwen4:35b-a3b-q4_K_M", "blender"])

        # 4. verify_scene() evicts builder model before gemma4:26b and evicts gemma4:26b after when distinct,
        #    and does NOT evict vision model when builder == vision.
        with tempfile.TemporaryDirectory() as tmp:
            render_png = Path(tmp) / "render.png"
            render_png.write_bytes(_make_png_bytes(128, 128))
            v_events: list[str] = []

            def fake_v_structured(*args, **kwargs):
                v_events.append(f"vlm:{args[0]}")
                return (
                    {
                        "observed_render_description": "Room ok.",
                        "checks": [{"category": "ROOM_STRUCTURE", "status": "PASS", "details": "ok"}],
                        "summary": "Phase 1a ok",
                        "passed": True,
                    },
                    {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15, "is_cloud": False},
                )

            with patch.object(ollama_adapter, "ollama_chat_structured", side_effect=fake_v_structured), \
                 patch.object(ollama_adapter, "unload_local_ollama_model", side_effect=lambda m: v_events.append(f"unload:{m}") or True), \
                 patch("comfyui_client.free_vram_if_dirty", return_value=False):
                asyncio.run(
                    verify_scene_mod.verify_scene(
                        "Office",
                        render_path=str(render_png),
                        overview_path="",
                        topdown_path="",
                        api_key=None,
                        current_phase="1a",
                        provider="ollama",
                        vision_model="gemma4:26b",
                        local_ollama_models=["qwen4:35b-a3b-q4_K_M", "gemma4:26b"],
                    )
                )
            self.assertEqual(v_events, ["unload:qwen4:35b-a3b-q4_K_M", "vlm:gemma4:26b", "unload:gemma4:26b"])

            # Same model for builder & vision -> no eviction needed
            v_events.clear()
            with patch.object(ollama_adapter, "ollama_chat_structured", side_effect=fake_v_structured), \
                 patch.object(ollama_adapter, "unload_local_ollama_model", side_effect=lambda m: v_events.append(f"unload:{m}") or True), \
                 patch("comfyui_client.free_vram_if_dirty", return_value=False):
                asyncio.run(
                    verify_scene_mod.verify_scene(
                        "Office",
                        render_path=str(render_png),
                        overview_path="",
                        topdown_path="",
                        api_key=None,
                        current_phase="1a",
                        provider="ollama",
                        vision_model="qwen4:35b-a3b-q4_K_M",
                        local_ollama_models=["qwen4:35b-a3b-q4_K_M"],
                    )
                )
            self.assertEqual(v_events, ["vlm:qwen4:35b-a3b-q4_K_M"])

    def test_phantom_tool_nudge_turn1_phase_advance_and_fluorescent_sig(self) -> None:
        from system_prompt import COMPACT_SYSTEM_PROMPT

        # 1. COMPACT_SYSTEM_PROMPT includes add_fluorescent_fixture signature & stays < 10k chars
        self.assertLess(len(COMPACT_SYSTEM_PROMPT), 10_000)
        self.assertIn("add_fluorescent_fixture(", COMPACT_SYSTEM_PROMPT)

        # 2. ollama_chat_with_tools nudges once on phantom 0-tool-call completions
        executed: list[str] = []

        def sample_tool(val: str = "ok") -> str:
            executed.append(val)
            return f"ran:{val}"

        # 2a: "[PHASE_COMPLETE: 1a]" with 0 tool calls -> nudged once, stale text stripped, tool called
        seq_idx = {"n": 0}

        def fake_phantom_phase(model, messages, **kwargs):
            seq_idx["n"] += 1
            if seq_idx["n"] == 1:
                return {
                    "text": "Looks good.\n[PHASE_COMPLETE: 1a]",
                    "thinking": "",
                    "tool_calls": [],
                    "input_tokens": 10,
                    "output_tokens": 5,
                    "thoughts_tokens": 0,
                    "cached_tokens": 0,
                    "total_tokens": 15,
                    "done_reason": "stop",
                    "model": model,
                    "is_cloud": False,
                }
            if seq_idx["n"] == 2:
                return {
                    "text": "",
                    "thinking": "",
                    "tool_calls": [
                        {
                            "id": "tc_after_nudge",
                            "type": "function",
                            "function": {"name": "sample_tool", "arguments": {"val": "after_nudge"}},
                        }
                    ],
                    "input_tokens": 10,
                    "output_tokens": 5,
                    "thoughts_tokens": 0,
                    "cached_tokens": 0,
                    "total_tokens": 15,
                    "done_reason": "stop",
                    "model": model,
                    "is_cloud": False,
                }
            return {
                "text": "Verified.\n[PHASE_COMPLETE: 1a]",
                "thinking": "",
                "tool_calls": [],
                "input_tokens": 10,
                "output_tokens": 5,
                "thoughts_tokens": 0,
                "cached_tokens": 0,
                "total_tokens": 15,
                "done_reason": "stop",
                "model": model,
                "is_cloud": False,
            }

        with patch.object(ollama_client, "ollama_chat", side_effect=fake_phantom_phase):
            out = ollama_client.ollama_chat_with_tools(
                "qwen4:35b-a3b-q4_K_M",
                [{"role": "user", "content": "Fix scene"}],
                [sample_tool],
                no_tool_call_nudge="Invoke tools now.",
            )
        self.assertEqual(executed, ["after_nudge"])
        self.assertNotIn("Looks good.", out["text"])
        self.assertIn("Verified.", out["text"])

        # 2b: Prose-narrated "I will execute the patch..." with 0 tool calls also triggers nudge
        self.assertTrue(ollama_client._looks_like_phantom_tool_turn("I will execute the patch to fix it."))
        # Plain completion without phantom marker/narration does NOT trigger nudge
        self.assertFalse(ollama_client._looks_like_phantom_tool_turn("Phase 1b complete on cloud."))

        plain_calls = {"n": 0}

        def fake_plain_reply(model, messages, **kwargs):
            plain_calls["n"] += 1
            return {
                "text": "Phase 1b complete on cloud.",
                "thinking": "",
                "tool_calls": [],
                "input_tokens": 10,
                "output_tokens": 5,
                "thoughts_tokens": 0,
                "cached_tokens": 0,
                "total_tokens": 15,
                "done_reason": "stop",
                "model": model,
                "is_cloud": False,
            }

        with patch.object(ollama_client, "ollama_chat", side_effect=fake_plain_reply):
            plain_out = ollama_client.ollama_chat_with_tools(
                "qwen4:35b-a3b-q4_K_M",
                [{"role": "user", "content": "Status"}],
                [sample_tool],
                no_tool_call_nudge="Invoke tools now.",
            )
        self.assertEqual(plain_calls["n"], 1)
        self.assertEqual(plain_out["text"], "Phase 1b complete on cloud.")

        # 3. main.py initial Turn 1 & deferred Turn 1 advance current_phase_id when verification genuinely passes
        import inspect

        loop_src = inspect.getsource(overlord_main.interactive_loop)
        self.assertGreaterEqual(loop_src.count("current_phase_id = marker or verify_phase"), 2)
        self.assertGreaterEqual(loop_src.count("current_phase_id = resolved_marker or verify_phase"), 2)

    def test_inventory_primary_surface_ranking_prompt_sigs_and_eevee_flags(self) -> None:
        from system_prompt import COMPACT_SYSTEM_PROMPT
        import types
        import io
        import contextlib

        # 1. COMPACT_SYSTEM_PROMPT has add_cable & add_motivated_zone_fill signatures and stays < 10k chars
        self.assertLess(len(COMPACT_SYSTEM_PROMPT), 10_000)
        self.assertIn("add_cable(", COMPACT_SYSTEM_PROMPT)
        self.assertIn("add_motivated_zone_fill(", COMPACT_SYSTEM_PROMPT)

        # 2. render_viewport.py disables raytracing/volumetrics unconditionally in the EEVEE branch
        rv_src = (Path(__file__).resolve().parent / "render_viewport.py").read_text(encoding="utf-8")
        self.assertIn("scene.eevee.use_raytracing = False", rv_src)
        self.assertIn("scene.eevee.use_volumetric_lighting = False", rv_src)
        self.assertNotIn("is_blockout_eevee", rv_src)

        # 3. extract_object_inventory's validate_scene_lighting picks 'Floor' (6x5.2m) over
        #    alphabetically-earlier 'Cable_Floor_1' (1.2x0.016m), emitting zero false out-of-bounds warnings
        captured_scripts: list[str] = []

        def fake_subprocess_run(cmd, *args, **kwargs):
            # cmd = [blender_path, "-b", blend_path, "-P", temp_script_path]
            script_file = cmd[cmd.index("-P") + 1]
            captured_scripts.append(Path(script_file).read_text(encoding="utf-8"))
            return types.SimpleNamespace(returncode=0, stdout="OBJECTS_START\nOBJECTS_END\n", stderr="")

        with tempfile.TemporaryDirectory() as tmp:
            blend_p = Path(tmp) / "scene.blend"
            blend_p.write_bytes(b"BLENDER")
            with patch.object(overlord_main.subprocess, "run", side_effect=fake_subprocess_run):
                overlord_main.extract_object_inventory(str(blend_p), "/bin/false")

        self.assertEqual(len(captured_scripts), 1)
        script_src = captured_scripts[0]
        # Extract from _surf_xy_area through validate_scene_lighting() call
        lighting_block = script_src.split("def _surf_xy_area(obj):", 1)[1].split("print('LIGHTING_VALIDATION_END')", 1)[0]
        lighting_code = "def _surf_xy_area(obj):" + lighting_block + "print('LIGHTING_VALIDATION_END')\nvalidate_scene_lighting()\n"

        class _Vec:
            def __init__(self, xyz):
                self.x, self.y, self.z = float(xyz[0]), float(xyz[1]), float(xyz[2])

        class _Mat:
            def __init__(self, offset=(0.0, 0.0, 0.0)):
                self.offset = offset

            def __matmul__(self, v):
                return _Vec((v.x + self.offset[0], v.y + self.offset[1], v.z + self.offset[2]))

            def to_translation(self):
                return _Vec(self.offset)

        def _box_verts(x0, x1, y0, y1, z0, z1):
            return [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]

        col_shell = types.SimpleNamespace(name="01_Shell")
        col_arch = types.SimpleNamespace(name="02_Architecture")
        col_light = types.SimpleNamespace(name="03_Lighting")

        # Put Cable_Floor_1 BEFORE Floor and Beam_Ceiling BEFORE Ceiling to reproduce alphabetical bug
        fake_objects = [
            types.SimpleNamespace(
                name="Cable_Floor_1",
                type="MESH",
                users_collection=[col_arch],
                bound_box=_box_verts(1.492, 1.508, -1.2, 0.0, 0.0, 0.016),
                matrix_world=_Mat(),
            ),
            types.SimpleNamespace(
                name="Beam_Ceiling",
                type="MESH",
                users_collection=[col_arch],
                bound_box=_box_verts(-0.1, 0.1, -0.1, 0.1, 1.8, 2.0),
                matrix_world=_Mat(),
            ),
            types.SimpleNamespace(
                name="Floor",
                type="MESH",
                users_collection=[col_shell],
                bound_box=_box_verts(-3.0, 3.0, -2.6, 2.6, -0.2, 0.0),
                matrix_world=_Mat(),
            ),
            types.SimpleNamespace(
                name="Ceiling",
                type="MESH",
                users_collection=[col_shell],
                bound_box=_box_verts(-3.0, 3.0, -2.6, 2.6, 3.0, 3.2),
                matrix_world=_Mat(),
            ),
            types.SimpleNamespace(
                name="Switchboard_Light",
                type="LIGHT",
                data=types.SimpleNamespace(type="SPOT"),
                users_collection=[col_light],
                matrix_world=_Mat((2.2, 0.5, 2.2)),
            ),
            types.SimpleNamespace(
                name="TeaCart_Fill",
                type="LIGHT",
                data=types.SimpleNamespace(type="POINT"),
                users_collection=[col_light],
                matrix_world=_Mat((-1.8, 0.0, 1.8)),
            ),
        ]

        fake_bpy = types.SimpleNamespace(data=types.SimpleNamespace(objects=fake_objects, filepath=""))
        fake_mathutils = types.SimpleNamespace(Vector=_Vec)
        ns = {"bpy": fake_bpy, "mathutils": fake_mathutils, "os": os, "json": json}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            exec(lighting_code, ns)
        out = buf.getvalue()
        self.assertNotIn("LIGHTING_VALIDATION_WARNING", out)
        self.assertNotIn("FLOOR_DATUM_WARNING", out)

    def test_session_state_checkpoint_and_resume_logic(self) -> None:
        import inspect

        # 1. save_session_state / load_session_state round-trip, missing file, and invalid phase
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(overlord_main.load_session_state(tmp), {})

            overlord_main.save_session_state(tmp, "3b")
            loaded = overlord_main.load_session_state(tmp)
            self.assertEqual(loaded.get("completed_phase_id"), "3b")

            # Corrupt JSON -> safe empty dict
            state_path = Path(tmp) / overlord_main.SESSION_STATE_FILENAME
            state_path.write_text("{not_valid_json", encoding="utf-8")
            self.assertEqual(overlord_main.load_session_state(tmp), {})

            # Unknown phase ID -> normalized to None
            state_path.write_text(json.dumps({"completed_phase_id": "phase_bogus"}), encoding="utf-8")
            self.assertIsNone(overlord_main.load_session_state(tmp).get("completed_phase_id"))

        # 2. interactive_loop restores current_phase_id = resumed_phase_id, skips Turn 1,
        #    injects RESUMED SESSION CONTEXT, and removes session_state.json on --clean-session
        loop_src = inspect.getsource(overlord_main.interactive_loop)
        self.assertIn("resumed_phase_id = cand_phase", loop_src)
        self.assertIn("elif resumed_phase_id:", loop_src)
        self.assertIn("=== RESUMED SESSION CONTEXT ===", loop_src)
        self.assertIn("SESSION_STATE_FILENAME", loop_src)
        self.assertGreaterEqual(loop_src.count("save_session_state(session_dir, current_phase_id)"), 5)

    def test_three_layer_audit_geometry_entity_kind_and_llm_classifier(self) -> None:
        import types
        import io
        import contextlib

        # --- Layers 1 & 2 inside extract_object_inventory script ---
        captured_scripts: list[str] = []

        def fake_subproc(cmd, *args, **kwargs):
            captured_scripts.append(Path(cmd[cmd.index("-P") + 1]).read_text(encoding="utf-8"))
            return types.SimpleNamespace(returncode=0, stdout="OBJECTS_START\nOBJECTS_END\n", stderr="")

        with tempfile.TemporaryDirectory() as tmp:
            bp = Path(tmp) / "s.blend"
            bp.write_bytes(b"BLENDER")
            with patch.object(overlord_main.subprocess, "run", side_effect=fake_subproc):
                overlord_main.extract_object_inventory(str(bp), "/bin/false")

        script_src = captured_scripts[0]
        # Extract validation helpers & calls (avoiding bpy.data.filepath etc. dependencies cleanly)
        audit_code = script_src.split("print('OBJECTS_END')\n", 1)[1].split("except Exception as e:\n", 1)[0]
        audit_code = audit_code.replace("try:\n    audit_candidates = []", "audit_candidates = []").replace(
            "    validate_fallback_proxies()\n", "validate_fallback_proxies()\n"
        )
        # Re-build clean module execution starting from validate_scene_lighting through validate_floating_props
        body_part = script_src.split("def _surf_xy_area(obj):", 1)[1].split("def report_light_proximity_payload():", 1)[0]
        exec_code = (
            "def _surf_xy_area(obj):"
            + body_part
            + "\naudit_candidates = []\nbounds = validate_scene_lighting()\n"
            + "validate_scene_doors(bounds[4], room_bounds=bounds, audit_candidates=audit_candidates)\n"
            + "validate_floating_props(bounds[4], room_bounds=bounds, audit_candidates=audit_candidates)\n"
        )

        class _Vec:
            def __init__(self, xyz):
                self.x, self.y, self.z = float(xyz[0]), float(xyz[1]), float(xyz[2])

        class _Mat:
            def __init__(self, offset=(0.0, 0.0, 0.0)):
                self.offset = offset

            def __matmul__(self, v):
                return _Vec((v.x + self.offset[0], v.y + self.offset[1], v.z + self.offset[2]))

            def to_translation(self):
                return _Vec(self.offset)

        def _box_v(x0, x1, y0, y1, z0, z1):
            return [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]

        def _obj(name, otype, colls, bounds, ek=None, parent=None):
            o = types.SimpleNamespace(
                name=name,
                type=otype,
                users_collection=colls,
                bound_box=_box_v(*bounds),
                matrix_world=_Mat(),
                parent=parent,
                children_recursive=[],
                _props={} if ek is None else {"entity_kind": ek},
            )
            o.get = lambda k, default=None, _o=o: _o._props.get(k, default)
            return o

        c_shell = types.SimpleNamespace(name="01_Shell")
        c_arch = types.SimpleNamespace(name="02_Architecture")
        c_furn = types.SimpleNamespace(name="04_Furniture")

        # Room: [-1.1..1.1] x [-1.0..1.0], Z=[0..2.5] (elevator proportions, ZERO elevator keywords!)
        objs = [
            _obj("Floor", "MESH", [c_shell], (-1.1, 1.1, -1.0, 1.0, -0.1, 0.0)),
            _obj("Ceiling", "MESH", [c_shell], (-1.1, 1.1, -1.0, 1.0, 2.5, 2.6)),
            # Grounded sliding door leaf at south edge
            _obj("Cabin_Door_L", "MESH", [c_arch], (-0.6, 0.0, -1.0, -0.96, 0.0, 2.12)),
            # Layer 1 door-hardware attached to Cabin_Door_L (NO keywords needed; touch within 0.15m)
            _obj("Cabin_Door_Pull_0", "MESH", [c_arch], (-0.15, -0.10, -1.05, -0.98, 0.90, 1.15)),
            _obj("Cabin_Door_Panel_0", "MESH", [c_arch], (-0.50, -0.10, -1.03, -0.99, 0.77, 1.33)),
            _obj("Door_Track_Rail", "MESH", [c_arch], (-0.65, 0.65, -0.98, -0.93, 2.06, 2.10)),
            # Layer 1 wall-flush & ceiling-flush elevator fixtures (novel names, no keywords)
            _obj("Emergency_Intercom", "MESH", [c_furn], (-1.10, -1.04, 0.1, 0.3, 1.07, 1.25)),
            _obj("Inspection_Placard", "MESH", [c_furn], (1.05, 1.10, -0.2, 0.2, 1.01, 1.30)),
            _obj("Coat_Hook_Mount", "MESH", [c_furn], (0.2, 0.35, 0.96, 1.00, 0.98, 1.08)),
            _obj("Cove_Jamb_Soffit_L", "MESH", [c_arch], (-0.5, -0.2, -0.98, -0.88, 2.43, 2.50)),
            # Layer 2 entity_kind exemption (even in middle of room + door in name!)
            _obj("Midroom_Chandelier_Fixture", "MESH", [c_furn], (-0.1, 0.1, -0.1, 0.1, 1.8, 2.0), ek="ceiling_mounted"),
            _obj("Floating_Door_Escutcheon", "MESH", [c_arch], (-0.1, 0.1, -0.1, 0.1, 1.1, 1.2), ek="wall_mounted"),
            # True positives that MUST still fail!
            _obj("Genuine_Floating_Mug", "MESH", [c_furn], (-0.1, 0.0, -0.1, 0.0, 0.85, 0.97)),
            _obj("Genuine_Floating_Door_Leaf", "MESH", [c_arch], (-0.2, 0.2, 0.2, 0.25, 0.80, 2.00)),
        ]

        fake_bpy = types.SimpleNamespace(data=types.SimpleNamespace(objects=objs, filepath=""))
        fake_mathutils = types.SimpleNamespace(Vector=_Vec)
        ns = {"bpy": fake_bpy, "mathutils": fake_mathutils, "os": os, "json": json}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            exec(exec_code, ns)

        out = buf.getvalue()
        flagged_names = [c["name"] for c in ns["audit_candidates"]]
        self.assertEqual(sorted(flagged_names), ["Genuine_Floating_Door_Leaf", "Genuine_Floating_Mug"])
        self.assertIn("entity_kind", out)

        # --- Layer 3: classify_ambiguous_audit_warnings() ---
        with tempfile.TemporaryDirectory() as tmp:
            # 1) 0 candidates -> 0 LLM calls
            with patch.object(ollama_adapter, "ollama_chat_structured") as mock_cls:
                unchanged = asyncio.run(
                    verify_scene_mod.classify_ambiguous_audit_warnings(
                        ["LIGHTING_VALIDATION_WARNING: x"],
                        [],
                        session_dir=tmp,
                        provider="ollama",
                    )
                )
            mock_cls.assert_not_called()
            self.assertEqual(unchanged, ["LIGHTING_VALIDATION_WARNING: x"])

            # 2) Ambiguous fixture vs real prop -> exempts fixture, keeps mug, and caches for turn 2
            w_fix = "FLOATING_PROP_WARNING: Prop 'Mystery_Brass_Sconce' is floating"
            w_mug = "FLOATING_PROP_WARNING: Prop 'Genuine_Floating_Mug' is floating"
            w_door = "DOOR_ELEVATION_WARNING: Door assembly 'Ornate_Transom_Door_Bar' is floating"
            cands = [
                {"code": "FLOATING_PROP_WARNING", "name": "Mystery_Brass_Sconce", "z_min": 1.6, "warning": w_fix},
                {"code": "FLOATING_PROP_WARNING", "name": "Genuine_Floating_Mug", "z_min": 0.9, "warning": w_mug},
                {"code": "DOOR_ELEVATION_WARNING", "name": "Ornate_Transom_Door_Bar", "z_min": 1.9, "warning": w_door},
            ]
            cls_calls = {"n": 0}

            def fake_cls_structured(*args, **kwargs):
                cls_calls["n"] += 1
                return (
                    {
                        "classifications": [
                            {"name": "Mystery_Brass_Sconce", "category": "wall_or_ceiling_fixture", "reason": "sconce"},
                            {"name": "Genuine_Floating_Mug", "category": "floor_or_surface_prop", "reason": "mug"},
                            {"name": "Ornate_Transom_Door_Bar", "category": "door_hardware", "reason": "bar"},
                        ]
                    },
                    {"input_tokens": 20, "output_tokens": 10, "total_tokens": 30, "is_cloud": False},
                )

            with patch.object(ollama_adapter, "ollama_chat_structured", side_effect=fake_cls_structured):
                filtered = asyncio.run(
                    verify_scene_mod.classify_ambiguous_audit_warnings(
                        [w_fix, w_mug, w_door],
                        cands,
                        session_dir=tmp,
                        provider="ollama",
                        model_name="qwen4:35b-a3b-q4_K_M",
                    )
                )
            self.assertEqual(cls_calls["n"], 1)
            self.assertEqual(filtered, [w_mug])

            # Second call with same candidates hits cache -> 0 extra LLM calls
            with patch.object(ollama_adapter, "ollama_chat_structured", side_effect=fake_cls_structured):
                filtered_cached = asyncio.run(
                    verify_scene_mod.classify_ambiguous_audit_warnings(
                        [w_fix, w_mug, w_door],
                        cands,
                        session_dir=tmp,
                        provider="ollama",
                        model_name="qwen4:35b-a3b-q4_K_M",
                    )
                )
            self.assertEqual(cls_calls["n"], 1)
            self.assertEqual(filtered_cached, [w_mug])

            # 3) OVERLORD_AUDIT_CLASSIFIER=0 disables classifier cleanly
            with patch.dict(os.environ, {"OVERLORD_AUDIT_CLASSIFIER": "0"}):
                no_cls = asyncio.run(
                    verify_scene_mod.classify_ambiguous_audit_warnings(
                        [w_fix, w_mug],
                        cands[:2],
                        session_dir=tmp,
                        provider="ollama",
                    )
                )
            self.assertEqual(no_cls, [w_fix, w_mug])

    def test_audit_candidates_json_not_in_warnings_and_placeholder_write_blocked(self) -> None:
        """AUDIT_CANDIDATES_JSON populates audit_candidates_out cleanly without leaking into warnings,
        and compacted placeholders are rejected in write_blender_script and patch_blender_script replacement_code.
        """
        import types

        # 1) AUDIT_CANDIDATES_JSON must populate audit_candidates_out and NOT leak into warnings
        sample_cand = {
            "code": "FLOATING_PROP_WARNING",
            "warning": "FLOATING_PROP_WARNING: Prop 'Booth_Plant' floats at Z=1.35m",
            "name": "Booth_Plant",
            "collections": ["04_Furniture"],
        }
        fake_stdout = "\n".join(
            [
                "OBJECTS_START",
                "Booth_Plant",
                "OBJECTS_END",
                "LIGHTING_VALIDATION_START",
                sample_cand["warning"],
                f"AUDIT_CANDIDATES_JSON: {json.dumps([sample_cand])}",
                "LIGHTING_VALIDATION_END",
            ]
        )

        def fake_subproc(cmd, *args, **kwargs):
            return types.SimpleNamespace(returncode=0, stdout=fake_stdout, stderr="")

        with tempfile.TemporaryDirectory() as tmp:
            bp = Path(tmp) / "s.blend"
            bp.write_bytes(b"BLENDER")
            cands_out: list[dict] = []
            with patch.object(overlord_main.subprocess, "run", side_effect=fake_subproc):
                objs, warns = overlord_main.extract_object_inventory(
                    str(bp),
                    "/bin/false",
                    audit_candidates_out=cands_out,
                )

            self.assertEqual(objs, ["Booth_Plant"])
            self.assertEqual(len(cands_out), 1)
            self.assertEqual(cands_out[0]["name"], "Booth_Plant")
            self.assertEqual(warns, [sample_cand["warning"]])
            self.assertFalse(any("AUDIT_CANDIDATES_JSON" in w for w in warns))

            # 2) write_blender_script and patch_blender_script replacement_code block compacted placeholders
            tools_list = tools_mod.create_tools(tmp, "/bin/false")
            tool_map = {t.__name__: t for t in tools_list}
            write_fn = tool_map["write_blender_script"]
            patch_fn = tool_map["patch_blender_script"]
            sb_path = Path(tmp) / "scene_builder.py"

            bad_write = (
                "import bpy\n"
                "[compacted — call read_blender_script() before patching]\n"
            )
            res_write = write_fn(bad_write)
            self.assertIn("compacted conversation history placeholder", res_write)
            self.assertFalse(sb_path.exists())

            good_lines = [
                "import bpy",
                "from scene_lib import reset_scene, cube, camera, setup_collections",
                "reset_scene()",
                "cols = setup_collections()",
                "cube('Floor', (0, 0, -0.05), (4.2, 3.8, 0.1), coll=cols['01_Shell'])",
                "camera('CAM_master_wide', (0, -1.5, 1.5), (0, 0, 1.0))",
                "prop_x = 1",
            ] + [f"v_{i} = {i}" for i in range(40)]
            ok_write = write_fn("\n".join(good_lines))
            self.assertIn("Successfully wrote", ok_write)

            res_patch = patch_fn(
                "prop_x = 1",
                "prop_x = 1\n# [compacted — call read_blender_script() before patching]",
            )
            self.assertIn("replacement_code contains a compacted conversation history placeholder", res_patch)
            self.assertNotIn("compacted", sb_path.read_text(encoding="utf-8"))

    def test_verify_scene_filters_out_of_phase_categories(self) -> None:
        """PALETTE_MOOD is dropped before Phase 3 and SET_REALISM_AND_INFRASTRUCTURE is dropped before Phase 3b."""
        checks_1a = [
            {"category": "ROOM_STRUCTURE", "status": "PASS", "details": "ok"},
            {"category": "PALETTE_MOOD", "status": "FAIL", "details": "dark"},
            {"category": "SET_REALISM_AND_INFRASTRUCTURE", "status": "FAIL", "details": "no outlets"},
        ]
        f1a, p1a = verify_scene_mod.filter_checks_for_phase(checks_1a, "Phase 1a (Shell & Major Assets)", False)
        self.assertTrue(p1a)
        self.assertEqual([c["category"] for c in f1a], ["ROOM_STRUCTURE"])

        checks_3_ok = [
            {"category": "ROOM_STRUCTURE", "status": "PASS", "details": "ok"},
            {"category": "PALETTE_MOOD", "status": "WARN", "details": "ok"},
            {"category": "SET_REALISM_AND_INFRASTRUCTURE", "status": "FAIL", "details": "no outlets"},
        ]
        f3_ok, p3_ok = verify_scene_mod.filter_checks_for_phase(checks_3_ok, "Phase 3 (Fine Detailing & Lighting)", False)
        self.assertTrue(p3_ok)
        self.assertEqual([c["category"] for c in f3_ok], ["ROOM_STRUCTURE", "PALETTE_MOOD"])

        checks_3_fail = [
            {"category": "PALETTE_MOOD", "status": "FAIL", "details": "flat white"},
            {"category": "SET_REALISM_AND_INFRASTRUCTURE", "status": "FAIL", "details": "no outlets"},
        ]
        f3_fail, p3_fail = verify_scene_mod.filter_checks_for_phase(checks_3_fail, "Phase 3 (Fine Detailing & Lighting)", False)
        self.assertFalse(p3_fail)
        self.assertEqual([c["category"] for c in f3_fail], ["PALETTE_MOOD"])

        checks_3b = [
            {"category": "PALETTE_MOOD", "status": "PASS", "details": "ok"},
            {"category": "SET_REALISM_AND_INFRASTRUCTURE", "status": "FAIL", "details": "collision"},
        ]
        f3b, p3b = verify_scene_mod.filter_checks_for_phase(checks_3b, "Phase 3b (Set Realism & Environmental Stratification)", False)
        self.assertFalse(p3b)
        self.assertEqual([c["category"] for c in f3b], ["PALETTE_MOOD", "SET_REALISM_AND_INFRASTRUCTURE"])

    def test_verify_scene_retries_and_skips_on_empty_vision_json(self) -> None:
        """Empty {} responses from Ollama vision verifier retry once and mark skipped=True if still empty."""
        with tempfile.TemporaryDirectory() as tmp:
            render_p = Path(tmp) / "render.png"
            render_p.write_bytes(_make_png_bytes(128, 128))

            # 1. First call {} -> retries -> second call returns FAIL
            seq1 = iter([
                ({}, {"input_tokens": 10, "output_tokens": 0, "total_tokens": 10, "is_cloud": True}),
                (
                    {
                        "observed_render_description": "Flat lighting.",
                        "checks": [{"category": "PALETTE_MOOD", "status": "FAIL", "details": "too bright"}],
                        "summary": "Phase 3 (Fine Detailing & Lighting) failed.",
                        "passed": False,
                    },
                    {"input_tokens": 10, "output_tokens": 20, "total_tokens": 30, "is_cloud": True},
                ),
            ])
            calls1 = {"n": 0}

            def fake_chat1(*args, **kwargs):
                calls1["n"] += 1
                return next(seq1)

            with (
                patch.object(ollama_adapter, "encode_image_for_ollama", return_value="abc"),
                patch.object(ollama_adapter, "ollama_chat_structured", side_effect=fake_chat1),
            ):
                res1 = asyncio.run(
                    verify_scene_mod.verify_scene(
                        design_spec="Penthouse",
                        render_path=str(render_p),
                        overview_path="",
                        topdown_path="",
                        api_key="",
                        reference_image_path="",
                        current_phase="3",
                        provider="ollama-cloud",
                        vision_model="ollama:kimi-k3.1-pro:cloud",
                    )
                )
            self.assertEqual(calls1["n"], 2)
            self.assertFalse(res1.skipped)
            self.assertFalse(res1.passed)

            # 2. Persistent {} -> retries once then marks skipped=True (never PASSED: '')
            calls2 = {"n": 0}

            def fake_chat2(*args, **kwargs):
                calls2["n"] += 1
                return ({}, {"input_tokens": 10, "output_tokens": 0, "total_tokens": 10, "is_cloud": True})

            with (
                patch.object(ollama_adapter, "encode_image_for_ollama", return_value="abc"),
                patch.object(ollama_adapter, "ollama_chat_structured", side_effect=fake_chat2),
            ):
                res2 = asyncio.run(
                    verify_scene_mod.verify_scene(
                        design_spec="Penthouse",
                        render_path=str(render_p),
                        overview_path="",
                        topdown_path="",
                        api_key="",
                        reference_image_path="",
                        current_phase="3",
                        provider="ollama-cloud",
                        vision_model="ollama:kimi-k3.1-pro:cloud",
                    )
                )
            self.assertEqual(calls2["n"], 2)
            self.assertTrue(res2.skipped)
            self.assertIn("empty vision response", res2.summary)

    def test_catalog_lint_catches_wrapper_glb_calls_and_lists(self):
        """Missing .glb names passed to wrapper helpers or stored in lists must trigger CATALOG_MISSING_ASSET_ERROR."""
        from catalog_lint import CatalogLinter
        from tools import create_tools

        linter = CatalogLinter()

        bad_wrapper_code = (
            '"""Uses helper to place table setting items."""\n'
            "def safe_import(filename, name, location=(0, 0, 0)):\n"
            "    return import_glb_asset(filename, name, location=location)\n"
            "safe_import('plate.glb', 'DinnerPlate')\n"
            "ITEMS = ['champagne_flute.glb']\n"
        )
        errors, _warnings = linter.lint_source(bad_wrapper_code)
        missing_errs = [e for e in errors if e.get("type") == "CATALOG_MISSING_ASSET_ERROR"]
        missing_assets = {e.get("asset_name") for e in missing_errs}
        self.assertIn("plate.glb", missing_assets)
        self.assertIn("champagne_flute.glb", missing_assets)
        plate_err = next(e for e in missing_errs if e.get("asset_name") == "plate.glb")
        self.assertIn("plate.glb", plate_err["message"])
        self.assertTrue(
            "large_plate.glb" in plate_err["message"] or "small_plate.glb" in plate_err["message"],
            f"Expected close plate suggestions in error: {plate_err['message']}",
        )

        # Safe mentions/guards must NOT trigger false positives.
        safe_code = (
            '"""Docstring mention of plate.glb should be ignored."""\n'
            "import os\n"
            "def build_table(asset_name):\n"
            "    if asset_name.endswith('.glb'):\n"
            "        print('checking missing plate.glb')\n"
            "    if os.path.exists('plate.glb'):\n"
            "        import_glb_asset('plate.glb', 'DinnerPlate')\n"
        )
        safe_errors, _ = linter.lint_source(safe_code)
        safe_missing = [e for e in safe_errors if e.get("type") == "CATALOG_MISSING_ASSET_ERROR"]
        self.assertEqual(safe_missing, [], f"Unexpected false-positive errors: {safe_missing}")

        # Verify patch_blender_script rejects wrapper-hidden missing .glb calls.
        with tempfile.TemporaryDirectory() as tmpdir:
            script_p = os.path.join(tmpdir, "scene_builder.py")
            with open(script_p, "w", encoding="utf-8") as f:
                f.write("def build_props():\n    pass\n")
            tool_list = create_tools(tmpdir, blender_path="blender")
            patch_fn = next(t for t in tool_list if getattr(t, "__name__", "") == "patch_blender_script")
            res = patch_fn(
                "def build_props():\n    pass",
                "def build_props():\n    safe_import('plate.glb', 'DinnerPlate')",
            )
            self.assertIn("Patch rejected due to catalog asset violation", res)
            self.assertIn("Missing catalog asset 'plate.glb'", res)

    def test_catalog_lint_rejects_duplicate_top_level_functions(self):
        """Duplicate top-level def names emit DUPLICATE_FUNCTION_DEF_ERROR while nested helpers do not."""
        from catalog_lint import CatalogLinter
        from tools import create_tools

        linter = CatalogLinter()

        dup_code = (
            "def build_dressing(cols, table):\n"
            "    return 1\n"
            "\n"
            "def build_dressing(cols, table):\n"
            "    return 2\n"
        )
        errors, _ = linter.lint_source(dup_code)
        dup_errs = [e for e in errors if e.get("type") == "DUPLICATE_FUNCTION_DEF_ERROR"]
        self.assertEqual(len(dup_errs), 1)
        self.assertEqual(dup_errs[0]["lineno"], 4)
        self.assertIn("build_dressing", dup_errs[0]["message"])
        self.assertIn("line 1", dup_errs[0]["message"])

        # Nested helpers sharing a name inside distinct top-level functions are allowed.
        nested_ok_code = (
            "def build_a():\n"
            "    def _grounded():\n"
            "        return 1\n"
            "    return _grounded()\n"
            "\n"
            "def build_b():\n"
            "    def _grounded():\n"
            "        return 2\n"
            "    return _grounded()\n"
        )
        nested_errors, _ = linter.lint_source(nested_ok_code)
        nested_dups = [e for e in nested_errors if e.get("type") == "DUPLICATE_FUNCTION_DEF_ERROR"]
        self.assertEqual(nested_dups, [])

        # Verify patch_blender_script rejects duplicate top-level defs.
        with tempfile.TemporaryDirectory() as tmpdir:
            script_p = os.path.join(tmpdir, "scene_builder.py")
            with open(script_p, "w", encoding="utf-8") as f:
                f.write("def build_dressing():\n    return 1\n\ndef build_other():\n    pass\n")
            tool_list = create_tools(tmpdir, blender_path="blender")
            patch_fn = next(t for t in tool_list if getattr(t, "__name__", "") == "patch_blender_script")
            res = patch_fn(
                "def build_other():\n    pass",
                "def build_dressing():\n    return 2",
            )
            self.assertIn("Patch rejected due to catalog asset violation", res)
            self.assertIn("Duplicate top-level function definition 'build_dressing'", res)

    def test_render_viewport_prelighting_worklight_and_phase1b_prompt(self):
        """Pre-lighting renders inject an ephemeral worklight only when zero active lights exist, and Phase 1b keeps recesses non-fatal."""
        import importlib.util
        import verify_scene as verify_scene_mod

        # Phase 1b VERIFICATION_PROMPT guidance keeps secondary recesses/alcoves/door leaves WARN at most.
        self.assertIn("Phase 1b (Dressing Props)", verify_scene_mod.VERIFICATION_PROMPT)
        self.assertIn("alcoves/foyer recesses/door leaves as WARN at most", verify_scene_mod.VERIFICATION_PROMPT)

        rv_path = Path(__file__).resolve().parent / "render_viewport.py"
        spec = importlib.util.spec_from_file_location("test_render_viewport_mod", str(rv_path))
        fake_bpy = MagicMock()
        with patch.dict(sys.modules, {"bpy": fake_bpy}):
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)

            # 7.5 x 6.0 x 3.2m room bounds (with +/- wall thickness and floor/ceiling slab):
            wl_spec = mod._compute_worklight_spec(-3.93, -3.18, -0.12, 3.93, 3.18, 3.32)
            self.assertLess(wl_spec["center"][2], 3.2)
            self.assertGreater(wl_spec["center"][2], 1.8)
            self.assertGreaterEqual(wl_spec["energy"], 180.0)

            # When active LIGHT already exists (Phase 3+), no temporary worklight is created.
            existing_light = MagicMock()
            existing_light.type = "LIGHT"
            existing_light.hide_render = False
            existing_light.data.energy = 120.0
            fake_bpy.data.objects = [existing_light]
            self.assertIsNone(mod._ensure_prelighting_worklight())
            fake_bpy.data.lights.new.assert_not_called()

            # When zero active lights exist (Phases 1a-2), inject ephemeral AREA light and support cleanup.
            mesh_obj = MagicMock()
            mesh_obj.type = "MESH"
            fake_bpy.data.objects = MagicMock()
            fake_bpy.data.objects.__iter__.return_value = [mesh_obj]
            created_light_obj = MagicMock()
            fake_bpy.data.objects.new.return_value = created_light_obj
            created_light_data = MagicMock()
            fake_bpy.data.lights.new.return_value = created_light_data
            with patch.object(mod, "_compute_scene_bounds", return_value=(-3.93, -3.18, -0.12, 3.93, 3.18, 3.32)):
                res_obj = mod._ensure_prelighting_worklight()
            self.assertIs(res_obj, created_light_obj)
            fake_bpy.data.lights.new.assert_called_once_with(name="TempPrelightingWorklight", type="AREA")
            fake_bpy.context.scene.collection.objects.link.assert_called_once_with(created_light_obj)
            mod._remove_prelighting_worklight(res_obj)
            fake_bpy.data.objects.remove.assert_called_once_with(created_light_obj, do_unlink=True)
            fake_bpy.data.lights.remove.assert_called_once_with(res_obj.data)

    def test_catalog_lint_catches_scene_lib_missing_imports_and_bad_signatures(self):
        """Missing scene_lib imports and invalid call signatures emit blocking lint errors with exact signatures."""
        from catalog_lint import CatalogLinter
        from tools import create_tools

        linter = CatalogLinter()

        bad_src = (
            "from scene_lib import cube, add_venetian_blinds, cylinder\n"
            "def build_trims():\n"
            "    add_framed_art('Art_N', (0, 2.9, 1.5), normal=(0, -1, 0), size=(0.9, 1.1))\n"
            "    add_venetian_blinds('Blinds_N', (0, 2.9, 2.3), normal=(0, -1, 0), width=2.4, height=1.6)\n"
            "    cylinder('Cord', (0, 0, 2.5), [0.01, 0.01, 0.5], None)\n"
        )
        errors, _ = linter.lint_source(bad_src)
        by_type = {}
        for err in errors:
            by_type.setdefault(err.get("type"), []).append(err)

        import_errs = by_type.get("SCENE_LIB_IMPORT_ERROR", [])
        self.assertEqual(len(import_errs), 1)
        self.assertIn("add_framed_art", import_errs[0]["message"])
        self.assertIn("add_framed_art(", import_errs[0]["message"])

        sig_errs = by_type.get("SCENE_LIB_SIGNATURE_ERROR", [])
        self.assertEqual(len(sig_errs), 2)
        blinds_err = next(e for e in sig_errs if e.get("primitive_name") == "add_venetian_blinds")
        self.assertIn("width", blinds_err["message"])
        self.assertIn("win_size", blinds_err["message"])
        self.assertIn("add_venetian_blinds(", blinds_err["message"])

        cyl_err = next(e for e in sig_errs if e.get("primitive_name") == "cylinder")
        self.assertIn("radius", cyl_err["message"])
        self.assertIn("cylinder(", cyl_err["message"])

        # Isolated function-level import in another function does NOT satisfy build_trims().
        sibling_import_src = (
            "from scene_lib import cube\n"
            "def build_a():\n"
            "    from scene_lib import add_framed_art\n"
            "    add_framed_art('Art_A', (0, 2.9, 1.5), normal=(0, -1, 0), size=(0.8, 0.6))\n"
            "def build_b():\n"
            "    add_framed_art('Art_B', (0, 2.9, 1.5), normal=(0, -1, 0), size=(0.8, 0.6))\n"
        )
        sib_errs, _ = linter.lint_source(sibling_import_src)
        sib_imp = [e for e in sib_errs if e.get("type") == "SCENE_LIB_IMPORT_ERROR"]
        self.assertEqual([e["lineno"] for e in sib_imp], [6])

        # Valid calls + proper imports (or snippets without `from scene_lib import ...`) pass cleanly.
        good_src = (
            "from scene_lib import add_framed_art, add_venetian_blinds, cylinder\n"
            "def build_trims():\n"
            "    add_framed_art('Art_N', (0, 2.9, 1.5), normal=(0, -1, 0), size=(0.9, 1.1))\n"
            "    add_venetian_blinds('Blinds_N', (0, 2.9, 2.3), (2.4, 1.6), normal=(0, -1, 0))\n"
            "    cylinder('Cord', (0, 0, 2.5), 0.012, 0.5)\n"
        )
        good_errs, _ = linter.lint_source(good_src)
        self.assertEqual(
            [e for e in good_errs if e.get("type") in ("SCENE_LIB_IMPORT_ERROR", "SCENE_LIB_SIGNATURE_ERROR")],
            [],
        )

        # Bare snippet with no `from scene_lib import ...` does not raise SCENE_LIB_IMPORT_ERROR.
        bare_src = "add_framed_art('Art_N', (0, 2.9, 1.5))\n"
        bare_errs, _ = linter.lint_source(bare_src)
        self.assertEqual(
            [e for e in bare_errs if e.get("type") in ("SCENE_LIB_IMPORT_ERROR", "SCENE_LIB_SIGNATURE_ERROR")],
            [],
        )

        # Verify patch_blender_script rejects missing scene_lib import / bad signature.
        with tempfile.TemporaryDirectory() as tmpdir:
            script_p = os.path.join(tmpdir, "scene_builder.py")
            with open(script_p, "w", encoding="utf-8") as f:
                f.write("from scene_lib import cube\ndef build_trims():\n    pass\n")
            tool_list = create_tools(tmpdir, blender_path="blender")
            patch_fn = next(t for t in tool_list if getattr(t, "__name__", "") == "patch_blender_script")
            res = patch_fn(
                "def build_trims():\n    pass",
                "def build_trims():\n    add_venetian_blinds('Blinds_N', (0, 2.9, 2.3), width=2.4)",
            )
            self.assertIn("Patch rejected due to catalog asset violation", res)
            self.assertIn("add_venetian_blinds(", res)

    def test_auto_correct_preserves_substantive_issues_across_fresh_render_missing(self):
        """FRESH_RENDER_MISSING or BLENDER_SCRIPT_ERROR retries keep prior substantive issues attached."""
        import verify_scene as verify_scene_mod

        vr_palette = verify_scene_mod.VerificationResult(
            passed=False,
            checks=[{"category": "PALETTE_MOOD", "status": "FAIL", "details": "Fill_StandingC out of bounds and lacks 3:1 contrast"}],
            summary="Phase 3 failed PALETTE_MOOD",
            issues_for_agent="PALETTE_MOOD: Fix Fill_StandingC and 3:1 contrast.",
        )
        last_sub = vr_palette.issues_for_agent

        vr_fresh = verify_scene_mod.VerificationResult(
            passed=False,
            checks=[{"category": "FRESH_RENDER_MISSING", "status": "FAIL", "details": "No fresh render"}],
            summary="Phase 3 failed: no fresh render produced",
            issues_for_agent="FRESH_RENDER_MISSING: Call run_blender() and render_viewport().",
        )
        last_sub = overlord_main._merge_unresolved_issues(vr_fresh, last_sub)
        self.assertEqual(last_sub, "PALETTE_MOOD: Fix Fill_StandingC and 3:1 contrast.")
        self.assertIn("FRESH_RENDER_MISSING", vr_fresh.issues_for_agent)
        self.assertIn("STILL UNRESOLVED FROM PREVIOUS VERIFICATION", vr_fresh.issues_for_agent)
        self.assertIn("Fill_StandingC", vr_fresh.issues_for_agent)

        vr_crash = verify_scene_mod.VerificationResult(
            passed=False,
            checks=[{"category": "BLENDER_SCRIPT_ERROR", "status": "FAIL", "details": "NameError"}],
            summary="Phase 3 crashed",
            issues_for_agent="BLENDER_SCRIPT_ERROR: NameError",
        )
        last_sub = overlord_main._merge_unresolved_issues(vr_crash, last_sub)
        self.assertEqual(last_sub, "PALETTE_MOOD: Fix Fill_StandingC and 3:1 contrast.")
        self.assertIn("Fill_StandingC", vr_crash.issues_for_agent)

        vr_pass = verify_scene_mod.VerificationResult(
            passed=True,
            checks=[{"category": "PALETTE_MOOD", "status": "PASS", "details": "ok"}],
            summary="Phase 3 passed",
            issues_for_agent="",
        )
        self.assertEqual(overlord_main._merge_unresolved_issues(vr_pass, last_sub), "")


if __name__ == "__main__":
    unittest.main()
