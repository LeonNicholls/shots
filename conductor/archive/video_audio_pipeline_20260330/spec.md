# Specification: Video and Audio Generation Pipeline (Phase 2)

## Overview
This specification defines the components and workflows for generating high-quality cinematic video with synchronized audio and sound design.

## Components

### 1. Video Generator (LTX 2.3)
- **Model:** LTX 2.3
- **Input:** Image + Text Prompt
- **Output:** MP4 Video (24 fps, 1280x720, max 300 frames)
- **Workflow:** `comfyui/image_to_video_ltx2.json`

### 2. Voice Converter (Chatterbox)
- **Model:** Chatterbox
- **Input:** Video (with dialog) + Target Voice (from `voices/voices.json`)
- **Output:** Synced Audio
- **Workflow:** `comfyui/video_to_audio_vc.json`

### 3. Ambient Sound Generator (MMAudio)
- **Model:** MMAudio
- **Input:** Video (silent/static) + Prompt
- **Output:** Ambient Audio (FLAC)
- **Workflow:** Python demo script (`demo.py`)

### 4. Shot Assembler (FFmpeg)
- **Input:** Video (silent) + Converted Voice Audio + Ambient Audio
- **Output:** Final Shot Video (MP4)

## Workflow Sequence

1.  **Image-to-Video Generation:**
    - Use LTX 2.3 with the shot's prompt to generate a video with dialog.
2.  **Voice Conversion:**
    - Select target voice based on character.
    - Run Chatterbox to convert the dialog voice.
3.  **Ambient Sound Generation:**
    - Create a silent version of the video for MMAudio.
    - Run MMAudio with specific prompts for background/foley sounds.
4.  **Final Assembly:**
    - Use `ffmpeg` to mix all audio layers with the video.

## Implementation Details

- **Providers:** Define `VideoProvider` and `AudioProvider` interfaces in `src/types/providers.ts`.
- **ComfyUI Integration:** Update `src/utils/comfy-client.ts` to handle the new workflows.
- **MMAudio Integration:** Implement a wrapper for calling the MMAudio Python environment.
- **Orchestration:** Update `src/pipeline/orchestrator.ts` to coordinate the full pipeline.
