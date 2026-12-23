# Implementation Plan: Update Scene Building Logic

## Phase 1: Asset Loader & Registry Updates
- [x] Task: Write tests for updated asset loading logic (parsing new manifest format, handling missing assets) 187875e
- [x] Task: Implement updates to `blender/asset_loader.py` to parse the expanded `props_library.manifest.json` and load assets from `props_library.blend` 187875e
- [x] Task: Implement robust error handling in `asset_loader.py` to fall back to simple shapes if an asset fails to load 187875e
- [x] Task: Conductor - User Manual Verification 'Asset Loader & Registry Updates' (Protocol in workflow.md) 187875e

## Phase 2: Pose Selection Logic
- [x] Task: Write tests for pose extraction logic from Scene Bible JSON c38174b
- [x] Task: Implement logic to read character poses from the Scene Bible JSON and map them to the 3 new poses in `blender/asset_builders.py` c38174b
- [x] Task: Implement fallback to default neutral pose or simple shape if a specified pose is invalid or missing c38174b
- [x] Task: Conductor - User Manual Verification 'Pose Selection Logic' (Protocol in workflow.md) c38174b

## Phase 3: Scene Builder & Proxy Generation Integration
- [x] Task: Write integration tests for the `scene_builder.py` assembling a full scene with new assets and poses c38174b
- [x] Task: Update `blender/scene_builder.py` and proxy generation logic to use the new asset builders and apply the extracted character poses to the 3D proxies c38174b
- [x] Task: Verify end-to-end proxy generation for a sample scene containing characters with different poses and new props c38174b
- [x] Task: Conductor - User Manual Verification 'Scene Builder & Proxy Generation Integration' (Protocol in workflow.md) c38174b