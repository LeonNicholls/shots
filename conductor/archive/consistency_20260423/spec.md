# Track Specification: Consistency Strategy with Contextual Image Generation

## Overview

Implement a new "Cloud Mode" image generation strategy that ensures spatial consistency and continuity across multiple shots in the same scene. This strategy leverages the `@google/genai` SDK and the `gemini-3.1-flash-image` model to maintain a shared LLM context throughout the generation of a scene's shots, evolving an initial baseline master image into subsequent coverage (wide, OTS, close-up, etc.).

## Functional Requirements

1. **GenAI Provider Integration**: Implement a new image generation provider using the official `@google/genai` SDK.
2. **Shared Context Orchestration**: Implement a pipeline that initializes an LLM session and retains conversational context (including previously generated image data as contextual anchors) to generate all shots for a scene in a single, continuous run.
3. **Reusable Renderer Prompting**: Construct generation prompts based on the strategy detailed in `consistency.md`, incorporating:
   - **Fixed Continuity Block**: Immutable scene and cast descriptions passed consistently.
   - **Shot Deltas**: Variable camera, pose, and gaze instructions applied per shot.
4. **Automated Acceptance Testing**: Integrate an LLM-based evaluation step to validate each generated output against the established continuity requirements before accepting the shot.

## Non-Functional Requirements

- **Coexistence**: This feature must act as an optional "Cloud Mode" provider and should not replace or break the existing local ComfyUI generation pipeline.
- **Model Selection**: The pipeline must specifically target the `gemini-3.1-flash-image` model for its Nano Banana 2 capabilities.

## Acceptance Criteria

- [ ] A multi-shot test sequence (e.g., Wide -> OTS -> Close-up) can be successfully generated in a single run using the new provider.
- [ ] The generated shots demonstrate clear visual consistency, retaining the immutable elements specified in the Fixed Continuity Block.
- [ ] The shared LLM context correctly passes the previously generated image to the next prompt as a contextual anchor.
- [ ] The automated acceptance test successfully evaluates and approves/rejects a shot based on the prompt's requirements.

## Out of Scope

- Replacing the existing local ComfyUI image generation pipeline.
- Implementing state persistence to pause and resume the shared context across completely separate script executions (the orchestration will run sequentially in a single pass).
