import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Orchestrator } from '../src/pipeline/orchestrator';
import fs from 'node:fs/promises';
import { exec } from 'node:child_process';

import * as cp from 'node:child_process';

vi.mock('../src/pipeline/orchestrator', async (importOriginal) => {
  const actual: any = await importOriginal();
  return actual;
});

vi.mock('node:fs/promises');
vi.mock('node:child_process', () => ({
  exec: vi.fn(),
  promisify: vi.fn()
}));
vi.mock('execa', () => ({
  execa: vi.fn().mockResolvedValue({ stdout: '', stderr: '' }),
}));

import { promisify } from 'node:util';

describe('Storyboard Audio Generation', () => {
  let orchestrator: Orchestrator;
  let mockAudioProvider: any;

  beforeEach(() => {
    vi.clearAllMocks();
    (cp.exec as any).mockImplementation((cmd, opts, cb) => {
      const callback = typeof opts === 'function' ? opts : cb;
      if (cmd.includes('ffprobe')) {
        callback(null, { stdout: '5.0\n', stderr: '' });
      } else {
        callback(null, { stdout: '', stderr: '' });
      }
    });
    // @ts-ignore
    cp.promisify.mockImplementation((fn) => {
      return (...args) => new Promise((resolve, reject) => {
        fn(...args, (err, result) => {
          if (err) reject(err);
          else resolve(result);
        });
      });
    });

    mockAudioProvider = {
      generateSpeech: vi.fn().mockResolvedValue('path/to/voice.mp3'),
      generateAmbientAudio: vi.fn().mockResolvedValue('path/to/ambient.mp3')
    };
    orchestrator = new Orchestrator({} as any, {} as any, mockAudioProvider as any, {} as any);
    (orchestrator as any).vaultManager = {
      saveShotAsset: vi.fn().mockResolvedValue('path/to/base_frame.png')
    };
    (fs.writeFile as any).mockResolvedValue(undefined);
  });

  it('should generate TTS and update duration in storyboard mode', async () => {
    const shot = { 
      shot_id: 'shot_1', 
      dialogue: { text: 'Hello world', speaker_id: 'char_1', emotion: 'neutral' },
      target_duration_seconds: 1.0
    };
    const scene = { scene_id: 'scene_1', shots: [shot] };
    const sequence = { 
      movie_id: 'movie_1', 
      scenes: [scene],
      characters: [{ id: 'char_1', voice_ref_wav: 'voice.wav' }]
    };

    // We call processShotMedia indirectly through some means, or just call it directly since it's private
    // Actually, I'll call generateShots which calls processShotMedia
    
    // We need to bypass the 3D mode check or mock it
    vi.spyOn(fs, 'readFile').mockResolvedValue(Buffer.from('test'));
    
    await (orchestrator as any).processShotMedia(shot, scene, sequence, Buffer.from('img'), { storyboard: true });

    expect(mockAudioProvider.generateSpeech).toHaveBeenCalledWith('Hello world', 'voice.wav');
    expect(shot.voice_audio_path).toBeDefined();
    expect(shot.target_duration_seconds).toBe(5.0); // From mocked ffprobe
  });
});
