import { describe, it, expect, vi } from "vitest";
import { Orchestrator } from "../src/pipeline/orchestrator";
import { DirectorOrchestrator } from "../src/pipeline/director-orchestrator";
import { DirectorShotlistGenerator } from "../src/pipeline/director-shotlist-generator";
import { GeminiLLMProvider } from "../src/pipeline/providers/gemini-llm-provider";
import { estimateProduction } from "../src/governance/cost-estimator";
import { LLMProvider } from "../src/types/providers";

describe("Dual-Tier LLM Architecture & Routing", () => {
  const createMockProvider = (
    name: string,
  ): LLMProvider & { name: string } => ({
    name,
    apiKey: `key-${name}`,
    generateText: vi.fn().mockResolvedValue(`text-${name}`),
    generateObject: vi.fn().mockResolvedValue({ result: name }),
  });

  describe("GeminiLLMProvider Model Configuration", () => {
    it("should default to gemini-helium when no model is specified", () => {
      const prev = process.env.GEMINI_MODEL;
      delete process.env.GEMINI_MODEL;
      try {
        const provider = new GeminiLLMProvider("test-key");
        expect(provider.getModel()).toBe("gemini-helium");
      } finally {
        if (prev !== undefined) process.env.GEMINI_MODEL = prev;
      }
    });

    it("should preserve explicitly passed model names", () => {
      const provider = new GeminiLLMProvider("test-key", "gemini-3.5-pro");
      expect(provider.getModel()).toBe("gemini-3.5-pro");
    });
  });

  describe("Orchestrator Dual Provider Routing", () => {
    it("should route thinking tasks to thinkingLlmProvider and workhorse tasks to llmProvider", () => {
      const workhorseLlm = createMockProvider("workhorse");
      const thinkingLlm = createMockProvider("thinking");

      const orchestrator = new Orchestrator(
        workhorseLlm,
        undefined,
        undefined,
        undefined,
        "./output",
        undefined,
        { thinkingLlmProvider: thinkingLlm },
      );

      // Verify parser (NssContentParser) received thinkingLlm
      expect((orchestrator as any).parser.provider).toBe(thinkingLlm);

      // Verify voiceSelector received workhorseLlm
      expect((orchestrator as any).voiceSelector.llmProvider).toBe(
        workhorseLlm,
      );

      // Verify promptOptimizer received workhorseLlm
      expect((orchestrator as any).promptOptimizer.llmProvider).toBe(
        workhorseLlm,
      );

      // Verify thinkingLlmProvider internal field
      expect((orchestrator as any).thinkingLlmProvider).toBe(thinkingLlm);
    });

    it("should maintain backward compatibility when thinkingLlmProvider is omitted", () => {
      const singleLlm = createMockProvider("single");

      const orchestrator = new Orchestrator(
        singleLlm,
        undefined,
        undefined,
        undefined,
        "./output",
      );

      expect((orchestrator as any).parser.provider).toBe(singleLlm);
      expect((orchestrator as any).voiceSelector.llmProvider).toBe(singleLlm);
      expect((orchestrator as any).promptOptimizer.llmProvider).toBe(singleLlm);
      expect((orchestrator as any).thinkingLlmProvider).toBe(singleLlm);
    });
  });

  describe("DirectorShotlistGenerator Dual Provider Routing", () => {
    it("should route baseline generation, DramaticDirector, and CoverageValidator to thinkingLlm", async () => {
      const workhorseLlm = createMockProvider("workhorse");
      const thinkingLlm = createMockProvider("thinking");

      const generator = new DirectorShotlistGenerator(
        workhorseLlm,
        thinkingLlm,
      );

      expect((generator as any).llmProvider).toBe(workhorseLlm);
      expect((generator as any).thinkingLlm).toBe(thinkingLlm);
    });

    it("should default thinkingLlm to workhorseLlm if only one provider is given", () => {
      const singleLlm = createMockProvider("single");
      const generator = new DirectorShotlistGenerator(singleLlm);

      expect((generator as any).llmProvider).toBe(singleLlm);
      expect((generator as any).thinkingLlm).toBe(singleLlm);
    });
  });

  describe("DirectorOrchestrator Dual Provider Wiring", () => {
    it("should wire effective thinking LLM into DirectorShotlistGenerator and workhorse LLM into PromptOptimizer", () => {
      const workhorseLlm = createMockProvider("workhorse");
      const thinkingLlm = createMockProvider("thinking");

      const director = new DirectorOrchestrator(
        workhorseLlm,
        undefined,
        undefined,
        undefined,
        {
          thinkingLlmProvider: thinkingLlm,
          model: "gemini-helium",
          thinkingModel: "gemini-helium",
        },
      );

      const generator = (director as any).generator;
      expect((generator as any).llmProvider).toBe(workhorseLlm);
      expect((generator as any).thinkingLlm).toBe(thinkingLlm);

      const optimizer = (director as any).promptOptimizer;
      expect((optimizer as any).llmProvider).toBe(workhorseLlm);
    });

    it("should route PromptOptimizer to fastLlmProvider when provided", () => {
      const workhorseLlm = createMockProvider("workhorse");
      const thinkingLlm = createMockProvider("thinking");
      const fastLlm = createMockProvider("fast-lite");

      const director = new DirectorOrchestrator(
        workhorseLlm,
        undefined,
        undefined,
        undefined,
        {
          thinkingLlmProvider: thinkingLlm,
          fastLlmProvider: fastLlm,
          model: "gemini-helium",
          thinkingModel: "gemini-4-neon",
          fastModel: "gemini-helium",
        },
      );

      const generator = (director as any).generator;
      expect((generator as any).llmProvider).toBe(workhorseLlm);
      expect((generator as any).thinkingLlm).toBe(thinkingLlm);

      const optimizer = (director as any).promptOptimizer;
      expect((optimizer as any).llmProvider).toBe(fastLlm);
    });
  });

  describe("CostEstimator Dual Model Support", () => {
    it("should accept distinct thinkingLlmModel and llmModel in options", () => {
      const sequence: any = {
        movie_id: "test-film",
        metadata: { title: "Test Film" },
        scenes: [
          {
            scene_id: "scene_01",
            shots: [
              {
                shot_id: "shot_01",
                camera: { shot_type: "CU" },
                target_duration_seconds: 4,
              },
            ],
          },
        ],
      };

      const estimate = estimateProduction(sequence, {
        llmModel: "gemini-helium",
        thinkingLlmModel: "gemini-helium",
      });

      expect(estimate.totals.estimated_cost).toBeGreaterThan(0);
      expect(estimate.phases.block.estimated_cost).toBeGreaterThan(0);
    });
  });
});
