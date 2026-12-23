# Implementation Plan: car_2p_one_outside_at_window

## Phase 1: Asset Creation & Registration
- [x] Task: Create New Vehicle Asset
    - [x] Write failing test to verify the new vehicle asset builder function exists and returns valid geometry.
    - [x] Implement the new vehicle geometry builder function in `blender/asset_builders_added.py`.
    - [x] Run tests to ensure the asset builds correctly.
- [x] Task: Update Props Library & Manifest
    - [x] Write failing test to check if the new asset is registered in the library script.
    - [x] Update `blender/props_library_builder.py` to include the new vehicle.
    - [x] Run the builder script to generate the updated `props_library.blend` and `props_library.manifest.json`.
    - [x] Verify the manifest contains the new vehicle asset.
- [x] Task: Conductor - User Manual Verification 'Phase 1: Asset Creation & Registration' (Protocol in workflow.md)

## Phase 2: Archetype Implementation (Geometry & Posture)
- [x] Task: Create Basic Archetype Structure
    - [x] Create `blender/archetypes/car_2p_one_outside_at_window.py` with the standard generator skeleton.
    - [x] Add the archetype to `blender/archetypes/__init__.py`.
    - [x] Write a failing integration test ensuring it attempts to build.
- [x] Task: Implement Spatial Relational Blocking
    - [x] Write failing test verifying that two actors (Actor A inside, Actor B outside) are placed correctly relative to the vehicle.
    - [x] Implement the instantiation of the vehicle and the base `seat_actor` / `stand_actor` logic in the archetype script.
- [x] Task: Implement Custom Pose Logic (Leaning Down)
    - [x] Write a failing test verifying that the standing actor's posture is modified.
    - [x] Implement custom bone rotation logic in the archetype script to physically make Actor B lean down into the driver's window.
- [x] Task: Conductor - User Manual Verification 'Phase 2: Archetype Implementation (Geometry & Posture)' (Protocol in workflow.md)

## Phase 3: Camera Array & Final Integration
- [x] Task: Implement Camera Array Setup
    - [x] Write failing test verifying the expected number and types of cameras (Asymmetric OTS, POV, Profile, Wide) are generated.
    - [x] Implement the cameras in the archetype script, adjusting coordinates to account for the severe height difference between the actors.
- [x] Task: Final Offline Test Validation
    - [x] Run the complete test suite against the new archetype to ensure the output `source.py` is structurally sound.
- [x] Task: Conductor - User Manual Verification 'Phase 3: Camera Array & Final Integration' (Protocol in workflow.md)