/**
 * compile.ts — Screenplay -> metadata.json (the authored layer).
 *
 * Scope boundary: this compiler emits ONLY what the screenplay authors —
 * characters, locations, props. It deliberately does NOT emit scene_bible,
 * relational_blocking, position_m, wall geometry, or shot lists. Those are the
 * DERIVED layer, produced downstream by the content-parser / archetype matcher
 * from blocking intent (axis/zones) plus the standing-set registry. Emitting
 * coordinates here would weld the writing format to render geometry — exactly
 * the coupling we set out to avoid.
 *
 * Always lint() first; compile() assumes a render-ready doc. It throws if the
 * doc still has errors, so a malformed script can never silently produce
 * partial metadata.
 */
import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { parse, ParsedDoc } from "./parser";
import { lint, LintOptions } from "./linter";
import type { Coverage } from "./schema";
import { LIGHTING_STATE_VALUE_RE } from "./schema";

export interface MetaCharacter {
  id: string;
  dna_prompt: string;
  presence?: string;
  identity?: string;
  scope?: string;
  render_fidelity?: string;
  audio_bed?: {
    claimed?: string;
    actual?: string;
  };
  sex?: string;
  age?: string;
  voice_ref_wav?: string;
  voice_profile?: string;
  wardrobe_default?: string;
  engine?: string;
  tics?: string;
  mask_crack?: string;
  gait?: string;
  business_default?: string;
  softening_target?: string;
  acting_profile?: string;
}
export interface MetaLocation {
  id: string;
  location_prompt: string;
}
export interface MetaProp {
  id: string;
  prompt: string;
  persists?: boolean;
  series_persists?: boolean;
  role?: string;
  hero?: boolean;
  clue?: boolean;
  states?: Record<string, string>;
  series_states?: Record<string, string>;
  placement?: {
    type: string;
    zone?: string;
    surface?: string;
    character?: string;
  } | string;
}
export interface MetaCamera {
  id: string;
  mount: string;
  lens?: string;
  tilt?: string;
  mode?: string;
  degradation?: string;
  osd?: string;
}
export interface MetaLoop {
  trigger: string;
  reset_state?: Record<string, string>;
  persists?: string[];
  anchors?: string;
}
export interface MetaGraphic {
  id: string;
  kind: string;
  position?: string;
  style?: string;
  source?: string;
}
export interface MetaMotif {
  id: string;
  dna: string;
}
export interface MetaSeries {
  series_id: string;
  episode: number | string;
  standing_set?: string;
  recurring_cast?: string[];
  series_persists?: string[];
  series_anchors?: string;
}
export interface MetaTransitionDirective {
  type: string;
  body?: string;
  compiles_to: string;
  line: number;
  beat?: string;
}
/** Explicit camera-coverage requirements declared in `== COVERAGE ==`. */
export interface MetaCoverage {
  /** Character ID (no sigil) the requirements apply to; absent = all shots. */
  subject?: string;
  min_shots?: number;
  shot_sizes?: Coverage["shot_sizes"];
  heights?: Coverage["heights"];
  orientations?: Coverage["orientations"];
}
export interface Metadata {
  characters: MetaCharacter[];
  locations: MetaLocation[];
  props: MetaProp[];
  cameras?: MetaCamera[];
  loop?: MetaLoop;
  graphics?: MetaGraphic[];
  motifs?: MetaMotif[];
  series?: MetaSeries;
  transition_directives?: MetaTransitionDirective[];
  coverage?: MetaCoverage;
}

export class CompileError extends Error {
  constructor(public diagnostics: { code: string; entity: string; line: number }[]) {
    super(
      `cannot compile: ${diagnostics.length} unresolved error(s) — ` +
        diagnostics.map((d) => `${d.code} ${d.entity}@${d.line}`).join(", ")
    );
    this.name = "CompileError";
  }
}

export interface CompileOptions extends LintOptions {
  /** Skip the internal lint gate (use only if you've already linted). */
  skipLint?: boolean;
  /** Target set key (#SET_NAME) or set_id when compiling a multi-set screenplay. */
  set?: string;
  /** Keep the canonical shared standing-set set_id instead of scoping to #SET_NAME. */
  canonicalSetId?: boolean;
}

export function compileSource(src: string, opts: CompileOptions = {}): Metadata {
  return compile(parse(src), opts);
}

function synthesizeActingProfile(id: string, f: Record<string, unknown>): string | undefined {
  const parts: string[] = [];
  if (f.engine) {
    parts.push(`Character acting as ${id}. Engine: ${f.engine}.`);
  } else {
    parts.push(`Character acting as ${id}.`);
  }
  if (f.voice_profile) parts.push(`Vocal profile: ${f.voice_profile}.`);
  if (f.tics) parts.push(`Key physical habits and tics: ${f.tics}.`);
  if (f.gait) parts.push(`Walking style: ${f.gait}.`);
  if (f.business_default) parts.push(`Default business: ${f.business_default}.`);
  if (f.mask_crack) parts.push(`${f.mask_crack.toString().trim()}`);
  if (f.softening_target) parts.push(`Softening target: ${f.softening_target}.`);

  if (parts.length <= 1 && !f.engine && !f.tics && !f.mask_crack && !f.gait && !f.business_default && !f.softening_target && !f.voice_profile) {
    return undefined;
  }
  return parts.join(" ");
}

export function compile(doc: ParsedDoc, opts: CompileOptions = {}): Metadata {
  if (!opts.skipLint) {
    const result = lint(doc, opts);
    if (!result.render_ready) {
      throw new CompileError(
        result.errors.map((e) => ({ code: e.code, entity: e.entity, line: e.line }))
      );
    }
  }

  // Cast — name -> id, dna -> dna_prompt, voice -> voice_ref_wav
  const characters: MetaCharacter[] = Object.entries(doc.cast).map(
    ([id, entry]) => {
      const f = entry.fields as Record<string, unknown>;
      const c: MetaCharacter = {
        id,
        dna_prompt: (f.dna as string) || (f.presence ? `Voice-only caller ${id}` : id),
      };
      if (f.presence) c.presence = f.presence as string;
      if (f.identity) c.identity = f.identity as string;
      if (f.scope) c.scope = f.scope as string;
      if (f.render_fidelity) c.render_fidelity = f.render_fidelity as string;
      if (f.audio_bed) c.audio_bed = f.audio_bed as any;
      if (f.sex) c.sex = f.sex as string;
      if (f.age) c.age = f.age as string;
      if (f.voice) c.voice_ref_wav = f.voice as string;
      if (f.voice_profile) c.voice_profile = f.voice_profile as string;
      if (f.wardrobe_default) c.wardrobe_default = f.wardrobe_default as string;
      if (f.engine) c.engine = f.engine as string;
      if (f.tics) c.tics = f.tics as string;
      if (f.mask_crack) c.mask_crack = f.mask_crack as string;
      if (f.gait) c.gait = f.gait as string;
      if (f.business_default) c.business_default = f.business_default as string;
      if (f.softening_target) c.softening_target = f.softening_target as string;

      const actingProfile = synthesizeActingProfile(id, f);
      if (actingProfile) c.acting_profile = actingProfile;

      return c;
    }
  );

  // Sets — slug -> id (the location_id matching director sequences), desc -> location_prompt
  const locations: MetaLocation[] = Object.values(doc.sets).map((entry) => {
    const f = entry.fields as Record<string, unknown>;
    return {
      id: f.slug as string,
      location_prompt: f.desc as string,
    };
  });

  // Props — id + prompt + persists + states
  const props: MetaProp[] = Object.entries(doc.props).map(([id, entry]) => {
    const p: MetaProp = { id, prompt: entry.prompt };
    if (entry.placement) p.placement = entry.placement;
    if (entry.persists !== undefined) p.persists = entry.persists;
    if (entry.series_persists !== undefined) p.series_persists = entry.series_persists;
    if (entry.role !== undefined) p.role = entry.role;
    if (entry.hero !== undefined) p.hero = entry.hero;
    if (entry.clue !== undefined) p.clue = entry.clue;
    if (entry.states) p.states = entry.states;
    if (entry.series_states) p.series_states = entry.series_states;
    return p;
  });

  const cameras: MetaCamera[] = Object.entries(doc.cameras).map(([id, entry]) => {
    const f = entry.fields as Record<string, unknown>;
    const cam: MetaCamera = {
      id,
      mount: f.mount as string,
    };
    if (f.lens) cam.lens = f.lens as string;
    if (f.tilt) cam.tilt = f.tilt as string;
    if (f.mode) cam.mode = f.mode as string;
    if (f.degradation) cam.degradation = f.degradation as string;
    if (f.osd) cam.osd = f.osd as string;
    return cam;
  });

  const loop: MetaLoop | undefined = doc.loop
    ? {
        trigger: doc.loop.fields.trigger as string,
        ...(doc.loop.fields.reset_state ? { reset_state: doc.loop.fields.reset_state as Record<string, string> } : {}),
        ...(doc.loop.fields.persists ? { persists: doc.loop.fields.persists as string[] } : {}),
        ...(doc.loop.fields.anchors ? { anchors: doc.loop.fields.anchors as string } : {}),
      }
    : undefined;

  const graphics: MetaGraphic[] = Object.entries(doc.graphics || {}).map(([id, entry]) => {
    const f = entry.fields as Record<string, unknown>;
    const g: MetaGraphic = {
      id,
      kind: f.kind as string,
    };
    if (f.position) g.position = f.position as string;
    if (f.style) g.style = f.style as string;
    if (f.source) g.source = f.source as string;
    return g;
  });

  const motifs: MetaMotif[] = Object.entries(doc.motifs || {}).map(([id, entry]) => {
    const f = entry.fields as Record<string, unknown>;
    const m: MetaMotif = {
      id,
      dna: (f.dna as string) || "",
    };
    return m;
  });

  const series: MetaSeries | undefined = doc.series
    ? {
        series_id: doc.series.fields.series_id as string,
        episode: (typeof doc.series.fields.episode === "number" || !isNaN(Number(doc.series.fields.episode)))
          ? Number(doc.series.fields.episode)
          : (doc.series.fields.episode as string),
        ...(doc.series.fields.standing_set ? { standing_set: doc.series.fields.standing_set as string } : {}),
        ...(doc.series.fields.recurring_cast ? { recurring_cast: (Array.isArray(doc.series.fields.recurring_cast) ? doc.series.fields.recurring_cast : [doc.series.fields.recurring_cast]) as string[] } : {}),
        ...(doc.series.fields.series_persists ? { series_persists: (Array.isArray(doc.series.fields.series_persists) ? doc.series.fields.series_persists : [doc.series.fields.series_persists]) as string[] } : {}),
        ...(doc.series.fields.series_anchors ? { series_anchors: doc.series.fields.series_anchors as string } : {}),
      }
    : undefined;

  const transition_directives: MetaTransitionDirective[] = doc.transitionDirectives.map((t) => ({
    type: t.type,
    ...(t.body ? { body: t.body } : {}),
    compiles_to: t.compiles_to,
    line: t.line,
    ...(t.beat ? { beat: t.beat } : {}),
  }));

  // Lint has validated the coverage fields against CoverageSchema at this point.
  const coverageFields = doc.coverage?.fields as Coverage | undefined;
  const coverage: MetaCoverage | undefined = coverageFields
    ? {
        ...(coverageFields.subject ? { subject: coverageFields.subject.replace(/^@/, "") } : {}),
        ...(coverageFields.min_shots !== undefined ? { min_shots: coverageFields.min_shots } : {}),
        ...(coverageFields.shot_sizes ? { shot_sizes: coverageFields.shot_sizes } : {}),
        ...(coverageFields.heights ? { heights: coverageFields.heights } : {}),
        ...(coverageFields.orientations ? { orientations: coverageFields.orientations } : {}),
      }
    : undefined;

  return {
    characters,
    locations,
    props,
    ...(cameras.length > 0 ? { cameras } : {}),
    ...(loop ? { loop } : {}),
    ...(graphics.length > 0 ? { graphics } : {}),
    ...(motifs.length > 0 ? { motifs } : {}),
    ...(series ? { series } : {}),
    ...(transition_directives.length > 0 ? { transition_directives } : {}),
    ...(coverage ? { coverage } : {}),
  };
}

export interface MetaDialogue {
  speaker_id: string;
  cue_extension?: string;
  off_screen?: boolean;
  parenthetical?: string;
  text: string;
  line: number;
}

export interface MetaBeatBlocking {
  character: string;
  start_zone: string;
  end_zone?: string;
  posture: string;
  pose?: string;
  action?: string;
  wardrobe?: string;
  condition?: string;
}

export interface MetaBeat {
  beat_id: string;
  part?: number;
  line: number;
  directives: Record<string, string>;
  blocking?: MetaBeatBlocking[];
  action_blocks: string[];
  dialogue: MetaDialogue[];
  characters: string[];
  props: string[];
  motifs?: string[];
  zones: string[];
  axis_of_action?: {
    actor_a: string;
    actor_b: string;
    side_for_coverage: string;
  };
}

export interface MetaScene {
  scene_id: string;
  location_id: string; // The slug, e.g. "INT. NEON MART - NIGHT"
  set_id: string;      // The set ID, e.g. "NEON_MART"
  standing_set_id?: string; // The 3D standing set ID, e.g. "maine_boatshed_interview"
  set_zones?: string[]; // Declared zone IDs belonging to this scene's set
  lighting_preset?: string;
  cinematic_trope?: string;
  lighting?: Record<string, string>;
  line: number;
  beats: MetaBeat[];
}

function parseDeclaredZoneSet(rawZones: unknown): Set<string> {
  const out = new Set<string>();
  const items = Array.isArray(rawZones)
    ? rawZones
    : typeof rawZones === "string"
      ? rawZones.replace(/^\[|\]$/g, "").split(",")
      : [];
  for (const item of items) {
    const clean = String(item).trim().replace(/^\{|\}$/g, "");
    if (clean) out.add(clean);
  }
  return out;
}

export interface MetaZone {
  id: string;
  posture: string;
  furniture: string;
  facing?: string;
  wall?: string;
  role?: string;
}

export interface FullMetadata extends Metadata {
  title_page?: Record<string, string>;
  zones?: MetaZone[];
  scenes: MetaScene[];
}

export function compileFullSource(src: string, opts: CompileOptions = {}): FullMetadata {
  return compileFull(parse(src), opts);
}

export function compileFull(doc: ParsedDoc, opts: CompileOptions = {}): FullMetadata {
  const baseMeta = compile(doc, opts);

  const zones: MetaZone[] = Object.entries(doc.zones).map(([id, entry]) => {
    const f = entry.fields as Record<string, unknown>;
    const z: MetaZone = {
      id,
      posture: f.posture as string,
      furniture: f.furniture as string,
    };
    if (f.facing) z.facing = f.facing as string;
    if (f.wall) z.wall = f.wall as string;
    if (f.role) z.role = f.role as string;
    return z;
  });

  const scenes: MetaScene[] = doc.scenes.map((scene, sceneIdx) => {
    const setEntry = doc.sets[scene.setRef];
    const slug = setEntry ? (setEntry.fields.slug as string) : scene.setRef;
    const sceneId = `scene_${String(sceneIdx + 1).padStart(2, "0")}`;

    const beats: MetaBeat[] = scene.beats.map((beat, beatIdx) => {
      const beatId = beat.label || `beat_${beatIdx + 1}`;

      // Calculate line range for this beat
      const startLine = beat.line;
      let endLine = Infinity;
      if (beatIdx < scene.beats.length - 1) {
        endLine = scene.beats[beatIdx + 1].line - 1;
      } else {
        const nextScene = doc.scenes[sceneIdx + 1];
        if (nextScene) {
          endLine = nextScene.line - 1;
        }
      }

      // Filter refs within range
      const beatRefs = doc.refs.filter(
        (r) => r.line >= startLine && r.line <= endLine
      );

      const characters = new Set<string>();
      const props = new Set<string>();
      const motifsSet = new Set<string>();
      const zones = new Set<string>();

      for (const ref of beatRefs) {
        if (ref.sigil === "@") {
          if (ref.context === "cue" && ref.offScreen === true) continue;
          characters.add(ref.name);
        }
        else if (ref.sigil === "$") props.add(ref.name);
        else if (ref.sigil === "&") motifsSet.add(ref.name);
        else if (ref.sigil === "{") zones.add(ref.name);
      }

      const dialogue: MetaDialogue[] = beat.dialogue.map((d) => {
        if (!d.offScreen) {
          characters.add(d.speaker);
        }
        return {
          speaker_id: d.speaker,
          ...(d.cueExtension ? { cue_extension: d.cueExtension } : {}),
          ...(d.offScreen ? { off_screen: true } : {}),
          parenthetical: d.parenthetical,
          text: sanitizeDialogueText(d.text),
          line: d.line,
        };
      });

      let axis_of_action: MetaBeat["axis_of_action"] = undefined;
      if (beat.directives.axis) {
        const parts = beat.directives.axis.split("<->").map((p) => p.trim());
        if (parts.length === 2) {
          axis_of_action = {
            actor_a: parts[0],
            actor_b: parts[1],
            side_for_coverage: beat.directives.a_side || "",
          };
        }
      }

      const blocking: MetaBeatBlocking[] | undefined = beat.blocking
        ? beat.blocking.map((blk) => {
            const res: MetaBeatBlocking = {
              character: blk.character,
              start_zone: blk.start_zone,
              posture: blk.posture,
            };
            if (blk.end_zone) res.end_zone = blk.end_zone;
            if (blk.pose) res.pose = blk.pose;
            if (blk.action) res.action = blk.action;
            if (blk.wardrobe) res.wardrobe = blk.wardrobe;
            if (blk.condition) res.condition = blk.condition;
            return res;
          })
        : undefined;

      const partNum = beat.directives.part ? parseInt(beat.directives.part, 10) : undefined;
      return {
        beat_id: beatId,
        ...(partNum !== undefined && !isNaN(partNum) ? { part: partNum } : {}),
        line: beat.line,
        directives: beat.directives,
        ...(blocking ? { blocking } : {}),
        action_blocks: beat.actionBlocks,
        dialogue,
        characters: Array.from(characters),
        props: Array.from(props),
        ...(motifsSet.size > 0 ? { motifs: Array.from(motifsSet) } : {}),
        zones: Array.from(zones),
        axis_of_action,
      };
    });

    const standingSetId =
      setEntry && typeof setEntry.fields?.set_id === "string" && setEntry.fields.set_id.trim()
        ? setEntry.fields.set_id.trim()
        : undefined;
    const setZones = Array.from(parseDeclaredZoneSet(setEntry?.fields?.zones));
    const lightingPreset =
      setEntry && typeof setEntry.fields?.lighting_preset === "string" && setEntry.fields.lighting_preset.trim()
        ? setEntry.fields.lighting_preset.trim()
        : undefined;
    const cinematicTrope =
      setEntry && typeof setEntry.fields?.cinematic_trope === "string" && setEntry.fields.cinematic_trope.trim()
        ? setEntry.fields.cinematic_trope.trim()
        : undefined;
    const rawLighting = setEntry?.fields?.lighting;
    let lighting: Record<string, string> | undefined;
    if (rawLighting && typeof rawLighting === "object" && !Array.isArray(rawLighting)) {
      const cleaned: Record<string, string> = {};
      for (const [k, v] of Object.entries(rawLighting as Record<string, unknown>)) {
        if (typeof v === "string" && v.trim()) {
          cleaned[k] = v.trim();
        }
      }
      if (Object.keys(cleaned).length > 0) {
        lighting = cleaned;
      }
    }

    return {
      scene_id: sceneId,
      location_id: slug,
      set_id: scene.setRef,
      ...(standingSetId ? { standing_set_id: standingSetId } : {}),
      ...(setZones.length > 0 ? { set_zones: setZones } : {}),
      ...(lightingPreset ? { lighting_preset: lightingPreset } : {}),
      ...(cinematicTrope ? { cinematic_trope: cinematicTrope } : {}),
      ...(lighting ? { lighting } : {}),
      line: scene.line,
      beats,
    };
  });

  // Promote characters who only ever speak off-screen (V.O./O.S.) and are never blocked,
  // spoken on-screen, or tagged via @CHAR in action blocks to presence: "voice_only".
  const blockedChars = new Set<string>();
  const onScreenSpeakers = new Set<string>();
  const offScreenSpeakers = new Set<string>();
  const actionMentioned = new Set<string>();
  for (const scene of scenes) {
    for (const beat of scene.beats) {
      for (const blk of beat.blocking || []) {
        if (blk.character) blockedChars.add(blk.character.toUpperCase());
      }
      for (const dlg of beat.dialogue || []) {
        const spk = (dlg.speaker_id || "").toUpperCase();
        if (!spk) continue;
        if (dlg.off_screen) offScreenSpeakers.add(spk);
        else onScreenSpeakers.add(spk);
      }
      for (const block of beat.action_blocks || []) {
        const matches = block.matchAll(/@([A-Z][A-Z0-9_]*)/g);
        for (const m of matches) {
          actionMentioned.add(m[1].toUpperCase());
        }
      }
    }
  }
  for (const c of baseMeta.characters) {
    const cid = c.id.toUpperCase();
    if (
      !c.presence &&
      offScreenSpeakers.has(cid) &&
      !onScreenSpeakers.has(cid) &&
      !blockedChars.has(cid) &&
      !actionMentioned.has(cid)
    ) {
      c.presence = "voice_only";
    }
  }

  return {
    ...baseMeta,
    ...(Object.keys(doc.titlePage || {}).length > 0 ? { title_page: { ...doc.titlePage } } : {}),
    ...(zones.length > 0 ? { zones } : {}),
    scenes,
  };
}

export function sanitizeDialogueText(text: string): string {
  return text.replace(/\$([A-Z][A-Z0-9_]*)/g, (_match, name: string) => {
    return name.toLowerCase().replace(/_/g, " ");
  });
}

export interface CompiledSetSpec {
  set_id: string;
  layout_blueprint?: string;
  slug?: string;
  description?: string;
  dimensions_m: number[];
  explicit_dimensions?: boolean;
  walls: Record<string, string>;
  zones: MetaZone[];
  conversational_axes?: Array<{ zone_a: string; zone_b: string }>;
  hero_props: {
    id: string;
    prompt?: string;
    placement: any;
    role?: string;
    clue?: boolean;
    hero?: boolean;
    series_persists?: boolean;
    episode_appearances?: number;
  }[];
  merged_episode_count?: number;
  lighting: Record<string, string>;
  lighting_states?: CompiledLightingState[];
  compatible_archetypes: string[];
  cinematic_trope?: string;
  lighting_preset?: string;
  dressing_kits?: string[];
  sets?: CompiledSetSpec[];
}

export interface CompiledLightingState {
  id: string;
  window_kelvin: number;
  exterior: "day" | "dusk" | "night";
}

/** Converts the linted `lighting_states:` block into ordered, typed state objects. */
export function compileLightingStates(raw: unknown): CompiledLightingState[] | undefined {
  if (!raw || typeof raw !== "object") return undefined;
  const states: CompiledLightingState[] = [];
  for (const [id, value] of Object.entries(raw as Record<string, unknown>)) {
    const m = typeof value === "string" ? value.trim().match(LIGHTING_STATE_VALUE_RE) : null;
    if (!m) continue; // malformed entries are reported by the linter (E011)
    states.push({ id, window_kelvin: Number(m[1]), exterior: m[2] as CompiledLightingState["exterior"] });
  }
  return states.length ? states : undefined;
}

export interface LocationLayoutBlueprint {
  location_type: string;
  aliases: string[];
  canonical_action_zones?: Array<{
    id: string;
    aliases?: string[];
    facing?: string;
    posture?: string;
  }>;
}

let _layoutsCache: Record<string, LocationLayoutBlueprint> | null = null;

export function getLocationLayouts(): Record<string, LocationLayoutBlueprint> {
  if (_layoutsCache) return _layoutsCache;
  const candidates = [
    resolve(process.cwd(), "references/location_layouts.json"),
    resolve(__dirname, "../../references/location_layouts.json"),
    resolve(__dirname, "../../../references/location_layouts.json"),
  ];
  for (const c of candidates) {
    if (existsSync(c)) {
      try {
        const raw = JSON.parse(readFileSync(c, "utf8"));
        _layoutsCache = raw.layouts || {};
        return _layoutsCache!;
      } catch {
        // ignore parse error
      }
    }
  }
  _layoutsCache = {};
  return _layoutsCache;
}

export function findLayoutBlueprint(setId: string): LocationLayoutBlueprint | undefined {
  const layouts = getLocationLayouts();
  if (!setId) return undefined;
  const target = setId.trim().toLowerCase();
  if (layouts[target]) return layouts[target];
  for (const [, bp] of Object.entries(layouts)) {
    const aliases = (bp.aliases || []).map((a) => a.toLowerCase());
    if (aliases.includes(target) || aliases.some((a) => target.includes(a) || a.includes(target))) {
      return bp;
    }
  }
  return undefined;
}

const OPPOSITE_CARDINAL: Record<string, string> = {
  north: "south",
  south: "north",
  east: "west",
  west: "east",
};

const WALL_FIXTURE_KEYWORDS = new Set([
  "console", "panel", "viewport", "porthole", "window", "telemetry",
  "monitor", "screen", "terminal", "switchboard", "dashboard",
  "instrument", "chalkboard", "whiteboard", "display", "radar",
  "sonar", "workbench",
]);

const WALL_FIXTURE_SYNONYMS: Record<string, string[]> = {
  viewport: ["viewport", "porthole"],
  porthole: ["porthole", "viewport"],
  instrument: ["instrument", "console", "telemetry", "panel"],
  panel: ["panel", "console", "telemetry", "instrument"],
  console: ["console", "telemetry", "panel", "instrument"],
  telemetry: ["telemetry", "console", "panel", "instrument"],
};

function escapeRegExp(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function inferWallFixtureFacing(
  zoneId: string,
  walls?: Record<string, string>
): string | undefined {
  if (!zoneId || !walls) return undefined;
  const tokens = zoneId
    .toLowerCase()
    .split(/[^a-z0-9]+/)
    .filter((t) => WALL_FIXTURE_KEYWORDS.has(t));
  if (tokens.length === 0) return undefined;

  const searchTerms = new Set<string>();
  for (const tok of tokens) {
    searchTerms.add(tok);
    for (const syn of WALL_FIXTURE_SYNONYMS[tok] || []) {
      searchTerms.add(syn);
    }
  }
  const re = new RegExp(
    `\\b(?:${[...searchTerms].sort().map(escapeRegExp).join("|")})(?:s|es)?\\b`
  );
  const matched = (["north", "south", "east", "west"] as const).filter((side) => {
    const desc = walls[side];
    return typeof desc === "string" && re.test(desc.toLowerCase());
  });
  return matched.length === 1 ? matched[0] : undefined;
}

export function auditAndNormalizeZones(
  zones: MetaZone[],
  setId: string,
  walls?: Record<string, string>
): MetaZone[] {
  const bp = findLayoutBlueprint(setId);
  const isOffice =
    bp?.location_type === "executive_office" ||
    ["office", "captain", "chambers", "study"].some((k) => setId.toLowerCase().includes(k));

  return zones.map((z) => {
    const res: MetaZone = { ...z };
    const zid = (z.id || "").toLowerCase();
    let facing = (z.facing || "").toLowerCase();
    let matchedCanonical = false;

    // 1. Check blueprint canonical action zones
    if (bp?.canonical_action_zones) {
      for (const caz of bp.canonical_action_zones) {
        const cazId = caz.id.toLowerCase();
        const aliases = (caz.aliases || []).map((a) => a.toLowerCase());
        if (zid === cazId || aliases.includes(zid) || [cazId, ...aliases].some((a) => zid.includes(a))) {
          if (caz.facing) {
            facing = caz.facing.toLowerCase();
            matchedCanonical = true;
            break;
          }
        }
      }
    }

    // 2. Audit known antipatterns
    if (!matchedCanonical && isOffice) {
      if (["captain_at_desk", "host_at_desk", "exec_at_desk", "at_desk"].some((k) => zid.includes(k))) {
        if (!facing || facing === "north") {
          facing = "south";
        }
      } else if (zid.includes("visitor") || zid.includes("guest")) {
        if (facing === "east" || facing === "west" || !facing) {
          facing = "north";
        }
      } else if (zid.includes("before_desk")) {
        if (facing === "south" || !facing) {
          facing = "north";
        }
      }
    }

    if (!matchedCanonical && (z.posture || "").toLowerCase() === "standing" && walls) {
      const targetWall = inferWallFixtureFacing(zid, walls);
      if (targetWall && (!facing || facing === OPPOSITE_CARDINAL[targetWall])) {
        facing = targetWall;
      }
    }

    if (facing) {
      res.facing = facing;
    }
    return res;
  });
}

let _canonicalStandingSetsCache: Set<string> | null = null;

function getCanonicalStandingSetIds(): Set<string> {
  if (_canonicalStandingSetsCache) return _canonicalStandingSetsCache;
  const candidates = [
    resolve(process.cwd(), "blender/standing_sets_catalog.json"),
    resolve(__dirname, "../../blender/standing_sets_catalog.json"),
    resolve(__dirname, "../../../blender/standing_sets_catalog.json"),
  ];
  for (const c of candidates) {
    if (existsSync(c)) {
      try {
        const raw = JSON.parse(readFileSync(c, "utf8"));
        const ids: string[] = Array.isArray(raw.sets)
          ? raw.sets.map((s: any) => String(s.id || s.set_id || "").toLowerCase()).filter(Boolean)
          : Object.keys(raw.sets || {}).map((k) => k.toLowerCase());
        _canonicalStandingSetsCache = new Set(ids);
        return _canonicalStandingSetsCache;
      } catch {
        // ignore parse error
      }
    }
  }
  _canonicalStandingSetsCache = new Set();
  return _canonicalStandingSetsCache;
}

export function inferZoneFurniture(zone: MetaZone, contextHint = ""): string {
  const rawFurn = (zone.furniture || "").trim();
  const idClean = (zone.id || "")
    .toLowerCase()
    .replace(/^\{|\}$/g, "")
    .replace(/_zone$/, "")
    .replace(/_/g, " ")
    .trim();
  const furnComparable = rawFurn
    .toLowerCase()
    .replace(/_/g, " ")
    .replace(/\b(zone|area|spot|position)\b/g, "")
    .replace(/\s+/g, " ")
    .trim();

  const isGenericBoilerplate =
    /^primary staging area for\b/i.test(rawFurn) ||
    /^clear standing floor space at\b/i.test(rawFurn);

  if (
    !isGenericBoilerplate &&
    furnComparable &&
    furnComparable !== idClean &&
    furnComparable !== (zone.id || "").toLowerCase().replace(/_/g, " ").trim()
  ) {
    return rawFurn;
  }

  const zid = (zone.id || "").toLowerCase();
  const posture = (zone.posture || "").toLowerCase();
  const ctx = `${contextHint} ${zid}`.toLowerCase();

  if (posture === "seated") {
    const isInterrogationRoom =
      /\b(interrogat|holding|detention|custody|suspect|customs)\b/.test(ctx) ||
      zid.includes("suspect") ||
      zid.includes("interrogat");
    if (zid.includes("desk") || zid.includes("captain") || zid.includes("exec") || zid.includes("operator") || zid.includes("comms")) {
      return "office chair at desk";
    }
    if (isInterrogationRoom) {
      return "institutional metal chair at interrogation table";
    }
    if (zid.includes("sofa") || zid.includes("couch")) {
      return "upholstered sofa";
    }
    if (zid.includes("booth")) {
      return "upholstered booth bench and table";
    }
    if (zid.includes("bar") || zid.includes("stool")) {
      return "bar stool at counter";
    }
    if ((zid.includes("seat") || zid.includes("bench")) && /\b(bench|benches|briefing|tiered|spectator|pew)\b/.test(ctx)) {
      return "wooden spectator bench";
    }
    return "chair at table";
  }

  if (zid.includes("door") || zid.includes("entry") || zid.includes("exit")) {
    return "clear floor space inside entrance door";
  }
  if (zid.includes("table")) {
    return "clear standing floor space beside table";
  }
  if (zid.includes("desk")) {
    return "clear standing floor space before desk";
  }
  if (zid.includes("mirror") || zid.includes("window")) {
    return "clear standing floor space before observation glass";
  }
  if (zid.includes("corner")) {
    return "open corner floor space";
  }
  if (zid.includes("counter")) {
    return "clear floor space at counter";
  }
  if (zid.includes("switchboard") || zid.includes("console")) {
    return "vintage switchboard console along wall";
  }
  if (zid.includes("credenza") || zid.includes("sideboard") || zid.includes("phone")) {
    return "built-in credenza sideboard with telephone";
  }
  if (zid.includes("archive") || zid.includes("ledger") || zid.includes("shelf") || zid.includes("bookcase")) {
    return "floor-to-ceiling ledger bookshelves";
  }
  if (zid.includes("cart")) {
    return "rolling silver tea and service cart";
  }
  if (zid.includes("foyer") || zid.includes("alcove")) {
    return "recessed entry foyer and doorway";
  }
  if (zid.includes("hearth")) {
    return "fireside hearth and seating area";
  }
  if (zid.includes("cabin_center") || zid === "center" || zid.includes("center_zone")) {
    return "open center cabin floor space";
  }
  if (zid.includes("control_panel") || zid.includes("elevator") || zid.includes("cabin")) {
    return "brass elevator control panel and rail";
  }
  if (zid.includes("presenter") || zid.includes("podium") || zid.includes("lectern")) {
    return "standing floor space behind presentation podium";
  }
  if (zid.includes("rewind") || zid.includes("workbench") || zid.includes("station")) {
    return "standing floor space at equipment workbench";
  }
  return "clear standing floor space";
}

function extractConversationalAxes(
  scenes: MetaScene[],
  validZoneIds: Set<string>
): Array<{ zone_a: string; zone_b: string }> {
  const seen = new Set<string>();
  const axes: Array<{ zone_a: string; zone_b: string }> = [];
  const lastZoneByChar = new Map<string, string>();

  const recordPair = (za?: string, zb?: string) => {
    if (!za || !zb || za === zb) return;
    if (validZoneIds.size > 0 && (!validZoneIds.has(za) || !validZoneIds.has(zb))) return;
    const key = [za, zb].sort().join("<->");
    if (seen.has(key)) return;
    seen.add(key);
    axes.push({ zone_a: za, zone_b: zb });
  };

  for (const scene of scenes) {
    for (const beat of scene.beats) {
      if (beat.blocking) {
        for (const blk of beat.blocking) {
          const targetZone = blk.end_zone || blk.start_zone;
          if (blk.character && targetZone) {
            lastZoneByChar.set(blk.character, targetZone);
          }
          if (blk.start_zone && blk.end_zone && blk.start_zone !== blk.end_zone && beat.axis_of_action) {
            const otherActor =
              beat.axis_of_action.actor_a === blk.character
                ? beat.axis_of_action.actor_b
                : beat.axis_of_action.actor_b === blk.character
                  ? beat.axis_of_action.actor_a
                  : undefined;
            if (otherActor) {
              recordPair(blk.start_zone, lastZoneByChar.get(otherActor));
            }
          }
        }
      }
      if (beat.axis_of_action) {
        const za = lastZoneByChar.get(beat.axis_of_action.actor_a);
        const zb = lastZoneByChar.get(beat.axis_of_action.actor_b);
        recordPair(za, zb);
      }
    }
  }
  return axes;
}

export function compileSetSpecSource(src: string, opts: CompileOptions = {}): CompiledSetSpec {
  return compileSetSpec(parse(src), opts);
}

export function compileSetSpec(doc: ParsedDoc, opts: CompileOptions = {}): CompiledSetSpec {
  const full = compileFull(doc, opts);
  const setEntries = Object.entries(doc.sets);
  let selectedKey = setEntries[0]?.[0];
  let setEntry = setEntries[0]?.[1];

  if (opts.set) {
    const cleanTarget = opts.set.trim().replace(/^#/, "").toLowerCase();
    const matched = setEntries.find(
      ([key, entry]) =>
        key.toLowerCase() === cleanTarget ||
        String(entry.fields?.set_id || "").trim().toLowerCase() === cleanTarget
    );
    if (!matched) {
      const available = setEntries
        .map(([k, e]) => (e.fields?.set_id ? `${k} (${e.fields.set_id})` : k))
        .join(", ");
      throw new Error(`Set "${opts.set}" not found in screenplay. Available sets: ${available}`);
    }
    [selectedKey, setEntry] = matched;
  }

  const setFields = setEntry ? setEntry.fields : {};

  const rawDeclaredSetId = typeof setFields.set_id === "string" ? setFields.set_id.trim() : "";
  const normalizedSetKey = selectedKey
    ? selectedKey.trim().replace(/^#/, "").toLowerCase().replace(/[^a-z0-9_]+/g, "_")
    : "";
  const canonicalIds = getCanonicalStandingSetIds();
  const registryIds = new Set((opts.registry || []).map((r) => r.toLowerCase()));
  const isSharedCanonicalId =
    Boolean(rawDeclaredSetId) &&
    (canonicalIds.has(rawDeclaredSetId.toLowerCase()) ||
      registryIds.has(rawDeclaredSetId.toLowerCase()) ||
      Boolean(findLayoutBlueprint(rawDeclaredSetId)));

  const useEpisodeScopedId =
    !opts.canonicalSetId &&
    Boolean(normalizedSetKey) &&
    Boolean(rawDeclaredSetId) &&
    normalizedSetKey !== rawDeclaredSetId.toLowerCase() &&
    isSharedCanonicalId;

  const set_id = useEpisodeScopedId
    ? normalizedSetKey
    : rawDeclaredSetId || normalizedSetKey || "generated_set";
  const layout_blueprint = useEpisodeScopedId ? rawDeclaredSetId : undefined;
  const slug = (setFields.slug as string) || undefined;
  const description = (setFields.desc as string) || undefined;
  const explicit_dimensions = Array.isArray(setFields.size_m) && setFields.size_m.length >= 2;
  const dimensions_m = (setFields.size_m as number[]) || [8.0, 9.0, 3.0];
  const walls = (setFields.walls as Record<string, string>) || {
    north: "standard wall",
    south: "entrance wall",
    east: "side wall",
    west: "side wall",
  };

  let rawZonesForSet = full.zones || [];
  let rawPropsForSet = full.props;
  const setScenes = selectedKey
    ? full.scenes.filter((s) => s.set_id === selectedKey)
    : full.scenes;

  if (setEntries.length > 1 && selectedKey) {
    const declaredSetZoneIds = parseDeclaredZoneSet(setFields.zones);
    const otherSetZoneIds = new Set<string>();
    for (const [k, entry] of setEntries) {
      if (k === selectedKey) continue;
      for (const z of parseDeclaredZoneSet(entry.fields?.zones)) {
        if (!declaredSetZoneIds.has(z)) otherSetZoneIds.add(z);
      }
    }

    if (declaredSetZoneIds.size > 0) {
      rawZonesForSet = rawZonesForSet.filter((z) => declaredSetZoneIds.has(z.id));
    } else if (otherSetZoneIds.size > 0) {
      rawZonesForSet = rawZonesForSet.filter((z) => !otherSetZoneIds.has(z.id));
    }

    const setCharacterIds = new Set<string>();
    const setReferencedPropIds = new Set<string>();
    for (const s of setScenes) {
      for (const b of s.beats) {
        for (const c of b.characters) setCharacterIds.add(c);
        for (const p of b.props) setReferencedPropIds.add(p);
      }
    }
    const allReferencedPropIds = new Set<string>();
    for (const s of full.scenes) {
      for (const b of s.beats) {
        for (const p of b.props) allReferencedPropIds.add(p);
      }
    }

    rawPropsForSet = full.props.filter((p) => {
      if (p.placement && typeof p.placement === "object") {
        if (p.placement.zone) {
          if (declaredSetZoneIds.size > 0) return declaredSetZoneIds.has(p.placement.zone);
          if (otherSetZoneIds.has(p.placement.zone)) return false;
        }
        if (p.placement.character && setCharacterIds.size > 0) {
          if (!setCharacterIds.has(p.placement.character)) return false;
          if (allReferencedPropIds.has(p.id)) return setReferencedPropIds.has(p.id);
          return true;
        }
      }
      if (setReferencedPropIds.size > 0) return setReferencedPropIds.has(p.id);
      return true;
    });
  }

  const blueprintHint = layout_blueprint || rawDeclaredSetId || set_id;
  const zones: MetaZone[] = auditAndNormalizeZones(rawZonesForSet, blueprintHint, walls).map((z) => ({
    ...z,
    furniture: inferZoneFurniture(z, `${blueprintHint} ${slug || ""} ${description || ""}`),
  }));
  const validZoneIds = new Set(zones.map((z) => z.id));
  const conversational_axes = extractConversationalAxes(setScenes, validZoneIds);

  const seriesPersistsSet = new Set(
    (full.series?.series_persists || []).map((id) =>
      String(id).trim().replace(/^\$/, "").toUpperCase()
    )
  );

  const hero_props = rawPropsForSet.map((p) => {
    const isSeriesPersists = Boolean(
      p.series_persists || seriesPersistsSet.has(String(p.id).trim().toUpperCase())
    );
    return {
      id: p.id,
      ...(p.prompt ? { prompt: p.prompt } : {}),
      placement: p.placement || "floor",
      ...(p.role ? { role: p.role } : {}),
      ...(p.clue !== undefined ? { clue: p.clue } : {}),
      ...(p.hero !== undefined ? { hero: p.hero } : {}),
      ...(isSeriesPersists ? { series_persists: true } : {}),
      episode_appearances: 1,
    };
  });

  const lighting = (setFields.lighting as Record<string, string>) || {
    key: "ambient_warm 3200K",
    fill: "4000K",
    contrast: "3:1",
  };

  const cinematic_trope = (setFields.cinematic_trope as string) || undefined;
  const lighting_preset = (setFields.lighting_preset as string) || undefined;
  const lighting_states = compileLightingStates(setFields.lighting_states);
  let dressing_kits: string[] | undefined = undefined;
  if (Array.isArray(setFields.dressing_kits)) {
    dressing_kits = setFields.dressing_kits as string[];
  } else if (typeof setFields.dressing_kits === "string") {
    dressing_kits = (setFields.dressing_kits as string)
      .replace(/^\[|\]$/g, "")
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
  }

  let archetypes: string[] = [];
  if (Array.isArray(setFields.compatible_archetypes) && setFields.compatible_archetypes.length > 0) {
    archetypes = [...setFields.compatible_archetypes];
  } else if (typeof setFields.compatible_archetypes === "string" && setFields.compatible_archetypes.trim()) {
    archetypes = (setFields.compatible_archetypes as string)
      .replace(/^\[|\]$/g, "")
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
  } else {
    const onCameraCast = Object.values(doc.cast).filter((c) => {
      const pres = (c.fields?.presence as string) || "";
      return pres !== "voice_only" && pres !== "flashback_only";
    });
    const charCount = Math.max(1, onCameraCast.length);

    const contextText = [
      set_id,
      layout_blueprint || "",
      slug || "",
      description || "",
      ...zones.map((z) => `${z.id} ${z.furniture || ""}`),
    ]
      .join(" ")
      .toLowerCase();
    const isInterrogationOrHolding = /\b(interrogat|holding|detention|custody|suspect|precinct|customs)\b/.test(contextText);
    const isInterview = /\b(interview|deposition|counsel|hearing)\b/.test(contextText);

    const hasDeskOrComms = zones.some((z) => {
      const posture = (z.posture || "").toLowerCase();
      const furn = ((z.furniture || "") + " " + z.id).toLowerCase();
      return posture === "seated" && (furn.includes("desk") || furn.includes("comms") || furn.includes("operator") || furn.includes("station") || furn.includes("console"));
    });

    const hasSeatedTable = zones.some((z) => {
      const posture = (z.posture || "").toLowerCase();
      const furn = ((z.furniture || "") + " " + z.id).toLowerCase();
      return posture === "seated" && (furn.includes("table") || furn.includes("chair") || furn.includes("seat"));
    });

    if (hasDeskOrComms) {
      if (charCount <= 1) {
        archetypes.push("monologue_solo");
        archetypes.push("office_desk_2p");
      } else {
        archetypes.push("office_desk_2p");
      }
    } else if (hasSeatedTable) {
      if (charCount <= 2) {
        if (isInterrogationOrHolding) {
          archetypes.push("interrogation_room_2p");
          archetypes.push("interview_table_2p");
        } else if (isInterview) {
          archetypes.push("interview_table_2p");
        } else {
          archetypes.push("restaurant_2p_table");
        }
      } else {
        archetypes.push("table_seated_3_to_6p");
      }
    }

    if (charCount <= 1) {
      if (!archetypes.includes("monologue_solo")) {
        archetypes.push("monologue_solo");
      }
    } else {
      if (charCount >= 3 && hasSeatedTable && !archetypes.includes("table_seated_3_to_6p")) {
        archetypes.push("table_seated_3_to_6p");
      }
      const primaryStanding = charCount >= 3 ? "interior_standing_3p" : "interior_standing_2p";
      if (!archetypes.includes(primaryStanding)) {
        archetypes.push(primaryStanding);
      }
    }
  }

  const allSets =
    setEntries.length > 1 && !opts.set
      ? setEntries.map(([key]) => compileSetSpec(doc, { ...opts, set: key }))
      : undefined;

  return {
    set_id,
    ...(layout_blueprint ? { layout_blueprint } : {}),
    ...(slug ? { slug } : {}),
    ...(description ? { description } : {}),
    dimensions_m,
    ...(explicit_dimensions ? { explicit_dimensions: true } : {}),
    walls,
    zones,
    ...(conversational_axes.length > 0 ? { conversational_axes } : {}),
    hero_props,
    lighting,
    ...(lighting_states ? { lighting_states } : {}),
    compatible_archetypes: archetypes,
    ...(cinematic_trope ? { cinematic_trope } : {}),
    ...(lighting_preset ? { lighting_preset } : {}),
    ...(dressing_kits ? { dressing_kits } : {}),
    ...(allSets ? { sets: allSets } : {}),
  };
}

/**
 * Merge multiple compiled set specs (e.g., across episodes ep01..ep06) into one
 * deduplicated multi-set spec unioning zones, axes, hero_props, and archetypes by set_id.
 */
export function mergeCompiledSetSpecs(specs: CompiledSetSpec[]): CompiledSetSpec {
  const flat: CompiledSetSpec[] = [];
  for (const sp of specs) {
    if (Array.isArray(sp.sets) && sp.sets.length > 0) {
      for (const child of sp.sets) {
        const { sets: _nested, ...rest } = child;
        flat.push(rest);
      }
    } else {
      const { sets: _nested, ...rest } = sp;
      flat.push(rest);
    }
  }
  if (flat.length === 0) {
    throw new Error("mergeCompiledSetSpecs requires at least one CompiledSetSpec.");
  }

  const byId = new Map<string, CompiledSetSpec>();
  for (const item of flat) {
    const existing = byId.get(item.set_id);
    if (!existing) {
      byId.set(item.set_id, {
        ...item,
        zones: [...(item.zones || [])],
        hero_props: [...(item.hero_props || [])],
        compatible_archetypes: [...(item.compatible_archetypes || [])],
        ...(item.conversational_axes ? { conversational_axes: [...item.conversational_axes] } : {}),
      });
      continue;
    }

    // Union zones by id, preferring seated postures and richer furniture descriptions
    const zoneMap = new Map<string, MetaZone>();
    for (const z of existing.zones || []) zoneMap.set(z.id, { ...z });
    for (const z of item.zones || []) {
      const cur = zoneMap.get(z.id);
      if (!cur) {
        zoneMap.set(z.id, { ...z });
      } else {
        const curStanding = (cur.posture || "standing") === "standing";
        const newSeated = z.posture && z.posture !== "standing";
        const curGeneric = /^clear standing floor space\b/i.test(cur.furniture || "");
        const newRich = Boolean(z.furniture) && !/^clear standing floor space\b/i.test(z.furniture || "");
        zoneMap.set(z.id, {
          ...cur,
          ...(curStanding && newSeated ? { posture: z.posture } : {}),
          ...(curGeneric && newRich ? { furniture: z.furniture } : {}),
          ...(!cur.facing && z.facing ? { facing: z.facing } : {}),
          ...(!cur.wall && z.wall ? { wall: z.wall } : {}),
        });
      }
    }
    existing.zones = Array.from(zoneMap.values());

    // Union hero_props by id, preferring surface placement over held and longer prompts
    const propMap = new Map<string, CompiledSetSpec["hero_props"][number]>();
    for (const p of existing.hero_props || []) propMap.set(p.id, { ...p });
    for (const p of item.hero_props || []) {
      const cur = propMap.get(p.id);
      if (!cur) {
        propMap.set(p.id, { ...p });
      } else {
        const curHeld = cur.placement && typeof cur.placement === "object" && cur.placement.type === "held";
        const newSurf = p.placement && typeof p.placement === "object" && p.placement.type === "surface";
        const longerPrompt = (p.prompt || "").length > (cur.prompt || "").length;
        const mergedAppearances = (cur.episode_appearances ?? 1) + (p.episode_appearances ?? 1);
        const isPersistent = Boolean(cur.series_persists || p.series_persists || mergedAppearances >= 2);
        propMap.set(p.id, {
          ...cur,
          ...(longerPrompt ? { prompt: p.prompt } : {}),
          ...(curHeld && newSurf ? { placement: p.placement } : {}),
          ...(isPersistent ? { series_persists: true } : {}),
          episode_appearances: mergedAppearances,
        });
      }
    }
    existing.hero_props = Array.from(propMap.values());

    // Union conversational_axes
    const axisKeys = new Set<string>();
    const axes: Array<{ zone_a: string; zone_b: string }> = [];
    for (const ax of [...(existing.conversational_axes || []), ...(item.conversational_axes || [])]) {
      const key = [ax.zone_a, ax.zone_b].sort().join("<->");
      if (!axisKeys.has(key)) {
        axisKeys.add(key);
        axes.push(ax);
      }
    }
    if (axes.length > 0) existing.conversational_axes = axes;

    // Union compatible_archetypes
    const archs = new Set<string>([...(existing.compatible_archetypes || []), ...(item.compatible_archetypes || [])]);
    existing.compatible_archetypes = Array.from(archs);
  }

  const mergedSets = Array.from(byId.values()).map((s) =>
    specs.length > 1 ? { ...s, merged_episode_count: specs.length } : s
  );
  return {
    ...mergedSets[0],
    ...(mergedSets.length > 1 ? { sets: mergedSets } : {}),
  };
}

