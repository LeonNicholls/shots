"""Integration tests for ACE playbook prefix injection, pre-draft Line-Producer gate, and sequence probes."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.feature_writer.engine.architect import ShowrunnerArchitect
from scripts.feature_writer.engine.writer_agent import ScreenplayWriterAgent
from scripts.feature_writer.learning.playbooks import ACEPlaybookCurator, PlaybookBullet
from scripts.feature_writer.runtime.router import MockProvider, ModelRouter, validate_prefix_stability
from scripts.feature_writer.runtime.store import ProjectStore
from scripts.feature_writer.runtime.workflow import FeatureWorkflow
from scripts.feature_writer.state.schemas import WorldState
from scripts.feature_writer.verify.coverage_panel import CrossFamilyCoveragePanel


class TestWorkflowIntegratedGates(unittest.TestCase):
    def test_ace_playbook_prefix_injection_and_stability(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "pb_proj"
            pb_dir = Path(tmp) / "playbooks"
            ProjectStore.init_project(proj, slug="pb_test", genre="thriller", budget_tier="low_indie")

            curator = ACEPlaybookCurator(pb_dir)
            curator.admit_bullet(
                "thriller",
                "low_indie",
                "macro_architecture",
                PlaybookBullet("B_ARCH", "Keep Act II midpoint reversal grounded in physical leverage.", "success_reinforcement", 0.25),
            )
            curator.admit_bullet(
                "thriller",
                "low_indie",
                "scene_drafting",
                PlaybookBullet("B_SCENE", "Cut dialogue once the power shift lands.", "failure_correction", 0.30),
            )
            curator.admit_bullet(
                "horror",
                "micro",
                "macro_architecture",
                PlaybookBullet("B_HORROR", "DO NOT LEAK HORROR RULE.", "failure_correction", 0.50),
            )

            router = ModelRouter(provider=MockProvider(), usage_ledger_path=Path(tmp) / "u.jsonl")
            arch = ShowrunnerArchitect(router, proj, playbooks_dir=pb_dir)
            arch_prefix = arch.build_stable_prefix({"genre": "thriller", "tier": "low_indie"})
            self.assertIn("Keep Act II midpoint reversal", arch_prefix)
            self.assertNotIn("DO NOT LEAK HORROR RULE", arch_prefix)
            self.assertEqual(validate_prefix_stability(arch_prefix), [])

            writer = ScreenplayWriterAgent(router)
            ws = WorldState.load(proj)
            writer_prefix = writer.build_frozen_bible_prefix(ws, proj / "plan", playbooks_dir=pb_dir)
            self.assertIn("Cut dialogue once the power shift lands.", writer_prefix)
            self.assertNotIn("DO NOT LEAK HORROR RULE", writer_prefix)
            self.assertEqual(validate_prefix_stability(writer_prefix), [])

    def test_pre_draft_line_producer_budget_gate_blocks_location_overrun(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "lp_gate_proj"
            ProjectStore.init_project(proj, slug="lp_gate", genre="thriller", budget_tier="micro")

            def twelve_loc_beats(_model, _pkt):
                beats = [
                    {
                        "scene_id": f"S{i:03d}",
                        "sequence_num": min(8, (i + 1) // 2 or 1),
                        "slugline": f"EXT. REMOTE BRIDGE {i} - NIGHT",
                        "entering_value": "A",
                        "exiting_value": "B",
                        "participating_chars": ["MARA"],
                        "target_eighths": 16,
                    }
                    for i in range(1, 13)
                ]
                return {"text": json.dumps({"beat_cards": beats, "obligations": []}), "input_tokens": 30, "output_tokens": 50}

            prov = MockProvider(handlers={"architect_06_beats": twelve_loc_beats})
            router = ModelRouter(provider=prov, usage_ledger_path=Path(tmp) / "u.jsonl")
            wf = FeatureWorkflow(proj, router)

            res = wf.run_phase_a("A fugitive crosses twelve cities.", auto_approve=True, use_fork_search=False)
            self.assertEqual(res["status"], "blocked_by_line_producer")
            codes = {i["code"] for i in res["line_producer"]["issues"]}
            self.assertIn("LP_LOCATION_CAP_EXCEEDED", codes)
            self.assertTrue((proj / "plan" / "07_pre_draft_breakdown.json").exists())

    def test_sequence_probes_happy_path_writes_verify_reports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "seq_ok_proj"
            ProjectStore.init_project(proj, slug="seq_ok", genre="thriller", budget_tier="low_indie")

            router = ModelRouter(provider=MockProvider(), usage_ledger_path=Path(tmp) / "u.jsonl")
            panel = CrossFamilyCoveragePanel(
                "gemini",
                {"openai": ModelRouter(provider=MockProvider(), usage_ledger_path=Path(tmp) / "u_judge.jsonl")},
            )
            wf = FeatureWorkflow(proj, router, coverage_panel=panel)
            pa = wf.run_phase_a("An auditor finds a forged subpoena.", auto_approve=True, use_fork_search=False)
            self.assertEqual(pa["status"], "phase_a_complete")

            pb = wf.run_phase_b(run_sequence_probes=True, tension_rollouts=8)
            self.assertEqual(pb["status"], "phase_b_complete")
            self.assertEqual(len(pb["sequence_reports"]), 8)
            self.assertTrue((proj / "verify_reports" / "seq_01_report.json").exists())
            self.assertTrue((proj / "verify_reports" / "seq_08_report.json").exists())

    def test_sequence_tension_collapse_and_coverage_rejection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # Case A: premature tension collapse triggers Scope 3 rollback
            proj_t = Path(tmp) / "seq_tension_fail"
            ProjectStore.init_project(proj_t, slug="tf", genre="thriller", budget_tier="low_indie")
            prov_t = MockProvider(
                handlers={
                    "tension_forecast": lambda _m, _p: {
                        "text": "The detective arrests the clerk immediately.",
                        "input_tokens": 15,
                        "output_tokens": 10,
                    }
                }
            )
            wf_t = FeatureWorkflow(proj_t, ModelRouter(provider=prov_t, usage_ledger_path=Path(tmp) / "ut.jsonl"))
            wf_t.run_phase_a("A clerk finds a forged subpoena.", auto_approve=True, use_fork_search=False)
            res_t = wf_t.run_phase_b(run_sequence_probes=True, tension_rollouts=8)
            self.assertEqual(res_t["status"], "escalated_sequence_tension")
            self.assertEqual(res_t["sequence_num"], 1)
            self.assertFalse((proj_t / "script" / "scenes" / "S001.fountain").exists())

            # Case B: CrossFamilyCoveragePanel Low Consider halts progression
            proj_c = Path(tmp) / "seq_cov_fail"
            ProjectStore.init_project(proj_c, slug="cf", genre="thriller", budget_tier="low_indie")
            panel_bad = CrossFamilyCoveragePanel(
                "gemini",
                {
                    "openai": ModelRouter(
                        provider=MockProvider(
                            handlers={
                                "coverage_eval": lambda _m, _p: {
                                    "text": json.dumps(
                                        {
                                            "cot_diagnostics": "Opening sequence lacks clear stakes.",
                                            "quoted_evidence": ["\"Check line four again.\""],
                                            "verdict": "Low Consider",
                                        }
                                    ),
                                    "input_tokens": 20,
                                    "output_tokens": 20,
                                }
                            }
                        ),
                        usage_ledger_path=Path(tmp) / "uc.jsonl",
                    )
                },
            )
            wf_c = FeatureWorkflow(
                proj_c,
                ModelRouter(provider=MockProvider(), usage_ledger_path=Path(tmp) / "uc2.jsonl"),
                coverage_panel=panel_bad,
            )
            wf_c.run_phase_a("A clerk finds a forged subpoena.", auto_approve=True, use_fork_search=False)
            res_c = wf_c.run_phase_b(run_sequence_probes=True, tension_rollouts=8)
            self.assertEqual(res_c["status"], "rejected_by_coverage_panel")
            self.assertEqual(res_c["coverage"]["consensus_verdict"], "Low Consider")


if __name__ == "__main__":
    unittest.main()
