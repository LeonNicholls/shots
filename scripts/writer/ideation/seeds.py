"""Stage 1 — deterministic, stratified seed sampler (no LLM).

Every axis is a shuffled cycle; tuple i takes the i-th element of each cycle,
so every axis value appears once before any value repeats. Same seed + same
pool state → same tuples. Reads only files inside ideation/ and the writer's
own genre/fixture/catalog files — never the external source drive.
"""

import json
import os
import random
from dataclasses import dataclass

from idea_schemas import DramaticEngine, ScaleMode, SeedTuple, SuspenseMode
from storage import (
    ARCHETYPES_PATH,
    SEED_LIBRARY_PATH,
    SPARKS_DIR,
    STANDING_SETS_CATALOG_PATH,
    STORY_MATRIX_PATH,
    load_genre_config,
    read_json,
)

NEW_SET = "new_set"
NAMES_PER_SEED = 5  # >= max cast of ensemble genres; the pitch uses only as many as it needs


@dataclass(frozen=True)
class AxisValues:
    dramatic_engines: list[DramaticEngine]
    story_genres: list[str]
    relational_dynamics: list[str]
    human_stakes: list[str]
    mechanism_families: list[str]
    irony_types: list[str]
    collision_domains: list[str]
    tone_registers: list[str]
    set_ids: list[str]
    sparks: list[dict]
    archetypes: list[str]
    given_names: list[str]
    surnames: list[str]
    suspense_modes: list[str] = None  # type: ignore[assignment]


def _is_exterior_set(spec: dict) -> bool:
    preset = str(spec.get("lighting_preset") or "").lower()
    summary = str(spec.get("summary") or "").lower()
    return "exterior" in preset or "front exterior" in summary or "outdoor" in summary


def genre_set_ids(
    genre_config: dict,
    catalog_sets: dict,
    genre_id: str | None = None,
    allowed_sets_map: dict[str, list[str]] | None = None,
) -> list[str]:
    """Return valid standing sets for a genre, plus `new_set`.

    1. Uses curated `allowed_sets[genre_id]` when defined in `seed_library.json` (prevents broad
       archetypes like `threshold_2p` from matching `house_bathroom` onto `interrogation`).
    2. Otherwise handles both `dict` and `list` shapes of `cinematic_tropes`, filtering by
       `exterior_daylight` compatibility and ignoring catch-all `threshold_2p` when specific
       archetypes are present.
    """
    resolved_id = genre_id or genre_config.get("genre_id")
    if allowed_sets_map and resolved_id in allowed_sets_map:
        curated = [s for s in allowed_sets_map[resolved_id] if s in catalog_sets and s != NEW_SET]
        return curated + [NEW_SET]

    exterior_only = bool(
        genre_config.get("capability_profile", {})
        .get("set_and_lighting_constraints", {})
        .get("exterior_daylight")
    )
    tropes = genre_config.get("cinematic_tropes")
    wanted: set[str] = set()
    if isinstance(tropes, dict):
        for trope in tropes.get("supported", []):
            if isinstance(trope, dict):
                wanted.update(trope.get("compatible_archetypes", []))

    specific = wanted - {"threshold_2p"}
    effective_wanted = specific or wanted

    matching: list[str] = []
    for set_id, spec in sorted(catalog_sets.items()):
        is_ext = _is_exterior_set(spec)
        if exterior_only != is_ext:
            continue
        if effective_wanted and not effective_wanted.intersection(spec.get("compatible_archetypes", [])):
            continue
        matching.append(set_id)
    return matching + [NEW_SET]


def load_axis_values(genre_id: str) -> AxisValues:
    genre_config = load_genre_config(genre_id)
    library = read_json(SEED_LIBRARY_PATH, None)
    if library is None:
        raise FileNotFoundError(f"Seed library missing: {SEED_LIBRARY_PATH}")

    sparks = read_json(os.path.join(SPARKS_DIR, f"{genre_id}.json"), None)
    if not sparks:
        raise FileNotFoundError(
            f"No spark data for '{genre_id}' in {SPARKS_DIR}. Run build_data.py --source-dir <dir> first."
        )
    archetypes = [a["name"] for a in read_json(ARCHETYPES_PATH, []) if genre_id in a.get("compatible_genres", [])]
    if not archetypes:
        raise FileNotFoundError(f"No archetypes compatible with '{genre_id}' in {ARCHETYPES_PATH}. Run build_data.py first.")

    story_matrix = read_json(STORY_MATRIX_PATH, [])
    genre_tags = sorted({s["category_tag"] for s in story_matrix if s["genre_id"] == genre_id and s.get("category_tag")})
    catalog_sets = read_json(STANDING_SETS_CATALOG_PATH, {}).get("sets", {})

    engine_cycles = library.get("genre_engine_cycles", {})
    raw_engines = engine_cycles.get(genre_id) or engine_cycles.get("_default") or [e.value for e in DramaticEngine]
    dramatic_engines = [DramaticEngine(e) for e in raw_engines]

    story_genre_map = library.get("genre_story_genres", {})
    story_genres = list(story_genre_map.get(genre_id) or story_genre_map.get("_default") or library["story_genres"])

    tone_map = library.get("genre_tone_registers", {})
    tone_registers = list(tone_map.get(genre_id) or tone_map.get("_default") or library["tone_registers"])
    suspense_modes = list(library.get("suspense_modes") or [m.value for m in SuspenseMode])

    return AxisValues(
        dramatic_engines=dramatic_engines,
        story_genres=story_genres,
        relational_dynamics=list(library["relational_dynamics"]),
        human_stakes=list(library["human_stakes"]),
        mechanism_families=genre_tags + list(library["extra_mechanism_families"]),
        irony_types=list(library["irony_types"]),
        collision_domains=list(library["collision_domains"]),
        tone_registers=tone_registers,
        set_ids=genre_set_ids(genre_config, catalog_sets, genre_id=genre_id, allowed_sets_map=library.get("allowed_sets")),
        sparks=sparks,
        archetypes=archetypes,
        given_names=list(library["given_names"]),
        surnames=list(library["surnames"]),
        suspense_modes=suspense_modes,
    )


def apply_history_engine_weights(
    base_engines: list[DramaticEngine],
    selection_log_path: str,
) -> list[DramaticEngine]:
    """Boosts dramatic engines with positive net human selection history while keeping every base engine represented."""
    if not selection_log_path or not os.path.isfile(selection_log_path):
        return list(base_engines)
    net_by_engine: dict[str, int] = {}
    try:
        with open(selection_log_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                eng = rec.get("dramatic_engine")
                act = rec.get("action")
                if eng and act in ("selected", "rejected"):
                    net_by_engine[eng] = net_by_engine.get(eng, 0) + (1 if act == "selected" else -1)
    except (OSError, json.JSONDecodeError):
        return list(base_engines)

    weighted = list(base_engines)
    seen: set[DramaticEngine] = set()
    for eng in base_engines:
        if eng in seen:
            continue
        seen.add(eng)
        bonus = max(0, min(2, net_by_engine.get(eng.value, 0)))
        weighted.extend([eng] * bonus)
    return weighted


def _cycle(values: list, rng: random.Random, count: int) -> list:
    """Shuffled repeating cycle of length `count`; each full pass is reshuffled."""
    out: list = []
    while len(out) < count:
        block = list(values)
        rng.shuffle(block)
        out.extend(block)
    return out[:count]


def _sample_distinct_names(
    given_names: list[str],
    surnames: list[str],
    count: int,
    rng: random.Random,
    used_full_names: set[str],
) -> list[tuple[str, ...]]:
    """Sample `NAMES_PER_SEED` distinct-given/distinct-surname full names per tuple, cycling across the batch."""
    taken_full = set(used_full_names)
    given_stream = _cycle(given_names, rng, count * NAMES_PER_SEED * 2)
    surname_stream = _cycle(surnames, rng, count * NAMES_PER_SEED * 2)
    g_idx = 0
    s_idx = 0
    batches: list[tuple[str, ...]] = []
    for _ in range(count):
        chosen: list[str] = []
        used_g: set[str] = set()
        used_s: set[str] = set()
        attempts = 0
        while len(chosen) < NAMES_PER_SEED and attempts < len(given_names) * len(surnames):
            g = given_stream[g_idx % len(given_stream)]
            s = surname_stream[s_idx % len(surname_stream)]
            g_idx += 1
            s_idx += 1
            attempts += 1
            if g in used_g or s in used_s:
                continue
            full = f"{g} {s}"
            if full in taken_full and attempts < len(given_names):
                s_idx += 1
                continue
            chosen.append(full)
            used_g.add(g)
            used_s.add(s)
            taken_full.add(full)
        batches.append(tuple(chosen))
    return batches


def sample_seeds(
    genre_id: str,
    count: int,
    seed: int,
    axis_values: AxisValues,
    used_partial_keys: set[tuple] = frozenset(),
    used_spark_ids: set[str] = frozenset(),
    used_full_names: set[str] = frozenset(),
    scale: ScaleMode = "short",
    engine_override: DramaticEngine | None = None,
    story_genre_override: str | None = None,
    selection_log_path: str | None = None,
) -> list[SeedTuple]:
    """Sample `count` seed tuples. Sparks are drawn without replacement from unused sparks.

    Human-drama engines receive `(relational_dynamic, human_stake)` without forensic/artisan soup;
    `epistemic_reversal` receives `(mechanism_family, irony_type, collision_domain)`.
    """
    if count < 1:
        raise ValueError("count must be >= 1")
    rng = random.Random(f"{genre_id}:{scale}:{seed}")

    engine_pool = (
        apply_history_engine_weights(axis_values.dramatic_engines, selection_log_path)
        if selection_log_path
        else axis_values.dramatic_engines
    )
    engines = [engine_override] * count if engine_override else _cycle(engine_pool, rng, count)
    story_genres = [story_genre_override] * count if story_genre_override else _cycle(axis_values.story_genres, rng, count)
    relations = _cycle(axis_values.relational_dynamics, rng, count)
    stakes = _cycle(axis_values.human_stakes, rng, count)
    mechanisms = _cycle(axis_values.mechanism_families, rng, count)
    ironies = _cycle(axis_values.irony_types, rng, count)
    domains = _cycle(axis_values.collision_domains, rng, count)
    tones = _cycle(axis_values.tone_registers, rng, count)
    sets = _cycle(axis_values.set_ids, rng, count)
    suspense_pool = axis_values.suspense_modes or [m.value for m in SuspenseMode]
    suspense_modes = _cycle(suspense_pool, rng, count)
    archetype_order = list(axis_values.archetypes)
    rng.shuffle(archetype_order)

    available_sparks = sorted(
        (s for s in axis_values.sparks if s["spark_id"] not in used_spark_ids), key=lambda s: s["spark_id"]
    )
    if len(available_sparks) < count:
        raise ValueError(
            f"Only {len(available_sparks)} unused sparks left for '{genre_id}' (need {count}). Rebuild data or lower --count."
        )
    sparks = rng.sample(available_sparks, count)
    names = _sample_distinct_names(axis_values.given_names, axis_values.surnames, count, rng, used_full_names)

    taken_keys = set(used_partial_keys)
    tuples: list[SeedTuple] = []
    for i in range(count):
        engine = engines[i]
        is_mystery = engine == DramaticEngine.EPISTEMIC_REVERSAL
        chosen = None
        for offset in range(len(archetype_order)):
            archetype = archetype_order[(i + offset) % len(archetype_order)]
            candidate = SeedTuple(
                genre_id=genre_id,
                scale=scale,
                dramatic_engine=engine,
                story_genre=story_genres[i],
                relational_dynamic="" if is_mystery else relations[i],
                human_stake="" if is_mystery else stakes[i],
                mechanism_family=mechanisms[i] if is_mystery else "",
                irony_type=ironies[i] if is_mystery else "",
                collision_domain=domains[i] if is_mystery else "",
                suspense_mode=suspense_modes[i],
                tone_register=tones[i],
                set_id=sets[i],
                premise_spark_id=sparks[i]["spark_id"],
                premise_spark_text=sparks[i]["text"],
                archetype_graft=archetype,
                character_names=names[i],
            )
            if chosen is None:
                chosen = candidate
            if candidate.partial_key() not in taken_keys:
                chosen = candidate
                break
        taken_keys.add(chosen.partial_key())
        tuples.append(chosen)
    return tuples


def format_seed(seed_tuple: SeedTuple) -> str:
    return json.dumps(seed_tuple.model_dump(), indent=2, ensure_ascii=False)
