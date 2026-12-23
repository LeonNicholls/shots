import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Orchestrator } from '../src/pipeline/orchestrator';
import fs from 'node:fs/promises';
import { exec } from 'node:child_process';

vi.mock('node:fs/promises');
vi.mock('node:child_process', () => ({
  exec: vi.fn((cmd, opts, callback) => {
    const cb = typeof opts === 'function' ? opts : callback;
    if (cb) cb(null, { stdout: 'success', stderr: '' });
  }),
}));

describe('Storyboard Render Integration', () => {
  let orchestrator: Orchestrator;

  beforeEach(() => {
    vi.clearAllMocks();
    orchestrator = new Orchestrator(
      {} as any, // llm
      undefined,
      undefined,
      undefined,
      './test_output'
    );
    (fs.mkdir as any).mockResolvedValue(undefined);
    (fs.writeFile as any).mockResolvedValue(undefined);
    (fs.readFile as any).mockResolvedValue(Buffer.from('fake-image-data'));
  });

  it('should trigger Blender rendering during preProduction if storyboard mode is active', async () => {
    const sequence = {
      movie_id: 'test-movie',
      scenes: [
        {
          scene_id: 'scene_01',
          shots: [{ 
            shot_id: 'shot_01',
            camera: {
              focal_length: '50mm',
              aperture: 'f/2.8',
              position_cartesian_m: [0, 0, 1],
              target_cartesian_m: [0, 1, 1]
            }
          }],
          scene_bible: {
            dimensions: { width_m: 10, length_m: 10, height_m: 3 },
            wall_anchors: { north: {}, east: {}, south: {}, west: {} }
          }
        }
      ]
    };
    
    // We mock the matcher to force it to use archetype OR we let it fallback to legacy
    // Let's test the legacy fallback since it's easier to mock
    await orchestrator.preProduction(sequence as any, undefined, { storyboard: true } as any);
    
    // In legacy mode, it calls build_scene.py
    expect((exec as any).mock.calls[0][0]).toContain('build_scene.py');
  });
});
