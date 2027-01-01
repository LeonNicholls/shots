import path from "node:path";
import { RunContext } from "../governance/run-context";
import { resolveSeriesVaultPath } from "../utils/vault-manager";
import {
  TrackedImageProvider,
  TrackedLLMProvider,
} from "../governance/tracked-provider";
import type { CanonicalLlmProviderTag } from "./providers/llm-factory";
import { isOllamaCloudModel } from "./providers/ollama-client";

function detectLlmProviderName(
  provider: LLMProvider | undefined,
  explicitTag?: CanonicalLlmProviderTag,
  modelName?: string,
): CanonicalLlmProviderTag {
  if (explicitTag) return explicitTag;
  const dynamicName = (provider as any)?.getProviderName?.();
  if (
    dynamicName === "gemini-llm" ||
    dynamicName === "ollama-llm" ||
    dynamicName === "ollama-cloud"
  ) {
    return dynamicName;
  }
  const resolvedModel = modelName || (provider as any)?.getModel?.() || "";
  if (
    isOllamaCloudModel(resolvedModel) ||
    (provider as any)?.isCloudModel?.()
  ) {
    return "ollama-cloud";
  }
  if (
    provider &&
    !provider.apiKey &&
    typeof (provider as any)?.unload === "function"
  ) {
    return "ollama-llm";
  }
  return "gemini-llm";
}
import { OmniFlashProvider } from "../pipelines/blender3d/providers/omni-flash-provider";
import { VeoProvider } from "../pipelines/blender3d/providers/veo-provider";
import { DirectorSequence } from "../schemas/director-sequence";
import {
  DirectorQaReport,
  DirectorStatusReport,
} from "../schemas/director-tool-output";
import { RenderManifest } from "../schemas/render-manifest";
import {
  getImageModelId,
  ImageModel,
  isLocalImageModel,
  isOpenAIImageModel,
} from "../types/image-model";
import {
  AudioProvider,
  ImageProvider,
  LLMProvider,
  VideoProvider,
} from "../types/providers";
import {
  getGeminiOmniModelId,
  getVeoModelId,
  isGeminiOmniModel,
  isVeoModel,
  VideoModel,
  VideoResolution,
  VideoUpscalerEngine,
} from "../types/video-model";
import { ShotAssembler, LensPassPreset } from "../utils/shot-assembler";
import type { DeflickerMode } from "../utils/video-finishing";
import { DirectorShotlistGenerator } from "./director-shotlist-generator";
import {
  generateRenderPreviewHtml as runGenerateRenderPreviewHtml,
  generateShotList as runGenerateShotList,
  generateStoryboard as runGenerateStoryboard,
  generateStoryboardDetailed as runGenerateStoryboardDetailed,
  pruneMovieSequence as runPruneMovieSequence,
  pruneSequence as runPruneSequence,
  reconcileSequenceWithRenderMetadata as runReconcileSequenceWithRenderMetadata,
  renderFromBlender as runRenderFromBlender,
  setupBlenderScene as runSetupBlenderScene,
  StoryboardStageOptions,
  StoryboardStageResult,
} from "./director/blender-stage";
import {
  adjustDirectorCamera,
  AdjustCameraOptions,
  AdjustCameraResult,
} from "./director/camera-adjuster";
import {
  generateLocationRefs as runGenerateLocationRefs,
  GenerateLocationRefsOptions,
  GenerateLocationRefsResult,
} from "./director/location-refs";
import {
  assembleDirectorOutputs,
  AtomicAssembleResult,
  AtomicAudioResult,
  AtomicVideoResult,
  editMovie as runEditMovie,
  extractVideoMidFrames as runExtractVideoMidFrames,
  generateMotion as runGenerateMotion,
  generateMotionDetailed as runGenerateMotionDetailed,
  generateShotAudios,
  generateShotVideos,
  GenerateMotionOptions,
  MotionStageResult,
} from "./director/motion-audio-stage";
import { hasAudioStream as runHasAudioStream } from "./director/voice-utils";
import {
  generateDirectorSound,
  type GenerateSoundOptions,
  type GenerateSoundResult,
} from "./director/sound-stage";
import {
  runDirectorQa,
  type RunDirectorQaOptions,
} from "./director/qa-stage";
import {
  DirectorShotPatch,
  patchDirectorShot,
  PatchDirectorShotResult,
} from "./director/shot-patcher";
import { inspectDirectorRun } from "./director/status-inspector";
import {
  generateStyle as runGenerateStyle,
  GenerateStyleOptions,
} from "./director/style-stage";
import {
  BatchImageSetup,
  DirectorOrchestratorOptions,
  DirectorStageContext,
} from "./director/types";
import {
  collectExisting3DSetPropIds as runCollectExisting3DSetPropIds,
  generateDirectorAssets,
  GenerateAssetsOptions,
  GenerateAssetsResult,
} from "./director/vault-assets";
import { PromptOptimizer } from "./prompt-optimizer";
import { ComfyAudioProvider } from "./providers/comfy-audio-provider";
import { ComfyImageProvider } from "./providers/comfy-image-provider";
import { ComfyVideoProvider } from "./providers/comfy-video-provider";
import { FalVideoProvider } from "./providers/fal-video-provider";
import {
  AsyncSemaphore,
  GeminiBatchImageProvider,
} from "./providers/gemini-batch-image-provider";
import { GeminiImageProvider } from "./providers/gemini-image-provider";
import { RoughCutOptions, RoughCutResult } from "./rough-cut-editor";
import { VisualQAGate } from "./visual-qa-gate";
import { ComfyClient } from "../utils/comfy-client";
import {
  getComfyWorkflowState,
  recordComfyWorkflow,
} from "../utils/comfy-workflow-tracker";
import type { GeminiTagMode } from "../utils/gemini-tts-tagger";

export * from "./director/prompts";
export type { DirectorOrchestratorOptions } from "./director/types";
export type {
  AdjustCameraOptions,
  AdjustCameraResult,
} from "./director/camera-adjuster";
export type {
  DirectorShotPatch,
  PatchDirectorShotResult,
} from "./director/shot-patcher";
export type {
  GenerateSoundOptions,
  GenerateSoundResult,
} from "./director/sound-stage";
export type {
  GenerateAssetsOptions,
  GenerateAssetsResult,
} from "./director/vault-assets";
export type {
  GenerateLocationRefsOptions,
  GenerateLocationRefsResult,
} from "./director/location-refs";
export type { GenerateStyleOptions } from "./director/style-stage";
export type {
  StoryboardStageOptions,
  StoryboardStageResult,
} from "./director/blender-stage";
export type {
  AtomicAssembleResult,
  AtomicAudioResult,
  AtomicVideoResult,
  GenerateMotionOptions,
  MotionStageResult,
} from "./director/motion-audio-stage";

export class DirectorOrchestrator {
  private generator: DirectorShotlistGenerator;
  private shotAssembler: ShotAssembler;
  private silentVideoProvider?: VideoProvider;
  private promptOptimizer: PromptOptimizer;
  private readonly isOllamaFastLlm: boolean;
  private readonly effectiveFastLlm: LLMProvider;
  public runContext?: RunContext;

  // Pre-production asset caches (same pattern as orchestrator.ts)
  private characterBuffers: Map<string, Buffer> = new Map();
  private characterProfileBuffers: Map<string, Buffer> = new Map();
  private propBuffers: Map<string, Buffer> = new Map();

  constructor(
    private llmProvider: LLMProvider,
    private imageProvider?: ImageProvider,
    private audioProvider?: AudioProvider,
    private videoProvider?: VideoProvider,
    private options: DirectorOrchestratorOptions = {},
  ) {
    if (options.movieId) {
      this.initRunContext(options.movieId);
    }
    this.silentVideoProvider = options.silentVideoProvider;
    const llmModelName =
      options.model ||
      (llmProvider as any)?.getModel?.() ||
      process.env.GEMINI_MODEL ||
      "gemini-helium";
    const llmProviderName = detectLlmProviderName(
      llmProvider,
      options.llmProviderName,
      llmModelName,
    );
    const effectiveLlm = this.runContext
      ? new TrackedLLMProvider(
          llmProvider,
          this.runContext,
          llmProviderName,
          llmModelName,
        )
      : llmProvider;

    const thinkingProvider = options.thinkingLlmProvider || llmProvider;
    const thinkingModelName =
      options.thinkingModel ||
      (thinkingProvider as any)?.getModel?.() ||
      process.env.GEMINI_THINKING_MODEL ||
      options.model ||
      process.env.GEMINI_MODEL ||
      "gemini-4-neon";
    const thinkingProviderName = detectLlmProviderName(
      thinkingProvider,
      options.thinkingProviderName,
      thinkingModelName,
    );
    const effectiveThinkingLlm = this.runContext
      ? new TrackedLLMProvider(
          thinkingProvider,
          this.runContext,
          thinkingProviderName,
          thinkingModelName,
        )
      : thinkingProvider;

    const fastProvider = options.fastLlmProvider;
    const fastModelName =
      options.fastModel ||
      (fastProvider as any)?.getModel?.() ||
      process.env.GEMINI_FAST_MODEL ||
      "gemini-helium";
    const fastProviderType = fastProvider
      ? detectLlmProviderName(
          fastProvider,
          options.fastProviderName,
          fastModelName,
        )
      : llmProviderName;
    // Cloud Ollama runs remotely and must not acquire local RTX 4090 gpuSemaphore
    this.isOllamaFastLlm = fastProviderType === "ollama-llm";
    const effectiveFastLlm = fastProvider
      ? this.runContext
        ? new TrackedLLMProvider(
            fastProvider,
            this.runContext,
            fastProviderType,
            fastModelName,
          )
        : fastProvider
      : effectiveLlm;

    this.generator = new DirectorShotlistGenerator(
      effectiveLlm,
      effectiveThinkingLlm,
      options.decisionProvider,
    );
    this.effectiveFastLlm = effectiveFastLlm;
    this.shotAssembler = new ShotAssembler();
    this.promptOptimizer = new PromptOptimizer(effectiveFastLlm, {
      enabled: options.optimizePrompts !== false,
      ...(this.isOllamaFastLlm
        ? {
            onBeforeLlmCall: async () => {
              const comfyUrl = this.options.comfyUrl || process.env.COMFY_URL;
              if (!comfyUrl) return;
              const prev = getComfyWorkflowState(comfyUrl);
              if (!prev || prev.tag === "ollama-llm") return;
              const comfyClient = new ComfyClient({ baseUrl: comfyUrl });
              await comfyClient.reboot();
              recordComfyWorkflow(comfyUrl, "ollama-llm", true);
            },
          }
        : {}),
    });
    if (!this.audioProvider && options.comfyUrl) {
      this.audioProvider = new ComfyAudioProvider({
        url: options.comfyUrl,
        output_path: this.options.movieId
          ? this.getOutputDir(this.options.movieId)
          : "./output",
      });
    }
  }

  public initRunContext(movieId: string): RunContext {
    if (!this.runContext) {
      const movieDir = path.join(this.options.outputDir || "./output", movieId);
      this.runContext = new RunContext(movieDir, ".", this.options);
      this.runContext.initialize();
    }
    return this.runContext;
  }

  private getOutputDir(movieId: string): string {
    const base = this.options.outputDir || "./output";
    return path.join(base, movieId, "director");
  }

  private createImageProvider(): ImageProvider {
    const imageModel = this.options.imageModel || ImageModel.NANO_BANANA_3;
    const modelId = getImageModelId(imageModel);
    if (this.imageProvider) {
      if (
        this.runContext &&
        !(this.imageProvider instanceof TrackedImageProvider)
      ) {
        return new TrackedImageProvider(
          this.imageProvider,
          this.runContext,
          "custom-image",
          imageModel,
        );
      }
      return this.imageProvider;
    }
    let provider: ImageProvider;
    let providerName = "gemini-image";

    if (isLocalImageModel(imageModel)) {
      provider = new ComfyImageProvider({
        url:
          this.options.comfyUrl ||
          process.env.COMFY_URL ||
          "http://localhost:8188",
        output_path: path.join(
          this.options.outputDir || "./output",
          "comfy_assets",
        ),
        imageModel,
        refinePrompt: this.options.optimizePrompts !== false,
        freeCachePerPass: this.options.comfyFreeCache !== false,
      });
      providerName = "comfy-image";
    } else if (isOpenAIImageModel(imageModel)) {
      const openaiKey = process.env.OPENAI_API_KEY;
      if (!openaiKey)
        throw new Error("OPENAI_API_KEY is required for OpenAI image models.");
      provider = new OpenAIImageProvider(openaiKey, modelId);
      providerName = "openai-image";
    } else {
      const apiKey = process.env.GEMINI_API_KEY || "";
      provider = new GeminiImageProvider(apiKey, modelId);
      providerName = "gemini-image";
    }

    if (this.runContext) {
      return new TrackedImageProvider(
        provider,
        this.runContext,
        providerName,
        imageModel,
      );
    }
    return provider;
  }

  private createBatchImageSetup(
    outDir: string,
    overrides?: {
      batch?: boolean;
      batchMinSize?: number;
      batchPollIntervalMs?: number;
    },
  ): BatchImageSetup | null {
    const useBatch = overrides?.batch ?? this.options.batch ?? false;
    if (!useBatch) return null;

    const imageModel = this.options.imageModel || ImageModel.NANO_BANANA_3;
    if (isLocalImageModel(imageModel) || isOpenAIImageModel(imageModel)) {
      console.warn(
        `⚠️ [Batch] --batch only applies to Gemini Nano Banana image models (selected: ${imageModel}); falling back to standard execution.`,
      );
      return null;
    }

    if (
      this.imageProvider &&
      !(this.imageProvider instanceof GeminiBatchImageProvider) &&
      typeof (this.imageProvider as any).runWave !== "function"
    ) {
      return null;
    }

    const modelId = getImageModelId(imageModel);
    const apiKey = process.env.GEMINI_API_KEY || "";
    const batchMinSize =
      overrides?.batchMinSize ?? this.options.batchMinSize ?? 2;
    const pollIntervalMs =
      overrides?.batchPollIntervalMs ?? this.options.batchPollIntervalMs;

    const injectedBatchProvider =
      this.imageProvider instanceof GeminiBatchImageProvider ||
      typeof (this.imageProvider as any)?.runWave === "function"
        ? (this.imageProvider as GeminiBatchImageProvider)
        : null;
    const realTimeProvider: ImageProvider =
      (injectedBatchProvider as any)?.getRealTimeProvider?.() ||
      new GeminiImageProvider(apiKey, modelId);
    const batchProvider =
      injectedBatchProvider ||
      new GeminiBatchImageProvider(apiKey, modelId, {
        workDir: path.join(outDir, "batch_jobs"),
        batchMinSize,
        pollIntervalMs,
        realTimeProvider: realTimeProvider as GeminiImageProvider,
      });

    const trackedBatchProvider: ImageProvider = this.runContext
      ? new TrackedImageProvider(
          batchProvider,
          this.runContext,
          "gemini-image-batch",
          imageModel,
          true,
        )
      : batchProvider;

    const trackedRealTimeProvider: ImageProvider = this.runContext
      ? new TrackedImageProvider(
          realTimeProvider,
          this.runContext,
          "gemini-image",
          imageModel,
        )
      : realTimeProvider;

    return {
      batchProvider,
      trackedBatchProvider,
      trackedRealTimeProvider,
      realTimeProvider,
    };
  }

  private wrapPromptOptimizerForBatch(
    optimizer: PromptOptimizer,
    llmSemaphore: AsyncSemaphore,
  ): PromptOptimizer {
    const proxy = Object.create(optimizer) as PromptOptimizer;
    proxy.optimizeImagePrompt = ((...args: any[]) =>
      llmSemaphore.run(() =>
        (optimizer.optimizeImagePrompt as any).apply(optimizer, args),
      )) as typeof optimizer.optimizeImagePrompt;
    if (typeof (optimizer as any).matchRelevantPropsWithLLM === "function") {
      (proxy as any).matchRelevantPropsWithLLM = (...args: any[]) =>
        llmSemaphore.run(() =>
          (optimizer as any).matchRelevantPropsWithLLM.apply(optimizer, args),
        );
    }
    return proxy;
  }

  private wrapQaGateForBatch(
    qaGate: VisualQAGate | undefined,
    qaSemaphore: AsyncSemaphore,
  ): VisualQAGate | undefined {
    if (!qaGate) return undefined;
    const proxy = Object.create(qaGate) as VisualQAGate;
    proxy.inspectCharacterReplacement = ((...args: any[]) =>
      qaSemaphore.run(() =>
        (qaGate.inspectCharacterReplacement as any).apply(qaGate, args),
      )) as typeof qaGate.inspectCharacterReplacement;
    proxy.inspectFinalShot = ((...args: any[]) =>
      qaSemaphore.run(() =>
        (qaGate.inspectFinalShot as any).apply(qaGate, args),
      )) as typeof qaGate.inspectFinalShot;
    return proxy;
  }

  private createUpscaler(): ComfyImageProvider {
    return new ComfyImageProvider({
      url:
        this.options.comfyUrl ||
        process.env.COMFY_URL ||
        "http://localhost:8188",
      output_path: path.join(
        this.options.outputDir || "./output",
        "comfy_assets",
      ),
      freeCachePerPass: this.options.comfyFreeCache !== false,
    });
  }

  private createVideoUpscaler(): ComfyVideoProvider {
    return new ComfyVideoProvider({
      url:
        this.options.comfyUrl ||
        process.env.COMFY_URL ||
        "http://localhost:8188",
      output_path: path.join(
        this.options.outputDir || "./output",
        "comfy_assets",
      ),
      ...(this.options.videoUpscaler
        ? { videoUpscaler: this.options.videoUpscaler }
        : {}),
    });
  }

  private getOrCreateSilentVideoProvider(
    videoModel: VideoModel,
  ): VideoProvider {
    if (this.silentVideoProvider) {
      return this.silentVideoProvider;
    }
    const apiKey = process.env.GEMINI_API_KEY || "";
    const resolution = this.options.videoResolution || VideoResolution.RES_720P;
    const outputDir = this.options.outputDir || "./output";
    const comfyUrl =
      this.options.comfyUrl || process.env.COMFY_URL || "http://localhost:8188";

    if (isVeoModel(videoModel)) {
      this.silentVideoProvider = new VeoProvider(
        apiKey,
        getVeoModelId(videoModel),
        resolution,
      );
    } else if (isGeminiOmniModel(videoModel)) {
      this.silentVideoProvider = new OmniFlashProvider(
        apiKey,
        getGeminiOmniModelId(videoModel),
        resolution,
      );
    } else if (videoModel === VideoModel.SEEDANCE_2_0) {
      this.silentVideoProvider = new FalVideoProvider({
        output_path: path.join(outputDir, "fal_assets"),
      });
    } else {
      this.silentVideoProvider = new ComfyVideoProvider({
        url: comfyUrl,
        output_path: path.join(outputDir, "comfy_assets"),
        videoModel,
      });
    }
    return this.silentVideoProvider;
  }

  private buildStageContext(): DirectorStageContext {
    const self = this;
    return {
      options: this.options,
      llmProvider: this.llmProvider,
      fastLlmProvider: this.effectiveFastLlm,
      imageProvider: this.imageProvider,
      audioProvider: this.audioProvider,
      videoProvider: this.videoProvider,
      get silentVideoProvider() {
        return self.silentVideoProvider;
      },
      promptOptimizer: this.promptOptimizer,
      shotAssembler: this.shotAssembler,
      generator: this.generator,
      isOllamaFastLlm: this.isOllamaFastLlm,
      get runContext() {
        return self.runContext;
      },
      characterBuffers: this.characterBuffers,
      characterProfileBuffers: this.characterProfileBuffers,
      propBuffers: this.propBuffers,
      initRunContext: (movieId) => this.initRunContext(movieId),
      getOutputDir: (movieId) => this.getOutputDir(movieId),
      getVaultDir: (movieId, sequence) =>
        resolveSeriesVaultPath(this.options.outputDir || "./output", movieId, {
          seriesVaultDir: this.options.seriesVaultDir,
          disableSeriesVault: this.options.disableSeriesVault,
          seriesId: sequence?.metadata?.series?.series_id,
        }),
      createImageProvider: () => this.createImageProvider(),
      createBatchImageSetup: (outDir, overrides) =>
        this.createBatchImageSetup(outDir, overrides),
      wrapPromptOptimizerForBatch: (opt, sem) =>
        this.wrapPromptOptimizerForBatch(opt, sem),
      wrapQaGateForBatch: (qa, sem) => this.wrapQaGateForBatch(qa, sem),
      createUpscaler: () => this.createUpscaler(),
      createVideoUpscaler: () => this.createVideoUpscaler(),
      getOrCreateSilentVideoProvider: (m) =>
        this.getOrCreateSilentVideoProvider(m),
      hasAudioStream: (filePath) => (this as any).hasAudioStream(filePath),
      extractVideoMidFrames: (videoFilePath, durationSec, shotOutDir) =>
        (this as any).extractVideoMidFrames(
          videoFilePath,
          durationSec,
          shotOutDir,
        ),
    };
  }

  private async hasAudioStream(filePath: string): Promise<boolean> {
    return runHasAudioStream(filePath);
  }

  private async extractVideoMidFrames(
    videoFilePath: string,
    durationSec: number,
    shotOutDir: string,
  ): Promise<Buffer[]> {
    return runExtractVideoMidFrames(videoFilePath, durationSec, shotOutDir);
  }

  // --- Existing Pipeline Facade Methods ---

  private async collectExisting3DSetPropIds(
    sequence: DirectorSequence,
    manifest?: RenderManifest,
  ): Promise<Set<string>> {
    return runCollectExisting3DSetPropIds(
      this.buildStageContext(),
      sequence,
      manifest,
    );
  }

  async generateAssets(
    sequence: DirectorSequence,
    options?: GenerateAssetsOptions,
  ): Promise<GenerateAssetsResult> {
    return generateDirectorAssets(this.buildStageContext(), sequence, options);
  }

  async generateShotList(
    scriptPath: string,
    options?: {
      movieId?: string;
      title?: string;
      globalStyle?: string;
      cinematographyLock?: string;
      blendPath?: string;
      setZoneIds?: string[];
      setPropIds?: string[];
      maxShotDurationSec?: number;
    },
  ): Promise<DirectorSequence> {
    return runGenerateShotList(this.buildStageContext(), scriptPath, options);
  }

  async setupBlenderScene(
    blendPath: string | undefined,
    sequence: DirectorSequence,
    options?: {
      saveAs?: string;
      skipPreviewRenders?: boolean;
      previewResolution?: string;
      render?: boolean;
      renderEngine?: "EEVEE" | "CYCLES";
      renderResolution?: string;
      forceRender?: boolean;
      setId?: string;
    },
  ): Promise<string> {
    return runSetupBlenderScene(
      this.buildStageContext(),
      blendPath,
      sequence,
      options,
    );
  }

  async renderFromBlender(
    blendPath: string | undefined,
    sequence: DirectorSequence,
    options?: { shotId?: string; setId?: string; exportPrevizVideo?: boolean },
  ): Promise<RenderManifest> {
    return runRenderFromBlender(
      this.buildStageContext(),
      blendPath,
      sequence,
      options,
    );
  }

  async generateRenderPreviewHtml(
    sequence: DirectorSequence,
    manifest: RenderManifest,
    outDirOverride?: string,
  ): Promise<string> {
    return runGenerateRenderPreviewHtml(
      this.buildStageContext(),
      sequence,
      manifest,
      outDirOverride,
    );
  }

  async reconcileSequenceWithRenderMetadata(
    sequence: DirectorSequence,
    manifest: RenderManifest,
    outDirOverride?: string,
  ): Promise<number> {
    return runReconcileSequenceWithRenderMetadata(
      this.buildStageContext(),
      sequence,
      manifest,
      outDirOverride,
    );
  }

  pruneSequence(
    sequence: DirectorSequence,
    manifest?: RenderManifest,
    options?: { minPriority?: "must" | "should" | "all" },
  ): {
    sequence: DirectorSequence;
    manifest?: RenderManifest;
    removedShotIds: string[];
  } {
    return runPruneSequence(
      this.buildStageContext(),
      sequence,
      manifest,
      options,
    );
  }

  async pruneMovieSequence(
    movieId: string,
    options?: { minPriority?: "must" | "should" | "all" },
  ): Promise<{ keptCount: number; removedShotIds: string[] }> {
    return runPruneMovieSequence(this.buildStageContext(), movieId, options);
  }

  async generateStoryboard(
    sequence: DirectorSequence,
    manifest: RenderManifest,
    options?: StoryboardStageOptions,
  ): Promise<string> {
    return runGenerateStoryboard(
      this.buildStageContext(),
      sequence,
      manifest,
      options,
    );
  }

  async generateStoryboardDetailed(
    sequence: DirectorSequence,
    manifest: RenderManifest,
    options?: StoryboardStageOptions,
  ): Promise<StoryboardStageResult> {
    return runGenerateStoryboardDetailed(
      this.buildStageContext(),
      sequence,
      manifest,
      options,
    );
  }

  async generateStyle(
    sequence: DirectorSequence,
    manifest: RenderManifest,
    options?: GenerateStyleOptions,
  ): Promise<void> {
    return runGenerateStyle(
      this.buildStageContext(),
      sequence,
      manifest,
      options,
    );
  }

  async generateMotion(
    sequence: DirectorSequence,
    manifest: RenderManifest,
    options?: GenerateMotionOptions,
  ): Promise<string> {
    return runGenerateMotion(
      this.buildStageContext(),
      sequence,
      manifest,
      options,
    );
  }

  async generateMotionDetailed(
    sequence: DirectorSequence,
    manifest: RenderManifest,
    options?: GenerateMotionOptions,
  ): Promise<MotionStageResult> {
    return runGenerateMotionDetailed(
      this.buildStageContext(),
      sequence,
      manifest,
      options,
    );
  }

  async editMovie(
    sequence: DirectorSequence,
    manifest?: RenderManifest,
    options: RoughCutOptions = {},
  ): Promise<RoughCutResult> {
    return runEditMovie(this.buildStageContext(), sequence, manifest, options);
  }

  // --- Atomic Inspection, Mutation & Sub-Stage Methods ---

  async inspectStatus(options: {
    movieId: string;
    shotId?: string;
  }): Promise<DirectorStatusReport> {
    return inspectDirectorRun({
      outputDir: this.options.outputDir || "./output",
      movieId: options.movieId,
      shotId: options.shotId,
      seriesVaultDir: this.options.seriesVaultDir,
      disableSeriesVault: this.options.disableSeriesVault,
    });
  }

  async patchShot(options: {
    movieId: string;
    shotId: string;
    patch: DirectorShotPatch;
  }): Promise<PatchDirectorShotResult> {
    return patchDirectorShot({
      outputDir: this.options.outputDir || "./output",
      movieId: options.movieId,
      shotId: options.shotId,
      patch: options.patch,
    });
  }

  async adjustCamera(
    options: Omit<AdjustCameraOptions, "outputDir">,
  ): Promise<AdjustCameraResult> {
    return adjustDirectorCamera(
      {
        ...options,
        outputDir: this.options.outputDir || "./output",
      },
      async (blendPath, sequence, renderOpts) => {
        const prevForce = this.options.forceRender;
        const prevEngine = this.options.renderEngine;
        const prevRes = this.options.resolution;
        try {
          this.options.forceRender = renderOpts.forceRender;
          if (options.renderEngine)
            this.options.renderEngine = options.renderEngine;
          if (options.resolution) this.options.resolution = options.resolution;
          await this.renderFromBlender(blendPath, sequence, {
            shotId: renderOpts.shotId,
          });
        } finally {
          this.options.forceRender = prevForce;
          this.options.renderEngine = prevEngine;
          this.options.resolution = prevRes;
        }
      },
    );
  }

  async generateLocationRefs(
    sequence: DirectorSequence,
    manifest: RenderManifest,
    options?: GenerateLocationRefsOptions,
  ): Promise<GenerateLocationRefsResult> {
    return runGenerateLocationRefs(
      this.buildStageContext(),
      sequence,
      manifest,
      {
        persistManifest: true,
        ...options,
      },
    );
  }

  async generateVideoOnly(
    sequence: DirectorSequence,
    manifest: RenderManifest,
    options?: {
      shotId?: string;
      videoUpscale?: number;
      upscale?: number;
      videoUpscaler?: VideoUpscalerEngine;
      upscaleStage?: "shot" | "final";
      previzVideo?: boolean;
      tagMode?: GeminiTagMode;
      tableReadPath?: string;
    },
  ): Promise<AtomicVideoResult> {
    return generateShotVideos(
      this.buildStageContext(),
      sequence,
      manifest,
      options,
    );
  }

  async generateAudioOnly(
    sequence: DirectorSequence,
    manifest: RenderManifest,
    options?: { shotId?: string },
  ): Promise<AtomicAudioResult> {
    return generateShotAudios(
      this.buildStageContext(),
      sequence,
      manifest,
      options,
    );
  }

  async generateSound(
    sequence: DirectorSequence,
    manifest: RenderManifest,
    options?: GenerateSoundOptions,
  ): Promise<GenerateSoundResult> {
    return generateDirectorSound(
      this.buildStageContext(),
      sequence,
      manifest,
      options,
    );
  }

  async assembleOutputs(
    sequence: DirectorSequence,
    manifest: RenderManifest,
    options?: {
      shotId?: string;
      assembleMovie?: boolean;
      skipAmbient?: boolean;
      skipSfx?: boolean;
      skipMusic?: boolean;
      skipRoomTone?: boolean;
      musicVolume?: number;
      duckMusic?: boolean;
      lensPass?: LensPassPreset;
      finalUpscale?: number;
      videoUpscaler?: VideoUpscalerEngine;
      upscaleStage?: "shot" | "final";
      autoTrim?: boolean;
      levelDialogue?: boolean;
      masterAudio?: boolean;
      targetLufs?: number;
      ceilingDbtp?: number;
      deflicker?: DeflickerMode;
      matchShots?: boolean;
      matchShotsStrength?: number;
    },
  ): Promise<AtomicAssembleResult> {
    return assembleDirectorOutputs(
      this.buildStageContext(),
      sequence,
      manifest,
      options,
    );
  }

  async runQa(
    options: Omit<RunDirectorQaOptions, "outputDir">,
  ): Promise<DirectorQaReport> {
    return runDirectorQa({
      ...options,
      outputDir: this.options.outputDir || "./output",
    });
  }
}
