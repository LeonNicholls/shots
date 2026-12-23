# Implementation Plan: Fix Blender Camera Targeting

### Phase 1: Test Infrastructure and Coverage Setup
- [x] Task: Create or update unit test files for `scene_builder_v2.py`, specifically targeting `get_camera_transform` and staging validation. d9e49ca
    - [x] Write a failing test for missing `INSERT`, `OTS`, and `POV` camera defaults.
    - [x] Write a failing test validating that `target_anchor` is used over the subject's default location.
    - [x] Write a failing test for occlusion checks in face-to-face setups.
    - [x] Write a failing test verifying that `subject_yaw` for `INSERT` shots uses a contextual actor's yaw.
    - [x] Write a failing test verifying the 1.45m eye-height fallback.
    - [x] Write a failing test verifying camera yaw computation doesn't gimbal lock on overhead shots.
- [x] Task: Conductor - User Manual Verification 'Test Infrastructure and Coverage Setup' (Protocol in workflow.md) d9e49ca

### Phase 2: Core Camera Transform Fixes
- [x] Task: Implement missing shot defaults. d9e49ca
    - [x] Add `INSERT`, `OTS`, and `POV` definitions to `SHOT_DEFAULTS` in `scene_builder_v2.py`.
- [x] Task: Implement `target_anchor` and fallback height logic. d9e49ca
    - [x] Update `get_camera_transform` to check for `target_anchor` first.
    - [x] Update fallback logic to correctly add `1.45m` to the Z-axis if `resolve_anchor` fails or returns the floor position.
- [x] Task: Implement contextual `subject_yaw` for props. d9e49ca
    - [x] Update `get_camera_transform` to derive yaw from the dialogue speaker or the first available character for `INSERT` and `POV` shots.
- [x] Task: Refine camera yaw computation. d9e49ca
    - [x] Update post-hoc camera roll/yaw calculation, particularly for high-angle shots, to prevent gimbal lock.
- [x] Task: Conductor - User Manual Verification 'Core Camera Transform Fixes' (Protocol in workflow.md) d9e49ca

### Phase 3: Staging Validation and Documentation
- [x] Task: Implement camera occlusion validation. d9e49ca
    - [x] Add occlusion check to the validation logic in `scene_builder_v2.py` (e.g., `check_camera_occlusion`).
    - [x] Ensure it returns a warning recommending `3q_frontal_left` or `3q_frontal_right` if the camera intersects another body.
- [x] Task: Update LLM Prompt Guidelines and Documentation. d9e49ca
    - [x] Add a rule specifying avoiding `frontal` angles for face-to-face conversation shots across furniture.
    - [x] Tighten the `INSERT` schema documentation to require `target_anchor` and allow `dialogue_anchor`.
- [x] Task: Conductor - User Manual Verification 'Staging Validation and Documentation' (Protocol in workflow.md) d9e49ca

### Post-Implementation Hotfixes
- [x] Task: Fix `NameError: name 'f' is not defined` in `validate_staging` due to merged lines. 48f146a
- [x] Task: Add regression test for `validate_staging` in `tests/python/test_camera_targeting.py`. 48f146a
- [x] Task: Fix `ValueError: only X, Y or Z for up axis` in `look_at` and correct gimbal lock logic. dac44b7
- [x] Task: Add test case for `look_at` up-axis selection in `tests/python/test_camera_targeting.py`. dac44b7

