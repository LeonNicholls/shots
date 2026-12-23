# Specification: Fix Blender Character Placement and Poses

## Overview
This track addresses bugs in the Blender scene generation pipeline where characters are incorrectly placed at the origin, meshes fail to follow their armatures, and poses are not applied correctly due to bone naming mismatches.

## Functional Requirements
1. **Fix Character Spawning Hierarchy:**
    - Ensure all objects (meshes, etc.) appended from a character's `.blend` file are parented to the armature object or moved together with it.
    - Explicitly parent meshes to the armature if they are not already parented in the source file.
2. **Robust Bone Mapping:**
    - Update `pose_retarget.py` to handle bone name variations (e.g., matching with or without the `mixamorig:` prefix).
    - Implement a lookup mechanism that strips prefixes to find matching bones in the rig.
3. **Fix Seated Positioning:**
    - Automatically adjust character Z-height to `0.45m` (hip level) when the posture is `"seated"`.
    - Ensure the `"seated"` posture correctly maps to available sitting poses (e.g., `"sitting_01"`).
4. **Verification:**
    - Create a standalone test script `test_character_placement.py` to verify spawning, parenting, movement, and posing.

## Acceptance Criteria
- [ ] Character armatures and meshes are correctly placed at assigned locations.
- [ ] Character meshes stay attached and parented to their armatures.
- [ ] Poses are correctly applied even if bone prefixes vary between characters.
- [ ] Seated characters are at the correct height (`0.45m`).

## Out of Scope
- Fixes for camera deduplication or missing props (already addressed in previous track, this track focuses on character integrity).