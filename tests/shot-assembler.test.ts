import { describe, it, expect, vi, beforeEach } from 'vitest';
import { ShotAssembler } from '../src/utils/shot-assembler';
import fs from 'node:fs/promises';

// Mock execa to prevent real FFmpeg execution and capture arguments
vi.mock('execa', () => ({
  execa: vi.fn().mockResolvedValue({ stdout: '', stderr: '' }),
}));

describe('ShotAssembler', () => {
  let assembler: ShotAssembler;

  beforeEach(() => {
    vi.clearAllMocks();
    assembler = new ShotAssembler();
    vi.spyOn(fs, 'mkdir').mockResolvedValue(undefined as any);
  });

  it('should construct correct ffmpeg command for video + voice + ambient', async () => {
    const { execa } = await import('execa');
    const videoPath = 'video.mp4';
    const voicePath = 'voice.mp3';
    const ambientPath = 'ambient.flac';
    const outputPath = 'final.mp4';

    await assembler.assembleShot(videoPath, {
      outputPath,
      voiceAudioPath: voicePath,
      ambientAudioPath: ambientPath
    });

    expect(execa).toHaveBeenCalledWith('ffmpeg', expect.any(Array));

    const args: string[] = (execa as any).mock.calls[0][1];
    const argsStr = args.join(' ');
    expect(argsStr).toContain('video.mp4');
    expect(argsStr).toContain('voice.mp3');
    expect(argsStr).toContain('ambient.flac');
    expect(argsStr).toContain('amix=inputs=2');
    expect(argsStr).toContain('0:v');
    expect(argsStr).toContain('[a]');
    expect(argsStr).toContain('libx264');
  });

  it('should construct correct ffmpeg command for video + voice only', async () => {
    const { execa } = await import('execa');
    const videoPath = 'video.mp4';
    const voicePath = 'voice.mp3';
    const outputPath = 'final.mp4';

    await assembler.assembleShot(videoPath, {
      outputPath,
      voiceAudioPath: voicePath
    });

    const args: string[] = (execa as any).mock.calls[0][1];
    const argsStr = args.join(' ');
    expect(argsStr).toContain('video.mp4');
    expect(argsStr).toContain('voice.mp3');
    expect(argsStr).not.toContain('amix');
    expect(argsStr).toContain('[a]');
  });

  it('should generate silent audio with anullsrc when no voice or ambient audio is provided', async () => {
    const { execa } = await import('execa');
    const videoPath = 'video.mp4';
    const outputPath = 'final.mp4';

    await assembler.assembleShot(videoPath, {
      outputPath
    });

    const args: string[] = (execa as any).mock.calls[0][1];
    const argsStr = args.join(' ');
    expect(argsStr).toContain('video.mp4');
    expect(argsStr).toContain('anullsrc=channel_layout=stereo:sample_rate=48000');
    expect(argsStr).toContain('[a]');
  });

  it('should preserve raw video audio when keepVideoAudio is explicitly set to true', async () => {
    const { execa } = await import('execa');
    (assembler as any).hasAudioStream = vi.fn().mockResolvedValue(true);

    await assembler.assembleShot('video.mp4', {
      outputPath: 'final.mp4',
      keepVideoAudio: true
    });

    const args: string[] = (execa as any).mock.calls[0][1];
    const argsStr = args.join(' ');
    expect(argsStr).toContain('video.mp4');
    expect(argsStr).toContain('[0:a]aresample=48000');
    expect(argsStr).toContain('[a]');
  });

  it('should apply speakerphone bandpass and compression filter when voiceFilter is speakerphone', async () => {
    const { execa } = await import('execa');
    await assembler.assembleShot('video.mp4', {
      outputPath: 'final.mp4',
      voiceAudioPath: 'vance_vo.mp3',
      voiceFilter: 'speakerphone',
    });

    const args: string[] = (execa as any).mock.calls[0][1];
    const argsStr = args.join(' ');
    expect(argsStr).toContain('highpass=f=300:poles=2,lowpass=f=3400:poles=2');
    expect(argsStr).toContain('acompressor=threshold=-18dB:ratio=3:attack=5:release=50:makeup=2');
  });
});
