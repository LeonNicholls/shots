# Implementation Plan: Relational Blocking Schema

## Phase 1: Relational Schema & Validation [checkpoint: 1142eab]
- [x] Task: Define Zod/JSON Schema for Relational Blocking Data [52ae175]
    - [x] Write failing tests for Relational Blocking Schema validation rules (assets, snaps, enums, acyclic graphs).
    - [x] Implement schema definition and validation logic (in Python/TypeScript depending on usage).
- [x] Task: Conductor - User Manual Verification 'Phase 1: Relational Schema & Validation' (Protocol in workflow.md) [1142eab]

## Phase 2: Scene Builder Resolver Implementation [checkpoint: 0dc6908]
- [x] Task: Implement new Scene Builder Resolver (`scene_builder_v2.py`) [07c959e]
    - [x] Write failing tests for deterministic parsing and room/furniture dependency graph resolution.
    - [x] Implement core graph resolution and 3D offset mathematics relative to the anchored entity's local frame.
    - [x] Write failing tests for actor and hand-prop placement based on multi-actor grouping logic.
    - [x] Implement actor and hand-prop relational bindings.
    - [x] Write failing tests for shot frame calculations (cinematographic grammar to world coordinates).
    - [x] Implement camera placement and pointing logic.
- [x] Task: Conductor - User Manual Verification 'Phase 2: Scene Builder Resolver Implementation' (Protocol in workflow.md) [0dc6908]

## Phase 3: Legacy to Relational Converter [checkpoint: 9b0d4fd]
- [x] Task: Create `legacy_to_relational.py` bridge script [872d437]
    - [x] Write failing tests for converting legacy `movie_sequence.json` coordinate data to relational entities using heuristics.
    - [x] Implement coordinate-to-anchor mapping and reverse-geocoding of shot parameters.
- [x] Task: Conductor - User Manual Verification 'Phase 3: Legacy to Relational Converter' (Protocol in workflow.md) [9b0d4fd]

## Phase 4: Gemini Prompt Integration [checkpoint: 9e198e9]
- [x] Task: Update the Gemini Orchestrator generation prompt [c402e79]
    - [x] Write failing tests for prompt generation string building (verifying injection of snap-point manifest and schema spec).
    - [x] Implement updated few-shot examples and manifest injection logic.
    - [x] Implement structured error handling feedback loop (fix-it turns) for validation failures.
- [x] Task: Conductor - User Manual Verification 'Phase 4: Gemini Prompt Integration' (Protocol in workflow.md) [9e198e9]

## Phase 5: Deprecation of Legacy System [checkpoint: 6d57407]
- [x] Task: Remove legacy coordinate-mode code paths [249ca12]
    - [x] Remove legacy `scene_builder.py` coordinate fallbacks and auto-inject logic.
    - [x] Replace `scene_builder.py` invocations with `scene_builder_v2.py`.
- [x] Task: Conductor - User Manual Verification 'Phase 5: Deprecation of Legacy System' (Protocol in workflow.md) [6d57407]

## Phase: Review Fixes
- [x] Task: Apply review suggestions [cb629d7]
    - [x] Fix mock implementation error in orchestrator tests.
    - [x] Sync content-parser and integration tests with new relational prompts.
    - [x] Refine MovieShotSchema for backward compatibility with legacy tests.
    - [x] Add relational metadata to wide-shot-logic tests to satisfy new spatial check.