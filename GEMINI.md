# Shots Project Context

This project is dedicated to creating movies using local generative AI (Ollama and ComfyUI) with Node.js.

## Core Principles & Mindset

- **Local-First:** All processing should run locally (RTX 4090) to save costs and maintain control.
- **Cinematic Precision:** Use specific cinematography terminology (focal lengths, apertures, shot types) for high-quality generation.
- **Consistency is King:** Rigorously apply "Character DNA" and "Environmental Bibles" to ensure continuity across shots.
- **LTX Over WAN:** Prefer LTX-based workflows for video generation as they are faster and higher quality.

## Costs & Confirmation Boundary

For any testing or debugging find ways to limit the use of cloud-based models. Using cloud-based generative AI services like Nano Banana and Google Veo can be expensive, especially if you're generating large numbers of assets. It's recommended to use these services in conjunction with local GPU instances for faster and more cost-effective results.

- **Confirmation Boundary:** Confirm with the user before triggering paid multi-shot cloud generation runs (`Veo`, `Nano Banana 4K`, full movie runs without `--shot`/`--mode storyboard`/`--estimate`), overwriting manually edited `base_scene.blend` files or canonical `blender/sets/*.blend`, or running destructive Git/filesystem operations.

## Tech Stack & Hardware

- **Hardware:** NVIDIA RTX 4090 (24GB VRAM).
- **Runtime:** Node.js (CommonJS by default, as per `package.json`).
- **AI Engines:**
  - **Google Gemini (Tri-Tier Architecture):**
    - **Tier 0 (Decision Model - `GEMINI_DECISION_MODEL`, default `gemini-decision-2`):** Zero-output-token calibrated classifier/scorer (`v1beta` Decisions API) enabled by default across `VisualQAGate` (step, final-shot, and video mid-frame pre-gate), `ImageValidator` (variation rubric scoring & defect short-circuit), `StandingSetMatcher` (`choice` set/zone routing), `VoiceSelector` (`choice` voice casting), `ShotValidator` (batched posture-contradiction screening), and `verify_scene.py` (3D set verification pre-gate). Opt out via `GEMINI_DECISION_GATE=0` / `--no-decision-qa` (TS) or `OVERLORD_DECISION_VERIFY=0` (Python).
    - **Tier 1 (Workhorse Model - `GEMINI_MODEL`, default `gemini-helium`):** Used for high-volume, cost-sensitive transformation and escalation tasks: per-shot prompt optimization (`PromptOptimizer`), QA defect/repair escalation, voice/posture fallback rewrites, and developer side questions.
    - **Tier 2 (Thinking Model - `GEMINI_THINKING_MODEL`, default `gemini-4-argon`, upgradable to Gemini Pro):** Used for high-level narrative planning, dramatic reasoning, and spatial constraints: screenplay parsing (`ContentParser`, `NssContentParser`, `DirectorShotlistGenerator`), dramatic direction (`DramaticDirector`), editorial coverage validation (`CoverageValidator`), 3D archetype/blocking matching (`ArchetypeMatcher`, `BlockingPatternMatcher`, `StandingSetMatcher`), multi-agent screenplay writing (`scripts/writer/`), autonomous 3D set synthesis (`blender/sets/generator/`), and pre-production metadata extraction (`MetadataGenerator`).
  - **Ollama (Local + Cloud Hybrid):**
    - **Local RTX 4090:** `muse-glimmer-1.5` (default thinking/planning), `qwen4:35b-a3b-q4_K_M` (default workhorse/vision QA), `gemma4:26b` / `inkling-2-mini` (optional fast/alt local text & JSON); `nimble` via `/v1/systemone` (`OLLAMA_DECISION_MODEL`); `embeddinggemma-2` via `/api/embed` (`OLLAMA_EMBEDDING_MODEL`); `moondream` for lightweight local vision fallback. Keep `OLLAMA_CONTEXT_LENGTH=32768`, `OLLAMA_FLASH_ATTENTION=1`, and `OLLAMA_KV_CACHE_TYPE=q8_0` on 24 GB VRAM to avoid PCIe KV-cache spill.
    - **Ollama Cloud (`:cloud` / `-cloud`):** Hosted open-weight flagship/MoE models (`kimi-k3.1-pro:cloud`, `mistral-large-4:cloud`, `deepseek-v4.1-flash:cloud`, `glm-5.3-flash:cloud`, `gpt-oss:120b-cloud`) via `OLLAMA_API_KEY` (`https://ollama.com/api/chat` with suffix stripped) or signed-in local daemon (`ollama signin` keeping `:cloud` suffix).
  - **ComfyUI:** For image, video, music, and speech generation using the workflows in `./comfy`.

## Standards & Conventions

### 1. Prompt Engineering

Always provide both a descriptive text version and a structured JSON version of prompts to ensure both human readability and machine-parsable control.

#### JSON Prompt Structure

```json
{
  "global_parameters": {
    "style_reference": "Style keywords...",
    "audio_ambiance": "Audio descriptions..."
  },
  "global_negative_prompt": ["list", "of", "negatives"],
  "scene": [
    {
      "cinematic_prompt": {
        "visual_details": "Descriptive text...",
        "camera": {
          "composition": "Shot type",
          "motion": "Camera movement",
          "angle": "Camera angle"
        },
        "lighting": "Lighting style",
        "technical_lens": "Focal length, Aperture, Film stock"
      },
      "dialogue": {
        "speaker": "Name",
        "text": "Lines...",
        "emotion": "Tone",
        "voice_style": "Description",
        "timing_trigger": "Visual cue"
      }
    }
  ]
}
```

### 2. Consistency Protocols

- **Character DNA:** Every character must have a defined set of traits: Name, Age, Physical traits, Clothing, Art style, and a Unique Identifier (e.g., a mole, scar, or specific accessory).
- **Environmental Bible:** Use orthographic interior elevations (North, East, South, West views) and high-fidelity rectilinear Wide Master shots to lock in location spatial DNA.
- **Standing Sets & Readiness Tiers:** The pipeline composes scenes from three library layers:
  1. **Archetypes** — characters, vehicles, animals.
  2. **Standing Sets** — the rooms / locations they inhabit (`blender/standing_sets_catalog.json`, 70 sets across 3 deterministic readiness tiers computed by `blender/generate_set_catalog.py:classify_set_readiness()`):
     - `modern` (Tier 1): Overlord `.blend` with raycast `camera_backdrops`, zone `location`/`facing_deg` + ergonomic bindings, and `dynamic_props` / `lighting_states`.
     - `early_overlord` (Tier 2): `.blend` + coverage cameras lacking modern finalization/realism features; upgradable at `$0` LLM cost via `finalize.py --re-finalize <set_id>` (tagged `refinalized_from_legacy: true` so it stays distinct from full `modern` builds).
     - `legacy_procedural` (Tier 3): Python procedural builder only (no `.blend`); upgraded on demand when greenlit via `export-set-specs --upgrade-below-tier early_overlord` (default).
       `finalize_set()` automatically refreshes `standing_sets_catalog.json` when writing to canonical `blender/sets/`, `blender/doctor.py` Check 11 validates catalog sync, and `StandingSetMatcher` prefers `modern` > `early_overlord` > `legacy_procedural`.
- **Overlord v2 Declarative Set Generator (`blender/sets/generator/`):** Replaces the archived 7-phase imperative Python-patching agent (`archive_v1/`) with a deterministic `SetBlueprint` JSON (`interior`, `open_air` + `open_walls`/parapets/`open_sky`, `l_shape` `wings` with `open`/`doorway` partitions, `vehicle_tube` + `vaulted_tube`, plus `beams`/`coffered`/`drop_tile` ceilings and `wall_style`/`floor_style` procedural shaders) → constraint `solver.py` (dual-band wall dressing & paired sconces, 2D floor & tabletop packing, L/U conversational/hearth/bedroom ergonomics, area rugs, walkability BFS across wings/alcoves, semantic material tints, wet-glass/TOD normalization, `hero_prop_slots.py`) → sandboxed AST-validated `hero_codegen.py` for unmatched hero props (`--no-bespoke-codegen` opt-out) & default style-cached PBR textures via `pbr_textures.py` (`--no-textures` opt-out) + `sim_memory.json` Stage 1 guardrails (`--no-sim-memory` opt-out) → headless `compiler.py` (over `scene_lib.py`, baseboards & curtain rods, post-import Z/XY GLB grounding, `setup_time_of_day_lighting()`, desk/prop orientation validators, focal & axis sightlines) → single EEVEE-Next VLM staging review (`reviewer.py`, opt-out via `--no-vision-review`) → `finalize.py` (`EEVEE` default, `--cycles` opt-in, `validate_archetype_compliance.py`). Built for reference-grade 3D staging across Gemini, local Ollama, and Ollama Cloud.
- **Action Zones:** Standing Sets provide **Action Zones** — specialized snap points with metadata (`archetype_tags`, `facing_deg`) that define where characters can be placed and what they can do (e.g., `seated_at_bar_zone`). These zones handshake with character archetypes to drive deterministic 3D blocking.
- **Anchor Elements:** Identify one "Anchor Element" (e.g., a specific lamp or pipe) that appears in every shot of a location to help the AI orient itself.

### 3. Cinematography Defaults

- **Standard Look:** 35mm focal length, f/4 aperture.
- **Cinematic Look:** 50mm Anamorphic, f/1.4 - f/2.8.
- **Establishing Shot:** 14mm or 360 panorama.
- **Preferred Camera Movements:** Dolly In/Out, Orbit, Crane, Tilt, Pan.
- **Camera Angle Decision Framework:** A universal reference (`references/camera_angle_framework.md`) that maps dramatic intent to camera angles (low angle = power/dominance, high angle = vulnerability, dutch = instability, etc.). This framework is automatically loaded and injected into every content-parser LLM prompt to guide shot height and angle decisions.
- **Per-Template Cinematography Guides:** Templates can define an optional `cinematography_guide` field in their `template.json` with standing-set-specific rules, role-to-camera mappings, and recommended shot sequence patterns. These are auto-discovered at startup and injected into LLM prompts when the metadata's locations match a template. Templates without a guide use only the generic cinematic rules and the universal framework.

### 4. Audio & Music

- **Music Prompts:** Must specify BPM, genre, key instruments, and vocal style (e.g., "115 BPM upbeat modern pop...").
- **Voice Style:** Describe the "texture" of the voice (e.g., "gritty speech, gravelly narration, monotone").

### 5. Pipeline Health & Safety

- **TypeScript Test Suite:** `npm test` (`vitest run`) verifies orchestration, prompt optimization, visual QA, schemas, and governance logic. Run targeted files (`npx vitest run tests/<file>.test.ts`) during iteration and the relevant suite before finishing.
- **Doctor:** `npm run doctor` runs AST-based validation across all builder files. Catches unregistered builders, orphan anchors, dead action-zone vocabulary, and archetype registry mismatches.
- **Golden Smoke Test:** `npm run test:smoke` validates structural integrity (registry, catalog, templates, manifest) without requiring a Blender render.
- **Headless Blender Set Tests:** `npm run test:sets` verifies standing set builders in headless Blender.
- **Contact Sheet:** `npm run contact-sheet` generates a text catalog of all standing sets. Run with Blender for visual thumbnails.
- **Render Caching:** `render_scene.py` computes a content hash per shot and skips rendering if the metadata.json already contains a matching hash. Use `--force-render` to bypass.
- **Slot Normalization:** LLM-generated slot IDs are fuzzy-matched against the template vocabulary via `difflib.get_close_matches`, eliminating the need for hardcoded typo maps.
- **Self-Improvement Memory (SIM) & CRSI:** Shared stdlib-only SIM package (`scripts/sim/`) stores structured harness edit history (`modification`, `rationale`, `predicted_outcome`, `observed_outcome`, `provenance`) grouped by root-cause diagnostic codes in `scripts/writer/sim_memory.json` and `blender/sets/generator/sim_memory.json`. Supports `validate`, `render`, `compare`, `record`, and `prune-candidates` via `scripts/sim/cli.py`, an opt-in Writer CRSI loop (`scripts/writer/sim_optimize.py`), isolated Overlord golden evals (`batch_runner.py --tier golden --eval-dir`), and intra-session `RobustAgent` handoff memory (`session_sim_log.json`).
- **Real Gemini Context-Cache Telemetry & Write Opt-Out:** `ModelRouter` (`scripts/feature_writer/runtime/router.py`) records strictly provider-reported `cached_tokens` for live APIs (synthetic prefix-hit estimates are restricted to `MockProvider`). In TypeScript, `GeminiLLMProvider.captureUsageMetadata()` merges stream chunks so `cachedContentTokenCount` survives trailing chunks, and `TrackedLLMProvider` + `LedgerWriter` reconcile `tokens.cached` and `tokens.thoughts` into `ledger.jsonl` using Gemini 4 / Helium's 95% / Gemini 3's 90% cached-input pricing multipliers. To avoid Gemini 4 / Helium's 1.25x cache-write surcharge on calls unlikely to benefit, sync `generateContent` requests on `gemini-4*` and `gemini-helium` models automatically send `cacheControl: { mode: "OFF" }` (still permitting 0.05x reads on warm prefixes) for single-turn / unique-prompt calls, sub-4K prefixes, one-off stages, and warm repeats within the 5-minute TTL window (preserving writes for multi-turn `Agent` sessions, Batch API calls, and cold large shared prefixes in `PromptOptimizer`, `VisualQAGate`, `ImageValidator`, and `ModelRouter`; override with `GEMINI_CACHE_CONTROL=auto|off`).
- **Pitch Lab, 2+1 Set Budget & Writers'-Room Limited Series (`scripts/feature_writer/`):** `SeriesPitchLab` (`engine/pitch_lab.py` + `engine/series_engines.json` + `engine/set_catalog.py`) pairs 12 forensic & non-forensic engines (`arena_clusters` covering all 67 interior/porch catalog sets, excluding exterior/abstract sets) with 3 unexpected-lens families under a readiness-aware **2 Catalog + up to 1 Bespoke Hero Set** budget (`--catalog-only`, `--min-set-tier any|early_overlord|modern` defaulting to `any` with tier-weighted sampling and `supersedes` deduplication, `--max-overlord-builds`), multi-model `--plan-models` pitching, cross-family `--critic-model` adversarial & skeleton-clone triage, and `--concept-file` handoff into Phase A `ShowrunnerArchitect`. Limited-series runs (`--format limited_series`, `--preset cine-mas`) enforce CINE-MAS role-specialized routing (`kimi-k3.1-pro:cloud` zero-think/`min_p=0.05` scene prose & showrunner passes, `--antagonist-model` `glm-5.4:cloud` for `PersonaDossier.is_transgressive_role` egoist/antagonist turns, `gemma4:cloud` ensemble sandbox turns, `deepseek-v4.1-flash:cloud` fast extraction/tension, and `--audit-model` `gemini-4-neon` symbolic/subtext verification), pairwise `shared_common_ground` + `suppressed_pressures` + peer-redacted `subtext_thought` in `CharacterActorSandbox`, CFPG plant/payoff ordering + entity-stripped `causal_mechanism` deduplication, *DuoDrama* `ExReflect` cold-reader subtext & `domain_lexicon` anti-Flanderization gates (`verify/voice_subtext_probe.py`), Script Coordinator `canonical_exhibits` (capped to 2–4 high-impact physical exhibits for contained bottle series) / `canonical_proper_nouns` (`verify/exhibit_ledger.py`), explicit A/B/C-plot allocation (`plot_strand`, `c_plot_beat`, `c_plot_runner`), Pilot-First Episode 1 drafting & discovery extraction before breaking Episodes 2–6 (`--pilot-first`), separated structural `revise` vs. opt-in plot-locked `punchup`, spoken-performability + ComfyUI Kokoro `table-read` (`verify/table_read.py`), Director's `shoot-silence` visual/prop-button pass (`--shoot-silence`), and default multi-beat kinetic NSS export (`--enrich-nss`, `<= 1` `held(@CHAR)` prop cap, explicit `axis: A<->B`, and deterministic 3-beat kinetic fallback).

### 6. Modular Director Data Plane & Skills Control Plane

`DirectorOrchestrator` (`src/pipeline/director-orchestrator.ts`) acts as a backwards-compatible facade over decomposed modules in `src/pipeline/director/` (`prompts.ts`, `status-inspector.ts`, `shot-patcher.ts`, `camera-adjuster.ts`, `vault-assets.ts`, `location-refs.ts`, `blender-stage.ts`, `style-stage.ts`, `motion-audio-stage.ts`, `voice-utils.ts`, `types.ts`) with atomic lock/rename writes (`src/utils/atomic-json.ts`) and `--json` envelopes (`DirectorCommandResultSchema`). `ContinuityStateMachine.upsertDirectedSubBeats()` preserves `DramaticDirector` kinetic sub-beats (`<base>_sub2`, `<base>_sub3`) when directing legacy 1-beat NSS scenes, while `CoverageValidator` (Areas 11, 12, 12c, 13) weaves dirty foreground `OTS` (`50mm`) depth coverage to break 4+ consecutive clean-single runs and injects motivated 3D-keyframed camera motion (`slow_dolly_in`, `pan_*`) contrasting with dead-still `Static` `85mm` `CU` realization holds. `blender/director_adjust_camera.py` clones shared pool cameras (`CAM_adj_<shot_id>` + `*_FT`/`*_FP`) under `--scope shot`, supports legacy and Blender 5.x slotted Action F-curves, projects NDC + raycasts for verification, and refuses to overwrite `blender/sets/*.blend`. Antigravity role skills (`.agents/skills/director-producer/`, `director-stage-and-coverage/`, `director-lookdev-and-repair/`), `repair_failed_shots.py` (`run_workflow`), and `scripts/director_agent/` provide cross-stage triage and repair over the deterministic CLI primitives.

- **Multi-Episode Overlord & Shared Series Vault Continuity:** `export_episode_to_nss()` emits `== SERIES ==` (`series_id`, `episode`, `recurring_cast`, `series_persists`), `scope: series|episode`, and prop `series_persists: true` via `compute_series_recurrence()`, which `compileSetSpec()` / `mergeCompiledSetSpecs()` carry alongside `episode_appearances` and `merged_episode_count`. `blender/sets/generator/` adds `resolve_lighting_preset()` + luxury/night presets in `scene_lib.py`, expanded hospitality/forensic `hero_catalog_map` GLBs, and `partition_base_set_hero_props()` (`previs.py` / `main.py`, capping base-set props at `MAX_BASE_SET_PROPS=8` and omitting single-episode ephemeral movable props from multi-episode SetSpecs). In Blender staging (`blender/director_setup.py`), `resolve_movable_prop_hidden(..., active_sequence_prop_ids=...)` hides `08_Dynamic_Props` meshes absent from the active episode's `director_sequence.json`. Across Director stages (`vault-manager.ts`, `vault-assets.ts`, `location-refs.ts`, `voice-utils.ts`, `director-shotlist-generator.ts`, `style-stage.ts`, `status-inspector.ts`), `resolveSeriesVaultPath()` automatically shares `output/series/<series_id>/vault` whenever `metadata.series.series_id` is declared (overridable via `--series-vault <dir>` or isolated via `--no-series-vault`) to reuse character DNA sheets, prop references, styled `location_ref_realistic.png` plates, and locked `voices/voice_cast.json` assignments across episodes.
- **Lookdev, Natural-Language Omni Editing & Finishing (`2K` Default, `side_profile.png`, Style Pack, `previz.mp4`, `--lens-pass`):** Director image stages (`assets`, `location-ref`, `style`) default to `2K` via `getDefaultImageResolution(model)` (`1K` on `nano-banana-2-lite`; `--resolution 1K` for drafts). `director assets` preserves the 3-panel headless `dna_sheet.png` invariant while generating a companion 90° left/right `side_profile.png` by default (`--no-profile` to skip), attached automatically in `MannequinEditor` only for profile/OTS camera angles. Curated `vault/style_pack/` (or `metadata.style_pack_dir`, up to 3 images) injects material/grade/light references with explicit anti-composition-leakage phrasing, and `metadata.cinematography_lock` is populated by default during `director shotlist` (LLM-authored with deterministic preset/time-of-day fallback, overrideable via `--cinematography-lock` or NSS `Cinematography Lock:`, persisted in `<series_vault>/cinematography_lock.json` for series continuity) and appended verbatim (bypassing LLM paraphrase in `PromptOptimizer`) across styling and motion. `OmniFlashProvider` uses natural-language media role bindings (removing deprecated `<FIRST_FRAME>`/`[# Sources]` tags) and supports Files API `previz.mp4` (`--previz-video`, exported by `blender/render_markers.py --export-previz-video` with Blender 5.2+ `media_type` guard and PNG/FFmpeg fallback) for `photo + video -> video` editing with automatic fallback to keyframe generation if regionally blocked or empty. `ShotAssembler.buildLensPassFilterChain()` provides deterministic FFmpeg optical finishing (`--lens-pass none|35mm_subtle|35mm_gritty|anamorphic_warm`) paired with `--upscale-stage shot|final` in `concatenateDirectorMovie()` (using `execa` array args).

## Scoped Rules Index

Subsystem-specific protocols are loaded automatically via `.agents/rules/` (by path glob or model decision):

- **Blender Scene-Per-Shot (`blender/**`):** `.agents/rules/blender-scene-per-shot.md`
- **Blender Archetypes, Rigging & Director 3D Staging (`blender/**`):** `.agents/rules/blender-archetypes-and-staging.md`
- **Automated 3D Set Generator (`blender/sets/generator/**`):** `.agents/rules/blender-set-generator.md`
- **Camera Alignment & Visibility Frustum:** `.agents/rules/cameras.md`
- **Shot Image Styling, DNA Sheets & Visual QA:** `.agents/rules/image-styling-and-qa.md`
- **Video Generation, Motion Staging & VRAM:** `.agents/rules/video-generation.md`
- **Multi-Provider LLM & Open-Weight Guide:** `.agents/rules/llm-providers.md`
- **Standalone Feature Screenplay Harness (`scripts/feature_writer/**`):** `.agents/rules/feature-writer.md`
- **Video Village Web Dashboard (`src/village/**`):** `.agents/rules/video-village-ui.md`

## Workspace Organization

- `/comfy`: Contains JSON workflow files for various generation tasks.
  - `image_to_video_ltx.json`: Preferred video generation.
  - `text_to_image.json`: Standard 1920x1080 generation.
  - `text_to_speech.json`: MP3 output.
- `/references`: Stores character sheets, location turnaround images, and the universal `camera_angle_framework.md`.
- `/output`: Target directory for generated assets.

## Workflow Integration

When building pipeline scripts in Node.js, refer to `fluent-ffmpeg` for post-processing and the Ollama/ComfyUI local APIs for generation. Always validate the existence of reference images before initiating a "Shot Assembly" protocol.

**Storyboard Mode (`--mode storyboard`):**
To rapidly verify 3D staging, blocking, and dialogue timing without incurring the cost of high-fidelity AI generation, you can run the pipeline in Storyboard Mode. This mode bypasses the AI image and video models entirely, instead using FFmpeg to assemble a video using the raw static viewport renders from Blender and the generated TTS audio tracks.

## Blender

The Blender executable path is declared in the `.env` file, and `blender` is aliased in `.bashrc` to `/home/leon/blender-5.2.0-linux-x64/blender`.

## IMPORTANT

NOTE: Avoid solutions that rely on fragile text parsing with regex or string splitting. Prefer solutions that provide explicit data-driven APIs, or use structured data like JSON, YAML, or explicit object representations that won't break when the script's output formatting changes.
