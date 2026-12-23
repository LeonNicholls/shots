# Implementation Plan: Improved Scene Consistency Strategy

## Phase 1: Scene Bible Schema & Data Structures [checkpoint: 683ed03]
- [x] Task: Define JSON schema for Scene Bible (e3eb8e9)
    - [x] Write failing tests for Scene Bible schema validation
    - [x] Implement schema definition using Zod
- [x] Task: Update `movie_sequence.json` parsing (2769bcc)
    - [x] Write failing tests for parsing the embedded Scene Bible
    - [x] Update parser logic to extract Scene Bible data
- [x] Task: Conductor - User Manual Verification 'Scene Bible Schema & Data Structures' (Protocol in workflow.md) (683ed03)

## Phase 2: Nano Banana Pro Integration Updates [checkpoint: e3342c6]
- [x] Task: Update Gemini/Nano Banana API client (3f1cf7a)
    - [x] Write failing tests for multi-image reference payloads
    - [x] Update API client to accept and format multiple images (e.g., `image_1` for location, `image_2` for character)
- [x] Task: Conductor - User Manual Verification 'Nano Banana Pro Integration Updates' (Protocol in workflow.md) (e3342c6)

## Phase 3: Prompt Compilation & Continuity Logic [checkpoint: 1f0c91f]
- [x] Task: Implement Spatial & Continuity Logic (fbf4c92)
    - [x] Write failing tests for deriving screen direction and eyelines based on absolute camera pose
    - [x] Implement camera and blocking derivation logic
- [x] Task: Update LLM prompt compilation (3ac42b7)
    - [x] Write failing tests for strict `[LOC tag]` enforcement and fixed continuity block injection
    - [x] Update prompt generator to construct complete "Shot Cards"
- [x] Task: Conductor - User Manual Verification 'Prompt Compilation & Continuity Logic' (Protocol in workflow.md) (1f0c91f)

## Phase 4: Pre-Production Asset Phase [checkpoint: d0909d9]
- [x] Task: Create Dedicated Pre-Production Pipeline Step (c470d2a)
    - [x] Write failing tests for the batch generation sequence of hero plates and character sheets
    - [x] Implement the new execution phase to run prior to sequential shot rendering
- [x] Task: Conductor - User Manual Verification 'Pre-Production Asset Phase' (Protocol in workflow.md) (d0909d9)