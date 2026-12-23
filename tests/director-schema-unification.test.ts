import { describe, it, expect, vi } from 'vitest';
import { DramaticDirector } from '../src/pipeline/dramatic-director';
import { CoverageValidator } from '../src/pipeline/coverage-validator';
import { DirectorSequence, DirectorSequenceSchema } from '../src/schemas/director-sequence';
import { StandingSetCatalog } from '../src/pipelines/blender3d/StandingSetCatalog';

describe('Director Sequence Schema Unification', () => {
  const sampleDirectorSequence: DirectorSequence = {
    movie_id: 'test-unified-movie',
    metadata: {
      title: 'Unified Schema Test',
      global_style: 'Cinematic Noir',
    },
    characters: [
      {
        id: 'DETECTIVE',
        dna_prompt: 'Rugged detective in worn trench coat',
        voice_ref_wav: 'voices/detective.wav',
      },
      {
        id: 'SUSPECT',
        dna_prompt: 'Nervous suspect in wrinkled suit',
        voice_ref_wav: 'voices/suspect.wav',
      },
    ],
    locations: [
      {
        id: 'INT. INTERROGATION ROOM - NIGHT',
        location_prompt: 'Dimly lit police interrogation room',
      },
    ],
    scenes: [
      {
        scene_id: 'scene_01',
        location_id: 'INT. INTERROGATION ROOM - NIGHT',
        synopsis: 'Detective presses suspect for answers.',
        beats: [
          { beat_id: 'beat_1', description: 'Detective confronts suspect.' },
        ],
        shots: [
          {
            shot_id: 'shot_001',
            beat: 'beat_1',
            shot_type: 'MCU',
            camera_movement: 'static',
            visual_details: 'Detective leaning forward aggressively.',
            dramatic_intent: 'Establish power dynamic',
            subject: 'DETECTIVE',
            look_direction: 'frame_right',
            handle_pre_seconds: 0.5,
            handle_post_seconds: 0.5,
            reaction_stakes: 'Critical turning point',
            dialogue: {
              speaker_id: 'DETECTIVE',
              text: 'Where were you at midnight?',
              emotion: 'accusing',
            },
            target_duration_seconds: 3.5,
            director_priority: 'must',
            audio: {
              room_tone_profile: 'police_interrogation_room_acoustic',
              score_cue: 'low_tension_drone',
            },
          },
        ],
      },
    ],
  };

  it('DramaticDirector should direct a DirectorSequence directly without dropping director fields', async () => {
    const mockLlmProvider: any = {
      generateObject: vi.fn().mockResolvedValue({
        scene_id: 'scene_01',
        location_id: 'INT. INTERROGATION ROOM - NIGHT',
        situational_setup: 'Detective presses suspect for answers.',
        shots: [
          {
            shot_id: 'shot_001',
            beat: 'beat_1',
            visual_details: 'Detective leaning forward with intense stare.',
            camera: {
              shot_type: 'CU',
              focal_length_mm: 50,
              aperture: 'f/2.0',
              camera_movement: 'slow_dolly_in',
              angle: 'eye_level',
            },
            blocking_anchor: 'DETECTIVE',
            dialogue: {
              speaker_id: 'DETECTIVE',
              text: 'Where were you at midnight?',
              emotion: 'accusing',
            },
            target_duration_seconds: 3.5,
            director_priority: 'must',
            dramatic_intent: 'Heighten intimacy and pressure',
          },
        ],
      }),
    };

    const catalog = new StandingSetCatalog('/dev/null');
    catalog.getAllSets = vi.fn().mockReturnValue([]);

    const director = new DramaticDirector(
      mockLlmProvider,
      catalog,
      'Directing reference content',
      'Camera angle framework'
    );

    const result = await director.direct(sampleDirectorSequence);

    // Verify valid DirectorSequence schema
    expect(() => DirectorSequenceSchema.parse(result)).not.toThrow();

    // Verify metadata and director fields were preserved
    const shot = result.scenes[0].shots[0];
    expect(shot.shot_id).toBe('shot_001');
    expect(shot.look_direction).toBe('frame_right');
    expect(shot.handle_pre_seconds).toBe(0.5);
    expect(shot.handle_post_seconds).toBe(0.5);
    expect(shot.reaction_stakes).toBe('Critical turning point');
    expect(shot.audio?.room_tone_profile).toBe('police_interrogation_room_acoustic');
  });

  it('CoverageValidator should validate a DirectorSequence directly', async () => {
    const validator = new CoverageValidator();
    const { sequence, reports } = await validator.validate(sampleDirectorSequence);

    expect(() => DirectorSequenceSchema.parse(sequence)).not.toThrow();
    expect(sequence.scenes[0].shots.length).toBeGreaterThanOrEqual(1);
    expect(reports[0].score).toBeGreaterThan(0);
  });

  it('DirectorSequenceSchema should parse part property and distinguish reuse vs generate shots', () => {
    const loopSequence: DirectorSequence = {
      movie_id: 'test-loop-movie',
      metadata: {
        title: 'Room 408 Loop Test',
        global_style: 'Cinematic Noir',
      },
      characters: [
        {
          id: 'IRIS',
          dna_prompt: 'Woman in emerald room',
          voice_ref_wav: 'voices/iris.wav',
        },
      ],
      locations: [
        {
          id: 'INT. HOTEL ROOM 408 - NIGHT',
          location_prompt: 'Hotel room 408 at night',
        },
      ],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'INT. HOTEL ROOM 408 - NIGHT',
          synopsis: 'Iris wakes in time loop.',
          beats: [
            { beat_id: 'wake_loop_1', description: 'Iris wakes loop 1' },
            { beat_id: 'wake_loop_2', description: 'Iris wakes loop 2' },
          ],
          shots: [
            {
              shot_id: 'shot_001',
              beat: 'wake_loop_1',
              part: 1,
              shot_type: 'WS',
              camera_movement: 'static',
              asset_mode: 'generate',
              loop_iteration: 1,
              visual_details: 'Iris waking in bed, canonical establishing.',
              target_duration_seconds: 3.0,
            },
            {
              shot_id: 'shot_002',
              beat: 'wake_loop_2',
              part: 2,
              shot_type: 'WS',
              camera_movement: 'static',
              asset_mode: 'reuse',
              reuse_source_shot_id: 'shot_001',
              loop_iteration: 2,
              visual_details: 'Iris waking in bed, exact canonical repeat.',
              target_duration_seconds: 3.0,
            },
            {
              shot_id: 'shot_003',
              beat: 'wake_loop_2',
              part: 2,
              shot_type: 'MCU',
              camera_movement: 'static',
              asset_mode: 'generate',
              loop_iteration: 2,
              visual_details: 'Iris sits up slowly with new realization.',
              dialogue: {
                speaker_id: 'IRIS',
                text: 'No. I just did this.',
              },
              target_duration_seconds: 3.0,
            },
          ],
        },
      ],
    };

    const parsed = DirectorSequenceSchema.parse(loopSequence);
    expect(parsed.scenes[0].shots[0].part).toBe(1);
    expect(parsed.scenes[0].shots[0].asset_mode).toBe('generate');
    expect(parsed.scenes[0].shots[1].part).toBe(2);
    expect(parsed.scenes[0].shots[1].asset_mode).toBe('reuse');
    expect(parsed.scenes[0].shots[1].reuse_source_shot_id).toBe('shot_001');
    expect(parsed.scenes[0].shots[2].part).toBe(2);
    expect(parsed.scenes[0].shots[2].asset_mode).toBe('generate');
  });

  it('DirectorShotlistGenerator should compress target_duration_seconds progressively on repeat wake shots', async () => {
    const generator = new (await import('../src/pipeline/director-shotlist-generator')).DirectorShotlistGenerator();
    const mockFullMeta: any = {
      characters: [{ id: 'IRIS', dna_prompt: 'Woman in room' }],
      locations: [{ id: 'INT. ROOM - NIGHT', location_prompt: 'Room at night' }],
      props: [],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'INT. ROOM - NIGHT',
          set_id: 'HOTEL_ROOM',
          beats: [
            { beat_id: 'wake_1', directives: { loop: '1', part: '1' } },
            { beat_id: 'wake_2', directives: { loop: '2', part: '2' } },
            { beat_id: 'wake_3', directives: { loop: '3', part: '3' } },
          ],
        },
      ],
    };

    const mockBaseSequence: any = {
      movie_id: 'test-trim',
      metadata: { title: 'Trim Test' },
      characters: [{ id: 'IRIS', dna_prompt: 'Woman in room' }],
      locations: [{ id: 'INT. ROOM - NIGHT', location_prompt: 'Room at night' }],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'INT. ROOM - NIGHT',
          shots: [
            { shot_id: 'shot_001', beat: 'wake_1', shot_type: 'WS', visual_details: 'Iris wakes', target_duration_seconds: 3.0 },
            { shot_id: 'shot_002', beat: 'wake_2', shot_type: 'WS', visual_details: 'Iris wakes', target_duration_seconds: 3.0 },
            { shot_id: 'shot_003', beat: 'wake_3', shot_type: 'WS', visual_details: 'Iris wakes', target_duration_seconds: 3.0 },
          ],
        },
      ],
    };

    const result = (generator as any).finalizeDirectorSequence(
      mockBaseSequence,
      {},
      undefined,
      mockFullMeta
    );

    const shots = result.scenes[0].shots;
    expect(shots[0].asset_mode).toBe('generate');
    expect(shots[0].target_duration_seconds).toBe(3.0);
    expect(shots[1].asset_mode).toBe('reuse');
    expect(shots[1].target_duration_seconds).toBe(1.8); // 3.0 * 0.6
    expect(shots[2].asset_mode).toBe('reuse');
    expect(shots[2].target_duration_seconds).toBe(1.2); // Math.max(1.2, 3.0 * 0.35)
  });
});
