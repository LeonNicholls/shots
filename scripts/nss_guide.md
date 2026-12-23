# Noosphere Screenplay Syntax (NSS) v0.2 — User Guide

Noosphere Screenplay Syntax (NSS) is an extension of the Fountain screenplay format that introduces an explicit, machine-resolvable entity layer. It allows writers to define characters, props, zones, sets, and staging directly within the screenplay text. The compilation pipeline parses these annotations deterministically to drive the 3D rendering and video generation pipeline without relying on speculative AI inference to guess staging or character details.

---

## 1. Syntax & Sigils

NSS uses specific punctuation marks (sigils) to identify and bind entities. 

| Sigil    | Meaning             | Example                           | Strict Mode Rule                                                     |
| :------- | :------------------ | :-------------------------------- | :------------------------------------------------------------------- |
| `@NAME`  | Character Reference | `@LEO leans on the counter.`      | Must match a character declared in the `CAST` block.                 |
| `$NAME`  | Prop Reference      | `She sets down a $COFFEE_CUP.`    | Must match a prop declared in the `PROPS` block or defined inline.   |
| `#NAME`  | Set Reference       | `#NEON_MART`                      | Must match a set declared in the `SETS` block. Opens a new scene.    |
| `{name}` | Named Zone / Anchor | `crosses to the {coffee_station}` | Must match a zone defined in `ZONES` or the active set's `zones`.    |
| `>>`     | Beat Boundary       | `>> entry \| axis: LEO<->SARAH`   | Defines a staging unit. Supports optional camera/staging directives. |
| `blocking:`| Beat Blocking Sub-block | `@LEO: {counter} standing`    | Explicitly binds character zone, posture, and transition per beat.  |
| `?`      | Draft Stub Marker   | `@DETECTIVE? enters.`             | Allows parsing to pass in draft mode without full definitions.       |

*Note: Entity names (`NAME`) must be uppercase and underscore-separated: `[A-Z][A-Z0-9_]*`. Zone names are lower_snake_case: `[a-z][a-z0-9_]*`.*

---

## 2. Document Anatomy

An NSS document (`.nss.md`) consists of three main parts:
1. **Title Page**: Document metadata.
2. **Declaration Block**: Entity definitions hidden inside a Fountain comment block.
3. **Screenplay Body**: Screenplay action and dialogue annotated with sigils.

### 2.1 Title Page
Standard Fountain key-value pairs, plus two reserved keys that trigger strict parsing and global styling:

```text
Title: THE LATE SHIFT
Author: Screenwriter John
Draft date: 2026-06-14
Format: NoosphereScreenplay v0.2
Global Style: Cinematic
```

*Note: The `Format: NoosphereScreenplay v0.2` key triggers strict compilation, linter validation, and v0.2 blocking checks.*

### 2.2 Declaration Block
To maintain backward compatibility with standard screenplay software, all entity declarations are placed inside a Fountain "boneyard" comment block (`/*== ... ==*/`). The block is divided into four sections:

```text
/*== CAST ==
@LEO
  dna: 20-something male convenience-store clerk, uniform vest over a
       casual shirt, nametag pinned crookedly, neutral expression
  sex: male
  age: 20s
  voice: voices/LEO.wav
  wardrobe_default: crooked nametag on convenience store vest, tired retail attire

@SARAH
  dna: 30-something female, classic trench coat over casual clothing,
       neutral expression, tidy features
  sex: female
  age: 30s
  voice: voices/SARAH.wav
  wardrobe_default: rain-soaked trench coat

== PROPS ==
$COFFEE_CUP: generic disposable convenience-store coffee cup
  placement: surface({counter}, mahogany_top)
$DOLLAR_BILL: heavily crumpled US one-dollar bill
  placement: held(@SARAH)
$PENNY_JAR: small clear plastic take-a-penny jar with a few copper coins
  placement: surface({counter})

== ZONES ==
{counter}
  posture: standing
  furniture: checkout counter with cash register
  facing: east
  wall: west

{coffee_station}
  posture: standing
  furniture: coffee maker station
  facing: north
  wall: west

{door}
  posture: standing
  furniture: entrance glass door
  facing: east
  wall: south
  role: entrance

== SETS ==
#NEON_MART
  slug: INT. NEON MART - NIGHT
  set_id: convenience_store
  desc: standard convenience store at night, bright fluorescent ceiling lights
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

#### Required Fields
*   **Characters**: Must include a `dna` description. `age`, `voice`, and `wardrobe_default` are optional.
*   **Props**: Must include a description string. Supports optional `placement:` (`surface`, `floor`, `held`, `wall`).
*   **Zones**: Must include `posture` (`standing`, `seated`, `leaning`, `lying`, `crouching`) and `furniture` description.
*   **Sets**: Must include `slug` (scene heading), `set_id` (matching 3D catalog), and `desc` (visual description).

#### Optional Coverage Requirements (`== COVERAGE ==`)
When the story brief demands specific camera coverage, the declaration block may contain a `== COVERAGE ==` section (`subject`, `min_shots`, `shot_sizes`, `heights`, `orientations`). The shot-list generator treats it as hard constraints. Scene-body camera calls should give the subject enough distinct moments (sizes, heights, profile / three-quarter-back angles) for those requirements to be met.

---

## 3. Screenplay Body & Advanced Formatting

### 3.1 Scene Headings
Scenes are opened using a `#SET_NAME` reference on a line by itself:

```text
#NEON_MART
```
The compiler automatically expands this token to the defined Fountain slug (e.g., `INT. NEON MART - NIGHT`) for standard screenplay printing, while binding the scene layout to the correct 3D set asset.

### 3.2 Dialogue Cues
Dialogue blocks are written in standard Fountain format. Character names on the cue lines do not require the `@` sigil, but they must match a character declared in the `CAST` block:

```text
LEO
That's a dollar fifty, ma'am.
```

> **Important:** Do NOT use `$NAME` prop sigils inside spoken dialogue text. Dialogue is spoken aloud by TTS; use natural language instead (e.g. "the flask" not `$TITANIUM_FLASK`). Prop sigils in dialogue will produce a `W005 sigil-in-dialogue` linter warning.


### 3.3 Inline Definitions
Writers can define props on-the-fly during action lines by appending a description in braces. This hoists the definition into the compiler automatically and avoids breaking the writing flow:

```text
She sets the $COFFEE_CUP{generic disposable paper cup} down on the counter.
```
Subsequent mentions of the prop should omit the braces (e.g., `$COFFEE_CUP`). Defining the same ID twice with different descriptions will trigger a compilation error.

### 3.4 Staging Beats & Blocking
A beat is a staging and camera control unit. A beat is declared using the `>>` marker at the beginning of a line, optionally followed by pipe-delimited directives and an indented `blocking:` sub-block:

```text
>> at_counter | axis: LEO<->SARAH | a_side: east
  blocking:
    @LEO: {counter} standing, leaning
    @SARAH: {door} -> {counter} standing, entering

She sets the $COFFEE_CUP down on the {counter}.
```

#### Supported Directives & Sub-blocks
*   **Label**: The name of the beat (e.g. `at_counter`). If omitted, beats are auto-numbered.
*   **`axis`**: Establishes the spatial axis of action between two actors (e.g., `axis: LEO<->SARAH`), enabling strict camera-matcher 180-degree rule enforcement.
*   **`a_side`**: Specifies which cardinal direction the camera coverage should shoot from (e.g., `a_side: east`).
*   **`blocking:`**: Indented sub-block listing `@CHAR: {start_zone} [-> {end_zone}] posture[, action]`. Explicitly drives 3D actor placement.

---

## 4. Draft Stubs (`?` Escape Hatch)

To prevent incomplete drafts from blocking compilation during writing, authors can append a `?` stub suffix to undeclared characters or props:

```text
@DETECTIVE? enters and flashes a $BADGE?.
```

NSS handles stubs differently depending on the pipeline mode:
*   **Draft Mode (`--draft`)**: The linter allows stubbed entities to pass, automatically generating placeholder DNA and asset descriptions so storyboards can still be generated for previewing.
*   **Render Mode (Strict)**: The compiler blocks compilation and outputs an `E007 unresolved-stub` error listing all outstanding stubs that must be resolved before final production.

---

## 5. Linter Errors & Warnings

The strict render gate checks scripts for consistency and correctness. If an error is found, compilation is blocked.

### 5.1 Block Error Codes (Render-Blocking)
*   **`E001 undefined-character`**: A character reference `@X` or dialogue cue `X` has no matching entry in the `CAST` block.
*   **`E002 undefined-prop`**: A prop reference `$X` is used without being declared in `PROPS` or defined inline.
*   **`E003 undefined-set`**: A set reference `#X` is used without being declared in `SETS`.
*   **`E004 undefined-zone`**: A zone reference `{x}` is not listed in `ZONES` or the active set's `zones` field.
*   **`E005 missing-required-field`**: A declared entity is missing a required field (e.g., character missing `dna`, zone missing `posture`).
*   **`E006 duplicate-definition`**: An entity ID is defined multiple times with conflicting descriptions.
*   **`E007 unresolved-stub`**: An active `?` stub remains in strict render mode.
*   **`E008 axis-actor-undefined`**: A beat `axis` directive or `blocking:` line references an undeclared character.
*   **`E009 unknown-field`**: An unrecognized configuration field is present in the declaration block.
*   **`E010 unknown-set-id`**: A set's `set_id` does not match any standing set in the physical asset registry.
*   **`E011 invalid-value`**: A field value fails validation (e.g., posture not standing/seated/leaning/lying/crouching).

### 5.2 Warning Codes (Non-Blocking)
*   **`W001 unused-entity`**: An entity is declared in the block but never referenced in the screenplay body.
*   **`W002 incomplete-walls`**: A set declaration does not define all four wall directions.
*   **`W003 axis-without-side`**: A beat establishes an `axis` of action but does not specify a coverage `a_side`.
*   **`W004 missing-voice`**: A character is declared without a `voice` filepath (will fall back to a generic voice).
*   **`W005 sigil-in-dialogue`**: A `$PROP` sigil is used directly inside spoken dialogue text.
*   **`W006 unused-zone`**: A zone declared in `== ZONES ==` is never referenced in the screenplay body.
*   **`W007 axis-without-blocking`**: A beat establishes an axis in `v0.2` without an explicit `blocking:` sub-block.

---

## 6. CLI Commands & Usage

The project provides direct command-line utilities to lint, compile, and render NSS screenplays.

### 6.1 Linting a Screenplay
Verify that a script is structurally correct and matches the asset registry:

```bash
# Strict Mode (Linter fails on ? stubs)
npx tsx scripts/generator/cli.ts lint scripts/store_golden.nss.md --registry blender/standing_sets_catalog.json

# Draft Mode (Linter allows ? stubs to pass)
npx tsx scripts/generator/cli.ts lint scripts/store_golden.nss.md --draft
```

### 6.2 Compiling Screenplay to Metadata & 3D Set Specs
Compile the screenplay text into parsed JSON metadata or export a Project Overlord 3D set specification:

```bash
# Authored metadata layer
npx tsx scripts/generator/cli.ts compile scripts/store_golden.nss.md -o scripts/store_metadata.json

# Project Overlord 3D set spec
npx tsx scripts/generator/cli.ts compile-set-spec scripts/store_golden.nss.md -o set_spec.json
```

### 6.3 Generating a Video Storyboard
Generate and compile a complete 3D viewport storyboard video with character staging, camera validation, culling, and text-to-speech dialogue tracks:

```bash
npx tsx src/cli.ts generate -i scripts/store_golden.nss.md --mode storyboard --mannequin-edit --video-type micro-drama
```
The output storyboard video will be saved directly in the `output/storyboards/<run-id>/storyboard.mp4` directory.

