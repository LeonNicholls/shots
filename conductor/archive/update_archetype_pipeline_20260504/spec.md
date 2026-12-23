# Specification: Update Blender Archetype Generating Pipeline

## Overview
Update the Blender scene archetype pipeline so that the generated source code (`source.py`) saved in the template directories is a standalone Python script intended to be run within the Blender IDE. Currently, `source.py` is simply a copy of the headless generator script (`archetype_generator.py`). The new script will allow users to load the archetype in Blender, make manual adjustments to the script, and re-run it directly in the IDE to regenerate the scene.

## Functional Requirements
- **Standalone Script Generation**: The pipeline must generate a `source.py` script that contains all necessary logic to build the scene without requiring external imports from the `blender/` project module.
- **IDE Execution Context**: The generated script must be designed to run from the Blender Scripting workspace.
- **Scene Clearing**: The generated script must clear the entire existing scene data before executing the regeneration logic.
- **Absolute Asset Paths**: The script must hardcode absolute paths for all required assets (e.g., models, manifest files) to ensure successful loading regardless of Blender's current working directory.
- **Full Fidelity**: The script must encompass all aspects of the headless generation, including render settings, camera setups, animations, and material configurations.

## Non-Functional Requirements
- Ensure the generated Python script is formatted correctly and is readable so users can easily find parameters to tweak.

## Acceptance Criteria
- Generating a new archetype template results in a `source.py` that differs from `archetype_generator.py`.
- Running the generated `source.py` inside an open Blender instance successfully reconstructs the complete archetype scene.
- The `source.py` requires no external project dependencies to execute.
- Running the script a second time successfully clears the first scene and regenerates it without duplication errors.