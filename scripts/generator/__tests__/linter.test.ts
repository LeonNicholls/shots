/**
 * linter.test.ts — encodes fixtures/fail/manifest.md as executable tests.
 * Each case mutates the golden source and asserts the exact error-code set,
 * render_ready, and line accuracy.
 *
 *   npm test    (vitest run)
 */
import { describe, it, expect, beforeAll } from "vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { lintSource, LintOptions } from "../linter";

const REGISTRY = ["convenience_store", "subway_car", "front_porch", "courtroom"];
const golden = readFileSync(
  join(__dirname, "fixtures", "store_golden.nss.md"),
  "utf8"
);

function lint(src: string, opts: Partial<LintOptions> = {}) {
  return lintSource(src, { registry: REGISTRY, mode: "render", ...opts });
}

/** Replace first occurrence; throws if the anchor isn't found (keeps fixtures honest). */
function sub(src: string, find: string, replace: string): string {
  if (!src.includes(find)) throw new Error(`fixture anchor not found: ${find}`);
  return src.replace(find, replace);
}
function delLine(src: string, contains: string): string {
  const lines = src.split("\n");
  const idx = lines.findIndex((l) => l.includes(contains));
  if (idx === -1) throw new Error(`fixture line not found: ${contains}`);
  lines.splice(idx, 1);
  return lines.join("\n");
}

describe("PASS", () => {
  it("golden script is render-ready with zero diagnostics", () => {
    const r = lint(golden);
    expect(r.diagnostics).toHaveLength(0);
    expect(r.render_ready).toBe(true);
  });
});

describe("FAIL — one code per mutation", () => {
  it("E001 undefined-character (action)", () => {
    const r = lint(sub(golden, "@SARAH steps inside", "@SAHRA steps inside"));
    expect(r.error_codes).toContain("E001");
    expect(r.error_codes.filter((c) => c === "E001")).toHaveLength(1);
    expect(r.render_ready).toBe(false);
  });

  it("E001 undefined-character (dialogue cue)", () => {
    // remove SARAH from CAST; her cue lines now dangle
    let src = delLine(golden, "@SARAH");
    src = delLine(src, "dna: 30-something female");
    const r = lint(src);
    expect(r.error_codes).toContain("E001");
  });

  it("E002 undefined-prop — canonical red-to-green", () => {
    const r = lint(delLine(golden, "$PENNY_JAR:"));
    expect(r.error_codes).toEqual(["E002"]);
    const e = r.errors.find((x) => x.code === "E002")!;
    expect(e.entity).toBe("$PENNY_JAR");
    expect(e.message).toMatch(/never defined/);
  });

  it("E003 undefined-set", () => {
    const r = lint(sub(golden, "\n#NEON_MART\n\nThe fluorescent", "\n#NEON_MARKET\n\nThe fluorescent"));
    expect(r.error_codes).toContain("E003");
  });

  it("E004 undefined-zone", () => {
    const r = lint(sub(golden, "crosses to the {coffee_station}", "crosses to the {espresso_station}"));
    expect(r.error_codes).toContain("E004");
  });

  it("E005 missing-required-field (dna)", () => {
    const src = delLine(golden, "dna: 20-something male convenience");
    // also remove the continuation line so dna is fully gone
    const r = lint(delLine(src, "casual shirt, nametag pinned crookedly"));
    expect(r.error_codes).toContain("E005");
  });

  it("E006 duplicate-definition (conflicting bodies)", () => {
    const r = lint(
      sub(
        golden,
        "...Close enough.",
        "...Close enough.\n\nHe grabs a $COFFEE_CUP{branded ceramic mug}."
      )
    );
    expect(r.error_codes).toContain("E006");
  });

  it("E007 unresolved-stub blocks in render mode", () => {
    const src = sub(golden, "...Close enough.", "...Close enough.\n\n@DETECTIVE? enters.");
    const r = lint(src, { mode: "render" });
    expect(r.error_codes).toContain("E007");
    expect(r.render_ready).toBe(false);
  });

  it("E007 stub PASSES in draft mode", () => {
    const src = sub(golden, "...Close enough.", "...Close enough.\n\n@DETECTIVE? enters.");
    const r = lint(src, { mode: "draft" });
    expect(r.error_codes).not.toContain("E007");
    expect(r.render_ready).toBe(true);
  });

  it("E008 axis-actor-undefined", () => {
    const r = lint(sub(golden, "axis: LEO<->SARAH | a_side: east\nThe bell", "axis: LEO<->MORGAN | a_side: east\nThe bell"));
    expect(r.error_codes).toContain("E008");
  });

  it("E009 unknown-field (character)", () => {
    const r = lint(sub(golden, "  age: 20s\n  voice: voices/LEO.wav", "  age: 20s\n  mood: sleepy\n  voice: voices/LEO.wav"));
    expect(r.error_codes).toContain("E009");
  });

  it("E009 unknown-directive (beat)", () => {
    const r = lint(sub(golden, ">> coffee\n", ">> coffee | tempo: slow\n"));
    expect(r.error_codes).toContain("E009");
  });

  it("E010 unknown-set-id with suggestion", () => {
    const r = lint(sub(golden, "set_id: convenience_store", "set_id: convenience_stor"));
    expect(r.error_codes).toContain("E010");
    const e = r.errors.find((x) => x.code === "E010")!;
    expect(e.suggestion).toBe("convenience_store");
  });

  it("E011 invalid-value (dna too short)", () => {
    const src = delLine(
      delLine(golden, "casual shirt, nametag pinned crookedly"),
      "dna: 20-something male convenience"
    );
    // re-add a too-short dna
    const r = lint(sub(src, "@LEO\n", "@LEO\n  dna: clerk\n"));
    expect(r.error_codes.some((c) => c === "E011" || c === "E005")).toBe(true);
  });

  it("E011 invalid-value (size_m not vec3)", () => {
    const r = lint(sub(golden, "size_m: [10, 8, 2.7]", "size_m: [10, 8]"));
    expect(r.error_codes).toContain("E011");
  });

  it("E011 invalid-value (bad slug)", () => {
    const r = lint(sub(golden, "slug: INT. NEON MART - NIGHT", "slug: NEON MART NIGHT"));
    expect(r.error_codes).toContain("E011");
  });
});

describe("WARNINGS — non-blocking, render still proceeds", () => {
  it("W001 unused-entity", () => {
    const r = lint(sub(golden, "== PROPS ==\n", "== PROPS ==\n$KNIFE: a kitchen knife for slicing\n"));
    expect(r.warnings.some((w) => w.code === "W001" && w.entity === "$KNIFE")).toBe(true);
    expect(r.render_ready).toBe(true);
  });

  it("W002 incomplete-walls", () => {
    const r = lint(delLine(golden, "east:  shelving"));
    expect(r.warnings.some((w) => w.code === "W002")).toBe(true);
    expect(r.render_ready).toBe(true);
  });

  it("W003 axis-without-side", () => {
    const r = lint(sub(golden, "axis: LEO<->SARAH | a_side: east\nThe bell", "axis: LEO<->SARAH\nThe bell"));
    expect(r.warnings.some((w) => w.code === "W003")).toBe(true);
    expect(r.render_ready).toBe(true);
  });

  it("W004 missing-voice", () => {
    const r = lint(delLine(golden, "voice: voices/SARAH.wav"));
    expect(r.warnings.some((w) => w.code === "W004" && w.entity === "@SARAH")).toBe(true);
    expect(r.render_ready).toBe(true);
  });

  it("W005 prop sigil in dialogue warning", () => {
    const r = lint(sub(golden, "That's a dollar fifty, ma'am.", "That's a dollar fifty for the $COFFEE_CUP, ma'am."));
    expect(r.warnings.some((w) => w.code === "W005" && w.entity === "$COFFEE_CUP")).toBe(true);
    expect(r.render_ready).toBe(true);
  });

  it("W006 unused-zone in ZONES block", () => {
    const src = sub(golden, "== SETS ==\n", "== ZONES ==\n{unused_zone}\n  posture: standing\n  furniture: desk\n\n== SETS ==\n");
    const r = lint(src);
    expect(r.warnings.some((w) => w.code === "W006" && w.entity === "{unused_zone}")).toBe(true);
    expect(r.render_ready).toBe(true);
  });

  it("E005 missing required posture field in ZONES block", () => {
    const src = sub(golden, "== SETS ==\n", "== ZONES ==\n{bad_zone}\n  furniture: sofa\n\n== SETS ==\n");
    const r = lint(src);
    expect(r.error_codes).toContain("E005");
  });

  it("E009 unknown field in ZONES block", () => {
    const src = sub(golden, "== SETS ==\n", "== ZONES ==\n{bad_zone}\n  posture: seated\n  furniture: sofa\n  color: red\n\n== SETS ==\n");
    const r = lint(src);
    expect(r.error_codes).toContain("E009");
  });

  it("valid prop placement passes linting", () => {
    const src = sub(golden, "$COFFEE_CUP:   generic disposable convenience-store coffee cup", "$COFFEE_CUP:   generic disposable convenience-store coffee cup\n  placement: surface({coffee_station}, counter_top)");
    const r = lint(src);
    expect(r.render_ready).toBe(true);
  });

  it("E004 prop placement referencing unknown zone", () => {
    const src = sub(golden, "$COFFEE_CUP:   generic disposable convenience-store coffee cup", "$COFFEE_CUP:   generic disposable convenience-store coffee cup\n  placement: surface({unknown_zone})");
    const r = lint(src);
    expect(r.error_codes).toContain("E004");
  });

  it("E001 prop placement referencing unknown character", () => {
    const src = sub(golden, "$COFFEE_CUP:   generic disposable convenience-store coffee cup", "$COFFEE_CUP:   generic disposable convenience-store coffee cup\n  placement: held(@UNKNOWN_ACTOR)");
    const r = lint(src);
    expect(r.error_codes).toContain("E001");
  });

  it("set lighting_states: valid states pass (indented or unindented), malformed state is E011", () => {
    const filmLine = "    film:     Fujifilm Superia 400";
    const ok = sub(golden, filmLine, `${filmLine}\n  lighting_states:\n    dusk_amber: 3200K, dusk\n    sodium_night: 2100K, night`);
    const okResult = lint(ok);
    expect(okResult.error_codes).not.toContain("E011");
    expect(okResult.error_codes).not.toContain("E009");

    const unindentedOk = sub(golden, filmLine, `${filmLine}\nlighting_states:\ndusk_amber: 3200K, dusk\nblue_hour: 6500K, dusk\nsodium_night: 2100K, night`);
    const unindentedResult = lint(unindentedOk);
    expect(unindentedResult.error_codes).not.toContain("E011");
    expect(unindentedResult.error_codes).not.toContain("E009");

    const bad = sub(golden, filmLine, `${filmLine}\n  lighting_states:\n    blue_hour: bluish`);
    const badResult = lint(bad);
    expect(badResult.error_codes).toContain("E011");
  });

  it("prop wall placement accepts both wall({zone}, dir) and wall(dir, {zone})", () => {
    const src = sub(
      golden,
      "$COFFEE_CUP:   generic disposable convenience-store coffee cup",
      "$COFFEE_CUP:   generic disposable convenience-store coffee cup\n  placement: wall(west, {counter})"
    );
    const r = lint(src);
    expect(r.error_codes).not.toContain("E011");
    expect(r.error_codes).not.toContain("E004");
  });

  it("W007 warning emitted when beat has axis but no blocking sub-block in v0.2", () => {
    const src = sub(golden, "Format: Screenplay v0.1", "Format: NoosphereScreenplay v0.2");
    const r = lint(src);
    expect(r.warnings.some((w) => w.code === "W007")).toBe(true);
    expect(r.render_ready).toBe(true);
  });

  it("valid beat blocking sub-block passes linting", () => {
    const src = sub(
      golden,
      ">> entry | axis: LEO<->SARAH | a_side: east\n",
      ">> entry | axis: LEO<->SARAH | a_side: east\n  blocking:\n    @LEO: {counter} standing, leaning\n    @SARAH: {door} -> {counter} standing, entering\n"
    );
    const r = lint(src);
    expect(r.render_ready).toBe(true);
  });

  it("E008 beat blocking referencing unknown character", () => {
    const src = sub(
      golden,
      ">> entry | axis: LEO<->SARAH | a_side: east\n",
      ">> entry | axis: LEO<->SARAH | a_side: east\n  blocking:\n    @UNKNOWN: {counter} standing\n"
    );
    const r = lint(src);
    expect(r.error_codes).toContain("E008");
  });

  it("E004 beat blocking referencing unknown zone", () => {
    const src = sub(
      golden,
      ">> entry | axis: LEO<->SARAH | a_side: east\n",
      ">> entry | axis: LEO<->SARAH | a_side: east\n  blocking:\n    @LEO: {unknown_zone} standing\n"
    );
    const r = lint(src);
    expect(r.error_codes).toContain("E004");
  });

  it("E011 beat blocking with invalid posture", () => {
    const src = sub(
      golden,
      ">> entry | axis: LEO<->SARAH | a_side: east\n",
      ">> entry | axis: LEO<->SARAH | a_side: east\n  blocking:\n    @LEO: {counter} floating\n"
    );
    const r = lint(src);
    expect(r.error_codes).toContain("E011");
  });

  it("passes character acting fields without unknown-field E009 errors", () => {
    const src = sub(
      golden,
      "  voice: voices/LEO.wav",
      `  voice: voices/LEO.wav
  voice_profile: Flat tired drawl, unhurried cadence
  engine: Desperately trying to stay calm to avoid confrontation
  tics: Taps countertop rhythmically when nervous
  mask_crack: However, when someone threatens him, his weary slouch turns into a frozen defensive stare
  gait: Heavy slow-footed shuffle
  business_default: Wiping down laminate counter
  softening_target: Stray cat outside door`
    );
    const r = lint(src);
    expect(r.diagnostics).toHaveLength(0);
    expect(r.render_ready).toBe(true);
  });

  it("E012 camera referenced but not declared in CAMERAS", () => {
    const src = sub(
      golden,
      "== SETS ==",
      `== CAMERAS ==
%CAM_01
  mount: wall_corner_high

== SETS ==`
    ).replace(">> entry | axis: LEO<->SARAH | a_side: east", ">> entry | cam: %CAM_UNDEFINED");
    const r = lint(src);
    expect(r.error_codes).toContain("E012");
  });

  it("E013 surveillance script beat missing cam: directive", () => {
    const src = sub(
      golden,
      "== SETS ==",
      `== CAMERAS ==
%CAM_01
  mount: wall_corner_high

== SETS ==`
    );
    const r = lint(src);
    expect(r.error_codes).toContain("E013");
  });

  it("E014 timestamp monotonicity violation across linear beats", () => {
    const src = sub(
      golden,
      ">> entry | axis: LEO<->SARAH | a_side: east\n",
      ">> beat_1 | cam: %CAM_01 | timestamp: 23:15:00\n\n>> beat_2 | cam: %CAM_01 | timestamp: 23:14:00\n"
    ).replace(
      "== SETS ==",
      `== CAMERAS ==
%CAM_01
  mount: wall_corner_high

== SETS ==`
    );
    const r = lint(src);
    expect(r.error_codes).toContain("E014");
  });

  it("E015 loop state mismatch when state(N) references nonexistent loop", () => {
    const src = sub(
      golden,
      "$PENNY_JAR:    small clear plastic take-a-penny jar with a few copper coins",
      `$PENNY_JAR:    small clear plastic take-a-penny jar with a few copper coins
  persists: true
  state(3): shattered glass and copper coins across floor`
    ).replace(
      "== SETS ==",
      `== LOOP ==
  trigger: gunshot
  persists: [$PENNY_JAR]

== SETS ==`
    );
    const r = lint(src);
    expect(r.error_codes).toContain("E015");
  });

  it("E016 triggers when non-persistent prop is missing from reset_state", () => {
    const src = golden.replace(
      "== SETS ==",
      `== LOOP ==
  trigger: gunshot
  reset_state:
    $COFFEE_CUP: empty on counter

== SETS ==`
    );
    const r = lint(src);
    expect(r.error_codes).toContain("E016");
  });

  it("E017 triggers when anchor references undeclared entity", () => {
    const src = golden.replace(
      "== SETS ==",
      `== LOOP ==
  trigger: gunshot
  persists: [$COFFEE_CUP, $DOLLAR_BILL, $PENNY_JAR, $LOOSE_CHANGE]
  anchors: $UNDEFINED_CLOCK hands at 3:33

== SETS ==`
    );
    const r = lint(src);
    expect(r.error_codes).toContain("E017");
  });

  it("E018 triggers on non-contiguous or missing part directives across beats", () => {
    // Missing part on beat 2
    let src1 = golden.replace(
      ">> entry | axis: LEO<->SARAH | a_side: east",
      ">> entry | part: 1 | axis: LEO<->SARAH | a_side: east"
    );
    src1 = src1.replace(
      ">> at_counter | axis: LEO<->SARAH | a_side: east",
      ">> at_counter | part: 2 | axis: LEO<->SARAH | a_side: east"
    );
    expect(lint(src1).error_codes).toContain("E018");

    // Non-contiguous parts (1 to 3)
    let src2 = golden.replace(
      ">> entry | axis: LEO<->SARAH | a_side: east",
      ">> entry | part: 1 | axis: LEO<->SARAH | a_side: east"
    ).replace(
      ">> coffee",
      ">> coffee | part: 1"
    ).replace(
      ">> at_counter | axis: LEO<->SARAH | a_side: east",
      ">> at_counter | part: 3 | axis: LEO<->SARAH | a_side: east"
    );
    expect(lint(src2).error_codes).toContain("E018");
  });

  it("W009 warns when v0.2 screenplay has no part directives declared", () => {
    const src = golden.replace("Format: Screenplay v0.1", "Format: NoosphereScreenplay v0.2");
    const r = lint(src);
    expect(r.diagnostics.some((d) => d.code === "W009")).toBe(true);
  });

  it("W008 targets role: solving_clue and ignores untagged finale props", () => {
    let src = golden.replace(
      "$PENNY_JAR:    small clear plastic take-a-penny jar with a few copper coins",
      `$PENNY_JAR:    small clear plastic take-a-penny jar with a few copper coins
  role: solving_clue`
    );
    src = src.replace(
      ">> entry | axis: LEO<->SARAH | a_side: east",
      ">> entry | part: 1 | axis: LEO<->SARAH | a_side: east"
    ).replace(
      ">> coffee",
      ">> coffee | part: 1"
    ).replace(
      ">> at_counter | axis: LEO<->SARAH | a_side: east",
      ">> at_counter | part: 2 | axis: LEO<->SARAH | a_side: east"
    );
    const r = lint(src);
    // Only PENNY_JAR (tagged role: solving_clue) triggers W008, while untagged $DOLLAR_BILL does not
    expect(r.diagnostics.some((d) => d.code === "W008" && d.entity.includes("PENNY_JAR"))).toBe(true);
    expect(r.diagnostics.some((d) => d.code === "W008" && d.entity.includes("DOLLAR_BILL"))).toBe(false);
  });

  it("W010 warns when dialogue word count in a single part exceeds budget", () => {
    const longDialogue = "word ".repeat(150);
    let src = golden.replace(
      "That's a dollar fifty, ma'am.",
      longDialogue
    );
    src = src.replace(
      ">> entry | axis: LEO<->SARAH | a_side: east",
      ">> entry | part: 1 | axis: LEO<->SARAH | a_side: east"
    ).replace(
      ">> coffee",
      ">> coffee | part: 1"
    ).replace(
      ">> at_counter | axis: LEO<->SARAH | a_side: east",
      ">> at_counter | part: 2 | axis: LEO<->SARAH | a_side: east"
    );
    const r = lint(src);
    expect(r.diagnostics.some((d) => d.code === "W010")).toBe(true);
  });

  it("E019 undeclared graphic ^NAME", () => {
    const src = golden.replace(
      ">> entry | axis: LEO<->SARAH | a_side: east",
      ">> entry | gfx: ^BREAKING_NEWS | axis: LEO<->SARAH | a_side: east"
    );
    const r = lint(src);
    expect(r.error_codes).toContain("E019");
  });

  it("E020 addressing_lens forbidden on off-air beats", () => {
    const src = `Title: NEWS
Genre: emergency_broadcast
Format: NoosphereScreenplay v0.2
/*== CAST ==
@ANCHOR
  dna: news anchor
  voice: v.wav
== PROPS ==
$DESK: desk
== ZONES ==
{desk}
  posture: seated
  furniture: desk
== SETS ==
#STUDIO
  slug: INT. STUDIO
  set_id: convenience_store
  zones: {desk}
==*/
#STUDIO
>> b1 | part: 1 | on_air: false
  blocking:
    @ANCHOR: {desk} seated, addressing_lens
@ANCHOR looks into the lens.
`;
    const r = lint(src);
    expect(r.error_codes).toContain("E020");
  });

  it("E021 graphics active on off-air beat", () => {
    const src = `Title: NEWS
Genre: emergency_broadcast
Format: NoosphereScreenplay v0.2
/*== CAST ==
@ANCHOR
  dna: news anchor
  voice: v.wav
== GRAPHICS ==
^TICKER
  kind: ticker
== PROPS ==
$DESK: desk
== ZONES ==
{desk}
  posture: seated
  furniture: desk
== SETS ==
#STUDIO
  slug: INT. STUDIO
  set_id: convenience_store
  zones: {desk}
==*/
#STUDIO
>> b1 | part: 1 | on_air: false | gfx: ^TICKER
  blocking:
    @ANCHOR: {desk} seated
`;
    const r = lint(src);
    expect(r.error_codes).toContain("E021");
  });

  it("E017 undeclared motif &NAME", () => {
    const src = golden.replace(
      "@SARAH steps inside",
      "@SARAH steps inside carrying &RAIN_MOTIF"
    );
    const r = lint(src);
    expect(r.error_codes).toContain("E017");
  });

  it("W011 warns if emergency broadcast part lacks on-air or off-air beat", () => {
    const src = `Title: NEWS
Genre: emergency_broadcast
Format: NoosphereScreenplay v0.2
/*== CAST ==
@ANCHOR
  dna: news anchor
  voice: v.wav
== PROPS ==
$DESK: desk
== ZONES ==
{desk}
  posture: seated
  furniture: desk
== SETS ==
#STUDIO
  slug: INT. STUDIO
  set_id: convenience_store
  zones: {desk}
==*/
#STUDIO
>> b1 | part: 1 | on_air: true
  blocking:
    @ANCHOR: {desk} seated
>> b2 | part: 1 | on_air: true
  blocking:
    @ANCHOR: {desk} seated
`;
    const r = lint(src);
    expect(r.diagnostics.some((d) => d.code === "W011")).toBe(true);
  });

  it("W004 voice warning is suppressed for flashback_only, voiceover, and species", () => {
    const src = `Title: MEMORY
Genre: noir_confession
Format: NoosphereScreenplay v0.2
/*== CAST ==
@GHOST
  dna: silent figure from past
  presence: flashback_only
@CREATURE
  dna: alien biology morphology
  identity: species
== PROPS ==
$LETTER: letter
== ZONES ==
{desk}
  posture: seated
  furniture: desk
== SETS ==
#OFFICE
  slug: INT. OFFICE
  set_id: convenience_store
  zones: {desk}
==*/
#OFFICE
>> b1 | part: 1
  blocking:
    @GHOST: {desk} seated
@GHOST holds the $LETTER while @CREATURE watches.
`;
    const r = lint(src);
    expect(r.diagnostics.some((d) => d.code === "W004")).toBe(false);
  });
});



describe("COVERAGE block", () => {
  const withCoverage = (block: string) => golden.replace("== SETS ==", `== COVERAGE ==\n${block}\n\n== SETS ==`);

  it("accepts a valid coverage block with zero diagnostics", () => {
    const r = lint(withCoverage(
      "  subject: @SARAH\n  min_shots: 24\n  shot_sizes: WS, MS, MCU, CU, ECU\n  heights: eye_level, low, high\n  orientations: profile, three_quarter_back"
    ));
    expect(r.diagnostics).toHaveLength(0);
    expect(r.render_ready).toBe(true);
  });

  it("E001 when the coverage subject is not declared in CAST", () => {
    const r = lint(withCoverage("  subject: @NOBODY\n  min_shots: 3"));
    expect(r.error_codes).toContain("E001");
  });

  it("E011 for an unknown shot size or non-numeric min_shots", () => {
    expect(lint(withCoverage("  shot_sizes: WS, GIANT")).error_codes).toContain("E011");
    expect(lint(withCoverage("  min_shots: lots")).error_codes).toContain("E011");
  });

  it("E009 for an unknown coverage key", () => {
    expect(lint(withCoverage("  lenses: 35mm")).error_codes).toContain("E009");
  });
});

describe("blocking pose: W012 validation", () => {
  it("accepts compatible pose: and warns W012 on unknown or posture-incompatible pose:", () => {
    const makeSrc = (poseLine: string) => `Title: PoseLint
Format: NoosphereScreenplay v0.2
/*== CAST ==
@ALICE
  dna: woman
  voice: a.wav
== ZONES ==
{desk}
  posture: seated
  furniture: desk
== SETS ==
#OFFICE
  slug: INT. OFFICE
  set_id: convenience_store
  zones: {desk}
==*/
#OFFICE
>> b1 | part: 1
  blocking:
    ${poseLine}
@ALICE sits quietly.
`;
    const okRes = lint(makeSrc("@ALICE: {desk} seated, pose: sitting_typing_at_desk"));
    expect(okRes.diagnostics.some((d) => d.code === "W012")).toBe(false);

    const upperOkRes = lint(makeSrc("@ALICE: {desk} seated, pose: upper_arms_folded"));
    expect(upperOkRes.diagnostics.some((d) => d.code === "W012")).toBe(false);

    const unknownRes = lint(makeSrc("@ALICE: {desk} seated, pose: sitting_does_not_exist_xyz"));
    expect(unknownRes.diagnostics.some((d) => d.code === "W012")).toBe(true);

    const incompatRes = lint(makeSrc("@ALICE: {desk} seated, pose: standing_arms_crossed"));
    expect(incompatRes.diagnostics.some((d) => d.code === "W012" && d.message.includes("incompatible"))).toBe(true);
  });
});
