import { fal } from '@fal-ai/client';
import fs from 'node:fs/promises';
import path from 'node:path';
import axios from 'axios';
import { VideoProvider } from '../../types/providers';

export interface FalVideoProviderConfig {
  output_path: string;
}

/**
 * Video provider using fal.ai cloud service to run Seedance 2.0.
 */
export class FalVideoProvider implements VideoProvider {
  private outputPath: string;

  constructor(config: FalVideoProviderConfig) {
    this.outputPath = config.output_path;
  }

  /**
   * Generates a video clip based on an image and a motion prompt.
   * @param image The base frame for the video.
   * @param prompt The motion/action description.
   * @param options Optional configuration (resolution, aspect ratio, duration, etc.).
   * @returns A promise that resolves to the path of the generated video file.
   */
  async generateVideo(image: Buffer, prompt: string, options?: any): Promise<string> {
    console.log(`🎥 Generating video via fal.ai (bytedance/seedance-2.0/fast/image-to-video)...`);
    console.log(`  💬 Prompt: "${prompt}"`);

    const maxRetries = 2;
    let lastError: any;

    for (let attempt = 1; attempt <= maxRetries; attempt++) {
      try {
        if (attempt > 1) {
          console.log(`  🔄 Retrying video generation (Attempt ${attempt}/${maxRetries})...`);
        }

        // 1. Determine MIME type and prepare File object
        let mimeType = 'image/png';
        if (image.length > 3 && image[0] === 0xff && image[1] === 0xd8 && image[2] === 0xff) {
          mimeType = 'image/jpeg';
        }
        const filename = mimeType === 'image/jpeg' ? 'input.jpg' : 'input.png';
        const file = new File([new Uint8Array(image)], filename, { type: mimeType });

        // 2. Upload file to fal.ai's storage
        console.log(`  📤 Uploading image to fal.ai storage...`);
        const uploadedUrl = await fal.storage.upload(file);
        console.log(`  ✅ Image uploaded successfully: ${uploadedUrl}`);

        // 3. Trigger video generation
        console.log(`  🎬 Submitting Seedance video generation request...`);
        const resolution = options?.resolution || '720p';
        const duration = options?.duration || '10';

        const result: any = await fal.subscribe("bytedance/seedance-2.0/fast/image-to-video", {
          input: {
            image_url: uploadedUrl,
            prompt: prompt,
            resolution: resolution,
            aspect_ratio: "16:9",
            duration: duration
          },
          logs: true,
          onQueueUpdate: (update) => {
            if (update.status === "IN_PROGRESS" && update.logs) {
              update.logs.map((log) => log.message).forEach((msg) => {
                console.log(`  [fal.ai] ${msg}`);
              });
            }
          },
        });

        const videoUrl = result?.data?.video?.url;
        if (!videoUrl) {
          throw new Error('fal.ai response did not contain a video URL');
        }

        console.log(`  📥 Downloading generated video from fal.ai: ${videoUrl}`);
        const videoResponse = await axios.get(videoUrl, { responseType: 'arraybuffer' });
        const videoBuffer = Buffer.from(videoResponse.data);

        // 4. Save to local output directory
        const outputFilename = `fal_seedance_${Date.now()}.mp4`;
        const localVideoPath = path.join(this.outputPath, outputFilename);
        await fs.mkdir(this.outputPath, { recursive: true });
        await fs.writeFile(localVideoPath, videoBuffer);

        console.log(`  ✅ fal.ai video saved to: ${localVideoPath}`);
        return localVideoPath;

      } catch (error) {
        lastError = error;
        console.warn(`  ⚠️ Video generation failed on attempt ${attempt}: ${error instanceof Error ? error.message : error}`);
        if (attempt === maxRetries) {
          throw error;
        }
        // Wait a few seconds before retrying
        const delayMs = process.env.NODE_ENV === 'test' || process.env.VITEST === 'true' ? 0 : 5000;
        await new Promise((r) => setTimeout(r, delayMs));
      }
    }
    throw lastError;
  }

  async close(): Promise<void> {
    // No-op for cloud API
  }
}
