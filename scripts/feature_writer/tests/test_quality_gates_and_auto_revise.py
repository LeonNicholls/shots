"""Tests for line-producer tag scoping, forensic clock verifier, red-team gate, voice fingerprints, length bands, and auto-revise / revise CLI."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from scripts.feature_writer.cli import build_parser, main as cli_main
from scripts.feature_writer.engine.actor_sandbox import build_actor_context
from scripts.feature_writer.engine.architect import (
    ShowrunnerArchitect,
    detect_duplicate_reversals,
    format_spine_proof_ledger,
)
from scripts.feature_writer.engine.schemas import BeatCard, ImprovBeat, ImprovTranscript
from scripts.feature_writer.engine.writer_agent import (
    ScreenplayWriterAgent,
    _measure_scene_pages,
    format_live_physical_state,
)
from scripts.feature_writer.fountain.parser import parse_fountain
from scripts.feature_writer.runtime.router import MockProvider, ModelRouter
from scripts.feature_writer.runtime.store import ProjectStore
from scripts.feature_writer.runtime.workflow import FeatureWorkflow
from scripts.feature_writer.state.kg_ops import CausalPlotDAG
from scripts.feature_writer.state.schemas import (
    BudgetCharter,
    CharacterRecord,
    LocationRecord,
    PersonaDossier,
    PropRecord,
    WorldState,
)
from scripts.feature_writer.verify.continuity_audit import ContinuityDefect
from scripts.feature_writer.verify.coverage_panel import CrossFamilyCoveragePanel
from scripts.feature_writer.verify.forensic_clock import (
    audit_text_clock_claims,
    verify_forensic_timeline,
)
from scripts.feature_writer.verify.line_producer import analyze_producibility
from scripts.feature_writer.verify.season_audit import run_whole_season_audit


def _make_scene_pages(slugline: str, speaker_a: str, speaker_b: str, exchanges: int) -> str:
    blocks = [slugline, "", "Fluorescent hum fills the quiet room."]
    for i in range(exchanges):
        sp = speaker_a if i % 2 == 0 else speaker_b
        blocks.append(f"{sp}\nCheck log entry {i + 1} before the vault seals at midnight.")
    return "\n\n".join(blocks).strip() + "\n"


class TestQualityGatesAndAutoRevise(unittest.TestCase):
    def test_line_producer_interior_idioms_no_false_positives_and_real_triggers(self) -> None:
        interior_doc = parse_fountain(
            "INT. RIVER COUNTY CORONER'S OFFICE - NIGHT\n\n"
            "Rain taps against the window glass. A pool of amber light hits the desk.\n\n"
            "Mara slams the folder shut. Slams it to the counter. Silence falls across the room.\n\n"
            "Warren lunges for the handle of the dog-eared ledger. A mug of instant coffee topples, flooding the green leather blotter across the flooded counter.\n\n"
            "A framed photograph shows a little girl squinting in the sun. Walter stares at the girl's face.\n\n"
            "Car headlights sweep past the window. She loses her train of thought.\n\n"
            "MARA\nDid the boat crash into the river bridge?\n"
        )
        charter = BudgetCharter.for_preset("thriller", "bottle_series", format_type="limited_series")
        lp_int = analyze_producibility(interior_doc, charter=charter)
        bd = lp_int.scene_breakdowns[0]
        self.assertEqual(bd.derating_multiplier, 1.0)
        self.assertNotIn("water", bd.tags)
        self.assertNotIn("stunt", bd.tags)
        self.assertNotIn("vehicle", bd.tags)
        self.assertNotIn("animal", bd.tags)
        self.assertNotIn("minor", bd.tags)
        self.assertNotIn("LP_BOTTLE_HIGH_RISK_TAG", {i["code"] for i in lp_int.issues})

        real_doc = parse_fountain(
            "EXT. RIVER BRIDGE - NIGHT\n\n"
            "Waves flood the pier.\n\n"
            "INT. SEDAN - NIGHT\n\n"
            "Mara slams Cole into the door as gunfire erupts. He lunges at Mara.\n\n"
            "INT. ARCHIVE - NIGHT\n\n"
            "Water floods the basement floor as a dog barks and a young girl enters.\n"
        )
        lp_real = analyze_producibility(real_doc, charter=charter)
        self.assertIn("water", lp_real.scene_breakdowns[0].tags)
        self.assertIn("vehicle", lp_real.scene_breakdowns[1].tags)
        self.assertIn("stunt", lp_real.scene_breakdowns[1].tags)
        self.assertIn("water", lp_real.scene_breakdowns[2].tags)
        self.assertIn("animal", lp_real.scene_breakdowns[2].tags)
        self.assertIn("minor", lp_real.scene_breakdowns[2].tags)
        self.assertIn("LP_BOTTLE_HIGH_RISK_TAG", {i["code"] for i in lp_real.issues})

    def test_forensic_clock_verifier_and_spine_repair(self) -> None:
        good_spine = {
            "forensic_timeline": [
                {"time_mark": "23:52", "event": "Gate entry", "verified_delta_min": 0},
                {"time_mark": "00:15", "event": "Tap disabled", "verified_delta_min": 23},
            ]
        }
        self.assertTrue(verify_forensic_timeline(good_spine).passed)

        bad_delta_spine = {
            "forensic_timeline": [
                {"time_mark": "23:52", "event": "Gate entry", "verified_delta_min": 0},
                {"time_mark": "00:15", "event": "Tap disabled", "verified_delta_min": 29},
            ]
        }
        rep_delta = verify_forensic_timeline(bad_delta_spine)
        self.assertFalse(rep_delta.passed)
        self.assertEqual(rep_delta.issues[0].code, "CLOCK_DELTA_MISMATCH")
        self.assertEqual(rep_delta.corrected_timeline[1]["verified_delta_min"], 23)

        inv_spine = {
            "forensic_timeline": [
                {"time_mark": "21:15", "event": "Sale logged", "verified_delta_min": 0},
                {"time_mark": "21:14", "event": "Murder occurred", "verified_delta_min": 1},
            ]
        }
        rep_inv = verify_forensic_timeline(inv_spine)
        self.assertFalse(rep_inv.passed)
        self.assertEqual(rep_inv.issues[0].code, "CLOCK_CHRONOLOGY_INVERSION")

        text_issues = audit_text_clock_claims(
            "The log shows 14 minutes between 21:06 and 21:14 before the purge.",
            scene_id="E03_C02",
        )
        self.assertEqual(len(text_issues), 1)
        self.assertEqual(text_issues[0].code, "CLOCK_TEXT_ARITHMETIC_ERROR")
        self.assertEqual(text_issues[0].expected_delta_min, 8)
        self.assertEqual(text_issues[0].claimed_delta_min, 14)

        # Spine generation auto-triggers architect_04_spine_repair on chronology inversion
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "clock_proj"
            ProjectStore.init_project(proj, slug="clk", genre="thriller", budget_tier="bottle_series", format_type="limited_series")

            def _bad_spine_handler(_m: str, _p: Any) -> dict[str, Any]:
                return {
                    "text": json.dumps(
                        {
                            "catalyst": "C",
                            "midpoint": "M",
                            "all_is_lost": "A",
                            "climax": "X",
                            "planned_flashbacks": 1,
                            "subplots": [{"id": "S1", "summary": "a"}, {"id": "S2", "summary": "b"}],
                            "forensic_timeline": [
                                {"time_mark": "21:15", "event": "Receipt printed", "verified_delta_min": 0},
                                {"time_mark": "21:14", "event": "Shot fired", "verified_delta_min": 1},
                            ],
                        }
                    ),
                    "input_tokens": 20,
                    "output_tokens": 20,
                }

            prov = MockProvider(handlers={"architect_04_spine": _bad_spine_handler})
            arch = ShowrunnerArchitect(ModelRouter(provider=prov), proj)
            ch = BudgetCharter.for_preset("thriller", "bottle_series", format_type="limited_series").to_dict()
            spine = arch.generate_plot_spine(ch, {"locations": []}, {"characters": []}, use_fork_search=False)
            self.assertEqual(sum(1 for c in prov.calls if c["purpose"] == "architect_04_spine_repair"), 1)
            self.assertTrue(verify_forensic_timeline(spine).passed)

    def test_beat_card_leverage_dedup_and_redteam_surgical_patch(self) -> None:
        legacy = BeatCard.from_dict(
            {"scene_id": "E01_C01", "sequence_num": 1, "slugline": "INT. LAB - NIGHT", "entering_value": "A", "exiting_value": "B"}
        )
        self.assertEqual(legacy.actor_losing_leverage, "")
        self.assertEqual(legacy.closed_escape_route, "")
        self.assertEqual(legacy.new_constraint_gained, "")

        c1 = BeatCard(
            scene_id="E01_C01",
            sequence_num=1,
            episode_num=1,
            chapter_num=1,
            slugline="INT. LAB - NIGHT",
            entering_value="Calm",
            exiting_value="Exposed",
            epistemic_reversal="Copy differs from original reel.",
            actor_losing_leverage="WARD",
            closed_escape_route="Claiming the backup was unedited",
            new_constraint_gained="Must explain the splice before 04:00 purge",
        )
        c2 = BeatCard(
            scene_id="E02_C01",
            sequence_num=2,
            episode_num=2,
            chapter_num=1,
            slugline="INT. OFFICE - NIGHT",
            entering_value="Doubt",
            exiting_value="Cornered",
            epistemic_reversal="Copy differs from original reel again.",
            actor_losing_leverage="WARD",
            closed_escape_route="Claiming the backup was unedited",
            new_constraint_gained="Must explain the splice before 04:00 purge",
        )
        c3 = BeatCard(
            scene_id="E03_C01",
            sequence_num=3,
            episode_num=3,
            chapter_num=1,
            slugline="INT. INTERROGATION ROOM - NIGHT",
            entering_value="Pressure",
            exiting_value="Rupture",
            epistemic_reversal="Deputy director's pension ledger freezes town receivership.",
            actor_losing_leverage="COLE",
            closed_escape_route="Using union escrow as cover",
            new_constraint_gained="Receivership locks vault access at dawn",
        )
        dups = detect_duplicate_reversals([c1, c2, c3], ModelRouter(provider=MockProvider()))
        self.assertEqual(len(dups), 1)
        self.assertEqual(dups[0]["earlier_scene_id"], "E01_C01")
        self.assertEqual(dups[0]["duplicate_scene_id"], "E02_C01")

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "rt_proj"
            ProjectStore.init_project(proj, slug="rt", genre="thriller", budget_tier="bottle_series", format_type="limited_series")
            ws = WorldState.load(proj)
            ws.entities.characters["MARA"] = CharacterRecord("MARA", "Mara")
            ws.entities.characters["WARD"] = CharacterRecord("WARD", "Ward")
            ws.save(proj)

            def _critic_handler(_m: str, _p: Any) -> dict[str, Any]:
                return {
                    "text": json.dumps(
                        {
                            "passed": False,
                            "findings": [
                                {
                                    "category": "proof_gap",
                                    "severity": "error",
                                    "scene_ids": ["E03_C01"],
                                    "diagnosis": "Only proves tampering, not murder culpability.",
                                    "fix_directive": "Put direct firing-pin match on table in E03_C01.",
                                }
                            ],
                            "spine_patch_needed": False,
                            "spine_fix_directive": "",
                        }
                    ),
                    "input_tokens": 30,
                    "output_tokens": 30,
                }

            def _patch_handler(_m: str, pkt: Any) -> dict[str, Any]:
                patched = []
                for item in pkt.metadata.get("target_cards") or []:
                    copy = dict(item)
                    if copy["scene_id"] == "E02_C01":
                        copy["closed_escape_route"] = "Hiding behind shifted radio logs"
                        copy["epistemic_reversal"] = "Courier keycard revokes Ward's floor clearance."
                    elif copy["scene_id"] == "E03_C01":
                        copy["epistemic_reversal"] = "Firing-pin scratch directly links Cole to the weapon."
                    patched.append(copy)
                return {"text": json.dumps({"beat_cards": patched}), "input_tokens": 20, "output_tokens": 20}

            prov = MockProvider(handlers={"architect_redteam_critic": _critic_handler, "architect_patch_beats": _patch_handler})
            arch = ShowrunnerArchitect(ModelRouter(provider=prov), proj)
            ch = ws.charter.to_dict()
            spine = {"catalyst": "C", "midpoint": "M", "all_is_lost": "A", "climax": "X", "forensic_timeline": []}
            seqs = {"sequences": [{"sequence_num": 1, "episode_num": 1}, {"sequence_num": 2, "episode_num": 2}, {"sequence_num": 3, "episode_num": 3}]}
            _, updated_cards, rt_report = arch.run_redteam_blueprint_gate(
                ch, {"locations": []}, {"characters": [{"char_id": "MARA"}, {"char_id": "WARD"}]}, spine, seqs, [c1, c2, c3]
            )
            self.assertEqual(rt_report["patched_scene_ids"], ["E02_C01", "E03_C01"])
            self.assertEqual(updated_cards[0].epistemic_reversal, c1.epistemic_reversal)
            self.assertEqual(updated_cards[1].closed_escape_route, "Hiding behind shifted radio logs")
            self.assertIn("Firing-pin scratch", updated_cards[2].epistemic_reversal)
            self.assertTrue((proj / "plan" / "06b_redteam_report.json").exists())
            dag = CausalPlotDAG.from_dict(json.loads((proj / "state" / "plot_dag.json").read_text(encoding="utf-8")))
            self.assertIn("EV_E03_C01", dag.nodes)

    def test_redteam_gate_prioritizes_finale_proof_gap_over_early_duplicates(self) -> None:
        c1 = BeatCard(
            scene_id="E01_C01",
            sequence_num=1,
            episode_num=1,
            chapter_num=1,
            slugline="INT. OFFICE - NIGHT",
            entering_value="Calm",
            exiting_value="Doubt",
            epistemic_reversal="Copy differs from original.",
            actor_losing_leverage="WARD",
            closed_escape_route="Claiming backup was clean",
            new_constraint_gained="Must explain splice",
        )
        c2 = BeatCard(
            scene_id="E02_C01",
            sequence_num=2,
            episode_num=2,
            chapter_num=1,
            slugline="INT. OFFICE - NIGHT",
            entering_value="Doubt",
            exiting_value="Cornered",
            epistemic_reversal="Copy differs from original.",
            actor_losing_leverage="WARD",
            closed_escape_route="Claiming backup was clean",
            new_constraint_gained="Must explain splice",
        )
        c6 = BeatCard(
            scene_id="E06_C05",
            sequence_num=6,
            episode_num=6,
            chapter_num=5,
            slugline="INT. COURTROOM - NIGHT",
            entering_value="Trapped",
            exiting_value="Exposed",
            epistemic_reversal="Warrant sealed.",
            actor_losing_leverage="COLE",
            closed_escape_route="Blaming clerk",
            new_constraint_gained="Midnight stay expires",
        )
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "prio_proj"
            ProjectStore.init_project(proj, slug="pr", genre="thriller", budget_tier="bottle_series", format_type="limited_series")

            def _critic(_m: str, _p: Any) -> dict[str, Any]:
                return {
                    "text": json.dumps(
                        {
                            "passed": False,
                            "findings": [
                                {
                                    "category": "proof_gap",
                                    "severity": "error",
                                    "scene_ids": ["E06_C05"],
                                    "diagnosis": "Finale proves tampering only.",
                                    "fix_directive": "Add direct culpability proof in E06_C05.",
                                }
                            ],
                            "spine_patch_needed": False,
                        }
                    ),
                    "input_tokens": 10,
                    "output_tokens": 10,
                }

            prov = MockProvider(handlers={"architect_redteam_critic": _critic})
            arch = ShowrunnerArchitect(ModelRouter(provider=prov), proj)
            ch = BudgetCharter.for_preset("thriller", "bottle_series", format_type="limited_series").to_dict()
            spine = {"catalyst": "C", "midpoint": "M", "all_is_lost": "A", "climax": "X", "forensic_timeline": []}
            seqs = {"sequences": [{"sequence_num": 1}, {"sequence_num": 2}, {"sequence_num": 6}]}
            _, _, rep = arch.run_redteam_blueprint_gate(
                ch, {"locations": []}, {"characters": []}, spine, seqs, [c1, c2, c6], max_patch_cards=1
            )
            self.assertEqual(rep["patched_scene_ids"], ["E06_C05"])

    def test_voice_fingerprint_sandbox_and_episode_drift_feedback(self) -> None:
        ws = WorldState()
        ws.entities.characters["COLE"] = CharacterRecord("COLE", "Cole Mercer")
        ws.personas["COLE"] = PersonaDossier(
            char_id="COLE",
            syntactic_rhythm="Formal unhurried clauses",
            hard_prohibitions=["Never shout"],
            voice_fingerprint={
                "target_words_per_sentence": "long compound (14-20 words)",
                "contraction_policy": "low",
                "question_habit": "rhetorical",
                "forbidden_vocabulary": ["spectrum", "blip"],
            },
        )
        roundtrip = PersonaDossier.from_dict(ws.personas["COLE"].to_dict())
        self.assertEqual(roundtrip.voice_fingerprint["contraction_policy"], "low")

        card = BeatCard("E01_C01", 1, "INT. EXECUTIVE OFFICE - NIGHT", "Calm", "Tense", participating_chars=["COLE"])
        prefix, _ = build_actor_context("COLE", card, ws, [])
        self.assertIn("VOICE FINGERPRINT:", prefix)
        self.assertIn("WITHOUT contractions", prefix)
        self.assertIn("FORBIDDEN VOCABULARY", prefix)
        self.assertIn("<= 45 words", prefix)
        self.assertNotIn("with contractions", prefix)

        # Episode voice drift telemetry + constraint injection on confused speakers
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "drift_proj"
            store = ProjectStore.init_project(proj, slug="dr", genre="thriller", budget_tier="bottle_series", format_type="limited_series")
            ws_p = WorldState.load(proj)
            ws_p.entities.characters["MARA"] = CharacterRecord("MARA", "Mara")
            ws_p.entities.characters["COLE"] = CharacterRecord("COLE", "Cole")
            ws_p.personas["MARA"] = PersonaDossier(
                "MARA", hard_prohibitions=["x"], voice_fingerprint={"contraction_policy": "high", "target_words_per_sentence": "short (4-7 words)"}
            )
            ws_p.personas["COLE"] = PersonaDossier(
                "COLE", hard_prohibitions=["y"], voice_fingerprint={"contraction_policy": "low", "target_words_per_sentence": "long compound (14-20 words)"}
            )
            ws_p.save(proj)
            (proj / "plan" / "06_beat_cards.json").write_text(
                json.dumps(
                    {
                        "beat_cards": [
                            {
                                "scene_id": "E01_C01",
                                "sequence_num": 1,
                                "episode_num": 1,
                                "chapter_num": 1,
                                "slugline": "INT. EXECUTIVE OFFICE - NIGHT",
                                "entering_value": "Calm",
                                "exiting_value": "Tense",
                                "participating_chars": ["MARA", "COLE"],
                                "epistemic_reversal": "Rev 1",
                            },
                            {
                                "scene_id": "E02_C01",
                                "sequence_num": 2,
                                "episode_num": 2,
                                "chapter_num": 1,
                                "slugline": "INT. EXECUTIVE OFFICE - NIGHT",
                                "entering_value": "Tense",
                                "exiting_value": "Exposed",
                                "participating_chars": ["MARA", "COLE"],
                                "epistemic_reversal": "Rev 2",
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            store.commit_step(store.default_run_id(), "arch_06_beats", "phase_a", "Seeded")

            # Identical lines for MARA and COLE so deterministic blind speaker verification flags confusion
            def _same_voice_writer(_m: str, _p: Any) -> dict[str, Any]:
                return {
                    "text": (
                        "INT. EXECUTIVE OFFICE - NIGHT\n\n"
                        "MARA\nCheck the ledger timestamp on line four.\n\n"
                        "COLE\nCheck the ledger timestamp on line four.\n\n"
                        "MARA\nCheck the ledger timestamp on line four.\n\n"
                        "COLE\nCheck the ledger timestamp on line four.\n\n"
                        "MARA\nCheck the ledger timestamp on line four.\n\n"
                        "COLE\nCheck the ledger timestamp on line four.\n"
                    ),
                    "input_tokens": 20,
                    "output_tokens": 20,
                }

            prov = MockProvider(handlers={"writer_scene": _same_voice_writer})
            wf = FeatureWorkflow(proj, ModelRouter(provider=prov))
            res = wf.run_phase_b(dialogue_polish=True)
            self.assertEqual(res["status"], "phase_b_complete")
            self.assertTrue((proj / "verify_reports" / "seq_01_voice_drift.json").exists())
            e2_actor_calls = [c for c in prov.calls if c["purpose"] == "actor_turn" and c["metadata"].get("scene_id") == "E02_C01"]
            self.assertTrue(any("VOICE SEPARATION ALERT" in c["dynamic_suffix"] for c in e2_actor_calls))
            e2_polish_calls = [c for c in prov.calls if c["purpose"] == "dialogue_polish" and c["metadata"].get("scene_id") == "E02_C01"]
            self.assertTrue(any("VOICE SEPARATION ALERT" in c["dynamic_suffix"] for c in e2_polish_calls))

    def test_scene_length_band_enforcement_on_draft_and_polish(self) -> None:
        ws = WorldState()
        ws.charter = BudgetCharter.for_preset("thriller", "bottle_series", format_type="limited_series")
        ws.entities.characters["MARA"] = CharacterRecord("MARA", "Mara")
        ws.entities.characters["COLE"] = CharacterRecord("COLE", "Cole")
        card = BeatCard(
            scene_id="E01_C01",
            sequence_num=1,
            episode_num=1,
            chapter_num=1,
            slugline="INT. EXECUTIVE OFFICE - NIGHT",
            entering_value="Calm",
            exiting_value="Exposed",
            participating_chars=["MARA", "COLE"],
            target_eighths=16,  # 2.0p -> band [1.75, 2.50]
        )
        transcript = ImprovTranscript(
            scene_id="E01_C01",
            beats=[ImprovBeat(1, "MARA", "Points at log.", "Check line four.")],
        )

        # 1) draft_scene retries once via writer_length_adjust when bloated
        bloated_scene = _make_scene_pages("INT. EXECUTIVE OFFICE - NIGHT", "MARA", "COLE", 38)
        on_target_scene = _make_scene_pages("INT. EXECUTIVE OFFICE - NIGHT", "MARA", "COLE", 26)
        self.assertGreater(_measure_scene_pages(bloated_scene), 2.5)
        self.assertGreaterEqual(_measure_scene_pages(on_target_scene), 1.75)
        self.assertLessEqual(_measure_scene_pages(on_target_scene), 2.5)

        prov_draft = MockProvider(
            handlers={
                "writer_scene": lambda _m, _p: {"text": bloated_scene, "input_tokens": 20, "output_tokens": 50},
                "writer_length_adjust": lambda _m, _p: {"text": on_target_scene, "input_tokens": 20, "output_tokens": 40},
            }
        )
        writer = ScreenplayWriterAgent(ModelRouter(provider=prov_draft))
        drafted = writer.draft_scene(card, transcript, ws, writer.build_frozen_bible_prefix(ws))
        self.assertEqual(sum(1 for c in prov_draft.calls if c["purpose"] == "writer_length_adjust"), 1)
        self.assertLessEqual(_measure_scene_pages(drafted), 2.5)

        # 2) polish_scene_dialogue rejects bloated polish after 1 dialogue_length_adjust retry if still out of band
        prov_pol = MockProvider(
            handlers={
                "dialogue_polish": lambda _m, _p: {"text": bloated_scene, "input_tokens": 20, "output_tokens": 50},
                "dialogue_length_adjust": lambda _m, _p: {"text": bloated_scene, "input_tokens": 20, "output_tokens": 50},
            }
        )
        writer_pol = ScreenplayWriterAgent(ModelRouter(provider=prov_pol))
        polished = writer_pol.polish_scene_dialogue(
            "E01_C01",
            on_target_scene,
            card,
            ws,
            writer_pol.build_frozen_bible_prefix(ws),
        )
        self.assertEqual(sum(1 for c in prov_pol.calls if c["purpose"] == "dialogue_length_adjust"), 1)
        self.assertEqual(polished, on_target_scene)

    def test_post_draft_auto_revise_and_standalone_revise_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "rev_proj"
            store = ProjectStore.init_project(
                proj, slug="rev", genre="thriller", budget_tier="bottle_series", format_type="limited_series"
            )
            ws = WorldState.load(proj)
            ws.entities.characters["MARA"] = CharacterRecord("MARA", "Mara")
            ws.entities.characters["COLE"] = CharacterRecord("COLE", "Cole")
            ws.personas["MARA"] = PersonaDossier("MARA", hard_prohibitions=["x"], voice_fingerprint={"contraction_policy": "high"})
            ws.personas["COLE"] = PersonaDossier("COLE", hard_prohibitions=["y"], voice_fingerprint={"contraction_policy": "low"})
            ws.save(proj)
            (proj / "plan" / "06_beat_cards.json").write_text(
                json.dumps(
                    {
                        "beat_cards": [
                            {
                                "scene_id": "E01_C01",
                                "sequence_num": 1,
                                "episode_num": 1,
                                "chapter_num": 1,
                                "slugline": "INT. EXECUTIVE OFFICE - NIGHT",
                                "entering_value": "Calm",
                                "exiting_value": "Tense",
                                "participating_chars": ["MARA", "COLE"],
                                "target_eighths": 16,
                                "epistemic_reversal": "Rev 1",
                            },
                            {
                                "scene_id": "E01_C02",
                                "sequence_num": 1,
                                "episode_num": 1,
                                "chapter_num": 2,
                                "slugline": "INT. EXECUTIVE OFFICE - NIGHT",
                                "entering_value": "Tense",
                                "exiting_value": "Exposed",
                                "participating_chars": ["MARA", "COLE"],
                                "target_eighths": 16,
                                "epistemic_reversal": "Rev 2",
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            s1_orig = _make_scene_pages("INT. EXECUTIVE OFFICE - NIGHT", "MARA", "COLE", 26)
            s2_orig = _make_scene_pages("INT. EXECUTIVE OFFICE - NIGHT", "MARA", "COLE", 38)  # bloated -> PHYS_CHAPTER_LENGTH
            (proj / "script" / "scenes" / "E01_C01.fountain").write_text(s1_orig, encoding="utf-8")
            (proj / "script" / "scenes" / "E01_C02.fountain").write_text(s2_orig, encoding="utf-8")
            ScreenplayWriterAgent.assemble_full_script(proj)
            store.commit_step(store.default_run_id(), "scene_E01_C01", "phase_b_draft", "S1")
            store.commit_step(store.default_run_id(), "scene_E01_C02", "phase_b_draft", "S2")

            # Coverage memo with structured scene_notes parses cleanly
            cov_prov = MockProvider(
                handlers={
                    "coverage_eval": lambda _m, _p: {
                        "text": json.dumps(
                            {
                                "quoted_evidence": ["Check log entry 1."],
                                "cot_diagnostics": "E01_C01 needs proof anchor.",
                                "verdict": "Low Consider",
                                "scene_notes": [
                                    {"scene_id": "E01_C01", "category": "proof_gap", "directive": "Put firing-pin receipt on desk."}
                                ],
                            }
                        ),
                        "input_tokens": 10,
                        "output_tokens": 10,
                    }
                }
            )
            panel = CrossFamilyCoveragePanel("gemini", {"openai": ModelRouter(provider=cov_prov)})
            cov_rep = panel.evaluate_draft(s1_orig)
            self.assertEqual(cov_rep["memos"][0]["scene_notes"][0]["scene_id"], "E01_C01")

            # Seed exports/run_report.json so standalone `revise` picks up saved coverage scene_notes
            (proj / "exports").mkdir(parents=True, exist_ok=True)
            (proj / "exports" / "run_report.json").write_text(
                json.dumps({"verification": {"coverage_panel": cov_rep}}), encoding="utf-8"
            )

            # Dry-run via workflow respects max_scenes=1 and writes preview without mutating scene file
            dry_prov = MockProvider()
            wf = FeatureWorkflow(proj, ModelRouter(provider=dry_prov))
            dry_res = wf.run_post_draft_auto_revise(
                physics_report={"issues": [{"code": "PHYS_CHAPTER_LENGTH", "scene_id": "E01_C02", "message": "Too long."}]},
                coverage_report=cov_rep,
                max_scenes=1,
                dry_run=True,
            )
            self.assertEqual(dry_res["targeted_scenes"], ["E01_C01"])
            self.assertTrue((proj / "exports" / "auto_revise_preview" / "E01_C01.fountain").exists())
            lp_pkt = [c for c in dry_prov.calls if c["purpose"] == "line_polish"]
            self.assertTrue(lp_pkt)

            # Standalone `revise` CLI runs end-to-end with --run-coverage --mock --re-export and writes revise_report.json
            rc = cli_main(["revise", str(proj), "--run-coverage", "--mock", "--re-export", "-q"])
            self.assertEqual(rc, 0)
            self.assertTrue((proj / "exports" / "rev_proj.fdx").exists())
            self.assertTrue((proj / "exports" / "episodes" / "ep01.fdx").exists())
            rev_rep_path = proj / "exports" / "revise_report.json"
            self.assertTrue(rev_rep_path.exists())
            rev_rep = json.loads(rev_rep_path.read_text(encoding="utf-8"))
            self.assertEqual(rev_rep["coverage_before"]["consensus_verdict"], "Low Consider")
            self.assertEqual(rev_rep["coverage_after"]["consensus_verdict"], "High Consider")

            # Empty line_polish output skips before calling dialogue_length_adjust, routes via polish_router, and passes thinking_budget=1024
            captured_packets: list[Any] = []

            def _empty_lp(_m: str, pkt: Any) -> dict[str, Any]:
                captured_packets.append(pkt)
                return {"text": "", "input_tokens": 10, "output_tokens": 0}

            draft_r = ModelRouter(provider=MockProvider())
            polish_r = ModelRouter(provider=MockProvider(handlers={"line_polish": _empty_lp}))
            wf_empty = FeatureWorkflow(proj, draft_r, polish_router=polish_r)
            self.assertIs(wf_empty.reviser.router, polish_r)
            empty_res = wf_empty.run_post_draft_auto_revise(scene_ids=["E01_C01"], max_scenes=1, dry_run=True)
            self.assertEqual(empty_res["revised_scenes"], [])
            self.assertEqual(empty_res["skipped_scenes"][0]["reason"], "empty_or_invalid_fountain")
            self.assertEqual(sum(1 for c in polish_r.provider.calls if c["purpose"] == "dialogue_length_adjust"), 0)
            self.assertEqual(captured_packets[0].thinking_budget, 1024)

            # `run --auto-revise --mock` end-to-end
            proj_run = Path(tmp) / "auto_run_proj"
            rc_run = cli_main(
                [
                    "run",
                    str(proj_run),
                    "--premise",
                    "A forensic audio analyst uncovers a forged mirror tap.",
                    "--format",
                    "limited_series",
                    "--auto-revise",
                    "--max-revise-scenes",
                    "4",
                    "--mock",
                    "-q",
                ]
            )
            self.assertEqual(rc_run, 0)
            run_rep = json.loads((proj_run / "exports" / "run_report.json").read_text(encoding="utf-8"))
            self.assertIn("auto_revise", run_rep)
            self.assertIn("before", run_rep["auto_revise"])
            self.assertIn("after", run_rep["auto_revise"])

    def test_rule_ledger_in_spine_frozen_prefix_and_redteam_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "rule_proj"
            ProjectStore.init_project(
                proj, slug="rl", genre="thriller", budget_tier="bottle_series", format_type="limited_series"
            )
            ws = WorldState.load(proj)
            ws.entities.characters["MARA"] = CharacterRecord("MARA", "Mara")
            ws.personas["MARA"] = PersonaDossier("MARA", hard_prohibitions=["x"])
            ws.save(proj)

            prov = MockProvider()
            arch = ShowrunnerArchitect(ModelRouter(provider=prov), proj)
            ch = ws.charter.to_dict()
            spine = arch.generate_plot_spine(ch, {"locations": []}, {"characters": []}, use_fork_search=False)
            rules = spine.get("rule_ledger") or []
            self.assertGreaterEqual(len(rules), 3)

            rendered = format_spine_proof_ledger(spine)
            self.assertIn("CANONICAL STORY & INSTITUTIONAL RULES", rendered)
            self.assertIn("Dual-Custody Seal", rendered)

            writer = ScreenplayWriterAgent(ModelRouter(provider=prov))
            frozen_prefix = writer.build_frozen_bible_prefix(ws, proj / "plan")
            self.assertIn("CANONICAL STORY & INSTITUTIONAL RULES", frozen_prefix)
            self.assertIn("Diagnostic Direct-Send Port", frozen_prefix)
            # Rule ledger must NOT leak into actor knowledge-masked context
            c_setup = BeatCard("E01_C01", 1, "INT. OFFICE - NIGHT", "Calm", "Tense", participating_chars=["MARA"])
            actor_prefix, _ = build_actor_context("MARA", c_setup, ws, [])
            self.assertNotIn("CANONICAL STORY & INSTITUTIONAL RULES", actor_prefix)

            # Red-team critic receives rule_ledger and prioritizes rule_contradiction findings
            seen_critic_suffixes: list[str] = []

            def _rule_critic(_m: str, pkt: Any) -> dict[str, Any]:
                seen_critic_suffixes.append(pkt.dynamic_suffix)
                return {
                    "text": json.dumps(
                        {
                            "passed": False,
                            "findings": [
                                {
                                    "category": "rule_contradiction",
                                    "severity": "error",
                                    "scene_ids": ["E06_C05"],
                                    "diagnosis": "Bypass used in E06_C05 contradicts R3.",
                                    "fix_directive": "Require Cole's stolen credential + Mara's badge per R3.",
                                }
                            ],
                            "spine_patch_needed": False,
                        }
                    ),
                    "input_tokens": 15,
                    "output_tokens": 15,
                }

            prov_rt = MockProvider(handlers={"architect_redteam_critic": _rule_critic})
            arch_rt = ShowrunnerArchitect(ModelRouter(provider=prov_rt), proj)
            cards = [
                BeatCard(
                    "E01_C01",
                    1,
                    "INT. OFFICE - NIGHT",
                    "A",
                    "B",
                    episode_num=1,
                    chapter_num=1,
                    epistemic_reversal="Setup R1",
                    actor_losing_leverage="WARD",
                    closed_escape_route="Route 1",
                    new_constraint_gained="Constraint 1",
                ),
                BeatCard(
                    "E06_C05",
                    6,
                    "INT. OFFICE - NIGHT",
                    "C",
                    "D",
                    episode_num=6,
                    chapter_num=5,
                    epistemic_reversal="Bypass invoked",
                    actor_losing_leverage="COLE",
                    closed_escape_route="Route 2",
                    new_constraint_gained="Constraint 2",
                ),
            ]
            seqs = {"sequences": [{"sequence_num": 1}, {"sequence_num": 6}]}
            _, _, rt_rep = arch_rt.run_redteam_blueprint_gate(ch, {"locations": []}, {"characters": []}, spine, seqs, cards)
            self.assertTrue(seen_critic_suffixes and "rule_ledger" in seen_critic_suffixes[0])
            self.assertEqual(rt_rep["patched_scene_ids"], ["E06_C05"])

    def test_pair_aware_and_neighbor_aware_revise_and_page_ceiling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "pair_proj"
            store = ProjectStore.init_project(
                proj, slug="prp", genre="thriller", budget_tier="bottle_series", format_type="limited_series"
            )
            ws = WorldState.load(proj)
            ws.charter.target_pages_min = 4
            ws.charter.target_pages_max = 6  # tight total cap so ceiling pressure activates on 4 x 2p scenes (~8p)
            ws.entities.characters["MARA"] = CharacterRecord("MARA", "Mara")
            ws.entities.characters["COLE"] = CharacterRecord("COLE", "Cole")
            ws.personas["MARA"] = PersonaDossier("MARA", hard_prohibitions=["x"])
            ws.personas["COLE"] = PersonaDossier("COLE", hard_prohibitions=["y"])
            ws.save(proj)

            s_ids = ["E01_C01", "E01_C02", "E01_C03", "E06_C05"]
            (proj / "plan" / "06_beat_cards.json").write_text(
                json.dumps(
                    {
                        "beat_cards": [
                            {
                                "scene_id": sid,
                                "sequence_num": 1 if sid.startswith("E01") else 6,
                                "episode_num": 1 if sid.startswith("E01") else 6,
                                "chapter_num": int(sid[-2:]),
                                "slugline": "INT. EXECUTIVE OFFICE - NIGHT",
                                "entering_value": "Calm",
                                "exiting_value": "Tense",
                                "participating_chars": ["MARA", "COLE"],
                                "target_eighths": 16,
                                "epistemic_reversal": f"Reversal for {sid}",
                            }
                            for sid in s_ids
                        ]
                    }
                ),
                encoding="utf-8",
            )
            for sid in s_ids:
                sc_txt = _make_scene_pages("INT. EXECUTIVE OFFICE - NIGHT", "MARA", "COLE", 26)
                (proj / "script" / "scenes" / f"{sid}.fountain").write_text(sc_txt, encoding="utf-8")
                store.commit_step(store.default_run_id(), f"scene_{sid}", "phase_b_draft", f"Seed {sid}")
            ScreenplayWriterAgent.assemble_full_script(proj)

            # CoveragePanel parses related_scene_ids & filters self-references
            cov_prov = MockProvider(
                handlers={
                    "coverage_eval": lambda _m, _p: {
                        "text": json.dumps(
                            {
                                "quoted_evidence": ["Check log entry 1."],
                                "cot_diagnostics": "E06_C05 needs direct-send setup planted in E01_C02; E01_C03 ref.",
                                "verdict": "Low Consider",
                                "scene_notes": [
                                    {
                                        "scene_id": "E06_C05",
                                        "related_scene_ids": ["E01_C02", "E06_C05"],
                                        "category": "proof_gap",
                                        "directive": "Plant the direct-send port in E01_C02 so E06_C05 trigger is earned.",
                                    }
                                ],
                            }
                        ),
                        "input_tokens": 10,
                        "output_tokens": 10,
                    }
                }
            )
            panel = CrossFamilyCoveragePanel("gemini", {"openai": ModelRouter(provider=cov_prov)})
            cov_rep = panel.evaluate_draft("draft")
            note = cov_rep["memos"][0]["scene_notes"][0]
            self.assertEqual(note["related_scene_ids"], ["E01_C02"])

            # Capture line_polish packets to check chronological order, UPDATED partner propagation, neighbors & total page cap
            lp_packets: list[Any] = []

            def _pair_line_polish(_m: str, pkt: Any) -> dict[str, Any]:
                lp_packets.append(pkt)
                sid = pkt.metadata["scene_id"]
                body = _make_scene_pages("INT. EXECUTIVE OFFICE - NIGHT", "MARA", "COLE", 24)
                if sid == "E01_C02":
                    body = body.replace(
                        "Fluorescent hum fills the quiet room.",
                        "MARA spots the red DIRECT-SEND KEYPORT etched beneath the console bezel.",
                    )
                return {"text": body, "input_tokens": 20, "output_tokens": 40}

            rev_prov = MockProvider(handlers={"line_polish": _pair_line_polish})
            wf = FeatureWorkflow(proj, ModelRouter(provider=rev_prov))
            res = wf.run_post_draft_auto_revise(
                coverage_report=cov_rep,
                max_scenes=2,
                dry_run=True,
            )
            # Chronological execution: setup scene E01_C02 revised BEFORE payoff scene E06_C05
            self.assertEqual(res["targeted_scenes"], ["E01_C02", "E06_C05"])
            self.assertEqual(res["revised_scenes"], ["E01_C02", "E06_C05"])
            self.assertEqual(len(lp_packets), 2)

            p_setup, p_payoff = lp_packets[0], lp_packets[1]
            self.assertEqual(p_setup.metadata["scene_id"], "E01_C02")
            self.assertIn("TOTAL SCRIPT PAGE CAP:", p_setup.dynamic_suffix)
            self.assertIn("PARTNER SCENE E06_C05", p_setup.dynamic_suffix)
            self.assertIn("PREVIOUS SCENE E01_C01", p_setup.dynamic_suffix)
            self.assertIn("NEXT SCENE E01_C03", p_setup.dynamic_suffix)

            self.assertEqual(p_payoff.metadata["scene_id"], "E06_C05")
            self.assertIn("PARTNER SCENE E01_C02 (UPDATED THIS PASS)", p_payoff.dynamic_suffix)
            self.assertIn("DIRECT-SEND KEYPORT", p_payoff.dynamic_suffix)
            self.assertIn("PREVIOUS SCENE E01_C03", p_payoff.dynamic_suffix)
            self.assertEqual(res["per_scene"][1]["context_scenes"], ["E01_C02", "E01_C03"])

            # physics_report["total_pages"] triggers TOTAL SCRIPT PAGE CAP even when charter cap exceeds sum of scene weights
            ws.charter.target_pages_max = 72
            ws.save(proj)
            lp_packets_phys: list[Any] = []
            rev_prov2 = MockProvider(
                handlers={
                    "line_polish": lambda _m, pkt: (
                        lp_packets_phys.append(pkt)
                        or {"text": _make_scene_pages("INT. EXECUTIVE OFFICE - NIGHT", "MARA", "COLE", 24), "input_tokens": 20, "output_tokens": 40}
                    )
                }
            )
            wf2 = FeatureWorkflow(proj, ModelRouter(provider=rev_prov2))
            wf2.run_post_draft_auto_revise(
                physics_report={"total_pages": 71, "issues": []},
                scene_ids=["E01_C01"],
                max_scenes=1,
                dry_run=True,
            )
            self.assertIn("TOTAL SCRIPT PAGE CAP: Script is currently 71.0/72 pages", lp_packets_phys[0].dynamic_suffix)

    def test_redteam_gate_chunks_more_than_8_flagged_cards_up_to_16(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "chunk_rt"
            ProjectStore.init_project(
                proj, slug="crt", genre="thriller", budget_tier="bottle_series", format_type="limited_series"
            )
            cards = [
                BeatCard(
                    scene_id=f"E{(i // 2) + 1:02d}_C{(i % 2) + 1:02d}",
                    sequence_num=(i // 2) + 1,
                    episode_num=(i // 2) + 1,
                    chapter_num=(i % 2) + 1,
                    slugline="INT. OFFICE - NIGHT",
                    entering_value="A",
                    exiting_value="B",
                    epistemic_reversal=f"Unique reversal number {i + 100} involving artifact {chr(65 + i)}.",
                    actor_losing_leverage=f"ACTOR_{i}",
                    closed_escape_route=f"Route {i}",
                    new_constraint_gained=f"Constraint {i}",
                )
                for i in range(12)
            ]
            flagged_sids = [c.scene_id for c in cards]

            def _critic(_m: str, _p: Any) -> dict[str, Any]:
                return {
                    "text": json.dumps(
                        {
                            "passed": False,
                            "findings": [
                                {
                                    "category": "rule_contradiction",
                                    "severity": "error",
                                    "scene_ids": flagged_sids,
                                    "diagnosis": "Rule mismatch across 12 scenes.",
                                    "fix_directive": "Sync Rule 4B across all 12 scenes.",
                                }
                            ],
                            "spine_patch_needed": False,
                        }
                    ),
                    "input_tokens": 10,
                    "output_tokens": 10,
                }

            chunk_sizes: list[int] = []

            def _patch(_m: str, pkt: Any) -> dict[str, Any]:
                t_cards = pkt.metadata.get("target_cards") or []
                chunk_sizes.append(len(t_cards))
                out = [{**c, "epistemic_reversal": f"{c['epistemic_reversal']} [SYNCED]"} for c in t_cards]
                return {"text": json.dumps({"beat_cards": out}), "input_tokens": 15, "output_tokens": 15}

            prov = MockProvider(handlers={"architect_redteam_critic": _critic, "architect_patch_beats": _patch})
            arch = ShowrunnerArchitect(ModelRouter(provider=prov), proj)
            ch = BudgetCharter.for_preset("thriller", "bottle_series", format_type="limited_series").to_dict()
            spine = {"catalyst": "C", "midpoint": "M", "all_is_lost": "A", "climax": "X", "forensic_timeline": []}
            seqs = {"sequences": [{"sequence_num": i} for i in range(1, 7)]}
            _, updated_cards, rep = arch.run_redteam_blueprint_gate(ch, {"locations": []}, {"characters": []}, spine, seqs, cards)
            self.assertEqual(chunk_sizes, [8, 4])
            self.assertEqual(len(rep["patched_scene_ids"]), 12)
            self.assertTrue(all("[SYNCED]" in c.epistemic_reversal for c in updated_cards))

    def test_act2b_anti_padding_prompts_and_redteam_wheel_spinning_promotion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "act2b_proj"
            ProjectStore.init_project(
                proj, slug="a2b", genre="thriller", budget_tier="bottle_series", format_type="limited_series"
            )
            ch = BudgetCharter.for_preset("thriller", "bottle_series", format_type="limited_series").to_dict()
            prov = MockProvider()
            arch = ShowrunnerArchitect(ModelRouter(provider=prov), proj)
            spine = {"catalyst": "C", "midpoint": "M", "all_is_lost": "A", "climax": "X", "forensic_timeline": []}

            seqs = arch.generate_eight_sequences(ch, spine)
            seq_calls = [c for c in prov.calls if c["purpose"] == "architect_05_sequences"]
            self.assertIn("ACT II-B ANTI-PADDING", seq_calls[0]["dynamic_suffix"])

            arch._generate_beat_chunk(
                prefix="SYS",
                chunk_seqs=[seqs["sequences"][0]],  # Ep 1
                char_ids=["MARA", "COLE"],
                prior_cards=[],
                prior_obligations=[],
                charter=ch,
            )
            arch._generate_beat_chunk(
                prefix="SYS",
                chunk_seqs=[seqs["sequences"][3]],  # Ep 4 (Act II-B)
                char_ids=["MARA", "COLE"],
                prior_cards=[],
                prior_obligations=[],
                charter=ch,
            )
            beat_calls = [c for c in prov.calls if c["purpose"] == "architect_06_beats"]
            self.assertNotIn("ACT II-B ANTI-PADDING RULE", beat_calls[0]["dynamic_suffix"])
            self.assertIn("ACT II-B ANTI-PADDING RULE", beat_calls[1]["dynamic_suffix"])

            cards = [
                BeatCard("E01_C01", 1, "INT. OFFICE - NIGHT", "A", "B", episode_num=1, chapter_num=1, epistemic_reversal="Initial hook"),
                BeatCard("E04_C05", 4, "INT. OFFICE - NIGHT", "B", "C", episode_num=4, chapter_num=5, epistemic_reversal="Re-verify log"),
                BeatCard("E05_C02", 5, "INT. OFFICE - NIGHT", "C", "D", episode_num=5, chapter_num=2, epistemic_reversal="Failed bid 2"),
            ]

            def _critic(_m: str, pkt: Any) -> dict[str, Any]:
                self.assertIn("Episodes 4-5", pkt.stable_prefix)
                return {
                    "text": json.dumps(
                        {
                            "passed": True,
                            "findings": [
                                {
                                    "category": "wheel_spinning",
                                    "severity": "warn",
                                    "scene_ids": ["E01_C01"],
                                    "diagnosis": "Minor repetition in Ep 1.",
                                    "fix_directive": "Keep Ep 1 unpatched (warn outside Act II-B).",
                                },
                                {
                                    "category": "wheel_spinning",
                                    "severity": "warn",
                                    "scene_ids": ["E04_C05", "E05_C02"],
                                    "diagnosis": "Act II-B spends Ep 4 re-proving Ep 3 and Ep 5 on failed bids.",
                                    "fix_directive": "Stage an irreversible betrayal and sacrifice in E04_C05 and E05_C02.",
                                },
                            ],
                            "spine_patch_needed": False,
                        }
                    ),
                    "input_tokens": 10,
                    "output_tokens": 10,
                }

            prov_rt = MockProvider(handlers={"architect_redteam_critic": _critic})
            arch_rt = ShowrunnerArchitect(ModelRouter(provider=prov_rt), proj)
            _, _, rt_rep = arch_rt.run_redteam_blueprint_gate(ch, {"locations": []}, {"characters": []}, spine, seqs, cards)
            self.assertFalse(rt_rep["passed"])
            self.assertEqual(rt_rep["patched_scene_ids"], ["E04_C05", "E05_C02"])

    def test_phase_b_scene_boundary_handoff_and_live_physical_state(self) -> None:
        ws = WorldState()
        ws.charter = BudgetCharter.for_preset("thriller", "bottle_series", format_type="limited_series")
        ws.entities.locations["CHAMBERS"] = LocationRecord("CHAMBERS", "MAGISTRATE'S CHAMBERS")
        ws.entities.locations["VAULT"] = LocationRecord("VAULT", "DEAD-FILES VAULT")
        ws.entities.characters["MARA"] = CharacterRecord(
            "MARA", "Mara Vance", current_location_id="CHAMBERS", possessions=["brass_key"]
        )
        ws.entities.characters["PRUE"] = CharacterRecord(
            "PRUE", "Prue Hollis", presence="voice_only"
        )
        ws.entities.props["SLIP"] = PropRecord(
            "SLIP", "Pink Warrant Slip", owner_char_id="MARA", location_id="VAULT", state="signed"
        )

        phys_txt = format_live_physical_state(ws)
        self.assertIn("loc=MAGISTRATE'S CHAMBERS", phys_txt)
        self.assertIn("possessions=brass_key", phys_txt)
        self.assertIn("[remote/voice_only]", phys_txt)
        self.assertIn("Pink Warrant Slip: state=signed | holder=MARA | loc=DEAD-FILES VAULT", phys_txt)

        card_2 = BeatCard(
            scene_id="E01_C02",
            sequence_num=1,
            episode_num=1,
            chapter_num=2,
            slugline="INT. DEAD-FILES VAULT - NIGHT",
            entering_value="Locked",
            exiting_value="Exposed",
            participating_chars=["MARA", "COLE", "PRUE"],
            summary="Mara unlocks the steel drawer.",
            epistemic_reversal="Ledger page is missing.",
        )
        card_3 = BeatCard(
            scene_id="E01_C03",
            sequence_num=1,
            episode_num=1,
            chapter_num=3,
            slugline="INT. MAGISTRATE'S CHAMBERS - NIGHT",
            entering_value="Exposed",
            exiting_value="Cornered",
            participating_chars=["MARA", "COLE"],
            summary="Prue faxes Directive 88.",
            epistemic_reversal="Buyout vests at midnight.",
        )
        transcript = ImprovTranscript("E01_C02", beats=[ImprovBeat(1, "MARA", "Unlocks cabinet.", "Empty drawer.")])

        prov = MockProvider()
        writer = ScreenplayWriterAgent(ModelRouter(provider=prov))
        prefix = writer.build_frozen_bible_prefix(ws)
        drafted = writer.draft_scene(
            card_2,
            transcript,
            ws,
            prefix,
            prior_scene_tail="MARA slides the shredded slip into the chute.",
            prior_scene_id="E01_C01",
            next_beat_card=card_3,
            enforce_length_band=False,
        )
        draft_call = [c for c in prov.calls if c["purpose"] == "writer_scene"][0]
        self.assertIn("LIVE PHYSICAL & PROP STATE", draft_call["dynamic_suffix"])
        self.assertIn("PRIOR SCENE CLOSING (E01_C01", draft_call["dynamic_suffix"])
        self.assertIn("NEXT SCENE BOUNDARY (E01_C03", draft_call["dynamic_suffix"])
        self.assertIn("SCENE-BOUNDARY & PROP HANDOFF", draft_call["dynamic_suffix"])

        writer.polish_scene_dialogue(
            "E01_C02",
            drafted,
            card_2,
            ws,
            prefix,
            prior_scene_tail="MARA slides the shredded slip into the chute.",
            prior_scene_id="E01_C01",
            next_beat_card=card_3,
            enforce_length_band=False,
        )
        polish_call = [c for c in prov.calls if c["purpose"] == "dialogue_polish"][0]
        self.assertIn("SCENE-BOUNDARY HANDOFF", polish_call["dynamic_suffix"])
        self.assertIn("NEXT SCENE RESERVED (E01_C03", polish_call["dynamic_suffix"])
        self.assertIn("SCENE-BOUNDARY GUARD", polish_call["dynamic_suffix"])

        # End-to-end Phase B wires a 22-line prior_tail + next_beat_card into scenes and FastRevisionEngine enforces boundary discipline
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "pb_handoff"
            store = ProjectStore.init_project(
                proj, slug="pbh", genre="thriller", budget_tier="bottle_series", format_type="limited_series"
            )
            ws_p = WorldState.load(proj)
            ws_p.entities.characters["MARA"] = CharacterRecord("MARA", "Mara Vance", current_location_id="CHAMBERS")
            ws_p.entities.characters["COLE"] = CharacterRecord("COLE", "Cole Mercer", current_location_id="CHAMBERS")
            ws_p.entities.locations["CHAMBERS"] = LocationRecord("CHAMBERS", "MAGISTRATE'S CHAMBERS")
            ws_p.personas["MARA"] = PersonaDossier("MARA", hard_prohibitions=["Never confess"])
            ws_p.personas["COLE"] = PersonaDossier("COLE", hard_prohibitions=["Never raise voice"])
            ws_p.save(proj)
            (proj / "plan" / "06_beat_cards.json").write_text(
                json.dumps(
                    {
                        "beat_cards": [
                            {
                                "scene_id": "E01_C01",
                                "sequence_num": 1,
                                "episode_num": 1,
                                "chapter_num": 1,
                                "slugline": "INT. MAGISTRATE'S CHAMBERS - NIGHT",
                                "entering_value": "Calm",
                                "exiting_value": "Locked",
                                "participating_chars": ["MARA", "COLE"],
                                "summary": "Mara seals the pneumatic cap.",
                                "epistemic_reversal": "Tube jams at 18:15.",
                            },
                            card_2.to_dict(),
                            card_3.to_dict(),
                        ]
                    }
                ),
                encoding="utf-8",
            )
            store.commit_step(store.default_run_id(), "arch_06_beats", "phase_a", "Seeded")

            early_marker = "EARLY_CLOSING_MARKER_BEFORE_LAST_6_LINES"
            s1_text = (
                "INT. MAGISTRATE'S CHAMBERS - NIGHT\n\n"
                f"Mara pulls the lever and {early_marker}.\n\n"
                + "\n".join(f"{'MARA' if i % 2 == 0 else 'COLE'}\nCheck entry {i}.\n" for i in range(6))
            )

            def _writer_by_scene(_m: str, pkt: Any) -> dict[str, Any]:
                if pkt.metadata.get("scene_id") == "E01_C01":
                    return {"text": s1_text, "input_tokens": 10, "output_tokens": 20}
                return {
                    "text": "INT. DEAD-FILES VAULT - NIGHT\n\nMARA\nWhere is the ledger?\n\nCOLE\nLocked.\n",
                    "input_tokens": 10,
                    "output_tokens": 15,
                }

            prov_pb = MockProvider(
                handlers={
                    "writer_scene": _writer_by_scene,
                    "dialogue_polish": lambda _m, pkt: {
                        "text": str(pkt.metadata.get("original_scene") or s1_text),
                        "input_tokens": 10,
                        "output_tokens": 15,
                    },
                }
            )
            wf = FeatureWorkflow(proj, ModelRouter(provider=prov_pb))
            res = wf.run_phase_b(dialogue_polish=True)
            self.assertEqual(res["status"], "phase_b_complete")

            c2_draft = [c for c in prov_pb.calls if c["purpose"] == "writer_scene" and c["metadata"].get("scene_id") == "E01_C02"][0]
            self.assertIn("PRIOR SCENE CLOSING (E01_C01", c2_draft["dynamic_suffix"])
            self.assertIn(early_marker, c2_draft["dynamic_suffix"])
            self.assertIn("NEXT SCENE BOUNDARY (E01_C03", c2_draft["dynamic_suffix"])

            c2_pol = [c for c in prov_pb.calls if c["purpose"] == "dialogue_polish" and c["metadata"].get("scene_id") == "E01_C02"][0]
            self.assertIn(early_marker, c2_pol["dynamic_suffix"])
            self.assertIn("NEXT SCENE RESERVED (E01_C03", c2_pol["dynamic_suffix"])

            wf.reviser.revise_scope_1_line_polish(
                "E01_C02",
                s1_text,
                [ContinuityDefect("E01_C02", "factual", "COV_PROOF_GAP", "error", 1, "Fix handoff.")],
                "PREFIX",
                continuity_context=[("PREVIOUS SCENE E01_C01", "Earlier text")],
            )
            lp_call = [c for c in prov_pb.calls if c["purpose"] == "line_polish"][0]
            self.assertIn("SCENE-BOUNDARY DISCIPLINE", lp_call["dynamic_suffix"])

    def test_phase_a_simplified_rules_5beat_arcs_and_anti_tic_prompts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "simp_a"
            ProjectStore.init_project(
                proj, slug="sa", genre="thriller", budget_tier="bottle_series", format_type="limited_series"
            )
            ch = BudgetCharter.for_preset("thriller", "bottle_series", format_type="limited_series").to_dict()
            prov = MockProvider()
            arch = ShowrunnerArchitect(ModelRouter(provider=prov), proj)

            dossiers = arch.generate_character_dossiers(ch, {"locations": []})
            dos_call = [c for c in prov.calls if c["purpose"] == "architect_03_dossiers"][0]
            self.assertIn("WORLDVIEW", dos_call["dynamic_suffix"])
            self.assertIn("verbal tics", dos_call["dynamic_suffix"])

            spine = arch.generate_plot_spine(ch, {"locations": []}, dossiers, use_fork_search=False)
            sp_call = [c for c in prov.calls if c["purpose"] == "architect_04_spine"][0]
            self.assertIn("MAX 3 rules", sp_call["dynamic_suffix"])

            seqs = arch.generate_eight_sequences(ch, spine)
            seq_call = [c for c in prov.calls if c["purpose"] == "architect_05_sequences"][0]
            self.assertIn("5-BEAT EPISODIC ESCALATION", seq_call["dynamic_suffix"])

            arch._generate_beat_chunk(
                prefix="SYS",
                chunk_seqs=[seqs["sequences"][0]],
                char_ids=["MARA", "COLE"],
                prior_cards=[],
                prior_obligations=[],
                charter=ch,
            )
            beat_call = [c for c in prov.calls if c["purpose"] == "architect_06_beats"][0]
            self.assertIn("5-BEAT EPISODE ARC", beat_call["dynamic_suffix"])

            seen_critic_prefixes: list[str] = []

            def _rt_critic(_m: str, pkt: Any) -> dict[str, Any]:
                seen_critic_prefixes.append(pkt.stable_prefix)
                return {"text": json.dumps({"passed": True, "findings": []}), "input_tokens": 10, "output_tokens": 10}

            prov_rt = MockProvider(handlers={"architect_redteam_critic": _rt_critic})
            arch_rt = ShowrunnerArchitect(ModelRouter(provider=prov_rt), proj)
            cards = [
                BeatCard("E01_C01", 1, "INT. OFFICE - NIGHT", "A", "B", episode_num=1, chapter_num=1, epistemic_reversal="Flip 1")
            ]
            arch_rt.run_redteam_blueprint_gate(ch, {"locations": []}, dossiers, spine, seqs, cards)
            self.assertIn("rule bloat", seen_critic_prefixes[0])

    def test_whole_season_audit_and_audit_season_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "sa_proj"
            store = ProjectStore.init_project(
                proj, slug="sap", genre="thriller", budget_tier="bottle_series", format_type="limited_series"
            )
            ws = WorldState.load(proj)
            ws.entities.characters["MARA"] = CharacterRecord("MARA", "Mara Vance")
            ws.entities.characters["COLE"] = CharacterRecord("COLE", "Cole Mercer")
            ws.entities.characters["PRUE"] = CharacterRecord("PRUE", "Prue Hollis", presence="voice_only")
            ws.save(proj)
            for ep, ch_n in ((1, 1), (3, 4)):
                sid = f"E{ep:02d}_C{ch_n:02d}"
                (proj / "script" / "scenes" / f"{sid}.fountain").write_text(
                    _make_scene_pages("INT. ANNEX - NIGHT", "MARA", "COLE", 8), encoding="utf-8"
                )
            ScreenplayWriterAgent.assemble_full_script(proj)
            store.commit_step(store.default_run_id(), "seed", "phase_b_draft", "Seeded")

            sa_prov = MockProvider(
                handlers={
                    "season_continuity_audit": lambda _m, pkt: {
                        "text": json.dumps(
                            {
                                "passed": False,
                                "summary": "Found E01 clock slip and E03 prop replay.",
                                "findings": [
                                    {
                                        "category": "prop_custody",
                                        "severity": "error",
                                        "scene_ids": ["E03_C04"],
                                        "diagnosis": "Shredded slip reappears in C04.",
                                        "fix_directive": "Keep slip shredded after C03.",
                                    }
                                ],
                            }
                        ),
                        "input_tokens": 30,
                        "output_tokens": 20,
                    }
                }
            )
            doc = parse_fountain((proj / "script" / "full_script.fountain").read_text(encoding="utf-8"))
            rep = run_whole_season_audit(doc, ws, ModelRouter(provider=sa_prov), project_dir=proj, plan_dir=proj / "plan")
            self.assertFalse(rep.passed)
            self.assertEqual(rep.episodes_flagged, [3])
            self.assertIn("Keep slip shredded after C03.", rep.episode_directives[3][0])

            rc = cli_main(["audit-season", str(proj), "--mock", "-q"])
            self.assertEqual(rc, 0)
            sa_file = proj / "exports" / "season_audit_report.json"
            self.assertTrue(sa_file.exists())
            sa_json = json.loads(sa_file.read_text(encoding="utf-8"))
            self.assertTrue(sa_json["passed"])

    def test_episode_level_showrunner_polish_and_episode_revise_cli(self) -> None:
        ws = WorldState()
        ws.charter = BudgetCharter.for_preset("thriller", "bottle_series", format_type="limited_series")
        ws.entities.characters["MARA"] = CharacterRecord("MARA", "Mara Vance")
        ws.entities.characters["COLE"] = CharacterRecord("COLE", "Cole Mercer")

        s1 = _make_scene_pages("INT. CHAMBERS - NIGHT", "MARA", "COLE", 24)
        s2 = _make_scene_pages("INT. VAULT - NIGHT", "MARA", "COLE", 24)
        ep_scenes = [
            ("E01_C01", s1, BeatCard("E01_C01", 1, "INT. CHAMBERS - NIGHT", "A", "B", episode_num=1, chapter_num=1, target_eighths=16)),
            ("E01_C02", s2, BeatCard("E01_C02", 1, "INT. VAULT - NIGHT", "B", "C", episode_num=1, chapter_num=2, target_eighths=16)),
        ]

        # Test valid JSON unpacking + individual chapter fallback on degenerate second scene
        s1_rewritten = _make_scene_pages("INT. CHAMBERS - NIGHT", "MARA", "COLE", 22).replace("Check log entry 1", "Line rewritten smoothly 1")
        sr_prov = MockProvider(
            handlers={
                "showrunner_episode_polish": lambda _m, _p: {
                    "text": json.dumps(
                        {
                            "episode_summary": "Mara locks the vault key inside Chambers.",
                            "scenes": [
                                {"scene_id": "E01_C01", "fountain": s1_rewritten},
                                {"scene_id": "E01_C02", "fountain": "INVALID"},  # triggers per-chapter fallback
                            ],
                        }
                    ),
                    "input_tokens": 50,
                    "output_tokens": 80,
                }
            }
        )
        writer = ScreenplayWriterAgent(ModelRouter(provider=sr_prov))
        ep_res = writer.polish_episode_showrunner(
            1,
            ep_scenes,
            ws,
            writer.build_frozen_bible_prefix(ws),
            episode_directives=["[prop_custody] Track key custody cleanly."],
            target_episode_pages=(3.5, 5.0),
            enforce_length_band=False,
        )
        self.assertEqual(ep_res["changed_scenes"], ["E01_C01"])
        self.assertEqual(ep_res["fallback_scenes"][0]["scene_id"], "E01_C02")
        self.assertIn("Line rewritten smoothly 1", ep_res["scenes"]["E01_C01"])
        self.assertEqual(ep_res["scenes"]["E01_C02"], s2)

        # CLI: `run --showrunner-model ... --mock` auto-disables per-scene dialogue_polish and runs episode-scope auto_revise
        with tempfile.TemporaryDirectory() as tmp:
            proj_run = Path(tmp) / "sr_run"
            rc_run = cli_main(
                [
                    "run",
                    str(proj_run),
                    "--premise",
                    "A forensic audio analyst intercepts a mirror tap.",
                    "--format",
                    "limited_series",
                    "--showrunner-model",
                    "mock:gemini-4-neon",
                    "--auto-revise",
                    "--mock",
                    "-q",
                ]
            )
            self.assertEqual(rc_run, 0)
            rep = json.loads((proj_run / "exports" / "run_report.json").read_text(encoding="utf-8"))
            self.assertFalse(rep["routing"]["polish"]["enabled"])
            self.assertTrue(rep["routing"]["showrunner"]["enabled"])
            self.assertIn("showrunner_polish", rep)
            self.assertEqual(rep["auto_revise"]["scope"], "episode")
            self.assertIsNotNone(rep["verification"]["season_audit"])

            # Standalone `revise` defaults to episode scope + season_audit on limited_series projects
            rc_rev = cli_main(["revise", str(proj_run), "--episodes", "1", "--re-export", "--mock", "-q"])
            self.assertEqual(rc_rev, 0)
            rev_rep = json.loads((proj_run / "exports" / "revise_report.json").read_text(encoding="utf-8"))
            self.assertEqual(rev_rep["scope"], "episode")
            self.assertEqual(rev_rep["targeted_episodes"], [1])
            self.assertIn("season_audit", rev_rep)
            self.assertTrue((proj_run / "exports" / "episodes" / "ep01.fdx").exists())

    def test_showrunner_voice_contrast_guard_and_episode_revise_dedup_and_cli_defaults(self) -> None:
        # 1. CLI defaults for --max-revise-episodes and --max-episodes are both 6
        parser = build_parser()
        run_args = parser.parse_args(["run", "proj_tmp", "--premise", "Test"])
        self.assertEqual(run_args.max_revise_episodes, 6)
        rev_args = parser.parse_args(["revise", "proj_tmp"])
        self.assertEqual(rev_args.max_episodes, 6)

        # 2. polish_episode_showrunner injects CAST VOICE CONTRAST + VOICE CONTRAST GUARD
        ws = WorldState()
        ws.charter = BudgetCharter.for_preset("thriller", "bottle_series", format_type="limited_series")
        ws.entities.characters["MARA"] = CharacterRecord("MARA", "Mara Vance")
        ws.entities.characters["COLE"] = CharacterRecord("COLE", "Cole Mercer")
        ws.personas["MARA"] = PersonaDossier(
            "MARA",
            syntactic_rhythm="Blunt staccato fragments",
            hard_prohibitions=["Never hedge"],
            voice_fingerprint={"contraction_policy": "high", "target_words_per_sentence": 7},
        )
        ws.personas["COLE"] = PersonaDossier(
            "COLE",
            syntactic_rhythm="Elevated formal clauses",
            hard_prohibitions=["Never use slang"],
            voice_fingerprint={"contraction_policy": "none", "target_words_per_sentence": 19},
        )
        s1 = _make_scene_pages("INT. CHAMBERS - NIGHT", "MARA", "COLE", 24)
        sr_packets: list[Any] = []
        sr_prov = MockProvider(
            handlers={
                "showrunner_episode_polish": lambda _m, pkt: (
                    sr_packets.append(pkt)
                    or {
                        "text": json.dumps(
                            {
                                "episode_summary": "Episode summary.",
                                "scenes": [{"scene_id": "E01_C01", "fountain": s1}],
                            }
                        ),
                        "input_tokens": 20,
                        "output_tokens": 20,
                    }
                )
            }
        )
        writer = ScreenplayWriterAgent(ModelRouter(provider=sr_prov))
        writer.polish_episode_showrunner(
            1,
            [("E01_C01", s1, BeatCard("E01_C01", 1, "INT. CHAMBERS - NIGHT", "A", "B", episode_num=1, chapter_num=1))],
            ws,
            writer.build_frozen_bible_prefix(ws),
            target_episode_pages=(1.8, 2.5),
            enforce_length_band=False,
        )
        self.assertEqual(len(sr_packets), 1)
        dyn = sr_packets[0].dynamic_suffix
        self.assertIn("CAST VOICE CONTRAST (PRESERVE STRICTLY):", dyn)
        self.assertIn("VOICE CONTRAST GUARD:", dyn)
        self.assertIn("- MARA:", dyn)
        self.assertIn("contractions=high", dyn)
        self.assertIn("- COLE:", dyn)
        self.assertIn("contractions=none", dyn)

        # 3. run_episode_level_revise deduplicates season_audit findings vs episode_directives,
        #    scopes multi-episode scene IDs cleanly, and revises up to 6 episodes by default
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "ep_dedup"
            store = ProjectStore.init_project(
                proj, slug="ed", genre="thriller", budget_tier="bottle_series", format_type="limited_series"
            )
            ws_p = WorldState.load(proj)
            ws_p.entities.characters["MARA"] = CharacterRecord("MARA", "Mara Vance")
            ws_p.entities.characters["COLE"] = CharacterRecord("COLE", "Cole Mercer")
            ws_p.save(proj)
            for ep in range(1, 5):
                sid = f"E{ep:02d}_C01"
                (proj / "script" / "scenes" / f"{sid}.fountain").write_text(
                    _make_scene_pages("INT. ANNEX - NIGHT", "MARA", "COLE", 10), encoding="utf-8"
                )
            ScreenplayWriterAgent.assemble_full_script(proj)
            store.commit_step(store.default_run_id(), "seed", "phase_b_draft", "Seeded")

            captured_by_ep: dict[int, list[str]] = {}

            def _rev_ep(_m: str, pkt: Any) -> dict[str, Any]:
                ep_n = int(pkt.metadata["episode_num"])
                ep_scenes = pkt.metadata["episode_scenes"]
                captured_by_ep[ep_n] = [
                    line for line in pkt.dynamic_suffix.splitlines() if "season_audit" in line
                ]
                return {
                    "text": json.dumps({"episode_summary": f"Ep {ep_n} done.", "scenes": ep_scenes}),
                    "input_tokens": 20,
                    "output_tokens": 20,
                }

            wf = FeatureWorkflow(proj, ModelRouter(provider=MockProvider(handlers={"showrunner_episode_polish": _rev_ep})))
            season_audit = {
                "passed": False,
                "findings": [
                    {
                        "category": "prop_custody",
                        "severity": "error",
                        "episode_nums": [1, 2, 3, 4],
                        "scene_ids": ["E01_C01", "E02_C01", "E03_C01", "E04_C01"],
                        "diagnosis": "Slips yanked repeatedly.",
                        "fix_directive": "Keep slips in Mara's pocket after E01_C01.",
                    }
                ],
                "episode_directives": {
                    "1": ["[prop_custody] (E01_C01, E02_C01, E03_C01, E04_C01) Keep slips in Mara's pocket after E01_C01."],
                    "2": ["[prop_custody] (E01_C01, E02_C01, E03_C01, E04_C01) Keep slips in Mara's pocket after E01_C01."],
                    "3": ["[prop_custody] (E01_C01, E02_C01, E03_C01, E04_C01) Keep slips in Mara's pocket after E01_C01."],
                    "4": ["[prop_custody] (E01_C01, E02_C01, E03_C01, E04_C01) Keep slips in Mara's pocket after E01_C01."],
                },
            }
            res = wf.run_episode_level_revise(season_audit=season_audit, dry_run=True)
            self.assertEqual(res["targeted_episodes"], [1, 2, 3, 4])
            for ep_entry in res["per_episode"]:
                sa_dirs = [d for d in ep_entry["directives_targeted"] if "season_audit" in d]
                self.assertEqual(len(sa_dirs), 1, f"Expected single deduplicated directive in Ep {ep_entry['episode_num']}, got {sa_dirs}")
                self.assertIn(f"this episode: E{ep_entry['episode_num']:02d}_C01; across:", sa_dirs[0])
                self.assertEqual(len(captured_by_ep[ep_entry["episode_num"]]), 1)

    def test_spine_cast_fact_lock_and_non_verbatim_cadence_samples(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "lock_proj"
            ProjectStore.init_project(
                proj, slug="lp", genre="thriller", budget_tier="bottle_series", format_type="limited_series"
            )
            ch = BudgetCharter.for_preset("thriller", "bottle_series", format_type="limited_series").to_dict()
            prov = MockProvider()
            arch = ShowrunnerArchitect(ModelRouter(provider=prov), proj)
            dossiers = {
                "facts": [
                    {
                        "fact_id": "fact_01",
                        "summary": "Whistleblower Toby Finch exposed Chief Justice Henderson's kickback.",
                    }
                ],
                "characters": [
                    {
                        "char_id": "char_walter",
                        "name": "Walter Sato",
                        "presence": "on_camera",
                        "conscious_objective": "Protect his pension and stall until midnight.",
                    },
                    {
                        "char_id": "char_blythe",
                        "name": "Clerk Blythe",
                        "presence": "voice_only",
                        "voice_profile": "Crisp appellate clerk on intercom.",
                    },
                ],
            }
            arch.generate_plot_spine(ch, {"locations": []}, dossiers, use_fork_search=False)
            sp_call = [c for c in prov.calls if c["purpose"] == "architect_04_spine"][-1]
            dyn = sp_call["dynamic_suffix"]
            self.assertIn("CANONICAL CAST (IMMUTABLE NAMES & ROLES):", dyn)
            self.assertIn("Walter Sato [on_camera]", dyn)
            self.assertIn("Clerk Blythe [voice_only]", dyn)
            self.assertIn("ESTABLISHED DOSSIER FACTS (IMMUTABLE OFF-SCREEN NAMES & PREMISE FACTS):", dyn)
            self.assertIn("Toby Finch", dyn)
            self.assertIn("IMMUTABLE CAST & FACT LOCK:", dyn)

        ws = WorldState()
        ws.entities.characters["WALTER"] = CharacterRecord("WALTER", "Walter Sato")
        ws.personas["WALTER"] = PersonaDossier(
            "WALTER",
            syntactic_rhythm="Baroque clauses",
            lexical_exemplars=[
                "First tone reference line.",
                "Should never be echoed second line.",
                "Third line excluded.",
            ],
            hard_prohibitions=["Never panic."],
        )
        writer = ScreenplayWriterAgent(ModelRouter(provider=MockProvider()))
        prefix = writer.build_frozen_bible_prefix(ws)
        self.assertIn("cadence_samples=[TONE REFERENCE ONLY — NEVER QUOTE VERBATIM: First tone reference line.]", prefix)
        self.assertNotIn("Should never be echoed second line.", prefix)
        self.assertNotIn("Third line excluded.", prefix)

    def test_fountain_parser_rejects_printed_readouts_and_cast_cap_guard(self) -> None:
        from scripts.feature_writer.fountain.ast_types import ActionBlock, DialogueBlock

        src = (
            "INT. CONCIERGE PANTRY - NIGHT\n\n"
            "8:45 PM — SUITE 1400 — DOOR ENTRY — MASTER KEY.\n"
            "8:50 PM — EXT. 402 — DIRECTOR'S STUDY — T. FARRELL.\n\n"
            "1400 — PENSION RELEASE — ROUTING CODE — T. FARRELL.\n"
            "E. LOMBARDI — TRUSTEE COUNTER-SIGNATURE.\n\n"
            "SIMONE LOMBARDI\nKeep the receipt dry.\n\n"
            "DR. VANCE\nConfirmed.\n\n"
            "JOHN DOE JR.\nWaiting.\n\n"
            "@McCLANE\nCopy.\n"
        )
        doc = parse_fountain(src)
        sc = doc.scenes[0]
        speakers = [el.character for el in sc.elements if isinstance(el, DialogueBlock)]
        self.assertEqual(speakers, ["SIMONE LOMBARDI", "DR. VANCE", "JOHN DOE JR.", "McCLANE"])
        action_texts = [el.text for el in sc.elements if isinstance(el, ActionBlock)]
        self.assertTrue(any("MASTER KEY." in t for t in action_texts))
        self.assertTrue(any("PENSION RELEASE" in t for t in action_texts))

        ws = WorldState()
        ws.charter = BudgetCharter.for_preset("drama", "bottle_series", format_type="limited_series")
        ws.entities.characters["SIMONE"] = CharacterRecord("SIMONE", "Simone Lombardi", presence="on_camera")
        ws.entities.characters["HANNAH"] = CharacterRecord("HANNAH", "Hannah Halvorsen", presence="on_camera")
        ws.entities.characters["TOMAS"] = CharacterRecord("TOMAS", "Tomas Farrell", presence="on_camera")
        ws.entities.characters["BENNETT"] = CharacterRecord("BENNETT", "Bennett Brennan", presence="on_camera")
        ws.entities.characters["CALLER"] = CharacterRecord("CALLER", "The Caller", presence="voice_only")
        ws.personas["SIMONE"] = PersonaDossier("SIMONE", syntactic_rhythm="Warm", hard_prohibitions=["None"])

        mock = MockProvider()
        writer = ScreenplayWriterAgent(ModelRouter(provider=mock))
        card = BeatCard("E01_C01", 1, "INT. CONCIERGE PANTRY - NIGHT", "A", "B", episode_num=1, chapter_num=1, participating_chars=["SIMONE", "HANNAH"])
        tx = ImprovTranscript("E01_C01", [ImprovBeat("SIMONE", "checks ledger", "Good evening.", "quiet")])
        prefix = writer.build_frozen_bible_prefix(ws)
        writer.draft_scene(card, tx, ws, prefix)
        draft_dyn = [c for c in mock.calls if c["purpose"] == "writer_scene"][-1]["dynamic_suffix"]
        self.assertIn("CAST CAP & FORMATTING GUARD", draft_dyn)
        self.assertIn("ALLOWED ON-CAMERA SPEAKERS (CAP=4):", draft_dyn)

        sr_prov = MockProvider(
            handlers={
                "showrunner_episode_polish": lambda _m, _p: {
                    "text": json.dumps({"episode_summary": "Done.", "scenes": [{"scene_id": "E01_C01", "fountain": src}]}),
                    "input_tokens": 10,
                    "output_tokens": 10,
                }
            }
        )
        ScreenplayWriterAgent(ModelRouter(provider=sr_prov)).polish_episode_showrunner(
            1, [("E01_C01", src, card)], ws, prefix, enforce_length_band=False
        )
        sr_dyn = [c for c in sr_prov.calls if c["purpose"] == "showrunner_episode_polish"][-1]["dynamic_suffix"]
        self.assertIn("CAST CAP & FORMATTING GUARD", sr_dyn)

    def test_mode_aware_spine_and_episode_directive_dedup_cap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "drama_spine"
            ProjectStore.init_project(
                proj, slug="ds", genre="drama", budget_tier="bottle_series", format_type="limited_series"
            )
            ch_drama = BudgetCharter.for_preset("drama", "bottle_series", format_type="limited_series").to_dict()
            ch_drama["concept_brief"] = {
                "engine_id": "domestic_suburban_thriller",
                "dramatic_mode": "epistemic_mystery",
            }
            prov = MockProvider()
            arch = ShowrunnerArchitect(ModelRouter(provider=prov), proj)
            dossiers = {
                "facts": [],
                "characters": [{"char_id": "SIMONE", "name": "Simone", "presence": "on_camera"}],
            }
            spine = arch.generate_plot_spine(ch_drama, {"locations": []}, dossiers, use_fork_search=False)
            sp_dyn = [c for c in prov.calls if c["purpose"] == "architect_04_spine"][-1]["dynamic_suffix"]
            self.assertIn("HUMAN-LEVERAGE & PERSONAL CLIMAX MODE", sp_dyn)
            self.assertIn("FORBID off-screen compliance officers", sp_dyn)
            self.assertIn("MAX 3 rules", sp_dyn)

            seqs = arch.generate_eight_sequences(ch_drama, spine)
            cards = [BeatCard("E01_C01", 1, "INT. SUITE - NIGHT", "A", "B", episode_num=1, chapter_num=1, epistemic_reversal="Flip")]
            arch.run_redteam_blueprint_gate(ch_drama, {"locations": []}, dossiers, spine, seqs, cards)
            rt_sys = [c for c in prov.calls if c["purpose"] == "architect_redteam_critic"][-1]["stable_prefix"]
            self.assertIn("`procedural_creep`", rt_sys)
            self.assertIn("rule bloat", rt_sys)

            # Empty forensic_timeline omits IMMUTABLE FORENSIC TIMELINE header cleanly
            ws_f = WorldState()
            (proj / "plan" / "04_plot_spine_and_subplots.json").write_text(
                json.dumps({"forensic_timeline": [], "decisive_proof_chain": "Face-to-face confession.", "human_stakes": "Twenty-eight staff."}),
                encoding="utf-8",
            )
            ledger_txt = ScreenplayWriterAgent(ModelRouter(provider=prov)).build_frozen_bible_prefix(ws_f, proj / "plan")
            self.assertNotIn("IMMUTABLE FORENSIC TIMELINE", ledger_txt)
            self.assertIn("DECISIVE PROOF: Face-to-face confession.", ledger_txt)

        # Episode directive cap (6), paired_setup episode-merge, and multi-judge overlap dedup
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "cap_proj"
            store = ProjectStore.init_project(
                proj, slug="cp", genre="drama", budget_tier="bottle_series", format_type="limited_series"
            )
            ws_c = WorldState.load(proj)
            ws_c.entities.characters["MARA"] = CharacterRecord("MARA", "Mara Vance")
            ws_c.entities.characters["COLE"] = CharacterRecord("COLE", "Cole Mercer")
            ws_c.save(proj)
            for ep in (1, 2, 3, 4, 5, 6):
                for ch_n in (1, 2):
                    sid = f"E{ep:02d}_C{ch_n:02d}"
                    (proj / "script" / "scenes" / f"{sid}.fountain").write_text(
                        _make_scene_pages("INT. SUITE - NIGHT", "MARA", "COLE", 8), encoding="utf-8"
                    )
            ScreenplayWriterAgent.assemble_full_script(proj)
            store.commit_step(store.default_run_id(), "seed", "phase_b_draft", "Seeded")

            wf = FeatureWorkflow(
                proj,
                ModelRouter(
                    provider=MockProvider(
                        handlers={
                            "showrunner_episode_polish": lambda _m, pkt: {
                                "text": json.dumps({"episode_summary": "Done.", "scenes": pkt.metadata["episode_scenes"]}),
                                "input_tokens": 10,
                                "output_tokens": 10,
                            }
                        }
                    )
                ),
            )
            cov = {
                "memos": [
                    {
                        "judge_family": "openai",
                        "scene_notes": [
                            {"scene_id": "E06_C01", "category": "proof_gap", "directive": "Note A distinct proof item for opening.", "related_scene_ids": ["E01_C01", "E01_C02"]},
                            {"scene_id": "E06_C02", "category": "pacing", "directive": "Note B completely separate pacing rhythm note."},
                            {"scene_id": "E06_C01", "category": "voice", "directive": "Note C distinct speaker contrast between Mara and Cole."},
                            {"scene_id": "E06_C02", "category": "wheel_spinning", "directive": "Note D eliminate redundant folder handoff check."},
                            {"scene_id": "E06_C01", "category": "collateral_stakes", "directive": "Note E land sister care ward financial fallout clearly."},
                            {"scene_id": "E06_C02", "category": "clock_math", "directive": "Note F reconcile 11:48 versus 11:52 clock marks."},
                        ],
                    },
                    {
                        "judge_family": "ollama:kimi",
                        "scene_notes": [
                            {"scene_id": "E06_C01", "category": "proof_gap", "directive": "Overlapping proof note from judge 2 on E06_C01."},
                            {"scene_id": "E06_C02", "category": "continuity", "directive": "Note G additional lower-priority extra item beyond six."},
                        ],
                    },
                ]
            }
            sa = {
                "passed": False,
                "findings": [
                    {
                        "category": "prop_custody",
                        "severity": "error",
                        "episode_nums": [1, 6],
                        "scene_ids": ["E01_C01", "E06_C02"],
                        "diagnosis": "Thimble changes material.",
                        "fix_directive": "Keep brass thimble material identical in E06_C02.",
                    }
                ],
            }
            res = wf.run_episode_level_revise(season_audit=sa, coverage_report=cov, dry_run=True)
            ep1_dirs = [e for e in res["per_episode"] if e["episode_num"] == 1][0]["directives_targeted"]
            ep6_dirs = [e for e in res["per_episode"] if e["episode_num"] == 6][0]["directives_targeted"]
            # E01_C01 & E01_C02 linked from E06_C01 are collapsed into ONE paired_setup directive in Ep 1
            paired_ep1 = [d for d in ep1_dirs if d.startswith("[paired_setup/proof_gap]")]
            self.assertEqual(len(paired_ep1), 1)
            self.assertIn("E01_C01, E01_C02, linked from E06_C01", paired_ep1[0])
            # Ep 6 is capped at 6 directives and prioritizes season_audit error first while deduping judge 2's E06_C01 proof_gap
            self.assertEqual(len(ep6_dirs), 6)
            self.assertTrue(ep6_dirs[0].startswith("[season_audit/prop_custody]"))
            self.assertFalse(any("Overlapping proof note" in d for d in ep6_dirs))

    def test_max_revise_rounds_cli_and_quality_key(self) -> None:
        from types import SimpleNamespace
        from scripts.feature_writer.cli import _revise_quality_key

        parser = build_parser()
        run_args = parser.parse_args(["run", "proj_tmp", "--premise", "Test"])
        self.assertEqual(run_args.max_revise_rounds, 2)

        phys_ok = SimpleNamespace(passed=True)
        prod_ok = SimpleNamespace(producible=True)
        voice_dummy = SimpleNamespace(speaker_verification=SimpleNamespace(voice_differentiability=0.55))

        cov_low_low = {
            "passed": False,
            "consensus_verdict": "Low Consider",
            "memos": [{"verdict": "Low Consider"}, {"verdict": "Low Consider"}],
        }
        cov_high_low = {
            "passed": False,
            "consensus_verdict": "Low Consider",
            "memos": [{"verdict": "High Consider"}, {"verdict": "Low Consider"}],
        }
        sa_two_err = {"findings": [{"severity": "error"}, {"severity": "error"}]}
        sa_zero_err = {"findings": [{"severity": "warn"}]}

        self.assertGreater(
            _revise_quality_key(phys_ok, prod_ok, voice_dummy, cov_high_low, sa_two_err),
            _revise_quality_key(phys_ok, prod_ok, voice_dummy, cov_low_low, sa_zero_err),
        )
        self.assertGreater(
            _revise_quality_key(phys_ok, prod_ok, voice_dummy, cov_low_low, sa_zero_err),
            _revise_quality_key(phys_ok, prod_ok, voice_dummy, cov_low_low, sa_two_err),
        )

        # Mock scenes default to 0.25p (< 60p target), so physics_passed=False triggers Round 2 cleanly
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "multi_round_mock"
            rc = cli_main(
                [
                    "run",
                    str(proj),
                    "--premise",
                    "A retired concierge uncovers an anniversary wire fraud.",
                    "--format",
                    "limited_series",
                    "--showrunner-model",
                    "mock:gemini-4-neon",
                    "--auto-revise",
                    "--max-revise-rounds",
                    "2",
                    "--mock",
                    "-q",
                ]
            )
            self.assertEqual(rc, 0)
            rep = json.loads((proj / "exports" / "run_report.json").read_text(encoding="utf-8"))
            ar = rep["auto_revise"]
            self.assertEqual(ar["max_rounds"], 2)
            self.assertEqual(ar["rounds_run"], 2)
            self.assertEqual(ar["stop_reason"], "max_rounds_reached")
            self.assertFalse(ar["rolled_back"])
            self.assertEqual(len(ar["rounds"]), 2)
            self.assertIsNotNone(rep["verification"]["tension_probe"])

        # Early-exit when all gates (including physics + coverage) pass after Round 1
        from unittest.mock import patch
        from scripts.feature_writer.verify.physics_linter import PhysicsLintReport

        with tempfile.TemporaryDirectory() as tmp:
            proj_ok = Path(tmp) / "early_exit_mock"
            passing_phys = PhysicsLintReport(
                passed=True,
                total_pages=64,
                total_scenes=30,
                total_eighths=512,
                avg_scene_pages=2.13,
                empirical_runtime_min=59.3,
                naive_runtime_min=64.0,
                follows_ppm_used=1.08,
                dialogue_word_count=6000,
                dialogue_to_action_ratio=1.5,
                top_speaker="COLE",
                top_speaker_share=0.45,
                dense_action_count=0,
                flashback_count=0,
                act2_active_choice_ratio=0.8,
                issues=[],
            )
            with patch("scripts.feature_writer.cli.lint_screenplay_physics", return_value=passing_phys):
                rc_ok = cli_main(
                    [
                        "run",
                        str(proj_ok),
                        "--premise",
                        "A retired concierge uncovers an anniversary wire fraud.",
                        "--format",
                        "limited_series",
                        "--showrunner-model",
                        "mock:gemini-4-neon",
                        "--auto-revise",
                        "--max-revise-rounds",
                        "2",
                        "--mock",
                        "-q",
                    ]
                )
            self.assertEqual(rc_ok, 0)
            rep_ok = json.loads((proj_ok / "exports" / "run_report.json").read_text(encoding="utf-8"))
            ar_ok = rep_ok["auto_revise"]
            self.assertEqual(ar_ok["rounds_run"], 1)
            self.assertEqual(ar_ok["stop_reason"], "gates_passed")
            self.assertFalse(ar_ok["rolled_back"])
            self.assertIsNotNone(rep_ok["verification"]["tension_probe"])
