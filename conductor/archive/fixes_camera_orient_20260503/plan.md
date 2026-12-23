# Implementation Plan: Fix Camera Orientation and Occlusion Logic

### Phase 1: Camera Orientation Fixes
- [x] Task: Revert `look_at` up-axis and implement vertical fallback.
    - [x] In `scene_builder_v2.py`, modify `look_at` to use `to_track_quat("-Z", "Y")`.
    - [x] Add explicit logic for when `abs(direction.normalized().z) > 0.99`. Set `rotation_euler` to `(0, 0, 0)` if pointing down, and `(math.pi, 0, 0)` if pointing up.
- [x] Task: Update `test_camera_targeting.py` for `look_at` changes.
    - [x] Modify `test_look_at_up_axis_selection` to verify the new explicit fallback behavior instead of checking `to_track_quat("-Z", "Y")` for vertical angles.
- [x] Task: Conductor - User Manual Verification 'Camera Orientation Fixes' (Protocol in workflow.md)

### Phase 2: Occlusion Check Enhancement
- [x] Task: Enhance `check_camera_occlusion` with proximity check.
    - [x] In `scene_builder_v2.py`, add a check before the projection math to return a warning if `(cam_pos - actor_pos).length < 0.6`.
- [x] Task: Update `test_camera_targeting.py` for occlusion enhancements.
    - [x] Add a new test method `test_camera_occlusion_proximity` to verify that placing a camera 0.5m away from an actor triggers the warning.
- [x] Task: Conductor - User Manual Verification 'Occlusion Check Enhancement' (Protocol in workflow.md)

