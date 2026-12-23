# Implementation Plan: LLM Provider and ContentParser (Phase 1)

## Phase 1: LLM Provider Infrastructure [checkpoint: 7ec6884]
- [x] Task: Define `LLMProvider` interface [d1a21f0]
    - [x] Create `src/types/providers.ts`
    - [x] Define interface with `generateObject` method
- [x] Task: Write failing tests for `GeminiProvider` [7b53b7b]
    - [x] Create `tests/gemini-provider.test.ts`
    - [x] Mock Gemini SDK and verify call parameters
- [x] Task: Implement `GeminiProvider` to pass tests [7b53b7b]
    - [x] Create `src/pipeline/providers/gemini-llm-provider.ts`
    - [x] Implement `@google/genai` integration with native JSON mode
- [x] Task: Conductor - User Manual Verification 'LLM Provider' (Protocol in workflow.md) [7ec6884]

## Phase 2: ContentParser Implementation [checkpoint: b6c8340]
- [x] Task: Integrate `fountain-js` into `ContentParser` [62de93c]
    - [x] Update `tests/content-parser.test.ts` to include metadata JSON in the test case
    - [x] Update `src/pipeline/content-parser.ts` to use `Fountain.parse(markdown, true)`
- [x] Task: Refine `ContentParser` prompts for hybrid data integration [62de93c]
    - [x] Update system instructions to explain how to merge Fountain tokens with `metadata.json`
    - [x] Ensure LLM preserves Character/Location IDs from the metadata
- [x] Task: Implement `ContentParser.parse(markdown, metadata)` logic [62de93c]
    - [x] Pass parsed tokens and metadata JSON to the `LLMProvider`
- [x] Task: Conductor - User Manual Verification 'ContentParser' (Protocol in workflow.md) [b6c8340]

## Phase 3: Orchestrator and CLI Integration [checkpoint: b6c8340]
- [x] Task: Update Orchestrator to handle optional metadata [e4c5406]
    - [x] Update `src/pipeline/orchestrator.ts` to accept optional `metadata` in `parseScript`
- [x] Task: Update CLI with `--metadata` flag [e4c5406]
    - [x] Update `src/cli.ts` to parse optional metadata JSON file
    - [x] Pass metadata to the Orchestrator
- [x] Task: Conductor - User Manual Verification 'Orchestrator Integration' (Protocol in workflow.md) [fa754ba]
