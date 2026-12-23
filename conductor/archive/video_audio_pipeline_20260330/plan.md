# Implementation Plan: Video and Audio Generation Pipeline (Phase 2)

## Phase 1: Provider Interfaces and Infrastructure [checkpoint: 5fe37db]
- [x] Task: Define `VideoProvider` and `AudioProvider` interfaces [3367abd]
    - [x] Update `src/types/providers.ts`
    - [x] Add methods for `generateVideo`, `convertVoice`, and `generateAmbientAudio`
- [x] Task: Update `ComfyClient` for new workflows [a158ec3]
    - [x] Add support for `image_to_video_ltx2.json` and `video_to_audio_vc.json`
    - [x] Implement node-level input targeting for these workflows
- [x] Task: Conductor - User Manual Verification 'Provider Infrastructure' [5fe37db]

## Phase 2: Video Generation (LTX 2.3) [checkpoint: bf46107]
- [x] Task: Implement `ComfyVideoProvider` [49c3d5b]
    - [x] Create `src/pipeline/providers/comfy-video-provider.ts`
    - [x] Implement image-to-video logic with the new prompt structure
- [x] Task: Write tests for `ComfyVideoProvider` [49c3d5b]
    - [x] Mock `ComfyClient` and verify workflow parameters
- [x] Task: Conductor - User Manual Verification 'Video Generation' [bf46107]

## Phase 3: Audio Generation (Voice & Ambiance) [checkpoint: 5fde6a5]
- [x] Task: Implement `VoiceConversionProvider` [b44190c, 6b025e6]
    - [x] Use `video_to_audio_vc.json` workflow
    - [x] Add character-to-voice mapping from `voices/voices.json`
- [x] Task: Implement `MMAudioProvider` [32d6783]
    - [x] Implement a wrapper for calling the `MMAudio` Python script
    - [x] Handle video preprocessing (silent frame generation)
- [x] Task: Write tests for Audio Providers [b44190c, 32d6783]
- [x] Task: Conductor - User Manual Verification 'Audio Generation' [5fde6a5]

## Phase 4: Shot Assembly and Orchestration
- [x] Task: Implement `ShotAssembler` [83c401b]
    - [x] Create `src/utils/shot-assembler.ts`
    - [x] Implement `ffmpeg` audio/video mixing logic
- [x] Task: Update `Orchestrator` to coordinate the full pipeline [02d4865, 63aacc6]
    - [x] Connect `VideoProvider`, `AudioProvider`, and `ShotAssembler`

- [x] Task: Final Integration Test [63aacc6]
    - [x] Create an integration test covering the full video-to-final-mp4 flow
- [ ] Task: Conductor - User Manual Verification 'Full Pipeline'

## Phase: Review Fixes
- [x] Task: Apply review suggestions fb15dc0
