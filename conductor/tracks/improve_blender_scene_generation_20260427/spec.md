# Specification: Improve Blender Scene Generation with Rigged Meshes

## Overview
The current Blender scene generation produces primitive humanoid representations that lack pose articulation, leading to inconsistent reference images for Nano Banana 2. This track will upgrade the 3D blocking pipeline to support rigged mesh characters (using provided `.blend` files like `@blender/male_base_mesh.blend` and `@blender/female_base_mesh.blend`) and apply 2D OpenPose data (from the `@poses` directory) to these rigs. This ensures accurate staging, correct eyelines, and consistent camera targeting.

## Functional Requirements
1.  **Rigged Character Pipeline:**
    -   Implement a mechanism to load per-character `.blend` files containing an Armature and skinned Mesh.
    -   Maintain a `CHARACTER_ASSET_REGISTRY` (via an external `asset_registry.json`) mapping character IDs to specific blend files, armature names, bone maps, and facing offsets.
2.  **Pose Retargeting:**
    -   Implement a `pose_retarget` module to apply OpenPose BODY_18 JSON data (from `@poses`) to the rigged armatures.
    -   Support "frontal" silhouette-preserving rotation interpretation.
    -   Support multiple categories of poses: Seated (neutral, hands on table, defensive, leaning in), Standing variations, and Dynamic Action Poses (e.g., dancing).
    -   Support Mixamo as the default bone mapping convention.
3.  **Fallback Mechanism:**
    -   If a rigged asset is missing from the registry or its `.blend` file cannot be found, the system MUST gracefully fall back to the existing primitive humanoid rig to ensure the pipeline continues running.
4.  **Camera System Improvements:**
    -   Refine camera targeting and fallback derivation logic to correctly frame the new rigged meshes.
    -   Ensure accurate framing for Wide Shots (WS/EWS), Close Ups (CU/ECU) prioritizing correct eyelines, and Over-the-Shoulder (OTS) shots prioritizing correct shoulder framing.

## Non-Functional Requirements
-   **Performance:** The Blender generation script must continue to run headlessly (`blender --background`) and efficiently.
-   **Consistency:** The generated 3D proxies must align with the spatial data defined in the `movie_sequence.json`.

## Acceptance Criteria
-   [ ] The `scene_builder.py` script successfully loads rigged mesh characters based on `asset_registry.json`.
-   [ ] OpenPose JSON files from `@poses` are successfully mapped to the character rigs using Mixamo bone mapping.
-   [ ] The system falls back to primitive models if assets are missing.
-   [ ] All camera types (WS, CU, OTS) correctly frame the characters and their poses.
-   [ ] The output `scene.blend` renders accurate reference images for Nano Banana 2.

## Out of Scope
-   Perfect 3D pose retargeting for arbitrary off-axis camera angles (frontal projection approximation is acceptable for this use case).