import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Orchestrator } from '../src/pipeline/orchestrator';
import fs from 'node:fs/promises';
import { exec } from 'node:child_process';

// Mock execa (used by ShotAssembler for shot assembly)
vi.mock('execa', () => ({
  execa: vi.fn().mockResolvedValue({ stdout: '', stderr: '' }),
}));

// Mock child_process (used by Orchestrator for ffprobe and final concat)
vi.mock('node:child_process', () => ({
  exec: vi.fn((cmd, opts, cb) => {
    const callback = typeof opts === 'function' ? opts : cb;
    if (callback) callback(null, { stdout: 'ok', stderr: '' });
  })
}));

// Mock fs methods at top level
    vi.mock('node:fs/promises', () => ({
      default: {
        mkdir: vi.fn().mockResolvedValue(undefined),
        writeFile: vi.fn().mockResolvedValue(undefined),
        readFile: vi.fn().mockResolvedValue(''),
        access: vi.fn().mockResolvedValue(undefined),
        unlink: vi.fn().mockResolvedValue(undefined),
        copyFile: vi.fn().mockResolvedValue(undefined),
        rename: vi.fn().mockResolvedValue(undefined),
      }
    }));

describe('Full Pipeline Integration', () => {
  let orchestrator: Orchestrator;
  const outputDir = './output/integration_test';

  beforeEach(() => {
    vi.clearAllMocks();
    
    orchestrator = new Orchestrator(
      { generateObject: vi.fn() } as any,
      { generateImage: vi.fn().mockResolvedValue(Buffer.from('fake-image')) } as any,
      { 
        convertVoice: vi.fn().mockResolvedValue('output/test/voice.mp3'),
        generateAmbientAudio: vi.fn().mockResolvedValue('output/test/ambient.flac')
      } as any,
      { generateVideo: vi.fn().mockResolvedValue('output/test/raw_video.mp4') } as any,
      outputDir,
      { validateImage: vi.fn().mockResolvedValue({ success: true, reason: 'OK', confidence: 1.0 }) } as any
    );
  });

  it('should run full production from parsed sequence to final movie', async () => {
    const movieSequence = {
      movie_id: 'test-movie-123',
      metadata: { title: 'Test Movie', global_style: 'Cinematic' },
      characters: [
        { id: 'HERO', dna_prompt: 'Hero DNA', voice_ref_wav: 'voices/HERO.mp3' }
      ],
      locations: [
        { id: 'LOBBY', location_prompt: 'Lobby Bible' }
      ],
      scenes: [
        {
          scene_id: 'scene_1',
          location_id: 'LOBBY',
          situational_setup: 'Hero enters',
          shots: [
            {
              shot_id: 'shot_1',
              visual_details: 'Hero walks in',
              cinematic_look: 'Moody',
              camera: { shot_type: 'Wide', focal_length: '35mm', aperture: 'f/4', camera_movement: 'Pan', angle: 'Eye Level' },
              blocking_anchor: 'The door',
              target_duration_seconds: 2,
              dialogue: { speaker_id: 'HERO', text: 'Hello', emotion: 'Neutral' }
            }
          ]
        }
      ]
    };

    // 1. Pre-Production
    await orchestrator.preProduction(movieSequence as any);

    // 2. Generate Shots
    await orchestrator.generateShots(movieSequence as any);
    
    // 3. Post-Production
    await orchestrator.postProduction(movieSequence as any);
    
    // Verify shot assembly used execa
    const { execa } = await import('execa');
    expect(execa).toHaveBeenCalled();

    // Verify final concat used exec (orchestrator still uses child_process for concat)
    expect(exec).toHaveBeenCalled();
    const execCalls = (exec as any).mock.calls;
    const concatCall = execCalls.find((c: any[]) => typeof c[0] === 'string' && c[0].includes('ffmpeg -f concat'));
    expect(concatCall).toBeDefined();
  });
});
