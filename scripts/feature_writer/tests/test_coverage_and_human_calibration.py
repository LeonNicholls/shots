"""Tests for Cross-Family Coverage Panel (A/B+B/A swap) and Dual Human Calibration."""

from __future__ import annotations

import json
import unittest

from scripts.feature_writer.runtime.router import MockProvider, ModelRouter
from scripts.feature_writer.verify.coverage_panel import (
    CrossFamilyCoveragePanel,
    CrossFamilyViolationError,
)
from scripts.feature_writer.verify.human_coverage import (
    HumanCoverageReport,
    HumanDefect,
    triangulate_human_coverage,
)


class TestCoverageAndHumanCalibration(unittest.TestCase):
    def test_cross_family_blocks_same_family_judge(self) -> None:
        with self.assertRaises(CrossFamilyViolationError):
            CrossFamilyCoveragePanel(
                "gemini",
                {
                    "gemini": ModelRouter(provider=MockProvider()),
                    "openai": ModelRouter(provider=MockProvider()),
                },
            )

    def test_coverage_eval_and_position_bias_neutralization(self) -> None:
        # Judge 1 always picks slot 1 ("FIRST") regardless of AB vs BA -> position bias detected -> tie
        r_biased = ModelRouter(provider=MockProvider())

        # Judge 2 consistently prefers Draft B ("SECOND" in AB, "FIRST" in BA)
        def prefer_b_handler(_model, pkt):
            ordering = pkt.metadata.get("ordering")
            pick = "SECOND" if ordering == "AB" else "FIRST"
            return {
                "text": json.dumps({"winner": pick, "rationale": "Draft B has sharper subtext."}),
                "input_tokens": 30,
                "output_tokens": 15,
            }

        r_fair = ModelRouter(provider=MockProvider(handlers={"coverage_pairwise": prefer_b_handler}))
        panel = CrossFamilyCoveragePanel("gemini", {"openai": r_biased, "anthropic": r_fair})

        eval_res = panel.evaluate_draft("INT. VAULT - NIGHT\n\nMARA\nCheck line four again.\n")
        self.assertTrue(eval_res["passed"])
        self.assertEqual(eval_res["consensus_verdict"], "High Consider")

        pw = panel.compare_drafts_pairwise("Draft A text", "Draft B text")
        self.assertTrue(pw.position_bias_detected)
        self.assertEqual(pw.winner, "B")
        votes_by_fam = {v["judge_family"]: v for v in pw.judge_votes}
        self.assertTrue(votes_by_fam["openai"]["position_biased"])
        self.assertEqual(votes_by_fam["openai"]["resolved_vote"], "tie")
        self.assertEqual(votes_by_fam["anthropic"]["resolved_vote"], "B")

    def test_dual_human_triangulation_filters_single_reader_noise(self) -> None:
        r1 = HumanCoverageReport(
            reader_id="reader_a",
            vendor="coverage_ink",
            draft_version="draft_3",
            verdict="Pass",
            defects=[
                HumanDefect("pacing", "ACT2_SAG", "S022", "Middle sequence stalls for 6 pages."),
                HumanDefect("taste", "UNLIKABLE_LEAD", "S003", "Protagonist is abrasive."),
            ],
        )
        with self.assertRaises(ValueError):
            triangulate_human_coverage([r1])

        r2 = HumanCoverageReport(
            reader_id="reader_b",
            vendor="screenplay_readers",
            draft_version="draft_3",
            verdict="High Consider",
            defects=[
                HumanDefect("pacing", "ACT2_SAG", "S022", "Act II midpoint drag."),
                HumanDefect("dialogue", "ON_THE_NOSE", "S040", "Too explicit in scene 40."),
            ],
        )
        tri = triangulate_human_coverage([r1, r2])
        self.assertTrue(tri["high_reader_variance"])
        self.assertEqual(len(tri["admitted_defects"]), 1)
        self.assertEqual(tri["admitted_defects"][0]["code"], "ACT2_SAG")
        self.assertEqual(tri["admitted_defects"][0]["corroboration_count"], 2)
        self.assertEqual(len(tri["uncorroborated_defects"]), 2)

    def test_coverage_prompt_clarifies_pass_is_reject_and_normalizes_parenthetical(self) -> None:
        seen_prompts: list[str] = []

        def _paren_judge(_model, pkt):
            seen_prompts.append(pkt.stable_prefix)
            return {
                "text": json.dumps(
                    {
                        "quoted_evidence": ["MARA\nCheck the checksum."],
                        "cot_diagnostics": "Strong escalation and concrete props.",
                        "verdict": "High Consider (strong draft)",
                    }
                ),
                "input_tokens": 40,
                "output_tokens": 30,
            }

        panel = CrossFamilyCoveragePanel(
            "ollama:mistral",
            {"ollama:deepseek": ModelRouter(provider=MockProvider(handlers={"coverage_eval": _paren_judge}))},
        )
        res = panel.evaluate_draft("INT. LAB - NIGHT\n\nMARA\nCheck the checksum.\n")
        self.assertTrue(res["passed"])
        self.assertEqual(res["consensus_verdict"], "High Consider")
        self.assertIn("Pass (REJECT", seen_prompts[0])

        def _bad_numeric_judge(_model, _pkt):
            return {
                "text": json.dumps(
                    {
                        "quoted_evidence": ["MARA\nCheck the checksum."],
                        "cot_diagnostics": "Pretty good.",
                        "verdict": "8/10",
                    }
                ),
                "input_tokens": 20,
                "output_tokens": 15,
            }

        bad_panel = CrossFamilyCoveragePanel(
            "ollama:mistral",
            {"ollama:deepseek": ModelRouter(provider=MockProvider(handlers={"coverage_eval": _bad_numeric_judge}))},
        )
        with self.assertRaises(ValueError):
            bad_panel.evaluate_draft("INT. LAB - NIGHT\n\nMARA\nCheck the checksum.\n")

    def test_gemini_thinking_starvation_recovery_ollama_polish_no_think_and_resume_checkpoints(self) -> None:
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        from scripts.feature_writer.runtime.router import (
            GeminiProvider,
            ModelTier,
            OllamaProvider,
            PromptPacket,
        )
        from scripts.feature_writer.runtime.store import ProjectStore

        # 1) Reproduce exact log.txt crash: gemini-4-neon on coverage_eval exhausts MAX_TOKENS in thoughts
        #    unless thinkingBudget is capped on coverage_eval AND GeminiProvider honors force_no_think on retry.
        gemini_payloads: list[dict] = []

        class _FakeGeminiResp:
            def __init__(self, body: dict) -> None:
                self._raw = json.dumps(body).encode("utf-8")

            def read(self) -> bytes:
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        def _fake_gemini_urlopen(req, timeout=180):
            del timeout
            payload = json.loads(req.data.decode("utf-8"))
            gemini_payloads.append(payload)
            gen_cfg = payload.get("generationConfig") or {}
            think_budget = (gen_cfg.get("thinkingConfig") or {}).get("thinkingBudget")
            # Simulate attempt 1 starving even a 2048 budget to verify Gemini force_no_think retry recovery too
            if len(gemini_payloads) == 1:
                return _FakeGeminiResp(
                    {
                        "candidates": [{"content": {"parts": []}, "finishReason": "MAX_TOKENS"}],
                        "usageMetadata": {
                            "promptTokenCount": 27000,
                            "candidatesTokenCount": 0,
                            "thoughtsTokenCount": 8192,
                        },
                    }
                )
            if think_budget is None or int(think_budget) > 1024:
                return _FakeGeminiResp(
                    {
                        "candidates": [
                            {
                                "content": {"parts": [{"text": '{"quoted_evidence": ["E01_C01 — unterminated'}]},
                                "finishReason": "MAX_TOKENS",
                            }
                        ],
                        "usageMetadata": {
                            "promptTokenCount": 27000,
                            "candidatesTokenCount": 329,
                            "thoughtsTokenCount": 11959,
                        },
                    }
                )
            return _FakeGeminiResp(
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "text": json.dumps(
                                            {
                                                "quoted_evidence": ["BENNETT: Two degrees warm. Fix it."],
                                                "cot_diagnostics": "Sharp power dynamics and tactile business.",
                                                "verdict": "High Consider",
                                            }
                                        )
                                    }
                                ]
                            },
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {
                        "promptTokenCount": 27000,
                        "candidatesTokenCount": 220,
                        "thoughtsTokenCount": int(think_budget),
                    },
                }
            )

        gem_prov = GeminiProvider(api_key="fake-key", retry_base_delay_s=0.0)
        gem_router = ModelRouter(
            provider=gem_prov,
            tier_models={t.value: "gemini-4-neon" for t in ModelTier},
        )
        panel = CrossFamilyCoveragePanel("ollama:kimi", {"gemini": gem_router})
        with patch("urllib.request.urlopen", side_effect=_fake_gemini_urlopen):
            cov_res = panel.evaluate_draft("INT. PENTHOUSE - NIGHT\n\nBENNETT\nTwo degrees warm. Fix it.\n")

        self.assertTrue(cov_res["passed"])
        self.assertEqual(cov_res["consensus_verdict"], "High Consider")
        # Attempt 1 on coverage_eval already caps thinkingBudget <= 2048 and maxOutputTokens >= 8192
        first_cfg = gemini_payloads[0]["generationConfig"]
        self.assertLessEqual(first_cfg["thinkingConfig"]["thinkingBudget"], 2048)
        self.assertGreaterEqual(first_cfg["maxOutputTokens"], 8192)
        # Attempt 2 (after thought exhaustion) tightens thinkingBudget <= 1024 via force_no_think
        retry_cfg = gemini_payloads[1]["generationConfig"]
        self.assertLessEqual(retry_cfg["thinkingConfig"]["thinkingBudget"], 1024)

        # 2) OllamaProvider disables uncapped boolean thinking on showrunner_episode_polish & length adjust
        ollama_payloads: list[dict] = []

        class _FakeNDJSON:
            def __iter__(self):
                yield (
                    json.dumps(
                        {
                            "message": {"role": "assistant", "content": '{"episode_summary":"ok","scenes":[]}'},
                            "done": True,
                            "done_reason": "stop",
                            "prompt_eval_count": 100,
                            "eval_count": 20,
                        }
                    )
                    + "\n"
                ).encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

        def _fake_ollama_urlopen(req, timeout=60):
            del timeout
            ollama_payloads.append(json.loads(req.data.decode("utf-8")))
            return _FakeNDJSON()

        oll_router = ModelRouter(
            provider=OllamaProvider(host="http://127.0.0.1:11434"),
            tier_models={t.value: "kimi-k3.1-pro:cloud" for t in ModelTier},
        )
        with patch("urllib.request.urlopen", side_effect=_fake_ollama_urlopen):
            oll_router.call(
                PromptPacket(
                    "sys",
                    "polish",
                    purpose="showrunner_episode_polish",
                    tier=ModelTier.FRONTIER.value,
                    response_json=True,
                    thinking_budget=2048,
                )
            )
            oll_router.call(
                PromptPacket(
                    "sys",
                    "trim",
                    purpose="writer_length_adjust",
                    tier=ModelTier.WORKHORSE.value,
                    response_json=False,
                    thinking_budget=1024,
                )
            )
        self.assertEqual(ollama_payloads[0].get("think"), False)
        self.assertEqual(ollama_payloads[1].get("think"), False)

        # 3) ProjectStore.completed_polished_episodes() tracks pilot + episodes 2..6 so `run` resumes cleanly
        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp) / "v4_resume"
            store = ProjectStore.init_project(
                pdir, slug="v4", genre="drama", budget_tier="bottle_series", format_type="limited_series"
            )
            rid = store.default_run_id()
            store.commit_step(rid, "pilot_showrunner_polish", "phase_a_pilot", "Polish ep 1")
            store.commit_step(
                rid,
                "showrunner_episode_polish_5",
                "showrunner_episode_polish",
                "Polish eps 2-6",
                payload={"episodes": [2, 3, 4, 5, 6]},
            )
            self.assertEqual(store.completed_polished_episodes(), {1, 2, 3, 4, 5, 6})


if __name__ == "__main__":
    unittest.main()
