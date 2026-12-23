# Specification: Simple Shape Character Fallback

## Overview
The current implementation using OpenPose poses (in the `@poses` folder) and rigged meshes (`@blender/female_base_mesh.blend`, `@blender/male_base_mesh.blend`) is not working as expected. This track will remove these dependencies and strictly fall back to the existing character representation using simple shapes (a collection of shapes for each character, without needing to distinguish between them).

## Functional Requirements
1.  **Remove Rigged Meshes:** Delete the rigged base meshes (`female_base_mesh.blend`, `female_base_mesh.blend1`, `male_base_mesh.blend`, `male_base_mesh.blend1`) from the `blender/` directory.
2.  **Remove OpenPose Data:** Delete the `poses/` directory and all associated OpenPose JSON and PNG files.
3.  **Refactor Blender Scripts:** Update existing Blender Python scripts (e.g., `load_and_pose_character.py`, `pose_retarget.py`, `scene_builder.py`) to remove all logic related to loading rigged meshes, parsing OpenPose data, and retargeting poses.
4.  **Enforce Simple Shape Fallback:** Ensure that the 3D scene generation pipeline exclusively uses the current simple shape fallback design (a collection of basic shapes) for all characters. Characters do not need to be visually distinguished from one another.

## Non-Functional Requirements
- **Code Cleanliness:** Ensure no dead code or unused imports remain after the removal of the pose and mesh logic.
- **Maintainability:** The remaining fallback logic should be clear and concise.

## Acceptance Criteria
- The `poses/` folder is successfully deleted.
- The `.blend` and `.blend1` base mesh files are removed.
- Running the scene generation pipeline (e.g., `scene_builder.py` or related entry points) successfully creates a 3D scene where all characters are represented by collections of simple shapes.
- No errors or warnings related to missing poses, meshes, or retargeting logic occur during pipeline execution.