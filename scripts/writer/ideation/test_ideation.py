"""Offline tests for the ideation pipeline (no network: all LLM calls are faked).

Run: ./scripts/writer/.venv/bin/python -m unittest scripts/writer/ideation/test_ideation.py -v
"""

import asyncio
import hashlib
import json
import os
import random
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

IDEATION_DIR = os.path.dirname(os.path.abspath(__file__))
WRITER_DIR = os.path.dirname(IDEATION_DIR)
if IDEATION_DIR not in sys.path:
    sys.path.insert(0, IDEATION_DIR)
if WRITER_DIR not in sys.path:
    sys.path.append(WRITER_DIR)

import build_data  # noqa: E402
import critic  # noqa: E402
import genre_prompts  # noqa: E402
import ideate  # noqa: E402
import llm  # noqa: E402
import room  # noqa: E402
import seeds  # noqa: E402
from idea_schemas import (  # noqa: E402
    DramaticEngine,
    FeatureCastMember,
    FeatureSequenceBeat,
    FeatureSpineDraft,
    IdeaCard,
    IdeaCardDraft,
    SeedTuple,
    SlateCloneGroup,
    SlateDiversityVerdict,
    SuspenseMode,
    TriageVerdict,
    TurnType,
)
from novelty import EmbeddingCache, NoveltyFilter  # noqa: E402
from storage import (  # noqa: E402
    PROJECT_ROOT,
    SEED_LIBRARY_PATH,
    STANDING_SETS_CATALOG_PATH,
    genre_brief,
    list_genre_ids,
    load_genre_config,
    read_json,
)

GENRE = "one_room_mystery"


def fake_vector(text: str) -> list[float]:
    rng = random.Random(hashlib.sha1(text.encode()).hexdigest())
    return llm.normalize([rng.gauss(0, 1) for _ in range(llm.EMBEDDING_DIM)])


class CountingEmbedder:
    """Deterministic pseudo-random embeddings; `aliases` maps a text to another text's vector (forces similarity)."""

    def __init__(self, aliases: dict[str, str] | None = None):
        self.aliases = aliases or {}
        self.texts_embedded: list[str] = []

    def __call__(self, texts: list[str]) -> list[list[float]]:
        self.texts_embedded.extend(texts)
        return [fake_vector(self.aliases.get(t, t)) for t in texts]


def make_seed(spark_text: str = "a spark about a broken clock", **overrides) -> SeedTuple:
    engine = overrides.get("dramatic_engine", DramaticEngine.MORAL_DILEMMA)
    is_mystery = engine == DramaticEngine.EPISTEMIC_REVERSAL
    values = dict(
        genre_id=GENRE,
        scale="short",
        dramatic_engine=engine,
        story_genre="drama",
        relational_dynamic="" if is_mystery else "estranged siblings dividing a home",
        human_stake="" if is_mystery else "telling the truth hurts someone you love",
        mechanism_family="botany" if is_mystery else "",
        irony_type="expertise is the trap" if is_mystery else "",
        collision_domain="beekeeper" if is_mystery else "",
        tone_register="raw_naturalism",
        set_id="new_set",
        premise_spark_id=hashlib.sha1(spark_text.encode()).hexdigest()[:16],
        premise_spark_text=spark_text,
        archetype_graft="THE REUNION",
        character_names=("Agnes Szabo", "Kofi Lindqvist"),
    )
    values.update(overrides)
    return SeedTuple(**values)


def make_draft(
    title: str = "The Threshold",
    logline: str = "Two siblings face an impossible choice over their mother's house.",
    prompt: str = "A grounded two-hander premise.",
    dramatic_engine: DramaticEngine = DramaticEngine.MORAL_DILEMMA,
    turn_type: TurnType = TurnType.COSTLY_SACRIFICE,
    resolved_set_id: str = "new_set",
) -> IdeaCardDraft:
    return IdeaCardDraft(
        dramatic_engine=dramatic_engine,
        engine="hook",
        central_conflict="incompatible loyalties",
        visual_externalization="keys slid across table",
        turning_point="burns the codicil",
        turn_type=turn_type,
        why_not_just="probate deadline is at dawn",
        resolved_set_id=resolved_set_id,
        setting="a dining room",
        cast_size=2,
        title=title,
        logline=logline,
        prompt=prompt,
    )


def make_feature_draft(
    title: str = "Long Winter",
    dramatic_engine: DramaticEngine = DramaticEngine.RELATIONSHIP_FAULTLINE,
    turn_type: TurnType = TurnType.COSTLY_SACRIFICE,
    resolved_set_id: str = "house_dining_room",
) -> FeatureSpineDraft:
    arenas = ["dinner", "transit_ride", "interrogation", "walk_and_talk", "contact_drama", "golden_hour_exterior"]
    sets = ["house_dining_room", "subway_car", "police_interrogation_room", "house_hallway_foyer", "locker_room", "front_porch_driveway"]
    seqs = [
        FeatureSequenceBeat(
            sequence_number=i + 1,
            arena_genre_id=arenas[i],
            set_id=sets[i],
            dramatic_engine=dramatic_engine,
            value_shift=f"Shift {i + 1}",
            sequence_title=f"Chapter {i + 1}",
            sequence_prompt=f"Standalone sequence {i + 1} premise with two characters and clear stakes.",
        )
        for i in range(6)
    ]
    return FeatureSpineDraft(
        dramatic_engine=dramatic_engine,
        protagonist_want="keep the family shipyard solvent",
        protagonist_need="admit the accident was shared",
        central_lie="money repairs betrayal",
        thematic_question="What do we owe the people who covered for us?",
        antagonistic_force="her younger brother demanding a public audit",
        midpoint_shift="the buyer demands a sworn affidavit implicating their father",
        climactic_choice="surrenders control of the yard to clear her brother",
        turn_type=turn_type,
        why_not_just="walking away triggers criminal receivership",
        resolved_set_id=resolved_set_id,
        cast_size=4,
        sequences=seqs,
        title=title,
        logline="Two siblings fight over a failing shipyard across six confrontations.",
        prompt="A six-sequence feature drama about loyalty, insolvency, and family truth.",
    )


def make_verdict(passed: bool) -> TriageVerdict:
    return TriageVerdict(
        genre_fit_reason="ok",
        genre_fit=True,
        producible_reason="ok",
        producible=passed,
        earned_turn_reason="ok",
        earned_turn=True,
        cliche_reason="ok",
        cliche_free=True,
        repair_instructions="" if passed else "make the action visible in the standing set",
    )


def write_fixture_data(data_dir: str, spark_count: int = 40, genre_id: str = GENRE) -> tuple[str, str]:
    sparks_dir = os.path.join(data_dir, "sparks")
    os.makedirs(sparks_dir, exist_ok=True)
    sparks = [
        {"spark_id": f"s{i:03d}", "text": f"fixture spark number {i} about an unpaid promise", "genre_relevance": 0.5}
        for i in range(spark_count)
    ]
    with open(os.path.join(sparks_dir, f"{genre_id}.json"), "w") as f:
        json.dump(sparks, f)
    archetypes_path = os.path.join(data_dir, "archetypes.json")
    with open(archetypes_path, "w") as f:
        json.dump(
            [
                {"name": n, "description": "", "examples": [], "compatible_genres": [genre_id]}
                for n in ("THE REUNION", "FISH OUT OF WATER", "REDEMPTION STORY")
            ],
            f,
        )
    return sparks_dir, archetypes_path


# ---------------------------------------------------------------------------

class TestSchemas(unittest.TestCase):
    def test_short_card_reasoning_fields_precede_answer_fields(self):
        fields = list(IdeaCardDraft.model_fields)
        for reasoning in ("dramatic_engine", "suspense_mode", "engine", "central_conflict", "visual_externalization", "turning_point", "why_not_just"):
            for answer in ("title", "logline", "prompt"):
                self.assertLess(fields.index(reasoning), fields.index(answer), f"{reasoning} must precede {answer}")

    def test_feature_spine_reasoning_fields_precede_answer_fields(self):
        fields = list(FeatureSpineDraft.model_fields)
        for reasoning in ("dramatic_engine", "protagonist_want", "protagonist_need", "central_lie", "midpoint_shift", "climactic_choice", "recurring_cast", "sequences"):
            for answer in ("title", "logline", "prompt"):
                self.assertLess(fields.index(reasoning), fields.index(answer), f"{reasoning} must precede {answer}")
        self.assertLess(fields.index("recurring_cast"), fields.index("sequences"))

    def test_critics_have_no_score_and_reason_precedes_verdict(self):
        for model in (TriageVerdict, SlateDiversityVerdict, SlateCloneGroup):
            fields = list(model.model_fields)
            self.assertFalse(any("score" in f or "rank" in f for f in fields), f"score/rank forbidden on {model.__name__}")

        t_fields = list(TriageVerdict.model_fields)
        for gate in ("genre_fit", "producible", "earned_turn", "anti_formula"):
            self.assertLess(t_fields.index(f"{gate}_reason"), t_fields.index(gate))
        self.assertLess(t_fields.index("cliche_reason"), t_fields.index("cliche_free"))

        v_fail = make_verdict(True).model_copy(update={"anti_formula": False, "anti_formula_reason": "4-minute relief timer"})
        self.assertFalse(v_fail.passed())
        self.assertIn("anti_formula: 4-minute relief timer", v_fail.failure_summary())

        c_fields = list(SlateCloneGroup.model_fields)
        self.assertLess(c_fields.index("plot_skeleton_reason"), c_fields.index("keep_card_number"))
        self.assertLess(c_fields.index("pivot_instructions"), c_fields.index("duplicate_card_numbers"))

    def test_idea_card_round_trips_both_short_and_feature_drafts(self):
        short_card = IdeaCard(
            fingerprint="fp1", genre_id="dinner", scale="short", title="T", prompt="P",
            category_tag="rel", draft=make_draft(), seed=make_seed(), persona="outsider",
            pitch="pitch", created_at="2026-11-11T00:00:00",
        )
        feat_card = IdeaCard(
            fingerprint="fp2", genre_id="dinner", scale="feature", title="Long Winter", prompt="FP",
            category_tag="rel", draft=make_feature_draft(), seed=make_seed(scale="feature"),
            persona="character_dramatist", pitch="feature pitch", created_at="2026-11-11T00:00:00",
        )
        self.assertIsInstance(IdeaCard.model_validate(short_card.model_dump(mode="json")).draft, IdeaCardDraft)
        self.assertIsInstance(IdeaCard.model_validate(feat_card.model_dump(mode="json")).draft, FeatureSpineDraft)


class TestGenreBriefAndAll27Genres(unittest.TestCase):
    def test_every_real_genre_renders_full_rules_and_loads_axes(self):
        dict_rule_genres = {"contact_drama", "family_ensemble", "golden_hour_exterior", "transit_ride", "walk_and_talk"}
        for genre_id in list_genre_ids():
            config = load_genre_config(genre_id)
            brief = genre_brief(config)
            self.assertIn("GENRE:", brief, genre_id)
            self.assertIn("RULES:", brief, genre_id)
            if genre_id in dict_rule_genres:
                # Regression: dict-shaped `rules` previously emitted bare keys (`- max_locations`) with no values.
                self.assertIn("max locations:", brief, genre_id)
                self.assertNotIn("\n- max_locations\n", brief, genre_id)
            # Regression: list-shaped `cinematic_tropes` previously crashed `load_axis_values` with AttributeError.
            axes = seeds.load_axis_values(genre_id)
            self.assertTrue(axes.set_ids, genre_id)
            self.assertIn(seeds.NEW_SET, axes.set_ids, genre_id)

    def test_curated_allowed_sets_all_exist_in_catalog_and_eliminate_mismatches(self):
        catalog_sets = read_json(STANDING_SETS_CATALOG_PATH, {}).get("sets", {})
        library = read_json(SEED_LIBRARY_PATH, {})
        for genre_id, set_list in library["allowed_sets"].items():
            for set_id in set_list:
                if set_id != seeds.NEW_SET:
                    self.assertIn(set_id, catalog_sets, f"Unknown set '{set_id}' in allowed_sets[{genre_id}]")

        interrogation_sets = set(seeds.load_axis_values("interrogation").set_ids)
        self.assertIn("police_interrogation_room", interrogation_sets)
        for bad in ("house_bathroom", "front_porch_driveway", "hotel_room"):
            self.assertNotIn(bad, interrogation_sets)

        exterior_sets = set(seeds.load_axis_values("golden_hour_exterior").set_ids)
        self.assertEqual(exterior_sets, {"front_porch_driveway", seeds.NEW_SET})

    def test_non_mystery_genre_brief_softens_alibi_gotcha_phrasing(self):
        config = load_genre_config("interrogation")
        mystery_brief = genre_brief(config, DramaticEngine.EPISTEMIC_REVERSAL)
        drama_brief = genre_brief(config, DramaticEngine.MORAL_DILEMMA)
        self.assertIn("role: solving_clue", mystery_brief)
        self.assertIn("role: hero", drama_brief)
        for boilerplate in ("rehearsed alibi", "unopened manila", "sealed evidence bag"):
            self.assertNotIn(boilerplate, drama_brief.lower())

        dep_brief = genre_brief(load_genre_config("deposition"), DramaticEngine.MORAL_DILEMMA)
        self.assertNotIn("perjury trap", dep_brief.lower())
        self.assertNotIn("fair play:", dep_brief.lower())

        ext_config = load_genre_config("golden_hour_exterior")
        ext_drama = genre_brief(ext_config, DramaticEngine.RELATIONSHIP_FAULTLINE)
        self.assertIn("no forensic 'gotcha' puzzle required", ext_drama)


class TestBuildData(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.source = os.path.join(self.tmp, "source")
        os.makedirs(self.source)
        unique = [f"a lighthouse keeper finds message number {i} in the lamp" for i in range(46)]
        unique += [
            "Sherlock solves a case at dinner tonight",
            "too short",
            "A  LIGHTHOUSE keeper finds message number 1 in the lamp",
            "armies of robots destroy every city on earth",
            "narrate a breakup in four sentences only",
        ]
        with open(os.path.join(self.source, "concepts.json"), "w") as f:
            json.dump({"all": unique, "unique": unique}, f)
        with open(os.path.join(self.source, "45_story_archetypes.json"), "w") as f:
            json.dump(
                [
                    {"Name": "THE WHODUNIT", "Description": "d", "Examples": []},
                    {"Name": "THE ROAD TRIP", "Description": "d", "Examples": []},
                ],
                f,
            )
        self.archetypes_path = os.path.join(self.tmp, "data", "archetypes.json")
        self.patches = [
            mock.patch.object(build_data, "ARCHETYPES_PATH", self.archetypes_path),
            mock.patch.object(build_data, "MIN_SPARKS_PER_GENRE", 5),
            mock.patch.object(build_data, "SHORTLIST_SIZES", (20, 60)),
            mock.patch.object(build_data, "EMBED_BATCH", 10),
            mock.patch.object(build_data, "EMBED_BATCHES_PER_MINUTE", 60_000),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.tmp)

    @staticmethod
    def fake_structured(system, prompt, schema):
        if schema is build_data.SparkTagBatch:
            tags = []
            for number, text in re.findall(r"^(\d+)\. (.*)$", prompt, flags=re.MULTILINE):
                tags.append(
                    build_data.SparkTag(
                        spark_number=int(number),
                        is_writing_exercise="sentences only" in text,
                        references_existing_ip="Sherlock" in text,
                        fits_micro_format=True,
                        requires_mass_spectacle="armies" in text,
                    )
                )
            return build_data.SparkTagBatch(tags=tags)
        if schema is build_data.ArchetypeCompatibilityBatch:
            return build_data.ArchetypeCompatibilityBatch(
                verdicts=[
                    build_data.ArchetypeCompatibility(archetype_name="THE WHODUNIT", reason="r", compatible=True),
                    build_data.ArchetypeCompatibility(archetype_name="THE ROAD TRIP", reason="r", compatible=False),
                ]
            )
        raise AssertionError(schema)

    def run_build(self):
        return build_data.build(
            self.source,
            genre_ids=[GENRE],
            cache_dir=os.path.join(self.tmp, "cache"),
            sparks_dir=os.path.join(self.tmp, "data", "sparks"),
            embed=CountingEmbedder(),
            structured=self.fake_structured,
        )

    def test_prefilter_drops_short_and_normalized_duplicates(self):
        raw = ["too short", "A  LIGHTHOUSE keeper finds it", "a lighthouse keeper finds it", 7]
        self.assertEqual(build_data.prefilter_sparks(raw), ["A LIGHTHOUSE keeper finds it"])

    def test_build_filters_ip_and_spectacle_and_is_reproducible(self):
        manifest = self.run_build()
        sparks_path = os.path.join(self.tmp, "data", "sparks", f"{GENRE}.json")
        sparks = read_json(sparks_path, [])
        texts = [s["text"] for s in sparks]
        self.assertTrue(texts)
        self.assertFalse(any("Sherlock" in t or "armies" in t or "sentences only" in t for t in texts))
        self.assertEqual(len(texts), len(set(texts)))
        self.assertEqual(manifest["counts"][GENRE], len(sparks))

        second = self.run_build()
        self.assertEqual(read_json(sparks_path, []), sparks)
        self.assertEqual(
            {k: v for k, v in second.items() if k != "built_at"},
            {k: v for k, v in manifest.items() if k != "built_at"},
        )

    def test_build_preserves_hand_edited_archetypes(self):
        self.run_build()
        edited = read_json(self.archetypes_path, [])
        edited[1]["compatible_genres"] = [GENRE]
        with open(self.archetypes_path, "w") as f:
            json.dump(edited, f)
        self.run_build()
        self.assertEqual(read_json(self.archetypes_path, [])[1]["compatible_genres"], [GENRE])


class TestSeeds(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        sparks_dir, archetypes_path = write_fixture_data(self.tmp)
        self.patches = [
            mock.patch.object(seeds, "SPARKS_DIR", sparks_dir),
            mock.patch.object(seeds, "ARCHETYPES_PATH", archetypes_path),
        ]
        for p in self.patches:
            p.start()
        self.axes = seeds.load_axis_values(GENRE)

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.tmp)

    def test_same_seed_same_tuples(self):
        self.assertEqual(seeds.sample_seeds(GENRE, 8, 42, self.axes), seeds.sample_seeds(GENRE, 8, 42, self.axes))
        self.assertNotEqual(seeds.sample_seeds(GENRE, 8, 42, self.axes), seeds.sample_seeds(GENRE, 8, 43, self.axes))

    def test_every_axis_value_used_before_repeat(self):
        count = len(self.axes.tone_registers)
        tuples = seeds.sample_seeds(GENRE, count, 1, self.axes)
        self.assertEqual({t.tone_register for t in tuples}, set(self.axes.tone_registers))

        drama_tuples = seeds.sample_seeds(
            GENRE, len(self.axes.human_stakes), 1, self.axes, engine_override=DramaticEngine.MORAL_DILEMMA
        )
        self.assertEqual(len({t.human_stake for t in drama_tuples}), len(self.axes.human_stakes))
        self.assertTrue(all(t.mechanism_family == "" and t.collision_domain == "" for t in drama_tuples))

        mystery_tuples = seeds.sample_seeds(
            GENRE, len(self.axes.irony_types), 1, self.axes, engine_override=DramaticEngine.EPISTEMIC_REVERSAL
        )
        self.assertEqual(len({t.irony_type for t in mystery_tuples}), len(self.axes.irony_types))
        self.assertTrue(all(t.relational_dynamic == "" and t.human_stake == "" for t in mystery_tuples))

        suspense_tuples = seeds.sample_seeds(GENRE, len(self.axes.suspense_modes), 1, self.axes)
        self.assertEqual({t.suspense_mode for t in suspense_tuples}, {m.value for m in SuspenseMode})

    def test_selection_history_upweights_preferred_engine_while_preserving_all(self):
        log_path = os.path.join(self.tmp, "selection_log.jsonl")
        with open(log_path, "w", encoding="utf-8") as f:
            f.write(json.dumps({"action": "selected", "dramatic_engine": "moral_dilemma"}) + "\n")
            f.write(json.dumps({"action": "selected", "dramatic_engine": "moral_dilemma"}) + "\n")
            f.write(json.dumps({"action": "rejected", "dramatic_engine": "epistemic_reversal"}) + "\n")
        base = [DramaticEngine.MORAL_DILEMMA, DramaticEngine.EPISTEMIC_REVERSAL]
        weighted = seeds.apply_history_engine_weights(base, log_path)
        self.assertEqual(weighted.count(DramaticEngine.MORAL_DILEMMA), 3)
        self.assertEqual(weighted.count(DramaticEngine.EPISTEMIC_REVERSAL), 1)

    def test_used_sparks_partial_keys_and_full_names_excluded(self):
        first = seeds.sample_seeds(GENRE, 4, 9, self.axes)
        used_sparks = {t.premise_spark_id for t in first}
        used_keys = {t.partial_key() for t in first}
        used_names = {n for t in first for n in t.character_names}
        second = seeds.sample_seeds(
            GENRE, 4, 9, self.axes,
            used_partial_keys=used_keys, used_spark_ids=used_sparks, used_full_names=used_names,
        )
        self.assertFalse(used_sparks & {t.premise_spark_id for t in second})
        self.assertFalse(used_keys & {t.partial_key() for t in second})
        self.assertFalse(used_names & {n for t in second for n in t.character_names})

    def test_names_do_not_affect_fingerprint(self):
        t = seeds.sample_seeds(GENRE, 1, 4, self.axes)[0]
        renamed = t.model_copy(update={"character_names": ("Other Person",)})
        self.assertEqual(t.partial_key(), renamed.partial_key())

    def test_genre_coherent_tones_and_batch_wide_surname_distinctness(self):
        write_fixture_data(self.tmp, genre_id="interrogation")
        inter_axes = seeds.load_axis_values("interrogation")
        self.assertNotIn("farce", inter_axes.tone_registers)
        self.assertNotIn("bittersweet_romance", inter_axes.tone_registers)
        self.assertNotIn("romance", inter_axes.story_genres)

        overridden = seeds.sample_seeds("interrogation", 2, 11, inter_axes, story_genre_override="scifi")
        self.assertTrue(all(t.story_genre == "scifi" for t in overridden))

        batch = seeds.sample_seeds("interrogation", 5, 11, inter_axes)
        all_names = [n for t in batch for n in t.character_names]
        givens = [n.split()[0] for n in all_names]
        surnames = [n.split()[1] for n in all_names]
        self.assertEqual(len(givens), len(set(givens)))
        self.assertEqual(len(surnames), len(set(surnames)))

    def test_fallback_set_matching_handles_list_tropes_and_exterior_flag(self):
        catalog = {
            "office": {"compatible_archetypes": ["office_desk_2p"], "lighting_preset": "daylight_interior", "summary": "Interior office"},
            "bath": {"compatible_archetypes": ["threshold_2p"], "lighting_preset": "warm_interior", "summary": "Residential bathroom"},
            "yard": {"compatible_archetypes": ["bench_park_2p"], "lighting_preset": "exterior_golden_hour", "summary": "Front exterior yard"},
        }
        int_cfg = {"cinematic_tropes": {"supported": [{"compatible_archetypes": ["office_desk_2p", "threshold_2p"]}]}}
        self.assertEqual(seeds.genre_set_ids(int_cfg, catalog), ["office", seeds.NEW_SET])

        ext_cfg = {
            "cinematic_tropes": ["Natural daylight"],
            "capability_profile": {"set_and_lighting_constraints": {"exterior_daylight": True}},
        }
        self.assertEqual(seeds.genre_set_ids(ext_cfg, catalog), ["yard", seeds.NEW_SET])


class TestNovelty(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cache_path = os.path.join(self.tmp, "cache.json")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def make_filter(self, embedder, corpus=(), known=()):
        return NoveltyFilter(EmbeddingCache(self.cache_path, embed=embedder), list(corpus), set(known))

    def test_duplicate_fingerprint_rejected(self):
        novelty = self.make_filter(CountingEmbedder())
        seed = make_seed()
        self.assertTrue(novelty.check(make_draft(prompt="p1"), seed).accepted)
        verdict = novelty.check(make_draft(prompt="p2", logline="other"), make_seed(spark_text="another spark"))
        self.assertFalse(verdict.accepted)
        self.assertEqual(verdict.reason, "duplicate_fingerprint")

    def test_spark_restatement_rejected_but_transformation_kept(self):
        spark = "a dog's barking demands silence"
        embedder = CountingEmbedder(aliases={"A dog barks until silence is demanded.": spark})
        novelty = self.make_filter(embedder)
        restated = novelty.check(make_draft(logline="A dog barks until silence is demanded."), make_seed(spark_text=spark))
        self.assertFalse(restated.accepted)
        self.assertTrue(restated.reason.startswith("restates_spark"))
        transformed = novelty.check(make_draft(logline="Two brothers decide who keeps the family dog."), make_seed(spark_text=spark))
        self.assertTrue(transformed.accepted)

    def test_released_idea_does_not_block_its_own_repair(self):
        embedder = CountingEmbedder(aliases={"repaired premise": "original premise"})
        novelty = self.make_filter(embedder)
        seed = make_seed()
        original = novelty.check(make_draft(prompt="original premise"), seed)
        self.assertTrue(original.accepted)
        novelty.release(original.fingerprint)
        repaired = novelty.check(make_draft(prompt="repaired premise", logline="a new logline"), seed)
        self.assertTrue(repaired.accepted, repaired.reason)


class TestRoomAndPersonas(unittest.TestCase):
    def test_non_mystery_prompt_forbids_gotcha_and_omits_forensic_soup(self):
        matrix = [{"genre_id": GENRE, "title": "The Watering Can", "category_tag": "Time", "prompt": "SECRET FULL PROMPT TEXT"}]
        captured = []

        async def fake_generate(system, prompt):
            captured.append((system, prompt))
            return "A human drama pitch."

        drama_seed = make_seed(
            dramatic_engine=DramaticEngine.RELATIONSHIP_FAULTLINE,
            relational_dynamic="estranged parent and adult child",
            human_stake="protecting pride forfeits reconciliation",
            set_id="house_dining_room",
        )
        pitches, declined = asyncio.run(
            room.generate_pitches(
                [drama_seed],
                "GENRE CONTEXT MARKER",
                room.existing_ideas_negative_space(matrix, GENRE),
                ["evil twin"],
                {"house_dining_room": {"summary": "Formal dining room"}},
                persona_ids=["character_dramatist"],
                generate=fake_generate,
            )
        )
        system, prompt = captured[0]
        self.assertIn("THE CHARACTER DRAMATIST", system)
        self.assertIn("RELATIONSHIP FAULT-LINE", system)
        self.assertIn("Do NOT invent a murder/theft alibi", system)
        self.assertIn("estranged parent and adult child", prompt)
        self.assertNotIn("beekeeper", prompt)
        self.assertNotIn("SECRET FULL PROMPT TEXT", prompt)
        self.assertIn("house_dining_room", prompt)
        self.assertEqual(len(pitches), 1)
        self.assertEqual(declined, [])

    def test_mystery_prompt_includes_epistemic_engine_and_mechanism(self):
        captured = []

        async def fake_generate(system, prompt):
            captured.append((system, prompt))
            return "Punched-up pitch." if len(captured) == 2 else "First-draft pitch."

        mystery_seed = make_seed(
            dramatic_engine=DramaticEngine.EPISTEMIC_REVERSAL,
            suspense_mode=SuspenseMode.DRAMATIC_IRONY_OPEN_CARDS.value,
        )
        pitches, _ = asyncio.run(
            room.generate_pitches([mystery_seed], "CTX", "(none)", [], {}, persona_ids=["ironist"], generate=fake_generate)
        )
        self.assertEqual(len(captured), 2)
        system, prompt = captured[0]
        self.assertIn("EPISTEMIC REVERSAL", system)
        self.assertIn("widescreen (16:9)", system)
        self.assertIn("botany", prompt)
        self.assertIn("dramatic_irony_open_cards", prompt)
        self.assertIn("Hitchcock open-cards irony", prompt)
        self.assertEqual(pitches[0].text, "Punched-up pitch.")

        # Opt-out (--no-punchup) runs single-turn
        single_captured = []

        async def single_gen(s, p):
            single_captured.append((s, p))
            return "Single-turn pitch."

        asyncio.run(
            room.generate_pitches([mystery_seed], "CTX", "(none)", [], {}, persona_ids=["ironist"], punch_up=False, generate=single_gen)
        )
        self.assertEqual(len(single_captured), 1)


class TestCriticAndWriterHandshake(unittest.TestCase):
    def test_triage_fails_deterministically_on_standing_set_or_engine_drift(self):
        seed = make_seed(dramatic_engine=DramaticEngine.MORAL_DILEMMA, set_id="police_interrogation_room")
        wrong_set_draft = make_draft(
            dramatic_engine=DramaticEngine.MORAL_DILEMMA,
            resolved_set_id="hotel_room",
        )
        verdict = critic.triage(
            wrong_set_draft,
            "CTX",
            {},
            [],
            seed=seed,
            catalog_sets={"police_interrogation_room": {"summary": "Stark concrete box"}},
            structured=lambda s, p, schema: make_verdict(True),
        )
        self.assertFalse(verdict.producible)
        self.assertIn("police_interrogation_room", verdict.producible_reason)

        wrong_engine_draft = make_draft(
            dramatic_engine=DramaticEngine.EPISTEMIC_REVERSAL,
            resolved_set_id="police_interrogation_room",
        )
        verdict2 = critic.triage(
            wrong_engine_draft,
            "CTX",
            {},
            [],
            seed=seed,
            catalog_sets={"police_interrogation_room": {"summary": "Stark concrete box"}},
            structured=lambda s, p, schema: make_verdict(True),
        )
        self.assertFalse(verdict2.genre_fit)
        self.assertIn("moral_dilemma", verdict2.genre_fit_reason)

    def test_writer_genre_prompts_honor_story_engine_header_without_breaking_whodunits(self):
        cfg = load_genre_config("interrogation")
        # Default (no header) preserves full whodunit forensic additions
        default_causal = genre_prompts.get_causal_gate_prompt("interrogation", cfg)
        self.assertIn("Fair-Play Clue Placement", default_causal)
        self.assertNotIn("ACTIVE DRAMATIC ENGINE OVERRIDE", default_causal)

        # Non-mystery header switches architect, causal gate, and logic critic away from forensic gotchas
        drama_premise = "[STORY ENGINE: moral_dilemma | MOVIE GENRE: scifi | TONE: taut_thriller]\n\nTwo officers..."
        self.assertEqual(genre_prompts.extract_story_engine(drama_premise), "moral_dilemma")
        arch = genre_prompts.get_genre_architect_prompt("interrogation", cfg, "sets", premise=drama_premise)
        causal = genre_prompts.get_causal_gate_prompt("interrogation", cfg, premise=drama_premise)
        logic = genre_prompts.get_logic_critic_prompt("interrogation", cfg, premise=drama_premise)
        self.assertIn("ACTIVE DRAMATIC ENGINE OVERRIDE: GENERAL HUMAN DRAMA (moral_dilemma)", arch)
        self.assertNotIn("Fair-Play Clue Placement", causal)
        self.assertIn("Earned Setup & Payoff", causal)
        self.assertNotIn("Crime Scene Presence Plausibility", logic)
        self.assertIn("Earned Dramatic Plant & Payoff", logic)


class TestRunRoundAndFeatureScale(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.ideas_dir = os.path.join(self.tmp, "ideas")
        sparks_dir, archetypes_path = write_fixture_data(os.path.join(self.tmp, "data"), genre_id="dinner")
        self.patches = [
            mock.patch.object(seeds, "SPARKS_DIR", sparks_dir),
            mock.patch.object(seeds, "ARCHETYPES_PATH", archetypes_path),
        ]
        for p in self.patches:
            p.start()
        self.slate_calls = 0

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.tmp)

    def make_deps(self, trigger_slate_clone: bool = False) -> ideate.Dependencies:
        async def fake_prose(system, prompt):
            spark = re.search(r'Premise spark \(loose provocation\): "(.*)"', prompt).group(1)
            return f"PITCH FOR: {spark}"

        def fake_structured(system, prompt, schema):
            if schema is IdeaCardDraft:
                spark = re.search(r"PITCH FOR: (.*)", prompt).group(1)
                number = int(re.search(r"number (\d+)", spark).group(1))
                engine = DramaticEngine(re.search(r"DRAMATIC ENGINE: ([a-z_]+)", prompt).group(1))
                set_id = re.search(r"LOCATION SET ID: ([a-z0-9_]+)", prompt).group(1)
                pivoted = "PIVOT PLOT SKELETON" in prompt
                repaired = "A reviewer flagged issues" in prompt and not pivoted
                turn = list(TurnType)[(number + (3 if pivoted else 0)) % len(TurnType)]
                label = " (pivoted)" if pivoted else (" (repaired)" if repaired else "")
                return make_draft(
                    title=f"Idea {number}{label}",
                    logline=f"logline {number} {pivoted} {repaired}",
                    prompt=f"premise {number} {pivoted} {repaired}",
                    dramatic_engine=engine,
                    turn_type=turn,
                    resolved_set_id=set_id,
                )
            if schema is FeatureSpineDraft:
                spark = re.search(r"PITCH FOR: (.*)", prompt).group(1)
                number = int(re.search(r"number (\d+)", spark).group(1))
                engine = DramaticEngine(re.search(r"DRAMATIC ENGINE: ([a-z_]+)", prompt).group(1))
                set_id = re.search(r"LOCATION SET ID: ([a-z0-9_]+)", prompt).group(1)
                turn = list(TurnType)[number % len(TurnType)]
                return make_feature_draft(
                    title=f"Feature {number}",
                    dramatic_engine=engine,
                    turn_type=turn,
                    resolved_set_id=set_id,
                ).model_copy(update={"logline": f"feature logline {number}", "prompt": f"feature overview {number}"})
            if schema is TriageVerdict:
                card = json.loads(prompt.split("IDEA CARD:\n", 1)[1])
                title = card["title"]
                m = re.search(r"(?:Idea|Feature) (\d+)", title)
                number = int(m.group(1))
                if number % 5 == 0 and "Feature" not in title:
                    return make_verdict(False)  # persistent failure -> dropped
                if number % 5 == 1 and "(repaired)" not in title and "Feature" not in title:
                    return make_verdict(False)  # fails once -> passes after repair
                return make_verdict(True)
            if schema is SlateDiversityVerdict:
                self.slate_calls += 1
                if trigger_slate_clone and self.slate_calls == 1:
                    return SlateDiversityVerdict(
                        structural_summary="Cards 1 and 2 share skeleton",
                        clone_groups=[
                            SlateCloneGroup(
                                plot_skeleton_reason="same heirloom secret skeleton",
                                pivot_instructions="shift card 2 to an open negotiation with no hidden secret",
                                keep_card_number=1,
                                duplicate_card_numbers=[2],
                            )
                        ],
                    )
                return SlateDiversityVerdict(structural_summary="all distinct", clone_groups=[])
            raise AssertionError(schema)

        return ideate.Dependencies(generate_prose=fake_prose, structured=fake_structured, embed=CountingEmbedder())

    def test_short_round_repairs_triage_pivots_slate_clones_and_exports_set_id(self):
        result = ideate.run_round(
            "dinner", 6, 5, ideas_dir=self.ideas_dir,
            engine_override=DramaticEngine.RELATIONSHIP_FAULTLINE,
            story_genre_override="dark_comedy",
            deps=self.make_deps(trigger_slate_clone=True),
        )
        titles = [c.title for c in result.survivors]
        self.assertTrue(any("(repaired)" in t for t in titles))
        self.assertTrue(any("(pivoted)" in t for t in titles))

        pool = ideate.IdeaPool(self.ideas_dir)
        # Pick a survivor with a concrete catalog set_id so we verify --set-id export
        with_set = [i for i, c in enumerate(result.survivors, start=1) if c.draft.resolved_set_id != seeds.NEW_SET]
        pick_num = with_set[0]
        written = ideate.apply_selection(pool, list(result.survivors), [pick_num], "selected", self.ideas_dir)
        self.assertEqual(len(written), 1)
        with open(written[0]) as f:
            text = f.read()
        self.assertIn("[STORY ENGINE: relationship_faultline | MOVIE GENRE: dark_comedy", text)
        cmd = ideate.writer_command("dinner", written[0], result.survivors[pick_num - 1].draft.resolved_set_id)
        self.assertIn(f"--set-id {result.survivors[pick_num - 1].draft.resolved_set_id}", cmd)

    def test_feature_scale_generates_sequences_and_exports_chapter_prompts(self):
        import main as writer_main
        from schemas import StoryOutline

        deps = self.make_deps()
        orig_structured = deps.structured

        def structured_with_bible(system, prompt, schema):
            res = orig_structured(system, prompt, schema)
            if isinstance(res, FeatureSpineDraft):
                cast = [
                    FeatureCastMember(
                        char_id="@HANNAH_LIN",
                        name="Hannah Lin",
                        role="protagonist",
                        dna_summary="Late 30s naval architect, navy wool pea coat, brass calipers in pocket.",
                        voice_hint="Clipped, dry, deflects emotion into engineering figures.",
                        arc_summary="Stops hiding behind solvency math.",
                    )
                ]
                seqs = [
                    s.model_copy(update={
                        "entering_state": f"Entering state {s.sequence_number}",
                        "exiting_state_delta": f"Delta after chapter {s.sequence_number}",
                        "carryover_props": ["$SHIPYARD_LEDGER"],
                    })
                    for s in res.sequences
                ]
                return res.model_copy(update={"recurring_cast": cast, "sequences": seqs})
            return res

        deps.structured = structured_with_bible
        result = ideate.run_round(
            "dinner", 3, 12, ideas_dir=self.ideas_dir, scale="feature",
            engine_override=DramaticEngine.MORAL_DILEMMA,
            deps=deps,
        )
        self.assertEqual(len(result.survivors), 3)
        pool = ideate.IdeaPool(self.ideas_dir)
        written = ideate.apply_selection(pool, list(result.survivors), [1], "selected", self.ideas_dir)
        self.assertEqual(len(written), 6)
        self.assertTrue(any(p.endswith("_seq01_dinner.txt") for p in written))
        with open(written[0]) as f:
            seq1_txt = f.read()
        with open(written[1]) as f:
            seq2_txt = f.read()
        self.assertIn("FEATURE SEQUENCE 1/6", seq1_txt)
        self.assertIn("STORY ENGINE: moral_dilemma", seq1_txt)
        self.assertIn("[FEATURE BIBLE:", seq1_txt)
        self.assertIn("PRIOR SEQUENCE HANDOFF: Delta after chapter 1", seq2_txt)
        self.assertIn("CARRYOVER PROPS: $SHIPYARD_LEDGER", seq2_txt)

        # Verify main.py ingests [FEATURE BIBLE: ...] and locks recurring character ID, DNA, and voice
        bible, ctx_block = writer_main.load_feature_bible_from_prompt(seq2_txt)
        self.assertIsNotNone(bible)
        self.assertIn("@HANNAH_LIN", ctx_block)
        fixture_outline_path = os.path.join(WRITER_DIR, "fixtures", "second_bell_outline.json")
        with open(fixture_outline_path, "r", encoding="utf-8") as fo:
            dummy_outline = StoryOutline.model_validate_json(fo.read())
        dummy_outline.characters[0].name = "@HANNAH"
        dummy_outline.characters[0].dna = "Generic coat"
        dummy_outline.characters[0].voice = ""
        writer_main.apply_feature_bible_locks(dummy_outline, bible)
        self.assertEqual(dummy_outline.characters[0].name, "@HANNAH_LIN")
        self.assertIn("brass calipers", dummy_outline.characters[0].dna)
        self.assertIn("Clipped, dry", dummy_outline.characters[0].voice_profile)

    def test_slate_diversity_pivot_allows_mystery_to_drama_shift_when_engine_unlocked(self):
        write_fixture_data(os.path.join(self.tmp, "data"), genre_id="one_room_mystery")
        slate_calls = 0

        async def fake_prose(system, prompt):
            spark = re.search(r'Premise spark \(loose provocation\): "(.*)"', prompt).group(1)
            return f"PITCH FOR: {spark}"

        def fake_structured(system, prompt, schema):
            nonlocal slate_calls
            if schema is IdeaCardDraft:
                spark = re.search(r"PITCH FOR: (.*)", prompt).group(1)
                number = int(re.search(r"number (\d+)", spark).group(1))
                engine = DramaticEngine(re.search(r"DRAMATIC ENGINE: ([a-z_]+)", prompt).group(1))
                set_id = re.search(r"LOCATION SET ID: ([a-z0-9_]+)", prompt).group(1)
                pivoted = "PIVOT PLOT SKELETON" in prompt
                if pivoted and "IMPORTANT: Keep dramatic_engine=" not in prompt:
                    engine = DramaticEngine.MORAL_DILEMMA
                return make_draft(
                    title=f"Annex {number}{' (pivoted)' if pivoted else ''}",
                    logline=f"annex logline {number} {pivoted}",
                    prompt=f"annex premise {number} {pivoted}",
                    dramatic_engine=engine,
                    turn_type=TurnType.MORAL_INVERSION if pivoted else TurnType.SELF_INCRIMINATION,
                    resolved_set_id=set_id,
                )
            if schema is TriageVerdict:
                return make_verdict(True)
            if schema is SlateDiversityVerdict:
                slate_calls += 1
                if slate_calls == 1:
                    return SlateDiversityVerdict(
                        structural_summary="duplicate mystery trap",
                        clone_groups=[
                            SlateCloneGroup(
                                plot_skeleton_reason="both cards use identical forensic trap",
                                pivot_instructions="shift duplicate to a moral_dilemma leverage standoff",
                                keep_card_number=1,
                                duplicate_card_numbers=[2],
                            )
                        ],
                    )
                return SlateDiversityVerdict(structural_summary="distinct", clone_groups=[])
            raise AssertionError(schema)

        deps = ideate.Dependencies(generate_prose=fake_prose, structured=fake_structured, embed=CountingEmbedder())
        result = ideate.run_round("one_room_mystery", 3, 7, ideas_dir=self.ideas_dir, deps=deps)
        pivoted_cards = [c for c in result.survivors if "(pivoted)" in c.title]
        self.assertEqual(len(pivoted_cards), 1)
        self.assertEqual(pivoted_cards[0].draft.dramatic_engine, DramaticEngine.MORAL_DILEMMA)
        self.assertEqual(pivoted_cards[0].seed.dramatic_engine, DramaticEngine.MORAL_DILEMMA)
        self.assertEqual(len(result.dropped), 0)

    def test_dry_run_cli_makes_no_llm_calls(self):
        def forbidden(*args, **kwargs):
            raise AssertionError("LLM called during --dry-run")

        with mock.patch.object(llm, "generate_structured", forbidden), \
                mock.patch.object(llm, "embed_texts", forbidden), \
                mock.patch.object(llm, "generate_prose", forbidden):
            code = ideate.main([
                "--genre", "dinner", "--scale", "feature", "--engine", "moral_dilemma",
                "--story-genre", "scifi", "--dry-run", "--seed", "3", "--count", "2", "--ideas-dir", self.ideas_dir,
            ])
        self.assertEqual(code, 0)

    def test_agent_config_sets_explicit_max_output_tokens(self):
        import agent_config
        from google.antigravity.types import AgentBehavior, CustomSystemInstructions, ThinkingLevel

        cfg = agent_config.create_agent_config(api_key="test-key", system_instructions="pitch")
        self.assertEqual(cfg.model.endpoint.options.max_output_tokens, 65536)
        self.assertIsInstance(cfg.system_instructions, CustomSystemInstructions)
        self.assertEqual(cfg.system_instructions.text, "pitch")
        self.assertFalse(cfg.capabilities.enable_subagents)
        self.assertEqual(cfg.capabilities.agent_behavior, AgentBehavior.MINIMAL)
        self.assertEqual(cfg.workspaces, [])

        # Explicit caller thinking_level must take precedence over GEMINI_THINKING_LEVEL=high in .env
        with mock.patch.dict(os.environ, {"GEMINI_THINKING_LEVEL": "high"}):
            low_cfg = agent_config.create_agent_config(
                api_key="test-key",
                system_instructions="punchup",
                thinking_level=ThinkingLevel.LOW,
            )
            self.assertEqual(low_cfg.model.endpoint.options.thinking_level, ThinkingLevel.LOW)
            med_cfg = agent_config.create_agent_config(
                api_key="test-key",
                system_instructions="pitch",
                thinking_level=ThinkingLevel.MEDIUM,
            )
            self.assertEqual(med_cfg.model.endpoint.options.thinking_level, ThinkingLevel.MEDIUM)

    def test_room_passes_capped_thinking_levels_to_prose_generator(self):
        calls: list[tuple[str | None, str | None]] = []

        async def level_aware_gen(
            system: str,
            prompt: str,
            *,
            thinking_level: str | None = None,
            model: str | None = None,
        ) -> str:
            calls.append((thinking_level, model))
            return "Punched pitch." if len(calls) == 2 else "Initial pitch."

        seed = make_seed()
        with mock.patch.dict(os.environ, {"GEMINI_THINKING_MODEL": "gemini-4-neon", "GEMINI_MODEL": "gemini-helium"}):
            pitches, _ = asyncio.run(
                room.generate_pitches([seed], "CTX", "(none)", [], {}, persona_ids=["comedian"], generate=level_aware_gen)
            )
        self.assertEqual(room.MAX_CONCURRENT_PITCHES, 4)
        self.assertEqual(len(pitches), 1)
        self.assertEqual(calls, [("low", "gemini-4-neon"), ("low", "gemini-helium")])

    def test_generate_prose_uses_direct_genai_recovers_max_tokens_and_503_failover(self):
        from types import SimpleNamespace
        from google.genai import errors as genai_errors, types as genai_types

        recorded_calls: list[tuple[str, genai_types.GenerateContentConfig, str]] = []

        class FakeModels:
            async def generate_content(self, *, model, contents, config):
                recorded_calls.append((model, config, contents))
                if len(recorded_calls) == 1:
                    # Simulate MAX_TOKENS truncation on attempt 1
                    cand = SimpleNamespace(finish_reason=genai_types.FinishReason.MAX_TOKENS)
                    return SimpleNamespace(text="truncated...", candidates=[cand])
                cand = SimpleNamespace(finish_reason=genai_types.FinishReason.STOP)
                return SimpleNamespace(text="Complete 220-word pitch.", candidates=[cand])

        class FakeAio:
            models = FakeModels()
            async def __aenter__(self):
                return self
            async def __aexit__(self, *exc):
                return False

        with mock.patch.dict(os.environ, {
            "GEMINI_API_KEY": "test-key",
            "GEMINI_THINKING_MODEL": "gemini-4-neon",
            "GEMINI_MODEL": "gemini-helium",
        }), mock.patch("google.genai.Client", return_value=SimpleNamespace(aio=FakeAio())):
            out = asyncio.run(llm.generate_prose("SYS", "USER PROMPT", thinking_level="medium"))
        self.assertEqual(out, "Complete 220-word pitch.")
        self.assertEqual(len(recorded_calls), 2)
        self.assertEqual(recorded_calls[0][0], "gemini-4-neon")
        self.assertEqual(recorded_calls[0][1].max_output_tokens, 65536)
        self.assertEqual(recorded_calls[1][1].thinking_config.thinking_level, genai_types.ThinkingLevel.LOW)
        self.assertIn("Keep internal reasoning brief", recorded_calls[1][2])

        # Sustained 503 on thinking_model falls back to workhorse_model after retries
        failover_models: list[str] = []

        class OverloadModels:
            async def generate_content(self, *, model, contents, config):
                failover_models.append(model)
                if model == "gemini-4-neon":
                    raise genai_errors.ServerError(503, {"error": {"message": "high demand", "status": "UNAVAILABLE"}})
                cand = SimpleNamespace(finish_reason=genai_types.FinishReason.STOP)
                return SimpleNamespace(text="Fallback workhorse pitch.", candidates=[cand])

        class OverloadAio:
            models = OverloadModels()
            async def __aenter__(self):
                return self
            async def __aexit__(self, *exc):
                return False

        async def fast_sleep(_delay: float) -> None:
            return None

        with mock.patch.dict(os.environ, {
            "GEMINI_API_KEY": "test-key",
            "GEMINI_THINKING_MODEL": "gemini-4-neon",
            "GEMINI_MODEL": "gemini-helium",
        }), mock.patch("google.genai.Client", return_value=SimpleNamespace(aio=OverloadAio())), \
                mock.patch.object(asyncio, "sleep", fast_sleep):
            fallback_out = asyncio.run(llm.generate_prose("SYS", "USER PROMPT"))
        self.assertEqual(fallback_out, "Fallback workhorse pitch.")
        self.assertIn("gemini-4-neon", failover_models)
        self.assertEqual(failover_models[-1], "gemini-helium")

    def test_interrupt_propagates_without_retry_or_pending_tasks_and_exits_130(self):
        import time
        from types import SimpleNamespace

        prose_calls = 0

        class SigintModels:
            async def generate_content(self, **kwargs):
                nonlocal prose_calls
                prose_calls += 1
                raise RuntimeError("Harness process exited with code -2.")

        class SigintAio:
            models = SigintModels()
            async def __aenter__(self):
                return self
            async def __aexit__(self, *exc):
                return False

        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}), \
                mock.patch("google.genai.Client", return_value=SimpleNamespace(aio=SigintAio())):
            with self.assertRaises(asyncio.CancelledError):
                asyncio.run(llm.generate_prose("SYS", "USER PROMPT"))
        # Zero retries on SIGINT / cancellation
        self.assertEqual(prose_calls, 1)

        # Sibling in-flight tasks are cancelled immediately without waiting for slow 10s sleep
        seen_sparks: list[str] = []

        async def sigint_prose(system: str, prompt: str, **kwargs) -> str:
            seen_sparks.append(prompt)
            if len(seen_sparks) == 1:
                raise RuntimeError("Harness process exited with code -2.")
            await asyncio.sleep(10)
            return "never"

        seeds_batch = [make_seed(spark_id="s1"), make_seed(spark_id="s2")]
        t0 = time.monotonic()
        with self.assertRaises(asyncio.CancelledError):
            asyncio.run(room.generate_pitches(seeds_batch, "CTX", "(none)", [], {}, generate=sigint_prose))
        self.assertLess(time.monotonic() - t0, 1.0)

        with mock.patch.object(ideate, "run_round", side_effect=KeyboardInterrupt()):
            rc = ideate.main(["--genre", "dinner", "--count", "2", "--seed", "1", "--ideas-dir", self.ideas_dir])
        self.assertEqual(rc, 130)

    def test_genai_client_singleton_is_thread_safe_against_premature_gc_close(self):
        import concurrent.futures
        import time
        from types import SimpleNamespace
        from pydantic import BaseModel

        class DummyOut(BaseModel):
            ok: bool = True

        init_calls = 0

        class FakeModels:
            def __init__(self, state: dict):
                self._state = state

            def generate_content(self, **kwargs):
                time.sleep(0.04)
                if self._state["closed"]:
                    raise RuntimeError("Cannot send a request, as the client has been closed.")
                return SimpleNamespace(parsed=DummyOut(ok=True), text='{"ok": true}')

        class FakeClient:
            def __init__(self, *, api_key: str):
                nonlocal init_calls
                init_calls += 1
                time.sleep(0.02)
                self._state = {"closed": False}
                # Mirrors google-genai 3.2.0: Models holds _api_client state, NOT a back-reference to Client
                self.models = FakeModels(self._state)

            def close(self):
                self._state["closed"] = True

            def __del__(self):
                self.close()

        old_client = llm._client
        llm._client = None
        try:
            with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}), \
                    mock.patch("google.genai.Client", FakeClient):
                with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                    futures = [
                        pool.submit(llm.generate_structured, "SYS", "PROMPT", DummyOut)
                        for _ in range(4)
                    ]
                    results = [f.result() for f in futures]
            self.assertEqual(len(results), 4)
            self.assertEqual(init_calls, 1)
        finally:
            llm._client = old_client

    def test_ensure_genai_models_built_compiles_deferred_schemas_for_concurrent_t_schema(self):
        import concurrent.futures
        import threading
        from google.genai import _transformers, types

        old_built = llm._models_built
        llm._models_built = False
        try:
            llm._ensure_genai_models_built()
            for model_cls in (
                types.Schema,
                types.ThinkingConfig,
                types.GenerateContentConfig,
                types.GenerateContentResponse,
            ):
                self.assertTrue(getattr(model_cls, "__pydantic_complete__", False))

            barrier = threading.Barrier(4)

            def validate_schema(_idx):
                barrier.wait()
                schema = _transformers.t_schema(None, IdeaCardDraft)
                return schema.title

            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                titles = list(pool.map(validate_schema, range(4)))
            self.assertEqual(titles, ["IdeaCardDraft"] * 4)
        finally:
            llm._models_built = old_built

    def test_fast_model_minimal_thinking_and_flex_tier_in_ideation(self):
        from types import SimpleNamespace
        from google.genai import types as genai_types

        recorded = []

        class FakeModels:
            def generate_content(self, *, model, contents, config):
                recorded.append((model, config))
                return SimpleNamespace(
                    parsed=make_draft(
                        title="Test",
                        logline="A test.",
                        prompt="A test prompt.",
                    ),
                    text="{}",
                    usage_metadata=None,
                )

        old_client = llm._client
        llm._client = SimpleNamespace(models=FakeModels())
        try:
            with mock.patch.dict(os.environ, {
                "GEMINI_FAST_MODEL": "gemini-helium",
                "GEMINI_SERVICE_TIER": "flex",
            }):
                out = llm.generate_structured("SYS", "PROMPT", IdeaCardDraft)
            self.assertEqual(out.title, "Test")
            self.assertEqual(recorded[0][0], "gemini-helium")
            self.assertEqual(recorded[0][1].thinking_config.thinking_level, genai_types.ThinkingLevel.MINIMAL)
            self.assertEqual(recorded[0][1].service_tier, genai_types.ServiceTier.FLEX)
        finally:
            llm._client = old_client

    def test_generate_prose_drops_flex_on_attempt_3_and_fails_over_when_thinking_model_passed(self):
        from types import SimpleNamespace
        from google.genai import errors as genai_errors, types as genai_types

        calls: list[tuple[str, genai_types.ServiceTier | None]] = []

        class FlexOverloadModels:
            async def generate_content(self, *, model, contents, config):
                calls.append((model, getattr(config, "service_tier", None)))
                if model == "gemini-4-neon":
                    raise genai_errors.ServerError(503, {"error": {"message": "high demand", "status": "UNAVAILABLE"}})
                if len(calls) < 5:
                    raise genai_errors.ServerError(503, {"error": {"message": "flex busy", "status": "UNAVAILABLE"}})
                cand = SimpleNamespace(finish_reason=genai_types.FinishReason.STOP)
                return SimpleNamespace(text="Recovered pitch.", candidates=[cand], usage_metadata=None)

        class FlexAio:
            models = FlexOverloadModels()
            async def __aenter__(self):
                return self
            async def __aexit__(self, *exc):
                return False

        async def fast_sleep(_delay: float) -> None:
            return None

        with mock.patch.dict(os.environ, {
            "GEMINI_API_KEY": "test-key",
            "GEMINI_THINKING_MODEL": "gemini-4-neon",
            "GEMINI_MODEL": "gemini-helium",
            "GEMINI_SERVICE_TIER": "flex",
        }), mock.patch("google.genai.Client", return_value=SimpleNamespace(aio=FlexAio())), \
                mock.patch.object(asyncio, "sleep", fast_sleep):
            out = asyncio.run(llm.generate_prose("SYS", "USER PROMPT", model="gemini-4-neon"))

        self.assertEqual(out, "Recovered pitch.")
        self.assertEqual(
            calls,
            [
                ("gemini-4-neon", genai_types.ServiceTier.FLEX),
                ("gemini-4-neon", genai_types.ServiceTier.FLEX),
                ("gemini-4-neon", None),
                ("gemini-helium", genai_types.ServiceTier.FLEX),
                ("gemini-helium", genai_types.ServiceTier.FLEX),
            ],
        )

    def test_ideation_disables_cache_writes_only_on_gemini4(self):
        from types import SimpleNamespace
        from google.genai import types as genai_types

        struct_calls = []
        prose_calls = []

        class FakeSyncModels:
            def generate_content(self, *, model, contents, config):
                struct_calls.append((model, config))
                return SimpleNamespace(
                    parsed=make_draft(title="Test", logline="A test.", prompt="Prompt."),
                    text="{}",
                    usage_metadata=None,
                )

        class FakeAsyncModels:
            async def generate_content(self, *, model, contents, config):
                prose_calls.append((model, config))
                cand = SimpleNamespace(finish_reason=genai_types.FinishReason.STOP)
                return SimpleNamespace(text="Pitch prose.", candidates=[cand], usage_metadata=None)

        class FakeAio:
            models = FakeAsyncModels()
            async def __aenter__(self):
                return self
            async def __aexit__(self, *exc):
                return False

        old_client = llm._client
        llm._client = SimpleNamespace(models=FakeSyncModels())
        try:
            with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "test-key", "GEMINI_SERVICE_TIER": "flex"}):
                llm.generate_structured("SYS", "PROMPT", IdeaCardDraft, model="gemini-helium")
                llm.generate_structured("SYS", "PROMPT", IdeaCardDraft, model="gemini-helium")

            with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}), \
                    mock.patch("google.genai.Client", return_value=SimpleNamespace(aio=FakeAio())):
                asyncio.run(llm.generate_prose("SYS", "PROMPT", model="gemini-4-neon"))
                asyncio.run(llm.generate_prose("SYS", "PROMPT", model="gemini-3.8-flash"))

            self.assertEqual(struct_calls[0][1].http_options.timeout, 600_000)
            self.assertEqual(struct_calls[0][1].http_options.extra_body, {"cacheControl": {"mode": "OFF"}})
            self.assertEqual(struct_calls[1][1].http_options.timeout, 600_000)
            self.assertIsNone(struct_calls[1][1].http_options.extra_body)

            self.assertEqual(prose_calls[0][1].http_options.extra_body, {"cacheControl": {"mode": "OFF"}})
            self.assertIsNone(prose_calls[1][1].http_options.extra_body)

            from agent_config import ThinkingLevel as AgentThinkingLevel, resolve_thinking_level

            self.assertEqual(
                resolve_thinking_level(AgentThinkingLevel.MINIMAL, model_name="gemini-helium"),
                AgentThinkingLevel.MINIMAL,
            )
            self.assertEqual(
                resolve_thinking_level(AgentThinkingLevel.MINIMAL, model_name="gemini-helium"),
                AgentThinkingLevel.LOW,
            )
        finally:
            llm._client = old_client


if __name__ == "__main__":
    unittest.main()
