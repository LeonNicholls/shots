import { createCanvas, loadImage } from 'canvas';

export interface LightingAnchor {
  shotId: string;
  characterId?: string;
  yawDeg?: number;
  styledBuffer: Buffer;
  beautyBuffer?: Buffer;
  idPassBuffer?: Buffer | null;
  mannequinColor?: string;
}

export interface HarmonizeLightingOptions {
  targetBeauty?: Buffer;
  targetIdPass?: Buffer | null;
  targetMannequinColor?: string;
  /** Blend factor in [0, 1] controlling how strongly chroma/exposure aligns to the anchor (default 0.94). */
  strength?: number;
}

export interface LightingDiscrepancyResult {
  hasComparableFace: boolean;
  faceMeanDeltaL: number;
  faceP80DeltaL: number;
  faceChromaDelta: number;
}

const MIN_IMAGE_DIM = 32;
const MIN_CHAR_SAMPLES = 200;
const MIN_BG_SAMPLES = 400;

function clamp(v: number, lo: number, hi: number): number {
  return v < lo ? lo : v > hi ? hi : v;
}

function smoothstep(edge0: number, edge1: number, x: number): number {
  if (edge1 <= edge0) return x >= edge1 ? 1 : 0;
  const t = clamp((x - edge0) / (edge1 - edge0), 0, 1);
  return t * t * (3 - 2 * t);
}

// Precomputed sRGB byte [0..255] -> linear light [0..1] lookup table for fast per-pixel conversion
const SRGB_TO_LINEAR = new Float64Array(256);
for (let i = 0; i < 256; i++) {
  const c = i / 255;
  SRGB_TO_LINEAR[i] = c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
}

function linearToSrgbByte(lin: number): number {
  const c = clamp(lin, 0, 1);
  const s = c <= 0.0031308 ? 12.92 * c : 1.055 * Math.pow(c, 1 / 2.4) - 0.055;
  return clamp(Math.round(s * 255), 0, 255);
}

const LAB_EPSILON = 216 / 24389;
const LAB_KAPPA = 24389 / 27;
const D65_XN = 0.95047;
const D65_YN = 1.0;
const D65_ZN = 1.08883;

function labF(t: number): number {
  return t > LAB_EPSILON ? Math.cbrt(t) : (LAB_KAPPA * t + 16) / 116;
}

function labFInv(t: number): number {
  const t3 = t * t * t;
  return t3 > LAB_EPSILON ? t3 : (116 * t - 16) / LAB_KAPPA;
}

/**
 * Converts sRGB [0..255] to D65 CIE Lab (L* in [0, 100], a* and b* in [-128, 127]).
 */
export function rgbToLab(r: number, g: number, b: number): { L: number; a: number; b: number } {
  const rl = SRGB_TO_LINEAR[clamp(Math.round(r), 0, 255)];
  const gl = SRGB_TO_LINEAR[clamp(Math.round(g), 0, 255)];
  const bl = SRGB_TO_LINEAR[clamp(Math.round(b), 0, 255)];

  const x = (0.4124564 * rl + 0.3575761 * gl + 0.1804375 * bl) / D65_XN;
  const y = (0.2126729 * rl + 0.7151522 * gl + 0.0721750 * bl) / D65_YN;
  const z = (0.0193339 * rl + 0.1191920 * gl + 0.9503041 * bl) / D65_ZN;

  const fx = labF(x);
  const fy = labF(y);
  const fz = labF(z);

  return {
    L: 116 * fy - 16,
    a: 500 * (fx - fy),
    b: 200 * (fy - fz),
  };
}

/**
 * Converts D65 CIE Lab back to clamped sRGB [0..255].
 */
export function labToRgb(L: number, a: number, b: number): [number, number, number] {
  const fy = (L + 16) / 116;
  const fx = fy + a / 500;
  const fz = fy - b / 200;

  const x = labFInv(fx) * D65_XN;
  const y = (L > LAB_KAPPA * LAB_EPSILON ? Math.pow((L + 16) / 116, 3) : L / LAB_KAPPA) * D65_YN;
  const z = labFInv(fz) * D65_ZN;

  const rl = 3.2404542 * x - 1.5371385 * y - 0.4985314 * z;
  const gl = -0.9692660 * x + 1.8760108 * y + 0.0415560 * z;
  const bl = 0.0556434 * x - 0.2040259 * y + 1.0572252 * z;

  return [linearToSrgbByte(rl), linearToSrgbByte(gl), linearToSrgbByte(bl)];
}

function isAnyMannequinPixel(r: number, g: number, b: number, a: number): boolean {
  if (a < 50) return false;
  const maxC = Math.max(r, g, b);
  const minC = Math.min(r, g, b);
  return maxC > 25 && maxC - minC > 15;
}

function matchesTargetMannequin(
  r: number,
  g: number,
  b: number,
  a: number,
  targetColor?: string
): boolean {
  if (!isAnyMannequinPixel(r, g, b, a)) return false;
  if (!targetColor) return true;
  const c = targetColor.trim().toLowerCase();
  if (c === 'red') return r > 120 && r > g + 50 && r > b + 50;
  if (c === 'green') return g > 100 && g > r + 40 && g > b + 40;
  if (c === 'blue') return b > 100 && b > r + 40 && b > g + 40;
  if (c === 'yellow') return r > 120 && g > 120 && r > b + 60 && g > b + 60;
  if (c === 'magenta' || c === 'purple' || c === 'pink') {
    return r > 90 && b > 90 && r > g + 40 && b > g + 40;
  }
  if (c === 'cyan') return g > 120 && b > 120 && g > r + 50 && b > r + 50;
  if (c === 'orange') return r > 150 && g > 50 && r > b + 70;
  return true;
}

interface RegionStats {
  faceCount: number;
  faceP25: number;
  faceMean: number;
  faceP80: number;
  faceA: number;
  faceB: number;
  faceBeautyMax: number;
  charCount: number;
  charL: number;
  charA: number;
  charB: number;
  charBeautyMax: number;
  bgCount: number;
  bgL: number;
  bgA: number;
  bgB: number;
  bgBeautyL: number;
}

function sortNumeric(values: number[]): Float64Array {
  return Float64Array.from(values).sort();
}

function trimmedMeanFromSorted(sorted: Float64Array, trim = 0.15): number {
  if (sorted.length === 0) return 0;
  if (sorted.length < 5) {
    let sum = 0;
    for (let i = 0; i < sorted.length; i++) sum += sorted[i];
    return sum / sorted.length;
  }
  const lo = Math.floor(sorted.length * trim);
  const hi = Math.max(lo + 1, Math.ceil(sorted.length * (1 - trim)));
  let sum = 0;
  for (let i = lo; i < hi; i++) sum += sorted[i];
  return sum / (hi - lo);
}

function percentileFromSorted(sorted: Float64Array, q: number): number {
  if (sorted.length === 0) return 0;
  const pos = (sorted.length - 1) * clamp(q, 0, 1);
  const lo = Math.floor(pos);
  const hi = Math.ceil(pos);
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (pos - lo);
}

function buildPchipLut(xs: number[], ys: number[]): Float64Array {
  const n = xs.length;
  const h = new Array<number>(n - 1);
  const d = new Array<number>(n - 1);
  for (let i = 0; i < n - 1; i++) {
    h[i] = Math.max(1e-6, xs[i + 1] - xs[i]);
    d[i] = (ys[i + 1] - ys[i]) / h[i];
  }
  const m = new Array<number>(n);
  m[0] = d[0];
  m[n - 1] = d[n - 2];
  for (let i = 1; i < n - 1; i++) {
    if (d[i - 1] * d[i] <= 0) {
      m[i] = 0;
    } else {
      const w1 = 2 * h[i] + h[i - 1];
      const w2 = h[i] + 2 * h[i - 1];
      m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i]);
    }
  }
  // Fritsch-Carlson overshoot guard preserves strict monotonicity on arbitrary knot spacing
  for (let i = 0; i < n - 1; i++) {
    if (Math.abs(d[i]) < 1e-9) {
      m[i] = 0;
      m[i + 1] = 0;
    } else {
      const alpha = m[i] / d[i];
      const beta = m[i + 1] / d[i];
      const sq = alpha * alpha + beta * beta;
      if (sq > 9) {
        const tau = 3 / Math.sqrt(sq);
        m[i] = tau * alpha * d[i];
        m[i + 1] = tau * beta * d[i];
      }
    }
  }

  const lut = new Float64Array(1001);
  let seg = 0;
  for (let k = 0; k <= 1000; k++) {
    const x = k * 0.1;
    while (seg < n - 2 && x > xs[seg + 1]) seg++;
    const dt = h[seg];
    const t = clamp((x - xs[seg]) / dt, 0, 1);
    const t2 = t * t;
    const t3 = t2 * t;
    const h00 = 2 * t3 - 3 * t2 + 1;
    const h10 = t3 - 2 * t2 + t;
    const h01 = -2 * t3 + 3 * t2;
    const h11 = t3 - t2;
    lut[k] = clamp(
      h00 * ys[seg] + h10 * dt * m[seg] + h01 * ys[seg + 1] + h11 * dt * m[seg + 1],
      0,
      100
    );
  }
  return lut;
}

async function decodePixelsAtResolution(
  buf: Buffer,
  targetW?: number,
  targetH?: number,
  nearest = false
): Promise<{ width: number; height: number; data: Uint8ClampedArray } | null> {
  try {
    const img = await loadImage(buf);
    if (img.width < MIN_IMAGE_DIM || img.height < MIN_IMAGE_DIM) return null;
    const W = targetW ?? img.width;
    const H = targetH ?? img.height;
    const canvas = createCanvas(W, H);
    const ctx = canvas.getContext('2d');
    if (nearest) {
      ctx.imageSmoothingEnabled = false;
    }
    ctx.drawImage(img, 0, 0, W, H);
    return { width: W, height: H, data: ctx.getImageData(0, 0, W, H).data };
  } catch {
    return null;
  }
}

async function measureFrameStats(
  styledBuf: Buffer,
  beautyBuf?: Buffer,
  idPassBuf?: Buffer | null,
  targetMannequinColor?: string
): Promise<{
  width: number;
  height: number;
  styledData: Uint8ClampedArray;
  stats: RegionStats;
  hasBeauty: boolean;
} | null> {
  const styled = await decodePixelsAtResolution(styledBuf);
  if (!styled) return null;
  const { width: W, height: H, data: sData } = styled;

  const beauty = beautyBuf ? await decodePixelsAtResolution(beautyBuf, W, H) : null;
  const idPass = idPassBuf ? await decodePixelsAtResolution(idPassBuf, W, H, true) : null;

  const collectStats = (colorFilter?: string): RegionStats => {
    const rowMinX = new Int32Array(H).fill(W);
    const rowMaxX = new Int32Array(H).fill(-1);
    let minY = H;
    let maxY = -1;
    let targetMaskCount = 0;
    let anyMaskCount = 0;

    if (idPass) {
      for (let y = 0; y < H; y += 2) {
        const rowOff = y * W * 4;
        for (let x = 0; x < W; x += 2) {
          const idx = rowOff + x * 4;
          const ir = idPass.data[idx];
          const ig = idPass.data[idx + 1];
          const ib = idPass.data[idx + 2];
          const ia = idPass.data[idx + 3];
          if (isAnyMannequinPixel(ir, ig, ib, ia)) {
            anyMaskCount++;
            if (matchesTargetMannequin(ir, ig, ib, ia, colorFilter)) {
              targetMaskCount++;
              if (y < minY) minY = y;
              if (y > maxY) maxY = y;
              if (x < rowMinX[y]) rowMinX[y] = x;
              if (x > rowMaxX[y]) rowMaxX[y] = x;
            }
          }
        }
      }
      if (colorFilter && targetMaskCount < 50 && anyMaskCount >= 50) {
        return collectStats(undefined);
      }
    }

    // Locate head-to-shoulder widening in ID mask so face region adapts to MCU vs tight-CU crop ratios
    const hasValidSilhouette = idPass !== null && maxY > minY;
    let faceStartY = 0;
    let faceEndY = -2;
    let bThresh = 0;

    if (hasValidSilhouette) {
      const charH = Math.max(2, maxY - minY);
      let peakHeadW = 0;
      const pLo = Math.round(minY + charH * 0.04) & ~1;
      const pHi = Math.min(maxY, Math.round(minY + charH * 0.20) & ~1);
      for (let y = pLo; y <= pHi; y += 2) {
        if (rowMaxX[y] >= rowMinX[y]) {
          peakHeadW = Math.max(peakHeadW, rowMaxX[y] - rowMinX[y]);
        }
      }
      let shoulderY = Math.round(minY + charH * 0.55) & ~1;
      if (peakHeadW > 16) {
        const sLo = Math.round(minY + charH * 0.16) & ~1;
        for (let y = sLo; y <= maxY; y += 2) {
          if (rowMaxX[y] >= rowMinX[y] && rowMaxX[y] - rowMinX[y] > peakHeadW * 1.32) {
            shoulderY = y;
            break;
          }
        }
      }
      const headH = Math.max(2, shoulderY - minY);
      faceStartY = Math.round(minY + headH * 0.24) & ~1;
      faceEndY = Math.round(minY + headH * 0.90) & ~1;

      if (beauty) {
        const headBVals: number[] = [];
        for (let y = faceStartY; y <= faceEndY; y += 2) {
          if (rowMaxX[y] < rowMinX[y]) continue;
          const rowOff = y * W * 4;
          for (let x = rowMinX[y]; x <= rowMaxX[y]; x += 2) {
            const idx = rowOff + x * 4;
            if (
              matchesTargetMannequin(
                idPass.data[idx],
                idPass.data[idx + 1],
                idPass.data[idx + 2],
                idPass.data[idx + 3],
                colorFilter
              )
            ) {
              headBVals.push(Math.max(beauty.data[idx], beauty.data[idx + 1], beauty.data[idx + 2]));
            }
          }
        }
        if (headBVals.length > 0) {
          bThresh = percentileFromSorted(sortNumeric(headBVals), 0.35);
        }
      }
    }

    const faceLs: number[] = [];
    const faceAs: number[] = [];
    const faceBs: number[] = [];
    const faceBeautyMaxes: number[] = [];

    const charLs: number[] = [];
    const charAs: number[] = [];
    const charBs: number[] = [];
    const charBeautyMaxes: number[] = [];

    const bgLs: number[] = [];
    const bgAs: number[] = [];
    const bgBs: number[] = [];
    const bgBeautyLs: number[] = [];

    for (let y = 0; y < H; y += 2) {
      const rowOff = y * W * 4;
      const inFaceY = hasValidSilhouette && y >= faceStartY && y <= faceEndY && rowMaxX[y] >= rowMinX[y];
      const rw = inFaceY ? rowMaxX[y] - rowMinX[y] : 0;
      const xCenterLo = inFaceY ? rowMinX[y] + Math.round(rw * 0.15) : 0;
      const xCenterHi = inFaceY ? rowMaxX[y] - Math.round(rw * 0.15) : -1;

      for (let x = 0; x < W; x += 2) {
        const idx = rowOff + x * 4;
        const lab = rgbToLab(sData[idx], sData[idx + 1], sData[idx + 2]);
        const beautyLab = beauty
          ? rgbToLab(beauty.data[idx], beauty.data[idx + 1], beauty.data[idx + 2])
          : null;

        const isAnyChar = idPass
          ? isAnyMannequinPixel(
              idPass.data[idx],
              idPass.data[idx + 1],
              idPass.data[idx + 2],
              idPass.data[idx + 3]
            )
          : false;
        const isTargetChar =
          isAnyChar &&
          idPass !== null &&
          matchesTargetMannequin(
            idPass.data[idx],
            idPass.data[idx + 1],
            idPass.data[idx + 2],
            idPass.data[idx + 3],
            colorFilter
          );

        if (isTargetChar) {
          const bMax = beauty
            ? Math.max(beauty.data[idx], beauty.data[idx + 1], beauty.data[idx + 2])
            : 0;
          if (lab.L >= 3.0 && lab.L <= 88.0) {
            charLs.push(lab.L);
            charAs.push(lab.a);
            charBs.push(lab.b);
            if (beauty) charBeautyMaxes.push(bMax);
          }
          if (inFaceY && lab.L >= 15.0 && lab.L <= 84.0) {
            const passesHeadGate = beauty
              ? bMax >= bThresh
              : x >= xCenterLo && x <= xCenterHi;
            if (passesHeadGate) {
              faceLs.push(lab.L);
              faceAs.push(lab.a);
              faceBs.push(lab.b);
              if (beauty) faceBeautyMaxes.push(bMax);
            }
          }
        } else if (!isAnyChar) {
          // Exclude crushed deep blacks (< 3.5) and bright practical lamp hotspots (> 78)
          const beautyHot = beautyLab !== null && beautyLab.L > 78.0;
          if (lab.L >= 3.5 && lab.L <= 78.0 && !beautyHot) {
            bgLs.push(lab.L);
            bgAs.push(lab.a);
            bgBs.push(lab.b);
            if (beautyLab) bgBeautyLs.push(beautyLab.L);
          }
        }
      }
    }

    const sortedFaceLs = sortNumeric(faceLs);
    const sortedFaceAs = sortNumeric(faceAs);
    const sortedFaceBs = sortNumeric(faceBs);
    const sortedFaceBMax = sortNumeric(faceBeautyMaxes);

    const sortedCharLs = sortNumeric(charLs);
    const sortedCharAs = sortNumeric(charAs);
    const sortedCharBs = sortNumeric(charBs);
    const sortedCharBMax = sortNumeric(charBeautyMaxes);

    const sortedBgLs = sortNumeric(bgLs);
    const sortedBgAs = sortNumeric(bgAs);
    const sortedBgBs = sortNumeric(bgBs);
    const sortedBgBeautyLs = sortNumeric(bgBeautyLs);

    return {
      faceCount: faceLs.length,
      faceP25: percentileFromSorted(sortedFaceLs, 0.25),
      faceMean: trimmedMeanFromSorted(sortedFaceLs),
      faceP80: percentileFromSorted(sortedFaceLs, 0.80),
      faceA: trimmedMeanFromSorted(sortedFaceAs),
      faceB: trimmedMeanFromSorted(sortedFaceBs),
      faceBeautyMax: trimmedMeanFromSorted(sortedFaceBMax),
      charCount: charLs.length,
      charL: trimmedMeanFromSorted(sortedCharLs),
      charA: trimmedMeanFromSorted(sortedCharAs),
      charB: trimmedMeanFromSorted(sortedCharBs),
      charBeautyMax: trimmedMeanFromSorted(sortedCharBMax),
      bgCount: bgLs.length,
      bgL: trimmedMeanFromSorted(sortedBgLs),
      bgA: trimmedMeanFromSorted(sortedBgAs),
      bgB: trimmedMeanFromSorted(sortedBgBs),
      bgBeautyL: trimmedMeanFromSorted(sortedBgBeautyLs),
    };
  };

  return {
    width: W,
    height: H,
    styledData: sData,
    stats: collectStats(targetMannequinColor),
    hasBeauty: Boolean(beauty),
  };
}

function isFaceMaskMisaligned(
  aStats: { faceP80: number },
  tStats: { faceMean: number; faceP80: number; bgL: number },
  rHead3D: number,
  hasFacePair: boolean,
  hasBgPair: boolean
): boolean {
  if (!hasFacePair || !hasBgPair) return false;
  return (
    (aStats.faceP80 * rHead3D - tStats.faceP80 > 18.0 && tStats.faceMean < tStats.bgL + 6.0) ||
    (tStats.faceP80 < 22.0 && aStats.faceP80 * rHead3D > 42.0)
  );
}

/**
 * Measures deterministic CIE Lab facial skin exposure & chroma deviation between a generated
 * step/candidate image and a canonical character lighting anchor before full harmonization.
 */
export async function measureLightingDiscrepancy(
  targetStyled: Buffer,
  anchor: LightingAnchor,
  options?: HarmonizeLightingOptions
): Promise<LightingDiscrepancyResult> {
  const empty: LightingDiscrepancyResult = {
    hasComparableFace: false,
    faceMeanDeltaL: 0,
    faceP80DeltaL: 0,
    faceChromaDelta: 0,
  };
  if (
    !Buffer.isBuffer(targetStyled) ||
    !Buffer.isBuffer(anchor?.styledBuffer) ||
    targetStyled.length < 32 ||
    anchor.styledBuffer.length < 32
  ) {
    return empty;
  }

  const [targetMeasured, anchorMeasured] = await Promise.all([
    measureFrameStats(targetStyled, options?.targetBeauty, options?.targetIdPass, options?.targetMannequinColor),
    measureFrameStats(anchor.styledBuffer, anchor.beautyBuffer, anchor.idPassBuffer, anchor.mannequinColor),
  ]);
  if (!targetMeasured || !anchorMeasured) return empty;

  const { width: W, height: H, stats: tStats } = targetMeasured;
  const { stats: aStats } = anchorMeasured;
  const minFaceThreshold = Math.min(80, Math.max(20, Math.floor((W * H) * 0.002)));
  const minBgThreshold = Math.min(400, Math.floor((W * H) * 0.02));
  if (tStats.faceCount < minFaceThreshold || aStats.faceCount < minFaceThreshold) {
    return empty;
  }

  const bothHaveBeauty = targetMeasured.hasBeauty && anchorMeasured.hasBeauty;
  const rHead3D =
    bothHaveBeauty && aStats.faceBeautyMax > 8 && tStats.faceBeautyMax > 8
      ? clamp(tStats.faceBeautyMax / aStats.faceBeautyMax, 0.45, 1.30)
      : 1.0;

  const hasBgPair = tStats.bgCount >= minBgThreshold && aStats.bgCount >= minBgThreshold;
  if (isFaceMaskMisaligned(aStats, tStats, rHead3D, true, hasBgPair)) {
    return empty;
  }

  return {
    hasComparableFace: true,
    faceMeanDeltaL: tStats.faceMean - aStats.faceMean * rHead3D,
    faceP80DeltaL: tStats.faceP80 - aStats.faceP80 * rHead3D,
    faceChromaDelta: Math.hypot(tStats.faceA - aStats.faceA, tStats.faceB - aStats.faceB),
  };
}

/**
 * Harmonizes a styled frame's color temperature, tint, and midtone exposure toward a canonical
 * scene/character lighting anchor using 3D beauty illumination ratios and CIE Lab transfer.
 * Uses anatomical head-region facial skin + room wall statistics with a smooth global PCHIP
 * tone curve so dark hair/wardrobe crop changes do not skew facial exposure and mask edges never halo.
 */
export async function harmonizeShotLighting(
  targetStyled: Buffer,
  anchor: LightingAnchor,
  options?: HarmonizeLightingOptions
): Promise<Buffer> {
  if (
    !Buffer.isBuffer(targetStyled) ||
    !Buffer.isBuffer(anchor?.styledBuffer) ||
    targetStyled.length < 32 ||
    anchor.styledBuffer.length < 32
  ) {
    return targetStyled;
  }

  if (targetStyled.equals(anchor.styledBuffer)) {
    return targetStyled;
  }

  try {
    const [targetMeasured, anchorMeasured] = await Promise.all([
      measureFrameStats(targetStyled, options?.targetBeauty, options?.targetIdPass, options?.targetMannequinColor),
      measureFrameStats(anchor.styledBuffer, anchor.beautyBuffer, anchor.idPassBuffer, anchor.mannequinColor),
    ]);

    if (!targetMeasured || !anchorMeasured) {
      return targetStyled;
    }

    const { width: W, height: H, styledData: tData, stats: tStats } = targetMeasured;
    const { stats: aStats } = anchorMeasured;
    const strength = clamp(options?.strength ?? 0.94, 0, 1);

    const minFaceThreshold = Math.min(80, Math.max(20, Math.floor((W * H) * 0.002)));
    const minCharThreshold = Math.min(200, Math.floor((W * H) * 0.01));
    const minBgThreshold = Math.min(400, Math.floor((W * H) * 0.02));

    const hasFacePair = tStats.faceCount >= minFaceThreshold && aStats.faceCount >= minFaceThreshold;
    const hasCharPair = tStats.charCount >= minCharThreshold && aStats.charCount >= minCharThreshold;
    const hasBgPair = tStats.bgCount >= minBgThreshold && aStats.bgCount >= minBgThreshold;

    if (!hasFacePair && !hasCharPair && !hasBgPair) {
      return targetStyled;
    }

    const bothHaveBeauty = targetMeasured.hasBeauty && anchorMeasured.hasBeauty;
    const rBg3D =
      bothHaveBeauty && hasBgPair && aStats.bgBeautyL > 4 && tStats.bgBeautyL > 4
        ? clamp(tStats.bgBeautyL / aStats.bgBeautyL, 0.55, 1.25)
        : 1.0;

    const candidateRHead3D =
      bothHaveBeauty && hasFacePair && aStats.faceBeautyMax > 8 && tStats.faceBeautyMax > 8
        ? clamp(tStats.faceBeautyMax / aStats.faceBeautyMax, 0.45, 1.30)
        : 1.0;
    const isFaceMaskLikelyMisaligned = isFaceMaskMisaligned(
      aStats,
      tStats,
      candidateRHead3D,
      hasFacePair,
      hasBgPair
    );
    if (isFaceMaskLikelyMisaligned) {
      console.warn(
        `[LightingHarmonizer] Detected likely misaligned ID-pass face mask vs styled subject ` +
          `(tFaceMean=${tStats.faceMean.toFixed(1)}, tFaceP80=${tStats.faceP80.toFixed(1)}, tBgL=${tStats.bgL.toFixed(1)}, ` +
          `expectedFaceP80=${(aStats.faceP80 * candidateRHead3D).toFixed(1)}); falling back to wall-only harmonization.`
      );
    }

    const MAX_L_BOOST = 10.0;
    const MAX_L_DARKEN = 14.0;

    let lut: Float64Array;
    let dBgA = 0.0;
    let dBgB = 0.0;
    let dSubjA = 0.0;
    let dSubjB = 0.0;
    let subjTransitionLo = 8.0;
    let subjTransitionHi = 18.0;
    let isWallOnlyAnchor = false;
    let wallTaperLo = 18.0;
    let wallTaperHi = 28.0;

    if (!isFaceMaskLikelyMisaligned && (hasFacePair || hasCharPair)) {
      const xBg = hasBgPair ? clamp(tStats.bgL, 5.0, 16.0) : 8.0;
      const rawDesBg = hasBgPair ? clamp(aStats.bgL * rBg3D, 4.0, 22.0) : xBg;
      const yBgLo = Math.max(3.5, xBg - 2.5);
      const yBgHi = Math.min(20.0, xBg + 2.5);
      const yBg = hasBgPair
        ? clamp(
            xBg + strength * (rawDesBg - xBg),
            Math.min(yBgLo, yBgHi),
            Math.max(yBgLo, yBgHi)
          )
        : xBg;

      if (hasFacePair) {
        const rHead3D = candidateRHead3D;

        if (tStats.faceP80 - tStats.faceP25 >= 5.0 && aStats.faceP80 - aStats.faceP25 >= 5.0) {
          const xP25 = clamp(tStats.faceP25, xBg + 5.5, 44.0);
          const p25Lo = yBg + 3.5;
          const p25Hi = Math.max(p25Lo, Math.min(52.0, tStats.faceP25 + MAX_L_BOOST));
          const yP25 = clamp(
            tStats.faceP25 + strength * (aStats.faceP25 * rHead3D - tStats.faceP25),
            Math.max(p25Lo, tStats.faceP25 - MAX_L_DARKEN),
            p25Hi
          );
          const xP80 = clamp(tStats.faceP80, xP25 + 5.5, 72.0);
          const p80Lo = yP25 + 3.5;
          const p80Hi = Math.max(p80Lo, Math.min(78.0, tStats.faceP80 + MAX_L_BOOST));
          const yP80 = clamp(
            tStats.faceP80 + strength * (aStats.faceP80 * rHead3D - tStats.faceP80),
            Math.max(p80Lo, tStats.faceP80 - MAX_L_DARKEN),
            p80Hi
          );
          lut = buildPchipLut([0, xBg, xP25, xP80, 86, 100], [0, yBg, yP25, yP80, 86, 100]);
        } else {
          const xMid = clamp(tStats.faceMean, xBg + 6.0, 70.0);
          const midLo = yBg + 4.0;
          const midHi = Math.max(midLo, Math.min(78.0, tStats.faceMean + MAX_L_BOOST));
          const yMid = clamp(
            tStats.faceMean + strength * (aStats.faceMean * rHead3D - tStats.faceMean),
            Math.max(midLo, tStats.faceMean - MAX_L_DARKEN),
            midHi
          );
          lut = buildPchipLut([0, xBg, xMid, 86, 100], [0, yBg, yMid, 86, 100]);
        }

        dSubjA = clamp((aStats.faceA - tStats.faceA) * strength, -10.0, 10.0);
        dSubjB = clamp((aStats.faceB - tStats.faceB) * strength, -10.0, 10.0);
        subjTransitionLo = hasBgPair ? Math.max(8.0, Math.min(16.0, tStats.bgL + 1.5)) : 8.0;
        subjTransitionHi = Math.max(subjTransitionLo + 4.0, Math.min(22.0, tStats.faceP25));
      } else {
        const rChar3D =
          bothHaveBeauty && aStats.charBeautyMax > 8 && tStats.charBeautyMax > 8
            ? clamp(tStats.charBeautyMax / aStats.charBeautyMax, 0.45, 1.30)
            : 1.0;
        const xMid = clamp(tStats.charL, xBg + 6.0, 70.0);
        const midLo = yBg + 4.0;
        const midHi = Math.max(midLo, Math.min(78.0, tStats.charL + MAX_L_BOOST));
        const yMid = clamp(
          tStats.charL + strength * (aStats.charL * rChar3D - tStats.charL),
          Math.max(midLo, tStats.charL - MAX_L_DARKEN),
          midHi
        );
        lut = buildPchipLut([0, xBg, xMid, 86, 100], [0, yBg, yMid, 86, 100]);

        dSubjA = clamp((aStats.charA - tStats.charA) * strength, -10.0, 10.0);
        dSubjB = clamp((aStats.charB - tStats.charB) * strength, -10.0, 10.0);
        subjTransitionLo = hasBgPair ? Math.max(8.0, Math.min(16.0, tStats.bgL + 1.5)) : 8.0;
        subjTransitionHi = Math.max(subjTransitionLo + 4.0, 20.0);
      }

      dBgA = hasBgPair ? clamp((aStats.bgA - tStats.bgA) * strength, -10.0, 10.0) : dSubjA;
      dBgB = hasBgPair ? clamp((aStats.bgB - tStats.bgB) * strength, -10.0, 10.0) : dSubjB;
    } else {
      if (hasBgPair && tStats.bgL > 28.0 && aStats.bgL < 22.0) {
        return targetStyled;
      }
      // 0-character anchor (e.g. location_ref_realistic.png): match walls/shadows only, keep brighter skin untouched
      isWallOnlyAnchor = true;
      const xBg = clamp(tStats.bgL, 5.0, 18.0);
      const rawDesBg = clamp(aStats.bgL * rBg3D, 4.0, 22.0);
      const upperWallAnchor = Math.max(32.0, xBg + 10.0);
      const yBgLo = Math.max(3.5, xBg - 2.5);
      const yBgHi = Math.min(upperWallAnchor - 2.0, Math.min(20.0, xBg + 2.5));
      const yBg = clamp(
        xBg + strength * (rawDesBg - xBg),
        Math.min(yBgLo, yBgHi),
        Math.max(yBgLo, yBgHi)
      );
      lut = buildPchipLut([0, xBg, upperWallAnchor, 86, 100], [0, yBg, upperWallAnchor, 86, 100]);
      dBgA = clamp((aStats.bgA - tStats.bgA) * strength, -8.0, 8.0);
      dBgB = clamp((aStats.bgB - tStats.bgB) * strength, -8.0, 8.0);
      wallTaperLo = Math.max(18.0, tStats.bgL + 3.0);
      wallTaperHi = Math.max(28.0, wallTaperLo + 10.0);
    }

    const outCanvas = createCanvas(W, H);
    const outCtx = outCanvas.getContext('2d');
    const outImgData = outCtx.createImageData(W, H);
    const outData = outImgData.data;

    for (let i = 0; i < tData.length; i += 4) {
      const alpha = tData[i + 3];
      if (alpha === 0) {
        outData[i] = 0;
        outData[i + 1] = 0;
        outData[i + 2] = 0;
        outData[i + 3] = 0;
        continue;
      }

      const lab = rgbToLab(tData[i], tData[i + 1], tData[i + 2]);
      const lutIdx = clamp(Math.round(lab.L * 10), 0, 1000);
      const outL = lut[lutIdx];

      let dA: number;
      let dB: number;
      if (isWallOnlyAnchor) {
        const wWallBand = smoothstep(2.0, 6.5, lab.L) * (1.0 - smoothstep(wallTaperLo, wallTaperHi, lab.L));
        dA = dBgA * wWallBand;
        dB = dBgB * wWallBand;
      } else {
        const wBlack = smoothstep(2.0, 7.0, lab.L);
        const wHi = 1.0 - smoothstep(72.0, 88.0, lab.L);
        const wSubj = smoothstep(subjTransitionLo, subjTransitionHi, lab.L);
        dA = (dBgA * (1.0 - wSubj) + dSubjA * wSubj) * wBlack * wHi;
        dB = (dBgB * (1.0 - wSubj) + dSubjB * wSubj) * wBlack * wHi;
      }

      const [nr, ng, nb] = labToRgb(outL, lab.a + dA, lab.b + dB);
      outData[i] = nr;
      outData[i + 1] = ng;
      outData[i + 2] = nb;
      outData[i + 3] = alpha;
    }

    outCtx.putImageData(outImgData, 0, 0);
    return outCanvas.toBuffer('image/png');
  } catch {
    return targetStyled;
  }
}
