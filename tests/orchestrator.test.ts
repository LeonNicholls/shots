import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Orchestrator } from '../src/pipeline/orchestrator';
import { NssContentParser } from '../src/pipeline/nss-content-parser';
import { ImageValidator } from '../src/utils/image-validator';
import fs from 'node:fs/promises';

vi.mock('../src/pipeline/nss-content-parser');
vi.mock('../src/utils/image-validator');
vi.mock('node:fs/promises');

describe('Orchestrator', () => {
  let orchestrator: Orchestrator;
  let mockParser: any;
  let mockImageProvider: any;
  let mockAudioProvider: any;
  let mockVideoProvider: any;
  let mockLLMProvider: any;
  let mockImageValidator: any;
  let mockVisionProvider: any;

  beforeEach(() => {
    vi.clearAllMocks();
    mockParser = {
      parse: vi.fn(),
      getExpectedDialogues: vi.fn().mockReturnValue(new Map()),
      refineSequence: vi.fn().mockImplementation((seq) => Promise.resolve(seq)),
    };
    mockImageProvider = {
      generateImage: vi.fn().mockResolvedValue(Buffer.from('fake-image')),
      generateSceneShots: vi.fn().mockImplementation(async (block, shots, opts) => {
        const buffers = shots.map(() => Buffer.from('fake-image'));
        if (opts?.validator) {
          for (const buf of buffers) {
            await opts.validator.validateImage(buf, 'prompt', { labeledImages: opts.labeledImages });
          }
        }
        return buffers;
      })
    };
    mockAudioProvider = {
      convertVoice: vi.fn().mockResolvedValue('voice.mp3'),
      generateAmbientAudio: vi.fn().mockResolvedValue('ambient.flac')
    };
    mockVideoProvider = {
      generateVideo: vi.fn().mockResolvedValue('video.mp4')
    };
    mockLLMProvider = {
      generateObject: vi.fn().mockResolvedValue({ path: 'matched.mp3' })
    };
    mockImageValidator = {
      containsText: vi.fn().mockResolvedValue(false),
    };
    mockVisionProvider = {
      validateImage: vi.fn().mockResolvedValue({ success: true, reason: 'OK', confidence: 1.0 }),
    };
    (NssContentParser as any).mockImplementation(function() {
      return mockParser;
    });
    (ImageValidator as any).mockImplementation(function() {
      return mockImageValidator;
    });
    // Mock fs and exec
    (fs.mkdir as any).mockResolvedValue(undefined);
    (fs.writeFile as any).mockResolvedValue(undefined);
    (fs.readFile as any).mockImplementation((filePath: string) => {
      if (filePath.includes('vault') || filePath.includes('reference') || filePath.includes('dna')) {
        return Promise.reject(new Error('File not found'));
      }
      return Promise.resolve(Buffer.from('fake-buffer'));
    });
    (fs.access as any).mockResolvedValue(undefined);

    vi.mock('node:child_process', () => ({
      exec: vi.fn((cmd, cb) => cb(null, { stdout: '', stderr: '' }))
    }));

    orchestrator = new Orchestrator(
      mockLLMProvider, 
      mockImageProvider, 
      mockAudioProvider, 
      mockVideoProvider, 
      '/tmp/output',
      mockVisionProvider
    );
  });

  it('should have all 5 key execution phase methods', () => {
    expect(typeof orchestrator.parseScript).toBe('function');
    expect(typeof orchestrator.preProduction).toBe('function');
    expect(typeof orchestrator.generateAudio).toBe('function');
    expect(typeof orchestrator.generateShots).toBe('function');
    expect(typeof orchestrator.postProduction).toBe('function');
  });

  it('should call ContentParser during parseScript phase and return the result', async () => {
    const mockMovieSequence = { movie_id: 'test-movie', scenes: [], characters: [], locations: [] };
    mockParser.parse.mockResolvedValue(mockMovieSequence);

    const result = await orchestrator.parseScript('# Script', undefined);

    expect(result).toEqual(mockMovieSequence);
    expect(mockParser.parse).toHaveBeenCalledWith('# Script', undefined);
  });

  it('should generate assets during preProduction phase', async () => {
    const movieSequence = {
      movie_id: 'test-movie',
      characters: [{ id: 'HERO', dna_prompt: 'DNA' }],
      locations: [{ id: 'CAVE', location_prompt: 'BIBLE' }],
      scenes: [{ scene_id: 'scene_1', situational_setup: 'SETUP' }]
    };

    await orchestrator.preProduction(movieSequence as any);
    
    // 1 char = 1 image (blocking maps are disabled and location images are deferred)
    expect(mockImageProvider.generateImage).toHaveBeenCalledTimes(1);
    
    // Verify each expected prompt type was called
    expect(mockImageProvider.generateImage).toHaveBeenCalledWith(expect.stringContaining('DNA'), expect.anything());
  });
it('should skip characters during preProduction phase when locationsOnly is true, but generate props and locations', async () => {
  const movieSequence = {
    movie_id: 'test-movie',
    metadata: { title: 'Test' },
    characters: [{ id: 'HERO', dna_prompt: 'DNA' }],
    locations: [{ id: 'CAVE', location_prompt: 'BIBLE' }],
    props: [{ id: 'SWORD', prompt: 'PROMPT' }],
    scenes: [{ scene_id: 'scene_1', situational_setup: 'SETUP', location_id: 'CAVE' }]
  };

  await orchestrator.preProduction(movieSequence as any, undefined, { locationsOnly: true });

  // Should generate: 
  // 1. Prop reference 'SWORD' (blocking maps are disabled and location images are deferred)
  // Total = 1.
  expect(mockImageProvider.generateImage).toHaveBeenCalledTimes(1);

  expect(mockImageProvider.generateImage).not.toHaveBeenCalledWith(expect.stringContaining('DNA'), expect.anything());
  expect(mockImageProvider.generateImage).toHaveBeenCalledWith(expect.stringContaining('SWORD'), expect.anything());
});

  it('should skip video generation when imagesOnly is true', async () => {
    const movieSequence = {
      movie_id: 'test-movie',
      metadata: { title: 'Test' },
      characters: [],
      locations: [{ id: 'CAVE', location_prompt: 'BIBLE' }],
      scenes: [{ 
        scene_id: 'scene_1', 
        location_id: 'CAVE',
        shots: [{ shot_id: 'shot_1', visual_details: 'ACTION', camera: {} }] 
      }]
    };

    // Need to pre-populate location buffers if we want it to use them, 
    // but here we just want to see if generateVideo is called.
    await orchestrator.generateShots(movieSequence as any, { imagesOnly: true, contextual: true });

    expect(mockImageProvider.generateSceneShots).toHaveBeenCalled();
    expect(mockVisionProvider.validateImage).toHaveBeenCalled();
    expect(mockVideoProvider.generateVideo).not.toHaveBeenCalled();
    expect(mockAudioProvider.convertVoice).not.toHaveBeenCalled();
  });

  it('should represent other phases as methods that return a Promise', () => {
    const sequence = { 
      movie_id: 'test',
      characters: [],
      locations: [],
      scenes: []
    };
    expect(orchestrator.preProduction(sequence as any)).toBeInstanceOf(Promise);
    expect(orchestrator.generateAudio()).toBeInstanceOf(Promise);
    expect(orchestrator.generateShots(sequence as any)).toBeInstanceOf(Promise);
    expect(orchestrator.postProduction(sequence as any)).toBeInstanceOf(Promise);
  });

  it('should coerce OTS shots to MCU for micro-dramas in preProduction', async () => {
    // Configure mock LLM to return a valid high-confidence binding with an OTS camera
    mockLLMProvider.generateObject.mockResolvedValue({
      archetype_id: 'restaurant_2p_table',
      standing_set_id: 'restaurant_main',
      confidence: 1.0,
      slots: {
        ACTOR_A: { character_id: 'HERO' },
        ACTOR_B: { character_id: 'VILLAIN' }
      },
      shots: [
        { shot_id: 'shot_1', camera: 'CAM_ots_a_over_b' }
      ]
    });

    const movieSequence = {
      movie_id: 'test-movie-micro',
      metadata: { title: 'Test Micro' },
      characters: [{ id: 'HERO', dna_prompt: 'DNA' }, { id: 'VILLAIN', dna_prompt: 'DNA' }],
      locations: [{ id: 'RESTAURANT', location_prompt: 'BIBLE' }],
      scenes: [{ 
        scene_id: 'scene_1', 
        situational_setup: 'SETUP in restaurant',
        location_id: 'RESTAURANT',
        shots: [{
          shot_id: 'shot_1',
          visual_details: 'HERO looks at VILLAIN',
          camera: {
            shot_type: 'OTS',
            focal_length_mm: 50,
            aperture: 'f/1.4',
            camera_movement: 'Static',
            angle: 'Eye Level'
          }
        }]
      }]
    };

    // Spy on fs.writeFile to capture the written binding.json
    const writtenFiles: Record<string, string> = {};
    (fs.writeFile as any).mockImplementation((filePath: string, content: string) => {
      writtenFiles[filePath] = content;
      return Promise.resolve();
    });

    await orchestrator.preProduction(movieSequence as any, undefined, { videoType: 'micro-drama' as any });

    // 1. Verify sequence coercion: shot_type should be MCU
    expect(movieSequence.scenes[0].shots[0].camera.shot_type).toBe('MCU');

    // 2. Verify binding coercion: CAM_ots_a_over_b should be coerced to CAM_mcu_a_clean
    const bindingFilePath = Object.keys(writtenFiles).find(k => k.includes('binding.json'));
    expect(bindingFilePath).toBeDefined();
    const binding = JSON.parse(writtenFiles[bindingFilePath!]);
    expect(binding.shots[0].camera).toBe('CAM_mcu_a_clean');
  });
});
