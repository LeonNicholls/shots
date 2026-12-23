# Implementation Plan: Improve Location Consistency with Wide-Shot References

## Phase 1: Setup and API Integration Updates [checkpoint: a416ef2]
- [x] Task: Remove Hero Master Plate Generation Logic (6a62d13)
    - [x] Write failing test for removed hero master plate dependencies
    - [x] Remove code related to standalone hero master plates
    - [x] Refactor and verify all existing tests pass
- [x] Task: Update Gemini API Client for Context/Sessions (76aa6e4)
    - [x] Write failing test for maintaining image generation session/context
    - [x] Implement context retention and passing logic for Nano Banana 2 API calls
    - [x] Add auto-retry logic for wide shot generation failures
- [x] Task: Conductor - User Manual Verification 'Phase 1: Setup and API Integration Updates' (Protocol in workflow.md)

## Phase 2: Scene Assembly Refactoring [checkpoint: 6bbaf1a]
- [x] Task: Implement Initial Wide Shot Generation (361356d)
    - [x] Write failing test for initial wide shot generation at start of scene
    - [x] Implement logic to generate the wide/establishing shot with characters
- [x] Task: Update Prompts for Supporting Shots (2f1eb00)
    - [x] Write failing test for prompt generation prioritizing lighting, blocking, and background
    - [x] Implement logic to base subsequent shots (OTS, close-ups) on the wide shot context
- [x] Task: Integration and E2E Testing (b9cf441)
    - [x] Write integration test verifying wide shot consistency across supporting shots
    - [x] Fix any logic errors to ensure full scene generation works as expected
- [x] Task: Conductor - User Manual Verification 'Phase 2: Scene Assembly Refactoring' (Protocol in workflow.md)

## Phase: Review Fixes
- [x] Task: Apply review suggestions (498ad70)