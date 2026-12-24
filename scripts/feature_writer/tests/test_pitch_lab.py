"""Tests for 'Familiar Frame x Unexpected Lens' Pitch Lab and --concept-file pipeline handoff."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from scripts.feature_writer.cli import main as cli_main
from scripts.feature_writer.engine.architect import ShowrunnerArchitect
from scripts.feature_writer.engine.pitch_lab import (
    SeriesConceptCard,
    SeriesPitchLab,
    _is_local_gpu_router,
    _is_valid_punchup_field,
    _normalize_dramatic_mode,
    _normalize_standing_sets,
    load_series_matrix,
    run_deterministic_triage,
    sample_concept_seeds,
)
from scripts.feature_writer.engine.writer_agent import ScreenplayWriterAgent
from scripts.feature_writer.runtime.router import MockProvider, ModelRouter
from scripts.feature_writer.runtime.workflow import limited_series_coverage_context
from scripts.feature_writer.state.schemas import WorldState

REPO_ROOT = Path(__file__).resolve().parents[3]
CATALOG_PATH = REPO_ROOT / "blender" / "standing_sets_catalog.json"


def _run_cli(argv: list[str]) -> tuple[int, dict[str, Any]]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = cli_main(argv)
    return rc, json.loads(buf.getvalue())


class TestPitchLab(unittest.TestCase):
    def test_series_engines_matrix_matches_standing_sets_catalog(self) -> None:
        matrix = load_series_matrix()
        engines = matrix.get("engines") or []
        lenses = matrix.get("lenses") or []
        self.assertEqual(len(engines), 12)
        self.assertEqual({ln["family"] for ln in lenses}, {"genre_mashup", "tonal_inversion", "structural_constraint"})

        catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        sets_map = catalog.get("sets") or {}
        catalog_sets = set(sets_map.keys())
        interior_sets = {
            sid for sid, entry in sets_map.items() if entry.get("environment_type", "interior") == "interior"
        }
        covered_sets: set[str] = set()
        for eng in engines:
            self.assertTrue(eng.get("dramatic_mode"), f"Engine {eng['engine_id']} missing dramatic_mode")
            clusters = eng.get("arena_clusters") or []
            self.assertGreaterEqual(len(clusters), 2, f"Engine {eng['engine_id']} needs >=2 arena_clusters")
            for cl in clusters:
                csets = cl.get("catalog_sets") or []
                self.assertGreaterEqual(len(csets), 2)
                for sid in csets:
                    self.assertIn(sid, catalog_sets, f"Cluster {cl['arena_id']} references unknown catalog set {sid}")
                    covered_sets.add(sid)

            rec_sets = eng.get("recommended_catalog_sets") or []
            self.assertGreaterEqual(len(rec_sets), 3)
            for sid in rec_sets:
                self.assertIn(sid, catalog_sets, f"Engine {eng['engine_id']} references unknown catalog set {sid}")

        self.assertTrue(
            interior_sets.issubset(covered_sets),
            f"Interior catalog sets uncovered: {sorted(interior_sets - covered_sets)}",
        )
        for uncovered_id in sorted(catalog_sets - covered_sets):
            self.assertNotEqual(
                sets_map[uncovered_id].get("environment_type", "interior"),
                "interior",
                f"Uncovered non-interior check failed for {uncovered_id}",
            )

    def test_stratified_seed_sampling_respects_filters_and_incompatibilities(self) -> None:
        matrix = load_series_matrix()
        catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))

        seeds_all = sample_concept_seeds(matrix, count=12, seed=7, catalog=catalog)
        self.assertEqual(len(seeds_all), 12)
        self.assertEqual(len({s.engine_id for s in seeds_all}), 12)
        self.assertEqual({s.lens_family for s in seeds_all}, {"genre_mashup", "tonal_inversion", "structural_constraint"})

        # Check dramatic_mode diversity in a 6-concept slate
        seeds_six = sample_concept_seeds(matrix, count=6, seed=7, catalog=catalog)
        self.assertGreaterEqual(len({s.dramatic_mode for s in seeds_six}), 4)

        # Verify coherent arena sampling: props, voice_only roles, and set_descriptions belong to the chosen cluster
        cluster_map = {
            (eng["engine_id"], cl["arena_id"]): cl
            for eng in matrix["engines"]
            for cl in eng["arena_clusters"]
        }
        for s in seeds_all:
            self.assertLessEqual(len(s.suggested_catalog_sets), 3)
            self.assertTrue(s.arena_id)
            cl = cluster_map[(s.engine_id, s.arena_id)]
            self.assertTrue(set(s.suggested_catalog_sets).issubset(set(cl["catalog_sets"])))
            self.assertTrue(set(s.suggested_props).issubset(set(cl["props"])))
            self.assertTrue(set(s.suggested_voice_only_roles).issubset(set(cl["voice_only_roles"])))
            for sid in s.suggested_catalog_sets:
                self.assertIn(sid, s.set_descriptions)
                self.assertTrue(s.set_descriptions[sid])

        # Filtered sampling
        seeds_filtered = sample_concept_seeds(
            matrix,
            count=4,
            engine="workplace_crucible",
            lens_family="tonal_inversion",
            seed=11,
            catalog=catalog,
        )
        self.assertEqual(len(seeds_filtered), 4)
        self.assertTrue(all(s.engine_id == "workplace_crucible" for s in seeds_filtered))
        self.assertTrue(all(s.lens_family == "tonal_inversion" for s in seeds_filtered))

        # Check incompatible_engines constraint is respected
        incompat_map = {ln["lens_id"]: set(ln.get("incompatible_engines") or []) for ln in matrix["lenses"]}
        for s in seeds_all:
            self.assertNotIn(s.engine_id, incompat_map.get(s.lens_id, set()))

    def test_stratified_character_name_bank_prevents_repetition(self) -> None:
        matrix = load_series_matrix()
        bank = matrix.get("character_name_bank") or {}
        firsts = bank.get("first_names") or []
        lasts = bank.get("last_names") or []
        banned = {n.lower() for n in (bank.get("banned_cliche_names") or [])}
        self.assertGreaterEqual(len(firsts), 40)
        self.assertGreaterEqual(len(lasts), 40)
        self.assertEqual(len(firsts), len({n.lower() for n in firsts}))
        self.assertEqual(len(lasts), len({n.lower() for n in lasts}))
        self.assertFalse({n.lower() for n in firsts} & banned)
        self.assertFalse({n.lower() for n in lasts} & banned)

        seeds = sample_concept_seeds(matrix, count=8, seed=19)
        seen_firsts: list[str] = []
        seen_lasts: list[str] = []
        for s in seeds:
            self.assertEqual(len(s.suggested_character_names), 4)
            for full_name in s.suggested_character_names:
                fn, ln = full_name.split(" ", 1)
                seen_firsts.append(fn)
                seen_lasts.append(ln)
        self.assertEqual(len(seen_firsts), 32)
        self.assertEqual(len(set(seen_firsts)), 32)
        self.assertEqual(len(set(seen_lasts)), 32)

        # Verify assigned names and banned names are injected into pitch_prose prompt
        rec_mock = MockProvider()
        lab = SeriesPitchLab(ModelRouter(provider=rec_mock), catalog_path=CATALOG_PATH)
        slate = lab.generate_slate(count=2, seed=5)
        prose_calls = [c for c in rec_mock.calls if c["purpose"] == "pitch_prose"]
        self.assertEqual(len(prose_calls), 2)
        self.assertIn("BANNED CLICHE NAMES", prose_calls[0]["stable_prefix"])
        self.assertIn("Assigned Character Names", prose_calls[0]["dynamic_suffix"])
        c0_cast = slate["concepts"][0]["on_camera_cast"]
        c1_cast = slate["concepts"][1]["on_camera_cast"]
        self.assertNotEqual(c0_cast[0], c1_cast[0])

    def test_deterministic_and_llm_triage_rejects_generic_or_bloated_concepts(self) -> None:
        # Deterministic checks
        bad_card = SeriesConceptCard(
            concept_id="bad_01",
            title="Generic Chase",
            equation_hook="Cop show + action",
            logline="A high-speed car chase across five cities.",
            why_not_generic="",
            engine_id="workplace_crucible",
            lens_id="realtime_single_shift",
            lens_family="structural_constraint",
            authorial_prior="thriller_clockmaker",
            genre="thriller",
            tone_register="taut_thriller",
            standing_sets=["s1", "s2", "s3", "s4", "s5"],
            on_camera_cast=["A", "B", "C", "D", "E"],
            voice_only_cast=[],
            episode_1_hook="Hook",
            season_finale_payoff="Payoff",
        )
        det_errs = run_deterministic_triage(bad_card)
        self.assertIn("MISSING_WHY_NOT_GENERIC", det_errs)
        self.assertTrue(any(e.startswith("TOO_MANY_SETS") for e in det_errs))
        self.assertTrue(any(e.startswith("TOO_MANY_ON_CAMERA_CAST") for e in det_errs))
        self.assertIn("SPRAWL_OR_ACTION_BLOAT", det_errs)

        # Metaphorical 'battlefield' must not trigger SPRAWL_OR_ACTION_BLOAT, while 'military battlefield' does
        metaphor_card = SeriesConceptCard(
            concept_id="good_metaphor",
            title="The Deed Transfer",
            equation_hook="Domestic + Satire = The Deed Transfer",
            logline="Siblings turn a kitchen into a battlefield of moral one-upmanship.",
            why_not_generic="Status-anxiety satire inside three suburban rooms.",
            engine_id="relationship_faultline_chamber",
            lens_id="bitter_class_farce",
            lens_family="tonal_inversion",
            authorial_prior="thriller_clockmaker",
            genre="dark_comedy",
            tone_register="biting_social_satire",
            standing_sets=["house_kitchen", "house_bathroom"],
            on_camera_cast=["A - sibling", "B - sibling"],
            voice_only_cast=["Mediator - phone"],
            episode_1_hook="Will is read.",
            season_finale_payoff="Pipe bursts.",
        )
        self.assertNotIn("SPRAWL_OR_ACTION_BLOAT", run_deterministic_triage(metaphor_card))
        literal_war_card = SeriesConceptCard.from_dict({**metaphor_card.to_dict(), "logline": "Soldiers charge across a military battlefield."})
        self.assertIn("SPRAWL_OR_ACTION_BLOAT", run_deterministic_triage(literal_war_card))

        # LLM binary gate rejection (non_generic_lens=False)
        reject_mock = MockProvider(
            handlers={
                "pitch_triage": lambda _m, _p: {
                    "text": json.dumps(
                        {
                            "legible_in_3s": True,
                            "non_generic_lens": False,
                            "sustainable_30_chapters": True,
                            "bottle_pipeline_fit": True,
                            "notes": "Straight generic procedural without genuine lens twist.",
                        }
                    ),
                    "input_tokens": 40,
                    "output_tokens": 30,
                }
            }
        )
        lab = SeriesPitchLab(ModelRouter(provider=reject_mock), catalog_path=CATALOG_PATH)
        slate = lab.generate_slate(count=2, seed=3)
        self.assertEqual(slate["passed_count"], 0)
        self.assertEqual(slate["dropped_count"], 2)
        self.assertFalse(slate["dropped"][0]["triage"]["llm_checks"]["non_generic_lens"])

    def test_two_plus_one_bespoke_hero_set_policy_and_normalization(self) -> None:
        catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))

        # `new:<id>` strips cleanly into standing_sets and populates bespoke_hero_set
        card_2_plus_1 = SeriesConceptCard.from_dict(
            {
                "concept_id": "test_2_1",
                "title": "Cleanroom Standoff",
                "equation_hook": "Moral Triage + Real-Time Shift = Cleanroom Standoff",
                "logline": "Four researchers decide who takes the fall before dawn.",
                "why_not_generic": "Confined ethical vote inside a contaminated lab.",
                "engine_id": "moral_triage_crucible",
                "lens_id": "realtime_single_shift",
                "lens_family": "structural_constraint",
                "authorial_prior": "moral_realist",
                "genre": "drama",
                "tone_register": "relentless_realtime",
                "standing_sets": ["hospital_nurses_station", "executive_office", "new:cryo_bioassay_chamber"],
                "bespoke_hero_set": {"set_id": "new:cryo_bioassay_chamber", "description": "Glass sterile airlock lab."},
                "on_camera_cast": ["A - lead", "B - rival", "C - tech", "D - director"],
                "episode_1_hook": "Airlock seals.",
                "season_finale_payoff": "Final vote.",
            }
        )
        self.assertEqual(
            card_2_plus_1.standing_sets,
            ["hospital_nurses_station", "executive_office", "cryo_bioassay_chamber"],
        )
        self.assertEqual(card_2_plus_1.bespoke_hero_set["set_id"], "cryo_bioassay_chamber")
        self.assertEqual(run_deterministic_triage(card_2_plus_1, catalog=catalog, max_bespoke_sets=1), [])
        brief = card_2_plus_1.to_charter_brief()
        self.assertEqual(brief["bespoke_hero_set"]["set_id"], "cryo_bioassay_chamber")

        # --catalog-only (max_bespoke_sets=0) rejects bespoke sets
        errs_cat_only = run_deterministic_triage(card_2_plus_1, catalog=catalog, max_bespoke_sets=0)
        self.assertTrue(any(e.startswith("TOO_MANY_BESPOKE_SETS") for e in errs_cat_only))

        # 1 catalog + 2 bespoke violates BOTH catalog floor (<2) and bespoke cap (>1)
        card_1_plus_2 = SeriesConceptCard.from_dict(
            {
                **card_2_plus_1.to_dict(),
                "standing_sets": ["hospital_nurses_station", "custom_room_a", "custom_room_b"],
            }
        )
        errs_1_2 = run_deterministic_triage(card_1_plus_2, catalog=catalog, max_bespoke_sets=1)
        self.assertTrue(any(e.startswith("TOO_FEW_CATALOG_SETS") for e in errs_1_2))
        self.assertTrue(any(e.startswith("TOO_MANY_BESPOKE_SETS") for e in errs_1_2))

        # Existing catalog set echoed in bespoke_hero_set must NOT be labeled bespoke
        sets_out, bespoke_out = _normalize_standing_sets(
            ["police_captain_office", "diner", "records_room"],
            {"set_id": "records_room", "description": "Already in catalog."},
            catalog,
        )
        self.assertEqual(sets_out, ["police_captain_office", "diner", "records_room"])
        self.assertIsNone(bespoke_out)

    def test_multimodel_oversample_diversity_critic_and_punchup(self) -> None:
        p1 = ModelRouter(provider=MockProvider())
        p1.configured_provider = "gemini"
        p1.configured_model = "gemini-4-neon"
        p2 = ModelRouter(provider=MockProvider())
        p2.configured_provider = "ollama"
        p2.configured_model = "kimi-k3.1-pro:cloud"

        critic_mock = MockProvider(
            handlers={
                "pitch_diversity": lambda _m, pkt: {
                    "text": json.dumps(
                        {
                            "clone_groups": [
                                {
                                    "keep_id": json.loads(pkt.dynamic_suffix.split("Candidates:\n", 1)[1].split("\n\nReturn JSON:")[0])[0]["concept_id"],
                                    "drop_ids": [json.loads(pkt.dynamic_suffix.split("Candidates:\n", 1)[1].split("\n\nReturn JSON:")[0])[1]["concept_id"]],
                                    "shared_skeleton": "Duplicate hot-mic gimmick",
                                }
                            ],
                            "notes": "Pruned 1 skeleton clone.",
                        }
                    ),
                    "input_tokens": 50,
                    "output_tokens": 30,
                }
            }
        )
        critic_router = ModelRouter(provider=critic_mock)
        fast_router = ModelRouter(provider=MockProvider())
        punchup_mock = MockProvider(
            handlers={
                "pitch_punchup": lambda _m, pkt: {
                    "text": json.dumps(
                        {
                            "title": f"{pkt.metadata.get('title', 'Show')} [Punched]",
                            "equation_hook": pkt.metadata.get("equation_hook", ""),
                            "logline": f"SHARPENED: {pkt.metadata.get('logline', '')}",
                            "why_not_generic": pkt.metadata.get("why_not_generic", ""),
                            "episode_1_hook": pkt.metadata.get("episode_1_hook", ""),
                            "season_finale_payoff": pkt.metadata.get("season_finale_payoff", ""),
                            "escalation_ladder": pkt.metadata.get("escalation_ladder", {}),
                        }
                    ),
                    "input_tokens": 40,
                    "output_tokens": 40,
                }
            }
        )
        punchup_router = ModelRouter(provider=punchup_mock)

        lab = SeriesPitchLab(
            [p1, p2],
            fast_router,
            critic_router=critic_router,
            punchup_router=punchup_router,
            catalog_path=CATALOG_PATH,
        )
        slate = lab.generate_slate(count=3, seed=17, oversample=2.0, enable_punchup=True)
        # 6 candidates -> 1 dropped by Pass 3.5 clone critic -> 5 remain -> trimmed to count=3
        self.assertEqual(slate["candidate_count"], 6)
        self.assertEqual(slate["passed_count"], 3)
        self.assertEqual(slate["dropped_count"], 3)
        self.assertTrue(any("clone" in (d["triage"].get("notes") or "") for d in slate["dropped"]))
        self.assertEqual(len(p1.provider.calls), 3)
        self.assertEqual(len(p2.provider.calls), 3)
        self.assertTrue(all(c["title"].endswith("[Punched]") for c in slate["concepts"]))
        self.assertTrue(all(c["logline"].startswith("SHARPENED:") for c in slate["concepts"]))
        self.assertTrue(all(c.get("pitch_model") for c in slate["concepts"]))

    def test_punchup_json_failure_preserves_original_passing_card(self) -> None:
        bad_punchup = MockProvider(
            handlers={
                "pitch_punchup": lambda _m, _pkt: {
                    "text": "Not JSON — leaked planning prose...",
                    "finish_reason": "length",
                    "input_tokens": 50,
                    "output_tokens": 2048,
                }
            }
        )
        lab = SeriesPitchLab(
            ModelRouter(provider=MockProvider()),
            ModelRouter(provider=MockProvider()),
            punchup_router=ModelRouter(provider=bad_punchup),
            catalog_path=CATALOG_PATH,
        )
        slate = lab.generate_slate(count=2, seed=21, oversample=1.0, enable_punchup=True)
        self.assertEqual(slate["passed_count"], 2)
        self.assertTrue(all(c["title"] for c in slate["concepts"]))

    def test_dramatic_mode_normalization_and_punchup_field_guards(self) -> None:
        self.assertEqual(
            _normalize_dramatic_mode("Epistemic mystery staged as a live broadcast."),
            "epistemic_mystery",
        )
        self.assertEqual(
            _normalize_dramatic_mode("Something invalid", fallback="leverage_duel"),
            "leverage_duel",
        )
        self.assertEqual(_normalize_dramatic_mode("Pressure Escalation"), "pressure_escalation")

        card = SeriesConceptCard.from_dict(
            {"title": "Test", "dramatic_mode": "A long prose description instead of an enum."}
        )
        self.assertEqual(card.dramatic_mode, "epistemic_mystery")

        self.assertFalse(_is_valid_punchup_field("why_not_generic", "why_not_generic", "Real original text."))
        self.assertFalse(_is_valid_punchup_field("equation_hook", "Frame + Lens = = Hook", "Valid + Hook = Good"))
        self.assertFalse(_is_valid_punchup_field("logline", "short", "A full 12-word-plus original logline here."))
        self.assertTrue(_is_valid_punchup_field("why_not_generic", "Sharp new non-generic justification.", "Old."))

        echo_punchup = MockProvider(
            handlers={
                "pitch_punchup": lambda _m, pkt: {
                    "text": json.dumps(
                        {
                            "title": "Valid Punched Title",
                            "equation_hook": "Frame + Lens = = Broken",
                            "logline": "stub",
                            "why_not_generic": "why_not_generic",
                            "episode_1_hook": pkt.metadata.get("episode_1_hook", ""),
                            "season_finale_payoff": pkt.metadata.get("season_finale_payoff", ""),
                        }
                    ),
                    "input_tokens": 30,
                    "output_tokens": 30,
                }
            }
        )
        lab = SeriesPitchLab(
            ModelRouter(provider=MockProvider()),
            ModelRouter(provider=MockProvider()),
            punchup_router=ModelRouter(provider=echo_punchup),
            catalog_path=CATALOG_PATH,
        )
        slate = lab.generate_slate(count=2, seed=23, oversample=1.0, enable_punchup=True)
        for c in slate["concepts"]:
            self.assertEqual(c["title"], "Valid Punched Title")
            self.assertNotEqual(c["why_not_generic"], "why_not_generic")
            self.assertNotIn("= =", c["equation_hook"])
            self.assertGreaterEqual(len(c["logline"]), 12)

    def test_placeholder_title_hook_and_empty_prose_guards(self) -> None:
        matrix = load_series_matrix()
        catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))

        bottle_clusters = {
            cl["arena_id"]: cl
            for eng in matrix["engines"]
            if eng["engine_id"] == "bottle_town_secret"
            for cl in eng["arena_clusters"]
        }
        self.assertIn("police_viewing_room", bottle_clusters["morgue_and_interview_wing"]["catalog_sets"])

        base_dict = {
            "concept_id": "placeholder_01",
            "title": "The White-Space Hook",
            "equation_hook": "Eat-the-rich enclave + corporate memory-partition sci-fi = white-space hook",
            "logline": "Four rivals trade erased memories before pushback.",
            "why_not_generic": "Memory partitions invert the power balance every episode.",
            "engine_id": "eat_the_rich_enclave",
            "lens_id": "corporate_memory_scifi",
            "lens_family": "genre_mashup",
            "authorial_prior": "character_psychologist",
            "genre": "scifi",
            "tone_register": "clinical_uncanny",
            "standing_sets": ["airplane_cabin", "hotel_room", "elevator_lobby"],
            "on_camera_cast": ["A - founder", "B - surgeon", "C - fixer", "D - caregiver"],
            "voice_only_cast": ["VIP desk - phone"],
            "episode_1_hook": "Manifest reveals a fifth passenger.",
            "season_finale_payoff": "Kenji signs the final partition.",
        }
        errs = run_deterministic_triage(SeriesConceptCard.from_dict(base_dict), catalog=catalog)
        self.assertIn("PLACEHOLDER_TITLE (The White-Space Hook)", errs)
        self.assertIn("PLACEHOLDER_EQUATION_HOOK", errs)

        valid_labeled_card = SeriesConceptCard.from_dict(
            {
                **base_dict,
                "title": "Dead Air",
                "equation_hook": (
                    "Familiar Frame: X + Unexpected Lens: Y = White-Space Hook: a real-time thriller where "
                    "every alibi is tested on air."
                ),
            }
        )
        valid_errs = run_deterministic_triage(valid_labeled_card, catalog=catalog)
        self.assertNotIn("PLACEHOLDER_EQUATION_HOOK", valid_errs)
        self.assertFalse(any(e.startswith("PLACEHOLDER_TITLE") for e in valid_errs))

        self.assertFalse(_is_valid_punchup_field("title", "The White-Space Hook", "Real Title"))
        self.assertFalse(_is_valid_punchup_field("equation_hook", "Frame + Lens = white-space hook", "A + B = Real Hook"))

        # Empty Pass 1 prose_pitch should drop before Pass 2 with EMPTY_PROSE_PITCH
        call_n = {"n": 0}

        def _prose_handler(_model: str, pkt: Any) -> dict[str, Any]:
            call_n["n"] += 1
            if call_n["n"] == 1:
                return {"text": "   ", "input_tokens": 20, "output_tokens": 0}
            return MockProvider().generate(_model, pkt)

        empty_first_prose = MockProvider(handlers={"pitch_prose": _prose_handler})
        fast_mock = MockProvider()
        lab = SeriesPitchLab(
            ModelRouter(provider=empty_first_prose),
            ModelRouter(provider=fast_mock),
            catalog_path=CATALOG_PATH,
        )
        slate = lab.generate_slate(count=3, oversample=1.0, seed=13)
        self.assertEqual(slate["passed_count"], 2)
        self.assertEqual(slate["dropped_count"], 1)
        self.assertIn("EMPTY_PROSE_PITCH", slate["dropped"][0]["triage"]["deterministic_failures"])
        convert_calls = [c for c in fast_mock.calls if c["purpose"] == "pitch_convert"]
        self.assertEqual(len(convert_calls), 2)

    def test_random_seed_and_stale_concepts_cleanup_preserves_selected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            slate_dir = Path(tmp) / "slate"
            # First run with seed=random
            rc1, out1 = _run_cli(
                ["pitch", str(slate_dir), "--count", "2", "--oversample", "1", "--seed", "random", "--mock", "--catalog", str(CATALOG_PATH)]
            )
            self.assertEqual(rc1, 0)
            self.assertIsInstance(out1["seed"], int)
            self.assertIn(str(out1["seed"]), (slate_dir / "slate.md").read_text(encoding="utf-8"))

            # Select first concept and plant an unselected stale file
            chosen_cid = out1["concepts"][0]["concept_id"]
            _run_cli(["select-concept", str(slate_dir), "--concept-id", chosen_cid])
            stale = slate_dir / "concepts" / "99_stale_unselected.json"
            stale.write_text("{}", encoding="utf-8")

            # Second run should prune unselected stale file while preserving chosen_cid
            rc2, _out2 = _run_cli(
                ["pitch", str(slate_dir), "--count", "2", "--oversample", "1", "--seed", "77", "--mock", "--catalog", str(CATALOG_PATH)]
            )
            self.assertEqual(rc2, 0)
            self.assertFalse(stale.exists())
            self.assertTrue((slate_dir / "concepts" / f"{chosen_cid}.json").exists())

    def test_cli_pitch_select_and_run_concept_handoff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            slate_dir = Path(tmp) / "slate"
            rc_pitch, out_pitch = _run_cli(
                [
                    "pitch",
                    str(slate_dir),
                    "--count",
                    "6",
                    "--seed",
                    "9",
                    "--catalog",
                    str(CATALOG_PATH),
                    "--mock",
                ]
            )
            self.assertEqual(rc_pitch, 0)
            self.assertEqual(out_pitch["passed_count"], 6)
            self.assertEqual(out_pitch["candidate_count"], 12)
            self.assertTrue((slate_dir / "slate.json").exists())
            self.assertTrue((slate_dir / "slate.md").exists())
            slate_md = (slate_dir / "slate.md").read_text(encoding="utf-8")
            self.assertIn("--concept-file", slate_md)

            first_concept = out_pitch["concepts"][0]
            cid = first_concept["concept_id"]
            concept_file = slate_dir / "concepts" / f"{cid}.json"
            self.assertTrue(concept_file.exists())

            rc_sel, out_sel = _run_cli(["select-concept", str(slate_dir), "--concept-id", cid, "--notes", "Best hook"])
            self.assertEqual(rc_sel, 0)
            self.assertTrue(Path(out_sel["selection_log"]).exists())

            # Run end-to-end limited series directly from --concept-file
            proj_dir = Path(tmp) / "proj_from_concept"
            rc_run, out_run = _run_cli(
                [
                    "run",
                    str(proj_dir),
                    "--concept-file",
                    str(concept_file),
                    "--skip-final-probes",
                    "--mock",
                ]
            )
            self.assertEqual(rc_run, 0)
            self.assertEqual(out_run["status"], "complete")

            charter = json.loads((proj_dir / "plan" / "01_charter.json").read_text(encoding="utf-8"))
            self.assertEqual(charter["format_type"], "limited_series")
            self.assertEqual(charter["tier"], "bottle_series")
            self.assertEqual(charter["genre"], first_concept["genre"])
            self.assertEqual(charter["concept_brief"]["equation_hook"], first_concept["equation_hook"])

            # Verify lens lock, dramatic_mode & bespoke_hero_set handoff to Phase A architect
            arch_router = ModelRouter(provider=MockProvider())
            arch = ShowrunnerArchitect(arch_router, proj_dir)
            arch_prefix = arch.build_stable_prefix(charter)
            self.assertIn("CONCEPT LENS LOCK", arch_prefix)
            self.assertIn("DRAMATIC MODE:", arch_prefix)
            self.assertIn(first_concept["equation_hook"], arch_prefix)

            charter_with_bespoke = {
                **charter,
                "concept_brief": {
                    **charter["concept_brief"],
                    "dramatic_mode": "leverage_duel",
                    "bespoke_hero_set": {"set_id": "biotech_cleanroom", "description": "Sterile airlock lab."},
                    "escalation_ladder": {
                        "ep1_detonation": "Detonation",
                        "ep3_power_flip": "Flip",
                        "ep6_cost": "Cost",
                    },
                },
            }
            arch.generate_world_rules(charter_with_bespoke)
            world_call = [c for c in arch_router.provider.calls if c["purpose"] == "architect_02_world"][-1]
            self.assertIn("Bespoke Hero Set", world_call["dynamic_suffix"])
            self.assertIn("biotech_cleanroom", world_call["dynamic_suffix"])
            self.assertNotIn("tabletop forensics", world_call["dynamic_suffix"])

            ws = WorldState.load(proj_dir)
            writer = ScreenplayWriterAgent(ModelRouter(provider=MockProvider()))
            writer_prefix = writer.build_frozen_bible_prefix(ws, proj_dir / "plan")
            self.assertIn("TONAL & LENS LOCK", writer_prefix)
            self.assertIn(first_concept["tone_register"], writer_prefix)

            cov_ctx = limited_series_coverage_context(ws)
            self.assertIn(first_concept["equation_hook"], cov_ctx)

            # Confirm limited-series exports were emitted
            self.assertEqual(len(out_run["exports"]["episode_fdx"]), 6)
            self.assertEqual(len(out_run["exports"]["episode_nss"]), 6)
            self.assertTrue(Path(out_run["exports"]["season_manifest"]).exists())

    def test_pass3_to_pass5_handoff_ranked_mmr_and_structural_diversity(self) -> None:
        class EqualEmbedMock(MockProvider):
            def embed(self, texts: list[str]) -> list[list[float]]:
                import math

                base = math.sqrt(0.8)
                orth = math.sqrt(0.2)
                out = []
                for idx in range(len(texts)):
                    vec = [base] + [0.0] * len(texts)
                    vec[1 + idx] = orth
                    out.append(vec)
                return out

        triage_and_div_critic = MockProvider(
            handlers={
                "pitch_triage": lambda _m, pkt: {
                    "text": json.dumps(
                        {
                            "critique_summary": "Advance to Phase A.",
                            "legible_in_3s": True,
                            "non_generic_lens": True,
                            "sustainable_30_chapters": True,
                            "bottle_pipeline_fit": True,
                            "spatial_and_cast_plausibility": True,
                            "cliche_twist_free": True,
                            "notes": f"Fix Ep3 timeline check for {pkt.metadata['concept_id']}.",
                        }
                    ),
                    "input_tokens": 40,
                    "output_tokens": 40,
                },
                "pitch_diversity": lambda _m, pkt: {
                    "text": json.dumps(
                        {
                            "clone_groups": [],
                            # Reverse order so last candidate is ranked #1
                            "ranked_ids": [
                                c["concept_id"]
                                for c in reversed(
                                    json.loads(pkt.dynamic_suffix.split("Candidates:\n", 1)[1].split("\n\nReturn JSON:")[0])
                                )
                            ],
                            "notes": "Ranked strongest to weakest.",
                        }
                    ),
                    "input_tokens": 40,
                    "output_tokens": 30,
                },
            }
        )
        punchup_mock = MockProvider()
        # Craft Pass 2 convert handler so candidate 1 shares the same lens/mode as candidate 3 (anchor)
        # while candidate 2 has a distinct lens and mode. Because embeddings are identical, MMR should
        # anchor on #3 (ranked #1) and prefer #2 over #1.
        convert_call = {"n": 0}

        def _convert_handler(_model: str, pkt: Any) -> dict[str, Any]:
            convert_call["n"] += 1
            idx = convert_call["n"]
            title_map = {1: "Clone Lens Alpha", 2: "Distinct Lens Beta", 3: "Top Ranked Gamma"}
            resp = MockProvider().generate(_model, pkt)
            raw = json.loads(resp["text"])
            raw["title"] = title_map.get(idx, raw["title"])
            if idx in (1, 3):
                raw["dramatic_mode"] = "leverage_duel"
            else:
                raw["dramatic_mode"] = "moral_dilemma"
            return {"text": json.dumps(raw), "input_tokens": 40, "output_tokens": 40}

        fast_mock = MockProvider(handlers={"pitch_convert": _convert_handler})
        # Use 3 seeds that give idx 1 and 3 the same lens_id while idx 2 differs, by tweaking returned cards?
        # generate_slate sets card.lens_id from seed, so let's keep count=2 oversample=1.5 -> 3 seeds
        lab = SeriesPitchLab(
            ModelRouter(provider=MockProvider()),
            ModelRouter(provider=fast_mock),
            critic_router=ModelRouter(provider=triage_and_div_critic),
            punchup_router=ModelRouter(provider=punchup_mock),
            embed_router=ModelRouter(provider=EqualEmbedMock()),
            catalog_path=CATALOG_PATH,
        )
        slate = lab.generate_slate(count=2, oversample=1.5, seed=7, enable_punchup=True)
        self.assertEqual(slate["passed_count"], 2)
        # Top-ranked card (#3) must anchor concepts[0] with critic_rank == 1
        self.assertEqual(slate["concepts"][0]["concept_id"], "03_top_ranked_gamma")
        self.assertEqual(slate["concepts"][0]["triage"]["critic_rank"], 1)

        # Verify Pass 3 triage notes were injected into Pass 5 pitch_punchup prompt + metadata
        pu_calls = [c for c in punchup_mock.calls if c["purpose"] == "pitch_punchup"]
        self.assertEqual(len(pu_calls), 2)
        self.assertIn("Development Critic Notes", pu_calls[0]["dynamic_suffix"])
        self.assertIn("Fix Ep3 timeline check for 03_top_ranked_gamma.", pu_calls[0]["dynamic_suffix"])
        self.assertIn("Fix Ep3 timeline check for 03_top_ranked_gamma.", pu_calls[0]["metadata"]["triage_notes"])

        # Structural-diversity MMR check: with EqualEmbedMock + equal ranks (ranked_ids empty),
        # candidate with duplicate dramatic_mode/lens_id should lose to distinct candidate
        seeds_dup_test = sample_concept_seeds(load_series_matrix(), count=3, seed=5, catalog=json.loads(CATALOG_PATH.read_text(encoding="utf-8")))
        self.assertEqual(len(seeds_dup_test), 3)

    def test_structural_diversity_penalizes_duplicate_lens_and_mode_under_equal_embeddings(self) -> None:
        # Directly test that with equidistant (0.80) embeddings and no ranking bias, candidate 2 (same mode as 1)
        # loses to candidate 3 (distinct mode) when selecting target_keep=2.
        class EqualEmbedMock(MockProvider):
            def embed(self, texts: list[str]) -> list[list[float]]:
                import math

                base = math.sqrt(0.8)
                orth = math.sqrt(0.2)
                out = []
                for idx in range(len(texts)):
                    vec = [base] + [0.0] * len(texts)
                    vec[1 + idx] = orth
                    out.append(vec)
                return out

        # Force seed sampling where candidate 1 and 2 share lens/mode? sample_concept_seeds diversifies,
        # so filter to 1 lens_family + 1 engine? Better: override pitch_convert dramatic_mode & test mode penalty!
        conv_n = {"n": 0}

        def _conv(_m: str, pkt: Any) -> dict[str, Any]:
            conv_n["n"] += 1
            resp = MockProvider().generate(_m, pkt)
            raw = json.loads(resp["text"])
            # Force candidate 1 and 2 to share identical dramatic_mode while candidate 3 differs
            raw["dramatic_mode"] = "epistemic_mystery" if conv_n["n"] in (1, 2) else "moral_dilemma"
            raw["title"] = f"Mode Candidate {conv_n['n']}"
            return {"text": json.dumps(raw), "input_tokens": 30, "output_tokens": 30}

        lab = SeriesPitchLab(
            ModelRouter(provider=MockProvider()),
            ModelRouter(provider=MockProvider(handlers={"pitch_convert": _conv})),
            embed_router=ModelRouter(provider=EqualEmbedMock()),
            catalog_path=CATALOG_PATH,
        )
        slate = lab.generate_slate(count=2, oversample=1.5, seed=29)
        self.assertEqual([c["concept_id"] for c in slate["concepts"]], ["01_mode_candidate_1", "03_mode_candidate_3"])

    def test_bespoke_alias_canonicalization_and_banned_cliche_names(self) -> None:
        catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        matrix = load_series_matrix()
        banned_list = list((matrix.get("character_name_bank") or {}).get("banned_cliche_names") or [])

        # `precinct_viewing_room` canonicalizes to catalog `police_viewing_room` with no bespoke set
        sets_out, bespoke_out = _normalize_standing_sets(
            ["police_morgue", "police_holding_cell", "new:precinct_viewing_room"],
            {"set_id": "precinct_viewing_room", "description": "Glass viewing bay."},
            catalog,
        )
        self.assertEqual(sets_out, ["police_morgue", "police_holding_cell", "police_viewing_room"])
        self.assertIsNone(bespoke_out)

        # Genuine bespoke rooms stay bespoke
        for bespoke_id in ("new:biotech_cleanroom", "new:study_reel_room"):
            b_sets, b_obj = _normalize_standing_sets(["hospital_or", "executive_office", bespoke_id], None, catalog)
            self.assertIsNotNone(b_obj)
            self.assertEqual(b_obj["set_id"], bespoke_id.split(":", 1)[1])
            self.assertIn(b_obj["set_id"], b_sets)

        # Banned name in on_camera_cast hard-fails; off-screen Mara fails when enabled; lowercase 'sterling' is allowed
        card_cast_bad = SeriesConceptCard.from_dict(
            {
                "title": "Valid Title",
                "equation_hook": "A + B = Real concrete hook",
                "logline": "A detective with a sterling reputation investigates a locked ward.",
                "why_not_generic": "Containment rules turn triage into leverage.",
                "standing_sets": ["hospital_or", "executive_office"],
                "on_camera_cast": ["Mara Vance - detective", "Caleb Bauer - surgeon"],
                "episode_1_hook": "A chart vanishes in shift change.",
                "season_finale_payoff": "The board resigns together.",
            }
        )
        errs_cast = run_deterministic_triage(card_cast_bad, catalog=catalog, banned_names=banned_list)
        self.assertTrue(any(e.startswith("BANNED_CLICHE_NAME_CAST") for e in errs_cast))

        card_offscreen_mara = SeriesConceptCard.from_dict(
            {
                **card_cast_bad.to_dict(),
                "on_camera_cast": ["Gideon Bauer - detective", "Caleb Okafor - surgeon"],
                "episode_1_hook": "Victim Mara is found in drawer 4.",
            }
        )
        errs_ok_default = run_deterministic_triage(
            card_offscreen_mara, catalog=catalog, banned_names=banned_list, fail_on_offscreen_banned_names=False
        )
        self.assertEqual(errs_ok_default, [])
        errs_off_strict = run_deterministic_triage(
            card_offscreen_mara, catalog=catalog, banned_names=banned_list, fail_on_offscreen_banned_names=True
        )
        self.assertTrue(any(e.startswith("BANNED_CLICHE_NAME_OFFSCREEN") and "Mara" in e for e in errs_off_strict))

        # When punch-up is enabled on generate_slate(), off-screen Mara injects MANDATORY RENAME into Pass 5
        def _conv_with_mara(_m: str, pkt: Any) -> dict[str, Any]:
            resp = MockProvider().generate(_m, pkt)
            raw = json.loads(resp["text"])
            raw["episode_1_hook"] = "Victim Mara is rolled into drawer 4."
            return {"text": json.dumps(raw), "input_tokens": 30, "output_tokens": 30}

        punchup_mock = MockProvider()
        lab = SeriesPitchLab(
            ModelRouter(provider=MockProvider()),
            ModelRouter(provider=MockProvider(handlers={"pitch_convert": _conv_with_mara})),
            punchup_router=ModelRouter(provider=punchup_mock),
            catalog_path=CATALOG_PATH,
        )
        slate = lab.generate_slate(count=1, oversample=1.0, seed=11, enable_punchup=True)
        self.assertEqual(slate["passed_count"], 1)
        pu_calls = [c for c in punchup_mock.calls if c["purpose"] == "pitch_punchup"]
        self.assertIn("MANDATORY RENAME", pu_calls[0]["dynamic_suffix"])
        self.assertIn("Mara", pu_calls[0]["dynamic_suffix"])

    def test_parallel_remote_pass1_and_local_gpu_detection(self) -> None:
        r_gemini = ModelRouter(provider=MockProvider())
        r_gemini.configured_provider = "gemini"
        r_gemini.configured_model = "gemini-4-neon"
        self.assertFalse(_is_local_gpu_router(r_gemini))

        r_cloud = ModelRouter(provider=MockProvider())
        r_cloud.configured_provider = "ollama"
        r_cloud.configured_model = "kimi-k3.1-pro:cloud"
        self.assertFalse(_is_local_gpu_router(r_cloud))

        r_mock = ModelRouter(provider=MockProvider())
        self.assertFalse(_is_local_gpu_router(r_mock))

        r_local = ModelRouter(provider=MockProvider())
        r_local.configured_provider = "ollama"
        r_local.configured_model = "qwen4:35b-a3b-q4_K_M"
        self.assertTrue(_is_local_gpu_router(r_local))

        # Verify two remote routers run concurrently in Pass 1 and preserve deterministic order
        lock = threading.Lock()
        state = {"active": 0, "max_active": 0}

        def _slow_prose(tag: str):
            def _h(_m: str, pkt: Any) -> dict[str, Any]:
                with lock:
                    state["active"] += 1
                    state["max_active"] = max(state["max_active"], state["active"])
                try:
                    time.sleep(0.08)
                finally:
                    with lock:
                        state["active"] -= 1
                resp = MockProvider().generate(_m, pkt)
                return {"text": f"[{tag}:{pkt.metadata['seed_id']}] {resp['text']}", "input_tokens": 20, "output_tokens": 20}

            return _h

        r1 = ModelRouter(provider=MockProvider(handlers={"pitch_prose": _slow_prose("M1")}))
        r1.configured_provider = "gemini"
        r1.configured_model = "gemini-4-neon"
        r2 = ModelRouter(provider=MockProvider(handlers={"pitch_prose": _slow_prose("M2")}))
        r2.configured_provider = "ollama"
        r2.configured_model = "kimi-k3.1-pro:cloud"

        lab = SeriesPitchLab([r1, r2], ModelRouter(provider=MockProvider()), catalog_path=CATALOG_PATH)
        slate = lab.generate_slate(count=4, oversample=1.0, seed=5)
        self.assertEqual(state["max_active"], 2)
        by_prefix = {c["concept_id"][:2]: c for c in slate["concepts"]}
        self.assertEqual(set(by_prefix.keys()), {"01", "02", "03", "04"})
        self.assertTrue(by_prefix["01"]["prose_pitch"].startswith("[M1:SEED_01]"))
        self.assertTrue(by_prefix["02"]["prose_pitch"].startswith("[M2:SEED_02]"))
        self.assertTrue(by_prefix["03"]["prose_pitch"].startswith("[M1:SEED_03]"))
        self.assertTrue(by_prefix["04"]["prose_pitch"].startswith("[M2:SEED_04]"))

    def test_readiness_tier_weighted_sampling_triage_and_slate_badges(self) -> None:
        matrix = load_series_matrix()
        catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))

        # Tier-weighted sampling on domestic_suburban_thriller prefers modern/early_overlord over legacy house_bedroom
        # and avoids pairing suburban_primary_bedroom with its superseded house_bedroom
        seeds_dom = sample_concept_seeds(
            matrix,
            count=6,
            engine="domestic_suburban_thriller",
            seed=3,
            catalog=catalog,
        )
        for s in seeds_dom:
            if "suburban_primary_bedroom" in s.suggested_catalog_sets:
                self.assertNotIn("house_bedroom", s.suggested_catalog_sets)
            for sid in s.suggested_catalog_sets:
                self.assertRegex(s.set_descriptions[sid], r"^\[(modern|early_overlord|legacy)")

        # min_set_tier="modern" prefers clusters with >=2 modern sets when available (e.g. puzzle_box_dystopia)
        seeds_mod = sample_concept_seeds(
            matrix,
            count=3,
            engine="puzzle_box_dystopia",
            seed=9,
            catalog=catalog,
            min_set_tier="modern",
        )
        self.assertTrue(
            any(
                all(catalog["sets"][sid]["readiness_tier"] == "modern" for sid in s.suggested_catalog_sets)
                for s in seeds_mod
            )
        )

        # Deterministic triage enforces min_set_tier and max_overlord_builds
        card_mixed = SeriesConceptCard(
            concept_id="c1",
            title="Cold Vault",
            equation_hook="Frame + Lens = Cold Vault Hook",
            logline="A locked archive conspiracy.",
            why_not_generic="Uses containment and audio leverage.",
            engine_id="puzzle_box_dystopia",
            lens_id="grounded_paranoid_wiretap",
            lens_family="genre_mashup",
            authorial_prior="test",
            genre="thriller",
            tone_register="cold_paranoia",
            standing_sets=["municipal_records_archive", "records_room", "new_vault"],
            bespoke_hero_set={"set_id": "new_vault", "description": "Vault room"},
            on_camera_cast=["Nora Alvarez - archivist", "Caleb Bauer - guard"],
            episode_1_hook="A sealed reel surfaces.",
            season_finale_payoff="The archive locks permanently.",
        )
        errs_any = run_deterministic_triage(card_mixed, catalog=catalog, min_set_tier="any")
        self.assertEqual(errs_any, [])
        errs_early = run_deterministic_triage(card_mixed, catalog=catalog, min_set_tier="early_overlord")
        self.assertTrue(any(e.startswith("SET_BELOW_MIN_TIER") for e in errs_early))
        # bespoke (1) + legacy records_room (1) = 2 overlord builds
        errs_builds = run_deterministic_triage(card_mixed, catalog=catalog, max_overlord_builds=1)
        self.assertTrue(any(e.startswith("TOO_MANY_OVERLORD_BUILDS (2 > 1)") for e in errs_builds))

        # Slate output populates set_readiness_breakdown and renders badges in slate.md
        lab = SeriesPitchLab(
            ModelRouter(provider=MockProvider()),
            ModelRouter(provider=MockProvider()),
            catalog_path=CATALOG_PATH,
        )
        slate = lab.generate_slate(count=2, oversample=1.0, seed=7, min_set_tier="any")
        self.assertEqual(slate["min_set_tier"], "any")
        self.assertEqual(len(slate["concepts"]), 2)
        for c in slate["concepts"]:
            self.assertIn("set_readiness_breakdown", c)
            self.assertIn("estimated_overlord_builds", c["set_readiness_breakdown"])
        with tempfile.TemporaryDirectory() as tmp:
            paths = lab.write_slate_artifacts(slate, tmp)
            md_text = Path(paths["slate_md"]).read_text(encoding="utf-8")
            self.assertIn("Set Readiness & Build Estimate", md_text)
            self.assertTrue(any(tag in md_text for tag in ("[modern]", "[early]", "[legacy->Overlord]", "[NEW]")))

    def test_truncated_prose_pitch_dropped_before_convert_and_flagged_in_triage(self) -> None:
        stub_prose = (
            "**EXACT CHANGE**\n\n"
            "Contained Hostage Negotiation + Pitch-Black Deadpan Murder Comedy = Four petty rivals trapped inside a 24"
        )

        def _prose_handler(_model: str, pkt: Any) -> dict[str, Any]:
            sid = pkt.metadata.get("seed_id")
            if sid == "SEED_01":
                return {"text": stub_prose, "finish_reason": "STOP", "input_tokens": 20, "output_tokens": 29}
            if sid == "SEED_02":
                full = MockProvider().generate(_model, pkt)["text"]
                return {"text": full, "finish_reason": "MAX_TOKENS", "input_tokens": 20, "output_tokens": 400}
            return MockProvider().generate(_model, pkt)

        fast_mock = MockProvider()
        lab = SeriesPitchLab(
            ModelRouter(provider=MockProvider(handlers={"pitch_prose": _prose_handler})),
            ModelRouter(provider=fast_mock),
            catalog_path=CATALOG_PATH,
        )
        slate = lab.generate_slate(count=3, oversample=1.0, seed=13)
        self.assertEqual(slate["passed_count"], 1)
        self.assertEqual(slate["dropped_count"], 2)
        for drop in slate["dropped"]:
            self.assertIn("TRUNCATED_PROSE_PITCH", drop["triage"]["deterministic_failures"])
        convert_calls = [c for c in fast_mock.calls if c["purpose"] == "pitch_convert"]
        self.assertEqual(len(convert_calls), 1)

        # Standalone deterministic triage flags truncated non-empty prose_pitch, allows empty prose_pitch
        catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        base_card = {
            "concept_id": "t1",
            "title": "Exact Change",
            "equation_hook": "Hostage + Deadpan Comedy = Petty rivals bluff cops while auditing the till.",
            "logline": "Four rivals trap themselves in a convenience store.",
            "why_not_generic": "Turns a hostage siege into petty register bookkeeping.",
            "standing_sets": ["convenience_store", "parking_garage"],
            "on_camera_cast": ["Soren Prescott - cashier", "Martin Valdez - treasurer"],
            "episode_1_hook": "Soren locks the shutter.",
            "season_finale_payoff": "Till balances to the penny.",
        }
        self.assertEqual(
            run_deterministic_triage(SeriesConceptCard.from_dict({**base_card, "prose_pitch": ""}), catalog=catalog),
            [],
        )
        self.assertIn(
            "TRUNCATED_PROSE_PITCH",
            run_deterministic_triage(
                SeriesConceptCard.from_dict({**base_card, "prose_pitch": stub_prose}),
                catalog=catalog,
            ),
        )

    def test_pitch_json_passes_cap_thinking_budget_and_diversity_tokens(self) -> None:
        fast_mock = MockProvider()
        critic_mock = MockProvider()
        lab = SeriesPitchLab(
            ModelRouter(provider=MockProvider()),
            ModelRouter(provider=fast_mock),
            critic_router=ModelRouter(provider=critic_mock),
            catalog_path=CATALOG_PATH,
        )
        slate = lab.generate_slate(count=2, oversample=1.0, seed=5)
        self.assertEqual(slate["passed_count"], 2)

        convert_calls = [c for c in fast_mock.calls if c["purpose"] == "pitch_convert"]
        triage_calls = [c for c in critic_mock.calls if c["purpose"] == "pitch_triage"]
        div_calls = [c for c in critic_mock.calls if c["purpose"] == "pitch_diversity"]
        self.assertEqual(len(convert_calls), 2)
        self.assertEqual(len(triage_calls), 2)
        self.assertEqual(len(div_calls), 1)
        self.assertTrue(all(c["thinking_budget"] == 1024 for c in convert_calls))
        self.assertTrue(all(c["thinking_budget"] == 1024 for c in triage_calls))
        self.assertEqual(div_calls[0]["thinking_budget"], 1024)

        # Also check max_output_tokens directly via spy on critic_router.call
        seen_div_packets: list[Any] = []
        critic_router = ModelRouter(provider=MockProvider())
        orig_call = critic_router.call

        def _spy_call(pkt: Any) -> Any:
            if pkt.purpose == "pitch_diversity":
                seen_div_packets.append(pkt)
            return orig_call(pkt)

        critic_router.call = _spy_call  # type: ignore[method-assign]
        lab2 = SeriesPitchLab(
            ModelRouter(provider=MockProvider()),
            ModelRouter(provider=MockProvider()),
            critic_router=critic_router,
            catalog_path=CATALOG_PATH,
        )
        lab2.generate_slate(count=2, oversample=1.0, seed=5)
        self.assertEqual(len(seen_div_packets), 1)
        self.assertEqual(seen_div_packets[0].max_output_tokens, 4096)
        self.assertEqual(seen_div_packets[0].thinking_budget, 1024)

    def test_mmr_penalizes_duplicate_standing_sets_under_equal_embeddings(self) -> None:
        class EqualEmbedMock(MockProvider):
            def embed(self, texts: list[str]) -> list[list[float]]:
                import math

                base = math.sqrt(0.8)
                orth = math.sqrt(0.2)
                out = []
                for idx in range(len(texts)):
                    vec = [base] + [0.0] * len(texts)
                    vec[1 + idx] = orth
                    out.append(vec)
                return out

        conv_n = {"n": 0}

        def _conv(_m: str, pkt: Any) -> dict[str, Any]:
            conv_n["n"] += 1
            resp = MockProvider().generate(_m, pkt)
            raw = json.loads(resp["text"])
            # Give each candidate a distinct dramatic_mode so only standing_sets breaks the tie
            modes = {1: "epistemic_mystery", 2: "moral_dilemma", 3: "pressure_escalation"}
            raw["dramatic_mode"] = modes[conv_n["n"]]
            if conv_n["n"] in (1, 2):
                raw["standing_sets"] = ["executive_office", "korean_bbq_booth", "hotel_room"]
            else:
                raw["standing_sets"] = ["diner", "antique_pawn_shop", "apartment_loft"]
            raw["title"] = f"Set Candidate {conv_n['n']}"
            return {"text": json.dumps(raw), "input_tokens": 30, "output_tokens": 30}

        lab = SeriesPitchLab(
            ModelRouter(provider=MockProvider()),
            ModelRouter(provider=MockProvider(handlers={"pitch_convert": _conv})),
            embed_router=ModelRouter(provider=EqualEmbedMock()),
            catalog_path=CATALOG_PATH,
        )
        slate = lab.generate_slate(count=2, oversample=1.5, seed=29)
        self.assertEqual([c["concept_id"] for c in slate["concepts"]], ["01_set_candidate_1", "03_set_candidate_3"])

    def test_triage_format_definition_equation_hook_and_pass2_recovery(self) -> None:
        from scripts.feature_writer.engine.pitch_lab import _clean_equation_hook

        catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))

        # 1) _clean_equation_hook replaces literal template LHS while leaving real LHS intact
        self.assertEqual(
            _clean_equation_hook(
                "Familiar Frame + Unexpected Lens = Four neighbors sabotage each other.",
                engine_label="Missing-Person Conspiracy",
                lens_label="Deadpan Murder Comedy",
            ),
            "Missing-Person Conspiracy + Deadpan Murder Comedy = Four neighbors sabotage each other.",
        )
        self.assertEqual(
            _clean_equation_hook(
                "Hostage Siege + Farce = Four clerks audit a till.",
                engine_label="Ignored Engine",
                lens_label="Ignored Lens",
            ),
            "Hostage Siege + Farce = Four clerks audit a till.",
        )
        self.assertEqual(
            _clean_equation_hook("[Real Frame] + [Real Lens] = [Real Hook]"),
            "Real Frame + Real Lens = Real Hook",
        )

        # 2) _normalize_standing_sets drops pure-numeric junk like "1" while keeping alphanumeric IDs like "s1"
        cleaned, bespoke = _normalize_standing_sets(
            ["house_kitchen", "house_bathroom", "1", "house_hallway_foyer"],
            None,
            catalog,
        )
        self.assertEqual(cleaned, ["house_kitchen", "house_bathroom", "house_hallway_foyer"])
        self.assertIsNone(bespoke)
        kept_alpha, _ = _normalize_standing_sets(["s1", "s2", "s3"], None, None)
        self.assertEqual(kept_alpha, ["s1", "s2", "s3"])

        # 3) Pass 3 triage prompt explicitly defines closed 6-ep x 5-ch = 30-ch format,
        #    and Pass 2 recovers on_camera_cast from dicts, alternate "cast" keys, or prose names.
        convert_n = {"n": 0}

        def _conv_variants(_m: str, pkt: Any) -> dict[str, Any]:
            convert_n["n"] += 1
            resp = MockProvider().generate(_m, pkt)
            raw = json.loads(resp["text"])
            raw["equation_hook"] = "Familiar Frame + Unexpected Lens = Concrete test hook."
            raw["standing_sets"] = list(pkt.metadata["suggested_catalog_sets"][:2]) + ["1"]
            if convert_n["n"] == 1:
                raw["on_camera_cast"] = [
                    {"name": "JANE DOE", "role": "clerk"},
                    {"name": "JOHN ROE", "role": "judge"},
                ]
            elif convert_n["n"] == 2:
                raw.pop("on_camera_cast", None)
                raw["cast"] = ["ALICE SMITH - lawyer", "BOB JONES - witness"]
            else:
                raw["on_camera_cast"] = []
            return {"text": json.dumps(raw), "input_tokens": 30, "output_tokens": 30}

        critic_mock = MockProvider()
        lab = SeriesPitchLab(
            ModelRouter(provider=MockProvider()),
            ModelRouter(provider=MockProvider(handlers={"pitch_convert": _conv_variants})),
            critic_router=ModelRouter(provider=critic_mock),
            catalog_path=CATALOG_PATH,
        )
        slate = lab.generate_slate(count=3, oversample=1.0, seed=5)
        self.assertEqual(slate["passed_count"], 3)

        by_idx = {c["concept_id"][:2]: c for c in slate["concepts"]}
        self.assertEqual(by_idx["01"]["on_camera_cast"], ["JANE DOE - clerk", "JOHN ROE - judge"])
        self.assertEqual(by_idx["02"]["on_camera_cast"], ["ALICE SMITH - lawyer", "BOB JONES - witness"])
        self.assertGreaterEqual(len(by_idx["03"]["on_camera_cast"]), 2)
        for c in slate["concepts"]:
            self.assertNotIn("1", c["standing_sets"])
            self.assertIsNone(c["bespoke_hero_set"])
            self.assertNotIn("Familiar Frame + Unexpected Lens", c["equation_hook"])

        triage_calls = [c for c in critic_mock.calls if c["purpose"] == "pitch_triage"]
        self.assertEqual(len(triage_calls), 3)
        sys_prompt = triage_calls[0]["stable_prefix"]
        self.assertIn("FORMAT DEFINITION:", sys_prompt)
        self.assertIn("CLOSED 6-EPISODE LIMITED SERIES", sys_prompt)
        self.assertIn("6 episodes x 5 two-minute chapters = 30 chapters total", sys_prompt)
        self.assertIn("NEVER fail a pitch for ending at Episode 6", sys_prompt)

        # Deterministic triage still rejects genuinely empty on_camera_cast
        empty_cast_card = SeriesConceptCard.from_dict(
            {**slate["concepts"][0], "on_camera_cast": []}
        )
        self.assertIn("MISSING_ON_CAMERA_CAST", run_deterministic_triage(empty_cast_card, catalog=catalog))

    def test_explicit_critic_bypasses_pure_decision_and_catalog_porch_rule(self) -> None:
        class NativeDecisionMockProvider(MockProvider):
            def supports_native_decision_model(self, model: str) -> bool:
                return True

            def decide(
                self,
                model: str,
                state: str | dict[str, Any],
                questions: dict[str, Any],
                *,
                images: list[str] | None = None,
            ) -> dict[str, Any]:
                res = super().decide(model, state, questions, images=images)
                for ans in res["answers"].values():
                    if ans.get("type") == "noul":
                        ans["noul"] = 0.9
                return res

        # Case A: critic_router omitted -> pure native decision gate with catalog porch wording
        fast_a = NativeDecisionMockProvider()
        fast_router_a = ModelRouter(provider=fast_a)
        lab_a = SeriesPitchLab(
            ModelRouter(provider=MockProvider()),
            fast_router_a,
            catalog_path=CATALOG_PATH,
        )
        self.assertFalse(lab_a._explicit_critic)
        slate_a = lab_a.generate_slate(count=2, oversample=1.0, seed=5)
        self.assertEqual(slate_a["passed_count"], 2)
        decide_a = [c for c in fast_a.calls if c["purpose"] == "decide"]
        triage_a = [c for c in fast_a.calls if c["purpose"] == "pitch_triage"]
        self.assertEqual(len(decide_a), 2)
        self.assertEqual(len(triage_a), 0)
        self.assertIn(
            "pre-built catalog porch/semi-exterior sets",
            decide_a[0]["questions"]["bottle_pipeline_fit"]["instructions"],
        )

        # Case B: critic_router explicitly set to same router as fast_router -> full 6-check LLM critic, 0 decide calls
        fast_b = NativeDecisionMockProvider()
        fast_router_b = ModelRouter(provider=fast_b)
        lab_b = SeriesPitchLab(
            ModelRouter(provider=MockProvider()),
            fast_router_b,
            critic_router=fast_router_b,
            catalog_path=CATALOG_PATH,
        )
        self.assertTrue(lab_b._explicit_critic)
        slate_b = lab_b.generate_slate(count=2, oversample=1.0, seed=5)
        self.assertEqual(slate_b["passed_count"], 2)
        decide_b = [c for c in fast_b.calls if c["purpose"] == "decide"]
        triage_b = [c for c in fast_b.calls if c["purpose"] == "pitch_triage"]
        self.assertEqual(len(decide_b), 0)
        self.assertEqual(len(triage_b), 2)
        self.assertIn("EXISTING CATALOG SET IDS", triage_b[0]["stable_prefix"])
        self.assertIn("front_porch_driveway", triage_b[0]["stable_prefix"])
        self.assertIn("NEVER fail a pitch for using a catalog standing set as an 'exterior'", triage_b[0]["stable_prefix"])

        # Case C: critic_router explicitly set to separate router -> fast pre-gate + full 6-check critic on other_r
        fast_c = NativeDecisionMockProvider()
        other_c = MockProvider()
        lab_c = SeriesPitchLab(
            ModelRouter(provider=MockProvider()),
            ModelRouter(provider=fast_c),
            critic_router=ModelRouter(provider=other_c),
            catalog_path=CATALOG_PATH,
        )
        self.assertTrue(lab_c._explicit_critic)
        slate_c = lab_c.generate_slate(count=2, oversample=1.0, seed=5)
        self.assertEqual(slate_c["passed_count"], 2)
        decide_c = [c for c in fast_c.calls if c["purpose"] == "decide"]
        triage_c = [c for c in other_c.calls if c["purpose"] == "pitch_triage"]
        self.assertEqual(len(decide_c), 2)
        self.assertEqual(list(decide_c[0]["questions"].keys()), ["bottle_pipeline_fit"])
        self.assertIn(
            "pre-built catalog porch/semi-exterior sets",
            decide_c[0]["questions"]["bottle_pipeline_fit"]["instructions"],
        )
        self.assertEqual(len(triage_c), 2)
        self.assertIn("front_porch_driveway", triage_c[0]["stable_prefix"])

        # Case D: CLI --critic-model flag preserves explicitness while reusing router_cache entry
        captured: list[tuple[SeriesPitchLab, Any, Any]] = []

        def _capture_lab(*args: Any, **kwargs: Any) -> SeriesPitchLab:
            inst = SeriesPitchLab(*args, **kwargs)
            captured.append((inst, args[1], kwargs.get("critic_router")))
            return inst

        with tempfile.TemporaryDirectory() as tmp:
            with patch("scripts.feature_writer.cli.SeriesPitchLab", side_effect=_capture_lab):
                rc_explicit, _ = _run_cli(
                    [
                        "pitch",
                        str(Path(tmp) / "explicit"),
                        "--count",
                        "1",
                        "--oversample",
                        "1",
                        "--seed",
                        "5",
                        "--fast-model",
                        "ollama:qwen4:35b-a3b-q4_K_M",
                        "--critic-model",
                        "ollama:qwen4:35b-a3b-q4_K_M",
                        "--mock",
                        "--catalog",
                        str(CATALOG_PATH),
                    ]
                )
                rc_omitted, _ = _run_cli(
                    [
                        "pitch",
                        str(Path(tmp) / "omitted"),
                        "--count",
                        "1",
                        "--oversample",
                        "1",
                        "--seed",
                        "5",
                        "--fast-model",
                        "ollama:qwen4:35b-a3b-q4_K_M",
                        "--mock",
                        "--catalog",
                        str(CATALOG_PATH),
                    ]
                )
        self.assertEqual(rc_explicit, 0)
        self.assertEqual(rc_omitted, 0)
        lab_exp, fast_arg_exp, critic_arg_exp = captured[0]
        lab_omi, _fast_arg_omi, critic_arg_omi = captured[1]
        self.assertIsNotNone(critic_arg_exp)
        self.assertIs(critic_arg_exp, fast_arg_exp)
        self.assertTrue(lab_exp._explicit_critic)
        self.assertIsNone(critic_arg_omi)
        self.assertFalse(lab_omi._explicit_critic)


if __name__ == "__main__":
    unittest.main()
