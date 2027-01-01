import { spawn } from "node:child_process";
import { execa } from "execa";
import path from "node:path";
import { probeMediaStreams } from "./media-io";

export interface FrameScopes {
  meanLuma: number;
  p01: number;
  p10: number;
  p50: number;
  p90: number;
  p99: number;
  blackFraction: number;
  clippedHighFraction: number;
  midtoneR: number;
  midtoneG: number;
  midtoneB: number;
  tintRG: number;
  tintBG: number;
  rmsContrast: number;
}

export interface PopDetectionReport {
  gridX: number;
  gridY: number;
  popCount: number;
  maxRatio: number;
  maxLumaDelta: number;
  maxRgbDelta: number;
  worstTile: { gx: number; gy: number };
}

export interface FlickerPairReport {
  rawStd: number;
  compStd: number;
  blur3Std: number;
}

export interface SeamComparisonReport {
  mae: number;
  maxDiff: number;
  psnrDb: number;
  blur3Mae: number;
  blur12Mae: number;
  deltaMeanLuma: number;
  deltaTintRG: number;
  deltaTintBG: number;
}

export interface FrameSpan {
  startFrame: number;
  endFrame: number;
  durationSec: number;
}

export interface VideoPopEvent {
  frameIndex: number;
  popCount: number;
  maxRatio: number;
  maxLumaDelta: number;
  worstTile: { gx: number; gy: number };
}

export interface VideoSignalQaReport {
  videoPath: string;
  width: number;
  height: number;
  fps: number;
  frameCount: number;
  durationSec: number;
  blackSpans: FrameSpan[];
  blackFrameRatio: number;
  frozenSpans: FrameSpan[];
  frozenFrameRatio: number;
  popEvents: VideoPopEvent[];
  flicker: {
    meanShimmer: number;
    p99Shimmer: number;
    maxCompStd: number;
    worstFrame: number | null;
  };
  flash: {
    maxGeneralRatePerSec: number;
    maxRedRatePerSec: number;
    exceededLimit: boolean;
  };
  scopes: FrameScopes;
  colorTags: {
    bt709Complete: boolean;
    colorSpace: string | null;
    colorPrimaries: string | null;
    colorTransfer: string | null;
    colorRange: string | null;
  };
  hardPreGateFailed: boolean;
  passed: boolean;
  defects: string[];
  warnings: string[];
}

function round2(v: number): number {
  return Number.isFinite(v) ? Number(v.toFixed(2)) : 0;
}

function round4(v: number): number {
  return Number.isFinite(v) ? Number(v.toFixed(4)) : 0;
}

function bisectHistogram(bins: Int32Array, target: number): number {
  let acc = 0;
  for (let i = 0; i < 256; i++) {
    acc += bins[i];
    if (acc >= target) return i;
  }
  return 255;
}

/**
 * Computes Rec.709 luma histogram percentiles, clipping fractions, RMS contrast,
 * and midtone RGB tint from a packed `rgb24` frame buffer (`0..255` scale).
 */
export function analyzeFrameScopes(
  rgb: Uint8Array,
  w: number,
  h: number,
): FrameScopes {
  const n = w * h;
  if (n === 0 || rgb.length < n * 3) {
    return {
      meanLuma: 0,
      p01: 0,
      p10: 0,
      p50: 0,
      p90: 0,
      p99: 0,
      blackFraction: 1,
      clippedHighFraction: 0,
      midtoneR: 0,
      midtoneG: 0,
      midtoneB: 0,
      tintRG: 0,
      tintBG: 0,
      rmsContrast: 0,
    };
  }

  const hist = new Int32Array(256);
  let sumY = 0;
  let sumYSq = 0;
  let blackCount = 0;
  let clipHighCount = 0;
  let midCount = 0;
  let midR = 0;
  let midG = 0;
  let midB = 0;

  for (let i = 0; i < n; i++) {
    const off = i * 3;
    const r = rgb[off];
    const g = rgb[off + 1];
    const b = rgb[off + 2];
    const y = 0.2126 * r + 0.7152 * g + 0.0722 * b;
    const yBin = Math.max(0, Math.min(255, Math.round(y)));
    hist[yBin]++;
    sumY += y;
    sumYSq += y * y;
    if (y < 16) blackCount++;
    if (y > 245) clipHighCount++;
    if (y >= 24 && y <= 220) {
      midCount++;
      midR += r;
      midG += g;
      midB += b;
    }
  }

  const meanLuma = sumY / n;
  const variance = Math.max(0, sumYSq / n - meanLuma * meanLuma);
  const mr = midCount > 0 ? midR / midCount : meanLuma;
  const mg = midCount > 0 ? midG / midCount : meanLuma;
  const mb = midCount > 0 ? midB / midCount : meanLuma;

  return {
    meanLuma: round2(meanLuma),
    p01: bisectHistogram(hist, Math.ceil(n * 0.01)),
    p10: bisectHistogram(hist, Math.ceil(n * 0.1)),
    p50: bisectHistogram(hist, Math.ceil(n * 0.5)),
    p90: bisectHistogram(hist, Math.ceil(n * 0.9)),
    p99: bisectHistogram(hist, Math.ceil(n * 0.99)),
    blackFraction: round4(blackCount / n),
    clippedHighFraction: round4(clipHighCount / n),
    midtoneR: round2(mr),
    midtoneG: round2(mg),
    midtoneB: round2(mb),
    tintRG: round2(mr - mg),
    tintBG: round2(mb - mg),
    rmsContrast: round2(Math.sqrt(variance)),
  };
}

/**
 * Bloodshot `check_pops_rgba8` adapted to packed `rgb24`: detects localized
 * single-frame generative pops where `curr` jumps away from `0.5 * (prev + next)`
 * relative to the neighbor drift `|next - prev|`.
 */
export function detectPatchPops(
  prev: Uint8Array,
  curr: Uint8Array,
  next: Uint8Array,
  w: number,
  h: number,
  gridX = 32,
  gridY = 18,
): PopDetectionReport {
  const need = w * h * 3;
  if (w === 0 || h === 0 || prev.length < need || curr.length < need || next.length < need) {
    return {
      gridX: 0,
      gridY: 0,
      popCount: 0,
      maxRatio: 0,
      maxLumaDelta: 0,
      maxRgbDelta: 0,
      worstTile: { gx: 0, gy: 0 },
    };
  }

  const gw = Math.min(w, Math.max(1, gridX));
  const gh = Math.min(h, Math.max(1, gridY));
  const POP_FLOOR = 0.01;
  const POP_RATIO_MIN = 3.0;
  const POP_DELTA_MIN = 0.04;

  let popCount = 0;
  let maxRatio = 0;
  let maxLumaDelta = 0;
  let maxRgbDelta = 0;
  let worstGx = 0;
  let worstGy = 0;

  for (let gy = 0; gy < gh; gy++) {
    const y0 = Math.floor((gy * h) / gh);
    const y1 = Math.max(y0 + 1, Math.floor(((gy + 1) * h) / gh));
    for (let gx = 0; gx < gw; gx++) {
      const x0 = Math.floor((gx * w) / gw);
      const x1 = Math.max(x0 + 1, Math.floor(((gx + 1) * w) / gw));

      let pr = 0, pg = 0, pb = 0;
      let cr = 0, cg = 0, cb = 0;
      let nr = 0, ng = 0, nb = 0;
      for (let py = y0; py < y1; py++) {
        const row = py * w;
        for (let px = x0; px < x1; px++) {
          const off = (row + px) * 3;
          pr += prev[off]; pg += prev[off + 1]; pb += prev[off + 2];
          cr += curr[off]; cg += curr[off + 1]; cb += curr[off + 2];
          nr += next[off]; ng += next[off + 1]; nb += next[off + 2];
        }
      }
      const inv = 1 / ((x1 - x0) * (y1 - y0) * 255);
      pr *= inv; pg *= inv; pb *= inv;
      cr *= inv; cg *= inv; cb *= inv;
      nr *= inv; ng *= inv; nb *= inv;

      const pyL = 0.2126 * pr + 0.7152 * pg + 0.0722 * pb;
      const cyL = 0.2126 * cr + 0.7152 * cg + 0.0722 * cb;
      const nyL = 0.2126 * nr + 0.7152 * ng + 0.0722 * nb;

      const ld = Math.abs(cyL - 0.5 * (pyL + nyL));
      const rd =
        (Math.abs(cr - 0.5 * (pr + nr)) +
          Math.abs(cg - 0.5 * (pg + ng)) +
          Math.abs(cb - 0.5 * (pb + nb))) /
        3;
      const spanL = Math.abs(nyL - pyL);
      const spanR =
        (Math.abs(nr - pr) + Math.abs(ng - pg) + Math.abs(nb - pb)) / 3;
      const span = spanL > spanR ? spanL : spanR;
      const delta = ld > rd ? ld : rd;
      const ratio = delta / (0.5 * span + POP_FLOOR);

      if (ld > maxLumaDelta) maxLumaDelta = ld;
      if (rd > maxRgbDelta) maxRgbDelta = rd;
      if (ratio > maxRatio) {
        maxRatio = ratio;
        worstGx = gx;
        worstGy = gy;
      }
      if (ratio >= POP_RATIO_MIN && delta >= POP_DELTA_MIN) {
        popCount++;
      }
    }
  }

  return {
    gridX: gw,
    gridY: gh,
    popCount,
    maxRatio: round2(maxRatio),
    maxLumaDelta: round4(maxLumaDelta),
    maxRgbDelta: round4(maxRgbDelta),
    worstTile: { gx: worstGx, gy: worstGy },
  };
}

/**
 * O(w * h) separable sliding-window box blur with edge clamping over a single
 * `Float32Array` plane.
 */
export function separableBoxBlurF32(
  src: Float32Array,
  w: number,
  h: number,
  radius: number,
): Float32Array {
  const n = w * h;
  if (n === 0 || src.length < n) return new Float32Array(0);
  if (radius <= 0) return src.slice(0, n);

  const tmp = new Float32Array(n);
  const out = new Float32Array(n);
  const win = 2 * radius + 1;
  const invWin = 1 / win;

  for (let y = 0; y < h; y++) {
    const row = y * w;
    let sum = 0;
    for (let k = -radius; k <= radius; k++) {
      const cx = k < 0 ? 0 : k >= w ? w - 1 : k;
      sum += src[row + cx];
    }
    for (let x = 0; x < w; x++) {
      tmp[row + x] = sum * invWin;
      if (x + 1 < w) {
        const ox = x - radius;
        const ix = x + radius + 1;
        const co = ox < 0 ? 0 : ox >= w ? w - 1 : ox;
        const ci = ix < 0 ? 0 : ix >= w ? w - 1 : ix;
        sum += src[row + ci] - src[row + co];
      }
    }
  }

  const colSum = new Float64Array(w);
  for (let k = -radius; k <= radius; k++) {
    const cy = k < 0 ? 0 : k >= h ? h - 1 : k;
    const row = cy * w;
    for (let x = 0; x < w; x++) colSum[x] += tmp[row + x];
  }
  for (let y = 0; y < h; y++) {
    const outRow = y * w;
    if (y + 1 < h) {
      const oy = y - radius;
      const iy = y + radius + 1;
      const co = (oy < 0 ? 0 : oy >= h ? h - 1 : oy) * w;
      const ci = (iy < 0 ? 0 : iy >= h ? h - 1 : iy) * w;
      for (let x = 0; x < w; x++) {
        const s = colSum[x];
        out[outRow + x] = s * invWin;
        colSum[x] = s + tmp[ci + x] - tmp[co + x];
      }
    } else {
      for (let x = 0; x < w; x++) {
        out[outRow + x] = colSum[x] * invWin;
      }
    }
  }

  return out;
}

function rgbToLumaPlane(rgb: Uint8Array, w: number, h: number): Float32Array {
  const n = w * h;
  const out = new Float32Array(n);
  const inv = 1 / 255;
  for (let i = 0; i < n; i++) {
    const off = i * 3;
    out[i] =
      (0.2126 * rgb[off] + 0.7152 * rgb[off + 1] + 0.0722 * rgb[off + 2]) * inv;
  }
  return out;
}

function downsample2(
  src: Float32Array,
  w: number,
  h: number,
): { data: Float32Array; w: number; h: number } {
  const nw = Math.max(1, Math.floor(w / 2));
  const nh = Math.max(1, Math.floor(h / 2));
  const out = new Float32Array(nw * nh);
  for (let y = 0; y < nh; y++) {
    const y0 = y * 2;
    const y1 = y0 + 1 < h ? y0 + 1 : y0;
    for (let x = 0; x < nw; x++) {
      const x0 = x * 2;
      const x1 = x0 + 1 < w ? x0 + 1 : x0;
      out[y * nw + x] =
        0.25 *
        (src[y0 * w + x0] +
          src[y0 * w + x1] +
          src[y1 * w + x0] +
          src[y1 * w + x1]);
    }
  }
  return { data: out, w: nw, h: nh };
}

function clampIdx(v: number, limit: number): number {
  return v <= 0 ? 0 : v >= limit ? limit - 1 : v;
}

const FLICKER_BLOCK = 8;

function matchBlockLevel(
  a: Float32Array,
  b: Float32Array,
  w: number,
  h: number,
  radius: number,
  priorFlow: Int32Array | null,
  priorBw: number,
  priorBh: number,
): { flow: Int32Array; bw: number; bh: number } {
  const bw = Math.ceil(w / FLICKER_BLOCK);
  const bh = Math.ceil(h / FLICKER_BLOCK);
  const flow = new Int32Array(bw * bh * 2);

  for (let by = 0; by < bh; by++) {
    const y0 = by * FLICKER_BLOCK;
    const y1 = Math.min(h, y0 + FLICKER_BLOCK);
    for (let bx = 0; bx < bw; bx++) {
      const x0 = bx * FLICKER_BLOCK;
      const x1 = Math.min(w, x0 + FLICKER_BLOCK);
      let px0 = 0;
      let py0 = 0;
      if (priorFlow && priorBw > 0 && priorBh > 0) {
        const pbx = Math.min(priorBw - 1, Math.floor(bx / 2));
        const pby = Math.min(priorBh - 1, Math.floor(by / 2));
        const po = (pby * priorBw + pbx) * 2;
        px0 = priorFlow[po] * 2;
        py0 = priorFlow[po + 1] * 2;
      }

      let bestCost = Infinity;
      let bestDx = px0;
      let bestDy = py0;
      for (let oy = -radius; oy <= radius; oy++) {
        const dy = py0 + oy;
        const dyAbs = Math.abs(dy);
        for (let ox = -radius; ox <= radius; ox++) {
          const dx = px0 + ox;
          const pen = 1e-5 * (Math.abs(dx) + dyAbs);
          if (pen >= bestCost) continue;
          let sad = 0;
          let aborted = false;
          for (let y = y0; y < y1; y++) {
            const ayRow = clampIdx(y - dy, h) * w;
            const byRow = y * w;
            for (let x = x0; x < x1; x++) {
              const ax = clampIdx(x - dx, w);
              sad += Math.abs(b[byRow + x] - a[ayRow + ax]);
            }
            if (sad + pen >= bestCost) {
              aborted = true;
              break;
            }
          }
          if (!aborted && sad + pen < bestCost) {
            bestCost = sad + pen;
            bestDx = dx;
            bestDy = dy;
          }
        }
      }
      const fo = (by * bw + bx) * 2;
      flow[fo] = bestDx;
      flow[fo + 1] = bestDy;
    }
  }
  return { flow, bw, bh };
}

function planeStdDev(xs: Float32Array): number {
  const n = xs.length;
  if (n === 0) return 0;
  let sum = 0;
  for (let i = 0; i < n; i++) sum += xs[i];
  const mean = sum / n;
  let v = 0;
  for (let i = 0; i < n; i++) {
    const d = xs[i] - mean;
    v += d * d;
  }
  return Math.sqrt(v / n);
}

/**
 * Measures raw and motion-compensated temporal luma flicker between two
 * normalized `0..1` luma planes using a 3-level coarse-to-fine `8×8` SAD
 * block-matching flow (mirrors Bloodshot `flicker_qa.blood`).
 */
export function measureFlickerPair(
  prevLuma: Float32Array,
  currLuma: Float32Array,
  w: number,
  h: number,
): FlickerPairReport {
  const n = w * h;
  if (n === 0 || prevLuma.length < n || currLuma.length < n) {
    return { rawStd: 0, compStd: 0, blur3Std: 0 };
  }

  const rawDiff = new Float32Array(n);
  for (let i = 0; i < n; i++) rawDiff[i] = currLuma[i] - prevLuma[i];
  const rawStd = planeStdDev(rawDiff);

  const a1 = downsample2(prevLuma, w, h);
  const b1 = downsample2(currLuma, w, h);
  const a2 = downsample2(a1.data, a1.w, a1.h);
  const b2 = downsample2(b1.data, b1.w, b1.h);

  const l2 = matchBlockLevel(a2.data, b2.data, a2.w, a2.h, 4, null, 0, 0);
  const l1 = matchBlockLevel(a1.data, b1.data, a1.w, a1.h, 2, l2.flow, l2.bw, l2.bh);
  const l0 = matchBlockLevel(prevLuma, currLuma, w, h, 2, l1.flow, l1.bw, l1.bh);

  const compDiff = new Float32Array(n);
  for (let y = 0; y < h; y++) {
    const byRow = Math.floor(y / FLICKER_BLOCK) * l0.bw;
    const curRow = y * w;
    for (let x = 0; x < w; x++) {
      const fo = (byRow + Math.floor(x / FLICKER_BLOCK)) * 2;
      const dx = l0.flow[fo];
      const dy = l0.flow[fo + 1];
      const ax = clampIdx(x - dx, w);
      const ay = clampIdx(y - dy, h);
      compDiff[curRow + x] = currLuma[curRow + x] - prevLuma[ay * w + ax];
    }
  }

  const compStd = planeStdDev(compDiff);
  const b3 = separableBoxBlurF32(compDiff, w, h, 1);
  return {
    rawStd: round4(rawStd),
    compStd: round4(compStd),
    blur3Std: round4(planeStdDev(b3)),
  };
}

/**
 * Compares two packed `rgb24` frames across a cut/join boundary.
 * Box-blurring signed RGB differences cancels zero-mean film grain while
 * exposing low-frequency lighting, exposure, or pose discontinuities.
 */
export function compareSeamFrames(
  frameA: Uint8Array,
  frameB: Uint8Array,
  w: number,
  h: number,
): SeamComparisonReport {
  const n = w * h;
  if (n === 0 || frameA.length < n * 3 || frameB.length < n * 3) {
    return {
      mae: 0,
      maxDiff: 0,
      psnrDb: 120,
      blur3Mae: 0,
      blur12Mae: 0,
      deltaMeanLuma: 0,
      deltaTintRG: 0,
      deltaTintBG: 0,
    };
  }

  const diffR = new Float32Array(n);
  const diffG = new Float32Array(n);
  const diffB = new Float32Array(n);
  let absSum = 0;
  let sqSum = 0;
  let maxDiff = 0;

  for (let i = 0; i < n; i++) {
    const off = i * 3;
    const dr = frameB[off] - frameA[off];
    const dg = frameB[off + 1] - frameA[off + 1];
    const db = frameB[off + 2] - frameA[off + 2];
    diffR[i] = dr;
    diffG[i] = dg;
    diffB[i] = db;
    const ar = Math.abs(dr);
    const ag = Math.abs(dg);
    const ab = Math.abs(db);
    absSum += ar + ag + ab;
    sqSum += dr * dr + dg * dg + db * db;
    if (ar > maxDiff) maxDiff = ar;
    if (ag > maxDiff) maxDiff = ag;
    if (ab > maxDiff) maxDiff = ab;
  }

  const mae = absSum / (n * 3);
  const mse = sqSum / (n * 3);
  const psnrDb = mse <= 1e-9 ? 120 : Math.min(120, 10 * Math.log10((255 * 255) / mse));

  const absMean3 = (r: Float32Array, g: Float32Array, b: Float32Array) => {
    let s = 0;
    for (let i = 0; i < n; i++) {
      s += Math.abs(r[i]) + Math.abs(g[i]) + Math.abs(b[i]);
    }
    return s / (n * 3);
  };

  const b3Mae = absMean3(
    separableBoxBlurF32(diffR, w, h, 3),
    separableBoxBlurF32(diffG, w, h, 3),
    separableBoxBlurF32(diffB, w, h, 3),
  );
  const b12Mae = absMean3(
    separableBoxBlurF32(diffR, w, h, 12),
    separableBoxBlurF32(diffG, w, h, 12),
    separableBoxBlurF32(diffB, w, h, 12),
  );

  const scopesA = analyzeFrameScopes(frameA, w, h);
  const scopesB = analyzeFrameScopes(frameB, w, h);

  return {
    mae: round2(mae),
    maxDiff: round2(maxDiff),
    psnrDb: round2(psnrDb),
    blur3Mae: round2(b3Mae),
    blur12Mae: round2(b12Mae),
    deltaMeanLuma: round2(scopesB.meanLuma - scopesA.meanLuma),
    deltaTintRG: round2(scopesB.tintRG - scopesA.tintRG),
    deltaTintBG: round2(scopesB.tintBG - scopesA.tintBG),
  };
}

/**
 * Streams decoded `rgb24` frames from FFmpeg stdout in O(1) memory, invoking
 * `onFrame` with each complete frame buffer. Returns total decoded frames.
 */
export async function streamVideoRgbFrames(
  videoPath: string,
  opts: { width: number; height: number; timeoutMs?: number },
  onFrame: (rgb: Uint8Array, frameIndex: number) => void,
): Promise<number> {
  const absPath = path.resolve(videoPath);
  const { width, height } = opts;
  const frameBytes = width * height * 3;
  const timeoutMs = opts.timeoutMs ?? 120_000;

  return new Promise<number>((resolve, reject) => {
    const child = spawn(
      "ffmpeg",
      [
        "-v",
        "error",
        "-nostdin",
        "-i",
        absPath,
        "-vf",
        `scale=${width}:${height}:flags=bilinear`,
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        "pipe:1",
      ],
      { stdio: ["ignore", "pipe", "pipe"] },
    );

    const frameBuf = new Uint8Array(frameBytes);
    let filled = 0;
    let frameIndex = 0;
    let stderr = "";
    let timedOut = false;

    const timer = setTimeout(() => {
      timedOut = true;
      child.kill("SIGKILL");
    }, timeoutMs);

    child.stderr.on("data", (chunk: Buffer) => {
      if (stderr.length < 4096) {
        stderr += chunk.toString("utf-8");
      }
    });

    child.stdout.on("data", (chunk: Buffer) => {
      let offset = 0;
      while (offset < chunk.length) {
        const take = Math.min(frameBytes - filled, chunk.length - offset);
        frameBuf.set(chunk.subarray(offset, offset + take), filled);
        filled += take;
        offset += take;
        if (filled === frameBytes) {
          onFrame(frameBuf, frameIndex);
          frameIndex++;
          filled = 0;
        }
      }
    });

    child.on("error", (err) => {
      clearTimeout(timer);
      reject(err);
    });

    child.on("close", (code) => {
      clearTimeout(timer);
      if (timedOut) {
        reject(new Error(`Timed out streaming frames from ${absPath}`));
      } else if (code !== 0) {
        reject(
          new Error(
            `FFmpeg rawvideo stream exited with code ${code} for ${absPath}: ${stderr.trim()}`,
          ),
        );
      } else {
        resolve(frameIndex);
      }
    });
  });
}

async function extractSingleFrameRgb(
  videoPath: string,
  seekArgs: string[],
  width: number,
  height: number,
): Promise<Uint8Array | null> {
  try {
    const { stdout } = await execa(
      "ffmpeg",
      [
        "-v",
        "error",
        "-nostdin",
        ...seekArgs,
        "-i",
        path.resolve(videoPath),
        "-frames:v",
        "1",
        "-vf",
        `scale=${width}:${height}:flags=bilinear`,
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        "pipe:1",
      ],
      { encoding: "buffer", maxBuffer: width * height * 3 + 65536, timeout: 30_000 },
    );
    const raw = Buffer.isBuffer(stdout)
      ? stdout
      : Buffer.from(stdout as unknown as Uint8Array);
    const expected = width * height * 3;
    if (raw.byteLength < expected) return null;
    const out = new Uint8Array(expected);
    out.set(raw.subarray(0, expected));
    return out;
  } catch {
    return null;
  }
}

/**
 * Extracts either `[first, last]` frames (`endpoints`) for cut-seam QA or
 * `[25%, 50%, 75%]` frames (`mid3`) for scene exposure/WB matching.
 */
export async function extractSampledFramesRgb(
  videoPath: string,
  mode: "endpoints" | "mid3",
  opts?: { width?: number; height?: number },
): Promise<{ width: number; height: number; frames: Uint8Array[] }> {
  const width = opts?.width ?? 320;
  const height = opts?.height ?? 180;
  const probe = await probeMediaStreams(videoPath);
  const dur = probe?.video?.durationSec ?? probe?.formatDurationSec ?? 1.0;

  if (mode === "endpoints") {
    const first = await extractSingleFrameRgb(videoPath, [], width, height);
    let last: Uint8Array | null = null;
    if (dur > 0.15) {
      last = await extractSingleFrameRgb(
        videoPath,
        ["-sseof", "-0.12"],
        width,
        height,
      );
    }
    if (!last && first) {
      last = first;
    }
    const frames: Uint8Array[] = [];
    if (first) frames.push(first);
    if (last) frames.push(last);
    return { width, height, frames };
  }

  const timestamps = [dur * 0.25, dur * 0.5, dur * 0.75];
  const frames: Uint8Array[] = [];
  for (const ts of timestamps) {
    const f = await extractSingleFrameRgb(
      videoPath,
      ["-ss", Math.max(0, ts).toFixed(3)],
      width,
      height,
    );
    if (f) frames.push(f);
  }
  return { width, height, frames };
}

function median(values: number[]): number {
  if (values.length === 0) return 0;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 === 1
    ? sorted[mid]
    : 0.5 * (sorted[mid - 1] + sorted[mid]);
}

function percentile(values: number[], q: number): number {
  if (values.length === 0) return 0;
  const sorted = [...values].sort((a, b) => a - b);
  const pos = (sorted.length - 1) * Math.max(0, Math.min(1, q));
  const lo = Math.floor(pos);
  const hi = Math.ceil(pos);
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (pos - lo);
}

/**
 * Computes a median `FrameScopes` summary across multiple sampled frames.
 */
export function aggregateFrameScopes(scopesList: FrameScopes[]): FrameScopes {
  if (scopesList.length === 0) {
    return {
      meanLuma: 0, p01: 0, p10: 0, p50: 0, p90: 0, p99: 0,
      blackFraction: 0, clippedHighFraction: 0,
      midtoneR: 0, midtoneG: 0, midtoneB: 0,
      tintRG: 0, tintBG: 0, rmsContrast: 0,
    };
  }
  return {
    meanLuma: round2(median(scopesList.map((s) => s.meanLuma))),
    p01: round2(median(scopesList.map((s) => s.p01))),
    p10: round2(median(scopesList.map((s) => s.p10))),
    p50: round2(median(scopesList.map((s) => s.p50))),
    p90: round2(median(scopesList.map((s) => s.p90))),
    p99: round2(median(scopesList.map((s) => s.p99))),
    blackFraction: round4(median(scopesList.map((s) => s.blackFraction))),
    clippedHighFraction: round4(median(scopesList.map((s) => s.clippedHighFraction))),
    midtoneR: round2(median(scopesList.map((s) => s.midtoneR))),
    midtoneG: round2(median(scopesList.map((s) => s.midtoneG))),
    midtoneB: round2(median(scopesList.map((s) => s.midtoneB))),
    tintRG: round2(median(scopesList.map((s) => s.tintRG))),
    tintBG: round2(median(scopesList.map((s) => s.tintBG))),
    rmsContrast: round2(median(scopesList.map((s) => s.rmsContrast))),
  };
}

/**
 * Runs a single-pass streaming signal-level video QA scan over `videoPath`:
 * black dropouts, frozen spans (respecting `isStaticHold` and `cutFrames`),
 * localized single-frame patch pops, second-order temporal shimmer +
 * motion-compensated flicker on peak-shimmer pairs, flash transitions,
 * median display scopes, and BT.709 color-tag completeness.
 */
export async function analyzeClipSignalQa(
  videoPath: string,
  opts?: {
    isStaticHold?: boolean;
    cutFrames?: number[];
    analysisWidth?: number;
    analysisHeight?: number;
    strictFlash?: boolean;
  },
): Promise<VideoSignalQaReport> {
  const absPath = path.resolve(videoPath);
  const w = opts?.analysisWidth ?? 320;
  const h = opts?.analysisHeight ?? 180;
  const n = w * h;
  const probe = await probeMediaStreams(absPath);
  const fps = probe?.video?.fps && probe.video.fps > 0 ? probe.video.fps : 24;

  const colorTags = {
    bt709Complete: probe?.video?.bt709Complete ?? false,
    colorSpace: probe?.video?.colorSpace ?? null,
    colorPrimaries: probe?.video?.colorPrimaries ?? null,
    colorTransfer: probe?.video?.colorTransfer ?? null,
    colorRange: probe?.video?.colorRange ?? null,
  };

  if (!probe || !probe.video) {
    return {
      videoPath: absPath,
      width: w,
      height: h,
      fps,
      frameCount: 0,
      durationSec: 0,
      blackSpans: [],
      blackFrameRatio: 0,
      frozenSpans: [],
      frozenFrameRatio: 0,
      popEvents: [],
      flicker: { meanShimmer: 0, p99Shimmer: 0, maxCompStd: 0, worstFrame: null },
      flash: { maxGeneralRatePerSec: 0, maxRedRatePerSec: 0, exceededLimit: false },
      scopes: aggregateFrameScopes([]),
      colorTags,
      hardPreGateFailed: true,
      passed: false,
      defects: [`Video file unreadable or missing video stream: ${absPath}`],
      warnings: [],
    };
  }

  const cutSet = new Set<number>(opts?.cutFrames ?? []);
  const isNearCut = (frameIdx: number) =>
    cutSet.has(frameIdx) || cutSet.has(frameIdx - 1) || cutSet.has(frameIdx + 1);

  const ring: [Uint8Array, Uint8Array, Uint8Array] = [
    new Uint8Array(n * 3),
    new Uint8Array(n * 3),
    new Uint8Array(n * 3),
  ];

  let prevLuma: Float32Array | null = null;
  let blackStart: number | null = null;
  let blackCount = 0;
  const blackSpans: FrameSpan[] = [];

  let freezeStart: number | null = null;
  let frozenCount = 0;
  const frozenSpans: FrameSpan[] = [];

  const popEvents: VideoPopEvent[] = [];
  const shimmers: number[] = [];
  let worstShimmer = -1;
  let worstShimmerFrame: number | null = null;
  let worstPrevLuma: Float32Array | null = null;
  let worstCurrLuma: Float32Array | null = null;

  const sampledScopes: FrameScopes[] = [];

  // Sliding 1-second flash transition tracking (full-frame general luma & saturated red)
  const generalTransitions: number[] = [];
  const redTransitions: number[] = [];
  let prevMeanY = 0;
  let prevRedMetric = 0;
  let genDir = 0; // +1 up, -1 down
  let redDir = 0;
  let maxGeneralRate = 0;
  let maxRedRate = 0;
  const oneSecFrames = Math.max(1, Math.round(fps));

  let frameCount = 0;

  try {
    frameCount = await streamVideoRgbFrames(
      absPath,
      { width: w, height: h },
      (rgb, idx) => {
        const slot = idx % 3;
        ring[slot].set(rgb);
        const curLuma = rgbToLumaPlane(rgb, w, h);

        // Compute scopes every frame (cheap single loop)
        const scopes = analyzeFrameScopes(rgb, w, h);
        if (idx % Math.max(1, Math.round(fps / 4)) === 0 || idx === 0) {
          sampledScopes.push(scopes);
        }

        // Black frame detection
        const isBlack = scopes.p90 < 16 && scopes.meanLuma < 8;
        if (isBlack) {
          blackCount++;
          if (blackStart === null) blackStart = idx;
        } else if (blackStart !== null) {
          const spanLen = idx - blackStart;
          if (spanLen >= 2) {
            blackSpans.push({
              startFrame: blackStart,
              endFrame: idx,
              durationSec: round2(spanLen / fps),
            });
          }
          blackStart = null;
        }

        // Flash transition detection (exempt cut boundaries)
        let redSum = 0;
        for (let p = 0; p < n; p++) {
          const off = p * 3;
          const r = rgb[off] / 255;
          const g = rgb[off + 1] / 255;
          const b = rgb[off + 2] / 255;
          const sum = r + g + b;
          const redSat = sum > 0.05 ? r / sum : 0;
          if (redSat >= 0.8 && r >= 0.25) {
            redSum += Math.max(0, r - g - b);
          }
        }
        const redMetric = redSum / n;

        if (idx > 0 && !cutSet.has(idx)) {
          const dy = (scopes.meanLuma - prevMeanY) / 255;
          if (dy >= 0.1 && genDir !== 1) {
            generalTransitions.push(idx);
            genDir = 1;
          } else if (dy <= -0.1 && genDir !== -1) {
            generalTransitions.push(idx);
            genDir = -1;
          }
          const dr = redMetric - prevRedMetric;
          if (dr >= 0.08 && redDir !== 1) {
            redTransitions.push(idx);
            redDir = 1;
          } else if (dr <= -0.08 && redDir !== -1) {
            redTransitions.push(idx);
            redDir = -1;
          }
          while (generalTransitions.length > 0 && idx - generalTransitions[0] > oneSecFrames) {
            generalTransitions.shift();
          }
          while (redTransitions.length > 0 && idx - redTransitions[0] > oneSecFrames) {
            redTransitions.shift();
          }
          const gPairs = Math.floor(generalTransitions.length / 2);
          const rPairs = Math.floor(redTransitions.length / 2);
          if (gPairs > maxGeneralRate) maxGeneralRate = gPairs;
          if (rPairs > maxRedRate) maxRedRate = rPairs;
        }
        prevMeanY = scopes.meanLuma;
        prevRedMetric = redMetric;

        // Frozen span detection (pairwise frame diff)
        if (prevLuma && idx > 0) {
          let mae = 0;
          for (let p = 0; p < n; p++) mae += Math.abs(curLuma[p] - prevLuma[p]);
          mae = (mae / n) * 255;
          const isFrozen = !cutSet.has(idx) && mae < 0.35;
          if (isFrozen) {
            frozenCount++;
            if (freezeStart === null) freezeStart = idx - 1;
          } else if (freezeStart !== null) {
            const spanLen = idx - freezeStart;
            if (spanLen / fps >= 0.5) {
              frozenSpans.push({
                startFrame: freezeStart,
                endFrame: idx,
                durationSec: round2(spanLen / fps),
              });
            }
            freezeStart = null;
          }
        }

        // Triple-frame pop & second-order temporal shimmer (evaluated at curr = idx - 1)
        if (idx >= 2) {
          const prevBuf = ring[(idx - 2) % 3];
          const currBuf = ring[(idx - 1) % 3];
          const nextBuf = ring[slot];
          const currIdx = idx - 1;

          if (!isNearCut(currIdx)) {
            const pop = detectPatchPops(prevBuf, currBuf, nextBuf, w, h, 32, 18);
            if (pop.popCount > 0) {
              popEvents.push({
                frameIndex: currIdx,
                popCount: pop.popCount,
                maxRatio: pop.maxRatio,
                maxLumaDelta: pop.maxLumaDelta,
                worstTile: pop.worstTile,
              });
            }

            let shimmerSum = 0;
            for (let p = 0; p < n; p++) {
              const off = p * 3;
              const py = 0.2126 * prevBuf[off] + 0.7152 * prevBuf[off + 1] + 0.0722 * prevBuf[off + 2];
              const cy = 0.2126 * currBuf[off] + 0.7152 * currBuf[off + 1] + 0.0722 * currBuf[off + 2];
              const ny = 0.2126 * nextBuf[off] + 0.7152 * nextBuf[off + 1] + 0.0722 * nextBuf[off + 2];
              shimmerSum += Math.abs(cy - 0.5 * (py + ny));
            }
            const shimmerVal = shimmerSum / n;
            shimmers.push(shimmerVal);
            if (shimmerVal > worstShimmer && prevLuma) {
              worstShimmer = shimmerVal;
              worstShimmerFrame = currIdx;
              worstPrevLuma = prevLuma.slice();
              worstCurrLuma = curLuma.slice();
            }
          }
        }

        prevLuma = curLuma;
      },
    );
  } catch (err) {
    return {
      videoPath: absPath,
      width: w,
      height: h,
      fps,
      frameCount: 0,
      durationSec: 0,
      blackSpans: [],
      blackFrameRatio: 0,
      frozenSpans: [],
      frozenFrameRatio: 0,
      popEvents: [],
      flicker: { meanShimmer: 0, p99Shimmer: 0, maxCompStd: 0, worstFrame: null },
      flash: { maxGeneralRatePerSec: 0, maxRedRatePerSec: 0, exceededLimit: false },
      scopes: aggregateFrameScopes([]),
      colorTags,
      hardPreGateFailed: true,
      passed: false,
      defects: [`Failed decoding video frames: ${(err as Error).message}`],
      warnings: [],
    };
  }

  // Close trailing spans
  if (blackStart !== null && frameCount - blackStart >= 2) {
    const spanLen = frameCount - blackStart;
    blackSpans.push({
      startFrame: blackStart,
      endFrame: frameCount,
      durationSec: round2(spanLen / fps),
    });
  }
  if (freezeStart !== null && (frameCount - freezeStart) / fps >= 0.5) {
    const spanLen = frameCount - freezeStart;
    frozenSpans.push({
      startFrame: freezeStart,
      endFrame: frameCount,
      durationSec: round2(spanLen / fps),
    });
  }

  const durationSec = round2(frameCount / fps);
  const blackFrameRatio = frameCount > 0 ? round4(blackCount / frameCount) : 0;
  const frozenFrameRatio = frameCount > 1 ? round4(frozenCount / (frameCount - 1)) : 0;

  let maxCompStd = 0;
  if (worstPrevLuma && worstCurrLuma && worstShimmer > 0.5) {
    const fp = measureFlickerPair(worstPrevLuma, worstCurrLuma, w, h);
    maxCompStd = fp.compStd;
  }

  const meanShimmer =
    shimmers.length > 0
      ? round2(shimmers.reduce((a, b) => a + b, 0) / shimmers.length)
      : 0;
  const p99Shimmer = shimmers.length > 0 ? round2(percentile(shimmers, 0.99)) : 0;

  const flashExceeded = maxGeneralRate > 3 || maxRedRate > 3;

  const defects: string[] = [];
  const warnings: string[] = [];

  if (frameCount === 0) {
    defects.push("Video contains 0 decodable frames");
  }

  const maxBlackSpanSec = blackSpans.reduce(
    (m, s) => Math.max(m, s.durationSec),
    0,
  );
  const hasBlackDropout = blackFrameRatio >= 0.2 || maxBlackSpanSec >= 0.5;
  if (hasBlackDropout) {
    defects.push(
      `Black-frame dropout detected (ratio=${(blackFrameRatio * 100).toFixed(1)}%, longest=${maxBlackSpanSec.toFixed(2)}s)`,
    );
  }

  const severePop = popEvents.find((p) => p.maxRatio >= 6.0 && p.popCount >= 3);
  if (severePop) {
    defects.push(
      `Severe single-frame pop at frame ${severePop.frameIndex} (${severePop.popCount} tiles, maxRatio=${severePop.maxRatio})`,
    );
  } else if (popEvents.length > 0) {
    warnings.push(
      `Detected ${popEvents.length} minor single-frame pop event(s) (first at frame ${popEvents[0].frameIndex})`,
    );
  }

  const severeFreeze = !opts?.isStaticHold && frozenFrameRatio >= 0.8 && frameCount >= 6;
  if (severeFreeze) {
    defects.push(
      `Video appears frozen across ${(frozenFrameRatio * 100).toFixed(1)}% of frames`,
    );
  } else if (!opts?.isStaticHold && frozenSpans.length > 0) {
    warnings.push(
      `Detected ${frozenSpans.length} frozen span(s) (longest=${Math.max(...frozenSpans.map((s) => s.durationSec)).toFixed(2)}s)`,
    );
  }

  if (flashExceeded) {
    const msg = `Flash transition rate exceeded WCAG limit (general=${maxGeneralRate}/s, red=${maxRedRate}/s)`;
    if (opts?.strictFlash) defects.push(msg);
    else warnings.push(msg);
  }

  if (meanShimmer >= 2.2) {
    warnings.push(
      `Elevated temporal shimmer (meanShimmer=${meanShimmer}, p99=${p99Shimmer})`,
    );
  }

  const hardPreGateFailed =
    frameCount === 0 || hasBlackDropout || Boolean(severePop) || severeFreeze;

  return {
    videoPath: absPath,
    width: w,
    height: h,
    fps: round2(fps),
    frameCount,
    durationSec,
    blackSpans,
    blackFrameRatio,
    frozenSpans,
    frozenFrameRatio,
    popEvents,
    flicker: {
      meanShimmer,
      p99Shimmer,
      maxCompStd,
      worstFrame: worstShimmerFrame,
    },
    flash: {
      maxGeneralRatePerSec: maxGeneralRate,
      maxRedRatePerSec: maxRedRate,
      exceededLimit: flashExceeded,
    },
    scopes: aggregateFrameScopes(sampledScopes),
    colorTags,
    hardPreGateFailed,
    passed: defects.length === 0,
    defects,
    warnings,
  };
}
