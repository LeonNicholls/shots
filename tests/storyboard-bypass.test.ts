import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Orchestrator } from '../src/pipeline/orchestrator';
import fs from 'node:fs/promises';
import { Stylist } from '../src/pipelines/blender3d/stylist';
import { Motion } from '../src/pipelines/blender3d/motion';
import { ShotAssembler } from '../src/utils/shot-assembler';

vi.mock('node:fs/promises');
vi.mock('../src/pipelines/blender3d/stylist');
vi.mock('../src/pipelines/blender3d/motion');
vi.mock('../src/utils/shot-assembler');

describe('Storyboard Model Bypass', () => {
  let orchestrator: Orchestrator;
  let mockStylist: any;
  let mockMotion: any;

  beforeEach(() => {
    vi.clearAllMocks();
    orchestrator = new Orchestrator(
      {} as any, // llm
      undefined,
      undefined,
      undefined,
      './test_output'
    );
    mockStylist = { styleShot: vi.fn().mockResolvedValue(Buffer.from('styled')) };
    mockMotion = { generateMotion: vi.fn().mockResolvedValue('video.mp4') };
    
    // Hack to inject stylist and motion since they are private
    (orchestrator as any).stylist = mockStylist;
    (orchestrator as any).motion = mockMotion;

    (fs.mkdir as any).mockResolvedValue(undefined);
    (fs.writeFile as any).mockResolvedValue(undefined);
    (fs.readFile as any).mockResolvedValue(Buffer.from('fake-image-data'));
  });

  it('should bypass stylist and motion models when storyboard mode is active', async () => {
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
    
    await orchestrator.generateShots(sequence as any, { storyboard: true, blockingMode: '3d', phases: 'style,motion' } as any);
    
    expect(mockStylist.styleShot).not.toHaveBeenCalled();
    expect(mockMotion.generateMotion).not.toHaveBeenCalled();
  });
});
