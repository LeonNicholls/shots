import fs from "node:fs/promises";
import path from "node:path";
import { execa } from "execa";
import { RELAYVSR_MAX_DURATION_SEC } from "../types/video-model";

export interface VideoProbeMetadata {
  durationSec: number;
  fps: number | null;
  nbFrames: number | null;
  hasAudio: boolean;
}

export interface VideoChunkRange {
  index: number;
  startFrame?: number;
  endFrame?: number;
  startSec: number;
  endSec: number;
}

export const RELAYVSR_CHUNK_TARGET_SEC = 14;
export const RELAYVSR_BATCH_TARGET_SEC = 14.5;

/**
 * Safely parses an FFprobe rational string (e.g., "24/1", "24000/1001") or decimal string.
 */
export function parseFraction(raw?: string): number | null {
  if (!raw || typeof raw !== "string") return null;
  const trimmed = raw.trim();
  if (!trimmed || trimmed === "N/A") return null;
  if (trimmed.includes("/")) {
    const parts = trimmed.split("/");
    if (parts.length !== 2) return null;
    const num = Number(parts[0]);
    const den = Number(parts[1]);
    if (!Number.isFinite(num) || !Number.isFinite(den) || den <= 0) return null;
    return num / den;
  }
  const val = Number(trimmed);
  return Number.isFinite(val) && val > 0 ? val : null;
}

function parsePositiveFloat(raw: unknown): number | null {
  if (raw === undefined || raw === null) return null;
  const val = typeof raw === "number" ? raw : parseFloat(String(raw));
  return Number.isFinite(val) && val > 0 ? val : null;
}

function parsePositiveInt(raw: unknown): number | null {
  if (raw === undefined || raw === null) return null;
  const val = typeof raw === "number" ? raw : parseInt(String(raw), 10);
  return Number.isFinite(val) && val > 0 ? Math.floor(val) : null;
}

/**
 * Probes structured video metadata via ffprobe JSON output.
 * Returns null if ffprobe fails or no valid positive duration can be determined.
 */
export async function probeVideoMetadata(
  filePath: string,
): Promise<VideoProbeMetadata | null> {
  const absPath = path.resolve(filePath);
  try {
    const { stdout } = await execa("ffprobe", [
      "-v",
      "error",
      "-print_format",
      "json",
      "-show_format",
      "-show_streams",
      "-count_packets",
      absPath,
    ]);
    const parsed = JSON.parse(stdout) as {
      streams?: Array<Record<string, unknown>>;
      format?: Record<string, unknown>;
    };
    const streams = Array.isArray(parsed.streams) ? parsed.streams : [];
    const videoStream = streams.find((s) => s.codec_type === "video");
    const hasAudio = streams.some((s) => s.codec_type === "audio");

    const streamDuration = parsePositiveFloat(videoStream?.duration);
    const formatDuration = parsePositiveFloat(parsed.format?.duration);
    const candidates = [streamDuration, formatDuration].filter(
      (v): v is number => v !== null,
    );
    if (candidates.length === 0) return null;
    const durationSec = Math.max(...candidates);

    const fps =
      parseFraction(videoStream?.avg_frame_rate as string | undefined) ??
      parseFraction(videoStream?.r_frame_rate as string | undefined);

    const nbFrames =
      parsePositiveInt(videoStream?.nb_frames) ??
      parsePositiveInt(videoStream?.nb_read_packets) ??
      (fps !== null ? Math.round(durationSec * fps) : null);

    return {
      durationSec,
      fps,
      nbFrames,
      hasAudio,
    };
  } catch {
    return null;
  }
}

/**
 * Computes contiguous, balanced half-open chunk ranges so no chunk exceeds targetChunkSec
 * (well under maxDurationSec) and there are no tiny 1-2 frame runt tail chunks.
 */
export function computeBalancedChunkRanges(
  durationSec: number,
  totalFrames: number | null,
  maxDurationSec: number = RELAYVSR_MAX_DURATION_SEC,
  targetChunkSec: number = RELAYVSR_CHUNK_TARGET_SEC,
): VideoChunkRange[] {
  if (durationSec <= maxDurationSec) {
    return [
      {
        index: 0,
        ...(totalFrames && totalFrames > 0
          ? { startFrame: 0, endFrame: totalFrames }
          : {}),
        startSec: 0,
        endSec: durationSec,
      },
    ];
  }

  const numChunks = Math.max(2, Math.ceil(durationSec / targetChunkSec));
  const ranges: VideoChunkRange[] = [];

  if (totalFrames && totalFrames >= numChunks) {
    for (let i = 0; i < numChunks; i++) {
      const startFrame = Math.floor((i * totalFrames) / numChunks);
      const endFrame = Math.floor(((i + 1) * totalFrames) / numChunks);
      const startSec = (startFrame / totalFrames) * durationSec;
      const endSec = (endFrame / totalFrames) * durationSec;
      ranges.push({
        index: i,
        startFrame,
        endFrame,
        startSec,
        endSec,
      });
    }
    return ranges;
  }

  for (let i = 0; i < numChunks; i++) {
    const startSec = (i / numChunks) * durationSec;
    const endSec = ((i + 1) / numChunks) * durationSec;
    ranges.push({
      index: i,
      startSec,
      endSec,
    });
  }
  return ranges;
}

/**
 * Splits a video into frame-exact (or timestamp-exact) video-only chunks for upscaling.
 */
export async function splitVideoIntoChunks(
  inputPath: string,
  chunks: VideoChunkRange[],
  tempDir: string,
): Promise<string[]> {
  await fs.mkdir(tempDir, { recursive: true });
  const absInput = path.resolve(inputPath);
  const outputPaths: string[] = [];

  for (const chunk of chunks) {
    const chunkFilename = `chunk_${String(chunk.index).padStart(3, "0")}.mp4`;
    const chunkPath = path.join(tempDir, chunkFilename);
    const hasFrameBounds =
      chunk.startFrame !== undefined && chunk.endFrame !== undefined;
    const filterExpr = hasFrameBounds
      ? `trim=start_frame=${chunk.startFrame}:end_frame=${chunk.endFrame},setpts=PTS-STARTPTS`
      : `trim=start=${chunk.startSec}:end=${chunk.endSec},setpts=PTS-STARTPTS`;

    await execa("ffmpeg", [
      "-y",
      "-i",
      absInput,
      "-vf",
      filterExpr,
      "-fps_mode",
      "passthrough",
      "-an",
      "-c:v",
      "libx264",
      "-crf",
      "12",
      "-preset",
      "fast",
      "-pix_fmt",
      "yuv420p",
      chunkPath,
    ]);
    outputPaths.push(chunkPath);
  }

  return outputPaths;
}

/**
 * Concatenates upscaled video-only chunks via stream copy and remuxes the original untouched
 * audio stream (falling back to AAC 192k if stream-copy muxing is unsupported for the container).
 */
export async function stitchUpscaledChunks(
  chunkPaths: string[],
  originalInputPath: string,
  hasAudio: boolean,
  outputPath: string,
  tempDir: string,
): Promise<string> {
  await fs.mkdir(tempDir, { recursive: true });
  await fs.mkdir(path.dirname(outputPath), { recursive: true });

  const concatListPath = path.join(tempDir, "concat_list.txt");
  const concatContent = chunkPaths
    .map((p) => `file '${path.resolve(p).replace(/'/g, "'\\''")}'`)
    .join("\n");
  await fs.writeFile(concatListPath, concatContent, "utf-8");

  if (hasAudio) {
    const absOriginal = path.resolve(originalInputPath);
    try {
      await execa("ffmpeg", [
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        concatListPath,
        "-i",
        absOriginal,
        "-map",
        "0:v",
        "-map",
        "1:a?",
        "-c:v",
        "copy",
        "-c:a",
        "copy",
        "-movflags",
        "+faststart",
        outputPath,
      ]);
      return outputPath;
    } catch {
      await execa("ffmpeg", [
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        concatListPath,
        "-i",
        absOriginal,
        "-map",
        "0:v",
        "-map",
        "1:a?",
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        outputPath,
      ]);
      return outputPath;
    }
  }

  await execa("ffmpeg", [
    "-y",
    "-f",
    "concat",
    "-safe",
    "0",
    "-i",
    concatListPath,
    "-map",
    "0:v",
    "-c:v",
    "copy",
    "-movflags",
    "+faststart",
    outputPath,
  ]);
  return outputPath;
}

/**
 * Greedily packs consecutive items into batches whose summed duration does not exceed maxBatchSec.
 * Any single item longer than maxBatchSec occupies its own batch. Input order is preserved.
 */
export function packDurationBatches<T extends { durationSec: number }>(
  items: T[],
  maxBatchSec: number = RELAYVSR_BATCH_TARGET_SEC,
): T[][] {
  if (items.length === 0) return [];
  const batches: T[][] = [];
  let current: T[] = [];
  let currentDuration = 0;

  for (const item of items) {
    if (current.length > 0 && currentDuration + item.durationSec > maxBatchSec) {
      batches.push(current);
      current = [item];
      currentDuration = item.durationSec;
    } else {
      current.push(item);
      currentDuration += item.durationSec;
    }
  }
  if (current.length > 0) {
    batches.push(current);
  }
  return batches;
}
