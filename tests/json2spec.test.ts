import { describe, it, expect } from 'vitest';
import { json2spec } from '../src/pipelines/blender3d/json2spec';
import { MovieSequence } from '../src/schemas/movie-document';

describe('json2spec', () => {
  const validMovieSequence: MovieSequence = {
    movie_id: 'movie_1',
    metadata: {
      title: 'Test Movie',
      global_style: 'Cinematic'
    },
    characters: [
      { id: 'char_1', dna_prompt: 'DNA 1', voice_ref_wav: 'voice1.wav' }
    ],
    locations: [
      { id: 'loc_1', location_prompt: 'Loc 1' }
    ],
    scenes: [
      {
        scene_id: 'scene_1',
        location_id: 'loc_1',
        situational_setup: 'Setup 1',
        scene_bible: {
          set_id: 'set_1',
          loc_tag: 'tag_1',
          axes: { x: 'east', y: 'north', z: 'up' },
          room_size_m: [10, 10, 3],
          axis_of_action: { actor_a: 'char_1', actor_b: 'char_2', side_for_coverage: 'south' },
          wall_anchors: { north: [], east: [], south: [], west: [] },
          cast: [
            { id: 'char_1', position_m: [5, 5, 0], facing: 'north', wardrobe: 'suit', posture: 'standing' }
          ]
        },
        relational_blocking: {
          scene_id: 'scene_1',
          room: {
            size_m: [10, 10, 3],
            wall_anchors: { north: [], east: [], south: [], west: [] },
            loc_tag: 'tag_1'
          },
          furniture: [],
          actors: [
            { id: 'char_1', posture: 'standing', anchor: 'room.center' }
          ],
          hand_props: [
            { id: 'prop_1', asset: 'cake', on: 'room.center' }
          ],
          lighting: [],
          shots: [
            {
              shot_id: 'shot_1',
              shot_type: 'MS',
              subject: 'char_1',
              framing: 'head_and_shoulders',
              angle: 'frontal',
              height: 'eye_level',
              lens_mm: 35
            }
          ]
        },
        shots: [
          {
            shot_id: 'shot_1',
            visual_details: 'Details 1',
            cinematic_look: 'Look 1',
            camera: {
              shot_type: 'Medium',
              focal_length: '35mm',
              aperture: 'f/2.8',
              camera_movement: 'Static',
              angle: 'eye-level'
            },
            blocking_anchor: 'anchor_1',
            target_duration_seconds: 5
          }
        ]
      }
    ]
  };

  it('should transform a MovieSequence scene into a SceneSpec with relational blocking', () => {
    const sceneSpec = json2spec(validMovieSequence, 'scene_1');
    
    expect(sceneSpec.scene_id).toBe('scene_1');
    expect(sceneSpec.relational_blocking).toBeDefined();
    expect(sceneSpec.relational_blocking.actors[0].id).toBe('char_1');
    expect(sceneSpec.relational_blocking.hand_props[0].id).toBe('prop_1');
    expect(sceneSpec.relational_blocking.shots[0].shot_id).toBe('shot_1');
    expect(sceneSpec.relational_blocking.shots[0].lens_mm).toBe(35);
  });
});
