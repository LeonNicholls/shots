---
name: shots-debugging
description: Systematic root-cause debugging workflow tailored for the Shots AI filmmaking pipeline (Node.js/TypeScript, Noosphere Screenplay Syntax, Blender 5.2+ 3D staging, MannequinEditor image styling, ComfyUI/LTX/Veo video and audio, and Video Village UI). Use when encountering any bug, test failure, 3D staging/rig/camera anomaly, mannequin inpainting defect, video/audio desync, CUDA OOM, or unexpected pipeline behavior before proposing fixes.
---

# Shots Debugging (Systematic Pipeline Debugging)

## Overview

Random fixes waste time, burn GPU/cloud tokens, and create new bugs downstream. Quick patches mask broken contracts between screenplay parsing, Blender 3D staging, AI styling, and motion assembly.

**Core principle:** ALWAYS find the root cause before attempting fixes. Symptom fixes are failure.

## The Iron Law

```
NO FIXES WITHOUT ROOT CAUSE INVESTIGATION FIRST
```

Complete Phase 1 before proposing any code change.

### Local-First & Cost-Safe Debugging Mandate

1. **Zero-Cloud-Cost First:** Never debug pipeline logic by firing multi-shot cloud generations (`Veo`, `Nano Banana Pro` at `4K`).
2. **Isolate to One Shot or Phase:** Reproduce using `--shot shot_001` and `--phases <phase>` (`parse`, `direct`, `editor`, `block`, `render`, `style`, `motion`), `--mode storyboard` (static Blender renders + TTS, zero AI image/video cost), or `--estimate`.
3. **Structured Data Over Regex:** Never patch bugs using fragile regex or string splitting on LLM/script outputs. Use structured JSON contracts, Zod schemas, AST parsers (`blender/doctor.py`, `catalog_lint.py`), and explicit object properties.

---

## The Four Phases

Complete each phase in order before proceeding to the next.

### Phase 1: Root Cause Investigation

**BEFORE attempting ANY fix:**

1. **Read Error Messages, Logs, and JSON Diagnostic Artifacts**
   - Read stack traces, `log.txt`, and Video Village job logs (`server_jobs.json` / `.log`) completely.
   - If debugging a movie production run (`output/<movie_id>`), run the built-in JSON status inspector or Python run inspector first:
     ```bash
     npx tsx src/cli.ts director status --movie-id <movie_id> [--shot shot_001] --json
     python3 .agents/skills/shots-debugging/scripts/diagnose_movie_run.py <movie_id> [--shot shot_001]
     ```
   - Use atomic single-shot repair primitives (`director patch-shot`, `director adjust-camera --re-render`, `director assets`, `director location-ref`, `director video`, `director audio`, `director assemble`) instead of re-running full-movie passes.
   - Inspect structured pipeline artifacts instead of guessing:
     - **Phase 1 (Shotlist):** `director_sequence.json`, `continuity_state.json`, `coverage_report.json`
     - **Phase 2 (Blender Setup):** `setup_qa_report.json`, `setup_previews/`, `binding.json`
     - **Phase 3 (Blender Render):** `render_manifest.json`, `render_preview.html`, `shots/<id>/metadata.json`, `beauty.png`, `depth.png`, `id_pass.png`
     - **Phase 5 (Styling):** `shots/<id>/turns/qa_report.json`, intermediate turn images in `turns/`, `output/.cache/prompts/`
     - **Phase 7 / Governance:** `edl.json`, `gates.json`, `decisions.jsonl` (`npx tsx src/cli.ts why --movie-id <id> --scene 1`)

2. **Run Fast Offline Health Tools**

   | Subsystem | Fast Diagnostic Command | What It Verifies |
   | :--- | :--- | :--- |
   | **3D Builders & AST** | `npm run doctor` | 12 AST checks: unregistered builders, orphan snaps, dead zones, `SetSpec` JSONs, `CATALOG_DUPLICATE_ERROR`, standing-set catalog sync (Check 11), pose-library integrity (Check 12) |
   | **Golden Smoke** | `npm run test:smoke` | Registry, catalog, templates, and manifest integrity (no Blender needed) |
   | **NSS Screenplay** | `npx tsx scripts/generator/cli.ts lint <file.nss.md> --registry blender/standing_sets_catalog.json` | `@CHARACTER`, `$PROP`, `#SET`, `{zone}`, `>>` beat contracts |
   | **Prop Coverage** | `python3 blender/assets/audit_script_props.py` | Audits `.nss.md` props against `asset_catalog.json` |
   | **Unit / Integration** | `npx vitest run <path/to/test.ts>` | Targeted TypeScript pipeline behavior |
   | **Director Setup Unit Tests** | `PYTHONPATH=. python3 -m unittest blender/tests/test_director_set_integration.py` | Pure-Python/mocked `director_setup.py` staging & QA tests (`PYTHONPATH=.` avoids importing a stale editable install) |
   | **Fast 3D QA Sweep** | `npx tsx src/cli.ts director setup --movie-id <id> --skip-preview-renders` | Runs full 7-check geometric/frustum/LOS/overlap QA (`setup_qa_report.json`) without EEVEE preview renders |
   | **Blender Set Build** | `npm run test:sets` | Headless Blender verification of standing set builders |

3. **Reproduce Consistently (Watch Out for Caches!)**
   - **Blender Render Cache:** `render_scene.py` and `render_markers.py` skip rendering when `metadata.json` matches the content hash. Always pass `--force-render` when testing 3D staging, rig, or camera changes.
   - **Base Scene Protection:** `shot_scene_builder.py` preserves existing `base_scene.blend` files unless removed explicitly or `build_base_scene(..., force_build=True)` is called in Python (no `--force-build` CLI flag exists).
   - **Prompt Optimizer Cache:** `PromptOptimizer` caches rewritten prompts by SHA-256 hash in `output/.cache/prompts/<hash>.json`. Pass `--no-optimize-prompts` when isolating raw prompt behavior.

4. **Gather Evidence Across Multi-Component Boundaries**
   When a bug spans multiple layers (e.g., NSS → TypeScript Orchestrator → Blender Python → ComfyUI / Gemini → FFmpeg):
   - Log or inspect the exact JSON artifact entering and exiting each boundary.
   - Run once to identify which boundary corrupts the contract before investigating code inside that component.

5. **Trace Data Flow Backward**
   - When an error or visual defect appears deep in execution, trace backward to the original source. See [references/root-cause-tracing.md](references/root-cause-tracing.md).
   - If a Vitest test pollutes disk state or fails only when run in a suite, bisect with `.agents/skills/shots-debugging/scripts/find-polluter.sh`.

---

### Phase 2: Pattern Analysis & Project Lessons Learned

1. **Check Known Project Failure Modes First**
   Read [references/shots-pipeline-failure-modes.md](references/shots-pipeline-failure-modes.md) to check whether the symptom matches an established Shots failure pattern:
   - **1-to-1 Manifest Desync:** `director_sequence.json` and `render_manifest.json` out of sync after shot injection/pruning.
   - **MakeHuman/Mixamo Rig Snap-to-Origin:** Un-remapped `mixamorig:Hips` bone constraints snapping duplicated characters to `(0,0,0)`.
   - **Animated Beat Yaw Bug:** Reading yaw from stationary root Empty `Char_NAME` instead of animated child `Char_NAME.rig`.
   - **ID Pass Material Contamination:** Interleaving `_render_id_pass` inside the frame loop instead of rendering all `beauty` + `depth` frames first.
   - **Library Override Traps:** Keyframing linked objects (`o.library is not None` silently discarded on save), non-local cameras blocking `G` in Blender GUI, or adding objects outside `Master_Set`.
   - **3D Set Generator Geometry Traps:** Hardcoded tabletop Z instead of `get_object_top_z`/`place_on_surface`, wall assets missing `180°` Z-rotation (`-Y` front vs `+Y` normal), continuous `atan2` rotating desks diagonally instead of `cardinal=True`, or orienting desktop props before orienting the parent desk.
   - **Static Shot Warping:** `end_frame: null` paired with non-`static` `camera_movement`.
   - **Video Truncation / Voice Sync:** Passing `durationSeconds` (`-t`) to `ShotAssembler.assembleShot` instead of letting FFmpeg use `-shortest`, or skipping Chatterbox VC on native video audio streams.
   - **Cross-Set Zone Carryover & `voice_only` Leaks:** Cross-set zone false positives in `ContinuityStateMachine` and off-screen-only `(V.O.)`/`(O.S.)` speakers leaking into 3D blocking when not exported/compiled as `presence: voice_only`.
   - **Beat Transitions, Adjacent Zone Overlaps & Blender 5.3+ `use_nodes`:** Silent teleports/mid-air sits when `start_zone == zone` (`resolve_transition_start_zone`), adjacent ActionZone actor overlaps after furniture pushout (`resolve_actor_overlap_xy`), and Blender 5.3+ `Material.use_nodes` deprecation warnings.

2. **Compare Against Working Examples**
   - Compare broken standing sets, archetypes, or providers against working implementations in `blender/standing_sets/`, `blender/archetypes/`, and `src/pipeline/`.
   - List every difference in custom properties, collection hierarchy, or schema fields before forming a hypothesis.

---

### Phase 3: Hypothesis and Testing

1. **Form a Single Specific Hypothesis**
   - State clearly: *"I think X is the root cause because Y (evidenced by artifact Z)."*
2. **Test Minimally**
   - Change **one** variable at a time.
   - Verify on a single shot (`--shot shot_001`) or single test file (`npx vitest run tests/<file>.test.ts`).
3. **Verify Before Continuing**
   - If the hypothesis holds → proceed to Phase 4.
   - If the hypothesis fails → **revert the trial change**, return to Phase 1/2 with the new evidence, and form a new hypothesis. Never stack speculative fixes on top of failed fixes.

---

### Phase 4: Surgical Implementation & Verification

1. **Create a Failing Test Case First**
   - Write an automated reproduction test (Vitest in `tests/`, Python test in `blender/tests/` or `tests/python/`, or AST check in `blender/doctor.py`) that fails before your fix.
2. **Implement a Single Surgical Fix**
   - Fix at the root-cause source, not the downstream symptom.
   - Touch only what is required; preserve existing comments and surrounding formatting.
   - Add multi-layer validation where appropriate (see [references/defense-in-depth.md](references/defense-in-depth.md) and [references/condition-based-waiting.md](references/condition-based-waiting.md)).
3. **Verify Programmatically**
   - Run the reproduction test, `npm run doctor`, `npm run test:smoke`, and relevant `npx vitest run` suites to confirm zero regressions.
4. **The 3-Strike Architecture Rule**
   - If **< 3 fixes** tried and the issue persists: return to Phase 1 and gather missing boundary evidence.
   - If **≥ 3 fixes** have failed (or each fix exposes a new coupled problem elsewhere): **STOP.** Do not attempt Fix #4 unilaterally. Surface the architectural tradeoff and discuss with the user.

---

## Red Flags — STOP and Return to Phase 1

If you catch yourself thinking any of these, STOP immediately:
- *"I'll just hardcode `z = 0.75` or `yaw_deg = 90` for this prop/actor"* (violates dynamic surface grounding / `yaw_to_face`)
- *"I'll parse the LLM or script output with a quick regex / string split"* (violates structured data rule)
- *"Let me re-run the full multi-shot generation to see if it works now"* (wastes time and cloud budget)
- *"I'll just try changing X and Y together to save time"*
- *"Skip writing the reproduction test, I'll verify manually"*
- *"One more fix attempt"* (when 2+ attempts have already failed)

## Common Rationalizations

| Excuse | Reality |
| :--- | :--- |
| "Issue looks simple, don't need Phase 1" | Simple symptoms in a 7-phase pipeline often come from upstream manifest or rig state. Checking JSON artifacts takes 15 seconds. |
| "Re-rendering in Blender didn't change anything, so my code wasn't called" | Content-hash caching in `render_scene.py` / `render_markers.py` skips unchanged hashes unless `--force-render` is passed. |
| "Prompt edit didn't change the output" | `PromptOptimizer` serves cached rewrites from `output/.cache/prompts/` unless invalidated or run with `--no-optimize-prompts`. |
| "I'll hardcode the coordinate offset just for this shot" | Breaks across beats and violates `scene_lib.py` / `archetype_helpers.py` invariants. Fix the zone or surface grounding helper. |
| "One more fix attempt" (after 2+ failures) | 3+ failed fixes indicate a contract or architectural mismatch. Stop and discuss with the user. |

## Bundled Resources

- **[scripts/diagnose_movie_run.py](scripts/diagnose_movie_run.py)** — Inspects `output/<movie_id>` for `director_sequence.json` vs `render_manifest.json` 1-to-1 sync, static camera motion mismatches, unstyled mannequin frames, and QA/gate failures.
- **[scripts/find-polluter.sh](scripts/find-polluter.sh)** — Bisects Vitest files to find which test creates unwanted files or state pollution.
- **[references/shots-pipeline-failure-modes.md](references/shots-pipeline-failure-modes.md)** — Catalog of project lessons learned across NSS parsing, Blender rigs/overrides, 3D set generation, MannequinEditor styling, LTX/Veo motion, audio sync, and Video Village UI.
- **[references/root-cause-tracing.md](references/root-cause-tracing.md)** — Backward tracing across the 5 Shots pipeline boundaries.
- **[references/defense-in-depth.md](references/defense-in-depth.md)** — 4-layer validation pattern (Zod/NSS Linter → `doctor.py` AST gates → Blender runtime validators → VisualQA/Greenlight gates).
- **[references/condition-based-waiting.md](references/condition-based-waiting.md)** — Polling patterns for async jobs, SSE updates, and file readiness without flaky timeouts.
