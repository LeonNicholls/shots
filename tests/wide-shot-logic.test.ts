import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Orchestrator } from '../src/pipeline/orchestrator';
import fs from 'node:fs/promises';

vi.mock('node:child_process', () => ({
  exec: vi.fn((cmd, cb) => cb(null, { stdout: 'mock', stderr: '' }))
}));

// Mock fs methods
vi.mock('node:fs/promises', () => ({
  default: {
    mkdir: vi.fn().mockResolvedValue(undefined),
    writeFile: vi.fn().mockResolvedValue(undefined),
    readFile: vi.fn().mockResolvedValue(''),
    access: vi.fn().mockResolvedValue(undefined),
    unlink: vi.fn().mockResolvedValue(undefined),
  }
}));

// Mock ImageValidator
vi.mock('../src/utils/image-validator', () => {
  return {
    ImageValidator: vi.fn().mockImplementation(function() {
      return { containsText: vi.fn().mockResolvedValue(false) };
    })
  };
});

describe('Wide Shot Reference Logic', () => {
  let orchestrator: Orchestrator;
  const outputDir = './output/wide_shot_test';
  let imageProvider: any;

  beforeEach(() => {
    vi.clearAllMocks();
    imageProvider = { 
      generateImage: vi.fn().mockResolvedValue(Buffer.from('fake-image')),
      generateSceneShots: vi.fn().mockResolvedValue([Buffer.from('fake-shot')])
    };
    
    orchestrator = new Orchestrator(
      { generateObject: vi.fn().mockResolvedValue({ path: "dummy_voice.wav" }) } as any,
      imageProvider as any,
      { 
        convertVoice: vi.fn().mockResolvedValue('output/test/voice.mp3'),
        generateAmbientAudio: vi.fn().mockResolvedValue('output/test/ambient.flac')
      } as any,
      { generateVideo: vi.fn().mockResolvedValue('output/test/raw_video.mp4') } as any,
      outputDir,
      { validateImage: vi.fn().mockResolvedValue({ success: true, reason: 'OK', confidence: 1.0 }) } as any
    );
  });

  it('preProduction should NOT generate a location master plate anymore', async () => {
    const movieSequence = {
      movie_id: 'test-movie-ws',
      metadata: { title: 'Test Movie', global_style: 'Cinematic' },
      characters: [],
      locations: [
        { id: 'LOBBY', location_prompt: 'Lobby Bible' }
      ],
      scenes: [],
      props: []
    };

    await orchestrator.preProduction(movieSequence as any);

    // Currently it DOES generate one. This test will FAIL once we remove it if we expect 0 calls for locations.
    // Wait, it might generate images for props or characters.
    // In this empty sequence, it should only generate images if it processes locations.
    
    // Check if generateImage was called with "wide master shot" in the prompt
    const masterPlateCalls = imageProvider.generateImage.mock.calls.filter((call: any[]) => 
      call[0].includes('wide master shot')
    );
    
    expect(masterPlateCalls.length).toBe(0);
  });
});

