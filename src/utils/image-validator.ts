import crypto from 'node:crypto';
import { GoogleGenAI } from '@google/genai';
import { DISABLED_SAFETY_SETTINGS } from '../types/safety';
import {
  GeminiDecisionProvider,
  DecisionInputContent,
  DecisionQuestion,
  buildImageBlock,
  buildTextBlock,
  isDecisionGateEnabled,
} from '../pipeline/providers/gemini-decision-provider';

/**
 * Internal interface for Gemini SDK parts.
 */
interface GeminiPart {
  text?: string;
  thought?: boolean;
  inlineData?: {
    mimeType: string;
    data: string;
  };
}

const SCORE_VARIATION_SYSTEM_INSTRUCTION = `You are a professional film production QA specialist and cinematic critic.
Your task is to analyze the provided PRODUCTION FRAME and evaluate it out of 100 based on two criteria:

1. **Prompt Match** (0-100): How perfectly the production frame reflects the target cinematic prompt.
   Score these sub-criteria and aggregate:
   - **Character Count**: Are exactly the right number of characters visible? Deduct 20+ points if extra or missing characters appear.
   - **Spatial Positioning**: Are characters on the correct sides of the frame (left/right/center) as specified? Deduct 15+ points if sides are swapped.
   - **Shot Type Compliance**: Does the framing match the requested shot type (e.g., MCU should show head and shoulders, WS should show the full room)? Deduct 15+ points for wrong framing.
   - **Off-Screen Enforcement**: Characters marked as off-screen or "DO NOT RENDER" must be completely absent. Deduct 25 points per violation.
   - **Action & Emotion**: Does the staging match the described action (e.g., "looking down", "hands on table")?
   - **Wardrobe & Identity**: Do character outfits match the specified wardrobe?
   - **Spatial Match vs Reference (when reference images are attached)**: Compare character and prop positions against the blocking reference image. Deduct points for significant spatial drift.

2. **Realism** (0-100): The image must be photorealistic.
   Deduct points heavily for:
   - Physically impossible objects or arrangements
   - Biological anomalies (deformed hands/faces, extra limbs, merged bodies)
   - Unnatural proportions (furniture at wrong scale relative to characters)
   - Hallucinated or duplicated elements
   - Inconsistent lighting or perspective

REFERENCE IMAGES (when attached):
When reference images are provided alongside the production frame, use them as follows:
- "camera reference" / "beauty": This is the 3D blocking reference showing exact character positions, camera angle, and prop placement. Compare the production frame against it for spatial accuracy.
- "character_*" / images labeled as character references: Use these to verify character identity and wardrobe consistency.
- "wall_anchor" / background references: Use these to verify background consistency.

Populate the response schema fields:
- "promptMatchScore": number 0-100
- "realismScore": number 0-100
- "reason": concise explanation naming specific failures (e.g., "Mark appears on right but should be on left") and actionable feedback for a subsequent attempt.`;

const EXTRACT_DEFECTS_SYSTEM_INSTRUCTION = `You are a cinematic QA inspector. Your ONLY job is to find defects.

Analyze the PRODUCTION FRAME and list ONLY the issues that need correction.
When reference images are attached, use them to verify spatial accuracy, character identity, and background consistency.

Populate the response schema fields:
- "score": number 0-100 overall quality score
- "defects": bulleted list of ONLY the specific issues needing correction, or null if acceptable (score >= 90 and no critical failures).

CRITICAL RULES:
- DO NOT include praise, compliments, or things that are correct.
- DO NOT describe what the image looks like — only what is WRONG with it.
- Each defect must be a specific, actionable correction (e.g., "Mark appears on the right but should be on the left", "Extra person visible in background who should not be there").
- If everything looks correct, respond: {"score": 95, "defects": null}

Defect categories to check:
- Wrong character count (extra or missing characters)
- Characters on wrong side of frame
- Wrong shot type (e.g., wide shot when MCU was requested)
- Off-screen characters incorrectly visible
- Wardrobe or identity mismatches vs character references
- Prop placement errors
- Biological anomalies (deformed hands, extra limbs, merged bodies)
- Spatial drift from blocking reference (if provided)`;

const SCORE_RESPONSE_SCHEMA = {
  type: 'OBJECT',
  properties: {
    promptMatchScore: { type: 'NUMBER' },
    realismScore: { type: 'NUMBER' },
    reason: { type: 'STRING' },
  },
  required: ['promptMatchScore', 'realismScore', 'reason'],
};

const DEFECTS_RESPONSE_SCHEMA = {
  type: 'OBJECT',
  properties: {
    score: { type: 'NUMBER' },
    defects: { type: 'STRING', nullable: true },
  },
  required: ['score', 'defects'],
};

const NO_CACHE_CONTROL_MODELS = new Set<string>();
const GEMINI4_CACHE_REFRESH_MS = 240_000;

interface ImageValidatorCacheDecision {
  disableWrites: boolean;
  prefixKey?: string;
  wasWarmSuppression: boolean;
}

/**
 * Utility for scoring generated image variations using Gemini (default gemini-helium).
 * Supports visual comparison against reference images (Blender beauty,
 * character DNA sheets, etc.) for grounded spatial and identity evaluation.
 */
export class ImageValidator {
  private ai: any;
  private decisionProvider: GeminiDecisionProvider | null = null;
  private warmGeminiPrefixWrites = new Map<string, number>();

  constructor(
    private apiKey: string,
    private modelName: string = process.env.GEMINI_MODEL || 'gemini-helium',
    options?: {
      useDecisionScorer?: boolean;
      decisionProvider?: GeminiDecisionProvider;
    },
  ) {
    this.ai = new GoogleGenAI({ apiKey });
    if (isDecisionGateEnabled(options?.useDecisionScorer)) {
      const candidate =
        options?.decisionProvider ||
        (apiKey ? new GeminiDecisionProvider({ apiKey }) : null);
      if (candidate && candidate.isAvailable() && candidate.supportsVision()) {
        this.decisionProvider = candidate;
      }
    }
  }

  private extractNonThoughtText(response: any): string {
    const parts = response?.candidates?.[0]?.content?.parts;
    if (Array.isArray(parts) && parts.length > 0) {
      const assembled = parts
        .filter((p: GeminiPart) => typeof p?.text === 'string' && p?.thought !== true)
        .map((p: GeminiPart) => p.text)
        .join('');
      if (assembled) return assembled;
    }
    return typeof response?.text === 'string' ? response.text : '';
  }

  private getSortedReferenceBuffers(
    referenceImages?: Record<string, Buffer>,
  ): Buffer[] {
    if (!referenceImages) return [];
    const sortedLabels = Object.keys(referenceImages).sort();
    const buffers: Buffer[] = [];
    for (const label of sortedLabels) {
      const buffer = referenceImages[label];
      if (buffer) buffers.push(buffer);
    }
    return buffers;
  }

  private resolveGeminiCacheWriteDisable(
    sharedRefBuffers: Buffer[],
    systemInstruction: string,
  ): ImageValidatorCacheDecision {
    if (
      !/^gemini-(?:4|helium)/i.test(this.modelName) ||
      NO_CACHE_CONTROL_MODELS.has(this.modelName)
    ) {
      return { disableWrites: false, wasWarmSuppression: false };
    }
    const envMode = process.env.GEMINI_CACHE_CONTROL?.trim().toLowerCase();
    if (envMode === 'auto') {
      return { disableWrites: false, wasWarmSuppression: false };
    }
    if (envMode === 'off') {
      return { disableWrites: true, wasWarmSuppression: false };
    }
    if (sharedRefBuffers.length < 2) {
      return { disableWrites: true, wasWarmSuppression: false };
    }
    const hash = crypto.createHash('sha256');
    hash.update(this.modelName);
    hash.update('\0');
    hash.update(systemInstruction);
    for (const buf of sharedRefBuffers) {
      hash.update('\0');
      hash.update(buf);
    }
    const prefixKey = hash.digest('hex');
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
    const msg = err instanceof Error ? err.message : String(err ?? '');
    const status = Number((err as any)?.status ?? (err as any)?.code);
    const isBadRequest =
      status === 400 || /\b400\b|INVALID_ARGUMENT/.test(msg);
    return isBadRequest && /cache_?control/i.test(msg);
  }

  private async generateContentWithCacheControl(
    request: any,
    label: string,
    cacheMeta: ImageValidatorCacheDecision,
  ): Promise<any> {
    let disableWrites = Boolean(
      cacheMeta.disableWrites && !NO_CACHE_CONTROL_MODELS.has(this.modelName),
    );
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
                cacheControl: { mode: 'OFF' },
              },
            },
          },
        };
      }
      try {
        const response = await this.ai.models.generateContent(reqToSend);
        this.logGeminiUsageMetrics(label, response);
        if (cacheMeta.prefixKey) {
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
        throw err;
      }
    }
  }

  private logGeminiUsageMetrics(label: string, response: any): void {
    const usage = response?.usageMetadata;
    if (!usage) return;
    const promptTokens = Number(usage.promptTokenCount ?? 0);
    const cachedTokens = Number(usage.cachedContentTokenCount ?? 0);
    if (cachedTokens > 0 || promptTokens >= 4096) {
      const hitPct = promptTokens > 0 ? ((cachedTokens / promptTokens) * 100).toFixed(1) : '0.0';
      console.log(`📊 [ImageValidator] Gemini cache (${label}): cached=${cachedTokens}/${promptTokens} (${hitPct}%)`);
    }
  }

  /**
   * Builds parts ordered from static sorted references -> volatile candidate frame -> trailing prompt text
   * so Gemini 4 implicit prefix caching can reuse reference images across variations.
   */
  private buildEvaluationParts(
    imageBuffer: Buffer,
    frameLabel: string,
    trailingPrompt: string,
    referenceImages?: Record<string, Buffer>,
  ): GeminiPart[] {
    const parts: GeminiPart[] = [];
    if (referenceImages) {
      const sortedLabels = Object.keys(referenceImages).sort();
      for (const label of sortedLabels) {
        const buffer = referenceImages[label];
        if (!buffer) continue;
        parts.push({ text: `REFERENCE "${label}":` });
        parts.push({
          inlineData: {
            mimeType: 'image/png',
            data: buffer.toString('base64'),
          },
        });
      }
    }
    parts.push({ text: frameLabel });
    parts.push({
      inlineData: {
        mimeType: 'image/png',
        data: imageBuffer.toString('base64'),
      },
    });
    parts.push({ text: trailingPrompt });
    return parts;
  }

  /**
   * Strips generation-only directives from the prompt so the evaluator
   * focuses on the cinematic intent rather than image-generation mechanics.
   */
  private sanitizePrompt(prompt: string): string {
    let sanitized = prompt;

    // Remove the attached-images header block (the evaluator receives images separately)
    sanitized = sanitized.replace(/\[ATTACHED IMAGES\][\s\S]*?(?=\[(?:INSTRUCTIONS|SET_FIXED|CAST_FIXED|SHOT_DELTA)\]|$)/i, '');
    sanitized = sanitized.replace(/\[INSTRUCTIONS\][\s\S]*?(?=\[(?:SET_FIXED|CAST_FIXED|SHOT_DELTA)\]|$)/i, '');

    // Preserve the camera shot type and focus from the camera lock block
    const cameraMatch = sanitized.match(/\[CAMERA & PERSPECTIVE LOCK\]\s*The camera reference.*?is a ([^\.]+)\./i);
    if (cameraMatch) {
      sanitized = sanitized.replace(/\[CAMERA & PERSPECTIVE LOCK\][\s\S]*?(?=\[(?:MANNEQUIN PLACEHOLDERS|PROPS PLACEHOLDERS|OFF-SCREEN ELEMENTS PROTECTION|HANDS & ACTIONS PROTECTION|SHOT_DELTA|CHARACTER IDENTITY MAP|EYELINE DIRECTION|BACKGROUND WALL REFERENCE)\]|$)/i, `[CAMERA FOCUS]\nThis shot is a ${cameraMatch[1]}.\n\n`);
    } else {
      sanitized = sanitized.replace(/\[CAMERA & PERSPECTIVE LOCK\][\s\S]*?(?=\[(?:MANNEQUIN PLACEHOLDERS|PROPS PLACEHOLDERS|OFF-SCREEN ELEMENTS PROTECTION|HANDS & ACTIONS PROTECTION|SHOT_DELTA|CHARACTER IDENTITY MAP|EYELINE DIRECTION|BACKGROUND WALL REFERENCE)\]|$)/i, '');
    }

    // Remove generation-only mechanical instructions
    sanitized = sanitized.replace(/\[MANNEQUIN PLACEHOLDERS\][\s\S]*?(?=\[(?:PROPS PLACEHOLDERS|OFF-SCREEN ELEMENTS PROTECTION|HANDS & ACTIONS PROTECTION|SHOT_DELTA|CHARACTER IDENTITY MAP|EYELINE DIRECTION|BACKGROUND WALL REFERENCE)\]|$)/i, '');
    sanitized = sanitized.replace(/\[PROPS PLACEHOLDERS\][\s\S]*?(?=\[(?:OFF-SCREEN ELEMENTS PROTECTION|HANDS & ACTIONS PROTECTION|SHOT_DELTA|CHARACTER IDENTITY MAP|EYELINE DIRECTION|BACKGROUND WALL REFERENCE)\]|$)/i, '');
    sanitized = sanitized.replace(/\[OFF-SCREEN ELEMENTS PROTECTION\][\s\S]*?(?=\[(?:HANDS & ACTIONS PROTECTION|SHOT_DELTA|CHARACTER IDENTITY MAP|EYELINE DIRECTION|BACKGROUND WALL REFERENCE)\]|$)/i, '');

    // Strip legacy reference match directives
    sanitized = sanitized.replace(/STRICT REQUIREMENT: The background MUST match the provided REFERENCE.*exactly\./gi, '');
    sanitized = sanitized.replace(/STRICT REQUIREMENT: The characters MUST match the provided.*exactly\./gi, '');
    sanitized = sanitized.replace(/STRICT REQUIREMENT: Maintain strict facial and wardrobe consistency using the character references\./gi, '');

    return sanitized.trim();
  }

  /**
   * Scores an image based on how well it matches the prompt and its realism.
   * When reference images are provided, performs a grounded visual comparison
   * instead of relying on text-only inference.
   *
   * @param imageBuffer The generated image buffer.
   * @param prompt The cinematic prompt used for generation.
   * @param referenceImages Optional labeled reference images for visual comparison.
   * @returns A promise with the combined score (0-100) and a reason string.
   */
  async scoreImageVariation(
    imageBuffer: Buffer,
    prompt: string,
    referenceImages?: Record<string, Buffer>
  ): Promise<{ score: number; reason: string }> {
    const sanitizedPrompt = this.sanitizePrompt(prompt);

    const hasReferences = referenceImages && Object.keys(referenceImages).length > 0;

    if (this.decisionProvider?.isAvailable()) {
      try {
        const decisionInput: DecisionInputContent[] = [
          buildTextBlock('image 1 - PRODUCTION FRAME (the image being evaluated):'),
          buildImageBlock(imageBuffer),
        ];
        if (referenceImages) {
          let refIndex = 2;
          for (const [label, buffer] of Object.entries(referenceImages)) {
            decisionInput.push(
              buildTextBlock(`image ${refIndex} - REFERENCE "${label}":`),
              buildImageBlock(buffer),
            );
            refIndex++;
          }
        }
        decisionInput.push(
          buildTextBlock(`Target Cinematic Prompt:\n"${sanitizedPrompt}"`),
        );

        const noulChecks: Array<{ key: string; penalty: number; instructions: string }> = [
          {
            key: 'characterCountCorrect',
            penalty: 20,
            instructions: 'Are exactly the right number of characters visible (no extra or missing characters)?',
          },
          {
            key: 'spatialPositioningCorrect',
            penalty: 15,
            instructions: 'Are characters on the correct sides of the frame (left/right/center) as specified?',
          },
          {
            key: 'shotTypeCompliant',
            penalty: 15,
            instructions: 'Does framing match the requested shot type (e.g., MCU head/shoulders vs WS full room)?',
          },
          {
            key: 'offScreenEnforced',
            penalty: 20,
            instructions: 'Are characters marked off-screen or DO NOT RENDER completely absent?',
          },
          {
            key: 'actionEmotionMatched',
            penalty: 10,
            instructions: 'Does character staging and posture match the described action and emotion?',
          },
          {
            key: 'wardrobeIdentityMatched',
            penalty: 10,
            instructions: 'Do character outfits and facial/hair identity match the prompt and character references?',
          },
        ];
        if (hasReferences) {
          noulChecks.push({
            key: 'spatialMatchVsReference',
            penalty: 10,
            instructions: 'Do character and prop positions match the attached 3D blocking/camera reference without significant spatial drift?',
          });
        }

        const questions: Record<string, DecisionQuestion> = {};
        for (const check of noulChecks) {
          questions[check.key] = { type: 'noul', instructions: check.instructions };
        }
        questions.promptMatchRubric = {
          type: 'score',
          instructions: 'Rate how faithfully the PRODUCTION FRAME matches the Target Cinematic Prompt.',
          criteria: [
            '0 - Completely off-prompt (wrong scene, characters, or framing)',
            '1 - Poor match (major character count, side, or action errors)',
            '2 - Partial match (core subject present with noticeable staging or wardrobe drift)',
            '3 - Good match (faithful staging, framing, and wardrobe with minor variance)',
            '4 - Exact match (fully faithful to prompt and all references)',
          ],
        };
        questions.realismRubric = {
          type: 'score',
          instructions: 'Rate photorealism and physical plausibility of the PRODUCTION FRAME (anatomy, scale, lighting, perspective, absence of artifacts).',
          criteria: [
            '0 - Broken (severe deformed anatomy, impossible physics, or heavy artifacts)',
            '1 - Unconvincing (obvious plastic CGI look, warped hands/faces, or scale errors)',
            '2 - Passable (minor lighting, perspective, or proportion flaws)',
            '3 - Realistic (convincing photography with negligible artifacts)',
            '4 - Indistinguishable from live-action cinema photography',
          ],
        };

        const res = await this.decisionProvider.evaluate(decisionInput, questions, {
          purpose: 'score_image_variation',
          timeoutMs: 45000,
        });

        const promptRubric = GeminiDecisionProvider.getScore(res.answers, 'promptMatchRubric');
        const realismRubric = GeminiDecisionProvider.getScore(res.answers, 'realismRubric');
        if (promptRubric && realismRubric) {
          let promptMatchScore = (Math.max(0, Math.min(4, promptRubric.score)) / 4) * 100;
          const failures: string[] = [];
          for (const check of noulChecks) {
            const ans = GeminiDecisionProvider.getNoul(res.answers, check.key);
            if (ans && ans.noul < 0.65) {
              promptMatchScore -= check.penalty;
              failures.push(`${check.key} (P=${ans.noul.toFixed(2)})`);
            }
          }
          promptMatchScore = Math.max(0, Math.min(100, promptMatchScore));
          const realismScore = Math.max(0, Math.min(100, (Math.max(0, Math.min(4, realismRubric.score)) / 4) * 100));
          const finalScore = (promptMatchScore + realismScore) / 2;
          const reason = failures.length > 0
            ? `Decision checks flagged: ${failures.join(', ')} (Match: ${promptMatchScore.toFixed(1)}, Realism: ${realismScore.toFixed(1)}).`
            : `All prompt match and realism checks passed (Match: ${promptMatchScore.toFixed(1)}, Realism: ${realismScore.toFixed(1)}).`;

          console.log(`📊 Image variation scored ${finalScore.toFixed(1)}/100 (Match: ${promptMatchScore.toFixed(1)}, Realism: ${realismScore.toFixed(1)}). Reason: ${reason}`);
          return { score: finalScore, reason };
        }
      } catch (err) {
        console.warn(`⚠️ Decision image scoring failed (falling back to ${this.modelName}):`, err);
      }
    }

    const systemInstruction = SCORE_VARIATION_SYSTEM_INSTRUCTION;
    const parts = this.buildEvaluationParts(
      imageBuffer,
      'PRODUCTION FRAME (the image being evaluated):',
      `Target Cinematic Prompt:\n"${sanitizedPrompt}"\n\nPlease analyze the PRODUCTION FRAME${hasReferences ? ' against the reference images' : ''} and provide your scores.`,
      referenceImages,
    );

    try {
      const cacheMeta = this.resolveGeminiCacheWriteDisable(
        this.getSortedReferenceBuffers(referenceImages),
        systemInstruction,
      );
      const response = await this.generateContentWithCacheControl(
        {
          model: this.modelName,
          contents: [{ role: 'user', parts }],
          config: {
            systemInstruction,
            responseMimeType: 'application/json',
            responseSchema: SCORE_RESPONSE_SCHEMA,
            thinkingConfig: { thinkingLevel: 'LOW' },
            safetySettings: DISABLED_SAFETY_SETTINGS as any,
            httpOptions: { timeout: 60000 }
          }
        },
        'score_variation',
        cacheMeta,
      );

      const text = this.extractNonThoughtText(response);
      if (!text) {
        console.warn('⚠️ Gemini scorer returned no text.');
        return { score: 50, reason: 'Scorer returned no response.' };
      }

      try {
        const result = JSON.parse(text);

        const promptMatchScore = result.promptMatchScore ?? 0;
        const realismScore = result.realismScore ?? 0;

        // Calculate average score
        const finalScore = (promptMatchScore + realismScore) / 2;

        console.log(`📊 Image variation scored ${finalScore.toFixed(1)}/100 (Match: ${promptMatchScore}, Realism: ${realismScore}). Reason: ${result.reason}`);

        return {
          score: finalScore,
          reason: result.reason ?? 'No reason provided.'
        };
      } catch (parseError) {
        console.warn('⚠️ Failed to parse image scoring response as JSON:', text);
        return { score: 0, reason: 'Failed to parse scoring JSON.' };
      }
    } catch (error) {
      console.warn(`⚠️ Image scoring failed (${this.modelName}):`, error);
      return { score: 0, reason: `Scoring failed: ${error}` };
    }
  }

  /**
   * Extracts only the actionable defects from a generated image.
   * Returns null if the image is acceptable (no defects worth correcting),
   * enabling the refinement loop to short-circuit early.
   *
   * @param imageBuffer The generated image buffer.
   * @param prompt The cinematic prompt used for generation.
   * @param referenceImages Optional labeled reference images for visual comparison.
   * @returns Defects and score, or null if the image is acceptable.
   */
  async extractDefects(
    imageBuffer: Buffer,
    prompt: string,
    referenceImages?: Record<string, Buffer>
  ): Promise<{ defects: string; score: number } | null> {
    const sanitizedPrompt = this.sanitizePrompt(prompt);

    const hasReferences = referenceImages && Object.keys(referenceImages).length > 0;

    if (this.decisionProvider?.isAvailable()) {
      try {
        const decisionInput: DecisionInputContent[] = [
          buildTextBlock('PRODUCTION FRAME to inspect:'),
          buildImageBlock(imageBuffer),
        ];
        if (referenceImages) {
          for (const [label, buffer] of Object.entries(referenceImages)) {
            decisionInput.push(
              buildTextBlock(`REFERENCE "${label}":`),
              buildImageBlock(buffer),
            );
          }
        }
        decisionInput.push(
          buildTextBlock(`Target Cinematic Prompt:\n"${sanitizedPrompt}"`),
        );

        const gateRes = await this.decisionProvider.evaluate(
          decisionInput,
          {
            isAcceptable: {
              type: 'noul',
              instructions:
                'Is the PRODUCTION FRAME free of any actionable defects (wrong character count, swapped sides, wrong shot type, off-screen violation, wardrobe/identity mismatch, prop placement error, deformed anatomy, or spatial drift vs references), equivalent to >= 90/100?',
              criteria: {
                true_description: 'Clean frame with no blocking defects needing correction.',
                false_description: 'One or more specific defects need correction.',
              },
            },
          },
          { purpose: 'extract_defects_gate', timeoutMs: 45000 },
        );
        const acceptable = GeminiDecisionProvider.getNoul(gateRes.answers, 'isAcceptable');
        if (acceptable && acceptable.noul >= 0.9 && acceptable.confidence >= 0.9) {
          const approxScore = Math.round(acceptable.noul * 100);
          console.log(`📊 Defect check (Decision gate): score ~${approxScore}/100 — No actionable defects found.`);
          return null;
        }
      } catch (err) {
        console.warn(`⚠️ Decision defect pre-check failed (falling back to ${this.modelName}):`, err);
      }
    }

    const systemInstruction = EXTRACT_DEFECTS_SYSTEM_INSTRUCTION;
    const parts = this.buildEvaluationParts(
      imageBuffer,
      'PRODUCTION FRAME to inspect:',
      `Target Cinematic Prompt:\n"${sanitizedPrompt}"\n\nList ONLY the defects. If acceptable, respond with defects: null.`,
      referenceImages,
    );

    try {
      const cacheMeta = this.resolveGeminiCacheWriteDisable(
        this.getSortedReferenceBuffers(referenceImages),
        systemInstruction,
      );
      const response = await this.generateContentWithCacheControl(
        {
          model: this.modelName,
          contents: [{ role: 'user', parts }],
          config: {
            systemInstruction,
            responseMimeType: 'application/json',
            responseSchema: DEFECTS_RESPONSE_SCHEMA,
            thinkingConfig: { thinkingLevel: 'LOW' },
            safetySettings: DISABLED_SAFETY_SETTINGS as any,
            httpOptions: { timeout: 60000 }
          }
        },
        'extract_defects',
        cacheMeta,
      );

      const text = this.extractNonThoughtText(response);
      if (!text) {
        console.warn('⚠️ Gemini defect extractor returned no text.');
        return null;
      }

      try {
        const result = JSON.parse(text);

        const score = result.score ?? 0;
        const defects = result.defects;

        if (!defects || defects === 'null' || (typeof defects === 'string' && defects.trim() === '')) {
          console.log(`📊 Defect check: score ${score}/100 — No actionable defects found.`);
          return null;
        }

        console.log(`📊 Defect check: score ${score}/100 — Defects: ${defects}`);
        return { defects, score };
      } catch (parseError) {
        console.warn('⚠️ Failed to parse defect extraction response as JSON:', text);
        return null;
      }
    } catch (error) {
      console.warn(`⚠️ Defect extraction failed (${this.modelName}):`, error);
      return null;
    }
  }
}
