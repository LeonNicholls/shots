# Blender Blocking Subsystem

A deterministic Python pipeline that turns a `movie_sequence.json` (CineNode's screenplay-derived scene spec) into a blocked Blender scene with per-shot cameras, ready for structural rendering and downstream styling by Nano Banana 2.

This is the **Phase 1** component of the CineNode 3D Mode PRD: it produces the `.blend` file. Phase 2 (rendering depth/pose/normal/mask passes), Phase 3 (Nano Banana 2 (NB2) styling), and Phase 4 (Veo 3.1 motion) are downstream of what this code does.

The pipeline supports **standing set compositing**: when the Orchestrator matches a scene's location to a standing set (via the `standing_sets_catalog.json` and LLM-based semantic matching), the renderer replaces the archetype's generic room shell with detailed standing set geometry. This gives NB2 precise architectural context — walls, windows, doors, furniture — instead of plain colored surfaces.

## What it produces

Given a `movie_sequence.json` describing a scene (room dimensions, characters with positions and postures, props with positions, shots with explicit camera coordinates), this pipeline produces a `.blend` containing:

- The room shell (floor, ceiling, four named walls)
- Every prop spawned from a shared asset library, placed at the JSON's coordinates
- Each character as a low-poly humanoid placeholder (or a rigged mesh, when registered) posed according to the JSON's `posture` field
- One Blender camera per shot, with focal length, aperture, and aim derived from the JSON
- A single warm key light over the principal action

The output is a debugging-quality scene — not photoreal — built deterministically from the JSON. Same JSON in, same `.blend` out, every time.

## Design principles

A handful of decisions were made up front and shape everything else:

**The JSON is the contract.** The scene builder reads `movie_sequence.json` exactly as CineNode's `metadata-generator` produces it. It does not invent geometry, infer placements, or call an LLM. If the JSON is wrong, the scene is wrong; the pipeline does not paper over upstream issues.

**No LLM in the build path.** Phase 1's job is to be boring and repeatable. Gemini comes in later, at the styling step, where its judgment matters. The geometry compiler is pure Python that runs in headless Blender in seconds.

**Reusable assets, archetypes, and standing sets, not per-scene geometry.** The CineNode pipeline composes scenes from three layers:

1. **Archetypes** — characters, vehicles, animals (`character_standing`, `sedan`, `dog`).
2. **Standing sets** — the rooms / locations they inhabit (`warehouse`, `tavern`, `airplane_cabin`).
3. **Dressing props** — furniture and small objects (`coffee_mug`, `bookshelf`, `gurney`).

A library of ~112 hand-modeled placeholders and 40+ high-fidelity standing sets (`props_library.blend`) is built once and consumed by every scene. The scene builder spawns instances by collection name and positions them. Furthermore, the pipeline utilizes an expanded library of 18 high-fidelity 3D scene **archetypes** (stored in `templates/<id>/`) covering face-to-face and side-by-side patterns. This ensures rapid and consistent spatial blocking without hardcoded math.

**Snap points, not hardcoded offsets.** Every asset and standing set declares named anchor points (`surface`, `seat_N1`, `hinge_L`, `pillow`, etc.) or **Action Zones** (`seated_at_bar_zone`, `at_door_outside_zone`) as child Empties. The runtime resolves them to world coordinates, so "place a character in the tavern's bar zone" is a one-line lookup, not a manual computation that drifts when the set dimensions change.

**Frontal pose interpretation.** When OpenPose JSON poses are applied to rigged characters, we solve bone rotations entirely in the image plane (a "frontal solve"). The pose is correct when viewed from the source camera's angle and increasingly approximate from other angles. This is acceptable because the structural conditioning pass renders through the same camera that NB2 will see — the approximation is invisible downstream.

**Graceful fallbacks at every layer.** Missing rigged character file → primitive humanoid. Unknown JSON prop id → labeled crate proxy. Missing pose JSON → rest pose with a log line. The pipeline never refuses to build because of one missing input.

## Module map

```
                   movie_sequence.json
                            │
                            ▼
                   ┌──────────────────┐
                   │  scene_builder   │  (top-level orchestrator)
                   └─┬─────┬─────┬────┘
                     │     │     │
       ┌─────────────┘     │     └─────────────┐
       ▼                   ▼                   ▼
┌─────────────┐    ┌──────────────┐   ┌──────────────┐
│asset_loader │    │pose_retarget │   │  inline      │
│             │    │  (optional)  │   │  primitive   │
│  spawns     │    │              │   │  humanoid    │
│  props from │    │  applies     │   │              │
│  library    │    │  OpenPose    │   │              │
└──────┬──────┘    │  to rigged   │   └──────────────┘
       │           │  meshes      │
       │           └──────────────┘
       ▼
┌───────────────┐
│ props_library │ ◀─── built once by props_library_builder
│    .blend     │      using asset_dsl + asset_builders +
└───────────────┘      standing_set_builders


  Standing Set Integration Pipeline
  ─────────────────────────────────

  standing_set_builders.py                 archetype_generator.py
            │                                         │
            │  generate_set_catalog.py                │  (Exports blocking_pattern)
            │  (AST + regex extraction)               ▼
            ▼                                   template.json
  standing_sets_catalog.json ──► StandingSetCatalog   │
                                        │             │
  scene location_prompt ──────► StandingSetMatcher    │
                                        │             │
                              ┌─────────┴─────────┐   │
                              │ confidence ≥ 0.6? │   │
                              └─────────┬─────────┘   │
                            yes │           │ no      │
                                ▼           │         │
                   BlockingPatternMatcher ◄─┘─────────┘
                   (Matches actor slots to set action zones)
                                │
                                ▼
                   render_scene.py     (current pipeline,
                   --standing-set      no change)
                          │
                          ▼
                  beauty.png + depth.png
                  (with set geometry)
                          │
                          ▼
                  metadata.json
                  (standing_set_id,
                   wall_features)
                          │
                          ▼
              Stylist + Orchestrator
              (NB2 prompt enrichment)
```

### `asset_dsl.py`

A tiny vocabulary for building props library assets and standing sets: `box`, `cylinder`, `cone`, `sphere`, `torus`, plus an `AssetCollection` context manager that handles scene isolation and snap-point creation. Asset code reads like a spec, not modeling code.

Each asset is built into a fresh, name-isolated collection. Object names are namespaced with the asset id (`dining_table__top`) so common names like `top` or `body` don't collide across assets in Blender's global namespace. Snap points and action zones are stored on Empties as custom properties, queried via `obj.get("snap_name")` or `obj.get("is_action_zone")`.

### `asset_builders.py`

One function per asset (`build_dining_table`, `build_sofa_3seat`, `build_handgun`, etc.), all using the DSL. Currently 112 assets covering furniture, hand props, architectural elements, vehicles, and a few outdoor pieces. Adding an asset is a 10–20 line function plus one line in the `BUILDERS` dict at the bottom.

### `standing_sets/` & `standing_set_builders.py`

Builders for large location-scale assets (`warehouse`, `tavern`, `hospital_or`, etc.) that combine architectural shell, fixed dressing, and lighting into a single collection.
- **Modular Package (`blender/standing_sets/<set_id>.py`)**: Each of the 45+ standing sets is organized into its own module with `@register_set("<set_id>")`. Shared lighting primitives and architectural macros live in `blender/standing_sets/_common.py`.
- **Declarative JSON Descriptors (`blender/sets/<set_id>.json`)**: Standalone JSON specifications containing spatial dimensions, action zones, wall features, and lighting profiles.
- **Backwards-Compatible Facade (`blender/standing_set_builders.py`)**: Re-exports all builders and registry definitions so downstream code and legacy tooling continue to function seamlessly.

Conventions:

- All meters, real-world scale.
- Origin at the natural floor-contact / wall-anchor / bottom-center.
- Snap points expose where a character sits, where a prop's surface is, where a door's hinge attaches.
- Action Zones handshake with character archetypes to drive scene matching.

### `generate_set_catalog.py`

A build-time tool that extracts metadata from `blender/standing_sets/` into `standing_sets_catalog.json` and syncs individual `blender/sets/<set_id>.json` descriptors. Uses AST parsing and regex — **no Blender dependency**. For each standing set it extracts:

- **set_id** — from `STANDING_SET_BUILDERS` registry keys
- **summary / description** — from the builder function's docstring
- **dimensions_m** — `[W, D, H]` parsed from variable assignments in the function body
- **action_zones** — from `action_zone(ac, "name", ...)` calls, including `archetype_tags`
- **wall_features** — directional wall descriptions extracted from docstrings and comments
- **keywords** — derived from set_id + docstring tokens, for fuzzy matching
- **compatible_archetypes** — heuristic mapping of which archetypes fit this set

Run after modifying any standing set builder:

```bash
python3 blender/generate_set_catalog.py --out blender/standing_sets_catalog.json
```

### `props_library_builder.py`

The driver script. Runs every asset and standing set builder, accumulates output into a `PropsLibrary` scene that survives per-asset wipes, saves the result to `props_library.blend`, and emits a `props_library.manifest.json` describing every asset's snap-point and action-zone inventory.

The two-scene staging dance is the key implementation detail: each asset build wipes its scene at start to guarantee isolation, but a sidecar library scene holds finished assets so the wipe never touches them.

### `render_scene.py`

Renderer for templated archetype scenes. Loads an archetype `.blend`, binds character and prop slots from a binding JSON, applies perturbation, and batch-renders beauty + depth images per camera.

**Standing set compositing** — When called with `--standing-set <set_id>`, the renderer uses a **set-aware build path** (`_build_with_standing_set`):

1. **Resets the scene** and spawns the standing set from `props_library.blend` at origin
2. **Matches blocking zones** — intersects the archetype's `BLOCKING_PATTERN.zone_requirements` tags with the standing set's action zone `archetype_tags` to produce a `zone_assignments` dict (e.g. `ACTOR_A → table_seat_N_zone`)
3. **Pre-sets environment skip** — calls `set_skip_environment(True, zone_assignments)` to activate the systemic deduplication layer in `archetype_helpers.py` (see below)
4. **Calls `build(props_lib, zone_assignments=...)`** — the archetype builds its cameras and actors, but furniture/props are automatically skipped and actors are automatically placed at standing set zone positions
5. **Clamps cameras** to the set's bounding box and embeds set metadata into each shot's `metadata.json`
6. **Director-driven beat-blocking alignment** — Applies beat-driven relational blocking parameters by mapping each shot to its target beat positions, dynamically setting the camera's subject/look-at target to focus correctly on the active characters for that specific beat.

**Automatic deduplication & Z-snapping** — `archetype_helpers.py` provides systemic mechanisms that prevent duplicate furniture and automatically align actor heights/props to the physical geometry when compositing with standing sets, without requiring per-archetype code changes:

- **`append_asset()`** auto-skips any asset whose `instance_name` doesn't start with `ACTOR_` or `HERO_` when `_SKIP_ENVIRONMENT` is True. This prevents all archetype furniture (tables, chairs, lamps, etc.) from spawning.
- **`seat_actor()` / `stand_actor()`** auto-resolve actors to their matched zone positions from the global `_ZONE_ASSIGNMENTS` store when the archetype's furniture reference is `None` (because it was skipped).
- **`build_room_shell()`** becomes a no-op, since the standing set provides all environment geometry.
- **Dynamic Surface Z-Snapping**: Set-aware archetypes query standard surface snap points on the active standing set (e.g., matching prefixes like `table_`, `desk_`, `counter_` and ending with `_C`) to auto-detect the physical height of the furniture. It then automatically snaps seated actor hands/hips and hero props (e.g., `HERO_PROP_1`, `HERO_PROP_2`, etc.) to rest perfectly on the standing set's surfaces.

This means all 3D archetypes are fully set-aware out of the box and seamlessly adapt to custom furniture geometry. The `ACTOR_*` / `HERO_*` naming convention for `instance_name` is load-bearing — see Known gotchas.

Usage:

```bash
blender --background --python render_scene.py -- \
    --binding binding.json \
    --out-dir output/ \
    --props-library props_library.blend \
    --standing-set restaurant_booth \
    --standing-set-catalog standing_sets_catalog.json \
    --render-engine EEVEE
```

**Render Engine Configuration & Settings**:
- **EEVEE (Default)**: Automatically configured with enhanced real-time settings including Ambient Occlusion (AO), Screen Space Reflections (SSR), Bloom, high shadow map sizes, and Volumetric shadows.
- **Cycles**: Can be activated by passing `--render-engine CYCLES`. Configured with path-traced rendering, automatic CUDA/OptiX GPU compute devices enablement, denoising, and low-contrast Film color profiles.
- **Film Transparency**: Correctly handles transparent/non-transparent background settings to keep window/door skies visible in beauty renders while rendering correct transparent borders in depth/mask passes.

**ID Pass (Actor Visibility Mask)**:
- In addition to beauty and depth passes, the renderer executes a dedicated flat emission pass (the **ID Pass**) to output `id_pass.png` / `id_pass_end.png` in each shot directory.
- All scene lights and environment geometry (walls, floors, ceilings, furniture, props) are hidden, leaving only the active characters.
- Character mesh materials are overridden with a flat emission material (`ShaderNodeEmission` at strength 1.0) displaying their exact mannequin identity color (e.g. pure red, pure green, pure blue).
- World background is forced to pure black and film transparency is enabled, generating a pixel-perfect, lighting-independent silhouette mask of the visible actors on a transparent black background.
- This mask is registered in the shot metadata JSON via `id_pass_path` and is consumed by the downstream `MannequinEditor` to perform reliable, false-positive-free visibility checks.

**Micro-Drama Camera Coercion**:
- To optimize for 9:16 vertical layouts, when `--video-type micro-drama` is passed to the pipeline, the system automatically coerces all Over-The-Shoulder (OTS) cameras to their clean close-up equivalents.
- Coercion occurs at two stages: first, the orchestrator coerces shot types in the sequence from `'OTS'` to `'MCU'`. Second, right before writing `binding.json`, the orchestrator replaces any assigned OTS template camera names (e.g., `CAM_ots_a_over_b`) with their clean, non-OTS counterparts (e.g., `CAM_mcu_a_clean`) using the available camera list of the matched archetype.


### `asset_loader.py`

Runtime helper used by the scene builder. `AssetLibrary("props_library.blend")` opens the library; `library.spawn(asset_id, instance_name, location, yaw_deg)` appends a fresh copy and returns its root object; `library.snap_world(root, "surface")` resolves a snap point to world-space coordinates.

### `pose_retarget.py`

Optional. Applies OpenPose BODY_18 keypoint JSONs to rigged Blender armatures using a frontal solve. Maps from OpenPose limbs to bone names via per-rig dictionaries (`MIXAMO`, `RIGIFY`); add new rigs with ~10 lines. Gracefully sits out if the file isn't present — the scene builder falls back to primitive humanoids.

### `scene_builder.py`

The top-level orchestrator. Reads `movie_sequence.json`, resolves JSON prop ids to library asset ids, spawns everything, places characters, creates per-shot cameras, and saves the `.blend`.

The `JSON_PROP_TO_ASSET` dict at the top is the only translation layer between the JSON's vocabulary (`RED_VELVET_CAKE`, `VOTIVE_CANDLE`) and the library's (`cake`, `votive_candle`). To add support for a new JSON prop type, add a one-line entry there.

## End-to-end process

### One-time setup

#### 1. Build the props library

This produces `props_library.blend` and a manifest. Re-run any time you add or change an asset.

```bash
blender --background --factory-startup --python blender/props_library_builder.py -- \
    --out blender/props_library.blend \
    --manifest blender/props_library.manifest.json
```

Expected: 112 `[ok]` lines and no failures. Open `props_library.blend` in Blender to inspect; switch to the `PropsLibrary` scene from the scene picker in the top header.

#### 1b. Generate the standing set catalog

Extracts metadata from `standing_set_builders.py` into a JSON catalog used by the Orchestrator's standing set matcher. Re-run after adding or modifying any standing set builder.

```bash
python3 blender/generate_set_catalog.py --out blender/standing_sets_catalog.json
```

Expected: `45 standing sets cataloged` (or more, as sets are added). No Blender required.

#### 1c. Fetch PBR environmental textures

Standing sets and props use a high-fidelity PBR texturing system with Box projection. To download the mapped 1K textures from ambientCG (or generate solid-color fallback images using Pillow if offline):

```bash
python3 generate_pbr_textures.py
```

Expected: All 17 texture packs successfully downloaded and unpacked under `blender/textures/pbr/` or generated as solid color fallbacks.

#### 1d. Generate the standing set contact sheet

To verify all standing sets (checking for broken materials, missing sets, or lighting regressions), you can generate a contact sheet.

* **Generate Text-Only Catalog (No Blender required):**
  ```bash
  npm run contact-sheet
  ```
  or:
  ```bash
  python3 blender/generate_contact_sheet.py --catalog-only
  ```

* **Render Visual Grid Contact Sheet (Requires Blender):**
  ```bash
  blender --background --factory-startup --python blender/generate_contact_sheet.py -- \
      --library blender/props_library.blend \
      --out blender/contact_sheet.png \
      --cols 6
  ```

Expected: Visual grid image saved to `blender/contact_sheet.png`.

#### 2. (Optional) Register rigged characters

If you have rigged `.blend` files for specific characters, create an `asset_registry.json`:

```json
{
  "SARAH": {
    "blend_path": "rigs/female_v1.blend",
    "armature_name": "Armature",
    "bone_map": "mixamo",
    "facing_offset_deg": 0.0,
    "pose_aliases": {}
  },
  "MARK": {
    "blend_path": "rigs/male_v1.blend",
    "armature_name": "Armature",
    "bone_map": "mixamo"
  }
}
```

Without this file, every character is a primitive humanoid — that's fine for blocking and for OpenPose-style structural rendering.

#### 3. (Optional) Populate the pose library

A directory of OpenPose BODY_18 JSONs:

```
poses/
  seated_neutral.json
  seated_hands_on_table.json
  seated_defensive.json
  dance_01.json
```

The scene builder looks up poses by key (derived from `posture`); any unmapped posture falls back to `seated_neutral`.

### Per-scene build

For each scene in your project:

```bash
blender --background --factory-startup --python scene_builder.py -- \
    --json /path/to/movie_sequence.json \
    --props-library props_library.blend \
    --out scene_01.blend
```

With rigged characters and poses:

```bash
blender --background --factory-startup --python scene_builder.py -- \
    --json /path/to/movie_sequence.json \
    --props-library props_library.blend \
    --asset-registry asset_registry.json \
    --pose-library poses/ \
    --out scene_01.blend
```

The output `scene_01.blend` contains:

- A `Scene Collection` with `Room`, `Props`, one `Character_<id>` collection per character, and `Cameras`
- One named camera per shot in the JSON (e.g. `SHOT_001` through `SHOT_013`), plus `ESTABLISHING`
- Active camera set to the first shot

Open it in Blender, select any camera in the outliner, press `Ctrl+Numpad 0` to look through it.

### Inspecting and adjusting

The geometry is debug-quality but the camera placements and prop positions are exactly what the JSON specified. Things to verify visually:

- **Character placements clear the table.** If a character's pelvis is inside the table's footprint, the JSON's character XY coordinates need to push out farther.
- **Cameras aim at sensible vertical heights.** The builder derives `look_at.z` from each shot's `blocking_anchor` (`SARAH` → eye height, `TABLE` → table-top height). If a camera is aimed at a wall, check the JSON's `blocking_anchor` and `blocking_data.camera.yaw`.
- **Coverage side is consistent.** All cameras should be on the same side of the line of action. The JSON's `axis_of_action.side_for_coverage` controls this; if cameras are on both sides, that's a JSON issue.

The cheap iteration loop is: edit the JSON, re-run `scene_builder.py`, reopen the `.blend`. The build takes a few seconds.

## Background Anchors Pipeline

To support high-fidelity styling in Nano Banana 2 (NB2) and eliminate environmental hallucination (where the AI redraws walls, doors, or windows differently from shot to shot), the pipeline implements a **Background Anchors Pipeline**.

### How it works
1. **Snap Point Definition**: Each standing set in `blender/standing_set_builders.py` declares five canonical camera/target pairs as snap point empties.
2. **Discovery & Rendering**: During the 3D staging phase, `blender/render_scene.py` recursively scans the active standing set collection for `anchor_cam_` and `anchor_target_` prefixed snaps. If found, it headlessly renders these five standard views as clean background reference images (with all characters hidden).
3. **Downstream Styling Hook**: These images are saved inside the scene's output folder under `blocking_3d/<scene_id>/bg_anchors/`. Downstream, the Orchestrator loads this manifest and attaches the relevant wall reference image as `image 4` (the background reference) in the GenAI styling prompt. NB2 then faithfully copies the physical appearance and materials of the wall instead of inventing them.

### Snap Point Convention
Every real standing set must declare the following snap point pairs:
- **Establishing**: `anchor_cam_establishing` (camera position) & `anchor_target_establishing` (target point) — A wide, low-angle perspective looking at the main focal point of the set.
- **North Wall**: `anchor_cam_wall_north` & `anchor_target_wall_north` — A direct perpendicular view facing the North wall (`y = +D/2`).
- **South Wall**: `anchor_cam_wall_south` & `anchor_target_wall_south` — A direct perpendicular view facing the South wall (`y = -D/2`).
- **East Wall**: `anchor_cam_wall_east` & `anchor_target_wall_east` — A direct perpendicular view facing the East wall (`x = +W/2`).
- **West Wall**: `anchor_cam_wall_west` & `anchor_target_wall_west` — A direct perpendicular view facing the West wall (`x = -W/2`).

### Safe Distance Clamping Formula
To ensure the camera remains inside the room and does not clip behind wall geometry:
- **Standard offset**: Camera position is placed `1.5m` away from the target wall.
- **Safety Clamp**: In extremely narrow sets (like the elevator), the offset is dynamically scaled using the clamp formula: `max(half_dim - 1.5, half_dim * 0.33)`. This limits the camera pullback to 33% of the room's dimension, keeping it safely within the interior boundary.

### Wall Features & Descriptions Extraction
To enrich background anchor prompts with text descriptions without introducing garbage fragments, `generate_set_catalog.py` extracts structured wall descriptions using strict patterns:
1. **Structured Docstrings**: Lines must match `^\s*[-*]?\s*(NORTH|SOUTH|EAST|WEST)\s+wall\b[^:]*:\s*(.+?)\s*$` (e.g., `- North wall (back): floor-to-ceiling windows.`).
2. **Code Comment Banners**: Section headers in builder functions must match `# === DIRECTION WALL (description) ===` (e.g., `# === SOUTH WALL (solid, evidence board mounted on interior face) ===`), with the parenthetical content extracted.

Any matches containing coordinate code syntax (e.g. `x=`), coordinate names, bad leading punctuation, or trailing em-dashes `—`/semicolons `;` are automatically filtered out. If a wall has no extracted features, the pipeline gracefully omits the `[VISIBLE BACKGROUND]` block from the prompt entirely, relying purely on the camera reference images.

## Adding Master Cameras to Standing Sets

Standing sets can define **master cameras** — hand-placed wide/establishing camera positions baked into the set geometry. These are promoted to real Blender camera objects at render time, appearing in the outliner alongside archetype-generated cameras and participating in the shot scoring system.

This is useful when the archetype's template cameras don't cover a desirable angle for a specific location (e.g., a diagonal view across the convenience store counter that would clip through gondola shelves if placed dynamically).

### How it works

Master cameras use the same snap point mechanism as [background anchors](#background-anchors-pipeline), but with the `master_` prefix instead of `wall_` or `establishing`. At render time, `render_scene.py` discovers these snap pairs on the spawned standing set and promotes each pair to a real `bpy.data.cameras` object with metadata (`shot_type=WIDE`, `use_for=establishing,scene_master,background_dressing`). The promoted cameras are also injected into the template's camera list so they participate in shot scoring via `camera_matcher.py`.

### Step-by-step: adding a new master camera

#### 1. Find the camera position in Blender

Open the standing set's `.blend` file (or a rendered scene that uses it) and manually position a camera to the desired angle. Note the camera's:

- **Location** (X, Y, Z) — from the Properties panel → Object → Transform → Location
- **Target point** — the world-space point the camera should aim at (e.g., the center of the counter)
- **Focal length** — from Properties panel → Object Data (camera icon) → Lens

#### 2. Add snap points in the builder

In `standing_set_builders.py`, add a **camera/target snap pair** to the set's builder function. The naming convention is:

| Snap name                               | Purpose         |
| --------------------------------------- | --------------- |
| `anchor_cam_master_<descriptive_id>`    | Camera position |
| `anchor_target_master_<descriptive_id>` | Look-at target  |

The `<descriptive_id>` becomes part of the promoted camera's Blender name: `CAM_master_<descriptive_id>`.

To set a custom focal length (instead of the default 35mm), pass `focal_length=<value>` as a custom property on the camera snap:

```python
# Example: convenience store NE counter view
cam_snap = ac.snap("anchor_cam_master_ne_counter", (3.60, -3.28, 1.68))
cam_snap["focal_length"] = 22.78

ac.snap("anchor_target_master_ne_counter", (-3.95, 1.13, 1.14))
```

> **Tip:** Use a short, descriptive ID that encodes the view direction and subject. Examples: `ne_counter`, `sw_entrance`, `overhead_bar`, `aisle_long`.

#### 3. Rebuild the props library

The snap points are baked into `props_library.blend`. Rebuild after editing the builder:

```bash
blender --background --factory-startup --python blender/props_library_builder.py -- \
    --out blender/props_library.blend \
    --manifest blender/props_library.manifest.json
```

Verify the new snap points appear in the asset summary output for the standing set (e.g., `anchor_cam_master_ne_counter` and `anchor_target_master_ne_counter` in the snap points list).

#### 4. Re-run the pipeline

Run the normal generation command. The log should show:

```
📷 Promoted standing-set master camera: CAM_master_ne_counter (lens=22.78mm)
```

The camera will appear in the Blender outliner as `CAM_master_ne_counter` alongside the template cameras.

### Naming convention summary

```
anchor_cam_master_<id>       →  CAM_master_<id>       (promoted camera object)
anchor_target_master_<id>    →  (consumed, not visible — used only for aim direction)
```

The `<id>` must match between the `cam` and `target` snaps. If a camera snap has no matching target snap, it is silently skipped.

### How promoted cameras are scored

Promoted master cameras receive the following default metadata:

| Property    | Value                                                 |
| ----------- | ----------------------------------------------------- |
| `shot_type` | `WIDE`                                                |
| `use_for`   | `establishing`, `scene_master`, `background_dressing` |
| `clean`     | `false`                                               |

This means they are candidates for establishing shots, scene-master overviews, and background dressing renders. They will not be selected for tight dialogue coverage (MCU, CU, OTS) — those are handled by the archetype's dynamic camera system.


## Custom JSON-Configured Sets (Manually Created Sets)

To support manually modeled custom scenes (e.g. city streets, parks, custom rooms) without needing to write custom Python builder functions in `standing_set_builders.py`, the pipeline supports **Custom JSON-Configured Sets** placed in the `blender/sets/` directory.

### Setup and Discovery
To add a new manually modeled set:
1. Place the `.blend` file (e.g., `city.blend`) in the `blender/sets/` directory.
2. Place a matching `.json` config file (e.g., `city.json`) in the same `blender/sets/` directory.

### Config format
The `.json` config maps the set identifier to the `.blend` asset and defines action zones:
```json
{
  "set_id": "city_street",
  "blend_path": "blender/sets/city.blend",
  "collection_name": "Collection",
  "dimensions_m": [30.0, 30.0, 10.0],
  "description": "City street scene with sidewalk and scaffolding.",
  "compatible_archetypes": ["bench_park_2p"],
  "action_zones": [
    {
      "name": "park_bench",
      "blender_name": "BenchAnchor",
      "aliases": ["bench", "park_bench_zone"],
      "archetype_tags": ["two_shot_seated", "bench_sitting"],
      "facing_deg": 180.0
    }
  ]
}
```

### How it works
1. **Dynamic Discovery**: At runtime, `AssetLibrary` scans the `blender/sets/` directory for `.json` files (excluding `sets_registry.json`).
2. **Metadata Contract**: Each set JSON metadata specifies the `set_id`, `blend_path`, `collection_name` (main geometry), and `action_zones` config.
3. **Multi-Collection Loading**: When the set is spawned, `AssetLibrary.spawn` appends all collections from the set's `.blend` file (ensuring helper collections like `Anchors` containing action zone empties are imported).
4. **Action Zone Property Stamping**: The loader automatically matches imported Empty objects to the zone definitions in the JSON config using their name or `snap_name` (properly stripping Blender numeric duplicate suffixes like `.001`). It then stamps custom properties (`snap_name`, `is_action_zone`, `facing_deg`, `archetype_tags`) onto the imported objects.
5. **World Setting Preservation**: If the custom set blend file contains a custom World environment setting, it is appended and assigned to the active scene (`bpy.context.scene.world`), preserving the set's original ambient lighting and background shader settings.

For details on preparing these sets in Blender, see [blender/sets/PREPARING_SETS.md](file:///home/leon/Downloads/shots/blender/sets/PREPARING_SETS.md).


## Scene-Per-Shot Builder (`shot_scene_builder.py`)

For productions using custom generated sets, the pipeline uses a **Scene-Per-Shot** architecture instead of the monolithic single-file approach used by `render_scene.py`. This builder produces a master `base_scene.blend` plus isolated per-shot `.blend` files connected via Blender's Library Linking system.

### Architecture: Base Scene → Shot Files

```
base_scene.blend                    shot_files/
├── Master_Set (collection)    ──── shot_001.blend  (links Master_Set, Master_Cameras)
│   ├── Wall_North                  shot_002.blend  (links Master_Set, Master_Cameras)
│   ├── Wall_East                   shot_003.blend  ...
│   ├── Floor, Ceiling, ...         ...
│   └── [All set geometry & props]  shot_021.blend
├── Master_Cameras (collection)
│   ├── CAM_master, CAM_2shot, ...
├── Char_CHLOE (collection)    ──── Overridden per-shot (allows positioning)
├── Char_DR_VALENTINE (collection)  Overridden per-shot
└── Char_LIEUTENANT (collection)    Overridden per-shot
```

**Key design decisions:**

1. **Set geometry (`Master_Set`) is linked, not overridden.** This is the industry-standard pattern for live sync: the shot file contains a direct reference to the `Master_Set` collection in `base_scene.blend`. When you edit set geometry and save, every shot file sees the change immediately upon reopening.
2. **Character collections (`Char_*`) are Library Overridden.** This allows per-shot dynamic positioning via `apply_beat()` — each shot can place characters at different action zones without affecting other shots.
3. **Base scene protection.** The builder skips regenerating `base_scene.blend` if it already exists, preserving manual edits. Only `--force-build` overwrites it.

### CLI Usage

```bash
blender --background --python blender/shot_scene_builder.py -- \
    --binding <binding.json> \
    --out-dir <output_dir> \
    --props-library blender/props_library.blend \
    --standing-set <set_id> \
    --standing-set-catalog blender/standing_sets_catalog.json \
    [--render-engine EEVEE|CYCLES] \
    [--video-type movie|micro-drama] \
    [--shot <shot_id>] \
    [--force-render] \
    [--base-only] \
    [--skip-render]
```

| Flag | Default | Purpose |
|------|---------|---------|
| `--binding` | _(required)_ | Path to `binding.json`. |
| `--out-dir` | _(required)_ | Output directory for base scene and shot files. |
| `--props-library` | `blender/props_library.blend` | Compiled props library. |
| `--standing-set` | `None` | Standing set ID to composite. |
| `--standing-set-catalog` | `None` | Path to `standing_sets_catalog.json`. |
| `--render-engine` | `EEVEE` | `EEVEE` (fast) or `CYCLES` (photorealistic). |
| `--video-type` | `movie` | `movie` (16:9) or `micro-drama` (9:16). |
| `--shot` | `None` | Render a single shot only. |
| `--force-render` | off | Re-render even if cache matches. |
| `--base-only` | off | Build only `base_scene.blend`, no shot derivation. |
| `--skip-render` | off | Derive shot files but skip rendering. |
| `--render-only` | off | Render existing shot files without re-deriving them. Preserves manual edits. |

### Editing `base_scene.blend` Manually

The primary workflow for art-directing a scene is:

1. **Run the builder** to generate `base_scene.blend` + shot files.
2. **Open `base_scene.blend`** in Blender's GUI and make edits: move furniture, adjust lighting, add/remove props.
3. **Save and close** `base_scene.blend`.
4. **Open any `shot_NNN.blend`** — your changes appear automatically via the linked library.

#### ⚠️ Collection Membership Gotcha

When you add or duplicate objects in Blender's GUI (Shift+D, Add → Mesh, etc.), Blender places them into the **active Scene Collection (root)** — **not** into `Master_Set`. Since shot files only link the `Master_Set` collection, objects sitting in the root are invisible to them.

**How to fix:** Before adding/duplicating objects:

1. **Select `Master_Set`** in the Outliner so it becomes the active collection (right-click → Set Active Collection, or simply click on it).
2. Now any object you add or duplicate will be placed directly into `Master_Set`.
3. If you already added objects to the wrong collection, drag them from `Scene Collection` into `Master_Set` in the Outliner. Or right-click an object → Move to Collection → `Master_Set`.

**How to verify:** Run this diagnostic to list any orphaned root objects:

```bash
blender --background base_scene.blend --python-expr "
import bpy
root = bpy.context.scene.collection
for o in root.objects:
    in_named = any(o.name in c.objects for c in bpy.data.collections)
    if not in_named:
        print(f'⚠️  Orphan in root: {o.name} (type={o.type})')
"
```

#### Rules for Manual Edits

| ✅ DO | ❌ DON'T |
|-------|----------|
| Add/move objects within `Master_Set` | Leave objects in the root Scene Collection |
| Add lights and cameras to `Master_Set` / `Master_Cameras` | Delete or rename existing `Char_*` collections |
| Move walls, furniture, props freely | Change the `Master_Set` collection name |
| Add new geometry, materials, textures | Open a shot file and base file simultaneously in the same Blender instance |
| Save before opening shot files | Re-run the pipeline without `--skip-render` if you only want to preview edits |

#### Re-Rendering After Manual Edits (Syncing to Video Village UI)

Editing `base_scene.blend` auto-syncs the `.blend` files via Library Linking, but the **rendered images** (`beauty.png`, `depth.png`) shown in the Video Village UI are static PNGs on disk. To update them after manual set edits, re-render:

```bash
blender --background \
  --python blender/shot_scene_builder.py -- \
  --binding output/<movie_id>/blocking_3d/<scene_id>/binding.json \
  --out-dir output/<movie_id>/blocking_3d/<scene_id> \
  --props-library blender/props_library.blend \
  --standing-set <set_id> \
  --standing-set-catalog blender/standing_sets_catalog.json \
  --force-render
```

For single-shot iteration, add `--shot shot_005 --force-render`. The Video Village UI detects updated file timestamps and refreshes automatically.

For a quick visual check without rendering, open any `shot_NNN.blend` directly in Blender's viewport — the linked `Master_Set` reflects your latest edits immediately.

#### Per-Shot Manual Editing (Cameras & Character Positions)

Unlike set geometry (which is shared via linked `Master_Set`), cameras and character positions can be adjusted **per-shot** in individual shot `.blend` files:

- **Cameras** are fully **local** objects in shot files — select and `G`/`R` to move/rotate freely.
- **Characters** are Library Overrides — position is editable, but you must keyframe (`I` → Location/Rotation) for the change to persist.

**Workflow:**

```bash
# 1. Derive all shot files (one-time)
blender --background --python blender/shot_scene_builder.py -- \
  --binding <binding.json> --out-dir <out_dir> \
  --props-library blender/props_library.blend \
  --standing-set <set_id> \
  --standing-set-catalog blender/standing_sets_catalog.json \
  --skip-render

# 2. Open a shot file in Blender GUI, adjust camera/characters, save.

# 3. Re-render the edited shot (preserves manual edits):
blender --background --python blender/shot_scene_builder.py -- \
  --binding <binding.json> --out-dir <out_dir> \
  --props-library blender/props_library.blend \
  --standing-set <set_id> \
  --standing-set-catalog blender/standing_sets_catalog.json \
  --shot shot_002 --render-only --force-render
```

> **⚠️ Important:** Do NOT omit `--render-only` when re-rendering after manual edits. Without it, the pipeline re-derives shot files from `base_scene.blend`, overwriting your manual camera/character adjustments.

#### Syncing Object Transforms Across Shot Files (`sync_object_transform.py`)

When you manually reposition or re-orient a mannequin or object in one shot file (e.g., `shot_001.blend` at frame 10) and want a subsequent shot file (e.g., `shot_002.blend` at frame 1) to start at that exact position, use `sync_object_transform.py`:

```bash
# Sync same object name across shot files:
blender --background --python blender/sync_object_transform.py -- \
  --source output/<movie_id>/blocking_3d/<scene_id>/shot_files/shot_001.blend \
  --target output/<movie_id>/blocking_3d/<scene_id>/shot_files/shot_002.blend \
  --object LIEUTENANT.rig \
  --source-frame 10 \
  --target-frame 1

# Sync updated camera (e.g., CAM_cu_b_clean) to ALL SUBSEQUENT shots in the scene:
blender --background --python blender/sync_object_transform.py -- \
  --source output/<movie_id>/blocking_3d/<scene_id>/shot_files/shot_005.blend \
  --target output/<movie_id>/blocking_3d/<scene_id>/shot_files/shot_*.blend \
  --object CAM_cu_b_clean \
  --subsequent \
  --source-frame 1 \
  --target-frame 1

# Sync between DIFFERENT object names (SOURCE:TARGET mapping):
blender --background --python blender/sync_object_transform.py -- \
  --source output/<movie_id>/blocking_3d/<scene_id>/shot_files/shot_001.blend \
  --target output/<movie_id>/blocking_3d/<scene_id>/shot_files/shot_002.blend \
  --object LIEUTENANT.rig:CHLOE.rig \
  --source-frame 10 \
  --target-frame 1
```

| Flag | Default | Purpose |
|------|---------|---------|
| `--source` / `-s` | _(required)_ | Source `.blend` file path containing the updated transform. |
| `--target` / `-t` | _(required)_ | Target `.blend` file path(s) (supports shell globs like `shot_*.blend`). |
| `--object` / `-o` | _(required)_ | Object name(s) to sync. Supports `SOURCE:TARGET` or `SOURCE=TARGET` mapping. |
| `--source-object` / `-so` | `None` | Explicit source object name (use with `--target-object`). |
| `--target-object` / `-to` | `None` | Explicit target object name (use with `--source-object`). |
| `--source-frame` / `-sf` | `10` | Frame number to copy location, rotation, and scale from. |
| `--target-frame` / `-tf` | `1` | Frame number to apply and keyframe transform in target file. |
| `--subsequent` | off | Only sync to shot files numbered *after* the source shot (e.g. `shot_006`+ when source is `shot_005`). |
| `--local` | off | Sync raw local coordinates instead of world-space matrix (default uses world-space matrix for exact spatial alignment). |
| `--no-keyframe` | off | Applies transform without inserting keyframes. |

**Start & End Frames:**

Each shot file has a 10-frame timeline. Frame 1 is the start pose, frame 10 is the end pose. The renderer produces `beauty.png` + `beauty_end.png` for both frames. To adjust the end-frame pose:

1. Open the shot `.blend` in Blender.
2. Scrub to frame 10.
3. Move the camera or character.
4. Press `I` → Location/Rotation to save the keyframe.
5. Save and render with `--render-only --force-render`.


## Human Models for Background Extras

Background extras (jurors, gallery spectators, bar patrons, etc.) can be spawned as realistic MakeHuman models instead of the default white blocky mannequins. The system uses `.blend` files exported from the MakeHuman Blender (MPFB) extension.

### Directory layout

```
blender/humans/
├── human_models.json          # Registry of available models
├── sitting_woman_01.blend     # Seated female model
├── sitting_man_01.blend       # Seated male model
├── standing_woman_01.blend    # Standing female model
└── standing_man_01.blend      # Standing male model
```

### Registry format (`human_models.json`)

The registry is a JSON file with three top-level arrays — `seated`, `standing`, and `neutral`. Each entry describes one model:

```json
{
  "seated": [
    {
      "id": "sitting_woman_01",
      "file": "sitting_woman_01.blend",
      "collection": "Collection",
      "hip_z": 0.80,
      "age": "adult",
      "sex": "female",
      "race": "caucasian",
      "clothing": "pinstripe suit with white blouse"
    }
  ],
  "standing": [
    {
      "id": "standing_man_01",
      "file": "standing_man_01.blend",
      "collection": "Collection",
      "hip_z": 0.0,
      "age": "adult",
      "sex": "male",
      "race": "caucasian",
      "clothing": "blue shirt with blue jeans"
    }
  ],
  "neutral": [
    {
      "id": "sitting_neutral_table",
      "file": "sitting_neutral_table.blend",
      "collection": "Collection",
      "hip_z": 0.80,
      "age": "adult",
      "sex": "neutral",
      "race": "neutral",
      "clothing": "neutral",
      "optimized_for": "table",
      "description": "mannequin sitting at a table, arms resting on table, standard upright sitting posture, useful for dining or interrogation scenes"
    }
  ]
}
```

| Field           | Required | Description                                                                                                                                    |
| --------------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| `id`            | Yes      | Unique identifier for the model                                                                                                                |
| `file`          | Yes      | `.blend` filename relative to `humans/`                                                                                                        |
| `collection`    | Yes      | Blender collection name inside the `.blend` (usually `"Collection"`)                                                                           |
| `hip_z`         | Yes      | Height of the hip contact point in meters (seated models only — used to align the model's bum with the chair seat surface; `0.0` for standing) |
| `age`           | No       | Metadata for future filtering (`"adult"`, `"elderly"`, etc.)                                                                                   |
| `sex`           | No       | Metadata for future filtering (`"male"`, `"female"`, `"neutral"`)                                                                              |
| `race`          | No       | Metadata for future filtering                                                                                                                  |
| `clothing`      | No       | Metadata for future filtering                                                                                                                  |
| `optimized_for` | No       | Specific layout/prop association (e.g. `"table"` or `"general"`; only for neutral mannequins)                                                   |
| `description`   | No       | Descriptive details of the model pose/posture (used by the spawner to match the most specific mannequin pose for a shot based on screenplay)   |

To add a new model, create the `.blend` file, add an entry to the appropriate array in `human_models.json`, and run `pack_human_textures.py` (see below). The spawner picks randomly from available models using a deterministic RNG seed, so adding more models increases visual diversity automatically.

Note: Some model poses were obtained from https://www.mixamo.com/.

### How spawning works (`human_spawner.py`)

`HumanModelRegistry` loads the JSON registry and provides `spawn_seated()` and `spawn_standing()` methods. Internally it:

1. Picks a random model from the registry using the caller's `rng` (deterministic)
2. On **first spawn** of a given model: appends the named collection from the `.blend` file using `bpy.data.libraries.load(link=False)` and caches the root objects
3. On **subsequent spawns** of the same model: duplicates the cached objects via `obj.copy()`, sharing mesh/material/texture data blocks to save memory
4. Wraps all appended/duplicated objects under a named Empty (e.g. `BG_EXTRA_diner_stool_1`)
5. Applies Z-offset so the model's hip contact point aligns with the seat surface
6. Applies yaw rotation (with +180° correction since MakeHuman models face -Y)

**Memory optimization:** The model cache is the key optimization. Without it, spawning 19 background extras in the courtroom (8 jurors + ~11 spectators) would load each `.blend` file from disk independently, creating full copies of all mesh, material, and texture data — potentially 500MB+ of unique texture data in VRAM. With caching, each unique model is loaded once; duplicates share the underlying data blocks and only allocate new Object wrappers for independent transforms.

The spawner is consumed by two call sites:
- **`set_populators.py`** — populates background extras in standard standing sets (bars, restaurants, etc.)
- **`courtroom_coverage.py`** — populates jurors and gallery spectators in the courtroom

Both fall back gracefully to the old procedural mannequins if the registry or `.blend` files are unavailable.

### Packing textures

MakeHuman models reference external texture images from the MPFB extension's data directory. When saved as `.blend` files, these textures are **not packed by default**, causing purple/untextured models when the `.blend` is appended into another scene.

**You must pack textures after creating or modifying any human model `.blend` file:**

```bash
blender --background --python blender/pack_human_textures.py
```

This script:
1. Iterates over every model in `human_models.json`
2. Opens each `.blend` file
3. For each unpacked image texture, searches known MPFB extension locations (`~/.config/blender/*/extensions/.user/blender_org/mpfb/data/`)
4. Packs found textures into the `.blend` file
5. **Only saves the file when textures were newly packed** — already-packed files are skipped to avoid unnecessary re-saves that can accumulate orphaned data blocks

Expected output: `📦 Packed: <texture_name>` for newly packed textures, `✅ Already packed` for existing ones. Files with no new packs show `⏭ Skipped save`.

To force re-packing all textures from their source files on disk (useful when MPFB source textures have been updated):

```bash
blender --background --python blender/pack_human_textures.py -- --force
```

> **Important:** Always run this script after creating a new human model in MPFB. If you skip this step, the models will render as solid purple in the pipeline.

### Optimizing textures

Background extras are small in frame (50–100px on a 1080p render), so their textures don't need to be full resolution. Many MakeHuman textures are 2K–4K, which is massive overkill for background figures and can cause VRAM exhaustion when loading many models.

**Run after packing textures to downscale and optimize:**

```bash
# Dry run first (see what would change without modifying files):
blender --background --python blender/optimize_human_textures.py -- --dry-run

# Apply with default 1024px max:
blender --background --python blender/optimize_human_textures.py

# More aggressive (512px — plenty for background extras):
blender --background --python blender/optimize_human_textures.py -- --max-size 512
```

This script:
1. Opens each `.blend` file from `human_models.json`
2. Downscales any packed texture larger than the max size (default 1024px), preserving aspect ratio
3. Purges orphaned data blocks (unused materials, meshes, images left over from MakeHuman exports)
4. Only saves when changes were actually made

A 4096×4096 texture uses ~67MB of GPU memory; at 1024×1024 it's ~4MB — a **16× reduction** per texture. This is critical for scenes with many background extras (e.g., a courtroom with 18+ models).

### Creating a new human model

1. Open Blender with the MPFB extension installed
2. Create the human using MPFB's tools (body, clothing, hair, etc.)
3. Pose the model (seated or standing) using MPFB's pose library
4. Save as `.blend` in `blender/humans/` (e.g. `sitting_woman_02.blend`)
5. Add an entry to `human_models.json` with the correct `hip_z` value
   - For seated models: measure the Z height of the hip/bum contact point
   - For standing models: use `0.0`
6. Pack and optimize textures:
   ```bash
   blender --background --python blender/pack_human_textures.py
   blender --background --python blender/optimize_human_textures.py
   ```
   > **Note:** These are separate scripts because they serve different purposes. **Packing** is always required — it embeds external MPFB textures into the `.blend` so the model is self-contained (without it, textures render as purple). **Optimizing** is optional but recommended — it downscales packed textures for memory efficiency. You might skip optimization for hero characters that need full-res textures, or re-run it later with a different `--max-size`.
7. Verify with the test: `blender --background --python blender/test_human_spawner.py`

Pose gallery for reference: http://www.makehumancommunity.org/posegallery.html

## What's next (Phase 2 onward)

This subsystem is the input to a larger pipeline:

- **Phase 2**: a render script that walks every camera in the `.blend` and emits a structural conditioning bundle per shot (low-sample beauty + depth + pose-projection + per-character/prop masks).
- **Phase 3**: a Genkit flow that sends each bundle plus character/prop reference images and a JSON-derived prompt to Gemini 3 Flash Image (Nano Banana 2), with an identity-lock chain across shots.
- **Phase 4**: a Veo 3.1 image-to-video step using each styled still as the start frame.

The PRD (`cinenode_3d_mode_prd.md`) describes the full architecture. This subsystem owns Phase 1 entirely; Phases 2–4 are downstream and read this `.blend` as input.

## Adding to the asset library

Every scene that fails to find a prop will log a `[warn] unknown JSON prop id` line and use a labeled crate proxy. The fix is one of:

1. **Map an existing asset** — if the new JSON id resembles a library asset, add to `JSON_PROP_TO_ASSET` in `scene_builder.py`.
2. **Add a new asset** — write a `build_<thing>()` function in `asset_builders.py`, register it in `BUILDERS`, rebuild the library. Rule of thumb: 10–20 lines of geometry + 2–4 snap points.

Authoring a new asset:

```python
def build_votive_candle():
    with AssetCollection("votive_candle") as ac:
        # Outer glass
        outer = cylinder("glass", 0.03, 0.06, (0, 0, 0.03))
        # Wax fill (slightly inset)
        cylinder("wax",  0.025, 0.04, (0, 0, 0.02))
        # Wick
        cylinder("wick", 0.001, 0.015, (0, 0, 0.05))
        ac.root = outer
        ac.snap("flame", (0, 0, 0.07))   # where light "comes from"
        ac.snap("bottom", (0, 0, 0))
```

Add `"votive_candle": build_votive_candle` to `BUILDERS`, rebuild the library, and update `JSON_PROP_TO_ASSET["VOTIVE_CANDLE"] = "votive_candle"`.

## Known gotchas

A handful of things worth knowing if you extend this code, mostly arising from Blender Python's quirks.

**`bpy.data.objects` is a global namespace.** Object data-block names live at the file level, not per-scene or per-collection. The asset DSL works around this by namespacing every object name with its asset id. If you write your own asset builders that bypass the DSL, expect name-collision auto-suffixing (`top.001`, `top.002`).

**`matrix_world` is computed lazily.** Reading `obj.matrix_world` immediately after creation gives stale values. Call `bpy.context.view_layer.update()` first, or only read world matrices in the next frame. The `AssetCollection.__exit__` does this before its parenting compensation.

**Parent assignment doesn't preserve world transform.** Setting `child.parent = root` instantly changes the child's world transform unless you compute `child.matrix_parent_inverse = parent.matrix_world.inverted() @ child.matrix_world` immediately afterward. The half-version (`matrix_parent_inverse = parent_world_inv` without the trailing `@ child.matrix_world`) is wrong and produces upside-down assets.

**Scene-scoped wipes vs global wipes.** `bpy.data.objects.remove(obj)` deletes a data-block from the file regardless of which scene "asks" for it. If you want to clear one scene's contents while preserving another's, walk the scene's collection tree explicitly and check `obj.users_scene` before removing.

**The torus operator needs an active scene context.** All other primitives in `asset_dsl.py` are built with `bmesh` ops which work headlessly without context. The torus is an exception because bmesh has no torus operator; we go through `bpy.ops.mesh.primitive_torus_add`. This is fine in the current setup but is the most fragile primitive in the DSL.

**Trailing commas after function calls.** `ac.snap("foo", (0, 0, 0)),` (note the trailing comma) is a one-tuple expression statement that throws away its value. Snap points still get created via `ac.snap`'s side effect, but the pattern is misleading and easy to copy-paste-multiply. The codebase doesn't have any of these; just be aware.

**`ACTOR_*` / `HERO_*` naming convention is load-bearing.** The systemic environment-skip system in `archetype_helpers.py` uses `instance_name` prefixes to distinguish actors and hero props (which always spawn) from furniture and dressing (which are skipped when a standing set provides the environment). Every `append_asset` call for a character must use an `instance_name` starting with `ACTOR_`, and every hero prop must start with `HERO_`. Anything else (e.g. `TABLE_01`, `CHAIR_A`, `FLOOR_LAMP`) is treated as environment furniture and will be silently skipped during standing set compositing.

**Newly spawned characters require view_layer updates before snapping.** Querying snap points (like `hips`) on newly spawned characters immediately after calling `lib.spawn()` without updating the view layer will read uninitialized skeletal bone matrices. This returns a hip Z offset of `0.0`, causing `place_seated_on_furniture()` to calculate `seat_world.z - 0.0 = seat_world.z` and seat the character with their feet/origin at the seat height, causing them to float in the air. Always call `bpy.context.view_layer.update()` immediately after `lib.spawn()` and before calling `place_seated_on_furniture()`.

**Avoid hardcoded coordinates for facing targets.** Hardcoding facing vectors or camera targets (e.g. using static variables like `lawyer_face_target`) will result in severe alignment errors when the archetype is composited in skipped-environment standing sets where physical furniture is offset differently. Always pass the actual Blender target actor object (e.g., `face_target=actor_witness`) or query the active standing set's snap points.

**Dynamic Camera Tracking with Posture Overrides.** When posture overrides are active (e.g., a character stands up or moves), the camera tracking logic must resolve the correct visible mannequin variant (e.g., `ELEANOR VANCE__standing`) rather than using the default seated rig mapped via `slot_to_obj_name`. If it uses `slot_to_obj_name` directly, the camera will track the hidden seated mannequin and frame an empty desk or empty space.

**Centralized Active Slot Tracking in Multi-Actor Loops.** In templates containing multiple characters of the same role (e.g., `ACTOR_LAWYER` and `ACTOR_OPPOSING_COUNSEL` in a courtroom), avoid using sequential loops to resolve active characters based solely on posture. Always prioritize the pre-resolved `active_lawyer_slot` (or the equivalent active slot resolved at the beginning of the frame) to prevent sequential slot occlusion.

**Cinematic OTS Framing Standard.** Constrain dynamic OTS camera lateral offsets between `0.22m` and `0.26m` (ideally `0.25m`), with a pullback distance of `0.80m` to `0.85m`. Pushing the lateral offset wider (e.g., `0.45m`) shifts the camera completely off the foreground character's shoulder line, losing the over-the-shoulder framing composition.

**Position-Based Staging in Two-Shots.** When creating dynamic camera frames of physical furniture (such as counsel tables in a courtroom), avoid mapping hardcoded slot IDs to specific cameras. Instead, use proximity/position-based checks (e.g., `pos.x < -0.5` and `pos.y < 2.2` to identify characters at the defense desk) to resolve which actors are physically sitting at the desk. This dynamically handles cases where slots/roles are swapped in the screenplay.

**Solid Viewport Shading Material Color Gotcha.** When creating dynamic materials programmatically (such as skin and clothing color palettes for extras), always assign the color to `material.diffuse_color = color` (as a 4-float RGBA tuple) in addition to setting the node-based BSDF Base Color input. Without setting `diffuse_color`, the meshes will render in raw Solid Viewport shading (storyboard mode) as identical plain gray.

**Armature-less Mesh Reparenting for Head Turns.** Humanoid placeholder mannequin assets (`character_seated`, `character_standing`) are composed of separate objects parented to a root Empty, rather than being posed via a skeletal armature. To make their head turns and looking direction natural:
1. Facial features (`eye_l`, `eye_r`, `nose`, `mouth`) are originally siblings of the `head` under the root empty due to the DSL's automatic parenting layout.
2. To turn the head naturally, you must recursively find the `head` mesh, parent the face features to it while preserving their world coordinates (via `matrix_parent_inverse`), and then apply a local Z-rotation (`rotation_euler[2]`) to the `head` mesh object.

**Posture Lean / Tilt Execution Order.** To break the robotic, identical upright mannequin silhouette, apply a tiny, index-seeded random body pitch (tilt forward/backward) and body roll (tilt side-to-side) to the root empty of the character. This **MUST** be done *after* calling the `seat_actor`/`stand_actor` placement helpers, as those helpers completely overwrite `rotation_euler`.

**Left-Right Flanking Chair Index Inversion.** When placing flanking assets (like chairs or zones at desks) along the X-axis, the index values have opposite spatial meanings on the left side (negative X, e.g., defense desk) vs the right side (positive X, e.g., prosecution desk). For instance, if chairs are flanking at X = -1.50 (defense desk) with offsets of -0.45 and +0.45, the outer chair (chair_0 at -1.95) and the inner chair (chair_1 at -1.05) will have an opposite inner/outer relationship compared to the prosecution desk (where +1.05 is inner and +1.95 is outer). Always ensure coverage/staging scripts map seats/zones to actors correctly. Inverting these indices (e.g., placing a seated defendant on the inner chair at -1.05 while a lawyer stands at the inner aisle zone at -1.05) causes severe character clipping (characters overlapping or floating in the air). Always trace and align index bindings carefully across asymmetric sets.

**Human model collection name collisions.** All MakeHuman `.blend` files export with `collection: "Collection"` as the internal collection name. When the same `.blend` is appended multiple times (e.g., 8 jurors from the same model), Blender auto-renames subsequent collections to `Collection.001`, `Collection.002`, etc. The spawner handles this correctly because it tracks new objects via a `before_objs` / `new_objs` diff set rather than by collection name. Do not rely on collection names for identifying spawned human model instances.

**Human model yaw correction.** MakeHuman models face -Y by default. The `human_spawner.py` adds +180° to the caller's `yaw_deg` to correct this. This means `yaw_deg=0` → character faces +Y (north), `yaw_deg=90` → faces -X (west). If extras appear to face backwards, check whether the yaw value accounts for this correction.

**LLM slot name typos.** The LLM occasionally misspells slot IDs (e.g., `ACTOR_LAWER` instead of `ACTOR_LAWYER`). This silently breaks dynamic camera re-aiming, causing cameras to point at the ceiling. The binding loader in `render_scene.py` includes a normalization pass (`_SLOT_TYPO_MAP`) that auto-corrects known typos. Add new entries to this map as they're discovered.

**Standing set mockup duplication.** When building archetypes that include mockup props (like tables, shelves, counters), always wrap those primitive builders in `if not is_environment_skipped():` checks. If skipped, initialize any corresponding lists (e.g. `fixed_props`) to empty. This prevents duplicate or clipping placeholder geometry from spawning when compositing within real, high-fidelity standing sets.

**Raycast-based auto-hide blockers.** Automated camera blocker detection checks lines of sight from the active camera to visible actors at three distinct heights (eye, chest, and waist). This multi-point check prevents narrow objects (like vertical metal frames) from slipping through. It automatically hides blocking standing set objects (walls, shelves, partitions). If an object belongs to a prefix group (such as `gondola_1`, `counter_wire_rack`, `donut_display_case`, etc.), all matching group elements must be hidden concurrently to prevent floating assets or partial frame visibility in the scene. If a new standing set introduces unique prefixes for group objects, their prefix keywords must be registered in `_auto_hide_blockers` in `render_scene.py`. Furthermore, central structural assets like the main checkout counters, bar counters, and office desks are explicitly exempted from auto-hiding to maintain staging logic and prevent hero props resting on them from floating.

**Torus primitive orientation and scale.** The `torus` constructor in `asset_dsl` places a torus on the XY plane by default. When rotated with `(0, 90, 0)`, it lies in the YZ plane (parallel to the cup/mug wall). For radial handles (such as on cups or mugs) that stick out, use `rotation=(90, 0, 0)` to rotate the torus into the XZ plane. To avoid a floating handle gap, position the torus center slightly inside the cup's radius (`location.x = R - offset`, e.g., `R - 0.013`), allowing the top/bottom curves to merge cleanly into the cup wall mesh.

**Dynamic Aspect Ratio Preservation in PBR Facades.** Standard generated textures (such as square 1:1 image facades) will stretch or squash horizontally or vertically when applied directly to meshes of arbitrary dimensions (e.g. narrow endcaps vs wide gondola shelves, or tall fridge units). To prevent this, dynamically scale the texture coordinate mapping node's X scale factor as `w_mesh / (ref_aspect * h_mesh)` (where `ref_aspect` is the reference aspect ratio, e.g. 1.0) based on the local bounding box dimensions, and center the texture horizontally using `0.5 * (1.0 - scale_x)`.

**Dynamic Material Instances for Shared Facade Textures.** If multiple facade elements (e.g. standard shelving and endcaps) share a base texture (like `shelf_snacks.jpg`), you MUST assign a unique material instance name incorporating the object name (e.g. `f"DRESS_MAT_{base_name}_{obj.name}"`) rather than a shared static material name. If they share a single material data block, the dynamic aspect ratio scaling calculations of the last processed object in the loop will overwrite and corrupt the mapping settings of all other objects.

**Hollow Panel Modeling for Glazed and Dressed Fixtures.** Storage fixtures containing shelf stock dressing or transparent glass doors (like fridges, display cases, or cigarette cabinets) must be modeled as hollow frame/panel assemblies rather than solid primitive boxes. Solid primitive boxes will either clip visually with the shelf stock inside or block the transparency of glass door materials.

**Staging and Doorway Clearance.** Display spinners, impulse card racks, and stackable shopping baskets placed near doorways must maintain at least a 0.5m clearance boundary from the door opening range to prevent clipping or blocking characters during entry/exit staging paths.

**Strict Camera Hide Manifest Enforcement.** Camera-specific actor culling rules (`hide` arrays in signature cameras like `CAM_low_angle_glass` or OTS shots) must be strictly respected, except when the actor is the current speaker/subject. If a foreground actor is exempt from culling because they are the speaker/subject, ensure their staging position does not block or occlude the camera lens view.

**Dynamic texturing loop coverage for built-in standing set geometry.** The dynamic texturing system in `set_populators.py` originally only scanned dynamically spawned catalog dressing instances (`spawned_instances`). However, if you add dynamic image textures (such as a freezer facade or a beverage station display screen) directly to objects constructed in `standing_set_builders.py`, the populator's texture mapping routine must scan the standing set's root collection tree (`[set_root] + spawned_instances` recursing through `children_recursive`). Furthermore, the built-in mesh objects must explicitly define custom properties `obj["wants_texture"] = True`, `obj["texture_id"] = "texture_name"`, and optional `obj["fallback_color"]` in the builder function.

**Mitigating Z-occlusion and Z-fighting for interior container facades.** When modeling textured facades representing the interior stocks of container fixtures (like frozen foods inside a chest freezer or goods inside a display case) covered by transparent glass, avoid placing the facade mesh flush against the container's solid boundary. Offset the facade slightly proud (e.g. `+0.006m` Z-height offset) above the container volume's top surface and underneath the glass geometry to prevent severe visual occlusion and Z-fighting.

**Inactive Character Hiding in Beat Resolution.** During runtime beat applications in `beat_resolver.py` (`apply_beat`), any characters from `slot_to_character` that are not listed in the active actors for the current beat are automatically hidden (including all posture variants) to prevent them from showing up in scenes they are not active in.

**Mesh Type Checks in Mock Environments.** When recursively checking set root collections (e.g. in `_find_zone_object`), verify that objects support properties like `.type` using safe lookups (such as `getattr(obj, 'type', None) == 'MESH'`) to avoid `AttributeError` failures in test environments that use mock objects.

**Relational Blocking Shot Sanitization.** To prevent Zod validation failures, any shot in the relational blocking array that references a global `beat` must not contain a shot-specific `actors` override array. The pipeline programmatically strips the `actors` overrides from beat-referenced shots at the end of token generation/refinement in `content-parser.ts`, ensuring that all parsed shots are preserved intact in `relational_blocking.shots` and correctly bound in Blender.

**Default Zone Orientation.** If a beat actor's `face` target cannot be resolved or is empty, the actor defaults to facing the action zone's predefined `facing_deg` yaw. This prevents characters from standing in sideways or incorrect orientations relative to their active stations (e.g., ensuring they face directly towards a counter or station they are interacting with).

**Doorway Exit Rule.** To automate realistic character exit trajectories, the beat schema resolves whether a beat represents departure or leaving (matching "exit", "leave", "depart" in the beat ID or description) and whether the zone is a doorway/entry. If triggered, the character's facing orientation is dynamically flipped by 180 degrees so they face out/away rather than standing backwards.

## Exterior Backdrops for Door/Window Openings

Standing sets with openings to the outside (roll-up doors, service doors, windows) use **backdrop planes** — flat textured rectangles placed behind the opening to simulate an exterior view. This system was developed for the warehouse set and applies to any set with exterior-facing openings.

### How it works

1. **Geometry**: In the standing set builder, create a `box()` with one near-zero dimension (e.g., `(8.0, 0.02, 5.0)` for a south-wall door) positioned behind the wall opening. Name it with `backdrop` in the object name so `render_scene._apply_backdrop_textures()` discovers it at render time.

2. **Material routing**: The backdrop is initially assigned `EMISSIVE_DAYLIGHT_SKY`. At render time, `_apply_backdrop_textures()` replaces this with an image-textured material based on the object name:
   - Names containing `warehouse` or `industrial` → `industrial_yard` material
   - Names containing `service_door` → `industrial_alley` material
   - Names containing `gas_station` or `convenience` → `gas_station` material
   - Everything else → generic `skyline` material

3. **Image textures**: Stored in `blender/textures/` (e.g., `industrial_yard_exterior.jpg`, `industrial_alley_exterior.jpg`). Each material constructor in `render_scene.py` loads the image and creates an emissive shader node.

### Lessons learned

**Generate straight-on images, not perspective shots.** Backdrop images with vanishing points or strong perspective look unrealistic when placed on flat planes — they create a "portal to another world" effect. Use telephoto-style, flat front-facing compositions with minimal depth distortion.

**Make backdrops significantly larger than the opening.** The camera can see around the edges of the backdrop from oblique angles. Size the backdrop at 2–3× the door/window opening dimensions and push it 1.0–1.5m behind the wall surface. For example, the warehouse roll-up door (3.5 × 3.0m opening) uses an 8.0 × 5.0m backdrop placed 1.5m behind the wall.

**Use distinct images for each opening.** If a set has multiple exterior openings, each should have a different backdrop image to prevent visual repetition and to sell the illusion that they look out onto different parts of the exterior. The warehouse uses a wide industrial yard for the roll-up door and a narrow alley with a dumpster for the service door.

**Match the world background color to the exterior.** Gaps between the wall geometry and backdrop planes reveal the Blender world background. The default grey is conspicuous. `_apply_backdrop_textures()` automatically sets the world background to a muted brownish-grey `(0.25, 0.22, 0.18)` when it detects exterior backdrops, so any visible gaps blend with the dirt/gravel tones in the backdrop images instead of showing a neutral grey void.

**Backdrop naming convention is load-bearing.** The object name must contain `backdrop` or `backplane` for `_apply_backdrop_textures()` to discover it. The material routing then uses additional keywords (`warehouse`, `service_door`, `gas_station`) to select the correct texture. If you add a new standing set with exterior openings, you must either match an existing keyword or add a new material constructor and routing branch.

## Set Dressing System

The generic set dressing system (`set_populators.py`) spawns small environmental props (barrels, pallets, tires, etc.) at predefined snap points on standing sets, controlled by a `dressing_catalog.json` configuration. This system is designed to be reusable across all standing sets.

### How it works

1. **Snap points**: The standing set builder declares named Empties (e.g., `barrel_anchor_1`, `pallet_anchor_3`, `tire_anchor_2`) at positions along the set's perimeter walls.

2. **Catalog mapping**: `blender/dressing_catalog.json` maps snap name prefixes to asset IDs:
   ```json
   {
     "barrel_anchor": "steel_barrel",
     "pallet_anchor": "wooden_pallet",
     "tire_anchor": "tire_stack"
   }
   ```

3. **Library fallback chain**: `populate_set_dressing()` tries the `dressing_library` first (convenience store shelves, etc.), then falls back to `props_library` for general-purpose assets.

4. **Spawn at render time**: Dressing is spawned during the standing set build phase in `render_scene._build_with_standing_set()`, after the set geometry is loaded but before cameras are rendered.

### Lessons learned

**Reject proxy fallbacks from the wrong library.** `AssetLibrary.spawn()` returns an invisible proxy (empty mesh with `is_proxy=True`) when it can't find the requested asset in its catalog. If `spawn_asset()` tries the dressing library first and the asset isn't there, it gets a non-None proxy back and never falls through to the props library. The fix: check `root.get("is_proxy")` after each spawn attempt and continue to the next library if the result is a proxy. Always clean up the proxy with `bpy.data.objects.remove(root, do_unlink=True)` before continuing.

**Use smooth shading on cylindrical/toroidal props.** Barrels, tires, pillars, and pipes look faceted and low-poly with flat shading (the default). Pass `smooth=True` to `cylinder()` and `torus()` DSL calls for any round asset. The `torus()` function in `asset_dsl.py` now supports this parameter alongside `cylinder()`, `cone()`, and `sphere()`.

**Match tire stack spacing to cross-section geometry.** When stacking torus primitives (like tires), the center-to-center spacing must equal `2 * torus_minor` (the cross-section diameter). Using an arbitrary spacing value larger than the cross-section creates visible floating gaps between elements. Derive spacing from the geometry parameters rather than eyeballing it.

**Keep sparse — place dressing along perimeter walls.** For industrial/warehouse sets, dressing should be minimal and pushed to the edges. Overloading the interior with props obscures action zones and makes the space feel cluttered. The warehouse uses 6 barrel anchors, 4 pallet anchors, and 2 tire anchors, all positioned within 1m of the walls.

**Don't tag specialized zones with generic archetype tags.** Action zones designed for specific dramatic purposes (e.g., `pillar_cover_n` for peeking around a pillar) should not include generic tags like `single_standing`. This causes the blocking pattern matcher to place regular actors in zones that are physically inappropriate — for example, a character standing flush against a pillar with their back to the scene. Restrict zone tags to the specific dramatic intents they serve (`cover_reveal`, `single_close`).

**Hero prop placement is archetype-dependent.** Props like clipboards, flashlights, and crowbars are placed by the archetype's template slot system, not by the standing set. If the archetype has table-based prop slots (e.g., `kitchen_counter_2p`) but the standing set has no table, props end up floating at the archetype's default coordinates. This is a known limitation — fixing it requires surface-aware prop placement in the archetype system.

## File reference


| File                          | Purpose                                                              |
| ----------------------------- | -------------------------------------------------------------------- |
| `asset_dsl.py`                | Primitive constructors and `AssetCollection` context manager         |
| `asset_builders.py`           | The 112 asset builder functions and the `BUILDERS` registry          |
| `asset_materials.py`          | Defines procedural and PBR environmental materials used by assets    |
| `generate_pbr_textures.py`    | Utility script to download/generate PBR environmental textures       |
| `standing_set_builders.py`    | 45+ standing set builders (warehouse, tavern, hospital, etc.)        |
| `sets/*.json`                 | Custom manual set JSON metadata configs                              |
| `sets/PREPARING_SETS.md`      | Step-by-step guide for preparing custom sets                         |
| `generate_set_catalog.py`     | Extracts standing set metadata → `standing_sets_catalog.json`        |
| `standing_sets_catalog.json`  | Build artifact — standing set descriptions, dimensions, zones        |
| `props_library_builder.py`    | Driver — runs all builders, saves `props_library.blend`              |
| `asset_loader.py`             | Runtime helper for spawning library assets in scenes                 |
| `render_scene.py`             | Archetype renderer with standing set compositing support             |
| `render_bg_anchors.py`        | Renders canonical wall reference images from anchor camera snaps     |
| `pose_retarget.py`            | OpenPose JSON → rigged armature retargeter (optional)                |
| `scene_builder.py`            | Top-level: `movie_sequence.json` → `scene.blend`                     |
| `human_spawner.py`            | `.blend`-based human model spawner for background extras             |
| `humans/human_models.json`    | Registry of available MakeHuman models (seated + standing)           |
| `humans/*.blend`              | MakeHuman model files with packed textures                           |
| `pack_human_textures.py`      | Packs external MPFB textures into human `.blend` files               |
| `optimize_human_textures.py`  | Downscales packed textures and purges orphan data for memory savings |
| `set_populators.py`           | Background extra population for standard standing sets               |
| `courtroom_coverage.py`       | Dynamic courtroom assembly (actors, cameras, jurors, spectators)     |
| `props_library.blend`         | Build artifact — the asset library (committed or rebuilt as needed)  |
| `props_library.manifest.json` | Build artifact — asset/snap-point inventory                          |
| `asset_registry.example.json` | Example rigged-character registry                                    |
| `cinenode_3d_mode_prd.md`     | Full PRD for the larger pipeline                                     |

## Neutral Actor Spawner Rig & Constraint Gotchas

When spawning or duplicating MakeHuman / Mixamo neutral models (`neutral_actor_spawner.py`), be aware that template models contain pose bone constraints (such as `Copy Location` or `Copy Rotation` on `mixamorig:Hips`) pointing to template objects (`Armature`).

- **Constraint Remapping:** `_duplicate_hierarchy` automatically remaps all pose bone constraint targets to the newly duplicated armature.
- **Stale Constraint Pruning:** Any constraints targeting external/un-duplicated template objects sitting at `(0, 0, 0)` are automatically removed. Failure to clean these constraints causes local bone transformations to counteract parent Empty transforms, pulling character mesh geometry back to origin `(0, 0, 0)` in the 3D viewport.

## Shot Image Generation, Character Staging & Styling Troubleshooting Guide

### 1. Orientation Detection for Animated Beats (Child Armature vs Root Empty)
- **Problem**: Characters in animated beats appeared facing the wrong direction in styled output (e.g., 3/4 back instead of 3/4 front).
- **Cause**: Blender's beat animation keyframes animate the child `Armature` object (`Char_NAME.rig`) or mesh, while the parent collection root Empty (`Char_NAME`) stays stationary at `(0,0,0)` with zero rotation. When computing camera-relative yaw, reading only the root Empty's matrix yielded `actor_fwd = (0, 1, 0)` regardless of character movement.
- **Fix**: In `render_markers.py` and `render_scene.py`, always resolve `trans_obj = armature_obj or mesh_primary or actor_obj` before computing `actor_fwd` and camera-space yaw (`actor_fwd_cam`). This guarantees `metadata.json` accurately records true front, 3/4, or profile angles for downstream AI conditioning.

### 2. Pre-positioning on Beat 1 & Establishing Shots
- **Problem**: Opening establishing shots placed characters at origin `(0,0,0)` or failed to assign slot coordinates.
- **Cause**: Implicit opening beats (e.g., `beat_1`) without explicit actor lists did not initialize the positioning cache.
- **Fix**: The scene builder must seed `last_known_state` with `first_positions` and invoke `apply_beat` on Frame 1 so characters inherit explicit non-origin slot zone coordinates from the establishing shot onward.

### 3. Pre-Production Character DNA Sanitization & Neutral Expressions
- **Problem**: Character turnaround reference sheets (`dna_sheet.png`) rendered with shocked/panicked facial expressions or in greyscale.
- **Cause**: Screenplay metadata parsed transient dramatic emotions (`"Anxious expression, wide fearful eyes, trembling hands"`), and turnaround prompts contained `"muted tones"` while conditioning on greyscale mannequin templates.
- **Fix**:
  - `PromptSanitizer.sanitizeCharacterDna()` strips transient eye states (`wide fearful eyes`, `panicked eyes`, `crying eyes`), hand states (`trembling hands`), and momentary emotions so reference sheets capture only invariant physical traits (hair, skin, face structure, wardrobe).
  - Character sheet prompts explicitly require **full vibrant natural color photography** and a **calm, relaxed, neutral facial expression** (relaxed eyes, neutral brow, closed relaxed mouth) across all views.

### 4. Sequential Mannequin Replacement & Localized Inpainting
- **Problem**: In multi-character wide/medium shots, replacing a secondary mannequin caused the diffusion model to redraw the entire scene, change existing characters into clones, alter room furniture, or displace the target character across the room.
- **Cause**: The diffusion model treated the turn as a full-image text-to-image prompt rather than a localized inpainting edit.
- **Fix**:
  - Prompts in `MannequinEditor` and `PromptOptimizer` Rule 5 strictly mandate **localized inpainting** of *only* the targeted placeholder color.
  - Prompts explicitly forbid altering already-photorealized characters in `Image 1`, forbid moving characters away from the placeholder's screen position, and forbid re-rendering room furniture or architecture.

### 5. Prop vs. Character Insert Discrimination
- **Problem**: Close-up prop insert shots (`INSERT`) had human faces hallucinated over props, or character close-ups had characters culled into props.
- **Cause**: Coarse checks on `shot_type === 'INSERT'` did not differentiate between pure prop shots and character-focused shots.
- **Fix**:
  - `isPropInsertShot` checks if `shot.subject` is an actual registered prop reference in the vault AND ensures character cameras (`CAM_CU_*`, `CAM_MCU_*`) are not treated as prop inserts.
  - Pure prop inserts cull background mannequins; character-prop interaction inserts use limb-scoped prompts that stylize only the interacting hand/sleeve and prop.

### 6. Automated Visual QA Gate Invariants & Self-Healing
- **Problem**: QA supervisor allowed hallucinated furniture or cloned characters to pass into the final frame.
- **Cause**: The QA schema only checked target replacement without comparing the output against the previous turn image.
- **Fix**:
  - `VisualQAGate.inspectCharacterReplacement` evaluates `compositionPreserved` against the input image: fails if previously photorealized characters were altered, fails if the new character shifted screen position, and fails if room furniture was regenerated.
  - Failures on attempt 1 inject surgical `repairPromptDelta` instructions into attempt 2.

### 7. Shot ID Normalization & Sequence Validation
- **Problem**: Running `director style --shot shot_34` exited silently without rendering any images.
- **Cause**: Re-parsing screenplays can consolidate or re-index shots (e.g. 35 draft shots re-indexed to 33 shots in `director_sequence.json`).
- **Fix**: `matchShotId` normalizes shot numbers (supporting `34`, `shot_34`, `shot_034`), and the CLI logs an immediate warning showing all valid shot IDs if a requested shot is not in `director_sequence.json`.

NOTE: Code generated with Claude: https://claude.ai/chat/6aad3b35-2a43-4f81-8caf-ce5fad517842

# Generate all archetypes

```
for arch in $(grep '^from \. import' archetypes/__init__.py | awk '{print $4}'); do
  echo "=== $arch ==="
  blender --background --python archetype_generator.py -- \
    --archetype-id "$arch" \
    --props-lib "props_library.blend" \
    --out "../templates/$arch"
done
```

# Generate a particular archetype

```
blender --background --python archetype_generator.py -- \
  --archetype-id restaurant_2p_table \
  --props-lib props_library.blend \
  --out ../templates/restaurant_2p_table
```

# Related documents
See `HOW_TO_ADD_SET.md` and `HOWTO_ADD_ARCHETYPE.md`