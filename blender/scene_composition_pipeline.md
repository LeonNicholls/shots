# Scene Composition Pipeline — How Archetypes, Sets, and Props Become Shots

> Companion to `HOW_TO_ADD_SET.md`. The howto explains how to **build** the asset
> library. This document explains how the assets get **composed into shots** from a
> script.
>
> Worked example throughout: `scene_01` of `movie_sequence.json` — Sarah and Mark in a
> restaurant, the envelope, the confrontation. Six shots, two actors, one table.

---

## 1. The four-layer composition

A single rendered shot is built up from four kinds of asset, each anchoring to the next.

```
┌────────────────────────────────────────────────────────────────┐
│  LAYER 4 — CAMERA & DIALOGUE                                   │
│   - shot type, lens, angle, height                             │
│   - dialogue text, speaker, emotion                            │
│   - camera position derived from subject's snap points         │
└────────────────────────────────────────────────────────────────┘
                              ↑
┌────────────────────────────────────────────────────────────────┐
│  LAYER 3 — HAND PROPS (small archetypes)                       │
│   - votive, plate, drinking_glass, letter_envelope             │
│   - anchored to furniture surface OR held by character hand    │
└────────────────────────────────────────────────────────────────┘
                              ↑ anchored via snap points
┌────────────────────────────────────────────────────────────────┐
│  LAYER 2 — CHARACTERS (posture archetypes)                     │
│   - character_seated_at_table, character_standing, …           │
│   - chosen by `posture` field                                  │
│   - anchored to furniture (chair) or to a set action_zone      │
│   - styled visually via `dna_prompt` at render time            │
└────────────────────────────────────────────────────────────────┘
                              ↑ anchored via snap points
┌────────────────────────────────────────────────────────────────┐
│  LAYER 1B — FURNITURE & FIXTURES (medium archetypes)           │
│   - square_table, dining_chair, bed_queen, sofa_3seat, …       │
│   - anchored to the SET at `room.center` or other anchors      │
│   - exposes its own snap points for layers above (seat, surface)│
└────────────────────────────────────────────────────────────────┘
                              ↑ anchored via room anchors
┌────────────────────────────────────────────────────────────────┐
│  LAYER 1A — STANDING SET (the room itself)                     │
│   - selected by `loc_tag` (e.g., "restaurant")                 │
│   - provides walls, floor, ceiling, fixed architecture         │
│   - exposes architectural anchors (room.wall_N, room.center)   │
│   - action zones for character placement in OPEN sets          │
└────────────────────────────────────────────────────────────────┘
```

**The vertical arrows are snap-point bindings.** Every "X.Y" reference in the JSON
(e.g. `dining_table_01.seat_N1`) means "the Y snap point on the X instance". The
compositor walks the chain bottom-up, materializing each layer at its parent's
snap point.

---

## 2. Asset taxonomy in `props_library.blend`

Every asset in the library is one of four kinds. The kind is implicit from its
**snap points**.

### Standing sets (Layer 1A)

Have **action_zone empties** (carrying `archetype_tags`, `facing_deg`,
`footprint_radius`) plus architectural snap points.

Examples from the manifest:

- `restaurant_booth` (41 objs, 8 snaps: `booth_arrival`, `booth_seat_N`, `table_top_C`, …)
- `airplane_cabin` (208 objs, 61 snaps: `window_seat_W_zone`, `row1_seat3_top`, …)
- `front_porch_driveway` (the new one — 10 action zones, 15 snaps)
- `subway_car` (10 action zones, 11 snaps)

### Furniture (Layer 1B)

Have **placement snap points** for things that go on/around them: `seat_*`,
`surface`, `corner_*`, `top`.

Examples:

- `square_table` (6 objs, 9 snaps: `seat_N1`, `seat_E`, `seat_S1`, `seat_W`,
  `corner_NE/NW/SE/SW`, `surface`)
- `dining_chair` (7 objs, 2 snaps: `back_rest`, `seat`)
- `bed_queen` (5 objs, 5 snaps: `bedside_L/R`, `center`, `foot`, `pillow`)
- `bar_counter` (4 objs, 4 snaps: `stool_C/L/R`, `surface`)

### Character poses (Layer 2)

Have **body snap points**: `head`, `eye`, `mouth`, `hips`, `hand_l`, `hand_r`,
plus posture-specific ones (`foot_l/r` for standing, `chest` for supine, `aim` for
aiming).

Examples:

- `character_seated_at_table` (17 objs, 6 snaps)
- `character_standing` (17 objs, 8 snaps)
- `character_mid_stride` (17 objs, 8 snaps)
- `character_lying_supine` (17 objs, 7 snaps including `chest`)
- `character_standing_aiming` (19 objs, 9 snaps including `aim`)

Each character archetype is a _generic, untextured_ body in the named pose. Its
**visual identity is painted on by Nano Banana 2 (NB2)** at styling time, driven by the `dna_prompt`.
A blue-collar man and a CEO use the same mesh; the dna_prompt is what makes them look
different.

### Hand props (Layer 3)

Have **interaction snap points**: `bottom`, `grip`, `top`.

Examples:

- `coffee_mug` (3 objs, 3 snaps: `bottom`, `grip`, `top`)
- `letter_envelope` (2 objs, 3 snaps: `bottom`, `grip`, `top`)
- `votive` (3 objs, 2 snaps: `base`, `flame`)
- `phone_mobile`, `book`, `handgun`, `briefcase`, …

The `grip` snap is where a character's `hand_*` snap attaches when an actor is
_holding_ the prop. The `bottom` snap rests on furniture surfaces.

---

## 3. The scene composition JSON

The movie_sequence.json generated from a script is the contract between the script-to-scene step and the
render step. Every field is either:

- **Identity** — IDs (`SARAH`, `MARK`, `dining_table_01`, `envelope_1`) that scope
  instances within the scene
- **Asset reference** — string keys (`square_table`, `dining_chair`,
  `letter_envelope`) that point to entries in `props_library.blend`
- **Anchor** — a snap-point reference like `dining_table_01.seat_N1` chaining
  one instance to another
- **State** — semantic descriptors (`posture: "seated_at_table"`, `face: "MARK"`,
  `held_by: "SARAH"`, `state: "cold, eyes red from crying"`) that the compositor
  uses to pick the right archetype or NB2 uses to drive styling

### Top-level structure

```json
{
  "characters": [
    { "id": "SARAH", "dna_prompt": "...", "voice_ref_wav": "..." },
    { "id": "MARK",  "dna_prompt": "...", "voice_ref_wav": "..." }
  ],
  "locations": [
    { "id": "INT_RESTAURANT_NIGHT", "location_prompt": "..." }
  ],
  "scenes": [ { ... } ]
}
```

- **characters[]** declares the actors with their visual DNA and voice references.
  No geometry — characters' visual identity is _painted on_ by NB2 from the
  dna_prompt during styling.
- **locations[]** declares the locations referenced by scenes. `location_prompt` is
  pure NB2 styling input.
- **scenes[]** is the meat. Each scene has `scene_bible` (technical defaults),
  `relational_blocking` (the composition), and `shots[]` (the camera plan).

### `relational_blocking` is the composition graph

```json
"relational_blocking": {
  "room": { "loc_tag": "restaurant", "size_m": [8, 8, 3.5], "wall_anchors": {...} },
  "furniture": [
    { "id": "dining_table_01", "asset": "square_table", "anchor": "room.center" },
    { "id": "chair_sarah",     "asset": "dining_chair", "anchor": "dining_table_01.seat_N1", "face": "MARK" },
    { "id": "chair_mark",      "asset": "dining_chair", "anchor": "dining_table_01.seat_S1", "face": "SARAH" }
  ],
  "actors": [
    { "id": "SARAH", "posture": "seated_at_table", "seated_on": "chair_sarah", "face": "MARK",  "acting_note": "..." },
    { "id": "MARK",  "posture": "seated_at_table", "seated_on": "chair_mark",  "face": "SARAH", "acting_note": "..." }
  ],
  "hand_props": [
    { "id": "candle_01",        "asset": "votive",          "on": "dining_table_01.surface" },
    { "id": "cake_plate",       "asset": "plate",           "on": "dining_table_01.surface", "offset_local": [0.1, 0, 0] },
    { "id": "water_glass_mark", "asset": "drinking_glass",  "on": "dining_table_01.surface", "offset_local": [-0.2, -0.2, 0] },
    { "id": "envelope_1",       "asset": "letter_envelope", "on": "dining_table_01.surface", "held_by": "SARAH", "hand": "right" }
  ],
  "lighting": [ { "id": "table_candle_light", "asset": "votive", "anchor": "dining_table_01.surface" } ],
  "shots": [ ... ]
}
```

Read this as a **graph rooted at the set**:

```
room (restaurant)
  └── dining_table_01 (square_table)            @ room.center
        ├── chair_sarah (dining_chair)          @ dining_table_01.seat_N1, facing MARK
        │     └── SARAH (character_seated_at_table) seated_on chair_sarah, facing MARK
        │           └── envelope_1 (letter_envelope) in SARAH.hand_r
        ├── chair_mark (dining_chair)           @ dining_table_01.seat_S1, facing SARAH
        │     └── MARK (character_seated_at_table) seated_on chair_mark, facing SARAH
        ├── candle_01 (votive)                  @ dining_table_01.surface (offset 0,0,0)
        ├── cake_plate (plate)                  @ dining_table_01.surface (offset 0.1,0,0)
        ├── water_glass_mark (drinking_glass)   @ dining_table_01.surface (offset -0.2,-0.2,0)
        ├── envelope_1 (letter_envelope)        @ dining_table_01.surface AND held_by SARAH
        └── table_candle_light                  @ dining_table_01.surface (light source from candle)
```

(`envelope_1` appears in two places — the envelope is **stateful**. It starts in
Sarah's hand and ends on the table. Per-shot `prop_state` selects which state to
render.)

---

## 4. Anchor binding — how snap points chain together

Every `anchor` in the JSON is one of three forms:

### Form A: `<set>.<snap>`

References an architectural snap point on the standing set itself.

```json
"anchor": "room.center"        // (0, 0, 0) in the set's local frame
"anchor": "room.wall_N"        // snap empty on the north wall
```

The `room` keyword is the alias for the active standing set. `room.center` is the
set's origin; `room.wall_N` is whatever snap empty the set author defined.

### Form B: `<instance_id>.<snap>`

References a snap point on an _instance_ in the current scene.

```json
"anchor": "dining_table_01.seat_N1"
"anchor": "dining_table_01.surface"
```

`dining_table_01` is the scene-unique ID of an instance whose `asset` is
`square_table`. The compositor:

1. Looks up the `square_table` asset in `props_library.blend`
2. Finds its `seat_N1` snap empty's local position
3. Applies the table instance's world transform
4. Returns the world position to use for placing the child

### Form C: Implicit via posture (no `anchor` field)

For actors, the anchor is implicit via `seated_on`, `lying_on`, etc.

```json
{ "id": "SARAH", "posture": "seated_at_table", "seated_on": "chair_sarah" }
```

The compositor:

1. Picks the `character_seated_at_table` archetype (from `posture`)
2. Finds `chair_sarah.seat` snap position
3. Places the character so that `character.hips` snap = `chair_sarah.seat` snap
4. Rotates the character to face `MARK` (from the `face` field, resolved to MARK's
   world position)

Once SARAH is placed, **her body snaps become anchor targets** for her hand props:

```json
{ "id": "envelope_1", "held_by": "SARAH", "hand": "right" }
```

The compositor binds `envelope_1.grip` to `SARAH.hand_r`.

### `face` resolution

`face: "MARK"` doesn't mean "set rotation = 0". It means "rotate this instance so
that its `front` (or local +Y axis) points at MARK's world position". This is
computed dynamically from MARK's resolved position, so changes to MARK's seat
automatically reorient SARAH and her chair.

---

## 5. Worked example — placing the scene

Let's trace `scene_01` from the JSON, end to end. Hopefully a fresh future-Claude
reading this can walk through the same kind of composition for a different scene
in the future.

### Step 1 — Pick the standing set

```json
"room": { "loc_tag": "restaurant", "size_m": [8, 8, 3.5], ... }
```

The `loc_tag: "restaurant"` selects a set. The library has `restaurant_booth`,
`tavern`, `diner`, `coffee_shop` — any of which could match. The scene resolver
picks based on:

- Fit (`size_m` requested vs set's actual dimensions)
- Style (high-end → tavern or restaurant_booth; casual → diner)
- Availability of needed snap points (`room.center`, `room.wall_*`)

For this scene, `restaurant_booth` fits (intimate, low-lit, evening-coded).

### Step 2 — Place the furniture

```json
"furniture": [
  { "id": "dining_table_01", "asset": "square_table", "anchor": "room.center" },
  ...
]
```

1. Load `square_table` from `props_library.blend`
2. Set its world transform = `room.center` (origin of the restaurant_booth set)
3. Now `dining_table_01.surface`, `dining_table_01.seat_N1`, etc. are resolved as
   world positions

```json
{
  "id": "chair_sarah",
  "asset": "dining_chair",
  "anchor": "dining_table_01.seat_N1",
  "face": "MARK"
}
```

4. Load `dining_chair`
5. Place its origin (or `seat` snap?) at `dining_table_01.seat_N1`'s world position
6. Rotate so chair "faces" MARK — but MARK isn't placed yet… circular dependency?

**Yes — and this is resolved with a two-pass algorithm.** Pass 1 places all
furniture at provisional positions using only `anchor` (ignoring `face`). Pass 2
places actors, then comes back and applies all `face` rotations (which require
knowing actor positions).

For this scene: chair_sarah goes at the north seat of the table; chair_mark goes
at the south seat. Both initially face inward (toward table center). After actors
are placed, `face: "MARK"` rotates chair_sarah to face MARK's actual position
(which is the south seat). The chairs end up facing each other across the table.

### Step 3 — Place the actors

```json
"actors": [
  { "id": "SARAH", "posture": "seated_at_table", "seated_on": "chair_sarah", "face": "MARK" },
  { "id": "MARK",  "posture": "seated_at_table", "seated_on": "chair_mark",  "face": "SARAH" }
]
```

1. `posture: "seated_at_table"` → load `character_seated_at_table` archetype
2. `seated_on: "chair_sarah"` → resolve chair_sarah's seat position
3. Place the character so `character.hips` lands at the chair's seat position
4. Rotate the character to face MARK
5. Now `SARAH.eye`, `SARAH.head`, `SARAH.hand_r` etc. are world positions

### Step 4 — Place hand props

```json
{
  "id": "candle_01",
  "asset": "votive",
  "on": "dining_table_01.surface",
  "offset_local": [0, 0, 0]
}
```

1. Load `votive`
2. Place at `dining_table_01.surface` + offset (0, 0, 0)
3. `votive.base` snap is on the table surface; `votive.flame` is just above it

```json
{
  "id": "envelope_1",
  "asset": "letter_envelope",
  "on": "dining_table_01.surface",
  "held_by": "SARAH",
  "hand": "right"
}
```

This prop has **two anchors** — it's stateful. The compositor records both:

- State A: `envelope_1.grip` = `SARAH.hand_r` (envelope in Sarah's hand)
- State B: `envelope_1.bottom` = `dining_table_01.surface` (envelope on table)

Per-shot `prop_state` selects which state to render at each moment.

### Step 5 — Attach light sources

```json
"lighting": [ { "id": "table_candle_light", "asset": "votive", "anchor": "dining_table_01.surface" } ]
```

The `votive` archetype has a built-in `EMISSIVE_WARM_PRACTICAL` flame mesh AND a
point light. Placing a votive light at the table surface activates that light
source in the scene. Plus the set's own built-in lighting (sconces, overhead) is
also active per the set's lighting design.

The scene-bible's `lighting.key_kelvin: 2200` tells NB2 the **dominant warmth** of
the scene — both for material grading and for any additional "stylized" light NB2
might paint. The set's actual Blender lighting may be slightly different; NB2
reconciles in post.

### Step 6 — Now everything is placed

At this point the Blender scene has:

- A restaurant_booth set at the world origin
- A square_table at room.center
- Two dining_chairs at the table's north and south seats
- Two character_seated_at_table archetypes on the chairs, facing each other
- A votive, plate, drinking_glass, and envelope on the table surface
- An envelope additionally bound to SARAH's right hand (stateful)
- A candle light source at the table surface

**No camera yet.** The scene is a static dollhouse. Cameras are positioned per-shot.

---

## 6. Camera positioning — turning the scene into shots

The `shots[]` array specifies the camera plan. Each shot is rendered separately;
between shots, only the camera (and possibly prop_state) changes. The actors and
furniture stay put.

### Anatomy of a shot

```json
{
  "shot_id": "shot_03",
  "shot_type": "CU",
  "subject": "SARAH",
  "framing": "face",
  "angle": "3q_frontal_left",
  "height": "eye_level",
  "lens_mm": 85,
  "dialogue": {
    "speaker_id": "SARAH",
    "text": "Who is she, Mark?",
    "emotion": "cold, accusing"
  }
}
```

The camera position and orientation are **derived**, not specified directly:

| Field     | Drives what                                                                 |
| --------- | --------------------------------------------------------------------------- |
| `subject` | What the camera is pointed at — resolves to a body/prop anchor              |
| `height`  | Camera Z relative to subject (eye_level → `SARAH.eye.z`)                    |
| `angle`   | Camera angle around subject (3q_frontal_left → 45° to subject's front-left) |
| `framing` | Distance from subject (face → tight crop) + lens choice                     |
| `lens_mm` | Focal length (35 wide, 50 standard, 85 portrait, 135 long)                  |

### `angle` decoded

Camera angle vocabulary (each combines with a side):

| Angle string       | Camera position relative to subject         |
| ------------------ | ------------------------------------------- |
| `frontal`          | Directly in front (subject looks into lens) |
| `3q_frontal_right` | Front + 45° to subject's right              |
| `3q_frontal_left`  | Front + 45° to subject's left               |
| `profile_right`    | 90° to subject's right (full profile)       |
| `profile_left`     | 90° to subject's left                       |
| `3q_rear_right`    | Back + 45° to right (over-shoulder, OTS)    |
| `3q_rear_left`     | Back + 45° to left (OTS reverse)            |
| `rear`             | Directly behind subject                     |

### `height` decoded

| Height string | Camera Z (relative to subject)                     |
| ------------- | -------------------------------------------------- |
| `eye_level`   | Subject's eye snap z (most natural, intimate)      |
| `low`         | Subject's chest or hips (heroic, looming)          |
| `high`        | Looking down at subject (vulnerable, surveillance) |
| `birds_eye`   | Far above, top-down                                |
| `worms_eye`   | Below the subject's feet                           |

### `framing` decoded — drives the crop distance

| Framing string             | What it captures                      | Typical lens |
| -------------------------- | ------------------------------------- | ------------ |
| `extreme_wide` / `EW`      | Subject is small in a large landscape | 24–35mm      |
| `wide` / `WS`              | Full body + ambient context           | 35–50mm      |
| `medium` / `MS`            | Knees-up                              | 50mm         |
| `medium_close` / `MCU`     | Chest-up, head & shoulders            | 50–85mm      |
| `close_up` / `CU`          | Face                                  | 85mm         |
| `extreme_close_up` / `ECU` | Just the eyes / mouth                 | 100–135mm    |
| `insert`                   | A prop or detail in isolation         | 35–85mm      |

The framing + lens together set the camera **distance** from the subject. The
compositor computes:

```
distance = (subject_extent / 2) / tan((sensor_height / focal_length) / 2)
```

### Putting it together: shot_03 in detail

```json
{
  "shot_id": "shot_03",
  "shot_type": "CU",
  "subject": "SARAH",
  "framing": "face",
  "angle": "3q_frontal_left",
  "height": "eye_level",
  "lens_mm": 85
}
```

1. **Subject anchor**: `SARAH.eye` (since height=`eye_level`)
2. **Camera Z**: SARAH.eye.z (probably around 1.20m for a seated character)
3. **Camera direction**: from `3q_frontal_left` — find SARAH's facing direction
   (toward MARK, so SARAH's "front" is +Y in her local frame; world-direction:
   south, toward MARK). 3q_frontal_left = front + 45° rotation to SARAH's left,
   which from her POV (facing south) means south-east. So camera is south-east of
   SARAH, pointing back at her face.
4. **Camera distance**: for a "face" framing at 85mm, roughly 1.2m back from SARAH.
5. **Camera position**: SARAH.eye position + 1.2m at south-east bearing.

### The dialogue field

Drives speech synthesis:

- `speaker_id` → look up the actor → `voice_ref_wav` → TTS reference voice
- `text` → what's said
- `emotion` → TTS prosody modifier

Shot duration in the outer `shots[]` array (`target_duration_seconds: 5`)
sets the timing budget. The speech track is rendered separately and time-aligned
to the shot duration.

---

## 7. The axis of action — the 180° rule

```json
"axis_of_action": {
  "actor_a": "SARAH",
  "actor_b": "MARK",
  "side_for_coverage": "east"
}
```

This is the **continuity constraint**. The axis of action (or "line") is the
imaginary line between actor_a and actor_b. To preserve spatial consistency, all
shots must place the camera on the **same side** of this line — here, `east`.

For this scene, SARAH is at +Y from MARK (Sarah north, Mark south). The
axis_of_action is the y-axis through the table. "East side" means all cameras
sit at +X (east of the axis).

Look at the angle choices in the shots:

- shot_01: MCU MARK, `3q_frontal_right` → camera south-east of MARK (east side ✓)
- shot_02: MCU SARAH, `3q_frontal_left` → camera south-east of SARAH (east side ✓)
- shot_03: CU SARAH, `3q_frontal_left` → camera south-east of SARAH (east side ✓)
- shot_04: MCU MARK, `3q_frontal_right` → camera south-east of MARK (east side ✓)
- shot_05: INSERT envelope, `3q_frontal_right` + `high` → camera east of envelope, looking down ✓
- shot_06: CU MARK, `3q_frontal_right` → camera south-east of MARK (east side ✓)

**Every camera sits at +X.** If shot_03 had used `3q_frontal_right` instead of
`3q_frontal_left`, SARAH's gaze would suddenly flip direction in the edit —
breaking the 180° rule and confusing viewers about who's facing whom.

The compositor enforces this constraint when resolving `angle` strings. The string
`3q_frontal_left` resolves to a different world position for SARAH (facing south)
than for MARK (facing north) — but both end up on the **east** side, because the
angle is relative to the subject's facing, and SARAH and MARK face opposite
directions.

---

## 8. Lighting composition

Lighting comes from three sources, layered:

### Source 1 — The standing set's built-in lighting

The restaurant_booth set has its own lighting (overhead pendants, wall sconces,
booth lamps, etc.) defined in `build_restaurant_booth()`. This is the **ambient
base**.

### Source 2 — Per-instance lights placed by the scene

```json
"lighting": [ { "id": "table_candle_light", "asset": "votive", "anchor": "dining_table_01.surface" } ]
```

The votive's built-in point light becomes a **practical key light** for the scene.
Because it's on the table between SARAH and MARK, it lights their faces from
below — the classic "flickering candle" cinematography that the situational setup
called for ("flickering candle that casts long shadows").

### Source 3 — Scene-bible global directives

```json
"lighting": {
  "key_direction": "center_table",
  "key_kelvin": 2200,
  "fill_kelvin": 3000,
  "contrast_ratio": "5:1",
  "palette": "warm amber, deep blacks, cold highlights",
  "film_emulation": "Kodak Vision3 500T"
}
```

These don't directly modify Blender lights. They're **NB2 styling directives** —
inputs to the post-process color grade, contrast, film stock simulation, palette
shaping. NB2 reads these and applies them to the rendered frame.

- `key_kelvin: 2200` → very warm tungsten / candlelight tone
- `contrast_ratio: 5:1` → deep shadows (the "long shadows" in the situational setup)
- `palette: "warm amber, deep blacks, cold highlights"` → NB2 grades to this
- `film_emulation: "Kodak Vision3 500T"` → NB2 applies that film stock's curve

So the **rendered Blender frame is a brightly-but-correctly-lit grey-toned base**,
and NB2 sculpts the cinematic look in the second pass.

---

## 9. The NB2 styling pass — why the geometry doesn't need to be photoreal

This is the key insight that lets us get away with a relatively simple polygon
library:

1. **Blender renders the geometric truth** — correct blocking, accurate scale,
   right lighting direction, proper depth, motion. Looks like a 3D animation
   preview.
2. **NB2 takes the rendered frame as conditioning** and paints the cinematic
   final, using:
   - `dna_prompt` for each character ("woman in her 30s, red eyes, cold")
   - `location_prompt` for the room ("high-end restaurant at night, white
     tablecloth, flickering candle…")
   - `scene_bible.lighting` (kelvin, contrast, palette, film stock)
   - `shots[*].visual_details` ("Candle light flickers in his eyes.")
   - `shots[*].cinematic_look` ("Cinematic")
   - `prop_state` ("flickering", "open", "shattered")

NB2 understands the underlying blocking and produces a final frame that matches
the geometry's structure but with photorealistic style, costuming, expressions,
and post-grade applied.

This means:

- A `character_seated_at_table` archetype can be either Sarah or Mark — same
  mesh, different dna_prompt
- `WALL_PAINT_INSTITUTIONAL_GREEN` in a builder reads as "grass" in a yard set
  or "tile" in a hospital, depending on `location_prompt`
- The `square_table` doesn't need a marble texture; NB2 paints the white
  tablecloth based on `situational_setup`

**The set builder's job is to provide a correct geometric stage. NB2 dresses the
stage. They're a team.**

---

## 10. Putting it all together — the render pipeline

For each shot in a scene:

```
1. Load standing set from props_library.blend (selected by loc_tag)
   └→ instance at world origin

2. Walk relational_blocking.furniture[]:
   For each entry, load the asset, place it at its anchor (computed from the
   parent's snap point), apply face rotation.

3. Walk relational_blocking.actors[]:
   For each, load the character archetype matching `posture`, anchor its
   `hips` snap to the seated_on furniture's `seat` snap (or place at
   action_zone), apply face rotation.

4. Walk relational_blocking.hand_props[]:
   For each, load the asset, place at `on:` anchor + offset_local OR bind
   to `held_by:` actor's `hand_*` snap.

5. Walk relational_blocking.lighting[]:
   For each, load the light source asset, place at anchor.

6. Apply per-shot prop_state overrides (e.g., candle flickering, envelope
   on-table-state vs in-hand-state).

7. Compute camera position from shot fields:
   - subject → resolve to a snap point
   - height → camera Z
   - angle + side_for_coverage → camera bearing (enforces 180° rule)
   - framing + lens_mm → camera distance

8. Render shot in Blender at target resolution.

9. NB2 second pass:
   - input: rendered Blender frame + character dna_prompts + location_prompt
     + scene_bible.lighting + shot.visual_details
   - output: final cinematic frame

10. Render audio:
    - dialogue.text → TTS using speaker.voice_ref_wav
    - dialogue.emotion → prosody hint
    - time-aligned to target_duration_seconds

11. Concatenate frames + audio into the shot clip.

12. Concatenate shot clips into scene → into final movie.
```

---

## 11. Why this architecture works

- **Reusable** — `square_table` works for a restaurant, an interrogation room, a
  kitchen scene. Same archetype, different `location_prompt`.
- **Composable** — the snap-point graph means new layouts are easy: just edit
  the `anchor` field, no new geometry required.
- **Continuity-safe** — the 180° rule is enforced at composition time, not at
  shot time. Editors can re-order shots without breaking eye-lines.
- **Stylistically flexible** — NB2 carries the visual style burden, so the
  underlying library can be small (~180 assets cover most stories) and styled
  on demand.
- **Stateful** — `prop_state` overrides mean a single object (envelope) can be
  in multiple semantic states over the scene without duplicating geometry.
- **Separable rendering** — each shot renders independently; failed shots can be
  re-rendered without re-rendering the whole scene.

---

## 12. Glossary

| Term                    | Meaning                                                                                                                                            |
| ----------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Standing set**        | A "room" asset — the architectural container (walls, floor, fixed fixtures). Has action_zones + architectural snaps.                               |
| **Archetype**           | Any reusable asset in `props_library.blend` — characters, furniture, or hand props.                                                                |
| **Action zone**         | An empty in a standing set tagged with `archetype_tags`, `facing_deg`, `footprint_radius` — declares "characters with these poses can stand here". |
| **Snap point**          | An empty exposing a named position (`seat`, `surface`, `eye`, `hand_r`) for child instances to attach to.                                          |
| **Anchor**              | An anchor reference in the JSON — string of the form `<instance_id>.<snap_name>` or `room.<snap_name>`.                                            |
| **Posture**             | A character pose category (`seated_at_table`, `standing`, `lying_supine`). Maps 1:1 to a character archetype.                                      |
| **DNA prompt**          | A text description of a character's visual identity. Drives NB2 styling, not geometry.                                                             |
| **Location prompt**     | A text description of a location's visual style. Drives NB2 styling of the rendered set.                                                           |
| **Scene bible**         | The technical defaults for a scene: dimensions, lighting kelvin, axis of action, contrast ratio.                                                   |
| **Relational blocking** | The composition graph for a scene — what's placed where, in what state.                                                                            |
| **Prop state**          | Per-shot semantic state for a prop ("flickering", "open", "shattered").                                                                            |
| **Axis of action**      | The 180° line between two actors; constrains all cameras to one side for continuity.                                                               |
| **NB2**                 | The post-render styling pass that paints the photorealistic final frame from the Blender geometric base.                                           |

---

## 13. Quick reference — common JSON patterns

### Place an actor on a chair, facing another actor

```json
{
  "id": "JANE",
  "posture": "seated_at_table",
  "seated_on": "chair_jane",
  "face": "BOB"
}
```

### Place an actor at a set action zone

```json
{
  "id": "OFFICER",
  "posture": "standing",
  "anchor": "room.at_door_outside_zone",
  "face": "DOOR"
}
```

(Uses an action zone defined in the set's builder — e.g.,
`front_porch_driveway`'s `at_door_outside_zone`.)

### Prop in actor's hand

```json
{ "id": "phone_1", "asset": "phone_mobile", "held_by": "JANE", "hand": "right" }
```

### Prop on a furniture surface, offset

```json
{
  "id": "coffee_1",
  "asset": "coffee_mug",
  "on": "desk_01.surface",
  "offset_local": [0.25, -0.1, 0]
}
```

### Prop with state change across shots

```json
// In relational_blocking:
{ "id": "gun_1", "asset": "handgun", "on": "table_01.surface", "held_by": "VILLAIN", "hand": "right" }
// In shots[3].prop_state:
[{ "id": "gun_1", "state": "aimed_at_HERO" }]
// In shots[5].prop_state:
[{ "id": "gun_1", "state": "fallen_on_floor" }]
```

### Stateful character (changing posture mid-scene)

```json
// In relational_blocking:
{ "id": "ALEX", "posture": "seated_at_table", ... }
// In shots[N].actor_overrides:
{ "ALEX": { "posture": "standing", "anchor": "room.center" } }
```

(Causes the compositor to swap archetypes between shots.)

### Scene Archetypes with Severe Height Differences

For specialized interactions like an actor leaning into a car window, refer to the **`car_2p_one_outside_at_window`** scene archetype. It demonstrates:
- Asymmetric OTS camera arrays to handle severe height differences.
- Custom bone posing (e.g., leaning down and tilting the neck) for `character_standing`.
- Anchoring one character inside a proxy vehicle and one outside.

---

_Maintained alongside `HOW_TO_ADD_SET.md`. Update when new composition
patterns or new archetype kinds are added._
