import { describe, it, expect, vi, beforeEach } from 'vitest';
import { FalVideoProvider } from '../src/pipeline/providers/fal-video-provider';
import { fal } from '@fal-ai/client';
import axios from 'axios';
import fs from 'node:fs/promises';
import path from 'node:path';

vi.mock('@fal-ai/client', () => {
  return {
    fal: {
      storage: {
        upload: vi.fn().mockResolvedValue('https://fal.media/files/uploaded.jpg')
      },
      subscribe: vi.fn().mockResolvedValue({
        data: {
          video: {
            url: 'https://fal.media/files/generated_video.mp4'
          }
        }
      })
    }
  };
});

vi.mock('axios', () => {
  return {
    default: {
      get: vi.fn().mockResolvedValue({ data: Buffer.from('fake-video-bytes') })
    }
  };
});

vi.mock('node:fs/promises');

describe('FalVideoProvider', () => {
  let provider: FalVideoProvider;
  const outputPath = '/tmp/fal-video-output';

  beforeEach(() => {
    vi.clearAllMocks();
    (fs.mkdir as any).mockResolvedValue(undefined);
    (fs.writeFile as any).mockResolvedValue(undefined);

    provider = new FalVideoProvider({
      output_path: outputPath
    });
  });

  it('should successfully upload image, trigger Seedance generation, and save video file', async () => {
    const image = Buffer.from('fake-image-bytes');
    const prompt = 'The camera slowly zooms in.';

    const resultPath = await provider.generateVideo(image, prompt, {
      resolution: '720p',
      duration: '10'
    });

    expect(fal.storage.upload).toHaveBeenCalledWith(expect.any(File));
    expect(fal.subscribe).toHaveBeenCalledWith(
      'bytedance/seedance-2.0/fast/image-to-video',
      expect.objectContaining({
        input: expect.objectContaining({
          image_url: 'https://fal.media/files/uploaded.jpg',
          prompt: prompt,
          resolution: '720p',
          aspect_ratio: '16:9',
          duration: '10'
        }),
        logs: true
      })
    );
    expect(axios.get).toHaveBeenCalledWith(
      'https://fal.media/files/generated_video.mp4',
      { responseType: 'arraybuffer' }
    );
    expect(fs.mkdir).toHaveBeenCalledWith(outputPath, { recursive: true });
    expect(fs.writeFile).toHaveBeenCalledWith(
      expect.stringContaining(outputPath),
      Buffer.from('fake-video-bytes')
    );
    expect(resultPath).toContain('fal_seedance_');
    expect(resultPath).toContain('.mp4');
  });

  it('should retry on failure and eventually succeed', async () => {
    const image = Buffer.from('fake-image-bytes');
    const prompt = 'The camera slowly zooms in.';

    // Mock upload to fail first, then succeed on retry
    let calls = 0;
    (fal.storage.upload as any).mockImplementation(async () => {
      calls++;
      if (calls === 1) {
        throw new Error('Upload failed');
      }
      return 'https://fal.media/files/uploaded.jpg';
    });

    const resultPath = await provider.generateVideo(image, prompt);

    expect(calls).toBe(2);
    expect(resultPath).toBeDefined();
  });
});
