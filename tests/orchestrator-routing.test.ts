import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Orchestrator } from '../src/pipeline/orchestrator';
import fs from 'node:fs/promises';

vi.mock('../src/pipeline/orchestrator', async (importOriginal) => {
  const actual: any = await importOriginal();
  return actual;
});

vi.mock('../src/pipelines/blender3d/json2spec', () => ({
  json2spec: vi.fn().mockReturnValue({})
}));
vi.mock('../src/pipelines/blender3d/TemplateCatalog', () => ({
  TemplateCatalog: vi.fn().mockImplementation(function() {
    return {
      load: vi.fn().mockResolvedValue(undefined)
    };
  })
}));
vi.mock('../src/pipelines/blender3d/ArchetypeMatcher', () => ({
  ArchetypeMatcher: vi.fn().mockImplementation(function() {
    return {
      matchScene: vi.fn().mockResolvedValue({ confidence: 0 })
    };
  })
}));

vi.mock('node:fs/promises');
vi.mock('node:child_process');
vi.mock('../src/pipeline/providers/gemini-llm-provider');
vi.mock('../src/pipeline/providers/gemini-image-provider');
vi.mock('../src/pipeline/providers/comfy-audio-provider');
vi.mock('../src/pipeline/providers/comfy-video-provider');

describe('Orchestrator Routing Logic', () => {
  let orchestrator: Orchestrator;

  beforeEach(() => {
    vi.clearAllMocks();
    const mockImageProvider = {
      generateImage: vi.fn().mockResolvedValue(Buffer.from('test')),
      generateSceneShots: vi.fn().mockResolvedValue([Buffer.from('test')])
    };
    orchestrator = new Orchestrator({} as any, mockImageProvider as any, {} as any, {} as any);
    (fs.readFile as any).mockResolvedValue('{}');
    (fs.access as any).mockResolvedValue(undefined);
  });

  it('should enable 3D/Storyboard Mode log when storyboard is true', async () => {
    const sequence = {
      movie_id: 'test-movie',
      scenes: [{ scene_id: 'scene_1', shots: [] }]
    } as any;
    
    const consoleSpy = vi.spyOn(console, 'log').mockImplementation(() => {});
    
    await orchestrator.preProduction(sequence, {}, { storyboard: true });
    
    expect(consoleSpy).toHaveBeenCalledWith(expect.stringContaining('Running Blender Compiler for Geometry References'));
    
    consoleSpy.mockRestore();
  });
});
