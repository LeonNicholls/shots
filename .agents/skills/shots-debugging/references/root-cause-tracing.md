# Root Cause Tracing in the Shots Pipeline

## Overview

Bugs in a multi-stage generative pipeline often manifest far downstream from where they were introduced (e.g., an insert shot speaking dialogue in `final_movie.mp4`, a character rendered at `(0,0,0)` in `beauty.png`, or a static room warping during `motion`). Fixing where the symptom appears wastes time and corrupts pipeline contracts.

**Core principle:** Trace backward across pipeline phase boundaries until you find the original trigger, then fix at the source.

## Backward Tracing Across the Shots Stack

When a symptom appears in output media or tests, trace backward layer by layer:

```
Layer 5: Rough-Cut / Assembled Video (edited_movie.mp4, final_shot.mp4, edl.json)
  ↑  Check: Did ShotAssembler pass `-t`? Did RoughCutEditor trim handles or drop unstyled shots?
Layer 4: Motion & Audio (motion.mp4, speech.mp3, optimized video prompt)
  ↑  Check: Was camera_movement 'static' when end_frame is null? Did rawVideoPath have native audio?
Layer 3: Styling & MannequinEditor (styled_base.png, turns/qa_report.json, output/.cache/prompts/)
  ↑  Check: Which turn failed in turns/? What did id_pass.png and metadata.json report?
Layer 2: Blender 3D Staging & Render (beauty.png, id_pass.png, metadata.json, setup_qa_report.json)
  ↑  Check: Are character/camera coordinates right in metadata.json? Was render skipped by hash cache?
Layer 1: Screenplay & Shotlist (director_sequence.json, continuity_state.json, binding.json, .nss.md)
     Check: Do director_sequence.json and render_manifest.json match 1-to-1? Are beat zones/postures valid?
```

## Real Shots Tracing Examples

### Example 1: Prop Insert Shot Speaks Dialogue & Runs for 12 Seconds
1. **Symptom:** `shot_008` (a close-up insert of a wine decanter) plays a 12-second monologue line in `final_movie.mp4`.
2. **Immediate Cause:** `director motion` generated TTS/motion for `shot_008` using dialogue from the sequence.
3. **Trace Up:** Inspect `director_sequence.json` vs `render_manifest.json` using `scripts/diagnose_movie_run.py`.
4. **Discovery:** `CoverageValidator` injected a reaction shot at `shot_007` in `director_sequence.json`, shifting all subsequent shot IDs by +1 while `render_manifest.json` still had the old Blender renders.
5. **Root Cause:** 1-to-1 manifest desynchronization between `director_sequence.json` and `render_manifest.json`.

### Example 2: Character Mesh Snaps to `(0,0,0)` Despite Valid Zone Coordinates
1. **Symptom:** `beauty.png` shows the character standing in the middle of the floor at `(0,0,0)` instead of seated at `desk_operator_zone`.
2. **Immediate Cause:** In Blender, the character mesh is rendered at world origin.
3. **Trace Up:** Check the parent Empty `Char_NAME` location — it is at `(1.2, -2.4, 0.0)`, yet the child mesh is at `(0,0,0)`.
4. **Trace Up Further:** Inspect pose bone constraints on `Char_NAME.rig` (`mixamorig:Hips`).
5. **Root Cause:** `neutral_actor_spawner.py` duplicated the template rig without remapping `Copy Location` / `Copy Rotation` bone constraint targets away from the template `Armature` at `(0,0,0)`.

## Adding Stack Trace & Boundary Instrumentation

When tracing TypeScript tests or CLI runs:
- **In Vitest tests:** Use `console.error('DEBUG:', { ... })` including `new Error().stack` rather than `logger` (which may be mocked or suppressed).
- **In Blender Python scripts:** Print structured JSON diagnostics prefixed with `[DIAG]` and run headless with `blender --background <file.blend> --python <script.py> -- ...`.
- **Finding test state polluters:** If a test creates stray files or mutates shared state, bisect with:
  ```bash
  .agents/skills/shots-debugging/scripts/find-polluter.sh '<polluted_path>' 'tests/*.test.ts'
  ```

