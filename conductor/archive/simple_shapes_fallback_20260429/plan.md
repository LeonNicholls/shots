# Implementation Plan: Simple Shape Character Fallback

## Phase 1: Asset Cleanup [checkpoint: 829a169]
- [x] Task: Delete the `poses/` directory and all its contents. 7ec1a7a
- [x] Task: Delete `female_base_mesh.blend`, `female_base_mesh.blend1`, `male_base_mesh.blend`, and `male_base_mesh.blend1` from the `blender/` directory. e4a9597
- [x] Task: Conductor - User Manual Verification 'Asset Cleanup' (Protocol in workflow.md) 829a169

## Phase 2: Script Refactoring & Test Verification [checkpoint: a2e6ab8]
- [x] Task: Review `blender/pose_retarget.py`. If it is entirely dedicated to OpenPose retargeting, delete it. Otherwise, refactor to remove OpenPose logic. 913fcc5
- [x] Task: Refactor `blender/load_and_pose_character.py` to remove rigged mesh loading and OpenPose parsing. Isolate and retain only the simple shapes fallback generation logic. 7cb8fba
- [x] Task: Refactor `blender/scene_builder.py` (and any other entry points) to remove arguments and calls related to OpenPose or rigged meshes, ensuring they invoke the simple shape character builder. 2c974da
- [x] Task: Update or remove any Python tests that specifically assert the loading of poses or rigged meshes. Ensure tests verify the successful generation of the simple shape fallback. 3599654
- [x] Task: Conductor - User Manual Verification 'Script Refactoring & Test Verification' (Protocol in workflow.md) a2e6ab8

## Phase: Review Fixes
- [x] Task: Apply review suggestions 9226f42