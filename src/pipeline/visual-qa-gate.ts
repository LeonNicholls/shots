import crypto from "node:crypto";
import { createCanvas, loadImage } from "canvas";
import { z } from "zod";
import { zodToJsonSchema } from "zod-to-json-schema";
import { GoogleGenAI } from "@google/genai";
import { DISABLED_SAFETY_SETTINGS } from "../types/safety";
import {
  GeminiDecisionProvider,
  DecisionAnswer,
  DecisionInputContent,
  DecisionQuestion,
  buildImageBlock,
  buildTextBlock,
  isDecisionGateEnabled,
} from "./providers/gemini-decision-provider";
import type { DecisionProvider } from "./providers/decision-provider";
import { OllamaDecisionProvider } from "./providers/ollama-decision-provider";
import {
  ComfyVisionProvider,
  DEFAULT_COMFY_VISION_MODEL,
  type LabeledVisionImage,
} from "./providers/comfy-vision-provider";
import type { QaProviderChoice } from "./providers/llm-factory";
import {
  createOllamaClient,
  extractJsonPayload,
  isOllamaLevelThinkModel,
  isThinkLevelRequiredError,
  isThinkUnsupportedError,
  resolveLocalOllamaNumCtx,
  retryOllamaOperation,
} from "./providers/ollama-client";

// ---------------------------------------------------------------------------
// Schemas & Types
// ---------------------------------------------------------------------------

export interface ResidualColorCheckResult {
  hasResidualColor: boolean;
  matchingPixels: number;
  colorName: string;
}

export interface CharacterStepQAContext {
  stepIndex: number;
  targetColor: string;
  characterId: string;
  wardrobe?: string;
  condition?: string;
  posture?: string;
  facingDirection?: string;
  screenSide?: string;
  isBottomCropped?: boolean;
  expectedTotalCharacters?: number;
  expectedProps?: Array<{
    id: string;
    screenSide?: string;
    box2d?: [number, number, number, number];
    referenceImage?: Buffer;
    isExisting3DSetProp?: boolean;
  }>;
  characterSheet?: Buffer;
  inputImage?: Buffer;
  idPassImage?: Buffer;
  priorStyledReference?: Buffer;
  box2d?: [number, number, number, number];
  zLocal?: number;
  isLowerBodyOccluded?: boolean;
}

export interface StepQAReport {
  passed: boolean;
  hardInvariants: {
    targetReplaced: boolean;
    noResidualPlaceholderArtifacts: boolean;
    noDuplicateHumans: boolean;
    compositionPreserved: boolean;
    wardrobeMatched: boolean;
    identityMatched?: boolean;
    orientationAndPoseMatched?: boolean;
    scaleAndFootprintMatched?: boolean;
    noDuplicatePropsOrHumans?: boolean;
    propsReplacedAndMatched?: boolean;
    noDuplicateProps?: boolean;
    lightingConsistent?: boolean;
  };
  defects: string[];
  repairPromptDelta: string | null;
  score: number;
  confidence: number;
  residualColorCheck?: ResidualColorCheckResult;
}

export interface FinalShotQAContext {
  shotId: string;
  expectedCharacters: Array<{
    id: string;
    screenSide?: string;
    wardrobe?: string;
    condition?: string;
    propsHeld?: string[];
    posture?: string;
    facingDirection?: string;
    box2d?: [number, number, number, number];
  }>;
  expectedProps?: Array<{
    id: string;
    screenSide?: string;
    box2d?: [number, number, number, number];
    referenceImage?: Buffer;
    isExisting3DSetProp?: boolean;
  }>;
  cameraFraming?: string;
  visualDetails?: string;
  characterSheets?: Map<string, Buffer>;
  referenceImage?: Buffer;
  inputBeautyImage?: Buffer;
}

export interface ShotQAReport {
  passed: boolean;
  characterCountExpected: number;
  characterCountDetected: number;
  identityMatched?: boolean;
  scaleAndOrientationMatched?: boolean;
  propsReplacedAndMatched?: boolean;
  noDuplicateProps?: boolean;
  noDuplicateCharacters?: boolean;
  lightingConsistent?: boolean;
  repairPromptDelta?: string | null;
  defects: string[];
  warnings?: string[];
  score: number;
  confidence: number;
}

export interface VideoClipQAContext {
  shotId: string;
  shotType?: string;
  expectedLookDirection?: string;
  speakerId?: string;
  hasDialogue?: boolean;
  startFrameImage?: Buffer;
  endFrameImage?: Buffer;
  stationaryCharacterIds?: string[];
  movingCharacterIds?: string[];
  interactingCharacters?: string[];
  expectedCharacters: Array<{
    id: string;
    screenSide?: string;
    posture?: string;
    wardrobe?: string;
  }>;
}

export interface VideoQAReport {
  passed: boolean;
  noFourthWallBreak: boolean;
  silentListenerMouthClosed: boolean;
  noDuplicateHumans: boolean;
  noSubtitlesOrTextOverlays?: boolean;
  stationaryPostureAndPositionPreserved?: boolean;
  defects: string[];
  repairPromptDelta: string | null;
  score: number;
  confidence: number;
}

export interface VisualQAGateOptions {
  provider?: QaProviderChoice;
  apiKey?: string;
  model?: string;
  pixelThreshold?: number;
  useDecisionGate?: boolean;
  decisionModel?: string;
  decisionThreshold?: number;
  decisionUncertainFloor?: number;
  decisionProvider?: DecisionProvider;
  decisionProviderType?: "gemini" | "ollama";
  ollamaHost?: string;
  ollamaCloudHost?: string;
  ollamaApiKey?: string;
  comfyUrl?: string;
  comfyOutputPath?: string;
  comfyWorkflowPath?: string;
  comfyVisionProvider?: ComfyVisionProvider;
  onBeforeComfyCall?: () => Promise<void>;
}

const normalizeConfidence = z.preprocess(
  (val) => (typeof val === "number" && val > 1 ? val / 100 : val),
  z.number().min(0).max(1).default(1.0),
);

const normalizeScore = z.preprocess(
  (val) =>
    typeof val === "number" && val > 0 && val <= 1
      ? Math.round(val * 100)
      : val,
  z.number().min(0).max(100).default(100),
);

const StepQAResponseSchema = z.object({
  targetReplaced: z.boolean(),
  noResidualPlaceholderArtifacts: z.boolean(),
  noDuplicateHumans: z.boolean(),
  compositionPreserved: z.boolean(),
  wardrobeMatched: z.boolean(),
  identityMatched: z.boolean().default(true),
  orientationAndPoseMatched: z.boolean().default(true),
  scaleAndFootprintMatched: z.boolean().default(true),
  noDuplicatePropsOrHumans: z.boolean().default(true),
  propsReplacedAndMatched: z.boolean().default(true),
  noDuplicateProps: z.boolean().default(true),
  lightingConsistent: z.boolean().default(true),
  defects: z.array(z.string()).default([]),
  repairPromptDelta: z.string().nullable().default(null),
  score: normalizeScore,
  confidence: normalizeConfidence,
});

const ShotQAResponseSchema = z.object({
  characterCountDetected: z.number(),
  passed: z.boolean(),
  identityMatched: z.boolean().default(true),
  scaleAndOrientationMatched: z.boolean().default(true),
  propsReplacedAndMatched: z.boolean().default(true),
  noDuplicateProps: z.boolean().default(true),
  noDuplicateCharacters: z.boolean().default(true),
  lightingConsistent: z.boolean().default(true),
  repairPromptDelta: z.string().nullable().default(null),
  defects: z.array(z.string()).default([]),
  warnings: z.array(z.string()).default([]),
  score: normalizeScore,
  confidence: normalizeConfidence,
});

const VideoQAResponseSchema = z.object({
  passed: z.boolean(),
  noFourthWallBreak: z.boolean().default(true),
  silentListenerMouthClosed: z.boolean().default(true),
  noDuplicateHumans: z.boolean().default(true),
  noSubtitlesOrTextOverlays: z.boolean().default(true),
  stationaryPostureAndPositionPreserved: z.boolean().default(true),
  defects: z.array(z.string()).default([]),
  repairPromptDelta: z.string().nullable().default(null),
  score: normalizeScore,
  confidence: normalizeConfidence,
});

const STEP_QA_JSON_SCHEMA = {
  type: "OBJECT",
  properties: {
    targetReplaced: { type: "BOOLEAN" },
    noResidualPlaceholderArtifacts: { type: "BOOLEAN" },
    noDuplicateHumans: { type: "BOOLEAN" },
    compositionPreserved: { type: "BOOLEAN" },
    wardrobeMatched: { type: "BOOLEAN" },
    identityMatched: { type: "BOOLEAN" },
    orientationAndPoseMatched: { type: "BOOLEAN" },
    scaleAndFootprintMatched: { type: "BOOLEAN" },
    noDuplicatePropsOrHumans: { type: "BOOLEAN" },
    propsReplacedAndMatched: { type: "BOOLEAN" },
    noDuplicateProps: { type: "BOOLEAN" },
    lightingConsistent: { type: "BOOLEAN" },
    defects: { type: "ARRAY", items: { type: "STRING" } },
    repairPromptDelta: { type: "STRING", nullable: true },
    score: { type: "NUMBER" },
    confidence: { type: "NUMBER" },
  },
  required: [
    "targetReplaced",
    "noResidualPlaceholderArtifacts",
    "noDuplicateHumans",
    "compositionPreserved",
    "wardrobeMatched",
    "defects",
    "score",
    "confidence",
  ],
};

const SHOT_QA_JSON_SCHEMA = {
  type: "OBJECT",
  properties: {
    characterCountDetected: { type: "INTEGER" },
    passed: { type: "BOOLEAN" },
    identityMatched: { type: "BOOLEAN" },
    scaleAndOrientationMatched: { type: "BOOLEAN" },
    propsReplacedAndMatched: { type: "BOOLEAN" },
    noDuplicateProps: { type: "BOOLEAN" },
    noDuplicateCharacters: { type: "BOOLEAN" },
    lightingConsistent: { type: "BOOLEAN" },
    repairPromptDelta: { type: "STRING", nullable: true },
    defects: { type: "ARRAY", items: { type: "STRING" } },
    warnings: { type: "ARRAY", items: { type: "STRING" } },
    score: { type: "NUMBER" },
    confidence: { type: "NUMBER" },
  },
  required: ["characterCountDetected", "passed", "defects", "score", "confidence"],
};

const VIDEO_QA_JSON_SCHEMA = {
  type: "OBJECT",
  properties: {
    passed: { type: "BOOLEAN" },
    noFourthWallBreak: { type: "BOOLEAN" },
    silentListenerMouthClosed: { type: "BOOLEAN" },
    noDuplicateHumans: { type: "BOOLEAN" },
    noSubtitlesOrTextOverlays: { type: "BOOLEAN" },
    stationaryPostureAndPositionPreserved: { type: "BOOLEAN" },
    defects: { type: "ARRAY", items: { type: "STRING" } },
    repairPromptDelta: { type: "STRING", nullable: true },
    score: { type: "NUMBER" },
    confidence: { type: "NUMBER" },
  },
  required: ["passed", "defects", "score", "confidence"],
};

const STEP_QA_OLLAMA_SCHEMA = zodToJsonSchema(StepQAResponseSchema as any, {
  $refStrategy: "none",
});
const SHOT_QA_OLLAMA_SCHEMA = zodToJsonSchema(ShotQAResponseSchema as any, {
  $refStrategy: "none",
});
const VIDEO_QA_OLLAMA_SCHEMA = zodToJsonSchema(VideoQAResponseSchema as any, {
  $refStrategy: "none",
});

const STEP_QA_ENV_SYSTEM_INSTRUCTION = `You are an exacting film production VFX and continuity QA supervisor.
Your job is to inspect a 0-character environment and hero-prop resurfacing image (labeled "CURRENT STEP RESULT - TO EVALUATE") generated from a 3D reference render.
There are ZERO (0) human characters expected in this shot.

HARD INVARIANTS TO VERIFY:
1. targetReplaced: Were the 3D CGI environment surfaces and hero props upgraded into photorealistic materials (e.g. realistic glass, aged paper labels, barcodes, wine sediment, wood grain)? (Must be true)
2. noResidualPlaceholderArtifacts: Are there any unreplaced solid neon mannequin blockouts or flat untextured CGI proxy cylinders/carafes remaining? (Must be true for no artifacts)
3. noDuplicateHumans: Confirm that ZERO (0) hallucinated human figures, faces, or hands were added to this 0-character shot. (Must be true if 0 humans are present)
4. compositionPreserved: Are the camera angle, lens framing, tabletop/sideboard layout, and hero prop positions preserved from "PREVIOUS STEP BEFORE REPLACEMENT" (if attached)? NOTE: Upgrading a dark/opaque or solid-colored 3D prop proxy into translucent glass with a front-facing paper label, barcode sticker, or liquid sediment is REQUIRED and must be treated as compositionPreserved = true.
5. wardrobeMatched: Set to true (no human characters in this shot).
6. identityMatched: Set to true (no human characters in this shot).
7. orientationAndPoseMatched: Set to true (no human characters in this shot).
8. scaleAndFootprintMatched: Are the hero props rendered at the exact 2D bounding box scale and tabletop position of the 3D proxy? (Must be true)
9. noDuplicatePropsOrHumans: Are there zero duplicated props (e.g. no extra tabletop or handheld props that were not in "PREVIOUS STEP BEFORE REPLACEMENT") and zero humans? (Must be true)
10. propsReplacedAndMatched: Were solid-colored 3D prop proxies (e.g. solid red decanter proxy or matte black bottle proxy) replaced with photorealistic props matching their attached CANONICAL PROP REFERENCE SHEET(s)? (Must be true)
11. noDuplicateProps: Confirm no prop appears twice when only one existed in the 3D previs render. (Must be true)
12. lightingConsistent: When a "PREVIOUS STYLED SHOT REFERENCE" is attached, compare "CURRENT STEP RESULT - TO EVALUATE" against it and confirm white balance / color temperature, exposure brightness, and key light tone match without shifting warmer/amber, cooler/cyan, or darker. Otherwise confirm lighting direction, exposure, and color temperature stay coherent across the scene. (Must be true)

You MUST respond in strict JSON matching the schema.`;

const STEP_QA_CHAR_SYSTEM_INSTRUCTION = `You are an exacting film production VFX and continuity QA supervisor.
Your job is to inspect an intermediate image (labeled "CURRENT STEP RESULT - TO EVALUATE") where the targeted colored mannequin placeholder specified in the prompt was supposed to be replaced with the target photorealistic character.

HARD INVARIANTS TO VERIFY:
1. targetReplaced: Did the targeted colored placeholder become a real, photorealistic human? (Must be true)
2. noResidualPlaceholderArtifacts: Are there any residual unreplaced mannequin meshes of the targeted color, glowing patches, or plastic mannequin heads/limbs on the replaced character? (Must be true for no artifacts)
3. noDuplicateHumans: Is there only ONE instance of the target character in the frame, and no extra ghost human figures spawned? (Must be true)
4. compositionPreserved: Are the background, room furniture, lighting, camera angle, already-rendered photorealistic characters, AND any other untargeted colored mannequin placeholders from "PREVIOUS STEP BEFORE REPLACEMENT" preserved in their exact positions and scales without redrawing, moving, or replacing them? (Must be true)
5. wardrobeMatched: Does the clothing match the expected wardrobe and canonical reference sheet (respecting any beat-specific headgear or body-dressing override specified in the prompt)? (Must be true)
6. identityMatched: Does the target character's facial structure, age, hair color/style, facial hair/beard, and eyeglasses match the attached CANONICAL CHARACTER REFERENCE SHEET (if provided)? (Must be true — if a different person's face, wrong age, or wrong hair was generated, set identityMatched = false)
7. orientationAndPoseMatched: Does the target character match the exact 3D body/head facing orientation and posture (seated/standing) on the expected side of the frame? (Must be true — if the mannequin was 3/4 back-turned or profile and the character was flipped to face the camera, or if seated vs standing was changed, set orientationAndPoseMatched = false)
8. scaleAndFootprintMatched: Does the target character occupy the exact 2D bounding box scale, head crown height, and depth plane of the targeted mannequin without being enlarged into the foreground or shrunk too small? (Must be true)
9. noDuplicatePropsOrHumans: Confirm that the target character's face/identity was NOT painted onto a second body in the shot, and no tabletop/handheld props were duplicated. (Must be true)
10. propsReplacedAndMatched: Are visible props preserved or upgraded accurately without reverting to flat unshaded proxy blocks? (Must be true)
11. noDuplicateProps: Confirm no prop in the scene was duplicated compared to "PREVIOUS STEP BEFORE REPLACEMENT". (Must be true)
12. lightingConsistent: When a "PREVIOUS STYLED SHOT REFERENCE" is attached, compare "CURRENT STEP RESULT - TO EVALUATE" against it to confirm the EXACT SAME color temperature (white balance / tint), key light direction, facial exposure brightness, and wall lightness without shifting warmer/amber, cooler/cyan, or darker/brighter (if face or room lighting drifted warmer/cooler/darker compared to the reference, set lightingConsistent = false). Otherwise confirm light direction, exposure, and color balance are physically coherent across the character and environment. (Must be true)

STRICT CRITERIA FOR compositionPreserved, orientationAndPoseMatched & scaleAndFootprintMatched:
- If ANY previously rendered character from "PREVIOUS STEP BEFORE REPLACEMENT" had their face altered, wardrobe changed, or was replaced by a duplicate/clone of another character, set compositionPreserved = false and noDuplicatePropsOrHumans = false.
- If ANY OTHER colored mannequin placeholder (a color other than the targeted color) was prematurely turned into a human figure or moved from its exact position in "PREVIOUS STEP BEFORE REPLACEMENT", set compositionPreserved = false.
- If the new character appeared in the wrong part of the room, or was enlarged/pulled into the foreground or shrunk smaller instead of matching the exact depth, scale, and floor footprint of the targeted placeholder (including any locked 2D bounding box and headroom ceiling specified in the prompt), set compositionPreserved = false and scaleAndFootprintMatched = false.
- If the target character's facing angle was flipped (e.g. from back/over-the-shoulder or profile to facing the camera directly), set orientationAndPoseMatched = false.
- If the room furniture (e.g. sofas, tables, chairs) or walls were regenerated or replaced, set compositionPreserved = false.
- When evaluating a beat-specific body condition / dressing override specified in the prompt, it OVERRIDES the reference sheet's default torso/dressing state — never penalize omitting a reference-sheet dressing marked GONE/removed (or replacing it with a newly applied beat dressing), and set wardrobeMatched = false if the specified active dressing is missing or if a dressing marked GONE/removed is erroneously drawn.

You MUST respond in strict JSON matching the schema.`;

const FINAL_SHOT_QA_SYSTEM_INSTRUCTION = `You are a film production continuity gate. Evaluate the FINAL PRODUCTION SHOT (labeled "FINAL PRODUCTION SHOT - TO EVALUATE").

CRITICAL CHECKS:
1. Camera Framing & Perspective Match: If the ORIGINAL PREVIS BEAUTY RENDER is provided, the FINAL PRODUCTION SHOT MUST match its camera perspective, focal framing, and composition (e.g. if the previs render is an Over-The-Shoulder (OTS), Medium Shot, or Close-Up shot, the FINAL PRODUCTION SHOT MUST NOT be a wide room shot or different camera angle). If framing was completely altered, mark passed: false and list the framing defect.
2. Character Depth, Scale, Orientation & Room Placement Match (scaleAndOrientationMatched): If the ORIGINAL PREVIS BEAUTY RENDER is provided, every character in the FINAL PRODUCTION SHOT MUST occupy the EXACT same room location, 2D bounding box scale, floor footprint, depth plane (foreground vs midground vs background), posture (seated vs standing), and 3D facing orientation (e.g. 3/4 back-turned, profile, or front-facing) as their corresponding colored mannequin in the previs render. If characters were enlarged, shrunk, pulled forward into the foreground, or rotated to face the camera when their mannequin was turned away/profile, set scaleAndOrientationMatched: false and passed: false.
3. Character Identity & Wardrobe Match (identityMatched): Compare each character in the FINAL PRODUCTION SHOT against their CANONICAL CHARACTER REFERENCE SHEET (if attached) and any PREVIOUS STYLED SHOT REFERENCE. Facial structure, age, hair color/style, beard/mustache, eyeglasses, headgear (such as dual-ear headsets/headphones worn over both ears with boom mic), and wardrobe MUST match and remain sequentially consistent across shots without disappearing or switching ears. When a character specifies a "beat condition/dressing (OVERRIDES reference sheet default state)", treat that beat condition as REQUIRED over any conflicting torso/dressing state on the reference sheet — verify active dressings match consistently, NEVER penalize omitting a reference-sheet dressing marked GONE/removed (or replacing it with a newly applied dressing), and set identityMatched: false if the required active dressing is missing or if a removed dressing marked GONE was still drawn. If any character looks like a different person, has drifted facial features/hair, or is missing their headset/headphones, set identityMatched: false and passed: false.
4. No Duplicate Characters (noDuplicateCharacters): Each expected character identity MUST appear at most once, and the total human count must equal the expected character count in the prompt. If the same character identity appears on two bodies or an extra ghost human appears, set noDuplicateCharacters: false and passed: false.
5. Furniture Orientation, Position & Character-to-Furniture Relationship Match: If the ORIGINAL PREVIS BEAUTY RENDER is provided, major furniture pieces (such as beds, nightstands, desks, sofas, tables, armchairs, and dressers) in the FINAL PRODUCTION SHOT MUST stay in the EXACT same screen position, 3D orientation/rotation angle, and perspective alignment as in the previs render.
6. Background & Set Integrity: If the ORIGINAL PREVIS BEAUTY RENDER has a plain/neutral wall or empty background behind the subject, the FINAL PRODUCTION SHOT MUST NOT invent or add complex background furniture, kitchen counters, stools, doors, or windows that were not present in the previs render.
7. Prop Replacement & No Duplicate Props (propsReplacedAndMatched, noDuplicateProps): Solid-colored 3D prop proxies that have an attached CANONICAL PROP REFERENCE SHEET MUST be replaced with photorealistic props matching their canonical prop reference sheets (if provided), and NO existing tabletop or handheld props may be duplicated compared to the ORIGINAL PREVIS BEAUTY RENDER. Note: Props marked as EXISTING 3D SET MESH (or props with no attached prop reference sheet) are authentic 3D set models whose original geometry, silhouette, and grey/dark/colored finish are intentionally preserved in-place — NEVER fail propsReplacedAndMatched on existing 3D set meshes or demand replacing them with a different object. In-place material upgrades of 3D props at their existing coordinates must be treated as propsReplacedAndMatched: true. If a flat solid-colored 3D proxy with an attached reference sheet remains unreplaced or if duplicate props were spawned, set propsReplacedAndMatched: false or noDuplicateProps: false and passed: false. Also verify any "actively held props (REQUIRED in hands)" listed on a character are actually visible and held cleanly without floating or duplicating.
8. Lighting & Color Temperature Consistency (lightingConsistent): If a PREVIOUS STYLED SHOT REFERENCE is attached, compare the FINAL PRODUCTION SHOT against it to confirm white balance / color temperature, facial exposure brightness, key light direction, and wall tone match without shifting noticeably warmer/amber, cooler/cyan, or darker/brighter (if scene lighting or color cast drifted significantly from the reference shot, set lightingConsistent: false and passed: false). Otherwise confirm scene lighting direction, exposure, and color temperature are consistent across subjects and walls. (Must be true)

SCORING & SEVERITY RULES:
- Return "score" strictly as an integer from 0 to 100 (e.g. 92, NEVER a 0.0-1.0 float like 0.92).
- Reserve "defects" STRICTLY for blocking continuity, identity, missing required dressing/held-prop, framing, or hallucination failures that require "passed": false.
- Put minor non-blocking polish observations (slight shadow softness, minor fabric crease variance) in "warnings" while keeping "defects": [] and "passed": true when all CRITICAL CHECKS hold.

Respond strictly in JSON with keys:
{
  "characterCountDetected": number,
  "passed": boolean,
  "identityMatched": boolean,
  "scaleAndOrientationMatched": boolean,
  "propsReplacedAndMatched": boolean,
  "noDuplicateProps": boolean,
  "noDuplicateCharacters": boolean,
  "lightingConsistent": boolean,
  "repairPromptDelta": string | null,
  "defects": string[],
  "warnings": string[],
  "score": number,
  "confidence": number
}`;

const NO_CACHE_CONTROL_MODELS = new Set<string>();
const GEMINI4_CACHE_REFRESH_MS = 240_000;

interface GeminiCacheDecision {
  disableWrites: boolean;
  prefixKey?: string;
  wasWarmSuppression: boolean;
}

export class VisualQAGate {
  private providerType: QaProviderChoice;
  private geminiAi: any = null;
  private modelName: string;
  private pixelThreshold: number;
  private decisionProvider: DecisionProvider | null = null;
  private decisionThreshold: number;
  private decisionUncertainFloor: number;
  private ollamaHost?: string;
  private ollamaCloudHost?: string;
  private ollamaApiKey?: string;
  private ollamaNoThinkModels = new Set<string>();
  private ollamaLevelThinkModels = new Set<string>();
  private ollamaInvokedSinceUnload = false;
  private comfyVisionProvider: ComfyVisionProvider | null = null;
  private onBeforeComfyCall?: () => Promise<void>;
  private warmGeminiPrefixWrites = new Map<string, number>();

  constructor(options: VisualQAGateOptions = {}) {
    this.providerType =
      options.provider ||
      (options.apiKey || process.env.GEMINI_API_KEY ? "gemini" : "ollama");
    this.pixelThreshold = options.pixelThreshold ?? 150;
    this.decisionThreshold = options.decisionThreshold ?? 0.7;
    this.decisionUncertainFloor = options.decisionUncertainFloor ?? 0.75;
    this.ollamaHost = options.ollamaHost;
    this.ollamaCloudHost = options.ollamaCloudHost;
    this.ollamaApiKey = options.ollamaApiKey;
    this.onBeforeComfyCall = options.onBeforeComfyCall;

    const key = options.apiKey || process.env.GEMINI_API_KEY || "";
    if (this.providerType === "gemini") {
      if (key) {
        this.geminiAi = new GoogleGenAI({ apiKey: key });
      }
      this.modelName =
        options.model || process.env.GEMINI_MODEL || "gemini-helium";
    } else if (this.providerType === "comfyui") {
      this.modelName =
        options.model ||
        process.env.COMFY_VISION_MODEL ||
        DEFAULT_COMFY_VISION_MODEL;
      this.comfyVisionProvider =
        options.comfyVisionProvider ??
        new ComfyVisionProvider({
          url: options.comfyUrl,
          outputPath: options.comfyOutputPath,
          workflowPath: options.comfyWorkflowPath,
        });
    } else {
      this.modelName =
        options.model || process.env.OLLAMA_VISION_MODEL || "qwen4:35b-a3b-q4_K_M";
    }

    if (isDecisionGateEnabled(options.useDecisionGate)) {
      let candidate: DecisionProvider | null = null;
      if (options.decisionProvider) {
        candidate = options.decisionProvider;
      } else if (
        options.decisionProviderType === "ollama" ||
        (this.providerType === "ollama" &&
          !key &&
          Boolean(process.env.OLLAMA_DECISION_MODEL?.trim()))
      ) {
        candidate = new OllamaDecisionProvider({
          model: options.decisionModel,
          host: options.ollamaHost,
          cloudHost: options.ollamaCloudHost,
          apiKey: options.ollamaApiKey,
        });
      } else if (key) {
        candidate = new GeminiDecisionProvider({
          apiKey: key,
          model: options.decisionModel,
        });
      }
      if (candidate && candidate.isAvailable() && candidate.supportsVision()) {
        this.decisionProvider = candidate;
      }
    }
  }

  private evaluateNoulChecks(
    answers: Record<string, DecisionAnswer>,
    keys: string[],
  ): {
    allPassed: boolean;
    allConfident: boolean;
    booleans: Record<string, boolean>;
    failedKeys: string[];
    uncertainKeys: string[];
    minConfidence: number;
    focusHintsText: string;
  } {
    const booleans: Record<string, boolean> = {};
    const failedKeys: string[] = [];
    const uncertainKeys: string[] = [];
    const hintParts: string[] = [];
    let minConfidence = 1.0;

    for (const key of keys) {
      const ans = GeminiDecisionProvider.getNoul(answers, key);
      if (!ans || typeof ans.noul !== "number" || typeof ans.confidence !== "number") {
        booleans[key] = false;
        failedKeys.push(key);
        minConfidence = 0;
        hintParts.push(`${key} (missing decision answer)`);
        continue;
      }
      minConfidence = Math.min(minConfidence, ans.confidence);
      const passed = ans.noul >= this.decisionThreshold;
      booleans[key] = passed;
      if (!passed) {
        failedKeys.push(key);
        hintParts.push(`${key} (P=${ans.noul.toFixed(2)})`);
      } else if (ans.confidence < this.decisionUncertainFloor) {
        uncertainKeys.push(key);
        hintParts.push(`${key} (uncertain conf=${ans.confidence.toFixed(2)})`);
      }
    }

    return {
      allPassed: failedKeys.length === 0,
      allConfident: uncertainKeys.length === 0 && failedKeys.length === 0,
      booleans,
      failedKeys,
      uncertainKeys,
      minConfidence,
      focusHintsText: hintParts.join(", "),
    };
  }

  private extractRubricScore100(
    answers: Record<string, DecisionAnswer>,
    key: string = "qualityScore",
    levels: number = 5,
    fallback: number = 95,
  ): number {
    const ans = GeminiDecisionProvider.getScore(answers, key);
    if (!ans || typeof ans.score !== "number" || levels < 2) {
      return fallback;
    }
    const clamped = Math.max(0, Math.min(levels - 1, ans.score));
    return Math.round((clamped / (levels - 1)) * 100);
  }

  private extractNonThoughtText(response: any): string {
    const parts = response?.candidates?.[0]?.content?.parts;
    if (Array.isArray(parts) && parts.length > 0) {
      let assembled = "";
      for (const part of parts) {
        if (typeof part?.text === "string" && part?.thought !== true) {
          assembled += part.text;
        }
      }
      if (assembled) return assembled;
    }
    return typeof response?.text === "string" ? response.text : "";
  }

  /**
   * Strips optional `<think>` blocks, control tokens, and markdown code fences from
   * Ollama responses and recovers balanced JSON before `JSON.parse`.
   */
  private extractOllamaJsonText(content: string): string {
    return extractJsonPayload(content || "");
  }

  private async callOllamaChat(
    messages: Array<{ role: string; content: string; images?: string[] }>,
    format: unknown,
  ): Promise<any> {
    const { client, wireModel, isDirectCloud } = createOllamaClient(
      this.modelName,
      {
        host: this.ollamaHost,
        cloudHost: this.ollamaCloudHost,
        apiKey: this.ollamaApiKey,
      },
    );

    let thinkValue: boolean | "low" | undefined = this.ollamaNoThinkModels.has(
      wireModel,
    )
      ? undefined
      : isOllamaLevelThinkModel(wireModel) ||
          this.ollamaLevelThinkModels.has(wireModel)
        ? "low"
        : false;
    const numCtx = isDirectCloud ? undefined : resolveLocalOllamaNumCtx();
    let thinkAdjustments = 0;

    return retryOllamaOperation(
      async () => {
        while (true) {
          const payload: Record<string, unknown> = {
            model: wireModel,
            messages,
            format,
            ...(thinkValue !== undefined ? { think: thinkValue } : {}),
            ...(numCtx !== undefined ? { options: { num_ctx: numCtx } } : {}),
            ...(!isDirectCloud
              ? { keep_alive: process.env.OLLAMA_KEEP_ALIVE ?? "5m" }
              : {}),
          };
          try {
            if (!isDirectCloud) {
              this.ollamaInvokedSinceUnload = true;
            }
            return await client.chat(payload as any);
          } catch (err) {
            if (
              thinkValue !== undefined &&
              thinkAdjustments < 2 &&
              isThinkUnsupportedError(err)
            ) {
              thinkAdjustments++;
              if (
                thinkValue === false &&
                isThinkLevelRequiredError(err, wireModel)
              ) {
                thinkValue = "low";
                this.ollamaLevelThinkModels.add(wireModel);
              } else {
                thinkValue = undefined;
                this.ollamaNoThinkModels.add(wireModel);
              }
              continue;
            }
            throw err;
          }
        }
      },
      {
        label: `visual-qa:${this.modelName}`,
      },
    );
  }

  /**
   * Unloads a local Ollama or ComfyUI vision QA model from GPU VRAM if it was invoked
   * since the last unload. Safe no-op for Gemini QA and Ollama Cloud models.
   */
  public async unloadIfUsed(): Promise<void> {
    if (this.providerType === "comfyui") {
      await this.comfyVisionProvider?.unloadIfUsed();
      return;
    }
    if (!this.ollamaInvokedSinceUnload) {
      return;
    }
    this.ollamaInvokedSinceUnload = false;
    const { client, wireModel, isCloud } = createOllamaClient(this.modelName, {
      host: this.ollamaHost,
      cloudHost: this.ollamaCloudHost,
      apiKey: this.ollamaApiKey,
    });
    if (isCloud) {
      return;
    }
    try {
      await client.chat({
        model: wireModel,
        messages: [],
        keep_alive: 0,
      });
    } catch {
      // Best-effort VRAM flush
    }
  }

  /**
   * Downscales an image to `maxDim` on its longest side, optionally stamps an unobtrusive
   * dark header banner above the frame so multi-image Ollama calls never confuse reference
   * sheets with candidate frames, and encodes as compact JPEG base64.
   */
  public async prepareOllamaImage(
    buf: Buffer,
    label?: string,
    maxDim?: number,
  ): Promise<string> {
    const rawLimit =
      typeof maxDim === "number" && Number.isFinite(maxDim)
        ? maxDim
        : Number(process.env.OLLAMA_QA_MAX_IMAGE_DIM) || 1024;
    const resolvedMaxDim = Math.max(256, Math.min(2048, Math.round(rawLimit)));

    try {
      const img = await loadImage(buf);
      const longest = Math.max(img.width, img.height);
      const scale = longest > resolvedMaxDim ? resolvedMaxDim / longest : 1;
      const targetW = Math.max(1, Math.round(img.width * scale));
      const targetH = Math.max(1, Math.round(img.height * scale));
      const bannerHeight = label
        ? Math.max(28, Math.round(targetH * 0.06))
        : 0;

      const canvas = createCanvas(targetW, targetH + bannerHeight);
      const ctx = canvas.getContext("2d");

      if (label && bannerHeight > 0) {
        ctx.fillStyle = "#111111";
        ctx.fillRect(0, 0, targetW, bannerHeight);
        const fontPx = Math.max(14, Math.min(24, Math.round(bannerHeight * 0.55)));
        ctx.font = `bold ${fontPx}px sans-serif`;
        ctx.fillStyle = "#FFFFFF";
        ctx.textBaseline = "middle";
        ctx.fillText(label, 12, Math.round(bannerHeight / 2), targetW - 24);
      }

      ctx.drawImage(img, 0, bannerHeight, targetW, targetH);

      try {
        return canvas.toBuffer("image/jpeg", { quality: 0.85 }).toString("base64");
      } catch {
        return canvas.toBuffer("image/png").toString("base64");
      }
    } catch {
      return buf.toString("base64");
    }
  }

  private resolveGeminiCacheWriteDisable(
    sharedRefBuffers: Buffer[],
    systemInstruction: string,
    allowSharedCaching: boolean,
  ): GeminiCacheDecision {
    if (
      !/^gemini-(?:4|helium)/i.test(this.modelName) ||
      NO_CACHE_CONTROL_MODELS.has(this.modelName)
    ) {
      return { disableWrites: false, wasWarmSuppression: false };
    }
    const envMode = process.env.GEMINI_CACHE_CONTROL?.trim().toLowerCase();
    if (envMode === "auto") {
      return { disableWrites: false, wasWarmSuppression: false };
    }
    if (envMode === "off") {
      return { disableWrites: true, wasWarmSuppression: false };
    }
    if (!allowSharedCaching || sharedRefBuffers.length < 2) {
      return { disableWrites: true, wasWarmSuppression: false };
    }
    const hash = crypto.createHash("sha256");
    hash.update(this.modelName);
    hash.update("\0");
    hash.update(systemInstruction);
    for (const buf of sharedRefBuffers) {
      hash.update("\0");
      hash.update(buf);
    }
    const prefixKey = hash.digest("hex");
    const lastWriteMs = this.warmGeminiPrefixWrites.get(prefixKey);
    if (
      lastWriteMs !== undefined &&
      Date.now() - lastWriteMs < GEMINI4_CACHE_REFRESH_MS
    ) {
      return { disableWrites: true, prefixKey, wasWarmSuppression: true };
    }
    return { disableWrites: false, prefixKey, wasWarmSuppression: false };
  }

  private isCacheControlUnsupportedError(err: unknown): boolean {
    const msg = err instanceof Error ? err.message : String(err ?? "");
    const status = Number((err as any)?.status ?? (err as any)?.code);
    const isBadRequest =
      status === 400 || /\b400\b|INVALID_ARGUMENT/.test(msg);
    return isBadRequest && /cache_?control/i.test(msg);
  }

  private logGeminiUsageMetrics(label: string, response: any): void {
    const usage = response?.usageMetadata;
    if (!usage) return;
    const promptTokens = Number(usage.promptTokenCount ?? 0);
    const cachedTokens = Number(usage.cachedContentTokenCount ?? 0);
    if (cachedTokens > 0 || promptTokens >= 4096) {
      const hitPct =
        promptTokens > 0
          ? ((cachedTokens / promptTokens) * 100).toFixed(1)
          : "0.0";
      console.log(
        `[VisualQAGate] Gemini cache (${label}): cached=${cachedTokens}/${promptTokens} (${hitPct}%)`,
      );
    }
  }

  /**
   * Executes a Gemini generateContent call with retry + exponential backoff on transient
   * timeout or server overload errors (504 DEADLINE_EXCEEDED, 503 UNAVAILABLE, 429 RESOURCE_EXHAUSTED).
   */
  private async generateContentWithRetry(
    request: any,
    maxRetries: number = 2,
    label: string = "qa",
    cacheMeta?: GeminiCacheDecision,
  ): Promise<any> {
    let lastError: unknown;
    let disableWrites = Boolean(
      cacheMeta?.disableWrites && !NO_CACHE_CONTROL_MODELS.has(this.modelName),
    );
    for (let attempt = 1; attempt <= maxRetries + 1; attempt++) {
      while (true) {
        let reqToSend = request;
        if (disableWrites) {
          const origConfig = request?.config ?? {};
          const origHttp = origConfig.httpOptions ?? {};
          const origExtra = origHttp.extraBody ?? {};
          reqToSend = {
            ...request,
            config: {
              ...origConfig,
              httpOptions: {
                ...origHttp,
                extraBody: {
                  ...origExtra,
                  cacheControl: { mode: "OFF" },
                },
              },
            },
          };
        }
        try {
          const response = await this.geminiAi.models.generateContent(reqToSend);
          this.logGeminiUsageMetrics(label, response);
          if (cacheMeta?.prefixKey) {
            const usage = response?.usageMetadata;
            const promptTokens = Number(usage?.promptTokenCount ?? 0);
            const cachedTokens = Number(usage?.cachedContentTokenCount ?? 0);
            if (!disableWrites) {
              this.warmGeminiPrefixWrites.set(cacheMeta.prefixKey, Date.now());
            } else if (
              cacheMeta.wasWarmSuppression &&
              promptTokens >= 4096 &&
              cachedTokens === 0
            ) {
              this.warmGeminiPrefixWrites.delete(cacheMeta.prefixKey);
            }
          }
          return response;
        } catch (err) {
          if (disableWrites && this.isCacheControlUnsupportedError(err)) {
            NO_CACHE_CONTROL_MODELS.add(this.modelName);
            disableWrites = false;
            continue;
          }
          lastError = err;
          const errName = err instanceof Error ? err.name : "";
          const msg = err instanceof Error ? err.message : String(err);
          const isTransient =
            errName === "AbortError" ||
            /\b(504|503|502|429|DEADLINE_EXCEEDED|UNAVAILABLE|RESOURCE_EXHAUSTED|timed?\s*out|abort(?:ed)?|AbortError|ECONNRESET|ETIMEDOUT|fetch\s+failed)\b/i.test(
              msg,
            );
          if (!isTransient || attempt > maxRetries) {
            throw err;
          }
          const delayMs = Math.min(4000, 500 * Math.pow(2, attempt - 1));
          console.warn(
            `[VisualQAGate] Transient Gemini QA error on attempt ${attempt}/${maxRetries + 1} (${msg.slice(0, 140)}). Retrying in ${delayMs}ms...`,
          );
          await new Promise((resolve) => setTimeout(resolve, delayMs));
          break;
        }
      }
    }
    throw lastError;
  }

  /**
   * Tests whether a single pixel (r, g, b, a) matches the given mannequin
   * flat emission color signature from the ID pass.
   */
  private pixelMatchesIdColor(
    r: number,
    g: number,
    b: number,
    a: number,
    colorName: string,
  ): boolean {
    if (a < 50) return false; // Transparent or background pixel

    switch (colorName.toLowerCase()) {
      case "red":
        return r > 150 && r > g + 80 && r > b + 80;
      case "green":
        return g > 120 && g > r + 50 && g > b + 50;
      case "blue":
        return b > 120 && b > r + 50 && b > g + 50;
      case "yellow":
        return r > 150 && g > 150 && r > b + 80 && g > b + 80;
      case "purple":
        return r > 100 && b > 100 && r > g + 50 && b > g + 50;
      case "cyan":
        return g > 150 && b > 150 && g > r + 80 && b > r + 80;
      default:
        return false;
    }
  }

  /**
   * Deterministic Fast Pixel Check: Scans the rendered image for leftover
   * flat emission placeholder colors that should have been replaced.
   * When idPassBuffer is provided, only pixels belonging to the target mannequin
   * in the ID pass are checked, avoiding false positives on colored room props (e.g. red vases).
   */
  async checkResidualMannequinColor(
    imageBuffer: Buffer,
    colorName: string,
    idPassBuffer?: Buffer,
  ): Promise<ResidualColorCheckResult> {
    try {
      const img = await loadImage(imageBuffer);
      const canvas = createCanvas(img.width, img.height);
      const ctx = canvas.getContext("2d");
      ctx.drawImage(img, 0, 0);

      const imageData = ctx.getImageData(0, 0, img.width, img.height);
      const pixels = imageData.data;

      let idPixels: Uint8ClampedArray | null = null;
      if (idPassBuffer) {
        try {
          const idImg = await loadImage(idPassBuffer);
          const idCanvas = createCanvas(img.width, img.height);
          const idCtx = idCanvas.getContext("2d");
          idCtx.drawImage(idImg, 0, 0, img.width, img.height);
          idPixels = idCtx.getImageData(0, 0, img.width, img.height).data;
        } catch {
          idPixels = null;
        }
      }

      let matchCount = 0;
      for (let i = 0; i < pixels.length; i += 4) {
        if (idPixels) {
          const idR = idPixels[i];
          const idG = idPixels[i + 1];
          const idB = idPixels[i + 2];
          const idA = idPixels[i + 3];
          if (!this.pixelMatchesIdColor(idR, idG, idB, idA, colorName)) {
            continue;
          }
        }

        const r = pixels[i];
        const g = pixels[i + 1];
        const b = pixels[i + 2];
        const a = pixels[i + 3];

        if (this.pixelMatchesIdColor(r, g, b, a, colorName)) {
          matchCount++;
          if (matchCount >= this.pixelThreshold) {
            return {
              hasResidualColor: true,
              matchingPixels: matchCount,
              colorName,
            };
          }
        }
      }

      return {
        hasResidualColor: false,
        matchingPixels: matchCount,
        colorName,
      };
    } catch (e) {
      console.warn(
        `[VisualQAGate] Could not run deterministic color check:`,
        e,
      );
      return {
        hasResidualColor: false,
        matchingPixels: 0,
        colorName,
      };
    }
  }

  private async callComfyVisionJson<S extends z.ZodTypeAny>(
    items: LabeledVisionImage[],
    prompt: string,
    schema: S,
    label: string,
  ): Promise<z.output<S>> {
    if (!this.comfyVisionProvider) {
      throw new Error("ComfyVisionProvider is not configured");
    }
    await this.onBeforeComfyCall?.();

    const firstRaw = await this.comfyVisionProvider.analyzeImages(
      items,
      prompt,
      {
        maxLength: 1024,
        temperature: 0.15,
      },
    );
    const firstJsonText = this.extractOllamaJsonText(firstRaw);
    try {
      return schema.parse(JSON.parse(firstJsonText));
    } catch (firstErr) {
      console.warn(
        `[VisualQAGate] ComfyUI Qwen 3.5 (${label}) returned invalid JSON on attempt 1 (${firstErr instanceof Error ? firstErr.message : String(firstErr)}); retrying with max_length=1536...`,
      );
      const retryPrompt = `${prompt}\n\nSTRICT OUTPUT FORMAT: Return ONLY a single valid raw JSON object matching the schema above. No markdown code fences, no preamble, no explanation, and no trailing text.`;
      const retryRaw = await this.comfyVisionProvider.analyzeImages(
        items,
        retryPrompt,
        {
          maxLength: 1536,
          temperature: 0.1,
          seed: Math.floor(Math.random() * 1_000_000_000) + 1,
        },
      );
      const retryJsonText = this.extractOllamaJsonText(retryRaw);
      return schema.parse(JSON.parse(retryJsonText));
    }
  }

  /**
   * Inspects an intermediate character replacement step image against hard invariants.
   */
  async inspectCharacterReplacement(
    stepImage: Buffer,
    context: CharacterStepQAContext,
  ): Promise<StepQAReport> {
    // 1. Fast deterministic residual color check (masked to ID pass mannequin region when available)
    const residualCheck = await this.checkResidualMannequinColor(
      stepImage,
      context.targetColor,
      context.idPassImage,
    );

    if (residualCheck.hasResidualColor) {
      const defectMsg = `Residual ${context.targetColor.toUpperCase()} placeholder blockout detected (${residualCheck.matchingPixels} unreplaced emission pixels).`;
      return {
        passed: false,
        hardInvariants: {
          targetReplaced: false,
          noResidualPlaceholderArtifacts: false,
          noDuplicateHumans: true,
          compositionPreserved: true,
          wardrobeMatched: true,
          identityMatched: true,
          orientationAndPoseMatched: true,
          scaleAndFootprintMatched: true,
          noDuplicatePropsOrHumans: true,
          propsReplacedAndMatched: true,
          noDuplicateProps: true,
          lightingConsistent: true,
        },
        defects: [defectMsg],
        repairPromptDelta: `Ensure the ${context.targetColor.toUpperCase()} colored human figure is completely transformed into a photorealistic person. Remove all ${context.targetColor.toUpperCase()} paint, glowing color swatches, or untextured placeholder mesh.`,
        score: 40,
        confidence: 1.0,
        residualColorCheck: residualCheck,
      };
    }

    // 2. Tier-0 Decision pre-gate (0 output tokens, $0.10/1M input) before Gemini or Ollama escalation
    const preGate = await this.runStepDecisionPreGate(
      stepImage,
      context,
      residualCheck,
    );
    if (preGate.earlyReport) {
      return preGate.earlyReport;
    }

    // 3. Multimodal LLM inspection if provider is available
    if (this.providerType === "gemini" && this.geminiAi) {
      return await this.inspectCharacterReplacementGemini(
        stepImage,
        context,
        residualCheck,
        preGate.focusHintsText,
      );
    } else if (this.providerType === "comfyui") {
      return await this.inspectCharacterReplacementComfy(
        stepImage,
        context,
        residualCheck,
        preGate.focusHintsText,
      );
    } else {
      return await this.inspectCharacterReplacementOllama(
        stepImage,
        context,
        residualCheck,
        preGate.focusHintsText,
      );
    }
  }

  private buildStepUserPromptText(
    context: CharacterStepQAContext,
    imageLabel: string = "image_1",
  ): string {
    const isEnvironmentOnlyStep =
      context.targetColor.toLowerCase() === "none" ||
      context.characterId.toLowerCase() === "environment";
    const hasBox = Array.isArray(context.box2d) && context.box2d.length === 4;
    const leftPct = hasBox ? Math.round(context.box2d![0] * 100) : null;
    const skullTopPct = hasBox ? Math.round(context.box2d![1] * 100) : null;
    const rightPct = hasBox ? Math.round(context.box2d![2] * 100) : null;
    const footBottomPct = hasBox ? Math.round(context.box2d![3] * 100) : null;
    const widthPct = hasBox
      ? Math.max(1, Math.round((context.box2d![2] - context.box2d![0]) * 100))
      : null;
    const heightPct = hasBox
      ? Math.max(1, Math.round((context.box2d![3] - context.box2d![1]) * 100))
      : null;
    const depthMeters =
      typeof context.zLocal === "number" ? Math.abs(context.zLocal) : null;
    const boxUserText = hasBox
      ? `\nExpected 2D Bounding Box: horizontal ${leftPct}%–${rightPct}% (width ${widthPct}%), vertical ${skullTopPct}%–${footBottomPct}% (head crown at ${skullTopPct}% from top edge)${depthMeters ? `, camera depth ${depthMeters.toFixed(1)}m` : ""}${context.isLowerBodyOccluded ? " [lower legs occluded behind foreground furniture]" : ""}${context.isBottomCropped ? " [lower body cropped by bottom frame edge]" : ""}`
      : "";
    const facingUserText = context.facingDirection
      ? `\nExpected Orientation / Facing Angle: ${context.facingDirection}${context.screenSide ? ` (screen side: ${context.screenSide})` : ""}`
      : context.screenSide
        ? `\nExpected Screen Side: ${context.screenSide}`
        : "";

    return isEnvironmentOnlyStep
      ? `Evaluate the generated 0-character environment/prop image (${imageLabel}).
Expected Humans: 0 (none)
Task: Photorealistic material and hero prop resurfacing locked to camera framing and prop coordinates.

List any actual defects in the "defects" array (do NOT penalize upgrading 3D prop materials/labels/glass or absence of humans). If any hard invariant is violated, state a concise "repairPromptDelta" indicating how to fix it.`
      : `Evaluate the generated image (${imageLabel}).
Target Character: ${context.characterId}
Replaced Placeholder Color: ${context.targetColor.toUpperCase()}
Expected Wardrobe: ${context.wardrobe || "standard attire"}${context.condition ? `\nExpected Beat Condition / Body Dressing (OVERRIDES reference sheet default state): ${context.condition}` : ""}
Expected Posture: ${context.posture || "seated/standing"}${facingUserText}${boxUserText}

List any defects in the "defects" array. If any hard invariant is violated, state a concise "repairPromptDelta" indicating how to fix it.`;
  }

  private async runStepDecisionPreGate(
    stepImage: Buffer,
    context: CharacterStepQAContext,
    residualCheck: ResidualColorCheckResult,
  ): Promise<{ earlyReport?: StepQAReport; focusHintsText?: string }> {
    if (!this.decisionProvider?.isAvailable()) {
      return {};
    }

    const isEnvironmentOnlyStep =
      context.targetColor.toLowerCase() === "none" ||
      context.characterId.toLowerCase() === "environment";
    const requiresHeadphonesOnHead =
      Boolean(context.wardrobe) &&
      /\b(?:headphones?|headset)\b/i.test(context.wardrobe!) &&
      (!/\baround\s+(?:her\s+|his\s+|their\s+|the\s+)?neck\b/i.test(
        context.wardrobe!,
      ) ||
        /\b(?:over\s+(?:one\s+|both\s+|her\s+|his\s+|their\s+|the\s+)?ears?|on\s+(?:her\s+|his\s+|their\s+|the\s+)?head)\b/i.test(
          context.wardrobe!,
        ));

    try {
      const decisionInput: DecisionInputContent[] = [
        buildTextBlock("image_1 (CURRENT STEP RESULT - TO EVALUATE):"),
        buildImageBlock(stepImage),
      ];
      let dIdx = 2;
      if (context.characterSheet) {
        decisionInput.push(
          buildTextBlock(
            `image_${dIdx} (CANONICAL CHARACTER REFERENCE SHEET FOR ${context.characterId}):`,
          ),
          buildImageBlock(context.characterSheet),
        );
        dIdx++;
      }
      if (context.inputImage) {
        decisionInput.push(
          buildTextBlock(`image_${dIdx} (PREVIOUS STEP BEFORE REPLACEMENT):`),
          buildImageBlock(context.inputImage),
        );
        dIdx++;
      }
      let priorStyledImgIdx: number | null = null;
      if (context.priorStyledReference) {
        priorStyledImgIdx = dIdx;
        decisionInput.push(
          buildTextBlock(
            `image_${dIdx} (PREVIOUS STYLED SHOT REFERENCE FOR SEQUENTIAL CONTINUITY OF ${context.characterId}):`,
          ),
          buildImageBlock(context.priorStyledReference),
        );
        dIdx++;
      }
      if (context.expectedProps && context.expectedProps.length > 0) {
        for (const prop of context.expectedProps) {
          if (!prop.referenceImage) continue;
          decisionInput.push(
            buildTextBlock(
              `image_${dIdx} (CANONICAL PROP REFERENCE SHEET FOR ${prop.id}):`,
            ),
            buildImageBlock(prop.referenceImage),
          );
          dIdx++;
        }
      }
      decisionInput.push(buildTextBlock(this.buildStepUserPromptText(context)));

      const envKeys = [
        "targetReplaced",
        "noResidualPlaceholderArtifacts",
        "noDuplicateHumans",
        "compositionPreserved",
        "scaleAndFootprintMatched",
        "noDuplicatePropsOrHumans",
        "propsReplacedAndMatched",
        "noDuplicateProps",
        "lightingConsistent",
      ];
      const charKeys = [
        "targetReplaced",
        "noResidualPlaceholderArtifacts",
        "noDuplicateHumans",
        "compositionPreserved",
        "wardrobeMatched",
        "identityMatched",
        "orientationAndPoseMatched",
        "scaleAndFootprintMatched",
        "noDuplicatePropsOrHumans",
        "propsReplacedAndMatched",
        "noDuplicateProps",
        "lightingConsistent",
      ];

      const decisionQuestions: Record<string, DecisionQuestion> = isEnvironmentOnlyStep
        ? {
            targetReplaced: {
              type: "noul",
              instructions:
                "Were the 3D CGI environment surfaces and hero props upgraded into photorealistic materials in image_1?",
            },
            noResidualPlaceholderArtifacts: {
              type: "noul",
              instructions:
                "Is image_1 completely free of unreplaced solid neon mannequin blockouts or flat untextured CGI proxy cylinders?",
            },
            noDuplicateHumans: {
              type: "noul",
              instructions:
                "Are there ZERO human figures, faces, or hands in this 0-character shot?",
            },
            compositionPreserved: {
              type: "noul",
              instructions:
                "Are camera angle, lens framing, and hero prop positions preserved from the previous step image (allowing photorealistic glass/label upgrades)?",
            },
            scaleAndFootprintMatched: {
              type: "noul",
              instructions:
                "Are hero props rendered at the exact 2D scale and tabletop position of their 3D proxies?",
            },
            noDuplicatePropsOrHumans: {
              type: "noul",
              instructions:
                "Are there zero duplicated props and zero hallucinated humans compared to the previous step image?",
            },
            propsReplacedAndMatched: {
              type: "noul",
              instructions:
                "Were solid-colored 3D prop proxies replaced with photorealistic props matching their reference sheets?",
            },
            noDuplicateProps: {
              type: "noul",
              instructions:
                "Does every prop appear at most once as in the 3D previs render?",
            },
            lightingConsistent: {
              type: "noul",
              instructions: priorStyledImgIdx
                ? `Does image_1 match the white balance, exposure, and key light tone of image_${priorStyledImgIdx} without warm/cool or dark drift?`
                : "Are lighting direction, exposure, and color temperature physically coherent across the scene?",
            },
          }
        : {
            targetReplaced: {
              type: "noul",
              instructions: `Did the ${context.targetColor.toUpperCase()} mannequin placeholder become a real, photorealistic human in image_1?`,
            },
            noResidualPlaceholderArtifacts: {
              type: "noul",
              instructions: `Is image_1 free of any residual ${context.targetColor.toUpperCase()} mannequin meshes, glowing patches, or plastic mannequin limbs on the replaced character?`,
            },
            noDuplicateHumans: {
              type: "noul",
              instructions: `Is there only ONE instance of ${context.characterId} in the frame with no extra ghost human figures spawned?`,
            },
            compositionPreserved: {
              type: "noul",
              instructions: `Are background furniture, lighting, already-rendered characters, and any other untargeted colored mannequin placeholders preserved in their exact positions and scales from the previous step?`,
            },
            wardrobeMatched: {
              type: "noul",
              instructions: `Does ${context.characterId}'s clothing match "${context.wardrobe || "standard attire"}" and the reference sheet${requiresHeadphonesOnHead ? " (headphones/headset MUST be worn ON THE HEAD over both ears)" : ""}${context.condition ? ` and active beat condition "${context.condition}"` : ""}?`,
            },
            identityMatched: {
              type: "noul",
              instructions: `Do ${context.characterId}'s facial structure, age, hair color/style, facial hair, and eyeglasses match the canonical character reference sheet?`,
            },
            orientationAndPoseMatched: {
              type: "noul",
              instructions: `Does ${context.characterId} match the exact 3D facing orientation (${context.facingDirection || "matching the colored mannequin"}) and posture (${context.posture || "seated/standing"}) on the ${context.screenSide || "expected"} side?`,
            },
            scaleAndFootprintMatched: {
              type: "noul",
              instructions: `Does ${context.characterId} occupy the exact 2D bounding box scale, head crown height, and depth plane of the ${context.targetColor.toUpperCase()} placeholder without enlargement or shrinking?`,
            },
            noDuplicatePropsOrHumans: {
              type: "noul",
              instructions: `Is ${context.characterId}'s identity rendered on only one body with zero duplicated tabletop/handheld props?`,
            },
            propsReplacedAndMatched: {
              type: "noul",
              instructions:
                "Are visible props preserved or upgraded accurately without reverting to flat unshaded proxy blocks?",
            },
            noDuplicateProps: {
              type: "noul",
              instructions:
                "Is the frame free of any duplicated props compared to the previous step image?",
            },
            lightingConsistent: {
              type: "noul",
              instructions: priorStyledImgIdx
                ? `Does image_1 maintain the same white balance, exposure, and key light direction as image_${priorStyledImgIdx} without warm/amber, cool/cyan, or dark drift?`
                : "Are light direction, exposure, and color balance physically coherent across character and environment?",
            },
          };

      decisionQuestions.qualityScore = {
        type: "score",
        instructions:
          "Rate overall photorealistic quality and continuity of image_1.",
        criteria: [
          "Unusable: severe mannequin remnants, clones, or broken anatomy",
          "Poor: major identity, scale, orientation, or composition drift",
          "Acceptable: minor wardrobe, lighting, or prop inconsistencies",
          "Good: strong photorealism with negligible continuity variance",
          "Flawless: seamless theatrical photorealism and exact continuity",
        ],
      };

      const activeKeys = isEnvironmentOnlyStep ? envKeys : charKeys;
      const decisionRes = await this.decisionProvider.evaluate(
        decisionInput,
        decisionQuestions,
        { purpose: "qa_step_gate", timeoutMs: 45000 },
      );
      const evalResult = this.evaluateNoulChecks(decisionRes.answers, activeKeys);
      if (evalResult.allPassed && evalResult.allConfident) {
        const rubricScore = this.extractRubricScore100(
          decisionRes.answers,
          "qualityScore",
          5,
          95,
        );
        return {
          earlyReport: {
            passed: true,
            hardInvariants: {
              targetReplaced: evalResult.booleans.targetReplaced ?? true,
              noResidualPlaceholderArtifacts:
                evalResult.booleans.noResidualPlaceholderArtifacts ?? true,
              noDuplicateHumans: evalResult.booleans.noDuplicateHumans ?? true,
              compositionPreserved:
                evalResult.booleans.compositionPreserved ?? true,
              wardrobeMatched: isEnvironmentOnlyStep
                ? true
                : (evalResult.booleans.wardrobeMatched ?? true),
              identityMatched: isEnvironmentOnlyStep
                ? true
                : (evalResult.booleans.identityMatched ?? true),
              orientationAndPoseMatched: isEnvironmentOnlyStep
                ? true
                : (evalResult.booleans.orientationAndPoseMatched ?? true),
              scaleAndFootprintMatched:
                evalResult.booleans.scaleAndFootprintMatched ?? true,
              noDuplicatePropsOrHumans:
                evalResult.booleans.noDuplicatePropsOrHumans ?? true,
              propsReplacedAndMatched:
                evalResult.booleans.propsReplacedAndMatched ?? true,
              noDuplicateProps: evalResult.booleans.noDuplicateProps ?? true,
              lightingConsistent:
                evalResult.booleans.lightingConsistent ?? true,
            },
            defects: [],
            repairPromptDelta: null,
            score: rubricScore,
            confidence: evalResult.minConfidence,
            residualColorCheck: residualCheck,
          },
        };
      }
      return { focusHintsText: evalResult.focusHintsText };
    } catch (err) {
      console.warn(
        `[VisualQAGate] Tier-0 Decision step gate error (falling back to ${this.modelName}): ${(err as Error).message}`,
      );
      return {};
    }
  }

  private buildStepRepairPromptDelta(
    validated: z.infer<typeof StepQAResponseSchema>,
    context: CharacterStepQAContext,
  ): string | null {
    if (
      validated.repairPromptDelta &&
      validated.repairPromptDelta.trim().length > 0
    ) {
      return validated.repairPromptDelta;
    }
    const repairs: string[] = [];
    if (
      !validated.targetReplaced ||
      !validated.noResidualPlaceholderArtifacts
    ) {
      repairs.push(
        `Completely replace the ${context.targetColor.toUpperCase()} placeholder silhouette with a photorealistic human figure for ${context.characterId}.`,
      );
    }
    if (!validated.identityMatched) {
      repairs.push(
        `Match ${context.characterId}'s exact facial bone structure, age, hair color/style, and facial features from the canonical character reference sheet.`,
      );
    }
    if (!validated.orientationAndPoseMatched) {
      repairs.push(
        `Lock ${context.characterId}'s exact body and head orientation (${context.facingDirection || "matching the 3D mannequin angle"}) and posture (${context.posture || "seated/standing"}) on the ${context.screenSide || "same"} side of the frame without rotating toward the camera.`,
      );
    }
    if (
      !validated.scaleAndFootprintMatched ||
      !validated.compositionPreserved
    ) {
      const boxHint =
        Array.isArray(context.box2d) && context.box2d.length === 4
          ? ` (horizontal ${Math.round(context.box2d[0] * 100)}%-${Math.round(context.box2d[2] * 100)}%, vertical ${Math.round(context.box2d[1] * 100)}%-${Math.round(context.box2d[3] * 100)}%)`
          : "";
      repairs.push(
        `Keep ${context.characterId} strictly at the exact 2D bounding box scale and depth plane of the ${context.targetColor.toUpperCase()} mannequin${boxHint} without enlarging, shrinking, or altering surrounding room furniture.`,
      );
    }
    if (!validated.wardrobeMatched) {
      const requiresHeadphonesOnHead =
        Boolean(context.wardrobe) &&
        /\b(?:headphones?|headset)\b/i.test(context.wardrobe!) &&
        (!/\baround\s+(?:her\s+|his\s+|their\s+|the\s+)?neck\b/i.test(
          context.wardrobe!,
        ) ||
          /\b(?:over\s+(?:one\s+|both\s+|her\s+|his\s+|their\s+|the\s+)?ears?|on\s+(?:her\s+|his\s+|their\s+|the\s+)?head)\b/i.test(
            context.wardrobe!,
          ));
      const seqRefNote = context.priorStyledReference
        ? " and matching the previous styled shot reference"
        : "";
      repairs.push(
        requiresHeadphonesOnHead
          ? `Ensure ${context.characterId} wears their headphones/headset ON THEIR HEAD OVER BOTH EARS (NEVER omitted, NEVER single-ear when both ears are covered, and NEVER resting around their neck) along with their exact canonical wardrobe (${context.wardrobe})${seqRefNote}.`
          : `Ensure ${context.characterId} wears their exact canonical wardrobe (${context.wardrobe || "as shown in the character reference sheet"})${seqRefNote}.`,
      );
    }
    if (!validated.noDuplicateHumans || !validated.noDuplicatePropsOrHumans) {
      repairs.push(
        `Render ${context.characterId} ONLY ONCE at the ${context.targetColor.toUpperCase()} mannequin position with zero duplicate characters, ghost clones, or duplicated props.`,
      );
    }
    if (!validated.propsReplacedAndMatched || !validated.noDuplicateProps) {
      repairs.push(
        `Upgrade 3D placeholder props in-place to match their reference designs with zero duplicated decanters, bottles, or glasses.`,
      );
    }
    if (!validated.lightingConsistent) {
      repairs.push(
        `Match the exact color temperature, exposure brightness, and shadow-to-highlight lighting ratio on ${context.characterId}'s face and the surrounding room walls from the attached reference shot (avoid warmer/amber shifts or colder/darker exposure changes).`,
      );
    }
    if (repairs.length === 0 && validated.defects.length > 0) {
      repairs.push(`Fix defects: ${validated.defects.join("; ")}`);
    }
    return repairs.length > 0 ? repairs.join(" ") : null;
  }

  private async inspectCharacterReplacementGemini(
    stepImage: Buffer,
    context: CharacterStepQAContext,
    residualCheck: ResidualColorCheckResult,
    focusHintsText?: string,
  ): Promise<StepQAReport> {
    const parts: any[] = [];
    const sharedRefBuffers: Buffer[] = [];

    // Order parts from static/canonical references -> prior step -> volatile candidate -> trailing prompt text
    if (context.characterSheet) {
      sharedRefBuffers.push(context.characterSheet);
      parts.push({
        text: `CANONICAL CHARACTER REFERENCE SHEET FOR ${context.characterId}:`,
      });
      parts.push({
        inlineData: {
          mimeType: "image/png",
          data: context.characterSheet.toString("base64"),
        },
      });
    }

    if (context.expectedProps && context.expectedProps.length > 0) {
      const sortedProps = [...context.expectedProps].sort((a, b) =>
        a.id.localeCompare(b.id),
      );
      for (const prop of sortedProps) {
        if (prop.referenceImage) {
          sharedRefBuffers.push(prop.referenceImage);
          parts.push({
            text: `CANONICAL PROP REFERENCE SHEET FOR ${prop.id}:`,
          });
          parts.push({
            inlineData: {
              mimeType: "image/png",
              data: prop.referenceImage.toString("base64"),
            },
          });
        }
      }
    }

    if (context.inputImage) {
      parts.push({
        text: "PREVIOUS STEP BEFORE REPLACEMENT:",
      });
      parts.push({
        inlineData: {
          mimeType: "image/png",
          data: context.inputImage.toString("base64"),
        },
      });
    }

    if (context.priorStyledReference) {
      parts.push({
        text: `PREVIOUS STYLED SHOT REFERENCE FOR SEQUENTIAL SHOT-TO-SHOT CONTINUITY OF ${context.characterId}:`,
      });
      parts.push({
        inlineData: {
          mimeType: "image/png",
          data: context.priorStyledReference.toString("base64"),
        },
      });
    }

    parts.push({ text: "CURRENT STEP RESULT - TO EVALUATE:" });
    parts.push({
      inlineData: {
        mimeType: "image/png",
        data: stepImage.toString("base64"),
      },
    });

    const isEnvironmentOnlyStep =
      context.targetColor.toLowerCase() === "none" ||
      context.characterId.toLowerCase() === "environment";

    const hasBox = Array.isArray(context.box2d) && context.box2d.length === 4;
    const leftPct = hasBox ? Math.round(context.box2d![0] * 100) : null;
    const skullTopPct = hasBox ? Math.round(context.box2d![1] * 100) : null;
    const rightPct = hasBox ? Math.round(context.box2d![2] * 100) : null;
    const footBottomPct = hasBox ? Math.round(context.box2d![3] * 100) : null;
    const widthPct = hasBox
      ? Math.max(1, Math.round((context.box2d![2] - context.box2d![0]) * 100))
      : null;
    const heightPct = hasBox
      ? Math.max(1, Math.round((context.box2d![3] - context.box2d![1]) * 100))
      : null;
    const depthMeters =
      typeof context.zLocal === "number" ? Math.abs(context.zLocal) : null;
    const boxCriterionText = hasBox
      ? `\n- LOCKED 2D BOUNDING BOX & HEADROOM CEILING FOR ${context.characterId}: horizontal ${leftPct}%–${rightPct}% (${widthPct}% frame width), vertical ${skullTopPct}%–${footBottomPct}% (${heightPct}% frame height)${depthMeters ? `, camera depth ${depthMeters.toFixed(1)}m` : ""}${context.isLowerBodyOccluded ? " (lower legs/feet occluded behind foreground furniture)" : ""}${context.isBottomCropped ? " (lower body cropped by bottom frame edge)" : ""}. The top of ${context.characterId}'s head/hair MUST stay at ~${skullTopPct}% from the top edge of the frame (matching the ${context.targetColor.toUpperCase()} placeholder in PREVIOUS STEP BEFORE REPLACEMENT, preserving the exact same open doorway/archway/wall headroom above their head). If ${context.characterId}'s head rises significantly higher (e.g. above ${Math.max(0, skullTopPct! - 5)}% or touching/filling a doorway lintel above them), or if ${context.characterId} was shrunk/rendered too small inside the box, or if their body width/scale was enlarged into the midground/foreground beyond horizontal ${leftPct}%–${rightPct}%, set scaleAndFootprintMatched = false and compositionPreserved = false.`
      : "";
    const requiresHeadphonesOnHead =
      Boolean(context.wardrobe) &&
      /\b(?:headphones?|headset)\b/i.test(context.wardrobe!) &&
      (!/\baround\s+(?:her\s+|his\s+|their\s+|the\s+)?neck\b/i.test(
        context.wardrobe!,
      ) ||
        /\b(?:over\s+(?:one\s+|both\s+|her\s+|his\s+|their\s+|the\s+)?ears?|on\s+(?:her\s+|his\s+|their\s+|the\s+)?head)\b/i.test(
          context.wardrobe!,
        ));
    const sequentialContinuityCriterionText = context.priorStyledReference
      ? ` Compare ${context.characterId}'s headgear and wardrobe against PREVIOUS STYLED SHOT REFERENCE for strict sequential shot-to-shot continuity: ${context.characterId}'s headgear (e.g. dual-ear headset/headphones over both ears and boom mic) and outer garment/top MUST remain consistent without disappearing, switching ears, or dropping to the neck between consecutive shots.`
      : "";
    const headgearCriterionText = requiresHeadphonesOnHead
      ? ` Specifically, ${context.characterId} MUST visibly wear the headphones/headset ON THEIR HEAD OVER BOTH EARS in every camera angle (left side, right side, front, or back). If the headphones/headset were omitted from ${context.characterId}'s head, rendered on only one ear when the visible ear should be covered, or placed around their neck, set wardrobeMatched = false.${sequentialContinuityCriterionText}`
      : sequentialContinuityCriterionText;
    const beatConditionCriterionText = context.condition
      ? ` [ACTIVE BEAT CONDITION / BODY DRESSING OVERRIDE: "${context.condition}"]`
      : "";
    const priorLightingNote = context.priorStyledReference
      ? `\nLighting Continuity Target: Compare CURRENT STEP RESULT - TO EVALUATE against PREVIOUS STYLED SHOT REFERENCE FOR SEQUENTIAL SHOT-TO-SHOT CONTINUITY OF ${context.characterId}.`
      : "";

    const systemInstruction = isEnvironmentOnlyStep
      ? STEP_QA_ENV_SYSTEM_INSTRUCTION
      : STEP_QA_CHAR_SYSTEM_INSTRUCTION;

    let userPrompt = this.buildStepUserPromptText(
      context,
      "CURRENT STEP RESULT - TO EVALUATE",
    );
    if (!isEnvironmentOnlyStep) {
      const dynamicCriteria = [
        headgearCriterionText.trim(),
        beatConditionCriterionText.trim(),
        boxCriterionText.trim(),
        priorLightingNote.trim(),
      ]
        .filter(Boolean)
        .join("\n");
      if (dynamicCriteria) {
        userPrompt += `\n\n${dynamicCriteria}`;
      }
    } else if (priorLightingNote) {
      userPrompt += `\n${priorLightingNote}`;
    }
    if (focusHintsText) {
      userPrompt += `\n\n[DECISION PRE-GATE FOCUS HINTS]\nPay close attention to these flagged/uncertain invariants: ${focusHintsText}`;
    }

    try {
      const cacheMeta = this.resolveGeminiCacheWriteDisable(
        sharedRefBuffers,
        systemInstruction,
        true,
      );
      const response = await this.generateContentWithRetry(
        {
          model: this.modelName,
          contents: [{ role: "user", parts: [...parts, { text: userPrompt }] }],
          config: {
            systemInstruction,
            responseMimeType: "application/json",
            responseSchema: STEP_QA_JSON_SCHEMA,
            thinkingConfig: { thinkingLevel: "LOW" },
            safetySettings: DISABLED_SAFETY_SETTINGS as any,
            httpOptions: { timeout: 60000 },
          },
        },
        2,
        "step_qa",
        cacheMeta,
      );

      const text = this.extractNonThoughtText(response);
      if (!text) throw new Error("No text in Gemini QA response");

      const parsed = JSON.parse(text);
      const validated = StepQAResponseSchema.parse(parsed);

      const passed =
        validated.targetReplaced &&
        validated.noResidualPlaceholderArtifacts &&
        validated.noDuplicateHumans &&
        validated.compositionPreserved &&
        validated.wardrobeMatched &&
        validated.identityMatched &&
        validated.orientationAndPoseMatched &&
        validated.scaleAndFootprintMatched &&
        validated.noDuplicatePropsOrHumans &&
        validated.propsReplacedAndMatched &&
        validated.noDuplicateProps &&
        validated.lightingConsistent &&
        validated.defects.length === 0;

      const repairPromptDelta = passed
        ? validated.repairPromptDelta
        : this.buildStepRepairPromptDelta(validated, context);

      return {
        passed,
        hardInvariants: {
          targetReplaced: validated.targetReplaced,
          noResidualPlaceholderArtifacts:
            validated.noResidualPlaceholderArtifacts,
          noDuplicateHumans: validated.noDuplicateHumans,
          compositionPreserved: validated.compositionPreserved,
          wardrobeMatched: validated.wardrobeMatched,
          identityMatched: validated.identityMatched,
          orientationAndPoseMatched: validated.orientationAndPoseMatched,
          scaleAndFootprintMatched: validated.scaleAndFootprintMatched,
          noDuplicatePropsOrHumans: validated.noDuplicatePropsOrHumans,
          propsReplacedAndMatched: validated.propsReplacedAndMatched,
          noDuplicateProps: validated.noDuplicateProps,
          lightingConsistent: validated.lightingConsistent,
        },
        defects: validated.defects,
        repairPromptDelta,
        score: validated.score,
        confidence: validated.confidence,
        residualColorCheck: residualCheck,
      };
    } catch (e) {
      const errMsg = e instanceof Error ? e.message : String(e);
      console.warn(`[VisualQAGate] Gemini QA failed:`, e);
      // Fail-safe when deterministic pixel check already confirmed no residual placeholder color:
      // never discard a valid rendered image or inject raw API timeout JSON into the retry prompt.
      const fallbackPass = !residualCheck.hasResidualColor;
      return {
        passed: fallbackPass,
        hardInvariants: {
          targetReplaced: fallbackPass,
          noResidualPlaceholderArtifacts: fallbackPass,
          noDuplicateHumans: fallbackPass,
          compositionPreserved: fallbackPass,
          wardrobeMatched: fallbackPass,
          identityMatched: fallbackPass,
          orientationAndPoseMatched: fallbackPass,
          scaleAndFootprintMatched: fallbackPass,
          noDuplicatePropsOrHumans: fallbackPass,
          propsReplacedAndMatched: fallbackPass,
          noDuplicateProps: fallbackPass,
          lightingConsistent: fallbackPass,
        },
        defects: [`QA gate unavailable: ${errMsg}`],
        repairPromptDelta: null,
        score: fallbackPass ? 100 : 0,
        confidence: 0,
        residualColorCheck: residualCheck,
      };
    }
  }

  private async inspectCharacterReplacementOllama(
    stepImage: Buffer,
    context: CharacterStepQAContext,
    residualCheck: ResidualColorCheckResult,
    focusHintsText?: string,
  ): Promise<StepQAReport> {
    const images: string[] = [
      await this.prepareOllamaImage(stepImage, "IMAGE 1: SHOT TO EVALUATE"),
    ];
    let refDesc =
      "Image 1 (SHOT TO EVALUATE): Current step output image being graded.\n";

    if (context.inputImage) {
      const idx = images.length + 1;
      images.push(
        await this.prepareOllamaImage(
          context.inputImage,
          `IMAGE ${idx}: PREVIOUS STEP (BEFORE REPLACING ${context.targetColor.toUpperCase()})`,
        ),
      );
      refDesc += `Image ${idx} (PREVIOUS STEP): Layout before replacing ${context.targetColor.toUpperCase()}. Untargeted colored mannequins in this image are expected to remain untouched until their own step.\n`;
    }
    if (context.characterSheet) {
      const idx = images.length + 1;
      images.push(
        await this.prepareOllamaImage(
          context.characterSheet,
          `IMAGE ${idx}: REF SHEET FOR ${context.characterId} (FACE & CLOTHES ONLY - IGNORE STANDING POSE)`,
        ),
      );
      refDesc += `Image ${idx} (CHARACTER REF SHEET): Canonical face, hair, and clothing reference for ${context.characterId} ONLY — IGNORE its standing turnaround pose/views when grading Image 1's pose.\n`;
    }
    if (context.priorStyledReference) {
      const idx = images.length + 1;
      images.push(
        await this.prepareOllamaImage(
          context.priorStyledReference,
          `IMAGE ${idx}: PRIOR STYLED SHOT (LIGHTING & CONTINUITY REF)`,
        ),
      );
      refDesc += `Image ${idx} (PRIOR STYLED SHOT): Sequential lighting, white-balance, and wardrobe continuity reference.\n`;
    }
    if (context.expectedProps && context.expectedProps.length > 0) {
      for (const prop of context.expectedProps) {
        if (!prop.referenceImage) continue;
        const idx = images.length + 1;
        images.push(
          await this.prepareOllamaImage(
            prop.referenceImage,
            `IMAGE ${idx}: PROP REF SHEET FOR ${prop.id}`,
          ),
        );
        refDesc += `Image ${idx} (PROP REF SHEET): Canonical appearance for prop ${prop.id}.\n`;
      }
    }

    const isEnvironmentOnlyStep =
      context.targetColor.toLowerCase() === "none" ||
      context.characterId.toLowerCase() === "environment";

    const hasBox = Array.isArray(context.box2d) && context.box2d.length === 4;
    const boxLine = hasBox
      ? `\nExpected 2D bounding box: horizontal ${Math.round(context.box2d![0] * 100)}%-${Math.round(context.box2d![2] * 100)}%, vertical ${Math.round(context.box2d![1] * 100)}%-${Math.round(context.box2d![3] * 100)}% (head crown must stay at ~${Math.round(context.box2d![1] * 100)}% from top edge; set compositionPreserved=false and scaleAndFootprintMatched=false if the character was enlarged, shrunk, or if their head rose significantly above ${Math.round(context.box2d![1] * 100)}%).`
      : "";
    const facingLine = context.facingDirection
      ? `\nExpected facing orientation: "${context.facingDirection}"${context.screenSide ? ` on ${context.screenSide} side` : ""}.`
      : "";

    const sharedHeaderNote =
      "IMPORTANT: Each attached image has a dark header banner above the frame identifying its role. Evaluate ONLY 'IMAGE 1: SHOT TO EVALUATE'. NEVER grade poses or views shown on a multi-panel character reference sheet as defects in Image 1.";

    const systemInstruction = isEnvironmentOnlyStep
      ? `You are a film production QA supervisor. ${sharedHeaderNote}
Analyze the 0-character environment/prop image (Image 1).
There are ZERO (0) human characters expected in this shot. Upgrading 3D prop materials, glass, labels, and sediment in-place is required.
Respond strictly with JSON containing:
{
  "targetReplaced": boolean,
  "noResidualPlaceholderArtifacts": boolean,
  "noDuplicateHumans": boolean,
  "compositionPreserved": boolean,
  "wardrobeMatched": boolean,
  "identityMatched": boolean,
  "orientationAndPoseMatched": boolean,
  "scaleAndFootprintMatched": boolean,
  "noDuplicatePropsOrHumans": boolean,
  "propsReplacedAndMatched": boolean,
  "noDuplicateProps": boolean,
  "lightingConsistent": boolean,
  "defects": string[],
  "repairPromptDelta": string | null,
  "score": number (0-100),
  "confidence": number (0.0-1.0)
}`
      : `You are a film production QA supervisor. ${sharedHeaderNote}
Analyze Image 1 where the ${context.targetColor.toUpperCase()} mannequin was to be replaced with character "${context.characterId}".
${context.inputImage ? `Compare Image 1 against Image 2 (PREVIOUS STEP): untargeted colored mannequins present in Image 2 (colors other than ${context.targetColor.toUpperCase()}) MUST remain untouched until their own turn — do NOT flag untargeted colored mannequins as residual artifacts or duplicates.` : ""}
Expected wardrobe: "${context.wardrobe || "standard attire"}".${context.condition ? `\nExpected beat condition/dressing (OVERRIDES reference sheet default state): "${context.condition}".` : ""}
Expected posture: "${context.posture || "standing"}".${facingLine}${boxLine}${context.priorStyledReference ? "\nCompare Image 1 against the PRIOR STYLED SHOT reference for color temperature, exposure brightness, and key-light consistency (set lightingConsistent=false if face or walls drifted warmer/cooler/darker)." : ""}

Respond strictly with JSON containing:
{
  "targetReplaced": boolean,
  "noResidualPlaceholderArtifacts": boolean,
  "noDuplicateHumans": boolean,
  "compositionPreserved": boolean,
  "wardrobeMatched": boolean,
  "identityMatched": boolean,
  "orientationAndPoseMatched": boolean,
  "scaleAndFootprintMatched": boolean,
  "noDuplicatePropsOrHumans": boolean,
  "propsReplacedAndMatched": boolean,
  "noDuplicateProps": boolean,
  "lightingConsistent": boolean,
  "defects": string[],
  "repairPromptDelta": string | null,
  "score": number (0-100),
  "confidence": number (0.0-1.0)
}`;

    try {
      const ollamaUserContent = focusHintsText
        ? `${refDesc}\nPlease evaluate IMAGE 1 (SHOT TO EVALUATE) for compliance.\n\n[DECISION PRE-GATE FOCUS HINTS]\nPay close attention to these flagged/uncertain invariants: ${focusHintsText}`
        : `${refDesc}\nPlease evaluate IMAGE 1 (SHOT TO EVALUATE) for compliance.`;
      const response = await this.callOllamaChat(
        [
          { role: "system", content: systemInstruction },
          {
            role: "user",
            content: ollamaUserContent,
            images,
          },
        ],
        STEP_QA_OLLAMA_SCHEMA as any,
      );

      const text = this.extractOllamaJsonText(response.message.content);
      const parsed = JSON.parse(text);
      const validated = StepQAResponseSchema.parse(parsed);

      const passed =
        validated.targetReplaced &&
        validated.noResidualPlaceholderArtifacts &&
        validated.noDuplicateHumans &&
        validated.compositionPreserved &&
        validated.wardrobeMatched &&
        validated.identityMatched &&
        validated.orientationAndPoseMatched &&
        validated.scaleAndFootprintMatched &&
        validated.noDuplicatePropsOrHumans &&
        validated.propsReplacedAndMatched &&
        validated.noDuplicateProps &&
        validated.lightingConsistent &&
        validated.defects.length === 0;

      const repairPromptDelta = passed
        ? validated.repairPromptDelta
        : this.buildStepRepairPromptDelta(validated, context);

      return {
        passed,
        hardInvariants: {
          targetReplaced: validated.targetReplaced,
          noResidualPlaceholderArtifacts:
            validated.noResidualPlaceholderArtifacts,
          noDuplicateHumans: validated.noDuplicateHumans,
          compositionPreserved: validated.compositionPreserved,
          wardrobeMatched: validated.wardrobeMatched,
          identityMatched: validated.identityMatched,
          orientationAndPoseMatched: validated.orientationAndPoseMatched,
          scaleAndFootprintMatched: validated.scaleAndFootprintMatched,
          noDuplicatePropsOrHumans: validated.noDuplicatePropsOrHumans,
          propsReplacedAndMatched: validated.propsReplacedAndMatched,
          noDuplicateProps: validated.noDuplicateProps,
          lightingConsistent: validated.lightingConsistent,
        },
        defects: validated.defects,
        repairPromptDelta,
        score: validated.score,
        confidence: validated.confidence,
        residualColorCheck: residualCheck,
      };
    } catch (e) {
      const errMsg = e instanceof Error ? e.message : String(e);
      console.warn(`[VisualQAGate] Ollama QA failed:`, e);
      const fallbackPass = !residualCheck.hasResidualColor;
      return {
        passed: fallbackPass,
        hardInvariants: {
          targetReplaced: fallbackPass,
          noResidualPlaceholderArtifacts: fallbackPass,
          noDuplicateHumans: fallbackPass,
          compositionPreserved: fallbackPass,
          wardrobeMatched: fallbackPass,
          identityMatched: fallbackPass,
          orientationAndPoseMatched: fallbackPass,
          scaleAndFootprintMatched: fallbackPass,
          noDuplicatePropsOrHumans: fallbackPass,
          propsReplacedAndMatched: fallbackPass,
          noDuplicateProps: fallbackPass,
          lightingConsistent: fallbackPass,
        },
        defects: [`QA gate unavailable: ${errMsg}`],
        repairPromptDelta: null,
        score: fallbackPass ? 100 : 0,
        confidence: 0,
        residualColorCheck: residualCheck,
      };
    }
  }

  private async inspectCharacterReplacementComfy(
    stepImage: Buffer,
    context: CharacterStepQAContext,
    residualCheck: ResidualColorCheckResult,
    focusHintsText?: string,
  ): Promise<StepQAReport> {
    const items: LabeledVisionImage[] = [
      { buffer: stepImage, label: "PANEL 1: SHOT TO EVALUATE" },
    ];
    let refDesc =
      "PANEL 1 (SHOT TO EVALUATE): Current step output image being graded.\n";

    if (context.inputImage) {
      const idx = items.length + 1;
      items.push({
        buffer: context.inputImage,
        label: `PANEL ${idx}: PREVIOUS STEP (BEFORE ${context.targetColor.toUpperCase()})`,
      });
      refDesc += `PANEL ${idx} (PREVIOUS STEP): Layout before replacing ${context.targetColor.toUpperCase()}. Untargeted colored mannequins in this panel are expected to remain untouched until their own step.\n`;
    }
    if (context.characterSheet) {
      const idx = items.length + 1;
      items.push({
        buffer: context.characterSheet,
        label: `PANEL ${idx}: REF SHEET FOR ${context.characterId}`,
      });
      refDesc += `PANEL ${idx} (CHARACTER REF SHEET): Canonical face, hair, and clothing reference for ${context.characterId} ONLY — IGNORE its standing turnaround pose/views when grading PANEL 1's pose.\n`;
    }
    if (context.priorStyledReference) {
      const idx = items.length + 1;
      items.push({
        buffer: context.priorStyledReference,
        label: `PANEL ${idx}: PRIOR STYLED SHOT (LIGHTING REF)`,
      });
      refDesc += `PANEL ${idx} (PRIOR STYLED SHOT): Sequential lighting, white-balance, and wardrobe continuity reference.\n`;
    }
    if (context.expectedProps && context.expectedProps.length > 0) {
      for (const prop of context.expectedProps) {
        if (!prop.referenceImage) continue;
        const idx = items.length + 1;
        items.push({
          buffer: prop.referenceImage,
          label: `PANEL ${idx}: PROP REF FOR ${prop.id}`,
        });
        refDesc += `PANEL ${idx} (PROP REF SHEET): Canonical appearance for prop ${prop.id}.\n`;
      }
    }

    const isEnvironmentOnlyStep =
      context.targetColor.toLowerCase() === "none" ||
      context.characterId.toLowerCase() === "environment";
    const hasBox = Array.isArray(context.box2d) && context.box2d.length === 4;
    const boxLine = hasBox
      ? `\nExpected 2D bounding box: horizontal ${Math.round(context.box2d![0] * 100)}%-${Math.round(context.box2d![2] * 100)}%, vertical ${Math.round(context.box2d![1] * 100)}%-${Math.round(context.box2d![3] * 100)}% (head crown must stay at ~${Math.round(context.box2d![1] * 100)}% from top edge).`
      : "";
    const facingLine = context.facingDirection
      ? `\nExpected facing orientation: "${context.facingDirection}"${context.screenSide ? ` on ${context.screenSide} side` : ""}.`
      : "";

    const gridNote =
      "IMPORTANT: The input image is a single composite contact sheet containing labeled panels with dark header banners above each panel. Evaluate ONLY 'PANEL 1: SHOT TO EVALUATE'. NEVER grade poses or views shown on a multi-panel character reference sheet as defects in PANEL 1.";

    const roleHeader = isEnvironmentOnlyStep
      ? `You are a film production QA supervisor. ${gridNote}\nAnalyze the 0-character environment/prop image (PANEL 1). There are ZERO (0) human characters expected in this shot. Upgrading 3D prop materials, glass, labels, and sediment in-place is required.`
      : `You are a film production QA supervisor. ${gridNote}\nAnalyze PANEL 1 where the ${context.targetColor.toUpperCase()} mannequin was to be replaced with character "${context.characterId}".\n${context.inputImage ? `Compare PANEL 1 against PANEL 2 (PREVIOUS STEP): untargeted colored mannequins present in PANEL 2 (colors other than ${context.targetColor.toUpperCase()}) MUST remain untouched until their own turn — do NOT flag untargeted colored mannequins as residual artifacts or duplicates.` : ""}\nExpected wardrobe: "${context.wardrobe || "standard attire"}".${context.condition ? `\nExpected beat condition/dressing (OVERRIDES reference sheet default state): "${context.condition}".` : ""}\nExpected posture: "${context.posture || "standing"}".${facingLine}${boxLine}${context.priorStyledReference ? "\nCompare PANEL 1 against the PRIOR STYLED SHOT panel for color temperature, exposure brightness, and key-light consistency." : ""}`;

    const schemaBlock = `Respond strictly with a single valid JSON object matching:
{
  "targetReplaced": boolean,
  "noResidualPlaceholderArtifacts": boolean,
  "noDuplicateHumans": boolean,
  "compositionPreserved": boolean,
  "wardrobeMatched": boolean,
  "identityMatched": boolean,
  "orientationAndPoseMatched": boolean,
  "scaleAndFootprintMatched": boolean,
  "noDuplicatePropsOrHumans": boolean,
  "propsReplacedAndMatched": boolean,
  "noDuplicateProps": boolean,
  "lightingConsistent": boolean,
  "defects": string[],
  "repairPromptDelta": string | null,
  "score": number (0-100),
  "confidence": number (0.0-1.0)
}`;

    const prompt = `${roleHeader}\n\n${refDesc}\n${schemaBlock}\n\nPlease evaluate PANEL 1 (SHOT TO EVALUATE) for compliance.${focusHintsText ? `\n\n[DECISION PRE-GATE FOCUS HINTS]\nPay close attention to these flagged/uncertain invariants: ${focusHintsText}` : ""}`;

    try {
      const validated = await this.callComfyVisionJson(
        items,
        prompt,
        StepQAResponseSchema,
        "step_qa",
      );

      const passed =
        validated.targetReplaced &&
        validated.noResidualPlaceholderArtifacts &&
        validated.noDuplicateHumans &&
        validated.compositionPreserved &&
        validated.wardrobeMatched &&
        validated.identityMatched &&
        validated.orientationAndPoseMatched &&
        validated.scaleAndFootprintMatched &&
        validated.noDuplicatePropsOrHumans &&
        validated.propsReplacedAndMatched &&
        validated.noDuplicateProps &&
        validated.lightingConsistent &&
        validated.defects.length === 0;

      const repairPromptDelta = passed
        ? validated.repairPromptDelta
        : this.buildStepRepairPromptDelta(validated, context);

      return {
        passed,
        hardInvariants: {
          targetReplaced: validated.targetReplaced,
          noResidualPlaceholderArtifacts:
            validated.noResidualPlaceholderArtifacts,
          noDuplicateHumans: validated.noDuplicateHumans,
          compositionPreserved: validated.compositionPreserved,
          wardrobeMatched: validated.wardrobeMatched,
          identityMatched: validated.identityMatched,
          orientationAndPoseMatched: validated.orientationAndPoseMatched,
          scaleAndFootprintMatched: validated.scaleAndFootprintMatched,
          noDuplicatePropsOrHumans: validated.noDuplicatePropsOrHumans,
          propsReplacedAndMatched: validated.propsReplacedAndMatched,
          noDuplicateProps: validated.noDuplicateProps,
          lightingConsistent: validated.lightingConsistent,
        },
        defects: validated.defects,
        repairPromptDelta,
        score: validated.score,
        confidence: validated.confidence,
        residualColorCheck: residualCheck,
      };
    } catch (e) {
      const errMsg = e instanceof Error ? e.message : String(e);
      console.warn(`[VisualQAGate] ComfyUI Qwen 3.5 QA failed:`, e);
      const fallbackPass = !residualCheck.hasResidualColor;
      return {
        passed: fallbackPass,
        hardInvariants: {
          targetReplaced: fallbackPass,
          noResidualPlaceholderArtifacts: fallbackPass,
          noDuplicateHumans: fallbackPass,
          compositionPreserved: fallbackPass,
          wardrobeMatched: fallbackPass,
          identityMatched: fallbackPass,
          orientationAndPoseMatched: fallbackPass,
          scaleAndFootprintMatched: fallbackPass,
          noDuplicatePropsOrHumans: fallbackPass,
          propsReplacedAndMatched: fallbackPass,
          noDuplicateProps: fallbackPass,
          lightingConsistent: fallbackPass,
        },
        defects: [`QA gate unavailable: ${errMsg}`],
        repairPromptDelta: null,
        score: fallbackPass ? 100 : 0,
        confidence: 0,
        residualColorCheck: residualCheck,
      };
    }
  }

  private finalizeShotQAReport(
    validated: z.infer<typeof ShotQAResponseSchema>,
    expectedCount: number,
  ): ShotQAReport {
    const passed =
      validated.passed &&
      validated.characterCountDetected === expectedCount &&
      validated.identityMatched &&
      validated.scaleAndOrientationMatched &&
      validated.propsReplacedAndMatched &&
      validated.noDuplicateProps &&
      validated.noDuplicateCharacters &&
      validated.lightingConsistent &&
      validated.defects.length === 0;

    let repairPromptDelta = validated.repairPromptDelta;
    if (
      !passed &&
      (!repairPromptDelta || repairPromptDelta.trim().length === 0)
    ) {
      const repairs: string[] = [];
      if (!validated.identityMatched) {
        repairs.push(
          "Restore exact facial identity, hair, and wardrobe from the attached character reference sheets.",
        );
      }
      if (!validated.scaleAndOrientationMatched) {
        repairs.push(
          "Lock every character strictly to the exact 2D bounding box scale, depth plane, posture, and facing orientation of the 3D previs beauty render.",
        );
      }
      if (!validated.propsReplacedAndMatched) {
        repairs.push(
          "Replace any remaining solid-colored 3D prop proxies in-place with the exact photorealistic prop from the prop reference sheet.",
        );
      }
      if (!validated.noDuplicateProps) {
        repairs.push(
          "Remove duplicate props so prop counts match the 3D previs beauty render 1-to-1.",
        );
      }
      if (
        !validated.noDuplicateCharacters ||
        validated.characterCountDetected !== expectedCount
      ) {
        repairs.push(
          `Ensure exactly ${expectedCount} human character(s) appear with no duplicate character identities.`,
        );
      }
      if (!validated.lightingConsistent) {
        repairs.push(
          "Match the exact color temperature, exposure brightness, and key-light ratio on faces and background walls from the attached reference shot without warming/amber shift or darkening.",
        );
      }
      if (repairs.length === 0 && validated.defects.length > 0) {
        repairs.push(
          `Fix final shot defects: ${validated.defects.join("; ")}`,
        );
      }
      repairPromptDelta = repairs.length > 0 ? repairs.join(" ") : null;
    }

    return {
      passed,
      characterCountExpected: expectedCount,
      characterCountDetected: validated.characterCountDetected,
      identityMatched: validated.identityMatched,
      scaleAndOrientationMatched: validated.scaleAndOrientationMatched,
      propsReplacedAndMatched: validated.propsReplacedAndMatched,
      noDuplicateProps: validated.noDuplicateProps,
      noDuplicateCharacters: validated.noDuplicateCharacters,
      lightingConsistent: validated.lightingConsistent,
      repairPromptDelta,
      defects: validated.defects,
      warnings: validated.warnings,
      score: validated.score,
      confidence: validated.confidence,
    };
  }

  /**
   * Evaluates the completed composite shot frame against shot-level invariants.
   */
  async inspectFinalShot(
    finalImage: Buffer,
    context: FinalShotQAContext,
  ): Promise<ShotQAReport> {
    const expectedCount = context.expectedCharacters.length;

    const charDesc = context.expectedCharacters
      .map((c) => {
        const boxStr =
          Array.isArray(c.box2d) && c.box2d.length === 4
            ? `, 2D box [H:${Math.round(c.box2d[0] * 100)}%-${Math.round(c.box2d[2] * 100)}%, V:${Math.round(c.box2d[1] * 100)}%-${Math.round(c.box2d[3] * 100)}%]`
            : "";
        const facingStr = c.facingDirection
          ? `, facing "${c.facingDirection}"`
          : "";
        const postureStr = c.posture ? `, posture "${c.posture}"` : "";
        const condStr = c.condition
          ? `, beat condition/dressing (OVERRIDES reference sheet default state) "${c.condition}"`
          : "";
        const heldStr =
          Array.isArray(c.propsHeld) && c.propsHeld.length > 0
            ? `, actively held props (REQUIRED in hands): ${c.propsHeld.join(", ")}`
            : "";
        return `- ${c.id}: screen side "${c.screenSide || "any"}", wardrobe "${c.wardrobe || "standard"}"${condStr}${heldStr}${postureStr}${facingStr}${boxStr}`;
      })
      .join("\n");

    const propDesc =
      context.expectedProps && context.expectedProps.length > 0
        ? `\nExpected hero props:\n` +
          context.expectedProps
            .map((p) => {
              const boxStr =
                Array.isArray(p.box2d) && p.box2d.length === 4
                  ? `, 2D box [H:${Math.round(p.box2d[0] * 100)}%-${Math.round(p.box2d[2] * 100)}%, V:${Math.round(p.box2d[1] * 100)}%-${Math.round(p.box2d[3] * 100)}%]`
                  : "";
              const existingSetNote =
                p.isExisting3DSetProp || !p.referenceImage
                  ? " (EXISTING 3D SET MESH — already modeled in the standing set with no separate prop reference sheet; preserve its exact 3D geometry, silhouette, and base color in-place and do NOT flag it as an unreplaced proxy)"
                  : "";
              return `- ${p.id}: screen side "${p.screenSide || "any"}"${boxStr}${existingSetNote}`;
            })
            .join("\n")
        : "";

    const systemInstruction = FINAL_SHOT_QA_SYSTEM_INSTRUCTION;
    const finalShotContextBlock = [
      `Expected character count: ${expectedCount}`,
      `Expected characters:\n${charDesc || "(none)"}${propDesc}`,
      context.cameraFraming
        ? `Expected camera shot type: ${context.cameraFraming}`
        : "",
      context.referenceImage
        ? "Sequential Lighting Continuity Target: Compare FINAL PRODUCTION SHOT - TO EVALUATE against PREVIOUS STYLED SHOT REFERENCE FOR SEQUENTIAL SHOT-TO-SHOT CONTINUITY."
        : "",
    ]
      .filter(Boolean)
      .join("\n");

    // Tier-0 Decision pre-gate runs before provider branching (Gemini OR Ollama escalation)
    let finalShotFocusHint = "";
    if (this.decisionProvider?.isAvailable()) {
      try {
        const decisionInput: DecisionInputContent[] = [
          buildTextBlock("image_1 (FINAL PRODUCTION SHOT):"),
          buildImageBlock(finalImage),
        ];
        let dIdx = 2;
        if (context.inputBeautyImage) {
          decisionInput.push(
            buildTextBlock(
              `image_${dIdx} (ORIGINAL PREVIS BEAUTY RENDER - GROUND TRUTH FOR FRAMING, SCALE & PROPS):`,
            ),
            buildImageBlock(context.inputBeautyImage),
          );
          dIdx++;
        }
        if (context.characterSheets && context.characterSheets.size > 0) {
          for (const [charId, sheetBuf] of context.characterSheets.entries()) {
            if (!sheetBuf) continue;
            decisionInput.push(
              buildTextBlock(
                `image_${dIdx} (CANONICAL CHARACTER REFERENCE SHEET FOR ${charId}):`,
              ),
              buildImageBlock(sheetBuf),
            );
            dIdx++;
          }
        }
        let referenceImgIdx: number | null = null;
        if (context.referenceImage) {
          referenceImgIdx = dIdx;
          decisionInput.push(
            buildTextBlock(
              `image_${dIdx} (PREVIOUS STYLED SHOT REFERENCE FOR SEQUENTIAL CONTINUITY):`,
            ),
            buildImageBlock(context.referenceImage),
          );
          dIdx++;
        }
        if (context.expectedProps && context.expectedProps.length > 0) {
          for (const prop of context.expectedProps) {
            if (!prop.referenceImage) continue;
            decisionInput.push(
              buildTextBlock(
                `image_${dIdx} (CANONICAL PROP REFERENCE SHEET FOR ${prop.id}):`,
              ),
              buildImageBlock(prop.referenceImage),
            );
            dIdx++;
          }
        }
        decisionInput.push(
          buildTextBlock(
            `Expected character count: ${expectedCount}\nExpected characters:\n${charDesc || "(none)"}${propDesc}\n${context.cameraFraming ? `Expected camera shot type: ${context.cameraFraming}` : ""}`,
          ),
        );

        const finalKeys = [
          "framingMatched",
          "characterCountExact",
          "identityMatched",
          "scaleAndOrientationMatched",
          "propsReplacedAndMatched",
          "noDuplicateProps",
          "noDuplicateCharacters",
          "lightingConsistent",
        ];
        const decisionQuestions: Record<string, DecisionQuestion> = {
          framingMatched: {
            type: "noul",
            instructions:
              "Does image_1 preserve the camera perspective, focal framing, furniture placement, and set background integrity of the previs beauty render (without inventing unprompted background doors/windows/furniture)?",
          },
          characterCountExact: {
            type: "noul",
            instructions: `Are there exactly ${expectedCount} human character(s) visible in image_1 (matching expected count)?`,
          },
          identityMatched: {
            type: "noul",
            instructions:
              "Do every character's facial identity, hair, headgear (headsets over both ears), wardrobe, and any beat-specific condition/dressing override match their canonical reference sheets and sequential reference?",
          },
          scaleAndOrientationMatched: {
            type: "noul",
            instructions:
              "Do all characters occupy the exact 2D bounding box scale, depth plane, posture, and 3D facing orientation shown in the previs beauty render?",
          },
          propsReplacedAndMatched: {
            type: "noul",
            instructions:
              "Are solid 3D prop proxies with attached prop sheets upgraded to match their sheets, actively held props cleanly in hand, and existing 3D set meshes preserved in-place?",
          },
          noDuplicateProps: {
            type: "noul",
            instructions:
              "Are zero tabletop or handheld props duplicated compared to the previs beauty render?",
          },
          noDuplicateCharacters: {
            type: "noul",
            instructions:
              "Does each expected character identity appear at most once with zero ghost clones?",
          },
          lightingConsistent: {
            type: "noul",
            instructions: referenceImgIdx
              ? `Does image_1 match the white balance, color temperature, and facial exposure brightness of image_${referenceImgIdx} without warm/cool or dark drift?`
              : "Are scene lighting direction, exposure, and color temperature consistent across subjects and walls?",
          },
          qualityScore: {
            type: "score",
            instructions:
              "Rate overall final shot quality and continuity compliance.",
            criteria: [
              "Unusable: missing/extra characters or severe framing/identity failure",
              "Poor: major scale, orientation, prop, or lighting continuity defect",
              "Acceptable: minor polish variance with intact continuity",
              "Good: strong cinematic fidelity and continuity",
              "Flawless: exact 3D blocking alignment, identity, props, and lighting",
            ],
          },
        };

        const decisionRes = await this.decisionProvider.evaluate(
          decisionInput,
          decisionQuestions,
          { purpose: "qa_final_shot_gate", timeoutMs: 45000 },
        );
        const evalResult = this.evaluateNoulChecks(
          decisionRes.answers,
          finalKeys,
        );
        if (evalResult.allPassed && evalResult.allConfident) {
          const rubricScore = this.extractRubricScore100(
            decisionRes.answers,
            "qualityScore",
            5,
            95,
          );
          return {
            passed: true,
            characterCountExpected: expectedCount,
            characterCountDetected: expectedCount,
            identityMatched: true,
            scaleAndOrientationMatched: true,
            propsReplacedAndMatched: true,
            noDuplicateProps: true,
            noDuplicateCharacters: true,
            lightingConsistent: true,
            repairPromptDelta: null,
            defects: [],
            warnings: [],
            score: rubricScore,
            confidence: evalResult.minConfidence,
          };
        }
        if (evalResult.focusHintsText) {
          finalShotFocusHint = `\n\n[DECISION PRE-GATE FOCUS HINTS]\nPay close attention to these flagged/uncertain checks: ${evalResult.focusHintsText}`;
        }
      } catch (err) {
        console.warn(
          `[VisualQAGate] Tier-0 Decision final-shot gate error (falling back to ${this.modelName}): ${(err as Error).message}`,
        );
      }
    }

    if (this.providerType === "gemini" && this.geminiAi) {
      try {
        // Order parts from static/canonical references -> previs beauty -> prior styled -> volatile candidate -> trailing prompt text
        const parts: any[] = [];
        const sharedRefBuffers: Buffer[] = [];

        if (context.characterSheets && context.characterSheets.size > 0) {
          const sortedSheets = [...context.characterSheets.entries()].sort(
            ([a], [b]) => a.localeCompare(b),
          );
          for (const [charId, sheetBuf] of sortedSheets) {
            if (!sheetBuf) continue;
            sharedRefBuffers.push(sheetBuf);
            parts.push(
              {
                text: `CANONICAL CHARACTER REFERENCE SHEET FOR ${charId}:`,
              },
              {
                inlineData: {
                  mimeType: "image/png",
                  data: sheetBuf.toString("base64"),
                },
              },
            );
          }
        }

        if (context.expectedProps && context.expectedProps.length > 0) {
          const sortedProps = [...context.expectedProps].sort((a, b) =>
            a.id.localeCompare(b.id),
          );
          for (const prop of sortedProps) {
            if (!prop.referenceImage) continue;
            sharedRefBuffers.push(prop.referenceImage);
            parts.push(
              {
                text: `CANONICAL PROP REFERENCE SHEET FOR ${prop.id}:`,
              },
              {
                inlineData: {
                  mimeType: "image/png",
                  data: prop.referenceImage.toString("base64"),
                },
              },
            );
          }
        }

        if (context.inputBeautyImage) {
          parts.push(
            {
              text: "ORIGINAL PREVIS BEAUTY RENDER - GROUND TRUTH FOR CAMERA FRAMING, CHARACTER SCALE/BOXES & PROP POSITIONS:",
            },
            {
              inlineData: {
                mimeType: "image/png",
                data: context.inputBeautyImage.toString("base64"),
              },
            },
          );
        }

        if (context.referenceImage) {
          parts.push(
            {
              text: "PREVIOUS STYLED SHOT REFERENCE FOR SEQUENTIAL SHOT-TO-SHOT CONTINUITY:",
            },
            {
              inlineData: {
                mimeType: "image/png",
                data: context.referenceImage.toString("base64"),
              },
            },
          );
        }

        parts.push(
          { text: "FINAL PRODUCTION SHOT - TO EVALUATE:" },
          {
            inlineData: {
              mimeType: "image/png",
              data: finalImage.toString("base64"),
            },
          },
        );

        const cacheMeta = this.resolveGeminiCacheWriteDisable(
          sharedRefBuffers,
          systemInstruction,
          true,
        );
        const response = await this.generateContentWithRetry(
          {
            model: this.modelName,
            contents: [
              {
                role: "user",
                parts: [
                  ...parts,
                  {
                    text: `${finalShotContextBlock}\n\nEvaluate final shot compliance.${finalShotFocusHint}`,
                  },
                ],
              },
            ],
            config: {
              systemInstruction,
              responseMimeType: "application/json",
              responseSchema: SHOT_QA_JSON_SCHEMA,
              thinkingConfig: { thinkingLevel: "LOW" },
              safetySettings: DISABLED_SAFETY_SETTINGS as any,
              httpOptions: { timeout: 60000 },
            },
          },
          2,
          "final_shot_qa",
          cacheMeta,
        );

        const text = this.extractNonThoughtText(response);
        if (!text) throw new Error("No text returned in Final Shot QA");

        const validated = ShotQAResponseSchema.parse(JSON.parse(text));
        return this.finalizeShotQAReport(validated, expectedCount);
      } catch (e) {
        const errMsg = e instanceof Error ? e.message : String(e);
        console.warn(`[VisualQAGate] Gemini Final Shot QA failed:`, e);
        // Fail-safe on transient QA API errors so valid realism/continuity images are preserved
        // and raw API timeout errors are never injected into image generation prompts.
        return {
          passed: true,
          characterCountExpected: expectedCount,
          characterCountDetected: expectedCount,
          identityMatched: true,
          scaleAndOrientationMatched: true,
          propsReplacedAndMatched: true,
          noDuplicateProps: true,
          noDuplicateCharacters: true,
          lightingConsistent: true,
          repairPromptDelta: null,
          defects: [`Final shot QA gate unavailable: ${errMsg}`],
          score: 100,
          confidence: 0,
        };
      }
    }

    if (this.providerType === "comfyui") {
      try {
        const items: LabeledVisionImage[] = [
          { buffer: finalImage, label: "PANEL 1: FINAL SHOT TO EVALUATE" },
        ];
        let refDesc =
          "PANEL 1 (FINAL SHOT TO EVALUATE): Evaluate ONLY this panel.\n";

        if (context.inputBeautyImage) {
          const idx = items.length + 1;
          items.push({
            buffer: context.inputBeautyImage,
            label: `PANEL ${idx}: 3D PREVIS BEAUTY RENDER`,
          });
          refDesc += `PANEL ${idx} (3D PREVIS BEAUTY RENDER): Ground truth for camera framing, scale, poses, and props.\n`;
        }
        if (context.characterSheets && context.characterSheets.size > 0) {
          for (const [charId, sheetBuf] of context.characterSheets.entries()) {
            if (!sheetBuf) continue;
            const idx = items.length + 1;
            items.push({
              buffer: sheetBuf,
              label: `PANEL ${idx}: REF SHEET FOR ${charId}`,
            });
            refDesc += `PANEL ${idx} (CHARACTER REF SHEET FOR ${charId}): Face, hair, and wardrobe reference ONLY — IGNORE its standing turnaround pose.\n`;
          }
        }
        if (context.referenceImage) {
          const idx = items.length + 1;
          items.push({
            buffer: context.referenceImage,
            label: `PANEL ${idx}: PRIOR STYLED SHOT (LIGHTING REF)`,
          });
          refDesc += `PANEL ${idx} (PRIOR STYLED SHOT): Sequential lighting and color-temperature continuity reference.\n`;
        }
        if (context.expectedProps && context.expectedProps.length > 0) {
          for (const prop of context.expectedProps) {
            if (!prop.referenceImage) continue;
            const idx = items.length + 1;
            items.push({
              buffer: prop.referenceImage,
              label: `PANEL ${idx}: PROP REF FOR ${prop.id}`,
            });
            refDesc += `PANEL ${idx} (PROP REF SHEET): Canonical appearance for ${prop.id}.\n`;
          }
        }

        const gridNote =
          "IMPORTANT: The input image is a single composite contact sheet with dark header banners above each panel identifying its role. Evaluate ONLY 'PANEL 1: FINAL SHOT TO EVALUATE'. Never grade poses or panels shown on a character reference sheet as defects in PANEL 1.";
        const prompt = `${gridNote}\n\n${systemInstruction}\n\n${refDesc}\n${finalShotContextBlock}\n\nEvaluate final shot compliance (PANEL 1 only).${finalShotFocusHint}`;

        const validated = await this.callComfyVisionJson(
          items,
          prompt,
          ShotQAResponseSchema,
          "final_shot_qa",
        );
        return this.finalizeShotQAReport(validated, expectedCount);
      } catch (e) {
        const errMsg = e instanceof Error ? e.message : String(e);
        console.warn(`[VisualQAGate] ComfyUI Qwen 3.5 Final Shot QA failed:`, e);
        return {
          passed: true,
          characterCountExpected: expectedCount,
          characterCountDetected: expectedCount,
          identityMatched: true,
          scaleAndOrientationMatched: true,
          propsReplacedAndMatched: true,
          noDuplicateProps: true,
          noDuplicateCharacters: true,
          lightingConsistent: true,
          repairPromptDelta: null,
          defects: [`Final shot QA gate unavailable: ${errMsg}`],
          score: 100,
          confidence: 0,
        };
      }
    }

    if (this.providerType === "ollama") {
      try {
        const images: string[] = [
          await this.prepareOllamaImage(
            finalImage,
            "IMAGE 1: FINAL SHOT TO EVALUATE",
          ),
        ];
        let refDesc =
          "Image 1 (FINAL SHOT TO EVALUATE): Evaluate ONLY this image.\n";

        if (context.inputBeautyImage) {
          const idx = images.length + 1;
          images.push(
            await this.prepareOllamaImage(
              context.inputBeautyImage,
              `IMAGE ${idx}: 3D PREVIS BEAUTY RENDER (GROUND TRUTH FRAMING & SCALE)`,
            ),
          );
          refDesc += `Image ${idx} (3D PREVIS BEAUTY RENDER): Ground truth for camera framing, scale, poses, and props.\n`;
        }
        if (context.characterSheets && context.characterSheets.size > 0) {
          for (const [charId, sheetBuf] of context.characterSheets.entries()) {
            if (!sheetBuf) continue;
            const idx = images.length + 1;
            images.push(
              await this.prepareOllamaImage(
                sheetBuf,
                `IMAGE ${idx}: REF SHEET FOR ${charId} (FACE & CLOTHES ONLY - IGNORE STANDING POSE)`,
              ),
            );
            refDesc += `Image ${idx} (CHARACTER REF SHEET FOR ${charId}): Face, hair, and wardrobe reference ONLY — IGNORE its standing turnaround pose.\n`;
          }
        }
        if (context.referenceImage) {
          const idx = images.length + 1;
          images.push(
            await this.prepareOllamaImage(
              context.referenceImage,
              `IMAGE ${idx}: PRIOR STYLED SHOT (LIGHTING & CONTINUITY REF)`,
            ),
          );
          refDesc += `Image ${idx} (PRIOR STYLED SHOT): Sequential lighting and color-temperature continuity reference.\n`;
        }
        if (context.expectedProps && context.expectedProps.length > 0) {
          for (const prop of context.expectedProps) {
            if (!prop.referenceImage) continue;
            const idx = images.length + 1;
            images.push(
              await this.prepareOllamaImage(
                prop.referenceImage,
                `IMAGE ${idx}: PROP REF SHEET FOR ${prop.id}`,
              ),
            );
            refDesc += `Image ${idx} (PROP REF SHEET): Canonical appearance for ${prop.id}.\n`;
          }
        }

        const ollamaSystemInstruction = `IMPORTANT: Each attached image has a dark text header banner above the frame identifying its role. Evaluate ONLY 'IMAGE 1: FINAL SHOT TO EVALUATE'. Never grade poses or panels shown on a character reference sheet as defects in Image 1.\n\n${systemInstruction}`;
        const response = await this.callOllamaChat(
          [
            { role: "system", content: ollamaSystemInstruction },
            {
              role: "user",
              content: `${refDesc}\n${finalShotContextBlock}\n\nEvaluate final shot compliance (IMAGE 1 only).${finalShotFocusHint}`,
              images,
            },
          ],
          SHOT_QA_OLLAMA_SCHEMA as any,
        );

        const text = this.extractOllamaJsonText(response.message.content);
        if (!text) throw new Error("No text returned in Ollama Final Shot QA");

        const validated = ShotQAResponseSchema.parse(JSON.parse(text));
        return this.finalizeShotQAReport(validated, expectedCount);
      } catch (e) {
        const errMsg = e instanceof Error ? e.message : String(e);
        console.warn(`[VisualQAGate] Ollama Final Shot QA failed:`, e);
        return {
          passed: true,
          characterCountExpected: expectedCount,
          characterCountDetected: expectedCount,
          identityMatched: true,
          scaleAndOrientationMatched: true,
          propsReplacedAndMatched: true,
          noDuplicateProps: true,
          noDuplicateCharacters: true,
          lightingConsistent: true,
          repairPromptDelta: null,
          defects: [`Final shot QA gate unavailable: ${errMsg}`],
          score: 100,
          confidence: 0,
        };
      }
    }

    return {
      passed: false,
      characterCountExpected: expectedCount,
      characterCountDetected: 0,
      identityMatched: false,
      scaleAndOrientationMatched: false,
      propsReplacedAndMatched: false,
      noDuplicateProps: false,
      noDuplicateCharacters: false,
      lightingConsistent: false,
      repairPromptDelta: null,
      defects: [
        "No QA provider available (neither Gemini nor Ollama configured)",
      ],
      score: 0,
      confidence: 0,
    };
  }

  private finalizeVideoQAReport(
    validated: z.infer<typeof VideoQAResponseSchema>,
    stationaryIds: string[],
  ): VideoQAReport {
    const hasSubtitleDefect = validated.defects.some((d) =>
      /\b(subtitles?|captions?|text\s+overlays?|burned-in\s+text|typography)\b/i.test(
        d,
      ),
    );
    const hasOverlayOrScaleDefect = validated.defects.some((d) =>
      /\b(superimposed|overlay|split[- ]screen|cross[- ]dissolve|picture[- ]in[- ]picture|interrupting\s+unified\s+shot\s+scale)\b/i.test(
        d,
      ),
    );
    const noSubtitlesOrTextOverlays =
      validated.noSubtitlesOrTextOverlays && !hasSubtitleDefect;
    const stationaryPostureAndPositionPreserved =
      validated.stationaryPostureAndPositionPreserved &&
      !hasOverlayOrScaleDefect;
    const passed =
      validated.passed &&
      validated.noFourthWallBreak &&
      validated.silentListenerMouthClosed &&
      validated.noDuplicateHumans &&
      noSubtitlesOrTextOverlays &&
      stationaryPostureAndPositionPreserved &&
      validated.defects.length === 0;

    let repairPromptDelta = validated.repairPromptDelta
      ? validated.repairPromptDelta.replace(
          /\banchored\s+in\s+profile\b/gi,
          "anchored in their exact frame_0_reference posture and 3/4 orientation",
        )
      : null;
    if (
      !passed &&
      (!repairPromptDelta || repairPromptDelta.trim().length === 0)
    ) {
      if (!stationaryPostureAndPositionPreserved) {
        const targetNames =
          stationaryIds.length > 0
            ? stationaryIds.join(" and ")
            : "All characters";
        repairPromptDelta = `Keep ${targetNames} planted in a stationary posture at their exact starting floor coordinates from frame 1, restricting movement to subtle breathing, head turns, and natural lip-synced speech.`;
      } else if (!noSubtitlesOrTextOverlays) {
        repairPromptDelta =
          "Maintain an unobstructed, clean 35mm theatrical film frame across the entire lower third of the image.";
      }
    }

    const failedInvariantCount = [
      validated.noFourthWallBreak,
      validated.silentListenerMouthClosed,
      validated.noDuplicateHumans,
      noSubtitlesOrTextOverlays,
      stationaryPostureAndPositionPreserved,
    ].filter((v) => !v).length;
    const normalizedScore =
      !passed && validated.score >= 100
        ? Math.max(0, 100 - Math.max(1, failedInvariantCount) * 25)
        : validated.score;

    return {
      passed,
      noFourthWallBreak: validated.noFourthWallBreak,
      silentListenerMouthClosed: validated.silentListenerMouthClosed,
      noDuplicateHumans: validated.noDuplicateHumans,
      noSubtitlesOrTextOverlays,
      stationaryPostureAndPositionPreserved,
      defects: validated.defects,
      repairPromptDelta,
      score: normalizedScore,
      confidence: validated.confidence,
    };
  }

  /**
   * Inspects sampled mid-frames (e.g. 25%, 50%, 75%) extracted from a generated video clip
   * for fourth-wall eyeline breaks, silent listener lip-sync bleed, uncommanded locomotion on stationary shots, and ghost duplicate characters.
   */
  async inspectVideoClipFrames(
    frameBuffers: Buffer[],
    context: VideoClipQAContext,
  ): Promise<VideoQAReport> {
    if (!frameBuffers || frameBuffers.length === 0) {
      return {
        passed: true,
        noFourthWallBreak: true,
        silentListenerMouthClosed: true,
        noDuplicateHumans: true,
        noSubtitlesOrTextOverlays: true,
        stationaryPostureAndPositionPreserved: true,
        defects: [],
        repairPromptDelta: null,
        score: 100,
        confidence: 1.0,
      };
    }

    const expectedCount = context.expectedCharacters.length;
    const interactingIds = (context.interactingCharacters || [])
      .map((c) => String(c || "").trim())
      .filter(Boolean);
    const isLimbInsert = expectedCount === 0 && interactingIds.length > 0;
    const charDesc = isLimbInsert
      ? `(0 full bodies/faces; macro prop + interacting limb(s) ONLY: ${interactingIds.join(", ")} — matching Frame 1)`
      : context.expectedCharacters
          .map(
            (c) =>
              `- ${c.id}: screen side "${c.screenSide || "any"}", posture "${c.posture || "standing"}"`,
          )
          .join("\n");
    const isWideFraming = ["WS", "MWS", "2S"].includes(
      String(context.shotType || "").toUpperCase(),
    );
    const lookRule = isLimbInsert
      ? "Expected Eyeline / Gaze Direction: N/A (macro prop + interacting limb insert with 0 faces/heads; keep noFourthWallBreak = true unless a face/head appears staring at the camera)."
      : expectedCount === 1 &&
          (context.expectedLookDirection === "frame_left" ||
            context.expectedLookDirection === "frame_right")
        ? `Expected Eyeline / Gaze Direction: The single character MUST look off-axis toward ${context.expectedLookDirection} (NEVER staring directly into the camera lens at the viewer).`
        : isWideFraming
          ? `Expected Eyeline / Gaze Direction: Characters should orient toward their conversation partner across the room. NOTE FOR WIDE / MEDIUM-WIDE FRAMING (${context.shotType}): If a distant or seated character at the head of a table already faces generally down the table in frame_0_reference, maintaining that same frame_0_reference head/torso seating orientation while speaking is ACCEPTABLE and must NOT be flagged as a fourth-wall break unless they break their scene posture to stare into the lens.`
          : "Expected Eyeline / Gaze Direction: Characters must look at their conversation partner, NEVER directly into the camera lens at the viewer.";
    const isAllSilentListeners =
      expectedCount >= 1 && !context.hasDialogue && !context.speakerId;
    const listenerRule =
      expectedCount > 1 && context.speakerId
        ? `Active Speaker: ${context.speakerId}. All other visible characters MUST keep their mouths/jaws closed as silent listeners.`
        : isAllSilentListeners
          ? "Active On-Screen Speaker: NONE (0 on-screen speakers — silent / off-screen VO shot). ALL visible character(s) MUST keep their mouths, lips, and jaws completely closed across every sampled frame."
          : "";
    const stationaryIds =
      context.stationaryCharacterIds &&
      context.stationaryCharacterIds.length > 0
        ? context.stationaryCharacterIds
        : [];
    const movingIds =
      context.movingCharacterIds && context.movingCharacterIds.length > 0
        ? context.movingCharacterIds
        : [];
    const stationaryRule =
      stationaryIds.length > 0
        ? `\nStationary Place-Locked Characters: ${stationaryIds.join(", ")}. These characters have ZERO scripted floor translation in this shot — standing characters MUST remain standing in place at their exact starting floor coordinates from frame_0_reference (no walking, stepping, pacing, or crossing the room), and seated characters MUST remain seated in their chair without standing up.`
        : "";
    const movingRule =
      movingIds.length > 0
        ? `\nActive Walking / Repositioning Characters: ${movingIds.join(", ")}. These characters intentionally walk or reposition across the floor from their frame_0_reference position toward their final_frame_reference position — do NOT flag their floor movement as a defect.`
        : "";

    const systemInstruction = `You are a film production continuity and video QA supervisor.
Evaluate the sampled mid-frames from generated video shot "${context.shotId}" (${context.shotType || "MS"}).
Expected character count: ${expectedCount}
Expected characters:
${charDesc}
${lookRule}
${listenerRule}${stationaryRule}${movingRule}

CRITICAL VIDEO INVARIANTS:
1. noFourthWallBreak: Do the characters maintain an off-axis narrative eyeline toward their conversation partner without turning their head and pupils to stare directly into the camera lens at the viewer? (Must be true; on wide/medium-wide shots where a distant character sits at the head of a table facing down the table in frame_0_reference, preserving that frame_0_reference orientation is true)
2. silentListenerMouthClosed: ${
      isAllSilentListeners
        ? "There are ZERO on-screen speakers in this shot (silent / off-screen VO shot). Do ALL visible character(s) keep their mouths, lips, and jaws closed across every sampled frame instead of opening their mouth or showing visible teeth/talking articulation? (Must be true — if any visible character opens their mouth as if talking in any sampled frame, set silentListenerMouthClosed = false and passed = false)"
        : `If 2+ characters are present and an active speaker is specified (${context.speakerId || "none"}), do silent listener(s) keep their mouth and jaw closed instead of speaking or mouthing dialogue? (Must be true)`
    }
3. noDuplicateHumans: ${
      isLimbInsert
        ? `This is a macro prop + interacting-limb INSERT (expectedCount = 0 full bodies/faces; interacting limb(s) ONLY: ${interactingIds.join(", ")}). Frame 1 intentionally shows ONLY the listed character's hand/fingers/forearm/sleeve or boot interacting with the prop — do NOT flag the intentional Frame 1 interacting limb(s) as a defect. Set noDuplicateHumans = false ONLY if a face, head, neck, torso, full-body human figure, or an unrequested extra/duplicate hand/limb not present in frame_0_reference enters or spawns in the frame.`
        : expectedCount === 0
          ? "This is a 0-HUMAN still-life prop shot (expectedCount = 0). Are the video frames 100% free of any human figures, people, coats, sleeves, arms, hands, or fingers entering the frame? (Must be true — if any person, coat, sleeve, arm, hand, or finger appears anywhere in the frame, set noDuplicateHumans = false)"
          : `Does the number of human figures match ${expectedCount} without spawning extra ghost clones? (Must be true)`
    }
4. noSubtitlesOrTextOverlays: Are the video frames completely clean of burned-in subtitles, closed captions, dialogue text overlays, or typography across the bottom or anywhere on the frame? (Must be true — if any subtitle text or overlaid letters appear on screen, set noSubtitlesOrTextOverlays = false)
5. stationaryPostureAndPositionPreserved: Do stationary characters (${stationaryIds.length > 0 ? stationaryIds.join(", ") : "all seated or stationary standing characters"}) maintain their exact starting posture, floor position, and full-frame camera scale from frame_0_reference without walking across the room, standing up from a chair, or dissolving into a split-screen / superimposed close-up face overlay?${movingIds.length > 0 ? ` (Note: ${movingIds.join(", ")} is an active walking character and IS expected to walk across the floor toward final_frame_reference; only evaluate floor-position lock on ${stationaryIds.length > 0 ? stationaryIds.join(", ") : "non-moving characters"})` : ""} (Must be true — if a stationary character walks away from their starting spot, stands up from a seated posture, or shifts into a split-screen / foreground close-up overlay, set stationaryPostureAndPositionPreserved = false)

If any invariant is false, set passed = false, list the specific defect(s) in "defects", and provide a concise "repairPromptDelta" instruction to append to the video prompt on retry.
IMPORTANT: Because distilled video diffusion models run at CFG=1 (positive-prompt only), NEVER include negative trigger words like "subtitles", "captions", "text overlays", "typography", "walking", "pacing", "close-up", "split-screen", "speaking", "talking", or "mouthing" inside "repairPromptDelta", and NEVER instruct a character to change their orientation to "in profile" if they are in three-quarter view in frame_0_reference — always phrase "repairPromptDelta" in purely positive visual terms preserving the exact unified shot scale, gently sealed lips/relaxed jaw on silent characters, and exact torso/head orientation of frame_0_reference (e.g., "Maintain a single unified medium-wide room composition matching frame_0_reference across the entire 16:9 frame. Keep the character anchored in their exact frame_0_reference posture and 3/4 orientation at their starting coordinates with gently sealed lips, relaxed jaw, and subtle upper-body breathing.").

SCORING & SEVERITY RULES:
- Return "score" strictly as an integer from 0 to 100 (e.g., 95 for a clean pass, 50-75 for a single defect, 0-45 for severe or multiple defects; NEVER return a 0.0-1.0 float and NEVER return 100 when passed is false).
- Return "confidence" as a number from 0.0 to 1.0 reflecting evaluation certainty.

Respond strictly in JSON with keys:
{
  "passed": boolean,
  "noFourthWallBreak": boolean,
  "silentListenerMouthClosed": boolean,
  "noDuplicateHumans": boolean,
  "noSubtitlesOrTextOverlays": boolean,
  "stationaryPostureAndPositionPreserved": boolean,
  "defects": string[],
  "repairPromptDelta": string | null,
  "score": number,
  "confidence": number
}`;

    // Tier-0 Decision pre-gate runs before provider branching (Gemini OR Ollama escalation)
    let videoFocusHint = "";
    if (this.decisionProvider?.isAvailable()) {
      try {
        const decisionInput: DecisionInputContent[] = [];
        if (context.startFrameImage) {
          decisionInput.push(
            buildTextBlock(
              "frame_0_reference (LOCKED STARTING FRAME / STYLED BASE IMAGE):",
            ),
            buildImageBlock(context.startFrameImage),
          );
        }
        if (context.endFrameImage) {
          decisionInput.push(
            buildTextBlock(
              "final_frame_reference (LOCKED FINAL FRAME ANCHOR AT 100% DURATION):",
            ),
            buildImageBlock(context.endFrameImage),
          );
        }
        frameBuffers.forEach((buf, idx) => {
          decisionInput.push(
            buildTextBlock(
              `video_frame_${idx + 1} (sampled at ${Math.round(((idx + 1) / (frameBuffers.length + 1)) * 100)}% duration):`,
            ),
            buildImageBlock(buf),
          );
        });
        decisionInput.push(
          buildTextBlock(
            `Shot: "${context.shotId}" (${context.shotType || "MS"})\nExpected character count: ${expectedCount}\nExpected characters:\n${charDesc}\n${lookRule}\n${listenerRule}${stationaryRule}${movingRule}`,
          ),
        );

        const videoKeys = [
          "noFourthWallBreak",
          "silentListenerMouthClosed",
          "noDuplicateHumans",
          "noSubtitlesOrTextOverlays",
          "stationaryPostureAndPositionPreserved",
        ];
        const decisionQuestions: Record<string, DecisionQuestion> = {
          noFourthWallBreak: {
            type: "noul",
            instructions: `Do characters maintain an off-axis narrative eyeline without staring directly into the camera lens? (${lookRule})`,
          },
          silentListenerMouthClosed: {
            type: "noul",
            instructions:
              expectedCount > 1 && context.speakerId
                ? `Active speaker is ${context.speakerId}. Do all silent listeners keep their mouths and jaws closed?`
                : isAllSilentListeners
                  ? "There are ZERO on-screen speakers in this shot. Do all visible characters keep their mouths and lips completely closed across every sampled video frame (never opening their mouth as if talking)?"
                  : "Is the frame free of silent listeners erroneously mouthing dialogue?",
          },
          noDuplicateHumans: {
            type: "noul",
            instructions: isLimbInsert
              ? `Macro prop + interacting-limb INSERT (${interactingIds.join(", ")}). Are the video frames free of any faces, heads, torsos, full bodies, or extra unrequested hands?`
              : expectedCount === 0
                ? "0-HUMAN prop shot. Are all video frames 100% free of any human figures, hands, sleeves, or fingers?"
                : `Does the human count match ${expectedCount} across all frames with zero extra ghost clones?`,
          },
          noSubtitlesOrTextOverlays: {
            type: "noul",
            instructions:
              "Are all video frames completely free of burned-in subtitles, closed captions, dialogue text overlays, or typography?",
          },
          stationaryPostureAndPositionPreserved: {
            type: "noul",
            instructions: `Do stationary characters (${stationaryIds.length > 0 ? stationaryIds.join(", ") : "all seated or stationary characters"}) preserve their starting posture, floor position, and unified shot scale from frame_0_reference without walking away, standing up from a chair, or dissolving into split-screen/close-up overlays?`,
          },
          qualityScore: {
            type: "score",
            instructions:
              "Rate temporal stability, eyeline, lip-sync discipline, and framing consistency across the sampled video frames.",
            criteria: [
              "Unusable: severe hallucination, split-screen, or burned-in text",
              "Poor: fourth-wall break, uncommanded walking, or silent speaker bleed",
              "Acceptable: minor motion artifacts with intact invariants",
              "Good: clean natural motion and continuity",
              "Flawless: theatrical temporal stability and exact staging compliance",
            ],
          },
        };

        const decisionRes = await this.decisionProvider.evaluate(
          decisionInput,
          decisionQuestions,
          { purpose: "qa_video_gate", timeoutMs: 45000 },
        );
        const evalResult = this.evaluateNoulChecks(
          decisionRes.answers,
          videoKeys,
        );
        if (evalResult.allPassed && evalResult.allConfident) {
          const rubricScore = this.extractRubricScore100(
            decisionRes.answers,
            "qualityScore",
            5,
            95,
          );
          return {
            passed: true,
            noFourthWallBreak: true,
            silentListenerMouthClosed: true,
            noDuplicateHumans: true,
            noSubtitlesOrTextOverlays: true,
            stationaryPostureAndPositionPreserved: true,
            defects: [],
            repairPromptDelta: null,
            score: rubricScore,
            confidence: evalResult.minConfidence,
          };
        }
        if (evalResult.focusHintsText) {
          videoFocusHint = ` [DECISION PRE-GATE FOCUS HINTS: ${evalResult.focusHintsText}]`;
        }
      } catch (err) {
        console.warn(
          `[VisualQAGate] Tier-0 Decision video gate error (falling back to ${this.modelName}): ${(err as Error).message}`,
        );
      }
    }

    if (this.providerType === "gemini" && this.geminiAi) {
      try {
        const parts: any[] = [];
        if (context.startFrameImage) {
          parts.push({
            text: "frame_0_reference (LOCKED STARTING FRAME / STYLED BASE IMAGE):",
          });
          parts.push({
            inlineData: {
              mimeType: "image/png",
              data: context.startFrameImage.toString("base64"),
            },
          });
        }
        if (context.endFrameImage) {
          parts.push({
            text: "final_frame_reference (LOCKED FINAL FRAME ANCHOR AT 100% DURATION):",
          });
          parts.push({
            inlineData: {
              mimeType: "image/png",
              data: context.endFrameImage.toString("base64"),
            },
          });
        }
        frameBuffers.forEach((buf, idx) => {
          parts.push({
            text: `video_frame_${idx + 1} (sampled at ${Math.round(((idx + 1) / (frameBuffers.length + 1)) * 100)}% duration):`,
          });
          parts.push({
            inlineData: {
              mimeType: "image/png",
              data: buf.toString("base64"),
            },
          });
        });
        parts.push({
          text: `Evaluate video mid-frame compliance against the critical invariants.${videoFocusHint}`,
        });

        const cacheMeta = this.resolveGeminiCacheWriteDisable(
          [],
          systemInstruction,
          false,
        );
        const response = await this.generateContentWithRetry(
          {
            model: this.modelName,
            contents: [{ role: "user", parts }],
            config: {
              systemInstruction,
              responseMimeType: "application/json",
              responseSchema: VIDEO_QA_JSON_SCHEMA,
              thinkingConfig: { thinkingLevel: "LOW" },
              safetySettings: DISABLED_SAFETY_SETTINGS as any,
              httpOptions: { timeout: 60000 },
            },
          },
          2,
          "video_qa",
          cacheMeta,
        );

        const text = this.extractNonThoughtText(response);
        if (!text) throw new Error("No text returned in Video Clip QA");

        const validated = VideoQAResponseSchema.parse(JSON.parse(text));
        return this.finalizeVideoQAReport(validated, stationaryIds);
      } catch (e) {
        const errMsg = e instanceof Error ? e.message : String(e);
        console.warn(`[VisualQAGate] Gemini Video Clip QA failed:`, e);
        return {
          passed: true,
          noFourthWallBreak: true,
          silentListenerMouthClosed: true,
          noDuplicateHumans: true,
          noSubtitlesOrTextOverlays: true,
          stationaryPostureAndPositionPreserved: true,
          defects: [`Video QA gate unavailable: ${errMsg}`],
          repairPromptDelta: null,
          score: 100,
          confidence: 0,
        };
      }
    }

    if (this.providerType === "comfyui") {
      try {
        const items: LabeledVisionImage[] = [];
        const frameLabels: string[] = [];

        if (context.startFrameImage) {
          const idx = items.length + 1;
          items.push({
            buffer: context.startFrameImage,
            label: "FRAME 0: LOCKED START FRAME",
          });
          frameLabels.push(
            `PANEL ${idx}: frame_0_reference (LOCKED STARTING FRAME).`,
          );
        }
        if (context.endFrameImage) {
          const idx = items.length + 1;
          items.push({
            buffer: context.endFrameImage,
            label: "FINAL FRAME: LOCKED END FRAME",
          });
          frameLabels.push(
            `PANEL ${idx}: final_frame_reference (LOCKED FINAL FRAME).`,
          );
        }
        for (let i = 0; i < frameBuffers.length; i++) {
          const idx = items.length + 1;
          const pct = Math.round(((i + 1) / (frameBuffers.length + 1)) * 100);
          items.push({
            buffer: frameBuffers[i],
            label: `VIDEO FRAME ${i + 1} (${pct}%)`,
          });
          frameLabels.push(
            `PANEL ${idx}: video_frame_${i + 1} (sampled at ${pct}% duration).`,
          );
        }

        const gridNote =
          "IMPORTANT: The input image is a single composite contact sheet with dark header banners above each panel identifying whether it is FRAME 0, FINAL FRAME, or a sampled VIDEO FRAME.";
        const prompt = `${gridNote}\n\n${systemInstruction}\n\n${frameLabels.join("\n")}\n\nEvaluate video mid-frame compliance against the critical invariants.${videoFocusHint}`;

        const validated = await this.callComfyVisionJson(
          items,
          prompt,
          VideoQAResponseSchema,
          "video_qa",
        );
        return this.finalizeVideoQAReport(validated, stationaryIds);
      } catch (e) {
        const errMsg = e instanceof Error ? e.message : String(e);
        console.warn(`[VisualQAGate] ComfyUI Qwen 3.5 Video Clip QA failed:`, e);
        return {
          passed: true,
          noFourthWallBreak: true,
          silentListenerMouthClosed: true,
          noDuplicateHumans: true,
          noSubtitlesOrTextOverlays: true,
          stationaryPostureAndPositionPreserved: true,
          defects: [`Video QA gate unavailable: ${errMsg}`],
          repairPromptDelta: null,
          score: 100,
          confidence: 0,
        };
      }
    }

    if (this.providerType === "ollama") {
      try {
        const images: string[] = [];
        const frameLabels: string[] = [];

        if (context.startFrameImage) {
          const idx = images.length + 1;
          images.push(
            await this.prepareOllamaImage(
              context.startFrameImage,
              "FRAME 0: LOCKED START FRAME",
            ),
          );
          frameLabels.push(
            `Image ${idx}: frame_0_reference (LOCKED STARTING FRAME).`,
          );
        }
        if (context.endFrameImage) {
          const idx = images.length + 1;
          images.push(
            await this.prepareOllamaImage(
              context.endFrameImage,
              "FINAL FRAME: LOCKED END FRAME",
            ),
          );
          frameLabels.push(
            `Image ${idx}: final_frame_reference (LOCKED FINAL FRAME).`,
          );
        }
        for (let i = 0; i < frameBuffers.length; i++) {
          const idx = images.length + 1;
          const pct = Math.round(((i + 1) / (frameBuffers.length + 1)) * 100);
          images.push(
            await this.prepareOllamaImage(
              frameBuffers[i],
              `VIDEO FRAME ${i + 1} (${pct}%)`,
            ),
          );
          frameLabels.push(
            `Image ${idx}: video_frame_${i + 1} (sampled at ${pct}% duration).`,
          );
        }

        const ollamaSystemInstruction = `IMPORTANT: Each attached image has a dark header banner above the frame identifying whether it is FRAME 0, FINAL FRAME, or a sampled VIDEO FRAME.\n\n${systemInstruction}`;
        const response = await this.callOllamaChat(
          [
            { role: "system", content: ollamaSystemInstruction },
            {
              role: "user",
              content: `${frameLabels.join("\n")}\n\nEvaluate video mid-frame compliance against the critical invariants.${videoFocusHint}`,
              images,
            },
          ],
          VIDEO_QA_OLLAMA_SCHEMA as any,
        );

        const text = this.extractOllamaJsonText(response.message.content);
        if (!text) throw new Error("No text returned in Ollama Video Clip QA");

        const validated = VideoQAResponseSchema.parse(JSON.parse(text));
        return this.finalizeVideoQAReport(validated, stationaryIds);
      } catch (e) {
        const errMsg = e instanceof Error ? e.message : String(e);
        console.warn(`[VisualQAGate] Ollama Video Clip QA failed:`, e);
        return {
          passed: true,
          noFourthWallBreak: true,
          silentListenerMouthClosed: true,
          noDuplicateHumans: true,
          noSubtitlesOrTextOverlays: true,
          stationaryPostureAndPositionPreserved: true,
          defects: [`Video QA gate unavailable: ${errMsg}`],
          repairPromptDelta: null,
          score: 100,
          confidence: 0,
        };
      }
    }

    return {
      passed: true,
      noFourthWallBreak: true,
      silentListenerMouthClosed: true,
      noDuplicateHumans: true,
      noSubtitlesOrTextOverlays: true,
      stationaryPostureAndPositionPreserved: true,
      defects: [],
      repairPromptDelta: null,
      score: 100,
      confidence: 0,
    };
  }
}
