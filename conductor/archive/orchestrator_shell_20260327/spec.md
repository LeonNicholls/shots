# Specification: MovieDocumentSchema and Orchestrator Shell

## Overview
This track involves implementing the core structural foundation for the CineNode AI cinematic pipeline. This includes defining the `MovieDocumentSchema` using Zod for type-safe screenplay breakdown and creating a skeleton `Orchestrator` to manage the five sequential phases of video production.

## Functional Requirements
- **Cinematic Schemas:** Define a collection of Zod schemas to represent the complex structure of a narrative film sequence, including `CinematicCameraSchema`, `DialogueSchema`, `MovieShotSchema`, `MovieSequenceSchema`.
- **Orchestrator Shell:** Create a base `Orchestrator` class with methods representing the five key execution phases:
  1. Script Parsing & Breakdown
  2. Pre-Production Asset Generation
  3. Audio Generation
  4. Shot Generation
  5. Post-Production Assembly
- **CLI Foundation:** Implement a basic CLI `generate` command using `commander` that accepts a screenplay markdown file as input and triggers the `Orchestrator`.

## Non-Functional Requirements
- **Type Safety:** All data structures must be strictly typed using Zod and TypeScript.
- **Maintainability:** The `Orchestrator` must be modular to allow for future implementation of individual providers (e.g., Ollama vs. Gemini).
- **VRAM Awareness:** The `Orchestrator` shell must include placeholders for memory-aware sequencing as defined in the PRD.

## Acceptance Criteria
- [ ] `MovieSequenceSchema` correctly validates a sample cinematic JSON object.
- [ ] `Orchestrator` class can be instantiated and its phase methods are defined.
- [ ] CLI command `generate` successfully parses flags and initiates the `Orchestrator` pipeline (logging the start of each phase).
- [ ] Unit tests for schemas and orchestrator skeleton pass.

## Out of Scope
- Full implementation of AI generation providers (Ollama/ComfyUI/Gemini) will be handled in subsequent tracks.
- Complex FFmpeg filtering and assembly logic.
