# Screenplay v0.2 — Grammar Specification

A human-authored screenplay format that extends Noosphere Screenplay Syntax (NSS v0.1) with explicit physical zone declarations, prop placement classifications, beat blocking sub-blocks, and automated 3D set specification compilation.

Designed to feed a generative video pipeline (metadata catalog → movie sequence → reference image → video) and 3D set generator (Project Overlord) without reliance on ambiguous prose text parsing or inference guessing.

**Design contract for v0.2**

- **Human-authored & Deterministic.** Explicit syntax for 3D physical spatial metadata and actor blocking.
- **Strict render gate.** A script does not compile to render-ready output until every referenced entity and zone resolves. Undefined references are errors.
- **Draft escape hatch.** Incomplete work is marked explicitly (`?`), allowing draft rough-outs while blocking production renders (`E007`).
- **Fountain-degrading.** A vanilla Fountain renderer ignores the entity declaration blocks (hidden inside Fountain boneyard comments) and prints a standard screenplay PDF.

---

## 1. Sigils & Directives Table

| Sigil / Keyword | Means                                   | Example                             | Mandatory?                     |
| --------------- | --------------------------------------- | ----------------------------------- | ------------------------------ |
| `@NAME`         | Character reference                     | `@JULIAN sits at the {table}.`      | Yes, for any character         |
| `$NAME`         | Prop reference                          | `clutching a $COFFEE_CUP.`          | Yes, for any hero prop         |
| `#NAME`         | Set reference (scene heading)           | `#GLASS_CONFERENCE_ROOM`            | Yes, opens every scene         |
| `{name}`        | Named zone / spatial anchor             | `crosses to the {glass_door}`       | Yes, for zone references       |
| `== ZONES ==`   | Physical zone declaration block         | `{table}\n  posture: seated...`     | Yes (v0.2 set specs)           |
| `placement:`    | Prop placement classification           | `placement: surface({table})`       | Optional (defaults to surface) |
| `>>`            | Beat boundary marker                    | `>> disarming_entry \| axis: A<->B` | Recommended for beat bounds    |
| `blocking:`     | Beat-level character blocking sub-block | `@JULIAN: {table} seated`           | Recommended in v0.2            |
| `?`             | Stub marker — "defined later"           | `@DETECTIVE?`                       | Draft only                     |

Names are `[A-Z][A-Z0-9_]*` for characters/props/sets and lower*snake_case `[a-z]a-z0-9*]\*` for zones.

---

## 2. Document Structure

```
<title page>          ← Fountain key:value, mandatory Format: NoosphereScreenplay v0.2
<declaration block>   ← /*== CAST == ... == PROPS == ... == ZONES == ... == SETS == ==*/
<body>                ← Screenplay prose + beats with blocking: sub-blocks
```

### 2.1 Title Page

Standard Fountain key-value pairs. Mandatory format identifier for v0.2:

```fountain
Title: THE THERMAL SIGNATURE
Author: Screenwriter John
Draft date: 2026-07-24
Format: NoosphereScreenplay v0.2
Global Style: Cinematic
```

`Format: NoosphereScreenplay v0.2` triggers strict v0.2 parsing and linter rules (e.g. `W007` warning if a beat axis lacks explicit `blocking:`).

### 2.2 Declaration Block

Wrapped in `/*==` and `==*/` boneyard comments. Four declaration sections:

```fountain
/*== CAST ==
@JULIAN
  dna: 30-something male executive, tailored dark suit, sleek platinum watch, cold condescending expression
  age: 30s
  voice: voices/JULIAN.wav
  voice_profile: Crisp clipped mid-Atlantic baritone, precise cadence, drops volume to intimidate
  wardrobe_default: tailored dark suit, white dress shirt, silk tie
  engine: Needs to project unassailable control to conceal past embezzlement
  tics: Checks platinum watch when dodging questions; completely still when lied to
  mask_crack: However, when Miller mentions the offshore account, Julian's smooth posture freezes and his left eyelid twitches
  gait: Measured executive power-stride with level shoulders and minimal arm swing
  business_default: Polishing platinum watch or turning expensive fountain pen
  softening_target: Photograph of his daughter on desk

@MILLER
  dna: 50-something male detective, rumpled beige trench coat, tired eyes, disarming smile
  age: 50s
  voice: voices/MILLER.wav
  voice_profile: Gravelly unhurried rasp, working-class cadence, patient and deceptively casual
  wardrobe_default: rumpled trench coat over wrinkled shirt
  engine: Weaponized patience sizing up suspects until they over-explain
  tics: Takes a slow nose-breath before challenging an alibi; feigns confusion to bait arrogance
  mask_crack: However, when physical violence breaks out, his tired slouch vanishes into an alert balanced stance
  gait: Rolling heavy-footed detective amble
  business_default: Sipping from paper coffee cup
  softening_target: Stray animals

== PROPS ==
$TITANIUM_FLASK: sleek dark matte-finish vacuum-insulated titanium tumbler
  placement: surface({table}, mahogany_top)
$COFFEE_CUP: generic disposable paper coffee cup with cardboard sleeve
  placement: held(@MILLER)
$CASE_FOLDERS: dog-eared manila case file folders with loose papers
  placement: surface({table}, mahogany_top)
$PLATINUM_WATCH: luxury platinum automatic chronograph wristwatch with dark alligator strap
  placement: held(@JULIAN)

== ZONES ==
{table}
  posture: seated
  furniture: dark mahogany conference table with executive chairs
  facing: east
  wall: west

{glass_door}
  posture: standing
  furniture: sliding glass door frame
  facing: east
  wall: south
  role: entrance

{window}
  posture: standing
  furniture: floor-to-ceiling rain-streaked window
  facing: west
  wall: east

== SETS ==
#GLASS_CONFERENCE_ROOM
  slug: INT. GLASS CONFERENCE ROOM - NIGHT
  set_id: office_conference
  desc: sleek glass conference room at night, rain-streaked windows, dark mahogany table, cool fluorescent overhead lighting
  size_m: [6, 4.5, 2.7]
  zones: {table}, {glass_door}, {window}
  walls:
    south: floor-to-ceiling glass wall + sliding door
    north: solid charcoal acoustic wall
    east:  floor-to-ceiling window looking onto dark rainy city
    west:  solid charcoal acoustic wall
  lighting:
    key:      overhead_cool_fluorescent 5600K
    fill:     4500K
    contrast: 3:1
    palette:  charcoal gray, cool blue, mahogany brown
    film:     Fujifilm Superia 400
==*/
```

#### Optional `== COVERAGE ==` block

Declares explicit camera-coverage requirements for the shot list (emitted by the script writer only when the user's prompt asks for them). All fields are optional:

```fountain
== COVERAGE ==
  subject: @JULIAN                      # declared character (E001 if undeclared); omit = all shots
  min_shots: 24                         # positive integer
  shot_sizes: WS, MS, MCU, CU, ECU      # EWS WS MWS MS MCU CU ECU OTS POV INSERT
  heights: eye_level, low, high         # eye_level low high overhead dutch
  orientations: profile, three_quarter_back   # frontal three_quarter_front profile three_quarter_back back
```

Invalid values raise `E011`, unknown keys `E009`. `compileFull` emits it as `coverage` (subject without the `@` sigil); `director shotlist` treats it as hard prompt constraints and warns about unmet requirements.

#### Optional `lighting_states:` (inside a `== SETS ==` entry)

Lists the set's time-of-day window-light states in story order, as a nested block indented under the set:

```fountain
  lighting_states:
    dusk_amber: 3200K, dusk          # <lower_snake_id>: <kelvin>K, <day|dusk|night>
    blue_hour: 6500K, dusk
    sodium_night: 2100K, night
```

A malformed state raises `E011`. `compile-set-spec` emits `lighting_states: [{ id, window_kelvin, exterior }]`, and Project Overlord builds one switchable `Lighting_State_<id>` rig per state.

---

## 3. Prop Placement Grammar

Prop declarations in `== PROPS ==` support optional multi-line `placement:` specifications:

| Placement Type | Grammar                                           | Meaning                                       |
| -------------- | ------------------------------------------------- | --------------------------------------------- |
| `surface`      | `placement: surface({zone_name}[, surface_name])` | Rests on a furniture surface in `{zone_name}` |
| `floor`        | `placement: floor({zone_name})`                   | Placed on the floor within `{zone_name}`      |
| `held`         | `placement: held(@CHARACTER)`                     | Held directly by `@CHARACTER`                 |
| `wall`         | `placement: wall({zone_name}[, direction])`       | Mounted on a wall within `{zone_name}`        |

Example:

```fountain
$TITANIUM_FLASK: sleek dark matte-finish vacuum-insulated titanium tumbler
  placement: surface({table}, mahogany_top)
```

---

## 4. Beat Blocking Sub-blocks (`blocking:`)

In NSS v0.2, beat headers (`>>`) support an indented `blocking:` sub-block that explicitly binds characters to zones, posture, transitions, and actions per beat:

```fountain
>> disarming_entry | axis: JULIAN<->MILLER | a_side: east
  blocking:
    @JULIAN: {table} seated, listening
    @MILLER: {glass_door} -> {table} standing, entering
```

### Grammar

```
  blocking:
    @CHARACTER: {start_zone} [-> {end_zone}] posture[, action]
```

- `@CHARACTER`: Declared cast member ID.
- `{start_zone}`: Declared zone where the character starts this beat.
- `-> {end_zone}`: (Optional) Target zone if the character moves during this beat.
- `posture`: One of `standing`, `seated`, `leaning`, `lying`, `crouching`.
- `action`: (Optional) Freeform action note (e.g., `listening`, `entering`, `pointing`).

This eliminates the need for downstream sentence-level regex parsing or posture keyword inference.

---

## 5. Strict Render Gate & Error Codes

Compilation is blocked if any of the following errors occur:

| Error Code                    | Trigger                                                                           |
| ----------------------------- | --------------------------------------------------------------------------------- |
| `E001 undefined-character`    | `@X` or cue `X` or `placement: held(@X)` with no CAST entry                       |
| `E002 undefined-prop`         | `$X` used in prose without declaration or inline definition                       |
| `E003 undefined-set`          | `#X` referenced in scene heading without SETS declaration                         |
| `E004 undefined-zone`         | `{x}` used in prose, props, or blocking not declared in ZONES or SETS             |
| `E005 missing-required-field` | Declared entity missing required field (`dna` for cast, `posture` for zone, etc.) |
| `E006 duplicate-definition`   | Entity defined twice with conflicting bodies                                      |
| `E007 unresolved-stub`        | A `?` stub remains when compiling in `--render` mode                              |
| `E008 axis-actor-undefined`   | `axis: A<->B` or beat blocking references an undeclared character                 |
| `E009 unknown-field`          | Closed-world schema violation (unknown key in entity or directive)                |
| `E010 unknown-set-id`         | `set_id` not found in the standing-set catalog registry                           |
| `E011 invalid-value`          | Invalid posture enum, malformed `size_m`, or invalid Fountain slug                |

### Warnings (Non-Blocking)

- `W001`: Entity declared but never referenced in screenplay body.
- `W002`: Set declaration does not specify all four cardinal wall directions.
- `W003`: Beat establishes an axis of action but omits `a_side`.
- `W004`: Character declared without a `voice` filepath.
- `W005`: Prop sigil (`$NAME`) used inside spoken dialogue text.
- `W006`: Zone declared in `== ZONES ==` but never referenced in body.
- `W007`: Beat establishes an axis of action in `v0.2` without an explicit `blocking:` sub-block.

---

## 6. Project Overlord 3D Set Specification Compiler

NSS v0.2 provides a dedicated compiler CLI command to generate structured 3D set specifications (`set_spec.json`) directly consumable by Project Overlord (`blender/sets/generator/main.py`):

```bash
npx tsx scripts/generator/cli.ts compile-set-spec screenplay.nss.md -o set_spec.json
```

### SetSpec Output Schema

```json
{
  "set_id": "office_conference",
  "slug": "INT. GLASS CONFERENCE ROOM - NIGHT",
  "description": "Sleek modern conference room enclosed in floor-to-ceiling soundproof glass...",
  "dimensions_m": [6, 4.5, 2.7],
  "walls": {
    "south": "floor-to-ceiling glass wall + sliding door",
    "north": "solid charcoal acoustic wall",
    "east": "floor-to-ceiling window looking onto dark rainy city",
    "west": "solid charcoal acoustic wall"
  },
  "zones": [
    {
      "id": "table",
      "posture": "seated",
      "furniture": "dark mahogany conference table with executive chairs",
      "facing": "east",
      "wall": "west"
    }
  ],
  "hero_props": [
    {
      "id": "TITANIUM_FLASK",
      "prompt": "A brushed titanium pocket flask with a laser-engraved monogram.",
      "placement": {
        "type": "surface",
        "zone": "table",
        "surface": "mahogany_top"
      },
      "role": "solving_clue",
      "clue": true
    }
  ],
  "lighting": {
    "key": "overhead_cool_fluorescent 5600K",
    "fill": "4500K",
    "contrast": "3:1"
  },
  "compatible_archetypes": ["restaurant_2p_table", "interior_standing_2p"]
}
```

---

## 7. Worked Example (NSS v0.2 Round-Trip)

### Source Screenplay (`example.nss.md`)

```fountain
Title: THE THERMAL SIGNATURE
Author: Screenwriter John
Draft date: 2026-07-24
Format: NoosphereScreenplay v0.2
Global Style: Cinematic

/*== CAST ==
@JULIAN
  dna: 30-something male executive, tailored dark suit, sleek platinum watch, cold condescending expression
  age: 30s
  voice: voices/JULIAN.wav

@MILLER
  dna: 50-something male detective, rumpled beige trench coat, tired eyes, disarming smile
  age: 50s
  voice: voices/MILLER.wav

== PROPS ==
$TITANIUM_FLASK: sleek dark matte-finish vacuum-insulated titanium tumbler
  placement: surface({table}, mahogany_top)

== ZONES ==
{table}
  posture: seated
  furniture: dark mahogany conference table with executive chairs
  facing: east

== SETS ==
#GLASS_CONFERENCE_ROOM
  slug: INT. GLASS CONFERENCE ROOM - NIGHT
  set_id: office_conference
  desc: sleek glass conference room at night
  size_m: [6, 4.5, 2.7]
  zones: {table}
==*/

#GLASS_CONFERENCE_ROOM

>> intro_tap | axis: JULIAN<->MILLER | a_side: east
  blocking:
    @JULIAN: {table} seated, checking_phone

@JULIAN sits at the {table}, checking his phone impatiently.
```

### Compiled Metadata Output (`compileFull`)

```json
{
  "characters": [
    {
      "id": "JULIAN",
      "dna_prompt": "30-something male executive...",
      "voice_ref_wav": "voices/JULIAN.wav"
    },
    {
      "id": "MILLER",
      "dna_prompt": "50-something male detective...",
      "voice_ref_wav": "voices/MILLER.wav"
    }
  ],
  "locations": [
    {
      "id": "INT. GLASS CONFERENCE ROOM - NIGHT",
      "location_prompt": "sleek glass conference room at night"
    }
  ],
  "props": [
    {
      "id": "TITANIUM_FLASK",
      "prompt": "sleek dark matte-finish vacuum-insulated titanium tumbler",
      "placement": {
        "type": "surface",
        "zone": "table",
        "surface": "mahogany_top"
      }
    }
  ],
  "zones": [
    {
      "id": "table",
      "posture": "seated",
      "furniture": "dark mahogany conference table with executive chairs",
      "facing": "east"
    }
  ],
  "scenes": [
    {
      "scene_id": "scene_01",
      "location_id": "INT. GLASS CONFERENCE ROOM - NIGHT",
      "set_id": "GLASS_CONFERENCE_ROOM",
      "line": 32,
      "beats": [
        {
          "beat_id": "intro_tap",
          "line": 34,
          "directives": { "axis": "JULIAN<->MILLER", "a_side": "east" },
          "blocking": [
            {
              "character": "JULIAN",
              "start_zone": "table",
              "posture": "seated",
              "action": "checking_phone"
            }
          ],
          "action_blocks": [
            "@JULIAN sits at the {table}, checking his phone impatiently."
          ],
          "dialogue": [],
          "characters": ["JULIAN"],
          "props": [],
          "zones": ["table"],
          "axis_of_action": {
            "actor_a": "JULIAN",
            "actor_b": "MILLER",
            "side_for_coverage": "east"
          }
        }
      ]
    }
  ]
}
```
