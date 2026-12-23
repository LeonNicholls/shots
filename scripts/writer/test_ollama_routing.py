"""Offline unit tests for multi-provider routing (Gemini, Local RTX 4090 Ollama, Ollama Cloud) in scripts/writer.

Run: ./scripts/writer/.venv/bin/python -m unittest scripts/writer/test_ollama_routing.py
"""

from __future__ import annotations

import asyncio
import email.message
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest import mock

WRITER_DIR = os.path.dirname(os.path.abspath(__file__))
IDEATION_DIR = os.path.join(WRITER_DIR, "ideation")
for p in (WRITER_DIR, IDEATION_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

from google.antigravity.types import BudgetConfig, StopReason, ThinkingLevel

import agent_config
import main as writer_main
import ollama_client
import sim_optimize
import tools as writer_tools
from schemas import CausalAudit, ContinuityAudit, FormatAudit, LogicAudit, StoryOutline

FIXTURE_OUTLINE = os.path.join(WRITER_DIR, "fixtures", "second_bell_outline.json")


class _FakeHttpResponse:
    def __init__(self, body: bytes | list[bytes], status: int = 200):
        self._raw = b"".join(body) if isinstance(body, list) else body
        self._lines = body if isinstance(body, list) else body.splitlines(keepends=True)
        self.status = status

    def read(self) -> bytes:
        return self._raw

    def __iter__(self):
        return iter(self._lines)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _ndjson_bytes(*chunks: dict) -> list[bytes]:
    return [(json.dumps(c) + "\n").encode("utf-8") for c in chunks]


class TestOllamaRoutingAndClient(unittest.TestCase):
    def setUp(self) -> None:
        ollama_client._NO_THINK_MODELS.clear()
        ollama_client._LEVEL_THINK_MODELS.clear()
        ollama_client._NO_SCHEMA_FORMAT_MODELS.clear()
        ollama_client._EMBED_FALLBACK_WARNED = False
        import llm as ideation_llm

        ideation_llm.reset_runtime_models()

    def tearDown(self) -> None:
        ollama_client._NO_THINK_MODELS.clear()
        ollama_client._LEVEL_THINK_MODELS.clear()
        ollama_client._NO_SCHEMA_FORMAT_MODELS.clear()
        import llm as ideation_llm

        ideation_llm.reset_runtime_models()

    def test_parse_model_spec_and_endpoint_resolution(self):
        self.assertEqual(ollama_client.parse_model_spec("ollama:qwen4:35b-a3b-q4_K_M"), ("ollama", "qwen4:35b-a3b-q4_K_M", False))
        self.assertEqual(ollama_client.parse_model_spec("ollama:gemma4:26b"), ("ollama", "gemma4:26b", False))
        self.assertEqual(
            ollama_client.parse_model_spec("ollama:kimi-k3.1-pro:cloud"),
            ("ollama", "kimi-k3.1-pro:cloud", True),
        )
        self.assertEqual(
            ollama_client.parse_model_spec("ollama-cloud:mistral-large-4"),
            ("ollama", "mistral-large-4:cloud", True),
        )
        self.assertEqual(
            ollama_client.parse_model_spec("gemini:gemini-4-neon"),
            ("gemini", "gemini-4-neon", False),
        )

        # Direct https://ollama.com when OLLAMA_API_KEY is set (suffix stripped)
        with mock.patch.dict(os.environ, {"OLLAMA_API_KEY": "secret-key"}, clear=False):
            ep_direct = ollama_client.resolve_ollama_endpoint("kimi-k3.1-pro:cloud")
            self.assertTrue(ep_direct["is_cloud"])
            self.assertTrue(ep_direct["is_direct_cloud"])
            self.assertEqual(ep_direct["base_url"], "https://ollama.com")
            self.assertEqual(ep_direct["wire_model"], "kimi-k3.1-pro")
            self.assertEqual(ep_direct["headers"]["Authorization"], "Bearer secret-key")

            # Local model stays local even when OLLAMA_API_KEY is set
            ep_local = ollama_client.resolve_ollama_endpoint("qwen4:35b-a3b-q4_K_M")
            self.assertFalse(ep_local["is_cloud"])
            self.assertFalse(ep_local["is_direct_cloud"])
            self.assertEqual(ep_local["base_url"], "http://127.0.0.1:11434")
            self.assertEqual(ep_local["wire_model"], "qwen4:35b-a3b-q4_K_M")

        # Fallback via local signed-in daemon when OLLAMA_API_KEY is empty (keeps :cloud)
        with mock.patch.dict(os.environ, {"OLLAMA_API_KEY": ""}, clear=False):
            ep_daemon = ollama_client.resolve_ollama_endpoint("mistral-large-4:cloud")
            self.assertTrue(ep_daemon["is_cloud"])
            self.assertFalse(ep_daemon["is_direct_cloud"])
            self.assertEqual(ep_daemon["base_url"], "http://127.0.0.1:11434")
            self.assertEqual(ep_daemon["wire_model"], "mistral-large-4:cloud")

    def test_resolve_writer_model_target_tiers(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            t_local = ollama_client.resolve_writer_model_target("thinking", provider="ollama")
            w_local = ollama_client.resolve_writer_model_target("workhorse", provider="ollama")
            self.assertEqual((t_local["provider"], t_local["model"], t_local["is_cloud"]), ("ollama", "muse-glimmer-1.5", False))
            self.assertEqual((w_local["provider"], w_local["model"], w_local["is_cloud"]), ("ollama", "qwen4:35b-a3b-q4_K_M", False))

            t_cloud = ollama_client.resolve_writer_model_target("thinking", provider="ollama-cloud")
            w_cloud = ollama_client.resolve_writer_model_target("workhorse", provider="ollama-cloud")
            f_cloud = ollama_client.resolve_writer_model_target("fast", provider="ollama-cloud")
            e_cloud = ollama_client.resolve_writer_model_target("embedding", provider="ollama-cloud")
            self.assertEqual(t_cloud, {"provider": "ollama", "model": "kimi-k3.1-pro:cloud", "is_cloud": True})
            self.assertEqual(w_cloud, {"provider": "ollama", "model": "mistral-large-4:cloud", "is_cloud": True})
            self.assertEqual(f_cloud, {"provider": "ollama", "model": "deepseek-v4.1-flash:cloud", "is_cloud": True})
            # Embeddings stay local even when provider=ollama-cloud
            self.assertEqual(e_cloud, {"provider": "ollama", "model": "embeddinggemma-2", "is_cloud": False})

    def test_ollama_chat_num_ctx_and_http_400_think_and_format_fallbacks(self):
        seen_payloads: list[dict] = []

        def fake_urlopen(req, timeout=None):
            payload = json.loads(req.data.decode("utf-8"))
            seen_payloads.append(payload)
            if payload.get("think") is False:
                hdrs = email.message.Message()
                raise urllib.error.HTTPError(
                    req.full_url,
                    400,
                    "Bad Request",
                    hdrs,
                    io.BytesIO(b'{"error":"model does not support think parameter"}'),
                )
            if isinstance(payload.get("format"), dict):
                hdrs = email.message.Message()
                raise urllib.error.HTTPError(
                    req.full_url,
                    400,
                    "Bad Request",
                    hdrs,
                    io.BytesIO(b'{"error":"invalid format schema object"}'),
                )
            # Return 1-element array wrapping a valid LogicAudit object
            return _FakeHttpResponse(
                _ndjson_bytes(
                    {
                        "message": {
                            "content": json.dumps(
                                [
                                    {
                                        "fair_play": {"category": "fair_play", "status": "PASS", "details": "Planted early."},
                                        "plausibility": {"category": "plausibility", "status": "PASS", "details": "Physically sound."},
                                        "passed": True,
                                        "summary": "All logic intact.",
                                    }
                                ]
                            )
                        },
                        "prompt_eval_count": 320,
                        "eval_count": 48,
                        "done": True,
                        "done_reason": "stop",
                    }
                )
            )

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen), mock.patch.dict(
            os.environ, {"OLLAMA_CONTEXT_LENGTH": "32768"}
        ):
            parsed, usage = ollama_client.ollama_chat_structured(
                "custom-local:8b",
                "Audit logic.",
                "Audit draft.",
                LogicAudit,
                think=False,
            )

        self.assertIsInstance(parsed, LogicAudit)
        self.assertTrue(parsed.passed)
        self.assertEqual(usage["input_tokens"], 320)
        self.assertEqual(usage["output_tokens"], 48)
        self.assertEqual(seen_payloads[0]["options"]["num_ctx"], 32768)
        self.assertEqual(seen_payloads[-1].get("format"), "json")
        self.assertNotIn("think", seen_payloads[-1])
        self.assertIn("custom-local:8b", ollama_client._NO_THINK_MODELS)
        self.assertIn("custom-local:8b", ollama_client._NO_SCHEMA_FORMAT_MODELS)

    def test_ollama_chat_structured_retries_pydantic_error_without_repeat_penalty(self):
        seen_payloads: list[dict] = []

        def fake_urlopen(req, timeout=None):
            payload = json.loads(req.data.decode("utf-8"))
            seen_payloads.append(payload)
            if len(seen_payloads) == 1:
                bad = {
                    "fair_play": {"category": "fair_play", "status": "FAIL", "details": "Missing clue."}
                }  # Missing plausibility, passed, and summary
                return _FakeHttpResponse(
                    _ndjson_bytes({"message": {"content": json.dumps(bad)}, "prompt_eval_count": 100, "eval_count": 20})
                )
            good = {
                "fair_play": {"category": "fair_play", "status": "FAIL", "details": "Lock timing impossible."},
                "plausibility": {"category": "plausibility", "status": "PASS", "details": "Ok."},
                "passed": False,
                "summary": "Lock timing failed.",
            }
            return _FakeHttpResponse(
                _ndjson_bytes({"message": {"content": json.dumps(good)}, "prompt_eval_count": 150, "eval_count": 40})
            )

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            parsed, usage = ollama_client.ollama_chat_structured(
                "kimi-k3.1-pro:cloud",
                "Sys",
                "Prompt",
                LogicAudit,
                think=False,
            )

        self.assertEqual(len(seen_payloads), 2)
        self.assertNotIn("repeat_penalty", seen_payloads[1].get("options", {}))
        self.assertIn("plausibility", seen_payloads[1]["messages"][-1]["content"])
        self.assertFalse(parsed.passed)
        self.assertEqual(usage["input_tokens"], 250)

    def test_ollama_agent_tools_budget_and_usage_ledger(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ledger_path = os.path.join(tmpdir, "usage_ledger.jsonl")
            tool_out_path = os.path.join(tmpdir, "written.txt")

            def save_doc(content: str) -> str:
                """Writes document text.

                Args:
                    content: Full screenplay text.
                """
                with open(tool_out_path, "w", encoding="utf-8") as f:
                    f.write(content)
                return "saved"

            call_idx = {"n": 0}

            def fake_urlopen(req, timeout=None):
                call_idx["n"] += 1
                if call_idx["n"] == 1:
                    return _FakeHttpResponse(
                        _ndjson_bytes(
                            {
                                "message": {
                                    "content": "",
                                    "tool_calls": [
                                        {"function": {"name": "save_doc", "arguments": {"content": "INT. ROOM - NIGHT"}}}
                                    ],
                                },
                                "prompt_eval_count": 1000,
                                "eval_count": 50,
                            }
                        )
                    )
                return _FakeHttpResponse(
                    _ndjson_bytes({"message": {"content": "Done writing."}, "prompt_eval_count": 1200, "eval_count": 20})
                )

            cfg = agent_config.create_agent_config(
                tools=[save_doc],
                provider="ollama-cloud",
                role="workhorse",
                model_name="mistral-large-4:cloud",
                budget_config=BudgetConfig(max_model_calls=5, max_total_tokens=100_000),
            )
            self.assertIsInstance(cfg, agent_config.OllamaAgentConfig)

            async def run():
                async with agent_config.create_agent(cfg) as agent:
                    resp = await agent.chat("Write doc.")
                    chunks = [c async for c in resp]
                    with mock.patch.dict(os.environ, {"SHOTS_USAGE_LEDGER_PATH": ledger_path}):
                        halt = agent_config.inspect_turn_outcome("Stage 2A Writer", agent, resp, cfg.budget_config)
                    return "".join(chunks), halt

            with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
                out_text, halt = asyncio.run(run())

            self.assertEqual(out_text, "Done writing.")
            self.assertIsNone(halt)
            with open(tool_out_path, encoding="utf-8") as f:
                self.assertEqual(f.read(), "INT. ROOM - NIGHT")
            with open(ledger_path, encoding="utf-8") as f:
                events = [json.loads(line) for line in f if line.strip()]
            self.assertEqual(events[0]["provider"], "ollama-cloud")
            self.assertEqual(events[0]["model"], "mistral-large-4:cloud")
            self.assertGreater(events[0]["estimated_cost"], 0.0)

            # Local RTX 4090 model logs $0.00 cost
            local_ledger = os.path.join(tmpdir, "local_ledger.jsonl")
            with mock.patch.dict(os.environ, {"SHOTS_USAGE_LEDGER_PATH": local_ledger}):
                agent_config.log_writer_usage_event(
                    "Stage 2A Writer",
                    "qwen4:35b-a3b-q4_K_M",
                    input_tokens=5000,
                    output_tokens=1000,
                    provider="ollama",
                )
            with open(local_ledger, encoding="utf-8") as f:
                local_ev = json.loads(f.read().strip())
            self.assertEqual(local_ev["provider"], "ollama")
            self.assertEqual(local_ev["estimated_cost"], 0.0)

    def test_ideation_llm_ollama_cloud_and_embedding_cache_isolation(self):
        import llm as ideation_llm
        import novelty

        ideation_llm.configure_models(provider="ollama-cloud")
        self.assertEqual(ideation_llm.thinking_model(), "kimi-k3.1-pro:cloud")
        self.assertEqual(ideation_llm.workhorse_model(), "mistral-large-4:cloud")
        self.assertEqual(ideation_llm.fast_model(), "deepseek-v4.1-flash:cloud")
        self.assertFalse(ideation_llm.requires_gemini_key(use_embeddings=True))
        self.assertFalse(ideation_llm.is_local_ollama_active())

        # EmbeddingCache keys differ cleanly between Gemini & Ollama
        ollama_key = novelty.EmbeddingCache.key("shared premise text")
        ideation_llm.reset_runtime_models()
        gemini_key = novelty.EmbeddingCache.key("shared premise text")
        self.assertNotEqual(ollama_key, gemini_key)
        self.assertEqual(
            gemini_key,
            novelty.hashlib.sha1(f"{ideation_llm.EMBEDDING_MODEL}|{ideation_llm.EMBEDDING_DIM}|shared premise text".encode()).hexdigest(),
        )

        # Unreachable local embed degrades to normalized hash vectors without error
        ideation_llm.configure_models(provider="ollama")
        self.assertTrue(ideation_llm.is_local_ollama_active())
        with mock.patch("urllib.request.urlopen", side_effect=ConnectionRefusedError("down")), mock.patch.dict(
            os.environ, {"GEMINI_API_KEY": ""}, clear=False
        ):
            vecs = ideation_llm.embed_texts(["Bench padlock tension", "Night patrol inspection"])
        self.assertEqual(len(vecs), 2)
        self.assertEqual(len(vecs[0]), 256)
        self.assertAlmostEqual(sum(x * x for x in vecs[0]), 1.0, places=5)

    def test_main_run_pipeline_and_sim_optimize_without_gemini_key(self):
        with open(FIXTURE_OUTLINE, "r", encoding="utf-8") as f:
            outline_dict = json.load(f)

        causal_dict = {
            "fair_play_clue_placement": {"category": "fair_play", "status": "PASS", "details": "Planted."},
            "physical_plausibility": {"category": "physical", "status": "PASS", "details": "Sound."},
            "alibi_contradiction_integrity": {"category": "alibi", "status": "PASS", "details": "Exclusive."},
            "character_agency_and_motivation": {"category": "agency", "status": "PASS", "details": "Grounded."},
            "passed": True,
            "summary": "Causal chain solid.",
        }
        logic_dict = {
            "fair_play": {"category": "fair_play", "status": "PASS", "details": "Planted."},
            "plausibility": {"category": "plausibility", "status": "PASS", "details": "Sound."},
            "passed": True,
            "summary": "Logic passed.",
        }
        cont_dict = {
            "prop_lifecycle": {"category": "prop", "status": "PASS", "details": "Clean."},
            "environment_consistency": {"category": "env", "status": "PASS", "details": "Consistent."},
            "zone_posture_compatibility": {"category": "zone", "status": "PASS", "details": "Valid."},
            "blocking_prose_synchrony": {"category": "blocking", "status": "PASS", "details": "Synced."},
            "passed": True,
            "summary": "Continuity passed.",
        }
        fmt_dict = {
            "word_count": {"category": "words", "status": "PASS", "details": "Within limit."},
            "z_axis_staging": {"category": "z_axis", "status": "PASS", "details": "Clean."},
            "visual_anchors": {"category": "anchors", "status": "PASS", "details": "Present."},
            "pacing_hooks": {"category": "hooks", "status": "PASS", "details": "Strong."},
            "passed": True,
            "summary": "Format passed.",
        }
        nss_body = (
            "# Part 1: Opening [part_1]\n\n"
            "EWS — Ridgeway Park Bench [CAM_EWS].\n\n"
            ">> @MILLER stands by the table.\n"
            "@MILLER\nThat padlock has two scratches.\n"
        )

        def fake_urlopen(req, timeout=None):
            payload = json.loads(req.data.decode("utf-8"))
            user_txt = "\n".join(str(m.get("content") or "") for m in payload.get("messages", []) if m.get("role") == "user")
            if payload.get("tools"):
                tool_calls = payload.get("messages", [])
                has_tool_result = any(m.get("role") == "tool" for m in tool_calls)
                if not has_tool_result:
                    return _FakeHttpResponse(
                        _ndjson_bytes(
                            {
                                "message": {
                                    "content": "",
                                    "tool_calls": [
                                        {"function": {"name": "write_screenplay", "arguments": {"nss_content": nss_body}}}
                                    ],
                                },
                                "prompt_eval_count": 200,
                                "eval_count": 100,
                            }
                        )
                    )
                return _FakeHttpResponse(
                    _ndjson_bytes({"message": {"content": "Draft saved cleanly."}, "prompt_eval_count": 250, "eval_count": 20})
                )

            fmt = payload.get("format")
            props = set((fmt or {}).get("properties", {}).keys()) if isinstance(fmt, dict) else set()
            if "setting" in props:
                out_obj = outline_dict
            elif "alibi_contradiction_integrity" in props:
                out_obj = causal_dict
            elif "fair_play" in props:
                out_obj = logic_dict
            elif "prop_lifecycle" in props:
                out_obj = cont_dict
            elif "z_axis_staging" in props:
                out_obj = fmt_dict
            else:
                out_obj = {"passed": True}
            return _FakeHttpResponse(
                _ndjson_bytes({"message": {"content": json.dumps(out_obj)}, "prompt_eval_count": 150, "eval_count": 60})
            )

        with tempfile.TemporaryDirectory() as tmpdir, mock.patch(
            "urllib.request.urlopen", side_effect=fake_urlopen
        ), mock.patch.object(
            writer_main, "load_standing_sets_summary", return_value=({}, "sets")
        ), mock.patch.object(
            writer_main, "load_archetype_manifest", return_value={}
        ), mock.patch.object(
            writer_main, "format_archetype_size_summary", return_value=""
        ), mock.patch(
            "verify_script.run_nss_linter", return_value=(True, [], "")
        ), mock.patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "", "OLLAMA_API_KEY": "cloud-key", "SHOTS_USAGE_LEDGER_PATH": os.path.join(tmpdir, "ledger.jsonl")},
            clear=False,
        ):
            res = asyncio.run(
                writer_main.run_pipeline(
                    genre_id="one_room_mystery",
                    prompt="A bench inspector discovers a swapped padlock.",
                    auto_complete=True,
                    output_override=tmpdir,
                    skip_dialogue_polish=True,
                    provider="ollama-cloud",
                    thinking_model="ollama:kimi-k3.1-pro:cloud",
                    model="ollama:mistral-large-4:cloud",
                    fast_model="ollama:deepseek-v4.1-flash:cloud",
                )
            )
            self.assertTrue(os.path.exists(res["final_script_path"]))
            self.assertTrue(res["verification_result"].passed)
            self.assertTrue(res["verification_result"].logic_audit.passed)
            self.assertTrue(res["verification_result"].continuity_audit.passed)
            self.assertTrue(res["verification_result"].format_audit.passed)
            self.assertEqual(res["models"]["thinking"], "kimi-k3.1-pro:cloud")
            self.assertEqual(res["models"]["workhorse"], "mistral-large-4:cloud")
            self.assertEqual(res["models"]["fast"], "deepseek-v4.1-flash:cloud")
            import shutil

            shutil.rmtree(res["session_dir"], ignore_errors=True)

        # SIM proposer works without GEMINI_API_KEY on ollama-cloud
        proposal_payload = {
            "problem_id": "test_p",
            "diagnostic_codes": ["W_TEST"],
            "symptom": "Test",
            "target_file": "scripts/writer/system_prompts.py",
            "search_block": "OLD",
            "replace_block": "NEW",
            "rationale": "Fix",
            "predicted_outcome": "Pass",
        }
        with mock.patch(
            "urllib.request.urlopen",
            return_value=_FakeHttpResponse(
                _ndjson_bytes({"message": {"content": json.dumps(proposal_payload)}, "prompt_eval_count": 90, "eval_count": 30})
            ),
        ), mock.patch.dict(os.environ, {"GEMINI_API_KEY": "", "OLLAMA_API_KEY": "cloud-key"}, clear=False):
            prop = sim_optimize.propose_edit("Propose edit", provider="ollama-cloud")
            self.assertEqual(prop.problem_id, "test_p")

    def test_ollama_agent_think_default_false_and_length_recovery(self):
        cfg_arch = agent_config.create_agent_config(
            provider="ollama",
            role="thinking",
            thinking_level=ThinkingLevel.HIGH,
            response_schema=StoryOutline,
            model_name="qwen4:35b-a3b-q4_K_M",
        )
        cfg_writer = agent_config.create_agent_config(
            provider="ollama",
            role="workhorse",
            thinking_level=ThinkingLevel.MEDIUM,
            model_name="inkling-2-mini",
        )
        agent_arch = agent_config.create_agent(cfg_arch)
        agent_writer = agent_config.create_agent(cfg_writer)

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("OLLAMA_WRITER_THINK", None)
            self.assertIs(agent_arch._resolve_think_arg(has_schema=True), False)
            self.assertIs(agent_writer._resolve_think_arg(has_schema=False), False)

        with mock.patch.dict(os.environ, {"OLLAMA_WRITER_THINK": "1"}, clear=False):
            self.assertIs(agent_arch._resolve_think_arg(has_schema=True), False)
            self.assertIs(agent_writer._resolve_think_arg(has_schema=False), True)

        # Tool loop recovers when thinking hits done_reason=length with empty text & no tool calls
        seen_thinks: list = []

        def fake_tool_urlopen(req, timeout=None):
            payload = json.loads(req.data.decode("utf-8"))
            seen_thinks.append(payload.get("think"))
            if len(seen_thinks) == 1:
                return _FakeHttpResponse(
                    _ndjson_bytes(
                        {
                            "message": {"content": "", "thinking": "long internal plan..."},
                            "prompt_eval_count": 200,
                            "eval_count": 500,
                            "done": True,
                            "done_reason": "length",
                        }
                    )
                )
            return _FakeHttpResponse(
                _ndjson_bytes(
                    {
                        "message": {"content": "Recovered after disabling think."},
                        "prompt_eval_count": 200,
                        "eval_count": 30,
                        "done": True,
                        "done_reason": "stop",
                    }
                )
            )

        with mock.patch("urllib.request.urlopen", side_effect=fake_tool_urlopen):
            res = ollama_client.ollama_chat_with_tools(
                "inkling-2-mini",
                [{"role": "user", "content": "Write draft"}],
                [],
                think=True,
            )
        self.assertEqual(seen_thinks, [True, False])
        self.assertEqual(res["text"], "Recovered after disabling think.")

    def test_main_prose_fallback_saves_draft_and_missing_draft_blocks_approval(self):
        with open(FIXTURE_OUTLINE, "r", encoding="utf-8") as f:
            outline_dict = json.load(f)

        causal_dict = {
            "fair_play_clue_placement": {"category": "fair_play", "status": "PASS", "details": "Ok."},
            "physical_plausibility": {"category": "physical", "status": "PASS", "details": "Ok."},
            "alibi_contradiction_integrity": {"category": "alibi", "status": "PASS", "details": "Ok."},
            "character_agency_and_motivation": {"category": "agency", "status": "PASS", "details": "Ok."},
            "passed": True,
            "summary": "Causal solid.",
        }
        logic_dict = {
            "fair_play": {"category": "fair_play", "status": "PASS", "details": "Ok."},
            "plausibility": {"category": "plausibility", "status": "PASS", "details": "Ok."},
            "passed": True,
            "summary": "Logic passed.",
        }
        cont_dict = {
            "prop_lifecycle": {"category": "prop", "status": "PASS", "details": "Ok."},
            "environment_consistency": {"category": "env", "status": "PASS", "details": "Ok."},
            "zone_posture_compatibility": {"category": "zone", "status": "PASS", "details": "Ok."},
            "blocking_prose_synchrony": {"category": "blocking", "status": "PASS", "details": "Ok."},
            "passed": True,
            "summary": "Continuity passed.",
        }
        fmt_dict = {
            "word_count": {"category": "words", "status": "PASS", "details": "Ok."},
            "z_axis_staging": {"category": "z_axis", "status": "PASS", "details": "Ok."},
            "visual_anchors": {"category": "anchors", "status": "PASS", "details": "Ok."},
            "pacing_hooks": {"category": "hooks", "status": "PASS", "details": "Ok."},
            "passed": True,
            "summary": "Format passed.",
        }
        prose_nss = (
            "# Part 1: Opening [part_1]\n\n"
            "EWS — Bench [CAM_EWS].\n\n"
            ">> @DANA steps onto the concrete threshold.\n"
            "@DANA\nThe bell came early.\n"
        )

        # Case 1: Writer emits raw fenced NSS prose (0 tool_calls) -> prose fallback writes draft.nss.md
        def urlopen_prose_only(req, timeout=None):
            payload = json.loads(req.data.decode("utf-8"))
            fmt = payload.get("format")
            props = set((fmt or {}).get("properties", {}).keys()) if isinstance(fmt, dict) else set()
            if payload.get("tools"):
                return _FakeHttpResponse(
                    _ndjson_bytes({"message": {"content": f"```markdown\n{prose_nss}```"}, "prompt_eval_count": 200, "eval_count": 90})
                )
            if "setting" in props:
                out_obj = outline_dict
            elif "alibi_contradiction_integrity" in props:
                out_obj = causal_dict
            elif "fair_play" in props:
                out_obj = logic_dict
            elif "prop_lifecycle" in props:
                out_obj = cont_dict
            elif "z_axis_staging" in props:
                out_obj = fmt_dict
            else:
                out_obj = {"passed": True}
            return _FakeHttpResponse(_ndjson_bytes({"message": {"content": json.dumps(out_obj)}, "prompt_eval_count": 100, "eval_count": 40}))

        import shutil

        with tempfile.TemporaryDirectory() as tmpdir, mock.patch(
            "urllib.request.urlopen", side_effect=urlopen_prose_only
        ), mock.patch.object(
            writer_main, "load_standing_sets_summary", return_value=({}, "sets")
        ), mock.patch.object(
            writer_main, "load_archetype_manifest", return_value={}
        ), mock.patch.object(
            writer_main, "format_archetype_size_summary", return_value=""
        ), mock.patch(
            "verify_script.run_nss_linter", return_value=(True, [], "")
        ), mock.patch.dict(
            os.environ, {"GEMINI_API_KEY": "", "SHOTS_USAGE_LEDGER_PATH": os.path.join(tmpdir, "ledger.jsonl")}, clear=False
        ):
            res = asyncio.run(
                writer_main.run_pipeline(
                    genre_id="one_room_mystery",
                    prompt="Prose fallback check.",
                    auto_complete=True,
                    output_override=tmpdir,
                    skip_dialogue_polish=True,
                    provider="ollama",
                )
            )
            try:
                self.assertIsNotNone(res["final_script_path"])
                self.assertTrue(os.path.exists(res["final_script_path"]))
                with open(res["final_script_path"], encoding="utf-8") as sf:
                    saved = sf.read()
                self.assertIn("Title:", saved)
                self.assertIn("The bell came early.", saved)
            finally:
                shutil.rmtree(res["session_dir"], ignore_errors=True)

        # Case 2: Writer produces empty output & no tool call -> approval blocked (final_script_path is None)
        def urlopen_empty_writer(req, timeout=None):
            payload = json.loads(req.data.decode("utf-8"))
            fmt = payload.get("format")
            props = set((fmt or {}).get("properties", {}).keys()) if isinstance(fmt, dict) else set()
            if payload.get("tools"):
                return _FakeHttpResponse(_ndjson_bytes({"message": {"content": ""}, "prompt_eval_count": 200, "eval_count": 10}))
            out_obj = outline_dict if "setting" in props else causal_dict
            return _FakeHttpResponse(_ndjson_bytes({"message": {"content": json.dumps(out_obj)}, "prompt_eval_count": 100, "eval_count": 40}))

        with tempfile.TemporaryDirectory() as tmpdir, mock.patch(
            "urllib.request.urlopen", side_effect=urlopen_empty_writer
        ), mock.patch.object(
            writer_main, "load_standing_sets_summary", return_value=({}, "sets")
        ), mock.patch.object(
            writer_main, "load_archetype_manifest", return_value={}
        ), mock.patch.object(
            writer_main, "format_archetype_size_summary", return_value=""
        ), mock.patch.dict(
            os.environ, {"GEMINI_API_KEY": "", "SHOTS_USAGE_LEDGER_PATH": os.path.join(tmpdir, "ledger.jsonl")}, clear=False
        ):
            res = asyncio.run(
                writer_main.run_pipeline(
                    genre_id="one_room_mystery",
                    prompt="Empty writer check.",
                    auto_complete=True,
                    output_override=tmpdir,
                    skip_dialogue_polish=True,
                    provider="ollama",
                )
            )
            try:
                self.assertIsNone(res["final_script_path"])
                self.assertFalse(os.path.exists(res["draft_path"]))
            finally:
                shutil.rmtree(res["session_dir"], ignore_errors=True)

    def test_nss_compiler_sanitizes_trailing_placement_prose_and_reconciles_catalog_zones(self):
        import shutil
        import nss_compiler
        import verify_script

        self.assertEqual(
            nss_compiler.canonicalize_zone_refs("held(@EVAN) — in sock", ["on_lawn_zone"]),
            "held(@EVAN)",
        )
        self.assertEqual(
            nss_compiler.canonicalize_zone_refs(
                "surface({central_garden}, center) — on bed",
                ["central_garden_zone", "parapet_zone"],
            ),
            "surface({central_garden_zone}, center)",
        )

        with open(FIXTURE_OUTLINE, "r", encoding="utf-8") as f:
            outline_dict = json.load(f)
        outline_dict["setting"]["set_id"] = "front_porch_driveway"
        outline_dict["setting"]["exists_in_catalog"] = True
        outline_dict["setting"]["zones"] = ["central_garden_zone", "parapet_arrival_zone"]
        outline_dict["setting"]["missing_set_spec"] = None
        outline_dict["props"] = [
            {
                "name": "$LOPPERS",
                "prompt": "Bypass pruning loppers with wooden handles.",
                "narrative_role": "hero",
                "initial_placement": "surface({central_garden}, center)",
            },
            {
                "name": "$CASH_FOLD",
                "prompt": "Tight fold of mixed bills.",
                "narrative_role": "hero",
                "initial_placement": "held(@GIDEON) — in sock",
            },
        ]
        outline = StoryOutline.model_validate(outline_dict)
        catalog_sets, _ = writer_main.load_standing_sets_summary()
        header = nss_compiler.compile_nss_header(outline, {"genre_id": "golden_hour_exterior"}, catalog_sets)

        self.assertIn("placement: held(@GIDEON)\n", header)
        self.assertNotIn("— in sock", header)
        self.assertNotIn("{central_garden_zone}", header)
        self.assertNotIn("{central_garden}", header)

        if shutil.which("npx"):
            # Extract first declared set tag from == SETS == for a clean body line
            sets_match = header.split("== SETS ==")[1].split("==")[0]
            first_set_tag = [ln.strip() for ln in sets_match.splitlines() if ln.strip().startswith("#")][0]
            script_text = f"{header.strip()}\n\n{first_set_tag}\n\n@DANA\nHello.\n"
            with tempfile.NamedTemporaryFile("w", suffix=".nss.md", delete=False, encoding="utf-8") as tf:
                tf.write(script_text)
                tmp_path = tf.name
            try:
                workspace_dir = os.path.abspath(os.path.join(WRITER_DIR, "..", ".."))
                _ok, diags, lint_err = verify_script.run_nss_linter(tmp_path, workspace_dir, mode="draft")
                self.assertEqual(lint_err, "")
                errors = [d for d in diags if d.severity == "error"]
                self.assertEqual(errors, [], f"Expected 0 header lint errors, got: {errors}")
            finally:
                os.unlink(tmp_path)

    def test_compact_ollama_messages_preserves_system_and_shrinks_old_drafts(self):
        old_script = "# Part 1\n" + ("@HANNAH\nLine of dialogue here.\n" * 600)
        messages = [
            {"role": "system", "content": "SYSTEM PROMPT"},
            {"role": "user", "content": "Write first draft."},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {"function": {"name": "write_screenplay", "arguments": {"nss_content": old_script}}}
                ],
            },
            {"role": "tool", "tool_name": "write_screenplay", "name": "write_screenplay", "content": "saved"},
            {"role": "user", "content": "Retry with CURRENT SCREENPLAY:\n" + ("word " * 2500)},
            {"role": "assistant", "content": "Fixing now."},
            {"role": "user", "content": "Latest user instruction."},
        ]
        compacted = ollama_client.compact_ollama_messages(messages, max_chars=8_000)
        self.assertEqual(compacted[0], {"role": "system", "content": "SYSTEM PROMPT"})
        self.assertEqual(compacted[-1], {"role": "user", "content": "Latest user instruction."})
        total_chars = sum(len(json.dumps(m)) for m in compacted)
        self.assertLessEqual(total_chars, 8_000)

    def test_write_screenplay_locks_compiled_header_and_guards_empty_body(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            canonical_header = (
                "Title: THE GRAFT\n"
                "Author: Screenwriter Agent\n"
                "Draft date: 2026-12-04\n"
                "Format: NoosphereScreenplay v0.2\n"
                "Genre: golden_hour_exterior\n"
                "Global Style: Cinematic\n\n"
                "/*== CAST ==\n@HANNAH\nage: 60s\n\n"
                "== PROPS ==\n$CANES: Bamboo canes\n  placement: surface({on_lawn_zone})\n\n"
                "== SETS ==\n#EXT_ROOFTOP\nname: rooftop\n==*/\n\n#EXT_ROOFTOP"
            )
            with open(os.path.join(tmpdir, "header.nss.snippet"), "w", encoding="utf-8") as hf:
                hf.write(canonical_header)

            session_tools = writer_tools.create_tools(tmpdir, "golden_hour_exterior")
            write_fn = {fn.__name__: fn for fn in session_tools}["write_screenplay"]

            # 1. Hijacked header + cast/props must be stripped and canonical header enforced
            hijacked_payload = (
                "Title: THE LAST LIGHT ON ELM\n"
                "Author: Cinematography Coverage Pass\n\n"
                "/*== CAST ==\n@FAKE\nage: 20s\n==*/\n\n"
                "#EXT_FAKE_YARD\n\n"
                "# Part 1: The Offer\n"
                ">> arrival | part: 1\n"
                "WS, eye_level, frontal on @HANNAH: @HANNAH holds the $CANES.\n"
            )
            res = write_fn(hijacked_payload)
            self.assertIn("Successfully wrote", res)
            draft_path = os.path.join(tmpdir, "draft.nss.md")
            with open(draft_path, "r", encoding="utf-8") as df:
                saved = df.read()
            self.assertTrue(saved.startswith("Title: THE GRAFT\n"))
            self.assertNotIn("THE LAST LIGHT ON ELM", saved)
            self.assertNotIn("@FAKE", saved)
            self.assertNotIn("#EXT_FAKE_YARD", saved)
            self.assertIn("#EXT_ROOFTOP", saved)
            self.assertIn("# Part 1: The Offer", saved)

            # 2. Body starting directly with `# Part 1: ...` keeps `#EXT_ROOFTOP` intact
            res_part = write_fn("# Part 1: Direct Body\n@HANNAH\nLook at the canes.\n")
            self.assertIn("Successfully wrote", res_part)
            with open(draft_path, "r", encoding="utf-8") as df:
                saved_part = df.read()
            self.assertIn("#EXT_ROOFTOP\n\n# Part 1: Direct Body", saved_part)

            # 3. Header-only payload with empty body returns error and leaves draft intact
            err_res = write_fn("Title: ONLY HEADER\n/*== CAST ==\n==*/\n   \n")
            self.assertIn("Error: Screenplay body is empty", err_res)
            with open(draft_path, "r", encoding="utf-8") as df:
                after_err = df.read()
            self.assertEqual(after_err, saved_part)

    def test_stage2b_coverage_prompt_includes_current_script_verbatim(self):
        stage2a_script = (
            "Title: THE GRAFT\n/*== CAST ==\n@HANNAH\n==*/\n\n#EXT_ROOFTOP\n\n"
            ">> beat_one | part: 1\n@HANNAH checks the $CANES.\n\nHANNAH\nDon't pull those up.\n"
        )
        prompt = writer_main.build_stage2b_coverage_prompt(
            '{"subject": "@HANNAH", "min_shots": 3}',
            ["Need ECU on @HANNAH"],
            stage2a_script,
            min_shots=3,
            subject="@HANNAH",
        )
        self.assertIn("CURRENT ON-DISK SCREENPLAY", prompt)
        self.assertIn(stage2a_script.strip(), prompt)
        self.assertIn("Need ECU on @HANNAH", prompt)

    def test_check_stage2b_regression_catches_shrinkage_prop_loss_and_dialogue_wipe(self):
        header = "Title: THE GRAFT\n/*== CAST ==\n@HANNAH\n==*/\n\n#EXT_ROOFTOP\n\n"
        rich_body = (
            ">> beat_1 | part: 1\n"
            + ("WS, eye_level, frontal on @HANNAH: @HANNAH steadies the $CANES beside the $WHEELBARROW and sets the $LOPPERS near the $ROSE_VARIETY.\n" * 6)
            + "HANNAH\nLeave the canes alone.\n\nEVAN\nThese roots belong to my aunt.\n\n"
            + "SAM\nHe's right about the graft.\n\nHANNAH\nName a number then.\n"
        )
        pre_nss = header + rich_body

        # Valid coverage-annotated edit preserving props & dialogue -> None
        valid_post = header + rich_body.replace(
            "Leave the canes alone.", "Don't touch those bamboo canes."
        ) + "\nECU, eye_level, frontal on @HANNAH: Her jaw tightens.\n"
        self.assertIsNone(writer_main.check_stage2b_regression(pre_nss, valid_post))

        # Drastic shrinkage -> flagged
        shrunk_post = header + ">> short\n@HANNAH stands alone.\n"
        self.assertIsNotNone(writer_main.check_stage2b_regression(pre_nss, shrunk_post))

        # Prop swap (none of $CANES/$WHEELBARROW/$LOPPERS/$ROSE_VARIETY retained) -> flagged
        swapped_props_post = header + (
            ">> beat_1 | part: 1\n"
            + ("WS, eye_level, frontal on @HANNAH: @HANNAH holds the $HOUSE_KEYS by the porch.\n" * 10)
            + "HANNAH\nTake the keys.\n\nEVAN\nFine.\n\nSAM\nGoodbye.\n\nHANNAH\nDrive safe.\n"
        )
        self.assertIn("props dropped", writer_main.check_stage2b_regression(pre_nss, swapped_props_post) or "")

        # Dialogue wiped -> flagged
        wiped_dialogue_post = header + (
            ">> beat_1 | part: 1\n"
            + ("WS, eye_level, frontal on @HANNAH: @HANNAH steadies the $CANES beside the $WHEELBARROW and sets the $LOPPERS near the $ROSE_VARIETY.\n" * 12)
        )
        self.assertIn("dialogue turns dropped", writer_main.check_stage2b_regression(pre_nss, wiped_dialogue_post) or "")

    def test_compact_ollama_messages_handles_current_on_disk_screenplay_snapshot(self):
        big_snapshot = "=== CURRENT ON-DISK SCREENPLAY (EDIT THIS EXACT VERSION) ===\n" + ("action line here.\n" * 500)
        latest_retry = "=== CURRENT ON-DISK SCREENPLAY (EDIT THIS EXACT VERSION) ===\nLatest intact body"
        messages = [
            {"role": "system", "content": "SYSTEM"},
            {"role": "user", "content": big_snapshot},
            {"role": "assistant", "content": "Done."},
            {"role": "user", "content": latest_retry},
        ]
        compacted = ollama_client.compact_ollama_messages(messages, max_chars=20_000)
        self.assertIn("previous screenplay body compacted", compacted[1]["content"])
        self.assertEqual(compacted[-1]["content"], latest_retry)

    def test_resolve_writer_auto_budget_scales_local_ollama_only(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("WRITER_AUTO_MAX_TOKENS", None)
            local_b = agent_config.resolve_writer_auto_budget("ollama", "qwen4:35b-a3b-q4_K_M")
            self.assertIs(local_b, agent_config.WRITER_LOCAL_OLLAMA_AUTO_BUDGET)
            self.assertEqual(local_b.max_total_tokens, 800_000)

            cloud_b = agent_config.resolve_writer_auto_budget("ollama", "kimi-k3.1-pro:cloud")
            self.assertIs(cloud_b, agent_config.WRITER_AUTO_BUDGET)

            gemini_b = agent_config.resolve_writer_auto_budget("gemini", "gemini-helium")
            self.assertIs(gemini_b, agent_config.WRITER_AUTO_BUDGET)

        with mock.patch.dict(os.environ, {"WRITER_AUTO_MAX_TOKENS": "950000"}):
            override_b = agent_config.resolve_writer_auto_budget("ollama", "qwen4:35b-a3b-q4_K_M")
            self.assertEqual(override_b.max_total_tokens, 950_000)
            self.assertEqual(override_b.max_model_calls, 35)

    def test_canonicalize_zone_refs_wraps_bare_zones_and_prose_fallback(self):
        import nss_compiler

        zones = ["driveway_end_zone", "on_lawn_zone"]
        self.assertEqual(
            nss_compiler.canonicalize_zone_refs("surface(garden_center, east_parapet)", zones),
            "surface({driveway_end_zone}, east_parapet)",
        )
        self.assertEqual(
            nss_compiler.canonicalize_zone_refs("surface(driveway_end_zone, near_access_point)", zones),
            "surface({driveway_end_zone}, near_access_point)",
        )
        self.assertEqual(
            nss_compiler.canonicalize_zone_refs("wall(west, lawn_zone)", zones),
            "wall({on_lawn_zone}, west)",
        )
        self.assertEqual(
            nss_compiler.canonicalize_zone_refs("on the bench", zones),
            "surface({driveway_end_zone})",
        )
        # Held / worn_by must not wrap in {zone}
        self.assertEqual(
            nss_compiler.canonicalize_zone_refs("held(@EVAN)", zones),
            "held(@EVAN)",
        )

    def test_compile_nss_header_exterior_daylight_slug_and_linter_clean(self):
        import shutil
        import nss_compiler
        import verify_script

        with open(FIXTURE_OUTLINE, "r", encoding="utf-8") as f:
            outline_dict = json.load(f)
        outline_dict["setting"]["slug"] = "tar_rooftop_garden"
        outline_dict["setting"]["set_id"] = "front_porch_driveway"
        outline_dict["setting"]["exists_in_catalog"] = True
        outline_dict["setting"]["missing_set_spec"] = None
        outline_dict["props"] = [
            {
                "name": "$ROSE_CLIMBER",
                "prompt": "Mature climbing rose.",
                "narrative_role": "hero",
                "initial_placement": "surface(garden_center, east_parapet)",
            }
        ]
        outline = StoryOutline.model_validate(outline_dict)
        catalog_sets, _ = writer_main.load_standing_sets_summary()
        ext_genre = {
            "genre_id": "golden_hour_exterior",
            "capability_profile": {
                "set_and_lighting_constraints": {"exterior_daylight": True}
            },
        }
        header = nss_compiler.compile_nss_header(outline, ext_genre, catalog_sets)
        self.assertIn("slug: EXT. TAR ROOFTOP GARDEN - LATE AFTERNOON", header)
        self.assertNotIn("INT. tar_rooftop_garden - NIGHT", header)
        self.assertNotIn("surface(garden_center", header)

        if shutil.which("npx"):
            sets_match = header.split("== SETS ==")[1].split("==")[0]
            first_set_tag = [ln.strip() for ln in sets_match.splitlines() if ln.strip().startswith("#")][0]
            script_text = f"{header.strip()}\n\n{first_set_tag}\n\n@DANA\nHello.\n"
            with tempfile.NamedTemporaryFile("w", suffix=".nss.md", delete=False, encoding="utf-8") as tf:
                tf.write(script_text)
                tmp_path = tf.name
            try:
                workspace_dir = os.path.abspath(os.path.join(WRITER_DIR, "..", ".."))
                _ok, diags, lint_err = verify_script.run_nss_linter(tmp_path, workspace_dir, mode="draft")
                self.assertEqual(lint_err, "")
                errors = [d for d in diags if d.severity == "error"]
                self.assertEqual(errors, [], f"Expected 0 header lint errors, got: {errors}")
            finally:
                os.unlink(tmp_path)

    def test_read_screenplay_and_lint_screenplay_filters_locked_header_diagnostics(self):
        import verify_script

        with tempfile.TemporaryDirectory() as tmpdir:
            compiled_header = (
                "Title: THE ROOF GARDEN\n"
                "Format: NoosphereScreenplay v0.2\n\n"
                "/*== CAST ==\n@HANNAH\nage: 60s\n==*/\n\n#EXT_ROOF"
            )
            with open(os.path.join(tmpdir, "header.nss.snippet"), "w", encoding="utf-8") as hf:
                hf.write(compiled_header)

            session_tools = {fn.__name__: fn for fn in writer_tools.create_tools(tmpdir, "golden_hour_exterior")}
            self.assertIn("read_screenplay", session_tools)
            self.assertIn("Error: No draft screenplay found", session_tools["read_screenplay"]())

            body_text = "# Part 1: Opening\n>> beat_1 | part: 1\n@HANNAH stands.\n"
            write_msg = session_tools["write_screenplay"](body_text)
            self.assertIn("Successfully wrote", write_msg)
            on_disk = session_tools["read_screenplay"]()
            self.assertEqual(on_disk, f"{compiled_header}\n\n{body_text}")

            header_only_err = verify_script.LintDiagnostic("E011", "error", "$ROSE", 5, "header placement")
            with mock.patch.object(verify_script, "run_nss_linter", return_value=(False, [header_only_err], "")):
                lint_msg = session_tools["lint_screenplay"]("draft")
            self.assertIn("Body lint PASSED", lint_msg)
            self.assertIn("compiler-owned and CANNOT be edited via write_screenplay", lint_msg)
            self.assertNotIn("line 5", lint_msg)

    def test_extract_compiled_header_manifest_lists_exact_sigils(self):
        header = (
            "Title: THE ROOF GARDEN\n\n"
            "/*== CAST ==\n@HANNAH\nage: 60s\n\n@EVAN\nage: 30s\n\n"
            "== PROPS ==\n$ROSE_CLIMBER: Rose\n$LOPPERS: Loppers\n\n"
            "== ZONES ==\n{driveway_end_zone}\nposture: standing\n{on_lawn_zone}\nposture: standing\n\n"
            "== SETS ==\n#TAR_ROOFTOP_GARDEN\nset_id: front_porch_driveway\n==*/\n\n#TAR_ROOFTOP_GARDEN"
        )
        manifest = writer_main.extract_compiled_header_manifest(header)
        self.assertIn("Sets: #TAR_ROOFTOP_GARDEN", manifest)
        self.assertIn("Zones: {driveway_end_zone}, {on_lawn_zone}", manifest)
        self.assertIn("Props: $ROSE_CLIMBER, $LOPPERS", manifest)
        self.assertIn("Cast: @HANNAH, @EVAN", manifest)

    def test_compact_ollama_messages_compacts_old_read_screenplay_results(self):
        huge_read = "Title: TEST\n" + ("@HANNAH speaks here.\n" * 400)
        recent_read = "Title: TEST\nRecent small body"
        messages = [
            {"role": "system", "content": "SYSTEM"},
            {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "read_screenplay", "arguments": {}}}]},
            {"role": "tool", "tool_name": "read_screenplay", "name": "read_screenplay", "content": huge_read},
            {"role": "assistant", "content": "Checking."},
            {"role": "user", "content": "Continue."},
            {"role": "tool", "tool_name": "read_screenplay", "name": "read_screenplay", "content": recent_read},
            {"role": "user", "content": "Latest."},
        ]
        compacted = ollama_client.compact_ollama_messages(messages, max_chars=25_000)
        self.assertIn("previous read_screenplay snapshot compacted", compacted[2]["content"])
        self.assertEqual(compacted[-2]["content"], recent_read)

    def test_compact_ollama_messages_preserves_current_turn_read_blender_script_chunks(self):
        old_chunk = "--- scene_builder.py (lines 1 to 200 of 600) ---\n" + ("old_var = 1\n" * 600)
        chunk_1 = "--- scene_builder.py (lines 1 to 200 of 600) ---\n" + ("line_a = 10\n" * 650)
        chunk_2 = "--- scene_builder.py (lines 201 to 400 of 600) ---\n" + ("line_b = 20\n" * 650)
        messages = [
            {"role": "system", "content": "SYSTEM"},
            {"role": "user", "content": "Phase 2 task"},
            {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "read_blender_script", "arguments": {"start_line": 1}}}]},
            {"role": "tool", "tool_name": "read_blender_script", "name": "read_blender_script", "content": old_chunk},
            {"role": "assistant", "content": "Phase 2 done."},
            {"role": "user", "content": "Phase 3 task"},
            {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "read_blender_script", "arguments": {"start_line": 1}}}]},
            {"role": "tool", "tool_name": "read_blender_script", "name": "read_blender_script", "content": chunk_1},
            {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "read_blender_script", "arguments": {"start_line": 201}}}]},
            {"role": "tool", "tool_name": "read_blender_script", "name": "read_blender_script", "content": chunk_2},
            {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "patch_blender_script", "arguments": {"target_code": "a", "replacement_code": "b"}}}]},
            {"role": "tool", "tool_name": "patch_blender_script", "name": "patch_blender_script", "content": "Error: target_code not found"},
        ]
        compacted = ollama_client.compact_ollama_messages(messages, max_chars=80_000)
        self.assertIn("previous read_blender_script snapshot compacted", compacted[3]["content"])
        self.assertEqual(compacted[7]["content"], chunk_1)
        self.assertEqual(compacted[9]["content"], chunk_2)

    def test_normalize_scene_slug_handles_exterior_snake_case_cleanly(self):
        import nss_compiler

        self.assertEqual(
            nss_compiler.normalize_scene_slug("ext_roof_terrace_afternoon", is_exterior=True),
            "EXT. ROOF TERRACE - AFTERNOON",
        )
        self.assertEqual(
            nss_compiler.normalize_scene_slug("tar_rooftop_garden", is_exterior=True),
            "EXT. TAR ROOFTOP GARDEN - LATE AFTERNOON",
        )
        self.assertEqual(
            nss_compiler.normalize_scene_slug("int_fbi_listening_post_night", is_exterior=False),
            "INT. FBI LISTENING POST - NIGHT",
        )
        self.assertEqual(
            nss_compiler.normalize_scene_slug("EXT. PARK OVERLOOK - GOLDEN HOUR", is_exterior=True),
            "EXT. PARK OVERLOOK - GOLDEN HOUR",
        )

    def test_find_and_detach_mismatched_catalog_set(self):
        import nss_compiler

        with open(FIXTURE_OUTLINE, "r", encoding="utf-8") as f:
            outline_dict = json.load(f)
        catalog_sets, _ = writer_main.load_standing_sets_summary()
        ext_genre = {
            "genre_id": "golden_hour_exterior",
            "capability_profile": {
                "set_and_lighting_constraints": {"exterior_daylight": True}
            },
        }

        # 1. Rooftop story forced onto front_porch_driveway -> detected & detached cleanly
        rooftop = StoryOutline.model_validate(outline_dict)
        rooftop.setting.set_id = "front_porch_driveway"
        rooftop.setting.exists_in_catalog = True
        rooftop.setting.slug = "ext_roof_terrace_afternoon"
        rooftop.setting.desc = (
            "An open-air tar-and-gravel flat rooftop terrace with parapet walls and open sky above."
        )
        rooftop.setting.zones = ["on_lawn_zone", "at_mailbox_zone", "hallway_mid_zone"]
        rooftop.setting.missing_set_spec = None

        issue = nss_compiler.find_catalog_set_mismatch_issue(rooftop, catalog_sets, ext_genre)
        self.assertIsNotNone(issue)
        self.assertTrue(nss_compiler.detach_mismatched_catalog_set(rooftop, catalog_sets, ext_genre))
        self.assertFalse(rooftop.setting.exists_in_catalog)
        self.assertNotEqual(rooftop.setting.set_id, "front_porch_driveway")
        self.assertIsNotNone(rooftop.setting.missing_set_spec)

        compiled = nss_compiler.compile_nss_header(rooftop, ext_genre, catalog_sets)
        self.assertIn("slug: EXT. ROOF TERRACE - AFTERNOON", compiled)
        self.assertNotIn("clapboard", compiled.lower())
        self.assertNotIn("manicured lawn", compiled.lower())
        self.assertNotIn("{on_lawn_zone}", compiled)

        # 2. Genuine suburban front yard story on front_porch_driveway -> no false positive
        yard = StoryOutline.model_validate(outline_dict)
        yard.setting.set_id = "front_porch_driveway"
        yard.setting.exists_in_catalog = True
        yard.setting.slug = "EXT. FRONT PORCH AND DRIVEWAY - LATE AFTERNOON"
        yard.setting.desc = "Suburban Craftsman front porch, lawn, driveway, and curbside mailbox."
        self.assertIsNone(nss_compiler.find_catalog_set_mismatch_issue(yard, catalog_sets, ext_genre))

        # 3. Exterior story forced onto enclosed office_reception -> flagged
        office = StoryOutline.model_validate(outline_dict)
        office.setting.set_id = "office_reception"
        office.setting.exists_in_catalog = True
        office.setting.slug = "EXT. CITY PLAZA - LATE AFTERNOON"
        office.setting.desc = "Sunlit stone plaza with open sky above."
        self.assertIsNotNone(nss_compiler.find_catalog_set_mismatch_issue(office, catalog_sets, ext_genre))

    def test_verify_script_format_critic_receives_deterministic_runtime_and_target(self):
        import verify_script

        captured_format_prompts: list[str] = []

        class _MockCriticAgent:
            def __init__(self, kind: str):
                self.kind = kind
                self.last_usage = SimpleNamespace(input_tokens=10, output_tokens=5, thoughts_tokens=0, total_tokens=15, cached_tokens=0)

            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False

            async def chat(self, prompt: str):
                if self.kind == "format":
                    captured_format_prompts.append(prompt)
                    res = FormatAudit(passed=True, issues=[], summary="OK")
                elif self.kind == "logic":
                    res = LogicAudit(passed=True, fair_play=True, physical_plausibility=True, causal_exclusivity=True, issues=[], summary="OK")
                else:
                    res = ContinuityAudit(passed=True, issues=[], summary="OK")

                async def _aiter():
                    if False:
                        yield ""

                resp = _aiter()
                resp.structured_output = mock.AsyncMock(return_value=res)
                resp.stop_reason = StopReason.UNSPECIFIED
                resp.usage = self.last_usage
                return resp

        def fake_cfg(**kwargs):
            schema = kwargs.get("response_schema")
            if schema is FormatAudit:
                return "format"
            if schema is LogicAudit:
                return "logic"
            return "cont"

        script_sample = (
            "Title: THE ROOF GARDEN\n/*== CAST ==\n@HANNAH\n==*/\n\n#EXT_ROOF\n\n"
            ">> beat_1 | part: 1\n@HANNAH stands.\n\nHANNAH\nHello there.\n"
        )
        genre_cfg = {
            "genre_id": "golden_hour_exterior",
            "name": "Open Air & Daylight Reckoning",
            "structure": {"target_duration_per_part_seconds": 90},
            "vertical_format": {"aspect_ratio": "16:9"},
        }
        with tempfile.NamedTemporaryFile("w", suffix=".nss.md", delete=False, encoding="utf-8") as tf:
            tf.write(script_sample)
            draft_tmp = tf.name
        try:
            with mock.patch.object(verify_script, "run_nss_linter", return_value=(True, [], "")), \
                 mock.patch.object(verify_script, "create_agent_config", side_effect=fake_cfg), \
                 mock.patch.object(verify_script, "create_agent", side_effect=lambda kind: _MockCriticAgent(kind)), \
                 mock.patch("builtins.print"):
                asyncio.run(verify_script.verify_script(draft_tmp, genre_cfg, "test-key", mode="draft"))
        finally:
            os.unlink(draft_tmp)

        self.assertEqual(len(captured_format_prompts), 1)
        fp = captured_format_prompts[0]
        self.assertIn("DETERMINISTIC RUNTIME & DIALOGUE WORD COUNTS", fp)
        self.assertIn("Genre target duration per part: ~90s", fp)
        self.assertIn("ESTIMATED RUNTIME:", fp)

    def test_compact_json_schema_for_prompt_preserves_full_story_outline_defs(self):
        compacted = ollama_client.compact_json_schema_for_prompt(StoryOutline.model_json_schema())
        self.assertFalse(compacted.endswith("..."))
        parsed = json.loads(compacted)
        defs = parsed.get("$defs") or {}
        for expected_def in (
            "SetSpec",
            "ZoneSpec",
            "PropPlacementSpec",
            "ComparableBenchmark",
            "ProtagonistArc",
            "PlausibilityItem",
            "EndingPayoff",
            "PartOutline",
            "ProductionConstraintsSpec",
        ):
            self.assertIn(expected_def, defs, f"Missing $defs entry: {expected_def}")
            if "required" in (StoryOutline.model_json_schema().get("$defs") or {}).get(expected_def, {}):
                self.assertIn("required", defs[expected_def])

        # Stripping schema annotation metadata must NEVER drop actual Pydantic field names like `title` / `description`
        self.assertIn("title", parsed.get("properties") or {})
        self.assertIn("title", defs["PartOutline"].get("properties") or {})
        self.assertIn("description", defs["SetSpec"].get("properties") or {})

        # Small schemas keep descriptions intact
        small = ollama_client.compact_json_schema_for_prompt(CausalAudit.model_json_schema())
        self.assertIn('"description":', small)

    def test_ollama_chat_structured_resets_retry_conv_and_raises_cloud_token_cap(self):
        recorded_calls: list[dict] = []

        def fake_ollama_chat(model, messages, **kwargs):
            recorded_calls.append(
                {
                    "model": model,
                    "messages_len": len(messages),
                    "max_output_tokens": kwargs.get("max_output_tokens"),
                }
            )
            idx = len(recorded_calls) - 1
            if idx < 2:
                text = json.dumps({"summary": "incomplete"})
            else:
                ok_item = lambda cat: {"category": cat, "status": "PASS", "details": "Valid."}
                text = json.dumps(
                    {
                        "fair_play_clue_placement": ok_item("fair_play"),
                        "physical_plausibility": ok_item("physics"),
                        "alibi_contradiction_integrity": ok_item("alibi"),
                        "character_agency_and_motivation": ok_item("agency"),
                        "summary": "All good.",
                        "passed": True,
                    }
                )
            return {
                "text": text,
                "thinking": "",
                "tool_calls": [],
                "input_tokens": 100,
                "output_tokens": 50,
                "thoughts_tokens": 0,
                "cached_tokens": 0,
                "total_tokens": 150,
                "done_reason": "stop",
                "model": model,
                "is_cloud": True,
            }

        with mock.patch.object(ollama_client, "ollama_chat", side_effect=fake_ollama_chat):
            validated, _usage = ollama_client.ollama_chat_structured(
                "kimi-k3.1-pro:cloud",
                "SYS",
                "USER",
                CausalAudit,
                max_output_tokens=16384,
            )

        self.assertTrue(validated.passed)
        self.assertEqual(len(recorded_calls), 3)
        self.assertGreaterEqual(recorded_calls[0]["max_output_tokens"], 32768)
        # Attempt 0: base_conv (2 msgs). Attempt 1 & 2: base_conv + 2 msgs (never stacking previous failed turns)
        self.assertEqual(recorded_calls[0]["messages_len"], 2)
        self.assertEqual(recorded_calls[1]["messages_len"], 4)
        self.assertEqual(recorded_calls[2]["messages_len"], 4)

    def test_canonicalize_zone_refs_strips_space_separated_trailing_prose(self):
        import nss_compiler

        zones = ["wet_boxing_canvas_zone", "stairwell_landing_zone"]
        self.assertEqual(
            nss_compiler.canonicalize_zone_refs("held(@MAYA) clipped at her belt loop", zones),
            "held(@MAYA)",
        )
        self.assertEqual(
            nss_compiler.canonicalize_zone_refs("held(@MAYA) in wet_boxing_canvas_zone", zones),
            "held(@MAYA)",
        )
        self.assertEqual(
            nss_compiler.canonicalize_zone_refs("held(@BEN) wrapped around both hands", zones),
            "held(@BEN)",
        )

    def test_normalize_zone_posture_and_compile_nss_header_zones_clean(self):
        import shutil
        import nss_compiler
        import verify_script

        self.assertEqual(nss_compiler.normalize_zone_posture("standing or kneeling"), "standing")
        self.assertEqual(nss_compiler.normalize_zone_posture("standing or crouching"), "standing")
        self.assertEqual(nss_compiler.normalize_zone_posture("standing or seated on the parapet base"), "standing")
        self.assertEqual(nss_compiler.normalize_zone_posture("kneeling by bed"), "crouching")
        self.assertEqual(nss_compiler.normalize_zone_posture("sitting on bench"), "seated")
        self.assertEqual(
            nss_compiler.normalize_scene_slug("bankrupt-gym-rooftop", is_exterior=True),
            "EXT. BANKRUPT GYM ROOFTOP - LATE AFTERNOON",
        )

        with open(FIXTURE_OUTLINE, "r", encoding="utf-8") as f:
            outline_dict = json.load(f)
        outline_dict["setting"] = {
            "set_id": "bankrupt_gym_rooftop_terrace",
            "exists_in_catalog": False,
            "slug": "bankrupt-gym-rooftop",
            "desc": "An open-air tar-and-gravel rooftop boxing terrace under late-afternoon sky.",
            "zones": ["wet_boxing_canvas_zone", "water_tank_shadow_zone", "painted_parapet_zone"],
            "window_wall": None,
            "missing_set_spec": {
                "set_id": "bankrupt_gym_rooftop_terrace",
                "slug": "bankrupt-gym-rooftop",
                "dimensions_m": [20.0, 20.0, 8.0],
                "walls": {
                    "north": "open sky and rooftop parapet",
                    "south": "open sky and stairwell bulkhead",
                    "east": "chain-link equipment fence",
                    "west": "water tank and low painted parapet",
                },
                "zones": [
                    {"id": "wet_boxing_canvas_zone", "posture": "standing or kneeling", "furniture": "ring floor"},
                    {"id": "water_tank_shadow_zone", "posture": "standing or crouching", "furniture": "tank base"},
                    {"id": "painted_parapet_zone", "posture": "standing or seated on the parapet base", "furniture": "parapet coping"},
                ],
                "hero_props": [],
                "lighting": {"key": "exterior golden hour", "fill": "4000K", "contrast": "3:1", "palette": "amber"},
                "compatible_archetypes": [],
            },
        }
        outline_dict["props"] = [
            {
                "name": "$ROOF_KEYS",
                "prompt": "Brass keys on red tag.",
                "narrative_role": "hero",
                "initial_placement": "held(@DANA) clipped at her belt loop",
            }
        ]
        outline = StoryOutline.model_validate(outline_dict)
        ext_genre = {
            "genre_id": "golden_hour_exterior",
            "capability_profile": {"set_and_lighting_constraints": {"exterior_daylight": True}},
        }
        header = nss_compiler.compile_nss_header(outline, ext_genre, {})
        self.assertIn("slug: EXT. BANKRUPT GYM ROOFTOP - LATE AFTERNOON", header)
        self.assertNotIn("standing or ", header)
        self.assertNotIn("clipped at her belt loop", header)

        if shutil.which("npx"):
            sets_match = header.split("== SETS ==")[1].split("==")[0]
            first_set_tag = [ln.strip() for ln in sets_match.splitlines() if ln.strip().startswith("#")][0]
            script_text = f"{header.strip()}\n\n{first_set_tag}\n\n@DANA\nHello.\n"
            with tempfile.NamedTemporaryFile("w", suffix=".nss.md", delete=False, encoding="utf-8") as tf:
                tf.write(script_text)
                tmp_path = tf.name
            try:
                workspace_dir = os.path.abspath(os.path.join(WRITER_DIR, "..", ".."))
                _ok, diags, lint_err = verify_script.run_nss_linter(tmp_path, workspace_dir, mode="draft")
                self.assertEqual(lint_err, "")
                errors = [d for d in diags if d.severity == "error"]
                self.assertEqual(errors, [], f"Expected 0 header lint errors, got: {errors}")
            finally:
                os.unlink(tmp_path)

    def test_ollama_chat_strips_empty_assistant_and_tool_loop_skips_empty_turns(self):
        # 1. ollama_chat_with_tools retries once when content="" and calls=[] (even with think=False)
        #    and NEVER appends an empty assistant message without tool_calls to `messages`.
        calls_seen: list[dict] = []

        def fake_tool_chat(model, messages, **kwargs):
            calls_seen.append({"think": kwargs.get("think"), "msg_roles": [m.get("role") for m in messages]})
            if len(calls_seen) == 1:
                return {
                    "text": "",
                    "thinking": "hmm",
                    "tool_calls": [],
                    "input_tokens": 50,
                    "output_tokens": 0,
                    "thoughts_tokens": 100,
                    "cached_tokens": 0,
                    "total_tokens": 150,
                    "done_reason": "stop",
                    "model": model,
                    "is_cloud": True,
                }
            return {
                "text": "Recovered.",
                "thinking": "",
                "tool_calls": [],
                "input_tokens": 50,
                "output_tokens": 5,
                "thoughts_tokens": 0,
                "cached_tokens": 0,
                "total_tokens": 55,
                "done_reason": "stop",
                "model": model,
                "is_cloud": True,
            }

        msgs = [{"role": "system", "content": "SYS"}, {"role": "user", "content": "Go."}]
        with mock.patch.object(ollama_client, "ollama_chat", side_effect=fake_tool_chat):
            res = ollama_client.ollama_chat_with_tools("mistral-large-4:cloud", msgs, [], think=False)
        self.assertEqual(res["text"], "Recovered.")
        self.assertEqual(len(calls_seen), 2)
        # No empty assistant message without tool_calls remains in `msgs`
        for m in msgs:
            if m.get("role") == "assistant" and not m.get("tool_calls"):
                self.assertTrue(bool(str(m.get("content") or "").strip()))

        # 2. If a stale empty assistant message is passed to ollama_chat, payload omits it
        #    while preserving assistant messages that have tool_calls + empty content.
        captured_payloads: list[dict] = []

        def fake_urlopen(req, timeout=None):
            captured_payloads.append(json.loads(req.data.decode("utf-8")))
            return _FakeHttpResponse(_ndjson_bytes({"message": {"role": "assistant", "content": "ok"}, "done": True}))

        stale_msgs = [
            {"role": "system", "content": "SYS"},
            {"role": "assistant", "content": ""},  # stale empty -> stripped
            {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "read_screenplay", "arguments": {}}}]},
            {"role": "tool", "tool_name": "read_screenplay", "name": "read_screenplay", "content": "ok"},
            {"role": "user", "content": "Next."},
        ]
        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen), \
             mock.patch.dict(os.environ, {"OLLAMA_API_KEY": "test-cloud-key"}):
            ollama_client.ollama_chat("mistral-large-4:cloud", stale_msgs)

        self.assertEqual(len(captured_payloads), 1)
        sent_roles = [m.get("role") for m in captured_payloads[0]["messages"]]
        self.assertEqual(sent_roles, ["system", "assistant", "tool", "user"])
        self.assertIn("tool_calls", captured_payloads[0]["messages"][1])

    def test_compact_ollama_messages_never_orphans_tool_after_system(self):
        def _assert_valid_roles(msgs: list[dict]) -> None:
            roles = [m.get("role") for m in msgs]
            self.assertEqual(roles[0], "system")
            if len(roles) > 1:
                self.assertEqual(roles[1], "user", f"Unexpected role sequence: {roles}")
            for i, r in enumerate(roles):
                if r == "tool":
                    self.assertGreater(i, 0)
                    self.assertIn(roles[i - 1], ("assistant", "tool"), f"Orphan tool at {i}: {roles}")

        pad = "X" * 400
        # 1. Multi-turn with 3 consecutive tool outputs before trailing user message (tight max_chars + min_keep_tail=4)
        msgs_multi = [
            {"role": "system", "content": "SYS"},
            {"role": "user", "content": f"old user {pad}"},
            {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "a"}}]},
            {"role": "tool", "name": "a", "content": pad},
            {"role": "tool", "name": "a", "content": pad},
            {"role": "tool", "name": "a", "content": pad},
            {"role": "user", "content": "latest question"},
        ]
        ollama_client.compact_ollama_messages(msgs_multi, max_chars=500, min_keep_tail=4)
        _assert_valid_roles(msgs_multi)

        # 2. Single-turn long tool-calling chain [system, user, (asst+tools) x 3]
        msgs_single_turn = [
            {"role": "system", "content": "SYS"},
            {"role": "user", "content": "build rooftop"},
            {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "t1"}}]},
            {"role": "tool", "name": "t1", "content": pad},
            {"role": "tool", "name": "t1", "content": pad},
            {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "t2"}}]},
            {"role": "tool", "name": "t2", "content": pad},
            {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "t3"}}]},
            {"role": "tool", "name": "t3", "content": "fresh result"},
        ]
        ollama_client.compact_ollama_messages(msgs_single_turn, max_chars=900, min_keep_tail=4)
        _assert_valid_roles(msgs_single_turn)
        self.assertEqual(msgs_single_turn[-1]["content"], "fresh result")

        # 3. Already-corrupted history with leading orphan tool after system is healed unconditionally
        poisoned = [
            {"role": "system", "content": "SYS"},
            {"role": "tool", "name": "stale", "content": "orphan"},
            {"role": "user", "content": "clean user"},
        ]
        ollama_client.compact_ollama_messages(poisoned, max_chars=100_000, min_keep_tail=4)
        _assert_valid_roles(poisoned)
        self.assertEqual([m["role"] for m in poisoned], ["system", "user"])

    def test_muse_glimmer_bare_routing_level_think_and_400_fallback(self):
        self.assertEqual(
            ollama_client.parse_model_spec("muse-glimmer-1.5", default_provider="gemini"),
            ("ollama", "muse-glimmer-1.5", False),
        )
        seen_payloads: list[dict] = []

        def fake_urlopen(req, timeout=None):
            payload = json.loads(req.data.decode("utf-8"))
            seen_payloads.append(payload)
            if payload.get("model") == "mystery-level:30b" and payload.get("think") is False:
                hdrs = email.message.Message()
                raise urllib.error.HTTPError(
                    req.full_url,
                    400,
                    "Bad Request",
                    hdrs,
                    io.BytesIO(b'{"error":"invalid think value: must be one of low, medium, high"}'),
                )
            return _FakeHttpResponse(
                _ndjson_bytes(
                    {
                        "message": {"content": "ok"},
                        "prompt_eval_count": 10,
                        "eval_count": 4,
                        "done": True,
                        "done_reason": "stop",
                    }
                )
            )

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            ollama_client.ollama_chat("muse-glimmer-1.5", [{"role": "user", "content": "hi"}], think=False)
            ollama_client.ollama_chat("muse-glimmer-1.5", [{"role": "user", "content": "hi"}], think=True)
            ollama_client.ollama_chat("mystery-level:30b", [{"role": "user", "content": "hi"}], think=False)
            ollama_client.ollama_chat("mystery-level:30b", [{"role": "user", "content": "hi"}], think=False)

        self.assertEqual(seen_payloads[0].get("think"), "low")
        self.assertEqual(seen_payloads[1].get("think"), "medium")
        self.assertEqual(seen_payloads[2].get("think"), False)
        self.assertEqual(seen_payloads[3].get("think"), "low")
        self.assertEqual(seen_payloads[4].get("think"), "low")
        self.assertIn("mystery-level:30b", ollama_client._LEVEL_THINK_MODELS)


if __name__ == "__main__":
    unittest.main()
