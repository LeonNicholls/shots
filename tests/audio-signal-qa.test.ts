import { execa } from "execa";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { describe, expect, it } from "vitest";
import {
  analyzeAudioSignalQa,
  computeMasteringGainPlan,
  computeVoiceLevelingGainDb,
  decodeAudioToF32Stereo,
  measureAudioLoudness,
  measureDialogueSnr,
} from "../src/utils/audio-signal-qa";

const SR = 48000;

function makeStereoSine(
  durationSec: number,
  freqHz: number,
  amplitude: number,
  fadeSec = 0,
): Float32Array {
  const frames = Math.round(durationSec * SR);
  const out = new Float32Array(frames * 2);
  const fadeFrames = Math.round(fadeSec * SR);
  for (let f = 0; f < frames; f++) {
    let env = 1;
    if (fadeFrames > 0 && f < fadeFrames) {
      env = 0.5 * (1 - Math.cos((Math.PI * f) / fadeFrames));
    } else if (fadeFrames > 0 && f >= frames - fadeFrames) {
      env = 0.5 * (1 - Math.cos((Math.PI * (frames - 1 - f)) / fadeFrames));
    }
    const v = amplitude * env * Math.sin((2 * Math.PI * freqHz * f) / SR);
    out[f * 2] = v;
    out[f * 2 + 1] = v;
  }
  return out;
}

describe("audio-signal-qa", () => {
  it("matches FFmpeg ebur128 within 0.2 LUFS on a -20 dBFS stereo 1 kHz sine", async () => {
    const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), "bs1770-cal-"));
    const wavPath = path.join(tmpDir, "tone.wav");

    await execa("ffmpeg", [
      "-v",
      "error",
      "-y",
      "-f",
      "lavfi",
      "-i",
      "sine=frequency=1000:sample_rate=48000:duration=4",
      "-af",
      "volume=0.1,pan=stereo|c0=c0|c1=c0",
      "-c:a",
      "pcm_f32le",
      wavPath,
    ]);

    const { stderr } = await execa("ffmpeg", [
      "-hide_banner",
      "-nostats",
      "-i",
      wavPath,
      "-af",
      "ebur128=framelog=verbose",
      "-f",
      "null",
      "-",
    ]);
    const match = stderr.match(/I:\s*(-?\d+(?:\.\d+)?)\s*LUFS/);
    expect(match).not.toBeNull();
    const ffmpegLufs = Number.parseFloat(match![1]);

    const decoded = await decodeAudioToF32Stereo(wavPath);
    const metrics = measureAudioLoudness(decoded.samples, decoded.sampleRate);
    expect(Math.abs(metrics.integratedLufs - ffmpegLufs)).toBeLessThanOrEqual(0.2);
    expect(metrics.clippedSamples).toBe(0);

    await fs.rm(tmpDir, { recursive: true, force: true });
  });

  it("detects inter-sample true peaks above 0 dBTP", () => {
    const frames = 2000;
    const samples = new Float32Array(frames * 2);
    // Alternating +, +, -, - at 0.95 creates inter-sample peaks exceeding 1.0 (~+2 dBTP)
    for (let f = 0; f < frames; f++) {
      const sign = f % 4 < 2 ? 0.95 : -0.95;
      samples[f * 2] = sign;
      samples[f * 2 + 1] = sign;
    }
    const metrics = measureAudioLoudness(samples, SR);
    expect(metrics.samplePeakDbfs).toBeLessThan(0);
    expect(metrics.truePeakDbtp).toBeGreaterThan(0);
  });

  it("catches synthetic click discontinuities at exact millisecond timestamp", () => {
    const samples = makeStereoSine(1.0, 440, 0.1, 0.05);
    const clickFrame = Math.round(0.5 * SR); // 500 ms
    samples[clickFrame * 2] += 0.85;
    samples[clickFrame * 2 + 1] += 0.85;

    const report = analyzeAudioSignalQa(samples, SR);
    expect(report.clickCount).toBeGreaterThanOrEqual(1);
    expect(Math.abs(report.clickTimesMs[0] - 500)).toBeLessThan(1.0);
    expect(report.checks.clicks).toBe(false);
  });

  it("distinguishes SOF/EOF hard chops from clean faded edges with lead/tail handles", () => {
    const unFaded = makeStereoSine(1.0, 440, 0.18, 0);
    const bad = analyzeAudioSignalQa(unFaded, SR);
    expect(bad.sofChop).toBe(true);
    expect(bad.eofChop).toBe(true);

    // 25 ms silence handle + 30 ms raised-cosine fade in/out keeps edge windows <= -45 dBFS
    const body = makeStereoSine(1.0, 440, 0.18, 0.03);
    const padFrames = Math.round(0.025 * SR);
    const faded = new Float32Array(body.length + padFrames * 4);
    faded.set(body, padFrames * 2);
    const good = analyzeAudioSignalQa(faded, SR);
    expect(good.sofChop).toBe(false);
    expect(good.eofChop).toBe(false);
    expect(good.checks.sofChop).toBe(true);
    expect(good.checks.eofChop).toBe(true);
  });

  it("detects HF noise-floor step jumps between steady quiet segments", () => {
    // 1.0s of -55 dBFS HF hiss -> 1.0s of -40 dBFS HF hiss (broadband stays <= -38 dBFS)
    const frames = SR * 2;
    const samples = new Float32Array(frames * 2);
    let seed = 1337;
    const nextNoise = () => {
      seed = (seed * 1664525 + 1013904223) >>> 0;
      return (seed / 0xffffffff) * 2 - 1;
    };
    const ampLow = Math.pow(10, -55 / 20);
    const ampHigh = Math.pow(10, -40 / 20);
    for (let f = 0; f < frames; f++) {
      const amp = f < SR ? ampLow : ampHigh;
      const n = nextNoise() * amp;
      samples[f * 2] = n;
      samples[f * 2 + 1] = n;
    }

    const report = analyzeAudioSignalQa(samples, SR, {
      allowSofHardCut: true,
      allowEofHardCut: true,
    });
    expect(report.hfFloorSteps.length).toBeGreaterThanOrEqual(1);
    expect(report.maxHfStepDb).toBeGreaterThan(6);
    expect(report.checks.hfFloor).toBe(false);
  });

  it("measures DC offset failure and active-speech Dialogue SNR", () => {
    const dc = new Float32Array(SR * 2);
    dc.fill(0.02);
    const dcReport = analyzeAudioSignalQa(dc, SR, {
      allowSofHardCut: true,
      allowEofHardCut: true,
    });
    expect(dcReport.checks.dc).toBe(false);

    const dialogue = makeStereoSine(2.0, 500, 0.2, 0.05);
    const quietBed = makeStereoSine(2.0, 180, 0.02, 0.05);
    const loudBed = makeStereoSine(2.0, 180, 0.18, 0.05);

    const goodSnr = measureDialogueSnr(dialogue, quietBed, SR, { minSnrDb: 12 });
    expect(goodSnr.activeWindows).toBeGreaterThan(5);
    expect(goodSnr.medianSnrDb!).toBeGreaterThan(18);
    expect(goodSnr.passed).toBe(true);

    const badSnr = measureDialogueSnr(dialogue, loudBed, SR, { minSnrDb: 12 });
    expect(badSnr.passed).toBe(false);
    expect(badSnr.minSnrDb!).toBeLessThan(6);
  });

  it("plans voice leveling and static mastering gains with silence skipping and ceiling limits", () => {
    expect(computeVoiceLevelingGainDb(-62)).toEqual({ gainDb: 0, skipped: true });
    expect(computeVoiceLevelingGainDb(-18.2)).toEqual({ gainDb: 0, skipped: false });
    expect(computeVoiceLevelingGainDb(-26)).toEqual({ gainDb: 8, skipped: false });
    expect(computeVoiceLevelingGainDb(-40)).toEqual({ gainDb: 12, skipped: false });
    expect(computeVoiceLevelingGainDb(4)).toEqual({ gainDb: -18, skipped: false });

    const base = {
      sampleRate: SR,
      frames: SR * 2,
      durationSec: 2,
      maxMomentaryLufs: -22,
      lraLu: 2,
      samplePeakDbfs: -8,
      rmsDbfs: -24,
      activeRmsDbfs: -22,
      crestFactorDb: 16,
      clippedSamples: 0,
    };

    const targetLimited = computeMasteringGainPlan({
      ...base,
      integratedLufs: -25,
      truePeakDbtp: -14,
    });
    expect(targetLimited.limitedBy).toBe("target");
    expect(targetLimited.gainDb).toBe(8.5);
    expect(targetLimited.needsProcessing).toBe(true);

    const ceilingLimited = computeMasteringGainPlan({
      ...base,
      integratedLufs: -25,
      truePeakDbtp: -5.6,
    });
    expect(ceilingLimited.limitedBy).toBe("ceiling");
    expect(ceilingLimited.gainDb).toBe(4);
    expect(ceilingLimited.predictedTruePeakDbtp).toBe(-1.6);

    const silenceSkip = computeMasteringGainPlan({
      ...base,
      integratedLufs: -70,
      truePeakDbtp: -70,
    });
    expect(silenceSkip.limitedBy).toBe("silence_skip");
    expect(silenceSkip.gainDb).toBe(0);
    expect(silenceSkip.needsProcessing).toBe(false);
  });
});
