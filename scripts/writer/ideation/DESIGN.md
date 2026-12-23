# Design Doc: Story Idea Generator (`ideation/ideate.py`)

|               |                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| ------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Status**    | Implemented v2.1 — Multi-Engine Widescreen Drama, Suspense Modes, Showrunner Punch-Up & Stateful Feature Bibles (Nov 2026)                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| **Location**  | `scripts/writer/ideation/` (code + data), `scripts/writer/ideas/` (output)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| **Consumers** | `scripts/writer/main.py` via `--prompt-file` and `--set-id`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| **Models**    | Default Gemini (`GEMINI_THINKING_MODEL` Turn 1 pitches with `GEMINI_MODEL` failover, `GEMINI_FAST_MODEL`/`GEMINI_MODEL` punch-up/conversion/triage/diversity, `gemini-embedding-001` @ 256 dims); also supports Local RTX 4090 Ollama (`--provider ollama`, serialized concurrency=1, `qwen4:35b-a3b-q4_K_M`, local `/api/embed` `embeddinggemma-2` + hash fallback) and Ollama Cloud (`--provider ollama-cloud`, e.g. `kimi-k3.1-pro:cloud` / `mistral-large-4:cloud` / `deepseek-v4.1-flash:cloud`) via `--thinking-model`, `--model`, `--fast-model`, `--embedding-model`. |

---

## 1. Summary

`ideate.py` generates original, varied, entertaining, _producible_ 16:9 widescreen movie premises across both **short films (`<10 min`, `--scale short`)** and **feature-length sequence spines (`~90 min`, `--scale feature`)**, then lets a human choose which to develop. Each chosen premise is exported to `scripts/writer/ideas/selected/` (either a single `.txt` prompt for a short, or a `feature_<genre>_<slug>.json` spine + `<slug>_feature_bible.json` continuity lock + 6–8 standalone chapter `.txt` prompts for a feature) with ready-to-run `main.py --genre <id> [--set-id <set>] --prompt-file <file>` commands.

## 2. Problem

The writer turns a premise into a validated NSS screenplay, but premises originally came from hand-written entries in `genres/STORY_IDEAS.md` (296 ideas, heavily weighted toward 1-room forensic mysteries) or free-text prompts. Asking an LLM for ideas—or forcing every arena through a puzzle-mystery schema—runs into well-documented failure modes:

| Finding                                                                                                                                                                                          | Source                                               | Consequence for an idea generator                                                                                                                                                                                                                                         |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Using AI to **generate** ideas makes them more alike; using it only to help **select** keeps them as varied as human-only work.                                                                  | Boussioux, Doshi, Hauser & Hosanagar, _MIT SMR_ 2026 | Generate many options and leave the choice to a human.                                                                                                                                                                                                                    |
| AI fiction can be identified from **story structure** alone, even after surface style is removed.                                                                                                | StoryScope 2026                                      | Rewording ideas doesn't make them different. Variety has to come from the dramatic engine and turn structure, plus a slate-level skeleton check.                                                                                                                          |
| Forcing human arenas (`dinner`, `interrogation`, `family_ensemble`) through forensic `mechanism_family + TwistType` schemas collapses every pitch into a _Columbo_ "physical-prop alibi gotcha". | Internal v1 post-mortem                              | Separate `epistemic_reversal` (whodunits) from 4 human-centered dramatic engines (`moral_dilemma`, `relationship_faultline`, `pressure_escalation`, `worldview_collision`), and feed only 4 coherent dramatic seeds per pitch instead of 8 orthogonal puzzle constraints. |
| LLM judges did not correlate with expert judges on creativity.                                                                                                                                   | TTCW, CHI 2024                                       | Never let an LLM rank or score ideas by how entertaining they are. Critics enforce pass/fail craft & diversity invariants only.                                                                                                                                           |
| All model families share the same habits (cliché, over-explaining, no subtext) and swap one cliché for another.                                                                                  | LAMP, CHI 2025                                       | Use explicit trope bans and capped repair loops, not open-ended polishing.                                                                                                                                                                                                |
| Writing the story as prose first and converting it to a format afterwards beats generating the format directly. In the schema, reasoning fields should come before answer fields.                | DSR 2025; Castillo 2024                              | Pitches are freeform prose; a separate schema-constrained call structures them with reasoning fields ordered first.                                                                                                                                                       |
| Specialized agents with distinct roles outperform one generalist.                                                                                                                                | Agents' Room 2025; HoLLMwood 2024                    | Use a 7-voice "writers' room" spanning character drama, thriller suspense, comedy, irony, outsider empathy, domain realism, and genre craft.                                                                                                                              |

## 3. Goals and non-goals

**Goals**

- G1. Produce ideas that differ in **dramatic engine and plot skeleton**, not just profession or prop wording, across human drama, thriller, comedy, romance, sci-fi, horror, and mystery.
- G2. Produce only ideas the pipeline can film: faithful to curated standing sets (`allowed_sets`), cast/part limits, and visible physical action (`visual_externalization`) in frame.
- G3. Scale cleanly from `<10 min` single-arena shorts (`IdeaCardDraft`) to `~90 min` multi-sequence feature films (`FeatureSpineDraft` with 6–8 filmable NSS sequence chapters).
- G4. Keep a human in charge of selection, and log choices as preference data.
- G5. Make runs reproducible and safe to repeat: the same seed gives the same ingredients, and repeated or interrupted runs never duplicate pool entries.
- G6. Hand off cleanly to `scripts/writer/main.py`—preserving 100% backward compatibility for mystery prompts while relaxing forensic coroner/alibi mandates when a `[STORY ENGINE: ...]` header signals a non-mystery human drama.

**Non-goals**

- Ranking ideas or scoring how entertaining they are.
- Changing how seeds are sampled based on logged preferences (logged only for now).
- Writing selected ideas back into `STORY_IDEAS.md`.

## 4. Architecture

```mermaid
flowchart TD
    subgraph Build["Stage 0: one-time build (build_data.py)"]
        S1["concepts.json (146k one-line premises)"] --> B1["pre-filter, embed, rank by genre, LLM-tag"]
        S2["45_story_archetypes.json"] --> B2["LLM genre-compatibility judgment"]
        B1 --> D1["data/sparks/genre.json + MANIFEST.json"]
        B2 --> D2["data/archetypes.json"]
    end

    subgraph Run["Per run (ideate.py)"]
        A["1. Seed Sampler (engine, human/mystery axes, curated set, names)"] --> P["2. Writers' Room (7 personas, engine craft rules)"]
        P --> C["3. Card Converter (IdeaCardDraft | FeatureSpineDraft)"]
        C --> N["4. Novelty Filter (fingerprint + restatement + semantic)"]
        N --> T["5. Triage Critic (pass/fail + deterministic set/engine checks)"]
        T -- "failed, attempt 1" --> R["repair: reconvert with failure reasons"]
        R --> N
        T -- passed --> D["5.5 Slate Diversity Critic (intra-batch plot-skeleton clones)"]
        D -- "clone detected, attempt 1" --> RP["pivot repair: reconvert duplicate onto new dramatic structure"]
        RP --> N
        D -- distinct --> H["6. Human Selection"]
    end

    D1 --> A
    D2 --> A
    H --> O1["ideas/selected/*.txt (+ feature_*.json)"]
    H --> O2["ideas/selection_log.jsonl"]
    O1 --> W["main.py --genre <id> --set-id <set> --prompt-file"]
```

### Module map

| Module              | Responsibility                                                                                                                                                                |
| ------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ideate.py`         | CLI (`--scale`, `--engine`, `--story-genre`), round orchestration (`run_round`), `IdeaPool`, selection & feature export                                                       |
| `seeds.py`          | Stage 1: stratified, reproducible seed sampling; curated `allowed_sets`; per-genre engine/tone/story-genre coherence; batch-wide name cycling                                 |
| `personas.py`       | 7 persona voices plus `SHORT_CRAFT_RULES`, `FEATURE_CRAFT_RULES`, and `ENGINE_CRAFT_RULES`                                                                                    |
| `room.py`           | Stage 2: concurrent persona pitch generation using 4 coherent dramatic seeds                                                                                                  |
| `critic.py`         | Stage 3 (`convert_pitch` for short/feature), Stage 5 (`triage` + deterministic set/engine drift checks), Stage 5.5 (`audit_slate_diversity`)                                  |
| `novelty.py`        | Stage 4: structural fingerprint, spark-restatement, and semantic checks; `EmbeddingCache`                                                                                     |
| `idea_schemas.py`   | Pydantic models: `DramaticEngine`, `TurnType`, `SeedTuple`, `IdeaCardDraft`, `FeatureSequenceBeat`, `FeatureSpineDraft`, `TriageVerdict`, `SlateDiversityVerdict`, `IdeaCard` |
| `llm.py`            | Network boundary: prose, structured output, embeddings, exponential backoff with jitter                                                                                       |
| `storage.py`        | Paths, atomic JSON writes, genre config loading, engine-aware `genre_brief` supporting both `genre.json` schemas                                                              |
| `build_data.py`     | Stage 0 one-time spark & archetype build                                                                                                                                      |
| `seed_library.json` | Curated human stakes, relational dynamics, per-genre engines/tones/story genres, `allowed_sets`, mystery mechanisms/ironies, names, banned tropes                             |

## 5. Stage 0: Data build (`build_data.py`)

Runs once by hand; reads external sources and writes versioned subsets into `ideation/data/`. **The runtime tool never reads the source drive.**

| Step       | Method                                                                                                                               | Result                                                     |
| ---------- | ------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------- |
| Pre-filter | Drop entries under 4 words; exact dedupe after normalizing case and whitespace                                                       | 146,234 → 146,108 sparks                                   |
| Embed      | 1,462 batches of 100, stored as float32 files, paced to 150 batches/min                                                              | Cached in `data/.build_cache/<sha256[:12]>/` (git-ignored) |
| Rank       | Cosine similarity to the **centroid of the genre's example premises** in `STORY_IDEAS.md`; top 600 per genre                         | 7,917 unique shortlisted sparks                            |
| Tag        | Structured LLM call per 100 sparks (`is_writing_exercise`, `references_existing_ip`, `fits_micro_format`, `requires_mass_spectacle`) | 1,720 writing exercises and 65 IP references removed       |
| Write      | Up to 300 sparks per genre + `MANIFEST.json`                                                                                         | 7,976 sparks across 27 genres (minimum 241)                |
| Archetypes | Structured judgment per genre across 45 story archetypes                                                                             | `archetypes.json`, 15–31 archetypes per genre              |

## 6. Data model

### Dramatic Engines & Turn Types

- **`DramaticEngine` (5 engines)**:
  - `moral_dilemma` — two irreconcilable values or loyalties collide; choosing one costs the other.
  - `relationship_faultline` — an unspoken history, sacrifice, or resentment cracks open between people who matter to each other.
  - `pressure_escalation` — an urgent ticking situation or compounding mistake forces irreversible choices in real time.
  - `worldview_collision` — two incompatible codes of honor, class realities, or philosophies collide over one concrete decision.
  - `epistemic_reversal` — an investigation, mystery, or deception turns on discovering what actually happened (whodunit / puzzle).
- **`TurnType` (16 closed categories)**:
  - _Human / Dramatic_: `sacrifice`, `betrayal`, `reconciliation`, `value_choice`, `role_reversal`, `power_flip`, `confession`, `secret_alliance`, `tragic_compromise`, `comic_escalation`, `grace_under_fire`
  - _Epistemic / Mystery_: `alibi_inversion`, `self_incrimination`, `hidden_accomplice`, `moral_inversion`, `expertise_trap`

### Core Schemas

```mermaid
classDiagram
    class SeedTuple {
        genre_id
        scale: short | feature
        dramatic_engine: DramaticEngine
        story_genre
        relational_dynamic
        human_stake
        mechanism_family
        irony_type
        collision_domain
        tone_register
        set_id
        premise_spark_id
        premise_spark_text
        archetype_graft
        character_names
        partial_key()
    }
    class IdeaCardDraft {
        dramatic_engine: DramaticEngine
        story_genre
        engine
        central_conflict
        visual_externalization
        turning_point
        turn_type: TurnType
        why_not_just
        setting
        resolved_set_id
        cast_size
        title
        logline
        prompt
    }
    class FeatureSpineDraft {
        dramatic_engine: DramaticEngine
        story_genre
        protagonist_want
        protagonist_need
        central_lie
        engine
        midpoint_shift
        climactic_choice
        turn_type: TurnType
        why_not_just
        resolved_set_id
        cast_size
        sequences: list~FeatureSequenceBeat~
        title
        logline
        prompt
    }
    class TriageVerdict {
        genre_fit_reason
        genre_fit
        producible_reason
        producible
        earned_turn_reason
        earned_turn
        cliche_reason
        cliche_free
        repair_instructions
        passed()
    }
    class SlateDiversityVerdict {
        clone_groups: list~SlateCloneGroup~
    }
    class IdeaCard {
        fingerprint
        genre_id
        scale
        title
        prompt
        category_tag
        persona
        pitch
        status
        created_at
    }
    IdeaCard --> SeedTuple : seed
    IdeaCard --> IdeaCardDraft : draft (short)
    IdeaCard --> FeatureSpineDraft : draft (feature)
```

- **Field order is deliberate and tested.** Reasoning fields (`dramatic_engine`, `engine`, `central_conflict`, `visual_externalization`, `turning_point`, `why_not_just` on shorts; `protagonist_want`, `protagonist_need`, `central_lie`, `midpoint_shift`, `climactic_choice`, `sequences` on features) strictly precede `title`, `logline`, and `prompt`. In `TriageVerdict` and `SlateCloneGroup`, reasoning fields strictly precede boolean/card-number fields.
- **Zero entertainment scores or rankings.** Neither `TriageVerdict` nor `SlateDiversityVerdict` contains any score or rank field (enforced by unit test).
- **Structural fingerprint:**
  - Non-mystery engines: `scale | genre_id | dramatic_engine | relational_dynamic | human_stake | set_id | archetype_graft | turn_type`
  - `epistemic_reversal`: `scale | genre_id | epistemic_reversal | mechanism_family | irony_type | set_id | archetype_graft | turn_type`

## 7. Per-run pipeline

### 7.1 Stage 1: Seed Sampler (`seeds.py`)

Deterministic (`random.Random(f"{genre_id}:{scale}:{seed}")`), zero LLM calls. Every axis uses a shuffled repeating cycle so every value is sampled before repeating:

| Axis                            | Source                                                                                                                                                                                                                                                                                                                                         |
| ------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `dramatic_engine`               | Per-arena weights in `seed_library.json` (e.g., `interrogation` and `deposition` balance 50% `epistemic_reversal` with 50% human-drama engines; `dinner`, `family_ensemble`, `golden_hour_exterior`, `contact_drama`, etc. default to human-drama engines; `one_room_mystery` retains mystery + dilemma/pressure). Overridable via `--engine`. |
| `story_genre` & `tone_register` | Genre-coherent lists in `seed_library.json` (`genre_story_genres`, `genre_tone_registers`) so institutional arenas don't accidentally pair `crime` with `farce` or `bittersweet_romance` unless `--story-genre` overrides it.                                                                                                                  |
| Human Drama Seeds               | `relational_dynamic` (28 grounded human relationships) + `human_stake` (20 emotional/moral ironies) when `dramatic_engine != epistemic_reversal`.                                                                                                                                                                                              |
| Mystery Seeds                   | `mechanism_family` + `irony_type` + `collision_domain` _only_ when `dramatic_engine == epistemic_reversal`.                                                                                                                                                                                                                                    |
| `set_id`                        | Curated `allowed_sets` per genre in `seed_library.json` (verified against the 52 sets in `blender/standing_sets_catalog.json`), eliminating archetype-overlap mismatches like assigning `house_bathroom` to `interrogation`. Fallback matching handles both `genre.json` schemas and respects `exterior_daylight`.                             |
| `premise_spark`                 | Sampled without replacement from `data/sparks/<genre>.json`, excluding `spark_id`s already in `pool.json`.                                                                                                                                                                                                                                     |
| `archetype_graft`               | Compatible story archetype rotated to avoid existing partial keys.                                                                                                                                                                                                                                                                             |
| `character_names`               | 5 full names per tuple; given names and surnames cycle without repetition across the **entire batch**, and exclude full names already in `pool.json`.                                                                                                                                                                                          |

### 7.2 Stage 2: Writers' Room (`room.py`, `personas.py`)

Seeds are dealt round-robin across **7 personas**:

1. `character_dramatist` (Lonergan / Asghar Farhadi — subtext, loyalty, mutual rightness)
2. `outsider` (Kelly Reichardt / Hirokazu Kore-eda — ordinary dignity, tenderness)
3. `thriller_architect` (Tony Gilroy / Hitchcock — institutional pressure, ticking choices)
4. `comedian` (Armando Iannucci / Billy Wilder — status panic, polite escalation)
5. `ironist` (Roald Dahl / Coen brothers — character-earned irony)
6. `domain_expert` (lived workplace procedural realism)
7. `genre_purist` (structural clarity, physical staging)

Instead of 8 competing puzzle constraints, `build_pitch_prompt` supplies **4 coherent dramatic seeds** alongside `ENGINE_CRAFT_RULES[dramatic_engine]`:

- Non-mystery pitches explicitly forbid detective/suspect alibi gotchas, forensic timestamp traps, and technical prop puzzles, demanding interpersonal subtext and visible physical action (`visual_externalization`) inside the assigned standing set.
- Both `genre.json` rule shapes (list-of-strings and dict-of-rules) are rendered cleanly by `storage.genre_brief()`, which also softens legacy `solving_clue` wording on non-mystery runs.

### 7.3 Stage 3 & Stage 4: Conversion and Novelty (`critic.py`, `novelty.py`)

- `convert_pitch` structures each prose pitch into an `IdeaCardDraft` (`--scale short`) or `FeatureSpineDraft` (`--scale feature`, 6–8 sequences mapped to real NSS arena IDs and catalog standing sets).
- `NoveltyFilter.check` rejects:
  1. Duplicate structural fingerprints in the pool or current batch;
  2. Spark restatements (`cosine(logline, spark) >= 0.92`);
  3. Semantic near-duplicates (`cosine(prompt, X) >= 0.94` against `story_matrix.json`, `pool.json`, or earlier batch survivors).

### 7.4 Stage 5: Triage Critic & Deterministic Guardrails (`critic.py`)

`triage` evaluates four pass/fail gates: `genre_fit`, `producible`, `earned_turn` (fair clues for `epistemic_reversal`; psychologically earned choices without deus-ex-machina recordings for human dramas), and `cliche_free`.

Before accepting an LLM pass, `triage` runs two **deterministic checks**:

1. **Standing-set drift**: if `seed.set_id != "new_set"` and `draft.resolved_set_id != seed.set_id`, `producible` fails with explicit repair instructions locking `resolved_set_id` to `seed.set_id`.
2. **Engine drift**: if `seed.dramatic_engine != epistemic_reversal` and `draft.dramatic_engine == epistemic_reversal` (or `draft.turn_type` is one of the 4 forensic puzzle turns `alibi_inversion`, `self_incrimination`, `hidden_accomplice`, `expertise_trap`), `genre_fit` fails so the repair pass pivots away from a forensic gotcha.

Failed cards are released from `NoveltyFilter`, repaired once via `convert_pitch(..., repair_reason=...)`, and re-checked.

### 7.5 Stage 5.5: Slate Diversity Critic (`critic.py`, `ideate.py`)

Even when pairwise embeddings stay below `0.94`, an LLM batch can converge on the same abstract plot skeleton (e.g., three pitches where _"an expert uses a precision instrument to fake a timeline and gets caught by a physical flaw"_).

`audit_slate_diversity` inspects all triage survivors in the round at once (titles, loglines, engines, turns) and flags `SlateCloneGroup` clusters sharing the same underlying dramatic skeleton—**never judging quality or entertainment**. One survivor per group is kept; duplicates are released from `NoveltyFilter`, pivoted once onto a distinct conflict structure via `convert_pitch`, and re-validated through Stage 4 + Stage 5 (or dropped to `dropped.jsonl`).

### 7.6 Stage 6: Human Selection & Writer Handshake (`ideate.py`, `scripts/writer/`)

`selection_loop` displays each survivor's title, dramatic engine, story genre, persona, tone, logline, engine/want-need, conflict/lie, turn type, resolved set, cast size, graft, and spark.

When an idea is picked (`pick <n>`):

- **Short mode (`--scale short`)**: writes `ideas/selected/<genre>_<slug>.txt` and prints:
  ```bash
  ./scripts/writer/.venv/bin/python scripts/writer/main.py --genre <genre> --set-id <resolved_set_id> --prompt-file scripts/writer/ideas/selected/<genre>_<slug>.txt
  ```
- **Feature mode (`--scale feature`)**: writes the full `FeatureSpineDraft` JSON to `ideas/selected/feature_<genre>_<slug>.json` **and** exports each sequence (`seq01`..`seq08`) as a standalone chapter prompt `ideas/selected/feature_<genre>_<slug>_seq01_<arena>.txt` with its own `main.py --genre <arena> --set-id <set_id> --prompt-file ...` command.
- **Non-mystery `[STORY ENGINE: ...]` header**: non-mystery prompts prepend `[STORY ENGINE: <engine> | MOVIE GENRE: <story_genre> | TONE: <tone>]`. `scripts/writer/genre_prompts.py`, `system_prompts.py`, and `verify_script.py` detect this header via `extract_story_engine()` and switch from whodunit coroner/alibi mandates to dramatic causality, emotional stakes, and hero-prop continuity—leaving whodunit runs without the header 100% untouched.

## 8. Output layout

```
scripts/writer/ideas/
├── pool.json                                    # {"ideas": {fingerprint: IdeaCard}}
├── pool_v1.backup.json                          # Archived pre-v2 pool snapshot
├── selected/<genre>_<slug>.txt                  # Short-film writer prompt
├── selected/feature_<genre>_<slug>.json         # Full feature spine JSON
├── selected/feature_<genre>_<slug>_seqNN_*.txt  # Per-sequence writer prompts
├── selection_log.jsonl                          # Human picks / rejections with seeds
├── dropped.jsonl                                # Every drop with stage + reason
└── embeddings_cache.json                        # Runtime embedding cache
```

## 9. CLI reference

```bash
ideate.py --genre <id> [--scale {short,feature}]
          [--engine {moral_dilemma,relationship_faultline,pressure_escalation,worldview_collision,epistemic_reversal}]
          [--story-genre {drama,thriller,crime,comedy,dark_comedy,romance,scifi,horror,mystery}]
          [--count 12] [--seed N] [--personas character_dramatist,outsider,...]
          [--no-punchup] [--prefer-history]
          [--no-interactive | --review | --dry-run] [--no-embeddings]

build_data.py --source-dir <dir> [--genre <id> ...] [--dry-run] [--force]
```

## 10. Cost and latency (12-idea round)

| Stage                      | Calls                                                            | Notes                                                                 |
| -------------------------- | ---------------------------------------------------------------- | --------------------------------------------------------------------- |
| Stage 2: Pitches           | 12 on `GEMINI_THINKING_MODEL` (+ 12 punch-ups on `GEMINI_MODEL`) | Direct async `google-genai`, 4 concurrent (zero harness subprocesses) |
| Stage 3: Conversion        | 12 (+ repairs) on `GEMINI_MODEL`                                 | Seconds each, 4 concurrent                                            |
| Stage 4: Embeddings        | ~36 texts + cached catalog                                       | `gemini-embedding-001` @ 256 dims                                     |
| Stage 5: Triage            | 12 (+ repairs) on `GEMINI_MODEL`                                 | Seconds each + deterministic set/engine checks                        |
| Stage 5.5: Slate Diversity | 1 call per round on `GEMINI_MODEL`                               | Single batch comparison (+ pivot repairs if needed)                   |

## 11. Testing

`test_ideation.py` contains 26 offline unit and end-to-end tests (all LLM and embedding calls faked deterministically):

- Schema field ordering (reasoning before output/verdict on `IdeaCardDraft`, `FeatureSpineDraft`, `TriageVerdict`, `SlateCloneGroup`), absence of any score/rank field, and round-trip serialization of both short and feature `IdeaCard`s;
- `genre_brief` rendering across all 27 real `genre.json` files (including dict-shaped `rules`) and non-mystery softening;
- Curated `allowed_sets` verification against `blender/standing_sets_catalog.json` (eliminating mismatched rooms like `house_bathroom` in `interrogation`);
- Stage 0 `build_data.py` pre-filtering, IP/spectacle/exercise filtering, reproducibility, and preservation of hand-edited archetypes;
- Stage 1 `seeds.py` determinism, exhaustive cycle coverage, human vs mystery seed separation, per-genre tone/story-genre coherence, batch-wide given-name and surname uniqueness, and pool exclusion;
- Stage 2 `room.py` & `personas.py` anti-gotcha rules on human drama engines vs epistemic prompts on mysteries;
- Stage 4 `novelty.py` fingerprint, restatement, semantic dedupe, and `release()` before repair;
- Stage 5 & 5.5 deterministic set/engine drift failure, triage repair, intra-batch slate clone pivot repair, `--scale feature` multi-sequence chapter export, `--set-id` CLI emission, and writer `extract_story_engine()` handshake.

```bash
./scripts/writer/.venv/bin/python -m unittest scripts/writer/ideation/test_ideation.py -v
```

## 12. Known limitations and future work

| Item                                                | Notes                                                                                                                                                                                                                                                                                                                                                      |
| --------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Preference weighting is opt-in (`--prefer-history`) | Default runs stay strictly seed-deterministic; passing `--prefer-history` boosts dramatic engines with positive net picks in `selection_log.jsonl`.                                                                                                                                                                                                        |
| Feature cross-sequence continuity                   | Feature mode writes `<slug>_feature_bible.json` and embeds `[FEATURE BIBLE: ...]` + `PRIOR SEQUENCE HANDOFF` / `CARRYOVER PROPS` into each chapter `.txt` so `main.py` locks recurring character `@ID`s, DNA, and voice profiles across sequences; automatic post-run extraction of newly improvised mid-scene props back into the bible is a future step. |
| Archetype compatibility is LLM-judged               | `data/archetypes.json` can be edited by hand and survives rebuilds unless `--force` is passed.                                                                                                                                                                                                                                                             |
| Single-process pool                                 | Running two `ideate.py` processes concurrently against the same `ideas/` directory is not file-locked.                                                                                                                                                                                                                                                     |
