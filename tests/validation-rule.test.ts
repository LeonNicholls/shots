import { describe, it, expect } from 'vitest';
import { ContinuityManager } from '../src/utils/continuity-manager';
import { SceneBible } from '../src/schemas/movie-document';

describe('180-Degree Rule Validation', () => {
  const manager = new ContinuityManager();

  it('should fail validation if camera is on the wrong side of the axis (East/West case)', () => {
    const bible: SceneBible = {
      set_id: 'SET_01',
      loc_tag: 'Tag',
      axes: { x: 'east', y: 'north', z: 'up' },
      room_size_m: [12, 10, 4],
      axis_of_action: {
        actor_a: 'SARAH',
        actor_b: 'MARK',
        side_for_coverage: 'east' // Cameras should be at x > 0
      },
      wall_anchors: { north: [], east: [], south: [], west: [] },
      cast: [
        { id: 'SARAH', position_m: [0, -0.7, 0.8], facing: 'north', wardrobe: 'dress' },
        { id: 'MARK', position_m: [0, 0.7, 0.8], facing: 'south', wardrobe: 'suit' }
      ]
    };

    // Camera at x = -0.6 (West) should fail
    const cameraPos = [-0.6, 0.8, 1.2];
    expect(manager.validate180Rule(bible, cameraPos)).toBe(false);

    const sequence = {
      scenes: [{
        scene_id: 'SCENE_01',
        scene_bible: bible,
        shots: [{
          shot_id: 'SHOT_03',
          camera: { focal_length: '50mm' },
          blocking_data: {
            camera: { position: cameraPos, yaw: 0, fov: 45 }
          }
        }]
      }]
    };

    expect(() => manager.validateSequence(sequence)).toThrow(/180-degree rule broken/);
  });
});
