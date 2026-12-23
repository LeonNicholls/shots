# Implementation Plan: Fix Blender Character Placement and Poses

## Phase 1: Verification Test
- [~] Task: Create a standalone test script for character placement.
    - [ ] Create `test_character_placement.py`.
    - [ ] Script should load SARAH and MARK, move them to specific coordinates, and apply a pose.
- [ ] Task: Conductor - User Manual Verification 'Placement Test' (Protocol in workflow.md)

## Phase 2: Bug Fixes [checkpoint: completed]
- [x] Task: Fix character hierarchy and movement. 156b573
    - [x] Update `append_character` in `pose_retarget.py` to parent new objects to the armature.
    - [x] Update `spawn_rigged_character` to ensure all parts are moved.
- [x] Task: Fix bone mapping variations. 156b573
    - [x] Update `_set_bone_rotation` in `pose_retarget.py` to attempt matching bone names without prefixes if the exact match fails.
- [x] Task: Fix seated positioning and height. 156b573
    - [x] Update `load_scene_from_json` in `scene_builder.py` to use 0.45m as the hip height for seated actors.
- [x] Task: Conductor - User Manual Verification 'Bug Fixes' (Protocol in workflow.md) 156b573

## Phase 3: Final Verification [checkpoint: completed]
- [x] Task: Run the full pipeline integration test.
    - [x] Execute the production command and inspect the resulting `scene.blend`.
- [x] Task: Conductor - User Manual Verification 'Final Verification' (Protocol in workflow.md)