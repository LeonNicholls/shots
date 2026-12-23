import { describe, it, expect, vi } from 'vitest';
import { Orchestrator } from '../src/pipeline/orchestrator';
import { MovieSequence } from '../src/schemas/movie-document';
import { GeminiLLMProvider } from '../src/pipeline/providers/gemini-llm-provider';
import fs from 'node:fs/promises';
import path from 'node:path';
import 'dotenv/config';

// Mock LLM Provider
class MockLLMProvider extends GeminiLLMProvider {
  constructor() {
    super('fake-key');
  }
  async generateObject<T>(prompt: string, schema: any, systemInstruction?: string): Promise<T> {
    if (systemInstruction?.includes('Match a screenplay scene') || systemInstruction?.includes('cinematic casting director')) {
      return {
        scene_id: 'scene_01',
        archetype_id: 'restaurant_2p_table',
        archetype_version: '1.0.0',
        slots: {
          'ACTOR_A': { character_id: 'SARAH' },
          'ACTOR_B': { character_id: 'MARK' },
          'HERO_PROP': { asset: 'cake', description_override: 'cake' }
        },
        perturbation_seed: 42,
        shots: [
          { shot_id: 'shot_1', camera: 'CAM_master' }
        ],
        confidence: 0.95,
        rationale: 'Matches perfectly'
      } as unknown as T;
    }
    if (systemInstruction?.includes('casting director')) {
      return {
        path: 'common_voice_en_28473826.mp3'
      } as unknown as T;
    }
    return {} as T;
  }
}

describe('Archetype Pipeline Integration', () => {
  it('should trigger archetype workflow during pre-production', async () => {
    const sequence: MovieSequence = {
      movie_id: 'test_movie_archetype',
      metadata: { title: 'Test Movie', global_style: 'Cinematic' },
      characters: [{ id: 'SARAH', dna_prompt: 'A woman' }, { id: 'MARK', dna_prompt: 'A man' }],
      locations: [{ id: 'LOC_01', location_prompt: 'A restaurant' }],
      scenes: [{
        scene_id: 'scene_01',
        location_id: 'LOC_01',
        situational_setup: 'Sarah and Mark at a table',
        shots: [{
          shot_id: 'shot_1',
          visual_details: 'Wide shot of table',
          camera: { shot_type: 'WS' }
        }]
      }],
      props: [{ id: 'cake', prompt: 'A cake' }]
    } as any;

    const provider = new MockLLMProvider();
    const mockImageProvider = {
      generateImage: vi.fn().mockResolvedValue(Buffer.from('fake-image'))
    };
    const orchestrator = new Orchestrator(provider, mockImageProvider as any, undefined, undefined, './output');

    await orchestrator.preProduction(sequence, undefined, { 
      blockingMode: '3d',
      noBlockingDiagrams: true 
    } as any);

    const outDir = './output/test_movie_archetype/blocking_3d/scene_01';
    expect(await fs.access(path.join(outDir, 'binding.json')).then(() => true).catch(() => false)).toBe(true);
    expect(await fs.access(path.join(outDir, 'shots/shot_1/beauty.png')).then(() => true).catch(() => false)).toBe(true);
    expect(await fs.access(path.join(outDir, 'shots/shot_1/depth.png')).then(() => true).catch(() => false)).toBe(true);
  }, 60000);
});
