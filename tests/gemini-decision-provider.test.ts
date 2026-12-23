import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { GoogleGenAI } from "@google/genai";
import {
  GeminiDecisionProvider,
  DEFAULT_DECISION_MODEL,
  buildImageBlock,
  buildTextBlock,
  isDecisionGateEnabled,
} from "../src/pipeline/providers/gemini-decision-provider";
import { calculateActionCost, loadPricing } from "../src/governance/pricing";

vi.mock("@google/genai");

describe("GeminiDecisionProvider", () => {
  const mockDecisionsCreate = vi.fn();
  const originalGateEnv = process.env.GEMINI_DECISION_GATE;

  beforeEach(() => {
    vi.clearAllMocks();
    delete process.env.GEMINI_DECISION_GATE;
    (GoogleGenAI as any).mockImplementation(function () {
      return {
        decisions: {
          create: mockDecisionsCreate,
        },
      };
    });
  });

  afterEach(() => {
    if (originalGateEnv === undefined) {
      delete process.env.GEMINI_DECISION_GATE;
    } else {
      process.env.GEMINI_DECISION_GATE = originalGateEnv;
    }
  });

  it("enables decision gate by default and honors GEMINI_DECISION_GATE=0/false and explicit override", () => {
    expect(isDecisionGateEnabled()).toBe(true);
    process.env.GEMINI_DECISION_GATE = "0";
    expect(isDecisionGateEnabled()).toBe(false);
    expect(isDecisionGateEnabled(true)).toBe(true);
    process.env.GEMINI_DECISION_GATE = "false";
    expect(isDecisionGateEnabled()).toBe(false);
    process.env.GEMINI_DECISION_GATE = "1";
    expect(isDecisionGateEnabled()).toBe(true);
    expect(isDecisionGateEnabled(false)).toBe(false);
  });

  it("reports unavailable when mocked GoogleGenAI lacks decisions.create", () => {
    (GoogleGenAI as any).mockImplementation(function () {
      return { models: { generateContent: vi.fn() } };
    });
    const provider = new GeminiDecisionProvider({ apiKey: "test-key" });
    expect(provider.isAvailable()).toBe(false);
  });

  it("calls v1beta decisions.create with Interactions-format blocks and returns answers + 0 output tokens", async () => {
    mockDecisionsCreate.mockResolvedValue({
      answers: {
        ok: { type: "noul", noul: 0.96, confidence: 0.96 },
        route: {
          type: "choice",
          choice: "a",
          probabilities: { a: 0.9, b: 0.1 },
          confidence: 0.9,
        },
        rubric: {
          type: "score",
          score: 3.5,
          legend: { "0": "bad", "4": "great" },
          probabilities: { "3": 0.5, "4": 0.5 },
          confidence: 0.5,
        },
      },
      usage: { total_input_tokens: 420, total_output_tokens: 0, total_tokens: 420 },
    });

    const provider = new GeminiDecisionProvider({ apiKey: "test-key" });
    expect(provider.isAvailable()).toBe(true);
    expect(provider.getModel()).toBe(DEFAULT_DECISION_MODEL);

    const input = [
      buildTextBlock("image_1:"),
      buildImageBlock(Buffer.from("png-bytes")),
    ];
    const res = await provider.evaluate(input, {
      ok: { type: "noul", instructions: "Is it ok?" },
      route: { type: "choice", instructions: "Pick one", criteria: { a: "A", b: "B" } },
      rubric: { type: "score", instructions: "Rate", criteria: ["bad", "ok", "good", "very good", "great"] },
    });

    expect(GoogleGenAI).toHaveBeenCalledWith({
      apiKey: "test-key",
      apiVersion: "v1beta",
    });
    expect(mockDecisionsCreate).toHaveBeenCalledWith(
      expect.objectContaining({
        model: "gemini-decision-2",
        api_version: "v1beta",
        input,
      }),
      expect.objectContaining({ timeout: 60000, maxRetries: 0 }),
    );
    expect(GeminiDecisionProvider.getNoul(res.answers, "ok")?.noul).toBe(0.96);
    expect(GeminiDecisionProvider.getChoice(res.answers, "route")?.choice).toBe("a");
    expect(GeminiDecisionProvider.getScore(res.answers, "rubric")?.score).toBe(3.5);
    expect(res.usage).toEqual({
      total_input_tokens: 420,
      total_output_tokens: 0,
      total_tokens: 420,
    });
  });

  it("retries transient 503/429 errors and succeeds", async () => {
    mockDecisionsCreate
      .mockRejectedValueOnce(new Error("503 UNAVAILABLE"))
      .mockResolvedValueOnce({
        answers: { ok: { type: "noul", noul: 0.9, confidence: 0.9 } },
        usage: { total_input_tokens: 100 },
      });

    const provider = new GeminiDecisionProvider({ apiKey: "test-key" });
    const res = await provider.evaluate(
      "hello",
      { ok: { type: "noul", instructions: "Check" } },
      { retryBaseDelayMs: 1 },
    );

    expect(mockDecisionsCreate).toHaveBeenCalledTimes(2);
    expect(GeminiDecisionProvider.getNoul(res.answers, "ok")?.noul).toBe(0.9);
  });

  it("throws when prompt_feedback.block_reason is returned", async () => {
    mockDecisionsCreate.mockResolvedValue({
      prompt_feedback: { block_reason: "SAFETY" },
    });

    const provider = new GeminiDecisionProvider({ apiKey: "test-key" });
    expect(provider.supportsVision()).toBe(true);
    await expect(
      provider.evaluate("bad", { ok: { type: "noul", instructions: "Check" } }),
    ).rejects.toThrow(/Decision request blocked: SAFETY/);
  });

  it("calculates $0.10/1M input and $0 output pricing for gemini-decision-2", () => {
    const pricing = loadPricing(".");
    const inCost = calculateActionCost(
      pricing,
      "gemini-llm",
      "gemini-decision-2",
      10000,
      "llm_input",
    );
    const outCost = calculateActionCost(
      pricing,
      "gemini-llm",
      "gemini-decision-2",
      500,
      "llm_output",
    );
    expect(inCost).toBeCloseTo(0.001, 8);
    expect(outCost).toBe(0);
  });
});
