# Micro-Video Script Writer (Google Antigravity SDK)

An agentic tool for creating high-stakes, short-form micro-video screenplays in **Noosphere Screenplay Syntax (NSS) v0.2**.

Powered by the **Google Antigravity SDK**, the tool orchestrates a decoupled, causally-grounded multi-agent pipeline:

1. **Stage 1 — Narrative Architect**: Sanitizes and scaffolds user premises (resolving logical gaps, timing voids, and ungrounded assumptions), establishes crime scene presence plausibility and forensic time-of-death grounding, automatically pairs writing instruments (`$PENCIL` / `$PEN`) with notepads/ledgers to prevent inline syntax stubs, constructs a formal `CausalLedger` (chronological timeline, physical rates of change, and causal exclusivity), and designs character DNA, prop list, and setting layout. Generates structured `SetSpec` objects for missing sets.
2. **Stage 1.5 — Causal Validation Gate**: Audits the `StoryOutline` for Fair Play clue placement, crime scene presence plausibility, forensic grounding, physical feasibility, temporal monotonicity, and unambiguous alibi contradiction _before_ screenplay drafting begins. Flaws loop back to the Narrative Architect for structural correction.
3. **Stage 1.6 — Window-Light Consistency Check**: Deterministically verifies that the wall the story relies on for window light (`setting.window_wall`) actually has a window in the chosen set; mismatches loop back to the Narrative Architect.
   **Stage 1.7 — New-Set Archetype Alignment**: For a new set, drops archetypes the on-camera cast cannot fill and grows the room to the remaining archetypes' minimum size, so Project Overlord builds the spec as written.
4. **Stage 2 — Screenplay Writer, NSS Compiler & Dialogue Polish Pass**: Screenplay Writer (`Stage 2A`, plus optional `Stage 2B` Coverage Director) drafts the dramatic scene body enforcing the **Universal Continuity Invariants**, breathable 4–6 turn pacing, comma-punctuated spoken dialogue (avoiding AI em-dash splices), the Action-Dialogue Subtext Gap (never captioning adjacent `INSERT` shots), `PropSpec.spoken_referent` decoupling (plain human words instead of 3D asset copy), and subtextual `unspoken_truth` vs. `surface_proxy` scaffolding. The deterministic **NSS Compiler** (`nss_compiler.py`) emits 100% compliant Title Page and declaration blocks (using `role: hero` on general human dramas vs. `role: solving_clue` on mysteries, filtering camera/ceiling/rig anchors out of standing-set zones, and resolving opposing `face_to_face` archetype facings). By default, **Stage 2A.5 — Dialogue & Subtext Polish Pass** runs a table-read pass enforcing 3-axis `DialogueVoiceConstraints` (`lexical_register`, `syntax_habit`, `cadence_variety`, `code_switching`, `evasion_tactic`, `max_words_per_turn`, `forbidden_tics`) plus Spoken Prop Vocabulary, curing telegraphese, fact-dumping, dialogue em-dashes (using commas/periods instead), and on-the-nose intent loops while deterministically splicing ONLY spoken dialogue and parentheticals (`merge_dialogue_polish`) so 3D blocking, `#SET` headers, `>>` beats, and sigils remain 100% locked (opt-out with `--skip-dialogue-polish`).
5. **Stage 3 — Verification Critics**: Audits the screenplay using the **TypeScript NSS Linter**, deterministic subtext/runtime hygiene checks (`[DIALOGUE_THESIS_LEAK]`, `[DIALOGUE_INSIDER_EXPOSITION]`, `[DIALOGUE_MONOLOGUE_BLOAT]`, `[RUNTIME_BUDGET_OVERRUN]`, `[DIEGETIC_CLOCK_MISMATCH]`), a **Dramatic / Logic Critic** (crediting visual `INSERT`/`ECU` shots alongside plain speech while flagging action-dialogue echoes, prop-prompt fact dumping, forced Part 4 recaps, and telegraphese), a **Scene Continuity Critic** (`MAJOR` contradictions fail; `MINOR` nits stay advisory `WARN` without triggering patch-speak retries), and a **Format & Pacing Critic** defaulting to **16:9 widescreen** (`--aspect-ratio 16:9`, with `--aspect-ratio 9:16` supported).

---

## Features

- **Multi-Agent Architecture**: Specialized sub-agents for narrative planning, screenplay drafting, and logic, continuity, and format verification.
- **Prompt Premise Sanitation & Forensic Grounding**: Automatically detects missing causal links or flawed timing in raw user prompts, validates suspect crime scene presence, grounds time-of-death deductions early in dialogue, and injects dramatic, airtight scaffolding before writing begins.
- **Universal Causal & Timeline Ledger**: Tracks incident times, claimed timelines, actual events, physical rates of change, and proof of causal exclusivity across all genres.
- **The Universal Continuity Invariants**: Rigorously prevents prop teleportation, phantom set elements (e.g. tablecloths on bare wood), zone posture conflicts (standing in dining chairs), impossible seated reaching distances (>1.2m across long tables without standing and approaching), claimed prop disappearances (unmanifested drinking glasses for toasts), unspoken causal deductions, disembodied ghost sound effects (handcuffs clicking without present officers), undeclared inline prop stubs (pairing writing instruments with notepads), and blocking-prose discrepancies.
- **Timeline & Transportation Lock-In**: Enforces that any suspect alibi claiming items were transported from another location must explicitly anchor _when_ and _how_ the transport occurred in the linear dialogue timeline, preventing retrospective courtroom loopholes.
- **Scene Resolution & Closing Transition**: Enforces full dramatic and physical closure in Part 4 (e.g. physical arrest, evidence seizure, or departure) concluded with a canonical scene transition (`FADE OUT.` or `CUT TO BLACK.`).
- **Canonical Location Layouts & Intuitive Zone Orientation**: Automatically resolves zone cardinal facings based on canonical location layout blueprints (`references/location_layouts.json`). Guarantees that in executive offices, host desks face the entrance door in the Command Position and visitor chairs face the host across the desk, eliminating hallway-facing backs and flanking chair antipatterns before compiling to NSS.
- **Intuitive Zone Orientation & Prop Compiler**: Automatically resolves zone cardinal facings (e.g., foot of table facing north, head facing south), maps personal accessories directly to character hands, and audits explicit zone facings against architectural antipatterns.
- **Multi-Critic Verification & Auto-Correction**: Parallel verification combining the TypeScript NSS linter, Logic Critic, Continuity Critic, and Format Critic with an automated re-write retry loop.
- **Genre Plugin System & Automatic Capability Profiles**: Genres are defined via simple JSON (`genre.json`) and NSS Markdown (`example.nss.md`) files inside `genres/<genre_id>/`. Every `genre.json` includes a structured `capability_profile` (`primary_axes`, `cast_constraints`, `blocking_constraints`, `set_and_lighting_constraints`, `coverage_defaults`, and `axis_variants`) so production and camera-coverage boundary conditions are synthesized automatically from `(genre + story premise)` without needing `TEST FOCUS:` paragraphs in `--prompt` (with optional `--axis` override for multi-axis genres).
- **Missing Set Specification & `set_spec.json` Export**: If a story requires a set that is not in the physical standing set catalog, the tool automatically generates a structured `set_spec.json` file that can be passed directly to Project Overlord (`blender/sets/generator/main.py`) to build the 3D location. Supports **Cinematic Movie Tropes** (`cinematic_trope`), **Motivated Lighting Presets** (`lighting_preset`), and **Recommended Compound Dressing Kits** (`dressing_kits`) configured in `genre.json`, ensuring the generated 3D environments match audience-expected cinematic atmospheres rather than sterile generic rooms. These fields (plus each hero prop's `role`) are also written into the screenplay's `== SETS ==` / `== PROPS ==` declarations, so `npx tsx scripts/generator/cli.ts compile-set-spec <script.nss.md>` reproduces a complete, Overlord-compatible spec from the finished script.
- **Interactive Feedback Loop**: Refine outlines and scripts in real-time using natural language, `/btw` side questions, and auto-completion.
- **Automated Runtime Estimation**: Calculates dialogue speech duration (@ ~140 WPM) + action/staging screen time per part and total, surfacing exact timing stats in the CLI banner, verification summaries, and `/btw` answers.
- **Strict & Draft Mode Validation**: Seamlessly interfaces with the project's TypeScript NSS linter (`scripts/generator/cli.ts`).

---

## Installation & Setup

All dependencies can be installed using Python 3.10+:

```bash
# Create virtual environment (optional)
python3 -m venv scripts/writer/.venv

# Install required packages
./scripts/writer/.venv/bin/pip install -r scripts/writer/requirements.txt

# Google Antigravity SDK
./scripts/writer/.venv/bin/pip install google-antigravity
```

Ensure your `.env` file at the workspace root contains credentials for the provider(s) you use (`GEMINI_API_KEY` is only required when an active role targets Gemini):

```env
# Google Gemini (default)
GEMINI_API_KEY=your_gemini_api_key_here

# Optional: Local RTX 4090 Ollama and/or Ollama Cloud
# OLLAMA_HOST=http://127.0.0.1:11434
# OLLAMA_CONTEXT_LENGTH=32768
# OLLAMA_API_KEY=your_ollama_cloud_api_key_here
# OLLAMA_LLM_MODEL=qwen4:35b-a3b-q4_K_M
# OLLAMA_EMBEDDING_MODEL=embeddinggemma-2
```

---

## CLI Usage

Run the script generator from the project root:

```bash
# Basic run with custom prompt (defaults to 16:9 widescreen and Stage 2A.5 dialogue polish enabled)
python3 scripts/writer/main.py \
  --genre "one_room_mystery" \
  --prompt "An unappreciated lead engineer is accused of causing a critical data breach, but proves their innocence using physical clues in the conference room."

# Optional: target 9:16 vertical framing or skip Stage 2A.5 dialogue polish
python3 scripts/writer/main.py \
  --genre "dinner" \
  --aspect-ratio "9:16" \
  --skip-dialogue-polish \
  --prompt-file "scripts/writer/ideas/selected/dinner_the_toast.txt"
```

### Model Selection & Multi-Provider Routing (Gemini, Local RTX 4090 Ollama, Ollama Cloud)

Both `ideation/ideate.py` and `main.py` (as well as `test_battery.py` and `sim_optimize.py`) accept a provider name (`gemini`, `ollama`, `ollama-cloud`) or explicit `provider:model` specs per stage—including multi-colon tags like `ollama:gemma4:26b` and `ollama:kimi-k3.1-pro:cloud`:

| Flag                | Applies To                            | Default (`gemini` / `ollama` / `ollama-cloud`)                         | Notes                                                                                                   |
| ------------------- | ------------------------------------- | ---------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------- |
| `--provider`        | `ideate.py`, `main.py`                | `gemini` / `ollama` / `ollama-cloud`                                   | Sets tier defaults for omitted flags; local/cloud runs need zero `GEMINI_API_KEY`.                      |
| `--thinking-model`  | `ideate.py` Turn 1, `main.py` Stage 1 | `gemini-4-neon` / `qwen4:35b-a3b-q4_K_M` / `kimi-k3.1-pro:cloud`       | Narrative Architect & persona pitches.                                                                  |
| `--model`           | `ideate.py` & `main.py` workhorse     | `gemini-helium` / `qwen4:35b-a3b-q4_K_M` / `mistral-large-4:cloud`     | Punch-up, card conversion, causal gate, writer, polish, and critics unless overridden.                  |
| `--draft-model`     | `main.py` Stage 2A/2A.5               | _(falls back to `--model`)_                                            | Override screenplay writer & dialogue polish (e.g. `ollama:inkling-2-mini`).                            |
| `--critic-model`    | `main.py` Stage 1.5 & 3               | _(falls back to `--model`)_                                            | Override Causal Gate & Logic/Continuity/Format Critics for cross-family judging.                        |
| `--fast-model`      | `ideate.py` cards, `main.py` `/btw`   | `gemini-helium` / `qwen4:35b-a3b-q4_K_M` / `deepseek-v4.1-flash:cloud` | Structured cards & interactive `/btw` side questions.                                                   |
| `--embedding-model` | `ideate.py` Stage 4                   | `gemini-embedding-001` / `embeddinggemma-2`                            | Always stays local on `OLLAMA_HOST/api/embed` when Ollama is active (with deterministic hash fallback). |

```bash
# 1. Google Gemini (default)
./scripts/writer/.venv/bin/python scripts/writer/ideation/ideate.py --genre golden_hour_exterior --count 8
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre golden_hour_exterior \
  --prompt-file scripts/writer/ideas/selected/golden_hour_exterior_the_overlook.txt \
  --auto-complete

# 2. Local RTX 4090 GPU (zero cloud cost, serialized ideation workers & num_ctx=32768)
./scripts/writer/.venv/bin/python scripts/writer/ideation/ideate.py \
  --genre golden_hour_exterior --count 8 \
  --provider ollama --thinking-model ollama:qwen4:35b-a3b-q4_K_M --model ollama:qwen4:35b-a3b-q4_K_M --embedding-model ollama:embeddinggemma-2
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre golden_hour_exterior \
  --prompt-file scripts/writer/ideas/selected/golden_hour_exterior_the_overlook.txt \
  --provider ollama --thinking-model ollama:qwen4:35b-a3b-q4_K_M --draft-model ollama:inkling-2-mini --critic-model ollama:gemma4:26b \
  --auto-complete

# 3. Ollama Cloud (:cloud via OLLAMA_API_KEY -> https://ollama.com or local `ollama signin` daemon)
./scripts/writer/.venv/bin/python scripts/writer/ideation/ideate.py \
  --genre golden_hour_exterior --count 8 \
  --provider ollama-cloud \
  --thinking-model ollama:kimi-k3.1-pro:cloud \
  --model ollama:mistral-large-4:cloud \
  --fast-model ollama:deepseek-v4.1-flash:cloud
./scripts/writer/.venv/bin/python scripts/writer/main.py \
  --genre golden_hour_exterior \
  --prompt-file scripts/writer/ideas/selected/golden_hour_exterior_the_overlook.txt \
  --provider ollama-cloud \
  --thinking-model ollama:kimi-k3.1-pro:cloud \
  --draft-model ollama:mistral-large-4:cloud \
  --critic-model ollama:deepseek-v4.1-flash:cloud \
  --auto-complete
```

### Explicit Standing Set Selection (`--set-id`)

To reuse an existing 3D standing set rather than letting the AI decide or invent a new one, specify `--set-id`:

```bash
python3 scripts/writer/main.py \
  --genre "open_line" \
  --set-id "fbi_listening_post" \
  --prompt "A tense wiretap anomaly where an intercepted broadcast contains background hums from a decommissioned power grid."
```

When `--set-id` is passed:

- The set is validated against `blender/standing_sets_catalog.json` (fails fast with fuzzy match suggestions if the set is missing or misspelled).
- The Narrative Architect is constrained to the set's exact dimensions, furnishings, and action zones (`ACTOR_A`, `console_desk_zone`, etc.).
- The script header compiler (`nss_compiler.py`) automatically emits the set's real zones and boundaries into the NSS script declarations.

### Running with a Story Idea from the Catalog

Select any story idea from `genres/STORY_IDEAS.md` directly by title keyword or index:

```bash
# Run by story title keyword
python3 scripts/writer/main.py \
  --genre "open_line" \
  --story "Sixty Hertz" \
  --auto-complete

# Run by story index number (1-based within genre)
python3 scripts/writer/main.py \
  --genre "one_room_mystery" \
  --story 2 \
  --auto-complete
```

### Using Story Extractor CLI (`story_extractor.py`)

The `story_extractor.py` tool parses `genres/STORY_IDEAS.md` and provides quick prompt retrieval and command generation:

```bash
# Print raw prompt to stdout (ideal for shell piping or inspection)
python3 scripts/writer/story_extractor.py --genre open_line --story "Sixty Hertz" --print-prompt

# Generate full executable script writer CLI command
python3 scripts/writer/story_extractor.py --genre open_line --story "Sixty Hertz" --print-command

# List all story ideas for a genre
python3 scripts/writer/story_extractor.py --genre open_line --list

# Re-extract all stories into fixtures/story_matrix.json
python3 scripts/writer/story_extractor.py --extract
```

### Multi-Genre Benchmark & Evaluation Battery (`test_battery.py`)

Run automated validation across genres with tiered execution:

```bash
# Tier: Smoke (zero-token AST, prompt, and deterministic compiler validation across all 27 genres)
python3 scripts/writer/test_battery.py --tier smoke

# Tier: Core (live generation across 5 core genres: one_room_mystery, open_line, time_loop_room, security_cam, emergency_broadcast)
python3 scripts/writer/test_battery.py --tier core

# Tier: Broad (live generation across 10 genres)
python3 scripts/writer/test_battery.py --tier broad

# Targeted evaluation for a specific genre and story
python3 scripts/writer/test_battery.py --genre open_line --story "Sixty Hertz"

# Paired repeated runs for statistical stability (records provenance, retries, diagnostic codes, and cost)
python3 scripts/writer/test_battery.py --tier core --repeat 2
```

Evaluation reports and scorecards are saved to `scripts/writer/evals/` as both machine-readable JSON (`eval_report.json`) and formatted markdown (`eval_report.md`).

### Self-Improvement Memory (SIM) & CRSI Optimization (`sim_memory.json`, `sim_optimize.py`)

Prompt and harness edits are tracked in `scripts/writer/sim_memory.json` (using the shared stdlib-only package in `scripts/sim/`) so model upgrades and multi-genre iterations retain _why_ edits were made alongside predicted vs. observed `eval_report.json` deltas:

```bash
# Validate SIM schema & soft prompt budget, or find active rules tied to older models
python3 scripts/sim/cli.py validate scripts/writer/sim_memory.json
python3 scripts/sim/cli.py prune-candidates scripts/writer/sim_memory.json --model thinking=gemini-4-neon

# Compare baseline vs. candidate eval reports and record an entry
python3 scripts/sim/cli.py compare --baseline <base>/eval_report.json --candidate <cand>/eval_report.json

# Opt-in CRSI Proposer/Selector loop (evaluates in a temporary git worktree; --dry-run inspects proposal only)
./scripts/writer/.venv/bin/python scripts/writer/sim_optimize.py \
  --baseline-eval <base>/eval_report.json --mode fix --tier core --dry-run
```

### Using a Prompt File

```bash
python3 scripts/writer/main.py \
  --genre "one_room_mystery" \
  --prompt-file "path/to/prompt.txt"
```

### Generating Original Story Ideas (`ideation/ideate.py`)

A divergence-first story idea and feature-spine generator produces original, varied movie premises across **5 dramatic engines** (`moral_dilemma`, `relationship_faultline`, `pressure_escalation`, `worldview_collision`, and `epistemic_reversal`) and hands them off to the writer via `--prompt-file` and `--set-id`. Its design follows recent research: AI used to _generate_ unconstrained ideas converges on identical plot skeletons, whereas varying dramatic structure upfront and leaving final selection to a human preserves variety.

Pipeline:

1. **Seed Sampler** (deterministic, no LLM): assigns each idea a reproducible dramatic engine (per-arena defaults or `--engine`, optionally weighted toward your selection history via `--prefer-history`), a stratified **suspense mechanic** (`dramatic_irony_open_cards`, `active_improvisation`, `escalating_snowball`, `cat_and_mouse`, `slow_burn_reveal`), coherent movie genre & tone register, curated catalog standing set (`allowed_sets` in `seed_library.json`), a filtered **premise spark** (`ideation/data/sparks/`), a compatible **archetype graft**, and 5 batch-unique, grounded **character names** (excluding full names and sparks already in `pool.json`). Human-drama engines receive messy, specific `relational_dynamic` + `human_stake` seeds; only `epistemic_reversal` receives forensic `mechanism_family` + `irony_type` + `collision_domain` puzzle seeds.
2. **Writers' Room + Showrunner Punch-Up** (default ON, opt-out via `--no-punchup`): 7 distinct personas (`character_dramatist`, `outsider`, `thriller_architect`, `comedian`, `ironist`, `domain_expert`, `genre_purist`) write freeform 16:9 widescreen prose pitches directly via async `google-genai` on `GEMINI_THINKING_MODEL` (4 concurrent, with automatic failover to `GEMINI_MODEL` on sustained 503/429 spikes) under engine- and suspense-specific craft rules, followed by a 2nd-turn **Showrunner Punch-Up** pass on `GEMINI_MODEL` that cuts bureaucratic stiffness and sharpens irony, active physical business, and lived-in human contradiction.
3. **Card Converter**: a schema-constrained call on `GEMINI_MODEL` turns each pitch into an `IdeaCardDraft` (`--scale short`, `<10 min`) or a 6–8 chapter `FeatureSpineDraft` (`--scale feature`, `~90 min` Want/Need/Lie spine with locked `recurring_cast` and chapter-to-chapter `entering_state` / `exiting_state_delta` / `carryover_props`), with reasoning fields ordered strictly before `title`/`logline`/`prompt`.
4. **Novelty Filter**: rejects duplicate structural fingerprints, spark restatements (cosine ≥ 0.92), and semantic near-duplicates (cosine ≥ 0.94) against `STORY_IDEAS.md`, `pool.json`, or earlier batch survivors (`gemini-embedding-001` @ 256 dims).
5. **Triage Critic**: pass/fail boolean gates (`genre_fit`, `producible`, `earned_turn`, `cliche_free`, and `anti_formula` rejecting unmotivated 4-minute shift-change timers or Part-3 manila-folder tedium) plus deterministic checks catching standing-set drift (`resolved_set_id != seed.set_id`) and engine drift. Never computes numeric entertainment scores or rankings. Failed cards get one repair pass; drops log to `ideas/dropped.jsonl`.
6. **Stage 5.5 — Slate Diversity Critic**: inspects all survivors in the batch together to catch intra-round plot-skeleton clones (e.g., two pitches sharing the same underlying dramatic trick under different professions), pivoting duplicates onto a distinct structure before human review.
7. **Human Selection & Stateful Feature Continuity Handshake**: pick or reject from the slate. Short picks write `ideas/selected/<genre>_<slug>.txt`; feature picks write `feature_<genre>_<slug>.json`, a canonical `<slug>_feature_bible.json` locking recurring cast `@CHAR_ID`, DNA, and voice profiles, plus standalone per-sequence chapter files (`feature_<slug>_seq01_<arena>.txt`) tagged with `[FEATURE BIBLE: ...]` and `PRIOR SEQUENCE HANDOFF` / `CARRYOVER PROPS` that `main.py` automatically ingests. Non-mystery exports prepend `[STORY ENGINE: <engine> | MOVIE GENRE: <genre> | TONE: <tone>]` so `main.py` switches cleanly to general human drama (`role: hero` props, dilemma symmetry, zero forensic coroner mandates).

```bash
# Generate short-film ideas across dramatic engines and pick interactively
./scripts/writer/.venv/bin/python scripts/writer/ideation/ideate.py --genre dinner --count 10

# Pin a specific dramatic engine or movie genre
./scripts/writer/.venv/bin/python scripts/writer/ideation/ideate.py --genre interrogation --engine moral_dilemma --story-genre thriller --count 6

# Generate ~90-minute multi-sequence feature film spines (exports 6-8 NSS sequence prompts per pick)
./scripts/writer/.venv/bin/python scripts/writer/ideation/ideate.py --genre dinner --scale feature --count 4

# Preview the sampled ingredient tuples without any LLM calls
./scripts/writer/.venv/bin/python scripts/writer/ideation/ideate.py --genre interrogation --dry-run --seed 42

# Batch mode: add survivors to the pool, then choose later
./scripts/writer/.venv/bin/python scripts/writer/ideation/ideate.py --genre dinner --no-interactive
./scripts/writer/.venv/bin/python scripts/writer/ideation/ideate.py --genre dinner --review

# Feed a picked idea (and its locked standing set) to the writer
./scripts/writer/.venv/bin/python scripts/writer/main.py --genre dinner --set-id restaurant_upscale \
  --prompt-file scripts/writer/ideas/selected/dinner_<slug>.txt
```

Other flags: `--seed N` reproduces a round's tuples (the seed is printed every run), `--personas character_dramatist,outsider` restricts the room, `--no-punchup` skips the Showrunner punch-up turn, `--prefer-history` upweights dramatic engines favored in `selection_log.jsonl`, and `--no-embeddings` keeps only the fingerprint check. For the complete table of all 27 `--genre` arena IDs, see [Supported Genres](#supported-genres).

#### Dramatic Engines (`--engine`)

If `--engine` is omitted, `ideate.py` cycles through each arena's curated engine mix in `ideation/seed_library.json` (`genre_engine_cycles`).

| Engine ID (`--engine`)   | Core Dramatic Mechanism                                                                                                                         | Sampled Seed Axes                                    | Writer Pipeline Handshake                                                                     |
| ------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| `moral_dilemma`          | Agonizing, irreversible choice between two competing human loyalties, duties, or mercies where both paths carry a real cost.                    | `relational_dynamic`, `human_stake`                  | Forbids forensic/alibi gotchas; prepends `[STORY ENGINE: moral_dilemma ...]` header.          |
| `relationship_faultline` | Unspoken history, love, dependency, or resentment cracks open between people who matter to each other yet want incompatible futures.            | `relational_dynamic`, `human_stake`                  | Forbids forensic/alibi gotchas; prepends `[STORY ENGINE: relationship_faultline ...]` header. |
| `pressure_escalation`    | Urgent obligation, deadline, debt, or defensive lie snowballs in real time as every attempt to contain it raises the personal cost.             | `relational_dynamic`, `human_stake`                  | Forbids passive detective gotchas; prepends `[STORY ENGINE: pressure_escalation ...]` header. |
| `worldview_collision`    | Two incompatible moral codes, memories of the same event, or deeply held convictions collide where no neat physical proof settles who is right. | `relational_dynamic`, `human_stake`                  | Forbids "gotcha" evidence props; prepends `[STORY ENGINE: worldview_collision ...]` header.   |
| `epistemic_reversal`     | Fair-play investigation, revelation, or premise fracture anchored in a camera-visible detail planted earlier that transforms the stakes.        | `mechanism_family`, `irony_type`, `collision_domain` | Full whodunit Causal Ledger & Logic Guard active (no override header).                        |

#### Story Genres (`--story-genre`)

`--story-genre` sets the overarching movie genre layered onto the NSS arena. When omitted, `ideate.py` cycles through the arena's coherent defaults (`genre_story_genres` in `ideation/seed_library.json`). Any value below (or a custom movie-genre string) can be passed explicitly via `--story-genre`.

| Story Genre (`--story-genre`) | Narrative Focus                                                                                    | Default NSS Arenas Sampling This Story Genre                                                                                                                                                                                                                                                                                                                                                                                                                  |
| ----------------------------- | -------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `drama`                       | Grounded interpersonal, familial, moral, or institutional conflict driven by character subtext.    | `bathysphere_descent`, `bodycam_dispatch`, `contact_drama`, `cursed_pawn_shop`, `deposition`, `dinner`, `emergency_broadcast`, `epistolary_drama`, `family_ensemble`, `faux_nature_doc`, `golden_hour_exterior`, `impossible_places`, `interrogation`, `midnight_dj`, `noir_confession`, `one_room_mystery`, `open_line`, `oral_history`, `security_cam`, `space_capsule`, `time_loop_room`, `transit_ride`, `turing_session`, `twist_tales`, `walk_and_talk` |
| `thriller`                    | Real-time suspense, escalating jeopardy, asymmetric leverage, and high-pressure stakes.            | `analog_horror`, `bathysphere_descent`, `bodycam_dispatch`, `contact_drama`, `cursed_pawn_shop`, `deposition`, `dinner`, `emergency_broadcast`, `epistolary_drama`, `golden_hour_exterior`, `heist_reconstruction`, `impossible_places`, `interrogation`, `midnight_dj`, `noir_confession`, `one_room_mystery`, `open_line`, `security_cam`, `space_capsule`, `time_loop_room`, `transit_ride`, `turing_session`, `twist_tales`, `walk_and_talk`              |
| `dark_comedy`                 | Sharp, ironic, status-panic or deadpan humor emerging from proud people trapped by compromises.    | `contact_drama`, `cursed_pawn_shop`, `deposition`, `dinner`, `family_ensemble`, `faux_nature_doc`, `golden_hour_exterior`, `heist_reconstruction`, `interrogation`, `midnight_dj`, `one_room_mystery`, `oral_history`, `time_loop_room`, `transit_ride`, `twist_tales`, `walk_and_talk`                                                                                                                                                                       |
| `crime`                       | Law enforcement, legal jeopardy, illicit pacts, heists, alibis, and criminal fallout.              | `bodycam_dispatch`, `deposition`, `heist_reconstruction`, `interrogation`, `noir_confession`, `one_room_mystery`, `open_line`, `oral_history`, `security_cam`                                                                                                                                                                                                                                                                                                 |
| `scifi`                       | Speculative technology, orbital/benthic telemetry, synthetic minds, anomalies, and temporal loops. | `analog_horror`, `bathysphere_descent`, `emergency_broadcast`, `impossible_places`, `open_line`, `space_capsule`, `time_loop_room`, `turing_session`, `twist_tales`                                                                                                                                                                                                                                                                                           |
| `romance`                     | Intimate longing, estranged lovers, unspoken devotion, breakups, and second-chance crossroads.     | `contact_drama`, `dinner`, `epistolary_drama`, `golden_hour_exterior`, `noir_confession`, `time_loop_room`, `transit_ride`, `walk_and_talk`                                                                                                                                                                                                                                                                                                                   |
| `horror`                      | Uncanny dread, cursed rules, surveillance anomalies, liminal architecture, and creeping wrongness. | `analog_horror`, `bathysphere_descent`, `bodycam_dispatch`, `cursed_pawn_shop`, `impossible_places`, `midnight_dj`, `security_cam`, `twist_tales`                                                                                                                                                                                                                                                                                                             |

#### Tone Registers

Tone registers are sampled automatically per tuple from each arena's curated `genre_tone_registers` list in `ideation/seed_library.json` (and passed downstream in `[... | TONE: <tone>]` on non-mystery prompts).

| Tone Register         | On-Screen Register & Feel                                                          | NSS Arenas Sampling This Tone                                                                                                                                                                         |
| --------------------- | ---------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `raw_naturalism`      | Unvarnished, lived-in human behavior, behavioral subtext, and grounded realism.    | Default pool + `bathysphere_descent`, `contact_drama`, `deposition`, `dinner`, `family_ensemble`, `golden_hour_exterior`, `interrogation`, `transit_ride`, `walk_and_talk`                            |
| `intimate_warmth`     | Tender, close-proximity empathy and quiet emotional vulnerability.                 | `contact_drama`, `dinner`, `family_ensemble`, `golden_hour_exterior`, `space_capsule`, `transit_ride`, `walk_and_talk`                                                                                |
| `taut_thriller`       | Clipped, urgent, high-wire suspense where every beat shifts leverage.              | Default pool + `bathysphere_descent`, `contact_drama`, `deposition`, `dinner`, `interrogation`, `one_room_mystery`, `space_capsule`, `transit_ride`, `walk_and_talk`                                  |
| `dry_comedy`          | Deadpan, understated wit and polite social friction under pressure.                | Default pool + `deposition`, `dinner`, `family_ensemble`, `faux_nature_doc`, `interrogation`, `one_room_mystery`, `transit_ride`, `walk_and_talk`                                                     |
| `melancholy`          | Elegiac, regret-tinged weight around grief, estrangement, or irreversible loss.    | Default pool + `analog_horror`, `bathysphere_descent`, `contact_drama`, `deposition`, `family_ensemble`, `golden_hour_exterior`, `interrogation`, `one_room_mystery`, `space_capsule`, `transit_ride` |
| `tragicomic`          | Humor and heartbreak braided together inside painful human predicaments.           | Default pool + `dinner`, `family_ensemble`, `faux_nature_doc`, `golden_hour_exterior`, `walk_and_talk`                                                                                                |
| `dread`               | Slow-building, inescapable foreboding and atmospheric unease.                      | `analog_horror`, `bathysphere_descent`, `interrogation`, `one_room_mystery`, `space_capsule`                                                                                                          |
| `farce`               | Rapidly compounding social/situational panic and escalating cover-ups.             | `family_ensemble`, `faux_nature_doc`                                                                                                                                                                  |
| `cold_procedural`     | Detached, clinical, institutional precision and bureaucratic or technical rigor.   | `analog_horror`, `deposition`, `interrogation`, `one_room_mystery`, `space_capsule`                                                                                                                   |
| `bittersweet_romance` | Tender ache caught between mutual affection and impossible timing or circumstance. | `contact_drama`, `dinner`, `golden_hour_exterior`, `transit_ride`, `walk_and_talk`                                                                                                                    |

**One-time data build.** The spark and archetype data in `ideation/data/` is built once from an external `concepts.json` (146k one-line premises condensed from r/WritingPrompts) and `45_story_archetypes.json`. After the build, the tool never reads the source directory:

```bash
./scripts/writer/.venv/bin/python scripts/writer/ideation/build_data.py --source-dir /path/to/writer/data
```

The build pre-filters and dedupes the sparks, embeds them, keeps the most genre-relevant sparks per genre, and LLM-tags that shortlist to drop existing IP, ideas that don't fit the micro format, and mass-spectacle premises. It writes at most 300 sparks per genre plus `sparks/MANIFEST.json` (source hashes and thresholds). It also judges which genres each archetype can be grafted onto and writes `archetypes.json`. That file can be edited by hand, and rebuilds keep your edits unless you pass `--force`. The build is resumable, with its cache in `ideation/data/.build_cache/` (git-ignored).

> Sparks are inspiration inputs only. Each idea records its `spark_id` for provenance, and near-restatements of a spark are dropped.

Tests (offline, LLM calls faked): `./scripts/writer/.venv/bin/python -m unittest scripts/writer/ideation/test_ideation.py`

Architecture, data model, thresholds and their evidence, and known limitations are covered in [ideation/DESIGN.md](ideation/DESIGN.md).

### Non-Interactive Auto-Completion

To run fully automatically from start to finish:

```bash
python3 scripts/writer/main.py \
  --genre "one_room_mystery" \
  --story "Sediment" \
  --auto-complete
```

With `--auto-complete`, a script that still has **NSS linter errors** after the auto-correction retries is **not exported**: the draft stays in the session directory, the blocking errors are printed, and the CLI exits with code `1` (the evaluation battery records the run as an error). Interactive `approve` is unchanged.

### Verification Output & Retries

- Every verification summary is followed by the full list of findings (linter diagnostics plus each Logic / Continuity / Format critic `FAIL`/`WARN` with its details), so the log shows _why_ a check failed.
- Lint errors located in the deterministically compiled header (Title Page + boneyard) are reported under `COMPILED HEADER LINT ERRORS` and are **not** sent to the Screenplay Writer, since it only authors the scene body. If those are the only failures, auto-correction retries are skipped and the summary reads `Linter: FAIL (compiled header only)`.

### Window-Light Consistency Check (Stage 1.6)

If the story depends on light through an exterior window, the Narrative Architect sets `setting.window_wall` (`north`/`south`/`east`/`west`). Before the header is compiled, a deterministic check verifies that this wall of the chosen set (catalog `wall_features` or the new set's `missing_set_spec.walls`) actually describes a window. If not, the architect is asked (up to 2 times) to move the window light to a windowed wall, switch to a windowed set (not offered when `--set-id` is fixed), design a new set with that window, or drop the dependency. If it is still unresolved, a warning is printed and the run continues.

### New-Set Archetype Alignment (Stage 1.7)

For a new set (`missing_set_spec`), a deterministic step runs before the header is compiled. It uses `blender/archetype_manifest.json` to:

- drop `compatible_archetypes` that need more on-camera actors than the story has (for example, `office_desk_2p` and `threshold_2p` in a one-person story; `monologue_solo` is used when nothing else fits), and
- grow `dimensions_m` to the kept archetypes' minimum `room_size_m`, because Project Overlord would otherwise reject the room or enlarge it without asking.

Each change is printed under `[Stage 1.7: New-Set Archetype Alignment]`, and `outline.json` and `set_spec.json` are rewritten. Room sizes quoted in the set's free-text description are not rewritten. The architect also sees each archetype's actor count and minimum room size, so it can pick consistent values to begin with.

### Time-of-Day Lighting States (`lighting_states`)

When the window light changes during the story (for example dusk, then blue hour, then sodium streetlight), the architect lists each state in `missing_set_spec.lighting_states`. The compiler writes them into `== SETS ==`, and `compile-set-spec` turns them into `set_spec.json` objects (`{"id", "window_kelvin", "exterior"}`):

```text
lighting_states:
  dusk_amber: 3200K, dusk
  blue_hour: 6500K, dusk
  sodium_night: 2100K, night
```

Project Overlord then builds one switchable `Lighting_State_<id>` window-light collection per state. `scene_lib.set_scene_lighting_state("<id>")` switches between them.

### Explicit Camera Coverage Requirements (`== COVERAGE ==`)

When the prompt explicitly asks for camera coverage (e.g. _"one character across at least 24 shots using every shot size and every angle"_), the Narrative Architect fills the outline's `coverage` field and the compiler emits an NSS `== COVERAGE ==` block:

```text
== COVERAGE ==
subject: @DANA
min_shots: 24
shot_sizes: WS, MS, MCU, CU, ECU
heights: eye_level, low, high
orientations: profile, three_quarter_back
```

`npx tsx src/cli.ts director shotlist` injects these as hard constraints into the baseline shot-list and Dramatic Director prompts, then checks the finished shot list and prints a warning for every unmet requirement (it never fails the run). Coverage is never invented when the prompt does not ask for it.

### Premise vs. `TEST FOCUS` Separation, Two-Pass Coverage & Deterministic Body Verification

When a prompt embeds a `TEST FOCUS:` section alongside a dramatic premise, the pipeline automatically separates the narrative premise from the production/coverage constraints (`split_prompt_and_test_focus` in `nss_compiler.py`):

1. **Dramatic Architecture First (Stage 1 & Stage 1.5):** The Narrative Architect builds a genuine dramatic story (`comparable_benchmark`, `antagonist_plan`, `protagonist_arc`, `why_not_just_defenses`, `ending_payoff`, and per-part `turn_type` + `value_shift` + `free_variable_progression`) before fitting technical constraints. The Causal Validation Gate deterministically cross-checks production specs against story logic (`find_production_story_conflicts`, `resolve_production_story_conflicts`), catching leaks such as over-ear headsets blocking room acoustics or open night blinds violating a no-reflections constraint.
2. **Two-Pass Screenplay Writing (`Stage 2A` + `Stage 2B`):** When `outline.coverage` is present, Stage 2 splits into **Stage 2A (Dramatic Scene Pass)**—which focuses on subtext, protagonist friction, and escalating dramatic turns—followed by **Stage 2B (Coverage Director Pass)**, which splits beats and weaves explicit `shot:` directives (`shot_size`, `height`, `orientation`, `subject: @CHAR`) without altering the dramatic spine.
3. **Deterministic Body Coverage & Exposition Linting (`verify_script.py`):**
   - `verify_coverage_compliance`: Parses every beat's `shot:` directive and verifies `min_shots`, `shot_sizes`, `heights`, and `orientations` specifically on the target `coverage.subject` (`@CHAR`). Prop insert shots (`subject: $PROP` or action lines focused only on a prop) are tracked separately and never credited toward the character's `ECU` or shot-count requirements.
   - `lint_exposition_and_prose`: Deterministically flags pipeline meta-jargon (`along the Z-axis`, raw Kelvin values in action prose, repeated wardrobe DNA restatements), muted math/physics self-narration, mixed metric/imperial distance units in dialogue, and climactic speeches that re-recite numerical log sequences from earlier beats.
4. **Human-Readable Clean Screenplay Layer (`.clean.md`):** Alongside `draft.nss.md` and `<title>.nss.md`, `render_clean_screenplay` generates `draft.clean.md` and `<title>.clean.md` with the boneyard header, beat telemetry (`> > ...`), `@`/`$` sigils, and `{zone}` tokens stripped so both human readers and the Stage 3 Logic Critic evaluate pure dramatic prose and dialogue.

---

## Adding New Genres

To add a new micro-video genre (e.g. `pipeline_noir` or `spatial_farce`):

1. Create a directory under `scripts/writer/genres/<new_genre_id>/`.
2. Add a `genre.json` file defining structural rules, part counts, target seconds, and word limits.
3. Add a golden `example.nss.md` file illustrating valid NSS syntax for that genre.
4. (Optional) Register custom architectural guidelines in `genre_prompts.py` (unknown genres automatically fall back to the universal base rules).

---

## Supported Genres

The generator supports **27 distinct NSS arena/format genres** (`--genre <id>` in both `main.py` and `ideation/ideate.py`):

| Genre ID (`--genre`)   | Format Name                     | Default Dramatic Engines                                                                                           | Default Story Genres                                   | Format & Staging Summary                                                                                                                                                     |
| ---------------------- | ------------------------------- | ------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `analog_horror`        | The Analog Horror               | All 5 engines (`_default`)                                                                                         | `horror`, `thriller`, `scifi`                          | Degraded VHS training tape with tape-wide camera profile (`%TAPE`), instructional `>CARD:` slides, corrupted recall (`>RECALL:`), and static interruption (`>SIGNAL LOST.`). |
| `bathysphere_descent`  | The Bathysphere Descent         | All 5 engines (`_default`)                                                                                         | `thriller`, `scifi`, `drama`, `horror`                 | Deep-sea 2-hander inside a 3m diving sphere descending past crush depth, with porthole bioluminescent blooms, sonar tracking, and ballast valves.                            |
| `bodycam_dispatch`     | The Bodycam Dispatch            | All 5 engines (`_default`)                                                                                         | `thriller`, `crime`, `drama`, `horror`                 | First-person tactical bodycam thriller following a solo patrol officer with flashlight cone illumination, timestamp OSDs, and dispatch audio beds.                           |
| `contact_drama`        | The Care & The Hold             | `relationship_faultline` (2x), `moral_dilemma`, `pressure_escalation`, `worldview_collision`                       | `drama`, `romance`, `thriller`, `dark_comedy`          | Intimate 2-person drama anchored by sustained hands-on physical tasks (tending a wound, taping hands, fitting a garment) and posture transitions.                            |
| `cursed_pawn_shop`     | The Cursed Pawn Shop            | All 5 engines (`_default`)                                                                                         | `horror`, `thriller`, `dark_comedy`, `drama`           | Anthology series format in one standing pawn shop with `== SERIES ==` persistence, `series_persists: true` fixtures, and `role: object_of_week` artifacts.                   |
| `deposition`           | The Deposition                  | 80% human-drama engines / 20% `epistemic_reversal`                                                                 | `drama`, `thriller`, `crime`, `dark_comedy`            | Legal 2-hander across a conference table with exhibit inspection (`role: exhibit`), `on_air: true \| false` record states, and verbatim read-backs.                          |
| `dinner`               | The Dinner                      | `relationship_faultline` (2x), `moral_dilemma`, `pressure_escalation`, `worldview_collision`, `epistemic_reversal` | `drama`, `dark_comedy`, `romance`, `thriller`          | Course-driven 2-hander across a dining table where 4 courses, glasses, and utensils carry interpersonal subtext and an earned turning point.                                 |
| `emergency_broadcast`  | The Emergency Broadcast         | All 5 engines (`_default`)                                                                                         | `thriller`, `drama`, `scifi`                           | Live breaking-news thriller at a studio desk with `== GRAPHICS ==` (`^NAME` ticker/lower thirds), `on_air: true \| false` modes, and `addressing_lens`.                      |
| `epistolary_drama`     | The Epistolary Drama            | `relationship_faultline`, `moral_dilemma`, `worldview_collision`, `epistemic_reversal`                             | `drama`, `romance`, `thriller`                         | Narration-carried story told through letters, voicemails, or transmissions (`>CARD:`, `presence: voiceover`) over montage imagery with zero blocking zones.                  |
| `family_ensemble`      | The Table & The Threshold       | `relationship_faultline` (2x), `moral_dilemma`, `pressure_escalation`, `worldview_collision`                       | `drama`, `dark_comedy`                                 | 4–5 person ensemble drama around shared tables or living rooms where every character speaks in every part and group framing carries shifting alliances.                      |
| `faux_nature_doc`      | The Faux Nature Doc             | `pressure_escalation`, `relationship_faultline`, `worldview_collision`                                             | `dark_comedy`, `drama`                                 | Wildlife/speculative documentary narration with species-level identities (`identity: species`), multi-biome montage sets, and `&MOTIFS`.                                     |
| `golden_hour_exterior` | Open Air & Daylight Reckoning   | `relationship_faultline` (2x), `moral_dilemma`, `worldview_collision`, `pressure_escalation`                       | `drama`, `romance`, `dark_comedy`, `thriller`          | 2–3 character drama staged entirely in an open-air daylight or golden-hour exterior with natural sun/shadow progression.                                                     |
| `heist_reconstruction` | The Heist Reconstruction        | `epistemic_reversal` (2x), `pressure_escalation`, `relationship_faultline`, `moral_dilemma`                        | `crime`, `thriller`, `dark_comedy`                     | Double-timeline heist walkthrough contrasting planned montage (`veracity: false`) against actual execution (`>RECALL:`) and synchronization `&MOTIFS`.                       |
| `impossible_places`    | The Impossible Places           | All 5 engines (`_default`)                                                                                         | `scifi`, `horror`, `thriller`, `drama`                 | Second-person immersive audio tour (`pov: true`) with voiceover guide and surreal shifting architectural spaces.                                                             |
| `interrogation`        | The Interrogation               | 80% human-drama engines / 20% `epistemic_reversal`                                                                 | `crime`, `thriller`, `drama`, `dark_comedy`            | Windowless institutional 2-hander across a steel table where spatial compression and a physical item force an alibi fracture, dilemma, or broken pact.                       |
| `midnight_dj`          | The Midnight Radio DJ           | All 5 engines (`_default`)                                                                                         | `drama`, `thriller`, `horror`, `dark_comedy`           | Graveyard FM radio host in a soundproof booth fielding live calls from a stormy highway network with ON AIR graphics and rain b-roll cutaways.                               |
| `noir_confession`      | The Noir Confession             | All 5 engines (`_default`)                                                                                         | `crime`, `thriller`, `drama`, `romance`                | Unreliable-narrator frame confession paired with `&MOTIFS` (`&NAME`), flashback cutaways (`presence: flashback_only`), and `mode: montage` / `veracity:` tags.               |
| `one_room_mystery`     | The One-Room Mystery            | `epistemic_reversal` (3x), `moral_dilemma`, `pressure_escalation`                                                  | `crime`, `thriller`, `drama`, `dark_comedy`            | Classic bottle mystery locked in a single room where dynamic staging, prop utility, and sharp dialogue unravel an alibi or hidden truth.                                     |
| `open_line`            | The Open Line                   | All 5 engines (`_default`)                                                                                         | `thriller`, `crime`, `drama`, `scifi`                  | Single-face phone-call thriller pairing an on-camera operator/negotiator with a `presence: voice_only` caller and audio-forensic cues.                                       |
| `oral_history`         | The Oral History                | `worldview_collision`, `relationship_faultline`, `moral_dilemma`, `epistemic_reversal`                             | `drama`, `dark_comedy`, `crime`                        | Rashomon-style multi-interviewee talking heads with `^LOWER_THIRD` graphics, `addressing_interviewer`, and b-roll fragments.                                                 |
| `security_cam`         | The Security Cam                | All 5 engines (`_default`)                                                                                         | `thriller`, `crime`, `horror`, `drama`                 | Multi-feed fixed surveillance mystery with `== CAMERAS ==` (`%CAM_NAME`), monotonic OSD timestamps, and `render_fidelity: below_noise_floor`.                                |
| `space_capsule`        | The Deep Space Capsule          | All 5 engines (`_default`)                                                                                         | `scifi`, `thriller`, `drama`                           | Single-occupant orbital/deep-space bottle thriller strapped into an acceleration couch with telemetry crises and Mission Control comms.                                      |
| `time_loop_room`       | The Time Loop Room              | All 5 engines (`_default`)                                                                                         | `scifi`, `thriller`, `dark_comedy`, `drama`, `romance` | Single-room reset loop with `== LOOP ==`, `persists: true` objects, cycle-specific `state(N):` overrides, and `>RESET.` reuse directives.                                    |
| `transit_ride`         | Closed Transit & Moving Vehicle | `relationship_faultline`, `moral_dilemma`, `pressure_escalation`, `worldview_collision`, `epistemic_reversal`      | `drama`, `romance`, `thriller`, `dark_comedy`          | Real-time 2–3 character drama inside a moving transit car with consistent direction-of-travel geometry and an approaching-stop countdown.                                    |
| `turing_session`       | The Turing Session              | All 5 engines (`_default`)                                                                                         | `scifi`, `thriller`, `drama`                           | Psychological 2-hander between an examiner and a synthetic or borderline subject across a stainless steel examination table.                                                 |
| `twist_tales`          | The Twist Tales                 | All 5 engines (`_default`)                                                                                         | `thriller`, `scifi`, `horror`, `dark_comedy`, `drama`  | Twilight Zone-style anthology with recurring limbo host (`scope: series`, `addressing_lens`) bookending standalone episodic worlds (`scope: episode`).                       |
| `walk_and_talk`        | The Walkthrough                 | `relationship_faultline` (2x), `pressure_escalation`, `moral_dilemma`, `worldview_collision`                       | `drama`, `dark_comedy`, `romance`, `thriller`          | Continuous real-time 2-person walk-and-talk moving across 3 physically connected rooms where every part visits at least 2 spaces.                                            |

---

## Directives & Zero-Cost Asset Reuse

NSS screenplays support declarative transition directives registered in `DIRECTIVE_REGISTRY`:

- `>RESET.`: Compiles to `asset_mode: 'reuse'` targeting the canonical wake shot ID (`shot_001`), completely eliminating redundant diffusion generation costs for loop resets while progressively compressing duration across iterations for rhythmic acceleration.
- `>RECALL: <beat_id>`: Compiles to `asset_mode: 'reuse'` targeting a prior memory or flashback shot.
- `>SIGNAL LOST.`: Compiles to `asset_mode: 'stock'` for static glitch/test card overlays.
- `>CARD: <text>`: Compiles to `asset_mode: 'typeset'` with `text_card_body` for FFmpeg text titling.
- `>FADE OUT.` / `>CUT.`: Standard transitions.

---

## Machine-Checkable Invariant Linter Codes

The strict NSS linter (`scripts/generator/linter.ts`) enforces the following multi-genre and structural invariants:

- `E001`–`E011`: Base cast, prop, set, zone, stub, axis, and field schema validations.
- `E012`: Camera is referenced (`%CAM_ID`) but never declared in `== CAMERAS ==`.
- `E013`: Missing camera binding in a surveillance script (when `== CAMERAS ==` is declared, every beat must have a valid `cam:` directive).
- `E014`: Timestamp monotonicity violation (for any camera feed, chronological timestamps must not decrease across linear beats).
- `E015`: Loop state mismatch (`state(N)` references a cycle number $N$ that has no corresponding `loop: N` beat directive).
- `E016`: Non-persistent prop missing from loop `reset_state`.
- `E017`: Anchor or motif references undeclared entity (prop, character, zone, or `&MOTIF`).
- `E018`: Part directive sequence integrity violation (must start at 1, be contiguous, monotonic, and complete across all beats).
- `E019`: Graphic overlay referenced (`^NAME`) in `gfx:` or action but never declared in `== GRAPHICS ==`.
- `E020`: Addressing lens violation (`addressing_lens` is only permitted during `on_air: true` beats in broadcast genres, or twist tales bookends).
- `E021`: Active graphics violation (graphics cannot be active during `on_air: false` backstage beats; must be `gfx: none`).
- `W001`–`W007`: Unused entities, wall completeness, missing voices (suppressed for `flashback_only`/`voiceover`/`species`), and axis blocking warnings (suppressed for montage/POV).
- `W008`: Targeted Fair Play clue audit (warns if solving clues or key props flagged `role: solving_clue` / `hero: true` / `role: object_of_week` / `role: exhibit` / `persists: true` are introduced only in the final part without earlier setup).
- `W009`: Missing part structure warning on v0.2+ screenplays.
- `W010`: Dialogue word count budget warning when spoken dialogue in a part exceeds 140 words (or 100 words on finale parts).
- `W011`: Emergency broadcast dual-mode warning when a part lacks either an on-air or off-air beat.

---

## Directory Structure

- `main.py`: CLI entry point, session coordinator, and interactive loop. Supports `--genre`, `--story`, `--prompt`, `--set-id`, `--axis`, and `--auto-complete`.
- `story_extractor.py`: Utility and CLI for extracting and querying 296 story ideas from `STORY_IDEAS.md` into `fixtures/story_matrix.json`.
- `ideation/`: Standalone story idea generator (`ideate.py`), its one-time data build (`build_data.py`) and filtered spark/archetype data (`data/`). Output goes to `ideas/` (`pool.json`, `selected/`, `selection_log.jsonl`, `dropped.jsonl`).
- `test_battery.py`: Automated benchmark and evaluation battery supporting tiered testing (`smoke`, `core`, `broad`, `full`).
- `genre_prompts.py`: Per-genre architect guidelines, causal validation prompts, and critic rules with universal fallback.
- `agent_config.py`: Multi-provider agent factory supporting Gemini (`LocalAgentConfig` defaulting to `GEMINI_THINKING_MODEL`, `ThinkingLevel.LOW` for structured schemas and `ThinkingLevel.MEDIUM` for freeform turns) and Ollama / Ollama Cloud (`OllamaAgentConfig` / `OllamaAgent`), logging usage and cost across Gemini, `$0` local GPU, and Ollama Cloud Pay-As-You-Go to `output/usage_ledger.jsonl`.
- `ollama_client.py`: Stdlib-only Ollama streaming client (`num_ctx` pinning for local 24 GB GPU, direct `https://ollama.com` or `ollama signin` daemon routing for `:cloud`/`-cloud`, schema/thinking HTTP `400` auto-fallbacks, Pydantic retry diagnostics, tool calling, and `/api/embed` with local hash fallback).
- `system_prompts.py`: System prompts for Narrative Architect, Screenplay Writer, Logic Critic, and Format Critic.
- `schemas.py`: Pydantic models for structured agent outputs (`StoryOutline`, `ProductionConstraintsSpec`, `CoverageSpec`, `CausalAudit`, `LogicAudit`, `FormatAudit`).
- `nss_compiler.py`: Deterministic NSS compiler generating Title Page and boneyard declaration blocks (`== CAST ==`, `== PROPS ==`, `== ZONES ==`, `== SETS ==`, `== LOOP ==`, `== CAMERAS ==`, `== GRAPHICS ==`, `== SERIES ==`, `== MOTIFS ==`, `== COVERAGE ==`) and automatic capability constraint resolution (`resolve_automatic_capability_constraints`).
- `tools.py`: Custom tool closures (`write_screenplay`, `lint_screenplay`, `query_standing_sets`, `read_genre_example`).
- `verify_script.py`: Verification critic pipeline coordinating LLM critics and the TypeScript NSS linter.
- `genres/`: Genre plugin directory containing all 27 supported genres and `STORY_IDEAS.md`. Each `genre.json` defines narrative rules, `capability_profile`, and `cinematic_tropes` mapping sets to visual cinema tropes and dressing kits.
- `fixtures/`: Pre-extracted fixtures including `story_matrix.json`.
- `evals/`: Directory where automated test battery reports (`eval_report.json`, `eval_report.md`) are saved.
- `output/`: Directory where approved screenplays and outlines are saved.

---

## Cinematic Tropes & Set Previs

All 27 short-form genres define `cinematic_tropes` in their `genre.json` specifications. These tropes map narrative situations to iconic visual cinema designs, lighting setups, dressing kits, and compatible action-zone archetypes rather than generic domestic or office rooms.

When `npx tsx scripts/generator/cli.ts compile-set-spec` compiles a screenplay into a `set_spec.json`, it includes trope definitions and dressing kits to guide the 3D set generator (`blender/sets/generator/`).
