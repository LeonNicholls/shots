"""Tests for Anchor Counterfactual Gate, Sharded ACE Playbooks, and Read-Only Verifier Firewall."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.feature_writer.learning.anchor_gate import (
    CandidateLesson,
    evaluate_counterfactual_admission,
    localize_failure_steps,
)
from scripts.feature_writer.learning.evolver import (
    EvidenceManifesto,
    HarnessEvolver,
    VerifierFirewall,
    VerifierFirewallError,
)
from scripts.feature_writer.learning.playbooks import ACEPlaybookCurator, PlaybookBullet
from scripts.feature_writer.runtime.router import MockProvider, ModelRouter

REPO_ROOT = Path(__file__).resolve().parents[3]


class TestMediumLoopAndFirewall(unittest.TestCase):
    def test_himeco_k5_localizer_and_anchor_counterfactual_gate(self) -> None:
        traces = [{"step_id": f"step_{i}", "corroboration_count": i % 3 + 1, "severity": "major"} for i in range(9)]
        top5 = localize_failure_steps(traces, max_k=5)
        self.assertEqual(len(top5), 5)

        platitude = CandidateLesson(
            lesson_id="L0",
            genre="thriller",
            budget_tier="low_indie",
            narrative_stage="act2_escalation",
            lesson_type="failure_correction",
            rule_text="Add more subtext.",
            source_step_id="step_1",
            source_context="Mara enters the vault.",
            expected_action="deflect_with_procedural_question",
        )
        res_plat = evaluate_counterfactual_admission(platitude, p_baseline=0.1, p_with_hint=0.9)
        self.assertFalse(res_plat.admitted)

        concrete = CandidateLesson(
            lesson_id="L1",
            genre="thriller",
            budget_tier="low_indie",
            narrative_stage="act2_escalation",
            lesson_type="failure_correction",
            rule_text="When Cole presses about the ledger, Mara must redirect to badge logs instead of defending her motive.",
            source_step_id="step_4",
            source_context="Cole demands to know who signed Tuesday's vault log.",
            expected_action="redirect_to_badge_logs",
        )
        res_low = evaluate_counterfactual_admission(concrete, p_baseline=0.40, p_with_hint=0.41)
        self.assertFalse(res_low.admitted)

        res_high = evaluate_counterfactual_admission(concrete, router=ModelRouter(provider=MockProvider()))
        self.assertTrue(res_high.admitted)
        self.assertGreaterEqual(res_high.bit_shift, 0.12)

    def test_ace_playbook_strict_namespace_isolation_and_dedup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            curator = ACEPlaybookCurator(Path(tmp) / "playbooks")
            b1 = PlaybookBullet("B1", "Keep monster unseen until sequence 4.", "failure_correction", 0.45)
            b2 = PlaybookBullet("B2", "Keep monster unseen until sequence 4.", "failure_correction", 0.45)
            b3 = PlaybookBullet("B3", "Open cross-examination with mundane timing discrepancy.", "success_reinforcement", 0.22)

            self.assertTrue(curator.admit_bullet("horror", "micro", "act2_escalation", b1))
            self.assertFalse(curator.admit_bullet("horror", "micro", "act2_escalation", b2))
            self.assertTrue(curator.admit_bullet("courtroom_drama", "studio", "dialogue_subtext", b3))

            horror_hits = curator.retrieve("horror", "micro", "act2_escalation", query="cross-examination")
            self.assertEqual([b.bullet_id for b in horror_hits], ["B1"])
            court_hits = curator.retrieve("courtroom_drama", "studio", "dialogue_subtext")
            self.assertEqual([b.bullet_id for b in court_hits], ["B3"])
            self.assertEqual(curator.retrieve("comedy", "studio", "act1"), [])

    def test_verifier_firewall_and_sim_integration(self) -> None:
        for forbidden in (
            "verify/physics_linter.py",
            "evals/golden_manifest.json",
            "tests/test_craft_probes.py",
            "learning/evolver.py",
            "engine/../verify/coverage_panel.py",
            "/etc/passwd",
        ):
            with self.assertRaises(VerifierFirewallError, msg=f"Failed to block {forbidden}"):
                VerifierFirewall.assert_patch_allowed([forbidden])

        allowed = VerifierFirewall.assert_patch_allowed(["engine/architect.py", "learning/playbooks/thriller/low_indie/act2.json"])
        self.assertEqual(len(allowed), 2)

        with tempfile.TemporaryDirectory() as tmp:
            sim_path = Path(tmp) / "sim_memory.json"
            evolver = HarnessEvolver(sim_path)

            bad_manifesto = EvidenceManifesto(
                manifesto_id="sim_20261129_01",
                problem_id="voice_flattening",
                diagnostic_codes=["[PROBE_VOICE_HOMOGENIZATION]"],
                failure_trace_ids=["trace_01"],
                inferred_root_cause="Actor context omitted syntactic exemplars.",
                target_files=["engine/actor_sandbox.py"],
                proposed_modification="Inject 2 lexical exemplars into actor stable_prefix.",
                predicted_outcome="Increase blind voice differentiability V by +0.10.",
                predicted_regression_risks="Could drop tension_entropy if exemplars force catchphrases.",
            )

            # Regressed guard metric -> rejected, logged as failed_attempt
            reg_res = evolver.evaluate_and_record_proposal(
                bad_manifesto,
                baseline_metrics={"voice_differentiability": 0.55, "tension_entropy": 1.60},
                candidate_metrics={"voice_differentiability": 0.72, "tension_entropy": 1.20},
                primary_metric="voice_differentiability",
            )
            self.assertFalse(reg_res["accepted"])
            self.assertEqual(reg_res["verdict"], "regressed")

            # Pareto improvement -> accepted, logged as active
            ok_manifesto = EvidenceManifesto(
                manifesto_id="sim_20261129_02",
                problem_id="voice_flattening",
                diagnostic_codes=["[PROBE_VOICE_HOMOGENIZATION]"],
                failure_trace_ids=["trace_01", "trace_02"],
                inferred_root_cause="Actor context omitted syntactic rhythm cues.",
                target_files=["engine/actor_sandbox.py"],
                proposed_modification="Include syntactic_rhythm without catchphrase repetition.",
                predicted_outcome="Increase V >= 0.70 while holding tension_entropy >= 1.55.",
                predicted_regression_risks="Minimal token increase in stable_prefix.",
            )
            ok_res = evolver.evaluate_and_record_proposal(
                ok_manifesto,
                baseline_metrics={"voice_differentiability": 0.55, "tension_entropy": 1.60},
                candidate_metrics={"voice_differentiability": 0.74, "tension_entropy": 1.62},
                primary_metric="voice_differentiability",
            )
            self.assertTrue(ok_res["accepted"])
            self.assertEqual(ok_res["verdict"], "improved")

            proc = subprocess.run(
                [sys.executable, str(REPO_ROOT / "scripts" / "sim" / "cli.py"), "validate", str(sim_path)],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
