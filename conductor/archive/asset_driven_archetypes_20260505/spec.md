# Specification: Asset-Driven Scene Archetype Generation

## Overview
Currently, the Scene Archetype Generator (`blender/archetype_generator.py`) produces generic, primitive geometry (cubes, cones) for its base templates. This requires the user to manually build the scene essentially from scratch. This track will update the generator to ingest realistic assets from the project's asset library (`props_library.blend` and `@blender/props_library.manifest.json`). The result will be a fully populated, realistic baseline scene that the user can immediately tweak.

## Functional Requirements
1. **Asset Library Integration:** 
   - The generator script MUST load and utilize `@blender/props_library.manifest.json` and its associated `props_library.blend` file.
   - It MUST append the `props_library.blend` file as an asset library and link the appropriate collections/objects into the generated scene.
2. **Manifest-Driven Selection:**
   - Instead of placing generic primitive shapes, the generator MUST extract specific realistic assets exactly as configured in the target archetype's slot metadata (using the manifest).
3. **Realistic Default Layout:**
   - The generator MUST place these realistic assets in plausible default locations within the generated room shell, matching the slot assignments (e.g., placing actual chairs and tables instead of boxes).
4. **Standalone `source.py` Generation:**
   - The generator MUST create a standalone `source.py` file within the template directory.
   - This `source.py` MUST contain hardcoded references to the selected asset instances and their initial coordinates. This allows the user to easily read the script, tweak coordinates, or swap asset names, and re-run the script within the Blender IDE to update the scene.

## Non-Functional Requirements
- **Performance:** Appending assets should be reasonably fast; consider linking instead of appending if memory footprint becomes a concern during generation.
- **Maintainability:** The asset loading logic within `archetype_generator.py` should be modular and easy to update if the manifest format changes.

## Acceptance Criteria
- Running `blender --background --python blender/archetype_generator.py ...` successfully generates a `.blend` file populated with realistic assets from `props_library.blend`, rather than primitive shapes.
- The generated `source.py` contains executable Python code that references these specific assets and can reconstruct the realistic scene when run directly in the Blender IDE.
- The `template.json` correctly reflects the realistic assets used in its slot definitions.
- The Vitest suite `tests/archetype-generator.test.ts` passes, verifying the new generation logic.

## Out of Scope
- Creating new 3D assets for the `props_library.blend`.
- Modifying the subsequent rendering pipeline (`render_scene.py`); it should work seamlessly with the upgraded templates.