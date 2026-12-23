import { GoogleGenAI, Decisions } from "@google/genai";
import { RunContext } from "../../governance/run-context";

export const DEFAULT_DECISION_MODEL = "gemini-decision-2";
export const MAX_DECISION_QUESTIONS = 1000;

const TRANSIENT_STATUS_CODES = new Set([408, 429, 500, 502, 503, 504]);
const TRANSIENT_MESSAGE_PATTERN =
  /\b(408|429|500|502|503|504|DEADLINE_EXCEEDED|UNAVAILABLE|RESOURCE_EXHAUSTED|INTERNAL|timed?\s*out|abort(?:ed)?|AbortError|ECONNRESET|ETIMEDOUT|EAI_AGAIN|fetch\s+failed|socket\s+hang\s+up|terminated)\b/i;

export type DecisionNoulAnswer = Decisions.NoulAnswer;
export type DecisionChoiceAnswer = Decisions.ChoiceAnswer;
export type DecisionScoreAnswer = Decisions.ScoreAnswer;
export type DecisionAnswer = Decisions.Answer;
export type DecisionQuestion = Decisions.Question;
export type DecisionInputContent = Decisions.DecisionInputContent;

export interface DecisionUsage {
  total_input_tokens: number;
  total_output_tokens: number;
  total_tokens: number;
}

export interface DecisionEvaluationResult {
  answers: Record<string, DecisionAnswer>;
  usage: DecisionUsage;
  model: string;
}

export interface DecisionProviderOptions {
  apiKey?: string;
  model?: string;
  runContext?: RunContext;
  phase?: string;
}

export interface DecisionEvaluateOptions {
  maxRetries?: number;
  retryBaseDelayMs?: number;
  timeoutMs?: number;
  purpose?: string;
  phase?: string;
}

/**
 * Resolves whether the Tier-0 Gemini Decision 1 gate is enabled.
 * Enabled by default unless explicitly overridden or disabled via GEMINI_DECISION_GATE=0|false|off|no.
 */
export function isDecisionGateEnabled(explicit?: boolean): boolean {
  if (explicit !== undefined) return explicit;
  const envVal = process.env.GEMINI_DECISION_GATE?.trim().toLowerCase();
  if (!envVal) return true;
  return !["0", "false", "off", "no"].includes(envVal);
}

/**
 * Builds an Interactions-format text block ensuring trailing newline separation,
 * since Decisions API concatenates adjacent text blocks with no separator.
 */
export function buildTextBlock(text: string): DecisionInputContent {
  return {
    type: "text",
    text: text.endsWith("\n") ? text : `${text}\n`,
  };
}

/**
 * Builds an Interactions-format inline image block for the Decisions API.
 */
export function buildImageBlock(
  buf: Buffer,
  mimeType: string = "image/png",
): DecisionInputContent {
  return {
    type: "image",
    data: buf.toString("base64"),
    mime_type: mimeType,
  };
}

/**
 * Builds an Interactions-format inline video block for the Decisions API.
 */
export function buildVideoBlock(
  buf: Buffer,
  mimeType: string = "video/mp4",
): DecisionInputContent {
  return {
    type: "video",
    data: buf.toString("base64"),
    mime_type: mimeType,
  };
}

import type { DecisionProvider } from "./decision-provider";

/**
 * Shared Tier-0 provider wrapping `gemini-decision-2` (`v1beta` Decisions API).
 * Evaluates 1..1,000 independent `noul`, `choice`, or `score` questions in a single prefill pass
 * with calibrated probabilities and zero output tokens.
 */
export class GeminiDecisionProvider implements DecisionProvider {
  private ai: GoogleGenAI | null = null;
  private model: string;
  private runContext?: RunContext;
  private defaultPhase: string;
  private lastUsage?: DecisionUsage;

  constructor(options: DecisionProviderOptions = {}) {
    const key = options.apiKey ?? process.env.GEMINI_API_KEY ?? "";
    this.model =
      options.model ||
      process.env.GEMINI_DECISION_MODEL ||
      DEFAULT_DECISION_MODEL;
    this.runContext = options.runContext;
    this.defaultPhase = options.phase || "qa";

    if (key) {
      this.ai = new GoogleGenAI({ apiKey: key, apiVersion: "v1beta" });
    }
  }

  /**
   * Returns true only if the underlying GoogleGenAI client exposes `decisions.create`.
   * Keeps mocked `GoogleGenAI` instances without `.decisions` from breaking callers.
   */
  isAvailable(): boolean {
    return Boolean(
      this.ai && typeof (this.ai as any)?.decisions?.create === "function",
    );
  }

  supportsVision(): boolean {
    return true;
  }

  getModel(): string {
    return this.model;
  }

  getLastUsage(): DecisionUsage | undefined {
    return this.lastUsage;
  }

  private estimateInputTokens(
    input: string | DecisionInputContent | DecisionInputContent[],
    questions: Record<string, DecisionQuestion>,
  ): number {
    let chars = JSON.stringify(questions).length;
    if (typeof input === "string") {
      chars += input.length;
    } else if (Array.isArray(input)) {
      for (const block of input) {
        if (block.type === "text" && typeof block.text === "string") {
          chars += block.text.length;
        } else {
          // Multimodal inline media heuristic (~1k tokens per image/media block)
          chars += 4000;
        }
      }
    } else if (input.type === "text" && typeof input.text === "string") {
      chars += input.text.length;
    } else {
      chars += 4000;
    }
    return Math.max(1, Math.ceil(chars / 4));
  }

  private isTransientError(err: unknown): boolean {
    const status = Number((err as any)?.status ?? (err as any)?.code);
    if (TRANSIENT_STATUS_CODES.has(status)) return true;
    const errName = err instanceof Error ? err.name : "";
    if (errName === "AbortError") return true;
    const msg = err instanceof Error ? err.message : String(err ?? "");
    return TRANSIENT_MESSAGE_PATTERN.test(msg);
  }

  async evaluate(
    input: string | DecisionInputContent | DecisionInputContent[],
    questions: Record<string, DecisionQuestion>,
    options?: DecisionEvaluateOptions,
  ): Promise<DecisionEvaluationResult> {
    if (!this.isAvailable() || !this.ai) {
      throw new Error("GeminiDecisionProvider is not available (missing API key or Decisions SDK surface).");
    }

    const questionCount = Object.keys(questions).length;
    if (questionCount === 0 || questionCount > MAX_DECISION_QUESTIONS) {
      throw new Error(
        `Decisions API requires 1 to ${MAX_DECISION_QUESTIONS} questions; received ${questionCount}.`,
      );
    }

    const phase = options?.phase || this.defaultPhase;
    const purpose = options?.purpose || "decision_gate";
    const estimatedInputTokens = this.estimateInputTokens(input, questions);

    if (this.runContext) {
      const reserveRes = this.runContext.ledger.reserve({
        run_id: this.runContext.runId,
        phase,
        provider: "gemini-llm",
        model: this.model,
        purpose,
        currency: "USD",
        tokens: { input: estimatedInputTokens },
      });
      if (!reserveRes.allowed) {
        throw new Error(`[Governance Cap Blocked] ${reserveRes.reason}`);
      }
    }

    const maxRetries = options?.maxRetries ?? 2;
    const baseDelayMs = options?.retryBaseDelayMs ?? 1000;
    const timeoutMs = options?.timeoutMs ?? 60000;
    const start = Date.now();
    this.lastUsage = undefined;

    for (let attempt = 1; attempt <= maxRetries + 1; attempt++) {
      try {
        const requestOptions: { timeout?: number; maxRetries: number } = {
          maxRetries: 0,
          ...(timeoutMs > 0 ? { timeout: timeoutMs } : {}),
        };
        const response = await this.ai.decisions.create(
          {
            model: this.model,
            input,
            questions,
            api_version: "v1beta",
          },
          requestOptions,
        );

        const blockReason = (response as any)?.prompt_feedback?.block_reason;
        if (blockReason) {
          throw new Error(`Decision request blocked: ${blockReason}`);
        }

        const totalInput =
          (response as any)?.usage?.total_input_tokens ?? estimatedInputTokens;
        const usage: DecisionUsage = {
          total_input_tokens: totalInput,
          total_output_tokens: 0,
          total_tokens: (response as any)?.usage?.total_tokens ?? totalInput,
        };
        this.lastUsage = usage;

        if (this.runContext) {
          this.runContext.ledger.reconcile({
            run_id: this.runContext.runId,
            phase,
            provider: "gemini-llm",
            model: this.model,
            purpose,
            currency: "USD",
            tokens: { input: usage.total_input_tokens, output: 0 },
            duration_ms: Date.now() - start,
          });
        }

        return {
          answers: (response?.answers ?? {}) as Record<string, DecisionAnswer>,
          usage,
          model: this.model,
        };
      } catch (err) {
        const msg = err instanceof Error ? err.message : String(err ?? "");
        if (!this.isTransientError(err) || attempt > maxRetries) {
          if (this.runContext) {
            this.runContext.ledger.reconcile({
              run_id: this.runContext.runId,
              phase,
              provider: "gemini-llm",
              model: this.model,
              purpose: `${purpose}_failed`,
              currency: "USD",
              tokens: { input: estimatedInputTokens, output: 0 },
              duration_ms: Date.now() - start,
              actual_cost: 0,
            });
          }
          throw err;
        }

        const cap = Math.min(15000, baseDelayMs * Math.pow(2, attempt - 1));
        const delayMs = Math.max(
          1,
          Math.round(cap * (0.5 + Math.random() * 0.5)),
        );
        console.warn(
          `[GeminiDecisionProvider] Transient error on ${this.model} attempt ${attempt}/${maxRetries + 1}: ${msg.slice(0, 140)}. Retrying in ${delayMs}ms...`,
        );
        await new Promise((resolve) => setTimeout(resolve, delayMs));
      }
    }

    throw new Error("Unreachable retry loop exit");
  }

  static getNoul(
    answers: Record<string, DecisionAnswer> | undefined,
    key: string,
  ): DecisionNoulAnswer | undefined {
    const ans = answers?.[key];
    return ans?.type === "noul" ? ans : undefined;
  }

  static getChoice(
    answers: Record<string, DecisionAnswer> | undefined,
    key: string,
  ): DecisionChoiceAnswer | undefined {
    const ans = answers?.[key];
    return ans?.type === "choice" ? ans : undefined;
  }

  static getScore(
    answers: Record<string, DecisionAnswer> | undefined,
    key: string,
  ): DecisionScoreAnswer | undefined {
    const ans = answers?.[key];
    return ans?.type === "score" ? ans : undefined;
  }
}
