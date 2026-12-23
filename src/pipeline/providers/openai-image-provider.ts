import OpenAI, { toFile } from 'openai';
import { ImageProvider, ImageProviderOptions, SceneShot } from '../../types/providers';

/**
 * Image provider implementation using OpenAI gpt-image-2.
 *
 * Uses the images.edit endpoint when reference images are provided,
 * and images.generate for standalone generation.
 */
export class OpenAIImageProvider implements ImageProvider {
  private client: OpenAI;

  private static readonly REQUEST_TIMEOUT_MS = 300_000; // 5 minutes

  constructor(apiKey: string, private modelName: string = 'gpt-image-2') {
    this.client = new OpenAI({ apiKey, timeout: OpenAIImageProvider.REQUEST_TIMEOUT_MS });
  }

  /**
   * Maps aspect-ratio to one of the three standard OpenAI sizes.
   * gpt-image-2 standard sizes: 1024x1024, 1536x1024 (landscape), 1024x1536 (portrait).
   */
  private resolveSize(options?: ImageProviderOptions): string {
    const aspect = options?.aspectRatio || '16:9';

    if (aspect === '1:1') return '1024x1024';
    if (aspect === '9:16') return '1024x1536';
    return '1536x1024';
  }

  async generateImage(prompt: string, options?: ImageProviderOptions): Promise<Buffer> {
    const variationsCount = options?.variations && options.variations > 0 ? options.variations : 1;
    let previousEvalFeedback: string | undefined;
    let lastImage: Buffer | null = null;

    for (let v = 0; v < variationsCount; v++) {
      if (variationsCount > 1) {
        if (previousEvalFeedback) {
          console.log(`\n--- Generating Variation ${v + 1}/${variationsCount} (Refining based on defects) ---`);
        } else {
          console.log(`\n--- Generating Variation ${v + 1}/${variationsCount} ---`);
        }
      }
      let retries = 0;
      const maxRetries = 1;
      let currentFeedback = options?.feedback;
      let bufferForVariation: Buffer | null = null;

      while (retries <= maxRetries && !bufferForVariation) {
        try {
          let finalPrompt = prompt;
          if (currentFeedback) {
            finalPrompt = `${prompt}\n\nREFINEMENT: A previous attempt failed: ${currentFeedback}. Please correct these issues.`;
          } else if (previousEvalFeedback) {
            finalPrompt = `${prompt}\n\n[REFINEMENT FROM PREVIOUS ATTEMPT]\nFix these specific defects from the previous attempt:\n${previousEvalFeedback}\nKeep everything else the same — only correct the listed defects.`;
          }

          // If we have reference images, use images.edit; otherwise images.generate
          const hasReferences = (options?.labeledImages && Object.keys(options.labeledImages).length > 0) ||
                                (options?.referenceImages && options.referenceImages.length > 0);

          let imageBuffer: Buffer;

          if (hasReferences) {
            imageBuffer = await this.generateWithEdit(finalPrompt, options);
          } else {
            imageBuffer = await this.generateStandalone(finalPrompt, options);
          }

          console.log(`🎨 Generated image with OpenAI (${this.modelName}) (Attempt ${retries + 1})`);

          // Validation
          if (options?.validator) {
            console.log(`🔍 Validating generated image...`);
            const validation = await options.validator.validateImage(imageBuffer, prompt, { labeledImages: options.labeledImages });
            if (validation.success) {
              console.log(`✅ Image passed validation: ${validation.reason}`);
              bufferForVariation = imageBuffer;
            } else {
              console.warn(`⚠️ Image failed validation: ${validation.reason}.`);
              currentFeedback = validation.reason;
              if (retries < maxRetries) {
                console.log(`  🔄 Retrying generation...`);
                retries++;
                continue;
              } else {
                console.warn(`  ⚠️ Max retries reached. Using best available image.`);
                bufferForVariation = imageBuffer;
              }
            }
          } else {
            bufferForVariation = imageBuffer;
          }
        } catch (error) {
          console.error(`❌ OpenAI attempt ${retries + 1} failed:`, error);
          if (retries === maxRetries) throw error;
        }

        retries++;
        if (!bufferForVariation) {
          await new Promise(r => setTimeout(r, 2000));
        }
      }

      if (bufferForVariation) {
        lastImage = bufferForVariation;

        // Iterative Evaluation: extract defects only to guide the next attempt
        if (options?.scorer && v < variationsCount - 1) {
          console.log(`  🔍 Checking for defects in variation ${v + 1}...`);
          const evaluation = await options.scorer.extractDefects(
            bufferForVariation, prompt, options.labeledImages
          );
          if (evaluation) {
            previousEvalFeedback = evaluation.defects;
          } else {
            console.log(`  ✅ No defects found. Short-circuiting — using current image.`);
            return bufferForVariation;
          }
        }
      } else {
        console.warn(`⚠️ Failed to generate variation ${v + 1}`);
      }
    }

    if (!lastImage) {
      throw new Error('OpenAI API failed to return any images after retries.');
    }

    return lastImage;
  }

  /**
   * Generates an image using the images.generate endpoint (no reference images).
   */
  private async generateStandalone(prompt: string, options?: ImageProviderOptions): Promise<Buffer> {
    console.log(`🎨 Generating image with OpenAI (${this.modelName}, standalone)...`);
    console.log(`📜 Prompt:\n${prompt}`);

    const size = this.resolveSize(options);
    const startTime = Date.now();
    console.log(`⏳ Sending request to OpenAI (size: ${size}, timeout: ${OpenAIImageProvider.REQUEST_TIMEOUT_MS / 1000}s)...`);
    const response = await this.client.images.generate({
      model: this.modelName,
      prompt,
      n: 1,
      size: size as any,
      quality: 'auto',
      output_format: 'png',
    });
    console.log(`✅ OpenAI responded in ${((Date.now() - startTime) / 1000).toFixed(1)}s`);

    const b64 = response.data?.[0]?.b64_json;
    if (!b64) {
      throw new Error('OpenAI returned no image data.');
    }

    return Buffer.from(b64, 'base64');
  }

  /**
   * Generates an image using the images.edit endpoint with a reference image.
   * Uses the first available labeled or unlabeled reference image as the base.
   */
  private async generateWithEdit(prompt: string, options?: ImageProviderOptions): Promise<Buffer> {
    console.log(`🎨 Generating image with OpenAI (${this.modelName}, edit mode)...`);

    // Collect all reference image labels for context in the prompt
    const refLabels: string[] = [];

    // Pick the first labeled image as the base image for editing
    let baseImageBuffer: Buffer | undefined;
    if (options?.labeledImages) {
      const entries = Object.entries(options.labeledImages);
      if (entries.length > 0) {
        baseImageBuffer = entries[0][1];
        for (const [label] of entries) {
          refLabels.push(label.toUpperCase());
        }
      }
    }

    // Fallback to unlabeled reference images
    if (!baseImageBuffer && options?.referenceImages && options.referenceImages.length > 0) {
      baseImageBuffer = options.referenceImages[0];
    }

    if (!baseImageBuffer) {
      // No references after all — fall back to standalone
      return this.generateStandalone(prompt, options);
    }

    // Enrich the prompt with reference context
    const enrichedPrompt = refLabels.length > 0
      ? `References used: ${refLabels.join(', ')}.\n\n${prompt}`
      : prompt;
    console.log(`📜 Prompt:\n${enrichedPrompt}`);

    const imageFile = await toFile(baseImageBuffer, 'reference.png', { type: 'image/png' });

    const size = this.resolveSize(options);
    const startTime = Date.now();
    console.log(`⏳ Sending edit request to OpenAI (size: ${size}, timeout: ${OpenAIImageProvider.REQUEST_TIMEOUT_MS / 1000}s)...`);
    const response = await this.client.images.edit({
      model: this.modelName,
      image: imageFile,
      prompt: enrichedPrompt,
      n: 1,
      size: size as any,
      quality: 'auto',
    });
    console.log(`✅ OpenAI responded in ${((Date.now() - startTime) / 1000).toFixed(1)}s`);

    // gpt-image-2 always returns base64 data
    const b64 = response.data?.[0]?.b64_json;
    if (!b64) {
      throw new Error('OpenAI returned no image data from edit endpoint.');
    }

    return Buffer.from(b64, 'base64');
  }

  /**
   * Generates a series of images for a scene.
   * OpenAI does not natively support multi-turn context, so each shot is
   * generated independently with the continuity block prepended to the prompt.
   */
  async generateSceneShots(fixedContinuityBlock: string, shots: SceneShot[], options?: ImageProviderOptions): Promise<Buffer[]> {
    console.log(`🎬 Starting OpenAI scene generation for ${shots.length} shots...`);
    const results: Buffer[] = [];

    for (let i = 0; i < shots.length; i++) {
      const shot = shots[i];
      console.log(`📸 Generating shot ${i + 1}/${shots.length}...`);

      const combinedPrompt = `${fixedContinuityBlock}\n\nINSTRUCTION: ${shot.prompt}`;

      // Merge shot-specific labeled images with global ones
      const mergedLabels: Record<string, Buffer> = {
        ...(options?.labeledImages || {}),
        ...(shot.labeledImages || {}),
      };

      const shotOptions: ImageProviderOptions = {
        ...options,
        labeledImages: mergedLabels,
      };

      const buffer = await this.generateImage(combinedPrompt, shotOptions);
      results.push(buffer);
    }

    return results;
  }

  /**
   * Performs targeted editing on an input image containing mannequins, replacing them
   * with photorealistic characters based on their corresponding character reference sheets.
   */
  async editMannequin(
    sceneImage: Buffer,
    characterSheets: Buffer[],
    editPrompt: string,
    options?: ImageProviderOptions
  ): Promise<Buffer> {
    const labeledImages: Record<string, Buffer> = {};
    // Ensure scene image is the first insertion-ordered key so it becomes the baseImageBuffer
    labeledImages['image_1'] = sceneImage;
    characterSheets.forEach((sheet, idx) => {
      labeledImages[`image_${idx + 2}`] = sheet;
    });

    return this.generateImage(editPrompt, {
      ...options,
      labeledImages,
    });
  }
}
