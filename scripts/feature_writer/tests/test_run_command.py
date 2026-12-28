"""Tests for the automated `run` command, per-step `provider:model` routing, and smart judge resolution."""

from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.feature_writer.cli import main as cli_main
from scripts.feature_writer.fountain.fdx_exporter import validate_fdx_xml
from scripts.feature_writer.runtime.router import (
    infer_model_family,
    parse_model_spec,
)
from scripts.feature_writer.verify.coverage_panel import (
    CrossFamilyViolationError,
    build_smart_coverage_panel,
)
from scripts.feature_writer.verify.next_steps import (
    build_next_steps_summary,
    format_next_steps_log,
)

REPO_ROOT = Path(__file__).resolve().parents[3]


def _run_cli(argv: list[str]) -> tuple[int, dict]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = cli_main(argv)
    return rc, json.loads(buf.getvalue())


class TestRunCommandAndRouting(unittest.TestCase):
    def test_parse_model_spec_and_infer_family(self) -> None:
        self.assertEqual(parse_model_spec("gemini"), ("gemini", None))
        self.assertEqual(parse_model_spec("gemini:gemini-4-argon"), ("gemini", "gemini-4-argon"))
        self.assertEqual(parse_model_spec("ollama:qwen4:35b-a3b-q4_K_M"), ("ollama", "qwen4:35b-a3b-q4_K_M"))
        self.assertEqual(parse_model_spec("ollama:kimi-k3.1-pro:cloud"), ("ollama", "kimi-k3.1-pro:cloud"))
        self.assertEqual(parse_model_spec("ollama-cloud:kimi-k3.1-pro"), ("ollama", "kimi-k3.1-pro:cloud"))
        self.assertEqual(parse_model_spec("gpt-oss:120b-cloud"), ("ollama", "gpt-oss:120b-cloud"))
        self.assertEqual(parse_model_spec("gemma4:cloud"), ("ollama", "gemma4:cloud"))
        self.assertEqual(parse_model_spec("muse-glimmer-1.5"), ("ollama", "muse-glimmer-1.5"))
        self.assertEqual(parse_model_spec("gpt-6.2-sol"), ("openai", "gpt-6.2-sol"))
        self.assertEqual(parse_model_spec("claude-sonnet-5.5"), ("anthropic", "claude-sonnet-5.5"))

        self.assertEqual(infer_model_family("ollama", "qwen4:35b-a3b-q4_K_M"), "ollama:qwen")
        self.assertEqual(infer_model_family("ollama", "llama3.3:70b"), "ollama:llama")
        self.assertEqual(infer_model_family("ollama", "gemma4:27b"), "gemini")
        self.assertEqual(infer_model_family("ollama", "mistral-large-4:cloud"), "ollama:mistral")
        self.assertEqual(infer_model_family("ollama", "deepseek-v4.1-flash:cloud"), "ollama:deepseek")
        self.assertEqual(infer_model_family("ollama", "gpt-oss:120b-cloud"), "ollama:gpt")
        self.assertEqual(infer_model_family("gemini", "gemini-4-neon"), "gemini")

    def test_smart_coverage_panel_ollama_families_and_fallbacks(self) -> None:
        # 1. Distinct Ollama model families succeed without fallback
        panel_local, meta_local = build_smart_coverage_panel(
            "ollama:qwen4:35b-a3b-q4_K_M",
            explicit_judges=["ollama:llama3.3:70b"],
            use_mock=True,
            allow_same_family_fallback=False,
        )
        self.assertFalse(panel_local.same_family_fallback)
        self.assertFalse(meta_local["same_family_fallback"])
        self.assertIn("ollama:llama", panel_local.judge_routers)

        # 2. Same-family collision auto-picks another available configured provider
        clean_env = {"GEMINI_API_KEY": "test-gem", "OPENAI_API_KEY": "test-oa"}
        with patch.dict(os.environ, clean_env, clear=True):
            panel_auto, meta_auto = build_smart_coverage_panel(
                "gemini:gemini-4-neon",
                explicit_judges=["gemini"],
                use_mock=False,
                allow_same_family_fallback=True,
                probe_ollama=False,
            )
            self.assertFalse(panel_auto.same_family_fallback)
            self.assertIn("openai", panel_auto.judge_routers)
            self.assertEqual(meta_auto["judges"][0]["family"], "openai")

        # 3. Single-provider fallback picks alternate model in same family + marks fallback
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-gem"}, clear=True):
            panel_fb, meta_fb = build_smart_coverage_panel(
                "gemini:gemini-4-neon",
                explicit_judges=["gemini"],
                use_mock=False,
                allow_same_family_fallback=True,
                probe_ollama=False,
            )
            self.assertTrue(panel_fb.same_family_fallback)
            self.assertEqual(meta_fb["judges"][0]["model"], "gemini-4-argon")

            with self.assertRaises(CrossFamilyViolationError):
                build_smart_coverage_panel(
                    "gemini:gemini-4-neon",
                    explicit_judges=["gemini"],
                    use_mock=False,
                    allow_same_family_fallback=False,
                    probe_ollama=False,
                )

    def test_cli_run_end_to_end_and_resume_mock(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "auto_thriller"
            rc, payload = _run_cli(
                [
                    "run",
                    str(proj),
                    "--premise",
                    "An internal auditor discovers a forged midnight ledger implicating her mentor.",
                    "--plan-model",
                    "gemini:gemini-4-argon",
                    "--draft-model",
                    "gemini:gemini-4-neon",
                    "--sandbox-model",
                    "ollama:gemma4:26b",
                    "--fast-model",
                    "gemini:gemini-helium",
                    "--tension-model",
                    "ollama:qwen4:35b-a3b-q4_K_M",
                    "--voice-model",
                    "gemini:gemini-helium",
                    "--coverage-judges",
                    "openai:gpt-6.2-sol",
                    "--catalog",
                    str(REPO_ROOT / "blender" / "standing_sets_catalog.json"),
                    "--enrich-set-specs",
                    "--mock",
                ]
            )
            self.assertEqual(rc, 0)
            self.assertEqual(payload["status"], "complete")
            self.assertEqual(payload["routing"]["plan"]["model"], "gemini-4-argon")
            self.assertEqual(payload["routing"]["draft"]["model"], "gemini-4-neon")
            self.assertEqual(payload["routing"]["sandbox"]["model"], "gemma4:26b")
            self.assertEqual(payload["routing"]["fast"]["model"], "gemini-helium")
            self.assertEqual(payload["routing"]["tension"]["model"], "qwen4:35b-a3b-q4_K_M")
            self.assertEqual(payload["routing"]["voice"]["model"], "gemini-helium")
            self.assertEqual(payload["routing"]["coverage"]["judges"][0]["model"], "gpt-6.2-sol")

            fdx_path = Path(payload["exports"]["fdx"])
            self.assertTrue(fdx_path.exists())
            errs = validate_fdx_xml(fdx_path.read_text(encoding="utf-8"))
            self.assertEqual(errs, [], msg=f"FDX errors: {errs}")

            specs_path = Path(payload["exports"]["overlord_set_specs"])
            self.assertTrue(specs_path.exists())
            specs_data = json.loads(specs_path.read_text(encoding="utf-8"))
            self.assertIn("sets", specs_data)

            report_path = proj / "exports" / "run_report.json"
            self.assertTrue(report_path.exists())
            saved_report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertIn("next_steps", payload)
            self.assertIn("next_steps", saved_report)
            self.assertIn(
                payload["next_steps"]["readiness"],
                {"ready_for_production", "optional_polish", "needs_revision"},
            )
            self.assertEqual(
                payload["next_steps"]["gates"]["sets_needing_overlord"],
                payload["exports"]["set_spec_count"],
            )

            # Re-running `run` on existing directory is idempotent/resumable
            rc2, payload2 = _run_cli(["run", str(proj), "--mock"])
            self.assertEqual(rc2, 0)
            self.assertEqual(payload2["status"], "complete")
            self.assertIn("next_steps", payload2)

            # `revise --mock --dry-run` also returns valid JSON with next_steps
            rc_rev, rev_payload = _run_cli(["revise", str(proj), "--dry-run", "--mock"])
            self.assertEqual(rc_rev, 0)
            self.assertIn("next_steps", rev_payload)
            self.assertIn("recommended_commands", rev_payload["next_steps"])

    def test_cli_run_pause_gates_stops_at_gate_01_and_resumes_after_approve(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "gated_proj"
            rc, paused = _run_cli(
                [
                    "run",
                    str(proj),
                    "--premise",
                    "A forensic archivist finds a missing signature in the flood ledger.",
                    "--pause-gates",
                    "--mock",
                ]
            )
            self.assertEqual(rc, 0)
            self.assertEqual(paused["status"], "paused_for_human")
            self.assertEqual(paused["workflow"]["pending_gates"][0]["gate_id"], "gate_01_charter")

            rc_app, _ = _run_cli(["approve", str(proj), "--gate", "gate_01_charter", "--notes", "Looks good"])
            self.assertEqual(rc_app, 0)

            rc_done, completed = _run_cli(["run", str(proj), "--auto-approve", "--mock"])
            self.assertEqual(rc_done, 0)
            self.assertEqual(completed["status"], "complete")
            self.assertIn("next_steps", completed)

    def test_build_next_steps_summary_three_tiers_and_sets(self) -> None:
        # 1. ready_for_production + skip Overlord (all modern catalog sets)
        ready = build_next_steps_summary(
            project_dir="projects/sample_series",
            physics={"passed": True, "total_scenes": 30, "total_pages": 66, "empirical_runtime_min": 59.5, "issues": []},
            breakdown={
                "producible": True,
                "on_camera_cast_count": 4,
                "unique_locations": 3,
                "issues": [],
                "standing_set_coverage": {
                    "matched_set_tiers": {
                        "BOARDROOM": {"set_id": "conference_boardroom", "readiness_tier": "modern"},
                        "PRECINCT": {"set_id": "police_waiting_room", "readiness_tier": "modern"},
                    },
                    "unmatched_locations_needing_overlord": [],
                    "legacy_sets_needing_upgrade": [],
                    "early_overlord_sets_needing_refinalize": [],
                },
            },
            voice_probe={"speaker_verification": {"confused_pairs": [], "voice_differentiability": 0.52}},
            season_audit={"passed": True, "findings": []},
            coverage_panel={
                "passed": True,
                "consensus_verdict": "High Consider",
                "drafting_family": "ollama:kimi",
                "memos": [{"judge_family": "openai", "model": "gpt-6.2-sol", "verdict": "High Consider"}],
            },
            set_specs=[],
            is_limited_series=True,
            routing={
                "plan": {"spec": "gemini:gemini-4-neon"},
                "coverage": {
                    "drafting_family": "ollama:kimi",
                    "judges": [{"spec": "openai:gpt-6.2-sol"}, {"spec": "gemini:gemini-4-neon"}],
                },
            },
        )
        self.assertEqual(ready["readiness"], "ready_for_production")
        self.assertEqual(ready["revise_recommendation"], "skip")
        self.assertFalse(ready["set_generation_needed"])
        self.assertIn("conference_boardroom (modern)", ready["set_generation_note"])
        self.assertIn("Skip Overlord", ready["set_generation_note"])
        self.assertTrue(any(c["step"] == "director_shotlist" for c in ready["recommended_commands"]))
        self.assertFalse(any(c["step"] == "generate_sets" for c in ready["recommended_commands"]))
        self.assertFalse(any(c["step"] == "revise" for c in ready["recommended_commands"]))
        self.assertIn("=== NEXT STEPS (ready_for_production) ===", format_next_steps_log(ready))

        # 2. optional_polish (hard gates pass, coverage below threshold, voice V < 0.65 ignored when confused_pairs == [])
        optional = build_next_steps_summary(
            project_dir="projects/01_quiet_title_cinemas",
            physics={"passed": True, "total_scenes": 30, "issues": []},
            breakdown={"producible": True, "on_camera_cast_count": 4, "issues": [], "standing_set_coverage": {}},
            voice_probe={"speaker_verification": {"confused_pairs": [], "voice_differentiability": 0.52}},
            season_audit={"passed": True, "findings": []},
            coverage_panel={
                "passed": False,
                "consensus_verdict": "Low Consider",
                "drafting_family": "ollama:kimi",
                "memos": [
                    {"judge_family": "gemini", "model": "gemini-4-neon", "verdict": "High Consider"},
                    {"judge_family": "openai", "model": "gpt-6.2-sol", "verdict": "Low Consider"},
                ],
            },
            set_specs=[],
            is_limited_series=True,
            routing={"plan": {"spec": "gemini:gemini-4-neon"}},
        )
        self.assertEqual(optional["readiness"], "optional_polish")
        self.assertEqual(optional["revise_recommendation"], "optional")
        self.assertIn("--drafting-family ollama:kimi", optional["revise_command"])
        self.assertIn("--model gemini:gemini-4-neon", optional["revise_command"])
        self.assertIn("--coverage-judges gemini:gemini-4-neon,openai:gpt-6.2-sol", optional["revise_command"])
        rev_cmd_entries = [c for c in optional["recommended_commands"] if c["step"] == "revise"]
        self.assertEqual(len(rev_cmd_entries), 1)
        self.assertTrue(rev_cmd_entries[0]["optional"])

        # 3. needs_revision + Overlord generation required
        blocked = build_next_steps_summary(
            project_dir="projects/blocked_feature",
            physics={"passed": False, "total_scenes": 20, "issues": [{"code": "PHYS_RUNTIME_SHORT", "severity": "error"}]},
            breakdown={
                "producible": False,
                "on_camera_cast_count": 5,
                "issues": [
                    {"code": "LP_ON_CAMERA_CAST_CAP_EXCEEDED", "severity": "error"},
                    {"code": "LP_BOTTLE_HIGH_RISK_TAG", "severity": "warn"},
                ],
                "standing_set_coverage": {
                    "unmatched_locations_needing_overlord": ["vault_room"],
                    "legacy_sets_needing_upgrade": [],
                    "early_overlord_sets_needing_refinalize": [],
                },
            },
            season_audit={"passed": False, "findings": [{"severity": "error"}, {"severity": "warn"}]},
            set_specs=[{"set_id": "vault_room"}],
            is_limited_series=False,
        )
        self.assertEqual(blocked["readiness"], "needs_revision")
        self.assertEqual(blocked["revise_recommendation"], "recommended")
        self.assertTrue(blocked["set_generation_needed"])
        self.assertEqual(blocked["gates"]["season_audit_errors"], 1)
        self.assertEqual(blocked["gates"]["season_audit_warnings"], 1)
        self.assertEqual(blocked["gates"]["breakdown_error_codes"], ["LP_ON_CAMERA_CAST_CAP_EXCEEDED"])
        self.assertEqual(blocked["recommended_commands"][0]["step"], "revise")
        self.assertFalse(blocked["recommended_commands"][0]["optional"])
        self.assertTrue(any(c["step"] == "generate_sets" for c in blocked["recommended_commands"]))
        self.assertTrue(any(c["step"] == "sync_set_ids" for c in blocked["recommended_commands"]))
        self.assertTrue(any(c["step"] == "export_nss" for c in blocked["recommended_commands"]))
        log_txt = format_next_steps_log(blocked)
        self.assertIn("Revise: RECOMMENDED", log_txt)
        self.assertIn("vault_room", log_txt)


if __name__ == "__main__":
    unittest.main()
