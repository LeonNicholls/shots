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
    expect(argsStr).toContain('volume=1.1[voice]');
  });

  it('should apply distinct radio, telephone, and off_room FFmpeg DSP filter chains', async () => {
    const { execa } = await import('execa');

    await assembler.assembleShot('video.mp4', {
      outputPath: 'radio.mp4',
      voiceAudioPath: 'brady_vo.mp3',
      voiceFilter: 'radio',
    });
    const radioArgs = (execa as any).mock.calls[0][1].join(' ');
    expect(radioArgs).toContain('highpass=f=480:poles=2,lowpass=f=2500:poles=2');
    expect(radioArgs).toContain('anoisesrc=color=pink');
    expect(radioArgs).toContain('anoisesrc=color=white:d=0.07');
    expect(radioArgs).toContain('[voice_core][radio_hiss][radio_ptt]amix=inputs=3:duration=first:normalize=0[voice]');

    (execa as any).mockClear();
    await assembler.assembleShot('video.mp4', {
      outputPath: 'phone.mp4',
      voiceAudioPath: 'hassan_vo.mp3',
      voiceFilter: 'telephone',
    });
    const phoneArgs = (execa as any).mock.calls[0][1].join(' ');
    expect(phoneArgs).toContain('highpass=f=420:poles=2,lowpass=f=2900:poles=2');
    expect(phoneArgs).toContain('equalizer=f=1450');
    expect(phoneArgs).toContain('volume=0.95[voice]');

    (execa as any).mockClear();
    await assembler.assembleShot('video.mp4', {
      outputPath: 'alcove.mp4',
      voiceAudioPath: 'pease_vo.mp3',
      voiceFilter: 'off_room',
    });
    const offRoomArgs = (execa as any).mock.calls[0][1].join(' ');
    expect(offRoomArgs).toContain('lowpass=f=1350:poles=2');
    expect(offRoomArgs).toContain('aecho=0.8:0.7:28|52:0.28|0.16');
    expect(offRoomArgs).toContain('volume=0.85[voice]');
  });
});
