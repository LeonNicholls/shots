"""Tests for 100-Endings Narrative Tension Probe and Blind Speaker-Verification / Subtext Probes."""

from __future__ import annotations

import unittest

from scripts.feature_writer.fountain.parser import parse_fountain
from scripts.feature_writer.runtime.router import MockProvider, ModelRouter
from scripts.feature_writer.verify.tension_probe import _cluster_embeddings, run_tension_probe
from scripts.feature_writer.verify.voice_subtext_probe import (
    run_blind_speaker_verification,
    run_subtext_and_tell_probe,
)


class TestCraftProbes(unittest.TestCase):
    def test_tension_probe_passes_diverse_and_flags_premature_collapse(self) -> None:
        scenes = "\n\n".join(f"INT. ROOM {i} - NIGHT\n\nBeat {i} unfolds." for i in range(1, 9))
        doc = parse_fountain(scenes)

        diverse_router = ModelRouter(provider=MockProvider())
        rep_ok = run_tension_probe(doc, diverse_router, num_sequences=4, num_rollouts=12)
        self.assertTrue(rep_ok.passed)
        self.assertIsNone(rep_ok.premature_collapse_at_seq)
        self.assertGreaterEqual(rep_ok.boundary_points[0].shannon_entropy_bits, 1.2)

        def collapsed_forecast(_model, _pkt):
            return {
                "text": "The detective arrests the accountant in the hallway.",
                "input_tokens": 20,
                "output_tokens": 10,
            }

        flat_router = ModelRouter(provider=MockProvider(handlers={"tension_forecast": collapsed_forecast}))
        rep_bad = run_tension_probe(doc, flat_router, num_sequences=4, num_rollouts=12)
        self.assertFalse(rep_bad.passed)
        self.assertEqual(rep_bad.premature_collapse_at_seq, 1)
        self.assertEqual(rep_bad.issues[0]["code"], "PROBE_PREMATURE_TENSION_COLLAPSE")

    def test_blind_speaker_verification_separates_distinct_and_flags_homogenized(self) -> None:
        distinct_script = (
            "INT. ARCHIVE - DAY\n\n"
            "MARA\nWait—did you sign Tuesday's voucher? Look! Don't dodge it!\n\n"
            "COLE\nFurthermore, subsection fourteen explicitly stipulates statutory archival retention.\n\n"
            "MARA\nWho cares?! You hid the receipt... right? Tell me!\n\n"
            "COLE\nConsequently, every municipal disbursement undergoes quarterly statutory verification.\n\n"
            "MARA\nStop! Can't you just answer?! Why'd you shred it?!\n\n"
            "COLE\nPresumably, procedural compliance remains paramount throughout administrative litigation.\n"
        )
        doc_distinct = parse_fountain(distinct_script)
        sv_ok = run_blind_speaker_verification(doc_distinct, min_lines=3)
        self.assertTrue(sv_ok.passed, msg=f"Distinct voices failed: {sv_ok.to_dict()}")
        self.assertGreaterEqual(sv_ok.voice_differentiability, 0.65)

        flat_script = (
            "INT. ARCHIVE - DAY\n\n"
            "MARA\nI think we should look at the quarterly ledger report carefully now.\n\n"
            "COLE\nI think we should look at the quarterly ledger report carefully now.\n\n"
            "MARA\nWe must review the quarterly ledger report before the meeting starts.\n\n"
            "COLE\nWe must review the quarterly ledger report before the meeting starts.\n\n"
            "MARA\nPlease check the quarterly ledger report on the table right away.\n\n"
            "COLE\nPlease check the quarterly ledger report on the table right away.\n"
        )
        doc_flat = parse_fountain(flat_script)
        sv_bad = run_blind_speaker_verification(doc_flat, min_lines=3)
        self.assertFalse(sv_bad.passed)
        self.assertEqual(sv_bad.issues[0]["code"], "PROBE_VOICE_HOMOGENIZATION")

    def test_subtext_and_tell_probe_catches_somatic_cliches_and_theme_lectures(self) -> None:
        bad_script = (
            "INT. OFFICE - NIGHT\n\n"
            "With a racing heart and tightening chest, Mara stares.\n\n"
            "MARA\nThe truth is that forgiveness is the only currency that matters.\n\n"
            "COLE\nWhat really matters is learning to trust each other.\n"
        )
        doc = parse_fountain(bad_script)
        rep = run_subtext_and_tell_probe(doc, ModelRouter(provider=MockProvider()), use_llm=True)
        self.assertFalse(rep.passed)
        codes = {i["code"] for i in rep.issues}
        self.assertIn("PROBE_SOMATIC_CLICHE_DENSITY", codes)
        self.assertIn("PROBE_EXPLICIT_THEME_LECTURE", codes)
        self.assertIsNotNone(rep.implicature_gap_score)

    def test_anisotropic_dense_embedding_clustering_separates_and_collapses(self) -> None:
        # Simulate dense embeddings sharing strong topical baseline (~0.87 cosine) but diverging in outcome
        def make_vec(d1: float, d2: float, d3: float, d4: float) -> list[float]:
            return [1.0, 0.0, d1, d2, d3, d4]

        diverse_vecs = [
            make_vec(0.38, 0.0, 0.0, 0.0),
            make_vec(0.39, 0.01, 0.0, 0.0),
            make_vec(0.0, 0.38, 0.0, 0.0),
            make_vec(0.0, 0.0, 0.38, 0.0),
            make_vec(0.0, 0.0, 0.0, 0.38),
        ]
        clusters = _cluster_embeddings(diverse_vecs, threshold=0.78)
        self.assertEqual(len(clusters), 4)
        self.assertEqual(clusters[0], [0, 1])

        # Truly collapsed embeddings (~0.99 cosine around one single outcome) collapse to 1 cluster
        collapsed_vecs = [
            [1.0, 0.2, 0.00, 0.0],
            [1.0, 0.2, 0.01, 0.0],
            [1.0, 0.2, 0.00, 0.01],
        ]
        collapsed_clusters = _cluster_embeddings(collapsed_vecs, threshold=0.78)
        self.assertEqual(len(collapsed_clusters), 1)

    def test_tension_probe_disables_thinking_and_filters_empty_forecasts(self) -> None:
        scenes = "\n\n".join(f"INT. ROOM {i} - NIGHT\n\nBeat {i} unfolds." for i in range(1, 5))
        doc = parse_fountain(scenes)

        seen_packets = []
        embed_batches: list[list[str]] = []

        class _TrackingProvider(MockProvider):
            def embed(self, texts: list[str]) -> list[list[float]]:
                embed_batches.append(list(texts))
                return super().embed(texts)

        def _forecast_handler(_model, pkt):
            seen_packets.append(pkt)
            seq_num = (pkt.metadata or {}).get("seq_num")
            r_idx = (pkt.metadata or {}).get("rollout_idx", 0)
            if seq_num == 2:
                return {"text": "   ", "input_tokens": 10, "output_tokens": 0}
            if r_idx % 2 == 0:
                return {"text": "", "input_tokens": 10, "output_tokens": 0}
            return {
                "text": f"Outcome branch {r_idx} escalates in scene {seq_num}.",
                "input_tokens": 10,
                "output_tokens": 12,
            }

        router = ModelRouter(provider=_TrackingProvider(handlers={"tension_forecast": _forecast_handler}))
        rep = run_tension_probe(doc, router, num_sequences=2, num_rollouts=4)

        self.assertTrue(seen_packets)
        for pkt in seen_packets:
            self.assertEqual(pkt.thinking_budget, 0)
            self.assertGreaterEqual(pkt.max_output_tokens, 256)

        # Seq 1 filtered out the 2 empty forecasts; Seq 2 (all-empty) did not call embed([])
        self.assertEqual(len(embed_batches), 1)
        self.assertEqual(len(embed_batches[0]), 2)
        self.assertTrue(all(t.strip() for t in embed_batches[0]))
        self.assertEqual(rep.boundary_points[0].num_rollouts, 2)
        self.assertEqual(rep.boundary_points[1].num_rollouts, 0)
        self.assertEqual(rep.boundary_points[1].num_clusters, 0)
        self.assertEqual(rep.boundary_points[1].shannon_entropy_bits, 0.0)
        self.assertEqual(rep.boundary_points[1].normalized_entropy, 0.0)


if __name__ == "__main__":
    unittest.main()
