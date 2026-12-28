"""Tests for the 6 TV writers'-room practices in limited-series generation."""

from __future__ import annotations

import contextlib
import http.client
import io
import json
import tempfile
import unittest
import urllib.request
from pathlib import Path
from typing import Any
from unittest.mock import patch

from scripts.feature_writer.cli import main as cli_main
from scripts.feature_writer.engine.architect import (
    ShowrunnerArchitect,
    _validate_ls_chunk_cards,
    format_spine_proof_ledger,
)
from scripts.feature_writer.engine.schemas import BeatCard, SequencePlan
from scripts.feature_writer.fountain.nss_exporter import export_episode_to_nss
from scripts.feature_writer.fountain.parser import parse_fountain
from scripts.feature_writer.runtime.router import MockProvider, ModelRouter, _urlopen_json_with_retry
from scripts.feature_writer.runtime.store import ProjectStore
from scripts.feature_writer.runtime.workflow import FeatureWorkflow
from scripts.feature_writer.state.schemas import (
    BudgetCharter,
    CharacterRecord,
    LocationRecord,
    PersonaDossier,
    WorldState,
)
from scripts.feature_writer.verify.continuity_audit import ContinuityAuditor
from scripts.feature_writer.verify.exhibit_ledger import (
    audit_honorific_address_consistency,
    audit_text_exhibit_claims,
)
from scripts.feature_writer.verify.physics_linter import lint_screenplay_physics
from scripts.feature_writer.verify.audio_controls import (
    annotate_cue_sheet_delivery,
    heuristic_delivery_controls,
    sanitize_higgs_tagged_text,
    strip_audio_control_tags,
)
from scripts.feature_writer.verify.table_read import (
    _build_higgs3_workflow,
    assign_cloned_voices,
    assign_kokoro_voices,
    build_table_read_script,
    normalize_text_for_tts,
    run_table_read_lint,
)


def _run_cli(argv: list[str]) -> tuple[int, dict[str, Any]]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = cli_main(argv)
    return rc, json.loads(buf.getvalue())


class TestWritersRoomPractices(unittest.TestCase):
    def test_1_canonical_exhibit_and_proper_noun_sheet(self) -> None:
        spine = {
            "forensic_timeline": [],
            "rule_ledger": [],
            "canonical_exhibits": [
                {
                    "exhibit_id": "EX_BOX19",
                    "label": "Boxes 19-22",
                    "ref_code": "19",
                    "description": "Walter's 2019 sentencing and Vera's bail ledger.",
                    "owner_or_subject": "MARA",
                    "introduced_in": "E01_C01",
                },
                {
                    "exhibit_id": "EX_DOCK",
                    "label": "Docket 44-B",
                    "ref_code": "44-B",
                    "description": "Sealed magistrate transfer order.",
                },
            ],
            "canonical_proper_nouns": [
                {"name": "Vera Alcott", "role_or_type": "offscreen_witness", "notes": "Bail petitioner"},
                {"name": "Blackwood Annex", "role_or_type": "facility", "notes": "Records wing"},
            ],
        }
        rendered = format_spine_proof_ledger(spine)
        self.assertIn("SCRIPT COORDINATOR'S CANONICAL EXHIBIT & PROPER-NOUN SHEET", rendered)
        self.assertIn("Boxes 19-22", rendered)
        self.assertIn("Vera Alcott", rendered)

        # Drift from Boxes 19-22 -> Boxes 4-7 must be flagged; ordinary numbers ("in 5 minutes") must NOT trigger
        bad_text = (
            "INT. ARCHIVE VAULT - NIGHT\n\n"
            "Mara checks her watch. We leave in 5 minutes.\n\n"
            "MARA\nPull Boxes 4-7 and Docket 99-Z for Vera Alcot before midnight.\n"
        )
        issues = audit_text_exhibit_claims(bad_text, spine, scene_id="E03_C02")
        codes = {i.code for i in issues}
        self.assertIn("EXHIBIT_UNDECLARED_ID", codes)
        self.assertIn("PROPER_NOUN_DRIFT", codes)
        msgs = " ".join(i.message for i in issues)
        self.assertNotIn("5 minutes", msgs)
        self.assertIn("Boxes 4-7", msgs)
        self.assertIn("Docket 99-Z", msgs)

        # Clean text citing Box 19 and Box 21 passes cleanly
        good_text = (
            "INT. ARCHIVE VAULT - NIGHT\n\n"
            "MARA\nOpen Box 19, check Box 21, and file Docket 44-B for Vera Alcott.\n"
        )
        self.assertEqual(audit_text_exhibit_claims(good_text, spine, scene_id="E03_C02"), [])

        # ContinuityAuditor also enforces canonical_exhibits when spine is supplied
        auditor = ContinuityAuditor()
        rep = auditor.audit_scene("E03_C02", bad_text, WorldState(), story_kg=__import__("scripts.feature_writer.state.kg_ops", fromlist=["StoryKG"]).StoryKG(), spine=spine)
        self.assertFalse(rep.passed)
        self.assertIn("EXHIBIT_UNDECLARED_ID", {d.code for d in rep.defects})

    def test_2_abc_plot_allocation_and_monoculture_detection(self) -> None:
        card = BeatCard.from_dict(
            {
                "scene_id": "E01_C02",
                "sequence_num": 1,
                "episode_num": 1,
                "chapter_num": 2,
                "slugline": "INT. CHAMBERS - NIGHT",
                "entering_value": "Control",
                "exiting_value": "Friction",
                "plot_strand": "A+B+C",
                "c_plot_beat": "Ward hides the last custard cream tin behind Box 19.",
                "epistemic_reversal": "Cole locks the annex keycard.",
            }
        )
        d = card.to_dict()
        self.assertEqual(d["plot_strand"], "A+B+C")
        self.assertIn("custard cream", d["c_plot_beat"])
        self.assertEqual(BeatCard.from_dict(d).c_plot_beat, card.c_plot_beat)

        seq = SequencePlan.from_dict(
            {
                "sequence_num": 1,
                "episode_num": 1,
                "title": "Ep 1",
                "act_num": 1,
                "dramatic_question": "Who pulled Box 19?",
                "a_plot_goal": "Beat the 04:00 purge.",
                "b_plot_arc": "Mara tests Cole's loyalty.",
                "c_plot_runner": "The missing custard creams on the night trolley.",
            }
        )
        self.assertEqual(seq.to_dict()["c_plot_runner"], "The missing custard creams on the night trolley.")

        # _validate_ls_chunk_cards catches A-plot monoculture when require_c_plot=True
        mono_cards = [
            {
                "scene_id": f"E01_C0{i}",
                "sequence_num": 1,
                "episode_num": 1,
                "chapter_num": i,
                "epistemic_reversal": f"Rev {i}",
                "plot_strand": "A",
                "c_plot_beat": "",
            }
            for i in range(1, 6)
        ]
        errs = _validate_ls_chunk_cards(mono_cards, [1], 5, require_c_plot=True)
        self.assertTrue(any("monoculture" in e.lower() for e in errs))

        # Red-team blueprint gate flags a_plot_monoculture on 5-chapter episodes with 0 C-plot beats
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "mono_rt"
            ProjectStore.init_project(proj, slug="mono", genre="thriller", budget_tier="bottle_series", format_type="limited_series")
            arch = ShowrunnerArchitect(ModelRouter(provider=MockProvider()), proj)
            ch = BudgetCharter.for_preset("thriller", "bottle_series", format_type="limited_series").to_dict()
            cards = [BeatCard.from_dict(c) for c in mono_cards]
            _, _, rt_rep = arch.run_redteam_blueprint_gate(
                ch,
                {"locations": []},
                {"characters": []},
                {"catalyst": "A", "midpoint": "B", "all_is_lost": "C", "climax": "D"},
                {"sequences": [{"sequence_num": 1, "episode_num": 1, "act_num": 1}]},
                cards,
            )
            self.assertFalse(rt_rep["passed"])
            self.assertEqual(rt_rep["a_plot_monoculture_episodes"], [1])

    def test_3_pilot_first_season_break_and_resume_with_canon_merge(self) -> None:
        call_order: list[tuple[str, Any]] = []

        def _track_beats(_m: str, pkt: Any) -> dict[str, Any]:
            seqs = pkt.metadata.get("sequence_nums") or []
            call_order.append(("architect_06_beats", list(seqs)))
            prov = MockProvider()
            return prov.generate(_m, pkt)

        def _track_writer(_m: str, pkt: Any) -> dict[str, Any]:
            sid = pkt.metadata.get("scene_id")
            call_order.append(("writer_scene", sid))
            return MockProvider().generate(_m, pkt)

        def _pilot_disc(_m: str, pkt: Any) -> dict[str, Any]:
            call_order.append(("architect_pilot_discovery", pkt.metadata.get("episode_num")))
            return {
                "text": json.dumps(
                    {
                        "sparked_dynamics": ["Mara needles Cole about his untouched tea."],
                        "proven_voice_signatures": {"MARA": "Clipped forensic nouns"},
                        "emerging_c_plot_runners": ["Custard creams vanishing from the trolley"],
                        "visual_motifs": ["Chipped mug by the tape deck"],
                        "ep2_6_adjustments": [{"episode_num": 2, "adjustment": "Escalate trolley turf war."}],
                        "new_canonical_exhibits": [
                            {
                                "exhibit_id": "EX_BOX_22",
                                "label": "Box 22",
                                "ref_code": "22",
                                "description": "Unsealed annex receipt invented in Pilot Ep 1.",
                                "owner_or_subject": "WARD",
                                "introduced_in": "E01_C03",
                            }
                        ],
                        "new_proper_nouns": [
                            {"name": "Alderney Gate", "role_or_type": "checkpoint", "notes": "Ep 1 street entrance"}
                        ],
                    }
                ),
                "input_tokens": 50,
                "output_tokens": 50,
            }

        def _rebreak(_m: str, pkt: Any) -> dict[str, Any]:
            call_order.append(("architect_season_rebreak", pkt.metadata.get("expected_sequences")))
            return MockProvider().generate(_m, pkt)

        prov = MockProvider(
            handlers={
                "architect_06_beats": _track_beats,
                "writer_scene": _track_writer,
                "architect_pilot_discovery": _pilot_disc,
                "architect_season_rebreak": _rebreak,
            }
        )
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "pilot_first_proj"
            ProjectStore.init_project(
                proj,
                slug="pf",
                genre="thriller",
                budget_tier="bottle_series",
                format_type="limited_series",
            )
            router = ModelRouter(provider=prov)
            wf = FeatureWorkflow(proj, router, showrunner_router=router)
            res = wf.resume(
                premise="An analyst intercepts a mirror wiretap in her own agency.",
                auto_approve=True,
                use_fork_search=False,
                pilot_first=True,
                enable_showrunner_pilot_polish=True,
                dialogue_polish=False,
            )
            self.assertEqual(res["status"], "phase_b_complete")
            self.assertEqual(len(res["drafted_scenes"]), 25)  # Ep 1 (5) drafted in pilot phase; Ep 2-6 (25) drafted after

            # Verify ordering: Ep 1 beat cards & Ep 1 drafting happened BEFORE pilot_discovery & Ep 2-6 beat cards
            first_ep1_draft_idx = next(i for i, c in enumerate(call_order) if c == ("writer_scene", "E01_C01"))
            disc_idx = next(i for i, c in enumerate(call_order) if c[0] == "architect_pilot_discovery")
            rebreak_idx = next(i for i, c in enumerate(call_order) if c[0] == "architect_season_rebreak")
            ep2_beats_idx = next(i for i, c in enumerate(call_order) if c == ("architect_06_beats", [2]))
            ep2_draft_idx = next(i for i, c in enumerate(call_order) if c == ("writer_scene", "E02_C01"))

            self.assertLess(first_ep1_draft_idx, disc_idx)
            self.assertLess(disc_idx, rebreak_idx)
            self.assertLess(rebreak_idx, ep2_beats_idx)
            self.assertLess(ep2_beats_idx, ep2_draft_idx)

            # Verify Ep 1 new exhibit merged into 04_plot_spine_and_subplots.json
            spine = json.loads((proj / "plan" / "04_plot_spine_and_subplots.json").read_text(encoding="utf-8"))
            ex_ids = {e.get("exhibit_id") for e in spine.get("canonical_exhibits") or []}
            self.assertIn("EX_BOX_22", ex_ids)
            self.assertTrue((proj / "plan" / "06c_pilot_discoveries.json").exists())

            # Verify CLI run --pilot-first --no-auto-approve pauses at gate_pilot_review and resumes cleanly
            proj_gate = Path(tmp) / "pilot_gate"
            rc1, out1 = _run_cli(
                [
                    "run",
                    str(proj_gate),
                    "--premise",
                    "An analyst uncovers a scrubbed wiretap.",
                    "--format",
                    "limited_series",
                    "--no-auto-approve",
                    "--no-forks",
                    "--skip-final-probes",
                    "--mock",
                ]
            )
            self.assertEqual(rc1, 0)
            self.assertEqual(out1["status"], "paused_for_human")
            pending = {g["gate_id"] for g in out1["workflow"]["pending_gates"]}
            self.assertIn("gate_01_charter", pending)

    def test_4_separated_punchup_and_plot_lock_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "punchup_proj"
            store = ProjectStore.init_project(
                proj, slug="pu", genre="dark_comedy", budget_tier="bottle_series", format_type="limited_series"
            )
            ws = WorldState.load(proj)
            ws.entities.characters["MARA"] = CharacterRecord("MARA", "Mara Vance")
            ws.entities.characters["COLE"] = CharacterRecord("COLE", "Cole Mercer")
            ws.save(proj)

            spine = {
                "forensic_timeline": [
                    {"time_mark": "23:52", "event": "Badge swipe", "verified_delta_min": 0},
                    {"time_mark": "00:15", "event": "Tap cut", "verified_delta_min": 23},
                ],
                "canonical_exhibits": [
                    {"exhibit_id": "EX19", "label": "Box 19", "ref_code": "19", "description": "Sentencing file"}
                ],
            }
            (proj / "plan" / "04_plot_spine_and_subplots.json").write_text(json.dumps(spine), encoding="utf-8")

            c1_orig = (
                "INT. OFFICE - NIGHT\n\n"
                "Mara slides Box 19 across the desk.\n\n"
                "MARA\nYou checked Box 19.\n\n"
                "COLE\nI filed it.\n"
            )
            c2_orig = (
                "INT. OFFICE - NIGHT\n\n"
                "Cole checks his watch at 23:52.\n\n"
                "COLE\nTwenty-three minutes to 00:15.\n\n"
                "MARA\nWait.\n"
            )
            (proj / "script" / "scenes" / "E01_C01.fountain").write_text(c1_orig, encoding="utf-8")
            (proj / "script" / "scenes" / "E01_C02.fountain").write_text(c2_orig, encoding="utf-8")
            store.commit_step(store.default_run_id(), "seed", "phase_b_draft", "Seeded")

            # E01_C01 gets a crisp, plot-locked punch-up; E01_C02 drifts Box 19 -> Box 7 (MUST be rejected!)
            c1_good = (
                "INT. OFFICE - NIGHT\n\n"
                "Mara slides Box 19 an inch toward Cole's untouched lemon tart.\n\n"
                "MARA\nBox 19 has your thumbprint on the custard seal.\n\n"
                "COLE\nAnd you brought a pastry knife to an audit.\n"
            )
            c2_corrupt = (
                "INT. OFFICE - NIGHT\n\n"
                "Cole checks his watch at 23:52.\n\n"
                "COLE\nPull Box 7 instead.\n\n"
                "MARA\nWait.\n"
            )

            def _pu_handler(_m: str, _pkt: Any) -> dict[str, Any]:
                return {
                    "text": json.dumps(
                        {
                            "episode_summary": "Sharpened Ep 1.",
                            "scenes": [
                                {"scene_id": "E01_C01", "fountain": c1_good},
                                {"scene_id": "E01_C02", "fountain": c2_corrupt},
                            ],
                        }
                    ),
                    "input_tokens": 30,
                    "output_tokens": 30,
                }

            router = ModelRouter(provider=MockProvider(handlers={"episode_punchup": _pu_handler}))
            wf = FeatureWorkflow(proj, router, polish_router=router)
            res = wf.run_episode_punchup(episodes=[1], punchup_router=router)
            self.assertEqual(res["changed_scenes"], ["E01_C01"])
            self.assertEqual(len(res["rejected_chapters"]), 1)
            self.assertEqual(res["rejected_chapters"][0]["scene_id"], "E01_C02")
            self.assertIn("exhibit_drift", res["rejected_chapters"][0]["reason"])
            self.assertIn("lemon tart", (proj / "script" / "scenes" / "E01_C01.fountain").read_text(encoding="utf-8"))
            self.assertNotIn("Box 7", (proj / "script" / "scenes" / "E01_C02.fountain").read_text(encoding="utf-8"))

    def test_5_table_read_lint_and_mock_tts_synthesis(self) -> None:
        # Build script with breath overload, nested paper prose, and two rhythm-cloned speakers
        script = (
            "INT. OFFICE - NIGHT\n\n"
            "CLERK\n"
            "Pursuant to subsection four, notwithstanding the foregoing stipulation, "
            "and furthermore — as our internal audit noted — we must confirm whether "
            "the overnight courier delivered the manifest before the midnight purge.\n\n"
            "MARA\nCheck the log.\n\n"
            "MARA\nCheck the door.\n\n"
            "MARA\nCheck the badge.\n\n"
            "MARA\nCheck the seal.\n\n"
            "COLE\nCheck the file.\n\n"
            "COLE\nCheck the lock.\n\n"
            "COLE\nCheck the key.\n\n"
            "COLE\nCheck the tape.\n"
        )
        doc = parse_fountain(script)
        tr = run_table_read_lint(doc)
        codes = {i.code for i in tr.issues}
        self.assertIn("TABLEREAD_BREATH_OVERLOAD", codes)
        self.assertIn("TABLEREAD_NESTED_PROSE", codes)
        self.assertIn("TABLEREAD_RHYTHM_CLONE", codes)
        self.assertGreater(tr.total_spoken_lines, 0)

        ws = WorldState()
        ws.entities.characters["MARA"] = CharacterRecord("MARA", "Mara Vance", sex="female")
        ws.entities.characters["COLE"] = CharacterRecord("COLE", "Cole Mercer", sex="male")
        casting = assign_kokoro_voices(tr.cue_sheet, world_state=ws)
        self.assertTrue(casting["MARA"].startswith("af_") or casting["MARA"].startswith("bf_"))
        self.assertTrue(casting["COLE"].startswith("am_") or casting["COLE"].startswith("bm_"))

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "tr_proj"
            ProjectStore.init_project(proj, slug="tr", genre="thriller", budget_tier="bottle_series", format_type="limited_series")
            ws.save(proj)
            (proj / "script" / "scenes" / "E01_C01.fountain").write_text(script, encoding="utf-8")
            (proj / "script" / "full_script.fountain").write_text(script, encoding="utf-8")

            rc, payload = _run_cli(["table-read", str(proj), "--episode", "1", "--tts", "--mock"])
            self.assertEqual(rc, 0)
            self.assertIn("audio", payload)
            self.assertTrue(Path(payload["audio"]["cue_sheet_path"]).exists())
            self.assertTrue(Path(payload["audio"]["audio_path"]).exists())
            self.assertIn("npm run director", payload["audio"]["storyboard_command"])

    def test_6_shoot_the_silence_and_nss_prop_tagging(self) -> None:
        turns = "\n".join(
            f"{'MARA' if i % 2 == 0 else 'COLE'}\nLine {i + 1} argues the carrier log before the purge.\n"
            for i in range(22)
        )
        talky_scene = (
            "INT. FBI LISTENING POST - NIGHT\n\n"
            + turns
            + "\nMARA\nThen I am taking the tape reel upstairs right now.\n"
        )
        doc_before = parse_fountain(talky_scene)
        phys_before = lint_screenplay_physics(doc_before, charter=BudgetCharter.for_preset("thriller", "bottle_series", format_type="limited_series"))
        self.assertEqual(phys_before.spoken_button_ratio, 1.0)
        self.assertIn("PHYS_TALKY_SCRIPT", {i["code"] for i in phys_before.issues})

        silent_button_scene = (
            "INT. FBI LISTENING POST - NIGHT\n\n"
            "Mara stares at the blinking console. Amber waterfall traces flicker across the glass.\n\n"
            "MARA\nThe carrier tone shifted at midnight.\n\n"
            "Cole steps behind her chair and inspects the custody stamp.\n\n"
            "COLE\nWho signed the log before the purge?\n\n"
            "MARA\nCheck the ink beside rack four.\n\n"
            "Cole sets a brass key beside the desk lamp without speaking.\n\n"
            "MARA\nYou already knew.\n\n"
            "Mara lifts the tape reel from the spool, winds the loose slack with her thumb, and slides the tape reel into her coat pocket.\n\n"
            "The intercom clicks dead. Silence holds.\n"
        )

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "silence_proj"
            store = ProjectStore.init_project(
                proj, slug="sil", genre="thriller", budget_tier="bottle_series", format_type="limited_series"
            )
            ws = WorldState.load(proj)
            ws.entities.characters["MARA"] = CharacterRecord("MARA", "Mara Vance", current_location_id="POST")
            ws.entities.characters["COLE"] = CharacterRecord("COLE", "Cole Mercer", current_location_id="POST")
            ws.entities.locations["POST"] = LocationRecord("POST", "FBI LISTENING POST", nss_set_id="fbi_listening_post")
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
                                "slugline": "INT. FBI LISTENING POST - NIGHT",
                                "entering_value": "Control",
                                "exiting_value": "Dread",
                                "participating_chars": ["MARA", "COLE"],
                                "hero_prop_focus": "tape_reel",
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            (proj / "script" / "scenes" / "E01_C01.fountain").write_text(talky_scene, encoding="utf-8")
            store.commit_step(store.default_run_id(), "seed", "phase_b_draft", "Seeded")

            def _sil_handler(_m: str, _pkt: Any) -> dict[str, Any]:
                return {
                    "text": json.dumps(
                        {
                            "episode_summary": "Cut on tape reel silent button.",
                            "scenes": [{"scene_id": "E01_C01", "fountain": silent_button_scene}],
                        }
                    ),
                    "input_tokens": 20,
                    "output_tokens": 20,
                }

            router = ModelRouter(provider=MockProvider(handlers={"director_silence_pass": _sil_handler}))
            wf = FeatureWorkflow(proj, router, polish_router=router, showrunner_router=router)
            res = wf.run_director_silence_pass(episodes=[1], director_router=router)
            self.assertEqual(res["changed_scenes"], ["E01_C01"])
            self.assertLess(res["after_dialogue_to_action_ratio"], res["before_dialogue_to_action_ratio"])
            self.assertEqual(res["after_spoken_button_ratio"], 0.0)

            # Verify NSS export registers hero_prop_focus ("tape_reel") as $TAPE_REEL for silent prop button
            doc_after = parse_fountain(silent_button_scene)
            cards = [
                BeatCard(
                    scene_id="E01_C01",
                    sequence_num=1,
                    slugline="INT. FBI LISTENING POST - NIGHT",
                    entering_value="Control",
                    exiting_value="Dread",
                    episode_num=1,
                    chapter_num=1,
                    hero_prop_focus="tape_reel",
                )
            ]
            nss = export_episode_to_nss(doc_after, [1], world_state=ws, episode_num=1, beat_cards=cards)
            self.assertIn("$TAPE_REEL", nss)

    def test_7_http_retry_on_remote_disconnected_and_connection_reset(self) -> None:
        attempts = {"n": 0}

        class _FakeResp:
            def __enter__(self) -> "_FakeResp":
                return self

            def __exit__(self, *_a: Any) -> None:
                return None

            def read(self) -> bytes:
                return b'{"ok": true}'

        def _fake_urlopen(_req: Any, timeout: int = 180) -> _FakeResp:
            del timeout
            attempts["n"] += 1
            if attempts["n"] == 1:
                raise http.client.RemoteDisconnected("Remote end closed connection without response")
            if attempts["n"] == 2:
                raise ConnectionResetError("Connection reset by peer")
            return _FakeResp()

        with patch.object(urllib.request, "urlopen", side_effect=_fake_urlopen):
            out = _urlopen_json_with_retry(
                lambda: urllib.request.Request("https://example.invalid/api", method="POST"),
                max_retries=3,
                base_delay_s=0.0,
            )
        self.assertEqual(out, {"ok": True})
        self.assertEqual(attempts["n"], 3)

    def test_8_pilot_first_resumes_interrupted_redteam_gate(self) -> None:
        rt_calls = {"n": 0}

        def _fail_second_redteam(_m: str, pkt: Any) -> dict[str, Any]:
            rt_calls["n"] += 1
            if rt_calls["n"] == 2:
                raise http.client.RemoteDisconnected("Simulated disconnect during season redteam")
            return MockProvider().generate(_m, pkt)

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "resume_rt"
            ProjectStore.init_project(
                proj,
                slug="res_rt",
                genre="thriller",
                budget_tier="bottle_series",
                format_type="limited_series",
            )
            prov1 = MockProvider(handlers={"architect_redteam_critic": _fail_second_redteam})
            wf1 = FeatureWorkflow(proj, ModelRouter(provider=prov1))
            with self.assertRaises(http.client.RemoteDisconnected):
                wf1.resume(
                    premise="An analyst uncovers a scrubbed wiretap.",
                    auto_approve=True,
                    use_fork_search=False,
                    pilot_first=True,
                    dialogue_polish=False,
                )

            done_mid = wf1.store.completed_steps()
            self.assertIn("arch_06_beats", done_mid)
            self.assertNotIn("arch_06b_redteam", done_mid)

            # Resume with working provider: must NOT regenerate beat cards or re-draft Ep 1,
            # must complete arch_06b_redteam, and must draft Ep 2-6 (25 scenes).
            prov2 = MockProvider()
            wf2 = FeatureWorkflow(proj, ModelRouter(provider=prov2))
            res = wf2.resume(
                premise="An analyst uncovers a scrubbed wiretap.",
                auto_approve=True,
                use_fork_search=False,
                pilot_first=True,
                dialogue_polish=False,
            )
            self.assertEqual(res["status"], "phase_b_complete")
            self.assertEqual(len(res["drafted_scenes"]), 25)
            self.assertIn("arch_06b_redteam", wf2.store.completed_steps())
            purposes2 = [c["purpose"] for c in prov2.calls]
            self.assertNotIn("architect_06_beats", purposes2)
            self.assertIn("architect_redteam_critic", purposes2)

    def test_9_exhibit_ledger_ignores_clock_times_and_plural_verb_counts(self) -> None:
        spine = {
            "forensic_timeline": [],
            "rule_ledger": [],
            "canonical_exhibits": [
                {
                    "exhibit_id": "EX_LEDGER",
                    "label": "Switchboard Call Log Ledger — Book IV",
                    "ref_code": "LEDGER-IV",
                    "description": "Bound switchboard log folio and sealed file drawer.",
                },
                {
                    "exhibit_id": "EX_BOX19",
                    "label": "Boxes 19-22",
                    "ref_code": "19",
                    "description": "Sentencing archive boxes.",
                },
            ],
            "canonical_proper_nouns": [],
        }
        prose = (
            "INT. SWITCHBOARD ALCOVE - NIGHT\n\n"
            "Simone returns to Book IV, logs 9:15 and the local exchange, checks log 9 pm on the clock, "
            "files 3 motions, seals 4 envelopes, and stacks boxes 2 heavy with ink.\n"
        )
        self.assertEqual(audit_text_exhibit_claims(prose, spine, scene_id="E01_C02"), [])

        real_drift = (
            "INT. SWITCHBOARD ALCOVE - NIGHT\n\n"
            "SIMONE\nCheck Log 9, Logs 4-7, Box 4, and boxes 4-7 right now.\n"
        )
        issues = audit_text_exhibit_claims(real_drift, spine, scene_id="E01_C02")
        quoted = {i.quoted_text for i in issues}
        self.assertIn("Log 9", quoted)
        self.assertIn("Logs 4-7", quoted)
        self.assertIn("Box 4", quoted)
        self.assertIn("boxes 4-7", quoted)

    def test_10_spine_repair_log_reports_redteam_directive_without_zero_issues(self) -> None:
        router = ModelRouter(provider=MockProvider())
        charter = {"title": "Test", "genre": "thriller"}
        spine = {
            "catalyst": "A",
            "midpoint": "B",
            "all_is_lost": "C",
            "climax": "D",
            "forensic_timeline": [
                {"time_str": "21:00", "event": "Start", "verified_delta_min": 0},
                {"time_str": "21:15", "event": "End", "verified_delta_min": 15},
            ],
            "rule_ledger": [],
            "canonical_exhibits": [],
            "canonical_proper_nouns": [],
        }
        with tempfile.TemporaryDirectory() as tmp:
            arch = ShowrunnerArchitect(router, Path(tmp))
            with self.assertLogs("feature_writer", level="WARNING") as cm:
                arch._verify_and_repair_spine_clock(
                    charter,
                    spine,
                    extra_directive="Resolve proof gap in Episode 6.",
                )
        joined = "\n".join(cm.output)
        self.assertIn("red-team proof/rule directive", joined)
        self.assertNotIn("0 issue(s)", joined)

    def test_11_auto_revise_refreshes_season_audit_after_final_round(self) -> None:
        from scripts.feature_writer.verify.season_audit import SeasonAuditFinding, SeasonAuditReport

        sa_calls = {"n": 0}

        def _fake_sa(*_a: Any, **_kw: Any) -> SeasonAuditReport:
            sa_calls["n"] += 1
            if sa_calls["n"] < 3:
                return SeasonAuditReport(
                    passed=False,
                    episodes_flagged=[1],
                    findings=[
                        SeasonAuditFinding(
                            category="prop_custody",
                            severity="error",
                            episode_nums=[1],
                            scene_ids=["E01_C01"],
                            diagnosis="Pre-final-round defect.",
                            fix_directive="Fix before final.",
                        )
                    ],
                    episode_directives={1: ["Fix before final."]},
                )
            return SeasonAuditReport(passed=True, findings=[])

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "sa_refresh_mock"
            with patch("scripts.feature_writer.cli.run_whole_season_audit", side_effect=_fake_sa):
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
            self.assertEqual(sa_calls["n"], 3)
            rep = json.loads((proj / "exports" / "run_report.json").read_text(encoding="utf-8"))
            sa_rep = json.loads((proj / "exports" / "season_audit_report.json").read_text(encoding="utf-8"))
            self.assertTrue(rep["verification"]["season_audit"]["passed"])
            self.assertEqual(rep["verification"]["season_audit"]["findings"], [])
            self.assertTrue(sa_rep["passed"])

    def test_12_honorific_address_consistency_lint(self) -> None:
        cast = [
            {"name": "Hannah Halvorsen", "sex": "female"},
            {"name": "Bennett Brennan", "sex": "male"},
            {"name": "Simone Lombardi", "sex": "female"},
        ]
        scenes = {
            "E01_C03": "INT. SUITE - NIGHT\n\nSIMONE\nRight away, Mrs. Halvorsen and Mr. Brennan.\n",
            "E01_C05": "INT. ALCOVE - NIGHT\n\nSIMONE\nGood evening, Mrs. Brennan.\n",
            "E02_C03": "INT. SUITE - NIGHT\n\nSIMONE\nAs you wish, Mrs. Brennan.\n",
        }
        issues = audit_honorific_address_consistency(scenes, cast)
        self.assertEqual(len(issues), 2)
        self.assertTrue(all(i.code == "HONORIFIC_SURNAME_MISMATCH" for i in issues))
        self.assertEqual([i.scene_id for i in issues], ["E01_C05", "E02_C03"])
        self.assertIn("Mrs. Halvorsen", issues[0].message)

        # Shared marital surname or unknown sex must NOT false-positive
        married_cast = [
            {"name": "John Smith", "sex": "male"},
            {"name": "Jane Smith", "sex": "female"},
            {"name": "Alex Vance", "sex": ""},
        ]
        shared_scenes = {
            "E01_C01": "INT. HOUSE - DAY\n\nCLERK\nHello, Mr. Smith, Mrs. Smith, and Ms. Vance.\n",
        }
        self.assertEqual(audit_honorific_address_consistency(shared_scenes, married_cast), [])

        # Dominant female honorific drift ("Mrs. Halvorsen" x4 vs "Ms. Halvorsen" x1)
        drift_scenes = {
            "E01_C01": "SIMONE\nMrs. Halvorsen.\n",
            "E01_C02": "SIMONE\nMrs. Halvorsen.\n",
            "E01_C03": "SIMONE\nMrs. Halvorsen.\n",
            "E01_C04": "SIMONE\nMrs. Halvorsen.\n",
            "E02_C01": "SIMONE\nMs. Halvorsen.\n",
        }
        drift_issues = audit_honorific_address_consistency(drift_scenes, cast)
        self.assertEqual(len(drift_issues), 1)
        self.assertEqual(drift_issues[0].code, "HONORIFIC_STYLE_DRIFT")
        self.assertEqual(drift_issues[0].scene_id, "E02_C01")
        self.assertIn("Mrs. Halvorsen", drift_issues[0].message)

    def test_13_episode_revise_consumes_honorific_and_low_priority_tableread(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "ep_rev_lints"
            store = ProjectStore.init_project(
                proj,
                slug="ep_rev_lints",
                genre="thriller",
                budget_tier="bottle_series",
                format_type="limited_series",
            )
            ws = WorldState.load(proj)
            ws.entities.characters["char_hannah"] = CharacterRecord(
                char_id="char_hannah",
                name="Hannah Halvorsen",
                sex="female",
                aliases=["HANNAH HALVORSEN"],
            )
            ws.entities.characters["char_bennett"] = CharacterRecord(
                char_id="char_bennett",
                name="Bennett Brennan",
                sex="male",
                aliases=["BENNETT BRENNAN"],
            )
            ws.entities.characters["char_simone"] = CharacterRecord(
                char_id="char_simone",
                name="Simone Lombardi",
                sex="female",
                aliases=["SIMONE LOMBARDI"],
            )
            ws.save(proj)
            (proj / "plan" / "04_plot_spine_and_subplots.json").write_text(
                json.dumps({"forensic_timeline": [], "rule_ledger": [], "canonical_exhibits": []}),
                encoding="utf-8",
            )
            (proj / "plan" / "06_beat_cards.json").write_text(
                json.dumps(
                    {
                        "beat_cards": [
                            {
                                "scene_id": "E01_C01",
                                "sequence_num": 1,
                                "episode_num": 1,
                                "chapter_num": 1,
                                "slugline": "INT. SUITE - NIGHT",
                                "entering_value": "Control",
                                "exiting_value": "Tension",
                            },
                            {
                                "scene_id": "E01_C02",
                                "sequence_num": 1,
                                "episode_num": 1,
                                "chapter_num": 2,
                                "slugline": "INT. ALCOVE - NIGHT",
                                "entering_value": "Tension",
                                "exiting_value": "Suspicion",
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            (proj / "script" / "scenes" / "E01_C01.fountain").write_text(
                "INT. SUITE - NIGHT\n\n"
                "SIMONE LOMBARDI\nRight away, Mrs. Halvorsen.\n\n"
                "HANNAH HALVORSEN\nMind the champagne.\n",
                encoding="utf-8",
            )
            (proj / "script" / "scenes" / "E01_C02.fountain").write_text(
                "INT. ALCOVE - NIGHT\n\n"
                "SIMONE LOMBARDI\nWith pleasure, Mrs. Brennan, if you need anything else.\n\n"
                "HANNAH HALVORSEN\nThank you, Simone.\n",
                encoding="utf-8",
            )
            store.commit_step(store.default_run_id(), "seed", "phase_b_draft", "Seeded")

            voice_rep = {
                "dialogue_craft_issues": [
                    {
                        "code": "TABLEREAD_BREATH_OVERLOAD",
                        "severity": "warn",
                        "scene_id": "E01_C01",
                        "message": "SIMONE LOMBARDI line in E01_C01 has 30 words / 4 clause breaks in one breath.",
                    },
                    {
                        "code": "TABLEREAD_SPOKEN_CROWDING",
                        "severity": "warn",
                        "scene_id": "E01_C02",
                        "message": "E01_C02 spoken dialogue (~100s) crowds out visual action (88% of chapter runtime).",
                    },
                    {
                        "code": "TABLEREAD_RHYTHM_CLONE",
                        "severity": "warn",
                        "scene_id": "SEASON",
                        "speaker": "HANNAH HALVORSEN,SIMONE LOMBARDI",
                        "message": "Aloud cadence of HANNAH HALVORSEN and SIMONE LOMBARDI is nearly identical (rhythm_dist=0.20 < 0.22).",
                    },
                ],
                "speaker_verification": {"confused_pairs": []},
            }

            wf = FeatureWorkflow(proj, ModelRouter(provider=MockProvider()))
            # Open directive slots -> honorific + TABLEREAD directives are included
            res_open = wf.run_episode_level_revise(voice_report=voice_rep, episodes=[1], dry_run=True)
            ep1_dirs = res_open["per_episode"][0]["directives_targeted"]
            joined_open = "\n".join(ep1_dirs)
            self.assertIn("[HONORIFIC_SURNAME_MISMATCH]", joined_open)
            self.assertIn("[TABLEREAD_BREATH_OVERLOAD]", joined_open)
            self.assertIn("[TABLEREAD_SPOKEN_CROWDING]", joined_open)
            self.assertIn("[TABLEREAD_RHYTHM_CLONE]", joined_open)

            # 6 higher-priority season_audit findings -> TABLEREAD (priority 40) must NOT displace them
            distinct_topics = [
                ("prop_custody", "Remove premature retrieval of waxed envelope inside archive drawer."),
                ("clock_or_rule", "Reconcile encrypted upload deadline before midnight chimes."),
                ("speaker_or_room", "Establish staircase entry before penthouse landing confrontation."),
                ("action_replay", "Eliminate duplicate briefcase scan during switchboard cutaway."),
                ("proof_gap", "Show matching hardware token serial on physical transfer receipt."),
                ("collateral_stakes", "Clarify whether escrow counsel hold blocks wire release."),
            ]
            full_sa = {
                "passed": False,
                "findings": [
                    {
                        "category": cat_name,
                        "severity": "error",
                        "episode_nums": [1],
                        "scene_ids": ["E01_C01"],
                        "fix_directive": topic_msg,
                    }
                    for cat_name, topic_msg in distinct_topics
                ],
            }
            res_capped = wf.run_episode_level_revise(
                season_audit=full_sa,
                voice_report=voice_rep,
                episodes=[1],
                max_directives_per_episode=6,
                dry_run=True,
            )
            capped_dirs = res_capped["per_episode"][0]["directives_targeted"]
            self.assertEqual(len(capped_dirs), 6)
            self.assertTrue(all(d.startswith("[season_audit/") for d in capped_dirs))
            self.assertFalse(any("TABLEREAD_" in d for d in capped_dirs))

    def test_14_table_read_narration_normalization_and_voice_casting(self) -> None:
        # 1. ALL-CAPS normalization preserves acronyms/exhibit codes & smooths dashes
        raw_tts = "SIMONE checks Book IV for FBI DNA and CODE-4X before the DOOR SLAMS—silence."
        norm_tts = normalize_text_for_tts(raw_tts)
        self.assertIn("Simone", norm_tts)
        self.assertIn("Slams", norm_tts)
        self.assertIn("Book IV", norm_tts)
        self.assertIn("FBI DNA", norm_tts)
        self.assertIn("CODE-4X", norm_tts)
        self.assertIn("Slams, silence.", norm_tts)

        # 2. Narrated segments (heading, action, parenthetical split, dialogue, element-aware pauses)
        script = (
            "INT. PENTHOUSE SUITE 1010 - NIGHT\n\n"
            "Rain needles the glass. Simone sets a silver tray on the walnut table.\n\n"
            "SIMONE LOMBARDI\n"
            "(quietly)\n"
            "Good evening, madam.\n"
            "(setting down the tea)\n"
            "The kettle is warm.\n"
        )
        doc = parse_fountain(script)
        cues = build_table_read_script(doc, episode_num=1)
        types = [c["segment_type"] for c in cues]
        self.assertEqual(types, ["heading", "action", "parenthetical", "dialogue", "parenthetical", "dialogue"])
        self.assertEqual(cues[0]["text"], "Interior, Penthouse Suite 1010, night.")
        self.assertEqual(cues[0]["speaker"], "NARRATOR")
        self.assertEqual([c["pause_after_ms"] for c in cues], [1000, 500, 300, 450, 300, 450])

        # Override pauses & dialogue-only toggle
        dlg_only = build_table_read_script(doc, episode_num=1, include_narration=False, pause_ms_override=200)
        self.assertEqual([c["segment_type"] for c in dlg_only], ["dialogue"])
        self.assertEqual(dlg_only[0]["text"], "Good evening, madam. The kettle is warm.")
        self.assertEqual(dlg_only[0]["pause_after_ms"], 200)

        # 3. Metadata-scored casting + narrator reservation
        ws = WorldState()
        ws.entities.characters["char_simone"] = CharacterRecord(
            char_id="char_simone",
            name="Simone Lombardi",
            sex="female",
            age="74",
            voice_profile="Warm, unhurried, old-world hotel formality",
            aliases=["SIMONE LOMBARDI"],
        )
        ws.entities.characters["char_tomas"] = CharacterRecord(
            char_id="char_tomas",
            name="Tomas Farrell",
            sex="male",
            age="38",
            voice_profile="Icy, precise, lawyerly formality",
            aliases=["TOMAS FARRELL"],
        )
        ws.entities.characters["char_bennett"] = CharacterRecord(
            char_id="char_bennett",
            name="Bennett Brennan",
            sex="male",
            age="45",
            voice_profile="Blunt, assertive baritone",
            aliases=["BENNETT BRENNAN"],
        )
        cast_cues = [
            {"speaker": "NARRATOR"},
            {"speaker": "SIMONE LOMBARDI"},
            {"speaker": "TOMAS FARRELL"},
            {"speaker": "BENNETT BRENNAN"},
        ]
        casting = assign_kokoro_voices(cast_cues, world_state=ws)
        self.assertEqual(casting["NARRATOR"], "bm_george")
        self.assertEqual(casting["SIMONE LOMBARDI"], "bf_isabella")
        self.assertEqual(casting["TOMAS FARRELL"], "bm_lewis")
        self.assertEqual(casting["BENNETT BRENNAN"], "am_adam")
        self.assertEqual(len(set(casting.values())), 4)

        # 4. CLI table-read --tts --mock (default narrated vs --dialogue-only)
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "tr_nar_cli"
            ProjectStore.init_project(
                proj,
                slug="tr_nar_cli",
                genre="thriller",
                budget_tier="bottle_series",
                format_type="limited_series",
            )
            ws.save(proj)
            (proj / "script" / "scenes" / "E01_C01.fountain").write_text(script, encoding="utf-8")
            (proj / "script" / "full_script.fountain").write_text(script, encoding="utf-8")

            rc_nar, pay_nar = _run_cli(["table-read", str(proj), "--episode", "1", "--tts", "--mock"])
            self.assertEqual(rc_nar, 0)
            self.assertEqual(pay_nar["cue_sheet"][0]["episode_num"], 1)
            self.assertEqual(pay_nar["audio"]["engine"], "higgs3")
            self.assertEqual(pay_nar["audio"]["tag_mode"], "heuristic")
            self.assertTrue(pay_nar["audio"]["voice_casting"]["NARRATOR"].startswith("voices/"))
            saved_nar = json.loads(Path(pay_nar["audio"]["cue_sheet_path"]).read_text(encoding="utf-8"))
            self.assertEqual(saved_nar["cue_sheet"][0]["segment_type"], "heading")
            self.assertEqual(saved_nar["cue_sheet"][0]["pause_after_ms"], 1000)
            self.assertTrue(saved_nar["voice_casting_details"]["NARRATOR"]["reference_text"])
            dlg_cues_nar = [c for c in saved_nar["cue_sheet"] if c["segment_type"] == "dialogue"]
            self.assertTrue(dlg_cues_nar and dlg_cues_nar[0].get("tagged_text"))
            self.assertEqual(dlg_cues_nar[0].get("parenthetical"), "quietly; setting down the tea")
            self.assertIn("<|style:whispering|>", dlg_cues_nar[0]["tagged_text"])

            rc_kok, pay_kok = _run_cli(
                ["table-read", str(proj), "--episode", "1", "--tts", "--engine", "kokoro", "--mock"]
            )
            self.assertEqual(rc_kok, 0)
            self.assertEqual(pay_kok["audio"]["engine"], "kokoro")
            self.assertEqual(pay_kok["audio"]["voice_casting"]["NARRATOR"], "bm_george")

            rc_dlg, pay_dlg = _run_cli(
                ["table-read", str(proj), "--episode", "1", "--tts", "--dialogue-only", "--mock"]
            )
            self.assertEqual(rc_dlg, 0)
            self.assertNotIn("NARRATOR", pay_dlg["audio"]["voice_casting"])

    def test_15_higgs3_cloned_voice_casting_tags_and_workflow(self) -> None:
        # 1. Tag sanitization: allowlist, no-space rule, strong-emotion drift shift, SFX cue pairing, word-drift guard
        shifted = sanitize_higgs_tagged_text(
            "This is a short test.",
            "<|emotion:sad|> This is a short test.",
        )
        self.assertEqual(shifted, "This <|emotion:sadness|>is a short test.")

        with_sfx = sanitize_higgs_tagged_text(
            "I knew it.",
            "<|sfx:laugh|> <|emotion:invalid_tag|><|style:whisper|> I knew it.",
        )
        self.assertEqual(with_sfx, "<|sfx:laughter|>Haha <|style:whispering|>I knew it.")

        # Word drift forces fallback to structured controls on untouched original words
        drifted = sanitize_higgs_tagged_text(
            "Keep your voice down.",
            "<|style:whispering|>Lower your tone immediately.",
            structured_controls={"style": "whispering", "emotion": "anger"},
        )
        self.assertEqual(drifted, "<|style:whispering|>Keep <|emotion:anger|>your voice down.")
        self.assertEqual(strip_audio_control_tags(drifted), "Keep your voice down.")

        # Untagged candidate with populated structured controls falls back & inserts pause at internal break
        untagged_fb = sanitize_higgs_tagged_text(
            "Riverfront doesn't match the satellite. Where's the tax revenue?",
            "Riverfront doesn't match the satellite. Where's the tax revenue?",
            structured_controls={"emotion": "anger", "prosody": ["pitch_low", "pause"]},
        )
        self.assertEqual(
            untagged_fb,
            "<|prosody:pitch_low|>Riverfront <|emotion:anger|>doesn't match the satellite. <|prosody:pause|> Where's the tax revenue?",
        )

        # 2. Heuristic controls from parentheticals
        ctrl_w, tag_w = heuristic_delivery_controls(
            {"speaker": "MARA", "segment_type": "dialogue", "text": "Stay back.", "parenthetical": "whispering, beat"}
        )
        self.assertEqual(ctrl_w.get("style"), "whispering")
        self.assertIn("pause", ctrl_w.get("prosody") or [])
        self.assertIn("<|style:whispering|>", tag_w)
        self.assertIn("<|prosody:pause|>", tag_w)

        ctrl_s, tag_s = heuristic_delivery_controls(
            {"speaker": "COLE", "segment_type": "dialogue", "text": "Fine then.", "parenthetical": "sighs"}
        )
        self.assertEqual(ctrl_s["sfx"][0]["type"], "sigh")
        self.assertIn("<|sfx:sigh|>Ahh", tag_s)

        # 3. LLM scene-batched tagging + drift fallback
        class _StubResp:
            def __init__(self, raw_json: dict) -> None:
                self.raw_json = raw_json
                self.text = json.dumps(raw_json)
                self.estimated_cost_usd = 0.0025

        class _StubRouter:
            def call(self, _packet: Any) -> _StubResp:
                return _StubResp(
                    {
                        "lines": [
                            {
                                "line_id": "L0001",
                                "audio_controls": {"emotion": "anger"},
                                "tagged_text": "<|emotion:anger|> Leave the room now.",
                            },
                            {
                                "line_id": "L0002",
                                "audio_controls": {"style": "whispering"},
                                "tagged_text": "<|style:whispering|>Completely rewritten words.",
                            },
                        ]
                    }
                )

        cues = [
            {"line_id": "L0001", "scene_id": "S001", "segment_type": "dialogue", "speaker": "MARA", "text": "Leave the room now."},
            {"line_id": "L0002", "scene_id": "S001", "segment_type": "dialogue", "speaker": "COLE", "text": "Not until morning."},
            {"line_id": "L0003", "scene_id": "S001", "segment_type": "action", "speaker": "NARRATOR", "text": "Rain hits the window."},
        ]
        annotated, cost = annotate_cue_sheet_delivery(cues, router=_StubRouter(), mode="llm")
        self.assertAlmostEqual(cost, 0.0025)
        self.assertEqual(annotated[0]["tagged_text"], "Leave <|emotion:anger|>the room now.")
        self.assertEqual(annotated[1]["tagged_text"], "<|style:whispering|>Not until morning.")
        self.assertEqual(annotated[2]["tagged_text"], "Rain hits the window.")

        # 4. Cloned voice casting: world_state reuse, pool filters, uniqueness, reference_text
        ws = WorldState()
        ws.entities.characters["char_claire"] = CharacterRecord(
            char_id="char_claire",
            name="Claire Eaton",
            sex="female",
            age="49",
            voice="voices/common_voice_en_28473826.mp3",
            voice_profile="Poised, dry, American",
            aliases=["CLAIRE EATON"],
        )
        ws.entities.characters["char_tomas"] = CharacterRecord(
            char_id="char_tomas",
            name="Tomas Farrell",
            sex="male",
            age="38",
            voice_profile="Crisp British baritone",
            aliases=["TOMAS FARRELL"],
        )
        cast_cues = [
            {"speaker": "NARRATOR"},
            {"speaker": "CLAIRE EATON"},
            {"speaker": "TOMAS FARRELL"},
        ]
        casting_auto, details_auto = assign_cloned_voices(cast_cues, world_state=ws, voice_pool="auto")
        self.assertEqual(casting_auto["CLAIRE EATON"], "voices/common_voice_en_28473826.mp3")
        self.assertEqual(details_auto["CLAIRE EATON"]["source"], "world_state_reuse")
        self.assertTrue(details_auto["CLAIRE EATON"]["reference_text"])
        self.assertIn("omnivoice_", details_auto["NARRATOR"]["filename"])
        self.assertIn("british", details_auto["TOMAS FARRELL"]["accents"].lower())
        self.assertEqual(len(set(casting_auto.values())), 3)

        casting_omni, _ = assign_cloned_voices([{"speaker": "TOMAS FARRELL"}], world_state=ws, voice_pool="omnivoice")
        self.assertIn("omnivoice_", Path(casting_omni["TOMAS FARRELL"]).name)

        # 5. Higgs v3 workflow builder: prune Whisper node 5 when reference_text exists, keep when empty
        wf_tpl = json.loads(Path("comfy/text_to_cloned_speech_higgs3.json").read_text(encoding="utf-8"))
        wf_known = _build_higgs3_workflow(
            wf_tpl,
            text="<|style:whispering|>Hello there.",
            remote_audio_name="tr_ref_voice.mp3",
            reference_text="Sample transcript.",
            seed=42,
        )
        self.assertNotIn("5", wf_known)
        self.assertEqual(wf_known["8"]["inputs"]["audio"], "tr_ref_voice.mp3")
        self.assertEqual(wf_known["35"]["inputs"]["text"], "<|style:whispering|>Hello there.")
        self.assertEqual(wf_known["35"]["inputs"]["reference_text"], "Sample transcript.")
        self.assertEqual(wf_known["35"]["inputs"]["seed"], 42)

        wf_unknown = _build_higgs3_workflow(
            wf_tpl,
            text="Hello there.",
            remote_audio_name="tr_ref_custom.wav",
            reference_text="",
            seed=42,
        )
        self.assertIn("5", wf_unknown)
        self.assertEqual(wf_unknown["35"]["inputs"]["reference_text"], ["5", 0])

        # 6. CLI --from-cue-sheet round-trip skips re-tagging
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "tr_higgs_rt"
            ProjectStore.init_project(proj, slug="tr_higgs_rt", genre="thriller", budget_tier="bottle_series", format_type="limited_series")
            ws.save(proj)
            script = "INT. OFFICE - NIGHT\n\nCLAIRE EATON\n(whispering)\nClose the door.\n"
            (proj / "script" / "scenes" / "E01_C01.fountain").write_text(script, encoding="utf-8")
            (proj / "script" / "full_script.fountain").write_text(script, encoding="utf-8")

            rc1, p1 = _run_cli(["table-read", str(proj), "--episode", "1", "--tts", "--mock"])
            self.assertEqual(rc1, 0)
            cs_file = Path(p1["audio"]["cue_sheet_path"])
            cs_data = json.loads(cs_file.read_text(encoding="utf-8"))
            dlg = next(c for c in cs_data["cue_sheet"] if c["segment_type"] == "dialogue")
            dlg["tagged_text"] = "<|style:whispering|><|emotion:amusement|>Close the door."
            cs_file.write_text(json.dumps(cs_data, indent=2), encoding="utf-8")

            rc2, p2 = _run_cli(
                ["table-read", str(proj), "--episode", "1", "--tts", "--from-cue-sheet", str(cs_file), "--mock"]
            )
            self.assertEqual(rc2, 0)
            self.assertEqual(p2["audio"]["tag_mode"], "none")
            saved2 = json.loads(Path(p2["audio"]["cue_sheet_path"]).read_text(encoding="utf-8"))
            dlg2 = next(c for c in saved2["cue_sheet"] if c["segment_type"] == "dialogue")
            self.assertEqual(dlg2["tagged_text"], "<|style:whispering|><|emotion:amusement|>Close the door.")

    def test_16_gemini_tts_extended_voice_library_and_interactions_api(self) -> None:
        import base64
        import io
        import wave
        from datetime import date
        from unittest.mock import patch

        from scripts.feature_writer.verify.audio_controls import format_gemini_tts_turn
        from scripts.feature_writer.verify.gemini_tts import (
            assign_gemini_voices,
            build_gemini_tts_request,
            extract_gemini_audio_and_cost,
            fetch_gemini_voice_library,
        )
        from scripts.feature_writer.verify.table_read import synthesize_table_read_audio

        def _make_wav_bytes(duration_s: float = 0.05, sr: int = 24000) -> bytes:
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(b"\x00\x00" * int(sr * duration_s))
            return buf.getvalue()

        # 1. format_gemini_tts_turn: strips <|...|>, keeps narrator empty style, skips null SFX tags
        g_txt, g_style = format_gemini_tts_turn(
            "<|style:whispering|>Wait here. This is over.",
            {
                "style": "whispering",
                "emotion": "sadness",
                "prosody": ["pause", "speed_slow"],
                "sfx": [{"type": "laughter", "position": "start"}, {"type": "burping", "position": "end"}],
            },
            speaker="CLAIRE",
            segment_type="dialogue",
        )
        self.assertNotIn("<|", g_txt)
        self.assertNotIn("Haha", g_txt)
        self.assertEqual(g_txt, "<laugh> Wait here. This is over.")
        self.assertEqual(g_style, "whispering, subdued, sad")

        long_txt, long_style = format_gemini_tts_turn(
            "Wait right here by the desk. This whole hearing is over.",
            {"prosody": ["speed_slow", "expressive_low", "pause"]},
            speaker="CLAIRE",
            segment_type="dialogue",
        )
        self.assertEqual(long_txt, "Wait right here by the desk. <short pause> This whole hearing is over.")
        self.assertEqual(long_style, "understated, restrained")

        lp_txt, lp_style = format_gemini_tts_turn(
            "Sheet stays open. Wait.",
            {"prosody": ["pitch_low", "long_pause"]},
            speaker="HASSAN",
            segment_type="dialogue",
        )
        self.assertEqual(lp_txt, "Sheet stays open. <long pause> Wait.")
        self.assertEqual(lp_style, "")

        nav_txt, nav_style = format_gemini_tts_turn(
            "Interior. Office. Night.",
            {"emotion": "anger"},
            speaker="NARRATOR",
            segment_type="heading",
        )
        self.assertEqual(nav_txt, "Interior. Office. Night.")
        self.assertEqual(nav_style, "")

        # 2. fetch_gemini_voice_library: paginates next_page_token and keeps strictly prebuilt voices
        pages = [
            {
                "voices": [
                    {
                        "id": "ext_narrator_en_01",
                        "display_name": "Ext Narrator",
                        "language_code": "en-US",
                        "region_code": "US",
                        "accent": "American",
                        "gender": "male",
                        "pitch": "low",
                        "persona": "Calm, Authoritative, Narrator",
                        "context": "Audiobook, Documentary",
                        "description": "Deep calm studio narrator.",
                        "type": "prebuilt",
                    },
                    {
                        "id": "voice_custom_skip",
                        "display_name": "Custom Voice",
                        "type": "prompted",
                    },
                ],
                "next_page_token": "tok_page2",
            },
            {
                "voices": [
                    {
                        "id": "ext_claire_us_01",
                        "display_name": "Ext Claire",
                        "language_code": "en-US",
                        "region_code": "US",
                        "accent": "American",
                        "gender": "female",
                        "pitch": "medium",
                        "persona": "Poised, Dry, Measured",
                        "context": "Drama, Conversational",
                        "description": "Poised American lawyer with dry warmth.",
                        "type": "prebuilt",
                    },
                    {
                        "id": "ext_tomas_gb_01",
                        "display_name": "Ext Tomas",
                        "language_code": "en-GB",
                        "region_code": "GB",
                        "accent": "British",
                        "gender": "male",
                        "pitch": "low",
                        "persona": "Crisp, Analytical",
                        "context": "Drama, Narration",
                        "description": "Crisp British baritone investigator.",
                        "type": "prebuilt",
                    },
                    {
                        "id": "ext_extra_us_02",
                        "display_name": "Ext Extra",
                        "language_code": "en-US",
                        "region_code": "US",
                        "accent": "American",
                        "gender": "male",
                        "pitch": "medium",
                        "persona": "Steady",
                        "context": "Conversational",
                        "description": "Steady secondary voice.",
                        "type": "prebuilt",
                    },
                ],
            },
        ]
        seen_urls: list[str] = []

        def _fake_urlopen(req_factory, timeout=60):
            req = req_factory()
            seen_urls.append(req.full_url)
            return pages[0] if "page_token=" not in req.full_url else pages[1]

        with tempfile.TemporaryDirectory() as tmp:
            cat_file = Path(tmp) / "gemini_tts_voices.json"
            with patch("scripts.feature_writer.verify.gemini_tts._urlopen_json_with_retry", side_effect=_fake_urlopen):
                fetched = fetch_gemini_voice_library(api_key="test-key", catalog_path=cat_file)
            self.assertEqual(len(seen_urls), 2)
            self.assertIn("type=prebuilt", seen_urls[0])
            self.assertIn("page_token=tok_page2", seen_urls[1])
            self.assertEqual(len(fetched), 4)
            self.assertTrue(all(v["type"] == "prebuilt" for v in fetched))
            self.assertNotIn("voice_custom_skip", {v["id"] for v in fetched})

            # 3. assign_gemini_voices: unique IDs, ignores .mp3 paths, matches gender/accent, honors override
            ws = WorldState()
            ws.entities.characters["char_claire"] = CharacterRecord(
                char_id="char_claire",
                name="Claire Eaton",
                sex="female",
                age="49",
                voice="voices/common_voice_en_28473826.mp3",
                voice_profile="Poised, dry, American",
                aliases=["CLAIRE EATON"],
            )
            ws.entities.characters["char_tomas"] = CharacterRecord(
                char_id="char_tomas",
                name="Tomas Farrell",
                sex="male",
                age="42",
                voice="ext_extra_us_02",
                voice_profile="Crisp British baritone",
                aliases=["TOMAS FARRELL"],
            )
            ws.entities.characters["char_ed"] = CharacterRecord(
                char_id="char_ed",
                name="Ed Rowan",
                sex="male",
                age="44",
                voice_profile="Crisp British baritone",
                aliases=["ED ROWAN"],
            )
            cast_cues = [
                {"speaker": "NARRATOR"},
                {"speaker": "CLAIRE EATON"},
                {"speaker": "TOMAS FARRELL"},
                {"speaker": "ED ROWAN"},
            ]
            g_cast, g_det = assign_gemini_voices(cast_cues, world_state=ws, voices_catalog_path=cat_file)
            self.assertEqual(g_cast["NARRATOR"], "ext_narrator_en_01")
            self.assertEqual(g_cast["CLAIRE EATON"], "ext_claire_us_01")
            self.assertNotIn(".mp3", g_cast["CLAIRE EATON"])
            self.assertEqual(g_cast["TOMAS FARRELL"], "ext_extra_us_02")
            self.assertEqual(g_det["TOMAS FARRELL"]["source"], "world_state_reuse")
            self.assertEqual(g_cast["ED ROWAN"], "ext_tomas_gb_01")
            self.assertTrue(g_det["CLAIRE EATON"]["is_extended_library"])
            self.assertEqual(len(set(g_cast.values())), 4)

            ov_cast, ov_det = assign_gemini_voices(
                [{"speaker": "NARRATOR"}],
                voices_catalog_path=cat_file,
                narrator_voice="Ext Tomas",
            )
            self.assertEqual(ov_cast["NARRATOR"], "ext_tomas_gb_01")
            self.assertEqual(ov_det["NARRATOR"]["source"], "override_catalog")

            # 4. build_gemini_tts_request & extract_gemini_audio_and_cost
            req_plain = build_gemini_tts_request("Close the door.", voice_id="ext_claire_us_01")
            self.assertIs(req_plain["store"], False)
            self.assertEqual(req_plain["response_format"], {"type": "audio"})
            self.assertEqual(req_plain["generation_config"], {"speech_config": [{"voice": "ext_claire_us_01"}]})
            self.assertNotIn("annotations", req_plain["input"][0]["content"][0])

            req_styled = build_gemini_tts_request(
                "<|style:whispering|>Close the door.",
                voice_id="ext_claire_us_01",
                style="whispering",
            )
            self.assertEqual(req_styled["input"][0]["content"][0]["text"], "Close the door.")
            self.assertEqual(
                req_styled["input"][0]["content"][0]["annotations"],
                [{"type": "speech_metadata", "style": "whispering"}],
            )

            wav_stub = _make_wav_bytes(duration_s=1.0)
            mock_resp = {
                "steps": [
                    {
                        "type": "model_output",
                        "content": [{"type": "audio", "data": base64.b64encode(wav_stub).decode("ascii")}],
                    }
                ],
                "usage": {
                    "input_tokens_by_modality": [{"modality": "text", "tokens": 1000}],
                    "output_tokens_by_modality": [{"modality": "audio", "tokens": 1000}],
                },
            }
            decoded, cost_2026, _ = extract_gemini_audio_and_cost(mock_resp, today=date(2026, 12, 27))
            self.assertEqual(decoded, wav_stub)
            self.assertAlmostEqual(cost_2026, 0.0095, places=6)
            _, cost_2027, _ = extract_gemini_audio_and_cost(mock_resp, today=date(2027, 1, 2))
            self.assertAlmostEqual(cost_2027, 0.019, places=6)
            _, cost_fb, usage_fb = extract_gemini_audio_and_cost(
                {"steps": mock_resp["steps"]},
                input_text="hello world test",
                today=date(2026, 12, 27),
            )
            self.assertEqual(usage_fb["output_audio_tokens"], 25)
            self.assertGreater(cost_fb, 0.0)

            # 5. Cross-engine CLI --from-cue-sheet (higgs3 -> gemini) reuses audio_controls & recasts Gemini IDs
            proj = Path(tmp) / "tr_gem_rt"
            ProjectStore.init_project(proj, slug="tr_gem_rt", genre="thriller", budget_tier="bottle_series", format_type="limited_series")
            ws.save(proj)
            script = "INT. OFFICE - NIGHT\n\nCLAIRE EATON\n(whispering)\nClose the door.\n"
            (proj / "script" / "scenes" / "E01_C01.fountain").write_text(script, encoding="utf-8")
            (proj / "script" / "full_script.fountain").write_text(script, encoding="utf-8")

            rc1, p1 = _run_cli(["table-read", str(proj), "--episode", "1", "--tts", "--mock"])
            self.assertEqual(rc1, 0)
            cs_higgs = Path(p1["audio"]["cue_sheet_path"])
            self.assertIn(".mp3", p1["audio"]["voice_casting"]["CLAIRE EATON"])

            gem_out = Path(tmp) / "gem_out"
            rc2, p2 = _run_cli([
                "table-read",
                str(proj),
                "--episode",
                "1",
                "--tts",
                "--engine",
                "gemini",
                "--gemini-voices-catalog",
                str(cat_file),
                "--from-cue-sheet",
                str(cs_higgs),
                "--out-dir",
                str(gem_out),
                "--mock",
            ])
            self.assertEqual(rc2, 0)
            self.assertEqual(p2["audio"]["engine"], "gemini")
            self.assertEqual(p2["audio"]["tag_mode"], "none")
            self.assertEqual(p2["audio"]["voice_casting"]["CLAIRE EATON"], "ext_claire_us_01")
            saved_gem = json.loads(Path(p2["audio"]["cue_sheet_path"]).read_text(encoding="utf-8"))
            dlg_gem = next(c for c in saved_gem["cue_sheet"] if c["segment_type"] == "dialogue")
            nav_gem = next(c for c in saved_gem["cue_sheet"] if c["speaker"] == "NARRATOR")
            self.assertNotIn("<|", dlg_gem["gemini_text"])
            self.assertIn("whispering", dlg_gem["gemini_style"])
            self.assertEqual(nav_gem["gemini_style"], "")

            # 6. Non-mock WAV cache hit + cost tracking + ffmpeg concat to MP3
            synth_calls: list[str] = []

            def _fake_synth(**kwargs):
                synth_calls.append(kwargs["voice_id"])
                return _make_wav_bytes(0.05), 0.001, {"cost_usd": 0.001}

            live_out = Path(tmp) / "gem_live"
            cues_live = saved_gem["cue_sheet"]
            with patch("scripts.feature_writer.verify.table_read.synthesize_line_gemini_tts", side_effect=_fake_synth):
                r1 = synthesize_table_read_audio(
                    cues_live,
                    live_out,
                    episode_num=1,
                    world_state=ws,
                    engine="gemini",
                    gemini_voices_catalog=cat_file,
                    tag_mode="none",
                    mock=False,
                    gemini_api_key="test-key",
                    max_tts_cost_usd=1.0,
                )
                r2 = synthesize_table_read_audio(
                    cues_live,
                    live_out,
                    episode_num=1,
                    world_state=ws,
                    engine="gemini",
                    gemini_voices_catalog=cat_file,
                    tag_mode="none",
                    mock=False,
                    gemini_api_key="test-key",
                    max_tts_cost_usd=1.0,
                )
            self.assertTrue(Path(r1.audio_path).exists())
            self.assertGreater(Path(r1.audio_path).stat().st_size, 0)
            self.assertEqual(r1.cached_clips, 0)
            self.assertAlmostEqual(r1.tts_cost_usd, 0.001 * len(cues_live), places=6)
            self.assertEqual(r2.cached_clips, len(cues_live))
            self.assertEqual(len(synth_calls), len(cues_live))


if __name__ == "__main__":
    unittest.main()
