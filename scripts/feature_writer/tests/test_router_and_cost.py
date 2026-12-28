"""Tests for ModelRouter, PrefixCacheTracker, BudgetExceededError, and cost model."""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from scripts.feature_writer.engine.fork_search import ForkSearchEngine
from scripts.feature_writer.learning.anchor_gate import CandidateLesson, evaluate_counterfactual_admission
from scripts.feature_writer.runtime.router import (
    AnthropicProvider,
    BudgetExceededError,
    DecisionResponse,
    GeminiProvider,
    MockProvider,
    ModelRouter,
    ModelTier,
    OllamaProvider,
    OpenAIProvider,
    PromptPacket,
    _strip_control_tokens,
    _urlopen_json_with_retry,
    estimate_feature_run,
    is_ollama_cloud_model,
    is_ollama_decision_model,
    load_dotenv_file,
    lookup_ollama_cloud_rate,
    strip_ollama_cloud_suffix,
    validate_prefix_stability,
)


class _BillableMockProvider(MockProvider):
    bill_tokens = True
    log_usage = True


class TestRouterAndCost(unittest.TestCase):
    def test_prefix_stability_validator(self) -> None:
        self.assertEqual(validate_prefix_stability("SYSTEM: Frozen Story Bible.\nCHARACTERS: Mara, Cole."), [])
        warnings = validate_prefix_stability("Generated at 2026-11-29T18:30:00 step_id=4")
        self.assertIn("PREFIX_UNSTABLE:iso_timestamp", warnings)
        self.assertIn("PREFIX_UNSTABLE:step_id", warnings)

    def test_prefix_cache_hits_and_usage_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "usage.jsonl"
            prov = _BillableMockProvider()
            router = ModelRouter(provider=prov, usage_ledger_path=ledger)

            frozen = "SYSTEM: Frozen Story Bible. " * 100
            r1 = router.call(PromptPacket(frozen, "Scene 1", purpose="writer_scene", tier=ModelTier.WORKHORSE.value))
            r2 = router.call(PromptPacket(frozen, "Scene 2", purpose="writer_scene", tier=ModelTier.WORKHORSE.value))

            self.assertEqual(router.cache_tracker.misses, 1)
            self.assertEqual(router.cache_tracker.hits, 1)
            self.assertEqual(r1.prefix_hash, r2.prefix_hash)
            self.assertGreater(r2.cached_tokens, 0)
            self.assertLess(r2.estimated_cost_usd, r1.estimated_cost_usd)

            lines = [json.loads(ln) for ln in ledger.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(lines), 2)
            self.assertEqual(lines[0]["pipeline"], "feature_writer")

    def test_budget_exceeded_blocks_before_call(self) -> None:
        prov = _BillableMockProvider()
        router = ModelRouter(provider=prov, max_cost_usd=0.0001)
        with self.assertRaises(BudgetExceededError):
            router.call(
                PromptPacket(
                    stable_prefix="Story Bible " * 200,
                    dynamic_suffix="Draft pivotal climax.",
                    purpose="writer_scene",
                    tier=ModelTier.FRONTIER.value,
                    max_output_tokens=4096,
                )
            )
        self.assertEqual(len(prov.calls), 0)

    def test_bottom_up_feature_cost_model(self) -> None:
        default_est = estimate_feature_run(55)
        sync_est = estimate_feature_run(55, batch_mode=False)
        batch_est = estimate_feature_run(55, batch_mode=True)
        self.assertTrue(default_est["batch_mode"])
        self.assertAlmostEqual(sync_est["tiered_cached_sync_usd"], 34.18, places=2)
        self.assertLess(batch_est["tiered_cached_batch_usd"], sync_est["tiered_cached_sync_usd"])
        self.assertEqual(default_est["selected_estimate_usd"], batch_est["tiered_cached_batch_usd"])
        self.assertEqual(sync_est["selected_estimate_usd"], sync_est["tiered_cached_sync_usd"])
        batchable_names = [s["stage"] for s in batch_est["stages"] if s.get("batchable")]
        self.assertEqual(len(batchable_names), 2)
        self.assertGreaterEqual(sync_est["reduction_vs_all_frontier"], 5.5)
        self.assertGreaterEqual(batch_est["reduction_vs_all_frontier"], 6.0)

    def test_batch_mode_default_wire_flags_and_cli(self) -> None:
        from scripts.feature_writer.cli import build_parser

        # ModelRouter defaults to batch_mode=True
        r_default = ModelRouter(provider=MockProvider())
        self.assertTrue(r_default.batch_mode)

        # CLI defaults --batch=True and honors --no-batch
        parser = build_parser()
        self.assertTrue(parser.parse_args(["estimate"]).batch)
        self.assertFalse(parser.parse_args(["estimate", "--no-batch"]).batch)
        self.assertTrue(parser.parse_args(["plan", "proj", "--premise", "p"]).batch)
        self.assertFalse(parser.parse_args(["plan", "proj", "--premise", "p", "--no-batch"]).batch)
        self.assertTrue(parser.parse_args(["draft", "proj"]).batch)
        self.assertFalse(parser.parse_args(["draft", "proj", "--no-batch"]).batch)
        self.assertTrue(parser.parse_args(["resume", "proj"]).batch)
        self.assertFalse(parser.parse_args(["resume", "proj", "--no-batch"]).batch)

        # Neither GeminiProvider.generate nor OpenAIProvider.generate sends Flex tier
        sent_gemini: list[dict] = []

        class _FakeHTTPResp:
            def __init__(self, body: dict) -> None:
                self._raw = json.dumps(body).encode("utf-8")

            def read(self) -> bytes:
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        def _gemini_urlopen(req, timeout=180):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            sent_gemini.append(payload)
            return _FakeHTTPResp(
                {
                    "candidates": [{"content": {"parts": [{"text": "ok"}]}}],
                    "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 2},
                }
            )

        r_gem = ModelRouter(provider=GeminiProvider(api_key="test-key", retry_base_delay_s=0.0))
        self.assertTrue(r_gem.provider.batch_mode)
        with patch("urllib.request.urlopen", side_effect=_gemini_urlopen):
            r_gem.call(PromptPacket("sys", "hi", purpose="test"))
        self.assertNotIn("serviceTier", sent_gemini[0])

        sent_oa: list[dict] = []

        def _oa_urlopen(req, timeout=180):
            del timeout
            sent_oa.append(json.loads(req.data.decode("utf-8")))
            return _FakeHTTPResp(
                {
                    "choices": [{"message": {"content": "ok"}}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 2},
                }
            )

        with patch("urllib.request.urlopen", side_effect=_oa_urlopen):
            ModelRouter(provider=OpenAIProvider(api_key="test-key", retry_base_delay_s=0.0)).call(
                PromptPacket("sys", "hi", purpose="test")
            )
            ModelRouter(provider=OpenAIProvider(api_key="test-key", retry_base_delay_s=0.0), batch_mode=False).call(
                PromptPacket("sys", "hi", purpose="test")
            )
        self.assertNotIn("service_tier", sent_oa[0])
        self.assertNotIn("service_tier", sent_oa[1])
        self.assertNotIn("max_tokens", sent_oa[0])
        self.assertEqual(sent_oa[0].get("max_completion_tokens"), 4096)

        # OpenAIProvider retries cleanly without temperature if HTTP 400 rejects it
        import io
        import urllib.error

        oa_temp_reqs: list[dict] = []

        def _oa_temp_reject(req, timeout=180):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            oa_temp_reqs.append(payload)
            if "temperature" in payload:
                raise urllib.error.HTTPError(
                    req.full_url,
                    400,
                    "Bad Request",
                    hdrs=None,
                    fp=io.BytesIO(b'{"error":{"message":"Unsupported value: temperature does not support 0.2"}}'),
                )
            return _FakeHTTPResp(
                {
                    "choices": [{"message": {"content": "ok-temp"}}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 2},
                }
            )

        # OpenAIProvider retries cleanly without temperature on unknown models that reject it, and caches the skip
        oa_prov_custom = OpenAIProvider(api_key="test-key", retry_base_delay_s=0.0)
        r_custom_oa = ModelRouter(
            provider=oa_prov_custom,
            tier_models={
                "frontier": "gpt-4o-custom",
                "workhorse": "gpt-4o-custom",
                "fast": "gpt-4o-custom",
                "decision": "gpt-4o-custom",
            },
        )
        with patch("urllib.request.urlopen", side_effect=_oa_temp_reject):
            resp_t = r_custom_oa.call(
                PromptPacket("sys", "hi", purpose="test", temperature=0.2)
            )
            resp_t2 = r_custom_oa.call(
                PromptPacket("sys", "hi again", purpose="test", temperature=0.2)
            )
        self.assertEqual(resp_t.text, "ok-temp")
        self.assertEqual(resp_t2.text, "ok-temp")
        self.assertEqual(len(oa_temp_reqs), 3)
        self.assertIn("temperature", oa_temp_reqs[0])
        self.assertNotIn("temperature", oa_temp_reqs[1])
        self.assertNotIn("temperature", oa_temp_reqs[2])

        # Fixed-temperature models (gpt-6.*) omit temperature immediately on call 1 with zero retry
        oa_temp_reqs.clear()
        with patch("urllib.request.urlopen", side_effect=_oa_temp_reject):
            resp_g6 = ModelRouter(provider=OpenAIProvider(api_key="test-key", retry_base_delay_s=0.0)).call(
                PromptPacket("sys", "hi gpt-6", purpose="coverage_eval", temperature=0.2)
            )
        self.assertEqual(resp_g6.text, "ok-temp")
        self.assertEqual(len(oa_temp_reqs), 1)
        self.assertNotIn("temperature", oa_temp_reqs[0])

    def test_transient_503_retry_and_error_body_surfacing(self) -> None:
        import io
        import urllib.error

        class _FakeHTTPResp:
            def __init__(self, body: dict) -> None:
                self._raw = json.dumps(body).encode("utf-8")

            def read(self) -> bytes:
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        attempts = {"count": 0}

        def _flaky_urlopen(req, timeout=180):
            del timeout
            attempts["count"] += 1
            if attempts["count"] < 3:
                raise urllib.error.HTTPError(
                    req.full_url,
                    503,
                    "Service Unavailable",
                    hdrs=None,
                    fp=io.BytesIO(b'{"error":{"message":"transient overload"}}'),
                )
            return _FakeHTTPResp(
                {
                    "candidates": [{"content": {"parts": [{"text": "recovered"}]}}],
                    "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 3},
                }
            )

        prov = GeminiProvider(api_key="test-key", max_retries=4, retry_base_delay_s=0.0)
        router = ModelRouter(provider=prov)
        with patch("urllib.request.urlopen", side_effect=_flaky_urlopen):
            resp = router.call(PromptPacket("sys", "hi", purpose="test"))
        self.assertEqual(resp.text, "recovered")
        self.assertEqual(attempts["count"], 3)

        def _always_503(req, timeout=180):
            del timeout
            raise urllib.error.HTTPError(
                req.full_url,
                503,
                "Service Unavailable",
                hdrs=None,
                fp=io.BytesIO(b'{"error":{"message":"model capacity exhausted"}}'),
            )

        prov_fail = GeminiProvider(api_key="test-key", max_retries=2, retry_base_delay_s=0.0)
        router_fail = ModelRouter(provider=prov_fail)
        with patch("urllib.request.urlopen", side_effect=_always_503):
            with self.assertRaises(RuntimeError) as ctx:
                router_fail.call(PromptPacket("sys", "hi", purpose="test"))
        self.assertIn("503", str(ctx.exception))
        self.assertIn("model capacity exhausted", str(ctx.exception))

    def test_gemini_batch_generate_content_api_and_pricing(self) -> None:
        class _FakeHTTPResp:
            def __init__(self, body: dict) -> None:
                self._raw = json.dumps(body).encode("utf-8")

            def read(self) -> bytes:
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "usage.jsonl"
            requests_seen: list[tuple[str, str, dict | None]] = []
            poll_count = {"n": 0}

            def _batch_urlopen(req, timeout=180):
                del timeout
                method = req.get_method()
                url = req.full_url
                payload = json.loads(req.data.decode("utf-8")) if req.data else None
                requests_seen.append((method, url, payload))
                if ":batchGenerateContent" in url:
                    return _FakeHTTPResp({"name": "batches/b123", "done": False})
                if method == "GET" and "/batches/b123" in url:
                    poll_count["n"] += 1
                    if poll_count["n"] == 1:
                        return _FakeHTTPResp(
                            {"name": "batches/b123", "done": False, "metadata": {"state": "BATCH_STATE_RUNNING"}}
                        )
                    return _FakeHTTPResp(
                        {
                            "name": "batches/b123",
                            "done": True,
                            "metadata": {"state": "BATCH_STATE_SUCCEEDED"},
                            "response": {
                                "inlinedResponses": {
                                    "inlinedResponses": [
                                        {
                                            "metadata": {"index": 0},
                                            "response": {
                                                "candidates": [{"content": {"parts": [{"text": "res-1"}]}}],
                                                "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 100},
                                            },
                                        },
                                        {
                                            "metadata": {"index": 1},
                                            "response": {
                                                "candidates": [{"content": {"parts": [{"text": "res-2"}]}}],
                                                "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 100},
                                            },
                                        },
                                    ]
                                }
                            },
                        }
                    )
                return _FakeHTTPResp(
                    {
                        "candidates": [{"content": {"parts": [{"text": "sync-res"}]}}],
                        "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 100},
                    }
                )

            prov = GeminiProvider(api_key="test-key", batch_poll_interval_s=0.0, retry_base_delay_s=0.0)
            router = ModelRouter(provider=prov, max_cost_usd=10.0, batch_mode=True, usage_ledger_path=ledger)
            p1 = PromptPacket("sys-a", "dyn-1", purpose="fanout")
            p2 = PromptPacket("sys-b", "dyn-2", purpose="fanout")
            p_sync = PromptPacket("sys-sync", "dyn-sync", purpose="sync")

            with patch("urllib.request.urlopen", side_effect=_batch_urlopen):
                batch_resps = router.call_batch([p1, p2])
                sync_single = router.call(p_sync)
                batch_single_fallback = router.call_batch([p2])

            self.assertEqual([r.text for r in batch_resps], ["res-1", "res-2"])
            self.assertEqual(sync_single.text, "sync-res")
            self.assertEqual(batch_single_fallback[0].text, "sync-res")

            # Batch requests must get 50% discount compared to identical synchronous call
            self.assertAlmostEqual(batch_resps[0].estimated_cost_usd, round(sync_single.estimated_cost_usd * 0.5, 6), places=6)

            # Verify wire endpoints and payload shape (no Flex serviceTier)
            submit_reqs = [(m, u, p) for m, u, p in requests_seen if ":batchGenerateContent" in u]
            get_reqs = [(m, u, p) for m, u, p in requests_seen if m == "GET" and "/batches/b123" in u]
            sync_reqs = [(m, u, p) for m, u, p in requests_seen if ":generateContent" in u]
            self.assertEqual(len(submit_reqs), 1)
            self.assertEqual(len(get_reqs), 2)
            self.assertEqual(len(sync_reqs), 2)
            inlined_reqs = submit_reqs[0][2]["batch"]["inputConfig"]["requests"]["requests"]
            self.assertEqual(len(inlined_reqs), 2)
            self.assertNotIn("serviceTier", inlined_reqs[0]["request"])
            self.assertNotIn("serviceTier", sync_reqs[0][2])

            # batch_mode=False forces synchronous :generateContent even for call_batch
            requests_seen.clear()
            router_no_batch = ModelRouter(
                provider=GeminiProvider(api_key="test-key", batch_poll_interval_s=0.0, retry_base_delay_s=0.0),
                batch_mode=False,
                usage_ledger_path=ledger,
            )
            with patch("urllib.request.urlopen", side_effect=_batch_urlopen):
                no_batch_resps = router_no_batch.call_batch([p1, p2])
            self.assertEqual([r.text for r in no_batch_resps], ["sync-res", "sync-res"])
            self.assertFalse(any(":batchGenerateContent" in u for _, u, _ in requests_seen))

            # Usage ledger records "batch" vs "standard" (never "flex")
            ledger_rows = [json.loads(ln) for ln in ledger.read_text(encoding="utf-8").splitlines() if ln.strip()]
            tiers = [row["service_tier"] for row in ledger_rows]
            self.assertEqual(tiers, ["batch", "batch", "standard", "standard", "standard", "standard"])
            self.assertNotIn("flex", tiers)

            # Tiny max_cost_usd blocks call_batch before dispatching HTTP requests
            requests_seen.clear()
            router_tiny = ModelRouter(
                provider=GeminiProvider(api_key="test-key", batch_poll_interval_s=0.0, retry_base_delay_s=0.0),
                max_cost_usd=0.0001,
                batch_mode=True,
                usage_ledger_path=ledger,
            )
            with patch("urllib.request.urlopen", side_effect=_batch_urlopen):
                with self.assertRaises(BudgetExceededError):
                    router_tiny.call_batch([p1, p2])
            self.assertEqual(requests_seen, [])

    def test_dotenv_loader_and_gemini_embedding_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text(
                "# comment\n"
                "TEST_FW_KEY=alpha # inline comment\n"
                "TEST_FW_QUOTED='beta value'\n"
                "GEMINI_EMBEDDING_MODEL=gemini-embedding-custom\n"
                "GEMINI_EMBEDDING_DIM=512\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"TEST_FW_KEY": "preset_shell"}, clear=False):
                os.environ.pop("TEST_FW_QUOTED", None)
                os.environ.pop("GEMINI_EMBEDDING_MODEL", None)
                os.environ.pop("GEMINI_EMBEDDING_DIM", None)
                load_dotenv_file(env_file)
                self.assertEqual(os.environ["TEST_FW_KEY"], "preset_shell")
                self.assertEqual(os.environ["TEST_FW_QUOTED"], "beta value")
                prov = GeminiProvider(api_key="test-only")
                self.assertEqual(prov.embedding_model, "gemini-embedding-custom")
                self.assertEqual(prov.embedding_dim, 512)

    def test_provider_specific_tier_models_and_ollama_env(self) -> None:
        with patch.dict(
            os.environ,
            {
                "OLLAMA_LLM_MODEL": "inkling-2-mini",
                "OLLAMA_THINKING_MODEL": "qwen4:35b-a3b-q4_K_M",
                "OLLAMA_FAST_MODEL": "gemma4:12b",
                "OLLAMA_DECISION_MODEL": "gemma4:4b",
                "OLLAMA_EMBEDDING_MODEL": "nomic-embed-text",
            },
            clear=False,
        ):
            ol = OllamaProvider()
            self.assertEqual(ol.embedding_model, "nomic-embed-text")
            r_ol = ModelRouter(provider=ol)
            self.assertEqual(r_ol.tier_models[ModelTier.FRONTIER.value], "qwen4:35b-a3b-q4_K_M")
            self.assertEqual(r_ol.tier_models[ModelTier.WORKHORSE.value], "inkling-2-mini")
            self.assertEqual(r_ol.tier_models[ModelTier.FAST.value], "gemma4:12b")
            self.assertEqual(r_ol.tier_models[ModelTier.DECISION.value], "gemma4:4b")

        with patch.dict(os.environ, {"OLLAMA_LLM_MODEL": "inkling-2-mini"}, clear=False):
            for k in ("OLLAMA_THINKING_MODEL", "OLLAMA_FAST_MODEL", "OLLAMA_DECISION_MODEL"):
                os.environ.pop(k, None)
            r_fb = ModelRouter(provider=OllamaProvider())
            self.assertEqual(set(r_fb.tier_models.values()), {"inkling-2-mini"})

        with patch.dict(os.environ, {}, clear=True):
            r_def = ModelRouter(provider=OllamaProvider())
            self.assertEqual(r_def.tier_models[ModelTier.FRONTIER.value], "muse-glimmer-1.5")
            self.assertEqual(r_def.tier_models[ModelTier.WORKHORSE.value], "qwen4:35b-a3b-q4_K_M")
            self.assertEqual(r_def.tier_models[ModelTier.FAST.value], "qwen4:35b-a3b-q4_K_M")

        r_oa = ModelRouter(provider=OpenAIProvider(api_key="test-key"))
        self.assertEqual(r_oa.tier_models[ModelTier.WORKHORSE.value], "gpt-6.2-sol")
        r_an = ModelRouter(provider=AnthropicProvider(api_key="test-key"))
        self.assertEqual(r_an.tier_models[ModelTier.FRONTIER.value], "claude-fable-5.2")

    def test_ollama_systemone_decide_and_guard(self) -> None:
        for positive in ("nimble", "nimble:latest", "tev1", "clef", "clef-flash", "clef:cloud"):
            self.assertTrue(is_ollama_decision_model(positive))
        for negative in ("inkling-2-mini", "gemma4:26b", "qwen4:35b-a3b-q4_K_M"):
            self.assertFalse(is_ollama_decision_model(negative))

        ol = OllamaProvider(host="http://127.0.0.1:11434")
        with self.assertRaises(ValueError):
            ol.generate("nimble", PromptPacket("sys", "user", purpose="test"))

        seen_requests: list[tuple[str, dict]] = []

        class _FakeHTTPResp:
            def __init__(self, body: dict) -> None:
                self._raw = json.dumps(body).encode("utf-8")

            def read(self) -> bytes:
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        def _fake_urlopen(req, timeout=120):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            seen_requests.append((req.full_url, payload))
            return _FakeHTTPResp(
                {
                    "model": "nimble",
                    "answers": {
                        "has_subtext": {"type": "noul", "noul": 0.91},
                        "route": {
                            "type": "choice",
                            "choice": "bug",
                            "probabilities": {"billing": 0.02, "bug": 0.98},
                            "confidence": 0.92,
                        },
                        "urgency": {"type": "score", "score": 1.4, "confidence": 0.78},
                    },
                    "usage": {"input_tokens": 174, "output_tokens": 1},
                }
            )

        questions = {
            "has_subtext": {
                "type": "noul",
                "instructions": "Does the scene carry subtext?",
                "criteria": {"false": "On the nose", "true": "Subtextual"},
            },
            "route": {
                "type": "choice",
                "instructions": "Category?",
                "criteria": {"billing": "Billing", "bug": "Bug"},
            },
            "urgency": {
                "type": "score",
                "instructions": "How urgent?",
                "criteria": ["Low", "Medium", "High"],
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "usage.jsonl"
            router = ModelRouter(
                provider=ol,
                tier_models={"decision": "nimble"},
                usage_ledger_path=ledger,
            )
            with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
                resp = router.decide("Line of dialogue", questions, purpose="decide_smoke")

            self.assertIsInstance(resp, DecisionResponse)
            self.assertEqual(len(seen_requests), 1)
            url, sent = seen_requests[0]
            self.assertTrue(url.endswith("/v1/systemone"))
            self.assertEqual(sent["model"], "nimble")
            self.assertEqual(sent["state"], "Line of dialogue")
            self.assertEqual(sent["questions"], questions)
            self.assertAlmostEqual(resp.answers["has_subtext"]["noul"], 0.91)
            self.assertEqual(resp.answers["route"]["choice"], "bug")
            self.assertAlmostEqual(resp.answers["urgency"]["score"], 1.4)
            self.assertEqual(resp.input_tokens, 174)
            self.assertEqual(resp.output_tokens, 1)
            self.assertEqual(resp.estimated_cost_usd, 0.0)
            rows = [json.loads(ln) for ln in ledger.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["purpose"], "decide_smoke")
            self.assertEqual(rows[0]["model"], "nimble")

        mock_router = ModelRouter(provider=MockProvider())
        mock_dec = mock_router.decide("test state", questions)
        self.assertEqual(mock_dec.answers["has_subtext"]["type"], "noul")
        self.assertEqual(mock_dec.answers["route"]["choice"], "billing")
        self.assertEqual(mock_dec.answers["urgency"]["type"], "score")

    def test_anchor_gate_and_fork_search_use_ollama_systemone(self) -> None:
        ol = OllamaProvider(host="http://127.0.0.1:11434")
        router = ModelRouter(
            provider=ol,
            tier_models={"frontier": "qwen4:35b-a3b-q4_K_M", "decision": "nimble"},
        )
        recorded: list[tuple[str, dict]] = []

        class _FakeHTTPResp:
            def __init__(self, body: dict) -> None:
                self._raw = json.dumps(body).encode("utf-8")

            def read(self) -> bytes:
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        def _make_urlopen(noul_with_hint: float):
            def _urlopen(req, timeout=120):
                del timeout
                payload = json.loads(req.data.decode("utf-8"))
                recorded.append((req.full_url, payload))
                if req.full_url.endswith("/v1/systemone"):
                    state = payload.get("state") or {}
                    if "takes_expected_action" in (payload.get("questions") or {}):
                        val = noul_with_hint if "candidate_hint" in state else 0.20
                        return _FakeHTTPResp(
                            {
                                "model": "nimble",
                                "answers": {"takes_expected_action": {"type": "noul", "noul": val}},
                                "usage": {"input_tokens": 90, "output_tokens": 0},
                            }
                        )
                    title = str(state.get("title") or "")
                    prob = 0.85 if "Cliche" in title else 0.15
                    return _FakeHTTPResp(
                        {
                            "model": "nimble",
                            "answers": {"predictable": {"type": "noul", "noul": prob}},
                            "usage": {"input_tokens": 80, "output_tokens": 0},
                        }
                    )
                # /api/chat for fork_rollout
                idx = sum(1 for u, _ in recorded if u.endswith("/api/chat")) - 1
                title = "Cliche Confession" if idx == 0 else f"Unexpected Subversion {idx}"
                return _FakeHTTPResp(
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "candidate_id": f"cand_{idx}",
                                    "authorial_prior": "ironic_tragedian",
                                    "title": title,
                                    "logline": f"Turn {idx} around the archive receipt.",
                                    "twist_mechanism": f"mech_{idx}",
                                    "quality_score": 0.9 if idx == 0 else 0.8,
                                }
                            )
                        },
                        "prompt_eval_count": 50,
                        "eval_count": 30,
                    }
                )

            return _urlopen

        lesson = CandidateLesson(
            lesson_id="L_SYS1",
            genre="thriller",
            budget_tier="low_indie",
            narrative_stage="drafting",
            lesson_type="failure_correction",
            rule_text="Withhold the badge swipe timestamp until cross-examination.",
            source_step_id="S001",
            source_context="Mara faces Cole in the hallway before the hearing.",
            expected_action="Mara deflects with procedural questioning.",
        )

        with patch("urllib.request.urlopen", side_effect=_make_urlopen(0.55)):
            admitted = evaluate_counterfactual_admission(lesson, router)
        self.assertTrue(admitted.admitted)
        self.assertGreaterEqual(admitted.bit_shift, 0.12)
        sys_calls = [p for u, p in recorded if u.endswith("/v1/systemone")]
        self.assertEqual(len(sys_calls), 2)
        self.assertNotIn("candidate_hint", sys_calls[0]["state"])
        self.assertIn("candidate_hint", sys_calls[1]["state"])

        recorded.clear()
        with patch("urllib.request.urlopen", side_effect=_make_urlopen(0.21)):
            rejected = evaluate_counterfactual_admission(lesson, router)
        self.assertFalse(rejected.admitted)
        self.assertLess(rejected.bit_shift, 0.12)

        recorded.clear()
        engine = ForkSearchEngine(router)
        with patch("urllib.request.urlopen", side_effect=_make_urlopen(0.55)):
            res = engine.explore_fork("Act II Turn", "Frozen Bible", "Fork ctx", num_rollouts=2, top_k=2)
        chat_calls = [p for u, p in recorded if u.endswith("/api/chat")]
        fork_sys_calls = [p for u, p in recorded if u.endswith("/v1/systemone")]
        self.assertEqual(len(chat_calls), 2)
        self.assertEqual(chat_calls[0]["model"], "qwen4:35b-a3b-q4_K_M")
        self.assertEqual(len(fork_sys_calls), 2)
        self.assertEqual(fork_sys_calls[0]["model"], "nimble")
        self.assertEqual(len(res["pruned"]), 1)
        self.assertIn("System One decision gate", res["pruned"][0]["rejection_reason"])
        self.assertEqual(len(res["selected"]), 1)

    def test_ollama_embed_batch_and_empty_guard(self) -> None:
        ol = OllamaProvider(host="http://127.0.0.1:11434", embedding_model="embeddinggemma-2")
        router = ModelRouter(provider=ol)

        with patch("urllib.request.urlopen") as mock_open:
            self.assertEqual(router.embed([]), [])
            mock_open.assert_not_called()

        seen: list[tuple[str, dict]] = []

        class _FakeHTTPResp:
            def __init__(self, body: dict) -> None:
                self._raw = json.dumps(body).encode("utf-8")

            def read(self) -> bytes:
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        def _fake_urlopen(req, timeout=60):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            seen.append((req.full_url, payload))
            return _FakeHTTPResp(
                {
                    "model": "embeddinggemma-2",
                    "embeddings": [[0.6, 0.8], [0.0, 1.0]],
                }
            )

        texts = ["First sentence", "Second sentence"]
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            vecs = router.embed(texts)

        self.assertEqual(len(seen), 1)
        url, sent = seen[0]
        self.assertTrue(url.endswith("/api/embed"))
        self.assertEqual(sent["model"], "embeddinggemma-2")
        self.assertEqual(sent["input"], texts)
        self.assertEqual(vecs, [[0.6, 0.8], [0.0, 1.0]])

    def test_fanout_callers_use_call_batch(self) -> None:
        from scripts.feature_writer.fountain.parser import parse_fountain
        from scripts.feature_writer.verify.coverage_panel import CrossFamilyCoveragePanel
        from scripts.feature_writer.verify.tension_probe import run_tension_probe

        # 1. ForkSearchEngine uses call_batch for rollouts and non-SystemOne predictability checks
        fork_router = ModelRouter(provider=MockProvider())
        batch_sizes: list[int] = []
        orig_fork_cb = fork_router.call_batch

        def _spy_fork_cb(pkts):
            batch_sizes.append(len(pkts))
            return orig_fork_cb(pkts)

        fork_router.call_batch = _spy_fork_cb  # type: ignore[method-assign]
        ForkSearchEngine(fork_router).explore_fork("Act II", "Frozen Bible", "Context", num_rollouts=5, top_k=2)
        self.assertEqual(batch_sizes, [5, 5])

        # 2. Tension probe batches all boundaries * rollouts into one call_batch invocation
        doc = parse_fountain("INT. OFFICE - DAY\n\nMARA\nSign it.\n\nINT. HALLWAY - NIGHT\n\nCOLE\nWait.\n")
        tension_router = ModelRouter(provider=MockProvider())
        tension_batches: list[int] = []
        orig_tension_cb = tension_router.call_batch

        def _spy_tension_cb(pkts):
            tension_batches.append(len(pkts))
            return orig_tension_cb(pkts)

        tension_router.call_batch = _spy_tension_cb  # type: ignore[method-assign]
        run_tension_probe(doc, tension_router, num_sequences=2, num_rollouts=4)
        self.assertEqual(tension_batches, [8])

        # 3. CrossFamilyCoveragePanel.compare_drafts_pairwise batches AB + BA ordering per judge
        judge_router = ModelRouter(provider=MockProvider())
        judge_batches: list[int] = []
        orig_judge_cb = judge_router.call_batch

        def _spy_judge_cb(pkts):
            judge_batches.append(len(pkts))
            return orig_judge_cb(pkts)

        judge_router.call_batch = _spy_judge_cb  # type: ignore[method-assign]
        panel = CrossFamilyCoveragePanel("gemini", {"openai": judge_router})
        panel.compare_drafts_pairwise("Draft A", "Draft B")
        self.assertEqual(judge_batches, [2])

    def test_gemini_thinking_headroom_and_truncated_json_retry(self) -> None:
        class _FakeHTTPResp:
            def __init__(self, body: dict) -> None:
                self._raw = json.dumps(body).encode("utf-8")

            def read(self) -> bytes:
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "usage.jsonl"
            seen_max_tokens: list[int] = []

            def _trunc_then_ok_urlopen(req, timeout=180):
                del timeout
                payload = json.loads(req.data.decode("utf-8"))
                seen_max_tokens.append(payload["generationConfig"]["maxOutputTokens"])
                if len(seen_max_tokens) == 1:
                    return _FakeHTTPResp(
                        {
                            "candidates": [
                                {
                                    "finishReason": "MAX_TOKENS",
                                    "content": {"parts": [{"text": '{"characters": [{"name": "Mara'}]},
                                }
                            ],
                            "usageMetadata": {
                                "promptTokenCount": 500,
                                "candidatesTokenCount": 2400,
                                "thoughtsTokenCount": 1696,
                            },
                        }
                    )
                return _FakeHTTPResp(
                    {
                        "candidates": [
                            {
                                "finishReason": "STOP",
                                "content": {"parts": [{"text": '{"characters": [{"name": "Mara"}]}'}]},
                            }
                        ],
                        "usageMetadata": {
                            "promptTokenCount": 500,
                            "candidatesTokenCount": 4200,
                            "thoughtsTokenCount": 1800,
                        },
                    }
                )

            router = ModelRouter(
                provider=GeminiProvider(api_key="test-key", retry_base_delay_s=0.0),
                usage_ledger_path=ledger,
            )
            pkt = PromptPacket(
                stable_prefix="SYSTEM: Architect",
                dynamic_suffix="Build dossiers",
                purpose="architect_03_dossiers",
                tier=ModelTier.FRONTIER.value,
                response_json=True,
                max_output_tokens=4096,
            )
            with patch("urllib.request.urlopen", side_effect=_trunc_then_ok_urlopen):
                resp = router.call(pkt)

            # Attempt 1 adds +12288 MEDIUM thinking headroom (=16384); retry bumps to 8192+12288 (=20480)
            self.assertEqual(seen_max_tokens, [16384, 20480])
            self.assertEqual(resp.raw_json, {"characters": [{"name": "Mara"}]})
            self.assertEqual(router.call_count, 2)

            # Attempt 1's cost must still be recorded in usage ledger before failing JSON parse
            ledger_rows = [json.loads(ln) for ln in ledger.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(ledger_rows), 2)

            # Persistent truncation raises informative ValueError with finishReason and token counts
            def _always_trunc_urlopen(req, timeout=180):
                del req, timeout
                return _FakeHTTPResp(
                    {
                        "candidates": [
                            {
                                "finishReason": "MAX_TOKENS",
                                "content": {"parts": [{"text": '{"incomplete": "str'}]},
                            }
                        ],
                        "usageMetadata": {
                            "promptTokenCount": 400,
                            "candidatesTokenCount": 3000,
                            "thoughtsTokenCount": 2000,
                        },
                    }
                )

            with patch("urllib.request.urlopen", side_effect=_always_trunc_urlopen):
                with self.assertRaises(ValueError) as ctx:
                    router.call(pkt)
            err = str(ctx.exception)
            self.assertIn("MAX_TOKENS", err)
            self.assertIn("architect_03_dossiers", err)
            self.assertIn("thoughts_tokens=2000", err)

    def test_cli_logging_streams_to_stderr_preserving_json_stdout(self) -> None:
        import contextlib
        import io
        from scripts.feature_writer.cli import main as cli_main

        # Default INFO logging writes timestamps/progress to stderr while stdout remains valid JSON
        out1, err1 = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out1), contextlib.redirect_stderr(err1):
            rc1 = cli_main(["estimate", "--scenes", "55"])
        self.assertEqual(rc1, 0)
        parsed1 = json.loads(out1.getvalue())
        self.assertEqual(parsed1["num_scenes"], 55)
        self.assertIn("[cli] Starting 'estimate'", err1.getvalue())
        self.assertIn("[cli] Completed 'estimate'", err1.getvalue())

        # --quiet works both after subcommand and before subcommand, suppressing INFO logs on stderr
        for argv in (["estimate", "--scenes", "55", "--quiet"], ["--quiet", "estimate", "--scenes", "55"]):
            out_q, err_q = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out_q), contextlib.redirect_stderr(err_q):
                rc_q = cli_main(argv)
            self.assertEqual(rc_q, 0)
            self.assertEqual(json.loads(out_q.getvalue())["num_scenes"], 55)
            self.assertNotIn("[INFO]", err_q.getvalue())

        # GeminiProvider.generate_batch logs submission and polling progress
        class _FakeHTTPResp:
            def __init__(self, body: dict) -> None:
                self._raw = json.dumps(body).encode("utf-8")

            def read(self) -> bytes:
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        polls = {"n": 0}

        def _poll_urlopen(req, timeout=180):
            del timeout
            if ":batchGenerateContent" in req.full_url:
                return _FakeHTTPResp({"name": "batches/log_test", "done": False})
            polls["n"] += 1
            if polls["n"] == 1:
                return _FakeHTTPResp(
                    {
                        "name": "batches/log_test",
                        "done": False,
                        "metadata": {"state": "BATCH_STATE_RUNNING", "batchStats": {"successfulRequestCount": "1", "requestCount": "2"}},
                    }
                )
            return _FakeHTTPResp(
                {
                    "name": "batches/log_test",
                    "done": True,
                    "metadata": {"state": "BATCH_STATE_SUCCEEDED"},
                    "response": {
                        "inlinedResponses": {
                            "inlinedResponses": [
                                {"response": {"candidates": [{"content": {"parts": [{"text": "a"}]}}]}},
                                {"response": {"candidates": [{"content": {"parts": [{"text": "b"}]}}]}},
                            ]
                        }
                    },
                }
            )

        prov = GeminiProvider(api_key="test-key", batch_poll_interval_s=0.0, retry_base_delay_s=0.0)
        with self.assertLogs("feature_writer", level="INFO") as logs_ctx:
            with patch("urllib.request.urlopen", side_effect=_poll_urlopen):
                res = prov.generate_batch("gemini-helium", [PromptPacket("s", "1", "p"), PromptPacket("s", "2", "p")])
        self.assertEqual([r["text"] for r in res], ["a", "b"])
        joined = "\n".join(logs_ctx.output)
        self.assertIn("[batch] Submitted Gemini batch batches/log_test", joined)
        self.assertIn("[batch] Polling batches/log_test", joined)
        self.assertIn("[batch] Finished batches/log_test", joined)

    def test_gemini4_default_headroom_and_non_json_max_tokens_retry(self) -> None:
        prov = GeminiProvider(api_key="test-key", retry_base_delay_s=0.0)
        pkt_none = PromptPacket("sys", "draft", purpose="writer_scene", max_output_tokens=4096)
        self.assertEqual(
            prov._build_generate_payload(pkt_none, model="gemini-4-hydrogen")["generationConfig"]["maxOutputTokens"],
            8192,
        )
        self.assertEqual(
            prov._build_generate_payload(pkt_none, model="gemini-helium")["generationConfig"]["maxOutputTokens"],
            8192,
        )
        self.assertEqual(
            prov._build_generate_payload(pkt_none, model="gemini-3.5-flash-lite")["generationConfig"]["maxOutputTokens"],
            4096,
        )

        class _FakeHTTPResp:
            def __init__(self, body: dict) -> None:
                self._raw = json.dumps(body).encode("utf-8")

            def read(self) -> bytes:
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        seen_cfg: list[tuple[int, dict | None]] = []

        def _non_json_retry(req, timeout=180):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            gen_cfg = payload["generationConfig"]
            seen_cfg.append((gen_cfg["maxOutputTokens"], gen_cfg.get("thinkingConfig")))
            if len(seen_cfg) == 1:
                return _FakeHTTPResp(
                    {
                        "candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "INT. VAULT - NIGHT\n\nHalf scene"}]}}],
                        "usageMetadata": {"promptTokenCount": 200, "candidatesTokenCount": 300, "thoughtsTokenCount": 3796},
                    }
                )
            return _FakeHTTPResp(
                {
                    "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "INT. VAULT - NIGHT\n\nFull scene.\n"}]}}],
                    "usageMetadata": {"promptTokenCount": 200, "candidatesTokenCount": 900, "thoughtsTokenCount": 1000},
                }
            )

        router = ModelRouter(provider=prov, tier_models={ModelTier.WORKHORSE.value: "gemini-helium"})
        with patch("urllib.request.urlopen", side_effect=_non_json_retry):
            resp = router.call(pkt_none)
        self.assertEqual(seen_cfg, [(8192, None), (8192, {"thinkingBudget": 0})])
        self.assertIn("Full scene.", resp.text)
        self.assertEqual(router.call_count, 2)

    def test_ollama_streaming_generate_num_predict_and_timeout(self) -> None:
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("OLLAMA_TIMEOUT_S", None)
            self.assertEqual(OllamaProvider().timeout_s, 600.0)
        with patch.dict(os.environ, {"OLLAMA_TIMEOUT_S": "420"}, clear=False):
            prov = OllamaProvider(host="http://127.0.0.1:11434")
            self.assertEqual(prov.timeout_s, 420.0)

        seen_calls: list[tuple[float, dict]] = []

        class _NDJSONResp:
            def __init__(self, lines: list[dict]) -> None:
                self._lines = [(json.dumps(ln) + "\n").encode("utf-8") for ln in lines]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        def _fake_stream_urlopen(req, timeout=60):
            payload = json.loads(req.data.decode("utf-8"))
            seen_calls.append((timeout, payload))
            return _NDJSONResp(
                [
                    {"message": {"role": "assistant", "content": '{"verdict": '}, "done": False},
                    {"message": {"role": "assistant", "content": '"High Consider"}', "thinking": "Checking beats"}, "done": False},
                    {"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": "stop", "prompt_eval_count": 210, "eval_count": 18},
                ]
            )

        router = ModelRouter(provider=prov)
        with patch("urllib.request.urlopen", side_effect=_fake_stream_urlopen):
            resp = router.call(
                PromptPacket(
                    "sys",
                    "eval draft",
                    purpose="coverage_eval",
                    response_json=True,
                    max_output_tokens=2048,
                    temperature=0.2,
                )
            )

        self.assertEqual(len(seen_calls), 1)
        used_timeout, sent_payload = seen_calls[0]
        self.assertEqual(used_timeout, 420.0)
        self.assertTrue(sent_payload["stream"])
        self.assertEqual(sent_payload["options"]["num_predict"], 2048)
        self.assertEqual(resp.raw_json, {"verdict": "High Consider"})
        self.assertEqual(resp.input_tokens, 210)
        self.assertEqual(resp.output_tokens, 18)
        self.assertGreater(resp.thoughts_tokens, 0)

    def test_strips_leaked_control_tokens_and_trailing_json_extra_data(self) -> None:
        def _json_with_ctrl(_model, pkt):
            del pkt
            return {
                "text": '{"action": "steps back", "utterance": "Check line four."}<|content_model_end_sampling|>trailing prose',
                "finish_reason": "stop",
                "input_tokens": 50,
                "output_tokens": 25,
            }

        def _text_with_ctrl(_model, pkt):
            del pkt
            return {
                "text": "INT. SERVER ROOM - NIGHT\n\nMARA checks the rack.<|content_model_end_sampling|><|im_end|>",
                "finish_reason": "stop",
                "input_tokens": 40,
                "output_tokens": 20,
            }

        def _truncated_json(_model, pkt):
            del pkt
            return {
                "text": '{"action": "incomplete"',
                "finish_reason": "length",
                "input_tokens": 40,
                "output_tokens": 20,
            }

        r_json = ModelRouter(provider=MockProvider(handlers={"actor_turn": _json_with_ctrl}))
        resp_j = r_json.call(PromptPacket("sys", "usr", purpose="actor_turn", response_json=True))
        self.assertEqual(resp_j.raw_json, {"action": "steps back", "utterance": "Check line four."})
        self.assertNotIn("<|content_model_end_sampling|>", resp_j.text)

        r_txt = ModelRouter(provider=MockProvider(handlers={"writer_scene": _text_with_ctrl}))
        resp_t = r_txt.call(PromptPacket("sys", "usr", purpose="writer_scene", response_json=False))
        self.assertNotIn("<|", resp_t.text)
        self.assertTrue(resp_t.text.endswith("MARA checks the rack."))

        r_trunc = ModelRouter(provider=MockProvider(handlers={"actor_turn": _truncated_json}))
        with self.assertRaises(ValueError):
            r_trunc.call(PromptPacket("sys", "usr", purpose="actor_turn", response_json=True))

    def test_ollama_disables_thinking_on_fast_and_extraction_calls(self) -> None:
        seen_payloads: list[dict] = []

        class _NDJSONResp:
            def __init__(self, content: str) -> None:
                self._lines = [
                    (json.dumps({"message": {"role": "assistant", "content": content}, "done": False}) + "\n").encode("utf-8"),
                    (json.dumps({"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": "stop", "prompt_eval_count": 20, "eval_count": 10}) + "\n").encode("utf-8"),
                ]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        def _fake_urlopen(req, timeout=60):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            seen_payloads.append(payload)
            content = '{"characters": {}}' if payload.get("format") == "json" else "INT. LAB - NIGHT\n"
            return _NDJSONResp(content)

        prov = OllamaProvider(host="http://127.0.0.1:11434")
        router = ModelRouter(provider=prov, tier_models={"frontier": "inkling-2-mini", "workhorse": "inkling-2-mini", "fast": "inkling-2-mini", "decision": "nimble"})
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            router.call(PromptPacket("sys", "usr", purpose="state_diff", tier=ModelTier.FAST.value, response_json=True))
            router.call(PromptPacket("sys", "usr", purpose="director_turn", tier=ModelTier.WORKHORSE.value, response_json=True))
            router.call(PromptPacket("sys", "usr", purpose="actor_turn", tier=ModelTier.FRONTIER.value, response_json=True))
            router.call(PromptPacket("sys", "usr", purpose="writer_scene", tier=ModelTier.WORKHORSE.value, response_json=False))
            router.call(PromptPacket("sys", "usr", purpose="pitch_convert", tier=ModelTier.WORKHORSE.value, response_json=True))
            router.call(PromptPacket("sys", "usr", purpose="pitch_triage", tier=ModelTier.FAST.value, response_json=True))
            router.call(PromptPacket("sys", "usr", purpose="pitch_diversity", tier=ModelTier.WORKHORSE.value, response_json=True))
            router.call(PromptPacket("sys", "usr", purpose="pitch_prose", tier=ModelTier.FRONTIER.value, response_json=False))
            router.call(PromptPacket("sys", "usr", purpose="pitch_punchup", tier=ModelTier.FRONTIER.value, response_json=True))

        self.assertEqual(seen_payloads[0].get("think"), False)
        self.assertEqual(seen_payloads[1].get("think"), False)
        self.assertEqual(seen_payloads[2].get("think"), False)
        self.assertNotIn("think", seen_payloads[3])
        self.assertEqual(seen_payloads[4].get("think"), False)
        self.assertEqual(seen_payloads[5].get("think"), False)
        self.assertEqual(seen_payloads[6].get("think"), False)
        self.assertEqual(seen_payloads[7].get("think"), False)
        self.assertEqual(seen_payloads[8].get("think"), False)

    def test_ollama_retries_empty_content_when_thinking_exhausts_length(self) -> None:
        seen_payloads: list[dict[str, Any]] = []

        class _NDJSONResp:
            def __init__(self, lines: list[dict[str, Any]]) -> None:
                self._lines = [json.dumps(x).encode("utf-8") + b"\n" for x in lines]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        def _fake_urlopen(req, timeout=60):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            seen_payloads.append(payload)
            if len(seen_payloads) == 1:
                return _NDJSONResp(
                    [
                        {"message": {"role": "assistant", "content": "", "thinking": "Long chain of thought..."}, "done": False},
                        {"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": "length", "prompt_eval_count": 100, "eval_count": 2048},
                    ]
                )
            return _NDJSONResp(
                [
                    {"message": {"role": "assistant", "content": "INT. LAB - NIGHT\n\nTwo analysts glare across a steel desk."}, "done": True, "done_reason": "stop", "prompt_eval_count": 100, "eval_count": 40},
                ]
            )

        prov = OllamaProvider(host="http://127.0.0.1:11434")
        router = ModelRouter(provider=prov, tier_models={"frontier": "kimi-k3.1-pro:cloud", "workhorse": "kimi-k3.1-pro:cloud", "fast": "kimi-k3.1-pro:cloud", "decision": "nimble"})
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            resp = router.call(
                PromptPacket("sys", "write scene", purpose="writer_scene", tier=ModelTier.FRONTIER.value, response_json=False, max_output_tokens=2048)
            )

        self.assertEqual(len(seen_payloads), 2)
        self.assertNotIn("think", seen_payloads[0])
        self.assertEqual(seen_payloads[1].get("think"), False)
        self.assertGreaterEqual(seen_payloads[1]["options"]["num_predict"], 4096)
        self.assertIn("INT. LAB - NIGHT", resp.text)

    def test_force_no_think_preamble_truncated_at_length_recovers_at_temp_zero(self) -> None:
        seen_payloads: list[dict[str, Any]] = []

        class _NDJSONResp:
            def __init__(self, content: str, *, thinking: str = "", done_reason: str = "stop", eval_count: int = 40) -> None:
                self._lines = [
                    (json.dumps({"message": {"role": "assistant", "content": content, "thinking": thinking}, "done": False}) + "\n").encode("utf-8"),
                    (json.dumps({"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": done_reason, "prompt_eval_count": 80, "eval_count": eval_count}) + "\n").encode("utf-8"),
                ]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        def _fake_urlopen(req, timeout=60):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            seen_payloads.append(payload)
            if len(seen_payloads) == 1:
                return _NDJSONResp("", thinking="Exhaustive brainstorming...", done_reason="length", eval_count=2048)
            if len(seen_payloads) == 2:
                return _NDJSONResp(
                    "Maybe we should poison the tea instead of the coffee...",
                    thinking="",
                    done_reason="length",
                    eval_count=2048,
                )
            return _NDJSONResp('{"title": "Sharp Recovery"}', done_reason="stop", eval_count=25)

        prov = OllamaProvider(host="http://127.0.0.1:11434", api_key="k")
        router = ModelRouter(
            provider=prov,
            tier_models={"frontier": "kimi-k3.1-pro:cloud", "workhorse": "kimi-k3.1-pro:cloud", "fast": "kimi-k3.1-pro:cloud", "decision": "nimble"},
        )
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            resp = router.call(
                PromptPacket(
                    "sys",
                    "punch up card",
                    purpose="pitch_punchup",
                    tier=ModelTier.FRONTIER.value,
                    response_json=True,
                    temperature=0.7,
                    max_output_tokens=2048,
                    metadata={"allow_think": True},
                )
            )

        self.assertEqual(len(seen_payloads), 3)
        self.assertEqual(seen_payloads[1].get("think"), False)
        self.assertEqual(seen_payloads[2].get("think"), False)
        self.assertEqual(seen_payloads[2]["options"]["temperature"], 0.0)
        self.assertGreaterEqual(seen_payloads[2]["options"]["num_predict"], 4096)
        self.assertEqual(resp.raw_json["title"], "Sharp Recovery")

    def test_retries_malformed_json_on_stop_finish_reason(self) -> None:
        attempts = {"n": 0}
        seen_temps: list[float] = []

        def _flaky_json(_model, pkt):
            attempts["n"] += 1
            seen_temps.append(pkt.temperature)
            if attempts["n"] == 1:
                return {
                    "text": '{"speaker": "C_01", "blocking_cue": "standing", "',
                    "finish_reason": "stop",
                    "input_tokens": 50,
                    "output_tokens": 20,
                }
            return {
                "text": '{"speaker": "C_01", "blocking_cue": "standing", "goal": "press anomaly"}',
                "finish_reason": "stop",
                "input_tokens": 60,
                "output_tokens": 30,
            }

        r_ok = ModelRouter(provider=MockProvider(handlers={"director_turn": _flaky_json}))
        resp = r_ok.call(PromptPacket("sys", "next beat", purpose="director_turn", response_json=True, temperature=0.7))
        self.assertEqual(attempts["n"], 2)
        self.assertEqual(seen_temps, [0.7, 0.2])
        self.assertEqual(resp.raw_json["speaker"], "C_01")

        def _always_bad(_model, pkt):
            del pkt
            return {"text": '{"speaker": "unterminated', "finish_reason": "stop", "input_tokens": 20, "output_tokens": 10}

        r_bad = ModelRouter(provider=MockProvider(handlers={"director_turn": _always_bad}))
        with self.assertRaises(ValueError):
            r_bad.call(PromptPacket("sys", "next beat", purpose="director_turn", response_json=True))

    def test_ollama_malformed_json_retry_sets_repeat_penalty_and_unlocks_think_for_director(self) -> None:
        seen_payloads: list[dict] = []

        class _NDJSONResp:
            def __init__(self, content: str, done_reason: str = "stop") -> None:
                self._lines = [
                    (json.dumps({"message": {"role": "assistant", "content": content}, "done": False}) + "\n").encode("utf-8"),
                    (json.dumps({"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": done_reason, "prompt_eval_count": 20, "eval_count": 10}) + "\n").encode("utf-8"),
                ]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        call_idx = {"n": 0}

        def _fake_urlopen(req, timeout=60):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            seen_payloads.append(payload)
            call_idx["n"] += 1
            if call_idx["n"] in {1, 3}:
                return _NDJSONResp('{"broken": "json', done_reason="stop")
            return _NDJSONResp('{"speaker": "MARA", "blocking_cue": "nods", "value_shifted": false}', done_reason="stop")

        prov = OllamaProvider(host="http://127.0.0.1:11434")
        router = ModelRouter(
            provider=prov,
            tier_models={
                "frontier": "inkling-2-mini",
                "workhorse": "inkling-2-mini",
                "fast": "gemma4:26b",
                "decision": "nimble",
            },
        )
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            resp_dir = router.call(
                PromptPacket(
                    "sys",
                    "next beat",
                    purpose="director_turn",
                    tier=ModelTier.WORKHORSE.value,
                    response_json=True,
                )
            )
            resp_diff = router.call(
                PromptPacket(
                    "sys",
                    "extract diff",
                    purpose="state_diff",
                    tier=ModelTier.FAST.value,
                    response_json=True,
                )
            )

        self.assertEqual(resp_dir.raw_json["speaker"], "MARA")
        self.assertEqual(resp_diff.raw_json["speaker"], "MARA")
        self.assertEqual(len(seen_payloads), 4)

        # director_turn: attempt 1 disables think & has no repeat_penalty; attempt 2 unlocks think & sets repeat_penalty=1.15
        self.assertEqual(seen_payloads[0].get("think"), False)
        self.assertNotIn("repeat_penalty", seen_payloads[0]["options"])
        self.assertNotIn("think", seen_payloads[1])
        self.assertAlmostEqual(seen_payloads[1]["options"].get("repeat_penalty"), 1.15)

        # state_diff (tier=fast): attempt 2 keeps think=False while still setting repeat_penalty=1.15
        self.assertEqual(seen_payloads[2].get("think"), False)
        self.assertEqual(seen_payloads[3].get("think"), False)
        self.assertAlmostEqual(seen_payloads[3]["options"].get("repeat_penalty"), 1.15)

    def test_ollama_thought_exhausted_length_retry_disables_think(self) -> None:
        seen_payloads: list[dict] = []

        class _NDJSONResp:
            def __init__(self, content: str, thinking: str, done_reason: str = "stop") -> None:
                self._lines = [
                    (
                        json.dumps(
                            {
                                "message": {"role": "assistant", "content": content, "thinking": thinking},
                                "done": False,
                            }
                        )
                        + "\n"
                    ).encode("utf-8"),
                    (
                        json.dumps(
                            {
                                "message": {"role": "assistant", "content": ""},
                                "done": True,
                                "done_reason": done_reason,
                                "prompt_eval_count": 30,
                                "eval_count": 2048 if done_reason == "length" else 40,
                            }
                        )
                        + "\n"
                    ).encode("utf-8"),
                ]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        call_idx = {"n": 0}

        def _fake_urlopen(req, timeout=60):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            seen_payloads.append(payload)
            call_idx["n"] += 1
            if call_idx["n"] == 1:
                return _NDJSONResp(
                    "",
                    "long rambling thought that consumed all tokens...",
                    done_reason="length",
                )
            return _NDJSONResp(
                '{"action": "glances up", "utterance": "Not now.", "internal_tactic": "stall", "value_charge": "tension"}',
                "",
                done_reason="stop",
            )

        prov = OllamaProvider(host="http://127.0.0.1:11434")
        router = ModelRouter(
            provider=prov,
            tier_models={
                "frontier": "inkling-2-mini",
                "workhorse": "inkling-2-mini",
                "fast": "gemma4:26b",
                "decision": "nimble",
            },
        )
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            resp = router.call(
                PromptPacket(
                    "sys",
                    "act",
                    purpose="fork_rollout",
                    tier=ModelTier.FRONTIER.value,
                    response_json=True,
                    max_output_tokens=2048,
                )
            )

        self.assertEqual(resp.raw_json["utterance"], "Not now.")
        self.assertEqual(len(seen_payloads), 2)
        self.assertNotIn("think", seen_payloads[0])
        self.assertEqual(seen_payloads[1].get("think"), False)
        self.assertAlmostEqual(seen_payloads[1]["options"].get("repeat_penalty"), 1.15)
        self.assertEqual(seen_payloads[1]["options"].get("num_predict"), 2048)

        # Large JSON calls (>2048) that exhaust thinking ALSO bump num_predict alongside disabling think
        call_idx["n"] = 0
        seen_payloads.clear()
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            resp_large = router.call(
                PromptPacket(
                    "sys",
                    "world",
                    purpose="architect_02_world",
                    tier=ModelTier.FRONTIER.value,
                    response_json=True,
                    max_output_tokens=6144,
                )
            )
        self.assertEqual(resp_large.raw_json["utterance"], "Not now.")
        self.assertEqual(seen_payloads[1].get("think"), False)
        self.assertAlmostEqual(seen_payloads[1]["options"].get("repeat_penalty"), 1.15)
        self.assertEqual(seen_payloads[1]["options"].get("num_predict"), 12288)

    def test_ollama_cloud_direct_api_auth_suffix_stripping_and_hybrid_local(self) -> None:
        seen_reqs: list[tuple[str, dict[str, str], dict]] = []

        class _NDJSONResp:
            def __init__(self, lines: list[dict]) -> None:
                self._lines = [(json.dumps(ln) + "\n").encode("utf-8") for ln in lines]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        class _EmbedResp:
            def read(self) -> bytes:
                return json.dumps({"embeddings": [[0.1, 0.2, 0.3]]}).encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        def _fake_urlopen(req, timeout=60):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            seen_reqs.append((req.full_url, dict(req.header_items()), payload))
            if req.full_url.endswith("/api/embed"):
                return _EmbedResp()
            return _NDJSONResp(
                [
                    {"message": {"role": "assistant", "content": '{"ok": true}'}, "done": False},
                    {"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": "stop", "prompt_eval_count": 100, "eval_count": 20},
                ]
            )

        prov_key = OllamaProvider(
            host="http://127.0.0.1:11434",
            embedding_model="embeddinggemma-2",
            api_key="test-ollama-key",
        )
        router_key = ModelRouter(
            provider=prov_key,
            tier_models={
                "frontier": "kimi-k3.1-pro:cloud",
                "workhorse": "gpt-oss:120b-cloud",
                "fast": "qwen4:35b-a3b-q4_K_M",
                "decision": "nimble",
            },
        )
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            router_key.call(PromptPacket("sys", "plan", purpose="architect", tier=ModelTier.FRONTIER.value, response_json=True))
            router_key.call(PromptPacket("sys", "dir", purpose="director_turn", tier=ModelTier.WORKHORSE.value, response_json=True))
            router_key.call(PromptPacket("sys", "diff", purpose="state_diff", tier=ModelTier.FAST.value, response_json=True))
            vecs = router_key.embed(["hello"])

        self.assertEqual(len(vecs), 1)
        self.assertEqual(len(seen_reqs), 4)

        # 1. kimi-k3.1-pro:cloud -> https://ollama.com/api/chat with Bearer auth & stripped suffix
        url0, hdr0, body0 = seen_reqs[0]
        self.assertEqual(url0, "https://ollama.com/api/chat")
        self.assertEqual(hdr0.get("Authorization"), "Bearer test-ollama-key")
        self.assertEqual(body0["model"], "kimi-k3.1-pro")

        # 2. gpt-oss:120b-cloud -> https://ollama.com/api/chat with stripped -cloud & think="low" on director_turn
        url1, hdr1, body1 = seen_reqs[1]
        self.assertEqual(url1, "https://ollama.com/api/chat")
        self.assertEqual(hdr1.get("Authorization"), "Bearer test-ollama-key")
        self.assertEqual(body1["model"], "gpt-oss:120b")
        self.assertEqual(body1.get("think"), "low")

        # 3. Local model & local embeddinggemma-2 stay on http://127.0.0.1:11434 with no Authorization header
        url2, hdr2, body2 = seen_reqs[2]
        self.assertEqual(url2, "http://127.0.0.1:11434/api/chat")
        self.assertNotIn("Authorization", hdr2)
        self.assertEqual(body2["model"], "qwen4:35b-a3b-q4_K_M")

        url3, hdr3, body3 = seen_reqs[3]
        self.assertEqual(url3, "http://127.0.0.1:11434/api/embed")
        self.assertNotIn("Authorization", hdr3)
        self.assertEqual(body3["model"], "embeddinggemma-2")

        # 4. Without api_key, :cloud routes via local daemon keeping :cloud suffix
        seen_daemon: list[tuple[str, dict]] = []

        def _fake_daemon(req, timeout=60):
            del timeout
            seen_daemon.append((req.full_url, json.loads(req.data.decode("utf-8"))))
            return _NDJSONResp(
                [
                    {"message": {"role": "assistant", "content": '{"ok": true}'}, "done": True, "done_reason": "stop", "prompt_eval_count": 10, "eval_count": 5},
                ]
            )

        prov_daemon = OllamaProvider(host="http://127.0.0.1:11434", api_key="")
        router_daemon = ModelRouter(
            provider=prov_daemon,
            tier_models={
                "frontier": "kimi-k3.1-pro:cloud",
                "workhorse": "kimi-k3.1-pro:cloud",
                "fast": "kimi-k3.1-pro:cloud",
                "decision": "nimble",
            },
        )
        with patch("urllib.request.urlopen", side_effect=_fake_daemon):
            router_daemon.call(PromptPacket("sys", "plan", purpose="architect", tier=ModelTier.FRONTIER.value, response_json=True))
        self.assertEqual(seen_daemon[0][0], "http://127.0.0.1:11434/api/chat")
        self.assertEqual(seen_daemon[0][1]["model"], "kimi-k3.1-pro:cloud")

    def test_ollama_transient_429_retry_and_think_400_fallback(self) -> None:
        seen_payloads: list[dict] = []
        attempts = {"n": 0}

        class _NDJSONResp:
            def __init__(self, text: str) -> None:
                self._lines = [
                    (json.dumps({"message": {"role": "assistant", "content": text}, "done": True, "done_reason": "stop", "prompt_eval_count": 40, "eval_count": 12}) + "\n").encode("utf-8"),
                ]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        def _flaky_and_400(req, timeout=60):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            seen_payloads.append(payload)
            attempts["n"] += 1
            if attempts["n"] == 1:
                raise urllib.error.HTTPError(
                    req.full_url, 429, "Too Many Requests", hdrs=None, fp=io.BytesIO(b'{"error":"rate limited"}')
                )
            if attempts["n"] == 2:
                raise urllib.error.HTTPError(
                    req.full_url, 503, "Service Unavailable", hdrs=None, fp=io.BytesIO(b'{"error":"overload"}')
                )
            if attempts["n"] == 3 and "think" in payload:
                raise urllib.error.HTTPError(
                    req.full_url, 400, "Bad Request", hdrs=None, fp=io.BytesIO(b'{"error":"model does not support thinking"}')
                )
            return _NDJSONResp('{"ok": true}')

        prov = OllamaProvider(host="http://127.0.0.1:11434", api_key="k", max_retries=4, retry_base_delay_s=0.0)
        router = ModelRouter(
            provider=prov,
            tier_models={
                "frontier": "mistral-large-4:cloud",
                "workhorse": "mistral-large-4:cloud",
                "fast": "mistral-large-4:cloud",
                "decision": "nimble",
            },
        )
        with patch("urllib.request.urlopen", side_effect=_flaky_and_400):
            r1 = router.call(PromptPacket("sys", "diff", purpose="state_diff", tier=ModelTier.FAST.value, response_json=True))
            # Second call should omit 'think' up front due to per-model cache
            r2 = router.call(PromptPacket("sys", "diff2", purpose="state_diff", tier=ModelTier.FAST.value, response_json=True))

        self.assertEqual(r1.raw_json, {"ok": True})
        self.assertEqual(r2.raw_json, {"ok": True})
        self.assertEqual(len(seen_payloads), 5)
        self.assertEqual(seen_payloads[0].get("think"), False)
        self.assertNotIn("think", seen_payloads[3])
        self.assertNotIn("think", seen_payloads[4])

    def test_ollama_cloud_pricing_off_peak_and_budget_cap(self) -> None:
        self.assertTrue(is_ollama_cloud_model("kimi-k3.1-pro:cloud"))
        self.assertTrue(is_ollama_cloud_model("gpt-oss:120b-cloud"))
        self.assertFalse(is_ollama_cloud_model("qwen4:35b-a3b-q4_K_M"))
        self.assertEqual(strip_ollama_cloud_suffix("gpt-oss:120b-cloud"), "gpt-oss:120b")

        peak_dt = datetime(2026, 12, 2, 14, 0, tzinfo=timezone.utc)      # Wednesday 14:00 UTC -> peak
        offpeak_dt = datetime(2026, 12, 2, 20, 0, tzinfo=timezone.utc)   # Wednesday 20:00 UTC -> off-peak
        weekend_dt = datetime(2026, 12, 5, 14, 0, tzinfo=timezone.utc)   # Saturday 14:00 UTC -> off-peak

        self.assertEqual(lookup_ollama_cloud_rate("deepseek-v4.1-flash:cloud", now_utc=peak_dt), (0.30, 0.006, 1.20))
        self.assertEqual(lookup_ollama_cloud_rate("deepseek-v4.1-flash:cloud", now_utc=offpeak_dt), (0.15, 0.003, 0.60))
        self.assertEqual(lookup_ollama_cloud_rate("deepseek-v4.1-flash:cloud", now_utc=weekend_dt), (0.15, 0.003, 0.60))
        self.assertEqual(lookup_ollama_cloud_rate("kimi-k3.1-pro:cloud", now_utc=offpeak_dt), (2.00, 0.20, 10.00))

        router = ModelRouter(
            provider=OllamaProvider(host="http://127.0.0.1:11434", api_key="k"),
            max_cost_usd=0.001,
        )
        # Local model costs $0.00 even with tokens
        self.assertEqual(router._compute_cost("qwen4:35b-a3b-q4_K_M", 100_000, 50_000, 20_000, 0), 0.0)
        # Cloud model: 1M uncached input ($2.00) + 1M cached ($0.20) + 1M output ($10.00); thoughts_tokens ignored (not double counted)
        cost = router._compute_cost("kimi-k3.1-pro:cloud", 2_000_000, 1_000_000, 500_000, 1_000_000)
        self.assertAlmostEqual(cost, 12.20, places=4)

        # BudgetExceededError triggers on cloud call exceeding max_cost_usd
        router.tier_models[ModelTier.FRONTIER.value] = "kimi-k3.1-pro:cloud"
        with self.assertRaises(BudgetExceededError):
            router.call(PromptPacket("sys", "huge prompt", purpose="architect", tier=ModelTier.FRONTIER.value, max_output_tokens=4096))

    def test_call_batch_retries_single_thought_exhausted_json_item_on_ollama(self) -> None:
        seen_payloads: list[dict] = []

        class _NDJSONResp:
            def __init__(self, content: str, thinking: str = "", done_reason: str = "stop") -> None:
                self._lines = [
                    (json.dumps({"message": {"role": "assistant", "content": content, "thinking": thinking}, "done": False}) + "\n").encode("utf-8"),
                    (json.dumps({"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": done_reason, "prompt_eval_count": 30, "eval_count": 4096 if done_reason == "length" else 20}) + "\n").encode("utf-8"),
                ]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        call_idx = {"n": 0}

        def _fake_urlopen(req, timeout=60):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            seen_payloads.append(payload)
            call_idx["n"] += 1
            if call_idx["n"] == 1:
                return _NDJSONResp('{"candidate_id": "c1", "title": "First"}')
            if call_idx["n"] == 2:
                return _NDJSONResp("", thinking="long thought that consumed all 4096 tokens...", done_reason="length")
            if call_idx["n"] == 3:
                return _NDJSONResp('{"candidate_id": "c3", "title": "Third"}')
            return _NDJSONResp('{"candidate_id": "c2", "title": "Second Recovered"}')

        prov = OllamaProvider(host="http://127.0.0.1:11434", api_key="k")
        router = ModelRouter(
            provider=prov,
            tier_models={
                "frontier": "kimi-k3.1-pro:cloud",
                "workhorse": "kimi-k3.1-pro:cloud",
                "fast": "glm-5.3-flash:cloud",
                "decision": "nimble",
            },
        )
        packets = [
            PromptPacket("sys", "rollout 1", purpose="fork_rollout", tier=ModelTier.FRONTIER.value, response_json=True),
            PromptPacket("sys", "rollout 2", purpose="fork_rollout", tier=ModelTier.FRONTIER.value, response_json=True),
            PromptPacket("sys", "rollout 3", purpose="fork_rollout", tier=ModelTier.FRONTIER.value, response_json=True),
        ]
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            resps = router.call_batch(packets)

        self.assertEqual([r.raw_json["title"] for r in resps], ["First", "Second Recovered", "Third"])
        self.assertEqual(len(seen_payloads), 4)
        self.assertEqual(seen_payloads[3].get("think"), False)
        self.assertAlmostEqual(seen_payloads[3]["options"].get("repeat_penalty"), 1.15)
        self.assertEqual(seen_payloads[3]["options"].get("num_predict"), 12288)

    def test_thought_exhausted_retry_recovers_from_preamble_prose_on_stop(self) -> None:
        seen_payloads: list[dict] = []

        class _NDJSONResp:
            def __init__(self, content: str, thinking: str = "", done_reason: str = "stop") -> None:
                self._lines = [
                    (json.dumps({"message": {"role": "assistant", "content": content, "thinking": thinking}, "done": False}) + "\n").encode("utf-8"),
                    (json.dumps({"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": done_reason, "prompt_eval_count": 50, "eval_count": 200}) + "\n").encode("utf-8"),
                ]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        call_idx = {"n": 0}

        def _fake_urlopen(req, timeout=60):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            seen_payloads.append(payload)
            call_idx["n"] += 1
            if call_idx["n"] == 1:
                return _NDJSONResp("", thinking="exhaustive reasoning...", done_reason="length")
            if call_idx["n"] == 2:
                return _NDJSONResp("I'll map the two sequences into 15 scene beats...", done_reason="stop")
            return _NDJSONResp('{"beat_cards": [], "obligations": []}', done_reason="stop")

        prov = OllamaProvider(host="http://127.0.0.1:11434", api_key="k")
        router = ModelRouter(
            provider=prov,
            tier_models={
                "frontier": "kimi-k3.1-pro:cloud",
                "workhorse": "kimi-k3.1-pro:cloud",
                "fast": "glm-5.3-flash:cloud",
                "decision": "nimble",
            },
        )
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            resp = router.call(
                PromptPacket(
                    "sys",
                    "generate beats",
                    purpose="architect_06_beats",
                    tier=ModelTier.FRONTIER.value,
                    response_json=True,
                    max_output_tokens=8192,
                )
            )

        self.assertEqual(resp.raw_json, {"beat_cards": [], "obligations": []})
        self.assertEqual(len(seen_payloads), 3)
        self.assertNotIn("think", seen_payloads[0])
        self.assertEqual(seen_payloads[1].get("think"), False)
        self.assertIn("Do not include any preamble", seen_payloads[1]["messages"][-1]["content"])
        self.assertEqual(seen_payloads[2].get("think"), False)
        self.assertEqual(seen_payloads[2]["options"].get("temperature"), 0.0)

    def test_ollama_malformed_json_after_thinking_disables_think_on_retry(self) -> None:
        seen_payloads: list[dict] = []

        class _NDJSONResp:
            def __init__(self, content: str, thinking: str = "", done_reason: str = "stop") -> None:
                self._lines = [
                    (json.dumps({"message": {"role": "assistant", "content": content, "thinking": thinking}, "done": False}) + "\n").encode("utf-8"),
                    (json.dumps({"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": done_reason, "prompt_eval_count": 40, "eval_count": 120}) + "\n").encode("utf-8"),
                ]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        call_idx = {"n": 0}

        def _fake_urlopen(req, timeout=60):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            seen_payloads.append(payload)
            call_idx["n"] += 1
            if call_idx["n"] == 1:
                return _NDJSONResp('{"characters": [broken', thinking="initial dossier thinking", done_reason="stop")
            return _NDJSONResp('{"facts": [], "characters": []}', thinking="", done_reason="stop")

        prov = OllamaProvider(host="http://127.0.0.1:11434")
        router = ModelRouter(
            provider=prov,
            tier_models={
                "frontier": "qwen4:35b-a3b-q4_K_M",
                "workhorse": "qwen4:35b-a3b-q4_K_M",
                "fast": "qwen4:35b-a3b-q4_K_M",
                "decision": "nimble",
            },
        )
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            resp = router.call(
                PromptPacket(
                    "sys",
                    "generate dossiers",
                    purpose="architect_03_dossiers",
                    tier=ModelTier.FRONTIER.value,
                    response_json=True,
                    max_output_tokens=12288,
                )
            )

        self.assertEqual(resp.raw_json, {"facts": [], "characters": []})
        self.assertEqual(len(seen_payloads), 2)
        self.assertNotIn("think", seen_payloads[0])
        self.assertEqual(seen_payloads[1].get("think"), False)

    def test_ollama_retry_thought_exhausted_recovers_with_no_think(self) -> None:
        seen_payloads: list[dict] = []

        class _NDJSONResp:
            def __init__(self, content: str, thinking: str = "", done_reason: str = "stop") -> None:
                self._lines = [
                    (json.dumps({"message": {"role": "assistant", "content": content, "thinking": thinking}, "done": False}) + "\n").encode("utf-8"),
                    (json.dumps({"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": done_reason, "prompt_eval_count": 40, "eval_count": 1024 if done_reason == "length" else 50}) + "\n").encode("utf-8"),
                ]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        call_idx = {"n": 0}

        def _fake_urlopen(req, timeout=60):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            seen_payloads.append(payload)
            call_idx["n"] += 1
            if call_idx["n"] == 1:
                return _NDJSONResp('{"broken": ', thinking="", done_reason="stop")
            if call_idx["n"] == 2:
                return _NDJSONResp("", thinking="retry thinking ran away and burned all tokens...", done_reason="length")
            return _NDJSONResp('{"speaker": "MIRIAM", "blocking_cue": "taps desk", "value_shifted": false}', thinking="", done_reason="stop")

        prov = OllamaProvider(host="http://127.0.0.1:11434")
        router = ModelRouter(
            provider=prov,
            tier_models={
                "frontier": "inkling-2-mini",
                "workhorse": "inkling-2-mini",
                "fast": "gemma4:26b",
                "decision": "nimble",
            },
        )
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            resp = router.call(
                PromptPacket(
                    "sys",
                    "next beat",
                    purpose="director_turn",
                    tier=ModelTier.WORKHORSE.value,
                    response_json=True,
                )
            )

        self.assertEqual(resp.raw_json["speaker"], "MIRIAM")
        self.assertEqual(len(seen_payloads), 3)
        self.assertEqual(seen_payloads[0].get("think"), False)
        self.assertNotIn("think", seen_payloads[1])
        self.assertEqual(seen_payloads[2].get("think"), False)
        self.assertEqual(seen_payloads[2]["options"].get("temperature"), 0.0)

    def test_ollama_malformed_json_retry_at_zero_temp_drops_format_and_bumps_temp(self) -> None:
        seen_payloads: list[dict] = []

        class _NDJSONResp:
            def __init__(self, content: str, done_reason: str = "stop") -> None:
                self._lines = [
                    (json.dumps({"message": {"role": "assistant", "content": content}, "done": False}) + "\n").encode("utf-8"),
                    (json.dumps({"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": done_reason, "prompt_eval_count": 20, "eval_count": 20}) + "\n").encode("utf-8"),
                ]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        call_idx = {"n": 0}

        def _fake_urlopen(req, timeout=60):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            seen_payloads.append(payload)
            call_idx["n"] += 1
            if call_idx["n"] == 1:
                return _NDJSONResp('{"characters": {"CHR-01": {"status": "alive"}, "CHR-02": {\n        "', done_reason="stop")
            return _NDJSONResp('{"characters": {"CHR-01": {"status": "alive", "current_location_id": "LOC-02"}}}', done_reason="stop")

        prov = OllamaProvider(host="http://127.0.0.1:11434")
        router = ModelRouter(
            provider=prov,
            tier_models={
                "frontier": "qwen4:35b-a3b-q4_K_M",
                "workhorse": "qwen4:35b-a3b-q4_K_M",
                "fast": "inkling-2-mini",
                "decision": "nimble",
            },
        )
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            resp = router.call(
                PromptPacket(
                    "sys",
                    "extract diff",
                    purpose="state_diff",
                    tier=ModelTier.FAST.value,
                    response_json=True,
                    temperature=0.0,
                )
            )

        self.assertEqual(len(seen_payloads), 2)
        self.assertEqual(seen_payloads[0].get("format"), "json")
        self.assertEqual(seen_payloads[0]["options"].get("temperature"), 0.0)
        self.assertNotIn("format", seen_payloads[1])
        self.assertAlmostEqual(seen_payloads[1]["options"].get("temperature"), 0.2)
        self.assertEqual(resp.raw_json["characters"]["CHR-01"]["current_location_id"], "LOC-02")

    def test_ollama_always_thinking_detection_switches_to_low_and_bumps_headroom(self) -> None:
        seen_payloads: list[dict] = []

        class _NDJSONResp:
            def __init__(self, content: str, thinking: str, done_reason: str = "stop") -> None:
                self._lines = [
                    (
                        json.dumps(
                            {
                                "message": {"role": "assistant", "content": content, "thinking": thinking},
                                "done": False,
                            }
                        )
                        + "\n"
                    ).encode("utf-8"),
                    (
                        json.dumps(
                            {
                                "message": {"role": "assistant", "content": ""},
                                "done": True,
                                "done_reason": done_reason,
                                "prompt_eval_count": 30,
                                "eval_count": 1024 if done_reason == "length" else 80,
                            }
                        )
                        + "\n"
                    ).encode("utf-8"),
                ]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        call_idx = {"n": 0}
        long_thought = "reasoning step " * 30  # > 260 chars (>= 64 approx tokens)

        def _fake_urlopen(req, timeout=60):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            seen_payloads.append(payload)
            call_idx["n"] += 1
            if call_idx["n"] == 1:
                return _NDJSONResp("", long_thought, done_reason="length")
            return _NDJSONResp(
                '{"speaker": "MIRIAM", "blocking_cue": "sets down tape", "value_shifted": false}',
                "short low thinking",
                done_reason="stop",
            )

        prov = OllamaProvider(host="https://ollama.com", api_key="test-key")
        router = ModelRouter(
            provider=prov,
            tier_models={
                "frontier": "mistral-large-4:cloud",
                "workhorse": "mistral-large-4:cloud",
                "fast": "glm-5.3-flash:cloud",
                "decision": "nimble",
            },
        )
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            resp1 = router.call(
                PromptPacket(
                    "sys",
                    "beat 1",
                    purpose="director_turn",
                    tier=ModelTier.WORKHORSE.value,
                    response_json=True,
                    max_output_tokens=1024,
                )
            )
            resp2 = router.call(
                PromptPacket(
                    "sys",
                    "beat 2",
                    purpose="director_turn",
                    tier=ModelTier.WORKHORSE.value,
                    response_json=True,
                    max_output_tokens=1024,
                )
            )

        self.assertEqual(resp1.raw_json["speaker"], "MIRIAM")
        self.assertEqual(resp2.raw_json["speaker"], "MIRIAM")
        self.assertEqual(len(seen_payloads), 3)
        self.assertIn("mistral-large-4", prov._always_think_models)

        # Attempt 1 sent think=False & num_predict=1024; retry & next call switch to think='low' & num_predict>=4096
        self.assertEqual(seen_payloads[0].get("think"), False)
        self.assertEqual(seen_payloads[0]["options"].get("num_predict"), 1024)
        self.assertEqual(seen_payloads[1].get("think"), "low")
        self.assertGreaterEqual(seen_payloads[1]["options"].get("num_predict"), 4096)
        self.assertEqual(seen_payloads[2].get("think"), "low")
        self.assertGreaterEqual(seen_payloads[2]["options"].get("num_predict"), 4096)

    def test_ollama_partial_json_thought_starvation_disables_think_on_retry(self) -> None:
        seen_payloads: list[dict] = []

        class _NDJSONResp:
            def __init__(self, content: str, thinking: str, done_reason: str = "stop", eval_count: int = 80) -> None:
                self._lines = [
                    (
                        json.dumps(
                            {
                                "message": {"role": "assistant", "content": content, "thinking": thinking},
                                "done": False,
                            }
                        )
                        + "\n"
                    ).encode("utf-8"),
                    (
                        json.dumps(
                            {
                                "message": {"role": "assistant", "content": ""},
                                "done": True,
                                "done_reason": done_reason,
                                "prompt_eval_count": 6800,
                                "eval_count": eval_count,
                            }
                        )
                        + "\n"
                    ).encode("utf-8"),
                ]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        call_idx = {"n": 0}
        heavy_thought = "reasoning step " * 3600  # ~13.5k approx tokens (>= 50% of 25722 eval tokens)

        def _fake_urlopen(req, timeout=60):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            seen_payloads.append(payload)
            call_idx["n"] += 1
            if call_idx["n"] == 1:
                return _NDJSONResp(
                    '{"beat_cards": [{"scene_id": "E06_C01"',
                    heavy_thought,
                    done_reason="length",
                    eval_count=25722,
                )
            return _NDJSONResp(
                '{"beat_cards": [{"scene_id": "E06_C01", "epistemic_reversal": "Clean ledger reversal."}], "obligations": []}',
                "",
                done_reason="stop",
                eval_count=420,
            )

        prov = OllamaProvider(host="http://127.0.0.1:11434")
        router = ModelRouter(
            provider=prov,
            tier_models={
                "frontier": "qwen4:35b-a3b-q4_K_M",
                "workhorse": "gemma4:26b",
                "fast": "gemma4:26b",
                "decision": "nimble",
            },
        )
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            resp = router.call(
                PromptPacket(
                    "sys",
                    "generate episode 6",
                    purpose="architect_06_beats",
                    tier=ModelTier.FRONTIER.value,
                    response_json=True,
                    max_output_tokens=24576,
                )
            )

        self.assertEqual(len(seen_payloads), 2)
        self.assertNotIn("think", seen_payloads[0])
        self.assertEqual(seen_payloads[1].get("think"), False)
        self.assertAlmostEqual(seen_payloads[1]["options"].get("repeat_penalty"), 1.15)
        self.assertEqual(resp.raw_json["beat_cards"][0]["scene_id"], "E06_C01")

    def test_ollama_skips_allow_think_retry_after_prior_thought_exhaustion(self) -> None:
        seen_payloads: list[dict] = []

        class _NDJSONResp:
            def __init__(self, content: str, thinking: str, done_reason: str = "stop", eval_count: int = 20) -> None:
                self._lines = [
                    (
                        json.dumps(
                            {
                                "message": {"role": "assistant", "content": content, "thinking": thinking},
                                "done": False,
                            }
                        )
                        + "\n"
                    ).encode("utf-8"),
                    (
                        json.dumps(
                            {
                                "message": {"role": "assistant", "content": ""},
                                "done": True,
                                "done_reason": done_reason,
                                "prompt_eval_count": 30,
                                "eval_count": eval_count,
                            }
                        )
                        + "\n"
                    ).encode("utf-8"),
                ]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        call_idx = {"n": 0}

        def _fake_urlopen(req, timeout=60):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            seen_payloads.append(payload)
            call_idx["n"] += 1
            # First call sequence: malformed JSON -> allow_think retry exhausts thoughts -> final think=False recovers
            if call_idx["n"] == 1:
                return _NDJSONResp('{"speaker": "DECLAN', "", done_reason="stop", eval_count=12)
            if call_idx["n"] == 2:
                return _NDJSONResp("", "endless reasoning...", done_reason="length", eval_count=2048)
            if call_idx["n"] == 3:
                return _NDJSONResp('{"speaker": "DECLAN", "tactic": "stall"}', "", done_reason="stop", eval_count=20)
            # Second call sequence on same router/model: malformed JSON -> skips allow_think, straight to think=False
            if call_idx["n"] == 4:
                return _NDJSONResp('{"speaker": "MIRIAM', "", done_reason="stop", eval_count=12)
            return _NDJSONResp('{"speaker": "MIRIAM", "tactic": "probe"}', "", done_reason="stop", eval_count=20)

        prov = OllamaProvider(host="http://127.0.0.1:11434")
        router = ModelRouter(
            provider=prov,
            tier_models={
                "frontier": "inkling-2-mini",
                "workhorse": "inkling-2-mini",
                "fast": "gemma4:26b",
                "decision": "nimble",
            },
        )
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            r1 = router.call(
                PromptPacket(
                    "sys",
                    "beat 1",
                    purpose="director_turn",
                    tier=ModelTier.WORKHORSE.value,
                    response_json=True,
                )
            )
            r2 = router.call(
                PromptPacket(
                    "sys",
                    "beat 2",
                    purpose="director_turn",
                    tier=ModelTier.WORKHORSE.value,
                    response_json=True,
                )
            )

        self.assertEqual(r1.raw_json["speaker"], "DECLAN")
        self.assertEqual(r2.raw_json["speaker"], "MIRIAM")
        self.assertEqual(len(seen_payloads), 5)
        self.assertIn("inkling-2-mini", router._skip_allow_think_models)
        # First call sequence used 3 payloads: think=False -> no think (allow_think) -> think=False
        self.assertEqual(seen_payloads[0].get("think"), False)
        self.assertNotIn("think", seen_payloads[1])
        self.assertEqual(seen_payloads[2].get("think"), False)
        # Second call sequence used only 2 payloads: think=False -> think=False (no allow_think burn)
        self.assertEqual(seen_payloads[3].get("think"), False)
        self.assertEqual(seen_payloads[4].get("think"), False)
        # Because model was in _skip_allow_think_models (force_no_think), director_turn retry capped num_predict <= 512
        self.assertLessEqual(seen_payloads[4]["options"].get("num_predict", 9999), 512)

    def test_router_trailing_comma_json_recovery(self) -> None:
        prov = MockProvider(
            handlers={
                "director_turn": lambda _m, _p: {
                    "text": 'Here is JSON:\n{"speaker": "MIRIAM", "blocking_cue": "Turns page.", "value_shifted": false,}',
                    "finish_reason": "stop",
                    "input_tokens": 10,
                    "output_tokens": 15,
                }
            }
        )
        r = ModelRouter(provider=prov, tier_models={t.value: "inkling" for t in ModelTier})
        resp = r.call(PromptPacket("sys", "usr", purpose="director_turn", response_json=True))
        self.assertEqual(resp.raw_json, {"speaker": "MIRIAM", "blocking_cue": "Turns page.", "value_shifted": False})
        self.assertEqual(prov.calls[0]["purpose"], "director_turn")
        self.assertEqual(r.call_count, 1)

    def test_ollama_caches_non_json_thought_exhaustion_per_purpose(self) -> None:
        seen_payloads: list[dict] = []

        class _NDJSONResp:
            def __init__(self, content: str, thinking: str, done_reason: str = "stop", eval_count: int = 80) -> None:
                self._lines = [
                    (
                        json.dumps(
                            {
                                "message": {"role": "assistant", "content": content, "thinking": thinking},
                                "done": False,
                            }
                        )
                        + "\n"
                    ).encode("utf-8"),
                    (
                        json.dumps(
                            {
                                "message": {"role": "assistant", "content": ""},
                                "done": True,
                                "done_reason": done_reason,
                                "prompt_eval_count": 500,
                                "eval_count": eval_count,
                            }
                        )
                        + "\n"
                    ).encode("utf-8"),
                ]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        call_idx = {"n": 0}
        heavy_thought = "planning beats " * 2500

        def _fake_urlopen(req, timeout=60):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            seen_payloads.append(payload)
            call_idx["n"] += 1
            if call_idx["n"] == 1:
                return _NDJSONResp("INT. DINER - NIGHT\n\n", heavy_thought, done_reason="length", eval_count=6144)
            return _NDJSONResp("INT. DINER - NIGHT\n\nMIRIAM\nLogged.\n", "", done_reason="stop", eval_count=240)

        prov = OllamaProvider(host="http://127.0.0.1:11434")
        router = ModelRouter(
            provider=prov,
            tier_models={
                "frontier": "inkling-2-mini",
                "workhorse": "inkling-2-mini",
                "fast": "gemma4:26b",
                "decision": "nimble",
            },
        )
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            r1 = router.call(
                PromptPacket(
                    "sys",
                    "draft scene 1",
                    purpose="writer_scene",
                    tier=ModelTier.WORKHORSE.value,
                    response_json=False,
                    max_output_tokens=6144,
                )
            )
            r2 = router.call(
                PromptPacket(
                    "sys",
                    "draft scene 2",
                    purpose="writer_scene",
                    tier=ModelTier.WORKHORSE.value,
                    response_json=False,
                    max_output_tokens=6144,
                )
            )
            r3 = router.call(
                PromptPacket(
                    "sys",
                    "draft other prose",
                    purpose="other_prose",
                    tier=ModelTier.WORKHORSE.value,
                    response_json=False,
                    max_output_tokens=4096,
                )
            )

        self.assertIn("Logged.", r1.text)
        self.assertIn("Logged.", r2.text)
        self.assertIn("Logged.", r3.text)
        self.assertEqual(len(seen_payloads), 4)
        self.assertEqual(router._force_no_think_purposes.get(("inkling-2-mini", "writer_scene")), 12288)
        # Call 1 attempt 1 had no think; attempt 2 disabled think & bumped num_predict=12288
        self.assertNotIn("think", seen_payloads[0])
        self.assertEqual(seen_payloads[1].get("think"), False)
        self.assertEqual(seen_payloads[1]["options"].get("num_predict"), 12288)
        # Call 2 went straight to think=False and num_predict=12288 in 1 request
        self.assertEqual(seen_payloads[2].get("think"), False)
        self.assertEqual(seen_payloads[2]["options"].get("num_predict"), 12288)
        # Other purpose was NOT forced to think=False
        self.assertNotIn("think", seen_payloads[3])

    def test_ollama_retries_and_raises_on_error_or_tool_calls_done_reason(self) -> None:
        class _NDJSONResp:
            def __init__(self, content: str, done_reason: str) -> None:
                self._lines = [
                    (json.dumps({"message": {"role": "assistant", "content": content}, "done": False}) + "\n").encode("utf-8"),
                    (
                        json.dumps(
                            {
                                "message": {"role": "assistant", "content": ""},
                                "done": True,
                                "done_reason": done_reason,
                                "prompt_eval_count": 25,
                                "eval_count": 15,
                            }
                        )
                        + "\n"
                    ).encode("utf-8"),
                ]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        # 1) done_reason="error" retries and recovers on attempt 2
        call_idx = {"n": 0}

        def _recover_urlopen(req, timeout=60):
            del req, timeout
            call_idx["n"] += 1
            if call_idx["n"] == 1:
                return _NDJSONResp(")\n)\n()", "error")
            return _NDJSONResp("INT. OFFICE - NIGHT\n\nMIRIAM\nFiled.", "stop")

        prov = OllamaProvider(host="http://127.0.0.1:11434", max_retries=1, retry_base_delay_s=0.0)
        router = ModelRouter(provider=prov, tier_models={t.value: "mistral-large-4:cloud" for t in ModelTier})
        with patch("urllib.request.urlopen", side_effect=_recover_urlopen):
            resp = router.call(PromptPacket("sys", "usr", purpose="dialogue_polish", response_json=False))
        self.assertIn("Filed.", resp.text)
        self.assertEqual(call_idx["n"], 2)

        # 2) Persistent done_reason="error" or "tool_calls" raises RuntimeError after retries
        for bad_reason in ("error", "tool_calls"):
            fail_calls = {"n": 0}

            def _fail_urlopen(req, timeout=60, _reason=bad_reason, _cnt=fail_calls):
                del req, timeout
                _cnt["n"] += 1
                return _NDJSONResp(")\n)", _reason)

            prov_fail = OllamaProvider(host="http://127.0.0.1:11434", max_retries=1, retry_base_delay_s=0.0)
            router_fail = ModelRouter(provider=prov_fail, tier_models={t.value: "mistral-large-4:cloud" for t in ModelTier})
            with patch("urllib.request.urlopen", side_effect=_fail_urlopen):
                with self.assertRaises(RuntimeError) as ctx:
                    router_fail.call(PromptPacket("sys", "usr", purpose="dialogue_polish", response_json=False))
            self.assertIn(bad_reason, str(ctx.exception))
            self.assertEqual(fail_calls["n"], 2)

    def test_strip_control_tokens_removes_cot_delimiters_and_thinkresponse(self) -> None:
        self.assertEqual(
            _strip_control_tokens("<think>first plan</think>INT. OFFICE - NIGHT\n\nMIRIAM\nFiled."),
            "INT. OFFICE - NIGHT\n\nMIRIAM\nFiled.",
        )
        self.assertEqual(
            _strip_control_tokens(
                "scratch<|/think|><|response|>INT. DINER - DAY\n\nGAVIN\nCoffee.\n"
            ),
            "INT. DINER - DAY\n\nGAVIN\nCoffee.\n",
        )
        self.assertEqual(
            _strip_control_tokens(
                "INT. ROUGH DRAFT - NIGHT\n\nPotential issue: redo.\n\nDone.thinkresponseINT. County Records Room - NIGHT\n\nMIRIAM\nClean.\n"
            ),
            "INT. County Records Room - NIGHT\n\nMIRIAM\nClean.\n",
        )
        # Bare 'thinkresponse' in ordinary prose without following slugline/JSON stays untouched
        plain = "She paused to thinkresponse about nothing special."
        self.assertEqual(_strip_control_tokens(plain), plain)

    def test_gemini_embed_skips_empty_parts_and_returns_zero_vectors(self) -> None:
        prov = GeminiProvider(api_key="AIzaFakeKey123", embedding_dim=4, max_retries=0, retry_base_delay_s=0.0)
        seen_bodies: list[dict] = []

        class _EmbedResp:
            def read(self) -> bytes:
                return json.dumps({"embedding": {"values": [0.1, 0.2, 0.3, 0.4]}}).encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        def _fake_urlopen(req, timeout=60):
            del timeout
            seen_bodies.append(json.loads(req.data.decode("utf-8")))
            return _EmbedResp()

        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            vecs = prov.embed(["hello", "", "   "])

        self.assertEqual(len(seen_bodies), 1)
        self.assertEqual(seen_bodies[0]["content"]["parts"][0]["text"], "hello")
        self.assertEqual(vecs[0], [0.1, 0.2, 0.3, 0.4])
        self.assertEqual(vecs[1], [0.0, 0.0, 0.0, 0.0])
        self.assertEqual(vecs[2], [0.0, 0.0, 0.0, 0.0])

    def test_urlopen_json_with_retry_redacts_secret_query_params(self) -> None:
        import urllib.request

        def _raise_http_error(req, timeout=60):
            del timeout
            raise urllib.error.HTTPError(
                req.full_url,
                400,
                "Bad Request",
                {},
                io.BytesIO(b'{"error": {"message": "empty Part"}}'),
            )

        url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-embedding-001:embedContent?key=SECRET_KEY&api_key=ANOTHER_SECRET"
        with patch("urllib.request.urlopen", side_effect=_raise_http_error):
            with self.assertRaises(RuntimeError) as ctx:
                _urlopen_json_with_retry(
                    lambda: urllib.request.Request(url, data=b"{}", method="POST"),
                    max_retries=0,
                    base_delay_s=0.0,
                )

        msg = str(ctx.exception)
        self.assertNotIn("SECRET_KEY", msg)
        self.assertNotIn("ANOTHER_SECRET", msg)
        self.assertIn("key=REDACTED", msg)
        self.assertIn("api_key=REDACTED", msg)

    def test_live_gemini_does_not_fabricate_cached_tokens_and_honors_reported_hits(self) -> None:
        class _FakeHTTPResp:
            def __init__(self, body: dict) -> None:
                self._raw = json.dumps(body).encode("utf-8")

            def read(self) -> bytes:
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        reported_cached = [0, 0, 4500]

        def _fake_urlopen(req, timeout=180):
            del req, timeout
            cached = reported_cached.pop(0)
            return _FakeHTTPResp(
                {
                    "candidates": [{"content": {"parts": [{"text": "ok"}]}, "finishReason": "STOP"}],
                    "usageMetadata": {
                        "promptTokenCount": 5000,
                        "candidatesTokenCount": 100,
                        "cachedContentTokenCount": cached,
                    },
                }
            )

        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "usage.jsonl"
            router = ModelRouter(
                provider=GeminiProvider(api_key="test-key", retry_base_delay_s=0.0),
                usage_ledger_path=ledger,
            )
            frozen = "SYSTEM: Frozen Story Bible. " * 100

            with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
                r1 = router.call(PromptPacket(frozen, "Scene 1", purpose="writer_scene", tier=ModelTier.WORKHORSE.value))
                r2 = router.call(PromptPacket(frozen, "Scene 2", purpose="writer_scene", tier=ModelTier.WORKHORSE.value))
                r3 = router.call(PromptPacket(frozen, "Scene 3", purpose="writer_scene", tier=ModelTier.WORKHORSE.value))

            # Repeat prefix with cachedContentTokenCount=0 must NOT fabricate synthetic cache hits
            self.assertEqual(r1.cached_tokens, 0)
            self.assertEqual(r2.cached_tokens, 0)
            self.assertEqual(r2.estimated_cost_usd, r1.estimated_cost_usd)

            # Real API-reported cache hit (4,500 tokens on gemini-helium) gets 95% discount
            self.assertEqual(r3.cached_tokens, 4500)
            self.assertLess(r3.estimated_cost_usd, r1.estimated_cost_usd)

            # Worst-case pre-call cost estimator stays conservative on live providers even after prefix_hit=True
            pkt = PromptPacket(frozen, "Scene 4", purpose="writer_scene", tier=ModelTier.WORKHORSE.value)
            worst_live = router._estimate_worst_case_cost("gemini-helium", pkt, prefix_hit=True)
            worst_miss = router._estimate_worst_case_cost("gemini-helium", pkt, prefix_hit=False)
            self.assertEqual(worst_live, worst_miss)

    def test_gemini4_cache_control_policy_sync_batch_warm_and_400_fallback(self) -> None:
        class _FakeHTTPResp:
            def __init__(self, body: dict) -> None:
                self._raw = json.dumps(body).encode("utf-8")

            def read(self) -> bytes:
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        sent_payloads: list[dict] = []
        responses_queue: list[tuple[int, int]] = [
            # 1. short prefix -> OFF
            (500, 0),
            # 2. one-off purpose -> OFF
            (5000, 0),
            # 3. large repeatable prefix (cold write) -> no cacheControl
            (5000, 0),
            # 4. large repeatable prefix (warm) -> OFF, simulates 0 cached -> invalidates
            (5000, 0),
            # 5. re-primes after invalidation -> no cacheControl
            (5000, 0),
            # 6. warm again -> OFF, hits cache
            (5000, 4200),
            # 7. Gemini 3.8 -> no cacheControl
            (500, 0),
        ]

        def _fake_urlopen(req, timeout=180):
            del timeout
            url = req.full_url
            if ":batchGenerateContent" in url:
                sent_payloads.append(json.loads(req.data.decode("utf-8")))
                return _FakeHTTPResp({"name": "batches/b123", "done": False})
            if "/batches/b123" in url:
                return _FakeHTTPResp(
                    {
                        "name": "batches/b123",
                        "done": True,
                        "response": {
                            "inlinedResponses": {
                                "inlinedResponses": [
                                    {
                                        "response": {
                                            "candidates": [{"content": {"parts": [{"text": "b1"}]}, "finishReason": "STOP"}],
                                            "usageMetadata": {"promptTokenCount": 500, "candidatesTokenCount": 50},
                                        }
                                    },
                                    {
                                        "response": {
                                            "candidates": [{"content": {"parts": [{"text": "b2"}]}, "finishReason": "STOP"}],
                                            "usageMetadata": {"promptTokenCount": 500, "candidatesTokenCount": 50},
                                        }
                                    },
                                ]
                            }
                        },
                    }
                )
            sent_payloads.append(json.loads(req.data.decode("utf-8")))
            in_tok, cached_tok = responses_queue.pop(0)
            return _FakeHTTPResp(
                {
                    "candidates": [{"content": {"parts": [{"text": "ok"}]}, "finishReason": "STOP"}],
                    "usageMetadata": {
                        "promptTokenCount": in_tok,
                        "candidatesTokenCount": 50,
                        "cachedContentTokenCount": cached_tok,
                    },
                }
            )

        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GEMINI_FAST_MODEL", None)
            os.environ.pop("GEMINI_MODEL", None)
            os.environ.pop("GEMINI_CACHE_CONTROL", None)
            ledger = Path(tmp) / "usage.jsonl"
            prov = GeminiProvider(api_key="test-key", batch_poll_interval_s=0.0, retry_base_delay_s=0.0)
            router = ModelRouter(
                provider=prov,
                tier_models={ModelTier.FAST.value: "gemini-3.8-flash"},
                usage_ledger_path=ledger,
                batch_mode=True,
            )
            large_prefix = "SYSTEM: Frozen Story Bible rule set. " * 450  # ~3,900+ est tokens

            with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
                # 1. Short prefix -> OFF
                router.call(PromptPacket("Short sys", "Scene 1", purpose="writer_scene", tier=ModelTier.WORKHORSE.value))
                # 2. One-off purpose even with large prefix -> OFF
                router.call(PromptPacket(large_prefix, "Evaluate", purpose="coverage_eval", tier=ModelTier.WORKHORSE.value))
                # 3. Cold large repeatable prefix -> writes enabled (no cacheControl)
                router.call(PromptPacket(large_prefix, "Scene 2", purpose="writer_scene", tier=ModelTier.WORKHORSE.value))
                # 4. Warm large repeatable prefix -> OFF (cache miss -> invalidates)
                router.call(PromptPacket(large_prefix, "Scene 3", purpose="writer_scene", tier=ModelTier.WORKHORSE.value))
                # 5. Re-primes after invalidation -> no cacheControl
                router.call(PromptPacket(large_prefix, "Scene 4", purpose="writer_scene", tier=ModelTier.WORKHORSE.value))
                # 6. Warm again -> OFF
                router.call(PromptPacket(large_prefix, "Scene 5", purpose="writer_scene", tier=ModelTier.WORKHORSE.value))
                # 7. Gemini 3.8 Flash -> never sets cacheControl
                router.call(PromptPacket("Short sys", "Fast", purpose="state_diff", tier=ModelTier.FAST.value))
                # 8. Batch API -> never sets cacheControl
                router.call_batch(
                    [
                        PromptPacket("Short sys", "B1", purpose="writer_scene", tier=ModelTier.WORKHORSE.value),
                        PromptPacket("Short sys", "B2", purpose="writer_scene", tier=ModelTier.WORKHORSE.value),
                    ]
                )

            self.assertEqual(sent_payloads[0].get("cacheControl"), {"mode": "OFF"})
            self.assertEqual(sent_payloads[1].get("cacheControl"), {"mode": "OFF"})
            self.assertNotIn("cacheControl", sent_payloads[2])
            self.assertEqual(sent_payloads[3].get("cacheControl"), {"mode": "OFF"})
            self.assertNotIn("cacheControl", sent_payloads[4])
            self.assertEqual(sent_payloads[5].get("cacheControl"), {"mode": "OFF"})
            self.assertNotIn("cacheControl", sent_payloads[6])
            batch_reqs = sent_payloads[7]["batch"]["inputConfig"]["requests"]["requests"]
            self.assertNotIn("cacheControl", batch_reqs[0]["request"])
            self.assertNotIn("cacheControl", batch_reqs[1]["request"])

        # HTTP 400 rejecting cacheControl retries without it and remembers unsupported model
        seen_400_payloads: list[dict] = []

        def _fake_urlopen_400(req, timeout=180):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            seen_400_payloads.append(payload)
            if len(seen_400_payloads) == 1:
                raise urllib.error.HTTPError(
                    req.full_url,
                    400,
                    "Bad Request",
                    {},
                    io.BytesIO(b'{"error": {"message": "Unknown name cacheControl"}}'),
                )
            return _FakeHTTPResp(
                {
                    "candidates": [{"content": {"parts": [{"text": "recovered"}]}, "finishReason": "STOP"}],
                    "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 10},
                }
            )

        prov2 = GeminiProvider(api_key="test-key", retry_base_delay_s=0.0)
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen_400):
            out1 = prov2.generate("gemini-4-cache-unsupported", PromptPacket("Short", "Hi", purpose="writer_scene"))
            out2 = prov2.generate("gemini-4-cache-unsupported", PromptPacket("Short", "Hi2", purpose="writer_scene"))
        self.assertEqual(out1["text"], "recovered")
        self.assertEqual(out2["text"], "recovered")
        self.assertEqual(len(seen_400_payloads), 3)
        self.assertEqual(seen_400_payloads[0].get("cacheControl"), {"mode": "OFF"})
        self.assertNotIn("cacheControl", seen_400_payloads[1])
        self.assertNotIn("cacheControl", seen_400_payloads[2])

    def test_gemini_helium_pricing_cache_control_and_default_workhorse_tier(self) -> None:
        from scripts.feature_writer.runtime.router import default_tier_models_for_provider, is_gemini_4_model, load_pricing_rates

        self.assertTrue(is_gemini_4_model("gemini-helium"))
        rates = load_pricing_rates()
        self.assertEqual(rates["gemini-helium"], (1.50, 7.50, 0.05))
        self.assertEqual(rates["gemini-helium"], (1.50, 7.50, 0.05))
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GEMINI_MODEL", None)
            self.assertEqual(default_tier_models_for_provider("gemini")[ModelTier.WORKHORSE.value], "gemini-helium")

        prov = GeminiProvider(api_key="test-key", retry_base_delay_s=0.0)
        short_payload = prov._build_generate_payload(
            PromptPacket("Short sys", "Hi", purpose="writer_scene", max_output_tokens=4096),
            model="gemini-helium",
        )
        self.assertEqual(short_payload.get("cacheControl"), {"mode": "OFF"})
        self.assertEqual(short_payload["generationConfig"]["maxOutputTokens"], 8192)

    def test_kimi_long_form_default_repeat_penalty_and_retry_override(self) -> None:
        seen_payloads: list[dict[str, Any]] = []

        class _NDJSONResp:
            def __init__(self, content: str, done_reason: str = "stop") -> None:
                self._lines = [
                    (json.dumps({"message": {"role": "assistant", "content": content}, "done": False}) + "\n").encode("utf-8"),
                    (json.dumps({"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": done_reason, "prompt_eval_count": 50, "eval_count": 20}) + "\n").encode("utf-8"),
                ]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        def _fake_urlopen(req, timeout=60):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            seen_payloads.append(payload)
            if len(seen_payloads) == 2:
                return _NDJSONResp("{bad json", done_reason="stop")
            return _NDJSONResp('{"episode_summary": "ok", "scenes": []}')

        prov = OllamaProvider(host="http://127.0.0.1:11434", api_key="k")
        router = ModelRouter(
            provider=prov,
            tier_models={
                "frontier": "kimi-k3.1-pro:cloud",
                "workhorse": "kimi-k3.1-pro:cloud",
                "fast": "kimi-k3.1-pro:cloud",
                "decision": "nimble",
            },
        )
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            router.call(
                PromptPacket("sys", "polish", purpose="showrunner_episode_polish", tier=ModelTier.FRONTIER.value, response_json=True)
            )
            router.call(
                PromptPacket("sys", "punch", purpose="episode_punchup", tier=ModelTier.FRONTIER.value, response_json=True)
            )
            router.call(
                PromptPacket("sys", "dir", purpose="director_turn", tier=ModelTier.WORKHORSE.value, response_json=True)
            )

        self.assertAlmostEqual(seen_payloads[0]["options"].get("repeat_penalty"), 1.08)
        self.assertAlmostEqual(seen_payloads[1]["options"].get("repeat_penalty"), 1.08)
        # Retry after malformed JSON escalates repeat_penalty to 1.15
        self.assertAlmostEqual(seen_payloads[2]["options"].get("repeat_penalty"), 1.15)
        # Non-long-form purpose leaves repeat_penalty unset on attempt 1
        self.assertNotIn("repeat_penalty", seen_payloads[3]["options"])

    def test_ollama_muse_glimmer_level_think_num_ctx_and_retry_floor(self) -> None:
        seen_payloads: list[dict[str, Any]] = []

        class _NDJSONResp:
            def __init__(self, content: str, done_reason: str = "stop") -> None:
                self._lines = [
                    (json.dumps({"message": {"role": "assistant", "content": content}, "done": False}) + "\n").encode("utf-8"),
                    (json.dumps({"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": done_reason, "prompt_eval_count": 30, "eval_count": 10}) + "\n").encode("utf-8"),
                ]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        def _fake_urlopen(req, timeout=60):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            seen_payloads.append(payload)
            if payload.get("model") == "muse-glimmer-1.5" and len(seen_payloads) == 4:
                return _NDJSONResp("{bad json", done_reason="stop")
            return _NDJSONResp('{"ok": true}')

        prov = OllamaProvider(host="http://127.0.0.1:11434")
        router = ModelRouter(
            provider=prov,
            tier_models={
                "frontier": "muse-glimmer-1.5",
                "workhorse": "muse-glimmer-1.5",
                "fast": "muse-glimmer-1.5",
                "decision": "nimble",
            },
        )
        with patch.dict(os.environ, {"OLLAMA_CONTEXT_LENGTH": "32768"}), patch(
            "urllib.request.urlopen", side_effect=_fake_urlopen
        ):
            # 1. want_no_think -> think="low" + num_ctx=32768
            router.call(PromptPacket("sys", "fast", purpose="state_diff", tier=ModelTier.FAST.value, response_json=True))
            # 2. FRONTIER planning -> think="high"
            router.call(PromptPacket("sys", "plan", purpose="architect_01_charter", tier=ModelTier.FRONTIER.value, response_json=True))
            # 3. WORKHORSE non-fast -> think="medium"
            router.call(PromptPacket("sys", "work", purpose="critic_note", tier=ModelTier.WORKHORSE.value, response_json=True))
            # 4. Malformed JSON on director_turn retries with num_predict >= 4096 (not shrunk to 512)
            router.call(PromptPacket("sys", "dir", purpose="director_turn", tier=ModelTier.WORKHORSE.value, response_json=True, max_output_tokens=1024))

        self.assertEqual(seen_payloads[0].get("think"), "low")
        self.assertEqual(seen_payloads[0]["options"].get("num_ctx"), 32768)
        self.assertEqual(seen_payloads[0]["options"].get("num_predict"), 4096)
        self.assertEqual(seen_payloads[1].get("think"), "high")
        self.assertEqual(seen_payloads[2].get("think"), "medium")
        self.assertGreaterEqual(seen_payloads[4]["options"].get("num_predict", 0), 4096)

    def test_pricing_json_has_no_duplicate_keys_and_distinct_gemini_rates(self) -> None:
        from collections import Counter
        from scripts.feature_writer.runtime.router import _DEFAULT_RATES_PER_1M, load_pricing_rates

        pricing_path = Path(__file__).resolve().parents[3] / "pricing.json"
        duplicates: list[dict[str, int]] = []

        def _check_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
            counts = Counter(k for k, _ in pairs)
            dups = {k: v for k, v in counts.items() if v > 1}
            if dups:
                duplicates.append(dups)
            return dict(pairs)

        json.loads(pricing_path.read_text(encoding="utf-8"), object_pairs_hook=_check_pairs)
        self.assertEqual(duplicates, [], f"Duplicate keys found in pricing.json: {duplicates}")
        self.assertEqual(_DEFAULT_RATES_PER_1M["gemini-helium"], (1.50, 7.50, 0.05))
        self.assertEqual(_DEFAULT_RATES_PER_1M["gemini-4-hydrogen"], (1.50, 7.50, 0.05))
        self.assertEqual(_DEFAULT_RATES_PER_1M["gemini-3.5-flash-lite"], (0.30, 2.50, 0.10))
        rates = load_pricing_rates(pricing_path)
        self.assertEqual(rates["gemini-helium"], (1.50, 7.50, 0.05))
        self.assertEqual(rates["gemini-4-hydrogen"], (1.50, 7.50, 0.05))
        self.assertEqual(rates["gemini-3.5-flash-lite"], (0.30, 2.50, 0.10))

    def test_gemini4_uses_thinking_level_and_falls_back_on_400(self) -> None:
        prov = GeminiProvider(api_key="test-key", retry_base_delay_s=0.0)

        p_low = prov._build_generate_payload(
            PromptPacket("sys", "u", purpose="pitch_convert", thinking_budget=1024),
            model="gemini-4-neon",
        )
        p_med = prov._build_generate_payload(
            PromptPacket("sys", "u", purpose="pitch_prose", thinking_budget=4096),
            model="gemini-4-neon",
        )
        p_high = prov._build_generate_payload(
            PromptPacket("sys", "u", purpose="pitch_prose", thinking_budget=8192),
            model="gemini-4-neon",
        )
        p_min_clamp = prov._build_generate_payload(
            PromptPacket("sys", "u", purpose="pitch_prose", metadata={"thinking_level": "minimal"}),
            model="gemini-4-neon",
        )
        p_helium = prov._build_generate_payload(
            PromptPacket("sys", "u", purpose="pitch_convert", thinking_budget=1024),
            model="gemini-helium",
        )

        self.assertEqual(p_low["generationConfig"]["thinkingConfig"], {"thinkingLevel": "LOW"})
        self.assertEqual(p_low["generationConfig"]["maxOutputTokens"], 8192)
        self.assertEqual(p_med["generationConfig"]["thinkingConfig"], {"thinkingLevel": "MEDIUM"})
        self.assertEqual(p_med["generationConfig"]["maxOutputTokens"], 16384)
        self.assertEqual(p_high["generationConfig"]["thinkingConfig"], {"thinkingLevel": "HIGH"})
        self.assertEqual(p_high["generationConfig"]["maxOutputTokens"], 20480)
        self.assertEqual(p_min_clamp["generationConfig"]["thinkingConfig"], {"thinkingLevel": "LOW"})
        self.assertEqual(p_min_clamp["generationConfig"]["maxOutputTokens"], 8192)
        self.assertEqual(p_helium["generationConfig"]["thinkingConfig"], {"thinkingBudget": 1024})
        self.assertEqual(p_helium["generationConfig"]["maxOutputTokens"], 5120)

        seen_payloads: list[dict[str, Any]] = []

        class _FakeHTTPResp:
            def __init__(self, body: dict[str, Any]) -> None:
                self._raw = json.dumps(body).encode("utf-8")

            def read(self) -> bytes:
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        def _reject_thinking_level(req, timeout=180):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            seen_payloads.append(payload)
            if "thinkingLevel" in ((payload.get("generationConfig") or {}).get("thinkingConfig") or {}):
                raise urllib.error.HTTPError(
                    req.full_url,
                    400,
                    "Bad Request",
                    {},
                    io.BytesIO(b'{"error": {"message": "Unknown name thinkingLevel"}}'),
                )
            return _FakeHTTPResp(
                {
                    "candidates": [{"content": {"parts": [{"text": "ok"}]}, "finishReason": "STOP"}],
                    "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 10},
                }
            )

        with patch("urllib.request.urlopen", side_effect=_reject_thinking_level):
            res1 = prov.generate(
                "gemini-4-level-unsupported",
                PromptPacket("sys", "u1", purpose="pitch_prose", thinking_budget=4096),
            )
            res2 = prov.generate(
                "gemini-4-level-unsupported",
                PromptPacket("sys", "u2", purpose="pitch_prose", thinking_budget=4096),
            )
        self.assertEqual(res1["text"], "ok")
        self.assertEqual(res2["text"], "ok")
        self.assertEqual(len(seen_payloads), 3)
        self.assertEqual(seen_payloads[0]["generationConfig"]["thinkingConfig"], {"thinkingLevel": "MEDIUM"})
        self.assertEqual(seen_payloads[1]["generationConfig"]["thinkingConfig"], {"thinkingBudget": 4096})
        self.assertEqual(seen_payloads[2]["generationConfig"]["thinkingConfig"], {"thinkingBudget": 4096})

    def test_call_batch_retries_truncated_non_json_item_sync_and_batch_api(self) -> None:
        class _FakeHTTPResp:
            def __init__(self, body: dict[str, Any]) -> None:
                self._raw = json.dumps(body).encode("utf-8")

            def read(self) -> bytes:
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        # 1) Sync mode: item 2 hits MAX_TOKENS from thoughts; only item 2 is retried
        sync_calls: list[dict[str, Any]] = []

        def _fake_sync(req, timeout=180):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            sync_calls.append(payload)
            user_text = payload["contents"][0]["parts"][0]["text"]
            is_retry = (payload["generationConfig"].get("thinkingConfig") or {}).get("thinkingLevel") == "LOW"
            if user_text == "p2" and not is_retry:
                return _FakeHTTPResp(
                    {
                        "candidates": [{"content": {"parts": [{"text": "Truncated stub"}]}, "finishReason": "MAX_TOKENS"}],
                        "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 29, "thoughtsTokenCount": 8163},
                    }
                )
            return _FakeHTTPResp(
                {
                    "candidates": [{"content": {"parts": [{"text": f"Full {user_text}"}]}, "finishReason": "STOP"}],
                    "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 400, "thoughtsTokenCount": 100},
                }
            )

        sync_router = ModelRouter(
            provider=GeminiProvider(api_key="test-key", batch_poll_interval_s=0.0, retry_base_delay_s=0.0),
            tier_models={ModelTier.FRONTIER.value: "gemini-4-neon"},
            batch_mode=False,
        )
        pkts = [
            PromptPacket("sys", "p1", purpose="pitch_prose", tier=ModelTier.FRONTIER.value, max_output_tokens=4096),
            PromptPacket("sys", "p2", purpose="pitch_prose", tier=ModelTier.FRONTIER.value, max_output_tokens=4096),
        ]
        with patch("urllib.request.urlopen", side_effect=_fake_sync):
            sync_resps = sync_router.call_batch(pkts)
        self.assertEqual([r.text for r in sync_resps], ["Full p1", "Full p2"])
        self.assertEqual([r.finish_reason for r in sync_resps], ["STOP", "STOP"])
        self.assertEqual(len(sync_calls), 3)
        self.assertEqual(sync_calls[2]["generationConfig"]["thinkingConfig"], {"thinkingLevel": "LOW"})

        # 2) Batch API mode: item 2 hits MAX_TOKENS in batch response; only item 2 retries via sync generate
        batch_calls: list[tuple[str, dict[str, Any]]] = []

        def _fake_batch(req, timeout=180):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            batch_calls.append((req.full_url, payload))
            if ":batchGenerateContent" in req.full_url:
                return _FakeHTTPResp(
                    {
                        "name": "batches/b_trunc",
                        "done": True,
                        "metadata": {"state": "BATCH_STATE_SUCCEEDED"},
                        "response": {
                            "inlinedResponses": {
                                "inlinedResponses": [
                                    {
                                        "response": {
                                            "candidates": [{"content": {"parts": [{"text": "Batch ok 1"}]}, "finishReason": "STOP"}],
                                            "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 350},
                                        }
                                    },
                                    {
                                        "response": {
                                            "candidates": [{"content": {"parts": [{"text": "Batch trunc 2"}]}, "finishReason": "MAX_TOKENS"}],
                                            "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 29, "thoughtsTokenCount": 8163},
                                        }
                                    },
                                ]
                            }
                        },
                    }
                )
            return _FakeHTTPResp(
                {
                    "candidates": [{"content": {"parts": [{"text": "Batch recovered 2"}]}, "finishReason": "STOP"}],
                    "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 420, "thoughtsTokenCount": 120},
                }
            )

        batch_router = ModelRouter(
            provider=GeminiProvider(api_key="test-key", batch_poll_interval_s=0.0, retry_base_delay_s=0.0),
            tier_models={ModelTier.FRONTIER.value: "gemini-4-neon"},
            batch_mode=True,
        )
        with patch("urllib.request.urlopen", side_effect=_fake_batch):
            batch_resps = batch_router.call_batch(pkts)
        self.assertEqual([r.text for r in batch_resps], ["Batch ok 1", "Batch recovered 2"])
        self.assertEqual([r.finish_reason for r in batch_resps], ["STOP", "STOP"])
        self.assertEqual(len(batch_calls), 2)
        self.assertIn(":batchGenerateContent", batch_calls[0][0])
        self.assertIn(":generateContent", batch_calls[1][0])
        self.assertEqual(batch_calls[1][1]["generationConfig"]["thinkingConfig"], {"thinkingLevel": "LOW"})

    def test_call_batch_max_sync_workers_runs_concurrently_and_primes_cache_first(self) -> None:
        import threading
        import time

        class _FakeHTTPResp:
            def __init__(self, body: dict[str, Any]) -> None:
                self._raw = json.dumps(body).encode("utf-8")

            def read(self) -> bytes:
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        lock = threading.Lock()
        state = {"active": 0, "max_active": 0, "order": []}
        seen_cache_ctrl: dict[str, Any] = {}

        def _fake_urlopen(req, timeout=180):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            tag = payload["contents"][0]["parts"][0]["text"]
            with lock:
                state["active"] += 1
                state["max_active"] = max(state["max_active"], state["active"])
                state["order"].append(tag)
                seen_cache_ctrl[tag] = payload.get("cacheControl")
            try:
                time.sleep(0.05)
            finally:
                with lock:
                    state["active"] -= 1
            return _FakeHTTPResp(
                {
                    "candidates": [{"content": {"parts": [{"text": f"out:{tag}"}]}, "finishReason": "STOP"}],
                    "usageMetadata": {"promptTokenCount": 4000, "candidatesTokenCount": 50},
                }
            )

        large_prefix = "SYSTEM: Frozen Story Bible rule set. " * 450  # >= 3500 approx tokens
        router = ModelRouter(
            provider=GeminiProvider(api_key="test-key", retry_base_delay_s=0.0),
            tier_models={ModelTier.WORKHORSE.value: "gemini-helium"},
            batch_mode=False,
        )
        pkts = [PromptPacket(large_prefix, f"item_{i}", purpose="writer_scene") for i in range(4)]
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            resps = router.call_batch(pkts, max_sync_workers=4)

        self.assertEqual([r.text for r in resps], ["out:item_0", "out:item_1", "out:item_2", "out:item_3"])
        self.assertEqual(state["order"][0], "item_0")
        self.assertIsNone(seen_cache_ctrl["item_0"])
        self.assertEqual(seen_cache_ctrl["item_1"], {"mode": "OFF"})
        self.assertEqual(seen_cache_ctrl["item_2"], {"mode": "OFF"})
        self.assertEqual(seen_cache_ctrl["item_3"], {"mode": "OFF"})
        self.assertGreaterEqual(state["max_active"], 2)

    def test_ollama_embed_recovers_from_batch_eof_via_per_item_cpu(self) -> None:
        ol = OllamaProvider(
            host="http://127.0.0.1:11434",
            embedding_model="embeddinggemma-2",
            retry_base_delay_s=0.0,
        )
        seen_payloads: list[dict[str, Any]] = []

        class _FakeHTTPResp:
            def __init__(self, body: dict[str, Any]) -> None:
                self._raw = json.dumps(body).encode("utf-8")

            def read(self) -> bytes:
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        def _fake_urlopen(req, timeout=60):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            seen_payloads.append(payload)
            if isinstance(payload.get("input"), list):
                raise urllib.error.HTTPError(
                    req.full_url,
                    400,
                    "Bad Request",
                    {},
                    io.BytesIO(
                        b'{"error":"do embedding request: Post \\"http://127.0.0.1:35869/v1/embeddings\\": EOF"}'
                    ),
                )
            val = 1.0 if payload["input"] == "First" else 2.0
            return _FakeHTTPResp({"model": "embeddinggemma-2", "embeddings": [[val, 0.5]]})

        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            vecs1 = ol.embed(["First", "Second"])
            vecs2 = ol.embed(["First"])

        self.assertEqual(vecs1, [[1.0, 0.5], [2.0, 0.5]])
        self.assertEqual(vecs2, [[1.0, 0.5]])
        self.assertTrue(ol._embed_use_cpu)
        # Call 1 fails batch, calls 2-3 run per-item CPU, call 4 skips batch and goes straight to per-item CPU
        self.assertEqual(len(seen_payloads), 4)
        self.assertIsInstance(seen_payloads[0]["input"], list)
        for cpu_payload in seen_payloads[1:]:
            self.assertIsInstance(cpu_payload["input"], str)
            self.assertEqual(cpu_payload.get("truncate"), True)
            self.assertEqual(cpu_payload.get("options"), {"num_gpu": 0})

    def test_ollama_embed_falls_back_to_hash_when_daemon_embed_fails(self) -> None:
        from scripts.feature_writer.runtime.router import _hash_ngram_embedding

        ol = OllamaProvider(
            host="http://127.0.0.1:11434",
            embedding_model="embeddinggemma-2",
            retry_base_delay_s=0.0,
        )

        def _always_eof(req, timeout=60):
            del timeout
            raise urllib.error.HTTPError(
                req.full_url,
                400,
                "Bad Request",
                {},
                io.BytesIO(
                    b'{"error":"do embedding request: Post \\"http://127.0.0.1:35869/v1/embeddings\\": EOF"}'
                ),
            )

        texts = ["Alpha concept pitch", "Beta concept pitch", "Gamma concept pitch"]
        with patch("urllib.request.urlopen", side_effect=_always_eof):
            vecs = ol.embed(texts)

        self.assertEqual(len(vecs), 3)
        self.assertEqual(vecs, [_hash_ngram_embedding(t) for t in texts])
        self.assertFalse(ol._embed_use_cpu)

    def test_ollama_small_thought_blip_on_stop_does_not_mark_always_thinking(self) -> None:
        seen_payloads: list[dict[str, Any]] = []

        class _NDJSONResp:
            def __init__(self, content: str, thinking: str, done_reason: str = "stop") -> None:
                self._lines = [
                    (
                        json.dumps(
                            {
                                "message": {"role": "assistant", "content": content, "thinking": thinking},
                                "done": False,
                            }
                        )
                        + "\n"
                    ).encode("utf-8"),
                    (
                        json.dumps(
                            {
                                "message": {"role": "assistant", "content": ""},
                                "done": True,
                                "done_reason": done_reason,
                                "prompt_eval_count": 30,
                                "eval_count": 120,
                            }
                        )
                        + "\n"
                    ).encode("utf-8"),
                ]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        call_idx = {"n": 0}
        small_blip = "a" * 392  # ~98 approx thought tokens
        large_runaway = "r" * 2200  # ~550 approx thought tokens (>= 512)

        def _fake_urlopen(req, timeout=60):
            del timeout
            seen_payloads.append(json.loads(req.data.decode("utf-8")))
            call_idx["n"] += 1
            if call_idx["n"] == 1:
                return _NDJSONResp('{"action": "glances", "utterance": "Fine."}', small_blip, done_reason="stop")
            if call_idx["n"] == 2:
                return _NDJSONResp('{"action": "waits", "utterance": "Sure."}', "", done_reason="stop")
            if call_idx["n"] == 3:
                return _NDJSONResp('{"action": "smiles", "utterance": "Agreed."}', large_runaway, done_reason="stop")
            return _NDJSONResp('{"action": "stands", "utterance": "Done."}', "", done_reason="stop")

        prov = OllamaProvider(host="https://ollama.com", api_key="test-key")
        router = ModelRouter(
            provider=prov,
            tier_models={t.value: "glm-5.4:cloud" for t in ModelTier},
        )
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            for i in range(2):
                router.call(
                    PromptPacket(
                        "sys",
                        f"turn {i}",
                        purpose="actor_turn",
                        tier=ModelTier.FRONTIER.value,
                        response_json=True,
                        max_output_tokens=1536,
                    )
                )
            self.assertNotIn("glm-5.4", prov._always_think_models)
            self.assertEqual(seen_payloads[0].get("think"), False)
            self.assertEqual(seen_payloads[0]["options"].get("num_predict"), 1536)
            self.assertEqual(seen_payloads[1].get("think"), False)
            self.assertEqual(seen_payloads[1]["options"].get("num_predict"), 1536)

            for i in range(2, 4):
                router.call(
                    PromptPacket(
                        "sys",
                        f"turn {i}",
                        purpose="actor_turn",
                        tier=ModelTier.FRONTIER.value,
                        response_json=True,
                        max_output_tokens=1536,
                    )
                )

        self.assertIn("glm-5.4", prov._always_think_models)
        self.assertEqual(seen_payloads[2].get("think"), False)
        self.assertEqual(seen_payloads[3].get("think"), "low")
        self.assertGreaterEqual(seen_payloads[3]["options"].get("num_predict", 0), 4096)

    def test_ollama_coverage_eval_and_punchup_disable_unbounded_thinking(self) -> None:
        seen_payloads: list[dict[str, Any]] = []

        class _NDJSONResp:
            def __init__(self, content: str) -> None:
                self._lines = [
                    (
                        json.dumps(
                            {
                                "message": {"role": "assistant", "content": content},
                                "done": False,
                            }
                        )
                        + "\n"
                    ).encode("utf-8"),
                    (
                        json.dumps(
                            {
                                "message": {"role": "assistant", "content": ""},
                                "done": True,
                                "done_reason": "stop",
                                "prompt_eval_count": 50,
                                "eval_count": 40,
                            }
                        )
                        + "\n"
                    ).encode("utf-8"),
                ]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        def _fake_urlopen(req, timeout=60):
            del timeout
            seen_payloads.append(json.loads(req.data.decode("utf-8")))
            return _NDJSONResp('{"ok": true}')

        prov = OllamaProvider(host="https://ollama.com", api_key="test-key")
        router = ModelRouter(
            provider=prov,
            tier_models={t.value: "kimi-k3.1-pro:cloud" for t in ModelTier},
        )
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            router.call(
                PromptPacket(
                    "sys",
                    "eval",
                    purpose="coverage_eval",
                    tier=ModelTier.WORKHORSE.value,
                    response_json=True,
                    max_output_tokens=8192,
                    thinking_budget=2048,
                )
            )
            router.call(
                PromptPacket(
                    "sys",
                    "pair",
                    purpose="coverage_pairwise",
                    tier=ModelTier.WORKHORSE.value,
                    response_json=True,
                )
            )
            router.call(
                PromptPacket(
                    "sys",
                    "punch",
                    purpose="episode_punchup",
                    tier=ModelTier.FRONTIER.value,
                    response_json=True,
                )
            )

        self.assertEqual(len(seen_payloads), 3)
        for payload in seen_payloads:
            self.assertIs(payload.get("think"), False)

    def test_ollama_caches_json_thought_exhaustion_per_purpose(self) -> None:
        seen_payloads: list[dict[str, Any]] = []

        class _NDJSONResp:
            def __init__(self, content: str, thinking: str, done_reason: str = "stop", eval_count: int = 80) -> None:
                self._lines = [
                    (
                        json.dumps(
                            {
                                "message": {"role": "assistant", "content": content, "thinking": thinking},
                                "done": False,
                            }
                        )
                        + "\n"
                    ).encode("utf-8"),
                    (
                        json.dumps(
                            {
                                "message": {"role": "assistant", "content": ""},
                                "done": True,
                                "done_reason": done_reason,
                                "prompt_eval_count": 500,
                                "eval_count": eval_count,
                            }
                        )
                        + "\n"
                    ).encode("utf-8"),
                ]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        call_idx = {"n": 0}
        heavy_thought = "reasoning step " * 1200  # ~4500 approx thought tokens (>= 50% of 8192)

        def _fake_urlopen(req, timeout=60):
            del timeout
            seen_payloads.append(json.loads(req.data.decode("utf-8")))
            call_idx["n"] += 1
            if call_idx["n"] == 1:
                return _NDJSONResp('{"beat_cards": [{"scene_id": "E06_C01"', heavy_thought, done_reason="length", eval_count=8192)
            return _NDJSONResp('{"beat_cards": [{"scene_id": "E06_C01"}]}', "", done_reason="stop", eval_count=120)

        prov = OllamaProvider(host="https://ollama.com", api_key="test-key")
        model = "kimi-k3.1-pro:cloud"
        router = ModelRouter(
            provider=prov,
            tier_models={t.value: model for t in ModelTier},
        )
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            r1 = router.call(
                PromptPacket(
                    "sys",
                    "generate beats 1",
                    purpose="architect_06_beats",
                    tier=ModelTier.FRONTIER.value,
                    response_json=True,
                    max_output_tokens=8192,
                )
            )
            r2 = router.call(
                PromptPacket(
                    "sys",
                    "generate beats 2",
                    purpose="architect_06_beats",
                    tier=ModelTier.FRONTIER.value,
                    response_json=True,
                    max_output_tokens=8192,
                )
            )

        self.assertEqual(r1.raw_json, {"beat_cards": [{"scene_id": "E06_C01"}]})
        self.assertEqual(r2.raw_json, {"beat_cards": [{"scene_id": "E06_C01"}]})
        self.assertEqual(len(seen_payloads), 3)
        self.assertNotIn("think", seen_payloads[0])
        self.assertIs(seen_payloads[1].get("think"), False)
        self.assertEqual(seen_payloads[1]["options"].get("num_predict"), 16384)
        self.assertEqual(router._force_no_think_purposes.get((model, "architect_06_beats")), 16384)
        self.assertIs(seen_payloads[2].get("think"), False)
        self.assertEqual(seen_payloads[2]["options"].get("num_predict"), 16384)

    def test_ollama_kimi_leaked_prose_length_then_stop_recovers_at_temp_zero(self) -> None:
        seen_payloads: list[dict[str, Any]] = []

        class _NDJSONResp:
            def __init__(self, content: str, done_reason: str = "stop", eval_count: int = 80) -> None:
                self._lines = [
                    (
                        json.dumps(
                            {
                                "message": {"role": "assistant", "content": content},
                                "done": False,
                            }
                        )
                        + "\n"
                    ).encode("utf-8"),
                    (
                        json.dumps(
                            {
                                "message": {"role": "assistant", "content": ""},
                                "done": True,
                                "done_reason": done_reason,
                                "prompt_eval_count": 12000,
                                "eval_count": eval_count,
                            }
                        )
                        + "\n"
                    ).encode("utf-8"),
                ]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        call_idx = {"n": 0}

        def _fake_urlopen(req, timeout=60):
            del timeout
            seen_payloads.append(json.loads(req.data.decode("utf-8")))
            call_idx["n"] += 1
            if call_idx["n"] == 1:
                return _NDJSONResp(
                    "Let me review the five scenes carefully before rewriting...",
                    done_reason="length",
                    eval_count=16384,
                )
            if call_idx["n"] == 2:
                return _NDJSONResp(
                    "I'll keep the five-scene structure and existing prop custody intact, tighten the evidence and clock logic.",
                    done_reason="stop",
                    eval_count=4194,
                )
            return _NDJSONResp('{"episode_summary": "Tightened.", "scenes": []}', done_reason="stop", eval_count=60)

        prov = OllamaProvider(host="https://ollama.com", api_key="test-key")
        router = ModelRouter(
            provider=prov,
            tier_models={t.value: "kimi-k3.1-pro:cloud" for t in ModelTier},
        )
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            resp = router.call(
                PromptPacket(
                    "sys",
                    "polish ep 5",
                    purpose="showrunner_episode_polish",
                    tier=ModelTier.FRONTIER.value,
                    response_json=True,
                    temperature=0.45,
                    max_output_tokens=16384,
                )
            )

        self.assertEqual(resp.raw_json, {"episode_summary": "Tightened.", "scenes": []})
        self.assertEqual(len(seen_payloads), 3)
        self.assertIs(seen_payloads[0].get("think"), False)
        self.assertAlmostEqual(seen_payloads[0]["options"].get("repeat_penalty"), 1.08)
        self.assertIs(seen_payloads[1].get("think"), False)
        self.assertLessEqual(seen_payloads[1]["options"].get("temperature"), 0.2)
        self.assertEqual(seen_payloads[1]["options"].get("num_predict"), 16384)
        self.assertIn("Do not include any preamble", seen_payloads[1]["messages"][-1]["content"])
        self.assertIs(seen_payloads[2].get("think"), False)
        self.assertEqual(seen_payloads[2]["options"].get("temperature"), 0.0)
        self.assertAlmostEqual(seen_payloads[2]["options"].get("repeat_penalty"), 1.15)

    def test_ollama_truncated_json_then_prose_stop_triggers_final_recovery(self) -> None:
        seen_payloads: list[dict[str, Any]] = []

        class _NDJSONResp:
            def __init__(self, content: str, done_reason: str = "stop", eval_count: int = 80) -> None:
                self._lines = [
                    (
                        json.dumps(
                            {
                                "message": {"role": "assistant", "content": content},
                                "done": False,
                            }
                        )
                        + "\n"
                    ).encode("utf-8"),
                    (
                        json.dumps(
                            {
                                "message": {"role": "assistant", "content": ""},
                                "done": True,
                                "done_reason": done_reason,
                                "prompt_eval_count": 8000,
                                "eval_count": eval_count,
                            }
                        )
                        + "\n"
                    ).encode("utf-8"),
                ]

            def __iter__(self):
                return iter(self._lines)

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        call_idx = {"n": 0}

        def _fake_urlopen(req, timeout=60):
            del timeout
            seen_payloads.append(json.loads(req.data.decode("utf-8")))
            call_idx["n"] += 1
            if call_idx["n"] == 1:
                return _NDJSONResp('{"episode_summary": "cut off', done_reason="length", eval_count=16384)
            if call_idx["n"] == 2:
                return _NDJSONResp(
                    "I'll keep the five-scene structure and tighten the evidence logic.",
                    done_reason="stop",
                    eval_count=320,
                )
            return _NDJSONResp('{"episode_summary": "Recovered.", "scenes": []}', done_reason="stop", eval_count=60)

        prov = OllamaProvider(host="https://ollama.com", api_key="test-key")
        router = ModelRouter(
            provider=prov,
            tier_models={t.value: "kimi-k3.1-pro:cloud" for t in ModelTier},
        )
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            resp = router.call(
                PromptPacket(
                    "sys",
                    "polish ep 5",
                    purpose="showrunner_episode_polish",
                    tier=ModelTier.FRONTIER.value,
                    response_json=True,
                    temperature=0.45,
                    max_output_tokens=16384,
                )
            )

        self.assertEqual(resp.raw_json, {"episode_summary": "Recovered.", "scenes": []})
        self.assertEqual(len(seen_payloads), 3)
        self.assertEqual(seen_payloads[2]["options"].get("temperature"), 0.0)
        self.assertIs(seen_payloads[2].get("think"), False)

    def test_finalize_extracts_json_after_bracketed_prose_preamble(self) -> None:
        raw_text = (
            "Reviewing notes for [E05_C01] and [season_audit/prop_custody] before emitting:\n"
            '{"episode_summary": "ok", "scenes": []}'
        )
        fenced_text = (
            "Reviewing notes for [E05_C01] and [season_audit/prop_custody]:\n"
            "```json\n"
            '{"episode_summary": "ok", "scenes": [],}\n'
            "```\n"
            "Done."
        )
        for sample in (raw_text, fenced_text):
            prov = MockProvider(
                handlers={
                    "showrunner_episode_polish": lambda _m, _p, txt=sample: {
                        "text": txt,
                        "finish_reason": "stop",
                        "input_tokens": 20,
                        "output_tokens": 30,
                    }
                }
            )
            router = ModelRouter(provider=prov, tier_models={t.value: "kimi-k3.1-pro:cloud" for t in ModelTier})
            resp = router.call(PromptPacket("sys", "polish", purpose="showrunner_episode_polish", response_json=True))
            self.assertEqual(resp.raw_json, {"episode_summary": "ok", "scenes": []})
            self.assertEqual(len(prov.calls), 1)


if __name__ == "__main__":
    unittest.main()
