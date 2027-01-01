import { z } from 'zod';
import { RelationalBlockingSchema } from './relational-blocking';
import { SceneBibleSchema } from './movie-document';
import { SceneCoverageReportSchema } from './coverage-report';
import { AudioDeliveryControlsSchema } from '../utils/audio-control-tags';

/**
 * Minimal shot list format schema for director-driven workflow.
 * Excludes positions, zones, room dimensions, camera lens/aperture specs,
 * blocking anchors, spielberg analysis, coverage reports, and compiled slots.
 */

export const DirectorDialogueSchema = z.object({
  speaker_id: z.string().describe('Unique ID of the speaking character'),
  text: z.string().describe('The actual text of the dialogue'),
  emotion: z.string().optional().default('neutral').describe('The emotion to be conveyed in the voice'),
  off_screen: z.boolean().optional().describe('True when dialogue is voice-over (V.O.) or off-screen (O.S.)'),
  tagged_text: z.string().optional().describe('Optional Higgs v3 inline-tagged spoken dialogue text'),
  audio_controls: AudioDeliveryControlsSchema.optional().describe('Optional structured spoken-audio delivery controls'),
  gemini_text: z.string().optional().describe('Optional Gemini 3.8 TTS transcript with validated inline angle-bracket vocal/pause tags'),
  gemini_style: z.string().optional().describe('Optional Gemini 3.8 TTS turn-level speech_metadata.style direction'),
});


// ---------------------------------------------------------------------------
// Generation provenance — reproducibility tracking per shot
// ---------------------------------------------------------------------------

export const GenerationProvenanceSchema = z.object({
  model_id: z.string().describe('Provider-specific model ID used for generation'),
  model_version: z.string().optional().describe('Model version or API version string'),
  seed: z.number().optional().describe('Random seed used for generation'),
  prompt_hash: z.string().optional().describe('SHA-256 of the final prompt sent to the model'),
  guide_hash: z.string().optional().describe('SHA-256 of the prompting guide used by the optimizer'),
  reference_hashes: z.array(z.object({
    path: z.string(),
    sha256: z.string(),
  })).optional().describe('Content hashes of reference images used'),
  optimizer_cache_key: z.string().optional().describe('Cache key from the prompt optimizer'),
  final_prompt: z.string().optional().describe('The exact final prompt sent to the model'),
  timestamp: z.string().optional().describe('ISO timestamp of generation'),
});

// ---------------------------------------------------------------------------
// Audio metadata per shot
// ---------------------------------------------------------------------------

export const SoundEffectSchema = z.object({
  description: z.string().describe('Description of the sound effect'),
  offset_s: z.number().optional().describe('Offset in seconds from shot start'),
  duration_s: z.number().min(0.5).max(30).optional().describe('Target duration in seconds for generated SFX'),
  volume: z.number().min(0).max(2).optional().describe('Optional playback mix volume multiplier'),
});

export const ShotAudioSchema = z.object({
  dialogue_timing: z.object({
    start_offset_s: z.number().describe('Offset from shot start where dialogue begins'),
    estimated_duration_s: z.number().describe('Estimated spoken duration in seconds'),
  }).optional().describe('Timing of dialogue within the shot'),
  room_tone_profile: z.string().optional()
    .describe('Acoustic environment profile (e.g., "warehouse_reverb", "hospital_damped")'),
  score_cue: z.string().optional()
    .describe('Music or atmosphere cue for downstream audio generation'),
  foley_cues: z.array(SoundEffectSchema).optional()
    .describe('Foley sound effects with timing offsets'),
  sound_effects: z.array(SoundEffectSchema).optional()
    .describe('Ambient or diegetic sound effects'),
});

// ---------------------------------------------------------------------------
// Camera Angle & Normalization
// ---------------------------------------------------------------------------

export const CameraAngleEnum = z.enum(['low', 'eye_level', 'high', 'overhead', 'dutch']);
export type CameraAngle = z.infer<typeof CameraAngleEnum>;

export function normalizeDirectorAngle(val: unknown): CameraAngle | undefined {
  if (!val || typeof val !== 'string') return undefined;
  const clean = val.toLowerCase().trim().replace(/[-_]/g, ' ');
  if (clean.includes('low') || clean.includes('worm') || clean.includes('ground')) return 'low';
  if (clean.includes('high')) return 'high';
  if (clean.includes('overhead') || clean.includes('bird') || clean.includes('top down')) return 'overhead';
  if (clean.includes('dutch') || clean.includes('canted')) return 'dutch';
  if (clean.includes('eye') || clean.includes('neutral') || clean === 'level' || clean.includes('eye level')) return 'eye_level';
  return undefined;
}

// ---------------------------------------------------------------------------
// Director Shot
// ---------------------------------------------------------------------------

export const DirectorShotSchema = z.object({
  shot_id: z.string().describe('Unique ID for the shot (e.g. "shot_001")'),
  beat: z.string().optional().describe('Beat ID associated with this shot'),
  part: z.number().optional().describe('Narrative act/part number associated with this shot'),
  shot_type: z.string().describe('The type of shot (e.g., "WS", "MCU", "CU", "OTS", "INSERT")'),
  camera_movement: z.string().optional().describe('Camera movement description (e.g., "static", "slow_dolly_in", "pan_right")'),
  camera: z.object({
    shot_type: z.string().optional(),
    camera_movement: z.string().optional(),
    angle: z.string().optional(),
    focal_length_mm: z.number().optional(),
    aperture: z.string().optional(),
    yaw_angle_degrees: z.number().optional(),
  }).optional().describe('Camera setup for the shot'),
  asset_mode: z.enum(['generate', 'reuse', 'stock', 'typeset']).default('generate').describe('Asset generation or zero-cost reuse mode'),
  reuse_source_shot_id: z.string().optional().describe('Source shot ID when asset_mode is reuse'),
  camera_source: z.string().optional().describe('Direct surveillance camera specification (e.g. %CAM_01)'),
  timestamp_osd: z.string().optional().describe('On-screen display timestamp text'),
  transition_type: z.string().optional().describe('Explicit transition type'),
  text_card_body: z.string().optional().describe('Text card body for zero-cost card transitions'),
  audio_bed: z.string().optional().describe('Acoustic bed descriptor'),
  loop_iteration: z.number().optional().describe('Time loop cycle iteration index'),
  visual_details: z.string().describe('Descriptive visual details for image/video generation'),
  dramatic_intent: z.string().optional().describe('Dramatic intent or purpose of the shot'),
  dramatic_role: z.string().optional().describe('Dramatic role/intent (e.g. master, mcu_clean, confrontation)'),
  power_status: z.string().optional().describe('Dynamic power status of shot subject (e.g. dominant, submissive, cornered, neutral)'),
  spatial_tension: z.string().optional().describe('Relational spatial tension (e.g. confrontational, intimate, estranged, static)'),
  subject: z.string().optional().describe('Primary subject or character ID in the shot'),
  interacting_characters: z.array(z.string()).optional()
    .describe('Character IDs whose hands, arms, or footwear physically enter the macro frame to touch or manipulate the featured prop on an INSERT shot'),
  is_montage: z.boolean().optional().describe('True when shot depicts set-free montage/flashback/recall imagery outside the standing set'),
  montage_veracity: z.enum(['true', 'embellished', 'false']).optional().describe('Authored veracity for montage/recall shots'),
  motifs: z.array(z.string()).optional().describe('Motif IDs (&NAME) featured in this shot'),
  montage_characters: z.array(z.string()).optional().describe('Visible character IDs in a set-free montage shot'),
  dialogue: DirectorDialogueSchema.optional().describe('Optional dialogue spoken during this shot'),
  target_duration_seconds: z.number().min(0.1).default(3.0).describe('Target duration in seconds'),
  director_priority: z.enum(['must', 'should', 'could']).optional().describe('Director priority'),
  look_direction: z.enum(['frame_left', 'frame_right', 'toward_camera', 'away_from_camera']).optional()
    .describe('Screen direction the subject is looking — derived from axis of action'),
  handle_pre_seconds: z.number().optional()
    .describe('Pre-roll handle duration for J-cuts and editorial flexibility'),
  handle_post_seconds: z.number().optional()
    .describe('Post-roll handle duration for L-cuts and editorial flexibility'),
  reaction_stakes: z.string().optional()
    .describe('One-line rationale for why this reaction shot is editorially valuable'),
  transition_out: z.string().optional()
    .describe('Transition out of this shot (e.g., "fade", "cut", "dissolve")'),
  angle: z.preprocess(
    (val) => normalizeDirectorAngle(val),
    CameraAngleEnum.optional()
  ).describe('Camera height/angle relative to subject'),
  lens_mm: z.number().optional()
    .describe('Focal length in mm for cinematic language (e.g. 35, 50, 85)'),
  score_cue: z.string().optional()
    .describe('Per-beat music or atmosphere hint for downstream audio generation'),
  character_postures: z.record(z.string(), z.string()).optional()
    .describe('Map of character ID to posture (e.g. {"DR_VALENTINE": "seated", "LIEUTENANT": "standing"}) for this shot derived from beat blocking'),
  character_poses: z.record(z.string(), z.string()).optional()
    .describe('Optional map of character ID to pose preset ID from blender/pose_library/pose_catalog.json'),
  blocking_anchor: z.string().optional()
    .describe('A consistent visual element to maintain spatial continuity (e.g., character or prop anchor)'),
  cinematic_look: z.string().optional()
    .describe('The overall visual style description for this shot'),
  aperture: z.string().optional()
    .describe('Lens aperture (e.g., "f/2.8")'),
  end_beat: z.string().optional()
    .describe('Optional ending beat ID for character movement'),
  derived: z.object({
    subject_framing: z.string().optional(),
    subject_facing: z.string().optional(),
    subject_screen_direction: z.string().optional(),
    eyeline: z.string().optional(),
  }).optional().describe('Derived cinematic fields computed from geometry'),
  generation: GenerationProvenanceSchema.optional()
    .describe('Provenance data for the generated asset (model, seed, prompt hash)'),
  audio: ShotAudioSchema.optional()
    .describe('Audio metadata including dialogue timing, room tone, foley, and sound effects'),
});

export const DirectorBeatSchema = z.object({
  beat_id: z.string().describe('Unique beat identifier'),
  description: z.string().describe('Narrative or action description for this beat'),
  mode: z.string().optional().describe('Optional beat mode (e.g. montage)'),
  veracity: z.string().optional().describe('Optional veracity level (true, embellished, false)'),
});

// ---------------------------------------------------------------------------
// Spielberg 10-step analysis (typed — replaces z.any())
// ---------------------------------------------------------------------------

export const SpielbergAnalysisSchema = z.object({
  emotional_turn: z.object({
    beat_id: z.string().describe('The beat where the scene changes'),
    description: z.string().describe('What changes: the realization, power shift, or reveal'),
    convergence_composition: z.string().describe('The composition where blocking and camera converge at this turn'),
  }),
  conventional_compositions: z.array(z.object({
    composition_type: z.enum(['master', 'single_a', 'single_b', 'two_shot', 'ots_a', 'ots_b', 'insert', 'reveal', 'reaction', 'establishing']),
    subject: z.string(),
    purpose: z.string(),
  })),
  geography: z.object({
    target_object: z.string().describe('The thing being discussed, feared, or desired'),
    character_screen_sides: z.array(z.object({
      character_id: z.string(),
      screen_side: z.enum(['left', 'right', 'center']),
      reason: z.string(),
    })),
    frames_within_frames: z.array(z.string()).describe('Doorways, windows, mirrors that can serve as secondary frames'),
    depth_planes: z.array(z.string()).describe('Foreground, midground, background elements'),
  }),
  camera_pairs: z.array(z.object({
    subject_a: z.string(),
    subject_b: z.string(),
    shot_type: z.string(),
    focal_length_mm: z.number(),
    camera_height_m: z.number(),
    framing_intent: z.string(),
  })).optional(),
  shot_roles: z.array(z.object({
    shot_id: z.string(),
    role: z.enum(['establishing', 'pivot', 'climax', 'accent', 'beat_transition', 'reaction', 'dialogue_core']),
    description: z.string(),
  })).optional(),
  lens_profiles: z.array(z.object({
    beat_range: z.string(),
    lens_character: z.string(),
    preferred_focal_lengths_mm: z.array(z.number()),
  })).optional(),
  dramatic_curve: z.object({
    opening_intensity: z.number().min(1).max(10),
    peak_beat_id: z.string(),
    peak_intensity: z.number().min(1).max(10),
    resolution_intensity: z.number().min(1).max(10),
    shot_duration_trend: z.enum(['accelerating', 'decelerating', 'steady', 'undulating']),
  }).optional(),
  unconventional_choices: z.array(z.object({
    rule_broken: z.string(),
    artistic_justification: z.string(),
    shot_id: z.string().optional(),
  })).optional(),
  spatial_rules: z.array(z.string()).describe('List of strict spatial rules for this scene').optional(),
  blocking_anchor_mapping: z.record(z.string()).describe('Mapping from characters/props to their anchor names').optional(),
  sustained_take_beats: z.array(z.string()).optional().default([]).describe('Beat IDs where the scene is strongest unbroken — protect as sustained takes'),
  reveal_design: z.object({
    has_reveal: z.boolean(),
    reaction_before_object: z.string().optional(),
    planted_insert: z.string().optional().describe('The "rippling glass" — object insert planted earlier so audience knows before character'),
  }).optional(),
});

// ---------------------------------------------------------------------------
// Compiled slot assignment (typed — replaces z.record(z.any()))
// ---------------------------------------------------------------------------

export const CompiledSlotValueSchema = z.object({
  character_id: z.string().optional().describe('Character bound to this slot'),
  asset: z.string().optional().describe('Asset ID bound to this slot'),
  is_overflow: z.boolean().optional().describe('True if slot was created as an overflow during prop fixup'),
}).passthrough();

// ---------------------------------------------------------------------------
// Governance promises (typed — replaces z.any())
// ---------------------------------------------------------------------------

export const PromisesSchema = z.object({
  aspect: z.string().optional().describe('Aspect ratio promise (e.g. "9:16", "16:9")'),
  no_ots: z.boolean().optional().describe('Promise to avoid OTS shots'),
  min_actor_pixels: z.number().optional().describe('Minimum pixel count for actor visibility'),
  speaker_visible_on_dialogue: z.boolean().optional().describe('Promise that speaker is in frame during dialogue'),
  max_shot_seconds: z.number().optional().describe('Maximum allowed shot duration'),
  all_named_characters_appear: z.boolean().optional().describe('Promise that all named characters get screen time'),
  coverage_side_consistent: z.boolean().optional().describe('Promise that coverage side is consistent'),
}).passthrough();

// ---------------------------------------------------------------------------
// Authoritative World State (Continuity State Machine Snapshots)
// ---------------------------------------------------------------------------

export const ActorStateSchema = z.object({
  character_id: z.string().describe('Character unique ID'),
  zone: z.string().describe('Active standing set zone ID'),
  start_zone: z.string().optional().describe('Origin zone if transitioning in this beat'),
  posture: z.string().describe('Actor posture (e.g., "seated", "standing")'),
  pose_id: z.string().optional().describe('Optional pose preset ID for this actor in this beat'),
  action: z.string().optional().describe('Physical action or activity'),
  facing: z.string().optional().describe('Facing direction or target'),
  props_held: z.array(z.string()).default([]).describe('Prop IDs currently held or interacted with'),
  wardrobe_state: z.string().optional().describe('Wardrobe condition or delta'),
  condition: z.string().optional().describe('Physical condition or injury state'),
});

export const PropStateSchema = z.object({
  prop_id: z.string().describe('Prop unique ID'),
  location: z.string().describe('Zone ID or held_by:CHARACTER_ID'),
});

export const BeatWorldStateSchema = z.object({
  beat_id: z.string().describe('Narrative beat ID'),
  actors: z.record(ActorStateSchema).describe('State of all characters at this beat'),
  props: z.record(PropStateSchema).describe('State of all props at this beat'),
  axis_of_action: z.object({
    actor_a: z.string(),
    actor_b: z.string(),
    a_side: z.string(),
  }).optional().describe('Active 180-degree line of action'),
  blocking_changed: z.boolean().describe('True if any character moved vs prior beat'),
});

// ---------------------------------------------------------------------------
// Director Scene
// ---------------------------------------------------------------------------

export const DirectorSceneSchema = z.object({
  scene_id: z.string().describe('Unique identifier for the scene (e.g. "scene_01")'),
  location_id: z.string().describe('ID of the location where the scene takes place'),
  slug: z.string().optional().describe('Screenplay scene heading / slugline (e.g., "INT. CUSTOMS HOLDING ROOM - NIGHT")'),
  time_of_day: z.string().optional().describe('Normalized time of day derived from slugline (e.g., "DAY", "NIGHT", "DUSK", "DAWN")'),
  synopsis: z.string().optional().describe('Brief synopsis of the scene action and dramatic goal'),
  beats: z.array(DirectorBeatSchema).optional().describe('Narrative beats in the scene'),
  geo_spatial_layout: z.string().optional().describe('Locked geometric spatial map and floor plan for the scene (landmarks, 180-degree axis, lighting direction, distances in meters)'),
  relational_blocking: RelationalBlockingSchema.optional().describe('Authentic relational blocking data'),
  scene_bible: SceneBibleSchema.optional().describe('Scene bible world model data'),
  standing_set_id: z.string().optional().describe('Standing set ID matched during pre-production'),
  standing_set_description: z.string().optional().describe('Standing set description for prompt enrichment'),
  compiled_slots: z.record(CompiledSlotValueSchema).optional().describe('Compiled template slot assignments'),
  spielberg_analysis: SpielbergAnalysisSchema.optional().describe('Spielberg 10-step analysis persisted for iteration'),
  coverage_report: SceneCoverageReportSchema.optional().describe('Editorial coverage validation summary'),
  world_states: z.array(BeatWorldStateSchema).optional().describe('Authoritative per-beat world state snapshots'),
  room_tone_prompt: z.string().optional().describe('Scene-level ambient room tone description for MOSS-SoundEffect v2.0 / Stable Audio'),
  score_cue: z.string().optional().describe('Scene-level continuous music/score cue for MiniMax Music 3 / AceStep 1.5'),
  score_lyrics: z.string().optional().describe('Optional explicit lyrics or bracketed section tags for scene score'),
  score_instrumental: z.boolean().optional().describe('Whether scene score should be strictly instrumental (default true when lyrics omitted)'),
  shots: z.array(DirectorShotSchema).describe('List of shots composing the scene'),
});

export const DirectorCharacterSchema = z.object({
  id: z.string().describe('Unique ID for the character (e.g., "LIEUTENANT")'),
  dna_prompt: z.string().describe('Visual character DNA prompt'),
  presence: z.enum(['on_camera', 'voice_only', 'voiceover', 'flashback_only']).optional().describe('Presence mode'),
  render_fidelity: z.string().optional().describe('Optional render fidelity (e.g., below_noise_floor)'),
  audio_bed: z.object({
    claimed: z.string().optional(),
    actual: z.string().optional(),
  }).optional().describe('Claimed vs actual audio bed for off-screen/remote voices'),
  sex: z.string().optional().describe('Biological sex of the character (e.g., "male", "female")'),
  age: z.string().optional().describe('Age or age range of the character (e.g., "50s", "mid-30s")'),
  voice_ref_wav: z.string().describe('Path to reference voice audio file'),
  gemini_voice_id: z.string().optional().describe('Optional locked Gemini Extended Voice Library ID (e.g., en-us-assistant-13)'),
  voice_profile: z.string().optional().describe('Vocal delivery and timbre description'),
  acting_profile: z.string().optional().describe('Synthesized character acting profile'),
  engine: z.string().optional().describe('Core psychological drive and motivation'),
  tics: z.string().optional().describe('Physical habits and tics with triggers'),
  mask_crack: z.string().optional().describe('Conditional crack/transformation clause'),
  gait: z.string().optional().describe('Walking style and biomechanics'),
  business_default: z.string().optional().describe('Default physical task or business'),
  softening_target: z.string().optional().describe('Entity for which face softens'),
  reference_images: z.array(z.string()).optional().describe('Paths to character reference images'),
  states: z.record(z.string(), z.object({
    dna_prompt: z.string().describe('Custom DNA prompt for this state (e.g. wounded, wet, bloodied)'),
    reference_path: z.string().optional().describe('Optional path to reference image for this state'),
  })).optional().describe('Map of physical character state IDs to custom DNA prompts and references'),
});

export const DirectorLocationSchema = z.object({
  id: z.string().describe('Unique location ID'),
  slug: z.string().optional().describe('Screenplay slugline associated with this location'),
  location_prompt: z.string().describe('Visual description prompt of location'),
  blend_file: z.string().optional().describe('Path to custom Blender set file'),
});

export const DirectorPropSchema = z.object({
  id: z.string().describe('Unique prop ID'),
  prompt: z.string().describe('Visual description prompt of prop'),
  reference_path: z.string().optional().describe('Path to prop reference image'),
  is_motif: z.boolean().optional().describe('True for set-free montage motifs declared in == MOTIFS =='),
  persists: z.boolean().optional().describe('Whether prop persists across cycles'),
  role: z.string().optional().describe('Dramatic role (e.g. solving_clue, hero, dressing)'),
  hero: z.boolean().optional().describe('Whether prop is a hero/clue object'),
  clue: z.boolean().optional().describe('Whether prop is a mystery clue'),
  states: z.record(z.string(), z.string()).optional().describe('State prompt overrides per cycle'),
});

export const BaselineDirectorShotSchema = z.object({
  shot_id: z.string().describe('Unique ID for the shot (e.g. "shot_001")'),
  beat: z.string().optional().describe('Beat ID associated with this shot'),
  part: z.number().optional().describe('Narrative act/part number associated with this shot'),
  shot_type: z.string().describe('The type of shot (e.g., "WS", "MCU", "CU", "OTS", "INSERT")'),
  camera_movement: z.string().optional().describe('Camera movement description (e.g., "static", "slow_dolly_in", "pan_right")'),
  visual_details: z.string().describe('Descriptive visual details for image/video generation'),
  dramatic_intent: z.string().optional().describe('Dramatic intent or purpose of the shot'),
  dramatic_role: z.string().optional().describe('Dramatic role/intent (e.g. master, mcu_clean, confrontation)'),
  power_status: z.string().optional().describe('Dynamic power status of shot subject (e.g. dominant, submissive, cornered, neutral)'),
  spatial_tension: z.string().optional().describe('Relational spatial tension (e.g. confrontational, intimate, estranged, static)'),
  subject: z.string().optional().describe('Primary subject or character ID in the shot'),
  interacting_characters: z.array(z.string()).optional()
    .describe('Character IDs whose hands, arms, or footwear physically enter the macro frame to touch or manipulate the featured prop on an INSERT shot'),
  is_montage: z.boolean().optional().describe('True when shot depicts set-free montage/flashback/recall imagery outside the standing set'),
  montage_veracity: z.enum(['true', 'embellished', 'false']).optional().describe('Authored veracity for montage/recall shots'),
  motifs: z.array(z.string()).optional().describe('Motif IDs (&NAME) featured in this shot'),
  montage_characters: z.array(z.string()).optional().describe('Visible character IDs in a set-free montage shot'),
  dialogue: DirectorDialogueSchema.optional().describe('Optional dialogue spoken during this shot'),
  angle: z.preprocess(
    (val) => normalizeDirectorAngle(val),
    CameraAngleEnum.optional()
  ).describe('Camera height/angle relative to subject'),
  target_duration_seconds: z.number().min(0.1).default(3.0).describe('Target duration in seconds'),
  director_priority: z.enum(['must', 'should', 'could']).optional().describe('Director priority'),
  character_poses: z.record(z.string(), z.string()).optional()
    .describe('Optional map of character ID to pose preset ID from blender/pose_library/pose_catalog.json'),
});

// ---------------------------------------------------------------------------
// Scene Dramaturgy Schema (Decoupled Stage 1 Planning)
// ---------------------------------------------------------------------------

export const CausalChainItemSchema = z.object({
  beat_id: z.string().describe('Beat identifier'),
  trigger_action: z.string().describe('Dramatic action or revelation triggering change'),
  psychological_effect: z.string().describe('Psychological consequence or reaction'),
});

export const SceneDramaturgySchema = z.object({
  scene_id: z.string().describe('Unique identifier for the scene'),
  dramatic_spine: z.string().describe('Core conflict or dramatic spine of the scene'),
  power_shift_beat_id: z.string().optional().describe('Beat ID where the scene power or dynamic pivots'),
  character_objectives: z.record(z.string()).describe('Map of character ID to their objective in this scene'),
  causal_chain: z.array(CausalChainItemSchema).describe('Causal progression of actions and psychological effects'),
});

export const BaselineDirectorSceneSchema = z.object({
  scene_id: z.string().describe('Unique identifier for the scene (e.g. "scene_01")'),
  location_id: z.string().describe('ID of the location where the scene takes place'),
  synopsis: z.string().optional().describe('Brief synopsis of the scene action and dramatic goal'),
  dramaturgy: SceneDramaturgySchema.optional().describe('Stage 1 decoupled dramatic planning'),
  beats: z.array(DirectorBeatSchema).optional().describe('Narrative beats in the scene'),
  shots: z.array(BaselineDirectorShotSchema).min(1).describe('List of shots composing the scene'),
});

export const BaselineDirectorSequenceSchema = z.object({
  movie_id: z.string().describe('Unique movie production UUID'),
  metadata: z.object({
    title: z.string().describe('Movie title'),
    global_style: z.string().describe('Global visual style description'),
    cinematography_lock: z.string().optional().describe('Single concise (25-55 word) verbatim cinematography, lighting-contrast, color-grade, lens character, and tactile film-grain lock shared across every shot in the sequence (no room-specific architecture, characters, fixed focal length, or camera movement).'),
  }),
  characters: z.array(DirectorCharacterSchema),
  locations: z.array(DirectorLocationSchema),
  props: z.array(DirectorPropSchema).optional(),
  promises: PromisesSchema.optional().describe('Governance contract gate promises'),
  scenes: z.array(BaselineDirectorSceneSchema).min(1),
});

export const DirectorSeriesMetadataSchema = z.object({
  series_id: z.string(),
  episode: z.union([z.number(), z.string()]).optional(),
  standing_set: z.string().optional(),
  recurring_cast: z.array(z.string()).optional(),
  series_persists: z.array(z.string()).optional(),
});

export const DirectorSequenceSchema = z.object({
  movie_id: z.string().describe('Unique movie production UUID'),
  metadata: z.object({
    title: z.string().describe('Movie title'),
    global_style: z.string().describe('Global visual style description'),
    time_of_day: z.string().optional().describe('Primary time of day for the sequence (e.g., "DAY", "NIGHT")'),
    cinematography_lock: z.string().optional().describe('Verbatim never-paraphrased cinematography, texture, and color-grade lock string appended across styling and motion prompts'),
    style_pack_dir: z.string().optional().describe('Optional directory containing 3-6 curated reference images (defaults to <vault>/style_pack)'),
    series: DirectorSeriesMetadataSchema.optional().describe('Optional limited-series continuity metadata compiled from == SERIES =='),
  }),
  characters: z.array(DirectorCharacterSchema),
  locations: z.array(DirectorLocationSchema),
  props: z.array(DirectorPropSchema).optional(),
  promises: PromisesSchema.optional().describe('Governance contract gate promises'),
  scenes: z.array(DirectorSceneSchema),
});

export type DirectorDialogue = z.infer<typeof DirectorDialogueSchema>;
export type DirectorShot = z.infer<typeof DirectorShotSchema>;
export type DirectorBeat = z.infer<typeof DirectorBeatSchema>;
export type DirectorScene = z.infer<typeof DirectorSceneSchema>;
export type DirectorCharacter = z.infer<typeof DirectorCharacterSchema>;
export type DirectorLocation = z.infer<typeof DirectorLocationSchema>;
export type DirectorProp = z.infer<typeof DirectorPropSchema>;
export type DirectorSequence = z.infer<typeof DirectorSequenceSchema>;
export type BaselineDirectorSequence = z.infer<typeof BaselineDirectorSequenceSchema>;
export type GenerationProvenance = z.infer<typeof GenerationProvenanceSchema>;
export type ShotAudio = z.infer<typeof ShotAudioSchema>;
export type SoundEffect = z.infer<typeof SoundEffectSchema>;
export type SpielbergAnalysis = z.infer<typeof SpielbergAnalysisSchema>;
export type CompiledSlotValue = z.infer<typeof CompiledSlotValueSchema>;
export type Promises = z.infer<typeof PromisesSchema>;
export type CausalChainItem = z.infer<typeof CausalChainItemSchema>;
export type SceneDramaturgy = z.infer<typeof SceneDramaturgySchema>;
export type ActorState = z.infer<typeof ActorStateSchema>;
export type PropState = z.infer<typeof PropStateSchema>;
export type BeatWorldState = z.infer<typeof BeatWorldStateSchema>;
