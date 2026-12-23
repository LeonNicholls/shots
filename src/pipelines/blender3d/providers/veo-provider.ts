import { GoogleGenAI } from '@google/genai';
import { VideoProvider } from '../../../types/providers';
import { VideoResolution } from '../../../types/video-model';
import { DISABLED_SAFETY_SETTINGS } from '../../../types/safety';
import fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';

type AttemptResult =
  | { status: 'ok'; path: string }
  | { status: 'transient'; errorMessage: string }
  | { status: 'blocked'; errorMessage: string };

/**
 * Video provider using the Google Gemini API (Veo 3.1 family).
 * Supports image-to-video generation with configurable resolution.
 */
export class VeoProvider implements VideoProvider {
  private ai: GoogleGenAI;

  constructor(
    private apiKey: string,
    private modelId: string,
    private resolution: VideoResolution = VideoResolution.RES_720P
  ) {
    this.ai = new GoogleGenAI({ apiKey });
  }

  async generateVideo(imageBuffer: Buffer, prompt: string, options?: any): Promise<string> {
    console.log(`🎥 Generating video via Veo (${this.modelId}, ${this.resolution})...`);
    console.log(`  💬 Prompt: "${prompt}"`);

    const maxRetries = 3;
    const baseBackoffMs = 30_000; // 30s, 60s, 120s

    for (let attempt = 1; attempt <= maxRetries; attempt++) {
      const result = await this.attemptGeneration(prompt, imageBuffer, options);

      if (result.status === 'ok') return result.path;

      if (result.status === 'transient') {
        // Server error — retry with exponential backoff
        if (attempt < maxRetries) {
          const backoffMs = baseBackoffMs * Math.pow(2, attempt - 1);
          console.log(`  🔄 Transient error (attempt ${attempt}/${maxRetries}). Retrying in ${backoffMs / 1000}s...`);
          await new Promise(resolve => setTimeout(resolve, backoffMs));
          continue;
        }
        throw new Error(
          `Veo video generation failed after ${maxRetries} retries. ` +
          `Last error: ${result.errorMessage}`
        );
      }

      if (result.status === 'blocked') {
        // Safety filter — retry once with simplified prompt
        console.log(`  🔄 Content may have been blocked by safety filters. Retrying with simplified prompt...`);
        const simplifiedPrompt = this.simplifyPrompt(prompt);
        console.log(`  💬 Simplified: "${simplifiedPrompt}"`);
        const retryResult = await this.attemptGeneration(simplifiedPrompt, imageBuffer, { ...options, disableAudio: true });
        if (retryResult.status === 'ok') return retryResult.path;
        throw new Error(
          'Veo returned no generated videos after retry. The content was blocked by safety filters.'
        );
      }
    }

    throw new Error('Veo video generation failed unexpectedly.');
  }

  /**
   * Strips potentially sensitive keywords that can trigger Veo safety filters
   * while preserving core cinematic direction.
   */
  private simplifyPrompt(prompt: string): string {
    return prompt
      // Remove [AUDIO] section completely since we disable audio on retry
      .replace(/\[AUDIO\][\s\S]*?(?=(?:\r?\n){2}|(?:\r?\n)STRICT REQUIREMENT:|$)/i, '')
      // Remove dialogue content (quotes often trigger filters)
      .replace(/["\u201c\u201d][^"\u201c\u201d]*["\u201c\u201d]|'[^']*'/g, '')
      // Remove explicit emotional/conflict descriptors
      .replace(/\b(infidelity|confronts?|affair|tense|desperate|angry|furious|violent|death|kill|blood|weapon|gun|knife)\b/gi, '')
      // Collapse whitespace
      .replace(/\s{2,}/g, ' ')
      .trim();
  }

  private async attemptGeneration(
    prompt: string,
    imageBuffer: Buffer,
    options?: any
  ): Promise<AttemptResult> {
    // Dynamically detect MIME type from magic bytes (JPEG vs PNG)
    let mimeType = 'image/png';
    if (imageBuffer.length > 3 && imageBuffer[0] === 0xff && imageBuffer[1] === 0xd8 && imageBuffer[2] === 0xff) {
      mimeType = 'image/jpeg';
    }

    const imageInput = {
      imageBytes: imageBuffer.toString('base64'),
      mimeType: mimeType,
    };

    let lastFrameInput = imageInput;
    if (options?.lastFrame) {
      let lastMimeType = 'image/png';
      const lastBuf = options.lastFrame as Buffer;
      if (lastBuf.length > 3 && lastBuf[0] === 0xff && lastBuf[1] === 0xd8 && lastBuf[2] === 0xff) {
        lastMimeType = 'image/jpeg';
      }
      lastFrameInput = {
        imageBytes: lastBuf.toString('base64'),
        mimeType: lastMimeType,
      };
    }

    let operation = await this.ai.models.generateVideos({
      model: this.modelId,
      prompt: prompt,
      image: imageInput,
      config: {
        lastFrame: lastFrameInput,
        aspectRatio: options?.videoType === 'micro-drama' ? '9:16' : '16:9',
        resolution: this.resolution,
        durationSeconds: 8,
        safetySettings: DISABLED_SAFETY_SETTINGS as any,
      },
    });

    // Poll until completion
    const pollIntervalMs = 10_000;
    const maxWaitMs = options?.timeout || 600_000; // 10 minutes default
    let elapsed = 0;

    while (!operation.done) {
      if (elapsed >= maxWaitMs) {
        throw new Error(`Veo video generation timed out after ${maxWaitMs / 1000}s`);
      }
      console.log(`  ⏳ Waiting for Veo generation... (${Math.round(elapsed / 1000)}s elapsed)`);
      await new Promise(resolve => setTimeout(resolve, pollIntervalMs));
      elapsed += pollIntervalMs;
      operation = await this.ai.operations.getVideosOperation({ operation });
    }

    // Check for server-side errors (code 13 = INTERNAL, code 14 = UNAVAILABLE)
    const operationError = (operation as any).error;
    if (operationError) {
      const code = operationError.code;
      const message = operationError.message || 'Unknown server error';
      console.error(`  ❌ Veo operation error (code ${code}): ${message}`);
      const isTransient = code === 13 || code === 14 || /internal|unavailable|try again/i.test(message);
      return { status: isTransient ? 'transient' : 'blocked', errorMessage: message };
    }

    // Check for generated videos
    const generatedVideos = operation.response?.generatedVideos;
    if (!generatedVideos || generatedVideos.length === 0) {
      console.error(`  ❌ Veo returned no generated videos (likely safety filter).`);
      if (operation.response) {
        console.error(`  📋 Response: ${JSON.stringify(operation.response, null, 2)}`);
      }
      return { status: 'blocked', errorMessage: 'No videos in response' };
    }

    const videoFile = generatedVideos[0].video;
    if (!videoFile) {
      console.error(`  ❌ Veo returned a video entry with no file reference.`);
      console.error(`  📋 Video entry: ${JSON.stringify(generatedVideos[0], null, 2)}`);
      return { status: 'transient', errorMessage: 'Video entry had no file reference' };
    }

    const outputDir = options?.outputDir || path.join(os.tmpdir(), 'shots-veo');
    await fs.mkdir(outputDir, { recursive: true });
    const outputPath = path.join(outputDir, `veo_${Date.now()}.mp4`);

    await this.ai.files.download({
      file: videoFile,
      downloadPath: outputPath,
    });

    console.log(`  ✅ Veo video saved to: ${outputPath}`);
    return { status: 'ok', path: outputPath };
  }

  async close(): Promise<void> {}
}
