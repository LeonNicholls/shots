import { describe, it, expect, vi, beforeEach } from "vitest";
import { z } from "zod";

const { mockChat } = vi.hoisted(() => ({
  mockChat: vi.fn(),
}));
vi.mock("ollama", () => ({
  default: {
    chat: mockChat,
  },
}));

import { OllamaLLMProvider } from "../src/pipeline/providers/ollama-llm-provider";

describe("OllamaLLMProvider", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("generates text, strips <think> blocks, and records token usage", async () => {
    mockChat.mockResolvedValueOnce({
      message: {
        content: "<think>internal chain of thought</think>\nOptimized cinematic prompt.",
      },
      prompt_eval_count: 1200,
      eval_count: 85,
    });

    const provider = new OllamaLLMProvider("qwen4:35b-a3b-q4_K_M", "5m");
    const result = await provider.generateText("Base prompt", "System guide");

    expect(result).toBe("Optimized cinematic prompt.");
    expect(provider.getModel()).toBe("qwen4:35b-a3b-q4_K_M");
    expect(provider.getLastUsageMetadata()).toEqual({
      promptTokenCount: 1200,
      candidatesTokenCount: 85,
      totalTokenCount: 1285,
    });
    expect(mockChat).toHaveBeenCalledWith({
      model: "qwen4:35b-a3b-q4_K_M",
      messages: [
        { role: "system", content: "System guide" },
        { role: "user", content: "Base prompt" },
      ],
      think: false,
      keep_alive: "5m",
    });
  });

  it("enables thinking only when thinkingLevel is MEDIUM or HIGH", async () => {
    mockChat.mockResolvedValue({
      message: { content: "Detailed plan." },
      prompt_eval_count: 100,
      eval_count: 40,
    });
    const provider = new OllamaLLMProvider("qwen4:35b-a3b-q4_K_M", "5m");

    await provider.generateText("Prompt", undefined, { thinkingLevel: "MINIMAL" });
    expect(mockChat).toHaveBeenLastCalledWith(
      expect.objectContaining({ think: false }),
    );

    await provider.generateText("Prompt", undefined, { thinkingLevel: "HIGH" });
    expect(mockChat).toHaveBeenLastCalledWith(
      expect.objectContaining({ think: true }),
    );
  });

  it("generates Zod-validated structured objects using JSON schema format", async () => {
    mockChat.mockResolvedValueOnce({
      message: {
        content: "```json\n{\"matched_prop_ids\": [\"MUG\", \"FOLDER\"]}\n```",
      },
      prompt_eval_count: 400,
      eval_count: 20,
    });

    const schema = z.object({
      matched_prop_ids: z.array(z.string()),
    });
    const provider = new OllamaLLMProvider("qwen4:35b-a3b-q4_K_M");
    const parsed = await provider.generateObject("Match props", schema, "Sys");

    expect(parsed).toEqual({ matched_prop_ids: ["MUG", "FOLDER"] });
    expect(mockChat).toHaveBeenCalledWith(
      expect.objectContaining({
        model: "qwen4:35b-a3b-q4_K_M",
        format: expect.objectContaining({ type: "object" }),
      }),
    );
  });

  it("unloads model from VRAM via keep_alive: 0", async () => {
    mockChat.mockResolvedValueOnce({});
    const provider = new OllamaLLMProvider("qwen4:35b-a3b-q4_K_M");
    await provider.unload();

    expect(mockChat).toHaveBeenCalledWith({
      model: "qwen4:35b-a3b-q4_K_M",
      messages: [],
      keep_alive: 0,
    });
  });
});
