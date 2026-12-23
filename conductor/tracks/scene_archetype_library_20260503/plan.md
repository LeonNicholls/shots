# Implementation Plan: Scene Archetype Library

## Phase 1: Generator Utility Refactor [checkpoint: 1a73013]
- [x] Task: Create `blender/archetype_generator.py` by refactoring `scene_builder_v2.py`. [de0f028]
- [x] Task: Test `archetype_generator.py` by generating a seed for `restaurant_2p_table`. [de0f028]
- [x] Task: Conductor - User Manual Verification 'Generator Utility Refactor' (Protocol in workflow.md) [1a73013]

## Phase 2: Template Catalog Infrastructure & Tooling [checkpoint: f29178f]
- [x] Task: Create `./templates/` directory structure. [2d8b2ee]
- [x] Task: Create `blender/serialize_template.py` helper script. [2d8b2ee]
- [x] Task: Define the initial `restaurant_2p_table` template schema. [2d8b2ee]
- [x] Task: Conductor - User Manual Verification 'Template Catalog Infrastructure & Tooling' (Protocol in workflow.md) [f29178f]

## Phase 3: Reference Renderer Script
- [x] Task: Create `blender/render_scene.py` script. [c3d9dbc]
- [x] Task: Conductor - User Manual Verification 'Reference Renderer Script' (Protocol in workflow.md) [checkpoint: c3d9dbc]

## Phase 4: Matcher Integration (Node.js)
- [x] Task: Create or update TypeScript schema for the new Scene Binding JSON structure. [18f2a77]
- [x] Task: Implement `TemplateCatalog` reader in Node.js to load available `template.json` files from `./templates/`. [18f2a77]
- [x] Task: Create Gemini API integration for Archetype Matching. [18f2a77]
- [x] Task: Implement Matcher fallback logic. [3e4066b]
- [x] Task: Conductor - User Manual Verification 'Matcher Integration (Node.js)' (Protocol in workflow.md) [checkpoint: 3e4066b]

## Phase 5: Pipeline Orchestration
- [x] Task: Update the main pipeline orchestrator to use the new Archetype workflow. [3e4066b]
- [x] Task: Ensure downstream tasks (Nano Banana / Veo) correctly receive the output references and `description_override` metadata. [3e4066b]
- [x] Task: Integration testing with `movie_sequence.json` on `SCENE_01`. [3e4066b]
- [x] Task: Conductor - User Manual Verification 'Pipeline Orchestration' (Protocol in workflow.md) [checkpoint: 3e4066b]