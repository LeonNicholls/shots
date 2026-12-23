import { describe, it, expect, vi, beforeEach } from 'vitest';
import { ContentParser } from '../src/pipeline/content-parser';
import { LLMProvider } from '../src/types/providers';

describe('ContentParser with Scene Bible', () => {
  let mockProvider: LLMProvider;
  let parser: ContentParser;

  beforeEach(() => {
    mockProvider = {
      generateObject: vi.fn(),
    };
    parser = new ContentParser(mockProvider);
  });

  const sampleMarkdown = `
EXT. DINER - NIGHT

The diner is empty. MAYA and ELI sit at a booth.
  `;

  it('should include scene_bible in the parsed output when provided by LLM', async () => {
    const sceneBible = {
      set_id: 'diner_night_int_v1',
      loc_tag: '1970s chrome diner, red vinyl booths',
      axes: { x: 'east', y: 'north', z: 'up' },
      room_size_m: [8.0, 5.0, 3.2],
      axis_of_action: {
        actor_a: 'Maya',
        actor_b: 'Eli',
        side_for_coverage: 'south'
      },
      wall_anchors: {
        back: ['booths'],
        left: ['window'],
        right: ['counter'],
        north: ['booths'],
        east: ['window'],
        south: ['door'],
        west: ['counter']
      },
      cast: [
        {
          id: 'MAYA',
          position_m: [3.2, 2.5, 0.0],
          facing: 'east',
          posture: 'standing',
          wardrobe: 'coat'
        }
      ]
    };

    const batchOutput = {
      scenes: [
        {
          scene_id: 'scene_1',
          location_id: 'DINER',
          situational_setup: 'Maya and Eli sit at a booth.',
          scene_bible: sceneBible,
          shots: [],
        },
      ],
    };

    const finalOutput = {
      movie_id: 'test-id',
      metadata: { title: 'Diner', global_style: 'Cinematic' },
      characters: [],
      locations: [],
      scenes: batchOutput.scenes,
    };

    (mockProvider.generateObject as any)
      .mockResolvedValueOnce(batchOutput)
      .mockResolvedValueOnce(finalOutput);

    const result = await parser.parse(sampleMarkdown, {});

    expect(result.scenes[0].scene_bible).toEqual(sceneBible);
  });
});
