# Specification: ComfyUI Provider and Asset Vault (Phase 2)

## Overview
This track implements the media generation foundation for CineNode AI. We will build a modular provider system for ComfyUI and the **Pre-Production Asset Vault** logic. This phase ensures that Character DNA and Environmental spatial data are locked in as visual assets before the "shoot" (Phase 4) begins, maintaining strict narrative consistency.

## Functional Requirements
- **Specialized Comfy Providers:**
    - Implement `ComfyImageProvider` for static image generation (Character Sheets, Env Bibles, Blocking Maps).
    - Design the provider to handle internal VRAM management (automatic loading/unloading based on active workflow needs).
- **Project-Specific Asset Vault:**
    - Implement a storage manager to organize reference assets in `output/<movie_id>/vault/`.
    - Automatically generate and store:
        - **Character Reference Sheets:** 4 views + 3 portraits per character.
        - **Environmental Bibles:** 360-degree equirectangular panoramas per location.
        - **Visual Blocking Maps:** Minimalist 2D top-down diagrams outlining scene geometry.
- **Workflow Integration:**
    - Connect the `ComfyImageProvider` to the existing JSON workflows in the `./comfy` directory.
    - Implement prompt assembly logic that combines Character/Location DNA from the `MovieSequence` with cinematic parameters.

## Non-Functional Requirements
- **Resilience:** Handle ComfyUI connection timeouts and queue management.
- **Scalability:** The vault manager should support concurrent generation of independent assets where VRAM permits.
- **Traceability:** Every asset in the vault must be uniquely identifiable and linked back to the `MovieSequence` Character/Location IDs.

## Acceptance Criteria
- [ ] `ComfyImageProvider` successfully initiates jobs and retrieves images from local ComfyUI.
- [ ] Character Reference Sheets are generated and verified for each character in a sample `MovieSequence`.
- [ ] Environmental Bibles are generated for each location.
- [ ] Visual Blocking Maps are generated for each scene and stored in the project-specific vault.
- [ ] The `Orchestrator` successfully transitions into Phase 2 and completes asset generation without OOM errors on an RTX 4090.

## Out of Scope
- Implementation of `ComfyVideoProvider` (Phase 4).
- Audio studio implementation (Phase 3).
- Real-time QA supervisor (Moondream) integration.
