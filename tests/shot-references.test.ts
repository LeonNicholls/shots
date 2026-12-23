import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Orchestrator } from '../src/pipeline/orchestrator';
import fs from 'node:fs/promises';
import path from 'node:path';

vi.mock('node:fs/promises');
vi.mock('../src/utils/vault-manager');
vi.mock('../src/pipeline/providers/ollama-vision-provider');

describe('Orchestrator - Shot Type References', () => {
  let orchestrator: Orchestrator;
  let mockLLMProvider: any;
  let mockImageProvider: any;

  beforeEach(() => {
    vi.clearAllMocks();
    mockLLMProvider = {
      generateObject: vi.fn(),
    };
    mockImageProvider = {
      generateImage: vi.fn().mockResolvedValue(Buffer.from('fake-image')),
    };

    // Default mock for readFile to return the content we expect for parsing tests
    (fs.readFile as any).mockImplementation((filePath) => {
      if (filePath === 'references/shot_images.txt') {
        return Promise.resolve("Extreme Wide Shot (EWS) / Establishing Shot: '@references/shots/extreme_wide_shot.jpg'");
      }
      if (filePath === 'references/movie_shots.md') {
        return Promise.resolve("Extreme Wide Shot (EWS) / Establishing Shot:\\*\\* Used to inform viewers of a change in location.");
      }
      if (filePath === 'references/shots/extreme_wide_shot.jpg') {
        return Promise.resolve(Buffer.from('extreme-wide-buffer'));
      }
      return Promise.resolve(Buffer.from('generic-buffer'));
    });

    (fs.mkdir as any).mockResolvedValue(undefined);
    (fs.writeFile as any).mockResolvedValue(undefined);

    const mockVisionProvider = {
      validateImage: vi.fn().mockResolvedValue({ success: true, reason: 'OK', confidence: 1.0 }),
    };

    orchestrator = new Orchestrator(
      mockLLMProvider,
      mockImageProvider,
      undefined,
      undefined,
      '/tmp/output',
      mockVisionProvider as any
    );
  });

  it('should include shot type reference image and description in prompts', async () => {
    const movieSequence = {
      movie_id: 'test-movie',
      metadata: { title: 'Test Movie' },
      characters: [],
      locations: [],
      scenes: [{
        scene_id: 'scene_1',
        location_id: 'LOC_1',
        shots: [{
          shot_id: 'shot_1',
          visual_details: 'A lone rider on a hill',
          camera: {
            shot_type: 'Extreme Wide (EWS)',
            focal_length: '24mm',
            aperture: 'f/8',
            camera_movement: 'Static',
            angle: 'Eye Level'
          },
          cinematic_look: 'Cinematic',
          target_duration_seconds: 5
        }]
      }]
    };

    await orchestrator.generateShots(movieSequence as any, { imagesOnly: true });

    // Check blocking diagram call
    expect(mockImageProvider.generateImage).toHaveBeenCalledWith(
      expect.stringContaining('SHOT TYPE DEFINITION: Used to inform viewers of a change in location.'),
      expect.objectContaining({
        labeledImages: expect.objectContaining({
          shot_type_reference: expect.any(Buffer)
        })
      })
    );

    // Check final image call
    expect(mockImageProvider.generateImage).toHaveBeenCalledWith(
      expect.stringContaining('SHOT TYPE DEFINITION: Used to inform viewers of a change in location.'),
      expect.objectContaining({
        labeledImages: expect.objectContaining({
          shot_type_reference: expect.any(Buffer)
        })
      })
    );

    // Verify the buffer is correct
    const calls = mockImageProvider.generateImage.mock.calls;
    const blockingOptions = calls[0][1];
    expect(blockingOptions.labeledImages.shot_type_reference.toString()).toBe('extreme-wide-buffer');
  });
});
