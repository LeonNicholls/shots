# Plan: Fix Blender Scene Geometry and Character Rigging

## Background & Motivation

The previous scene generation attempts resulted in characters with unnaturally long necks, detached legs, and furniture/props misaligned with the floor and table surfaces. These issues stem from:

1.  **Binary Library Outdated**: The `props_library.blend` was not rebuilt after we updated `asset_builders.py`. It still contains top-rooted furniture.
2.  **Character Math**: Standing characters were rooted at $z=0$, causing their necks to stretch to reach the 1.75m eye line.
3.  **Posture Data Location**: Posture was being read from the character bible instead of the per-shot blocking data.

## Scope & Impact

This fix will modify the core scene assembly logic and regenerate the shared asset library. It will ensure that all generated blocking scenes have realistic humanoid proportions and perfectly aligned furniture.

## Proposed Solution

### 1. Regenerate Props Library

Re-run the library builder to bake the floor-rooting fixes into the binary `.blend` file.

### 2. Update Scene Builder (`blender/scene_builder.py`)

- **Fix Standing Hips**: Define `STANDING_HIP_Z = 0.95`. Use this for standing characters instead of $z=0$.
- **Correct Posture Parsing**: Read `posture` from the `actor` object within `blocking_data`.
- **Recalibrate Neck Logic**: Ensure the neck height is calculated relative to the 0.95m standing pelvis height.
- **Absolute Z Spawning**:
  - Spawn furniture at $z=0$ (grounded).
  - Spawn hand-props at $z=0.75$ (table surface).

## Implementation Plan

1.  **Library Rebuild**:
    Run: `/home/leon/blender-5.2.0-linux-x64/blender --background --factory-startup --python blender/props_library_builder.py`
2.  **Code Patch**:
    Apply updates to `blender/scene_builder.py` to fix character heights and posture parsing.
3.  **Scene Generation**:
    Re-run the scene builder command.

## Verification

- Inspect `output/scene_preview.blend` in orthographic side view.
- Check that character hips are at ~0.95m (standing) or ~0.45m (seated).
- Confirm table legs touch the grid line (Z=0).
- Verify hand props (cake, glass) sit flush on the table surface.
