# Session Retro: Posture Normalization & Framing Gate Fixes
**Date**: 2026-07-17 · **Depth**: standard · **Project**: LeonNicholls/shots

## TL;DR
Resolved critical camera framing failures by fixing a posture mismatch bug that caused mannequins to be completely hidden in renders, making shot subject resolution in validation gates robust, and mapping character name suffixes dynamically.

## What We Set Out To Do
We set out to fix the remaining camera views and framing issues in the hospital conversation scene. Even with the prior posture-aware camera alignment fixes, shot_06 was failing quality checks, and multiple views were incorrect. We needed to ensure that custom propped postures like `lying_neutral_03` are correctly spawned and bound in Blender.

## The Journey

### Phase 1: Diagnosing the Hidden Mannequin Bug
During our analysis of the logs, we noticed that no postures were being activated (`Activated posture` logs were missing) and Arthur was failing the visibility check because he was completely hidden in the render.
- **Problem**: The screenplay specified Arthur's posture as `"lying"`, but the `bedside_visitor` archetype template only defined `"lying_propped"` and `"standing"`. Because `"lying" != "lying_propped"`, neither variant matched, and both variants were set to hidden.
- **Fix**: Added a `normalize_posture` helper in [render_scene.py](file:///home/leon/Downloads/shots/blender/render_scene.py) to fuzzy-match requested postures to the template's available variants. Also stamped `obj["posture"] = posture_name` on the active mannequin so that custom property checks returned the correct posture instead of defaulting to `"standing"`.
**Key insight**: Mismatches between screenplay-directed postures (e.g. `lying`) and the specific posture names registered in templates (e.g. `lying_propped`) will silently hide mannequins unless normalized.

### Phase 2: Fixing Gate Subject Resolution
Even when the mannequins were visible, validation gates failed because background actors were treated as subjects.
- **Problem**: In [gate-engine.ts](file:///home/leon/Downloads/shots/src/governance/gate-engine.ts), the `subject` of each shot was being fetched from `scene.shots` which lacks a `subject` field, making it evaluate to `undefined` and forcing the gate to treat all actors in the scene as the subject.
- **Fix**: Updated the code to retrieve the subject from `scene.relational_blocking.shots` (using `relShot?.subject`) with a fallback to `shot?.blocking_anchor`.
**Key insight**: Verification gates must query the correct relational blocking schema layer, rather than assuming all fields are available on the flat shot definition.

### Phase 3: Suffix Robustness for Actor Names
- **Problem**: Suffixes on subject identifiers (like `ARTHUR.head` or `ARTHUR.shoulder`) caused exact matching checks like `subject_upper in actor_names` to fail, skipping camera validation checks entirely.
- **Fix**: Made `is_actor_subject` match characters robustly using substrings: `any(act in subject_upper for act in actor_names)`.

### Phase 4: Supporting Custom/Propped Pose Mannequins in Spawner
- **Problem**: In [neutral_actor_spawner.py](file:///home/leon/Downloads/shots/blender/neutral_actor_spawner.py), any posture matching `lying` or `lying_propped` was hardcoded to use `"lying_neutral_01"`. Furthermore, in [archetype_helpers.py](file:///home/leon/Downloads/shots/blender/archetype_helpers.py), posture parsing mapped any asset containing `"lying"` to posture `"lying"`. Thus, even if the user registered `"lying_neutral_03"` for `"lying_propped"`, it was never selected.
- **Fix**: 
  1. Updated [neutral_actor_spawner.py](file:///home/leon/Downloads/shots/blender/neutral_actor_spawner.py) to map `"lying_propped"` to `"lying_neutral_03"` and `"lying"` to `"lying_neutral_01"`.
  2. Updated [archetype_helpers.py](file:///home/leon/Downloads/shots/blender/archetype_helpers.py) to resolve `"lying_propped"` first, preserving it.
  3. Regenerated the templates using the `archetype_generator.py` CLI script to ensure templates inlined the updated helper code.
**Key insight**: Hardcoded fallbacks in spawner utilities bypass custom models in registry manifests; ensure boundaries map specific posture keys to their correct registry counterpart.

### Phase 5: Aligning Lying Mannequin Template Rotation
- **Problem**: In the default `lying_neutral_03.blend` model, the mannequin’s head points toward positive Y (north). When the spawner parented it under `ACTOR_A` empty wrapper, it applied a 180-degree local Z-rotation (a default designed to make standing mannequins face positive Y). Because `bedside_visitor.py`'s `register_posture_variants` defaulted `ACTOR_A`'s yaw to `0.0` inside the template `.blend` file, the mannequin ended up facing negative Y (south, toward the foot of the bed) by default, lying backwards on the bed in the template scene.
- **Fix**: Updated `default_yaw_deg` for `ACTOR_A` from `0.0` to `180.0` in [blender/archetypes/bedside_visitor.py](file:///home/leon/Downloads/shots/blender/archetypes/bedside_visitor.py) and regenerated the template. This rotates the wrapper empty by 180 degrees, canceling out the spawner's 180-degree rotation, and keeping the global mannequin head aligned facing north on the pillow.

---

## Mistakes Made (And What I Learned)
- **Direct String Equality on Postures**: We assumed postures defined in the screenplay would match the template variants exactly. *Lesson*: Always normalize inputs (lowercase, trim, substring or fuzzy match) when bridging distinct system boundary schemas.
- **Invalid Field Queries on Sequences**: Querying `shot?.subject` directly from the parsed sequence shots instead of `relational_blocking` resulted in silent `undefined` returns. *Lesson*: Double-check structural layout definitions in `movie_sequence.json` rather than guessing property names.

## Techniques Worth Remembering
- **Normalizing Postures**: Using a fuzzy normalization pipeline (exact -> substring -> close matches) is a robust pattern for resolving layout archetype constraints.
- **Stamping Properties**: Dynamically stamping runtime properties like `obj["posture"]` on Blender objects keeps metadata evaluations in sync.

## Key Takeaways
1. Always normalize and fuzzy-match inputs when crossing schema boundaries (e.g. screenplay posture to template variant posture).
2. Suffixes on identifiers (e.g. `.head`) must be stripped or substring-matched to avoid breaking check logic.
3. Validate metadata fields against the concrete compiled schemas (like `movie_sequence.json`) rather than assuming field parity across different array structures.
