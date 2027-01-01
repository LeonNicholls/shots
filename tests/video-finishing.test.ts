import { execa } from "execa";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { buildH264DeliveryArgs } from "../src/utils/media-io";
import {
  computeShotColorMatchFilter,
  DEFLICKER_FFMPEG_FILTER,
  planSceneShotColorMatches,
  resolveShotDeflickerFilter,
} from "../src/utils/video-finishing";
import {
  analyzeFrameScopes,
  extractSampledFramesRgb,
} from "../src/utils/video-signal-qa";

describe("video-finishing", () => {
  it("resolves per-shot deflicker mode cleanly", () => {
    expect(resolveShotDeflickerFilter("off", 10)).toEqual({
      enabled: false,
      filter: null,
    });
    expect(resolveShotDeflickerFilter("on", 0)).toEqual({
      enabled: true,
      filter: DEFLICKER_FFMPEG_FILTER,
    });
    expect(resolveShotDeflickerFilter("auto", 1.5)).toEqual({
      enabled: false,
      filter: null,
    });
    expect(resolveShotDeflickerFilter("auto", 2.2)).toEqual({
      enabled: true,
      filter: DEFLICKER_FFMPEG_FILTER,
    });
  });

  it("applies deadband skipping and conservative brightness/gamma/WB clamps", () => {
    const anchor = {
      meanLuma: 120, p01: 40, p10: 80, p50: 120, p90: 160, p99: 180,
      blackFraction: 0, clippedHighFraction: 0,
      midtoneR: 120, midtoneG: 120, midtoneB: 120,
      tintRG: 0, tintBG: 0, rmsContrast: 10,
    };

    const close = { ...anchor, meanLuma: 117.5 };
    expect(
      computeShotColorMatchFilter("shot_2", "scene_1", anchor, close).applied,
    ).toBe(false);

    const extremeDark = {
      ...anchor,
      meanLuma: 20,
      p50: 20,
      midtoneR: 10,
      midtoneG: 30,
      midtoneB: 60,
    };
    const plan = computeShotColorMatchFilter(
      "shot_2",
      "scene_1",
      anchor,
      extremeDark,
      1.0,
    );
    expect(plan.applied).toBe(true);
    expect(plan.brightness).toBe(0.12);
    expect(plan.gamma).toBe(1.12);
    expect(plan.rgbGains.rr).toBe(1.08);
    expect(plan.rgbGains.bb).toBe(0.92);
    expect(plan.ffmpegFilter).toContain("eq=brightness=0.1200:gamma=1.1200");
    expect(plan.ffmpegFilter).toContain(
      "colorchannelmixer=rr=1.0800:gg=1.0000:bb=0.9200",
    );
  });

  it("reduces exposure and tint delta between a drifted clip and its scene anchor via FFmpeg", async () => {
    const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), "video-finish-"));
    const anchorClip = path.join(tmpDir, "anchor.mp4");
    const driftedClip = path.join(tmpDir, "drifted.mp4");
    const correctedClip = path.join(tmpDir, "corrected.mp4");

    await execa("ffmpeg", [
      "-v", "error", "-y",
      "-f", "lavfi", "-i", "color=c=0x808080:s=320x180:r=24:d=1",
      ...buildH264DeliveryArgs("intermediate", { fps: 24 }),
      anchorClip,
    ]);
    await execa("ffmpeg", [
      "-v", "error", "-y",
      "-f", "lavfi", "-i", "color=c=0x506078:s=320x180:r=24:d=1",
      ...buildH264DeliveryArgs("intermediate", { fps: 24 }),
      driftedClip,
    ]);

    const plans = await planSceneShotColorMatches([
      { shotId: "shot_001", sceneId: "scene_01", videoPath: anchorClip },
      { shotId: "shot_002", sceneId: "scene_01", videoPath: driftedClip },
    ]);
    const anchorPlan = plans.get("shot_001")!;
    const driftedPlan = plans.get("shot_002")!;
    expect(anchorPlan.applied).toBe(false);
    expect(driftedPlan.applied).toBe(true);
    expect(driftedPlan.ffmpegFilter).not.toBeNull();

    await execa("ffmpeg", [
      "-v", "error", "-y",
      "-i", driftedClip,
      "-vf", driftedPlan.ffmpegFilter!,
      ...buildH264DeliveryArgs("intermediate", { fps: 24 }),
      correctedClip,
    ]);

    const [aFrames, dFrames, cFrames] = await Promise.all([
      extractSampledFramesRgb(anchorClip, "mid3"),
      extractSampledFramesRgb(driftedClip, "mid3"),
      extractSampledFramesRgb(correctedClip, "mid3"),
    ]);
    const aS = analyzeFrameScopes(aFrames.frames[0], aFrames.width, aFrames.height);
    const dS = analyzeFrameScopes(dFrames.frames[0], dFrames.width, dFrames.height);
    const cS = analyzeFrameScopes(cFrames.frames[0], cFrames.width, cFrames.height);

    expect(Math.abs(aS.meanLuma - cS.meanLuma)).toBeLessThan(
      Math.abs(aS.meanLuma - dS.meanLuma),
    );
    expect(Math.abs(aS.tintBG - cS.tintBG)).toBeLessThan(
      Math.abs(aS.tintBG - dS.tintBG),
    );

    await fs.rm(tmpDir, { recursive: true, force: true });
  });
});
