# Session Retro: Bedside Visitor Positioning & Camera Alignment Fixes
**Date**: 2026-07-17 · **Depth**: standard · **Project**: LeonNicholls/shots

## TL;DR
We resolved critical character positioning, mannequin rotation, and camera alignment bugs in the hospital bedside visitor scene. The key takeaway is that when dealing with non-standing postures (like lying flat), both camera target tracking and visibility math must dynamically adjust to posture heights instead of assuming default standing/seated origins.

## What We Set Out To Do
At the start of the session, the hospital scene storyboard was severely broken:
1. Mannequins were not spawning or placing correctly on furniture (e.g. both in sitting poses, patient not in bed).
2. The lying patient mannequin (Arthur) was pre-rotated sideways on the bed, and the standing visitor (Ben) faced away from the bed.
3. Close Up and Over-the-Shoulder cameras pointed at empty corners/walls, missing the mannequins completely, which caused the visibility checker to reject them and fall back to the master view.

## The Journey

### Phase 1: Decoupling Z-Heights & Lock Posture Rotations
We analyzed how the system resolved Z-heights and actor rotations on furniture sets. We found that actors were being placed on the floor plane and then double-translated, or had their rotations forced to face targets, causing lying actors to spin sideways on beds.
* **Fixes implemented**:
  * Locked rotation updates for `lying` and `seated` postures in `beat_resolver.py` so they preserve the default spawned/bed-aligned yaw orientation.
  * Set `face_target=None` for Arthur's initial spawn in `bedside_visitor.py` so he aligns flat along the bed's long axis.
  * Mapped lying postures in `neutral_actor_spawner.py` to `lying_neutral_01.blend` assets to avoid using the wrong mannequin models.
* **Key insight**: Standard action-zone snapping can conflict with coordinate rotation overrides; furniture-bound actors must lock their yaw rotations to their furniture anchors and skip active look-at rotations.

### Phase 2: Deferred Camera Parenting Fix
When we generated storyboard frames, the OTS and CU cameras still pointed at empty corners. We queried their locations in `scene_bound.blend` and found they had `parent = None`, leaving them in world coordinates rather than aligning with the standing set's action zone empty.
* **Fixes implemented**:
  * Discovered that camera parenting was running too early in `_align_to_action_zone` before `build_fn` (which instantiates the cameras) was called.
  * Moved the template camera/light parenting loop to the end of `_build_with_standing_set` in `render_scene.py` so it correctly binds all newly instantiated cameras to the midpoint empty.
* **Key insight**: Sequence order of operations in dynamic asset instantiation is critical; template cameras must be spawned before any parenting checks run.

### Phase 3: Posture-Aware Camera Alignment & Visibility
Even with parenting resolved, close-up cameras targeting the lying patient were still failing visibility checks and falling back. We found two separate posture mismatch issues:
1. **Camera Heights**: Close-up camera heights were based on the template (which assumes a standing patient). When the patient lies down, the target shifts down by ~1 meter but the camera height remained static.
2. **Origin Projection**: The visibility checker (`_check_actor_visibility`) projected the actor's coordinate origin (feet/hips). For a lying actor, their origin is far outside a Close Up framing of their face, failing the frustum check.
* **Fixes implemented**:
  * Implemented a dynamic camera height shift in `render_scene.py` that scales camera Z-height with the target actor's posture eye shift.
  * Refactored `_check_actor_visibility` to project the actor's world eye position (via `snap_world`) instead of their origin, and updated frustum checks to be posture-aware (lying, seated, standing height spans).
  * Added fallback constants for the `"lying"` posture (`EYE_FALLBACK_Z = 0.10` and `SHOULDER_DROP = 0.0`) in `archetype_helpers.py`.
* **Key insight**: Frustum visibility validation must track the actual visual focus point (the head/eyes) rather than raw coordinate origins, especially for non-standing actors whose bodies extend horizontally.

## Mistakes Made (And What I Learned)
- **Hardcoded height assumptions**: The visibility checker assumed a vertical height span of `1.2` to `1.8` meters for all actors. This broke completely for horizontal lying actors. *Lesson learned*: Always query the active posture and map height checks to posture-appropriate bounds.
- **Premature parenting execution**: Parenting was applied to set-level cameras before the archetype template script ran. *Lesson learned*: Always run template parenting after the main builder execution block has completed.

## Techniques Worth Remembering
- **Dynamic Eye-Target Projection**: Projecting the actor's resolved `eye_world` position (instead of origin coordinates) is the most robust way to validate framing for close-ups, medium close-ups, and OTS cameras across arbitrary postures.

## Key Takeaways
1. Non-standing actor postures (lying, seated) require custom camera offset translations to align with the adjusted target eye Z-heights.
2. Lightweight visibility frustum validation must center its checks on the active subject region (head/face) instead of the actor's ground origin to prevent false camera rejection.
3. Lock furniture-bound actor rotations to their spawned orientation to avoid twisting body structures relative to their anchors.
