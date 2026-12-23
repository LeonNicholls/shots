"""Tests for Phase B CharacterActorSandbox epistemic isolation, StallCounter, and ScreenplayWriter."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.feature_writer.engine.actor_sandbox import CharacterActorSandbox, StallCounter, build_actor_context
from scripts.feature_writer.engine.schemas import BeatCard
from scripts.feature_writer.engine.writer_agent import (
    ScreenplayWriterAgent,
    normalize_fountain_slugline,
    normalize_scene_fountain,
)
from scripts.feature_writer.fountain.parser import parse_fountain
from scripts.feature_writer.verify.line_producer import normalize_location_key
from scripts.feature_writer.runtime.router import MockProvider, ModelRouter, ModelTier
from scripts.feature_writer.runtime.store import ProjectStore
from scripts.feature_writer.state.schemas import (
    CharacterRecord,
    EntityLedger,
    FactRecord,
    PersonaDossier,
    WorldState,
)


class TestActorSandboxAndIsolation(unittest.TestCase):
    def test_hard_epistemic_isolation_between_actors(self) -> None:
        ws = WorldState(
            entities=EntityLedger(
                characters={
                    "MARA": CharacterRecord(
                        char_id="MARA",
                        name="Mara Vance",
                        known_fact_ids=["FACT_SHARED", "FACT_MARA_SECRET_KEY"],
                    ),
                    "COLE": CharacterRecord(
                        char_id="COLE",
                        name="Cole Mercer",
                        known_fact_ids=["FACT_SHARED"],
                    ),
                },
                facts={
                    "FACT_SHARED": FactRecord("FACT_SHARED", "Hearing begins at 9 AM."),
                    "FACT_MARA_SECRET_KEY": FactRecord(
                        "FACT_MARA_SECRET_KEY", "SECRET_VAULT_CODE_8841 is inside the matchbook."
                    ),
                },
            ),
            personas={
                "MARA": PersonaDossier("MARA", hard_prohibitions=["Never name the matchbook."]),
                "COLE": PersonaDossier("COLE", hard_prohibitions=["Never raise voice."]),
            },
        )
        card = BeatCard(
            scene_id="S001",
            sequence_num=1,
            slugline="INT. VAULT - NIGHT",
            entering_value="Control",
            exiting_value="Suspicion",
            participating_chars=["MARA", "COLE"],
            private_objectives={
                "MARA": "MARA_PRIVATE_GOAL_SWAP_TAPE",
                "COLE": "COLE_PRIVATE_GOAL_TRAP_CLERK",
            },
        )

        mara_prefix, mara_suffix = build_actor_context("MARA", card, ws, [])
        cole_prefix, cole_suffix = build_actor_context("COLE", card, ws, [])

        mara_all = mara_prefix + "\n" + mara_suffix
        cole_all = cole_prefix + "\n" + cole_suffix

        self.assertIn("SECRET_VAULT_CODE_8841", mara_all)
        self.assertIn("MARA_PRIVATE_GOAL_SWAP_TAPE", mara_all)
        self.assertNotIn("COLE_PRIVATE_GOAL_TRAP_CLERK", mara_all)

        self.assertNotIn("SECRET_VAULT_CODE_8841", cole_all)
        self.assertNotIn("FACT_MARA_SECRET_KEY", cole_all)
        self.assertNotIn("MARA_PRIVATE_GOAL_SWAP_TAPE", cole_all)
        self.assertIn("COLE_PRIVATE_GOAL_TRAP_CLERK", cole_all)

    def test_stall_counter_and_sandbox_intervention(self) -> None:
        stall = StallCounter(limit=2)
        self.assertFalse(stall.observe(value_shifted=False, internal_tactic="deflect")[0])
        triggered, directive = stall.observe(value_shifted=False, internal_tactic="deflect")
        self.assertTrue(triggered)
        self.assertIn("STALL INTERVENTION", directive)

        def stalled_director(_model, pkt):
            chars = pkt.metadata["chars"]
            b = pkt.metadata["beat_num"]
            return {
                "text": json.dumps({"speaker": chars[(b - 1) % len(chars)], "blocking_cue": "Holds ground", "value_shifted": False}),
                "input_tokens": 20,
                "output_tokens": 15,
            }

        prov = MockProvider(handlers={"director_turn": stalled_director})
        router = ModelRouter(provider=prov)
        sandbox = CharacterActorSandbox(router, stall_limit=2)
        ws = WorldState(entities=EntityLedger(characters={"MARA": CharacterRecord("MARA", "Mara"), "COLE": CharacterRecord("COLE", "Cole")}))
        card = BeatCard("S002", 1, "INT. OFFICE - DAY", "Calm", "Tense", participating_chars=["MARA", "COLE"])
        transcript = sandbox.improvise_scene(card, ws, min_beats=4, max_beats=4)
        self.assertEqual(len(transcript.beats), 4)
        self.assertGreaterEqual(len(transcript.stall_interventions), 1)

    def test_writer_routes_high_stakes_to_frontier_and_writes_scenes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "writer_proj"
            ProjectStore.init_project(proj, slug="w", genre="thriller", budget_tier="low_indie")
            prov = MockProvider()
            router = ModelRouter(provider=prov, usage_ledger_path=Path(tmp) / "u.jsonl")
            ws = WorldState.load(proj)
            sandbox = CharacterActorSandbox(router)
            writer = ScreenplayWriterAgent(router)

            c_std = BeatCard("S001", 1, "INT. HALL - DAY", "A", "B", is_high_stakes=False, participating_chars=["MARA"])
            c_key = BeatCard("S002", 4, "INT. COURT - NIGHT", "B", "C", is_high_stakes=True, participating_chars=["MARA"])

            t1 = sandbox.improvise_scene(c_std, ws, min_beats=4, max_beats=4)
            t2 = sandbox.improvise_scene(c_key, ws, min_beats=4, max_beats=4)

            prefix = writer.build_frozen_bible_prefix(ws, proj / "plan")
            writer.draft_scene(c_std, t1, ws, prefix, project_dir=proj)
            writer.draft_scene(c_key, t2, ws, prefix, project_dir=proj)

            writer_calls = [c for c in prov.calls if c["purpose"] == "writer_scene"]
            self.assertEqual(writer_calls[0]["tier"], ModelTier.WORKHORSE.value)
            self.assertEqual(writer_calls[1]["tier"], ModelTier.FRONTIER.value)

            self.assertTrue((proj / "script" / "scenes" / "S001.fountain").exists())
            self.assertTrue((proj / "script" / "scenes" / "S002.fountain").exists())
            full_text = (proj / "script" / "full_script.fountain").read_text(encoding="utf-8")
            self.assertIn("INT. HALL - DAY", full_text)
            self.assertIn("INT. COURT - NIGHT", full_text)

    def test_sandbox_and_writer_scale_with_target_eighths(self) -> None:
        prov = MockProvider()
        router = ModelRouter(provider=prov)
        ws = WorldState(entities=EntityLedger(characters={"MARA": CharacterRecord("MARA", "Mara"), "COLE": CharacterRecord("COLE", "Cole")}))
        sandbox = CharacterActorSandbox(router)
        writer = ScreenplayWriterAgent(router)

        short_card = BeatCard("S01", 1, "INT. HALL - DAY", "A", "B", target_eighths=10, participating_chars=["MARA", "COLE"])
        long_card = BeatCard(
            "S02",
            2,
            "INT. VAULT - NIGHT",
            "Trust",
            "Betrayal",
            target_eighths=16,
            participating_chars=["MARA", "COLE"],
            summary="Mara corners Cole over the duplicate vault key.",
        )

        short_t = sandbox.improvise_scene(short_card, ws)
        long_t = sandbox.improvise_scene(long_card, ws)
        self.assertGreater(len(long_t.beats), len(short_t.beats))
        self.assertGreaterEqual(len(long_t.beats), 7)

        writer.draft_scene(long_card, long_t, ws, "SYSTEM: Frozen Bible")
        writer_calls = [c for c in prov.calls if c["purpose"] == "writer_scene"]
        suffix = writer_calls[-1]["dynamic_suffix"]
        self.assertIn("16/8 pages", suffix)
        self.assertIn("~2.00 pages", suffix)
        self.assertIn("340-470 words", suffix)
        self.assertIn("Mara corners Cole over the duplicate vault key.", suffix)

    def test_director_turn_invalid_json_falls_back_deterministically(self) -> None:
        def _bad_director(_model, pkt):
            del pkt
            return {
                "text": '{"speaker": "MARA", "blocking_cue": "loops',
                "finish_reason": "stop",
                "input_tokens": 20,
                "output_tokens": 10,
            }

        prov = MockProvider(handlers={"director_turn": _bad_director})
        router = ModelRouter(provider=prov)
        ws = WorldState(
            entities=EntityLedger(
                characters={
                    "MARA": CharacterRecord("MARA", "Mara"),
                    "COLE": CharacterRecord("COLE", "Cole"),
                }
            )
        )
        card = BeatCard(
            "S003",
            1,
            "INT. SERVER ROOM - NIGHT",
            "Suspicion",
            "Reveal",
            participating_chars=["MARA", "COLE"],
            summary="Mara confronts Cole with the scrubbed log.",
        )
        sandbox = CharacterActorSandbox(router)
        transcript = sandbox.improvise_scene(card, ws, min_beats=4, max_beats=4)

        self.assertEqual(len(transcript.beats), 4)
        self.assertEqual([b.speaker for b in transcript.beats], ["MARA", "COLE", "MARA", "COLE"])
        actor_calls = [c for c in prov.calls if c["purpose"] == "actor_turn"]
        self.assertEqual(len(actor_calls), 4)
        self.assertIn("Blocking cue: Advance beat 1/4 toward Reveal: Mara confronts Cole with the scrubbed log.", actor_calls[0]["dynamic_suffix"])

    def test_actor_turn_invalid_json_preserves_completed_beats_and_dedupes_stall_constraints(self) -> None:
        def _stalled_director(_model, pkt):
            chars = pkt.metadata["chars"]
            b = pkt.metadata["beat_num"]
            return {
                "text": json.dumps({"speaker": chars[(b - 1) % len(chars)], "blocking_cue": "Paces", "value_shifted": False}),
                "finish_reason": "stop",
                "input_tokens": 20,
                "output_tokens": 15,
            }

        def _actor_fail_on_beat4(_model, pkt):
            if pkt.metadata.get("beat_num") == 4:
                return {
                    "text": "",
                    "finish_reason": "stop",
                    "input_tokens": 20,
                    "output_tokens": 1,
                }
            return {
                "text": json.dumps(
                    {
                        "action": "leans in",
                        "utterance": "Check the log.",
                        "internal_tactic": "stall",
                        "value_charge": "pressure",
                    }
                ),
                "finish_reason": "stop",
                "input_tokens": 20,
                "output_tokens": 15,
            }

        prov = MockProvider(
            handlers={
                "director_turn": _stalled_director,
                "actor_turn": _actor_fail_on_beat4,
            }
        )
        router = ModelRouter(provider=prov)
        sandbox = CharacterActorSandbox(router, stall_limit=1)
        ws = WorldState(
            entities=EntityLedger(
                characters={
                    "MARA": CharacterRecord("MARA", "Mara"),
                    "COLE": CharacterRecord("COLE", "Cole"),
                }
            )
        )
        card = BeatCard(
            "S004",
            1,
            "INT. LAB - NIGHT",
            "Calm",
            "Exposure",
            participating_chars=["MARA", "COLE"],
        )
        transcript = sandbox.improvise_scene(card, ws, min_beats=4, max_beats=5)

        self.assertEqual(len(transcript.beats), 3)
        self.assertEqual(len(transcript.stall_interventions), 3)

        actor_calls = [c for c in prov.calls if c["purpose"] == "actor_turn"]
        # Beat 3 sees both "repeated tactic" and "no value shift"? Wait: stall_limit=1:
        # Beat 1: internal_tactic="stall", value_shifted=False -> STALL INTERVENTION (no value shift)
        # Beat 2: internal_tactic="stall" repeated -> STALL INTERVENTION (repeated tactic)
        # Beat 3: internal_tactic="stall" repeated -> STALL INTERVENTION (repeated tactic) - must NOT duplicate in constraints!
        beat4_suffix = actor_calls[-1]["dynamic_suffix"]
        self.assertEqual(beat4_suffix.count("STALL INTERVENTION (repeated tactic)"), 1)
        self.assertEqual(beat4_suffix.count("STALL INTERVENTION (no value shift)"), 1)

    def test_fountain_id_and_slugline_normalization(self) -> None:
        self.assertEqual(
            normalize_fountain_slugline("INT NEURAL_HQ_SERVER_CORE - DAY"),
            "INT. NEURAL HQ SERVER CORE - DAY",
        )
        self.assertEqual(
            normalize_fountain_slugline("INT. KITCHEN - NIGHT [[FLASHBACK]] #12A#"),
            "INT. KITCHEN - NIGHT [[FLASHBACK]] #12A#",
        )
        self.assertEqual(
            normalize_location_key("NEURAL_HQ_SERVER_CORE"),
            normalize_location_key("NEURAL HQ SERVER CORE"),
        )

        ws = WorldState(
            entities=EntityLedger(
                characters={
                    "C_01": CharacterRecord("C_01", "ELARA", aliases=["ELARA", "C_01"]),
                    "C_02": CharacterRecord("C_02", "MARCUS", aliases=["MARCUS", "C_02"]),
                    "MARA": CharacterRecord("MARA", "Mara Vance", aliases=["MARA"]),
                    "PERIMETER_OFFICER": CharacterRecord("PERIMETER_OFFICER", "PERIMETER_OFFICER"),
                }
            )
        )
        raw_scene = (
            "INT NEURAL_HQ_SERVER_CORE - NIGHT\n\n"
            "C_01 holds inside the perimeter behind MARCUS.\n\n"
            "C_01\nShow me the checksum.\n\n"
            "C_02 (O.S.)\nStep back from the seam.\n\n"
            "PERIMETER_OFFICER\nHands where I can see them.\n\n"
            "MARA\nHold the door.\n"
        )
        cleaned = normalize_scene_fountain(raw_scene, ws)
        self.assertIn("INT. NEURAL HQ SERVER CORE - NIGHT", cleaned)
        self.assertIn("Elara holds inside the perimeter behind MARCUS.", cleaned)
        self.assertIn("\nELARA\nShow me the checksum.\n", cleaned)
        self.assertIn("\nMARCUS (O.S.)\nStep back from the seam.\n", cleaned)
        self.assertIn("\nPERIMETER OFFICER\nHands where I can see them.\n", cleaned)
        self.assertIn("\nMARA\nHold the door.\n", cleaned)

    def test_character_cue_alias_and_extension_canonicalization(self) -> None:
        ws = WorldState(
            entities=EntityLedger(
                characters={
                    "MARA_VENN": CharacterRecord(
                        "MARA_VENN", "Mara Venn", aliases=["MARA", "MARA_VENN", "Mara Venn"]
                    ),
                    "ELIAS_ROOK": CharacterRecord(
                        "ELIAS_ROOK", "Dr. Elias Rook", aliases=["ELIAS", "ROOK", "ELIAS_ROOK", "DR", "Dr. Elias Rook"]
                    ),
                    "RUTH_OKAFOR": CharacterRecord(
                        "RUTH_OKAFOR", "Ruth Okafor", aliases=["RUTH", "OKAFOR", "RUTH_OKAFOR", "Ruth Okafor"]
                    ),
                    "C_03": CharacterRecord("C_03", "Captain Reed", aliases=["REED", "C_03"]),
                }
            )
        )
        raw = (
            "INT. CALDER SYSTEMS - NIGHT\n\n"
            "Elias glances up while Mara sets the badge down.\n\n"
            "MARA\nCheck the rotation.\n\n"
            "ELIAS (O.S.)\nIt runs at two.\n\n"
            "ELIAS ROOK\nNo override.\n\n"
            "RUTH\nLog it.\n\n"
            "SECURITY AUDIT (C_03)\nHands off the panel.\n"
        )
        cleaned = normalize_scene_fountain(raw, ws)
        # Prose stays natural (not expanded to full formal titles)
        self.assertIn("Elias glances up while Mara sets the badge down.", cleaned)
        # Cues canonicalize cleanly to a single uppercase speaker name per character
        self.assertIn("\nMARA VENN\nCheck the rotation.\n", cleaned)
        self.assertIn("\nDR. ELIAS ROOK (O.S.)\nIt runs at two.\n", cleaned)
        self.assertIn("\nDR. ELIAS ROOK\nNo override.\n", cleaned)
        self.assertIn("\nRUTH OKAFOR\nLog it.\n", cleaned)
        self.assertIn("\nCAPTAIN REED\nHands off the panel.\n", cleaned)

    def test_normalize_hyphenated_ids_chained_ext_role_aliases_and_fade_in_duplicate_slugline(self) -> None:
        ws = WorldState(
            entities=EntityLedger(
                characters={
                    "CHR-01": CharacterRecord(
                        "CHR-01", "Miriam Graves", presence="on_camera", aliases=["MIRIAM", "CHR-01", "Miriam Graves"]
                    ),
                    "CHR-07": CharacterRecord(
                        "CHR-07",
                        "Edie Halloran",
                        presence="voice_only",
                        aliases=["HALLORAN", "AUDITOR", "CHR-07", "EDIE", "Edie Halloran"],
                    ),
                }
            )
        )
        raw_dup = (
            "INT. Ashboro County Precinct — Captain's Office\n\n"
            "FADE IN:\n\n"
            "INT. Ashboro County Precinct — Captain's Office\n\n"
            "CHR-01 sets three forms on the desk.\n\n"
            "CHR-01\nThree forms.\n\n"
            "CHR-07 (V.O.) (CONT'D)\nItem three requires a name.\n\n"
            "STATE AUDITOR (O.S.)\nStill holding.\n"
        )
        cleaned = normalize_scene_fountain(raw_dup, ws)
        doc = parse_fountain(cleaned)
        self.assertEqual(len(doc.scenes), 1)
        self.assertEqual(cleaned.count("INT. Ashboro County Precinct"), 1)
        self.assertNotIn("FADE IN:", cleaned)
        self.assertIn("Miriam Graves sets three forms on the desk.", cleaned)
        self.assertIn("\nMIRIAM GRAVES\nThree forms.\n", cleaned)
        self.assertIn("\nEDIE HALLORAN (V.O., CONT'D)\nItem three requires a name.\n", cleaned)
        self.assertIn("\nEDIE HALLORAN (O.S.)\nStill holding.\n", cleaned)

        leading_fade = (
            "FADE IN:\n\n"
            "INT. Ashboro County Precinct\n\n"
            "MIRIAM GRAVES\nOne scene only.\n"
        )
        cleaned_lead = normalize_scene_fountain(leading_fade, ws)
        self.assertTrue(cleaned_lead.startswith("INT. Ashboro County Precinct"))
        self.assertNotIn("FADE IN:", cleaned_lead)

    def test_sandbox_json_fallback_and_sticky_failover(self) -> None:
        ws = WorldState(
            entities=EntityLedger(
                characters={
                    "ALICE": CharacterRecord("ALICE", "Alice", presence="on_camera"),
                    "BOB": CharacterRecord("BOB", "Bob", presence="on_camera"),
                }
            )
        )
        card = BeatCard(
            scene_id="E01_C01",
            sequence_num=1,
            slugline="INT. LAB - NIGHT",
            entering_value="Calm",
            exiting_value="Suspicion",
            participating_chars=["ALICE", "BOB"],
            target_eighths=8,
        )

        # 1) Fails twice on primary -> recovers via fallback -> sticky switch skips primary from beat 2 onward
        bad_primary = MockProvider(
            handlers={
                "director_turn": lambda _m, _p: {"text": "{bad", "finish_reason": "stop", "input_tokens": 5, "output_tokens": 2},
                "actor_turn": lambda _m, _p: {"text": "{bad", "finish_reason": "stop", "input_tokens": 5, "output_tokens": 2},
            }
        )
        good_fb = MockProvider(
            handlers={
                "director_turn": lambda _m, _p: {
                    "text": '{"speaker": "ALICE", "blocking_cue": "Pours black coffee.", "value_shifted": false}',
                    "finish_reason": "stop",
                    "input_tokens": 10,
                    "output_tokens": 15,
                },
                "actor_turn": lambda _m, _p: {
                    "text": '{"action": "Stirs slowly.", "utterance": "Check the tape.", "internal_tactic": "probe", "value_charge": "tense"}',
                    "finish_reason": "stop",
                    "input_tokens": 10,
                    "output_tokens": 18,
                },
            }
        )
        primary_r = ModelRouter(provider=bad_primary, tier_models={t.value: "inkling" for t in ModelTier})
        fb_r = ModelRouter(provider=good_fb, tier_models={t.value: "gemma" for t in ModelTier})
        sb = CharacterActorSandbox(primary_r, fallback_router=fb_r, fallback_switch_threshold=2)
        tx = sb.improvise_scene(card, ws, min_beats=2, max_beats=2)
        self.assertEqual(len(tx.beats), 2)
        self.assertEqual(tx.beats[0].utterance, "Check the tape.")
        self.assertEqual(tx.beats[1].utterance, "Check the tape.")
        self.assertTrue(sb._use_fallback)
        # Beat 1 tried primary twice (dir + actor, each running 1 attempt + 1 retry = 4 provider calls);
        # beat 2 went straight to fallback without calling primary again.
        self.assertEqual(primary_r.call_count, 4)
        self.assertEqual(fb_r.call_count, 4)

        # 2) If fallback also fails, falls back deterministically to blocking cue / silent beat without crashing
        bad_fb = MockProvider(
            handlers={
                "director_turn": lambda _m, _p: {"text": "{bad", "finish_reason": "stop", "input_tokens": 5, "output_tokens": 2},
                "actor_turn": lambda _m, _p: {"text": "{bad", "finish_reason": "stop", "input_tokens": 5, "output_tokens": 2},
            }
        )
        sb_both_bad = CharacterActorSandbox(
            ModelRouter(provider=bad_primary, tier_models={t.value: "inkling" for t in ModelTier}),
            fallback_router=ModelRouter(provider=bad_fb, tier_models={t.value: "gemma" for t in ModelTier}),
        )
        tx_det = sb_both_bad.improvise_scene(card, ws, min_beats=2, max_beats=2)
        self.assertGreaterEqual(len(tx_det.beats), 1)
        self.assertEqual(tx_det.beats[0].utterance, "")

    def test_cinemas_antagonist_routing_subtext_redaction_and_craft_audits(self) -> None:
        from scripts.feature_writer.engine.architect import (
            audit_symbolic_obligation_triggers,
            detect_duplicate_reversals,
        )
        from scripts.feature_writer.engine.schemas import ImprovBeat
        from scripts.feature_writer.fountain.nss_exporter import export_episode_to_nss
        from scripts.feature_writer.runtime.router import is_high_slop_prose_spec, resolve_cinemas_role_defaults
        from scripts.feature_writer.state.schemas import (
            LocationRecord,
            OpenObligation,
            OpenObligationsLedger,
            PropRecord,
        )
        from scripts.feature_writer.verify.voice_subtext_probe import run_subtext_and_tell_probe

        # 1) Role defaults & slop detection
        defaults = resolve_cinemas_role_defaults()
        self.assertEqual(defaults["draft"], "ollama:kimi-k3.1-pro:cloud")
        self.assertEqual(defaults["antagonist"], "ollama:glm-5.4:cloud")
        self.assertTrue(is_high_slop_prose_spec("ollama:deepseek-v4.1-flash:1214-cloud"))
        self.assertFalse(is_high_slop_prose_spec("ollama:kimi-k3.1-pro:cloud"))

        # 2) Egoist/antagonist routing, pairwise common ground, hidden subtext redaction, and min_p/thinking_budget=0
        lead_prov = MockProvider()
        antag_prov = MockProvider()
        lead_router = ModelRouter(provider=lead_prov)
        antag_router = ModelRouter(provider=antag_prov)

        ws = WorldState(
            entities=EntityLedger(
                characters={
                    "SIMONE": CharacterRecord(
                        char_id="SIMONE",
                        name="Simone Lombardi",
                        known_fact_ids=["FACT_WIRE_1104", "FACT_SIMONE_ONLY"],
                    ),
                    "BENNETT": CharacterRecord(
                        char_id="BENNETT",
                        name="Bennett Brennan",
                        known_fact_ids=["FACT_WIRE_1104"],
                    ),
                },
                facts={
                    "FACT_WIRE_1104": FactRecord("FACT_WIRE_1104", "They both buried the 11:04 wire receipt."),
                    "FACT_SIMONE_ONLY": FactRecord("FACT_SIMONE_ONLY", "The carbon ribbon is still in drawer two."),
                },
                locations={
                    "suite": LocationRecord(
                        loc_id="suite",
                        canonical_name="Penthouse Suite 1010",
                        description="Luxury salon with supper table, hearth seating, and credenza phone.",
                        nss_set_id="hotel_room",
                        nss_zones=["supper_table_zone", "credenza_phone_zone", "hearth_seating_zone"],
                    )
                },
                props={
                    "prop_loupe": PropRecord(
                        prop_id="prop_loupe",
                        name="Brass magnifying glass",
                        owner_char_id="SIMONE",
                        location_id="suite",
                        nss_prompt="A brass-handled magnifying glass held in a gloved hand.",
                    ),
                    "prop_pen": PropRecord(
                        prop_id="prop_pen",
                        name="Fountain pen",
                        owner_char_id="SIMONE",
                        location_id="suite",
                        nss_prompt="A gold nib fountain pen uncapped between fingers.",
                    ),
                },
            ),
            personas={
                "SIMONE": PersonaDossier(
                    char_id="SIMONE",
                    moral_tier="pragmatist",
                    voice_fingerprint={"domain_lexicon": ["ledger", "routing", "folio"]},
                    arc_voice_shift="Clips into monosyllables when cornered.",
                ),
                "BENNETT": PersonaDossier(
                    char_id="BENNETT",
                    moral_tier="egoist",
                    voice_fingerprint={"domain_lexicon": ["escrow", "counsel"]},
                ),
            },
            obligations=OpenObligationsLedger(
                obligations={
                    "OBL_RIBBON": OpenObligation(
                        obligation_id="OBL_RIBBON",
                        kind="chekhov_prop",
                        planted_scene="S004",
                        description="Carbon ribbon planted after payoff",
                    )
                }
            ),
        )
        card = BeatCard(
            scene_id="S001",
            sequence_num=1,
            slugline="INT. PENTHOUSE SUITE 1010 - NIGHT",
            entering_value="Polite truce",
            exiting_value="Cornered threat",
            participating_chars=["SIMONE", "BENNETT"],
            suppressed_pressures={"SIMONE": "Keep drawer two locked until midnight."},
            shared_common_ground=["Never mention the Zurich account aloud."],
            causal_mechanism="forged_timestamp_swap",
        )

        prior_history = [
            ImprovBeat.from_dict(
                {
                    "beat_num": 1,
                    "speaker": "BENNETT",
                    "action": "Sets decanter down.",
                    "utterance": "Lovely vintage.",
                    "internal_tactic": "bribe",
                    "subtext_thought": "SECRET_BENNETT_SUBTEXT_991: buy her silence before midnight.",
                }
            )
        ]
        sim_prefix, sim_suffix = build_actor_context("SIMONE", card, ws, prior_history)
        sim_full = f"{sim_prefix}\n{sim_suffix}"
        self.assertIn("They both buried the 11:04 wire receipt.", sim_full)
        self.assertIn("Never mention the Zurich account aloud.", sim_full)
        self.assertIn("Keep drawer two locked until midnight.", sim_full)
        # Peer hidden subtext MUST NOT leak into Simone's actor prompt
        self.assertNotIn("SECRET_BENNETT_SUBTEXT_991", sim_full)
        self.assertNotIn("bribe", sim_suffix)

        sb = CharacterActorSandbox(lead_router, antagonist_router=antag_router)
        tx = sb.improvise_scene(card, ws, min_beats=4, max_beats=4)
        self.assertEqual(len(tx.beats), 4)
        antag_actor_calls = [c for c in antag_prov.calls if c["purpose"] == "actor_turn"]
        lead_actor_calls = [c for c in lead_prov.calls if c["purpose"] == "actor_turn"]
        self.assertGreaterEqual(len(antag_actor_calls), 1)
        self.assertGreaterEqual(len(lead_actor_calls), 1)
        self.assertEqual(antag_actor_calls[0]["thinking_budget"], 0)
        self.assertEqual(antag_actor_calls[0]["min_p"], 0.05)

        writer = ScreenplayWriterAgent(lead_router)
        scene_text = writer.draft_scene(card, tx, ws, "FROZEN_BIBLE")
        writer_call = [c for c in lead_prov.calls if c["purpose"] == "writer_scene"][-1]
        self.assertEqual(writer_call["thinking_budget"], 0)
        self.assertEqual(writer_call["min_p"], 0.05)
        self.assertIn("HIDDEN_THOUGHT_DELETE_FROM_SCRIPT", writer_call["dynamic_suffix"])
        self.assertNotIn("HIDDEN_THOUGHT_DELETE_FROM_SCRIPT", scene_text)

        # 3) CFPG symbolic obligation ordering + abstract mechanism dedup
        cfpg_errs = audit_symbolic_obligation_triggers(
            [
                BeatCard("S001", 1, "INT. SUITE - NIGHT", "A", "B", causal_mechanism="forged_timestamp_swap"),
                BeatCard("S002", 1, "INT. SUITE - NIGHT", "B", "C", obligations_to_payoff=["OBL_RIBBON"]),
                BeatCard("S004", 2, "INT. SUITE - NIGHT", "C", "D", obligations_to_plant=["OBL_RIBBON"]),
            ],
            ws.obligations.obligations,
        )
        self.assertTrue(any(e.get("obligation_id") == "OBL_RIBBON" for e in cfpg_errs))
        dup_mechs = detect_duplicate_reversals(
            [
                BeatCard(
                    "S001",
                    1,
                    "INT. SUITE - NIGHT",
                    "A",
                    "B",
                    epistemic_reversal="Hannah catches the first discrepancy.",
                    causal_mechanism="Forged timestamp swap on wire log",
                ),
                BeatCard(
                    "S008",
                    3,
                    "INT. OFFICE - NIGHT",
                    "C",
                    "D",
                    epistemic_reversal="Simone uncovers the backup ledger.",
                    causal_mechanism="Forged timestamp swap on wire log",
                ),
            ],
            lead_router,
        )
        self.assertTrue(any("causal mechanism" in str(d.get("reason", "")) for d in dup_mechs))

        # 4) Flanderization + ExReflect subtext probe
        flander_doc = parse_fountain(
            "INT. PENTHOUSE SUITE 1010 - NIGHT\n\n"
            "SIMONE\nCheck the ledger, pull the folio, verify the routing.\n\n"
            "BENNETT\nI feel terrified because you know my secret.\n"
        )
        probe_rep = run_subtext_and_tell_probe(
            flander_doc, router=lead_router, use_llm=True, world_state=ws
        )
        codes = {f["code"] for f in probe_rep.issues}
        self.assertIn("DIAG_LEXICON_FLANDERIZATION", codes)
        self.assertIsNotNone(probe_rep.exreflect_audit)

        # 5) Multi-beat kinetic NSS export & <=1 held(@CHAR) cap
        kinetic_doc = parse_fountain(
            "Title: Kinetic Ep\nAuthor: Test\n\n"
            "INT. PENTHOUSE SUITE 1010 - NIGHT\n\n"
            "Simone inspects the brass magnifying glass and fountain pen at the supper table.\n\n"
            "SIMONE\nEvening, Mr. Brennan.\n\n"
            "BENNETT\nLeave the bottle.\n\n"
            "Simone crosses to the credenza phone.\n\n"
            "SIMONE\nThe switchboard logged two calls.\n\n"
            "BENNETT\nThen unplug it.\n\n"
            "Bennett rises and steps toward the hearth armchair.\n\n"
            "SIMONE\nToo late.\n\n"
            "BENNETT\nGet out.\n\n"
            "Simone stands still by the table.\n\n"
            "SIMONE\nGoodnight.\n"
        )
        nss_out = export_episode_to_nss(
            kinetic_doc,
            [1],
            world_state=ws,
            catalog_path=Path(__file__).resolve().parents[3] / "blender" / "standing_sets_catalog.json",
            episode_num=1,
        )
        self.assertIn(">> ep01_ch01_beat_1", nss_out)
        self.assertIn(">> ep01_ch01_beat_2", nss_out)
        self.assertLessEqual(len([ln for ln in nss_out.splitlines() if "held(@SIMONE)" in ln]), 1)


if __name__ == "__main__":
    unittest.main()
