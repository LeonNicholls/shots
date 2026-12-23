import fs from "node:fs";
import path from "node:path";
import { MovieSequence } from "../schemas/movie-document";
import { Estimate, EstimateSchema } from "./governance-schemas";
import { loadPricing, calculateActionCost, PricingRecord } from "./pricing";
import { VideoType } from "../types/video-type";
import { VideoModel, isGeminiOmniModel } from "../types/video-model";
import {
  ImageModel,
  isLocalImageModel,
  isOpenAIImageModel,
} from "../types/image-model";

export interface EstimateOptions {
  resolution?: string;
  variations?: number;
  imageModel?: string;
  videoModel?: string;
  videoType?: string;
  projectRootDir?: string;
  llmModel?: string;
  thinkingLlmModel?: string;
  batch?: boolean;
}

export function estimateProduction(
  sequence: MovieSequence,
  options: EstimateOptions = {},
): Estimate {
  const projectRootDir = options.projectRootDir || ".";
  const pricing = loadPricing(projectRootDir);

  const imageModel = options.imageModel || "nano-banana-3";
  const videoModel = options.videoModel || "ltx-2.3";
  const resolution = options.resolution || "1K";
  const variations = options.variations || 1;
  const isMicroDrama = options.videoType === "micro-drama";

  // Resolve image provider for pricing lookup
  const imageProviderName = isLocalImageModel(imageModel)
    ? "comfy-image"
    : isOpenAIImageModel(imageModel)
      ? "openai-image"
      : "gemini-image";

  // Format image model key based on resolution (pricing holds nano-banana-2-2K, etc)
  const imageModelKey = `${imageModel}-${resolution}`;

  let totalEst = 0;
  let totalLocalDurationMs = 0;

  const phaseEstimates: Record<
    string,
    { estimated_cost: number; local_duration_estimate_ms: number }
  > = {
    block: { estimated_cost: 0, local_duration_estimate_ms: 0 },
    render: { estimated_cost: 0, local_duration_estimate_ms: 0 },
    style: { estimated_cost: 0, local_duration_estimate_ms: 0 },
    motion: { estimated_cost: 0, local_duration_estimate_ms: 0 },
    audio: { estimated_cost: 0, local_duration_estimate_ms: 0 },
  };

  const sceneEstimates: any[] = [];

  // Estimate background anchors (style phase)
  // Each location typically has 1 establishing view + up to 4 wall views = 5 views
  const numLocations = sequence.locations?.length || 0;
  const numAnchorImages = numLocations * 5;
  const singleImageCost = calculateActionCost(
    pricing,
    imageProviderName,
    imageModelKey,
    1,
    "image",
    { batch: Boolean(options.batch && imageProviderName === "gemini-image") },
  );
  const bgAnchorsCost = numAnchorImages * singleImageCost;

  phaseEstimates.style.estimated_cost += bgAnchorsCost;
  totalEst += bgAnchorsCost;

  const llmModel =
    options.llmModel || process.env.GEMINI_MODEL || "gemini-helium";
  const thinkingLlmModel =
    options.thinkingLlmModel || process.env.GEMINI_THINKING_MODEL || llmModel;

  // Let's add some default LLM overhead (1 action = 1 setup, plus 1 action per scene for archetype matching)
  const llmInputTokensPerScene = 15000;
  const llmOutputTokensPerScene = 1500;
  const singleSceneLlmCost =
    calculateActionCost(
      pricing,
      "gemini-llm",
      thinkingLlmModel,
      llmInputTokensPerScene,
      "llm_input",
    ) +
    calculateActionCost(
      pricing,
      "gemini-llm",
      thinkingLlmModel,
      llmOutputTokensPerScene,
      "llm_output",
    );

  // Loop scenes
  for (const scene of sequence.scenes || []) {
    let sceneCost = singleSceneLlmCost;
    totalEst += singleSceneLlmCost;

    // Default LLM overhead distributed to "block" phase
    phaseEstimates.block.estimated_cost += singleSceneLlmCost;

    const shotEstimates: any[] = [];

    for (const shot of scene.shots || []) {
      let shotCost = 0;
      let shotReason = "";

      // 1. Style Phase (image generation)
      // Base frame + optional end frame if shot has end_beat
      const imageCount = shot.end_beat ? 2 : 1;
      const shotImageCost =
        imageCount *
        variations *
        calculateActionCost(
          pricing,
          imageProviderName,
          imageModelKey,
          1,
          "image",
          { batch: Boolean(options.batch && imageProviderName === "gemini-image") },
        );
      phaseEstimates.style.estimated_cost += shotImageCost;
      shotCost += shotImageCost;
      shotReason += `style: ${imageCount} frame(s) x ${variations} var ($${shotImageCost.toFixed(3)})`;

      // 2. Motion Phase (video generation)
      // LTX 2.3 is local and free, Veo/Seedance/Omni is cloud and billed per second
      const duration = shot.target_duration_seconds || 4;
      const isLocalVideo =
        videoModel === "ltx-2.3" ||
        videoModel === "ltx-2.5" ||
        videoModel === "minimax-h3" ||
        videoModel === VideoModel.LTX_2_3 ||
        videoModel === VideoModel.LTX_2_5 ||
        videoModel === VideoModel.MINIMAX_H3;
      const isOmni =
        isGeminiOmniModel(videoModel as VideoModel) ||
        videoModel === "gemini-omni-flash-preview" ||
        videoModel === "gemini-omni-1.2-flash" ||
        videoModel === "gemini-omni-1.2-flash";
      const isFal =
        videoModel === VideoModel.SEEDANCE_2_0 || videoModel === "seedance-2.0";
      const videoProviderKey = isFal
        ? "fal-video"
        : isOmni
          ? "gemini-omni"
          : "gemini-video";
      const shotVideoCost = isLocalVideo
        ? 0
        : calculateActionCost(
            pricing,
            videoProviderKey,
            videoModel,
            duration,
            "video",
          );

      phaseEstimates.motion.estimated_cost += shotVideoCost;
      shotCost += shotVideoCost;
      if (shotVideoCost > 0) {
        shotReason += `, motion: ${duration}s cloud video ($${shotVideoCost.toFixed(3)})`;
      } else {
        shotReason += `, motion: local video (free)`;
        // Local duration estimation: approx 15 seconds per video generation on RTX 4090
        totalLocalDurationMs += 15000;
        phaseEstimates.motion.local_duration_estimate_ms += 15000;
      }

      // Local rendering estimation: approx 5 seconds per frame
      totalLocalDurationMs += imageCount * 5000;
      phaseEstimates.render.local_duration_estimate_ms += imageCount * 5000;

      sceneCost += shotCost;
      totalEst += shotCost;

      shotEstimates.push({
        shot_id: shot.shot_id,
        estimated_cost: Number(shotCost.toFixed(3)),
        reason: shotReason,
      });
    }

    sceneEstimates.push({
      scene_id: scene.scene_id,
      estimated_cost: Number(sceneCost.toFixed(3)),
      shots: shotEstimates,
    });
  }

  // Set totals
  const totals = {
    estimated_cost: Number(totalEst.toFixed(3)),
    local_duration_estimate_ms: totalLocalDurationMs,
  };

  // Convert schema definitions
  const estimateObj: Estimate = {
    movie_id: sequence.movie_id,
    ts: new Date().toISOString(),
    totals,
    phases: {
      block: {
        estimated_cost: Number(phaseEstimates.block.estimated_cost.toFixed(3)),
        local_duration_estimate_ms:
          phaseEstimates.block.local_duration_estimate_ms,
      },
      render: {
        estimated_cost: Number(phaseEstimates.render.estimated_cost.toFixed(3)),
        local_duration_estimate_ms:
          phaseEstimates.render.local_duration_estimate_ms,
      },
      style: {
        estimated_cost: Number(phaseEstimates.style.estimated_cost.toFixed(3)),
        local_duration_estimate_ms:
          phaseEstimates.style.local_duration_estimate_ms,
      },
      motion: {
        estimated_cost: Number(phaseEstimates.motion.estimated_cost.toFixed(3)),
        local_duration_estimate_ms:
          phaseEstimates.motion.local_duration_estimate_ms,
      },
      audio: {
        estimated_cost: Number(phaseEstimates.audio.estimated_cost.toFixed(3)),
        local_duration_estimate_ms:
          phaseEstimates.audio.local_duration_estimate_ms,
      },
    },
    scenes: sceneEstimates,
  };

  const parseResult = EstimateSchema.safeParse(estimateObj);
  if (!parseResult.success) {
    console.warn(
      `[CostEstimator] Validation warning for estimate: ${JSON.stringify(parseResult.error.format())}`,
    );
  }

  return estimateObj;
}

export function writeEstimate(governanceDir: string, estimate: Estimate): void {
  if (!fs.existsSync(governanceDir)) {
    fs.mkdirSync(governanceDir, { recursive: true });
  }
  fs.writeFileSync(
    path.join(governanceDir, "estimate.json"),
    JSON.stringify(estimate, null, 2),
  );
}
