# Product Definition: Shots

## Initial Concept
Shots is a 100% locally-hosted, Node.js-based generative AI pipeline that translates story scripts into cohesive, shot-by-shot cinematic movies. It leverages NVIDIA RTX 4090 hardware with Ollama and ComfyUI to provide granular, director-level control over narrative filmmaking.

## Target Audience
- Indie filmmakers and content creators.
- AI storytellers focused on character and world-building consistency.
- Narrative-driven video producers seeking a local, cost-free production pipeline.

## Primary Goals
- **Local-First Infrastructure:** Run all AI models (LLMs, Vision, Image, Video, Audio) locally on a single RTX 4090 to eliminate API costs.
- **Cinematic Consistency:** Ensure character (Character DNA) and environmental (Environmental Bible) continuity across every shot in a sequence.
- **Director-Level Control:** Use professional cinematography vocabulary and staging logic to guide AI generation instead of abstract prompts.
- **Narrative Flow:** Automate the transition from raw screenplays to final MP4 assembly with synchronized audio and sound design.
- **Hybrid 3D Mode:** An optional high-fidelity pipeline path that uses Blender as a deterministic 3D blocking proxy to solve spatial drift and compositional drift. Supports **Scene Archetype Library** (realistic templates for recurring cinematic patterns), relational blocking, manifest-driven asset library seeding, and pose-aware character proxies. Features a "Seed and Refine" workflow for rapid creation of high-fidelity 3D sets. Surfaces styled stills via Gemini 3.1 Flash Image and motion via LTX or Veo 3.1.

## Key Features
- **Intelligent Script Parsing:** Automated breakdown of screenplay markdown into structured, cinematic JSON scene documents using Ollama (Qwen 27B).
- **Pre-Production Asset Vault:** Automated generation of Character Reference Sheets and Rectilinear Location master shots. Per-scene 4K Wide Master Shots with characters are generated at the start of each scene to anchor visual consistency.
- **Blender 3D Blocking:** Automatic compilation of scenes into 3D proxies for perfect spatial coverage and eyeline consistency. Uses a **relational blocking schema** with topological dependency resolution, allowing characters and props to be anchored directly to furniture (e.g., actor on chair, chair at table).
- **Video Storyboard Mode:** A rapid-preview feature that generates a sequence of static shots using raw Blender renders combined with synchronized TTS audio. This allows for immediate validation of staging, blocking, and timing before committing to the full AI production pipeline.
- **Ingredients-to-Image Workflow:** Implementation of an advanced consistency strategy using a structured JSON Scene Bible and multi-image reference prompts (location master + character reference) to maintain 90%+ spatial continuity.
- **Contextual Cloud Mode:** Optional high-consistency image generation using shared LLM context and iterative shot evolution via the Gemini API.
- **Programmatic Shot Blocking:** Generation of minimalist, technical overhead diagrams from **relational spatial data** and cinematographic shot parameters to ensure precise camera and actor placement.
- **Strict Cinematic Validation:** Automated enforcement of cinematic grammar, including 180-degree rule validation, camera occlusion checks, and FOV/focal length consistency checks.
- **Shot-by-Shot Execution:** Sequential generation of base frames, vision-based quality assurance (QA), and video extension loops using LTX-Video.
- **Integrated Sound Studio:** Zero-shot voice cloning for dialogue, automated SFX placement, and emotion-mapped music generation.
- **Post-Production Assembly:** Seamless concatenation and audio mixing via FFmpeg with advanced ducking and timing logic.

## Visual Identity
- **Cinematic Realism:** High-fidelity video generation focusing on proper lighting, focal lengths (e.g., 35mm, 50mm), and realistic camera movements.
- **Consistent Art Style:** Strict adherence to character sheets and environmental bibles to maintain a unified visual "constitution" for each project.
isual "constitution" for each project.
