# Product Requirements Document (PRD): Shots – Local Cinematic Studio

## 1. Executive Summary

**Project Name:** Shots (Working Title)
**Objective:** To build a 100% locally-hosted, Node.js-based generative AI pipeline that translates story scripts into cohesive, shot-by-shot cinematic movies.
**Value Proposition:** By running entirely locally on an NVIDIA RTX 4090 (24GB VRAM) using Ollama and ComfyUI, CineNode eliminates cloud API costs while providing granular, director-level control over character consistency, spatial geometry, cinematography, and audio design. It evolves the current "faceless video" codebase into a strict, narrative filmmaking engine.

---

## 2. Technical Stack & Architecture

- **Orchestration Layer:** Node.js (TypeScript), `commander` (CLI), `zod` (schema validation), `execa` (FFmpeg wrapper).
- **LLM Reasoner (The "Director"):** Ollama running `qwen4:35b-a3b-q4_K_M`. Handles script breakdown, JSON schema generation, staging logic, and precise cinematic prompt engineering. _(Note: Must parse and strip the `<Thinking Process>...done thinking.` blocks)._
- **Vision QA Engine (The "Script Supervisor"):** Ollama running `moondream`. Used for visual Quality Assurance (QA) on generated base frames to ensure continuity before rendering expensive video.
- **Media Generation (The "Crew"):** ComfyUI via Local API (`ComfyClient`).
  - _Video:_ LTX-Video model (`image_to_video_ltx.json`). Preferred over Wan2.2 for speed and fidelity.
  - _Image:_ FLUX or SDXL (`text_to_image.json`) for base frames, character sheets, and environments.
  - _Audio/Speech:_ Local TTS nodes supporting reference audio (`text_to_speech.json`).
  - _Music:_ Local AudioCraft/MusicGen nodes (`text_to_music.json`).

---

## 3. Core Features & Cinematic Solutions

To transition from abstract AI video generation to strict filmmaking, CineNode implements a robust "Pre-Production DNA" system.

### 3.1 Consistent Characters (Character DNA)

- **The Challenge:** AI characters morph wildly between shots.
- **The Solution:** Before generating scene footage, the Orchestrator prompts the image model to generate a simplified **Character Reference Sheet** (3 panels: full-body front, full-body back, and head close-up on a neutral grey background) based on a strict Character DNA string (Name, Age, Traits, Clothing, Unique Identifier).
- **Implementation:** For every shot featuring the character, this reference sheet is fed into ComfyUI (via IPAdapter or image inputs), and the text prompt reinforces the exact physical traits.

### 3.2 Consistent Locations (Spatial DNA)

- **The Challenge:** Rooms change layout and lighting when the camera angle changes.
- **The Solution:** The system generates an **Environmental Bible**—a 4K Rectilinear Wide Master Shot of the location or a 6-panel Architectural Orthographic Sheet.
- **Implementation:** An "Anchor Element" (e.g., _the green marble fireplace_) is defined by the LLM and injected into the text prompt of _every shot_ within that location to maintain continuous spatial orientation.

### 3.3 Staging, Blocking & Geometry Maps

- **The Challenge:** Characters swap positions; screen direction (the 180-degree rule) is broken.
- **The Solution:** The LLM assigns a "Situational Setup" to the scene (e.g., _Table Scene_, _Walk and Talk_, _Confined Space_). Based on this, it generates a **Spatial Reference Diagram**—a minimalist 2D top-down plan view outlining character positions, gaze arrows, and the camera's Field of View (FOV).
- **Implementation:** This geometric map guides the base image generation composition.

### 3.4 Cinematography Control

Shot prompts are constructed using strict cinematic vocabulary injected by the LLM:

- **Shot Types:** `Extreme wide shot`, `Over-the-shoulder (OTS)`, `Two-shot`, `Macro closeup`.
- **Focal Lengths:** `14mm` (Action Wide), `35mm` (Standard), `50mm` (Compressed Portrait).
- **Apertures:** `f/1.4` (Dreamy bokeh/Subject isolation), `f/4` (Standard), `f/11` (Deep focus).
- **Camera Movements:** `Slow dolly in`, `Whip pan`, `Orbit 180`, `Rack focus`.

### 3.5 Extending Videos

- **The Challenge:** LTX-Video generates short clips optimally, but cinematic shots often require longer, continuous takes.
- **The Solution:** Auto-Regressive Frame Chaining.
  1. ComfyUI generates the initial clip.
  2. Node.js uses FFmpeg to extract the **exact last frame** of that clip.
  3. The Orchestrator passes this frame back into `image_to_video_ltx.json` as `inputs.image` (Node 269), maintaining the identical motion prompt.
  4. FFmpeg concatenates the clips seamlessly.

### 3.6 Audio Production

- **Custom Voices:** Characters are assigned a reference `.wav` file on disk. The `ComfyNarrationProvider` passes this file path into the `text_to_speech.json` workflow for zero-shot voice cloning.
- **Sound Effects (SFX):** A local SFX library maps LLM-selected SFX (e.g., "creaking_chair") to audio files. Node.js layers these into the FFmpeg assembly with specific `offset_seconds`.
- **Music:** The LLM maps the scene's emotional beat to precise genre prompts (e.g., `115 BPM upbeat modern pop...`, `90 BPM retro synthwave...`) and passes them to `text_to_music.json`.

---

## 4. Enhanced Data Models (Zod Schemas)

The codebase's existing `SceneDocumentSchema` must be upgraded to a highly cinematic `MovieDocumentSchema`.

```typescript
import { z } from "zod";

export const CinematicCameraSchema = z.object({
  shot_type: z.string(), // e.g., "Medium Close-up", "Over-the-shoulder"
  focal_length: z.string(), // e.g., "50mm"
  aperture: z.string(), // e.g., "f/1.4"
  camera_movement: z.string(), // e.g., "Slow Dolly In", "Static"
  angle: z.string(), // e.g., "Slight Low Angle"
});

export const DialogueSchema = z.object({
  speaker_id: z.string(),
  text: z.string(),
  emotion: z.string(),
  timing_trigger: z.string().optional(), // e.g., "After leaning back"
});

export const MovieShotSchema = z.object({
  shot_id: z.string(),
  shot_type: z.string(), // e.g., "Medium Close-up", "Over-the-shoulder", "INSERT"
  visual_details: z.string(),
  cinematic_look: z.string(), // e.g., "Film Noir, chiaroscuro, high contrast"
  camera: CinematicCameraSchema,
  subject: z.string(), // Primary subject (Actor or Prop ID)
  secondary_subject: z.string().optional(),
  target_anchor: z.string().optional(), // Required for INSERT: e.g. "envelope_1.top"
  dialogue_anchor: z.string().optional(), // For INSERT/POV: pin camera angle to an actor
  blocking_anchor: z.string(), // e.g., "The green lamp"
  dialogue: DialogueSchema.optional(),
  target_duration_seconds: z.number().positive(),
  sound_effects: z
    .array(z.object({ filename: z.string(), offset_seconds: z.number() }))
    .optional(),
});

export const MovieSequenceSchema = z.object({
  movie_id: z.string().uuid(),
  metadata: z.object({ title: z.string(), global_style: z.string() }),
  characters: z.array(
    z.object({
      id: z.string(),
      dna_prompt: z.string(),
      voice_ref_wav: z.string(),
    }),
  ),
  locations: z.array(z.object({ id: z.string(), location_prompt: z.string() })),
  scenes: z.array(
    z.object({
      scene_id: z.string(),
      location_id: z.string(),
      situational_setup: z.string(), // e.g., "Table Scene"
      music_cue: z.string().optional(),
      shots: z.array(MovieShotSchema),
    }),
  ),
});
```

---

## 5. Pipeline Execution Workflow

The `Orchestrator.ts` will progress through 5 sequential phases to manage memory effectively:

### Phase 1: Script Parsing & Breakdown (Ollama `qwen4:35b-a3b-q4_K_M`)

1. **Input:** User provides a screenplay markdown file.
2. **Parsing:** The `ContentParser` prompts Qwen to act as a Director. Qwen outputs JSON conforming to `MovieSequenceSchema`. Node.js parses the response, extracting the final JSON appended after the `...done thinking.` syntax.

### Phase 2: Pre-Production (The "Asset Vault")

1. **Character Vault:** Node.js triggers ComfyUI to generate Character Reference Sheets based on the `characters` array.
2. **Location Vault:** Node.js triggers ComfyUI to generate the Rectilinear Wide Master Shot environmental maps.
3. **Blocking Maps:** Qwen3.5 generates text descriptions for the 2D Top-Down Spatial Reference Guides.

### Phase 3: Audio Generation

1. **Dialogue Tracks:** Generate the dialogue `.wav` files via ComfyUI TTS.
2. **Timing Lock:** Node.js calculates the exact duration of each audio file to lock the `target_duration_seconds` for the video generation phase, ensuring perfect lip-sync pacing.

### Phase 4: Shot Generation (The "Shoot")

For each shot in the sequence:

1. **Base Frame (`text_to_image.json`):** Generate the initial static `.png`. The prompt is dynamically assembled by combining Visual Action, Cinematography, and DNA references.
2. **Vision QA (`moondream`):** Node.js sends the `.png` to `moondream` asking: _"Does this image show [Anchor Element] and [Character]?"_ If false, regenerate up to 3 times to save wasted video render time.
3. **Video Generation (`image_to_video_ltx.json`):** Pass the validated `.png` and the camera motion prompt to LTX. Execute the **Video Extension Loop** if the shot duration requires it.

### Phase 5: Post-Production (The "Edit")

1. **Music Generation:** Generate the specific genre track via `text_to_music.json`.
2. **Assembly (`Assembler.ts`):** FFmpeg concatenates the LTX clips, aligns the TTS `.wav` files, applies audio ducking to the background music when dialogue is active, and places SFX at specific millisecond offsets.

---

## 6. Hardware Constraints & VRAM Management

Running `qwen4:35b-a3b-q4_K_M` (~16GB VRAM at 4-bit) alongside ComfyUI rendering LTX video will cause Out-of-Memory (OOM) errors on a single 24GB RTX 4090.

- **The VRAM Solution:** The Orchestrator must strictly sequence tasks.
  1. **Text Phase:** Boot Ollama. Run all script parsing and prompt generation. Automatically stop/unload the Qwen model.
  2. **Generation Phase:** Boot ComfyUI. Generate all Character Sheets, Base Frames, Audio, and Video.
  3. **QA Phase:** `moondream` is small enough (~2GB) to reside in VRAM alongside ComfyUI, allowing real-time QA without unloading ComfyUI models.
