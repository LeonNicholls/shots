import {
  LLMGenerationOptions,
  LLMProvider,
  LLMUsageMetadata,
  ImageProvider,
  VideoProvider,
  SceneShot,
  ImageProviderOptions,
} from "../types/providers";
import { RunContext } from "./run-context";
import { calculateActionCost } from "./pricing";
import { z } from "zod";

export class TrackedLLMProvider implements LLMProvider {
  constructor(
    private inner: LLMProvider,
    private runContext: RunContext,
    private providerName: string = "gemini-llm",
    private modelName: string = process.env.GEMINI_MODEL || "gemini-helium",
  ) {}

  get apiKey() {
    return this.inner.apiKey;
  }

  private estimateTokens(text: string): number {
    // Standard heuristic: ~4 characters per token
    return Math.ceil(text.length / 4);
  }

  private buildLedgerTokens(
    input: number,
    output: number,
    usage: LLMUsageMetadata | undefined,
  ): { input: number; output: number; cached?: number; thoughts?: number } {
    return {
      input,
      output,
      ...(usage?.cachedContentTokenCount !== undefined
        ? { cached: usage.cachedContentTokenCount }
        : {}),
      ...(usage?.thoughtsTokenCount !== undefined
        ? { thoughts: usage.thoughtsTokenCount }
        : {}),
    };
  }

  private computeActualLlmCost(
    actualInput: number,
    actualOutput: number,
    usage: LLMUsageMetadata | undefined,
    options?: LLMGenerationOptions,
  ): number | undefined {
    const cachedTokens = usage?.cachedContentTokenCount ?? 0;
    const activeTier = (
      usage?.serviceTier ??
      options?.serviceTier ??
      (this.inner as any).getServiceTier?.()
    )
      ?.toString()
      .toLowerCase();
    const isFlex = activeTier === "flex";
    if (cachedTokens <= 0 && !isFlex) {
      return undefined;
    }
    const pricing = this.runContext.ledger.getPricing();
    const inCost = calculateActionCost(
      pricing,
      this.providerName,
      this.modelName,
      actualInput,
      "llm_input",
      { flex: isFlex, cachedTokens },
    );
    const outCost = calculateActionCost(
      pricing,
      this.providerName,
      this.modelName,
      actualOutput,
      "llm_output",
      { flex: isFlex },
    );
    return inCost + outCost;
  }

  async generateObject<T>(
    prompt: string,
    schema: z.ZodType<T>,
    systemInstruction?: string,
    options?: LLMGenerationOptions,
  ): Promise<T> {
    const inputTokens = this.estimateTokens(prompt + (systemInstruction || ""));

    // 1. Reserve
    const reserveRes = this.runContext.ledger.reserve({
      run_id: this.runContext.runId,
      phase: "block",
      provider: this.providerName,
      model: this.modelName,
      purpose: "generate_object",
      tokens: { input: inputTokens },
    });

    if (!reserveRes.allowed) {
      throw new Error(`[Governance Cap Blocked] ${reserveRes.reason}`);
    }

    const start = Date.now();
    try {
      const result = await this.inner.generateObject(
        prompt,
        schema,
        systemInstruction,
        options,
      );
      const durationMs = Date.now() - start;

      const usage = this.inner.getLastUsageMetadata?.();
      const outputText = JSON.stringify(result);
      const actualInput = usage?.promptTokenCount ?? inputTokens;
      const actualOutput =
        usage && (usage.candidatesTokenCount !== undefined || usage.thoughtsTokenCount !== undefined)
          ? (usage.candidatesTokenCount ?? 0) + (usage.thoughtsTokenCount ?? 0)
          : this.estimateTokens(outputText);
      const actualCost = this.computeActualLlmCost(
        actualInput,
        actualOutput,
        usage,
        options,
      );

      // 2. Reconcile
      this.runContext.ledger.reconcile({
        run_id: this.runContext.runId,
        phase: "block",
        provider: this.providerName,
        model: this.modelName,
        purpose: "generate_object",
        tokens: this.buildLedgerTokens(actualInput, actualOutput, usage),
        duration_ms: durationMs,
        ...(actualCost !== undefined ? { actual_cost: actualCost } : {}),
      });

      return result;
    } catch (error) {
      // Gemini 4 bills input + thought tokens on truncated (MAX_TOKENS) responses
      const usage = this.inner.getLastUsageMetadata?.();
      const actualInput = usage?.promptTokenCount ?? inputTokens;
      const billedOut =
        (usage?.candidatesTokenCount ?? 0) + (usage?.thoughtsTokenCount ?? 0);
      const actualCost =
        billedOut === 0
          ? 0
          : this.computeActualLlmCost(actualInput, billedOut, usage, options);
      this.runContext.ledger.reconcile({
        run_id: this.runContext.runId,
        phase: "block",
        provider: this.providerName,
        model: this.modelName,
        purpose: "generate_object_failed",
        tokens: this.buildLedgerTokens(actualInput, billedOut, usage),
        duration_ms: Date.now() - start,
        ...(actualCost !== undefined ? { actual_cost: actualCost } : {}),
      });
      throw error;
    }
  }

  async generateText(
    prompt: string,
    systemInstruction?: string,
    options?: LLMGenerationOptions,
  ): Promise<string> {
    const inputTokens = this.estimateTokens(prompt + (systemInstruction || ""));

    const reserveRes = this.runContext.ledger.reserve({
      run_id: this.runContext.runId,
      phase: "block",
      provider: this.providerName,
      model: this.modelName,
      purpose: "generate_text",
      tokens: { input: inputTokens },
    });

    if (!reserveRes.allowed) {
      throw new Error(`[Governance Cap Blocked] ${reserveRes.reason}`);
    }

    const start = Date.now();
    try {
      const result = await this.inner.generateText(
        prompt,
        systemInstruction,
        options,
      );
      const durationMs = Date.now() - start;
      const usage = this.inner.getLastUsageMetadata?.();
      const actualInput = usage?.promptTokenCount ?? inputTokens;
      const actualOutput =
        usage && (usage.candidatesTokenCount !== undefined || usage.thoughtsTokenCount !== undefined)
          ? (usage.candidatesTokenCount ?? 0) + (usage.thoughtsTokenCount ?? 0)
          : this.estimateTokens(result);
      const actualCost = this.computeActualLlmCost(
        actualInput,
        actualOutput,
        usage,
        options,
      );

      this.runContext.ledger.reconcile({
        run_id: this.runContext.runId,
        phase: "block",
        provider: this.providerName,
        model: this.modelName,
        purpose: "generate_text",
        tokens: this.buildLedgerTokens(actualInput, actualOutput, usage),
        duration_ms: durationMs,
        ...(actualCost !== undefined ? { actual_cost: actualCost } : {}),
      });

      return result;
    } catch (error) {
      const usage = this.inner.getLastUsageMetadata?.();
      const actualInput = usage?.promptTokenCount ?? inputTokens;
      const billedOut =
        (usage?.candidatesTokenCount ?? 0) + (usage?.thoughtsTokenCount ?? 0);
      const actualCost =
        billedOut === 0
          ? 0
          : this.computeActualLlmCost(actualInput, billedOut, usage, options);
      this.runContext.ledger.reconcile({
        run_id: this.runContext.runId,
        phase: "block",
        provider: this.providerName,
        model: this.modelName,
        purpose: "generate_text_failed",
        tokens: this.buildLedgerTokens(actualInput, billedOut, usage),
        duration_ms: Date.now() - start,
        ...(actualCost !== undefined ? { actual_cost: actualCost } : {}),
      });
      throw error;
    }
  }

  async unload(): Promise<void> {
    await this.inner.unload?.();
  }
}

export class TrackedImageProvider implements ImageProvider {
  constructor(
    private inner: ImageProvider,
    private runContext: RunContext,
    private providerName: string = "gemini-image",
    private modelName: string = "nano-banana-3",
    private batch: boolean = false,
  ) {
    if (this.batch && !this.providerName.includes("batch")) {
      this.providerName = `${this.providerName}-batch`;
    }
  }

  async generateImage(
    prompt: string,
    options?: ImageProviderOptions,
  ): Promise<Buffer> {
    const resolution = options?.imageSize || "1K";
    const modelWithRes = `${this.modelName}-${resolution}`;

    const reserveRes = this.runContext.ledger.reserve({
      run_id: this.runContext.runId,
      phase: "style",
      provider: this.providerName,
      model: modelWithRes,
      purpose: options?.feedback ? "style_refinement" : "style_initial",
    });

    if (!reserveRes.allowed) {
      throw new Error(`[Governance Cap Blocked] ${reserveRes.reason}`);
    }

    const start = Date.now();
    try {
      const result = await this.inner.generateImage(prompt, options);
      const durationMs = Date.now() - start;

      this.runContext.ledger.reconcile({
        run_id: this.runContext.runId,
        phase: "style",
        provider: this.providerName,
        model: modelWithRes,
        purpose: options?.feedback ? "style_refinement" : "style_initial",
        duration_ms: durationMs,
      });

      return result;
    } catch (error) {
      this.runContext.ledger.reconcile({
        run_id: this.runContext.runId,
        phase: "style",
        provider: this.providerName,
        model: modelWithRes,
        purpose: "style_failed",
        duration_ms: Date.now() - start,
        actual_cost: 0,
      });
      throw error;
    }
  }

  async generateSceneShots(
    fixedContinuityBlock: string,
    shots: SceneShot[],
    options?: ImageProviderOptions,
  ): Promise<Buffer[]> {
    const resolution = options?.imageSize || "1K";
    const modelWithRes = `${this.modelName}-${resolution}`;
    const shotsCount = shots.length;

    // Estimate cost for the entire batch
    const singleImageCost = this.runContext.ledger.reserve({
      run_id: this.runContext.runId,
      phase: "style",
      provider: this.providerName,
      model: modelWithRes,
      purpose: "style_batch_shot",
      estimated_cost: 0, // dry run calculation only
    });

    // We can multiply manually
    const totalEst = shotsCount * (options?.variations || 1) * 0.03; // fallback default if lookup fails

    const reserveRes = this.runContext.ledger.reserve({
      run_id: this.runContext.runId,
      phase: "style",
      provider: this.providerName,
      model: modelWithRes,
      purpose: "style_batch",
      estimated_cost: totalEst,
    });

    if (!reserveRes.allowed) {
      throw new Error(`[Governance Cap Blocked] ${reserveRes.reason}`);
    }

    const start = Date.now();
    try {
      const results = await this.inner.generateSceneShots(
        fixedContinuityBlock,
        shots,
        options,
      );
      const durationMs = Date.now() - start;
      const actualCost = calculateActionCost(
        this.runContext.ledger.getPricing(),
        this.providerName,
        modelWithRes,
        results.length,
        "image",
      );

      this.runContext.ledger.reconcile({
        run_id: this.runContext.runId,
        phase: "style",
        provider: this.providerName,
        model: modelWithRes,
        purpose: "style_batch",
        duration_ms: durationMs,
        actual_cost: actualCost,
      });

      return results;
    } catch (error) {
      this.runContext.ledger.reconcile({
        run_id: this.runContext.runId,
        phase: "style",
        provider: this.providerName,
        model: modelWithRes,
        purpose: "style_batch_failed",
        duration_ms: Date.now() - start,
        actual_cost: 0,
      });
      throw error;
    }
  }

  async editMannequin(
    sceneImage: Buffer,
    characterSheets: Buffer[],
    editPrompt: string,
    options?: ImageProviderOptions,
  ): Promise<Buffer> {
    if (!this.inner.editMannequin) {
      throw new Error("editMannequin not implemented on inner provider");
    }

    const resolution = options?.imageSize || "1K";
    const modelWithRes = `${this.modelName}-${resolution}`;

    const reserveRes = this.runContext.ledger.reserve({
      run_id: this.runContext.runId,
      phase: "style",
      provider: this.providerName,
      model: modelWithRes,
      purpose: "mannequin_edit",
    });

    if (!reserveRes.allowed) {
      throw new Error(`[Governance Cap Blocked] ${reserveRes.reason}`);
    }

    const start = Date.now();
    try {
      const result = await this.inner.editMannequin(
        sceneImage,
        characterSheets,
        editPrompt,
        options,
      );
      const durationMs = Date.now() - start;

      this.runContext.ledger.reconcile({
        run_id: this.runContext.runId,
        phase: "style",
        provider: this.providerName,
        model: modelWithRes,
        purpose: "mannequin_edit",
        duration_ms: durationMs,
      });

      return result;
    } catch (error) {
      this.runContext.ledger.reconcile({
        run_id: this.runContext.runId,
        phase: "style",
        provider: this.providerName,
        model: modelWithRes,
        purpose: "mannequin_edit_failed",
        duration_ms: Date.now() - start,
        actual_cost: 0,
      });
      throw error;
    }
  }
}

export class TrackedVideoProvider implements VideoProvider {
  upscaleVideo?: VideoProvider["upscaleVideo"];

  constructor(
    private inner: VideoProvider,
    private runContext: RunContext,
    private providerName: string = "gemini-video",
    private modelName: string = "veo-3.1",
  ) {
    if (typeof inner.upscaleVideo === "function") {
      this.upscaleVideo = (video, scale, options) =>
        this.inner.upscaleVideo!(video, scale, options);
    }
  }

  async generateVideo(
    image: Buffer,
    prompt: string,
    options?: any,
  ): Promise<string> {
    const duration = options?.duration
      ? parseInt(String(options.duration), 10)
      : 4;

    const reserveRes = this.runContext.ledger.reserve({
      run_id: this.runContext.runId,
      phase: "motion",
      provider: this.providerName,
      model: this.modelName,
      purpose: "motion_generation",
      duration_ms: duration * 1000,
    });

    if (!reserveRes.allowed) {
      throw new Error(`[Governance Cap Blocked] ${reserveRes.reason}`);
    }

    const start = Date.now();
    try {
      const result = await this.inner.generateVideo(image, prompt, options);
      const durationMs = Date.now() - start;
      const actualCost = calculateActionCost(
        this.runContext.ledger.getPricing(),
        this.providerName,
        this.modelName,
        duration,
        "video",
      );

      this.runContext.ledger.reconcile({
        run_id: this.runContext.runId,
        phase: "motion",
        provider: this.providerName,
        model: this.modelName,
        purpose: "motion_generation",
        duration_ms: durationMs,
        actual_cost: actualCost,
      });

      return result;
    } catch (error) {
      this.runContext.ledger.reconcile({
        run_id: this.runContext.runId,
        phase: "motion",
        provider: this.providerName,
        model: this.modelName,
        purpose: "motion_generation_failed",
        duration_ms: Date.now() - start,
        actual_cost: 0,
      });
      throw error;
    }
  }

  async close(): Promise<void> {
    await this.inner.close();
  }
}
