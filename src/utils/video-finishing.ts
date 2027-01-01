import { createCanvas, loadImage } from "canvas";
import fsSync from "node:fs";
import path from "node:path";
import {
  aggregateFrameScopes,
  analyzeFrameScopes,
  extractSampledFramesRgb,
  type FrameScopes,
} from "./video-signal-qa";

export type DeflickerMode = "off" | "auto" | "on";

export const VALID_DEFLICKER_MODES: readonly DeflickerMode[] = [
  "off",
  "auto",
  "on",
];

export const DEFLICKER_AUTO_SHIMMER_THRESHOLD = 2.2;
export const DEFLICKER_FFMPEG_FILTER = "deflicker=mode=pm:size=5";

export function isValidDeflickerMode(value: string): value is DeflickerMode {
  return (VALID_DEFLICKER_MODES as readonly string[]).includes(value);
}

/**
 * Resolves whether per-shot cut-aware FFmpeg temporal deflicker should run.
 * In `auto` mode, enables `deflicker=mode=pm:size=5` only when measured
 * second-order luma shimmer meets or exceeds `2.2` (0..255 scale).
 */
export function resolveShotDeflickerFilter(
  mode: DeflickerMode,
  shimmerMean?: number | null,
): { enabled: boolean; filter: string | null } {
  if (mode === "off") return { enabled: false, filter: null };
  if (mode === "on") return { enabled: true, filter: DEFLICKER_FFMPEG_FILTER };
  const enabled =
    typeof shimmerMean === "number" &&
    Number.isFinite(shimmerMean) &&
    shimmerMean >= DEFLICKER_AUTO_SHIMMER_THRESHOLD;
  return {
    enabled,
    filter: enabled ? DEFLICKER_FFMPEG_FILTER : null,
  };
}

export interface ShotColorMatchPlan {
  shotId: string;
  sceneId: string;
  applied: boolean;
  deltaMeanLuma: number;
  brightness: number;
  gamma: number;
  rgbGains: { rr: number; gg: number; bb: number };
  ffmpegFilter: string | null;
  reason?: string;
}

function clamp(v: number, lo: number, hi: number): number {
  return v < lo ? lo : v > hi ? hi : v;
}

async function measureImageScopes(
  imagePath: string,
  width = 320,
  height = 180,
): Promise<FrameScopes | null> {
  try {
    const img = await loadImage(path.resolve(imagePath));
    const canvas = createCanvas(width, height);
    const ctx = canvas.getContext("2d");
    ctx.drawImage(img, 0, 0, width, height);
    const rgba = ctx.getImageData(0, 0, width, height).data;
    const rgb = new Uint8Array(width * height * 3);
    for (let i = 0; i < width * height; i++) {
      rgb[i * 3] = rgba[i * 4];
      rgb[i * 3 + 1] = rgba[i * 4 + 1];
      rgb[i * 3 + 2] = rgba[i * 4 + 2];
    }
    return analyzeFrameScopes(rgb, width, height);
  } catch {
    return null;
  }
}

async function measureMediaScopes(mediaPath: string): Promise<FrameScopes | null> {
  if (!mediaPath || !fsSync.existsSync(mediaPath)) return null;
  const ext = path.extname(mediaPath).toLowerCase();
  if (ext === ".png" || ext === ".jpg" || ext === ".jpeg" || ext === ".webp") {
    return measureImageScopes(mediaPath);
  }
  const sampled = await extractSampledFramesRgb(mediaPath, "mid3", {
    width: 320,
    height: 180,
  });
  if (sampled.frames.length === 0) return null;
  const list = sampled.frames.map((buf) =>
    analyzeFrameScopes(buf, sampled.width, sampled.height),
  );
  return aggregateFrameScopes(list);
}

/**
 * Pure computation of a conservative bounded exposure/WB correction filter
 * from measured `anchor` and `shot` scopes.
 */
export function computeShotColorMatchFilter(
  shotId: string,
  sceneId: string,
  anchor: FrameScopes,
  shot: FrameScopes,
  strength = 0.75,
): ShotColorMatchPlan {
  const s = clamp(strength, 0, 1);
  const deltaMeanLuma = Number((anchor.meanLuma - shot.meanLuma).toFixed(2));

  const aG = Math.max(8, anchor.midtoneG);
  const sG = Math.max(8, shot.midtoneG);
  const aR = Math.max(8, anchor.midtoneR);
  const sR = Math.max(8, shot.midtoneR);
  const aB = Math.max(8, anchor.midtoneB);
  const sB = Math.max(8, shot.midtoneB);

  const aRRatio = aR / aG;
  const sRRatio = sR / sG;
  const aBRatio = aB / aG;
  const sBRatio = sB / sG;

  const deltaRRatio = aRRatio - sRRatio;
  const deltaBRatio = aBRatio - sBRatio;

  // Conservative deadband: leave well-matched shots completely untouched.
  if (
    Math.abs(deltaMeanLuma) < 4.0 &&
    Math.max(Math.abs(deltaRRatio), Math.abs(deltaBRatio)) < 0.03
  ) {
    return {
      shotId,
      sceneId,
      applied: false,
      deltaMeanLuma,
      brightness: 0,
      gamma: 1,
      rgbGains: { rr: 1, gg: 1, bb: 1 },
      ffmpegFilter: null,
      reason: "within_deadband",
    };
  }

  const brightness = clamp((deltaMeanLuma / 255) * s * 0.6, -0.12, 0.12);
  const gammaRatio = Math.max(12, anchor.p50) / Math.max(12, shot.p50);
  const gamma = clamp(Math.pow(gammaRatio, 0.35 * s), 0.88, 1.12);
  const rr = clamp(1 + (aRRatio / sRRatio - 1) * s, 0.92, 1.08);
  const bb = clamp(1 + (aBRatio / sBRatio - 1) * s, 0.92, 1.08);

  const filterParts: string[] = [];
  if (Math.abs(brightness) >= 0.005 || Math.abs(gamma - 1) >= 0.01) {
    filterParts.push(
      `eq=brightness=${brightness.toFixed(4)}:gamma=${gamma.toFixed(4)}`,
    );
  }
  if (Math.abs(rr - 1) >= 0.008 || Math.abs(bb - 1) >= 0.008) {
    filterParts.push(
      `colorchannelmixer=rr=${rr.toFixed(4)}:gg=1.0000:bb=${bb.toFixed(4)}`,
    );
  }

  if (filterParts.length === 0) {
    return {
      shotId,
      sceneId,
      applied: false,
      deltaMeanLuma,
      brightness: 0,
      gamma: 1,
      rgbGains: { rr: 1, gg: 1, bb: 1 },
      ffmpegFilter: null,
      reason: "identity_after_quantization",
    };
  }

  return {
    shotId,
    sceneId,
    applied: true,
    deltaMeanLuma,
    brightness: Number(brightness.toFixed(4)),
    gamma: Number(gamma.toFixed(4)),
    rgbGains: {
      rr: Number(rr.toFixed(4)),
      gg: 1,
      bb: Number(bb.toFixed(4)),
    },
    ffmpegFilter: filterParts.join(","),
  };
}

/**
 * Plans bounded per-shot exposure and white-balance corrections per scene so
 * heterogeneous video cuts (e.g., Omni + LTX 2.5) align toward each scene's
 * anchor shot (first video shot, or `sceneAnchorPaths[sceneId]` when provided).
 * Fails open with `applied: false` if any clip or anchor cannot be sampled.
 */
export async function planSceneShotColorMatches(
  shots: Array<{ shotId: string; sceneId: string; videoPath: string }>,
  sceneAnchorPaths: Record<string, string | undefined> = {},
  opts?: { strength?: number },
): Promise<Map<string, ShotColorMatchPlan>> {
  const result = new Map<string, ShotColorMatchPlan>();
  const strength = opts?.strength ?? 0.75;

  const byScene = new Map<
    string,
    Array<{ shotId: string; sceneId: string; videoPath: string }>
  >();
  for (const s of shots) {
    const list = byScene.get(s.sceneId) ?? [];
    list.push(s);
    byScene.set(s.sceneId, list);
  }

  for (const [sceneId, sceneShots] of byScene.entries()) {
    if (sceneShots.length === 0) continue;

    // Prefer first shot's video as anchor; fall back to explicit scene anchor path.
    const explicitAnchor = sceneAnchorPaths[sceneId];
    let anchorScopes: FrameScopes | null = null;
    let anchorShotId: string | null = null;

    const firstVideoScopes = await measureMediaScopes(sceneShots[0].videoPath);
    if (firstVideoScopes) {
      anchorScopes = firstVideoScopes;
      anchorShotId = sceneShots[0].shotId;
    } else if (explicitAnchor) {
      anchorScopes = await measureMediaScopes(explicitAnchor);
    }

    if (!anchorScopes) {
      for (const s of sceneShots) {
        result.set(s.shotId, {
          shotId: s.shotId,
          sceneId,
          applied: false,
          deltaMeanLuma: 0,
          brightness: 0,
          gamma: 1,
          rgbGains: { rr: 1, gg: 1, bb: 1 },
          ffmpegFilter: null,
          reason: "anchor_unavailable",
        });
      }
      continue;
    }

    for (const s of sceneShots) {
      if (s.shotId === anchorShotId) {
        result.set(s.shotId, {
          shotId: s.shotId,
          sceneId,
          applied: false,
          deltaMeanLuma: 0,
          brightness: 0,
          gamma: 1,
          rgbGains: { rr: 1, gg: 1, bb: 1 },
          ffmpegFilter: null,
          reason: "scene_anchor",
        });
        continue;
      }

      const shotScopes = await measureMediaScopes(s.videoPath);
      if (!shotScopes) {
        result.set(s.shotId, {
          shotId: s.shotId,
          sceneId,
          applied: false,
          deltaMeanLuma: 0,
          brightness: 0,
          gamma: 1,
          rgbGains: { rr: 1, gg: 1, bb: 1 },
          ffmpegFilter: null,
          reason: "shot_unreadable",
        });
        continue;
      }

      result.set(
        s.shotId,
        computeShotColorMatchFilter(s.shotId, sceneId, anchorScopes, shotScopes, strength),
      );
    }
  }

  return result;
}
