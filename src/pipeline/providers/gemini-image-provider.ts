import { GoogleGenAI } from "@google/genai";
import { ImageProvider, ImageProviderOptions, SceneShot } from '../../types/providers';
import { ImageResolution, isNanoBanana2LiteModel, isNanoBanana2Model, normalizeImageResolution } from '../../types/image-model';
import { DISABLED_SAFETY_SETTINGS } from '../../types/safety';
import fs from 'node:fs/promises';
import path from 'node:path';

/**
 * Internal interfaces for Gemini SDK types to avoid 'any'.
 */
interface GeminiPart {
  text?: string;
  thought?: boolean;
  inlineData?: {
    mimeType: string;
    data: string;
  };
}

export interface GeminiNormalizedPart {
  text?: string;
  buffer?: Buffer;
  mimeType?: string;
}

export interface GeminiImageRequestSpec {
  systemInstruction: string;
  parts: GeminiNormalizedPart[];
  aspectRatio: string;
  imageSize: string;
  safetySettings: typeof DISABLED_SAFETY_SETTINGS;
}

export function detectMimeType(buffer: Buffer): string {
  if (buffer.length >= 2 && buffer[0] === 0xFF && buffer[1] === 0xD8) {
    return 'image/jpeg';
  }
  if (buffer.length >= 4 && buffer[0] === 0x89 && buffer[1] === 0x50 && buffer[2] === 0x4E && buffer[3] === 0x47) {
    return 'image/png';
  }
  if (buffer.length >= 4 && buffer[0] === 0x52 && buffer[1] === 0x49 && buffer[2] === 0x46 && buffer[3] === 0x46) {
    return 'image/webp';
  }
  return 'image/png';
}

export function normalizeGeminiImageSize(imageSize?: string, modelName?: string): string {
  if (modelName && isNanoBanana2LiteModel(modelName)) {
    return ImageResolution.RES_1K;
  }
  const normalized = normalizeImageResolution(imageSize);
  if (!normalized) return ImageResolution.RES_1K;
  if (normalized === ImageResolution.RES_512) {
    return modelName && isNanoBanana2Model(modelName)
      ? ImageResolution.RES_512
      : ImageResolution.RES_1K;
  }
  return normalized;
}

const GENERATE_IMAGE_SYSTEM_INSTRUCTION = `You are a cinematic production frame generator. 
Your task is to generate high-fidelity, photorealistic images based on instructions.

REFERENCE HANDLING:
- REFERENCE BLENDER_BEAUTY is the 3D geometry ground-truth for the scene's staging. You must match the spatial arrangement of furniture and actors it depicts exactly.
- REFERENCE CHARACTER_[ID] and REFERENCE PROP_[ID] are visual consistency guides for identity and wardrobe.

FRAMING PRIORITY:
- If the instruction asks for an "establishing wide master shot" or "wide shot", you MUST prioritize the environment. Frame the characters small and distant. Show the floor, ceiling, and surrounding architecture.
- Do NOT zoom in on characters unless specifically asked for a Medium Shot (MS) or Close-Up (CU).
- Strictly follow the requested camera angle and perspective.`;

export function buildGenerateImageSpec(
  prompt: string,
  modelName: string,
  options?: ImageProviderOptions
): GeminiImageRequestSpec {
  const parts: GeminiNormalizedPart[] = [];

  if (options?.labeledImages) {
    for (const [label, buffer] of Object.entries(options.labeledImages)) {
      const partLabel = label.startsWith('image_') ? label : `REFERENCE ${label.toUpperCase()}`;
      const mimeType = detectMimeType(buffer);
      parts.push({ text: `${partLabel}:` });
      parts.push({ buffer, mimeType });
    }
  }

  if (options?.referenceImages && options.referenceImages.length > 0) {
    for (const img of options.referenceImages) {
      parts.push({ buffer: img, mimeType: detectMimeType(img) });
    }
  }

  let finalPrompt = prompt;
  if (options?.feedback) {
    finalPrompt = `${prompt}\n\nREFINEMENT INSTRUCTION: A previous attempt failed for the following reason: ${options.feedback}. Please correct these issues in the new generation.`;
  }
  parts.push({ text: `INSTRUCTION: ${finalPrompt}` });

  return {
    systemInstruction: GENERATE_IMAGE_SYSTEM_INSTRUCTION,
    parts,
    aspectRatio: options?.aspectRatio || '16:9',
    imageSize: normalizeGeminiImageSize(options?.imageSize, modelName),
    safetySettings: DISABLED_SAFETY_SETTINGS,
  };
}

export function buildEditMannequinSpec(
  sceneImage: Buffer,
  characterSheets: Buffer[],
  editPrompt: string,
  modelName: string,
  options?: ImageProviderOptions
): GeminiImageRequestSpec {
  const parts: GeminiNormalizedPart[] = [];

  const rawInputLabel = options?.inputImageLabel?.trim();
  const img1Label = rawInputLabel
    ? rawInputLabel.startsWith('image_1')
      ? `${rawInputLabel.replace(/:$/, '')}:`
      : `image_1 (${rawInputLabel}):`
    : 'image_1 (input scene with colored human figures to replace):';
  parts.push({ text: img1Label });
  parts.push({ buffer: sceneImage, mimeType: detectMimeType(sceneImage) });

  characterSheets.forEach((sheet, idx) => {
    const customRefLabel = options?.referenceLabels?.[idx]?.trim();
    const refText = customRefLabel
      ? `image_${idx + 2} (${customRefLabel}):`
      : `image_${idx + 2} (character reference sheet):`;
    parts.push({ text: refText });
    parts.push({ buffer: sheet, mimeType: detectMimeType(sheet) });
  });

  parts.push({ text: `INSTRUCTION: ${editPrompt}` });

  const editMode = options?.editTaskMode || 'character_replace';
  const systemInstruction =
    editMode === 'realism_upgrade'
      ? `You are an expert cinematic look-development and photorealism editor.
Upgrade 3D CGI geometry, textures, skin, clothing, and set materials in the first input image (image_1) into a photorealistic live-action 35mm photograph while preserving 100% of image_1's camera angle, perspective, framing, composition, character identities, scale, and object placements.
Strictly lock the canonical scene lighting color temperature (Kelvin), key/fill light direction, exposure, and shadow ratio across the frame and attached lighting swatch references without shifting warm or cool casts.`
      : editMode === 'continuity_align'
        ? `You are an expert cinematic colorist and look-continuity editor.
Harmonize surface finishes, wall/floor material textures, lighting color temperature (Kelvin), and shadow falloff in the first input image (image_1) to match the attached Master Location Reference swatch while preserving 100% of image_1's locked camera perspective, framing, furniture geometry, prop placements, and character likenesses.`
        : `You are an expert cinematic image editor. 
Your task is to edit the first input image (image_1) by replacing the specified colored human figure placeholders with photorealistic people matching the provided character reference sheets in subsequent images.
The real people must match the scale, height, perspective, and dimensions of their respective human figures.
YOU MUST EXACTLY MATCH AND REPLICATE the camera angle, perspective, composition, background environment, lighting, and object placement shown in the first image. Only replace the colored human figures, leave everything else in the environment untouched.`;

  return {
    systemInstruction,
    parts,
    aspectRatio: options?.aspectRatio || '16:9',
    imageSize: normalizeGeminiImageSize(options?.imageSize, modelName),
    safetySettings: DISABLED_SAFETY_SETTINGS,
  };
}

function toInlineGeminiParts(parts: GeminiNormalizedPart[]): GeminiPart[] {
  return parts.map((p) => {
    if (p.buffer) {
      return {
        inlineData: {
          mimeType: p.mimeType || detectMimeType(p.buffer),
          data: p.buffer.toString('base64'),
        },
      };
    }
    return { text: p.text };
  });
}

/**
 * Image provider implementation using Gemini Nano Banana (defaults to gemini-nano-banana-3).
 */
export class GeminiImageProvider implements ImageProvider {
  private ai: any; // The SDK client is complex to type fully without importing all internal types

  constructor(apiKey: string, private modelName: string = "gemini-nano-banana-3") {
    this.ai = new GoogleGenAI({ apiKey });
  }

  /**
   * Generates an image using Gemini Nano Banana (defaults to gemini-nano-banana-3).
   * When variations > 1, uses a multi-turn chat session to iteratively refine
   * the image based on evaluator feedback. The model sees its own previous
   * output and makes targeted edits rather than regenerating from scratch.
   */
  async generateImage(prompt: string, options?: ImageProviderOptions): Promise<Buffer> {
    const spec = buildGenerateImageSpec(prompt, this.modelName, options);
    const variationsCount = options?.variations && options.variations > 0 ? options.variations : 1;

    // Build initial message parts (references + prompt)
    const initialParts = toInlineGeminiParts(spec.parts);

    const chatConfig = {
      systemInstruction: spec.systemInstruction,
      responseModalities: ["IMAGE"],
      thinkingConfig: {
        thinkingLevel: "MINIMAL" as const,
      },
      imageConfig: {
        aspectRatio: spec.aspectRatio,
        imageSize: spec.imageSize
      },
      safetySettings: spec.safetySettings as any,
      httpOptions: { timeout: options?.httpOptions?.timeout || 300000 }
    };

    // --- Turn 1: Generate initial image ---
    console.log(`🎨 Generating image with Gemini (${this.modelName})...`);
    console.log(`📜 Prompt:\n${prompt}`);

    let currentImage: Buffer;

    if (variationsCount <= 1 || !options?.scorer) {
      // Single variation: no chat session needed, use direct generateContent
      currentImage = await this.generateSingleImage(initialParts, chatConfig, prompt, options);
      return currentImage;
    }

    // Multi-turn: create a chat session for iterative refinement
    const chat = this.ai.chats.create({
      model: this.modelName,
      config: chatConfig
    });

    console.log(`\n--- Turn 1/${variationsCount}: Initial generation ---`);

    let response = await chat.sendMessage({ message: initialParts });
    let imagePart = response.candidates?.[0]?.content?.parts?.find((p: GeminiPart) => p.inlineData && !p.thought);

    if (!imagePart?.inlineData) {
      // Fallback: retry once with direct generateContent
      console.warn(`⚠️ Chat turn 1 returned no image. Falling back to direct generation.`);
      currentImage = await this.generateSingleImage(initialParts, chatConfig, prompt, options);
      return currentImage;
    }

    currentImage = Buffer.from(imagePart.inlineData.data, "base64");
    console.log(`✅ Turn 1 generated successfully.`);
    await this.saveIntermediate(options?.outputDir, currentImage, 'turn_1.png');

    // --- Turns 2..N: Evaluate → refine ---
    for (let turn = 2; turn <= variationsCount; turn++) {
      // Extract defects only (not praise)
      console.log(`  🔍 Checking for defects after turn ${turn - 1}...`);
      const evaluation = await options.scorer.extractDefects(
        currentImage, prompt, options.labeledImages
      );

      if (!evaluation) {
        console.log(`  ✅ No defects found after turn ${turn - 1}. Short-circuiting — image is acceptable.`);
        break;
      }

      console.log(`\n--- Turn ${turn}/${variationsCount}: Refining based on defects ---`);
      console.log(`  🔧 Defects to fix: ${evaluation.defects}`);

      try {
        response = await chat.sendMessage({
          message: `Please refine the image you just generated. Fix these specific issues:\n${evaluation.defects}\n\nKeep everything else the same — only correct the listed defects.`
        });

        imagePart = response.candidates?.[0]?.content?.parts?.find((p: GeminiPart) => p.inlineData && !p.thought);

        if (imagePart?.inlineData) {
          currentImage = Buffer.from(imagePart.inlineData.data, "base64");
          console.log(`  ✅ Turn ${turn} refined successfully.`);
          await this.saveIntermediate(options?.outputDir, currentImage, `turn_${turn}.png`);
        } else {
          console.warn(`  ⚠️ Turn ${turn} returned no image. Using previous turn's image.`);
          break;
        }
      } catch (error) {
        console.warn(`  ⚠️ Turn ${turn} failed:`, error);
        console.warn(`  Using turn ${turn - 1}'s image.`);
        break;
      }
    }

    return currentImage;
  }

  /**
   * Builds the initial message parts array containing reference images and the prompt.
   */
  private buildInitialParts(prompt: string, options?: ImageProviderOptions): GeminiPart[] {
    return toInlineGeminiParts(buildGenerateImageSpec(prompt, this.modelName, options).parts);
  }

  /**
   * Generates a single image using direct generateContent (no chat session).
   * Used for single-variation mode and as a fallback if chat initialization fails.
   */
  private async generateSingleImage(
    parts: GeminiPart[],
    config: Record<string, unknown>,
    prompt: string,
    options?: ImageProviderOptions
  ): Promise<Buffer> {
    let retries = 0;
    const maxRetries = 1;
    let currentFeedback: string | undefined;

    while (retries <= maxRetries) {
      try {
        let currentParts = parts;
        if (currentFeedback) {
          // Rebuild parts with validation feedback appended
          currentParts = [...parts.slice(0, -1)];
          const originalPromptPart = parts[parts.length - 1];
          const originalText = originalPromptPart.text || '';
          currentParts.push({
            text: `${originalText}\n\nREFINEMENT INSTRUCTION: A previous attempt failed: ${currentFeedback}. Please correct these issues.`
          });
        }

        const response = await this.ai.models.generateContent({
          model: this.modelName,
          contents: [{ role: 'user', parts: currentParts }],
          config
        });

        const imagePart = response.candidates?.[0]?.content?.parts?.find((p: GeminiPart) => p.inlineData && !p.thought);
        if (imagePart?.inlineData) {
          const buffer = Buffer.from(imagePart.inlineData.data, "base64");

          // Automated Acceptance Testing (Validation)
          if (options?.validator) {
            console.log(`🔍 Validating generated image...`);
            const validation = await options.validator.validateImage(buffer, prompt, { labeledImages: options.labeledImages });
            if (validation.success) {
              console.log(`✅ Image passed validation: ${validation.reason}`);
              return buffer;
            } else {
              console.warn(`⚠️ Image failed validation: ${validation.reason}.`);
              currentFeedback = validation.reason;
              if (retries < maxRetries) {
                console.log(`  🔄 Retrying generation...`);
                retries++;
                continue;
              } else {
                console.warn(`  ⚠️ Max retries reached. Using best available image.`);
                return buffer;
              }
            }
          }

          return buffer;
        } else {
          console.warn(`⚠️ Gemini returned no image part. Retry ${retries + 1}/${maxRetries}...`);
        }
      } catch (error) {
        console.error(`❌ Gemini attempt ${retries + 1} failed:`, error);
        if (retries === maxRetries) throw error;
      }

      retries++;
      await new Promise(r => setTimeout(r, 2000));
    }

    throw new Error("Gemini API failed to return any images after retries.");
  }

  /**
   * Generates a series of images for a scene while maintaining visual context.
   * When variations > 1, each shot uses a multi-turn chat session for
   * iterative refinement based on defect feedback.
   */
  async generateSceneShots(fixedContinuityBlock: string, shots: SceneShot[], options?: ImageProviderOptions): Promise<Buffer[]> {
    console.log(`🎬 Starting contextual scene generation for ${shots.length} shots...`);
    const results: Buffer[] = [];
    const systemInstruction = `You are a cinematic production frame generator maintaining visual continuity across a scene.

REFERENCE HANDLING:
- REFERENCE BLENDER_BEAUTY is the 3D geometry ground-truth for the scene's staging. You must match the spatial arrangement of furniture and actors it depicts exactly.
- REFERENCE CHARACTER_[ID] are identity guides.

CONTINUITY RULES:
- The first shot is usually an ESTABLISHING WIDE MASTER. You MUST show the entire room layout from a distance.
- Subsequent shots must match the lighting, environment, and character features established in the first shot.
- Focus on the specific "SHOT DELTA" instruction for each turn while keeping the background consistent with the master reference.`;

    const variationsCount = options?.variations && options.variations > 0 ? options.variations : 1;

    for (let i = 0; i < shots.length; i++) {
      const shot = shots[i];

      // Build initial parts for this shot
      const parts: GeminiPart[] = [];

      // 1. Fixed Continuity Block
      parts.push({ text: `SCENE CONTINUITY (IMMUTABLE):\n${fixedContinuityBlock}` });

      // 2. Reference Images (All Shots)
      if (options?.labeledImages) {
        for (const [label, buffer] of Object.entries(options.labeledImages)) {
          parts.push({ text: `REFERENCE ${label}:` });
          parts.push({
            inlineData: {
              mimeType: "image/png",
              data: buffer.toString("base64")
            }
          });
        }
      }

      // 3. Wide Shot Reference (Persistent Anchor)
      if (i > 0 && results[0]) {
        parts.push({ text: "WIDE SHOT (MASTER REFERENCE):" });
        parts.push({
          inlineData: {
            mimeType: "image/png",
            data: results[0].toString("base64")
          }
        });
      }

      // 4. Contextual Anchor (Previous shot)
      if (i > 1 && results[i - 1]) {
        parts.push({ text: "PREVIOUS SHOT (CONTEXTUAL ANCHOR):" });
        parts.push({
          inlineData: {
            mimeType: "image/png",
            data: results[i - 1].toString("base64")
          }
        });
      }

      // 4.5 Shot-Specific Reference Images
      if (shot.labeledImages) {
        for (const [label, buffer] of Object.entries(shot.labeledImages)) {
          parts.push({ text: `REFERENCE ${label}:` });
          parts.push({
            inlineData: {
              mimeType: "image/png",
              data: buffer.toString("base64")
            }
          });
        }
      }

      // 5. Shot Delta
      const hasBlenderBeauty = shot.labeledImages && shot.labeledImages['BLENDER_BEAUTY'];
      const matchInstruction = hasBlenderBeauty
        ? 'Match the lighting and environmental details from the WIDE SHOT (MASTER REFERENCE), but use the perspective and placement from REFERENCE BLENDER_BEAUTY exactly.'
        : 'Match the perspective, lighting, and placement from the WIDE SHOT (MASTER REFERENCE) exactly.';
      parts.push({ text: `INSTRUCTION (SHOT DELTA): ${shot.prompt}\n${matchInstruction}` });
      console.log(`📸 Shot ${i + 1}/${shots.length}: ${shot.prompt}...`);

      const chatConfig = {
        systemInstruction,
        responseModalities: ["IMAGE"],
        thinkingConfig: {
          thinkingLevel: "MINIMAL" as const,
        },
        imageConfig: {
          aspectRatio: options?.aspectRatio || "16:9",
          imageSize: normalizeGeminiImageSize(options?.imageSize, this.modelName)
        },
        safetySettings: DISABLED_SAFETY_SETTINGS as any,
        httpOptions: { timeout: options?.httpOptions?.timeout || 300000 }
      };

      let currentImage: Buffer;

      if (variationsCount <= 1 || !options?.scorer) {
        // Single variation: direct generateContent
        try {
          const response = await this.ai.models.generateContent({
            model: this.modelName,
            contents: [{ role: 'user', parts }],
            config: chatConfig
          });

          const imagePart = response.candidates?.[0]?.content?.parts?.find((p: GeminiPart) => p.inlineData && !p.thought);
          if (!imagePart?.inlineData) {
            throw new Error(`Gemini returned no image for shot ${i + 1}`);
          }

          currentImage = Buffer.from(imagePart.inlineData.data, "base64");

          // Validation
          if (options?.validator) {
            console.log(`🔍 Validating shot ${i + 1}...`);
            const validation = await options.validator.validateImage(currentImage, shot.prompt, {
              labeledImages: {
                ...options.labeledImages,
                ...(i > 0 ? { wide_shot_reference: results[0] } : {}),
                ...(i > 1 ? { previous_shot: results[i - 1] } : {})
              }
            });
            if (validation.success) {
              console.log(`✅ Shot ${i + 1} passed validation.`);
            } else {
              console.warn(`⚠️ Shot ${i + 1} validation: ${validation.reason}. Using image anyway.`);
            }
          }
        } catch (error) {
          console.error(`❌ Failed to generate shot ${i + 1}:`, error);
          throw error;
        }
      } else {
        // Multi-turn: create a chat session for this shot
        const chat = this.ai.chats.create({
          model: this.modelName,
          config: chatConfig
        });

        console.log(`\n--- Shot ${i + 1} Turn 1/${variationsCount}: Initial generation ---`);

        let response = await chat.sendMessage({ message: parts });
        let imagePart = response.candidates?.[0]?.content?.parts?.find((p: GeminiPart) => p.inlineData && !p.thought);

        if (!imagePart?.inlineData) {
          // Fallback: retry with direct generateContent
          console.warn(`⚠️ Chat turn 1 for shot ${i + 1} returned no image. Falling back to direct generation.`);
          const fallbackResponse = await this.ai.models.generateContent({
            model: this.modelName,
            contents: [{ role: 'user', parts }],
            config: chatConfig
          });
          imagePart = fallbackResponse.candidates?.[0]?.content?.parts?.find((p: GeminiPart) => p.inlineData && !p.thought);
          if (!imagePart?.inlineData) {
            throw new Error(`Gemini returned no image for shot ${i + 1} after fallback`);
          }
          currentImage = Buffer.from(imagePart.inlineData.data, "base64");
          results.push(currentImage);
          continue;
        }

        currentImage = Buffer.from(imagePart.inlineData.data, "base64");
        console.log(`  ✅ Shot ${i + 1} turn 1 generated successfully.`);
        await this.saveIntermediate(options?.outputDir, currentImage, `shot_${i + 1}_turn_1.png`);

        // Turns 2..N: Evaluate → refine
        for (let turn = 2; turn <= variationsCount; turn++) {
          console.log(`  🔍 Checking shot ${i + 1} for defects after turn ${turn - 1}...`);
          const mergedRefs = {
            ...options.labeledImages,
            ...(shot.labeledImages || {})
          };
          const evaluation = await options.scorer.extractDefects(
            currentImage, shot.prompt, mergedRefs
          );

          if (!evaluation) {
            console.log(`  ✅ No defects found for shot ${i + 1} after turn ${turn - 1}. Short-circuiting.`);
            break;
          }

          console.log(`\n--- Shot ${i + 1} Turn ${turn}/${variationsCount}: Refining based on defects ---`);
          console.log(`  🔧 Defects to fix: ${evaluation.defects}`);

          try {
            response = await chat.sendMessage({
              message: `Please refine the image you just generated for this shot. Fix these specific issues:\n${evaluation.defects}\n\nKeep everything else the same — only correct the listed defects. Maintain continuity with the scene.`
            });

            imagePart = response.candidates?.[0]?.content?.parts?.find((p: GeminiPart) => p.inlineData && !p.thought);

            if (imagePart?.inlineData) {
              currentImage = Buffer.from(imagePart.inlineData.data, "base64");
              console.log(`  ✅ Shot ${i + 1} turn ${turn} refined successfully.`);
              await this.saveIntermediate(options?.outputDir, currentImage, `shot_${i + 1}_turn_${turn}.png`);
            } else {
              console.warn(`  ⚠️ Shot ${i + 1} turn ${turn} returned no image. Using previous turn's image.`);
              break;
            }
          } catch (error) {
            console.warn(`  ⚠️ Shot ${i + 1} turn ${turn} failed:`, error);
            console.warn(`  Using turn ${turn - 1}'s image.`);
            break;
          }
        }
      }

      results.push(currentImage);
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
    const spec = buildEditMannequinSpec(sceneImage, characterSheets, editPrompt, this.modelName, options);
    const parts = toInlineGeminiParts(spec.parts);

    const chatConfig = {
      systemInstruction: spec.systemInstruction,
      responseModalities: ["IMAGE"],
      thinkingConfig: {
        thinkingLevel: "MINIMAL" as const,
      },
      imageConfig: {
        aspectRatio: spec.aspectRatio,
        imageSize: spec.imageSize
      },
      safetySettings: spec.safetySettings as any,
      httpOptions: { timeout: options?.httpOptions?.timeout || 300000 }
    };

    console.log(`🎨 Editing mannequins with Gemini (${this.modelName})...`);
    console.log(`📜 Prompt:\n${editPrompt}`);

    const response = await this.ai.models.generateContent({
      model: this.modelName,
      contents: [{ role: 'user', parts }],
      config: chatConfig
    });

    const imagePart = response.candidates?.[0]?.content?.parts?.find((p: GeminiPart) => p.inlineData && !p.thought);
    if (!imagePart?.inlineData) {
      throw new Error("Gemini returned no image candidate during mannequin editing.");
    }

    return Buffer.from(imagePart.inlineData.data, "base64");
  }

  /**
   * Saves an intermediate refinement image to disk for visual inspection.
   */
  private async saveIntermediate(outputDir: string | undefined, image: Buffer, filename: string): Promise<void> {
    if (!outputDir) return;
    await fs.mkdir(outputDir, { recursive: true });
    const filePath = path.join(outputDir, filename);
    await fs.writeFile(filePath, image);
    console.log(`  💾 Saved intermediate: ${filePath}`);
  }
}
