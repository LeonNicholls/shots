# Specification: Large Script Support (Chunking)

## Overview
This track implements a robust chunking and rate-limiting system for the `ContentParser` to handle large screenplay files. By processing the script in batches of scenes and utilizing a delay-based rate limiter, we ensure reliable processing while staying within AI API limits and maintaining narrative consistency.

## Functional Requirements
- **Scene-Based Token Grouping:** The `ContentParser` will use `fountain-js` tokens to divide the screenplay into logical scene units.
- **Batch Processing:**
    - Scenes will be grouped into batches of 3-5 scenes.
    - Each batch will be processed sequentially by the `LLMProvider`.
- **Rate Limiting System:**
    - Implement a `RateLimiter` utility providing configurable delays between requests.
    - Default delay for chunked operations: 2000ms.
    - Max retries: 3 with exponential backoff.
- **Incremental Aggregation:** Resulting `MovieShot` and `MovieScene` objects from each batch will be merged into a single `MovieSequence`.
- **Final Refinement Pass:** After all chunks are merged, a final LLM pass will be performed on the aggregated JSON to ensure Character/Location ID consistency and smooth narrative transitions.

## Non-Functional Requirements
- **Fault Tolerance:** Gracefully handle individual chunk failures by logging and continuing or retrying.
- **Observability:** Provide clear console progress logs (e.g., "🎬 Processing chunk 3/10 (Scenes 12-15)...").
- **Performance:** Maintain a balance between batch size and context window limits to avoid truncation.

## Acceptance Criteria
- [ ] `ContentParser` successfully processes a 50+ page screenplay without timing out or hitting rate limits.
- [ ] Progression logs show accurate chunk counts and scene ranges.
- [ ] The final `MovieSequence` contains all scenes from the original script in the correct order.
- [ ] Final refinement pass successfully corrects any ID mismatches or broken shot-sequences.

## Out of Scope
- Support for formats other than Fountain Markdown.
- Real-time parallel processing (logic will be sequential to simplify rate management).
