import { describe, it, expect, vi } from 'vitest';
import { CoverageValidator } from '../src/pipeline/coverage-validator';
import { MovieSequence } from '../src/schemas/movie-document';
import { LLMProvider } from '../src/types/providers';

function createMockLLMProvider(): LLMProvider {
  return {
    generateText: vi.fn().mockResolvedValue('Mock text'),
    generateObject: vi.fn().mockImplementation(async (prompt, schema) => {
      // Mock LLM response for LLM evaluation pass
      return {
        evaluations: [
          {
            beat_id: 'beat_01',
            backup_shot_id: 'shot_001',
            cutaway_shot_id: 'shot_002',
            subjective_notes: 'Good pacing potential',
          },
        ],
        director_test_eval: {
          can_shorten: true,
          can_adjust_pauses: true,
          can_change_perspective: true,
          continuity_concealable: true,
          audio_clean: true,
        },
      };
    }),
  };
}

function createBaseSequence(): MovieSequence {
  return {
    movie_id: 'test_movie_123',
    metadata: {
      title: 'Coverage Test Movie',
      global_style: 'Cinematic, dramatic lighting',
    },
    characters: [
      { id: 'SARAH', dna_prompt: 'Sarah DNA', voice_ref_wav: 'voices/sarah.wav' },
      { id: 'MARK', dna_prompt: 'Mark DNA', voice_ref_wav: 'voices/mark.wav' },
    ],
    locations: [
      { id: 'office', location_prompt: 'A sleek modern office' },
    ],
    scenes: [
      {
        scene_id: 'scene_01',
        location_id: 'office',
        situational_setup: 'Sarah and Mark sit at a desk discussing the contract.',
        relational_blocking: {
          scene_id: 'scene_01',
          room: {
            size_m: [6, 6, 3],
            wall_anchors: { north: [], south: [], east: [], west: [] },
            loc_tag: 'office',
          },
          beats: [
            {
              beat_id: 'beat_01',
              description: 'Initial confrontation',
              actors: [
                { id: 'SARAH', posture: 'seated', zone: 'desk_zone' },
                { id: 'MARK', posture: 'standing', zone: 'door_zone' },
              ],
            },
          ],
          furniture: [],
          actors: [
            { id: 'SARAH', posture: 'seated' },
            { id: 'MARK', posture: 'standing' },
          ],
          hand_props: [],
          lighting: [],
          shots: [
            {
              shot_id: 'shot_001',
              beat: 'beat_01',
              shot_type: 'MS',
              subject: 'SARAH',
              framing: 'waist_up',
              angle: 'frontal',
              height: 'eye_level',
              dialogue: {
                speaker_id: 'SARAH',
                text: 'Did you sign the paper?',
                emotion: 'tense',
              },
            },
            {
              shot_id: 'shot_002',
              beat: 'beat_01',
              shot_type: 'MCU',
              subject: 'MARK',
              framing: 'head_and_shoulders',
              angle: 'profile_left',
              height: 'eye_level',
              dialogue: {
                speaker_id: 'MARK',
                text: 'I haven\'t looked at it yet.',
                emotion: 'defensive',
              },
            },
          ],
        },
        shots: [
          {
            shot_id: 'shot_001',
            beat: 'beat_01',
            visual_details: 'Sarah sits at the desk asking Mark about the contract.',
            camera: {
              shot_type: 'MS',
              focal_length_mm: 35,
              aperture: 'f/2.8',
              camera_movement: 'Static',
              angle: 'frontal',
            },
            blocking_anchor: 'desk',
            dialogue: {
              speaker_id: 'SARAH',
              text: 'Did you sign the paper?',
              emotion: 'tense',
            },
            target_duration_seconds: 3,
          },
          {
            shot_id: 'shot_002',
            beat: 'beat_01',
            visual_details: 'Mark stands near the door replying defensively.',
            camera: {
              shot_type: 'MCU',
              focal_length_mm: 50,
              aperture: 'f/2.0',
              camera_movement: 'Static',
              angle: 'profile_left',
            },
            blocking_anchor: 'door',
            dialogue: {
              speaker_id: 'MARK',
              text: 'I haven\'t looked at it yet.',
              emotion: 'defensive',
            },
            target_duration_seconds: 3,
          },
        ],
      },
    ],
  };
}

describe('CoverageValidator (Phase 1.75 Editor)', () => {
  it('detects missing wide master and injects a WS master shot at index 0', async () => {
    const llm = createMockLLMProvider();
    const validator = new CoverageValidator(llm);
    const sequence = createBaseSequence();

    // Base sequence has MS and MCU, but no WS/EWS master shot
    const result = await validator.validate(sequence);

    expect(result.reports).toHaveLength(1);
    const report = result.reports[0];
    expect(report.injected_count).toBeGreaterThan(0);
    
    // Check that scene_level_gaps has complete_scene_version gap
    const masterGap = report.scene_level_gaps.find(g => g.category === 'complete_scene_version');
    expect(masterGap).toBeDefined();

    // Check that the sequence was patched with a new wide shot at position 0
    const firstShot = result.sequence.scenes[0].shots[0];
    expect(['WS', 'EWS', 'MWS']).toContain(firstShot.camera.shot_type);
    expect(firstShot.director_priority).toBe('should');
  });

  it('detects missing listener reaction shot and injects a reaction CU/MCU', async () => {
    const llm = createMockLLMProvider();
    const validator = new CoverageValidator(llm);
    const sequence = createBaseSequence();

    const result = await validator.validate(sequence);
    const report = result.reports[0];

    // Sarah speaks, Mark responds. Check that reaction coverage gap is identified or resolved by injection.
    expect(result.sequence.scenes[0].shots.length).toBeGreaterThan(2);
  });

  it('properly re-indexes shot_ids sequentially after injection', async () => {
    const llm = createMockLLMProvider();
    const validator = new CoverageValidator(llm);
    const sequence = createBaseSequence();

    const result = await validator.validate(sequence);
    const shots = result.sequence.scenes[0].shots;

    shots.forEach((shot, index) => {
      const expectedId = `shot_${String(index + 1).padStart(3, '0')}`;
      expect(shot.shot_id).toBe(expectedId);
    });
  });

  it('updates relational_blocking.shots array to match sequence.shots', async () => {
    const llm = createMockLLMProvider();
    const validator = new CoverageValidator(llm);
    const sequence = createBaseSequence();

    const result = await validator.validate(sequence);
    const scene = result.sequence.scenes[0];

    expect(scene.relational_blocking?.shots).toHaveLength(scene.shots.length);
    scene.shots.forEach((shot, index) => {
      expect(scene.relational_blocking?.shots[index].shot_id).toBe(shot.shot_id);
    });
  });

  it('computes director 10-question coverage test flags correctly', async () => {
    const llm = createMockLLMProvider();
    const validator = new CoverageValidator(llm);
    const sequence = createBaseSequence();

    const result = await validator.validate(sequence);
    const report = result.reports[0];

    expect(report.director_test).toBeDefined();
    expect(typeof report.director_test.can_play_continuously).toBe('boolean');
    expect(typeof report.director_test.every_important_line_covered).toBe('boolean');
    expect(typeof report.director_test.listener_reactions_present).toBe('boolean');
  });

  it('does not inject master if a WS master shot already exists', async () => {
    const llm = createMockLLMProvider();
    const validator = new CoverageValidator(llm);
    const sequence = createBaseSequence();

    // Add a WS master shot
    sequence.scenes[0].shots.unshift({
      shot_id: 'shot_000',
      beat: 'beat_01',
      visual_details: 'Wide master shot of the office room.',
      camera: {
        shot_type: 'WS',
        focal_length_mm: 24,
        aperture: 'f/4.0',
        camera_movement: 'Static',
        angle: 'frontal',
      },
      blocking_anchor: 'room.center',
      target_duration_seconds: 5,
    });

    const result = await validator.validate(sequence);
    const report = result.reports[0];

    const masterGap = report.scene_level_gaps.find(g => g.category === 'complete_scene_version');
    expect(masterGap).toBeUndefined();
  });

  it('injects an opening establishing shot when the scene opens on a prop insert and its only wide comes later', async () => {
    // Regression (the_salted_crock): shot_001 INSERT, later MWS re-establishing shots satisfied the old
    // "any wide anywhere" check, so the audience never saw where the characters were.
    const llm = createMockLLMProvider();
    const validator = new CoverageValidator(llm);
    const sequence = createBaseSequence();
    sequence.scenes[0].shots.unshift({
      shot_id: 'shot_000',
      beat: 'beat_01',
      subject: 'CONTRACT',
      visual_details: 'High angle insert of the contract on the desk.',
      camera: { shot_type: 'INSERT', focal_length_mm: 85, aperture: 'f/2.8', camera_movement: 'Static', angle: 'high' },
      blocking_anchor: 'desk',
      target_duration_seconds: 2,
    } as any);
    sequence.scenes[0].shots.push({
      shot_id: 'shot_009',
      beat: 'beat_01',
      visual_details: 'Late wide of the office.',
      camera: { shot_type: 'MWS', focal_length_mm: 28, aperture: 'f/4.0', camera_movement: 'Static', angle: 'frontal' },
      blocking_anchor: 'room.center',
      target_duration_seconds: 4,
    });

    const result = await validator.validate(sequence);
    const shots = result.sequence.scenes[0].shots;
    expect(['WS', 'EWS', 'MWS']).toContain(shots[0].camera.shot_type);
    expect(shots[0].blocking_anchor).toBe('room.center');
    expect(shots[0].visual_details).toMatch(/establishing/i);
    expect(shots[1].camera.shot_type).toBe('INSERT');
    const gap = result.reports[0].scene_level_gaps.find(g => g.category === 'complete_scene_version');
    expect(gap?.description).toMatch(/open/i);
  });

  it('keeps an existing opening wide as the establishing shot (no duplicate injection)', async () => {
    const llm = createMockLLMProvider();
    const validator = new CoverageValidator(llm);
    const sequence = createBaseSequence();
    sequence.scenes[0].shots.unshift({
      shot_id: 'shot_000',
      beat: 'beat_01',
      visual_details: 'Wide two-shot across the desk.',
      camera: { shot_type: 'WS', focal_length_mm: 24, aperture: 'f/4.0', camera_movement: 'Static', angle: 'frontal' },
      blocking_anchor: 'room.center',
      target_duration_seconds: 5,
    });
    const result = await validator.validate(sequence);
    const shots = result.sequence.scenes[0].shots;
    expect(shots[0].visual_details).toBe('Wide two-shot across the desk.');
    expect(shots.filter(s => /establishing wide master/i.test(s.visual_details || ''))).toHaveLength(0);
  });

  it('assigns role-aware handle_pre_seconds and handle_post_seconds instead of flat 1.0s', async () => {
    const llm = createMockLLMProvider();
    const validator = new CoverageValidator(llm);
    const sequence = createBaseSequence();

    // Add a prop insert shot and a pivot dialogue shot
    sequence.scenes[0].shots.push({
      shot_id: 'shot_003',
      beat: 'beat_01',
      subject: 'COFFEE_MUG',
      visual_details: 'Close-up insert of the coffee mug on the desk.',
      camera: {
        shot_type: 'INSERT',
        focal_length_mm: 50,
        aperture: 'f/2.8',
        camera_movement: 'Static',
        angle: 'high_angle',
      },
      blocking_anchor: 'desk.surface',
      target_duration_seconds: 2.0,
    });
    sequence.scenes[0].shots.push({
      shot_id: 'shot_004',
      beat: 'beat_02',
      subject: 'MARK',
      dramatic_role: 'pivot',
      visual_details: 'Mark slams the folder shut.',
      camera: {
        shot_type: 'CU',
        focal_length_mm: 85,
        aperture: 'f/2.0',
        camera_movement: 'Static',
        angle: 'frontal',
      },
      blocking_anchor: 'desk.south',
      dialogue: {
        speaker_id: 'MARK',
        text: 'You were there at four o-clock.',
        emotion: 'accusing',
      },
      target_duration_seconds: 4.5,
    });

    const result = await validator.validate(sequence);
    const shots = result.sequence.scenes[0].shots;

    const standardDialogueShot = shots.find(s => s.dialogue?.text === 'Did you sign the paper?');
    expect(standardDialogueShot?.handle_pre_seconds).toBe(0.25);
    expect(standardDialogueShot?.handle_post_seconds).toBe(0.35);

    const insertShot = shots.find(s => s.camera?.shot_type === 'INSERT');
    expect(insertShot?.handle_pre_seconds).toBe(0.0);
    expect(insertShot?.handle_post_seconds).toBe(0.0);

    const pivotShot = shots.find(s => s.dialogue?.text === 'You were there at four o-clock.');
    expect(pivotShot?.handle_pre_seconds).toBe(0.8);
    expect(pivotShot?.handle_post_seconds).toBe(0.8);
  });

  it('does not inject duplicate prop INSERT shots when a prop is only mentioned in dialogue or already has an INSERT', async () => {
    const llm = createMockLLMProvider();
    const validator = new CoverageValidator(llm);
    const sequence = createBaseSequence();
    (sequence as any).props = [{ id: 'BORDEAUX_BOTTLE', prompt: 'Vintage Bordeaux wine bottle' }];

    sequence.scenes[0].shots = [
      {
        shot_id: 'shot_001',
        beat: 'beat_01',
        subject: 'SARAH, MARK',
        visual_details: 'Wide master shot of Sarah and Mark at the dining table.',
        camera: {
          shot_type: 'WS',
          focal_length_mm: 24,
          aperture: 'f/4.0',
          camera_movement: 'Static',
          angle: 'frontal',
        },
        blocking_anchor: 'room.center',
        target_duration_seconds: 4,
      },
      {
        shot_id: 'shot_002',
        beat: 'beat_01',
        subject: 'BORDEAUX_BOTTLE',
        visual_details: 'Macro insert of the BORDEAUX_BOTTLE on the table.',
        camera: {
          shot_type: 'ECU',
          focal_length_mm: 85,
          aperture: 'f/2.8',
          camera_movement: 'Static',
          angle: 'high_angle',
        },
        blocking_anchor: 'table.center',
        target_duration_seconds: 2,
      },
      {
        shot_id: 'shot_003',
        beat: 'beat_02',
        subject: 'SARAH',
        visual_details: 'Sarah leans back in her chair.',
        camera: {
          shot_type: 'MCU',
          focal_length_mm: 50,
          aperture: 'f/2.8',
          camera_movement: 'Static',
          angle: 'frontal',
        },
        blocking_anchor: 'table.north',
        dialogue: {
          speaker_id: 'SARAH',
          text: 'I opened the BORDEAUX_BOTTLE and grabbed it from the cellar at ten.',
          emotion: 'defensive',
        },
        target_duration_seconds: 5,
      },
    ];

    const template = {
      template_id: 'dining_room',
      cameras: [
        { id: 'CAM_Master', shot_type: 'WS', lens_mm: 24 },
        { id: 'CAM_Insert_Bordeaux_Bottle', shot_type: 'INSERT', lens_mm: 85 },
      ],
    };

    const result = await validator.validate(sequence, template as any);
    const propShots = result.sequence.scenes[0].shots.filter(
      s => s.subject === 'BORDEAUX_BOTTLE' || s.camera?.shot_type === 'INSERT' || s.camera?.shot_type === 'ECU'
    );
    // Only the original ECU shot should exist; no duplicate INSERT injected for beat_01 or beat_02 dialogue mention
    expect(propShots).toHaveLength(1);
  });

  it('ignores negated physical verbs ("without touching") when injecting prop inserts, enforces shot-scale progression, and injects a 4.0s closing silent realization CU', async () => {
    const llm = createMockLLMProvider();
    const validator = new CoverageValidator(llm);
    const sequence = createBaseSequence();
    (sequence as any).props = [{ id: 'CONTRACT_FOLDER', prompt: 'Leather contract folder' }];

    sequence.scenes[0].shots = [
      {
        shot_id: 'shot_001',
        beat: 'beat_01',
        subject: 'SARAH, MARK',
        dramatic_role: 'setup',
        visual_details: 'Wide master shot of Sarah and Mark in the office.',
        camera: {
          shot_type: 'WS',
          focal_length_mm: 24,
          aperture: 'f/4.0',
          camera_movement: 'Static',
          angle: 'frontal',
        },
        blocking_anchor: 'room.center',
        target_duration_seconds: 4,
      },
      {
        shot_id: 'shot_002',
        beat: 'beat_01',
        subject: 'SARAH',
        dramatic_role: 'setup',
        visual_details: 'Sarah gestures toward the CONTRACT_FOLDER without touching it.',
        camera: {
          shot_type: 'MCU',
          focal_length_mm: 50,
          aperture: 'f/2.8',
          camera_movement: 'Static',
          angle: 'frontal',
        },
        blocking_anchor: 'desk.north',
        dialogue: {
          speaker_id: 'SARAH',
          text: 'The document sits right there.',
          emotion: 'calm',
        },
        target_duration_seconds: 3.5,
      },
      {
        // Premature 2S in second half of scene followed by isolated MCU and final 2S -> should convert to MCU
        shot_id: 'shot_003',
        beat: 'beat_01',
        subject: 'SARAH, MARK',
        dramatic_role: 'escalation',
        visual_details: 'Two-shot as Sarah explains the timeline contradiction.',
        camera: {
          shot_type: '2S',
          focal_length_mm: 35,
          aperture: 'f/2.8',
          camera_movement: 'Static',
          angle: 'profile_left',
        },
        blocking_anchor: 'desk.center',
        dialogue: {
          speaker_id: 'SARAH',
          text: 'You claimed the courier arrived at nine, yet the notary stamp is timed at four-thirty.',
          emotion: 'incisive',
        },
        target_duration_seconds: 6.0,
      },
      {
        shot_id: 'shot_004',
        beat: 'beat_01',
        subject: 'SARAH',
        dramatic_role: 'pivot',
        visual_details: 'Sarah leans forward across the desk.',
        camera: {
          shot_type: 'MCU',
          focal_length_mm: 50,
          aperture: 'f/2.0',
          camera_movement: 'Static',
          angle: 'frontal',
        },
        blocking_anchor: 'desk.north',
        dialogue: {
          speaker_id: 'SARAH',
          text: 'How could you sign a notarized page five hours before you arrived?',
          emotion: 'accusing',
        },
        target_duration_seconds: 5.0,
      },
      {
        shot_id: 'shot_005',
        beat: 'beat_01',
        subject: 'SARAH, MARK',
        dramatic_role: 'climax',
        visual_details: 'Tight two-shot as Sarah delivers the final accusation to Mark.',
        camera: {
          shot_type: '2S',
          focal_length_mm: 50,
          aperture: 'f/2.0',
          camera_movement: 'Static',
          angle: 'profile_left',
        },
        blocking_anchor: 'desk.center',
        dialogue: {
          speaker_id: 'SARAH',
          text: 'You forged Arthur signature yourself at four-thirty.',
          emotion: 'grave',
        },
        target_duration_seconds: 4.5,
      },
    ];

    const template = {
      template_id: 'office',
      cameras: [
        { id: 'CAM_Master', shot_type: 'WS', lens_mm: 24 },
        { id: 'CAM_Insert_Contract_Folder', shot_type: 'INSERT', lens_mm: 85 },
      ],
    };

    const result = await validator.validate(sequence, template as any);
    const shots = result.sequence.scenes[0].shots;

    // 1. Negated phrase "without touching it" should NOT trigger a prop INSERT for CONTRACT_FOLDER
    const propInserts = shots.filter(s => s.subject === 'CONTRACT_FOLDER');
    expect(propInserts).toHaveLength(0);

    // 2. Premature 2S (shot with "notary stamp") is converted to an MCU single on SARAH, while final climax 2S remains 2S
    const escalationShot = shots.find(s => s.dialogue?.text?.includes('notary stamp'));
    expect(escalationShot?.camera?.shot_type).toBe('MCU');
    expect(escalationShot?.subject).toBe('SARAH');

    const climaxShot = shots.find(s => s.dialogue?.text?.includes('forged Arthur signature'));
    expect(climaxShot?.camera?.shot_type).toBe('2S');

    // 3. High-stakes reaction injected for MARK has stakes-driven visual_details (forbidding casual sipping/swirling)
    const highStakesReaction = shots.find(
      s => s.dramatic_role === 'reaction' && s.subject === 'MARK' && (s.visual_details || '').includes('without any casual sipping, swirling')
    );
    expect(highStakesReaction).toBeDefined();
    expect(highStakesReaction?.power_status).toBe('cornered');

    // 4. Final shot of the scene is a 4.0s silent realization CU of MARK (dramatic_role: 'resolution')
    const finalShot = shots[shots.length - 1];
    expect(finalShot.dialogue).toBeUndefined();
    expect(finalShot.subject).toBe('MARK');
    expect(finalShot.camera?.shot_type).toBe('CU');
    expect(finalShot.dramatic_role).toBe('resolution');
    expect(finalShot.target_duration_seconds).toBeGreaterThanOrEqual(4.0);
  });

  it('uses ContinuityStateMachine.getState(beat) to suppress prop INSERT injection when actor is not in the prop zone or holding the prop', async () => {
    const { ContinuityStateMachine } = await import('../src/pipeline/continuity-state');
    const llm = createMockLLMProvider();
    const stateMachine = new ContinuityStateMachine(
      [
        {
          beat_id: 'beat_01',
          blocking: [
            { character: 'SARAH', start_zone: 'door_zone', posture: 'standing' },
            { character: 'MARK', start_zone: 'desk_zone', posture: 'seated' },
          ],
        },
      ] as any,
      [
        { id: 'door_zone', posture: 'standing', furniture: 'Doorway' },
        { id: 'desk_zone', posture: 'seated', furniture: 'Mahogany desk' },
      ] as any,
      [
        { id: 'DECANTER', prompt: 'Crystal decanter on the mahogany desk', placement: { zone: 'desk_zone' } },
      ] as any,
    );

    const validator = new CoverageValidator(llm, undefined, stateMachine);
    const sequence = createBaseSequence();
    (sequence as any).props = [{ id: 'DECANTER', prompt: 'Crystal decanter on the mahogany desk' }];
    sequence.scenes[0].shots[0].visual_details = 'Sarah stands at the doorway and points toward the DECANTER across the room.';

    const result = await validator.validate(sequence);
    const decanterInserts = result.sequence.scenes[0].shots.filter(s => s.subject === 'DECANTER');
    // Sarah is at door_zone while DECANTER is at desk_zone (not held by Sarah) -> no prop INSERT injected
    expect(decanterInserts).toHaveLength(0);
  });

  it('strips redundant beat_transition role and tracking pan from subsequent MS shot when an opening MWS walk shot is injected', async () => {
    const { ContinuityStateMachine } = await import('../src/pipeline/continuity-state');
    const llm = createMockLLMProvider();
    const stateMachine = new ContinuityStateMachine(
      [
        {
          beat_id: 'beat_01',
          blocking: [
            { character: 'SARAH', start_zone: 'door_zone', posture: 'standing' },
            { character: 'MARK', start_zone: 'desk_zone', posture: 'seated' },
          ],
        },
        {
          beat_id: 'beat_02',
          blocking: [
            { character: 'SARAH', start_zone: 'door_zone', end_zone: 'sideboard_zone', posture: 'standing' },
            { character: 'MARK', start_zone: 'desk_zone', posture: 'seated' },
          ],
        },
      ] as any,
      [
        { id: 'door_zone', posture: 'standing', furniture: 'Doorway' },
        { id: 'sideboard_zone', posture: 'standing', furniture: 'Sideboard' },
        { id: 'desk_zone', posture: 'seated', furniture: 'Mahogany desk' },
      ] as any,
      [],
    );

    const validator = new CoverageValidator(llm, undefined, stateMachine);
    const sequence = createBaseSequence();
    sequence.scenes[0].shots.push({
      shot_id: 'shot_010',
      beat: 'beat_02',
      end_beat: 'beat_02',
      subject: 'SARAH',
      dramatic_role: 'beat_transition',
      visual_details: 'SARAH stands at the sideboard looking at her notepad.',
      camera: {
        shot_type: 'MS',
        focal_length_mm: 35,
        aperture: 'f/4.0',
        camera_movement: 'pan_right',
        angle: 'eye_level',
      },
      dialogue: {
        speaker_id: 'SARAH',
        text: 'Right, nine-thirty. And you brought this straight from the city?',
        emotion: 'curious',
      },
      target_duration_seconds: 4.5,
      director_priority: 'must',
    } as any);

    const result = await validator.validate(sequence);
    const beat02Shots = result.sequence.scenes[0].shots.filter(s => s.beat === 'beat_02');
    const injectedWide = beat02Shots.find(s => s.camera?.shot_type === 'MWS');
    const followUpMs = beat02Shots.find(s => s.camera?.shot_type === 'MS');

    expect(injectedWide).toBeDefined();
    expect(injectedWide?.camera?.camera_movement).toBe('pan_left');
    expect(injectedWide?.target_duration_seconds).toBe(6.0);

    expect(followUpMs).toBeDefined();
    expect(followUpMs?.camera?.camera_movement?.toLowerCase()).toBe('static');
    expect(followUpMs?.dramatic_role).toBe('dialogue_core');
    expect(followUpMs?.end_beat).toBeUndefined();
  });

  it('detects cross-zone and posture transitions when single-zone blocking omits end_zone (start_zone echoes zone)', async () => {
    const { ContinuityStateMachine } = await import('../src/pipeline/continuity-state');
    const llm = createMockLLMProvider();
    const stateMachine = new ContinuityStateMachine(
      [
        {
          beat_id: 'beat_01',
          blocking: [
            { character: 'CLAIRE', start_zone: 'waiting_chair_w_zone', posture: 'seated' },
            { character: 'HASSAN', start_zone: 'officer_at_desk_zone', posture: 'seated' },
          ],
        },
        {
          beat_id: 'beat_02',
          blocking: [
            // Single-zone NSS blocking without `->`: start_zone equals zone (anxious_pacing_zone)
            { character: 'CLAIRE', start_zone: 'anxious_pacing_zone', posture: 'standing' },
            { character: 'HASSAN', start_zone: 'officer_at_desk_zone', posture: 'seated' },
          ],
        },
      ] as any,
      [
        { id: 'waiting_chair_w_zone', posture: 'seated', furniture: 'Waiting chair' },
        { id: 'anxious_pacing_zone', posture: 'standing', furniture: 'Open floor' },
        { id: 'officer_at_desk_zone', posture: 'seated', furniture: 'Desk' },
      ] as any,
      [],
    );

    const validator = new CoverageValidator(llm, undefined, stateMachine);
    const sequence = createBaseSequence();
    sequence.characters = [
      { id: 'CLAIRE', dna_prompt: 'Claire DNA', voice_ref_wav: 'voices/claire.wav' },
      { id: 'HASSAN', dna_prompt: 'Hassan DNA', voice_ref_wav: 'voices/hassan.wav' },
    ];
    sequence.scenes[0].shots = [
      {
        shot_id: 'shot_001',
        beat: 'beat_01',
        subject: 'CLAIRE',
        visual_details: 'Medium shot of Claire seated in the waiting chair.',
        camera: {
          shot_type: 'MS',
          focal_length_mm: 50,
          aperture: 'f/2.8',
          camera_movement: 'static',
          angle: 'eye_level',
        },
        target_duration_seconds: 3.0,
        director_priority: 'must',
      } as any,
      {
        shot_id: 'shot_002',
        beat: 'beat_02',
        subject: 'CLAIRE',
        visual_details: 'Medium close-up of Claire standing near the desk.',
        camera: {
          shot_type: 'MCU',
          focal_length_mm: 50,
          aperture: 'f/2.8',
          camera_movement: 'static',
          angle: 'eye_level',
        },
        dialogue: {
          speaker_id: 'CLAIRE',
          text: 'I need a straight answer.',
          emotion: 'tense',
        },
        target_duration_seconds: 3.0,
        director_priority: 'must',
      } as any,
    ];

    const result = await validator.validate(sequence);
    const allShots = result.sequence.scenes[0].shots;
    const beat02WideIdx = allShots.findIndex(
      s => s.beat === 'beat_02' && ['WS', 'MWS', 'EWS'].includes((s.camera?.shot_type || '').toUpperCase()),
    );
    const prevShot = beat02WideIdx > 0 ? allShots[beat02WideIdx - 1] : undefined;

    expect(beat02WideIdx).toBeGreaterThan(0);
    expect(prevShot?.end_beat).toBe('beat_02');
    expect(beat02WideIdx).toBeLessThan(
      allShots.findIndex(s => s.beat === 'beat_02' && s.dialogue?.text),
    );
  });

  it('skips OTS injection on estranged beats across doorway/archway and interior zones, and places OTS after opening wide shots when valid', async () => {
    const { ContinuityStateMachine } = await import('../src/pipeline/continuity-state');
    const llm = createMockLLMProvider();
    const stateMachine = new ContinuityStateMachine(
      [
        {
          beat_id: 'beat_01',
          axis_of_action: { actor_a: 'SARAH', actor_b: 'MARK', a_side: 'south' },
          blocking: [
            { character: 'SARAH', start_zone: 'sideboard_zone', posture: 'standing' },
            { character: 'MARK', start_zone: 'sideboard_zone', posture: 'standing' },
          ],
        },
        {
          beat_id: 'beat_02',
          axis_of_action: { actor_a: 'SARAH', actor_b: 'MARK', a_side: 'south' },
          blocking: [
            { character: 'SARAH', start_zone: 'sideboard_zone', end_zone: 'archway_zone', posture: 'standing' },
            { character: 'MARK', start_zone: 'sideboard_zone', posture: 'standing' },
          ],
        },
      ] as any,
      [
        { id: 'archway_zone', posture: 'standing', furniture: 'Archway' },
        { id: 'sideboard_zone', posture: 'standing', furniture: 'Sideboard' },
      ] as any,
      [],
    );

    const validator = new CoverageValidator(llm, undefined, stateMachine);
    const sequence = createBaseSequence();
    sequence.scenes[0].shots.unshift({
      shot_id: 'shot_000',
      beat: 'beat_01',
      subject: 'room.center',
      visual_details: 'Opening wide shot of SARAH and MARK at the sideboard.',
      camera: {
        shot_type: 'WS',
        focal_length_mm: 24,
        aperture: 'f/4.0',
        camera_movement: 'Static',
        angle: 'frontal',
      },
      target_duration_seconds: 4.0,
      director_priority: 'must',
    } as any);
    // Make beat_02 the emotional turn with estranged spatial tension
    sequence.scenes[0].shots.push({
      shot_id: 'shot_010',
      beat: 'beat_02',
      subject: 'MARK',
      dramatic_role: 'beat_transition',
      spatial_tension: 'estranged',
      is_emotional_turn: true,
      visual_details: 'MARK stands at the sideboard while SARAH walks to the archway.',
      camera: {
        shot_type: 'WS',
        focal_length_mm: 18,
        aperture: 'f/5.6',
        camera_movement: 'pan_left',
        angle: 'eye_level',
      },
      dialogue: {
        speaker_id: 'MARK',
        text: 'Now, if we are finished?',
        emotion: 'smug',
      },
      target_duration_seconds: 5.5,
      director_priority: 'must',
    } as any);

    const result = await validator.validate(sequence);
    const beat01Shots = result.sequence.scenes[0].shots.filter(s => s.beat === 'beat_01');
    const beat02Shots = result.sequence.scenes[0].shots.filter(s => s.beat === 'beat_02');

    // In beat_01 (shared sideboard_zone), opening WS remains index 0 and OTS is spliced AFTER it
    expect(beat01Shots[0]?.camera?.shot_type).toBe('WS');
    expect(beat01Shots.some(s => s.camera?.shot_type === 'OTS')).toBe(true);

    // In beat_02 (estranged across sideboard_zone and archway_zone), no OTS is injected and WS stays index 0
    expect(beat02Shots[0]?.camera?.shot_type).toBe('WS');
    expect(beat02Shots.some(s => s.camera?.shot_type === 'OTS')).toBe(false);
  });

  it('does not inject OTS shots when axis_of_action pairs a character with a prop or zone', async () => {
    const { ContinuityStateMachine } = await import('../src/pipeline/continuity-state');
    const llm = createMockLLMProvider();
    const stateMachine = new ContinuityStateMachine(
      [
        {
          beat_id: 'part1_first_chime',
          axis_of_action: { actor_a: 'DANA', actor_b: '{window_zone}', a_side: 'west' },
          blocking: [
            { character: 'DANA', start_zone: 'console_zone', posture: 'seated' },
          ],
        },
      ] as any,
      [
        { id: 'console_zone', posture: 'seated', furniture: 'Console table' },
        { id: 'window_zone', posture: 'standing', furniture: 'Window blinds' },
      ] as any,
      [],
      [{ id: 'DANA', presence: 'on_camera' }, { id: 'VANCE', presence: 'voice_only' }],
    );

    const validator = new CoverageValidator(llm, undefined, stateMachine);
    const sequence = createBaseSequence();
    sequence.characters = [{ id: 'DANA', dna_prompt: 'Dana', sex: 'female', age: '30s', voice_ref_wav: '', reference_images: [] }] as any;
    (sequence.scenes[0] as any).beats = [{ beat_id: 'part1_first_chime', description: 'First chime' }];
    if (sequence.scenes[0].relational_blocking) {
      sequence.scenes[0].relational_blocking.beats = [{ beat_id: 'part1_first_chime', description: 'First chime', actors: [] }];
    }
    sequence.scenes[0].shots = [
      {
        shot_id: 'shot_001',
        beat: 'part1_first_chime',
        subject: 'DANA',
        visual_details: 'DANA seated at the console.',
        camera: {
          shot_type: 'CU',
          focal_length_mm: 50,
          aperture: 'f/2.8',
          camera_movement: 'Static',
          angle: 'low',
        },
        dialogue: {
          speaker_id: 'DANA',
          text: 'What was that bell on your end?',
          emotion: 'calm',
        },
        target_duration_seconds: 3.5,
        director_priority: 'must',
      } as any,
    ];

    const result = await validator.validate(sequence);
    const otsShots = result.sequence.scenes[0].shots.filter(s => s.camera?.shot_type === 'OTS');
    expect(otsShots).toHaveLength(0);
  });

  it('injects opening MWS transition shot BEFORE an MS dialogue shot when actor walks to a zone mentioning door', async () => {
    const { ContinuityStateMachine } = await import('../src/pipeline/continuity-state');
    const llm = createMockLLMProvider();
    const stateMachine = new ContinuityStateMachine(
      [
        {
          beat_id: 'part2_corkboard_vector',
          blocking: [
            { character: 'DANA', start_zone: 'corkboard_zone', posture: 'standing' },
          ],
        },
        {
          beat_id: 'part2_door_check',
          blocking: [
            { character: 'DANA', start_zone: 'corkboard_zone', end_zone: 'door_zone', posture: 'standing' },
          ],
        },
      ] as any,
      [
        { id: 'corkboard_zone', posture: 'standing', furniture: 'Corkboard' },
        { id: 'door_zone', posture: 'standing', furniture: 'Security door' },
      ] as any,
      [],
      [{ id: 'DANA', presence: 'on_camera' }],
    );

    const validator = new CoverageValidator(llm, undefined, stateMachine);
    const sequence = createBaseSequence();
    sequence.characters = [{ id: 'DANA', dna_prompt: 'Dana', sex: 'female', age: '30s', voice_ref_wav: '', reference_images: [] }] as any;
    (sequence.scenes[0] as any).beats = [
      { beat_id: 'part2_corkboard_vector', description: 'Corkboard' },
      { beat_id: 'part2_door_check', description: 'Door check' },
    ];
    if (sequence.scenes[0].relational_blocking) {
      sequence.scenes[0].relational_blocking.beats = [
        { beat_id: 'part2_corkboard_vector', description: 'Corkboard', actors: [{ character: 'DANA', action_zone: 'corkboard_zone', posture: 'standing' }] },
        { beat_id: 'part2_door_check', description: 'Door check', actors: [{ character: 'DANA', start_zone: 'corkboard_zone', action_zone: 'door_zone', posture: 'standing' }] },
      ] as any;
    }
    sequence.scenes[0].shots = [
      {
        shot_id: 'shot_001',
        beat: 'part2_corkboard_vector',
        subject: 'room.center',
        visual_details: 'Wide shot of DANA standing at the corkboard.',
        camera: { shot_type: 'WS', focal_length_mm: 24, aperture: 'f/4.0', camera_movement: 'static', angle: 'eye_level' },
        target_duration_seconds: 4.0,
        director_priority: 'must',
      } as any,
      {
        shot_id: 'shot_002',
        beat: 'part2_corkboard_vector',
        subject: 'DANA',
        visual_details: 'Close-up on DANA standing at the corkboard.',
        camera: { shot_type: 'CU', focal_length_mm: 85, aperture: 'f/2.0', camera_movement: 'static', angle: 'profile' },
        target_duration_seconds: 4.0,
        director_priority: 'must',
      } as any,
      {
        shot_id: 'shot_003',
        beat: 'part2_door_check',
        subject: 'DANA',
        visual_details: 'Medium shot on DANA standing braced at the south steel security door.',
        camera: { shot_type: 'MS', focal_length_mm: 50, aperture: 'f/2.8', camera_movement: 'static', angle: 'frontal' },
        dialogue: { speaker_id: 'DANA', text: 'Five hundred milliseconds.', emotion: 'focused' },
        target_duration_seconds: 10.0,
        director_priority: 'must',
      } as any,
    ];

    const result = await validator.validate(sequence);
    const doorCheckShots = result.sequence.scenes[0].shots.filter(s => s.beat === 'part2_door_check');
    expect(doorCheckShots.length).toBeGreaterThanOrEqual(2);
    expect(doorCheckShots[0].camera.shot_type).toBe('MWS');
    expect(doorCheckShots[0].dialogue?.text).toBeFalsy();
    expect(doorCheckShots[1].camera.shot_type).toBe('MS');
    expect(doorCheckShots[1].dialogue?.text).toContain('Five hundred milliseconds');
  });

  it('injects non-dialogue MWS walk transition shot when a beat with zone movement opens on a static WS dialogue shot (shot_029 teleport prevention)', async () => {
    const { ContinuityStateMachine } = await import('../src/pipeline/continuity-state');
    const llm = createMockLLMProvider();
    const stateMachine = new ContinuityStateMachine(
      [
        {
          beat_id: 'part2_mug_anomaly',
          axis_of_action: { actor_a: 'VANCE', actor_b: 'JULIAN', a_side: 'south' },
          blocking: [
            { character: 'JULIAN', start_zone: 'island_prep_side', posture: 'standing' },
            { character: 'VANCE', start_zone: 'island_seating_side', posture: 'seated' },
          ],
        },
        {
          beat_id: 'part3_false_retreat',
          axis_of_action: { actor_a: 'VANCE', actor_b: 'JULIAN', a_side: 'south' },
          blocking: [
            { character: 'JULIAN', start_zone: 'island_prep_side', end_zone: 'stove_zone', posture: 'standing' },
            { character: 'VANCE', start_zone: 'island_seating_side', end_zone: 'doorway_zone', posture: 'standing' },
          ],
        },
      ] as any,
      [
        { id: 'island_prep_side', posture: 'standing', furniture: 'Island prep' },
        { id: 'island_seating_side', posture: 'seated', furniture: 'Island barstool' },
        { id: 'stove_zone', posture: 'standing', furniture: 'Stove' },
        { id: 'doorway_zone', posture: 'standing', furniture: 'Doorway' },
      ] as any,
      [],
      [{ id: 'JULIAN', presence: 'on_camera' }, { id: 'VANCE', presence: 'on_camera' }],
    );

    const validator = new CoverageValidator(llm, undefined, stateMachine);
    const sequence = createBaseSequence();
    sequence.characters = [
      { id: 'JULIAN', dna_prompt: 'Julian', sex: 'male', age: '40s', voice_ref_wav: '', reference_images: [] },
      { id: 'VANCE', dna_prompt: 'Vance', sex: 'male', age: '50s', voice_ref_wav: '', reference_images: [] },
    ] as any;
    (sequence.scenes[0] as any).beats = [
      { beat_id: 'part2_mug_anomaly', description: 'Mug anomaly' },
      { beat_id: 'part3_false_retreat', description: 'False retreat' },
    ];
    if (sequence.scenes[0].relational_blocking) {
      sequence.scenes[0].relational_blocking.beats = [
        {
          beat_id: 'part2_mug_anomaly',
          description: 'Mug anomaly',
          actors: [
            { character: 'JULIAN', action_zone: 'island_prep_side', posture: 'standing' },
            { character: 'VANCE', action_zone: 'island_seating_side', posture: 'seated' },
          ],
        },
        {
          beat_id: 'part3_false_retreat',
          description: 'False retreat',
          actors: [
            { character: 'JULIAN', start_zone: 'island_prep_side', action_zone: 'stove_zone', posture: 'standing' },
            { character: 'VANCE', start_zone: 'island_seating_side', action_zone: 'doorway_zone', posture: 'standing' },
          ],
        },
      ] as any;
    }
    sequence.scenes[0].shots = [
      {
        shot_id: 'shot_028',
        beat: 'part2_mug_anomaly',
        subject: 'JULIAN',
        visual_details: 'Julian stands at the island prep side.',
        camera: { shot_type: 'MCU', focal_length_mm: 50, aperture: 'f/2.8', camera_movement: 'static', angle: 'frontal' },
        dialogue: { speaker_id: 'JULIAN', text: 'Are we finished here?', emotion: 'dismissive' },
        target_duration_seconds: 5.0,
        director_priority: 'must',
      } as any,
      {
        shot_id: 'shot_029',
        beat: 'part3_false_retreat',
        subject: 'VANCE',
        dramatic_role: 'dialogue_core',
        visual_details: 'Wide depth shot: Vance stands at the doorway zone holding the evidence box.',
        camera: { shot_type: 'WS', focal_length_mm: 24, aperture: 'f/4.0', camera_movement: 'static', angle: '3q_frontal_left' },
        dialogue: { speaker_id: 'VANCE', text: 'You are right, Doctor. I will get out of your hair.', emotion: 'apologetic' },
        target_duration_seconds: 6.0,
        director_priority: 'must',
      } as any,
    ];

    const result = await validator.validate(sequence);
    const part3Shots = result.sequence.scenes[0].shots.filter(s => s.beat === 'part3_false_retreat');
    expect(part3Shots.length).toBeGreaterThanOrEqual(2);
    expect(part3Shots[0].camera.shot_type).toBe('MWS');
    expect(part3Shots[0].dialogue?.text).toBeFalsy();
  });

  it('scopes Area 16a action-line and Area 18 dialogue completeness checks per scene in multi-scene sequences', async () => {
    const { ContinuityStateMachine } = await import('../src/pipeline/continuity-state');
    const fullMeta = {
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'MAINE_BOATSHED',
          standing_set_id: 'maine_boatshed_interview',
          beats: [
            {
              beat_id: 'part1_cal_open',
              characters: ['CAL'],
              props: ['YARD_LEDGER'],
              blocking: [{ character: 'CAL', start_zone: 'boatshed_chair_zone', end_zone: 'boatshed_chair_zone', posture: 'seated' }],
              action_blocks: ['@CAL rests his hand on $YARD_LEDGER.'],
              dialogue: [{ speaker_id: 'CAL', text: 'My condition was simple: I do not say his name on camera.' }],
            },
          ],
        },
        {
          scene_id: 'scene_02',
          location_id: 'SEATTLE_LAW_OFFICE',
          standing_set_id: 'seattle_law_office_interview',
          beats: [
            {
              beat_id: 'part1_nate_counter',
              characters: ['NATE'],
              props: ['ESPRESSO_CUP'],
              blocking: [{ character: 'NATE', start_zone: 'seattle_chair_zone', end_zone: 'seattle_chair_zone', posture: 'seated' }],
              action_blocks: ['@NATE sits in his office.'],
              dialogue: [{ speaker_id: 'NATE', text: 'I agreed to sit down because the record needs to be accurate.' }],
            },
          ],
        },
      ],
      zones: [
        { id: 'boatshed_chair_zone', posture: 'seated', furniture: 'canvas chair' },
        { id: 'seattle_chair_zone', posture: 'seated', furniture: 'leather chair' },
      ],
      props: [
        { id: 'YARD_LEDGER', prompt: 'Heavy leather-bound yard ledger', placement: 'surface({boatshed_chair_zone})' },
        { id: 'ESPRESSO_CUP', prompt: 'Porcelain espresso cup', placement: 'surface({seattle_chair_zone})' },
      ],
      characters: [
        { id: 'CAL', presence: 'on_camera' },
        { id: 'NATE', presence: 'on_camera' },
      ],
    };

    const beatSetMap = new Map<string, string>([
      ['part1_cal_open', 'maine_boatshed_interview'],
      ['part1_nate_counter', 'seattle_law_office_interview'],
    ]);
    const stateMachine = new ContinuityStateMachine(
      fullMeta.scenes.flatMap(s => s.beats) as any,
      fullMeta.zones as any,
      fullMeta.props as any,
      fullMeta.characters as any,
      beatSetMap,
    );

    const validator = new CoverageValidator(undefined, undefined, stateMachine, fullMeta as any);
    const sequence = createBaseSequence();
    sequence.characters = [
      { id: 'CAL', dna_prompt: 'Cal', sex: 'male', age: '40s', voice_ref_wav: '', reference_images: [] },
      { id: 'NATE', dna_prompt: 'Nate', sex: 'male', age: '30s', voice_ref_wav: '', reference_images: [] },
    ] as any;
    (sequence as any).props = fullMeta.props;
    sequence.scenes = [
      {
        scene_id: 'scene_01',
        location_id: 'MAINE_BOATSHED',
        standing_set_id: 'maine_boatshed_interview',
        situational_setup: 'Maine boatshed interview',
        beats: [{ beat_id: 'part1_cal_open', description: 'Cal opens' }],
        shots: [
          {
            shot_id: 'shot_001',
            beat: 'part1_cal_open',
            subject: 'CAL',
            visual_details: 'Wide master shot of Cal in the Maine boatshed resting his hand on the heavy leather-bound yard ledger.',
            camera: { shot_type: 'WS', focal_length_mm: 24, aperture: 'f/4.0', camera_movement: 'static', angle: 'frontal' },
            blocking_anchor: 'boatshed_chair_zone',
            dialogue: { speaker_id: 'CAL', text: 'My condition was simple: I do not say his name on camera.', emotion: 'guarded' },
            target_duration_seconds: 5.0,
          },
        ],
      } as any,
      {
        scene_id: 'scene_02',
        location_id: 'SEATTLE_LAW_OFFICE',
        standing_set_id: 'seattle_law_office_interview',
        situational_setup: 'Seattle law office interview',
        beats: [{ beat_id: 'part1_nate_counter', description: 'Nate counters' }],
        shots: [
          {
            shot_id: 'shot_002',
            beat: 'part1_nate_counter',
            subject: 'NATE',
            visual_details: 'Wide master shot of Nate in the Seattle law office.',
            camera: { shot_type: 'WS', focal_length_mm: 24, aperture: 'f/4.0', camera_movement: 'static', angle: 'frontal' },
            blocking_anchor: 'seattle_chair_zone',
            dialogue: { speaker_id: 'NATE', text: 'I agreed to sit down because the record needs to be accurate.', emotion: 'measured' },
            target_duration_seconds: 5.0,
          },
        ],
      } as any,
    ];

    const result = await validator.validate(sequence);
    const scene2Shots = result.sequence.scenes[1].shots;

    // Scene 2 must ONLY contain NATE shots and NEVER have CAL's dialogue or action lines injected from Scene 1!
    expect(scene2Shots.some(s => s.subject === 'CAL' || s.dialogue?.speaker_id === 'CAL')).toBe(false);
    expect(scene2Shots.some(s => (s.visual_details || '').toLowerCase().includes('yard ledger'))).toBe(false);
  });

  it('skips held personal prop inserts and emits clean 0-human cutaway for placed prop without prop-as-actor boilerplate', async () => {
    const { ContinuityStateMachine } = await import('../src/pipeline/continuity-state');
    const llm = createMockLLMProvider();
    const stateMachine = new ContinuityStateMachine(
      [
        {
          beat_id: 'part1_loose_gravel',
          axis_of_action: { actor_a: 'PRIYA', actor_b: 'BEN', a_side: 'east' },
          blocking: [
            { character: 'PRIYA', start_zone: 'detective_seat_zone', posture: 'seated', action: '$COFFEE_CUP' },
            { character: 'BEN', start_zone: 'suspect_seat_zone', posture: 'seated', action: '$SIGNING_PEN' },
          ],
        },
      ] as any,
      [
        { id: 'detective_seat_zone', posture: 'seated', furniture: 'Chair_Detective' },
        { id: 'suspect_seat_zone', posture: 'seated', furniture: 'Chair_Suspect' },
      ] as any,
      [
        { id: 'CONFESSION_SHEET', placement: { zone: 'suspect_seat_zone' } },
        { id: 'TOURBILLON_POUCH', placement: { zone: 'detective_seat_zone' } },
        { id: 'SIGNING_PEN', placement: { character: 'BEN' } },
      ] as any,
      [
        { id: 'PRIYA', presence: 'on_camera' },
        { id: 'BEN', presence: 'on_camera' },
      ],
    );

    const validator = new CoverageValidator(llm, undefined, stateMachine);
    const sequence = createBaseSequence();
    sequence.characters = [
      { id: 'PRIYA', dna_prompt: 'Priya', sex: 'female', age: '30s', voice_ref_wav: '', reference_images: [] },
      { id: 'BEN', dna_prompt: 'Ben', sex: 'male', age: '50s', voice_ref_wav: '', reference_images: [] },
    ] as any;
    sequence.props = [
      { id: 'CONFESSION_SHEET', prompt: 'White legal-size confession sheet.' },
      { id: 'SIGNING_PEN', prompt: 'Matte-black retractable Customs signing pen.' },
      { id: 'TOURBILLON_POUCH', prompt: 'Clear Customs zip-pouch containing six wristwatches.' },
    ] as any;
    (sequence.scenes[0] as any).beats = [{ beat_id: 'part1_loose_gravel', description: 'Loose gravel' }];
    sequence.scenes[0].shots = [
      {
        shot_id: 'shot_006',
        beat: 'part1_loose_gravel',
        subject: 'CONFESSION_SHEET',
        visual_details: 'Overhead view of the confession sheet while brass-stained fingertips hold the signing pen poised above the signature line.',
        camera: { shot_type: 'MS', focal_length_mm: 50, aperture: 'f/2.8', camera_movement: 'static', angle: 'frontal' },
        target_duration_seconds: 2.5,
        director_priority: 'must',
      } as any,
      {
        shot_id: 'shot_017',
        beat: 'part1_loose_gravel',
        subject: 'TOURBILLON_POUCH',
        visual_details: 'Tight insert on the clear tourbillon pouch containing six bare open-heart tourbillon wristwatches.',
        camera: { shot_type: 'INSERT', focal_length_mm: 65, aperture: 'f/2.8', camera_movement: 'pan_left', angle: 'frontal' },
        target_duration_seconds: 2.8,
        director_priority: 'must',
      } as any,
    ];

    const result = await validator.validate(sequence);
    const penInserts = result.sequence.scenes[0].shots.filter(
      s => s.camera?.shot_type === 'INSERT' && s.subject === 'SIGNING_PEN',
    );
    const sheetInserts = result.sequence.scenes[0].shots.filter(
      s => s.camera?.shot_type === 'INSERT' && s.subject === 'CONFESSION_SHEET',
    );
    // Held personal prop SIGNING_PEN is skipped under Approach 1 (and 'open-heart' never false-matches 'pen'),
    // while placed prop CONFESSION_SHEET emits a clean 0-human cutaway without prop-as-actor boilerplate.
    expect(penInserts).toHaveLength(0);
    expect(sheetInserts).toHaveLength(1);
    expect(sheetInserts[0].visual_details).toBe('Close-up insert detail shot of confession sheet resting in position.');
    expect(sheetInserts[0].visual_details.toLowerCase()).not.toContain('interacts');
  });

  it('never injects literal CHARACTER subject on INSERT/prop threshold or unowned arrival shots, while preserving real character entrance coverage', async () => {
    const llm = createMockLLMProvider();
    const validator = new CoverageValidator(llm);
    const sequence = createBaseSequence();
    sequence.characters = [
      { id: 'MARCUS', dna_prompt: 'Marcus', sex: 'male', age: '50s', voice_ref_wav: '', reference_images: [] },
      { id: 'NADIA', dna_prompt: 'Nadia', sex: 'female', age: '40s', voice_ref_wav: '', reference_images: [] },
    ] as any;
    sequence.props = [
      { id: 'SILVER_RECORDER', prompt: 'Silver voice recorder with red tamper seal.' },
    ] as any;
    (sequence.scenes[0] as any).beats = [{ beat_id: 'final_seal_flash', description: 'Seal flash' }];
    sequence.scenes[0].shots = [
      {
        shot_id: 'shot_insert_threshold',
        beat: 'final_seal_flash',
        subject: 'SILVER_RECORDER',
        visual_details: 'ECU of weathered fingers releasing the split red tamper seal on the silver recorder at the threshold partner.',
        camera: { shot_type: 'INSERT', focal_length_mm: 85, aperture: 'f/2.0', camera_movement: 'static', angle: 'close_up_detail' },
        target_duration_seconds: 2.0,
        director_priority: 'must',
      } as any,
      {
        shot_id: 'shot_prop_arrives',
        beat: 'final_seal_flash',
        subject: 'SILVER_RECORDER',
        visual_details: 'Medium close-up as the recorder arrives at the edge of the bench without any actor named.',
        camera: { shot_type: 'MS', focal_length_mm: 50, aperture: 'f/2.8', camera_movement: 'static', angle: 'frontal' },
        target_duration_seconds: 2.5,
        director_priority: 'must',
      } as any,
    ];

    const res1 = await validator.validate(sequence);
    const shots1 = res1.sequence.scenes[0].shots;
    expect(shots1.some(s => s.subject === 'CHARACTER')).toBe(false);
    expect(shots1.some(s => (s.dramatic_intent || '').includes('threshold entrance options'))).toBe(false);
    expect(shots1.some(s => (s.dramatic_intent || '').includes('start of'))).toBe(false);

    // Legitimate character entrance still injects threshold coverage with that real cast ID
    const seq2 = createBaseSequence();
    seq2.characters = sequence.characters;
    seq2.scenes[0].shots = [
      {
        shot_id: 'shot_marcus_enters',
        beat: 'final_seal_flash',
        subject: 'MARCUS',
        visual_details: 'MARCUS enters the lab quietly.',
        camera: { shot_type: 'MS', focal_length_mm: 50, aperture: 'f/2.8', camera_movement: 'static', angle: 'frontal' },
        target_duration_seconds: 3.0,
        director_priority: 'must',
      } as any,
    ];
    const res2 = await validator.validate(seq2);
    const entranceShots = res2.sequence.scenes[0].shots.filter(
      s => (s.dramatic_intent || '').includes('threshold entrance options'),
    );
    expect(entranceShots).toHaveLength(1);
    expect(entranceShots[0].subject).toBe('MARCUS');
  });

  it('Area 18: does not duplicate merged multi-line shots, injects missing lines chronologically, and keeps off-screen speakers off-camera', async () => {
    const llm = createMockLLMProvider();
    const fullMeta: any = {
      characters: [
        { id: 'HANNAH_HALVORSEN', dna_prompt: 'Hannah', presence: 'on_camera' },
        { id: 'BENNETT_BRENNAN', dna_prompt: 'Bennett', presence: 'on_camera' },
        { id: 'THE_CALLER', dna_prompt: 'Voice only', presence: 'voice_only' },
      ],
      props: [
        { id: 'SPEAKERPHONE', prompt: 'Black speakerphone on credenza', placement: 'surface({credenza_phone_zone})' },
      ],
      zones: [
        { id: 'supper_table_zone', posture: 'seated', furniture: 'dining table' },
        { id: 'credenza_phone_zone', posture: 'standing', furniture: 'credenza' },
      ],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'INT. PENTHOUSE - NIGHT',
          set_id: 'PENTHOUSE',
          set_zones: ['supper_table_zone', 'credenza_phone_zone'],
          beats: [
            {
              beat_id: 'ep01_ch01_beat_1',
              line: 1,
              directives: {},
              action_blocks: ['Rain sheets the glass.'],
              characters: ['HANNAH_HALVORSEN', 'BENNETT_BRENNAN', 'THE_CALLER'],
              props: ['SPEAKERPHONE'],
              zones: ['supper_table_zone', 'credenza_phone_zone'],
              blocking: [
                { character: 'HANNAH_HALVORSEN', start_zone: 'supper_table_zone', posture: 'seated' },
                { character: 'BENNETT_BRENNAN', start_zone: 'credenza_phone_zone', posture: 'standing' },
              ],
              dialogue: [
                { speaker_id: 'BENNETT_BRENNAN', text: 'Details do not pay the margin.' },
                { speaker_id: 'BENNETT_BRENNAN', text: 'Say the line. The short one.' },
                { speaker_id: 'THE_CALLER', text: 'Equity fails. Pledges fail. Confirmation receipt only.', off_screen: true },
                { speaker_id: 'HANNAH_HALVORSEN', text: 'What do we call that?' },
              ],
            },
          ],
        },
      ],
    };

    const { ContinuityStateMachine } = await import('../src/pipeline/continuity-state');
    const sm = new ContinuityStateMachine(
      fullMeta.scenes[0].beats,
      fullMeta.zones,
      fullMeta.props,
      fullMeta.characters,
    );
    const validator = new CoverageValidator(llm, undefined, sm, fullMeta);
    const sequence = createBaseSequence();
    sequence.characters = fullMeta.characters;
    sequence.props = fullMeta.props;
    (sequence.scenes[0] as any).beats = [{ beat_id: 'ep01_ch01_beat_1', description: 'Penthouse' }];
    sequence.scenes[0].shots = [
      {
        shot_id: 'shot_001',
        beat: 'ep01_ch01_beat_1',
        subject: 'BENNETT_BRENNAN',
        visual_details: 'Bennett glares across the table.',
        camera: { shot_type: 'MCU', focal_length_mm: 50, aperture: 'f/2.8', camera_movement: 'static', angle: 'eye_level' },
        dialogue: { speaker_id: 'BENNETT_BRENNAN', text: 'Details do not pay the margin. Say the line. The short one.', emotion: 'clipped' },
        target_duration_seconds: 5,
        director_priority: 'must',
      } as any,
      {
        shot_id: 'shot_002',
        beat: 'ep01_ch01_beat_1',
        subject: 'HANNAH_HALVORSEN',
        visual_details: 'Hannah looks up coolly.',
        camera: { shot_type: 'CU', focal_length_mm: 65, aperture: 'f/2.0', camera_movement: 'static', angle: 'eye_level' },
        dialogue: { speaker_id: 'HANNAH_HALVORSEN', text: 'What do we call that?', emotion: 'cool' },
        target_duration_seconds: 3,
        director_priority: 'must',
      } as any,
    ];

    const res = await validator.validate(sequence);
    const shots = res.sequence.scenes[0].shots;
    // Merged Bennett line must NOT be duplicated
    const sayLineShots = shots.filter(s => s.dialogue?.text?.includes('Say the line.'));
    expect(sayLineShots).toHaveLength(1);
    // Missing off-screen caller line MUST be injected chronologically BEFORE Hannah's line and NOT use THE_CALLER as subject
    const callerIdx = shots.findIndex(s => s.dialogue?.text?.includes('Equity fails.'));
    const hannahIdx = shots.findIndex(s => s.dialogue?.text?.includes('What do we call that?'));
    expect(callerIdx).toBeGreaterThan(-1);
    expect(callerIdx).toBeLessThan(hannahIdx);
    expect(shots[callerIdx].subject).toBe('SPEAKERPHONE');
    expect(shots[callerIdx].subject).not.toBe('THE_CALLER');
    expect((shots[callerIdx].dialogue as any).off_screen).toBe(true);
    expect(shots.some(s => s.subject === 'THE_CALLER')).toBe(false);
  });

  it('Area 17b: preserves multiple INSERT shots on the same prop carrying distinct dialogue lines', async () => {
    const llm = createMockLLMProvider();
    const validator = new CoverageValidator(llm);
    const sequence = createBaseSequence();
    sequence.props = [{ id: 'SPEAKERPHONE', prompt: 'Black speakerphone.' }] as any;
    (sequence.scenes[0] as any).beats = [{ beat_id: 'b1', description: 'Call' }];
    sequence.scenes[0].shots = [
      {
        shot_id: 'shot_010',
        beat: 'b1',
        subject: 'SPEAKERPHONE',
        visual_details: 'Tight on speakerphone as amber light blinks.',
        camera: { shot_type: 'INSERT', focal_length_mm: 85, aperture: 'f/2.0', camera_movement: 'static', angle: 'close_up_detail' },
        dialogue: { speaker_id: 'THE_CALLER', text: 'Playback. For the room.', emotion: 'flat', off_screen: true },
        target_duration_seconds: 3,
        director_priority: 'must',
      } as any,
      {
        shot_id: 'shot_011',
        beat: 'b1',
        subject: 'SPEAKERPHONE',
        visual_details: 'Speakerphone vibrates on the credenza.',
        camera: { shot_type: 'INSERT', focal_length_mm: 85, aperture: 'f/2.0', camera_movement: 'static', angle: 'close_up_detail' },
        dialogue: { speaker_id: 'THE_CALLER', text: 'Equity fails. Pledges fail. Confirmation receipt only.', emotion: 'flat', off_screen: true },
        target_duration_seconds: 4,
        director_priority: 'must',
      } as any,
    ];

    const res = await validator.validate(sequence);
    const speakerInserts = res.sequence.scenes[0].shots.filter(s => s.subject === 'SPEAKERPHONE' && s.camera?.shot_type === 'INSERT');
    expect(speakerInserts).toHaveLength(2);
  });

  it('Area 10: skips INSERT shots, avoids generic material token matches, and filters cross-set props', async () => {
    const llm = createMockLLMProvider();
    const fullMeta: any = {
      characters: [{ id: 'SIMONE', dna_prompt: 'Simone', presence: 'on_camera' }],
      props: [
        { id: 'BRIEFCASE', prompt: 'Leather briefcase', placement: 'surface({supper_table_zone})' },
        { id: 'BRASS_LOCKDOWN_LEVER', prompt: 'Brass lockdown lever', placement: 'surface({switchboard_console_zone})' },
        { id: 'SILVER_CHAMPAGNE_KEY', prompt: 'Silver champagne key', placement: 'surface({desk_forensics_zone})' },
      ],
      zones: [
        { id: 'supper_table_zone', posture: 'seated', furniture: 'dining table' },
        { id: 'switchboard_console_zone', posture: 'standing', furniture: 'switchboard' },
        { id: 'desk_forensics_zone', posture: 'seated', furniture: 'desk' },
      ],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'INT. PENTHOUSE - NIGHT',
          set_id: 'PENTHOUSE',
          set_zones: ['supper_table_zone'],
          beats: [
            {
              beat_id: 'ep01_ch04_beat_1',
              line: 1,
              directives: {},
              action_blocks: [],
              characters: ['SIMONE'],
              props: ['BRIEFCASE'],
              zones: ['supper_table_zone'],
              blocking: [{ character: 'SIMONE', start_zone: 'supper_table_zone', posture: 'seated' }],
              dialogue: [],
            },
          ],
        },
      ],
    };
    const { ContinuityStateMachine } = await import('../src/pipeline/continuity-state');
    const sm = new ContinuityStateMachine(
      fullMeta.scenes[0].beats,
      fullMeta.zones,
      fullMeta.props,
      fullMeta.characters,
    );
    const validator = new CoverageValidator(llm, undefined, sm, fullMeta);
    const sequence = createBaseSequence();
    sequence.characters = fullMeta.characters;
    sequence.props = fullMeta.props;
    (sequence.scenes[0] as any).beats = [{ beat_id: 'ep01_ch04_beat_1', description: 'Penthouse' }];
    sequence.scenes[0].shots = [
      {
        shot_id: 'shot_069',
        beat: 'ep01_ch04_beat_1',
        subject: 'BRIEFCASE',
        visual_details: 'Tight insert on the briefcase holding a brass clasp open.',
        camera: { shot_type: 'INSERT', focal_length_mm: 85, aperture: 'f/2.0', camera_movement: 'static', angle: 'close_up_detail' },
        target_duration_seconds: 2,
        director_priority: 'must',
      } as any,
      {
        shot_id: 'shot_070',
        beat: 'ep01_ch04_beat_1',
        subject: 'SIMONE',
        visual_details: 'Simone holds a brass clasp and a silver thimble.',
        camera: { shot_type: 'MCU', focal_length_mm: 50, aperture: 'f/2.8', camera_movement: 'static', angle: 'eye_level' },
        target_duration_seconds: 3,
        director_priority: 'must',
      } as any,
    ];

    const res = await validator.validate(sequence);
    const subjects = res.sequence.scenes[0].shots.map(s => s.subject);
    expect(subjects).not.toContain('BRASS_LOCKDOWN_LEVER');
    expect(subjects).not.toContain('SILVER_CHAMPAGNE_KEY');
  });

  it('Area 17: keeps distant non-injected silent reaction shots in single-beat scenes', async () => {
    const llm = createMockLLMProvider();
    const validator = new CoverageValidator(llm);
    const sequence = createBaseSequence();
    (sequence.scenes[0] as any).beats = [{ beat_id: 'single_beat', description: 'One beat' }];
    sequence.scenes[0].shots = [
      {
        shot_id: 'shot_001',
        beat: 'single_beat',
        subject: 'SARAH',
        visual_details: 'Sarah delivers opening line with crisp poise.',
        camera: { shot_type: 'MCU', focal_length_mm: 50, aperture: 'f/2.8', camera_movement: 'static', angle: 'eye_level' },
        dialogue: { speaker_id: 'SARAH', text: 'Opening line here.', emotion: 'calm' },
        target_duration_seconds: 3,
        director_priority: 'must',
      } as any,
      {
        shot_id: 'shot_002',
        beat: 'single_beat',
        subject: 'JOHN',
        visual_details: 'John responds quietly from across the desk.',
        camera: { shot_type: 'MCU', focal_length_mm: 50, aperture: 'f/2.8', camera_movement: 'static', angle: 'eye_level' },
        dialogue: { speaker_id: 'JOHN', text: 'First reply.', emotion: 'guarded' },
        target_duration_seconds: 3,
        director_priority: 'must',
      } as any,
      {
        shot_id: 'shot_003',
        beat: 'single_beat',
        subject: 'JOHN',
        visual_details: 'John turns back toward the doorway.',
        camera: { shot_type: 'CU', focal_length_mm: 65, aperture: 'f/2.0', camera_movement: 'static', angle: 'eye_level' },
        dialogue: { speaker_id: 'JOHN', text: 'Second reply.', emotion: 'tense' },
        target_duration_seconds: 3,
        director_priority: 'must',
      } as any,
      {
        shot_id: 'shot_004',
        beat: 'single_beat',
        subject: 'JOHN',
        visual_details: 'John lowers his gaze in silence.',
        camera: { shot_type: 'CU', focal_length_mm: 65, aperture: 'f/2.0', camera_movement: 'static', angle: 'eye_level' },
        dialogue: { speaker_id: 'JOHN', text: 'Third reply.', emotion: 'quiet' },
        target_duration_seconds: 3,
        director_priority: 'must',
      } as any,
      {
        shot_id: 'shot_005',
        beat: 'single_beat',
        subject: 'SARAH',
        visual_details: 'Sarah pauses, absorbing the revelation in tense silence.',
        camera: { shot_type: 'MCU', focal_length_mm: 50, aperture: 'f/2.8', camera_movement: 'static', angle: 'eye_level' },
        dramatic_role: 'reaction',
        target_duration_seconds: 2.5,
        director_priority: 'should',
      } as any,
    ];

    const res = await validator.validate(sequence);
    expect(res.sequence.scenes[0].shots.some(s => s.shot_id === 'shot_005')).toBe(true);
  });

  it('multi-scene scoping: excludes scene-local V.O.-only characters from silent reaction injection', async () => {
    const llm = createMockLLMProvider();
    const fullMeta: any = {
      characters: [
        { id: 'SIMONE', dna_prompt: 'Simone', presence: 'on_camera' },
        { id: 'HANNAH', dna_prompt: 'Hannah', presence: 'on_camera' },
      ],
      props: [],
      zones: [{ id: 'desk_zone', posture: 'seated', furniture: 'desk' }],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'INT. SUITE - NIGHT',
          set_id: 'SUITE',
          beats: [
            {
              beat_id: 'b1',
              line: 1,
              directives: {},
              action_blocks: ['@HANNAH stands.'],
              characters: ['HANNAH'],
              props: [],
              zones: ['desk_zone'],
              blocking: [{ character: 'HANNAH', start_zone: 'desk_zone', posture: 'standing' }],
              dialogue: [{ speaker_id: 'HANNAH', text: 'We stay upstairs.' }],
            },
          ],
        },
        {
          scene_id: 'scene_02',
          location_id: 'INT. OFFICE - NIGHT',
          set_id: 'OFFICE',
          beats: [
            {
              beat_id: 'b2',
              line: 20,
              directives: {},
              action_blocks: ['The back office is empty except for @SIMONE.'],
              characters: ['SIMONE', 'HANNAH'],
              props: [],
              zones: ['desk_zone'],
              blocking: [{ character: 'SIMONE', start_zone: 'desk_zone', posture: 'seated' }],
              dialogue: [
                { speaker_id: 'SIMONE', text: 'Concierge desk, Mrs. Brennan.' },
                { speaker_id: 'HANNAH', text: 'The coffee is lovely, Simone.', off_screen: true },
              ],
            },
          ],
        },
      ],
    };
    const { ContinuityStateMachine } = await import('../src/pipeline/continuity-state');
    const sm = new ContinuityStateMachine(
      fullMeta.scenes.flatMap((s: any) => s.beats),
      fullMeta.zones,
      fullMeta.props,
      fullMeta.characters,
    );
    const validator = new CoverageValidator(llm, undefined, sm, fullMeta);
    const sequence = createBaseSequence();
    sequence.characters = fullMeta.characters;
    sequence.scenes = [
      {
        scene_id: 'scene_01',
        location_id: 'INT. SUITE - NIGHT',
        beats: [{ beat_id: 'b1', description: 'Suite' }],
        shots: [
          {
            shot_id: 'shot_001',
            beat: 'b1',
            subject: 'HANNAH',
            visual_details: 'Hannah speaks.',
            camera: { shot_type: 'MCU', focal_length_mm: 50, aperture: 'f/2.8', camera_movement: 'static', angle: 'eye_level' },
            dialogue: { speaker_id: 'HANNAH', text: 'We stay upstairs.', emotion: 'calm' },
            target_duration_seconds: 3,
            director_priority: 'must',
          },
        ],
      },
      {
        scene_id: 'scene_02',
        location_id: 'INT. OFFICE - NIGHT',
        beats: [{ beat_id: 'b2', description: 'Office' }],
        shots: [
          {
            shot_id: 'shot_002',
            beat: 'b2',
            subject: 'SIMONE',
            visual_details: 'Simone answers the switchboard.',
            camera: { shot_type: 'MCU', focal_length_mm: 50, aperture: 'f/2.8', camera_movement: 'static', angle: 'eye_level' },
            dialogue: { speaker_id: 'SIMONE', text: 'Concierge desk, Mrs. Brennan.', emotion: 'warm' },
            target_duration_seconds: 3,
            director_priority: 'must',
          },
          {
            shot_id: 'shot_003',
            beat: 'b2',
            subject: 'SIMONE',
            visual_details: 'Simone listens through the earpiece.',
            camera: { shot_type: 'CU', focal_length_mm: 65, aperture: 'f/2.0', camera_movement: 'static', angle: 'eye_level' },
            dialogue: { speaker_id: 'HANNAH', text: 'The coffee is lovely, Simone.', emotion: 'calm', off_screen: true },
            target_duration_seconds: 3,
            director_priority: 'must',
          },
        ],
      },
    ] as any;

    const res = await validator.validate(sequence);
    const scene2Subjects = res.sequence.scenes[1].shots.map(s => s.subject);
    expect(scene2Subjects).not.toContain('HANNAH');
  });

  it('Area 12c: breaks 4+ consecutive clean-single runs with dirty OTS and adds motivated 3D camera motion while keeping closing hold Static', async () => {
    const zones: any[] = [
      { id: 'desk_zone', furniture: 'walnut desk', posture: 'seated' },
      { id: 'visitor_chair_zone', furniture: 'leather visitor chair', posture: 'seated' },
    ];
    const beats: any[] = [
      {
        beat_id: 'b1',
        characters: ['SIMONE', 'BENNETT'],
        axis_of_action: { actor_a: 'SIMONE', actor_b: 'BENNETT', side_for_coverage: 'south' },
        blocking: [
          { character: 'SIMONE', start_zone: 'desk_zone', posture: 'seated' },
          { character: 'BENNETT', start_zone: 'visitor_chair_zone', posture: 'seated' },
        ],
      },
    ];
    const { ContinuityStateMachine } = await import('../src/pipeline/continuity-state');
    const sm = new ContinuityStateMachine(beats, zones, []);
    const validator = new CoverageValidator(undefined, undefined, sm);
    const sequence = createBaseSequence();
    sequence.characters = [
      { id: 'SIMONE', dna_prompt: '70s concierge' },
      { id: 'BENNETT', dna_prompt: '40s executive' },
    ] as any;
    sequence.scenes = [
      {
        scene_id: 'scene_01',
        location_id: 'INT. BACK OFFICE - NIGHT',
        beats: [{ beat_id: 'b1', description: 'Desk confrontation' }],
        shots: [
          {
            shot_id: 'shot_001',
            beat: 'b1',
            subject: 'room.center',
            visual_details: 'Wide master of Simone and Bennett across the desk.',
            camera: { shot_type: 'WS', focal_length_mm: 28, aperture: 'f/4.0', camera_movement: 'Static', angle: 'frontal' },
            target_duration_seconds: 3.5,
            director_priority: 'must',
          },
          {
            shot_id: 'shot_002',
            beat: 'b1',
            subject: 'SIMONE',
            visual_details: 'Simone slides the carbon log forward.',
            camera: { shot_type: 'MCU', focal_length_mm: 50, aperture: 'f/2.8', camera_movement: 'Static', angle: '3q_frontal_left' },
            dialogue: { speaker_id: 'SIMONE', text: 'Two calls left Suite 1010.', emotion: 'calm' },
            target_duration_seconds: 4,
            director_priority: 'must',
          },
          {
            shot_id: 'shot_003',
            beat: 'b1',
            subject: 'BENNETT',
            visual_details: 'Bennett leans over the blotter.',
            camera: { shot_type: 'MCU', focal_length_mm: 50, aperture: 'f/2.8', camera_movement: 'Static', angle: '3q_frontal_right' },
            dialogue: { speaker_id: 'BENNETT', text: 'My wife called room service.', emotion: 'cool' },
            target_duration_seconds: 4,
            director_priority: 'should',
          },
          {
            shot_id: 'shot_004',
            beat: 'b1',
            subject: 'SIMONE',
            visual_details: 'Simone taps the ink stamp.',
            dramatic_role: 'pivot',
            camera: { shot_type: 'CU', focal_length_mm: 85, aperture: 'f/2.0', camera_movement: 'Static', angle: '3q_frontal_left' },
            dialogue: { speaker_id: 'SIMONE', text: 'Room service closes at eleven.', emotion: 'measured' },
            target_duration_seconds: 4,
            director_priority: 'must',
          },
          {
            shot_id: 'shot_005',
            beat: 'b1',
            subject: 'BENNETT',
            visual_details: 'Bennett freezes mid-reach.',
            dramatic_role: 'climax',
            is_emotional_turn: true,
            camera: { shot_type: 'CU', focal_length_mm: 85, aperture: 'f/2.0', camera_movement: 'Static', angle: '3q_frontal_right' },
            dialogue: { speaker_id: 'BENNETT', text: 'Name your price, Simone.', emotion: 'cold' },
            target_duration_seconds: 4,
            director_priority: 'must',
          },
          {
            shot_id: 'shot_006',
            beat: 'b1',
            subject: 'SIMONE',
            visual_details: 'Simone closes the brass clasp.',
            dramatic_role: 'climax',
            camera: { shot_type: 'CU', focal_length_mm: 85, aperture: 'f/2.0', camera_movement: 'Static', angle: '3q_frontal_left' },
            dialogue: { speaker_id: 'SIMONE', text: 'I already billed the room.', emotion: 'quiet' },
            target_duration_seconds: 4,
            director_priority: 'must',
          },
        ],
      },
    ] as any;

    const res = await validator.validate(sequence);
    const outShots = res.sequence.scenes[0].shots;
    const otsCount = outShots.filter(s => (s.camera.shot_type || '').toUpperCase() === 'OTS').length;
    const dollyCount = outShots.filter(
      s => (s.camera.camera_movement || '').toLowerCase() === 'slow_dolly_in',
    ).length;
    const closingShot = outShots[outShots.length - 1];

    expect(otsCount).toBeGreaterThanOrEqual(2);
    expect(dollyCount).toBeGreaterThanOrEqual(1);
    expect((closingShot.camera.camera_movement || 'static').toLowerCase()).toBe('static');
  });

  it('remaps reuse_source_shot_id through local re-indexing, clears dangling non-reuse refs, and preserves cross-scene asset_mode reuse refs', async () => {
    const { ensureGlobalSequentialShotIds } = await import('../src/pipeline/director-shotlist-generator');
    const validator = new CoverageValidator();
    const sequence = createBaseSequence();
    sequence.characters = [
      { id: 'WALTER_ZIMMER', dna_prompt: '64yo bartender' },
      { id: 'HASSAN_CALLAHAN', dna_prompt: '38yo sergeant' },
    ] as any;
    sequence.scenes = [
      {
        scene_id: 'scene_03',
        location_id: 'INT. TAVERN - NIGHT',
        beats: [{ beat_id: 'ep01_ch03_beat_2', description: 'Bar confrontation' }],
        shots: [
          {
            shot_id: 'shot_046',
            beat: 'ep01_ch03_beat_2',
            subject: 'room.center',
            visual_details: 'Wide shot of the tavern bar.',
            camera: { shot_type: 'WS', focal_length_mm: 28, aperture: 'f/4.0', camera_movement: 'static', angle: 'frontal' },
            target_duration_seconds: 3.5,
            director_priority: 'must',
          },
          {
            shot_id: 'shot_047',
            beat: 'ep01_ch03_beat_2',
            subject: 'WALTER_ZIMMER',
            visual_details: 'Close-up on Walter Zimmer behind the bar delivering first chunk.',
            camera: { shot_type: 'CU', focal_length_mm: 85, aperture: 'f/2.0', camera_movement: 'static', angle: '3q_frontal_left' },
            dialogue: { speaker_id: 'WALTER_ZIMMER', text: 'Good. Heroes are hell on a fixed income.', emotion: 'dry' },
            target_duration_seconds: 6.0,
            director_priority: 'must',
          },
          {
            shot_id: 'shot_048',
            beat: 'ep01_ch03_beat_2',
            subject: 'WALTER_ZIMMER',
            reuse_source_shot_id: 'shot_047',
            visual_details: 'Medium close-up on Walter Zimmer delivering second chunk.',
            camera: { shot_type: 'MCU', focal_length_mm: 50, aperture: 'f/2.8', camera_movement: 'static', angle: 'profile_left' },
            dialogue: { speaker_id: 'WALTER_ZIMMER', text: 'You want to shake Town Hall, count who is standing under it first.', emotion: 'dry' },
            target_duration_seconds: 6.0,
            director_priority: 'must',
          },
          {
            shot_id: 'shot_049',
            beat: 'ep01_ch03_beat_2',
            subject: 'HASSAN_CALLAHAN',
            reuse_source_shot_id: 'shot_999',
            visual_details: 'Medium close-up on Hassan reacting silently.',
            camera: { shot_type: 'MCU', focal_length_mm: 50, aperture: 'f/2.8', camera_movement: 'static', angle: '3q_frontal_right' },
            target_duration_seconds: 3.0,
            director_priority: 'should',
          },
          {
            shot_id: 'shot_050',
            beat: 'ep01_ch03_beat_2',
            subject: 'room.center',
            asset_mode: 'reuse',
            reuse_source_shot_id: 'shot_001',
            visual_details: 'Loop wake establishing shot reused from scene 1.',
            camera: { shot_type: 'MWS', focal_length_mm: 35, aperture: 'f/4.0', camera_movement: 'static', angle: 'frontal' },
            target_duration_seconds: 2.0,
            director_priority: 'should',
          },
        ],
      },
    ] as any;

    const res = await validator.validate(sequence);
    const patchedScene3 = res.sequence.scenes[0];
    const walterFirst = patchedScene3.shots.find((s: any) => s.dialogue?.text?.includes('Heroes are hell'))!;
    const walterSecond = patchedScene3.shots.find((s: any) => s.dialogue?.text?.includes('shake Town Hall'))! as any;
    const hassanShot = patchedScene3.shots.find((s: any) => s.visual_details?.includes('Hassan reacting silently'))! as any;
    const loopShot = patchedScene3.shots.find((s: any) => s.visual_details?.includes('Loop wake establishing'))! as any;

    expect(walterSecond.reuse_source_shot_id).toBe(walterFirst.shot_id);
    expect(hassanShot.reuse_source_shot_id).toBeUndefined();
    expect(loopShot.reuse_source_shot_id).toBe('shot_001');

    // After global renumbering across preceding scenes, reuse_source_shot_id points to Walter CU's final global ID
    const scene1 = { scene_id: 'scene_01', shots: [{ shot_id: 'shot_001', visual_details: 's1' }] };
    const scene2 = { scene_id: 'scene_02', shots: [{ shot_id: 'shot_002', visual_details: 's2' }] };
    ensureGlobalSequentialShotIds([scene1, scene2, patchedScene3]);
    expect(walterSecond.reuse_source_shot_id).toBe(walterFirst.shot_id);
    expect(walterFirst.shot_id).not.toBe('shot_001');
    expect(loopShot.reuse_source_shot_id).toBe('shot_001');
  });

  it('inserts conspirator 2S shots immediately after turnBeat instead of appending after later beats', async () => {
    const llm: LLMProvider = {
      generateText: vi.fn().mockResolvedValue('Mock text'),
      generateObject: vi.fn().mockImplementation(async (prompt: string) => {
        if (String(prompt).toLowerCase().includes('relationship')) {
          return {
            pairs: [
              {
                character_a: 'SARAH',
                character_b: 'MARK',
                relationship: 'conspirators',
                confidence: 0.9,
                rationale: 'Shared complicit glance',
              },
            ],
          };
        }
        return {
          evaluations: [],
          director_test_eval: {
            can_shorten: true,
            can_adjust_pauses: true,
            can_change_perspective: true,
            continuity_concealable: true,
            audio_clean: true,
          },
        };
      }),
    };
    const validator = new CoverageValidator(llm);
    const sequence = createBaseSequence();
    sequence.scenes[0].shots = [
      {
        shot_id: 'shot_001',
        beat: 'beat_01',
        subject: 'room.center',
        visual_details: 'Wide establishing shot.',
        camera: { shot_type: 'WS', focal_length_mm: 24, aperture: 'f/4.0', camera_movement: 'Static', angle: 'frontal' },
        target_duration_seconds: 3.0,
        director_priority: 'must',
      } as any,
      {
        shot_id: 'shot_002',
        beat: 'beat_01',
        subject: 'SARAH',
        dramatic_role: 'emotional_turn',
        visual_details: 'SARAH stares at MARK across the desk.',
        camera: { shot_type: 'CU', focal_length_mm: 85, aperture: 'f/2.0', camera_movement: 'Static', angle: 'frontal' },
        dialogue: { speaker_id: 'SARAH', text: 'Sign it now.', emotion: 'cold' },
        target_duration_seconds: 3.0,
        director_priority: 'must',
      } as any,
      {
        shot_id: 'shot_003',
        beat: 'beat_02',
        subject: 'MARK',
        visual_details: 'MARK closes the binder.',
        camera: { shot_type: 'MCU', focal_length_mm: 50, aperture: 'f/2.8', camera_movement: 'Static', angle: 'frontal' },
        dialogue: { speaker_id: 'MARK', text: 'It is done.', emotion: 'quiet' },
        target_duration_seconds: 3.0,
        director_priority: 'must',
      } as any,
    ];

    const res = await validator.validate(sequence);
    const shots = res.sequence.scenes[0].shots;
    const twoShotIdx = shots.findIndex(
      (s: any) => s.camera?.shot_type === '2S' && s.visual_details?.includes('exchanging a glance'),
    );
    const firstBeat02Idx = shots.findIndex((s: any) => s.beat === 'beat_02');
    expect(twoShotIdx).toBeGreaterThan(-1);
    expect(shots[twoShotIdx].beat).toBe('beat_01');
    expect(firstBeat02Idx).toBeGreaterThan(twoShotIdx);
  });
});



