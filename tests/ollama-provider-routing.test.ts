import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { z } from "zod";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";

const { mockChat, mockCtorCalls, mockDefaultInstance } = vi.hoisted(() => {
  const mockChat = vi.fn();
  const mockCtorCalls: any[] = [];
  class MockOllama {
    chat = mockChat;
    embeddings = vi.fn();
    list = vi.fn();
    constructor(config?: any) {
      if (config !== undefined) {
        mockCtorCalls.push(config);
      }
    }
  }
  const mockDefaultInstance = new MockOllama();
  return { mockChat, mockCtorCalls, mockDefaultInstance };
});

vi.mock("ollama", () => ({
  default: mockDefaultInstance,
}));

import {
  DEFAULT_OLLAMA_CLOUD_HOST,
  DEFAULT_OLLAMA_HOST,
  extractJsonPayload,
  isOllamaCloudModel,
  isOllamaDecisionModel,
  lookupOllamaCloudRatePer1M,
  parseModelSpec,
  resolveOllamaEndpoint,
  stripControlTokens,
  stripOllamaCloudSuffix,
} from "../src/pipeline/providers/ollama-client";
import { OllamaLLMProvider } from "../src/pipeline/providers/ollama-llm-provider";
import { OllamaDecisionProvider } from "../src/pipeline/providers/ollama-decision-provider";
import { resolveDirectorLlmBundle } from "../src/pipeline/providers/llm-factory";
import { DirectorOrchestrator } from "../src/pipeline/director-orchestrator";
import {
  buildImageBlock,
  buildTextBlock,
} from "../src/pipeline/providers/gemini-decision-provider";

const ENV_KEYS = [
  "GEMINI_API_KEY",
  "DIRECTOR_LLM_PROVIDER",
  "OLLAMA_HOST",
  "OLLAMA_CLOUD_HOST",
  "OLLAMA_API_KEY",
  "OLLAMA_LLM_MODEL",
  "OLLAMA_THINKING_MODEL",
  "OLLAMA_FAST_MODEL",
  "OLLAMA_VISION_MODEL",
  "OLLAMA_DECISION_MODEL",
  "OLLAMA_CLOUD_MODEL",
  "OLLAMA_CLOUD_THINKING_MODEL",
  "OLLAMA_CLOUD_FAST_MODEL",
  "OLLAMA_CONTEXT_LENGTH",
  "PROMPT_OPTIMIZER_PROVIDER",
  "QA_PROVIDER",
];

describe("Ollama Provider Routing, Cloud Support & Tier-0 Decision Parity", () => {
  let savedEnv: Record<string, string | undefined>;
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    vi.clearAllMocks();
    mockCtorCalls.length = 0;
    savedEnv = {};
    for (const k of ENV_KEYS) {
      savedEnv[k] = process.env[k];
      delete process.env[k];
    }
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    for (const [k, v] of Object.entries(savedEnv)) {
      if (v === undefined) delete process.env[k];
      else process.env[k] = v;
    }
  });

  describe("parseModelSpec & suffix helpers", () => {
    it("parses gemini, ollama, ollama-cloud, and multi-colon Ollama tags accurately", () => {
      expect(parseModelSpec(undefined, "gemini")).toEqual({ provider: "gemini" });
      expect(parseModelSpec("ollama")).toEqual({ provider: "ollama" });
      expect(parseModelSpec("ollama-cloud")).toEqual({
        provider: "ollama",
        forceCloud: true,
      });
      expect(parseModelSpec("ollama_cloud:mistral-large-4")).toEqual({
        provider: "ollama",
        model: "mistral-large-4:cloud",
        forceCloud: true,
      });
      expect(parseModelSpec("ollama:qwen4:35b-a3b-q4_K_M")).toEqual({
        provider: "ollama",
        model: "qwen4:35b-a3b-q4_K_M",
        forceCloud: undefined,
      });
      expect(parseModelSpec("ollama:kimi-k3.1-pro:cloud")).toEqual({
        provider: "ollama",
        model: "kimi-k3.1-pro:cloud",
        forceCloud: true,
      });
      expect(parseModelSpec("gpt-oss:120b-cloud", "gemini")).toEqual({
        provider: "ollama",
        model: "gpt-oss:120b-cloud",
        forceCloud: true,
      });
      expect(parseModelSpec("gemma4:26b", "gemini")).toEqual({
        provider: "ollama",
        model: "gemma4:26b",
      });
      expect(parseModelSpec("muse-glimmer-1.5", "gemini")).toEqual({
        provider: "ollama",
        model: "muse-glimmer-1.5",
      });
      expect(parseModelSpec("nimble", "gemini")).toEqual({
        provider: "ollama",
        model: "nimble",
      });
      expect(parseModelSpec("gemini:gemini-4-neon", "ollama")).toEqual({
        provider: "gemini",
        model: "gemini-4-neon",
      });
    });

    it("detects decision and cloud tags cleanly", () => {
      expect(isOllamaDecisionModel("nimble")).toBe(true);
      expect(isOllamaDecisionModel("clef-flash:latest")).toBe(true);
      expect(isOllamaDecisionModel("qwen4:35b-a3b-q4_K_M")).toBe(false);
      expect(isOllamaCloudModel("kimi-k3.1-pro:cloud")).toBe(true);
      expect(isOllamaCloudModel("gpt-oss:120b-cloud")).toBe(true);
      expect(isOllamaCloudModel("qwen4:35b-a3b-q4_K_M")).toBe(false);
      expect(stripOllamaCloudSuffix("kimi-k3.1-pro:cloud")).toBe("kimi-k3.1-pro");
      expect(stripOllamaCloudSuffix("gpt-oss:120b-cloud")).toBe("gpt-oss:120b");
    });

    it("routes :cloud models to https://ollama.com when OLLAMA_API_KEY is set, and local daemon proxy when unset", () => {
      const localSignedIn = resolveOllamaEndpoint("kimi-k3.1-pro:cloud", {
        apiKey: "",
      });
      expect(localSignedIn).toEqual({
        baseUrl: DEFAULT_OLLAMA_HOST,
        wireModel: "kimi-k3.1-pro:cloud",
        headers: {},
        isCloud: true,
        isDirectCloud: false,
      });

      const directCloud = resolveOllamaEndpoint("kimi-k3.1-pro:cloud", {
        apiKey: "secret-ollama-key",
      });
      expect(directCloud).toEqual({
        baseUrl: DEFAULT_OLLAMA_CLOUD_HOST,
        wireModel: "kimi-k3.1-pro",
        headers: { Authorization: "Bearer secret-ollama-key" },
        isCloud: true,
        isDirectCloud: true,
      });

      const local4090 = resolveOllamaEndpoint("qwen4:35b-a3b-q4_K_M", {
        apiKey: "secret-ollama-key",
      });
      expect(local4090).toEqual({
        baseUrl: DEFAULT_OLLAMA_HOST,
        wireModel: "qwen4:35b-a3b-q4_K_M",
        headers: {},
        isCloud: false,
        isDirectCloud: false,
      });
    });

    it("extracts balanced JSON through control tokens, think blocks, fences, and prose", () => {
      const dirty = `<|channel|>analysis<|message|><think>reasoning</think>\nHere is the JSON:\n\`\`\`json\n{"ok":true,"items":["a","b"]}\n\`\`\`\nDone.`;
      expect(stripControlTokens("<|start|>hello<|end|>")).toBe("hello");
      expect(JSON.parse(extractJsonPayload(dirty))).toEqual({
        ok: true,
        items: ["a", "b"],
      });
    });
  });

  describe("OllamaLLMProvider cloud/local hardening", () => {
    it("uses think='low' for gpt-oss, falls back cleanly on HTTP 400 think error, and caches model capability", async () => {
      const badReqErr = Object.assign(
        new Error('400 Invalid option "think" for this model'),
        { status: 400 },
      );
      mockChat
        .mockRejectedValueOnce(badReqErr)
        .mockResolvedValueOnce({
          message: { content: "Plain response" },
          prompt_eval_count: 50,
          eval_count: 10,
        })
        .mockResolvedValueOnce({
          message: { content: "Second response" },
          prompt_eval_count: 40,
          eval_count: 8,
        });

      const customModel = new OllamaLLMProvider("custom-model:7b", {
        retryBaseDelayMs: 0,
      });
      const r1 = await customModel.generateText("Hi");
      expect(r1).toBe("Plain response");
      expect(mockChat).toHaveBeenCalledTimes(2);
      expect(mockChat.mock.calls[0][0].think).toBe(false);
      expect(mockChat.mock.calls[1][0].think).toBeUndefined();

      // Cached in noThinkModels so 2nd request omits think immediately
      const r2 = await customModel.generateText("Hi again");
      expect(r2).toBe("Second response");
      expect(mockChat.mock.calls[2][0].think).toBeUndefined();

      // gpt-oss uses "low" when fast and "medium" when thinkingLevel HIGH
      mockChat.mockResolvedValueOnce({ message: { content: "oss low" } });
      mockChat.mockResolvedValueOnce({ message: { content: "oss med" } });
      const gptOss = new OllamaLLMProvider("gpt-oss:120b-cloud", {
        apiKey: "ollama-key-1",
        retryBaseDelayMs: 0,
      });
      await gptOss.generateText("Fast");
      await gptOss.generateText("Deep", undefined, { thinkingLevel: "HIGH" });
      expect(mockCtorCalls[0]).toEqual({
        host: DEFAULT_OLLAMA_CLOUD_HOST,
        headers: { Authorization: "Bearer ollama-key-1" },
      });
      expect(mockChat.mock.calls[3][0].model).toBe("gpt-oss:120b");
      expect(mockChat.mock.calls[3][0].think).toBe("low");
      expect(mockChat.mock.calls[3][0].keep_alive).toBeUndefined();
      expect(mockChat.mock.calls[4][0].think).toBe("medium");
    });

    it("maps muse-glimmer-1.5 thinking levels explicitly and retries level-required 400 errors with think='low'", async () => {
      mockChat
        .mockResolvedValueOnce({ message: { content: "glimmer low" } })
        .mockResolvedValueOnce({ message: { content: "glimmer med" } })
        .mockResolvedValueOnce({ message: { content: "glimmer high" } });

      const glimmer = new OllamaLLMProvider("muse-glimmer-1.5", {
        retryBaseDelayMs: 0,
      });
      await glimmer.generateText("Default");
      await glimmer.generateText("Med", undefined, { thinkingLevel: "MEDIUM" });
      await glimmer.generateText("High", undefined, { thinkingLevel: "HIGH" });

      expect(mockChat.mock.calls[0][0].think).toBe("low");
      expect(mockChat.mock.calls[1][0].think).toBe("medium");
      expect(mockChat.mock.calls[2][0].think).toBe("high");

      const levelErr = Object.assign(
        new Error('400 invalid think value: must be one of "low", "medium", "high"'),
        { status: 400 },
      );
      mockChat
        .mockRejectedValueOnce(levelErr)
        .mockResolvedValueOnce({ message: { content: "recovered" } })
        .mockResolvedValueOnce({ message: { content: "cached low" } });

      const unknownLevel = new OllamaLLMProvider("mystery-reasoner:14b", {
        retryBaseDelayMs: 0,
      });
      expect(await unknownLevel.generateText("First")).toBe("recovered");
      expect(await unknownLevel.generateText("Second")).toBe("cached low");
      expect(mockChat.mock.calls[3][0].think).toBe(false);
      expect(mockChat.mock.calls[4][0].think).toBe("low");
      expect(mockChat.mock.calls[5][0].think).toBe("low");
    });

    it("retries generateObject with repeat_penalty: 1.15 on malformed output and skips unload() for cloud models", async () => {
      mockChat
        .mockResolvedValueOnce({
          message: { content: "Sorry I cannot format this properly" },
          prompt_eval_count: 100,
          eval_count: 15,
        })
        .mockResolvedValueOnce({
          message: {
            content: '<|message|>Result: {"count": 3, "label": "ok"}',
          },
          prompt_eval_count: 120,
          eval_count: 18,
          cached_tokens: 40,
        });

      const cloudProvider = new OllamaLLMProvider("kimi-k3.1-pro:cloud", {
        apiKey: "cloud-key",
        retryBaseDelayMs: 0,
      });
      const schema = z.object({ count: z.number(), label: z.string() });
      const parsed = await cloudProvider.generateObject("Count", schema);

      expect(parsed).toEqual({ count: 3, label: "ok" });
      expect(cloudProvider.getProviderName()).toBe("ollama-cloud");
      expect(cloudProvider.getLastUsageMetadata()).toEqual({
        promptTokenCount: 120,
        candidatesTokenCount: 18,
        totalTokenCount: 138,
        cachedContentTokenCount: 40,
      });
      expect(mockChat).toHaveBeenCalledTimes(2);
      expect(mockChat.mock.calls[1][0].options).toEqual(
        expect.objectContaining({ repeat_penalty: 1.15 }),
      );

      // unload() must be a no-op on cloud models
      await cloudProvider.unload();
      expect(mockChat).toHaveBeenCalledTimes(2);
    });

    it("embeds compacted JSON schema in system prompt and sends collapsed Zod diagnostics without repeat_penalty on schema retry", async () => {
      const schema = z.object({
        metadata: z.object({ title: z.string() }),
        scenes: z.array(
          z.object({
            shots: z.array(
              z.object({
                shot_type: z.string(),
                dialogue: z
                  .object({ speaker_id: z.string(), text: z.string() })
                  .optional(),
              }),
            ),
          }),
        ),
      });

      mockChat
        .mockResolvedValueOnce({
          message: {
            content: JSON.stringify({
              scenes: [
                {
                  shots: [
                    { dialogue: [{ line: "a" }] },
                    { dialogue: [{ line: "b" }] },
                  ],
                },
              ],
            }),
          },
          prompt_eval_count: 500,
          eval_count: 100,
        })
        .mockResolvedValueOnce({
          message: {
            content: JSON.stringify({
              metadata: { title: "Padlock" },
              scenes: [
                {
                  shots: [
                    {
                      shot_type: "MCU",
                      dialogue: { speaker_id: "MARCUS", text: "Hold it." },
                    },
                  ],
                },
              ],
            }),
          },
          prompt_eval_count: 700,
          eval_count: 120,
        });

      const provider = new OllamaLLMProvider("kimi-k3.1-pro:cloud", {
        apiKey: "cloud-key",
        retryBaseDelayMs: 0,
      });
      const result = await provider.generateObject(
        "Build shotlist",
        schema,
        "Base system guide",
      );

      expect(result.metadata.title).toBe("Padlock");
      expect(mockChat).toHaveBeenCalledTimes(2);

      // Attempt 1 embedded compacted schema without $schema/additionalProperties
      const firstSys = mockChat.mock.calls[0][0].messages[0].content;
      expect(firstSys).toContain("Base system guide");
      expect(firstSys).toContain("[REQUIRED JSON OUTPUT SCHEMA]");
      expect(firstSys).toContain('"metadata"');
      expect(firstSys).not.toContain('"$schema"');
      expect(firstSys).not.toContain('"additionalProperties"');

      // Attempt 2 received collapsed Zod diagnostics & omitted repeat_penalty
      const secondUser = mockChat.mock.calls[1][0].messages[1].content;
      expect(secondUser).toContain("[PREVIOUS ATTEMPT FAILED SCHEMA VALIDATION]");
      expect(secondUser).toContain("- metadata: Required");
      expect(secondUser).toContain("scenes.*.shots.*.shot_type (x2): Required");
      expect(secondUser).toContain("scenes.*.shots.*.dialogue (x2)");
      expect(mockChat.mock.calls[1][0].options?.repeat_penalty).toBeUndefined();
    });

    it("falls back from schema format object to format='json' on HTTP 400 format rejection", async () => {
      const schemaErr = Object.assign(
        new Error('400 Invalid parameter "format": JSON schema not supported'),
        { status: 400 },
      );
      mockChat
        .mockRejectedValueOnce(schemaErr)
        .mockResolvedValueOnce({
          message: { content: '{"ok": true}' },
          prompt_eval_count: 30,
          eval_count: 5,
        });

      const provider = new OllamaLLMProvider("qwen4:35b-a3b-q4_K_M", {
        retryBaseDelayMs: 0,
      });
      const out = await provider.generateObject(
        "Ping",
        z.object({ ok: z.boolean() }),
      );
      expect(out).toEqual({ ok: true });
      expect(mockChat).toHaveBeenCalledTimes(2);
      expect(typeof mockChat.mock.calls[0][0].format).toBe("object");
      expect(mockChat.mock.calls[1][0].format).toBe("json");
    });

    it("auto-unwraps a single-element array when target schema expects an object on first attempt", async () => {
      mockChat.mockResolvedValueOnce({
        message: {
          content: JSON.stringify([{ ok: true, count: 4 }]),
        },
        prompt_eval_count: 80,
        eval_count: 15,
      });

      const provider = new OllamaLLMProvider("kimi-k3.1-pro:cloud", {
        apiKey: "cloud-key",
        retryBaseDelayMs: 0,
      });
      const out = await provider.generateObject(
        "Unwrap",
        z.object({ ok: z.boolean(), count: z.number() }),
      );
      expect(out).toEqual({ ok: true, count: 4 });
      expect(mockChat).toHaveBeenCalledTimes(1);
    });

    it("rejects decision models on /api/chat and looks up cloud rates", () => {
      expect(() => new OllamaLLMProvider("nimble")).toThrow(/systemone/i);
      const kimiPeak = lookupOllamaCloudRatePer1M(
        "kimi-k3.1-pro:cloud",
        new Date("2026-12-03T15:00:00Z"), // Thu 15:00 UTC (peak)
      );
      expect(kimiPeak).toEqual([2.0, 0.2, 10.0]);
      const kimiOffPeak = lookupOllamaCloudRatePer1M(
        "kimi-k3.1-pro:cloud",
        new Date("2026-12-03T20:00:00Z"), // Thu 20:00 UTC (no off-peak tier)
      );
      expect(kimiOffPeak).toEqual([2.0, 0.2, 10.0]);
      const dsPeak = lookupOllamaCloudRatePer1M(
        "deepseek-v4.1-flash:cloud",
        new Date("2026-12-03T15:00:00Z"),
      );
      expect(dsPeak).toEqual([0.3, 0.006, 1.2]);
      const dsOffPeak = lookupOllamaCloudRatePer1M(
        "deepseek-v4.1-flash:cloud",
        new Date("2026-12-03T20:00:00Z"),
      );
      expect(dsOffPeak).toEqual([0.15, 0.003, 0.6]);
      expect(
        lookupOllamaCloudRatePer1M("glm-5.4:cloud", new Date("2026-12-03T15:00:00Z")),
      ).toEqual([1.4, 0.26, 4.4]);
      expect(
        lookupOllamaCloudRatePer1M("ergo:cloud", new Date("2026-12-03T15:00:00Z")),
      ).toEqual([1.1, 0.033, 3.3]);
    });
  });

  describe("OllamaDecisionProvider (/v1/systemone)", () => {
    it("posts System One payload and parses noul/choice answers, degrading on 404", async () => {
      const mockFetch = vi
        .fn()
        .mockResolvedValueOnce({
          ok: true,
          status: 200,
          json: async () => ({
            answers: {
              q1: { type: "noul", noul: 0.92, confidence: 0.95 },
              sel: { type: "choice", choice: "voice_a", confidence: 0.9 },
            },
            usage: { input_tokens: 210, output_tokens: 0 },
          }),
        })
        .mockResolvedValueOnce({
          ok: false,
          status: 404,
          text: async () => "model nimble not found",
        });
      globalThis.fetch = mockFetch as any;

      const decision = new OllamaDecisionProvider({
        model: "nimble",
        retryBaseDelayMs: 0,
      });
      expect(decision.isAvailable()).toBe(true);

      const res = await decision.evaluate(
        [buildTextBlock("Screenplay check")],
        {
          q1: { type: "noul", question: "Valid?" } as any,
          sel: {
            type: "choice",
            question: "Voice?",
            choices: ["voice_a", "voice_b"],
          } as any,
        },
      );
      expect(res.answers.q1).toMatchObject({ type: "noul", noul: 0.92 });
      expect(res.usage.total_input_tokens).toBe(210);
      expect(mockFetch.mock.calls[0][0]).toBe("http://127.0.0.1:11434/v1/systemone");

      await expect(
        decision.evaluate("check", { q1: { type: "noul", question: "x" } as any }),
      ).rejects.toThrow(/404/);
      expect(decision.isAvailable()).toBe(false);
    });

    it("chunks large /v1/systemone question batches below maxPayloadBytes and merges answers and usage", async () => {
      const mockFetch = vi.fn().mockImplementation(async (_url, init) => {
        const body = JSON.parse(String(init?.body || "{}"));
        const answers: Record<string, any> = {};
        for (const key of Object.keys(body.questions || {})) {
          answers[key] = { type: "noul", noul: 0.9, confidence: 0.95 };
        }
        return {
          ok: true,
          status: 200,
          json: async () => ({
            answers,
            usage: { input_tokens: 100, output_tokens: 0 },
          }),
        };
      });
      globalThis.fetch = mockFetch as any;

      const decision = new OllamaDecisionProvider({
        model: "nimble",
        maxPayloadBytes: 180,
      });

      const questions: Record<string, any> = {
        q_0: { type: "noul", question: "Shot 0 posture consistent?" },
        q_1: { type: "noul", question: "Shot 1 posture consistent?" },
        q_2: { type: "noul", question: "Shot 2 posture consistent?" },
        q_3: { type: "noul", question: "Shot 3 posture consistent?" },
      };

      const res = await decision.evaluate("Shot state", questions);
      expect(mockFetch.mock.calls.length).toBeGreaterThan(1);
      expect(Object.keys(res.answers).sort()).toEqual(["q_0", "q_1", "q_2", "q_3"]);
      expect(res.usage.total_input_tokens).toBe(100 * mockFetch.mock.calls.length);
    });

    it("reports supportsVision() === false and rejects image inputs without calling /v1/systemone", async () => {
      const mockFetch = vi.fn();
      globalThis.fetch = mockFetch as any;

      const decision = new OllamaDecisionProvider({ model: "nimble" });
      expect(decision.isAvailable()).toBe(true);
      expect(decision.supportsVision()).toBe(false);

      await expect(
        decision.evaluate(
          [
            buildTextBlock("Inspect image"),
            buildImageBlock(Buffer.from("png-bytes")),
          ],
          { q1: { type: "noul", instructions: "Clean?" } },
        ),
      ).rejects.toThrow(/text-only and does not support vision/);
      expect(mockFetch).not.toHaveBeenCalled();
    });
  });

  describe("resolveDirectorLlmBundle & DirectorOrchestrator ledger tagging", () => {
    it("resolves pure local RTX 4090 Ollama bundle without GEMINI_API_KEY", () => {
      const bundle = resolveDirectorLlmBundle({
        provider: "ollama",
        needsGeminiMedia: false,
      });
      expect(bundle.llmProviderName).toBe("ollama-llm");
      expect(bundle.model).toBe("qwen4:35b-a3b-q4_K_M");
      expect(bundle.thinkingProviderName).toBe("ollama-llm");
      expect(bundle.thinkingModel).toBe("muse-glimmer-1.5");
      expect(bundle.fastProviderName).toBe("ollama-llm");
      expect(bundle.qaProvider).toBe("ollama");
      expect(bundle.qaModel).toBe("qwen4:35b-a3b-q4_K_M");
    });

    it("resolves pure Ollama Cloud bundle without GEMINI_API_KEY", () => {
      process.env.OLLAMA_API_KEY = "cloud-key";
      const bundle = resolveDirectorLlmBundle({
        provider: "ollama-cloud",
        needsGeminiMedia: false,
      });
      expect(bundle.llmProviderName).toBe("ollama-cloud");
      expect(bundle.model).toBe("mistral-large-4:cloud");
      expect(bundle.thinkingModel).toBe("kimi-k3.1-pro:cloud");
      expect(bundle.fastModel).toBe("deepseek-v4.1-flash:cloud");
      expect(bundle.fastProviderName).toBe("ollama-cloud");
      expect(bundle.llmIsCloud).toBe(true);
    });

    it("requires GEMINI_API_KEY only when a Gemini tier or Gemini media is active", () => {
      expect(() =>
        resolveDirectorLlmBundle({
          provider: "gemini",
        }),
      ).toThrow(/GEMINI_API_KEY/);

      expect(() =>
        resolveDirectorLlmBundle({
          provider: "ollama",
          needsGeminiMedia: true,
        }),
      ).toThrow(/GEMINI_API_KEY/);
    });

    it("resolves comfyui Visual QA provider via flag, env, and comfyui:model prefix without GEMINI_API_KEY", () => {
      const viaFlag = resolveDirectorLlmBundle({
        provider: "ollama",
        qaProvider: "comfyui",
        needsGeminiMedia: false,
      });
      expect(viaFlag.qaProvider).toBe("comfyui");
      expect(viaFlag.qaModel).toBe("qwen3.5");

      const viaPrefix = resolveDirectorLlmBundle({
        provider: "ollama",
        qaModel: "comfyui:qwen3.5_9b",
        needsGeminiMedia: false,
      });
      expect(viaPrefix.qaProvider).toBe("comfyui");
      expect(viaPrefix.qaModel).toBe("qwen3.5_9b");

      const prevQa = process.env.QA_PROVIDER;
      process.env.QA_PROVIDER = "comfyui";
      try {
        const viaEnv = resolveDirectorLlmBundle({
          skipWorkhorse: true,
          skipThinking: true,
          skipFast: true,
          needsGeminiMedia: false,
        });
        expect(viaEnv.qaProvider).toBe("comfyui");
        expect(viaEnv.qaModel).toBe("qwen3.5");
      } finally {
        if (prevQa === undefined) delete process.env.QA_PROVIDER;
        else process.env.QA_PROVIDER = prevQa;
      }
    });

    it("supports DirectorOrchestrator with Ollama Cloud fast provider without claiming GPU semaphore", async () => {
      const tmpRoot = await fs.mkdtemp(path.join(os.tmpdir(), "shots-ollama-orch-"));
      try {
        process.env.OLLAMA_API_KEY = "cloud-key";
        const workhorse = new OllamaLLMProvider("mistral-large-4:cloud", {
          apiKey: "cloud-key",
        });
        const fastCloud = new OllamaLLMProvider("deepseek-v4.1-flash:cloud", {
          apiKey: "cloud-key",
        });

        const orch = new DirectorOrchestrator(
          workhorse,
          undefined,
          undefined,
          undefined,
          {
            outputDir: tmpRoot,
            movieId: "cloud_movie",
            llmProviderName: "ollama-cloud",
            model: "mistral-large-4:cloud",
            fastProviderName: "ollama-cloud",
            fastModel: "deepseek-v4.1-flash:cloud",
            fastLlmProvider: fastCloud,
          },
        );
        expect((orch as any).isOllamaFastLlm).toBe(false);
        expect((orch as any).generator).toBeDefined();
      } finally {
        await fs.rm(tmpRoot, { recursive: true, force: true });
      }
    });
  });
});
