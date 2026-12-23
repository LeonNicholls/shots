import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Orchestrator } from '../src/pipeline/orchestrator';
import fs from 'node:fs/promises';
import * as cp from 'node:child_process';

vi.mock('../src/pipeline/orchestrator', async (importOriginal) => {
  const actual: any = await importOriginal();
  return actual;
});

vi.mock('node:fs/promises');
vi.mock('node:child_process', () => ({
  exec: vi.fn((cmd, opts, cb) => {
    const callback = typeof opts === 'function' ? opts : cb;
    if (callback) callback(null, { stdout: '' });
  }),
  promisify: (fn) => {
    return (...args) => new Promise((resolve, reject) => {
      fn(...args, (err, result) => {
        if (err) reject(err);
        else resolve(result);
      });
    });
  }
}));

describe('Storyboard Concatenation', () => {
  let orchestrator: Orchestrator;

  beforeEach(() => {
    vi.clearAllMocks();
    orchestrator = new Orchestrator({} as any, {} as any, {} as any, {} as any);
    (fs.access as any).mockResolvedValue(undefined);
    (fs.writeFile as any).mockResolvedValue(undefined);
    (fs.unlink as any).mockResolvedValue(undefined);
  });

  it('should use storyboard.mp4 as output filename in storyboard mode', async () => {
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

    expect((cp.exec as any).mock.calls[0][0]).toContain('storyboard.mp4');
  });
});
