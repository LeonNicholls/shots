# Automated 3D Set Generation (`blender/sets/generator/` — Overlord v2)

Project Overlord v2 uses a **declarative JSON blueprint → deterministic spatial constraint solver → headless Blender compiler** architecture designed for **reference-grade 3D staging** across Gemini, local Ollama, and Ollama Cloud. Because downstream generative image models add photoreal textures and micro-detail, Overlord v2 prioritizes accurate room/alcove geometry, openings, exterior backdrops, catalog asset silhouettes (with clean `primitive_proxy` fallbacks), ergonomic `06_Markers` action zones, `08_Dynamic_Props` separation, and readable directional lighting.

## Pipeline Architecture

1. **`blueprint_schema.py`:** Typed `SetBlueprint` schema (`room` + `enclosure_type` (`interior`/`open_air`/`l_shape`/`vehicle_tube`) + `open_walls` + `parapet_height_m` + `alcoves` + `wings` (`open`/`doorway`) + `ceiling_type` (`flat`/`drop_tile`/`beams`/`coffered`/`open_sky`/`vaulted_tube`) + `palette` (`wall_style`/`floor_style`), wall-relative `openings`, parameterized `architecture_modules`, semantically anchored `placements` via `wall`/`floor`/`on_surface`/`relative_to`, `action_zones`, and `lighting`) plus flat `$ref`-free JSON Schema exporters (`blueprint_json_schema()`, `review_verdict_json_schema()`) and `BlueprintPatch` applier.
2. **`catalog_index.py` & `normalize_catalog_metadata.py`:** Indexes all 312 entries in `blender/assets/asset_catalog.json` (enriched with exact `dimensions_m`, `front_axis`, `directional`, `bottom_z_offset`, `top_surface_z`, and `pivot_xy_offset`), filters/remaps known low-quality or unit-broken GLBs (`ikea_sofa.glb` → `white_couch.glb`/`blue_sofa.glb`, misplaced desks on credenza labels → `white_dresser2.glb`), builds compact ~55-item `SetSpec` shortlists, and fuzzy-resolves asset IDs cleanly with `primitive_proxy` fallback.
3. **`solver.py`:** Pure-Python deterministic solver & auto-repair:
   - Clamps alcoves and openings inside host wall spans; maintains dual-band (`floor` vs. `upper`) `WallIntervalTracker` spacing (`>= 0.15m`, excluding wall trim), centers paired sconces flanking wall focals at standard eye-level/above-furniture heights, splits window-blocking draperies, and maintains doorway clearance keep-out zones + 2D walkability BFS corridors from doors to action zones.
   - Resolves `relative_to` and `on_surface` dependency graphs topologically (with cycle detection), preserves GLB aspect ratios, snaps major furniture to cardinal bearings (`0/90/180/270°`), enforces conversational/hearth/TV/bedroom ergonomics & L/U lounge grouping, synthesizes muted lounge/dining area rugs, separates floor furniture against static obstacles, and packs multi-prop tabletops via 2D repulsion/grid fallback.
   - Detects wet/rainy windows, infers semantic material parameters & `wall_style`/`floor_style` shaders, auto-detects `open_air`/`vehicle_tube` hulls & extends clamping/walkability BFS across L-shape `wings`, checks actor-handed `hero_prop_slots.py` placement expectations, normalizes `lighting_states`, auto-synthesizes missing `SetSpec` action zones, and clamps practical lights inside safe room bounds.
4. **`hero_codegen.py` & `pbr_textures.py`:** Runs sandboxed AST-validated LLM `bmesh`/`scene_lib` Python codegen for unmatched hero props (`--no-bespoke-codegen` opt-out) and synthesizes style-cached `1024x1024` PBR diffuse + Sobel normal/roughness maps locally via ComfyUI or Gemini (`--no-textures` opt-out, falling back gracefully to procedural shaders).
5. **`compiler.py`:** Headless Blender compiler built directly on `scene_lib.py` (segmented walls/wings/parapets/vehicle-tube shells, `add_beamed_ceiling`/`add_coffered_ceiling`/`add_vehicle_tube_shell`/`add_exterior_ground_skirt`, `add_door` with symmetric double leaves, `wet_glass` windows + `add_window_backdrop`, area rugs + curtain rods over split drapes, PBR-textured or semantic-material `architecture_modules`, sandboxed bespoke hero execution, post-import `get_object_bottom_z()` / XY-pivot grounded `import_glb_asset`, `place_on_surface`, `register_dynamic_prop`, `06_Markers`, night-calibrated `setup_cinematic_lighting` + `setup_time_of_day_lighting()`, desk/prop orientation validators, focal & conversational axis sightline raycasts, and `CAM_master_wide`/`CAM_master_reverse`/`CAM_plan_topdown`).
6. **`reviewer.py`, `sim_metrics.py` & `main.py`:** Injects active `sim_memory.json` guardrails into Stage 1 blueprint synthesis (`--no-sim-memory` opt-out), partitions `hero_props` via `previs.partition_base_set_hero_props()` (`MAX_BASE_SET_PROPS=8` on multi-episode sets), renders fast **EEVEE-Next** previews by default (`--cycles` opt-in), runs deterministic PIL exposure audit + a single VLM staging review checkpoint (`--no-vision-review` opt-out), finalizes via `finalize.py` into Tier 1 `modern` standing sets, and records `validate_archetype_compliance.py` status.

## Key CLI Flags (`blender/sets/generator/main.py`)

- `--set-spec <path>` / `--prompt <text>` / `--from-blueprint <path>`
- `--provider {auto,gemini,ollama,ollama-cloud}` and `--planner-model`, `--vision-model`, `--fast-model`
- `--no-vision-review`: Skip the single VLM staging review checkpoint (pure 1-call deterministic build).
- `--no-textures`: Disable default AI PBR diffuse/normal/roughness synthesis (uses procedural EEVEE-Next shaders).
- `--no-bespoke-codegen`: Disable sandboxed Python `bmesh`/`scene_lib` hero-prop codegen for unmatched props.
- `--no-sim-memory`: Skip injecting active `sim_memory.json` guardrails into Stage 1 blueprint synthesis.
- `--cycles`: Use Cycles GPU instead of the default EEVEE-Next renderer.
- `--offline-metadata`: Use deterministic fallback metadata during finalization instead of calling an LLM.
- `--quiet`: Reduce verbose solver, compiler, and review debug logging (enabled by default).
- `--output-dir <dir>` / `--session-dir <dir>` / `--render-coverage-sheet` / `--clean-session`

## Archived v1

The legacy 7-phase imperative Python-patching Overlord generator (`main_v1.py`, `tools.py`, `system_prompt.py`, `verify_scene.py`, `agent_config.py`, and v1-coupled tests) is archived in `blender/sets/generator/archive_v1/`. `catalog_lint.py` remains in `blender/sets/generator/` for `blender/doctor.py` Check 10.
