import { execa } from "execa";
import path from "node:path";

export interface DecodedStereoAudio {
  sampleRate: number;
  channels: 2;
  frames: number;
  /** Interleaved stereo float32 PCM (`[L0, R0, L1, R1, ...]`). */
  samples: Float32Array;
}

export interface AudioLoudnessMetrics {
  sampleRate: number;
  frames: number;
  durationSec: number;
  integratedLufs: number;
  maxMomentaryLufs: number;
  lraLu: number;
  truePeakDbtp: number;
  samplePeakDbfs: number;
  rmsDbfs: number;
  activeRmsDbfs: number;
  crestFactorDb: number;
  clippedSamples: number;
}

export interface HfFloorStep {
  atMs: number;
  fromDbfs: number;
  toDbfs: number;
  stepDb: number;
}

export interface AudioSignalQaConfig {
  minLufs?: number;
  maxLufs?: number;
  maxTruePeakDbtp?: number;
  maxClipped?: number;
  maxDcOffset?: number;
  maxClicks?: number;
  minStereoCorr?: number;
  allowSofHardCut?: boolean;
  allowEofHardCut?: boolean;
  edgeWindowMs?: number;
  edgeMaxRmsDbfs?: number;
  edgeMaxPeakDbfs?: number;
  hfWindowMs?: number;
  hfCutoffHz?: number;
  hfQuietMaxRmsDbfs?: number;
  hfFloorMinDbfs?: number;
  hfMaxStepDb?: number;
  hfMinQuietWindows?: number;
  hfSteadySpreadDb?: number;
}

export interface AudioSignalQaChecks {
  lufs: boolean;
  truePeak: boolean;
  clipping: boolean;
  dc: boolean;
  clicks: boolean;
  stereoCorr: boolean;
  sofChop: boolean;
  eofChop: boolean;
  hfFloor: boolean;
}

export interface AudioSignalQaReport extends AudioLoudnessMetrics {
  dcOffsetL: number;
  dcOffsetR: number;
  stereoCorrelation: number;
  clickCount: number;
  clickTimesMs: number[];
  sofRmsDbfs: number;
  sofPeakDbfs: number;
  sofChop: boolean;
  eofRmsDbfs: number;
  eofPeakDbfs: number;
  eofChop: boolean;
  hfFloorSteps: HfFloorStep[];
  maxHfStepDb: number;
  checks: AudioSignalQaChecks;
  passed: boolean;
  defects: string[];
  warnings: string[];
}

export interface DialogueSnrReport {
  activeWindows: number;
  minSnrDb: number | null;
  p10SnrDb: number | null;
  medianSnrDb: number | null;
  passed: boolean;
}

export interface AudioMasteringPlan {
  gainDb: number;
  targetLufs: number;
  ceilingDbtp: number;
  limitedBy: "target" | "ceiling" | "silence_skip" | "clamped";
  predictedLufs: number;
  predictedTruePeakDbtp: number;
  needsProcessing: boolean;
}

const MAX_REPORTED_CLICKS = 64;
const SILENCE_FLOOR_DB = -120;

function linearToDb(linear: number): number {
  if (!Number.isFinite(linear) || linear <= 0) return SILENCE_FLOOR_DB;
  return Math.max(SILENCE_FLOOR_DB, 20 * Math.log10(linear));
}

function powerToLufs(meanSquareSum: number): number {
  if (!Number.isFinite(meanSquareSum) || meanSquareSum <= 0) {
    return SILENCE_FLOOR_DB;
  }
  return -0.691 + 10 * Math.log10(meanSquareSum);
}

function round2(v: number): number {
  return Number.isFinite(v) ? Number(v.toFixed(2)) : SILENCE_FLOOR_DB;
}

function round4(v: number): number {
  return Number.isFinite(v) ? Number(v.toFixed(4)) : 0;
}

/**
 * Decodes the primary audio stream of `filePath` into interleaved 48 kHz
 * stereo float32 PCM via FFmpeg stdout (no temp files).
 */
export async function decodeAudioToF32Stereo(
  filePath: string,
  opts?: { maxBytes?: number; timeoutMs?: number },
): Promise<DecodedStereoAudio> {
  const absPath = path.resolve(filePath);
  const { stdout } = await execa(
    "ffmpeg",
    [
      "-v",
      "error",
      "-nostdin",
      "-i",
      absPath,
      "-map",
      "0:a:0",
      "-ac",
      "2",
      "-ar",
      "48000",
      "-f",
      "f32le",
      "pipe:1",
    ],
    {
      encoding: "buffer",
      maxBuffer: opts?.maxBytes ?? 256 * 1024 * 1024,
      timeout: opts?.timeoutMs ?? 60_000,
    },
  );

  const raw = Buffer.isBuffer(stdout)
    ? stdout
    : Buffer.from(stdout as unknown as Uint8Array);
  const wholeStereoByteLen = raw.byteLength - (raw.byteLength % 8);
  // Copy into a freshly allocated ArrayBuffer so alignment is always 4-byte safe
  // and we never retain Node's larger internal Buffer slab.
  const copy = new Uint8Array(wholeStereoByteLen);
  copy.set(raw.subarray(0, wholeStereoByteLen));
  const samples = new Float32Array(copy.buffer);
  return {
    sampleRate: 48000,
    channels: 2,
    frames: samples.length / 2,
    samples,
  };
}

interface BiquadCoeffs {
  b0: number;
  b1: number;
  b2: number;
  a1: number;
  a2: number;
}

/**
 * Returns ITU-R BS.1770-4 Stage 1 (head-related high-shelf) and Stage 2
 * (RLB high-pass) biquad filter coefficients. Uses the exact published
 * 48 kHz coefficients when `sampleRate === 48000`, and computes bilinear
 * equivalents for other sample rates.
 */
function getKWeightingCoeffs(sampleRate: number): [BiquadCoeffs, BiquadCoeffs] {
  if (sampleRate === 48000) {
    return [
      {
        b0: 1.53512485958697,
        b1: -2.69169618940638,
        b2: 1.19839281085285,
        a1: -1.69065929318241,
        a2: 0.73248077421585,
      },
      {
        b0: 1.0,
        b1: -2.0,
        b2: 1.0,
        a1: -1.99004745483398,
        a2: 0.99007225036621,
      },
    ];
  }

  // Stage 1 high-shelf analog prototype parameters from BS.1770-4
  const f0Shelf = 1681.974450955533;
  const gDb = 3.999843853973347;
  const qShelf = 0.7071752369554196;
  const K1 = Math.tan(Math.PI * (f0Shelf / sampleRate));
  const vh = Math.pow(10, gDb / 20);
  const vb = Math.pow(vh, 0.4996667741545416);
  const a0Shelf = 1 + K1 / qShelf + K1 * K1;
  const stage1: BiquadCoeffs = {
    b0: (vh + (vb * K1) / qShelf + K1 * K1) / a0Shelf,
    b1: (2 * (K1 * K1 - vh)) / a0Shelf,
    b2: (vh - (vb * K1) / qShelf + K1 * K1) / a0Shelf,
    a1: (2 * (K1 * K1 - 1)) / a0Shelf,
    a2: (1 - K1 / qShelf + K1 * K1) / a0Shelf,
  };

  // Stage 2 RLB high-pass
  const f0Hp = 38.13547087602444;
  const qHp = 0.5003270373238773;
  const K2 = Math.tan(Math.PI * (f0Hp / sampleRate));
  const a0Hp = 1 + K2 / qHp + K2 * K2;
  const stage2: BiquadCoeffs = {
    b0: 1 / a0Hp,
    b1: -2 / a0Hp,
    b2: 1 / a0Hp,
    a1: (2 * (K2 * K2 - 1)) / a0Hp,
    a2: (1 - K2 / qHp + K2 * K2) / a0Hp,
  };

  return [stage1, stage2];
}

// Precomputed 12-tap Hann-windowed sinc interpolation kernels for 4x oversampling
// Phases t = 0.25, 0.50, 0.75 over taps k = -5..6
const TRUE_PEAK_TAPS = 12;
const TRUE_PEAK_HALF_OFFSET = 5;
const TRUE_PEAK_KERNELS: Float64Array[] = [0.25, 0.5, 0.75].map((frac) => {
  const k = new Float64Array(TRUE_PEAK_TAPS);
  let sum = 0;
  for (let i = 0; i < TRUE_PEAK_TAPS; i++) {
    const offset = i - TRUE_PEAK_HALF_OFFSET;
    const x = frac - offset;
    const sinc = Math.abs(x) < 1e-12 ? 1 : Math.sin(Math.PI * x) / (Math.PI * x);
    // Hann window centered over the 12-tap span
    const winArg = (i + 0.5 - (frac - 0.5)) / TRUE_PEAK_TAPS;
    const win =
      winArg >= 0 && winArg <= 1 ? 0.5 * (1 - Math.cos(2 * Math.PI * winArg)) : 0;
    k[i] = sinc * win;
    sum += k[i];
  }
  if (sum !== 0) {
    for (let i = 0; i < TRUE_PEAK_TAPS; i++) k[i] /= sum;
  }
  return k;
});

function estimateChannelTruePeak(
  samples: Float32Array,
  frames: number,
  channelOffset: number,
): number {
  let maxPeak = 0;
  // Pass 1: exact sample peak
  for (let f = 0; f < frames; f++) {
    const v = Math.abs(samples[f * 2 + channelOffset]);
    if (v > maxPeak) maxPeak = v;
  }
  if (frames < 2) return maxPeak;

  // Pass 2: 4x oversampled windowed-sinc peak wherever local samples could exceed maxPeak
  const gate = maxPeak * 0.55;
  for (let f = 0; f < frames - 1; f++) {
    const s0 = Math.abs(samples[f * 2 + channelOffset]);
    const s1 = Math.abs(samples[(f + 1) * 2 + channelOffset]);
    if (s0 < gate && s1 < gate) continue;

    for (let p = 0; p < 3; p++) {
      const kern = TRUE_PEAK_KERNELS[p];
      let acc = 0;
      for (let t = 0; t < TRUE_PEAK_TAPS; t++) {
        let idx = f + (t - TRUE_PEAK_HALF_OFFSET);
        if (idx < 0) idx = 0;
        else if (idx >= frames) idx = frames - 1;
        acc += samples[idx * 2 + channelOffset] * kern[t];
      }
      const absAcc = Math.abs(acc);
      if (absAcc > maxPeak) maxPeak = absAcc;
    }
  }
  return maxPeak;
}

function percentileSorted(sorted: number[], q: number): number {
  if (sorted.length === 0) return 0;
  const pos = (sorted.length - 1) * Math.max(0, Math.min(1, q));
  const lo = Math.floor(pos);
  const hi = Math.ceil(pos);
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (pos - lo);
}

/**
 * Computes ITU-R BS.1770-4 integrated loudness, max momentary loudness, LRA,
 * 4x oversampled true peak (dBTP), sample peak, broadband RMS, active-speech RMS
 * (50 ms frames above -40 dBFS), crest factor, and clipped sample count.
 */
export function measureAudioLoudness(
  samples: Float32Array,
  sampleRate = 48000,
): AudioLoudnessMetrics {
  const sr = sampleRate > 0 ? sampleRate : 48000;
  const frames = Math.floor(samples.length / 2);
  if (frames === 0) {
    return {
      sampleRate: sr,
      frames: 0,
      durationSec: 0,
      integratedLufs: SILENCE_FLOOR_DB,
      maxMomentaryLufs: SILENCE_FLOOR_DB,
      lraLu: 0,
      truePeakDbtp: SILENCE_FLOOR_DB,
      samplePeakDbfs: SILENCE_FLOOR_DB,
      rmsDbfs: SILENCE_FLOOR_DB,
      activeRmsDbfs: SILENCE_FLOOR_DB,
      crestFactorDb: 0,
      clippedSamples: 0,
    };
  }

  const [s1, s2] = getKWeightingCoeffs(sr);

  // Direct Form II transposed biquad state per channel & stage
  let l1z1 = 0, l1z2 = 0, l2z1 = 0, l2z2 = 0;
  let r1z1 = 0, r1z2 = 0, r2z1 = 0, r2z2 = 0;

  const hopFrames = Math.max(1, Math.round(sr * 0.1)); // 100 ms sub-blocks
  const subBlockPower: number[] = [];
  let curSubPower = 0;
  let curSubCount = 0;

  const activeFrameLen = Math.max(1, Math.round(sr * 0.05)); // 50 ms frames
  const activeGatePower = Math.pow(10, -40 / 10);
  let activePowerSum = 0;
  let activeFrameCount = 0;
  let curActivePower = 0;
  let curActiveCount = 0;

  let totalPower = 0;
  let totalKPower = 0;
  let samplePeak = 0;
  let clippedSamples = 0;

  for (let f = 0; f < frames; f++) {
    const l = samples[f * 2];
    const r = samples[f * 2 + 1];

    const al = Math.abs(l);
    const ar = Math.abs(r);
    if (al > samplePeak) samplePeak = al;
    if (ar > samplePeak) samplePeak = ar;
    if (al >= 0.9999) clippedSamples++;
    if (ar >= 0.9999) clippedSamples++;

    const rawFramePow = 0.5 * (l * l + r * r);
    totalPower += rawFramePow;

    curActivePower += rawFramePow;
    curActiveCount++;
    if (curActiveCount === activeFrameLen) {
      const frameMeanPow = curActivePower / curActiveCount;
      if (frameMeanPow >= activeGatePower) {
        activePowerSum += frameMeanPow;
        activeFrameCount++;
      }
      curActivePower = 0;
      curActiveCount = 0;
    }

    // K-weighting L
    const lx = s1.b0 * l + l1z1;
    l1z1 = s1.b1 * l - s1.a1 * lx + l1z2;
    l1z2 = s1.b2 * l - s1.a2 * lx;
    const ly = s2.b0 * lx + l2z1;
    l2z1 = s2.b1 * lx - s2.a1 * ly + l2z2;
    l2z2 = s2.b2 * lx - s2.a2 * ly;

    // K-weighting R
    const rx = s1.b0 * r + r1z1;
    r1z1 = s1.b1 * r - s1.a1 * rx + r1z2;
    r1z2 = s1.b2 * r - s1.a2 * rx;
    const ry = s2.b0 * rx + r2z1;
    r2z1 = s2.b1 * rx - s2.a1 * ry + r2z2;
    r2z2 = s2.b2 * rx - s2.a2 * ry;

    // Stereo channel weights G_L = G_R = 1.0 (sum, not average)
    const kFrameSum = ly * ly + ry * ry;
    totalKPower += kFrameSum;
    curSubPower += kFrameSum;
    curSubCount++;

    if (curSubCount === hopFrames) {
      subBlockPower.push(curSubPower / curSubCount);
      curSubPower = 0;
      curSubCount = 0;
    }
  }

  // Handle partial trailing active-RMS window
  if (curActiveCount >= Math.floor(activeFrameLen / 2)) {
    const frameMeanPow = curActivePower / curActiveCount;
    if (frameMeanPow >= activeGatePower) {
      activePowerSum += frameMeanPow;
      activeFrameCount++;
    }
  }

  // Momentary 400 ms blocks (4 consecutive 100 ms sub-blocks)
  let integratedLufs = SILENCE_FLOOR_DB;
  let maxMomentaryLufs = SILENCE_FLOOR_DB;
  if (subBlockPower.length >= 4) {
    const blockPowers: number[] = [];
    const blockLufs: number[] = [];
    for (let i = 0; i <= subBlockPower.length - 4; i++) {
      const z =
        0.25 *
        (subBlockPower[i] +
          subBlockPower[i + 1] +
          subBlockPower[i + 2] +
          subBlockPower[i + 3]);
      const lj = powerToLufs(z);
      blockPowers.push(z);
      blockLufs.push(lj);
      if (lj > maxMomentaryLufs) maxMomentaryLufs = lj;
    }

    // Absolute gate (-70 LKFS)
    let absSum = 0;
    let absCount = 0;
    for (let i = 0; i < blockLufs.length; i++) {
      if (blockLufs[i] > -70) {
        absSum += blockPowers[i];
        absCount++;
      }
    }
    if (absCount > 0) {
      const relGate = powerToLufs(absSum / absCount) - 10;
      let relSum = 0;
      let relCount = 0;
      for (let i = 0; i < blockLufs.length; i++) {
        if (blockLufs[i] > -70 && blockLufs[i] > relGate) {
          relSum += blockPowers[i];
          relCount++;
        }
      }
      if (relCount > 0) {
        integratedLufs = powerToLufs(relSum / relCount);
      }
    }
  } else {
    const fallback = powerToLufs(totalKPower / frames);
    integratedLufs = fallback;
    maxMomentaryLufs = fallback;
  }

  // Loudness Range (LRA) over 3 s short-term blocks (30 sub-blocks)
  let lraLu = 0;
  if (subBlockPower.length >= 30) {
    const stPowers: number[] = [];
    const stLufs: number[] = [];
    for (let i = 0; i <= subBlockPower.length - 30; i++) {
      let sum = 0;
      for (let k = 0; k < 30; k++) sum += subBlockPower[i + k];
      const z = sum / 30;
      const lj = powerToLufs(z);
      stPowers.push(z);
      stLufs.push(lj);
    }
    let absSum = 0;
    let absCount = 0;
    for (let i = 0; i < stLufs.length; i++) {
      if (stLufs[i] > -70) {
        absSum += stPowers[i];
        absCount++;
      }
    }
    if (absCount > 0) {
      const relGate = powerToLufs(absSum / absCount) - 20;
      const kept: number[] = [];
      for (let i = 0; i < stLufs.length; i++) {
        if (stLufs[i] > -70 && stLufs[i] > relGate) kept.push(stLufs[i]);
      }
      if (kept.length >= 2) {
        kept.sort((a, b) => a - b);
        lraLu = Math.max(0, percentileSorted(kept, 0.95) - percentileSorted(kept, 0.1));
      }
    }
  }

  const tpL = estimateChannelTruePeak(samples, frames, 0);
  const tpR = estimateChannelTruePeak(samples, frames, 1);
  const truePeakLin = Math.max(tpL, tpR);
  const rmsLin = Math.sqrt(totalPower / frames);
  const rmsDbfs = linearToDb(rmsLin);
  const samplePeakDbfs = linearToDb(samplePeak);
  const truePeakDbtp = linearToDb(truePeakLin);
  const activeRmsDbfs =
    activeFrameCount > 0
      ? linearToDb(Math.sqrt(activePowerSum / activeFrameCount))
      : rmsDbfs;

  return {
    sampleRate: sr,
    frames,
    durationSec: Number((frames / sr).toFixed(4)),
    integratedLufs: round2(integratedLufs),
    maxMomentaryLufs: round2(maxMomentaryLufs),
    lraLu: round2(lraLu),
    truePeakDbtp: round2(truePeakDbtp),
    samplePeakDbfs: round2(samplePeakDbfs),
    rmsDbfs: round2(rmsDbfs),
    activeRmsDbfs: round2(activeRmsDbfs),
    crestFactorDb: round2(Math.max(0, samplePeakDbfs - rmsDbfs)),
    clippedSamples,
  };
}

function measureEdgeStats(
  samples: Float32Array,
  startFrame: number,
  endFrame: number,
): { rmsDbfs: number; peakDbfs: number } {
  const total = Math.floor(samples.length / 2);
  const lo = Math.max(0, Math.min(startFrame, total));
  const hi = Math.max(0, Math.min(endFrame, total));
  if (hi <= lo) return { rmsDbfs: SILENCE_FLOOR_DB, peakDbfs: SILENCE_FLOOR_DB };
  let sumSq = 0;
  let peak = 0;
  for (let f = lo; f < hi; f++) {
    const l = samples[f * 2];
    const r = samples[f * 2 + 1];
    sumSq += 0.5 * (l * l + r * r);
    const al = Math.abs(l);
    const ar = Math.abs(r);
    if (al > peak) peak = al;
    if (ar > peak) peak = ar;
  }
  return {
    rmsDbfs: round2(linearToDb(Math.sqrt(sumSq / (hi - lo)))),
    peakDbfs: round2(linearToDb(peak)),
  };
}

function detectHfFloorSteps(
  samples: Float32Array,
  frames: number,
  sampleRate: number,
  cfg: Required<
    Pick<
      AudioSignalQaConfig,
      | "hfWindowMs"
      | "hfCutoffHz"
      | "hfQuietMaxRmsDbfs"
      | "hfFloorMinDbfs"
      | "hfMaxStepDb"
      | "hfMinQuietWindows"
      | "hfSteadySpreadDb"
    >
  >,
): { steps: HfFloorStep[]; maxStepDb: number } {
  const winFrames = Math.max(1, Math.round((sampleRate * cfg.hfWindowMs) / 1000));
  const numWins = Math.floor(frames / winFrames);
  if (numWins < cfg.hfMinQuietWindows * 2) {
    return { steps: [], maxStepDb: 0 };
  }

  // 1-pole RC high-pass filter
  const rc = 1 / (2 * Math.PI * cfg.hfCutoffHz);
  const dt = 1 / sampleRate;
  const alpha = rc / (rc + dt);

  let prevInL = 0, prevOutL = 0;
  let prevInR = 0, prevOutR = 0;

  interface SteadyBlock {
    atMs: number;
    floorDbfs: number;
  }

  const quietRun: Array<{ atMs: number; hfDbfs: number }> = [];
  const steadyBlocks: SteadyBlock[] = [];

  const flushRun = () => {
    if (quietRun.length >= cfg.hfMinQuietWindows) {
      // Slide to find steady sub-blocks of length hfMinQuietWindows
      let i = 0;
      while (i + cfg.hfMinQuietWindows <= quietRun.length) {
        let minDb = Infinity;
        let maxDb = -Infinity;
        let sumDb = 0;
        for (let k = 0; k < cfg.hfMinQuietWindows; k++) {
          const v = quietRun[i + k].hfDbfs;
          if (v < minDb) minDb = v;
          if (v > maxDb) maxDb = v;
          sumDb += v;
        }
        if (maxDb - minDb <= cfg.hfSteadySpreadDb) {
          steadyBlocks.push({
            atMs: quietRun[i].atMs,
            floorDbfs: sumDb / cfg.hfMinQuietWindows,
          });
          i += cfg.hfMinQuietWindows;
        } else {
          i++;
        }
      }
    }
    quietRun.length = 0;
  };

  for (let w = 0; w < numWins; w++) {
    const start = w * winFrames;
    let bbSumSq = 0;
    let hfSumSq = 0;
    for (let i = 0; i < winFrames; i++) {
      const f = start + i;
      const l = samples[f * 2];
      const r = samples[f * 2 + 1];
      bbSumSq += 0.5 * (l * l + r * r);

      const hpL = alpha * (prevOutL + l - prevInL);
      prevInL = l;
      prevOutL = hpL;
      const hpR = alpha * (prevOutR + r - prevInR);
      prevInR = r;
      prevOutR = hpR;
      hfSumSq += 0.5 * (hpL * hpL + hpR * hpR);
    }

    const bbRmsDb = linearToDb(Math.sqrt(bbSumSq / winFrames));
    if (bbRmsDb <= cfg.hfQuietMaxRmsDbfs) {
      const hfRmsDb = Math.max(
        cfg.hfFloorMinDbfs,
        linearToDb(Math.sqrt(hfSumSq / winFrames)),
      );
      quietRun.push({
        atMs: Math.round((start * 1000) / sampleRate),
        hfDbfs: hfRmsDb,
      });
    } else {
      flushRun();
    }
  }
  flushRun();

  const steps: HfFloorStep[] = [];
  let maxStepDb = 0;
  for (let i = 1; i < steadyBlocks.length; i++) {
    const prev = steadyBlocks[i - 1];
    const curr = steadyBlocks[i];
    const stepDb = Math.abs(curr.floorDbfs - prev.floorDbfs);
    if (stepDb > maxStepDb) maxStepDb = stepDb;
    if (stepDb > cfg.hfMaxStepDb) {
      steps.push({
        atMs: curr.atMs,
        fromDbfs: round2(prev.floorDbfs),
        toDbfs: round2(curr.floorDbfs),
        stepDb: round2(stepDb),
      });
    }
  }

  return { steps, maxStepDb: round2(maxStepDb) };
}

/**
 * Runs deterministic signal-level audio QA mirroring Bloodshot's `audio_qa`:
 * BS.1770-4 loudness, 4x true peak, clipping, per-channel DC offset, stereo
 * correlation, sample-step click timestamps, SOF/EOF hard-chop checks, and
 * quiet-window HF noise-floor step jumps.
 */
export function analyzeAudioSignalQa(
  samples: Float32Array,
  sampleRate = 48000,
  config: AudioSignalQaConfig = {},
): AudioSignalQaReport {
  const minLufs = config.minLufs ?? -24;
  const maxLufs = config.maxLufs ?? -12;
  const maxTruePeakDbtp = config.maxTruePeakDbtp ?? -1.0;
  const maxClipped = config.maxClipped ?? 0;
  const maxDcOffset = config.maxDcOffset ?? 0.005;
  const maxClicks = config.maxClicks ?? 0;
  const minStereoCorr = config.minStereoCorr ?? 0.15;
  const edgeWindowMs = config.edgeWindowMs ?? 20;
  const edgeMaxRmsDbfs = config.edgeMaxRmsDbfs ?? -45;
  const edgeMaxPeakDbfs = config.edgeMaxPeakDbfs ?? -45;
  const hfWindowMs = config.hfWindowMs ?? 100;
  const hfCutoffHz = config.hfCutoffHz ?? 4000;
  const hfQuietMaxRmsDbfs = config.hfQuietMaxRmsDbfs ?? -38;
  const hfFloorMinDbfs = config.hfFloorMinDbfs ?? -60;
  const hfMaxStepDb = config.hfMaxStepDb ?? 6;
  const hfMinQuietWindows = config.hfMinQuietWindows ?? 3;
  const hfSteadySpreadDb = config.hfSteadySpreadDb ?? 4;

  const loudness = measureAudioLoudness(samples, sampleRate);
  const { frames } = loudness;

  if (frames === 0) {
    return {
      ...loudness,
      dcOffsetL: 0,
      dcOffsetR: 0,
      stereoCorrelation: 1,
      clickCount: 0,
      clickTimesMs: [],
      sofRmsDbfs: SILENCE_FLOOR_DB,
      sofPeakDbfs: SILENCE_FLOOR_DB,
      sofChop: false,
      eofRmsDbfs: SILENCE_FLOOR_DB,
      eofPeakDbfs: SILENCE_FLOOR_DB,
      eofChop: false,
      hfFloorSteps: [],
      maxHfStepDb: 0,
      checks: {
        lufs: false,
        truePeak: false,
        clipping: true,
        dc: true,
        clicks: true,
        stereoCorr: true,
        sofChop: true,
        eofChop: true,
        hfFloor: true,
      },
      passed: false,
      defects: ["Audio stream is empty (0 frames)"],
      warnings: [],
    };
  }

  // DC offset & Pearson stereo correlation
  let sumL = 0;
  let sumR = 0;
  for (let f = 0; f < frames; f++) {
    sumL += samples[f * 2];
    sumR += samples[f * 2 + 1];
  }
  const dcL = sumL / frames;
  const dcR = sumR / frames;

  let cov = 0;
  let varL = 0;
  let varR = 0;
  for (let f = 0; f < frames; f++) {
    const dl = samples[f * 2] - dcL;
    const dr = samples[f * 2 + 1] - dcR;
    cov += dl * dr;
    varL += dl * dl;
    varR += dr * dr;
  }
  const denom = Math.sqrt(varL * varR);
  const stereoCorrelation = denom > 1e-12 ? cov / denom : 1;

  // Adaptive sample-step click detector (matches Bloodshot audio_qa.blood)
  let slopeSq = 0.0025;
  let clickCount = 0;
  const clickTimesMs: number[] = [];
  for (let f = 1; f < frames; f++) {
    const sl = Math.abs(samples[f * 2] - samples[(f - 1) * 2]);
    const sr = Math.abs(samples[f * 2 + 1] - samples[(f - 1) * 2 + 1]);
    const step = sl > sr ? sl : sr;
    const isClick = step > 0.42 && step * step > 196 * slopeSq;
    slopeSq = slopeSq * 0.985 + step * step * 0.015;
    if (isClick) {
      clickCount++;
      if (clickTimesMs.length < MAX_REPORTED_CLICKS) {
        clickTimesMs.push(round2((f * 1000) / loudness.sampleRate));
      }
    }
  }

  // SOF / EOF hard-chop checks
  const edgeFrames = Math.max(
    1,
    Math.min(frames, Math.round((loudness.sampleRate * edgeWindowMs) / 1000)),
  );
  const sof = measureEdgeStats(samples, 0, edgeFrames);
  const eof = measureEdgeStats(samples, frames - edgeFrames, frames);
  const sofHot = sof.rmsDbfs > edgeMaxRmsDbfs || sof.peakDbfs > edgeMaxPeakDbfs;
  const eofHot = eof.rmsDbfs > edgeMaxRmsDbfs || eof.peakDbfs > edgeMaxPeakDbfs;
  const sofChop = !config.allowSofHardCut && edgeWindowMs > 0 && sofHot;
  const eofChop = !config.allowEofHardCut && edgeWindowMs > 0 && eofHot;

  // HF noise-floor step jumps
  const hf = detectHfFloorSteps(samples, frames, loudness.sampleRate, {
    hfWindowMs,
    hfCutoffHz,
    hfQuietMaxRmsDbfs,
    hfFloorMinDbfs,
    hfMaxStepDb,
    hfMinQuietWindows,
    hfSteadySpreadDb,
  });

  const checks: AudioSignalQaChecks = {
    lufs: loudness.integratedLufs >= minLufs && loudness.integratedLufs <= maxLufs,
    truePeak: loudness.truePeakDbtp <= maxTruePeakDbtp,
    clipping: loudness.clippedSamples <= maxClipped,
    dc: Math.abs(dcL) <= maxDcOffset && Math.abs(dcR) <= maxDcOffset,
    clicks: clickCount <= maxClicks,
    stereoCorr: loudness.rmsDbfs <= -90 || stereoCorrelation >= minStereoCorr,
    sofChop: !sofChop,
    eofChop: !eofChop,
    hfFloor: hf.steps.length === 0,
  };

  const defects: string[] = [];
  const warnings: string[] = [];
  if (!checks.lufs) {
    defects.push(
      `Integrated loudness ${loudness.integratedLufs.toFixed(2)} LUFS outside [${minLufs}, ${maxLufs}] LUFS`,
    );
  }
  if (!checks.truePeak) {
    defects.push(
      `True peak ${loudness.truePeakDbtp.toFixed(2)} dBTP exceeds ceiling ${maxTruePeakDbtp.toFixed(2)} dBTP`,
    );
  }
  if (!checks.clipping) {
    defects.push(`Audio has ${loudness.clippedSamples} clipped sample(s)`);
  }
  if (!checks.dc) {
    defects.push(
      `DC offset out of bounds (L=${dcL.toFixed(5)}, R=${dcR.toFixed(5)}, max=${maxDcOffset})`,
    );
  }
  if (!checks.clicks) {
    defects.push(
      `Detected ${clickCount} click discontinuity(ies) (first ms: ${clickTimesMs.slice(0, 5).join(", ")})`,
    );
  }
  if (!checks.stereoCorr) {
    warnings.push(
      `Low stereo phase correlation (${stereoCorrelation.toFixed(3)} < ${minStereoCorr})`,
    );
  }
  if (sofChop) {
    defects.push(
      `Start-of-file hard chop (rms=${sof.rmsDbfs.toFixed(1)} dBFS, peak=${sof.peakDbfs.toFixed(1)} dBFS)`,
    );
  }
  if (eofChop) {
    defects.push(
      `End-of-file hard chop (rms=${eof.rmsDbfs.toFixed(1)} dBFS, peak=${eof.peakDbfs.toFixed(1)} dBFS)`,
    );
  }
  if (!checks.hfFloor) {
    defects.push(
      `Detected ${hf.steps.length} HF noise-floor step jump(s) (max=${hf.maxStepDb.toFixed(1)} dB at ${hf.steps[0].atMs} ms)`,
    );
  }

  const passed =
    checks.lufs &&
    checks.truePeak &&
    checks.clipping &&
    checks.dc &&
    checks.clicks &&
    checks.sofChop &&
    checks.eofChop &&
    checks.hfFloor;

  return {
    ...loudness,
    dcOffsetL: round4(dcL),
    dcOffsetR: round4(dcR),
    stereoCorrelation: round4(stereoCorrelation),
    clickCount,
    clickTimesMs,
    sofRmsDbfs: sof.rmsDbfs,
    sofPeakDbfs: sof.peakDbfs,
    sofChop,
    eofRmsDbfs: eof.rmsDbfs,
    eofPeakDbfs: eof.peakDbfs,
    eofChop,
    hfFloorSteps: hf.steps,
    maxHfStepDb: hf.maxStepDb,
    checks,
    passed,
    defects,
    warnings,
  };
}

/**
 * Computes windowed RMS SNR (dB) between a dialogue stem and a bed stem
 * (music + room tone + foley) across active speech windows.
 */
export function measureDialogueSnr(
  dialogueSamples: Float32Array,
  bedSamples: Float32Array,
  sampleRate = 48000,
  opts?: {
    windowMs?: number;
    hopMs?: number;
    voiceGateDbfs?: number;
    minSnrDb?: number;
  },
): DialogueSnrReport {
  const windowMs = opts?.windowMs ?? 250;
  const hopMs = opts?.hopMs ?? 100;
  const voiceGateDbfs = opts?.voiceGateDbfs ?? -40;
  const sr = sampleRate > 0 ? sampleRate : 48000;

  const dFrames = Math.floor(dialogueSamples.length / 2);
  const bFrames = Math.floor(bedSamples.length / 2);
  const nFrames = Math.min(dFrames, bFrames);
  const winFrames = Math.max(1, Math.round((sr * windowMs) / 1000));
  const hopFrames = Math.max(1, Math.round((sr * hopMs) / 1000));

  const snrs: number[] = [];
  for (let start = 0; start + winFrames <= nFrames; start += hopFrames) {
    let dSumSq = 0;
    let bSumSq = 0;
    for (let i = 0; i < winFrames; i++) {
      const idx = (start + i) * 2;
      const dl = dialogueSamples[idx];
      const dr = dialogueSamples[idx + 1];
      const bl = bedSamples[idx];
      const br = bedSamples[idx + 1];
      dSumSq += 0.5 * (dl * dl + dr * dr);
      bSumSq += 0.5 * (bl * bl + br * br);
    }
    const dDb = linearToDb(Math.sqrt(dSumSq / winFrames));
    if (dDb >= voiceGateDbfs) {
      const bDb = linearToDb(Math.sqrt(bSumSq / winFrames));
      snrs.push(dDb - bDb);
    }
  }

  if (snrs.length === 0) {
    return {
      activeWindows: 0,
      minSnrDb: null,
      p10SnrDb: null,
      medianSnrDb: null,
      passed: true,
    };
  }

  snrs.sort((a, b) => a - b);
  const minSnrDb = round2(snrs[0]);
  const p10SnrDb = round2(percentileSorted(snrs, 0.1));
  const medianSnrDb = round2(percentileSorted(snrs, 0.5));
  const passed =
    opts?.minSnrDb === undefined ? true : minSnrDb >= opts.minSnrDb;

  return { activeWindows: snrs.length, minSnrDb, p10SnrDb, medianSnrDb, passed };
}

/**
 * Computes static per-clip gain adjustment (dB) to level active speech RMS
 * toward `-18 dBFS`, clamped to `[-maxCutDb, +maxBoostDb]` with a 0.5 dB deadband.
 * Skips near-silent clips (`< -55 dBFS`) so dead air is never amplified.
 */
export function computeVoiceLevelingGainDb(
  activeRmsDbfs: number,
  opts?: { targetDbfs?: number; maxBoostDb?: number; maxCutDb?: number },
): { gainDb: number; skipped: boolean } {
  const targetDbfs = opts?.targetDbfs ?? -18;
  const maxBoostDb = opts?.maxBoostDb ?? 12;
  const maxCutDb = opts?.maxCutDb ?? 18;

  if (!Number.isFinite(activeRmsDbfs) || activeRmsDbfs < -55) {
    return { gainDb: 0, skipped: true };
  }

  const rawDelta = targetDbfs - activeRmsDbfs;
  if (Math.abs(rawDelta) < 0.5) {
    return { gainDb: 0, skipped: false };
  }

  const clamped = Math.max(-maxCutDb, Math.min(maxBoostDb, rawDelta));
  return { gainDb: round2(clamped), skipped: false };
}

/**
 * Plans a single static two-pass mastering gain toward `targetLufs` while
 * honoring the true-peak `ceilingDbtp`. Never boosts silent/near-silent mixes
 * (`< -55 LUFS`), avoiding dynamic `loudnorm` hiss pumping.
 */
export function computeMasteringGainPlan(
  loudness: AudioLoudnessMetrics,
  opts?: { targetLufs?: number; ceilingDbtp?: number; maxGainDb?: number },
): AudioMasteringPlan {
  const targetLufs = opts?.targetLufs ?? -16.5;
  const ceilingDbtp = opts?.ceilingDbtp ?? -1.6;
  const maxGainDb = opts?.maxGainDb ?? 18;

  if (
    !Number.isFinite(loudness.integratedLufs) ||
    loudness.integratedLufs < -55
  ) {
    return {
      gainDb: 0,
      targetLufs,
      ceilingDbtp,
      limitedBy: "silence_skip",
      predictedLufs: loudness.integratedLufs,
      predictedTruePeakDbtp: loudness.truePeakDbtp,
      needsProcessing: false,
    };
  }

  const targetDelta = targetLufs - loudness.integratedLufs;
  const ceilingDelta = ceilingDbtp - loudness.truePeakDbtp;
  let limitedBy: AudioMasteringPlan["limitedBy"] =
    ceilingDelta < targetDelta ? "ceiling" : "target";
  let rawGain = Math.min(targetDelta, ceilingDelta);

  if (rawGain > maxGainDb) {
    rawGain = maxGainDb;
    limitedBy = "clamped";
  } else if (rawGain < -maxGainDb) {
    rawGain = -maxGainDb;
    limitedBy = "clamped";
  }

  const gainDb = round2(rawGain);
  const needsProcessing =
    Math.abs(gainDb) >= 0.25 || loudness.truePeakDbtp > ceilingDbtp;

  return {
    gainDb,
    targetLufs,
    ceilingDbtp,
    limitedBy,
    predictedLufs: round2(loudness.integratedLufs + gainDb),
    predictedTruePeakDbtp: round2(
      Math.min(ceilingDbtp, loudness.truePeakDbtp + gainDb),
    ),
    needsProcessing,
  };
}
