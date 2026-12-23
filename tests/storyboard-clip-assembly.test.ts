import { describe, it, expect, vi, beforeEach } from 'vitest';
import { ShotAssembler } from '../src/utils/shot-assembler';

// Mock execa to prevent real FFmpeg execution
vi.mock('execa', () => ({
  execa: vi.fn().mockResolvedValue({ stdout: '', stderr: '' }),
}));

vi.mock('node:fs/promises', () => ({
  default: {
    mkdir: vi.fn().mockResolvedValue(undefined)
  },
  mkdir: vi.fn().mockResolvedValue(undefined)
}));

describe('ShotAssembler Storyboard', () => {
  let assembler: ShotAssembler;

  beforeEach(() => {
    vi.clearAllMocks();
    assembler = new ShotAssembler();
  });

  it('should construct correct FFmpeg command for static image storyboard shot', async () => {
    const { execa } = await import('execa');
    const options = {
      outputPath: 'output/shot_1.mp4',
      voiceAudioPath: 'audio/voice.mp3'
    };

    await (assembler as any).assembleStoryboardShot('images/base.png', options);

    expect(execa).toHaveBeenCalledWith('ffmpeg', expect.any(Array));

    const args: string[] = (execa as any).mock.calls[0][1];
    const argsStr = args.join(' ');
    expect(argsStr).toContain('-loop');
    expect(args).toContain('-i');
    expect(argsStr).toContain('base.png');
    expect(argsStr).toContain('stillimage');
  });
});
