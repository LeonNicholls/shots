# Track: Video and Audio Generation Pipeline (Phase 2)

This track implements the core video and audio generation pipeline for CineNode AI. It handles image-to-video generation, voice conversion, ambient sound generation, and final audio/video assembly.

## Key Goals
- **High-Quality Video Generation:** Use LTX 2.3 for 24 fps, 1280x720 video.
- **Consistent Character Voices:** Implement voice conversion using Chatterbox.
- **Immersive Ambient Sound:** Generate synchronized ambient/background/foley sounds with MMAudio.
- **Seamless Assembly:** Combine all components into a final MP4 using `ffmpeg`.

## Document Index
- **Specification:** [./spec.md](./spec.md)
- **Implementation Plan:** [./plan.md](./plan.md)
- **Metadata:** [./metadata.json](./metadata.json)
