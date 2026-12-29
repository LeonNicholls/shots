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
- **Standing Sets & Readiness Tiers:** Scenes compose from **Archetypes**, **Standing Sets** (`blender/standing_sets_catalog.json`, 80 sets across `modern`, `early_overlord`, and `legacy_procedural` tiers via `classify_set_readiness()`; `finalize_set()` refreshes the catalog, `doctor.py` Check 11 checks sync, and `StandingSetMatcher` prefers `modern` > `early_overlord` > `legacy_procedural`), and **Action Zones** (`archetype_tags`, `facing_deg`). Upgrade `early_overlord` at `$0` LLM cost via `finalize.py --re-finalize <set_id>`, or `legacy_procedural` via `export-set-specs --upgrade-below-tier early_overlord`.
- **Overlord v2 Set Generator:** Declarative `SetBlueprint` JSON → `solver.py` → `compiler.py` → `reviewer.py` → `finalize.py` in `blender/sets/generator/` (see `.agents/rules/blender-set-generator.md`).
- **Action Zones:** Standing Sets provide **Action Zones** — specialized snap points with metadata (`archetype_tags`, `facing_deg`) that define where characters can be placed and what they can do (e.g., `seated_at_bar_zone`). These zones handshake with character archetypes to drive deterministic 3D blocking.
- **Anchor Elements:** Identify one "Anchor Element" (e.g., a specific lamp or pipe) that appears in every shot of a location to help the AI orient itself.

### 3. Cinematography Defaults

- **Standard Look:** 35mm focal length, f/4 aperture.
- **Cinematic Look:** 50mm Anamorphic, f/1.4 - f/2.8.
- **Establishing Shot:** 14mm or 360 panorama.
- **Preferred Camera Movements:** Dolly In/Out, Orbit, Crane, Tilt, Pan.
- **Camera Angle Decision Framework:** `references/camera_angle_framework.md` maps dramatic intent to camera angles and is auto-injected into content-parser prompts.
- **Per-Template Cinematography Guides:** Optional `cinematography_guide` fields in `template.json` are auto-discovered and injected when locations match a template.

### 4. Audio & Music

- **Music Prompts:** Must specify BPM, genre, key instruments, and vocal style (e.g., "115 BPM upbeat modern pop...").
- **Voice Style:** Describe the "texture" of the voice (e.g., "gritty speech, gravelly narration, monotone").

### 5. Pipeline Health & Safety

- **TypeScript Test Suite:** `npm test` (`vitest run`) verifies orchestration, prompt optimization, visual QA, schemas, and governance logic. Run targeted files (`npx vitest run tests/<file>.test.ts`) during iteration.
- **Doctor:** `npm run doctor` runs AST-based validation across all builder files (unregistered builders, orphan anchors, dead action-zone vocabulary, archetype mismatches).
- **Golden Smoke Test:** `npm run test:smoke` validates structural integrity (registry, catalog, templates, manifest) without requiring a Blender render.
- **Headless Blender Set Tests:** `npm run test:sets` verifies standing set builders in headless Blender.
- **Contact Sheet:** `npm run contact-sheet` generates a text catalog of all standing sets (run with Blender for visual thumbnails).
- **Render Caching:** `render_scene.py` hashes each shot and skips unchanged renders; pass `--force-render` to bypass.
- **Slot Normalization:** LLM-generated slot IDs are fuzzy-matched against template vocabulary via `difflib.get_close_matches`.
- **Subsystem Specs:** See `.agents/rules/sim-memory.md` (SIM & CRSI), `.agents/rules/llm-providers.md` (Gemini context-cache telemetry & write opt-out), and `.agents/rules/feature-writer.md` (Pitch Lab, CINE-MAS, 2+1 set budget, limited series).

### 6. Modular Director Data Plane & Skills Control Plane

`DirectorOrchestrator` facades decomposed modules in `src/pipeline/director/` with atomic JSON writes and `--json` CLI envelopes (`DirectorCommandResultSchema`). See `.agents/rules/director-pipeline.md` (facade, coverage, multi-episode vault continuity, lookdev/Omni/finishing) and `.agents/skills/director-*/` (producer, stage-and-coverage, lookdev-and-repair control plane).

## Scoped Rules Index

Subsystem-specific protocols are loaded automatically via `.agents/rules/` (by path glob or model decision):

- **Blender Scene-Per-Shot (`blender/**`):** `.agents/rules/blender-scene-per-shot.md`
- **Blender Archetypes, Rigging & Director 3D Staging (`blender/**`):** `.agents/rules/blender-archetypes-and-staging.md`
- **Automated 3D Set Generator (`blender/sets/generator/**`):** `.agents/rules/blender-set-generator.md`
- **Modular Director Pipeline (`src/pipeline/director/**`):** `.agents/rules/director-pipeline.md`
- **Self-Improvement Memory (`scripts/sim/**,scripts/writer/**`):** `.agents/rules/sim-memory.md`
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

The Blender executable path is declared in the `.env` file, and `blender` is aliased in `.bashrc` to `/home/leon/blender-5.3.0-linux-x64/blender`.

## IMPORTANT

NOTE: Avoid solutions that rely on fragile text parsing with regex or string splitting. Prefer solutions that provide explicit data-driven APIs, or use structured data like JSON, YAML, or explicit object representations that won't break when the script's output formatting changes.
