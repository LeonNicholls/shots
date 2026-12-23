import { describe, it, expect } from 'vitest';
import { MovieSequenceSchema } from '../src/schemas/movie-document';

describe('MovieDocumentSchema', () => {
  const validMovieSequence = {
    movie_id: '550e8400-e29b-41d4-a716-446655440000',
    metadata: {
      title: 'The Last Code',
      global_style: 'Cyberpunk, high contrast, neon lighting',
    },
    characters: [
      {
        id: 'char_1',
        dna_prompt: 'A grizzled detective in a worn trench coat',
        voice_ref_wav: 'voices/detective.wav',
      },
    ],
    locations: [
      {
        id: 'loc_1',
        location_prompt: 'A rain-slicked alleyway at midnight',
      },
    ],
    scenes: [
      {
        scene_id: 'scene_1',
        location_id: 'loc_1',
        situational_setup: 'The detective discovers a mysterious glowing data pad.',
        music_cue: 'Atmospheric synth drone',
        shots: [
          {
            shot_id: 'shot_1',
            visual_details: 'Close-up on the data pad glowing in the rain.',
            cinematic_look: 'Film Noir, chiaroscuro',
            camera: {
              shot_type: 'Close-up',
              focal_length_mm: 50,
              aperture: 'f/1.4',
              camera_movement: 'Static',
              angle: 'Low angle',
            },
            blocking_anchor: 'The data pad',
            dialogue: {
              speaker_id: 'char_1',
              text: 'Finally... I found it.',
              emotion: 'Relieved but cautious',
              timing_trigger: 'After picking up the pad',
            },
            target_duration_seconds: 5,
            sound_effects: [
              {
                filename: 'electric_hum.wav',
                offset_seconds: 0.5,
              },
            ],
          },
        ],
      },
    ],
  };

  it('should validate a correct MovieSequence JSON object', () => {
    const result = MovieSequenceSchema.safeParse(validMovieSequence);
    expect(result.success).toBe(true);
  });

  it('should validate a MovieSequence with a scene_bible', () => {
    const sequenceWithBible = JSON.parse(JSON.stringify(validMovieSequence));
    sequenceWithBible.scenes[0].scene_bible = {
      set_id: 'diner_night_int_v1',
      loc_tag: '1970s chrome diner, red vinyl booths, amber pendant lights, rain on windows, neon EATS sign camera-left',
      axes: { x: 'east', y: 'north', z: 'up' },
      room_size_m: [8.0, 5.0, 3.2],
      axis_of_action: {
        actor_a: 'Maya',
        actor_b: 'Eli',
        side_for_coverage: 'south'
      },
      wall_anchors: {
        north: ['red_vinyl_booths'],
        east: ['rain_streaked_window'],
        south: ['glass_entrance_door'],
        west: ['stainless_counter']
      },
      cast: [
        {
          id: 'char_1',
          position_m: [3.2, 2.5, 0.0],
          facing: 'east',
          wardrobe: 'charcoal_coat'
        }
      ]
    };
    const result = MovieSequenceSchema.safeParse(sequenceWithBible);
    expect(result.success).toBe(true);
  });

  it('should validate a MovieSequence containing end_beat, beat, and end_frame_path fields in shots', () => {
    const sequenceWithEndFrame = JSON.parse(JSON.stringify(validMovieSequence));
    sequenceWithEndFrame.scenes[0].shots[0].beat = 'ACTOR_LAWYER:standing:lectern_zone';
    sequenceWithEndFrame.scenes[0].shots[0].end_beat = 'ACTOR_LAWYER:seated_at_table:defense_desk_zone';
    sequenceWithEndFrame.scenes[0].shots[0].end_frame_path = 'output/test_movie/vault/shots/scene_1/shot_1/end_frame.png';

    const result = MovieSequenceSchema.safeParse(sequenceWithEndFrame);
    expect(result.success).toBe(true);
    if (result.success) {
      expect(result.data.scenes[0].shots[0].beat).toBe('ACTOR_LAWYER:standing:lectern_zone');
      expect(result.data.scenes[0].shots[0].end_beat).toBe('ACTOR_LAWYER:seated_at_table:defense_desk_zone');
      expect(result.data.scenes[0].shots[0].end_frame_path).toBe('output/test_movie/vault/shots/scene_1/shot_1/end_frame.png');
    }
  });

  it('should fail if movie_id is missing', () => {
    const invalid = { ...validMovieSequence };
    delete (invalid as any).movie_id;
    const result = MovieSequenceSchema.safeParse(invalid);
    expect(result.success).toBe(false);
  });

  it('should fail if shot_type in camera is missing', () => {
    const invalid = JSON.parse(JSON.stringify(validMovieSequence));
    delete invalid.scenes[0].shots[0].camera.shot_type;
    const result = MovieSequenceSchema.safeParse(invalid);
    expect(result.success).toBe(false);
  });

  it('should fail if target_duration_seconds is negative', () => {
    const invalid = JSON.parse(JSON.stringify(validMovieSequence));
    invalid.scenes[0].shots[0].target_duration_seconds = -1;
    const result = MovieSequenceSchema.safeParse(invalid);
    expect(result.success).toBe(false);
  });
});
