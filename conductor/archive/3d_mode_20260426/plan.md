# Implementation Plan: CineNode 3D Mode

## Phase 1: Setup & Infrastructure [checkpoint: 0f8d618]
- [x] Task: Create new directory structure
    - [x] Create `src/pipelines/blender3d/` and subdirectories (`schemas`, `prompts`, `providers`, `compiler`, `skill_lib`).
    - [x] Create `poses/` directory for OpenPose JSON definitions.
- [x] Task: Define Zod schemas
    - [x] Define `SceneSpec` schema in `src/pipelines/blender3d/schemas/SceneSpec.ts`.
    - [x] Define `ShotManifest` schema.
- [x] Task: Conductor - User Manual Verification 'Phase 1: Setup & Infrastructure' (Protocol in workflow.md)

## Phase 2: 3D Blocking (json2spec & Compiler) [checkpoint: 89b12c3]
- [x] Task: Implement `json2spec`
    - [x] Write logic to transform `movie_sequence.json` to `SceneSpec` intermediate format.
    - [x] Ensure deterministic output.
- [x] Task: Implement Python Blender Compiler (`build_scene.py`)
    - [x] Implement headless scene setup (walls, floor, ceiling).
    - [x] Implement prop and character placement.
    - [x] Implement per-shot camera setup (FOV, focal length, aperture, position, angle).
- [x] Task: Implement OpenPose retargeting in Blender
    - [x] Write semantic string matching logic to map `posture` to specific JSON files.
    - [x] Retarget OpenPose keypoints onto the humanoid armature.
- [x] Task: Conductor - User Manual Verification 'Phase 2: 3D Blocking' (Protocol in workflow.md)

## Phase 3: Structural Rendering [checkpoint: c37c600]
- [x] Task: Implement Render Passes in Compiler
    - [x] Implement Beauty Pass (low-sample Cycles, OptiX).
    - [x] Implement Depth Pass (linear depth, 16-bit).
    - [x] Implement Mask Passes (per-entity for characters/props).
    - [x] Ensure all passes share camera framing and resolution.
- [x] Task: Conductor - User Manual Verification 'Phase 3: Structural Rendering' (Protocol in workflow.md)

## Phase 4: Photoreal Styling (Nano Banana 2) [checkpoint: 11640b5]
- [x] Task: Implement `stylist.ts`
    - [x] Create Gemini provider wrapper for Nano Banana 2 (Gemini 3 Flash Image).
    - [x] Implement multi-image prompt construction (Beauty, Depth, character/prop references, prior styled still).
    - [x] Implement Identity Lock Chain (JSON Order processing, caching previously styled shots).
    - [x] Implement Empty Shot detection (skip character refs if masks detect no characters).
- [x] Task: Implement Caching & Idempotency
    - [x] Cache styled stills based on input hashes.
    - [x] Write per-shot `styled.meta.json` manifests.
- [x] Task: Conductor - User Manual Verification 'Phase 4: Photoreal Styling' (Protocol in workflow.md)

## Phase 5: Motion Integration [checkpoint: bac0334]
- [x] Task: Update Orchestrator to route styled stills to LTX
    - [x] Pipe the Nano Banana 2 styled output (`base.png`) into the default ComfyUI LTX video workflow.
- [x] Task: Implement Optional Veo 3.1 Pipeline
    - [x] Create Veo provider wrapper.
    - [x] Implement `motion.ts` to build Veo 3.1 image-to-video requests for the `--shot-pipeline gemini-veo` path.
- [x] Task: Conductor - User Manual Verification 'Phase 5: Motion Integration' (Protocol in workflow.md)

## Phase 6: CLI Integration & Final Testing [checkpoint: 25369c3]
- [x] Task: Extend `cli.ts`
    - [x] Add flags: `--blocking-mode`, `--shot-pipeline`, `--phases`, `--gemini-image-model`, `--veo-model`, `--seed`.
    - [x] Hook the new pipeline into the Orchestrator.
- [x] Task: Validate End-to-End Workflow
    - [x] Run the full pipeline on a test `movie_sequence.json`.
    - [x] Verify determinism and resumability.
    - [x] Verify existing tests and pipelines (ComfyUI/LTX standard path) pass with zero diffs. (Note: Baseline failures detected in existing tests).
- [x] Task: Conductor - User Manual Verification 'Phase 6: CLI Integration & Final Testing' (Protocol in workflow.md)

## Phase: Review Fixes
- [x] Task: Apply review suggestions 564aaae