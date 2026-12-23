import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Orchestrator } from '../src/pipeline/orchestrator';
import { SceneBible } from '../src/schemas/movie-document';
import { PanoramaProcessor } from '../src/utils/panorama-processor';
import fs from 'node:fs/promises';

vi.mock('../src/pipeline/content-parser');
vi.mock('../src/utils/image-validator');
vi.mock('../src/utils/panorama-processor', () => {
  return {
    PanoramaProcessor: function() {
      return {
        extractDirectionalViews: vi.fn().mockResolvedValue(new Map())
      };
    }
  };
});
vi.mock('node:fs/promises');

describe('Orchestrator with Scene Bible', () => {
  let orchestrator: Orchestrator;
  let mockImageProvider: any;
  let mockVisionProvider: any;

  beforeEach(() => {
    vi.clearAllMocks();
    mockImageProvider = {
      generateImage: vi.fn().mockResolvedValue(Buffer.from('fake-image')),
    };
    mockVisionProvider = {
      validateImage: vi.fn().mockResolvedValue({ success: true, reason: 'OK', confidence: 1.0 }),
    };

    // Mock fs
    (fs.mkdir as any).mockResolvedValue(undefined);
    (fs.writeFile as any).mockResolvedValue(undefined);
    (fs.readFile as any).mockResolvedValue(Buffer.from('fake-buffer'));
    (fs.access as any).mockResolvedValue(undefined);

    orchestrator = new Orchestrator(
      {} as any, 
      mockImageProvider, 
      {} as any, 
      {} as any, 
      '/tmp/output',
      mockVisionProvider
    );

    // Manually inject buffers for testing
    (orchestrator as any).characterBuffers.set('MAYA', Buffer.from('maya-dna'));
  });

  const sceneBible: SceneBible = {
    set_id: 'diner_v1',
    loc_tag: '1970s chrome diner, red vinyl booths',
    axes: { x: 'east', y: 'north', z: 'up' },
    room_size_m: [8, 5, 3],
    axis_of_action: { actor_a: 'MAYA', actor_b: 'ELI', side_for_coverage: 'south' },
    wall_anchors: {
      north: ['booths'],
      east: ['window'],
      south: ['door'],
      west: ['counter']
    },
    cast: [
      { id: 'MAYA', position_m: [-1, 0, 0], facing: 'east', wardrobe: 'charcoal coat' },
      { id: 'ELI', position_m: [1, 0, 0], facing: 'west', wardrobe: 'blue suit' }
    ]
  };

  it('should use Ingredients-to-Image prompt pattern when scene_bible is present', async () => {
    const movieSequence = {
      movie_id: 'test-movie',
      metadata: { title: 'Test' },
      characters: [
        { id: 'MAYA', dna_prompt: 'MAYA DNA' },
        { id: 'ELI', dna_prompt: 'ELI DNA' }
      ],
      locations: [{ id: 'DINER', location_prompt: 'DINER BIBLE' }],
      scenes: [{ 
        scene_id: 'scene_1', 
        location_id: 'DINER',
        situational_setup: 'Maya and Eli sit at a booth.',
        blocking_data: { establishing_camera: { position: [0, 0], yaw: 0 } },
        scene_bible: sceneBible,
        shots: [{ 
          shot_id: 'shot_1', 
          visual_details: 'Maya and Eli talking', 
          cinematic_look: 'Cinematic',
          camera: { shot_type: 'Medium-Shot', focal_length: '35mm', aperture: 'f/2.8' },
          blocking_anchor: 'table',
          blocking_data: {
            camera: { position: [0, -3], yaw: 0, fov: 45 }
          },
          target_duration_seconds: 5
        }] 
      }]
    };

    // Manually inject Eli's buffer
    (orchestrator as any).characterBuffers.set('ELI', Buffer.from('eli-dna'));

    await orchestrator.generateShots(movieSequence as any, { imagesOnly: true });

    // Only 1 call is made (the actual shot_1), since wide master shot generation is removed
    expect(mockImageProvider.generateImage).toHaveBeenCalledTimes(1);

    // Expect generateImage to be called with [SET_FIXED], [CAST_FIXED], etc.
    expect(mockImageProvider.generateImage).toHaveBeenNthCalledWith(
      1,
      expect.stringContaining('[SET_FIXED]'),
      expect.anything()
    );
    expect(mockImageProvider.generateImage).toHaveBeenNthCalledWith(
      1,
      expect.stringContaining('[CAST_FIXED]'),
      expect.anything()
    );
    // Explicit tagging with image indices (image 1 = Maya DNA, image 2 = Eli DNA)
    expect(mockImageProvider.generateImage).toHaveBeenNthCalledWith(
      1,
      expect.stringContaining('- MAYA (REFERENCE image 1,'),
      expect.anything()
    );
    expect(mockImageProvider.generateImage).toHaveBeenNthCalledWith(
      1,
      expect.stringContaining('- ELI (REFERENCE image 2,'),
      expect.anything()
    );
    expect(mockImageProvider.generateImage).toHaveBeenNthCalledWith(
      1,
      expect.stringContaining('[SHOT_DELTA] Maya and Eli talking'),
      expect.anything()
    );
    
    // Check labeled images for image 1 (Maya DNA), image 2 (Eli DNA), image 3 (Camera reference)
    const options = mockImageProvider.generateImage.mock.calls[0][1];
    expect(options.labeledImages).toHaveProperty('image 1');
    expect(options.labeledImages).toHaveProperty('image 2');
    expect(options.labeledImages).toHaveProperty('image 3');
    expect(options.labeledImages).not.toHaveProperty('blocking_diagram');
  });
});
