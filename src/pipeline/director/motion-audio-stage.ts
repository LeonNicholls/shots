import { exec } from "node:child_process";
import fsSync from "node:fs";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { promisify } from "node:util";
import { execa } from "execa";
import {
  DirectorScene,
  DirectorSequence,
  DirectorShot,
} from "../../schemas/director-sequence";
import {
  RenderManifest,
  RenderManifestShot,
} from "../../schemas/render-manifest";
import {
  VideoModel,
  VideoUpscalerEngine,
  isGeminiOmniModel,
  isVeoModel,
  resolveVideoUpscaleConfig,
  supportsGeminiInlineDialogueTags,
  supportsThreeFrameVideo,
} from "../../types/video-model";
import {
  GeminiTagMode,
  annotateSequenceForGeminiTts,
  resolveGeminiDialogueDelivery,
  stripGeminiInlineTags,
} from "../../utils/gemini-tts-tagger";
import {
  loadTableReadData,
  matchSequenceToTableRead,
} from "./table-read-reuse";
import {
  RELAYVSR_BATCH_TARGET_SEC,
  packDurationBatches,
  probeVideoMetadata,
} from "../../utils/video-upscale-utils";
import { withFileLock, writeJsonAtomic } from "../../utils/atomic-json";
import {
  computeVoiceLevelingGainDb,
  decodeAudioToF32Stereo,
  measureAudioLoudness,
} from "../../utils/audio-signal-qa";
import {
  buildH264DeliveryArgs,
  canStreamCopyConcat,
  probeMediaStreams,
  withAtomicMediaOutput,
} from "../../utils/media-io";
import { buildEDL, exportFCPXML, exportOTIO, type EdlSoundContext } from "../../utils/edl-builder";
import {
  buildContiguousSceneSpans,
  loadSoundManifest,
  masterMovieAudio,
  mixTimelineSoundBed,
} from "../../utils/timeline-audio-mixer";
import {
  planSceneShotColorMatches,
  resolveShotDeflickerFilter,
  type DeflickerMode,
} from "../../utils/video-finishing";
import { analyzeClipSignalQa } from "../../utils/video-signal-qa";
import {
  cameraMovementToPhysicalSpeed,
  resolveShotFovDeg,
} from "../../utils/optics";
import {
  LensPassPreset,
  ShotAssembler,
  VoiceFilterMode,
  buildLensPassFilterChain,
  trimRepeatedSpeechTail,
} from "../../utils/shot-assembler";
import { ComfyVideoProvider } from "../providers/comfy-video-provider";
import { Motion } from "../../pipelines/blender3d/motion";
import { pruneSequence } from "./blender-stage";
import {
  buildDirectorVideoPrompt,
  buildVocalPerformanceVideoPrompt,
  computeDialogueAutoTrimWindow,
  computeMinimumDialogueShotDurationSeconds,
  filterVisibleCharactersInFrame,
  findBeatBlockingActor,
  findWorldStateActor,
  hasDirectorSpeakableDialogue,
  hasSignificantShotTransition,
  isDialogueSpeakerVisibleInShot,
  matchShotId,
  normalizeMultiCharDialogueText,
  resolveOffScreenVoiceFilter,
} from "./prompts";
import { DirectorStageContext } from "./types";
import { getOrCreateVoSpeakerPortrait } from "./vault-assets";
import { resolveVoiceRef } from "./voice-utils";
import { RoughCutEditor, RoughCutOptions, RoughCutResult } from "../rough-cut-editor";
import { filterActiveLimbInteractingCharacters } from "../shot-validator";
import { VisualQAGate } from "../visual-qa-gate";
import { DEFAULT_COMFY_VISION_MODEL } from "../providers/comfy-vision-provider";
import type { QaProviderChoice } from "../providers/llm-factory";

const execAsync = promisify(exec);

function isLocalComfyVideoModel(videoModel?: VideoModel | string): boolean {
  if (!videoModel) return true;
  return (
    !isVeoModel(videoModel as VideoModel) &&
    !isGeminiOmniModel(videoModel as VideoModel) &&
    videoModel !== VideoModel.SEEDANCE_2_0
  );
}

export interface GenerateMotionOptions {
  shotId?: string;
  videoUpscale?: number;
  upscale?: number;
  videoUpscaler?: VideoUpscalerEngine;
  upscaleStage?: "shot" | "final";
  lensPass?: LensPassPreset;
  previzVideo?: boolean;
  assembleMovie?: boolean;
  tagMode?: GeminiTagMode;
  tableReadPath?: string;
  levelDialogue?: boolean;
  masterAudio?: boolean;
  targetLufs?: number;
  ceilingDbtp?: number;
  deflicker?: DeflickerMode;
  matchShots?: boolean;
  matchShotsStrength?: number;
  videoSignalQa?: boolean;
}

async function resolveVoiceLevelingGain(
  outDir: string,
  voiceAudioPath: string | undefined,
  existingAudioMeta: any | null,
  enabled: boolean,
): Promise<{ voiceGainDb?: number; voiceActiveRmsDbfs?: number }> {
  if (!enabled || !voiceAudioPath || !fsSync.existsSync(voiceAudioPath)) {
    return {};
  }
  if (
    existingAudioMeta &&
    typeof existingAudioMeta.voiceGainDb === "number" &&
    Number.isFinite(existingAudioMeta.voiceGainDb) &&
    existingAudioMeta.voiceAudioPath
  ) {
    const cachedAbs = path.isAbsolute(existingAudioMeta.voiceAudioPath)
      ? existingAudioMeta.voiceAudioPath
      : path.join(outDir, existingAudioMeta.voiceAudioPath);
    if (path.resolve(cachedAbs) === path.resolve(voiceAudioPath)) {
      return {
        voiceGainDb: existingAudioMeta.voiceGainDb,
        voiceActiveRmsDbfs:
          typeof existingAudioMeta.voiceActiveRmsDbfs === "number"
            ? existingAudioMeta.voiceActiveRmsDbfs
            : undefined,
      };
    }
  }
  try {
    const decoded = await decodeAudioToF32Stereo(voiceAudioPath);
    const metrics = measureAudioLoudness(decoded.samples, decoded.sampleRate);
    const plan = computeVoiceLevelingGainDb(metrics.activeRmsDbfs);
    return {
      voiceGainDb: plan.skipped ? undefined : plan.gainDb,
      voiceActiveRmsDbfs: metrics.activeRmsDbfs,
    };
  } catch {
    return {};
  }
}

async function readOrComputeShotShimmer(
  shotOutDir: string,
  rawVideoPath: string,
  isStaticHold: boolean,
  mode: DeflickerMode,
): Promise<number | null> {
  if (mode !== "auto") return null;
  if (
    typeof (fs.writeFile as unknown as { mock?: unknown })?.mock === "object" ||
    typeof (fsSync.existsSync as unknown as { mock?: unknown })?.mock === "object"
  ) {
    return null;
  }
  const sigQaPath = path.join(shotOutDir, "signal_qa.json");
  if (fsSync.existsSync(sigQaPath)) {
    try {
      const parsed = JSON.parse(await fs.readFile(sigQaPath, "utf-8"));
      if (typeof parsed?.flicker?.meanShimmer === "number") {
        return parsed.flicker.meanShimmer;
      }
    } catch {
      // fall through to fresh scan
    }
  }
  if (!fsSync.existsSync(rawVideoPath)) return null;
  try {
    const sigQa = await analyzeClipSignalQa(rawVideoPath, { isStaticHold });
    await writeJsonAtomic(sigQaPath, sigQa).catch(() => {});
    return sigQa.flicker.meanShimmer;
  } catch {
    return null;
  }
}

export interface MotionStageResult {
  finalMoviePath: string;
  assembledShots: string[];
  failedShots: Array<{ shot_id: string; error: string }>;
  tagMode?: GeminiTagMode;
}

interface MotionTagPrepResult {
  tagMode: GeminiTagMode;
  taggedShots: number;
  llmTaggedShots: number;
  heuristicTaggedShots: number;
  costUsd: number;
}

async function prepareInlineDialogueTagsForMotion(
  ctx: DirectorStageContext,
  sequence: DirectorSequence,
  options: {
    shotId?: string;
    tagMode?: GeminiTagMode;
    tableReadPath?: string;
    includeOffScreenVocalBooth?: boolean;
  },
): Promise<MotionTagPrepResult> {
  const tagMode: GeminiTagMode =
    options.tagMode ?? ctx.options.tagMode ?? "auto";
  if (tagMode === "none") {
    return {
      tagMode,
      taggedShots: 0,
      llmTaggedShots: 0,
      heuristicTaggedShots: 0,
      costUsd: 0,
    };
  }

  const mainVideoSupportsTags = supportsGeminiInlineDialogueTags(
    ctx.options.videoModel,
  );
  const voVideoSupportsTags = Boolean(
    options.includeOffScreenVocalBooth &&
      !ctx.options.useTts &&
      ctx.videoProvider &&
      supportsGeminiInlineDialogueTags(
        ctx.options.videoModel || VideoModel.LTX_2_5,
      ),
  );
  if (!mainVideoSupportsTags && !voVideoSupportsTags) {
    return {
      tagMode,
      taggedShots: 0,
      llmTaggedShots: 0,
      heuristicTaggedShots: 0,
      costUsd: 0,
    };
  }

  const charsById = new Map(
    (sequence.characters || []).map((c) => [c.id.trim().toUpperCase(), c]),
  );
  const eligibleShotIds = new Set<string>();
  const skipShotIds = new Set<string>();

  for (const sc of sequence.scenes || []) {
    for (const shot of sc.shots || []) {
      if (!hasDirectorSpeakableDialogue(shot.dialogue)) continue;
      if (options.shotId && !matchShotId(options.shotId, shot.shot_id)) {
        skipShotIds.add(shot.shot_id);
        continue;
      }
      const spUpper = String(shot.dialogue?.speaker_id || "")
        .trim()
        .toUpperCase();
      const spChar = charsById.get(spUpper);
      const isOffScreenOnly = Boolean(
        shot.dialogue?.off_screen ||
          spChar?.presence === "voice_only" ||
          (spChar?.presence as string | undefined) === "off_screen",
      );
      const eligible = isOffScreenOnly
        ? voVideoSupportsTags
        : mainVideoSupportsTags;
      if (eligible) {
        eligibleShotIds.add(shot.shot_id);
      } else {
        skipShotIds.add(shot.shot_id);
      }
    }
  }

  if (eligibleShotIds.size === 0) {
    return {
      tagMode,
      taggedShots: 0,
      llmTaggedShots: 0,
      heuristicTaggedShots: 0,
      costUsd: 0,
    };
  }

  const tableReadArg = options.tableReadPath ?? ctx.options.tableReadPath;
  let tableReadMatched = 0;
  if (tableReadArg && tagMode !== "llm") {
    const loadedTableRead = loadTableReadData(tableReadArg, sequence);
    const matches = matchSequenceToTableRead(
      sequence,
      loadedTableRead.data,
      loadedTableRead.tableReadPath,
    );
    for (const sc of sequence.scenes || []) {
      for (const shot of sc.shots || []) {
        if (!shot.dialogue || !eligibleShotIds.has(shot.shot_id)) continue;
        const match = matches.get(shot.shot_id);
        if (!match) continue;
        if (match.audioControls && Object.keys(match.audioControls).length > 0) {
          shot.dialogue.audio_controls = match.audioControls;
        }
        if (match.matchType !== "substring_metadata_only") {
          if (match.geminiText) {
            shot.dialogue.gemini_text = match.geminiText;
          }
          if (match.geminiStyle !== undefined) {
            shot.dialogue.gemini_style = match.geminiStyle;
          }
        } else if (match.geminiStyle && !shot.dialogue.gemini_style) {
          shot.dialogue.gemini_style = match.geminiStyle;
        }
        tableReadMatched++;
      }
    }
  }

  const tagRes = await annotateSequenceForGeminiTts(sequence, {
    mode: tagMode,
    llmProvider: ctx.fastLlmProvider ?? ctx.llmProvider,
    maxCostUsd: ctx.options.maxCostUsd,
    skipShotIds,
  });

  if (tagRes.taggedShots > 0) {
    const reusedCount = Math.max(
      0,
      tagRes.taggedShots - tagRes.llmTaggedShots - tagRes.heuristicTaggedShots,
    );
    console.log(
      `  🏷️ Gemini TTS inline dialogue tags (mode=${tagMode}): ${tagRes.taggedShots} eligible shot(s) (reused=${reusedCount}${tableReadMatched > 0 ? `, table_read=${tableReadMatched}` : ""}, llm=${tagRes.llmTaggedShots}, heuristic=${tagRes.heuristicTaggedShots}, cost=$${tagRes.costUsd.toFixed(4)})`,
    );
  }

  return {
    tagMode,
    ...tagRes,
  };
}

export async function generateMotion(
ctx: DirectorStageContext,
sequence: DirectorSequence,
manifest: RenderManifest,
options?: GenerateMotionOptions,
): Promise<string> {
const res = await generateMotionDetailed(ctx, sequence, manifest, options);
return res.finalMoviePath;
}

export async function generateMotionDetailed(
ctx: DirectorStageContext,
sequence: DirectorSequence,
manifest: RenderManifest,
options?: GenerateMotionOptions,
): Promise<MotionStageResult> {
  if (
    !options?.shotId &&
    ctx.options.minPriority &&
    ctx.options.minPriority !== "all"
  ) {
    const pruned = pruneSequence(ctx, sequence, manifest, {
      minPriority: ctx.options.minPriority,
    });
    if (pruned.removedShotIds.length > 0) {
      console.log(
        `  ✂️ Pruned ${pruned.removedShotIds.length} shot(s) via --priority ${ctx.options.minPriority}: ${pruned.removedShotIds.join(", ")}`,
      );
    }
  }
  const outDir = ctx.getOutputDir(sequence.movie_id);
  if (!sequence.scenes || sequence.scenes.length === 0)
    throw new Error("No scenes found in sequence.");
  const allSceneShots = sequence.scenes.flatMap((sc) =>
    (sc.shots || []).map((shot) => ({ scene: sc, shot })),
  );

  const apiKey = ctx.llmProvider?.apiKey || process.env.GEMINI_API_KEY || "";

  const upscaleConfig = resolveVideoUpscaleConfig({
    videoUpscale: options?.videoUpscale ?? ctx.options.videoUpscale,
    upscale: options?.upscale ?? ctx.options.upscale,
    videoUpscaler: options?.videoUpscaler ?? ctx.options.videoUpscaler,
  });
  const videoUpscaleEngine = upscaleConfig.engine;
  const videoUpscaleFactor = upscaleConfig.scale;
  const upscaleStage = options?.upscaleStage ?? ctx.options.upscaleStage ?? "shot";
  const lensPass: LensPassPreset =
    options?.lensPass ?? ctx.options.lensPass ?? "none";
  const videoUpscaler =
    videoUpscaleFactor && videoUpscaleFactor > 1
      ? ctx.createVideoUpscaler()
      : undefined;
  const cinematographyLock =
    sequence.metadata?.cinematography_lock?.trim() || undefined;
  if (videoUpscaler && videoUpscaleFactor) {
    const label =
      videoUpscaleEngine === "relayvsr"
        ? "RelayVSR x4"
        : `RTX Video Upscaling (${videoUpscaleFactor}x)`;
    console.log(
      `  🔍 ${label}: ENABLED via ComfyUI (stage=${upscaleStage})`,
    );
  }

  const effectiveTagMode: GeminiTagMode =
    options?.tagMode ?? ctx.options.tagMode ?? "auto";
  const motionTagPrep = await prepareInlineDialogueTagsForMotion(ctx, sequence, {
    shotId: options?.shotId,
    tagMode: effectiveTagMode,
    tableReadPath: options?.tableReadPath,
    includeOffScreenVocalBooth: true,
  });
  if (
    motionTagPrep.llmTaggedShots > 0 &&
    isLocalComfyVideoModel(ctx.options.videoModel)
  ) {
    await (ctx.fastLlmProvider ?? ctx.llmProvider)?.unload?.();
  }

  console.log(`🎬 Generating motion clips for movie ${sequence.movie_id}...`);

  const assembledShotPaths: string[] = [];
  const assembledShotIds: string[] = [];
  const failedShots: Array<{ shot_id: string; error: string }> = [];
  let lastTargetAssembledPath: string | undefined;

  if (options?.shotId) {
    const matchingShots = allSceneShots.filter(({ shot: s }) =>
      matchShotId(options.shotId, s.shot_id),
    );
    if (matchingShots.length === 0) {
      console.warn(
        `  ⚠️ Requested shot "${options.shotId}" was not found in director sequence (${allSceneShots.map(({ shot: s }) => s.shot_id).join(", ")}).`,
      );
    }
  }

  for (const { scene, shot } of allSceneShots) {
    const manifestShot = manifest.shots.find(
      (s) => s.shot_id === shot.shot_id,
    );

    if (manifestShot) {
      const beautyFullForFresh = manifestShot.beauty_path
        ? path.join(outDir, manifestShot.beauty_path)
        : path.join(outDir, "shots", shot.shot_id, "beauty.png");
      const beautyMtimeMs = fsSync.existsSync(beautyFullForFresh)
        ? fsSync.statSync(beautyFullForFresh).mtimeMs
        : 0;
      const isFreshAfterBeauty = (candFull: string) =>
        fsSync.existsSync(candFull) &&
        (beautyMtimeMs === 0 ||
          fsSync.statSync(candFull).mtimeMs + 1000 >= beautyMtimeMs);

      if (!manifestShot.styled_path) {
        const defaultStyled = path.join(
          "shots",
          shot.shot_id,
          "styled_base.png",
        );
        if (isFreshAfterBeauty(path.join(outDir, defaultStyled))) {
          manifestShot.styled_path = defaultStyled;
        }
      } else if (
        beautyMtimeMs > 0 &&
        !isFreshAfterBeauty(path.join(outDir, manifestShot.styled_path))
      ) {
        manifestShot.styled_path = undefined;
      }
      if (
        !manifestShot.styled_mid_path &&
        (manifestShot.mid_frame != null ||
          manifestShot.beauty_mid_path != null)
      ) {
        const defaultStyledMid = path.join(
          "shots",
          shot.shot_id,
          "styled_mid.png",
        );
        if (isFreshAfterBeauty(path.join(outDir, defaultStyledMid))) {
          manifestShot.styled_mid_path = defaultStyledMid;
        }
      }
      if (
        !manifestShot.styled_end_path &&
        (manifestShot.end_frame != null ||
          manifestShot.beauty_end_path != null)
      ) {
        const defaultStyledEnd = path.join(
          "shots",
          shot.shot_id,
          "styled_end.png",
        );
        if (isFreshAfterBeauty(path.join(outDir, defaultStyledEnd))) {
          manifestShot.styled_end_path = defaultStyledEnd;
        }
      }
    }

    if (options?.shotId && !matchShotId(options.shotId, shot.shot_id)) {
      const beautyCheckPath = manifestShot?.beauty_path
        ? path.join(outDir, manifestShot.beauty_path)
        : path.join(outDir, "shots", shot.shot_id, "beauty.png");
      const beautyCheckMtime = fsSync.existsSync(beautyCheckPath)
        ? fsSync.statSync(beautyCheckPath).mtimeMs
        : 0;
      const candVideoPath = manifestShot?.assembled_path
        ? path.join(outDir, manifestShot.assembled_path)
        : path.join(outDir, "shots", shot.shot_id, "final_shot.mp4");
      if (fsSync.existsSync(candVideoPath)) {
        if (
          beautyCheckMtime > 0 &&
          fsSync.statSync(candVideoPath).mtimeMs + 1000 < beautyCheckMtime
        ) {
          console.warn(
            `  ⚠️ Shot ${shot.shot_id} has a newer 3D render than final_shot.mp4 — re-run "director style" and "director motion" for ${shot.shot_id} to update it.`,
          );
        }
        if (manifestShot && !manifestShot.assembled_path) {
          manifestShot.assembled_path = path.relative(outDir, candVideoPath);
        }
        assembledShotPaths.push(candVideoPath);
      }
      continue;
    }

    if (!manifestShot || !manifestShot.styled_path) {
      const staleCandidate = path.join(
        outDir,
        "shots",
        shot.shot_id,
        "styled_base.png",
      );
      if (fsSync.existsSync(staleCandidate)) {
        console.warn(
          `  ⚠️ Shot ${shot.shot_id} has a newer 3D beauty.png render than styled_base.png — run "director style --shots ${shot.shot_id}" first so motion does not use a stale frame.`,
        );
      } else {
        console.warn(
          `  ⚠️ Shot ${shot.shot_id} missing styled base image, skipping motion.`,
        );
      }
      continue;
    }

    const styledFullPath = path.join(outDir, manifestShot.styled_path);
    const styledBuf = await fs.readFile(styledFullPath);

    let isStatic =
      (shot.camera_movement || "").trim().toLowerCase() === "static";
    let styledMidBuf: Buffer | undefined;
    if (!isStatic && manifestShot.styled_mid_path) {
      try {
        styledMidBuf = await fs.readFile(
          path.join(outDir, manifestShot.styled_mid_path),
        );
      } catch (e) {
        // mid frame not available
      }
    }
    let styledEndBuf: Buffer | undefined;
    if (!isStatic && manifestShot.styled_end_path) {
      try {
        styledEndBuf = await fs.readFile(
          path.join(outDir, manifestShot.styled_end_path),
        );
      } catch (e) {
        // end frame not available
      }
    }

    // Load Blender metadata to get characters_in_frame
    let blenderMeta: any;
    if (manifestShot.metadata_path) {
      try {
        const metaPath = path.join(outDir, manifestShot.metadata_path);
        blenderMeta = JSON.parse(await fs.readFile(metaPath, "utf8"));
      } catch {
        // metadata not found
      }
    }
    let blenderMidMeta: any;
    const metaMidRelPath =
      manifestShot.metadata_mid_path ||
      (!isStatic &&
      (manifestShot.mid_frame != null || manifestShot.beauty_mid_path != null)
        ? path.join("shots", shot.shot_id, "metadata_mid.json")
        : undefined);
    if (metaMidRelPath) {
      try {
        const metaMidPath = path.join(outDir, metaMidRelPath);
        blenderMidMeta = JSON.parse(await fs.readFile(metaMidPath, "utf8"));
      } catch {
        // mid metadata not found
      }
    }
    let blenderEndMeta: any;
    if (manifestShot.metadata_end_path) {
      try {
        const metaEndPath = path.join(outDir, manifestShot.metadata_end_path);
        blenderEndMeta = JSON.parse(await fs.readFile(metaEndPath, "utf8"));
      } catch {
        // end metadata not found
      }
    }

    const hasMultiFrameRender = Boolean(
      manifestShot.end_frame != null ||
      manifestShot.beauty_end_path != null ||
      manifestShot.styled_end_path != null ||
      manifestShot.mid_frame != null ||
      manifestShot.beauty_mid_path != null ||
      manifestShot.styled_mid_path != null,
    );
    if (
      !isStatic &&
      (!hasMultiFrameRender ||
        !hasSignificantShotTransition(
          shot,
          scene,
          blenderMeta,
          blenderMidMeta,
          blenderEndMeta,
        ))
    ) {
      console.log(
        `  🔒 Normalizing stationary-actor shot ${shot.shot_id} (${shot.camera_movement} -> static) to single-frame video conditioning to prevent cross-frame edge-prop drift.`,
      );
      shot.camera_movement = "static";
      if ((shot as any).camera && typeof (shot as any).camera === "object") {
        (shot as any).camera.camera_movement = "static";
      }
      isStatic = true;
      styledMidBuf = undefined;
      styledEndBuf = undefined;
      manifestShot.mid_frame = null;
      manifestShot.end_frame = null;
      manifestShot.beauty_mid_path = null;
      manifestShot.beauty_end_path = null;
      manifestShot.styled_mid_path = undefined;
      manifestShot.styled_end_path = undefined;
      const shotDir = path.join(outDir, "shots", shot.shot_id);
      for (const staleName of ["styled_mid.png", "styled_end.png"]) {
        try {
          await fs.unlink(path.join(shotDir, staleName));
        } catch {
          // ignore if not present
        }
      }
    }

    const charactersInFrame = filterVisibleCharactersInFrame(
      blenderMeta?.characters_in_frame,
      shot.shot_type,
    );
    const midCharactersInFrame = Array.isArray(
      blenderMidMeta?.characters_in_frame,
    )
      ? filterVisibleCharactersInFrame(
          blenderMidMeta.characters_in_frame,
          shot.shot_type,
        )
      : undefined;
    const endCharactersInFrame = Array.isArray(
      blenderEndMeta?.characters_in_frame,
    )
      ? filterVisibleCharactersInFrame(
          blenderEndMeta.characters_in_frame,
          shot.shot_type,
        )
      : undefined;
    const endCharIdSet = endCharactersInFrame
      ? new Set(endCharactersInFrame.map((c: any) => c.character_id))
      : undefined;
    let filteredPostures: Record<string, string> | undefined =
      shot.character_postures ? { ...shot.character_postures } : undefined;
    if (Array.isArray(charactersInFrame)) {
      const visibleIds = new Set(
        charactersInFrame.map((c: any) => c.character_id),
      );
      filteredPostures = {};
      if (shot.character_postures) {
        for (const [charId, pos] of Object.entries(shot.character_postures)) {
          if (visibleIds.has(charId)) {
            filteredPostures[charId] = pos;
          }
        }
      }
    }
    if (filteredPostures) {
      const startWs = scene.world_states?.find(
        (ws) => ws.beat_id === shot.beat,
      );
      const hasEndBeat = Boolean(
        shot.end_beat && shot.end_beat !== shot.beat,
      );
      const endWs = hasEndBeat
        ? scene.world_states?.find((ws) => ws.beat_id === shot.end_beat)
        : undefined;
      const endBeatObj = hasEndBeat
        ? scene.relational_blocking?.beats?.find(
            (b) => b.beat_id === shot.end_beat,
          )
        : undefined;
      const shotIdx = (scene.shots || []).findIndex(
        (s) => s.shot_id === shot.shot_id,
      );
      const nextShotOpensEndBeat =
        hasEndBeat &&
        shotIdx >= 0 &&
        shotIdx + 1 < (scene.shots || []).length &&
        scene.shots[shotIdx + 1].beat === shot.end_beat;
      const firstBeatIdx = shot.beat
        ? (scene.shots || []).findIndex(
            (s) => s.beat === shot.beat || s.end_beat === shot.beat,
          )
        : -1;
      const firstPrimaryBeatIdx = shot.beat
        ? (scene.shots || []).findIndex((s) => s.beat === shot.beat)
        : -1;
      const isOpeningWalkShotOfBeat =
        !hasEndBeat &&
        !isStatic &&
        (shotIdx <= 0 ||
          firstBeatIdx === shotIdx ||
          firstPrimaryBeatIdx === shotIdx);

      if (hasEndBeat || isOpeningWalkShotOfBeat) {
        for (const [charId, startPos] of Object.entries(filteredPostures)) {
          const startActor = findWorldStateActor(startWs, charId);
          const endActor = hasEndBeat
            ? findWorldStateActor(endWs, charId) ||
              findBeatBlockingActor(endBeatObj, charId)
            : undefined;
          const metaEntry = Array.isArray(charactersInFrame)
            ? charactersInFrame.find((c: any) => c.character_id === charId)
            : undefined;
          const midMetaEntry = Array.isArray(midCharactersInFrame)
            ? midCharactersInFrame.find((c: any) => c.character_id === charId)
            : undefined;
          const endMetaEntry = Array.isArray(endCharactersInFrame)
            ? endCharactersInFrame.find((c: any) => c.character_id === charId)
            : undefined;
          const effectiveStartPos = String(
            metaEntry?.posture || startPos || "standing",
          );
          const endPos = String(
            endMetaEntry?.posture ||
              endActor?.posture ||
              startActor?.posture ||
              effectiveStartPos,
          );
          const startZone = hasEndBeat
            ? startActor?.zone || endActor?.start_zone
            : startActor?.start_zone;
          const endZone = hasEndBeat ? endActor?.zone : startActor?.zone;
          const startIsSeated = /\b(sit|seat)/i.test(effectiveStartPos);
          const startIsStanding = /\bstand/i.test(effectiveStartPos);
          const endIsSeated = /\b(sit|seat)/i.test(endPos);
          const endIsStanding = /\bstand/i.test(endPos);
          if (startIsSeated && endIsStanding) {
            if (
              nextShotOpensEndBeat &&
              startZone &&
              endZone &&
              startZone.toLowerCase() !== endZone.toLowerCase()
            ) {
              filteredPostures[charId] =
                `${effectiveStartPos} -> rises through a half-standing midpoint pose -> ${endPos} upright in place beside chair at ${startZone.replace(/_/g, " ")} (stands up beside chair without walking across the room in this shot)`;
            } else {
              const fromZ = startZone
                ? ` at ${startZone.replace(/_/g, " ")}`
                : "";
              const toZ = endZone ? ` at ${endZone.replace(/_/g, " ")}` : "";
              filteredPostures[charId] =
                `${effectiveStartPos}${fromZ} -> rises smoothly from chair and steps out at midpoint -> ${endPos} upright${toZ}`;
            }
          } else if (startIsStanding && endIsSeated) {
            const fromZ = startZone
              ? ` at ${startZone.replace(/_/g, " ")}`
              : "";
            const toZ = endZone
              ? ` in chair at ${endZone.replace(/_/g, " ")}`
              : "";
            filteredPostures[charId] =
              `${effectiveStartPos}${fromZ} -> walks to side of chair and bends knees at midpoint -> lowers smoothly into ${endPos} posture${toZ}`;
          } else if (
            hasEndBeat &&
            endPos &&
            endPos.toLowerCase() !== effectiveStartPos.toLowerCase()
          ) {
            if (
              nextShotOpensEndBeat &&
              startZone &&
              endZone &&
              startZone.toLowerCase() !== endZone.toLowerCase()
            ) {
              filteredPostures[charId] =
                `${effectiveStartPos} -> ${endPos} in place at ${startZone.replace(/_/g, " ")} (stands up beside chair without walking across the room in this shot)`;
            } else {
              filteredPostures[charId] = `${effectiveStartPos} -> ${endPos}`;
            }
          } else if (
            startZone &&
            endZone &&
            startZone.toLowerCase() !== endZone.toLowerCase()
          ) {
            const startSide = metaEntry?.screen_side;
            const facingDir = String(
              metaEntry?.facing_direction || "",
            ).toLowerCase();
            const exitsFrame = endCharIdSet
              ? !endCharIdSet.has(charId)
              : false;
            if (
              exitsFrame ||
              (!endMetaEntry &&
                (startSide === "left" || startSide === "right") &&
                facingDir.includes(startSide))
            ) {
              const exitSide: "left" | "right" =
                startSide === "right" ||
                (!startSide && facingDir.includes("right"))
                  ? "right"
                  : "left";
              const oppSide = exitSide === "left" ? "right" : "left";
              filteredPostures[charId] =
                `${effectiveStartPos} on screen ${exitSide} -> walks to the ${exitSide} and exits off the ${exitSide} edge of the frame toward ${endZone.replace(/_/g, " ")} (do NOT walk ${oppSide})`;
            } else {
              const sSideStr = startSide ? ` on screen ${startSide}` : "";
              const mSideStr = midMetaEntry?.screen_side
                ? `screen ${midMetaEntry.screen_side}`
                : "center";
              const eSideStr = endMetaEntry?.screen_side
                ? ` on screen ${endMetaEntry.screen_side}`
                : "";
              filteredPostures[charId] =
                `${effectiveStartPos}${sSideStr} at ${startZone.replace(/_/g, " ")} -> walks continuously at an unhurried indoor pace (2.5 km/h) in active mid-stride through ${mSideStr} at midpoint -> arrives ${endPos || effectiveStartPos}${eSideStr} at ${endZone.replace(/_/g, " ")} and smoothly turns toward the camera (never turning back to camera) to face the other character`;
            }
          }
        }
      }
    }

    const effectiveLensMm =
      blenderMeta?.camera?.focal_length_mm || shot.lens_mm;
    const fovDeg = resolveShotFovDeg(effectiveLensMm, shot.shot_type);
    const speedInfo = cameraMovementToPhysicalSpeed(shot.camera_movement);
    const rawInteractingForShot = Array.isArray(
      (shot as any).interacting_characters,
    )
      ? ((shot as any).interacting_characters as string[])
          .map((c) => String(c || "").trim().toUpperCase())
          .filter(Boolean)
      : [];
    const activeInteractingIdsForShot =
      rawInteractingForShot.length > 0
        ? filterActiveLimbInteractingCharacters(
            rawInteractingForShot,
            String(shot.visual_details || ""),
            (sequence.characters || []).map((c) => c.id),
          )
        : [];
    const qaInteractingChars =
      activeInteractingIdsForShot.length > 0
        ? activeInteractingIdsForShot
        : undefined;
    const isMultiCharFrame =
      Array.isArray(charactersInFrame) && charactersInFrame.length > 1;
    const plainDialogueText = shot.dialogue?.text
      ? normalizeMultiCharDialogueText(
          stripGeminiInlineTags(shot.dialogue.text),
          isMultiCharFrame,
        )
      : undefined;

    const hasSpeakableDialogue = hasDirectorSpeakableDialogue(shot.dialogue);
    const hasMetadataChars = Array.isArray(blenderMeta?.characters_in_frame);
    const isSpeakerInFrame =
      hasSpeakableDialogue &&
      isDialogueSpeakerVisibleInShot(
        shot,
        sequence,
        hasMetadataChars ? charactersInFrame : undefined,
      );
    const hasOnScreenDialogue = hasSpeakableDialogue && isSpeakerInFrame;
    const hasOffScreenDialogue = hasSpeakableDialogue && !isSpeakerInFrame;
    const shotOutDir = path.join(outDir, "shots", shot.shot_id);

    let preGeneratedVoiceAudioPath: string | undefined;
    let preGeneratedFromVocalBooth = false;
    if (hasOffScreenDialogue && ctx.audioProvider && shot.dialogue) {
      await fs.mkdir(shotOutDir, { recursive: true });
      const speakerChar = sequence.characters.find(
        (c) => c.id === shot.dialogue!.speaker_id,
      );
      const voiceRef = await resolveVoiceRef(
        speakerChar?.voice_ref_wav,
        speakerChar,
        sequence,
        ctx.getVaultDir(sequence.movie_id, sequence),
      );
      const finalSpeechPath = path.join(shotOutDir, "speech.mp3");

      const voVideoModel = ctx.options.videoModel || VideoModel.LTX_2_5;
      const useVoInlineTags =
        effectiveTagMode !== "none" &&
        supportsGeminiInlineDialogueTags(voVideoModel);
      const voDelivery = resolveGeminiDialogueDelivery(shot.dialogue, {
        useInlineTags: useVoInlineTags,
        videoModel: voVideoModel,
      });
      const voDialogueText = normalizeMultiCharDialogueText(
        voDelivery.text,
        false,
      );

      const voTargetDuration = Math.max(
        shot.target_duration_seconds || 4.0,
        computeMinimumDialogueShotDurationSeconds(
          voDialogueText || plainDialogueText || shot.dialogue.text,
          {
            handlePreSec: shot.handle_pre_seconds,
            handlePostSec: shot.handle_post_seconds,
            maxDurationSec: 12.0,
          },
        ),
      );

      const voVideoProvider = !ctx.options.useTts
        ? ctx.videoProvider
        : undefined;
      if (voVideoProvider) {
        try {
          console.log(
            `🎙  [Off-Screen VO] Speaker ${shot.dialogue.speaker_id} in ${shot.shot_id} is off-screen. Generating expressive vocal-booth performance via video model (${voTargetDuration.toFixed(1)}s @ 360p)...`,
          );
          const voPortraitBuf = await getOrCreateVoSpeakerPortrait(ctx, 
            speakerChar,
            sequence,
            styledBuf,
          );
          let voPrompt = buildVocalPerformanceVideoPrompt(
            shot,
            speakerChar,
            voTargetDuration,
            {
              videoModel: voVideoModel,
              useInlineDialogueTags: useVoInlineTags,
            },
          );
          voPrompt = await ctx.promptOptimizer.optimizeVideoPrompt(
            voPrompt,
            voVideoModel,
            {
              aspectRatio: "16:9",
              durationSeconds: voTargetDuration,
              hasStartFrame: true,
              hasMidFrame: false,
              hasEndFrame: false,
              hasDialogue: true,
              isSpeakerInFrame: true,
              speakerId: shot.dialogue.speaker_id,
              dialogueText: voDialogueText,
              dialogueEmotion: shot.dialogue.emotion,
              ...(voDelivery.style ? { dialogueStyle: voDelivery.style } : {}),
              preserveInlineDialogueTags: useVoInlineTags,
              cameraMovement: "static",
              shotType: "MCU",
              fovDegrees: 27,
              cameraSpeedKmh: 0,
            },
          );
          const voFrames = Math.min(Math.round(voTargetDuration * 24), 480);
          if (isLocalComfyVideoModel(voVideoModel)) {
            await ctx.promptOptimizer.unloadIfUsed?.();
          }
          const voBoothVideoUrlOrPath = await voVideoProvider.generateVideo(
            voPortraitBuf,
            voPrompt,
            {
              frames: voFrames,
              lockToStartFrame: true,
              hasDialogue: true,
              durationSeconds: voTargetDuration,
              resolution: "360p",
              outputDir: shotOutDir,
            },
          );
          const cwdResolvedVoPath = path.resolve(voBoothVideoUrlOrPath);
          const voBoothVideoFullPath = path.isAbsolute(voBoothVideoUrlOrPath)
            ? voBoothVideoUrlOrPath
            : fsSync.existsSync(cwdResolvedVoPath) ||
                voBoothVideoUrlOrPath.startsWith("output/")
              ? cwdResolvedVoPath
              : path.resolve(outDir, voBoothVideoUrlOrPath);
          const voHasAudio = await ctx.hasAudioStream(voBoothVideoFullPath);
          if (voHasAudio) {
            console.log(
              `🎙  [Off-Screen VO] Running Chatterbox voice conversion on vocal-booth performance for ${shot.dialogue.speaker_id}...`,
            );
            await ctx.promptOptimizer.unloadIfUsed?.();
            const convertedVoPath = await ctx.audioProvider.convertVoice(
              voBoothVideoFullPath,
              voiceRef,
            );
            await fs.copyFile(convertedVoPath, finalSpeechPath);
            preGeneratedVoiceAudioPath = finalSpeechPath;
            preGeneratedFromVocalBooth = true;
          } else {
            console.warn(
              `⚠️ [Off-Screen VO] Vocal-booth video (${voBoothVideoFullPath}) had no audio stream. Falling back to TTS + audio VC...`,
            );
          }
          // Discard the temporary vocal-booth video after extracting its audio
          try {
            await fs.unlink(voBoothVideoFullPath);
          } catch {
            // ignore cleanup errors
          }
        } catch (voErr) {
          console.warn(
            `⚠️ [Off-Screen VO] Vocal-booth video pass failed (${(voErr as Error).message}). Falling back to TTS + audio VC...`,
          );
        }
      }

      if (!preGeneratedVoiceAudioPath) {
        console.log(
          `🎙  [Off-Screen VO] Synthesizing fallback TTS voice-over audio for ${shot.dialogue.speaker_id} in ${shot.shot_id}...`,
        );
        const rawTtsPath = path.join(shotOutDir, "speech_tts_raw.mp3");
        try {
          if (ctx.audioProvider.generateTTS) {
            const ttsBuf = await ctx.audioProvider.generateTTS(
              shot.dialogue.text,
              voiceRef,
            );
            await fs.writeFile(rawTtsPath, ttsBuf);
          } else {
            const generatedSpeechPath =
              await ctx.audioProvider.generateSpeech(
                shot.dialogue.text,
                voiceRef,
              );
            await fs.copyFile(generatedSpeechPath, rawTtsPath);
          }
        } catch {
          const generatedSpeechPath = await ctx.audioProvider.generateSpeech(
            shot.dialogue.text,
            voiceRef,
          );
          await fs.copyFile(generatedSpeechPath, rawTtsPath);
        }

        if (
          !ctx.options.useTts &&
          ctx.audioProvider.convertAudioVoice &&
          voiceRef
        ) {
          try {
            await ctx.promptOptimizer.unloadIfUsed?.();
            const vcPath = await ctx.audioProvider.convertAudioVoice(
              rawTtsPath,
              voiceRef,
            );
            await fs.copyFile(vcPath, finalSpeechPath);
          } catch (vcErr) {
            console.warn(
              `⚠️ [Off-Screen VO] Audio voice conversion failed (${(vcErr as Error).message}). Using raw TTS track.`,
            );
            await fs.copyFile(rawTtsPath, finalSpeechPath);
          }
        } else {
          await fs.copyFile(rawTtsPath, finalSpeechPath);
        }
        preGeneratedVoiceAudioPath = finalSpeechPath;
      }

      const ttsDurSec = await ctx.shotAssembler.getAudioDurationSeconds(
        preGeneratedVoiceAudioPath,
      );
      if (ttsDurSec > 0) {
        const minOffScreenDur = preGeneratedFromVocalBooth
          ? Math.min(12.0, Math.max(4.0, Math.ceil(ttsDurSec * 2) / 2))
          : (() => {
              const preHandle =
                typeof shot.audio?.dialogue_timing?.start_offset_s ===
                "number"
                  ? shot.audio.dialogue_timing.start_offset_s
                  : typeof shot.handle_pre_seconds === "number"
                    ? shot.handle_pre_seconds
                    : 0.25;
              const postHandle =
                typeof shot.handle_post_seconds === "number"
                  ? shot.handle_post_seconds
                  : 0.35;
              return Math.min(
                12.0,
                Math.max(
                  4.0,
                  Math.ceil((ttsDurSec + preHandle + postHandle) * 2) / 2,
                ),
              );
            })();
        if (
          !shot.target_duration_seconds ||
          shot.target_duration_seconds < minOffScreenDur
        ) {
          console.log(
            `  ⏱️ [Off-Screen DurationGuard] Shot ${shot.shot_id}: matching target_duration_seconds (${shot.target_duration_seconds ?? 3.0}s -> ${minOffScreenDur.toFixed(1)}s) to pre-generated VO audio (${ttsDurSec.toFixed(2)}s).`,
          );
          shot.target_duration_seconds = minOffScreenDur;
        }
      }
    }

    const hasCharacterMovement =
      !isStatic ||
      Boolean(styledMidBuf || styledEndBuf) ||
      Boolean(shot.end_beat && shot.end_beat !== shot.beat) ||
      Object.values(filteredPostures || {}).some((p) =>
        /\b(->|transitions?\s+to|walks?|walking|paces?|pacing|rises?|rising|steps?\s+forward|approaches?|exits?)\b/i.test(
          String(p),
        ),
      );
    const useSilentModel =
      !hasOnScreenDialogue &&
      !hasCharacterMovement &&
      Boolean(ctx.options.silentVideoModel || ctx.silentVideoProvider);
    const activeVideoModel = useSilentModel
      ? ctx.options.silentVideoModel || VideoModel.LTX_2_5
      : ctx.options.videoModel;
    const activeVideoProvider = useSilentModel
      ? ctx.getOrCreateSilentVideoProvider(activeVideoModel!)
      : ctx.videoProvider;

    const useShotInlineTags =
      hasOnScreenDialogue &&
      effectiveTagMode !== "none" &&
      supportsGeminiInlineDialogueTags(activeVideoModel);
    const shotDelivery = hasOnScreenDialogue
      ? resolveGeminiDialogueDelivery(shot.dialogue, {
          useInlineTags: useShotInlineTags,
          videoModel: activeVideoModel,
        })
      : { text: "", style: "", hasInlineTags: false };
    const effectiveDialogueText = hasOnScreenDialogue
      ? normalizeMultiCharDialogueText(shotDelivery.text, isMultiCharFrame)
      : plainDialogueText;

    const useMidFrame =
      !isStatic &&
      Boolean(styledMidBuf && styledEndBuf) &&
      supportsThreeFrameVideo(activeVideoModel);
    if (
      useMidFrame &&
      (!shot.target_duration_seconds || shot.target_duration_seconds < 6.0)
    ) {
      shot.target_duration_seconds = 6.0;
    }
    const durationGuardText = hasOnScreenDialogue
      ? effectiveDialogueText
      : plainDialogueText;
    if (
      (hasOnScreenDialogue ||
        (hasOffScreenDialogue && !preGeneratedVoiceAudioPath)) &&
      durationGuardText
    ) {
      const minDialogueDur = computeMinimumDialogueShotDurationSeconds(
        durationGuardText,
        {
          handlePreSec: shot.handle_pre_seconds,
          handlePostSec: shot.handle_post_seconds,
          maxDurationSec: 10.0,
        },
      );
      if (
        !shot.target_duration_seconds ||
        shot.target_duration_seconds < minDialogueDur
      ) {
        console.log(
          `  ⏱️ [DurationGuard] Shot ${shot.shot_id}: expanding target_duration_seconds from ${shot.target_duration_seconds ?? 3.0}s to ${minDialogueDur.toFixed(1)}s to prevent dialogue cutoff.`,
        );
        shot.target_duration_seconds = minDialogueDur;
      }
    }

    let motionPrompt = buildDirectorVideoPrompt(shot, scene, sequence, {
      videoModel: activeVideoModel,
      useInlineDialogueTags: useShotInlineTags,
      hasMidFrame: useMidFrame,
      hasEndFrame: !!styledEndBuf,
      charactersInFrame,
      midCharactersInFrame: useMidFrame ? midCharactersInFrame : undefined,
      endCharactersInFrame,
      lensMm: effectiveLensMm,
      propsInFrame: blenderMeta?.props_in_frame,
      cameraBackdrop: blenderMeta?.camera_backdrop,
      offscreenCharacterDirections: blenderMeta?.offscreen_character_directions,
    });
    motionPrompt = await ctx.promptOptimizer.optimizeVideoPrompt(
      motionPrompt,
      activeVideoModel || VideoModel.LTX_2_3,
      {
        aspectRatio: "16:9",
        durationSeconds: shot.target_duration_seconds,
        hasStartFrame: true,
        hasMidFrame: useMidFrame,
        hasEndFrame: !!styledEndBuf,
        hasDialogue: hasOnScreenDialogue,
        isSpeakerInFrame,
        speakerId: hasOnScreenDialogue
          ? shot.dialogue?.speaker_id
          : undefined,
        dialogueText: hasOnScreenDialogue ? effectiveDialogueText : undefined,
        dialogueEmotion: hasOnScreenDialogue
          ? shot.dialogue?.emotion
          : undefined,
        ...(hasOnScreenDialogue && shotDelivery.style
          ? { dialogueStyle: shotDelivery.style }
          : {}),
        ...(hasOnScreenDialogue
          ? { preserveInlineDialogueTags: useShotInlineTags }
          : {}),
        cameraMovement: shot.camera_movement,
        shotType: shot.shot_type,
        fovDegrees: fovDeg,
        cameraSpeedKmh: speedInfo.speedKmh,
        characterPostures: filteredPostures,
        cameraBackdrop: blenderMeta?.camera_backdrop,
        propsInFrame: blenderMeta?.props_in_frame,
        lookDirection: shot.look_direction,
        ...(cinematographyLock ? { cinematographyLock } : {}),
        charactersInFrame,
        midCharactersInFrame: useMidFrame ? midCharactersInFrame : undefined,
        endCharactersInFrame,
        interactingCharacters: qaInteractingChars,
      },
    );

    const modelTag = useSilentModel
      ? ` [${activeVideoModel} (silent/cutaway)]`
      : activeVideoModel
        ? ` [${activeVideoModel}]`
        : "";
    console.log(
      `\n🎬 Generating motion for shot ${shot.shot_id}${modelTag}...`,
    );
    console.log(`📜 Motion Prompt:\n${motionPrompt}`);

    const useOmniPreviz =
      Boolean(activeVideoModel && isGeminiOmniModel(activeVideoModel)) &&
      Boolean(
        options?.previzVideo ||
          ctx.options.exportPrevizVideo ||
          manifestShot.previz_video_path,
      );
    const resolvedPrevizPath =
      useOmniPreviz && manifestShot.previz_video_path
        ? path.isAbsolute(manifestShot.previz_video_path)
          ? manifestShot.previz_video_path
          : path.resolve(outDir, manifestShot.previz_video_path)
        : undefined;
    const previzVideoPath =
      resolvedPrevizPath && fsSync.existsSync(resolvedPrevizPath)
        ? resolvedPrevizPath
        : undefined;

    try {
      let rawVideoUrlOrPath: string;
      if (activeVideoProvider) {
        const frames = Math.min(
          Math.round(shot.target_duration_seconds * 24),
          480,
        );
        if (isLocalComfyVideoModel(activeVideoModel)) {
          await ctx.promptOptimizer.unloadIfUsed?.();
        }
        rawVideoUrlOrPath = await activeVideoProvider.generateVideo(
          styledBuf,
          motionPrompt,
          {
            frames,
            middleFrame: useMidFrame ? styledMidBuf : undefined,
            lastFrame: styledEndBuf,
            lockToStartFrame: isStatic && !styledEndBuf,
            hasDialogue: hasOnScreenDialogue,
            durationSeconds: shot.target_duration_seconds,
            outputDir: shotOutDir,
            ...(previzVideoPath ? { previzVideoPath } : {}),
          },
        );

        if (ctx.options.qaEnabled !== false) {
          const qaFrames = await ctx.extractVideoMidFrames(
            rawVideoUrlOrPath,
            shot.target_duration_seconds || 3.0,
            shotOutDir,
          );
          if (qaFrames.length > 0) {
            const resolvedQaProvider: QaProviderChoice =
              ctx.options.qaProvider ||
              (process.env.QA_PROVIDER as QaProviderChoice | undefined) ||
              (apiKey ? "gemini" : "ollama");
            const resolvedQaModel =
              ctx.options.qaModel ||
              (resolvedQaProvider === "comfyui"
                ? process.env.COMFY_VISION_MODEL || DEFAULT_COMFY_VISION_MODEL
                : resolvedQaProvider === "ollama"
                  ? process.env.OLLAMA_VISION_MODEL || "qwen4:35b-a3b-q4_K_M"
                  : process.env.GEMINI_MODEL || "gemini-helium");
            const qaGate = new VisualQAGate({
              provider: resolvedQaProvider,
              apiKey,
              model: resolvedQaModel,
              useDecisionGate: ctx.options.qaDecisionGate,
              decisionProvider: ctx.options.decisionProvider,
              decisionProviderType: ctx.options.decisionProviderType,
              decisionModel: ctx.options.decisionModel,
              comfyUrl:
                ctx.options.comfyUrl ||
                process.env.COMFYUI_URL ||
                process.env.COMFY_URL,
              comfyOutputPath: process.env.COMFYUI_OUTPUT_PATH,
              onBeforeComfyCall: ctx.isOllamaFastLlm
                ? () =>
                    ctx.promptOptimizer.unloadIfUsed?.() ?? Promise.resolve()
                : undefined,
            });
            const expectedQaChars = charactersInFrame.map((c: any) => ({
              id: String(c.character_id || ""),
              screenSide: c.screen_side,
              posture: c.posture,
            }));
            const movingCharacterIds = expectedQaChars
              .filter((c: { id: string; posture?: string }) => {
                const p = String(
                  filteredPostures?.[c.id] || c.posture || "",
                ).toLowerCase();
                return /\b(->|transitions?\s+to|walks?|walking|paces?|pacing|rises?|rising)\b/.test(
                  p,
                );
              })
              .map((c: { id: string }) => c.id)
              .filter(Boolean);
            const stationaryCharacterIds = expectedQaChars
              .filter((c: { id: string; posture?: string }) => {
                const p = String(
                  filteredPostures?.[c.id] || c.posture || "",
                ).toLowerCase();
                if (
                  /\b(->|transitions?\s+to|walks?|walking|paces?|pacing|rises?|rising)\b/.test(
                    p,
                  )
                ) {
                  return false;
                }
                if (!styledEndBuf || movingCharacterIds.length > 0)
                  return true;
                return /\b(sit|seated|sitting)\b/.test(p);
              })
              .map((c: { id: string }) => c.id)
              .filter(Boolean);
            const attempt1VideoUrlOrPath = rawVideoUrlOrPath;
            try {
            let videoQaReport: Awaited<ReturnType<VisualQAGate["inspectVideoClipFrames"]>>;
            const isFsMocked =
              typeof (fs.writeFile as unknown as { mock?: unknown })?.mock === "object" ||
              typeof (fsSync.existsSync as unknown as { mock?: unknown })?.mock === "object";
            const runSignalPreGate =
              !isFsMocked &&
              (options?.videoSignalQa ?? ctx.options.videoSignalQa) !== false &&
              fsSync.existsSync(rawVideoUrlOrPath);
            const signalQa = runSignalPreGate
              ? await analyzeClipSignalQa(rawVideoUrlOrPath, {
                  isStaticHold: isStatic && !styledEndBuf,
                }).catch(() => null)
              : null;
            if (signalQa) {
              await writeJsonAtomic(
                path.join(shotOutDir, "signal_qa.json"),
                signalQa,
              ).catch(() => {});
            }
            if (signalQa?.hardPreGateFailed) {
              console.warn(
                `  ⚠️ [SignalQA Pre-Gate] Shot ${shot.shot_id} failed deterministic signal checks (skipping VLM call): ${signalQa.defects.join("; ")}`,
              );
              videoQaReport = {
                passed: false,
                noFourthWallBreak: true,
                silentListenerMouthClosed: true,
                noDuplicateHumans: true,
                noSubtitlesOrTextOverlays: true,
                stationaryPostureAndPositionPreserved: true,
                defects: signalQa.defects,
                repairPromptDelta:
                  "Ensure continuous, well-exposed, flicker-free motion matching Frame 1 without black dropouts, pops, or frozen frames.",
                score: 0,
                confidence: 1.0,
              };
            } else {
              videoQaReport = await qaGate.inspectVideoClipFrames(
                qaFrames,
                {
                  shotId: shot.shot_id,
                  shotType: shot.shot_type,
                  expectedLookDirection: shot.look_direction,
                  speakerId: hasOnScreenDialogue
                    ? shot.dialogue?.speaker_id
                    : undefined,
                  hasDialogue: hasOnScreenDialogue,
                  expectedCharacters: expectedQaChars,
                  startFrameImage: styledBuf,
                  endFrameImage: styledEndBuf,
                  stationaryCharacterIds,
                  movingCharacterIds,
                  interactingCharacters: qaInteractingChars,
                },
              );
            }
            const attempt1QaReport = videoQaReport;

            if (!videoQaReport.passed) {
              const isSingleCharCloseCoverage =
                expectedQaChars.length === 1 &&
                ["CU", "MCU", "MS", "ECU"].includes(
                  String(shot.shot_type || "").toUpperCase(),
                );
              const maxQaRetries =
                !videoQaReport.noFourthWallBreak && isSingleCharCloseCoverage
                  ? 2
                  : 1;

              let bestVideoUrlOrPath = attempt1VideoUrlOrPath;
              let bestQaReport = attempt1QaReport;
              const overlayDefectRe =
                /\b(superimposed|overlay|split[- ]screen|cross[- ]dissolve|picture[- ]in[- ]picture|interrupting\s+unified\s+shot\s+scale)\b/i;
              const isStructuralClean = (report: typeof videoQaReport) =>
                report.stationaryPostureAndPositionPreserved !== false &&
                report.noDuplicateHumans &&
                report.noSubtitlesOrTextOverlays !== false &&
                !report.defects.some((d) => overlayDefectRe.test(d));

              for (let retryIdx = 1; retryIdx <= maxQaRetries; retryIdx++) {
                const currentFailed = videoQaReport;
                let rawRepairNote =
                  currentFailed.repairPromptDelta ||
                  currentFailed.defects.join(" ") ||
                  "Maintain strict off-axis eyeline toward conversation partner and keep silent listener mouths closed.";
                if (
                  !currentFailed.noFourthWallBreak &&
                  expectedQaChars.length === 1
                ) {
                  const gazeDir =
                    shot.look_direction === "frame_left" ||
                    shot.look_direction === "frame_right"
                      ? shot.look_direction.replace(/_/g, " ")
                      : "their off-camera conversation partner";
                  rawRepairNote = `${rawRepairNote.trim()} Keep ${expectedQaChars[0].id}'s head, nose, and eye gaze angled ~25 degrees off-axis toward ${gazeDir} throughout every frame.`;
                }
                // Strip negative-keyword phrasing ("subtitles", "captions", "text overlays", or human/limb words on 0-char shots)
                // that triggers positive-prompt contamination on CFG=1 distilled video models (such as LTX 2.5).
                const repairNote =
                  expectedQaChars.length === 0 && !qaInteractingChars
                    ? "Maintain an unoccupied, stationary tabletop still-life composition matching Frame 1 across the entire 16:9 frame with all surfaces and equipment completely undisturbed."
                    : /\b(subtitles?|captions?|text\s+overlays?|burned-in\s+text|typography)\b/i.test(
                          rawRepairNote,
                        )
                      ? "Maintain an unobstructed, clean 35mm theatrical film frame across the entire lower third of the image."
                      : rawRepairNote;
                console.warn(
                  `  ⚠️ [VideoQAGate] Shot ${shot.shot_id} failed video mid-frame QA (score=${currentFailed.score}): ${currentFailed.defects.join("; ")}. Retrying (${retryIdx}/${maxQaRetries}) with repair delta...`,
                );
                const repairedMotionPrompt = `${motionPrompt}\n\n[VIDEO QA REPAIR LOCK]\n${repairNote}`;
                if (isLocalComfyVideoModel(activeVideoModel)) {
                  await qaGate.unloadIfUsed();
                }
                const retryVideoUrlOrPath =
                  await activeVideoProvider.generateVideo(
                    styledBuf,
                    repairedMotionPrompt,
                    {
                      frames,
                      middleFrame: useMidFrame ? styledMidBuf : undefined,
                      lastFrame: styledEndBuf,
                      lockToStartFrame: isStatic && !styledEndBuf,
                      hasDialogue: hasOnScreenDialogue,
                      durationSeconds: shot.target_duration_seconds,
                      outputDir: shotOutDir,
                    },
                  );
                const retryFrames = await ctx.extractVideoMidFrames(
                  retryVideoUrlOrPath,
                  shot.target_duration_seconds || 3.0,
                  shotOutDir,
                );
                if (retryFrames.length === 0) {
                  rawVideoUrlOrPath = retryVideoUrlOrPath;
                  bestVideoUrlOrPath = retryVideoUrlOrPath;
                  break;
                }
                const retryQaReport = await qaGate.inspectVideoClipFrames(
                  retryFrames,
                  {
                    shotId: shot.shot_id,
                    shotType: shot.shot_type,
                    expectedLookDirection: shot.look_direction,
                    speakerId: hasOnScreenDialogue
                      ? shot.dialogue?.speaker_id
                      : undefined,
                    hasDialogue: hasOnScreenDialogue,
                    expectedCharacters: expectedQaChars,
                    startFrameImage: styledBuf,
                    endFrameImage: styledEndBuf,
                    stationaryCharacterIds,
                    movingCharacterIds,
                    interactingCharacters: qaInteractingChars,
                  },
                );

                if (retryQaReport.passed) {
                  rawVideoUrlOrPath = retryVideoUrlOrPath;
                  videoQaReport = retryQaReport;
                  bestVideoUrlOrPath = retryVideoUrlOrPath;
                  bestQaReport = retryQaReport;
                  break;
                }

                if (
                  isStructuralClean(bestQaReport) &&
                  !isStructuralClean(retryQaReport)
                ) {
                  console.warn(
                    `  ⚠️ [VideoQAGate] Shot ${shot.shot_id} retry introduced a structural regression (${retryQaReport.defects.join("; ")}). Reverting to best prior video.`,
                  );
                  rawVideoUrlOrPath = bestVideoUrlOrPath;
                  videoQaReport = bestQaReport;
                } else {
                  const bestScore = bestQaReport.score ?? 0;
                  const retryScore = retryQaReport.score ?? 0;
                  const shouldAdoptRetry =
                    (!isStructuralClean(bestQaReport) &&
                      isStructuralClean(retryQaReport)) ||
                    retryQaReport.defects.length <
                      bestQaReport.defects.length ||
                    retryScore >= bestScore ||
                    bestQaReport === attempt1QaReport;
                  if (shouldAdoptRetry) {
                    bestVideoUrlOrPath = retryVideoUrlOrPath;
                    bestQaReport = retryQaReport;
                  }
                  rawVideoUrlOrPath = bestVideoUrlOrPath;
                  videoQaReport = bestQaReport;
                }
              }
            }

            try {
              await fs.mkdir(shotOutDir, { recursive: true });
              await fs.writeFile(
                path.join(shotOutDir, "video_qa_report.json"),
                JSON.stringify(videoQaReport, null, 2),
              );
            } catch {
              // ignore QA report write error
            }
            } finally {
              if (
                isLocalComfyVideoModel(activeVideoModel) ||
                (!ctx.options.useTts && ctx.options.useVc !== false)
              ) {
                await qaGate.unloadIfUsed();
              }
            }
          }
        }
      } else {
        const motion = new Motion(apiKey, ctx.promptOptimizer);
        rawVideoUrlOrPath = await motion.generateMotion(
          styledBuf,
          shot,
          scene,
          sequence,
        );
      }

      // Apply Video Upscaling if configured for per-shot stage
      if (
        upscaleStage !== "final" &&
        videoUpscaler &&
        videoUpscaleFactor &&
        videoUpscaleFactor > 1
      ) {
        const label =
          videoUpscaleEngine === "relayvsr"
            ? "RelayVSR x4"
            : `${videoUpscaleFactor}x via ComfyUI RTX Video Super Resolution`;
        console.log(
          `\n🔍 Upscaling video for shot ${shot.shot_id} (${label})...`,
        );
        try {
          rawVideoUrlOrPath =
            videoUpscaleEngine === "relayvsr"
              ? await videoUpscaler.upscaleVideo(
                  rawVideoUrlOrPath,
                  videoUpscaleFactor,
                  { upscaler: "relayvsr" },
                )
              : await videoUpscaler.upscaleVideo(
                  rawVideoUrlOrPath,
                  videoUpscaleFactor,
                );
        } catch (upscaleErr) {
          console.error(
            `⚠️ Video upscaling failed for shot ${shot.shot_id}: ${(upscaleErr as Error).message}. Proceeding with base resolution video.`,
          );
        }
      }

      manifestShot.video_path = path.relative(outDir, rawVideoUrlOrPath);

      const videoFullPath = path.isAbsolute(rawVideoUrlOrPath)
        ? rawVideoUrlOrPath
        : path.resolve(outDir, manifestShot.video_path);

      // Dialogue audio handling (pre-generated TTS+VC for off-screen VO; Voice Conversion if on-screen audio stream is in video, else TTS)
      let voiceAudioPath: string | undefined = undefined;
      let usedVoiceConversion = false;
      let whisperWords: Awaited<
        ReturnType<ShotAssembler["detectWhisperWordTimestamps"]>
      > = null;
      if (hasOffScreenDialogue && preGeneratedVoiceAudioPath) {
        voiceAudioPath = preGeneratedVoiceAudioPath;
        usedVoiceConversion = preGeneratedFromVocalBooth;
      } else if (hasOnScreenDialogue && ctx.audioProvider && shot.dialogue) {
        const char = sequence.characters.find(
          (c) => c.id === shot.dialogue!.speaker_id,
        );
        const voiceRef = await resolveVoiceRef(
          char?.voice_ref_wav,
          char,
          sequence,
          ctx.getVaultDir(sequence.movie_id, sequence),
        );
        const videoHasAudio = await ctx.hasAudioStream(videoFullPath);

        if (videoHasAudio && !ctx.options.useTts) {
          if (ctx.options.autoTrim !== false) {
            whisperWords =
              await ctx.shotAssembler.detectWhisperWordTimestamps(
                videoFullPath,
                shotOutDir,
              );
          }
          console.log(
            `🎙  Found audio stream in video. Running voice conversion (Chatterbox)...`,
          );
          try {
            await ctx.promptOptimizer.unloadIfUsed?.();
            const convertedAudioPath = await ctx.audioProvider.convertVoice(
              videoFullPath,
              voiceRef,
            );
            voiceAudioPath = path.join(shotOutDir, "speech.mp3");
            await fs.copyFile(convertedAudioPath, voiceAudioPath);
            usedVoiceConversion = true;
          } catch (e) {
            console.warn(
              `⚠️ Voice conversion failed (${(e as Error).message}). Falling back to TTS...`,
            );
            try {
              const ttsBuf = await ctx.audioProvider.generateTTS(
                shot.dialogue.text,
                voiceRef,
              );
              voiceAudioPath = path.join(shotOutDir, "speech.mp3");
              await fs.writeFile(voiceAudioPath, ttsBuf);
            } catch {
              const generatedSpeechPath =
                await ctx.audioProvider.generateSpeech(
                  shot.dialogue.text,
                  voiceRef,
                );
              voiceAudioPath = path.join(shotOutDir, "speech.mp3");
              await fs.copyFile(generatedSpeechPath, voiceAudioPath);
            }
          }
        } else {
          console.log(`🎙  Generating speech via TTS...`);
          try {
            const ttsBuf = await ctx.audioProvider.generateTTS(
              shot.dialogue.text,
              voiceRef,
            );
            voiceAudioPath = path.join(shotOutDir, "speech.mp3");
            await fs.writeFile(voiceAudioPath, ttsBuf);
          } catch {
            const generatedSpeechPath =
              await ctx.audioProvider.generateSpeech(
                shot.dialogue.text,
                voiceRef,
              );
            voiceAudioPath = path.join(shotOutDir, "speech.mp3");
            await fs.copyFile(generatedSpeechPath, voiceAudioPath);
          }
        }
      }

      // Audio-driven auto-trimming on on-screen voice-converted takes (trims silent leading/trailing dead air & repeated tails)
      // Skip video trimming on off-screen VO shots so the silent visual reaction/prop clip is never cut short.
      let trimStartSec: number | undefined;
      let trimEndSec: number | undefined;
      if (
        usedVoiceConversion &&
        !hasOffScreenDialogue &&
        voiceAudioPath &&
        ctx.options.autoTrim !== false
      ) {
        const rawBounds =
          await ctx.shotAssembler.detectSpeechBounds(voiceAudioPath);
        const bounds = rawBounds
          ? trimRepeatedSpeechTail(
              rawBounds,
              shot.dialogue?.text,
              whisperWords,
            )
          : null;
        if (bounds) {
          const autoTrim = computeDialogueAutoTrimWindow(bounds);
          trimStartSec = autoTrim.trimStartSec;
          trimEndSec = autoTrim.trimEndSec;
          if (trimStartSec !== undefined || trimEndSec !== undefined) {
            console.log(
              `  ✂️ Auto-trimming dialogue take ${shot.shot_id}: speech=[${bounds.speechStartSec.toFixed(2)}s..${bounds.speechEndSec.toFixed(2)}s] of ${bounds.totalDurationSec.toFixed(2)}s -> trim=[${(trimStartSec ?? 0).toFixed(2)}s..${(trimEndSec ?? bounds.totalDurationSec).toFixed(2)}s]`,
            );
          }
        }
      }

      // Final shot assembly (video + audio)
      // Do not pass durationSeconds for generated video clips to avoid truncating full take.
      // Do not apply dialogueOffsetSec when voiceAudioPath was produced by Voice Conversion,
      // because convertVoice extracts the full video audio stream starting at t=0.0s (already aligned with lip movement).
      const finalShotVideoPath = path.join(shotOutDir, "final_shot.mp4");
      const dialogueOffset = usedVoiceConversion
        ? 0
        : (shot.audio?.dialogue_timing?.start_offset_s ??
          shot.handle_pre_seconds ??
          0);
      const speakerCharForFilter = shot.dialogue?.speaker_id
        ? sequence.characters.find((c) => c.id === shot.dialogue!.speaker_id)
        : undefined;
      const voiceFilter = hasOffScreenDialogue
        ? resolveOffScreenVoiceFilter(
            shot,
            scene,
            sequence,
            speakerCharForFilter,
          )
        : undefined;
      const ambientAudioPath = manifestShot.ambient_audio_path
        ? path.join(outDir, manifestShot.ambient_audio_path)
        : undefined;
      const shouldLevelDialogue =
        (options?.levelDialogue ?? ctx.options.levelDialogue) !== false;
      const voiceLevel = await resolveVoiceLevelingGain(
        outDir,
        voiceAudioPath,
        null,
        shouldLevelDialogue,
      );
      const deflickerMode: DeflickerMode =
        options?.deflicker ?? ctx.options.deflicker ?? "auto";
      const motionShimmer = await readOrComputeShotShimmer(
        shotOutDir,
        rawVideoUrlOrPath,
        isStatic && !styledEndBuf,
        deflickerMode,
      );
      const deflickerRes = resolveShotDeflickerFilter(
        deflickerMode,
        motionShimmer,
      );
      let videoColorFilter: string | undefined;
      if ((options?.matchShots ?? ctx.options.matchShots) !== false) {
        const sceneFirstShot = scene.shots?.[0];
        const anchorPath =
          sceneFirstShot && sceneFirstShot.shot_id !== shot.shot_id
            ? path.join(outDir, "shots", sceneFirstShot.shot_id, "motion.mp4")
            : undefined;
        if (anchorPath && fsSync.existsSync(anchorPath)) {
          const matchPlans = await planSceneShotColorMatches(
            [
              {
                shotId: sceneFirstShot.shot_id,
                sceneId: scene.scene_id,
                videoPath: anchorPath,
              },
              {
                shotId: shot.shot_id,
                sceneId: scene.scene_id,
                videoPath: rawVideoUrlOrPath,
              },
            ],
            {},
            {
              strength:
                options?.matchShotsStrength ??
                ctx.options.matchShotsStrength ??
                0.75,
            },
          );
          const plan = matchPlans.get(shot.shot_id);
          if (plan?.applied && plan.ffmpegFilter) {
            videoColorFilter = plan.ffmpegFilter;
          }
        }
      }
      await writeJsonAtomic(path.join(shotOutDir, "audio_meta.json"), {
        voiceAudioPath: voiceAudioPath
          ? path.relative(outDir, voiceAudioPath)
          : null,
        usedVoiceConversion,
        dialogueOffset,
        voiceFilter: voiceFilter || null,
        trimStartSec: trimStartSec ?? null,
        trimEndSec: trimEndSec ?? null,
        voiceActiveRmsDbfs: voiceLevel.voiceActiveRmsDbfs ?? null,
        voiceGainDb: voiceLevel.voiceGainDb ?? null,
      });
      await ctx.shotAssembler.assembleShot(rawVideoUrlOrPath, {
        outputPath: finalShotVideoPath,
        voiceAudioPath,
        voiceFilter,
        voiceGainDb: voiceLevel.voiceGainDb,
        normalizeVoiceUnity: shouldLevelDialogue,
        dialogueOffsetSec: dialogueOffset,
        ambientAudioPath,
        skipAmbient: ctx.options.skipAmbient,
        trimStartSec,
        trimEndSec,
        videoDeflicker: deflickerRes.enabled,
        videoColorFilter,
        encodingProfile: "intermediate",
        atomicOutput: true,
      });

      manifestShot.assembled_path = path.relative(outDir, finalShotVideoPath);
      assembledShotPaths.push(finalShotVideoPath);
      assembledShotIds.push(shot.shot_id);
      lastTargetAssembledPath = finalShotVideoPath;

      // Record telemetry in governance ledger if active
      if (ctx.runContext) {
        ctx.runContext.ledger.reconcile({
          run_id: ctx.runContext.runId,
          phase: "motion",
          provider: "video-generator",
          model: (activeVideoModel as string) || "default-video",
          purpose: `motion_${shot.shot_id}`,
          duration_ms: Math.round(
            (shot.target_duration_seconds || 3.0) * 1000,
          ),
        });
      }
    } catch (e) {
      const msg = (e as Error)?.message || String(e);
      failedShots.push({ shot_id: shot.shot_id, error: msg });
      console.error(
        `❌ Failed motion generation for shot ${shot.shot_id}:`,
        e,
      );
    }
  }

  // Save updated manifest & sequence (with expanded TTS durations)
  await persistMotionManifestAndSequence(outDir, manifest, sequence);

  const finalMoviePath = path.join(outDir, "final_movie.mp4");
  if (options?.shotId && options?.assembleMovie === false) {
    const singleShotPath =
      lastTargetAssembledPath || assembledShotPaths[0] || finalMoviePath;
    console.log(
      `✅ Single-shot motion complete for ${options.shotId}: ${singleShotPath} (skipping full-movie assembly because --no-assemble-movie was set)`,
    );
    return {
      finalMoviePath: singleShotPath,
      assembledShots: assembledShotIds,
      failedShots,
      tagMode: effectiveTagMode,
    };
  }

  await concatenateDirectorMovie(
    outDir,
    assembledShotPaths,
    sequence,
    manifest,
    finalMoviePath,
    {
      lensPass,
      finalUpscale: upscaleStage === "final" ? videoUpscaleFactor : undefined,
      videoUpscaler: upscaleStage === "final" ? videoUpscaler : undefined,
      videoUpscalerEngine:
        upscaleStage === "final" ? videoUpscaleEngine : undefined,
      masterAudio: options?.masterAudio ?? ctx.options.masterAudio,
      targetLufs: options?.targetLufs ?? ctx.options.targetLufs,
      ceilingDbtp: options?.ceilingDbtp ?? ctx.options.ceilingDbtp,
    },
  );

  return {
    finalMoviePath,
    assembledShots: assembledShotIds,
    failedShots,
    tagMode: effectiveTagMode,
  };
}

async function persistMotionManifestAndSequence(
  outDir: string,
  manifest: RenderManifest,
  sequence: DirectorSequence,
): Promise<void> {
  const manifestSavePath = path.join(outDir, "render_manifest.json");
  const seqSavePath = path.join(outDir, "director_sequence.json");
  await withFileLock(manifestSavePath, async () => {
    await writeJsonAtomic(manifestSavePath, manifest);
  });
  await withFileLock(seqSavePath, async () => {
    await writeJsonAtomic(seqSavePath, sequence);
  });
}

async function concatenateDirectorMovie(
  outDir: string,
  assembledShotPaths: string[],
  sequence: DirectorSequence,
  manifest: RenderManifest,
  finalMoviePath: string,
  finishingOptions?: {
    lensPass?: LensPassPreset;
    finalUpscale?: number;
    videoUpscaler?: ComfyVideoProvider;
    videoUpscalerEngine?: VideoUpscalerEngine;
    skipMusic?: boolean;
    skipRoomTone?: boolean;
    musicVolume?: number;
    duckMusic?: boolean;
    masterAudio?: boolean;
    targetLufs?: number;
    ceilingDbtp?: number;
    shotAudioMeta?: EdlSoundContext["shotAudioMeta"];
  },
): Promise<void> {
  if (assembledShotPaths.length > 0) {
    const lensPass = finishingOptions?.lensPass ?? "none";
    const engine: VideoUpscalerEngine =
      finishingOptions?.videoUpscalerEngine ?? "rtx";
    const needsFinalUpscale = Boolean(
      finishingOptions?.videoUpscaler &&
        finishingOptions.finalUpscale &&
        finishingOptions.finalUpscale > 1,
    );
    const postUpscaleLensFilter =
      lensPass !== "none" ? buildLensPassFilterChain(lensPass) : null;

    const writeConcatList = async (
      listPath: string,
      paths: string[],
    ): Promise<void> => {
      const content = paths
        .map((p) => `file '${path.resolve(p).replace(/'/g, "'\\''")}'`)
        .join("\n");
      await fs.writeFile(listPath, content);
    };

    const runNormalizedConcat = async (
      listPath: string,
      targetPath: string,
      filter: string | null,
      allowStreamCopy = false,
      sourcePaths?: string[],
    ): Promise<void> => {
      let useStreamCopy = false;
      if (!filter && allowStreamCopy && sourcePaths && sourcePaths.length > 0) {
        const probes = await Promise.all(
          sourcePaths.map((p) => probeMediaStreams(p)),
        );
        const copyCheck = canStreamCopyConcat(probes);
        if (copyCheck.ok) {
          useStreamCopy = true;
        }
      }

      await withAtomicMediaOutput(
        targetPath,
        async (stagedPath) => {
          if (useStreamCopy) {
            await execa("ffmpeg", [
              "-y",
              "-f",
              "concat",
              "-safe",
              "0",
              "-i",
              listPath,
              "-c:v",
              "copy",
              "-c:a",
              "copy",
              "-movflags",
              "+faststart+write_colr",
              stagedPath,
            ]);
            return;
          }

          const args: string[] = [
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            listPath,
          ];
          if (filter) {
            args.push("-filter_complex", filter, "-map", "[vout]", "-map", "0:a?");
          }
          args.push(
            ...buildH264DeliveryArgs("print", { fps: 24 }),
            "-c:a",
            "aac",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-b:a",
            "256k",
            stagedPath,
          );
          await execa("ffmpeg", args);
        },
        { requireVideo: true, requireAudio: true },
      );
    };

    const concatListPath = path.join(outDir, "concat_list_final.txt");
    await writeConcatList(concatListPath, assembledShotPaths);

    let handledBatchedRelayVsr = false;
    if (
      needsFinalUpscale &&
      engine === "relayvsr" &&
      finishingOptions?.videoUpscaler &&
      finishingOptions.finalUpscale &&
      assembledShotPaths.length > 1
    ) {
      const probed = await Promise.all(
        assembledShotPaths.map(async (p) => {
          const meta = await probeVideoMetadata(p);
          return {
            path: p,
            durationSec: meta?.durationSec ?? 5,
            ok: meta !== null,
          };
        }),
      );
      const anyProbed = probed.some((item) => item.ok);
      if (anyProbed) {
        const batches = packDurationBatches(probed, RELAYVSR_BATCH_TARGET_SEC);
        if (batches.length > 1) {
          handledBatchedRelayVsr = true;
          const tmpSuffix = `${Date.now()}_${Math.random().toString(36).substring(2, 7)}`;
          const batchTempDir = path.join(
            os.tmpdir(),
            `relayvsr_batches_${tmpSuffix}`,
          );
          try {
            await fs.mkdir(batchTempDir, { recursive: true });
            console.log(
              `  🔍 Upscaling final cut in ${batches.length} shot-boundary batch(es) (RelayVSR x4 via ComfyUI)...`,
            );
            const upscaledBatchPaths: string[] = [];
            for (let i = 0; i < batches.length; i++) {
              const batchListPath = path.join(
                batchTempDir,
                `batch_${String(i).padStart(3, "0")}_list.txt`,
              );
              const batchInputPath = path.join(
                batchTempDir,
                `batch_${String(i).padStart(3, "0")}.mp4`,
              );
              await writeConcatList(
                batchListPath,
                batches[i].map((b) => b.path),
              );
              await runNormalizedConcat(batchListPath, batchInputPath, null);
              const upscaledBatchPath =
                await finishingOptions.videoUpscaler.upscaleVideo(
                  batchInputPath,
                  finishingOptions.finalUpscale,
                  { upscaler: "relayvsr" },
                );
              upscaledBatchPaths.push(upscaledBatchPath);
            }

            const upscaledListPath = path.join(
              batchTempDir,
              "upscaled_batches_list.txt",
            );
            await writeConcatList(upscaledListPath, upscaledBatchPaths);
            if (postUpscaleLensFilter) {
              await execa("ffmpeg", [
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                upscaledListPath,
                "-filter_complex",
                postUpscaleLensFilter,
                "-map",
                "[vout]",
                "-map",
                "0:a?",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-r",
                "24",
                "-c:a",
                "copy",
                finalMoviePath,
              ]);
            } else {
              await execa("ffmpeg", [
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                upscaledListPath,
                "-c:v",
                "copy",
                "-c:a",
                "copy",
                "-movflags",
                "+faststart",
                finalMoviePath,
              ]);
            }
          } catch (upscaleErr) {
            console.warn(
              `  ⚠️ Final-cut RelayVSR upscaling failed: ${(upscaleErr as Error).message}. Proceeding with base resolution cut.`,
            );
            await runNormalizedConcat(
              concatListPath,
              finalMoviePath,
              postUpscaleLensFilter,
            );
          } finally {
            await fs
              .rm(batchTempDir, { recursive: true, force: true })
              .catch(() => {});
          }
        }
      }
    }

    if (!handledBatchedRelayVsr) {
      const baseConcatPath = needsFinalUpscale
        ? path.join(outDir, "final_movie_pre_finish.mp4")
        : finalMoviePath;

      const lensFilter = !needsFinalUpscale ? postUpscaleLensFilter : null;
      await runNormalizedConcat(
        concatListPath,
        baseConcatPath,
        lensFilter,
        !needsFinalUpscale && !lensFilter,
        assembledShotPaths,
      );

      if (
        needsFinalUpscale &&
        finishingOptions?.videoUpscaler &&
        finishingOptions.finalUpscale
      ) {
        const label =
          engine === "relayvsr"
            ? "RelayVSR x4"
            : `${finishingOptions.finalUpscale}x via ComfyUI RTX VSR`;
        console.log(`  🔍 Upscaling final cut (${label})...`);
        let upscaledCutPath = baseConcatPath;
        try {
          upscaledCutPath =
            engine === "relayvsr"
              ? await finishingOptions.videoUpscaler.upscaleVideo(
                  baseConcatPath,
                  finishingOptions.finalUpscale,
                  { upscaler: "relayvsr" },
                )
              : await finishingOptions.videoUpscaler.upscaleVideo(
                  baseConcatPath,
                  finishingOptions.finalUpscale,
                );
        } catch (upscaleErr) {
          console.warn(
            `  ⚠️ Final-cut upscaling failed: ${(upscaleErr as Error).message}. Proceeding with base resolution cut.`,
          );
        }

        if (postUpscaleLensFilter) {
          await withAtomicMediaOutput(
            finalMoviePath,
            async (stagedPath) => {
              await execa("ffmpeg", [
                "-y",
                "-i",
                upscaledCutPath,
                "-filter_complex",
                postUpscaleLensFilter,
                "-map",
                "[vout]",
                "-map",
                "0:a?",
                ...buildH264DeliveryArgs("print", { fps: 24 }),
                "-c:a",
                "copy",
                stagedPath,
              ]);
            },
            { requireVideo: true },
          );
        } else if (path.resolve(upscaledCutPath) !== path.resolve(finalMoviePath)) {
          await fs.copyFile(upscaledCutPath, finalMoviePath);
        }
      }
    }

    console.log(
      `✅ Final movie assembly complete: ${finalMoviePath}${lensPass !== "none" ? ` (lens-pass=${lensPass})` : ""}`,
    );

    const soundManifest = await loadSoundManifest(outDir);
    if (
      soundManifest &&
      !(finishingOptions?.skipMusic && finishingOptions?.skipRoomTone)
    ) {
      const shotToScene = new Map<string, string>();
      for (const sc of sequence.scenes || []) {
        for (const sh of sc.shots || []) {
          shotToScene.set(sh.shot_id, sc.scene_id);
        }
      }
      const spanItems: Array<{ sceneId: string; durationSec: number }> = [];
      for (const shotPath of assembledShotPaths) {
        const shotId = path.basename(path.dirname(shotPath));
        const sceneId = shotToScene.get(shotId);
        if (!sceneId) continue;
        const meta = await probeVideoMetadata(shotPath);
        const shotObj = sequence.scenes
          .find((sc) => sc.scene_id === sceneId)
          ?.shots.find((sh) => sh.shot_id === shotId);
        spanItems.push({
          sceneId,
          durationSec:
            meta?.durationSec ?? shotObj?.target_duration_seconds ?? 3.0,
        });
      }
      const sceneSpans = buildContiguousSceneSpans(spanItems);
      try {
        const mixed = await mixTimelineSoundBed(
          finalMoviePath,
          finalMoviePath,
          soundManifest,
          sceneSpans,
          {
            baseDir: outDir,
            skipMusic: finishingOptions?.skipMusic,
            skipRoomTone: finishingOptions?.skipRoomTone,
            musicVolume: finishingOptions?.musicVolume,
            duckMusic: finishingOptions?.duckMusic,
          },
        );
        if (mixed) {
          console.log(
            `  🎵 Mixed timeline room tone & score beds into ${finalMoviePath}`,
          );
        }
      } catch (mixErr) {
        console.warn(
          `  ⚠️ Timeline sound bed mixing failed (leaving base cut intact): ${(mixErr as Error).message}`,
        );
      }
    }

    // Single two-pass static BS.1770-4 audio mastering (stream-copies video)
    if (finishingOptions?.masterAudio !== false) {
      try {
        const masterRes = await masterMovieAudio(finalMoviePath, finalMoviePath, {
          targetLufs: finishingOptions?.targetLufs ?? -16.5,
          ceilingDbtp: finishingOptions?.ceilingDbtp ?? -1.6,
        });
        if (masterRes.applied) {
          console.log(
            `  🎚️ Mastered audio for ${finalMoviePath}: ${masterRes.before.integratedLufs.toFixed(1)} -> ${(masterRes.after?.integratedLufs ?? masterRes.plan.predictedLufs).toFixed(1)} LUFS (gain=${masterRes.plan.gainDb >= 0 ? "+" : ""}${masterRes.plan.gainDb.toFixed(2)} dB, limitedBy=${masterRes.plan.limitedBy})`,
          );
        }
      } catch (masterErr) {
        console.warn(
          `  ⚠️ Audio mastering failed (leaving unmastered cut intact): ${(masterErr as Error).message}`,
        );
      }
    }

    try {
      const edl = buildEDL(sequence, [manifest], {
        soundManifest,
        shotAudioMeta: finishingOptions?.shotAudioMeta,
      });
      await fs.writeFile(
        path.join(outDir, "edl.json"),
        JSON.stringify(edl, null, 2),
      );
      await fs.writeFile(path.join(outDir, "timeline.otio"), exportOTIO(edl));
      await fs.writeFile(
        path.join(outDir, "timeline.fcpxml"),
        exportFCPXML(edl),
      );
      console.log(
        `  🎬 Timeline exported: ${path.join(outDir, "timeline.otio")} & timeline.fcpxml`,
      );
    } catch (e) {
      console.warn(`  ⚠️ Movie timeline export failed:`, e);
    }
  } else {
    console.warn(
      `  ⚠️ No assembled shots available for final movie concatenation.`,
    );
  }
}

export interface AtomicVideoResult {
  generated_shots: string[];
  failed_shots: Array<{ shot_id: string; error: string }>;
}

export interface AtomicAudioResult {
  generated_shots: string[];
  failed_shots: Array<{ shot_id: string; error: string }>;
}

export interface AtomicAssembleResult {
  assembled_shots: string[];
  final_movie_path: string | null;
  failed_shots: Array<{ shot_id: string; error: string }>;
}

function refreshManifestStyledPointersForShot(
  outDir: string,
  shotId: string,
  manifestShot: RenderManifestShot,
): void {
  const beautyFullForFresh = manifestShot.beauty_path
    ? path.join(outDir, manifestShot.beauty_path)
    : path.join(outDir, "shots", shotId, "beauty.png");
  const beautyMtimeMs = fsSync.existsSync(beautyFullForFresh)
    ? fsSync.statSync(beautyFullForFresh).mtimeMs
    : 0;
  const isFreshAfterBeauty = (candFull: string) =>
    fsSync.existsSync(candFull) &&
    (beautyMtimeMs === 0 ||
      fsSync.statSync(candFull).mtimeMs + 1000 >= beautyMtimeMs);

  if (!manifestShot.styled_path) {
    const defaultStyled = path.join("shots", shotId, "styled_base.png");
    if (isFreshAfterBeauty(path.join(outDir, defaultStyled))) {
      manifestShot.styled_path = defaultStyled;
    }
  } else if (
    beautyMtimeMs > 0 &&
    !isFreshAfterBeauty(path.join(outDir, manifestShot.styled_path))
  ) {
    manifestShot.styled_path = undefined;
  }
  if (
    !manifestShot.styled_mid_path &&
    (manifestShot.mid_frame != null || manifestShot.beauty_mid_path != null)
  ) {
    const defaultStyledMid = path.join("shots", shotId, "styled_mid.png");
    if (isFreshAfterBeauty(path.join(outDir, defaultStyledMid))) {
      manifestShot.styled_mid_path = defaultStyledMid;
    }
  }
  if (
    !manifestShot.styled_end_path &&
    (manifestShot.end_frame != null || manifestShot.beauty_end_path != null)
  ) {
    const defaultStyledEnd = path.join("shots", shotId, "styled_end.png");
    if (isFreshAfterBeauty(path.join(outDir, defaultStyledEnd))) {
      manifestShot.styled_end_path = defaultStyledEnd;
    }
  }
}

export async function generateShotVideos(
  ctx: DirectorStageContext,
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
  const outDir = ctx.getOutputDir(sequence.movie_id);
  const apiKey = ctx.llmProvider?.apiKey || process.env.GEMINI_API_KEY || "";
  const allSceneShots = (sequence.scenes || []).flatMap((sc) =>
    (sc.shots || []).map((shot) => ({ scene: sc, shot })),
  );
  const effectiveTagMode: GeminiTagMode =
    options?.tagMode ?? ctx.options.tagMode ?? "auto";
  const videoTagPrep = await prepareInlineDialogueTagsForMotion(ctx, sequence, {
    shotId: options?.shotId,
    tagMode: effectiveTagMode,
    tableReadPath: options?.tableReadPath,
    includeOffScreenVocalBooth: false,
  });
  if (
    videoTagPrep.llmTaggedShots > 0 &&
    isLocalComfyVideoModel(ctx.options.videoModel)
  ) {
    await (ctx.fastLlmProvider ?? ctx.llmProvider)?.unload?.();
  }
  const upscaleConfig = resolveVideoUpscaleConfig({
    videoUpscale: options?.videoUpscale ?? ctx.options.videoUpscale,
    upscale: options?.upscale ?? ctx.options.upscale,
    videoUpscaler: options?.videoUpscaler ?? ctx.options.videoUpscaler,
  });
  const videoUpscaleEngine = upscaleConfig.engine;
  const videoUpscaleFactor = upscaleConfig.scale;
  const upscaleStage = options?.upscaleStage ?? ctx.options.upscaleStage ?? "shot";
  const videoUpscaler =
    videoUpscaleFactor && videoUpscaleFactor > 1
      ? ctx.createVideoUpscaler()
      : undefined;
  const cinematographyLock =
    sequence.metadata?.cinematography_lock?.trim() || undefined;

  const generatedShots: string[] = [];
  const failedShots: Array<{ shot_id: string; error: string }> = [];

  for (const { scene, shot } of allSceneShots) {
    if (options?.shotId && !matchShotId(options.shotId, shot.shot_id)) {
      continue;
    }
    const manifestShot = manifest.shots.find((s) => s.shot_id === shot.shot_id);
    if (manifestShot) {
      refreshManifestStyledPointersForShot(outDir, shot.shot_id, manifestShot);
    }
    if (!manifestShot || !manifestShot.styled_path) {
      failedShots.push({
        shot_id: shot.shot_id,
        error: "Missing fresh styled_base.png",
      });
      continue;
    }

    try {
      const styledFullPath = path.join(outDir, manifestShot.styled_path);
      const styledBuf = await fs.readFile(styledFullPath);
      let isStatic =
        (shot.camera_movement || "").trim().toLowerCase() === "static";
      let styledMidBuf: Buffer | undefined;
      if (!isStatic && manifestShot.styled_mid_path) {
        styledMidBuf = await fs
          .readFile(path.join(outDir, manifestShot.styled_mid_path))
          .catch(() => undefined);
      }
      let styledEndBuf: Buffer | undefined;
      if (!isStatic && manifestShot.styled_end_path) {
        styledEndBuf = await fs
          .readFile(path.join(outDir, manifestShot.styled_end_path))
          .catch(() => undefined);
      }
      let blenderMeta: any;
      if (manifestShot.metadata_path) {
        blenderMeta = await fs
          .readFile(path.join(outDir, manifestShot.metadata_path), "utf8")
          .then(JSON.parse)
          .catch(() => undefined);
      }
      let blenderMidMeta: any;
      if (!isStatic && manifestShot.metadata_mid_path) {
        blenderMidMeta = await fs
          .readFile(path.join(outDir, manifestShot.metadata_mid_path), "utf8")
          .then(JSON.parse)
          .catch(() => undefined);
      }
      let blenderEndMeta: any;
      if (!isStatic && manifestShot.metadata_end_path) {
        blenderEndMeta = await fs
          .readFile(path.join(outDir, manifestShot.metadata_end_path), "utf8")
          .then(JSON.parse)
          .catch(() => undefined);
      }

      const charactersInFrame = filterVisibleCharactersInFrame(
        blenderMeta?.characters_in_frame,
        shot.shot_type,
      );
      const midCharactersInFrame = Array.isArray(
        blenderMidMeta?.characters_in_frame,
      )
        ? filterVisibleCharactersInFrame(
            blenderMidMeta.characters_in_frame,
            shot.shot_type,
          )
        : undefined;
      const endCharactersInFrame = Array.isArray(
        blenderEndMeta?.characters_in_frame,
      )
        ? filterVisibleCharactersInFrame(
            blenderEndMeta.characters_in_frame,
            shot.shot_type,
          )
        : undefined;

      const hasSpeakableDialogue = hasDirectorSpeakableDialogue(shot.dialogue);
      const hasMetadataChars = Array.isArray(blenderMeta?.characters_in_frame);
      const isSpeakerInFrame =
        hasSpeakableDialogue &&
        isDialogueSpeakerVisibleInShot(
          shot,
          sequence,
          hasMetadataChars ? charactersInFrame : undefined,
        );
      const hasOnScreenDialogue = hasSpeakableDialogue && isSpeakerInFrame;
      const isMultiCharFrame =
        Array.isArray(charactersInFrame) && charactersInFrame.length > 1;
      const plainDialogueText = shot.dialogue?.text
        ? normalizeMultiCharDialogueText(
            stripGeminiInlineTags(shot.dialogue.text),
            isMultiCharFrame,
          )
        : undefined;

      const hasCharacterMovement =
        !isStatic ||
        Boolean(styledMidBuf || styledEndBuf) ||
        Boolean(shot.end_beat && shot.end_beat !== shot.beat);
      const useSilentModel =
        !hasOnScreenDialogue &&
        !hasCharacterMovement &&
        Boolean(ctx.options.silentVideoModel || ctx.silentVideoProvider);
      const activeVideoModel = useSilentModel
        ? ctx.options.silentVideoModel || VideoModel.LTX_2_5
        : ctx.options.videoModel;
      const activeVideoProvider = useSilentModel
        ? ctx.getOrCreateSilentVideoProvider(activeVideoModel!)
        : ctx.videoProvider;

      const useShotInlineTags =
        hasOnScreenDialogue &&
        effectiveTagMode !== "none" &&
        supportsGeminiInlineDialogueTags(activeVideoModel);
      const shotDelivery = hasOnScreenDialogue
        ? resolveGeminiDialogueDelivery(shot.dialogue, {
            useInlineTags: useShotInlineTags,
            videoModel: activeVideoModel,
          })
        : { text: "", style: "", hasInlineTags: false };
      const effectiveDialogueText = hasOnScreenDialogue
        ? normalizeMultiCharDialogueText(shotDelivery.text, isMultiCharFrame)
        : plainDialogueText;

      if (hasSpeakableDialogue && effectiveDialogueText) {
        const minDur = computeMinimumDialogueShotDurationSeconds(
          effectiveDialogueText,
          {
            handlePreSec: shot.handle_pre_seconds,
            handlePostSec: shot.handle_post_seconds,
            maxDurationSec: 10.0,
          },
        );
        if (
          !shot.target_duration_seconds ||
          shot.target_duration_seconds < minDur
        ) {
          shot.target_duration_seconds = minDur;
        }
      }

      const useMidFrame =
        !isStatic &&
        Boolean(styledMidBuf && styledEndBuf) &&
        supportsThreeFrameVideo(activeVideoModel);

      const effectiveLensMm =
        blenderMeta?.camera?.focal_length_mm || shot.lens_mm;
      const fovDeg = resolveShotFovDeg(effectiveLensMm, shot.shot_type);
      const speedInfo = cameraMovementToPhysicalSpeed(shot.camera_movement);
      let motionPrompt = buildDirectorVideoPrompt(shot, scene, sequence, {
        videoModel: activeVideoModel,
        useInlineDialogueTags: useShotInlineTags,
        hasMidFrame: useMidFrame,
        hasEndFrame: !!styledEndBuf,
        charactersInFrame,
        midCharactersInFrame: useMidFrame ? midCharactersInFrame : undefined,
        endCharactersInFrame,
        lensMm: effectiveLensMm,
        propsInFrame: blenderMeta?.props_in_frame,
        cameraBackdrop: blenderMeta?.camera_backdrop,
        offscreenCharacterDirections:
          blenderMeta?.offscreen_character_directions,
      });
      motionPrompt = await ctx.promptOptimizer.optimizeVideoPrompt(
        motionPrompt,
        activeVideoModel || VideoModel.LTX_2_3,
        {
          aspectRatio: "16:9",
          durationSeconds: shot.target_duration_seconds,
          hasStartFrame: true,
          hasMidFrame: useMidFrame,
          hasEndFrame: !!styledEndBuf,
          hasDialogue: hasOnScreenDialogue,
          isSpeakerInFrame,
          speakerId: hasOnScreenDialogue ? shot.dialogue?.speaker_id : undefined,
          dialogueText: hasOnScreenDialogue ? effectiveDialogueText : undefined,
          dialogueEmotion: hasOnScreenDialogue
            ? shot.dialogue?.emotion
            : undefined,
          ...(hasOnScreenDialogue && shotDelivery.style
            ? { dialogueStyle: shotDelivery.style }
            : {}),
          ...(hasOnScreenDialogue
            ? { preserveInlineDialogueTags: useShotInlineTags }
            : {}),
          cameraMovement: shot.camera_movement,
          shotType: shot.shot_type,
          fovDegrees: fovDeg,
          cameraSpeedKmh: speedInfo.speedKmh,
          characterPostures: shot.character_postures,
          cameraBackdrop: blenderMeta?.camera_backdrop,
          propsInFrame: blenderMeta?.props_in_frame,
          lookDirection: shot.look_direction,
          ...(cinematographyLock ? { cinematographyLock } : {}),
          charactersInFrame,
          midCharactersInFrame: useMidFrame ? midCharactersInFrame : undefined,
          endCharactersInFrame,
        },
      );

      const shotOutDir = path.join(outDir, "shots", shot.shot_id);
      await fs.mkdir(shotOutDir, { recursive: true });
      const useOmniPreviz =
        Boolean(activeVideoModel && isGeminiOmniModel(activeVideoModel)) &&
        Boolean(
          options?.previzVideo ||
            ctx.options.exportPrevizVideo ||
            manifestShot.previz_video_path,
        );
      const resolvedPrevizPath =
        useOmniPreviz && manifestShot.previz_video_path
          ? path.isAbsolute(manifestShot.previz_video_path)
            ? manifestShot.previz_video_path
            : path.resolve(outDir, manifestShot.previz_video_path)
          : undefined;
      const previzVideoPath =
        resolvedPrevizPath && fsSync.existsSync(resolvedPrevizPath)
          ? resolvedPrevizPath
          : undefined;
      let rawVideoPath: string;
      if (activeVideoProvider) {
        const frames = Math.min(
          Math.round((shot.target_duration_seconds || 3.0) * 24),
          480,
        );
        if (isLocalComfyVideoModel(activeVideoModel)) {
          await ctx.promptOptimizer.unloadIfUsed?.();
        }
        rawVideoPath = await activeVideoProvider.generateVideo(
          styledBuf,
          motionPrompt,
          {
            frames,
            middleFrame: useMidFrame ? styledMidBuf : undefined,
            lastFrame: styledEndBuf,
            lockToStartFrame: isStatic && !styledEndBuf,
            hasDialogue: hasOnScreenDialogue,
            durationSeconds: shot.target_duration_seconds,
            outputDir: shotOutDir,
            ...(previzVideoPath ? { previzVideoPath } : {}),
          },
        );
      } else {
        const motion = new Motion(apiKey, ctx.promptOptimizer);
        rawVideoPath = await motion.generateMotion(
          styledBuf,
          shot,
          scene,
          sequence,
        );
      }

      if (
        upscaleStage !== "final" &&
        videoUpscaler &&
        videoUpscaleFactor &&
        videoUpscaleFactor > 1
      ) {
        try {
          rawVideoPath =
            videoUpscaleEngine === "relayvsr"
              ? await videoUpscaler.upscaleVideo(
                  rawVideoPath,
                  videoUpscaleFactor,
                  { upscaler: "relayvsr" },
                )
              : await videoUpscaler.upscaleVideo(
                  rawVideoPath,
                  videoUpscaleFactor,
                );
        } catch (err) {
          console.warn(
            `⚠️ Video upscaling failed for ${shot.shot_id}: ${(err as Error).message}`,
          );
        }
      }

      manifestShot.video_path = path.relative(outDir, rawVideoPath);
      generatedShots.push(shot.shot_id);
    } catch (e) {
      failedShots.push({
        shot_id: shot.shot_id,
        error: (e as Error)?.message || String(e),
      });
    }
  }

  await persistMotionManifestAndSequence(outDir, manifest, sequence);
  return { generated_shots: generatedShots, failed_shots: failedShots };
}

export async function generateShotAudios(
  ctx: DirectorStageContext,
  sequence: DirectorSequence,
  manifest: RenderManifest,
  options?: { shotId?: string },
): Promise<AtomicAudioResult> {
  const outDir = ctx.getOutputDir(sequence.movie_id);
  const allSceneShots = (sequence.scenes || []).flatMap((sc) =>
    (sc.shots || []).map((shot) => ({ scene: sc, shot })),
  );
  const generatedShots: string[] = [];
  const failedShots: Array<{ shot_id: string; error: string }> = [];

  for (const { scene, shot } of allSceneShots) {
    if (options?.shotId && !matchShotId(options.shotId, shot.shot_id)) {
      continue;
    }
    const manifestShot = manifest.shots.find((s) => s.shot_id === shot.shot_id);
    if (!manifestShot) {
      failedShots.push({
        shot_id: shot.shot_id,
        error: "Shot missing from render_manifest.json",
      });
      continue;
    }

    try {
      const shotOutDir = path.join(outDir, "shots", shot.shot_id);
      await fs.mkdir(shotOutDir, { recursive: true });

      let blenderMeta: any;
      if (manifestShot.metadata_path) {
        blenderMeta = await fs
          .readFile(path.join(outDir, manifestShot.metadata_path), "utf8")
          .then(JSON.parse)
          .catch(() => undefined);
      }
      const charactersInFrame = filterVisibleCharactersInFrame(
        blenderMeta?.characters_in_frame,
        shot.shot_type,
      );
      const hasSpeakableDialogue = hasDirectorSpeakableDialogue(shot.dialogue);
      const hasMetadataChars = Array.isArray(blenderMeta?.characters_in_frame);
      const isSpeakerInFrame =
        hasSpeakableDialogue &&
        isDialogueSpeakerVisibleInShot(
          shot,
          sequence,
          hasMetadataChars ? charactersInFrame : undefined,
        );
      const hasOnScreenDialogue = hasSpeakableDialogue && isSpeakerInFrame;
      const hasOffScreenDialogue = hasSpeakableDialogue && !isSpeakerInFrame;

      let voiceAudioPath: string | undefined;
      let usedVoiceConversion = false;
      let whisperWords: Awaited<
        ReturnType<ShotAssembler["detectWhisperWordTimestamps"]>
      > = null;

      if (hasSpeakableDialogue && ctx.audioProvider && shot.dialogue) {
        const char = sequence.characters.find(
          (c) => c.id === shot.dialogue!.speaker_id,
        );
        const voiceRef = await resolveVoiceRef(
          char?.voice_ref_wav,
          char,
          sequence,
          ctx.getVaultDir(sequence.movie_id, sequence),
        );
        const rawVideoPath = manifestShot.video_path
          ? path.isAbsolute(manifestShot.video_path)
            ? manifestShot.video_path
            : path.resolve(outDir, manifestShot.video_path)
          : path.join(shotOutDir, "motion.mp4");
        const videoHasAudio =
          hasOnScreenDialogue &&
          fsSync.existsSync(rawVideoPath) &&
          (await ctx.hasAudioStream(rawVideoPath));

        const targetSpeechPath = path.join(shotOutDir, "speech.mp3");
        if (videoHasAudio && !ctx.options.useTts) {
          if (ctx.options.autoTrim !== false) {
            whisperWords = await ctx.shotAssembler.detectWhisperWordTimestamps(
              rawVideoPath,
              shotOutDir,
            );
          }
          try {
            const convertedPath = await ctx.audioProvider.convertVoice(
              rawVideoPath,
              voiceRef,
            );
            await fs.copyFile(convertedPath, targetSpeechPath);
            voiceAudioPath = targetSpeechPath;
            usedVoiceConversion = true;
          } catch {
            // Fall through to TTS below
          }
        }

        if (!voiceAudioPath) {
          const rawTtsPath = path.join(shotOutDir, "speech_tts_raw.mp3");
          try {
            if (ctx.audioProvider.generateTTS) {
              const ttsBuf = await ctx.audioProvider.generateTTS(
                shot.dialogue.text,
                voiceRef,
              );
              await fs.writeFile(rawTtsPath, ttsBuf);
            } else {
              const genPath = await ctx.audioProvider.generateSpeech(
                shot.dialogue.text,
                voiceRef,
              );
              await fs.copyFile(genPath, rawTtsPath);
            }
          } catch {
            const genPath = await ctx.audioProvider.generateSpeech(
              shot.dialogue.text,
              voiceRef,
            );
            await fs.copyFile(genPath, rawTtsPath);
          }
          if (
            hasOffScreenDialogue &&
            !ctx.options.useTts &&
            ctx.audioProvider.convertAudioVoice &&
            voiceRef
          ) {
            try {
              const vcPath = await ctx.audioProvider.convertAudioVoice(
                rawTtsPath,
                voiceRef,
              );
              await fs.copyFile(vcPath, targetSpeechPath);
            } catch {
              await fs.copyFile(rawTtsPath, targetSpeechPath);
            }
          } else {
            await fs.copyFile(rawTtsPath, targetSpeechPath);
          }
          voiceAudioPath = targetSpeechPath;
        }
        manifestShot.voice_audio_path = path.relative(outDir, voiceAudioPath);
      }

      let trimStartSec: number | undefined;
      let trimEndSec: number | undefined;
      if (
        usedVoiceConversion &&
        !hasOffScreenDialogue &&
        voiceAudioPath &&
        ctx.options.autoTrim !== false
      ) {
        const rawBounds =
          await ctx.shotAssembler.detectSpeechBounds(voiceAudioPath);
        const bounds = rawBounds
          ? trimRepeatedSpeechTail(
              rawBounds,
              shot.dialogue?.text,
              whisperWords,
            )
          : null;
        if (bounds) {
          const autoTrim = computeDialogueAutoTrimWindow(bounds);
          trimStartSec = autoTrim.trimStartSec;
          trimEndSec = autoTrim.trimEndSec;
        }
      }

      const dialogueOffset = usedVoiceConversion
        ? 0
        : (shot.audio?.dialogue_timing?.start_offset_s ??
          shot.handle_pre_seconds ??
          0);
      const speakerChar = shot.dialogue?.speaker_id
        ? sequence.characters.find((c) => c.id === shot.dialogue!.speaker_id)
        : undefined;
      const voiceFilter = hasOffScreenDialogue
        ? resolveOffScreenVoiceFilter(shot, scene, sequence, speakerChar)
        : undefined;

      await writeJsonAtomic(path.join(shotOutDir, "audio_meta.json"), {
        voiceAudioPath: voiceAudioPath
          ? path.relative(outDir, voiceAudioPath)
          : null,
        usedVoiceConversion,
        dialogueOffset,
        voiceFilter: voiceFilter || null,
        trimStartSec: trimStartSec ?? null,
        trimEndSec: trimEndSec ?? null,
      });

      generatedShots.push(shot.shot_id);
    } catch (e) {
      failedShots.push({
        shot_id: shot.shot_id,
        error: (e as Error)?.message || String(e),
      });
    }
  }

  await persistMotionManifestAndSequence(outDir, manifest, sequence);
  return { generated_shots: generatedShots, failed_shots: failedShots };
}

export async function assembleDirectorOutputs(
  ctx: DirectorStageContext,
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
  const outDir = ctx.getOutputDir(sequence.movie_id);
  const allSceneShots = (sequence.scenes || []).flatMap((sc) =>
    (sc.shots || []).map((shot) => ({ scene: sc, shot })),
  );

  const shouldLevelDialogue =
    (options?.levelDialogue ?? ctx.options.levelDialogue) !== false;
  const deflickerMode: DeflickerMode =
    options?.deflicker ?? ctx.options.deflicker ?? "auto";
  const shouldMatchShots =
    (options?.matchShots ?? ctx.options.matchShots) !== false;

  const colorMatchPlans = shouldMatchShots
    ? await planSceneShotColorMatches(
        allSceneShots
          .map(({ scene, shot }) => {
            const ms = manifest.shots.find((s) => s.shot_id === shot.shot_id);
            const rawPath = ms?.video_path
              ? path.isAbsolute(ms.video_path)
                ? ms.video_path
                : path.resolve(outDir, ms.video_path)
              : path.join(outDir, "shots", shot.shot_id, "motion.mp4");
            return fsSync.existsSync(rawPath)
              ? { shotId: shot.shot_id, sceneId: scene.scene_id, videoPath: rawPath }
              : null;
          })
          .filter(
            (x): x is { shotId: string; sceneId: string; videoPath: string } =>
              x !== null,
          ),
        {},
        {
          strength:
            options?.matchShotsStrength ?? ctx.options.matchShotsStrength ?? 0.75,
        },
      )
    : new Map();

  const assembledShotPaths: string[] = [];
  const assembledShotIds: string[] = [];
  const failedShots: Array<{ shot_id: string; error: string }> = [];
  const shotAudioMetaMap: NonNullable<EdlSoundContext["shotAudioMeta"]> = {};

  for (const { scene, shot } of allSceneShots) {
    const manifestShot = manifest.shots.find((s) => s.shot_id === shot.shot_id);
    const shotOutDir = path.join(outDir, "shots", shot.shot_id);
    const finalShotVideoPath = path.join(shotOutDir, "final_shot.mp4");

    if (options?.shotId && !matchShotId(options.shotId, shot.shot_id)) {
      const existingPath = manifestShot?.assembled_path
        ? path.join(outDir, manifestShot.assembled_path)
        : finalShotVideoPath;
      if (fsSync.existsSync(existingPath)) {
        assembledShotPaths.push(existingPath);
      }
      continue;
    }

    const rawVideoPath = manifestShot?.video_path
      ? path.isAbsolute(manifestShot.video_path)
        ? manifestShot.video_path
        : path.resolve(outDir, manifestShot.video_path)
      : path.join(shotOutDir, "motion.mp4");

    if (!fsSync.existsSync(rawVideoPath)) {
      failedShots.push({
        shot_id: shot.shot_id,
        error: `Missing video file at ${rawVideoPath}`,
      });
      continue;
    }

    try {
      await fs.mkdir(shotOutDir, { recursive: true });
      let audioMeta: any = null;
      const audioMetaPath = path.join(shotOutDir, "audio_meta.json");
      if (fsSync.existsSync(audioMetaPath)) {
        audioMeta = JSON.parse(await fs.readFile(audioMetaPath, "utf-8"));
      }

      let voiceAudioPath: string | undefined;
      if (audioMeta?.voiceAudioPath) {
        const cand = path.isAbsolute(audioMeta.voiceAudioPath)
          ? audioMeta.voiceAudioPath
          : path.join(outDir, audioMeta.voiceAudioPath);
        if (fsSync.existsSync(cand)) voiceAudioPath = cand;
      } else if (manifestShot?.voice_audio_path) {
        const cand = path.isAbsolute(manifestShot.voice_audio_path)
          ? manifestShot.voice_audio_path
          : path.join(outDir, manifestShot.voice_audio_path);
        if (fsSync.existsSync(cand)) voiceAudioPath = cand;
      } else {
        const defaultSpeech = path.join(shotOutDir, "speech.mp3");
        if (fsSync.existsSync(defaultSpeech)) voiceAudioPath = defaultSpeech;
      }

      const ambientAudioPath = manifestShot?.ambient_audio_path
        ? path.join(outDir, manifestShot.ambient_audio_path)
        : undefined;
      const speakerChar = shot.dialogue?.speaker_id
        ? sequence.characters.find((c) => c.id === shot.dialogue!.speaker_id)
        : undefined;
      const hasSpeakableDialogue = hasDirectorSpeakableDialogue(shot.dialogue);
      let hasOffScreenDialogue = Boolean(
        shot.dialogue?.off_screen ||
          speakerChar?.presence === "voice_only" ||
          (speakerChar?.presence as string | undefined) === "off_screen",
      );
      if (
        audioMeta === null &&
        !hasOffScreenDialogue &&
        hasSpeakableDialogue &&
        manifestShot?.metadata_path
      ) {
        try {
          const metaPath = path.isAbsolute(manifestShot.metadata_path)
            ? manifestShot.metadata_path
            : path.join(outDir, manifestShot.metadata_path);
          if (fsSync.existsSync(metaPath)) {
            const meta = JSON.parse(await fs.readFile(metaPath, "utf-8"));
            if (Array.isArray(meta?.characters_in_frame)) {
              const visibleChars = filterVisibleCharactersInFrame(
                meta.characters_in_frame,
                shot.shot_type,
              );
              hasOffScreenDialogue = !isDialogueSpeakerVisibleInShot(
                shot,
                sequence,
                visibleChars,
              );
            }
          }
        } catch {
          // ignore unreadable metadata during legacy audio_meta inference
        }
      }

      let inferredUsedVc = false;
      let resolvedVoiceFilter: VoiceFilterMode | undefined;
      let resolvedDialogueOffset = 0;
      let resolvedTrimStartSec: number | undefined;
      let resolvedTrimEndSec: number | undefined;

      if (audioMeta !== null) {
        resolvedVoiceFilter = audioMeta.voiceFilter ?? undefined;
        if (hasOffScreenDialogue) {
          const freshFilter = resolveOffScreenVoiceFilter(
            shot,
            scene,
            sequence,
            speakerChar,
          );
          if (freshFilter !== resolvedVoiceFilter) {
            resolvedVoiceFilter = freshFilter;
            try {
              await writeJsonAtomic(audioMetaPath, {
                ...audioMeta,
                voiceFilter: resolvedVoiceFilter || null,
              });
            } catch {
              // best-effort audio_meta refresh
            }
          }
        }
        resolvedDialogueOffset =
          audioMeta.dialogueOffset !== undefined
            ? audioMeta.dialogueOffset
            : (shot.audio?.dialogue_timing?.start_offset_s ??
              shot.handle_pre_seconds ??
              0);
        resolvedTrimStartSec = audioMeta.trimStartSec ?? undefined;
        resolvedTrimEndSec = audioMeta.trimEndSec ?? undefined;
      } else {
        if (voiceAudioPath && hasSpeakableDialogue) {
          inferredUsedVc = hasOffScreenDialogue
            ? !fsSync.existsSync(path.join(shotOutDir, "speech_tts_raw.mp3"))
            : await ctx.hasAudioStream(rawVideoPath).catch(() => false);
        }
        resolvedDialogueOffset = inferredUsedVc
          ? 0
          : (shot.audio?.dialogue_timing?.start_offset_s ??
            shot.handle_pre_seconds ??
            0);
        resolvedVoiceFilter = hasOffScreenDialogue
          ? resolveOffScreenVoiceFilter(shot, scene, sequence, speakerChar)
          : undefined;
        if (
          inferredUsedVc &&
          !hasOffScreenDialogue &&
          voiceAudioPath &&
          (options?.autoTrim ?? ctx.options.autoTrim) !== false
        ) {
          let cachedWhisperWords:
            | Awaited<ReturnType<ShotAssembler["detectWhisperWordTimestamps"]>>
            | null = null;
          const whisperCachePath = path.join(shotOutDir, "whisper_words.json");
          if (fsSync.existsSync(whisperCachePath)) {
            try {
              const parsed = JSON.parse(
                await fs.readFile(whisperCachePath, "utf-8"),
              );
              if (Array.isArray(parsed) && parsed.length > 0) {
                cachedWhisperWords = parsed;
              }
            } catch {
              // ignore malformed cached whisper words
            }
          }
          const rawBounds =
            await ctx.shotAssembler.detectSpeechBounds(voiceAudioPath);
          const bounds = rawBounds
            ? trimRepeatedSpeechTail(
                rawBounds,
                shot.dialogue?.text,
                cachedWhisperWords,
              )
            : null;
          if (bounds) {
            const autoTrim = computeDialogueAutoTrimWindow(bounds);
            resolvedTrimStartSec = autoTrim.trimStartSec;
            resolvedTrimEndSec = autoTrim.trimEndSec;
            if (
              resolvedTrimStartSec !== undefined ||
              resolvedTrimEndSec !== undefined
            ) {
              console.log(
                `  ✂️ Auto-trimming dialogue take ${shot.shot_id}: speech=[${bounds.speechStartSec.toFixed(2)}s..${bounds.speechEndSec.toFixed(2)}s] of ${bounds.totalDurationSec.toFixed(2)}s -> trim=[${(resolvedTrimStartSec ?? 0).toFixed(2)}s..${(resolvedTrimEndSec ?? bounds.totalDurationSec).toFixed(2)}s]`,
              );
            }
          }
        }
        try {
          await writeJsonAtomic(audioMetaPath, {
            voiceAudioPath: voiceAudioPath
              ? path.relative(outDir, voiceAudioPath)
              : null,
            usedVoiceConversion: inferredUsedVc,
            dialogueOffset: resolvedDialogueOffset,
            voiceFilter: resolvedVoiceFilter || null,
            trimStartSec: resolvedTrimStartSec ?? null,
            trimEndSec: resolvedTrimEndSec ?? null,
          });
        } catch {
          // best-effort cache write for legacy runs
        }
      }

      const foleyAudioPaths =
        !options?.skipSfx && Array.isArray(audioMeta?.foleyAudioPaths)
          ? audioMeta.foleyAudioPaths
              .map((cue: any) => {
                if (!cue?.path) return null;
                const absPath = path.isAbsolute(cue.path)
                  ? cue.path
                  : path.join(outDir, cue.path);
                if (!fsSync.existsSync(absPath)) return null;
                return {
                  path: absPath,
                  offsetSec:
                    typeof cue.offsetSec === "number" ? cue.offsetSec : 0,
                  volume:
                    typeof cue.volume === "number" ? cue.volume : 0.6,
                };
              })
              .filter(Boolean)
          : undefined;

      if (audioMeta?.foleyAudioPaths) {
        shotAudioMetaMap[shot.shot_id] = {
          foleyAudioPaths: audioMeta.foleyAudioPaths,
        };
      }

      const voiceLevel = await resolveVoiceLevelingGain(
        outDir,
        voiceAudioPath,
        audioMeta,
        shouldLevelDialogue,
      );
      if (
        voiceLevel.voiceGainDb !== undefined &&
        audioMeta &&
        audioMeta.voiceGainDb !== voiceLevel.voiceGainDb
      ) {
        try {
          await writeJsonAtomic(audioMetaPath, {
            ...audioMeta,
            voiceActiveRmsDbfs: voiceLevel.voiceActiveRmsDbfs ?? null,
            voiceGainDb: voiceLevel.voiceGainDb,
          });
        } catch {
          // best-effort audio_meta cache update
        }
      }

      const camMove = String(
        shot.camera_movement || shot.camera?.camera_movement || "",
      )
        .trim()
        .toLowerCase();
      const isStaticHold =
        (!manifestShot || manifestShot.end_frame == null) &&
        (!camMove || ["static", "none", "locked"].includes(camMove));
      const shimmer = await readOrComputeShotShimmer(
        shotOutDir,
        rawVideoPath,
        isStaticHold,
        deflickerMode,
      );
      const deflickerRes = resolveShotDeflickerFilter(deflickerMode, shimmer);
      const colorPlan = colorMatchPlans.get(shot.shot_id);

      await ctx.shotAssembler.assembleShot(rawVideoPath, {
        outputPath: finalShotVideoPath,
        voiceAudioPath,
        voiceFilter: resolvedVoiceFilter,
        voiceGainDb: voiceLevel.voiceGainDb,
        normalizeVoiceUnity: shouldLevelDialogue,
        dialogueOffsetSec: resolvedDialogueOffset,
        ambientAudioPath,
        foleyAudioPaths,
        skipAmbient: options?.skipAmbient ?? ctx.options.skipAmbient,
        trimStartSec: resolvedTrimStartSec,
        trimEndSec: resolvedTrimEndSec,
        videoDeflicker: deflickerRes.enabled,
        videoColorFilter:
          colorPlan?.applied && colorPlan.ffmpegFilter
            ? colorPlan.ffmpegFilter
            : undefined,
        encodingProfile: "intermediate",
        atomicOutput: true,
      });

      if (manifestShot) {
        manifestShot.assembled_path = path.relative(outDir, finalShotVideoPath);
      }
      assembledShotPaths.push(finalShotVideoPath);
      assembledShotIds.push(shot.shot_id);
    } catch (e) {
      failedShots.push({
        shot_id: shot.shot_id,
        error: (e as Error)?.message || String(e),
      });
    }
  }

  await persistMotionManifestAndSequence(outDir, manifest, sequence);

  const finalMoviePath = path.join(outDir, "final_movie.mp4");
  const shouldConcatMovie = !(options?.shotId && options?.assembleMovie === false);
  if (shouldConcatMovie && assembledShotPaths.length > 0) {
    const lensPass: LensPassPreset =
      options?.lensPass ?? ctx.options.lensPass ?? "none";
    const upscaleStage =
      options?.upscaleStage ?? ctx.options.upscaleStage ?? "shot";
    const resolvedUpscalerEngine =
      options?.videoUpscaler ?? ctx.options.videoUpscaler;
    const rawFinalUpscale =
      options?.finalUpscale ??
      (upscaleStage === "final"
        ? ctx.options.videoUpscale ?? ctx.options.upscale
        : undefined);
    const shouldResolveFinalUpscale =
      rawFinalUpscale !== undefined ||
      (upscaleStage === "final" && resolvedUpscalerEngine === "relayvsr");
    const finalUpscaleConfig = shouldResolveFinalUpscale
      ? resolveVideoUpscaleConfig({
          videoUpscale: rawFinalUpscale,
          videoUpscaler: resolvedUpscalerEngine,
        })
      : { engine: resolvedUpscalerEngine ?? "rtx", scale: undefined };
    const finalUpscaleFactor = finalUpscaleConfig.scale;
    const finalVideoUpscaler =
      finalUpscaleFactor && finalUpscaleFactor > 1
        ? ctx.createVideoUpscaler()
        : undefined;
    await concatenateDirectorMovie(
      outDir,
      assembledShotPaths,
      sequence,
      manifest,
      finalMoviePath,
      {
        lensPass,
        finalUpscale: finalUpscaleFactor,
        videoUpscaler: finalVideoUpscaler,
        videoUpscalerEngine: finalUpscaleConfig.engine,
        skipMusic: options?.skipMusic,
        skipRoomTone: options?.skipRoomTone,
        musicVolume: options?.musicVolume,
        duckMusic: options?.duckMusic,
        masterAudio: options?.masterAudio ?? ctx.options.masterAudio,
        targetLufs: options?.targetLufs ?? ctx.options.targetLufs,
        ceilingDbtp: options?.ceilingDbtp ?? ctx.options.ceilingDbtp,
        shotAudioMeta: shotAudioMetaMap,
      },
    );
  }

  return {
    assembled_shots: assembledShotIds,
    final_movie_path:
      shouldConcatMovie && fsSync.existsSync(finalMoviePath)
        ? finalMoviePath
        : null,
    failed_shots: failedShots,
  };
}

/**
 * Automated Rough-Cut Editor (`director edit`):
 * 1. Locks the dialogue spine on V1/A1 so zero dialogue is ever lost.
 * 2. Converts silent reaction & prop insert shots into V2 B-roll cutaways (L/J-cuts) over continuous V1 audio.
 * 3. Auto-trims silence handles outside [t_start - 0.25s, t_end + 0.35s] on every dialogue clip.
 * 4. Exports `edited_movie.mp4` along with multi-track `edl.json`, `timeline.otio`, and `timeline.fcpxml`.
 */
export async function editMovie(
ctx: DirectorStageContext,
sequence: DirectorSequence,
manifest?: RenderManifest,
options: RoughCutOptions = {},
): Promise<RoughCutResult> {
  const outDir = path.join(
    ctx.options.outputDir || "./output",
    ctx.options.movieId || sequence.movie_id,
    "director",
  );
  const editor = new RoughCutEditor(ctx.shotAssembler);
  const result = await editor.editMovie(sequence, manifest, outDir, options);

  const edlPath = path.join(outDir, "edl.json");
  const otioPath = path.join(outDir, "timeline.otio");
  const fcpxmlPath = path.join(outDir, "timeline.fcpxml");

  await fs.writeFile(edlPath, JSON.stringify(result.edl, null, 2));
  await fs.writeFile(otioPath, exportOTIO(result.edl));
  await fs.writeFile(fcpxmlPath, exportFCPXML(result.edl));

  return result;
}

export async function extractVideoMidFrames(
  videoFilePath: string,
  durationSec: number,
  shotOutDir: string,
): Promise<Buffer[]> {
  try {
    if (!fsSync.existsSync(videoFilePath)) {
      return [];
    }
    const qaFramesDir = path.join(shotOutDir, "qa_frames");
    await fs.mkdir(qaFramesDir, { recursive: true });
    const safeDur = Math.max(1.0, durationSec || 3.0);
    const timestamps = [safeDur * 0.25, safeDur * 0.5, safeDur * 0.75];
    const frames: Buffer[] = [];
    for (let i = 0; i < timestamps.length; i++) {
      const ts = timestamps[i].toFixed(2);
      const framePath = path.join(qaFramesDir, `qa_frame_${i + 1}.png`);
      await execAsync(
        `ffmpeg -y -ss ${ts} -i "${videoFilePath}" -frames:v 1 -q:v 2 "${framePath}"`,
      );
      if (fsSync.existsSync(framePath)) {
        const buf = await fs.readFile(framePath);
        if (buf && buf.length > 0) {
          frames.push(buf);
        }
      }
    }
    return frames;
  } catch {
    return [];
  }
}

