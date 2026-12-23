# Specification: Shot Generation & Storyboard Mode (Phase 4)

## Overview
This track implements the visual execution phase of CineNode AI. We will implement the `ComfyVideoProvider`, integrate it into the `Orchestrator`, and add a new "Storyboard Mode" via the `--images-only` CLI flag. This allows users to generate and validate all shot base-frames before committing to full video rendering.

## Functional Requirements
- **CLI Enhancement:**
    - Add `--images-only` boolean flag to the `generate` command.
- **Shot Orchestration:**
    - Update `Orchestrator.generateShots` to iterate through every shot in every scene of the `MovieSequence`.
    - For each shot:
        1.  Generate a base image using `ComfyImageProvider` (text-to-image).
        2.  Perform **Vision QA** using Ollama (Gemma model) to verify the image matches the prompt.
        3.  Save the image to `output/<movie_id>/shots/<shot_id>.png`.
        4.  If `--images-only` is **NOT** set: Proceed to generate a video clip using `ComfyVideoProvider`.
- **Specialized Comfy Video Provider:**
    - Implement `ComfyVideoProvider` using the `image_to_video_ltx.json` workflow.
    - Connect the provider to the local ComfyUI API (reuse `ComfyClient`).
- **Vision QA Integration:**
    - Implement `VisionProvider` (or similar) using Ollama to compare the generated image with the cinematic prompt.

## Functional Design
- **Pacing Logic:** The orchestrator will use the `target_duration_seconds` field (if present) to determine the video length.
- **Consistency:** The provider will automatically inject Character DNA and Environmental Bible prompts into every shot prompt.

## Acceptance Criteria
- [ ] `generate` command accepts the `--images-only` flag.
- [ ] Running with `--images-only` generates a `.png` for every shot in the `output/` folder and then stops.
- [ ] Running without the flag generates both `.png` and `.mp4` (or similar) clips.
- [ ] Vision QA successfully rejects obviously mismatched images (e.g., character missing).
- [ ] All assets follow the naming convention: `shot_<scene_id>_<shot_index>`.

## Out of Scope
- Final MP4 assembly (Phase 5).
- Advanced audio mixing.
