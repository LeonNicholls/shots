# Specification: CineNode 3D Mode

## 1. Overview
**3D Mode** is a new pipeline path within CineNode AI that uses Blender as a 3D blocking proxy and Nano Banana 2 (Gemini 3 Flash Image) for photoreal styling. It replaces the 2D blocking step with a deterministic Blender scene compiled from `movie_sequence.json`, exports structural conditioning passes per shot, and routes those bundles to generative models to create consistent cinematic shots. For motion, it defaults to the existing local LTX-Video pipeline, with Veo 3.1 support available via an optional command-line flag.

## 2. Functional Requirements

### 2.1 Phase 1 — 3D Blocking
- The compiler MUST consume `movie_sequence.json` and build a room, placing walls, humanoids, and props based on JSON data.
- The compiler MUST place a Blender camera per shot, using FOV, focal length, aperture, yaw, pitch, and roll data.
- **Pose Retrieval:** OpenPose data MUST be applied to the humanoid armature using a **Semantic String Match** (auto-mapping exact `posture` strings to specific files).
- The compiler MUST be deterministic (same JSON + seed = identical output) and run headless on the RTX 4090.

### 2.2 Phase 2 — Structural Rendering
- The system MUST render specific conditioning passes per shot:
  - **Beauty Pass:** (Required) Low-sample Cycles render.
  - **Depth Pass:** (Required) Linear depth, 16-bit.
  - **Masks:** Per-entity masks for characters and props.
- All passes MUST share the same camera framing and resolution.
- Target render time ≤ 30s per shot.

### 2.3 Phase 3 — Photoreal Styling (Nano Banana 2)
- For each shot, the stylist MUST construct a multi-image prompt to Nano Banana 2 using the Beauty Pass, Depth Pass, character references, prop references, and the prior styled still.
- **Identity Lock Chain:** The system MUST process shots in **JSON Order** to establish canonical character appearance. Subsequent shots receive the previous styled still as an additional reference.
- **Empty Shots:** For shots with no characters in frame (e.g., inserts), the system MUST automatically detect this via masks and skip character references.
- Caching MUST be implemented based on the hash of inputs.

### 2.4 Phase 4 — Motion (LTX Local Default / Veo 3.1 Optional)
- By default, the system MUST pass the styled still from Nano Banana 2 back into the existing local **LTX-Video** pipeline (via ComfyUI) to generate motion, saving costs.
- **Optional Veo 3.1 Path:** If the `--shot-pipeline gemini-veo` flag is provided, the system MUST build a Veo 3.1 image-to-video request starting with the styled still, using target duration, camera movement, visual details, and dialogue.

### 2.5 CLI Integration
- Extend existing CLI with:
  - `--blocking-mode <2d|3d>` (default: `2d`)
  - `--shot-pipeline <comfy|gemini-veo>` (default: `comfy`, which routes the 3D styled still to LTX)
  - `--phases <list>` (comma-separated subset of `block,render,style,motion`)
  - `--gemini-image-model <id>`
  - `--veo-model <id>`
  - `--seed <int>`

## 3. Non-Functional Requirements
- **Determinism:** Same JSON + seeds = identical Blender renders and prompts.
- **Performance:** Target wallclock ≤ 25 mins end-to-end on RTX 4090 for a 13-shot scene.
- **Resumability:** Crash mid-scene → restart → only unfinished shots run.
- **No Regressions:** Existing ComfyUI/LTX path MUST continue to work unchanged.

## 4. Acceptance Criteria
- Running the full 3D pipeline on the example scene produces all styled stills and video clips seamlessly using the local LTX motion pipeline.
- Facial identity and prop placement are consistent across all shots.
- Camera framing matches the JSON specifications.
- Existing CI fixtures pass with zero diff when 3D Mode flags are omitted.

## 5. Out of Scope (v1)
- Multi-scene sequencing or color matching across scenes.
- Realtime feedback in the Blender GUI.
- Web UI (CLI + Genkit dev UI only).
- Replacing the existing 2D blocking-diagram feature.