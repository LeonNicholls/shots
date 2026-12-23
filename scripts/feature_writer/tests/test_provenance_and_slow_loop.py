"""Tests for Slow-Loop RL corpus export, DynamicPenaltyBuffer, and VerifierFirewall."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.feature_writer.learning.corpus_export import (
    DynamicPenaltyBuffer,
    LicenseAttestation,
    LicenseHygieneError,
    SpecialistTrajectory,
    export_licensed_corpus,
)
from scripts.feature_writer.learning.evolver import VerifierFirewall, VerifierFirewallError


class TestSlowLoopAndFirewall(unittest.TestCase):
    def test_license_hygienic_polaris_corpus_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_jsonl = Path(tmp) / "corpus.jsonl"
            manifest = Path(tmp) / "manifest.json"

            forbidden_eval = SpecialistTrajectory(
                trajectory_id="T_EVAL",
                specialist_role="dialogue_polisher",
                genre="drama",
                prompt="Polish confrontation.",
                human_reference="Clean human line.",
                policy_rollouts=["Rollout 1", "Rollout 2"],
                license_attestation=LicenseAttestation("workspace_fixture_eval_only", "local-eval"),
                human_verified=True,
            )
            with self.assertRaises(LicenseHygieneError):
                export_licensed_corpus([forbidden_eval], out_jsonl, strict=True)

            valid_traj = SpecialistTrajectory(
                trajectory_id="T_OK",
                specialist_role="character_actor",
                genre="thriller",
                prompt="Improvise cross-examination.",
                human_reference="Check the ink on Tuesday's voucher before you swear to it.",
                policy_rollouts=[
                    "Look at the ledger margin.",
                    "Wait—who stamped that Tuesday voucher?",
                    "Walk me through the midnight audit entry.",
                    "Someone forged the clerk's initials on page four.",
                    "Don't recite policy; tell me who held the keycard.",
                ],
                license_attestation=LicenseAttestation(
                    "explicit_author_consent", "CONSENT-2026-88", copyright_holder="Author A"
                ),
                human_verified=True,
                human_verdict="Recommend",
            )
            summary = export_licensed_corpus(
                [forbidden_eval, valid_traj],
                out_jsonl,
                manifest_out_path=manifest,
                strict=False,
            )
            self.assertEqual(summary["exported_count"], 1)
            self.assertEqual(summary["rejected_count"], 1)
            self.assertGreater(summary["mean_group_diversity"], 0.5)
            rows = [json.loads(ln) for ln in out_jsonl.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(rows[0]["rollout_count"], 5)
            self.assertTrue(rows[0]["expected_rollouts_met"])

    def test_dynamic_penalty_buffer_and_firewall_protection(self) -> None:
        buf = DynamicPenaltyBuffer(audit_interval=5, repetition_threshold=0.5)
        # Step 3 is not an audit interval
        self.assertEqual(buf.audit_rollout_batch(3, ["Wait... what...?", "No... maybe..."]), [])

        # Step 5 triggers audit and mines emergent shortcuts
        batch_step5 = [
            "Wait... are you sure... about the midnight confession?",
            "Maybe... if we wait... the midnight confession changes.",
            "Look... you know... the midnight confession happened.",
            "I signed the Tuesday receipt before noon.",
        ]
        added = buf.audit_rollout_batch(5, batch_step5)
        rule_ids = {r.rule_id for r in added}
        self.assertIn("PEN_CRYPTIC_ELLIPSIS", rule_ids)
        self.assertTrue(any(rid.startswith("PEN_NGRAM_") for rid in rule_ids))

        bad_score = buf.score_rollout_penalties("Well... maybe... the midnight confession was real.")
        clean_score = buf.score_rollout_penalties("Check line four of the Tuesday badge log.")
        self.assertGreater(bad_score["total_penalty"], 0.0)
        self.assertEqual(clean_score["total_penalty"], 0.0)

        for protected in ("learning/corpus_export.py", "learning/evolver.py"):
            with self.assertRaises(VerifierFirewallError):
                VerifierFirewall.assert_patch_allowed([protected])


if __name__ == "__main__":
    unittest.main()
