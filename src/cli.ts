import { Command } from "commander";
import { Orchestrator } from "./pipeline/orchestrator";
import { GeminiLLMProvider } from "./pipeline/providers/gemini-llm-provider";
import { OllamaLLMProvider } from "./pipeline/providers/ollama-llm-provider";
import { resolveDirectorLlmBundle } from "./pipeline/providers/llm-factory";
import { GeminiImageProvider } from "./pipeline/providers/gemini-image-provider";
import { OpenAIImageProvider } from "./pipeline/providers/openai-image-provider";
import { ComfyImageProvider } from "./pipeline/providers/comfy-image-provider";
import { ComfyAudioProvider } from "./pipeline/providers/comfy-audio-provider";
import { ComfyVideoProvider } from "./pipeline/providers/comfy-video-provider";
import { VeoProvider } from "./pipelines/blender3d/providers/veo-provider";
import { OmniFlashProvider } from "./pipelines/blender3d/providers/omni-flash-provider";
import { FalVideoProvider } from "./pipeline/providers/fal-video-provider";
import {
  VideoModel,
  VideoResolution,
  VideoUpscalerEngine,
  VALID_VIDEO_UPSCALERS,
  isValidVideoUpscaler,
  resolveVideoUpscaleConfig,
  isVeoModel,
  getVeoModelId,
  isGeminiOmniModel,
  getGeminiOmniModelId,
  validateModelResolution,
} from "./types/video-model";
import {
  ImageModel,
  isOpenAIImageModel,
  isLocalImageModel,
  getImageModelId,
  validateImageModel,
  validateImageModelResolution,
} from "./types/image-model";
import {
  LensPassPreset,
  VALID_LENS_PASS_PRESETS,
  isValidLensPassPreset,
} from "./utils/shot-assembler";
import {
  VALID_DEFLICKER_MODES,
  isValidDeflickerMode,
  type DeflickerMode,
} from "./utils/video-finishing";
import {
  DEFAULT_MUSIC_MODEL,
  DEFAULT_SFX_MODEL,
  VALID_MUSIC_MODELS,
  VALID_SFX_MODELS,
  isValidMusicModel,
  isValidSfxModel,
  type MusicModel,
  type SfxModel,
} from "./types/audio-model";
import { VideoType, parseVideoType } from "./types/video-type";
import { LLMProvider, VideoProvider } from "./types/providers";
import fs from "node:fs/promises";
import path from "node:path";
import "dotenv/config";

import { RunContext } from "./governance/run-context";
import {
  TrackedLLMProvider,
  TrackedImageProvider,
  TrackedVideoProvider,
} from "./governance/tracked-provider";
import { estimateProduction, writeEstimate } from "./governance/cost-estimator";
import { generateRollup } from "./governance/cost-rollup";
import { exportPrompts } from "./commands/export-prompts";
import { importManual } from "./commands/import-manual";
import { directorExportPrompts } from "./commands/director-export-prompts";
import { directorImportManual } from "./commands/director-import-manual";
import { DirectorOrchestrator } from "./pipeline/director-orchestrator";
import { collectStyleQaSummary } from "./pipeline/director/style-stage";
import { DirectorSequenceSchema } from "./schemas/director-sequence";
import { DirectorCommandResultSchema } from "./schemas/director-tool-output";
import {
  RenderManifestSchema,
  type RenderManifest,
} from "./schemas/render-manifest";
import { buildEDL, exportOTIO, exportFCPXML } from "./utils/edl-builder";
import fsSync from "node:fs";

function safeExit(code: number): void {
  if (process.env.NODE_ENV !== "test" && process.env.VITEST !== "true") {
    process.exit(code);
  }
}

function createFastLlmProvider(
  apiKey: string,
  opts?: { fastModel?: string; optimizerProvider?: string },
): { provider: LLMProvider; model: string } {
  const providerType = (
    opts?.optimizerProvider ||
    process.env.PROMPT_OPTIMIZER_PROVIDER ||
    "gemini"
  )
    .trim()
    .toLowerCase();
  if (providerType === "ollama") {
    const model =
      opts?.fastModel || process.env.OLLAMA_LLM_MODEL || "qwen4:35b-a3b-q4_K_M";
    return { provider: new OllamaLLMProvider(model), model };
  }
  const model =
    opts?.fastModel || process.env.GEMINI_FAST_MODEL || "gemini-helium";
  return { provider: new GeminiLLMProvider(apiKey, model), model };
}

function buildDirectorVideoProvider(
  apiKey: string,
  model: VideoModel,
  videoResolution: VideoResolution,
  outputBase: string,
  comfyUrl?: string,
): VideoProvider {
  if (isVeoModel(model)) {
    return new VeoProvider(apiKey, getVeoModelId(model), videoResolution);
  }
  if (isGeminiOmniModel(model)) {
    return new OmniFlashProvider(
      apiKey,
      getGeminiOmniModelId(model),
      videoResolution,
    );
  }
  if (model === VideoModel.SEEDANCE_2_0) {
    return new FalVideoProvider({
      output_path: path.join(outputBase, "fal_assets"),
    });
  }
  return new ComfyVideoProvider({
    url: comfyUrl || process.env.COMFY_URL || "http://localhost:8188",
    output_path: path.join(outputBase, "comfy_assets"),
    videoModel: model,
  });
}

async function loadDirectorSequenceAndManifest(
  outputBase: string,
  movieId: string,
) {
  const dirPath = path.join(outputBase, movieId, "director");
  const sequence = DirectorSequenceSchema.parse(
    JSON.parse(
      await fs.readFile(path.join(dirPath, "director_sequence.json"), "utf-8"),
    ),
  );
  const manifest = RenderManifestSchema.parse(
    JSON.parse(
      await fs.readFile(path.join(dirPath, "render_manifest.json"), "utf-8"),
    ),
  );
  return { dirPath, sequence, manifest };
}

async function runDirectorCliAction(
  commandName: string,
  movieIdHint: string,
  useJson: boolean,
  fn: () => Promise<{
    movieId?: string;
    ok?: boolean;
    data?: Record<string, unknown>;
    warnings?: string[];
    failed_shots?: Array<{ shot_id: string; phase: string; error: string }>;
    humanSuccessMessage?: string;
  }>,
): Promise<void> {
  const origLog = console.log;
  const origInfo = console.info;
  if (useJson) {
    console.log = (...args: unknown[]) => console.error(...args);
    console.info = (...args: unknown[]) => console.error(...args);
  }
  try {
    const out = await fn();
    const ok = out.ok !== false;
    const movieId = out.movieId || movieIdHint || "unknown";
    if (useJson) {
      const payload = DirectorCommandResultSchema.parse({
        ok,
        command: commandName,
        movie_id: movieId,
        data: out.data,
        warnings: out.warnings,
        failed_shots: out.failed_shots,
      });
      process.stdout.write(JSON.stringify(payload, null, 2) + "\n");
    } else if (out.humanSuccessMessage) {
      origLog(out.humanSuccessMessage);
    }
    if (!ok) {
      safeExit(1);
      return;
    }
  } catch (e) {
    const errMsg = (e as Error).message || String(e);
    if (useJson) {
      const payload = DirectorCommandResultSchema.parse({
        ok: false,
        command: commandName,
        movie_id: movieIdHint || "unknown",
        error: errMsg,
      });
      process.stdout.write(JSON.stringify(payload, null, 2) + "\n");
    } else {
      console.error(`❌ Director ${commandName} failed: ${errMsg}`);
    }
    safeExit(1);
    return;
  } finally {
    console.log = origLog;
    console.info = origInfo;
  }
  safeExit(0);
}

function parseVideoUpscaleCliOptions(
  options: { videoUpscale?: number; upscale?: number; videoUpscaler?: string },
  allowUpscaleAlias: boolean,
): { videoUpscale?: number; videoUpscaler?: VideoUpscalerEngine } {
  let explicitEngine: VideoUpscalerEngine | undefined;
  if (options.videoUpscaler !== undefined) {
    const raw = String(options.videoUpscaler).trim().toLowerCase();
    if (!isValidVideoUpscaler(raw)) {
      throw new Error(
        `Invalid --video-upscaler "${options.videoUpscaler}". Valid engines: ${VALID_VIDEO_UPSCALERS.join(", ")}`,
      );
    }
    explicitEngine = raw;
  }
  const resolved = resolveVideoUpscaleConfig({
    videoUpscale: options.videoUpscale,
    upscale: allowUpscaleAlias ? options.upscale : undefined,
    videoUpscaler: explicitEngine,
  });
  return {
    videoUpscale: resolved.scale,
    videoUpscaler: explicitEngine,
  };
}

const program = new Command();

program
  .name("shots")
  .description("Shots – Local Cinematic Studio")
  .version("1.0.0");

program
  .command("generate")
  .description("Generate a cinematic video from a screenplay markdown file")
  .requiredOption(
    "-i, --input <script.nss.md>",
    "Path to the screenplay NSS file (.nss.md)",
  )
  .option(
    "-m, --metadata <file.json>",
    "Path to the optional metadata JSON file",
  )
  .option(
    "-o, --output <dir>",
    "Output directory for the generated video",
    "./output",
  )
  .option(
    "--model <name>",
    "Gemini model to use for workhorse reasoning and prompt optimization",
    process.env.GEMINI_MODEL || "gemini-helium",
  )
  .option(
    "--thinking-model <name>",
    "Gemini model to use for high-level planning and thinking tasks",
    process.env.GEMINI_THINKING_MODEL ||
      process.env.GEMINI_MODEL ||
      "gemini-4-neon",
  )
  .option(
    "--fast-model <name>",
    "Fast/low-cost model for per-shot prompt optimization and prop matching",
  )
  .option(
    "--optimizer-provider <provider>",
    "Prompt optimizer provider: gemini (default) or ollama (local qwen4:35b-a3b-q4_K_M)",
    process.env.PROMPT_OPTIMIZER_PROVIDER || "gemini",
  )
  .option("--comfy-url <url>", "ComfyUI URL", "http://localhost:8188")
  .option(
    "--images-only",
    "Only generate shot base-frames (storyboard mode)",
    false,
  )
  .option(
    "--blocking-only",
    "Only generate blocking diagrams for each shot",
    false,
  )
  .option(
    "--locations-only",
    "Only generate location master shots and views",
    false,
  )
  .option(
    "--palette <string>",
    'Global color grading palette or visual style (e.g., "#353C58, #B8BECA, Muted earth tones")',
    "Cinematic",
  )
  .option(
    "--resolution <res>",
    "Image resolution (512, 1K, 2K, 4K; 512 supported by nano-banana-2, flux-2-dev, and qwen-image-2.1; qwen-image-2.1 supports up to 2K; nano-banana-2-lite supports 1K only)",
    "1K",
  )
  .option(
    "--upscale <scale>",
    "Upscale factor for generated images using local ComfyUI RTX Super Resolution (e.g., 2 for 2x)",
    (val) => parseFloat(val),
  )
  .option(
    "--video-upscale <scale>",
    "Upscale factor for generated videos using ComfyUI (rtx: e.g. 2 for 2x; relayvsr: fixed 4x, <=15s per pass with auto-chunking)",
    (val) => parseFloat(val),
  )
  .option(
    "--video-upscaler <engine>",
    `Video upscaler engine: ${VALID_VIDEO_UPSCALERS.join(" or ")} (default: rtx)`,
  )
  .option(
    "--storyboard",
    "Generate a static video storyboard from Blender images",
    false,
  )
  .option(
    "--mode <type>",
    "Execution mode to override default pipeline (e.g., storyboard)",
    "",
  )
  .option(
    "--skip-blocking",
    "Skip including top-down blocking diagrams in image generation prompts",
    false,
  )
  .option(
    "--contextual",
    "Use shared LLM context for consistent multi-shot scene generation (Cloud Mode)",
    false,
  )
  .option(
    "--blocking-mode <mode>",
    "Blocking mode: 2d, 3d, manual-3d, shot-per-file (scene-per-shot isolated .blend files with library overrides)",
    "2d",
  )
  .option(
    "--shot-pipeline <pipeline>",
    "Shot pipeline: comfy, gemini-veo",
    "comfy",
  )
  .option(
    "--phases <list>",
    "Comma-separated list of phases to run: parse,direct,editor,block,render,style,motion",
  )
  .option(
    "--image-model <model>",
    "Image generation model: nano-banana-3 or gemini-nano-banana-3 (default, Gemini Nano Banana 3), nano-banana-2.1 or gemini-nano-banana-2.1 (Gemini Nano Banana 2.1), nano-banana-2 (Gemini 3.1 Flash Image), nano-banana-pro or gemini-3-pro-image (Gemini Pro), nano-banana-2-lite or gemini-3.1-flash-lite-image (Gemini Lite), flux-2-dev (local ComfyUI), qwen-image-2.1 (local ComfyUI), openai-gpt-image-2 (OpenAI)",
    "nano-banana-3",
  )
  .option("--veo-model <id>", "Veo model ID for video generation", "veo-3.1")
  .option("--seed <number>", "Seed for deterministic generation", (val) =>
    parseInt(val, 10),
  )
  .option(
    "--variations <number>",
    "Number of image variations to generate per shot",
    (val) => parseInt(val, 10),
    1,
  )
  .option(
    "--video-model <model>",
    "Video generation model: ltx-2.3 (local ComfyUI), ltx-2.5 (local ComfyUI), minimax-h3 (local ComfyUI), veo-3.1-lite, veo-3.1-fast, veo-3.1 (cloud Gemini API), gemini-omni-1.2-flash (cloud Gemini Interactions API), gemini-omni-1.2-flash (cloud Gemini Interactions API), gemini-omni-flash-preview (cloud Gemini Interactions API), seedance-2.0 (cloud fal.ai)",
    "ltx-2.3",
  )
  .option(
    "--video-resolution <res>",
    "Video output resolution: 360p, 720p, 1080p, 1440p, 4k (default: 720p). LTX 2.3 and Omni Flash Preview only support 720p; MiniMax-H3 and Veo 3.1 Lite support 720p/1080p; Gemini Omni 1.1/1.2 Flash support 360p/720p/1080p/4k; LTX 2.5 supports 720p/1080p/1440p/4k.",
    "720p",
  )
  .option(
    "--mannequin-edit",
    "Use mannequin edit pipeline mode instead of full generation",
    false,
  )
  .option(
    "--skip-ambient",
    "Skip generating ambient audio tracks for shots",
    false,
  )
  .option(
    "--render-engine <engine>",
    "Blender render engine: EEVEE, CYCLES",
    "EEVEE",
  )
  .option(
    "--movie-id <id>",
    "ID of an existing movie production directory to resume",
  )
  .option(
    "--new-movie-id",
    "Force starting a new movie production with an auto-generated UUID instead of auto-resuming",
    false,
  )
  .option(
    "--video-type <type>",
    "Video content type: movie (default), micro-drama",
    "movie",
  )
  .option(
    "--estimate",
    "Estimate and display cloud spend before running pipeline",
    false,
  )
  .option(
    "--budget-cap <number>",
    "Maximum cloud spend limit in dollars",
    (val) => parseFloat(val),
  )
  .option("--budget-mode <mode>", "Enforcement: observe, warn, cap", "observe")
  .option(
    "--force-render",
    "Force re-rendering of Blender shots bypassing render cache",
    false,
  )
  .option(
    "--unattended",
    "Run in headless unattended mode (disables storyboard approval pauses)",
    false,
  )
  .option(
    "--no-optimize-prompts",
    "Disable Gemini 3.7 prompt optimization for target generative models (enabled by default)",
  )
  .action(async (options) => {
    // Validate video type
    let videoType: VideoType;
    try {
      videoType = parseVideoType(options.videoType);
    } catch (e) {
      console.error(`❌ Error: ${(e as Error).message}`);
      safeExit(1);
      return;
    }

    if (options.input.endsWith(".fountain")) {
      console.error(
        "❌ Error: Legacy .fountain screenplay files are no longer supported. Please migrate to the extended NoosphereScreenplay (.nss.md) format.",
      );
      safeExit(1);
      return;
    }

    console.log(`🚀 Starting production for: ${options.input}`);
    if (options.metadata) {
      console.log(`📋 Using metadata from: ${options.metadata}`);
    }
    console.log(`📁 Output directory: ${options.output}`);
    if (options.imagesOnly) {
      console.log("🖼  Storyboard Mode: Only generating images.");
    }
    if (options.blockingOnly) {
      console.log("📐 Blocking Mode: Only generating blocking diagrams.");
    }
    if (options.locationsOnly) {
      console.log("📍 Location Mode: Only generating location environments.");
    }
    if (options.contextual) {
      console.log("🌐 Contextual Mode: Using shared LLM context for scenes.");
    }
    if (options.mode === "storyboard") {
      options.storyboard = true;
    }
    if (options.storyboard) {
      console.log(
        "🎞  Storyboard Video Mode: Generating static video from Blender images.",
      );
      if (options.output === "./output") {
        options.output = "./output/storyboards";
        console.log(`📁 Redirecting storyboard output to: ${options.output}`);
      }
    }

    // 3D Mode Flags
    if (
      options.blockingMode === "3d" ||
      options.blockingMode === "manual-3d" ||
      options.blockingMode === "shot-per-file"
    ) {
      console.log(
        `🏗  3D Mode enabled (${options.blockingMode}): Using Blender for blocking.`,
      );
    }
    if (options.shotPipeline === "gemini-veo") {
      console.log("🎬 Shot Pipeline: Using Gemini/Veo.");
    }

    // Validate video model and resolution combination
    const videoModel = options.videoModel as VideoModel;
    const videoResolution = options.videoResolution as VideoResolution;
    let videoUpscaleConfig: {
      videoUpscale?: number;
      videoUpscaler?: VideoUpscalerEngine;
    };
    try {
      validateModelResolution(videoModel, videoResolution);
      videoUpscaleConfig = parseVideoUpscaleCliOptions(options, false);
    } catch (error) {
      console.error(`❌ ${error instanceof Error ? error.message : error}`);
      safeExit(1);
      return;
    }
    if (isVeoModel(videoModel)) {
      console.log(
        `🎥 Video Model: ${videoModel} (${getVeoModelId(videoModel)}, ${videoResolution})`,
      );
    } else if (isGeminiOmniModel(videoModel)) {
      console.log(
        `🎥 Video Model: ${videoModel} (Gemini Interactions API, ${videoResolution})`,
      );
    } else if (videoModel === VideoModel.SEEDANCE_2_0) {
      console.log(
        `🎥 Video Model: ${videoModel} (fal.ai Cloud, ${videoResolution})`,
      );
    } else {
      console.log(
        `🎥 Video Model: ${videoModel} (local ComfyUI, ${videoResolution})`,
      );
    }

    // Validate image model and resolution combination
    let imageModel: ImageModel;
    try {
      imageModel = validateImageModel(options.imageModel);
    } catch (error) {
      console.error(`❌ ${error instanceof Error ? error.message : error}`);
      safeExit(1);
      return;
    }
    let imageResolution: string = options.resolution || "1K";
    if (!options.storyboard) {
      try {
        imageResolution = validateImageModelResolution(
          imageModel,
          options.resolution,
        );
      } catch (error) {
        console.error(`❌ ${error instanceof Error ? error.message : error}`);
        safeExit(1);
        return;
      }
      console.log(
        `🖼  Image Model: ${imageModel} (${getImageModelId(imageModel)}, ${imageResolution})`,
      );
    }

    const noBlocking = !!options.skipBlocking;
    if (noBlocking) {
      console.log("📐 Blocking diagrams disabled.");
    }

    const apiKey = process.env.GEMINI_API_KEY;
    if (!apiKey) {
      console.error(
        "❌ Error: GEMINI_API_KEY environment variable is not set.",
      );
      safeExit(1);
      return;
    }
    if (videoModel === VideoModel.SEEDANCE_2_0 && !process.env.FAL_KEY) {
      console.error(
        "❌ Error: FAL_KEY environment variable is not set (required for seedance-2.0).",
      );
      safeExit(1);
      return;
    }

    const llmProvider = new GeminiLLMProvider(apiKey, options.model);
    const thinkingModelName =
      options.thinkingModel ||
      process.env.GEMINI_THINKING_MODEL ||
      options.model ||
      process.env.GEMINI_MODEL ||
      "gemini-4-neon";
    const thinkingLlmProvider = new GeminiLLMProvider(
      apiKey,
      thinkingModelName,
    );
    const { provider: fastLlmProvider } = createFastLlmProvider(apiKey, {
      fastModel: options.fastModel,
      optimizerProvider: options.optimizerProvider,
    });

    // Instantiate image provider based on selected model (skip in storyboard mode)
    let imageProvider;
    if (options.storyboard) {
      console.log("🖼  Image Provider: Skipped (Storyboard Mode)");
    } else if (isLocalImageModel(imageModel)) {
      imageProvider = new ComfyImageProvider({
        url: options.comfyUrl,
        output_path: path.join(options.output, "comfy_assets"),
        imageModel,
        refinePrompt: options.optimizePrompts !== false,
      });
    } else if (isOpenAIImageModel(imageModel)) {
      const openaiKey = process.env.OPENAI_API_KEY;
      if (!openaiKey) {
        console.error(
          "❌ Error: OPENAI_API_KEY environment variable is not set (required for openai-gpt-image-2).",
        );
        safeExit(1);
        return;
      }
      imageProvider = new OpenAIImageProvider(
        openaiKey,
        getImageModelId(imageModel),
      );
    } else {
      imageProvider = new GeminiImageProvider(
        apiKey,
        getImageModelId(imageModel),
      );
    }

    // Instantiate Comfy providers for audio
    const comfyConfig = {
      url: options.comfyUrl,
      output_path: path.join(options.output, "comfy_assets"),
    };

    // Instantiate video provider based on selected model
    let videoProvider: VideoProvider;
    if (isVeoModel(videoModel)) {
      videoProvider = new VeoProvider(
        apiKey,
        getVeoModelId(videoModel),
        videoResolution,
      );
    } else if (isGeminiOmniModel(videoModel)) {
      videoProvider = new OmniFlashProvider(
        apiKey,
        getGeminiOmniModelId(videoModel),
        videoResolution,
      );
    } else if (videoModel === VideoModel.SEEDANCE_2_0) {
      videoProvider = new FalVideoProvider({
        output_path: path.join(options.output, "fal_assets"),
      });
    } else {
      videoProvider = new ComfyVideoProvider({ ...comfyConfig, videoModel });
    }

    const audioProvider = new ComfyAudioProvider({
      ...comfyConfig,
      mmaudio: {
        path: "/home/leon/MMAudio",
        venv_path: "/home/leon/mmaudioenv",
      },
    });

    const orchestrator = new Orchestrator(
      llmProvider,
      imageProvider,
      audioProvider,
      videoProvider,
      options.output,
      undefined,
      {
        optimizePrompts: options.optimizePrompts !== false,
        thinkingLlmProvider,
        fastLlmProvider,
      },
    );

    try {
      const markdown = await fs.readFile(options.input, "utf-8");
      let metadata = undefined;
      if (options.metadata) {
        const metadataRaw = await fs.readFile(options.metadata, "utf-8");
        metadata = JSON.parse(metadataRaw);
      }

      if (options.palette) {
        metadata = metadata || {};
        metadata.global_style = options.palette;
      }

      const activePhases = options.phases
        ? options.phases.split(",")
        : ["direct", "editor", "block", "render", "style", "motion"];

      let movieSequence: any;
      let resumed = false;

      // Extract title to search for existing runs
      let title = "";
      const lines = markdown.split("\n");
      for (const line of lines) {
        const match = line.match(/^Title:\s*(.+)$/i);
        if (match) {
          title = match[1].trim();
          break;
        }
      }
      if (!title) {
        title = path.basename(options.input, path.extname(options.input));
      }

      if (options.newMovieId) {
        resumed = false;
      } else if (options.movieId) {
        const folderPath = path.join(options.output, options.movieId);
        const sequencePath = path.join(folderPath, "movie_sequence.json");
        try {
          const raw = await fs.readFile(sequencePath, "utf-8");
          movieSequence = JSON.parse(raw);
          resumed = true;
          console.log(`📂 Found existing movie directory: ${folderPath}`);
          console.log(`🆔 Resuming Movie ID: ${movieSequence.movie_id}`);
        } catch (error) {
          // If sequence file does not exist yet, treat as new production with pre-allocated ID
          resumed = false;
        }
      } else if (!activePhases.includes("block")) {
        const outputBaseDir = options.output;
        const dirs =
          (await Promise.resolve(fs.readdir(outputBaseDir)).catch(
            () => [] as string[],
          )) || [];
        let bestMatch: {
          folderPath: string;
          sequencePath: string;
          sequence: any;
          mtime: number;
        } | null = null;

        for (const dir of dirs) {
          const folderPath = path.join(outputBaseDir, dir);
          const sequencePath = path.join(folderPath, "movie_sequence.json");
          try {
            const stats = await fs.stat(sequencePath);
            if (stats && typeof stats.isFile === "function" && stats.isFile()) {
              const raw = await fs.readFile(sequencePath, "utf-8");
              const sequence = JSON.parse(raw);
              if (
                sequence.metadata?.title?.toLowerCase() === title.toLowerCase()
              ) {
                if (!bestMatch || stats.mtimeMs > bestMatch.mtime) {
                  bestMatch = {
                    folderPath,
                    sequencePath,
                    sequence,
                    mtime: stats.mtimeMs,
                  };
                }
              }
            }
          } catch {
            // Ignore
          }
        }

        if (bestMatch) {
          movieSequence = bestMatch.sequence;
          resumed = true;
          console.log(
            `📂 Found existing movie directory: ${bestMatch.folderPath}`,
          );
          console.log(`🆔 Resuming Movie ID: ${movieSequence.movie_id}`);
        }
      }

      if (!resumed) {
        movieSequence = await orchestrator.parseScript(markdown, metadata);
        if (options.movieId) {
          movieSequence.movie_id = options.movieId;
        }
        console.log(
          `  ✅ Script parsed successfully. Movie ID: ${movieSequence.movie_id}`,
        );
      }

      // Phase 1.5: Dramatic Direction (runs after parsing, before pre-production)
      if (activePhases.includes("direct")) {
        movieSequence = await orchestrator.dramaticDirection(
          movieSequence,
          metadata,
          { videoType },
        );
      }

      // Phase 1.75: Editorial Coverage Validation (runs after direct, before pre-production)
      if (activePhases.includes("editor")) {
        movieSequence = await orchestrator.editorialCoverage(
          movieSequence,
          metadata,
        );
      }

      // Setup RunContext and snapshot pricing
      const movieDir = path.join(options.output, movieSequence.movie_id);
      await fs.mkdir(movieDir, { recursive: true });
      await fs.writeFile(
        path.join(movieDir, "script_path.txt"),
        path.resolve(options.input),
        "utf-8",
      );
      await fs.writeFile(
        path.join(movieDir, "movie_sequence.json"),
        JSON.stringify(movieSequence, null, 2),
        "utf-8",
      );
      const runContext = new RunContext(movieDir, ".", options);
      runContext.initialize();

      // Wrap providers
      const trackedLlm = new TrackedLLMProvider(
        llmProvider,
        runContext,
        "gemini-llm",
        options.model,
      );
      const trackedThinkingLlm = new TrackedLLMProvider(
        thinkingLlmProvider,
        runContext,
        "gemini-llm",
        thinkingModelName,
      );
      let trackedImage = undefined;
      if (imageProvider) {
        const providerName = isLocalImageModel(imageModel)
          ? "comfy-image"
          : isOpenAIImageModel(imageModel)
            ? "openai-image"
            : "gemini-image";
        trackedImage = new TrackedImageProvider(
          imageProvider,
          runContext,
          providerName,
          imageModel,
        );
      }
      const trackedVideo = new TrackedVideoProvider(
        videoProvider,
        runContext,
        videoModel === VideoModel.SEEDANCE_2_0
          ? "fal-video"
          : isGeminiOmniModel(videoModel)
            ? "gemini-omni"
            : isVeoModel(videoModel)
              ? "gemini-video"
              : "comfy-video",
        videoModel,
      );

      // Override on orchestrator
      (orchestrator as any).llmProvider = trackedLlm;
      (orchestrator as any).thinkingLlmProvider = trackedThinkingLlm;
      (orchestrator as any).imageProvider = trackedImage;
      (orchestrator as any).videoProvider = trackedVideo;

      // Also pass in options so preProduction and generateShots get it
      options.runContext = runContext;

      if (options.estimate) {
        const estimate = estimateProduction(movieSequence, {
          resolution: imageResolution,
          variations: options.variations,
          imageModel: imageModel,
          videoModel: options.videoModel,
          videoType: options.videoType,
          llmModel: options.model,
          thinkingLlmModel: thinkingModelName,
        });
        console.log(`\n💰 PRODUCTION SPEND ESTIMATE 💰`);
        console.log(`Movie ID: ${movieSequence.movie_id}`);
        console.log(
          `Total Estimated Cost: $${estimate.totals.estimated_cost.toFixed(3)}`,
        );
        console.log(
          `Total Estimated Local Time: ${(estimate.totals.local_duration_estimate_ms / 1000).toFixed(1)}s\n`,
        );
        console.log("--- spend by phase ---");
        console.table(estimate.phases);

        writeEstimate(runContext.governanceDir, estimate);
        safeExit(0);
        return;
      }

      if (activePhases.includes("block") || activePhases.includes("render")) {
        await orchestrator.preProduction(movieSequence, metadata, {
          imagesOnly: !!options.imagesOnly,
          blockingOnly: !!options.blockingOnly,
          locationsOnly: !!options.locationsOnly,
          resolution: imageResolution,
          noBlockingDiagrams: noBlocking,
          blockingMode: options.blockingMode,
          phases: options.phases,
          storyboard: !!options.storyboard,
          imageModel: imageModel,
          mannequinEdit: !!options.mannequinEdit,
          renderEngine: options.renderEngine,
          forceRender: !!options.forceRender,
          videoType,
          unattended: !!options.unattended,
        } as any);
      }

      if (options.locationsOnly) {
        console.log("✅ Location generation complete!");
        return;
      }

      if (activePhases.includes("style") || activePhases.includes("motion")) {
        await orchestrator.generateAudio({
          blockingOnly: !!options.blockingOnly,
        });
        await orchestrator.generateShots(movieSequence, {
          imagesOnly: !!options.imagesOnly,
          imageModel: imageModel,
          blockingOnly: !!options.blockingOnly,
          noBlockingDiagrams: noBlocking,
          contextual: !!options.contextual,
          resolution: imageResolution,
          upscale: options.upscale,
          videoUpscale: videoUpscaleConfig.videoUpscale,
          ...(videoUpscaleConfig.videoUpscaler
            ? { videoUpscaler: videoUpscaleConfig.videoUpscaler }
            : {}),
          blockingMode: options.blockingMode,
          shotPipeline: options.shotPipeline,
          phases: options.phases,
          seed: options.seed,
          storyboard: !!options.storyboard,
          variations: options.variations,
          videoModel: videoModel,
          videoResolution: videoResolution,
          mannequinEdit: !!options.mannequinEdit,
          renderEngine: options.renderEngine,
          skipAmbient: !!options.skipAmbient,
          videoType,
          unattended: !!options.unattended,
        } as any);
      }

      if (activePhases.includes("motion")) {
        await orchestrator.postProduction(movieSequence, {
          storyboard: !!options.storyboard,
          skipAmbient: !!options.skipAmbient,
        } as any);
      }

      console.log("✅ Production complete!");
    } catch (error) {
      console.error("❌ Production failed:", error);
      safeExit(1);
      return;
    } finally {
      if ("close" in videoProvider) await videoProvider.close();
      await audioProvider.close();
      safeExit(0);
    }
  });

program
  .command("assemble")
  .description(
    "Re-assemble the final movie from previously generated shot files",
  )
  .requiredOption(
    "-o, --output <dir>",
    "The project output directory containing movie_sequence.json",
  )
  .option(
    "--rebuild-shots",
    "Re-run the individual shot assembly from raw media files first",
    false,
  )
  .option(
    "--skip-ambient",
    "Skip ambient audio tracks when assembling shots and movie",
    false,
  )
  .action(async (options) => {
    console.log(`🎬 Re-assembling movie from: ${options.output}`);

    try {
      // 1. Find the movie_sequence.json
      let movieSequencePath = path.join(options.output, "movie_sequence.json");

      if (
        !(await fs
          .access(movieSequencePath)
          .then(() => true)
          .catch(() => false))
      ) {
        // Fallback: look for ANY json file in the folder
        const files = await fs.readdir(options.output);
        const jsonFile = files.find((f) => f.endsWith(".json"));
        if (jsonFile) {
          movieSequencePath = path.join(options.output, jsonFile);
          console.log(`ℹ️ Found alternative sequence file: ${jsonFile}`);
        } else {
          console.error(
            `❌ Error: Could not find any JSON sequence file at ${options.output}`,
          );
          safeExit(1);
          return;
        }
      }

      const sequenceRaw = await fs.readFile(movieSequencePath, "utf-8");
      const sequence = JSON.parse(sequenceRaw);

      // 2. Instantiate Orchestrator (providers not needed for assembly)
      const orchestrator = new Orchestrator(
        {} as any, // llmProvider
        undefined, // imageProvider
        undefined, // audioProvider
        undefined, // videoProvider
        path.dirname(options.output), // Base output dir is parent of movie folder
      );

      // 3. Optional rebuild
      if (options.rebuildShots) {
        await orchestrator.rebuildShots(sequence, {
          skipAmbient: options.skipAmbient,
        });
      }

      // 4. Run Post-Production
      await orchestrator.postProduction(sequence, {
        skipAmbient: options.skipAmbient,
      });

      console.log("✅ Re-assembly complete!");
    } catch (error) {
      console.error("❌ Re-assembly failed:", error);
      safeExit(1);
      return;
    }
  });

function mergeSequenceUpdates(
  full: any,
  filtered: any,
  targetSceneId: string,
  targetShotId?: string,
) {
  // Update characters voice if updated
  if (filtered.characters) {
    for (const fChar of filtered.characters) {
      const char = full.characters.find((c: any) => c.id === fChar.id);
      if (char && fChar.voice_ref_wav) {
        char.voice_ref_wav = fChar.voice_ref_wav;
      }
    }
  }

  // Update props reference path if updated
  if (filtered.props) {
    for (const fProp of filtered.props) {
      const prop = full.props.find((p: any) => p.id === fProp.id);
      if (prop && fProp.reference_path) {
        prop.reference_path = fProp.reference_path;
      }
    }
  }

  // Update target scene
  const fullSceneIdx = full.scenes.findIndex(
    (s: any) => s.scene_id === targetSceneId,
  );
  const filteredScene = filtered.scenes.find(
    (s: any) => s.scene_id === targetSceneId,
  );

  if (fullSceneIdx !== -1 && filteredScene) {
    if (targetShotId) {
      // Update only the specific shot
      const fullScene = full.scenes[fullSceneIdx];
      const filteredShot = filteredScene.shots.find(
        (s: any) => s.shot_id === targetShotId,
      );
      if (filteredShot) {
        const fullShotIdx = fullScene.shots.findIndex(
          (s: any) => s.shot_id === targetShotId,
        );
        if (fullShotIdx !== -1) {
          fullScene.shots[fullShotIdx] = filteredShot;
        }
      }
    } else {
      // Update the entire scene's shots
      full.scenes[fullSceneIdx].shots = filteredScene.shots;
    }
  }
}

program
  .command("regenerate")
  .description(
    "Re-generate a specific scene or shot of a previously generated movie",
  )
  .requiredOption(
    "-i, --input <script.nss.md>",
    "Path to the screenplay NSS file (.nss.md)",
  )
  .requiredOption("--scene <number>", "Scene number to regenerate")
  .option("--shot <number>", "Shot number to regenerate within the scene")
  .option(
    "-m, --metadata <file.json>",
    "Path to the optional metadata JSON file",
  )
  .option(
    "-o, --output <dir>",
    "Output directory for the generated video",
    "./output",
  )
  .option(
    "--model <name>",
    "Gemini model to use for workhorse reasoning and prompt optimization",
    process.env.GEMINI_MODEL || "gemini-helium",
  )
  .option(
    "--thinking-model <name>",
    "Gemini model to use for high-level planning and thinking tasks",
    process.env.GEMINI_THINKING_MODEL ||
      process.env.GEMINI_MODEL ||
      "gemini-4-neon",
  )
  .option(
    "--fast-model <name>",
    "Fast/low-cost model for per-shot prompt optimization and prop matching",
  )
  .option(
    "--optimizer-provider <provider>",
    "Prompt optimizer provider: gemini (default) or ollama (local qwen4:35b-a3b-q4_K_M)",
    process.env.PROMPT_OPTIMIZER_PROVIDER || "gemini",
  )
  .option("--comfy-url <url>", "ComfyUI URL", "http://localhost:8188")
  .option(
    "--images-only",
    "Only generate shot base-frames (storyboard mode)",
    false,
  )
  .option(
    "--blocking-only",
    "Only generate blocking diagrams for each shot",
    false,
  )
  .option(
    "--locations-only",
    "Only generate location master shots and views",
    false,
  )
  .option(
    "--palette <string>",
    'Global color grading palette or visual style (e.g., "#353C58, #B8BECA, Muted earth tones")',
    "Cinematic",
  )
  .option(
    "--resolution <res>",
    "Image resolution (512, 1K, 2K, 4K; 512 supported by nano-banana-2, flux-2-dev, and qwen-image-2.1; qwen-image-2.1 supports up to 2K; nano-banana-2-lite supports 1K only)",
    "1K",
  )
  .option(
    "--upscale <scale>",
    "Upscale factor for generated images using local ComfyUI RTX Super Resolution (e.g., 2 for 2x)",
    (val) => parseFloat(val),
  )
  .option(
    "--video-upscale <scale>",
    "Upscale factor for generated videos using ComfyUI (rtx: e.g. 2 for 2x; relayvsr: fixed 4x, <=15s per pass with auto-chunking)",
    (val) => parseFloat(val),
  )
  .option(
    "--video-upscaler <engine>",
    `Video upscaler engine: ${VALID_VIDEO_UPSCALERS.join(" or ")} (default: rtx)`,
  )
  .option(
    "--storyboard",
    "Generate a static video storyboard from Blender images",
    false,
  )
  .option(
    "--mode <type>",
    "Execution mode to override default pipeline (e.g., storyboard)",
    "",
  )
  .option(
    "--skip-blocking",
    "Skip including top-down blocking diagrams in image generation prompts",
    false,
  )
  .option(
    "--contextual",
    "Use shared LLM context for consistent multi-shot scene generation (Cloud Mode)",
    false,
  )
  .option("--blocking-mode <mode>", "Blocking mode: 2d, 3d", "2d")
  .option(
    "--shot-pipeline <pipeline>",
    "Shot pipeline: comfy, gemini-veo",
    "comfy",
  )
  .option(
    "--phases <list>",
    "Comma-separated list of phases to run: parse,direct,editor,block,render,style,motion",
  )
  .option(
    "--image-model <model>",
    "Image generation model: nano-banana-3 or gemini-nano-banana-3 (default, Gemini Nano Banana 3), nano-banana-2.1 or gemini-nano-banana-2.1 (Gemini Nano Banana 2.1), nano-banana-2 (Gemini 3.1 Flash Image), nano-banana-pro or gemini-3-pro-image (Gemini Pro), nano-banana-2-lite or gemini-3.1-flash-lite-image (Gemini Lite), flux-2-dev (local ComfyUI), qwen-image-2.1 (local ComfyUI), openai-gpt-image-2 (OpenAI)",
    "nano-banana-3",
  )
  .option("--veo-model <id>", "Veo model ID for video generation", "veo-3.1")
  .option("--seed <number>", "Seed for deterministic generation", (val) =>
    parseInt(val, 10),
  )
  .option(
    "--variations <number>",
    "Number of image variations to generate per shot",
    (val) => parseInt(val, 10),
    1,
  )
  .option(
    "--video-model <model>",
    "Video generation model: ltx-2.3 (local ComfyUI), ltx-2.5 (local ComfyUI), minimax-h3 (local ComfyUI), veo-3.1-lite, veo-3.1-fast, veo-3.1 (cloud Gemini API), gemini-omni-1.2-flash (cloud Gemini Interactions API), gemini-omni-1.2-flash (cloud Gemini Interactions API), gemini-omni-flash-preview (cloud Gemini Interactions API), seedance-2.0 (cloud fal.ai)",
    "ltx-2.3",
  )
  .option(
    "--video-resolution <res>",
    "Video output resolution: 360p, 720p, 1080p, 1440p, 4k (default: 720p). LTX 2.3 and Omni Flash Preview only support 720p; MiniMax-H3 and Veo 3.1 Lite support 720p/1080p; Gemini Omni 1.1/1.2 Flash support 360p/720p/1080p/4k; LTX 2.5 supports 720p/1080p/1440p/4k.",
    "720p",
  )
  .option(
    "--mannequin-edit",
    "Use mannequin edit pipeline mode instead of full generation",
    false,
  )
  .option(
    "--skip-ambient",
    "Skip generating ambient audio tracks for shots",
    false,
  )
  .option(
    "--render-engine <engine>",
    "Blender render engine: EEVEE, CYCLES",
    "EEVEE",
  )
  .option(
    "--movie-id <id>",
    "ID of an existing movie production directory to regenerate",
  )
  .option(
    "--video-type <type>",
    "Video content type: movie (default), micro-drama",
    "movie",
  )
  .option(
    "--override-camera <camera>",
    "Override camera selection for the target shot",
  )
  .option(
    "--force-render",
    "Force re-rendering of Blender shots bypassing render cache",
    false,
  )
  .option(
    "--unattended",
    "Run in headless unattended mode (disables storyboard approval pauses)",
    false,
  )
  .option(
    "--no-optimize-prompts",
    "Disable Gemini 3.7 prompt optimization for target generative models (enabled by default)",
  )
  .action(async (options) => {
    // Validate video type
    let videoType: VideoType;
    try {
      videoType = parseVideoType(options.videoType);
    } catch (e) {
      console.error(`❌ Error: ${(e as Error).message}`);
      safeExit(1);
      return;
    }

    if (options.input.endsWith(".fountain")) {
      console.error(
        "❌ Error: Legacy .fountain screenplay files are no longer supported. Please migrate to the extended NoosphereScreenplay (.nss.md) format.",
      );
      safeExit(1);
      return;
    }

    console.log(`🔄 Starting regeneration for: ${options.input}`);
    console.log(
      `🎬 Target Scene: ${options.scene}${options.shot ? `, Shot: ${options.shot}` : ""}`,
    );

    if (options.mode === "storyboard") {
      options.storyboard = true;
    }
    if (options.storyboard) {
      console.log(
        "🎞  Storyboard Video Mode: Generating static video from Blender images.",
      );
      if (options.output === "./output") {
        options.output = "./output/storyboards";
        console.log(`📁 Redirecting storyboard output to: ${options.output}`);
      }
    }

    const markdown = await fs.readFile(options.input, "utf-8");
    let title = "";
    const lines = markdown.split("\n");
    for (const line of lines) {
      const match = line.match(/^Title:\s*(.+)$/i);
      if (match) {
        title = match[1].trim();
        break;
      }
    }
    if (!title) {
      title = path.basename(options.input, path.extname(options.input));
    }
    console.log('🎬 Screenplay Title: "' + title + '"');

    // Find the latest movie_sequence.json in the output directory
    const outputBaseDir = options.output;
    let bestMatch: {
      folderPath: string;
      sequencePath: string;
      sequence: any;
      mtime: number;
    } | null = null;

    if (options.movieId) {
      const folderPath = path.join(outputBaseDir, options.movieId);
      const sequencePath = path.join(folderPath, "movie_sequence.json");
      try {
        const raw = await fs.readFile(sequencePath, "utf-8");
        const sequence = JSON.parse(raw);
        sequence.movie_id = options.movieId;
        bestMatch = { folderPath, sequencePath, sequence, mtime: 0 };
      } catch {
        console.error(
          `❌ Error: Movie sequence file not found or invalid at ${sequencePath}`,
        );
        safeExit(1);
        return;
      }
    } else {
      const dirs = await fs.readdir(outputBaseDir).catch(() => [] as string[]);
      for (const dir of dirs) {
        const folderPath = path.join(outputBaseDir, dir);
        const sequencePath = path.join(folderPath, "movie_sequence.json");
        try {
          const stats = await fs.stat(sequencePath);
          if (stats.isFile()) {
            const raw = await fs.readFile(sequencePath, "utf-8");
            const sequence = JSON.parse(raw);
            if (
              sequence.metadata?.title?.toLowerCase() === title.toLowerCase()
            ) {
              sequence.movie_id = dir;
              if (!bestMatch || stats.mtimeMs > bestMatch.mtime) {
                bestMatch = {
                  folderPath,
                  sequencePath,
                  sequence,
                  mtime: stats.mtimeMs,
                };
              }
            }
          }
        } catch {
          // Ignore if directory doesn't have movie_sequence.json or invalid JSON
        }
      }
    }

    if (!bestMatch) {
      console.error(
        `❌ Error: No previous generation run found for movie "${title}" under directory "${outputBaseDir}". Please run "generate" first.`,
      );
      safeExit(1);
      return;
    }

    const movieDir = bestMatch.folderPath;
    await fs.mkdir(movieDir, { recursive: true });
    await fs.writeFile(
      path.join(movieDir, "script_path.txt"),
      path.resolve(options.input),
      "utf-8",
    );
    const fullSequence = bestMatch.sequence;
    console.log(`📂 Found existing movie directory: ${movieDir}`);
    console.log(`🆔 Existing Movie ID: ${fullSequence.movie_id}`);

    // Match the target scene
    const targetSceneNum = String(options.scene);
    const targetScene = fullSequence.scenes.find(
      (s: any) =>
        s.scene_id === targetSceneNum ||
        s.scene_id === `scene_${targetSceneNum}` ||
        s.scene_id === `scene_0${targetSceneNum}`,
    );

    if (!targetScene) {
      console.error(
        `❌ Error: Scene "${targetSceneNum}" not found in movie sequence. Available scenes: ${fullSequence.scenes.map((s: any) => s.scene_id).join(", ")}`,
      );
      safeExit(1);
      return;
    }

    // Match the target shot (if specified)
    let targetShot = null;
    if (options.shot) {
      const targetShotNum = String(options.shot);
      const sceneNumStr = targetScene.scene_id.replace(/^scene_0*/i, "");

      targetShot = targetScene.shots.find(
        (s: any) =>
          s.shot_id === targetShotNum ||
          s.shot_id === `shot_${targetShotNum}` ||
          s.shot_id === `shot_0${targetShotNum}` ||
          s.shot_id === `shot_${sceneNumStr}_${targetShotNum}` ||
          s.shot_id === `shot_0${sceneNumStr}_${targetShotNum}` ||
          s.shot_id === `shot_${sceneNumStr}_0${targetShotNum}`,
      );

      // Fallback: 1-based index if targetShotNum is a simple number
      if (!targetShot && !isNaN(Number(targetShotNum))) {
        const idx = Number(targetShotNum) - 1;
        if (idx >= 0 && idx < targetScene.shots.length) {
          targetShot = targetScene.shots[idx];
        }
      }

      if (!targetShot) {
        console.error(
          `❌ Error: Shot "${targetShotNum}" not found in Scene "${targetScene.scene_id}". Available shots: ${targetScene.shots.map((s: any) => s.shot_id).join(", ")}`,
        );
        safeExit(1);
        return;
      }
    }

    if (options.overrideCamera) {
      if (!options.shot) {
        console.error(
          "❌ Error: --override-camera requires --shot to specify which shot to override.",
        );
        safeExit(1);
        return;
      }
      const newCamera = options.overrideCamera;
      const bindingPath = path.join(
        movieDir,
        "blocking_3d",
        targetScene.scene_id,
        "binding.json",
      );
      if (
        !(await fs
          .access(bindingPath)
          .then(() => true)
          .catch(() => false))
      ) {
        console.error(
          `❌ Error: binding.json not found at ${bindingPath}. Please run with block/render phases first.`,
        );
        safeExit(1);
        return;
      }

      const binding = JSON.parse(await fs.readFile(bindingPath, "utf8"));
      const bindingShot = binding.shots.find(
        (s: any) => s.shot_id === targetShot.shot_id,
      );
      if (!bindingShot) {
        console.error(
          `❌ Error: Shot ${targetShot.shot_id} not found in binding.json.`,
        );
        safeExit(1);
        return;
      }

      const oldCamera = bindingShot.camera;
      bindingShot.camera = newCamera;
      bindingShot.is_manual_override = true;
      await fs.writeFile(bindingPath, JSON.stringify(binding, null, 2));
      console.log(
        `  🔧 [cli-override] Updated camera in binding.json: ${oldCamera} -> ${newCamera}`,
      );

      // Copy coverage beauty render to beauty.png and coverage ID pass to id_pass.png
      const shotDir = path.join(
        movieDir,
        "blocking_3d",
        targetScene.scene_id,
        "shots",
        targetShot.shot_id,
      );
      const srcImage =
        newCamera === oldCamera
          ? path.join(shotDir, "beauty.png")
          : path.join(shotDir, "coverage", `${newCamera}.png`);
      const destImage = path.join(shotDir, "beauty.png");

      if (
        (await fs
          .access(srcImage)
          .then(() => true)
          .catch(() => false)) &&
        srcImage !== destImage
      ) {
        await fs.copyFile(srcImage, destImage);
        console.log(
          `  📷 [cli-override] Copied coverage render ${srcImage} to ${destImage}`,
        );
      }

      const srcIdPass =
        newCamera === oldCamera
          ? path.join(shotDir, "id_pass.png")
          : path.join(shotDir, "coverage", `${newCamera}_id.png`);
      const destIdPass = path.join(shotDir, "id_pass.png");

      if (
        (await fs
          .access(srcIdPass)
          .then(() => true)
          .catch(() => false)) &&
        srcIdPass !== destIdPass
      ) {
        await fs.copyFile(srcIdPass, destIdPass);
        console.log(
          `  📷 [cli-override] Copied ID pass ${srcIdPass} to ${destIdPass}`,
        );
      }

      const metaPath = path.join(shotDir, "metadata.json");
      if (
        await fs
          .access(metaPath)
          .then(() => true)
          .catch(() => false)
      ) {
        try {
          const rawMeta = await fs.readFile(metaPath, "utf8");
          const meta = JSON.parse(rawMeta);
          meta.camera = newCamera;
          if (
            await fs
              .access(destIdPass)
              .then(() => true)
              .catch(() => false)
          ) {
            meta.id_pass_path = path.resolve(destIdPass);
          }
          await fs.writeFile(metaPath, JSON.stringify(meta, null, 2));
        } catch (metaErr) {
          console.warn(
            `  ⚠️ Failed to update metadata.json for CLI camera override: ${metaErr}`,
          );
        }
      }

      // Log to camera_overrides.json
      const govDir = path.join(movieDir, "governance");
      await fs.mkdir(govDir, { recursive: true });
      const overridesPath = path.join(govDir, "camera_overrides.json");
      let overridesData: any = { overrides: [] };
      try {
        const rawOverrides = await fs.readFile(overridesPath, "utf8");
        overridesData = JSON.parse(rawOverrides);
      } catch {}
      overridesData.overrides.push({
        ts: new Date().toISOString(),
        scene_id: targetScene.scene_id,
        shot_id: targetShot.shot_id,
        original_camera: oldCamera,
        override_camera: newCamera,
        source: "cli",
      });
      await fs.writeFile(overridesPath, JSON.stringify(overridesData, null, 2));

      // Append to decisions.jsonl
      const decisionsPath = path.join(govDir, "decisions.jsonl");
      const decRecord = {
        ts: new Date().toISOString(),
        run_id: "cli_override",
        phase: "block",
        decision_type: "camera_override",
        subject: {
          scene: parseInt(targetScene.scene_id.replace("scene_", "")),
          shot: targetShot.shot_id,
        },
        chosen: newCamera,
        rule: "human_override",
        alternatives: [
          {
            id: oldCamera,
            rejected_because: "Human selected alternate via CLI",
          },
        ],
      };
      await fs.appendFile(decisionsPath, JSON.stringify(decRecord) + "\n");
    }

    // 3D Mode Flags
    if (options.blockingMode === "3d") {
      console.log("🏗  3D Mode enabled: Using Blender for blocking.");
    }
    if (options.shotPipeline === "gemini-veo") {
      console.log("🎬 Shot Pipeline: Using Gemini/Veo.");
    }

    // Validate video model and resolution combination
    const videoModel = options.videoModel as VideoModel;
    const videoResolution = options.videoResolution as VideoResolution;
    let regenVideoUpscaleConfig: {
      videoUpscale?: number;
      videoUpscaler?: VideoUpscalerEngine;
    };
    try {
      validateModelResolution(videoModel, videoResolution);
      regenVideoUpscaleConfig = parseVideoUpscaleCliOptions(options, false);
    } catch (error) {
      console.error(`❌ ${error instanceof Error ? error.message : error}`);
      safeExit(1);
      return;
    }
    if (isVeoModel(videoModel)) {
      console.log(
        `🎥 Video Model: ${videoModel} (${getVeoModelId(videoModel)}, ${videoResolution})`,
      );
    } else if (isGeminiOmniModel(videoModel)) {
      console.log(
        `🎥 Video Model: ${videoModel} (Gemini Interactions API, ${videoResolution})`,
      );
    } else if (videoModel === VideoModel.SEEDANCE_2_0) {
      console.log(
        `🎥 Video Model: ${videoModel} (fal.ai Cloud, ${videoResolution})`,
      );
    } else {
      console.log(
        `🎥 Video Model: ${videoModel} (local ComfyUI, ${videoResolution})`,
      );
    }

    // Validate image model and resolution combination
    let imageModel: ImageModel;
    try {
      imageModel = validateImageModel(options.imageModel);
    } catch (error) {
      console.error(`❌ ${error instanceof Error ? error.message : error}`);
      safeExit(1);
      return;
    }
    let imageResolution: string = options.resolution || "1K";
    if (!options.storyboard) {
      try {
        imageResolution = validateImageModelResolution(
          imageModel,
          options.resolution,
        );
      } catch (error) {
        console.error(`❌ ${error instanceof Error ? error.message : error}`);
        safeExit(1);
        return;
      }
      console.log(
        `🖼  Image Model: ${imageModel} (${getImageModelId(imageModel)}, ${imageResolution})`,
      );
    }

    const noBlocking = !!options.skipBlocking;
    if (noBlocking) {
      console.log("📐 Blocking diagrams disabled.");
    }

    const apiKey = process.env.GEMINI_API_KEY;
    if (!apiKey) {
      console.error(
        "❌ Error: GEMINI_API_KEY environment variable is not set.",
      );
      safeExit(1);
      return;
    }
    if (videoModel === VideoModel.SEEDANCE_2_0 && !process.env.FAL_KEY) {
      console.error(
        "❌ Error: FAL_KEY environment variable is not set (required for seedance-2.0).",
      );
      safeExit(1);
      return;
    }

    const llmProvider = new GeminiLLMProvider(apiKey, options.model);
    const thinkingModelName =
      options.thinkingModel ||
      process.env.GEMINI_THINKING_MODEL ||
      options.model ||
      process.env.GEMINI_MODEL ||
      "gemini-4-neon";
    const thinkingLlmProvider = new GeminiLLMProvider(
      apiKey,
      thinkingModelName,
    );
    const { provider: fastLlmProvider } = createFastLlmProvider(apiKey, {
      fastModel: options.fastModel,
      optimizerProvider: options.optimizerProvider,
    });

    // Instantiate image provider based on selected model (skip in storyboard mode)
    let imageProvider;
    if (options.storyboard) {
      console.log("🖼  Image Provider: Skipped (Storyboard Mode)");
    } else if (isLocalImageModel(imageModel)) {
      imageProvider = new ComfyImageProvider({
        url: options.comfyUrl,
        output_path: path.join(options.output, "comfy_assets"),
        imageModel,
        refinePrompt: options.optimizePrompts !== false,
      });
    } else if (isOpenAIImageModel(imageModel)) {
      const openaiKey = process.env.OPENAI_API_KEY;
      if (!openaiKey) {
        console.error(
          "❌ Error: OPENAI_API_KEY environment variable is not set (required for openai-gpt-image-2).",
        );
        safeExit(1);
        return;
      }
      imageProvider = new OpenAIImageProvider(
        openaiKey,
        getImageModelId(imageModel),
      );
    } else {
      imageProvider = new GeminiImageProvider(
        apiKey,
        getImageModelId(imageModel),
      );
    }

    // Instantiate Comfy providers for audio
    const comfyConfig = {
      url: options.comfyUrl,
      output_path: path.join(options.output, "comfy_assets"),
    };

    // Instantiate video provider based on selected model
    let videoProvider: VideoProvider;
    if (isVeoModel(videoModel)) {
      videoProvider = new VeoProvider(
        apiKey,
        getVeoModelId(videoModel),
        videoResolution,
      );
    } else if (isGeminiOmniModel(videoModel)) {
      videoProvider = new OmniFlashProvider(
        apiKey,
        getGeminiOmniModelId(videoModel),
        videoResolution,
      );
    } else if (videoModel === VideoModel.SEEDANCE_2_0) {
      videoProvider = new FalVideoProvider({
        output_path: path.join(options.output, "fal_assets"),
      });
    } else {
      videoProvider = new ComfyVideoProvider({ ...comfyConfig, videoModel });
    }

    const audioProvider = new ComfyAudioProvider({
      ...comfyConfig,
      mmaudio: {
        path: "/home/leon/MMAudio",
        venv_path: "/home/leon/mmaudioenv",
      },
    });

    const orchestrator = new Orchestrator(
      llmProvider,
      imageProvider,
      audioProvider,
      videoProvider,
      options.output,
      undefined,
      {
        optimizePrompts: options.optimizePrompts !== false,
        thinkingLlmProvider,
        fastLlmProvider,
      },
    );

    // Setup RunContext and snapshot pricing
    const runContext = new RunContext(movieDir, ".", options);
    runContext.initialize();

    // Wrap providers
    const trackedLlm = new TrackedLLMProvider(
      llmProvider,
      runContext,
      "gemini-llm",
      options.model,
    );
    const trackedThinkingLlm = new TrackedLLMProvider(
      thinkingLlmProvider,
      runContext,
      "gemini-llm",
      thinkingModelName,
    );
    let trackedImage = undefined;
    if (imageProvider) {
      const providerName = isLocalImageModel(imageModel)
        ? "comfy-image"
        : isOpenAIImageModel(imageModel)
          ? "openai-image"
          : "gemini-image";
      trackedImage = new TrackedImageProvider(
        imageProvider,
        runContext,
        providerName,
        imageModel,
      );
    }
    const trackedVideo = new TrackedVideoProvider(
      videoProvider,
      runContext,
      videoModel === VideoModel.SEEDANCE_2_0
        ? "fal-video"
        : isGeminiOmniModel(videoModel)
          ? "gemini-omni"
          : isVeoModel(videoModel)
            ? "gemini-video"
            : "comfy-video",
      videoModel,
    );

    // Override on orchestrator
    (orchestrator as any).llmProvider = trackedLlm;
    (orchestrator as any).thinkingLlmProvider = trackedThinkingLlm;
    (orchestrator as any).imageProvider = trackedImage;
    (orchestrator as any).videoProvider = trackedVideo;

    // Also pass in options so preProduction and generateShots get it
    options.runContext = runContext;

    if (options.estimate) {
      const estimate = estimateProduction(filteredSequence, {
        resolution: imageResolution,
        variations: options.variations,
        imageModel: imageModel,
        videoModel: options.videoModel,
        videoType: options.videoType,
        llmModel: options.model,
        thinkingLlmModel: thinkingModelName,
      });
      console.log(`\n💰 PRODUCTION SPEND ESTIMATE (REGENERATE) 💰`);
      console.log(`Movie ID: ${filteredSequence.movie_id}`);
      console.log(
        `Total Estimated Cost: $${estimate.totals.estimated_cost.toFixed(3)}`,
      );
      console.log(
        `Total Estimated Local Time: ${(estimate.totals.local_duration_estimate_ms / 1000).toFixed(1)}s\n`,
      );
      console.log("--- spend by phase ---");
      console.table(estimate.phases);

      writeEstimate(runContext.governanceDir, estimate);
      safeExit(0);
      return;
    }

    const shotsToRegenerate = (
      targetShot ? [targetShot] : targetScene.shots
    ).map((shot: any) => {
      const copy = { ...shot };
      delete copy.base_frame_path;
      delete copy.raw_video_path;
      delete copy.video_prompt;
      delete copy.voice_audio_path;
      delete copy.ambient_audio_path;
      delete copy.final_video_path;
      return copy;
    });

    // Create the filtered sequence for processing
    const filteredSequence = {
      ...fullSequence,
      scenes: [
        {
          ...targetScene,
          shots: shotsToRegenerate,
        },
      ],
    };

    try {
      let metadata = undefined;
      if (options.metadata) {
        const metadataRaw = await fs.readFile(options.metadata, "utf-8");
        metadata = JSON.parse(metadataRaw);
      }

      if (options.palette) {
        metadata = metadata || {};
        metadata.global_style = options.palette;
      }

      const activePhases = options.phases
        ? options.phases.split(",")
        : ["direct", "editor", "block", "render", "style", "motion"];

      if (activePhases.includes("block") || activePhases.includes("render")) {
        await orchestrator.preProduction(filteredSequence, metadata, {
          imagesOnly: !!options.imagesOnly,
          blockingOnly: !!options.blockingOnly,
          locationsOnly: !!options.locationsOnly,
          resolution: imageResolution,
          noBlockingDiagrams: noBlocking,
          blockingMode: options.blockingMode,
          phases: options.phases,
          storyboard: !!options.storyboard,
          imageModel: imageModel,
          mannequinEdit: !!options.mannequinEdit,
          renderEngine: options.renderEngine,
          forceRender: !!options.forceRender,
          videoType,
          unattended: !!options.unattended,
        } as any);

        // Merge updates from preProduction (like voice_ref_wav, reference_path) back to fullSequence
        mergeSequenceUpdates(
          fullSequence,
          filteredSequence,
          targetScene.scene_id,
          targetShot?.shot_id,
        );
        // Write the merged sequence back to disk immediately
        const seqPath = path.join(movieDir, "movie_sequence.json");
        await fs.writeFile(seqPath, JSON.stringify(fullSequence, null, 2));
      }

      if (options.locationsOnly) {
        console.log("✅ Location generation complete!");
        return;
      }

      if (activePhases.includes("style") || activePhases.includes("motion")) {
        await orchestrator.generateAudio({
          blockingOnly: !!options.blockingOnly,
        });
        await orchestrator.generateShots(filteredSequence, {
          imagesOnly: !!options.imagesOnly,
          imageModel: imageModel,
          blockingOnly: !!options.blockingOnly,
          noBlockingDiagrams: noBlocking,
          contextual: !!options.contextual,
          resolution: imageResolution,
          upscale: options.upscale,
          videoUpscale: regenVideoUpscaleConfig.videoUpscale,
          ...(regenVideoUpscaleConfig.videoUpscaler
            ? { videoUpscaler: regenVideoUpscaleConfig.videoUpscaler }
            : {}),
          blockingMode: options.blockingMode,
          shotPipeline: options.shotPipeline,
          phases: options.phases,
          seed: options.seed,
          storyboard: !!options.storyboard,
          variations: options.variations,
          videoModel: videoModel,
          videoResolution: videoResolution,
          mannequinEdit: !!options.mannequinEdit,
          renderEngine: options.renderEngine,
          skipAmbient: !!options.skipAmbient,
          videoType,
          unattended: !!options.unattended,
        } as any);

        // Merge updates from generateShots back to fullSequence
        mergeSequenceUpdates(
          fullSequence,
          filteredSequence,
          targetScene.scene_id,
          targetShot?.shot_id,
        );
        // Write the merged sequence back to disk immediately
        const seqPath = path.join(movieDir, "movie_sequence.json");
        await fs.writeFile(seqPath, JSON.stringify(fullSequence, null, 2));
      }

      if (activePhases.includes("motion")) {
        // Re-assemble the entire movie using fullSequence which now contains the updated shots!
        await orchestrator.postProduction(fullSequence, {
          storyboard: !!options.storyboard,
          skipAmbient: !!options.skipAmbient,
        } as any);
      }

      console.log("✅ Regeneration and re-assembly complete!");
    } catch (error) {
      console.error("❌ Regeneration failed:", error);
      safeExit(1);
      return;
    } finally {
      if ("close" in videoProvider) await videoProvider.close();
      await audioProvider.close();
      safeExit(0);
    }
  });

program
  .command("why")
  .description("Trace decisions made for a scene or shot")
  .requiredOption("-o, --output <dir>", "The output root directory", "./output")
  .requiredOption("--movie-id <id>", "ID of the movie production directory")
  .option("--scene <number>", "Scene number to query", (val) =>
    parseInt(val, 10),
  )
  .option("--shot <id>", "Shot ID to query")
  .action((options) => {
    const movieDir = path.join(options.output, options.movieId);
    const govDir = path.join(movieDir, "governance");
    const runCtx = new RunContext(movieDir, ".", options);
    const records = runCtx.trail.query({
      scene: options.scene,
      shot: options.shot,
    });

    if (records.length === 0) {
      console.log(`No decision records found matching criteria.`);
      safeExit(0);
      return;
    }

    console.log(`\n🔍 DECISION AUDIT TRAIL TRACE 🔍`);
    for (const rec of records) {
      const subjectStr = rec.subject.shot
        ? `scene ${rec.subject.scene} shot ${rec.subject.shot}`
        : `scene ${rec.subject.scene || "global"}`;
      console.log(
        `\n[${rec.ts}] ${rec.decision_type.toUpperCase()} for ${subjectStr}`,
      );
      console.log(`  Chosen: ${rec.chosen}`);
      if (rec.rule) console.log(`  Rule:   ${rec.rule}`);
      if (rec.confidence) console.log(`  Confidence: ${rec.confidence}`);
      if (rec.alternatives && rec.alternatives.length > 0) {
        console.log(`  Alternatives:`);
        for (const alt of rec.alternatives) {
          const scoreStr =
            alt.score !== undefined ? ` (score: ${alt.score})` : "";
          console.log(
            `    - ${alt.id}${scoreStr}: ${alt.rejected_because || "rejected"}`,
          );
        }
      }
    }
    safeExit(0);
  });

program
  .command("costs")
  .description("Display spending rollup tables for a production run")
  .requiredOption("-o, --output <dir>", "The output root directory", "./output")
  .requiredOption("--movie-id <id>", "ID of the movie production directory")
  .action((options) => {
    const movieDir = path.join(options.output, options.movieId);
    const govDir = path.join(movieDir, "governance");
    try {
      const rollup = generateRollup(govDir, options.movieId);
      console.log(`\n📊 SPEND ROLLUP FOR PRODUCTION: ${options.movieId} 📊`);
      console.log(`Total Spend: $${rollup.total_spend.toFixed(3)}`);
      console.log(
        `Finished Video Duration: ${rollup.finished_seconds.toFixed(1)}s`,
      );
      console.log(
        `Cost per Finished Second: $${rollup.cost_per_finished_second.toFixed(4)}/s`,
      );
      console.log(
        `Wasted Spend on Failed Gates: $${rollup.dollars_spent_on_failed_shots.toFixed(3)}\n`,
      );

      console.log("--- spend by phase ---");
      console.table(rollup.spend_by_phase);

      console.log("\n--- spend by scene ---");
      console.table(rollup.spend_by_scene);

      console.log("\n--- spend by provider ---");
      console.table(rollup.spend_by_provider);

      console.log("\n--- estimate vs actual comparison ---");
      const comp = rollup.estimate_vs_actual;
      console.log(`  Estimated: $${comp.estimated.toFixed(3)}`);
      console.log(`  Actual:    $${comp.actual.toFixed(3)}`);
      console.log(
        `  Difference: ${comp.difference_pct >= 0 ? "+" : ""}${comp.difference_pct.toFixed(1)}%`,
      );
      if (comp.tripwire_triggered) {
        console.warn(
          `\n⚠️  [tripwire] Warning: Spend exceeded estimate by >25%!`,
        );
      }
    } catch (e) {
      console.error(
        `❌ Failed to read ledger or generate rollup: ${(e as Error).message}`,
      );
    }
    safeExit(0);
  });

program
  .command("approve")
  .description("Approve a storyboard scene run from the command line")
  .requiredOption("-o, --output <dir>", "The output root directory", "./output")
  .requiredOption("--movie-id <id>", "ID of the movie production directory")
  .requiredOption("--scene <id>", "Scene ID to approve (e.g. scene_01)")
  .option(
    "--refine <shots>",
    "Comma separated list of shots to refine instead of approving",
  )
  .action(async (options) => {
    const movieDir = path.join(options.output, options.movieId);
    const govDir = path.join(movieDir, "governance");
    const appPath = path.join(govDir, "approvals.json");

    try {
      await fs.mkdir(govDir, { recursive: true });
      let approvals: any = {};
      try {
        const raw = await fs.readFile(appPath, "utf8");
        approvals = JSON.parse(raw);
      } catch {}

      if (options.refine) {
        const shots = options.refine
          .split(",")
          .map((s: string) => s.trim())
          .filter(Boolean);
        approvals[options.scene] = {
          status: "refine",
          approved_at: new Date().toISOString(),
          shots_to_refine: shots,
        };
        console.log(
          `✅ Storyboard scene "${options.scene}" marked for REFINEMENT of shots: ${shots.join(", ")}`,
        );
      } else {
        approvals[options.scene] = {
          status: "approved",
          approved_at: new Date().toISOString(),
          shots_to_refine: [],
        };
        console.log(`✅ Storyboard scene "${options.scene}" APPROVED!`);
      }

      await fs.writeFile(appPath, JSON.stringify(approvals, null, 2));
    } catch (e) {
      console.error(`❌ Failed to write approval: ${(e as Error).message}`);
      safeExit(1);
      return;
    }
    safeExit(0);
  });

program
  .command("coverage")
  .description("Print the coverage manifest details for a shot")
  .requiredOption("-o, --output <dir>", "The output root directory", "./output")
  .requiredOption("--movie-id <id>", "ID of the movie production directory")
  .requiredOption("--scene <id>", "Scene ID (e.g. scene_01)")
  .requiredOption("--shot <id>", "Shot ID (e.g. shot_01)")
  .action(async (options) => {
    const movieDir = path.join(options.output, options.movieId);
    const manifestPath = path.join(
      movieDir,
      "blocking_3d",
      options.scene,
      "shots",
      options.shot,
      "coverage",
      "coverage_manifest.json",
    );
    try {
      const raw = await fs.readFile(manifestPath, "utf8");
      const manifest = JSON.parse(raw);
      console.log(
        `\n📷 Coverage manifest for movie: ${options.movieId}, scene: ${options.scene}, shot: ${options.shot}\n`,
      );
      console.log(`Selected Camera: ${manifest.selected_camera}\n`);
      console.log("Available Cameras:");
      console.log(
        "--------------------------------------------------------------------------------",
      );
      console.log(
        `${"Camera Name".padEnd(25)} | ${"Type".padEnd(6)} | ${"Use For".padEnd(25)} | ${"In Frame"}`,
      );
      console.log(
        "--------------------------------------------------------------------------------",
      );
      for (const cam of manifest.cameras) {
        const selMarker = cam.is_selected ? " *" : "";
        const charNames =
          cam.characters_in_frame.map((c: any) => c.character_id).join(", ") ||
          "None";
        console.log(
          `${(cam.name + selMarker).padEnd(25)} | ${cam.type.padEnd(6)} | ${cam.use_for.join(", ").padEnd(25)} | ${charNames}`,
        );
      }
      console.log(
        "--------------------------------------------------------------------------------",
      );
    } catch (e) {
      console.error(
        `❌ Failed to read coverage manifest: ${(e as Error).message}`,
      );
      safeExit(1);
      return;
    }
    safeExit(0);
  });

program
  .command("export-prompts")
  .description(
    "Export prompts and references for manual generation in Google Gemini app (Ultra subscription)",
  )
  .requiredOption("--movie-id <id>", "ID of the movie production directory")
  .option("-o, --output <dir>", "The output root directory", "./output")
  .option("--scene <number>", "Scene number to export")
  .option("--shot <number>", "Shot number to export within the scene")
  .option(
    "--video-type <type>",
    "Video content type: movie (default), micro-drama",
    "movie",
  )
  .option(
    "--no-optimize-prompts",
    "Disable Gemini 3.7 prompt optimization for target generative models (enabled by default)",
  )
  .action(async (options) => {
    try {
      console.log(
        `📦 Exporting manual prompts for movie: ${options.movieId}...`,
      );
      const videoType = parseVideoType(options.videoType);
      const dirs = await exportPrompts({
        outputBaseDir: options.output,
        movieId: options.movieId,
        scene: options.scene,
        shot: options.shot,
        videoType,
        optimizePrompts: options.optimizePrompts !== false,
      });
      console.log(`✅ Successfully exported ${dirs.length} prompt kit(s).`);
    } catch (e) {
      console.error(`❌ Export prompts failed: ${(e as Error).message}`);
      safeExit(1);
      return;
    }
    safeExit(0);
  });

program
  .command("import-manual")
  .description(
    "Import manually generated image/video files back into the production pipeline",
  )
  .requiredOption("--movie-id <id>", "ID of the movie production directory")
  .requiredOption("--scene <number>", "Scene number of the shot")
  .requiredOption("--shot <number>", "Shot number within the scene")
  .option("-o, --output <dir>", "The output root directory", "./output")
  .option("--image <path>", "Path to manually generated start-frame image file")
  .option(
    "--end-image <path>",
    "Path to manually generated end-frame image file",
  )
  .option("--video <path>", "Path to manually generated video file")
  .option(
    "--comfy-url <url>",
    "ComfyUI URL for audio processing",
    "http://localhost:8188",
  )
  .option(
    "--skip-ambient",
    "Skip generating ambient audio tracks for shots",
    false,
  )
  .option(
    "--use-tts",
    "Force generating clean TTS speech instead of Chatterbox voice conversion",
    false,
  )
  .option(
    "--resume",
    "Automatically run downstream audio and shot assembly",
    false,
  )
  .action(async (options) => {
    try {
      if (!options.image && !options.endImage && !options.video) {
        console.error(
          "❌ Error: Please specify at least one of --image, --end-image, or --video to import.",
        );
        safeExit(1);
        return;
      }
      console.log(
        `📥 Importing manual asset(s) for movie: ${options.movieId}, scene: ${options.scene}, shot: ${options.shot}...`,
      );
      const result = await importManual({
        outputBaseDir: options.output,
        movieId: options.movieId,
        scene: options.scene,
        shot: options.shot,
        image: options.image,
        endImage: options.endImage,
        video: options.video,
        resume: options.resume,
        comfyUrl: options.comfyUrl,
        skipAmbient: options.skipAmbient,
        useTts: options.useTts,
      });
      console.log(
        `✅ Import complete! Sequence updated at ${result.movieSequencePath}`,
      );
    } catch (e) {
      console.error(`❌ Import manual failed: ${(e as Error).message}`);
      safeExit(1);
      return;
    }
    safeExit(0);
  });

function addSeriesVaultOptions<T extends Command>(cmd: T): T {
  return cmd
    .option(
      "--series-vault <dir>",
      "Shared vault directory for multi-episode character DNA, props, location plates, and voices (auto-uses output/series/<series_id>/vault when NSS declares == SERIES ==)",
    )
    .option(
      "--no-series-vault",
      "Disable auto-resolved series vault and isolate assets to output/<movie_id>/vault",
    );
}

function extractSeriesVaultOptions(options: Record<string, any>): {
  seriesVaultDir?: string;
  disableSeriesVault?: boolean;
} {
  return {
    seriesVaultDir:
      typeof options.seriesVault === "string" ? options.seriesVault : undefined,
    disableSeriesVault: options.seriesVault === false,
  };
}

// --- Director-Driven Workflow Commands ---
const directorCmd = program
  .command("director")
  .description(
    "Director-Driven workflow commands (human-in-the-loop with custom Blender set)",
  );

addSeriesVaultOptions(
  directorCmd
    .command("shotlist")
    .description(
      "Parse screenplay into a minimal shot list format (director_sequence.json)",
    )
    .requiredOption(
      "-i, --input <script.nss.md>",
      "Path to screenplay file (.nss.md)",
    )
    .option("-o, --output <dir>", "Output root directory", "./output")
    .option("--movie-id <id>", "Movie production ID")
    .option(
      "--blend <path>",
      "Optional Blender .blend set or JSON inventory path for set-aware ActionZone & prop validation",
    )
    .option(
      "--provider <provider>",
      "Default LLM provider for director reasoning: gemini (default), ollama (local RTX 4090), or ollama-cloud",
    )
    .option(
      "--model <spec>",
      "Workhorse LLM model or provider:model spec (e.g. gemini-helium, ollama:qwen4:35b-a3b-q4_K_M, ollama:mistral-large-4:cloud)",
    )
    .option(
      "--thinking-model <spec>",
      "Thinking/planning LLM model or provider:model spec (e.g. gemini-4-neon, ollama:kimi-k3.1-pro:cloud)",
    )
    .option(
      "--fast-model <spec>",
      "Fast LLM model or provider:model spec for shot/prop helpers",
    )
    .option(
      "--optimizer-provider <provider>",
      "Fast optimizer provider override: gemini, ollama, or ollama-cloud",
    )
    .option(
      "--decision-provider <provider>",
      "Tier-0 decision provider override: gemini or ollama",
    )
    .option(
      "--decision-model <model>",
      "Tier-0 decision model override (gemini-decision-2 or nimble)",
    )
    .option("--palette <string>", "Global visual style", "Cinematic")
    .option(
      "--cinematography-lock <string>",
      "Explicit verbatim cinematography, texture, and color-grade lock string (auto-generated by default)",
    )
    .option("--json", "Emit structured JSON output on stdout", false),
).action(async (options) => {
  await runDirectorCliAction(
    "shotlist",
    options.movieId || "unknown",
    Boolean(options.json),
    async () => {
      const llmBundle = resolveDirectorLlmBundle({
        provider: options.provider,
        model: options.model,
        thinkingModel: options.thinkingModel,
        fastModel: options.fastModel,
        optimizerProvider: options.optimizerProvider,
        decisionProvider: options.decisionProvider,
        decisionModel: options.decisionModel,
        skipQa: true,
        needsGeminiMedia: false,
      });
      const orchestrator = new DirectorOrchestrator(
        llmBundle.llmProvider,
        undefined,
        undefined,
        undefined,
        {
          outputDir: options.output,
          movieId: options.movieId,
          ...extractSeriesVaultOptions(options),
          llmProviderName: llmBundle.llmProviderName,
          model: llmBundle.model,
          thinkingProviderName: llmBundle.thinkingProviderName,
          thinkingModel: llmBundle.thinkingModel,
          thinkingLlmProvider: llmBundle.thinkingLlmProvider,
          fastProviderName: llmBundle.fastProviderName,
          fastModel: llmBundle.fastModel,
          fastLlmProvider: llmBundle.fastLlmProvider,
          decisionProvider: llmBundle.decisionProvider,
          decisionProviderType: llmBundle.decisionProviderType,
          decisionModel: llmBundle.decisionModel,
        },
      );

      const sequence = await orchestrator.generateShotList(options.input, {
        movieId: options.movieId,
        globalStyle: options.palette,
        cinematographyLock: options.cinematographyLock,
        blendPath: options.blend,
      });
      const totalShots = (sequence?.scenes || []).reduce(
        (sum, sc) => sum + (sc.shots?.length || 0),
        0,
      );
      return {
        movieId: sequence?.movie_id || options.movieId,
        data: {
          sequence_path: path.join(
            options.output,
            sequence?.movie_id || options.movieId || "",
            "director",
            "director_sequence.json",
          ),
          total_shots: totalShots,
          cinematography_lock: sequence?.metadata?.cinematography_lock,
        },
        humanSuccessMessage: "✅ Shot list generation complete!",
      };
    },
  );
});

addSeriesVaultOptions(
  directorCmd
    .command("setup")
    .description(
      "Automatically setup Blender set with character mannequins, cameras, and timeline markers",
    )
    .option(
      "--blend <path>",
      "Path to Blender .blend set file (comma-separated for multi-set, or auto-resolved from blender/sets/<set_id>.blend)",
    )
    .requiredOption("--movie-id <id>", "Movie production ID")
    .option("-o, --output <dir>", "Output root directory", "./output")
    .option(
      "--save-as <path>",
      "Path to save output .blend file (defaults to <output>/<movie-id>/director/<set_id>_staged.blend; the source set is never overwritten)",
    )
    .option(
      "--skip-preview-renders",
      "Skip rendering EEVEE per-shot QA preview frames during setup",
      false,
    )
    .option(
      "--preview-resolution <res>",
      "Resolution WxH for EEVEE QA preview renders",
      "640x360",
    )
    .option(
      "--render",
      "Chain full Cycles/EEVEE marker rendering (beauty, depth, id_pass, location_ref) in the same Blender invocation",
      false,
    )
    .option(
      "--render-engine <engine>",
      "Blender render engine when --render is passed: EEVEE or CYCLES",
      "CYCLES",
    )
    .option(
      "--resolution <res>",
      "Resolution WxH when --render is passed",
      "1920x1080",
    )
    .option(
      "--force-render",
      "Force re-render bypassing cache when --render is passed",
      false,
    )
    .option("--set <set_id>", "Stage only a specific standing set ID")
    .option("--json", "Emit structured JSON output on stdout", false),
).action(async (options) => {
  await runDirectorCliAction(
    "setup",
    options.movieId,
    Boolean(options.json),
    async () => {
      const apiKey = process.env.GEMINI_API_KEY || "";
      const llmProvider = new GeminiLLMProvider(apiKey);
      const orchestrator = new DirectorOrchestrator(
        llmProvider,
        undefined,
        undefined,
        undefined,
        {
          outputDir: options.output,
          movieId: options.movieId,
          ...extractSeriesVaultOptions(options),
          renderEngine: options.renderEngine,
          resolution: options.resolution,
          forceRender: options.forceRender,
        },
      );

      const dirPath = path.join(options.output, options.movieId, "director");
      const sequencePath = path.join(dirPath, "director_sequence.json");
      const sequence = DirectorSequenceSchema.parse(
        JSON.parse(await fs.readFile(sequencePath, "utf-8")),
      );

      const savedPath = await orchestrator.setupBlenderScene(
        options.blend,
        sequence,
        {
          saveAs: options.saveAs,
          skipPreviewRenders: options.skipPreviewRenders,
          previewResolution: options.previewResolution,
          render: options.render,
          renderEngine: options.renderEngine,
          renderResolution: options.resolution,
          forceRender: options.forceRender,
          ...(options.set ? { setId: options.set } : {}),
        },
      );
      return {
        data: { saved_blend: savedPath },
        humanSuccessMessage: `✅ Director set setup complete! Saved to: ${savedPath}`,
      };
    },
  );
});

directorCmd
  .command("render")
  .description(
    "Render Blender scene based on timeline markers bound to cameras",
  )
  .option(
    "--blend <path>",
    "Path to Blender .blend file with markers and cameras (auto-detected from movie directory or blender/sets/<set_id>.blend if omitted)",
  )
  .option("-o, --output <dir>", "Output root directory", "./output")
  .requiredOption("--movie-id <id>", "Movie production ID")
  .option(
    "--render-engine <engine>",
    "Blender render engine: EEVEE or CYCLES",
    "CYCLES",
  )
  .option("--resolution <res>", "Resolution WxH", "1920x1080")
  .option("--shot <id>", "Render only specific shot ID(s), comma-separated")
  .option("--shots <ids>", "Alias for --shot (comma-separated shot IDs)")
  .option("--force-render", "Force re-render bypassing cache", false)
  .option(
    "--previz-video",
    "Export 720p EEVEE previz.mp4 (<=10s, no audio) for animated shots (used by Omni video-edit mode)",
    false,
  )
  .option("--set <set_id>", "Render only a specific standing set ID")
  .option("--json", "Emit structured JSON output on stdout", false)
  .action(async (options) => {
    await runDirectorCliAction(
      "render",
      options.movieId,
      Boolean(options.json),
      async () => {
        const apiKey = process.env.GEMINI_API_KEY || "";
        const llmProvider = new GeminiLLMProvider(apiKey);
        const orchestrator = new DirectorOrchestrator(
          llmProvider,
          undefined,
          undefined,
          undefined,
          {
            outputDir: options.output,
            movieId: options.movieId,
            ...extractSeriesVaultOptions(options),
            renderEngine: options.renderEngine,
            resolution: options.resolution,
            forceRender: options.forceRender,
            exportPrevizVideo: Boolean(options.previzVideo),
          },
        );

        const movieDir = path.join(options.output, options.movieId);
        const dirPath = path.join(movieDir, "director");
        const sequencePath = path.join(dirPath, "director_sequence.json");
        const sequence = DirectorSequenceSchema.parse(
          JSON.parse(await fs.readFile(sequencePath, "utf-8")),
        );

        let blendPath: string | undefined = options.blend;
        if (!blendPath) {
          for (const manifestName of [
            "setup_manifest.json",
            "render_manifest.json",
          ]) {
            try {
              const rawMan = JSON.parse(
                await fs.readFile(path.join(dirPath, manifestName), "utf-8"),
              );
              if (
                rawMan?.staged_sets &&
                typeof rawMan.staged_sets === "object" &&
                Object.keys(rawMan.staged_sets).length > 1
              ) {
                blendPath = undefined;
                break;
              }
              if (
                rawMan?.blend_files &&
                typeof rawMan.blend_files === "object" &&
                Object.keys(rawMan.blend_files).length > 1
              ) {
                blendPath = undefined;
                break;
              }
              if (rawMan?.blend_file && fsSync.existsSync(rawMan.blend_file)) {
                blendPath = rawMan.blend_file;
                break;
              }
            } catch {
              // ignore
            }
          }
        }
        const uniqueSetIds = Array.from(
          new Set(
            (sequence.scenes || [])
              .map((sc) => sc.standing_set_id)
              .filter((id): id is string => Boolean(id)),
          ),
        );
        if (
          !blendPath &&
          uniqueSetIds.length <= 1 &&
          fsSync.existsSync(movieDir)
        ) {
          const entries = await fs.readdir(movieDir);
          const staged =
            entries.find((f) => f.endsWith("_staged.blend")) ||
            entries.find((f) => f.endsWith(".blend"));
          if (staged) {
            blendPath = path.join(movieDir, staged);
          }
        }

        const manifest = await orchestrator.renderFromBlender(
          blendPath,
          sequence,
          {
            shotId: options.shot || options.shots,
            ...(options.set ? { setId: options.set } : {}),
          },
        );
        return {
          data: {
            shots_rendered: manifest?.shots?.length ?? 0,
            manifest_path: path.join(dirPath, "render_manifest.json"),
          },
          humanSuccessMessage: "✅ Render phase complete!",
        };
      },
    );
  });

directorCmd
  .command("prune")
  .description(
    "Prune duplicate prop inserts and optional low-priority non-dialogue coverage from director_sequence.json and render_manifest.json",
  )
  .option("-o, --output <dir>", "Output root directory", "./output")
  .requiredOption("--movie-id <id>", "Movie production ID")
  .option(
    "--priority <level>",
    "Minimum editorial priority to keep for non-dialogue coverage: must, should, or all (default: must)",
    "must",
  )
  .option("--json", "Emit structured JSON output on stdout", false)
  .action(async (options) => {
    await runDirectorCliAction(
      "prune",
      options.movieId,
      Boolean(options.json),
      async () => {
        const apiKey = process.env.GEMINI_API_KEY || "";
        const llmProvider = new GeminiLLMProvider(apiKey);
        const minPriority = (options.priority || "must") as
          | "must"
          | "should"
          | "all";
        const orchestrator = new DirectorOrchestrator(
          llmProvider,
          undefined,
          undefined,
          undefined,
          {
            outputDir: options.output,
            movieId: options.movieId,
            minPriority,
          },
        );

        const result = await orchestrator.pruneMovieSequence(options.movieId, {
          minPriority,
        });
        return {
          data: {
            kept_count: result.keptCount,
            removed_shot_ids: result.removedShotIds,
          },
          humanSuccessMessage: `✅ Sequence pruning complete! Kept ${result.keptCount} shot(s), removed ${result.removedShotIds.length} shot(s)${result.removedShotIds.length > 0 ? `: ${result.removedShotIds.join(", ")}` : ""}.`,
        };
      },
    );
  });

addSeriesVaultOptions(
  directorCmd
    .command("storyboard")
    .description(
      "Generate video storyboard from Blender renders and TTS dialogue",
    )
    .option("-o, --output <dir>", "Output root directory", "./output")
    .requiredOption("--movie-id <id>", "Movie production ID")
    .option("--comfy-url <url>", "ComfyUI URL for Kokoro TTS", "http://localhost:8188")
    .option(
      "--tts-engine <engine>",
      "TTS engine (kokoro or gemini; auto-selects gemini when --table-read points to a Gemini table-read JSON, else kokoro)",
    )
    .option(
      "--tts-model <model>",
      "Gemini TTS model (gemini-3.8-flash-tts or gemini-3.8-flash-lite-tts)",
      "gemini-3.8-flash-tts",
    )
    .option(
      "--table-read <path>",
      "Path to an existing *_table_read.json file or directory to reuse clips, voices, and delivery tags",
    )
    .option(
      "--tag-mode <mode>",
      "Gemini TTS inline tagging mode (auto, llm, heuristic, none)",
      "auto",
    )
    .option(
      "--max-cost-usd <amount>",
      "Maximum USD spend cap across tagging and Gemini TTS synthesis",
      (val) => parseFloat(val),
    )
    .option(
      "--tts-concurrency <n>",
      "Max concurrent Gemini TTS requests (1-8)",
      (val) => parseInt(val, 10),
      4,
    )
    .option(
      "--gemini-voices-catalog <path>",
      "Path to cached Gemini Extended Voice Library catalog JSON",
      "references/gemini_tts_voices.json",
    )
    .option(
      "--refresh-gemini-voices",
      "Refresh the Gemini Extended Voice Library catalog via GET /v1beta/voices before casting",
      false,
    )
    .option(
      "--force-tts",
      "Force regenerating or re-importing speech.mp3 even if cached",
      false,
    )
    .option(
      "--priority <level>",
      "Minimum editorial priority to include (must, should, all)",
    )
    .option("--json", "Emit structured JSON output on stdout", false),
).action(async (options) => {
  await runDirectorCliAction(
    "storyboard",
    options.movieId,
    Boolean(options.json),
    async () => {
      const ttsEngineRaw =
        typeof options.ttsEngine === "string"
          ? options.ttsEngine.trim().toLowerCase()
          : undefined;
      if (ttsEngineRaw && ttsEngineRaw !== "kokoro" && ttsEngineRaw !== "gemini") {
        throw new Error(
          `Invalid --tts-engine "${options.ttsEngine}". Expected "kokoro" or "gemini".`,
        );
      }
      const tagModeRaw = String(options.tagMode || "auto").trim().toLowerCase();
      if (!["auto", "llm", "heuristic", "none"].includes(tagModeRaw)) {
        throw new Error(
          `Invalid --tag-mode "${options.tagMode}". Expected "auto", "llm", "heuristic", or "none".`,
        );
      }
      const maxCostUsd =
        typeof options.maxCostUsd === "number" && Number.isFinite(options.maxCostUsd)
          ? options.maxCostUsd
          : undefined;

      const apiKey = process.env.GEMINI_API_KEY || "";
      const llmProvider = new GeminiLLMProvider(apiKey);
      const orchestrator = new DirectorOrchestrator(
        llmProvider,
        undefined,
        undefined,
        undefined,
        {
          outputDir: options.output,
          movieId: options.movieId,
          ...extractSeriesVaultOptions(options),
          comfyUrl: ttsEngineRaw === "gemini" ? undefined : options.comfyUrl,
          minPriority: options.priority as
            | "must"
            | "should"
            | "all"
            | undefined,
          ttsEngine: ttsEngineRaw as "kokoro" | "gemini" | undefined,
          ttsModel: options.ttsModel,
          tableReadPath: options.tableRead,
          tagMode: tagModeRaw as "auto" | "llm" | "heuristic" | "none",
          maxCostUsd,
          ttsConcurrency: options.ttsConcurrency,
          geminiVoicesCatalog: options.geminiVoicesCatalog,
          refreshGeminiVoices: Boolean(options.refreshGeminiVoices),
          forceTts: Boolean(options.forceTts),
        },
      );

      const { sequence, manifest } = await loadDirectorSequenceAndManifest(
        options.output,
        options.movieId,
      );
      const result = await orchestrator.generateStoryboardDetailed(
        sequence,
        manifest,
      );
      return {
        data: {
          storyboard_path: result.storyboardPath,
          tts_engine: result.ttsEngine,
          tts_model: result.ttsModel ?? null,
          tag_mode: result.tagMode ?? null,
          reused_table_read_clips: result.reusedTableReadClips,
          cached_clips: result.cachedClips,
          synthesized_clips: result.synthesizedClips,
          tag_cost_usd: result.tagCostUsd,
          tts_cost_usd: result.ttsCostUsd,
          total_cost_usd: result.totalCostUsd,
          table_read_path: result.tableReadPath ?? null,
        },
        humanSuccessMessage: `✅ Storyboard complete: ${result.storyboardPath} (engine=${result.ttsEngine}, reused=${result.reusedTableReadClips}, cached=${result.cachedClips}, synthesized=${result.synthesizedClips}, cost=$${result.totalCostUsd.toFixed(4)})`,
      };
    },
  );
});

addSeriesVaultOptions(
  directorCmd
    .command("style")
    .description("Generate styled frame images using AI image model")
    .option("-o, --output <dir>", "Output root directory", "./output")
    .requiredOption("--movie-id <id>", "Movie production ID")
    .option(
      "--image-model <model>",
      "Image generation model: nano-banana-3 or gemini-nano-banana-3 (default, Gemini Nano Banana 3), nano-banana-2.1 or gemini-nano-banana-2.1 (Gemini Nano Banana 2.1), nano-banana-2 (Gemini 3.1 Flash Image), nano-banana-pro or gemini-3-pro-image (Gemini Pro), nano-banana-2-lite or gemini-3.1-flash-lite-image (Gemini Lite), flux-2-dev (local ComfyUI), qwen-image-2.1 (local ComfyUI), openai-gpt-image-2 (OpenAI)",
      "nano-banana-3",
    )
    .option(
      "--resolution <res>",
      "Image resolution (512, 1K, 2K, 4K; default: 2K, or 1K for nano-banana-2-lite; 512 supported by nano-banana-2, flux-2-dev, and qwen-image-2.1; qwen-image-2.1 supports up to 2K)",
    )
    .option(
      "--upscale <scale>",
      "Upscale factor for generated images using local ComfyUI RTX Super Resolution (e.g., 2 for 2x)",
      (val) => parseFloat(val),
    )
    .option(
      "--comfy-url <url>",
      "ComfyUI URL for upscaling and local models",
      process.env.COMFYUI_URL || process.env.COMFY_URL || "http://localhost:8188",
    )
    .option(
      "--no-comfy-free-cache",
      "Disable per-pass ComfyUI /free cache clearing (lets ComfyUI manage memory natively; retries still clear VRAM)",
    )
    .option("--shot <id>", "Style only specific shot ID(s), comma-separated")
    .option("--shots <ids>", "Alias for --shot (comma-separated shot IDs)")
    .option(
      "--priority <level>",
      "Minimum editorial priority to style (must, should, all)",
    )
    .option(
      "--force-render",
      "Force re-generating styled keyframe images even if cached",
    )
    .option("--force-style", "Alias for --force-render")
    .option("--force", "Alias for --force-render")
    .option(
      "--no-optimize-prompts",
      "Disable Gemini 3.7 prompt optimization for target generative models (enabled by default)",
    )
    .option(
      "--interactive",
      "Interactive styling mode: pause after each turn step to verify or retry the image",
      false,
    )
    .option(
      "--qa",
      "Enable automated Visual QA gate and hard-invariant validation (enabled by default)",
      true,
    )
    .option("--no-qa", "Disable automated Visual QA gate")
    .option(
      "--no-decision-qa",
      "Disable Tier-0 Gemini Decision 1 pre-gate for Visual QA",
    )
    .option(
      "--qa-provider <provider>",
      "Visual QA provider: gemini (default), ollama (qwen4:35b-a3b-q4_K_M), ollama-cloud, or comfyui (local Qwen 3.5)",
    )
    .option(
      "--qa-model <model>",
      "Specific model or provider:model spec for Visual QA",
    )
    .option(
      "--provider <provider>",
      "Default LLM provider for optimization/QA: gemini (default), ollama (local RTX 4090), or ollama-cloud",
    )
    .option(
      "--model <spec>",
      "Optional workhorse LLM model or provider:model spec",
    )
    .option(
      "--fast-model <name>",
      "Fast/low-cost model or provider:model spec for per-shot prompt optimization and prop matching",
    )
    .option(
      "--optimizer-provider <provider>",
      "Prompt optimizer provider: gemini, ollama (local qwen4:35b-a3b-q4_K_M), or ollama-cloud",
    )
    .option(
      "--decision-provider <provider>",
      "Tier-0 decision provider override: gemini or ollama",
    )
    .option(
      "--decision-model <model>",
      "Tier-0 decision model override (gemini-decision-2 or nimble)",
    )
    .option(
      "--style-passes <passes>",
      "Style pass mode: auto (collapse single-character coverage to 1-2 passes), 1, 2, or 3",
      "auto",
    )
    .option(
      "--batch",
      "Use Gemini Batch API for 50% lower Nano Banana image costs (async; Wave 0 anchors run real-time if <4 shots, batched if >=4)",
    )
    .option(
      "--no-batch",
      "Force real-time Nano Banana image requests even when DIRECTOR_STYLE_BATCH=1 is set",
    )
    .option(
      "--batch-min-size <number>",
      "Minimum queued requests to submit a Batch API job; smaller flushes fall back to real-time (default: 2)",
      (val) => parseInt(val, 10),
      2,
    )
    .option(
      "--skip-assets",
      "Skip auto-generating missing vault DNA/prop sheets",
      false,
    )
    .option(
      "--skip-location-ref",
      "Skip regenerating location_ref_realistic.png",
      false,
    )
    .option("--json", "Emit structured JSON output on stdout", false),
).action(async (options) => {
  await runDirectorCliAction(
    "style",
    options.movieId,
    Boolean(options.json),
    async () => {
      const forceRender = !!(
        options.forceRender ||
        options.forceStyle ||
        options.force
      );
      const interactive = !!options.interactive;
      const imageModel = validateImageModel(options.imageModel);
      const imageResolution = validateImageModelResolution(
        imageModel,
        options.resolution,
      );
      const isNonGeminiImage =
        isLocalImageModel(imageModel) || isOpenAIImageModel(imageModel);
      const envBatchDefault =
        process.env.DIRECTOR_STYLE_BATCH === "1" &&
        !interactive &&
        !(options.shot || options.shots) &&
        !isNonGeminiImage;
      const requestedBatch =
        options.batch !== undefined ? Boolean(options.batch) : envBatchDefault;
      const batchMinSize =
        typeof options.batchMinSize === "number" &&
        !Number.isNaN(options.batchMinSize)
          ? options.batchMinSize
          : 2;
      if (requestedBatch && interactive) {
        throw new Error("--batch cannot be combined with --interactive mode.");
      }
      if (!Number.isInteger(batchMinSize) || batchMinSize < 1) {
        throw new Error("--batch-min-size must be a positive integer (>= 1).");
      }
      const parsedStylePasses: "auto" | 1 | 2 | 3 =
        options.stylePasses === "1" || options.stylePasses === 1
          ? 1
          : options.stylePasses === "2" || options.stylePasses === 2
            ? 2
            : options.stylePasses === "3" || options.stylePasses === 3
              ? 3
              : "auto";
      let effectiveBatch = requestedBatch;
      if (effectiveBatch && isNonGeminiImage) {
        if (options.batch === true) {
          console.warn(
            `⚠️ --batch only applies to Gemini Nano Banana image models (selected: ${imageModel}); falling back to standard execution.`,
          );
        }
        effectiveBatch = false;
      }
      const llmBundle = resolveDirectorLlmBundle({
        provider: options.provider,
        model: options.model,
        fastModel: options.fastModel,
        optimizerProvider: options.optimizerProvider,
        qaProvider: options.qaProvider,
        qaModel: options.qaModel,
        decisionProvider: options.decisionProvider,
        decisionModel: options.decisionModel,
        skipWorkhorse: true,
        skipThinking: true,
        skipFast: options.optimizePrompts === false,
        skipQa: options.qa === false,
        needsGeminiMedia: !isNonGeminiImage,
      });
      const orchestrator = new DirectorOrchestrator(
        llmBundle.llmProvider,
        undefined,
        undefined,
        undefined,
        {
          outputDir: options.output,
          movieId: options.movieId,
          ...extractSeriesVaultOptions(options),
          imageModel,
          resolution: imageResolution,
          upscale: options.upscale,
          comfyUrl: options.comfyUrl,
          comfyFreeCache: options.comfyFreeCache,
          forceRender,
          optimizePrompts: options.optimizePrompts !== false,
          llmProviderName: llmBundle.llmProviderName,
          model: llmBundle.model,
          fastProviderName: llmBundle.fastProviderName,
          fastModel: llmBundle.fastModel,
          fastLlmProvider: llmBundle.fastLlmProvider,
          interactive,
          minPriority: options.priority as
            | "must"
            | "should"
            | "all"
            | undefined,
          qaEnabled: options.qa !== false,
          qaProvider: llmBundle.qaProvider,
          qaModel: llmBundle.qaModel,
          qaDecisionGate: options.decisionQa === false ? false : undefined,
          decisionProvider:
            options.decisionQa === false
              ? undefined
              : llmBundle.decisionProvider,
          decisionProviderType: llmBundle.decisionProviderType,
          decisionModel: llmBundle.decisionModel,
          stylePasses: parsedStylePasses,
          batch: effectiveBatch,
          batchMinSize,
        },
      );

      const { sequence, manifest } = await loadDirectorSequenceAndManifest(
        options.output,
        options.movieId,
      );

      await orchestrator.generateStyle(sequence, manifest, {
        shotId: options.shot || options.shots,
        forceRender,
        interactive,
        upscale: options.upscale,
        stylePasses: parsedStylePasses,
        batch: effectiveBatch,
        batchMinSize,
        ...(options.skipAssets ? { skipAssets: true } : {}),
        ...(options.skipLocationRef ? { skipLocationRef: true } : {}),
      });
      const qaSummary = collectStyleQaSummary(
        path.join(options.output, options.movieId, "director"),
        sequence,
        manifest,
        {
          shotId: options.shot || options.shots,
          outputDir: options.output,
          imageModel,
          resolution: imageResolution,
          stylePasses: parsedStylePasses,
        },
      );
      return {
        data: {
          shot_filter: options.shot || options.shots || null,
          image_model: imageModel,
          resolution: imageResolution,
          qa_summary: qaSummary,
        },
        humanSuccessMessage:
          qaSummary.flagged_shots.length > 0
            ? `✅ Styling phase complete (${qaSummary.qa_failed} QA-flagged frame(s); see recommended retry command above).`
            : "✅ Styling phase complete!",
      };
    },
  );
});

addSeriesVaultOptions(
  directorCmd
    .command("motion")
    .description(
      "Generate AI video clips, dialogue audio, and final assembled movie",
    )
    .option("-o, --output <dir>", "Output root directory", "./output")
    .requiredOption("--movie-id <id>", "Movie production ID")
    .option(
      "--video-model <model>",
      "Video generation model (ltx-2.3, ltx-2.5, minimax-h3, veo-3.1-fast, gemini-omni-1.2-flash, gemini-omni-1.2-flash, etc.)",
      "ltx-2.3",
    )
    .option(
      "--silent-video-model <model>",
      "Video generation model to use for silent inserts, reaction cutaways, and non-dialogue shots (e.g. ltx-2.5 locally)",
    )
    .option("--cutaway-video-model <model>", "Alias for --silent-video-model")
    .option(
      "--video-resolution <res>",
      "Video output resolution (360p, 720p, 1080p, 1440p, 4k)",
      "720p",
    )
    .option(
      "--video-upscale <scale>",
      "Upscale factor for generated videos using ComfyUI (rtx: e.g. 2 for 2x; relayvsr: fixed 4x, <=15s per pass with auto-chunking)",
      (val) => parseFloat(val),
    )
    .option("--upscale <scale>", "Alias for --video-upscale", (val) =>
      parseFloat(val),
    )
    .option(
      "--video-upscaler <engine>",
      `Video upscaler engine: ${VALID_VIDEO_UPSCALERS.join(" or ")} (default: rtx)`,
    )
    .option(
      "--upscale-stage <stage>",
      "When to apply --video-upscale: shot (per-shot) or final (once on concatenated cut before --lens-pass)",
      "shot",
    )
    .option(
      "--lens-pass <preset>",
      `Unified finishing optical lens pass on final movie (${VALID_LENS_PASS_PRESETS.join(", ")})`,
      "none",
    )
    .option(
      "--previz-video",
      "Use exported EEVEE previz.mp4 for Omni photo+video editing on animated shots",
      false,
    )
    .option(
      "--comfy-url <url>",
      "ComfyUI URL for TTS",
      process.env.COMFYUI_URL || process.env.COMFY_URL || "http://localhost:8188",
    )
    .option("--skip-ambient", "Skip ambient audio generation", false)
    .option(
      "--shot <id>",
      "Generate motion only for specific shot ID(s), comma-separated",
    )
    .option("--shots <ids>", "Alias for --shot (comma-separated shot IDs)")
    .option(
      "--priority <level>",
      "Minimum editorial priority to generate/assemble (must, should, all)",
    )
    .option(
      "--use-tts",
      "Force standalone TTS instead of native audio or voice conversion",
      false,
    )
    .option(
      "--use-vc",
      "Run Chatterbox voice conversion on video audio stream",
      false,
    )
    .option(
      "--tag-mode <mode>",
      "Gemini TTS inline vocal/pause tagging mode for Omni/LTX 2.5 dialogue (auto, llm, heuristic, none)",
      "auto",
    )
    .option(
      "--table-read <path>",
      "Path to an existing *_table_read.json file or directory to reuse inline dialogue tags and delivery style",
    )
    .option(
      "--no-auto-trim",
      "Disable automatic silence-detection trimming on voice-converted dialogue video clips",
    )
    .option(
      "--no-optimize-prompts",
      "Disable Gemini 3.7 prompt optimization for target generative models (enabled by default)",
    )
    .option(
      "--provider <provider>",
      "Default LLM provider for optimization/QA: gemini (default), ollama (local RTX 4090), or ollama-cloud",
    )
    .option(
      "--fast-model <name>",
      "Fast/low-cost model or provider:model spec for per-shot prompt optimization and prop matching",
    )
    .option(
      "--optimizer-provider <provider>",
      "Prompt optimizer provider: gemini, ollama (local qwen4:35b-a3b-q4_K_M), or ollama-cloud",
    )
    .option("--qa", "Enable Video QA gate (enabled by default)", true)
    .option("--no-qa", "Disable Video QA gate")
    .option("--no-decision-qa", "Disable Tier-0 decision pre-gate for Video QA")
    .option(
      "--qa-provider <provider>",
      "Video QA provider: gemini, ollama, ollama-cloud, or comfyui (local Qwen 3.5)",
    )
    .option("--qa-model <model>", "Video QA model or provider:model spec")
    .option(
      "--decision-provider <provider>",
      "Tier-0 decision provider override: gemini or ollama",
    )
    .option("--decision-model <model>", "Tier-0 decision model override")
    .option(
      "--no-assemble-movie",
      "Skip full-movie final_movie.mp4 concatenation when regenerating a single --shot",
    )
    .option("--no-level-dialogue", "Disable per-clip active-RMS dialogue leveling (-18 dBFS)")
    .option("--no-master-audio", "Disable final two-pass BS.1770-4 audio mastering")
    .option("--target-lufs <db>", "Integrated loudness target in LUFS (default -16.5)", parseFloat, -16.5)
    .option("--ceiling-dbtp <db>", "True-peak ceiling in dBTP (default -1.6)", parseFloat, -1.6)
    .option(
      "--deflicker <mode>",
      `Cut-aware per-shot FFmpeg deflicker mode (${VALID_DEFLICKER_MODES.join("|")})`,
      "auto",
    )
    .option("--no-match-shots", "Disable per-scene post-video exposure/WB shot matching")
    .option(
      "--match-shots-strength <n>",
      "Strength for per-scene shot color matching (0..1)",
      parseFloat,
      0.75,
    )
    .option("--no-video-signal-qa", "Disable deterministic pre-VLM video signal QA gate")
    .option("--json", "Emit structured JSON output on stdout", false),
).action(async (options) => {
  await runDirectorCliAction(
    "motion",
    options.movieId,
    Boolean(options.json),
    async () => {
      const videoModel = options.videoModel as VideoModel;
      const silentVideoModel = (options.silentVideoModel ||
        options.cutawayVideoModel) as VideoModel | undefined;
      const videoResolution = (options.videoResolution ||
        "720p") as VideoResolution;
      const tagModeRaw = String(options.tagMode || "auto").trim().toLowerCase();
      if (!["auto", "llm", "heuristic", "none"].includes(tagModeRaw)) {
        throw new Error(
          `Invalid --tag-mode "${options.tagMode}". Expected "auto", "llm", "heuristic", or "none".`,
        );
      }
      const tagMode = tagModeRaw as "auto" | "llm" | "heuristic" | "none";
      const lensPassRaw = String(options.lensPass || "none").trim();
      if (!isValidLensPassPreset(lensPassRaw)) {
        throw new Error(
          `Invalid --lens-pass preset "${lensPassRaw}". Valid presets: ${VALID_LENS_PASS_PRESETS.join(", ")}`,
        );
      }
      const lensPass: LensPassPreset = lensPassRaw;
      const videoUpscaleConfig = parseVideoUpscaleCliOptions(options, true);
      const upscaleStage: "shot" | "final" =
        String(options.upscaleStage || "shot").trim().toLowerCase() === "final"
          ? "final"
          : "shot";
      const needsGeminiVideo =
        isVeoModel(videoModel) ||
        isGeminiOmniModel(videoModel) ||
        Boolean(
          silentVideoModel &&
          (isVeoModel(silentVideoModel) || isGeminiOmniModel(silentVideoModel)),
        );
      const llmBundle = resolveDirectorLlmBundle({
        provider: options.provider,
        fastModel: options.fastModel,
        optimizerProvider: options.optimizerProvider,
        qaProvider: options.qaProvider,
        qaModel: options.qaModel,
        decisionProvider: options.decisionProvider,
        decisionModel: options.decisionModel,
        skipWorkhorse: true,
        skipThinking: true,
        skipFast: options.optimizePrompts === false && tagMode !== "llm",
        skipQa: options.qa === false,
        needsGeminiMedia: needsGeminiVideo,
      });
      const apiKey = process.env.GEMINI_API_KEY || "";

      const videoProvider = buildDirectorVideoProvider(
        apiKey,
        videoModel,
        videoResolution,
        options.output,
        options.comfyUrl,
      );
      const silentVideoProvider = silentVideoModel
        ? buildDirectorVideoProvider(
            apiKey,
            silentVideoModel,
            videoResolution,
            options.output,
            options.comfyUrl,
          )
        : undefined;
      if (silentVideoModel) {
        console.log(
          `🎥 Silent/Cutaway Video Model: ${silentVideoModel} (used for non-dialogue inserts & reaction cutaways)`,
        );
      }

      const audioProvider = new ComfyAudioProvider({
        url: options.comfyUrl,
        output_path: path.join(options.output, "comfy_assets"),
        mmaudio: {
          path: "/home/leon/MMAudio",
          venv_path: "/home/leon/mmaudioenv",
        },
      });

      const orchestrator = new DirectorOrchestrator(
        llmBundle.llmProvider,
        undefined,
        audioProvider,
        videoProvider,
        {
          outputDir: options.output,
          movieId: options.movieId,
          ...extractSeriesVaultOptions(options),
          videoModel,
          silentVideoModel,
          silentVideoProvider,
          videoResolution,
          videoUpscale: videoUpscaleConfig.videoUpscale,
          ...(videoUpscaleConfig.videoUpscaler
            ? { videoUpscaler: videoUpscaleConfig.videoUpscaler }
            : {}),
          upscaleStage,
          lensPass,
          exportPrevizVideo: Boolean(options.previzVideo),
          comfyUrl: options.comfyUrl,
          skipAmbient: options.skipAmbient,
          optimizePrompts: options.optimizePrompts !== false,
          llmProviderName: llmBundle.llmProviderName,
          model: llmBundle.model,
          fastProviderName: llmBundle.fastProviderName,
          fastModel: llmBundle.fastModel,
          fastLlmProvider: llmBundle.fastLlmProvider,
          qaEnabled: options.qa !== false,
          qaProvider: llmBundle.qaProvider,
          qaModel: llmBundle.qaModel,
          qaDecisionGate: options.decisionQa === false ? false : undefined,
          decisionProvider:
            options.decisionQa === false
              ? undefined
              : llmBundle.decisionProvider,
          decisionProviderType: llmBundle.decisionProviderType,
          decisionModel: llmBundle.decisionModel,
          useTts: options.useTts,
          useVc: options.useVc,
          tagMode,
          ...(options.tableRead ? { tableReadPath: options.tableRead } : {}),
          autoTrim: options.autoTrim !== false,
          levelDialogue: options.levelDialogue !== false,
          masterAudio: options.masterAudio !== false,
          ...(typeof options.targetLufs === "number" && Number.isFinite(options.targetLufs)
            ? { targetLufs: options.targetLufs }
            : {}),
          ...(typeof options.ceilingDbtp === "number" && Number.isFinite(options.ceilingDbtp)
            ? { ceilingDbtp: options.ceilingDbtp }
            : {}),
          deflicker: (() => {
            const raw = String(options.deflicker || "auto").trim().toLowerCase();
            if (!isValidDeflickerMode(raw)) {
              throw new Error(
                `Invalid --deflicker mode "${options.deflicker}". Valid modes: ${VALID_DEFLICKER_MODES.join(", ")}`,
              );
            }
            return raw as DeflickerMode;
          })(),
          matchShots: options.matchShots !== false,
          ...(typeof options.matchShotsStrength === "number" && Number.isFinite(options.matchShotsStrength)
            ? { matchShotsStrength: options.matchShotsStrength }
            : {}),
          videoSignalQa: options.videoSignalQa !== false,
          minPriority: options.priority as
            | "must"
            | "should"
            | "all"
            | undefined,
        },
      );

      const { sequence, manifest } = await loadDirectorSequenceAndManifest(
        options.output,
        options.movieId,
      );
      const motionOpts = {
        shotId: options.shot || options.shots,
        videoUpscale: videoUpscaleConfig.videoUpscale,
        ...(videoUpscaleConfig.videoUpscaler
          ? { videoUpscaler: videoUpscaleConfig.videoUpscaler }
          : {}),
        upscaleStage,
        lensPass,
        previzVideo: Boolean(options.previzVideo),
        assembleMovie: options.assembleMovie,
        tagMode,
        levelDialogue: options.levelDialogue !== false,
        masterAudio: options.masterAudio !== false,
        ...(typeof options.targetLufs === "number" && Number.isFinite(options.targetLufs)
          ? { targetLufs: options.targetLufs }
          : {}),
        ...(typeof options.ceilingDbtp === "number" && Number.isFinite(options.ceilingDbtp)
          ? { ceilingDbtp: options.ceilingDbtp }
          : {}),
        deflicker: String(options.deflicker || "auto").trim().toLowerCase() as DeflickerMode,
        matchShots: options.matchShots !== false,
        ...(typeof options.matchShotsStrength === "number" && Number.isFinite(options.matchShotsStrength)
          ? { matchShotsStrength: options.matchShotsStrength }
          : {}),
        videoSignalQa: options.videoSignalQa !== false,
        ...(options.tableRead ? { tableReadPath: options.tableRead } : {}),
      };

      if (
        options.json &&
        typeof orchestrator.generateMotionDetailed === "function"
      ) {
        const detailed = await orchestrator.generateMotionDetailed(
          sequence,
          manifest,
          motionOpts,
        );
        const allTargetFailed =
          detailed.failedShots.length > 0 &&
          detailed.assembledShots.length === 0;
        return {
          ok: !allTargetFailed,
          data: {
            final_movie_path: detailed.finalMoviePath,
            assembled_shots: detailed.assembledShots,
            tag_mode: detailed.tagMode ?? tagMode,
          },
          failed_shots: detailed.failedShots.map((f) => ({
            shot_id: f.shot_id,
            phase: "motion",
            error: f.error,
          })),
          humanSuccessMessage: `✅ Motion phase complete! Final movie assembled at: ${detailed.finalMoviePath}`,
        };
      }

      const finalMoviePath = await orchestrator.generateMotion(
        sequence,
        manifest,
        motionOpts,
      );
      return {
        data: { final_movie_path: finalMoviePath },
        humanSuccessMessage: `✅ Motion phase complete! Final movie assembled at: ${finalMoviePath}`,
      };
    },
  );
});

directorCmd
  .command("export-prompts")
  .description(
    "Export prompts and 3D reference files for manual generation in Director workflow",
  )
  .requiredOption("--movie-id <id>", "ID of the movie production directory")
  .option("-o, --output <dir>", "The output root directory", "./output")
  .option("--scene <number>", "Scene number to export")
  .option("--shot <number>", "Shot number to export")
  .option(
    "--image-model <model>",
    "Target image generation model for prompt optimization",
    "nano-banana-3",
  )
  .option(
    "--video-model <model>",
    "Target video generation model for prompt optimization",
    "veo-3.1-fast",
  )
  .option(
    "--silent-video-model <model>",
    "Target video generation model for silent inserts, reaction cutaways, and non-dialogue shots",
  )
  .option("--cutaway-video-model <model>", "Alias for --silent-video-model")
  .option(
    "--no-optimize-prompts",
    "Disable Gemini 3.7 prompt optimization for target generative models (enabled by default)",
  )
  .action(async (options) => {
    try {
      console.log(
        `📦 Exporting director manual prompt kits for movie: ${options.movieId}...`,
      );
      const dirs = await directorExportPrompts({
        outputBaseDir: options.output,
        movieId: options.movieId,
        scene: options.scene,
        shot: options.shot,
        imageModel: validateImageModel(options.imageModel),
        videoModel: options.videoModel as VideoModel,
        silentVideoModel: (options.silentVideoModel ||
          options.cutawayVideoModel) as VideoModel | undefined,
        optimizePrompts: options.optimizePrompts !== false,
      });
      console.log(
        `✅ Successfully exported ${dirs.length} director prompt kit(s).`,
      );
    } catch (e) {
      console.error(
        `❌ Director export-prompts failed: ${(e as Error).message}`,
      );
      safeExit(1);
      return;
    }
    safeExit(0);
  });

directorCmd
  .command("import-manual")
  .description(
    "Import manually generated image/video files back into the director production pipeline",
  )
  .requiredOption("--movie-id <id>", "ID of the movie production directory")
  .requiredOption("--shot <id>", "Shot number or ID within the scene")
  .option("--scene <number>", "Scene number of the shot")
  .option("-o, --output <dir>", "The output root directory", "./output")
  .option(
    "--image <path>",
    "Path to manually generated styled start-frame image file",
  )
  .option(
    "--mid-image <path>",
    "Path to manually generated styled midpoint-frame image file",
  )
  .option(
    "--end-image <path>",
    "Path to manually generated styled end-frame image file",
  )
  .option("--video <path>", "Path to manually generated video file")
  .option(
    "--comfy-url <url>",
    "ComfyUI URL for audio processing",
    "http://localhost:8188",
  )
  .option(
    "--skip-ambient",
    "Skip generating ambient audio tracks for shots",
    false,
  )
  .option(
    "--use-tts",
    "Force generating clean TTS speech instead of Chatterbox voice conversion",
    false,
  )
  .option(
    "--resume",
    "Automatically run downstream audio and shot assembly",
    false,
  )
  .action(async (options) => {
    try {
      if (
        !options.image &&
        !options.midImage &&
        !options.endImage &&
        !options.video
      ) {
        console.error(
          "❌ Error: Please specify at least one of --image, --mid-image, --end-image, or --video to import.",
        );
        safeExit(1);
        return;
      }
      console.log(
        `📥 Importing director manual asset(s) for movie: ${options.movieId}, shot: ${options.shot}...`,
      );
      const result = await directorImportManual({
        outputBaseDir: options.output,
        movieId: options.movieId,
        scene: options.scene,
        shot: options.shot,
        image: options.image,
        midImage: options.midImage,
        endImage: options.endImage,
        video: options.video,
        resume: options.resume,
        comfyUrl: options.comfyUrl,
        skipAmbient: options.skipAmbient,
        useTts: options.useTts,
      });
      console.log(
        `✅ Import complete! Manifest updated at ${result.renderManifestPath}`,
      );
    } catch (e) {
      console.error(
        `❌ Director import-manual failed: ${(e as Error).message}`,
      );
      safeExit(1);
      return;
    }
    safeExit(0);
  });

directorCmd
  .command("edl")
  .description(
    "Export OpenTimelineIO (.otio) and Final Cut Pro XML (.fcpxml) timelines for DaVinci Resolve / Premiere",
  )
  .requiredOption("--movie-id <id>", "Movie production ID")
  .option("-o, --output <dir>", "Output root directory", "./output")
  .option("--json", "Emit structured JSON output on stdout", false)
  .action(async (options) => {
    await runDirectorCliAction(
      "edl",
      options.movieId,
      Boolean(options.json),
      async () => {
        const dirPath = path.join(options.output, options.movieId, "director");
        const sequencePath = path.join(dirPath, "director_sequence.json");
        const manifestPath = path.join(dirPath, "render_manifest.json");

        const sequence = DirectorSequenceSchema.parse(
          JSON.parse(await fs.readFile(sequencePath, "utf-8")),
        );
        let manifest: RenderManifest | undefined;
        if (fsSync.existsSync(manifestPath)) {
          manifest = RenderManifestSchema.parse(
            JSON.parse(await fs.readFile(manifestPath, "utf-8")),
          );
        }

        const edl = buildEDL(sequence, manifest ? [manifest] : undefined);
        const edlPath = path.join(dirPath, "edl.json");
        const otioPath = path.join(dirPath, "timeline.otio");
        const fcpxmlPath = path.join(dirPath, "timeline.fcpxml");

        await fs.writeFile(edlPath, JSON.stringify(edl, null, 2));
        await fs.writeFile(otioPath, exportOTIO(edl));
        await fs.writeFile(fcpxmlPath, exportFCPXML(edl));

        return {
          data: {
            edl_path: edlPath,
            otio_path: otioPath,
            fcpxml_path: fcpxmlPath,
          },
          humanSuccessMessage: `✅ Timeline export complete:\n   - EDL: ${edlPath}\n   - OTIO: ${otioPath}\n   - FCPXML: ${fcpxmlPath}`,
        };
      },
    );
  });

addSeriesVaultOptions(
  directorCmd
    .command("edit")
    .description(
      "Automated Rough-Cut Editor: lock dialogue spine on V1/A1, convert reactions & prop inserts into V2 B-roll cutaways, auto-trim silence handles, and export edited_movie.mp4 + multi-track .otio / .fcpxml",
    )
    .requiredOption("--movie-id <id>", "Movie production ID")
    .option("-o, --output <dir>", "Output root directory", "./output")
    .option(
      "--pre-handle <sec>",
      "Pre-speech silence handle in seconds",
      parseFloat,
      0.25,
    )
    .option(
      "--post-handle <sec>",
      "Post-speech silence handle in seconds",
      parseFloat,
      0.35,
    )
    .option(
      "--keep-duplicates",
      "Keep duplicate static coverage shots in the timeline",
      false,
    )
    .option(
      "--keep-transitions",
      "Keep silent camera transition shots on the V1 spine",
      false,
    )
    .option(
      "--no-auto-trim",
      "Disable silence handle auto-trimming on dialogue clips",
    )
    .option(
      "--crossfade-ms <ms>",
      "Boundary audio crossfade smoothing duration in milliseconds across V1 spine cuts",
      parseFloat,
      180,
    )
    .option("--skip-music", "Skip mixing scene score from audio/sound_manifest.json", false)
    .option("--skip-room-tone", "Skip mixing scene room tone from audio/sound_manifest.json", false)
    .option("--music-volume <vol>", "Playback volume multiplier for scene score (default 0.30)", parseFloat)
    .option("--no-duck-music", "Disable sidechain ducking of music under dialogue/SFX")
    .option(
      "--lens-pass <preset>",
      `Unified finishing optical lens pass applied in the single segment encode (${VALID_LENS_PASS_PRESETS.join(", ")})`,
      "none",
    )
    .option(
      "--deflicker <mode>",
      `Cut-aware per-shot FFmpeg deflicker mode (${VALID_DEFLICKER_MODES.join("|")})`,
      "auto",
    )
    .option("--no-match-shots", "Disable per-scene exposure/WB shot matching")
    .option(
      "--match-shots-strength <n>",
      "Strength for per-scene shot color matching (0..1)",
      parseFloat,
      0.75,
    )
    .option("--no-master-audio", "Disable final two-pass BS.1770-4 audio mastering")
    .option("--target-lufs <db>", "Integrated loudness target in LUFS (default -16.5)", parseFloat, -16.5)
    .option("--ceiling-dbtp <db>", "True-peak ceiling in dBTP (default -1.6)", parseFloat, -1.6)
    .option(
      "--dry-run",
      "Compute multi-track EDL, OTIO, and FCPXML without rendering edited_movie.mp4",
      false,
    )
    .option("--json", "Emit structured JSON output on stdout", false),
).action(async (options) => {
  await runDirectorCliAction(
    "edit",
    options.movieId,
    Boolean(options.json),
    async () => {
      const lensPassRaw = String(options.lensPass || "none").trim();
      if (!isValidLensPassPreset(lensPassRaw)) {
        throw new Error(
          `Invalid --lens-pass preset "${lensPassRaw}". Valid presets: ${VALID_LENS_PASS_PRESETS.join(", ")}`,
        );
      }
      const deflickerRaw = String(options.deflicker || "auto").trim().toLowerCase();
      if (!isValidDeflickerMode(deflickerRaw)) {
        throw new Error(
          `Invalid --deflicker mode "${options.deflicker}". Valid modes: ${VALID_DEFLICKER_MODES.join(", ")}`,
        );
      }
      const dirPath = path.join(options.output, options.movieId, "director");
      const sequencePath = path.join(dirPath, "director_sequence.json");
      const manifestPath = path.join(dirPath, "render_manifest.json");

      const sequence = DirectorSequenceSchema.parse(
        JSON.parse(await fs.readFile(sequencePath, "utf-8")),
      );
      let manifest: RenderManifest | undefined;
      if (fsSync.existsSync(manifestPath)) {
        manifest = RenderManifestSchema.parse(
          JSON.parse(await fs.readFile(manifestPath, "utf-8")),
        );
      }

      const orchestrator = new DirectorOrchestrator({
        outputDir: options.output,
        movieId: options.movieId,
        ...extractSeriesVaultOptions(options),
      } as any);

      const result = await orchestrator.editMovie(sequence, manifest, {
        preHandleSec: options.preHandle,
        postHandleSec: options.postHandle,
        keepDuplicates: options.keepDuplicates,
        keepTransitions: options.keepTransitions,
        autoTrim: options.autoTrim,
        audioCrossfadeSec:
          typeof options.crossfadeMs === "number"
            ? options.crossfadeMs / 1000
            : 0.18,
        skipMusic: Boolean(options.skipMusic),
        skipRoomTone: Boolean(options.skipRoomTone),
        ...(typeof options.musicVolume === "number" && Number.isFinite(options.musicVolume)
          ? { musicVolume: options.musicVolume }
          : {}),
        duckMusic: options.duckMusic !== false,
        lensPass: lensPassRaw as LensPassPreset,
        deflicker: deflickerRaw as DeflickerMode,
        matchShots: options.matchShots !== false,
        ...(typeof options.matchShotsStrength === "number" && Number.isFinite(options.matchShotsStrength)
          ? { matchShotsStrength: options.matchShotsStrength }
          : {}),
        masterAudio: options.masterAudio !== false,
        ...(typeof options.targetLufs === "number" && Number.isFinite(options.targetLufs)
          ? { targetLufs: options.targetLufs }
          : {}),
        ...(typeof options.ceilingDbtp === "number" && Number.isFinite(options.ceilingDbtp)
          ? { ceilingDbtp: options.ceilingDbtp }
          : {}),
        dryRun: options.dryRun,
      });

      const lines = [
        `✅ Automated Rough-Cut Edit complete:`,
        `   - V1 Spine Clips: ${result.summary.spineShotCount} (${result.summary.dialogueSpineCount} dialogue, ${result.edl.total_duration_s}s total, saved ${result.summary.silenceSavedSec}s silence)`,
        `   - V2 B-Roll Cutaways: ${result.summary.cutawayCount}`,
        `   - Dropped Redundant Coverage: ${result.summary.droppedCount}`,
        ...(!options.dryRun && result.editedMoviePath
          ? [`   - Edited Movie: ${result.editedMoviePath}`]
          : []),
        `   - EDL: ${result.edlPath}`,
        `   - OTIO: ${result.otioPath}`,
        `   - FCPXML: ${result.fcpxmlPath}`,
      ];
      return {
        data: {
          summary: result.summary,
          edited_movie_path: result.editedMoviePath ?? null,
          edl_path: result.edlPath,
          otio_path: result.otioPath,
          fcpxml_path: result.fcpxmlPath,
        },
        humanSuccessMessage: lines.join("\n"),
      };
    },
  );
});

// ---------------------------------------------------------------------------
// Atomic Director Subcommands (Data-Plane Primitives for Skills & Workflows)
// ---------------------------------------------------------------------------

addSeriesVaultOptions(
  directorCmd
    .command("status")
    .description(
      "Inspect director production status, 1-to-1 sync, QA failures, and artifact freshness",
    )
    .requiredOption("--movie-id <id>", "Movie production ID")
    .option("-o, --output <dir>", "Output root directory", "./output")
    .option("--shot <id>", "Filter inspection to a specific shot ID")
    .option("--json", "Emit structured JSON output on stdout", false),
).action(async (options) => {
  await runDirectorCliAction(
    "status",
    options.movieId,
    Boolean(options.json),
    async () => {
      const orchestrator = new DirectorOrchestrator(
        {} as any,
        undefined,
        undefined,
        undefined,
        {
          outputDir: options.output,
          movieId: options.movieId,
          ...extractSeriesVaultOptions(options),
        },
      );
      const report = await orchestrator.inspectStatus({
        movieId: options.movieId,
        shotId: options.shot,
      });
      const hasCritical =
        report.sync_errors.length > 0 || report.failed_shots.length > 0;
      return {
        ok: !hasCritical,
        data: report as unknown as Record<string, unknown>,
        warnings: report.sync_errors,
        failed_shots: report.failed_shots.map((sid) => ({
          shot_id: sid,
          phase: "status",
          error: "Shot failed QA or render freshness check",
        })),
        humanSuccessMessage: `📊 Status for ${options.movieId}: ${report.summary.total_shots} shots (rendered=${report.summary.rendered}, styled=${report.summary.styled}, video=${report.summary.video_ready}, assembled=${report.summary.assembled}, failed=${report.failed_shots.length}, stale=${report.stale_shots.length})`,
      };
    },
  );
});

directorCmd
  .command("patch-shot")
  .description(
    "Safely mutate a single shot's metadata across director_sequence.json and render_manifest.json",
  )
  .requiredOption("--movie-id <id>", "Movie production ID")
  .requiredOption("--shot <id>", "Target shot ID (e.g. shot_003 or 3)")
  .option("-o, --output <dir>", "Output root directory", "./output")
  .option("--shot-type <type>", "New shot type (e.g. WS, MCU, CU, OTS, INSERT)")
  .option("--camera <name>", "Rebind camera_name in render_manifest.json")
  .option(
    "--camera-movement <move>",
    "Set camera_movement (e.g. static, pan_right)",
  )
  .option("--lens-mm <mm>", "Set focal length in mm", (v) => parseFloat(v))
  .option(
    "--angle <angle>",
    "Set camera angle (low, eye_level, high, overhead, dutch)",
  )
  .option("--priority <level>", "Set director_priority (must, should, could)")
  .option("--duration <sec>", "Set target_duration_seconds", (v) =>
    parseFloat(v),
  )
  .option(
    "--dialogue-off-screen <bool>",
    "Set dialogue.off_screen (true or false)",
  )
  .option("--visual-details <text>", "Update visual_details prompt text")
  .option("--dramatic-intent <text>", "Update dramatic_intent")
  .option(
    "--pose <entries...>",
    "Set character pose override(s) as CHAR_ID=pose_id (use CHAR_ID=none to clear)",
  )
  .option(
    "--no-invalidate",
    "Do not clear downstream styled/video/assembled manifest pointers on framing changes",
  )
  .option(
    "--force-movement",
    "Allow non-static camera_movement even when end_frame is null",
    false,
  )
  .option("--json", "Emit structured JSON output on stdout", false)
  .action(async (options) => {
    await runDirectorCliAction(
      "patch-shot",
      options.movieId,
      Boolean(options.json),
      async () => {
        const orchestrator = new DirectorOrchestrator(
          {} as any,
          undefined,
          undefined,
          undefined,
          {
            outputDir: options.output,
            movieId: options.movieId,
            ...extractSeriesVaultOptions(options),
          },
        );
        const dialogueOffScreen =
          options.dialogueOffScreen !== undefined
            ? String(options.dialogueOffScreen).toLowerCase() === "true"
            : undefined;
        let characterPoses: Record<string, string | null> | undefined;
        if (Array.isArray(options.pose) && options.pose.length > 0) {
          characterPoses = {};
          for (const entry of options.pose) {
            const raw = String(entry || "").trim();
            const eqIdx = raw.indexOf("=");
            if (eqIdx <= 0) {
              throw new Error(
                `Invalid --pose entry "${raw}". Expected CHAR_ID=pose_id (or CHAR_ID=none).`,
              );
            }
            const cid = raw.slice(0, eqIdx).trim().toUpperCase();
            const pid = raw.slice(eqIdx + 1).trim();
            characterPoses[cid] =
              !pid || ["none", "clear"].includes(pid.toLowerCase())
                ? null
                : pid;
          }
        }
        const res = await orchestrator.patchShot({
          movieId: options.movieId,
          shotId: options.shot,
          patch: {
            shotType: options.shotType,
            cameraName: options.camera,
            cameraMovement: options.cameraMovement,
            lensMm: options.lensMm,
            angle: options.angle,
            priority: options.priority,
            durationSeconds: options.duration,
            dialogueOffScreen,
            visualDetails: options.visualDetails,
            dramaticIntent: options.dramaticIntent,
            characterPoses,
            invalidateDownstream: options.invalidate !== false,
            forceMovement: Boolean(options.forceMovement),
          },
        });
        return {
          data: res as unknown as Record<string, unknown>,
          humanSuccessMessage: `✅ Patched ${res.shot_id}: [${res.changed_fields.join(", ")}]`,
        };
      },
    );
  });

directorCmd
  .command("adjust-camera")
  .description(
    "Atomically nudge, re-aim, re-lens, or rebind a shot's camera in the staged .blend file",
  )
  .requiredOption("--movie-id <id>", "Movie production ID")
  .requiredOption("--shot <id>", "Target shot ID (e.g. shot_003 or 3)")
  .option("-o, --output <dir>", "Output root directory", "./output")
  .option(
    "--blend <path>",
    "Explicit staged .blend path (auto-detected if omitted)",
  )
  .option(
    "--scope <scope>",
    "Camera mutation scope: shot (clone if shared, default) or camera (mutate shared)",
    "shot",
  )
  .option(
    "--bind-camera <name>",
    "Rebind timeline marker to existing camera in .blend",
  )
  .option(
    "--offset-local <r,u,f>",
    "Camera-local nudge in meters: right,up,forward (+forward moves closer)",
  )
  .option("--offset-world <x,y,z>", "World-space delta in meters")
  .option("--set-location <x,y,z>", "Absolute world-space camera location")
  .option("--lens-mm <mm>", "Focal length in mm", (v) => parseFloat(v))
  .option(
    "--aim-actor <char_id>",
    "Aim camera at character ID's evaluated eye height",
  )
  .option("--aim-point <x,y,z>", "Aim camera at world-space coordinates")
  .option(
    "--aim-offset <x,y,z>",
    "World-space delta added to current look-at target",
  )
  .option("--save-as <path>", "Optional output .blend file path")
  .option(
    "--allow-source-edit",
    "Allow overwriting non-staged source .blend files",
    false,
  )
  .option(
    "--re-render",
    "Immediately re-render beauty/depth/id_pass for --shot with --force-render",
    false,
  )
  .option(
    "--render-engine <engine>",
    "CYCLES or EEVEE when --re-render is set",
    "CYCLES",
  )
  .option(
    "--resolution <WxH>",
    "Render resolution when --re-render is set",
    "1920x1080",
  )
  .option("--json", "Emit structured JSON output on stdout", false)
  .action(async (options) => {
    await runDirectorCliAction(
      "adjust-camera",
      options.movieId,
      Boolean(options.json),
      async () => {
        const apiKey = process.env.GEMINI_API_KEY || "";
        const llmProvider = new GeminiLLMProvider(apiKey);
        const orchestrator = new DirectorOrchestrator(
          llmProvider,
          undefined,
          undefined,
          undefined,
          {
            outputDir: options.output,
            movieId: options.movieId,
            ...extractSeriesVaultOptions(options),
            renderEngine: options.renderEngine,
            resolution: options.resolution,
          },
        );
        const res = await orchestrator.adjustCamera({
          movieId: options.movieId,
          shotId: options.shot,
          blendPath: options.blend,
          scope: options.scope as "shot" | "camera",
          bindCamera: options.bindCamera,
          offsetLocal: options.offsetLocal,
          offsetWorld: options.offsetWorld,
          setLocation: options.setLocation,
          lensMm: options.lensMm,
          aimActor: options.aimActor,
          aimPoint: options.aimPoint,
          aimOffset: options.aimOffset,
          saveAs: options.saveAs,
          allowSourceEdit: Boolean(options.allowSourceEdit),
          reRender: Boolean(options.reRender),
          renderEngine: options.renderEngine,
          resolution: options.resolution,
        });
        return {
          data: res as unknown as Record<string, unknown>,
          humanSuccessMessage: `✅ Adjusted camera for ${res.shot_id}: ${res.camera_name} (lens=${res.lens_mm}mm, in_frame=${res.in_frame}, obstructed=${res.obstructed})`,
        };
      },
    );
  });

addSeriesVaultOptions(
  directorCmd
    .command("assets")
    .description(
      "Generate or refresh vault character DNA sheets and prop reference images standalone",
    )
    .requiredOption("--movie-id <id>", "Movie production ID")
    .option("-o, --output <dir>", "Output root directory", "./output")
    .option("--character <ids>", "Comma-separated character IDs to target")
    .option("--prop <ids>", "Comma-separated prop IDs to target")
    .option(
      "--state <name>",
      "Target a specific character state (e.g. wounded)",
    )
    .option("--image-model <model>", "Image generation model", "nano-banana-3")
    .option("--resolution <res>", "Image resolution (512, 1K, 2K, 4K; default: 2K, or 1K for nano-banana-2-lite)")
    .option("--no-profile", "Skip companion side_profile.png generation for characters")
    .option("--upscale <scale>", "Upscale factor", (v) => parseFloat(v))
    .option(
      "--comfy-url <url>",
      "ComfyUI URL",
      process.env.COMFYUI_URL || process.env.COMFY_URL || "http://localhost:8188",
    )
    .option(
      "--provider <provider>",
      "Default LLM provider: gemini (default), ollama, or ollama-cloud",
    )
    .option(
      "--fast-model <spec>",
      "Fast prompt-optimizer model or provider:model spec",
    )
    .option(
      "--optimizer-provider <provider>",
      "Prompt optimizer provider override",
    )
    .option("--batch", "Use Gemini Batch API", false)
    .option("--force", "Force regenerating cached vault assets", false)
    .option("--json", "Emit structured JSON output on stdout", false),
).action(async (options) => {
  await runDirectorCliAction(
    "assets",
    options.movieId,
    Boolean(options.json),
    async () => {
      const imageModel = validateImageModel(options.imageModel);
      const resolution = validateImageModelResolution(
        imageModel,
        options.resolution,
      );
      const needsGeminiMedia =
        !isLocalImageModel(imageModel) && !isOpenAIImageModel(imageModel);
      const llmBundle = resolveDirectorLlmBundle({
        provider: options.provider,
        fastModel: options.fastModel,
        optimizerProvider: options.optimizerProvider,
        skipWorkhorse: true,
        skipThinking: true,
        skipQa: true,
        needsGeminiMedia,
      });
      const orchestrator = new DirectorOrchestrator(
        llmBundle.llmProvider,
        undefined,
        undefined,
        undefined,
        {
          outputDir: options.output,
          movieId: options.movieId,
          ...extractSeriesVaultOptions(options),
          imageModel,
          resolution,
          upscale: options.upscale,
          comfyUrl: options.comfyUrl,
          forceRender: Boolean(options.force),
          batch: Boolean(options.batch),
          llmProviderName: llmBundle.llmProviderName,
          model: llmBundle.model,
          fastProviderName: llmBundle.fastProviderName,
          fastModel: llmBundle.fastModel,
          fastLlmProvider: llmBundle.fastLlmProvider,
        },
      );
      const sequencePath = path.join(
        options.output,
        options.movieId,
        "director",
        "director_sequence.json",
      );
      const sequence = DirectorSequenceSchema.parse(
        JSON.parse(await fs.readFile(sequencePath, "utf-8")),
      );
      const characterIds = options.character
        ? String(options.character)
            .split(",")
            .map((s) => s.trim())
            .filter(Boolean)
        : undefined;
      const propIds = options.prop
        ? String(options.prop)
            .split(",")
            .map((s) => s.trim())
            .filter(Boolean)
        : undefined;
      const res = await orchestrator.generateAssets(sequence, {
        characterIds,
        propIds,
        stateName: options.state,
        force: Boolean(options.force),
        batch: Boolean(options.batch),
        withProfile: options.profile !== false,
      });
      return {
        data: res as unknown as Record<string, unknown>,
        humanSuccessMessage: `✅ Vault assets complete (generated chars=${res.generated_characters.length}, profiles=${res.generated_profiles.length}, props=${res.generated_props.length}, vault=${res.vault_dir})`,
      };
    },
  );
});

addSeriesVaultOptions(
  directorCmd
    .command("location-ref")
    .description(
      "Generate or refresh canonical location_ref_realistic.png plates standalone",
    )
    .requiredOption("--movie-id <id>", "Movie production ID")
    .option("-o, --output <dir>", "Output root directory", "./output")
    .option("--set <ids>", "Comma-separated standing set IDs to target")
    .option("--image-model <model>", "Image generation model", "nano-banana-3")
    .option("--resolution <res>", "Image resolution (default: 2K, or 1K for nano-banana-2-lite)")
    .option("--upscale <scale>", "Upscale factor", (v) => parseFloat(v))
    .option(
      "--comfy-url <url>",
      "ComfyUI URL",
      process.env.COMFYUI_URL || process.env.COMFY_URL || "http://localhost:8188",
    )
    .option(
      "--provider <provider>",
      "Default LLM provider: gemini (default), ollama, or ollama-cloud",
    )
    .option(
      "--fast-model <spec>",
      "Fast prompt-optimizer model or provider:model spec",
    )
    .option(
      "--optimizer-provider <provider>",
      "Prompt optimizer provider override",
    )
    .option(
      "--qa-provider <provider>",
      "Visual QA provider override: gemini, ollama, ollama-cloud, or comfyui (local Qwen 3.5)",
    )
    .option("--qa-model <model>", "Visual QA model or provider:model spec")
    .option(
      "--decision-provider <provider>",
      "Tier-0 decision provider override: gemini or ollama",
    )
    .option("--decision-model <model>", "Tier-0 decision model override")
    .option("--batch", "Use Gemini Batch API", false)
    .option(
      "--force",
      "Force regenerating cached realistic location plates",
      false,
    )
    .option("--json", "Emit structured JSON output on stdout", false),
).action(async (options) => {
  await runDirectorCliAction(
    "location-ref",
    options.movieId,
    Boolean(options.json),
    async () => {
      const imageModel = validateImageModel(options.imageModel);
      const resolution = validateImageModelResolution(
        imageModel,
        options.resolution,
      );
      const needsGeminiMedia =
        !isLocalImageModel(imageModel) && !isOpenAIImageModel(imageModel);
      const llmBundle = resolveDirectorLlmBundle({
        provider: options.provider,
        fastModel: options.fastModel,
        optimizerProvider: options.optimizerProvider,
        qaProvider: options.qaProvider,
        qaModel: options.qaModel,
        decisionProvider: options.decisionProvider,
        decisionModel: options.decisionModel,
        skipWorkhorse: true,
        skipThinking: true,
        needsGeminiMedia,
      });
      const orchestrator = new DirectorOrchestrator(
        llmBundle.llmProvider,
        undefined,
        undefined,
        undefined,
        {
          outputDir: options.output,
          movieId: options.movieId,
          ...extractSeriesVaultOptions(options),
          imageModel,
          resolution,
          upscale: options.upscale,
          comfyUrl: options.comfyUrl,
          forceRender: Boolean(options.force),
          batch: Boolean(options.batch),
          llmProviderName: llmBundle.llmProviderName,
          model: llmBundle.model,
          fastProviderName: llmBundle.fastProviderName,
          fastModel: llmBundle.fastModel,
          fastLlmProvider: llmBundle.fastLlmProvider,
          qaProvider: llmBundle.qaProvider,
          qaModel: llmBundle.qaModel,
          decisionProvider: llmBundle.decisionProvider,
          decisionProviderType: llmBundle.decisionProviderType,
          decisionModel: llmBundle.decisionModel,
        },
      );
      const { sequence, manifest } = await loadDirectorSequenceAndManifest(
        options.output,
        options.movieId,
      );
      const setIds = options.set
        ? String(options.set)
            .split(",")
            .map((s) => s.trim())
            .filter(Boolean)
        : undefined;
      const res = await orchestrator.generateLocationRefs(sequence, manifest, {
        setIds,
        force: Boolean(options.force),
        batch: Boolean(options.batch),
        upscale: options.upscale,
      });
      const savedList = Object.entries(res.sets)
        .map(([id, s]) => `${id}=${s.saved_path}`)
        .join(", ");
      return {
        data: {
          output_dir: res.output_dir,
          shared_vault_dir: res.shared_vault_dir ?? null,
          sets: res.sets,
        },
        humanSuccessMessage: `✅ Location reference refinement complete (${Object.keys(res.sets).length} set(s)${savedList ? `: ${savedList}` : ""}${res.shared_vault_dir ? `; series_vault=${res.shared_vault_dir}` : ""}).`,
      };
    },
  );
});

addSeriesVaultOptions(
  directorCmd
    .command("video")
    .description(
      "Generate raw AI video clips (motion.mp4) without audio/concat",
    )
    .requiredOption("--movie-id <id>", "Movie production ID")
    .option("-o, --output <dir>", "Output root directory", "./output")
    .option("--shot <id>", "Target specific shot ID(s), comma-separated")
    .option("--shots <ids>", "Alias for --shot")
    .option("--video-model <model>", "Video generation model", "ltx-2.3")
    .option(
      "--silent-video-model <model>",
      "Video model for silent inserts/cutaways",
    )
    .option("--cutaway-video-model <model>", "Alias for --silent-video-model")
    .option("--video-resolution <res>", "Video output resolution", "720p")
    .option(
      "--video-upscale <scale>",
      "Upscale factor (rtx: e.g. 2 for 2x; relayvsr: fixed 4x, <=15s per pass)",
      (v) => parseFloat(v),
    )
    .option("--upscale <scale>", "Alias for --video-upscale", (v) =>
      parseFloat(v),
    )
    .option(
      "--video-upscaler <engine>",
      `Video upscaler engine: ${VALID_VIDEO_UPSCALERS.join(" or ")} (default: rtx)`,
    )
    .option(
      "--upscale-stage <stage>",
      "When to apply --video-upscale: shot (per-shot) or final",
      "shot",
    )
    .option(
      "--previz-video",
      "Use exported EEVEE previz.mp4 for Omni photo+video editing on animated shots",
      false,
    )
    .option("--comfy-url <url>", "ComfyUI URL", "http://localhost:8188")
    .option(
      "--tag-mode <mode>",
      "Gemini TTS inline vocal/pause tagging mode for Omni/LTX 2.5 dialogue (auto, llm, heuristic, none)",
      "auto",
    )
    .option(
      "--table-read <path>",
      "Path to an existing *_table_read.json file or directory to reuse inline dialogue tags and delivery style",
    )
    .option("--no-optimize-prompts", "Disable prompt optimization")
    .option(
      "--provider <provider>",
      "Default LLM provider: gemini (default), ollama, or ollama-cloud",
    )
    .option(
      "--fast-model <name>",
      "Fast/low-cost model or provider:model spec for prompt optimization",
    )
    .option(
      "--optimizer-provider <provider>",
      "Prompt optimizer provider: gemini, ollama, or ollama-cloud",
    )
    .option("--json", "Emit structured JSON output on stdout", false),
).action(async (options) => {
  await runDirectorCliAction(
    "video",
    options.movieId,
    Boolean(options.json),
    async () => {
      const videoModel = options.videoModel as VideoModel;
      const silentVideoModel = (options.silentVideoModel ||
        options.cutawayVideoModel) as VideoModel | undefined;
      const videoResolution = (options.videoResolution ||
        "720p") as VideoResolution;
      const tagModeRaw = String(options.tagMode || "auto").trim().toLowerCase();
      if (!["auto", "llm", "heuristic", "none"].includes(tagModeRaw)) {
        throw new Error(
          `Invalid --tag-mode "${options.tagMode}". Expected "auto", "llm", "heuristic", or "none".`,
        );
      }
      const tagMode = tagModeRaw as "auto" | "llm" | "heuristic" | "none";
      const lensPassRaw = String(options.lensPass || "none").trim();
      if (!isValidLensPassPreset(lensPassRaw)) {
        throw new Error(
          `Invalid --lens-pass preset "${lensPassRaw}". Valid presets: ${VALID_LENS_PASS_PRESETS.join(", ")}`,
        );
      }
      const lensPass: LensPassPreset = lensPassRaw;
      const videoUpscaleConfig = parseVideoUpscaleCliOptions(options, true);
      const upscaleStage: "shot" | "final" =
        String(options.upscaleStage || "shot").trim().toLowerCase() === "final"
          ? "final"
          : "shot";
      const needsGeminiVideo =
        isVeoModel(videoModel) ||
        isGeminiOmniModel(videoModel) ||
        Boolean(
          silentVideoModel &&
          (isVeoModel(silentVideoModel) || isGeminiOmniModel(silentVideoModel)),
        );
      const llmBundle = resolveDirectorLlmBundle({
        provider: options.provider,
        fastModel: options.fastModel,
        optimizerProvider: options.optimizerProvider,
        skipWorkhorse: true,
        skipThinking: true,
        skipFast: options.optimizePrompts === false && tagMode !== "llm",
        skipQa: true,
        needsGeminiMedia: needsGeminiVideo,
      });
      const apiKey = process.env.GEMINI_API_KEY || "";
      const videoProvider = buildDirectorVideoProvider(
        apiKey,
        videoModel,
        videoResolution,
        options.output,
        options.comfyUrl,
      );
      const silentVideoProvider = silentVideoModel
        ? buildDirectorVideoProvider(
            apiKey,
            silentVideoModel,
            videoResolution,
            options.output,
            options.comfyUrl,
          )
        : undefined;
      const orchestrator = new DirectorOrchestrator(
        llmBundle.llmProvider,
        undefined,
        undefined,
        videoProvider,
        {
          outputDir: options.output,
          movieId: options.movieId,
          ...extractSeriesVaultOptions(options),
          videoModel,
          silentVideoModel,
          silentVideoProvider,
          videoResolution,
          videoUpscale: videoUpscaleConfig.videoUpscale,
          ...(videoUpscaleConfig.videoUpscaler
            ? { videoUpscaler: videoUpscaleConfig.videoUpscaler }
            : {}),
          upscaleStage,
          lensPass,
          exportPrevizVideo: Boolean(options.previzVideo),
          comfyUrl: options.comfyUrl,
          optimizePrompts: options.optimizePrompts !== false,
          tagMode,
          ...(options.tableRead ? { tableReadPath: options.tableRead } : {}),
          llmProviderName: llmBundle.llmProviderName,
          model: llmBundle.model,
          fastProviderName: llmBundle.fastProviderName,
          fastModel: llmBundle.fastModel,
          fastLlmProvider: llmBundle.fastLlmProvider,
        },
      );
      const { sequence, manifest } = await loadDirectorSequenceAndManifest(
        options.output,
        options.movieId,
      );
      const res = await orchestrator.generateVideoOnly(sequence, manifest, {
        shotId: options.shot || options.shots,
        videoUpscale: videoUpscaleConfig.videoUpscale,
        ...(videoUpscaleConfig.videoUpscaler
          ? { videoUpscaler: videoUpscaleConfig.videoUpscaler }
          : {}),
        upscaleStage,
        previzVideo: Boolean(options.previzVideo),
        tagMode,
        ...(options.tableRead ? { tableReadPath: options.tableRead } : {}),
      });
      const allFailed =
        res.failed_shots.length > 0 && res.generated_shots.length === 0;
      return {
        ok: !allFailed,
        data: { generated_shots: res.generated_shots },
        failed_shots: res.failed_shots.map((f) => ({
          shot_id: f.shot_id,
          phase: "video",
          error: f.error,
        })),
        humanSuccessMessage: `✅ Video generation complete (${res.generated_shots.length} generated, ${res.failed_shots.length} failed).`,
      };
    },
  );
});

addSeriesVaultOptions(
  directorCmd
    .command("audio")
    .description(
      "Generate/refresh dialogue VC/TTS and speech trim bounds without regenerating video",
    )
    .requiredOption("--movie-id <id>", "Movie production ID")
    .option("-o, --output <dir>", "Output root directory", "./output")
    .option("--shot <id>", "Target specific shot ID(s), comma-separated")
    .option("--shots <ids>", "Alias for --shot")
    .option(
      "--comfy-url <url>",
      "ComfyUI URL for VC/TTS",
      "http://localhost:8188",
    )
    .option(
      "--use-tts",
      "Force standalone TTS instead of voice conversion",
      false,
    )
    .option("--use-vc", "Run Chatterbox voice conversion", false)
    .option("--skip-ambient", "Skip ambient audio generation", false)
    .option(
      "--provider <provider>",
      "Default LLM provider: gemini (default), ollama, or ollama-cloud",
    )
    .option("--no-auto-trim", "Disable silence-detection auto-trimming")
    .option("--json", "Emit structured JSON output on stdout", false),
).action(async (options) => {
  await runDirectorCliAction(
    "audio",
    options.movieId,
    Boolean(options.json),
    async () => {
      const llmBundle = resolveDirectorLlmBundle({
        provider: options.provider,
        skipWorkhorse: true,
        skipThinking: true,
        skipFast: true,
        skipQa: true,
        needsGeminiMedia: false,
      });
      const audioProvider = new ComfyAudioProvider({
        url: options.comfyUrl,
        output_path: path.join(options.output, "comfy_assets"),
        mmaudio: {
          path: "/home/leon/MMAudio",
          venv_path: "/home/leon/mmaudioenv",
        },
      });
      const orchestrator = new DirectorOrchestrator(
        llmBundle.llmProvider,
        undefined,
        audioProvider,
        undefined,
        {
          outputDir: options.output,
          movieId: options.movieId,
          ...extractSeriesVaultOptions(options),
          comfyUrl: options.comfyUrl,
          useTts: options.useTts,
          useVc: options.useVc,
          skipAmbient: options.skipAmbient,
          autoTrim: options.autoTrim !== false,
          llmProviderName: llmBundle.llmProviderName,
          model: llmBundle.model,
        },
      );
      const { sequence, manifest } = await loadDirectorSequenceAndManifest(
        options.output,
        options.movieId,
      );
      const res = await orchestrator.generateAudioOnly(sequence, manifest, {
        shotId: options.shot || options.shots,
      });
      const allFailed =
        res.failed_shots.length > 0 && res.generated_shots.length === 0;
      return {
        ok: !allFailed,
        data: { generated_shots: res.generated_shots },
        failed_shots: res.failed_shots.map((f) => ({
          shot_id: f.shot_id,
          phase: "audio",
          error: f.error,
        })),
        humanSuccessMessage: `✅ Audio processing complete (${res.generated_shots.length} shot(s), ${res.failed_shots.length} failed).`,
      };
    },
  );
});

addSeriesVaultOptions(
  directorCmd
    .command("sound")
    .description(
      "Generate batched scene room tones, per-shot spot SFX (MOSS-SoundEffect v2.0 / Stable Audio), and scene score beds (MiniMax Music 3 / AceStep 1.5)",
    )
    .requiredOption("--movie-id <id>", "Movie production ID")
    .option("-o, --output <dir>", "Output root directory", "./output")
    .option("--shot <id>", "Target specific shot ID(s), comma-separated")
    .option("--shots <ids>", "Alias for --shot")
    .option("--scene <id>", "Target specific scene ID(s), comma-separated")
    .option(
      "--comfy-url <url>",
      "ComfyUI URL for local SFX/music models",
      process.env.COMFYUI_URL || process.env.COMFY_URL || "http://localhost:8188",
    )
    .option("--no-sfx", "Skip per-shot spot SFX generation")
    .option("--no-room-tone", "Skip scene-level 30s room-tone bed generation")
    .option("--no-music", "Skip scene-level score/music generation")
    .option(
      "--sfx-model <model>",
      `SFX model: ${VALID_SFX_MODELS.join(" or ")} (default: ${DEFAULT_SFX_MODEL})`,
      DEFAULT_SFX_MODEL,
    )
    .option(
      "--music-model <model>",
      `Music model: ${VALID_MUSIC_MODELS.join(" or ")} (default: ${DEFAULT_MUSIC_MODEL})`,
      DEFAULT_MUSIC_MODEL,
    )
    .option("--no-spot", "Skip automatic LLM spotting of missing SFX/room-tone/score cues")
    .option("--no-rewrite-music", "Skip music-caption-rewriter structured caption expansion for MiniMax Music 3")
    .option("--force-sfx", "Regenerate cached room tones and spot SFX", false)
    .option("--force-music", "Regenerate cached scene score tracks", false)
    .option(
      "--provider <provider>",
      "Default LLM provider for spotting/caption rewriting: gemini (default), ollama, or ollama-cloud",
    )
    .option(
      "--fast-model <name>",
      "Fast model or provider:model spec for spotting and MiniMax caption rewriting",
    )
    .option("--json", "Emit structured JSON output on stdout", false),
).action(async (options) => {
  await runDirectorCliAction(
    "sound",
    options.movieId,
    Boolean(options.json),
    async () => {
      const sfxModelRaw = String(options.sfxModel || DEFAULT_SFX_MODEL).trim().toLowerCase();
      if (!isValidSfxModel(sfxModelRaw)) {
        throw new Error(
          `Invalid --sfx-model "${options.sfxModel}". Valid models: ${VALID_SFX_MODELS.join(", ")}`,
        );
      }
      const sfxModel: SfxModel = sfxModelRaw;

      const musicModelRaw = String(options.musicModel || DEFAULT_MUSIC_MODEL).trim().toLowerCase();
      if (!isValidMusicModel(musicModelRaw)) {
        throw new Error(
          `Invalid --music-model "${options.musicModel}". Valid models: ${VALID_MUSIC_MODELS.join(", ")}`,
        );
      }
      const musicModel: MusicModel = musicModelRaw;

      const skipFast =
        options.spot === false &&
        (options.rewriteMusic === false || musicModel !== "minimax-music-3");
      const llmBundle = resolveDirectorLlmBundle({
        provider: options.provider,
        fastModel: options.fastModel,
        skipWorkhorse: true,
        skipThinking: true,
        skipQa: true,
        skipFast,
        needsGeminiMedia: false,
      });

      const audioProvider = new ComfyAudioProvider({
        url: options.comfyUrl,
        output_path: path.join(options.output, "comfy_assets"),
      });
      const orchestrator = new DirectorOrchestrator(
        llmBundle.llmProvider,
        undefined,
        audioProvider,
        undefined,
        {
          outputDir: options.output,
          movieId: options.movieId,
          ...extractSeriesVaultOptions(options),
          comfyUrl: options.comfyUrl,
          llmProviderName: llmBundle.llmProviderName,
          model: llmBundle.model,
          fastProviderName: llmBundle.fastProviderName,
          fastModel: llmBundle.fastModel,
          fastLlmProvider: llmBundle.fastLlmProvider,
        },
      );
      const { sequence, manifest } = await loadDirectorSequenceAndManifest(
        options.output,
        options.movieId,
      );
      const res = await orchestrator.generateSound(sequence, manifest, {
        shotId: options.shot || options.shots,
        sceneId: options.scene,
        sfx: options.sfx !== false,
        roomTone: options.roomTone !== false,
        music: options.music !== false,
        sfxModel,
        musicModel,
        spot: options.spot !== false,
        rewriteMusic: options.rewriteMusic !== false,
        forceSfx: Boolean(options.forceSfx),
        forceMusic: Boolean(options.forceMusic),
      });
      const totalProduced =
        res.generated_room_tones.length +
        res.generated_sfx_shots.length +
        res.generated_scores.length;
      const allFailed = res.failed_items.length > 0 && totalProduced === 0;
      return {
        ok: !allFailed,
        data: {
          sfx_model: sfxModel,
          music_model: musicModel,
          spotted_scenes: res.spotted_scenes,
          generated_room_tones: res.generated_room_tones,
          generated_sfx_shots: res.generated_sfx_shots,
          generated_scores: res.generated_scores,
          sound_manifest_path: res.sound_manifest_path,
        },
        failed_shots: res.failed_items.map((f) => ({
          shot_id: f.id,
          phase: `sound_${f.phase}`,
          error: f.error,
        })),
        humanSuccessMessage: `✅ Sound generation complete (${res.generated_room_tones.length} room tone(s), ${res.generated_sfx_shots.length} SFX shot(s), ${res.generated_scores.length} score(s), ${res.failed_items.length} failed). Manifest: ${res.sound_manifest_path}`,
      };
    },
  );
});

directorCmd
  .command("assemble")
  .description(
    "Mux per-shot video+audio (final_shot.mp4) and concatenate final_movie.mp4 with zero AI calls",
  )
  .requiredOption("--movie-id <id>", "Movie production ID")
  .option("-o, --output <dir>", "Output root directory", "./output")
  .option("--shot <id>", "Assemble only specific shot ID(s), comma-separated")
  .option("--shots <ids>", "Alias for --shot")
  .option("--skip-ambient", "Skip ambient audio mixing", false)
  .option("--skip-sfx", "Skip per-shot spot SFX mixing from audio_meta.json", false)
  .option("--skip-music", "Skip mixing scene score from audio/sound_manifest.json", false)
  .option("--skip-room-tone", "Skip mixing scene room tone from audio/sound_manifest.json", false)
  .option("--music-volume <vol>", "Playback volume multiplier for scene score (default 0.30)", parseFloat)
  .option("--no-duck-music", "Disable sidechain ducking of music under dialogue/SFX")
  .option("--no-level-dialogue", "Disable per-clip active-RMS dialogue leveling (-18 dBFS)")
  .option("--no-master-audio", "Disable final two-pass BS.1770-4 audio mastering")
  .option("--target-lufs <db>", "Integrated loudness target in LUFS (default -16.5)", parseFloat, -16.5)
  .option("--ceiling-dbtp <db>", "True-peak ceiling in dBTP (default -1.6)", parseFloat, -1.6)
  .option(
    "--deflicker <mode>",
    `Cut-aware per-shot FFmpeg deflicker mode (${VALID_DEFLICKER_MODES.join("|")})`,
    "auto",
  )
  .option("--no-match-shots", "Disable per-scene exposure/WB shot matching")
  .option(
    "--match-shots-strength <n>",
    "Strength for per-scene shot color matching (0..1)",
    parseFloat,
    0.75,
  )
  .option(
    "--video-upscale <scale>",
    "Upscale factor for final movie via ComfyUI (rtx: e.g. 2 for 2x; relayvsr: fixed 4x, <=15s per pass with shot-boundary batching)",
    (v) => parseFloat(v),
  )
  .option("--upscale <scale>", "Alias for --video-upscale", (v) =>
    parseFloat(v),
  )
  .option(
    "--video-upscaler <engine>",
    `Video upscaler engine: ${VALID_VIDEO_UPSCALERS.join(" or ")} (default: rtx)`,
  )
  .option("--comfy-url <url>", "ComfyUI URL for upscaling", "http://localhost:8188")
  .option(
    "--lens-pass <preset>",
    `Unified finishing optical lens pass on final movie (${VALID_LENS_PASS_PRESETS.join(", ")})`,
    "none",
  )
  .option(
    "--no-assemble-movie",
    "Skip full-movie final_movie.mp4 concatenation when assembling single shots",
  )
  .option(
    "--no-auto-trim",
    "Disable speech-bounds auto-trimming fallback when audio_meta.json is missing",
  )
  .option("--json", "Emit structured JSON output on stdout", false)
  .action(async (options) => {
    await runDirectorCliAction(
      "assemble",
      options.movieId,
      Boolean(options.json),
      async () => {
        const lensPassRaw = String(options.lensPass || "none").trim();
        if (!isValidLensPassPreset(lensPassRaw)) {
          throw new Error(
            `Invalid --lens-pass preset "${lensPassRaw}". Valid presets: ${VALID_LENS_PASS_PRESETS.join(", ")}`,
          );
        }
        const deflickerRaw = String(options.deflicker || "auto").trim().toLowerCase();
        if (!isValidDeflickerMode(deflickerRaw)) {
          throw new Error(
            `Invalid --deflicker mode "${options.deflicker}". Valid modes: ${VALID_DEFLICKER_MODES.join(", ")}`,
          );
        }
        const lensPass: LensPassPreset = lensPassRaw;
        const videoUpscaleConfig = parseVideoUpscaleCliOptions(options, true);
        const orchestrator = new DirectorOrchestrator(
          {} as any,
          undefined,
          undefined,
          undefined,
          {
            outputDir: options.output,
            movieId: options.movieId,
            skipAmbient: options.skipAmbient,
            autoTrim: options.autoTrim !== false,
            lensPass,
            levelDialogue: options.levelDialogue !== false,
            masterAudio: options.masterAudio !== false,
            ...(typeof options.targetLufs === "number" && Number.isFinite(options.targetLufs)
              ? { targetLufs: options.targetLufs }
              : {}),
            ...(typeof options.ceilingDbtp === "number" && Number.isFinite(options.ceilingDbtp)
              ? { ceilingDbtp: options.ceilingDbtp }
              : {}),
            deflicker: deflickerRaw as DeflickerMode,
            matchShots: options.matchShots !== false,
            ...(typeof options.matchShotsStrength === "number" && Number.isFinite(options.matchShotsStrength)
              ? { matchShotsStrength: options.matchShotsStrength }
              : {}),
            comfyUrl: options.comfyUrl,
            upscaleStage: "final",
            videoUpscale: videoUpscaleConfig.videoUpscale,
            ...(videoUpscaleConfig.videoUpscaler
              ? { videoUpscaler: videoUpscaleConfig.videoUpscaler }
              : {}),
          },
        );
        const { sequence, manifest } = await loadDirectorSequenceAndManifest(
          options.output,
          options.movieId,
        );
        const res = await orchestrator.assembleOutputs(sequence, manifest, {
          shotId: options.shot || options.shots,
          assembleMovie: options.assembleMovie,
          skipAmbient: options.skipAmbient,
          skipSfx: Boolean(options.skipSfx),
          skipMusic: Boolean(options.skipMusic),
          skipRoomTone: Boolean(options.skipRoomTone),
          ...(typeof options.musicVolume === "number" && Number.isFinite(options.musicVolume)
            ? { musicVolume: options.musicVolume }
            : {}),
          duckMusic: options.duckMusic !== false,
          autoTrim: options.autoTrim !== false,
          levelDialogue: options.levelDialogue !== false,
          masterAudio: options.masterAudio !== false,
          ...(typeof options.targetLufs === "number" && Number.isFinite(options.targetLufs)
            ? { targetLufs: options.targetLufs }
            : {}),
          ...(typeof options.ceilingDbtp === "number" && Number.isFinite(options.ceilingDbtp)
            ? { ceilingDbtp: options.ceilingDbtp }
            : {}),
          deflicker: deflickerRaw as DeflickerMode,
          matchShots: options.matchShots !== false,
          ...(typeof options.matchShotsStrength === "number" && Number.isFinite(options.matchShotsStrength)
            ? { matchShotsStrength: options.matchShotsStrength }
            : {}),
          lensPass,
          upscaleStage: "final",
          finalUpscale: videoUpscaleConfig.videoUpscale,
          ...(videoUpscaleConfig.videoUpscaler
            ? { videoUpscaler: videoUpscaleConfig.videoUpscaler }
            : {}),
        });
        const allFailed =
          res.failed_shots.length > 0 && res.assembled_shots.length === 0;
        return {
          ok: !allFailed,
          data: {
            assembled_shots: res.assembled_shots,
            final_movie_path: res.final_movie_path,
          },
          failed_shots: res.failed_shots.map((f) => ({
            shot_id: f.shot_id,
            phase: "assemble",
            error: f.error,
          })),
          humanSuccessMessage: `✅ Assembly complete (${res.assembled_shots.length} shot(s)${res.final_movie_path ? ` -> ${res.final_movie_path}` : ""}).`,
        };
      },
    );
  });

directorCmd
  .command("qa")
  .description(
    "Run zero-LLM signal-level video & audio QA (flicker, pops, black/freeze, cut seams, BS.1770-4 LUFS/dBTP, clicks, chops, HF-floor steps, BT.709 tags)",
  )
  .requiredOption("--movie-id <id>", "Movie production ID")
  .option("-o, --output <dir>", "Output root directory", "./output")
  .option("--shot <id>", "Inspect only a specific shot ID")
  .option(
    "--target <target>",
    "QA scope: all, shots, final, or edited",
    "all",
  )
  .option(
    "--strict",
    "Treat missing BT.709 tags and large cut-seam jumps as failures",
    false,
  )
  .option(
    "--strict-flash",
    "Treat WCAG flash-rate violations as failures",
    false,
  )
  .option(
    "--min-snr-db <db>",
    "Minimum active-speech Dialogue SNR in dB against scene score bed",
    parseFloat,
  )
  .option("--json", "Emit structured JSON output on stdout", false)
  .action(async (options) => {
    await runDirectorCliAction(
      "qa",
      options.movieId,
      Boolean(options.json),
      async () => {
        const targetRaw = String(options.target || "all").trim().toLowerCase();
        if (!["all", "shots", "final", "edited"].includes(targetRaw)) {
          throw new Error(
            `Invalid --target "${options.target}". Expected all, shots, final, or edited.`,
          );
        }
        const orchestrator = new DirectorOrchestrator(
          {} as any,
          undefined,
          undefined,
          undefined,
          { outputDir: options.output, movieId: options.movieId },
        );
        const report = await orchestrator.runQa({
          movieId: options.movieId,
          shotId: options.shot,
          target: targetRaw as "all" | "shots" | "final" | "edited",
          strict: Boolean(options.strict),
          strictFlash: Boolean(options.strictFlash),
          ...(typeof options.minSnrDb === "number" && Number.isFinite(options.minSnrDb)
            ? { minSnrDb: options.minSnrDb }
            : {}),
        });
        return {
          ok: report.passed,
          data: report as unknown as Record<string, unknown>,
          warnings: report.warnings,
          failed_shots: report.shots
            .filter((s) => !s.passed)
            .map((s) => ({
              shot_id: s.shot_id,
              phase: "qa",
              error: s.defects.join("; "),
            })),
          humanSuccessMessage: `🔎 Signal QA for ${options.movieId}: ${report.passed ? "PASS" : "FAIL"} (shots=${report.summary.shots_checked}/${report.summary.shots_failed} failed, seams=${report.summary.cut_seams_checked}/${report.summary.cut_seams_flagged} flagged, deliveries=${report.summary.deliveries_checked}/${report.summary.deliveries_failed} failed)`,
        };
      },
    );
  });

export const parsePromise = program.parseAsync();
