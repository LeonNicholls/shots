"""Tests for 6-episode contained limited-series mode, voice_only cast, and episode exporters."""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

from scripts.feature_writer.cli import _group_scenes_by_episode, main as cli_main
from scripts.feature_writer.engine.actor_sandbox import CharacterActorSandbox, build_actor_context
from scripts.feature_writer.engine.architect import (
    ShowrunnerArchitect,
    _canonicalize_beat_slugline,
    _normalize_int_ext,
    format_spine_proof_ledger,
)
from scripts.feature_writer.engine.schemas import (
    ArchitectureValidationError,
    BeatCard,
    canonicalize_beat_card_characters,
)
from scripts.feature_writer.engine.writer_agent import (
    ScreenplayWriterAgent,
    extract_repeated_dialogue_phrases,
    normalize_scene_fountain,
)
from scripts.feature_writer.fountain.fdx_exporter import validate_fdx_xml
from scripts.feature_writer.fountain.nss_exporter import build_season_manifest, export_episode_to_nss
from scripts.feature_writer.fountain.parser import map_scenes_to_episodes, parse_fountain
from scripts.feature_writer.runtime.router import (
    MockProvider,
    ModelRouter,
    ModelTier,
    default_tier_models_for_provider,
    validate_prefix_stability,
)
from scripts.feature_writer.runtime.store import ProjectStore
from scripts.feature_writer.runtime.workflow import (
    FeatureWorkflow,
    _beat_cards_to_synthetic_doc,
    build_limited_series_coverage_packet,
)
from scripts.feature_writer.state.kg_ops import CausalPlotDAG, StoryKG
from scripts.feature_writer.state.schemas import (
    BudgetCharter,
    CharacterRecord,
    LocationRecord,
    PersonaDossier,
    PlotEventNode,
    PropRecord,
    WorldState,
    normalize_character_presence,
)
from scripts.feature_writer.verify.continuity_audit import ContinuityAuditor
from scripts.feature_writer.verify.coverage_panel import CrossFamilyCoveragePanel
from scripts.feature_writer.verify.line_producer import _match_catalog_set, analyze_producibility
from scripts.feature_writer.verify.physics_linter import lint_screenplay_physics

REPO_ROOT = Path(__file__).resolve().parents[3]
CATALOG_PATH = REPO_ROOT / "blender" / "standing_sets_catalog.json"


def _run_cli(argv: list[str]) -> tuple[int, dict[str, Any]]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = cli_main(argv)
    return rc, json.loads(buf.getvalue())


def _make_override_mock(overrides: dict[str, Any]) -> MockProvider:
    handlers = {
        purpose: (lambda _m, _pkt, p=payload: {"text": json.dumps(p), "input_tokens": 50, "output_tokens": 50})
        for purpose, payload in overrides.items()
    }
    return MockProvider(handlers=handlers)


class TestLimitedSeries(unittest.TestCase):
    def test_charter_preset_and_backwards_compat(self) -> None:
        ch = BudgetCharter.for_preset("thriller", "bottle_series", format_type="limited_series")
        self.assertTrue(ch.is_limited_series)
        self.assertEqual(ch.episode_count, 6)
        self.assertEqual(ch.chapters_per_episode, 5)
        self.assertEqual(ch.target_pages_min, 60)
        self.assertEqual(ch.target_pages_max, 72)
        self.assertEqual(ch.max_unique_locations, 4)
        self.assertEqual(ch.max_on_camera_characters, 4)
        self.assertEqual(ch.max_voice_only_characters, 3)
        self.assertTrue(ch.prefer_catalog_sets)
        self.assertEqual(ch.expected_sequence_count, 6)
        self.assertEqual(ch.act2_sequence_range(), (2, 5))

        restored = BudgetCharter.from_dict(ch.to_dict())
        self.assertEqual(restored.to_dict(), ch.to_dict())

        # Legacy 01_charter.json without limited-series fields must still load as feature
        legacy = BudgetCharter.from_dict(
            {
                "tier": "low_indie",
                "genre": "thriller",
                "target_pages_min": 105,
                "target_pages_max": 120,
                "max_unique_locations": 18,
                "max_shoot_days": 25,
                "budget_usd": 2500000,
                "max_flashbacks": 15,
            }
        )
        self.assertFalse(legacy.is_limited_series)
        self.assertEqual(legacy.expected_sequence_count, 8)
        self.assertEqual(legacy.act2_sequence_range(), (3, 6))

    def test_character_presence_and_fountain_os_normalization(self) -> None:
        self.assertEqual(normalize_character_presence(None), "on_camera")
        self.assertEqual(normalize_character_presence("remote_caller"), "voice_only")
        self.assertEqual(normalize_character_presence("narrator"), "voiceover")

        ws = WorldState()
        ws.entities.characters["MARA"] = CharacterRecord(char_id="MARA", name="Mara Vance", presence="on_camera")
        ws.entities.characters["HANDLER"] = CharacterRecord(
            char_id="HANDLER", name="Control Seven", aliases=["HANDLER", "CONTROL SEVEN"], presence="voice_only"
        )
        ws.entities.characters["NARRATOR"] = CharacterRecord(char_id="NARRATOR", name="Narrator", presence="voiceover")

        raw = (
            "INT. FBI LISTENING POST - NIGHT\n\n"
            "Mara checks the tape reel.\n\n"
            "MARA\n"
            "Line four is live.\n\n"
            "HANDLER\n"
            "Wipe the buffer.\n\n"
            "HANDLER (FILTERED)\n"
            "Now.\n\n"
            "NARRATOR\n"
            "It started three hours earlier.\n"
        )
        norm = normalize_scene_fountain(raw, ws)
        self.assertIn("\nMARA\n", norm)
        self.assertIn("\nHANDLER (O.S.)\n", norm)
        self.assertIn("\nHANDLER (FILTERED)\n", norm)
        self.assertIn("\nNARRATOR (V.O.)\n", norm)

    def test_architect_limited_series_gates_and_catalog_hints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "ls_arch"
            router = ModelRouter(provider=MockProvider())
            arch = ShowrunnerArchitect(router, proj, catalog_path=CATALOG_PATH)
            ch = BudgetCharter.for_preset("thriller", "bottle_series", format_type="limited_series").to_dict()
            ch["premise"] = "An analyst catches an unauthorized mirror wiretap."
            arch._write_plan("01_charter.json", ch)

            world = arch.generate_world_rules(ch)
            self.assertLessEqual(len(world["locations"]), 4)
            dossiers = arch.generate_character_dossiers(ch, world)
            ws = WorldState.load(proj)
            self.assertEqual(ws.entities.characters["HANDLER"].presence, "voice_only")
            seqs = arch.generate_eight_sequences(ch, {"catalyst": "a", "midpoint": "b", "all_is_lost": "c", "climax": "d", "subplots": [1, 2]})
            self.assertEqual(len(seqs["sequences"]), 6)
            cards = arch.generate_beat_cards(ch, world, dossiers, seqs)
            self.assertEqual(len(cards), 30)
            self.assertEqual(cards[0].scene_id, "E01_C01")
            self.assertEqual(cards[-1].scene_id, "E06_C05")
            self.assertTrue(all(c.epistemic_reversal for c in cards))

        # Negative gate checks: cast cap, chapter count, missing reversal
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "ls_bad_cast"
            bad_chars = [
                {
                    "char_id": f"C{i}",
                    "name": f"Char {i}",
                    "presence": "on_camera",
                    "hard_prohibitions": ["Never lie outright."],
                }
                for i in range(1, 6)
            ]
            stub = _make_override_mock({"architect_03_dossiers": {"facts": [], "characters": bad_chars}})
            arch = ShowrunnerArchitect(ModelRouter(provider=stub), proj, catalog_path=CATALOG_PATH)
            ch = BudgetCharter.for_preset("thriller", "bottle_series", format_type="limited_series").to_dict()
            arch._write_plan("01_charter.json", ch)
            world = arch.generate_world_rules(ch)
            # Confirm catalog hint was injected into architect_02_world prompt
            world_pkt = [c for c in stub.calls if c["purpose"] == "architect_02_world"][0]
            self.assertIn("fbi_listening_post", world_pkt["dynamic_suffix"])
            with self.assertRaises(ArchitectureValidationError) as ctx:
                arch.generate_character_dossiers(ch, world)
            self.assertEqual(ctx.exception.code, "ARCH_CAST_CAP_EXCEEDED")

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "ls_bad_rev"
            ch = BudgetCharter.for_preset("thriller", "bottle_series", format_type="limited_series").to_dict()
            bad_beats = {
                "beat_cards": [
                    {
                        "scene_id": f"E01_C{c:02d}",
                        "sequence_num": 1,
                        "episode_num": 1,
                        "chapter_num": c,
                        "slugline": "INT. FBI LISTENING POST - NIGHT",
                        "entering_value": "Control",
                        "exiting_value": "Doubt",
                        "participating_chars": ["MARA", "COLE"],
                        "target_eighths": 16,
                        "epistemic_reversal": "" if c == 1 else "Contradiction lands.",
                    }
                    for c in range(1, 6)
                ],
                "obligations": [],
            }
            stub = _make_override_mock({"architect_06_beats": bad_beats})
            arch = ShowrunnerArchitect(ModelRouter(provider=stub), proj)
            arch._write_plan("01_charter.json", ch)
            world = arch.generate_world_rules(ch)
            dossiers = arch.generate_character_dossiers(ch, world)
            with self.assertRaises(ArchitectureValidationError) as ctx:
                arch.generate_beat_cards(ch, world, dossiers, {"sequences": [{"sequence_num": 1, "title": "Ep 1", "act_num": 1}]})
            self.assertEqual(ctx.exception.code, "ARCH_MISSING_REVERSAL")

    def test_remote_channel_sandbox_and_continuity_voice_only_check(self) -> None:
        ws = WorldState(charter=BudgetCharter.for_preset("thriller", "bottle_series", format_type="limited_series"))
        ws.entities.characters["MARA"] = CharacterRecord(char_id="MARA", name="Mara Vance", presence="on_camera")
        ws.entities.characters["HANDLER"] = CharacterRecord(char_id="HANDLER", name="Control Seven", presence="voice_only")
        card = BeatCard(
            scene_id="E01_C01",
            sequence_num=1,
            episode_num=1,
            chapter_num=1,
            slugline="INT. FBI LISTENING POST - NIGHT",
            entering_value="Control",
            exiting_value="Exposure",
            participating_chars=["MARA", "HANDLER"],
            private_objectives={"MARA": "Trace the call.", "HANDLER": "Force a wipe."},
            target_eighths=16,
            epistemic_reversal="Call routes from inside the building.",
            hero_prop_focus="tape_reel",
        )
        mara_prefix, _ = build_actor_context("MARA", card, ws, [])
        handler_prefix, _ = build_actor_context("HANDLER", card, ws, [])
        self.assertNotIn("SILENT PASS MODE", mara_prefix)
        self.assertIn("REMOTE AUDIO-ONLY SPEAKER", handler_prefix)

        sb = CharacterActorSandbox(ModelRouter(provider=MockProvider()))
        transcript = sb.improvise_scene(card, ws)
        self.assertGreaterEqual(len(transcript.beats), 4)
        self.assertTrue(any(b.utterance for b in transcript.beats))

        auditor = ContinuityAuditor()
        bad_scene = "INT. FBI LISTENING POST - NIGHT\n\nMara leans over the console.\n\nHANDLER\nWipe the reel.\n"
        rep_bad = auditor.audit_scene("E01_C01", bad_scene, ws, StoryKG(), beat_card=card)
        self.assertFalse(rep_bad.passed)
        self.assertIn("CONT_VOICE_ONLY_ON_CAMERA", [d.code for d in rep_bad.defects])

        ok_scene = "INT. FBI LISTENING POST - NIGHT\n\nMara leans over the console.\n\nHANDLER (O.S.)\nWipe the reel.\n"
        rep_ok = auditor.audit_scene("E01_C01", ok_scene, ws, StoryKG(), beat_card=card)
        self.assertTrue(rep_ok.passed)

    def test_physics_and_line_producer_limited_series_gates(self) -> None:
        ch = BudgetCharter.for_preset("thriller", "bottle_series", format_type="limited_series")
        ws = WorldState(charter=ch)
        for i in range(1, 6):
            ws.entities.characters[f"C{i}"] = CharacterRecord(char_id=f"C{i}", name=f"C{i}", presence="on_camera")
        ws.entities.characters["VO1"] = CharacterRecord(char_id="VO1", name="VO1", presence="voice_only")

        short_ep_fountain = "\n\n".join(
            f"EXT. STREET CORNER - NIGHT\n\nA car chase erupts.\n\nC{i}\nKeep moving.\n\nVO1 (O.S.)\nTurn left.\n"
            for i in range(1, 6)
        )
        doc = parse_fountain(short_ep_fountain)
        dag = CausalPlotDAG()
        for seq in (2, 3, 4, 5):
            dag.add_node(PlotEventNode(event_id=f"EV_{seq}", scene_id=f"S{seq}", sequence_num=seq, summary="x", protagonist_active_choice=False))
        phys = lint_screenplay_physics(doc, charter=ch, plot_dag=dag)
        codes = {i["code"] for i in phys.issues}
        self.assertIn("PHYS_EPISODE_PAGE_RANGE", codes)
        self.assertIn("PHYS_ACT2_AGENCY", codes)

        lp = analyze_producibility(doc, charter=ch, standing_sets_catalog_path=CATALOG_PATH, world_state=ws)
        lp_codes = {i["code"] for i in lp.issues}
        self.assertIn("LP_ON_CAMERA_CAST_CAP_EXCEEDED", lp_codes)
        self.assertIn("LP_BOTTLE_EXT_DRIFT", lp_codes)
        self.assertEqual(lp.voice_only_cast_count, 1)

    def test_episode_nss_export_and_cli_limited_series_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "bottle_thriller"
            rc, out = _run_cli(
                [
                    "run",
                    str(proj),
                    "--premise",
                    "An audio analyst uncovers an unauthorized mirror wiretap inside her agency.",
                    "--format",
                    "limited_series",
                    "--genre",
                    "thriller",
                    "--skip-final-probes",
                    "--mock",
                ]
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out["status"], "complete")

            exports = out["exports"]
            self.assertEqual(len(exports["episode_fdx"]), 6)
            self.assertEqual(len(exports["episode_nss"]), 6)
            manifest_path = Path(exports["season_manifest"])
            self.assertTrue(manifest_path.exists())

            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["format_type"], "limited_series")
            self.assertEqual(manifest["episode_count"], 6)
            self.assertEqual(manifest["chapter_count"], 30)
            self.assertLessEqual(len(manifest["asset_summary"]["standing_sets"]), 4)
            self.assertLessEqual(len(manifest["asset_summary"]["on_camera_characters"]), 4)
            self.assertIn("HANDLER", manifest["asset_summary"]["voice_only_characters"])
            self.assertGreater(manifest["asset_summary"]["off_screen_dialogue_share_pct"], 0.0)

            for ep_fdx in exports["episode_fdx"]:
                xml_txt = Path(ep_fdx).read_text(encoding="utf-8")
                self.assertEqual(validate_fdx_xml(xml_txt), [])

            ep1_nss = Path(exports["episode_nss"][0]).read_text(encoding="utf-8")
            self.assertIn("presence: voice_only", ep1_nss)
            self.assertIn("HANDLER (O.S.)", ep1_nss)
            self.assertNotIn("@HANDLER holds position", ep1_nss)

            # Validate Episode 1 multi-scene .nss.md with the real TypeScript NSS linter if npx is available
            if shutil.which("npx"):
                proc = subprocess.run(
                    ["npx", "tsx", "scripts/generator/cli.ts", "lint", str(exports["episode_nss"][0]), "--draft"],
                    cwd=str(REPO_ROOT),
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)

            # Exercise `export-nss --all-episodes` & `export-fdx --per-episode`
            nss_dir = Path(tmp) / "nss_eps"
            rc_nss, out_nss = _run_cli(["export-nss", str(proj), "--all-episodes", "-o", str(nss_dir)])
            self.assertEqual(rc_nss, 0)
            self.assertEqual(out_nss["count"], 6)

            fdx_out = Path(tmp) / "custom_season.fdx"
            rc_fdx, out_fdx = _run_cli(["export-fdx", str(proj), "-o", str(fdx_out), "--per-episode"])
            self.assertEqual(rc_fdx, 0)
            self.assertEqual(len(out_fdx["episode_fdx_files"]), 6)

            # Exercise `estimate --format limited_series`
            rc_est, out_est = _run_cli(["estimate", "--format", "limited_series"])
            self.assertEqual(rc_est, 0)
            self.assertEqual(out_est["format_type"], "limited_series")
            self.assertEqual(out_est["num_scenes"], 30)

    def test_episode_nss_prunes_unreferenced_props_and_prioritizes_text_matches(self) -> None:
        src = (
            "Title: Margin Test\n"
            "Author: Test Writer\n\n"
            "INT. PRECINCT OFFICE - NIGHT\n\n"
            "Miriam slides the brass loupe across the coroner polaroid.\n\n"
            "BACK TO SCENE\n\n"
            "She closes the intake log.\n\n"
            "MIRIAM GRAVES\n"
            "Look at the watch glare.\n\n"
            "DECLAN FLETCHER\n"
            "Check the intake log.\n"
        )
        doc = parse_fountain(src)
        ws = WorldState()
        ws.entities.characters["MIRIAM_GRAVES"] = CharacterRecord(
            char_id="MIRIAM_GRAVES",
            name="Miriam Graves",
            presence="on_camera",
            nss_dna="40s woman in charcoal blazer, neutral calm expression",
        )
        ws.entities.characters["DECLAN_FLETCHER"] = CharacterRecord(
            char_id="DECLAN_FLETCHER",
            name="Declan Fletcher",
            presence="on_camera",
            nss_dna="50s man in police uniform shirt, neutral calm expression",
        )
        ws.entities.locations["PRECINCT"] = LocationRecord(
            loc_id="PRECINCT",
            canonical_name="PRECINCT OFFICE",
            description="Municipal police captain office with oak desk",
            nss_set_id="police_captain_office",
            nss_zones=["executive_desk_zone"],
        )
        # Put Ep6 unrelated props BEFORE Ep1 in-scene props to confirm text-match ordering + pruning
        for idx in range(1, 5):
            ws.entities.props[f"EP6_PROP_{idx}"] = PropRecord(
                prop_id=f"EP6_PROP_{idx}",
                name=f"episode six binder {idx}",
                owner_char_id="DECLAN_FLETCHER",
                location_id="PRECINCT",
                nss_prompt=f"late season binder number {idx}",
            )
        ws.entities.props["CORONER_POLAROID"] = PropRecord(
            prop_id="CORONER_POLAROID",
            name="coroner polaroid",
            owner_char_id="MIRIAM_GRAVES",
            location_id="PRECINCT",
            nss_prompt="glossy crime scene Polaroid with watch glare",
        )
        ws.entities.props["BRASS_LOUPE"] = PropRecord(
            prop_id="BRASS_LOUPE",
            name="brass loupe",
            owner_char_id="MIRIAM_GRAVES",
            location_id="PRECINCT",
            nss_prompt="10x brass jeweler loupe",
        )

        nss_text = export_episode_to_nss(
            doc,
            [1],
            world_state=ws,
            catalog_path=CATALOG_PATH,
            episode_num=1,
            episode_title="Exposure Time",
        )
        self.assertIn("$CORONER_POLAROID", nss_text)
        self.assertIn("$BRASS_LOUPE", nss_text)
        self.assertIn("BACK TO SCENE.", nss_text)
        for idx in range(1, 5):
            self.assertNotIn(f"EP6_PROP_{idx}", nss_text)

        if shutil.which("npx"):
            with tempfile.TemporaryDirectory() as tmp:
                p = Path(tmp) / "ep01.nss.md"
                p.write_text(nss_text, encoding="utf-8")
                proc = subprocess.run(
                    ["npx", "tsx", "scripts/generator/cli.ts", "lint", str(p), "--draft"],
                    cwd=str(REPO_ROOT),
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
                self.assertNotIn("W001", proc.stdout)

    def test_limited_series_chapter_pacing_and_voice_contrast_prompts(self) -> None:
        ws = WorldState(charter=BudgetCharter.for_preset("crime", "bottle_series", format_type="limited_series"))
        ws.entities.characters["MIRIAM"] = CharacterRecord(char_id="MIRIAM", name="Miriam Graves", presence="on_camera")
        ws.entities.characters["DECLAN"] = CharacterRecord(char_id="DECLAN", name="Declan Fletcher", presence="on_camera")
        ws.personas["MIRIAM"] = PersonaDossier(
            char_id="MIRIAM",
            syntactic_rhythm="Short surgical questions; never explains her reasoning twice.",
            lexical_exemplars=["Check the margin.", "Your ink bled."],
            hard_prohibitions=["Never raise voice."],
        )
        ws.personas["DECLAN"] = PersonaDossier(
            char_id="DECLAN",
            syntactic_rhythm="Folksy civic deflection wrapped in bureaucratic warmth.",
            lexical_exemplars=["Paperwork slips, friend.", "Take it up Monday."],
            hard_prohibitions=["Never admit fault."],
        )
        card = BeatCard(
            scene_id="E01_C01",
            sequence_num=1,
            episode_num=1,
            chapter_num=1,
            slugline="INT. PRECINCT OFFICE - NIGHT",
            entering_value="Control",
            exiting_value="Doubt",
            participating_chars=["MIRIAM", "DECLAN"],
            private_objectives={"MIRIAM": "Expose date stamp.", "DECLAN": "Seal pouch."},
            target_eighths=18,
            epistemic_reversal="Stamp ink contradicts dispatch time.",
        )
        mock = MockProvider()
        sb = CharacterActorSandbox(ModelRouter(provider=mock))
        transcript = sb.improvise_scene(card, ws)
        self.assertGreaterEqual(len(transcript.beats), 7)

        writer = ScreenplayWriterAgent(ModelRouter(provider=mock))
        prefix = writer.build_frozen_bible_prefix(ws)
        self.assertIn("cadence_samples=", prefix)
        self.assertIn("Check the margin.", prefix)

        writer.draft_scene(card, transcript, ws, prefix)
        draft_call = [c for c in mock.calls if c["purpose"] == "writer_scene"][-1]
        self.assertIn("450-596 words", draft_call["dynamic_suffix"])
        self.assertIn("LIMITED-SERIES CHAPTER PACING", draft_call["dynamic_suffix"])
        self.assertIn("VOICE CONTRAST", draft_call["dynamic_suffix"])

        writer.polish_scene_dialogue(
            "E01_C01",
            "INT. PRECINCT OFFICE - NIGHT\n\nMIRIAM\nCheck the margin.\n",
            card,
            ws,
            prefix,
        )
        polish_call = [c for c in mock.calls if c["purpose"] == "dialogue_polish"][-1]
        self.assertIn("LENGTH BAND (18/8 pages = ~2.25 pages; HARD BAND 1.80-2.50 pages)", polish_call["dynamic_suffix"])
        self.assertIn("VOICE CONTRAST GUARD", polish_call["dynamic_suffix"])

    def test_architect_injects_banned_cliche_names_into_dossiers_and_spine(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mock = MockProvider()
            arch = ShowrunnerArchitect(ModelRouter(provider=mock), Path(tmp) / "arch_names", catalog_path=CATALOG_PATH)
            ch = BudgetCharter.for_preset("crime", "bottle_series", format_type="limited_series").to_dict()
            arch._write_plan("01_charter.json", ch)
            world = arch.generate_world_rules(ch)
            dossiers = arch.generate_character_dossiers(ch, world)
            arch.generate_plot_spine(ch, world, dossiers, use_fork_search=False)

            dossier_pkt = [c for c in mock.calls if c["purpose"] == "architect_03_dossiers"][-1]
            spine_pkt = [c for c in mock.calls if c["purpose"] == "architect_04_spine"][-1]
            self.assertIn("BANNED CLICHE NAMES", dossier_pkt["dynamic_suffix"])
            self.assertIn("Mercer", dossier_pkt["dynamic_suffix"])
            self.assertIn("SHARPLY CONTRASTING spoken speech fingerprints", dossier_pkt["dynamic_suffix"])
            self.assertIn("BANNED CLICHE NAMES", spine_pkt["dynamic_suffix"])
            self.assertIn("Vance", spine_pkt["dynamic_suffix"])

    def test_limited_series_coverage_packet_preserves_full_season_without_truncation(self) -> None:
        ch = BudgetCharter.for_preset("crime", "bottle_series", format_type="limited_series")
        ws = WorldState(charter=ch)
        cards: list[BeatCard] = []
        seqs: list[dict[str, Any]] = []
        scene_blocks: list[str] = []
        for ep in range(1, 7):
            seqs.append({"episode_num": ep, "sequence_num": ep, "title": f"EpTitle_{ep}", "cliffhanger_hook": f"Hook_{ep}"})
            for chap in range(1, 6):
                sid = f"E{ep:02d}_C{chap:02d}"
                cards.append(
                    BeatCard(
                        scene_id=sid,
                        sequence_num=ep,
                        episode_num=ep,
                        chapter_num=chap,
                        slugline="INT. PRECINCT OFFICE - NIGHT",
                        entering_value="A",
                        exiting_value="B",
                        epistemic_reversal=f"Reversal_{ep}_{chap}",
                        hero_prop_focus=f"prop_{ep}_{chap}",
                    )
                )
                filler = f"EPISODE_{ep}_CHAPTER_{chap}_MARKER " + ("Detail line fills page space. " * 25)
                scene_blocks.append(f"INT. PRECINCT OFFICE - NIGHT\n\n{filler}\n\nMIRIAM\nCheck {sid}.\n")

        doc = parse_fountain("\n\n".join(scene_blocks))
        packet = build_limited_series_coverage_packet(doc, ws, beat_cards=cards, sequences=seqs)
        self.assertGreater(len(packet), 8500)
        for ep in range(1, 7):
            self.assertIn(f"Reversal_{ep}_5", packet)
            self.assertIn(f"Hook_{ep}", packet)
        self.assertIn("EPISODE_1_CHAPTER_1_MARKER", packet)
        self.assertIn("EPISODE_6_CHAPTER_5_MARKER", packet)

        judge_mock = MockProvider()
        panel = CrossFamilyCoveragePanel("gemini", {"openai": ModelRouter(provider=judge_mock)})
        panel.evaluate_draft(packet, scene_id="FULL", max_excerpt_chars=26000)
        eval_call = [c for c in judge_mock.calls if c["purpose"] == "coverage_eval"][-1]
        self.assertIn("SEASON EPISODE & CHAPTER MAP:", eval_call["dynamic_suffix"])
        self.assertIn("Hook_1", eval_call["dynamic_suffix"])
        self.assertIn("EPISODE_6_CHAPTER_5_MARKER", eval_call["dynamic_suffix"])

    def test_cli_run_reports_accurate_per_role_tier_models(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "tier_report"
            rc, payload = _run_cli(
                [
                    "run",
                    str(proj),
                    "--premise",
                    "A records clerk catches a forged midnight log.",
                    "--provider",
                    "gemini",
                    "--skip-final-probes",
                    "--mock",
                ]
            )
            expected_tiers = default_tier_models_for_provider("gemini")
            self.assertEqual(rc, 0)
            self.assertEqual(payload["routing"]["plan"]["model"], expected_tiers[ModelTier.FRONTIER.value])
            self.assertEqual(payload["routing"]["draft"]["model"], expected_tiers[ModelTier.WORKHORSE.value])
            self.assertEqual(payload["routing"]["draft"]["frontier_model"], expected_tiers[ModelTier.FRONTIER.value])
            self.assertEqual(payload["routing"]["fast"]["model"], expected_tiers[ModelTier.FAST.value])
            self.assertEqual(payload["routing"]["tension"]["model"], expected_tiers[ModelTier.FAST.value])

    def test_catalog_matcher_possessive_police_captain_office_and_world_state_override(self) -> None:
        cat_sets = json.loads(CATALOG_PATH.read_text(encoding="utf-8")).get("sets") or {}
        self.assertEqual(_match_catalog_set("POLICE CAPTAIN'S OFFICE", cat_sets), "police_captain_office")

        doc = parse_fountain("INT. CAPTAIN'S HQ - NIGHT\n\nDECLAN\nCheck the ledger.\n")
        ws = WorldState(charter=BudgetCharter.for_preset("crime", "bottle_series", format_type="limited_series"))
        ws.entities.locations["HQ"] = LocationRecord(
            loc_id="HQ",
            canonical_name="CAPTAIN'S HQ",
            nss_set_id="police_captain_office",
        )
        lp = analyze_producibility(doc, charter=ws.charter, standing_sets_catalog_path=CATALOG_PATH, world_state=ws)
        self.assertEqual(lp.standing_set_coverage["matched_locations"]["CAPTAIN'S HQ"], "police_captain_office")

    def test_bottle_series_night_interiors_pass_schedule_gate(self) -> None:
        ch = BudgetCharter.for_preset("crime", "bottle_series", format_type="limited_series")
        ch.max_unique_locations = 4
        scenes = []
        for idx in range(1, 31):
            tod = "NIGHT" if idx <= 22 else "DAY"
            loc = ("POLICE CAPTAIN OFFICE", "DINER", "RECORDS ROOM", "APARTMENT LOFT")[(idx - 1) % 4]
            body = "Action paragraph fills about two pages cleanly. " * 18
            scenes.append(
                f"INT. {loc} - {tod}\n\n{body}\n\nMIRIAM\nCheck entry {idx}.\n\nDECLAN\nWait for the log.\n"
            )
        doc = parse_fountain("\n\n".join(scenes))
        lp = analyze_producibility(doc, charter=ch, standing_sets_catalog_path=CATALOG_PATH)
        self.assertTrue(lp.producible, msg=f"Unexpected LP issues: {lp.issues}")
        self.assertNotIn("LP_SCHEDULE_EXCEEDED", {i["code"] for i in lp.issues})

    def test_normalize_scene_fountain_collapses_unambiguous_shortened_role_cue(self) -> None:
        ws = WorldState()
        ws.entities.characters["FORENSICS_LAB_TECH"] = CharacterRecord(
            char_id="FORENSICS_LAB_TECH",
            name="Forensics Lab Tech",
            presence="voice_only",
        )
        ws.entities.characters["RADIO_ANNOUNCER"] = CharacterRecord(
            char_id="RADIO_ANNOUNCER",
            name="Local Radio Announcer",
            presence="voice_only",
        )
        raw = (
            "INT. PRECINCT OFFICE - NIGHT\n\n"
            "Static fills the room.\n\n"
            "FORENSICS TECH\n"
            "The print timestamp is nine-fifteen.\n"
        )
        norm = normalize_scene_fountain(raw, ws)
        self.assertIn("FORENSICS LAB TECH (O.S.)", norm)
        self.assertNotIn("FORENSICS TECH (O.S.)", norm)

    def test_silent_chapter_infers_on_camera_actor_instead_of_ensemble_lead(self) -> None:
        src = (
            "Title: Silent Test\n"
            "Author: Test Writer\n\n"
            "INT. MUNICIPAL RECORDS ROOM - NIGHT\n\n"
            "Miriam Graves angles the gooseneck lamp over the custody ledger and peels back the white slip.\n"
        )
        doc = parse_fountain(src)
        ws = WorldState()
        ws.entities.characters["MIRIAM_GRAVES"] = CharacterRecord(
            char_id="MIRIAM_GRAVES",
            name="Miriam Graves",
            aliases=["MIRIAM"],
            presence="on_camera",
            nss_dna="40s woman in charcoal blazer, neutral calm expression",
        )
        ws.entities.characters["VOICE_HANDLER"] = CharacterRecord(
            char_id="VOICE_HANDLER",
            name="Dispatch",
            presence="voice_only",
        )
        ws.entities.locations["RECORDS"] = LocationRecord(
            loc_id="RECORDS",
            canonical_name="MUNICIPAL RECORDS ROOM",
            description="Windowless archive room with shelving rows",
            nss_set_id="records_room",
            nss_zones=["reading_desk_zone"],
        )
        nss_text = export_episode_to_nss(doc, [1], world_state=ws, catalog_path=CATALOG_PATH, episode_num=4)
        self.assertIn("@MIRIAM_GRAVES", nss_text)
        self.assertNotIn("ENSEMBLE_LEAD", nss_text)

    def test_early_catchphrase_loop_extraction_feeds_draft_scene(self) -> None:
        s1 = "INT. DINER - NIGHT\n\nRAFAEL\nCoffee a quarter all night, sit down.\n"
        s2 = "INT. DINER - DAY\n\nRAFAEL\nCoffee a quarter all night, take a booth.\n"
        phrases = extract_repeated_dialogue_phrases([s1, s2], min_words=4, min_count=2)
        self.assertTrue(any("coffee a quarter all night" in p for p in phrases), msg=f"phrases={phrases}")

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "loop_guard"
            ProjectStore.init_project(proj, slug="loop_guard", genre="crime", budget_tier="bottle_series", format_type="limited_series")
            mock = MockProvider()
            router = ModelRouter(provider=mock)
            wf = FeatureWorkflow(proj, router, catalog_path=CATALOG_PATH)
            ch = BudgetCharter.for_preset("crime", "bottle_series", format_type="limited_series").to_dict()
            ch["premise"] = "Test"
            (proj / "plan" / "01_charter.json").write_text(json.dumps(ch), encoding="utf-8")
            (proj / "plan" / "02_world_rules.json").write_text(json.dumps({"immutable_facts": [], "locations": []}), encoding="utf-8")
            (proj / "plan" / "03_character_dossiers.json").write_text(
                json.dumps({"facts": [], "characters": [{"char_id": "RAFAEL", "name": "Rafael", "hard_prohibitions": ["x"]}]}),
                encoding="utf-8",
            )
            (proj / "plan" / "06_beat_cards.json").write_text(
                json.dumps(
                    {
                        "beat_cards": [
                            {
                                "scene_id": f"E01_C0{i}",
                                "sequence_num": 1,
                                "episode_num": 1,
                                "chapter_num": i,
                                "slugline": "INT. DINER - NIGHT",
                                "entering_value": "A",
                                "exiting_value": "B",
                                "participating_chars": ["RAFAEL"],
                                "epistemic_reversal": "Turn",
                            }
                            for i in (1, 2, 3)
                        ]
                    }
                ),
                encoding="utf-8",
            )
            ws = WorldState(charter=BudgetCharter.from_dict(ch))
            ws.entities.characters["RAFAEL"] = CharacterRecord(char_id="RAFAEL", name="Rafael", presence="on_camera")
            ws.personas["RAFAEL"] = PersonaDossier(char_id="RAFAEL", hard_prohibitions=["x"])
            ws.save(proj)

            # Force identical repeated 4-word line in drafts 1 & 2, then inspect draft 3 prompt
            call_idx = {"n": 0}
            orig_writer = wf.writer.draft_scene

            def _fixed_draft(card, transcript, world_state, stable_prefix, **kwargs):
                call_idx["n"] += 1
                if call_idx["n"] <= 2:
                    txt = "INT. DINER - NIGHT\n\nRAFAEL\nCoffee a quarter all night, sit down.\n"
                    sp = proj / "script" / "scenes" / f"{card.scene_id}.fountain"
                    sp.parent.mkdir(parents=True, exist_ok=True)
                    sp.write_text(txt, encoding="utf-8")
                    wf.writer.assemble_full_script(proj)
                    return txt
                return orig_writer(card, transcript, world_state, stable_prefix, **kwargs)

            wf.writer.draft_scene = _fixed_draft  # type: ignore[method-assign]
            wf.run_phase_b(dialogue_polish=False)
            draft3_calls = [c for c in mock.calls if c["purpose"] == "writer_scene"]
            self.assertTrue(draft3_calls)
            self.assertIn("coffee a quarter all night", draft3_calls[-1]["dynamic_suffix"].lower())

    def test_beat_card_strips_trailing_presence_annotations(self) -> None:
        card = BeatCard.from_dict(
            {
                "scene_id": "E02_C01",
                "sequence_num": 2,
                "participating_chars": ["C1 (on_camera)", "C1", "C5 (voice_only)", "C6 (V.O.)"],
                "private_objectives": {
                    "C1 (on_camera)": "Hold leverage.",
                    "C5 (voice_only)": "Stall response.",
                },
            }
        )
        self.assertEqual(card.participating_chars, ["C1", "C5", "C6"])
        self.assertEqual(card.private_objectives, {"C1": "Hold leverage.", "C5": "Stall response."})

    def test_line_producer_collapses_location_aliases_via_world_state(self) -> None:
        ch = BudgetCharter.for_preset("crime", "bottle_series", format_type="limited_series")
        ws = WorldState(charter=ch)
        ws.entities.locations["CAP"] = LocationRecord(
            loc_id="CAP",
            canonical_name="Captain's Office",
            aliases=["Police Captain Office"],
            nss_set_id="police_captain_office",
        )
        ws.entities.locations["DIN"] = LocationRecord(
            loc_id="DIN",
            canonical_name="Route 66 Diner",
            aliases=["Diner"],
            nss_set_id="diner",
        )
        ws.entities.locations["REC"] = LocationRecord(
            loc_id="REC",
            canonical_name="Municipal Records Room",
            aliases=["Records Room"],
            nss_set_id="records_room",
        )
        src = (
            "INT. CAPTAIN'S OFFICE - NIGHT\n\nC1\nOpen it.\n\n"
            "INT. POLICE CAPTAIN OFFICE - DAY\n\nC1\nSeal it.\n\n"
            "INT. ROUTE 66 DINER - NIGHT\n\nC1\nPour coffee.\n\n"
            "INT. DINER - DAY\n\nC1\nCheck tape.\n\n"
            "INT. MUNICIPAL RECORDS ROOM - NIGHT\n\nC1\nPull ledger.\n\n"
            "INT. RECORDS ROOM - DAY\n\nC1\nSign it.\n"
        )
        doc = parse_fountain(src)
        lp = analyze_producibility(doc, charter=ch, standing_sets_catalog_path=CATALOG_PATH, world_state=ws)
        self.assertEqual(lp.unique_locations, 3)
        self.assertTrue(lp.producible, msg=f"Unexpected LP issues: {lp.issues}")

    def test_architect_beat_cards_canonicalize_alias_sluglines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "canon_slugs"
            ProjectStore.init_project(proj, slug="canon", genre="crime", budget_tier="bottle_series", format_type="limited_series")
            ws = WorldState.load(proj)
            ws.entities.locations["police_captain_office"] = LocationRecord(
                loc_id="police_captain_office",
                canonical_name="Captain's Office",
                aliases=["Police Captain Office"],
                int_ext="INT.",
            )
            ws.save(proj)
            stub = _make_override_mock(
                {
                    "architect_06_beats": {
                        "beat_cards": [
                            {
                                "scene_id": f"E01_C0{i}",
                                "sequence_num": 1,
                                "episode_num": 1,
                                "chapter_num": i,
                                "slugline": "INT. POLICE CAPTAIN OFFICE - NIGHT" if i % 2 else "INT. CAPTAIN'S OFFICE - DAY",
                                "entering_value": "Control",
                                "exiting_value": "Doubt",
                                "participating_chars": ["C1 (on_camera)"],
                                "epistemic_reversal": "Logbook date fails.",
                            }
                            for i in range(1, 6)
                        ],
                        "obligations": [],
                    }
                }
            )
            arch = ShowrunnerArchitect(ModelRouter(provider=stub), proj, catalog_path=CATALOG_PATH)
            ch = BudgetCharter.for_preset("crime", "bottle_series", format_type="limited_series").to_dict()
            world = {"immutable_facts": [], "locations": [{"loc_id": "police_captain_office", "canonical_name": "Captain's Office"}]}
            dossiers = {"characters": [{"char_id": "C1", "name": "Miriam Graves", "presence": "on_camera", "hard_prohibitions": ["x"]}]}
            cards = arch.generate_beat_cards(ch, world, dossiers, {"sequences": [{"sequence_num": 1, "episode_num": 1, "title": "Ep 1", "act_num": 1}]})
            self.assertEqual(cards[0].slugline, "INT. Captain's Office - NIGHT")
            self.assertEqual(cards[0].participating_chars, ["C1"])

    def test_beat_card_hoists_nested_fields_and_coerces_dicts(self) -> None:
        nested_card = {
            "scene_id": "E06_C03",
            "sequence_num": 6,
            "slugline": "LOC-02: interior Prescott's Diner — Booth Row — DAY",
            "entering_value": {
                "valence": 0.0,
                "power": "Rafael controls the diner",
                "emotional": "Surface normalcy",
            },
            "is_high_stakes": True,
            "protagonist_active_choice": {
                "character_id": "CHR-03",
                "choice_type": "passive_receipt",
                "participating_chars": ["CHR-01 (on_camera)", "CHR-03"],
                "private_objectives": {"CHR-01": "Test Rafael", "CHR-03": "Serve coffee"},
                "summary": "Miriam asks about the mat.",
                "target_eighths": 17,
                "episode_num": 6,
                "chapter_num": 3,
                "epistemic_reversal": {
                    "description": "Rafael's menu price reveals quiet complicity.",
                    "type": "economic_reversal",
                },
                "hero_prop_focus": "laminated_menu",
            },
        }
        bc = BeatCard.from_dict(nested_card)
        self.assertTrue(bc.protagonist_active_choice)
        self.assertEqual(bc.participating_chars, ["CHR-01", "CHR-03"])
        self.assertEqual(bc.episode_num, 6)
        self.assertEqual(bc.chapter_num, 3)
        self.assertEqual(bc.epistemic_reversal, "Rafael's menu price reveals quiet complicity.")
        self.assertEqual(bc.hero_prop_focus, "laminated_menu")
        self.assertEqual(bc.summary, "Miriam asks about the mat.")
        self.assertIn("Rafael controls the diner", bc.entering_value)
        self.assertNotIn("valence", bc.entering_value)

        empty_rev = BeatCard.from_dict(
            {
                "scene_id": "E01_C01",
                "sequence_num": 1,
                "slugline": "INT. DINER - DAY",
                "entering_value": "A",
                "exiting_value": "B",
                "epistemic_reversal": "",
            }
        )
        self.assertEqual(empty_rev.epistemic_reversal, "")

    def test_normalize_int_ext_and_canonicalize_non_fountain_beat_slugline(self) -> None:
        self.assertEqual(_normalize_int_ext("interior"), "INT.")
        self.assertEqual(_normalize_int_ext("interior/exterior"), "INT./EXT.")
        self.assertEqual(_normalize_int_ext("exterior"), "EXT.")

        ws = WorldState()
        ws.entities.locations["LOC-02"] = LocationRecord(
            loc_id="LOC-02",
            canonical_name="Prescott's Diner — Booth Row and Kitchen Pass",
            int_ext="interior",
        )
        fixed = _canonicalize_beat_slugline(
            "LOC-02: interior Prescott's Diner — Booth Row and Kitchen Pass — DAY (DAY TWELVE)",
            ws.entities.locations,
            ws.entities.resolve_location,
        )
        self.assertEqual(fixed, "INT. Prescott's Diner — Booth Row and Kitchen Pass - DAY (DAY TWELVE)")

    def test_beat_card_chunk_repair_retry_and_checkpoint_eviction(self) -> None:
        def _ep_cards(ep: int, *, missing_rev_idx: int | None = None) -> list[dict[str, Any]]:
            return [
                {
                    "scene_id": f"E{ep:02d}_C{c:02d}",
                    "sequence_num": ep,
                    "episode_num": ep,
                    "chapter_num": c,
                    "slugline": "LOC-01: interior Precinct Office — NIGHT",
                    "entering_value": "Control",
                    "exiting_value": "Exposure",
                    "participating_chars": ["C1"],
                    "epistemic_reversal": "" if missing_rev_idx == c else f"Ep {ep} Ch {c} reversal.",
                }
                for c in range(1, 6)
            ]

        # 1) Chunk repair retry recovers missing epistemic_reversal without aborting
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "retry_ok"
            ProjectStore.init_project(proj, slug="retry", genre="crime", budget_tier="bottle_series", format_type="limited_series")
            calls: list[dict[str, Any]] = []

            def _beat_handler(_model: str, pkt: Any) -> dict[str, Any]:
                calls.append({"suffix": pkt.dynamic_suffix, "meta": pkt.metadata})
                payload = _ep_cards(1, missing_rev_idx=3 if len(calls) == 1 else None)
                return {"text": json.dumps({"beat_cards": payload, "obligations": []}), "input_tokens": 20, "output_tokens": 20}

            provider = MockProvider(handlers={"architect_06_beats": _beat_handler})
            arch = ShowrunnerArchitect(ModelRouter(provider=provider), proj, catalog_path=CATALOG_PATH)
            ch = BudgetCharter.for_preset("crime", "bottle_series", format_type="limited_series").to_dict()
            world = {"immutable_facts": [], "locations": [{"loc_id": "LOC-01", "canonical_name": "Precinct Office", "int_ext": "interior"}]}
            arch._write_plan("01_charter.json", ch)
            ws = WorldState.load(proj)
            ws.entities.locations["LOC-01"] = LocationRecord(loc_id="LOC-01", canonical_name="Precinct Office", int_ext="interior")
            ws.save(proj)
            dossiers = {"characters": [{"char_id": "C1", "name": "Miriam", "presence": "on_camera", "hard_prohibitions": ["x"]}]}
            cards = arch.generate_beat_cards(ch, world, dossiers, {"sequences": [{"sequence_num": 1, "episode_num": 1, "title": "Ep 1", "act_num": 1}]})
            self.assertEqual(len(calls), 2)
            self.assertIn("PREVIOUS ATTEMPT FAILED VALIDATION", calls[1]["suffix"])
            self.assertEqual(len(cards), 5)
            self.assertEqual(cards[0].slugline, "INT. Precinct Office - NIGHT")
            self.assertFalse((proj / "plan" / ".06_beat_cards_partial.json").exists())
            self.assertTrue((proj / "plan" / "06_beat_cards.json").exists())

        # 2) Corrupted checkpoint auto-evicts only the invalid episode on resume
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "evict_resume"
            ProjectStore.init_project(proj, slug="evict", genre="crime", budget_tier="bottle_series", format_type="limited_series")
            (proj / "plan" / ".06_beat_cards_partial.json").write_text(
                json.dumps(
                    {
                        "completed_seq_nums": [1, 2],
                        "beat_cards": _ep_cards(1) + _ep_cards(2, missing_rev_idx=3),
                        "obligations": [],
                    }
                ),
                encoding="utf-8",
            )
            seen_seq_calls: list[list[int]] = []

            def _resume_handler(_model: str, pkt: Any) -> dict[str, Any]:
                snums = list(pkt.metadata.get("sequence_nums") or [])
                seen_seq_calls.append(snums)
                cards_payload = []
                for sn in snums:
                    cards_payload.extend(_ep_cards(sn))
                return {"text": json.dumps({"beat_cards": cards_payload, "obligations": []}), "input_tokens": 20, "output_tokens": 20}

            provider = MockProvider(handlers={"architect_06_beats": _resume_handler})
            arch = ShowrunnerArchitect(ModelRouter(provider=provider), proj, catalog_path=CATALOG_PATH)
            ch = BudgetCharter.for_preset("crime", "bottle_series", format_type="limited_series").to_dict()
            world = {"immutable_facts": [], "locations": [{"loc_id": "LOC-01", "canonical_name": "Precinct Office", "int_ext": "INT."}]}
            dossiers = {"characters": [{"char_id": "C1", "name": "Miriam", "presence": "on_camera", "hard_prohibitions": ["x"]}]}
            cards = arch.generate_beat_cards(
                ch,
                world,
                dossiers,
                {
                    "sequences": [
                        {"sequence_num": 1, "episode_num": 1, "title": "Ep 1", "act_num": 1},
                        {"sequence_num": 2, "episode_num": 2, "title": "Ep 2", "act_num": 1},
                    ]
                },
            )
            self.assertEqual(seen_seq_calls, [[2]])
            self.assertEqual(len(cards), 10)
            self.assertTrue(all(c.epistemic_reversal.strip() for c in cards))

        # 3) When both attempt and retry fail, invalid sequence is NOT checkpointed
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "no_bad_ckpt"
            ProjectStore.init_project(proj, slug="badckpt", genre="crime", budget_tier="bottle_series", format_type="limited_series")
            calls_bad: list[int] = []

            def _always_bad(_model: str, _pkt: Any) -> dict[str, Any]:
                calls_bad.append(1)
                return {
                    "text": json.dumps({"beat_cards": _ep_cards(1, missing_rev_idx=4), "obligations": []}),
                    "input_tokens": 20,
                    "output_tokens": 20,
                }

            arch = ShowrunnerArchitect(ModelRouter(provider=MockProvider(handlers={"architect_06_beats": _always_bad})), proj, catalog_path=CATALOG_PATH)
            ch = BudgetCharter.for_preset("crime", "bottle_series", format_type="limited_series").to_dict()
            world = {"immutable_facts": [], "locations": [{"loc_id": "LOC-01", "canonical_name": "Precinct Office", "int_ext": "INT."}]}
            dossiers = {"characters": [{"char_id": "C1", "name": "Miriam", "presence": "on_camera", "hard_prohibitions": ["x"]}]}
            with self.assertRaises(ArchitectureValidationError) as ctx:
                arch.generate_beat_cards(ch, world, dossiers, {"sequences": [{"sequence_num": 1, "episode_num": 1, "title": "Ep 1", "act_num": 1}]})
            self.assertEqual(ctx.exception.code, "ARCH_MISSING_REVERSAL")
            self.assertEqual(len(calls_bad), 2)
            self.assertFalse((proj / "plan" / ".06_beat_cards_partial.json").exists())

    def test_line_producer_compound_offscreen_extension_stays_voice_only(self) -> None:
        ch = BudgetCharter.for_preset("crime", "bottle_series", format_type="limited_series")
        ws = WorldState(charter=ch)
        ws.entities.locations["LOC-01"] = LocationRecord("LOC-01", "Precinct Office", nss_set_id="police_captain_office")
        ws.entities.characters["MIRIAM"] = CharacterRecord("MIRIAM", "Miriam Graves", presence="on_camera")
        src = (
            "INT. PRECINCT OFFICE - NIGHT\n\n"
            "MIRIAM\nWho logged it?\n\n"
            "EDIE HALLORAN (V.O., CONT'D)\nItem three requires a name.\n"
        )
        doc = parse_fountain(src)
        lp = analyze_producibility(doc, charter=ch, standing_sets_catalog_path=CATALOG_PATH, world_state=ws)
        self.assertEqual(lp.on_camera_cast, ["MIRIAM GRAVES"])
        self.assertEqual(lp.voice_only_cast, ["EDIE HALLORAN"])
        self.assertTrue(lp.producible, msg=f"Unexpected LP issues: {lp.issues}")

    def test_limited_series_coverage_packet_full_script_and_finale_preservation(self) -> None:
        ws = WorldState(charter=BudgetCharter.for_preset("crime", "bottle_series", format_type="limited_series"))
        cards: list[BeatCard] = []
        seqs: list[dict[str, Any]] = []
        scene_blocks: list[str] = []
        for ep in range(1, 7):
            seqs.append({"episode_num": ep, "sequence_num": ep, "title": f"Ep_{ep}", "cliffhanger_hook": f"Hook_{ep}"})
            for chap in range(1, 6):
                sid = f"E{ep:02d}_C{chap:02d}"
                cards.append(
                    BeatCard(
                        scene_id=sid,
                        sequence_num=ep,
                        episode_num=ep,
                        chapter_num=chap,
                        slugline="INT. PRECINCT OFFICE - NIGHT",
                        entering_value="A",
                        exiting_value="B",
                        epistemic_reversal=("Long reversal context detail. " * 25) + f"MarkerRev_{ep}_{chap}",
                        hero_prop_focus=f"prop_{ep}_{chap}",
                    )
                )
                body = f"EPISODE_{ep}_CHAPTER_{chap}_MARKER " + ("Dialogue and staging detail line. " * 32)
                scene_blocks.append(f"INT. PRECINCT OFFICE - NIGHT\n\n{body}\n\nMIRIAM\nProof {sid}.\n")

        doc = parse_fountain("\n\n".join(scene_blocks))

        # 1) Full-season budget (120000 chars) includes COMPLETE SEASON SCRIPT without truncation
        full_pkt = build_limited_series_coverage_packet(
            doc, ws, beat_cards=cards, sequences=seqs, max_chars=120000
        )
        self.assertIn("COMPLETE SEASON SCRIPT:", full_pkt)
        for ep in range(1, 7):
            for chap in range(1, 6):
                self.assertIn(f"EPISODE_{ep}_CHAPTER_{chap}_MARKER", full_pkt)

        # 2) Tight 24000 budget compresses header & preserves Ep 1 opening, midpoint, and Ep 6 finale tail
        tight_pkt = build_limited_series_coverage_packet(
            doc, ws, beat_cards=cards, sequences=seqs, max_chars=24000
        )
        self.assertLessEqual(len(tight_pkt), 24000)
        self.assertIn("EPISODE_1_CHAPTER_1_MARKER", tight_pkt)
        self.assertIn("EPISODE_3_CHAPTER_5_MARKER", tight_pkt)
        self.assertIn("EPISODE_6_CHAPTER_5_MARKER", tight_pkt)

    def test_forensic_proof_ledger_flows_from_spine_to_beats_and_frozen_bible_prefix(self) -> None:
        spine_data = {
            "catalyst": "Polaroid lands on blotter.",
            "midpoint": "Receipt log contradicts radio tone.",
            "all_is_lost": "Evidence hold freezes original.",
            "climax": "Simultaneous ledger audit exposes carrier gap.",
            "planned_flashbacks": 0,
            "subplots": ["Diner wage cut", "Clerk pension leverage"],
            "forensic_timeline": [
                {
                    "time_mark": "21:06",
                    "event": "Evidence box signed out",
                    "artifact_or_witness": "Accession ledger",
                    "verified_delta_min": 0,
                },
                {
                    "time_mark": "21:14",
                    "event": "Watch-glare Polaroid exposed",
                    "artifact_or_witness": "Lab plate",
                    "verified_delta_min": 8,
                },
            ],
            "decisive_proof_chain": "8-minute transfer gap (21:06 to 21:14) leaves only Declan unaccounted because Rafael and Gavin logged dual signatures on the pass.",
            "human_stakes": "Exposure threatens the diner night-shift overtime fund and county clerk pensions.",
        }
        ledger = format_spine_proof_ledger(spine_data)
        self.assertIn("[21:06] Evidence box signed out (via Accession ledger) [+0 min]", ledger)
        self.assertIn("[21:14] Watch-glare Polaroid exposed (via Lab plate) [+8 min]", ledger)
        self.assertIn("DECISIVE PROOF: 8-minute transfer gap", ledger)
        self.assertIn("COLLATERAL HUMAN STAKES: Exposure threatens the diner night-shift", ledger)
        self.assertEqual(validate_prefix_stability(ledger), [])

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "proof_proj"
            ProjectStore.init_project(
                proj, slug="proof", genre="crime", budget_tier="bottle_series", format_type="limited_series"
            )
            (proj / "plan" / "04_plot_spine_and_subplots.json").write_text(
                json.dumps(spine_data), encoding="utf-8"
            )
            stub = _make_override_mock(
                {
                    "architect_06_beats": {
                        "beat_cards": [
                            {
                                "scene_id": f"E01_C{i:02d}",
                                "sequence_num": 1,
                                "episode_num": 1,
                                "chapter_num": i,
                                "slugline": "INT. PRECINCT OFFICE - NIGHT",
                                "entering_value": "Control",
                                "exiting_value": "Doubt",
                                "participating_chars": ["MIRIAM", "DECLAN"],
                                "epistemic_reversal": "Contradiction removes Declan's witness cover.",
                            }
                            for i in range(1, 6)
                        ],
                        "obligations": [],
                    }
                }
            )
            router = ModelRouter(provider=stub)
            arch = ShowrunnerArchitect(router, proj, catalog_path=CATALOG_PATH)
            ch = BudgetCharter.for_preset("crime", "bottle_series", format_type="limited_series").to_dict()
            (proj / "plan" / "01_charter.json").write_text(json.dumps(ch), encoding="utf-8")
            world = {"immutable_facts": [], "locations": [{"loc_id": "LOC-01", "canonical_name": "Precinct Office"}]}
            dossiers = {
                "characters": [
                    {"char_id": "MIRIAM", "name": "Miriam Graves", "presence": "on_camera"},
                    {"char_id": "DECLAN", "name": "Declan Fletcher", "presence": "on_camera"},
                ]
            }
            cards = arch.generate_beat_cards(
                ch, world, dossiers, {"sequences": [{"sequence_num": 1, "episode_num": 1, "title": "Ep 1", "act_num": 1}]}
            )
            beat_call = [c for c in stub.calls if c["purpose"] == "architect_06_beats"][0]
            self.assertIn("IMMUTABLE FORENSIC TIMELINE & PROOF CHAIN", beat_call["dynamic_suffix"])
            self.assertIn("DECISIVE PROOF: 8-minute transfer gap", beat_call["dynamic_suffix"])

            ws = WorldState.load(proj)
            ws.entities.characters["MIRIAM"] = CharacterRecord("MIRIAM", "Miriam Graves", presence="on_camera")
            ws.entities.characters["DECLAN"] = CharacterRecord("DECLAN", "Declan Fletcher", presence="on_camera")
            ws.personas["MIRIAM"] = PersonaDossier(
                char_id="MIRIAM", hidden_wound="w", conscious_objective="c", moral_ambivalence="m", hard_prohibitions=["p"]
            )
            writer = ScreenplayWriterAgent(router)
            bible_prefix = writer.build_frozen_bible_prefix(ws, plan_dir=proj / "plan")
            self.assertIn("IMMUTABLE FORENSIC TIMELINE & PROOF CHAIN", bible_prefix)
            self.assertIn("DECISIVE PROOF: 8-minute transfer gap", bible_prefix)
            self.assertEqual(validate_prefix_stability(bible_prefix), [])

            # Hard epistemic isolation: actor context must NEVER leak decisive_proof_chain
            actor_prefix, actor_suffix = build_actor_context("DECLAN", cards[0], ws, [])
            self.assertNotIn("DECISIVE PROOF", actor_prefix)
            self.assertNotIn("DECISIVE PROOF", actor_suffix)

    def test_multi_slugline_chapter_stays_in_assigned_episode_no_stray_ep07(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "multi_slug"
            ProjectStore.init_project(
                proj, slug="multislug", genre="crime", budget_tier="bottle_series", format_type="limited_series"
            )
            ws = WorldState.load(proj)
            ws.entities.locations["LOC-01"] = LocationRecord("LOC-01", "Captain's Office", nss_set_id="police_captain_office")
            ws.entities.locations["LOC-02"] = LocationRecord("LOC-02", "Records Room", nss_set_id="records_room")
            ws.entities.characters["MIRIAM"] = CharacterRecord("MIRIAM", "Miriam Graves", presence="on_camera")

            cards: list[BeatCard] = []
            seqs: list[dict[str, Any]] = []
            scenes_dir = proj / "script" / "scenes"
            scenes_dir.mkdir(parents=True, exist_ok=True)
            filler = "Miriam checks the log entry carefully. " * 24

            for ep in range(1, 7):
                seqs.append({"episode_num": ep, "sequence_num": ep, "title": f"Ep_{ep}", "cliffhanger_hook": f"Hook_{ep}"})
                for chap in range(1, 6):
                    sid = f"E{ep:02d}_C{chap:02d}"
                    cards.append(
                        BeatCard(
                            scene_id=sid,
                            sequence_num=ep,
                            episode_num=ep,
                            chapter_num=chap,
                            slugline="INT. Captain's Office - NIGHT",
                            entering_value="A",
                            exiting_value="B",
                            epistemic_reversal=f"Rev_{ep}_{chap}",
                        )
                    )
                    if sid == "E05_C01":
                        txt = (
                            f"INT. Captain's Office - DAY\n\n{filler}\n\nMIRIAM\nLog {sid}.\n\n"
                            f"INT. Captain's Office - CONTINUOUS\n\nDeclan shuts the folder.\n\nMIRIAM\nSame room.\n"
                        )
                    elif sid == "E06_C05":
                        txt = (
                            f"INT. Records Room - NIGHT\n\n{filler}\n\nMIRIAM\nClosing stamp.\n\n"
                            f"INT. Captain's Office - NIGHT\n\nBrief coda in the office.\n\nMIRIAM\nSealed.\n"
                        )
                    else:
                        txt = f"INT. Captain's Office - NIGHT\n\n{filler}\n\nMIRIAM\nLine {sid}.\n"
                    (scenes_dir / f"{sid}.fountain").write_text(txt, encoding="utf-8")

            full_path = ScreenplayWriterAgent.assemble_full_script(proj)
            doc = parse_fountain(full_path.read_text(encoding="utf-8"), source_path=str(full_path))
            self.assertEqual(len(doc.scenes), 32)

            mapped = map_scenes_to_episodes(doc, beat_cards=cards, chapters_per_episode=5)
            self.assertEqual(len(mapped), 32)
            self.assertEqual(sorted({ep for ep, _, _, _ in mapped}), [1, 2, 3, 4, 5, 6])

            grouped = _group_scenes_by_episode(doc, cards, ws.charter)
            self.assertEqual(sorted(grouped.keys()), [1, 2, 3, 4, 5, 6])
            self.assertEqual(len(grouped[5]), 6)
            self.assertEqual(len(grouped[6]), 6)

            phys = lint_screenplay_physics(doc, charter=ws.charter, beat_cards=cards)
            self.assertEqual([e["episode_num"] for e in phys.episode_stats], [1, 2, 3, 4, 5, 6])
            self.assertTrue(all(e["chapter_count"] == 5 for e in phys.episode_stats))
            self.assertFalse(any("Episode 7" in str(i.get("message")) for i in phys.issues))

            manifest = build_season_manifest(doc, ws, beat_cards=cards, sequences=seqs, catalog_path=CATALOG_PATH)
            self.assertEqual([e["episode_num"] for e in manifest["episodes"]], [1, 2, 3, 4, 5, 6])

            pkt = build_limited_series_coverage_packet(doc, ws, beat_cards=cards, sequences=seqs)
            self.assertNotIn("Episode 7", pkt)

    def test_beat_card_shorthand_chars_canonicalized_for_line_producer(self) -> None:
        from scripts.feature_writer.verify.line_producer import analyze_producibility

        ws = WorldState()
        ws.charter = BudgetCharter.for_preset("crime", "bottle_series")
        ws.entities.characters = {
            "CHR-01": CharacterRecord("CHR-01", "MIRIAM GRAVES", presence="on_camera", aliases=["MIRIAM"]),
            "CHR-02": CharacterRecord("CHR-02", "DECLAN FLETCHER", presence="on_camera", aliases=["DECLAN"]),
            "CHR-03": CharacterRecord("CHR-03", "RAFAEL PRESCOTT", presence="on_camera", aliases=["RAFAEL"]),
            "CHR-04": CharacterRecord("CHR-04", "GAVIN CALLAHAN", presence="on_camera", aliases=["GAVIN"]),
            "CHR-05": CharacterRecord("CHR-05", "DISPATCH", presence="voice_only"),
            "CHR-06": CharacterRecord("CHR-06", "DR. INES BARROW", presence="voice_only"),
            "CHR-07": CharacterRecord("CHR-07", "RAY TORRANCE", presence="voice_only"),
        }
        ws.entities.locations = {
            "diner": LocationRecord("diner", "Diner — Hesper County Line Diner", nss_set_id="diner"),
            "records_room": LocationRecord(
                "records_room", "Records Room — Hesper County PD Archive", nss_set_id="records_room"
            ),
        }

        cards: list[BeatCard] = []
        for ep in range(1, 7):
            for chap in range(1, 6):
                sid = f"E{ep:02d}_C{chap:02d}"
                if ep == 1:
                    chars = ["C1", "C2", "C3", "C4", "C5", "C6", "C7"]
                    objs = {"C1": "Inspect log", "C7": "Call 911", "CHR-01": "Exact key wins"}
                else:
                    chars = ["CHR-01", "CHR-02", "CHR-03", "CHR-04", "CHR-05"]
                    objs = {"CHR-01": "Press inquiry", "CHR-05": "Timestamp traffic"}
                cards.append(
                    BeatCard(
                        scene_id=sid,
                        sequence_num=ep,
                        episode_num=ep,
                        chapter_num=chap,
                        slugline="INT. DINER - NIGHT" if chap % 2 else "INT. RECORDS ROOM - NIGHT",
                        entering_value="A",
                        exiting_value="B",
                        participating_chars=chars,
                        private_objectives=objs,
                        target_eighths=16,
                        epistemic_reversal=f"Rev_{ep}_{chap}",
                    )
                )

        canon_cards = [canonicalize_beat_card_characters(c, ws.entities) for c in cards]
        self.assertEqual(
            canon_cards[0].participating_chars,
            ["CHR-01", "CHR-02", "CHR-03", "CHR-04", "CHR-05", "CHR-06", "CHR-07"],
        )
        self.assertEqual(canon_cards[0].private_objectives["CHR-01"], "Exact key wins")
        self.assertEqual(canon_cards[0].private_objectives["CHR-07"], "Call 911")

        synth_doc = _beat_cards_to_synthetic_doc(canon_cards, world_state=ws)
        lp = analyze_producibility(
            synth_doc,
            charter=ws.charter,
            standing_sets_catalog_path=CATALOG_PATH,
            world_state=ws,
        )
        self.assertTrue(lp.producible, f"Unexpected LP issues: {lp.issues}")
        self.assertEqual(lp.on_camera_cast_count, 4)
        self.assertEqual(lp.voice_only_cast_count, 3)
        for shorthand in ("C1", "C2", "C3", "C4", "C5", "C6", "C7"):
            self.assertNotIn(shorthand, lp.dood_summary)
            self.assertNotIn(shorthand, lp.on_camera_cast)


if __name__ == "__main__":
    unittest.main()
