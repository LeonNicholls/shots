import { describe, it, expect } from 'vitest';
import { DirectorOrchestrator } from '../src/pipeline/director-orchestrator';
import { LLMProvider } from '../src/types/providers';
import fs from 'node:fs/promises';
import path from 'node:path';

describe('DirectorOrchestrator Governance & Telemetry', () => {
  const testOutputDir = '/tmp/test_director_gov';
  const testMovieId = 'gov_movie_test_01';

  const mockLlm: LLMProvider = {
    apiKey: 'mock-key',
    generateObject: async () => ({
      movie_id: testMovieId,
      metadata: { title: 'Gov Test', global_style: 'Cinematic' },
      characters: [],
      locations: [],
      props: [],
      scenes: [],
    }),
  };

  it('should initialize RunContext and write ledger events to ledger.jsonl', async () => {
    await fs.mkdir(testOutputDir, { recursive: true });

    const orchestrator = new DirectorOrchestrator(mockLlm, undefined, undefined, undefined, {
      outputDir: testOutputDir,
      movieId: testMovieId,
    });

    expect(orchestrator.runContext).toBeDefined();
    const ledgerPath = path.join(testOutputDir, testMovieId, 'governance', 'ledger.jsonl');

    // Reconcile a test telemetry event
    orchestrator.runContext?.ledger.reconcile({
      run_id: orchestrator.runContext.runId,
      phase: 'motion',
      provider: 'video-generator',
      model: 'ltx-2.5',
      purpose: 'motion_shot_001',
      duration_ms: 3000,
    });

    const fileContent = await fs.readFile(ledgerPath, 'utf8');
    expect(fileContent).toContain('motion_shot_001');
    expect(fileContent).toContain('ltx-2.5');

    // Cleanup
    await fs.rm(testOutputDir, { recursive: true, force: true });
  });
});
