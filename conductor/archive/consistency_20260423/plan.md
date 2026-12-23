# Implementation Plan: Consistency Strategy with Contextual Image Generation

## Phase 1: Setup and GenAI Provider Integration [checkpoint: e5800fb]

- [x] Task: Create `GeminiImageProvider` class skeleton and failing unit tests (TDD: Red Phase). b261ea2
- [x] Task: Implement `GeminiImageProvider` using the `@google/genai` SDK and `gemini-3.1-flash-image` model for single image generation (TDD: Green Phase). b261ea2
- [x] Task: Conductor - User Manual Verification 'Setup and GenAI Provider Integration' (Protocol in workflow.md) e5800fb

## Phase 2: Shared Context Orchestration & Prompting Strategy [checkpoint: e5800fb]

- [x] Task: Write failing tests for contextual image generation and prompt construction. b261ea2
- [x] Task: Implement context management in `GeminiImageProvider` to pass previous image outputs as contextual anchors. b261ea2
- [x] Task: Implement the reusable renderer prompting strategy, incorporating the "Fixed Continuity Block" and "Shot Deltas". b261ea2
- [x] Task: Conductor - User Manual Verification 'Shared Context Orchestration & Prompting Strategy' (Protocol in workflow.md) e5800fb

## Phase 3: Automated Acceptance Testing [checkpoint: 9c122ba]

- [x] Task: Write failing tests for LLM-based acceptance criteria validation of generated images. 9c122ba
- [x] Task: Implement the validation step inside `GeminiImageProvider` to evaluate each shot against continuity requirements before finalizing it. 9c122ba
- [x] Task: Conductor - User Manual Verification 'Automated Acceptance Testing' (Protocol in workflow.md) 9c122ba

## Phase 4: Pipeline Orchestration Update [checkpoint: 432b0f3]

- [x] Task: Write failing tests for the sequential shot generation logic acting as an optional Cloud Mode provider. 432b0f3
- [x] Task: Update the main sequence pipeline script to utilize the new `GeminiImageProvider` for a full scene's shots in a single, continuous run. 432b0f3
- [x] Task: Conductor - User Manual Verification 'Pipeline Orchestration Update' (Protocol in workflow.md) 432b0f3

## Phase: Review Fixes

- [x] Task: Apply review suggestions 6333f64
- [x] Task: Fix cinematic violations bug in parser with retry logic 6347b2e
