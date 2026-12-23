# Specification: Video Storyboard Mode

## Overview
Add a new feature to the CineNode AI pipeline that allows users to generate a "video storyboard" from a script. This mode will use Blender to generate static images for each shot, which will then be assembled into a video where each shot lasts for the duration of its corresponding dialogue. This allows directors to verify blocking, staging, and timing before committing to the computationally expensive high-quality video generation pipeline using Nano Banana and Veo 3.1.

## Functional Requirements
- **CLI Integration**: Introduce a `--mode storyboard` flag to the main command-line interface. When this flag is passed, the pipeline will bypass the high-fidelity AI image and video generation steps.
- **Blender Image Generation**: Utilize the existing scene composition pipeline (as outlined in `@blender/scene_composition_pipeline.md` and `movie_sequence.json`) to render a static image for each shot using Blender.
- **Audio Integration**: Generate the TTS (Text-To-Speech) audio for each shot's dialogue.
- **Static Video Generation**: Use FFmpeg to create a video clip for each shot, holding the static Blender image on screen for the exact duration of the generated TTS audio (or target duration if silent). No panning or zooming effects should be applied.
- **Artifact Retention**: Keep all intermediate artifacts, including the raw Blender rendered images, the TTS audio files, and the individual shot video clips, for user review and debugging.
- **Final Assembly**: Concatenate all individual shot clips into a final master video storyboard representing the entire scene.

## Non-Functional Requirements
- **Performance**: The storyboard generation should be significantly faster than the full AI pipeline, leveraging local Blender rendering and simple FFmpeg concatenation.
- **Compatibility**: The existing full production pipeline must remain completely intact and unaffected when `--mode storyboard` is not specified.

## Acceptance Criteria
- Running the CLI with `--mode storyboard` successfully produces a single concatenated MP4 video.
- The video consists of static images generated directly from Blender's viewport/render engine.
- The TTS dialogue is audible and precisely synced to the duration of each static shot.
- Intermediate image, audio, and video files are preserved in the output directory.
- Running the CLI without the new flag executes the standard high-quality generation pipeline without errors.

## Out of Scope
- Applying Ken Burns effects or any camera motion to the static images in this mode.
- Automatic cleanup of intermediate storyboard artifacts.
- Modifying the high-fidelity AI video/image models.