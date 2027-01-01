import { LLMProvider } from "../../types/providers";
import { GeminiLLMProvider } from "./gemini-llm-provider";
import { OllamaLLMProvider } from "./ollama-llm-provider";
import { GeminiDecisionProvider } from "./gemini-decision-provider";
import { OllamaDecisionProvider } from "./ollama-decision-provider";
import type { DecisionProvider } from "./decision-provider";
import { DEFAULT_COMFY_VISION_MODEL } from "./comfy-vision-provider";
import {
  DirectorLlmProviderChoice,
  ensureOllamaCloudTag,
  isOllamaCloudModel,
  parseModelSpec,
  resolveOllamaEndpoint,
} from "./ollama-client";

export type QaProviderChoice = "gemini" | "ollama" | "comfyui";

export type CanonicalLlmProviderTag =
  | "gemini-llm"
  | "ollama-llm"
  | "ollama-cloud";

export interface DirectorLlmBundleOptions {
  provider?: string;
  model?: string;
  thinkingModel?: string;
  fastModel?: string;
  optimizerProvider?: string;
  qaProvider?: string;
  qaModel?: string;
  decisionProvider?: string;
  decisionModel?: string;
  needsGeminiMedia?: boolean;
  skipWorkhorse?: boolean;
  skipThinking?: boolean;
  skipFast?: boolean;
  skipQa?: boolean;
  apiKey?: string;
}

export interface DirectorLlmBundle {
  llmProvider: LLMProvider;
  model: string;
  llmProviderName: CanonicalLlmProviderTag;
  llmIsCloud: boolean;
  thinkingLlmProvider: LLMProvider;
  thinkingModel: string;
  thinkingProviderName: CanonicalLlmProviderTag;
  thinkingIsCloud: boolean;
  fastLlmProvider: LLMProvider;
  fastModel: string;
  fastProviderName: CanonicalLlmProviderTag;
  fastIsCloud: boolean;
  qaProvider: QaProviderChoice;
  qaModel: string;
  decisionProviderType: DirectorLlmProviderChoice;
  decisionModel: string;
  decisionProvider?: DecisionProvider;
}

function defaultModelFor(
  provider: DirectorLlmProviderChoice,
  tier: "workhorse" | "thinking" | "fast" | "qa" | "decision",
  forceCloud: boolean,
  fallbackWorkhorseModel?: string,
  preferLlmModelForFast?: boolean,
): string {
  if (provider === "gemini") {
    if (tier === "thinking") {
      return (
        process.env.GEMINI_THINKING_MODEL ||
        process.env.GEMINI_MODEL ||
        "gemini-4-neon"
      );
    }
    if (tier === "fast") {
      return process.env.GEMINI_FAST_MODEL || "gemini-helium";
    }
    if (tier === "decision") {
      return process.env.GEMINI_DECISION_MODEL || "gemini-decision-2";
    }
    return process.env.GEMINI_MODEL || "gemini-helium";
  }

  if (forceCloud) {
    if (tier === "thinking") {
      const envCloudThinking =
        process.env.OLLAMA_CLOUD_THINKING_MODEL ||
        (isOllamaCloudModel(process.env.OLLAMA_THINKING_MODEL)
          ? process.env.OLLAMA_THINKING_MODEL
          : undefined);
      return ensureOllamaCloudTag(envCloudThinking || "kimi-k3.1-pro:cloud");
    }
    if (tier === "fast") {
      const envCloudFast =
        process.env.OLLAMA_CLOUD_FAST_MODEL ||
        (isOllamaCloudModel(process.env.OLLAMA_FAST_MODEL)
          ? process.env.OLLAMA_FAST_MODEL
          : undefined);
      return ensureOllamaCloudTag(envCloudFast || "deepseek-v4.1-flash:cloud");
    }
    if (tier === "qa") {
      return (
        process.env.OLLAMA_CLOUD_VISION_MODEL ||
        process.env.OLLAMA_VISION_MODEL ||
        "qwen4:35b-a3b-q4_K_M"
      );
    }
    if (tier === "decision") {
      return process.env.OLLAMA_DECISION_MODEL || "nimble";
    }
    const envCloudWorkhorse =
      process.env.OLLAMA_CLOUD_MODEL ||
      (isOllamaCloudModel(process.env.OLLAMA_LLM_MODEL)
        ? process.env.OLLAMA_LLM_MODEL
        : undefined);
    return ensureOllamaCloudTag(envCloudWorkhorse || "mistral-large-4:cloud");
  }

  const localBase = process.env.OLLAMA_LLM_MODEL || "qwen4:35b-a3b-q4_K_M";
  if (tier === "thinking") {
    return (
      process.env.OLLAMA_THINKING_MODEL ||
      fallbackWorkhorseModel ||
      process.env.OLLAMA_LLM_MODEL ||
      "muse-glimmer-1.5"
    );
  }
  if (tier === "fast") {
    return preferLlmModelForFast
      ? process.env.OLLAMA_LLM_MODEL ||
          process.env.OLLAMA_FAST_MODEL ||
          "qwen4:35b-a3b-q4_K_M"
      : process.env.OLLAMA_FAST_MODEL || localBase;
  }
  if (tier === "qa") {
    return process.env.OLLAMA_VISION_MODEL || "qwen4:35b-a3b-q4_K_M";
  }
  if (tier === "decision") {
    return process.env.OLLAMA_DECISION_MODEL || "nimble";
  }
  return localBase;
}

function resolveTierSpec(
  explicitSpec: string | undefined,
  explicitProviderFlag: string | undefined,
  defaultProvider: DirectorLlmProviderChoice,
  defaultForceCloud: boolean,
  tier: "workhorse" | "thinking" | "fast" | "qa" | "decision",
  fallbackWorkhorseModel?: string,
  preferLlmModelForFast?: boolean,
): {
  provider: DirectorLlmProviderChoice;
  model: string;
  isCloud: boolean;
} {
  let baseProvider = defaultProvider;
  let forceCloud = defaultForceCloud;

  if (explicitProviderFlag) {
    const parsedFlag = parseModelSpec(explicitProviderFlag, defaultProvider);
    baseProvider = parsedFlag.provider;
    forceCloud = Boolean(parsedFlag.forceCloud);
  }

  const parsed = parseModelSpec(explicitSpec, baseProvider);
  const provider = parsed.provider;
  const resolvedForceCloud =
    Boolean(parsed.forceCloud) ||
    (provider === "ollama" && (forceCloud || isOllamaCloudModel(parsed.model)));

  let model = parsed.model;
  if (!model) {
    if (explicitProviderFlag) {
      const parsedFlag = parseModelSpec(explicitProviderFlag, defaultProvider);
      if (parsedFlag.model) {
        model = parsedFlag.model;
      }
    }
    if (!model && explicitSpec) {
      // Bare provider passed without model; pick provider default
      model = defaultModelFor(
        provider,
        tier,
        resolvedForceCloud,
        fallbackWorkhorseModel,
        preferLlmModelForFast,
      );
    } else if (!model) {
      model = defaultModelFor(
        provider,
        tier,
        resolvedForceCloud,
        fallbackWorkhorseModel,
        preferLlmModelForFast,
      );
    }
  } else if (resolvedForceCloud && provider === "ollama" && parsed.forceCloud) {
    model = ensureOllamaCloudTag(model);
  }

  const isCloud =
    provider === "ollama" &&
    (resolvedForceCloud || resolveOllamaEndpoint(model).isCloud);

  return { provider, model, isCloud };
}

function resolveQaTierSpec(
  explicitSpec: string | undefined,
  explicitProviderFlag: string | undefined,
  defaultProvider: DirectorLlmProviderChoice,
  defaultForceCloud: boolean,
): {
  provider: QaProviderChoice;
  model: string;
  isCloud: boolean;
} {
  const flagLow = explicitProviderFlag?.trim().toLowerCase() || "";
  const specRaw = explicitSpec?.trim() || "";
  const specLow = specRaw.toLowerCase();

  const flagIsComfy = flagLow === "comfyui" || flagLow === "comfy";
  const specIsBareComfy = specLow === "comfyui" || specLow === "comfy";
  const specHasComfyPrefix =
    specLow.startsWith("comfyui:") || specLow.startsWith("comfy:");

  if (flagIsComfy || specIsBareComfy || specHasComfyPrefix) {
    let model = "";
    if (specHasComfyPrefix) {
      model = specRaw.slice(specRaw.indexOf(":") + 1).trim();
    } else if (!specIsBareComfy && specRaw) {
      model = specRaw;
    }
    return {
      provider: "comfyui",
      model:
        model ||
        process.env.COMFY_VISION_MODEL ||
        DEFAULT_COMFY_VISION_MODEL,
      isCloud: false,
    };
  }

  return resolveTierSpec(
    explicitSpec,
    explicitProviderFlag,
    defaultProvider,
    defaultForceCloud,
    "qa",
  );
}

function buildLlmInstance(
  provider: DirectorLlmProviderChoice,
  model: string,
  apiKey: string,
): LLMProvider {
  if (provider === "ollama") {
    return new OllamaLLMProvider(model);
  }
  return new GeminiLLMProvider(apiKey, model);
}

/**
 * Resolves all Director LLM, Prompt Optimizer, Visual QA, and Decision Gate providers
 * uniformly from `--provider`, per-tier `provider:model` specs, and `.env` defaults.
 * Requires `GEMINI_API_KEY` ONLY when at least one active tier or media model uses Gemini.
 */
export function resolveDirectorLlmBundle(
  opts: DirectorLlmBundleOptions = {},
): DirectorLlmBundle {
  const hasExplicitProviderFlag = Boolean(opts.provider?.trim());
  const rawBaseProvider =
    opts.provider || process.env.DIRECTOR_LLM_PROVIDER || "gemini";
  const baseParsed = parseModelSpec(rawBaseProvider, "gemini");
  const defaultProvider = baseParsed.provider;
  const defaultForceCloud = Boolean(baseParsed.forceCloud);

  const effectiveWorkhorseSpec =
    opts.model || (baseParsed.model ? baseParsed.model : undefined);
  const workhorse = resolveTierSpec(
    effectiveWorkhorseSpec,
    undefined,
    defaultProvider,
    defaultForceCloud,
    "workhorse",
  );

  const thinking = resolveTierSpec(
    opts.thinkingModel,
    undefined,
    workhorse.provider,
    defaultForceCloud || workhorse.isCloud,
    "thinking",
    effectiveWorkhorseSpec && workhorse.provider === "ollama"
      ? workhorse.model
      : undefined,
  );

  const envOptimizerProvider =
    opts.optimizerProvider ??
    (!hasExplicitProviderFlag
      ? process.env.PROMPT_OPTIMIZER_PROVIDER || undefined
      : undefined);
  const fast = resolveTierSpec(
    opts.fastModel,
    envOptimizerProvider,
    defaultProvider,
    defaultForceCloud,
    "fast",
    undefined,
    !opts.provider && !process.env.DIRECTOR_LLM_PROVIDER,
  );

  const envQaProvider =
    opts.qaProvider ??
    (!hasExplicitProviderFlag
      ? process.env.QA_PROVIDER || undefined
      : undefined);
  const qa = resolveQaTierSpec(
    opts.qaModel,
    envQaProvider,
    defaultProvider,
    defaultForceCloud,
  );

  const decision = resolveTierSpec(
    opts.decisionModel,
    opts.decisionProvider,
    defaultProvider,
    defaultForceCloud,
    "decision",
  );

  const apiKey = (
    opts.apiKey !== undefined ? opts.apiKey : process.env.GEMINI_API_KEY || ""
  ).trim();

  const needsGeminiKey =
    Boolean(opts.needsGeminiMedia) ||
    (!opts.skipWorkhorse && workhorse.provider === "gemini") ||
    (!opts.skipThinking && thinking.provider === "gemini") ||
    (!opts.skipFast && fast.provider === "gemini") ||
    (!opts.skipQa && qa.provider === "gemini");

  if (needsGeminiKey && !apiKey) {
    throw new Error(
      "GEMINI_API_KEY environment variable is missing (required when using Gemini LLMs, QA, or Gemini image/video models). Set GEMINI_API_KEY, or pass `--provider ollama` / `--provider ollama-cloud` (or DIRECTOR_LLM_PROVIDER=ollama) with local ComfyUI image/video models.",
    );
  }

  const fallbackModel =
    fast.provider === "ollama"
      ? fast.model
      : workhorse.provider === "ollama"
        ? workhorse.model
        : defaultModelFor("ollama", "workhorse", defaultForceCloud);
  const buildOrReuseSafeLlm = (
    tierChoice: DirectorLlmProviderChoice,
    tierModel: string,
    skipped: boolean | undefined,
  ): LLMProvider => {
    if (tierChoice === "gemini" && skipped && !apiKey) {
      return new OllamaLLMProvider(fallbackModel);
    }
    return buildLlmInstance(tierChoice, tierModel, apiKey);
  };

  const llmProvider = buildOrReuseSafeLlm(
    workhorse.provider,
    workhorse.model,
    opts.skipWorkhorse,
  );
  const thinkingLlmProvider = buildOrReuseSafeLlm(
    thinking.provider,
    thinking.model,
    opts.skipThinking,
  );
  const fastLlmProvider = buildOrReuseSafeLlm(
    fast.provider,
    fast.model,
    opts.skipFast,
  );

  const toTag = (
    prov: DirectorLlmProviderChoice,
    isCloud: boolean,
  ): CanonicalLlmProviderTag =>
    prov === "gemini" ? "gemini-llm" : isCloud ? "ollama-cloud" : "ollama-llm";

  let decisionInstance: DecisionProvider | undefined;
  if (
    decision.provider === "ollama" &&
    (opts.decisionProvider === "ollama" ||
      opts.decisionModel ||
      Boolean(process.env.OLLAMA_DECISION_MODEL?.trim()))
  ) {
    const candidate = new OllamaDecisionProvider({ model: decision.model });
    if (candidate.isAvailable()) {
      decisionInstance = candidate;
    }
  } else if (decision.provider === "gemini" && apiKey) {
    const candidate = new GeminiDecisionProvider({
      apiKey,
      model: decision.model,
    });
    if (candidate.isAvailable()) {
      decisionInstance = candidate;
    }
  }

  return {
    llmProvider,
    model: workhorse.model,
    llmProviderName: toTag(workhorse.provider, workhorse.isCloud),
    llmIsCloud: workhorse.isCloud,
    thinkingLlmProvider,
    thinkingModel: thinking.model,
    thinkingProviderName: toTag(thinking.provider, thinking.isCloud),
    thinkingIsCloud: thinking.isCloud,
    fastLlmProvider,
    fastModel: fast.model,
    fastProviderName: toTag(fast.provider, fast.isCloud),
    fastIsCloud: fast.isCloud,
    qaProvider: qa.provider,
    qaModel: qa.model,
    decisionProviderType: decision.provider,
    decisionModel: decision.model,
    decisionProvider: decisionInstance,
  };
}
