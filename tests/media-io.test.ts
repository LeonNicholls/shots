import { execa } from "execa";
import fsSync from "node:fs";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { describe, expect, it } from "vitest";
import {
  buildH264DeliveryArgs,
  canStreamCopyConcat,
  probeMediaStreams,
  withAtomicMediaOutput,
  type MediaProbeResult,
} from "../src/utils/media-io";

function makeProbe(overrides?: Partial<MediaProbeResult>): MediaProbeResult {
  return {
    filePath: "/tmp/a.mp4",
    formatName: "mov,mp4,m4a,3gp,3g2,mj2",
    formatDurationSec: 3.0,
    sizeBytes: 12345,
    video: {
      index: 0,
      codecName: "h264",
      width: 1280,
      height: 720,
      pixFmt: "yuv420p",
      rFrameRate: "24/1",
      avgFrameRate: "24/1",
      fps: 24,
      durationSec: 3.0,
      colorRange: "tv",
      colorSpace: "bt709",
      colorPrimaries: "bt709",
      colorTransfer: "bt709",
      bt709Complete: true,
    },
    audio: {
      index: 1,
      codecName: "aac",
      sampleRate: 48000,
      channels: 2,
      durationSec: 3.0,
    },
    avDriftSec: 0,
    ...overrides,
  };
}

describe("media-io", () => {
  it("builds explicit BT.709 H.264 flags for intermediate and print profiles", () => {
    const intermediate = buildH264DeliveryArgs("intermediate", { fps: 24 });
    expect(intermediate).toContain("-crf");
    expect(intermediate[intermediate.indexOf("-crf") + 1]).toBe("16");
    expect(intermediate[intermediate.indexOf("-preset") + 1]).toBe("fast");
    expect(intermediate).toContain("-colorspace");
    expect(intermediate[intermediate.indexOf("-colorspace") + 1]).toBe("bt709");
    expect(intermediate[intermediate.indexOf("-color_primaries") + 1]).toBe("bt709");
    expect(intermediate[intermediate.indexOf("-color_trc") + 1]).toBe("bt709");
    expect(intermediate[intermediate.indexOf("-color_range") + 1]).toBe("tv");
    expect(intermediate[intermediate.indexOf("-r") + 1]).toBe("24");
    expect(intermediate).toContain("+faststart+write_colr");

    const print = buildH264DeliveryArgs("print", { fps: 24 });
    expect(print[print.indexOf("-crf") + 1]).toBe("14");
    expect(print[print.indexOf("-preset") + 1]).toBe("slow");
    expect(print).toContain("-x264-params");
    expect(print[print.indexOf("-x264-params") + 1]).toBe(
      "aq-mode=3:chroma_qp_offset=-2:no-dct-decimate=1:deblock=-1,-1:colorprim=bt709:transfer=bt709:colormatrix=bt709",
    );
    expect(print).toContain("+faststart+write_colr");
  });

  it("checks stream-copy concat compatibility across video and audio parameters", () => {
    const a = makeProbe();
    const b = makeProbe({ filePath: "/tmp/b.mp4" });
    expect(canStreamCopyConcat([a, b])).toEqual({ ok: true });

    const diffRes = makeProbe({
      video: { ...a.video!, width: 1920, height: 1080 },
    });
    expect(canStreamCopyConcat([a, diffRes]).ok).toBe(false);
    expect(canStreamCopyConcat([a, diffRes]).mismatchReason).toContain("Resolution");

    const diffFps = makeProbe({
      video: { ...a.video!, rFrameRate: "30/1", fps: 30 },
    });
    expect(canStreamCopyConcat([a, diffFps]).ok).toBe(false);
    expect(canStreamCopyConcat([a, diffFps]).mismatchReason).toContain("Frame rate");

    const noAudio = makeProbe({ audio: null });
    expect(canStreamCopyConcat([a, noAudio]).ok).toBe(false);
    expect(canStreamCopyConcat([a, noAudio]).mismatchReason).toContain("Audio stream presence");

    const diffRate = makeProbe({
      audio: { ...a.audio!, sampleRate: 44100 },
    });
    expect(canStreamCopyConcat([a, diffRate]).ok).toBe(false);
    expect(canStreamCopyConcat([a, diffRate]).mismatchReason).toContain("sample rate");
  });

  it("atomically writes and probes BT.709 MP4s and cleans up temp files on verification failure", async () => {
    const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), "media-io-test-"));
    const targetPath = path.join(tmpDir, "clip.mp4");

    await withAtomicMediaOutput(
      targetPath,
      async (staged) => {
        await execa("ffmpeg", [
          "-v",
          "error",
          "-y",
          "-f",
          "lavfi",
          "-i",
          "color=c=gray:s=320x180:r=24:d=1",
          "-f",
          "lavfi",
          "-i",
          "sine=frequency=440:duration=1",
          ...buildH264DeliveryArgs("print", { fps: 24 }),
          "-c:a",
          "aac",
          "-ar",
          "48000",
          "-ac",
          "2",
          "-shortest",
          staged,
        ]);
      },
      { requireVideo: true, requireAudio: true, maxAvDriftSec: 0.25 },
    );

    const probe = await probeMediaStreams(targetPath);
    expect(probe).not.toBeNull();
    expect(probe!.video?.bt709Complete).toBe(true);
    expect(probe!.video?.width).toBe(320);
    expect(probe!.video?.height).toBe(180);
    expect(probe!.audio?.sampleRate).toBe(48000);
    expect(probe!.audio?.channels).toBe(2);

    const originalBytes = await fs.readFile(targetPath);

    // Failed verification must leave the original target intact and remove temp files.
    await expect(
      withAtomicMediaOutput(
        targetPath,
        async (staged) => {
          await fs.writeFile(staged, Buffer.from("not-a-valid-mp4"));
        },
        { requireVideo: true, requireAudio: true },
      ),
    ).rejects.toThrow(/verification failed/i);

    const afterBytes = await fs.readFile(targetPath);
    expect(afterBytes.equals(originalBytes)).toBe(true);
    const entries = fsSync.readdirSync(tmpDir);
    expect(entries).toEqual(["clip.mp4"]);

    await fs.rm(tmpDir, { recursive: true, force: true });
  });
});
