import fs from 'node:fs/promises';
import path from 'node:path';
import { ComfyClient } from '../../utils/comfy-client';
import { ImageProvider, ImageProviderOptions, SceneShot } from '../../types/providers';
import { ImageModel, isFluxImageModel, isQwenImageModel } from '../../types/image-model';

/**
 * Formats an editing prompt for Qwen Image 2.1's built-in Prompt Enhancer.
 * - Single-image edits (imageCount <= 1): converts `image_1` / `<image1>` to "the image" per Qwen PE rules.
 * - Multi-image edits (imageCount >= 2): normalizes `image_1`..`image_N` to `<image1>`..`<imageN>` and
 *   prepends an explicit `Input images:` role legend when labels are provided.
 */
export function formatQwenImagePrompt(
  prompt: string,
  imageCount: number,
  options?: ImageProviderOptions
): string {
  if (imageCount <= 1) {
    return prompt
      .replace(/<image1>/gi, 'the image')
      .replace(/\bimage[_ ]1\b/gi, 'the image');
  }

  const normalizeMultiImageRefs = (text: string): string =>
    text
      .replace(/\b(?:reference\s+)?image[_ ](\d{1,2})\s*\(\s*image[_ ]\1\s*\)/gi, (match, numStr) => {
        const n = parseInt(numStr, 10);
        return n >= 1 && n <= imageCount ? `<image${n}>` : match;
      })
      .replace(/\bimage[_ ](\d{1,2})\b/gi, (match, numStr) => {
        const n = parseInt(numStr, 10);
        return n >= 1 && n <= imageCount ? `<image${n}>` : match;
      })
      .replace(/<image(\d{1,2})>\s*\(\s*<image\1>\s*\)/gi, '<image$1>');

  const normalizedPrompt = normalizeMultiImageRefs(prompt);
  const hasLabels =
    Boolean(options?.inputImageLabel?.trim()) ||
    Boolean(options?.referenceLabels && options.referenceLabels.length > 0);

  if (!hasLabels) {
    return normalizedPrompt;
  }

  const rawInput = options?.inputImageLabel?.trim();
  const strippedInput = rawInput
    ? rawInput.replace(/^image[_ ]1\s*\((.+)\)$/i, '$1').trim()
    : 'base scene image to edit';
  const legendLines: string[] = [`- <image1>: ${normalizeMultiImageRefs(strippedInput)}`];

  for (let i = 0; i < imageCount - 1; i++) {
    const rawRef = options?.referenceLabels?.[i]?.trim() || 'reference image';
    const strippedRef = rawRef.replace(/^image[_ ]\d{1,2}\s*\((.+)\)$/i, '$1').trim();
    legendLines.push(`- <image${i + 2}>: ${normalizeMultiImageRefs(strippedRef)}`);
  }

  return `Input images:\n${legendLines.join('\n')}\n\n${normalizedPrompt}`;
}

export interface ComfyProviderConfig {
  url: string;
  output_path: string;
  imageModel?: string | ImageModel;
  refinePrompt?: boolean;
  freeCachePerPass?: boolean;
}

/**
 * Image provider implementation using local ComfyUI.
 */
export class ComfyImageProvider implements ImageProvider {
  private client: ComfyClient;
  private outputPath: string;

  /**
   * @param config Configuration including ComfyUI URL and local output path.
   */
  constructor(private config: ComfyProviderConfig) {
    this.client = new ComfyClient({ baseUrl: config.url });
    this.outputPath = config.output_path;
  }

  /**
   * Generates a static image based on a prompt.
   * @param prompt The prompt for image generation.
   * @param options Optional overrides.
   */
  async generateImage(prompt: string, options?: ImageProviderOptions): Promise<Buffer> {
    if (!this.outputPath) {
      throw new Error('COMFYUI_OUTPUT_PATH is not configured.');
    }

    const isFlux = isFluxImageModel(this.config.imageModel || '') ||
      (options?.workflowPath && options.workflowPath.includes('flux2'));
    const isQwen = this.isQwenImage(options);

    // If Flux.2 Dev or Qwen Image 2.1 and reference images are provided, use the multi-reference image-to-image workflow
    const hasLabeledImages = options?.labeledImages && Object.keys(options.labeledImages).length > 0;
    const hasRefImages = options?.referenceImages && options.referenceImages.length > 0;

    if (isQwen && (hasLabeledImages || hasRefImages)) {
      let img1: Buffer | undefined;
      let refs: Buffer[] = [];
      const mergedOptions: ImageProviderOptions = { ...options };

      if (options?.labeledImages) {
        const entries = Object.entries(options.labeledImages);
        const primaryEntry =
          entries.find(([k]) => k.toLowerCase() === 'beauty' || k.toLowerCase() === 'image_1') ||
          entries[0];
        if (primaryEntry) {
          img1 = primaryEntry[1];
          const remaining = entries.filter(([k]) => k !== primaryEntry[0]).slice(0, 9);
          refs = remaining.map(([, buf]) => buf);
          if (!mergedOptions.inputImageLabel) {
            mergedOptions.inputImageLabel = primaryEntry[0];
          }
          if (!mergedOptions.referenceLabels && remaining.length > 0) {
            mergedOptions.referenceLabels = remaining.map(([k]) => k);
          }
        }
      } else if (options?.referenceImages && options.referenceImages.length > 0) {
        img1 = options.referenceImages[0];
        refs = options.referenceImages.slice(1, 10);
      }

      if (img1) {
        return this.editMannequin(img1, refs, prompt, mergedOptions);
      }
    }

    if (isFlux && (hasLabeledImages || hasRefImages)) {
      let img1: Buffer | undefined;
      let img2: Buffer | undefined;

      if (options?.labeledImages) {
        const entries = Object.entries(options.labeledImages);
        const beautyEntry = entries.find(([k]) => k.toLowerCase() === 'beauty' || k.toLowerCase() === 'image_1');
        img1 = beautyEntry ? beautyEntry[1] : entries[0]?.[1];

        const secondEntry = entries.find(([k]) => k !== (beautyEntry ? beautyEntry[0] : entries[0]?.[0]));
        img2 = secondEntry ? secondEntry[1] : img1;
      } else if (options?.referenceImages && options.referenceImages.length > 0) {
        img1 = options.referenceImages[0];
        img2 = options.referenceImages.length > 1 ? options.referenceImages[1] : img1;
      }

      if (img1) {
        return this.editMannequin(img1, img2 ? [img2] : [], prompt, options);
      }
    }

    const maxRetries = 2;
    let lastError: any;

    for (let attempt = 1; attempt <= maxRetries; attempt++) {
      try {
        if (attempt > 1) {
          console.log(`  🔄 Retrying ComfyUI image generation (Attempt ${attempt}/${maxRetries})...`);
        }

        // 0. Clear memory before generation (unless per-pass clearing is disabled; always clear on retries)
        if (attempt > 1 || this.config.freeCachePerPass !== false) {
          await this.reboot();
        }

        // 1. Load Workflow (Default Text-to-Image)
        const workflowPath = options?.workflowPath || path.resolve('comfy/text_to_image.json');
        const workflow = JSON.parse(await fs.readFile(workflowPath, 'utf-8'));

        // 2. Inject Prompt
        // Default Node ID for prompt in text_to_image.json is 57:27
        const nodeId = options?.nodeId || '57:27';
        if (workflow[nodeId]) {
          workflow[nodeId].inputs.text = prompt;
        } else {
          throw new Error(`Node ${nodeId} not found in image workflow JSON`);
        }

        // 2.5 Inject Resolution
        if (options?.imageSize) {
          // Mapping for standard resolution tags to pixel values (assuming 16:9)
          const resolutionMap: Record<string, { width: number, height: number }> = {
            "512": { width: 512, height: 288 },
            "1K": { width: 1024, height: 576 },
            "2K": { width: 2048, height: 1152 },
            "4K": { width: 3840, height: 2160 }
          };

          // If 1:1 aspect ratio is requested, adjust mappings
          if (options?.aspectRatio === "1:1") {
            resolutionMap["512"] = { width: 512, height: 512 };
            resolutionMap["1K"] = { width: 1024, height: 1024 };
            resolutionMap["2K"] = { width: 2048, height: 2048 };
            resolutionMap["4K"] = { width: 4096, height: 4096 };
          }

          let width: number | undefined;
          let height: number | undefined;

          if (resolutionMap[options.imageSize]) {
            width = resolutionMap[options.imageSize].width;
            height = resolutionMap[options.imageSize].height;
          } else if (options.imageSize.includes('x')) {
            const [w, h] = options.imageSize.split('x').map(s => parseInt(s, 10));
            if (!isNaN(w) && !isNaN(h)) {
              width = w;
              height = h;
            }
          }

          if (width && height) {
            // Default node for resolution in text_to_image.json is 57:13 (EmptySD3LatentImage)
            const resNodeId = '57:13';
            if (workflow[resNodeId]) {
              workflow[resNodeId].inputs.width = width;
              workflow[resNodeId].inputs.height = height;
              console.log(`    📐 Resolution set to ${options.imageSize} (${width}x${height})`);
            }
          }
        }

        // 3. Queue Prompt
        const promptId = await this.client.queuePrompt(workflow);

        // 4. Wait for Completion
        await this.client.waitForCompletion(promptId);

        // 5. Get Filename from History
        const history = await this.client.getHistory(promptId);
        const outputs = history?.outputs || {};

        let filename: string | undefined;
        for (const id of Object.keys(outputs).reverse()) {
          if (outputs[id].images && outputs[id].images.length > 0) {
            filename = outputs[id].images[0].filename;
            break;
          }
        }

        if (!filename) {
          throw new Error('No image output found in ComfyUI history');
        }

        // 6. Download the image from ComfyUI
        console.log(`📥 Downloading image from ComfyUI: ${filename}`);
        const buffer = await this.client.getFile(filename);

        // 7. Save to local output directory if configured
        if (this.outputPath) {
          const fullPath = path.join(this.outputPath, filename);
          await fs.mkdir(this.outputPath, { recursive: true });
          await fs.writeFile(fullPath, buffer);
        }

        return buffer;
      } catch (error) {
        lastError = error;
        console.warn(`    ⚠️ ComfyUI image generation failed on attempt ${attempt}: ${error instanceof Error ? error.message : error}`);
        if (attempt === maxRetries) {
          throw error;
        }
        await new Promise(r => setTimeout(r, 10000));
      }
    }
    throw lastError;
  }

  private isQwenImage(options?: ImageProviderOptions): boolean {
    return (
      isQwenImageModel(this.config.imageModel || '') ||
      Boolean(options?.workflowPath && options.workflowPath.includes('qwen_image'))
    );
  }

  /**
   * Performs image editing / mannequin replacement via ComfyUI (Flux.2 Dev or Qwen Image 2.1).
   * Flux.2 Dev uses Node 42 (Image 1), Node 46 (Image 2), Node 62:6 (CLIPTextEncode).
   * Qwen Image 2.1 uses `comfy/image_to_image_qwen_image_2_1.json` with up to 10 images and built-in Prompt Enhancer.
   */
  async editMannequin(
    sceneImage: Buffer,
    characterSheets: Buffer[],
    editPrompt: string,
    options?: ImageProviderOptions
  ): Promise<Buffer> {
    if (!this.outputPath) {
      throw new Error('COMFYUI_OUTPUT_PATH is not configured.');
    }

    if (this.isQwenImage(options)) {
      return this.editMannequinQwen(sceneImage, characterSheets, editPrompt, options);
    }

    const maxRetries = 2;
    let lastError: any;

    for (let attempt = 1; attempt <= maxRetries; attempt++) {
      try {
        if (attempt > 1) {
          console.log(`  🔄 Retrying Flux.2 Dev image generation (Attempt ${attempt}/${maxRetries})...`);
        }

        // 0. Clear memory before generation (unless per-pass clearing is disabled; always clear on retries)
        if (attempt > 1 || this.config.freeCachePerPass !== false) {
          await this.reboot();
        }

        const tmpSuffix = `${Date.now()}_${Math.random().toString(36).substring(2, 7)}`;

        // 1. Prepare Image 1 (scene image) and Image 2 (character sheet or fallback to scene image)
        const img1Filename = `flux2_img1_${tmpSuffix}.png`;
        console.log(`📤 Uploading Image 1 to ComfyUI: ${img1Filename}`);
        await this.client.uploadFile(sceneImage, img1Filename);

        const charSheetBuffer = (characterSheets && characterSheets.length > 0) ? characterSheets[0] : sceneImage;
        const img2Filename = `flux2_img2_${tmpSuffix}.png`;
        console.log(`📤 Uploading Image 2 to ComfyUI: ${img2Filename}`);
        await this.client.uploadFile(charSheetBuffer, img2Filename);

        // 2. Load Workflow
        const workflowPath = options?.workflowPath || path.resolve('comfy/image_to_image_flux2_dev.json');
        const workflow = JSON.parse(await fs.readFile(workflowPath, 'utf-8'));

        // 3. Inject Parameters
        // Node 42: LoadImage (Image 1)
        this.client.setNodeParameter(workflow, '42', 'image', img1Filename);

        // Node 46: LoadImage (Image 2)
        this.client.setNodeParameter(workflow, '46', 'image', img2Filename);

        // Node 62:6: CLIPTextEncode (Text prompt)
        this.client.setNodeParameter(workflow, '62:6', 'text', editPrompt);

        // Node 62:25: RandomNoise (Seed)
        if (workflow['62:25']?.inputs) {
          const seed = typeof (options as any)?.seed === 'number'
            ? (options as any).seed
            : Math.floor(Math.random() * 1000000000000000);
          workflow['62:25'].inputs.noise_seed = seed;
        }

        console.log(`🎨 Editing image with ComfyUI Flux.2 Dev...`);
        console.log(`📜 Prompt:\n${editPrompt}`);

        // 4. Queue Prompt
        const promptId = await this.client.queuePrompt(workflow);

        // 5. Wait for Completion
        const timeout = options?.httpOptions?.timeout || 900000;
        await this.client.waitForCompletion(promptId, timeout);

        // 6. Get Filename from History
        const history = await this.client.getHistory(promptId);
        const outputs = history?.outputs || {};

        let filename: string | undefined;
        for (const id of Object.keys(outputs).reverse()) {
          if (outputs[id].images && outputs[id].images.length > 0) {
            filename = outputs[id].images[0].filename;
            break;
          }
        }

        if (!filename) {
          throw new Error('No image output found in ComfyUI history for Flux.2 Dev');
        }

        // 7. Download output image
        console.log(`📥 Downloading edited image from ComfyUI: ${filename}`);
        const buffer = await this.client.getFile(filename);

        // 8. Save to local output directory if configured
        if (this.outputPath) {
          const fullPath = path.join(this.outputPath, filename);
          await fs.mkdir(this.outputPath, { recursive: true });
          await fs.writeFile(fullPath, buffer);
        }

        return buffer;
      } catch (error) {
        lastError = error;
        console.warn(`    ⚠️ Flux.2 Dev image generation failed on attempt ${attempt}: ${error instanceof Error ? error.message : error}`);
        if (attempt === maxRetries) {
          throw error;
        }
        await new Promise(r => setTimeout(r, 10000));
      }
    }
    throw lastError;
  }

  /**
   * Performs image editing / mannequin replacement using Qwen Image 2.1 via ComfyUI.
   * Supports 1 to 10 input images and delegates prompt rewriting to the workflow's
   * built-in Qwen 3.5 9B Prompt Enhancer (`459:500`).
   */
  private async editMannequinQwen(
    sceneImage: Buffer,
    characterSheets: Buffer[],
    editPrompt: string,
    options?: ImageProviderOptions
  ): Promise<Buffer> {
    const maxRetries = 2;
    let lastError: any;
    let fallbackDirectPrompt = false;

    for (let attempt = 1; attempt <= maxRetries; attempt++) {
      try {
        if (attempt > 1) {
          console.log(`  🔄 Retrying Qwen Image 2.1 generation (Attempt ${attempt}/${maxRetries})...`);
        }

        // 0. Keep models resident between healthy Qwen passes (if enabled); only fully unload/reboot on retries
        if (attempt === 1) {
          if (this.config.freeCachePerPass !== false) {
            await this.client.freeCache();
          }
        } else {
          await this.reboot();
        }

        const tmpSuffix = `${Date.now()}_${Math.random().toString(36).substring(2, 7)}`;

        const extraSheets = characterSheets || [];
        if (extraSheets.length > 9) {
          console.warn(
            `  ⚠️ Qwen Image 2.1 supports up to 10 images (1 base + 9 references); truncating ${extraSheets.length} references to 9.`
          );
        }
        const allImages: Buffer[] = [sceneImage, ...extraSheets.slice(0, 9)];

        // 1. Upload all input images to ComfyUI
        const uploadedFilenames: string[] = [];
        for (let i = 0; i < allImages.length; i++) {
          const filename = `qwen21_img${i + 1}_${tmpSuffix}.png`;
          console.log(`📤 Uploading Image ${i + 1} to ComfyUI: ${filename}`);
          await this.client.uploadFile(allImages[i], filename);
          uploadedFilenames.push(filename);
        }

        // 2. Load Workflow
        const workflowPath =
          options?.workflowPath || path.resolve('comfy/image_to_image_qwen_image_2_1.json');
        const workflow = JSON.parse(await fs.readFile(workflowPath, 'utf-8'));

        // 3. Assign LoadImage nodes (470 = image 1, 475 = image 2, 901..908 = images 3..10)
        const loadNodeIds: string[] = [];
        for (let i = 0; i < allImages.length; i++) {
          if (i === 0) {
            this.client.setNodeParameter(workflow, '470', 'image', uploadedFilenames[0]);
            loadNodeIds.push('470');
          } else if (i === 1) {
            this.client.setNodeParameter(workflow, '475', 'image', uploadedFilenames[1]);
            loadNodeIds.push('475');
          } else {
            const dynamicNodeId = String(900 + i - 1);
            workflow[dynamicNodeId] = {
              inputs: { image: uploadedFilenames[i] },
              class_type: 'LoadImage',
              _meta: { title: `Load Image ${i + 1}` },
            };
            loadNodeIds.push(dynamicNodeId);
          }
        }

        if (allImages.length === 1) {
          delete workflow['475'];
        }

        // 4. Rewire TextEncodeQwenImage21 (459:474) — strip stale template links (e.g. images.image_6)
        if (!workflow['459:474']?.inputs) {
          throw new Error('Node 459:474 (TextEncodeQwenImage21) not found in Qwen Image 2.1 workflow');
        }
        for (const key of Object.keys(workflow['459:474'].inputs)) {
          if (/^images\.image_\d+$/.test(key)) {
            delete workflow['459:474'].inputs[key];
          }
        }
        for (let i = 0; i < loadNodeIds.length; i++) {
          workflow['459:474'].inputs[`images.image_${i + 1}`] = [loadNodeIds[i], 0];
        }

        // 5. Rewire BatchImagesNode (459:485) & TextGenerate (459:500)
        if (!workflow['459:500']?.inputs) {
          throw new Error('Node 459:500 (TextGenerate) not found in Qwen Image 2.1 workflow');
        }
        if (allImages.length === 1) {
          workflow['459:500'].inputs.image = [loadNodeIds[0], 0];
          delete workflow['459:485'];
        } else {
          if (!workflow['459:485']?.inputs) {
            throw new Error('Node 459:485 (BatchImagesNode) not found in Qwen Image 2.1 workflow');
          }
          for (const key of Object.keys(workflow['459:485'].inputs)) {
            if (/^images\.image\d+$/.test(key)) {
              delete workflow['459:485'].inputs[key];
            }
          }
          for (let i = 0; i < loadNodeIds.length; i++) {
            workflow['459:485'].inputs[`images.image${i}`] = [loadNodeIds[i], 0];
          }
          workflow['459:500'].inputs.image = ['459:485', 0];
        }

        // 6. Inject formatted prompt into built-in Prompt Enhancer (459:500) and switch fallback (459:484)
        const qwenPrompt = formatQwenImagePrompt(editPrompt, allImages.length, options);
        const useRefinePrompt =
          !fallbackDirectPrompt && (options?.refinePrompt ?? this.config.refinePrompt ?? true);
        this.client.setNodeParameter(workflow, '459:500', 'prompt', qwenPrompt);
        if (
          typeof workflow['459:500'].inputs.max_length !== 'number' ||
          workflow['459:500'].inputs.max_length < 6144
        ) {
          workflow['459:500'].inputs.max_length = 6144;
        }
        if (workflow['459:484']?.inputs) {
          workflow['459:484'].inputs.switch = useRefinePrompt;
          workflow['459:484'].inputs.on_false = qwenPrompt;
        }

        // 7. Inject Seed into KSampler (459:458) and TextGenerate (459:500)
        const seed =
          typeof (options as any)?.seed === 'number'
            ? (options as any).seed
            : Math.floor(Math.random() * 1000000000000000);
        if (workflow['459:458']?.inputs) {
          workflow['459:458'].inputs.seed = seed;
        }
        workflow['459:500'].inputs['sampling_mode.seed'] = seed;

        // 8. Inject Resolution
        if (options?.imageSize) {
          const sizeStr = options.imageSize.trim();
          const customMatch = /^(\d+)x(\d+)$/i.exec(sizeStr);
          if (customMatch) {
            const width = parseInt(customMatch[1], 10);
            const height = parseInt(customMatch[2], 10);
            if (width > 0 && height > 0) {
              if (workflow['459:468']?.inputs) workflow['459:468'].inputs.switch = true;
              if (workflow['459:456']?.inputs) {
                workflow['459:456'].inputs.width = width;
                workflow['459:456'].inputs.height = height;
              }
              workflow['459:474'].inputs.resolution = 0;
              console.log(`    📐 Qwen Image 2.1 custom size set to ${width}x${height}`);
            }
          } else {
            const upper = sizeStr.toUpperCase();
            const resMap: Record<string, number> = {
              '512': 512,
              '512PX': 512,
              '0.5K': 512,
              '1K': 1024,
              '2K': 2048,
            };
            const targetRes = resMap[upper];
            if (targetRes !== undefined) {
              workflow['459:474'].inputs.resolution = targetRes;
              if (workflow['459:468']?.inputs) workflow['459:468'].inputs.switch = false;
              console.log(`    📐 Qwen Image 2.1 resolution budget set to ${upper} (${targetRes})`);
            }
          }
        }

        console.log(
          `🎨 Editing image with ComfyUI Qwen Image 2.1 (${allImages.length} input image(s), refine_prompt=${useRefinePrompt ? 'on' : 'off'})...`
        );
        console.log(`📜 Prompt:\n${qwenPrompt}`);

        // 9. Queue Prompt
        const promptId = await this.client.queuePrompt(workflow);

        // 10. Wait for Completion
        const timeout = options?.httpOptions?.timeout || 900000;
        await this.client.waitForCompletion(promptId, timeout);

        // 11. Inspect History & Log Enhanced Prompt
        const history = await this.client.getHistory(promptId);
        const outputs = history?.outputs || {};

        const hasPeOutput = Object.prototype.hasOwnProperty.call(outputs, '459:480');
        const enhancedPreview = outputs['459:480']?.text;
        const peText = Array.isArray(enhancedPreview)
          ? enhancedPreview.join(' ').trim()
          : typeof enhancedPreview === 'string'
            ? enhancedPreview.trim()
            : '';

        if (useRefinePrompt && hasPeOutput && !peText) {
          console.warn(
            `  ⚠️ Qwen Prompt Enhancer (459:500) returned empty output (likely exceeded max_length during thinking).`
          );
          if (attempt < maxRetries) {
            fallbackDirectPrompt = true;
            console.log(`  🔄 Retrying with refine_prompt=false (direct prompt)...`);
            continue;
          }
        }

        if (peText) {
          console.log(`✨ Qwen Prompt Enhancer output: ${peText.slice(0, 300)}${peText.length > 300 ? '...' : ''}`);
        }

        let outputImageInfo = outputs['461']?.images?.[0];
        if (!outputImageInfo) {
          for (const id of Object.keys(outputs).reverse()) {
            if (outputs[id]?.images && outputs[id].images.length > 0) {
              outputImageInfo = outputs[id].images[0];
              break;
            }
          }
        }

        if (!outputImageInfo?.filename) {
          throw new Error('No image output found in ComfyUI history for Qwen Image 2.1');
        }

        // 12. Download output image
        const { filename, subfolder, type } = outputImageInfo;
        console.log(`📥 Downloading edited image from ComfyUI: ${filename}`);
        const buffer =
          subfolder || (type && type !== 'output')
            ? await this.client.getFile(filename, subfolder || '', type || 'output')
            : await this.client.getFile(filename);

        // 13. Save to local output directory if configured
        if (this.outputPath) {
          const fullPath = path.join(this.outputPath, filename);
          await fs.mkdir(this.outputPath, { recursive: true });
          await fs.writeFile(fullPath, buffer);
        }

        return buffer;
      } catch (error) {
        lastError = error;
        console.warn(`    ⚠️ Qwen Image 2.1 generation failed on attempt ${attempt}: ${error instanceof Error ? error.message : error}`);
        if (attempt === maxRetries) {
          throw error;
        }
        await new Promise(r => setTimeout(r, 10000));
      }
    }
    throw lastError;
  }

  /**
   * Generates a series of images for a scene.
   * ComfyUI implementation generates shots independently.
   */
  async generateSceneShots(fixedContinuityBlock: string, shots: SceneShot[], options?: ImageProviderOptions): Promise<Buffer[]> {
    console.log(`🎬 Starting ComfyUI scene generation for ${shots.length} shots...`);
    const results: Buffer[] = [];

    for (let i = 0; i < shots.length; i++) {
      const shot = shots[i];
      const combinedPrompt = `${fixedContinuityBlock}\n\nINSTRUCTION: ${shot.prompt}`;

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
   * Upscales an image using ComfyUI RTX Video Super Resolution.
   * Node 1: RTXVideoSuperResolution ("resize_type.scale": scale)
   * Node 2: LoadImage ("image": input_filename)
   * Node 3: SaveImage ("filename_prefix": "rtx_upscaled_image_ComfyUI")
   * 
   * @param image The input image buffer to upscale.
   * @param scale The multiplier to scale the image by (e.g. 2 for 2x).
   * @param options Optional overrides (e.g. custom workflowPath, timeout).
   */
  async upscaleImage(
    image: Buffer,
    scale: number = 2,
    options?: { workflowPath?: string; timeout?: number }
  ): Promise<Buffer> {
    if (!this.outputPath) {
      throw new Error('COMFYUI_OUTPUT_PATH is not configured.');
    }

    if (scale <= 1) {
      return image;
    }

    const maxRetries = 2;
    let lastError: any;

    for (let attempt = 1; attempt <= maxRetries; attempt++) {
      try {
        if (attempt > 1) {
          console.log(`  🔄 Retrying ComfyUI image upscaling (Attempt ${attempt}/${maxRetries})...`);
        }

        // 0. Clear memory before generation (unless per-pass clearing is disabled; always clear on retries)
        if (attempt > 1 || this.config.freeCachePerPass !== false) {
          await this.reboot();
        }

        const tmpSuffix = `${Date.now()}_${Math.random().toString(36).substring(2, 7)}`;
        const inputFilename = `upscale_input_${tmpSuffix}.png`;

        // 1. Upload input image to ComfyUI
        console.log(`📤 Uploading image to ComfyUI for upscaling: ${inputFilename}`);
        await this.client.uploadFile(image, inputFilename);

        // 2. Load Workflow
        const workflowPath = options?.workflowPath || path.resolve('comfy/rtx_image_upscale.json');
        const workflow = JSON.parse(await fs.readFile(workflowPath, 'utf-8'));

        // 3. Inject Parameters
        // Node 1: RTXVideoSuperResolution
        this.client.setNodeParameter(workflow, '1', 'resize_type.scale', scale);

        // Node 2: LoadImage
        this.client.setNodeParameter(workflow, '2', 'image', inputFilename);

        console.log(`🔍 Upscaling image with ComfyUI RTX Super Resolution (${scale}x)...`);

        // 4. Queue Prompt
        const promptId = await this.client.queuePrompt(workflow);

        // 5. Wait for Completion
        const timeout = options?.timeout || 300000;
        await this.client.waitForCompletion(promptId, timeout);

        // 6. Get Filename from History
        const history = await this.client.getHistory(promptId);
        const outputs = history?.outputs || {};

        let filename: string | undefined;
        for (const id of Object.keys(outputs).reverse()) {
          if (outputs[id].images && outputs[id].images.length > 0) {
            filename = outputs[id].images[0].filename;
            break;
          }
        }

        if (!filename) {
          throw new Error('No image output found in ComfyUI history for RTX image upscale');
        }

        // 7. Download upscaled image
        console.log(`📥 Downloading upscaled image from ComfyUI: ${filename}`);
        const buffer = await this.client.getFile(filename);

        // 8. Save to local output directory if configured
        if (this.outputPath) {
          const fullPath = path.join(this.outputPath, filename);
          await fs.mkdir(this.outputPath, { recursive: true });
          await fs.writeFile(fullPath, buffer);
        }

        return buffer;
      } catch (error) {
        lastError = error;
        console.warn(`    ⚠️ ComfyUI image upscaling failed on attempt ${attempt}: ${error instanceof Error ? error.message : error}`);
        if (attempt === maxRetries) {
          throw error;
        }
        await new Promise(r => setTimeout(r, 10000));
      }
    }
    throw lastError;
  }

  async reboot(): Promise<void> {
    await this.client.reboot();
  }

  async close(): Promise<void> {
    await this.client.close();
  }
}

