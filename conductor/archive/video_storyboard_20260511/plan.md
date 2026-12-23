# Implementation Plan: Video Storyboard Mode

## Phase 1: CLI and Configuration Updates [checkpoint: 1981ef4]
- [x] Task: Add CLI Option
    - [x] Write a failing unit test in `tests/cli.test.ts` to ensure the CLI parser accepts and correctly sets the `--mode storyboard` flag.
    - [x] Implement the flag in `src/cli.ts`.
    - [x] Ensure the mode state is propagated to the orchestrator configuration.
- [x] Task: Conductor - User Manual Verification 'Phase 1: CLI and Configuration Updates' (Protocol in workflow.md)

## Phase 2: Blender Render Integration [checkpoint: 23e1318]
- [x] Task: Implement Static Shot Renderer
    - [x] Write a failing unit test ensuring that when storyboard mode is active, the system triggers a render of the `scene.blend` camera frame.
    - [x] Update the pipeline to capture and save the Blender render output.
- [x] Task: Bypassing High-Fidelity Models
    - [x] Write a failing test ensuring the cloud/local AI image and video models are bypassed if `mode === 'storyboard'`.
    - [x] Add conditionals in the orchestrator pipeline to skip AI generation steps.
- [x] Task: Conductor - User Manual Verification 'Phase 2: Blender Render Integration' (Protocol in workflow.md)

## Phase 3: FFmpeg Assembly and Audio Integration [checkpoint: b092986]
- [x] Task: Generate Static Video Clips
    - [x] Write a failing test to verify FFmpeg is called to create a video clip from a single static image and an audio file.
    - [x] Implement a new FFmpeg utility function that loops the static Blender image for the exact duration of the TTS audio.
- [x] Task: Integrate TTS Audio
    - [x] Write a failing test verifying that TTS audio generation is triggered and passed into the FFmpeg static video assembly.
    - [x] Update the storyboard orchestration logic to fetch the TTS track and supply it to the static video generator.
- [x] Task: Conductor - User Manual Verification 'Phase 3: FFmpeg Assembly and Audio Integration' (Protocol in workflow.md)

## Phase 4: Final Assembly and Artifact Management [checkpoint: f92cf4c]
- [x] Task: Concatenate Storyboard
    - [x] Write a failing test ensuring the orchestrator calls the final FFmpeg concatenation step for all storyboard shot clips.
    - [x] Implement the concatenation logic to combine the intermediate static video clips into the final master storyboard video.
- [x] Task: Enforce Artifact Retention
    - [x] Write a failing test to ensure cleanup functions are skipped for intermediate images, audio, and video clips in storyboard mode.
    - [x] Update the cleanup routines to check the mode flag before deleting artifacts.
- [x] Task: Conductor - User Manual Verification 'Phase 4: Final Assembly and Artifact Management' (Protocol in workflow.md)

## Phase: Review Fixes
- [x] Task: Apply review suggestions 7b51b33