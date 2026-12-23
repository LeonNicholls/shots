# Implementation Plan: MovieDocumentSchema and Orchestrator Shell

## Phase 1: Core Schemas [checkpoint: d9196ef]
- [x] Task: Write failing tests for MovieDocumentSchema [540bc23]
    - [x] Create `tests/movie-document.test.ts`
    - [x] Write tests validating correct and incorrect MovieSequence JSON objects
- [x] Task: Implement Zod MovieDocumentSchema to pass tests [540bc23]
    - [x] Create `src/schemas/movie-document.ts`
    - [x] Define `CinematicCameraSchema`, `DialogueSchema`, `MovieShotSchema`, `MovieSequenceSchema`
- [x] Task: Conductor - User Manual Verification 'Core Schemas' (Protocol in workflow.md) [d9196ef]

## Phase 2: Orchestrator Shell [checkpoint: 6a66601]
- [x] Task: Write failing tests for Orchestrator skeleton [0ce93f6]
    - [x] Create `tests/orchestrator.test.ts`
    - [x] Write tests verifying that all 5 phase methods exist and return expected types
- [x] Task: Implement skeleton Orchestrator class to pass tests [0ce93f6]
    - [x] Create `src/pipeline/orchestrator.ts`
    - [x] Define skeleton methods for each phase with basic logging and VRAM placeholders
- [x] Task: Conductor - User Manual Verification 'Orchestrator Shell' (Protocol in workflow.md) [6a66601]

## Phase 3: CLI Foundation [checkpoint: cdf9295]
- [x] Task: Write failing tests for CLI generate command [3e3112b]
    - [x] Create `tests/cli.test.ts`
    - [x] Write tests for the `generate` command with valid and invalid input flags
- [x] Task: Implement basic CLI generate command to pass tests [3e3112b]
    - [x] Update `src/cli.ts` (or create it) to include the `generate` command using `commander`
    - [x] Connect CLI command to the `Orchestrator` pipeline
- [x] Task: Conductor - User Manual Verification 'CLI Foundation' (Protocol in workflow.md) [cdf9295]

## Phase: Review Fixes
- [x] Task: Apply review suggestions [c976285]
