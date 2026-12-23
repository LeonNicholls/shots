# Specification: Enhanced Spatial Validation and LLM Feedback

## Overview
The LLM is currently generating physically invalid relational schemas (e.g., anchoring chairs to table centers, placing props at the origin). This track enhances the programmatic validation layer (`validate_staging`) to catch these specific errors and provide targeted feedback to the Orchestrator's retry loop, forcing the LLM to correct its mistakes.

## Functional Requirements

### 1. Robust Prop Placement
- `get_prop_world_position` must accept `anchor` as an alias for `on` to handle LLM variation.
- Validation must flag props that have no valid placement (i.e., those resolving to `0,0,0` incorrectly).

### 2. Furniture Anchor Validation
- Furniture assets that function as seating (e.g., `dining_chair`) must be anchored to valid seat snaps (e.g., `seat_N1`) or `room` anchors, not the center or surface of a table.
- Validation must return a CRITICAL error explaining the correct snap points if a chair is anchored to a table's center or surface.

### 3. Collision Detection
- Enhance actor collision detection to flag actors occupying the exact same space (distance < 0.2m).
- Add table intersection validation: Actors seated at a table must not be placed *inside* the table's footprint (distance from table center must be realistic, e.g., > 0.4m).

## Acceptance Criteria
- The Blender scene for `Drama.fountain` compiles with characters seated at distinct chairs across from each other.
- Hand props are correctly distributed on the table surface.
- The `Orchestrator` successfully retries and corrects invalid JSON using the enhanced validation feedback.
