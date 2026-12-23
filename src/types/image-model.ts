/**
 * Supported image generation models.
 */
export enum ImageModel {
  /** Gemini 3.1 Flash Image (Nano Banana 2) — cloud via Google GenAI. */
  NANO_BANANA_2 = 'nano-banana-2',
  /** Gemini Nano Banana 2.1 — high-efficiency cloud via Google GenAI. */
  NANO_BANANA_2_1 = 'nano-banana-2.1',
  /** Gemini Nano Banana 3 — default, latest cloud image generation and editing via Google GenAI. */
  NANO_BANANA_3 = 'nano-banana-3',
  /** Gemini 3.1 Flash Lite Image (Nano Banana 2 Lite) — lighter/cheaper cloud via Google GenAI. */
  NANO_BANANA_2_LITE = 'nano-banana-2-lite',
  /** Gemini 3 Pro Image (Nano Banana Pro) — high-capability cloud via Google GenAI. */
  NANO_BANANA_PRO = 'nano-banana-pro',
  /** OpenAI gpt-image-2 — cloud via OpenAI API. */
  OPENAI_GPT_IMAGE = 'openai-gpt-image-2',
  /** Flux.2 Dev — local image model via ComfyUI. */
  FLUX_2_DEV = 'flux-2-dev',
  /** Qwen Image 2.1 — local image editing model via ComfyUI. */
  QWEN_IMAGE_2_1 = 'qwen-image-2.1',
}

/**
 * Supported image output resolutions.
 */
export enum ImageResolution {
  RES_512 = '512',
  RES_1K = '1K',
  RES_2K = '2K',
  RES_4K = '4K',
}

/** Maps ImageModel enum values to the provider-specific model ID string. */
const MODEL_IDS: Record<ImageModel, string> = {
  [ImageModel.NANO_BANANA_2]: 'gemini-3.1-flash-image',
  [ImageModel.NANO_BANANA_2_1]: 'gemini-nano-banana-2.1',
  [ImageModel.NANO_BANANA_3]: 'gemini-nano-banana-3',
  [ImageModel.NANO_BANANA_2_LITE]: 'gemini-3.1-flash-lite-image',
  [ImageModel.NANO_BANANA_PRO]: 'gemini-3-pro-image',
  [ImageModel.OPENAI_GPT_IMAGE]: 'gpt-image-2',
  [ImageModel.FLUX_2_DEV]: 'flux-2-dev',
  [ImageModel.QWEN_IMAGE_2_1]: 'qwen-image-2.1',
};

/**
 * Allowed resolutions per image model.
 * Nano Banana 2 (gemini-3.1-flash-image) and Flux.2 Dev support 512, 1K, 2K, and 4K.
 * Qwen Image 2.1 (qwen-image-2.1) supports 512, 1K, and 2K natively (pair --resolution 2K --upscale 2 for 4K).
 * Nano Banana 3 (gemini-nano-banana-3), Nano Banana 2.1 (gemini-nano-banana-2.1), Nano Banana Pro, and OpenAI gpt-image-2 support 1K, 2K, and 4K.
 * Nano Banana 2 Lite (gemini-3.1-flash-lite-image) supports 1K only.
 */
const ALLOWED_IMAGE_RESOLUTIONS: Record<ImageModel, ImageResolution[]> = {
  [ImageModel.NANO_BANANA_2]: [
    ImageResolution.RES_512,
    ImageResolution.RES_1K,
    ImageResolution.RES_2K,
    ImageResolution.RES_4K,
  ],
  [ImageModel.NANO_BANANA_2_1]: [
    ImageResolution.RES_1K,
    ImageResolution.RES_2K,
    ImageResolution.RES_4K,
  ],
  [ImageModel.NANO_BANANA_3]: [
    ImageResolution.RES_1K,
    ImageResolution.RES_2K,
    ImageResolution.RES_4K,
  ],
  [ImageModel.NANO_BANANA_2_LITE]: [
    ImageResolution.RES_1K,
  ],
  [ImageModel.NANO_BANANA_PRO]: [
    ImageResolution.RES_1K,
    ImageResolution.RES_2K,
    ImageResolution.RES_4K,
  ],
  [ImageModel.OPENAI_GPT_IMAGE]: [
    ImageResolution.RES_1K,
    ImageResolution.RES_2K,
    ImageResolution.RES_4K,
  ],
  [ImageModel.FLUX_2_DEV]: [
    ImageResolution.RES_512,
    ImageResolution.RES_1K,
    ImageResolution.RES_2K,
    ImageResolution.RES_4K,
  ],
  [ImageModel.QWEN_IMAGE_2_1]: [
    ImageResolution.RES_512,
    ImageResolution.RES_1K,
    ImageResolution.RES_2K,
  ],
};

/**
 * Returns the provider-specific model ID for the given ImageModel.
 */
export function getImageModelId(model: ImageModel): string {
  return MODEL_IDS[model];
}

/** Returns true if the model is Nano Banana 2 (gemini-3.1-flash-image). */
export function isNanoBanana2Model(model: ImageModel | string): boolean {
  if (model === ImageModel.NANO_BANANA_2) {
    return true;
  }
  const normalized = String(model).trim().toLowerCase().replace(/[._]/g, '-');
  return (
    normalized === 'nano-banana-2' ||
    normalized === 'gemini-3-1-flash-image' ||
    normalized === 'gemini-3-1-flash-image-preview'
  );
}

/** Returns true if the model is Nano Banana 2 Lite (gemini-3.1-flash-lite-image). */
export function isNanoBanana2LiteModel(model: ImageModel | string): boolean {
  if (model === ImageModel.NANO_BANANA_2_LITE) {
    return true;
  }
  const normalized = String(model).trim().toLowerCase().replace(/[._]/g, '-');
  return (
    normalized === 'nano-banana-2-lite' ||
    normalized === 'gemini-3-1-flash-lite-image'
  );
}

/**
 * Normalizes a resolution string into a canonical ImageResolution value.
 * Accepts case-insensitive values and aliases ("512", "512px", "0.5K", "1k", etc.).
 * Returns null if the value is not a recognized resolution token.
 */
export function normalizeImageResolution(value?: string): ImageResolution | null {
  if (!value || !value.trim()) {
    return ImageResolution.RES_1K;
  }
  const upper = value.trim().toUpperCase();
  if (upper === '512' || upper === '512PX' || upper === '0.5K') {
    return ImageResolution.RES_512;
  }
  if (upper === '1K') return ImageResolution.RES_1K;
  if (upper === '2K') return ImageResolution.RES_2K;
  if (upper === '4K') return ImageResolution.RES_4K;
  return null;
}

/**
 * Returns the allowed ImageResolution values for the given ImageModel.
 */
export function getAllowedImageResolutions(model: ImageModel): ImageResolution[] {
  return [...(ALLOWED_IMAGE_RESOLUTIONS[model] || [])];
}

/**
 * Returns the default image output resolution for the given image model.
 * Director stages default to 2K (Flow Academy sweet spot) except on 1K-only models
 * such as Nano Banana 2 Lite.
 */
export function getDefaultImageResolution(model?: ImageModel | string): ImageResolution {
  if (model && isNanoBanana2LiteModel(model)) {
    return ImageResolution.RES_1K;
  }
  return ImageResolution.RES_2K;
}

/**
 * Validates and normalizes the given resolution for the specified image model.
 * Throws a descriptive error if the resolution is unknown or unsupported by the model.
 */
export function validateImageModelResolution(model: ImageModel, resolution?: string): string {
  const allowed = ALLOWED_IMAGE_RESOLUTIONS[model];
  if (!allowed) {
    throw new Error(
      `Unknown image model: "${model}". Valid models: ${Object.values(ImageModel).join(', ')}`
    );
  }
  if (!resolution || !resolution.trim()) {
    return getDefaultImageResolution(model);
  }
  const trimmed = resolution.trim();
  if (isLocalImageModel(model) && /^\d+x\d+$/i.test(trimmed)) {
    return trimmed.toLowerCase();
  }
  const normalized = normalizeImageResolution(trimmed);
  if (!normalized) {
    throw new Error(
      `Unknown image resolution: "${resolution}". Supported resolutions for "${model}": ${allowed.join(', ')}`
    );
  }
  if (!allowed.includes(normalized)) {
    throw new Error(
      `Resolution "${normalized}" is not supported by image model "${model}". Supported resolutions: ${allowed.join(', ')}`
    );
  }
  return normalized;
}

/** Returns true if the model is an OpenAI variant. */
export function isOpenAIImageModel(model: ImageModel | string): boolean {
  return model === ImageModel.OPENAI_GPT_IMAGE || model === 'openai-gpt-image-2' || model === 'gpt-image-2';
}

/** Returns true if the model is a Flux.2 Dev variant. */
export function isFluxImageModel(model: ImageModel | string): boolean {
  const m = String(model).toLowerCase();
  return model === ImageModel.FLUX_2_DEV || m.includes('flux');
}

/** Returns true if the model is a Qwen Image variant. */
export function isQwenImageModel(model: ImageModel | string): boolean {
  const m = String(model).toLowerCase();
  return (
    model === ImageModel.QWEN_IMAGE_2_1 ||
    m.includes('qwen-image') ||
    m.includes('qwen_image') ||
    m.includes('qwenimage')
  );
}

/** Returns true if the model is a local (ComfyUI) image model. */
export function isLocalImageModel(model: ImageModel | string): boolean {
  return isFluxImageModel(model) || isQwenImageModel(model);
}

/**
 * Validates that the given string is a known ImageModel.
 * Throws a descriptive error if unknown.
 */
export function validateImageModel(value: string): ImageModel {
  const validValues = Object.values(ImageModel) as string[];
  if (validValues.includes(value as ImageModel)) {
    return value as ImageModel;
  }

  for (const [modelEnum, modelId] of Object.entries(MODEL_IDS)) {
    if (modelId === value) {
      return modelEnum as ImageModel;
    }
  }

  const normalized = value.toLowerCase().replace(/[._]/g, '-');
  if (normalized === 'flux-2-dev' || normalized === 'flux2-dev' || normalized === 'flux-2' || normalized === 'flux2') {
    return ImageModel.FLUX_2_DEV;
  }

  if (
    normalized === 'qwen-image-2-1' ||
    normalized === 'qwen-image-21' ||
    normalized === 'qwen-image' ||
    normalized === 'qwen2-1' ||
    normalized === 'qwen-2-1'
  ) {
    return ImageModel.QWEN_IMAGE_2_1;
  }

  if (
    normalized === 'nano-banana-3' ||
    normalized === 'nanobanana-3' ||
    normalized === 'gemini-nano-banana-3'
  ) {
    return ImageModel.NANO_BANANA_3;
  }

  if (
    normalized === 'nano-banana-2-1' ||
    normalized === 'nanobanana-2-1' ||
    normalized === 'gemini-nano-banana-2-1'
  ) {
    return ImageModel.NANO_BANANA_2_1;
  }

  if (
    normalized === 'gemini-3-pro-image' ||
    normalized === 'gemini-3-pro-image-preview' ||
    normalized === 'gemini-3-0-pro-image' ||
    normalized === 'gemini-3-0-pro-image-preview' ||
    normalized === 'nano-banana-pro' ||
    normalized === 'nanobanana-pro'
  ) {
    return ImageModel.NANO_BANANA_PRO;
  }

  throw new Error(
    `Unknown image model: "${value}". Valid models: ${validValues.join(", ")} (or model IDs: ${Object.values(MODEL_IDS).join(", ")})`
  );
}
