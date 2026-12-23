"""Tests for Layer 1 World-State overwrite semantics, CausalPlotDAG, and StoryKG."""

from __future__ import annotations

import json
import unittest

from scripts.feature_writer.engine.schemas import BeatCard
from scripts.feature_writer.engine.state_updater import StateUpdaterAgent
from scripts.feature_writer.fountain.parser import parse_fountain
from scripts.feature_writer.runtime.router import MockProvider, ModelRouter, ModelTier
from scripts.feature_writer.state.kg_ops import CausalPlotDAG, StoryKG
from scripts.feature_writer.state.schemas import (
    CausalEdge,
    CharacterRecord,
    EntityLedger,
    KGEdge,
    LocationRecord,
    OpenObligation,
    OpenObligationsLedger,
    PlotEventNode,
    PropRecord,
    WorldState,
    normalize_character_status,
    normalize_kg_family,
    normalize_obligation_kind,
    normalize_obligation_status,
)


class TestStateAndKG(unittest.TestCase):
    def test_entity_ledger_overwrite_and_alias_resolution(self) -> None:
        ledger = EntityLedger(
            characters={
                "ALICE": CharacterRecord(
                    char_id="ALICE",
                    name="Alice Vance",
                    aliases=["Vance", "Dr. Vance"],
                    status="alive",
                    current_location_id="LAB",
                )
            }
        )
        ledger.apply_diff(
            "S005",
            {
                "characters": {
                    "Dr. Vance": {
                        "status": "incapacitated",
                        "current_location_id": "MEDBAY",
                        "injuries_add": ["sprained_wrist"],
                        "known_fact_ids_add": ["FACT_CODE_BLUE"],
                    }
                },
                "props": {
                    "KEYCARD": {
                        "name": "Master Keycard",
                        "owner_char_id": "Vance",
                        "state": "cracked",
                        "is_chekhov": True,
                    }
                },
            },
        )
        alice = ledger.characters["ALICE"]
        self.assertEqual(alice.status, "incapacitated")
        self.assertEqual(alice.current_location_id, "MEDBAY")
        self.assertEqual(alice.injuries, ["sprained_wrist"])
        self.assertEqual(ledger.props["KEYCARD"].owner_char_id, "ALICE")

    def test_causal_dag_cycle_breaking_and_downstream(self) -> None:
        dag = CausalPlotDAG()
        dag.add_node(PlotEventNode("E1", "S001", 1, "Setup"))
        dag.add_node(PlotEventNode("E2", "S005", 2, "Inciting"))
        dag.add_node(PlotEventNode("E3", "S012", 4, "Midpoint"))
        dag.add_edge(CausalEdge("E1", "E2", "causes", confidence=0.95))
        dag.add_edge(CausalEdge("E2", "E3", "enables", confidence=0.90))
        dag.add_edge(CausalEdge("E3", "E1", "causes", confidence=0.20))

        removed = dag.enforce_acyclic()
        self.assertEqual(len(removed), 1)
        self.assertEqual((removed[0].source_event_id, removed[0].target_event_id), ("E3", "E1"))
        self.assertEqual(dag.topological_order(), ["E1", "E2", "E3"])
        self.assertEqual(dag.downstream_affected_scenes("E2"), ["S005", "S012"])

    def test_story_kg_normalize_and_contradiction_audit(self) -> None:
        ledger = EntityLedger(
            characters={
                "MOTHER": CharacterRecord(char_id="MOTHER", name="Evelyn", aliases=["Mom"], status="dead")
            }
        )
        kg = StoryKG()
        kg.add_edge(KGEdge("Mom", "MOTHER", "Event-Role", "died", scene_id="S001"))
        kg.add_edge(KGEdge("MOTHER", "MOTHER", "Event-Role", "died", scene_id="S001"))
        dropped = kg.normalize_before_merge(ledger)
        self.assertEqual(dropped, 1)
        self.assertEqual(len(kg.edges), 1)
        self.assertEqual(kg.edges[0].source_id, "MOTHER")

        obligations = OpenObligationsLedger()
        obligations.plant(
            OpenObligation(
                obligation_id="OB_LOCKET",
                kind="chekhov",
                description="Silver locket in drawer",
                planted_scene="S001",
            )
        )

        script = (
            "INT. GRAVEYARD - DAY\n\n"
            "Rain falls.\n\n"
            "INT. KITCHEN - NIGHT [[FLASHBACK]]\n\n"
            "MOTHER\nRemember this.\n\n"
            "INT. DINER - DAY\n\n"
            "MOTHER\nPass the salt.\n"
        )
        doc = parse_fountain(script)
        issues = kg.audit_deterministic_contradictions(ledger, obligations=obligations, doc=doc)
        codes = [i["code"] for i in issues]
        self.assertIn("CONT_DEAD_CHARACTER_ACTIVE", codes)
        self.assertIn("CONT_UNCLOSED_CHEKHOV", codes)
        # Flashback scene S002 must NOT trigger dead-character violation, only S003
        dead_scenes = [i["scene_id"] for i in issues if i["code"] == "CONT_DEAD_CHARACTER_ACTIVE"]
        self.assertEqual(dead_scenes, ["S003"])

    def test_enum_normalizers_preserve_strict_record_validation(self) -> None:
        self.assertEqual(normalize_character_status("active"), "alive")
        self.assertEqual(normalize_character_status("deceased"), "dead")
        self.assertEqual(normalize_character_status("wounded"), "incapacitated")
        self.assertEqual(normalize_character_status("disappeared"), "missing")

        self.assertEqual(normalize_obligation_kind("chekhov_gun"), "chekhov")
        self.assertEqual(normalize_obligation_kind("mystery"), "secret")
        self.assertEqual(normalize_obligation_status("resolved"), "paid_off")
        self.assertEqual(normalize_kg_family("interpersonal social"), "Social")

        # Direct strict schema validation remains enforced
        with self.assertRaises(ValueError):
            CharacterRecord(char_id="X", name="X", status="active").validate()

    def test_apply_diff_guards_miskeyed_character_overwrites_and_reroutes_swaps(self) -> None:
        ledger = EntityLedger(
            characters={
                "C1": CharacterRecord(char_id="C1", name="Miriam Graves", presence="on_camera", status="alive"),
                "C2": CharacterRecord(char_id="C2", name="Declan Fletcher", presence="on_camera", status="alive"),
                "C5": CharacterRecord(char_id="C5", name="Voel", presence="voice_only", status="alive"),
            },
            locations={
                "DINER": LocationRecord(loc_id="DINER", canonical_name="Diner"),
                "OFFICE": LocationRecord(loc_id="OFFICE", canonical_name="Captain Office"),
            },
        )
        ledger.apply_diff(
            "E01_C01",
            {
                "characters": {
                    # Swapped opaque ID: patch names Declan Fletcher under C1 -> must re-route to C2
                    "C1": {"name": "Declan Fletcher", "current_location_id": "DINER"},
                    # Background corpse keyed as existing live character C5 -> must be ignored cleanly
                    "C5": {"name": "Unknown Corpse", "status": "dead"},
                }
            },
        )
        self.assertEqual(ledger.characters["C1"].name, "Miriam Graves")
        self.assertEqual(ledger.characters["C2"].name, "Declan Fletcher")
        self.assertEqual(ledger.characters["C2"].current_location_id, "DINER")
        self.assertEqual(ledger.characters["C5"].name, "Voel")
        self.assertEqual(ledger.characters["C5"].status, "alive")

    def test_state_updater_extract_diff_includes_character_names_for_opaque_ids(self) -> None:
        mock = MockProvider()
        updater = StateUpdaterAgent(ModelRouter(provider=mock))
        ws = WorldState(
            entities=EntityLedger(
                characters={
                    "C1": CharacterRecord(char_id="C1", name="Miriam Graves", presence="on_camera", status="alive"),
                    "C5": CharacterRecord(char_id="C5", name="Voel", presence="voice_only", status="alive"),
                }
            )
        )
        card = BeatCard(scene_id="E01_C01", sequence_num=1, slugline="INT. DINER - NIGHT", entering_value="A", exiting_value="B")
        updater.extract_state_diff("E01_C01", "INT. DINER - NIGHT\n\nMIRIAM GRAVES\nCheck it.\n", card, ws)
        call = [c for c in mock.calls if c["purpose"] == "state_diff"][-1]
        self.assertIn("Miriam Graves", call["dynamic_suffix"])
        self.assertIn("Voel (voice_only, status=alive)", call["dynamic_suffix"])

    def test_state_updater_escalates_to_workhorse_then_deterministic_fallback(self) -> None:
        ws = WorldState(
            entities=EntityLedger(
                characters={
                    "C1": CharacterRecord(char_id="C1", name="Miriam Graves", presence="on_camera", status="alive"),
                    "C5": CharacterRecord(char_id="C5", name="Voel", presence="voice_only", status="alive"),
                },
                locations={
                    "LOC-02": LocationRecord(loc_id="LOC-02", canonical_name="Diner", aliases=["DINER"]),
                },
            )
        )
        card = BeatCard(
            scene_id="E01_C01",
            sequence_num=1,
            slugline="INT. DINER - NIGHT",
            entering_value="A",
            exiting_value="B",
            participating_chars=["C1", "C5"],
        )

        # 1) Escalates from FAST to WORKHORSE when FAST fails JSON parsing
        bad_fast = MockProvider(handlers={"state_diff": lambda _m, _p: {"text": '{"characters": {', "finish_reason": "stop", "input_tokens": 10, "output_tokens": 10}})
        good_wh = MockProvider(
            handlers={
                "state_diff": lambda _m, _p: {
                    "text": json.dumps(
                        {
                            "characters": {"C1": {"status": "alive", "current_location_id": "LOC-02"}},
                            "locations": {},
                            "props": {},
                            "facts": {},
                            "kg_edges": [],
                        }
                    ),
                    "finish_reason": "stop",
                    "input_tokens": 10,
                    "output_tokens": 20,
                }
            }
        )
        fast_router = ModelRouter(
            provider=bad_fast,
            tier_models={t.value: "fast-model" for t in ModelTier},
        )
        wh_router = ModelRouter(
            provider=good_wh,
            tier_models={t.value: "wh-model" for t in ModelTier},
        )
        updater = StateUpdaterAgent(fast_router, fallback_router=wh_router)
        diff = updater.extract_state_diff("E01_C01", "INT. DINER - NIGHT\n\nC1\nLook.\n", card, ws)
        self.assertEqual(diff["characters"]["C1"]["current_location_id"], "LOC-02")
        self.assertEqual(len(good_wh.calls), 1)
        self.assertEqual(good_wh.calls[0]["tier"], ModelTier.WORKHORSE.value)

        # 2) Deterministic fallback updates on_camera location & ignores voice_only if both fail
        bad_wh = MockProvider(handlers={"state_diff": lambda _m, _p: {"text": '{"characters": {', "finish_reason": "stop", "input_tokens": 10, "output_tokens": 10}})
        bad_wh_router = ModelRouter(provider=bad_wh, tier_models={t.value: "wh-model" for t in ModelTier})
        updater_fb = StateUpdaterAgent(fast_router, fallback_router=bad_wh_router)
        fb_diff = updater_fb.extract_state_diff("E01_C01", "INT. DINER - NIGHT\n\nC1\nLook.\n", card, ws)
        self.assertEqual(fb_diff["characters"], {"C1": {"status": "alive", "current_location_id": "LOC-02"}})
        self.assertNotIn("C5", fb_diff["characters"])

    def test_entity_ledger_apply_diff_guards_location_ids_and_remote_aliases(self) -> None:
        ledger = EntityLedger(
            characters={
                "CHR-01": CharacterRecord(
                    "CHR-01", "Miriam Graves", presence="on_camera", aliases=["MIRIAM", "CHR-01"]
                ),
                "CHR-07": CharacterRecord(
                    "CHR-07", "Edie Halloran", presence="voice_only", aliases=["HALLORAN", "AUDITOR", "CHR-07"]
                ),
            },
            locations={
                "LOC-01": LocationRecord("LOC-01", "Ashboro County Precinct"),
            },
        )
        ledger.apply_diff(
            "E01_C02",
            {
                "characters": {
                    "LOC-01": {"name": "THE_OFFICE", "status": "alive"},
                    "LOC-03": {"name": "RECORDS", "status": "alive"},
                    "CHR-07 (V.O.)": {"name": "CHR-07 (V.O.)", "status": "alive"},
                    "STATE_AUDITOR": {"name": "STATE_AUDITOR", "status": "alive"},
                    "PA_ANNOUNCER": {"name": "PA_ANNOUNCER", "status": "alive"},
                }
            },
        )
        self.assertNotIn("LOC-01", ledger.characters)
        self.assertNotIn("LOC-03", ledger.characters)
        self.assertNotIn("CHR-07 (V.O.)", ledger.characters)
        self.assertNotIn("STATE_AUDITOR", ledger.characters)
        self.assertEqual(ledger.characters["CHR-07"].name, "Edie Halloran")
        self.assertEqual(ledger.characters["CHR-07"].presence, "voice_only")
        self.assertIn("PA_ANNOUNCER", ledger.characters)
        self.assertEqual(ledger.characters["PA_ANNOUNCER"].presence, "voice_only")

    def test_entity_ledger_resolve_alias_numeric_shorthand(self) -> None:
        ledger = EntityLedger(
            characters={
                "CHR-01": CharacterRecord("CHR-01", "Miriam Graves", presence="on_camera"),
                "CHR-07": CharacterRecord("CHR-07", "Ray Torrance", presence="voice_only"),
                "CHAR_MIRIAM": CharacterRecord("CHAR_MIRIAM", "Miriam Double", presence="on_camera"),
            }
        )
        self.assertEqual(ledger.resolve_alias("C1"), "CHR-01")
        self.assertEqual(ledger.resolve_alias("c01"), "CHR-01")
        self.assertEqual(ledger.resolve_alias("CHR1"), "CHR-01")
        self.assertEqual(ledger.resolve_alias("CHAR-01"), "CHR-01")
        self.assertEqual(ledger.resolve_alias("C7"), "CHR-07")

        # Non-numbered character IDs must not falsely match numeric shorthand
        non_num_ledger = EntityLedger(
            characters={"CHAR_MIRIAM": CharacterRecord("CHAR_MIRIAM", "Miriam Graves")}
        )
        self.assertEqual(non_num_ledger.resolve_alias("C1"), "C1")

        # Ambiguous numeric IDs (two different characters sharing number 1) must not guess
        ambig_ledger = EntityLedger(
            characters={
                "CHR-01": CharacterRecord("CHR-01", "Miriam"),
                "CHAR-01": CharacterRecord("CHAR-01", "Declan"),
            }
        )
        self.assertEqual(ambig_ledger.resolve_alias("C1"), "C1")

    def test_dead_posthumous_voice_only_and_vo_cues_exempted_from_dead_active(self) -> None:
        ledger = EntityLedger(
            characters={
                "CHR-01": CharacterRecord("CHR-01", "Miriam Graves", status="alive", presence="on_camera"),
                "CHR-04": CharacterRecord("CHR-04", "Gavin Callahan", status="dead", presence="on_camera"),
                "CHR-07": CharacterRecord("CHR-07", "Ray Torrance", status="dead", presence="voice_only"),
            }
        )
        kg = StoryKG()

        # 1) Dead voice_only with (O.S.) and dead on_camera with posthumous (V.O.) -> allowed
        ok_script = (
            "INT. DINER - NIGHT\n\n"
            "MIRIAM GRAVES\nListen to the tape.\n\n"
            "RAY TORRANCE (O.S.)\nSomebody on the floor.\n\n"
            "GAVIN CALLAHAN (V.O.)\nI didn't see it.\n"
        )
        ok_issues = kg.audit_deterministic_contradictions(ledger, doc=parse_fountain(ok_script))
        self.assertEqual([i for i in ok_issues if i["code"] == "CONT_DEAD_CHARACTER_ACTIVE"], [])

        # 2) Dead voice_only without extension AND dead on_camera without extension or (O.S.) -> flagged
        bad_script = (
            "INT. DINER - NIGHT\n\n"
            "RAY TORRANCE\nI walked back inside.\n\n"
            "GAVIN CALLAHAN (O.S.)\nStill alive in the hall.\n"
        )
        bad_issues = kg.audit_deterministic_contradictions(ledger, doc=parse_fountain(bad_script))
        dead_cids = [i["entity_id"] for i in bad_issues if i["code"] == "CONT_DEAD_CHARACTER_ACTIVE"]
        self.assertEqual(dead_cids, ["CHR-07", "CHR-04"])

    def test_entity_ledger_deduplicates_props_and_guards_location_ids(self) -> None:
        ledger = EntityLedger(
            characters={"CHAR_SIMONE": CharacterRecord("CHAR_SIMONE", "Simone Lombardi")},
            locations={"anniversary_suite": LocationRecord("anniversary_suite", "Penthouse Suite 1010")},
            props={
                "prop_switchboard_call_log_ledger_book_iv": PropRecord(
                    prop_id="prop_switchboard_call_log_ledger_book_iv",
                    name="Switchboard Call Log Ledger — Book IV",
                    nss_prompt="Leather-bound ledger open on desk, fountain pen across gutter",
                    is_chekhov=True,
                )
            },
        )
        ledger.apply_diff(
            "E01_C02",
            {
                "props": {
                    "PROP_SWITCHBOARD_CALL_LOG_LEDGER_IV": {
                        "name": "PROP_SWITCHBOARD_CALL_LOG_LEDGER_IV",
                        "nss_prompt": "Short stub",
                    },
                    "BOOK_IV": {
                        "name": "Book IV",
                        "nss_prompt": "Book IV ledger",
                    },
                    "anniversary_suite": {
                        "name": "REF-1010-A",
                        "nss_prompt": "A formal document with red CODE-4X stamp",
                    },
                    "CHAR_SIMONE": {
                        "name": "",
                    },
                }
            },
        )
        self.assertEqual(
            ledger.props["prop_switchboard_call_log_ledger_book_iv"].nss_prompt,
            "Leather-bound ledger open on desk, fountain pen across gutter",
        )
        self.assertNotIn("PROP_SWITCHBOARD_CALL_LOG_LEDGER_IV", ledger.props)
        self.assertNotIn("BOOK_IV", ledger.props)
        self.assertIn("BOOK_IV", ledger.props["prop_switchboard_call_log_ledger_book_iv"].aliases)
        self.assertNotIn("anniversary_suite", ledger.props)
        self.assertNotIn("CHAR_SIMONE", ledger.props)
        self.assertIn("prop_ref_1010_a", ledger.props)

    def test_entity_ledger_merges_abbreviated_prop_id_and_preserves_physical_prompt(self) -> None:
        ledger = EntityLedger(
            props={
                "carlo_photograph": PropRecord(
                    prop_id="carlo_photograph",
                    name="Framed photograph of Carlo Lombardi",
                    nss_prompt="A small framed photograph of a man angled away from a banker's lamp.",
                ),
                "prop_ledger": PropRecord(
                    prop_id="prop_ledger",
                    name="The ledger (REF-1010-A)",
                    nss_prompt="A bound ledger with initials and routing marks.",
                ),
            }
        )
        ledger.apply_diff(
            "E01_C03",
            {
                "props": {
                    "PHOTO_CL": {
                        "name": "Carlo's framed photograph",
                        "nss_prompt": "Short photo stub.",
                    },
                    "prop_ledger": {
                        "name": "The ledger (REF-1010-A)",
                        "nss_prompt": (
                            "A bound ledger with initials and routing marks, referenced but not physically present in the elevator."
                        ),
                    },
                }
            },
        )
        self.assertEqual(len(ledger.props), 2)
        self.assertNotIn("PHOTO_CL", ledger.props)
        self.assertIn("PHOTO_CL", ledger.props["carlo_photograph"].aliases)
        self.assertEqual(
            ledger.props["prop_ledger"].nss_prompt,
            "A bound ledger with initials and routing marks.",
        )


if __name__ == "__main__":
    unittest.main()
