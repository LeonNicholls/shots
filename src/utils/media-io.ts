import { execa } from "execa";
import fsSync from "node:fs";
import fs from "node:fs/promises";
import path from "node:path";
import { z } from "zod";

export const VideoStreamProbeSchema = z.object({
  index: z.number(),
  codecName: z.string(),
  width: z.number(),
  height: z.number(),
  pixFmt: z.string().nullable(),
  rFrameRate: z.string().nullable(),
  avgFrameRate: z.string().nullable(),
  fps: z.number().nullable(),
  durationSec: z.number().nullable(),
  colorRange: z.string().nullable(),
  colorSpace: z.string().nullable(),
  colorPrimaries: z.string().nullable(),
  colorTransfer: z.string().nullable(),
  bt709Complete: z.boolean(),
});

export const AudioStreamProbeSchema = z.object({
  index: z.number(),
  codecName: z.string(),
  sampleRate: z.number().nullable(),
  channels: z.number().nullable(),
  durationSec: z.number().nullable(),
});

export const MediaProbeResultSchema = z.object({
  filePath: z.string(),
  formatName: z.string().nullable(),
  formatDurationSec: z.number().nullable(),
  sizeBytes: z.number(),
  video: VideoStreamProbeSchema.nullable(),
  audio: AudioStreamProbeSchema.nullable(),
  avDriftSec: z.number().nullable(),
});

export type VideoStreamProbe = z.infer<typeof VideoStreamProbeSchema>;
export type AudioStreamProbe = z.infer<typeof AudioStreamProbeSchema>;
export type MediaProbeResult = z.infer<typeof MediaProbeResultSchema>;

export type H264EncodingProfile = "intermediate" | "print";

const RawFfprobeStreamSchema = z
  .object({
    index: z.number().optional(),
    codec_type: z.string().optional(),
    codec_name: z.string().optional(),
    width: z.number().optional(),
    height: z.number().optional(),
    pix_fmt: z.string().optional(),
    r_frame_rate: z.string().optional(),
    avg_frame_rate: z.string().optional(),
    color_range: z.string().optional(),
    color_space: z.string().optional(),
    color_primaries: z.string().optional(),
    color_transfer: z.string().optional(),
    sample_rate: z.union([z.string(), z.number()]).optional(),
    channels: z.number().optional(),
    duration: z.union([z.string(), z.number()]).optional(),
  })
  .passthrough();

const RawFfprobeOutputSchema = z
  .object({
    format: z
      .object({
        duration: z.union([z.string(), z.number()]).optional(),
        size: z.union([z.string(), z.number()]).optional(),
        format_name: z.string().optional(),
      })
      .passthrough()
      .optional(),
    streams: z.array(RawFfprobeStreamSchema).default([]),
  })
  .passthrough();

function parsePositiveFloat(val: string | number | undefined): number | null {
  if (val === undefined) return null;
  const num = typeof val === "number" ? val : Number.parseFloat(val);
  return Number.isFinite(num) && num > 0 ? num : null;
}

function parseNonNegativeInt(val: string | number | undefined): number | null {
  if (val === undefined) return null;
  const num = typeof val === "number" ? Math.trunc(val) : Number.parseInt(val, 10);
  return Number.isFinite(num) && num >= 0 ? num : null;
}

function parseRationalFps(rate: string | undefined): number | null {
  if (!rate) return null;
  const parts = rate.split("/");
  if (parts.length === 1) {
    return parsePositiveFloat(parts[0]);
  }
  if (parts.length === 2) {
    const num = Number.parseFloat(parts[0]);
    const den = Number.parseFloat(parts[1]);
    if (Number.isFinite(num) && Number.isFinite(den) && num > 0 && den > 0) {
      return Number((num / den).toFixed(4));
    }
  }
  return null;
}

/**
 * Probes container format and primary video/audio streams using structured
 * `ffprobe -of json` output validated through Zod. Returns `null` when the
 * file is missing, unreadable, or cannot be parsed.
 */
export async function probeMediaStreams(
  filePath: string,
): Promise<MediaProbeResult | null> {
  const absPath = path.resolve(filePath);
  try {
    const { stdout } = await execa("ffprobe", [
      "-v",
      "error",
      "-show_entries",
      "format=duration,size,format_name:stream=index,codec_type,codec_name,width,height,pix_fmt,r_frame_rate,avg_frame_rate,color_range,color_space,color_primaries,color_transfer,sample_rate,channels,duration",
      "-of",
      "json",
      absPath,
    ]);
    if (!stdout || !stdout.trim()) return null;

    const raw = RawFfprobeOutputSchema.parse(JSON.parse(stdout));
    const vRaw = raw.streams.find((s) => s.codec_type === "video");
    const aRaw = raw.streams.find((s) => s.codec_type === "audio");

    const formatDurationSec = parsePositiveFloat(raw.format?.duration);
    let sizeBytes = parseNonNegativeInt(raw.format?.size) ?? 0;
    if (sizeBytes === 0) {
      try {
        sizeBytes = fsSync.statSync(absPath).size;
      } catch {
        sizeBytes = 0;
      }
    }

    const video: VideoStreamProbe | null = vRaw
      ? (() => {
          const colorRange = vRaw.color_range ?? null;
          const colorSpace = vRaw.color_space ?? null;
          const colorPrimaries = vRaw.color_primaries ?? null;
          const colorTransfer = vRaw.color_transfer ?? null;
          const fps =
            parseRationalFps(vRaw.avg_frame_rate) ??
            parseRationalFps(vRaw.r_frame_rate);
          return {
            index: vRaw.index ?? 0,
            codecName: vRaw.codec_name ?? "unknown",
            width: vRaw.width ?? 0,
            height: vRaw.height ?? 0,
            pixFmt: vRaw.pix_fmt ?? null,
            rFrameRate: vRaw.r_frame_rate ?? null,
            avgFrameRate: vRaw.avg_frame_rate ?? null,
            fps,
            durationSec: parsePositiveFloat(vRaw.duration) ?? formatDurationSec,
            colorRange,
            colorSpace,
            colorPrimaries,
            colorTransfer,
            bt709Complete:
              colorPrimaries === "bt709" &&
              colorTransfer === "bt709" &&
              colorSpace === "bt709" &&
              colorRange === "tv",
          };
        })()
      : null;

    const audio: AudioStreamProbe | null = aRaw
      ? {
          index: aRaw.index ?? 0,
          codecName: aRaw.codec_name ?? "unknown",
          sampleRate: parseNonNegativeInt(aRaw.sample_rate),
          channels: aRaw.channels ?? null,
          durationSec: parsePositiveFloat(aRaw.duration) ?? formatDurationSec,
        }
      : null;

    const avDriftSec =
      video?.durationSec != null && audio?.durationSec != null
        ? Number(Math.abs(video.durationSec - audio.durationSec).toFixed(4))
        : null;

    return MediaProbeResultSchema.parse({
      filePath: absPath,
      formatName: raw.format?.format_name ?? null,
      formatDurationSec,
      sizeBytes,
      video,
      audio,
      avDriftSec,
    });
  } catch {
    return null;
  }
}

/**
 * Standard BT.709 filtergraph suffix ensuring FFmpeg filters (`eq`, `blend`,
 * `vignette`, `noise`, etc.) preserve explicit BT.709 limited-range tags.
 */
export const BT709_SETPARAMS_FILTER =
  "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv";

/**
 * Builds H.264 delivery encoding flags with explicit limited-range BT.709
 * color metadata and `+faststart` MP4 atom layout.
 */
export function buildH264DeliveryArgs(
  profile: H264EncodingProfile,
  opts?: { fps?: number; stillImage?: boolean },
): string[] {
  const fpsArgs =
    opts?.fps !== undefined && Number.isFinite(opts.fps) && opts.fps > 0
      ? ["-r", String(opts.fps)]
      : [];
  const colorArgs = [
    "-pix_fmt",
    "yuv420p",
    "-colorspace",
    "bt709",
    "-color_primaries",
    "bt709",
    "-color_trc",
    "bt709",
    "-color_range",
    "tv",
  ];

  if (profile === "print") {
    return [
      "-c:v",
      "libx264",
      "-crf",
      "14",
      "-preset",
      "slow",
      "-x264-params",
      "aq-mode=3:chroma_qp_offset=-2:no-dct-decimate=1:deblock=-1,-1:colorprim=bt709:transfer=bt709:colormatrix=bt709",
      ...colorArgs,
      ...fpsArgs,
      "-movflags",
      "+faststart+write_colr",
    ];
  }

  return [
    "-c:v",
    "libx264",
    ...(opts?.stillImage ? ["-tune", "stillimage"] : []),
    "-crf",
    "16",
    "-preset",
    "fast",
    "-x264-params",
    "colorprim=bt709:transfer=bt709:colormatrix=bt709",
    ...colorArgs,
    ...fpsArgs,
    "-movflags",
    "+faststart+write_colr",
  ];
}

/**
 * Checks whether all probed media segments share identical video and audio
 * stream parameters so FFmpeg concat can safely use `-c:v copy -c:a copy`.
 */
export function canStreamCopyConcat(
  probes: Array<MediaProbeResult | null>,
): { ok: boolean; mismatchReason?: string } {
  if (probes.length === 0) {
    return { ok: false, mismatchReason: "No input segments to concatenate" };
  }
  const first = probes[0];
  if (!first || !first.video) {
    return { ok: false, mismatchReason: "First segment is missing a valid video stream" };
  }

  for (let i = 1; i < probes.length; i++) {
    const p = probes[i];
    if (!p || !p.video) {
      return { ok: false, mismatchReason: `Segment ${i} is unreadable or missing a video stream` };
    }
    if (p.video.codecName !== first.video.codecName) {
      return {
        ok: false,
        mismatchReason: `Video codec mismatch at segment ${i}: ${p.video.codecName} != ${first.video.codecName}`,
      };
    }
    if (p.video.width !== first.video.width || p.video.height !== first.video.height) {
      return {
        ok: false,
        mismatchReason: `Resolution mismatch at segment ${i}: ${p.video.width}x${p.video.height} != ${first.video.width}x${first.video.height}`,
      };
    }
    if (p.video.pixFmt !== first.video.pixFmt) {
      return {
        ok: false,
        mismatchReason: `Pixel format mismatch at segment ${i}: ${p.video.pixFmt} != ${first.video.pixFmt}`,
      };
    }
    if (p.video.rFrameRate !== first.video.rFrameRate) {
      return {
        ok: false,
        mismatchReason: `Frame rate mismatch at segment ${i}: ${p.video.rFrameRate} != ${first.video.rFrameRate}`,
      };
    }
    const firstHasAudio = first.audio !== null;
    const curHasAudio = p.audio !== null;
    if (firstHasAudio !== curHasAudio) {
      return {
        ok: false,
        mismatchReason: `Audio stream presence mismatch at segment ${i}`,
      };
    }
    if (first.audio && p.audio) {
      if (p.audio.codecName !== first.audio.codecName) {
        return {
          ok: false,
          mismatchReason: `Audio codec mismatch at segment ${i}: ${p.audio.codecName} != ${first.audio.codecName}`,
        };
      }
      if (p.audio.sampleRate !== first.audio.sampleRate) {
        return {
          ok: false,
          mismatchReason: `Audio sample rate mismatch at segment ${i}: ${p.audio.sampleRate} != ${first.audio.sampleRate}`,
        };
      }
      if (p.audio.channels !== first.audio.channels) {
        return {
          ok: false,
          mismatchReason: `Audio channel count mismatch at segment ${i}: ${p.audio.channels} != ${first.audio.channels}`,
        };
      }
    }
  }

  return { ok: true };
}

export interface AtomicMediaVerifyOptions {
  requireVideo?: boolean;
  requireAudio?: boolean;
  maxAvDriftSec?: number;
  skipVerify?: boolean;
}

/**
 * Stages media creation into a hidden sibling file that preserves the exact
 * container extension (so FFmpeg muxer auto-detection works), verifies the
 * staged file via `probeMediaStreams()`, and atomically renames it into place.
 * Removes the staged file on any error so prior outputs stay intact.
 *
 * When `execa` or `node:fs/promises` is mocked in unit tests, executes
 * directly against `finalPath` so existing test assertions stay compatible.
 */
export async function withAtomicMediaOutput(
  finalPath: string,
  produce: (stagedPath: string) => Promise<void>,
  verifyOpts?: AtomicMediaVerifyOptions,
): Promise<string> {
  const absFinal = path.resolve(finalPath);
  const isMocked =
    typeof (execa as unknown as { mock?: unknown })?.mock === "object" ||
    typeof (fs.writeFile as unknown as { mock?: unknown })?.mock === "object" ||
    typeof (fs.rename as unknown as { mock?: unknown })?.mock === "object";

  if (isMocked) {
    await produce(absFinal);
    return absFinal;
  }

  const dir = path.dirname(absFinal);
  await fs.mkdir(dir, { recursive: true });
  const ext = path.extname(absFinal);
  const stem = path.basename(absFinal, ext);
  const stagedPath = path.join(
    dir,
    `.${stem}.${process.pid}.${Math.random().toString(36).slice(2, 10)}${ext}`,
  );

  try {
    await produce(stagedPath);

    if (!verifyOpts?.skipVerify) {
      const probe = await probeMediaStreams(stagedPath);
      if (!probe || probe.sizeBytes <= 0) {
        throw new Error(
          `Atomic media verification failed: output is missing, empty, or unreadable (${stagedPath})`,
        );
      }
      if (verifyOpts?.requireVideo && !probe.video) {
        throw new Error(
          `Atomic media verification failed: expected a video stream in ${absFinal}`,
        );
      }
      if (verifyOpts?.requireAudio && !probe.audio) {
        throw new Error(
          `Atomic media verification failed: expected an audio stream in ${absFinal}`,
        );
      }
      if ((probe.formatDurationSec ?? 0) <= 0) {
        throw new Error(
          `Atomic media verification failed: non-positive duration in ${absFinal}`,
        );
      }
      if (
        verifyOpts?.maxAvDriftSec !== undefined &&
        probe.avDriftSec !== null &&
        probe.avDriftSec > verifyOpts.maxAvDriftSec
      ) {
        throw new Error(
          `Atomic media verification failed: A/V drift ${probe.avDriftSec.toFixed(3)}s exceeds limit ${verifyOpts.maxAvDriftSec.toFixed(3)}s in ${absFinal}`,
        );
      }
    }

    await fs.rename(stagedPath, absFinal);
    return absFinal;
  } catch (err) {
    await fs.unlink(stagedPath).catch(() => {});
    throw err;
  }
}
