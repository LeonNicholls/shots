import fsSync from "node:fs";
import fs from "node:fs/promises";
import path from "node:path";
import {
  DirectorSequenceSchema,
  type DirectorSequence,
} from "../../schemas/director-sequence";
import {
  RenderManifestSchema,
  type RenderManifest,
} from "../../schemas/render-manifest";
import {
  DirectorQaReportSchema,
  type CutSeamQa,
  type DirectorQaReport,
  type MovieDeliveryQa,
  type ShotSignalQaSummary,
} from "../../schemas/director-tool-output";
import { writeJsonAtomic } from "../../utils/atomic-json";
import {
  analyzeAudioSignalQa,
  decodeAudioToF32Stereo,
  measureDialogueSnr,
} from "../../utils/audio-signal-qa";
import { probeMediaStreams } from "../../utils/media-io";
import { loadSoundManifest } from "../../utils/timeline-audio-mixer";
import {
  analyzeClipSignalQa,
  compareSeamFrames,
  extractSampledFramesRgb,
} from "../../utils/video-signal-qa";
import { matchShotId } from "./prompts";

export type DirectorQaTarget = "all" | "shots" | "final" | "edited";

export interface RunDirectorQaOptions {
  outputDir: string;
  movieId: string;
  shotId?: string;
  target?: DirectorQaTarget;
  strict?: boolean;
  strictFlash?: boolean;
  minSnrDb?: number;
}

const SHOT_AV_DRIFT_LIMIT_SEC = 0.15;
const DELIVERY_AV_DRIFT_LIMIT_SEC = 0.1;
const SEAM_LUMA_WARN_THRESHOLD = 22;
const SEAM_TINT_WARN_THRESHOLD = 16;

function resolveDirectorFile(
  outDir: string,
  relOrAbs: string | null | undefined,
  fallbackRel: string,
): string | null {
  if (relOrAbs) {
    const cand = path.isAbsolute(relOrAbs) ? relOrAbs : path.join(outDir, relOrAbs);
    if (fsSync.existsSync(cand)) return cand;
  }
  const fb = path.join(outDir, fallbackRel);
  return fsSync.existsSync(fb) ? fb : null;
}

/**
 * Runs zero-LLM deterministic signal-level video & audio QA over shots,
 * intra-scene cut seams, and delivered movies (`final_movie.mp4` / `edited_movie.mp4`).
 * Writes `<outDir>/qa_report.json` atomically.
 */
export async function runDirectorQa(
  options: RunDirectorQaOptions,
): Promise<DirectorQaReport> {
  const outDir = path.join(
    options.outputDir || "./output",
    options.movieId,
    "director",
  );
  const target: DirectorQaTarget = options.target ?? "all";
  const strict = Boolean(options.strict);

  const sequencePath = path.join(outDir, "director_sequence.json");
  const manifestPath = path.join(outDir, "render_manifest.json");
  if (!fsSync.existsSync(sequencePath)) {
    throw new Error(`Missing director_sequence.json at ${sequencePath}`);
  }
  const sequence: DirectorSequence = DirectorSequenceSchema.parse(
    JSON.parse(await fs.readFile(sequencePath, "utf-8")),
  );
  const manifest: RenderManifest | null = fsSync.existsSync(manifestPath)
    ? RenderManifestSchema.parse(
        JSON.parse(await fs.readFile(manifestPath, "utf-8")),
      )
    : null;
  const soundManifest = await loadSoundManifest(outDir);

  const shotResults: ShotSignalQaSummary[] = [];
  const cutSeams: CutSeamQa[] = [];
  const deliveries: MovieDeliveryQa[] = [];
  const topDefects: string[] = [];
  const topWarnings: string[] = [];

  const allSceneShots = (sequence.scenes || []).flatMap((sc) =>
    (sc.shots || []).map((shot) => ({ scene: sc, shot })),
  );

  const shotMediaMap = new Map<string, { sceneId: string; path: string }>();
  const shotDurationMap = new Map<string, number>();

  const shouldCheckShots =
    target === "all" || target === "shots" || Boolean(options.shotId);

  if (shouldCheckShots) {
    for (const { scene, shot } of allSceneShots) {
      if (options.shotId && !matchShotId(options.shotId, shot.shot_id)) {
        continue;
      }

      const ms = manifest?.shots.find((s) => s.shot_id === shot.shot_id);
      const shotDir = path.join(outDir, "shots", shot.shot_id);
      const mediaPath =
        resolveDirectorFile(
          outDir,
          ms?.assembled_path,
          path.join("shots", shot.shot_id, "final_shot.mp4"),
        ) ??
        resolveDirectorFile(
          outDir,
          ms?.video_path,
          path.join("shots", shot.shot_id, "motion.mp4"),
        );

      if (!mediaPath) continue;
      shotMediaMap.set(shot.shot_id, { sceneId: scene.scene_id, path: mediaPath });

      const probe = await probeMediaStreams(mediaPath);
      if (probe?.formatDurationSec) {
        shotDurationMap.set(shot.shot_id, probe.formatDurationSec);
      }

      const camMove = String(
        shot.camera_movement || shot.camera?.camera_movement || "",
      )
        .trim()
        .toLowerCase();
      const isStaticHold =
        (!ms || ms.end_frame == null) &&
        (!camMove || ["static", "none", "locked"].includes(camMove));

      const videoQa = await analyzeClipSignalQa(mediaPath, {
        isStaticHold,
        strictFlash: options.strictFlash,
      });

      // Persist per-shot signal QA cache so auto-deflicker can reuse it with zero extra decode
      try {
        await writeJsonAtomic(path.join(shotDir, "signal_qa.json"), videoQa);
      } catch {
        // best-effort cache
      }

      const shotDefects = [...videoQa.defects];
      const shotWarnings = [...videoQa.warnings];

      if (
        probe?.avDriftSec !== null &&
        probe?.avDriftSec !== undefined &&
        probe.avDriftSec > SHOT_AV_DRIFT_LIMIT_SEC
      ) {
        shotDefects.push(
          `A/V duration drift ${probe.avDriftSec.toFixed(3)}s exceeds ${SHOT_AV_DRIFT_LIMIT_SEC}s`,
        );
      }
      if (!videoQa.colorTags.bt709Complete) {
        const msg = `Missing explicit BT.709 limited-range tags (cs=${videoQa.colorTags.colorSpace}, cp=${videoQa.colorTags.colorPrimaries}, trc=${videoQa.colorTags.colorTransfer}, range=${videoQa.colorTags.colorRange})`;
        if (strict) shotDefects.push(msg);
        else shotWarnings.push(msg);
      }

      let audioLufs: number | null = null;
      let audioTruePeak: number | null = null;
      let audioClicks: number | null = null;
      let audioHfSteps: number | null = null;
      let dialogueSnrMinDb: number | null = null;

      if (probe?.audio) {
        try {
          const decoded = await decodeAudioToF32Stereo(mediaPath);
          const audioQa = analyzeAudioSignalQa(decoded.samples, decoded.sampleRate, {
            allowSofHardCut: true,
            allowEofHardCut: true,
            // Do not fail intentionally silent cutaways on LUFS floor
            minLufs: -120,
            maxLufs: -6,
          });
          audioLufs = audioQa.integratedLufs;
          audioTruePeak = audioQa.truePeakDbtp;
          audioClicks = audioQa.clickCount;
          audioHfSteps = audioQa.hfFloorSteps.length;
          if (audioQa.integratedLufs > -55) {
            shotDefects.push(...audioQa.defects);
          } else {
            // Still catch clicks/DC even on near-silent clips
            if (!audioQa.checks.clicks) {
              shotDefects.push(
                `Detected ${audioQa.clickCount} click discontinuity(ies)`,
              );
            }
          }
          shotWarnings.push(...audioQa.warnings);
        } catch (err) {
          shotWarnings.push(`Audio QA decode skipped: ${(err as Error).message}`);
        }
      }

      // Optional active-speech Dialogue SNR check against scene room tone / score
      if (options.minSnrDb !== undefined) {
        const speechPath = path.join(shotDir, "speech.mp3");
        const sceneBedPath = soundManifest?.scenes?.[scene.scene_id]?.score_path
          ? path.isAbsolute(soundManifest.scenes[scene.scene_id].score_path!)
            ? soundManifest.scenes[scene.scene_id].score_path!
            : path.join(outDir, soundManifest.scenes[scene.scene_id].score_path!)
          : undefined;
        if (
          fsSync.existsSync(speechPath) &&
          sceneBedPath &&
          fsSync.existsSync(sceneBedPath)
        ) {
          try {
            const [dAudio, bAudio] = await Promise.all([
              decodeAudioToF32Stereo(speechPath),
              decodeAudioToF32Stereo(sceneBedPath),
            ]);
            const snr = measureDialogueSnr(
              dAudio.samples,
              bAudio.samples,
              dAudio.sampleRate,
              { minSnrDb: options.minSnrDb },
            );
            dialogueSnrMinDb = snr.minSnrDb;
            if (!snr.passed) {
              shotDefects.push(
                `Dialogue SNR dropped to ${snr.minSnrDb} dB (< ${options.minSnrDb} dB)`,
              );
            }
          } catch {
            // ignore unreadable optional bed stem
          }
        }
      }

      const passed = shotDefects.length === 0;
      if (!passed) {
        for (const d of shotDefects) topDefects.push(`[${shot.shot_id}] ${d}`);
      }
      for (const w of shotWarnings) topWarnings.push(`[${shot.shot_id}] ${w}`);

      shotResults.push({
        shot_id: shot.shot_id,
        scene_id: scene.scene_id,
        media_path: mediaPath,
        passed,
        hard_pre_gate_failed: videoQa.hardPreGateFailed,
        frame_count: videoQa.frameCount,
        duration_sec: videoQa.durationSec,
        av_drift_sec: probe?.avDriftSec ?? null,
        bt709_complete: videoQa.colorTags.bt709Complete,
        black_frame_ratio: videoQa.blackFrameRatio,
        frozen_frame_ratio: videoQa.frozenFrameRatio,
        pop_event_count: videoQa.popEvents.length,
        mean_shimmer: videoQa.flicker.meanShimmer,
        p99_shimmer: videoQa.flicker.p99Shimmer,
        mean_luma: videoQa.scopes.meanLuma,
        tint_rg: videoQa.scopes.tintRG,
        tint_bg: videoQa.scopes.tintBG,
        audio_lufs: audioLufs,
        audio_true_peak_dbtp: audioTruePeak,
        audio_click_count: audioClicks,
        audio_hf_steps: audioHfSteps,
        dialogue_snr_min_db: dialogueSnrMinDb,
        defects: shotDefects,
        warnings: shotWarnings,
      });
    }

    // Intra-scene cut-seam QA between adjacent shots sharing the same scene_id
    if (!options.shotId) {
      for (let i = 0; i < allSceneShots.length - 1; i++) {
        const cur = allSceneShots[i];
        const nxt = allSceneShots[i + 1];
        if (cur.scene.scene_id !== nxt.scene.scene_id) continue;
        const mA = shotMediaMap.get(cur.shot.shot_id);
        const mB = shotMediaMap.get(nxt.shot.shot_id);
        if (!mA || !mB) continue;

        const [epA, epB] = await Promise.all([
          extractSampledFramesRgb(mA.path, "endpoints", { width: 320, height: 180 }),
          extractSampledFramesRgb(mB.path, "endpoints", { width: 320, height: 180 }),
        ]);
        const lastA = epA.frames[epA.frames.length - 1];
        const firstB = epB.frames[0];
        if (!lastA || !firstB) continue;

        const seam = compareSeamFrames(lastA, firstB, epA.width, epA.height);
        const tintMag = Number(
          Math.hypot(seam.deltaTintRG, seam.deltaTintBG).toFixed(2),
        );
        const seamWarnings: string[] = [];
        if (Math.abs(seam.deltaMeanLuma) > SEAM_LUMA_WARN_THRESHOLD) {
          seamWarnings.push(
            `Cut exposure jump (${seam.deltaMeanLuma > 0 ? "+" : ""}${seam.deltaMeanLuma.toFixed(1)} luma)`,
          );
        }
        if (tintMag > SEAM_TINT_WARN_THRESHOLD) {
          seamWarnings.push(`Cut white-balance swing (tint delta=${tintMag.toFixed(1)})`);
        }
        const passed = strict ? seamWarnings.length === 0 : true;
        if (!passed) {
          for (const sw of seamWarnings) {
            topDefects.push(`[seam ${cur.shot.shot_id}->${nxt.shot.shot_id}] ${sw}`);
          }
        } else {
          for (const sw of seamWarnings) {
            topWarnings.push(`[seam ${cur.shot.shot_id}->${nxt.shot.shot_id}] ${sw}`);
          }
        }

        cutSeams.push({
          scene_id: cur.scene.scene_id,
          from_shot_id: cur.shot.shot_id,
          to_shot_id: nxt.shot.shot_id,
          mae: seam.mae,
          blur3_mae: seam.blur3Mae,
          blur12_mae: seam.blur12Mae,
          psnr_db: seam.psnrDb,
          delta_mean_luma: seam.deltaMeanLuma,
          delta_tint_rg: seam.deltaTintRG,
          delta_tint_bg: seam.deltaTintBG,
          tint_delta_mag: tintMag,
          passed,
          warnings: seamWarnings,
        });
      }
    }
  }

  // Delivery movie checks (final_movie.mp4 / edited_movie.mp4)
  const checkDelivery = async (kind: "final" | "edited", filename: string) => {
    const moviePath = path.join(outDir, filename);
    if (!fsSync.existsSync(moviePath)) return;

    const probe = await probeMediaStreams(moviePath);
    const fps = probe?.video?.fps && probe.video.fps > 0 ? probe.video.fps : 24;

    // Build exact cut frames so intentional edits never trigger false flicker/pop alarms
    const cutFrames: number[] = [];
    if (kind === "edited") {
      const edlPath = path.join(outDir, "edl.json");
      if (fsSync.existsSync(edlPath)) {
        try {
          const edl = JSON.parse(await fs.readFile(edlPath, "utf-8"));
          if (Array.isArray(edl?.decisions)) {
            for (let i = 1; i < edl.decisions.length; i++) {
              const recIn = Number(edl.decisions[i]?.record_in_s);
              if (Number.isFinite(recIn) && recIn > 0) {
                cutFrames.push(Math.round(recIn * fps));
              }
            }
          }
        } catch {
          // ignore malformed edl.json
        }
      }
    } else {
      let cursorSec = 0;
      for (const { shot } of allSceneShots) {
        let dur = shotDurationMap.get(shot.shot_id);
        if (dur === undefined) {
          const ms = manifest?.shots.find((s) => s.shot_id === shot.shot_id);
          const p = resolveDirectorFile(
            outDir,
            ms?.assembled_path,
            path.join("shots", shot.shot_id, "final_shot.mp4"),
          );
          if (p) {
            const sp = await probeMediaStreams(p);
            dur = sp?.formatDurationSec ?? undefined;
          }
        }
        if (dur !== undefined && dur > 0) {
          if (cursorSec > 0) {
            cutFrames.push(Math.round(cursorSec * fps));
          }
          cursorSec += dur;
        }
      }
    }

    const videoQa = await analyzeClipSignalQa(moviePath, {
      cutFrames,
      strictFlash: options.strictFlash,
    });
    const dDefects = [...videoQa.defects];
    const dWarnings = [...videoQa.warnings];

    if (!videoQa.colorTags.bt709Complete) {
      const msg = `Missing explicit BT.709 limited-range tags (cs=${videoQa.colorTags.colorSpace}, cp=${videoQa.colorTags.colorPrimaries}, trc=${videoQa.colorTags.colorTransfer}, range=${videoQa.colorTags.colorRange})`;
      if (strict) dDefects.push(msg);
      else dWarnings.push(msg);
    }
    if (
      probe?.avDriftSec !== null &&
      probe?.avDriftSec !== undefined &&
      probe.avDriftSec > DELIVERY_AV_DRIFT_LIMIT_SEC
    ) {
      dDefects.push(
        `A/V duration drift ${probe.avDriftSec.toFixed(3)}s exceeds ${DELIVERY_AV_DRIFT_LIMIT_SEC}s`,
      );
    }

    let audioLufs: number | null = null;
    let audioTruePeak: number | null = null;
    let audioClipped: number | null = null;
    let audioClicks: number | null = null;
    let audioSofChop: boolean | null = null;
    let audioEofChop: boolean | null = null;
    let audioHfSteps: number | null = null;

    if (probe?.audio) {
      try {
        const decoded = await decodeAudioToF32Stereo(moviePath);
        const audioQa = analyzeAudioSignalQa(decoded.samples, decoded.sampleRate, {
          minLufs: -24,
          maxLufs: -12,
          maxTruePeakDbtp: -1.0,
        });
        audioLufs = audioQa.integratedLufs;
        audioTruePeak = audioQa.truePeakDbtp;
        audioClipped = audioQa.clippedSamples;
        audioClicks = audioQa.clickCount;
        audioSofChop = audioQa.sofChop;
        audioEofChop = audioQa.eofChop;
        audioHfSteps = audioQa.hfFloorSteps.length;

        if (audioQa.integratedLufs > -55) {
          dDefects.push(...audioQa.defects);
        } else {
          dWarnings.push(
            `Delivery audio is silent or near-silent (${audioQa.integratedLufs.toFixed(1)} LUFS)`,
          );
        }
        dWarnings.push(...audioQa.warnings);
      } catch (err) {
        dDefects.push(`Failed decoding delivery audio: ${(err as Error).message}`);
      }
    }

    const passed = dDefects.length === 0;
    for (const d of dDefects) topDefects.push(`[${kind}] ${d}`);
    for (const w of dWarnings) topWarnings.push(`[${kind}] ${w}`);

    deliveries.push({
      kind,
      file_path: moviePath,
      passed,
      frame_count: videoQa.frameCount,
      duration_sec: videoQa.durationSec,
      av_drift_sec: probe?.avDriftSec ?? null,
      bt709_complete: videoQa.colorTags.bt709Complete,
      cut_frames: cutFrames,
      black_frame_ratio: videoQa.blackFrameRatio,
      frozen_frame_ratio: videoQa.frozenFrameRatio,
      pop_event_count: videoQa.popEvents.length,
      mean_shimmer: videoQa.flicker.meanShimmer,
      max_general_flash_rate: videoQa.flash.maxGeneralRatePerSec,
      max_red_flash_rate: videoQa.flash.maxRedRatePerSec,
      audio_lufs: audioLufs,
      audio_true_peak_dbtp: audioTruePeak,
      audio_clipped_samples: audioClipped,
      audio_click_count: audioClicks,
      audio_sof_chop: audioSofChop,
      audio_eof_chop: audioEofChop,
      audio_hf_steps: audioHfSteps,
      defects: dDefects,
      warnings: dWarnings,
    });
  };

  if (!options.shotId) {
    if (target === "all" || target === "final") {
      await checkDelivery("final", "final_movie.mp4");
    }
    if (target === "all" || target === "edited") {
      await checkDelivery("edited", "edited_movie.mp4");
    }
  }

  const report: DirectorQaReport = DirectorQaReportSchema.parse({
    movie_id: options.movieId,
    director_dir: outDir,
    target,
    strict,
    passed: topDefects.length === 0,
    summary: {
      shots_checked: shotResults.length,
      shots_failed: shotResults.filter((s) => !s.passed).length,
      cut_seams_checked: cutSeams.length,
      cut_seams_flagged: cutSeams.filter((s) => s.warnings.length > 0).length,
      deliveries_checked: deliveries.length,
      deliveries_failed: deliveries.filter((d) => !d.passed).length,
    },
    shots: shotResults,
    cut_seams: cutSeams,
    deliveries,
    defects: topDefects,
    warnings: topWarnings,
  });

  await writeJsonAtomic(path.join(outDir, "qa_report.json"), report);
  return report;
}
