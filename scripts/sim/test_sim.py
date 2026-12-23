"""Unit tests for the shared stdlib-only SIM package."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scripts.sim.compare import diff_eval_reports, normalize_eval_summary
from scripts.sim.schema import (
    ObservedOutcome,
    ProblemGroup,
    Provenance,
    SOFT_RENDER_BUDGET_BYTES,
    SimEntry,
    SimMemory,
    extract_diagnostic_codes,
    find_prune_candidates,
    load_sim,
    render_for_prompt,
    save_sim,
    validate_sim,
)


def _sample_sim() -> SimMemory:
    return SimMemory(
        schema_version=1,
        harness="scripts/writer",
        harness_files=["scripts/writer/system_prompts.py"],
        problems=[
            ProblemGroup(
                problem_id="DIALOGUE_THESIS_LEAK",
                diagnostic_codes=["[DIALOGUE_THESIS_LEAK]"],
                symptom="Characters state the theme directly in dialogue.",
                entries=[
                    SimEntry(
                        entry_id="sim_20261126_01",
                        status="active",
                        target_files=["scripts/writer/system_prompts.py"],
                        git_commit="0849e1f",
                        modification="Added DialogueVoiceConstraints polish pass.",
                        rationale="Separates subtext polish from blocking.",
                        predicted_outcome="Reduces [DIALOGUE_THESIS_LEAK] to 0.",
                        observed_outcome=ObservedOutcome(
                            verdict="improved",
                            metric_deltas={"overall_pass_rate": "+0.20 (4/5 -> 5/5)"},
                        ),
                        provenance=Provenance(
                            timestamp="2026-11-26T12:00:00Z",
                            models={"thinking": "gemini-4-argon", "workhorse": "gemini-helium"},
                            benchmark="test_battery:core",
                        ),
                    )
                ],
            )
        ],
    )


class TestSimSchemaAndCli(unittest.TestCase):
    def test_roundtrip_validate_and_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim_path = Path(tmp) / "sim.json"
            sim = _sample_sim()
            save_sim(sim, sim_path)
            loaded = load_sim(sim_path)
            errors, warnings = validate_sim(loaded)
            self.assertEqual(errors, [])
            self.assertEqual(warnings, [])

            rendered = render_for_prompt(loaded)
            self.assertIn("DIALOGUE_THESIS_LEAK", rendered)
            self.assertIn("Added DialogueVoiceConstraints polish pass.", rendered)
            self.assertIn("gemini-4-argon", rendered)

    def test_validation_catches_duplicates_and_size_budget(self):
        sim = _sample_sim()
        sim.problems[0].entries.append(sim.problems[0].entries[0])
        errors, _ = validate_sim(sim)
        self.assertTrue(any("Duplicate entry_id" in e for e in errors))

        big_sim = _sample_sim()
        big_sim.problems[0].entries[0].rationale = "x" * (SOFT_RENDER_BUDGET_BYTES + 100)
        errors2, warnings2 = validate_sim(big_sim)
        self.assertEqual(errors2, [])
        self.assertTrue(any("soft prompt budget" in w for w in warnings2))

    def test_extract_diagnostic_codes_and_prune_candidates(self):
        codes = extract_diagnostic_codes([
            "[DIALOGUE_THESIS_LEAK] line 12",
            "FLOATING_PROP_WARNING on mug",
            "[DIALOGUE_THESIS_LEAK] repeated",
        ])
        self.assertEqual(codes, ["[DIALOGUE_THESIS_LEAK]", "FLOATING_PROP_WARNING"])

        sim = _sample_sim()
        cands = find_prune_candidates(sim, {"thinking": "gemini-4-neon"})
        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0]["entry_id"], "sim_20261126_01")
        self.assertEqual(find_prune_candidates(sim, {"thinking": "gemini-4-argon"}), [])

    def test_compare_writer_and_overlord_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            base_p = Path(tmp) / "base.json"
            cand_p = Path(tmp) / "cand.json"
            base_p.write_text(
                json.dumps({
                    "harness": "scripts/writer",
                    "provenance": {"tier": "core", "models": {"thinking": "gemini-4-argon"}, "paired_runs": 1},
                    "evaluations": [
                        {
                            "genre_id": "dinner",
                            "overall_passed": False,
                            "first_pass_succeeded": False,
                            "stage3_retries": 2,
                            "diagnostic_codes": ["[DIALOGUE_THESIS_LEAK]"],
                            "est_cost_usd": 0.05,
                        },
                        {
                            "genre_id": "open_line",
                            "overall_passed": True,
                            "first_pass_succeeded": True,
                            "stage3_retries": 0,
                            "diagnostic_codes": [],
                            "est_cost_usd": 0.03,
                        },
                    ],
                }),
                encoding="utf-8",
            )
            cand_p.write_text(
                json.dumps({
                    "harness": "scripts/writer",
                    "provenance": {"tier": "core", "models": {"thinking": "gemini-4-argon"}, "paired_runs": 1},
                    "evaluations": [
                        {
                            "genre_id": "dinner",
                            "overall_passed": True,
                            "first_pass_succeeded": True,
                            "stage3_retries": 0,
                            "diagnostic_codes": [],
                            "est_cost_usd": 0.04,
                        },
                        {
                            "genre_id": "open_line",
                            "overall_passed": True,
                            "first_pass_succeeded": True,
                            "stage3_retries": 0,
                            "diagnostic_codes": [],
                            "est_cost_usd": 0.03,
                        },
                    ],
                }),
                encoding="utf-8",
            )
            diff = diff_eval_reports(base_p, cand_p, target_codes=["[DIALOGUE_THESIS_LEAK]"])
            self.assertEqual(diff["verdict"], "improved")
            self.assertEqual(diff["regressions"], [])
            self.assertEqual(diff["metric_deltas"]["target_code_count"], "1 -> 0")

            # Regression test on Overlord format
            ov_base = Path(tmp) / "ov_base.json"
            ov_cand = Path(tmp) / "ov_cand.json"
            ov_base.write_text(
                json.dumps({
                    "eval_type": "overlord",
                    "harness": "blender/sets/generator",
                    "provenance": {"tier": "golden", "models": {"builder": "gemini-helium"}},
                    "sets": {
                        "diner": {"passed": True, "first_pass_succeeded": True, "total_retries": 0, "warning_counts": {}},
                    },
                }),
                encoding="utf-8",
            )
            ov_cand.write_text(
                json.dumps({
                    "eval_type": "overlord",
                    "harness": "blender/sets/generator",
                    "provenance": {"tier": "golden", "models": {"builder": "gemini-helium"}},
                    "sets": {
                        "diner": {
                            "passed": False,
                            "first_pass_succeeded": False,
                            "total_retries": 2,
                            "warning_counts": {"FLOATING_PROP_WARNING": 2},
                        },
                    },
                }),
                encoding="utf-8",
            )
            ov_norm = normalize_eval_summary(json.loads(ov_cand.read_text(encoding="utf-8")))
            self.assertEqual(ov_norm["total_defects"], 2)
            ov_diff = diff_eval_reports(ov_base, ov_cand)
            self.assertEqual(ov_diff["verdict"], "regressed")
            self.assertIn("ITEM_REGRESSION:diner", ov_diff["regressions"])

    def test_cli_record_and_validate(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim_path = Path(tmp) / "sim.json"
            save_sim(_sample_sim(), sim_path)
            cli = str(_REPO_ROOT / "scripts" / "sim" / "cli.py")
            res = subprocess.run(
                [
                    sys.executable,
                    cli,
                    "record",
                    str(sim_path),
                    "--problem",
                    "DIALOGUE_THESIS_LEAK",
                    "--modification",
                    "Simplified polish rule for newer model.",
                    "--rationale",
                    "Test simplification.",
                    "--predicted",
                    "Maintains 100% pass rate.",
                    "--status",
                    "active",
                    "--supersedes",
                    "sim_20261126_01",
                    "--models",
                    "thinking=gemini-4-neon",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("Recorded", res.stdout)
            updated = load_sim(sim_path)
            entries = updated.problems[0].entries
            self.assertEqual(len(entries), 2)
            self.assertEqual(entries[0].status, "superseded")
            self.assertEqual(entries[1].status, "active")


if __name__ == "__main__":
    unittest.main()
