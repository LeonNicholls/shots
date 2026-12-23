import { describe, it, expect, vi, beforeEach } from 'vitest';
import { MMAudioProvider } from '../src/pipeline/providers/mmaudio-provider';
import { spawn } from 'node:child_process';
import fs from 'node:fs/promises';

// Mock child_process.spawn
vi.mock('node:child_process', () => ({
  spawn: vi.fn(() => ({
    stderr: { on: vi.fn() },
    on: vi.fn((event, cb) => {
      if (event === 'close') setTimeout(() => cb(0), 0);
      return this;
    })
  })),
  exec: vi.fn((cmd, cb) => {
    cb(null, { stdout: 'ok', stderr: '' });
  })
}));

// Mock fluent-ffmpeg
vi.mock('fluent-ffmpeg', () => {
  const m = vi.fn(() => ({
    ss: vi.fn().mockReturnThis(),
    frames: vi.fn().mockReturnThis(),
    loop: vi.fn().mockReturnThis(),
    inputOptions: vi.fn().mockReturnThis(),
    videoCodec: vi.fn().mockReturnThis(),
    outputOptions: vi.fn().mockReturnThis(),
    on: vi.fn(function(this: any, event, cb) {
      if (event === 'end') setTimeout(cb, 0);
      return this;
    }),
    save: vi.fn()
  }));
  return { default: m };
});

describe('MMAudioProvider', () => {
  let provider: MMAudioProvider;
  const config = {
    mmaudioPath: '/fake/mmaudio',
    venvPath: '/fake/venv',
    outputPath: './output/test_mmaudio'
  };

  beforeEach(() => {
    vi.clearAllMocks();
    provider = new MMAudioProvider(config.mmaudioPath, config.venvPath, config.outputPath);
  });

  it('should correctly orchestrate MMAudio generation using spawn', async () => {
    const mockVideoPath = 'path/to/video.mp4';
    const mockPrompt = 'Birds chirping in a forest';
    
    // Setup mocks
    vi.spyOn(fs, 'mkdir').mockResolvedValue(undefined as any);
    vi.spyOn(fs, 'copyFile').mockResolvedValue(undefined);
    vi.spyOn(fs, 'unlink').mockResolvedValue(undefined);
    vi.spyOn(fs, 'access').mockResolvedValue(undefined);

    const resultPath = await provider.generateAmbientAudio(mockVideoPath, mockPrompt);

    expect(spawn).toHaveBeenCalledWith(
      expect.stringContaining('python'),
      expect.arrayContaining([
        'demo.py',
        '--duration=5',
        expect.stringContaining('static_video_'),
        `--prompt=${mockPrompt}`
      ]),
      expect.objectContaining({
        cwd: config.mmaudioPath
      })
    );
    
    expect(resultPath).toContain('ambient_');
  });
});
