# Linter Test Fixtures — Expected Behavior Manifest

The test runner applies each `mutation` to `pass/store_golden.nss.md`, runs the
linter, and asserts the linter emits exactly the listed `expect` codes at the
given lines (and **no others**). The pass fixture must emit zero errors.

Format note: `.nss.md` = Screenplay source. Line numbers are relative
to the golden file unless the mutation shifts them.

---

## PASS

- **file:** `pass/store_golden.nss.md`
- **expect:** `[]` (zero errors, zero blocking warnings)
- **render_ready:** true

This is the load-bearing test. If golden ever fails, the linter is wrong, not
the fixture.

---

## FAIL — one mutation per code

### E001 undefined-character
- **mutation:** in `>> entry` action, change `@SARAH steps inside` → `@SAHRA steps inside`
- **expect:** `E001 @SAHRA` at the mutated line
- **note:** also fires if a dialogue *cue* `SARAH` has no `@SARAH` decl — add a
  second fixture `E001_cue` that deletes the `@SARAH` CAST entry and expects
  E001 on the dialogue cue line, not the action line.

### E002 undefined-prop
- **mutation:** delete the `$PENNY_JAR:` line from PROPS
- **expect:** `E002 $PENNY_JAR` at the body line `She taps the $PENNY_JAR...`
- **note:** THIS IS THE CANONICAL RED-TO-GREEN TEST. Wire it first.

### E003 undefined-set
- **mutation:** change body `#NEON_MART` (the scene-opening line, not the decl)
  → `#NEON_MARKET`
- **expect:** `E003 #NEON_MARKET` at the scene-opening line

### E004 undefined-zone
- **mutation:** in `>> coffee`, change `{coffee_station}` → `{espresso_station}`
- **expect:** `E004 {espresso_station}` at that line (not in SETS.zones)

### E005 missing-required-field
- **mutation:** delete the `dna:` line under `@LEO`
- **expect:** `E005 @LEO dna` at the `@LEO` declaration line

### E006 duplicate-definition
- **mutation:** add a second inline def with conflicting body —
  append to body: `He grabs a $COFFEE_CUP{branded ceramic mug}.`
  (conflicts with the PROPS one-line def)
- **expect:** `E006 $COFFEE_CUP` citing both definition sites

### E007 unresolved-stub
- **mutation:** in body add `@DETECTIVE? enters.` and run in `--render` mode
- **expect:** `E007 @DETECTIVE` ; **and** assert that in `--draft` mode the same
  file passes (stub auto-stubbed, zero errors)

### E008 axis-actor-undefined
- **mutation:** change `>> entry | axis: LEO<->SARAH` → `axis: LEO<->MORGAN`
- **expect:** `E008 MORGAN` at the beat line (MORGAN not in CAST)

### E009 unknown-field
- **mutation:** under `@LEO` add line `mood: sleepy`
- **expect:** `E009 mood` at that line (not in character schema)
- **note:** second variant `E009_directive` — change `>> coffee` →
  `>> coffee | tempo: slow`; expect `E009 tempo`

### E010 unknown-set-id
- **mutation:** change `set_id: convenience_store` → `set_id: convenience_stor`
- **expect:** `E010 convenience_stor` + did-you-mean `convenience_store`
- **note:** requires a registry stub for the test — see §registry_stub below

### E011 invalid-value
- **mutation A (min_len):** replace `@LEO` dna value with `clerk`
  → **expect** `E011 @LEO dna` (5 chars < 10)
- **mutation B (vec3):** change `size_m: [10, 8, 2.7]` → `size_m: [10, 8]`
  → **expect** `E011 #NEON_MART size_m`
- **mutation C (slug):** change `slug: INT. NEON MART - NIGHT` →
  `slug: NEON MART NIGHT` → **expect** `E011 #NEON_MART slug`

---

## WARNINGS (non-blocking — render_ready stays true)

The runner asserts these appear as warnings AND that render still proceeds.

### W001 unused-entity
- **mutation:** add `$KNIFE: a kitchen knife` to PROPS, never reference it
- **expect:** warning `W001 $KNIFE` ; render_ready: true

### W002 incomplete-walls
- **mutation:** delete the `east:` line from `walls`
- **expect:** warning `W002 #NEON_MART east` ; render_ready: true

### W003 axis-without-side
- **mutation:** change `>> entry | axis: LEO<->SARAH | a_side: east`
  → `>> entry | axis: LEO<->SARAH`
- **expect:** warning `W003` at that beat ; render_ready: true

### W004 missing-voice
- **mutation:** delete `voice:` under `@SARAH`
- **expect:** warning `W004 @SARAH` ; render_ready: true

---

## registry_stub

`E010` needs a known set registry to validate against. Test fixture provides:

```json
{ "standing_sets": ["convenience_store", "subway_car", "front_porch", "courtroom"] }
```

The linter takes the registry as an injectable dependency so tests don't depend
on the live `STANDING_SET_BUILDERS` import. In production, inject the real
registry keys.

---

## Runner contract (pseudocode)

```
for case in manifest:
    src = apply(golden, case.mutation)
    result = lint(src, mode=case.mode or "render", registry=stub)
    assert set(result.error_codes) == set(case.expect)
    assert result.render_ready == case.render_ready
    for e in result.errors:
        assert e.line == expected_line(case)   # line accuracy matters
        assert e.entity in e.message            # message names the entity
        if case.expects_suggestion:
            assert e.suggestion is not None     # did-you-mean present
```

The two assertions people skip and regret: **exact code set** (no extra errors
leaking) and **line accuracy** (an error on the wrong line is nearly useless to
the writer). Both are in the contract on purpose.
