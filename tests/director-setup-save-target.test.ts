import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const blenderCommands: string[] = [];

// Fake Blender: record the command and create whatever file it was told to --save-as.
vi.mock('node:child_process', () => ({
  exec: vi.fn((cmd: string, _opts: unknown, callback: (err: Error | null, out: { stdout: string; stderr: string }) => void) => {
    blenderCommands.push(cmd);
    const saveAs = /--save-as "([^"]+)"/.exec(cmd)?.[1];
    if (saveAs) {
      fs.mkdirSync(path.dirname(saveAs), { recursive: true });
      fs.writeFileSync(saveAs, 'staged');
    }
    callback(null, { stdout: '', stderr: '' });
  }),
}));

import { DirectorOrchestrator } from '../src/pipeline/director-orchestrator';

function makeSequence(movieId: string, setIds: string[]) {
  return {
    movie_id: movieId,
    scenes: setIds.map((setId, i) => ({ scene_id: `scene_${i + 1}`, standing_set_id: setId, shots: [] })),
  } as any;
}

describe('setupBlenderScene save target', () => {
  let tmp: string;
  let setsDir: string;
  let orchestrator: DirectorOrchestrator;

  beforeEach(() => {
    blenderCommands.length = 0;
    tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'director-setup-'));
    setsDir = path.join(tmp, 'sets');
    fs.mkdirSync(setsDir);
    orchestrator = new DirectorOrchestrator({} as any, undefined, undefined, undefined, {
      outputDir: path.join(tmp, 'output'),
      movieId: 'the_salted_crock',
    } as any);
    vi.spyOn(console, 'log').mockImplementation(() => {});
  });

  afterEach(() => {
    vi.restoreAllMocks();
    fs.rmSync(tmp, { recursive: true, force: true });
  });

  it('single-set setup saves to <outDir>/<set_id>_staged.blend and never overwrites the source set', async () => {
    const sourceBlend = path.join(setsDir, 'antique_pawn_shop.blend');
    fs.writeFileSync(sourceBlend, 'original');
    const expectedStaged = path.resolve(tmp, 'output', 'the_salted_crock', 'director', 'antique_pawn_shop_staged.blend');

    const saved = await orchestrator.setupBlenderScene(sourceBlend, makeSequence('the_salted_crock', ['antique_pawn_shop']));

    expect(blenderCommands).toHaveLength(1);
    expect(blenderCommands[0]).toContain(`--save-as "${expectedStaged}"`);
    expect(saved).toBe(expectedStaged);
    expect(fs.readFileSync(sourceBlend, 'utf-8')).toBe('original');
  });

  it('single-set setup still honours an explicit --save-as path', async () => {
    const sourceBlend = path.join(setsDir, 'antique_pawn_shop.blend');
    fs.writeFileSync(sourceBlend, 'original');
    const explicit = path.join(tmp, 'custom', 'my_stage.blend');

    const saved = await orchestrator.setupBlenderScene(sourceBlend, makeSequence('the_salted_crock', ['antique_pawn_shop']), {
      saveAs: explicit,
    });

    expect(blenderCommands[0]).toContain(`--save-as "${path.resolve(explicit)}"`);
    expect(saved).toBe(path.resolve(explicit));
  });

  it('multi-set setup keeps staging each set into the output folder', async () => {
    const a = path.join(setsDir, 'set_a.blend');
    const b = path.join(setsDir, 'set_b.blend');
    fs.writeFileSync(a, 'a');
    fs.writeFileSync(b, 'b');
    const outDir = path.join(tmp, 'output', 'the_salted_crock', 'director');

    await orchestrator.setupBlenderScene(`${a},${b}`, makeSequence('the_salted_crock', ['set_a', 'set_b']));

    expect(blenderCommands[0]).toContain(`--save-as "${path.join(outDir, 'set_a_staged.blend')}"`);
    expect(blenderCommands[1]).toContain(`--save-as "${path.join(outDir, 'set_b_staged.blend')}"`);
  });
});
