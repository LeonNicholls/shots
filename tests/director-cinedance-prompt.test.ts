import { describe, it, expect } from 'vitest';
import {
  DirectorSequenceSchema,
  DirectorShot,
  DirectorScene,
  DirectorSequence,
} from '../src/schemas/director-sequence';
import {
  buildDirectorVideoPrompt,
  generateGeoSpatialLayout,
  buildCharacterActingPrompt,
  sanitizeVoiceProfileDescription,
} from '../src/pipeline/director-orchestrator';
import { sanitizeOptimizedVideoPrompt } from '../src/pipeline/prompt-optimizer';

describe('Higgsfield CINEDANCE V4 & Director Pipeline Enhancements', () => {
  const sampleSequence: DirectorSequence = {
    movie_id: 'test-cinedance-movie',
    metadata: {
      title: 'Hell Grind AI Film',
      global_style: '8K IMAX Photoreal Cinema Chiaroscuro',
    },
    characters: [
      {
        id: 'ROCO',
        dna_prompt: 'athletic male fighter in worn hoodie with crystal arm',
        sex: 'male',
        age: '20s',
        voice_ref_wav: 'voices/roco.wav',
        voice_profile: 'dry and low baritone, slow calculated pacing',
        acting_profile: 'burnt out and still going; heavy planted rhythm, jaw set-and-release',
        engine: 'wants to save Lulu at any cost',
        tics: 'rolls shoulder to test crystal weight',
        mask_crack: 'face hardens when betrayal is mentioned',
        gait: 'battering-ram stride',
        business_default: 'adjusts wrist wrap on crystal arm',
        states: {
          wounded: {
            dna_prompt: 'bloodied bare-chested fighter with crystal arm spreading to neck',
          },
          wet: {
            dna_prompt: 'rain-soaked fighter with crystal glowing bright cyan',
          },
        },
      },
      {
        id: 'JAX',
        dna_prompt: 'lean lookout in worn olive field jacket with ski goggles',
        sex: 'male',
        age: '20s',
        voice_ref_wav: 'voices/jax.wav',
        voice_profile: 'London street accent, loose and hungry',
        acting_profile: 'carries reaction with a grin that drops when reading room',
      },
    ],
    locations: [
      {
        id: 'TRAINING_HALL',
        location_prompt: 'Raw concrete underground training hall with black rock walls and round center mat under single overhead light',
      },
    ],
    props: [
      {
        id: 'FOOD_TRAY',
        prompt: 'Stainless steel cafeteria tray with metal mugs',
      },
    ],
    scenes: [
      {
        scene_id: 'scene_01',
        location_id: 'TRAINING_HALL',
        synopsis: 'Roco drills alone when Jax steps in with food trays.',
        geo_spatial_layout: '— PLATFORM: Round training mat at center under hard overhead light.\n— DOOR: Far wall at frame-LEFT (~8m from mat).\n— 180° AXIS: Camera stays on door side, never crosses line.',
        shots: [
          {
            shot_id: 'shot_001',
            beat: 'beat_1',
            shot_type: 'MCU',
            camera_movement: 'slow_dolly_in',
            lens_mm: 50,
            visual_details: 'Roco pauses training as the door swings open.',
            dramatic_intent: 'Convey physical exhaustion and stubborn resolve.',
            subject: 'ROCO',
            look_direction: 'frame_left',
            character_postures: {
              ROCO: 'standing',
              JAX: 'standing',
            },
            dialogue: {
              speaker_id: 'ROCO',
              text: "You're late.",
              emotion: 'dry',
            },
            target_duration_seconds: 4.0,
            director_priority: 'must',
          },
        ],
      },
    ],
  };

  it('should parse DirectorSequence with character states and geo_spatial_layout', () => {
    const parsed = DirectorSequenceSchema.parse(sampleSequence);
    expect(parsed.characters[0].states?.wounded.dna_prompt).toContain('bloodied bare-chested');
    expect(parsed.scenes[0].geo_spatial_layout).toContain('PLATFORM');
  });

  it('should build a video prompt adhering to the 12-section CINEDANCE V4 skeleton', () => {
    const shot = sampleSequence.scenes[0].shots[0];
    const scene = sampleSequence.scenes[0];
    const prompt = buildDirectorVideoPrompt(shot, scene, sampleSequence, {
      charactersInFrame: [{ character_id: 'ROCO' }, { character_id: 'JAX' }],
    });

    // Verify all required CINEDANCE V4 section headers
    expect(prompt).toContain('SCENE CONTEXT');
    expect(prompt).toContain('EXACT 2 CHARACTERS — NO DUPLICATES: ROCO, JAX');
    expect(prompt).toContain('ACTIVE REFERENCES');
    expect(prompt).toContain('@roco for character reference');
    expect(prompt).toContain('@jax for character reference');
    expect(prompt).toContain('@loc_training_hall for location reference');
    expect(prompt).toContain('LOCATION MAP');
    expect(prompt).toContain('FIRST FRAME AND SPATIAL BLOCKING');
    expect(prompt).toContain('No empty establishing frame');
    expect(prompt).toContain('FORMAT MODE');
    expect(prompt).toContain('Single continuous take');
    expect(prompt).toContain('OPTICS');
    expect(prompt).toContain('diagonal field of view');
    expect(prompt).toContain('CAMERA');
    expect(prompt).toContain('ACTION TIMING');
    expect(prompt).toContain('0.0–1.0s — Initial hold');
    expect(prompt).toContain('PHYSICS');
    expect(prompt).toContain('LIGHTING');
    expect(prompt).toContain('AUDIO');
    expect(prompt).toContain('CHARACTER ACTING & EYE LIFE');
    expect(prompt).toContain('POSITIVE CONSTRAINTS');
    expect(prompt).toContain('Photoreal. NON-IP. 16:9.');
  });

  it('should enforce strict dialogue isolation (spoken lines live only in AUDIO block)', () => {
    const shot = sampleSequence.scenes[0].shots[0];
    const scene = sampleSequence.scenes[0];
    const prompt = buildDirectorVideoPrompt(shot, scene, sampleSequence, {
      charactersInFrame: [{ character_id: 'ROCO' }],
    });

    const actionSection = prompt.split('\n\nACTION TIMING\n')[1]?.split('\n\nPHYSICS\n')[0] || '';
    const audioSection = prompt.split('\n\nAUDIO\n')[1]?.split('\n\nCHARACTER ACTING')[0] || '';

    // Action section should not quote the dialogue
    expect(actionSection).not.toContain("You're late");

    // Audio section must contain unquoted vocal timbre and exact quoted spoken line only
    expect(audioSection).not.toContain('voice (verbatim)');
    expect(audioSection).toContain('vocal timbre: dry and low baritone, slow calculated pacing');
    expect(audioSection).toContain('synchronized to their continuous spoken line: "You\'re late."');
    expect(audioSection).toContain('STRICT REQUIREMENT: ROCO must visibly articulate');
    expect(audioSection).toContain('No music');
  });

  it('should strip parenthetical sample catchphrases and narrative commentary from voice_profile and never wrap voice_profile in quotes', () => {
    const millerVoice =
      "Warm, gravelly, apologetic baritone with hesitant rhythms and false starts ('Oh, gee, Sir, I'm just trying to wrap my head around...').";
    const julianVoice =
      'Crisp, clipped, mid-Atlantic baritone dripping with patronizing patience that sharpens into brittle defensiveness.';

    expect(sanitizeVoiceProfileDescription(millerVoice)).toBe('Warm, gravelly, apologetic baritone');
    expect(sanitizeVoiceProfileDescription(julianVoice)).toBe('Crisp, clipped, mid-Atlantic baritone');

    const seqWithVerboseVoices: DirectorSequence = {
      ...sampleSequence,
      characters: [
        {
          ...sampleSequence.characters[0],
          id: 'MILLER',
          voice_profile: millerVoice,
          acting_profile: `Character acting as MILLER. Vocal profile: ${millerVoice}. Key physical habits: squints.`,
        },
      ],
    };
    const shot: DirectorShot = {
      ...sampleSequence.scenes[0].shots[0],
      subject: 'MILLER',
      dialogue: {
        speaker_id: 'MILLER',
        text: "Liver temperature and rigor mortis put Arthur's fall down those cellar stairs right at four-thirty.",
      },
    };
    const prompt = buildDirectorVideoPrompt(shot, sampleSequence.scenes[0], seqWithVerboseVoices, {
      charactersInFrame: [{ character_id: 'MILLER' }],
    });

    expect(prompt).not.toContain('voice (verbatim)');
    expect(prompt).not.toContain('Oh, gee, Sir');
    expect(prompt).toContain('(vocal timbre: Warm, gravelly, apologetic baritone)');

    const audioSection = prompt.split('\n\nAUDIO\n')[1]?.split('\n\nCHARACTER ACTING')[0] || '';
    const quotedMatches = audioSection.match(/"[^"]*"/g) || [];
    expect(quotedMatches).toEqual([
      '"Liver temperature and rigor mortis put Arthur\'s fall down those cellar stairs right at four-thirty."',
    ]);
  });

  it('should strip legacy voice (verbatim) quoted lines in sanitizeOptimizedVideoPrompt', () => {
    const legacyPrompt = `AUDIO\nDiegetic environmental SFX only.\n[AUDIO & ON-SCREEN SPEECH]\nMILLER voice (verbatim): "Warm, gravelly, apologetic baritone with hesitant rhythms and false starts ('Oh, gee, Sir, I'm just trying to wrap my head around, ').".\nThe on-screen character MILLER is the SOLE active speaker on-camera, speaking directly with visible, natural mouth, lip, and jaw movement synchronized to their continuous spoken line: "Awful storm out there, Mr. Vance."`;
    const sanitized = sanitizeOptimizedVideoPrompt(legacyPrompt, {
      charactersInFrame: [{ character_id: 'MILLER', screen_side: 'right' }, { character_id: 'JULIAN', screen_side: 'left' }],
      speakerId: 'MILLER',
    });
    expect(sanitized).not.toContain('voice (verbatim)');
    expect(sanitized).not.toContain('Oh, gee, Sir');
    expect(sanitized).toContain('"Awful storm out there, Mr. Vance."');
  });

  it('should handle 0 humans in frame for pure macro/prop insert shots', () => {
    const insertShot: DirectorShot = {
      shot_id: 'shot_insert_01',
      shot_type: 'INSERT',
      camera_movement: 'static',
      visual_details: 'Macro close up of crystal shard glowing with internal blue light.',
      subject: 'CRYSTAL_PROP',
      target_duration_seconds: 2.5,
    };
    const scene = sampleSequence.scenes[0];
    const prompt = buildDirectorVideoPrompt(insertShot, scene, sampleSequence, {
      charactersInFrame: [],
    });

    expect(prompt).toContain('EXACT 0 HUMANS IN FRAME');
    expect(prompt).toContain('[CHARACTER INVENTORY: 0 HUMANS IN FRAME]');
    expect(prompt).toContain('Exactly 0 humans, faces, or silhouettes in frame');
  });

  it('should generate locked GEO spatial layout from scene or fallback', () => {
    const sceneWithGeo = sampleSequence.scenes[0];
    const layout = generateGeoSpatialLayout(sceneWithGeo, sampleSequence);
    expect(layout).toContain('PLATFORM: Round training mat');

    const sceneWithoutGeo: DirectorScene = {
      scene_id: 'scene_02',
      location_id: 'ROOFTOP',
      shots: [],
    };
    const generatedLayout = generateGeoSpatialLayout(sceneWithoutGeo, sampleSequence);
    expect(generatedLayout).toContain('180° AXIS');
    expect(generatedLayout).toContain('LIGHTING AXIS');
  });

  it('should build character acting prompt with eye life and interrupted physical business', () => {
    const rocoChar = sampleSequence.characters[0];
    const shot = sampleSequence.scenes[0].shots[0];
    const actingPrompt = buildCharacterActingPrompt(rocoChar, shot);

    expect(actingPrompt).toContain('ROCO');
    expect(actingPrompt).toContain('EYE LIFE');
    expect(actingPrompt).toContain('micro-saccades');
    expect(actingPrompt).toContain('phased blinking');
    expect(actingPrompt).toContain('PHYSICAL BUSINESS');
    expect(actingPrompt).toContain('interrupt this action mid-motion');
  });

  it('adds silent performance restraint on non-dialogue shots, night exposure guardrail, choreography cues, and verbatim cinematography_lock', () => {
    const rocoChar = sampleSequence.characters[0];
    const silentShot = {
      ...sampleSequence.scenes[0].shots[0],
      dialogue: undefined,
      character_postures: { ROCO: 'walking' },
    };
    const acting = buildCharacterActingPrompt(rocoChar, silentShot);
    expect(acting).toContain('SILENT PERFORMANCE RESTRAINT');
    expect(acting).toContain('zero phantom mouthing');

    const lock = '35mm Vision3 500T, deep cool shadows, warm tungsten practicals, fine organic grain.';
    const nightSequence: DirectorSequence = {
      ...sampleSequence,
      metadata: {
        ...sampleSequence.metadata,
        time_of_day: 'NIGHT',
        cinematography_lock: lock,
      },
    };
    const nightScene: DirectorScene = {
      ...sampleSequence.scenes[0],
      slug: 'INT. DINING ROOM - NIGHT',
      time_of_day: 'NIGHT',
      shots: [silentShot],
    };
    const prompt = buildDirectorVideoPrompt(silentShot, nightScene, nightSequence, {
      videoModel: 'gemini-omni-1.2-flash',
      hasEndFrame: true,
    });
    expect(prompt).toContain('NIGHT EXPOSURE LOCK');
    expect(prompt).toContain('Physical Choreography');
    expect(prompt).toContain('[VERBATIM CINEMATOGRAPHY LOCK]');
    expect(prompt).toContain(lock);
  });
});
