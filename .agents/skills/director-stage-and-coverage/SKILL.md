---
name: director-stage-and-coverage
description: 3D staging, camera framing, and editorial coverage specialist for Shots Director runs. Use when setup_qa_report.json flags occlusions/eyelines/frustum misses, when a shot needs camera nudging or re-aiming in Blender, or when director_sequence.json coverage needs patching.
---

# Director Stage & Coverage (3D & Editorial Control)

Fix 3D framing, camera occlusions, eyelines, and shotlist metadata cleanly at the Blender / sequence boundary before spending image or video tokens.

## Diagnostic Inputs

- Run `npx tsx src/cli.ts director status --movie-id <id> --json`.
- Inspect `output/<movie_id>/director/setup_qa_report.json`, `setup_previews/`, and per-shot `shots/<shot_id>/beauty.png` + `shots/<shot_id>/metadata.json`.
- For fast multi-set or multi-episode `setup_qa_report.json` sweeps, run `npx tsx src/cli.ts director setup --movie-id <id> --skip-preview-renders`. Fix recurring multi-shot `WARN` patterns (e.g., ActionZone overlaps or transition teleports) at the root cause in `blender/director_setup.py` or `src/pipeline/` rather than hand-patching individual shots or mutating canonical `blender/sets/*.blend`.

## Atomic Repair Primitives

### 1. Adjust Camera in Staged `.blend` (`director adjust-camera`)
Use `adjust-camera` whenever `beauty.png` shows an occluded subject, clipped edge, wrong focal length, or off-target eyeline:
```bash
npx tsx src/cli.ts director adjust-camera \
  --movie-id <id> --shot <shot_id> \
  --offset-local 0.15,0.05,0.35 \
  --aim-actor <CHAR_ID> \
  --lens-mm 50 \
  --re-render --json
```
- `--scope shot` (default) automatically clones shared cameras (`CAM_adj_<shot_id>` + `*_FT`/`*_FP`) so other shots sharing that pool camera are never disturbed.
- `--offset-local right,up,forward`: positive `forward` moves closer along camera `-Z`.
- `--aim-actor <CHAR_ID>` aims at the character's evaluated eye height (per `.agents/rules/cameras.md`), never feet/origin.
- `--bind-camera <CAM_NAME>` rebinds the shot marker to an existing set camera.
- `--re-render` automatically invokes `renderFromBlender(..., { shotId, forceRender: true })`, bypassing content-hash cache and invalidating stale downstream `styled`/`video`/`assembled` manifest pointers.
- Always check `data.in_frame` and `data.obstructed` in the JSON output!

### 2. Patch Shot Metadata Safely (`director patch-shot`)
Never hand-edit `director_sequence.json` or `render_manifest.json` (risks 1-to-1 desync):
```bash
npx tsx src/cli.ts director patch-shot \
  --movie-id <id> --shot <shot_id> \
  --camera-movement static \
  --shot-type MCU \
  --priority must \
  --pose CHAR_ID=standing_arms_crossed \
  --json
```
- Enforces the static-shot invariant (`end_frame == null` rejects non-static `camera_movement` unless `--force-movement`).
- `--pose <CHAR_ID>=<pose_id>` (repeatable; use `--pose <CHAR_ID>=none` to clear back to neutral) overrides a character's body pose preset. Pose IDs are validated against `blender/pose_library/pose_catalog.json` and trigger downstream invalidation automatically.
- Automatically clears stale downstream manifest pointers when framing (`--shot-type`, `--camera`, `--lens-mm`, `--angle`) or `--pose` changes unless `--no-invalidate` is passed.
- After patching a pose, re-run `director setup --movie-id <id> [--set <set_id>]` and `director render --movie-id <id> --shot <shot_id> --force-render` so Blender re-bakes the posed mannequin and `metadata.json` (`characters_in_frame[].pose_id`).
- After patching or re-rendering a shot, inspect `beauty.png` before proceeding to `director style --shot <shot_id>`.
