"""Offline unit tests for scripts/writer/sim_optimize.py (zero LLM calls)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_WRITER_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _WRITER_DIR.parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
if str(_WRITER_DIR) not in sys.path:
    sys.path.insert(0, str(_WRITER_DIR))

import sim_optimize  # noqa: E402
from scripts.sim.schema import load_sim, render_for_prompt  # noqa: E402


class TestSimOptimizeOffline(unittest.TestCase):
    def test_build_proposer_prompt_includes_full_sim(self):
        sim = load_sim(_WRITER_DIR / "sim_memory.json")
        sim_md = render_for_prompt(sim)
        prompt = sim_optimize.build_proposer_prompt(
            sim_md=sim_md,
            baseline_summary={
                "harness": "scripts/writer",
                "benchmark": "test_battery:core",
                "models": {"thinking": "gemini-4-argon"},
                "overall_pass_rate": 0.8,
                "diagnostic_counts": {"[DIALOGUE_THESIS_LEAK]": 2},
                "per_item": {},
            },
            target_file="scripts/writer/system_prompts.py",
            target_source="WRITER_SYSTEM_PROMPT = 'hello'\n",
            mode="fix",
            problem_id="DIALOGUE_THESIS_LEAK",
        )
        self.assertIn("DIALOGUE_THESIS_LEAK", prompt)
        self.assertIn("CAUSAL_CONTINUITY_DRIFT", prompt)
        self.assertIn("FOCUS PROBLEM ID: DIALOGUE_THESIS_LEAK", prompt)

    def test_apply_search_replace_exact_and_errors(self):
        src = "alpha\nbeta\ngamma\n"
        self.assertEqual(sim_optimize.apply_search_replace(src, "beta", "BETA"), "alpha\nBETA\ngamma\n")
        with self.assertRaises(ValueError):
            sim_optimize.apply_search_replace(src, "missing", "X")
        with self.assertRaises(ValueError):
            sim_optimize.apply_search_replace("dup\ndup\n", "dup", "x")

    def test_select_candidate_fix_and_prune(self):
        ok, _ = sim_optimize.select_candidate({"verdict": "improved", "regressions": []}, "fix", 20)
        self.assertTrue(ok)
        bad, _ = sim_optimize.select_candidate({"verdict": "neutral", "regressions": []}, "fix", 20)
        self.assertFalse(bad)
        reg, _ = sim_optimize.select_candidate({"verdict": "improved", "regressions": ["ITEM_REGRESSION:a"]}, "fix", -10)
        self.assertFalse(reg)

        prune_ok, _ = sim_optimize.select_candidate({"verdict": "neutral", "regressions": []}, "prune", -120)
        self.assertTrue(prune_ok)
        prune_bad, _ = sim_optimize.select_candidate({"verdict": "neutral", "regressions": []}, "prune", 10)
        self.assertFalse(prune_bad)

    def test_end_to_end_orchestration_mocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            sim_copy = tmp_path / "sim_memory.json"
            sim_copy.write_text((_WRITER_DIR / "sim_memory.json").read_text(encoding="utf-8"), encoding="utf-8")

            target_file = tmp_path / "dummy_prompts.py"
            target_file.write_text("RULE_A = 'old clunky rule'\n", encoding="utf-8")

            base_eval = tmp_path / "base_eval.json"
            cand_eval = tmp_path / "cand_eval.json"
            base_eval.write_text(
                json.dumps({
                    "harness": "scripts/writer",
                    "provenance": {"tier": "core", "models": {"thinking": "gemini-4-neon"}, "paired_runs": 1},
                    "evaluations": [
                        {"genre_id": "dinner", "overall_passed": False, "first_pass_succeeded": False, "stage3_retries": 1, "diagnostic_codes": ["[DIALOGUE_THESIS_LEAK]"]},
                    ],
                }),
                encoding="utf-8",
            )
            cand_eval.write_text(
                json.dumps({
                    "harness": "scripts/writer",
                    "provenance": {"tier": "core", "models": {"thinking": "gemini-4-neon"}, "paired_runs": 1},
                    "evaluations": [
                        {"genre_id": "dinner", "overall_passed": True, "first_pass_succeeded": True, "stage3_retries": 0, "diagnostic_codes": []},
                    ],
                }),
                encoding="utf-8",
            )

            fake_proposal = sim_optimize.SimProposal(
                problem_id="DIALOGUE_THESIS_LEAK",
                diagnostic_codes=["[DIALOGUE_THESIS_LEAK]"],
                symptom="Thematic speech",
                target_file=str(target_file),
                search_block="old clunky rule",
                replace_block="crisp subtext rule",
                rationale="Shorter positive guidance for gemini-4-neon.",
                predicted_outcome="Eliminate thesis leak.",
                supersedes_entry_id="sim_20261126_01",
            )

            rel_target = str(target_file)
            args = sim_optimize.build_parser().parse_args([
                "--sim", str(sim_copy),
                "--baseline-eval", str(base_eval),
                "--mode", "fix",
                "--target-file", rel_target,
                "--apply",
            ])

            with mock.patch.object(sim_optimize, "_REPO_ROOT", tmp_path), \
                 mock.patch.object(sim_optimize, "propose_edit", return_value=fake_proposal), \
                 mock.patch.object(sim_optimize, "evaluate_in_worktree", return_value=(True, cand_eval)):
                # Ensure target_file is relative to tmp_path for clean resolution
                fake_proposal.target_file = "dummy_prompts.py"
                args.target_file = "dummy_prompts.py"
                rc = sim_optimize.run_optimization(args)

            self.assertEqual(rc, 0)
            self.assertEqual(target_file.read_text(encoding="utf-8"), "RULE_A = 'crisp subtext rule'\n")
            updated_sim = load_sim(sim_copy)
            entries = updated_sim.problems[0].entries
            self.assertEqual(len(entries), 2)
            self.assertEqual(entries[0].status, "superseded")
            self.assertEqual(entries[1].status, "active")
            self.assertEqual(entries[1].observed_outcome.verdict, "improved")


if __name__ == "__main__":
    unittest.main()
