import fs from "node:fs/promises";
import path from "node:path";
import { createCanvas, loadImage } from "canvas";
import { ComfyClient } from "../../utils/comfy-client";
import {
  clearComfyWorkflowState,
  getComfyWorkflowState,
  recordComfyWorkflow,
} from "../../utils/comfy-workflow-tracker";

export const DEFAULT_COMFY_VISION_WORKFLOW =
  "comfy/image_to_text_qwen3_5.json";
export const DEFAULT_COMFY_VISION_MODEL = "qwen3.5";
export const COMFY_VISION_WORKFLOW_TAG = "comfy-vision-qwen35";

export interface LabeledVisionImage {
  buffer: Buffer;
  label?: string;
}

export interface ComfyVisionProviderConfig {
  url?: string;
  outputPath?: string;
  workflowPath?: string;
  timeoutMs?: number;
  client?: ComfyClient;
}

export interface ComfyImageToTextOptions {
  maxLength?: number;
  temperature?: number;
  seed?: number;
  timeoutMs?: number;
  workflowPath?: string;
  filenamePrefix?: string;
}

function clampInt(val: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, Math.round(val)));
}

/**
 * Stamps dark `#111111` role banners onto one or more images and composes them
 * into a single PNG buffer suitable for single-image `LoadImage` workflows such
 * as `comfy/image_to_text_qwen3_5.json` (`"2":"inputs":"image"`).
 */
export async function composeLabeledImageGrid(
  items: LabeledVisionImage[],
  options?: { maxTileDim?: number; maxCanvasDim?: number },
): Promise<Buffer> {
  if (!items || items.length === 0) {
    throw new Error("composeLabeledImageGrid requires at least one image.");
  }

  const envMaxDim = Number(process.env.COMFY_VISION_MAX_IMAGE_DIM);
  const rawSingleMax =
    typeof options?.maxTileDim === "number" &&
    Number.isFinite(options.maxTileDim)
      ? options.maxTileDim
      : Number.isFinite(envMaxDim) && envMaxDim > 0
        ? envMaxDim
        : 1024;
  const maxTileDim = clampInt(rawSingleMax, 256, 2048);

  if (items.length === 1) {
    const item = items[0];
    try {
      const img = await loadImage(item.buffer);
      const longest = Math.max(img.width, img.height);
      const scale = longest > maxTileDim ? maxTileDim / longest : 1;
      const targetW = Math.max(1, Math.round(img.width * scale));
      const targetH = Math.max(1, Math.round(img.height * scale));
      const bannerH = item.label
        ? Math.max(28, Math.round(targetH * 0.06))
        : 0;

      const canvas = createCanvas(targetW, targetH + bannerH);
      const ctx = canvas.getContext("2d");

      if (item.label && bannerH > 0) {
        ctx.fillStyle = "#111111";
        ctx.fillRect(0, 0, targetW, bannerH);
        const fontPx = Math.max(14, Math.min(24, Math.round(bannerH * 0.55)));
        ctx.font = `bold ${fontPx}px sans-serif`;
        ctx.fillStyle = "#FFFFFF";
        ctx.textBaseline = "middle";
        ctx.fillText(item.label, 12, Math.round(bannerH / 2), targetW - 24);
      }

      ctx.drawImage(img, 0, bannerH, targetW, targetH);
      return canvas.toBuffer("image/png");
    } catch {
      return item.buffer;
    }
  }

  const rawCanvasMax =
    typeof options?.maxCanvasDim === "number" &&
    Number.isFinite(options.maxCanvasDim)
      ? options.maxCanvasDim
      : Number.isFinite(envMaxDim) && envMaxDim > 0
        ? envMaxDim
        : 1920;
  const maxCanvasDim = clampInt(rawCanvasMax, 512, 2048);

  const count = items.length;
  const cols = count <= 2 ? count : Math.ceil(Math.sqrt(count));
  const rows = Math.ceil(count / cols);
  const gutter = 4;

  const loaded: Array<{
    img: Awaited<ReturnType<typeof loadImage>> | null;
    width: number;
    height: number;
    label?: string;
  }> = [];

  for (const item of items) {
    try {
      const img = await loadImage(item.buffer);
      loaded.push({
        img,
        width: Math.max(1, img.width),
        height: Math.max(1, img.height),
        label: item.label,
      });
    } catch {
      loaded.push({
        img: null,
        width: 320,
        height: 180,
        label: item.label,
      });
    }
  }

  const cellContentW = Math.max(
    1,
    Math.floor((maxCanvasDim - gutter * (cols + 1)) / cols),
  );
  const cellAspect = Math.max(
    0.5,
    Math.min(
      2.5,
      loaded.reduce((sum, entry) => sum + entry.width / entry.height, 0) /
        loaded.length,
    ),
  );
  let cellContentH = Math.max(1, Math.round(cellContentW / cellAspect));
  let bannerH = loaded.some((e) => e.label)
    ? Math.max(28, Math.min(44, Math.round(cellContentH * 0.1)))
    : 0;

  let tileW = cellContentW;
  let tileH = cellContentH + bannerH;
  const totalH = rows * tileH + gutter * (rows + 1);
  if (totalH > maxCanvasDim) {
    const scale =
      (maxCanvasDim - gutter * (rows + 1)) / Math.max(1, rows * tileH);
    tileW = Math.max(1, Math.floor(tileW * scale));
    tileH = Math.max(1, Math.floor(tileH * scale));
    bannerH = loaded.some((e) => e.label)
      ? Math.max(20, Math.min(44, Math.round(bannerH * scale)))
      : 0;
    cellContentH = Math.max(1, tileH - bannerH);
  }

  const canvasW = cols * tileW + gutter * (cols + 1);
  const canvasH = rows * tileH + gutter * (rows + 1);
  const canvas = createCanvas(canvasW, canvasH);
  const ctx = canvas.getContext("2d");

  ctx.fillStyle = "#222222";
  ctx.fillRect(0, 0, canvasW, canvasH);

  for (let i = 0; i < loaded.length; i++) {
    const entry = loaded[i];
    const col = i % cols;
    const row = Math.floor(i / cols);
    const x = gutter + col * (tileW + gutter);
    const y = gutter + row * (tileH + gutter);

    ctx.fillStyle = "#000000";
    ctx.fillRect(x, y, tileW, tileH);

    if (bannerH > 0) {
      ctx.fillStyle = "#111111";
      ctx.fillRect(x, y, tileW, bannerH);
      if (entry.label) {
        const fontPx = Math.max(12, Math.min(22, Math.round(bannerH * 0.55)));
        ctx.font = `bold ${fontPx}px sans-serif`;
        ctx.fillStyle = "#FFFFFF";
        ctx.textBaseline = "middle";
        ctx.fillText(
          entry.label,
          x + 8,
          y + Math.round(bannerH / 2),
          Math.max(1, tileW - 16),
        );
      }
    }

    const contentY = y + bannerH;
    if (entry.img) {
      const fitScale = Math.min(tileW / entry.width, cellContentH / entry.height);
      const drawW = Math.max(1, Math.round(entry.width * fitScale));
      const drawH = Math.max(1, Math.round(entry.height * fitScale));
      const drawX = x + Math.floor((tileW - drawW) / 2);
      const drawY = contentY + Math.floor((cellContentH - drawH) / 2);
      ctx.drawImage(entry.img, drawX, drawY, drawW, drawH);
    } else {
      ctx.fillStyle = "#333333";
      ctx.fillRect(x + 2, contentY + 2, Math.max(1, tileW - 4), Math.max(1, cellContentH - 4));
      if (entry.label) {
        ctx.font = "14px sans-serif";
        ctx.fillStyle = "#DDDDDD";
        ctx.textBaseline = "middle";
        ctx.fillText(
          entry.label,
          x + 10,
          contentY + Math.round(cellContentH / 2),
          Math.max(1, tileW - 20),
        );
      }
    }
  }

  return canvas.toBuffer("image/png");
}

interface ComfyOutputFileDescriptor {
  filename: string;
  subfolder?: string;
  type?: string;
}

function isFileDescriptor(value: unknown): value is ComfyOutputFileDescriptor {
  return (
    typeof value === "object" &&
    value !== null &&
    typeof (value as any).filename === "string" &&
    (value as any).filename.trim().length > 0
  );
}

/**
 * Local Qwen 3.5 image-to-text provider backed by ComfyUI's
 * `comfy/image_to_text_qwen3_5.json` workflow (`LoadImage` node `"2"`,
 * `TextGenerateV2` node `"3"`, `SaveText` node `"9"`).
 */
export class ComfyVisionProvider {
  private readonly baseUrl: string;
  private readonly outputPath?: string;
  private readonly workflowPath: string;
  private readonly timeoutMs: number;
  private readonly client: ComfyClient;
  private invokedSinceUnload = false;

  constructor(config: ComfyVisionProviderConfig = {}) {
    this.baseUrl = (
      config.url ||
      process.env.COMFYUI_URL ||
      process.env.COMFY_URL ||
      "http://localhost:8188"
    ).trim();
    this.outputPath = config.outputPath ?? process.env.COMFYUI_OUTPUT_PATH;
    this.workflowPath =
      config.workflowPath || path.resolve(DEFAULT_COMFY_VISION_WORKFLOW);
    this.timeoutMs = config.timeoutMs ?? 180_000;
    this.client = config.client ?? new ComfyClient({ baseUrl: this.baseUrl });
  }

  private async prepareVramForVisionWorkflow(): Promise<void> {
    const prev = getComfyWorkflowState(this.baseUrl);
    if (
      prev &&
      prev.tag !== COMFY_VISION_WORKFLOW_TAG &&
      prev.tag !== "ollama-llm" &&
      typeof (this.client as any).reboot === "function"
    ) {
      await this.client.reboot();
    }
    recordComfyWorkflow(
      this.baseUrl,
      COMFY_VISION_WORKFLOW_TAG,
      !prev || prev.tag !== COMFY_VISION_WORKFLOW_TAG,
    );
  }

  private async extractSavedTextResult(
    outputs: Record<string, any> | undefined,
    filenamePrefix: string,
  ): Promise<string> {
    const safeOutputs = outputs && typeof outputs === "object" ? outputs : {};
    const orderedKeys = [
      ...(Object.prototype.hasOwnProperty.call(safeOutputs, "9") ? ["9"] : []),
      ...Object.keys(safeOutputs)
        .filter((k) => k !== "9")
        .reverse(),
    ];

    // 1. File descriptor lookup (ComfyUI /view, with local disk fallback)
    const descriptorFields = ["files", "texts", "text_files", "documents", "text"];
    for (const key of orderedKeys) {
      const nodeOut = safeOutputs[key];
      if (!nodeOut || typeof nodeOut !== "object") continue;

      const candidateArrays: unknown[] = [];
      for (const field of descriptorFields) {
        if (Array.isArray(nodeOut[field])) {
          candidateArrays.push(nodeOut[field]);
        }
      }
      for (const [field, val] of Object.entries(nodeOut)) {
        if (!descriptorFields.includes(field) && Array.isArray(val)) {
          candidateArrays.push(val);
        }
      }

      for (const arr of candidateArrays) {
        for (const entry of arr as unknown[]) {
          if (!isFileDescriptor(entry)) continue;
          const subfolder = entry.subfolder || "";
          const type = entry.type || "output";
          try {
            const buf = await this.client.getFile(
              entry.filename,
              subfolder,
              type,
            );
            return buf.toString("utf-8").trim();
          } catch {
            if (this.outputPath) {
              const diskPath = path.join(
                this.outputPath,
                subfolder,
                entry.filename,
              );
              try {
                const raw = await fs.readFile(diskPath, "utf-8");
                return raw.trim();
              } catch {
                // Continue searching other descriptors / fallbacks
              }
            }
          }
        }
      }
    }

    // 2. Inline UI text metadata
    for (const key of orderedKeys) {
      const nodeText = safeOutputs[key]?.text;
      if (typeof nodeText === "string" && nodeText.trim().length > 0) {
        return nodeText.trim();
      }
      if (Array.isArray(nodeText)) {
        const joined = nodeText
          .filter((item): item is string => typeof item === "string")
          .join("\n")
          .trim();
        if (joined.length > 0) {
          return joined;
        }
      }
    }

    // 3. Local COMFYUI_OUTPUT_PATH prefix scan fallback
    if (this.outputPath) {
      const prefixDir = path.dirname(filenamePrefix);
      const prefixBase = path.basename(filenamePrefix);
      const scanDir =
        prefixDir && prefixDir !== "."
          ? path.join(this.outputPath, prefixDir)
          : this.outputPath;
      try {
        const entries = await fs.readdir(scanDir, { withFileTypes: true });
        const matches: Array<{
          name: string;
          fullPath: string;
          mtimeMs: number;
        }> = [];
        for (const entry of entries) {
          if (!entry.isFile()) continue;
          if (!entry.name.startsWith(prefixBase) || !entry.name.endsWith(".txt")) {
            continue;
          }
          const fullPath = path.join(scanDir, entry.name);
          const stat = await fs.stat(fullPath);
          matches.push({ name: entry.name, fullPath, mtimeMs: stat.mtimeMs });
        }
        if (matches.length > 0) {
          matches.sort((a, b) => {
            if (b.mtimeMs !== a.mtimeMs) return b.mtimeMs - a.mtimeMs;
            return b.name.localeCompare(a.name);
          });
          const raw = await fs.readFile(matches[0].fullPath, "utf-8");
          return raw.trim();
        }
      } catch {
        // Fall through to structured error
      }
    }

    const availableKeys = Object.keys(safeOutputs);
    throw new Error(
      `No text output found from ComfyUI SaveText workflow (prefix="${filenamePrefix}", output nodes=[${availableKeys.join(", ")}])`,
    );
  }

  /**
   * Uploads a single image to ComfyUI, injects `"2":"inputs":"image"` and
   * `"3":"inputs":"prompt"` into `comfy/image_to_text_qwen3_5.json`, executes
   * the workflow, and returns the saved `.txt` content.
   */
  async analyzeImage(
    image: Buffer,
    prompt: string,
    options?: ComfyImageToTextOptions,
  ): Promise<string> {
    await this.prepareVramForVisionWorkflow();
    this.invokedSinceUnload = true;

    const uploadFilename = `qwen35_in_${Date.now()}_${Math.random().toString(36).slice(2, 8)}.png`;
    const uploadRes = await this.client.uploadFile(image, uploadFilename);
    const uploadedName =
      typeof (uploadRes as any)?.name === "string" &&
      (uploadRes as any).name.trim().length > 0
        ? (uploadRes as any).name.trim()
        : uploadFilename;

    const workflowPath = options?.workflowPath || this.workflowPath;
    const workflow = JSON.parse(await fs.readFile(workflowPath, "utf-8"));

    this.client.setNodeParameter(workflow, "2", "image", uploadedName);
    this.client.setNodeParameter(workflow, "3", "prompt", prompt);

    if (typeof options?.maxLength === "number" && Number.isFinite(options.maxLength)) {
      this.client.setNodeParameter(
        workflow,
        "3",
        "max_length",
        Math.max(1, Math.round(options.maxLength)),
      );
    }
    if (
      typeof options?.temperature === "number" &&
      Number.isFinite(options.temperature)
    ) {
      this.client.setNodeParameter(
        workflow,
        "3",
        "sampling_mode.temperature",
        options.temperature,
      );
    }
    if (typeof options?.seed === "number" && Number.isFinite(options.seed)) {
      this.client.setNodeParameter(
        workflow,
        "3",
        "sampling_mode.seed",
        Math.round(options.seed),
      );
    }

    const filenamePrefix =
      options?.filenamePrefix ||
      `qwen35_i2t_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
    if (workflow["9"]) {
      this.client.setNodeParameter(
        workflow,
        "9",
        "filename_prefix",
        filenamePrefix,
      );
    }

    const promptId = await this.client.queuePrompt(workflow);
    await this.client.waitForCompletion(
      promptId,
      options?.timeoutMs ?? this.timeoutMs,
    );
    const history = await this.client.getHistory(promptId);
    return await this.extractSavedTextResult(history?.outputs, filenamePrefix);
  }

  /**
   * Composes one or more labeled images into a single labeled grid buffer and
   * sends it through `analyzeImage`.
   */
  async analyzeImages(
    items: LabeledVisionImage[],
    prompt: string,
    options?: ComfyImageToTextOptions,
  ): Promise<string> {
    const gridBuffer = await composeLabeledImageGrid(items);
    return await this.analyzeImage(gridBuffer, prompt, options);
  }

  /**
   * Unloads ComfyUI vision weights via `/free` if this provider ran since the
   * last unload, and clears the tracked workflow state for this ComfyUI URL.
   */
  async unloadIfUsed(): Promise<void> {
    if (!this.invokedSinceUnload) {
      return;
    }
    this.invokedSinceUnload = false;
    try {
      await this.client.reboot();
    } catch {
      // Best-effort VRAM flush
    }
    clearComfyWorkflowState(this.baseUrl);
  }

  async close(): Promise<void> {
    await this.client.close();
  }
}
