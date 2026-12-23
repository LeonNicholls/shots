import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Orchestrator } from '../src/pipeline/orchestrator';
import fs from 'node:fs/promises';

vi.mock('../src/pipeline/orchestrator', async (importOriginal) => {
  const actual: any = await importOriginal();
  return actual;
});

vi.mock('node:fs/promises');
vi.mock('../src/pipeline/providers/gemini-image-provider');
vi.mock('../src/pipeline/providers/comfy-video-provider');
vi.mock('execa', () => ({
  execa: vi.fn().mockResolvedValue({ stdout: '', stderr: '' }),
}));

describe('Pipeline Segregation', () => {
  let orchestrator: Orchestrator;
  let mockImageProvider: any;
  let mockVideoProvider: any;

  beforeEach(() => {
    vi.clearAllMocks();
    mockImageProvider = {
      generateImage: vi.fn().mockResolvedValue(Buffer.from('img')),
      generateSceneShots: vi.fn().mockResolvedValue([Buffer.from('img')])
    };
    mockVideoProvider = {
      generateVideo: vi.fn().mockResolvedValue('path/to/video.mp4'),
      close: vi.fn()
    };
    orchestrator = new Orchestrator({} as any, mockImageProvider, {} as any, mockVideoProvider);
    (orchestrator as any).vaultManager = {
      saveShotAsset: vi.fn().mockResolvedValue('path/to/asset')
    };
    (fs.readFile as any).mockResolvedValue(Buffer.from('test'));
    (fs.writeFile as any).mockResolvedValue(undefined);
    (fs.access as any).mockResolvedValue(undefined);
  });

  it('should bypass high-quality providers in storyboard mode', async () => {
    const shot = { shot_id: 'shot_1', camera: { shot_type: 'CU' }, visual_details: 'details' };
    const scene = { scene_id: 'scene_1', shots: [shot], scene_bible: { loc_tag: 'test', wall_anchors: {}, cast: [] } };
    const sequence = { movie_id: 'movie_1', scenes: [scene], characters: [], locations: [] };

    await orchestrator.generateShots(sequence as any, { storyboard: true, noBlockingDiagrams: true });

    // Should NOT call imageProvider.generateImage (standard path)
    expect(mockImageProvider.generateImage).not.toHaveBeenCalled();
    
    // Should NOT call videoProvider.generateVideo
    expect(mockVideoProvider.generateVideo).not.toHaveBeenCalled();
  });

  it('should use high-quality providers when NOT in storyboard mode', async () => {
    const shot = { shot_id: 'shot_1', camera: { shot_type: 'CU' }, visual_details: 'details' };
    const scene = { scene_id: 'scene_1', shots: [shot], scene_bible: { loc_tag: 'test', wall_anchors: {}, cast: [] } };
    const sequence = { movie_id: 'movie_1', scenes: [scene], characters: [], locations: [] };

    // Mock imageValidator to avoid timeout in independent mode
    (orchestrator as any).imageValidator = {
      containsText: vi.fn().mockResolvedValue(false)
    };

    await orchestrator.generateShots(sequence as any, { storyboard: false, noBlockingDiagrams: true });

    // Should call imageProvider.generateImage (or similar)
    expect(mockImageProvider.generateImage).toHaveBeenCalled();
    
    // Should call videoProvider.generateVideo
    expect(mockVideoProvider.generateVideo).toHaveBeenCalled();
  }, 10000);
});
