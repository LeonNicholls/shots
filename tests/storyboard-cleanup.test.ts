import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Orchestrator } from '../src/pipeline/orchestrator';
import fs from 'node:fs/promises';

vi.mock('node:fs/promises');
vi.mock('node:child_process', () => ({
  exec: vi.fn((cmd, cb) => cb(null, { stdout: '' })),
  promisify: (fn) => fn
}));

describe('Artifact Retention', () => {
  let orchestrator: Orchestrator;

  beforeEach(() => {
    vi.clearAllMocks();
    orchestrator = new Orchestrator({} as any, {} as any, {} as any, {} as any);
    (fs.access as any).mockResolvedValue(undefined);
    (fs.writeFile as any).mockResolvedValue(undefined);
    (fs.unlink as any).mockResolvedValue(undefined);
    (fs.readFile as any).mockResolvedValue(Buffer.from('test'));
  });

  it('should not delete intermediate shot clips or images in storyboard mode', async () => {
    const sequence = {
      movie_id: 'movie_1',
      scenes: [
        {
          scene_id: 'scene_1',
          shots: [{ shot_id: 'shot_1' }]
        }
      ]
    };

    await orchestrator.postProduction(sequence as any, { storyboard: true });

    // Ensure unlink was only called on concat_list.txt if at all, 
    // but definitely NOT on shot_1.mp4 or base_frame.png
    const unlinkCalls = (fs.unlink as any).mock.calls;
    for (const call of unlinkCalls) {
      expect(call[0]).not.toContain('final_shot_1.mp4');
      expect(call[0]).not.toContain('base_frame.png');
    }
  });
});
