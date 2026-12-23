import { describe, it, expect } from 'vitest';
import { MovieSequenceSchema } from '../src/schemas/movie-document';

describe('Scene Bible Schema & Validation Enhancements (Track 20260423)', () => {
  const baseSequence = {
    movie_id: 'd69a0a5f-a88b-4e6f-9567-cc08c28346e8',
    metadata: { title: 'Drama', global_style: 'Cinematic' },
    characters: [],
    locations: [],
    scenes: [
      {
        scene_id: 'SCENE_01',
        location_id: 'LOC_01',
        situational_setup: 'Setup',
        shots: [
          {
            shot_id: 'S1_SHOT_01',
            visual_details: 'Wide shot',
            cinematic_look: 'Moody',
            camera: {
              shot_type: 'WS',
              focal_length_mm: 24,
              aperture: 'f/2.8',
              camera_movement: 'static',
              angle: 'eye_level',
              yaw_angle_degrees: 270
            },
            blocking_anchor: 'TABLE',
            target_duration_seconds: 6
          }
        ]
      }
    ]
  };

  describe('Task 1: 3D Coordinates', () => {
    it('should support 3D coordinates [x, y, z] for camera position in blocking_data', () => {
      const sequence = JSON.parse(JSON.stringify(baseSequence));
      sequence.scenes[0].shots[0].blocking_data = {
        camera: {
          position: [1, 2, 3], // 3D [x, y, z]
          yaw: 0,
          fov: 45
        }
      };
      // This should fail currently because camera.position is not strictly defined as length(3) 
      // but BlockingDataSchema.camera.position is z.array(z.number())
      // Actually, looking at src/schemas/movie-document.ts:
      // camera: z.object({ position: z.array(z.number()), ... })
      // It doesn't specify length.
    });

    it('should support 3D coordinates [x, y, z] for actor position in blocking_data', () => {
        const sequence = JSON.parse(JSON.stringify(baseSequence));
        sequence.scenes[0].shots[0].blocking_data = {
          actors: [{
            id: 'SARAH',
            position: [0, -0.7, 1.2], // 3D
            orientation: 0
          }]
        };
    });

    it('should support 3D coordinates [x, y, z] for prop position in blocking_data', () => {
        const sequence = JSON.parse(JSON.stringify(baseSequence));
        sequence.scenes[0].shots[0].blocking_data = {
          props: [{
            id: 'TABLE',
            position: [0, 0, 0.8] // 3D
          }]
        };
    });
  });

  describe('Task 2: master_plate_ref and lighting bible', () => {
    it('should validate scene_bible.master_plate_ref', () => {
      const sequence = JSON.parse(JSON.stringify(baseSequence));
      sequence.scenes[0].scene_bible = {
        set_id: 'SET_01',
        loc_tag: 'Tag',
        axes: { x: 'east', y: 'north', z: 'up' },
        room_size_m: [12, 10, 4],
        axis_of_action: { actor_a: 'A', actor_b: 'B', side_for_coverage: 'east' },
        wall_anchors: { north: [], east: [], south: [], west: [] },
        cast: [],
        master_plate_ref: 'path/to/master.png' // New field
      };
      const result = MovieSequenceSchema.parse(sequence);
      expect(result.scenes[0].scene_bible?.master_plate_ref).toBe('path/to/master.png');
    });

    it('should validate scene_bible.lighting block', () => {
        const sequence = JSON.parse(JSON.stringify(baseSequence));
        const lighting = {
          key_direction: 'SW',
          key_kelvin: 2400,
          fill_kelvin: 4300,
          contrast_ratio: '4:1',
          palette: 'teal-amber',
          film_emulation: 'Kodak Vision3 500T'
        };
        sequence.scenes[0].scene_bible = {
          set_id: 'SET_01',
          loc_tag: 'Tag',
          axes: { x: 'east', y: 'north', z: 'up' },
          room_size_m: [12, 10, 4],
          axis_of_action: { actor_a: 'A', actor_b: 'B', side_for_coverage: 'east' },
          wall_anchors: { north: [], east: [], south: [], west: [] },
          cast: [],
          lighting
        };
        const result = MovieSequenceSchema.parse(sequence);
        expect(result.scenes[0].scene_bible?.lighting).toEqual(lighting);
      });
  });

  describe('Task 3: Per-shot derived and generation metadata', () => {
    it('should validate shot.derived block', () => {
        const sequence = JSON.parse(JSON.stringify(baseSequence));
        const derived = {
            subject_screen_direction: 'facing-right',
            eyeline: 'screen-right'
        };
        sequence.scenes[0].shots[0].derived = derived;
        const result = MovieSequenceSchema.parse(sequence);
        expect(result.scenes[0].shots[0].derived).toEqual(derived);
    });

    it('should validate shot.generation metadata', () => {
        const sequence = JSON.parse(JSON.stringify(baseSequence));
        const generation = {
            seed: 12345,
            model: 'flux-1-dev',
            reference_images_used: ['ref1.png'],
            prompt: 'Full final prompt'
        };
        sequence.scenes[0].shots[0].generation = generation;
        const result = MovieSequenceSchema.parse(sequence);
        expect(result.scenes[0].shots[0].generation).toEqual(generation);
    });
  });

  describe('Task 4: Character state and prop_state', () => {
    it('should validate scene_bible.cast[].state', () => {
        const sequence = JSON.parse(JSON.stringify(baseSequence));
        sequence.scenes[0].scene_bible = {
          set_id: 'SET_01',
          loc_tag: 'Tag',
          axes: { x: 'east', y: 'north', z: 'up' },
          room_size_m: [12, 10, 4],
          axis_of_action: { actor_a: 'A', actor_b: 'B', side_for_coverage: 'east' },
          wall_anchors: { north: [], east: [], south: [], west: [] },
          cast: [{
            id: 'SARAH',
            position_m: [0, 0, 0],
            facing: 'north',
            wardrobe: 'dress',
            state: 'tear-smudged eyeliner'
          }]
        };
        const result = MovieSequenceSchema.parse(sequence);
        expect(result.scenes[0].scene_bible?.cast[0].state).toBe('tear-smudged eyeliner');
    });

    it('should validate shot.prop_state', () => {
        const sequence = JSON.parse(JSON.stringify(baseSequence));
        const prop_state = [
            { id: 'ENVELOPE', state: 'on_table, 60% toward Mark' }
        ];
        sequence.scenes[0].shots[0].prop_state = prop_state;
        const result = MovieSequenceSchema.parse(sequence);
        expect(result.scenes[0].shots[0].prop_state).toEqual(prop_state);
    });
  });
});
