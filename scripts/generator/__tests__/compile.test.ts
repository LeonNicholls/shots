/**
 * compile.test.ts — round-trip proof for the authored layer.
 *
 * The store screenplay must compile to EXACTLY the hand-authored
 * store_metadata.json, field-for-field. This is the test that proves the
 * format is lossless against a file the pipeline already trusts.
 *
 * It also asserts the scope boundary: compile() must refuse to run on a
 * non-render-ready script (strict gate), and must NOT emit derived fields
 * (reference_path, scene_bible, etc).
 */
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { compileSource, compileFullSource, compileSetSpecSource, mergeCompiledSetSpecs, CompileError, sanitizeDialogueText, auditAndNormalizeZones } from "../compile";

describe("sanitizeDialogueText", () => {
  it("strips $PROP_NAME sigils and replaces them with lowercased spaced words", () => {
    expect(sanitizeDialogueText("As I told officers, my $SMART_HUB recorded me.")).toBe(
      "As I told officers, my smart hub recorded me."
    );
    expect(sanitizeDialogueText("Her $PACKED_LUGGAGE is near the door, with a $CRYSTAL_DECANTER.")).toBe(
      "Her packed luggage is near the door, with a crystal decanter."
    );
  });
});


const REGISTRY = ["convenience_store", "subway_car", "front_porch", "courtroom"];
const fix = (name: string) =>
  readFileSync(join(__dirname, "fixtures", name), "utf8");

describe("compile — authored-layer round trip", () => {
  it("store script compiles to exactly the original store_metadata.json", () => {
    const meta = compileSource(fix("store_roundtrip.nss.md"), { registry: REGISTRY });
    const original = JSON.parse(fix("store_metadata.json"));
    // exact structural equality, key order included via JSON serialization
    expect(meta).toEqual(original);
    expect(JSON.stringify(meta)).toBe(JSON.stringify(original));
  });

  it("emits characters in declaration order with optional voice", () => {
    const meta = compileSource(fix("store_roundtrip.nss.md"), { registry: REGISTRY });
    expect(meta.characters.map((c) => c.id)).toEqual(["LEO", "SARAH"]);
    expect(meta.characters[0]).toHaveProperty("voice_ref_wav");
  });

  it("emits characters with sex and age metadata when declared", () => {
    const src = fix("store_roundtrip.nss.md").replace(
      "  voice: voices/LEO.wav",
      "  sex: male\n  age: 20s\n  voice: voices/LEO.wav"
    );
    const meta = compileSource(src, { registry: REGISTRY });
    expect(meta.characters[0]).toHaveProperty("sex", "male");
    expect(meta.characters[0]).toHaveProperty("age", "20s");
  });

  it("emits characters with acting fields and synthesized acting_profile", () => {
    const src = fix("store_roundtrip.nss.md").replace(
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
    const meta = compileSource(src, { registry: REGISTRY });
    const leo = meta.characters[0];
    expect(leo.voice_profile).toBe("Flat tired drawl, unhurried cadence");
    expect(leo.engine).toBe("Desperately trying to stay calm to avoid confrontation");
    expect(leo.tics).toBe("Taps countertop rhythmically when nervous");
    expect(leo.mask_crack).toBe("However, when someone threatens him, his weary slouch turns into a frozen defensive stare");
    expect(leo.gait).toBe("Heavy slow-footed shuffle");
    expect(leo.business_default).toBe("Wiping down laminate counter");
    expect(leo.softening_target).toBe("Stray cat outside door");
    expect(leo.acting_profile).toContain("Character acting as LEO.");
    expect(leo.acting_profile).toContain("Engine: Desperately trying to stay calm to avoid confrontation.");
    expect(leo.acting_profile).toContain("Vocal profile: Flat tired drawl, unhurried cadence.");
    expect(leo.acting_profile).toContain("Key physical habits and tics: Taps countertop rhythmically when nervous.");
    expect(leo.acting_profile).toContain("Walking style: Heavy slow-footed shuffle.");
    expect(leo.acting_profile).toContain("Default business: Wiping down laminate counter.");
    expect(leo.acting_profile).toContain("However, when someone threatens him, his weary slouch turns into a frozen defensive stare");
    expect(leo.acting_profile).toContain("Softening target: Stray cat outside door.");
  });

  it("does NOT emit derived fields (reference_path, scene_bible)", () => {
    const meta = compileSource(fix("store_roundtrip.nss.md"), { registry: REGISTRY });
    for (const p of meta.props) {
      expect(p).not.toHaveProperty("reference_path");
    }
    expect(meta).not.toHaveProperty("scenes");
    expect(meta).not.toHaveProperty("movie_id");
  });
});

describe("compileFull — scene-level AST compilation", () => {
  it("compiles full screenplay structure including scenes, beats, and dialogue", () => {
    const full = compileFullSource(fix("store_roundtrip.nss.md"), { registry: REGISTRY });
    expect(full).toHaveProperty("scenes");
    expect(full.scenes).toHaveLength(1);

    const scene = full.scenes[0];
    expect(scene.scene_id).toBe("scene_01");
    expect(scene.location_id).toBe("INT. NEON MART - NIGHT");
    expect(scene.set_id).toBe("NEON_MART");

    // store_roundtrip has action before any beat marker, which creates an implicit first beat (beat_1),
    // and then the explicit beat at_counter. So 2 beats total.
    expect(scene.beats).toHaveLength(2);

    const implicitBeat = scene.beats[0];
    expect(implicitBeat.beat_id).toBe("beat_1");
    expect(implicitBeat.action_blocks).toEqual(["@LEO leans against the counter. @SARAH enters."]);
    // LEO and SARAH are referenced inline in the action text
    expect(implicitBeat.characters).toContain("LEO");
    expect(implicitBeat.characters).toContain("SARAH");
    expect(implicitBeat.dialogue).toHaveLength(0);

    const explicitBeat = scene.beats[1];
    expect(explicitBeat.beat_id).toBe("at_counter");
    expect(explicitBeat.action_blocks).toEqual([
      "She sets down a $COFFEE_CUP, a $CRUMPLED_DOLLAR_BILL, and taps the $TAKE_A_PENNY_JAR."
    ]);
    expect(explicitBeat.dialogue).toHaveLength(1);
    expect(explicitBeat.dialogue[0]).toEqual({
      speaker_id: "LEO",
      text: "That's a dollar fifty, ma'am.",
      line: 35
    });

    // Check active characters, props, and zones extracted for this beat
    expect(explicitBeat.characters).toContain("LEO"); // from dialogue cue
    expect(explicitBeat.props).toContain("COFFEE_CUP");
    expect(explicitBeat.props).toContain("CRUMPLED_DOLLAR_BILL");
    expect(explicitBeat.props).toContain("TAKE_A_PENNY_JAR");

    // Check parsed axis of action directive
    expect(explicitBeat.axis_of_action).toEqual({
      actor_a: "LEO",
      actor_b: "SARAH",
      side_for_coverage: "east"
    });
  });

  it("compiles ZONES declaration block into metadata zones array", () => {
    const src = fix("store_roundtrip.nss.md").replace(
      "== SETS ==",
      "== ZONES ==\n{counter}\n  posture: standing\n  furniture: checkout counter\n  facing: east\n\n== SETS =="
    );
    const full = compileFullSource(src, { registry: REGISTRY });
    expect(full.zones).toHaveLength(1);
    expect(full.zones![0]).toEqual({
      id: "counter",
      posture: "standing",
      furniture: "checkout counter",
      facing: "east",
    });
  });

  it("compiles beat blocking sub-block into metadata beat blocking array", () => {
    let src = fix("store_roundtrip.nss.md").replace(
      "== SETS ==",
      "== ZONES ==\n{counter}\n  posture: standing\n  furniture: checkout counter\n\n== SETS =="
    );
    src = src.replace(
      ">> at_counter | axis: LEO<->SARAH | a_side: east\n",
      ">> at_counter | axis: LEO<->SARAH | a_side: east\n  blocking:\n    @LEO: {counter} standing, leaning\n"
    );
    const full = compileFullSource(src, { registry: REGISTRY });
    const explicitBeat = full.scenes[0].beats.find((b) => b.beat_id === "at_counter")!;
    expect(explicitBeat.blocking).toBeDefined();
    expect(explicitBeat.blocking).toEqual([
      {
        character: "LEO",
        start_zone: "counter",
        posture: "standing",
        action: "leaning",
      },
    ]);
  });

  it("compiles screenplay into SetSpec object for Project Overlord", () => {
    let src = fix("store_roundtrip.nss.md").replace(
      "== SETS ==",
      "== ZONES ==\n{counter}\n  posture: standing\n  furniture: checkout counter\n\n== SETS =="
    );
    src = src.replace(
      "desc: Interior of a standard convenience store at night illuminated by bright fluorescent ceiling lights. The store features a checkout counter with a cash register, a coffee machine station, and background aisles of snacks. The atmosphere is stark and utilitarian.",
      "desc: Interior of a standard convenience store at night illuminated by bright fluorescent ceiling lights. The store features a checkout counter with a cash register, a coffee machine station, and background aisles of snacks. The atmosphere is stark and utilitarian.\n  size_m: [10, 8, 2.7]"
    );
    const spec = compileSetSpecSource(src, { registry: REGISTRY });
    expect(spec.set_id).toBe("neon_mart");
    expect(spec.layout_blueprint).toBe("convenience_store");
    expect(spec.explicit_dimensions).toBe(true);
    expect(compileSetSpecSource(src, { registry: REGISTRY, canonicalSetId: true }).set_id).toBe("convenience_store");
    expect(spec.slug).toBe("INT. NEON MART - NIGHT");
    expect(spec.description).toContain("Interior of a standard convenience store");
    expect(spec.dimensions_m).toEqual([10, 8, 2.7]);
    expect(spec.zones).toHaveLength(1);
    expect(spec.hero_props).toHaveLength(3);
    expect(spec.hero_props[0].prompt).toBe("A standard, generic disposable convenience store coffee cup.");
    expect(spec.compatible_archetypes).toContain("interior_standing_2p");
    expect(spec.compatible_archetypes).not.toContain("table_seated_3_to_6p");

    // Verify 2-person interrogation room maps to interrogation_room_2p (not 8x8 restaurant_2p_table)
    // and replaces tautological zone furniture strings while scoping #CUSTOMS_HOLDING_ROOM -> customs_holding_room
    const interrogationSrc = `Title: INTERROGATION TEST
Author: Test
Draft date: 2026-11-12
Format: NoosphereScreenplay v0.2

/*== CAST ==
@PRIYA
  dna: A 30s female detective in a charcoal wool overcoat with a neutral expression.
  voice: voices/PRIYA.wav
@BEN
  dna: A 20s male watchmaker in an oatmeal cardigan with wire-rimmed spectacles.
  voice: voices/BEN.wav

== PROPS ==
$CONFESSION_SHEET: Legal voluntary statement form.
  placement: surface({suspect_seat_zone}, center)

== ZONES ==
{detective_seat_zone}
  posture: seated
  furniture: detective seat zone area
  facing: south
{suspect_seat_zone}
  posture: seated
  furniture: suspect seat zone area
  facing: north
{door_zone}
  posture: standing
  furniture: door zone area
  facing: north

== SETS ==
#CUSTOMS_HOLDING_ROOM
  slug: INT. CUSTOMS HOLDING ROOM - NIGHT
  set_id: police_interrogation_room
  desc: An oppressive windowless customs holding and interrogation room with a central metal table.
  size_m: [4.2, 4.8, 2.9]
  zones: {detective_seat_zone}, {suspect_seat_zone}, {door_zone}
==*/

#CUSTOMS_HOLDING_ROOM

>> beat_open | axis: PRIYA<->BEN | a_side: east
  blocking:
    @PRIYA: {door_zone} -> {detective_seat_zone} seated
    @BEN: {suspect_seat_zone} seated

@BEN aligns $CONFESSION_SHEET on the table.

PRIYA
Still two blank lines under motive.
`;
    const interSpec = compileSetSpecSource(interrogationSrc, { registry: ["police_interrogation_room"] });
    expect(interSpec.set_id).toBe("customs_holding_room");
    expect(interSpec.layout_blueprint).toBe("police_interrogation_room");
    expect(interSpec.dimensions_m).toEqual([4.2, 4.8, 2.9]);
    expect(interSpec.explicit_dimensions).toBe(true);
    expect(interSpec.compatible_archetypes).toContain("interrogation_room_2p");
    expect(interSpec.compatible_archetypes).not.toContain("restaurant_2p_table");
    expect(interSpec.compatible_archetypes).not.toContain("table_seated_3_to_6p");
    expect(interSpec.zones.find((z) => z.id === "detective_seat_zone")?.furniture).toBe(
      "institutional metal chair at interrogation table"
    );
    expect(interSpec.zones.find((z) => z.id === "door_zone")?.furniture).toBe(
      "clear floor space inside entrance door"
    );
    expect(interSpec.conversational_axes).toEqual(
      expect.arrayContaining([
        { zone_a: "detective_seat_zone", zone_b: "suspect_seat_zone" },
      ])
    );

    // Verify seated table posture adds table archetypes
    let seatedSrc = src.replace("posture: standing", "posture: seated").replace("checkout counter", "cafe dining table");
    const seatedSpec = compileSetSpecSource(seatedSrc, { registry: REGISTRY });
    expect(seatedSpec.compatible_archetypes).toContain("restaurant_2p_table");
    expect(seatedSpec.compatible_archetypes).toContain("interior_standing_2p");

    // Verify cinematic_trope, lighting_preset, and dressing_kits compilation
    let tropeSrc = src.replace(
      "size_m: [10, 8, 2.7]",
      "size_m: [10, 8, 2.7]\n  cinematic_trope: fbi_wiretap_listening_post\n  lighting_preset: fbi_listening_post\n  dressing_kits: [listening_post_suite, server_rack_bank]"
    );
    const tropeSpec = compileSetSpecSource(tropeSrc, { registry: REGISTRY });
    expect(tropeSpec.cinematic_trope).toBe("fbi_wiretap_listening_post");
    expect(tropeSpec.lighting_preset).toBe("fbi_listening_post");
    expect(tropeSpec.dressing_kits).toEqual(["listening_post_suite", "server_rack_bank"]);
    expect(tropeSpec.lighting_states).toBeUndefined();

    // Verify time-of-day lighting_states compile to ordered, typed states
    const statesSrc = src.replace(
      "size_m: [10, 8, 2.7]",
      "size_m: [10, 8, 2.7]\n  lighting_states:\n    dusk_amber: 3200K, dusk\n    sodium_night: 2100K, night\n  cinematic_trope: fbi_wiretap_listening_post"
    );
    const statesSpec = compileSetSpecSource(statesSrc, { registry: REGISTRY });
    expect(statesSpec.lighting_states).toEqual([
      { id: "dusk_amber", window_kelvin: 3200, exterior: "dusk" },
      { id: "sodium_night", window_kelvin: 2100, exterior: "night" },
    ]);
    // a sibling key at the parent's indentation closes the lighting_states block
    expect(statesSpec.cinematic_trope).toBe("fbi_wiretap_listening_post");

    // Verify canonical layout blueprint facing audit and normalization
    const officeRawZones = [
      { id: "captain_at_desk_zone", posture: "seated", furniture: "desk chair", facing: "north" },
      { id: "visitor_chair_w_zone", posture: "seated", furniture: "visitor chair", facing: "east" },
      { id: "visitor_chair_e_zone", posture: "seated", furniture: "visitor chair", facing: "west" },
      { id: "before_desk_standing_zone", posture: "standing", furniture: "standing area", facing: "south" },
    ];
    const normalized = auditAndNormalizeZones(officeRawZones, "police_captain_office");
    expect(normalized.find((z) => z.id === "captain_at_desk_zone")?.facing).toBe("south");
    expect(normalized.find((z) => z.id === "visitor_chair_w_zone")?.facing).toBe("north");
    expect(normalized.find((z) => z.id === "visitor_chair_e_zone")?.facing).toBe("north");
    expect(normalized.find((z) => z.id === "before_desk_standing_zone")?.facing).toBe("north");

    // Verify orbital_space_capsule standing forward stations normalize to north
    const capsuleZones = [
      { id: "pilot_couch_zone", posture: "seated", furniture: "flight couch", facing: "north" },
      { id: "co_pilot_couch_zone", posture: "seated", furniture: "flight couch", facing: "north" },
      { id: "instrument_panel_zone", posture: "standing", furniture: "standing", facing: "south" },
      { id: "viewport_observation_zone", posture: "standing", furniture: "standing", facing: "south" },
      { id: "surface_desk_zone", posture: "standing", furniture: "standing", facing: "south" },
    ];
    const capsuleNormalized = auditAndNormalizeZones(capsuleZones, "orbital_space_capsule");
    expect(capsuleNormalized.find((z) => z.id === "instrument_panel_zone")?.facing).toBe("north");
    expect(capsuleNormalized.find((z) => z.id === "viewport_observation_zone")?.facing).toBe("north");
    expect(capsuleNormalized.find((z) => z.id === "surface_desk_zone")?.facing).toBe("north");

    // Verify wall-fixture facing alignment on a custom non-blueprint set
    const customWalls = {
      north: "Wide panoramic radar console",
      south: "Steel entrance door",
      east: "Plain wall",
      west: "Plain wall",
    };
    const customZones = [
      { id: "radar_console_zone", posture: "standing", furniture: "standing", facing: "south" },
      { id: "door_threshold_zone", posture: "standing", furniture: "standing", facing: "north" },
    ];
    const customNormalized = auditAndNormalizeZones(customZones, "sub_control_deck", customWalls);
    expect(customNormalized.find((z) => z.id === "radar_console_zone")?.facing).toBe("north");
    expect(customNormalized.find((z) => z.id === "door_threshold_zone")?.facing).toBe("north");
  });

  it("compiles cameras and transition directives into FullMetadata", () => {
    let src = fix("store_roundtrip.nss.md").replace(
      "== SETS ==",
      `== CAMERAS ==
%CAM_01
  mount: wall_corner_high
  osd: true

== SETS ==`
    );
    src = src.replace(
      "@LEO leans against the counter. @SARAH enters.\n\n>> at_counter | axis: LEO<->SARAH | a_side: east",
      ">> beat_1 | cam: %CAM_01\n@LEO leans against the counter. @SARAH enters.\n\n>> at_counter | cam: %CAM_01 | timestamp: 23:15:00\n\n>SIGNAL LOST.\n\n>CARD: 24 HOURS LATER\n\n>RESET."
    );
    const meta = compileFullSource(src, { registry: REGISTRY });
    expect(meta.cameras).toHaveLength(1);
    expect(meta.cameras![0].id).toBe("CAM_01");
    expect(meta.transition_directives).toHaveLength(3);
    expect(meta.transition_directives![0]).toEqual({
      type: "SIGNAL LOST",
      compiles_to: "stock_asset",
      line: expect.any(Number),
      beat: "at_counter",
    });
    expect(meta.transition_directives![1]).toEqual({
      type: "CARD",
      body: "24 HOURS LATER",
      compiles_to: "typeset",
      line: expect.any(Number),
      beat: "at_counter",
    });
    expect(meta.transition_directives![2]).toEqual({
      type: "RESET",
      compiles_to: "asset_reuse",
      line: expect.any(Number),
      beat: "at_counter",
    });
  });

  it("compiles loop and persistent prop states into metadata", () => {
    let src = fix("store_roundtrip.nss.md").replace(
      "== SETS ==",
      `== LOOP ==
  trigger: gunshot
  reset_state:
    $COFFEE_CUP: empty on counter
    $CRUMPLED_DOLLAR_BILL: on counter
  persists: [$TAKE_A_PENNY_JAR]

== SETS ==`
    );
    src = src.replace(
      "$TAKE_A_PENNY_JAR: A small clear plastic take-a-penny jar containing a few copper coins.",
      `$TAKE_A_PENNY_JAR: A small clear plastic take-a-penny jar containing a few copper coins.
  persists: true
  state(1): full of shiny copper coins
  state(2): shattered on floor`
    );
    src = src.replace(
      "@LEO leans against the counter. @SARAH enters.\n\n>> at_counter | axis: LEO<->SARAH | a_side: east",
      ">> beat_1 | loop: 1 | axis: LEO<->SARAH | a_side: east\n@LEO leans against the counter. @SARAH enters.\n\n>> beat_2 | loop: 2 | axis: LEO<->SARAH | a_side: east"
    );
    const meta = compileFullSource(src, { registry: REGISTRY });
    expect(meta.loop).toBeDefined();
    expect(meta.loop?.trigger).toBe("gunshot");
    const pennyJar = meta.props.find((p) => p.id === "TAKE_A_PENNY_JAR");
    expect(pennyJar?.persists).toBe(true);
    expect(pennyJar?.states).toEqual({
      "1": "full of shiny copper coins",
      "2": "shattered on floor",
    });
  });

  it("compiles part directive into MetaBeat", () => {
    let src = fix("store_roundtrip.nss.md").replace(
      "@LEO leans against the counter. @SARAH enters.\n\n>> at_counter | axis: LEO<->SARAH | a_side: east",
      ">> beat_1 | part: 1 | axis: LEO<->SARAH | a_side: east\n@LEO leans against the counter. @SARAH enters.\n\n>> at_counter | part: 2 | axis: LEO<->SARAH | a_side: east"
    );
    const meta = compileFullSource(src, { registry: REGISTRY });
    expect(meta.scenes[0].beats[0].part).toBe(1);
    expect(meta.scenes[0].beats[1].part).toBe(2);
  });

  it("compiles graphics, motifs, series, series_persists, identity, and scope into metadata", () => {
    const src = `Title: ANTHOLOGY
Genre: cursed_pawn_shop
Format: NoosphereScreenplay v0.2
/*== SERIES ==
  series_id: the_vault
  episode: 3
  standing_set: convenience_store
  recurring_cast: @KEEPER
  series_persists: $LEDGER
  series_anchors: ledger binding

== CAST ==
@KEEPER
  dna: old keeper
  scope: series
  identity: individual
  voice: v.wav

== GRAPHICS ==
^ALERT
  kind: alert_banner
  position: top

== MOTIFS ==
&SHADOW
  dna: looming black shadow silhouettes

== PROPS ==
$LEDGER: heavy ledger
  series_persists: true
  series_state(1): pristine leather
  series_state(2): torn pages
$ITEM: cursed item
  role: object_of_week

== ZONES ==
{counter}
  posture: standing
  furniture: counter

== SETS ==
#SHOP
  slug: INT. SHOP - NIGHT
  set_id: convenience_store
  desc: small quiet shop with counter and shelves
  zones: {counter}
==*/
#SHOP
>> b1 | part: 1 | gfx: ^ALERT
  blocking:
    @KEEPER: {counter} standing
@KEEPER opens the $LEDGER near the $ITEM while &SHADOW looms.
`;
    const meta = compileSource(src, { registry: REGISTRY });
    expect(meta.series).toBeDefined();
    expect(meta.series?.series_id).toBe("the_vault");
    expect(meta.series?.episode).toBe(3);
    expect(meta.characters[0].scope).toBe("series");
    expect(meta.characters[0].identity).toBe("individual");
    expect(meta.graphics?.[0].id).toBe("ALERT");
    expect(meta.graphics?.[0].kind).toBe("alert_banner");
    expect(meta.motifs?.[0].id).toBe("SHADOW");
    expect(meta.motifs?.[0].dna).toBe("looming black shadow silhouettes");
    const ledger = meta.props.find((p) => p.id === "LEDGER");
    expect(ledger?.series_persists).toBe(true);
    expect(ledger?.series_states).toEqual({
      "1": "pristine leather",
      "2": "torn pages",
    });
  });
});

describe("compile — COVERAGE block", () => {
  it("compiles coverage requirements into metadata with the subject sigil stripped", () => {
    const src = fix("store_roundtrip.nss.md").replace(
      "== SETS ==",
      `== COVERAGE ==
  subject: @SARAH
  min_shots: 24
  shot_sizes: WS, MS, MCU, CU, ECU
  heights: eye_level, low, high
  orientations: profile, three_quarter_back

== SETS ==`
    );
    const meta = compileFullSource(src, { registry: REGISTRY });
    expect(meta.coverage).toEqual({
      subject: "SARAH",
      min_shots: 24,
      shot_sizes: ["WS", "MS", "MCU", "CU", "ECU"],
      heights: ["eye_level", "low", "high"],
      orientations: ["profile", "three_quarter_back"],
    });
  });

  it("omits coverage when no block is declared", () => {
    const meta = compileFullSource(fix("store_roundtrip.nss.md"), { registry: REGISTRY });
    expect(meta.coverage).toBeUndefined();
  });

  it("coalesces duplicate consecutive #SET_NAME scene headings so scenes[0] retains all beats", () => {
    const duplicatedHeading = fix("store_roundtrip.nss.md").replace(
      "==*/\n\n#NEON_MART",
      "==*/\n\n#NEON_MART\n\n#NEON_MART"
    );
    const meta = compileFullSource(duplicatedHeading, { registry: REGISTRY });
    expect(meta.scenes).toHaveLength(1);
    expect(meta.scenes[0].beats.length).toBeGreaterThan(0);
  });

  it("compiles a specific set and scopes zones and hero_props when opts.set is passed on a multi-set screenplay", () => {
    const multiSetPath = join(
      __dirname,
      "../../writer/output/oral_history_20261107_121313/finish_each_others.nss.md"
    );
    const src = readFileSync(multiSetPath, "utf8");
    const seattleSpec = compileSetSpecSource(src, { set: "seattle_law_office_interview", canonicalSetId: true });
    expect(seattleSpec.set_id).toBe("seattle_law_office_interview");
    expect(seattleSpec.zones.map((z) => z.id)).toEqual(["seattle_chair_zone"]);
    expect(seattleSpec.hero_props.map((p) => p.id)).toEqual([
      "FORECLOSURE_NOTICE",
      "LEGAL_PAD",
      "SILVER_PEN",
      "ESPRESSO_CUP",
    ]);

    const sunroomSpec = compileSetSpecSource(src, { set: "MAINE_COTTAGE_SUNROOM", canonicalSetId: true });
    expect(sunroomSpec.set_id).toBe("maine_cottage_sunroom_interview");
    expect(sunroomSpec.zones.map((z) => z.id)).toEqual(["sunroom_chair_zone"]);
    expect(sunroomSpec.hero_props.map((p) => p.id)).toEqual([
      "CARBON_WIRE_SLIP",
      "STONEWARE_TEACUP",
    ]);

    // Without opts.set, compileSetSpecSource returns primary set spec AND all set specs in spec.sets
    const allSetsSpec = compileSetSpecSource(src, { canonicalSetId: true });
    expect(allSetsSpec.set_id).toBe("maine_boatshed_interview");
    expect(allSetsSpec.sets).toBeDefined();
    expect(allSetsSpec.sets?.map((s) => s.set_id)).toEqual([
      "maine_boatshed_interview",
      "seattle_law_office_interview",
      "maine_cottage_sunroom_interview",
    ]);

    // compileFullSource populates standing_set_id on every scene
    const fullMeta = compileFullSource(src, { registry: [] });
    expect(fullMeta.scenes.length).toBeGreaterThan(1);
    const uniqueStandingSetIds = Array.from(new Set(fullMeta.scenes.map((sc) => sc.standing_set_id)));
    expect(uniqueStandingSetIds).toEqual([
      "maine_boatshed_interview",
      "seattle_law_office_interview",
      "maine_cottage_sunroom_interview",
    ]);
  });
});

describe("compile — strict gate", () => {
  it("throws CompileError when the script is not render-ready", () => {
    // remove a prop definition -> E002 -> compile must refuse
    const broken = fix("store_roundtrip.nss.md").replace(
      /\$TAKE_A_PENNY_JAR:.*\n/,
      ""
    );
    expect(() => compileSource(broken, { registry: REGISTRY })).toThrow(CompileError);
  });

  it("CompileError carries the blocking diagnostics", () => {
    const broken = fix("store_roundtrip.nss.md").replace(/\$TAKE_A_PENNY_JAR:.*\n/, "");
    try {
      compileSource(broken, { registry: REGISTRY });
      throw new Error("should have thrown");
    } catch (e) {
      expect(e).toBeInstanceOf(CompileError);
      expect((e as CompileError).diagnostics.some((d) => d.code === "E002")).toBe(true);
    }
  });
});

describe("compile-set-spec — zone furniture inference", () => {
  it("distinguishes briefing-room desks, spectator benches, podiums, and workbenches from interrogation tables", () => {
    const src = `Title: BRIEFING INFERENCE TEST
Author: Test
Format: NoosphereScreenplay v0.2

/*== CAST ==
@TARIQ
dna: Tall man in a charcoal suit.
presence: on_camera
== PROPS ==
$PODIUM_MIC: A microphone.
  placement: surface({presenter_zone}, center)
$BULK_ERASER: A degausser.
  placement: surface({rewind_station_zone}, center)
== ZONES ==
{detective_desk_1_zone}
  posture: seated
  furniture: detective desk 1 zone area
  facing: south
{seat_front_e_zone}
  posture: seated
  furniture: seat front e zone area
  facing: north
{presenter_zone}
  posture: standing
  furniture: presenter zone area
  facing: south
{rewind_station_zone}
  posture: standing
  furniture: rewind station zone area
  facing: south
== SETS ==
#MUNICIPAL_POLICE_BRIEFING_ROOM
  slug: INT. MUNICIPAL POLICE BRIEFING ROOM - DAY
  set_id: briefing_room
  desc: Institutional briefing room with raised presentation stage, tiered wooden spectator benches, and two lower detective workstations.
  size_m: [12.13, 10.4, 5.56]
  zones: {detective_desk_1_zone}, {seat_front_e_zone}, {presenter_zone}
#SUBTERRANEAN_ARCHIVAL_MEDIA_LAB
  slug: INT. SUBTERRANEAN ARCHIVAL MEDIA LAB - NIGHT
  set_id: vhs_media_lab
  desc: Cold media lab with reel-to-reel rewind benches.
  size_m: [6.9, 7.9, 3.4]
  zones: {rewind_station_zone}
==*/

#MUNICIPAL_POLICE_BRIEFING_ROOM
>> b1 | part: 1
  blocking:
    @TARIQ: {presenter_zone} standing
@TARIQ speaks.

#SUBTERRANEAN_ARCHIVAL_MEDIA_LAB
>> b2 | part: 2
@TARIQ checks $BULK_ERASER.
`;
    const spec = compileSetSpecSource(src, { registry: ["briefing_room", "vhs_media_lab"] });
    const briefing = spec.sets?.find((s) => s.set_id === "municipal_police_briefing_room");
    const lab = spec.sets?.find((s) => s.set_id === "subterranean_archival_media_lab");

    expect(briefing?.zones.find((z) => z.id === "detective_desk_1_zone")?.furniture).toBe("office chair at desk");
    expect(briefing?.zones.find((z) => z.id === "seat_front_e_zone")?.furniture).toBe("wooden spectator bench");
    expect(briefing?.zones.find((z) => z.id === "presenter_zone")?.furniture).toBe("standing floor space behind presentation podium");
    expect(lab?.zones.find((z) => z.id === "rewind_station_zone")?.furniture).toBe("standing floor space at equipment workbench");
    expect(JSON.stringify(spec)).not.toContain("interrogation table");
  });

  it("marks V.O./O.S. dialogue cues as off_screen and keeps narrator out of beat.characters", () => {
    const voSrc = fix("store_roundtrip.nss.md")
      .replace(
        "@LEO leans against the counter. @SARAH enters.",
        "@SARAH enters."
      )
      .replace(
        "LEO\nThat's a dollar fifty, ma'am.",
        "LEO (V.O.)\nThat's a dollar fifty, ma'am."
      );
    const full = compileFullSource(voSrc, { registry: REGISTRY });
    const beat = full.scenes[0].beats.find((b) => b.beat_id === "at_counter");
    expect(beat).toBeDefined();
    expect(beat!.dialogue).toHaveLength(1);
    expect(beat!.dialogue[0]).toMatchObject({
      speaker_id: "LEO",
      cue_extension: "V.O.",
      off_screen: true,
    });
    expect(beat!.characters).not.toContain("LEO");
  });

  it("replaces generic staging boilerplate furniture, scopes held(@CHAR) props to referencing sets, and merges multi-episode specs", () => {
    const ep1Src = `Title: EP1
Author: Test
Format: NoosphereScreenplay v0.2

/*== CAST ==
@SIMONE
  dna: Concierge in burgundy blazer.
@HANNAH
  dna: Woman in ivory dress.
== PROPS ==
$BOOK_IV: Leather-bound ledger open on desk.
  placement: held(@SIMONE)
$PEN: Fountain pen.
  placement: held(@SIMONE)
$CHAMPS_TRAY: Silver champagne tray.
  placement: surface({supper_table_zone})
== ZONES ==
{supper_table_zone}
  posture: seated
  furniture: primary staging area for supper table zone
{desk_forensics_zone}
  posture: standing
  furniture: primary staging area for desk forensics zone
== SETS ==
#PENTHOUSE_SUITE
  slug: INT. Penthouse Suite - NIGHT
  set_id: hotel_room
  desc: Penthouse salon.
  zones: {supper_table_zone}
#BACK_OFFICE
  slug: INT. Back Office - NIGHT
  set_id: executive_office
  desc: Back office.
  zones: {desk_forensics_zone}
==*/

#PENTHOUSE_SUITE
>> b1
  blocking:
    @HANNAH: {supper_table_zone} seated
    @SIMONE: {supper_table_zone} seated
@HANNAH sets $CHAMPS_TRAY down.

#BACK_OFFICE
>> b2
  blocking:
    @SIMONE: {desk_forensics_zone} standing
@SIMONE opens $BOOK_IV and signs with $PEN.
`;
    const ep2Src = `Title: EP2
Author: Test
Format: NoosphereScreenplay v0.2

/*== CAST ==
@HANNAH
  dna: Woman in ivory dress.
== PROPS ==
$WINE_BOTTLE: Vintage red wine bottle.
  placement: surface({booth_table_zone})
== ZONES ==
{supper_table_zone}
  posture: seated
  furniture: primary staging area for supper table zone
{credenza_phone_zone}
  posture: standing
  furniture: built-in credenza sideboard with telephone
{booth_table_zone}
  posture: seated
  furniture: primary staging area for booth table zone
== SETS ==
#PENTHOUSE_SUITE
  slug: INT. Penthouse Suite - NIGHT
  set_id: hotel_room
  desc: Penthouse salon.
  zones: {supper_table_zone}, {credenza_phone_zone}
#DINING_BOOTH
  slug: INT. Dining Booth - NIGHT
  set_id: restaurant_booth
  desc: Alcove booth.
  zones: {booth_table_zone}
==*/

#PENTHOUSE_SUITE
>> b1
  blocking:
    @HANNAH: {credenza_phone_zone} standing
@HANNAH speaks at {supper_table_zone}.

#DINING_BOOTH
>> b2
  blocking:
    @HANNAH: {booth_table_zone} seated
@HANNAH uncorks $WINE_BOTTLE.
`;

    const spec1 = compileSetSpecSource(ep1Src, { registry: ["hotel_room", "executive_office"] });
    const penthouse1 = spec1.sets?.find((s) => s.set_id === "penthouse_suite");
    const office1 = spec1.sets?.find((s) => s.set_id === "back_office");

    // Boilerplate "primary staging area for ..." must be replaced with concrete furniture
    expect(penthouse1?.zones.find((z) => z.id === "supper_table_zone")?.furniture).toBe("chair at table");
    expect(office1?.zones.find((z) => z.id === "desk_forensics_zone")?.furniture).toBe("clear standing floor space before desk");

    // held(@SIMONE) props referenced only in BACK_OFFICE must NOT leak into PENTHOUSE_SUITE
    expect(penthouse1?.hero_props.map((p) => p.id)).toEqual(["CHAMPS_TRAY"]);
    expect(office1?.hero_props.map((p) => p.id)).toEqual(["BOOK_IV", "PEN"]);

    // Multi-episode merge combines all 3 sets and unions zones per set
    const spec2 = compileSetSpecSource(ep2Src, { registry: ["hotel_room", "restaurant_booth"] });
    const merged = mergeCompiledSetSpecs([spec1, spec2]);
    expect(merged.sets?.map((s) => s.set_id)).toEqual(["penthouse_suite", "back_office", "dining_booth"]);
    const mergedPenthouse = merged.sets?.find((s) => s.set_id === "penthouse_suite");
    expect(mergedPenthouse?.zones.map((z) => z.id)).toEqual(["supper_table_zone", "credenza_phone_zone"]);
    expect(mergedPenthouse?.merged_episode_count).toBe(2);
    expect(mergedPenthouse?.hero_props.find((p) => p.id === "CHAMPS_TRAY")?.episode_appearances).toBe(1);
    const mergedBooth = merged.sets?.find((s) => s.set_id === "dining_booth");
    expect(mergedBooth?.merged_episode_count).toBe(2);
  });

  it("carries series_persists and episode_appearances across compileSetSpec and mergeCompiledSetSpecs", () => {
    const mkEp = (ep: number, extraProp: string) => `Title: S1E${ep}
Format: NoosphereScreenplay v0.2
/*== SERIES ==
  series_id: glass_house
  episode: ${ep}
  recurring_cast: [@LEAD]
  series_persists: [$LEDGER]

== CAST ==
@LEAD
  dna: Lead detective in trenchcoat
  scope: series

== PROPS ==
$LEDGER: leather bound ledger
  placement: surface({desk_zone})
  series_persists: true
${extraProp}

== ZONES ==
{desk_zone}
  posture: seated
  furniture: desk with chair

== SETS ==
#OFFICE
  slug: INT. OFFICE - NIGHT
  set_id: executive_office
  desc: Dark office.
  zones: {desk_zone}
==*/
#OFFICE
>> b1
  blocking:
    @LEAD: {desk_zone} seated
@LEAD opens $LEDGER and ${extraProp.split(":")[0]}.
`;
    const s1 = compileSetSpecSource(
      mkEp(1, "$EP1_NOTE: handwritten ep1 note\n  placement: surface({desk_zone})"),
      { registry: ["executive_office"] }
    );
    const s2 = compileSetSpecSource(
      mkEp(2, "$EP2_TICKET: ferry stub\n  placement: surface({desk_zone})"),
      { registry: ["executive_office"] }
    );
    const merged = mergeCompiledSetSpecs([s1, s2]);
    expect(merged.merged_episode_count).toBe(2);
    const ledger = merged.hero_props.find((p) => p.id === "LEDGER");
    const ep1Note = merged.hero_props.find((p) => p.id === "EP1_NOTE");
    expect(ledger?.series_persists).toBe(true);
    expect(ledger?.episode_appearances).toBe(2);
    expect(ep1Note?.series_persists).toBeUndefined();
    expect(ep1Note?.episode_appearances).toBe(1);
  });

  it("exposes title_page and scene lighting_preset, cinematic_trope, and lighting in compileFullSource", () => {
    const src = `Title: Nocturne
Author: Test
Format: NoosphereScreenplay v0.2
Cinematography Lock: Shot on 35mm Vision3 500T, warm tungsten practicals, deep slate shadows.

/*== CAST ==
@LEAD
  dna: Detective in charcoal wool coat.
== ZONES ==
{desk_zone}
  posture: seated
  furniture: executive desk with chair
== SETS ==
#OFFICE
  slug: INT. OFFICE - NIGHT
  set_id: executive_office
  desc: Dark walnut office at night.
  zones: {desk_zone}
  lighting_preset: moody_walnut_desk_lamp
  cinematic_trope: tabletop_forensics_command_post
  lighting:
    key: warm banker lamp
    contrast: 4:1
    film: 35mm Kodak Vision3 500T
==*/
#OFFICE
>> b1
  blocking:
    @LEAD: {desk_zone} seated
@LEAD reads the ledger.
`;
    const full = compileFullSource(src, { registry: ["executive_office"] });
    expect(full.title_page?.["Cinematography Lock"]).toBe(
      "Shot on 35mm Vision3 500T, warm tungsten practicals, deep slate shadows."
    );
    expect(full.scenes[0].lighting_preset).toBe("moody_walnut_desk_lamp");
    expect(full.scenes[0].cinematic_trope).toBe("tabletop_forensics_command_post");
    expect(full.scenes[0].lighting).toEqual({
      key: "warm banker lamp",
      contrast: "4:1",
      film: "35mm Kodak Vision3 500T",
    });
  });

  it("parses and compiles explicit pose: directives in == BLOCKING == regardless of order", () => {
    const src = `Title: PoseBlocking
Format: NoosphereScreenplay v0.2
/*== CAST ==
@ALICE
  dna: woman in blazer
  voice: a.wav
@BOB
  dna: man in shirt
  voice: b.wav
== ZONES ==
{desk_zone}
  posture: seated
  furniture: desk with chair
{door_zone}
  posture: standing
  furniture: doorway
== SETS ==
#OFFICE
  slug: INT. OFFICE - DAY
  set_id: executive_office
  desc: Quiet office.
  zones: {desk_zone}, {door_zone}
==*/
#OFFICE
>> b1
  blocking:
    @ALICE: {desk_zone} seated, pose: sitting_typing_at_desk, wardrobe: blazer, condition: alert
    @BOB: {door_zone} standing, scanning the room, condition: tired, pose: standing_arms_crossed, wardrobe: coat
@ALICE types. @BOB watches.
`;
    const full = compileFullSource(src, { registry: ["executive_office"] });
    const blk = full.scenes[0].beats[0].blocking!;
    expect(blk[0]).toMatchObject({
      character: "ALICE",
      start_zone: "desk_zone",
      posture: "seated",
      pose: "sitting_typing_at_desk",
      wardrobe: "blazer",
      condition: "alert",
    });
    expect(blk[0].action).toBeUndefined();
    expect(blk[1]).toMatchObject({
      character: "BOB",
      start_zone: "door_zone",
      posture: "standing",
      pose: "standing_arms_crossed",
      action: "scanning the room",
      wardrobe: "coat",
      condition: "tired",
    });
  });
});
