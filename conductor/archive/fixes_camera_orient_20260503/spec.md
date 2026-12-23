# Specification: Fix Camera Orientation and Occlusion Logic

## Overview
The previous fixes for camera targeting introduced regressions causing some cameras to be oriented sideways or upside down due to an incorrect up-axis specification in `look_at`. Additionally, the camera occlusion check fails to flag cases where a camera is placed directly behind or inside an actor's mesh. This track corrects the mathematical models for camera placement and enhances validation.

## Functional Requirements

### 1. Fix Camera Gimbal Lock and Orientation
- Modify `look_at` in `scene_builder_v2.py` to use `to_track_quat("-Z", "Y")` as the standard tracking method, aligning the camera's local `-Z` with the target and its local `Y` with the world up vector.
- Implement an explicit fallback for nearly vertical view directions (where `abs(direction.z) > 0.99`). Instead of relying on `to_track_quat` (which spins due to gimbal lock), explicitly set `rotation_euler` to `(0, 0, 0)` for looking down and `(pi, 0, 0)` for looking up.

### 2. Enhance Camera Occlusion Detection
- Update `check_camera_occlusion` to catch cases where the camera is spawned too close to a non-subject actor.
- Add a direct distance check: if the camera's position is within `0.6m` of a non-subject actor's chest/head coordinate (`z = 1.3`), immediately return a warning.
- Retain the existing ray-projection check for actors intersecting the line of sight further down the camera ray.

## Non-Functional Requirements
- **Testing:** Update unit tests in `test_camera_targeting.py` to reflect the new `look_at` behavior and the enhanced occlusion logic (specifically the direct proximity check).

## Acceptance Criteria
- [ ] Cameras looking directly down (e.g., `DEBUG_Top`) orient correctly with the top of the frame pointing North, without throwing a `ValueError`.
- [ ] Horizontal and angled cameras orient upright (no sideways or upside-down rolls).
- [ ] `validate_staging` warns if a camera is placed within `0.6m` of a non-subject actor, preventing "obscured by head" results.
- [ ] Unit tests pass successfully.