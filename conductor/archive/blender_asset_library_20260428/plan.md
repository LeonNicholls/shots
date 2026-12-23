# Implementation Plan: Blender Asset Library Support

## Phase 1: Research & Preparation [checkpoint: 994c827]
- [x] Task: Analyze existing `scene_builder.py` and `asset_loader.py` logic.
- [x] Task: Verify structure of `asset_registry.json` and its compatibility with `female_base_mesh.blend` and `male_base_mesh.blend`.
- [x] Task: Conductor - User Manual Verification 'Phase 1: Research & Preparation' (Protocol in workflow.md)

## Phase 2: CLI & Path Configuration
- [x] Task: Implement CLI argument parsing in `scene_builder.py` for `--props-library` and `--asset-registry`.
- [x] Task: Update `scene_builder.py` to use these paths for asset discovery.
- [x] Task: Write unit tests to verify that paths are correctly overridden by CLI arguments.
- [x] Task: Conductor - User Manual Verification 'Phase 2: CLI & Path Configuration' (Protocol in workflow.md)

## Phase 3: Character Mesh Integration [checkpoint: 6e91fb2]
- [x] Task: Implement logic in `scene_builder.py` to load character meshes from `asset_registry.json` as default fallbacks.
- [x] Task: Update character spawning logic to use rigged meshes instead of primitive humanoids.
- [x] Task: Write unit tests to verify character spawning with correct base meshes.
- [x] Task: Conductor - User Manual Verification 'Phase 3: Character Mesh Integration' (Protocol in workflow.md)

## Phase 4: Prop Library Integration & Fallbacks [checkpoint: 7140644]
- [x] Task: Integrate `AssetLibrary` from `asset_loader.py` into `scene_builder.py`.
- [x] Task: Implement prop spawning logic using the library, falling back to labeled crates for missing assets.
- [x] Task: Write unit tests to verify prop spawning and fallback behavior.
- [x] Task: Conductor - User Manual Verification 'Phase 4: Prop Library Integration & Fallbacks' (Protocol in workflow.md)

## Phase 5: Final Validation & Integration [checkpoint: 4d9a762]
- [x] Task: Run end-to-end scene generation with a sample `movie_sequence.json`.
- [x] Task: Verify the resulting `.blend` file in Blender to ensure spatial consistency and correct asset placement.
- [x] Task: Ensure all tests pass and coverage is >80%.
- [x] Task: Conductor - User Manual Verification 'Phase 5: Final Validation & Integration' (Protocol in workflow.md)
