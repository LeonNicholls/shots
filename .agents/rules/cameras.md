---
trigger: model_decision
description: Camera alignment, visibility frustum projection (snap_world eye/head checks), and posture-aware look-at Z-height rules for Blender staging and camera matching.
---

# Camera Alignment & Visibility

To prevent camera alignment and frustum-validation errors on characters in different positions:
- **Always base visibility frustum checks on target subject positions (eye/head)**: When validating if a camera frames a character, project their eye position (via `snap_world`) instead of their feet/hips origin.
- **Ensure target heights match active postures**: When calculating look-at target heights and offsets, verify the actor's active posture and map their Z coordinates using posture-aware fallbacks rather than default standing constants.
- **Clamp vertical headroom drop on close/moving subjects (`compute_safe_headroom_z_drop`)**: Scale eye-to-look-at vertical drop by camera distance and lens focal length (`max_eye_ndc_offset=0.22`) so close rising or walking subjects keep upper-third headroom during pan tracking; for wide/MWS shots that cannot frame all targets from their current vantage, fall back to an 8-point room-perimeter search (4 corners + 4 wall midpoints).
