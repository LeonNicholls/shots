"""Unit tests for the Tier-0 Gemini Decision 1 pre-gate in verify_scene.py."""

import asyncio
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import verify_scene as verify_scene_module  # noqa: E402
from verify_scene import (  # noqa: E402
    VerificationResult,
    _build_phase_decision_questions,
    apply_deterministic_findings,
    verify_scene,
)


def _make_noul_answers(keys, noul=0.95, confidence=0.95, overrides=None):
    answers = {
        k: SimpleNamespace(type="noul", noul=noul, confidence=confidence)
        for k in keys
    }
    if overrides:
        for k, (nv, cv) in overrides.items():
            answers[k] = SimpleNamespace(type="noul", noul=nv, confidence=cv)
    return SimpleNamespace(answers=answers)


class TestDecisionVerifyPregate(unittest.TestCase):
    def setUp(self):
        from PIL import Image as PILImage
        self.tmp = tempfile.TemporaryDirectory()
        self.render = os.path.join(self.tmp.name, "render.png")
        PILImage.new("RGB", (8, 8)).save(self.render)

    def tearDown(self):
        self.tmp.cleanup()

    def test_phase_aware_questions(self):
        q1a = _build_phase_decision_questions("1a")
        q3b = _build_phase_decision_questions("3b")
        self.assertIn("ROOM_STRUCTURE_OK", q1a)
        self.assertNotIn("WALL_MOLDING_CLEARANCE_OK", q1a)
        self.assertIn("WALL_MOLDING_CLEARANCE_OK", q3b)
        self.assertIn("WINDOWS_EXTERIOR_FACADE_OK", q3b)

    def test_fast_path_pass_skips_generative_verifier(self):
        q1a = _build_phase_decision_questions("1a")
        client = mock.MagicMock()
        client.decisions.create.return_value = _make_noul_answers(q1a.keys(), noul=0.95, confidence=0.95)

        with mock.patch("google.genai.Client", return_value=client):
            res = asyncio.run(verify_scene("spec", self.render, "", "", "fake-key", current_phase="1a"))

        self.assertEqual(client.decisions.create.call_count, 1)
        self.assertEqual(client.models.generate_content.call_count, 0)
        self.assertTrue(res.passed)
        self.assertIn("Phase 1a (Shell & Major Assets)", res.summary)

    def test_flagged_check_escalates_to_generative_verifier_with_hints(self):
        q1a = _build_phase_decision_questions("1a")
        client = mock.MagicMock()
        client.decisions.create.return_value = _make_noul_answers(
            q1a.keys(),
            noul=0.95,
            confidence=0.95,
            overrides={"ROOM_STRUCTURE_OK": (0.25, 0.75)},
        )
        ok = mock.MagicMock()
        ok.text = '{"checks": [{"category": "ROOM_STRUCTURE", "status": "FAIL", "details": "Floating door"}], "summary": "Phase 1a (Shell & Major Assets) failed", "passed": false}'
        client.models.generate_content.return_value = ok

        with mock.patch("google.genai.Client", return_value=client):
            res = asyncio.run(verify_scene("spec", self.render, "", "", "fake-key", current_phase="1a"))

        self.assertEqual(client.decisions.create.call_count, 1)
        self.assertEqual(client.models.generate_content.call_count, 1)
        prompt_sent = client.models.generate_content.call_args.kwargs["contents"][-1]
        self.assertIn("ROOM_STRUCTURE_OK (P=0.25", prompt_sent)
        self.assertFalse(res.passed)

    def test_opt_out_env_skips_decisions_api(self):
        client = mock.MagicMock()
        ok = mock.MagicMock()
        ok.text = '{"checks": [], "summary": "Phase 1a (Shell & Major Assets) ok", "passed": true}'
        client.models.generate_content.return_value = ok

        with mock.patch.dict(os.environ, {"OVERLORD_DECISION_VERIFY": "0"}), \
                mock.patch("google.genai.Client", return_value=client):
            res = asyncio.run(verify_scene("spec", self.render, "", "", "fake-key", current_phase="1a"))

        self.assertEqual(client.decisions.create.call_count, 0)
        self.assertEqual(client.models.generate_content.call_count, 1)
        self.assertTrue(res.passed)

    def test_deterministic_audit_still_fails_fast_path_pass(self):
        fast_pass = VerificationResult(passed=True, checks=[], summary="Phase 1a (Shell & Major Assets) passed")
        audited = apply_deterministic_findings(fast_pass, ["FLOATING_PROP_WARNING: mug floats"])
        self.assertFalse(audited.passed)
        self.assertIn("FLOATING_PROP_WARNING", audited.issues_for_agent)


if __name__ == "__main__":
    unittest.main()
