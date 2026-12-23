import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Orchestrator } from '../src/pipeline/orchestrator';
import fs from 'node:fs/promises';

vi.mock('../src/pipeline/orchestrator');
vi.mock('node:fs/promises');
vi.mock('dotenv/config');

describe('CLI --storyboard flag', () => {
  let mockOrchestrator: any;

  beforeEach(() => {
    vi.clearAllMocks();
    mockOrchestrator = {
      parseScript: vi.fn().mockResolvedValue({ movie_id: 'test-id' }),
      dramaticDirection: vi.fn().mockImplementation((seq) => Promise.resolve(seq)),
      editorialCoverage: vi.fn().mockImplementation((seq) => Promise.resolve(seq)),
      preProduction: vi.fn().mockResolvedValue(undefined),
      generateAudio: vi.fn().mockResolvedValue(undefined),
      generateShots: vi.fn().mockResolvedValue(undefined),
      postProduction: vi.fn().mockResolvedValue(undefined),
    };
    (Orchestrator as any).mockImplementation(function() {
      return mockOrchestrator;
    });
    (fs.readFile as any).mockResolvedValue('# Script');
    process.env.GEMINI_API_KEY = 'test-key';
  });

  it('should accept the --storyboard flag and pass it to the orchestrator', async () => {
    const originalArgv = process.argv;
    // We mock the process.argv to simulate the command line call
    process.argv = ['node', 'cli.ts', 'generate', '--input', 'test.md', '--storyboard'];
    
    // Import the CLI to trigger its execution
    const mod = await import('../src/cli.ts?test=' + Date.now());
    await (mod as any).parsePromise;

    // We expect storyboardMode to be passed to generateShots or similar
    // Note: I'll need to update Orchestrator types later, but for now let's see if CLI collects it
    expect(mockOrchestrator.generateShots).toHaveBeenCalledWith(
      expect.anything(), 
      expect.objectContaining({ storyboard: true })
    );
    
    process.argv = originalArgv;
  });
});
