# Tech Stack: Shots

## Core Infrastructure

- **Runtime:** Node.js (CommonJS)
- **Programming Language:** TypeScript (Preferred for schema-first development)
- **Media Processing:** FFmpeg (via `fluent-ffmpeg` and `execa`)
- **3D Engine:** Blender 5.2.0 (headless) for 3D blocking proxy generation. Features a **Scene Archetype Library** of realistic templates and a **relational resolver** for topological dependency resolution. Supports manifest-driven asset library seeding and standalone Python reconstruction scripts (`source.py`) for in-IDE set refinement.
- **Diagram Rendering:** node-canvas (Programmatic Blocking Diagrams)
- **Data Validation:** Zod (MovieDocumentSchema)

## AI Models & APIs (Hybrid Mode)

The system supports both local and cloud-based generation, allowing users to choose based on their hardware and quality needs.

### Local Generation (Self-Hosted)

- **LLM Reasoning (Director):** Ollama (`qwen4:35b-a3b-q4_K_M`)
- **Vision QA (Supervisor):** Ollama (`moondream`)
- **Video Generation:** ComfyUI (`image_to_video_ltx.json`)
- **Image Generation:** ComfyUI (`text_to_image.json` via FLUX/SDXL)
- **Audio/TTS:** ComfyUI (`text_to_speech.json`)
- **Music Generation:** ComfyUI (`text_to_music.json`)

### Cloud Generation (API-Driven)

- **LLM Reasoning (Director):** Google Gemini 3.1 Pro or Gemini 3.1 Flash (via `@google/genai`)
- **Image Generation:** Gemini 3.1 Flash Image (Nano Banana 2) with shared context support and persistent per-scene wide shot references.
- **Video Generation:** Veo 3.1 (Optional cloud image-to-video with native dialogue).
- **Music Generation:** Lyria (via Gemini API)
- **Vision QA:** Gemini 1.5 Flash (Multimodal)

## Hardware (Local Mode Only)

- **GPU:** NVIDIA RTX 4090 (24GB VRAM)
- **Storage:** Local NVMe for Character DNA sheets and Environmental Bibles.

## Pipeline Orchestration

- **Sequential Execution:** Logic to switch between local and cloud providers dynamically based on CLI flags or configuration.
- **Timing Lock Mechanism:** Calculate dialogue duration to synchronize visual duration across all providers.
- **Video Storyboard Pipeline:** Specialized orchestration path that bypasses image/video generation models in favor of direct Blender render consumption and rapid static-image-to-video assembly via FFmpeg.
