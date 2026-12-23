# Implementation Plan: ComfyUI Provider and Asset Vault (Phase 2)

## Phase 1: ComfyUI Infrastructure [checkpoint: 7d8b871]
- [x] Task: Define `ImageProvider` and `VideoProvider` interfaces [427bce3]
    - [x] Update `src/types/providers.ts`
- [x] Task: Implement `ComfyClient` for local API interaction [8b6a3bc]
    - [x] Create `src/utils/comfy-client.ts`
    - [x] Implement WebSocket monitoring and prompt submission logic
- [x] Task: Write failing tests for `ComfyImageProvider` [e082899]
    - [x] Create `tests/comfy-image-provider.test.ts`
- [x] Task: Implement `ComfyImageProvider` [e082899]
    - [x] Create `src/pipeline/providers/comfy-image-provider.ts`
    - [x] Integrate internal VRAM management (basic loading/unloading logic)
- [x] Task: Conductor - User Manual Verification 'ComfyUI Infrastructure' (Protocol in workflow.md) [7d8b871]

## Phase 2: Asset Vault & Management [checkpoint: 14acc05]
- [x] Task: Write failing tests for `VaultManager` [cf31f78]
    - [x] Create `tests/vault-manager.test.ts`
- [x] Task: Implement `VaultManager` [cf31f78]
    - [x] Create `src/utils/vault-manager.ts`
    - [x] Logic for creating `output/<movie_id>/vault/` structure and mapping assets
- [x] Task: Conductor - User Manual Verification 'Asset Vault' (Protocol in workflow.md) [14acc05]

## Phase 3: Pre-Production Workflows [checkpoint: 88cb7e9]
- [x] Task: Write failing tests for Pre-Production logic [e89f049]
    - [x] Update `tests/orchestrator.test.ts`
- [x] Task: Implement character and location asset generation [e89f049]
    - [x] Assemble prompts using `text_to_image.json`
    - [x] Execute parallel generation where possible
- [x] Task: Implement visual Blocking Map generation [e89f049]
    - [x] Create/Integrate diagram workflow
- [x] Task: Integrate Phase 2 into `Orchestrator.preProduction` [e89f049]
    - [x] Ensure full asset lock-in for a given `MovieSequence`
- [x] Task: Conductor - User Manual Verification 'Pre-Production Workflows' (Protocol in workflow.md) [88cb7e9]

## Phase: Review Fixes
- [x] Task: Apply review suggestions [5779a51]
