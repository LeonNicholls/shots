import { describe, it, expect, vi, beforeEach } from 'vitest';
import { ContentParser } from '../src/pipeline/content-parser';
import { LLMProvider } from '../src/types/providers';
import { MovieSequenceSchema } from '../src/schemas/movie-document';

describe('Large Script Integration', () => {
  let mockProvider: LLMProvider;
  let parser: ContentParser;

  beforeEach(() => {
    mockProvider = {
      generateObject: vi.fn(),
    };
    // Use small batch size for testing
    parser = new ContentParser(mockProvider, 2);
  });

  const multiSceneScript = `
Title: The Epic
Author: Gemini

.FOREST - DAY

Scene 1 actions.

.CABIN - NIGHT

Scene 2 actions.

.MOUNTAIN - DAY

Scene 3 actions.

.CAVE - DARK

Scene 4 actions.
  `;

  it('should process a multi-scene script in batches and refine the result', async () => {
    // 4 scenes total, batch size 2 => 2 batch calls + 1 refinement call
    
    const batch1 = { scenes: [{ scene_id: 's1', location_id: 'FOREST', shots: [] }, { scene_id: 's2', location_id: 'CABIN', shots: [] }] };
    const batch2 = { scenes: [{ scene_id: 's3', location_id: 'MOUNTAIN', shots: [] }, { scene_id: 's4', location_id: 'CAVE', shots: [] }] };
    const refined = { 
      movie_id: 'refined-id',
      metadata: { title: 'The Epic', global_style: 'Cinematic' },
      characters: [],
      locations: [],
      scenes: [...batch1.scenes, ...batch2.scenes]
    };

    let batchCount = 0;
    (mockProvider.generateObject as any).mockImplementation((prompt: string, schema: any, sysInst: string) => {
      if (sysInst && sysInst.includes('location matcher')) {
        return Promise.resolve({ standing_set_id: 'none' });
      }
      if (sysInst && sysInst.includes('script supervisor') && sysInst.includes('aggregated MovieSequence JSON')) {
        return Promise.resolve(refined);
      }
      batchCount++;
      return Promise.resolve(batchCount === 1 ? batch1 : batch2);
    });

    const result = await parser.parse(multiSceneScript);

    expect(result.scenes.length).toBe(4);
    const parsingCalls = (mockProvider.generateObject as any).mock.calls.filter(
      (c: any) => !c[2] || !c[2].includes('location matcher')
    );
    expect(parsingCalls.length).toBe(3);
    
    // Check that we called the refiner with all scenes
    expect(mockProvider.generateObject).toHaveBeenLastCalledWith(
      expect.stringContaining('Review and refine'),
      MovieSequenceSchema,
      expect.stringContaining('aggregated MovieSequence JSON'),
      expect.anything()
    );
  });
});
