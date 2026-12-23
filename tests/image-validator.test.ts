import { describe, it, expect, vi, beforeEach } from "vitest";
import { GoogleGenAI } from "@google/genai";
import { ImageValidator } from "../src/utils/image-validator";

vi.mock("@google/genai");

describe("ImageValidator (Decision 1 scoring & defect gate)", () => {
  const mockGenerateContent = vi.fn();
  const mockDecisionsCreate = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();
    (GoogleGenAI as any).mockImplementation(function () {
      return {
        models: { generateContent: mockGenerateContent },
        decisions: { create: mockDecisionsCreate },
      };
    });
  });

  it("scores variations using rubric + noul deductions with reference images", async () => {
    mockDecisionsCreate.mockResolvedValue({
      answers: {
        characterCountCorrect: { type: "noul", noul: 0.95, confidence: 0.95 },
        spatialPositioningCorrect: { type: "noul", noul: 0.2, confidence: 0.8 },
        shotTypeCompliant: { type: "noul", noul: 0.9, confidence: 0.9 },
        offScreenEnforced: { type: "noul", noul: 0.95, confidence: 0.95 },
        actionEmotionMatched: { type: "noul", noul: 0.9, confidence: 0.9 },
        wardrobeIdentityMatched: { type: "noul", noul: 0.9, confidence: 0.9 },
        spatialMatchVsReference: { type: "noul", noul: 0.88, confidence: 0.88 },
        promptMatchRubric: { type: "score", score: 3.2, legend: {}, probabilities: {}, confidence: 0.8 },
        realismRubric: { type: "score", score: 4.0, legend: {}, probabilities: {}, confidence: 0.95 },
      },
      usage: { total_input_tokens: 300, total_output_tokens: 0, total_tokens: 300 },
    });

    const validator = new ImageValidator("test-key");
    const result = await validator.scoreImageVariation(
      Buffer.from("frame"),
      "MCU of Alice on the left",
      { camera_ref: Buffer.from("ref") },
    );

    expect(mockDecisionsCreate).toHaveBeenCalledTimes(1);
    expect(mockGenerateContent).not.toHaveBeenCalled();
    // promptMatch: (3.2/4)*100 = 80 - 15 (spatialPositioningCorrect) = 65; realism: 100 -> avg 82.5
    expect(result.score).toBeCloseTo(82.5, 5);
    expect(result.reason).toContain("spatialPositioningCorrect (P=0.20)");
  });

  it("short-circuits extractDefects when Decision gate says acceptable with high confidence", async () => {
    mockDecisionsCreate.mockResolvedValue({
      answers: {
        isAcceptable: { type: "noul", noul: 0.96, confidence: 0.96 },
      },
    });

    const validator = new ImageValidator("test-key");
    const defects = await validator.extractDefects(Buffer.from("frame"), "WS office");

    expect(mockDecisionsCreate).toHaveBeenCalledTimes(1);
    expect(mockGenerateContent).not.toHaveBeenCalled();
    expect(defects).toBeNull();
  });

  it("escalates extractDefects to generateContent when Decision gate flags defects", async () => {
    mockDecisionsCreate.mockResolvedValue({
      answers: {
        isAcceptable: { type: "noul", noul: 0.3, confidence: 0.7 },
      },
    });
    mockGenerateContent.mockResolvedValue({
      candidates: [
        {
          content: {
            parts: [{ text: JSON.stringify({ score: 55, defects: "- Alice is on the wrong side." }) }],
          },
        },
      ],
    });

    const validator = new ImageValidator("test-key");
    const defects = await validator.extractDefects(Buffer.from("frame"), "WS office");

    expect(mockDecisionsCreate).toHaveBeenCalledTimes(1);
    expect(mockGenerateContent).toHaveBeenCalledTimes(1);
    expect(defects).toEqual({ score: 55, defects: "- Alice is on the wrong side." });
  });

  it("falls back to generateContent when Decision scorer fails or is disabled", async () => {
    mockDecisionsCreate.mockRejectedValue(new Error("400 INVALID_ARGUMENT"));
    mockGenerateContent.mockResolvedValue({
      candidates: [
        {
          content: {
            parts: [
              { text: JSON.stringify({ promptMatchScore: 90, realismScore: 80, reason: "Looks good" }) },
            ],
          },
        },
      ],
    });

    const validator = new ImageValidator("test-key");
    const res = await validator.scoreImageVariation(Buffer.from("frame"), "MS office");
    expect(mockGenerateContent).toHaveBeenCalledTimes(1);
    expect(res).toEqual({ score: 85, reason: "Looks good" });

    const disabled = new ImageValidator("test-key", undefined, { useDecisionScorer: false });
    await disabled.scoreImageVariation(Buffer.from("frame"), "MS office");
    expect(mockDecisionsCreate).toHaveBeenCalledTimes(1);
    expect(mockGenerateContent).toHaveBeenCalledTimes(2);
  });

  it("keeps systemInstruction static and places sorted referenceImages ahead of PRODUCTION FRAME", async () => {
    mockGenerateContent
      .mockResolvedValueOnce({
        candidates: [
          {
            content: {
              parts: [{ text: JSON.stringify({ promptMatchScore: 92, realismScore: 94, reason: "Good" }) }],
            },
          },
        ],
      })
      .mockResolvedValueOnce({
        candidates: [
          {
            content: {
              parts: [{ text: JSON.stringify({ promptMatchScore: 88, realismScore: 90, reason: "Good" }) }],
            },
          },
        ],
      })
      .mockResolvedValueOnce({
        candidates: [
          {
            content: {
              parts: [{ text: JSON.stringify({ score: 96, defects: null }) }],
            },
          },
        ],
      });

    const validator = new ImageValidator("test-key", undefined, { useDecisionScorer: false });
    await validator.scoreImageVariation(Buffer.from("frame-1"), "MS office", {
      wall_anchor: Buffer.from("wall"),
      camera_ref: Buffer.from("cam"),
      character_bob: Buffer.from("bob"),
    });
    await validator.scoreImageVariation(Buffer.from("frame-2"), "CU desk");
    await validator.extractDefects(Buffer.from("frame-3"), "MS office", {
      z_ref: Buffer.from("z"),
      a_ref: Buffer.from("a"),
    });

    const scoreCall1 = mockGenerateContent.mock.calls[0][0];
    const scoreCall2 = mockGenerateContent.mock.calls[1][0];
    expect(scoreCall1.config.systemInstruction).toBe(scoreCall2.config.systemInstruction);

    const scoreLabels = scoreCall1.contents[0].parts
      .filter((p: any) => typeof p.text === "string")
      .map((p: any) => p.text);
    expect(scoreLabels).toEqual([
      'REFERENCE "camera_ref":',
      'REFERENCE "character_bob":',
      'REFERENCE "wall_anchor":',
      "PRODUCTION FRAME (the image being evaluated):",
      expect.stringContaining("Target Cinematic Prompt:"),
    ]);

    const defectCall = mockGenerateContent.mock.calls[2][0];
    const defectLabels = defectCall.contents[0].parts
      .filter((p: any) => typeof p.text === "string")
      .map((p: any) => p.text);
    expect(defectLabels).toEqual([
      'REFERENCE "a_ref":',
      'REFERENCE "z_ref":',
      "PRODUCTION FRAME to inspect:",
      expect.stringContaining("Target Cinematic Prompt:"),
    ]);
  });

  it("disables Gemini 4 cache writes with <2 refs and suppresses warm repeats after cold write", async () => {
    mockGenerateContent
      .mockResolvedValueOnce({
        candidates: [{ content: { parts: [{ text: JSON.stringify({ promptMatchScore: 90, realismScore: 90, reason: "ok" }) }] } }],
      })
      .mockResolvedValueOnce({
        candidates: [{ content: { parts: [{ text: JSON.stringify({ promptMatchScore: 92, realismScore: 92, reason: "ok" }) }] } }],
        usageMetadata: { promptTokenCount: 5000, cachedContentTokenCount: 0 },
      })
      .mockResolvedValueOnce({
        candidates: [{ content: { parts: [{ text: JSON.stringify({ score: 96, defects: null }) }] } }],
        usageMetadata: { promptTokenCount: 5000, cachedContentTokenCount: 4200 },
      });

    const validator = new ImageValidator("test-key", "gemini-helium", { useDecisionScorer: false });
    await validator.scoreImageVariation(Buffer.from("frame-1"), "MS office", {
      camera_ref: Buffer.from("cam"),
    });

    const twoRefs = {
      camera_ref: Buffer.from("cam"),
      character_bob: Buffer.from("bob"),
    };
    await validator.scoreImageVariation(Buffer.from("frame-2"), "MS office", twoRefs);
    await validator.scoreImageVariation(Buffer.from("frame-3"), "MS office", twoRefs);

    expect(mockGenerateContent.mock.calls[0][0].config.httpOptions?.extraBody).toEqual({
      cacheControl: { mode: "OFF" },
    });
    expect(mockGenerateContent.mock.calls[1][0].config.httpOptions?.extraBody).toBeUndefined();
    expect(mockGenerateContent.mock.calls[2][0].config.httpOptions?.extraBody).toEqual({
      cacheControl: { mode: "OFF" },
    });
  });
});
