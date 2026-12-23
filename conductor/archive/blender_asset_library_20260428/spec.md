# Specification: Blender Asset Library Support

## Overview
This track involves integrating a centralized Blender asset library into the existing scene generation pipeline. The goal is to replace primitive or ad-hoc geometry with high-quality, reusable assets (props and character meshes) defined in a library, ensuring better scene layout and visual consistency across generated movies.

## Functional Requirements
- **Asset Library Integration**: Modify `scene_builder.py` to utilize `props_library.blend` for spawning props.
- **Character Mesh Support**: Incorporate `female_base_mesh.blend` and `male_base_mesh.blend` (as defined in `asset_registry.json`) into the scene generation as default character models.
- **Dynamic Prop Mapping**: Resolve JSON prop IDs from `movie_sequence.json` to specific assets in the library using the mapping logic in `scene_builder.py`.
- **Flexible Path Management**: Allow `scene_builder.py` to accept CLI arguments for locating the props library and asset registry.
- **Robustness**: Maintain the "labeled crate proxy" fallback for props that are missing from the library to prevent pipeline failures.

## Non-Functional Requirements
- **Performance**: The integration should not significantly increase the time required for headless Blender scene generation.
- **Maintainability**: Follow the existing `asset_dsl.py` and `asset_loader.py` patterns for consistency.

## Acceptance Criteria
- [ ] `scene_builder.py` successfully spawns characters using the base meshes from `asset_registry.json`.
- [ ] `scene_builder.py` spawns props from `props_library.blend`.
- [ ] CLI arguments `--props-library` and `--asset-registry` correctly override default paths.
- [ ] Missing props are correctly represented by labeled crate proxies.
- [ ] The generated `.blend` file correctly places all assets according to the input `movie_sequence.json`.

## Out of Scope
- Adding new assets to the library (this is a separate "Asset Creation" task).
- Rendering or styling of the generated scenes.
