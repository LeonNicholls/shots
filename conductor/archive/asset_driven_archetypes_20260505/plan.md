# Implementation Plan: Asset-Driven Scene Archetype Generation

## Phase 1: Setup and Manifest Parsing [checkpoint: ffa588c]
- [x] Task: Update `blender/archetype_generator.py` to import necessary Python modules for JSON parsing (if not already present).
- [x] Task: Implement a function `load_manifest(manifest_path: str) -> dict` in `archetype_generator.py` to read the `@blender/props_library.manifest.json` file.
- [x] Task: Implement error handling in `load_manifest` to gracefully exit or fallback to primitives if the manifest file is missing or malformed. [4e591fc]
- [x] Task: Conductor - User Manual Verification 'Phase 1: Setup and Manifest Parsing' (Protocol in workflow.md)

## Phase 2: Asset Library Integration [checkpoint: 4c7f0d3]
- [x] Task: In `generate_archetype` (within `blender/archetype_generator.py`), implement logic to locate `props_library.blend`.
- [x] Task: Create a utility function `append_asset(blend_path: str, collection_name: str, object_name: str) -> bpy.types.Object` that uses `bpy.ops.wm.append` to bring specific assets from the library into the current scene.
- [x] Task: Update the `_parse_argv` function to accept an optional argument for the path to the props library (e.g., `--props-lib`). [4990f78]
- [x] Task: Conductor - User Manual Verification 'Phase 2: Asset Library Integration' (Protocol in workflow.md)

## Phase 3: Manifest-Driven Slot Population [checkpoint: 31344ff]
- [x] Task: Modify the actor generation loop in `generate_archetype`. Instead of creating Empty objects (`empty_display_type = 'CUBE'`), use the loaded manifest to select an appropriate character asset (e.g., "Male", "Female") and append it using `append_asset`. [31344ff]
- [x] Task: Modify the hero prop generation logic. Instead of a Cone, use the manifest to select a prop suitable for the "surface" (e.g., "Mug", "Laptop") and append it. [31344ff]
- [x] Task: Update the initial placement logic to position the appended realistic assets at the correct locations (`Vector`) and rotations. [31344ff]
- [x] Task: Conductor - User Manual Verification 'Phase 3: Manifest-Driven Slot Population' (Protocol in workflow.md) [31344ff]

## Phase 4: Updating the Generated `source.py` [checkpoint: 31344ff]
- [x] Task: Modify the string literal that creates `source.py` inside `generate_archetype`. [31344ff]
- [x] Task: Update the `build_scene` function within the generated `source.py` string to also include the `append_asset` utility function. [31344ff]
- [x] Task: Update the `build_scene` function within the generated `source.py` to hardcode the paths and names of the specific assets appended during generation, replacing the primitive creation loops. [31344ff]
- [x] Task: Ensure the generated `source.py` correctly positions and rotates the hardcoded assets, matching the initial generation. [31344ff]
- [x] Task: Conductor - User Manual Verification 'Phase 4: Updating the Generated `source.py`' (Protocol in workflow.md) [31344ff]

## Phase: Review Fixes [checkpoint: d3dbf1e]
- [x] Task: Apply review suggestions d3dbf1e