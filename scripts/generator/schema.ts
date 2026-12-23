/**
 * schema.ts — Screenplay v0.1 field schema (single source of truth).
 *
 * Defined in Zod so validation logic and the machine-readable JSON contract
 * come from one place. `zod-to-json-schema` can emit the JSON form for docs.
 *
 * NOTE: these Zod schemas validate the *parsed* declaration objects. The
 * closed-world check (E009 unknown-field) is enforced via `.strict()`.
 */
import { z } from "zod";

// --- reusable validators -------------------------------------------------

const SLUG_RE =
  /^(INT\.|EXT\.|EST\.|INT\.\/EXT\.|I\/E\.)\s+.+\s-\s.+$/;
const SET_ID_RE = /^[a-z][a-z0-9_]*$/;
const RATIO_RE = /^\d+:\d+$/;
const VEC3 = z.tuple([z.number(), z.number(), z.number()]);

// --- DIRECTIVE REGISTRY --------------------------------------------------

export type DirectiveCompilationTarget = 'asset_reuse' | 'stock_asset' | 'typeset' | 'cut' | 'fade';

export interface DirectiveDefinition {
  compiles_to: DirectiveCompilationTarget;
  has_body?: boolean;
}

export const DIRECTIVE_REGISTRY: Record<string, DirectiveDefinition> = {
  'RESET': { compiles_to: 'asset_reuse' },
  'RECALL': { compiles_to: 'asset_reuse', has_body: true },
  'SIGNAL LOST': { compiles_to: 'stock_asset' },
  'CARD': { compiles_to: 'typeset', has_body: true },
  'FADE OUT': { compiles_to: 'fade' },
  'CUT': { compiles_to: 'cut' },
};

// --- AUDIO BED -----------------------------------------------------------

export const AudioBedSchema = z
  .object({
    claimed: z.string().optional(),
    actual: z.string().optional(),
  })
  .strict();

// --- CAST ----------------------------------------------------------------

export const CharacterSchema = z
  .object({
    dna: z.string().min(10, "dna must be at least 10 chars").optional(),
    presence: z.enum(["on_camera", "voice_only", "voiceover", "flashback_only"]).optional(),
    identity: z.enum(["individual", "species"]).optional(),
    scope: z.enum(["series", "episode"]).optional(),
    render_fidelity: z.string().optional(),
    audio_bed: AudioBedSchema.optional(),
    sex: z.string().optional(),
    age: z.string().optional(),
    voice: z
      .string()
      .regex(/\.(wav|mp3)$/, "voice must end in .wav or .mp3")
      .optional(),
    voice_profile: z.string().optional(),
    wardrobe_default: z.string().optional(),
    engine: z.string().optional(),
    tics: z.string().optional(),
    mask_crack: z.string().optional(),
    gait: z.string().optional(),
    business_default: z.string().optional(),
    softening_target: z.string().optional(),
  })
  .strict(); // unknown keys -> E009

// --- PROPS ---------------------------------------------------------------
// Prop value is the inline description string; modeled as { prompt }.

export const PropPlacementSchema = z
  .object({
    type: z.enum(["surface", "floor", "held", "wall"]),
    zone: z.string().optional(),
    surface: z.string().optional(),
    character: z.string().optional(),
  })
  .strict();

export const PropSchema = z
  .object({
    prompt: z.string().min(5, "prop description must be at least 5 chars"),
    placement: PropPlacementSchema.optional(),
    persists: z.boolean().optional(),
    series_persists: z.boolean().optional(),
    role: z.string().optional(),
    hero: z.boolean().optional(),
    clue: z.boolean().optional(),
    states: z.record(z.string(), z.string()).optional(),
    series_states: z.record(z.string(), z.string()).optional(),
  })
  .strict();

// --- CAMERAS (Surveillance) ----------------------------------------------

export const CameraSchema = z
  .object({
    mount: z.string().min(3, "mount description must be at least 3 chars"),
    lens: z.string().optional(),
    tilt: z.string().optional(),
    mode: z.string().optional(),
    degradation: z.string().optional(),
    osd: z.string().optional(),
  })
  .strict();

// --- LOOP (Time Loop) ----------------------------------------------------

export const LoopSchema = z
  .object({
    trigger: z.string().min(3, "trigger must be at least 3 chars"),
    reset_state: z.record(z.string(), z.string()).optional(),
    persists: z.array(z.string()).optional(),
    anchors: z.string().optional(),
  })
  .strict();

// --- GRAPHICS (Emergency Broadcast / Oral History) -----------------------

export const GraphicSchema = z
  .object({
    kind: z.enum(["ticker", "lower_third", "bug", "alert_banner", "pip"]),
    position: z.string().optional(),
    style: z.string().optional(),
    source: z.string().optional(),
  })
  .strict();

// --- MOTIFS (Noir Confession / Nature Doc / Heist) -----------------------

export const MotifSchema = z
  .object({
    dna: z.string().min(5, "motif dna must be at least 5 chars"),
  })
  .strict();

// --- SERIES (Anthology / Series Continuity) ------------------------------

export const SeriesSchema = z
  .object({
    series_id: z.string().min(3, "series_id must be at least 3 chars"),
    episode: z.union([z.number(), z.string()]),
    standing_set: z.string().optional(),
    recurring_cast: z.union([z.string(), z.array(z.string())]).optional(),
    series_persists: z.union([z.string(), z.array(z.string())]).optional(),
    series_anchors: z.string().optional(),
  })
  .strict();

// --- COVERAGE (explicit camera-coverage requirements for the shot list) -----

export const COVERAGE_SHOT_SIZES = ["EWS", "WS", "MWS", "MS", "MCU", "CU", "ECU", "OTS", "POV", "INSERT"] as const;
export const COVERAGE_HEIGHTS = ["eye_level", "low", "high", "overhead", "dutch"] as const;
export const COVERAGE_ORIENTATIONS = ["frontal", "three_quarter_front", "profile", "three_quarter_back", "back"] as const;

export const CoverageSchema = z
  .object({
    subject: z.string().regex(/^@?[A-Z][A-Z0-9_]*$/, "subject must be a character reference like @NAME").optional(),
    min_shots: z.number().int().positive("min_shots must be a positive integer").optional(),
    shot_sizes: z.array(z.enum(COVERAGE_SHOT_SIZES)).optional(),
    heights: z.array(z.enum(COVERAGE_HEIGHTS)).optional(),
    orientations: z.array(z.enum(COVERAGE_ORIENTATIONS)).optional(),
  })
  .strict();

// --- SETS ----------------------------------------------------------------

export const WallsSchema = z
  .object({
    north: z.string().optional(),
    south: z.string().optional(),
    east: z.string().optional(),
    west: z.string().optional(),
  })
  .strict();

export const LightingSchema = z
  .object({
    key: z.string().optional(),
    fill: z.string().optional(),
    contrast: z.string().regex(RATIO_RE, "contrast must look like N:M").optional(),
    palette: z.string().optional(),
    film: z.string().optional(),
  })
  .strict();

// `lighting_states:` children: `<state_id>: <kelvin>K, <day|dusk|night>` (e.g. `blue_hour: 6500K, dusk`)
export const LIGHTING_STATE_VALUE_RE = /^(\d{4,5})K,\s*(day|dusk|night)$/;
export const LightingStatesSchema = z.record(
  z.string().regex(/^[a-z][a-z0-9_]*$/, "lighting state id must be lower_snake_case"),
  z.string().regex(LIGHTING_STATE_VALUE_RE, "lighting state must look like '3200K, dusk' (exterior: day | dusk | night)")
);

export const SetSchema = z
  .object({
    slug: z.string().regex(SLUG_RE, "slug must be a valid Fountain scene heading"),
    set_id: z.string().regex(SET_ID_RE, "set_id must be lower_snake_case"),
    desc: z.string().min(10, "desc must be at least 10 chars"),
    size_m: VEC3.optional(),
    zones: z.array(z.string()).optional(),
    walls: WallsSchema.optional(),
    lighting: LightingSchema.optional(),
    lighting_states: LightingStatesSchema.optional(),
    cinematic_trope: z.string().optional(),
    lighting_preset: z.string().optional(),
    dressing_kits: z.union([z.string(), z.array(z.string())]).optional(),
    compatible_archetypes: z.union([z.string(), z.array(z.string())]).optional(),
  })
  .strict();

// --- ZONES ---------------------------------------------------------------

export const ZoneSchema = z
  .object({
    posture: z.enum(["standing", "seated", "leaning", "lying", "crouching"], {
      errorMap: () => ({ message: "posture must be standing, seated, leaning, lying, or crouching" }),
    }),
    furniture: z.string().min(3, "furniture description must be at least 3 chars"),
    facing: z.enum(["north", "south", "east", "west"]).optional(),
    wall: z.enum(["north", "south", "east", "west"]).optional(),
    role: z.string().optional(),
  })
  .strict();

// --- beat directives -----------------------------------------------------

export const BeatDirectiveKeys = new Set(["axis", "a_side", "cam", "timestamp", "loop", "part", "on_air", "gfx", "mode", "veracity", "pov"]);
export const A_SIDE_VALUES = new Set(["north", "south", "east", "west"]);

// Required-field lists surfaced for E005 messaging.
export const REQUIRED_FIELDS: Record<string, string[]> = {
  character: ["dna"],
  prop: ["prompt"],
  set: ["slug", "set_id", "desc"],
  zone: ["posture", "furniture"],
  camera: ["mount"],
  loop: ["trigger"],
  graphic: ["kind"],
  motif: ["dna"],
  series: ["series_id", "episode"],
};

export type Character = z.infer<typeof CharacterSchema>;
export type Prop = z.infer<typeof PropSchema>;
export type Camera = z.infer<typeof CameraSchema>;
export type Loop = z.infer<typeof LoopSchema>;
export type Graphic = z.infer<typeof GraphicSchema>;
export type Motif = z.infer<typeof MotifSchema>;
export type Series = z.infer<typeof SeriesSchema>;
export type Coverage = z.infer<typeof CoverageSchema>;
export type SetDecl = z.infer<typeof SetSchema>;
export type ZoneDecl = z.infer<typeof ZoneSchema>;

