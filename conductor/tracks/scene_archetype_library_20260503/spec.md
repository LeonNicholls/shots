# Specification: Scene Archetype Library and Reference-Image Rendering Pipeline

## Overview
This track replaces the automated per-script geometric scene generation with a **scene archetype library**: a curated set of hand-tuned `.blend` templates for recurring cinematic patterns (e.g., a restaurant table, an office desk). The movie pipeline shifts from *generating* geometry from scratch to *casting and rendering* predefined templates via classification, slot binding, and controlled perturbation.

## Functional Requirements

### 1. Scene Archetype Library (Layer 1)
*   **Storage:** Curated `.blend` templates are stored in `./templates/<archetype_id>/`.
*   **Contents:** Each template contains actor placeholders (e.g., `ACTOR_A`, `ACTOR_B`), hero prop slots, a complete set of named cameras with metadata, and a lighting setup.
*   **Contract:** Each template includes a `template.json` defining slot signatures, archetype metadata, and camera metadata.

### 2. Archetype Generator Utility (Layer 2)
*   **`archetype_generator.py`:** A CLI tool to seed new templates with reasonable defaults (room structure, seated actors, default camera coverage set).
*   **Output:** Emits a starter `scene.blend`, a `source.py` (for diffing), and an initial `template.json`.

### 3. Script-to-Archetype Matching (Node.js Orchestrator)
*   **Classification:** The Node.js pipeline reads the catalog of `template.json` files and uses the Gemini API to classify the scene's archetype from the script.
*   **Binding:** Gemini binds script-specific characters and hero props to the template's slots, and maps script shots to specific template cameras based on dramatic intent.
*   **Fallback Behavior:** If the matcher's confidence is `< 0.7`, the system automatically falls back to the legacy v2 generator and logs a prominent warning, continuing the run.

### 4. Per-Script Reference Rendering (Layer 3 - `render_scene.py`)
*   **Execution:** A Python script executed by the pipeline that loads the bound template.
*   **Substitution:** Renames placeholder objects to bound character names and replaces default hero prop assets with bound assets.
*   **Perturbation:** Applies seeded variation to camera positions, lens choices, light intensity/direction, and prop yaw to ensure uniqueness across films.
*   **Hide Manifests:** Applies per-camera visibility rules (hiding off-screen actors for clean singles) before rendering.
*   **Output:** Batch-renders the selected cameras and saves reference images alongside downstream Nano Banana prompts.

### 5. Camera and Visibility Conventions
*   **Naming:** Cameras follow the `CAM_<type>_<subject>[_<modifier>]` convention.
*   **Hide Lists:** `template.json` (mirroring Blender custom properties) defines a `hide` array for each camera, specifying which objects to hide (`render`, `shadow`, etc.) during its pass.
*   **Classification:** `template.json` defines `use_for` tags (e.g., `dialogue_exchange`, `reaction`) to guide the Gemini matcher.

## Non-Functional Requirements
*   **Reusability:** Templates must be reusable across multiple scripts without producing visually identical results, achieved through the perturbation step.
*   **Source Control:** Templates should use a serialization script (`serialize_template.py`) to round-trip `.blend` data to Python and JSON for meaningful git diffs.
*   **Performance:** Per-scene render time (excluding LLM matching latency) should be ≤ 30 seconds.

## Acceptance Criteria
*   The system successfully parses a standard scene, matches it to a known archetype (e.g., `restaurant_2p_table`) with `>0.7` confidence, and outputs a valid binding JSON.
*   `render_scene.py` consumes a binding JSON and successfully renders the scene, accurately applying hero prop substitutions.
*   Cameras correctly apply their hide manifests (e.g., a "clean" MCU camera successfully hides the opposing actor's render and shadow).
*   Perturbation produces noticeable, visually distinct variations across runs with different seeds.
*   The fallback path successfully routes unmatched or low-confidence scenes to the legacy v2 generator without halting the pipeline.

## Out of Scope
*   Automatic multi-template composition (e.g., merging two templates for a hybrid scene).
*   Real-time rendering inside the pipeline.
*   Animation rigging or motion blocking inside the templates (handled downstream).
*   Replacement of the existing props library.