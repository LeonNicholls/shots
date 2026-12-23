# Screenplay v0.1 — Declaration Field Schema

The fixed schema the linter validates declaration blocks against. Every field is
listed with type, requiredness, validation rule, and downstream destination.

**Closed-world rule.** In strict mode, any field name not in this schema is an
error (`E009 unknown-field`), not a silently-passed extra. This catches typos
(`dna_prmopt`) and stops the format drifting into an undocumented bag of keys.
New fields require a schema version bump.

**Type vocabulary**
- `string` — single line of text.
- `text` — multi-line; continuation lines align under the value (see spec §2.2).
- `enum[...]` — one of a fixed set.
- `int`, `float`
- `vec3` — `[x, y, z]` of floats.
- `path` — relative file path; linter checks shape, not existence (a `--strict-fs`
  flag can check existence at render).
- `id` — an entity name matching `[A-Z][A-Z0-9_]*`.
- `list<T>` — comma-separated Ts on one line.

---

## 1. CAST — `@CHARACTER`

| Field | Type | Required | Validation | → Destination |
|-------|------|----------|------------|---------------|
| `dna` | text | **yes** | non-empty; ≥ 10 chars | `characters[].dna_prompt` |
| `age` | string | no | free text (`20s`, `30s`, `40`) | merged into dna_prompt context |
| `voice` | path | no | ends `.wav`/`.mp3`; warn if absent | `characters[].voice_ref_wav` |
| `wardrobe_default` | string | no | free text | default `wardrobe` in scene cast/blocking |

**Notes**
- `dna` is the only hard requirement. Missing → `E005`.
- `wardrobe_default` seeds the per-scene wardrobe (e.g. SARAH's "rain-soaked
  trench coat"); a scene can override it (reserved for v0.2 — see spec §8).
- Cue lines in body must match a declared `@id`; otherwise `E001`.

---

## 2. PROPS — `$PROP`

Compact one-line form: `$NAME: description`. The description **is** the value.

| Field | Type | Required | Validation | → Destination |
|-------|------|----------|------------|---------------|
| *(description)* | text | **yes** | non-empty; ≥ 5 chars | `props[].prompt` |

That's the whole prop schema in v0.1. A prop is an ID + a generation prompt.
Inline definition `$NAME{description}` (spec §4) populates the same field.

The pipeline derives `props[].reference_path` itself; it is **not** authored
here. Authoring output paths in the screenplay would couple the writing format
to the render filesystem — kept out by design.

---

## 3. SETS — `#SET`

| Field | Type | Required | Validation | → Destination |
|-------|------|----------|------------|---------------|
| `slug` | string | **yes** | matches Fountain heading grammar (`INT.`/`EXT.`/`EST.`/`INT./EXT.`/`I/E.` + ` - ` + time) | `locations[].id`; printed scene heading |
| `set_id` | string | **yes** | `[a-z][a-z0-9_]*`; must exist in standing-set registry | `locations[].set_id`; `_standingSetId` |
| `desc` | text | **yes** | non-empty; ≥ 10 chars | `locations[].location_prompt` |
| `size_m` | vec3 | no | each > 0; warn if any > 50 | `scene_bible.room_size_m` |
| `zones` | list<id-lower> | no | each `{name}` used in body must appear here (`E004`) | blocking anchors |
| `walls` | block (§3.1) | no | keys ⊆ {north,south,east,west}; missing → default fill + warn | `scene_bible.wall_anchors` |
| `lighting` | block (§3.2) | no | sub-fields per §3.2 | `scene_bible.lighting` |

`set_id` validating against your standing-set registry is the high-value check
here: it's what stops a `#NEON_MART` pointing at a `convenience_store` set that
the builder doesn't actually have. This is `E010 unknown-set-id`.

### 3.1 `walls` sub-block

```
walls:
  south: storefront glass + door
  north: cooler wall / shelving
  east:  shelving
  west:  coffee station
```

| Key | Type | Required | Notes |
|-----|------|----------|-------|
| `north` `south` `east` `west` | string | none individually | any subset; absent walls get pipeline default + non-blocking warn |

### 3.2 `lighting` sub-block

| Field | Type | Required | Validation | → Destination |
|-------|------|----------|------------|---------------|
| `key` | string | no | free text; may carry a Kelvin token (`... 5600K`) | `lighting.key_direction` (+ parsed `key_kelvin`) |
| `fill` | string | no | Kelvin token | `lighting.fill_kelvin` |
| `contrast` | string | no | `N:M` shape | `lighting.contrast_ratio` |
| `palette` | string | no | free text | `lighting.palette` |
| `film` | string | no | free text | `lighting.film_emulation` |

If the whole `lighting` block is omitted, the scene inherits the pipeline's
global lighting default (non-blocking).

---

## 4. Beat directives (body, not declaration — schema'd here for completeness)

`>>` lines carry optional pipe directives. These aren't declaration fields but
the linter validates them against the same closed-world rule.

| Directive | Type | Validation | → Destination |
|-----------|------|------------|---------------|
| *(label)* | string | `[a-z0-9_]*`; auto-numbered if omitted | `beats[].beat_id` |
| `axis` | `ID<->ID` | both IDs declared in CAST (`E008`) | `axis_of_action.actor_a/_b` |
| `a_side` | enum[north,south,east,west] | — | `axis_of_action.side` |

Unknown directive key → `E009 unknown-field`.

---

## 5. Complete error code reference (schema-related)

Extends the spec §5 table:

| Code | Meaning |
|------|---------|
| `E005` | declared entity missing a required field |
| `E009` | unknown field / directive key (closed-world violation) |
| `E010` | `set_id` not found in standing-set registry |
| `E011` | field value fails type validation (e.g. `size_m` not vec3, bad slug) |

Example:

```
E011 invalid-value  CAST @LEO, line 6
  Field `dna` is 4 chars; minimum is 10.
  A usable DNA prompt needs enough detail to drive a reference image.

E010 unknown-set-id  SETS #NEON_MART, line 21
  set_id "convenience_stor" not in registry.
  Did you mean "convenience_store"?
```

---

## 6. Canonical declaration, fully populated

The store scene's declaration block, every field this schema defines, as the
golden reference for the linter's fixtures:

```
/*== CAST ==
@LEO
  dna: 20-something male convenience-store clerk, uniform vest over a
       casual shirt, nametag pinned crookedly, neutral expression
  age: 20s
  voice: voices/LEO.wav
  wardrobe_default: crooked nametag on convenience store vest, tired retail attire

@SARAH
  dna: 30-something female, classic trench coat over casual clothing,
       neutral expression, tidy features
  age: 30s
  voice: voices/SARAH.wav
  wardrobe_default: rain-soaked trench coat

== PROPS ==
$COFFEE_CUP:   generic disposable convenience-store coffee cup
$DOLLAR_BILL:  heavily crumpled US one-dollar bill
$PENNY_JAR:    small clear plastic take-a-penny jar with a few copper coins
$LOOSE_CHANGE: handful of sticky loose coins

== SETS ==
#NEON_MART
  slug: INT. NEON MART - NIGHT
  set_id: convenience_store
  desc: standard convenience store at night, bright fluorescent ceiling
        lights, checkout counter w/ register, coffee station, snack aisles
  size_m: [10, 8, 2.7]
  zones: {counter}, {coffee_station}, {door}
  walls:
    south: storefront glass + door
    north: cooler wall / shelving
    east:  shelving
    west:  coffee station
  lighting:
    key:      overhead_cool_fluorescent 5600K
    fill:     5000K
    contrast: 4:1
    palette:  neon green, cold white, clinical shadows
    film:     Fujifilm Superia 400
==*/
```

---

## 7. Schema as machine-readable contract

For the linter to load directly rather than hard-coding rules. JSON form:

```json
{
  "version": "0.1",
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
        "prompt": { "type": "text", "required": true, "min_len": 5 }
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
    "axis":   { "type": "axis_pair", "validator": "cast_members" },
    "a_side": { "type": "enum", "values": ["north","south","east","west"] }
  }
}
```

This JSON **is** the linter's ruleset. Adding a field = editing this file +
bumping `version`. No parser changes for new fields of existing types — only
new *types* (`vec3`, `block`, etc.) need code.
