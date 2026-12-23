import { describe, it, expect, vi } from 'vitest';
import { ContentParser } from '../src/pipeline/content-parser';

describe('ContentParser Token Grouping', () => {
  it('should group tokens by scene heading', () => {
    const parser = new ContentParser({} as any);
    
    const tokens = [
      { type: 'title', text: 'Movie' },
      { type: 'scene_heading', text: 'EXT. ALLEY - NIGHT' },
      { type: 'action', text: 'It rains.' },
      { type: 'scene_heading', text: 'INT. OFFICE - DAY' },
      { type: 'dialogue', text: 'Hello.' }
    ];

    // Accessing private method for testing grouping logic
    const scenes = (parser as any).groupTokensByScene(tokens);

    expect(scenes.length).toBe(2);
    expect(scenes[0][0].text).toBe('EXT. ALLEY - NIGHT');
    expect(scenes[0].length).toBe(2); // heading + action
    expect(scenes[1][0].text).toBe('INT. OFFICE - DAY');
    expect(scenes[1].length).toBe(2); // heading + dialogue
  });

  it('should group scenes into batches', () => {
    const parser = new ContentParser({} as any);
    const sceneTokens = [
      [{ type: 'scene_heading', text: 'S1' }],
      [{ type: 'scene_heading', text: 'S2' }],
      [{ type: 'scene_heading', text: 'S3' }],
      [{ type: 'scene_heading', text: 'S4' }]
    ];

    const batches = (parser as any).createBatches(sceneTokens, 2);

    expect(batches.length).toBe(2);
    expect(batches[0].length).toBe(2); // 2 scenes in first batch
    expect(batches[1].length).toBe(2); // 2 scenes in second batch
  });
});
