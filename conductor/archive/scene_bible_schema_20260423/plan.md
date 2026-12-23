# Implementation Plan: Scene Bible Schema & Validation Enhancements

## Phase 1: Schema Updates (Zod)
- [x] Task: Update `MovieDocumentSchema` to support Z-coordinates in `position` arrays for cameras, props, and characters. a32cf6d
    - [x] Write failing test for 3D coordinates.
    - [x] Update `MovieDocumentSchema` definition.
- [x] Task: Add `scene_bible.master_plate_ref` and `scene_bible.lighting` object definitions to the schema. a32cf6d
    - [x] Write failing test.
    - [x] Update schema to validate `key_direction`, `key_kelvin`, `fill_kelvin`, `contrast_ratio`, `palette`, and `film_emulation`.
- [x] Task: Update schema to support per-shot `derived` block (`subject_screen_direction`, `eyeline`) and `generation` metadata block (`seed`, `model`, `reference_images_used`, `prompt`). a32cf6d
    - [x] Write failing test.
    - [x] Update schema definition.
- [x] Task: Refactor Character state schema (`cast[].state` and `cast[].wardrobe`) and introduce `prop_state` field. a32cf6d
    - [x] Write failing test.
    - [x] Update schema definition.
- [x] Task: DRY up shot blocking data (ensure `room_dimensions` and static props are primarily at scene level; shot level contains only overrides/deltas). a32cf6d
    - [x] Write failing test.
    - [x] Update schema definition.
- [x] Task: Conductor - User Manual Verification 'Phase 1: Schema Updates (Zod)' (Protocol in workflow.md) a32cf6d

## Phase 2: Pipeline Validation Logic
- [x] Task: Implement 180-Degree Rule Validator. 9751c58
    - [x] Write failing test to check `axis_of_action.side_for_coverage` against `camera.position[0]` sign.
    - [x] Implement validation logic in the pipeline to throw a fatal error on violation.
- [x] Task: Implement FOV / Focal Length Consistency Check. 9751c58
    - [x] Write failing test.
    - [x] Implement validation logic to ensure consistency or derivation from a single source.
- [x] Task: Implement Derived Geometry Validation. 9751c58
    - [x] Write failing test for validating LLM-generated `subject_screen_direction` and `eyeline` against actual geometry.
    - [x] Implement validation logic.
- [x] Task: Conductor - User Manual Verification 'Phase 2: Pipeline Validation Logic' (Protocol in workflow.md) 9751c58

## Phase 3: LLM Generation Updates
- [x] Task: Update Qwen 27B Prompt Templates. 4c9b6e6
    - [x] Update the system prompt/instructions to instruct the LLM to generate `derived` fields, enriched `loc_tag` (with cardinal wall anchors), and the `lighting` block.
    - [x] Write test to mock LLM response and ensure parser handles new enriched format correctly.
- [x] Task: Conductor - User Manual Verification 'Phase 3: LLM Generation Updates' (Protocol in workflow.md) 4c9b6e6

## Phase 4: Workflow Integration
- [x] Task: Integrate `master_plate_ref` into the Image-to-Video Generation Workflow. 908b93c
    - [x] Update the pipeline to populate `master_plate_ref` after the first establishing shot is generated.
    - [x] Update generation functions to pass `master_plate_ref` as `image_1` into every other shot.
- [x] Task: Inject enriched `loc_tag` and `scene_bible.lighting` tokens into all shot generation prompts. 908b93c
    - [x] Write test ensuring these tokens are appended verbatim to image/video generation requests.
    - [x] Implement the prompt builder update.
- [x] Task: Conductor - User Manual Verification 'Phase 4: Workflow Integration' (Protocol in workflow.md) 908b93c
