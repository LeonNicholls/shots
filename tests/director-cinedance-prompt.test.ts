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
  resolveOffScreenVoiceFilter,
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

  it('preserves Gemini TTS inline tags for Omni and LTX 2.5 while stripping them for Veo and LTX 2.3', async () => {
    const {
      buildVocalPerformanceVideoPrompt,
      computeMinimumDialogueShotDurationSeconds,
      normalizeMultiCharDialogueText,
    } = await import('../src/pipeline/director/prompts');

    // Tag-safe normalization (single-char and multi-char)
    expect(
      normalizeMultiCharDialogueText('- <sigh> well... <short pause> I see, <throat-clearing>', false),
    ).toBe('<sigh> Well... <short pause> I see. <throat-clearing>');
    expect(
      normalizeMultiCharDialogueText('Wait... <short pause> did you hear that?', true),
    ).toBe('Wait, <short pause> did you hear that?');
    expect(
      normalizeMultiCharDialogueText('Hold on... <short pause>', true),
    ).toBe('Hold on... <short pause>');
    expect(
      normalizeMultiCharDialogueText('Back in 1982, <chuckle> we knew.', false),
    ).toBe('Back in nineteen eighty-two, <chuckle> we knew.');

    // Duration guard ignores tag text length while adding pause/vocal time budgets
    const plainDur = computeMinimumDialogueShotDurationSeconds('Wait. Did you hear that?');
    const pauseDur = computeMinimumDialogueShotDurationSeconds(
      'Wait. <long pause> Did you hear that?',
    );
    const vocalDur = computeMinimumDialogueShotDurationSeconds(
      '<throat-clearing> <short pause> Wait. Did you hear that?',
    );
    expect(pauseDur).toBeGreaterThanOrEqual(plainDur);
    expect(vocalDur).toBeGreaterThanOrEqual(plainDur);
    expect(
      computeMinimumDialogueShotDurationSeconds(
        'One two three four five six seven eight nine ten.',
      ),
    ).toBe(
      computeMinimumDialogueShotDurationSeconds(
        'One two three four five six seven eight nine ten.',
      ),
    );
    expect(
      computeMinimumDialogueShotDurationSeconds(
        'Yes, I know that. <long pause> <long pause> <long pause>',
      ),
    ).toBeGreaterThan(computeMinimumDialogueShotDurationSeconds('Yes, I know that.'));

    const taggedShot: DirectorShot = {
      ...sampleSequence.scenes[0].shots[0],
      dialogue: {
        speaker_id: 'ROCO',
        text: 'Wait... you really think that holds up?',
        emotion: 'dry',
        gemini_text: 'Wait... <short pause> you really <chuckle> think that holds up?',
        gemini_style: 'dry, measured',
      },
    };
    const scene = sampleSequence.scenes[0];

    const omniPrompt = buildDirectorVideoPrompt(taggedShot, scene, sampleSequence, {
      videoModel: 'gemini-omni-1.2-flash',
      charactersInFrame: [{ character_id: 'ROCO' }],
    });
    expect(omniPrompt).toContain('"Wait... <short pause> you really <chuckle> think that holds up?"');
    expect(omniPrompt).toContain('delivery style: dry, measured');
    expect(omniPrompt).toContain('pace: natural real-time conversational tempo');
    expect(omniPrompt).not.toContain('never render tags as on-screen text');
    expect(omniPrompt.split('\n\nACTION TIMING\n')[1]?.split('\n\nPHYSICS\n')[0] || '').not.toContain('<short pause>');

    const ltx25Prompt = buildDirectorVideoPrompt(taggedShot, scene, sampleSequence, {
      videoModel: 'ltx-2.5',
      charactersInFrame: [{ character_id: 'ROCO' }, { character_id: 'JAX' }],
    });
    expect(ltx25Prompt).toContain('"Wait, you really <chuckle> think that holds up?"');
    expect(ltx25Prompt).not.toContain('<short pause>');
    expect(ltx25Prompt).toContain('delivery style: dry, measured');
    expect(ltx25Prompt).toContain('pace: natural real-time conversational tempo');
    expect(ltx25Prompt).toContain('at a natural real-time conversational tempo (never flat or monotone)');
    expect(ltx25Prompt).not.toContain('brisk, natural real-time conversational tempo');
    expect(ltx25Prompt).not.toContain('brisk, natural conversational tempo');

    const ltx25SinglePrompt = buildDirectorVideoPrompt(taggedShot, scene, sampleSequence, {
      videoModel: 'ltx-2.5',
      charactersInFrame: [{ character_id: 'ROCO' }],
    });
    expect(ltx25SinglePrompt).toContain('"Wait... you really <chuckle> think that holds up?"');
    expect(ltx25SinglePrompt).not.toContain('<short pause>');

    const veoPrompt = buildDirectorVideoPrompt(taggedShot, scene, sampleSequence, {
      videoModel: 'veo-3.1-fast',
      charactersInFrame: [{ character_id: 'ROCO' }],
    });
    expect(veoPrompt).toContain('"Wait... you really think that holds up?"');
    expect(veoPrompt).not.toContain('<short pause>');
    expect(veoPrompt).not.toContain('<chuckle>');
    expect(veoPrompt).not.toContain('delivery style:');

    const ltx23Prompt = buildDirectorVideoPrompt(taggedShot, scene, sampleSequence, {
      videoModel: 'ltx-2.3',
      charactersInFrame: [{ character_id: 'ROCO' }],
    });
    expect(ltx23Prompt).toContain('"Wait... you really think that holds up?"');
    expect(ltx23Prompt).not.toContain('<short pause>');

    // Vocal booth off-screen VO pass
    const voOmni = buildVocalPerformanceVideoPrompt(
      taggedShot,
      sampleSequence.characters[0],
      6.0,
      { videoModel: 'gemini-omni-1.2-flash' },
    );
    expect(voOmni).toContain('"Wait... <short pause> you really <chuckle> think that holds up?"');
    expect(voOmni).toContain('delivery style: dry, measured');

    const voLtx25 = buildVocalPerformanceVideoPrompt(
      taggedShot,
      sampleSequence.characters[0],
      6.0,
      { videoModel: 'ltx-2.5' },
    );
    expect(voLtx25).toContain('"Wait... you really <chuckle> think that holds up?"');
    expect(voLtx25).not.toContain('<short pause>');
    expect(voLtx25).toContain('at a natural real-time conversational tempo');
    expect(voLtx25).not.toContain('brisk, natural conversational tempo');

    const voVeo = buildVocalPerformanceVideoPrompt(
      taggedShot,
      sampleSequence.characters[0],
      6.0,
      { videoModel: 'veo-3.1-fast' },
    );
    expect(voVeo).not.toContain('<short pause>');
    expect(voVeo).toContain('"Wait... you really think that holds up?"');
  });

  it('omits brisk and never-slow wording in buildCharacterActingPrompt and full LTX 2.5 prompt for measured/slow gemini_style', () => {
    const rocoChar = sampleSequence.characters[0];
    const measuredShot: DirectorShot = {
      ...sampleSequence.scenes[0].shots[0],
      dialogue: {
        speaker_id: 'ROCO',
        text: "It's a mess, Walt. Just tell me the plow's blocked.",
        emotion: 'exhausted',
        gemini_text: "<sigh> It's a mess, Walt... <short pause> Just tell me the plow's blocked.",
        gemini_style: 'measured, thoughtful, understated, restrained',
      },
    };
    const angryShot: DirectorShot = {
      ...sampleSequence.scenes[0].shots[0],
      dialogue: {
        speaker_id: 'ROCO',
        text: 'Where is the tax revenue?',
        emotion: 'impatient',
        gemini_style: 'angry tone',
      },
    };

    const measuredActing = buildCharacterActingPrompt(rocoChar, measuredShot);
    expect(measuredActing).toContain('with expressive exhausted delivery and natural conversational energy (never monotone)');
    expect(measuredActing).not.toMatch(/\bbrisk\b/i);
    expect(measuredActing).not.toMatch(/\bnever slow\b/i);

    const angryActing = buildCharacterActingPrompt(rocoChar, angryShot);
    expect(angryActing).toContain('with expressive impatient delivery and brisk conversational energy (never slow or monotone)');

    const scene: DirectorScene = {
      ...sampleSequence.scenes[0],
      shots: [measuredShot],
    };
    const fullLtxPrompt = buildDirectorVideoPrompt(measuredShot, scene, sampleSequence, {
      videoModel: 'ltx-2.5',
      charactersInFrame: [{ character_id: 'ROCO', screen_side: 'center', posture: 'standing' }],
    });
    expect(fullLtxPrompt).not.toMatch(/\bbrisk\b/i);
    expect(fullLtxPrompt).not.toMatch(/\bnever slow\b/i);
  });

  it('infers single left hand/limb from bottom_left edge on single-limb prop INSERT shots', () => {
    const insertShot: DirectorShot = {
      shot_id: 'shot_100',
      beat: 'b_ins',
      shot_type: 'INSERT',
      camera_movement: 'static',
      lens_mm: 65,
      visual_details: 'Macro insert close-up of the vial. Roco fingers align capsules.',
      subject: 'FOOD_TRAY',
      interacting_characters: ['ROCO'],
      target_duration_seconds: 5.5,
      director_priority: 'must',
    };
    const scene: DirectorScene = {
      ...sampleSequence.scenes[0],
      shots: [insertShot],
    };
    const prompt = buildDirectorVideoPrompt(insertShot, scene, sampleSequence, {
      videoModel: 'ltx-2.5',
      charactersInFrame: [],
      propsInFrame: [{ prop_id: 'FOOD_TRAY', screen_side: 'center' }],
      offscreenCharacterDirections: {
        ROCO: { screen_edge: 'bottom_left', posture: 'standing' },
      },
    });
    expect(prompt).toContain('single left hand/limb entering from bottom-left edge');
    expect(prompt).toContain("ROCO's single left hand/limb (bottom-left edge)");
    expect(prompt).toContain('NEVER introduce a second or opposite hand');
  });

  it('sanitizes unrendered prop business and suppresses held props when propsInFrame is empty', () => {
    const emptyPropShot: DirectorShot = {
      shot_id: 'shot_011',
      beat: 'b_empty',
      shot_type: 'MS',
      camera_movement: 'static',
      lens_mm: 50,
      visual_details:
        "Medium shot of Roco standing at the east side of the board table. He holds Pease's chipped mug, wiping it dry with his folded linen handkerchief, pulling Roll 42 flush over the overlays, and drawing a pale dust sheet across the table edge.",
      subject: 'ROCO',
      look_direction: 'frame_left',
      character_postures: { ROCO: 'standing' },
      target_duration_seconds: 5.5,
      director_priority: 'must',
    };
    const scene: DirectorScene = {
      ...sampleSequence.scenes[0],
      world_states: [
        {
          beat_id: 'b_empty',
          actors: {
            ROCO: {
              character_id: 'ROCO',
              zone: 'east_zone',
              posture: 'standing',
              props_held: ['FOOD_TRAY'],
            },
          },
          props: {},
          blocking_changed: false,
        },
      ],
      shots: [emptyPropShot],
    };
    const prompt = buildDirectorVideoPrompt(emptyPropShot, scene, sampleSequence, {
      videoModel: 'ltx-2.5',
      charactersInFrame: [{ character_id: 'ROCO', screen_side: 'center', posture: 'standing', z_local: -2.8 }],
      propsInFrame: [],
    });
    expect(prompt).toContain('Medium shot of Roco standing at the east side of the board table.');
    expect(prompt).not.toMatch(/chipped mug|handkerchief|dust sheet|Roll 42/i);
    expect(prompt).toContain('ROCO has EMPTY HANDS');
    expect(prompt).not.toContain('holds ONLY [FOOD_TRAY]');
  });

  it('adds distant-background and empty-foreground lock for >= 3m characters on static multi-character OTS/wide shots', () => {
    const otsShot: DirectorShot = {
      shot_id: 'shot_033',
      beat: 'b_ots',
      shot_type: 'OTS',
      camera_movement: 'static',
      lens_mm: 15,
      visual_details: 'Dirty over-the-shoulder shot past Roco onto Jax across the table.',
      subject: 'JAX',
      look_direction: 'frame_right',
      character_postures: { ROCO: 'sitting', JAX: 'standing' },
      target_duration_seconds: 10.5,
      director_priority: 'must',
    };
    const scene: DirectorScene = {
      ...sampleSequence.scenes[0],
      shots: [otsShot],
    };
    const prompt = buildDirectorVideoPrompt(otsShot, scene, sampleSequence, {
      videoModel: 'ltx-2.5',
      lensMm: 15,
      charactersInFrame: [
        { character_id: 'ROCO', screen_side: 'center', posture: 'sitting', z_local: -1.337 },
        { character_id: 'JAX', screen_side: 'left', posture: 'standing', z_local: -3.669 },
      ],
    });
    expect(prompt).toContain(
      'distant background figure at their small Frame-1 scale; keep the closer foreground on screen left completely empty and unobstructed with no additional foreground figure',
    );
    expect(prompt).not.toContain('on screen center, sitting, (1.3m from camera — distant background');
  });

  it('strips full semicolon vocal profile sentences on silent listeners so speaks never leaks', () => {
    const char = {
      ...sampleSequence.characters[0],
      acting_profile:
        'Character acting as ROCO. Vocal profile: Dry, guarded baritone; speaks like a man rationing oxygen on hour sixteen of a double shift.',
    };
    const silentShot: DirectorShot = {
      ...sampleSequence.scenes[0].shots[0],
      dialogue: {
        speaker_id: 'JAX',
        text: 'Stop everything.',
        emotion: 'tense',
        off_screen: true,
      },
    };
    const acting = buildCharacterActingPrompt(char, silentShot, {
      screen_side: 'center',
      posture: 'standing',
    });
    expect(acting).not.toMatch(/\bVocal profile\b|\bspeaks\b|\brationing oxygen\b/i);
  });

  it('classifies off-screen voice filters across off_room, telephone, radio, speakerphone, and dry in-room', () => {
    const seq: DirectorSequence = {
      movie_id: 'filter_test',
      metadata: { title: 'Filter Test', global_style: 'Noir' },
      characters: [
        { id: 'PEASE', dna_prompt: 'Chairman', presence: 'voice_only' },
        { id: 'BRADY', dna_prompt: 'Sheriff', presence: 'voice_only', voice_profile: 'Static-clipped radio baritone.' },
        { id: 'NINA', dna_prompt: 'Tech', presence: 'voice_only', voice_profile: 'Tinny over speakerphone.' },
        { id: 'VANCE', dna_prompt: 'Caller', presence: 'voice_only', voice_profile: 'Filtered baritone over speakerphone.' },
        { id: 'HASSAN', dna_prompt: 'Officer', presence: 'on_screen' },
      ],
      locations: [{ id: 'loc', location_prompt: 'Room.' }],
      props: [
        { id: 'BOARDROOM_LANDLINE', prompt: 'Corded office landline telephone' },
        { id: 'RADIO_CONSOLE', prompt: 'Dispatch radio console' },
      ],
      scenes: [],
    };
    const s1: DirectorScene = {
      scene_id: 'scene_01',
      location_id: 'loc',
      synopsis: '',
      world_states: [{ beat_id: 'b1', actors: { CLAIRE: { character_id: 'CLAIRE', zone: 'z1', posture: 'sitting' } }, props: {}, blocking_changed: false }],
      shots: [
        { shot_id: 's1', beat: 'b1', shot_type: 'MCU', visual_details: 'Off-screen Pease speaks from the alcove.', dialogue: { speaker_id: 'PEASE', text: 'Check the roll.', off_screen: true }, target_duration_seconds: 4 },
        { shot_id: 's2', beat: 'b1', shot_type: 'MCU', visual_details: 'Corded boardroom landline receiver held to ear.', dialogue: { speaker_id: 'HASSAN', text: 'Precinct.', off_screen: true }, target_duration_seconds: 4 },
        { shot_id: 's3', beat: 'b1', shot_type: 'MCU', visual_details: 'Claire listens tightly.', dialogue: { speaker_id: 'HASSAN', text: 'You touch anything?', off_screen: true }, target_duration_seconds: 4 },
      ],
    };
    const s5: DirectorScene = {
      scene_id: 'scene_05',
      location_id: 'loc',
      synopsis: '',
      world_states: [{ beat_id: 'b1', actors: { HASSAN: { character_id: 'HASSAN', zone: 'z1', posture: 'sitting' } }, props: {}, blocking_changed: false }],
      shots: [
        { shot_id: 'r1', beat: 'b1', shot_type: 'INSERT', visual_details: 'Tight insert on the dispatch radio console speaker grille.', dialogue: { speaker_id: 'NINA', text: 'Photos are up.', off_screen: true }, target_duration_seconds: 4 },
        { shot_id: 'r2', beat: 'b1', shot_type: 'CU', visual_details: 'Claire freezes in place.', dialogue: { speaker_id: 'NINA', text: 'Not a fall.', off_screen: true }, target_duration_seconds: 4 },
        { shot_id: 'i1', beat: 'b1', shot_type: 'INSERT', visual_details: 'Macro insert on the pill vial.', dialogue: { speaker_id: 'HASSAN', text: 'Two short.', off_screen: true }, target_duration_seconds: 4 },
      ],
    };
    const c = (id: string) => seq.characters.find((x) => x.id === id)!;
    expect(resolveOffScreenVoiceFilter(s1.shots[0], s1, seq, c('PEASE'))).toBe('off_room');
    expect(resolveOffScreenVoiceFilter(s1.shots[1], s1, seq, c('HASSAN'))).toBe('telephone');
    expect(resolveOffScreenVoiceFilter(s1.shots[2], s1, seq, c('HASSAN'))).toBe('telephone');
    expect(resolveOffScreenVoiceFilter(s5.shots[0], s5, seq, c('NINA'))).toBe('radio');
    expect(resolveOffScreenVoiceFilter(s5.shots[1], s5, seq, c('NINA'))).toBe('radio');
    expect(resolveOffScreenVoiceFilter(s5.shots[2], s5, seq, c('HASSAN'))).toBeUndefined();
    expect(
      resolveOffScreenVoiceFilter(
        { shot_id: 'v1', beat: 'b1', shot_type: 'MCU', visual_details: 'Dana listens.', dialogue: { speaker_id: 'VANCE', text: 'Pay up.', off_screen: true }, target_duration_seconds: 4 },
        { scene_id: 'sv', location_id: 'loc', synopsis: '', shots: [] },
        seq,
        c('VANCE'),
      ),
    ).toBe('speakerphone');
  });
});
