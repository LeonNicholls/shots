import { describe, it, expect, afterEach } from 'vitest';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {
  buildLensPassFilterChain,
  isValidLensPassPreset,
  VALID_LENS_PASS_PRESETS,
} from '../src/utils/shot-assembler';
import {
  getDefaultImageResolution,
  ImageModel,
  ImageResolution,
  validateImageModelResolution,
} from '../src/types/image-model';

describe('buildLensPassFilterChain (real ffmpeg smoke test)', () => {
  const tmpDirs: string[] = [];

  afterEach(() => {
    for (const d of tmpDirs) {
      fs.rmSync(d, { recursive: true, force: true });
    }
    tmpDirs.length = 0;
  });

  it('returns null for none and validates known presets', () => {
    expect(buildLensPassFilterChain('none')).toBeNull();
    expect(isValidLensPassPreset('35mm_subtle')).toBe(true);
    expect(isValidLensPassPreset('35mm_gritty')).toBe(true);
    expect(isValidLensPassPreset('anamorphic_warm')).toBe(true);
    expect(isValidLensPassPreset('bogus')).toBe(false);
  });

  it('executes every non-none preset cleanly in real ffmpeg', () => {
    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'lens-pass-test-'));
    tmpDirs.push(tmpDir);
    const inputPath = path.join(tmpDir, 'src.mp4');

    execFileSync('ffmpeg', [
      '-y', '-hide_banner', '-loglevel', 'error',
      '-f', 'lavfi', '-i', 'testsrc2=duration=0.5:size=320x180:rate=24',
      '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
      inputPath,
    ]);

    for (const preset of VALID_LENS_PASS_PRESETS) {
      if (preset === 'none') continue;
      const filter = buildLensPassFilterChain(preset, { width: 320, height: 180 });
      expect(filter).toBeTruthy();
      const outPath = path.join(tmpDir, `out_${preset}.mp4`);
      execFileSync('ffmpeg', [
        '-y', '-hide_banner', '-loglevel', 'error',
        '-i', inputPath,
        '-filter_complex', filter!,
        '-map', '[vout]',
        '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
        outPath,
      ]);
      expect(fs.existsSync(outPath)).toBe(true);
      expect(fs.statSync(outPath).size).toBeGreaterThan(500);
    }
  });
});

describe('getDefaultImageResolution (2K sweet spot)', () => {
  it('defaults to 2K for standard models and 1K for nano-banana-2-lite', () => {
    expect(getDefaultImageResolution(ImageModel.NANO_BANANA_3)).toBe(ImageResolution.RES_2K);
    expect(validateImageModelResolution(ImageModel.NANO_BANANA_3)).toBe('2K');
    expect(getDefaultImageResolution(ImageModel.NANO_BANANA_2_LITE)).toBe(ImageResolution.RES_1K);
    expect(validateImageModelResolution(ImageModel.NANO_BANANA_2_LITE)).toBe('1K');
  });
});
