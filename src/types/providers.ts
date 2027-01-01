import { z } from 'zod';
import type { LightingAnchor } from '../utils/lighting-harmonizer';
import type { VideoUpscalerEngine } from './video-model';
import type { MusicGenerationOptions, SfxGenerationOptions } from './audio-model';

export interface VideoUpscaleOptions {
  upscaler?: VideoUpscalerEngine;
  workflowPath?: string;
  timeout?: number;
  outputFilename?: string;
  seed?: number;
}

/**
 * Interface for LLM providers that can generate structured JSON objects.
 */
export interface LLMUsageMetadata {
  promptTokenCount?: number;
  candidatesTokenCount?: number;
  thoughtsTokenCount?: number;
  totalTokenCount?: number;
  cachedContentTokenCount?: number;
  serviceTier?: string;
}

export interface LLMGenerationOptions {
  httpOptions?: { timeout?: number; extraBody?: Record<string, unknown> };
  thinkingLevel?: 'MINIMAL' | 'LOW' | 'MEDIUM' | 'HIGH';
  serviceTier?: 'standard' | 'flex' | 'priority';
  cacheControl?: 'auto' | 'off';
}

export interface LLMProvider {
  /** The API key used for the provider. */
  readonly apiKey?: string;
  /** Optional usage metadata from the most recent provider call (including thought tokens). */
  getLastUsageMetadata?(): LLMUsageMetadata | undefined;
  /** Optional best-effort local GPU VRAM unload hook (e.g. Ollama keep_alive: 0 before ComfyUI). */
  unload?(): Promise<void>;
  /**
   * Generates a structured object based on a prompt and a Zod schema.
   * @param prompt The prompt for the LLM.
   * @param schema The Zod schema to enforce on the output.
   * @param systemInstruction Optional system instruction for the LLM.
   * @param options Optional configuration.
   * @returns A promise that resolves to the generated object.
   */
  generateObject<T>(prompt: string, schema: z.ZodType<T>, systemInstruction?: string, options?: LLMGenerationOptions): Promise<T>;

  /**
   * Generates a plain text response from the LLM.
   * @param prompt The prompt for the LLM.
   * @param systemInstruction Optional system instruction for the LLM.
   * @param options Optional configuration.
   * @returns A promise that resolves to the generated text.
   */
  generateText(prompt: string, systemInstruction?: string, options?: LLMGenerationOptions): Promise<string>;
}

/**
 * Common options for image generation providers.
 */
export interface ImageProviderOptions {
  /** Aspect ratio of the generated image (e.g., "16:9", "1:1"). */
  aspectRatio?: string;
  /** Relative path to a ComfyUI workflow JSON file. */
  workflowPath?: string;
  /** The node ID in the workflow where the prompt should be injected. */
  nodeId?: string;
  /** Optional labeled reference images for multi-modal generation. */
  labeledImages?: Record<string, Buffer>;
  /** Optional array of unlabeled reference images. */
  referenceImages?: Buffer[];
  /** Desired resolution or size (e.g., "1024x1024", "2K", "4K"). */
  imageSize?: string;
  /** Optional HTTP options like timeout. */
  httpOptions?: { timeout?: number };
  /** If true, validation steps (like text detection) are skipped. */
  allowText?: boolean;
  /** Optional feedback from a previous failed attempt (e.g., from Vision QA). */
  feedback?: string;
  /** Optional vision validator to check the generated image. */
  validator?: VisionProvider;
  /** If true, uses shared LLM context for consistent multi-shot scene generation. */
  contextual?: boolean;
  /** Optional list of labeled image keys that should always be included, even in wide shots. */
  anchorLabels?: string[];
  /** Number of image variations to generate per shot (defaults to 1). */
  variations?: number;
  /** Scorer used to evaluate and select the best variation. */
  scorer?: {
    scoreImageVariation: (
      image: Buffer,
      prompt: string,
      referenceImages?: Record<string, Buffer>
    ) => Promise<{ score: number; reason: string }>;
    extractDefects: (
      image: Buffer,
      prompt: string,
      referenceImages?: Record<string, Buffer>
    ) => Promise<{ defects: string; score: number } | null>;
  };
  /** Optional directory path for saving intermediate refinement images (turn_1.png, turn_2.png, etc). */
  outputDir?: string;
  /** If true, enables interactive mode pausing after each step image to allow verification and retry. */
  interactive?: boolean;
  /** Optional callback invoked after each step image is saved for review and decision. */
  onStepReview?: (stepInfo: {
    stepIndex: number;
    stepTitle: string;
    imagePath: string;
    imageBuffer: Buffer;
  }) => Promise<'accept' | 'retry' | 'abort'>;
  /** Optional visual QA gate instance to validate generated images against invariants. */
  qaGate?: any;
  /** Whether automated visual QA validation is enabled. */
  qaEnabled?: boolean;
  /** Number of candidate variations to generate for anchor frames. */
  candidateCount?: number;
  /** Optional explicit label for image_1 in editMannequin calls. */
  inputImageLabel?: string;
  /** Optional per-image labels corresponding to secondary reference images passed to editMannequin. */
  referenceLabels?: string[];
  /** Task mode controlling editMannequin systemInstruction role framing. */
  editTaskMode?: 'character_replace' | 'realism_upgrade' | 'continuity_align';
  /** Canonical styled shot buffer anchoring lighting, skin tone, and exposure for a character across cuts. */
  characterLightingReference?: Buffer;
  /** Full canonical lighting anchor metadata used for deterministic pre-harmonizer exposure checks. */
  characterLightingAnchor?: LightingAnchor;
  /** Per-character canonical lighting anchors keyed by uppercase character ID so multi-character shots never cross-contaminate anchors. */
  characterLightingAnchorsByChar?: Record<string, LightingAnchor>;
  /** Master location realistic reference used as a material/lighting swatch in realism upgrades. */
  locationStyleReference?: Buffer;
  /** Curated Style Pack reference images (from vault/style_pack) used solely for texture/grade/light. */
  stylePackReferences?: Buffer[];
  /** Verbatim never-paraphrased cinematography/texture lock string. */
  cinematographyLock?: string;
  /** Companion 90-degree side-profile reference sheets keyed by character ID. */
  characterProfileReferences?: Map<string, Buffer>;
  /** Optional fallback continuity reference used when Pass 2 realism refinement reverts on mid/end frames. */
  fallbackContinuityReference?: Buffer;
  /** Optional intra-shot keyframe anchor (start frame of the same shot) passed for mid/end frame edits. */
  intraShotStyleReference?: Buffer;
  /** Optional callback receiving the final ShotQAReport produced by MannequinEditor.editShot. */
  onQaReport?: (report: any) => void;
  /** For ComfyUI workflows with a built-in prompt enhancer (e.g. Qwen Image 2.1), set false to pass the prompt directly through without running the enhancer. */
  refinePrompt?: boolean;
}

/**
 * Represents a single shot within a scene generation sequence.
 */
export interface SceneShot {
  /** The specific prompt for this shot (the 'delta'). */
  prompt: string;
  /** Optional metadata about the shot (e.g., shot type). */
  metadata?: Record<string, unknown>;
  /** Optional labeled reference images specifically for this shot. */
  labeledImages?: Record<string, Buffer>;
}

/**
 * Interface for providers that generate static images.
 */
export interface ImageProvider {
  /**
   * Generates an image based on a prompt.
   * @param prompt The prompt for image generation.
   * @param options Optional configuration.
   * @returns A promise that resolves to the generated image as a Buffer.
   */
  generateImage(prompt: string, options?: ImageProviderOptions): Promise<Buffer>;

  /**
   * Generates a series of images for a scene while maintaining visual context.
   * @param fixedContinuityBlock The immutable scene and cast description.
   * @param shots The individual shot instructions (deltas).
   * @param options Optional configuration.
   * @returns A promise that resolves to an array of generated image Buffers.
   */
  generateSceneShots(fixedContinuityBlock: string, shots: SceneShot[], options?: ImageProviderOptions): Promise<Buffer[]>;

  /**
   * Optional mannequin editing capability.
   */
  editMannequin?(
    sceneImage: Buffer,
    characterSheets: Buffer[],
    editPrompt: string,
    options?: ImageProviderOptions
  ): Promise<Buffer>;

  /**
   * Optional image upscaling capability using super-resolution models.
   * @param image The input image buffer to upscale.
   * @param scale The multiplier to scale the image by (e.g. 2 for 2x).
   * @param options Optional configuration.
   * @returns A promise that resolves to the upscaled image buffer.
   */
  upscaleImage?(
    image: Buffer,
    scale: number,
    options?: { workflowPath?: string; timeout?: number }
  ): Promise<Buffer>;
}

/**
 * Interface for providers that generate video clips.
 */
export interface VideoProvider {
  /**
   * Generates a video clip based on an image and a motion prompt.
   * @param image The base frame for the video.
   * @param prompt The motion/action description.
   * @param options Optional configuration (e.g., number of frames, negative prompt).
   * @returns A promise that resolves to the path of the generated video file.
   */
  generateVideo(image: Buffer, prompt: string, options?: Record<string, unknown>): Promise<string>;

  /**
   * Optional video upscaling capability using super-resolution models.
   * @param video The input video path or buffer to upscale.
   * @param scale The multiplier to scale the video by (e.g. 2 for 2x).
   * @param options Optional configuration (e.g. custom workflowPath, timeout, outputFilename).
   * @returns A promise that resolves to the path of the upscaled video file.
   */
  upscaleVideo?(
    video: string | Buffer,
    scale?: number,
    options?: VideoUpscaleOptions
  ): Promise<string>;

  /**
   * Closes any active connections or resources.
   */
  close(): Promise<void>;
}

/**
 * Interface for providers that handle audio tasks (TTS, ambient, music).
 */
export interface AudioProvider {
  /**
   * Converts the voice in a video or audio file to match a reference voice.
   * @param videoPath The path to the video file to sync with.
   * @param voiceRefWav The path to the reference voice audio file.
   * @returns A promise that resolves to the path of the generated voice audio file.
   */
  convertVoice(videoPath: string, voiceRefWav: string): Promise<string>;

  /**
   * Converts an existing audio file (e.g. TTS output) to match a target reference voice.
   * @param sourceAudioPath The path to the source audio file.
   * @param voiceRefWav The path to the reference voice audio file.
   * @returns A promise that resolves to the path of the converted audio file.
   */
  convertAudioVoice?(sourceAudioPath: string, voiceRefWav: string): Promise<string>;

  /**
   * Generates audio from text using a reference voice or speaker name.
   * @param text The text to convert to speech.
   * @param voiceRefWav Path to a reference voice or a speaker name.
   * @returns A promise that resolves to the path of the generated audio file.
   */
  generateSpeech(text: string, voiceRefWav: string): Promise<string>;

  /**
   * Generates audio buffer from text using a reference voice or speaker name.
   */
  generateTTS?(text: string, voiceRefWav: string): Promise<Buffer>;

  /**
   * Generates ambient background audio for a video.
   * @param videoPath The path to the video file.
   * @param prompt Descriptive prompt for the ambiance.
   * @param negativePrompt Optional negative prompt to exclude sounds.
   * @returns A promise that resolves to the path of the generated ambient audio file.
   */
  generateAmbientAudio(videoPath: string, prompt: string, negativePrompt?: string): Promise<string>;

  /**
   * Generates a sound effect or ambient bed from text (e.g. MOSS-SoundEffect v2.0 or Stable Audio).
   */
  generateSfx?(options: SfxGenerationOptions): Promise<string>;

  /**
   * Generates a music or score cue from text/caption (e.g. MiniMax Music 3 or AceStep 1.5).
   */
  generateMusic?(options: MusicGenerationOptions): Promise<string>;

  /**
   * Closes any active connections or resources.
   */
  close(): Promise<void>;
}

/**
 * Interface for vision providers that can validate images.
 */
export interface VisionProvider {
  /**
   * Validates an image against a prompt or set of requirements.
   * @param image The image buffer to validate.
   * @param prompt The prompt used to generate the image.
   * @param options Optional labeled images for comparison.
   * @returns A promise that resolves to a validation result (pass/fail with reason).
   */
  validateImage(image: Buffer, prompt: string, options?: { labeledImages?: Record<string, Buffer> }): Promise<{
    success: boolean;
    reason: string;
    confidence: number;
  }>;
}
