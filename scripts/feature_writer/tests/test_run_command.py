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

            # Re-running `run` on existing directory is idempotent/resumable
            rc2, payload2 = _run_cli(["run", str(proj), "--mock"])
            self.assertEqual(rc2, 0)
            self.assertEqual(payload2["status"], "complete")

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


if __name__ == "__main__":
    unittest.main()
