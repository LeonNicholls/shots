# Specification: Scene Bible Schema & Validation Enhancements

## Overview
This track implements expert feedback to enhance the `movie_sequence.json` schema, transforming it into a fully deterministic, 3D-aware scene bible. This includes enforcing cinematic grammar (e.g., the 180-degree rule) via schema validation, enriching prompt data, and structuring continuity state machines for characters and props.

## Functional Requirements
1.  **Schema Updates (`movie_sequence.json`):**
    *   **`scene_bible.master_plate_ref`:** Add an optional string field at the scene level to store the path to the hero wide shot, used as `image_1` for subsequent angles.
    *   **Enriched `loc_tag`:** Update the schema and LLM generation logic to incorporate cardinal wall anchors verbatim into the location tag for prompt pinning.
    *   **`scene_bible.lighting` Block:** Introduce a dedicated lighting object at the scene level with `key_direction`, `key_kelvin`, `fill_kelvin`, `contrast_ratio`, `palette`, and `film_emulation`.
    *   **Per-shot `derived` Block:** Add an object containing `subject_screen_direction` and `eyeline`. The LLM (Qwen 27B) will generate these fields, subject to pipeline validation.
    *   **3D Camera & Position:** Extend camera and prop positions to support full 3D coordinates (x, y, z).
    *   **Character State Separation:** Split Character DNA identity from scene-specific configurations by introducing a `cast[].state` field (e.g., emotional/physical status) separate from `cast[].wardrobe`.
    *   **Continuity State Machine (`prop_state`):** Introduce a `prop_state` field per shot to explicitly define prop status and position deltas.
    *   **Shot Blocking DRYness:** Refactor schema to define `room_dimensions` and static props globally per scene, applying only deltas at the shot level.
    *   **Generation Metadata:** Add a `generation` metadata block per shot containing `seed`, `model`, `reference_images_used`, and the final `prompt` string.

2.  **Validation & Enforcement (TypeScript/Zod):**
    *   **180-Degree Rule Validator:** Implement a strict validator that cross-checks `axis_of_action.side_for_coverage` against every shot's `camera.position[0]` sign. Any violation will throw a validation error and block the generation pipeline.
    *   **FOV/Focal Length Consistency:** Introduce logic to ensure `fov` and `focal_length` are either derived from a single source of truth or cross-validated for consistency.
    *   **Derived Field Validation:** The pipeline will validate the LLM-generated `subject_screen_direction` and `eyeline` against the mathematical geometry of the scene blocking.

## Non-Functional Requirements
*   **Backward Compatibility:** The new schema is strictly enforced for new generations. Existing `movie_sequence.json` files are not automatically migrated and will fail validation unless manually updated.
*   **Performance:** Validation should run synchronously before any external API or ComfyUI calls are made to fail fast.

## Acceptance Criteria
*   [ ] Zod schema (`MovieDocumentSchema` or equivalent) successfully validates all new fields.
*   [ ] The pipeline throws a fatal error if a camera position violates the defined `axis_of_action` side for coverage.
*   [ ] The `master_plate_ref` is correctly populated and utilized in the image-to-video workflow.
*   [ ] The LLM successfully outputs `derived` screen direction and eyeline, which pass the pipeline's geometry validation.
*   [ ] Shot blocking data only contains deltas from the master scene blocking.

## Out of Scope
*   Writing a migration script to automatically update legacy JSON sequences.
*   Automatic programmatic correction of 180-degree rule violations (validation fails hard instead).