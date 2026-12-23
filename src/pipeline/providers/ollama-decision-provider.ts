import { RunContext } from "../../governance/run-context";
import type {
  DecisionAnswer,
  DecisionEvaluateOptions,
  DecisionEvaluationResult,
  DecisionInputContent,
  DecisionProvider,
  DecisionQuestion,
  DecisionUsage,
} from "./decision-provider";
import {
  DEFAULT_OLLAMA_HOST,
  isOllamaDecisionModel,
  resolveOllamaEndpoint,
  retryOllamaOperation,
} from "./ollama-client";

export const DEFAULT_OLLAMA_DECISION_MODEL = "nimble";
// /v1/systemone enforces a 64 KiB cap on combined text + schema; stay safely below it per chunk.
export const DEFAULT_OLLAMA_DECISION_MAX_BYTES = 48 * 1024;

export interface OllamaDecisionProviderOptions {
  model?: string;
  host?: string;
  cloudHost?: string;
  apiKey?: string;
  runContext?: RunContext;
  phase?: string;
  timeoutMs?: number;
  maxPayloadBytes?: number;
}

/**
 * Tier-0 local System One decision provider targeting Ollama's `/v1/systemone`
 * endpoint (`nimble`, `tev1`, `clef`, `clef-flash`). Gracefully disables itself
 * if the configured daemon or model is unavailable on this machine.
 */
export class OllamaDecisionProvider implements DecisionProvider {
  private model: string;
  private host?: string;
  private cloudHost?: string;
  private apiKey?: string;
  private runContext?: RunContext;
  private defaultPhase: string;
  private timeoutMs: number;
  private maxPayloadBytes: number;
  private lastUsage?: DecisionUsage;
  private unavailable = false;

  constructor(options: OllamaDecisionProviderOptions = {}) {
    this.model = (
      options.model ||
      process.env.OLLAMA_DECISION_MODEL ||
      DEFAULT_OLLAMA_DECISION_MODEL
    ).trim();
    this.host = options.host;
    this.cloudHost = options.cloudHost;
    this.apiKey = options.apiKey;
    this.runContext = options.runContext;
    this.defaultPhase = options.phase || "qa";
    this.timeoutMs = options.timeoutMs ?? 60_000;
    this.maxPayloadBytes =
      options.maxPayloadBytes && options.maxPayloadBytes > 0
        ? options.maxPayloadBytes
        : DEFAULT_OLLAMA_DECISION_MAX_BYTES;
  }

  isAvailable(): boolean {
    return (
      !this.unavailable &&
      Boolean(this.model) &&
      isOllamaDecisionModel(this.model)
    );
  }

  supportsVision(): boolean {
    return false;
  }

  getModel(): string {
    return this.model;
  }

  getLastUsage(): DecisionUsage | undefined {
    return this.lastUsage;
  }

  private normalizeInput(
    input: string | DecisionInputContent | DecisionInputContent[],
  ): { state: string; images: string[]; hasVideo: boolean } {
    if (typeof input === "string") {
      return { state: input, images: [], hasVideo: false };
    }
    const blocks = Array.isArray(input) ? input : [input];
    const textParts: string[] = [];
    const images: string[] = [];
    let hasVideo = false;

    for (const block of blocks) {
      if (!block) continue;
      if (block.type === "text" && typeof (block as any).text === "string") {
        textParts.push((block as any).text);
      } else if (
        block.type === "image" &&
        typeof (block as any).data === "string"
      ) {
        images.push((block as any).data);
      } else if (block.type === "video") {
        hasVideo = true;
      }
    }

    return {
      state: textParts.join("\n").trim(),
      images,
      hasVideo,
    };
  }

  private estimateInputTokens(state: string, imageCount: number): number {
    return Math.max(1, Math.ceil((state.length + imageCount * 4000) / 4));
  }

  private splitQuestionChunks(
    wireModel: string,
    state: string,
    questions: Record<string, DecisionQuestion>,
  ): Array<Record<string, DecisionQuestion>> {
    const entries = Object.entries(questions);
    if (entries.length <= 1) {
      return [questions];
    }
    const baseBytes = Buffer.byteLength(
      JSON.stringify({ model: wireModel, state, questions: {} }),
      "utf8",
    );
    const fullBytes = Buffer.byteLength(
      JSON.stringify({ model: wireModel, state, questions }),
      "utf8",
    );
    if (fullBytes <= this.maxPayloadBytes) {
      return [questions];
    }

    const chunks: Array<Record<string, DecisionQuestion>> = [];
    let current: Record<string, DecisionQuestion> = {};
    let currentBytes = baseBytes;

    for (const [key, q] of entries) {
      const entryBytes = Buffer.byteLength(
        `${JSON.stringify(key)}:${JSON.stringify(q)},`,
        "utf8",
      );
      if (
        Object.keys(current).length > 0 &&
        currentBytes + entryBytes > this.maxPayloadBytes
      ) {
        chunks.push(current);
        current = {};
        currentBytes = baseBytes;
      }
      current[key] = q;
      currentBytes += entryBytes;
    }

    if (Object.keys(current).length > 0) {
      chunks.push(current);
    }
    return chunks;
  }

  async evaluate(
    input: string | DecisionInputContent | DecisionInputContent[],
    questions: Record<string, DecisionQuestion>,
    options?: DecisionEvaluateOptions,
  ): Promise<DecisionEvaluationResult> {
    if (!this.isAvailable()) {
      throw new Error(
        `OllamaDecisionProvider is unavailable (model=${this.model}).`,
      );
    }
    const questionCount = Object.keys(questions).length;
    if (questionCount === 0) {
      throw new Error("OllamaDecisionProvider requires at least 1 question.");
    }

    const { state, images, hasVideo } = this.normalizeInput(input);
    if (hasVideo) {
      throw new Error(
        "OllamaDecisionProvider does not evaluate raw video blocks directly; fall back to frame QA.",
      );
    }
    if (images.length > 0 && !this.supportsVision()) {
      throw new Error(
        `OllamaDecisionProvider (${this.model}) is text-only and does not support vision inputs.`,
      );
    }

    const endpoint = resolveOllamaEndpoint(this.model, {
      host: this.host || DEFAULT_OLLAMA_HOST,
      cloudHost: this.cloudHost,
      apiKey: this.apiKey,
    });
    const url = `${endpoint.baseUrl}/v1/systemone`;
    const questionChunks = this.splitQuestionChunks(
      endpoint.wireModel,
      state,
      questions,
    );

    const phase = options?.phase || this.defaultPhase;
    const purpose = options?.purpose || "decision_gate";
    const estInput =
      this.estimateInputTokens(state, images.length) * questionChunks.length;
    const start = Date.now();
    this.lastUsage = undefined;

    if (this.runContext) {
      const reserveRes = this.runContext.ledger.reserve({
        run_id: this.runContext.runId,
        phase,
        provider: "ollama-llm",
        model: this.model,
        purpose,
        currency: "USD",
        tokens: { input: estInput },
      });
      if (!reserveRes.allowed) {
        throw new Error(`[Governance Cap Blocked] ${reserveRes.reason}`);
      }
    }

    try {
      const mergedAnswers: Record<string, DecisionAnswer> = {};
      let totalInput = 0;
      let totalOutput = 0;

      for (const chunkQuestions of questionChunks) {
        const payload: Record<string, unknown> = {
          model: endpoint.wireModel,
          state,
          questions: chunkQuestions,
          ...(images.length > 0 ? { images } : {}),
        };

        const data = await retryOllamaOperation(
          async () => {
            const timeoutMs = options?.timeoutMs ?? this.timeoutMs;
            const controller =
              timeoutMs > 0 ? new AbortController() : undefined;
            const timer =
              controller && timeoutMs > 0
                ? setTimeout(() => controller.abort(), timeoutMs)
                : undefined;
            try {
              const resp = await fetch(url, {
                method: "POST",
                headers: {
                  "Content-Type": "application/json",
                  ...endpoint.headers,
                },
                body: JSON.stringify(payload),
                ...(controller ? { signal: controller.signal } : {}),
              });
              if (!resp.ok) {
                const errBody = await resp.text().catch(() => "");
                if (resp.status === 404 || resp.status === 501) {
                  this.unavailable = true;
                }
                const err = new Error(
                  `HTTP ${resp.status} from ${url}: ${errBody.slice(0, 400)}`,
                ) as Error & { status?: number };
                err.status = resp.status;
                throw err;
              }
              return (await resp.json()) as any;
            } catch (err) {
              const msg = err instanceof Error ? err.message : String(err ?? "");
              if (/ECONNREFUSED|ENOTFOUND/i.test(msg)) {
                this.unavailable = true;
              }
              throw err;
            } finally {
              if (timer) clearTimeout(timer);
            }
          },
          {
            maxRetries: options?.maxRetries ?? 1,
            baseDelayMs: options?.retryBaseDelayMs ?? 500,
            label: `ollama-decision:${this.model}`,
          },
        );

        Object.assign(mergedAnswers, (data?.answers ?? {}) as Record<string, DecisionAnswer>);
        totalInput += Number(
          data?.usage?.input_tokens ??
            this.estimateInputTokens(state, images.length),
        );
        totalOutput += Number(data?.usage?.output_tokens ?? 0);
      }

      const usage: DecisionUsage = {
        total_input_tokens: totalInput,
        total_output_tokens: totalOutput,
        total_tokens: totalInput + totalOutput,
      };
      this.lastUsage = usage;

      if (this.runContext) {
        this.runContext.ledger.reconcile({
          run_id: this.runContext.runId,
          phase,
          provider: "ollama-llm",
          model: this.model,
          purpose,
          currency: "USD",
          tokens: { input: usage.total_input_tokens, output: 0 },
          duration_ms: Date.now() - start,
          actual_cost: 0,
        });
      }

      return {
        answers: mergedAnswers,
        usage,
        model: this.model,
      };
    } catch (err) {
      if (this.runContext) {
        this.runContext.ledger.reconcile({
          run_id: this.runContext.runId,
          phase,
          provider: "ollama-llm",
          model: this.model,
          purpose: `${purpose}_failed`,
          currency: "USD",
          tokens: { input: estInput, output: 0 },
          duration_ms: Date.now() - start,
          actual_cost: 0,
        });
      }
      throw err;
    }
  }
}
