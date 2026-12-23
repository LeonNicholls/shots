import { describe, it, expect } from 'vitest';
import { ShotAssembler } from '../src/utils/shot-assembler';
import path from 'node:path';
import fs from 'node:fs/promises';
import { exec } from 'node:child_process';
import { promisify } from 'node:util';

const execAsync = promisify(exec);

describe('ShotAssembler Multitrack Audio', () => {
  const testDir = '/tmp/test_multitrack_audio';
  const assembler = new ShotAssembler();

  it('should assemble a storyboard shot with dialogue offset and room tone', async () => {
    await fs.mkdir(testDir, { recursive: true });

    // Generate test 1-second video or image using lavfi
    const testImgPath = path.join(testDir, 'test_frame.png');
    await execAsync(`ffmpeg -y -f lavfi -i color=c=blue:s=1280x720:d=1 -vframes 1 "${testImgPath}"`);

    // Generate test 1-second sine wave audio
    const voiceAudioPath = path.join(testDir, 'test_voice.wav');
    await execAsync(`ffmpeg -y -f lavfi -i "sine=frequency=1000:duration=1" "${voiceAudioPath}"`);

    const ambientAudioPath = path.join(testDir, 'test_ambient.wav');
    await execAsync(`ffmpeg -y -f lavfi -i "sine=frequency=200:duration=2" "${ambientAudioPath}"`);

    const outputPath = path.join(testDir, 'assembled_output.mp4');

    await assembler.assembleStoryboardShot(testImgPath, {
      outputPath,
      voiceAudioPath,
      dialogueOffsetSec: 0.5,
      ambientAudioPath,
      durationSeconds: 2.0,
    });

    const stat = await fs.stat(outputPath);
    expect(stat.size).toBeGreaterThan(1000);

    // Verify audio stream properties via ffprobe
    const { stdout } = await execAsync(`ffprobe -v error -select_streams a:0 -show_entries stream=sample_rate,channels -of json "${outputPath}"`);
    const probe = JSON.parse(stdout);
    expect(probe.streams[0].sample_rate).toBe('48000');
    expect(probe.streams[0].channels).toBe(2);

    // Cleanup
    await fs.rm(testDir, { recursive: true, force: true });
  });
});
