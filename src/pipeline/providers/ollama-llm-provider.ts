import { z } from "zod";
import { zodToJsonSchema } from "zod-to-json-schema";
import {
  LLMGenerationOptions,
  LLMProvider,
  LLMUsageMetadata,
} from "../../types/providers";
import {
  createOllamaClient,
  extractJsonPayload,
  isOllamaDecisionModel,
  isThinkUnsupportedError,
  retryOllamaOperation,
  stripControlTokens,
} from "./ollama-client";

export interface OllamaLLMProviderOptions {
  keepAlive?: string | number;
  host?: string;
  cloudHost?: string;
  apiKey?: string;
  numCtx?: number;
  maxRetries?: number;
  retryBaseDelayMs?: number;
}

/**
 * Strips JSON-schema boilerplate (`$schema`, `additionalProperties`) so prompt-embedded
 * schemas stay compact and focused on exact field names, types, enums, and `required`.
 */
export function compactJsonSchemaForPrompt(
  schema: unknown,
  seen: WeakSet<object> = new WeakSet(),
): unknown {
  if (schema === null || typeof schema !== "object") {
    return schema;
  }
  if (seen.has(schema)) {
    return {};
  }
  seen.add(schema);

  if (Array.isArray(schema)) {
    return schema.map((item) => compactJsonSchemaForPrompt(item, seen));
  }

  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(schema as Record<string, unknown>)) {
    if (k === "$schema" || k === "additionalProperties") {
      continue;
    }
    out[k] = compactJsonSchemaForPrompt(v, seen);
  }
  return out;
}

/**
 * Groups and formats Zod issues concisely, collapsing numeric array indices into `*`
 * so repeated element errors across large arrays don't drown out top-level fields.
 */
export function formatZodIssuesForRetry(
  err: z.ZodError,
  maxIssues: number = 20,
  maxChars: number = 1500,
): string {
  const grouped = new Map<
    string,
    { pathPattern: string; detail: string; count: number }
  >();

  for (const issue of err.issues) {
    const rawPath =
      issue.path.length > 0
        ? issue.path
            .map((seg) => (typeof seg === "number" ? "*" : String(seg)))
            .join(".")
        : "(root)";
    const extra =
      "expected" in issue && "received" in issue
        ? ` (expected ${String((issue as any).expected)}, received ${String((issue as any).received)})`
        : "";
    const detail = `${issue.message}${extra}`;
    const key = `${rawPath}::${detail}`;
    const existing = grouped.get(key);
    if (existing) {
      existing.count++;
    } else {
      grouped.set(key, { pathPattern: rawPath, detail, count: 1 });
    }
  }

  const lines: string[] = [];
  for (const entry of grouped.values()) {
    const countSuffix = entry.count > 1 ? ` (x${entry.count})` : "";
    lines.push(`- ${entry.pathPattern}${countSuffix}: ${entry.detail}`);
    if (lines.length >= maxIssues) {
      const remaining = grouped.size - lines.length;
      if (remaining > 0) {
        lines.push(`- ...and ${remaining} more distinct schema issue(s).`);
      }
      break;
    }
  }

  const joined = lines.join("\n");
  return joined.length > maxChars ? `${joined.slice(0, maxChars)}...` : joined;
}

function isFormatSchemaUnsupportedError(err: unknown): boolean {
  const status = Number(
    (err as any)?.status_code ?? (err as any)?.status ?? (err as any)?.code,
  );
  const msg = (
    err instanceof Error ? err.message : String(err ?? "")
  ).toLowerCase();
  const isBadRequest =
    status === 400 || msg.includes("400") || msg.includes("invalid");
  return isBadRequest && (msg.includes("format") || msg.includes("schema"));
}

/**
 * LLM provider backed by Ollama — supports local RTX 4090 models (`qwen4:35b-a3b-q4_K_M`,
 * `gemma4:26b`, `inkling-2-mini`) and Ollama Cloud models (`kimi-k3.1-pro:cloud`,
 * `mistral-large-4:cloud`, `gpt-oss:120b-cloud`, etc.) via direct `OLLAMA_API_KEY`
 * or a signed-in local `ollama signin` daemon.
 */
export class OllamaLLMProvider implements LLMProvider {
  private lastUsageMetadata?: LLMUsageMetadata;
  private keepAlive: string | number;
  private providerOptions: OllamaLLMProviderOptions;
  private hasObjectOptions: boolean;
  private noThinkModels = new Set<string>();
  private levelThinkModels = new Set<string>();

  constructor(
    private model: string = process.env.OLLAMA_LLM_MODEL || "qwen4:35b-a3b-q4_K_M",
    keepAliveOrOptions:
      | string
      | number
      | OllamaLLMProviderOptions = process.env.OLLAMA_KEEP_ALIVE ?? "5m",
  ) {
    if (isOllamaDecisionModel(this.model)) {
      throw new Error(
        `Ollama decision model '${this.model}' only supports /v1/systemone via OllamaDecisionProvider, not /api/chat.`,
      );
    }
    if (
      typeof keepAliveOrOptions === "object" &&
      keepAliveOrOptions !== null
    ) {
      this.providerOptions = keepAliveOrOptions;
      this.hasObjectOptions = true;
      this.keepAlive =
        keepAliveOrOptions.keepAlive ?? process.env.OLLAMA_KEEP_ALIVE ?? "5m";
    } else {
      this.providerOptions = {};
      this.hasObjectOptions = false;
      this.keepAlive = keepAliveOrOptions;
    }
  }

  getModel(): string {
    return this.model;
  }

  isCloudModel(): boolean {
    const { isCloud } = createOllamaClient(this.model, {
      host: this.providerOptions.host,
      cloudHost: this.providerOptions.cloudHost,
      apiKey: this.providerOptions.apiKey,
    });
    return isCloud;
  }

  getProviderName(): "ollama-llm" | "ollama-cloud" {
    return this.isCloudModel() ? "ollama-cloud" : "ollama-llm";
  }

  getLastUsageMetadata(): LLMUsageMetadata | undefined {
    return this.lastUsageMetadata;
  }

  private resolveThinkOption(
    wireModel: string,
    options?: LLMGenerationOptions,
  ): boolean | "low" | "medium" | "high" | undefined {
    if (this.noThinkModels.has(wireModel)) {
      return undefined;
    }
    const level = options?.thinkingLevel?.toUpperCase();
    const wantThink = level === "HIGH" || level === "MEDIUM";
    const isGptOss =
      wireModel.toLowerCase().includes("gpt-oss") ||
      this.levelThinkModels.has(wireModel);

    if (isGptOss) {
      return wantThink ? "medium" : "low";
    }
    return wantThink;
  }

  private stripThinkBlocks(text: string): string {
    return stripControlTokens(text)
      .replace(/<think>[\s\S]*?<\/think>/gi, "")
      .trim();
  }

  private recordUsage(response: any): void {
    const promptTokenCount =
      typeof response?.prompt_eval_count === "number"
        ? response.prompt_eval_count
        : undefined;
    const candidatesTokenCount =
      typeof response?.eval_count === "number"
        ? response.eval_count
        : undefined;
    const rawCached =
      response?.cached_tokens ?? response?.prompt_cache_read_tokens;
    const cachedContentTokenCount =
      typeof rawCached === "number" ? rawCached : undefined;

    if (
      promptTokenCount !== undefined ||
      candidatesTokenCount !== undefined ||
      cachedContentTokenCount !== undefined
    ) {
      this.lastUsageMetadata = {
        promptTokenCount,
        candidatesTokenCount,
        totalTokenCount:
          (promptTokenCount ?? 0) + (candidatesTokenCount ?? 0),
        ...(cachedContentTokenCount !== undefined
          ? { cachedContentTokenCount }
          : {}),
      };
    } else {
      this.lastUsageMetadata = undefined;
    }
  }

  private resolveExplicitNumCtx(isDirectCloud: boolean): number | undefined {
    if (isDirectCloud) return undefined;
    if (
      typeof this.providerOptions.numCtx === "number" &&
      Number.isFinite(this.providerOptions.numCtx) &&
      this.providerOptions.numCtx > 0
    ) {
      return Math.round(this.providerOptions.numCtx);
    }
    if (!this.hasObjectOptions && process.env.VITEST === "true") {
      return undefined;
    }
    const envRaw = Number(process.env.OLLAMA_CONTEXT_LENGTH);
    if (Number.isFinite(envRaw) && envRaw > 0) {
      return Math.round(envRaw);
    }
    return undefined;
  }

  private async runChat(
    messages: Array<{ role: "system" | "user"; content: string }>,
    options?: LLMGenerationOptions,
    format?: unknown,
    extraModelOptions?: Record<string, unknown>,
  ): Promise<any> {
    const { client, wireModel, isDirectCloud } = createOllamaClient(
      this.model,
      {
        host: this.providerOptions.host,
        cloudHost: this.providerOptions.cloudHost,
        apiKey: this.providerOptions.apiKey,
      },
    );

    const numCtx = this.resolveExplicitNumCtx(isDirectCloud);
    const mergedOptions: Record<string, unknown> = {
      ...(numCtx !== undefined ? { num_ctx: numCtx } : {}),
      ...(extraModelOptions ?? {}),
    };

    let thinkValue = this.resolveThinkOption(wireModel, options);
    let thinkAdjustments = 0;
    let effectiveFormat = format;
    let formatAdjusted = false;

    return retryOllamaOperation(
      async () => {
        while (true) {
          const payload: Record<string, unknown> = {
            model: wireModel,
            messages,
            ...(effectiveFormat !== undefined ? { format: effectiveFormat } : {}),
            ...(thinkValue !== undefined ? { think: thinkValue } : {}),
            ...(!isDirectCloud ? { keep_alive: this.keepAlive } : {}),
            ...(Object.keys(mergedOptions).length > 0
              ? { options: mergedOptions }
              : {}),
          };

          try {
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
                wireModel.toLowerCase().includes("gpt-oss")
              ) {
                thinkValue = "low";
                this.levelThinkModels.add(wireModel);
              } else {
                thinkValue = undefined;
                this.noThinkModels.add(wireModel);
              }
              console.warn(
                `⚠️ [ollama] Model ${wireModel} rejected think parameter; retrying with think=${String(thinkValue)}`,
              );
              continue;
            }
            if (
              !formatAdjusted &&
              effectiveFormat !== undefined &&
              typeof effectiveFormat === "object" &&
              isFormatSchemaUnsupportedError(err)
            ) {
              formatAdjusted = true;
              effectiveFormat = "json";
              console.warn(
                `⚠️ [ollama] Model ${wireModel} rejected structured schema format (HTTP 400); falling back to format="json"`,
              );
              continue;
            }
            throw err;
          }
        }
      },
      {
        maxRetries: this.providerOptions.maxRetries,
        baseDelayMs: this.providerOptions.retryBaseDelayMs,
        label: `ollama:${this.model}`,
      },
    );
  }

  async generateText(
    prompt: string,
    systemInstruction?: string,
    options?: LLMGenerationOptions,
  ): Promise<string> {
    const messages: Array<{ role: "system" | "user"; content: string }> = [];
    if (systemInstruction) {
      messages.push({ role: "system", content: systemInstruction });
    }
    messages.push({ role: "user", content: prompt });

    this.lastUsageMetadata = undefined;
    const response = await this.runChat(messages, options);
    this.recordUsage(response);

    const text = this.stripThinkBlocks(response?.message?.content || "");
    if (!text) {
      throw new Error(`No response text from Ollama model ${this.model}`);
    }
    return text;
  }

  async generateObject<T>(
    prompt: string,
    schema: z.ZodType<T>,
    systemInstruction?: string,
    options?: LLMGenerationOptions,
  ): Promise<T> {
    const jsonSchema = zodToJsonSchema(schema as any, { $refStrategy: "none" });
    const compactSchema = compactJsonSchemaForPrompt(jsonSchema);
    const schemaInstruction = [
      "[REQUIRED JSON OUTPUT SCHEMA]",
      "Your response MUST be a single valid JSON document strictly conforming to the JSON Schema below.",
      'Use the EXACT property names, value types (object vs array vs string vs number vs boolean), enum values, and every field listed in "required". Do NOT rename keys or wrap single objects in arrays.',
      JSON.stringify(compactSchema),
    ].join("\n");

    const systemContent = systemInstruction
      ? `${systemInstruction}\n\n${schemaInstruction}`
      : schemaInstruction;

    const baseMessages: Array<{ role: "system" | "user"; content: string }> = [
      { role: "system", content: systemContent },
      { role: "user", content: prompt },
    ];

    this.lastUsageMetadata = undefined;
    let response = await this.runChat(baseMessages, options, jsonSchema);
    this.recordUsage(response);
    if (response?.done_reason === "length") {
      console.warn(
        `⚠️ [ollama:${this.model}] Response truncated (done_reason=length); output may be incomplete.`,
      );
    }

    const expectsObject = (jsonSchema as any)?.type === "object";
    const attemptParse = (raw: string): T => {
      const cleaned = extractJsonPayload(raw);
      let parsed = JSON.parse(cleaned);
      if (
        expectsObject &&
        Array.isArray(parsed) &&
        parsed.length === 1 &&
        parsed[0] !== null &&
        typeof parsed[0] === "object" &&
        !Array.isArray(parsed[0])
      ) {
        parsed = parsed[0];
      }
      const validated = schema.safeParse(parsed);
      if (!validated.success) {
        throw validated.error;
      }
      return validated.data;
    };

    try {
      return attemptParse(response?.message?.content || "");
    } catch (firstErr) {
      if (firstErr instanceof z.ZodError) {
        const issueSummary = formatZodIssuesForRetry(firstErr);
        console.warn(
          `⚠️ [ollama:${this.model}] Schema validation failed; retrying with explicit field fixes:\n${issueSummary}`,
        );
        const retryMessages: Array<{ role: "system" | "user"; content: string }> = [
          { role: "system", content: systemContent },
          {
            role: "user",
            content: `${prompt}\n\n[PREVIOUS ATTEMPT FAILED SCHEMA VALIDATION]\nFix EVERY schema error listed below and adhere strictly to [REQUIRED JSON OUTPUT SCHEMA]:\n${issueSummary}\n\nReturn ONLY the corrected valid JSON object.`,
          },
        ];
        response = await this.runChat(retryMessages, options, jsonSchema);
        this.recordUsage(response);
        if (response?.done_reason === "length") {
          console.warn(
            `⚠️ [ollama:${this.model}] Retry response truncated (done_reason=length).`,
          );
        }
        return attemptParse(response?.message?.content || "");
      }

      console.warn(
        `⚠️ [ollama:${this.model}] Structured JSON parse failed (${
          firstErr instanceof Error ? firstErr.message : String(firstErr)
        }); retrying with strict JSON + repeat_penalty...`,
      );
      const retryMessages: Array<{ role: "system" | "user"; content: string }> = [
        { role: "system", content: systemContent },
        {
          role: "user",
          content: `${prompt}\n\nIMPORTANT: Return ONLY valid JSON matching the schema. Do not include prose, markdown fences, or control tokens.`,
        },
      ];
      response = await this.runChat(retryMessages, options, jsonSchema, {
        repeat_penalty: 1.15,
      });
      this.recordUsage(response);
      return attemptParse(response?.message?.content || "");
    }
  }

  /**
   * Unloads local model from GPU VRAM immediately (`keep_alive: 0`) before ComfyUI starts.
   * No-op for Ollama Cloud models since they run remotely.
   */
  async unload(): Promise<void> {
    const { client, wireModel, isCloud } = createOllamaClient(this.model, {
      host: this.providerOptions.host,
      cloudHost: this.providerOptions.cloudHost,
      apiKey: this.providerOptions.apiKey,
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
}
