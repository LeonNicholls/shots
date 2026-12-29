# Shots Pipeline Failure Modes & Lessons Learned

## Table of Contents

1. [Screenplay (.nss.md), Shotlist & Manifest Synchronization](#1-screenplay-nssmd-shotlist--manifest-synchronization)
2. [Blender 3D Staging, Rigging & Scene-Per-Shot Architecture](#2-blender-3d-staging-rigging--scene-per-shot-architecture)
3. [Automated 3D Set Generation (blender/sets/generator/)](#3-automated-3d-set-generation-blendersetsgenerator)
4. [Image Styling, Mannequin Inpainting & Visual QA](#4-image-styling-mannequin-inpainting--visual-qa)
5. [Video Motion, Audio Sync, Rough-Cut Edit & VRAM](#5-video-motion-audio-sync-rough-cut-edit--vram)
6. [Video Village Web UI (src/village/)](#6-video-village-web-ui-srcvillage)

---

## 1. Screenplay (.nss.md), Shotlist & Manifest Synchronization

- **1-to-1 Manifest Synchronization (`director_sequence.json` vs `render_manifest.json`):**
  - **Symptom:** An insert shot inherits dialogue or a long duration from an adjacent shot, or `director style`/`motion` maps the wrong camera render to a shot.
  - **Root Cause:** Re-parsing or running coverage validation (`CoverageValidator`) injected or deduplicated shots in `director_sequence.json` without re-running `director setup` / `director render`, causing an off-by-one shift against `render_manifest.json`.
  - **Fix:** Ensure `director_sequence.json` and `render_manifest.json` match 1-to-1 in `shot_id`, `shot_type`, `subject`, duration, and frame count. Run `scripts/diagnose_movie_run.py <movie_id>` to verify alignment.
- **Shot ID Normalization:**
  - **Symptom:** CLI `--shot 34` or `--shot shot_34` skips the target shot silently.
  - **Root Cause:** Shot IDs in `director_sequence.json` are zero-padded (`shot_034`).
  - **Fix:** Always normalize shot IDs via `matchShotId` (supporting `34`, `shot_34`, `shot_034`) and log valid shot IDs when no match is found.
- **Implicit Opening Beats & Origin `(0,0,0)` Spawning:**
  - **Symptom:** In Shot 1 (establishing wide), characters appear clumped at room origin `(0,0,0)` instead of their starting furniture zones.
  - **Root Cause:** Implicit opening beats (e.g., `beat_1`) lacked explicit actor lists and failed to seed `last_known_state`.
  - **Fix:** Seed `last_known_state` with `first_positions` and invoke `apply_beat` on Frame 1 so characters inherit explicit non-origin action zone coordinates from the opening frame onward.
- **Conflicting `actors` Overrides on Beat-Referenced Shots:**
  - **Symptom:** Schema validation fails or shot-level actor placements override beat-level relational blocking.
  - **Root Cause:** A shot referencing a global `beat` also carried a shot-specific `actors` array.
  - **Fix:** Strip shot-specific `actors` overrides from beat-referenced shots via the deduplication sanitizer.
- **Cross-Set Zone Carryover False Positives (`ContinuityStateMachine`):**
  - **Symptom:** Multi-set episodes flag valid action zones as invalid or warn that an actor jumped across unrelated sets.
  - **Root Cause:** Zone ownership and actor state were checked globally instead of scoped to the active set/scene.
  - **Fix:** Scope actor state and allowed zones per set/scene (`beatSceneMap`, `explicitSetZones`, `observedSetZones`), and pass `endBeatId` to `validateShotBlocking()` so valid forward `beat -> end_beat` zone/posture transitions pass cleanly.
- **Off-Screen-Only `V.O.`/`O.S.` Speakers Leaking Into 3D Blocking:**
  - **Symptom:** Remote/phone speakers who never appear on camera get placeholder `dna:`/`wardrobe_default` entries and spawn inside 3D sets.
  - **Root Cause:** Per-scene export did not track episode-wide on-camera vs. off-screen-only cues.
  - **Fix:** Track episode-wide cues in `export_episode_to_nss()` to emit `presence: voice_only` (stripping placeholder `dna:`/`wardrobe_default`), backed up by `compileFull()` in `scripts/generator/compile.ts` promoting unblocked off-screen-only speakers to `presence: "voice_only"`.

---

## 2. Blender 3D Staging, Rigging & Scene-Per-Shot Architecture

- **MakeHuman / Mixamo Rig Constraint Snap-to-Origin Bug (`neutral_actor_spawner.py`):**
  - **Symptom:** Moving a character's parent Empty moves the Empty, but the character mesh snaps back to world origin `(0,0,0)` or twists unnaturally.
  - **Root Cause:** Template `.blend` armatures (`Human.rig`) carry pose bone constraints (`Copy Location` / `Copy Rotation` on `mixamorig:Hips`) targeting the original template `Armature`.
  - **Fix:** When duplicating neutral human hierarchies in `neutral_actor_spawner.py`, remap all pose bone constraint targets to the duplicated armature and prune stale external template constraints.
- **Animated Beat Orientation Detection (Child Armature vs Root Empty):**
  - **Symptom:** `metadata.json` reports the wrong camera-relative orientation (e.g. `front` instead of `profile` or `back`) on animated beats.
  - **Root Cause:** When characters animate across beats, keyframes modify the child `Armature` (`Char_NAME.rig`), while the parent collection root Empty (`Char_NAME`) stays stationary at `(0,0,0)`.
  - **Fix:** In `render_markers.py` and `render_scene.py`, always resolve `trans_obj = armature_obj or mesh_primary or actor_obj` before computing `actor_fwd` and camera-space yaw.
- **Render Pass Ordering — ID Pass Material Contamination:**
  - **Symptom:** Beauty renders suddenly show flat neon red/green/blue emission mannequins instead of shaded surfaces.
  - **Root Cause:** `_render_id_pass` replaces mannequin materials with flat emission materials. On Library Override mesh objects, material restoration can silently fail because `mesh_obj.data.materials` points to linked read-only mesh data.
  - **Fix:** **Always render `beauty` + `depth` passes for ALL frames before any `id_pass` renders.** Never interleave beauty and ID passes inside a frame loop.
- **Keyframes Silently Discarded on Linked Objects (`shot_scene_builder.py`):**
  - **Symptom:** `keyframe_insert()` returns `True`, but character or camera positions reset after saving the `.blend` file.
  - **Root Cause:** `bpy.data.objects` contains both Library Override objects and linked originals (`o.library is not None`). Keyframes on linked objects are silently discarded on save.
  - **Fix:** Always filter with `if o.library is not None: continue` before keyframing.
- **Blender 5.1+ GUI Camera Grab Blocked on Library Overrides:**
  - **Symptom:** Pressing `G` to move a camera in Blender GUI does nothing in a derived shot `.blend` file.
  - **Root Cause:** Blender 5.1+ prevents interactive viewport transform edits on Library Override cameras.
  - **Fix:** Override cameras, then immediately call `make_local(type='SELECT_OBJECT')` so cameras are fully local objects.
- **Collection Membership Gotcha (`Master_Set`):**
  - **Symptom:** Objects added to `base_scene.blend` in Blender GUI are invisible in derived shot files.
  - **Root Cause:** Blender places newly added/duplicated objects into the root Scene Collection by default, whereas shot files only link `Master_Set`.
  - **Fix:** Ensure `Master_Set` is the active collection before adding objects, or move them into `Master_Set`.
- **Render Content-Hash Caching:**
  - **Symptom:** Editing a Blender script or `.blend` file and re-running `render` produces no change in `beauty.png`.
  - **Root Cause:** `render_scene.py` and `render_markers.py` compute a content hash and skip rendering if `metadata.json` matches.
  - **Fix:** Pass `--force-render` when debugging Blender staging, camera, or lighting changes.
- **Beat-Transition Silent Teleports & Mid-Air Sits (`start_zone == zone`):**
  - **Symptom:** On beat-transition shots, present actors teleport or sit mid-air, or newly arriving actors inherit an unrelated zone from an earlier scene.
  - **Root Cause:** When NSS omits an explicit `from -> to` arrow, `continuity_state.json` stores `start_zone == zone`.
  - **Fix:** Route transition origin resolution through `resolve_transition_start_zone()` (prefer `origin_actor["zone"]` for present actors; stay at target `start_zone`/`end_z` when `is_absent_start=True`).
- **Adjacent ActionZone Actor Overlaps After Furniture Pushout:**
  - **Symptom:** Characters placed at nearby ActionZones (e.g. bar counter vs. adjacent bar stool) overlap (`< 0.45m` XY) after furniture collision pushout moves them without checking actor-vs-actor separation.
  - **Root Cause:** Per-actor obstacle resolution did not enforce pairwise separation across actors.
  - **Fix:** Run `resolve_actor_overlap_xy()` in QA Check 2 across `start_frame..end_frame` (moving standing before sitting to `>= 0.55m`, respecting `room_bounds`, furniture obstacles, and zone anchor distance) rather than mutating canonical `blender/sets/*.blend`.
- **Blender 5.3+ `Material.use_nodes` Deprecation Warning:**
  - **Symptom:** Setup logs emit deprecation warnings when assigning `mat.use_nodes = True`.
  - **Root Cause:** Blender 5.3 initializes material node trees by default and deprecates unconditional `use_nodes` writes.
  - **Fix:** Guard with `if mat.node_tree is None and hasattr(mat, "use_nodes"): mat.use_nodes = True`.

---

## 3. Automated 3D Set Generation (`blender/sets/generator/`)

- **Dynamic Surface Grounding (Never Hardcode Tabletop Z):**
  - **Symptom:** Desktop props (monitors, lamps, mugs, mixers) float above or sink into desks and tables.
  - **Root Cause:** Hardcoded static `Z` coordinates (`z = 0.75`) fail when catalog furniture has varying heights or scale factors.
  - **Fix:** Always compute resting coordinates dynamically via `get_object_top_z(surface_obj)` and `place_on_surface(prop_obj, surface_obj, offset_xy, z_padding=0.001)` in `scene_lib.py`.
- **Catalog-First Asset Discovery & AST Gate (`CATALOG_DUPLICATE_ERROR`):**
  - **Symptom:** `catalog_lint.py` or `npm run doctor` (Check 10) rejects a builder script.
  - **Root Cause:** Script built procedural primitive meshes (`cube`, `cylinder`) for props, doors, or light fixtures that exist in `asset_catalog.json`.
  - **Fix:** Query `query_asset_catalog` / `search_asset_catalog` first and use `import_glb_asset()` or catalog-backed helpers (`add_door`, `add_fluorescent_fixture`).
- **Wall Catalog Asset Orientation (`-Y` Front vs `+Y` Normal):**
  - **Symptom:** Wall-mounted assets (clocks, corkboards, vents, outlets, blinds) face into the drywall with their backplate showing.
  - **Root Cause:** `_wall_normal_yaw(normal)` aligns the root Empty's `+Y` axis into the room, whereas glTF catalog assets are authored facing `-Y`.
  - **Fix:** Rotate the child asset by `180°` around Z (`rotation_z = 180.0`) and offset `Y ∈ [0.002, 0.0025]` flush with the wall.
- **Wall Interval Exclusivity (`WallRegistry`):**
  - **Symptom:** Corkboards, shelves, doors, baffles, or radiators overlap along a wall (`> 0.05m` collision in `validate_scene_integrity()`).
  - **Fix:** Maintain disjoint 1D coordinate intervals along the host wall axis (`X` or `Y`) with `≥ 0.15m` clearance and register custom perimeter items via `register_wall_item(...)`.
- **Cardinal Snapping & Two-Phase Orientation Validation Order:**
  - **Symptom:** Desks or conference tables rotate diagonally (e.g. `-14°`) into the room, or desktop monitors swing off the desk edge after orientation validation.
  - **Root Cause:** Continuous `atan2` point-at aiming was applied to large furniture when chairs were slightly offset, or tabletop props were oriented before the parent desk was rotated.
  - **Fix:** Use `orient_to_face(prop, target, cardinal=True)` (`0°, 90°, 180°, 270°`) for large furniture. In `validate_scene_integrity()`, always orient large furniture first (`validate_desk_chair_facing`), update the view layer, and then orient tabletop equipment (`validate_interactive_prop_facing`).
- **Window Backdrops & Electronic Screen UV Remapping:**
  - **Symptom:** Window backdrop shows zoomed-in sky clouds or appears inside the room; monitor screens appear blank white or upside-down.
  - **Fix:** Place `add_window_backdrop` strictly outside exterior walls (disambiguated via dot product against room center `(0,0)`) with 1:1 UV remapping (`u = co.x + 0.5, v = co.z + 0.5, box_projection=False`). Use `apply_screen_texture` for bounding-box vertex UV remapping on electronic displays.
- **Blender Python Parenting Variable Shadowing:**
  - **Symptom:** Child objects inherit wrong world transforms or fail to parent.
  - **Root Cause:** Internal variable `parent = os.path.dirname(...)` shadowed the `parent` object parameter, or local coordinates were assigned before `obj.parent = parent`.
  - **Fix:** Never shadow `parent`, and always assign `obj.parent = parent` before setting local location/rotation.

---

## 4. Image Styling, Mannequin Inpainting & Visual QA

- **Headless 3-Panel Character DNA Sheets & Emotion Stripping:**
  - **Symptom:** Wide shots render blurry/distorted faces, or turnaround sheets depict crying/grimacing/monochrome characters.
  - **Root Cause:** Diffusion models copy facial features from the small full-body panel instead of the close-up portrait, or script emotions/muted-tone keywords leaked into the turnaround prompt.
  - **Fix:** Left panel (front full-body) must be **headless (neck-down only)** so facial identity comes exclusively from the right-hand 3/4 portrait panel. `PromptSanitizer.sanitizeCharacterDna()` must strip transient emotions and mandate full natural color photography.
- **Sequential Inpainting Turn Isolation (`MannequinEditor`):**
  - **Symptom:** Replacing the second or third character mannequin alters the first already-rendered character or regenerates room furniture.
  - **Root Cause:** Prompt lacked strict turn isolation constraints, or `VisualQAGate.inspectCharacterReplacement` was bypassed.
  - **Fix:** Replace one colored placeholder per turn (farthest to closest), strictly forbidding modifications to already-photorealized characters or background architecture. Inspect `turns/qa_report.json` when QA fails.
- **Prop vs. Character Insert Discrimination:**
  - **Symptom:** A macro prop `INSERT` shot hallucinates a full human face or body in the frame, or a hand interaction uses generic clothing (`"a person's hand in a suit"`).
  - **Fix:** Pure prop inserts must cull background mannequins in Blender and output `[CHARACTER INVENTORY: 0 HUMANS IN FRAME]`. Character-prop interaction inserts must explicitly name the character, specify their exact DNA sleeve/wardrobe, and restrict motion to only the hand/forearm entering the tight insert frame.
- **Raycast Camera Background Ground Truth:**
  - **Symptom:** Close-up against an interior wall hallucinates windows, glass partitions, or a city skyline behind the actor.
  - **Fix:** Verify `metadata.json` / raycast backdrop status injects `SOLID INTERIOR WALL` into `[BACKGROUND FIDELITY & ARCHITECTURAL TRUTH]`, forbidding exterior windows.
- **Prompt Optimizer Persistent Disk Cache:**
  - **Symptom:** Editing prompt templates in TypeScript or `references/Prompting_Guide_*.md` seems to have no effect on generated prompts.
  - **Root Cause:** `PromptOptimizer` caches rewritten prompts in `output/.cache/prompts/<sha256>.json`.
  - **Fix:** Check if cache keys include the modified upstream string, pass `--no-optimize-prompts` to test raw prompts directly, or clear stale entries in `output/.cache/prompts/`.

---

## 5. Video Motion, Audio Sync, Rough-Cut Edit & VRAM

- **Single-Frame Static Shots Must Be Tagged `static`:**
  - **Symptom:** Background walls warp, furniture slides, or dolly-zoom/vertigo artifacts appear on a static shot in LTX 2.5 / Veo.
  - **Root Cause:** Blender rendered a single static frame (`end_frame: null`), but `director_sequence.json` specified a non-static `camera_movement` (e.g. `slow_dolly_in`), forcing the diffusion model to invent camera motion without an end-frame anchor.
  - **Fix:** Whenever `end_frame` is `null`, set `camera_movement` to `"static"`. When `end_frame !== null`, use explicit directional rotation/tracking vectors rather than generic verbs.
- **In-Frame Character Isolation & Posture Persistence:**
  - **Symptom:** Seated characters stand up mid-shot, or off-screen scene characters materialize in the background.
  - **Fix:** Filter `[CAST_FIXED]` strictly to `metadata.json:characters_in_frame`. Enforce `[POSTURE & STANCE PROTECTION]` so seated characters stay seated throughout the shot.
- **ComfyUI LTX 2.5 CUDA OOM on 24GB RTX 4090:**
  - **Symptom:** CUDA Out of Memory during VAE decode on takes longer than 7–9 seconds (180+ frames).
  - **Fix:** Ensure `VAEDecodeTiled` in `comfy/image_to_video_ltx.json` uses `temporal_size: 64` and `temporal_overlap: 8`, and disable local Gemma prompt expander nodes in ComfyUI workflows.
- **Lip-Synced Native Audio & Chatterbox Voice Conversion:**
  - **Symptom:** Character speaks with a random voice, or fallback TTS starts at `t = 0.0s` out of sync with mouth movements.
  - **Root Cause:** Video models (LTX 2.5, Veo) synthesize real spoken dialogue with synchronized mouth articulation.
  - **Fix:** Check `hasAudioStream(rawVideoPath)` and run Chatterbox Voice Conversion (`comfy/video_to_audio_vc.json`) against `char.voice_ref_wav` resolved via `resolveVoiceRef()`.
- **No Video Duration Truncation in `ShotAssembler`:**
  - **Symptom:** Spoken dialogue at the end of a generated video take is cut off mid-word.
  - **Root Cause:** Passing `durationSeconds` to `ShotAssembler.assembleShot` appends `-t <sec>` to FFmpeg, truncating takes that ran slightly longer (e.g. `5.04s` vs `4.5s`).
  - **Fix:** Never pass `durationSeconds` for generated video takes; rely on FFmpeg `-shortest` so the full video take and dialogue audio are preserved.

---

## 6. Video Village Web UI (`src/village/`)

- **Silent Click Failures in Browser:**
  - **Root Cause:** Native blocking dialogs (`alert`, `confirm`, `prompt`) are silently suppressed by browser popup blockers.
  - **Fix:** Never use native blocking dialogs; use non-blocking custom DOM overlays or direct actions.
- **Grid Flickering or Stale Previews on SSE Updates:**
  - **Root Cause:** Rebuilding `grid.innerHTML = ''` on every SSE message or reusing cached image URLs without checking disk `mtimeMs`.
  - **Fix:** Reconcile DOM nodes in-place by `shot-card-${shot.shot_id}` and append `&cb=${Date.now()}` only when server `media_mtime` (`fs.statSync().mtimeMs`) changes. Inspect `server_jobs.json` and job `.log` files for background task failures.

