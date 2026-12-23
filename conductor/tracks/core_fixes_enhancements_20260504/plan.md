# Implementation Plan: Core Fixes & Enhancements

## Phase 1: Enhance Wide Master Shot Staging
- [x] Task: Implement `prepareWideShotStaging` helper in Orchestrator 8fd982a
    - [x] Extract 3D-to-2D coordinate projection logic.
    - [x] Format the staging string (screen side, depth, direction, posture).
- [x] Task: Update the wide master prompt construction 8fd982a
    - [x] Inject the `STAGING:` directive with the generated staging info.
- [x] Task: Conductor - User Manual Verification 'Phase 1: Enhance Wide Master Shot Staging' (Protocol in workflow.md)

## Phase 2: Update Table Asset Selection
- [x] Task: Update `ContentParser` system instructions
    - [x] Modify instructions to dictate `square_table` for 1-4 characters and `dining_table` for 5+ characters.
- [x] Task: Update the worked example
    - [x] Modify the RESTAURANT example to use `square_table` for the 2-person scene.
- [x] Task: Conductor - User Manual Verification 'Phase 2: Update Table Asset Selection' (Protocol in workflow.md)

## Phase 3: Fix Wide Shot Validation
- [x] Task: Modify `generateSceneShots` in `GeminiImageProvider`
    - [x] Delay injection of non-anchor `CHARACTER` and `PROP` labeled images until `i === 1`.
    - [x] Ensure anchor props from the scene bible are still included in the first shot (i=0).
- [x] Task: Conductor - User Manual Verification 'Phase 3: Fix Wide Shot Validation' (Protocol in workflow.md)

## Phase 4: Scene Geometry Fix
- [x] Task: Regenerate Props Library
    - [x] Re-run `blender/props_library_builder.py` to create a ground-rooted `props_library.blend`.
- [x] Task: Update Scene Builder Math
    - [x] Update `blender/scene_builder.py` to use `STANDING_HIP_Z = 0.95`.
    - [x] Parse posture from the `blocking_data` actor object.
    - [x] Spawn furniture at Z=0 and hand-props at Z=0.75.
- [x] Task: Conductor - User Manual Verification 'Phase 4: Scene Geometry Fix' (Protocol in workflow.md)