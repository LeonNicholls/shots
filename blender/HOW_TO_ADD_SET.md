# Standing Set Builder — How-To Guide

> Hard-won knowledge from building 32+ standing sets (Wave 1 → Wave 3).
> Reference this in any future session before designing or coding a new set.

Source: https://claude.ai/chat/fb8cd235-ca39-4511-a907-55c4a4824051

---

## 1. What a standing set is

The CineNode pipeline composes scenes from three layers:

1. **Archetypes** — characters, vehicles, animals (`character_standing`, `sedan`, `dog`)
2. **Standing sets** — the rooms / locations they inhabit (`tavern`, `airplane_cabin`)
3. **Dressing props** — furniture and small objects (`coffee_mug`, `bookshelf`, `gurney`)

A standing set provides:

- **Geometry**: walls, floors, ceilings, fixed furniture, lighting
- **Action zones**: empty objects with metadata tagging where characters can be placed and what poses fit (`seated_at_bar_zone`, `at_door_outside_zone`)
- **Snap points**: empties for camera framing references and prop attachment (`bar_top_C`, `door_face`, `lawn_center_C`)

Each set lives as a `build_<set_name>()` function in `standing_set_builders.py`. The scene builder snaps action zones to character pivots and prop anchors to snap points at runtime — so the set author is essentially writing a **blocking diagram** with metadata.

Nano Banana 2 (NB2) then paints the final cinematic style over the rendered geometry. **The set doesn't need to be photorealistic.** What it needs is correct _blocking_ (where things are relative to each other), correct _scale_ (so character archetypes sit right), and clear _material cues_ (so NB2 can identify "this is wood / grass / glass").

---

## 2. The 8-step build workflow

Every new set follows this sequence. Do not skip steps.

### Step 1 — Design before coding

Sketch a top-down layout on paper (or in your head) before touching the file. Decide:

- Overall dimensions (W × D × H in meters)
- Where the camera will most likely sit for canonical shots
- Coordinate orientation (which way is +Y? Where is "north"?)
- Major sections (e.g., for a restaurant: entry / dining / kitchen / bar)
- Doors and openings (where, how big, which way they face)
- 6–10 action zones — what beats does this set need to support?

### Step 2 — Read existing builders for patterns

Before writing, **read 2–3 similar builders** from `standing_set_builders.py`:

- For an interior room: read `house_living_room`, `tavern`, or `hotel_room`
- For an institutional set: read `police_bullpen`, `hospital_patient_room`
- For an exterior or unusual set: read `parking_garage`, `front_porch_driveway`
- For long/narrow shapes: read `airplane_cabin`, `subway_car`

Copy the structural patterns (docstring → dimensions → materials → geometry → action zones → snaps).

### Step 3 — Write the docstring first

The docstring should include:

- One-line summary with dimensions
- Coordinate system orientation
- Cinematic vocabulary (the `the_*_pose` archetype tags this set supports)
- List of action zones with brief descriptions

The docstring is your design contract. Writing it forces you to commit to a layout before coding.

### Step 4 — Code the geometry top-down

Order matters for readability:

1. `AssetCollection` opening + `ac.root = origin_empty()`
2. Dimensions block (`W`, `D`, `H`, key positions)
3. Material palette (`MAT_FLOOR`, `MAT_WALL`, etc.)
4. Floor + ceiling
5. Walls (with door / window openings as wall segments + lintels)
6. Doors (interior helper or custom)
7. Windows
8. Fixed furniture (tables, beds, benches, counters)
9. Lighting (emissive surfaces + point/area lights)
10. Action zones
11. Snap points

### Step 5 — Register the builder

**This is the most-forgotten step.** A `build_*()` function on its own does nothing — it must be registered in `STANDING_SET_BUILDERS` at the end of the file:

```python
STANDING_SET_BUILDERS = {
    ...
    "your_new_set":   build_your_new_set,
    ...
}
```

If you skip this, `props_library_builder.py` will silently omit your set from the output. The build will complete with no error.

### Step 6 — Pre-flight verification

Run the verification script (see § 9) before shipping. It checks:

- Syntax validity
- No undefined names in the function
- Geometry sanity (walls don't overlap, openings fit within facades, no z-clip)
- Element count is reasonable
- Action zone count matches design
- Registration is correct

### Step 7 — Ship

Copy `/home/claude/standing_set_builders.py` to `/mnt/user-data/outputs/` and call `present_files`.

### Step 8 — Provide a design summary

After shipping, write a short summary covering:

- Top-down layout diagram (ASCII art works well)
- Section breakdown
- Lighting choices
- Action zones table
- Cinematic implications (what shots this enables)

This helps the user verify intent matches design before Blender render.

---

## 3. Coordinate system

- **Origin at floor-center.** The floor is at `z = 0`.
- **+Z is up.** Always.
- **+Y is "forward" / "into" the set.** For an entrance set, +Y points away from the entry.
- **+X is "east" / "right".** Standing at origin looking +Y, +X is to your right.
- Most sets work in meters. Don't use cm or feet.

### Compass convention (for `facing_deg`)

`facing_deg` is in degrees, **clockwise from north**:

- `0°` = facing +Y (north)
- `90°` = facing +X (east)
- `180°` = facing -Y (south)
- `270°` = facing -X (west)

This applies to action zones (`facing_deg=...`), door helpers, and furniture placement.

**Common confusion**: standard Blender Euler is CCW; this system is CW. The conversion `blender_yaw = -facing_deg` is already baked into the helpers — you pass `facing_deg`, not raw radians.

### Wall labeling

Walls are labeled by the cardinal direction of their _outside face_:

- `WALL_N` at `y = +D/2` (north wall, faces north)
- `WALL_S` at `y = -D/2`
- `WALL_E` at `x = +W/2`
- `WALL_W` at `x = -W/2`

---

## 4. DSL primitive reference

All primitives are imported and available inside `with AssetCollection(...):` blocks.

### `box(name, size, location=(0,0,0), rotation=(0,0,0), material=None)`

- `size`: `(x_extent, y_extent, z_extent)` in meters
- `location`: `(x, y, z)` of the box **center**
- `rotation`: `(rx, ry, rz)` in **degrees**, Blender XYZ Euler

### `cylinder(name, radius, height, location, segments=24, rotation=(0,0,0), material=None)`

- Default axis: **+Z** (vertical)
- For a horizontal pipe along **+Y**: `rotation=(90, 0, 0)`
- For a horizontal pipe along **+X**: `rotation=(0, 90, 0)`
- Cylinders **have caps** (top/bottom faces). Don't worry about end faces.

### `cone(name, radius_bottom, radius_top, height, location, segments=24, material=None)`

- Used for lampshades, vases, etc. Note: no `rotation` parameter — always vertical.

### `sphere(name, radius, location, smooth=True, material=None)`

- Smooth-shaded by default. Use for knobs, bulbs, bushes, heads, balls.

### `plane(name, size_xy, location, rotation, material)`

- A thin box (0.005m thick). `size_xy` is `(width, depth)`.
- Use for floors, ceilings, screens, signage.
- z-offset by 0.001–0.010m to avoid z-fighting with other ground geometry.

### `point_light(name, energy, color, location, radius=0.10)`

- `energy` in watts. See § 7 for calibrated values.
- `color` is `(r, g, b)` floats. Warm: `(1.0, 0.85, 0.65)`; cool: `(0.95, 0.98, 1.0)`.

### `area_light(name, energy, color, location, size=(1.0, 1.0), ...)`

- `size` is the area light's emissive surface (typically 1–8m square).
- Use for sun simulation, large overhead practicals.

### `origin_empty(name="origin")`

- Invisible Empty for `ac.root`. Call once at the top of each builder.

---

## 5. Material palette (23 materials)

Reference these by **string name** in the `material=` parameter.

### Industrial / metal

- `RUSTED_METAL_WARM` — warehouse walls, weathered look
- `STEEL_GREY_DARK` — dark trim, accent, hardware, frames
- `STEEL_BLUE_DRUM` — drums, vehicle-blue surfaces
- `METAL_BRUSHED_STEEL` — stainless, subway car walls, kitchen surfaces
- `CONCRETE_FLOOR` — driveways, parking garages, basement floors
- `RUBBER_BLACK` — anti-slip floors, doormats, asphalt stand-in

### Wood

- `WOOD_PALE` — light pine, trim
- `WOOD_MEDIUM` — porch decking, mid-tone furniture
- `WOOD_DARK` — exterior doors, dark trim, formal furniture

### Wall paint

- `WALL_PAINT_OFF_WHITE` — most interior walls and ceilings; rgb ~(0.85, 0.83, 0.80)
- `WALL_PAINT_INSTITUTIONAL_GREEN` — sage/sickly green; institutional sets, grass stand-in

### Floor surfaces

- `LINOLEUM_PALE` — diner floors, institutional
- `CARPET_DARK` — residential carpet, lawn stand-in (when no green needed)
- `STONE_COUNTER_LIGHT` — sidewalks (lighter pour vs driveway), countertops

### Soft / fabric / glass / plastic

- `FABRIC_NEUTRAL` — seat cushions, upholstery
- `GLASS_CLEAR` — actual transparent glass (Transparent BSDF)
- `PLASTIC_BLACK` — dark plastic, "tunnel-view" opaque windows, device shells
- `PAPER_WHITE` — paper, documents, light fabric

### Emissive (self-illuminating, built-in energy)

- `EMISSIVE_FLUORESCENT` — energy 3.0; cool overhead tubes
- `EMISSIVE_SCREEN` — energy 4.0; TVs, monitors, device screens
- `EMISSIVE_WARM_PRACTICAL` — energy 10.0; table lamps, porch lights
- `EMISSIVE_DAYLIGHT_SKY` — energy 3.0; airplane windows, sky-lit panels
- `EMISSIVE_WARM_AMBIENT` — energy 2.0; reading lights, dim warm accents

### Material gotchas

- **No green / no grass material.** Use `WALL_PAINT_INSTITUTIONAL_GREEN` (yellow-green) or `CARPET_DARK` (dark) as stand-in. NB2 repaints in styling.
- **Emissive surfaces self-illuminate** but contribute soft light only. For real illumination on the scene, add a separate `point_light` or `area_light` near the emissive surface.
- **`GLASS_CLEAR` is actually see-through.** If you want a "dark window" effect (tunnel beyond), use `PLASTIC_BLACK` instead.

---

## 6. Wall conventions

### Wall body convention

**The wall body extends INTO the interior space, not outward.** Example for a south wall:

```python
WALL_S = -D / 2                    # the south "boundary" (interior edge)
wall_body_y = WALL_S + WALL_T / 2  # wall body sits NORTH of WALL_S
```

So the south wall's south face is at `y = WALL_S`, and its north face is at `y = WALL_S + WALL_T`. The usable interior is `y > WALL_S + WALL_T`.

Why this matters: when placing furniture against a wall, **the furniture must clear the wall body**, not just the boundary. A bench against the south wall starts at `y = WALL_S + WALL_T`, not `y = WALL_S`.

### `_wall_box(name, size, location, material, wall_id, wall_normal)`

Always use `_wall_box` (not raw `box`) for walls — it stamps `wall_id` and `wall_normal` custom properties used by the camera-culling system. Without these tags, walls won't hide when the camera shoots toward them from outside the room.

- `wall_id`: a string identifying the wall (e.g., `"south"`, `"facade"`, `"side_W"`). Multiple wall segments share an ID if they're "the same wall" (split by an opening).
- `wall_normal`: `(x, y, z)` unit vector pointing AWAY from the interior. For a south wall, `wall_normal=(0, -1, 0)`.

### Wall segments + lintels (the door-opening pattern)

A wall with a door opening is built as separate boxes:

```python
# Wall to west of door
_wall_box("wall_W_seg", (door_x_lo - WALL_W, WALL_T, H), ..., wall_id="south", wall_normal=(0,-1,0))
# Wall to east of door
_wall_box("wall_E_seg", (WALL_E - door_x_hi, WALL_T, H), ..., wall_id="south", wall_normal=(0,-1,0))
# Lintel above door
_wall_box("wall_lintel", (door_w, WALL_T, H - door_h), ..., wall_id="south", wall_normal=(0,-1,0))
```

All three boxes share `wall_id="south"`, so they cull together.

---

## 7. Doors

### Interior hinged doors — use `_interior_door_closed()`

Closed door panel + knob + 3-sided trim (top + L + R jambs). Don't try to recreate this from scratch.

```python
_interior_door_closed(
    "front_door",
    location=(door_x, wall_y, door_h / 2),     # center of door panel
    size_wh=(door_w, door_h),                  # (width, height)
    facing_deg=180,                            # which way the door "faces" (away from wall, into room)
    mat_door="WOOD_DARK",
    mat_trim="WOOD_PALE",
    mat_knob="STEEL_GREY_DARK",
    knob_side='L',                             # 'L' or 'R' — see gotcha below
)
```

### Door knob side gotcha

The `knob_side` parameter is in the door's **local frame**, not world frame. With `facing_deg=180` (door faces south), local +X maps to world -X. So:

- `knob_side='R'` puts the knob at **world -X** (west)
- `knob_side='L'` puts the knob at **world +X** (east)

For a south-facing front door where you want the knob on the visitor's right (world +X), use `knob_side='L'`. Always sanity-check by computing the knob world position before shipping.

### Sliding doors (subway, elevator, etc.)

The helper doesn't support sliding doors with windows. Build them manually:

```python
# Steel door panel
box(f"door_panel", (door_t, door_w, door_h), (door_x, door_y, door_h/2), material="METAL_BRUSHED_STEEL")
# Dark window (proud on inside face)
box(f"door_window", (0.012, win_w, win_h), (door_x + inside_dir*0.025, door_y, win_z_c), material="PLASTIC_BLACK")
# Vertical center seam where two panels meet
box(f"door_seam", (0.014, 0.025, door_h), (door_x + inside_dir*0.026, door_y, door_h/2), material="STEEL_GREY_DARK")
```

---

## 8. Windows

### Simple opaque window panel

For windows showing "dark interior" or "tunnel" (most exterior-of-house, all subway):

```python
box(f"window_pane", (win_w, 0.015, win_h), (win_x, wall_y - 0.04, win_z_c), material="PLASTIC_BLACK")
```

### Glazed window with frame and backplane

For a richer window with visible glass:

```python
# Glass pane (proud of exterior face)
box("window_pane",       (win_w, 0.015, win_h),       (win_x, wall_y - 0.04, win_z_c), material="GLASS_CLEAR")
# Dark backplane behind glass (suggests dim interior)
box("window_backplane",  (win_w - 0.04, 0.015, win_h - 0.04), (win_x, wall_y + WALL_T - 0.01, win_z_c), material="PLASTIC_BLACK")
# 4 frame strips (top, bottom, left, right)
for ... : box(...)
```

### Emissive windows (daylight from outside, airplane cabin)

The `EMISSIVE_DAYLIGHT_SKY` material self-illuminates and casts soft sky-blue light into the cabin. Use for any "outside is daylight" window where the exterior view isn't shown.

---

## 9. Lighting

### Calibrated energy values

These have been tuned for institutional sets with white walls. Adjust ±50% for darker / lighter sets.

| Light type                    | Energy  | Color             | Used for                        |
| ----------------------------- | ------- | ----------------- | ------------------------------- |
| Fluorescent (institutional)   | 150     | (0.95, 0.98, 1.0) | Office, hospital, subway        |
| Fluorescent (bright clinical) | 200–300 | (0.92, 0.97, 1.0) | OR, lab, cold institutional     |
| Pendant (residential)         | 60–100  | (1.0, 0.93, 0.80) | Dining room, kitchen island     |
| Warm practical (table lamp)   | 20–50   | (1.0, 0.85, 0.65) | Bedside lamps, porch lights     |
| Wall sconce (warm)            | 15–25   | (1.0, 0.85, 0.65) | Hallway sconces, porch fixtures |
| Sun area light (warm hour)    | 150–250 | (1.0, 0.95, 0.85) | Exterior afternoon              |
| Sun area light (overhead day) | 300–500 | (1.0, 0.98, 0.92) | Exterior noon                   |
| Moon area light (night)       | 5–15    | (0.85, 0.88, 1.0) | Exterior night ambient          |

### Emissive surface + point light pattern

Real subway / office strip lights have **both** an emissive panel (so the surface visibly glows) **and** a point/area light (so the room is actually illuminated):

```python
# Visible emissive strip
box("ceil_fluor_strip", (0.30, fluor_len, 0.025), (x, 0, ceiling_z - 0.014), material="EMISSIVE_FLUORESCENT")
# Distributed point lights for actual illumination
for y in [-3.0, -1.0, +1.0, +3.0]:
    point_light(f"fluor_light_y{int(y*10)}", energy=150, color=(0.95, 0.98, 1.0), location=(x, y, ceiling_z - 0.20))
```

Emissive-only is fine for _small_ lights (under-cabinet, reading lights) but insufficient for full-room lighting.

### `_ceiling_fluorescent` helper

Standard 2x4 troffer pattern (panel + point light):

```python
_ceiling_fluorescent("light_1", location_xy=(0, 0), ceiling_z=H,
                     size_xy=(1.20, 0.30), light_energy=150,
                     light_color=(0.95, 0.98, 1.0))
```

### Day-vs-night flexibility

For exterior sets, model **both**: a strong sun area light (200W warm) AND practicals (porch lights at 20W). At render time the user can dial the sun energy to 0 for a night scene; the practicals carry the lighting. This is why front porches have warm sconces.

---

## 10. Action zones

Action zones are the **handshake between standing sets and character archetypes**. Each zone is an Empty with custom properties describing what kind of character can stand there and what they're doing.

During generation, the Orchestrator uses the `BlockingPatternMatcher` to semantically map the individual actor slots in an archetype's `BLOCKING_PATTERN` to these action zones, matching the `archetype_tags` on the zone with the `zone_tags` requested by the actor slot.

### `action_zone(ac, name, location, facing_deg, archetype_tags, valid_yaw_arc, footprint_radius)`

```python
action_zone(ac, "seated_at_bar_zone",
            (bar_x, stool_y, 0.85),                # foot position; characters anchor to this
            facing_deg=0,                          # which way the character faces (compass)
            archetype_tags=[
                "single_close", "seated_at_bar",
                "the_bourbon_alone_pose",
                "the_drowning_sorrows_pose",
                "the_bartender_confidant_lean",
            ],
            valid_yaw_arc=[0, 360],                # range of acceptable yaw rotations
            footprint_radius=0.25)                 # body radius for collision/spacing
```

### Position convention

Zones are anchored at the character's **foot/hip position on the floor** unless the character is seated, in which case `z = seat_top`. For:

- Standing characters: `z = 0`
- Seated on bench: `z = bench_top_z` (typically 0.45)
- Seated on barstool: `z = stool_top_z` (typically 0.80)
- Standing on porch: `z = porch_deck_top` (typically 0.18)

### `archetype_tags` — the cinematic vocabulary

These tags drive scene matching. Three categories:

1. **Pose category** — `single_close`, `single_open`, `seated_on_bench`, `standing_with_pole`
2. **Specific pose** — `the_subway_nap`, `the_pole_grab`, `the_unexpected_visit_pose`
3. **Context flags** — `at_subway_door`, `on_porch`, `in_driveway`

Tag style: lowercase, snake*case, prefix specific poses with `the*`(e.g.,`the_phone_scroll_pose`). Look at neighboring sets for naming consistency.

### How many action zones?

**6–10 zones per set is the sweet spot.** Too few = no variety; too many = unfocused, hard to maintain.

Priority guide:

- 2–4 anchor zones for the set's defining action (seated at table, at door, behind counter)
- 1–2 "passing through" zones for transitional poses (in_aisle, on_walkway)
- 1–2 "alternative spot" zones (window seat, corner table)

### `valid_yaw_arc`

Almost always `[0, 360]` (character can face any direction). Restrict only when geometry forces a specific orientation (e.g., a character seated in a phone booth can only face the phone).

### `footprint_radius`

- Adult standing/walking: 0.30m
- Seated on bench/chair: 0.25m
- Tight space (phone booth, between bins): 0.20m

---

## 11. Snap points

Snap points are simple Empties with no metadata (just `ac.snap(name, location)`). They serve two purposes:

1. **Prop attachment** — the scene builder places a `coffee_mug` at `table_top_C`
2. **Camera reference** — `door_face`, `through_S_sightline_C` give the cinematographer named positions to point the camera at

### Common snap naming patterns

| Suffix            | Meaning                          | Example                  |
| ----------------- | -------------------------------- | ------------------------ |
| `_C`              | center of a surface or zone      | `table_top_C`            |
| `_face`           | face of an object (door, mirror) | `door_face`              |
| `_top`            | top surface of furniture         | `desk_top`               |
| `_zone`           | (use `action_zone` instead)      | —                        |
| `_seat`           | seat surface of a chair          | `judge_chair_seat`       |
| `_anchor`         | reserved for prop spawning       | `barrel_anchor_1`        |
| `_pillow`/`_foot` | bed orientation references       | `bed_pillow`, `bed_foot` |
| `_sightline_C`    | camera framing reference         | `through_N_sightline_C`  |

### Surface Auto-Detection (Z-Snapping) Naming Rules

To support the systemic **Dynamic Z-Snapping** of set-aware archetypes, any furniture pieces with surfaces that can host hero props (such as tables, desks, counters, coffee tables, consoles, beds/nightstands, benches, etc.) **MUST strictly conform** to the following snap point name formatting rules. Set-aware archetypes query these snaps at runtime to auto-detect their exact coordinates and Z heights:

1. **Prefix**: The snap name must begin with one of the standard category prefixes:
   - Tables: `table_`
   - Desks: `desk_`
   - Counters/Islands: `counter_`, `bar_`, `island_`
   - Bedside/Nightstands/Cabinets: `cabinet_`, `nightstand_`, `tray_`
   - Living Room/Lounge: `coffee_table_`, `table_`, `desk_`
   - Seating: `bench_`, `seat_`
   - Vehicle dashboards/consoles: `console_`, `dashboard_`, `holder_`
   - Entrances/Ground surfaces: `ground_`, `floor_`, `step_`

2. **Suffix**: The snap name must end with `_C`.

3. **Mesh Naming Convention**: Along with the snap point (e.g., `table_top_C`), the surface mesh object itself must end with `_top` (e.g., `table_top`) and reside in the same asset collection. The Z-snapping algorithm queries this sibling mesh's top face boundary to get the true physical height in meters.

*Example:*
```python
# In build_my_new_set():
# 1. Mesh object ends with '_top'
box("my_table_top", (1.2, 0.8, 0.04), (x, y, 0.75 - 0.02), material="WOOD_DARK")

# 2. Snap point starts with 'table_' and ends with '_C'
ac.snap("table_top_C", (x, y, 0.75))
```

### How many snap points?

10–30 for most sets. Don't be stingy — they're cheap. But every snap should have a clear use case. If you can't think of why a camera or prop would attach there, don't add it.

---

## 12. The build process — concrete template

Here's the bones of every builder. Fill in the geometry between markers.

```python
def build_my_new_set():
    """My New Set — W × D × Hm. One-line description.

    Longer description of layout, orientation, and intended use.

    Coordinate system: …
    Lighting: …

    CINEMATIC VOCABULARY:
      * the_pose_1
      * the_pose_2
      * …

    Action zones (N total):
      zone_1, zone_2, …
    """
    with AssetCollection("my_new_set") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 6.0
        D = 8.0
        H = 2.7
        WALL_T = 0.10
        WALL_W, WALL_E = -W/2, +W/2
        WALL_S, WALL_N = -D/2, +D/2

        # === MATERIALS ===
        MAT_FLOOR   = "WOOD_MEDIUM"
        MAT_WALL    = "WALL_PAINT_OFF_WHITE"
        # …

        # === FLOOR ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)

        # === CEILING ===
        plane("ceiling", (W, D), (0, 0, H), material="WALL_PAINT_OFF_WHITE")

        # === WALLS ===
        for side, ... in [...]:
            _wall_box(...)

        # === DOORS ===
        _interior_door_closed(...)

        # === FURNITURE ===
        # …

        # === LIGHTING ===
        _ceiling_fluorescent(...)
        # or
        for light_y in [...]:
            point_light(...)

        # === ACTION ZONES (N total) ===
        action_zone(ac, "zone_1_zone", (x, y, z),
                    facing_deg=…,
                    archetype_tags=[…],
                    valid_yaw_arc=[0, 360],
                    footprint_radius=0.30)
        # … repeat for each zone

        # === SNAP POINTS ===
        ac.snap("door_face", (…))
        # … repeat for each snap
```

After defining the function:

```python
# At the END of standing_set_builders.py
STANDING_SET_BUILDERS = {
    …
    "my_new_set":  build_my_new_set,   # ← MUST register here
    …
}
```

---

## 13. Pre-flight verification script

Run this before every ship. Saves embarrassment.

```python
import ast, re
src = open('standing_set_builders.py').read()
ast.parse(src)
print("Syntax OK")

tree = ast.parse(src)
target = next(n for n in ast.walk(tree)
              if isinstance(n, ast.FunctionDef) and n.name == 'build_my_new_set')

# Collect locally-defined names
defined = set()
for n in ast.walk(target):
    if isinstance(n, ast.Assign):
        for t in n.targets:
            if isinstance(t, ast.Name): defined.add(t.id)
            elif isinstance(t, ast.Tuple):
                for el in t.elts:
                    if isinstance(el, ast.Name): defined.add(el.id)
    elif isinstance(n, ast.For):
        if isinstance(n.target, ast.Name): defined.add(n.target.id)
        elif isinstance(n.target, ast.Tuple):
            for el in n.target.elts:
                if isinstance(el, ast.Name): defined.add(el.id)
                elif isinstance(el, ast.Tuple):
                    for el2 in el.elts:
                        if isinstance(el2, ast.Name): defined.add(el2.id)
used = set()
for n in ast.walk(target):
    if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load): used.add(n.id)

known_globals = set()
for n in ast.walk(tree):
    if isinstance(n, ast.FunctionDef): known_globals.add(n.name)
    elif isinstance(n, ast.Assign):
        for t in n.targets:
            if isinstance(t, ast.Name): known_globals.add(t.id)
builtins = {'box','cylinder','cone','sphere','plane','origin_empty','point_light',
            'area_light','enumerate','range','len','abs','min','max','int','float',
            'str','list','tuple','dict','set','print','AssetCollection',
            'action_zone','sorted','zip','_wall_box','_interior_door_closed',
            '_ceiling_fluorescent'}
known_globals |= builtins
undefined = used - defined - known_globals
suspect = [n for n in undefined if (n.isupper() and n != n.lower()) or n.startswith('_')]
print(f"Undefined names: {suspect if suspect else 'none'}")

# Verify registration
assert re.search(r'"my_new_set":\s*build_my_new_set', src), "NOT REGISTERED"
print("Registered in STANDING_SET_BUILDERS")

# Verify action zone count matches design
src_func = src[src.find('def build_my_new_set'):src.find('def build_', src.find('def build_my_new_set') + 1)]
n_az = len(re.findall(r'action_zone\(ac,', src_func))
print(f"action_zone count: {n_az}")
```

---

## 14. Gotchas & lessons learned

### Gotchas (things that have bitten me)

1. **Forgetting to register in `STANDING_SET_BUILDERS`.** The function exists, syntax is clean, but the set doesn't appear in the built library. The build completes with no error. **Always grep the registry after defining a new builder.**

2. **Wall body direction.** Wall body extends _inward_ (into the interior). If you place furniture at `y = WALL_S` thinking that's "against the wall", it's actually 5cm inside the wall body. Always use `WALL_S + WALL_T` as the interior-clear starting position.

3. **Door knob side.** With `facing_deg=180`, `knob_side='R'` puts the knob at world -X, not +X. The 'R' is in the door's local frame. Sanity-check by computing the world position. (Or just try both and visually verify.)

4. **Cylinder rotation for horizontal pipes.** Default cylinder is along +Z. For a horizontal handrail along Y, you need `rotation=(90, 0, 0)`. For along X, use `(0, 90, 0)`. It's easy to forget — the cylinder will look correct at first glance because the rotation is symmetric, but the height extends in the wrong direction.

5. **`plane` is actually a thin box.** It has 5mm thickness in z. If you stack two planes at the same z, they z-fight. Offset adjacent planes by at least 0.005m in z.

6. **Emissive ≠ light source.** `EMISSIVE_FLUORESCENT` materials cast some indirect light but won't illuminate a whole room. Add explicit `point_light` or `area_light` for actual scene illumination.

7. **No grass material exists.** Use `WALL_PAINT_INSTITUTIONAL_GREEN` (yellow-sage green) or `CARPET_DARK` as stand-ins. NB2 repaints in styling. Don't waste time looking for `GRASS_GREEN`.

8. **`GLASS_CLEAR` is actually transparent.** If you want a "dark tunnel window" effect, use `PLASTIC_BLACK`. If you use `GLASS_CLEAR` without a backdrop behind it, the camera sees through to the void.

9. **Z-fighting on stacked geometry.** Multiple objects at the same z (overlapping planes, walls touching floor) flicker in the render. Always offset by 0.001–0.005m.

10. **Wall opening segments share `wall_id`.** When splitting a wall around a door, all wall segments (left, right, lintel) use the _same_ `wall_id` string. They cull together. Don't give them distinct IDs.

11. **`_interior_door_closed` extends 2cm into the room.** The door body sits 2cm in front of the wall's interior face — not flush. Adjacent geometry (door trim, side furniture) needs to clear this 2cm offset.

12. **Action zone z-position differs by pose.** Standing zones are at `z=0`. Seated zones are at `z=seat_top_z`. On-porch zones are at `z=porch_top_z`. Putting a "seated" zone at `z=0` makes the character hover or sink into the bench.

13. **Snap points need NO metadata.** Don't put `archetype_tags` on a regular `ac.snap()` — only `action_zone()` takes them. If you want a tagged zone, use `action_zone`.

14. **Compass vs. Blender rotation.** `facing_deg=90` does NOT mean Blender's z-rotation = 90°. The helpers convert `facing_deg` → `blender_yaw = -facing_deg` internally. Pass `facing_deg` and let the helper handle it.

15. **Spawning background extras requires a view_layer update before calling `place_seated_on_furniture()`.** Calling `snap_world(actor, "hips")` immediately after `lib.spawn()` without updating the view layer reads uninitialized skeletal bones, returning a hip height of `0.0`. This causes the seated character to float with their origin/feet at the seat height. Always call `bpy.context.view_layer.update()` right after spawning a character before snapping them.

16. **Mesh vs. Assembly Object Names.** Procedural furniture helpers (like `_dining_chair()`) build separate mesh components rather than a parent assembly object. When looking up chair/pew positions in a standing set, query the specific seat mesh `f"{name_prefix}_seat"` (e.g. `courtroom_main__jury_chair_front_0_seat`) rather than querying a non-existent parent assembly container.

17. **Background character spawn yaw rotation.** When manually spawning background actors using `lib.spawn(..., yaw_deg=...)`, strictly follow the clockwise compass design convention (`0` = +Y/North, `90` = -X/West, `180` = -Y/South, `270` = +X/East). For example, to make a background juror face West (into the courtroom well), pass `yaw_deg=90`. Passing raw trigonometric angles or standard CCW degrees (like `270`) will cause them to sit facing backwards (towards the east wall).

18. **Archetype Offset Centers during Set Alignment.** If an archetype layout center does not align with its origin (e.g. the courtroom archetype's witness stand focal point is at local coordinate `(-2.5, 2.2)`), the alignment calculation in `_align_to_action_zone` must deduct this local offset from `zone_pos` to prevent a double-shift camera or rig displacement when compositing with a skipped-environment standing set.

19. **Rigid Slot ID-to-Furniture Staging.** Attaching camera directions or centering logic directly to strict Slot IDs (e.g. assuming `ACTOR_LAWYER` is always on the defense side) leads to misaligned angles when roles or character bindings are swapped in the screenplay. Always use proximity/position-based checks (e.g. verifying if the actor's coordinates physically reside west of the aisle to identify the defense desk) to resolve who is physically present.

20. **Solid Viewport Shading Material Color Gotcha.** When creating dynamic materials programmatically (such as skin and clothing color palettes for extras), always assign the color to `material.diffuse_color = color` (as a 4-float RGBA tuple) in addition to setting the node-based BSDF Base Color input. Without setting `diffuse_color`, the meshes will render in raw Solid Viewport shading (storyboard mode) as identical plain gray.

21. **Armature-less Mesh Reparenting for Head Turns.** Humanoid placeholder mannequin assets (`character_seated`, `character_standing`) are composed of separate objects parented to a root Empty, rather than being posed via a skeletal armature. To make their head turns and looking direction natural, facial features (`eye_l`, `eye_r`, `nose`, `mouth`) must be reparented to the `head` mesh object recursively while preserving their world coordinates (via `matrix_parent_inverse`), and then apply a local Z-rotation (`rotation_euler[2]`) to the `head` mesh object.

22. **Posture Lean / Tilt Execution Order.** To break the robotic, identical upright mannequin silhouette, apply a tiny, index-seeded random body pitch (tilt forward/backward) and body roll (tilt side-to-side) to the root empty of the character. This **MUST** be done *after* calling the `seat_actor`/`stand_actor` placement helpers, as those helpers completely overwrite `rotation_euler`.

23. **Left-Right Flanking Chair Index Inversion.** When placing flanking assets (like chairs or zones at desks) along the X-axis, the index values have opposite spatial meanings on the left side (negative X, e.g., defense desk) vs the right side (positive X, e.g., prosecution desk). For instance, if chairs are flanking at X = -1.50 (defense desk) with offsets of -0.45 and +0.45, the outer chair (chair_0 at -1.95) and the inner chair (chair_1 at -1.05) will have an opposite inner/outer relationship compared to the prosecution desk (where +1.05 is inner and +1.95 is outer). Always ensure coverage/staging scripts map seats/zones to actors correctly. Inverting these indices (e.g., placing a seated defendant on the inner chair at -1.05 while a lawyer stands at the inner aisle zone at -1.05) causes severe character clipping (characters overlapping or floating in the air). Always trace and align index bindings carefully across asymmetric sets.

24. **Blocker naming and prefix groups.** Automated raycasting culling (`_auto_hide_blockers`) identifies camera blocking geometry by keywords in object names (`gondola`, `shelf`, `wall`, `cabinet`, `counter`, `partition`, `door`). Ensure that objects on standing sets use these keywords. Furthermore, if you build a compound structure (like a gondola body and its shelves), all components should share a prefix matching the registry in `_auto_hide_blockers` (e.g. `gondola_1_body`, `gondola_1_shelf_*`) so they are hidden together, preventing floating geometry.

25. **Torus-based radial handles.** When modeling cups or mugs with handles using the `torus` constructor, the torus lies in the XY plane by default. Set `rotation=(90, 0, 0)` to rotate it to the XZ plane (so it is radial to the cup). Position its center slightly inside the cup radius (e.g., `location.x = R - 0.013` for a cup of radius `R`) so the top/bottom curves sink into the cup wall mesh, preventing a floating handle gap.

26. **Dynamic aspect ratio scale factor.** Generated 1:1 image facades applied directly to rectangular meshes (shelves, fridge front, cigarette cabinet) look stretched or squashed. Compute the aspect ratio based on the local bounding box: `Scale[0] = w_mesh / (ref_aspect * h_mesh)` and center the texture: `Location[0] = 0.5 * (1.0 - Scale[0])` to preserve product scale proportions.

27. **Unique material instance mapping.** Shared facade textures (like `shelf_snacks.jpg` for standard shelves and narrow endcaps) must be instantiated uniquely using `mat_name = f"DRESS_MAT_{base_name}_{obj.name}"`. Otherwise, scaling parameters of the last object mapped will overwrite and stretch/squash the textures on all other objects.

28. **Hollow modeling for fridges and cases.** Model fridges and display cases with hollow panel structures (sides, back, top, bottom) instead of solid box proxies. This allows internal shelf stock dressing to be visible through transparent glass door materials.

29. **Doorway clearance staging constraint.** Display spinner racks, card racks, and stackable shopping baskets placed near entrance doors must maintain at least 0.5m clearance from the door sweep range to prevent clipping characters walking through.

30. **Camera culling/hide manifest exemption.** Ensure foreground actors are not hidden by camera culling manifests if they are the current speaker or key subject of the shot, and position cameras to verify they do not block other key scene actors.

31. **Dynamic texturing loop coverage for built-in standing set geometry.** Built-in geometry created directly in `standing_set_builders.py` (like custom facades, beverage dispensers, display screens, etc.) will not receive dynamic textures if the populator only scans dynamically spawned dressing catalog instances. The populator's texture assignment loop must scan the standing set's root collection tree (`[set_root] + spawned_instances` recursing through `children_recursive`) to find and apply dynamic image textures on custom geometric elements.

32. **Mitigating facade occlusion and Z-fighting inside containers.** When modeling textured facades representing the interior stocks of container fixtures (like frozen foods inside a chest freezer or goods inside a display case) covered by transparent glass, avoid placing the facade mesh flush against the container's solid boundary. Offset the facade slightly proud (e.g. `+0.006m` Z-height offset) above the container volume's top surface and underneath the glass geometry to prevent severe visual occlusion and Z-fighting.

### Lessons learned


15. **Calibrated lighting energy 150 for institutional fluorescents.** It took several iterations on the early sets (office, hospital) to settle on 150W with `(0.95, 0.98, 1.0)` color. Use this as the default for any institutional white-wall set; deviate only with reason.

16. **Strong value contrast = cinematic.** Sets with all-bright-white walls render flat. Add a dark anchor element (dark wood paneling, black bench, dark counter) for shadow contrast. The tavern's dark wood, subway's black benches, restaurant booth's dark wood paneling all do this work.

17. **Three-quarter geometry beats full geometry.** For sets the camera shoots from one side (front porch, restaurant booth), build only what's visible from that side plus a small backstop. Full enclosure wastes triangle budget and creates lighting issues from the unseen side.

18. **Avoid the "single-volume bin" trap.** When a set has 5 of something visually (5 rows of seats, 5 bays of lockers, 5 holding cells), don't model the _bin/container_ as a single continuous volume. Add visible per-unit separators (seams, dividers, gaps). Without them, the eye reads them as one big thing.
    _Specific example: airplane bins originally rendered as one long bin per side; v3 added per-row seam separators on the bottom and front faces._

19. **The user catches subtle issues.** Past iterations have caught: seats facing the wrong direction, washed-out lighting, physically impossible layouts, missing per-row separators, doors that open into walls, missing PSU details. Render and review before shipping; iteration is normal.

20. **Cinematic vocabulary is the product.** The geometry is just scaffolding. The _real_ deliverable for each set is the list of `archetype_tags` on each action zone — those are what scene matching uses to compose scripted moments. Spend disproportionate time on the tag list relative to the geometry.

21. **"Look at existing builders" beats "design from first principles".** Whatever you're building, three sets in the existing library already solve 80% of it. Read those before writing.

22. **Ship + render quickly, iterate on feedback.** First version doesn't need to be perfect. Get the geometry into Blender, render a wide and a tight, and respond to what the user notices. Trying to anticipate every issue in the design phase wastes time.

23. **Day-night flexibility is free.** Model the sun area light AND practical fixtures (porch lights, lamps, sconces). At render time, dial the sun to 0 for night, the practicals carry it. Don't pick one mode at design time.

24. **Action zones should not block traffic.** A vertical pole at `(0, -1.5, ...)` directly in front of a doorway blocks the entry. Offset poles by 0.5–1m from doorways, even if it looks asymmetric. Real subway cars do this.

25. **Wall id tags enable camera-controlled visibility.** For an interior set, every wall must be properly `wall_id`-tagged so the camera-control system can hide the wall behind the camera. Untagged walls won't hide and will block the shot.

26. **Snap points are cheap; add them liberally.** A camera operator will thank you for `through_N_sightline_C`, `house_corner_SW`, `approach_sightline_far`. These reduce manual camera placement.

27. **Build the docstring with the user in mind.** They scan it for the cinematic vocabulary and zone names. Make those scannable: bulleted, named consistently, and grouped by purpose.

28. **Dynamic material scaling is required for proportional scale.** Facades of different widths (e.g. standard gondolas vs narrow endcaps) look mismatched if they use the same stretched texture. Proportional scaling using mapping nodes keeps the virtual stock at uniform, realistic sizes.

29. **Higher shelf counts for realistic facade scaling.** When a texture facade looks too stretched vertically or displays overly large items (like bread/fridges), increasing the shelf count (e.g. to 4 or 6 shelves) and matching the mesh aspect ratio makes the virtual scene look more detailed and realistic.

30. **Recurse set_root for built-in standing set textures.** When adding dynamic image textures to components constructed inside `standing_set_builders.py` (rather than standard library props), ensure the texturing routine scans the entire `set_root` tree recursive. This allows built-in elements (e.g., cappuccino display panel, custom freezer stock facade) to be textured automatically like standard library props.

31. **Mitigating Z-occlusion for container facade texturing.** Inside container-style elements (like freezers or display cases) with clear glass tops, avoid placing the texture facade flush on the solid body boundary. Give it a tiny Z-offset (e.g. `+0.006m`) above the container top boundary and beneath the glass pane to prevent occlusion and Z-fighting.

---

## 15. Common iteration patterns

After shipping, the user usually returns with one of these requests:

| Request type                          | Common fix                                                             |
| ------------------------------------- | ---------------------------------------------------------------------- |
| "Looks washed out / flat"             | Lower fluorescent energy by 30%; add dark accent material              |
| "Looks too dark"                      | Raise fluorescent energy by 50%; add a second light source             |
| "X looks like one big Y, not many Ys" | Add visible per-unit separators (seams, dividers, frames)              |
| "Add detail to X"                     | Add small per-element fixtures (vents, lights, knobs, switches)        |
| "Things don't match orientation"      | Recheck `facing_deg`; verify seats face inward, characters face action |
| "Where is set Z in the build?"        | You forgot to register in `STANDING_SET_BUILDERS`. Add and re-run.     |
| "The door doesn't make sense"         | Recheck `facing_deg` of door and the side the knob is on               |
| "Add a [new feature] action zone"     | New `action_zone(...)` call; revise zone count + archetype tag list    |

---

## 16. File locations

- **Builders**: `standing_set_builders.py` (one big file, all builders + helpers + registry)
- **DSL primitives**: `asset_dsl.py` (imported into builders)
- **Materials**: `asset_materials.py` (the 23-material palette)
- **Build entry**: `props_library_builder.py` (calls everything in the registry)
- **Output**: `props_library.blend` + `props_library.manifest.json`

When working on a new set:

1. Edit `/home/claude/standing_set_builders.py`
2. Copy to `/mnt/user-data/outputs/standing_set_builders.py`
3. User builds with `blender --background --factory-startup --python props_library_builder.py -- --out props_library.blend --manifest props_library.manifest.json`

---

## 17. Checklist before declaring "done"

- [ ] Function defined with full docstring (description, vocabulary, zone list)
- [ ] Dimensions in meters, sensible for character scale
- [ ] Floor + ceiling present
- [ ] All walls use `_wall_box` with `wall_id` + `wall_normal`
- [ ] Doors use `_interior_door_closed` (or documented custom build)
- [ ] Lighting includes both emissive surfaces AND illumination lights (point/area)
- [ ] 6–10 action zones, each with 4+ specific `archetype_tags`
- [ ] 10–30 snap points covering camera framing and prop spawn locations
- [ ] **Registered in `STANDING_SET_BUILDERS` dict**
- [ ] Pre-flight verification script passes
- [ ] File copied to `/mnt/user-data/outputs/`
- [ ] Design summary written for user

---

_This guide is maintained as the standing set library grows. When new conventions emerge or new gotchas surface, append them here in a "Lessons from set N" subsection rather than rewriting from scratch._

---

## 18. Background Anchor Cameras

To ensure visual **wall continuity** across shots in the same scene,
standing sets can declare **background anchor cameras** — snap point
pairs that define canonical viewpoints for each wall.

### Naming Convention

For each view, declare two snap points:

```python
ac.snap("anchor_cam_<view>",    (cam_x, cam_y, cam_z))
ac.snap("anchor_target_<view>", (tgt_x, tgt_y, tgt_z))
```

Where `<view>` is one of:

| View Key           | Purpose                                              |
|--------------------|------------------------------------------------------|
| `establishing`     | Wide master showing the full room                    |
| `wall_north`       | Head-on view of the north wall                       |
| `wall_south`       | Head-on view of the south wall                       |
| `wall_east`        | Head-on view of the east wall                        |
| `wall_west`        | Head-on view of the west wall                        |

### Placement Rules

- The camera should stand **near the opposite wall** from the target
  wall, at **eye height** (~1.5m), looking directly at the named wall.
- The establishing camera should show the full room geometry from
  a diagonal or entry-like perspective.

### Safe Pullback Distance Clamping

To prevent cameras from clipping through walls or spawning outside the room (which produces black or empty background renders), you must ensure that pullbacks respect the boundaries of the set:
- **Standard Pullback**: Place the camera position `1.5m` inward from the opposite wall (`half_dim - 1.5`).
- **Narrow Room Clamping**: For narrow sets (e.g. `elevator`), static pullbacks can exceed the room boundary. Use the standard safety boundary formula to scale the camera offset dynamically:
  ```python
  w_offset = max(w_half - 1.5, w_half * 0.33)
  d_offset = max(d_half - 1.5, d_half * 0.33)
  ```
  This restricts the pullback to a minimum of 33% of the wall's distance, keeping the camera safely inside the room's bounds.

### Example (restaurant_main)

```python
# === BACKGROUND ANCHOR CAMERAS ===
ac.snap("anchor_cam_wall_north", (0, -D/2 + 1.5, 1.5))
ac.snap("anchor_target_wall_north", (0, D/2, 1.5))

ac.snap("anchor_cam_wall_south", (0, D/2 - 1.5, 1.5))
ac.snap("anchor_target_wall_south", (0, -D/2, 1.5))
```

### Automated Anchor Snap Injection

If you are developing a new standing set or registering multiple sets, you can automate snap point calculations using the [inject_anchors.py](file:///home/leon/Downloads/shots/blender/inject_anchors.py) utility. This script reads the set dimensions from `standing_sets_catalog.json`, applies the safe pullback formulas, and injects clean, well-formatted camera/target snap points at the end of the set's `AssetCollection` block.

### How It Works Downstream

1. `render_scene.py` discovers all `anchor_cam_*` snaps on the
   spawned set and renders beauty passes to `bg_anchors/`.
2. Each shot's `metadata.json` gains a `background_anchor_paths`
   field mapping the shot's dominant wall direction to the
   corresponding anchor image.
3. The Orchestrator (`orchestrator.ts`) loads the dominant wall
   anchor image and attaches it to the shot prompt as a
   `[BACKGROUND WALL REFERENCE]`, instructing the model to copy the
   wall's visual identity rather than re-interpreting text.

### Wall Feature Descriptions & Extraction Rules

To provide high-fidelity semantic descriptions for the background walls without generating garbage text fragments, `generate_set_catalog.py` extracts wall features from your code using strict rules:

1. **Docstring Convention**: If you describe wall layout in the docstring, use the structured format at the start of a line (following an indent/bullet):
   ```
   - North wall: floor-to-ceiling windows.
   - East wall (right): mahogany bar with wine shelves.
   ```
   Make sure it matches `^\s*[-*]?\s*(NORTH|SOUTH|EAST|WEST)\s+wall\b[^:]*:\s*(.+?)\s*$`. Avoid loose prose references like "extends to the north wall" which will not be matched by this strict regex.

2. **Code Comment Banner Convention**: You can define a wall's features inside the builder function code itself using structured comment banners:
   ```python
   # === SOUTH WALL (solid, evidence board mounted on interior face) ===
   ```
   The regex extracts the parenthetical text. Do not use coordinates or coordinate-variable assignments (like `x=`) in the parenthetical, as these are filtered out.

3. **Validation & Filtering**: Any extracted feature description is rejected if it:
   - Is shorter than 5 characters.
   - Starts with symbols or braces (`=`, `-`, `*`, `(`).
   - Contains coordinate code/syntax (`x=`, `y=`, `z=`, or coordinate-assignment words).
   - Contains internal notation markers (like `:;`) or ends with em-dashes `—` or semicolons `;`.

If a wall or its neighboring walls do not have any valid extracted features, the Orchestrator gracefully omits the `[VISIBLE BACKGROUND]` block from the prompt entirely. This ensures the AI model relies on the visual camera reference instead of getting confused by garbage text.

### Checklist Addition

Add to the "done" checklist:

- [ ] 5 anchor camera snaps (establishing + 4 cardinal walls)
- [ ] Pullbacks safely clamped (`max(half_dim - 1.5, half_dim * 0.33)`) for narrow dimensions
- [ ] Wall features strictly defined in docstrings or comment banners, following clean description patterns without coordinates or raw notation



