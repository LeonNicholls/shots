/**
 * Supported video generation models.
 */
export enum VideoModel {
  LTX_2_3 = "ltx-2.3",
  LTX_2_5 = "ltx-2.5",
  VEO_3_1_LITE = "veo-3.1-lite",
  VEO_3_1_FAST = "veo-3.1-fast",
  VEO_3_1 = "veo-3.1",
  SEEDANCE_2_0 = "seedance-2.0",
  GEMINI_OMNI_FLASH = "gemini-omni-flash-preview",
  GEMINI_OMNI_1_1_FLASH = "gemini-omni-1.2-flash",
  GEMINI_OMNI_1_2_FLASH = "gemini-omni-1.2-flash",
  MINIMAX_H3 = "minimax-h3",
}

/**
 * Supported video output resolutions.
 */
export enum VideoResolution {
  RES_360P = "360p",
  RES_720P = "720p",
  RES_1080P = "1080p",
  RES_1440P = "1440p",
  RES_4K = "4k",
}

/** Maps VideoModel enum values to Gemini API model ID strings. */
const VEO_MODEL_IDS: Record<string, string> = {
  [VideoModel.VEO_3_1_LITE]: "veo-3.1-lite-generate-preview",
  [VideoModel.VEO_3_1_FAST]: "veo-3.1-fast-generate-preview",
  [VideoModel.VEO_3_1]: "veo-3.1-generate-preview",
};

/**
 * Allowed resolutions per model.
 * LTX 2.3 only supports 720p.
 * LTX 2.5 supports 720p, 1080p, 1440p, and 4k.
 * Veo 3.1 Lite supports 720p and 1080p.
 * Veo 3.1 Fast and Veo 3.1 support 720p, 1080p, and 4k.
 * Gemini Omni Flash Preview supports 720p.
 * Gemini Omni 1.1 Flash and 1.2 Flash support 360p, 720p, 1080p, and 4k.
 */
const ALLOWED_RESOLUTIONS: Record<string, VideoResolution[]> = {
  [VideoModel.LTX_2_3]: [VideoResolution.RES_720P],
  [VideoModel.LTX_2_5]: [VideoResolution.RES_720P, VideoResolution.RES_1080P, VideoResolution.RES_1440P, VideoResolution.RES_4K],
  [VideoModel.VEO_3_1_LITE]: [VideoResolution.RES_720P, VideoResolution.RES_1080P],
  [VideoModel.VEO_3_1_FAST]: [VideoResolution.RES_720P, VideoResolution.RES_1080P, VideoResolution.RES_4K],
  [VideoModel.VEO_3_1]: [VideoResolution.RES_720P, VideoResolution.RES_1080P, VideoResolution.RES_4K],
  [VideoModel.SEEDANCE_2_0]: [VideoResolution.RES_720P],
  [VideoModel.GEMINI_OMNI_FLASH]: [VideoResolution.RES_720P],
  [VideoModel.GEMINI_OMNI_1_1_FLASH]: [VideoResolution.RES_360P, VideoResolution.RES_720P, VideoResolution.RES_1080P, VideoResolution.RES_4K],
  [VideoModel.GEMINI_OMNI_1_2_FLASH]: [VideoResolution.RES_360P, VideoResolution.RES_720P, VideoResolution.RES_1080P, VideoResolution.RES_4K],
  [VideoModel.MINIMAX_H3]: [VideoResolution.RES_720P, VideoResolution.RES_1080P],
};

/**
 * Returns the Gemini API model ID for a Veo model.
 * Throws if the model is not a Veo variant.
 */
export function getVeoModelId(model: VideoModel): string {
  const id = VEO_MODEL_IDS[model];
  if (!id) {
    throw new Error(`Model "${model}" is not a Veo model.`);
  }
  return id;
}

/** Returns true if the model is a cloud-based Veo variant. */
export function isVeoModel(model: VideoModel): boolean {
  return model in VEO_MODEL_IDS;
}

/** Returns true if the model is Gemini Omni Flash (uses the Interactions API). */
export function isGeminiOmniModel(model: VideoModel): boolean {
  return (
    model === VideoModel.GEMINI_OMNI_FLASH ||
    model === VideoModel.GEMINI_OMNI_1_1_FLASH ||
    model === VideoModel.GEMINI_OMNI_1_2_FLASH
  );
}

/** Returns true if the model is MiniMax-H3 (local ComfyUI). */
export function isMiniMaxH3Model(model: VideoModel): boolean {
  return model === VideoModel.MINIMAX_H3;
}

/** Returns true if the model is LTX-2.5 (local ComfyUI). */
export function isLTX25Model(model: VideoModel | string): boolean {
  return model === VideoModel.LTX_2_5 || model === "ltx-2.5";
}

/**
 * Returns true if the video model natively interprets Gemini TTS inline angle-bracket
 * vocal/pause tags (e.g., `<short pause>`, `<sigh>`, `<gasp>`) inside quoted dialogue.
 */
export function supportsGeminiInlineDialogueTags(
  model?: VideoModel | string,
): boolean {
  if (!model) return false;
  const norm = String(model).trim().toLowerCase();
  return (
    isLTX25Model(model) ||
    isGeminiOmniModel(model as VideoModel) ||
    norm.includes("gemini-omni")
  );
}

/**
 * Returns true if the video model supports 3 reference image inputs
 * (start frame, midpoint keyframe, end frame) for moving camera shots.
 */
export function supportsThreeFrameVideo(model?: VideoModel | string): boolean {
  if (!model) {
    return true; // Default model in director pipeline is LTX-2.5
  }
  return (
    isLTX25Model(model) ||
    model === VideoModel.GEMINI_OMNI_1_2_FLASH ||
    model === VideoModel.GEMINI_OMNI_1_1_FLASH ||
    model === VideoModel.GEMINI_OMNI_FLASH ||
    model === "gemini-omni-1.2-flash" ||
    model === "gemini-omni-1.2-flash" ||
    model === "gemini-omni-flash-preview"
  );
}

/** Returns the Gemini API model ID for Gemini Omni Flash. */
export function getGeminiOmniModelId(model: VideoModel): string {
  if (model === VideoModel.GEMINI_OMNI_FLASH) {
    return "gemini-omni-flash-preview";
  }
  if (model === VideoModel.GEMINI_OMNI_1_1_FLASH) {
    return "gemini-omni-1.2-flash";
  }
  if (model === VideoModel.GEMINI_OMNI_1_2_FLASH) {
    return "gemini-omni-1.2-flash";
  }
  throw new Error(`Model "${model}" is not a Gemini Omni model.`);
}

/**
 * Validates that the given resolution is supported by the given model.
 * Throws a descriptive error if the combination is invalid.
 */
export function validateModelResolution(model: VideoModel, resolution: VideoResolution): void {
  const allowed = ALLOWED_RESOLUTIONS[model];
  if (!allowed) {
    throw new Error(`Unknown video model: \"${model}\". Valid models: ${Object.values(VideoModel).join(", ")}`);
  }
  if (!allowed.includes(resolution)) {
    throw new Error(
      `Resolution \"${resolution}\" is not supported by model \"${model}\". ` +
      `Supported resolutions: ${allowed.join(", ")}`
    );
  }
}

/**
 * Resolves standard video dimensions based on resolution and orientation.
 */
export function getVideoDimensions(resolution?: VideoResolution | string, isPortrait?: boolean): { width: number; height: number } {
  const normRes = (resolution || "720p").toLowerCase();
  if (isPortrait) {
    switch (normRes) {
      case "360p": return { width: 360, height: 640 };
      case "1080p": return { width: 1080, height: 1920 };
      case "1440p": return { width: 1440, height: 2560 };
      case "4k": return { width: 2160, height: 3840 };
      case "720p":
      default:
        return { width: 720, height: 1280 };
    }
  } else {
    switch (normRes) {
      case "360p": return { width: 640, height: 360 };
      case "1080p": return { width: 1920, height: 1080 };
      case "1440p": return { width: 2560, height: 1440 };
      case "4k": return { width: 3840, height: 2160 };
      case "720p":
      default:
        return { width: 1280, height: 720 };
    }
  }
}

export type VideoUpscalerEngine = "rtx" | "relayvsr";

export const VALID_VIDEO_UPSCALERS: readonly VideoUpscalerEngine[] = [
  "rtx",
  "relayvsr",
];

export const RELAYVSR_SCALE = 4;
export const RELAYVSR_MAX_DURATION_SEC = 15;

export function isValidVideoUpscaler(
  value: string,
): value is VideoUpscalerEngine {
  return (VALID_VIDEO_UPSCALERS as readonly string[]).includes(value);
}

export function resolveVideoUpscaleConfig(options: {
  videoUpscale?: number;
  upscale?: number;
  videoUpscaler?: VideoUpscalerEngine;
}): { engine: VideoUpscalerEngine; scale?: number } {
  const engine: VideoUpscalerEngine = options.videoUpscaler ?? "rtx";
  const explicitScale = options.videoUpscale ?? options.upscale;

  if (engine === "relayvsr") {
    if (explicitScale === undefined) {
      return { engine: "relayvsr", scale: RELAYVSR_SCALE };
    }
    if (explicitScale <= 1) {
      return { engine: "relayvsr", scale: explicitScale };
    }
    if (explicitScale !== RELAYVSR_SCALE) {
      throw new Error(
        `RelayVSR only supports exact 4x video upscaling (got ${explicitScale}x). Omit --video-upscale, pass --video-upscale 4, or use --video-upscaler rtx for arbitrary scale factors.`,
      );
    }
    return { engine: "relayvsr", scale: RELAYVSR_SCALE };
  }

  return { engine: "rtx", scale: explicitScale };
}
