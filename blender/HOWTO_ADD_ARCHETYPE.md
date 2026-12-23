# Developer Guide: Adding a New Blender Archetype

This guide codifies the process for adding high-fidelity 3D scene archetypes to the Blender blocking subsystem. Follow these steps to ensure cinematic consistency, deterministic behavior, and proper integration with the CineNode pipeline.

---

## 1. Directory Structure & Naming

- **Source Implementation**: `blender/archetypes/<archetype_id>.py`
- **Output Template**: `templates/<archetype_id>/` (generated automatically)
- **ID Convention**: `<setting>_<num_actors>p_<descriptor>` (e.g., `car_2p_one_outside_at_window`)

---

## 2. Implementation Checklist

Every archetype implementation must follow this standard lifecycle in its `build(props_lib)` function:

### A. Environment Setup
Always start by defining the room shell and applying a lighting preset. Use `rw, rd, rh` from `META`.
```python
build_room_shell(rw, rd, rh,
                 floor_color=(0.1, 0.1, 0.12, 1.0),
                 wall_color=(0.05, 0.05, 0.07, 1.0))
lighting = apply_lighting_preset(META["lighting_preset"])
```

### B. Asset Spawning (Snap-First)
Query asset snap points instead of hardcoding coordinates. Fixed props should be added to the `fixed` list.
```python
car = append_asset(props_lib, "car_proxy", "CAR_01", (0, 0, 0))
seat_world = snap_world(car, "seat_driver") or DRIVER_SEAT_FALLBACK
```

### C. Smart Actor Placement
Use `seat_actor` and `stand_actor` helpers. They return a rich data dict (`eye`, `shoulder`, `facing`) used for camera setup.
```python
# Actor A: Driver (Seated)
a_data = seat_actor(actor_a, seat_world, face_target=(0, 5, 0), posture="seated")

# Actor B: Visitor (Standing)
b_data = stand_actor(actor_b, (x, y, 0), face_target=actor_a)
```

### D. Cinematic Camera Kit
Use "Smart Pair" helpers from `_camera_kit.py`. These derive positions from the `a_data`/`b_data` dicts and auto-select lenses.
```python
# MCU, CU, and OTS pairs
add_mcu_pair_smart(a_data, b_data, cameras_out=cameras)
add_cu_pair_smart(a_data, b_data, cameras_out=cameras)
add_ots_pair_smart(a_data, b_data, cameras_out=cameras)

# Master and Two-Shot
add_master("CAM_master", location=(...), target=(...), cameras_out=cameras)
```

---

## 3. Mandatory "Hard Rules" (from `archetype_lessons.md`)

1.  **Anchor to the World**: Always query `snap_world(actor, "eye")` for camera targets. Never use hardcoded Z-heights for eyes.
2.  **Subject-Relative Cameras**: Position cameras relative to the subject (e.g., `actor_y + 1.2`), never the room center.
3.  **Lens Physics**: Sanity-check lenses against distance.
    -   Distance < 0.7m: Use **35mm** (never 85mm).
    -   Distance 0.7m–1.0m: Use **50mm**.
4.  **Ceiling Safety**: Ensure `head_top_world < ceiling_z - 0.10m`.
    -   Standing head top: ~1.91m
    -   Seated (on 0.45m chair) head top: ~1.41m
5.  **Yaw Convention**: `yaw=0` faces **+Y** (windshield/front), `yaw=180` faces **-Y**.

---

## 4. Registration

After creating your archetype script, register it in `blender/archetypes/__init__.py`:

1.  **Import**: `from . import my_new_archetype`
2.  **Register**: Add to the `BUILDERS` dictionary:
    ```python
    BUILDERS = {
        ...,
        my_new_archetype.META["archetype_id"]: my_new_archetype,
    }
    ```

---

## 5. Testing & Verification

1.  **Dry Run**: Ensure there are no Python syntax errors.
2.  **Generate**: Run the archetype generator to produce the `templates/` output.
    ```bash
    # Example (run from root)
    blender -b -P blender/archetype_generator.py -- --archetype-id my_new_archetype
    ```
3.  **Visual Check**: Open the resulting `.blend` file in `templates/<archetype_id>/` and verify:
    -   Characters are facing the right way.
    -   Heads are not clipping through ceilings/roofs.
    -   Cameras (MCU/CU/OTS) have the subject properly framed.

---

## 6. Common Pitfalls & Latest Insights (Tier 3 Additions)

1.  **Standing vs. Seated Camera Heights**: For standard 2-shots of standing actors, the camera Z and target Z should be around `1.5m` - `1.4m`. Do not use `1.2m` or lower unless the characters are seated, otherwise you will chop off their heads in the frame.
2.  **Confined Space Lighting**: The `apply_lighting_preset()` helper places lights at fixed X/Y coordinates assuming a standard room size. If your archetype is a very narrow space (e.g., a 3.5m wide alley), the default lights may spawn *outside* the walls. In this case, place lights manually using `make_area_light` and preserve the metadata with `lighting = lighting_preset_meta(META["lighting_preset"])`.
3.  **Custom Posture and `aim_drop`**: If you manually rotate a character's neck (e.g., to look down at a grave), their physical eye position becomes lower relative to the top of their head. The smart camera helpers (`add_mcu_pair_smart`, etc.) use an `aim_drop` parameter to aim below the eyes. For downward-looking actors, you must **reduce** the `aim_drop` (e.g., from `0.15` to `0.05` or `0.0`) to avoid framing too low and cutting off the top of the head.
4.  **Smart OTS and Sideways Talking**: The `add_ots_pair_smart` helper calculates positions based on the eyeline between actors. If characters are sitting side-by-side facing forward but turning their heads to talk (e.g., waiting room chairs), the smart helper will place cameras looking down the row of seats instead of across their fronts. In this case, fall back to manual `add_ots_pair` calls to position the cameras in front of the actors, looking back across their shoulders.
5.  **Open Exteriors**: For outdoor spaces (parks, parking lots) where walls constrain camera movement or break the illusion, do not use `build_room_shell`. Instead, use `make_plane` to create a very large ground plane (e.g., 30x30m) with an appropriate material (grass, asphalt) and leave the sky open.
6.  **Insert Shots and JSON Serialization**: Use `add_insert("CAM_insert_name", ...)` instead of manually creating and appending dictionary structures for insert shots. Putting native Blender objects into the `cameras` list will cause `TypeError: Object of type Object is not JSON serializable` during template generation.
7.  **Dynamic Facing Targets in Set-Aware Mode**: Avoid hardcoding face targets or camera coordinates using static offsets or variables derived from generic archetype boundaries (e.g. `lawyer_face_target = (WITNESS_STAND_X, WITNESS_STAND_Y - 0.50, 1.50)`). This leads to severe alignment errors when composited in skipped-environment standing sets where physical furniture is offset differently. Always pass the actual target actor object (e.g., `face_target=actor_witness`) or query the active standing set's snap points.
8.  **Clockwise Compass Yaw Convention**: The subsystem uses a clockwise compass convention (North = 0°, East = 90°, South = 180°, West = 270°) and translates this internally using `blender_yaw = -facing_deg`. When manually spawning background actors or customizing rotations using `lib.spawn(..., yaw_deg=...)`, strictly use this clockwise compass convention. For instance, to face West, pass `yaw_deg=90`. Passing raw trigonometric angles or standard CCW degrees (such as `270`) will cause the character to face backwards (East, towards the wall).
9.  **Dynamic Camera Realignment with Posture Overrides**: In skipped-environment set mode (`render_scene.py`), dynamic cameras (like desk cameras `CAM_defense_desk_mcu`, `CAM_prosecutor_desk_mcu` or `CAM_ots_witness_to_lawyer`) must resolve the active posture variant mannequin (e.g. `ARTHUR PENDLETON__standing` or `ELEANOR VANCE__standing`) by checking shot blocking overrides at render time. If a dynamic camera block retrieves the base seated rig (`slot_to_obj_name.get(slot)`), it will end up tracking the hidden seated model, resulting in an empty chair render.
10. **Culling Off-Axis Actors**: For clean singles or CUs, off-axis actors can cause clutter or clip the frame. Define a metadata-driven `hide` array of off-axis slots (e.g., `witness_hide = [f"{aid}:render+shadow" for aid in actor_data if aid != "ACTOR_WITNESS"]`) to automatically cull their visual meshes while preserving their acoustic/TTS presence.
11. **Centralized Active Slot Tracking in Multi-Actor Loops**: In templates containing multiple characters of the same role (e.g. `ACTOR_LAWYER` and `ACTOR_OPPOSING_COUNSEL` in a courtroom), avoid using sequential loops to resolve active characters based solely on posture. Always prioritize the pre-resolved `active_lawyer_slot` (or the equivalent active slot resolved at the beginning of the frame) to prevent sequential slot occlusion.
12. **Cinematic OTS Framing Constraints**: Constrain dynamic OTS camera lateral offsets between `0.22m` and `0.26m` (ideally `0.25m`), with a pullback distance of `0.80m` to `0.85m`. Pushing the lateral offset wider (e.g., `0.45m`) shifts the camera completely off the foreground character's shoulder line, losing the over-the-shoulder framing composition.
13. **Position-Based Staging in Two-Shot Desk Cameras**: When creating dynamic camera frames of physical furniture (such as counsel tables in a courtroom), avoid mapping hardcoded slot IDs to specific cameras. Instead, use proximity/position-based checks (e.g., `pos.x < -0.5` and `pos.y < 2.2` to identify characters at the defense table) to resolve which actors are physically sitting at the desk. This dynamically handles cases where slots/roles are swapped in the screenplay.
14. **Solid Viewport Shading Material Color gotcha**: Setting only node-based BSDF base colors leaves dynamic mannequin/background characters as plain gray in Solid Viewport shading (storyboard mode). Always assign `material.diffuse_color = color` (as a 4-float RGBA tuple) during programmatic material setup to ensure solid viewport renders show visual color variety.
15. **Armature-less Head and Face Mesh Reparenting**: humanoids and mannequins constructed in the asset library are composite mesh hierarchies rather than rigged armatures. To turn their heads organically, recursively locate the `head` mesh object, parent all facial features (`eye_l`, `eye_r`, `nose`, `mouth`) to it while preserving world space transformations (using `matrix_parent_inverse`), and then apply Z/Y/X rotations directly to the `head` object's local Euler angles.
16. **Mannequin Posture lean/tilt order**: organic body roll and pitch tilt adjustments to humanoids to break stiff lineups must be executed *after* calling the `seat_actor` or `stand_actor` helpers, as the helpers overwrite the root `rotation_euler` properties entirely.
17. **Left-Right Flanking Chair Index Inversion**: When placing flanking assets (like chairs or zones at desks) along the X-axis, the index values have opposite spatial meanings on the left side (negative X, e.g., defense desk) vs the right side (positive X, e.g., prosecution desk). For instance, if chairs are flanking at X = -1.50 (defense desk) with offsets of -0.45 and +0.45, the outer chair (chair_0 at -1.95) and the inner chair (chair_1 at -1.05) will have an opposite inner/outer relationship compared to the prosecution desk (where +1.05 is inner and +1.95 is outer). Always ensure coverage/staging scripts map seats/zones to actors correctly. Inverting these indices (e.g., placing a seated defendant on the inner chair at -1.05 while a lawyer stands at the inner aisle zone at -1.05) causes severe character clipping (characters overlapping or floating in the air). Always trace and align index bindings carefully across asymmetric sets.
18. **Standing Set Mockup Duplication**: When building an archetype that includes mockup props (such as tables, shelves, counters, or laptops) which are duplicates of what high-fidelity standing sets provide, always wrap their creation blocks in `if not is_environment_skipped():` checks. For example, in `across_a_counter_2p`, this prevents placeholder counters and laptop from spawning alongside the real convenience store counter.
19. **Automated Blocker Hiding**: Active cameras dynamically culling blocking set elements (like gondolas or cigarette cabinets) via raycasting relies on object names. Make sure assets in the library use descriptive terms (like `shelf`, `gondola`, `wall`, `cabinet`, `counter`, `partition`, `door`) so they can be parsed by `_auto_hide_blockers`. If a custom culling group is built, ensure its prefix is registered in the culling logic in `render_scene.py`.
20. **Torus-based radial handles**: Torus objects lie flat on the XY plane by default. For radial handles that stick out from the sides of cups, mugs, or jugs, use `rotation=(90, 0, 0)` to rotate the torus to the vertical XZ plane. To avoid a floating handle gap, set the center location to be slightly inside the cylinder radius (e.g., `R - 0.013` for cup of radius `R`) so the top/bottom curves of the handle torus overlap and merge into the cylinder wall.
21. **Foreground actor culling exemptions**: When a signature camera or close-up includes a `hide` manifest, the renderer culls those actor slots. However, if the actor is the speaker/subject of the shot, they are exempt from culling. When building templates or custom shot arrangements, ensure that any exempt foreground actor remains visible and does not block the lens.
22. **Aspect ratio mapping for mockup facades**: Mockup facades inside archetypes (used as fallbacks when environment culling is disabled) must have their texture mappings set up with aspect ratio scaling nodes. If they are rendered standalone, square textures will stretch. Scale them dynamically or layout UV maps to support both standalone and composited states.
23. **Unique material instance scope**: Dynamic color/texture adjustments made inside archetype script loops (e.g. assigning clothes or props colors to actors) must use unique material instances per actor name to prevent settings from leaking and overwriting other character meshes in the scene.

---


## 7. Making Your Archetype Set-Aware (Blocking Patterns)

To allow your archetype to work inside standing sets without prop clashes,
add a **Blocking Pattern** — a data dict describing how actors relate to
each other independently of environment geometry.

### A. Add `BLOCKING_PATTERN` to your module

```python
BLOCKING_PATTERN = {
    "pattern_id": "face_to_face_seated_2p",
    "num_actors": 2,
    "arrangement": "face_to_face",    # or "side_by_side", "triangular"
    "zone_requirements": [
        {"slot_id": "ACTOR_A", "posture": "seated",
         "zone_tags": ["two_shot_seated", "dining_conversation"],
         "face_target": "ACTOR_B"},
        {"slot_id": "ACTOR_B", "posture": "seated",
         "zone_tags": ["two_shot_seated", "dining_conversation"],
         "face_target": "ACTOR_A"},
    ],
    "hero_prop_surfaces": ["table_surface"],
}
```

- `zone_tags` should overlap with tags in `standing_set_builders.py` action zones.
- `arrangement` controls how the matcher pairs zones (opposing vs. adjacent facing).

### B. Use the `ACTOR_*` / `HERO_*` naming convention (mandatory)

The systemic deduplication layer in `archetype_helpers.py` uses `instance_name`
prefixes to distinguish what should always spawn from what should be skipped
when a standing set provides the environment:

| Prefix | Behavior when composited with standing set |
|--------|---------------------------------------------|
| `ACTOR_*` | **Always spawns** — characters must be present |
| `HERO_*` | **Always spawns** — hero props drive the narrative |
| Anything else | **Silently skipped** — the standing set provides furniture |

```python
# ✅ Correct — actors and hero props use the right prefixes
actor_a = append_asset(props_lib, "character_seated_at_table", "ACTOR_A", ...)
envelope = append_asset(props_lib, "letter_envelope", "HERO_PROP", ...)

# ✅ Correct — furniture uses non-ACTOR/HERO names (auto-skipped in set mode)
table = append_asset(props_lib, "square_table", "TABLE_01", ...)
chair = append_asset(props_lib, "dining_chair", "CHAIR_A", ...)

# ❌ Wrong — this chair would NOT be skipped during standing set compositing
chair = append_asset(props_lib, "dining_chair", "ACTOR_CHAIR", ...)
```

### C. Accept `zone_assignments` in `build()`

```python
def build(props_lib: str, zone_assignments: dict = None) -> dict:
    set_skip_environment(zone_assignments is not None)

    # Room shell becomes a no-op when skip is set
    build_room_shell(rw, rd, rh, ...)

    # Furniture spawns normally — append_asset auto-skips non-ACTOR/HERO
    # assets when _SKIP_ENVIRONMENT is True. Returns None for skipped assets.
    table = append_asset(props_lib, "square_table", "TABLE_01", ...)
    chair_a = append_asset(props_lib, "dining_chair", "CHAIR_A", ...)

    # Actors always spawn regardless of environment skip
    actor_a = append_asset(props_lib, "character_seated_at_table", "ACTOR_A", ...)

    # seat_actor auto-resolves to zone positions when chair is None
    # (because it was skipped) and _SKIP_ENVIRONMENT is True.
    a_data = seat_actor(actor_a, chair_a, face_target=actor_b)

    # Camera kit runs identically — it only needs a_data/b_data
    set_skip_environment(False)  # Clean up
```

> **Note:** The systemic layer handles deduplication and actor placement
> automatically for all archetypes. You do not need explicit
> `is_environment_skipped()` guards or `zone_assignments` routing in your
> `build()` function — the helpers do it for you. However, if you want
> explicit control (e.g., to spawn different props in set vs. standalone
> mode), you can use the pattern from `restaurant_2p_table.py`:
>
> ```python
> if not is_environment_skipped():
>     table = append_asset(props_lib, "square_table", "TABLE_01", ...)
>
> if zone_assignments:
>     a_data = seat_actor(actor_a, zone_assignments["ACTOR_A"], ...)
> else:
>     a_data = seat_actor(actor_a, chair_a, ...)
> ```

### D. Import the helpers

```python
from archetype_helpers import (
    ...,
    set_skip_environment, is_environment_skipped,
)
```

### E. How it works at render time

When `render_scene.py` detects a standing set **and** the archetype has a
`BLOCKING_PATTERN`, it takes the **set-aware path**:

1. Resets the Blender scene
2. Spawns the standing set geometry
3. Matches the pattern's `zone_requirements` tags against the set's action
   zones via tag intersection, creating a `zone_assignments` map
4. Calls `set_skip_environment(True, zone_assignments)` to activate the
   systemic deduplication layer globally
5. Calls `build(props_lib, zone_assignments=...)` — the archetype's
   `append_asset` calls auto-skip furniture, `seat_actor`/`stand_actor`
   auto-resolve actors to zone positions, and `build_room_shell` is a no-op
6. Camera framing works identically since it uses the actor-data dicts

If no `BLOCKING_PATTERN` exists, the legacy composite path is used (load
template .blend → remove room shell → spawn set → align to zone).

---

## 8. Multi-Prop Staging & Dynamic Surface Z-Snapping

Modern CineNode archetypes support dynamic set-aware Z-snapping and multiple numbered hero prop slots. When designing new or upgrading existing archetypes, apply the following patterns:

### A. Implementing Multiple Numbered Hero Slots
Instead of a single `"HERO_PROP"`, define multiple slots representing individual scene props (e.g., laptop, cup, notebook, clipboard) so screenplay-bound items can be laid out exactly:
1. Define offsets for each slot relative to the actors' positions or the furniture center.
2. Register the slots in the `hero_props` list during `build()`:
   ```python
   hero_props.append({
       "id": "HERO_PROP_1",
       "asset_id": default_asset,
       "default_asset": default_asset,
       "surface": "table_surface",
       "category": "small_held_object",
       "required": False,
       "default_location": [offset_x, offset_y]
   })
   ```
3. Add a matching dynamic insert camera for each slot using `add_insert_smart`:
   ```python
   add_insert_smart(a_data, b_data,
                    offset_x=prop_x, offset_y=prop_y_offset_from_mid_y, z=prop_z + 0.35,
                    target_x=prop_x, target_y=prop_y_offset_from_mid_y, target_z=prop_z,
                    name="CAM_insert_hero_1",
                    lens_mm=85.0,
                    cameras_out=cameras)
   ```

### B. Dynamic Z-Snapping (Set-Aware Surfaces)
To ensure actors' postures and hero props align perfectly with custom furniture from standing sets (which may differ in height from the archetype's fallback defaults), implement proximity-based surface height auto-detection:
1. Locate the nearest surface snap point in the active standing set:
   ```python
   prop_z = HERO_PROP_Z_FALLBACK  # e.g., 0.75m for tables
   if zone_assignments:
       import bpy as _bpy
       best_dist = float('inf')
       best_snap = None
       for obj in _bpy.data.objects:
           sn = obj.get("snap_name", "")
           # Look for snaps matching the category prefixes and ending with _C
           if (sn.startswith("table_") or sn.startswith("desk_")) and sn.endswith("_C"):
               wt = obj.matrix_world.translation
               dist = ((wt.x - mid_x)**2 + (wt.y - mid_y)**2) ** 0.5
               if dist < best_dist:
                   best_dist = dist
                   best_snap = obj
       
       if best_snap is not None:
           # Find top mesh sibling to get the true physical surface height
           snap_base = best_snap.name.rsplit("_C", 1)[0]
           snap_base = snap_base.replace("__snap_", "__")
           top_obj = _bpy.data.objects.get(snap_base + "_top")
           if top_obj is not None and top_obj.type == 'MESH':
               surface_z = top_obj.matrix_world.translation.z + top_obj.dimensions.z / 2
               prop_z = surface_z + 0.005
           else:
               prop_z = best_snap.matrix_world.translation.z + 0.01
   ```
2. Standard snap category prefixes to query:
   - Tables/Desks: `table_`, `desk_`
   - Counters: `counter_`, `bar_`, `island_`
   - Living room: `table_`, `coffee_table_`, `desk_`
   - Bedside/Clinical: `cabinet_`, `nightstand_`, `table_`, `desk_`, `tray_`
   - Bench/Seat: `bench_`, `seat_`, `table_`
   - Console/Dashboard: `console_`, `dashboard_`, `holder_`
   - Ground/Floor: `ground_`, `floor_`, `step_`

3. Use the computed `prop_z` to dynamically offset the Z coordinates of both hero props and seated actor hands/hips so they rest perfectly on the furniture surface.


