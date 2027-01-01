import { execa } from "execa";
import fsSync from "node:fs";
import fs from "node:fs/promises";
import path from "node:path";
import { z } from "zod";

export const SceneSoundEntrySchema = z.object({
  scene_id: z.string(),
  shot_ids: z.array(z.string()),
  duration_sec: z.number(),
  room_tone_path: z.string().optional(),
  room_tone_prompt: z.string().optional(),
  room_tone_hash: z.string().optional(),
  score_path: z.string().optional(),
  score_cue: z.string().optional(),
  rewritten_caption: z.string().optional(),
  lyrics: z.string().optional(),
  instrumental: z.boolean().optional(),
  score_hash: z.string().optional(),
  music_model: z.enum(["minimax-music-3", "acestep-1.5"]).optional(),
  seed: z.number().optional(),
});

export const SoundManifestSchema = z.object({
  movie_id: z.string(),
  sfx_model: z.enum(["moss-sfx-2", "stable-audio"]),
  music_model: z.enum(["minimax-music-3", "acestep-1.5"]),
  scenes: z.record(z.string(), SceneSoundEntrySchema),
});

export type SceneSoundEntry = z.infer<typeof SceneSoundEntrySchema>;
export type SoundManifest = z.infer<typeof SoundManifestSchema>;

export interface TimelineSceneSpan {
  sceneId: string;
  startSec: number;
  endSec: number;
}

export interface TimelineMixOptions {
  /** Directory used to resolve relative paths in `soundManifest` (defaults to dirname of video). */
  baseDir?: string;
  skipRoomTone?: boolean;
  skipMusic?: boolean;
  /** Playback volume multiplier for continuous scene music (default: 0.30). */
  musicVolume?: number;
  /** Playback volume multiplier for continuous scene room tone (default: 0.15). */
  roomToneVolume?: number;
  /** Apply FFmpeg sidechain ducking to music using the dialogue/SFX bus (default: true). */
  duckMusic?: boolean;
}

async function probeDurationSec(filePath: string): Promise<number | null> {
  try {
    const { stdout } = await execa("ffprobe", [
      "-v",
      "error",
      "-show_entries",
      "format=duration",
      "-of",
      "default=noprint_wrappers=1:nokey=1",
      filePath,
    ]);
    const val = parseFloat(stdout.trim());
    return Number.isFinite(val) && val > 0 ? val : null;
  } catch {
    return null;
  }
}

async function hasAudioStream(filePath: string): Promise<boolean> {
  try {
    const { stdout } = await execa("ffprobe", [
      "-v",
      "error",
      "-select_streams",
      "a",
      "-show_entries",
      "stream=codec_type",
      "-of",
      "csv=p=0",
      filePath,
    ]);
    return stdout.trim().length > 0;
  } catch {
    return false;
  }
}

function resolveSoundPath(baseDir: string, filePath: string): string {
  return path.isAbsolute(filePath) ? filePath : path.resolve(baseDir, filePath);
}

/**
 * Loads `<outDir>/audio/sound_manifest.json` if it exists and passes schema validation.
 */
export async function loadSoundManifest(
  outDir: string,
): Promise<SoundManifest | null> {
  const manifestPath = path.join(outDir, "audio", "sound_manifest.json");
  if (!fsSync.existsSync(manifestPath)) return null;
  try {
    const raw = await fs.readFile(manifestPath, "utf-8");
    return SoundManifestSchema.parse(JSON.parse(raw));
  } catch {
    return null;
  }
}

/**
 * Computes contiguous `TimelineSceneSpan[]` entries from an ordered list of
 * `{ sceneId, durationSec }` items.
 */
export function buildContiguousSceneSpans(
  items: Array<{ sceneId: string; durationSec: number }>,
): TimelineSceneSpan[] {
  const spans: TimelineSceneSpan[] = [];
  let cursor = 0;
  for (const item of items) {
    const dur = Math.max(0, item.durationSec);
    if (dur <= 0) continue;
    const prev = spans[spans.length - 1];
    if (prev && prev.sceneId === item.sceneId) {
      prev.endSec = Number((prev.endSec + dur).toFixed(4));
    } else {
      spans.push({
        sceneId: item.sceneId,
        startSec: Number(cursor.toFixed(4)),
        endSec: Number((cursor + dur).toFixed(4)),
      });
    }
    cursor += dur;
  }
  return spans;
}

/**
 * Mixes continuous scene-level room tone (looped) and MiniMax Music 3 / AceStep score
 * tracks onto an assembled movie video with stream-copied video and FFmpeg sidechain
 * ducking under dialogue/SFX. Returns `false` when no matching tracks are available.
 */
export async function mixTimelineSoundBed(
  inputVideoPath: string,
  outputVideoPath: string,
  soundManifest: SoundManifest,
  sceneSpans: TimelineSceneSpan[],
  options: TimelineMixOptions = {},
): Promise<boolean> {
  const baseDir = options.baseDir || path.dirname(path.resolve(inputVideoPath));
  const roomToneVol = options.roomToneVolume ?? 0.15;
  const musicVol = options.musicVolume ?? 0.3;
  const duckMusic = options.duckMusic !== false;

  const activeRoomTones: Array<{ absPath: string; span: TimelineSceneSpan }> = [];
  const activeScores: Array<{
    absPath: string;
    span: TimelineSceneSpan;
    probedDur: number | null;
  }> = [];

  for (const span of sceneSpans) {
    const spanDur = span.endSec - span.startSec;
    if (spanDur <= 0.05) continue;
    const entry = soundManifest.scenes[span.sceneId];
    if (!entry) continue;

    if (!options.skipRoomTone && entry.room_tone_path) {
      const absRt = resolveSoundPath(baseDir, entry.room_tone_path);
      if (fsSync.existsSync(absRt)) {
        activeRoomTones.push({ absPath: absRt, span });
      }
    }
    if (!options.skipMusic && entry.score_path) {
      const absScore = resolveSoundPath(baseDir, entry.score_path);
      if (fsSync.existsSync(absScore)) {
        const probedDur = await probeDurationSec(absScore);
        activeScores.push({ absPath: absScore, span, probedDur });
      }
    }
  }

  if (activeRoomTones.length === 0 && activeScores.length === 0) {
    return false;
  }

  const absInput = path.resolve(inputVideoPath);
  const absOutput = path.resolve(outputVideoPath);
  const baseHasAudio = await hasAudioStream(absInput);

  const inputArgs: string[] = ["-i", absInput];
  let nextInputIdx = 1;
  const filters: string[] = [];

  // 1. Base dialogue + SFX bus
  const needSidechain = duckMusic && baseHasAudio && activeScores.length > 0;
  let baseLabel = "[base_mix]";
  if (baseHasAudio) {
    if (needSidechain) {
      filters.push(
        "[0:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,asplit=2[base_mix][base_sc]",
      );
    } else {
      filters.push(
        "[0:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[base_mix]",
      );
    }
  } else {
    const movieDur = (await probeDurationSec(absInput)) ?? Math.max(...sceneSpans.map((s) => s.endSec));
    inputArgs.push(
      "-f",
      "lavfi",
      "-t",
      movieDur.toFixed(4),
      "-i",
      "anullsrc=channel_layout=stereo:sample_rate=48000",
    );
    filters.push(
      `[${nextInputIdx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[base_mix]`,
    );
    nextInputIdx++;
  }

  const masterInputs: string[] = [baseLabel];

  // 2. Scene room-tone beds (looped across each span with boundary fades)
  const rtLabels: string[] = [];
  for (let i = 0; i < activeRoomTones.length; i++) {
    const { absPath, span } = activeRoomTones[i];
    const spanDur = span.endSec - span.startSec;
    const fadeDur = Math.min(0.35, spanDur / 4);
    const fadeOutStart = Math.max(0, spanDur - fadeDur);
    const startMs = Math.max(0, Math.round(span.startSec * 1000));
    const delayFilter = startMs > 0 ? `,adelay=${startMs}|${startMs}` : "";
    inputArgs.push("-stream_loop", "-1", "-i", absPath);
    const label = `[rt_${i}]`;
    filters.push(
      `[${nextInputIdx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,atrim=0:${spanDur.toFixed(4)},asetpts=PTS-STARTPTS,afade=t=in:st=0:d=${fadeDur.toFixed(4)},afade=t=out:st=${fadeOutStart.toFixed(4)}:d=${fadeDur.toFixed(4)}${delayFilter},volume=${roomToneVol}${label}`,
    );
    rtLabels.push(label);
    nextInputIdx++;
  }
  if (rtLabels.length === 1) {
    masterInputs.push(rtLabels[0]);
  } else if (rtLabels.length > 1) {
    filters.push(
      `${rtLabels.join("")}amix=inputs=${rtLabels.length}:duration=longest:dropout_transition=0:normalize=0[bed_bus]`,
    );
    masterInputs.push("[bed_bus]");
  }

  // 3. Scene music/score beds (respecting actual probed duration since MiniMax max_duration is a ceiling)
  const scoreLabels: string[] = [];
  for (let i = 0; i < activeScores.length; i++) {
    const { absPath, span, probedDur } = activeScores[i];
    const spanDur = span.endSec - span.startSec;
    const effectiveDur = Math.max(
      0.1,
      Math.min(spanDur, probedDur ?? spanDur),
    );
    const fadeIn = Math.min(0.5, effectiveDur / 4);
    const fadeOut = Math.min(1.5, effectiveDur / 3);
    const fadeOutStart = Math.max(0, effectiveDur - fadeOut);
    const startMs = Math.max(0, Math.round(span.startSec * 1000));
    const delayFilter = startMs > 0 ? `,adelay=${startMs}|${startMs}` : "";
    inputArgs.push("-i", absPath);
    const label = `[sc_${i}]`;
    filters.push(
      `[${nextInputIdx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,atrim=0:${effectiveDur.toFixed(4)},asetpts=PTS-STARTPTS,afade=t=in:st=0:d=${fadeIn.toFixed(4)},afade=t=out:st=${fadeOutStart.toFixed(4)}:d=${fadeOut.toFixed(4)}${delayFilter},volume=${musicVol}${label}`,
    );
    scoreLabels.push(label);
    nextInputIdx++;
  }
  if (scoreLabels.length > 0) {
    let musicRawLabel = scoreLabels[0];
    if (scoreLabels.length > 1) {
      filters.push(
        `${scoreLabels.join("")}amix=inputs=${scoreLabels.length}:duration=longest:dropout_transition=0:normalize=0[music_raw]`,
      );
      musicRawLabel = "[music_raw]";
    }
    if (needSidechain) {
      filters.push(
        `${musicRawLabel}[base_sc]sidechaincompress=threshold=0.03:ratio=5:attack=40:release=450:makeup=1[music_bus]`,
      );
      masterInputs.push("[music_bus]");
    } else {
      masterInputs.push(musicRawLabel);
    }
  }

  filters.push(
    `${masterInputs.join("")}amix=inputs=${masterInputs.length}:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.95[aout]`,
  );

  const inPlace = absInput === absOutput;
  const targetOut = inPlace
    ? path.join(
        path.dirname(absOutput),
        `.mix_${process.pid}_${Math.random().toString(36).slice(2, 8)}.mp4`,
      )
    : absOutput;

  try {
    await execa("ffmpeg", [
      "-hide_banner",
      "-y",
      ...inputArgs,
      "-filter_complex",
      filters.join(";"),
      "-map",
      "0:v",
      "-map",
      "[aout]",
      "-c:v",
      "copy",
      "-c:a",
      "aac",
      "-ar",
      "48000",
      "-ac",
      "2",
      "-b:a",
      "192k",
      "-movflags",
      "+faststart",
      targetOut,
    ]);
    if (inPlace) {
      await fs.rename(targetOut, absOutput);
    }
    return true;
  } catch (err) {
    if (inPlace) {
      await fs.unlink(targetOut).catch(() => {});
    }
    throw err;
  }
}
