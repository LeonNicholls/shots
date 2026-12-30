import { describe, it, expect, vi, beforeEach } from "vitest";
import { execa } from "execa";
import {
  isValidVideoUpscaler,
  resolveVideoUpscaleConfig,
} from "../src/types/video-model";
import {
  computeBalancedChunkRanges,
  packDurationBatches,
  parseFraction,
  probeVideoMetadata,
} from "../src/utils/video-upscale-utils";

vi.mock("execa", () => ({
  execa: vi.fn(),
}));

describe("video-upscale config resolution", () => {
  it("validates upscaler engines", () => {
    expect(isValidVideoUpscaler("rtx")).toBe(true);
    expect(isValidVideoUpscaler("relayvsr")).toBe(true);
    expect(isValidVideoUpscaler("invalid")).toBe(false);
    expect(isValidVideoUpscaler("")).toBe(false);
  });

  it("defaults to rtx disabled when omitted", () => {
    expect(resolveVideoUpscaleConfig({})).toEqual({
      engine: "rtx",
      scale: undefined,
    });
  });

  it("preserves arbitrary scale factors for rtx", () => {
    expect(resolveVideoUpscaleConfig({ videoUpscale: 2 })).toEqual({
      engine: "rtx",
      scale: 2,
    });
    expect(
      resolveVideoUpscaleConfig({ videoUpscaler: "rtx", upscale: 3 }),
    ).toEqual({
      engine: "rtx",
      scale: 3,
    });
  });

  it("defaults relayvsr to 4x when scale is omitted", () => {
    expect(resolveVideoUpscaleConfig({ videoUpscaler: "relayvsr" })).toEqual({
      engine: "relayvsr",
      scale: 4,
    });
  });

  it("accepts explicit 4x and <= 1 no-op for relayvsr", () => {
    expect(
      resolveVideoUpscaleConfig({ videoUpscaler: "relayvsr", videoUpscale: 4 }),
    ).toEqual({
      engine: "relayvsr",
      scale: 4,
    });
    expect(
      resolveVideoUpscaleConfig({ videoUpscaler: "relayvsr", videoUpscale: 1 }),
    ).toEqual({
      engine: "relayvsr",
      scale: 1,
    });
  });

  it("throws when relayvsr is paired with a non-4x scale > 1", () => {
    expect(() =>
      resolveVideoUpscaleConfig({ videoUpscaler: "relayvsr", videoUpscale: 2 }),
    ).toThrow(/exact 4x/i);
  });
});

describe("parseFraction", () => {
  it("parses rational and decimal strings", () => {
    expect(parseFraction("24/1")).toBe(24);
    expect(parseFraction("24000/1001")).toBeCloseTo(23.976, 3);
    expect(parseFraction("30")).toBe(30);
    expect(parseFraction("N/A")).toBeNull();
    expect(parseFraction("0/0")).toBeNull();
    expect(parseFraction(undefined)).toBeNull();
  });
});

describe("computeBalancedChunkRanges", () => {
  it("returns a single chunk at or under 15.0s", () => {
    expect(computeBalancedChunkRanges(15.0, 360)).toEqual([
      { index: 0, startFrame: 0, endFrame: 360, startSec: 0, endSec: 15.0 },
    ]);
  });

  it("splits 15.05s into 2 balanced chunks without a runt tail", () => {
    const chunks = computeBalancedChunkRanges(15.05, 361);
    expect(chunks).toHaveLength(2);
    expect(chunks[0].startFrame).toBe(0);
    expect(chunks[0].endFrame).toBe(180);
    expect(chunks[1].startFrame).toBe(180);
    expect(chunks[1].endFrame).toBe(361);
  });

  it("splits 28s into 2 chunks and 35s into 3 contiguous frame-exact chunks", () => {
    const chunks28 = computeBalancedChunkRanges(28, 672);
    expect(chunks28).toHaveLength(2);
    expect(chunks28[0].endFrame).toBe(336);
    expect(chunks28[1].endFrame).toBe(672);

    const chunks35 = computeBalancedChunkRanges(35, 840);
    expect(chunks35).toHaveLength(3);
    expect(chunks35[0]).toMatchObject({ index: 0, startFrame: 0, endFrame: 280 });
    expect(chunks35[1]).toMatchObject({ index: 1, startFrame: 280, endFrame: 560 });
    expect(chunks35[2]).toMatchObject({ index: 2, startFrame: 560, endFrame: 840 });
    for (const c of chunks35) {
      expect(c.endSec - c.startSec).toBeLessThanOrEqual(14.0001);
    }
  });

  it("falls back to equal time ranges when totalFrames is null", () => {
    const chunks = computeBalancedChunkRanges(35, null);
    expect(chunks).toHaveLength(3);
    expect(chunks[0].startFrame).toBeUndefined();
    expect(chunks[0].startSec).toBe(0);
    expect(chunks[2].endSec).toBeCloseTo(35, 5);
    expect(chunks[1].startSec).toBeCloseTo(chunks[0].endSec, 5);
  });
});

describe("packDurationBatches", () => {
  it("packs consecutive clips under maxBatchSec and isolates > maxBatchSec clips", () => {
    const items = [
      { id: "s1", durationSec: 5 },
      { id: "s2", durationSec: 6 },
      { id: "s3", durationSec: 5 },
      { id: "s4", durationSec: 18 },
      { id: "s5", durationSec: 4 },
      { id: "s6", durationSec: 10 },
    ];
    const batches = packDurationBatches(items, 14.5);
    expect(batches.map((b) => b.map((x) => x.id))).toEqual([
      ["s1", "s2"],
      ["s3"],
      ["s4"],
      ["s5", "s6"],
    ]);
  });

  it("returns empty array for empty input", () => {
    expect(packDurationBatches([])).toEqual([]);
  });
});

describe("probeVideoMetadata", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("parses structured ffprobe JSON using max of stream and format duration", async () => {
    (execa as any).mockResolvedValueOnce({
      stdout: JSON.stringify({
        streams: [
          {
            codec_type: "video",
            duration: "15.125",
            avg_frame_rate: "24/1",
            nb_frames: "363",
          },
          { codec_type: "audio" },
        ],
        format: { duration: "15.050" },
      }),
    });

    const meta = await probeVideoMetadata("/tmp/sample.mp4");
    expect(meta).toEqual({
      durationSec: 15.125,
      fps: 24,
      nbFrames: 363,
      hasAudio: true,
    });
  });

  it("uses nb_read_packets fallback and detects absent audio", async () => {
    (execa as any).mockResolvedValueOnce({
      stdout: JSON.stringify({
        streams: [
          {
            codec_type: "video",
            avg_frame_rate: "24000/1001",
            nb_read_packets: "240",
          },
        ],
        format: { duration: "10.01" },
      }),
    });

    const meta = await probeVideoMetadata("/tmp/silent.mp4");
    expect(meta).toEqual({
      durationSec: 10.01,
      fps: 24000 / 1001,
      nbFrames: 240,
      hasAudio: false,
    });
  });

  it("returns null when ffprobe fails", async () => {
    (execa as any).mockRejectedValueOnce(new Error("ffprobe missing"));
    expect(await probeVideoMetadata("/tmp/missing.mp4")).toBeNull();
  });
});
