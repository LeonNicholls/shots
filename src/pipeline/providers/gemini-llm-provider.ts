import { GoogleGenAI } from "@google/genai";
import { z } from "zod";
import {
  LLMGenerationOptions,
  LLMProvider,
  LLMUsageMetadata,
} from "../../types/providers";
import { zodToJsonSchema } from "zod-to-json-schema";
import { DISABLED_SAFETY_SETTINGS } from "../../types/safety";

export type ThinkingLevelOption = "MINIMAL" | "LOW" | "MEDIUM" | "HIGH";
export type ServiceTierOption = "standard" | "flex" | "priority";
export type CacheControlOption = "auto" | "off";

export interface GeminiGenerationOptions extends LLMGenerationOptions {
  httpOptions?: { timeout?: number; extraBody?: Record<string, unknown> };
  thinkingLevel?: ThinkingLevelOption;
  serviceTier?: ServiceTierOption;
  cacheControl?: CacheControlOption;
  maxRetries?: number;
  retryBaseDelayMs?: number;
}

const NO_THINKING_LEVEL_MODELS = new Set<string>();
const NO_SERVICE_TIER_MODELS = new Set<string>();
const NO_CACHE_CONTROL_MODELS = new Set<string>();
const FLEX_DEFAULT_TIMEOUT_MS = 600_000;
const TRANSIENT_STATUS_CODES = new Set([408, 429, 500, 502, 503, 504]);
const TRANSIENT_MESSAGE_PATTERN =
  /\b(408|429|500|502|503|504|DEADLINE_EXCEEDED|UNAVAILABLE|RESOURCE_EXHAUSTED|INTERNAL|timed?\s*out|ECONNRESET|ETIMEDOUT|EAI_AGAIN|fetch\s+failed|socket\s+hang\s+up|terminated|Incomplete\s+JSON\s+segment|Transient\s+empty\s+response|No\s+response\s+text\s+from\s+Gemini)\b/i;

/**
 * LLM provider implementation using Google Gemini API.
 */
export class GeminiLLMProvider implements LLMProvider {
  private ai: any;
  private lastUsageMetadata?: LLMUsageMetadata;

  /**
   * @param apiKey Google Gemini API key.
   * @param model Model name.
   * @param defaultServiceTier Optional default service tier (standard, flex, priority).
   */
  constructor(
    public apiKey: string,
    private model: string = process.env.GEMINI_MODEL || "gemini-helium",
    private defaultServiceTier?: ServiceTierOption,
  ) {
    this.ai = new GoogleGenAI({ apiKey });
  }

  getModel(): string {
    return this.model;
  }

  getServiceTier(): ServiceTierOption | undefined {
    return this.resolveServiceTier();
  }

  getLastUsageMetadata(): LLMUsageMetadata | undefined {
    return this.lastUsageMetadata;
  }

  private supportsThinkingLevel(model: string): boolean {
    if (NO_THINKING_LEVEL_MODELS.has(model)) return false;
    return !/^gemini-(1\.|2\.0)/i.test(model);
  }

  private resolveThinkingLevel(
    explicit: ThinkingLevelOption | undefined,
    hasResponseSchema: boolean,
  ): ThinkingLevelOption {
    const isGemini4 = /^gemini-4/i.test(this.model);
    const clampIfGemini4 = (level: ThinkingLevelOption): ThinkingLevelOption =>
      level === "MINIMAL" && isGemini4 ? "LOW" : level;

    if (explicit) {
      return clampIfGemini4(explicit);
    }
    const envLevel = process.env.GEMINI_THINKING_LEVEL?.trim().toLowerCase();
    if (envLevel === "minimal") return clampIfGemini4("MINIMAL");
    if (envLevel === "low") return "LOW";
    if (envLevel === "medium") return "MEDIUM";
    if (envLevel === "high" || envLevel === "extra_high") return "HIGH";
    if (/flash-lite/i.test(this.model)) return clampIfGemini4("MINIMAL");
    return hasResponseSchema ? "LOW" : "MEDIUM";
  }

  private resolveServiceTier(
    explicit?: ServiceTierOption,
  ): ServiceTierOption | undefined {
    if (NO_SERVICE_TIER_MODELS.has(this.model)) return undefined;
    const raw = (
      explicit ??
      this.defaultServiceTier ??
      process.env.GEMINI_SERVICE_TIER
    )
      ?.trim()
      .toLowerCase();
    if (raw === "flex" || raw === "priority") {
      return raw;
    }
    return undefined;
  }

  private isServiceTierUnsupportedError(err: unknown): boolean {
    const msg = err instanceof Error ? err.message : String(err ?? "");
    const status = Number((err as any)?.status ?? (err as any)?.code);
    const isBadRequest =
      status === 400 || /\b400\b|INVALID_ARGUMENT/.test(msg);
    return isBadRequest && /service_?tier/i.test(msg);
  }

  private resolveCacheControl(
    explicit?: CacheControlOption,
  ): CacheControlOption | undefined {
    if (!/^gemini-(?:4|helium)/i.test(this.model) || NO_CACHE_CONTROL_MODELS.has(this.model)) {
      return undefined;
    }
    const envMode = process.env.GEMINI_CACHE_CONTROL?.trim().toLowerCase();
    if (envMode === "auto") return "auto";
    if (envMode === "off") return "off";
    return explicit ?? "off";
  }

  private isCacheControlUnsupportedError(err: unknown): boolean {
    const msg = err instanceof Error ? err.message : String(err ?? "");
    const status = Number((err as any)?.status ?? (err as any)?.code);
    const isBadRequest =
      status === 400 || /\b400\b|INVALID_ARGUMENT/.test(msg);
    return isBadRequest && /cache_?control/i.test(msg);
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
      return assembled;
    }
    return typeof response?.text === "string" ? response.text : "";
  }

  private isThinkingUnsupportedError(err: unknown): boolean {
    const msg = err instanceof Error ? err.message : String(err ?? "");
    const status = Number((err as any)?.status ?? (err as any)?.code);
    const isBadRequest =
      status === 400 || /\b400\b|INVALID_ARGUMENT/.test(msg);
    return isBadRequest && /thinking/i.test(msg);
  }

  private isTransientError(err: unknown): boolean {
    const status = Number((err as any)?.status ?? (err as any)?.code);
    if (TRANSIENT_STATUS_CODES.has(status)) return true;
    const msg = err instanceof Error ? err.message : String(err ?? "");
    return TRANSIENT_MESSAGE_PATTERN.test(msg);
  }

  private captureUsageMetadata(
    usageMetadata: any,
    activeServiceTier: ServiceTierOption | undefined,
  ): void {
    if (!usageMetadata) return;
    const prev = this.lastUsageMetadata || {};
    const merged: LLMUsageMetadata = {
      ...prev,
      ...usageMetadata,
    };
    const rawCached =
      usageMetadata.cachedContentTokenCount ?? prev.cachedContentTokenCount;
    if (rawCached !== undefined) {
      const parsedCached = Number(rawCached);
      if (Number.isFinite(parsedCached)) {
        merged.cachedContentTokenCount = parsedCached;
      }
    }
    const rawPrompt = usageMetadata.promptTokenCount ?? prev.promptTokenCount;
    if (rawPrompt !== undefined) {
      const parsedPrompt = Number(rawPrompt);
      if (Number.isFinite(parsedPrompt)) {
        merged.promptTokenCount = parsedPrompt;
      }
    }
    if (activeServiceTier && !merged.serviceTier) {
      merged.serviceTier = activeServiceTier;
    }
    this.lastUsageMetadata = merged;
  }

  private async executeWithRetry(
    buildConfig: () => Record<string, any>,
    prompt: string,
    hasResponseSchema: boolean,
    options?: GeminiGenerationOptions,
  ): Promise<{ text: string; finishReason?: string }> {
    const maxRetries = options?.maxRetries ?? 3;
    const baseDelayMs = options?.retryBaseDelayMs ?? 2000;
    let currentLevel: ThinkingLevelOption | undefined =
      this.supportsThinkingLevel(this.model)
        ? this.resolveThinkingLevel(options?.thinkingLevel, hasResponseSchema)
        : undefined;
    let currentServiceTier: ServiceTierOption | undefined =
      this.resolveServiceTier(options?.serviceTier);
    let currentCacheControl: CacheControlOption | undefined =
      this.resolveCacheControl(options?.cacheControl);

    for (let attempt = 1; attempt <= maxRetries + 1; attempt++) {
      while (true) {
        const config = buildConfig();
        if (currentLevel !== undefined) {
          config.thinkingConfig = { thinkingLevel: currentLevel };
        }
        if (currentServiceTier !== undefined) {
          config.serviceTier = currentServiceTier as any;
        }
        const mergedHttpOptions: {
          timeout?: number;
          extraBody?: Record<string, unknown>;
        } = {};
        if (options?.httpOptions?.timeout && options.httpOptions.timeout > 0) {
          mergedHttpOptions.timeout = options.httpOptions.timeout;
        } else if (currentServiceTier === "flex") {
          mergedHttpOptions.timeout = FLEX_DEFAULT_TIMEOUT_MS;
        }
        if (options?.httpOptions?.extraBody) {
          mergedHttpOptions.extraBody = { ...options.httpOptions.extraBody };
        }
        if (currentCacheControl === "off") {
          mergedHttpOptions.extraBody = {
            ...(mergedHttpOptions.extraBody ?? {}),
            cacheControl: { mode: "OFF" },
          };
        }
        if (
          mergedHttpOptions.timeout !== undefined ||
          mergedHttpOptions.extraBody !== undefined
        ) {
          config.httpOptions = mergedHttpOptions;
        }

        const request = {
          model: this.model,
          contents: [{ role: "user", parts: [{ text: prompt }] }],
          config,
        };

        try {
          let text = "";
          let finishReason: string | undefined;
          this.lastUsageMetadata = undefined;

          if (typeof this.ai?.models?.generateContentStream === "function") {
            const stream = await this.ai.models.generateContentStream(request);
            for await (const chunk of stream) {
              text += this.extractNonThoughtText(chunk);
              const chunkFinish = chunk?.candidates?.[0]?.finishReason;
              if (chunkFinish) finishReason = chunkFinish;
              if (chunk?.usageMetadata) {
                this.captureUsageMetadata(
                  chunk.usageMetadata,
                  currentServiceTier,
                );
              }
            }
            if (
              !text.trim() &&
              (!finishReason || finishReason === "STOP" || finishReason === "OTHER") &&
              typeof this.ai?.models?.generateContent === "function"
            ) {
              const fallbackResp = await this.ai.models.generateContent(request);
              text = this.extractNonThoughtText(fallbackResp);
              finishReason =
                fallbackResp?.candidates?.[0]?.finishReason ?? finishReason;
              if (fallbackResp?.usageMetadata) {
                this.captureUsageMetadata(
                  fallbackResp.usageMetadata,
                  currentServiceTier,
                );
              }
            }
          } else {
            const response = await this.ai.models.generateContent(request);
            text = this.extractNonThoughtText(response);
            finishReason = response?.candidates?.[0]?.finishReason;
            if (response?.usageMetadata) {
              this.captureUsageMetadata(
                response.usageMetadata,
                currentServiceTier,
              );
            }
          }

          if (
            !text.trim() &&
            (!finishReason || finishReason === "STOP" || finishReason === "OTHER")
          ) {
            throw new Error(
              `Transient empty response: No response text from Gemini (finishReason=${finishReason})`,
            );
          }

          return { text, finishReason };
        } catch (err) {
          if (currentLevel !== undefined && this.isThinkingUnsupportedError(err)) {
            NO_THINKING_LEVEL_MODELS.add(this.model);
            currentLevel = undefined;
            continue;
          }
          if (
            currentServiceTier !== undefined &&
            this.isServiceTierUnsupportedError(err)
          ) {
            NO_SERVICE_TIER_MODELS.add(this.model);
            currentServiceTier = undefined;
            continue;
          }
          if (
            currentCacheControl === "off" &&
            this.isCacheControlUnsupportedError(err)
          ) {
            NO_CACHE_CONTROL_MODELS.add(this.model);
            currentCacheControl = "auto";
            continue;
          }

          const msg = err instanceof Error ? err.message : String(err ?? "");
          if (!this.isTransientError(err) || attempt > maxRetries) {
            throw err;
          }

          if (
            /504|DEADLINE_EXCEEDED|timed?\s*out/i.test(msg) &&
            currentLevel &&
            currentLevel !== "LOW" &&
            currentLevel !== "MINIMAL"
          ) {
            currentLevel = "LOW";
          }

          if (
            attempt === maxRetries &&
            currentServiceTier === "flex" &&
            process.env.GEMINI_FLEX_FALLBACK_STANDARD !== "0"
          ) {
            console.warn(
              `[GeminiLLMProvider] Flex tier saturated on ${this.model}; falling back to standard tier for final retry.`,
            );
            currentServiceTier = undefined;
          }

          const cap = Math.min(30000, baseDelayMs * Math.pow(2, attempt - 1));
          const delayMs = Math.max(
            1,
            Math.round(cap * (0.5 + Math.random() * 0.5)),
          );
          console.warn(
            `[GeminiLLMProvider] Transient error on ${this.model} attempt ${attempt}/${maxRetries + 1}: ${msg.slice(0, 160)}. Retrying in ${delayMs}ms...`,
          );
          await new Promise((resolve) => setTimeout(resolve, delayMs));
          break;
        }
      }
    }

    throw new Error("Unreachable retry loop exit");
  }

  /**
   * Generates a plain text response from the LLM.
   */
  async generateText(
    prompt: string,
    systemInstruction?: string,
    options?: GeminiGenerationOptions,
  ): Promise<string> {
    const { text, finishReason } = await this.executeWithRetry(
      () => ({
        systemInstruction,
        maxOutputTokens: 64000,
        safetySettings: DISABLED_SAFETY_SETTINGS as any,
      }),
      prompt,
      false,
      options,
    );

    if (!text) {
      throw new Error(
        `No response text from Gemini. Finish Reason: ${finishReason}`,
      );
    }
    return text;
  }

  /**
   * Generates a structured object based on a prompt and a Zod schema.
   */
  async generateObject<T>(
    prompt: string,
    schema: z.ZodSchema<T>,
    systemInstruction?: string,
    options?: GeminiGenerationOptions,
  ): Promise<T> {
    const jsonSchema: any = zodToJsonSchema(schema, { $refStrategy: "none" });

    /**
     * Recursively removes 'description', 'default', '$schema', and 'additionalProperties' keys
     * from the JSON schema to ensure compatibility with the Gemini responseSchema API.
     */
    const stripSchema = (obj: any): any => {
      if (Array.isArray(obj)) {
        return obj.map(stripSchema);
      } else if (typeof obj === "object" && obj !== null) {
        const newObj: any = {};
        for (const key in obj) {
          if (
            key === "default" ||
            key === "$schema" ||
            key === "additionalProperties"
          )
            continue;
          newObj[key] = stripSchema(obj[key]);
        }
        return newObj;
      }
      return obj;
    };

    const unwrappedSchema = stripSchema(jsonSchema);

    const { text, finishReason } = await this.executeWithRetry(
      () => ({
        systemInstruction,
        maxOutputTokens: 64000,
        responseMimeType: "application/json",
        responseSchema: unwrappedSchema,
        safetySettings: DISABLED_SAFETY_SETTINGS as any,
      }),
      prompt,
      true,
      options,
    );

    if (!text) {
      throw new Error(
        `No response text from Gemini. Finish Reason: ${finishReason}`,
      );
    }

    if (finishReason === "MAX_TOKENS") {
      console.error(
        `❌ Failed to parse or validate LLM response. \n      Finish Reason: ${finishReason}\n      Text Length: ${text?.length}\n      End of text: ${text?.slice(-100)}`,
      );
      const err = new Error(
        `LLM output truncated (MAX_TOKENS). Text length: ${text.length}. Output exceeded the ${64000} token limit.`,
      );
      err.name = "MaxTokensError";
      throw err;
    }

    try {
      let json = JSON.parse(text);

      /**
       * Recursively attempts to parse string values that look like JSON objects or arrays.
       */
      const deepParse = (obj: any): any => {
        if (typeof obj === "string") {
          const trimmed = obj.trim();
          if (
            (trimmed.startsWith("{") && trimmed.endsWith("}")) ||
            (trimmed.startsWith("[") && trimmed.endsWith("]"))
          ) {
            try {
              const parsed = JSON.parse(trimmed);
              return deepParse(parsed);
            } catch (e) {
              return obj;
            }
          }
          return obj;
        } else if (Array.isArray(obj)) {
          return obj.map(deepParse);
        } else if (typeof obj === "object" && obj !== null) {
          const newObj: any = {};
          for (const key in obj) {
            newObj[key] = deepParse(obj[key]);
          }
          return newObj;
        }
        return obj;
      };

      json = deepParse(json);

      // Normalization Logic: If the schema expects a list of objects but we got a list of strings,
      // attempt to convert them based on common CineNode patterns.
      if (typeof json === "object" && json !== null) {
        const normalizeToStringObjects = (
          key: string,
          properties: string[],
        ) => {
          if (Array.isArray(json[key])) {
            json[key] = json[key].map((item: any) => {
              if (typeof item === "string") {
                const obj: any = {};
                properties.forEach((prop, index) => {
                  obj[prop] = index === 0 ? item : ""; // Put the string in the first property (usually 'id')
                });
                return obj;
              }
              return item;
            });
          }
        };
        normalizeToStringObjects("characters", [
          "id",
          "dna_prompt",
          "voice_ref_wav",
        ]);
        normalizeToStringObjects("locations", ["id", "location_prompt"]);
      }

      // Filter out nulls from common list fields
      if (typeof json === "object" && json !== null) {
        const listFields = ["characters", "locations", "scenes", "shots"];
        for (const field of listFields) {
          if (Array.isArray(json[field])) {
            json[field] = json[field].filter((item: any) => item !== null);
          }
        }
      }

      /**
       * Structural Recovery: If validation fails, try to find the actual data
       * buried inside hallucinated container keys.
       */
      const findData = (obj: any, targetSchema: z.ZodSchema<any>): any => {
        if (targetSchema.safeParse(obj).success) return obj;
        if (Array.isArray(obj)) {
          for (const item of obj) {
            const found = findData(item, targetSchema);
            if (found) return found;
          }
        } else if (typeof obj === "object" && obj !== null) {
          for (const key in obj) {
            const found = findData(obj[key], targetSchema);
            if (found) return found;
          }
        }
        return null;
      };

      const recovered = findData(json, schema);
      if (recovered) {
        json = recovered;
      }

      const result = schema.safeParse(json);
      if (!result.success) {
        console.error(
          "❌ Zod Validation Failed. JSON received:",
          JSON.stringify(json, null, 2),
        );
        throw result.error;
      }
      return result.data;
    } catch (error) {
      console.error(`❌ Failed to parse or validate LLM response. 
      Finish Reason: ${finishReason}
      Text Length: ${text?.length}
      End of text: ${text?.slice(-100)}`);
      throw error;
    }
  }
}
