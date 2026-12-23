---
trigger: glob
globs: "blender/sets/generator/**"
---

# Automated 3D Set Generation (`blender/sets/generator/` — Overlord v2)

- **Declarative Blueprint → Solver → Compiler Architecture:** Overlord v2 replaces free-form imperative LLM Python patching with `blueprint_schema.py` (`SetBlueprint` JSON) → `solver.py` (deterministic constraint solving & auto-repair) → `compiler.py` (deterministic Blender compilation over `scene_lib.py`) → `reviewer.py` (deterministic exposure audit + single VLM staging review checkpoint, opt-out via `--no-vision-review`) → `finalize.py`. Legacy v1 files live in `blender/sets/generator/archive_v1/`.
- **Reference-Grade Staging & EEVEE-Next Default:** Blender renders feed downstream generative image styling, so sets prioritize clean architectural silhouettes, accurate alcoves/openings/backdrops, ergonomic `06_Markers` zones, `08_Dynamic_Props` separation, and clear directional lighting rendered in **EEVEE-Next** by default (`--cycles` opt-in).
- **Catalog Metadata & Proxy Fallback:** `blender/assets/asset_catalog.json` (312 assets) stores `front_axis`, `directional`, `dimensions_m`, `bottom_z_offset`, and `top_surface_z` (refreshed via `normalize_catalog_metadata.py`). `catalog_index.py` builds `SetSpec` shortlists and falls back cleanly to beveled `primitive_proxy` geometry when no catalog GLB matches.
- **Dynamic Surface Grounding (`scene_lib.py`):** Calculate resting Z for tabletop/mantel props via `get_object_top_z(surface_obj)` and `place_on_surface(prop_obj, surface_obj, offset_xy, z_padding=0.002)`. `solver.py` clamps `on_surface` offsets inside parent top bounds before `compiler.py` runs.
- **Pre-Hung Doorways & Window Backdrops:** Doorways compile via `add_door(...)` at floor level (`Z = 0.0m`); exterior windows compile via segmented wall cutouts + mullions + `add_window_backdrop(...)` strictly outside exterior walls.
- **Wall Interval Exclusivity & Bounds Clamping:** `solver.py` packs wall-mounted items, openings, and wall-backed `architecture_modules` into disjoint 1D intervals (`>= 0.15m` gap) and clamps furniture, zones, and practical lights inside interior bounds before Blender starts. `validate_scene_integrity()` runs in `compiler.py` as a final verification gate.
- **Compass vs. Asset Orientation Contract:** Action zone `facing_deg` uses compass bearings (`0=North +Y, 90=East +X, 180=South -Y, 270=West -X`), while glTF assets face `-Y` (`rotation_z = (180 - compass_deg) % 360` via `compass_to_blender_yaw()`). Major furniture snaps to cardinal angles (`0/90/180/270°`), and seated zones bind `chair_object`, `surface_object`, and `seat_pan_z` via `bind_zone_furniture()`.
- **Camera-Ray Backface Passthrough & Plan Camera Hygiene:** `compiler.py` enables `enable_camera_backface_passthrough()` on `01_Shell` meshes, and `_finalize_single_pass_worker.py` strips internal `CAM_plan_topdown` / `PLAN` cameras before `camera_rigs.generate_action_zone_camera_kits()` and `extract_metadata.py`.
- **Keep `catalog_lint.py` in Place:** `blender/doctor.py` Check 10 imports `lint_script_file` from `blender/sets/generator/catalog_lint.py` to validate `blender/standing_sets/*.py`.
