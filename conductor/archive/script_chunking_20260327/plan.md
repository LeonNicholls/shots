# Implementation Plan: Large Script Support (Chunking)

## Phase 1: Rate Limiter Utility [checkpoint: 9f41386]
- [x] Task: Write failing tests for `RateLimiter` [4173bcd]
    - [x] Create `tests/rate-limiter.test.ts`
    - [x] Verify delay and retry logic
- [x] Task: Implement `RateLimiter` utility [4173bcd]
    - [x] Create `src/utils/rate-limiter.ts`
    - [x] Implement `executeWithRateLimit` method with configurable delay and retry
- [x] Task: Conductor - User Manual Verification 'Rate Limiter' (Protocol in workflow.md) [9f41386]

## Phase 2: Token Grouping and Batching [checkpoint: a1f244b]
- [x] Task: Write failing tests for token grouping [e33602a]
    - [x] Update `tests/content-parser.test.ts` with grouping scenarios
- [x] Task: Implement `groupTokensByScene` in `ContentParser` [e333602a]
    - [x] Create private method to identify `scene_heading` and group subsequent tokens
- [x] Task: Implement batching logic [e33602a]
    - [x] Logic to group 3-5 scenes into a single processing chunk
- [x] Task: Conductor - User Manual Verification 'Batching Logic' (Protocol in workflow.md) [a1f244b]

## Phase 3: Chunked Processing and Aggregation
- [x] Task: Refactor `ContentParser.parse` for chunking [1cca22e]
    - [x] Iterate through batches sequentially
    - [x] Use `RateLimiter` between batch calls
    - [x] Merge `scenes` arrays into the final sequence
- [x] Task: Implement `refineSequence` pass [1cca22e]
    - [x] Add a final LLM call to clean up ID consistency and transitions
- [x] Task: Write integration test for large script processing [c305b8a]
    - [x] Test with a multi-scene Fountain script and verify full aggregation
- [x] Task: Conductor - User Manual Verification 'Chunked Processing' (Protocol in workflow.md) [1907110]
