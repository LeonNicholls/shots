import { describe, it, expect, vi } from 'vitest';
import { Orchestrator } from '../src/pipeline/orchestrator';

describe('Orchestrator Options', () => {
  it('should accept storyboard option in generateShots', async () => {
    const orchestrator = new Orchestrator({} as any, {} as any, {} as any, {} as any);
    
    // This should not throw and should be typed correctly (once implemented)
    // We use @ts-ignore for now to confirm it fails to compile or run as expected if not defined
    // Actually, I'll just check if it can be called.
    
    await orchestrator.generateShots({ movie_id: 'test', scenes: [] } as any, { storyboard: true });
  });

  it('should accept storyboard option in postProduction', async () => {
    const orchestrator = new Orchestrator({} as any, {} as any, {} as any, {} as any);
    
    await orchestrator.postProduction({ movie_id: 'test', scenes: [] } as any, { storyboard: true });
  });
});
