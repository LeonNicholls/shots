import fsSync from "node:fs";
import fs from "node:fs/promises";
import path from "node:path";
import {
  DirectorScene,
  DirectorSequence,
  DirectorShot,
} from "../../schemas/director-sequence";
import {
  RenderManifest,
  RenderManifestShot,
} from "../../schemas/render-manifest";
import { getDefaultImageResolution, ImageModel } from "../../types/image-model";
import { ImageProvider } from "../../types/providers";
import { withFileLock, writeJsonAtomic } from "../../utils/atomic-json";
import {
  harmonizeShotLighting,
  LightingAnchor,
} from "../../utils/lighting-harmonizer";
import { PromptSanitizer } from "../../utils/prompt-sanitizer";
import {
  collectBodyWornOnlyPropIds,
  collectInitialWornDressingsByCharacter,
} from "../continuity-state";
import { normalizeMontageMetadataInSequence } from "../director-shotlist-generator";
import { MannequinEditor } from "../mannequin-editor";
import { PromptOptimizer } from "../prompt-optimizer";
import { ComfyImageProvider } from "../providers/comfy-image-provider";
import {
  AsyncSemaphore,
  GeminiBatchImageProvider,
} from "../providers/gemini-batch-image-provider";
import { filterActiveLimbInteractingCharacters } from "../shot-validator";
import { VisualQAGate } from "../visual-qa-gate";
import { DEFAULT_COMFY_VISION_MODEL } from "../providers/comfy-vision-provider";
import type { QaProviderChoice } from "../providers/llm-factory";
import { isOllamaCloudModel } from "../providers/ollama-client";
import { resolveCharacterPoseId } from "../pose-selector";
import { generateRenderPreviewHtml, pruneSequence } from "./blender-stage";
import { generateLocationRefs, loadStylePackBuffers } from "./location-refs";
import {
  findWorldStateActor,
  hasDirectorSpeakableDialogue,
  hasSignificantShotTransition,
  matchShotId,
} from "./prompts";
import { DirectorStageContext } from "./types";
import {
  collectExisting3DSetPropIds,
  generateDirectorAssets,
} from "./vault-assets";

export interface GenerateStyleOptions {
shotId?: string;
forceRender?: boolean;
interactive?: boolean;
upscale?: number;
stylePasses?: "auto" | 1 | 2 | 3;
batch?: boolean;
batchMinSize?: number;
batchPollIntervalMs?: number;
skipAssets?: boolean;
skipLocationRef?: boolean;
}

export interface StyleQaFlaggedShot {
  shot_id: string;
  frame: "start" | "mid" | "end";
  score?: number;
  styled_path: string;
  defects: string[];
  warnings: string[];
  repair_hint?: string;
}

export interface StyleQaSummary {
  total_shots: number;
  styled_shots: number;
  qa_passed: number;
  qa_failed: number;
  qa_skipped: number;
  flagged_shots: StyleQaFlaggedShot[];
  recommended_retry_command: string | null;
}

export interface StyleQaSummaryOptions {
  shotId?: string;
  outputDir?: string;
  imageModel?: string;
  resolution?: string;
  stylePasses?: "auto" | 1 | 2 | 3;
}

/**
 * Builds a copy-pasteable `director style` command to re-run specific shots
 * while preserving the active model/resolution/output options.
 */
export function buildStyleRetryCommand(params: {
  movieId: string;
  shotIds: string[];
  outputDir?: string;
  imageModel?: string;
  resolution?: string;
  stylePasses?: "auto" | 1 | 2 | 3;
}): string {
  const uniqueIds: string[] = [];
  for (const id of params.shotIds) {
    const clean = String(id || "").trim();
    if (clean && !uniqueIds.includes(clean)) uniqueIds.push(clean);
  }
  const parts = [
    "npx tsx src/cli.ts director style",
    `--movie-id ${params.movieId}`,
    "--skip-assets",
    "--skip-location-ref",
  ];
  const out = String(params.outputDir || "").trim();
  if (out && out !== "./output" && out !== "output") {
    parts.push(`-o ${out}`);
  }
  const model = String(params.imageModel || "").trim();
  if (model && model !== "nano-banana-3" && model !== "gemini-nano-banana-3") {
    parts.push(`--image-model ${model}`);
  }
  const res = String(params.resolution || "").trim();
  if (res) {
    parts.push(`--resolution ${res}`);
  }
  if (params.stylePasses !== undefined && params.stylePasses !== "auto") {
    parts.push(`--style-passes ${params.stylePasses}`);
  }
  parts.push("--force-render");
  parts.push(`--shots ${uniqueIds.join(",")}`);
  return parts.join(" ");
}

/**
 * Scans per-shot QA reports (`turns/qa_report.json`, `turns_mid`, `turns_end`)
 * under `outDir` and builds a structured summary plus recommended retry command.
 */
export function collectStyleQaSummary(
  outDir: string,
  sequence: DirectorSequence,
  manifest: RenderManifest,
  options: StyleQaSummaryOptions = {},
): StyleQaSummary {
  const manifestByShot = new Map<string, RenderManifestShot>(
    (manifest?.shots || []).map((ms) => [ms.shot_id, ms]),
  );
  const frameDefs: Array<{
    frame: "start" | "mid" | "end";
    turnsDir: string;
    defaultFile: string;
    manifestKey: "styled_path" | "styled_mid_path" | "styled_end_path";
  }> = [
    {
      frame: "start",
      turnsDir: "turns",
      defaultFile: "styled_base.png",
      manifestKey: "styled_path",
    },
    {
      frame: "mid",
      turnsDir: "turns_mid",
      defaultFile: "styled_mid.png",
      manifestKey: "styled_mid_path",
    },
    {
      frame: "end",
      turnsDir: "turns_end",
      defaultFile: "styled_end.png",
      manifestKey: "styled_end_path",
    },
  ];

  let totalShots = 0;
  let styledShots = 0;
  let qaPassed = 0;
  let qaFailed = 0;
  let qaSkipped = 0;
  const flaggedShots: StyleQaFlaggedShot[] = [];

  for (const scene of sequence.scenes || []) {
    for (const shot of scene.shots || []) {
      if (options.shotId && !matchShotId(options.shotId, shot.shot_id)) {
        continue;
      }
      totalShots++;
      const ms = manifestByShot.get(shot.shot_id);
      const startRel = ms?.styled_path || path.join("shots", shot.shot_id, "styled_base.png");
      const startAbs = path.join(outDir, startRel);
      try {
        if (fsSync.existsSync(startAbs)) styledShots++;
      } catch {
        // ignore fs errors
      }

      let foundAnyQa = false;
      for (const fd of frameDefs) {
        const qaPath = path.join(outDir, "shots", shot.shot_id, fd.turnsDir, "qa_report.json");
        try {
          if (!fsSync.existsSync(qaPath)) continue;
          const report = JSON.parse(fsSync.readFileSync(qaPath, "utf-8"));
          if (!report || typeof report !== "object") continue;
          foundAnyQa = true;
          if (report.passed === true) {
            qaPassed++;
          } else if (report.passed === false) {
            qaFailed++;
            const relStyled =
              (ms?.[fd.manifestKey] as string | null | undefined) ||
              path.join("shots", shot.shot_id, fd.defaultFile);
            flaggedShots.push({
              shot_id: shot.shot_id,
              frame: fd.frame,
              ...(typeof report.score === "number" ? { score: report.score } : {}),
              styled_path: path.join(outDir, relStyled),
              defects: Array.isArray(report.defects)
                ? report.defects.map((d: unknown) => String(d))
                : [],
              warnings: Array.isArray(report.warnings)
                ? report.warnings.map((w: unknown) => String(w))
                : [],
              ...(typeof report.repairPromptDelta === "string" && report.repairPromptDelta.trim()
                ? { repair_hint: report.repairPromptDelta.trim() }
                : {}),
            });
          }
        } catch {
          // ignore corrupt/unreadable QA report
        }
      }
      if (!foundAnyQa) qaSkipped++;
    }
  }

  const recommendedRetryCommand =
    flaggedShots.length > 0
      ? buildStyleRetryCommand({
          movieId: sequence.movie_id,
          shotIds: flaggedShots.map((f) => f.shot_id),
          outputDir: options.outputDir,
          imageModel: options.imageModel,
          resolution: options.resolution,
          stylePasses: options.stylePasses,
        })
      : null;

  return {
    total_shots: totalShots,
    styled_shots: styledShots,
    qa_passed: qaPassed,
    qa_failed: qaFailed,
    qa_skipped: qaSkipped,
    flagged_shots: flaggedShots,
    recommended_retry_command: recommendedRetryCommand,
  };
}

/**
 * Formats a concise Style QA summary and recommended next-step block for CLI logs.
 */
export function formatStyleQaSummaryLines(
  summary: StyleQaSummary,
  movieId: string,
  previewHtmlPath?: string,
): string[] {
  const lines: string[] = [];
  const totalEval = summary.qa_passed + summary.qa_failed;

  if (summary.flagged_shots.length > 0) {
    lines.push(
      `📊 Style QA Summary: ${summary.qa_passed}/${totalEval} QA-evaluated frame(s) passed, ${summary.qa_failed} flagged (${summary.styled_shots}/${summary.total_shots} styled):`,
    );
    for (const f of summary.flagged_shots) {
      const scoreTag = f.score !== undefined ? ` (score=${f.score})` : "";
      const defectText = f.defects.length > 0 ? f.defects.join("; ") : "QA check failed";
      lines.push(
        `  ⚠️ ${f.shot_id} [${f.frame}]${scoreTag}: ${defectText} -> ${f.styled_path}`,
      );
    }
    lines.push(
      `👉 Recommended next step: inspect flagged frames${previewHtmlPath ? ` in ${previewHtmlPath}` : ""}; to re-run flagged shot(s):`,
    );
    if (summary.recommended_retry_command) {
      lines.push(`   ${summary.recommended_retry_command}`);
    }
  } else if (summary.qa_passed > 0) {
    lines.push(
      `📊 Style QA Summary: ${summary.qa_passed}/${summary.qa_passed} QA-evaluated frame(s) passed (${summary.styled_shots}/${summary.total_shots} styled).`,
    );
    lines.push(
      `👉 Recommended next step: review ${previewHtmlPath || "render_preview.html"} or proceed to "npx tsx src/cli.ts director motion --movie-id ${movieId}".`,
    );
  }
  return lines;
}

export async function generateStyle(
stageCtx: DirectorStageContext,
sequence: DirectorSequence,
manifest: RenderManifest,
options?: GenerateStyleOptions,
): Promise<void> {
  normalizeMontageMetadataInSequence(sequence);
  if (!stageCtx.runContext) {
    stageCtx.initRunContext(sequence.movie_id);
  }
  if (
    !options?.shotId &&
    stageCtx.options.minPriority &&
    stageCtx.options.minPriority !== "all"
  ) {
    const pruned = pruneSequence(stageCtx, sequence, manifest, {
      minPriority: stageCtx.options.minPriority,
    });
    if (pruned.removedShotIds.length > 0) {
      console.log(
        `  ✂️ Pruned ${pruned.removedShotIds.length} shot(s) via --priority ${stageCtx.options.minPriority}: ${pruned.removedShotIds.join(", ")}`,
      );
    }
  }
  const outDir = stageCtx.getOutputDir(sequence.movie_id);
  const outputBase = stageCtx.options.outputDir || "./output";
  const primaryScene = sequence.scenes[0];
  if (!primaryScene) throw new Error("No scenes found in sequence.");
  const allSceneShots = sequence.scenes.flatMap((sc) =>
    (sc.shots || []).map((shot) => ({ scene: sc, shot })),
  );
  const forceRender = !!(options?.forceRender || stageCtx.options.forceRender);
  const isInteractive = !!(options?.interactive || stageCtx.options.interactive);
  const useBatchFlag = options?.batch ?? stageCtx.options.batch ?? false;
  if (useBatchFlag && isInteractive) {
    throw new Error("--batch cannot be combined with --interactive mode.");
  }
  if (options?.stylePasses !== undefined) {
    stageCtx.options.stylePasses = options.stylePasses;
  }
  const upscaleFactor = options?.upscale ?? stageCtx.options.upscale;
  const upscaler =
    upscaleFactor && upscaleFactor > 1 ? stageCtx.createUpscaler() : undefined;

  // Auto-generate missing assets (character DNA sheets + prop references)
  if (!options?.skipAssets && stageCtx.characterBuffers.size === 0) {
    console.log("🏗 Auto-generating pre-production assets...");
    await generateDirectorAssets(stageCtx, sequence);
  }

  // Load character DNA sheets from vault if not already cached
  const vaultDir = stageCtx.getVaultDir(sequence.movie_id, sequence);
  for (const char of sequence.characters) {
    const presence = String((char as any)?.presence || "").toLowerCase();
    if (presence === "voice_only" || presence === "off_screen") {
      stageCtx.characterBuffers.delete(char.id);
      continue;
    }
    if (!stageCtx.characterBuffers.has(char.id)) {
      const charDnaPath = path.join(
        vaultDir,
        "characters",
        char.id,
        "dna_sheet.png",
      );
      try {
        const buffer = await fs.readFile(charDnaPath);
        stageCtx.characterBuffers.set(char.id, buffer);
        console.log(`  👥 Loaded DNA Sheet for ${char.id} from vault`);
      } catch {
        /* Not available */
      }
    }
    if (!stageCtx.characterProfileBuffers.has(char.id)) {
      const charProfilePath = path.join(
        vaultDir,
        "characters",
        char.id,
        "side_profile.png",
      );
      try {
        const pBuf = await fs.readFile(charProfilePath);
        stageCtx.characterProfileBuffers.set(char.id, pBuf);
        console.log(`  👤 Loaded Side-Profile Sheet for ${char.id} from vault`);
      } catch {
        /* Companion side-profile optional */
      }
    }
  }
  const stylePack = await loadStylePackBuffers(vaultDir, sequence, 3);
  const cinematographyLock = sequence.metadata?.cinematography_lock?.trim() || undefined;
  const defaultStyleRes =
    stageCtx.options.resolution || getDefaultImageResolution(stageCtx.options.imageModel);
  if (stylePack.buffers.length > 0) {
    console.log(
      `  🎨 Loaded ${stylePack.buffers.length} curated Style Pack reference(s) from vault`,
    );
  }
  // Load prop references from vault if not already cached (excluding props already modeled in the 3D set
  // or body-worn-only dressings baked directly into a character's DNA sheet)
  const existing3DSetPropIds = await collectExisting3DSetPropIds(stageCtx, 
    sequence,
    manifest,
  );
  const bodyWornOnlyPropIds = collectBodyWornOnlyPropIds(sequence);
  for (const prop of sequence.props || []) {
    const upperPropId = String(prop.id || "")
      .trim()
      .toUpperCase();
    if (
      existing3DSetPropIds.has(upperPropId) ||
      bodyWornOnlyPropIds.has(upperPropId)
    ) {
      stageCtx.propBuffers.delete(prop.id);
      continue;
    }
    if (!stageCtx.propBuffers.has(prop.id)) {
      const propRefPath = path.join(
        vaultDir,
        "props",
        prop.id,
        "reference.png",
      );
      try {
        const buffer = await fs.readFile(propRefPath);
        stageCtx.propBuffers.set(prop.id, buffer);
        console.log(
          `  📦 Loaded Reference Image for Prop: ${prop.id} from vault`,
        );
      } catch {
        /* Not available */
      }
    }
  }

  // Create VisualQAGate for automated visual invariant validation
  let qaGate: VisualQAGate | undefined = undefined;
  const resolvedQaProvider: QaProviderChoice =
    stageCtx.options.qaProvider ||
    (process.env.QA_PROVIDER as QaProviderChoice | undefined) ||
    (stageCtx.llmProvider.apiKey || process.env.GEMINI_API_KEY
      ? "gemini"
      : "ollama");
  const resolvedQaModel =
    stageCtx.options.qaModel ||
    (resolvedQaProvider === "comfyui"
      ? process.env.COMFY_VISION_MODEL || DEFAULT_COMFY_VISION_MODEL
      : resolvedQaProvider === "ollama"
        ? process.env.OLLAMA_VISION_MODEL || "qwen4:35b-a3b-q4_K_M"
        : process.env.GEMINI_MODEL || "gemini-helium");
  if (stageCtx.options.qaEnabled !== false) {
    qaGate = new VisualQAGate({
      provider: resolvedQaProvider,
      apiKey: stageCtx.llmProvider.apiKey || process.env.GEMINI_API_KEY,
      model: resolvedQaModel,
      useDecisionGate: stageCtx.options.qaDecisionGate,
      decisionProvider: stageCtx.options.decisionProvider,
      decisionProviderType: stageCtx.options.decisionProviderType,
      decisionModel: stageCtx.options.decisionModel,
      comfyUrl:
        stageCtx.options.comfyUrl ||
        process.env.COMFYUI_URL ||
        process.env.COMFY_URL,
      comfyOutputPath: process.env.COMFYUI_OUTPUT_PATH,
      onBeforeComfyCall: stageCtx.isOllamaFastLlm
        ? () =>
            stageCtx.promptOptimizer.unloadIfUsed?.() ?? Promise.resolve()
        : undefined,
    });
  }

  // Create image provider(s) and MannequinEditor(s)
  const batchSetup = stageCtx.createBatchImageSetup(outDir, options);
  const gpuSemaphore = batchSetup ? new AsyncSemaphore(1) : undefined;
  const llmSemaphore = batchSetup ? new AsyncSemaphore(6) : undefined;
  const isLocalGpuQa =
    (resolvedQaProvider === "ollama" && !isOllamaCloudModel(resolvedQaModel)) ||
    resolvedQaProvider === "comfyui";
  const batchPromptOptimizer = llmSemaphore
    ? stageCtx.wrapPromptOptimizerForBatch(
        stageCtx.promptOptimizer,
        stageCtx.isOllamaFastLlm ? gpuSemaphore! : llmSemaphore,
      )
    : stageCtx.promptOptimizer;
  const batchQaGate =
    batchSetup && qaGate
      ? stageCtx.wrapQaGateForBatch(
          qaGate,
          isLocalGpuQa ? gpuSemaphore! : llmSemaphore!,
        )
      : qaGate;

  const imageProvider = batchSetup
    ? batchSetup.trackedRealTimeProvider
    : stageCtx.createImageProvider();
  const mannequinEditor = new MannequinEditor(
    imageProvider,
    stageCtx.promptOptimizer,
    stageCtx.options.imageModel || ImageModel.NANO_BANANA_3,
    qaGate,
  );
  const batchMannequinEditor = batchSetup
    ? new MannequinEditor(
        batchSetup.trackedBatchProvider,
        batchPromptOptimizer,
        stageCtx.options.imageModel || ImageModel.NANO_BANANA_3,
        batchQaGate,
      )
    : mannequinEditor;

  console.log(
    `🎨 Generating styled keyframe images for movie ${sequence.movie_id} (MannequinEditor${batchSetup ? ", Batch Mode" : ""})...`,
  );
  console.log(
    `  📊 Loaded ${stageCtx.characterBuffers.size} character DNA sheet(s), ${stageCtx.propBuffers.size} prop reference(s)`,
  );
  if (qaGate) {
    console.log(
      `  🛡️ Automated Visual QA Gate: ENABLED (Provider: ${resolvedQaProvider || "gemini"})`,
    );
  }
  if (upscaler && upscaleFactor) {
    console.log(
      `  🔍 RTX Image Upscaling: ENABLED (${upscaleFactor}x via ComfyUI)`,
    );
  }
  let locationRefRealisticBuf: Buffer | undefined = undefined;
  let rawLocationRefBuf: Buffer | undefined = undefined;
  let locationRefRealisticBySet = new Map<string, Buffer>();
  let rawLocationRefBySet = new Map<string, Buffer>();

  if (options?.skipLocationRef) {
    const rawLocRel = manifest.location_ref_path || "location_ref.png";
    const realLocRel = manifest.location_ref_realistic_path || "location_ref_realistic.png";
    try {
      rawLocationRefBuf = await fs.readFile(path.join(outDir, rawLocRel));
    } catch {
      // optional
    }
    try {
      locationRefRealisticBuf = await fs.readFile(path.join(outDir, realLocRel));
    } catch {
      // optional
    }
    for (const [setId, relRaw] of Object.entries(manifest.location_ref_paths || {})) {
      try {
        rawLocationRefBySet.set(setId, await fs.readFile(path.join(outDir, relRaw)));
      } catch {
        // optional
      }
      const relReal =
        manifest.location_ref_realistic_paths?.[setId] ||
        `location_ref_realistic_${setId}.png`;
      try {
        locationRefRealisticBySet.set(setId, await fs.readFile(path.join(outDir, relReal)));
      } catch {
        // optional
      }
    }
  } else {
    const locRes = await generateLocationRefs(stageCtx, sequence, manifest, {
      shotId: options?.shotId,
      force: forceRender,
      batch: useBatchFlag,
      upscale: upscaleFactor,
      interactive: isInteractive,
      persistManifest: false,
      qaGate,
      batchQaGate,
      batchSetup,
      mannequinEditor,
      batchMannequinEditor,
      upscaler,
      gpuSemaphore,
    });
    locationRefRealisticBuf = locRes.locationRefRealisticBuf;
    rawLocationRefBuf = locRes.rawLocationRefBuf;
    locationRefRealisticBySet = locRes.locationRefRealisticBySet;
    rawLocationRefBySet = locRes.rawLocationRefBySet;
  }
  // Build 3D world positions of hero props from shot metadata (`props_in_frame` and prop insert/CU cameras),
  // falling back to standing set JSON definitions only for props not found in the rendered manifest.
  const propWorldLocations: Record<string, [number, number, number]> = {};
  for (const ms of manifest.shots) {
    try {
      const metaRaw = await fs.readFile(
        path.join(outDir, ms.metadata_path),
        "utf8",
      );
      const meta = JSON.parse(metaRaw);
      if (Array.isArray(meta?.props_in_frame)) {
        for (const p of meta.props_in_frame) {
          const pid = String(p?.prop_id || "")
            .trim()
            .toUpperCase();
          if (
            pid &&
            Array.isArray(p?.world_location) &&
            p.world_location.length === 3
          ) {
            propWorldLocations[pid] = [
              Number(p.world_location[0]),
              Number(p.world_location[1]),
              Number(p.world_location[2]),
            ];
          }
        }
      }
      const camName = String(meta?.camera?.name || "");
      const matchCam = camName.match(/^CAM_(?:INSERT|CU|ECU)_(.+)$/i);
      if (
        matchCam &&
        Array.isArray(meta?.camera?.location) &&
        meta.camera.location.length === 3 &&
        Array.isArray(meta?.camera?.rotation_euler_rad) &&
        meta.camera.rotation_euler_rad.length === 3
      ) {
        const pid = matchCam[1].toUpperCase();
        if (stageCtx.propBuffers.has(pid) && !propWorldLocations[pid]) {
          const [rx, ry, rz] = meta.camera.rotation_euler_rad.map(Number);
          const cx = Math.cos(rx),
            sx = Math.sin(rx);
          const cy = Math.cos(ry),
            sy = Math.sin(ry);
          const cz = Math.cos(rz),
            sz = Math.sin(rz);
          // Camera forward (-Z) in world space for Blender XYZ Euler
          const fx = -(cz * sy * cx + sz * sx);
          const fy = -(sz * sy * cx - cz * sx);
          const fz = -(cy * cx);
          const loc = meta.camera.location.map(Number);
          const dist = 1.1936;
          propWorldLocations[pid] = [
            loc[0] + fx * dist,
            loc[1] + fy * dist,
            loc[2] + fz * dist,
          ];
        }
      }
    } catch {
      // ignore missing metadata file
    }
  }

  try {
    const setsDir = path.join(process.cwd(), "blender", "sets");
    const setFiles = await fs.readdir(setsDir).catch(() => [] as string[]);
    for (const file of setFiles) {
      if (!file.endsWith(".json")) continue;
      try {
        const setJson = JSON.parse(
          await fs.readFile(path.join(setsDir, file), "utf8"),
        );
        if (Array.isArray(setJson?.hero_props)) {
          for (const hp of setJson.hero_props) {
            const id = String(hp?.blender_name || hp?.name || "")
              .trim()
              .toUpperCase();
            if (
              id &&
              !propWorldLocations[id] &&
              Array.isArray(hp?.location) &&
              hp.location.length === 3 &&
              stageCtx.propBuffers.has(id)
            ) {
              propWorldLocations[id] = [
                Number(hp.location[0]),
                Number(hp.location[1]),
                Number(hp.location[2]),
              ];
            }
          }
        }
      } catch {
        // ignore malformed set JSON
      }
    }
  } catch {
    // ignore if blender/sets is unavailable
  }

  if (options?.shotId) {
    const matchingShots = allSceneShots.filter(({ shot: s }) =>
      matchShotId(options.shotId, s.shot_id),
    );
    if (matchingShots.length === 0) {
      console.warn(
        `  ⚠️ Requested shot "${options.shotId}" was not found in director sequence (${allSceneShots.map(({ shot: s }) => s.shot_id).join(", ")}).`,
      );
      return;
    }
  }

  const exactStyleCache = new Map<
    string,
    { shotId: string; buffer: Buffer }
  >();
  const cameraPlateCache = new Map<
    string,
    { shotId: string; buffer: Buffer }
  >();
  const shotStyledCache = new Map<string, Buffer>();
  const styleMasterBySet = new Map<
    string,
    { shotId: string; buffer: Buffer }
  >();
  const lastCharStyledBySet = new Map<
    string,
    { shotId: string; buffer: Buffer }
  >();
  const charShotCountBySet = new Map<string, number>();
  const charLightingAnchorBySet = new Map<string, LightingAnchor>();
  const setLightingAnchorBySet = new Map<string, LightingAnchor>();

  for (const sc of sequence.scenes) {
    const sKey = sc.standing_set_id || sc.scene_id || "default";
    if (setLightingAnchorBySet.has(sKey)) continue;
    const chosenStyled =
      (sc.standing_set_id
        ? locationRefRealisticBySet.get(sc.standing_set_id)
        : undefined) ?? locationRefRealisticBuf;
    const chosenBeauty =
      (sc.standing_set_id
        ? rawLocationRefBySet.get(sc.standing_set_id)
        : undefined) ?? rawLocationRefBuf;
    if (chosenStyled && chosenBeauty) {
      setLightingAnchorBySet.set(sKey, {
        shotId: "location_ref",
        styledBuffer: chosenStyled,
        beautyBuffer: chosenBeauty,
      });
    }
  }
  if (
    locationRefRealisticBuf &&
    rawLocationRefBuf &&
    !setLightingAnchorBySet.has("default")
  ) {
    setLightingAnchorBySet.set("default", {
      shotId: "location_ref",
      styledBuffer: locationRefRealisticBuf,
      beautyBuffer: rawLocationRefBuf,
    });
  }

  const isQaReportCacheEligible = (report: any): boolean =>
    !report ||
    (report.identityMatched !== false &&
      report.scaleAndOrientationMatched !== false &&
      report.noDuplicateCharacters !== false);

  const readOptionalQaReport = (shotDirPath: string): any => {
    try {
      const qaPath = path.join(shotDirPath, "turns", "qa_report.json");
      if (!fsSync.existsSync(qaPath)) return undefined;
      return JSON.parse(fsSync.readFileSync(qaPath, "utf8"));
    } catch {
      return undefined;
    }
  };

  const resolvePrimaryCharInfo = (
    s: DirectorShot,
    bMeta: any,
  ):
    | {
        charId: string;
        mannequinColor?: string;
        yawDeg?: number;
        isPortraitAnchorEligible: boolean;
      }
    | undefined => {
    const charsInFrame: any[] = Array.isArray(bMeta?.characters_in_frame)
      ? bMeta.characters_in_frame
      : [];
    if (charsInFrame.length === 0) return undefined;
    const subjUpper = String(s.subject || "").trim().toUpperCase();
    let matchedEntry: any;
    if (subjUpper) {
      matchedEntry = charsInFrame.find(
        (c) => String(c?.character_id || "").trim().toUpperCase() === subjUpper,
      );
    }
    if (!matchedEntry && charsInFrame.length === 1 && charsInFrame[0]?.character_id) {
      matchedEntry = charsInFrame[0];
    }
    if (!matchedEntry?.character_id) return undefined;

    const upperShotType = String(
      s.shot_type || (s as any).camera?.shot_type || "",
    )
      .trim()
      .toUpperCase();
    const isWideOrInsert = [
      "WS",
      "EWS",
      "LS",
      "MWS",
      "ESTABLISHING",
      "MASTER",
      "INSERT",
    ].includes(upperShotType);
    const isBackTurned =
      matchedEntry.facing_camera === false ||
      /\b(?:back|rear|away\s+from\s+camera)\b/i.test(
        String(matchedEntry.facing_direction || ""),
      );
    const hasTooSmallBox =
      Array.isArray(matchedEntry.box_2d) &&
      matchedEntry.box_2d.length === 4 &&
      (matchedEntry.box_2d[2] - matchedEntry.box_2d[0] < 0.24 ||
        matchedEntry.box_2d[3] - matchedEntry.box_2d[1] < 0.6);

    return {
      charId: String(matchedEntry.character_id).trim().toUpperCase(),
      mannequinColor: matchedEntry.mannequin_color
        ? String(matchedEntry.mannequin_color).trim().toLowerCase()
        : undefined,
      yawDeg:
        typeof matchedEntry.yaw_deg === "number" &&
        Number.isFinite(matchedEntry.yaw_deg)
          ? matchedEntry.yaw_deg
          : undefined,
      isPortraitAnchorEligible:
        !isWideOrInsert && !isBackTurned && !hasTooSmallBox,
    };
  };

  const loadOptionalIdPass = async (
    metaObj: any,
    manifestRelIdPath?: string | null,
    fallbackShotDir?: string,
  ): Promise<Buffer | undefined> => {
    const candidates: string[] = [];
    if (manifestRelIdPath) {
      candidates.push(
        path.isAbsolute(manifestRelIdPath)
          ? manifestRelIdPath
          : path.join(outDir, manifestRelIdPath),
      );
    }
    if (metaObj?.id_pass_path) {
      const p = String(metaObj.id_pass_path);
      if (path.isAbsolute(p)) {
        candidates.push(p);
      } else {
        candidates.push(path.join(outDir, p));
        if (fallbackShotDir) candidates.push(path.join(fallbackShotDir, p));
      }
    }
    for (const candidate of candidates) {
      if (fsSync.existsSync(candidate)) {
        try {
          return await fs.readFile(candidate);
        } catch {
          // continue to next candidate
        }
      }
    }
    return undefined;
  };

  const computePoseCacheKeys = (
    s: DirectorShot,
    shotScene: DirectorScene,
    mShot: RenderManifest["shots"][number],
    bMeta: any,
  ): {
    exactPoseKey: string | null;
    cameraKey: string | null;
    cameraZoneKey: string | null;
  } => {
    if (
      Array.isArray((s as any).interacting_characters) &&
      (s as any).interacting_characters.length > 0
    ) {
      return { exactPoseKey: null, cameraKey: null, cameraZoneKey: null };
    }
    const rawCameraName = mShot?.camera_name
      ? String(mShot.camera_name).trim()
      : null;
    if (!rawCameraName)
      return { exactPoseKey: null, cameraKey: null, cameraZoneKey: null };
    const setPrefix =
      shotScene.standing_set_id && sequence.scenes.length > 1
        ? `${shotScene.standing_set_id}:`
        : "";
    const cameraKey = `${setPrefix}${rawCameraName}`;

    const beatWs =
      s.beat && Array.isArray((shotScene as any).world_states)
        ? (shotScene as any).world_states.find(
            (w: any) => w?.beat_id === s.beat,
          )
        : undefined;
    const getWsActor = (cid: string): any => {
      const up = cid.trim().toUpperCase();
      if (!up || !beatWs) return undefined;
      if (beatWs.actors && !Array.isArray(beatWs.actors) && typeof beatWs.actors === "object") {
        return (
          beatWs.actors[up] ||
          Object.entries(beatWs.actors).find(
            ([k]) => k.toUpperCase() === up,
          )?.[1]
        );
      }
      if (Array.isArray(beatWs.characters)) {
        return beatWs.characters.find(
          (a: any) =>
            String(a?.id || a?.character_id || "")
              .trim()
              .toUpperCase() === up,
        );
      }
      if (Array.isArray(beatWs.actors)) {
        return beatWs.actors.find(
          (a: any) =>
            String(a?.character_id || a?.id || "")
              .trim()
              .toUpperCase() === up,
        );
      }
      return undefined;
    };

    let zoneSuffix = "";
    const subjId = String(s.subject || "").toUpperCase();
    const actorEntry = subjId ? getWsActor(subjId) : undefined;
    if ((actorEntry as any)?.zone) {
      zoneSuffix = String((actorEntry as any).zone).trim().toLowerCase();
    }
    let cameraZoneKey = zoneSuffix
      ? `${cameraKey}|${zoneSuffix}`
      : cameraKey;

    const charsInMeta: any[] = Array.isArray(bMeta?.characters_in_frame)
      ? bMeta.characters_in_frame
      : [];
    const primaryMeta =
      (subjId
        ? charsInMeta.find(
            (c) => String(c?.character_id || "").trim().toUpperCase() === subjId,
          )
        : undefined) ||
      (charsInMeta.length === 1 ? charsInMeta[0] : undefined);
    if (
      typeof primaryMeta?.yaw_deg === "number" &&
      Number.isFinite(primaryMeta.yaw_deg)
    ) {
      const y = primaryMeta.yaw_deg;
      const pol =
        Math.abs(y) >= 110
          ? "B"
          : y <= -12
            ? "L"
            : y >= 12
              ? "R"
              : "F";
      cameraZoneKey = `${cameraZoneKey}|face=${pol}`;
    }

    if (
      Array.isArray(bMeta?.camera?.location) &&
      bMeta.camera.location.length >= 3
    ) {
      const locSig = bMeta.camera.location
        .slice(0, 3)
        .map((n: any) => (Math.round(Number(n) * 4) / 4).toFixed(2))
        .join(",");
      const rotDegArr =
        Array.isArray(bMeta.camera.rotation_euler_rad) &&
        bMeta.camera.rotation_euler_rad.length >= 3
          ? bMeta.camera.rotation_euler_rad
              .slice(0, 3)
              .map((r: any) => (Number(r) * 180) / Math.PI)
          : Array.isArray(bMeta.camera.rotation_euler) &&
              bMeta.camera.rotation_euler.length >= 3
            ? bMeta.camera.rotation_euler.slice(0, 3).map(Number)
            : null;
      const rotSig = rotDegArr
        ? `${Math.round(rotDegArr[0] / 5) * 5},${Math.round(rotDegArr[2] / 5) * 5}`
        : "0,0";
      const wall =
        String(bMeta?.camera_backdrop?.background_wall || "")
          .trim()
          .toLowerCase() || "unknown";
      cameraZoneKey = `${cameraZoneKey}|pose=${wall}:${locSig}:${rotSig}`;
    }

    const isStaticShot =
      (s.camera_movement || "static").trim().toLowerCase() === "static" &&
      !mShot.beauty_end_path &&
      mShot.end_frame == null;
    if (
      !isStaticShot ||
      !bMeta ||
      !Array.isArray(bMeta.characters_in_frame)
    ) {
      return { exactPoseKey: null, cameraKey, cameraZoneKey };
    }
    const charSig = [...bMeta.characters_in_frame]
      .sort((a: any, b: any) =>
        String(a?.character_id || "").localeCompare(
          String(b?.character_id || ""),
        ),
      )
      .map((c: any) => {
        const box = Array.isArray(c?.box_2d)
          ? c.box_2d.map((n: number) => Number(n).toFixed(2)).join(",")
          : "";
        const cid = String(c?.character_id || "");
        const wsActor = getWsActor(cid);
        const cond = String(wsActor?.condition || "").trim();
        const ward = String(wsActor?.wardrobe_state || "").trim();
        const held = Array.isArray(wsActor?.props_held)
          ? wsActor.props_held
              .map((p: any) => String(p || "").trim().toUpperCase())
              .filter(Boolean)
              .sort()
              .join(",")
          : "";
        const poseId = resolveCharacterPoseId(cid, s, c, wsActor) || "";
        return `${cid}:${c?.posture || ""}:${c?.screen_side || ""}:${c?.facing_direction || ""}:${box}|cond=${cond}|ward=${ward}|held=${held}${poseId ? `|pose=${poseId}` : ""}`;
      })
      .join(";");
    const propsSig = Array.isArray(bMeta.props_in_frame)
      ? bMeta.props_in_frame
          .map((p: any) => String(p?.prop_id || "").trim().toUpperCase())
          .filter(Boolean)
          .sort()
          .join(",")
      : "";
    const exactPoseKey = `${cameraZoneKey}|${s.shot_type || "MS"}|${s.subject || ""}|${s.look_direction || ""}|${charSig}|props=${propsSig}`;
    return { exactPoseKey, cameraKey, cameraZoneKey };
  };

  const forceRefreshedCharAnchorKeys = new Set<string>();
  if (forceRender && options?.shotId) {
    const matchingTargetShots = allSceneShots.filter(({ shot: ts }) =>
      matchShotId(options.shotId, ts.shot_id),
    );
    if (matchingTargetShots.length > 1) {
      for (const { scene: tScene, shot: tShot } of matchingTargetShots) {
        const tMShot = manifest.shots.find(
          (m) => m.shot_id === tShot.shot_id,
        );
        if (!tMShot?.metadata_path) continue;
        try {
          const tMetaPath = path.join(outDir, tMShot.metadata_path);
          if (!fsSync.existsSync(tMetaPath)) continue;
          const tMeta = JSON.parse(await fs.readFile(tMetaPath, "utf8"));
          if (tMeta?.is_montage || (tShot as any).is_montage) continue;
          const info = resolvePrimaryCharInfo(tShot, tMeta);
          if (info?.isPortraitAnchorEligible) {
            const sKey =
              tScene.standing_set_id || tScene.scene_id || "default";
            forceRefreshedCharAnchorKeys.add(`${sKey}:${info.charId}`);
          }
        } catch {
          // ignore metadata read errors during target scan
        }
      }
    }
  }
  let hasStyledShotInBatch = false;

  const seedSkippedShotFromDisk = async (
    scene: DirectorScene,
    shot: DirectorShot,
  ): Promise<void> => {
    const priorMShot = manifest.shots.find((s) => s.shot_id === shot.shot_id);
    if (priorMShot?.styled_path && priorMShot?.metadata_path) {
      try {
        const priorStyledPath = path.join(outDir, priorMShot.styled_path);
        const priorMetaPath = path.join(outDir, priorMShot.metadata_path);
        const priorBeautyPath = priorMShot.beauty_path
          ? path.join(outDir, priorMShot.beauty_path)
          : undefined;
        const priorStyledIsFresh =
          fsSync.existsSync(priorStyledPath) &&
          (!priorBeautyPath ||
            !fsSync.existsSync(priorBeautyPath) ||
            fsSync.statSync(priorStyledPath).mtimeMs + 1000 >=
              fsSync.statSync(priorBeautyPath).mtimeMs);
        if (priorStyledIsFresh && fsSync.existsSync(priorMetaPath)) {
          const priorBuf = await fs.readFile(priorStyledPath);
          const priorMeta = JSON.parse(
            await fs.readFile(priorMetaPath, "utf8"),
          );
          const priorQaReport = readOptionalQaReport(
            path.dirname(priorStyledPath),
          );
          const priorCacheEligible = isQaReportCacheEligible(priorQaReport);
          const skipSeqRefOverwrite = hasStyledShotInBatch && forceRender;
          if (
            priorCacheEligible &&
            !skipSeqRefOverwrite &&
            !priorMeta?.is_montage &&
            !(shot as any).is_montage &&
            Array.isArray(priorMeta?.characters_in_frame) &&
            priorMeta.characters_in_frame.length > 0
          ) {
            const setScopeKey =
              scene.standing_set_id || scene.scene_id || "default";
            charShotCountBySet.set(
              setScopeKey,
              (charShotCountBySet.get(setScopeKey) || 0) + 1,
            );
            if (!styleMasterBySet.has(setScopeKey)) {
              styleMasterBySet.set(setScopeKey, {
                shotId: shot.shot_id,
                buffer: priorBuf,
              });
            }
            let latestFrameBuf = priorBuf;
            if (priorMShot.styled_end_path) {
              const endPath = path.join(outDir, priorMShot.styled_end_path);
              if (fsSync.existsSync(endPath)) {
                latestFrameBuf = await fs.readFile(endPath);
              }
            }
            lastCharStyledBySet.set(setScopeKey, {
              shotId: shot.shot_id,
              buffer: latestFrameBuf,
            });
          }
          if (
            priorCacheEligible &&
            !priorMeta?.is_montage &&
            !(shot as any).is_montage &&
            priorBeautyPath &&
            fsSync.existsSync(priorBeautyPath)
          ) {
            const setScopeKey =
              scene.standing_set_id || scene.scene_id || "default";
            const priorBeautyBuf = await fs.readFile(priorBeautyPath);
            const priorIdPassBuf = await loadOptionalIdPass(
              priorMeta,
              priorMShot.id_pass_path,
              path.dirname(priorStyledPath),
            );
            const priorInfo = resolvePrimaryCharInfo(shot, priorMeta);
            const anchorObj: LightingAnchor = {
              shotId: shot.shot_id,
              characterId: priorInfo?.charId,
              yawDeg: priorInfo?.yawDeg,
              styledBuffer: priorBuf,
              beautyBuffer: priorBeautyBuf,
              idPassBuffer: priorIdPassBuf,
              mannequinColor: priorInfo?.mannequinColor,
            };
            if (!setLightingAnchorBySet.has(setScopeKey)) {
              setLightingAnchorBySet.set(setScopeKey, anchorObj);
            }
            if (priorInfo?.isPortraitAnchorEligible) {
              const charAnchorKey = `${setScopeKey}:${priorInfo.charId}`;
              if (
                !forceRefreshedCharAnchorKeys.has(charAnchorKey) &&
                !charLightingAnchorBySet.has(charAnchorKey)
              ) {
                charLightingAnchorBySet.set(charAnchorKey, anchorObj);
              }
            }
          }
          if (
            priorCacheEligible &&
            !stageCtx.options.forceRender &&
            !priorMeta?.is_montage &&
            !(shot as any).is_montage
          ) {
            const { exactPoseKey, cameraKey, cameraZoneKey } =
              computePoseCacheKeys(shot, scene, priorMShot, priorMeta);
            if (exactPoseKey && !exactStyleCache.has(exactPoseKey)) {
              exactStyleCache.set(exactPoseKey, {
                shotId: shot.shot_id,
                buffer: priorBuf,
              });
            }
            if (cameraZoneKey && !cameraPlateCache.has(cameraZoneKey)) {
              cameraPlateCache.set(cameraZoneKey, {
                shotId: shot.shot_id,
                buffer: priorBuf,
              });
            }
            if (
              cameraKey &&
              cameraZoneKey === cameraKey &&
              !cameraPlateCache.has(cameraKey)
            ) {
              cameraPlateCache.set(cameraKey, {
                shotId: shot.shot_id,
                buffer: priorBuf,
              });
            }
            shotStyledCache.set(shot.shot_id, priorBuf);
          }
        }
      } catch {
        // ignore cache seed read error
      }
    }
  };

  if (batchSetup) {
    await runBatchStyleWaves(stageCtx, {
      batchSetup,
      sequence,
      manifest,
      allSceneShots,
      outDir,
      forceRender,
      isInteractive,
      upscaleFactor,
      upscaler,
      gpuSemaphore: gpuSemaphore!,
      batchPromptOptimizer,
      mannequinEditor,
      batchMannequinEditor,
      qaGate,
      batchQaGate,
      options,
      propWorldLocations,
      stylePack,
      cinematographyLock,
      defaultStyleRes,
      locationRefRealisticBuf,
      locationRefRealisticBySet,
      exactStyleCache,
      cameraPlateCache,
      shotStyledCache,
      styleMasterBySet,
      lastCharStyledBySet,
      charShotCountBySet,
      charLightingAnchorBySet,
      setLightingAnchorBySet,
      seedSkippedShotFromDisk,
      resolvePrimaryCharInfo,
      loadOptionalIdPass,
      computePoseCacheKeys,
      isQaReportCacheEligible,
    });
  } else {
  for (const { scene, shot } of allSceneShots) {
    if (options?.shotId && !matchShotId(options.shotId, shot.shot_id)) {
      // When running --shot on a later shot, seed sequential reference and style caches from earlier already-styled shots on disk
      await seedSkippedShotFromDisk(scene, shot);
      continue;
    }

    const manifestShot = manifest.shots.find(
      (s) => s.shot_id === shot.shot_id,
    );
    if (!manifestShot) {
      console.warn(
        `  ⚠️ Shot ${shot.shot_id} not found in render manifest, skipping. Please run "director render" first.`,
      );
      continue;
    }

    const shotDir = path.join(outDir, "shots", shot.shot_id);
    const turnsDir = path.join(shotDir, "turns");
    await fs.mkdir(turnsDir, { recursive: true });
    if (stageCtx.options.forceRender) {
      try {
        const existingTurnFiles = await fs.readdir(turnsDir);
        for (const file of existingTurnFiles) {
          await fs.unlink(path.join(turnsDir, file));
        }
      } catch {
        // ignore cleanup errors
      }
    }

    try {
      // --- Style Start Frame ---
      const beautyPath = path.join(outDir, manifestShot.beauty_path);
      const beautyBuf = await fs.readFile(beautyPath);

      // Load Blender metadata (now includes characters_in_frame, id_pass_path)
      let blenderMeta: any;
      try {
        const metaPath = path.join(outDir, manifestShot.metadata_path);
        blenderMeta = JSON.parse(await fs.readFile(metaPath, "utf8"));
      } catch {
        console.warn(
          `  ⚠️ No metadata found for ${shot.shot_id}, running without character info.`,
        );
      }

      let blenderMetaMidPre: any;
      if (manifestShot.metadata_mid_path) {
        try {
          blenderMetaMidPre = JSON.parse(
            await fs.readFile(
              path.join(outDir, manifestShot.metadata_mid_path),
              "utf8",
            ),
          );
        } catch {
          // optional mid metadata
        }
      }
      let blenderMetaEndPre: any;
      if (manifestShot.metadata_end_path) {
        try {
          blenderMetaEndPre = JSON.parse(
            await fs.readFile(
              path.join(outDir, manifestShot.metadata_end_path),
              "utf8",
            ),
          );
        } catch {
          // optional end metadata
        }
      }

      const hasMultiFrameRenderPre = Boolean(
        manifestShot.end_frame != null ||
        manifestShot.beauty_end_path != null ||
        manifestShot.mid_frame != null ||
        manifestShot.beauty_mid_path != null,
      );
      if (
        (shot.camera_movement || "").trim().toLowerCase() !== "static" &&
        (!hasMultiFrameRenderPre ||
          !hasSignificantShotTransition(
            shot,
            scene,
            blenderMeta,
            blenderMetaMidPre,
            blenderMetaEndPre,
          ))
      ) {
        console.log(
          `  🔒 Normalizing stationary-actor shot ${shot.shot_id} (${shot.camera_movement} -> static) to single-frame styling to prevent cross-frame edge-prop drift.`,
        );
        shot.camera_movement = "static";
        if (
          (shot as any).camera &&
          typeof (shot as any).camera === "object"
        ) {
          (shot as any).camera.camera_movement = "static";
        }
        manifestShot.mid_frame = null;
        manifestShot.end_frame = null;
        manifestShot.beauty_mid_path = null;
        manifestShot.beauty_end_path = null;
        manifestShot.styled_mid_path = undefined;
        manifestShot.styled_end_path = undefined;
        for (const staleName of ["styled_mid.png", "styled_end.png"]) {
          try {
            await fs.unlink(path.join(shotDir, staleName));
          } catch {
            // ignore if not present
          }
        }
      }

      const isStatic =
        (shot.camera_movement || "").trim().toLowerCase() === "static";
      const isMultiKeyframeShot =
        !isStatic &&
        Boolean(
          manifestShot.beauty_end_path || manifestShot.end_frame != null,
        );

      const isMontageShot = Boolean((shot as any).is_montage || blenderMeta?.is_montage);
      const idPassBuf = await loadOptionalIdPass(
        blenderMeta,
        manifestShot.id_pass_path,
        shotDir,
      );
      const setScopeKey =
        scene.standing_set_id || scene.scene_id || "default";
      const primaryCharInfo = !isMontageShot
        ? resolvePrimaryCharInfo(shot, blenderMeta)
        : undefined;
      const primaryCharId = primaryCharInfo?.charId;
      const primaryCharAnchor = primaryCharId
        ? charLightingAnchorBySet.get(`${setScopeKey}:${primaryCharId}`)
        : undefined;
      const harmonizeAnchor =
        primaryCharAnchor ?? setLightingAnchorBySet.get(setScopeKey);

      const shotLocationRefBuf =
        (scene.standing_set_id
          ? locationRefRealisticBySet.get(scene.standing_set_id)
          : undefined) ?? locationRefRealisticBuf;
      const { exactPoseKey, cameraKey, cameraZoneKey } = isMontageShot
        ? { exactPoseKey: null, cameraKey: null, cameraZoneKey: null }
        : computePoseCacheKeys(shot, scene, manifestShot, blenderMeta);
      const cachedExact =
        !isMontageShot && exactPoseKey
          ? exactStyleCache.get(exactPoseKey)
          : undefined;
      let startFrameQaReport: any;
      let styledBuf: Buffer;

      if (isMontageShot) {
        console.log(
          `  🎞 Styling set-free montage shot ${shot.shot_id} directly via ${stageCtx.options.imageModel || ImageModel.NANO_BANANA_3} (skipping standing-set 3D composition)...`,
        );
        const { montagePrompt, labeledImages } = buildMontageFrameSpec(stageCtx, 
          shot,
          sequence,
          blenderMeta,
        );
        const optMontagePrompt = await stageCtx.promptOptimizer.optimizeImagePrompt(
          montagePrompt,
          stageCtx.options.imageModel || ImageModel.NANO_BANANA_3,
          {
            aspectRatio: "16:9",
            resolution: defaultStyleRes,
            ...(cinematographyLock ? { cinematographyLock } : {}),
          },
        );
        styledBuf = await imageProvider.generateImage(optMontagePrompt, {
          aspectRatio: "16:9",
          imageSize: defaultStyleRes,
          ...(Object.keys(labeledImages).length > 0 ? { labeledImages } : {}),
          outputDir: turnsDir,
        });
        if (upscaler && upscaleFactor && upscaleFactor > 1) {
          console.log(
            `  🔍 Upscaling styled montage frame for ${shot.shot_id} (${upscaleFactor}x)...`,
          );
          styledBuf = await upscaler.upscaleImage(styledBuf, upscaleFactor);
        }
      } else if (cachedExact) {
        console.log(
          `  ♻️ Reusing cached styled_base.png from ${cachedExact.shotId} for identical camera+pose shot ${shot.shot_id} (${cameraKey})`,
        );
        styledBuf = cachedExact.buffer;
      } else {
        const reuseSourceId =
          (shot as any).reuse_source_shot_id ||
          (shot as any).monologue_source_shot_id;
        const sameCameraPlate =
          (cameraZoneKey
            ? cameraPlateCache.get(cameraZoneKey)?.buffer
            : undefined) ??
          (cameraKey && cameraZoneKey === cameraKey
            ? cameraPlateCache.get(cameraKey)?.buffer
            : undefined) ??
          (reuseSourceId
            ? shotStyledCache.get(String(reuseSourceId))
            : undefined);
        const setCharShotCount = charShotCountBySet.get(setScopeKey) || 0;
        const setStyleMaster = styleMasterBySet.get(setScopeKey);
        const setLastCharStyled = lastCharStyledBySet.get(setScopeKey);
        const priorSequentialCharRef =
          setCharShotCount > 0 && setCharShotCount % 8 === 0
            ? setStyleMaster?.buffer
            : (setLastCharStyled?.buffer ?? setStyleMaster?.buffer);
        const characterLightingAnchorsByChar: Record<string, LightingAnchor> = {};
        if (Array.isArray(blenderMeta?.characters_in_frame)) {
          for (const cEntry of blenderMeta.characters_in_frame) {
            const cid = String(cEntry?.character_id || "").trim().toUpperCase();
            if (!cid) continue;
            const charAnchor = charLightingAnchorBySet.get(`${setScopeKey}:${cid}`);
            if (charAnchor) {
              characterLightingAnchorsByChar[cid] = charAnchor;
            }
          }
        }
        console.log(
          `  🎬 Styling shot ${shot.shot_id} (start frame) via MannequinEditor...`,
        );
        styledBuf = await mannequinEditor.editShot(
          beautyBuf,
          blenderMeta,
          scene,
          sequence,
          shot,
          stageCtx.characterBuffers,
          {
            aspectRatio: "16:9",
            imageSize: defaultStyleRes,
            outputDir: turnsDir,
            continuityReference: isMultiKeyframeShot
              ? undefined
              : shotLocationRefBuf,
            propReferences: stageCtx.propBuffers,
            characterProfileReferences: stageCtx.characterProfileBuffers,
            ...(stylePack.buffers.length > 0
              ? { stylePackReferences: stylePack.buffers }
              : {}),
            ...(cinematographyLock ? { cinematographyLock } : {}),
            propWorldLocations,
            interactive: isInteractive,
            qaGate,
            qaEnabled: stageCtx.options.qaEnabled !== false,
            onQaReport: (report: any) => {
              startFrameQaReport = report;
            },
            intraShotStyleReference: sameCameraPlate,
            priorStyledShotReference: priorSequentialCharRef,
            characterLightingReference: primaryCharAnchor?.styledBuffer,
            characterLightingAnchor: primaryCharAnchor,
            characterLightingAnchorsByChar,
            ...(stageCtx.options.stylePasses !== undefined
              ? { stylePasses: stageCtx.options.stylePasses }
              : {}),
          } as any,
        );

        if (
          Array.isArray(blenderMeta?.characters_in_frame) &&
          blenderMeta.characters_in_frame.length > 0 &&
          styledBuf.equals(beautyBuf)
        ) {
          throw new Error(
            `Mannequin replacement returned unstyled beauty render for ${shot.shot_id}; refusing to overwrite styled_base.png with raw 3D mannequin.`,
          );
        }

        if (upscaler && upscaleFactor && upscaleFactor > 1) {
          console.log(
            `  🔍 Upscaling styled start frame for ${shot.shot_id} (${upscaleFactor}x)...`,
          );
          styledBuf = await upscaler.upscaleImage(styledBuf, upscaleFactor);
        }

        if (harmonizeAnchor) {
          styledBuf = await harmonizeShotLighting(styledBuf, harmonizeAnchor, {
            targetBeauty: beautyBuf,
            targetIdPass: idPassBuf,
            targetMannequinColor: primaryCharInfo?.mannequinColor,
          });
        }

        const hasInteractingLimbs =
          Array.isArray((shot as any).interacting_characters) &&
          (shot as any).interacting_characters.length > 0;
        const isStartCacheEligible =
          isQaReportCacheEligible(startFrameQaReport);
        if (!isStartCacheEligible) {
          console.warn(
            `  ⚠️ Skipping style cache & lighting anchor writes for ${shot.shot_id} (QA hard invariants failed).`,
          );
        } else if (!hasInteractingLimbs) {
          if (exactPoseKey && !exactStyleCache.has(exactPoseKey)) {
            exactStyleCache.set(exactPoseKey, {
              shotId: shot.shot_id,
              buffer: styledBuf,
            });
          }
          if (cameraZoneKey && !cameraPlateCache.has(cameraZoneKey)) {
            cameraPlateCache.set(cameraZoneKey, {
              shotId: shot.shot_id,
              buffer: styledBuf,
            });
          }
          if (
            cameraKey &&
            cameraZoneKey === cameraKey &&
            !cameraPlateCache.has(cameraKey)
          ) {
            cameraPlateCache.set(cameraKey, {
              shotId: shot.shot_id,
              buffer: styledBuf,
            });
          }
        }
      }
      const isStartCacheEligibleFinal =
        cachedExact !== undefined ||
        isQaReportCacheEligible(startFrameQaReport);
      if (isStartCacheEligibleFinal) {
        shotStyledCache.set(shot.shot_id, styledBuf);
      }
      hasStyledShotInBatch = true;
      if (!isMontageShot && isStartCacheEligibleFinal) {
        const anchorCandidate: LightingAnchor = {
          shotId: shot.shot_id,
          characterId: primaryCharId,
          yawDeg: primaryCharInfo?.yawDeg,
          styledBuffer: styledBuf,
          beautyBuffer: beautyBuf,
          idPassBuffer: idPassBuf,
          mannequinColor: primaryCharInfo?.mannequinColor,
        };
        if (!setLightingAnchorBySet.has(setScopeKey)) {
          setLightingAnchorBySet.set(setScopeKey, anchorCandidate);
        }
        if (primaryCharId && primaryCharInfo?.isPortraitAnchorEligible) {
          const charAnchorKey = `${setScopeKey}:${primaryCharId}`;
          if (!charLightingAnchorBySet.has(charAnchorKey)) {
            charLightingAnchorBySet.set(charAnchorKey, anchorCandidate);
          }
        }
      }

      const styledPath = path.join(shotDir, "styled_base.png");
      await fs.writeFile(styledPath, styledBuf);
      manifestShot.styled_path = path.relative(outDir, styledPath);
      console.log(`  ✅ Styled start frame saved: ${styledPath}`);

      // --- Style Midpoint & End Frames ---
      let styledMidBuf: Buffer | undefined;
      let styledEndBuf: Buffer | undefined;
      if (
        !isStatic &&
        !manifestShot.beauty_mid_path &&
        manifestShot.mid_frame != null
      ) {
        const defaultBeautyMid = path.join(
          "shots",
          shot.shot_id,
          "beauty_mid.png",
        );
        if (fsSync.existsSync(path.join(outDir, defaultBeautyMid))) {
          manifestShot.beauty_mid_path = defaultBeautyMid;
        }
        const defaultMetaMid = path.join(
          "shots",
          shot.shot_id,
          "metadata_mid.json",
        );
        if (
          !manifestShot.metadata_mid_path &&
          fsSync.existsSync(path.join(outDir, defaultMetaMid))
        ) {
          manifestShot.metadata_mid_path = defaultMetaMid;
        }
      }
      if (!manifestShot.beauty_mid_path) {
        manifestShot.styled_mid_path = undefined;
      }
      if (!manifestShot.beauty_end_path) {
        manifestShot.styled_end_path = undefined;
      }
      let midFrameQaReport: any;
      let endFrameQaReport: any;
      if (!isStatic && manifestShot.beauty_mid_path) {
        try {
          const beautyMidBuf = await fs.readFile(
            path.join(outDir, manifestShot.beauty_mid_path),
          );
          let blenderMetaMid: any;
          try {
            const metaMidPath = path.join(
              outDir,
              manifestShot.metadata_mid_path!,
            );
            blenderMetaMid = JSON.parse(
              await fs.readFile(metaMidPath, "utf8"),
            );
          } catch {
            console.warn(`  ⚠️ No mid metadata found for ${shot.shot_id}.`);
          }

          console.log(
            `  🎬 Styling shot ${shot.shot_id} (midpoint frame) via MannequinEditor...`,
          );
          const midWalkingCharacterIds = detectMidWalkingCharacterIds(
            shot,
            scene,
            sequence,
            blenderMeta,
            blenderMetaMid,
          );
          styledMidBuf = await mannequinEditor.editShot(
            beautyMidBuf,
            blenderMetaMid,
            scene,
            sequence,
            shot,
            stageCtx.characterBuffers,
            {
              aspectRatio: "16:9",
              imageSize: defaultStyleRes,
              outputDir: path.join(turnsDir, "mid"),
              continuityReference: undefined,
              fallbackContinuityReference: shotLocationRefBuf || styledBuf,
              ...(shotLocationRefBuf
                ? { locationStyleReference: shotLocationRefBuf }
                : {}),
              propReferences: stageCtx.propBuffers,
              characterProfileReferences: stageCtx.characterProfileBuffers,
              ...(cinematographyLock ? { cinematographyLock } : {}),
              propWorldLocations,
              interactive: isInteractive,
              qaGate,
              qaEnabled: stageCtx.options.qaEnabled !== false,
              onQaReport: (report: any) => {
                midFrameQaReport = report;
              },
              frameRole: "mid",
              walkingCharacterIds: midWalkingCharacterIds,
              intraShotStyleReference: styledBuf,
            } as any,
          );

          if (upscaler && upscaleFactor && upscaleFactor > 1) {
            console.log(
              `  🔍 Upscaling styled midpoint frame for ${shot.shot_id} (${upscaleFactor}x)...`,
            );
            styledMidBuf = await upscaler.upscaleImage(
              styledMidBuf,
              upscaleFactor,
            );
          }

          if (!isMontageShot) {
            const idPassMidBuf = await loadOptionalIdPass(
              blenderMetaMid,
              (manifestShot as any).id_pass_mid_path,
              shotDir,
            );
            styledMidBuf = await harmonizeShotLighting(
              styledMidBuf,
              {
                shotId: shot.shot_id,
                styledBuffer: styledBuf,
                beautyBuffer: beautyBuf,
                idPassBuffer: idPassBuf,
                mannequinColor: primaryCharInfo?.mannequinColor,
              },
              {
                targetBeauty: beautyMidBuf,
                targetIdPass: idPassMidBuf,
                targetMannequinColor: primaryCharInfo?.mannequinColor,
              },
            );
          }

          const styledMidPath = path.join(shotDir, "styled_mid.png");
          await fs.writeFile(styledMidPath, styledMidBuf);
          manifestShot.styled_mid_path = path.relative(outDir, styledMidPath);
          console.log(`  ✅ Styled midpoint frame saved: ${styledMidPath}`);
        } catch (eMid) {
          console.warn(
            `  ⚠️ Failed to style midpoint frame for shot ${shot.shot_id}:`,
            eMid,
          );
        }
      }

      if (!isStatic && manifestShot.beauty_end_path) {
        try {
          const beautyEndBuf = await fs.readFile(
            path.join(outDir, manifestShot.beauty_end_path),
          );
          let blenderMetaEnd: any;
          try {
            const metaEndPath = path.join(
              outDir,
              manifestShot.metadata_end_path!,
            );
            blenderMetaEnd = JSON.parse(
              await fs.readFile(metaEndPath, "utf8"),
            );
          } catch {
            console.warn(`  ⚠️ No end metadata found for ${shot.shot_id}.`);
          }

          console.log(
            `  🎬 Styling shot ${shot.shot_id} (end frame) via MannequinEditor...`,
          );
          styledEndBuf = await mannequinEditor.editShot(
            beautyEndBuf,
            blenderMetaEnd,
            scene,
            sequence,
            shot,
            stageCtx.characterBuffers,
            {
              aspectRatio: "16:9",
              imageSize: defaultStyleRes,
              outputDir: path.join(turnsDir, "end"),
              continuityReference: undefined,
              fallbackContinuityReference:
                shotLocationRefBuf || styledMidBuf || styledBuf,
              ...(shotLocationRefBuf
                ? { locationStyleReference: shotLocationRefBuf }
                : {}),
              propReferences: stageCtx.propBuffers,
              characterProfileReferences: stageCtx.characterProfileBuffers,
              ...(cinematographyLock ? { cinematographyLock } : {}),
              propWorldLocations,
              interactive: isInteractive,
              qaGate,
              qaEnabled: stageCtx.options.qaEnabled !== false,
              onQaReport: (report: any) => {
                endFrameQaReport = report;
              },
              frameRole: "end",
              intraShotStyleReference: styledMidBuf || styledBuf,
            } as any,
          );

          if (upscaler && upscaleFactor && upscaleFactor > 1) {
            console.log(
              `  🔍 Upscaling styled end frame for ${shot.shot_id} (${upscaleFactor}x)...`,
            );
            styledEndBuf = await upscaler.upscaleImage(
              styledEndBuf,
              upscaleFactor,
            );
          }

          if (!isMontageShot) {
            const idPassEndBuf = await loadOptionalIdPass(
              blenderMetaEnd,
              (manifestShot as any).id_pass_end_path,
              shotDir,
            );
            styledEndBuf = await harmonizeShotLighting(
              styledEndBuf,
              {
                shotId: shot.shot_id,
                styledBuffer: styledBuf,
                beautyBuffer: beautyBuf,
                idPassBuffer: idPassBuf,
                mannequinColor: primaryCharInfo?.mannequinColor,
              },
              {
                targetBeauty: beautyEndBuf,
                targetIdPass: idPassEndBuf,
                targetMannequinColor: primaryCharInfo?.mannequinColor,
              },
            );
          }

          const styledEndPath = path.join(shotDir, "styled_end.png");
          await fs.writeFile(styledEndPath, styledEndBuf);
          manifestShot.styled_end_path = path.relative(outDir, styledEndPath);
          console.log(`  ✅ Styled end frame saved: ${styledEndPath}`);
        } catch (eEnd) {
          console.warn(
            `  ⚠️ Failed to style end frame for shot ${shot.shot_id}:`,
            eEnd,
          );
        }
      } else if (isStatic) {
        console.log(
          `  ⏩ Skipping mid and end frame styling for static shot ${shot.shot_id}`,
        );
      }

      if (
        !isMontageShot &&
        isStartCacheEligibleFinal &&
        Array.isArray(blenderMeta?.characters_in_frame) &&
        blenderMeta.characters_in_frame.length > 0
      ) {
        const setScopeKey =
          scene.standing_set_id || scene.scene_id || "default";
        charShotCountBySet.set(
          setScopeKey,
          (charShotCountBySet.get(setScopeKey) || 0) + 1,
        );
        if (!styleMasterBySet.has(setScopeKey)) {
          styleMasterBySet.set(setScopeKey, {
            shotId: shot.shot_id,
            buffer: styledBuf,
          });
        }
        const latestSeqBuffer =
          styledEndBuf && isQaReportCacheEligible(endFrameQaReport)
            ? styledEndBuf
            : styledMidBuf && isQaReportCacheEligible(midFrameQaReport)
              ? styledMidBuf
              : styledBuf;
        lastCharStyledBySet.set(setScopeKey, {
          shotId: shot.shot_id,
          buffer: latestSeqBuffer,
        });
      }
    } catch (e) {
      console.error(`❌ Failed to style shot ${shot.shot_id}:`, e);
    }
    // Save manifest and refresh preview HTML after each shot so progress is visible live
    await fs.writeFile(
      path.join(outDir, "render_manifest.json"),
      JSON.stringify(manifest, null, 2),
    );
    try {
      await generateRenderPreviewHtml(stageCtx, sequence, manifest, outDir);
    } catch {
      // non-fatal preview refresh
    }
  }
  }

  // Save updated manifest & sequence (with expanded TTS durations)
  const manifestOutPath = path.join(outDir, "render_manifest.json");
  const sequenceOutPath = path.join(outDir, "director_sequence.json");
  await withFileLock(manifestOutPath, async () => {
    await writeJsonAtomic(manifestOutPath, manifest);
  });
  await withFileLock(sequenceOutPath, async () => {
    await writeJsonAtomic(sequenceOutPath, sequence);
  });
  let previewHtmlPath: string | undefined;
  try {
    previewHtmlPath = await generateRenderPreviewHtml(stageCtx, 
      sequence,
      manifest,
      outDir,
    );
    console.log(`🖼  Render preview HTML updated: ${previewHtmlPath}`);
  } catch (eHtml) {
    console.warn(`⚠️ Failed to update render_preview.html:`, eHtml);
  }
  try {
    const qaSummary = collectStyleQaSummary(outDir, sequence, manifest, {
      shotId: options?.shotId,
      outputDir: stageCtx.options.outputDir,
      imageModel: stageCtx.options.imageModel,
      resolution: stageCtx.options.resolution,
      stylePasses: options?.stylePasses ?? stageCtx.options.stylePasses,
    });
    for (const line of formatStyleQaSummaryLines(
      qaSummary,
      sequence.movie_id,
      previewHtmlPath,
    )) {
      console.log(line);
    }
  } catch {
    // Non-fatal summary logging
  }
  console.log(`✅ Styling phase complete.`);
}

export function buildMontageFrameSpec(
stageCtx: DirectorStageContext,
  shot: DirectorShot,
  sequence: DirectorSequence,
  blenderMeta: any,
): { montagePrompt: string; labeledImages: Record<string, Buffer> } {
  const labeledImages: Record<string, Buffer> = {};
  const rawMontageCharIds: string[] = Array.isArray((shot as any).montage_characters)
    ? (shot as any).montage_characters
    : Array.isArray(blenderMeta?.characters_in_frame)
      ? blenderMeta.characters_in_frame
          .map((c: any) => String(c?.character_id || "").trim())
          .filter(Boolean)
      : [];
  const montageCharIds = [
    ...new Set(rawMontageCharIds.map((c) => String(c).trim()).filter(Boolean)),
  ];

  const charDnaLines: string[] = [];
  for (const rawCid of montageCharIds) {
    const matchedChar = sequence.characters.find(
      (c) => c.id.toUpperCase() === rawCid.toUpperCase(),
    );
    const canonicalCid = matchedChar?.id || rawCid;
    const charBuf =
      stageCtx.characterBuffers.get(canonicalCid) ||
      stageCtx.characterBuffers.get(rawCid) ||
      stageCtx.characterBuffers.get(rawCid.toUpperCase());
    if (charBuf && charBuf.length > 0) {
      labeledImages[`CHARACTER_${canonicalCid.toUpperCase()}`] = charBuf;
    }
    if (matchedChar?.dna_prompt) {
      charDnaLines.push(
        `${canonicalCid}: ${PromptSanitizer.sanitizeCharacterDna(matchedChar.dna_prompt)}`,
      );
    } else {
      charDnaLines.push(canonicalCid);
    }
  }

  const rawMotifIds: string[] =
    Array.isArray((shot as any).motifs) && (shot as any).motifs.length > 0
      ? (shot as any).motifs
      : Array.isArray(blenderMeta?.props_in_frame)
        ? blenderMeta.props_in_frame
            .map((p: any) => String(p?.prop_id || "").trim())
            .filter(Boolean)
        : [];
  const montageMotifIds = [
    ...new Set(rawMotifIds.map((m) => String(m).trim()).filter(Boolean)),
  ];

  const motifLines: string[] = [];
  for (const rawMid of montageMotifIds) {
    const matchedProp = (sequence.props || []).find(
      (p) => p.id.toUpperCase() === rawMid.toUpperCase(),
    );
    const canonicalMid = matchedProp?.id || rawMid;
    const propBuf =
      stageCtx.propBuffers.get(canonicalMid) ||
      stageCtx.propBuffers.get(rawMid) ||
      stageCtx.propBuffers.get(rawMid.toUpperCase());
    if (propBuf && propBuf.length > 0) {
      labeledImages[`PROP_${canonicalMid.toUpperCase()}`] = propBuf;
    }
    if (matchedProp?.prompt) {
      motifLines.push(`${canonicalMid}: ${matchedProp.prompt}`);
    } else {
      motifLines.push(canonicalMid);
    }
  }

  const framingParts = [
    shot.shot_type || shot.camera?.shot_type || "MS",
    shot.angle ? `${shot.angle} angle` : undefined,
    shot.lens_mm ? `${shot.lens_mm}mm lens` : undefined,
    shot.aperture || undefined,
  ].filter(Boolean);
  const veracityHint =
    (shot as any).montage_veracity === "embellished"
      ? "Memory Tone: Embellished unreliable noir recollection — heightened chiaroscuro and Storybook contrast."
      : (shot as any).montage_veracity === "false"
        ? "Memory Tone: Fabricated noir fantasy — moody dramatic stylization."
        : (shot as any).montage_veracity === "true"
          ? "Memory Tone: Unfiltered stark reality — raw observational truthfulness."
          : "";

  const montagePrompt = [
    `Create a single photorealistic 16:9 widescreen film frame (${sequence.metadata?.global_style || "Cinematic"}). Set-free flashback/montage sequence — DO NOT depict any police interrogation room or slate.`,
    framingParts.length > 0 ? `Camera Framing: ${framingParts.join(", ")}.` : "",
    `Scene Description: ${shot.visual_details || ""}`,
    charDnaLines.length > 0
      ? `Visible Characters (match attached CHARACTER_* references strictly):\n- ${charDnaLines.join("\n- ")}`
      : `[CHARACTER INVENTORY: 0 HUMANS IN FRAME] Do NOT depict any humans or body parts unless a specific limb is explicitly described in the shot.`,
    motifLines.length > 0
      ? `Key Objects / Motifs (match attached PROP_* references strictly):\n- ${motifLines.join("\n- ")}`
      : "",
    veracityHint,
    `Photography Constraints: Single unified cinematic photograph filling the full 16:9 frame. NO split panels, NO text, NO typography, NO borders.`,
  ]
    .filter(Boolean)
    .join("\n\n");

  return { montagePrompt, labeledImages };
}

export function detectMidWalkingCharacterIds(
  shot: DirectorShot,
  scene: DirectorScene,
  sequence: DirectorSequence,
  blenderMeta: any,
  blenderMetaMid: any,
): string[] {
  const midWalkingCharacterIds: string[] = [];
  const beatWsMid = scene.world_states?.find(
    (ws) => ws.beat_id === shot.beat,
  );
  const endBeatWsMid =
    shot.end_beat && shot.end_beat !== shot.beat
      ? scene.world_states?.find((ws) => ws.beat_id === shot.end_beat)
      : undefined;
  for (const c of sequence.characters || []) {
    const startA = findWorldStateActor(beatWsMid, c.id);
    const endA = findWorldStateActor(endBeatWsMid, c.id);
    const sZone = endA
      ? startA?.zone || endA?.start_zone
      : startA?.start_zone;
    const eZone = endA ? endA.zone : startA?.zone;
    if (sZone && eZone) {
      if (sZone.toLowerCase() !== eZone.toLowerCase()) {
        midWalkingCharacterIds.push(c.id);
      }
      continue;
    }
    if (startA?.zone && !endA && !startA?.start_zone) {
      continue;
    }
    const sMeta = Array.isArray(blenderMeta?.characters_in_frame)
      ? blenderMeta.characters_in_frame.find(
          (m: any) => m.character_id === c.id,
        )
      : undefined;
    const mMeta = Array.isArray(blenderMetaMid?.characters_in_frame)
      ? blenderMetaMid.characters_in_frame.find(
          (m: any) => m.character_id === c.id,
        )
      : undefined;
    if (
      Array.isArray(sMeta?.box_2d) &&
      Array.isArray(mMeta?.box_2d) &&
      Math.abs(
        (sMeta.box_2d[0] + sMeta.box_2d[2]) * 0.5 -
          (mMeta.box_2d[0] + mMeta.box_2d[2]) * 0.5,
      ) >= 0.12 &&
      String(mMeta?.posture || "")
        .toLowerCase()
        .includes("stand")
    ) {
      midWalkingCharacterIds.push(c.id);
    }
  }
  return midWalkingCharacterIds;
}

async function runBatchStyleWaves(stageCtx: DirectorStageContext, params: {
  batchSetup: {
    batchProvider: GeminiBatchImageProvider;
    trackedBatchProvider: ImageProvider;
    trackedRealTimeProvider: ImageProvider;
    realTimeProvider: ImageProvider;
  };
  sequence: DirectorSequence;
  manifest: RenderManifest;
  allSceneShots: Array<{ scene: DirectorScene; shot: DirectorShot }>;
  outDir: string;
  forceRender: boolean;
  isInteractive: boolean;
  upscaleFactor?: number;
  upscaler?: ComfyImageProvider;
  gpuSemaphore: AsyncSemaphore;
  batchPromptOptimizer: PromptOptimizer;
  mannequinEditor: MannequinEditor;
  batchMannequinEditor: MannequinEditor;
  qaGate?: VisualQAGate;
  batchQaGate?: VisualQAGate;
  options?: {
    shotId?: string;
    forceRender?: boolean;
    interactive?: boolean;
    upscale?: number;
    stylePasses?: "auto" | 1 | 2 | 3;
    batch?: boolean;
    batchMinSize?: number;
    batchPollIntervalMs?: number;
  };
  propWorldLocations: Record<string, [number, number, number]>;
  stylePack: { buffers: Buffer[]; paths: string[] };
  cinematographyLock?: string;
  defaultStyleRes: string;
  locationRefRealisticBuf?: Buffer;
  locationRefRealisticBySet: Map<string, Buffer>;
  exactStyleCache: Map<string, { shotId: string; buffer: Buffer }>;
  cameraPlateCache: Map<string, { shotId: string; buffer: Buffer }>;
  shotStyledCache: Map<string, Buffer>;
  styleMasterBySet: Map<string, { shotId: string; buffer: Buffer }>;
  lastCharStyledBySet: Map<string, { shotId: string; buffer: Buffer }>;
  charShotCountBySet: Map<string, number>;
  charLightingAnchorBySet: Map<string, LightingAnchor>;
  setLightingAnchorBySet: Map<string, LightingAnchor>;
  seedSkippedShotFromDisk: (
    scene: DirectorScene,
    shot: DirectorShot,
  ) => Promise<void>;
  resolvePrimaryCharInfo: (
    s: DirectorShot,
    bMeta: any,
  ) =>
    | {
        charId: string;
        mannequinColor?: string;
        yawDeg?: number;
        isPortraitAnchorEligible: boolean;
      }
    | undefined;
  loadOptionalIdPass: (
    metaObj: any,
    manifestRelIdPath?: string | null,
    fallbackShotDir?: string,
  ) => Promise<Buffer | undefined>;
  computePoseCacheKeys: (
    s: DirectorShot,
    shotScene: DirectorScene,
    mShot: RenderManifest["shots"][number],
    bMeta: any,
  ) => {
    exactPoseKey: string | null;
    cameraKey: string | null;
    cameraZoneKey: string | null;
  };
  isQaReportCacheEligible: (report: any) => boolean;
}): Promise<void> {
  const {
    batchSetup,
    sequence,
    manifest,
    allSceneShots,
    outDir,
    forceRender,
    isInteractive,
    upscaleFactor,
    upscaler,
    gpuSemaphore,
    batchPromptOptimizer,
    mannequinEditor,
    batchMannequinEditor,
    qaGate,
    batchQaGate,
    options,
    propWorldLocations,
    stylePack,
    cinematographyLock,
    defaultStyleRes,
    locationRefRealisticBuf,
    locationRefRealisticBySet,
    exactStyleCache,
    cameraPlateCache,
    shotStyledCache,
    styleMasterBySet,
    lastCharStyledBySet,
    charShotCountBySet,
    charLightingAnchorBySet,
    setLightingAnchorBySet,
    seedSkippedShotFromDisk,
    resolvePrimaryCharInfo,
    loadOptionalIdPass,
    computePoseCacheKeys,
    isQaReportCacheEligible,
  } = params;

  interface ShotBatchContext {
    scene: DirectorScene;
    shot: DirectorShot;
    manifestShot: RenderManifest["shots"][number];
    shotDir: string;
    turnsDir: string;
    beautyBuf: Buffer;
    blenderMeta: any;
    blenderMetaMidPre: any;
    blenderMetaEndPre: any;
    idPassBuf?: Buffer;
    isStatic: boolean;
    isMultiKeyframeShot: boolean;
    isMontageShot: boolean;
    setScopeKey: string;
    primaryCharInfo?: {
      charId: string;
      mannequinColor?: string;
      yawDeg?: number;
      isPortraitAnchorEligible: boolean;
    };
    shotLocationRefBuf?: Buffer;
    exactPoseKey: string | null;
    cameraKey: string | null;
    cameraZoneKey: string | null;
    hasCharsInFrame: boolean;
    hasInteractingLimbs: boolean;
    styledBuf?: Buffer;
    styledMidBuf?: Buffer;
    styledEndBuf?: Buffer;
    startFrameQaReport?: any;
    usedExactCache?: boolean;
  }

  const includedContexts: ShotBatchContext[] = [];

  // 1. Seed skipped shots from disk and prepare included shot contexts
  for (const { scene, shot } of allSceneShots) {
    if (options?.shotId && !matchShotId(options.shotId, shot.shot_id)) {
      await seedSkippedShotFromDisk(scene, shot);
      continue;
    }

    const manifestShot = manifest.shots.find(
      (s) => s.shot_id === shot.shot_id,
    );
    if (!manifestShot) {
      console.warn(
        `  ⚠️ Shot ${shot.shot_id} not found in render manifest, skipping. Please run "director render" first.`,
      );
      continue;
    }

    const shotDir = path.join(outDir, "shots", shot.shot_id);
    const turnsDir = path.join(shotDir, "turns");
    await fs.mkdir(turnsDir, { recursive: true });
    if (forceRender) {
      try {
        const existingTurnFiles = await fs.readdir(turnsDir);
        for (const file of existingTurnFiles) {
          await fs.unlink(path.join(turnsDir, file));
        }
      } catch {
        // ignore cleanup errors
      }
    }

    try {
      const beautyPath = path.join(outDir, manifestShot.beauty_path);
      const beautyBuf = await fs.readFile(beautyPath);

      let blenderMeta: any;
      try {
        const metaPath = path.join(outDir, manifestShot.metadata_path);
        blenderMeta = JSON.parse(await fs.readFile(metaPath, "utf8"));
      } catch {
        console.warn(
          `  ⚠️ No metadata found for ${shot.shot_id}, running without character info.`,
        );
      }

      let blenderMetaMidPre: any;
      if (manifestShot.metadata_mid_path) {
        try {
          blenderMetaMidPre = JSON.parse(
            await fs.readFile(
              path.join(outDir, manifestShot.metadata_mid_path),
              "utf8",
            ),
          );
        } catch {
          // optional mid metadata
        }
      }
      let blenderMetaEndPre: any;
      if (manifestShot.metadata_end_path) {
        try {
          blenderMetaEndPre = JSON.parse(
            await fs.readFile(
              path.join(outDir, manifestShot.metadata_end_path),
              "utf8",
            ),
          );
        } catch {
          // optional end metadata
        }
      }

      const hasMultiFrameRenderPre = Boolean(
        manifestShot.end_frame != null ||
        manifestShot.beauty_end_path != null ||
        manifestShot.mid_frame != null ||
        manifestShot.beauty_mid_path != null,
      );
      if (
        (shot.camera_movement || "").trim().toLowerCase() !== "static" &&
        (!hasMultiFrameRenderPre ||
          !hasSignificantShotTransition(
            shot,
            scene,
            blenderMeta,
            blenderMetaMidPre,
            blenderMetaEndPre,
          ))
      ) {
        console.log(
          `  🔒 Normalizing stationary-actor shot ${shot.shot_id} (${shot.camera_movement} -> static) to single-frame styling to prevent cross-frame edge-prop drift.`,
        );
        shot.camera_movement = "static";
        if (
          (shot as any).camera &&
          typeof (shot as any).camera === "object"
        ) {
          (shot as any).camera.camera_movement = "static";
        }
        manifestShot.mid_frame = null;
        manifestShot.end_frame = null;
        manifestShot.beauty_mid_path = null;
        manifestShot.beauty_end_path = null;
        manifestShot.styled_mid_path = undefined;
        manifestShot.styled_end_path = undefined;
        for (const staleName of ["styled_mid.png", "styled_end.png"]) {
          try {
            await fs.unlink(path.join(shotDir, staleName));
          } catch {
            // ignore if not present
          }
        }
      }

      const isStatic =
        (shot.camera_movement || "").trim().toLowerCase() === "static";
      if (
        !isStatic &&
        !manifestShot.beauty_mid_path &&
        manifestShot.mid_frame != null
      ) {
        const defaultBeautyMid = path.join(
          "shots",
          shot.shot_id,
          "beauty_mid.png",
        );
        if (fsSync.existsSync(path.join(outDir, defaultBeautyMid))) {
          manifestShot.beauty_mid_path = defaultBeautyMid;
        }
        const defaultMetaMid = path.join(
          "shots",
          shot.shot_id,
          "metadata_mid.json",
        );
        if (
          !manifestShot.metadata_mid_path &&
          fsSync.existsSync(path.join(outDir, defaultMetaMid))
        ) {
          manifestShot.metadata_mid_path = defaultMetaMid;
        }
      }
      if (!manifestShot.beauty_mid_path) {
        manifestShot.styled_mid_path = undefined;
      }
      if (!manifestShot.beauty_end_path) {
        manifestShot.styled_end_path = undefined;
      }

      const isMultiKeyframeShot =
        !isStatic &&
        Boolean(
          manifestShot.beauty_end_path || manifestShot.end_frame != null,
        );
      const isMontageShot = Boolean(
        (shot as any).is_montage || blenderMeta?.is_montage,
      );
      const idPassBuf = await loadOptionalIdPass(
        blenderMeta,
        manifestShot.id_pass_path,
        shotDir,
      );
      const setScopeKey =
        scene.standing_set_id || scene.scene_id || "default";
      const primaryCharInfo = !isMontageShot
        ? resolvePrimaryCharInfo(shot, blenderMeta)
        : undefined;
      const shotLocationRefBuf =
        (scene.standing_set_id
          ? locationRefRealisticBySet.get(scene.standing_set_id)
          : undefined) ?? locationRefRealisticBuf;
      const { exactPoseKey, cameraKey, cameraZoneKey } = isMontageShot
        ? { exactPoseKey: null, cameraKey: null, cameraZoneKey: null }
        : computePoseCacheKeys(shot, scene, manifestShot, blenderMeta);
      const hasCharsInFrame =
        Array.isArray(blenderMeta?.characters_in_frame) &&
        blenderMeta.characters_in_frame.length > 0;
      const hasInteractingLimbs =
        Array.isArray((shot as any).interacting_characters) &&
        (shot as any).interacting_characters.length > 0;

      includedContexts.push({
        scene,
        shot,
        manifestShot,
        shotDir,
        turnsDir,
        beautyBuf,
        blenderMeta,
        blenderMetaMidPre,
        blenderMetaEndPre,
        idPassBuf,
        isStatic,
        isMultiKeyframeShot,
        isMontageShot,
        setScopeKey,
        primaryCharInfo,
        shotLocationRefBuf,
        exactPoseKey,
        cameraKey,
        cameraZoneKey,
        hasCharsInFrame,
        hasInteractingLimbs,
      });
    } catch (e) {
      console.error(`❌ Failed to prepare shot ${shot.shot_id} for batch styling:`, e);
    }
  }

  // 2. Partition included shots into Wave 0 (Anchors) and Wave 1 (Parallel Start Frames)
  const cameraZoneCounts = new Map<string, number>();
  const exactPoseCounts = new Map<string, number>();
  const reuseTargets = new Set<string>();
  for (const ctx of includedContexts) {
    const reuseSrc =
      (ctx.shot as any).reuse_source_shot_id ||
      (ctx.shot as any).monologue_source_shot_id;
    if (reuseSrc) {
      reuseTargets.add(String(reuseSrc));
    }
    if (!ctx.isMontageShot) {
      if (ctx.cameraZoneKey) {
        cameraZoneCounts.set(
          ctx.cameraZoneKey,
          (cameraZoneCounts.get(ctx.cameraZoneKey) || 0) + 1,
        );
      }
      if (ctx.exactPoseKey) {
        exactPoseCounts.set(
          ctx.exactPoseKey,
          (exactPoseCounts.get(ctx.exactPoseKey) || 0) + 1,
        );
      }
    }
  }

  const plannedSetMaster = new Set<string>(styleMasterBySet.keys());
  const plannedCharAnchor = new Set<string>(charLightingAnchorBySet.keys());
  const plannedCameraPlate = new Set<string>(cameraPlateCache.keys());
  const plannedExactPose = new Set<string>(exactStyleCache.keys());
  const plannedShotIds = new Set<string>(shotStyledCache.keys());

  const wave0Shots: ShotBatchContext[] = [];
  const wave1Shots: ShotBatchContext[] = [];

  for (const ctx of includedContexts) {
    let isAnchor = false;
    if (reuseTargets.has(ctx.shot.shot_id) && !plannedShotIds.has(ctx.shot.shot_id)) {
      isAnchor = true;
    }
    if (!ctx.isMontageShot) {
      if (ctx.hasCharsInFrame && !plannedSetMaster.has(ctx.setScopeKey)) {
        isAnchor = true;
      }
      if (
        ctx.primaryCharInfo?.isPortraitAnchorEligible &&
        !plannedCharAnchor.has(
          `${ctx.setScopeKey}:${ctx.primaryCharInfo.charId}`,
        )
      ) {
        isAnchor = true;
      }
      if (
        ctx.cameraZoneKey &&
        (cameraZoneCounts.get(ctx.cameraZoneKey) || 0) >= 2 &&
        !plannedCameraPlate.has(ctx.cameraZoneKey)
      ) {
        isAnchor = true;
      }
      if (
        ctx.exactPoseKey &&
        (exactPoseCounts.get(ctx.exactPoseKey) || 0) >= 2 &&
        !plannedExactPose.has(ctx.exactPoseKey)
      ) {
        isAnchor = true;
      }
    }

    if (isAnchor) {
      wave0Shots.push(ctx);
      plannedShotIds.add(ctx.shot.shot_id);
      if (!ctx.isMontageShot) {
        if (ctx.hasCharsInFrame) {
          plannedSetMaster.add(ctx.setScopeKey);
        }
        if (ctx.primaryCharInfo?.isPortraitAnchorEligible) {
          plannedCharAnchor.add(
            `${ctx.setScopeKey}:${ctx.primaryCharInfo.charId}`,
          );
        }
        if (!ctx.hasInteractingLimbs) {
          if (ctx.cameraZoneKey) {
            plannedCameraPlate.add(ctx.cameraZoneKey);
          }
          if (ctx.cameraKey && ctx.cameraZoneKey === ctx.cameraKey) {
            plannedCameraPlate.add(ctx.cameraKey);
          }
          if (ctx.exactPoseKey) {
            plannedExactPose.add(ctx.exactPoseKey);
          }
        }
      }
    } else {
      wave1Shots.push(ctx);
    }
  }

  const persistManifestSnapshot = async (): Promise<void> => {
    await fs.writeFile(
      path.join(outDir, "render_manifest.json"),
      JSON.stringify(manifest, null, 2),
    );
    try {
      await generateRenderPreviewHtml(stageCtx, sequence, manifest, outDir);
    } catch {
      // non-fatal preview refresh
    }
  };

  const registerStartCaches = (
    ctx: ShotBatchContext,
    updateSequentialLastStyled: boolean,
  ): void => {
    const styledBuf = ctx.styledBuf;
    if (!styledBuf) return;

    const isStartCacheEligible =
      ctx.usedExactCache === true ||
      isQaReportCacheEligible(ctx.startFrameQaReport);

    if (!isStartCacheEligible) {
      console.warn(
        `  ⚠️ Skipping style cache & lighting anchor writes for ${ctx.shot.shot_id} (QA hard invariants failed).`,
      );
      return;
    }

    shotStyledCache.set(ctx.shot.shot_id, styledBuf);
    if (ctx.isMontageShot) return;

    if (!ctx.hasInteractingLimbs && !ctx.usedExactCache) {
      if (ctx.exactPoseKey && !exactStyleCache.has(ctx.exactPoseKey)) {
        exactStyleCache.set(ctx.exactPoseKey, {
          shotId: ctx.shot.shot_id,
          buffer: styledBuf,
        });
      }
      if (ctx.cameraZoneKey && !cameraPlateCache.has(ctx.cameraZoneKey)) {
        cameraPlateCache.set(ctx.cameraZoneKey, {
          shotId: ctx.shot.shot_id,
          buffer: styledBuf,
        });
      }
      if (
        ctx.cameraKey &&
        ctx.cameraZoneKey === ctx.cameraKey &&
        !cameraPlateCache.has(ctx.cameraKey)
      ) {
        cameraPlateCache.set(ctx.cameraKey, {
          shotId: ctx.shot.shot_id,
          buffer: styledBuf,
        });
      }
    }

    const anchorCandidate: LightingAnchor = {
      shotId: ctx.shot.shot_id,
      characterId: ctx.primaryCharInfo?.charId,
      yawDeg: ctx.primaryCharInfo?.yawDeg,
      styledBuffer: styledBuf,
      beautyBuffer: ctx.beautyBuf,
      idPassBuffer: ctx.idPassBuf,
      mannequinColor: ctx.primaryCharInfo?.mannequinColor,
    };
    if (!setLightingAnchorBySet.has(ctx.setScopeKey)) {
      setLightingAnchorBySet.set(ctx.setScopeKey, anchorCandidate);
    }
    if (
      ctx.primaryCharInfo?.charId &&
      ctx.primaryCharInfo.isPortraitAnchorEligible
    ) {
      const charAnchorKey = `${ctx.setScopeKey}:${ctx.primaryCharInfo.charId}`;
      if (!charLightingAnchorBySet.has(charAnchorKey)) {
        charLightingAnchorBySet.set(charAnchorKey, anchorCandidate);
      }
    }
    if (ctx.hasCharsInFrame) {
      charShotCountBySet.set(
        ctx.setScopeKey,
        (charShotCountBySet.get(ctx.setScopeKey) || 0) + 1,
      );
      if (!styleMasterBySet.has(ctx.setScopeKey)) {
        styleMasterBySet.set(ctx.setScopeKey, {
          shotId: ctx.shot.shot_id,
          buffer: styledBuf,
        });
      }
      if (updateSequentialLastStyled) {
        lastCharStyledBySet.set(ctx.setScopeKey, {
          shotId: ctx.shot.shot_id,
          buffer: styledBuf,
        });
      }
    }
  };

  const styleStartFrameForCtx = async (
    ctx: ShotBatchContext,
    useBatchProvider: boolean,
    allowSequentialPriorRef: boolean,
  ): Promise<void> => {
    try {
      const activeImageProvider = useBatchProvider
        ? batchSetup.trackedBatchProvider
        : batchSetup.trackedRealTimeProvider;
      const activeEditor = useBatchProvider
        ? batchMannequinEditor
        : mannequinEditor;
      const activeOptimizer = useBatchProvider
        ? batchPromptOptimizer
        : stageCtx.promptOptimizer;
      const activeQa = useBatchProvider ? batchQaGate : qaGate;

      const cachedExact =
        !ctx.isMontageShot && ctx.exactPoseKey
          ? exactStyleCache.get(ctx.exactPoseKey)
          : undefined;

      let styledBuf: Buffer;
      if (ctx.isMontageShot) {
        console.log(
          `  🎞 Styling set-free montage shot ${ctx.shot.shot_id} directly via ${stageCtx.options.imageModel || ImageModel.NANO_BANANA_3} (skipping standing-set 3D composition)...`,
        );
        const { montagePrompt, labeledImages } = buildMontageFrameSpec(stageCtx, 
          ctx.shot,
          sequence,
          ctx.blenderMeta,
        );
        const optMontagePrompt = await activeOptimizer.optimizeImagePrompt(
          montagePrompt,
          stageCtx.options.imageModel || ImageModel.NANO_BANANA_3,
          {
            aspectRatio: "16:9",
            resolution: defaultStyleRes,
            ...(cinematographyLock ? { cinematographyLock } : {}),
          },
        );
        styledBuf = await activeImageProvider.generateImage(optMontagePrompt, {
          aspectRatio: "16:9",
          imageSize: defaultStyleRes,
          ...(Object.keys(labeledImages).length > 0 ? { labeledImages } : {}),
          outputDir: ctx.turnsDir,
        });
        if (upscaler && upscaleFactor && upscaleFactor > 1) {
          console.log(
            `  🔍 Upscaling styled montage frame for ${ctx.shot.shot_id} (${upscaleFactor}x)...`,
          );
          styledBuf = useBatchProvider
            ? await gpuSemaphore.run(() =>
                upscaler.upscaleImage(styledBuf, upscaleFactor),
              )
            : await upscaler.upscaleImage(styledBuf, upscaleFactor);
        }
      } else if (cachedExact) {
        console.log(
          `  ♻️ Reusing cached styled_base.png from ${cachedExact.shotId} for identical camera+pose shot ${ctx.shot.shot_id} (${ctx.cameraKey})`,
        );
        ctx.usedExactCache = true;
        styledBuf = cachedExact.buffer;
      } else {
        const reuseSourceId =
          (ctx.shot as any).reuse_source_shot_id ||
          (ctx.shot as any).monologue_source_shot_id;
        const sameCameraPlate =
          (ctx.cameraZoneKey
            ? cameraPlateCache.get(ctx.cameraZoneKey)?.buffer
            : undefined) ??
          (ctx.cameraKey && ctx.cameraZoneKey === ctx.cameraKey
            ? cameraPlateCache.get(ctx.cameraKey)?.buffer
            : undefined) ??
          (reuseSourceId
            ? shotStyledCache.get(String(reuseSourceId))
            : undefined);
        const setCharShotCount = charShotCountBySet.get(ctx.setScopeKey) || 0;
        const setStyleMaster = styleMasterBySet.get(ctx.setScopeKey);
        const setLastCharStyled = lastCharStyledBySet.get(ctx.setScopeKey);
        const priorSequentialCharRef = allowSequentialPriorRef
          ? setCharShotCount > 0 && setCharShotCount % 8 === 0
            ? setStyleMaster?.buffer
            : (setLastCharStyled?.buffer ?? setStyleMaster?.buffer)
          : setStyleMaster?.buffer;

        const primaryCharId = ctx.primaryCharInfo?.charId;
        const primaryCharAnchor = primaryCharId
          ? charLightingAnchorBySet.get(`${ctx.setScopeKey}:${primaryCharId}`)
          : undefined;
        const harmonizeAnchor =
          primaryCharAnchor ?? setLightingAnchorBySet.get(ctx.setScopeKey);

        const characterLightingAnchorsByChar: Record<string, LightingAnchor> =
          {};
        if (Array.isArray(ctx.blenderMeta?.characters_in_frame)) {
          for (const cEntry of ctx.blenderMeta.characters_in_frame) {
            const cid = String(cEntry?.character_id || "")
              .trim()
              .toUpperCase();
            if (!cid) continue;
            const charAnchor = charLightingAnchorBySet.get(
              `${ctx.setScopeKey}:${cid}`,
            );
            if (charAnchor) {
              characterLightingAnchorsByChar[cid] = charAnchor;
            }
          }
        }

        console.log(
          `  🎬 Styling shot ${ctx.shot.shot_id} (start frame) via MannequinEditor...`,
        );
        styledBuf = await activeEditor.editShot(
          ctx.beautyBuf,
          ctx.blenderMeta,
          ctx.scene,
          sequence,
          ctx.shot,
          stageCtx.characterBuffers,
          {
            aspectRatio: "16:9",
            imageSize: defaultStyleRes,
            outputDir: ctx.turnsDir,
            continuityReference: ctx.isMultiKeyframeShot
              ? undefined
              : ctx.shotLocationRefBuf,
            propReferences: stageCtx.propBuffers,
            characterProfileReferences: stageCtx.characterProfileBuffers,
            ...(stylePack.buffers.length > 0
              ? { stylePackReferences: stylePack.buffers }
              : {}),
            ...(cinematographyLock ? { cinematographyLock } : {}),
            propWorldLocations,
            interactive: isInteractive,
            qaGate: activeQa,
            qaEnabled: stageCtx.options.qaEnabled !== false,
            onQaReport: (report: any) => {
              ctx.startFrameQaReport = report;
            },
            intraShotStyleReference: sameCameraPlate,
            priorStyledShotReference: priorSequentialCharRef,
            characterLightingReference: primaryCharAnchor?.styledBuffer,
            characterLightingAnchor: primaryCharAnchor,
            characterLightingAnchorsByChar,
            ...(stageCtx.options.stylePasses !== undefined
              ? { stylePasses: stageCtx.options.stylePasses }
              : {}),
          } as any,
        );

        if (
          ctx.hasCharsInFrame &&
          styledBuf.equals(ctx.beautyBuf)
        ) {
          throw new Error(
            `Mannequin replacement returned unstyled beauty render for ${ctx.shot.shot_id}; refusing to overwrite styled_base.png with raw 3D mannequin.`,
          );
        }

        if (upscaler && upscaleFactor && upscaleFactor > 1) {
          console.log(
            `  🔍 Upscaling styled start frame for ${ctx.shot.shot_id} (${upscaleFactor}x)...`,
          );
          styledBuf = useBatchProvider
            ? await gpuSemaphore.run(() =>
                upscaler.upscaleImage(styledBuf, upscaleFactor),
              )
            : await upscaler.upscaleImage(styledBuf, upscaleFactor);
        }

        if (harmonizeAnchor) {
          styledBuf = await harmonizeShotLighting(styledBuf, harmonizeAnchor, {
            targetBeauty: ctx.beautyBuf,
            targetIdPass: ctx.idPassBuf,
            targetMannequinColor: ctx.primaryCharInfo?.mannequinColor,
          });
        }
      }

      ctx.styledBuf = styledBuf;
      const styledPath = path.join(ctx.shotDir, "styled_base.png");
      await fs.writeFile(styledPath, styledBuf);
      ctx.manifestShot.styled_path = path.relative(outDir, styledPath);
      console.log(`  ✅ Styled start frame saved: ${styledPath}`);
    } catch (e) {
      console.error(`❌ Failed to style shot ${ctx.shot.shot_id}:`, e);
    }
  };

  // 3. Wave 0: Anchor shots (real-time if < 4 shots, Batch API if >= 4 shots)
  if (wave0Shots.length > 0) {
    const batchWave0 = wave0Shots.length >= 4;
    console.log(
      `🌊 [Batch Wave 0] Styling ${wave0Shots.length} anchor shot(s) via ${batchWave0 ? "Batch API" : "real-time API (< 4 shots)"}...`,
    );
    if (batchWave0) {
      await batchSetup.batchProvider.runWave(
        "wave0_anchors",
        wave0Shots,
        (ctx) => styleStartFrameForCtx(ctx, true, false),
      );
      for (const ctx of wave0Shots) {
        registerStartCaches(ctx, false);
      }
    } else {
      for (const ctx of wave0Shots) {
        await styleStartFrameForCtx(ctx, false, true);
        registerStartCaches(ctx, true);
      }
    }
    await persistManifestSnapshot();
  }

  // 4. Wave 1: Remaining start frames (resolve exact cache hits first, batch the rest)
  if (wave1Shots.length > 0) {
    const wave1Pending: ShotBatchContext[] = [];
    for (const ctx of wave1Shots) {
      if (!ctx.isMontageShot && ctx.exactPoseKey && exactStyleCache.has(ctx.exactPoseKey)) {
        await styleStartFrameForCtx(ctx, false, false);
        registerStartCaches(ctx, false);
      } else {
        wave1Pending.push(ctx);
      }
    }
    if (wave1Pending.length > 0) {
      console.log(
        `🌊 [Batch Wave 1] Styling ${wave1Pending.length} remaining start frame(s) concurrently via Batch API...`,
      );
      await batchSetup.batchProvider.runWave(
        "wave1_start_frames",
        wave1Pending,
        (ctx) => styleStartFrameForCtx(ctx, true, false),
      );
      for (const ctx of wave1Pending) {
        registerStartCaches(ctx, false);
      }
    }
    await persistManifestSnapshot();
  }

  // 5. Wave 2: Moving-shot midpoint frames
  const midItems = includedContexts.filter(
    (ctx) => !ctx.isStatic && ctx.manifestShot.beauty_mid_path && ctx.styledBuf,
  );
  if (midItems.length > 0) {
    console.log(
      `🌊 [Batch Wave 2] Styling ${midItems.length} midpoint frame(s) via Batch API...`,
    );
    await batchSetup.batchProvider.runWave(
      "wave2_mid_frames",
      midItems,
      async (ctx) => {
        try {
          const beautyMidBuf = await fs.readFile(
            path.join(outDir, ctx.manifestShot.beauty_mid_path!),
          );
          let blenderMetaMid: any;
          try {
            const metaMidPath = path.join(
              outDir,
              ctx.manifestShot.metadata_mid_path!,
            );
            blenderMetaMid = JSON.parse(await fs.readFile(metaMidPath, "utf8"));
          } catch {
            console.warn(`  ⚠️ No mid metadata found for ${ctx.shot.shot_id}.`);
          }

          console.log(
            `  🎬 Styling shot ${ctx.shot.shot_id} (midpoint frame) via MannequinEditor...`,
          );
          const midWalkingCharacterIds = detectMidWalkingCharacterIds(
            ctx.shot,
            ctx.scene,
            sequence,
            ctx.blenderMeta,
            blenderMetaMid,
          );
          let styledMidBuf = await batchMannequinEditor.editShot(
            beautyMidBuf,
            blenderMetaMid,
            ctx.scene,
            sequence,
            ctx.shot,
            stageCtx.characterBuffers,
            {
              aspectRatio: "16:9",
              imageSize: defaultStyleRes,
              outputDir: path.join(ctx.turnsDir, "mid"),
              continuityReference: undefined,
              fallbackContinuityReference:
                ctx.shotLocationRefBuf || ctx.styledBuf,
              ...(ctx.shotLocationRefBuf
                ? { locationStyleReference: ctx.shotLocationRefBuf }
                : {}),
              propReferences: stageCtx.propBuffers,
              characterProfileReferences: stageCtx.characterProfileBuffers,
              ...(cinematographyLock ? { cinematographyLock } : {}),
              propWorldLocations,
              interactive: isInteractive,
              qaGate: batchQaGate,
              qaEnabled: stageCtx.options.qaEnabled !== false,
              frameRole: "mid",
              walkingCharacterIds: midWalkingCharacterIds,
              intraShotStyleReference: ctx.styledBuf,
            } as any,
          );

          if (upscaler && upscaleFactor && upscaleFactor > 1) {
            console.log(
              `  🔍 Upscaling styled midpoint frame for ${ctx.shot.shot_id} (${upscaleFactor}x)...`,
            );
            styledMidBuf = await gpuSemaphore.run(() =>
              upscaler.upscaleImage(styledMidBuf, upscaleFactor),
            );
          }

          if (!ctx.isMontageShot && ctx.styledBuf) {
            const idPassMidBuf = await loadOptionalIdPass(
              blenderMetaMid,
              (ctx.manifestShot as any).id_pass_mid_path,
              ctx.shotDir,
            );
            styledMidBuf = await harmonizeShotLighting(
              styledMidBuf,
              {
                shotId: ctx.shot.shot_id,
                styledBuffer: ctx.styledBuf,
                beautyBuffer: ctx.beautyBuf,
                idPassBuffer: ctx.idPassBuf,
                mannequinColor: ctx.primaryCharInfo?.mannequinColor,
              },
              {
                targetBeauty: beautyMidBuf,
                targetIdPass: idPassMidBuf,
                targetMannequinColor: ctx.primaryCharInfo?.mannequinColor,
              },
            );
          }

          ctx.styledMidBuf = styledMidBuf;
          const styledMidPath = path.join(ctx.shotDir, "styled_mid.png");
          await fs.writeFile(styledMidPath, styledMidBuf);
          ctx.manifestShot.styled_mid_path = path.relative(
            outDir,
            styledMidPath,
          );
          console.log(`  ✅ Styled midpoint frame saved: ${styledMidPath}`);
        } catch (eMid) {
          console.warn(
            `  ⚠️ Failed to style midpoint frame for shot ${ctx.shot.shot_id}:`,
            eMid,
          );
        }
      },
    );
    await persistManifestSnapshot();
  }

  // 6. Wave 3: Moving-shot end frames
  const endItems = includedContexts.filter(
    (ctx) => !ctx.isStatic && ctx.manifestShot.beauty_end_path && ctx.styledBuf,
  );
  if (endItems.length > 0) {
    console.log(
      `🌊 [Batch Wave 3] Styling ${endItems.length} end frame(s) via Batch API...`,
    );
    await batchSetup.batchProvider.runWave(
      "wave3_end_frames",
      endItems,
      async (ctx) => {
        try {
          const beautyEndBuf = await fs.readFile(
            path.join(outDir, ctx.manifestShot.beauty_end_path!),
          );
          let blenderMetaEnd: any;
          try {
            const metaEndPath = path.join(
              outDir,
              ctx.manifestShot.metadata_end_path!,
            );
            blenderMetaEnd = JSON.parse(await fs.readFile(metaEndPath, "utf8"));
          } catch {
            console.warn(`  ⚠️ No end metadata found for ${ctx.shot.shot_id}.`);
          }

          console.log(
            `  🎬 Styling shot ${ctx.shot.shot_id} (end frame) via MannequinEditor...`,
          );
          let styledEndBuf = await batchMannequinEditor.editShot(
            beautyEndBuf,
            blenderMetaEnd,
            ctx.scene,
            sequence,
            ctx.shot,
            stageCtx.characterBuffers,
            {
              aspectRatio: "16:9",
              imageSize: defaultStyleRes,
              outputDir: path.join(ctx.turnsDir, "end"),
              continuityReference: undefined,
              fallbackContinuityReference:
                ctx.shotLocationRefBuf || ctx.styledMidBuf || ctx.styledBuf,
              ...(ctx.shotLocationRefBuf
                ? { locationStyleReference: ctx.shotLocationRefBuf }
                : {}),
              propReferences: stageCtx.propBuffers,
              characterProfileReferences: stageCtx.characterProfileBuffers,
              ...(cinematographyLock ? { cinematographyLock } : {}),
              propWorldLocations,
              interactive: isInteractive,
              qaGate: batchQaGate,
              qaEnabled: stageCtx.options.qaEnabled !== false,
              frameRole: "end",
              intraShotStyleReference: ctx.styledMidBuf || ctx.styledBuf,
            } as any,
          );

          if (upscaler && upscaleFactor && upscaleFactor > 1) {
            console.log(
              `  🔍 Upscaling styled end frame for ${ctx.shot.shot_id} (${upscaleFactor}x)...`,
            );
            styledEndBuf = await gpuSemaphore.run(() =>
              upscaler.upscaleImage(styledEndBuf, upscaleFactor),
            );
          }

          if (!ctx.isMontageShot && ctx.styledBuf) {
            const idPassEndBuf = await loadOptionalIdPass(
              blenderMetaEnd,
              (ctx.manifestShot as any).id_pass_end_path,
              ctx.shotDir,
            );
            styledEndBuf = await harmonizeShotLighting(
              styledEndBuf,
              {
                shotId: ctx.shot.shot_id,
                styledBuffer: ctx.styledBuf,
                beautyBuffer: ctx.beautyBuf,
                idPassBuffer: ctx.idPassBuf,
                mannequinColor: ctx.primaryCharInfo?.mannequinColor,
              },
              {
                targetBeauty: beautyEndBuf,
                targetIdPass: idPassEndBuf,
                targetMannequinColor: ctx.primaryCharInfo?.mannequinColor,
              },
            );
          }

          ctx.styledEndBuf = styledEndBuf;
          const styledEndPath = path.join(ctx.shotDir, "styled_end.png");
          await fs.writeFile(styledEndPath, styledEndBuf);
          ctx.manifestShot.styled_end_path = path.relative(
            outDir,
            styledEndPath,
          );
          console.log(`  ✅ Styled end frame saved: ${styledEndPath}`);
        } catch (eEnd) {
          console.warn(
            `  ⚠️ Failed to style end frame for shot ${ctx.shot.shot_id}:`,
            eEnd,
          );
        }
      },
    );
  }

  for (const ctx of includedContexts) {
    if (ctx.isStatic) {
      console.log(
        `  ⏩ Skipping mid and end frame styling for static shot ${ctx.shot.shot_id}`,
      );
    }
  }
}
