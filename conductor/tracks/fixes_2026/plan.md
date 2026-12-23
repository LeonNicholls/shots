# Implementation Plan: Enhanced Spatial Validation

## Phase 1: Robust Prop Resolution [ac3999e]
- [x] Task: Update `get_prop_world_position` in `blender/scene_builder_v2.py`
    - [x] Accept `anchor` as a fallback key if `on` is not present in the prop dictionary.
    - [x] Update `surface_occupancy` loop to check for both `on` and `anchor` keys before applying distribution math.

## Phase 2: Enhanced Geometric Validation [ac3999e]
- [x] Task: Update `validate_staging` in `blender/scene_builder_v2.py`
    - [x] Add Furniture Anchor check: Flag a CRITICAL error if a chair is anchored to `table_X.center` or `table_X.surface`. Provide specific `seat_` snap points as feedback.
    - [x] Add Prop Origin check: Flag a CRITICAL error if a prop resolves to `(0,0,0)` and is not explicitly anchored to `room.center`.
    - [x] Refine Actor Collision check: Ensure it flags exact overlap (distance < 0.2m) with a clear error message.
    - [x] Add Table Intersection check: Flag a CRITICAL error if a seated actor is < 0.4m from the table's center, indicating they are inside the table geometry.

## Phase 3: End-to-End Verification [a639be8]
- [x] Task: Conductor - User Manual Verification 'Phase 3: End-to-End Verification' (Protocol in workflow.md)
