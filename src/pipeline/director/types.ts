import { RunContext } from "../../governance/run-context";
import { ImageModel } from "../../types/image-model";
import {
  AudioProvider,
  ImageProvider,
  LLMProvider,
  VideoProvider,
} from "../../types/providers";
import { DirectorSequence } from "../../schemas/director-sequence";
import {
  VideoModel,
  VideoResolution,
  VideoUpscalerEngine,
} from "../../types/video-model";
import { ShotAssembler, LensPassPreset } from "../../utils/shot-assembler";
import type { DeflickerMode } from "../../utils/video-finishing";
import { DirectorShotlistGenerator } from "../director-shotlist-generator";
import { PromptOptimizer } from "../prompt-optimizer";
import {
  AsyncSemaphore,
  GeminiBatchImageProvider,
} from "../providers/gemini-batch-image-provider";
import { ComfyImageProvider } from "../providers/comfy-image-provider";
import { ComfyVideoProvider } from "../providers/comfy-video-provider";
import { VisualQAGate } from "../visual-qa-gate";
import type { DecisionProvider } from "../providers/decision-provider";
import type { CanonicalLlmProviderTag, QaProviderChoice } from "../providers/llm-factory";

export interface DirectorOrchestratorOptions {
  outputDir?: string;
  movieId?: string;
  renderEngine?: "EEVEE" | "CYCLES";
  resolution?: string;
  upscale?: number;
  videoUpscale?: number;
  videoUpscaler?: VideoUpscalerEngine;
  upscaleStage?: "shot" | "final";
  lensPass?: LensPassPreset;
  exportPrevizVideo?: boolean;
  imageModel?: ImageModel;
  videoModel?: VideoModel;
  silentVideoModel?: VideoModel;
  silentVideoProvider?: VideoProvider;
  videoResolution?: VideoResolution;
  skipAmbient?: boolean;
  forceRender?: boolean;
  comfyUrl?: string;
  comfyFreeCache?: boolean;
  optimizePrompts?: boolean;
  interactive?: boolean;
  useTts?: boolean;
  useVc?: boolean;
  autoTrim?: boolean;
  minPriority?: "must" | "should" | "all";
  qaEnabled?: boolean;
  qaProvider?: QaProviderChoice;
  qaModel?: string;
  qaDecisionGate?: boolean;
  decisionProvider?: DecisionProvider;
  decisionProviderType?: "gemini" | "ollama";
  decisionModel?: string;
  stylePasses?: "auto" | 1 | 2 | 3;
  llmProviderName?: CanonicalLlmProviderTag;
  model?: string;
  thinkingProviderName?: CanonicalLlmProviderTag;
  thinkingModel?: string;
  thinkingLlmProvider?: LLMProvider;
  fastProviderName?: CanonicalLlmProviderTag;
  fastModel?: string;
  fastLlmProvider?: LLMProvider;
  batch?: boolean;
  batchMinSize?: number;
  batchPollIntervalMs?: number;
  seriesVaultDir?: string;
  disableSeriesVault?: boolean;
  ttsEngine?: "kokoro" | "gemini";
  ttsModel?: string;
  tableReadPath?: string;
  tagMode?: "auto" | "llm" | "heuristic" | "none";
  maxCostUsd?: number;
  ttsConcurrency?: number;
  geminiVoicesCatalog?: string;
  refreshGeminiVoices?: boolean;
  forceTts?: boolean;
  levelDialogue?: boolean;
  masterAudio?: boolean;
  targetLufs?: number;
  ceilingDbtp?: number;
  deflicker?: DeflickerMode;
  matchShots?: boolean;
  matchShotsStrength?: number;
  videoSignalQa?: boolean;
}

export interface BatchImageSetup {
  batchProvider: GeminiBatchImageProvider;
  trackedBatchProvider: ImageProvider;
  trackedRealTimeProvider: ImageProvider;
  realTimeProvider: ImageProvider;
}

export interface DirectorStageContext {
  options: DirectorOrchestratorOptions;
  llmProvider: LLMProvider;
  fastLlmProvider?: LLMProvider;
  imageProvider?: ImageProvider;
  audioProvider?: AudioProvider;
  videoProvider?: VideoProvider;
  silentVideoProvider?: VideoProvider;
  promptOptimizer: PromptOptimizer;
  shotAssembler: ShotAssembler;
  generator: DirectorShotlistGenerator;
  isOllamaFastLlm: boolean;
  runContext?: RunContext;
  characterBuffers: Map<string, Buffer>;
  characterProfileBuffers: Map<string, Buffer>;
  propBuffers: Map<string, Buffer>;
  initRunContext(movieId: string): RunContext;
  getOutputDir(movieId: string): string;
  getVaultDir(movieId: string, sequence?: DirectorSequence): string;
  createImageProvider(): ImageProvider;
  createBatchImageSetup(
    outDir: string,
    overrides?: {
      batch?: boolean;
      batchMinSize?: number;
      batchPollIntervalMs?: number;
    },
  ): BatchImageSetup | null;
  wrapPromptOptimizerForBatch(
    optimizer: PromptOptimizer,
    llmSemaphore: AsyncSemaphore,
  ): PromptOptimizer;
  wrapQaGateForBatch(
    qaGate: VisualQAGate | undefined,
    qaSemaphore: AsyncSemaphore,
  ): VisualQAGate | undefined;
  createUpscaler(): ComfyImageProvider;
  createVideoUpscaler(): ComfyVideoProvider;
  getOrCreateSilentVideoProvider(videoModel: VideoModel): VideoProvider;
  hasAudioStream(filePath: string): Promise<boolean>;
  extractVideoMidFrames(
    videoFilePath: string,
    durationSec: number,
    shotOutDir: string,
  ): Promise<Buffer[]>;
}
