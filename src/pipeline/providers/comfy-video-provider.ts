import fs from "node:fs/promises";
import path from "node:path";
import { exec } from "node:child_process";
import { promisify } from "node:util";
import os from "node:os";
import { ComfyClient } from "../../utils/comfy-client";
import { getComfyWorkflowState, recordComfyWorkflow } from "../../utils/comfy-workflow-tracker";
import { VideoProvider, VideoUpscaleOptions } from "../../types/providers";
import {
  RELAYVSR_MAX_DURATION_SEC,
  RELAYVSR_SCALE,
  VideoUpscalerEngine,
  resolveVideoUpscaleConfig,
} from "../../types/video-model";
import {
  computeBalancedChunkRanges,
  probeVideoMetadata,
  splitVideoIntoChunks,
  stitchUpscaledChunks,
} from "../../utils/video-upscale-utils";

const execAsync = promisify(exec);

/**
 * Maximum number of consecutive LTX 2.5 runs sharing resident ComfyUI model weights
 * via `/free { unload_models: false }` before forcing a full model unload reboot.
 */
export const LTX25_FULL_REBOOT_INTERVAL = 5;

/**
 * Maximum number of consecutive RelayVSR runs sharing resident ComfyUI model weights
 * via `/free { unload_models: false }` before forcing a full model unload reboot.
 */
export const RELAYVSR_FULL_REBOOT_INTERVAL = 5;

/**
 * Resizes an image buffer to exact width x height using FFmpeg Lanczos scaling.
 * Falls back to the original image buffer if FFmpeg fails or input buffer is invalid.
 */
async function scaleImageLanczos(imageBuffer: Buffer, width: number, height: number): Promise<Buffer> {
  const tmpId = `${Date.now()}_${Math.random().toString(36).substring(2, 8)}`;
  const inputPath = path.join(os.tmpdir(), `comfy_scale_in_${tmpId}.png`);
  const outputPath = path.join(os.tmpdir(), `comfy_scale_out_${tmpId}.png`);

  try {
    await fs.writeFile(inputPath, imageBuffer);
    const command = `ffmpeg -hide_banner -y -i "${inputPath}" -vf "scale=${width}:${height}:flags=lanczos" -frames:v 1 "${outputPath}"`;
    await execAsync(command);
    const scaledBuffer = await fs.readFile(outputPath);
    console.log(`📐 Pre-scaled input image to ${width}x${height} (FFmpeg Lanczos)`);
    return scaledBuffer;
  } catch (err) {
    // If FFmpeg fails (e.g. invalid test image buffer), fall back gracefully to original
    return imageBuffer;
  } finally {
    try { await fs.unlink(inputPath); } catch {}
    try { await fs.unlink(outputPath); } catch {}
  }
}

/**
 * Resolves LTX 2.5 width and height based on resolution and aspect ratio (16:9 landscape vs 9:16 portrait).
 */
export function getLTX25Dimensions(resolution?: string, isPortrait?: boolean): { width: number; height: number } {
  const normRes = (resolution || "720p").toLowerCase();
  if (isPortrait) {
    switch (normRes) {
      case "360p": return { width: 384, height: 640 };
      case "1080p": return { width: 1080, height: 1920 };
      case "1440p": return { width: 1440, height: 2560 };
      case "4k": return { width: 2160, height: 3840 };
      case "720p":
      default:
        return { width: 720, height: 1280 };
    }
  } else {
    switch (normRes) {
      case "360p": return { width: 640, height: 384 };
      case "1080p": return { width: 1920, height: 1080 };
      case "1440p": return { width: 2560, height: 1440 };
      case "4k": return { width: 3840, height: 2160 };
      case "720p":
      default:
        return { width: 1280, height: 720 };
    }
  }
}

/**
 * Distilled LTX 2.5 workflows run Pass 2 at `video_cfg: 1` (positive-prompt only).
 * Any mention of human anatomy or clothing ("0 hands", "no fingers", "no sleeves",
 * "no human bodies, arms, hands, fingers, or sleeves enter the frame") inside the
 * positive prompt activates those exact tokens in Gemma/DiT cross-attention and causes
 * LTX 2.5 to synthesize a sleeved arm, hand, or person in a coat entering the frame.
 * When a shot is tagged as a 0-human still-life, this sanitizer replaces all negated
 * human/limb sentences with purely affirmative inanimate still-life descriptions.
 */
export function sanitizeZeroHumanPromptForDistilledCFG1(prompt: string): string {
  if (!/\b0\s+HUMANS\s+IN\s+FRAME\b|\[PROP INSERT MACRO FRAMING\]/i.test(prompt)) {
    return prompt;
  }
  let sanitized = prompt
    .replace(/\bEXACT\s+0\s+HUMANS\s+IN\s+FRAME\.?/gi, "UNOCCUPIIMATE STILL-LIFE."
      .replace("UNOCCUPIIMATE", "UNOCCUPIED INANIMATE"))
    .replace(
      /\[CHARACTER INVENTORY:\s*0\s*HUMANS\s*IN\s*FRAME\]\s*(?:\n[^\n]*)?/gi,
      "[INANIMATE STILL-LIFE INVENTORY]\nStationary desktop and architectural objects only."
    )
    .replace(
      /\[PROP INSERT MACRO FRAMING\]\s*\n[^\n]*/gi,
      "[PROP INSERT MACRO FRAMING]\nSTRICT REQUIREMENT: Tight still-life framing focused purely on stationary inanimate tabletop objects locked to Frame 1."
    )
    .replace(
      /CHARACTER ACTING & EYE LIFE\s*\n[^\n]*(?:HUMANS|hands?|fingers?|biological|characters?)[^\n]*/gi,
      "CHARACTER ACTING & EYE LIFE\nStationary inanimate still-life composition."
    )
    .replace(
      /[^.\n]*\b(?:0\s+human|no\s+human|zero\s+human|no\s+hands?|0\s+hands?|zero\s+hands?|0\s+fingers?|no\s+fingers?|zero\s+fingers?|left\s+hand|right\s+hand|index\s+finger|thumb|knuckles|earcup|pencil\s+business|sleeves?|human\s+bodies|human\s+anatomy|human\s+limbs?|human\s+elements?|human\s+presence|human\s+interaction|extraneous\s+people|silhouettes?)\b[^.\n]*\.?/gi,
      "All visible surfaces and inanimate objects remain completely stationary and undisturbed."
    )
    .replace(
      /(All visible surfaces and inanimate objects remain completely stationary and undisturbed\.\s*){2,}/g,
      "All visible surfaces and inanimate objects remain completely stationary and undisturbed.\n"
    )
    .replace(/\b47°\s+FOV\s*\(Neutral\s+human\s+perspective\)/gi, "47° FOV (Standard rectilinear lens)");

  if (/\bpencil\b[\s\S]*?\bnotepad\b/i.test(sanitized)) {
    sanitized = sanitized.replace(
      /\bdisplay\s+subtle,\s+active\s+fluctuating\s+[^.\n]+?\s+in\s+real\s+time\b/gi,
      "display a steady, unmoving green phosphor readout"
    );
  }
  return sanitized;
}

/**
 * Distilled CFG=1 video workflows only use the positive prompt without negative-guidance contrast,
 * so negated gaze prohibitions ("NEVER look into the camera lens") activate lens-staring tokens.
 * Rewrites negated camera-lens phrases into affirmative off-axis gaze instructions.
 */
export function rewriteNegatedLensGazeForCFG1(prompt: string): string {
  return prompt
    .replace(
      /\(\s*gaze\s+directed\s+off-axis\s*(?:—|--|-)\s*NOT\s+looking\s+into\s+the\s+camera\s+lens\s*\)/gi,
      "(gaze directed steadily off-axis toward the conversation partner)"
    )
    .replace(
      /\s*(?:—|--|-)\s*(?:NEVER|never|NOT)\s+(?:turn\s+(?:their\s+|his\s+|her\s+)?eyes\s+or\s+head\s+to\s+look|look(?:ing|s)?|stare|staring)\s+(?:directly\s+)?into\s+(?:the\s+)?camera\s+lens(?:\s+or\s+(?:face|facing|look(?:ing)?\s+(?:directly\s+)?at|stare|staring\s+at)\s+(?:the\s+)?(?:viewer|camera(?:\s+lens)?))?\b/gi,
      ", gaze held steadily off-axis toward the off-camera conversation partner"
    )
    .replace(
      /(?:[,;]\s*)?\b(?:NEVER|never|NOT)\s+(?:turn\s+(?:their\s+|his\s+|her\s+)?eyes\s+or\s+head\s+to\s+look|look(?:ing|s)?|stare|staring)\s+(?:directly\s+)?into\s+(?:the\s+)?camera\s+lens(?:\s+or\s+(?:face|facing|look(?:ing)?\s+(?:directly\s+)?at|stare|staring\s+at)\s+(?:the\s+)?(?:viewer|camera(?:\s+lens)?))?\b/gi,
      ", gaze held steadily off-axis toward the off-camera conversation partner"
    )
    .replace(
      /(?:[,;]\s*|\s*(?:—|--|-)\s*)?\b(?:NEVER|never|NOT)\s+(?:face|facing)\s+(?:the\s+)?viewer\b/gi,
      ", gaze held steadily off-axis toward the off-camera conversation partner"
    )
    .replace(/,\s*,+/g, ",");
}

/**
 * Distilled CFG=1 video workflows run positive-only without negative guidance,
 * so negated speech prohibitions ("NEVER animate X speaking or mouthing any words",
 * "0 SPOKEN WORDS") trigger phantom mouthing on silent / off-screen VO shots.
 * Rewrites silent-listener clauses into purely affirmative closed-lip stillness phrasing.
 * Leaves active on-screen speaker prompts completely untouched.
 */
export function rewriteNegatedSpeechForCFG1(prompt: string): string {
  if (
    /\[AUDIO & ON-SCREEN SPEECH\]/i.test(prompt) ||
    /\bACTIVE ON-SCREEN SPEAKER\b/i.test(prompt)
  ) {
    return prompt;
  }
  return prompt
    .replace(
      /SILENT LISTENER LOCK:\s*([^\n]+?)\s+listens?\s+silently\s+with\s+mouth,\s*jaw,\s*and\s+lips\s+completely\s+closed\s+and\s+motionless\s+throughout\s+the\s+entire\s+([\d.]+s)\s+shot\.\s*No\s+character\s+in\s+frame\s+speaks\s+or\s+mouths\s+any\s+words\.?/gi,
      "SILENT STILLNESS LOCK: $1 holds calm, quiet composure with gently sealed lips and a relaxed, motionless jaw throughout the entire $2 shot.",
    )
    .replace(
      /—\s*SPEECH ROLE\s+for\s+([^:\n]+):\s*SILENT LISTENER\s*\(0\s+SPOKEN\s+WORDS\)\.\s*Mouth,\s*lips,\s*jaw,\s*and\s+throat\s+MUST\s+remain\s+completely\s+closed\s+and\s+motionless\s+throughout\s+the\s+entire\s+shot;\s*NEVER\s+animate\s+[^.\n]*?\bspeaking\s+or\s+mouthing\s+any\s+words\.?/gi,
      "— FACIAL STILLNESS for $1: Calm, quiet composure with gently sealed lips and a completely relaxed, motionless jaw throughout the entire shot.",
    )
    .replace(
      /zero\s+speech,\s*zero\s+phantom\s+mouthing,\s*zero\s+theatrical\s+mugging/gi,
      "calm, quiet closed-lip composure with a relaxed jaw",
    )
    .replace(
      /No\s+character\s+in\s+frame\s+speaks\s+or\s+mouths\s+any\s+words\.?/gi,
      "Every visible character maintains gently sealed lips and a relaxed, motionless jaw.",
    )
    .replace(
      /(?:;\s*)?\bNEVER\s+animate\s+[^.\n]*?\bspeaking\s+or\s+mouthing\s+any\s+words\.?/gi,
      " with gently sealed lips and a motionless jaw throughout.",
    )
    .replace(
      /No\s+dialogue\.\s*There\s+is\s+no\s+spoken\s+audio\s+in\s+this\s+shot\.\s*Ambient\s+room\s+tone\s+only\.?/gi,
      "Quiet ambient room tone only.",
    )
    .replace(/\bSpeech\s+conveyed\s+(?:solely\s+)?through\b/gi, "Emotion conveyed solely through")
    .replace(
      /\bSilent\s+listener\s+with\s+(?:0|zero)\s+spoken\s+words\.?/gi,
      "Calm, quiet composure with gently sealed lips.",
    )
    .replace(/\(\s*(?:0|zero)\s+spoken\s+words\s*\)/gi, "(quiet closed-lip stillness)")
    .replace(/\[SILENT LISTENER\s*[—–-]\s*LIPS CLOSED\]/gi, "[QUIET STILLNESS — LIPS GENTLY SEALED]")
    .replace(/\bSILENT LISTENER LOCK:/gi, "SILENT STILLNESS LOCK:")
    .replace(/\bCommunicates\s+through\b/gi, "Conveys quiet presence through");
}

export interface ComfyVideoProviderConfig {
  url: string;
  output_path: string;
  videoModel?: string;
  videoUpscaler?: VideoUpscalerEngine;
}

/**
 * Video provider implementation using local ComfyUI (LTX 2.3, LTX 2.5 & MiniMax-H3).
 */
export class ComfyVideoProvider implements VideoProvider {
  private client: ComfyClient;
  private outputPath: string;

  /**
   * @param config Configuration including ComfyUI URL, local output path, and video model.
   */
  constructor(private config: ComfyVideoProviderConfig) {
    this.client = new ComfyClient({ baseUrl: config.url });
    this.outputPath = config.output_path;
  }

  /**
   * Generates a video clip based on an initial image and motion prompt.
   * @param image The base frame for the video.
   * @param prompt The motion prompt.
   * @param options Optional configuration (e.g., duration, fps).
   * @returns A promise that resolves to the path of the generated video clip.
   */
  async generateVideo(image: Buffer, prompt: string, options?: any): Promise<string> {
    if (this.config.videoModel === "minimax-h3") {
      return this.generateMiniMaxH3Video(image, prompt, options);
    }
    if (this.config.videoModel === "ltx-2.5") {
      return this.generateLTX25Video(image, prompt, options);
    }
    return this.generateLTXVideo(image, prompt, options);
  }

  private async generateMiniMaxH3Video(image: Buffer, prompt: string, options?: any): Promise<string> {
    const maxRetries = 2;
    let lastError: any;

    for (let attempt = 1; attempt <= maxRetries; attempt++) {
      try {
        if (attempt > 1) {
          console.log(`  🔄 Retrying MiniMax-H3 video generation (Attempt ${attempt}/${maxRetries})...`);
        }

        // 0. Reboot ComfyUI to clear memory
        await this.reboot();
        recordComfyWorkflow(this.config.url, "minimax-h3", true);

        // Pre-scale input frames using FFmpeg Lanczos to match target resolution
        const width = options?.resolution === "1080p" ? 1920 : 1280;
        const height = options?.resolution === "1080p" ? 1088 : 720;
        const scaledImage = await scaleImageLanczos(image, width, height);

        // 1. Upload first frame image to ComfyUI
        const firstFrameFilename = `shot_base_${Date.now()}.png`;
        console.log(`📤 Uploading first frame to ComfyUI: ${firstFrameFilename}`);
        await this.client.uploadFile(scaledImage, firstFrameFilename);

        // 2. Load Workflow
        const workflowPath = path.resolve("comfy/image_to_video_minimax_h3.json");
        const workflow = JSON.parse(await fs.readFile(workflowPath, "utf-8"));

        // 3. Inject Parameters
        // Node 114: LoadImage (First frame image)
        this.client.setNodeParameter(workflow, "114", "image", firstFrameFilename);

        // Node 121: LoadImage (Last frame image)
        if (options?.lastFrame && Buffer.isBuffer(options.lastFrame)) {
          const scaledLastFrame = await scaleImageLanczos(options.lastFrame, width, height);
          const lastFrameFilename = `shot_end_${Date.now()}.png`;
          console.log(`📤 Uploading last frame to ComfyUI: ${lastFrameFilename}`);
          await this.client.uploadFile(scaledLastFrame, lastFrameFilename);
          this.client.setNodeParameter(workflow, "121", "image", lastFrameFilename);
        } else {
          // If no last frame, remove last_frame input reference from MiniMaxH3ImageToVideo node
          if (workflow["105:104"]?.inputs?.last_frame) {
            delete workflow["105:104"].inputs.last_frame;
          }
        }

        // Node 105:111: PrimitiveFloat (Duration in seconds)
        const durationSeconds = typeof options?.durationSeconds === "number"
          ? options.durationSeconds
          : parseFloat(options?.duration || "5");
        this.client.setNodeParameter(workflow, "105:111", "value", durationSeconds);

        // Node 105:104: MiniMaxH3ImageToVideo (Prompt)
        this.client.setNodeParameter(workflow, "105:104", "prompt", prompt);

        // 4. Queue Prompt
        console.log(`🎬 Queueing video generation (MiniMax-H3)...`);
        console.log(`  💬 MiniMax-H3 Prompt:\n"${prompt}"`);
        const promptId = await this.client.queuePrompt(workflow);

        // 5. Wait for Completion (60 minutes default for MiniMax-H3 1080p generation)
        const timeout = options?.timeout || 3600000;
        await this.client.waitForCompletion(promptId, timeout);

        // 6. Get Filename from History
        const history = await this.client.getHistory(promptId);
        const outputs = history?.outputs || {};

        let videoFilename: string | undefined;
        for (const id of Object.keys(outputs).reverse()) {
          const nodeOutput = outputs[id];
          const files = nodeOutput.gifs || nodeOutput.videos || nodeOutput.images;

          if (files && files.length > 0) {
            const videoFile = files.find((f: any) =>
              f.filename.endsWith(".mp4") ||
              f.filename.endsWith(".gif") ||
              f.filename.endsWith(".webm")
            ) || files[0];

            videoFilename = videoFile.filename;
            break;
          }
        }

        if (!videoFilename) {
          console.error("❌ ComfyUI History Outputs:", JSON.stringify(outputs, null, 2));
          throw new Error("No video output found in ComfyUI history for MiniMax-H3");
        }

        // 7. Download the video from ComfyUI
        console.log(`📥 Downloading video from ComfyUI: ${videoFilename}`);
        const videoBuffer = await this.client.getFile(videoFilename);

        // 8. Save to local output directory
        const localVideoPath = path.join(this.outputPath, videoFilename);
        await fs.mkdir(this.outputPath, { recursive: true });
        await fs.writeFile(localVideoPath, videoBuffer);

        return localVideoPath;
      } catch (error) {
        lastError = error;
        console.warn(`    ⚠️ MiniMax-H3 video generation failed on attempt ${attempt}: ${error instanceof Error ? error.message : error}`);
        if (attempt === maxRetries) {
          throw error;
        }
        await new Promise(r => setTimeout(r, 10000));
      }
    }
    throw lastError;
  }

  private async generateLTX25Video(image: Buffer, prompt: string, options?: any): Promise<string> {
    const maxRetries = 2;
    let lastError: any;

    for (let attempt = 1; attempt <= maxRetries; attempt++) {
      try {
        if (attempt > 1) {
          console.log(`  🔄 Retrying LTX 2.5 video generation (Attempt ${attempt}/${maxRetries})...`);
        }

        // 0. Clear ComfyUI cache (or perform full model reboot on first run, model switch, retry, or periodic interval)
        const prevWorkflowState = getComfyWorkflowState(this.config.url);
        const canReuseLoadedModels =
          attempt === 1 &&
          prevWorkflowState?.tag === "ltx-2.5" &&
          prevWorkflowState.consecutiveCount < LTX25_FULL_REBOOT_INTERVAL &&
          typeof (this.client as any).freeCache === "function";
        if (canReuseLoadedModels) {
          await (this.client as any).freeCache();
          recordComfyWorkflow(this.config.url, "ltx-2.5", false);
        } else {
          await this.reboot();
          recordComfyWorkflow(this.config.url, "ltx-2.5", true);
        }

        // Determine dimensions based on resolution and aspect ratio (9:16 portrait vs 16:9 landscape)
        const isPortrait = options?.videoType === "micro-drama" || options?.aspect === "9:16" || options?.aspectRatio === "9:16";
        const { width, height } = getLTX25Dimensions(options?.resolution || options?.videoResolution, isPortrait);
        const scaledImage = await scaleImageLanczos(image, width, height);

        // 1. Upload first frame image to ComfyUI
        const firstFrameFilename = `shot_base_${Date.now()}.png`;
        console.log(`📤 Uploading first frame to ComfyUI: ${firstFrameFilename}`);
        await this.client.uploadFile(scaledImage, firstFrameFilename);

        const hasMiddleFrame = Boolean(
          options?.middleFrame &&
          Buffer.isBuffer(options.middleFrame) &&
          options?.lastFrame &&
          Buffer.isBuffer(options.lastFrame)
        );
        const lockToStartFrame = Boolean(
          options?.lockToStartFrame &&
          !hasMiddleFrame &&
          !(options?.lastFrame && Buffer.isBuffer(options.lastFrame))
        );
        const isLimbInsert = /\[MACRO PROP & LIMB INSERT/i.test(prompt);
        const isZeroHumans = !isLimbInsert && /\b0\s+HUMANS\s+IN\s+FRAME\b|\[PROP INSERT MACRO FRAMING\]/i.test(prompt);
        const isWideStaticShot = /\b(?:WS|EWS)\s+framing\b|\b10[0-9]°\s+diagonal\s+field\s+of\s+view\b/i.test(prompt);
        const useStatic3FrameLock = Boolean(
          lockToStartFrame && (options?.hasDialogue === false || isWideStaticShot)
        );

        // 2. Load Workflow (3-frame workflow when middleFrame + lastFrame are provided or when locking a silent static shot across start/mid/end, otherwise 2-frame workflow)
        const workflowPath = path.resolve(
          hasMiddleFrame || useStatic3FrameLock
            ? "comfy/image_to_video_ltx2_5_3frames.json"
            : "comfy/image_to_video_ltx2_5.json"
        );
        const workflow = JSON.parse(await fs.readFile(workflowPath, "utf-8"));

        // Node 251:198: PrimitiveInt (Duration in seconds)
        const durationSeconds = typeof options?.durationSeconds === "number"
          ? Math.round(options.durationSeconds)
          : (typeof options?.duration === "string" || typeof options?.duration === "number"
            ? Math.round(Number(options.duration))
            : 5);
        this.client.setNodeParameter(workflow, "251:198", "value", durationSeconds);

        // 3. Inject Parameters
        // Node 31: LoadImage (First frame image)
        this.client.setNodeParameter(workflow, "31", "image", firstFrameFilename);

        if (hasMiddleFrame) {
          // Node 259: LoadImage (Middle frame image)
          const scaledMidFrame = await scaleImageLanczos(options.middleFrame, width, height);
          const midFrameFilename = `shot_mid_${Date.now()}.png`;
          console.log(`📤 Uploading middle frame to ComfyUI: ${midFrameFilename}`);
          await this.client.uploadFile(scaledMidFrame, midFrameFilename);
          this.client.setNodeParameter(workflow, "259", "image", midFrameFilename);

          // Node 251:262: LTXVAddGuide (Middle frame guide index on a multiple of 8 near total_frames / 2, softer strength 0.45 to prevent midpoint pause/snap)
          const fps = Number(workflow["251:205"]?.inputs?.value) || 24;
          const midFrameIdx = Math.max(8, Math.floor(((durationSeconds * fps) / 2) / 8) * 8);
          const midStrength = typeof options?.middleFrameStrength === "number" ? options.middleFrameStrength : 0.45;
          if (workflow["251:262"]) {
            this.client.setNodeParameter(workflow, "251:262", "frame_idx", midFrameIdx);
            this.client.setNodeParameter(workflow, "251:262", "strength", midStrength);
            console.log(`  🎯 LTX 2.5 3-frame midpoint guide frame_idx set to ${midFrameIdx} (strength=${midStrength}, duration=${durationSeconds}s @ ${fps}fps)`);
          }

          // Node 39: LoadImage (Last frame image)
          const scaledLastFrame = await scaleImageLanczos(options.lastFrame, width, height);
          const lastFrameFilename = `shot_end_${Date.now()}.png`;
          console.log(`📤 Uploading last frame to ComfyUI: ${lastFrameFilename}`);
          await this.client.uploadFile(scaledLastFrame, lastFrameFilename);
          this.client.setNodeParameter(workflow, "39", "image", lastFrameFilename);
        } else if (options?.lastFrame && Buffer.isBuffer(options.lastFrame)) {
          // Node 39: LoadImage (Last frame image)
          const scaledLastFrame = await scaleImageLanczos(options.lastFrame, width, height);
          const lastFrameFilename = `shot_end_${Date.now()}.png`;
          console.log(`📤 Uploading last frame to ComfyUI: ${lastFrameFilename}`);
          await this.client.uploadFile(scaledLastFrame, lastFrameFilename);
          this.client.setNodeParameter(workflow, "39", "image", lastFrameFilename);
        } else if (useStatic3FrameLock) {
          // Stationary static shot using 3-frame workflow: anchor start (251:206), midpoint (251:262), and end (251:204) guides
          // to the start frame image so LTX 2.5 preserves full-room spatial scale without cross-dissolve overlays.
          // For on-screen dialogue in wide shots, use a soft midpoint guide (0.45) so the speaker can articulate speech freely.
          const isDialogueWideShot = options?.hasDialogue !== false && isWideStaticShot;
          this.client.setNodeParameter(workflow, "259", "image", firstFrameFilename);
          this.client.setNodeParameter(workflow, "39", "image", firstFrameFilename);
          const fps = Number(workflow["251:205"]?.inputs?.value) || 24;
          const totalFrames = durationSeconds * fps;
          const midFrameIdx = Math.max(8, Math.floor((totalFrames / 2) / 8) * 8);
          const edgeStrength = isZeroHumans ? 0.95 : isLimbInsert ? 0.9 : isDialogueWideShot ? 0.8 : isWideStaticShot ? 0.9 : 0.85;
          const midStrengthVal = isZeroHumans ? 0.95 : isLimbInsert ? 0.85 : isDialogueWideShot ? 0.45 : isWideStaticShot ? 0.88 : 0.75;
          if (workflow["251:206"]) {
            this.client.setNodeParameter(workflow, "251:206", "strength", edgeStrength);
          }
          if (workflow["251:262"]) {
            this.client.setNodeParameter(workflow, "251:262", "frame_idx", midFrameIdx);
            this.client.setNodeParameter(workflow, "251:262", "strength", midStrengthVal);
          }
          if (workflow["251:204"]) {
            this.client.setNodeParameter(workflow, "251:204", "strength", edgeStrength);
          }
          if (
            (isZeroHumans || isLimbInsert) &&
            totalFrames >= 48 &&
            workflow["251:206"] &&
            workflow["251:262"] &&
            workflow["251:204"]
          ) {
            const extraLockStrength = isZeroHumans ? 0.95 : 0.85;
            const extraIndices: number[] = [];
            for (let f = 24; f <= totalFrames - 16; f += 24) {
              if (Math.abs(f - midFrameIdx) >= 16) {
                extraIndices.push(f);
              }
            }
            const beforeMid = extraIndices.filter(i => i < midFrameIdx);
            const afterMid = extraIndices.filter(i => i > midFrameIdx);
            const vaeRef = workflow["251:262"].inputs?.vae || ["251:229", 0];
            const imgRef = workflow["251:262"].inputs?.image || ["251:261", 0];
            let prevNode = "251:206";
            for (const idx of beforeMid) {
              const nodeId = `251:262_lock_${idx}`;
              workflow[nodeId] = {
                inputs: {
                  frame_idx: idx,
                  strength: extraLockStrength,
                  positive: [prevNode, 0],
                  negative: [prevNode, 1],
                  vae: vaeRef,
                  latent: [prevNode, 2],
                  image: imgRef,
                },
                class_type: "LTXVAddGuide",
                _meta: { title: `LTXVAddGuide (${idx})` },
              };
              prevNode = nodeId;
            }
            workflow["251:262"].inputs.positive = [prevNode, 0];
            workflow["251:262"].inputs.negative = [prevNode, 1];
            workflow["251:262"].inputs.latent = [prevNode, 2];
            prevNode = "251:262";
            for (const idx of afterMid) {
              const nodeId = `251:262_lock_${idx}`;
              workflow[nodeId] = {
                inputs: {
                  frame_idx: idx,
                  strength: extraLockStrength,
                  positive: [prevNode, 0],
                  negative: [prevNode, 1],
                  vae: vaeRef,
                  latent: [prevNode, 2],
                  image: imgRef,
                },
                class_type: "LTXVAddGuide",
                _meta: { title: `LTXVAddGuide (${idx})` },
              };
              prevNode = nodeId;
            }
            workflow["251:204"].inputs.positive = [prevNode, 0];
            workflow["251:204"].inputs.negative = [prevNode, 1];
            workflow["251:204"].inputs.latent = [prevNode, 2];
          }
          console.log(
            `  🔒 Locking LTX 2.5 start, midpoint (frame_idx=${midFrameIdx}), and final frame to start frame: ${firstFrameFilename}`
          );
        } else if (lockToStartFrame) {
          // Dialogue stationary static shot: anchor start (251:206) and end (251:204) guides to the start frame image
          // so the room composition and floor positions stay locked while the middle frames remain free for lip-sync speech.
          this.client.setNodeParameter(workflow, "39", "image", firstFrameFilename);
          if (workflow["251:206"]) {
            this.client.setNodeParameter(workflow, "251:206", "strength", 0.8);
          }
          if (workflow["251:204"]) {
            this.client.setNodeParameter(workflow, "251:204", "strength", 0.8);
          }
          console.log(`  🔒 Locking LTX 2.5 final frame (node 251:204) to start frame: ${firstFrameFilename}`);
        } else {
          // If no last frame provided, bypass node 251:204 (last frame guide)
          if (workflow["251:210"]?.inputs?.video_latent) {
            workflow["251:210"].inputs.video_latent = ["251:206", 2];
          }
          if (workflow["251:200"]?.inputs) {
            workflow["251:200"].inputs.positive = ["251:206", 0];
            workflow["251:200"].inputs.negative = ["251:206", 1];
          }
          if (workflow["251:235"]?.inputs) {
            workflow["251:235"].inputs.positive = ["251:206", 0];
            workflow["251:235"].inputs.negative = ["251:206", 1];
          }
          // Set node 39 to first frame filename to ensure valid image reference if node executes
          this.client.setNodeParameter(workflow, "39", "image", firstFrameFilename);
        }

        // Node 251:252: PrimitiveStringMultiline (Prompt)
        // Strip negated overlay/composite phrases, negated lens-gaze triggers, and negated speech triggers for CFG=1 distilled LTX 2.5
        let effectivePrompt = rewriteNegatedSpeechForCFG1(
          rewriteNegatedLensGazeForCFG1(
            sanitizeZeroHumanPromptForDistilledCFG1(prompt)
          )
        )
          .replace(
            /\s*(?:—|--|-)\s*no\s+split-screen\s+composite,\s*no\s+close-up\s+face\s+overlay,\s*and\s+no\s+cross-dissolve\.?/gi,
            ' with consistent full-room subject proportions throughout.'
          )
          .replace(/\bwithout\s+close-up\s+zoom\s+or\s+overlay\b/gi, 'at consistent full-room proportions');
        if (isWideStaticShot) {
          effectivePrompt = effectivePrompt
            .replace(
              /Jaw,\s*lips,\s*and\s+tongue\s+articulate\s+speech\s+with\s+natural\s+phoneme-by-phoneme\s+cadence,\s+activating\s+cheek,\s*chin,\s+and\s+throat\s+muscles\.?/gi,
              'Full-body figure speaks naturally from her standing position in the room with visible jaw and head movement at full-room scale.'
            )
            .replace(/\bacross\s+facial\s+planes\b/gi, 'across the figure');
        }
        if (lockToStartFrame && !/^Use the provided start image as the first frame/i.test(effectivePrompt.trimStart())) {
          const anchorHeader = useStatic3FrameLock
            ? "Use the provided start image as the first frame, the middle image as the midpoint keyframe, and the provided end image as the final frame anchor.\n\n[INSTRUCTIONS]\nCreate a 16x9 high-fidelity cinematic production video clip."
            : "Use the provided start image as the first frame and the provided end image as the final frame anchor.\n\n[INSTRUCTIONS]\nCreate a 16x9 high-fidelity cinematic production video clip.";
          effectivePrompt = `${anchorHeader}\n\n${effectivePrompt.trimStart()}`;
        }
        this.client.setNodeParameter(workflow, "251:252", "value", effectivePrompt);

        // Node 251:215: PrimitiveInt (Width)
        this.client.setNodeParameter(workflow, "251:215", "value", width);

        // Node 251:216: PrimitiveInt (Height)
        this.client.setNodeParameter(workflow, "251:216", "value", height);

        // Node 251:250: PrimitiveBoolean (Disable internal Comfy prompt enhance since prompt is pre-optimized by LLM)
        if (workflow["251:250"]) {
          this.client.setNodeParameter(workflow, "251:250", "value", false);
        }

        // Node 251:196: RandomNoise (Use fresh random noise_seed on each run unless options.seed is provided)
        if (workflow["251:196"]?.inputs) {
          const noiseSeed =
            typeof options?.seed === "number"
              ? options.seed
              : Math.floor(Math.random() * 900000000000000) + 100000000000000;
          this.client.setNodeParameter(workflow, "251:196", "noise_seed", noiseSeed);
        }

        // Node 251:217: CLIPTextEncode (Ensure anti-subtitle, anti-duplication, anti-split-screen, and anti-phantom-glass terms are present in negative prompt)
        if (workflow["251:217"]?.inputs && typeof workflow["251:217"].inputs.text === "string") {
          let currentNeg: string = workflow["251:217"].inputs.text;
          if (isZeroHumans) {
            currentNeg = `person, people, human, man, woman, character, figure, silhouette, hand, hands, fingers, thumb, palm, knuckles, wrist, arm, forearm, elbow, shoulder, torso, sleeve, coat, trench coat, jacket, clothing, reaching hand, touching desk, touching prop, human shadow, floating pencil, vibrating pencil, moving pencil, rolling pencil, bouncing object, vibrating object, ${currentNeg}`;
          } else if (isLimbInsert && !currentNeg.toLowerCase().includes("extra hand")) {
            currentNeg = `face, head, eyes, hair, portrait, woman's face, man's face, extra hand, extra hands, second hand, third hand, duplicate hand, two left hands, two right hands, full body, torso, person standing, ${currentNeg}`;
          }
          if (
            !isZeroHumans &&
            !isLimbInsert &&
            /\b(?:off-axis\s+eyeline|EYELINE\s+LOCKED\s+3\/4|off-camera\s+(?:left|right))\b/i.test(prompt) &&
            !currentNeg.toLowerCase().includes("looking at camera")
          ) {
            currentNeg = `looking at camera, staring into camera lens, eye contact with viewer, direct camera gaze, fourth wall break, ${currentNeg}`;
          }
          if (!currentNeg.toLowerCase().includes("duplicate character")) {
            currentNeg = `duplicate character, extra person, extra people, third person, background person, person on stairs, figure on staircase, ghost figure, cloned character, split body, afterimage, ${currentNeg}`;
          }
          if (!currentNeg.toLowerCase().includes("close-up face overlay")) {
            currentNeg = `close-up face overlay, superimposed face, giant head, double exposure, cross-dissolve, split screen, picture in picture, inset close-up, giant face overlay, mid-shot cut, sudden zoom, ${currentNeg}`;
          }
          if (
            /\bEMPTY[- ]HAND(?:S|\s+LOCK)\b/i.test(prompt) &&
            !currentNeg.toLowerCase().includes("wine glass in hand")
          ) {
            currentNeg = `wine glass in hand, holding wine glass, drinking wine, sipping from glass, floating glass, glass near mouth, goblet, chalice, ${currentNeg}`;
          }
          if (
            !hasMiddleFrame &&
            !(options?.lastFrame && Buffer.isBuffer(options.lastFrame)) &&
            /\b(?:STANDING PLACE-LOCK|seated stationary)\b/i.test(prompt) &&
            !currentNeg.toLowerCase().includes("stepping forward")
          ) {
            currentNeg = `walking, stepping forward, taking steps, pacing, crossing the room, camera pan, camera dolly, ${currentNeg}`;
          }
          if (!currentNeg.toLowerCase().includes("subtitles")) {
            currentNeg = `subtitles, captions, closed captions, burned-in text, on-screen text, text overlay, lower thirds, dialogue text, typography, letters, words, watermark, logo, ${currentNeg}`;
          }
          this.client.setNodeParameter(workflow, "251:217", "text", currentNeg);
        }

        // Node 251:219: VAEDecodeTiled (Ensure safe temporal tiling to prevent OOM on longer videos)
        if (workflow["251:219"]?.inputs) {
          workflow["251:219"].inputs.tile_size = 512;
          workflow["251:219"].inputs.overlap = 64;
          workflow["251:219"].inputs.temporal_size = 64;
          workflow["251:219"].inputs.temporal_overlap = 8;
        }

        // 4. Queue Prompt
        console.log(`🎬 Queueing video generation (LTX 2.5)...`);
        console.log(`  💬 LTX 2.5 Prompt:\n"${effectivePrompt}"`);
        const promptId = await this.client.queuePrompt(workflow);

        // 5. Wait for Completion (60 minutes default for high-res generation)
        const timeout = options?.timeout || 3600000;
        await this.client.waitForCompletion(promptId, timeout);

        // 6. Get Filename from History
        const history = await this.client.getHistory(promptId);
        const outputs = history?.outputs || {};

        let videoFilename: string | undefined;
        for (const id of Object.keys(outputs).reverse()) {
          const nodeOutput = outputs[id];
          const files = nodeOutput.gifs || nodeOutput.videos || nodeOutput.images;

          if (files && files.length > 0) {
            const videoFile = files.find((f: any) =>
              f.filename.endsWith(".mp4") ||
              f.filename.endsWith(".gif") ||
              f.filename.endsWith(".webm")
            ) || files[0];

            videoFilename = videoFile.filename;
            break;
          }
        }

        if (!videoFilename) {
          console.error("❌ ComfyUI History Outputs:", JSON.stringify(outputs, null, 2));
          throw new Error("No video output found in ComfyUI history for LTX 2.5");
        }

        // 7. Download the video from ComfyUI
        console.log(`📥 Downloading video from ComfyUI: ${videoFilename}`);
        const videoBuffer = await this.client.getFile(videoFilename);

        // 8. Save to local output directory
        const localVideoPath = path.join(this.outputPath, videoFilename);
        await fs.mkdir(this.outputPath, { recursive: true });
        await fs.writeFile(localVideoPath, videoBuffer);

        return localVideoPath;
      } catch (error) {
        lastError = error;
        console.warn(`    ⚠️ LTX 2.5 video generation failed on attempt ${attempt}: ${error instanceof Error ? error.message : error}`);
        if (attempt === maxRetries) {
          recordComfyWorkflow(this.config.url, "unknown", true);
          throw error;
        }
        await new Promise(r => setTimeout(r, 10000));
      }
    }
    throw lastError;
  }

  private async generateLTXVideo(image: Buffer, prompt: string, options?: any): Promise<string> {
    const maxRetries = 2;
    let lastError: any;

    for (let attempt = 1; attempt <= maxRetries; attempt++) {
      try {
        if (attempt > 1) {
          console.log(`  🔄 Retrying video generation (Attempt ${attempt}/${maxRetries})...`);
        }

        // 0. Reboot ComfyUI to clear memory (Mitigate leak)
        await this.reboot();
        recordComfyWorkflow(this.config.url, "ltx-2", true);

        // Pre-scale input image using FFmpeg Lanczos to match LTX target resolution (1280x720)
        const scaledImage = await scaleImageLanczos(image, 1280, 720);

        // 1. Upload the base image to ComfyUI
        const filename = `shot_base_${Date.now()}.png`;
        console.log(`📤 Uploading base image to ComfyUI: ${filename}`);
        await this.client.uploadFile(scaledImage, filename);

        // 2. Load Workflow
        const workflowPath = path.resolve("comfy/image_to_video_ltx2.json");
        const workflow = JSON.parse(await fs.readFile(workflowPath, "utf-8"));

        // 3. Inject Parameters
        // Node 2004: LoadImage (base image)
        this.client.setNodeParameter(workflow, "2004", "image", filename);
        
        // Node 2483: CLIPTextEncode (Positive Prompt)
        this.client.setNodeParameter(workflow, "2483", "text", prompt);
        
        // Node 2612: CLIPTextEncode (Negative Prompt)
        const negativePrompt = options?.negativePrompt || "music, background score, singing, background noise, foley sounds, ugly, blurry, low quality";
        this.client.setNodeParameter(workflow, "2612", "text", negativePrompt);
        
        // Node 4979: PrimitiveInt (number of frames)
        if (options?.frames) {
          this.client.setNodeParameter(workflow, "4979", "value", options.frames);
        }

        // 4. Queue Prompt
        console.log(`🎬 Queueing video generation (LTX 2.3)...`);
        console.log(`  💬 LTX Prompt: "${prompt}"`);
        const promptId = await this.client.queuePrompt(workflow);

        // 5. Wait for Completion (Higher timeout for video)
        const timeout = options?.timeout || 900000; // 15 minutes default
        await this.client.waitForCompletion(promptId, timeout);

        // 6. Get Filename from History
        const history = await this.client.getHistory(promptId);
        const outputs = history?.outputs || {};
        
        let videoFilename: string | undefined;
        // Check nodes in reverse order to find the last saved video
        for (const id of Object.keys(outputs).reverse()) {
          const nodeOutput = outputs[id];
          // Check for common video output keys: "gifs" (VideoHelperSuite), "videos", or "images"
          const files = nodeOutput.gifs || nodeOutput.videos || nodeOutput.images;
          
          if (files && files.length > 0) {
            // Look for the first file that looks like a video or matches our prefix
            const videoFile = files.find((f: any) => 
              f.filename.endsWith(".mp4") || 
              f.filename.endsWith(".gif") || 
              f.filename.endsWith(".webm")
            ) || files[0];
            
            videoFilename = videoFile.filename;
            break;
          }
        }

        if (!videoFilename) {
          console.error("❌ ComfyUI History Outputs:", JSON.stringify(outputs, null, 2));
          throw new Error("No video output found in ComfyUI history");
        }

        // 7. Download the video from ComfyUI
        console.log(`📥 Downloading video from ComfyUI: ${videoFilename}`);
        const videoBuffer = await this.client.getFile(videoFilename);

        // 8. Save to local output directory
        const localVideoPath = path.join(this.outputPath, videoFilename);
        await fs.mkdir(this.outputPath, { recursive: true });
        await fs.writeFile(localVideoPath, videoBuffer);

        return localVideoPath;
      } catch (error) {
        lastError = error;
        console.warn(`    ⚠️ Video generation failed on attempt ${attempt}: ${error instanceof Error ? error.message : error}`);
        if (attempt === maxRetries) {
          throw error;
        }
        // Wait a few seconds before retrying
        await new Promise(r => setTimeout(r, 10000));
      }
    }
    throw lastError;
  }

  /**
   * Upscales a video using ComfyUI RTX Video Super Resolution or RelayVSR (4x).
   *
   * RTX (`comfy/rtx_video_upscale.json`):
   *   Node 1: RTXVideoSuperResolution ("resize_type.scale": scale)
   *   Node 6: LoadVideo ("file": input_filename)
   *   Node 9: SaveVideo ("filename_prefix": "rtx_upscaled_video_ComfyUI")
   *
   * RelayVSR (`comfy/relayvsr_video_upscale_x4.json`, fixed 4x, fps & audio passthrough, <= 15s per pass):
   *   Node 1: LoadVideo ("file": input_filename)
   *   Node 108:6: KSampler (optional "seed")
   *   Node 106: SaveVideo ("filename_prefix": "RelayVSR")
   *
   * Videos longer than 15s passed to RelayVSR are automatically split into balanced frame-exact
   * video-only chunks, upscaled sequentially while keeping model weights resident via `/free`,
   * then stream-copy concatenated with the original untouched audio stream remuxed.
   *
   * @param videoInput Path to the input video file or Buffer containing video data.
   * @param scale The multiplier to scale the video by (defaults to 4 for RelayVSR, 2 for RTX).
   * @param options Optional configuration overrides.
   * @returns Path to the upscaled video file on disk.
   */
  async upscaleVideo(
    videoInput: string | Buffer,
    scale?: number,
    options?: VideoUpscaleOptions
  ): Promise<string> {
    if (!this.outputPath) {
      throw new Error('COMFYUI_OUTPUT_PATH is not configured.');
    }

    const engine: VideoUpscalerEngine = options?.upscaler ?? this.config.videoUpscaler ?? "rtx";
    const resolved = resolveVideoUpscaleConfig({
      videoUpscale: scale ?? (engine === "relayvsr" ? RELAYVSR_SCALE : 2),
      videoUpscaler: engine,
    });
    const effectiveScale = resolved.scale ?? (engine === "relayvsr" ? RELAYVSR_SCALE : 2);

    if (effectiveScale <= 1) {
      if (typeof videoInput === 'string') {
        return videoInput;
      }
      const tmpPath = path.join(this.outputPath, options?.outputFilename || `video_${Date.now()}.mp4`);
      await fs.mkdir(this.outputPath, { recursive: true });
      await fs.writeFile(tmpPath, videoInput);
      return tmpPath;
    }

    if (engine === "relayvsr") {
      let tempSourcePath: string | undefined;
      let tempChunkDir: string | undefined;
      try {
        let sourcePath: string;
        if (typeof videoInput === 'string') {
          sourcePath = videoInput;
        } else {
          const tmpSuffix = `${Date.now()}_${Math.random().toString(36).substring(2, 7)}`;
          tempSourcePath = path.join(os.tmpdir(), `relayvsr_source_${tmpSuffix}.mp4`);
          await fs.writeFile(tempSourcePath, videoInput);
          sourcePath = tempSourcePath;
        }

        const meta = await probeVideoMetadata(sourcePath);
        if (meta && meta.durationSec > RELAYVSR_MAX_DURATION_SEC) {
          const chunks = computeBalancedChunkRanges(
            meta.durationSec,
            meta.nbFrames,
            RELAYVSR_MAX_DURATION_SEC
          );
          console.log(
            `✂️ Video duration (${meta.durationSec.toFixed(2)}s) exceeds RelayVSR ${RELAYVSR_MAX_DURATION_SEC}s limit; splitting into ${chunks.length} balanced chunks...`
          );

          const tmpSuffix = `${Date.now()}_${Math.random().toString(36).substring(2, 7)}`;
          tempChunkDir = path.join(os.tmpdir(), `relayvsr_chunks_${tmpSuffix}`);
          const chunkPaths = await splitVideoIntoChunks(sourcePath, chunks, tempChunkDir);
          const upscaledChunkPaths: string[] = [];

          for (let i = 0; i < chunkPaths.length; i++) {
            console.log(`🔍 Upscaling RelayVSR chunk ${i + 1}/${chunkPaths.length}...`);
            const chunkOutName = `upscaled_chunk_${String(i).padStart(3, "0")}.mp4`;
            const upscaledChunkPath = await this.runSingleUpscalePass(
              chunkPaths[i],
              "relayvsr",
              RELAYVSR_SCALE,
              options,
              tempChunkDir,
              chunkOutName
            );
            upscaledChunkPaths.push(upscaledChunkPath);
          }

          const localVideoPath = path.join(
            this.outputPath,
            options?.outputFilename || `RelayVSR_stitched_${tmpSuffix}.mp4`
          );
          await stitchUpscaledChunks(
            upscaledChunkPaths,
            sourcePath,
            meta.hasAudio,
            localVideoPath,
            tempChunkDir
          );
          return localVideoPath;
        }

        return await this.runSingleUpscalePass(videoInput, "relayvsr", RELAYVSR_SCALE, options);
      } finally {
        if (tempChunkDir) {
          await fs.rm(tempChunkDir, { recursive: true, force: true }).catch(() => {});
        }
        if (tempSourcePath) {
          await fs.unlink(tempSourcePath).catch(() => {});
        }
      }
    }

    return this.runSingleUpscalePass(videoInput, "rtx", effectiveScale, options);
  }

  private async runSingleUpscalePass(
    videoInput: string | Buffer,
    engine: VideoUpscalerEngine,
    scale: number,
    options?: VideoUpscaleOptions,
    outputDirOverride?: string,
    outputFilenameOverride?: string
  ): Promise<string> {
    const maxRetries = 2;
    let lastError: any;

    for (let attempt = 1; attempt <= maxRetries; attempt++) {
      try {
        if (attempt > 1) {
          console.log(`  🔄 Retrying ComfyUI video upscaling (Attempt ${attempt}/${maxRetries})...`);
        }

        // 0. Clear ComfyUI memory (keep RelayVSR weights resident across consecutive runs/chunks up to interval)
        if (engine === "relayvsr") {
          const prevWorkflowState = getComfyWorkflowState(this.config.url);
          const canReuseLoadedModels =
            attempt === 1 &&
            prevWorkflowState?.tag === "relayvsr-upscale" &&
            prevWorkflowState.consecutiveCount < RELAYVSR_FULL_REBOOT_INTERVAL &&
            typeof (this.client as any).freeCache === "function";
          if (canReuseLoadedModels) {
            await (this.client as any).freeCache();
            recordComfyWorkflow(this.config.url, "relayvsr-upscale", false);
          } else {
            await this.reboot();
            recordComfyWorkflow(this.config.url, "relayvsr-upscale", true);
          }
        } else {
          await this.reboot();
          recordComfyWorkflow(this.config.url, "rtx-upscale", true);
        }

        let videoBuffer: Buffer;
        let ext = '.mp4';
        if (typeof videoInput === 'string') {
          videoBuffer = await fs.readFile(videoInput);
          ext = path.extname(videoInput) || '.mp4';
        } else {
          videoBuffer = videoInput;
        }

        const tmpSuffix = `${Date.now()}_${Math.random().toString(36).substring(2, 7)}`;
        const inputFilename = `upscale_video_input_${tmpSuffix}${ext}`;

        // 1. Upload input video to ComfyUI
        console.log(`📤 Uploading video to ComfyUI for upscaling: ${inputFilename}`);
        await this.client.uploadFile(videoBuffer, inputFilename);

        // 2. Load Workflow
        const defaultWorkflow =
          engine === "relayvsr"
            ? 'comfy/relayvsr_video_upscale_x4.json'
            : 'comfy/rtx_video_upscale.json';
        const workflowPath = options?.workflowPath || path.resolve(defaultWorkflow);
        const workflow = JSON.parse(await fs.readFile(workflowPath, 'utf-8'));

        // 3. Inject Parameters
        if (engine === "relayvsr") {
          // Node 1: LoadVideo
          this.client.setNodeParameter(workflow, '1', 'file', inputFilename);

          // Node 108:6: KSampler (optional deterministic seed override)
          if (typeof options?.seed === 'number' && workflow['108:6']) {
            this.client.setNodeParameter(workflow, '108:6', 'seed', options.seed);
          }

          console.log(`🔍 Upscaling video with ComfyUI RelayVSR (4x)...`);
        } else {
          // Node 1: RTXVideoSuperResolution
          this.client.setNodeParameter(workflow, '1', 'resize_type.scale', scale);

          // Node 6: LoadVideo
          this.client.setNodeParameter(workflow, '6', 'file', inputFilename);

          console.log(`🔍 Upscaling video with ComfyUI RTX Video Super Resolution (${scale}x)...`);
        }

        // 4. Queue Prompt
        const promptId = await this.client.queuePrompt(workflow);

        // 5. Wait for Completion (30 minutes default for video upscaling)
        const timeout = options?.timeout || 1800000;
        await this.client.waitForCompletion(promptId, timeout);

        // 6. Get Filename from History
        const history = await this.client.getHistory(promptId);
        const outputs = history?.outputs || {};

        let videoFilename: string | undefined;
        let videoSubfolder: string | undefined;
        let videoType: string | undefined;
        for (const id of Object.keys(outputs).reverse()) {
          const nodeOutput = outputs[id];
          const files = nodeOutput.gifs || nodeOutput.videos || nodeOutput.images;

          if (files && files.length > 0) {
            const videoFile = files.find((f: any) =>
              f.filename.endsWith('.mp4') ||
              f.filename.endsWith('.gif') ||
              f.filename.endsWith('.webm')
            ) || files[0];

            videoFilename = videoFile.filename;
            videoSubfolder = videoFile.subfolder;
            videoType = videoFile.type;
            break;
          }
        }

        if (!videoFilename) {
          console.error('❌ ComfyUI History Outputs:', JSON.stringify(outputs, null, 2));
          throw new Error(
            engine === "relayvsr"
              ? 'No video output found in ComfyUI history for RelayVSR video upscale'
              : 'No video output found in ComfyUI history for RTX video upscale'
          );
        }

        // 7. Download upscaled video (preserve subfolder/type when present)
        console.log(`📥 Downloading upscaled video from ComfyUI: ${videoFilename}`);
        const upscaledBuffer =
          videoSubfolder || (videoType && videoType !== 'output')
            ? await this.client.getFile(videoFilename, videoSubfolder || '', videoType || 'output')
            : await this.client.getFile(videoFilename);

        // 8. Save to local output directory
        const targetDir = outputDirOverride || this.outputPath;
        const targetFilename = outputFilenameOverride || options?.outputFilename || path.basename(videoFilename);
        const localVideoPath = path.join(targetDir, targetFilename);
        await fs.mkdir(targetDir, { recursive: true });
        await fs.writeFile(localVideoPath, upscaledBuffer);

        return localVideoPath;
      } catch (error) {
        lastError = error;
        console.warn(`    ⚠️ ComfyUI video upscaling failed on attempt ${attempt}: ${error instanceof Error ? error.message : error}`);
        if (attempt === maxRetries) {
          if (engine === "relayvsr") {
            recordComfyWorkflow(this.config.url, "unknown", true);
          }
          throw error;
        }
        await new Promise(r => setTimeout(r, 10000));
      }
    }
    throw lastError;
  }

  async reboot(): Promise<void> {
    await this.client.reboot();
  }

  async close(): Promise<void> {
    await this.client.close();
  }
}
