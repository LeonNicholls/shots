# Implementation Plan: Shot Generation & Storyboard Mode (Phase 4)

## Phase 1: CLI & Vision QA Foundation [checkpoint: 1bbc023]
- [x] Task: Update CLI to support `--images-only` flag (b090034)
    - [x] Update `src/cli.ts`
- [x] Task: Implement `OllamaVisionProvider` (9479cbb)
    - [x] Create `src/pipeline/providers/ollama-vision-provider.ts`
    - [x] Implement image validation logic using Gemma via Ollama
- [x] Task: Write failing tests for Vision QA (9479cbb)
    - [x] Create `tests/vision-provider.test.ts`
- [x] Task: Conductor - User Manual Verification 'CLI & Vision QA' (Protocol in workflow.md) (9479cbb)

## Phase 2: ComfyUI Video Provider [checkpoint: b681fa4]
- [x] Task: Implement `ComfyVideoProvider` (a158ec3)
    - [x] Create `src/pipeline/providers/comfy-video-provider.ts`
    - [x] Integrate with `image_to_video_ltx.json`
- [x] Task: Write failing tests for `ComfyVideoProvider` (a158ec3)
    - [x] Create `tests/comfy-video-provider.test.ts`
- [x] Task: Conductor - User Manual Verification 'Video Provider' (Protocol in workflow.md) b681fa4

## Phase 3: Shot Orchestration & Storyboard Mode [checkpoint: 48fb680]
- [x] Task: Refactor `Orchestrator.generateShots` for consistency and style (1bbc023)
    - [x] Implement minimalist technical blocking style (monochrome, overhead) using `two_people_table_medium.png` reference
    - [x] Use global scene blocking map as reference for shot-specific blocking and environmental bibles
    - [x] Integrate prop reference generation and multi-modal usage with style consistency
    - [x] Implement character sheet generation using `character_sheet_template.jpg` reference
    - [x] Fix background selection to pick the nearest directional angle (wrap-around)
    - [x] Add logic to skip video if `imagesOnly` is true
    - [x] Integrate `VisionProvider` (Ollama) for automated QA check with a 3-attempt retry loop and feedback integration
    - [x] Integrate shot type reference images and descriptions for accurate staging
- [x] Task: Write failing tests for Shot Orchestration (1bbc023)
    - [x] Update `tests/orchestrator.test.ts`
- [x] Task: Conductor - User Manual Verification 'Shot Orchestration' (Protocol in workflow.md) 48fb680
