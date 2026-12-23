import { describe, it, expect, vi, beforeEach } from "vitest";
import { GeminiLLMProvider } from "../src/pipeline/providers/gemini-llm-provider";
import { z } from "zod";
import { GoogleGenAI } from "@google/genai";

vi.mock("@google/genai");

describe("GeminiLLMProvider", () => {
  let provider: GeminiLLMProvider;
  const mockGenerateContent = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();
    (GoogleGenAI as any).mockImplementation(function () {
      return {
        models: {
          generateContent: mockGenerateContent,
        },
      };
    });
    provider = new GeminiLLMProvider("test-api-key", "gemini-2.0-flash");
  });

  it("should generate a validated object using native JSON mode", async () => {
    const schema = z.object({
      test: z.string(),
    });
    const mockResponse = {
      candidates: [
        {
          content: {
            parts: [
              {
                text: JSON.stringify({ test: "success" }),
              },
            ],
          },
        },
      ],
    };
    mockGenerateContent.mockResolvedValue(mockResponse);

    const result = await provider.generateObject("test prompt", schema);

    expect(result).toEqual({ test: "success" });
    expect(mockGenerateContent).toHaveBeenCalledWith(
      expect.objectContaining({
        contents: [{ role: "user", parts: [{ text: "test prompt" }] }],
        config: expect.objectContaining({
          responseMimeType: "application/json",
          responseSchema: expect.anything(),
        }),
      }),
    );
  });

  it("should throw an error if validation fails", async () => {
    const schema = z.object({
      test: z.string(),
    });
    const mockResponse = {
      candidates: [
        {
          content: {
            parts: [
              {
                text: JSON.stringify({ not_test: "fail" }),
              },
            ],
          },
        },
      ],
    };
    mockGenerateContent.mockResolvedValue(mockResponse);

    await expect(
      provider.generateObject("test prompt", schema),
    ).rejects.toThrow();
  });

  it("streams chunks, excludes thought parts, sets LOW thinkingLevel, and omits default timeout clamp", async () => {
    const mockGenerateContentStream = vi.fn().mockImplementation(async () => {
      async function* stream() {
        yield {
          candidates: [
            {
              content: {
                parts: [{ text: "internal reasoning...", thought: true }],
              },
            },
          ],
        };
        yield {
          candidates: [
            {
              content: {
                parts: [{ text: '{"test":' }],
              },
            },
          ],
        };
        yield {
          candidates: [
            {
              content: {
                parts: [{ text: '"streamed"}' }],
              },
              finishReason: "STOP",
            },
          ],
        };
      }
      return stream();
    });

    (GoogleGenAI as any).mockImplementation(function () {
      return {
        models: {
          generateContent: mockGenerateContent,
          generateContentStream: mockGenerateContentStream,
        },
      };
    });

    const schema = z.object({ test: z.string() });
    const carbonProvider = new GeminiLLMProvider(
      "test-api-key",
      "gemini-4-neon",
    );
    const result = await carbonProvider.generateObject("test prompt", schema);

    expect(result).toEqual({ test: "streamed" });
    expect(mockGenerateContent).not.toHaveBeenCalled();
    expect(mockGenerateContentStream).toHaveBeenCalledTimes(1);
    const firstConfig = mockGenerateContentStream.mock.calls[0][0].config;
    expect(firstConfig.thinkingConfig).toEqual({ thinkingLevel: "LOW" });
    expect(firstConfig.httpOptions).toEqual({
      extraBody: { cacheControl: { mode: "OFF" } },
    });

    await carbonProvider.generateObject("test prompt", schema, undefined, {
      httpOptions: { timeout: 45000 },
    });
    const secondConfig = mockGenerateContentStream.mock.calls[1][0].config;
    expect(secondConfig.httpOptions).toEqual({
      timeout: 45000,
      extraBody: { cacheControl: { mode: "OFF" } },
    });
  });

  it("retries transient 504 DEADLINE_EXCEEDED and mid-stream 503 UNAVAILABLE errors without leaking partial chunks", async () => {
    let callCount = 0;
    const mockGenerateContentStream = vi.fn().mockImplementation(async () => {
      callCount += 1;
      if (callCount === 1) {
        throw new Error(
          '{"error":{"code":504,"message":"Deadline expired before operation could complete.","status":"DEADLINE_EXCEEDED"}}',
        );
      }
      if (callCount === 2) {
        async function* failingStream() {
          yield {
            candidates: [{ content: { parts: [{ text: '{"te' }] } }],
          };
          throw new Error("503 UNAVAILABLE");
        }
        return failingStream();
      }
      async function* okStream() {
        yield {
          candidates: [
            {
              content: { parts: [{ text: '{"test":"recovered"}' }] },
              finishReason: "STOP",
            },
          ],
        };
      }
      return okStream();
    });

    (GoogleGenAI as any).mockImplementation(function () {
      return {
        models: {
          generateContentStream: mockGenerateContentStream,
        },
      };
    });

    const schema = z.object({ test: z.string() });
    const carbonProvider = new GeminiLLMProvider(
      "test-api-key",
      "gemini-4-neon",
    );
    const result = await carbonProvider.generateObject(
      "test prompt",
      schema,
      undefined,
      {
        retryBaseDelayMs: 1,
      } as any,
    );

    expect(result).toEqual({ test: "recovered" });
    expect(mockGenerateContentStream).toHaveBeenCalledTimes(3);
  });

  it("does not retry non-transient 403 or Zod validation errors", async () => {
    const mockGenerateContentStream = vi
      .fn()
      .mockRejectedValue(new Error("403 PERMISSION_DENIED"));
    (GoogleGenAI as any).mockImplementation(function () {
      return {
        models: {
          generateContentStream: mockGenerateContentStream,
        },
      };
    });

    const schema = z.object({ test: z.string() });
    const carbonProvider = new GeminiLLMProvider(
      "test-api-key",
      "gemini-4-neon",
    );
    await expect(
      carbonProvider.generateObject("test prompt", schema, undefined, {
        retryBaseDelayMs: 1,
      } as any),
    ).rejects.toThrow("403 PERMISSION_DENIED");
    expect(mockGenerateContentStream).toHaveBeenCalledTimes(1);

    mockGenerateContentStream.mockReset();
    mockGenerateContentStream.mockImplementation(async () => {
      async function* badSchemaStream() {
        yield {
          candidates: [
            {
              content: {
                parts: [{ text: JSON.stringify({ wrong: "shape" }) }],
              },
              finishReason: "STOP",
            },
          ],
        };
      }
      return badSchemaStream();
    });

    await expect(
      carbonProvider.generateObject("test prompt", schema, undefined, {
        retryBaseDelayMs: 1,
      } as any),
    ).rejects.toThrow();
    expect(mockGenerateContentStream).toHaveBeenCalledTimes(1);
  });

  it("disables thinkingConfig and retries immediately when a model rejects thinking_level with 400", async () => {
    let callCount = 0;
    const mockGenerateContentStream = vi.fn().mockImplementation(async () => {
      callCount += 1;
      if (callCount === 1) {
        throw new Error(
          "400 INVALID_ARGUMENT: thinking_level is not supported by this model",
        );
      }
      async function* okStream() {
        yield {
          candidates: [
            {
              content: { parts: [{ text: '{"test":"fallback-ok"}' }] },
              finishReason: "STOP",
            },
          ],
        };
      }
      return okStream();
    });

    (GoogleGenAI as any).mockImplementation(function () {
      return {
        models: {
          generateContentStream: mockGenerateContentStream,
        },
      };
    });

    const schema = z.object({ test: z.string() });
    const customProvider = new GeminiLLMProvider(
      "test-api-key",
      "gemini-custom-no-thinking",
    );
    const result = await customProvider.generateObject("test prompt", schema);

    expect(result).toEqual({ test: "fallback-ok" });
    expect(mockGenerateContentStream).toHaveBeenCalledTimes(2);
    expect(
      mockGenerateContentStream.mock.calls[0][0].config.thinkingConfig,
    ).toEqual({ thinkingLevel: "LOW" });
    expect(
      mockGenerateContentStream.mock.calls[1][0].config.thinkingConfig,
    ).toBeUndefined();
  });

  it("falls back once to generateContent when stream returns empty text with STOP/undefined, retries within backoff loop, and does not retry on SAFETY", async () => {
    let streamCalls = 0;
    const mockGenerateContentStream = vi.fn().mockImplementation(async () => {
      streamCalls += 1;
      async function* emptyStream() {
        yield {
          candidates: [
            {
              content: { parts: [] },
              finishReason: streamCalls === 1 ? "STOP" : undefined,
            },
          ],
        };
      }
      return emptyStream();
    });

    let nonStreamCalls = 0;
    const mockGenerateContent = vi.fn().mockImplementation(async () => {
      nonStreamCalls += 1;
      if (nonStreamCalls === 1) {
        return {
          candidates: [{ content: { parts: [] }, finishReason: "STOP" }],
        };
      }
      return {
        candidates: [
          {
            content: { parts: [{ text: "Recovered after retry fallback" }] },
            finishReason: "STOP",
          },
        ],
      };
    });

    (GoogleGenAI as any).mockImplementation(function () {
      return {
        models: {
          generateContentStream: mockGenerateContentStream,
          generateContent: mockGenerateContent,
        },
      };
    });

    const p = new GeminiLLMProvider("test-api-key", "gemini-4-neon");
    const out = await p.generateText("optimize prompt", "system", {
      retryBaseDelayMs: 1,
    } as any);

    expect(out).toBe("Recovered after retry fallback");
    expect(streamCalls).toBe(2);
    expect(nonStreamCalls).toBe(2);

    // SAFETY finishReason with empty text must NOT trigger non-stream fallback or retries
    streamCalls = 0;
    nonStreamCalls = 0;
    mockGenerateContentStream.mockImplementation(async () => {
      streamCalls += 1;
      async function* safetyStream() {
        yield {
          candidates: [{ content: { parts: [] }, finishReason: "SAFETY" }],
        };
      }
      return safetyStream();
    });

    await expect(
      p.generateText("blocked prompt", "system", {
        retryBaseDelayMs: 1,
      } as any),
    ).rejects.toThrow(/Finish Reason: SAFETY/);
    expect(streamCalls).toBe(1);
    expect(nonStreamCalls).toBe(0);
  });

  it("preserves MINIMAL thinking on gemini-helium and gemini-helium, and clamps MINIMAL to LOW on Gemini 4", async () => {
    const mockGenerateContentStream = vi.fn().mockImplementation(async () => {
      async function* stream() {
        yield {
          candidates: [
            {
              content: { parts: [{ text: "ok" }] },
              finishReason: "STOP",
            },
          ],
        };
      }
      return stream();
    });

    (GoogleGenAI as any).mockImplementation(function () {
      return {
        models: {
          generateContent: mockGenerateContent,
          generateContentStream: mockGenerateContentStream,
        },
      };
    });

    const flashLite = new GeminiLLMProvider(
      "test-key",
      "gemini-helium",
      "standard",
    );
    await flashLite.generateText("rewrite", "sys");
    expect(
      mockGenerateContentStream.mock.calls[0][0].config.thinkingConfig,
    ).toEqual({
      thinkingLevel: "MINIMAL",
    });

    const gemini4 = new GeminiLLMProvider(
      "test-key",
      "gemini-helium",
      "standard",
    );
    await gemini4.generateText("rewrite", "sys", { thinkingLevel: "MINIMAL" });
    expect(
      mockGenerateContentStream.mock.calls[1][0].config.thinkingConfig,
    ).toEqual({
      thinkingLevel: "LOW",
    });

    const helium = new GeminiLLMProvider(
      "test-key",
      "gemini-helium",
      "standard",
    );
    await helium.generateText("rewrite", "sys", { thinkingLevel: "MINIMAL" });
    expect(
      mockGenerateContentStream.mock.calls[2][0].config.thinkingConfig,
    ).toEqual({
      thinkingLevel: "MINIMAL",
    });
  });

  it("applies Flex serviceTier with 600s default timeout and falls back to standard on final 503", async () => {
    let calls = 0;
    const seenConfigs: any[] = [];
    const mockGenerateContentStream = vi
      .fn()
      .mockImplementation(async (req: any) => {
        seenConfigs.push(req.config);
        calls += 1;
        if (calls <= 2) {
          throw new Error("503 UNAVAILABLE");
        }
        async function* stream() {
          yield {
            candidates: [
              {
                content: { parts: [{ text: "flex recovered" }] },
                finishReason: "STOP",
              },
            ],
            usageMetadata: {
              promptTokenCount: 5000,
              candidatesTokenCount: 100,
              cachedContentTokenCount: 4000,
            },
          };
        }
        return stream();
      });

    (GoogleGenAI as any).mockImplementation(function () {
      return {
        models: {
          generateContent: mockGenerateContent,
          generateContentStream: mockGenerateContentStream,
        },
      };
    });

    const flexProvider = new GeminiLLMProvider(
      "test-key",
      "gemini-helium",
      "flex",
    );
    const out = await flexProvider.generateText("prompt", "sys", {
      maxRetries: 2,
      retryBaseDelayMs: 1,
    });

    expect(out).toBe("flex recovered");
    expect(seenConfigs[0].serviceTier).toBe("flex");
    expect(seenConfigs[0].httpOptions).toEqual({
      timeout: 600_000,
      extraBody: { cacheControl: { mode: "OFF" } },
    });
    expect(seenConfigs[1].serviceTier).toBe("flex");
    // Final retry drops serviceTier to fall back to Standard
    expect(seenConfigs[2].serviceTier).toBeUndefined();
    expect(flexProvider.getLastUsageMetadata()?.cachedContentTokenCount).toBe(
      4000,
    );
  });

  it("merges stream usageMetadata chunks so cachedContentTokenCount is preserved if trailing chunk omits it", async () => {
    const mockGenerateContentStream = vi.fn().mockImplementation(async () => {
      async function* stream() {
        yield {
          candidates: [{ content: { parts: [{ text: "hello " }] } }],
          usageMetadata: {
            promptTokenCount: 6000,
            cachedContentTokenCount: 4500,
          },
        };
        yield {
          candidates: [
            {
              content: { parts: [{ text: "world" }] },
              finishReason: "STOP",
            },
          ],
          usageMetadata: {
            candidatesTokenCount: 50,
            thoughtsTokenCount: 120,
          },
        };
      }
      return stream();
    });

    (GoogleGenAI as any).mockImplementation(function () {
      return {
        models: {
          generateContent: mockGenerateContent,
          generateContentStream: mockGenerateContentStream,
        },
      };
    });

    const p = new GeminiLLMProvider("test-key", "gemini-helium");
    const out = await p.generateText("prompt", "sys");

    expect(out).toBe("hello world");
    expect(p.getLastUsageMetadata()).toEqual({
      promptTokenCount: 6000,
      cachedContentTokenCount: 4500,
      candidatesTokenCount: 50,
      thoughtsTokenCount: 120,
    });
  });

  it("omits cacheControl on non-Gemini-4 models, explicit cacheControl:'auto', and GEMINI_CACHE_CONTROL=auto", async () => {
    const seenConfigs: any[] = [];
    mockGenerateContent.mockImplementation(async (req: any) => {
      seenConfigs.push(req.config);
      return {
        candidates: [
          { content: { parts: [{ text: "ok" }] }, finishReason: "STOP" },
        ],
      };
    });

    const g38 = new GeminiLLMProvider("test-key", "gemini-3.8-flash");
    await g38.generateText("prompt", "sys");
    expect(seenConfigs[0].httpOptions).toBeUndefined();

    const g4 = new GeminiLLMProvider("test-key", "gemini-4-neon");
    await g4.generateText("prompt", "sys", { cacheControl: "auto" });
    expect(seenConfigs[1].httpOptions).toBeUndefined();

    const helium = new GeminiLLMProvider("test-key", "gemini-helium");
    await helium.generateText("prompt", "sys");
    expect(seenConfigs[2].httpOptions).toEqual({
      extraBody: { cacheControl: { mode: "OFF" } },
    });
    await helium.generateText("prompt", "sys", { cacheControl: "auto" });
    expect(seenConfigs[3].httpOptions).toBeUndefined();

    const prevEnv = process.env.GEMINI_CACHE_CONTROL;
    process.env.GEMINI_CACHE_CONTROL = "auto";
    try {
      await g4.generateText("prompt", "sys");
      expect(seenConfigs[4].httpOptions).toBeUndefined();
    } finally {
      if (prevEnv === undefined) delete process.env.GEMINI_CACHE_CONTROL;
      else process.env.GEMINI_CACHE_CONTROL = prevEnv;
    }
  });

  it("retries without cacheControl if API rejects cacheControl with HTTP 400", async () => {
    const seenConfigs: any[] = [];
    let callCount = 0;
    mockGenerateContent.mockImplementation(async (req: any) => {
      seenConfigs.push(structuredClone(req.config));
      callCount += 1;
      if (callCount === 1) {
        const err: any = new Error(
          "400 INVALID_ARGUMENT: unknown field cacheControl",
        );
        err.status = 400;
        throw err;
      }
      return {
        candidates: [
          {
            content: { parts: [{ text: "ok-after-400" }] },
            finishReason: "STOP",
          },
        ],
      };
    });

    const g4 = new GeminiLLMProvider(
      "test-key",
      "gemini-4-cache-unsupported-test",
    );
    const first = await g4.generateText("prompt", "sys");
    expect(first).toBe("ok-after-400");
    expect(seenConfigs).toHaveLength(2);
    expect(seenConfigs[0].httpOptions?.extraBody).toEqual({
      cacheControl: { mode: "OFF" },
    });
    expect(seenConfigs[1].httpOptions).toBeUndefined();

    // Subsequent call remembers the model does not support cacheControl
    await g4.generateText("prompt2", "sys");
    expect(seenConfigs).toHaveLength(3);
    expect(seenConfigs[2].httpOptions).toBeUndefined();
  });
});
