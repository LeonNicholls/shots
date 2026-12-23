import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { OmniFlashProvider } from '../src/pipelines/blender3d/providers/omni-flash-provider';
import { VideoResolution } from '../src/types/video-model';

const fakePng = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0x00, 0x00]);
const fakeMp4Base64 = Buffer.from('fake-mp4-bytes').toString('base64');

describe('OmniFlashProvider (natural-language binding & previz video-edit mode)', () => {
  let tmpDir: string;
  let origFetch: typeof global.fetch;

  beforeEach(async () => {
    tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), 'omni-provider-test-'));
    origFetch = global.fetch;
  });

  afterEach(async () => {
    global.fetch = origFetch;
    await fs.rm(tmpDir, { recursive: true, force: true });
    vi.restoreAllMocks();
  });

  it('uses natural-language role bindings with zero deprecated angle-bracket or [# Sources] tags', async () => {
    const capturedBodies: any[] = [];
    global.fetch = vi.fn(async (_url: any, init: any) => {
      capturedBodies.push(JSON.parse(init.body));
      return {
        ok: true,
        status: 200,
        json: async () => ({
          output_video: { data: fakeMp4Base64 },
        }),
      } as any;
    });

    const provider = new OmniFlashProvider('test-key', 'gemini-omni-1.2-flash', VideoResolution.RES_720P);

    // 1-frame
    await provider.generateVideo(fakePng, 'Quiet portrait hold.', { outputDir: tmpDir });
    // 2-frame
    await provider.generateVideo(fakePng, 'Walk across the room.', {
      lastFrame: fakePng,
      outputDir: tmpDir,
    });
    // 3-frame
    await provider.generateVideo(fakePng, 'Smooth arc across room.', {
      middleFrame: fakePng,
      lastFrame: fakePng,
      outputDir: tmpDir,
    });

    expect(capturedBodies).toHaveLength(3);
    const texts = capturedBodies.map((b) => b.input.find((i: any) => i.type === 'text').text as string);

    for (const t of texts) {
      expect(t).not.toContain('<FIRST_FRAME>');
      expect(t).not.toContain('<IMAGE_REF_0>');
      expect(t).not.toContain('[# Sources');
    }
    expect(texts[0]).toMatch(/^Use the provided image as the starting frame\./);
    expect(texts[1]).toMatch(/^Use the first image as the starting frame and the second image as the final frame anchor\./);
    expect(texts[2]).toMatch(/^Use the first image as the starting frame, the second image as the midpoint keyframe, and the third image as the final frame anchor\./);
  });

  it('uploads previz.mp4 via Files API, sends photo+video edit payload, and deletes uploaded file', async () => {
    const previzPath = path.join(tmpDir, 'previz.mp4');
    await fs.writeFile(previzPath, Buffer.from('fake-previz-video'));

    const capturedBodies: any[] = [];
    global.fetch = vi.fn(async (_url: any, init: any) => {
      capturedBodies.push(JSON.parse(init.body));
      return {
        ok: true,
        status: 200,
        json: async () => ({ output_video: { data: fakeMp4Base64 } }),
      } as any;
    });

    const provider = new OmniFlashProvider('test-key', 'gemini-omni-1.2-flash', VideoResolution.RES_720P);
    const uploadSpy = vi.fn().mockResolvedValue({
      name: 'files/previz123',
      uri: 'https://generativelanguage.googleapis.com/v1beta/files/previz123',
      mimeType: 'video/mp4',
      state: 'ACTIVE',
    });
    const deleteSpy = vi.fn().mockResolvedValue({});
    (provider as any).ai = {
      files: {
        upload: uploadSpy,
        get: vi.fn(),
        delete: deleteSpy,
      },
    };

    await provider.generateVideo(fakePng, 'Match dramatic night lighting.', {
      previzVideoPath: previzPath,
      lastFrame: fakePng,
      outputDir: tmpDir,
    });

    expect(uploadSpy).toHaveBeenCalledWith({
      file: previzPath,
      config: { mimeType: 'video/mp4' },
    });
    expect(deleteSpy).toHaveBeenCalledWith({ name: 'files/previz123' });

    const body = capturedBodies[0];
    expect(body.input[0]).toMatchObject({
      type: 'video',
      uri: 'https://generativelanguage.googleapis.com/v1beta/files/previz123',
      mime_type: 'video/mp4',
    });
    expect(body.input[1].type).toBe('image');
    expect(body.input[2].type).toBe('image');
    expect(body.input[3].text).toContain('Edit this video. This is the same footage, not a new generation.');
  });

  it('falls back cleanly to keyframe mode when previz video-edit returns empty output (regional restriction)', async () => {
    const previzPath = path.join(tmpDir, 'previz.mp4');
    await fs.writeFile(previzPath, Buffer.from('fake-previz-video'));

    const capturedBodies: any[] = [];
    let callIdx = 0;
    global.fetch = vi.fn(async (_url: any, init: any) => {
      capturedBodies.push(JSON.parse(init.body));
      callIdx++;
      if (callIdx === 1) {
        return {
          ok: true,
          status: 200,
          json: async () => ({ total_output_tokens: 0 }),
        } as any;
      }
      return {
        ok: true,
        status: 200,
        json: async () => ({ output_video: { data: fakeMp4Base64 } }),
      } as any;
    });

    const provider = new OmniFlashProvider('test-key', 'gemini-omni-1.2-flash', VideoResolution.RES_720P);
    const deleteSpy = vi.fn().mockResolvedValue({});
    (provider as any).ai = {
      files: {
        upload: vi.fn().mockResolvedValue({
          name: 'files/previz456',
          uri: 'https://generativelanguage.googleapis.com/v1beta/files/previz456',
          mimeType: 'video/mp4',
          state: 'ACTIVE',
        }),
        get: vi.fn(),
        delete: deleteSpy,
      },
    };

    const outPath = await provider.generateVideo(fakePng, 'Smooth tracking shot.', {
      previzVideoPath: previzPath,
      lastFrame: fakePng,
      outputDir: tmpDir,
    });

    expect(outPath).toMatch(/\.mp4$/);
    expect(capturedBodies).toHaveLength(2);
    expect(capturedBodies[0].input[0].type).toBe('video');
    expect(capturedBodies[1].input[0].type).toBe('image');
    expect(capturedBodies[1].input[1].type).toBe('image');
    expect(capturedBodies[1].input[2].text).toMatch(/^Use the first image as the starting frame and the second image as the final frame anchor\./);
    expect(deleteSpy).toHaveBeenCalledWith({ name: 'files/previz456' });
  });
});
