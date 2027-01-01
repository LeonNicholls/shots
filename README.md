# Shots Project Context

This project is dedicated to creating movies using local generative AI (Ollama and ComfyUI) with Node.js.

## Goals

Long-term milestone:

A screenplay-to-production system that can generate, validate, revise, and package narrative film scenes across multiple AI media backends.

Near-term goal:

Generate a coherent, watchable, 1–3 minute scene from a script, with consistent characters, location, blocking, camera coverage, dialogue, and rough edit.

Then:

Generate a complete short film using reusable standing sets and controlled scene archetypes.

Only later:

Generate feature-length film packages.

Long term goal:

Enable one person to turn a script into a coherent film package: storyboard, previs, generated footage, audio, edit, and production documentation.

## Core Principles & Mindset

- **Local-First:** All processing should run locally (RTX 4090) to save costs and maintain control.
- **Cinematic Precision:** Use specific cinematography terminology (focal lengths, apertures, shot types) for high-quality generation.
- **Consistency is King:** Rigorously apply "Character DNA" and "Environmental Bibles" to ensure continuity across shots.
- **LTX Over WAN:** Prefer LTX-based workflows for video generation as they are faster and higher quality.

## Tech Stack & Hardware

- **Hardware:** NVIDIA RTX 4090 (24GB VRAM).
- **Runtime:** Node.js (CommonJS by default, as per `package.json`).
- **AI Engines:**
  - **Ollama:**
    - `muse-glimmer-1.5` for local thinking/planning tasks (`OLLAMA_THINKING_MODEL`).
    - `qwen4:35b-a3b-q4_K_M` for local workhorse prose, prompt optimization, structured extraction, and visual QA escalation (`OLLAMA_LLM_MODEL` / `OLLAMA_VISION_MODEL`, paired with `gemini-decision-2` pre-gate).
    - `gemma4:26b` / `moondream` as optional 100%-VRAM fast extraction or lightweight image description fallbacks.
  - **ComfyUI:** For image, video, music, and speech generation using the workflows in `./comfy` (including Flux.2 Dev for multi-reference image editing).

## Standards & Conventions

### 1. Screenplay Format: Noosphere Screenplay Syntax (NSS)

This project has migrated entirely to the **Noosphere Screenplay Syntax (.nss.md)** format. The legacy `.fountain` screenplay format is no longer supported.

NSS extends standard screenplay formats by embedding an explicit, machine-resolvable entity layer (defining characters, props, sets, and staging zones) directly within the script file. This allows the pipeline to compile screenplay scripts deterministically, eliminating speculative AI reasoning and potential staging drifts.

- **User Reference Guide**: For a comprehensive guide on sigils (`@CHARACTER`, `$PROP`, `#SET`, `{zone}`, `>>` beats), document anatomy, inline definitions, draft stubs (`?`), acting profile fields (`engine`, `tics`, `mask_crack`, `gait`, `business_default`, `softening_target`, `voice_profile`), and compiler error codes, see the [NSS Screenplay Guide](file:///home/leon/Downloads/shots/scripts/nss_guide.md).
- **Character Acting Master Profiles**: NSS `@CHARACTER` declarations support the Seedance/Higgsfield Acting System schema:
  - `engine`: Core psychological drive and objective.
  - `tics`: Physical habits and triggers (`[tic] + [when/why]`).
  - `mask_crack`: Conditional transformation clause (`"However, when X..."`).
  - `gait`: Biomechanics / walking style name and rhythm.
  - `business_default`: Preferred default physical task (e.g. polishing glasses, shuffling notes).
  - `softening_target`: The one entity for which the character's face softens.
  - `voice_profile`: Verbatim vocal delivery description under pressure.
- **Automatic Compilation**: The pipeline automatically lints and compiles the `.nss.md` script at runtime during the `block` phase, synthesizing a unified `acting_profile` for downstream prompt optimization.
- **Fountain Migration Tool**: If you need to convert legacy `.fountain` files, you can translate them to `.nss.md` syntax by running:
  ```bash
  npx tsx scripts/convert_to_nss.ts <path/to/script.fountain> [path/to/metadata.json] [path/to/output.nss.md]
  ```
- **Micro-Video & Feature-Spine Script Generator (`scripts/writer/`)**: An agentic tool supporting **Google Gemini**, **local RTX 4090 Ollama** (`--provider ollama`), and **Ollama Cloud** (`--provider ollama-cloud`, with per-stage `provider:model` routing and zero-`GEMINI_API_KEY` local/cloud runs) that generates multi-genre, causation-grounded NSS screenplays across 27 formats (e.g. `one_room_mystery`, `dinner`, `interrogation`, `family_ensemble`, `golden_hour_exterior`, `open_line`, `time_loop_room`, `security_cam`, `emergency_broadcast`). Features automated prompt sanitation, Causal Validation Gate, Universal Continuity Invariants (prop lifecycle, environmental immutability, zone posture compatibility, reach limits, timeline/transportation lock-in, physical scene resolution transitions), 3-axis character voice fingerprinting (`lexical_register`, `syntax_habit`, `cadence_variety`, `code_switching`), `PropSpec.spoken_referent` decoupling and comma-punctuated Action-Dialogue Subtext Gap table-read polish (without em-dash splices), automated TypeScript linter integration, direct story selection (`--story`), story extractor CLI (`story_extractor.py`), a multi-engine divergence-first story idea & feature-spine generator (`ideation/ideate.py` across `moral_dilemma`, `relationship_faultline`, `pressure_escalation`, `worldview_collision`, and `epistemic_reversal` with `--scale {short,feature}` and intra-batch slate diversity auditing), and a multi-genre automated evaluation battery (`test_battery.py`). See [scripts/writer/README.md](scripts/writer/README.md).
- **Feature-Film Screenplay Development Harness (`scripts/feature_writer/`)**: Standalone stdlib-Python feature screenplay system (separate from `scripts/generator/` and `scripts/writer/`) implementing all 4 architectural layers: isolated per-project Git + SQLite state machine, durable `FeatureWorkflow` pause/resume runner, Fountain AST & 12pt Courier paginator, lossless Final Draft XML (`.fdx`) exporter/importer, tiered `ModelRouter` with prefix caching, `min_p` / zero-think prose sampling, & cost caps (including `--preset cine-mas` role-specialized open-weight routing across `kimi-k3.1-pro:cloud` prose, `--antagonist-model` `glm-5.4:cloud` uncensored egoist/antagonist turns, `--sandbox-model` `gemma4:cloud` ensemble turns, `--audit-model` `gemini-4-neon` symbolic/subtext audits, and `--fast-model` `deepseek-v4.1-flash:cloud` extraction), Phase A MUSE 6-artifact `ShowrunnerArchitect` + S2 `ForkSearchEngine` + CFPG symbolic plant/payoff & abstract mechanism dedup gates, Phase B knowledge-masked `CharacterActorSandbox` (with pairwise shared common ground, suppressed pressure, and peer-redacted `subtext_thought` translated into physical action by `ScreenplayWriterAgent`) + transactional `StateUpdaterAgent`, ConStory-Bench 5-category `ContinuityAuditor` + MUSE 3-scope `FastRevisionEngine`, `100-Endings` tension probe, blind masked-ID speaker verification + *DuoDrama* `ExReflect` cold-reader subtext & anti-Flanderization probes, de-biased `CrossFamilyCoveragePanel`, dual human-reader triangulation, Anchor counterfactual admission + sharded ACE playbooks + `HarnessEvolver` behind a Read-Only `VerifierFirewall`, license-hygienic POLARIS/SERGE Slow-Loop corpus export + `DynamicPenaltyBuffer`, Screenplay Physics Linter (Stephen Follows 2026 empirical runtime), Line-Producer Producibility & Schedule Engine, and deterministic multi-beat kinetic NSS v0.2 / Project Overlord export bridges (`export-nss` with `--enrich-nss` enabled by default on `run`, `export-set-specs`, `sync-set-ids`). See [scripts/feature_writer/README.md](scripts/feature_writer/README.md).

### 2. Prompt Engineering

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

#### Model-Specific Prompt Optimization (Gemini Flash LLM) & Distributed Style Architecture

When generating assets with generative AI models, different models excel with different prompt structures (e.g. chronological action progression for LTX, integrated multimodal alignment syntax for MiniMax, positive photographic framing for Nano Banana, and structured cinematic descriptors for Omni/Veo).

The pipeline incorporates an automated **Prompt Optimizer** powered by the Gemini Flash workhorse LLM (`gemini-helium`). Before any prompt is dispatched to an AI model, the optimizer loads the corresponding official prompting guide and rewrites the generic cinematic prompt into a model-optimized format:

- **Distributed Style Architecture**: Prompts avoid top-heavy monolithic style prefixes (`"4K photorealistic cinematic..."` at line 1). Instead, scene context and `@tag` character references occupy the top position, descriptive styles (lighting, optics, performance, physics) live directly inside the body sections they govern, and technical format/resolution/grain sits in a suffix stack before strict positive locks.
- **Discrete FOV in Degrees**: Camera focal lengths are mapped to standardized discrete FOV degree anchors (`107°`, `84°`, `63°`, `47°`, `29°`, `18°`, `12°`, `8°`), avoiding confusing camera brand names or raw millimeter strings.
- **Physical Kinematics**: Camera movement and actor velocities are explicitly quantified in **km/h** (`camera tracks at 5 km/h`, `actor walks at 4 km/h`), while atmosphere is expressed in **% and distance** (`fog density 30% visible at 12m depth`).
- **Observable Muscle Performance (Action vs Mood)**: Abstract emotional descriptions are translated into concrete physical actions (jaw clenching, visible breath, eye catch-lights, swallowing) to prevent flat mannequin expressions.
- **Reverse-Angle Continuity**: In shot-reverse-shot dialogue sequences, operator axis and shadow-side camera placement are preserved to ensure key/fill lighting direction never flips across cuts.
- **Flux Image (`flux-2-dev`)**: References [`references/Prompting_Guide_Flux.md`](file:///home/leon/Downloads/shots/references/Prompting_Guide_Flux.md). Optimizes for `Subject + Action + Style + Context` structure, natural language descriptive phrases, quotation marks for text/typography, explicit `#HEX` color codes, and multi-reference image composition without negative prompts.
- **Qwen Image 2.1 (`qwen-image-2.1`)**: Uses the built-in Qwen 3.5 9B Prompt Enhancer inside [`comfy/image_to_image_qwen_image_2_1.json`](file:///home/leon/Downloads/shots/comfy/image_to_image_qwen_image_2_1.json); external Gemini/Ollama `PromptOptimizer` rewriting is automatically skipped so prompts are refined natively in ComfyUI with `<image1>`..`<imageN>` reference tagging. Pass `--no-optimize-prompts` to set `refine_prompt: false` in the workflow and send the concise direct prompt without running the 9B enhancer.
- **LTX Video (`ltx-2.3`, `ltx-2.5`)**: References [`references/Prompting_Guide_LTX.md`](file:///home/leon/Downloads/shots/references/Prompting_Guide_LTX.md). Optimizes for present-tense chronological progression ("Initially...", "A moment later..."), physical emotion cues, quoted dialogue, and concrete camera terms.
- **MiniMax Video (`minimax-h3`)**: References [`references/Prompting_Guide_MiniMax.md`](file:///home/leon/Downloads/shots/references/Prompting_Guide_MiniMax.md). Optimizes for structured multimodal tags (`integrated_multimodal_description`, `overall_soundscape`, `non_diegetic_music`) and exact first/last frame reference alignment syntax (`<Picture 1> aligns with 0.00s...`).
- **Nano Banana Image (`nano-banana-3`, `nano-banana-2.1`, `nano-banana-2`, `nano-banana-pro`, `nano-banana-2-lite`, `gemini-nano-banana-3`, `gemini-nano-banana-2.1`, `gemini-3.1-flash-image`, `gemini-3-pro-image`)**: References [`references/Prompting_Guide_NanoBanana.md`](file:///home/leon/Downloads/shots/references/Prompting_Guide_NanoBanana.md). Optimizes for strong starting operational verbs, positive framing, multimodal relationship formulas (`[Reference images] + [Relationship instruction] + [New scenario]`), and specific photographic parameters.
- **Omni Flash Video (`gemini-omni-1.2-flash`, `gemini-omni-1.2-flash`, `gemini-omni-flash-preview`)**: References [`references/Prompting_Guide_Omni_Flash.md`](file:///home/leon/Downloads/shots/references/Prompting_Guide_Omni_Flash.md). Optimizes around single scene continuity, removing unwanted elements, simple editing prompts, audio prompting, timecode sequencing, and image role tags (`<FIRST_FRAME>`, `<IMAGE_REF_N>`).
- **Veo Video (`veo-3.1-lite`, `veo-3.1-fast`, `veo-3.1`)**: References [`references/Prompting_Guide_Omni.md`](file:///home/leon/Downloads/shots/references/Prompting_Guide_Omni.md). Optimizes around Subject, Background, Lighting, Camera motion, Temporal elements, and Audio.

Prompt optimization is **enabled by default** across all generation, regeneration, styling, motion, and export workflows. To bypass optimization and pass raw generic prompts directly to the models, pass the `--no-optimize-prompts` CLI flag.

### 3. Consistency Protocols

- **Character DNA:** Every character must have a defined set of traits: Name, Age, Physical traits, Clothing, Art style, and a Unique Identifier (e.g., a mole, scar, or specific accessory).
- **Wardrobe & Condition State Tracking:** The `ContinuityStateMachine` tracks dynamic character state changes (e.g., `wet clothing`, `jacket removed`, `disheveled`, `injured/bloodied`) across beats, allowing downstream renderers and prompt generators to invalidate and adapt character styling anchors dynamically.
- **Environmental Bible:** Use orthographic interior elevations (North, East, South, West views) and high-fidelity rectilinear Wide Master shots to lock in location spatial DNA.
- **Standing Sets:** The pipeline composes scenes from three library layers:
  1. **Archetypes** — characters, vehicles, animals.
  2. **Standing Sets** — the rooms / locations they inhabit (e.g., `warehouse`, `hospital_or`, `airplane_cabin`).
  3. **Dressing Props** — furniture and small objects.
- **Action Zones:** Standing Sets provide **Action Zones** — specialized snap points with metadata (`archetype_tags`, `facing_deg`) that define where characters can be placed and what they can do (e.g., `seated_at_bar_zone`). These zones handshake with character archetypes to drive deterministic 3D blocking.
- **Anchor Elements:** Identify one "Anchor Element" (e.g., a specific lamp or pipe) that appears in every shot of a location to help the AI orient itself.

### 4. Cinematography Defaults & Discrete FOV Table

- **Standard Discrete FOV Anchors:**
  - `107° FOV`: Ultra-wide establishing master (14–16mm equiv).
  - `84° FOV`: Wide angle group blocking (20–24mm equiv).
  - `63° FOV`: Observational wide (28–35mm equiv).
  - `47° FOV`: Neutral human perspective medium shot (40–50mm equiv).
  - `29° FOV`: Portrait compression / Medium close-up (75–85mm equiv).
  - `18° FOV`: Natural close portrait / Close-up (100–135mm equiv).
  - `12° FOV` / `8° FOV`: Tele-detail / Prop insert / Macro / Extreme compression.
- **Preferred Camera Movements:** Dolly In/Out, Orbit, Crane, Tilt, Pan.
- **Camera Angle Decision Framework:** A universal reference (`references/camera_angle_framework.md`) that maps dramatic intent to camera angles (low angle = power/dominance, high angle = vulnerability, dutch = instability, etc.). This framework is automatically loaded and injected into every content-parser LLM prompt to guide shot height and angle decisions.
- **Per-Template Cinematography Guides:** Templates can define an optional `cinematography_guide` field in their `template.json` with standing-set-specific rules, role-to-camera mappings, and recommended shot sequence patterns. These are auto-discovered at startup and injected into LLM prompts when the metadata's locations match a template. Templates without a guide use only the generic cinematic rules and the universal framework.

### 5. Audio & Music

- **Music Prompts:** Must specify BPM, genre, key instruments, and vocal style (e.g., "115 BPM upbeat modern pop...").
- **Voice Style:** Describe the "texture" of the voice (e.g., "gritty speech, gravelly narration, monotone").
- **Voice Catalog & OmniVoice Samples:** Reference voice samples for character dubbing and voice conversion are cataloged in `voices/voices.json`. Additional accent/gender/age sample voices can be batch-generated via ComfyUI (`comfy/text_to_voice_omnivoice.json`) using `npx tsx scripts/generate_omnivoice_samples.ts`.

### 6. Scene Archetype Generation

- **Library & Patterns:** The library contains 18 archetypes divided into **face-to-face** (e.g., tables) and **side-by-side** (e.g., car seats, couches) patterns.
- **Smart Helpers:** For placements, use `seat_actor` and `stand_actor` in `archetype_helpers.py`. They ensure yaw safety via `yaw_to_face(actor_xy, target_xy)`. Never hardcode `yaw_deg` or placement constants.
- **Smart Camera Pairs:** Use smart camera helpers (e.g., `add_ots_pair_smart`, `add_cu_pair_smart`) from `_camera_kit.py`. These derive positions from eyeline-based geometry and use posture-aware constants (`SHOULDER_DROP`, `EYE_FALLBACK_Z`) and a codified lens cheat sheet (`lens_for_distance`).
- **Camera Roles (`use_for` tags):** Differentiate camera intent carefully. Dirty MCUs use `["dialogue_exchange", "reaction"]`, clean MCUs use `["isolation", "internal_moment"]`, clean CUs use `["emotional_climax", "revelation"]`, and OTS use `["dialogue_exchange", "confrontation"]`.
- **Off-axis Actors:** Clean cameras inherently focus on one actor. The off-axis actor is hidden visually but present acoustically by using `hide` tagging (e.g., `ACTOR_B:render+shadow`).
- **Modularity:** Archetypes are generated modularly from `blender/archetypes/` into `templates/<id>/`. The output includes a `source.py` which is a fully valid, self-contained Python snapshot that inlines all dependencies. Test offline structural integrity using `_test_harness.py`.

### 7. Beat-Driven Relational Blocking & Dynamic Cameras

- **Beat Staging:** For scenes where characters move between physical locations (e.g. entering a store, pouring coffee, moving to a counter), the screenplay is parsed into distinct **beats** inside `relational_blocking.beats[]`. Actors are dynamically positioned and oriented based on their assigned action zones for each beat.
- **Deduplication Sanitizer:** Any shot referencing a global beat must not contain a shot-specific `actors` override array (to satisfy strict relational schemas). The pipeline programmatically sanitizes the generated sequence to strip conflicting `actors` overrides from beat-referenced shots, preserving all shots and their correct beat mappings.
- **Active Character Visibility:** During beat transitions, any character defined in the project slots that is not active in the current beat is automatically hidden (along with all of their posture variants) in Blender to maintain narrative and visual correctness.
- **Default Zone Orientation:** If target coordinates or face targets are unresolved or omitted for a beat actor, the system defaults to the action zone's predefined `facing_deg` yaw. This ensures characters always face the correct direction relative to the furniture/station (e.g., facing a beverage station while preparing coffee) instead of facing sideways.
- **Doorway Exit Rule:** If the beat indicates exit/departure ("exit", "leave", or "depart" in the beat ID or description) and the action zone is a door or entry/exit point, the character's facing angle is dynamically flipped by 180 degrees. This ensures characters face the door and exit outwards rather than standing backwards.
- **Director-Driven Dynamic Cameras:** In Phase 1.5, the dramatic director binds each camera shot to a specific beat via the `beat` field in the shot schema. During Phase 2, the orchestrator and Blender scene builder resolve character positions dynamically for each shot based on its bound beat, and automatically align cameras to frame the custom staging.
- **Multi-Point Raycasting Occlusion Check:** Camera blocker detection checks lines of sight from the active camera to visible actors at three distinct heights (eye, chest, and waist). This prevents narrow objects (like vertical frame posts) from slipping through thin single-ray checks.
- **Group-Based Blocker Hiding:** If any part of a composite dressing asset (e.g. `counter_wire_rack`, `donut_display_case`, `slushie_machine`) is hit by an occlusion ray, the entire asset collection is hidden concurrently to prevent floating meshes or partial frame visibility.
- **Territorial Barrier Exemption:** Central structural assets like the main checkout counters, bar counters, and office desks are explicitly exempted from auto-hiding to maintain staging logic and prevent hero props resting on them from floating.

### 8. ID Pass (Reliable Actor Visibility Detection)

- **Unlit Emission Rendering:** During the Blender rendering phase, a dedicated **ID Pass** is rendered in addition to the beauty and depth passes. This pass isolates actor figures as flat, unlit emission colors at strength 1.0 against a transparent/black background with all lighting and set geometry hidden.
- **Pixel-Perfect Visibility:** The resulting image (`id_pass.png`) is registered in the Blender metadata JSON via `id_pass_path`. The `MannequinEditor` scans this ID pass by counting exact non-black pixels matching each character's assigned mannequin color.
- **Elimination of False Positives:** This eliminates false positives caused by scene lighting color shifts, warm-toned backgrounds (e.g. beige walls or mahogany wood matching red/yellow mannequins), or camera near-plane clipping (where a character is completely clipped out of the lens but their projected 2D bounding box remains huge).

### 9. Micro-Drama OTS Shot Coercion

- **Vertical Aspect Ratio Optimization:** In 9:16 vertical layouts (micro-dramas), Over-The-Shoulder (OTS) shots are avoided because the foreground shoulder is cropped awkwardly, visually distracting, and claustrophobic. Furthermore, the image model struggles to perform color replacement on the foreground character's mannequin due to the very small, partially visible mesh.
- **Sequence Coercion:** At the start of pre-production, if `--video-type micro-drama` is specified, the pipeline automatically loops through the sequence's scene shots and relational blocking shots, coercing any shot type containing `'OTS'` or `'SHOULDER'` to `'MCU'`. This guides the archetype matcher to naturally select close-up cameras.
- **Binding Coercion:** Right before writing `binding.json`, the orchestrator inspects the assigned template camera names. If any OTS camera is found (e.g., `CAM_ots_a_over_b` or `CAM_ots_lawyer_to_witness`), it is programmatically replaced with its clean, non-OTS close-up equivalent (e.g., `CAM_mcu_a_clean` or `CAM_witness_single`).

### 10. Insert Shots & Prop Conditioning

- **Prop-Centric Focus (Approach 1):** `INSERT` shots are strictly reserved for concrete placed set/tabletop props (`shot_type: INSERT`), never character IDs or unplaced `held_by:` personal props. Single-character hand/gesture beats or held-prop tics automatically upgrade to tabletop-inclusive `MCU` (`50mm`) framing on the character so their 3D mannequin renders in `beauty.png` and `id_pass.png`.
- **Blender & Pipeline Mannequin Culling:** Character mannequins are hidden during Blender rendering on pure prop `INSERT` shots so unposed torsos never block 85mm macro lenses. Pure still-life cutaways maintain `0 HUMANS IN FRAME`, preventing diffusion models from forcing human faces or limbs into inanimate close-ups.
- **Prop Reference Ingestion:** Insert shots condition directly on the canonical prop reference image loaded from the vault (`vault/props/<prop_id>/reference.png`), resurfacing 3D placeholder geometry into photorealistic props matching the exact textures, materials, and hardware established in pre-production.
- **Edge-Anchored Limb-Aware Interaction Inserts (`interacting_characters`):** When a placed-prop `INSERT` features hands/sleeves or footwear contacting the prop (`interacting_characters`), Blender exports camera-relative character entry edges (`offscreen_character_directions` in `metadata.json`). `MannequinEditor` photorealizes the clean 0-human prop plate first (Step 0) and then runs sequential per-character limb-composite passes bringing each character's hand/sleeve (or boot) in from their computed screen edge, while `buildDirectorVideoPrompt` preserves limb motion without re-introducing faces or torsos.

### 11. Sequential Character Replacement & QA Invariants

- **Localized Inpainting Turn Isolation:** When a shot contains multiple characters (e.g. 3 characters across a room), `MannequinEditor` performs sequential turn-by-turn replacements from farthest to closest. Each prompt strictly enforces localized replacement of _only_ the targeted colored placeholder, explicitly forbidding redrawing or altering already-photorealistic characters, shifting spatial coordinates, or re-rendering room furniture and lighting.
- **Strict Composition & Identity QA Invariants:** The `VisualQAGate` checks intermediate turns against the previous step image. If an intermediate turn modifies previously rendered characters, alters their facial likenesses or wardrobe, displaces the new character to a different part of the room, or regenerates room furniture, `compositionPreserved` is marked false with a targeted corrective repair prompt injected into attempt 2.

### 12. Dialogue Synchronization & Voice Conversion Protocol

- **Local & Cloud Model Audio Capabilities:** Generative video models (both local LTX 2.5 in ComfyUI and cloud Google Veo) synthesize genuine spoken dialogue audio aligned with on-screen character mouth movements when prompted with dialogue.
- **Automated Voice Conversion (Chatterbox):** Because video models do not generate consistent character voices across distinct shots, the pipeline automatically runs **Chatterbox Voice Conversion (`comfy/video_to_audio_vc.json`)** on any video clip with an audio stream. This replaces the model's transient voice with the canonical character sample (`voice_ref_wav`) while preserving 100% of the native phoneme timing and lip-sync cadence.
- **Shot Assembly Duration Preservation:** Video takes are never truncated with arbitrary duration parameters during shot assembly. FFmpeg uses `-shortest` so the full duration generated by the video model (e.g. 5.04s) is preserved, ensuring spoken lines near the end of a shot are not clipped.
- **Safe Voice Reference Resolution:** Character voice references are resolved against existing datasets in `voices/` via `resolveVoiceRef()`, preventing `ENOENT` crashes and preventing accidental fallbacks to unaligned $t=0.0\text{s}$ TTS.

## Workspace Organization

- `/comfy`: Contains JSON workflow files for various generation tasks.
  - `image_to_image_flux2_dev.json`: Multi-reference image editing and mannequin replacement with Flux.2 Dev.
  - `image_to_image_qwen_image_2_1.json`: Multi-reference image editing and mannequin replacement with Qwen Image 2.1 (with built-in Prompt Enhancer).
  - `image_to_video_ltx.json`: LTX-based video generation.
  - `image_to_video_minimax_h3.json`: MiniMax-H3 video generation.
  - `text_to_image.json`: Standard 1920x1080 generation.
  - `text_to_speech.json`: MP3 output.
- `/references`: Stores character sheets, location turnaround images, and the universal `camera_angle_framework.md`.
- `/output`: Target directory for generated assets.

## Workflow Integration

When building pipeline scripts in Node.js, refer to `fluent-ffmpeg` for post-processing and the Ollama/ComfyUI local APIs for generation. Always validate the existence of reference images before initiating a "Shot Assembly" protocol.

## Costs

For any testing or debugging find ways to limit the use of cloud-based models. Using cloud-based generative AI services like Nano Banana and Google Veo can be expensive, especially if you're generating large numbers of assets. It's recommended to use these services in conjunction with local GPU instances for faster and more cost-effective results.

## Getting Started

### Prerequisites

- [ComfyUI](https://github.com/comfyanonymous/ComfyUI) installed and running with required custom nodes.
- [Blender](https://www.blender.org/) v5.2.0+ installed (for 3D blocking).
- Node.js (v20+) and FFmpeg installed.

### Installation

1. Clone the repository:
   ```bash
   git clone https://github.com/your-repo/shots.git
   cd shots
   npm install
   ```
2. Set up your environment variables in a `.env` file:

   ```bash
   # Core AI / Gemini Models
   GEMINI_API_KEY=your-gemini-api-key
   GEMINI_DECISION_MODEL=gemini-decision-2    # Tier 0 calibrated decision gate (QA, scoring, catalog/voice routing, posture screening)
   GEMINI_DECISION_GATE=1                     # Set to 0 to disable Tier-0 Decisions API pre-gates (enabled by default)
   GEMINI_FAST_MODEL=gemini-helium    # Tier 1 fast model: prompt optimization, prop matching, catalog filter, ideation conversion
   GEMINI_MODEL=gemini-helium                 # Tier 2 workhorse model: iterative 3D set building, screenplay drafting, QA escalation
   GEMINI_THINKING_MODEL=gemini-4-neon        # Tier 3 thinking model: screenplay parsing, dramatic direction, coverage, 3D planning
   # GEMINI_THINKING_LEVEL=MEDIUM             # Optional global override (leave unset so per-task MINIMAL/LOW/MEDIUM/HIGH levels apply)
   GEMINI_SERVICE_TIER=flex                   # Optional service tier ('flex' = 50% cost reduction, 'standard', or 'priority')
   OVERLORD_DECISION_VERIFY=1                 # Set to 0 to disable Tier-0 Decisions pre-gate in 3D set verify_scene.py

   # Local Ollama Offload (Optional, $0 cloud token cost)
   OLLAMA_THINKING_MODEL=muse-glimmer-1.5     # Local LLM for thinking/planning, Overlord blueprints, and tool loops
   OLLAMA_LLM_MODEL=qwen4:35b-a3b-q4_K_M               # Local LLM for workhorse prose and PromptOptimizer when PROMPT_OPTIMIZER_PROVIDER=ollama
   OLLAMA_VISION_MODEL=qwen4:35b-a3b-q4_K_M   # Local VLM for VisualQAGate when QA_PROVIDER=ollama (with gemini-decision-2 pre-gate)
   # COMFY_VISION_MODEL=qwen3.5               # Local ComfyUI Qwen 3.5 model label when QA_PROVIDER=comfyui
   # COMFY_VISION_MAX_IMAGE_DIM=1920          # Optional max dimension for ComfyUI Qwen 3.5 composite QA grids
   # PROMPT_OPTIMIZER_PROVIDER=ollama         # Set to 'ollama' to run per-shot prompt optimization locally
   # QA_PROVIDER=ollama                       # Set to 'ollama' or 'comfyui' (comfy/image_to_text_qwen3_5.json) to run Visual QA escalation locally
   DIRECTOR_STYLE_BATCH=1                     # Default multi-shot `director style` runs to Gemini Batch API (50% off images; override with --no-batch)

   # Cloud Providers & APIs
   GOOGLE_APPLICATION_CREDENTIALS=/path/to/key.json # Google Cloud Service Account key (for Veo, Cloud TTS)
   OPENAI_API_KEY=your-openai-api-key               # Required only when using --image-model openai-gpt-image-2
   FAL_KEY=your-fal-api-key                         # Required only when using cloud video models (e.g., --video-model seedance-2.0)

   # Local Runtimes & Paths
   COMFYUI_URL=http://127.0.0.1:8188          # ComfyUI API URL (can also use COMFY_URL)
   COMFYUI_OUTPUT_PATH=/path/to/comfyui/output # Filesystem path to ComfyUI output directory
   BLENDER_PATH=/path/to/blender              # Path to Blender 5.2+ binary for 3D blocking & scene derivation
   SHOTS_RENDER_ENGINE=BLENDER_EEVEE_NEXT     # Optional preview render engine (BLENDER_EEVEE_NEXT, CYCLES)
   SCENE_ASSETS_DIR=/path/to/assets           # Optional override path for 3D set generator asset library

   # Financial Governance & Approvals
   GOVERNANCE_REQUIRE_STORYBOARD_APPROVAL=false # Set to false to disable Video Village storyboard approval pauses globally
   GOVERNANCE_TRAIL_MODE=audit                  # Financial governance audit mode ('audit' or 'off')
   GOVERNANCE_BUDGET_MODE=observe               # Budget enforcement mode ('observe', 'warn', 'cap')
   GOVERNANCE_BUDGET_CAP=50.00                  # Cumulative spend ceiling in USD before halting (when mode is 'cap')
   GOVERNANCE_PER_ACTION_THRESHOLD=5.00         # Per-action cost threshold in USD triggering approval warnings
   GOVERNANCE_GATES_PRE_MODE=warn               # Pre-generation budget check gate ('observe', 'warn', 'block')
   GOVERNANCE_GATES_POST_MODE=warn              # Post-generation budget check gate ('observe', 'warn', 'block')
   ```

   | Variable                                 | Description                                                                                                                | Default / Required                                |
   | :--------------------------------------- | :------------------------------------------------------------------------------------------------------------------------- | :------------------------------------------------ |
   | `GEMINI_API_KEY`                         | Google Gemini API key from [Google AI Studio](https://aistudio.google.com/app/api-keys).                                   | **Required**                                      |
   | `GEMINI_DECISION_MODEL`                  | Tier-0 calibrated Decisions API model for zero-output-token QA gates, scoring, and `choice` routing.                       | `gemini-decision-2`                               |
   | `GEMINI_DECISION_GATE`                   | Enables Tier-0 `gemini-decision-2` pre-gates/routing in TS modules (`0`/`false` disables).                                 | `1` (enabled)                                     |
   | `GEMINI_FAST_MODEL`                      | Tier-1 fast/low-cost model for per-shot prompt optimization, prop matching, catalog filtering, and ideation structuring.   | `gemini-helium`                                   |
   | `GEMINI_MODEL`                           | Tier-2 workhorse Gemini model for iterative 3D set patching, screenplay drafting, and QA escalation.                       | `gemini-helium`                                   |
   | `GEMINI_THINKING_MODEL`                  | Tier-3 thinking/planning Gemini model for high-level narrative planning, dramatic direction, coverage, and 3D blueprints.  | `gemini-4-neon`                                   |
   | `GEMINI_THINKING_LEVEL`                  | Optional global thinking-level override (`MINIMAL`, `LOW`, `MEDIUM`, `HIGH`). Leave unset for calibrated per-task levels.  | Unset (per-task)                                  |
   | `GEMINI_SERVICE_TIER`                    | Gemini API service tier (`flex` for 50% off synchronous calls with 10-min queue patience, `standard`, or `priority`).      | `standard` (`.env` sets `flex`)                   |
   | `PROMPT_OPTIMIZER_PROVIDER`              | Provider for `PromptOptimizer` (`gemini` or `ollama`).                                                                     | `gemini`                                          |
   | `OLLAMA_THINKING_MODEL`                  | Local Ollama thinking/planning model for Director shotlist, Overlord planner, and Script Writer Stage 1.                 | `muse-glimmer-1.5`                                |
   | `OLLAMA_LLM_MODEL`                       | Local Ollama text model used when `PROMPT_OPTIMIZER_PROVIDER=ollama`.                                                      | `qwen4:35b-a3b-q4_K_M`                            |
   | `QA_PROVIDER`                            | Default Visual QA escalation provider (`gemini`, `ollama`, or `comfyui`, all optionally fronted by `gemini-decision-2`). | `gemini`                                          |
   | `OLLAMA_VISION_MODEL`                    | Local Ollama vision model used when `--qa-provider ollama` / `QA_PROVIDER=ollama`.                                         | `qwen4:35b-a3b-q4_K_M`                            |
   | `COMFY_VISION_MODEL`                     | Model label used when `--qa-provider comfyui` / `QA_PROVIDER=comfyui` (`comfy/image_to_text_qwen3_5.json`).                | `qwen3.5`                                         |
   | `COMFY_VISION_MAX_IMAGE_DIM`             | Max image dimension (px) for single frames (default `1024`) or composite labeled QA grids (default `1920`) in `ComfyVisionProvider`. | `1024` / `1920`                             |
   | `DIRECTOR_STYLE_BATCH`                   | When `1`, defaults multi-shot `director style` runs to `--batch` (50% off Nano Banana; override with `--no-batch`).        | `0` (`.env` sets `1`)                             |
   | `OVERLORD_SPLIT_PLANNER_BUILDER`         | Splits Project Overlord into Phase 1a planner (`GEMINI_THINKING_MODEL`) and Phase 1b–5 builder (`OVERLORD_BUILDER_MODEL`). | `1` (enabled)                                     |
   | `OVERLORD_PROVIDER`                      | Default model provider for Project Overlord (`gemini`, `ollama`, or `ollama-cloud`; overridden by `--provider`).           | `gemini`                                          |
   | `OVERLORD_VISION_MODEL`                  | Vision model override for Overlord v2 staging review (`reviewer.py`).                                                      | Provider default (`qwen4:35b-a3b-q4_K_M` / `kimi` / Gemini) |
   | `OVERLORD_OLLAMA_FREE_VRAM`              | Unloads local Ollama models (`keep_alive: 0`) before ComfyUI / Blender GPU renders in Project Overlord (`0` disables).     | `1` (enabled)                                     |
   | `GOOGLE_APPLICATION_CREDENTIALS`         | Path to Google Cloud Service Account JSON key (for Veo, Cloud TTS).                                                        | Optional (cloud video/TTS)                        |
   | `OPENAI_API_KEY`                         | OpenAI API key for DALL-E / GPT image generation.                                                                          | Optional (required for `openai-gpt-image-2`)      |
   | `FAL_KEY`                                | Fal.ai API key for cloud video diffusion backends.                                                                         | Optional (required for `seedance-2.0`)            |
   | `COMFYUI_URL`                            | Local ComfyUI API server URL (alias: `COMFY_URL`).                                                                         | `http://127.0.0.1:8188`                           |
   | `COMFYUI_OUTPUT_PATH`                    | Absolute filesystem path where ComfyUI saves generated media outputs.                                                      | Optional                                          |
   | `BLENDER_PATH`                           | Absolute path to the Blender 5.2+ executable binary.                                                                       | `blender`                                         |
   | `SHOTS_RENDER_ENGINE`                    | Blender render engine used for set generator previews (`BLENDER_EEVEE_NEXT`, `CYCLES`).                                    | `BLENDER_EEVEE_NEXT`                              |
   | `SCENE_ASSETS_DIR`                       | Directory containing GLB asset models for autonomous 3D set synthesis.                                                     | Local asset catalog                               |
   | `GOVERNANCE_REQUIRE_STORYBOARD_APPROVAL` | When `false`, globally disables interactive approval pauses before generation.                                             | `true` (attended mode)                            |
   | `GOVERNANCE_TRAIL_MODE`                  | Records cost, duration, and token usage into an audit trail (`audit` or `off`).                                            | `audit`                                           |
   | `GOVERNANCE_BUDGET_MODE`                 | Budget governance enforcement behavior (`observe`, `warn`, `cap`).                                                         | `observe`                                         |
   | `GOVERNANCE_BUDGET_CAP`                  | Cumulative dollar spend cap in USD. Halts execution if reached in `cap` mode.                                              | Unlimited                                         |
   | `GOVERNANCE_PER_ACTION_THRESHOLD`        | Per-action cost threshold in USD triggering warnings before expensive calls.                                               | Unset                                             |
   | `GOVERNANCE_GATES_PRE_MODE`              | Action gate mode evaluated before calling third-party AI APIs (`observe`, `warn`, `block`).                                | `warn`                                            |
   | `GOVERNANCE_GATES_POST_MODE`             | Action gate mode evaluated after receiving generation results (`observe`, `warn`, `block`).                                | `warn`                                            |

### Usage

#### Generate a new production

To generate a cinematic movie from a Noosphere Screenplay Syntax (.nss.md) script:

```bash
npx tsx src/cli.ts generate [options]
```

**Options:**

- `-i, --input <script.nss.md>` (Required) Path to the screenplay Noosphere Screenplay Syntax (.nss.md) file.
- `-m, --metadata <file.json>` Path to an optional metadata JSON file for overriding project details (automatically compiled from script by default).
- `-o, --output <dir>` Output directory for the generated assets (default: `./output`).
- `--model <name>` Gemini workhorse model for reasoning and QA escalation (default: `gemini-helium`, configured via `GEMINI_MODEL`).
- `--thinking-model <name>` Gemini thinking/planning model for high-level tasks like dramatic direction, screenplay parsing, and spatial blocking (default: `gemini-4-neon`, configured via `GEMINI_THINKING_MODEL`).
- `--fast-model <name>` Fast/low-cost model for per-shot prompt optimization and prop matching (default: `gemini-helium`, configured via `GEMINI_FAST_MODEL`, or `qwen4:35b-a3b-q4_K_M` when `--optimizer-provider ollama`).
- `--optimizer-provider <provider>` Prompt optimizer backend: `gemini` (default) or `ollama` (local `qwen4:35b-a3b-q4_K_M`).
- `--comfy-url <url>` ComfyUI API URL (default: `http://localhost:8188`).
- `--mode storyboard` **Storyboard Mode:** Bypass high-fidelity AI generation and rapidly assemble a video storyboard using static Blender scene renders and TTS dialogue.
- `--images-only` Only generate shot base-frames (skips video/audio).
- `--blocking-only` **Blocking Mode:** Only generate technical blocking diagrams for each shot.
- `--locations-only` **Location Mode:** Only generate location master shots and directional views.
- `--palette <string>` Global visual style and color palette applied to every generated frame (default: `Cinematic`). Accepts genre keywords (e.g., `"Neo-Noir, 1950s Crime Drama, Photorealistic"`), hex color codes (e.g., `"#353C58, #B8BECA, Muted earth tones"`), or any descriptive art-direction string. Can also be set via the `global_style` field in the metadata JSON file; the CLI flag overrides the metadata value.
- `--resolution <res>` Image resolution: `512`, `1K`, `2K`, or `4K` (default: `1K`; `512` is supported by `nano-banana-2` / `gemini-3.1-flash-image`, `flux-2-dev`, and `qwen-image-2.1`; `qwen-image-2.1` supports native output up to `2K` — pair with `--upscale 2` for 4K; `nano-banana-2-lite` supports `1K` only; other models use `1K`, `2K`, or `4K`). Use lower resolutions to reduce API costs during debugging.
- `--image-model <model>` Image generation model (default: `nano-banana-3`). Options: `nano-banana-3` or `gemini-nano-banana-3` (Nano Banana 3), `nano-banana-2.1` or `gemini-nano-banana-2.1` (Nano Banana 2.1), `nano-banana-2` (Gemini 3.1 Flash Image), `nano-banana-pro` or `gemini-3-pro-image` (Nano Banana Pro / Gemini 3 Pro Image), `nano-banana-2-lite` or `gemini-3.1-flash-lite-image` (Nano Banana 2 Lite / Gemini 3.1 Flash Lite Image), `flux-2-dev` (local ComfyUI Flux.2 Dev), `qwen-image-2.1` (local ComfyUI Qwen Image 2.1), `openai-gpt-image-2` (OpenAI gpt-image-2). OpenAI requires `OPENAI_API_KEY` in `.env`.
- `--skip-blocking` Skip including top-down blocking diagrams in image generation prompts.
- `--contextual` **Cloud Mode:** Use shared LLM context for consistent multi-shot scene generation.
- `--variations <number>` Number of refinement turns per shot (default: `1`). When set to `2` or more, the pipeline generates an initial image, evaluates it for defects using `gemini-3-flash-preview`, then iteratively refines the image based on the feedback. Intermediate turn images are saved to `vault/shots/<scene>/<shot>/turns/` for visual comparison.
- `--video-model <model>` Video generation model (default: `ltx-2.3`). Options: `ltx-2.3` (local ComfyUI), `ltx-2.5` (local ComfyUI), `minimax-h3` (local ComfyUI), `veo-3.1-lite`, `veo-3.1-fast`, `veo-3.1` (cloud Gemini API), `gemini-omni-1.2-flash` (cloud Gemini Interactions API), `gemini-omni-1.2-flash` (cloud Gemini Interactions API), `gemini-omni-flash-preview` (cloud Gemini Interactions API), `seedance-2.0` (cloud fal.ai). Veo models generate native audio with the video.
- `--video-resolution <res>` Video output resolution (default: `720p`). Options: `360p`, `720p`, `1080p`, `1440p`, `4k`. Note: `ltx-2.3` and `gemini-omni-flash-preview` only support `720p`; `minimax-h3` and `veo-3.1-lite` support `720p` and `1080p`; `gemini-omni-1.2-flash` and `gemini-omni-1.2-flash` support `360p`, `720p`, `1080p`, `4k`; `ltx-2.5` supports `720p`, `1080p`, `1440p`, `4k`; `veo-3.1-fast` and `veo-3.1` support `720p`, `1080p`, `4k`.
- `--mannequin-edit` **Mannequin Edit Pipeline:** Renders high-fidelity PBR environment backgrounds with Blender mannequins (colored per character) and edits the mannequins in-place using Gemini's multi-image model to match character DNA sheets.
- `--render-engine <engine>` Blender render engine (default: `EEVEE`). Options: `EEVEE` (faster, real-time), `CYCLES` (slower, path-traced photorealism).
- `--phases <list>` Comma-separated list of phases to run: `parse`, `direct`, `editor`, `block`, `render`, `style`, `motion` (runs `direct,editor,block,render,style,motion` by default).
- `--skip-ambient` Skip generating ambient audio tracks for shots. Voice/TTS dialogue is still generated; only the MMAudio environmental ambiance pass is skipped.
- `--movie-id <id>` ID of an existing movie production directory to resume.
- `--new-movie-id` Force starting a new movie production with an auto-generated UUID instead of auto-resuming existing runs.
- `--unattended` Run in headless unattended mode, disabling storyboard approval pauses.
- `--no-optimize-prompts` Disable Gemini 3.7 prompt optimization for target generative models (enabled by default).

#### Working with Standing Sets

The project includes a library of 45+ high-fidelity **Standing Sets** (e.g., `warehouse`, `hospital_patient_room`, `tavern`). These are modularly organized in `blender/standing_sets/<set_id>.py` and defined as declarative JSON descriptors in `blender/sets/<set_id>.json`.
The project includes an extensive library of 67 high-fidelity **Standing Sets** (e.g., `warehouse`, `hospital_patient_room`, `tavern`, `orbital_space_capsule`, `fbi_listening_post`). Custom or missing sets are generated on demand by **Project Overlord v2** (`blender/sets/generator/main.py` — see [blender/sets/generator/README.md](blender/sets/generator/README.md)), which synthesizes a declarative `SetBlueprint` JSON, solves spatial constraints deterministically (`solver.py`), compiles the scene via `compiler.py` + `scene_lib.py` using EEVEE-Next by default (`--cycles` opt-in, `--no-vision-review` opt-out), and exports Tier 1 `modern` `.blend`/`.json` sets with validated Action Zones, Command Position ergonomics, and dynamic props.

- **Modular Builders:** Each standing set has its own dedicated Python builder module in `blender/standing_sets/<set_id>.py` decorated with `@register_set("<set_id>")`, with shared geometric macros and lighting helpers in `blender/standing_sets/_common.py`. `blender/standing_set_builders.py` serves as a lightweight backwards-compatible facade.
- **Declarative Descriptors:** Every standing set generates a standalone declarative JSON specification in `blender/sets/<set_id>.json` containing spatial dimensions, action zones, wall features, and lighting profiles.
- **Action Zones:** Each set defines multiple **Action Zones** where character archetypes can be placed. Zones include metadata for compatible poses and default camera orientations.
- **100% Single-Room Genre Coverage:** Every single one of the 22 single-room genres in `scripts/writer/genres/` has a verified, dedicated modern standing set (including specialized bottle environments like `orbital_space_capsule` for `space_capsule`, `deep_sea_bathysphere` for `bathysphere_descent`, `radio_broadcast_booth` for `midnight_dj`, `broadcast_news_studio` for `emergency_broadcast`, `antique_pawn_shop` for `cursed_pawn_shop`, and `vhs_media_lab` for `analog_horror`).
- **Modular Builders & Declarative Descriptors:** Standing sets are modularly organized in `blender/standing_sets/<set_id>.py` and defined as declarative JSON descriptors in `blender/sets/<set_id>.json` containing spatial dimensions, action zones, wall features, and lighting profiles.
- **Action Zones & Command Positions:** Each set defines multiple **Action Zones** (10 to 43 per set) where character archetypes can be placed. Zones include metadata for compatible poses, facing vectors, and default camera orientations respecting Command Position rules.
- **Snap Points:** Sets also include **Snap Points** for attaching dressing props (furniture, small objects) at runtime.
- **Building the Library:** The standing sets are compiled into `props_library.blend` along with dressing props:
  ```bash
  blender --background --factory-startup --python blender/props_library_builder.py -- \
    --out props_library.blend \
    --manifest props_library.manifest.json
  ```
- **Adding New Sets:** Follow the detailed guidelines in `blender/HOW_TO_ADD_SET.md` to design, code, and register new locations.
- **PBR Textures:** Standing sets use a curated system of PBR textures (from ambientCG) mapped via Box projection. Ensure textures are prepared or download them using the utility script:

  ```bash
  python3 blender/generate_pbr_textures.py
  ```

  If any texture packs fail to download, the script automatically generates solid-color fallback images.

- **Generate Standing Set Contact Sheet:** To verify all standing sets, you can generate a text catalog or a visual grid image.
  - **Text Catalog (No Blender required):**
    ```bash
    npm run contact-sheet
    ```
    or:
    ```bash
    python3 blender/generate_contact_sheet.py --catalog-only
    ```
  - **Visual Grid Image (Requires Blender):**
    ```bash
    blender --background --factory-startup --python blender/generate_contact_sheet.py -- \
        --library blender/props_library.blend \
        --out blender/contact_sheet.png \
        --cols 6
    ```

- **Automated Batch Set Generation & Location Layouts:**
  Standing sets can be generated or regenerated in bulk using the autonomous AI set designer (`blender/sets/generator/`):

  ```bash
  # Compile canonical set specs with Command Position and circulation validation
  python3 blender/sets/generator/generate_all_specs.py

  # Dry-run validation across all 45 standing sets
  ./blender/sets/generator/.venv/bin/python blender/sets/generator/batch_runner.py --dry-run --all

  # Run generation for specific sets (with watchdog timeout and failure isolation)
  ./blender/sets/generator/.venv/bin/python blender/sets/generator/batch_runner.py --sets police_captain_office --force

  # Resume batch run across all remaining sets
  ./blender/sets/generator/.venv/bin/python blender/sets/generator/batch_runner.py --all --resume
  ```

  Generated sets include complete, collision-free camera kits (wide master, diagonal, reverse, OTS pairs, CUs, MCUs), stratified action zones, dynamic surface grounding, and PBR texturing.

#### Working with Scene Archetypes

Archetypes are stored in the `/templates` directory. Each archetype consists of a `.blend` file (geometry), a `template.json` (metadata/contract), and a `source.py` (standalone reconstruction script).

The pipeline utilizes an expanded library of 18 high-fidelity 3D scene templates (covering **face-to-face** and **side-by-side** patterns) to ensure rapid and consistent spatial blocking without hardcoded math. Creating and using these templates involves a specific workflow:

**1. Generating Scene Archetype Templates:**
Creating a new archetype follows a modular "Seed and Refine" process. The generator is driven by Python modules defined in `blender/archetypes/`.

- **A. Seed the Archetype:** Use the Python generator script to create the initial directory structure, basic room geometry, actor placeholders, and camera rigs. The generator now takes a registered archetype ID.

  ```bash
  # List registered archetypes
  blender --background --python blender/archetype_generator.py -- --list

  # Generate a single archetype
  blender --background --python blender/archetype_generator.py -- \
    --archetype-id "office_desk_2p" \
    --props-lib "/blender/props_library.blend" \
    --out "templates/office_desk_2p"
  ```

- **B. Refine the Archetype:** Open the generated `scene.blend` in the Blender IDE. Manually add high-quality furniture, adjust lighting, and fine-tune camera angles. The template includes a cleanly generated `source.py` script—a standalone reconstruction script that inlines dependencies so you can edit and run it directly inside the Blender IDE to iteratively update the geometry.
- **C. Define the Contract:** Ensure the `template.json` correctly reflects the "slots" (e.g., `ACTOR_A`, `HERO_PROP`) and available camera names (`CAM_master`, `CAM_cu_a`) so the pipeline knows how to "cast" characters into the scene. Cameras now differentiate by role using `use_for` tags (e.g., `["dialogue_exchange", "reaction"]` for dirty MCUs, `["isolation", "internal_moment"]` for clean MCUs, and `["emotional_climax", "revelation"]` for clean CUs). Clean cameras also make use of `hide` tags (like `ACTOR_B:render+shadow`) so off-axis actors are acoustically present but visually absent.
- **D. Add a Cinematography Guide (Optional):** For standing sets with specialized camera naming or role-based conventions (e.g., courtroom, hospital), add a `cinematography_guide` field to `template.json`. This provides the content-parser LLM with set-specific rules, role-to-camera mappings, and recommended shot sequence patterns — no TypeScript changes needed.
  ```json
  "cinematography_guide": {
    "rules": ["Rule 1", "Rule 2"],
    "role_camera_mapping": { "role_hint": "CAM_name_1, CAM_name_2" },
    "shot_sequence_patterns": ["For X dialogue: CAM_a -> CAM_b -> CAM_c"]
  }
  ```

**Standard Camera Nomenclature:**
When building archetypes, use the following standardized camera names in your `template.json` to ensure the matching pipeline can correctly map screenplay shots:

- `CAM_master`: Wide establishing shot of the entire scene (WS).
- `CAM_2shot`: Medium shot containing both primary actors (MS).
- `CAM_mcu_a`: Medium close-up on Actor A (MCU).
- `CAM_mcu_b`: Medium close-up on Actor B (MCU).
- `CAM_cu_a`: Close-up on Actor A (CU).
- `CAM_cu_b`: Close-up on Actor B (CU).
- `CAM_ots_a_over_b`: Over-the-shoulder looking at Actor A from behind Actor B (OTS).
- `CAM_ots_b_over_a`: Over-the-shoulder looking at Actor B from behind Actor A (OTS).
- `CAM_insert_hero`: Insert shot focusing on the primary hero prop (INSERT).

**2. Usage During Video Generation:**
The templates are utilized during the **3D Blocking** phase of the pipeline:

- **Archetype Matching:** The pipeline uses an LLM to analyze a screenplay scene and searches the template catalog for the best match (e.g., matching a scene about "two spies talking over coffee" to the `restaurant_2p_table` archetype).
- **Binding:** If a match is found with high confidence (>0.7), the system creates a `binding.json`. This "casts" specific characters from the script to template slots (e.g., `SPY_1` -> `ACTOR_A`) and selects the best camera for each shot.
- **Scene Rendering:** A rendering script loads the template’s `.blend` file, swaps placeholder empties for actual character assets, and renders consistent reference stills and **depth maps** for every shot in the scene.
- **Generative Guidance:** These renders are passed to the ComfyUI providers to ensure that the final AI-generated video perfectly follows the spatial layout and composition defined in the archetype.
- **Fallback:** If the system cannot find a suitable archetype, it falls back to a legacy generator that builds a primitive geometric scene from scratch based on the script's spatial descriptions.

**Test Archetype Generation:**
To verify the structural logic offline (camera counts, slot taxonomy, etc.), use the Python test harness:

```bash
python blender/_test_harness.py
```

To verify the overall generation logic and file integrity of the archetype system:

```bash
npx vitest run tests/archetype-generator.test.ts
```

#### Lint and Compile Screenplay Metadata

Before starting a production, the pipeline automatically compiles the `.nss.md` script at runtime. You can also manually lint or compile the screenplay metadata offline using the generator utility:

```bash
# Lint the screenplay in strict mode
npx tsx scripts/generator/cli.ts lint scripts/store_golden.nss.md --registry blender/standing_sets_catalog.json

# Draft Mode (Linter allows ? stubs to pass)
npx tsx scripts/generator/cli.ts lint scripts/store_golden.nss.md --draft

# Machine-readable diagnostics: { "render_ready": bool, "diagnostics": [...] }
npx tsx scripts/generator/cli.ts lint scripts/store_golden.nss.md --draft --json

# Compile the screenplay directly to JSON metadata
npx tsx scripts/generator/cli.ts compile scripts/store_golden.nss.md -o scripts/store_metadata.json
```

This deterministic compilation replaces the legacy LLM-based metadata extraction utility (`src/utils/metadata-generator.ts` is no longer supported).

#### Assemble a movie

To re-assemble the final movie from previously generated shot files:

```bash
npx tsx src/cli.ts assemble [options]
```

**Options:**

- `-o, --output <dir>` (Required) The project output directory containing `movie_sequence.json`.
- `--rebuild-shots` Re-run the individual shot assembly from raw media files before concatenation.

#### Regenerate a scene or shot

To selectively re-generate a specific scene or shot within a previously generated movie project, skipping redundant pre-production asset generation steps (by re-using character DNA turnaround sheets and prop reference images already on disk) and running a full post-production movie re-assembly:

```bash
npx tsx src/cli.ts regenerate [options]
```

**Options:**

- `-i, --input <script.nss.md>` (Required) Path to the screenplay Noosphere Screenplay Syntax (.nss.md) file.
- `--scene <number>` (Required) Scene number to regenerate.
- `--shot <number>` Shot number to regenerate within the scene (optional). If omitted, all shots in the scene are regenerated.
- `-m, --metadata <file.json>` Path to an optional metadata JSON file.
- `-o, --output <dir>` Output directory for the generated assets (default: `./output`).
- `--model <name>` Gemini workhorse model for reasoning and QA escalation (default: `gemini-helium`, configured via `GEMINI_MODEL`).
- `--thinking-model <name>` Gemini thinking/planning model for high-level tasks like dramatic direction, screenplay parsing, and spatial blocking (default: `gemini-4-neon`, configured via `GEMINI_THINKING_MODEL`).
- `--fast-model <name>` Fast/low-cost model for per-shot prompt optimization and prop matching (default: `gemini-helium`, configured via `GEMINI_FAST_MODEL`, or `qwen4:35b-a3b-q4_K_M` when `--optimizer-provider ollama`).
- `--optimizer-provider <provider>` Prompt optimizer backend: `gemini` (default) or `ollama` (local `qwen4:35b-a3b-q4_K_M`).
- `--palette <string>` Global visual style and color palette (default: `Cinematic`). Same format as the `generate` command.
- `--comfy-url <url>` ComfyUI URL (default: `http://localhost:8188`).
- `--mode storyboard` / `--storyboard` **Storyboard Mode:** Rapidly verify 3D staging, blocking, and dialogue timing using static Blender renders and TTS dialogue.
- `--video-model <model>` Video generation model (default: `ltx-2.3`). Options: `ltx-2.3` (local ComfyUI), `ltx-2.5` (local ComfyUI), `minimax-h3` (local ComfyUI), `veo-3.1-lite`, `veo-3.1-fast`, `veo-3.1` (cloud Gemini API), `gemini-omni-1.2-flash` (cloud Gemini Interactions API), `gemini-omni-1.2-flash` (cloud Gemini Interactions API), `gemini-omni-flash-preview` (cloud Gemini Interactions API), `seedance-2.0` (cloud fal.ai).
- `--video-resolution <res>` Video output resolution (default: `720p`). Options: `360p`, `720p`, `1080p`, `1440p`, `4k`.
- `--mannequin-edit` Use mannequin edit pipeline mode instead of full generation.
- `--render-engine <engine>` Blender render engine (default: `EEVEE`). Options: `EEVEE`, `CYCLES`.
- `--phases <list>` Comma-separated list of phases to run: `parse`, `direct`, `editor`, `block`, `render`, `style`, `motion` (runs `direct,editor,block,render,style,motion` by default).
- `--skip-ambient` Skip generating ambient audio tracks for shots. Voice/TTS dialogue is still generated; only the MMAudio environmental ambiance pass is skipped.
- `--movie-id <id>` ID of an existing movie production directory to regenerate.
- `--no-optimize-prompts` Disable Gemini 3.7 prompt optimization for target generative models (enabled by default).

#### Manual Generation Workflow (Google Ultra Subscription)

To save cloud costs on Image (Nano Banana) and Video (Veo) API calls, you can use your **Google Ultra subscription** in the Google Gemini web app (gemini.google.com) to generate keyframe images and videos manually, then import them back into the Shots production pipeline.

##### 1. Export Manual Prompt Kits

Generate a prompt kit containing copy-pasteable image and video prompts, 3D reference passes (`beauty.png`, `depth.png`), character DNA sheets, and detailed instructions (`README.md`):

```bash
npx tsx src/cli.ts export-prompts --movie-id <movie_id> [--scene <number>] [--shot <number>] [--video-type <movie|micro-drama>]
```

**Options:**

- `--movie-id <id>` (Required) ID of the movie production directory.
- `-o, --output <dir>` The output root directory (default: `./output`).
- `--scene <number>` Scene number to export (optional; exports all scenes by default).
- `--shot <number>` Shot number to export within the scene (optional; exports all shots by default).
- `--video-type <type>` Video content type: `movie` (default, 16:9), `micro-drama` (9:16 vertical format).
- `--no-optimize-prompts` Disable Gemini 3.7 prompt optimization for exported manual prompt kits (enabled by default).

This exports a complete manual generation kit to `output/<movie_id>/manual/<scene_id>/<shot_id>/`:

- `image_prompt_step_1_*.txt`: Sequential mannequin replacement prompt(s) matching 3D Mannequin Edit mode.
- `image_prompt_step_final_realism.txt`: Photorealism & material upgrade pass prompt.
- `image_prompt_direct.txt`: Direct single-turn text-to-image prompt.
- `video_prompt.txt`: Structured motion prompt for Veo video generation (configured for 16x9 or 9x16 based on video type).
- `character_<id>_dna_sheet.png`: Character reference sheet images.
- `README.md`: Customized step-by-step guide with exact image attachment orders.

##### 2. Generate Assets in Gemini Web App

Follow the shot's `README.md` instructions in the Google Gemini web app:

- **Image Generation**: Attach `beauty.png` and character reference sheets in the specified order, paste the step prompts sequentially, and run the final photorealism upgrade pass.
- **Video Generation**: Attach the generated styled frame, paste `video_prompt.txt`, and generate the video clip (16:9 for standard movies or 9:16 vertical format for micro-dramas).

##### 3. Import Assets & Resume Pipeline

Import the downloaded image and video files back into the movie project. Passing `--resume` automatically runs voice replacement/TTS (using character voice WAV references), ambient sound effects generation (MMAudio), and final shot assembly:

```bash
npx tsx src/cli.ts import-manual \
  --movie-id <movie_id> \
  --scene <scene_number> \
  --shot <shot_number> \
  --image /path/to/downloaded_image.jpeg \
  --video /path/to/downloaded_video.mp4 \
  --resume
```

**Options:**

- `--movie-id <id>` (Required) ID of the movie production directory.
- `--scene <number>` (Required) Target scene number.
- `--shot <number>` (Required) Target shot number.
- `-o, --output <dir>` Output root directory (default: `./output`).
- `--image <path>` Path to manually generated image file.
- `--video <path>` Path to manually generated video file.
- `--resume` Automatically run downstream audio generation (voice conversion/TTS & ambient foley) and final shot assembly (default: `false`).
- `--comfy-url <url>` ComfyUI URL for audio processing (default: `http://localhost:8188`).
- `--skip-ambient` Skip generating ambient audio tracks during resume.

##### Pipeline Execution Phases

The generation and regeneration processes are split into seven sequential phases:

1. **`parse`** (Script Parsing & Breakdown): Parses the input screenplay (`.nss.md`) and metadata into scenes, shots, beats, and dialogues, generating `movie_sequence.json`.
2. **`direct`** (Dramatic Direction): Applies cinematic framework rules, camera angles, and dramatic intent to guide shot composition (Spielberg 10-step process or micro-drama structure).
3. **`editor`** (Editorial Coverage Validation): Inspects shot lists against professional editorial coverage standards (complete scene masters, speaker & listener reaction coverage, overlapping action, cut points, and repair inserts), auto-injects missing coverage shots, re-indexes shot IDs, and saves a diagnostic `coverage_report.json`.
4. **`block`** (3D Staging & Relational Blocking): Matches screenplay scene descriptions to the 3D archetype templates and standing sets, determining initial character and camera placements (`binding.json`).
5. **`render`** (Blender Scene Rendering): Invokes Blender in the background to build the 3D scene and render beauty passes (`beauty.png`) and depth maps (`depth.png`) for all shots in the scene.
6. **`style`** (AI Image Styling / Mannequin Editing): Feeds Blender beauty renders, depth maps, and character DNA references to the AI image model (e.g., Gemini Nano Banana or OpenAI) to generate styled keyframes (`base_frame.png`).
7. **`motion`** (AI Video & Audio Generation): Feeds styled keyframes to the video model (local LTX/MiniMax-H3 or cloud Veo), generates TTS dialogue/audio and ambient foley, and compiles the final video output.

##### Blender Scene Rendering and Phase Overrides

When regenerating a specific shot (e.g., `--scene 1 --shot 10`), Blender still compiles and re-renders **all** shots in the scene. This is because:

1. The CLI keeps the scene's full `relational_blocking.shots` metadata array intact to preserve scene-wide spatial continuity.
2. The [ArchetypeMatcher](file:///home/leon/Downloads/shots/src/pipelines/blender3d/ArchetypeMatcher.ts) uses this context to output bindings for all shots in the scene, writing them to `binding.json`.
3. The Blender render script [render_scene.py](file:///home/leon/Downloads/shots/blender/render_scene.py) iterates over every shot in `binding.json` and renders beauty/depth frames for all of them from scratch without checking if they already exist.

**To skip the Blender rendering phase entirely and jump directly to shot styling/mannequin editing (reusing existing viewport renders from disk):**
Use the `--phases style,motion` options:

```bash
npx tsx src/cli.ts regenerate -i scripts/store_golden.nss.md --scene 1 --shot 5 --phases style,motion
```

**To skip both Blender rendering and shot styling (reusing existing/edited styled base frames on disk to only generate video/audio):**
If you have already generated and/or manually edited your keyframes (stored as `base_frame.png` in the shot vault folders), you can skip the pre-production/Blender steps and the AI image styling phase entirely by using the `--phases motion` option. The pipeline will automatically load the existing styled images from disk and use them to generate the video and audio:

```bash
npx tsx src/cli.ts generate -i scripts/store_golden.nss.md --resolution 1K --mannequin-edit --phases motion
```

#### Manual Previs Blocking (Blender Animation)

For productions that require precise, director-level control over character placement and camera staging, the pipeline supports an interactive **Manual Previs Blocking** mode. Instead of relying entirely on automated LLM-driven blocking, this mode generates a Blender `.blend` file with colored mannequins placed at initial script-derived positions, a per-shot timeline with keyframed transforms, and camera rigs — all designed for hands-on adjustment in Blender's 3D viewport before continuing downstream.

##### Why Manual Previs?

Automated blocking from `movie_sequence.json` provides a good starting point, but character placements and camera angles often require multiple iterations to achieve cinematic quality. Manual previs gives the director:

- **Direct spatial control**: Drag mannequins, adjust camera angles, and fine-tune sightlines in Blender's 3D viewport.
- **Shot-by-shot timeline**: Each shot occupies a 10-frame range in Blender's timeline. Scrubbing the timeline previews blocking across the entire scene, revealing continuity issues (e.g., a character teleporting between shots).
- **Pose and movement transitions**: Keyframe mannequin positions at the start and end of each shot's frame range to animate character movement within a shot. Blender interpolates the in-between frames.
- **Instant iteration**: Move a mannequin, save, re-export — no LLM roundtrips, no texture regeneration.

##### Workflow

The manual previs workflow is a three-step process:

**Step 1: Generate the Previs Scene**

Run the pipeline with `--blocking-mode manual-3d` and `--phases block` to produce the initial `previs_scene.blend` and `previs_manifest.json`:

```bash
npx tsx src/cli.ts generate \
  -i scripts/my_screenplay.nss.md \
  -m scripts/my_metadata.json \
  --blocking-mode manual-3d \
  --phases block \
  --unattended > log.txt 2>&1
```

This creates a scene directory at `output/<movie_id>/blocking_3d/<scene_id>/` containing:

- `previs_scene.blend` — The Blender file with standing set geometry, mannequin actors (color-coded per character), camera rigs, and a keyframed timeline.
- `previs_manifest.json` — Machine-readable manifest mapping shot IDs to frame ranges, camera names, and actor placements.
- `binding.json` — Standard pipeline binding (archetype slots, camera assignments).

**Step 2: Manually Adjust in Blender**

Open `previs_scene.blend` in Blender's GUI. The scene contains:

- **Colored Mannequins**: Each character is represented by a neutral human model tinted with a distinct color. The mannequin root empty carries custom properties visible in the Object Properties panel: `character_id`, `mannequin_color`, `default_posture`, and `is_neutral_actor`. Optional `schema_version: 1` JSON pose presets in `blender/pose_library/` (**174** narrative poses in `pose_catalog.json` — `55 verified / 119 needs_review / 0 rejected`, validated by `npm run doctor` Check 12) layer onto MPFB2 rigs per beat/shot in both `director_setup.py` and `previs_scene_builder.py` via `character_poses` / `ActorState.pose_id` (authored explicitly with NSS `== BLOCKING ==` `pose: <pose_id>`, populated deterministically by `src/pipeline/pose-selector.ts` Tier-1 cue + Tier-2 catalog matching, or edited in Video Village via `/api/poses`, `/api/patch-pose`, shot modal dropdowns, and card badges) before head-aim and hand-hold overrides.
- **Timeline Markers**: Each shot is marked at 10-frame intervals (`shot_01` at frame 1, `shot_02` at frame 11, etc.). Use `M` to jump between markers or scrub the timeline to preview the full scene flow.
- **Keyframed Transforms**: Mannequin root positions and camera transforms are keyframed at the start and end of each shot's frame range. To change a character's position for a specific shot, select the mannequin root, move to the shot's start frame, adjust the position, and insert a keyframe (`I` → Location/Rotation).
- **Camera Rigs**: Per-shot cameras are placed based on the shot schema (lens, angle, height, target). Select a camera and press `Numpad 0` to preview its framing.

After making adjustments, save the `.blend` file.

**Step 3: Export Reference Renders**

Run the previs exporter to render beauty, depth, and ID pass images from your adjusted scene:

```bash
blender --background \
  output/<movie_id>/blocking_3d/<scene_id>/previs_scene.blend \
  --python blender/previs_exporter.py -- \
  --manifest output/<movie_id>/blocking_3d/<scene_id>/previs_manifest.json \
  --binding output/<movie_id>/blocking_3d/<scene_id>/binding.json \
  --out-dir output/<movie_id>/blocking_3d/<scene_id>
```

This renders `beauty.png`, `depth.png`, `id_pass.png`, and `metadata.json` for the start and end frames of each shot — matching the exact output format of the automated render pipeline.

**Step 4: Continue the Pipeline**

Resume the pipeline from the `style` phase, pointing at the same movie ID:

```bash
npx tsx src/cli.ts generate \
  -i scripts/my_screenplay.nss.md \
  -m scripts/my_metadata.json \
  --mannequin-edit \
  --movie-id <movie_id> \
  --phases style \
  --unattended > log.txt 2>&1
```

##### Key Scripts

| Script                             | Purpose                                                                                                                                                                                            |
| ---------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `blender/previs_scene_builder.py`  | Builds the initial `previs_scene.blend` and `previs_manifest.json` from `binding.json`. Composites the standing set, spawns mannequins, creates timeline markers, and keyframes initial positions. |
| `blender/previs_exporter.py`       | Renders reference images (beauty, depth, ID pass) and metadata from a finalized previs `.blend` file. Supports `--target-shot` for single-shot re-export and `--force-render` to bypass caching.   |
| `blender/neutral_actor_spawner.py` | Spawns neutral human models with character-specific custom properties (`character_id`, `mannequin_color`, `default_posture`).                                                                      |

##### CLI Option

- `--blocking-mode <mode>` Blocking mode: `2d` (default), `3d` (automated Blender render), or `manual-3d` (interactive previs animation in Blender).

##### REST API (Video Village)

The previs workflow is also accessible via the Video Village server:

- `POST /api/previs/setup` — Triggers `previs_scene_builder.py` for a given scene. Body: `{ movie_id, scene_id }`.
- `POST /api/previs/export` — Triggers `previs_exporter.py` to render reference frames. Body: `{ movie_id, scene_id }`.

##### Using Custom Generated Sets

For best results, use a custom Blender set created with the [Set Generator](blender/sets/generator/README.md) as the previs environment. This provides realistic spatial context (textured walls, furniture, lighting) instead of the default catalog standing set.

The set generator supports high-fidelity cinematic set realism:

- **Cycles GPU (OptiX) Acceleration**: Ultra-fast (~4s on RTX 4090) physically accurate path-traced lighting with soft contact shadows and OptiX denoising.
- **PBR Texture Synthesis (Nano Banana)**: Synthesizes high-resolution vertical wood paneling, scuffed herringbone parquet flooring, and weathered architectural finishes.
- **Realistic Window Backdrops**: Straight eye-level rectilinear exterior views across the street with automatic 1:1 UV unwrap on backdrop planes.
- **Electronic Telemetry & Screen UV Remapping**: Functional graphic telemetry (FFT waterfalls, oscilloscopes, illuminated analog VU meters) with motivated screen light emission.
- **Snaking Umbilical Floor Cables**: Parametric multi-strand industrial umbilical runs with cable straps.

To do this, ensure the `set_id` field in your screenplay's `== SETS ==` block matches the ID of the generated set:

```markdown
== SETS ==
#APARTMENT_LOFT
slug: INT. APARTMENT LOFT - EVENING
set_id: apartment_loft_generated
```

The pipeline will then load `blender/sets/apartment_loft_generated.blend` as the previs environment when running `--blocking-mode manual-3d`.

#### Scene-Per-Shot Builder (`shot_scene_builder.py`)

The Scene-Per-Shot builder is the recommended approach for 3D blocking when using custom generated sets. It builds a single **master base scene** (`base_scene.blend`) containing the full standing set, character mannequins, and cameras, then derives isolated per-shot `.blend` files that link back to the base scene via Blender's native Library Linking. This architecture enables **live sync**: manual edits to `base_scene.blend` (e.g., moving furniture, adjusting lighting, adding props) are automatically reflected in all shot files without re-running the pipeline.

##### Usage

```bash
blender --background --python blender/shot_scene_builder.py -- \
    --binding output/<movie_id>/blocking_3d/<scene_id>/binding.json \
    --out-dir output/<movie_id>/blocking_3d/<scene_id> \
    --props-library blender/props_library.blend \
    --standing-set <set_id> \
    --standing-set-catalog blender/standing_sets_catalog.json \
    [options]
```

##### Options

| Flag                            | Default                       | Description                                                                        |
| ------------------------------- | ----------------------------- | ---------------------------------------------------------------------------------- |
| `--binding <path>`              | _(required)_                  | Path to the `binding.json` file containing archetype slots and camera assignments. |
| `--out-dir <path>`              | _(required)_                  | Output directory for the base scene and shot files.                                |
| `--templates-dir <path>`        | `templates`                   | Root directory containing archetype template directories.                          |
| `--props-library <path>`        | `blender/props_library.blend` | Path to the compiled props library `.blend` file.                                  |
| `--standing-set <id>`           | `None`                        | Standing set ID to composite (e.g., `apartment_loft_generated_improved`).          |
| `--standing-set-catalog <path>` | `None`                        | Path to `standing_sets_catalog.json` for set metadata resolution.                  |
| `--render-engine <engine>`      | `EEVEE`                       | Blender render engine: `EEVEE` or `CYCLES`.                                        |
| `--video-type <type>`           | `movie`                       | Video content type: `movie` (16:9) or `micro-drama` (9:16).                        |
| `--shot <id>`                   | `None`                        | Render only a specific shot (e.g., `shot_005`).                                    |
| `--force-render`                | `false`                       | Force re-render even if cached renders exist with matching content hashes.         |
| `--base-only`                   | `false`                       | Build only `base_scene.blend` without deriving shot files or rendering.            |
| `--skip-render`                 | `false`                       | Derive shot files but skip the rendering phase.                                    |

##### Architecture

The builder operates in three sequential phases:

1. **Build Base Scene** → `base_scene.blend`: Composites the standing set, spawns colored character mannequins at their initial positions, creates all cameras, and saves the master file. If `base_scene.blend` already exists, it is preserved (protecting manual edits) unless `--force-build` is passed.
2. **Derive Shot Files** → `shot_files/shot_001.blend` through `shot_NNN.blend`: For each shot, creates an isolated `.blend` that links `Master_Set` and `Master_Cameras` collections from `base_scene.blend` (live sync, no overrides) and creates Library Overrides on character collections (`Char_*`) for per-shot positioning.
3. **Render Shot Files** → `shots/shot_001/beauty.png`, `depth.png`, `id_pass.png`, `metadata.json`: Renders each shot file with the active camera, producing beauty, depth, and ID passes.

> [!IMPORTANT]
> **Live Sync Architecture:** Shot files link `Master_Set` from `base_scene.blend` as a non-overridden Linked Collection. This means any changes you make to set geometry (walls, furniture, props, lighting) in `base_scene.blend` are automatically visible when you open any shot file — no re-derivation needed. Character collections (`Char_*`) are overridden to allow per-shot positioning.

> [!WARNING]
> **Collection Membership Gotcha:** When adding new objects to `base_scene.blend` in Blender's GUI (e.g., duplicating a prop with Shift+D, or adding a new mesh), Blender places them into the **active Scene Collection (root)** by default — **not** into `Master_Set`. Objects in the root Scene Collection are invisible to shot files because they only link the `Master_Set` collection. Always ensure the `Master_Set` collection is selected/active in the Outliner before adding objects, or drag them into `Master_Set` afterward.

##### Visual Style Control

The visual look of a generated movie is controlled at three layers, each injected into AI image and video prompts:

1. **Global Style (`--palette` / `global_style`):** A movie-wide art-direction string applied to every frame. Set via the `--palette` CLI flag or the `global_style` field in the metadata JSON. Examples:
   - `"Cinematic"` (default)
   - `"Neo-Noir, 1950s Crime Drama, Photorealistic"`
   - `"#353C58, #B8BECA, Muted earth tones, desaturated"`
   - `"Studio Ghibli watercolor, soft pastels"`

2. **Scene Bible Lighting (per-scene):** Each scene's `scene_bible.lighting` object defines a per-location lighting recipe — auto-generated by the LLM from the screenplay. Fields include `key_direction`, `key_kelvin`, `fill_kelvin`, `contrast_ratio`, `palette`, and `film_emulation` (e.g., Kodak Vision3 500T).

3. **Character DNA & Identity Lock (per-character):** Visual consistency per character is maintained by reference sheets loaded from `references/characters/<id>/` and injected as labeled images. In 3D mode, the [Stylist](file:///home/leon/Downloads/shots/src/pipelines/blender3d/stylist.ts) chains each shot's styled output as a `prior_styled_anchor` for the next shot, locking in appearance across the scene.

#### Director Pipeline (Human-in-the-Loop)

The **Director Pipeline** is a streamlined, human-in-the-loop alternative to the fully automated `generate` command. Instead of relying on automated 3D blocking and archetype matching, the director can either use `director setup` to populate a Blender scene automatically or customize a Blender scene manually — placing cameras, positioning colored mannequins, and binding timeline markers — then runs the pipeline in discrete phases. This gives the director full creative control over spatial staging while leveraging the proven `MannequinEditor` for AI styling and motion.

##### Workflow Overview

The director pipeline runs as discrete, modular CLI commands:

```
Phase 1: Screenplay → Shot List (AI)               [npx tsx src/cli.ts director shotlist]
    ↓
Phase 2: Blender Scene Setup (Automated/Human)     [npx tsx src/cli.ts director setup]
    ↓
Phase 3: Blender Render & ID Pass (Automated)      [npx tsx src/cli.ts director render]
    ↓
Phase 4: Storyboard Preview (Automated)            [npx tsx src/cli.ts director storyboard]
    ↓
Phase 5: AI Keyframe Styling via MannequinEditor   [npx tsx src/cli.ts director style]
    ↓
Phase 6: AI Video Motion + Assembly (AI)           [npx tsx src/cli.ts director motion]
    ↓
Phase 7: Automated Rough-Cut Editor (V1/V2 Edit)   [npx tsx src/cli.ts director edit]
```

##### Phase 1: Generate Shot List

Parses the NSS screenplay into a minimal `director_sequence.json` containing shots, beats, dialogue, characters (including `sex` and `age` fields), and dramatic intent. This phase runs seven internal steps:

1. **Structural NSS Parse** — Deterministic extraction of beats, blocking, zones, props, and the axis of action into a `ContinuityStateMachine`.
2. **LLM Baseline Generation** — Gemini generates the initial shot list from the screenplay, mapping dialogue to shots with shot types, camera movements, and visual descriptions.
3. **Dramatic Director Pass** — Applies Spielberg-style 10-step dramatic analysis, injecting OTS pairs, reaction shots, re-establishing wides, and transitions.
4. **Coverage Validator Pass** — Validates editorial coverage completeness:
   - Guarantees every scene **opens** on an establishing wide (WS/MWS anchored on `room.center`). A wide that only appears later in the scene does not count; if the first shot is not a wide (e.g. a prop insert), an establishing shot is injected before it.
   - Injects OTS pairs for both dialogue axes.
   - Injects action-line coverage shots for blocking gestures and prop interactions.
   - Runs dialogue completeness check (Area 18): every NSS dialogue line must appear in at least one shot.
   - Runs semantic dedup (Area 17): removes duplicate template reactions and overlapping injected shots.
5. **Eyeline Resolver Pass** — Derives `look_direction` (`frame_left`/`frame_right`/`away_from_camera`) deterministically from the axis of action (`actor_a`, `actor_b`, `a_side`) and OTS framing logic (discriminating foreground anchor vs framed background subject).
6. **Shot Validator Pass** — Validates enums, field constraints, eyeline mirror consistency, subject–visual_details alignment, and blocking contradictions.
7. **Lossless Schema Compilation & Posture Extraction** — Compiles the validated shot list into the lossless `DirectorSequence` schema while retaining all spatial blocking anchors, standing set descriptions, relational blocking, promises, apertures, and dramatic intent. Automatically extracts machine-readable `character_postures` (e.g. `{"DR_VALENTINE": "seated", "LIEUTENANT": "standing"}`) for every shot based on the screenplay's blocking declarations and zone definitions.
8. **Prompt Optimizer Persistent Disk Cache** — The `PromptOptimizer` hashes target model, context, and generic prompts into SHA-256 keys, caching optimized model prompts on disk (`output/.cache/prompts/<hash>.json`) to prevent redundant LLM billing and latency across pipeline runs.

**Coverage requirements:** if the screenplay declares an `== COVERAGE ==` block (subject, `min_shots`, `shot_sizes`, `heights`, `orientations`), the requirements are injected as hard constraints into the baseline and Dramatic Director prompts, and after finalization a deterministic check (`src/pipeline/coverage-requirements.ts`) logs a warning for each unmet requirement. Subject orientation is read from `relational_blocking.shots[].angle`; the Dramatic Director encodes it together with the height in `camera.angle` (e.g. `"low profile_left"`).

```bash
npx tsx src/cli.ts director shotlist \
  -i scripts/writer/output/one_room_mystery_20260727_084812/she_would_have_answered.nss.md \
  --movie-id <movie_id> > log.txt 2>&1
```

**Options:**
| Flag | Default | Description |
| ----------------------------- | ----------------------- | -------------------------------- |
| `-i, --input <script.nss.md>` | _(required)_ | Path to the NSS screenplay file. |
| `-o, --output <dir>` | `./output` | Output root directory. |
| `--movie-id <id>` | _(auto-generated UUID)_ | Movie production ID. |
| `--blend <path>` | _(optional)_ | Optional Blender `.blend` set or JSON inventory path for set-aware ActionZone & prop validation before leaving `shotlist`. |
| `--model <name>` | `gemini-helium` | Gemini workhorse model for reasoning and prompt optimization. |
| `--thinking-model <name>` | `gemini-4-neon` | Gemini thinking/planning model for baseline shotlist, dramatic direction, and coverage validation. |
| `--palette <string>` | `Cinematic` | Global visual style string. |
| `--cinematography-lock <string>` | _(auto-generated)_ | Explicit verbatim cinematography, texture, and color-grade lock string appended across styling and motion prompts. By default, `director shotlist` populates `metadata.cinematography_lock` automatically (LLM-authored with deterministic preset/time-of-day fallback, overrideable via NSS title-page `Cinematography Lock:`) and shares/reuses it across series episodes via `<series_vault>/cinematography_lock.json`. |

**Output:** `output/<movie_id>/director/director_sequence.json`
**Output:**

- `output/<movie_id>/director/director_sequence.json` (Lossless director sequence schema)
- `output/<movie_id>/director/continuity_state.json` (Authoritative per-beat world state graph)

##### Phase 2: Blender Scene Setup (Automated or Manual)

Automates or assists in setting up the Blender `.blend` file with character mannequins, rigged cameras, and timeline markers matching the generated shot list:

```bash
npx tsx src/cli.ts director setup \
  --blend blender/sets/apartment_loft_generated_improved.blend \
  --movie-id <movie_id> \
  [--render] \
  --save-as output/<movie_id>/apartment_loft_staged.blend > log.txt 2>&1
```

`--save-as` is optional. Without it, the staged scene is written to `output/<movie_id>/director/<set_id>_staged.blend`, which is where `director render` looks for it. The source set in `blender/sets/` is never overwritten.

**What `director setup` does:**

1. **Semantic Posture & Zone Placement:** Scans the set for named action zones (`armchair_zone`, `sofa_zone`, `door_zone`, `kitchen_counter_zone`), automatically matching characters to appropriate zones and postures (e.g. seated in armchairs/couches vs standing) with facing orientations derived from conversational eyelines and perimeter "cheat-out" angles.
2. **Dual-Mannequin Visibility Swapping:** For characters with posture transitions (e.g., transitioning from sitting in an armchair to standing up during confrontational beats), spawns both seated (`Char_<NAME>`) and standing (`Char_<NAME>_standing`) mannequin variants sharing the same ID pass color. The script automatically keyframes `hide_render` / `hide_viewport` so the seated model is visible during sitting beats and seamlessly swaps to the standing model when the character rises.
3. **Robust Prop Discovery & Whole-Object vs Macro Insert Framing:** Finds set props (luggage, coat, decanter, wine bottle, glasses) across naming aliases and computes their true 3D bounding boxes so `INSERT` shots frame the whole object (`50mm` lens) while `ECU` detail shots frame tight macro details (`85mm` lens).
4. **Master Wide Framing:** Positions `CAM_Master_Wide` to look inward toward the room centroid from an elevated vantage point to establish all characters and set elements.
5. **Rigged Cameras & Eyeline Autofocus:** Imports rigged cameras (`Camera + FP + FT`, `36mm` full-frame sensor width) from `@blender/cameras/RiggedCamera.blend` for each shot, aligning `FT` to character eyelines or prop heights for automatic camera tracking and depth-of-field focus.
6. **Beat-Aware Dynamic Keyframing & Mid-Stride Walking Poses:** Tracks character movement across screenplay beats (keyframing `start_zone -> zone` walking transitions on beat-opening shots), applies an authentic mid-stride leg/arm walk pose (`apply_actor_walk_stride_pose` on Mixamo/MakeHuman pose bones) at midpoint keyframes (`beauty_mid.png`), and keyframes camera transforms, focal targets, and actor positions across timeline marker frames (`LINEAR` FCurve interpolation).
   6a. **Set-Agnostic Blocking & Camera Safety:**
   - **Shared seated zones:** when a seated zone (e.g. a two-person table) is used by several characters, each character owns one of the surrounding chairs for the whole movie; standing up and sitting down happen at that chair, and the chair slides back with its sitter.
   - **Walk routing:** every walk is routed around the set's furniture with an A\* planner over the obstacle footprints (no set-specific waypoints), so characters walk around tables instead of through them or teleporting.
   - **Standing characters in one zone** are spread apart consistently, including at the end of a walk.
   - **Camera path safety:** when a character walks during a shot, a camera path that would pass within 0.75 m of them, or travel further than its movement tag allows (e.g. a `dolly_in` crossing the room), is replaced by a fixed camera that pans to follow. Declared `pan_left`/`pan_right` tags are corrected to the direction the camera actually turns and written back to `director_sequence.json`.
7. **Single-Invocation Batch Render (`--render`):** Passing `--render` chains full Cycles/EEVEE marker rendering (`beauty`, `depth`, `id_pass`, `location_ref.png`, and `render_manifest.json`) inside the same Blender process immediately after staging, avoiding reloading the `.blend` file and rebuilding BVH structures a second time.
8. **Timeline Markers & Shot Animation:**
   - **Time 0:** `CAM_Master_Wide` (character meshes hidden for clean location background reference).
   - **Time 1 & 10:** Start and end frames for Shot 1 (`shot_001`).
   - **Time 11 & 20:** Start and end frames for Shot 2 (`shot_002`), and so on.
9. **Automated Per-Shot QA & EEVEE Preview Renders:**
   - Validates every shot against `director_sequence.json` and `continuity_state.json` (posture & chair-seat grounding, zone coordinates, walk transitions, 16:9 NDC frustum visibility for all target characters/props, front-hemisphere facing dot product, and 3D raycast line-of-sight obstruction checks).
   - Auto-remediates any framing, frustum, or foreground obstruction outliers before saving the `.blend` file.
   - Renders per-shot EEVEE preview frames (start and moving end frames, default `640x360`) to `output/<movie_id>/director/setup_previews/` and analyzes rendered pixel luminance and mannequin color visibility.
   - Saves the staged scene file, `setup_manifest.json`, and `output/<movie_id>/director/setup_qa_report.json` (`--skip-preview-renders` to skip rendering previews; `--preview-resolution <WxH>` to customize preview dimensions).

**Manual Adjustment (Director Choice):**
Directors can inspect the rendered previews in `output/<movie_id>/director/setup_previews/` or open the staged `.blend` file in Blender GUI to fine-tune character poses, adjust camera angles, or shift Focal Target (`FT`) empties. Because cameras use `TRACK_TO` targeting `FT` and autofocus targets `FP`, moving `FT` automatically adjusts both framing and depth of field.

##### Phase 3: Render from Blender & ID Pass

Invokes Blender in background mode to render beauty passes, depth passes, and unlit flat emission **ID passes** (`id_pass.png`, `id_pass_end.png`) for each timeline marker. Also runs camera frustum culling (`_build_characters_in_frame`) to detect visible characters per shot and resolves character postures (`metadata.json`).

**Posture Resolution Priority:**

1. **Blender Custom Property:** If an object in Blender (`Char_<NAME>`) has a custom property `posture` explicitly set (e.g. `posture: "seated"`), it overrides all other values.
2. **Script-Derived Posture:** If no custom property exists on the Blender object, posture is derived from `character_postures` in `director_sequence.json` (from the screenplay's beat blocking).
3. **Fallback:** Defaults to `"standing"` if neither is specified.

```bash
npx tsx src/cli.ts director render \
  --blend output/<movie_id>/apartment_loft_staged.blend \
  --movie-id <movie_id> \
  --force-render \
  [--shot <shot_id> | --shots <id1,id2,...>] > log.txt 2>&1
```

**Options:**
| Flag | Default | Description |
| -------------------------- | ------------- | ----------------------------------------------------------- |
| `--blend <path>` | _(auto-detected)_ | Path to the Blender `.blend` file with markers and cameras (auto-detected from `output/<movie_id>/` if omitted). |
| `--movie-id <id>` | _(required)_ | Movie production ID. |
| `--render-engine <engine>` | `CYCLES` | Blender render engine: `CYCLES` (default with OptiX GPU acceleration) or `EEVEE`. |
| `--resolution <WxH>` | `1920x1080` | Render resolution. |
| `--shot <id>` / `--shots <ids>` | _(all shots)_ | Render only specific shot ID(s), single or comma-separated (e.g., `shot_001` or `shot_003,shot_008`). |
| `--force-render` | `false` | Force re-render bypassing cached renders. |
| `--previz-video` | `false` | Export 720p/24fps EEVEE `previz.mp4` (`<=10s`, no audio) for animated shots (used by Gemini Omni `photo + video → video` editing). |

**Output:**

```
output/<movie_id>/director/
├── render_manifest.json          # Shot-to-file mapping & metadata
├── location_ref.png              # CAM_Master location reference (frame 0)
└── shots/
    ├── shot_001/
    │   ├── beauty.png            # Start frame beauty pass
    │   ├── beauty_end.png        # End frame beauty pass
    │   ├── depth.png             # Start frame depth pass
    │   ├── depth_end.png         # End frame depth pass
    │   ├── depth.png             # Start frame 16-bit BW camera depth pass (for ControlNet/VACE)
    │   ├── depth_end.png         # End frame 16-bit BW camera depth pass (for ControlNet/VACE)
    │   ├── id_pass.png           # Flat emission mannequin ID pass (start frame)
    │   ├── id_pass_end.png       # Flat emission mannequin ID pass (end frame)
    │   └── metadata.json         # Camera parameters, resolution, characters_in_frame
    └── ...
```

##### Phase 4: Generate Storyboard & Optional Sequence Pruning

Assembles a quick video storyboard preview from raw Blender beauty renders and generated TTS dialogue audio tracks. Useful for verifying pacing, blocking transitions, and dialogue timing prior to AI generation.

You can also run `director prune` (or pass `--priority must` to `storyboard`, `style`, or `motion`) to remove duplicate non-dialogue prop inserts and lower-priority `"should"`/`"could"` coverage before running expensive styling and video generation passes, while preserving all dialogue shots and existing `shot_id` numbering:

```bash
# Optional: Prune duplicate prop inserts and non-essential coverage in-place (backs up director_sequence.unpruned.json)
npx tsx src/cli.ts director prune \
  --movie-id <movie_id> \
  --priority must

npx tsx src/cli.ts director storyboard \
  --movie-id <movie_id> > log.txt 2>&1

# Gemini 3.8 TTS reusing an existing table-read JSON (clips, voice cast, and inline vocal/pause tags)
npx tsx src/cli.ts director storyboard \
  --movie-id <movie_id> \
  --tts-engine gemini \
  --table-read projects/<proj>/exports/table_read_gemini/ep01_table_read.json \
  --max-cost-usd 1.00 > log.txt 2>&1

# Standalone expressive Gemini 3.8 TTS (native inline tags + Extended Voice Library)
npx tsx src/cli.ts director storyboard \
  --movie-id <movie_id> \
  --tts-engine gemini \
  --tag-mode llm \
  --max-cost-usd 0.50 > log.txt 2>&1
```

**Options (`director storyboard`):**
| Flag | Default | Description |
| ------------------- | ----------------------- | ------------------------------- |
| `--movie-id <id>` | _(required)_ | Movie production ID. |
| `--comfy-url <url>` | `http://localhost:8188` | ComfyUI URL for local Kokoro TTS generation. |
| `--tts-engine <engine>` | `kokoro` (or `gemini` when `--table-read` is Gemini) | TTS engine (`kokoro` or `gemini`). |
| `--tts-model <model>` | `gemini-3.8-flash-tts` | Gemini TTS model (`gemini-3.8-flash-tts` or `gemini-3.8-flash-lite-tts`). |
| `--table-read <path>` | _(none)_ | Path to a `*_table_read.json` file or directory to reuse audio clips, Gemini voice casting, and delivery tags. |
| `--tag-mode <mode>` | `auto` | Gemini TTS inline tagging mode: `auto` (reuse existing tags/$0, LLM-tag untagged shots), `llm` (force fresh native Gemini 3.8 tags), `heuristic` ($0 deterministic), or `none`. |
| `--max-cost-usd <amount>` | _(none)_ | Optional USD spend cap across tagging and Gemini TTS synthesis. |
| `--tts-concurrency <n>` | `4` | Max concurrent Gemini TTS requests (`1`–`8`). |
| `--gemini-voices-catalog <path>` | `references/gemini_tts_voices.json` | Cached Gemini Extended Voice Library catalog JSON. |
| `--refresh-gemini-voices` | `false` | Refresh the Extended Voice Library cache via `GET /v1beta/voices` before casting. |
| `--force-tts` | `false` | Force regenerating or re-importing `speech.mp3` even if cached. |
| `--series-vault <dir>` | _(auto from `== SERIES ==`)_ | Shared series vault directory (locks Gemini voice IDs in `voices/gemini_voice_cast.json`, separate from Chatterbox `voice_cast.json`). |
| `--no-series-vault` | `false` | Disable auto-resolved series vault and isolate assets to `output/<movie_id>/vault`. |
| `--priority <level>` | _(all)_ | Filter non-dialogue coverage by editorial priority (`must`, `should`, `all`). |
| `--json` | `false` | Emit structured JSON output including TTS reuse, cache, synthesis, and cost metrics. |

**Output:** `output/<movie_id>/director/storyboard.mp4`

##### Phase 5: AI Keyframe Styling via MannequinEditor

Uses `MannequinEditor` (the same sequential mannequin replacement pipeline as `generate`) to edit Blender renders in-place into photorealistic keyframes:

1. **Auto-Generates Pre-Production Assets**:
   - Generates simplified 3-panel character DNA turnaround reference sheets (full-body front, full-body back, head close-up on neutral grey background) incorporating character `sex` and `age` (e.g., _"a male character in their 50s with..."_).
   - Generates prop reference images for all scene props.
   - Caches pre-production assets in `output/<movie_id>/vault/` for reuse across runs.
2. **Master Location Reference Refinement (`location_ref_realistic.png`)**:
   - Automatically takes the `location_ref.png` rendered from Frame 0 using `CAM_Master_Wide` (with characters hidden).
   - Applies the Photorealism & Material Upgrade pass to produce `location_ref_realistic.png`, capturing the canonical set geography, materials, wall/floor finishes, props, and lighting atmosphere.
3. **Per-Shot Sequential Mannequin Replacement & Refinement**:
   - **Step 1..N**: Replaces each visible colored figure step-by-step (`GREEN` -> `DR_VALENTINE`, `RED` -> `LIEUTENANT`) using ID pass pixel detection and character reference sheets.
   - **Automated Visual QA & Hard Invariants**: Every intermediate replacement step undergoes fast deterministic pixel checks (to ensure no residual green/red mannequin mesh remains) and multimodal vision QA (Gemini Flash or local Gemma 4) to enforce hard invariants (character count, no duplicates, wardrobe adherence, and shot-to-shot `lightingConsistent` white-balance/exposure parity). If defects are detected, an automated **Targeted Repair Escalation Ladder** injects specific corrective instructions on retry.
   - **Step N+1**: **Photorealism & Material Upgrade Pass** — resurfaces geometry and textures into authentic DSLR photography with labeled lighting and location anchors.
   - **Step N+2 (Final Step)**: **Location Continuity & World Alignment Pass** — applies `location_ref_realistic.png` alongside per-character lighting anchors as canonical references to enforce unified lighting, color temperature, and prop appearance across all shots while preserving the shot's specific camera angle and character poses, followed by deterministic 3D-guided CIE `L*a*b*` photometric harmonization.

```bash
npx tsx src/cli.ts director style \
  --movie-id <movie_id> \
  --image-model nano-banana-3 \
  --resolution 2K \
  --upscale 2 \
  [--qa] \
  [--qa-provider gemini|ollama|comfyui] \
  [--force-render] \
  [--shot <shot_id> | --shots <id1,id2,...>] > log.txt 2>&1
```

**Options:**
| Flag | Default | Description |
| ----------------------- | ------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `--movie-id <id>` | _(required)_ | Movie production ID. |
| `--image-model <model>` | `nano-banana-3` | Image model: `nano-banana-3` (or `gemini-nano-banana-3`), `nano-banana-2.1` (or `gemini-nano-banana-2.1`), `nano-banana-2`, `nano-banana-pro` (or `gemini-3-pro-image`), `nano-banana-2-lite` (or `gemini-3.1-flash-lite-image`), `flux-2-dev` (local ComfyUI), `qwen-image-2.1` (local ComfyUI), `openai-gpt-image-2`. |
| `--resolution <res>` | `2K` (`1K` for `nano-banana-2-lite`) | Base generation image resolution: `512`, `1K`, `2K`, `4K` (use `--resolution 1K` for cheap drafts; `512` is supported by `nano-banana-2`, `flux-2-dev`, and `qwen-image-2.1`; `qwen-image-2.1` supports up to `2K`; `nano-banana-2-lite` supports `1K` only). |
| `--upscale <scale>` | _(disabled / 1x)_ | Upscale factor for generated images using local ComfyUI RTX Video Super Resolution (e.g., `2` for 2x upscaling). Saves AI model tokens while leveraging the local RTX GPU. |
| `--comfy-url <url>` | `http://localhost:8188` | ComfyUI URL for upscaling and local models (defaults to `COMFYUI_URL` / `COMFY_URL` environment variable or `http://localhost:8188`). |
| `--no-comfy-free-cache` | `false` (per-pass `/free` cache clear enabled) | Disable per-pass ComfyUI `/free` cache clearing so ComfyUI manages its own memory natively (retries still unload VRAM on failure). |
| `--shot <id>` / `--shots <ids>` | _(all shots)_ | Style only specific shot ID(s), single or comma-separated (e.g. `shot_001` or `shot_003,shot_008,shot_009`). |
| `--priority <level>` | _(all)_ | Filter non-dialogue coverage by editorial priority (`must`, `should`, `all`). |
| `--force-render` | `false` | Force re-styling bypassing cached styled frames. |
| `--interactive` | `false` | Interactive styling mode: pauses after each turn image is saved to allow visual verification, retry, or acceptance before proceeding. |
| `--qa` / `--no-qa` | `true` (enabled) | Enable or disable automated Visual QA gate and hard-invariant validation. |
| `--no-decision-qa` | `false` (Decision gate enabled) | Disable the Tier-0 `gemini-decision-2` pre-gate in Visual QA and escalate directly to `--qa-model`. |
| `--qa-provider <name>` | `gemini` | Visual QA provider: `gemini` (cloud), `ollama` (local `qwen4:35b-a3b-q4_K_M`), or `comfyui` (local Qwen 3.5 via `comfy/image_to_text_qwen3_5.json` using a composite labeled grid). |
| `--qa-model <model>` | _(auto)_ | Explicit model or `provider:model` spec for Visual QA (`gemini-helium`, `qwen4:35b-a3b-q4_K_M`, or `comfyui:qwen3.5`). |
| `--style-passes <passes>` | `auto` | Style pass mode (`auto`, `1`, `2`, `3`): `auto` uses 1 pass when re-anchoring static cutbacks to pose-matched camera plates and 2 passes with character+location lighting anchors otherwise. |
| `--batch` / `--no-batch` | `false` (`true` when `DIRECTOR_STYLE_BATCH=1` for multi-shot runs) | Use the Gemini Batch API for 50% lower Nano Banana image costs across pre-production sheets, multi-set location refs, and shot styling waves (incompatible with `--interactive`). |
| `--batch-min-size <number>` | `2` | Minimum queued requests required to submit a Batch API job; smaller flushes fall back to real-time so lone stragglers don't add a full batch wait (set `1` to force batching single-request tails). |
| `--fast-model <name>` | `gemini-helium` | Fast/low-cost model for per-shot prompt optimization (`GEMINI_FAST_MODEL` or local `OLLAMA_LLM_MODEL`). |
| `--optimizer-provider <provider>` | `gemini` | Prompt optimizer backend: `gemini` or `ollama` (local `qwen4:35b-a3b-q4_K_M`). |
| `--no-optimize-prompts` | `false` (optimization enabled) | Disable prompt optimization for image generation models. |

> **Gemini Batch Mode (`--batch`) Notes:**
>
> - **Wave Scheduling:** Missing pre-production character/prop sheets run in one batch; multi-set location references batch together; Wave 0 anchor shots (`style_master`, per-character lighting anchors, shared camera plates) run real-time when `< 4` shots (for a fast start) or batched when `>= 4`; remaining Wave 1 start frames and Wave 2/3 mid/end frames run concurrently in coalesced batch waves (reference images are deduplicated once via the Gemini Files API).
> - **Turnaround & Crash Recovery:** Batch jobs have up to a 24-hour SLO (though smaller batches typically complete much faster). Job manifests and JSONL files are saved under `output/<movie_id>/director/batch_jobs/`, so re-running the exact command resumes polling existing jobs without double-billing.
> - **Continuity Tradeoff:** Because Wave 1 shots execute in parallel, they anchor to `location_ref_realistic`, Wave 0 `style_master`, per-character lighting anchors, camera plates, and character DNA sheets rather than shot-by-shot `priorStyledShotReference` chaining.

**Output:**

- `output/<movie_id>/director/location_ref_realistic.png` (Canonical master location reference)
- `output/<movie_id>/director/shots/<shot_id>/styled_base.png`, `styled_mid.png` (moving shots), and `styled_end.png` (moving shots).
- `output/<movie_id>/director/shots/<shot_id>/turns/qa_report.json` (Structured Visual QA report).

##### Phase 6: AI Video Motion + Assembly

Generates AI motion video clips from styled keyframes, produces TTS dialogue audio, and concatenates all shots into the final movie.

```bash
npx tsx src/cli.ts director motion \
  --movie-id <movie_id> \
  --video-model gemini-omni-1.2-flash \
  --silent-video-model ltx-2.5 \
  --video-resolution 360p \
  --video-upscale 2 \
  [--shot <shot_id> | --shots <id1,id2,...>] > log.txt 2>&1
```

**Options:**
| Flag | Default | Description |
| --------------------------------------- | ------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `--movie-id <id>` | _(required)_ | Movie production ID. |
| `--video-model <model>` | `ltx-2.3` | Video model: `ltx-2.3`, `ltx-2.5`, `minimax-h3`, `veo-3.1-lite`, `veo-3.1-fast`, `veo-3.1`, `gemini-omni-1.2-flash`, `gemini-omni-1.2-flash`, `gemini-omni-flash-preview`, `seedance-2.0`. |
| `--silent-video-model <model>` / `--cutaway-video-model` | _(same as `--video-model`)_ | Optional video model to use for static silent inserts and static reaction cutaways (e.g., `ltx-2.5` locally on ComfyUI while keeping speaking shots and moving-character transitions on `gemini-omni-1.2-flash` or `gemini-omni-1.2-flash`). |
| `--video-resolution <res>` | `720p` | Video output resolution: `360p`, `720p`, `1080p`, `1440p`, `4k` (depending on model support). |
| `--video-upscale <scale>` / `--upscale` | _(disabled / 1x)_ | Upscale factor for generated videos using local ComfyUI (`rtx`: `comfy/rtx_video_upscale.json`, e.g., `2` for 2x; `relayvsr`: `comfy/relayvsr_video_upscale_x4.json`, fixed `4x` — defaults to `4` automatically when `--video-upscaler relayvsr` is set). Saves AI model tokens while leveraging the local RTX GPU. |
| `--video-upscaler <engine>` | `rtx` | Video upscaler engine: `rtx` (RTX Video Super Resolution, arbitrary scale) or `relayvsr` (RelayVSR, exact `4x` picture scaling with fps & audio passthrough; handles `<= 15s` per pass and automatically splits longer clips into balanced frame-exact chunks or shot-boundary batches). |
| `--upscale-stage <stage>` | `shot` | When to apply `--video-upscale`: `shot` (per-shot after generation) or `final` (once on concatenated cut before `--lens-pass`). |
| `--lens-pass <preset>` | `none` | Unified finishing optical lens pass applied to `final_movie.mp4`: `none`, `35mm_subtle`, `35mm_gritty`, `anamorphic_warm` (scale + highlight halation + vignette + temporal grain). |
| `--previz-video` | `false` | Use exported EEVEE `previz.mp4` for Gemini Omni `photo + video → video` editing on animated shots (auto-falls back to keyframes if regionally restricted or empty). |
| `--comfy-url <url>` | `http://localhost:8188` | ComfyUI URL for generation and upscaling. |
| `--skip-ambient` | `false` | Skip ambient audio generation. |
| `--shot <id>` / `--shots <ids>` | _(all shots)_ | Generate motion only for specific shot ID(s), single or comma-separated (e.g. `shot_001` or `shot_003,shot_008`). |
| `--priority <level>` | _(all)_ | Filter non-dialogue coverage by editorial priority (`must`, `should`, `all`). |
| `--use-tts` | `false` | Force standalone TTS audio generation instead of preserving native video audio. |
| `--use-vc` | `false` | Run Chatterbox voice conversion on the video's native audio stream. |
| `--tag-mode <mode>` | `auto` | Gemini TTS inline vocal/pause tagging mode for **Gemini Omni** and **LTX 2.5** dialogue audio (`auto`, `llm`, `heuristic`, `none`). On Gemini Omni, all vocal and pause tags are kept verbatim; on LTX 2.5, vocal burst tags (`<sigh>`, `<gasp>`, `<chuckle>`, etc.) are kept while `<short pause>` / `<long pause>` are converted to `...` so the model does not speak the tag words aloud. Default `auto` reuses existing `gemini_text`/`gemini_style` from `storyboard`/`--table-read` at `$0` and LLM-tags only untagged eligible shots. Does not alter Chatterbox VC or fallback TTS voice replacement. |
| `--table-read <path>` | _(none)_ | Path to an existing `*_table_read.json` file or directory to import inline dialogue tags and delivery style metadata (without importing audio clips or altering voice replacement). |
| `--no-auto-trim` | `false` (auto-trim enabled) | Disable automatic `silencedetect` trimming of leading/trailing dead air on voice-converted dialogue video clips. |
| `--assemble-movie` | `false` | Force full-movie `final_movie.mp4` concatenation even when regenerating a single `--shot`. |
| `--no-optimize-prompts` | `false` (optimization enabled) | Disable Gemini 3.7 prompt optimization for video generation models. |
| `--no-level-dialogue` | `false` (enabled) | Disable per-clip active-RMS dialogue leveling toward `-18 dBFS`. |
| `--no-master-audio` | `false` (enabled) | Disable final two-pass static BS.1770-4 audio mastering. |
| `--target-lufs <db>` | `-16.5` | Integrated BS.1770-4 loudness target in LUFS for final delivery mastering. |
| `--ceiling-dbtp <db>` | `-1.6` | Maximum true-peak ceiling in dBTP (leaves AAC inter-sample overshoot headroom). |
| `--deflicker <mode>` | `auto` | Cut-aware per-shot FFmpeg temporal deflicker (`off\|auto\|on`; `auto` applies `deflicker=mode=pm:size=5` when shimmer >= `2.2`). |
| `--no-match-shots` | `false` (enabled) | Disable conservative per-scene post-video exposure/WB shot matching (`±0.12` brightness/gamma clamp, `[0.92, 1.08]` WB clamp). |
| `--match-shots-strength <n>` | `0.75` | Strength multiplier (`0..1`) for per-scene shot exposure/WB matching. |
| `--no-video-signal-qa` | `false` (enabled) | Disable the zero-LLM pre-VLM signal QA gate (black dropout, severe pop, freeze). |

> [!NOTE]
> **Token & Compute Optimization via Local Video Super Resolution (`rtx` or `relayvsr`):** Generate video at a lower resolution (e.g. 360p via `gemini-omni-1.2-flash`) to save tokens and generation latency, then super-resolve locally on your RTX GPU:
> - `--video-upscale 2` (default `--video-upscaler rtx`) uses RTX Video Super Resolution (`360p → 720p`).
> - `--video-upscaler relayvsr` uses RelayVSR (`comfy/relayvsr_video_upscale_x4.json`, exact `4x`: `360p → 1440p`) with native frame rate and audio passthrough. Omit `--video-upscale` or pass `--video-upscale 4` (other scale factors `> 1` fail fast). Clips longer than `15s` are automatically split into balanced frame-exact video-only chunks (remuxing the original untouched audio stream), and `--upscale-stage final` packs shots into `<= 14.5s` cut-boundary batches.

> [!NOTE]
> **Native Lip-Synced Audio Preservation & Auto-Trimming:** When a video model generates video with native audio (e.g. LTX 2.5 or Google Veo), the Director pipeline runs Chatterbox voice conversion (`speech.mp3`) and uses FFmpeg `silencedetect` to automatically trim leading/trailing dead air around the spoken line (`[speechStart - handle_pre, speechEnd + handle_post]`). Pass `--no-auto-trim` to keep the full untrimmed clip duration, or `--use-tts` for standalone TTS overlay.

**Output:**

```
output/<movie_id>/director/
├── final_movie.mp4               # Concatenated final movie
└── shots/<shot_id>/
    ├── motion.mp4                # Raw AI video clip
    ├── speech.mp3                # TTS dialogue audio
    └── final_shot.mp4            # Assembled shot (video + audio)
```

###### Diffusion Motion Control, Staging & VRAM Protocols

When generating video with local diffusion models (e.g. LTX 2.5 on RTX 4090):

- **Single-Frame Static Shots Must Be Tagged `static`:** When Blender produces a single static camera frame (`end_frame: null`), the shot's `camera_movement` in `director_sequence.json` must be set to `"static"`. Instructing camera moves (e.g. `slow_dolly_in`, `zoom-in`) on a single static frame without an animated end frame anchor forces diffusion models to synthesize artificial camera pushes, causing background warping, furniture distortion, dolly-zoom/vertigo artifacts, or character zone drifting.
- **Explicit Directional Motion Vectoring:** When camera motion is animated across start and end frames (`end_frame !== null`), prompts must explicitly specify the rotational direction and subject tracking (e.g. `"continuous pan to the right tracking the character across the room"`) rather than generic verbs (`"dolly_in"`), ensuring the model's motion prior aligns with 3D rotation keyframes.
- **In-Frame Character Isolation:** Video prompts and `[CAST_FIXED]` must strictly filter to visible characters detected in the 3D viewport metadata (`characters_in_frame`). Off-screen characters from the script or scene cast must never be mentioned or placed into background periphery. For insert shots with 0 humans, output `[CHARACTER INVENTORY: 0 HUMANS IN FRAME]`.
- **Posture & Seating Persistence:** Diffusion video models default to standing up seated characters. Prompt templates and the Gemini prompt optimizer enforce strict posture protection (`[POSTURE & STANCE PROTECTION]`) asserting seated characters must remain seated in their chair throughout the continuous shot without standing up.
- **Background & Architecture Fidelity:** For close-ups or shots framed against solid interior walls/partitions, prompt rules strictly forbid hallucinating exterior glass, windows, city skylines, or off-camera architectural features behind the subject.
- **1-to-1 Manifest Synchronization:** `director_sequence.json` must strictly match `render_manifest.json` 1-to-1 in shot ID, shot type, subject, duration, and frame count. Any off-by-one shift in shot indexing causes insert shots to inherit dialogue and long durations from adjacent coverage.
- **On-Screen vs. Off-Screen Dialogue & Speech Articulation:** When the dialogue speaker is visible in the 3D frame (`characters_in_frame`), `[AUDIO & ON-SCREEN SPEECH]` and the prompt optimizer explicitly instruct the active speaker to visibly articulate words on-camera with natural mouth, lip, and jaw movement synchronized to the quoted lines, explicitly forbidding static grins, tight closed lips, or smiling holds during speech. Conversely, if the speaker is off-camera, prompts declare `[AUDIO & OFF-SCREEN DIALOGUE]` and command visible actors to listen without moving their lips.
- **Voice Conversion for Lip-Synced Video Audio:** When video generation models (e.g. Veo, LTX 2.5) produce video clips containing an embedded native audio stream, the pipeline checks `hasAudioStream(rawVideoPath)` and applies **Voice Conversion (Chatterbox / `comfy/video_to_audio_vc.json`)** against the character's reference sample (`char.voice_ref_wav`) instead of generating independent TTS from scratch. This retains 100% of the video's original phoneme timing, cadence, syllable lengths, and lip synchronization while matching the canonical character voice timbre.
- **ComfyUI LTX 2.5 VAE Decode & VRAM Management:** For multi-second takes (>7–9s, 180+ frames) in LTX 2.5 on 24GB RTX 4090, `VAEDecodeTiled` requires `temporal_size: 64` and `temporal_overlap: 8` to avoid CUDA OOM during 3D attention. Local Gemma prompt expander nodes in ComfyUI workflows are disabled in favor of the upstream structured pipeline optimizer.

###### Director Pipeline & 3D Set Generation Standards

1. **Cycles OptiX Beauty Pass Standard**:
   - The director pipeline defaults to **Cycles** with **OptiX GPU acceleration** (128 samples, OptiX denoiser, AgX view transform) for all beauty passes. On the RTX 4090, rendering takes only ~3.8s–4.5s per frame and supplies photorealistic physical contact shadows, soft ambient occlusion under furniture, and motivated emission bounce directly to downstream diffusion models (Flux, SD, LTX 2.5).
   - Character ID passes remain instantaneous flat-emission renders by automatically caching and restoring scene render settings.

2. **Action-Zone Coverage Camera Kits**:
   - During Phase 5 (Finalization), 3D standing sets automatically generate comprehensive cinematic coverage suites for all action zones:
     - **Conversational Pairs**: Over-the-shoulder (OTS) pairs with safe lateral/behind offsets (`clamp_ots`), clean close-ups (50mm/85mm) along eyelines, 35mm two-shots respecting the 180° axis, and profile cameras.
     - **Solo Zones**: Medium close-ups (MCU), close-ups (CU), and profile shots with posture-aware framing.
   - All spawned cameras carry pipeline metadata custom properties (`shot_type`, `use_for`, `target_zone`) that feed directly into the shot-to-camera matcher.

3. **Raycast Camera Background Ground Truth**:
   - Ray cones (9 samples across 70% of the active camera sensor) are cast into the 3D scene geometry during finalization and rendering to detect the physical backdrop:
     - Dominant background wall (`North`, `South`, `East`, `West`).
     - Visible architectural features & perimeter dressing props.
     - Window status (`SOLID INTERIOR WALL` vs. window presence) and exterior visibility.
     - Motivated primary lighting influence.
   - The prompt optimizer injects this into the `[BACKGROUND FIDELITY & ARCHITECTURAL TRUTH]` constraint block, eliminating diffusion background hallucinations (such as inventing windows or city skylines on solid interior walls).

4. **Coordinated Practical Lighting Rigs (Day/Night Presets)**:
   - Sets organize lights into `03_Lighting/Lighting_Day` (sun, sky fill, daytime exterior planes) and `03_Lighting/Lighting_Night` (moody practical task spots, desk lamps, night neon spill) collections.
   - The director setup and render stages automatically toggle the correct lighting state based on screenplay scene sluglines (`INT. ... - DAY` vs `INT. ... - NIGHT`).

5. **AST-Based Catalog Duplicate Enforcement Gate**:
   - `blender/sets/generator/catalog_lint.py` inspects script ASTs and enforces catalog-first asset usage.
   - Rejects scripts where procedural primitive meshes (cubes, cylinders) duplicate imported 3D GLB catalog assets (`CATALOG_DUPLICATE_ERROR`).
   - Integrated into the agent's code tools (`write_blender_script`, `patch_blender_script`), Phase 2 to Phase 3 transition audits, and `blender/doctor.py` (Check 10).

###### CINEDANCE V4 & Acting System (Higgsfield Feature Film Protocols)

Adapted from Higgsfield's production architecture for 95-minute feature-length AI films (_HELL GRIND_), the Director pipeline implements the rigid **CINEDANCE V4** prompt skeleton, the **Headless 3-Panel Character DNA Sheet** rule, and the **Observable Biomechanical Acting Rubric**:

1. **Headless Front-Body Turnaround Sheets**:
   - Standard 3-panel character reference sheets (16:9) feature:
     - **Left panel**: Standing front full-body view with **NO HEAD (neck-down only)**. Removing the head from the front full-body figure physically prevents downstream diffusion models on wide shots from borrowing facial features from the small, blurry full-body figure. The model is forced to source facial identity exclusively from the high-resolution portrait.
     - **Middle panel**: Standing back full-body view (showing rear hair, collar, and wardrobe).
     - **Right panel**: Highly detailed large 3/4-view close-up portrait of the head and face with crisp facial features, skin pores, and wet living eyes with catch-lights.
   - **Multi-State Support**: Characters support physical states (e.g. `wounded`, `wet`, `bloodied`) via `char.states` in `DirectorCharacterSchema`, generating and caching dedicated state sheets (`dna_sheet_<state>.png`).

2. **12-Section CINEDANCE V4 Prompt Skeleton**:
   - `SCENE CONTEXT`: Declares `EXACT N CHARACTERS — NO DUPLICATES: [NAMES]` and continuous duration in real time with no cuts.
   - `ACTIVE REFERENCES`: Binds character IDs (`@char`), locations (`@loc_id`), and props (`@prop_id`) with strict reference-matching clauses.
   - `LOCATION MAP`: Injects the locked `geo_spatial_layout` (floor plan, 180° camera axis, directional key light, landmark anchors) to prevent spatial drift across coverage.
   - `FIRST FRAME AND SPATIAL BLOCKING`: Asserts first-frame occupancy lock (spatial relationships readable immediately in frame 1, no empty establishing holds).
   - `FORMAT MODE`: `Single continuous take, [N] seconds, 16x9 widescreen, real time, no cuts, no speed ramps.`
   - `OPTICS`: Explicit FOV degrees (e.g. `29° diagonal field of view, MCU framing`) with natural human perspective lens geometry.
   - `CAMERA`: Directional camera movement with physical velocities and shadow-side operator placement.
   - `ACTION TIMING`: Chronological timeline breakdown (`0.0–1.0s` initial hold, `1.0–Ns` action) with **zero dialogue lines** in the action block.
   - `PHYSICS`: Mass, gravity, inertia, cloth drape, and contact shadows.
   - `LIGHTING`: Single motivated key light with chiaroscuro and shadow-side camera framing.
   - `AUDIO`: **Dialogue Isolation**: Spoken dialogue lines live exclusively in the `AUDIO` block with verbatim `Voice` profiles, explicit on-camera speech articulation rules for active speakers, and strict lip-stillness instructions for listeners and off-screen dialogue.
   - `CHARACTER ACTING & EYE LIFE`: Injects observable biomechanics: micro-saccades leading head turns, phased blinking (`lazy blink -> quick double-blink -> hard reset-blink`), wet living catch-lights, and interrupted physical business.
   - `POSITIVE CONSTRAINTS`: Positive inventory assertions (`Exactly N people in the room`, `Photoreal. NON-IP. 16:9. SFX only. NO CGI. Cinematic.`).

For full details on the acting system, 5 pillars of AI acting, and the 15-item atlas of bad acting, see [references/Higgsfield_Cinedance_Acting_System.md](file:///home/leon/Downloads/shots/references/Higgsfield_Cinedance_Acting_System.md).

##### Manual Generation & Import Workflow (Director Pipeline)

If you prefer to manually generate styled images and video clips using external web apps (e.g. Google Gemini App with Ultra subscription, Veo, Midjourney, or ComfyUI), use `director export-prompts` and `director import-manual`:

###### 1. Export Prompt Kits & Reference Assets

Exports prompt text files, sequential mannequin editing turns, 3D viewport renders (`beauty.png`, `depth.png`), character DNA sheets, and prop references into `output/<movie_id>/director/manual/<shot_id>/`:

```bash
# Export all shots in the movie
npx tsx src/cli.ts director export-prompts --movie-id <movie_id>

# Export a specific shot
npx tsx src/cli.ts director export-prompts --movie-id <movie_id> --shot 1
```

**Options:**
| Flag | Default | Description |
| ----------------------- | --------------- | ----------------------------------------------------- |
| `--movie-id <id>` | _(required)_ | Movie production ID. |
| `-o, --output <dir>` | `./output` | The output root directory. |
| `--scene <number>` | _(all scenes)_ | Scene number to export. |
| `--shot <number>` | _(all shots)_ | Shot number or ID to export (e.g. `1` or `shot_001`). |
| `--image-model <model>` | `nano-banana-3` | Target image model for prompt optimization. |
| `--video-model <model>` | `veo-3.1-fast` | Target video model for prompt optimization. |
| `--no-optimize-prompts` | `false` | Disable Gemini 3.7 prompt optimization. |

###### 2. Import Manually Generated Assets

Imports manually generated styled frames (`--image`, `--mid-image`, `--end-image`) and/or video clips (`--video`) back into the Director project, updates `render_manifest.json`, and optionally resumes downstream audio processing and shot assembly (`--resume`):

```bash
# Import styled start frame (static shot)
npx tsx src/cli.ts director import-manual \
  --movie-id <movie_id> \
  --shot 1 \
  --image "/path/to/styled_start.png"

# Import styled start, midpoint, and end frames (moving shot)
npx tsx src/cli.ts director import-manual \
  --movie-id <movie_id> \
  --shot 2 \
  --image "/path/to/styled_start.png" \
  --mid-image "/path/to/styled_mid.png" \
  --end-image "/path/to/styled_end.png" \
  --resume

# Import styled video and resume audio generation + final assembly
npx tsx src/cli.ts director import-manual \
  --movie-id <movie_id> \
  --shot 1 \
  --video "/path/to/generated_video.mp4" \
  --resume
```

**Options:**
| Flag | Default | Description |
| -------------------- | ----------------------- | -------------------------------------------------------------------------------- |
| `--movie-id <id>` | _(required)_ | Movie production ID. |
| `--shot <id>` | _(required)_ | Shot number or ID within the scene (e.g. `1`, `shot_001`). |
| `--scene <number>` | _(first scene)_ | Scene number of the shot. |
| `-o, --output <dir>` | `./output` | The output root directory. |
| `--image <path>` | _(optional)_ | Path to manually generated styled start-frame image file. |
| `--mid-image <path>` | _(optional)_ | Path to manually generated styled midpoint-frame image file. |
| `--end-image <path>` | _(optional)_ | Path to manually generated styled end-frame image file. |
| `--video <path>` | _(optional)_ | Path to manually generated video file. |
| `--comfy-url <url>` | `http://localhost:8188` | ComfyUI URL for TTS / audio generation. |
| `--skip-ambient` | `false` | Skip generating ambient audio tracks. |
| `--use-tts` | `false` | Force clean TTS dialogue audio instead of Chatterbox voice conversion. |
| `--resume` | `false` | Automatically run downstream audio generation, shot assembly, and concatenation. |

##### Phase 7: Automated Rough-Cut Editor (`director edit`)

Instead of stringing all clips together sequentially (`shot_014` [23.5s monologue] $\rightarrow$ `shot_015` [3s silent reaction] $\rightarrow$ `shot_018` [2s wine glass insert] $\rightarrow$ `shot_019` [2.5s candle insert]), `director edit` automates a deterministic 4-step film editing workflow without LLM frame guessing:

1. **Lock the Dialogue Spine (`V1 / A1`) & Posture Transition Bridges**: Places all speakable dialogue shots (plus opening establishing/master shots, automatic spatial/posture transition bridges when characters change posture/zone between beats, and a 3.5–4.0s silent closing realization hold on the target listener before fade-to-black) on Track V1/A1 so zero dialogue is ever lost. Automatically quarantines and drops any unstyled 3D mannequin pre-vis shots (`styled_base.png` missing or identical to `beauty.png`).
2. **Convert Inserts & Reactions into Cutaways (`Track V2` L/J-Cuts)**: Composites silent listener reaction shots and prop insert/accent shots onto Track V2 _over_ the continuous V1 monologue audio track:
   - Suppresses tight prop insert clutter during early setup beats so opening scenes play wide and loose.
   - Prevents speaker self-cutaways (never cutting to a solo reaction of the active speaker over their own line) and restricts cutaway overflow to the same beat.
   - Cuts early (`~1.25s` after the hook phrase) to the listener's reaction on `pivot` lines (e.g., _"Oh, just one more thing..."_), and schedules J-cut/L-cut tail reactions flush with `hostClip.record_out_s` (`0.0s` tail snapback) so the speaker's final words bleed cleanly over the listener's silent reaction.
3. **Auto-Trim Silence Handles**: Uses `silencedetect` to strip leading and trailing dead air outside `[t_start - 0.25s, t_end + 0.35s]` on every dialogue clip while keeping original `final_shot.mp4` files intact for NLE slip/slide handles.
4. **Export Both `edited_movie.mp4` and Multi-Track `.otio` / `.fcpxml`**: Renders the composited rough cut to `edited_movie.mp4` and exports `edl.json`, `timeline.otio` (with `V1` and `V2 (Cutaways)` tracks), and `timeline.fcpxml` (with V2 cutaways stacked on `lane="1"` ready to slide in DaVinci Resolve or Final Cut Pro).

```bash
npx tsx src/cli.ts director edit \
  --movie-id <movie_id> \
  [--pre-handle 0.25] \
  [--post-handle 0.35] \
  [--dry-run]
```

**Options:**
| Flag | Default | Description |
| -------------------- | ------------ | ----------------------------------------------------------------------------------------------- |
| `--movie-id <id>` | _(required)_ | Movie production ID. |
| `-o, --output <dir>` | `./output` | Output root directory. |
| `--pre-handle <sec>` | `0.25` | Pre-speech silence handle to preserve in seconds. |
| `--post-handle <sec>`| `0.35` | Post-speech silence handle to preserve in seconds. |
| `--keep-duplicates` | `false` | Keep duplicate static coverage shots instead of deduplicating. |
| `--keep-transitions` | `false` | Keep silent animated camera transition shots on the V1 spine. |
| `--no-auto-trim` | `false` | Disable automatic silence handle trimming on dialogue clips. |
| `--crossfade-ms <ms>` | `180` | Boundary audio crossfade smoothing duration in milliseconds across V1 spine cuts. |
| `--dry-run` | `false` | Compute multi-track `edl.json`, `timeline.otio`, and `timeline.fcpxml` without rendering video. |

##### Atomic Director Tools, `--json` Mode & Autonomous Agent Runner

Every `director` subcommand supports `--json` (emitting structured `DirectorCommandResultSchema` JSON on `stdout` with progress logs routed to `stderr`). In addition to the main phase commands above, fine-grained atomic primitives allow targeted single-shot inspection and cross-stage repair without re-running full-movie passes:

| Command                                            | Purpose                                                                                                                                                                                                                                                                                                                                                    |
| :------------------------------------------------- | :--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `director status`                                  | Inspects phase readiness, 1-to-1 `director_sequence.json` ↔ `render_manifest.json` sync, vault DNA/prop coverage, setup/style QA failures, and `mtimeMs` artifact freshness (`--shot`, `--json`).                                                                                                                                                          |
| `director patch-shot`                              | Safely mutates a single shot (`--shot-type`, `--camera`, `--camera-movement`, `--lens-mm`, `--angle`, `--priority`, `--duration`, `--dialogue-off-screen`, `--pose CHAR_ID=pose_id`) across sequence and manifest with file locking and static-shot validation.                                                                                                                      |
| `director adjust-camera`                           | Nudges (`--offset-local`, `--offset-world`, `--set-location`), re-aims (`--aim-actor`, `--aim-point`, `--aim-offset`), re-lenses (`--lens-mm`), or rebinds (`--bind-camera`) a shot's camera inside the staged `.blend` (`blender/director_adjust_camera.py`). Clones shared cameras (`--scope shot`) to protect sibling shots and supports `--re-render`. |
| `director assets`                                  | Standalone generation/refresh of vault character 3-panel DNA sheets, companion 90° `side_profile.png` sheets (on by default; `--no-profile` to skip), and prop references at `2K` default (`--resolution 1K`, `--character`, `--prop`, `--state`, `--force`, `--batch`). Also recognizes curated `vault/style_pack/` images and `metadata.cinematography_lock`. |
| `director location-ref`                            | Standalone refinement of `location_ref.png` $\rightarrow$ `location_ref_realistic.png` (`2K` default, `--resolution 1K`, `--set`, `--force`, `--batch`).                                                                                                                                                                                                            |
| `director style --skip-assets --skip-location-ref` | Styles shots (`2K` default) while skipping already-locked vault assets and location plates; auto-attaches `side_profile.png` on profile/OTS angles and `vault/style_pack/` + verbatim `metadata.cinematography_lock` in realism passes.                                                                                                                             |
| `director video`                                   | Generates raw AI video clips (`motion.mp4`) without audio processing or concatenation (`--shot`, `--previz-video`, `--video-upscaler rtx\|relayvsr`, `--upscale-stage`).                                                                                                                                                                                            |
| `director audio`                                   | Runs Chatterbox voice conversion / TTS / `silencedetect` auto-trimming (`audio_meta.json`) without regenerating video (`--shot`).                                                                                                                                                                                                                                  |
| `director sound`                                   | Generates batched scene 30s room tones, per-shot spot SFX (`--sfx-model moss-sfx-2\|stable-audio`, default `moss-sfx-2`), and continuous scene score beds (`--music-model minimax-music-3\|acestep-1.5`, default `minimax-music-3` with progressive-disclosure `music-caption-rewriter`), writing `audio/sound_manifest.json` and merging `foleyAudioPaths` into `audio_meta.json`. Supports `--shot`, `--scene`, `--no-sfx`, `--no-room-tone`, `--no-music`, `--no-spot`, `--no-rewrite-music`, `--force-sfx`, `--force-music`, `--provider`, `--fast-model`, `--comfy-url`, `--json`. |
| `director assemble`                                | Zero-AI FFmpeg muxing (`final_shot.mp4` including per-shot `foleyAudioPaths` unless `--skip-sfx`) and full-movie concatenation (`final_movie.mp4` + EDL/OTIO/FCPXML, `--lens-pass <preset>`, `--video-upscale`, `--video-upscaler rtx\|relayvsr`, `--comfy-url`, `--no-assemble-movie`, plus timeline sound-bed flags `--skip-music`, `--skip-room-tone`, `--music-volume <vol>`, `--no-duck-music`, and mastering/finishing flags `--no-level-dialogue`, `--no-master-audio`, `--target-lufs`, `--ceiling-dbtp`, `--deflicker off\|auto\|on`, `--no-match-shots`, `--match-shots-strength`). |
| `director qa`                                      | Zero-LLM deterministic signal QA across shots, intra-scene cut seams, and delivered movies (`final_movie.mp4` / `edited_movie.mp4`): black dropouts, frozen spans, 32×18 patch pops, temporal shimmer/flicker, cut-seam `blur12_mae`/exposure/WB deltas, BT.709 color tags, A/V duration drift, BS.1770-4 LUFS, 4× true peak (dBTP), clipping, DC offset, click timestamps, SOF/EOF chop, HF noise-floor steps, and optional Dialogue SNR (`--shot`, `--target all\|shots\|final\|edited`, `--strict`, `--strict-flash`, `--min-snr-db <db>`, `--json`). Writes `qa_report.json`. |

A thin standalone Python agent CLI (`scripts/director_agent/main.py`) wraps these `--json` primitives using the Google Antigravity SDK and the `.agents/skills/director-*` role skills:

```bash
./scripts/writer/.venv/bin/python scripts/director_agent/main.py \
  --movie-id <movie_id> \
  --mode triage \
  [--provider gemini|ollama|ollama-cloud] \
  [--model provider:model] \
  [--shot shot_004] \
  [--interactive] \
  [--dry-run]
```

##### Multi-Provider Director Support (Gemini, Local RTX 4090 Ollama, Ollama Cloud)

All LLM-using `director` subcommands (`shotlist`, `style`, `assets`, `location-ref`, `motion`, `video`, `audio`) and `scripts/director_agent/main.py` support `--provider <gemini|ollama|ollama-cloud>` (or `DIRECTOR_LLM_PROVIDER`) as well as per-tier `provider:model` specs on `--model`, `--thinking-model`, `--fast-model`, `--qa-model`, and `--decision-model`:

- **Local RTX 4090 (zero `GEMINI_API_KEY` required when paired with ComfyUI):**
  ```bash
  npx tsx src/cli.ts director shotlist -i script.nss.md --movie-id <id> --provider ollama
  npx tsx src/cli.ts director style --movie-id <id> --provider ollama --image-model qwen-image-2.1
  npx tsx src/cli.ts director motion --movie-id <id> --provider ollama --video-model ltx-2.5
  ```
- **Ollama Cloud** (`OLLAMA_API_KEY` -> `https://ollama.com`, or signed-in `ollama signin` daemon): pass `--provider ollama-cloud` or any `:cloud`/`-cloud` model tag (e.g. `ollama:kimi-k3.1-pro:cloud`, `ollama:mistral-large-4:cloud`, `ollama:gpt-oss:120b-cloud`).
- **Tier-0 Decision Pre-Gate:** uses `gemini-decision-2` on Gemini or `/v1/systemone` (`OLLAMA_DECISION_MODEL=nimble`, `tev1`, `clef`, `clef-flash`) on Ollama (`--decision-provider`, `--decision-model`).
- **Shared Series Vault (`--series-vault` / `--no-series-vault`):** when an exported `.nss.md` declares `== SERIES ==` (`series_id`), `director` subcommands (`shotlist`, `setup`, `assets`, `location-ref`, `style`, `motion`, `edit`, `status`) automatically share character DNA sheets, recurring prop references, realistic location plates (`location_ref_realistic.png`), and locked voice castings (`voices/voice_cast.json`) under `output/series/<series_id>/vault` so Episodes 2+ reuse Episode 1's identity assets (`--series-vault <dir>` overrides the path; `--no-series-vault` isolates back to `output/<movie_id>/vault`).

##### Key Scripts

| Script                                                                                                          | Purpose                                                                                                                  |
| --------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------ |
| [director-orchestrator.ts](file:///home/leon/Downloads/shots/src/pipeline/director-orchestrator.ts)             | Orchestrates all director pipeline phases (render, storyboard, style, motion, edit). Uses `MannequinEditor` for styling. |
| [rough-cut-editor.ts](file:///home/leon/Downloads/shots/src/pipeline/rough-cut-editor.ts)                       | Automated Rough-Cut Editor (`director edit`): V1 dialogue spine lock, V2 B-roll cutaways, silence handle trimming.       |
| [edl-builder.ts](file:///home/leon/Downloads/shots/src/utils/edl-builder.ts)                                    | Multi-track EDL, OpenTimelineIO (`.otio`), and Final Cut Pro XML (`.fcpxml`) exporter with Track V2 cutaway lanes.       |
| [director-shotlist-generator.ts](file:///home/leon/Downloads/shots/src/pipeline/director-shotlist-generator.ts) | Parses screenplay → shot list with 7-step validation pipeline and character sex/age extraction.                          |
| [coverage-validator.ts](file:///home/leon/Downloads/shots/src/pipeline/coverage-validator.ts)                   | Editorial coverage validation, dialogue completeness, semantic dedup.                                                    |
| [shot-validator.ts](file:///home/leon/Downloads/shots/src/pipeline/shot-validator.ts)                           | Enum, field, eyeline, and blocking validation with auto-fix.                                                             |
| [render_markers.py](file:///home/leon/Downloads/shots/blender/render_markers.py)                                | Blender script: renders beauty, depth, and unlit emission ID passes from timeline markers.                               |
| [director_setup.py](file:///home/leon/Downloads/shots/blender/director_setup.py)                                | Blender script: populates mannequins, deduplicated cameras, and timeline markers into set.                               |
| [continuity-state.ts](file:///home/leon/Downloads/shots/src/pipeline/continuity-state.ts)                       | Tracks per-beat character posture, zone, and blocking state.                                                             |
| [eyeline-resolver.ts](file:///home/leon/Downloads/shots/src/pipeline/eyeline-resolver.ts)                       | Derives look_direction from axis of action and character positions.                                                      |
| [prompt-optimizer.ts](file:///home/leon/Downloads/shots/src/pipeline/prompt-optimizer.ts)                       | Model-conditioned prompt rewriting with SHA-256 disk cache and transient retry handling.                                 |

##### Output Directory Structure

```
output/<movie_id>/
├── director/
│   ├── director_sequence.json    # Shot list with beats, dialogue, dramatic intent, sex/age metadata
│   ├── render_manifest.json      # Render phase output mapping with ID passes
│   ├── render_preview.html       # Standalone local HTML contact sheet for inspecting all rendered frames (no server required)
│   ├── location_ref.png          # CAM_Master establishing reference
│   ├── storyboard.mp4            # Quick storyboard preview
│   ├── final_movie.mp4           # Raw sequential concatenation of all shots
│   ├── edited_movie.mp4          # Automated rough-cut movie (V1 spine + V2 cutaways + trimmed handles)
│   ├── edl.json                  # Structured Edit Decision List with V1/A1 and V2 cutaway decisions
│   ├── timeline.otio             # Multi-track OpenTimelineIO timeline (V1, V2 Cutaways, A1..A4)
│   ├── timeline.fcpxml           # Final Cut Pro / DaVinci Resolve XML (V1 spine + lane="1" V2 cutaways)
│   └── shots/
│       ├── shot_001/
│       │   ├── beauty.png
│       │   ├── beauty_mid.png
│       │   ├── beauty_end.png
│       │   ├── depth.png
│       │   ├── depth_mid.png
│       │   ├── depth_end.png
│       │   ├── id_pass.png
│       │   ├── id_pass_mid.png
│       │   ├── id_pass_end.png
│       │   ├── metadata.json
│       │   ├── metadata_mid.json
│       │   ├── metadata_end.json
│       │   ├── styled_base.png
│       │   ├── styled_mid.png
│       │   ├── styled_end.png
│       │   ├── motion.mp4
│       │   ├── speech.mp3
│       │   ├── storyboard_shot.mp4
│       │   ├── final_shot.mp4
│       │   └── edited_spine.mp4
│       └── ...
└── <blender_file>.blend          # User's custom Blender set
```

##### Full Example Workflow

```bash
# 1. Generate shot list from screenplay
npx tsx src/cli.ts director shotlist \
  -i scripts/writer/output/one_room_mystery_20260727_084812/she_would_have_answered.nss.md \
  --movie-id 6cf80585-ab94-4cf7-bdd8-66b3e240bf0f > log.txt 2>&1

# 2. Automatically setup Blender set with mannequins, cameras, and timeline markers
npx tsx src/cli.ts director setup \
  --blend blender/sets/apartment_loft_generated_improved.blend \
  --movie-id 6cf80585-ab94-4cf7-bdd8-66b3e240bf0f \
  --save-as output/6cf80585-ab94-4cf7-bdd8-66b3e240bf0f/apartment_loft_staged.blend > log.txt 2>&1

# 3. [OPTIONAL] Fine-tune camera positions or character poses in Blender GUI

# 4. Render beauty, depth, and ID passes from Blender
npx tsx src/cli.ts director render \
  --blend output/6cf80585-ab94-4cf7-bdd8-66b3e240bf0f/apartment_loft_staged.blend \
  --movie-id 6cf80585-ab94-4cf7-bdd8-66b3e240bf0f \
  --force-render > log.txt 2>&1

# 5. Generate storyboard preview with TTS audio
npx tsx src/cli.ts director storyboard \
  --movie-id 6cf80585-ab94-4cf7-bdd8-66b3e240bf0f > log.txt 2>&1

# 6. Generate AI-styled keyframe images via MannequinEditor
npx tsx src/cli.ts director style \
  --movie-id 6cf80585-ab94-4cf7-bdd8-66b3e240bf0f \
  --image-model nano-banana-3 \
  --force-render \
  --shot shot_001 > log.txt 2>&1

# 7. Generate AI video motion and assemble final movie
npx tsx src/cli.ts director motion \
  --movie-id 6cf80585-ab94-4cf7-bdd8-66b3e240bf0f \
  --video-model ltx-2.3 > log.txt 2>&1

# 8. Export multi-track NLE timelines (OpenTimelineIO .otio and Final Cut Pro XML .fcpxml)
npx tsx src/cli.ts director edl \
  --movie-id 6cf80585-ab94-4cf7-bdd8-66b3e240bf0f
```

##### Multi-Set Screenplay Workflow (e.g., `oral_history` Intercut Productions)

Screenplays that intercut across multiple locations and sets (such as `oral_history`) are supported end-to-end across the writer, set compiler, 3D set generator, and director pipeline. Every stage detects when multiple sets are present, logs all `set_id`s and their status clearly, and prints the exact commands for the next step:

```bash
# 1. Compile set specifications (writes output/set_spec.json with a `sets` array plus per-set output/set_spec_<set_id>.json files)
npx tsx scripts/generator/cli.ts compile-set-spec \
  "scripts/writer/output/oral_history_20261107_121313/finish_each_others.nss.md" \
  -o output/set_spec.json

# 2. Generate all Blender sets in batch mode (or pass --set-id <set_id> for a single set)
./blender/sets/generator/.venv/bin/python blender/sets/generator/main.py \
  --set-spec output/set_spec.json \
  --generate-reference \
  --auto-complete

# 3. Generate multi-scene / multi-set shot list (assigns globally sequential shot_001..shot_NNN and records standing_set_id per scene)
npx tsx src/cli.ts director shotlist \
  -i scripts/writer/output/oral_history_20261107_121313/finish_each_others.nss.md \
  --movie-id finish_each_others

# 4. Stage all sets in Blender (auto-resolves blender/sets/<set_id>.blend for each set, or accepts comma-separated --blend paths)
npx tsx src/cli.ts director setup --movie-id finish_each_others

# 5. Render beauty, depth, and ID passes across all staged sets and merge into render_manifest.json
npx tsx src/cli.ts director render --movie-id finish_each_others

# 6. Style, animate, and edit across all scenes and sets
npx tsx src/cli.ts director style --movie-id finish_each_others
npx tsx src/cli.ts director motion --movie-id finish_each_others
npx tsx src/cli.ts director edit --movie-id finish_each_others
```

### Advanced Pipeline Features & Scaling Architecture

1. **Unified `DirectorSequence` Architecture**:
   - The director pipeline operates strictly on a single, strongly-typed schema (`DirectorSequenceSchema`).
   - `MannequinEditor`, `DramaticDirector` (Spielberg 10-step analysis), `CoverageValidator` (multi-angle reaction/coverage analysis), `Motion`, and `EyelineResolver` (180° axis look-direction) operate directly on `DirectorSequence` without lossy intermediate schema bridges or `adaptDirector*` shims.
   - 3D Staging in `director_setup.py` derives all character positions, action zones, postures, and camera framings directly from the screenplay contracts without hardcoded character strings or coordinates.

2. **Declarative `SetSpec` Standing Sets & Headless Builds**:
   - Standing sets can be authored as declarative JSON descriptors under `blender/standing_sets/specs/<set_id>.json`.
   - The `set_engine.py` interpreter builds 3D Blender geometry, materials, lighting, action zones, and snaps with zero-code validation against `set_spec_schema.py`.
   - Supports direct headless CLI builds:
     ```bash
     blender --background --python blender/set_engine.py -- --spec blender/standing_sets/specs/apartment_loft.json --out output/apartment_loft.blend
     ```

3. **Project Overlord AI Set Generator with `set_spec.json`**:
   - `scripts/generator/cli.ts compile-set-spec` compiles `.nss.md` screenplays (or multiple episode scripts via `<files...>`) directly into rich `set_spec.json` specifications containing room description, dimensions, wall features, action zones, hero props with visual prompts/roles/`series_persists`, lighting presets, cinematic tropes, compound dressing kits, and time-of-day `lighting_states`. For multi-set or multi-episode inputs, `compile-set-spec` merges `sets`, unions zones/props/archetypes, preserves `merged_episode_count`, writes individual `set_spec_<set_id>.json` files alongside the main output, and lists all `set_id`s for the next step (or pass `--set <set_id>` to compile a single set). When Overlord processes multi-episode merged specs, `partition_base_set_hero_props()` keeps fixed set equipment and persistent recurring props (capped at 8) in the base `.blend`/previs while omitting single-episode ephemeral movable props (handled per-episode by Director).
   - The spec's declared zones are authoritative over the canonical location layouts, so a solo listening post is not given a Command Position desk with visitor chairs. A deterministic scene audit fails a phase on light blowouts, hero props built on the wrong side of their surface, or floating props, even when the image verifier passes it. See `blender/sets/generator/README.md`.
   - Project Overlord (`blender/sets/generator/main.py`) accepts `--set-spec <path>` directly to auto-derive set ID and compatible archetypes, synthesize structured design directives, and generate 3D sets matching the screenplay requirements. Supports `--provider {auto,gemini,ollama,ollama-cloud}`, role overrides (`--thinking-model`, `--model`, `--vision-model`, `--fast-model`), and `--image-provider {auto,gemini,comfyui}` (zero-key local RTX 4090 execution automatically falls back to ComfyUI for `--generate-reference` and evicts Ollama VRAM before ComfyUI/Cycles). When `--set-spec` contains multiple sets (`sets` array) and `--auto-complete` is passed without `--set-id`, it automatically iterates through and builds `blender/sets/<set_id>.blend` for every set in the screenplay:
     ```bash
     ./blender/sets/generator/.venv/bin/python blender/sets/generator/main.py \
       --set-spec output/set_spec.json \
       --auto-complete
     ```
   - **Cinematic Movie Tropes & Compound Dressing Kits**: Directly supports genre-grounded tropes (`cinematic_trope` such as `fbi_wiretap_listening_post`, `emergency_911_dispatch_bunker`, `interrogation_box`) and motivated lighting presets (`lighting_preset`). Injects procedural compound equipment suites (`setup_cinematic_lighting`, `add_venetian_blinds`, `add_listening_post_suite`, `add_server_rack_bank`, `add_cable_run_bundle`, `add_surveillance_corkboard`, `add_acoustic_baffle`) to replace generic office setups with atmospheric, high-stakes movie sets.
   - **Multi-Genre Cinematic Tropes & Compound Dressing Engine**: Directly supports genre-grounded tropes (`cinematic_trope` across medical, dining, legal, surveillance, residential, industrial, and office domains) and motivated lighting presets (`lighting_preset` including `neutral_daylight` [default], `hospital_clinical`, `domestic_warm`, `courtroom_institutional`, `warehouse_industrial`, `fbi_listening_post`, `emergency_dispatch`, `interrogation_box`, `noir_diner`, `luxury_warm_night`, `moody_desk_lamp`, `elevator_brass_dim`, and `intimate_dining_booth`, with `resolve_lighting_preset()` mapping free-form night/domain presets deterministically). Implements a dynamic multi-genre dressing engine that generates genre-specific architectural infrastructure, surface clutter, and equipment suites:
     - `setup_cinematic_lighting`: Mood-calibrated world ambiance with motivated practical lighting (daylight window flood, high-CRI clinical troffers, warm domestic practicals, judicial downlights, tungsten task spots, console bounce).
     - `add_window_backdrop`: Multi-genre exterior backdrops supporting `backdrop_type` (`city`, `nature`, `suburban`, `space`, `industrial`) with 5-tier directory discovery and procedural atmospheric sky gradients when image textures are absent.
     - `add_venetian_blinds`: Angled physical window slats casting dramatic film noir Venetian shadows.
     - `add_listening_post_suite`, `add_server_rack_bank`, `add_cable_run_bundle`, `add_snaking_floor_bundle`, `add_surveillance_corkboard`, `add_acoustic_baffle`: Modular dressing kits for technical, investigative, and high-stakes settings.
   - **Geometric Surface Grounding & Tabletop Placement**: Provides dynamic world-space surface calculation helpers (`get_object_top_z`, `get_object_bottom_z`, `place_on_surface`) in `scene_lib.py`. Evaluates the composite maximum Z across all child meshes of tables, desks, and shelves, ensuring that desktop props (monitors, audio racks, mixing consoles, lamps, pens, mugs) sit flush on top without clipping or sinking into the surface, regardless of model dimensions or custom scaling factors.
   - **Catalog-First Asset Discovery (No Primitive Exceptions)**: Strictly enforces checking the asset library before creating primitive blockouts across all design phases, eliminating primitive exceptions for architectural elements (doors, door handles, windows) and lighting fixtures (`ceiling_fluorescent_tubes.glb`, table lamps, standing lamps).
   - **Wall-Parallel Leaning Acoustic Baffles**: Implements `add_acoustic_baffle` in `scene_lib.py` to correctly align sound dampening panels parallel to their mounting wall via normal-derived yaw, apply an authentic backward lean against the wall, include base floor cleat kicker blocks, and map procedural acoustic fabric textures.
   - **Architectural Wall Texturing & Triplanar Box Projection**: Implements triplanar box projection and world-scale mapping in `textured_mat` (`box_projection=True`), completely eliminating UV stretching across differing pier/lintel aspect ratios and preventing distorted swirling burl patterns on wide wall spans.
   - **Pre-Hung Doorway Assemblies & Exact Asset Fitting**: Implements `add_door` in `scene_lib.py` to construct frame jambs and header architraves, optional pediments, and transom windows. Automatically calculates the frame clear opening and applies non-uniform asset scaling ($\text{scale}_x = \text{clear\_w}/\text{asset\_w}, \text{scale}_z = \text{clear\_h}/\text{asset\_h}$), fitting catalog doors (`wooden_door.glb`) with millimeter precision (<1mm) with zero top gap and zero wall penetration. Prevents duplicate floating hardware by leveraging integrated handle geometry.
   - **Pre-Flight Archetype Dimension Normalization**: Checks input `set_spec.json` dimensions against target archetype minimums upfront before reference image generation and script execution (`normalize_set_spec_dimensions` in `main.py`). Automatically upgrades undersized room dimensions (e.g. expanding 4.5m x 5.0m to 6.0m x 7.0m for `office_desk_2p`) so that the AI designer works within valid spatial boundaries from Phase 1 onward, preventing mid-generation room resizing and detached perimeter furniture.
   - **Strict Catalog-First AST Linter & Primitive Gate**: `catalog_lint.py` and `tools.py` parse generated and patched Python scripts via AST before Blender execution, strictly rejecting scripts that instantiate procedural duplicate primitives (`cube`, `cylinder`) for items with catalog GLB counterparts (lamps, audio consoles, monitors, phones, mugs, chairs, bookshelves). Requires explicit `import_glb_asset()` usage or explicit file existence fallback branches.
   - **Automated Screen Texture Mapping (`apply_screen_texture`)**: Implements `apply_screen_texture` in `scene_lib.py` to automatically bind emissive PBR textures (e.g. `monitor_spectral_fft.png`) to monitor screen meshes and remap screen polygon UV loop coordinates right-side up, eliminating blank white or flat solid-color displays.
   - **Workstation & Seating Ergonomics Integrity**: Mandates that all tabletop equipment with active fronts, screens, or controls face toward the operator's seated action zone/chair. `validate_scene_integrity()` automatically checks for visitor seating collisions against desks with a $\ge 0.5\text{m}$ clearance requirement.
   - **Strict Catalog-First AST Linter & Primitive Gate**: `catalog_lint.py` and `tools.py` parse generated and patched Python scripts via AST before Blender execution, strictly rejecting scripts that instantiate procedural duplicate primitives (`cube`, `cylinder`) for items with catalog GLB counterparts (lamps, audio consoles, monitors, phones, mugs, chairs, bookshelves, glassware, cutlery). Requires explicit `import_glb_asset()` usage or explicit file existence fallback branches.
   - **Automated Screen Texture Mapping (`apply_screen_texture`)**: Implements `apply_screen_texture` in `scene_lib.py` to automatically bind genre-appropriate emissive PBR textures (medical telemetry, legal documents, diagnostic readouts, or audio FFTs) to monitor screen meshes and remap screen polygon UV loop coordinates right-side up, eliminating blank white or flat solid-color displays.
   - **Automated Screen Texture Mapping (`apply_screen_texture`) & Non-Repeating UI Synthesis**: Implements `apply_screen_texture` in `scene_lib.py` to automatically bind genre-appropriate emissive PBR textures (medical telemetry, legal documents, diagnostic readouts, or audio FFTs) to monitor screen meshes and remap screen polygon UV loop coordinates right-side up. For generated screen textures, `generate_diffusion_texture` enforces non-repeating 4-quadrant forensic UI displays without seamless tiling, preventing wallpaper patterns.
   - **Automated Screen Texture Mapping (`apply_screen_texture`) & Non-Repeating UI Synthesis**: Implements `apply_screen_texture` in `scene_lib.py` to automatically bind genre-appropriate emissive PBR textures (medical telemetry, legal documents, diagnostic readouts, or audio FFTs) to monitor screen meshes and remap screen polygon UV loop coordinates right-side up, eliminating blank white or flat solid-color displays. For generated screen textures, `generate_diffusion_texture` enforces non-repeating 4-quadrant forensic UI displays without seamless tiling, preventing wallpaper patterns.
   - **Desk-Chair Ergonomic Validator Gate (`validate_desk_chair_facing`)**: Automated contract-driven validator in `scene_lib.py` auditing the physical relationship between desks/workstations and chairs. Detects backwards desks where modesty panels face operator chairs (`DESK_CHAIR_FACING_WARNING`), chairs turned away from desks (`CHAIR_FACING_WARNING`), and visitor chairs encroaching into the operator's kneehole corridor (`VISITOR_SEATING_WARNING`). Automatically corrects misaligned furniture to ensure kneeholes and drawers face the occupant.
   - **Canonical Location Layouts & Command Position Architecture**: End-to-end integration of canonical movie location blueprints (`references/location_layouts.json`) across 12 standard settings (executive office, interrogation room, hospital patient room, dining room, listening post comms, courtroom, etc.):
     - **Upstream Script Writer (`scripts/writer/`)**: Derives and normalizes action zone facings according to canonical location blueprints (`nss_compiler.py` and `system_prompts.py`), ensuring host desks face the entrance door in the Command Position and visitor chairs face the host.
     - **Screenplay Compiler (`scripts/generator/compile.ts`)**: `compileSetSpec()` automatically audits and normalizes zone facings and postures against location blueprints.
     - **Project Overlord (`blender/sets/generator/`)**: `location_layouts.py` audits incoming `set_spec.json`, injects layout directives into LLM prompts and Nano Banana previs prompts, and supports `--strict-spec` bypass.
     - **Ergonomics & Layout Validator (`validate_office_layout` / `validate_desk_chair_facing`)**: Automatically checks for Command Position alignment (`COMMAND_POSITION_WARNING`) and detects visitor chairs placed on side flanks (`VISITOR_SEATING_FLANK_WARNING`), auto-repositioning flanking chairs to the front of the desk facing the host.
   - **Default CYCLES (GPU) Render Engine Enforcement**: All finalized standing sets generated by Project Overlord are automatically saved with `scene.render.engine = 'CYCLES'`, `scene.cycles.device = 'GPU'`, 128 samples, and OptiX/CUDA denoising enabled via `configure_cycles_in_blend` in `finalize.py`.
   - **Standing Set Readiness Tiers, Auto-Sync & `$0` Re-Finalizer**: `blender/generate_set_catalog.py` classifies every cataloged set (`modern`, `early_overlord`, `legacy_procedural`), `environment_type`, and `supersedes` relationships, and supports `--audit [--strict]` (also checked by `npm run doctor` Check 11). `finalize.py` automatically refreshes `blender/standing_sets_catalog.json` on canonical finalizations and supports `python3 blender/sets/generator/finalize.py --re-finalize <set_id> [--dry-run]` to upgrade Tier-2 `.blend` sets (breakaway walls, camera rigs, raycast `camera_backdrops`, zone coordinates) with `$0` LLM calls.
   - **Cardinal Orientation Snapping (`cardinal=True`) for Large Furniture**: Constrains auto-rotation of primary architectural furniture (desks, conference tables, workstations) to exact $90^\circ$ cardinal increments ($0^\circ, 90^\circ, 180^\circ, 270^\circ$) via `orient_to_face(prop, target, cardinal=True)` and `validate_desk_chair_facing`. Preserves strict room-wall orthogonality, preventing minor lateral offsets between chairs and desks from rotating large furniture diagonally into the room.
   - **Catalog-Level Asset Directionality & Metadata Caching (`get_catalog_asset_entry`)**: Standardized `"directional": true` and `"front_axis": "-Y"` across catalog assets (`executive_desk.glb`, `office_desk.glb`, `white_desk.glb`, `computer_desk.glb`, etc.). Implements cached catalog metadata lookup in `scene_lib.py` so imported GLB assets automatically inherit directional, front axis, operator face, and desk classification metadata without duplicate manual script annotations.
   - **Procedural Double-Pedestal Executive Desks (`add_executive_desk`)**: Builds authentic executive desks with drawer reveals, brass bail handles, modesty panels, kneehole corridors, and registered `"usable_surfaces": '["desk_surface"]'`, supporting `face_chair` with cardinal alignment.
   - **Drop-Tile Acoustic Ceilings (`add_drop_tile_ceiling`)**: Replaces flat monolithic solid-color ceilings with authentic acoustic tile grids using high-res PBR normal/roughness textures, extruded metal T-bars, and flush recessed troffers equipped with acrylic diffusers and downward-directed Area lights.
   - **Radiator Floor Grounding & Window Sill Clearance**: `add_radiator` strictly grounds heating units at $Z=0.0\text{m}$ and clamps top height to $\le \min(\text{win\_sill\_h} - 0.12\text{m}, 0.62\text{m})$, eliminating levitating heaters and window glass obstruction. Generates authentic ribbed cast-iron fins with support feet, manifold pipes, and brass steam valves for vintage/institutional sets.
   - **Procedural Rainy Window Glass & Double-Pedestal Executive Desks**: Upgraded `glass_mat` with `wet_glass=True` adding micro-droplet bump mapping and vertical condensation drip noise; added `add_executive_desk` providing double-pedestal desks with drawer reveals, brass bail handles, modesty panels, and dynamic surface registration.
   - **Procedural Rainy Window Glass**: Upgraded `glass_mat` with `wet_glass=True` adding micro-droplet bump mapping and vertical condensation drip noise.
   - **Chiaroscuro Noir Lighting & GPU Cycles OptiX Engine**: `setup_cinematic_lighting` calibrates world ambient down to $0.05$ with motivated $2700\text{K}$ desk spots and $5600\text{K}$ window rim spill. `render_viewport.py` supports GPU Cycles OptiX rendering (64 samples with OptiX denoiser) for photo-real presentation.
   - **Workstation & Seating Ergonomics Integrity**: Mandates that all tabletop equipment with active fronts, screens, or controls face toward the operator's seated action zone/chair. `validate_scene_integrity()` automatically checks for visitor seating collisions against desks and tables with a $\ge 0.5\text{m}$ clearance requirement.
   - **Automatic Action-Zone Coverage Cameras & Raycast Backdrop Analysis**: `finalize.py` generates cinematic coverage camera kits (`CAM_master_wide`, `CAM_master_reverse`, dirty/clean MCUs, OTS pairs, insert cameras) per declared action zone and computes raycast backdrop metadata, enriching companion JSON descriptors for seamless director pipeline integration.
   - **Wall Interval Exclusivity & WallRegistry Anti-Collision System**: Integrates `WallRegistry` and `register_wall_item` in `scene_lib.py`, automatically tracking 1D intervals and vertical spans along North, South, East, and West walls for all architectural elements (doors, acoustic baffles, wall art, corkboards, clocks, radiators) and perimeter furniture (bookshelves, filing cabinets). The scene integrity validator `validate_scene_integrity()` executes automatically on script runs and saves, surfacing any overlapping intervals or 3D bounding-box collisions as prominent warnings to prevent multi-phase clutter regressions.
   - **Electronic Device Texturing & Dynamic Backdrop Resolution**:
     - Automatically populates session `textures/` with required production assets (`rainy_city_backdrop.png`, `monitor_spectral_fft.png`).
   - **Data-Driven Catalog Querying & Dynamic Asset Resolution**:
     - `search_asset_catalog` in `tools.py` provides ranked multi-genre fuzzy search across all 16 catalog categories (seating, dinnerware, glassware, cutlery, lighting, electronics, storage, medical, etc.) with alias expansion, eliminating static hardcoded item maps.
     - Automatically populates session `textures/` with required production assets dynamically discovered from the catalog.
     - Upgraded `audio_mixer.glb` with dark brushed metal chassis, metallic jacks, rubber knobs, and illuminated LED meters to prevent untextured white renders.
     - Expanded `add_window_backdrop` texture search hierarchy across 5 directory levels, ensuring exterior backdrops (`rainy_city_backdrop.png`) bind with normalized UVs rather than falling back to procedural Voronoi noise.
     - Enhanced `query_asset_catalog` with stopword filtering, alias mapping, and ranked keyword scoring, eliminating primitive substitutions for multi-word spec items (e.g. ceramic coffee mugs, tactical speakerphones, mixing consoles).
     - Expanded `add_window_backdrop` texture search hierarchy across 5 directory levels, ensuring exterior backdrops bind with normalized UVs.
     - Parameterized fallback wall zone injection in `ensure_zone_empties_in_blend()` using dynamic room dimensions rather than static room bounds.
     - Fixed storage furniture child prop parenting by maintaining `matrix_parent_inverse` so shelf dressing items (books, binders, folders) rest flush inside storage furniture without world-space transform drift.
   - **7-Phase Progressive Refinement with Dedicated Realism Pass (Phase 3b)**:
     - Builds sets through `Phase 1a` (Shell & Major Assets), `Phase 1b` (Dressing Props), `Phase 2` (Secondary Architecture), `Phase 3` (Detailing & Lighting), `Phase 3b` (**Set Realism & Environmental Stratification**), `Phase 4` (Texture Synthesis & PBR), and `Phase 5` (Finalization & Export).
     - **Cinematic Realism & Geography**: Injects architectural micro-infrastructure (duplex outlets, switchplates, vents, radiators, snaking cords via `scene_lib.py`), secondary perimeter furniture (bookshelves, dressers, corner plants, standing lamps) to guarantee 360-degree background depth for all camera shots, active mid-task clutter, bespoke graphic ephemera, anti-catalog accretion, and organic symmetry jitter. Eliminates flat/solid-color backgrounds that cause downstream generative AI models to lose geographical consistency.
     - **Multimodal Realism Gate**: `verify_scene.py` independently verifies that micro-infrastructure is installed and background camera views feature depth layers rather than bare walls.
   - **3D Asset Library & Screenplay Prop Audit Tool (`blender/assets/`)**:
     - Pre-made 3D GLB asset repository used by Project Overlord (`query_asset_catalog` and `import_glb_asset`) to dress generated sets.
     - Screenplay prop audit CLI tool (`blender/assets/audit_script_props.py`) audits screenplay `.nss.md` files, extracts declared `$PROP` definitions and zone furniture fixtures, and tracks catalog coverage.
     - Target catalog expansion specification (`blender/assets/recommended_assets.json`) defines 58 prioritized reusable assets across 3 tiers (Tier 1 Core Essentials: notebooks, pens, pencils, legal pads, microphones, water carafes; Tier 2 Secondary Dressing: ledgers, briefcases, audio mixers, handcuffs; Tier 3 Atmospheric: ashtrays, lighters, call bells, lanterns).
     ```bash
     python3 blender/assets/audit_script_props.py
     ```

4. **CineNode Prompt Optimizer with Rule & Guide Hashing**:
   - `PromptOptimizer` computes SHA-256 disk cache keys that hash the active model guide markdown and CineNode system prompt instructions alongside the input prompt and context.
   - Any modifications to prompting guides or system instructions automatically invalidate stale prompt caches across runs.

5. **Multimodal Automated Triage Gate (`MultimodalTriageGate`)**:
   - Automated quality assurance evaluates generated frames using Blender ground truth **Depth AOV SSIM** (structural alignment) and **Face Feature Cosine Similarity** (identity drift detection).
   - Automatically determines triage actions: `accept`, `repair_face` (localized face inpainting), `repair_background` (spatial inpainting), or `retry_generation` with surgical prompt repairs.

6. **Multi-Track Stem Audio & Editorial Timelines**:
   - Broadcast standard 48kHz audio pipeline supporting dialogue offsets (`adelay`), room tone acoustic profiles, foley, and score cues.
   - Native multi-track timeline exports (`timeline.otio` and `timeline.fcpxml`) mapping Video (`V1`), Dialogue (`A1`), Room Tone (`A2`), Foley (`A3`), and Score (`A4`) for direct import into DaVinci Resolve and Final Cut Pro.

## 🛡️ Shots Governance Layer ("Greenlight")

The project includes an observational and governing layer called **Greenlight** to monitor pipeline spending, validate output against contract promises, and review storyboard layout before styling and motion rendering.

### Core Features

1. **Pre-Run Cost Forecasting**:
   Run the generator command with `--estimate` to output predicted cloud costs and estimated generation duration without triggering the actual models.

   ```bash
   npx tsx src/cli.ts generate -i scripts/store_golden.nss.md --estimate
   ```

2. **Budget Ledger (`ledger.jsonl`)**:
   Tracks action-by-action API spends (LLM tokens, image sizes, video seconds) with `--budget-cap <limit>` (in USD) and `--budget-mode <observe|warn|cap>`.

3. **Decision Audit Trail (`decisions.jsonl`)**:
   Captures all pipeline choices (fuzzy-matched slots, archetype selections, camera matching configurations, and prop fallback proxies).
   Use the `why` subcommand to query decisions for a run:

   ```bash
   npx tsx src/cli.ts why --movie-id <id> --scene 1
   ```

4. **Contract Gates (`gates.json`)**:
   Ensures technical and artistic alignment at phase boundaries:
   - **Pre-Phase Gates**: Verifies aspect ratios (e.g. 9:16 layout) and validates `no_ots` camera restrictions.
   - **Post-Render Gates**: Counts actor mannequin pixels using Blender's flat emission ID pass to confirm visibility.
   - **Post-Style Gates**: Checks styled base frames against average luminance bounds to flag blown-out or completely black renders.
   - **Post-Motion Gates**: Evaluates final video files via ffprobe for correct audio streams and target durations.

5. **Video Village & Director's Console**:
   The web board at `http://localhost:3000` is a fully interactive **Director's Console** that provides complete self-service pipeline controls to matching CLI parity, live progress monitoring, and storyboard approvals:

   ```bash
   # Starts the HTTP backend server
   npx tsx src/village/server.ts
   ```

   **Key Console Features**:
   - **Director's Command Bar**: Configure and launch pipeline jobs directly from the browser. Supports choosing screenplay scripts (`.nss.md`), auto-detecting paired metadata, choosing target execution phases (`Storyboard`, `Block + Render`, `Style`, `Motion`, `Full Pipeline`), selecting image/video models and resolutions, render engine, and styling palettes.
   - **Collapsible Defaults Panel**: Persists your preferred settings (default models, resolutions, mannequin-edit state, skip-ambient state, etc.) locally in `village_defaults.json` so they carry over between browser restarts.
   - **Resume & Manage Movie Projects**: Select and switch between any current or past Movie ID directories from a dropdown, instantly updating the Storyboard Viewport with previously generated 3D renders, keyframes, and video clips.
   - **Multi-Stage Shot Viewport**: Toggle seamlessly between pipeline stages for every shot using stage switcher buttons (`🤖 3D`, `🎨 Style`, `🎬 Motion`), allowing directors to inspect progress across 3D staging, AI keyframe styling, and final video generation.
   - **Targeted Per-Shot Regeneration**: Distinct shot action controls (`🎨 Style` for keyframe images, `🎥 Motion` for video clips, and `🔄 All` for full shot regeneration) enable precise iteration without re-running unnecessary pipeline phases.
   - **Instant Camera Coverage & Synchronized ID Passes**: Inspect all candidate camera angles in the coverage modal and switch camera perspectives instantly. The backend automatically syncs both the beauty render and its corresponding flat-emission mannequin ID pass (`id_pass.png`), ensuring downstream mannequin color matching remains accurate.
   - **Job History & Live Monitor**: Features a live logger showing chunk-by-chunk console output from background CLI scripts. Includes job control buttons (such as cancel) and badges for active and historical pipeline jobs (`✅ Completed`, `❌ Failed`, `⏳ Running`).

   **Headless / Non-Interactive Mode**:
   To disable storyboard approval pauses and run the generation pipeline completely unattended:
   - Pass the `--unattended` flag in the command:
     ```bash
     npx tsx src/cli.ts generate -i scripts/store_golden.nss.md --unattended
     ```
   - Alternatively, set `GOVERNANCE_REQUIRE_STORYBOARD_APPROVAL=false` in your `.env` file to globally disable approval pauses for both `generate` and `regenerate` commands.

---

## 📂 Project Structure

- `/src`: Core pipeline, providers, and utility logic.
- `/src/governance`: Governance budget ledger, decision logs, and contract gates.
- `/src/village`: HTML frontend assets and backend server for Video Village.
- `/comfy`: JSON workflow templates for ComfyUI.
- `/scripts`: Sample screenplay files and metadata.
- `/references`: Character sheets and environmental bibles.
- `/output`: Generated production assets and final movies.
- `/templates`: Blender scene archetypes and contracts.

---

_Shots – Professional Filmmaking, Powered by Local Intelligence._
