import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Orchestrator } from '../src/pipeline/orchestrator';
import fs from 'node:fs/promises';
import path from 'node:path';

import { VaultManager } from '../src/utils/vault-manager';

vi.mock('execa', () => ({
  execa: vi.fn().mockResolvedValue({ stdout: '', stderr: '' }),
}));

vi.mock('../src/pipeline/orchestrator', async (importOriginal) => {
  const actual: any = await importOriginal();
  return actual;
});

vi.mock('node:fs/promises');
vi.mock('../src/utils/vault-manager', () => ({
  VaultManager: vi.fn().mockImplementation(function() {
    return {
      initialize: vi.fn(),
      saveShotAsset: vi.fn().mockResolvedValue('path/to/base_frame.png')
    };
  })
}));

describe('Storyboard Image Generation', () => {
  let orchestrator: Orchestrator;
  let mockVault: any;

  beforeEach(() => {
    vi.clearAllMocks();
    const mockImageProvider = {
      generateImage: vi.fn().mockResolvedValue(Buffer.from('blocking-diagram'))
    };
    orchestrator = new Orchestrator({} as any, mockImageProvider as any, {} as any, {} as any);
    mockVault = new VaultManager('output', 'movie_1');
    (orchestrator as any).vaultManager = mockVault;
    (fs.readFile as any).mockResolvedValue(Buffer.from('blender-render'));
    (fs.access as any).mockResolvedValue(undefined);
  });

  it('should use Blender render as base_frame in storyboard mode', async () => {
    const shot = { shot_id: 'shot_1', camera: { shot_type: 'CU' }, visual_details: 'details' };
    const scene = { scene_id: 'scene_1', shots: [shot] };
    const sequence = { movie_id: 'movie_1', scenes: [scene] };

    await orchestrator.generateShots(sequence as any, { storyboard: true });

    // Verify it tried to read the blender render
    const expectedRenderPath = path.join('output', 'movie_1', 'blocking_3d', 'scene_1', 'shots', 'shot_1', 'beauty.png');
    expect(fs.readFile).toHaveBeenCalledWith(expect.stringContaining(expectedRenderPath));

    // Verify it saved the asset via vaultManager
    expect(mockVault.saveShotAsset).toHaveBeenCalledWith('scene_1', 'shot_1', 'base_frame.png', expect.anything());
    
    // Verify shot metadata was updated
    expect((shot as any).base_frame_path).toBe('path/to/base_frame.png');
  });
});
