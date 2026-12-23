---
trigger: model_decision
description: Camera alignment, visibility frustum projection (snap_world eye/head checks), and posture-aware look-at Z-height rules for Blender staging and camera matching.
---

# Camera Alignment & Visibility

To prevent camera alignment and frustum-validation errors on characters in different positions:
- **Always base visibility frustum checks on target subject positions (eye/head)**: When validating if a camera frames a character, project their eye position (via `snap_world`) instead of their feet/hips origin.
- **Ensure target heights match active postures**: When calculating look-at target heights and offsets, verify the actor's active posture and map their Z coordinates using posture-aware fallbacks rather than default standing constants.
