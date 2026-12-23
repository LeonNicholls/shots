---
trigger: glob
globs: "blender/**"
---

# Blender Archetypes, Staging & Director 3D Integration

## Scene Archetype Generation

- **Library & Patterns:** The library contains 45 archetypes (`blender/archetypes/`) divided into **face-to-face** (e.g., tables) and **side-by-side** (e.g., car seats, couches) patterns.
- **Builder Registration:** All builder functions use decorators (`@register_set`, `@register_asset`, `@register_dressing`) from `blender/registry.py`. Run `npm run doctor` to validate registration consistency.
- **Smart Helpers:** For placements, use `seat_actor` and `stand_actor` in `archetype_helpers.py`. They ensure yaw safety via `yaw_to_face(actor_xy, target_xy)`. Never hardcode `yaw_deg` or placement constants.
- **Smart Camera Pairs:** Use smart camera helpers (e.g., `add_ots_pair_smart`, `add_cu_pair_smart`) from `blender/archetypes/_camera_kit.py`. These derive positions from eyeline-based geometry and use posture-aware constants (`SHOULDER_DROP`, `EYE_FALLBACK_Z`) and a codified lens cheat sheet (`lens_for_distance`).
- **OTS Framing Constants:** Validated OTS framing offsets are defined in `blender/archetypes/_camera_kit.py`: `OTS_BEHIND_DEFAULT_M`, `OTS_LATERAL_DEFAULT_M`, with clamping via `clamp_ots_offset()`. Never hardcode OTS camera positions.
- **Camera Roles (`use_for` tags):** Differentiate camera intent carefully. Dirty MCUs use `["dialogue_exchange", "reaction"]`, clean MCUs use `["isolation", "internal_moment"]`, clean CUs use `["emotional_climax", "revelation"]`, and OTS use `["dialogue_exchange", "confrontation"]`.
- **Off-axis Actors:** Clean cameras inherently focus on one actor. The off-axis actor is hidden visually but present acoustically by using `hide` tagging (e.g., `ACTOR_B:render+shadow`).
- **Modularity:** Archetypes are generated modularly from `blender/archetypes/` into `templates/<id>/`. The output includes a `source.py` which is a fully valid, self-contained Python snapshot that inlines all dependencies. Test offline structural integrity using `npm run test:smoke` (`blender/tests/test_golden_smoke.py`).

## Rigging & Beat Pre-Positioning Invariants

- **Neutral Spawner Rig & Constraint Integrity:** MakeHuman / Mixamo template `.blend` models export armatures (`Human.rig`) with pose bone constraints (`Copy Location`/`Copy Rotation` on `mixamorig:Hips`) targeting template objects (`Armature`). When duplicating neutral human hierarchies in `neutral_actor_spawner.py`, pose bone constraint targets MUST be remapped to the duplicated armature and stale external template constraints pruned. Otherwise, local bone constraints will counteract parent Empty transforms and snap character meshes back to origin `(0,0,0)`.
- **Pre-positioning & Implicit Opening Beats:** Implicit opening beats (e.g. `beat_1`) without explicit actor lists must seed `last_known_state` with `first_positions` and invoke `apply_beat` on Frame 1 so characters inherit explicit non-origin slot zone coordinates from the establishing shot onward.

## Director Pipeline & 3D Set Generation Integration Standards

- **Cycles OptiX as Beauty Pass Standard for Director:** Default director rendering from EEVEE to Cycles with OptiX GPU acceleration (128 samples, OptiX denoiser, AgX view transform). Generates true contact shadows, soft ambient occlusion under desks, and realistic emission bounce onto character mannequins in ~3.8s–4.5s per frame on RTX 4090. Flat-emission character ID passes are preserved instantaneously via render state caching and restoration.
- **Auto-Generated Action-Zone Coverage Camera Kits:** During Phase 5 (Finalization), sets automatically generate comprehensive cinematic coverage suites from action zone snap points: conversational OTS pairs with safe lateral/behind offsets (`clamp_ots`), clean close-ups (50mm/85mm) along eyelines, 35mm two-shots, and solo MCUs/profiles. All cameras carry `shot_type`, `use_for`, and `target_zone` metadata custom properties.
- **Raycast Camera Background Ground Truth:** Scene finalization casts ray cones (9 samples across 70% sensor area) into 3D geometry to determine dominant wall, visible features, window status (`SOLID INTERIOR WALL` vs window presence), and lighting ambiance. Injected into `[BACKGROUND FIDELITY & ARCHITECTURAL TRUTH]` in the prompt optimizer to prevent diffusion models from hallucinating windows or exterior horizons on solid interior walls.
- **Coordinated Practical Lighting Rigs (Day/Night Presets):** Sets structure lights into `03_Lighting/Lighting_Day` and `03_Lighting/Lighting_Night` collections. The director setup and render stages automatically toggle the active lighting state based on screenplay scene sluglines (`- DAY` vs `- NIGHT`).
- **AST-Based Catalog Duplicate Enforcement Gate:** `catalog_lint.py` inspects candidate scripts and rejects duplicate primitive meshes that overlap with imported 3D GLB catalog assets (`CATALOG_DUPLICATE_ERROR`). Verified automatically during `write_blender_script`, `patch_blender_script`, Phase 2->3 transitions, and `blender/doctor.py` Check 10.
- **Dedicated 3D Flashback Sets & Multi-Set Setup Reports:** In multi-set productions, flashback/montage scenes with their own `standing_set_id` (all beats `mode: montage`) stage characters, room masters, and placed props in 3D instead of collapsing into set-free 2D `is_montage` (only pure unmodeled `&MOTIF` inserts remain `is_montage: true`). Parser/compiler tag `(V.O.)`/`(O.S.)` cues with `dialogue.off_screen: true`, allowing `flashback_only` characters to spawn/block in dedicated flashback sets while excluding off-screen narrators from on-camera placement. Multi-set `director_setup.py` runs write per-set `setup_qa_report_<set_id>.json` files and merge all sets into aggregate `setup_qa_report.json` alongside `setup_manifest.json`.
