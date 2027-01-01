import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { createCanvas, loadImage } from "canvas";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  COMFY_VISION_WORKFLOW_TAG,
  ComfyVisionProvider,
  composeLabeledImageGrid,
} from "../src/pipeline/providers/comfy-vision-provider";
import {
  getComfyWorkflowState,
  recordComfyWorkflow,
  resetComfyWorkflowTracker,
} from "../src/utils/comfy-workflow-tracker";

function makeSolidPng(width: number, height: number, color: string): Buffer {
  const canvas = createCanvas(width, height);
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = color;
  ctx.fillRect(0, 0, width, height);
  return canvas.toBuffer("image/png");
}

function createMockClient() {
  return {
    uploadFile: vi.fn().mockResolvedValue({ name: "uploaded_grid.png" }),
    setNodeParameter: vi.fn(
      (workflow: any, nodeId: string, key: string, value: any) => {
        if (!workflow[nodeId]) {
          throw new Error(`Node ${nodeId} not found in workflow`);
        }
        workflow[nodeId].inputs = workflow[nodeId].inputs || {};
        workflow[nodeId].inputs[key] = value;
      },
    ),
    queuePrompt: vi.fn().mockResolvedValue("prompt-123"),
    waitForCompletion: vi.fn().mockResolvedValue(true),
    getHistory: vi.fn().mockResolvedValue({
      outputs: {
        "9": {
          files: [{ filename: "qwen35_00001_.txt", subfolder: "", type: "output" }],
        },
      },
    }),
    getFile: vi.fn().mockResolvedValue(Buffer.from('{"ok": true}')),
    reboot: vi.fn().mockResolvedValue(undefined),
    close: vi.fn().mockResolvedValue(undefined),
  };
}

describe("ComfyVisionProvider & composeLabeledImageGrid", () => {
  const testUrl = "http://127.0.0.1:8199";
  let tmpDir: string;

  beforeEach(async () => {
    resetComfyWorkflowTracker();
    tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), "shots-comfy-vision-"));
  });

  afterEach(async () => {
    resetComfyWorkflowTracker();
    await fs.rm(tmpDir, { recursive: true, force: true });
  });

  describe("composeLabeledImageGrid", () => {
    it("throws on empty input", async () => {
      await expect(composeLabeledImageGrid([])).rejects.toThrow(
        /at least one image/i,
      );
    });

    it("returns raw dummy buffer when single image cannot be decoded", async () => {
      const dummy = Buffer.from("not-a-real-png");
      const out = await composeLabeledImageGrid([
        { buffer: dummy, label: "PANEL 1" },
      ]);
      expect(out).toBe(dummy);
    });

    it("stamps a dark banner on a single valid PNG and respects maxTileDim", async () => {
      const png = makeSolidPng(1600, 900, "#336699");
      const out = await composeLabeledImageGrid(
        [{ buffer: png, label: "PANEL 1: SHOT TO EVALUATE" }],
        { maxTileDim: 800 },
      );
      const decoded = await loadImage(out);
      expect(decoded.width).toBe(800);
      expect(decoded.height).toBeGreaterThan(450); // includes banner height
    });

    it("tiles 2 and 4 images into bounded grids and handles dummy buffers", async () => {
      const img1 = makeSolidPng(640, 360, "#ff0000");
      const img2 = makeSolidPng(640, 360, "#00ff00");
      const grid2 = await composeLabeledImageGrid(
        [
          { buffer: img1, label: "PANEL 1" },
          { buffer: img2, label: "PANEL 2" },
        ],
        { maxCanvasDim: 1200 },
      );
      const decoded2 = await loadImage(grid2);
      expect(decoded2.width).toBeLessThanOrEqual(1200);
      expect(decoded2.height).toBeLessThanOrEqual(1200);
      expect(decoded2.width).toBeGreaterThan(decoded2.height);

      const grid4 = await composeLabeledImageGrid(
        [
          { buffer: Buffer.from("fake-1"), label: "PANEL 1" },
          { buffer: img2, label: "PANEL 2" },
          { buffer: Buffer.from("fake-3"), label: "PANEL 3" },
          { buffer: img1, label: "PANEL 4" },
        ],
        { maxCanvasDim: 1024 },
      );
      const decoded4 = await loadImage(grid4);
      expect(decoded4.width).toBeLessThanOrEqual(1024);
      expect(decoded4.height).toBeLessThanOrEqual(1024);
    });
  });

  describe("workflow parameter injection", () => {
    it("injects node 2 image, node 3 prompt/overrides, and unique node 9 filename_prefix without adding extra LoadImage nodes", async () => {
      const client = createMockClient();
      const provider = new ComfyVisionProvider({
        url: testUrl,
        outputPath: tmpDir,
        client: client as any,
      });

      const result = await provider.analyzeImages(
        [
          { buffer: makeSolidPng(320, 180, "#222222"), label: "PANEL 1" },
          { buffer: makeSolidPng(320, 180, "#888888"), label: "PANEL 2" },
        ],
        "Inspect continuity and return JSON.",
        {
          maxLength: 1024,
          temperature: 0.15,
          seed: 4242,
        },
      );

      expect(result).toBe('{"ok": true}');
      expect(client.uploadFile).toHaveBeenCalledTimes(1);
      expect(client.queuePrompt).toHaveBeenCalledTimes(1);

      const queuedWorkflow = client.queuePrompt.mock.calls[0][0];
      expect(queuedWorkflow["2"].inputs.image).toBe("uploaded_grid.png");
      expect(queuedWorkflow["3"].inputs.prompt).toBe(
        "Inspect continuity and return JSON.",
      );
      expect(queuedWorkflow["3"].inputs.max_length).toBe(1024);
      expect(queuedWorkflow["3"].inputs["sampling_mode.temperature"]).toBe(0.15);
      expect(queuedWorkflow["3"].inputs["sampling_mode.seed"]).toBe(4242);
      expect(queuedWorkflow["9"].inputs.filename_prefix).toMatch(
        /^qwen35_i2t_\d+_[a-z0-9]+$/,
      );

      const loadImageNodes = Object.values(queuedWorkflow).filter(
        (n: any) => n?.class_type === "LoadImage",
      );
      expect(loadImageNodes).toHaveLength(1);
    });
  });

  describe("SaveText output recovery paths", () => {
    it("recovers text via file descriptor + client.getFile", async () => {
      const client = createMockClient();
      client.getHistory.mockResolvedValueOnce({
        outputs: {
          "9": {
            texts: [
              { filename: "caption_01.txt", subfolder: "sub", type: "output" },
            ],
          },
        },
      });
      client.getFile.mockResolvedValueOnce(Buffer.from("  hello from view  "));

      const provider = new ComfyVisionProvider({
        url: testUrl,
        outputPath: tmpDir,
        client: client as any,
      });

      const out = await provider.analyzeImage(Buffer.from("img"), "Describe");
      expect(out).toBe("hello from view");
      expect(client.getFile).toHaveBeenCalledWith(
        "caption_01.txt",
        "sub",
        "output",
      );
    });

    it("falls back to reading outputPath on disk when client.getFile rejects", async () => {
      const subDir = path.join(tmpDir, "notes");
      await fs.mkdir(subDir, { recursive: true });
      await fs.writeFile(
        path.join(subDir, "caption_disk.txt"),
        "  from local disk  ",
        "utf-8",
      );

      const client = createMockClient();
      client.getHistory.mockResolvedValueOnce({
        outputs: {
          "9": {
            files: [
              {
                filename: "caption_disk.txt",
                subfolder: "notes",
                type: "output",
              },
            ],
          },
        },
      });
      client.getFile.mockRejectedValueOnce(new Error("403 forbidden"));

      const provider = new ComfyVisionProvider({
        url: testUrl,
        outputPath: tmpDir,
        client: client as any,
      });

      const out = await provider.analyzeImage(Buffer.from("img"), "Describe");
      expect(out).toBe("from local disk");
    });

    it("recovers inline UI text array from outputs['9'].text", async () => {
      const client = createMockClient();
      client.getHistory.mockResolvedValueOnce({
        outputs: {
          "9": {
            text: ["line one", "line two"],
          },
        },
      });

      const provider = new ComfyVisionProvider({
        url: testUrl,
        outputPath: tmpDir,
        client: client as any,
      });

      const out = await provider.analyzeImage(Buffer.from("img"), "Describe");
      expect(out).toBe("line one\nline two");
    });

    it("falls back to newest matching prefix .txt file in outputPath when history omits UI metadata", async () => {
      const prefix = "qwen35_scan_test";
      const olderFile = path.join(tmpDir, `${prefix}_00001_.txt`);
      const newerFile = path.join(tmpDir, `${prefix}_00002_.txt`);
      await fs.writeFile(olderFile, "older content", "utf-8");
      await fs.writeFile(newerFile, "newest content", "utf-8");
      const now = Date.now() / 1000;
      await fs.utimes(olderFile, now - 10, now - 10);
      await fs.utimes(newerFile, now, now);

      const client = createMockClient();
      client.getHistory.mockResolvedValueOnce({ outputs: {} });

      const provider = new ComfyVisionProvider({
        url: testUrl,
        outputPath: tmpDir,
        client: client as any,
      });

      const out = await provider.analyzeImage(Buffer.from("img"), "Describe", {
        filenamePrefix: prefix,
      });
      expect(out).toBe("newest content");
    });

    it("throws a clear error when no text output can be found", async () => {
      const client = createMockClient();
      client.getHistory.mockResolvedValueOnce({ outputs: { "42": {} } });

      const provider = new ComfyVisionProvider({
        url: testUrl,
        outputPath: tmpDir,
        client: client as any,
      });

      await expect(
        provider.analyzeImage(Buffer.from("img"), "Describe", {
          filenamePrefix: "missing_prefix",
        }),
      ).rejects.toThrow(/output nodes=\[42\]/);
    });
  });

  describe("ComfyWorkflowTracker VRAM management", () => {
    it("reboots on switch from ltx-2.5, stays resident on consecutive runs, and unloadIfUsed clears state once", async () => {
      recordComfyWorkflow(testUrl, "ltx-2.5", true);

      const client = createMockClient();
      const provider = new ComfyVisionProvider({
        url: testUrl,
        outputPath: tmpDir,
        client: client as any,
      });

      await provider.analyzeImage(Buffer.from("img1"), "Check 1");
      expect(client.reboot).toHaveBeenCalledTimes(1);
      expect(getComfyWorkflowState(testUrl)).toEqual({
        tag: COMFY_VISION_WORKFLOW_TAG,
        consecutiveCount: 1,
      });

      await provider.analyzeImage(Buffer.from("img2"), "Check 2");
      expect(client.reboot).toHaveBeenCalledTimes(1);
      expect(getComfyWorkflowState(testUrl)).toEqual({
        tag: COMFY_VISION_WORKFLOW_TAG,
        consecutiveCount: 2,
      });

      await provider.unloadIfUsed();
      expect(client.reboot).toHaveBeenCalledTimes(2);
      expect(getComfyWorkflowState(testUrl)).toBeUndefined();

      await provider.unloadIfUsed();
      expect(client.reboot).toHaveBeenCalledTimes(2);
    });
  });
});
