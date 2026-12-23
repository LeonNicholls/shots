# Shots / CineNode Pipeline — Design Review

**Scope:** README.md, README_BLENDER.md, HOW_TO_ADD_SET.md, HOWTO_ADD_ARCHETYPE.md, README_SET_GENERATOR.md (Project Overlord), README_ASSETS.md, README_CHARACTERS.md.
**Stated goal:** AI-generated movies, near-term 1–3 minute coherent scenes and 9:16 micro-dramas, with Blender-generated reference geometry serving as the consistency backbone against AI image/video drift.
**Audience assumption:** one technically strong maintainer, heavy AI-assisted development, polish not a goal — correctness, iteration speed, and cost containment are.

---

## 1. Executive summary

The core architectural bet — put a deterministic, cheap, headless 3D blocking layer in front of the expensive, stochastic generative layers — is sound and, based on these docs, well executed. The strongest ideas in the design are exactly the ones that attack the stated consistency problem at its root: the "JSON is the contract / no LLM in the build path" principle, the background anchors pipeline (which directly counters environmental hallucination), the ID pass (which replaces heuristic visibility checks with ground truth), and the NSS deterministic screenplay compiler (which removed an entire class of LLM extraction drift). The layered library design (archetypes / standing sets / dressing props, glued by snap points and action zones) is the right decomposition for reuse at one-person scale.

The main risks are not conceptual but operational, and they compound as the project grows: pervasive silent-failure conventions (unregistered builders, name-prefix magic, silently skipped snap pairs), a monolithic ~24.5k-line builder file that strains AI-assisted editing, institutional knowledge duplicated verbatim across four documents where it will drift, and iteration economics that still re-render whole scenes to change one shot. Nearly every recommendation below is a variation on one theme: **take the lessons currently stored as prose and move them into code — validators, decorators, helpers, and schemas — so the pipeline enforces its own conventions instead of relying on a checklist.**

For the micro-drama near-term goal specifically, the OTS→MCU coercion is a good first move, but 9:16 needs a fuller vertical profile (framing constants, safe areas, pacing priors), and lip-sync remains the weakest link for dialogue-heavy content — worth designing coverage around rather than hoping the video model solves it.

---

## 2. How well the design meets the requirements

### 2.1 Consistency and continuity (the primary requirement)

The pipeline addresses consistency on four axes, with different maturity on each.

**Spatial consistency is the best-covered axis.** Deterministic geometry compilation means the same JSON produces the same `.blend` every time; camera positions, blocking, and prop placement cannot drift between regenerations. Depth passes and beauty renders constrain the image model's composition per shot. The background anchors system (five canonical wall/establishing renders attached to styling prompts as reference images) is the standout feature here — it converts the "Environmental Bible" principle from a prompt-engineering aspiration into a mechanical guarantee, and the strict wall-feature extraction regex with garbage filtering shows real lessons learned about prompt hygiene. The camera nomenclature standard, 180-degree-rule enforcement, and eyeline-derived smart camera pairs give shot-to-shot spatial grammar that generative-only pipelines simply don't have.

**Character identity is partially covered.** Character DNA sheets plus the `prior_styled_anchor` chaining lock appearance shot-to-shot. One structural concern: a pure chain accumulates drift — each styled frame deviates slightly from its predecessor, and by shot 12 the compounded error can be visible. See recommendation 5.5 for a fixed-anchor variant.

**Lighting/style consistency is covered at the recipe level** (scene bible lighting object with kelvin, contrast ratio, film emulation; global palette string). This is prompt-side rather than render-side, so it's only as reliable as the image model's adherence, but it's the right cheap mechanism, and the calibrated Blender lighting (the documented 150W fluorescent standard, dark-anchor contrast lesson) improves what the model is asked to preserve.

**Cross-scene state continuity is the open gap.** Nothing in these docs tracks prop state (the half-empty cup, the jacket that came off in scene 2), wardrobe continuity across scenes, or time-of-day progression. For 1–3 minute single scenes this barely matters; for the "complete short film" milestone it will. This is the natural scope of the Continuity Engine concept and doesn't need to be built yet — but the metadata plumbing (per-shot `metadata.json`, the scene bible) is already positioned to carry it, which is good design.

**Verdict:** the design meets the consistency requirement well for its current milestone, with the strongest guarantees exactly where AI models are weakest (space and composition) and softer guarantees where the generative layer must be trusted (texture, identity, light).

### 2.2 Micro-dramas (near-term product)

The `--video-type micro-drama` handling shows genuine format awareness: recognizing that OTS shots fail in 9:16 (cropped foreground shoulder, tiny mannequin mesh defeating color-replacement) and coercing at both the sequence and binding stages is the kind of pragmatic dual-stage fix that only comes from actually shipping frames. But it's currently the _only_ vertical-specific adaptation documented. Vertical framing differs in more than shot type: headroom conventions tighten, lateral two-shots become stacked or alternating singles, wides read as empty, and platform UI (captions, progress bars, engagement buttons) eats roughly the top ~12% and bottom ~20% of frame. Micro-drama pacing also has its own grammar — a hook inside the first three seconds, average shot lengths of 2–4 seconds — which the director layer could take as a per-video-type prior rather than reusing theatrical coverage rhythm. See recommendation 5.6.

### 2.3 One-person iteration economics and cost

The design is honest about cost in useful ways: storyboard mode as a free staging validator, `--resolution 512/1K` for debug passes, `--phases` for skipping completed stages, local LTX as the default video path with cloud Veo as an opt-in. The `--variations` refinement loop with saved intermediate turns is a nice self-QC mechanism. Two frictions remain. First, regenerating one shot still re-renders every shot in the scene (documented and explained — the scene-wide blocking context is needed for the matcher — but the _render_ step could still skip unchanged shots; see 5.4). Second, the "Local-First" principle in README.md no longer matches the pipeline's actual center of gravity: the flagship style and motion paths are Nano Banana 2 and Veo, both cloud. That's a reasonable evolution — local for blocking and iteration, cloud for final quality — but the docs should state the hybrid architecture explicitly, ideally as a cost ladder (storyboard → low-res local style check → full cloud pass), so future-you and future AI agents don't optimize for a principle the project has outgrown.

### 2.4 Fitness for AI-assisted development

This deserves its own note because it's clearly how the project is actually built (both how-to guides cite their originating Claude sessions). The gotcha lists are exceptional — 30+ numbered, specific, reproducible failure modes with fixes is exactly the institutional memory an AI collaborator needs. The 8-step workflow with "write the docstring first" and "read 2–3 existing builders" is a genuinely good agent protocol. The weakness is the flip side: the knowledge lives in prose, in four places, in files that are individually large enough to strain context windows. Section 4 covers this in detail.

---

## 3. Architectural strengths worth preserving

**Determinism where it counts.** "No LLM in the build path" is the single best sentence in these docs. Every downstream consistency guarantee flows from it. When extending the pipeline, the test for any new feature should remain: does this belong in the deterministic compiler or the generative layer?

**Contracts over inference.** The NSS sigil layer, `template.json` slot/camera contracts, `BLOCKING_PATTERN` zone requirements, and the JSON-configured custom sets all follow the same pattern — declare the interface explicitly, resolve it mechanically. This is what makes the archetype × standing-set cross product tractable (every set-aware archetype works in every compatible set without per-pair code).

**Ground-truth over heuristics.** The ID pass replacing bounding-box visibility checks, the multi-height raycast occlusion check, dynamic surface Z-snapping querying actual mesh geometry, and proximity-based (not slot-ID-based) desk staging all replace assumptions with measurement. This instinct should be applied more broadly (see the typo-map critique below).

**Graceful degradation.** Missing rig → primitive humanoid; unknown prop → labeled crate; missing pose → rest pose with a log line; proxy-detection in the library fallback chain. The pipeline never dies from one missing input, which is the correct trade-off for a solo pipeline where a failed overnight batch is the real cost.

**Build-time metadata extraction.** `generate_set_catalog.py` doing AST/regex extraction with no Blender dependency is a smart separation — catalog regeneration is instant, and the strict extraction patterns with validation filters show the right paranoia about feeding garbage to LLM prompts.

**Memory discipline.** The MakeHuman model cache with data-block sharing, texture packing/optimization scripts with dry-run mode, and the documented 16× VRAM math are the kind of engineering that keeps a 24GB card viable for 19-extra courtroom scenes.

---

## 4. Risks and weaknesses

### 4.1 Silent failure is the house style

The docs document at least six silent-failure modes: an unregistered `build_*()` function silently vanishes from the library; a camera snap without a matching target snap is "silently skipped"; furniture with a wrong `instance_name` prefix is "silently skipped" or, worse, silently _not_ skipped; unknown props degrade to crates with only a warn line; LLM slot typos silently break camera aiming until added to `_SLOT_TYPO_MAP`; blocker prefixes not registered in `_auto_hide_blockers` silently leave floating geometry. Each one has cost debugging time (they're in the gotcha lists precisely because they bit). Individually each mitigation is fine; collectively they mean the pipeline's correctness rests on a human-memory checklist. This is the highest-leverage thing to fix, and most of the fixes are cheap (section 5.1–5.2).

### 4.2 The monolith problem

`standing_set_builders.py` at ~24.5k lines and growing (45+ sets plus helpers plus registry) is the wrong shape for both AI-assisted editing and human navigation. An agent asked to add a set must load a file that dwarfs its useful context; a regex mishap in one builder can break forty-four others; and the registration dict at the bottom of the file is physically distant from the function it must reference — which is exactly why registration keeps being forgotten. The same pattern (per-file registry dict) repeats in `asset_builders.py`, `CHARACTER_BUILDERS`, and `archetypes/__init__.py`.

### 4.3 Knowledge duplication and drift

The flanking-chair index inversion lesson appears verbatim in three documents. So do the torus-handle geometry note, the `diffuse_color` viewport gotcha, the posture-lean execution order, the OTS framing constants (0.22–0.26m lateral, 0.80–0.85m pullback), the doorway exit rule, and several others. Duplication guarantees drift — one copy gets updated after the next incident, the others silently go stale — and it inflates every document an AI agent must read. Worse, several of these "lessons" are really _specifications_ (the OTS constants, the 0.5m doorway clearance, the 1.5m anchor pullback with 33% clamp) that belong in code as constants and clamps, where they'd be enforced instead of remembered.

### 4.4 Name-string magic as load-bearing infrastructure

`ACTOR_`/`HERO_` prefixes gate the entire environment-skip system; `backdrop`/`backplane` substrings route materials; blocker hiding keys off keyword lists (`gondola`, `shelf`, `counter`...); Z-snapping pairs `_C`-suffixed snaps with `_top`-suffixed sibling meshes via string surgery (`rsplit("_C", 1)` then `replace("__snap_", "__")`). Action zones already show the better pattern — explicit custom properties (`is_action_zone`, `facing_deg`, `archetype_tags`) queried directly. Names are great for humans; semantics should live in properties.

### 4.5 The typo map treadmill

`_SLOT_TYPO_MAP` normalizing `ACTOR_LAWER` → `ACTOR_LAWYER` is reactive whack-a-mole: every new typo costs one broken render plus a map entry. The slot vocabulary for any given binding is a small, closed set known at generation time — this is a solved problem via constrained output (the Zod schemas already exist on the NSS side; Gemini supports enum-constrained structured output) or, failing that, closest-match resolution against the known slot list with a distance cutoff, which handles typos never seen before.

### 4.6 Documentation architecture

README.md is simultaneously project vision, AI-agent rules file, CLI reference, and conventions registry — roughly 32KB doing four jobs. It also contains claims that have drifted from reality: "LTX Over WAN" and "Local-First" as core principles alongside a pipeline whose showcase path is NB2 + Veo; Ollama `qwen4:35b-a3b-q4_K_M` listed as the reasoning engine while every CLI default says `gemini-3.7-flash`; Project Overlord pinned to `gemini-2.5-flash` while the main pipeline defaults to 3.5; archetype counts hand-written in prose ("18 archetypes") that will be wrong the week after the next batch lands; absolute paths (`/home/leon/...`, and _two different_ Blender install paths across README_ASSETS and the .env examples) baked into commands. None of this is fatal, but stale docs are uniquely expensive in an AI-agent workflow — the agent believes them.

### 4.7 Three humanoid systems, no routing doc

Primitive DSL mannequins, `character_builder.py` low-poly parametric characters (29 presets, GLB export), and MakeHuman `.blend` extras coexist. Each has a legitimate niche (blocking placeholders / stylized principals / realistic background bodies), but no document says which to use when, and there's plausible overlap — character_builder GLBs would be far cheaper VRAM-wise than MakeHuman for mid-ground extras. A ten-line decision table would prevent future confusion, and a consolidation pass may be worth it later.

### 4.8 Dialogue and lip-sync (micro-drama specific)

The OTS→MCU coercion increases how often the speaker's mouth is large in frame — which raises the stakes on lip-sync, historically the weakest capability of image-to-video models. Veo generates native audio, TTS generates dialogue separately, and the docs don't say how these are reconciled per shot; a clash (Veo inventing mouth movement over an externally-timed TTS line) is the kind of uncanny failure that kills micro-drama watchability. This deserves an explicit strategy (5.6).

---

## 5. Recommendations

Ordered by leverage-per-effort for a solo project. The first two are the ones I'd actually do this month.

### 5.1 Kill silent failures with a single `doctor` command (quick win, high leverage)

Build one validation script — extending `generate_set_catalog.py`, which already AST-parses the builders — that fails loudly on: any `build_*` function absent from its registry; any `anchor_cam_*` snap without a matching `anchor_target_*` (and vice versa); any `BLOCKING_PATTERN` zone tag that no standing set provides, and any set action-zone tag no archetype consumes (dead vocabulary); any archetype `hide` manifest referencing a nonexistent slot; blocker-group prefixes present in set geometry but absent from `_auto_hide_blockers`; and JSON prop ids in sample scripts with no `JSON_PROP_TO_ASSET` mapping. Wire it as the first step of `props_library_builder.py` and as an npm script. Almost every entry in the gotcha lists that begins "you forgot to..." becomes a hard error instead of a rendered-wrong scene discovered visually.

### 5.2 Replace registry dicts with decorators, and split the monolith (quick win)

A ten-line `@register_set("tavern")` / `@register_asset("votive_candle")` / `@register_archetype(...)` decorator makes registration happen at the definition site, structurally eliminating the most-documented gotcha in the project. Pair it with splitting `standing_set_builders.py` into a `standing_sets/` package (one file per set, shared helpers module, auto-import in `__init__.py` via `pkgutil`). Each set file becomes a 300–800 line unit that fits comfortably in an agent's working context, diffs cleanly, and can't break its neighbors. The catalog generator's AST extraction adapts easily (walk the package instead of one file). Do the same for `asset_builders.py` when it next annoys you; it's smaller and less urgent.

### 5.3 Move specifications out of prose into code

Anything in the gotcha/lesson lists that is a number or an ordering constraint should become a constant, a clamp, or behavior inside the helper: OTS lateral offset and pullback ranges as clamps in `_camera_kit.py`; the 1.5m anchor pullback with the 33% narrow-room clamp as a helper that `inject_anchors.py` and hand-written sets both call; the doorway 0.5m clearance as a `doctor` geometry check; `view_layer.update()` called _inside_ `lib.spawn()` so the floating-seated-character bug becomes unwritable; `diffuse_color` assignment folded into the dynamic-material helper; posture lean/tilt as an optional parameter of `seat_actor`/`stand_actor` so the ordering constraint disappears. Then delete the corresponding prose. Every lesson converted to code is one less thing four documents must agree on.

### 5.4 Content-hash shot render caching (medium effort, big iteration win)

Keep the current behavior of computing scene-wide blocking (correct, as documented), but before rendering each shot, hash its resolved inputs — binding entry, beat resolution, camera parameters, standing-set id, library manifest version — and skip the Blender render when the hash matches the one stored in the shot's existing `metadata.json`. This converts "change one shot, re-render thirteen" into "change one shot, re-render one" with no correctness loss, and it composes with the existing `--phases` mechanism rather than replacing it.

### 5.5 Fix identity-anchor drift with a fixed reference, not a pure chain

Change the Stylist's anchoring from _previous shot only_ to _canonical anchors + previous shot_: always attach the character DNA sheet and a designated per-scene "style master" frame (e.g., the styled establishing shot, stored in the vault) alongside the `prior_styled_anchor`. Re-anchor purely to the canonical set every N shots. This bounds compounded drift instead of letting it grow monotonically across a scene, at the cost of one extra reference image per request — cheap insurance given NB2's multi-image support that the pipeline already exploits elsewhere.

### 5.6 Build a real vertical profile for micro-drama

Extend `--video-type micro-drama` beyond OTS coercion into a profile that adjusts: framing constants in the camera kit (tighter headroom, longer default lenses, center-weighted composition); a title-safe / UI-safe overlay drawn on QC and wireframe renders (top ~12%, bottom ~20%) so bad framing is caught at the free Blender stage, not the paid style stage; and a per-video-type shot-length prior handed to the director layer (2–4s average, hook beat mandatory in the opening shot). Separately, decide the dialogue strategy explicitly: either commit to Veo native audio per shot and treat TTS as fallback, or commit to TTS and bias coverage so dialogue lines land on _listener_ reaction shots and inserts (where lip-sync is irrelevant) — the archetype `use_for` tag system (`reaction`, `internal_moment`) already gives the director the vocabulary to do this; it just needs the rule.

### 5.7 Replace the typo map with constrained output

Constrain LLM slot/camera/zone identifiers at generation time using the closed vocabularies the pipeline already knows (enum in the structured-output schema, or reject-and-retry against the Zod schema on the NSS side). Keep a fuzzy-match fallback (closest known slot within a small edit distance) so genuinely novel typos self-heal instead of requiring a `_SLOT_TYPO_MAP` deploy. Log every correction so you see whether the constraint is actually holding.

### 5.8 Documentation restructure (low effort, incremental)

Split README.md into a short human README (vision, quickstart, doc index), an agent context file (conventions, hard rules — the material that currently makes README read like a CLAUDE.md, which is fine, but name it as such), and a generated REFERENCE section for anything countable (set/archetype/asset counts, camera name lists, palette keys — emit these from the catalog generators so they cannot go stale). Create one `LESSONS.md` as the single home for gotchas, with the how-to guides linking to entries by number instead of copying them. Update the drifted claims: state the local/cloud hybrid honestly as a cost ladder, reconcile the model names (one config constant, e.g. shared between Overlord and the main pipeline), and replace absolute paths with `$BLENDER_PATH`-style env references in every command block. Add the ten-line humanoid-system decision table (4.7). Finally, add a single `make world` (or `npm run build:libraries`) target that runs props library build, both catalog generators, the asset GLB catalog, and the PBR texture check in order — one command, no stale artifacts.

### 5.9 Cheap regression safety net

Two small additions give most of the value of a test suite at almost none of the cost. First, a golden smoke test: one tiny committed `movie_sequence.json` that builds headlessly and asserts object counts, camera counts, zone resolution, and no non-finite transforms — run it before any library rebuild. Second, a contact sheet: after every `props_library.blend` rebuild, render one 256px establishing thumbnail per standing set into a single grid image. Thirty seconds of scrolling catches missing sets (the registration bug's last line of defense), broken materials, and lighting regressions across the whole library at once — and it doubles as the library's visual catalog.

### Priority summary

| #   | Recommendation                         | Effort            | Payoff                                    |
| --- | -------------------------------------- | ----------------- | ----------------------------------------- |
| 5.1 | `doctor` validation command            | Low               | Eliminates the silent-failure class       |
| 5.2 | Decorator registration + package split | Low–Med           | Kills the #1 gotcha; agent-friendly files |
| 5.3 | Specs from prose into code             | Low (incremental) | Lessons become enforced, docs shrink      |
| 5.9 | Smoke test + contact sheet             | Low               | Regression safety for ~a day's work       |
| 5.4 | Shot render hash-caching               | Medium            | Per-shot iteration cost drops ~10×        |
| 5.5 | Fixed-anchor identity chain            | Low               | Bounds style drift across long scenes     |
| 5.6 | Vertical profile + dialogue strategy   | Medium            | Directly serves the micro-drama goal      |
| 5.7 | Constrained LLM identifiers            | Low–Med           | Ends the typo-map treadmill               |
| 5.8 | Docs restructure + generated counts    | Low (incremental) | Keeps agent context truthful              |

---

## 6. Closing assessment

Measured against its actual requirement — controllable, continuity-safe AI video from a one-person operation — this design is unusually strong, because it correctly identifies that the consistency problem is a _geometry and contracts_ problem, not a prompting problem, and spends its complexity budget there. The deterministic core, the anchor-image system, the ID pass, and the action-zone handshake are each individually good ideas; together they form a coherent thesis. The accumulated gotcha documentation shows a project that learns from its failures — the next maturity step is making the pipeline learn them too, so the checklist becomes the validator, the convention becomes the decorator, and the lesson becomes the clamp. Do 5.1 and 5.2 first; they pay for everything else.
