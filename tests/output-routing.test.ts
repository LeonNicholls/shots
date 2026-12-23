import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Orchestrator } from '../src/pipeline/orchestrator';
import fs from 'node:fs/promises';

vi.mock('../src/pipeline/orchestrator');
vi.mock('node:fs/promises');

describe('CLI Output Routing', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    (Orchestrator as any).mockImplementation(function(llm, img, aud, vid, output) {
      this.output = output;
      return {
        parseScript: vi.fn().mockResolvedValue({ movie_id: 'test-id' }),
        preProduction: vi.fn(),
        generateAudio: vi.fn(),
        generateShots: vi.fn(),
        postProduction: vi.fn(),
      };
    });
    (fs.readFile as any).mockResolvedValue('# Script');
    process.env.GEMINI_API_KEY = 'test-key';
  });

  it('should use ./output/storyboards as default when --storyboard is present', async () => {
    const originalArgv = process.argv;
    process.argv = ['node', 'cli.ts', 'generate', '--input', 'test.md', '--storyboard'];
    
    await import('../src/cli.ts?test=' + Date.now());

    expect(Orchestrator).toHaveBeenCalledWith(
      expect.anything(),
      undefined,
      expect.anything(),
      expect.anything(),
      './output/storyboards',
      undefined,
      expect.objectContaining({ optimizePrompts: true })
    );
    
    process.argv = originalArgv;
  });

  it('should respect --output override even when --storyboard is present', async () => {
    const originalArgv = process.argv;
    process.argv = ['node', 'cli.ts', 'generate', '--input', 'test.md', '--storyboard', '--output', './custom-storyboard'];
    
    await import('../src/cli.ts?test=' + Date.now());

    expect(Orchestrator).toHaveBeenCalledWith(
      expect.anything(),
      undefined,
      expect.anything(),
      expect.anything(),
      './custom-storyboard',
      undefined,
      expect.objectContaining({ optimizePrompts: true })
    );
    
    process.argv = originalArgv;
  });
});
