# Director Pipeline Test Matrix

Purpose: verify the `director` pipeline (writer → set spec → set → shotlist → setup → render → style → motion → edit) **by capability, not by genre**. Genres are a proxy; what actually breaks the pipeline is the combination of capabilities a script demands (cast count, posture locks, inserts, montage, overlays, …). This file maps every genre in this folder onto those capabilities, defines a small **canary set** for regression runs, and fixes a shared **defect-code vocabulary** for manual review.

Story ideas come from [STORY_IDEAS.md](STORY_IDEAS.md). Genre rules come from each `<genre>/genre.json`.

---

## 1. Capability Axes

Axis IDs are stable — use them in run logs and defect notes.

### Cast, Blocking & Camera

| ID | Capability | Genre-rule source | What to check |
|----|-----------|-------------------|---------------|
| `C0` | Zero on-camera humans (hands/objects/environments only) | `epistolary_drama`, `faux_nature_doc`, `impossible_places` | No faces or full bodies leak into styled frames or video |
| `C1` | Single on-camera character | `open_line`, `time_loop_room`, `space_capsule`, … | Identity stable across all shots; no second face appears |
| `C2` | Two on-camera characters sharing frames | `one_room_mystery`, `dinner`, `deposition`, … | Eyeline, 180° axis, sequential inpainting isolation, correct speaker lip-sync |
| `CS` | Serial cast — several characters, one per setup | `oral_history` | Each character locked to own setup/backdrop; no cross-contamination |
| `VO` | Off-screen voice (`voice_only` / `voiceover`) with `audio_bed` | most genres | Voice never rendered as a body; audio bed audible and correct; TTS/VC consistent |
| `NH` | Non-human identity (`identity: species`) | `faux_nature_doc` | Morphology consistent across individuals and shots |
| `PL` | Posture-locked seated character(s) | `dinner`, `deposition`, `space_capsule`, `bathysphere_descent`, `turing_session`, `oral_history` | `[POSTURE & STANCE PROTECTION]` holds in video; nobody stands up |
| `MV` | Movement / Z-axis blocking / posture transitions | `open_line`, `one_room_mystery`, `interrogation`, `bodycam_dispatch` | Beat keyframes land at slot zones; start/end frames match; no origin snapping |
| `FX` | Declared fixed cameras / remote feeds only (no neutral coverage) | `security_cam`, `emergency_broadcast` | Every shot binds to a declared camera; no unauthorized camera motion |
| `POV` | First-person / body-mounted camera | `bodycam_dispatch`, `impossible_places` | Eye-height, walking pace, no camera-operator body visible |
| `LA` | Direct lens address or fixed off-lens address | `emergency_broadcast`, `twist_tales`, `oral_history` | Gaze direction matches rule (into lens vs. just off-lens) |

### Props, Sets & Look

| ID | Capability | Genre-rule source | What to check |
|----|-----------|-------------------|---------------|
| `IN` | Prop inserts & character-hand interaction (solving clue) | most genres | Insert shows correct prop; interacting hand carries correct wardrobe sleeve; no full-body intrusion |
| `PS` | Prop state progression (courses, `state(N)`, exhibits, `series_persists`) | `dinner`, `time_loop_room`, `deposition`, `cursed_pawn_shop`, `impossible_places` | State at each beat matches script; no regression to an earlier state |
| `MS` | Multiple sets (2–4) or per-episode sets | `oral_history`, `faux_nature_doc`, `impossible_places`, `twist_tales` | Each set generated and anchored; correct set per beat |
| `MT` | Set-free montage with `veracity` and `&MOTIFS` | `noir_confession`, `heist_reconstruction`, `epistolary_drama`, `faux_nature_doc` | Motif continuity across montage beats; `flashback_only` cast never appears in frame set |
| `FR` | Frame reuse / cross-run continuity anchors (canonical wake frame, series anchors, limbo set) | `time_loop_room`, `cursed_pawn_shop`, `twist_tales` | Reused frame is byte-identical; anchored set matches canonical look |
| `GR` | Graphics / text overlays (`^GRAPHICS`, `>CARD:`, OSD timestamps, lower thirds) | `security_cam`, `emergency_broadcast`, `analog_horror`, `oral_history`, `midnight_dj`, `bodycam_dispatch`, `epistolary_drama` | Text legible and correct; timestamps monotonic; overlays absent on `on_air: false` beats |
| `DG` | Degraded look (`render_fidelity: below_noise_floor`, `%TAPE`, remote feeds) | `security_cam`, `emergency_broadcast`, `analog_horror` | Degradation applied consistently; figures stay unidentifiable where required |
| `LT` | Hard lighting (flashlight cone, bioluminescence, practical-only) | `bodycam_dispatch`, `bathysphere_descent` | Lighting motivated and stable across shots; no daylight fallback |

---

## 2. Genre × Capability Coverage

Legend: `●` = genre rule requires it, `○` = optional / secondary. "Runs" = count of `scripts/writer/output/<genre>_*` directories as of 2026-11-02.

### Cast, Blocking & Camera

| Genre | Runs | C0 | C1 | C2 | CS | VO | NH | PL | MV | FX | POV | LA |
|-------|-----:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:---:|:--:|
| `one_room_mystery` | 14 | | | ● | | | | | ● | | | |
| `open_line` | 11 | | ● | | | ● | | | ● | | | |
| `time_loop_room` | 0 | | ● | | | ○ | | | ○ | | | |
| `security_cam` | 0 | | | ○ | | | | | ● | ● | | |
| `interrogation` | 1 | | | ● | | | | | ● | | | |
| `noir_confession` | 0 | | ● | | | ● | | | | | | |
| `cursed_pawn_shop` | 0 | | | ● | | | | | ○ | | | |
| `emergency_broadcast` | 0 | | ● | | | ● | | | | ● | | ● |
| `dinner` | 0 | | | ● | | | | ● | ○ | | | |
| `deposition` | 0 | | | ● | | ○ | | ● | | | | |
| `epistolary_drama` | 0 | ● | | | | ● | | | | | | |
| `faux_nature_doc` | 0 | ● | | | | ● | ● | | | | | |
| `impossible_places` | 0 | ● | | | | ● | | | | | ● | |
| `analog_horror` | 0 | ○ | | | | ● | | | | | | |
| `oral_history` | 0 | | | | ● | ● | | ● | | | | ● |
| `heist_reconstruction` | 0 | | ● | | | ○ | | | | | | |
| `twist_tales` | 1 | | | ○ | | ○ | | | | | | ● |
| `space_capsule` | 0 | | ● | | | ● | | ● | | | | |
| `bodycam_dispatch` | 0 | | | | | ● | | | ● | | ● | |
| `bathysphere_descent` | 0 | | | ● | | ● | | ● | | | | |
| `turing_session` | 0 | | | ● | | ○ | | ● | | | | |
| `midnight_dj` | 0 | | ● | | | ● | | | | | | |

### Props, Sets & Look

| Genre | IN | PS | MS | MT | FR | GR | DG | LT |
|-------|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|
| `one_room_mystery` | ● | | | | | | | |
| `open_line` | ● | | | | | | | |
| `time_loop_room` | ○ | ● | | | ● | | | |
| `security_cam` | | | | | | ● | ● | |
| `interrogation` | ● | ○ | | | | | | |
| `noir_confession` | ○ | | | ● | ○ | | | |
| `cursed_pawn_shop` | ● | ● | | | ● | | | |
| `emergency_broadcast` | | | | | | ● | ● | |
| `dinner` | ● | ● | | | | | | |
| `deposition` | ● | ● | | | | | | |
| `epistolary_drama` | ● | | | ● | | ● | | |
| `faux_nature_doc` | | | ● | ● | | | | ○ |
| `impossible_places` | | ● | ● | | | | | |
| `analog_horror` | | | | ○ | | ● | ● | |
| `oral_history` | | | ● | ○ | | ● | | |
| `heist_reconstruction` | ● | | | ● | ○ | | | |
| `twist_tales` | | | ● | | ● | | | |
| `space_capsule` | ● | | | | | | | ○ |
| `bodycam_dispatch` | ○ | | | | | ● | | ● |
| `bathysphere_descent` | ● | | | | | | | ● |
| `turing_session` | ● | | | | | | | |
| `midnight_dj` | ○ | | | ○ | | ● | | |

### Observations

- **Testing is concentrated:** 25 of 27 genre runs are `one_room_mystery` + `open_line`. Between them they exercise only `C1`, `C2`, `VO`, `MV`, `IN`. Ten axes (`C0`, `CS`, `NH`, `PL`, `FX`, `POV`, `MT`, `GR`, `DG`, `LT`) have never been exercised; `LA`, `MS`, `FR` only once (`twist_tales`).
- **`PL` (posture lock) is required by six genres and has zero runs** — highest-value untested axis, given diffusion video models' known tendency to stand seated characters up.
- **`VO` is near-universal** — voice consistency (TTS / voice conversion) is effectively tested by every run; it does not need dedicated canaries.

### Not covered by any genre

No existing genre exercises these capabilities. [CAPABILITY_PROMPTS.md](CAPABILITY_PROMPTS.md#gap-prompts-outside-the-existing-genres) has prompts for them that use the writer's generic fallback genre:

- Three or more characters in the same frame
- Exteriors / daylight / weather on picture
- Vehicles in motion
- Physical action or body contact (fights, embraces)
- Continuous walking between connected rooms

**Aspect-ratio mismatch:** every `genre.json` and the writer's system prompt target vertical 9:16, while the director pipeline renders and delivers 16:9 (Sixty Hertz `final_movie.mp4` is 1280×704). This is a configuration decision, not a story gap.

---

## 3. Canary Set (Regression Runs)

Rerun the canary set after any pipeline change that touches the affected stage. Reuse frozen upstream artifacts (script, set, `director_sequence.json`) and rerun only from the changed stage onward, so differences are attributable to the change rather than to LLM variance upstream.

| # | Genre | Story | Primary axes exercised | Why this story |
|---|-------|-------|------------------------|----------------|
| R1 | `open_line` | **Sixty Hertz** | `C1` `VO` `MV` `IN` | Existing baseline (movie `d37b57a7-182f-430e-9418-7e5dbe3b431b`) |
| R2 | `dinner` | **Two Forks** | `C2` `PL` `IN` `PS` | Two seated men across courses; recipe-box insert with hand interaction |
| R3 | `time_loop_room` | **Darkroom** | `C1` `PS` `FR` | Polaroid develops further each loop (`state(N)`); canonical wake frame reuse |
| R4 | `security_cam` | **Four Rooms, One Minute** | `FX` `GR` `DG` `MV` | Four fixed cameras, synchronized OSD; the genre's cheapest form |
| R5 | `noir_confession` | **The Empty Chair** | `C1` `VO` `MT` `FR` | Montage with sliding `veracity`; motif continuity; `>RECALL` |
| R6 | `oral_history` | **The Fourth Chair** | `CS` `MS` `LA` `GR` `PL` | Four interview setups (one empty), lower thirds, off-lens eyeline |

Canary coverage: 15 of 19 axes. Not covered by the canary — exercise these in the breadth runs below: `C0`, `NH`, `POV`, `LT`.

**Breadth runs** (one per genre, not repeated on every change): `bodycam_dispatch` (`POV`, `LT`), `faux_nature_doc` (`C0`, `NH`, `MS`), `bathysphere_descent` (`C2` side-by-side, `PL`, `LT`), `emergency_broadcast` (`LA`, `FX`, `GR`), then the remaining genres.

**Stochastic vs. systematic:** when a shot fails, regenerate it up to 2 more times unchanged before changing pipeline code. Consistent failure → pipeline defect; intermittent failure → record as `reroll` in the run log.

**Single-axis stress tests:** [CAPABILITY_PROMPTS.md](CAPABILITY_PROMPTS.md) has one ready-to-run writer command per axis, each built to stress that axis on its own.

---

## 4. Stage Gates

Review each stage before paying for the next. Stages are listed cheapest first.

| Gate | Stage | Artifact to review | Pass criteria |
|------|-------|-------------------|---------------|
| G1 | Writer | `*.nss.md`, `outline.json` | All `genre.json` rules satisfied; Fair Play clue planted before Part 4 |
| G2 | Set | `blender/sets/<set_id>.blend` + reference renders | Every declared `$PROP` present, grounded, correctly scaled; anchor element visible |
| G3 | Shotlist | `director_sequence.json` | Coverage complete; single-frame shots tagged `static`; no off-screen cast in visible shots |
| G4 | Setup + Render | `render_preview.html` | Correct subject in frame per shot; posture, eyeline, axis correct; no actor at origin |
| G5 | Style | styled keyframes | Identity matches reference sheet; composition matches beauty pass; no extra people/props |
| G6 | Motion | per-shot videos | Posture held; no warping; full dialogue line present; lip-sync on visible speaker |
| G7 | Edit | `final_movie.mp4` | Pacing, no audio gaps, no missing shots, continuity across cuts |

---

## 5. Defect Codes

Use one or more codes per rejected shot/artifact so defects can be counted and ranked across runs.

| Stage | Code | Meaning |
|-------|------|---------|
| Writer | `SCR_GENRE_RULE` | Violates a `genre.json` structural rule |
| Writer | `SCR_FAIR_PLAY` | Solving clue not planted / not shown before reveal |
| Set | `SET_MISSING_PROP` | Declared prop absent from set |
| Set | `SET_PROP_PLACEMENT` | Prop floating, intersecting, or wrongly scaled |
| Shotlist | `SHL_MANIFEST_DESYNC` | `director_sequence.json` ≠ `render_manifest.json` |
| Shotlist | `SHL_COVERAGE_GAP` | Missing coverage for a dramatic beat |
| Shotlist | `SHL_STATIC_TAG` | Single-frame shot not tagged `static` (or vice versa) |
| Render | `STG_ORIGIN_SNAP` | Character at `(0,0,0)` instead of slot zone |
| Render | `STG_POSTURE` | Wrong posture in 3D staging |
| Render | `STG_EYELINE_AXIS` | Eyeline wrong or 180° axis crossed |
| Render | `STG_FRAMING` | Wrong subject / framing for the shot type |
| Render | `STG_CAMERA_CLIP` | Camera inside or occluded by set geometry |
| Style | `STY_IDENTITY_DRIFT` | Character does not match reference sheet |
| Style | `STY_WARDROBE` | Wardrobe deviates from Character DNA |
| Style | `STY_COMPOSITION` | Set regenerated or character moved vs. beauty pass |
| Style | `STY_EXTRA_PERSON` | Off-screen / extra person appears |
| Style | `STY_PROP_HALLUCINATION` | Undeclared prop or architecture (e.g. windows) added |
| Style | `STY_LOOK_DRIFT` | Palette/lighting drift from `style_master` |
| Motion | `MOT_POSTURE_BREAK` | Seated character stands / posture changes |
| Motion | `MOT_WARP` | Background warping, furniture motion, dolly-zoom artifacts |
| Motion | `MOT_PRESENCE_LEAK` | `voice_only` / `flashback_only` / off-screen character appears |
| Motion | `MOT_DIALOGUE_TRUNCATED` | Dialogue line cut off or garbled |
| Motion | `MOT_LIP_SYNC` | Visible speaker's mouth out of sync |
| Motion | `MOT_VOICE` | Voice inconsistent with character reference |
| Motion | `MOT_ANATOMY` | Hand/limb/face anatomy errors |
| Edit | `EDT_PACING` | Cut timing wrong (too early/late, handles) |
| Edit | `EDT_AUDIO_GAP` | Silence, dropout, or level jump between shots |
| Edit | `EDT_CONTINUITY` | Visible continuity break across a cut |

Every rejection also gets a **resolution**: `pipeline_fix` (code/prompt change), `reroll` (same inputs regenerated), or `manual_edit` (hand-edited artifact).

---

## 6. Run Log

One row per end-to-end run. Accept % = shots accepted on first pass at that gate.

| Date | Genre | Story | Writer output | Movie ID | Furthest gate | G4 % | G5 % | G6 % | Top defect codes | Resolutions / pipeline fixes |
|------|-------|-------|---------------|----------|---------------|-----:|-----:|-----:|------------------|------------------------------|
| 2026-10-29 | `open_line` | Sixty Hertz | `open_line_20261029_162023` | `d37b57a7-182f-430e-9418-7e5dbe3b431b` | | | | | | |
