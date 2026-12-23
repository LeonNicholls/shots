# Specification: Improved Scene Consistency Strategy (Ingredients-to-Image Workflow)

## Overview
This track transitions the project's keyframe generation strategy from a basic "prompt-to-image" approach utilizing 360-degree panoramas to an advanced "ingredients-to-image" workflow. It leverages a structured JSON scene bible, a master hero plate, and multi-image reference prompts routed through Nano Banana Pro to achieve 80–95% cross-shot consistency for various angles and shot sizes (WS, MS, CU, OTS, Reverse).

## Functional Requirements
1. **Scene Bible Schema Integration:** 
   - Define a JSON schema for the "Scene Bible" representing world coordinates, camera axes, anchored objects, and character blocking.
   - Embed this Scene Bible definition within each scene object in the main `movie_sequence.json` file.
2. **Pre-Production Asset Phase:**
   - Introduce a new "Dedicated Pre-Production" execution phase in the pipeline.
   - This phase will batch-generate the hero wide-shot master plate (4K) and character reference sheets (front, 3/4, profile) for all locations and characters before sequential shot rendering begins.
3. **Nano Banana Pro Integration Updates:**
   - Enhance the Gemini/Nano Banana API integration to support multi-image references.
   - Enable passing the master hero plate (as `image_1` / location reference), character sheets (as `image_2`), and optional lighting references for each generated shot.
4. **Prompt Compilation & LOC Tag Enforcement:**
   - Modify the LLM prompt compilation logic to strictly inject the verbatim `[LOC tag]` and immutable continuity blocks into every shot's renderer prompt.
   - Generate specific "Shot Cards" (shot deltas) combining the fixed background with variable camera/actor metadata.
5. **Continuity & Spatial Logic:**
   - Implement programmatic logic to derive screen direction (screen-left / screen-right) and eyelines based on the absolute world coordinate camera pose rather than relying solely on text descriptions.
   - Support "180-degree rule" validation logic within the scene compilation process.

## Out of Scope
- Integration with FLUX.2 or 3D previs tools like Blender/ControlNet (this iteration focuses exclusively on the Nano Banana Pro workflow).
- World-model integrations (like World Labs Marble).