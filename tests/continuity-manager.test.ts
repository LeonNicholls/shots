import { describe, it, expect, vi } from 'vitest';
import { ContinuityManager } from '../src/utils/continuity-manager';
import { SceneBible } from '../src/schemas/movie-document';

describe('ContinuityManager', () => {
  const manager = new ContinuityManager();
  const bible: SceneBible = {
    set_id: 'diner',
    loc_tag: 'Diner',
    axes: { x: 'east', y: 'north', z: 'up' },
    room_size_m: [10, 10, 3],
    axis_of_action: { actor_a: 'MAYA', actor_b: 'ELI', side_for_coverage: 'south' },
    wall_anchors: { north: [], east: [], south: [], west: [] },
    cast: [
      { id: 'MAYA', position_m: [-1, 0, 0], facing: 'east', wardrobe: 'coat' },
      { id: 'ELI', position_m: [1, 0, 0], facing: 'west', wardrobe: 'jacket' }
    ]
  };

  it('should calculate screen positions correctly for a centered camera looking North', () => {
    // Camera at [0, -5], looking 0 degrees (North)
    const positions = manager.calculateScreenPositions(bible, [0, -5], 0);
    
    // MAYA is at [-1, 0], ELI is at [1, 0]
    // Looking North, MAYA is on the left, ELI is on the right
    const maya = positions.find(p => p.id === 'MAYA');
    const eli = positions.find(p => p.id === 'ELI');

    expect(maya?.side).toBe('screen-left');
    expect(eli?.side).toBe('screen-right');
  });

  it('should reverse screen positions when looking South', () => {
    // Camera at [0, 5], looking 180 degrees (South)
    const positions = manager.calculateScreenPositions(bible, [0, 5], 180);
    
    // Looking South, MAYA (at -1,0) is on the right, ELI (at 1,0) is on the left
    const maya = positions.find(p => p.id === 'MAYA');
    const eli = positions.find(p => p.id === 'ELI');

    expect(maya?.side).toBe('screen-right');
    expect(eli?.side).toBe('screen-left');
  });

  it('should validate 180-degree rule correctly', () => {
    // Axis MAYA (-1,0) to ELI (1,0). ax = 2, ay = 0.
    // side_for_coverage = 'south'
    
    // Camera at [0, -5] is South.
    expect(manager.validate180Rule(bible, [0, -5])).toBe(true);
    
    // Camera at [0, 5] is North.
    expect(manager.validate180Rule(bible, [0, 5])).toBe(false);
  });

  it('should log checked shot count when no shots have blocking_data', () => {
    const consoleSpy = vi.spyOn(console, 'log').mockImplementation(() => {});
    const sequence = {
      scenes: [{
        scene_id: 'SCENE_01',
        scene_bible: bible,
        shots: [
          { shot_id: 'SHOT_01', camera: { focal_length: '50mm' } },
          { shot_id: 'SHOT_02', camera: { focal_length: '85mm' } }
        ]
      }]
    };

    manager.validateSequence(sequence);

    const logCalls = consoleSpy.mock.calls.map(c => c[0]);
    const matchingLog = logCalls.find(msg => typeof msg === 'string' && msg.includes('checked 0/2'));
    expect(matchingLog).toBeDefined();

    consoleSpy.mockRestore();
  });
});
