# Screenplay v0.1 — Grammar Specification

A human-authored screenplay format that extends Fountain with an explicit,
machine-resolvable entity layer. Designed to feed a generative video pipeline
(metadata catalog → movie sequence → reference image → video) without an
inference step guessing at characters, props, sets, or staging.

**Design contract for v0.1**
- **Human-authored.** Raw sigils are typed by the writer. Ergonomics matter.
- **Strict render gate.** A script does not compile to render-ready output
  until every referenced entity resolves. Undefined references are errors.
- **Draft escape hatch.** Incomplete work is marked explicitly (`?`), so
  "unfinished" is a visible, intentional state — not an accidental wall.
- **Fountain-degrading.** A vanilla Fountain renderer ignores the new layer
  (it lives in boneyard blocks and uses existing sigils) and still prints a PDF.

---

## 1. Sigils (the whole grammar in one table)

| Sigil | Means | Example | Mandatory? |
|-------|-------|---------|------------|
| `@NAME` | Character reference | `@LEO leans on the counter.` | Yes, for any character |
| `$NAME` | Prop reference | `She sets down a $COFFEE_CUP.` | Yes, for any hero prop |
| `#NAME` | Set reference (scene heading) | `#NEON_MART` | Yes, opens every scene |
| `{name}` | Named zone / anchor within a set | `crosses to the {coffee_station}` | No (Tier 3) |
| `>>` | Beat boundary (staging unit) | `>> entry` | No (Tier 3) |
| `?` | Stub marker — "defined later, allow draft" | `@DETECTIVE?` | n/a (draft only) |

Names are `[A-Z][A-Z0-9_]*` — uppercase, underscore-separated. This is
deliberately the same shape as Fountain's forced-character convention, so
`@LEO` is already legal Fountain.

Only `@`, `$`, `#` are mandatory syntax. Everything else is optional control
the writer reaches for when it matters.

---

## 2. Document structure

```
<title page>          ← Fountain key:value, plus Format: / Global Style:
<declaration block>   ← /*== ... ==*/  (Fountain boneyard; invisible to PDF)
<body>                ← Fountain prose, annotated with sigils
```

### 2.1 Title page

Standard Fountain keys, plus two reserved keys:

```
Title: THE LATE SHIFT
Author: Screenwriter John
Draft date: 2026-06-14
Format: NoosphereScreenplay v0.1
Global Style: Cinematic
```

`Format:` triggers strict parsing. Without it, the parser treats the file as
plain Fountain and skips the strict gate (graceful fallback for legacy scripts).

### 2.2 Declaration block

Wrapped in `/*==` and `==*/` so Fountain hides it. Three sub-sections, each
opened by `== SECTION ==`. All three are optional *as blocks* — but strict mode
requires that every entity used in the body is defined somewhere (here or
inline; see §4).

```
/*== CAST ==
@LEO
  age: 20s
  dna: 20-something male convenience-store clerk, uniform vest over a
       casual shirt, nametag pinned crookedly, neutral expression
  voice: voices/LEO.wav

@SARAH
  age: 30s
  dna: 30-something female, classic trench coat over casual clothing,
       neutral expression, tidy features
  voice: voices/SARAH.wav

== PROPS ==
$COFFEE_CUP:  generic disposable convenience-store coffee cup
$DOLLAR_BILL: heavily crumpled US one-dollar bill
$PENNY_JAR:   small clear plastic take-a-penny jar with a few copper coins
$LOOSE_CHANGE: handful of sticky loose coins

== SETS ==
#NEON_MART
  slug: INT. NEON MART - NIGHT
  set_id: convenience_store
  size_m: [10, 8, 2.7]
  desc: standard convenience store at night, bright fluorescent ceiling
        lights, checkout counter w/ register, coffee station, snack aisles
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

**Field rules**
- Props use a compact one-line form `$NAME: description`.
- Characters and sets use indented `key: value` blocks (2-space indent;
  continuation lines align under the value).
- Required fields per entity type (strict mode):
  - **Character:** `dna`. (`age`, `voice` optional but recommended.)
  - **Prop:** the description string.
  - **Set:** `slug`, `set_id`, `desc`. (`size_m`, `walls`, `lighting`,
    `zones` optional; missing `walls`/`lighting` fall back to pipeline
    defaults.)

---

## 3. Body annotation

### 3.1 Scene headings

A scene opens with a `#SET` reference on its own line:

```
#NEON_MART
```

The compiler expands this to the Fountain slug from the declaration
(`INT. NEON MART - NIGHT`) so the printed screenplay reads normally, and binds
the scene to `set_id: convenience_store` for the pipeline.

### 3.2 Entity references in action

Type sigils inline. First reference and every later reference look identical:

```
The fluorescent lights hum. @LEO leans heavily against the {counter}.
@SARAH steps inside, rain-soaked. She sets down a $COFFEE_CUP; a
$DOLLAR_BILL follows.
```

Every `@`/`$`/`#`/`{}` token is resolved against the declaration tables.
Unresolved → error (§5).

### 3.3 Dialogue

Unchanged from Fountain. Character cue is the bare name (no `@` needed on the
cue line — the cue position already identifies it):

```
LEO
That's a dollar fifty, ma'am.

SARAH
(staring blankly)
The sign outside says "Coffee, any size, $1.00."
```

The cue `LEO` must match a declared `@LEO`. A cue with no matching declaration
is an error in strict mode.

### 3.4 Beats (optional staging units)

A `>>` line starts a new beat. Bare `>>` means "new staging unit, infer the
rest." Add pipe-delimited directives only where you care:

```
>> entry | axis: LEO<->SARAH | a_side: east
The bell JINGLES. @SARAH steps inside.

>> coffee
@SARAH crosses to the {coffee_station}, pumps a $COFFEE_CUP full.

>> at_counter
She sets the $COFFEE_CUP down. A $DOLLAR_BILL follows.
```

Supported beat directives (all optional):
- `axis: A<->B` — axis of action (drives 180° enforcement)
- `a_side: <dir>` — coverage side
- label after `>>` (e.g. `entry`) — names the beat; auto-numbered if omitted

If no `>>` markers appear at all, the whole scene is one beat and your existing
beat-inference runs. Beats are purely additive control.

---

## 4. Inline definition (drafting affordance)

To avoid forcing a trip to the declaration block mid-sentence, an entity may be
**defined at first mention** by appending a brace description:

```
She sets down a $COFFEE_CUP{generic disposable convenience-store cup}.
```

The compiler hoists this into the catalog. Later mentions are bare
(`$COFFEE_CUP`). Defining the same ID twice with different descriptions is an
error (ambiguous identity). This lets a writer draft linearly and let the
catalog assemble itself, then optionally refactor definitions up into the
declaration block later.

---

## 5. Strict render gate

Compilation has two outcomes: **render-ready** or **blocked**. It is blocked if
any of these fire:

| Error | Trigger |
|-------|---------|
| `E001 undefined-character` | `@X` or a dialogue cue `X` with no CAST entry |
| `E002 undefined-prop` | `$X` with no PROPS entry and no inline definition |
| `E003 undefined-set` | `#X` with no SETS entry |
| `E004 undefined-zone` | `{x}` not listed in the current set's `zones` |
| `E005 missing-required-field` | declared entity missing a required field (§2.2) |
| `E006 duplicate-definition` | same ID defined twice with conflicting bodies |
| `E007 unresolved-stub` | a `?` stub remains at render time (§6) |
| `E008 axis-actor-undefined` | `>> | axis: A<->B` references an undeclared character |

Every error names the entity, the line, and a fix hint, e.g.:

```
E002 undefined-prop  scene 1, line 14
  $PENNY_JAR is used but never defined.
  Fix: add `$PENNY_JAR: <description>` to the PROPS block,
       define it inline as `$PENNY_JAR{...}` at first mention,
       or mark it `$PENNY_JAR?` to defer (draft only).
```

Warnings (non-blocking) cover quality issues that still render: a declared
entity that's never referenced, a beat with an axis but no coverage side, a set
whose `walls` don't name all four directions.

---

## 6. The `?` stub (draft escape hatch)

Strict mode would make half-finished scripts uncompilable, which is hostile
during drafting. The `?` suffix marks an entity as *knowingly incomplete*:

```
@DETECTIVE? enters and flashes a $BADGE?.
```

A stubbed entity:
- **passes** the linter in `--draft` mode (auto-generates a placeholder DNA/desc
  so reference images can still be roughed out),
- **blocks** in `--render` mode with `E007 unresolved-stub`, listing every `?`
  still outstanding.

This keeps the render gate strict (nothing ships under-defined) while making the
*authoring* loop survivable. A writer always knows exactly what's left to define:
grep for `?`.

---

## 7. Worked example → catalog mapping

This body…

```
#NEON_MART

>> at_counter | axis: LEO<->SARAH | a_side: east
She sets the $COFFEE_CUP down. A $DOLLAR_BILL follows.

LEO
That's a dollar fifty, ma'am.
```

…compiles (deterministically, no inference) to the catalog shape your pipeline
already consumes:

```json
{
  "locations": [
    { "id": "INT. NEON MART - NIGHT", "set_id": "convenience_store",
      "location_prompt": "<from #NEON_MART.desc>" }
  ],
  "props": [
    { "id": "COFFEE_CUP",  "prompt": "<from $COFFEE_CUP>" },
    { "id": "DOLLAR_BILL", "prompt": "<from $DOLLAR_BILL>" }
  ],
  "characters": [
    { "id": "LEO",   "dna_prompt": "<from @LEO.dna>",   "voice_ref_wav": "voices/LEO.wav" }
  ],
  "scenes": [
    { "location_id": "INT. NEON MART - NIGHT",
      "beats": [
        { "beat_id": "at_counter",
          "axis_of_action": { "actor_a": "LEO", "actor_b": "SARAH", "side": "east" },
          "hand_props": ["COFFEE_CUP", "DOLLAR_BILL"],
          "dialogue": [ { "speaker": "LEO", "text": "That's a dollar fifty, ma'am." } ] }
      ] }
  ]
}
```

Camera coverage, lens choice, shot lists, yaw angles — **not** in this format.
Those stay derived in `movie_sequence.json`, generated downstream. The
screenplay declares *what exists and how it's staged*; the compiler decides
*how it's shot*.

---

## 8. Reserved for later versions (explicitly out of scope for v0.1)

- Wardrobe state changes across scenes (LEO's vest in sc.1 vs. sc.4).
- Prop state machines (`$DOLLAR_BILL` crumpled → flattened).
- Multi-scene continuity links / character arcs.
- Per-scene lighting overrides inheriting from a global lighting bible.
- Dual dialogue carets, lyrics, transitions — inherited from Fountain as-is,
  no new semantics in v0.1.
