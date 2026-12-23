import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Stylist } from '../src/pipelines/blender3d/stylist';
import fs from 'node:fs/promises';
import path from 'node:path';

vi.mock('../../src/pipeline/providers/gemini-image-provider');
vi.mock('node:fs/promises');

describe('Stylist', () => {
  const apiKey = 'test_key';
  const outputDir = './output';
  const movie_id = 'movie_1';
  let stylist: Stylist;

  beforeEach(() => {
    vi.clearAllMocks();
    stylist = new Stylist(apiKey, outputDir, movie_id);
  });

  const mockShot = {
    shot_id: 'shot_1',
    visual_details: 'Detail',
    cinematic_look: 'Look',
    camera: {
      shot_type: 'Medium',
      focal_length: '35mm',
      aperture: 'f/2.8',
      camera_movement: 'Static',
      angle: 'eye-level'
    },
    target_duration_seconds: 5
  };

  const mockScene = {
    scene_id: 'scene_1',
    shots: [mockShot]
  };

  const mockSequence = {
    movie_id,
    metadata: { title: 'Test', global_style: 'Style' },
    characters: [],
    scenes: [mockScene]
  };

  it('should call generateImage with correct prompt and labeled images', async () => {
    (fs.readFile as any).mockResolvedValue(Buffer.from('dummy_data'));
    (fs.readdir as any).mockResolvedValue([]);
    (fs.access as any).mockRejectedValue(new Error()); // Force cache miss
    
    const generateImageSpy = vi.spyOn((stylist as any).imageProvider, 'generateImage')
      .mockResolvedValue(Buffer.from('styled_image'));

    await stylist.styleShot(mockShot as any, mockScene as any, mockSequence as any);

    expect(generateImageSpy).toHaveBeenCalled();
    const [prompt, options] = generateImageSpy.mock.calls[0];
    expect(prompt).toContain('Test');
    expect(options.labeledImages).toHaveProperty('beauty');
    expect(options.labeledImages).toHaveProperty('depth');
  });

  it('should hit cache if manifest and image exist', async () => {
    (fs.readFile as any).mockImplementation((p: string) => {
      if (p.endsWith('.json')) return Promise.resolve(JSON.stringify({ inputs_hash: 'mock_hash' }));
      return Promise.resolve(Buffer.from('cached_image'));
    });
    (fs.access as any).mockResolvedValue(undefined);
    
    // Mock computeInputsHash to return same hash
    vi.spyOn(stylist as any, 'computeInputsHash').mockReturnValue('mock_hash');

    const generateImageSpy = vi.spyOn((stylist as any).imageProvider, 'generateImage');

    const result = await stylist.styleShot(mockShot as any, mockScene as any, mockSequence as any);

    expect(generateImageSpy).not.toHaveBeenCalled();
    expect(result.toString()).toBe('cached_image');
  });

  it('should optimize prompt when promptOptimizer is provided', async () => {
    (fs.readFile as any).mockResolvedValue(Buffer.from('dummy_data'));
    (fs.readdir as any).mockResolvedValue([]);
    (fs.access as any).mockRejectedValue(new Error());

    const mockOptimizer = {
      optimizeImagePrompt: vi.fn().mockResolvedValue('Optimized Stylist Prompt'),
    };

    const stylistWithOptimizer = new Stylist(apiKey, outputDir, movie_id, undefined, mockOptimizer as any);
    const generateImageSpy = vi.spyOn((stylistWithOptimizer as any).imageProvider, 'generateImage')
      .mockResolvedValue(Buffer.from('styled_image'));

    await stylistWithOptimizer.styleShot(mockShot as any, mockScene as any, mockSequence as any);

    expect(mockOptimizer.optimizeImagePrompt).toHaveBeenCalled();
    expect(generateImageSpy).toHaveBeenCalledWith('Optimized Stylist Prompt', expect.anything());
  });
});
