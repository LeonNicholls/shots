# Implementation Plan: Improve Blender Scene Generation with Rigged Meshes

## Phase 1: Setup and Basic Integration [checkpoint: c17de9e]
- [x] Task: Set up the project structure for the new Python scripts. e6953f6
    - [x] Create/Update `pose_retarget.py` with the provided OpenPose mapping code.
    - [x] Create/Update `scene_builder.py` with the provided integration code.
- [x] Task: Create tests for `pose_retarget.py` basic utilities. e6953f6
    - [x] Test OpenPose JSON loading logic (`load_openpose_json`).
    - [x] Test `_limb_direction` vector math.
- [x] Task: Conductor - User Manual Verification 'Phase 1: Setup and Basic Integration' (Protocol in workflow.md) c17de9e

## Phase 2: Pose Retargeting Implementation [checkpoint: 19ac7ec]
- [x] Task: Implement and test the bone mapping structures (`BoneMap` for Mixamo). 79766ee
    - [x] Write unit test for the `MIXAMO` dictionary structure.
- [x] Task: Implement the core retargeting logic. 17f5bc0
    - [x] Write tests for `_rotation_to_align_y_with` and `apply_openpose_to_armature`.
    - [x] Implement the functions in `pose_retarget.py` to make the tests pass.
- [x] Task: Conductor - User Manual Verification 'Phase 2: Pose Retargeting Implementation' (Protocol in workflow.md) 19ac7ec

## Phase 3: Scene Builder Integration [checkpoint: e1724bb]
- [x] Task: Implement character asset registry parsing. 2dbae36
    - [x] Create tests for `load_asset_registry` in `scene_builder.py`.
    - [x] Implement logic to load and resolve `asset_registry.json`.
- [x] Task: Implement character loading and spawning. e754bb1
    - [x] Create tests for `spawn_rigged_character` and `build_rigged_character`.
    - [x] Ensure correct fallback to `build_primitive_character` when rig loading fails.
- [x] Task: Conductor - User Manual Verification 'Phase 3: Scene Builder Integration' (Protocol in workflow.md) e1724bb

## Phase 4: Camera System Adjustments [checkpoint: 0c0383e]
- [x] Task: Update and test camera derivation logic. 5e108c0
    - [x] Write tests for `derive_camera_fallback` handling rigged characters.
    - [x] Ensure WS, CU, and OTS logic targets the correct joints/eyelines of the rigged mesh.
- [x] Task: Conductor - User Manual Verification 'Phase 4: Camera System Adjustments' (Protocol in workflow.md) 0c0383e

## Phase 5: Final Assembly and Integration [checkpoint: be4c40c]
- [x] Task: Integrate all components in `build_scene` and ensure end-to-end headless execution works. e6953f6
    - [x] Run an integration test with a sample `movie_sequence.json`, dummy `asset_registry.json`, and dummy poses.
- [x] Task: Structural refinement and cleanup. e6953f6
    - [x] Consolidate asset registry into `blender/asset_registry.json`.
    - [x] Remove redundant `rigs/` directory and temporary test artifacts.
- [x] Task: Update documentation and README.md. bee76b0
- [x] Task: Conductor - User Manual Verification 'Phase 5: Final Assembly and Integration' (Protocol in workflow.md) be4c40c