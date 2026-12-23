# Screenplay v0.2 — Declaration Field Schema

The fixed schema the linter validates declaration blocks against in Noosphere Screenplay Syntax (NSS v0.2). Every field is listed with type, requiredness, validation rule, and downstream destination.

**Closed-world rule.** In strict mode, any field name not in this schema is an error (`E009 unknown-field`), not a silently-passed extra. This catches typos (`dna_prmopt`, `postuer`) and stops the format drifting into an undocumented bag of keys.

**Type vocabulary**
- `string` — single line of text.
- `text` — multi-line; continuation lines align under the value.
- `enum[...]` — one of a fixed set.
- `int`, `float`
- `vec3` — `[x, y, z]` of floats in meters.
- `path` — relative file path (e.g. `voices/LEO.wav`).
- `id` — an entity name matching `[A-Z][A-Z0-9_]*`.
- `id-lower` — a zone name matching `[a-z][a-z0-9_]*`.
- `list<T>` — comma-separated Ts on one line.

---

## 1. CAST — `@CHARACTER`

| Field | Type | Required | Validation | → Destination |
|-------|------|----------|------------|---------------|
| `dna` | text | **yes** | non-empty; ≥ 10 chars | `characters[].dna_prompt` |
| `sex` | string | no | free text (`male`, `female`) | `characters[].sex` |
| `age` | string | no | free text (`20s`, `30s`, `40`) | `characters[].age` |
| `voice` | path | no | ends `.wav`/`.mp3`; warn if absent | `characters[].voice_ref_wav` |
| `voice_profile` | text | no | free text (timbre, pace, delivery) | `characters[].voice_profile` |
| `wardrobe_default` | string | no | free text | default `wardrobe` in scene cast/blocking |
| `engine` | text | no | psychological drive / objective | `characters[].engine` |
| `tics` | text | no | physical habits with triggers | `characters[].tics` |
| `mask_crack` | text | no | conditional transformation clause (`However, when X...`) | `characters[].mask_crack` |
| `gait` | string | no | walking style / biomechanics name and rhythm | `characters[].gait` |
| `business_default` | text | no | preferred physical task/activity | `characters[].business_default` |
| `softening_target` | string | no | entity/thing for which face softens | `characters[].softening_target` |

**Notes**
- `dna` is the only hard requirement for character declarations. Missing → `E005`.
- Cue lines in body must match a declared `@id`; otherwise `E001`.
- When acting fields are supplied, the compiler synthesizes a unified `characters[].acting_profile` for downstream generative video prompt optimization.

---

## 2. PROPS — `$PROP`

In NSS v0.2, props support both single-line form `$NAME: description` and multi-line form with an optional `placement:` classification.

| Field | Type | Required | Validation | → Destination |
|-------|------|----------|------------|---------------|
| `prompt` / *(description)* | text | **yes** | non-empty; ≥ 5 chars | `props[].prompt` |
| `placement` | block (§2.1) | no | sub-fields per §2.1 | `props[].placement` |

### 2.1 `placement` sub-field

```fountain
$TITANIUM_FLASK: sleek dark matte-finish vacuum-insulated titanium tumbler
  placement: surface({table}, mahogany_top)
```

| Placement Function | Signature | Validation | → Destination |
|--------------------|-----------|------------|---------------|
| `surface` | `surface({zone_id}[, surface_name])` | `{zone_id}` declared in ZONES/SETS (`E004`) | `{ type: "surface", zone, surface }` |
| `floor` | `floor({zone_id})` | `{zone_id}` declared in ZONES/SETS (`E004`) | `{ type: "floor", zone }` |
| `held` | `held(@CHARACTER)` | `@CHARACTER` declared in CAST (`E001`) | `{ type: "held", character }` |
| `wall` | `wall({zone_id}[, direction])` | `{zone_id}` declared in ZONES/SETS (`E004`) | `{ type: "wall", zone, surface }` |

---

## 3. ZONES — `{zone}`

A new declaration section in NSS v0.2 defining physical action zones and furniture anchors within a 3D set environment.

```fountain
== ZONES ==
{table}
  posture: seated
  furniture: dark mahogany conference table with executive chairs
  facing: east
  wall: west
```

| Field | Type | Required | Validation | → Destination |
|-------|------|----------|------------|---------------|
| `posture` | enum[standing, seated, leaning, lying, crouching] | **yes** | must be a valid posture enum (`E011` / `E005`) | `zones[].posture`; seeds actor posture |
| `furniture` | text | **yes** | non-empty; ≥ 3 chars (`E005`) | `zones[].furniture`; 3D asset matching |
| `facing` | enum[north, south, east, west] | no | cardinal direction | `zones[].facing` |
| `wall` | enum[north, south, east, west] | no | cardinal wall placement | `zones[].wall` |
| `role` | string | no | role hint (`entrance`, `primary_seating`) | `zones[].role` |

---

## 4. SETS — `#SET`

| Field | Type | Required | Validation | → Destination |
|-------|------|----------|------------|---------------|
| `slug` | string | **yes** | matches Fountain heading grammar | `locations[].id`; scene heading |
| `set_id` | string | **yes** | `[a-z][a-z0-9_]*`; must exist in catalog | `locations[].set_id` |
| `desc` | text | **yes** | non-empty; ≥ 10 chars | `locations[].location_prompt` |
| `size_m` | vec3 | no | each > 0 | `scene_bible.room_size_m` |
| `zones` | list<id-lower> | no | shorthand zone list | `scene_bible.zones` |
| `walls` | block (§4.1) | no | keys ⊆ {north,south,east,west} | `scene_bible.wall_anchors` |
| `lighting` | block (§4.2) | no | sub-fields per §4.2 | `scene_bible.lighting` |

### 4.3 COVERAGE — `== COVERAGE ==` (optional, single block)

| Field | Type | Required | Validation | → Destination |
|-------|------|----------|------------|---------------|
| `subject` | `@CHARACTER` | no | must be declared in CAST (E001) | `coverage.subject` (sigil stripped) |
| `min_shots` | integer | no | positive integer (E011) | `coverage.min_shots` |
| `shot_sizes` | list | no | ⊆ {EWS, WS, MWS, MS, MCU, CU, ECU, OTS, POV, INSERT} (E011) | `coverage.shot_sizes` |
| `heights` | list | no | ⊆ {eye_level, low, high, overhead, dutch} (E011) | `coverage.heights` |
| `orientations` | list | no | ⊆ {frontal, three_quarter_front, profile, three_quarter_back, back} (E011) | `coverage.orientations` |

Unknown keys raise E009.

---

## 5. Beat Directives & Blocking

`>>` lines carry pipe directives and optional indented `blocking:` sub-blocks.

| Directive / Sub-block | Type | Validation | → Destination |
|-----------------------|------|------------|---------------|
| *(label)* | string | `[a-z0-9_]*` | `beats[].beat_id` |
| `axis` | `ID<->ID` | both IDs declared in CAST (`E008`) | `axis_of_action.actor_a/_b` |
| `a_side` | enum[north,south,east,west] | cardinal direction | `axis_of_action.side` |
| `blocking:` | sub-block (§5.1) | sub-items per §5.1 | `beats[].blocking` |

### 5.1 `blocking:` sub-block items

```fountain
>> disarming_entry | axis: JULIAN<->MILLER | a_side: east
  blocking:
    @JULIAN: {table} seated, listening
    @MILLER: {glass_door} -> {table} standing, entering
```

| Item Component | Type | Validation | Notes |
|----------------|------|------------|-------|
| `@CHARACTER` | id | `@CHARACTER` declared in CAST (`E008`) | Active character in beat |
| `{start_zone}` | id-lower | `{start_zone}` declared in ZONES/SETS (`E004`) | Starting zone anchor |
| `-> {end_zone}` | id-lower | (Optional) `{end_zone}` declared (`E004`) | Movement destination zone |
| `posture` | enum[standing, seated, leaning, lying, crouching] | valid posture enum (`E011`) | Actor posture in beat |
| `action` | string | (Optional) freeform action note | Staging/acting hint |

---

## 6. Complete Error Code Reference

| Code | Meaning | Severity |
|------|---------|----------|
| `E001` | Character referenced but never declared in CAST | Error |
| `E002` | Prop referenced in body without definition | Error |
| `E003` | Set referenced in scene heading without declaration | Error |
| `E004` | Zone referenced in prose/props/blocking not declared | Error |
| `E005` | Declared entity missing required field (`dna`, `posture`, `furniture`, `slug`, `desc`) | Error |
| `E006` | Entity defined twice with conflicting bodies | Error |
| `E007` | Unresolved stub (`?`) remains at render time | Error |
| `E008` | Beat axis or blocking references undeclared character | Error |
| `E009` | Unknown field or directive key (closed-world violation) | Error |
| `E010` | `set_id` not found in standing-set registry | Error |
| `E011` | Field value fails type validation | Error |
| `W001` | Entity declared in block but never referenced in body | Warning |
| `W002` | Set declaration does not define all four wall directions | Warning |
| `W003` | Beat establishes an axis of action but omits `a_side` | Warning |
| `W004` | Character declared without a `voice` filepath | Warning |
| `W005` | Prop sigil (`$NAME`) used inside spoken dialogue text | Warning |
| `W006` | Zone declared in `== ZONES ==` but never referenced in body | Warning |
| `W007` | Beat establishes an axis of action in `v0.2` without `blocking:` | Warning |

---

## 7. Canonical Declaration, Fully Populated (NSS v0.2)

```fountain
/*== CAST ==
@JULIAN
  dna: 30-something male executive, tailored dark suit, sleek platinum watch, cold condescending expression
  age: 30s
  voice: voices/JULIAN.wav
  wardrobe_default: tailored dark suit, white dress shirt, silk tie

@MILLER
  dna: 50-something male detective, rumpled beige trench coat, tired eyes, disarming smile
  age: 50s
  voice: voices/MILLER.wav
  wardrobe_default: rumpled trench coat over wrinkled shirt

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

---

## 8. Machine-Readable Schema (v0.2 Contract)

```json
{
  "version": "0.2",
  "closed_world": true,
  "entities": {
    "character": {
      "sigil": "@",
      "fields": {
        "dna":              { "type": "text",   "required": true,  "min_len": 10 },
        "age":              { "type": "string", "required": false },
        "voice":            { "type": "path",   "required": false, "ext": [".wav", ".mp3"] },
        "wardrobe_default": { "type": "string", "required": false }
      }
    },
    "prop": {
      "sigil": "$",
      "inline_field": "prompt",
      "fields": {
        "prompt":    { "type": "text",  "required": true, "min_len": 5 },
        "placement": { "type": "block", "required": false, "fields": {
          "type":      { "type": "enum", "values": ["surface", "floor", "held", "wall"] },
          "zone":      { "type": "id_lower", "validator": "zone_lookup" },
          "surface":   { "type": "string" },
          "character": { "type": "id", "validator": "cast_lookup" }
        }}
      }
    },
    "zone": {
      "sigil": "{",
      "fields": {
        "posture":   { "type": "enum",   "required": true, "values": ["standing", "seated", "leaning", "lying", "crouching"] },
        "furniture": { "type": "text",   "required": true, "min_len": 3 },
        "facing":    { "type": "enum",   "required": false, "values": ["north", "south", "east", "west"] },
        "wall":      { "type": "enum",   "required": false, "values": ["north", "south", "east", "west"] },
        "role":      { "type": "string", "required": false }
      }
    },
    "set": {
      "sigil": "#",
      "fields": {
        "slug":     { "type": "string", "required": true,  "validator": "fountain_slug" },
        "set_id":   { "type": "string", "required": true,  "validator": "registry_lookup" },
        "desc":     { "type": "text",   "required": true,  "min_len": 10 },
        "size_m":   { "type": "vec3",   "required": false, "each_gt": 0 },
        "zones":    { "type": "list",   "required": false, "of": "id_lower" },
        "walls":    { "type": "block",  "required": false, "keys": ["north","south","east","west"], "value_type": "string" },
        "lighting": { "type": "block",  "required": false, "fields": {
          "key":      { "type": "string" },
          "fill":     { "type": "string" },
          "contrast": { "type": "string", "validator": "ratio" },
          "palette":  { "type": "string" },
          "film":     { "type": "string" }
        }}
      }
    }
  },
  "beat_directives": {
    "axis":     { "type": "axis_pair", "validator": "cast_members" },
    "a_side":   { "type": "enum", "values": ["north","south","east","west"] },
    "blocking": { "type": "subblock", "item_format": "@CHAR: {start_zone} [-> {end_zone}] posture[, action]" }
  }
}
```
