"""Tests for Phase A/B subtext craft rules, Pass 2 dialogue_polish, deterministic linters & CLI."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.feature_writer import cli as fw_cli
from scripts.feature_writer.engine.actor_sandbox import CharacterActorSandbox, build_actor_context
from scripts.feature_writer.engine.schemas import BeatCard
from scripts.feature_writer.engine.writer_agent import (
    ScreenplayWriterAgent,
    extract_repeated_dialogue_phrases,
    normalize_scene_fountain,
)
from scripts.feature_writer.fountain.parser import parse_fountain
from scripts.feature_writer.learning.fast_revision import FastRevisionEngine
from scripts.feature_writer.runtime.router import BudgetExceededError, MockProvider, ModelRouter
from scripts.feature_writer.runtime.store import ProjectStore
from scripts.feature_writer.runtime.workflow import FeatureWorkflow
from scripts.feature_writer.state.kg_ops import StoryKG
from scripts.feature_writer.state.schemas import CharacterRecord, EntityLedger, PersonaDossier, WorldState
from scripts.feature_writer.verify.continuity_audit import ContinuityAuditor
from scripts.feature_writer.verify.voice_subtext_probe import (
    detect_catchphrase_loops,
    lint_scene_dialogue_craft,
    run_subtext_and_tell_probe,
)


class TestDialogueSubtextAndPolish(unittest.TestCase):
    def test_beat_card_third_thing_serialization_and_backward_compat(self) -> None:
        legacy = BeatCard.from_dict(
            {
                "scene_id": "S001",
                "sequence_num": 1,
                "slugline": "INT. OFFICE - NIGHT",
                "entering_value": "Calm",
                "exiting_value": "Alarm",
            }
        )
        self.assertEqual(legacy.third_thing, "")

        card = BeatCard(
            scene_id="S002",
            sequence_num=1,
            slugline="INT. KITCHEN - NIGHT",
            entering_value="Polite",
            exiting_value="Hostile",
            third_thing="scrubbing burnt espresso out of a chipped carafe",
        )
        roundtrip = BeatCard.from_dict(card.to_dict())
        self.assertEqual(roundtrip.third_thing, "scrubbing burnt espresso out of a chipped carafe")

    def test_solo_scene_silent_beat_mode_and_third_thing_context(self) -> None:
        ws = WorldState(
            entities=EntityLedger(
                characters={
                    "MARA": CharacterRecord("MARA", "Mara Venn"),
                }
            ),
            personas={
                "MARA": PersonaDossier(
                    "MARA",
                    syntactic_rhythm="Short clipped fragments.",
                    lexical_exemplars=["Show me the path."],
                    hard_prohibitions=["Never confess early."],
                )
            },
        )
        card = BeatCard(
            scene_id="S001",
            sequence_num=1,
            slugline="INT. LAB - NIGHT",
            entering_value="Routine",
            exiting_value="Alarm",
            participating_chars=["MARA"],
            private_objectives={"MARA": "Verify whether the midnight token spike came from Elias."},
            third_thing="unclogging a jammed label printer beside the rack",
        )

        prefix, suffix = build_actor_context("MARA", card, ws, [])
        self.assertIn("SOLO SCENE (SILENT PASS MODE)", prefix)
        self.assertIn("CADENCE EXAMPLES", prefix)
        self.assertIn("THIRD THING", suffix)
        self.assertIn("unclogging a jammed label printer", suffix)

        prov = MockProvider()
        sandbox = CharacterActorSandbox(ModelRouter(provider=prov))
        transcript = sandbox.improvise_scene(card, ws)
        self.assertGreaterEqual(len(transcript.beats), 3)
        self.assertLessEqual(len(transcript.beats), 5)
        self.assertTrue(all(b.utterance == "" for b in transcript.beats))
        actor_calls = [c for c in prov.calls if c["purpose"] == "actor_turn"]
        self.assertTrue(all(c["metadata"].get("is_solo") is True for c in actor_calls))

    def test_normalize_drops_orphan_consecutive_sluglines(self) -> None:
        ws = WorldState()
        raw = (
            "INT. MARA'S APARTMENT - PRE-DAWN\n\n"
            "INT. SERVER ROOM - NIGHT\n\n"
            "Mara pulls the rack door ajar.\n"
        )
        cleaned = normalize_scene_fountain(raw, ws)
        doc = parse_fountain(cleaned)
        self.assertEqual(len(doc.scenes), 1)
        self.assertEqual(doc.scenes[0].slugline.raw, "INT. SERVER ROOM - NIGHT")
        self.assertIn("Mara pulls the rack door ajar.", cleaned)

    def test_extract_repeated_dialogue_phrases(self) -> None:
        scenes = [
            f"INT. ROOM {i} - DAY\n\nMARA\nYou have always understood what was at stake here.\n"
            for i in range(1, 5)
        ]
        repeated = extract_repeated_dialogue_phrases(scenes, min_words=5, min_count=3)
        self.assertTrue(any("understood what was at stake" in p or "always understood what was at" in p for p in repeated))
        self.assertEqual(len(repeated), 1)

    def test_polish_scene_dialogue_passes_banned_repeats_and_falls_back(self) -> None:
        ws = WorldState(entities=EntityLedger(characters={"MARA": CharacterRecord("MARA", "Mara")}))
        card = BeatCard(
            scene_id="S001",
            sequence_num=1,
            slugline="INT. LAB - NIGHT",
            entering_value="Calm",
            exiting_value="Suspicion",
            participating_chars=["MARA"],
            third_thing="wiping condensation off a glass whiteboard",
        )
        orig = "INT. LAB - NIGHT\n\nMara wipes the board.\n"

        def _rewrite_without_slug(_model, _pkt):
            return {
                "text": "Mara sets the rag down and checks the printout.\n",
                "input_tokens": 20,
                "output_tokens": 12,
            }

        prov = MockProvider(handlers={"dialogue_polish": _rewrite_without_slug})
        writer = ScreenplayWriterAgent(ModelRouter(provider=prov))
        out = writer.polish_scene_dialogue(
            "S001",
            orig,
            card,
            ws,
            "SYSTEM: Frozen Bible",
            banned_repeats=["you know how to read me"],
        )
        self.assertTrue(out.startswith("INT. LAB - NIGHT"))
        self.assertIn("checks the printout", out)
        pol_call = [c for c in prov.calls if c["purpose"] == "dialogue_polish"][0]
        self.assertIn("you know how to read me", pol_call["dynamic_suffix"])
        self.assertIn("wiping condensation off a glass whiteboard", pol_call["dynamic_suffix"])
        self.assertIn("SILENT PASS (SOLO SCENE)", pol_call["dynamic_suffix"])

        # Empty response safely restores original scene
        empty_writer = ScreenplayWriterAgent(
            ModelRouter(provider=MockProvider(handlers={"dialogue_polish": lambda _m, _p: {"text": "   ", "input_tokens": 1, "output_tokens": 1}}))
        )
        self.assertEqual(empty_writer.polish_scene_dialogue("S001", orig, card, ws, "SYSTEM"), orig)

        # Longer scene (>=40 words) must be preserved when polish returns punctuation garbage, collapses, or errors
        long_orig = (
            "INT. CAPTAIN'S OFFICE - NIGHT\n\n"
            "Miriam Graves lays the stamped warrant folder beside Declan Fletcher's brass ink pad.\n\n"
            "MIRIAM GRAVES\n"
            "You certified the 08:14 arrival sheet in ink before Gavin Callahan ever signed the custody ledger.\n\n"
            "DECLAN FLETCHER\n"
            "Papers travel slow down this hallway after dark, Miriam. You are reading haste as malice.\n\n"
            "MIRIAM GRAVES\n"
            "Then put your initials under the corrected margin right now while the ink pad is open.\n"
        )
        punct_writer = ScreenplayWriterAgent(
            ModelRouter(
                provider=MockProvider(
                    handlers={"dialogue_polish": lambda _m, _p: {"text": ")\n)\n)\n())\n)\n)", "input_tokens": 10, "output_tokens": 12}}
                )
            )
        )
        self.assertEqual(punct_writer.polish_scene_dialogue("S030", long_orig, card, ws, "SYSTEM"), long_orig)

        stub_writer = ScreenplayWriterAgent(
            ModelRouter(
                provider=MockProvider(
                    handlers={"dialogue_polish": lambda _m, _p: {"text": "INT. OFFICE - NIGHT\n\nMIRIAM\nFine.\n", "input_tokens": 10, "output_tokens": 8}}
                )
            )
        )
        self.assertEqual(stub_writer.polish_scene_dialogue("S030", long_orig, card, ws, "SYSTEM"), long_orig)

        class _ErrProvider(MockProvider):
            def generate(self, model, packet):
                if packet.purpose == "dialogue_polish":
                    raise RuntimeError("Ollama model returned done_reason='error'")
                return super().generate(model, packet)

        err_writer = ScreenplayWriterAgent(ModelRouter(provider=_ErrProvider()))
        self.assertEqual(err_writer.polish_scene_dialogue("S030", long_orig, card, ws, "SYSTEM"), long_orig)

        class _BudgetProvider(MockProvider):
            def generate(self, model, packet):
                if packet.purpose == "dialogue_polish":
                    raise BudgetExceededError("cap exceeded")
                return super().generate(model, packet)

        budget_writer = ScreenplayWriterAgent(ModelRouter(provider=_BudgetProvider()))
        with self.assertRaises(BudgetExceededError):
            budget_writer.polish_scene_dialogue("S030", long_orig, card, ws, "SYSTEM")

        # Leaked CoT preamble before opening slugline is stripped cleanly in both normalizer and polish
        raw_cot_multi = (
            "I need revise scene only Fountain.\n\n"
            "INT. County Records Room - NIGHT\n\n"
            "Miriam slides the ledger across.\n\n"
            "MARA\nCheck the stamp.\n"
        )
        norm_multi = normalize_scene_fountain(raw_cot_multi, ws)
        self.assertTrue(norm_multi.startswith("INT. County Records Room - NIGHT"))
        self.assertNotIn("I need revise", norm_multi)

        raw_cot_inline = (
            "Here is the revised scene:\n"
            "INT. DINER - NIGHT\n\n"
            "MARA\nSit down.\n"
        )
        norm_inline = normalize_scene_fountain(raw_cot_inline, ws)
        self.assertTrue(norm_inline.startswith("INT. DINER - NIGHT"))
        self.assertNotIn("Here is the revised", norm_inline)

        cot_polish_writer = ScreenplayWriterAgent(
            ModelRouter(
                provider=MockProvider(
                    handlers={
                        "dialogue_polish": lambda _m, _p: {
                            "text": (
                                "Let me carefully review every constraint first.\n\n"
                                "INT. CAPTAIN'S OFFICE - NIGHT\n\n"
                                "Miriam Graves lays the stamped warrant folder beside Declan Fletcher's ink pad.\n\n"
                                "MIRIAM GRAVES\nYou signed the 08:14 arrival sheet before Gavin signed the custody log.\n\n"
                                "DECLAN FLETCHER\nPapers travel slow after dark, Miriam. You are reading haste as malice.\n\n"
                                "MIRIAM GRAVES\nPut your initials under the corrected margin while the ink pad is open.\n"
                            ),
                            "input_tokens": 20,
                            "output_tokens": 80,
                        }
                    }
                )
            )
        )
        polished_clean = cot_polish_writer.polish_scene_dialogue("S030", long_orig, card, ws, "SYSTEM")
        self.assertTrue(polished_clean.startswith("INT. CAPTAIN'S OFFICE - NIGHT"))
        self.assertNotIn("carefully review", polished_clean)

        # Catastrophic CoT bloat (>2.5x original word count when orig >= 80 words and no slugline) restores original
        very_long_orig = (
            "INT. CAPTAIN'S OFFICE - NIGHT\n\n"
            "Miriam Graves opens the heavy county evidence ledger beside Declan Fletcher's brass ink pad and lays "
            "the original Polaroid beside the witness statement while fluorescent ceiling strips hum overhead.\n\n"
            "MIRIAM GRAVES\n"
            "You certified the 08:14 arrival sheet in dark ink before Gavin Callahan ever entered the basement archive.\n\n"
            "DECLAN FLETCHER\n"
            "Papers travel slow down this hallway after midnight, Miriam, and clerks regularly batch receipts before filing.\n\n"
            "MIRIAM GRAVES\n"
            "Then put your own initials beside the corrected margin right now while the stamp pad is open on your blotter.\n"
        )
        bloat_cot = " ".join(["reasoning"] * 300)
        bloat_writer = ScreenplayWriterAgent(
            ModelRouter(
                provider=MockProvider(
                    handlers={"dialogue_polish": lambda _m, _p: {"text": bloat_cot, "input_tokens": 20, "output_tokens": 300}}
                )
            )
        )
        self.assertEqual(bloat_writer.polish_scene_dialogue("S030", very_long_orig, card, ws, "SYSTEM"), very_long_orig)

        # Embedded rough draft + self-critique followed by 'thinkresponseINT. ...' strips everything before final response
        embedded_cot = (
            "INT. County Records Room - NIGHT\n\n"
            "MARA\nRough draft line.\n\n"
            "Potential issue: rewrite tighter. Done.thinkresponseINT. County Records Room - NIGHT\n\n"
            "MARA\nFinal clean line.\n"
        )
        cleaned_embedded = normalize_scene_fountain(embedded_cot, ws)
        self.assertTrue(cleaned_embedded.startswith("INT. County Records Room - NIGHT"))
        self.assertNotIn("Rough draft line", cleaned_embedded)
        self.assertNotIn("Potential issue", cleaned_embedded)
        self.assertNotIn("thinkresponse", cleaned_embedded)
        self.assertIn("Final clean line.", cleaned_embedded)

    def test_dialogue_craft_linters_and_exemptions(self) -> None:
        # 1. Solo talking to self flagged; (V.O.) and phone call exempted
        solo_bad = parse_fountain(
            "INT. LAB - NIGHT\n\nMara stares at the terminal.\n\n"
            "MARA\nThe token anomalies do not match approved workloads tonight.\n"
        )
        issues_bad = lint_scene_dialogue_craft(solo_bad, scene_id="S001", participating_chars=["MARA"])
        self.assertEqual([i["code"] for i in issues_bad], ["DIAG_SOLO_SELF_TALK"])
        self.assertEqual(issues_bad[0]["severity"], "error")

        solo_vo = parse_fountain(
            "INT. LAB - NIGHT\n\nMara stares at the terminal.\n\n"
            "MARA (V.O.)\nI knew the anomalies were already inside the enclave.\n"
        )
        self.assertEqual(lint_scene_dialogue_craft(solo_vo, scene_id="S001", participating_chars=["MARA"]), [])

        solo_phone = parse_fountain(
            "INT. LAB - NIGHT\n\nMara answers her burner phone.\n\n"
            "MARA\nDid you check the batch timestamp before midnight?\n"
        )
        self.assertEqual(lint_scene_dialogue_craft(solo_phone, scene_id="S001", participating_chars=["MARA"]), [])

        solo_with_os_reply = parse_fountain(
            "INT. OFFICE - DAY\n\nA knock at the door.\n\n"
            "RAFAEL (O.S.)\nCoffee's going cold.\n\n"
            "DECLAN\nLeave it on the sill.\n\n"
            "RAFAEL (O.S.)\nYou want a table held?\n\n"
            "DECLAN\nHold the corner booth until eight.\n"
        )
        self.assertEqual(lint_scene_dialogue_craft(solo_with_os_reply, scene_id="S001", participating_chars=["DECLAN"]), [])

        # 2. Speech bloat (>75w error), on-the-nose opener, and stage-dir leak in dialogue
        long_words = " ".join(["audit"] * 78)
        bloat_doc = parse_fountain(
            "INT. ROOM - DAY\n\n"
            f"RUTH\nRestated plainly, {long_words}.\n\n"
            "MARA\nShe fingers the forged timestamp and glances toward the door.\n\n"
            "ELIAS\nShe told me I was wrong about Tuesday.\n"
        )
        bloat_issues = lint_scene_dialogue_craft(bloat_doc, scene_id="S002", participating_chars=["RUTH", "MARA", "ELIAS"])
        codes = {i["code"] for i in bloat_issues}
        self.assertEqual(codes, {"DIAG_SPEECH_BLOAT", "DIAG_ON_THE_NOSE_OPENER", "DIAG_STAGE_DIR_IN_DIALOGUE"})

        # 3. Q&A ping-pong (>= 4 consecutive Q->direct answer pairs)
        qa_doc = parse_fountain(
            "INT. OFFICE - DAY\n\n"
            "MARA\nDid you sign the deployment token?\n\n"
            "ELIAS\nYes, the deployment token went out early.\n\n"
            "MARA\nWas Ruth aware of the override?\n\n"
            "ELIAS\nNo, because Ruth missed the override window.\n\n"
            "MARA\nCan you revoke the enrollment key?\n\n"
            "ELIAS\nYes, we can revoke the enrollment key later.\n\n"
            "MARA\nWill the console log stay clean?\n\n"
            "ELIAS\nIt is likely the console log stays quiet.\n"
        )
        qa_codes = {i["code"] for i in lint_scene_dialogue_craft(qa_doc, scene_id="S003")}
        self.assertIn("DIAG_QA_PINGPONG", qa_codes)

        # 4. Catchphrase loop across 4 distinct scenes
        loop_script = "\n\n".join(
            f"INT. ROOM {i} - DAY\n\nELIAS\nLet us not give Ruth a story.\n\nMARA\nFine.\n"
            for i in range(1, 5)
        )
        loop_doc = parse_fountain(loop_script)
        loops = detect_catchphrase_loops(loop_doc, min_words=5, min_scene_count=4)
        self.assertTrue(loops)
        self.assertEqual(loops[0]["code"], "DIAG_CATCHPHRASE_LOOP")
        rep = run_subtext_and_tell_probe(loop_doc, use_llm=False)
        self.assertTrue(any(i["code"] == "DIAG_CATCHPHRASE_LOOP" for i in rep.dialogue_craft_issues))

    def test_continuity_audit_and_scope1_revision_for_solo_self_talk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "solo_audit_proj"
            store = ProjectStore.init_project(proj, slug="solo_audit", genre="thriller", budget_tier="low_indie")
            ws = WorldState.load(proj)
            ws.entities.characters["MARA"] = CharacterRecord("MARA", "Mara")
            ws.save(proj)
            card = BeatCard("S001", 1, "INT. LAB - NIGHT", "Routine", "Shock", participating_chars=["MARA"])

            prov = MockProvider(
                handlers={
                    "line_polish": lambda _m, _p: {
                        "text": "INT. LAB - NIGHT\n\nMara leans closer to the amber monitor and pulls the drive.\n",
                        "input_tokens": 20,
                        "output_tokens": 15,
                    }
                }
            )
            router = ModelRouter(provider=prov)
            auditor = ContinuityAuditor(router)
            kg = StoryKG()
            bad_solo = (
                "INT. LAB - NIGHT\n\n"
                "MARA\nI am testing whether these token anomalies came from the recovery rack tonight.\n"
            )
            rep1 = auditor.audit_scene("S001", bad_solo, ws, kg, beat_card=card)
            self.assertFalse(rep1.passed)
            self.assertEqual(FastRevisionEngine.select_scope(rep1.defects), 1)
            self.assertIn("DIAG_SOLO_SELF_TALK", {d.code for d in rep1.defects})

            reviser = FastRevisionEngine(router, store, CharacterActorSandbox(router), ScreenplayWriterAgent(router))
            fixed = reviser.revise_scope_1_line_polish("S001", bad_solo, rep1.defects, "Frozen Bible")
            rep2 = auditor.audit_scene("S001", fixed, ws, kg, beat_card=card)
            self.assertTrue(rep2.passed)

    def test_workflow_dialogue_polish_toggle_and_cli_command(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "polish_cli_proj"
            store = ProjectStore.init_project(proj, slug="pol", genre="thriller", budget_tier="low_indie")
            ws = WorldState.load(proj)
            ws.entities.characters["MARA"] = CharacterRecord("MARA", "Mara")
            ws.entities.characters["COLE"] = CharacterRecord("COLE", "Cole")
            ws.save(proj)
            (proj / "plan" / "06_beat_cards.json").write_text(
                json.dumps(
                    {
                        "beat_cards": [
                            {
                                "scene_id": "S001",
                                "sequence_num": 1,
                                "slugline": "INT. LAB - NIGHT",
                                "entering_value": "Calm",
                                "exiting_value": "Alert",
                                "participating_chars": ["MARA"],
                                "third_thing": "unplugging a frayed power strip",
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            store.commit_step(store.default_run_id(), "arch_06_beats", "phase_a", "Beats seeded")

            # 1. dialogue_polish=True triggers dialogue_polish during Phase B
            prov_on = MockProvider()
            wf_on = FeatureWorkflow(proj, ModelRouter(provider=prov_on))
            res_on = wf_on.run_phase_b(scene_ids=["S001"], dialogue_polish=True)
            self.assertEqual(res_on["status"], "phase_b_complete")
            self.assertGreaterEqual(sum(1 for c in prov_on.calls if c["purpose"] == "dialogue_polish"), 1)

            # 2. dialogue_polish=False skips dialogue_polish
            prov_off = MockProvider()
            wf_off = FeatureWorkflow(proj, ModelRouter(provider=prov_off))
            res_off = wf_off.run_phase_b(scene_ids=["S001"], force=True, dialogue_polish=False)
            self.assertEqual(res_off["status"], "phase_b_complete")
            self.assertEqual(sum(1 for c in prov_off.calls if c["purpose"] == "dialogue_polish"), 0)

            # 3. Seed verbose solo scene & test CLI polish-dialogue --dry-run and apply modes
            s1_path = proj / "script" / "scenes" / "S001.fountain"
            verbose_scene = (
                "INT. LAB - NIGHT\n\n"
                "MARA\nI am testing whether this frayed power strip holds the scrubbed inference log tonight.\n"
            )
            s1_path.write_text(verbose_scene, encoding="utf-8")

            rc_dry = fw_cli.main(["polish-dialogue", str(proj), "--scenes", "S001", "--dry-run", "--mock"])
            self.assertEqual(rc_dry, 0)
            preview = proj / "exports" / "dialogue_polish_preview" / "S001.fountain"
            self.assertTrue(preview.exists())
            self.assertEqual(s1_path.read_text(encoding="utf-8"), verbose_scene)

            # Unpadded / 2-digit / bare-number forms match S001 (and 3-digit S002 matches S02)
            for alias_arg in ("S01", "1"):
                preview.unlink()
                rc_alias = fw_cli.main(["polish-dialogue", str(proj), "--scenes", alias_arg, "--dry-run", "--mock"])
                self.assertEqual(rc_alias, 0)
                self.assertTrue(preview.exists())
            s2_path = proj / "script" / "scenes" / "S02.fountain"
            s2_path.write_text("INT. LAB - DAY\n\nMARA\nFine.\n", encoding="utf-8")
            rc_pad = fw_cli.main(["polish-dialogue", str(proj), "--scenes", "S002", "--dry-run", "--mock"])
            self.assertEqual(rc_pad, 0)
            self.assertTrue((proj / "exports" / "dialogue_polish_preview" / "S02.fountain").exists())

            rc_apply = fw_cli.main(["polish-dialogue", str(proj), "--scenes", "S001", "--mock"])
            self.assertEqual(rc_apply, 0)
            self.assertIn("INT. LAB - NIGHT", (proj / "script" / "full_script.fountain").read_text(encoding="utf-8"))

            # 4. Pre-seed script-wide banned_repeats on the very first scene + Dialogue Doctor prompt rules
            for sid in ("S001", "S002", "S003", "S004"):
                (proj / "script" / "scenes" / f"{sid}.fountain").write_text(
                    "INT. LAB - NIGHT\n\nMARA\nYou have always understood what was at stake.\n\nCOLE\nYes.\n",
                    encoding="utf-8",
                )
            prov_global = MockProvider()
            wf_global = FeatureWorkflow(proj, ModelRouter(provider=prov_global))
            wf_global.polish_existing_scenes(scene_ids=["S001"], dry_run=True)
            pol_calls = [c for c in prov_global.calls if c["purpose"] == "dialogue_polish"]
            self.assertEqual(len(pol_calls), 1)
            self.assertIn("you have always understood what was at stake", pol_calls[0]["metadata"]["banned_repeats"])
            self.assertIn("COLLAPSE REDUNDANT Q&A", pol_calls[0]["dynamic_suffix"])
            self.assertIn("2ND-PERSON DIRECTNESS", pol_calls[0]["dynamic_suffix"])

            # When beat_card.third_thing is blank, prompt asks Dialogue Doctor to invent one
            card_no_third = BeatCard("S099", 1, "INT. LAB - NIGHT", "Calm", "Tense", participating_chars=["MARA", "COLE"])
            prov_no3 = MockProvider()
            ScreenplayWriterAgent(ModelRouter(provider=prov_no3)).polish_scene_dialogue(
                "S099",
                "INT. LAB - NIGHT\n\nMARA\nHello.\n",
                card_no_third,
                ws,
                "SYSTEM: Bible",
            )
            self.assertIn("THIRD THING (INVENT IF ABSENT)", prov_no3.calls[-1]["dynamic_suffix"])


if __name__ == "__main__":
    unittest.main()
