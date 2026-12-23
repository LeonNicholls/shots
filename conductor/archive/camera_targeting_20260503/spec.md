# Specification: Fix Blender Camera Targeting

## Overview
Address five specific bugs in `scene_builder_v2.py` where Blender cameras fail to correctly target characters and props during scene generation, leading to mathematically valid but unusable or occluded shots.

## Functional Requirements

### 1. Define Missing Shot Defaults
- Update `SHOT_DEFAULTS` in `scene_builder_v2.py` to include `INSERT`, `OTS` (Over-The-Shoulder), and `POV` entries to prevent silent fallback to `MS` (Medium Shot) framing parameters.

### 2. Implement `target_anchor` Support
- Modify `get_camera_transform` to explicitly check for and utilize the `target_anchor` parameter if present in the shot definition, ensuring cameras aim at specific prop features (e.g., `envelope_1.top`) rather than prop origins.

### 3. Fix Frontal Angle Occlusion
- Enhance `validate_staging` (or related validation step) to check if the camera-to-target line segment passes within ~0.3m of another actor (who is not the subject).
- If occlusion is detected, issue a warning recommending the use of `3q_frontal_left` or `3q_frontal_right` angles instead of the direct `frontal` angle.

### 4. Contextualize `subject_yaw` for Props
- When processing `INSERT` or `POV` shots, derive the camera's relative direction (yaw) from a contextual actor (the dialogue speaker, or the first available actor) instead of relying on the prop's yaw, as props do not have a meaningful "front/back".

### 5. Correct Subject Position Fallback Height
- Ensure that if `resolve_anchor` fails to find an eye snap point or defaults to the floor position, the fallback target position correctly applies the `1.45m` eye-height offset (`target_pos.z += 1.45`).

### 6. Refine Camera Yaw Computation
- Adjust the post-hoc camera roll/yaw calculation for overhead or high-angle shots to prevent gimbal lock, potentially utilizing `to_track_quat("-Z", "-Y")`.

## Non-Functional Requirements
- **Testing:** Add automated unit tests for `get_camera_transform` and staging validation logic to ensure stability and prevent regressions.
- **Validation Strategy:** Provide or utilize test JSON scenes to visually verify the camera placement fixes in the generated Blender output.
- **Documentation:** Add a rule to the LLM prompt guidelines stating that face-to-face conversation shots across furniture should avoid `frontal` angles in favor of 3/4 frontal angles. Tighten the `INSERT` schema specification to require a `target_anchor` and allow an optional `dialogue_anchor`.

## Acceptance Criteria
- [ ] All `INSERT` shots use appropriate macro framing instead of defaulting to Medium Shots.
- [ ] Cameras target the specified `target_anchor` correctly (e.g., top of the envelope).
- [ ] Frontal shots in face-to-face scenarios issue warnings when the camera intersects another character.
- [ ] `INSERT` angles relative to "back" correctly calculate rotation relative to the interacting actor, not the prop.
- [ ] Fallback target positions are consistently at head height (~1.45m), never at floor level.
- [ ] Automated tests for the camera transform functions are written and passing.