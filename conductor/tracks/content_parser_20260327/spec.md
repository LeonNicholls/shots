# Specification: LLM Provider and ContentParser (Phase 1)

## Overview
This track involves implementing the first phase of the CineNode AI pipeline: **Script Parsing & Breakdown**. We will transition to a more robust, data-driven architecture that uses `fountain-js` for local script parsing and supports a separate `metadata.json` for Character DNA and Environmental Bibles.

## Functional Requirements
- **LLM Provider Interface:** Define a generic `LLMProvider` interface to decouple the parser from specific AI backends.
- **Gemini Implementation:** Create `GeminiProvider` using `@google/genai` with recursive JSON deep-parsing.
- **Fountain Integration:** Use `fountain-js` to pre-parse screenplays into structured tokens before sending to the LLM.
- **Metadata Support:** Support an optional `metadata.json` input containing:
    - `characters`: Array of { id, dna_prompt, voice_ref_wav }.
    - `locations`: Array of { id, bible_prompt }.
- **Cinematic Content Parsing:** The `ContentParser` will combine the parsed tokens and metadata to generate a complete `MovieSequence`:
    - **Scene Breakdown:** Map Fountain scenes to `MovieSequenceSchema` scenes.
    - **Shot Mapping:** LLM determines shots, camera properties, and timing based on script action and dialogue.
    - **Asset Integration:** Ensure Character DNA and Location Bibles from metadata are correctly referenced.

## Non-Functional Requirements
- **Schema Validation:** Strict Zod validation against `MovieSequenceSchema`.
- **Robustness:** Recursive deep-parsing of LLM responses to handle stringified nested objects.
- **Deterministic IDs:** Character and Location IDs in scenes must strictly match the provided metadata IDs.

## Acceptance Criteria
- [ ] `fountain-js` successfully extracts tokens from a Fountain screenplay.
- [ ] `ContentParser` accepts both script and metadata, producing a validated `MovieSequence`.
- [ ] CLI supports `--input` (script) and `--metadata` flags.
- [ ] Integration tests verify that Character DNA from metadata is preserved in the final output.

## Out of Scope
- Local LLM support (Ollama/Qwen) will be implemented in a future track.
- Media generation logic.
