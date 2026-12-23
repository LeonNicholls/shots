# Implementation Plan: Improved Shot Blocking Diagrams

This plan transitions blocking diagram generation from a prompt-based image approach to a programmatic, data-driven approach using structured spatial JSON.

## Phase 1: Schema and Data Extraction
Goal: Update the movie document schema and LLM parsing logic to produce detailed spatial data.

- [x] Task: Update `MovieDocumentSchema` in `src/schemas/movie-document.ts` to include `blocking_data` for scenes and shots.
- [x] Task: Update `ContentParser` prompt in `src/pipeline/content-parser.ts` to implement Chain-of-Thought (CoT) spatial reasoning and output structured `blocking_data`.
- [x] Task: Write unit tests in `tests/content-parser.test.ts` to verify that `blocking_data` is correctly extracted and follows the new schema.
- [x] Task: Conductor - User Manual Verification 'Phase 1: Schema and Data Extraction' (Protocol in workflow.md)

## Phase 2: Programmatic Rendering Utility
Goal: Create a standalone utility to render blocking diagrams from JSON data.

- [x] Task: Research and select a Node.js library for SVG/Canvas rendering (e.g., `canvas` or `d3` with `jsdom`).
- [x] Task: Implement `BlockingRenderer` in `src/utils/blocking-renderer.ts` with support for characters, camera, FOV, and minimalist room layout.
- [x] Task: Write unit tests in `tests/blocking-renderer.test.ts` to verify rendering accuracy (e.g., correct number of cameras, actor positions).
- [x] Task: Conductor - User Manual Verification 'Phase 2: Programmatic Rendering Utility' (Protocol in workflow.md)

## Phase 3: Orchestrator Integration
Goal: Replace the image-based blocking generation in the orchestrator with the new programmatic renderer.

- [x] Task: Modify `Orchestrator` in `src/pipeline/orchestrator.ts` to use `BlockingRenderer` for scene and shot blocking.
- [x] Task: Update `Orchestrator` to handle the new `blocking_data` flow.
- [x] Task: Write integration tests in `tests/orchestrator.test.ts` to verify the end-to-end blocking generation flow.
- [x] Task: Conductor - User Manual Verification 'Phase 3: Orchestrator Integration' (Protocol in workflow.md)

## Phase 4: Validation and Refinement
Goal: Ensure the improved diagrams correctly guide the final frame generation.

- [x] Task: Update `VisionProvider` prompts to use the new technical diagrams more effectively for QA.
- [x] Task: Conduct a full pipeline test using a sample script (e.g., `scripts/Short.fountain`) and verify blocking accuracy.
- [x] Task: Refine rendering style based on output results (e.g., line weights, labels).
- [x] Task: Conductor - User Manual Verification 'Phase 4: Validation and Refinement' (Protocol in workflow.md)
