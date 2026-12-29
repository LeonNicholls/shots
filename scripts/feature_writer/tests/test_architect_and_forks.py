"""Tests for Phase A ShowrunnerArchitect (6 MUSE artifacts) and S2 ForkSearchEngine."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.feature_writer.engine.architect import ArchitectureValidationError, ShowrunnerArchitect
from scripts.feature_writer.engine.fork_search import AUTHORIAL_PRIORS, ForkSearchEngine
from scripts.feature_writer.engine.schemas import ForkCandidate
from scripts.feature_writer.runtime.router import MockProvider, ModelRouter
from scripts.feature_writer.runtime.store import ProjectStore
from scripts.feature_writer.state.kg_ops import CausalPlotDAG
from scripts.feature_writer.state.schemas import WorldState

REPO_ROOT = Path(__file__).resolve().parents[3]


class TestArchitectAndForks(unittest.TestCase):
    def test_full_six_artifact_progressive_planning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "arch_proj"
            ProjectStore.init_project(proj, slug="audit_night", genre="thriller", budget_tier="low_indie")
            prov = MockProvider()
            router = ModelRouter(provider=prov, usage_ledger_path=Path(tmp) / "u.jsonl")
            arch = ShowrunnerArchitect(
                router, proj, catalog_path=REPO_ROOT / "blender" / "standing_sets_catalog.json"
            )

            c = arch.generate_charter("An auditor discovers her mentor forged a midnight archive log.")
            w = arch.generate_world_rules(c)
            d = arch.generate_character_dossiers(c, w)
            s = arch.generate_plot_spine(c, w, d, use_fork_search=True)
            seq = arch.generate_eight_sequences(c, s)
            cards = arch.generate_beat_cards(c, w, d, seq)

            self.assertEqual(len(seq["sequences"]), 8)
            self.assertEqual(len(cards), 8)
            beat_calls = [call for call in prov.calls if call["purpose"] == "architect_06_beats"]
            self.assertEqual(len(beat_calls), 4)
            self.assertEqual([c["metadata"]["sequence_nums"] for c in beat_calls], [[1, 2], [3, 4], [5, 6], [7, 8]])
            self.assertTrue((proj / "plan" / "forks" / "midpoint_twist.json").exists())

            ws = WorldState.load(proj)
            self.assertIn("MARA", ws.personas)
            self.assertIn("COURTROOM", ws.entities.locations)
            self.assertEqual(ws.entities.locations["COURTROOM"].nss_set_id, "courtroom_main")
            self.assertIn("OB_TAPE", ws.obligations.obligations)

            dag = CausalPlotDAG.from_dict(json.loads((proj / "state" / "plot_dag.json").read_text(encoding="utf-8")))
            self.assertEqual(len(dag.find_cycles()), 0)
            self.assertEqual(len(dag.nodes), 8)

    def test_architect_rejects_subplot_deficit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "bad_spine"
            ProjectStore.init_project(proj, slug="bad", genre="thriller", budget_tier="low_indie")

            def bad_spine_handler(_model, _pkt):
                return {
                    "text": json.dumps(
                        {
                            "catalyst": "C",
                            "midpoint": "M",
                            "all_is_lost": "A",
                            "climax": "X",
                            "planned_flashbacks": 0,
                            "subplots": [{"id": "ONLY_ONE", "summary": "Insufficient"}],
                        }
                    ),
                    "input_tokens": 50,
                    "output_tokens": 50,
                }

            prov = MockProvider(handlers={"architect_04_spine": bad_spine_handler})
            router = ModelRouter(provider=prov, usage_ledger_path=Path(tmp) / "u.jsonl")
            arch = ShowrunnerArchitect(router, proj)
            with self.assertRaises(ArchitectureValidationError) as ctx:
                arch.generate_plot_spine({"genre": "thriller"}, {}, {"characters": []}, use_fork_search=False)
            self.assertEqual(ctx.exception.code, "ARCH_SUBPLOT_DEFICIT")

    def test_fork_search_diversity_and_negative_early_exit(self) -> None:
        def pred_handler(_model, pkt):
            is_pred = pkt.metadata.get("candidate_id", "").startswith("cand_1_")
            return {
                "text": json.dumps({"predictable": is_pred, "reason": "Cliche" if is_pred else "Fresh"}),
                "input_tokens": 20,
                "output_tokens": 15,
            }

        prov = MockProvider(handlers={"fork_predictability": pred_handler})
        router = ModelRouter(provider=prov)
        forks = ForkSearchEngine(router)
        res = forks.explore_fork("climax_fork", "Frozen Bible", "Final hearing confrontation", num_rollouts=5, top_k=3)

        self.assertEqual(len(res["all_candidates"]), 5)
        self.assertEqual(len(res["pruned"]), 1)
        self.assertEqual(len(res["selected"]), 3)
        priors_used = {c["authorial_prior"] for c in res["all_candidates"]}
        self.assertEqual(priors_used, set(AUTHORIAL_PRIORS))

    def test_dossier_and_obligation_enum_normalization(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "norm_proj"
            ProjectStore.init_project(proj, slug="norm", genre="thriller", budget_tier="low_indie")

            def _dossier_handler(_model, _pkt):
                return {
                    "text": json.dumps(
                        {
                            "facts": [{"fact_id": "F1", "summary": "Vault timestamp is forged."}],
                            "characters": [
                                {
                                    "char_id": "MARA",
                                    "name": "Mara Vance",
                                    "status": "active",
                                    "current_location_id": "ARCHIVE",
                                    "hard_prohibitions": ["Never reveals the duplicate key."],
                                },
                                {
                                    "char_id": "COLE",
                                    "name": "Cole Bennett",
                                    "status": "injured",
                                    "current_location_id": "HOSPITAL",
                                    "hard_prohibitions": ["Never apologizes on record."],
                                },
                            ],
                        }
                    ),
                    "input_tokens": 20,
                    "output_tokens": 30,
                }

            def _beats_handler(_model, pkt):
                s_nums = pkt.metadata.get("sequence_nums") or [1]
                cards = [
                    {
                        "scene_id": f"S{n:03d}",
                        "sequence_num": n,
                        "slugline": "INT. ARCHIVE - NIGHT",
                        "entering_value": "Control",
                        "exiting_value": "Doubt",
                    }
                    for n in s_nums
                ]
                obs = (
                    [
                        {
                            "obligation_id": "OB_KEY",
                            "kind": "chekhov_gun",
                            "status": "resolved",
                            "description": "Duplicate key taped under desk.",
                            "planted_scene": "S001",
                        }
                    ]
                    if 1 in s_nums
                    else []
                )
                return {"text": json.dumps({"beat_cards": cards, "obligations": obs}), "input_tokens": 20, "output_tokens": 20}

            prov = MockProvider(
                handlers={"architect_03_dossiers": _dossier_handler, "architect_06_beats": _beats_handler}
            )
            router = ModelRouter(provider=prov, usage_ledger_path=Path(tmp) / "u.jsonl")
            arch = ShowrunnerArchitect(router, proj)
            charter = {"genre": "thriller", "tier": "low_indie", "premise": "Test premise"}
            world = {"immutable_facts": [], "locations": []}
            dossiers = arch.generate_character_dossiers(charter, world)
            seqs = {"sequences": [{"sequence_num": i, "title": f"Seq {i}", "act_num": 1} for i in range(1, 5)]}
            cards = arch.generate_beat_cards(charter, world, dossiers, seqs, sequences_per_chunk=2)

            self.assertEqual(len(cards), 4)
            ws = WorldState.load(proj)
            self.assertEqual(ws.entities.characters["MARA"].status, "alive")
            self.assertEqual(ws.entities.characters["COLE"].status, "incapacitated")
            self.assertEqual(ws.obligations.obligations["OB_KEY"].kind, "chekhov")
            self.assertEqual(ws.obligations.obligations["OB_KEY"].status, "paid_off")

    def test_beat_card_chunking_progressive_split_on_max_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "split_proj"
            ProjectStore.init_project(proj, slug="split", genre="thriller", budget_tier="low_indie")

            seen_chunks: list[list[int]] = []

            def _split_handler(_model, pkt):
                s_nums = list(pkt.metadata.get("sequence_nums") or [])
                seen_chunks.append(s_nums)
                if len(s_nums) > 1:
                    # Simulate a truncated partial JSON response that hits finishReason=MAX_TOKENS
                    return {
                        "text": '{"beat_cards": [{"scene_id": "S001"',
                        "finish_reason": "MAX_TOKENS",
                        "input_tokens": 50,
                        "output_tokens": 8192,
                    }
                n = s_nums[0]
                return {
                    "text": json.dumps(
                        {
                            "beat_cards": [
                                {
                                    "scene_id": f"S{n:03d}",
                                    "sequence_num": n,
                                    "slugline": "INT. OFFICE - NIGHT",
                                    "entering_value": "Order",
                                    "exiting_value": "Chaos",
                                }
                            ],
                            "obligations": [],
                        }
                    ),
                    "finish_reason": "STOP",
                    "input_tokens": 30,
                    "output_tokens": 60,
                }

            prov = MockProvider(handlers={"architect_06_beats": _split_handler})
            router = ModelRouter(provider=prov, usage_ledger_path=Path(tmp) / "u.jsonl")
            arch = ShowrunnerArchitect(router, proj)
            seqs = {"sequences": [{"sequence_num": i, "title": f"Seq {i}", "act_num": 1} for i in range(1, 5)]}
            cards = arch.generate_beat_cards(
                {"genre": "thriller", "tier": "low_indie"},
                {"immutable_facts": [], "locations": []},
                {"characters": [{"char_id": "MARA"}]},
                seqs,
                sequences_per_chunk=2,
            )

            self.assertEqual([c.scene_id for c in cards], ["S001", "S002", "S003", "S004"])
            # Each 2-sequence chunk hits MAX_TOKENS (attempt + 1 retry in call()), then splits into [n] and [n+1]
            self.assertIn([1, 2], seen_chunks)
            self.assertIn([1], seen_chunks)
            self.assertIn([2], seen_chunks)
            self.assertIn([3, 4], seen_chunks)
            self.assertIn([3], seen_chunks)
            self.assertIn([4], seen_chunks)

            # Also splits multi-sequence chunks when a malformed/preamble ValueError occurs on stop
            seen_stop_chunks: list[list[int]] = []

            def _split_on_prose(_model, pkt):
                s_nums = list(pkt.metadata.get("sequence_nums") or [])
                seen_stop_chunks.append(s_nums)
                if len(s_nums) > 1:
                    return {
                        "text": "I'll map the two sequences into scenes.",
                        "finish_reason": "STOP",
                        "input_tokens": 50,
                        "output_tokens": 12,
                    }
                n = s_nums[0]
                return {
                    "text": json.dumps(
                        {
                            "beat_cards": [
                                {
                                    "scene_id": f"S{n:03d}",
                                    "sequence_num": n,
                                    "slugline": "INT. OFFICE - NIGHT",
                                    "entering_value": "Order",
                                    "exiting_value": "Chaos",
                                }
                            ],
                            "obligations": [],
                        }
                    ),
                    "finish_reason": "STOP",
                    "input_tokens": 30,
                    "output_tokens": 60,
                }

            arch2 = ShowrunnerArchitect(ModelRouter(provider=MockProvider(handlers={"architect_06_beats": _split_on_prose})), proj)
            cards2 = arch2.generate_beat_cards(
                {"genre": "thriller", "tier": "low_indie"},
                {"immutable_facts": [], "locations": []},
                {"characters": [{"char_id": "MARA"}]},
                {"sequences": [{"sequence_num": 5, "title": "Seq 5", "act_num": 2}, {"sequence_num": 6, "title": "Seq 6", "act_num": 2}]},
                sequences_per_chunk=2,
            )
            self.assertEqual([c.scene_id for c in cards2], ["S005", "S006"])
            self.assertIn([5], seen_stop_chunks)
            self.assertIn([6], seen_stop_chunks)

    def test_beat_card_coercion_handles_str_and_list_variants(self) -> None:
        from scripts.feature_writer.engine.schemas import BeatCard

        c1 = BeatCard.from_dict(
            {
                "scene_id": "S001",
                "sequence_num": "2",
                "slugline": "INT. SERVER ROOM - NIGHT",
                "entering_value": "Calm",
                "exiting_value": "Exposed",
                "participating_chars": "MARA",
                "private_objectives": "Uncover the scrubbed inference log before dawn.",
                "expected_state_mutations": "CHAR_MARA locates backup tape",
                "obligations_to_plant": "OB_LOG",
                "target_eighths": "12/8",
            }
        )
        self.assertEqual(c1.participating_chars, ["MARA"])
        self.assertEqual(c1.private_objectives, {"MARA": "Uncover the scrubbed inference log before dawn."})
        self.assertEqual(c1.expected_state_mutations, ["CHAR_MARA locates backup tape"])
        self.assertEqual(c1.obligations_to_plant, ["OB_LOG"])
        self.assertEqual(c1.target_eighths, 12)

        c2 = BeatCard.from_dict(
            {
                "scene_id": "S002",
                "sequence_num": 1,
                "slugline": "INT. LAB - DAY",
                "entering_value": "Routine",
                "exiting_value": "Suspicious",
                "participating_chars": ["MARA", "ELIAS"],
                "private_objectives": "MARA: Verify hash; ELIAS: Redirect audit",
            }
        )
        self.assertEqual(c2.private_objectives, {"MARA": "Verify hash", "ELIAS": "Redirect audit"})

        c3 = BeatCard.from_dict(
            {
                "scene_id": "S003",
                "sequence_num": 1,
                "slugline": "INT. LAB - NIGHT",
                "entering_value": "Trust",
                "exiting_value": "Doubt",
                "participating_chars": ["MARA"],
                "private_objectives": [{"char_id": "MARA", "objective": "Copy weights quietly"}],
            }
        )
        self.assertEqual(c3.private_objectives, {"MARA": "Copy weights quietly"})

    def test_beat_chunk_top_level_list_and_checkpoint_resume(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "chk_proj"
            ProjectStore.init_project(proj, slug="chk", genre="thriller", budget_tier="low_indie")

            calls: list[list[int]] = []
            fail_seq2 = {"active": True}

            def _handler(_model, pkt):
                s_nums = list(pkt.metadata.get("sequence_nums") or [])
                calls.append(s_nums)
                n = s_nums[0]
                if n == 2 and fail_seq2["active"]:
                    raise RuntimeError("transient crash on chunk 2")
                # Return a top-level JSON LIST (like kimi-k3.1-pro occasionally emits)
                return {
                    "text": json.dumps(
                        [
                            {
                                "scene_id": f"S{n:03d}",
                                "sequence_num": n,
                                "slugline": "INT. SERVER ROOM - NIGHT",
                                "entering_value": "Trust",
                                "exiting_value": "Doubt",
                                "participating_chars": ["MARA"],
                            }
                        ]
                    ),
                    "finish_reason": "STOP",
                    "input_tokens": 20,
                    "output_tokens": 40,
                }

            seqs = {"sequences": [{"sequence_num": 1, "title": "Seq 1", "act_num": 1}, {"sequence_num": 2, "title": "Seq 2", "act_num": 1}]}
            arch1 = ShowrunnerArchitect(ModelRouter(provider=MockProvider(handlers={"architect_06_beats": _handler})), proj)
            with self.assertRaises(RuntimeError):
                arch1.generate_beat_cards(
                    {"genre": "thriller", "tier": "low_indie"},
                    {"immutable_facts": [], "locations": []},
                    {"characters": [{"char_id": "MARA"}]},
                    seqs,
                    sequences_per_chunk=1,
                )

            partial_path = proj / "plan" / ".06_beat_cards_partial.json"
            self.assertTrue(partial_path.exists())
            self.assertEqual(calls, [[1], [2]])

            # Resume: chunk 1 must be skipped, chunk 2 runs, and partial checkpoint is cleaned up
            fail_seq2["active"] = False
            calls.clear()
            arch2 = ShowrunnerArchitect(ModelRouter(provider=MockProvider(handlers={"architect_06_beats": _handler})), proj)
            cards = arch2.generate_beat_cards(
                {"genre": "thriller", "tier": "low_indie"},
                {"immutable_facts": [], "locations": []},
                {"characters": [{"char_id": "MARA"}]},
                seqs,
                sequences_per_chunk=1,
            )
            self.assertEqual([c.scene_id for c in cards], ["S001", "S002"])
            self.assertEqual(calls, [[2]])
            self.assertFalse(partial_path.exists())
            self.assertTrue((proj / "plan" / "06_beat_cards.json").exists())

    def test_fork_candidate_and_search_handle_nested_dict_quality_score(self) -> None:
        c_overall = ForkCandidate.from_dict(
            {
                "candidate_id": "c1",
                "quality_score": {"overall": 0.88, "rationale": "Strong reversal."},
            }
        )
        self.assertAlmostEqual(c_overall.quality_score, 0.88)

        c_subscores = ForkCandidate.from_dict(
            {
                "candidate_id": "c2",
                "quality_score": {"originality": 0.8, "tension": 0.9},
            }
        )
        self.assertAlmostEqual(c_subscores.quality_score, 0.85)

        c_str = ForkCandidate.from_dict({"candidate_id": "c3", "quality_score": "0.82/1.0"})
        self.assertAlmostEqual(c_str.quality_score, 0.82)

        c_none = ForkCandidate.from_dict({"candidate_id": "c4", "quality_score": None})
        self.assertAlmostEqual(c_none.quality_score, 0.7)

        idx = {"n": 0}

        def _fork_handler(_model, pkt):
            idx["n"] += 1
            return {
                "text": json.dumps(
                    {
                        "candidate_id": f"f_{idx['n']}",
                        "authorial_prior": pkt.metadata.get("prior", "moral_realist"),
                        "title": f"Turn {idx['n']}",
                        "logline": f"Surprise twist number {idx['n']}.",
                        "twist_mechanism": f"Prop flip {idx['n']}",
                        "quality_score": {"originality": 0.82, "tension": 0.92},
                    }
                ),
                "input_tokens": 20,
                "output_tokens": 30,
            }

        prov = MockProvider(handlers={"fork_rollout": _fork_handler})
        engine = ForkSearchEngine(ModelRouter(provider=prov))
        res = engine.explore_fork("midpoint_twist", "sys", "ctx", num_rollouts=3, top_k=2)
        self.assertEqual(len(res["selected"]), 2)
        self.assertAlmostEqual(res["selected"][0]["quality_score"], 0.87)

    def test_architect_grounds_modern_catalog_zones_in_prompt_and_world_state(self) -> None:
        cat_path = REPO_ROOT / "blender" / "standing_sets_catalog.json"
        catalog = json.loads(cat_path.read_text(encoding="utf-8"))
        from scripts.feature_writer.fountain.nss_exporter import _catalog_usable_zones

        pwr_zones = set(_catalog_usable_zones(catalog["sets"]["police_waiting_room"]))

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "arch_zone_ground"
            ProjectStore.init_project(proj, slug="zone_ground", genre="crime", budget_tier="bottle_series")

            def _world_handler(_model, _pkt):
                return {
                    "text": json.dumps(
                        {
                            "immutable_facts": ["Storm locks the county roads."],
                            "locations": [
                                {
                                    "loc_id": "police_waiting_room",
                                    "canonical_name": "Municipal Precinct Waiting Room",
                                    "int_ext": "INT.",
                                    "description": "Cinderblock precinct waiting room.",
                                    "aliases": [],
                                    "nss_set_id": "police_waiting_room",
                                    "nss_size_m": [6.5, 5.5, 2.9],
                                    "nss_walls": {"north": "n", "south": "s", "east": "e", "west": "w"},
                                    "nss_zones": ["intake_counter_zone", "waiting_bench_zone", "entry_door_zone"],
                                    "nss_lighting_preset": "interrogation_box",
                                    "nss_cinematic_trope": "bureaucratic_detention_standoff",
                                }
                            ],
                        }
                    ),
                    "input_tokens": 50,
                    "output_tokens": 50,
                }

            prov = MockProvider(handlers={"architect_02_world": _world_handler})
            router = ModelRouter(provider=prov)
            arch = ShowrunnerArchitect(router, proj, catalog_path=cat_path)
            charter = {
                "format_type": "limited_series",
                "premise": "A small-town cover-up unfolds during an overnight blizzard.",
                "max_unique_locations": 3,
                "prefer_catalog_sets": True,
                "concept_brief": {"suggested_sets": ["police_waiting_room"]},
            }
            world = arch.generate_world_rules(charter)
            world_call = next(c for c in prov.calls if c["purpose"] == "architect_02_world")
            self.assertIn("police_waiting_room:", world_call["dynamic_suffix"])
            self.assertIn("officer_at_desk_zone", world_call["dynamic_suffix"])

            ws = WorldState.load(proj)
            saved_zones = ws.entities.locations["police_waiting_room"].nss_zones
            self.assertTrue(set(saved_zones).issubset(pwr_zones), msg=f"Invalid zones saved: {saved_zones}")
            self.assertNotIn("intake_counter_zone", saved_zones)
            self.assertNotIn("waiting_bench_zone", saved_zones)
            self.assertEqual(world["locations"][0]["nss_zones"], saved_zones)


if __name__ == "__main__":
    unittest.main()
