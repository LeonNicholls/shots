import { execa } from "execa";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { buildH264DeliveryArgs } from "../src/utils/media-io";
import {
  analyzeClipSignalQa,
  analyzeFrameScopes,
  compareSeamFrames,
  detectPatchPops,
  measureFlickerPair,
} from "../src/utils/video-signal-qa";

function solidRgb(w: number, h: number, r: number, g: number, b: number): Uint8Array {
  const out = new Uint8Array(w * h * 3);
  for (let i = 0; i < w * h; i++) {
    out[i * 3] = r;
    out[i * 3 + 1] = g;
    out[i * 3 + 2] = b;
  }
  return out;
}

function texturedLuma(w: number, h: number, shiftX: number, shiftY: number): Float32Array {
  const out = new Float32Array(w * h);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const sx = x - shiftX;
      const sy = y - shiftY;
      if (sx >= 16 && sx < 48 && sy >= 16 && sy < 48) {
        const gx = ((sx - 16) * 5) & 31;
        const gy = ((sy - 16) * 7) & 31;
        out[y * w + x] = (80 + ((gx ^ gy) * 5)) / 255;
      } else {
        out[y * w + x] = 40 / 255;
      }
    }
  }
  return out;
}

describe("video-signal-qa", () => {
  it("computes Rec.709 frame scopes and midtone tint accurately", () => {
    const buf = solidRgb(32, 32, 100, 120, 150);
    const scopes = analyzeFrameScopes(buf, 32, 32);
    expect(scopes.meanLuma).toBeCloseTo(0.2126 * 100 + 0.7152 * 120 + 0.0722 * 150, 0);
    expect(scopes.tintRG).toBe(-20);
    expect(scopes.tintBG).toBe(30);
    expect(scopes.rmsContrast).toBe(0);
    expect(scopes.blackFraction).toBe(0);
  });

  it("detects single-frame patch pops while ignoring smooth linear fades", () => {
    const w = 64;
    const h = 36;
    const prev = solidRgb(w, h, 50, 50, 50);
    const curr = solidRgb(w, h, 50, 50, 50);
    const next = solidRgb(w, h, 50, 50, 50);

    // Bright flash on cell (gx=5, gy=3) of an 8x6 grid (each cell 8x6 px)
    for (let y = 18; y < 24; y++) {
      for (let x = 40; x < 48; x++) {
        const off = (y * w + x) * 3;
        curr[off] = 220;
        curr[off + 1] = 220;
        curr[off + 2] = 220;
      }
    }

    const pop = detectPatchPops(prev, curr, next, w, h, 8, 6);
    expect(pop.popCount).toBe(1);
    expect(pop.worstTile).toEqual({ gx: 5, gy: 3 });
    expect(pop.maxRatio).toBeGreaterThan(20);

    const mid = solidRgb(w, h, 100, 100, 100);
    const hi = solidRgb(w, h, 150, 150, 150);
    const fade = detectPatchPops(prev, mid, hi, w, h, 8, 6);
    expect(fade.popCount).toBe(0);
    expect(fade.maxRatio).toBeLessThan(0.01);
  });

  it("compensates pure translation in block-matching flicker detection", () => {
    const a = texturedLuma(64, 64, 0, 0);
    const b = texturedLuma(64, 64, 6, -4);
    const report = measureFlickerPair(a, b, 64, 64);
    expect(report.rawStd).toBeGreaterThan(0.1);
    expect(report.compStd).toBeLessThan(report.rawStd * 0.25);
  });

  it("exposes low-frequency exposure jumps in compareSeamFrames while suppressing zero-mean grain", () => {
    const w = 64;
    const h = 64;
    const base = solidRgb(w, h, 100, 100, 100);
    const noisy = new Uint8Array(base.length);
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const sign = (x + y) % 2 === 0 ? 18 : -18;
        const off = (y * w + x) * 3;
        noisy[off] = 100 + sign;
        noisy[off + 1] = 100 + sign;
        noisy[off + 2] = 100 + sign;
      }
    }
    const noiseSeam = compareSeamFrames(base, noisy, w, h);
    expect(noiseSeam.mae).toBeCloseTo(18, 0);
    expect(noiseSeam.blur12Mae).toBeLessThan(2);

    const brighter = solidRgb(w, h, 140, 130, 120);
    const expSeam = compareSeamFrames(base, brighter, w, h);
    expect(expSeam.blur12Mae).toBeGreaterThan(25);
    expect(expSeam.deltaMeanLuma).toBeGreaterThan(28);
  });

  it("detects black dropouts and freezes while exempting static holds and declared cuts", async () => {
    const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), "video-qa-test-"));
    const blackClip = path.join(tmpDir, "black.mp4");
    const staticClip = path.join(tmpDir, "static_gray.mp4");
    const cutClip = path.join(tmpDir, "cut_colors.mp4");

    await execa("ffmpeg", [
      "-v", "error", "-y",
      "-f", "lavfi", "-i", "color=c=black:s=320x180:r=24:d=1",
      ...buildH264DeliveryArgs("intermediate", { fps: 24 }),
      blackClip,
    ]);
    const blackReport = await analyzeClipSignalQa(blackClip);
    expect(blackReport.passed).toBe(false);
    expect(blackReport.hardPreGateFailed).toBe(true);
    expect(blackReport.blackFrameRatio).toBeGreaterThan(0.9);
    expect(blackReport.colorTags.bt709Complete).toBe(true);

    await execa("ffmpeg", [
      "-v", "error", "-y",
      "-f", "lavfi", "-i", "color=c=gray:s=320x180:r=24:d=1",
      ...buildH264DeliveryArgs("intermediate", { fps: 24 }),
      staticClip,
    ]);
    const frozenFail = await analyzeClipSignalQa(staticClip, { isStaticHold: false });
    expect(frozenFail.hardPreGateFailed).toBe(true);
    expect(frozenFail.frozenFrameRatio).toBeGreaterThan(0.9);

    const staticOk = await analyzeClipSignalQa(staticClip, { isStaticHold: true });
    expect(staticOk.hardPreGateFailed).toBe(false);
    expect(staticOk.passed).toBe(true);

    // Contrasting color cut at frame 12 should produce zero pop events when exempted
    await execa("ffmpeg", [
      "-v", "error", "-y",
      "-f", "lavfi", "-i", "color=c=#336699:s=320x180:r=24:d=0.5",
      "-f", "lavfi", "-i", "color=c=#cc9944:s=320x180:r=24:d=0.5",
      "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]",
      "-map", "[v]",
      ...buildH264DeliveryArgs("intermediate", { fps: 24 }),
      cutClip,
    ]);
    const cutExempt = await analyzeClipSignalQa(cutClip, {
      isStaticHold: true,
      cutFrames: [12],
    });
    expect(cutExempt.popEvents).toEqual([]);

    await fs.rm(tmpDir, { recursive: true, force: true });
  });
});
