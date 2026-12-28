import { z } from 'zod';
import { RelationalBlockingSchema } from './relational-blocking';
import { AudioDeliveryControlsSchema } from '../utils/audio-control-tags';

/**
 * Represents the cinematic properties of a camera for a specific shot.
 */
export const CinematicCameraSchema = z.object({
  /** The type of shot (e.g., "Medium Close-up", "Over-the-shoulder") */
  shot_type: z.string().describe('The type of shot (e.g., "Medium Close-up", "Over-the-shoulder")'),
  /** The focal length of the lens in mm (e.g., 50) */
  focal_length_mm: z.number().describe('The focal length of the lens in mm (e.g., 50)'),
  /** The lens aperture (e.g., "f/1.4") */
  aperture: z.string().describe('The lens aperture (e.g., "f/1.4")'),
  /** The camera movement (e.g., "Slow Dolly In", "Static") */
  camera_movement: z.string().describe('The camera movement (e.g., "Slow Dolly In", "Static")'),
  /** The camera angle (e.g., "Slight Low Angle") */
  angle: z.string().describe('The camera angle (e.g., "Slight Low Angle")'),
  /** Horizontal orientation in degrees, one of [0, 45, 90, 135, 180, 225, 270, 315] */
  yaw_angle_degrees: z.number().optional().describe('Horizontal orientation in degrees, one of [0, 45, 90, 135, 180, 225, 270, 315]'),
});

/**
 * Represents the persistent world model and continuity rules for a scene.
 */
export const SceneBibleSchema = z.object({
  /** Unique identifier for this specific set configuration */
  set_id: z.string().describe('Unique identifier for this specific set configuration'),
  /** Verbatim location tag to be used in all prompts for this scene */
  loc_tag: z.string().describe('Verbatim location tag to be used in all prompts for this scene'),
  /** World coordinate system definition */
  axes: z.object({
    x: z.string(),
    y: z.string(),
    z: z.string()
  }).describe('World coordinate system definition (e.g., {x: "east", y: "north", z: "up"})'),
  /** Dimensions of the room in meters [width, depth, height] */
  room_size_m: z.array(z.number()).length(3).describe('Dimensions of the room in meters [width, depth, height]'),
  /** Definition of the axis of action for continuity */
  axis_of_action: z.object({
    /** ID of the first actor defining the axis */
    actor_a: z.string(),
    /** ID of the second actor defining the axis */
    actor_b: z.string(),
    /** The side of the axis allowed for camera coverage (e.g., "south") */
    side_for_coverage: z.string()
  }).describe('Definition of the axis of action for continuity'),
  /** Immutable background landmarks for each relative spatial region from the master camera perspective */
  wall_anchors: z.object({
    back: z.array(z.string()).optional().describe('Landmarks visible in the back region (deep background, facing the camera)'),
    right: z.array(z.string()).optional().describe('Landmarks visible to the right of the master camera'),
    left: z.array(z.string()).optional().describe('Landmarks visible to the left of the master camera'),
    front: z.array(z.string()).optional().describe('Landmarks behind the camera (entrance area, usually not visible in Master)'),
    // Legacy cardinal support
    north: z.array(z.string()).optional(),
    east: z.array(z.string()).optional(),
    south: z.array(z.string()).optional(),
    west: z.array(z.string()).optional()
  }).describe('Immutable background landmarks for each relative spatial region from the master camera (back, left, right are required; front is optional)'),
  /** Persistent character blocking and wardrobe for the scene */
  cast: z.array(z.object({
    /** Character ID matching the global character list */
    id: z.string(),
    /** World coordinates of the character [x, y, z] */
    position_m: z.array(z.number()).length(3),
    /** Cardinal direction the character is facing */
    facing: z.string(),
    /** The character's posture (e.g., "sitting", "standing", "leaning") */
    posture: z.string().default('standing').describe('The character\'s posture (e.g., "sitting", "standing")'),
    /** Description of the character's wardrobe for this scene */
    wardrobe: z.string(),
    /** Emotional or physical state that can evolve across shots */
    state: z.string().optional().describe('Emotional or physical state that can evolve across shots'),
    /** Description of any props the character is holding */
    prop: z.string().optional()
  })).describe('Persistent character blocking and wardrobe for the scene'),
  /** Path to the hero wide shot used as the primary reference for the scene */
  master_plate_ref: z.string().optional().describe('Path to the hero wide shot used as the primary reference for the scene'),
  /** Lighting definition for the scene */
  lighting: z.object({
    key_direction: z.string(),
    key_kelvin: z.number(),
    fill_kelvin: z.number(),
    contrast_ratio: z.string(),
    palette: z.string(),
    film_emulation: z.string()
  }).optional().describe('Lighting definition for the scene')
});

/**
 * Represents a piece of dialogue spoken by a character.
 */
export const DialogueSchema = z.object({
  /** Unique ID of the speaking character */
  speaker_id: z.string().describe('Unique ID of the speaking character'),
  /** The actual text of the dialogue */
  text: z.string().describe('The actual text of the dialogue'),
  /** The emotion to be conveyed in the voice */
  emotion: z.string().describe('The emotion to be conveyed in the voice'),
  /** Optional Higgs v3 inline-tagged spoken dialogue text */
  tagged_text: z.string().optional().describe('Optional Higgs v3 inline-tagged spoken dialogue text'),
  /** Optional structured spoken-audio delivery controls */
  audio_controls: AudioDeliveryControlsSchema.optional().describe('Optional structured spoken-audio delivery controls'),
});

/**
 * Represents a single cinematic shot within a scene.
 */
export const MovieShotSchema = z.object({
  /** Unique ID for the shot */
  shot_id: z.string().describe('Unique ID for the shot (e.g., "shot_1")'),
  /** Descriptive visual details for image/video generation */
  visual_details: z.string().describe('Descriptive visual details for image/video generation'),
  /** The overall visual style description for this shot */
  cinematic_look: z.string().optional().describe('The overall visual style description for this shot'),
  /** The character ID that is the primary subject of this shot */
  subject: z.string().optional().describe('The character ID that is the primary subject of this shot'),
  /** Character IDs whose limbs/footwear physically enter an INSERT frame to handle the prop */
  interacting_characters: z.array(z.string()).optional().describe('Character IDs whose hands, arms, or footwear physically enter the macro frame to touch or manipulate the featured prop on an INSERT shot'),
  /** True when shot depicts set-free montage/flashback/recall imagery outside the standing set */
  is_montage: z.boolean().optional().describe('True when shot depicts set-free montage/flashback/recall imagery outside the standing set'),
  /** Authored veracity for montage/recall shots */
  montage_veracity: z.enum(['true', 'embellished', 'false']).optional().describe('Authored veracity for montage/recall shots'),
  /** Motif IDs (&NAME) featured in this shot */
  motifs: z.array(z.string()).optional().describe('Motif IDs (&NAME) featured in this shot'),
  /** Visible character IDs in a set-free montage shot */
  montage_characters: z.array(z.string()).optional().describe('Visible character IDs in a set-free montage shot'),
  /** Camera settings for this shot */
  camera: CinematicCameraSchema.describe('Camera settings for this shot'),
  /** A consistent visual element to maintain spatial continuity */
  blocking_anchor: z.string().describe('A consistent visual element to maintain spatial continuity (e.g., "the green fireplace")'),
  /** Optional per-character pose preset IDs from blender/pose_library/pose_catalog.json */
  character_poses: z.record(z.string(), z.string()).optional().describe('Optional per-character pose preset IDs'),
  /** @deprecated Legacy shot-level relational blocking — use scene-level relational_blocking */
  relational_blocking: z.any().optional(),
  /** @deprecated Legacy absolute-coordinate blocking data */
  blocking_data: z.any().optional(),
  /** Optional dialogue associated with the shot */
  dialogue: DialogueSchema.optional().describe('Optional dialogue associated with the shot'),
  /** Target duration of the shot in seconds */
  target_duration_seconds: z.number().min(0.1).describe('Target duration of the shot in seconds'),
  /** Optional sound effects associated with this shot */
  sound_effects: z.array(z.object({
    filename: z.string().describe('The wav/mp3 filename of the sound effect'),
    offset_seconds: z.number().describe('The timing offset in seconds when the sound effect triggers')
  })).optional().describe('Optional sound effects associated with this shot'),
  /** Derived cinematic fields computed from geometry */
  derived: z.object({
    subject_framing: z.string().optional().describe('Where the subject sits in frame (e.g., "center", "left-third")'),
    subject_facing: z.string().optional().describe('Which way the subject is oriented (e.g., "screen-left", "toward-camera")'),
    subject_screen_direction: z.string().optional().describe('The primary screen direction of the subject'),
    eyeline: z.string().optional()
  }).optional().describe('Derived cinematic fields computed from geometry'),
  /** State changes for props in this shot */
  prop_state: z.array(z.object({
    id: z.string(),
    state: z.string()
  })).optional().describe('State changes for props in this shot'),
  /** Metadata for the generation process */
  generation: z.object({
    seed: z.number().nullable().optional(),
    model: z.string().optional(),
    reference_images: z.array(z.string()).optional(),
    reference_images_used: z.array(z.string()).optional(), // Legacy alias
    final_prompt: z.string().nullable().optional(),
    prompt: z.string().optional(), // Legacy alias
    grid_group: z.string().optional()
  }).optional().describe('Metadata for the generation process'),
  /** Path to the generated raw video file (visuals only or with draft audio) */
  raw_video_path: z.string().optional().describe('Path to the generated raw video file'),
  /** Path to the converted voice audio file */
  voice_audio_path: z.string().optional().describe('Path to the converted voice audio file'),
  /** Path to the generated ambient audio file */
  ambient_audio_path: z.string().optional().describe('Path to the generated ambient audio file'),
  /** Path to the generated blocking diagram for this shot */
  blocking_diagram_path: z.string().optional().describe('Path to the generated blocking diagram for this shot'),
  /** Path to the final combined reference image (base frame for video) */
  base_frame_path: z.string().optional().describe('Path to the final combined reference image'),
  /** Path to the ending reference image (end frame for video) */
  end_frame_path: z.string().optional().describe('Path to the ending reference image'),
  /** Optional starting beat ID for the shot */
  beat: z.string().optional().describe('Optional starting beat ID for the shot'),
  /** Optional ending beat ID for character movement */
  end_beat: z.string().optional().describe('Optional ending beat ID for character movement'),
  /** The final text prompt used for video generation */
  video_prompt: z.string().optional().describe('The final text prompt used for video generation'),
  /** Blender camera type mapped from archetype shot metadata */
  blender_camera_type: z.string().optional().describe('Blender camera type mapped from archetype shot metadata'),
  /** Director priority for this shot: must (scene cannot cut without it), should (improves rhythm/emotion), could (useful if time remains) */
  director_priority: z.enum(['must', 'should', 'could']).optional().describe('Director priority: must (essential), should (enriches), could (optional)'),
  /** Director intent explaining why this camera/angle choice serves the dramatic moment */
  dramatic_intent: z.string().optional().describe('Director intent explaining why this camera/angle choice serves the story at this beat'),
  /** What actor movement triggers this camera move (Spielberg Step 6) */
  actor_motivation: z.string().optional().describe('What actor movement triggers this camera move (Spielberg Step 6)'),
  /** Whether this shot is protected from cutting (Spielberg Step 9) */
  sustained_take: z.boolean().optional().describe('Whether this shot is protected from cutting (Spielberg Step 9)'),
});

/**
 * Represents a structured sequence of scenes forming a cinematic narrative.
 */
export const MovieSequenceSchema = z.object({
  /** Unique identifier for the movie sequence */
  movie_id: z.string().describe('Unique identifier for the movie sequence'),
  /** Global metadata for the project */
  metadata: z.object({ 
    /** The title of the movie */
    title: z.string().describe('The title of the movie'), 
    /** The overall visual style description */
    global_style: z.string().describe('The overall visual style description') 
  }).describe('Global metadata for the project'),
  /** List of characters involved in the sequence */
  characters: z.array(z.object({ 
    /** Unique ID for the character */
    id: z.string().describe('Unique ID for the character'), 
    /** DNA prompt for consistent character generation */
    dna_prompt: z.string().describe('DNA prompt for consistent character generation'),
    /** Presence mode (e.g., "on_camera", "voice_only", "voiceover", "flashback_only") */
    presence: z.enum(['on_camera', 'voice_only', 'voiceover', 'flashback_only']).optional().describe('Presence mode'), 
    /** Biological sex of the character */
    sex: z.string().optional().describe('Biological sex of the character (e.g., "male", "female")'),
    /** Age or age range of the character */
    age: z.string().optional().describe('Age or age range of the character (e.g., "50s", "mid-30s")'),
    /** Path to the reference voice audio file */
    voice_ref_wav: z.string().describe('Path to the reference voice audio file (default: "voices/[name].wav")'),
    /** Vocal profile description under pressure */
    voice_profile: z.string().optional().describe('Vocal delivery and timbre description'),
    /** Compiled acting profile block */
    acting_profile: z.string().optional().describe('Synthesized character acting profile'),
    /** Psychological engine */
    engine: z.string().optional().describe('Core psychological drive and motivation'),
    /** Physical habits and tics with triggers */
    tics: z.string().optional().describe('Physical habits and tics with triggers'),
    /** Conditional transformation clause */
    mask_crack: z.string().optional().describe('Conditional crack/transformation clause'),
    /** Walking style / gait */
    gait: z.string().optional().describe('Walking style and biomechanics'),
    /** Preferred physical business/task */
    business_default: z.string().optional().describe('Default physical task or business'),
    /** Entity for which face genuinely softens */
    softening_target: z.string().optional().describe('Entity for which face softens'),
    /** Paths to character reference sheet images */
    reference_images: z.array(z.string()).optional().describe('Paths to character reference sheet images')
  })).describe('List of characters involved in the sequence'),
  /** List of locations used in the sequence */
  locations: z.array(z.object({ 
    /** Unique ID for the location */
    id: z.string().describe('Unique ID for the location'), 
    /** A descriptive prompt for the location's visual identity */
    location_prompt: z.string().describe('A descriptive prompt for the location\'s visual identity') 
  })).describe('List of locations used in the sequence'),
  /** Optional list of main props to be generated as references */
  props: z.array(z.object({
    /** Unique ID for the prop */
    id: z.string().describe('Unique ID for the prop'),
    /** Visual description for consistent prop generation */
    prompt: z.string().describe('Visual description for consistent prop generation'),
    /** Path to the generated prop reference image */
    reference_path: z.string().optional().describe('Path to the generated prop reference image'),
    /** True for set-free montage motifs declared in == MOTIFS == */
    is_motif: z.boolean().optional().describe('True for set-free montage motifs declared in == MOTIFS ==')
  })).optional().describe('Optional list of main props to be generated as references'),
  /** Array of scenes that compose the sequence */
  scenes: z.array(z.object({
    /** Unique identifier for the scene */
    scene_id: z.string().describe('Unique identifier for the scene (e.g., "scene_1")'),
    /** ID of the location where the scene takes place */
    location_id: z.string().describe('ID of the location where the scene takes place'),
    /** Description of the situational setup/blocking */
    situational_setup: z.string().describe('Description of the situational setup/blocking'),
    /** Persistent world model and continuity rules for the scene */
    scene_bible: SceneBibleSchema.optional().describe('Persistent world model and continuity rules for the scene'),
    /** Relational blocking for the entire scene */
    relational_blocking: RelationalBlockingSchema.optional().describe('Relational blocking for the entire scene'),
    /** Standing set ID matched during pre-production */
    standing_set_id: z.string().optional().describe('Standing set ID matched during pre-production'),
    /** Standing set description for prompt enrichment */
    standing_set_description: z.string().optional().describe('Standing set description for prompt enrichment'),
    /** Compiled template slot assignments from archetype matching */
    compiled_slots: z.record(z.any()).optional().describe('Compiled template slot assignments'),
    /** Spielberg 10-step analysis persisted for iteration */
    spielberg_analysis: z.object({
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
      sustained_take_beats: z.array(z.string()).describe('Beat IDs where the scene is strongest unbroken — protect as sustained takes'),
      reveal_design: z.object({
        has_reveal: z.boolean(),
        reaction_before_object: z.string().optional(),
        planted_insert: z.string().optional().describe('The "rippling glass" — object insert planted earlier so audience knows before character'),
      }).optional(),
    }).optional().describe('Spielberg 10-step analysis persisted for iteration'),
    /** Editorial coverage validation summary from the editor phase */
    coverage_report: z.object({
      score: z.number().describe('Editorial readiness score 0-100'),
      total_gaps: z.number().describe('Total coverage gaps found'),
      critical_gaps: z.number().describe('Critical gaps (missing masters, missing singles)'),
      injected_count: z.number().describe('Number of shots auto-injected by the editor'),
    }).optional().describe('Editorial coverage validation summary from the editor phase'),
    /** List of shots that make up the scene */
    shots: z.array(MovieShotSchema).describe('List of shots that make up the scene')
  })).describe('Array of scenes that compose the sequence'),
  /** Optional governance contract gate promises */
  promises: z.object({
    aspect: z.string().optional(),
    no_ots: z.boolean().optional(),
    min_actor_pixels: z.number().optional(),
    speaker_visible_on_dialogue: z.boolean().optional(),
    max_shot_seconds: z.number().optional(),
    all_named_characters_appear: z.boolean().optional(),
    coverage_side_consistent: z.boolean().optional(),
  }).optional().describe('Governance contract gate promises')
});

/** Type definition for a single scene within a sequence */
export type MovieScene = z.infer<typeof MovieSequenceSchema>['scenes'][number];
/** Type definition for a full movie sequence document */
export type MovieSequence = z.infer<typeof MovieSequenceSchema>;
/** Type definition for a single cinematic shot */
export type MovieShot = z.infer<typeof MovieShotSchema>;
/** Type definition for a Scene Bible */
export type SceneBible = z.infer<typeof SceneBibleSchema>;
/** Type definition for a dialogue entry */
export type Dialogue = z.infer<typeof DialogueSchema>;
/** Type definition for cinematic camera settings */
export type CinematicCamera = z.infer<typeof CinematicCameraSchema>;
