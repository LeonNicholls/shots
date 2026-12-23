# Specification: Core Fixes & Enhancements

## Overview
This track consolidates four critical improvements to the scene generation and rendering pipeline:
1.  **Enhance Wide Master Shot Staging**: Programmatic 3D coordinate analysis for establishing shots.
2.  **Update Table Asset Selection**: Logic to differentiate between `square_table` and `dining_table` based on character count.
3.  **Fix Wide Shot Validation**: Delaying character references to prevent close-up bias in wide shots.
4.  **Scene Geometry Fix**: Character rigging math and asset library regeneration.

## Functional Requirements

### 1. Enhance Wide Master Shot Staging
*   **Requirement**: The system must explicitly define character positions relative to the establishing camera using programmatic 3D coordinate analysis.
*   **Implementation**: Create a `prepareWideShotStaging` helper in the Orchestrator to convert 3D world coordinates into 2D screen positions and inject a `STAGING:` directive into the wide master prompt.

### 2. Update Table Asset Selection
*   **Requirement**: The system must dynamically select the appropriate table asset based on the scene's character count.
*   **Implementation**: Update the ContentParser system instructions to explicitly dictate using `square_table` for 1-4 characters and `dining_table` for 5+ characters. The worked example in the instructions will be updated to reflect this.

### 3. Fix Wide Shot Validation
*   **Requirement**: The establishing wide shot (shot 0) must not be biased towards character close-ups.
*   **Implementation**: Delay the injection of `CHARACTER` and `PROP` labeled images into the Gemini prompt until `i === 1` (the second shot).
*   **Exception**: Anchor props defined in the scene bible will be allowed to remain in the first shot's references to maintain spatial context.

### 4. Scene Geometry Fix
*   **Requirement**: Generated scenes must have realistic humanoid proportions and properly aligned furniture.
*   **Implementation**: 
    *   Overwrite the existing `props_library.blend` with a rebuilt version that includes floor-rooting fixes.
    *   Update `blender/scene_builder.py` to fix standing character heights (`STANDING_HIP_Z = 0.95`), properly parse posture from `blocking_data`, and spawn furniture/props at correct absolute Z coordinates.

## Acceptance Criteria
*   The wide master prompt includes a detailed `STAGING:` block.
*   Parsing a 2-person scene with a table results in `square_table` being selected.
*   The `wide_master` shot generation does not receive specific character reference images, but anchor props remain.
*   Blender generated scenes show characters with correct proportions and furniture perfectly aligned with the ground and table surfaces.