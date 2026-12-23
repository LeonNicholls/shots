# Specification: Update Scene Building Logic

## Overview
Update the core scene building logic to integrate new assets and character poses introduced in `blender/asset_builders.py`, `blender/props_library.blend`, and `blender/props_library.manifest.json`. This ensures that all shots generated for every scene utilize the expanded library of props and the three new character poses.

## Functional Requirements
1. **Scene Builder Integration**: Update the main scene compiler to invoke the new asset builders and character pose logic during shot setup.
2. **Asset Loader Updates**: Modify the asset loading and registry logic to parse and load the updated `props_library.manifest.json` and `props_library.blend`.
3. **Proxy Generation**: Ensure the logic for translating JSON scene data into 3D space correctly places the new assets and applies the character poses.
4. **Explicit Pose Selection**: The system must extract the specific pose for each character from the Scene Bible JSON and apply it during shot setup.
5. **Robust Fallbacks**: Implement a fallback mechanism that reverts to simple shape fallbacks (as defined in the tech stack) if a requested asset or pose fails to load, ensuring the scene generation process continues smoothly.

## Non-Functional Requirements
- Maintain backward compatibility with existing scenes that do not specify the new poses.
- Ensure the updated asset loading logic does not significantly degrade performance during scene setup.

## Acceptance Criteria
- [ ] The `props_library.manifest.json` is successfully parsed, and new assets are available in the scene builder.
- [ ] Characters in generated shots exhibit the 3 new poses when explicitly requested in the Scene Bible JSON.
- [ ] If an asset or pose is missing or fails to load, the system gracefully falls back to simple shape placeholders without crashing.
- [ ] The scene building pipeline successfully generates a 3D proxy scene using the new logic.

## Out of Scope
- Modifying the AI models (Ollama/ComfyUI) used for generation.
- Generating new poses or assets beyond what is provided in the updated `asset_builders.py` and `props_library.blend`.