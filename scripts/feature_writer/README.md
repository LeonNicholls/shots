# Feature Screenplay Development Harness (`scripts/feature_writer`)

Standalone, human-directed **feature-film screenplay development system** (90–120 pages, Fountain / Final Draft `.fdx`) built independently from the short-form NSS generator (`scripts/generator/`) and micro-video writer (`scripts/writer/`), with deterministic export bridges to NSS v0.2 and Project Overlord 3D sets.

## Architecture (Four Decoupled Layers)

1. **Layer 1 — Persistent World-State & Git/SQLite Spine (`runtime/`, `state/`)**
   - Isolated per-project Git repository (`git` commits/branches/rollbacks) paired with a durable SQLite state machine (`runtime/state.db`) supporting asynchronous human approval gates.
   - Overwrite-on-transition `EntityLedger`, `OpenObligationsLedger`, acyclic `CausalPlotDAG`, 6-family `StoryKG`, and `PersonaDossier` cards.
1. **Layer 2 — Dual-Mode Generation & Prefix-Stable Routing (`runtime/router.py`, `runtime/workflow.py`, `engine/`)**
   - **Tiered Model Router & Prefix Caching:** Routes across `frontier` (`gemini-4-neon`, capped thinking budget), `workhorse` (`gemini-helium`), `fast` (`gemini-helium`), and `decision` (`gemini-decision-2`) across Gemini, OpenAI, Anthropic, Ollama, or offline `MockProvider`, with `PrefixCacheTracker`, `--max-cost-usd` hard budget caps, `estimate` cost model, and `usage_ledger.jsonl` logging.
   - **Phase A Macro Architect & S2 Fork Search:** `ShowrunnerArchitect` generates 6 progressive-disclosure MUSE artifacts (`01_charter` → `06_beat_cards`), enforcing location/subplot/flashback/Act-II invariants; `ForkSearchEngine` runs 5 distinct authorial priors with negative early exit and embedding-dissimilarity pruning.
   - **Phase B Knowledge-Masked Character-Actor Sandbox:** `CharacterActorSandbox` isolates each speaking actor to only its own `PersonaDossier`, private scene objective, and `known_fact_ids` while a `DirectorAgent` + `StallCounter` drive 4–8 dramatic beats; `ScreenplayWriterAgent` translates transcripts to visual Fountain; `StateUpdaterAgent` commits diffs transactionally only after continuity passes.
1. **Layer 3 — Adversarial Verification Stack (`verify/`)**
   - **Phase 1–3 (Implemented):** Deterministic Fountain AST parser/12pt Courier paginator, lossless `.fdx` XML compiler/importer, Screenplay Physics Linter (Stephen Follows 2026 genre-adjusted runtime, 1/8ths, dense action, flashback cap ≤15, Act II agency), Line-Producer Breakdown/Schedule Engine, ConStory-Bench 5-category `ContinuityAuditor`, `100-Endings` Narrative Tension Probe (`tension_probe.py`), Blind Masked-ID Speaker Verification & StoryScope/Subtext Probe (`voice_subtext_probe.py`), De-Biased `CrossFamilyCoveragePanel` (`A/B` + `B/A` position swap, quote-first CoT, discrete studio verdicts), and Dual Human-Reader Calibration (`human_coverage.py`).
1. **Layer 4 — Three-Timescale Continual Learning (`learning/`)**
   - **Phase 2–4 (Implemented):** `FastRevisionEngine` (MUSE 3-scope escalation), HiMeco $K=5$ localizer & Anchor Counterfactual Admission Gate (`anchor_gate.py`: `0.05` / `0.12` bit thresholds + platitude rejection), `Genre × Budget-Tier × Narrative-Stage` Sharded `ACEPlaybookCurator` (`playbooks.py`), Offline `HarnessEvolver` (`evolver.py`) behind a strict `VerifierFirewall` integrated with `scripts/sim/schema.py`, and License-Hygienic Slow-Loop Corpus Export (`corpus_export.py`: POLARIS 1+5 GRPO group builder, SERGE diversity metric, license enforcement, `DynamicPenaltyBuffer`).

## CLI Command Reference

All commands are invoked via `python3 -m scripts.feature_writer.cli <command> ...` (use `--no-batch` to opt out of default 50%-discount Batch API execution for multi-request fan-out stages; sequential single calls always use standard synchronous endpoints). Live timestamped progress logs stream to `stderr` (suppress with `-q`/`--quiet` or raise detail with `-v`/`--verbose`), while final structured JSON is written cleanly to `stdout`.

| Command                  | Category                  | Description                                                                                                                                                          | Key Flags / Args                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| :----------------------- | :------------------------ | :------------------------------------------------------------------------------------------------------------------------------------------------------------------- | :--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `init`                   | Project & Git State       | Initialize an isolated feature or limited-series project (Git + SQLite + workspace directories)                                                                      | `project_dir`, `--slug` (req), `--format` (`feature`\|`limited_series`), `--genre` (`thriller`), `--tier` (`bottle_series`\|`low_indie`), `--episodes`, `--chapters-per-episode`, `--max-locations`, `--max-on-camera-cast`, `--prefer-catalog-sets`, `--title`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| `status`                 | Project & Git State       | Print current workflow state, stage, cost total, and project metadata                                                                                                | `project_dir`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `branch`                 | Project & Git State       | Create and check out a new Git branch in the project repo                                                                                                            | `project_dir`, `branch_name`, `--from-ref` (`HEAD`)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| `rollback`               | Project & Git State       | Safely roll back the project repo to a commit SHA after creating a backup branch                                                                                     | `project_dir`, `commit_sha`, `--backup-branch`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `approve`                | Project & Git State       | Record a human approval gate (`outline`, `treatment`, or `polish`)                                                                                                   | `project_dir`, `--gate` (req), `--notes`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `pitch`                  | Concept Ideation          | Generate a diverse "Familiar Frame x Unexpected Lens" slate of producible bottle-series concepts                                                                     | `out_dir`, `--count` (`6`), `--oversample` (`2.0`), `--engine`, `--lens-family`, `--genre`, `--seed` (`random`), `--provider`, `--plan-model`, `--plan-models`, `--fast-model`, `--critic-model`, `--embed-model`, `--punchup`, `--punchup-model`, `--catalog-only`, `--min-set-tier` (`any`\|`early_overlord`\|`modern`), `--max-overlord-builds`, `--batch`/`--no-batch` (default: `--no-batch`), `--catalog`, `--max-cost-usd`, `--mock`                                                                                                                                                                                                                                                                                                                                                    |
| `select-concept`         | Concept Ideation          | Record a human concept pick from a generated slate into `selection_log.jsonl`                                                                                        | `slate_dir`, `--concept-id` (req), `--notes`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| `estimate`               | Planning & Drafting       | Estimate baseline vs. `--batch` LLM token cost for a feature or limited-series run before planning                                                                   | `--scenes` (`55`, or `30` for `limited_series`), `--format` (`feature`\|`limited_series`), `--batch` / `--no-batch` (default: `--batch`)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `plan`                   | Planning & Drafting       | Run Phase A planning (`ShowrunnerArchitect`, fork search, Red-Team Gate, budget check)                                                                               | `project_dir`, `--premise` (req), `--mock`, `--provider` (`gemini`), `--auto-approve`, `--no-forks`, `--no-redteam-gate`, `--max-cost-usd`, `--batch`/`--no-batch`, `--catalog`, `--playbooks-dir`, `--skip-budget-gate`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `draft`                  | Planning & Drafting       | Run Phase B scene drafting (`CharacterActorSandbox`, writer, state updater, optional probes)                                                                         | `project_dir`, `--scene`, `--scenes`, `--episode`, `--mock`, `--provider` (`gemini`), `--max-cost-usd`, `--batch`/`--no-batch`, `--llm-audit`, `--playbooks-dir`, `--run-probes`, `--tension-rollouts` (`12`), `--coverage-judges`, `--drafting-family` (`gemini`)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `resume`                 | Planning & Drafting       | Resume a paused durable `FeatureWorkflow` run from the SQLite checkpoint                                                                                             | `project_dir`, `--mock`, `--provider` (`gemini`), `--auto-approve`, `--no-redteam-gate`, `--max-cost-usd`, `--batch`/`--no-batch`, `--playbooks-dir`, `--run-probes`, `--tension-rollouts` (`12`), `--coverage-judges`, `--drafting-family` (`gemini`)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| `run`                    | Planning & Drafting       | End-to-end automated run (`init` → `plan`/Pilot-First → `draft` → `--showrunner-model` → verify/audit → `--auto-revise` → `--punchup` → `--shoot-silence` → exports) | `project_dir`, `--premise`, `--slug`, `--format`, `--genre`, `--tier`, `--episodes`, `--chapters-per-episode`, `--max-locations`, `--max-on-camera-cast`, `--prefer-catalog-sets`, `--provider`, `--plan-model`, `--draft-model`, `--sandbox-model`, `--fast-model`, `--tension-model`, `--voice-model`, `--polish-model`, `--showrunner-model`, `--showrunner-polish`, `--pilot-first`/`--no-pilot-first`, `--punchup`, `--punchup-model`, `--shoot-silence`/`--no-shoot-silence`, `--season-audit`, `--coverage-judges`, `--strict-cross-family`, `--auto-approve`/`--pause-gates`, `--no-redteam-gate`, `--auto-revise`, `--revise-scope` (`auto`\|`scene`\|`episode`), `--max-revise-episodes` (`6`), `--max-revise-rounds` (`2`), `--max-revise-scenes` (`6`), `--max-cost-usd`, `--mock` |
| `revise`                 | Planning & Drafting       | Episode-level (default for `limited_series`) or scene-level surgical revision with `--season-audit` & coverage notes                                                 | `project_dir`, `--scope` (`auto`\|`scene`\|`episode`), `--episodes`, `--scenes`, `--max-episodes` (`6`), `--max-scenes` (`6`), `--season-audit`, `--provider`, `--model`, `--coverage-judges`, `--run-coverage`, `--fresh-before-coverage`, `--re-export`, `--dry-run`, `--catalog`, `--max-cost-usd` (`5.0`), `--batch`/`--no-batch`, `--mock`                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| `punchup`                | Planning & Drafting       | Plot-locked Comedy / Subtext / Spoken-Rhythm Punch-Up pass on locked episodes (enforces exhibit/clock/continuity Plot-Lock Guard)                                    | `project_dir`, `--episodes`, `--provider`, `--model`, `--dry-run`, `--max-cost-usd` (`5.0`), `--batch`/`--no-batch`, `--mock`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `shoot-silence`          | Planning & Drafting       | Plot-locked Director's Shoot-the-Silence & Timing-Trim pass ("enter late, leave early"; converts spoken buttons to visual/prop/sound buttons)                        | `project_dir`, `--episodes`, `--provider`, `--model`, `--force`, `--dry-run`, `--max-cost-usd` (`5.0`), `--batch`/`--no-batch`, `--mock`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `table-read`             | Analysis & Physics        | Lint spoken performability (breath overload, nested paper prose, rhythm clones, crowding) & optionally synthesize Higgs v3 Voice Clone, Gemini 3.8 TTS, or Kokoro TTS audio (`--tts`) | `target`, `--episode` (`1`), `--tts`, `--engine` (`higgs3`\|`gemini`\|`kokoro`, default `higgs3`), `--tts-model` (`gemini-3.8-flash-tts`), `--gemini-voices-catalog` (`references/gemini_tts_voices.json`), `--refresh-gemini-voices`, `--tts-concurrency` (`4`), `--voices-catalog` (`voices/voices.json`), `--voice-pool` (`auto`\|`common_voice`\|`omnivoice`), `--tags` (`auto`\|`llm`\|`heuristic`\|`none`), `--tag-model` (default `gemini:gemini-helium` / `ollama:qwen4:35b-a3b-q4_K_M`), `--from-cue-sheet`, `--seed`, `--no-cache`, `--max-cost-usd`, `--narrate`/`--no-narrate` (default: `--narrate`), `--dialogue-only`, `--narrator-voice`, `--comfy-url`, `--workflow`, `--pause-ms`, `--out-dir`, `--mock` |
| `audit-season`           | Analysis & Physics        | Run 1-pass Whole-Season Continuity, Prop-Custody, Speaker & Arc Audit                                                                                                | `project_dir`, `--provider`, `--model`, `--max-cost-usd` (`5.0`), `--batch`/`--no-batch`, `--mock`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `parse`                  | Analysis & Physics        | Parse a `.fountain` file into structural JSON and 12pt Courier pagination counts                                                                                     | `fountain_file`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| `verify-physics`         | Analysis & Physics        | Check screenplay physics (page/runtime targets, scene caps, format lint)                                                                                             | `target` (`.fountain` or project dir), `--genre`, `--tier`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `breakdown`              | Analysis & Physics        | Generate line-producer production breakdown, stripboard, and Blender set coverage                                                                                    | `target`, `--genre`, `--tier`, `--catalog` (`blender/standing_sets_catalog.json`)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| `audit-continuity`       | Analysis & Physics        | Audit a scene against Layer 1 ledgers (`EntityLedger`, `OpenObligationsLedger`, `CausalPlotDAG`)                                                                     | `project_dir`, `--scene` (`S001`), `--llm`, `--mock`, `--batch`/`--no-batch`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| `eval`                   | Evals & Quality Probes    | Run the golden benchmark suite offline and report deterministic gate metrics                                                                                         | `--manifest` (`scripts/feature_writer/evals/golden_manifest.json`), `--out-dir`, `--catalog`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| `probe-tension`          | Evals & Quality Probes    | Run `100-Endings` Monte Carlo sequence-end tension and predictability probe                                                                                          | `target`, `--sequences` (`8`), `--rollouts` (`20`), `--mock`, `--provider` (`ollama`), `--batch`/`--no-batch`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `probe-voice`            | Evals & Quality Probes    | Run blind masked-ID speaker attribution and character voice distinctiveness checks                                                                                   | `target`, `--min-lines` (`3`), `--llm`, `--mock`, `--batch`/`--no-batch`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `coverage-panel`         | Evals & Quality Probes    | Run de-biased cross-family coverage readers and rubric scoring                                                                                                       | `target`, `--drafting-family` (`gemini`), `--judges` (`openai,anthropic`), `--allow-same-family-fallback`, `--mock`, `--batch`/`--no-batch`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| `ingest-human-coverage`  | Evals & Quality Probes    | Aggregate human reader coverage JSON/Markdown reports for dual triangulation                                                                                         | `reports` (1+ paths), `-o`/`--output`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `playbook-retrieve`      | Evals & Quality Probes    | Query `Genre × Budget-Tier × Narrative-Stage` sharded ACE playbooks                                                                                                  | `playbooks_dir`, `--genre` (req), `--tier` (req), `--stage` (req), `--query`, `--top-k` (`8`)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `export-fdx`             | Export & Pipeline Handoff | Export lossless Final Draft `.fdx` (plus optional per-episode `.fdx`)                                                                                                | `target`, `-o`/`--output` (req), `--draft-preview`, `--per-episode`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| `export-training-corpus` | Export & Pipeline Handoff | Filter and export license-hygienic POLARIS/SERGE RL training trajectories                                                                                            | `input_json`, `-o`/`--output` (req), `--manifest-out`, `--quarantine`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `export-nss`             | Export & Pipeline Handoff | Bridge a scene (`--scene`), episode (`--episode`/`--all-episodes`), or chapters (`--all-chapters`) into NSS v0.2                                                     | `target`, `--scene` \| `--episode` \| `--all-episodes` \| `--all-chapters`, `-o`/`--output` (req), `--catalog`, `--enrich`, `--provider`, `--mock`, `--max-cost-usd`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| `export-set-specs`       | Export & Pipeline Handoff | Export Overlord-ready `{"sets": [...]}` JSON for missing or below-tier feature locations                                                                             | `target`, `-o`/`--output` (req), `--catalog`, `--upgrade-below-tier` (`none`\|`early_overlord`\|`modern`, default: `early_overlord`), `--enrich`, `--provider`, `--mock`, `--max-cost-usd`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `sync-set-ids`           | Export & Pipeline Handoff | Deterministically sync finalized Overlord set IDs into `state/entities.json`, `exports/episodes/*.nss.md`, and `exports/season_manifest.json` (zero LLM cost)        | `target`, `--set-spec` (repeatable), `--nss` (repeatable), `--sets-dir` (`blender/sets`), `--catalog`, `--dry-run`, `--allow-unbuilt`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |

## CLI Parameter Values (`--genre` and `--tier`)

### `--tier` (Budget Tier)

Strictly validated against `VALID_BUDGET_TIERS` (`scripts/feature_writer/state/schemas.py`) and `TIER_PAGES_PER_DAY` (`scripts/feature_writer/verify/line_producer.py`). Sets the Line-Producer shoot-day baseline, location cap, and schedule cap:

| Tier (`--tier`)         | Target Budget | Pages / Shoot Day | Max Unique Locations | Max Shoot Days |
| ----------------------- | ------------: | ----------------: | -------------------: | -------------: |
| `bottle_series`         |       $50,000 |               8.0 |                    4 |             14 |
| `micro`                 |      $250,000 |               7.0 |                    8 |             16 |
| `low_indie` _(default)_ |    $2,500,000 |               5.0 |                   18 |             25 |
| `pro_indie`             |   $12,000,000 |               4.0 |                   30 |             36 |
| `studio`                |   $65,000,000 |               2.5 |                   60 |             65 |

### `--genre` (Genre Presets)

Calibrated in `BudgetCharter.for_preset` and `FOLLOWS_2026_PPM` (`scripts/feature_writer/verify/physics_linter.py`, based on Stephen Follows's 2026 empirical benchmark across 2,520 produced films). Any custom genre string is also accepted and falls back to `90–120` pages and `1.10` pages/minute:

| Genre (`--genre`)      | Target Page Envelope | Stephen Follows 2026 Ratio (Pages / Min) |
| ---------------------- | :------------------: | ---------------------------------------: |
| `comedy`               |        90–102        |                                     1.15 |
| `romcom`               |        90–102        |                                     1.15 |
| `dark_comedy`          |        90–102        |                                     1.15 |
| `horror`               |        90–102        |                                     1.12 |
| `thriller` _(default)_ |       105–120        |                                     1.12 |
| `crime`                |       105–120        |                                     1.11 |
| `courtroom_drama`      |       105–120        |                                     1.10 |
| `drama`                |       105–120        |                                     1.08 |
| `scifi`                |        90–120        |                                     1.08 |
| `historical_drama`     |       105–120        |                                     1.05 |
| `action`               |        90–120        |                                     1.05 |
| `war`                  |        90–120        |                                     0.95 |
| `musical`              |        90–120        |                                     0.95 |

---

## Typical End-to-End CLI Usage & Pipeline Handoff

Below is the standard human-directed workflow from project initialization through Blender 3D set synthesis and Shots Director rendering. Single sequential LLM calls always run against standard synchronous endpoints with exponential-backoff retry on transient `429`/`5xx` errors (Flex tier is intentionally avoided due to frequent `503` unavailability), while `--batch` (**enabled by default**; opt out via `--no-batch`) routes multi-request fan-out stages (`ForkSearchEngine` rollouts & predictability checks, `100-Endings` `tension_probe` rollouts, and `coverage_panel` pairwise comparisons) to Gemini's asynchronous Batch API (`batchGenerateContent`) for 50% off. The CLI automatically loads the repository top-level `.env` (`GEMINI_API_KEY`, `GEMINI_THINKING_MODEL`, `GEMINI_MODEL`, `GEMINI_FAST_MODEL`, `GEMINI_DECISION_MODEL`, `GEMINI_EMBEDDING_MODEL`, `OLLAMA_HOST`, `OLLAMA_API_KEY`, `OLLAMA_CLOUD_HOST`, `OLLAMA_LLM_MODEL`, `OLLAMA_THINKING_MODEL`, `OLLAMA_FAST_MODEL`, `OLLAMA_DECISION_MODEL`, optional `OLLAMA_EMBEDDING_MODEL`, and `OPENAI_API_KEY`). Setting `OLLAMA_DECISION_MODEL=nimble` (or `tev1`, `clef`, `clef-flash`) automatically routes `decision`-tier gates (`anchor_gate` counterfactual replay and `fork_search` negative early exit) to Ollama's `/v1/systemone` System One endpoint instead of `/api/chat`, and setting `OLLAMA_EMBEDDING_MODEL=embeddinggemma-2` routes `router.embed()` (`fork_search` diversity and `tension_probe` clustering) to Ollama's batch `/api/embed` endpoint instead of local hash embeddings. Replace `--mock` with a live provider (`--provider gemini`, `--provider ollama`, or `--provider openai`) when running without mock mode, keeping `--max-cost-usd` set for cloud providers.

### 0. One-Command Automated Run (`run`)

`run` automates the whole-feature workflow from project initialization through Final Draft `.fdx` and Project Overlord `overlord_set_specs.json` export (crash-resumable on an existing project directory), stopping before per-scene `.nss.md` / Blender Overlord / Shots Director handoff.

#### Model Selection Parameters

Each model parameter accepts a **provider** (`gemini`, `openai`, `anthropic`, `ollama`, `mock`), an explicit **`provider:model`** spec (including multi-colon Ollama tags like `ollama:qwen4:35b-a3b-q4_K_M`), or a bare cloud model name (`gemini-4-argon`, `gpt-6.2-sol`, `claude-sonnet-5.5`). Passing a bare provider uses that provider's `.env`/default tier mapping (`FRONTIER` / `WORKHORSE` / `FAST` / `DECISION`), whereas `provider:model` pins generation calls for that stage to the named model.

| Flag                    | Default                           | Stage(s) Controlled                                                                        | Notes                                                                                                                                                                                        |
| :---------------------- | :-------------------------------- | :----------------------------------------------------------------------------------------- | :------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `--provider`            | `gemini`                          | Default provider for any omitted stage flag                                                | Sets default tier mapping & fallback behavior when other `--*-model` flags are omitted.                                                                                                      |
| `--plan-model`          | `--provider`                      | Phase A `ShowrunnerArchitect` (`01_charter` → `06_beat_cards` + `ForkSearchEngine`)        | High-reasoning stage; e.g. `gemini:gemini-4-argon` or `ollama:qwen4:35b-a3b-q4_K_M`.                                                                                                         |
| `--draft-model`         | `--provider`                      | `ScreenplayWriterAgent`, `FastRevisionEngine`, `--enrich-set-specs` (plus sandbox default) | Drives Fountain scene prose, revisions, and default sandbox turns; e.g. `gemini:gemini-4-neon` or `ollama:inkling-2-mini`.                                                                   |
| `--sandbox-model`       | `--draft-model`                   | Phase B `CharacterActorSandbox` JSON (`director_turn`, `actor_turn`)                       | Ideal for routing structured JSON improv turns away from prose-first models (e.g. `ollama:gemma4:26b` or `ollama:qwen4:35b-a3b-q4_K_M`). Auto-falls back to `--fast-model` on JSON failures. |
| `--fast-model`          | `--draft-model`                   | Deterministic Phase B extraction (`StateUpdaterAgent` `state_diff`, `ContinuityAuditor`)   | Ollama automatically sends `"think": false` on `state_diff`, `continuity_audit`, `director_turn`, `actor_turn`, and `fast`-tier calls (unlocking thinking only on retries if needed).        |
| `--tension-model`       | `--draft-model`                   | `100-Endings` `TensionProbe` Monte Carlo rollouts                                          | Ideal for cheap/local throughput (`ollama:qwen4:35b-a3b-q4_K_M` or `gemini:gemini-helium`).                                                                                                  |
| `--voice-model`         | _(deterministic only)_            | Optional LLM subtext & on-the-nose probe (`probe-voice --llm`)                             | Omit for fast deterministic stylometry only; set e.g. `gemini:gemini-helium` or `ollama:qwen4:35b-a3b-q4_K_M` to enable LLM subtext scoring.                                                 |
| `--preset`              | _(none)_                          | Role-specialized model bundle (`cine-mas`)                                                 | Applies CINE-MAS open-weight + frontier defaults (`kimi-k3.1-pro:cloud` prose/showrunner/punchup, `glm-5.4:cloud` antagonist turns, `gemma4:cloud` ensemble sandbox, `deepseek-v4.1-flash:cloud` fast/tension, `gemini-4-neon` plan/audits) for any flag not explicitly set. |
| `--antagonist-model`    | `--sandbox-model`                 | Uncensored egoist/antagonist `actor_turn` calls in `CharacterActorSandbox`                 | Triggered automatically when `PersonaDossier.is_transgressive_role` (`egoist` / antagonist) is true; e.g. `ollama:glm-5.4:cloud`.                                                           |
| `--audit-model`         | `--voice-model` / `--plan-model`  | *DuoDrama* `ExReflect` cold-reader subtext probe & season continuity audits                | Routes subtext/tell verification and season audits to a high-reasoning model (`gemini:gemini-4-neon`) separate from prose drafting.                                                         |
| `--polish-model`        | `--voice-model` / `--draft-model` | Optional Stage-2 per-scene dialogue polish (`dialogue_polish`)                             | Auto-disabled when `--showrunner-model` is active unless `--dialogue-polish` is passed explicitly.                                                                                           |
| `--showrunner-model`    | _(disabled)_                      | Frontier whole-episode Showrunner polish (`polish_episode_showrunner`) & `--season-audit`  | e.g. `gemini:gemini-4-neon`. Polishes each 5-chapter episode holistically and auto-skips per-scene `dialogue_polish` unless `--dialogue-polish` is passed.                                   |
| `--coverage-judges`     | _(auto-resolved)_                 | Cross-family `CrossFamilyCoveragePanel` evaluation (comma-separated specs)                 | Auto-resolves: distinct configured cloud provider → distinct Ollama model family (`qwen` vs `llama`/`inkling`/`gemma`) → same-family alternate model with warning.                           |
| `--strict-cross-family` | `false`                           | Strict enforcement for `--coverage-judges`                                                 | Raises `CrossFamilyViolationError` instead of falling back to an alternate same-family model (note: local `gemma*` counts as `gemini` family for bias isolation).                            |

```bash
# Single-command run using hybrid cloud + local providers/models
python3 -m scripts.feature_writer.cli run projects/the_midnight_ledger \
  --premise "An internal auditor uncovers a forged midnight archive log that implicates her mentor." \
  --genre thriller \
  --tier low_indie \
  --plan-model gemini:gemini-4-argon \
  --draft-model gemini:gemini-4-neon \
  --fast-model gemini:gemini-helium \
  --tension-model ollama:qwen4:35b-a3b-q4_K_M \
  --coverage-judges openai:gpt-6.2-sol \
  --max-cost-usd 25.00

# Local-only Ollama hybrid run (cross-family local judge; recommend OLLAMA_CONTEXT_LENGTH=32768 on 24GB GPUs)
python3 -m scripts.feature_writer.cli run projects/my_feature \
  --premise "A machine learning engineer auditing token-usage anomalies uncovers a scrubbed inference log." \
  --genre thriller \
  --tier low_indie \
  --plan-model ollama:qwen4:35b-a3b-q4_K_M \
  --draft-model ollama:inkling-2-mini \
  --fast-model ollama:qwen4:35b-a3b-q4_K_M \
  --tension-model ollama:qwen4:35b-a3b-q4_K_M \
  --coverage-judges ollama:gemma4:26b

# Ollama Cloud (`:cloud` / `-cloud`) Pay-As-You-Go run (routes directly to https://ollama.com when OLLAMA_API_KEY is set, or via `ollama signin` daemon when unset; keeps local OLLAMA_EMBEDDING_MODEL / OLLAMA_DECISION_MODEL local)
python3 -m scripts.feature_writer.cli run projects/my_feature \
  --premise "A machine learning engineer auditing token-usage anomalies uncovers a scrubbed inference log." \
  --genre thriller \
  --tier low_indie \
  --provider ollama \
  --plan-model ollama:kimi-k3.1-pro:cloud \
  --draft-model ollama:mistral-large-4:cloud \
  --fast-model ollama:glm-5.3-flash:cloud \
  --tension-model ollama:deepseek-v4.1-flash:cloud \
  --voice-model ollama:mistral-large-4:cloud \
  --coverage-judges ollama:deepseek-v4.1-flash:cloud,ollama:gpt-oss:120b-cloud \
  --max-cost-usd 25.00
```

> **Ollama Cloud Notes:**
>
> - When `OLLAMA_API_KEY` is set in `.env` (or environment), `:cloud` / `-cloud` models automatically strip the `-cloud`/`:cloud` suffix and post to `OLLAMA_CLOUD_HOST` (`https://ollama.com`) with `Authorization: Bearer $OLLAMA_API_KEY`. When `OLLAMA_API_KEY` is unset, they forward through your local `OLLAMA_HOST` (`http://127.0.0.1:11434`, requiring `ollama signin`). Meanwhile, local `OLLAMA_EMBEDDING_MODEL` (`embeddinggemma-2`) and `OLLAMA_DECISION_MODEL` (`nimble`) stay on `OLLAMA_HOST`.
> - Includes automatic exponential-backoff retries on transient `429`/`5xx`/network errors, automatic `think` parameter fallback (e.g. `"think": "low"` for `gpt-oss` or omitting `"think"` if rejected with HTTP `400`), and Pay-As-You-Go cost accounting + `--max-cost-usd` budget enforcement (including DeepSeek off-peak UTC rates).

### 0b. Hybrid Pitch Lab & Contained 6-Episode Limited Series (`pitch` -> `--concept-file`)

Generate a diverse slate crossing 12 `shots`-viable streaming engines across 5 dramatic modes (`epistemic_mystery`, `leverage_duel`, `pressure_escalation`, `moral_dilemma`, `relationship_faultline`) with 3 unexpected-lens families (`genre_mashup`, `tonal_inversion`, `structural_constraint`). Each engine samples from spatially coherent `arena_clusters` covering all interior catalog sets (readiness-weighted toward `modern` > `early_overlord` > `legacy_procedural`, with `--min-set-tier any|early_overlord|modern` defaulting to `any` and `--max-overlord-builds` to cap bespoke + legacy builds), runs Pass 1 concurrently across distinct remote `--plan-models` (keeping local Ollama models serialized), canonicalizes near-exact catalog aliases, and enforces the **"2 Catalog + up to 1 Bespoke Hero Set"** budget policy (`--catalog-only` disables bespoke rooms). `pitch` defaults to synchronous execution (`--no-batch`) for fast slates, `--seed random` (persisting the resolved integer seed in `slate.json`/`slate.md`), and `2x` over-generation (`--oversample 2.0`) filtered through adversarial triage (`--critic-model`), intra-slate skeleton clone pruning + quality ranking (`ranked_ids`), embedding + structural-diversity MMR (`--embed-model`), and optional Pass 5 showrunner punch-up (`--punchup` / `--punchup-model`, fed Pass 3 critic notes):

```bash
# 1. Generate a 6-concept multi-model slate grounded in blender/standing_sets_catalog.json
python3 -m scripts.feature_writer.cli pitch projects/slate_02_v2 \
  --count 6 --oversample 2 \
  --plan-models gemini:gemini-4-neon,ollama:kimi-k3.1-pro:cloud,ollama:deepseek-v4.1-flash:cloud,ollama:inkling-2-mini \
  --fast-model ollama:deepseek-v4.1-flash:cloud \
  --critic-model openai:gpt-6.2-sol \
  --embed-model ollama \
  --max-cost-usd 1.50

# 2. Pick a concept from projects/slate_02_v2/slate.md and run the 6-episode season
python3 -m scripts.feature_writer.cli select-concept projects/slate_02_v2 --concept-id <concept_id>
python3 -m scripts.feature_writer.cli run projects/<concept_id> \
  --concept-file projects/slate_02_v2/concepts/<concept_id>.json \
  --max-cost-usd 25.00
```

Or launch a contained limited series directly from a custom premise (`--format limited_series`, defaults `--tier` to `bottle_series`: 6 episodes × 10–12 min, 5 × 2-min epistemic-reversal chapters per episode, ≤4 standing sets preferring `blender/standing_sets_catalog.json`, ≤4 `on_camera` cast + up to 3 `voice_only` remote speakers). In addition to `full_script.fountain`, season `.fdx`, and `overlord_set_specs.json`, `run` emits `exports/season_manifest.json`, `exports/episodes/ep01.fdx`..`ep06.fdx`, and multi-scene `exports/episodes/ep01.nss.md`..`ep06.nss.md`. Both `run` and `revise` also append a deterministic `$0` `next_steps` block to `exports/run_report.json` / `exports/revise_report.json` (and log a compact summary to `stderr`) showing gate status (`ready_for_production`, `optional_polish`, or `needs_revision`), whether `revise` or Overlord set generation/`sync-set-ids` is needed, and exact copy-pastable next commands:

```bash
python3 -m scripts.feature_writer.cli run projects/line_4b_wiretap \
  --premise "A forensic audio analyst intercepts a scrubbed mirror wiretap pointing to her own deputy director." \
  --format limited_series \
  --genre thriller \
  --tier bottle_series \
  --max-cost-usd 25.00
```

### 1. Initialize Project & Estimate Compute Cost

```bash
# Estimate bottom-up multi-tier API cost before starting (--batch 50% discount is ON by default; pass --no-batch for sync)
python3 -m scripts.feature_writer.cli estimate --scenes 55

# Initialize an isolated per-project Git repository + SQLite state machine
python3 -m scripts.feature_writer.cli init projects/the_midnight_ledger \
  --slug the_midnight_ledger \
  --genre thriller \
  --tier low_indie \
  --title "The Midnight Ledger" > log.txt 2>&1
```

### 2. Phase A — Macro Architecture, Human Review Gates & Budget Gate

`plan` runs the 6-artifact MUSE architect (`01_charter.json` → `06_beat_cards.json`), pauses at human gates (`gate_01_charter`, `gate_04_spine`, `gate_06_beats`) so you can inspect or edit the JSON files in `plan/` and `state/`, and enforces the deterministic Line-Producer location/schedule gate (`plan/07_pre_draft_breakdown.json`) before drafting begins:

```bash
# Start Phase A (pauses at gate_01_charter; pass --playbooks-dir to inject sharded ACE bullets)
python3 -m scripts.feature_writer.cli plan projects/the_midnight_ledger \
  --premise "An internal auditor uncovers a forged midnight archive log that implicates her mentor." \
  --max-cost-usd 10.00 \
  --mock

# Inspect/edit plan/01_charter.json, then approve and resume through gate_04_spine & gate_06_beats
python3 -m scripts.feature_writer.cli approve projects/the_midnight_ledger --gate gate_01_charter --notes "Charter locked"
python3 -m scripts.feature_writer.cli resume projects/the_midnight_ledger --max-cost-usd 10.00 --mock

python3 -m scripts.feature_writer.cli approve projects/the_midnight_ledger --gate gate_04_spine --notes "Midpoint fork approved"
python3 -m scripts.feature_writer.cli resume projects/the_midnight_ledger --max-cost-usd 10.00 --mock

python3 -m scripts.feature_writer.cli approve projects/the_midnight_ledger --gate gate_06_beats --notes "Beat cards approved"
```

_(If `plan/07_pre_draft_breakdown.json` flags `blocked_by_line_producer`, consolidate locations in `plan/02_world_rules.json` / `plan/06_beat_cards.json` before drafting, or pass `--skip-budget-gate` on `plan` to override.)_

### 3. Phase B — Scene Drafting, Verification Probes & Branching

Draft scenes through the knowledge-masked `CharacterActorSandbox` and transactional `StateUpdaterAgent`, running sequence-boundary tension/voice probes and cross-family coverage checks (`--run-probes --coverage-judges openai`):

```bash
# Draft all remaining scenes (crash-resilient; skips scenes already committed in SQLite)
python3 -m scripts.feature_writer.cli resume projects/the_midnight_ledger \
  --run-probes \
  --tension-rollouts 12 \
  --coverage-judges openai \
  --drafting-family gemini \
  --max-cost-usd 25.00 \
  --mock

# Standalone Stage-2 Dialogue Subtext, Top/Tail Trim & Silent Pass (on existing projects)
# Preview changes to exports/dialogue_polish_preview/ without modifying scenes:
python3 -m scripts.feature_writer.cli polish-dialogue projects/my_feature_cloud --scenes S01,S02,S03 --model ollama:deepseek-v4.1-flash:cloud --dry-run
# Apply polish in place + commit to project Git:
python3 -m scripts.feature_writer.cli polish-dialogue projects/my_feature_cloud --model ollama:deepseek-v4.1-flash:cloud
# (During `run`, `draft`, or `resume`, Stage-2 polish is ON by default; pass `--no-dialogue-polish` to disable, or `--polish-model <spec>` to route separately.)

# Standalone Pair/Neighbor-Aware Surgical Revision (pairs setup/payoff via `related_scene_ids`/scene refs, supplies read-only neighbor context, guards total page cap):
python3 -m scripts.feature_writer.cli revise projects/my_feature_cloud --max-scenes 6 --dry-run
python3 -m scripts.feature_writer.cli revise projects/my_feature_cloud --max-scenes 6 --re-export --run-coverage --coverage-judges openai:gpt-6.2-sol
# (Or enable automatically at the end of `run` via `--auto-revise --max-revise-scenes 6`; Phase A locks canonical `rule_ledger` in `04_plot_spine`, enforces Act II-B anti-padding in Episodes 4–5 / Sequences 5–6, and runs the Red-Team Gate by default unless `--no-redteam-gate` is passed.)

# Optional: explore an alternative Act II branch or roll back to a clean checkpoint
python3 -m scripts.feature_writer.cli branch projects/the_midnight_ledger alt-midpoint
# python3 -m scripts.feature_writer.cli rollback projects/the_midnight_ledger <commit_sha> --backup-branch failed-act2

# Run whole-script deterministic physics, schedule/3D catalog check, craft probes, and writers'-room passes
python3 -m scripts.feature_writer.cli verify-physics projects/the_midnight_ledger
python3 -m scripts.feature_writer.cli breakdown projects/the_midnight_ledger --catalog blender/standing_sets_catalog.json
python3 -m scripts.feature_writer.cli probe-voice projects/the_midnight_ledger
# Full narrated Table Read using Higgs v3 Voice Clone + voices/voices.json + inline control tags (default)
python3 -m scripts.feature_writer.cli table-read projects/the_midnight_ledger --episode 1 --tts
# Faster dialogue-only run, offline $0 heuristic tagging, local Ollama tagger, or Kokoro fallback
python3 -m scripts.feature_writer.cli table-read projects/the_midnight_ledger --episode 1 --tts --dialogue-only
python3 -m scripts.feature_writer.cli table-read projects/the_midnight_ledger --episode 1 --tts --tags heuristic --voice-pool omnivoice
python3 -m scripts.feature_writer.cli table-read projects/the_midnight_ledger --episode 1 --tts --provider ollama --tag-model ollama:qwen4:35b-a3b-q4_K_M
python3 -m scripts.feature_writer.cli table-read projects/the_midnight_ledger --episode 1 --tts --from-cue-sheet projects/the_midnight_ledger/exports/table_read/ep01_table_read.json
# Gemini 3.8 TTS using cached prebuilt Extended Voice Library voices (free GET /v1beta/voices sync)
python3 -m scripts.feature_writer.cli table-read projects/the_midnight_ledger --episode 1 --tts --engine gemini --refresh-gemini-voices
python3 -m scripts.feature_writer.cli table-read projects/the_midnight_ledger --episode 1 --tts --engine gemini --tts-model gemini-3.8-flash-lite-tts --from-cue-sheet projects/the_midnight_ledger/exports/table_read/ep01_table_read.json --max-cost-usd 2.0
python3 -m scripts.feature_writer.cli table-read projects/the_midnight_ledger --episode 1 --tts --engine kokoro
python3 -m scripts.feature_writer.cli punchup projects/the_midnight_ledger --episodes 1,2 --dry-run
python3 -m scripts.feature_writer.cli shoot-silence projects/the_midnight_ledger --dry-run
python3 -m scripts.feature_writer.cli probe-tension projects/the_midnight_ledger --rollouts 12 --mock
python3 -m scripts.feature_writer.cli coverage-panel projects/the_midnight_ledger --drafting-family gemini --judges ollama --mock
```

### 4. Final Draft `.fdx` Export

```bash
# Export lossless Final Draft XML (.fdx)
python3 -m scripts.feature_writer.cli export-fdx projects/the_midnight_ledger \
  -o projects/the_midnight_ledger/exports/the_midnight_ledger.fdx

# Or include a draft watermark
python3 -m scripts.feature_writer.cli export-fdx projects/the_midnight_ledger \
  -o projects/the_midnight_ledger/exports/draft_preview.fdx --draft-preview
```

FDX to PDF tool: https://www.screenweaver.ai/tools/fdx-to-pdf

### 5. Handoff to Project Overlord (Blender 3D Set Builder) & Shots Director Pipeline

Once scenes are ready for 3D staging, previs, or video generation, hand them off deterministically to `scripts/generator/`, Project Overlord (`blender/sets/generator/`), and the Director pipeline (`src/cli.ts`):

```bash
# 1. Export Project Overlord set specifications (`{"sets": [...]}`) for locations missing or below tier (default: --upgrade-below-tier early_overlord)
#    Pass --enrich on older projects (or when world_state lacks zones/DNA) to consolidate duplicate locations & backfill spatial specs:
python3 -m scripts.feature_writer.cli export-set-specs projects/the_midnight_ledger \
  -o projects/the_midnight_ledger/exports/overlord_set_specs.json \
  --catalog blender/standing_sets_catalog.json \
  --upgrade-below-tier early_overlord \
  --enrich --provider gemini --max-cost-usd 2.00

# 2. Export target scene(s) from the feature script into NSS v0.2 (.nss.md) with zones, props, and beat blocking
python3 -m scripts.feature_writer.cli export-nss projects/the_midnight_ledger \
  --scene 1 \
  -o projects/the_midnight_ledger/exports/scene_001.nss.md \
  --catalog blender/standing_sets_catalog.json \
  --enrich --provider gemini --max-cost-usd 2.00

# 3. Validate the exported NSS scene (draft mode first, then render mode once blocking/zones are finalized)
npx tsx scripts/generator/cli.ts lint projects/the_midnight_ledger/exports/scene_001.nss.md --draft
npx tsx scripts/generator/cli.ts lint projects/the_midnight_ledger/exports/scene_001.nss.md --registry blender/standing_sets_catalog.json

# 4. Compile an Overlord-ready set_spec.json from one or more NSS files (multi-file merges zones & props across episodes)
npx tsx scripts/generator/cli.ts compile-set-spec \
  projects/the_midnight_ledger/exports/scene_001.nss.md \
  -o projects/the_midnight_ledger/exports/set_spec.json

./blender/sets/generator/.venv/bin/python blender/sets/generator/main.py \
  --set-spec projects/the_midnight_ledger/exports/set_spec.json \
  --auto-complete

# 5. Sync finalized Overlord set IDs back into state/entities.json, exports/episodes/*.nss.md, and exports/season_manifest.json
#    (zero LLM cost; preserves all per-scene blocking/enrichment inside NSS bodies)
python3 -m scripts.feature_writer.cli sync-set-ids projects/the_midnight_ledger \
  --set-spec projects/the_midnight_ledger/exports/set_spec.json \
  --dry-run

# 5. Hand off to the Shots Director pipeline (verify 3D staging + TTS cheaply via storyboard first)
npx tsx src/cli.ts director shotlist \
  -i projects/the_midnight_ledger/exports/scene_001.nss.md \
  --movie-id the_midnight_ledger_s001 \
  --blend blender/sets/authority_hq_audit_floor.blend

npx tsx src/cli.ts director setup \
  --movie-id the_midnight_ledger_s001 \
  --blend blender/sets/authority_hq_audit_floor.blend

npx tsx src/cli.ts director render \
  --movie-id the_midnight_ledger_s001 \
  --blend blender/sets/authority_hq_audit_floor.blend

npx tsx src/cli.ts director storyboard \
  --movie-id the_midnight_ledger_s001

# Once storyboard staging is approved, run AI styling & video generation (inspect cost/options per stage):
npx tsx src/cli.ts director style \
  --movie-id the_midnight_ledger_s001
```

## End-to-end automated run examples

```bash
python3 -m scripts.feature_writer.cli run projects/my_feature \
  --premise "A machine learning engineer auditing token-usage anomalies uncovers a scrubbed inference log that ties her mentor to an unauthorized, autonomous agent operating on the company's internal network." \
  --genre thriller \
  --tier low_indie \
  --plan-model gemini:gemini-4-neon \
  --draft-model gemini-helium \
  --tension-model ollama:qwen4:35b-a3b-q4_K_M \
  --coverage-judges ollama:qwen4:35b-a3b-q4_K_M \
  --max-cost-usd 25.00 > log.txt 2>&1
```

```bash
python3 -m scripts.feature_writer.cli run projects/my_feature \
  --premise "A machine learning engineer auditing token-usage anomalies uncovers a scrubbed inference log that ties her mentor to an unauthorized, autonomous agent operating on the company's internal network." \
  --genre thriller \
  --tier low_indie \
  --provider ollama \
  --plan-model ollama:qwen4:35b-a3b-q4_K_M \
  --draft-model ollama:qwen4:35b-a3b-q4_K_M \
  --fast-model ollama:gemma4:26b \
  --tension-model ollama:qwen4:35b-a3b-q4_K_M \
  --voice-model ollama:qwen4:35b-a3b-q4_K_M \
  --coverage-judges ollama:gemma4:26b \
  --max-cost-usd 25.00 > log.txt 2>&1
```

```bash
python3 -m scripts.feature_writer.cli run projects/my_feature_cloud \
  --premise "A machine learning engineer auditing token-usage anomalies uncovers a scrubbed inference log that ties her mentor to an unauthorized, autonomous agent operating on the company's internal network." \
  --genre thriller \
  --tier low_indie \
  --provider ollama \
  --plan-model ollama:kimi-k3.1-pro:cloud \
  --draft-model ollama:mistral-large-4:cloud \
  --fast-model ollama:glm-5.3-flash:cloud \
  --tension-model ollama:deepseek-v4.1-flash:cloud \
  --voice-model ollama:mistral-large-4:cloud \
  --coverage-judges ollama:deepseek-v4.1-flash:cloud,ollama:gpt-oss:120b-cloud \
  --max-cost-usd 25.00 > log.txt 2>&1
```

Here is the **ideal model combination** — it pairs the best structural/length discipline from **Ollama Cloud** with the best voice separation and zero-bloat dialogue polish from **local RTX 4090**:

```bash
python3 -m scripts.feature_writer.cli run projects/<your_project_name> \
  --concept-file projects/slate_01/concepts/<your_concept>.json \
  --provider ollama \
  --plan-model gemini:gemini-4-neon \
  --sandbox-model ollama:gemma4:cloud \
  --draft-model ollama:deepseek-v4.1-flash:cloud \
  --polish-model ollama:inkling-2-mini \
  --fast-model ollama:deepseek-v4.1-flash:cloud \
  --tension-model ollama:deepseek-v4.1-flash:cloud \
  --coverage-judges openai:gpt-6.2-sol \
  --max-cost-usd 25.00 \
  > log_ideal_hybrid.txt 2>&1
```

### Why Each Model Owns Its Slot

| Role               | Model                                  | Proven Advantage (Across 10 Runs)                                                                                                                                                                                                                                                          |
| :----------------- | :------------------------------------- | :----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Plan**           | `ollama:kimi-k3.1-pro:cloud`           | Tightest 6-episode structural spine, zero clock-math errors, and reliably stays inside `3` catalog sets and `≤14` shoot days.                                                                                                                                                              |
| **Sandbox**        | `ollama:gemma4:cloud`                  | **100% JSON reliability** (`0` failures across 30 scenes), strong character voice contrast, cheap (`\$0.14/\$0.40` per 1M), and keeps your 4090 VRAM free.                                                                                                                                 |
| **Draft**          | `ollama:deepseek-v4.1-flash:cloud`     | Consistently hits **`6/6` episodes ≥8 min** inside the `71–80p` target envelope (local drafters ran too short at `46–57p`).                                                                                                                                                                |
| **Polish**         | `ollama:inkling-2-mini` _(local 4090)_ | Highest voice separation (`V = 0.44–0.60` vs. `0.21–0.37` in cloud), **no page bloat** (unlike `kimi-k3.1-pro` → `89p` and `gemini-4-neon` → `92p`), zero cloud instability (unlike `mistral-large-4:cloud`), zero VRAM swaps (it's the only local model loaded), and **\$0** polish cost. |
| **Fast / Tension** | `ollama:deepseek-v4.1-flash:cloud`     | Fast, zero continuity/JSON churn, avoids Gemini Batch API's ~3-minute polling delay.                                                                                                                                                                                                       |
| **Coverage Judge** | `openai:gpt-6.2-sol`                   | Strict, honest cross-family coverage memo for `~\$0.05`.                                                                                                                                                                                                                                   |

- **Estimated cost & runtime:** **~\$2.00–\$2.80 total**, ~50–60 minutes.

### Two Optional Single-Flag Swaps

- **100% cloud (no local GPU):** Replace `--polish-model ollama:inkling-2-mini` with `--polish-model ollama:inkling-2-small:cloud` (adds ~\$0.25–\$0.40).
- **Stronger dramatic aftermath (higher budget):** Replace `--plan-model ollama:kimi-k3.1-pro:cloud` with `--plan-model gemini:gemini-4-argon` (or `gemini:gemini-4-neon`) — cross-provider routing works out of the box, and Gemini's Phase A produced the strongest emotional/town-fallout beats (just don't use Gemini for `--polish-model`, since `gemini-4-neon` polish is what pushed the script to `92` pages).

---

## CLI Quickstart (Phases 1–4)

Run directly with Python 3.10+ stdlib from the repository root:

```bash
# Initialize an isolated feature screenplay project
python3 -m scripts.feature_writer.cli init /tmp/my_thriller --slug my_thriller --genre thriller --tier low_indie

# Parse & paginate an existing Fountain feature
python3 -m scripts.feature_writer.cli parse scripts/AFewGoodMen.fountain

# Run deterministic screenplay-physics linter
python3 -m scripts.feature_writer.cli verify-physics scripts/AFewGoodMen.fountain --genre courtroom_drama --tier studio

# Run deterministic line-producer schedule & 3D standing-set coverage check
python3 -m scripts.feature_writer.cli breakdown scripts/AFewGoodMen.fountain --genre courtroom_drama --tier studio

# Export lossless Final Draft XML (.fdx)
python3 -m scripts.feature_writer.cli export-fdx scripts/AFewGoodMen.fountain -o /tmp/a_few_good_men.fdx --draft-preview

# Export a feature scene to NSS v0.2 (.nss.md) or generate Project Overlord set specs
python3 -m scripts.feature_writer.cli export-nss scripts/AFewGoodMen.fountain --scene 3 -o /tmp/scene3.nss.md
python3 -m scripts.feature_writer.cli export-set-specs scripts/AFewGoodMen.fountain -o /tmp/overlord_specs.json

# Run the held-out golden feature evaluation
python3 -m scripts.feature_writer.cli eval --manifest scripts/feature_writer/evals/golden_manifest.json

# Phase 2: Estimate compute cost, run offline --mock workflow, approve gates, draft & resume
python3 -m scripts.feature_writer.cli estimate --scenes 55
python3 -m scripts.feature_writer.cli plan /tmp/my_thriller --premise "An auditor finds a forged midnight archive log." --mock
python3 -m scripts.feature_writer.cli approve /tmp/my_thriller --gate gate_01_charter
python3 -m scripts.feature_writer.cli resume /tmp/my_thriller --mock --auto-approve --run-probes --coverage-judges openai
python3 -m scripts.feature_writer.cli audit-continuity /tmp/my_thriller --scene S001

# Phase 3: Craft probes, cross-family coverage, human calibration & playbooks
python3 -m scripts.feature_writer.cli probe-voice scripts/AFewGoodMen.fountain
python3 -m scripts.feature_writer.cli probe-tension /tmp/my_thriller --mock --rollouts 12
python3 -m scripts.feature_writer.cli coverage-panel /tmp/my_thriller --drafting-family gemini --mock
```

## Tests

```bash
python3 -m unittest discover -s scripts/feature_writer/tests -v
```
